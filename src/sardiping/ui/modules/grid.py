"""The six module slots, as a grid. Used by the compact window (2 columns) and the full window's dashboard (3)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QGridLayout, QWidget

from ...core.units import format_rate
from ...i18n import tr
from ...models.modules import EMPTY, SLOTS, assign, swap
from ...models.snapshot import Snapshot
from ..bridge import Bridge
from .card import ModuleCard
from .catalog import ACTIONS, REPAIR_RESULT, REPAIRS, View, ago, render

PHASES = {
    "ping": "Latence",
    "down": "Descendant",
    "up": "Montant",
    "download": "Téléchargement",
    "diagnostic": "Diagnostic",
}


def action_view(kind: str, bridge: Bridge, now: float) -> View:
    """The value and caption of an action card: progress while it runs, else the last result."""
    if kind in REPAIRS:
        return repair_view(REPAIRS[kind], bridge, now)
    op = bridge.runner.active()
    if op is not None and op.kind == kind:
        pct = round(op.fraction * 100) if op.total_bytes is None else round(op.bytes / op.total_bytes * 100)
        rate = f"{format_rate(op.rate_bps)} · " if op.rate_bps else ""
        return View(f"{tr(PHASES.get(op.phase, 'En cours'))} {pct} %", rate + tr("clic : annuler"), "warn")
    if kind == "diagnostic":
        report = bridge.runner.last_report()
        return View(tr("Lancer"), report.verdict if report else tr("Cliquer pour lancer"))
    last = bridge.last_results.get(kind)
    if last is None:
        return View(tr("Lancer"), tr("Cliquer pour lancer"))
    if kind == "download":
        return View(tr("Lancer"), f"{format_rate(last.down_bps)} · {ago(last.ts, now)}")
    parts = [f"↓ {format_rate(last.down_bps)}"] if last.down_bps else []
    parts += [f"↑ {format_rate(last.up_bps)}"] if last.up_bps else []
    return View(tr("Lancer"), " ".join(parts) + f" · {ago(last.ts, now)}")


def module_view(module_id: str, bridge: Bridge, snap: Snapshot) -> View:
    """What the card of a module shows now: an action's progress or last result, else the module's own figure."""
    if module_id in ACTIONS:
        return action_view(ACTIONS[module_id], bridge, snap.ts)
    return render(module_id, snap, bridge.settings)


def repair_view(scope: str, bridge: Bridge, now: float) -> View:
    """A « Redémarrer » card: what it does, then « En cours » while it runs, then how the last one ended."""
    state, when = bridge.repairs.get(scope, ("", 0.0))
    if state == "running":
        return View(tr("En cours"), tr("patientez…"), "warn")
    if not state:
        return View(tr("Lancer"), tr("coupe quelques secondes"))
    return View(tr("Lancer"), f"{tr(REPAIR_RESULT[state][0])} · {ago(when, now)}", "" if state == "ok" else "warn")


class ModuleGrid(QWidget):
    action_requested = Signal(str)  # kind: full | down | up | download | diagnostic
    module_opened = Signal(str)  # a monitoring module was clicked

    def __init__(self, bridge: Bridge, columns: int = 2, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge, self.columns = bridge, columns
        self.cards = [ModuleCard(i, columns, self) for i in range(SLOTS)]
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for i, card in enumerate(self.cards):
            layout.addWidget(card, i // columns, i % columns)
            card.clicked.connect(self._clicked)
            card.menu_requested.connect(self._pick)
            card.moved.connect(self._moved)
        self.refresh(bridge.snapshot)

    @property
    def layout_ids(self) -> list[str]:
        return self.bridge.settings.compact_layout

    def refresh(self, snap: Snapshot) -> None:
        for card, module_id in zip(self.cards, self.layout_ids, strict=True):
            if module_id == EMPTY:
                card.show_module(EMPTY, None)
            else:
                card.show_module(module_id, module_view(module_id, self.bridge, snap))

    # --- interaction -----------------------------------------------------------------------------------------
    def _clicked(self, slot: int) -> None:
        module_id = self.layout_ids[slot]
        if module_id == EMPTY:
            self._pick(slot)
        elif module_id in ACTIONS:
            self.action_requested.emit(ACTIONS[module_id])
        else:
            self.module_opened.emit(module_id)

    def _moved(self, source: int, target: int) -> None:
        self.bridge.set_layout(swap(self.layout_ids, source, target))
        self.refresh(self.bridge.snapshot)
        self.cards[target].setFocus()

    def _pick(self, slot: int) -> None:
        from .picker import ModulePicker  # the picker reads this module's action_view: imported here, not at the top

        picker = ModulePicker(self.bridge, slot, self.window())
        if picker.exec() == QDialog.DialogCode.Accepted and picker.chosen is not None:
            self.choose(slot, picker.chosen)

    def choose(self, slot: int, module_id: str) -> None:
        self.bridge.set_layout(assign(self.layout_ids, slot, module_id))
        self.refresh(self.bridge.snapshot)
