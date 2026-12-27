"""Notification-area icon: open the windows, pause or resume the monitoring, launch a speed test, quit."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..i18n import tr
from ..models.snapshot import Snapshot
from ..paths import asset
from .modules.catalog import state_text
from .theme import app_icon


class TrayController(QObject):
    open_compact = Signal()
    open_full = Signal()
    toggle_pause = Signal()
    run_speedtest = Signal()
    quit_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        icon = QIcon()
        for size in (16, 24, 32):
            icon.addFile(str(asset("branding", f"tray-{size}.png")))
        self.icon = QSystemTrayIcon(icon, self)
        self.paused = False
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self._rebuild)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        self._rebuild()

    @property
    def available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_compact.emit()

    def message(self, title: str, text: str) -> None:
        if self.icon.isVisible():
            self.icon.showMessage(title, text, app_icon(), 7000)  # the mascot, also inside the notification

    def update(self, snap: Snapshot) -> None:
        self.paused = snap.paused
        text = f"SardiPing — {state_text(snap)[0]}"
        if text != self.icon.toolTip():
            self.icon.setToolTip(text)

    def _rebuild(self) -> None:
        menu = self.menu
        menu.clear()
        menu.addAction(tr("Ouvrir la fenêtre compacte"), self.open_compact.emit)
        menu.addAction(tr("Ouvrir la fenêtre complète"), self.open_full.emit)
        menu.addSeparator()
        menu.addAction(
            tr("Reprendre la surveillance") if self.paused else tr("Mettre la surveillance en pause"),
            self.toggle_pause.emit,
        )
        menu.addAction(tr("Lancer un test de débit"), self.run_speedtest.emit)
        menu.addSeparator()
        menu.addAction(tr("Quitter SardiPing"), self.quit_requested.emit)
