"""Global hotkeys via Win32 RegisterHotKey on a thread with its own message loop."""
import ctypes
import threading
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
WM_HOTKEY, WM_QUIT, WM_APP = 0x0312, 0x0012, 0x8000
VK_ESCAPE = 0x1B
KEYS = {1: ("translate", "T"), 2: ("reselect", "R")}
ESC_ID = 3


class Hotkeys(QObject):
    pressed = Signal(str)  # "translate" | "reselect" | "hide"
    failed = Signal(str)

    def start(self) -> None:
        ready = threading.Event()
        threading.Thread(target=self._run, args=(ready,), daemon=True).start()
        ready.wait()

    def set_esc(self, on: bool) -> None:
        # Esc is grabbed only while the overlay shows, so the game keeps its Esc otherwise.
        user32.PostThreadMessageW(self._tid, WM_APP, int(on), 0)

    def stop(self) -> None:
        user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)

    def _run(self, ready: threading.Event) -> None:
        # Hotkeys belong to the thread that registers them, so registration happens here.
        self._tid = kernel32.GetCurrentThreadId()
        for hk_id, (_, key) in KEYS.items():
            if not user32.RegisterHotKey(None, hk_id, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord(key)):
                self.failed.emit(f"Ctrl+Alt+{key} is already used by another app")
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # create the queue before PostThreadMessage
        ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self.pressed.emit("hide" if msg.wParam == ESC_ID else KEYS[msg.wParam][0])
            elif msg.message == WM_APP and msg.wParam:
                user32.RegisterHotKey(None, ESC_ID, MOD_NOREPEAT, VK_ESCAPE)
            elif msg.message == WM_APP:
                user32.UnregisterHotKey(None, ESC_ID)
