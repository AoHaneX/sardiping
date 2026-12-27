"""Starting and cancelling active measurements from a window: one place, so both windows behave the same.

A refusal (no server configured, budget reached, test already running) is a question for the user, so it opens the
common error dialog; an ordinary network outage never does.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ..core.units import format_bytes
from ..i18n import tr
from ..services.actions import ActionError
from .bridge import Bridge
from .errors import show_error
from .modules.catalog import REPAIRS
from .widgets import label

PRESETS_MB = (10, 100, 500, 1000)


class DownloadDialog(QDialog):
    """Pick the volume of a real download test and see what it will consume before it starts."""

    def __init__(self, bridge: Bridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Test de téléchargement réel"))
        self.bridge = bridge
        s = bridge.settings
        server = s.chosen_server()
        self.volume = QComboBox()
        for mb in PRESETS_MB:
            self.volume.addItem(format_bytes(mb * 1_000_000), mb)
        self.volume.addItem(tr("Personnalisé"), 0)
        self.custom = QDoubleSpinBox()
        self.custom.setRange(1, s.download_budget_mb)
        self.custom.setDecimals(0)
        self.custom.setSuffix(" Mo")
        self.custom.setValue(min(250, s.download_budget_mb))
        self.url = QLineEdit()
        self.url.setPlaceholderText(server.name if server else tr("aucun serveur configuré"))
        self.url.setAccessibleName(tr("Adresse du fichier (facultatif)"))
        self.summary = label(muted=True)
        form = QFormLayout()
        form.addRow(tr("Volume"), self.volume)
        form.addRow(tr("Volume personnalisé"), self.custom)
        form.addRow(tr("Source (adresse https, facultatif)"), self.url)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Lancer le test"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Annuler"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.summary)
        layout.addWidget(buttons)
        self.volume.currentIndexChanged.connect(self._update)
        self.custom.valueChanged.connect(self._update)
        self._update()

    def size_mb(self) -> float:
        return float(self.volume.currentData() or self.custom.value())

    def _update(self) -> None:
        self.custom.setEnabled(self.volume.currentData() == 0)
        left = self.bridge.settings.daily_budget_mb * 1_000_000 - self.bridge.runner.used_today()
        self.summary.setText(
            tr("Ce test télécharge {v} de données, sans les enregistrer. Budget du jour restant : {left}.").format(
                v=format_bytes(self.size_mb() * 1_000_000), left=format_bytes(max(0, left))
            )
        )


def trigger(bridge: Bridge, kind: str, parent: QWidget | None = None) -> None:
    """Click on an action: cancel the running one of the same kind, else start (asking the volume for a download)."""
    if kind in REPAIRS:
        bridge.repair(REPAIRS[kind])  # Windows' consent prompt is the confirmation
        return
    running = bridge.runner.active()
    if running is not None:
        if running.kind == kind:
            bridge.runner.cancel(running.id)
        else:
            show_error(
                parent,
                tr("Un autre test est déjà en cours. Attendez sa fin ou annulez-le."),
                title=tr("Test impossible"),
            )
        bridge.poll()
        return
    size_mb, url = None, ""
    if kind == "download":
        dialog = DownloadDialog(bridge, parent)
        if not dialog.exec():
            return
        size_mb, url = dialog.size_mb(), dialog.url.text().strip()
    try:
        bridge.runner.start(kind, size_mb=size_mb, url=url)
    except ActionError as error:
        show_error(parent, error.message, title=tr("Test impossible"))
    bridge.poll()
