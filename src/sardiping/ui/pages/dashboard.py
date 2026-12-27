"""Dashboard: the verdict in words, the six modules of the compact window (bigger), the live chart."""

from __future__ import annotations

from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QVBoxLayout, QWidget

from ...core.units import format_ms, format_pct
from ...i18n import tr
from ...models.snapshot import Snapshot
from ..actions import trigger
from ..bridge import Bridge
from ..charts import KINDS, ChartWidget, chart_data
from ..modules.catalog import state_text
from ..modules.grid import ModuleGrid
from ..theme import style_title
from ..widgets import Panel, button, label, set_tone

RANGES = ((300, "5 min"), (1800, "30 min"))


class DashboardPage(QWidget):
    def __init__(self, bridge: Bridge) -> None:
        super().__init__()
        self.bridge, self.seconds = bridge, 300
        self.state = label(wrap=False)
        style_title(self.state, 24)
        self.reasons = label(muted=True)
        self.details = label(muted=True)
        status = Panel()
        status.add(self.state)
        status.add(self.reasons)
        status.add(self.details)

        self.grid = ModuleGrid(bridge, 3)
        self.grid.action_requested.connect(lambda kind: trigger(bridge, kind, self))
        self.grid.module_opened.connect(self._open_chart)

        self.chart = ChartWidget()
        self.chart.setMinimumHeight(230)
        self.kind_chips, self.range_chips = QButtonGroup(self), QButtonGroup(self)
        chips = QHBoxLayout()
        for key, name in KINDS:
            chip = button(tr(name), "chip")
            chip.setCheckable(True)
            chip.setProperty("kind", key)
            self.kind_chips.addButton(chip)
            chips.addWidget(chip)
        chips.addStretch(1)
        for seconds, name in RANGES:
            chip = button(name, "chip")
            chip.setCheckable(True)
            chip.setChecked(seconds == self.seconds)
            chip.setProperty("seconds", seconds)
            self.range_chips.addButton(chip)
            chips.addWidget(chip)
        self.kind_chips.buttonClicked.connect(lambda chip: self._set_kind(chip.property("kind")))
        self.range_chips.buttonClicked.connect(lambda chip: self._set_range(chip.property("seconds")))
        live = Panel(tr("Évolution en temps réel"))
        live.add(chips)
        live.add(self.chart)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(status)
        layout.addWidget(self.grid)
        layout.addWidget(live, 1)
        bridge.snapshot_ready.connect(
            lambda snap: self.refresh(snap) if self.isVisible() else None
        )  # once a second, if seen
        bridge.operation_changed.connect(lambda _op: self.refresh(bridge.snapshot))
        bridge.settings_changed.connect(lambda: self.refresh(bridge.snapshot))
        self.refresh(bridge.snapshot)

    def _open_chart(self, module_id: str) -> None:
        from ..modules.catalog import CHART_OF

        if kind := CHART_OF.get(module_id):
            self._set_kind(kind)

    def _set_kind(self, kind: str) -> None:
        self.bridge.settings.chart_kind = kind
        self.bridge.save_settings(apply=False)
        self.refresh(self.bridge.snapshot)

    def _set_range(self, seconds: int) -> None:
        self.seconds = int(seconds)
        self.refresh(self.bridge.snapshot)

    def refresh(self, snap: Snapshot) -> None:
        text, tone = state_text(snap)
        self.state.setText(text)
        set_tone(self.state, tone)
        self.reasons.setText(" ".join(snap.reasons) or tr("Aucune anomalie détectée."))
        parts = [
            tr("Interface : {n}").format(n=snap.interface or tr("aucune")),
            tr("Routeur : {s}").format(s=_yes_no(snap.gateway_ok)),
            tr("DNS : {s} ({t})").format(s=_yes_no(snap.dns_ok), t=format_ms(snap.dns_ms)),
            tr("HTTPS : {s}").format(s=_yes_no(snap.https_ok)),
            tr("Destinations joignables : {a}/{b}").format(
                a="—" if snap.external_ok is None else snap.external_ok, b=snap.external_total
            ),
            tr("Disponibilité aujourd'hui : {p}").format(p=format_pct(snap.availability_pct, 2)),
        ]
        self.details.setText("  ·  ".join(parts))
        self.grid.refresh(snap)
        for chip in self.kind_chips.buttons():
            chip.setChecked(chip.property("kind") == self.bridge.settings.chart_kind)
        for chip in self.range_chips.buttons():
            chip.setChecked(chip.property("seconds") == self.seconds)
        if self.isVisible():
            kind = self.bridge.settings.chart_kind
            points, bands = chart_data(self.bridge.engine, kind, self.seconds)
            self.chart.set_data(kind, points, bands, self.seconds, snap.ts)


def _yes_no(value: bool | None) -> str:
    return "—" if value is None else tr("OK") if value else tr("échec")
