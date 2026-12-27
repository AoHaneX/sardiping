"""What the compact and the full window have in common: a frameless translucent window and its "always on top" pin."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QWidget

from ..i18n import tr
from ..platform.winapi import set_topmost
from .bridge import Bridge
from .theme import app_icon
from .widgets import tool_button


class FramelessWindow(QWidget):
    pin_setting = ""  # the boolean setting that remembers the pin of this window

    def __init__(self, bridge: Bridge) -> None:
        super().__init__()
        self.bridge, self.quitting = bridge, False
        self.setWindowTitle("SardiPing")
        self.setWindowIcon(app_icon())
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setObjectName("root")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # the window itself starts focused: no ring on the first button
        self.pin = tool_button("pin", tr("Toujours au premier plan"), checkable=True)
        self.pin.setChecked(getattr(bridge.settings, self.pin_setting))
        self.pin.toggled.connect(self._set_on_top)

    def _set_on_top(self, on: bool) -> None:
        setattr(self.bridge.settings, self.pin_setting, on)
        if sys.platform == "win32" and self.isVisible():
            set_topmost(int(self.winId()), on)  # in place: no flag change, so no flicker and no recreation
        self.bridge.save_settings(apply=False)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if self.pin.isChecked() and sys.platform == "win32":
            set_topmost(int(self.winId()), True)
