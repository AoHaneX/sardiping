"""Small Win32 helpers (ctypes only)."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2


def set_topmost(hwnd: int, on: bool) -> bool:
    """Put a window above (or back among) the others in place: no flag change, no recreation, no move or resize."""
    if sys.platform != "win32":
        return False
    set_pos = ctypes.windll.user32.SetWindowPos
    set_pos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    set_pos.restype = wintypes.BOOL
    flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    return bool(set_pos(hwnd, wintypes.HWND(HWND_TOPMOST if on else HWND_NOTOPMOST), 0, 0, 0, 0, flags))


def set_app_identity(app_id: str, display_name: str, icon: str) -> None:
    """Name this process for Windows: notifications and the taskbar show SardiPing and its icon, not another app's.

    Without an explicit id the toast borrows the identity of whatever Windows guesses from the executable
    (the Python interpreter when run from sources). The per-user registration gives the id its name and icon.
    """
    if sys.platform != "win32":
        return
    import winreg

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(wintypes.LPCWSTR(app_id))
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{app_id}") as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, display_name)
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, icon)
    except OSError:
        pass  # cosmetic only: the notification still appears, just under a less fitting name
