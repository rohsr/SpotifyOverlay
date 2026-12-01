"""Small Win32 helpers (ctypes). Every function is a safe no-op off Windows."""
from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger(__name__)
IS_WIN = sys.platform == "win32"

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x00040000

WM_MOUSEACTIVATE = 0x0021
WM_HOTKEY = 0x0312
MA_NOACTIVATE = 3
MA_ACTIVATE = 1

HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x1, 0x2, 0x10, 0x20
SWP_NOOWNERZORDER = 0x200

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    _GetWindowLongPtr = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
    _SetWindowLongPtr = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
    _GetWindowLongPtr.restype = ctypes.c_ssize_t
    _GetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int]
    _SetWindowLongPtr.restype = ctypes.c_ssize_t
    _SetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, ctypes.c_uint, ctypes.c_uint]
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, ctypes.c_uint,
                                    ctypes.c_uint, ctypes.c_uint]
    MSG = wintypes.MSG
else:
    MSG = None


def _hwnd(widget) -> int:
    return int(widget.winId())


def set_ex_style(widget, add: int = 0, remove: int = 0) -> None:
    if not IS_WIN:
        return
    try:
        h = _hwnd(widget)
        style = _GetWindowLongPtr(h, GWL_EXSTYLE)
        new = (style | add) & ~remove
        if new != style:
            _SetWindowLongPtr(h, GWL_EXSTYLE, new)
            user32.SetWindowPos(h, None, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED | 0x4)
    except Exception as exc:
        log.debug("set_ex_style failed: %s", exc)


def make_overlay_window(widget, click_through: bool) -> None:
    """Topmost tool window that never takes focus from the game.

    Qt already makes a frameless translucent window layered, which is what
    lets WS_EX_TRANSPARENT pass clicks through to the window below.
    """
    add = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    remove = WS_EX_APPWINDOW
    if click_through:
        add |= WS_EX_TRANSPARENT
    else:
        remove |= WS_EX_TRANSPARENT
    set_ex_style(widget, add, remove)


def keep_topmost(widget) -> None:
    if not IS_WIN:
        return
    try:
        user32.SetWindowPos(_hwnd(widget), HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER)
    except Exception as exc:
        log.debug("keep_topmost failed: %s", exc)


def parse_msg(message):
    """Turn the pointer Qt gives to nativeEvent into a MSG structure."""
    if not IS_WIN:
        return None
    try:
        return MSG.from_address(int(message))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Global hotkeys
# ---------------------------------------------------------------------------
def register_hotkey(hk_id: int, modifiers: int, vk: int) -> bool:
    if not IS_WIN:
        return True
    return bool(user32.RegisterHotKey(None, hk_id, modifiers | MOD_NOREPEAT, vk))


def unregister_hotkey(hk_id: int) -> None:
    if IS_WIN:
        user32.UnregisterHotKey(None, hk_id)


def qt_key_to_vk(key: int) -> int | None:
    from PySide6.QtCore import Qt

    K = Qt.Key
    k = int(key)
    if int(K.Key_A) <= k <= int(K.Key_Z):
        return 0x41 + k - int(K.Key_A)
    if int(K.Key_0) <= k <= int(K.Key_9):
        return 0x30 + k - int(K.Key_0)
    if int(K.Key_F1) <= k <= int(K.Key_F24):
        return 0x70 + k - int(K.Key_F1)
    table = {
        K.Key_Space: 0x20, K.Key_Left: 0x25, K.Key_Up: 0x26, K.Key_Right: 0x27, K.Key_Down: 0x28,
        K.Key_Return: 0x0D, K.Key_Enter: 0x0D, K.Key_Escape: 0x1B, K.Key_Tab: 0x09,
        K.Key_Backspace: 0x08, K.Key_Insert: 0x2D, K.Key_Delete: 0x2E, K.Key_Home: 0x24,
        K.Key_End: 0x23, K.Key_PageUp: 0x21, K.Key_PageDown: 0x22, K.Key_Pause: 0x13,
        K.Key_ScrollLock: 0x91, K.Key_Plus: 0xBB, K.Key_Equal: 0xBB, K.Key_Minus: 0xBD,
        K.Key_Comma: 0xBC, K.Key_Period: 0xBE, K.Key_Slash: 0xBF, K.Key_Semicolon: 0xBA,
        K.Key_BracketLeft: 0xDB, K.Key_Backslash: 0xDC, K.Key_BracketRight: 0xDD,
        K.Key_Apostrophe: 0xDE, K.Key_QuoteLeft: 0xC0, K.Key_MediaPlay: 0xB3,
        K.Key_MediaTogglePlayPause: 0xB3, K.Key_MediaNext: 0xB0, K.Key_MediaPrevious: 0xB1,
        K.Key_VolumeUp: 0xAF, K.Key_VolumeDown: 0xAE, K.Key_VolumeMute: 0xAD,
    }
    for qk, vk in table.items():
        if int(qk) == k:
            return vk
    return None


