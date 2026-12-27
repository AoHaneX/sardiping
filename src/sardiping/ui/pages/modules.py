"""Modules: every module of the compact window at once, with the figures of now. A module framed here is on the compact
window; an action card starts its action, as in the compact window. Nothing here changes the compact window's layout."""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from ...i18n import tr
from ...models.modules import CATEGORIES, MODULES
from ...models.snapshot import Snapshot
from ..actions import trigger
from ..bridge import Bridge
from ..modules.card import ModuleCard
from ..modules.catalog import ACTIONS
from ..modules.grid import module_view
from ..widgets import label, repolish

COLUMNS = 3  # three cards still fit the full window at its smallest width


class ModulesPage(QWidget):
    def __init__(self, bridge: Bridge) -> None:
        super().__init__()
        self.bridge = bridge
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(
            label(
                tr(
                    "Tous les modules que la fenêtre compacte peut afficher, avec les valeurs de maintenant. "
                    "Ceux qui sont encadrés y sont déjà. Un clic sur une action la lance."
                ),
                muted=True,
                role="small",
            )
        )
        self.cards: dict[str, ModuleCard] = {}
        for key, name in CATEGORIES:
            layout.addSpacing(6)
            layout.addWidget(label(tr(name), role="section"))
            grid = QGridLayout()
            grid.setSpacing(8)
            for n, info in enumerate(m for m in MODULES if m.category == key):
                card = ModuleCard(n, COLUMNS, self, preview=True)
                card.clicked.connect(lambda _slot, m=info.id: self._clicked(m))
                grid.addWidget(card, n // COLUMNS, n % COLUMNS)
                self.cards[info.id] = card
            layout.addLayout(grid)
        layout.addStretch(1)
        bridge.snapshot_ready.connect(lambda snap: self.refresh(snap) if self.isVisible() else None)
        bridge.operation_changed.connect(lambda _op: self.refresh(bridge.snapshot))
        bridge.settings_changed.connect(lambda: self.refresh(bridge.snapshot))
        self.refresh(bridge.snapshot)

    def refresh(self, snap: Snapshot) -> None:
        shown = set(self.bridge.settings.compact_layout)
        for module_id, card in self.cards.items():
            card.show_module(module_id, module_view(module_id, self.bridge, snap))
            if card.property("current") != (module_id in shown):
                card.setProperty("current", module_id in shown)
                repolish(card)

    def _clicked(self, module_id: str) -> None:
        if module_id in ACTIONS:
            trigger(self.bridge, ACTIONS[module_id], self)
