"""Tray app: Ctrl+Alt+T translates the remembered region, Ctrl+Alt+R reselects it, Esc hides."""
import os
import sys
import threading

import httpx
from PySide6.QtCore import QBuffer, QObject, QRect, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from dt_desktop.client import ApiError, Translator
from dt_desktop.hotkeys import Hotkeys
from dt_desktop.overlay import Overlay, RegionSelector


class App(QObject):
    done = Signal(object, float)  # ScreenResponse, devicePixelRatio of the grab
    failed = Signal(str)

    def __init__(self, translator: Translator):
        super().__init__()
        self.translator = translator
        self.region: QRect | None = None
        self.busy = False
        self.overlay = Overlay()
        self.selector = RegionSelector()
        self.selector.selected.connect(self.on_selected)
        self.done.connect(self.on_done)
        self.failed.connect(self.notify)

        self.tray = QSystemTrayIcon(QApplication.style().standardIcon(QStyle.SP_ComputerIcon))
        self.tray.setToolTip("Desktop-Translate (Ctrl+Alt+T translate, Ctrl+Alt+R reselect)")
        menu = QMenu()
        menu.addAction(QAction("Select region", menu, triggered=self.select))
        menu.addAction(QAction("Quit", menu, triggered=self.quit))
        self.tray.setContextMenu(menu)
        self.menu = menu  # keep a reference; the tray does not own it
        self.tray.show()

        self.hotkeys = Hotkeys()
        self.hotkeys.pressed.connect(self.on_hotkey)
        self.hotkeys.failed.connect(self.notify)
        self.hotkeys.start()

    def on_hotkey(self, name: str) -> None:
        if name == "hide":
            self.hide_overlay()
        elif name == "translate" and self.region:
            self.translate()
        else:
            self.select()

    def select(self) -> None:
        if not self.busy:
            self.hide_overlay()
            self.selector.open()

    def on_selected(self, rect: QRect) -> None:
        self.region = rect
        self.translator.context.clear()  # a new region is a new conversation
        self.translate()

    def translate(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.hide_overlay()
        QTimer.singleShot(100, self.capture)  # let the compositor drop the overlay before grabbing

    def capture(self) -> None:
        try:
            self._capture()
        except Exception as e:  # a failed grab must not leave busy=True and lock out the hotkey
            self.notify(f"Screen capture failed: {e!r}")

    def _capture(self) -> None:
        # shortcut: a region spanning two monitors is grabbed from the one holding its centre only,
        # upgrade if users select across monitors.
        screen = QGuiApplication.screenAt(self.region.center()) or QGuiApplication.primaryScreen()
        r = self.region.translated(-screen.geometry().topLeft())  # grabWindow(0) is screen-relative
        pix = screen.grabWindow(0, r.x(), r.y(), r.width(), r.height())  # physical pixels
        buf = QBuffer()
        buf.open(QBuffer.WriteOnly)
        pix.save(buf, "PNG")
        args = (bytes(buf.data()), pix.devicePixelRatio())
        threading.Thread(target=self.call, args=args, daemon=True).start()

    def call(self, png: bytes, dpr: float) -> None:  # worker thread; signals hop back to the GUI
        try:
            self.done.emit(self.translator.translate(png), dpr)
        except ApiError as e:
            self.failed.emit(str(e))
        except Exception as e:  # never let a bad response kill the app
            self.failed.emit(f"Unexpected error: {e!r}")

    def on_done(self, resp, dpr: float) -> None:
        self.busy = False
        self.overlay.show_result(self.region, dpr, resp)
        self.hotkeys.set_esc(True)

    def notify(self, message: str) -> None:
        self.busy = False
        self.tray.showMessage("Desktop-Translate", message, QSystemTrayIcon.Warning)

    def hide_overlay(self) -> None:
        if self.overlay.isVisible():
            self.overlay.hide()
            self.hotkeys.set_esc(False)

    def quit(self) -> None:
        self.hotkeys.stop()
        QApplication.quit()


def main() -> None:
    qt = QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)  # closing the selector must not quit the tray app
    # Modal answers requests running past 150 s (GPU cold start) with 303 to a result URL; follow it.
    http = httpx.Client(
        base_url=os.environ.get("DT_API_URL", "http://127.0.0.1:8787"),
        timeout=httpx.Timeout(10, read=200),
        follow_redirects=True,
    )
    translator = Translator(
        http, os.environ.get("DT_API_TOKEN", "dev-token"), os.environ.get("DT_GLOSSARY", "pgr") or None
    )
    app = App(translator)  # noqa: F841 (kept alive for the event loop)
    sys.exit(qt.exec())


if __name__ == "__main__":
    main()