def parse_hotkey(text: str):
    """'Ctrl+Alt+Right' -> (modifiers, vk) or None."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence

    if not text:
        return None
    seq = QKeySequence(text)
    if seq.count() == 0:
        return None
    combo = seq[0]
    try:
        mods = combo.keyboardModifiers()
        key = combo.key()
    except AttributeError:  # very old PySide6
        val = int(combo)
        mods = Qt.KeyboardModifiers(val & 0xFE000000)
        key = val & ~0xFE000000
    vk = qt_key_to_vk(key)
    if vk is None:
        return None
    m = 0
    if mods & Qt.ControlModifier:
        m |= MOD_CONTROL
    if mods & Qt.AltModifier:
        m |= MOD_ALT
    if mods & Qt.ShiftModifier:
        m |= MOD_SHIFT
    if mods & Qt.MetaModifier:
        m |= MOD_WIN
    return m, vk


# ---------------------------------------------------------------------------
# Start with Windows
# ---------------------------------------------------------------------------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "SpotifyOverlay"


def launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = sys.executable
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(w):
        exe = w
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return f'"{exe}" "{os.path.join(root, "run.pyw")}"'


def set_start_with_windows(enabled: bool) -> bool:
    if not IS_WIN:
        return False
    try:
        import winreg

        open_key = winreg.CreateKeyEx if enabled else winreg.OpenKey
        with open_key(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, launch_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except FileNotFoundError:
        return not enabled
    except Exception as exc:
        log.warning("start-with-windows failed: %s", exc)
        return False


def open_spotify() -> None:
    try:
        if IS_WIN:
            os.startfile("spotify:")  # type: ignore[attr-defined]
    except Exception as exc:
        log.debug("open spotify failed: %s", exc)


class HotkeyListener:
    """Registers global hotkeys on a private thread with its own message loop,
    so hotkeys work while a game has focus and cost nothing on the UI thread.
    ``callback(name)`` is called on that thread; wrap it in a Qt signal."""

    WM_APP_RELOAD = 0x8001
    WM_QUIT = 0x0012

    def __init__(self, callback):
        import threading

        self._cb = callback
        self._pending: dict[str, tuple[int, int]] = {}
        self._ids: dict[int, str] = {}
        self.failed: list[str] = []
        self._tid = 0
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)

    def start(self):
        if IS_WIN:
            self._thread.start()
            self._ready.wait(2.0)

    def set_hotkeys(self, mapping: dict[str, tuple[int, int]]):
        with self._lock:
            self._pending = dict(mapping)
        if IS_WIN and self._tid:
            user32.PostThreadMessageW(self._tid, self.WM_APP_RELOAD, 0, 0)

    def stop(self):
        if IS_WIN and self._tid:
            user32.PostThreadMessageW(self._tid, self.WM_QUIT, 0, 0)

    def _apply(self):
        for hk_id in list(self._ids):
            user32.UnregisterHotKey(None, hk_id)
        self._ids.clear()
        failed = []
        with self._lock:
            items = list(self._pending.items())
        for i, (name, (mods, vk)) in enumerate(items, start=1):
            if user32.RegisterHotKey(None, i, mods | MOD_NOREPEAT, vk):
                self._ids[i] = name
            else:
                failed.append(name)
        self.failed = failed
        try:
            self._cb("__registered__")
        except Exception:
            pass

    def _run(self):
        kernel32 = ctypes.WinDLL("kernel32")
        self._tid = kernel32.GetCurrentThreadId()
        msg = MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0x0400, 0x0400, 0)  # create the queue
        self._ready.set()
        self._apply()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                name = self._ids.get(int(msg.wParam))
                if name:
                    try:
                        self._cb(name)
                    except Exception as exc:
                        log.debug("hotkey callback failed: %s", exc)
            elif msg.message == self.WM_APP_RELOAD:
                self._apply()
        for hk_id in list(self._ids):
            user32.UnregisterHotKey(None, hk_id)


def mouse_button_down() -> bool:
    """True while the left or right mouse button is held anywhere on screen."""
    if not IS_WIN:
        return False
    return bool((user32.GetAsyncKeyState(0x01) & 0x8000) or (user32.GetAsyncKeyState(0x02) & 0x8000))


def hotkey_is_down(parsed) -> bool:
    """Only checked while the registered temporary-interaction shortcut is active."""
    if not IS_WIN or parsed is None:
        return False
    modifiers, key = parsed
    keys = [key]
    for flag, vk in ((MOD_CONTROL, 0x11), (MOD_ALT, 0x12), (MOD_SHIFT, 0x10), (MOD_WIN, 0x5B)):
        if modifiers & flag:
            if flag == MOD_WIN:
                if not ((user32.GetAsyncKeyState(0x5B) | user32.GetAsyncKeyState(0x5C)) & 0x8000):
                    return False
            else:
                keys.append(vk)
    return all(user32.GetAsyncKeyState(vk) & 0x8000 for vk in keys)
