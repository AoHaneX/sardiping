"""Owns the two windows and the notification-area icon, and decides what is shown when."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from ..platform.autostart import Autostart
from .actions import trigger
from .bridge import Bridge
from .compact import CompactWindow
from .full import FullWindow
from .tray import TrayController


class Shell(QObject):
    def __init__(self, bridge: Bridge, autostart: Autostart, tray: bool = True) -> None:
        super().__init__()
        self.bridge = bridge
        self.compact = CompactWindow(bridge)
        self.full = FullWindow(bridge, autostart)
        self.tray = TrayController(self) if tray else None
        self.tray_visible = bool(self.tray and self.tray.available)
        self.compact.to_tray = self.tray_visible
        self.compact.full_requested.connect(self.show_full)
        self.compact.quit_requested.connect(self.quit)
        self.full.compact_requested.connect(self.show_compact)
        if self.tray is not None and self.tray_visible:
            self.tray.open_compact.connect(self.show_compact)
            self.tray.open_full.connect(self.show_full)
            self.tray.toggle_pause.connect(bridge.toggle_pause)
            self.tray.run_speedtest.connect(lambda: trigger(bridge, "full", self.compact))
            self.tray.quit_requested.connect(self.quit)
            bridge.snapshot_ready.connect(self.tray.update)
            bridge.notify.connect(self.tray.message)
            self.tray.show()

    def start(self, background: bool) -> None:
        """Show the window of the ``start_mode`` setting, or nothing at all when started in the background."""
        if background and self.tray_visible:
            return
        self.show_full() if self.bridge.settings.start_mode == "full" else self.show_compact()

    def _bring(self, window: QWidget) -> None:
        if window.isMinimized():
            window.showNormal()
        window.show()
        window.raise_()
        window.activateWindow()

    def show_compact(self) -> None:
        self._bring(self.compact)

    def show_full(self, page: str | None = None) -> None:
        if page:
            self.full.goto(page)
        self._bring(self.full)

    def quit(self) -> None:
        self.compact.quitting = self.full.quitting = True
        if self.tray is not None:
            self.tray.hide()
        QTimer.singleShot(0, QApplication.quit)
