"""Tray app: Ctrl+Alt+T crops and translates, Ctrl+Alt+R re-translates the last crop, Esc hides."""
import os
import sys
import threading

import httpx
from PySide6.QtCore import QBuffer, QObject, QRect, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from dt_desktop.client import ApiError, Translator
from dt_desktop.hotkeys import Hotkeys
from dt_desktop.net import prefer_ipv4
from dt_desktop.overlay import Overlay, RegionSelector


class App(QObject):
    done = Signal(object, float)  # ScreenResponse, devicePixelRatio of the grab
    failed = Signal(str)
    info = Signal(str)  # Plan B notice from the worker thread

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
        self.info.connect(lambda m: self.tray.showMessage("Desktop-Translate", m, QSystemTrayIcon.Information))
        translator.notice = self.info.emit

        self.tray = QSystemTrayIcon(QApplication.style().standardIcon(QStyle.SP_ComputerIcon))
        self.tray.setToolTip("Desktop-Translate (Ctrl+Alt+T crop + translate, Ctrl+Alt+R repeat last crop, Esc hide)")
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
        elif name == "repeat" and self.region:  # Ctrl+Alt+R: same dialogue box, next line
            self.translate()
        else:  # Ctrl+Alt+T always crops; so does R before any crop
            self.select()

    def select(self) -> None:
        if not self.busy:
            self.hide_overlay()
            self.selector.open()

    def on_selected(self, rect: QRect) -> None:
        self.region = rect  # context is kept: a new crop is often the next bubble of the same story
        self.translate()

    def translate(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.capture()  # the overlay is excluded from capture, so it can stay up until the new result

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
    prefer_ipv4()
    qt = QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)  # closing the selector must not quit the tray app
    # Plan B may wait for a GPU cold start: Modal answers requests past 150 s with a 303 to the result.
    http = httpx.Client(base_url=os.environ.get("DT_API_URL", "http://127.0.0.1:8787"),
                        timeout=httpx.Timeout(10, read=300), follow_redirects=True,
                        limits=httpx.Limits(keepalive_expiry=120))  # reuse the connection between presses
    translator = Translator(
        http, os.environ.get("DT_API_TOKEN", "dev-token"), os.environ.get("DT_GLOSSARY", "pgr") or None
    )
    app = App(translator)  # noqa: F841 (kept alive for the event loop)
    sys.exit(qt.exec())


if __name__ == "__main__":
    main()
