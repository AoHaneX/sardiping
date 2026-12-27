"""Qt native event filter: WM_POWERBROADCAST tells the engine the PC woke up, so a sleep is never counted as an outage."""

from __future__ import annotations

import sys
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter

WM_POWERBROADCAST = 0x0218
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012


class WinEventFilter(QAbstractNativeEventFilter):
    def __init__(self, on_resume: Callable[[], None]) -> None:
        super().__init__()
        self.on_resume = on_resume

    def nativeEventFilter(self, event_type: Any, message: Any) -> tuple[bool, int]:  # noqa: N802 - Qt API name
        if sys.platform != "win32" or bytes(event_type) != b"windows_generic_MSG":
            return False, 0
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == WM_POWERBROADCAST and msg.wParam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
            self.on_resume()
        return False, 0
