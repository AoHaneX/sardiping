"""The window that picks the module of a slot: every module as a live preview, in its category. A click picks it."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QPaintEvent
from PySide6.QtWidgets import QDialog, QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from ...i18n import tr
from ...models.modules import CATEGORIES, EMPTY, MODULES
from ..bridge import Bridge
from ..theme import paint_window, style_title
from ..widgets import TitleBar, button, label, repolish, tool_button
from .card import ModuleCard
from .grid import module_view

COLUMNS = 3
WIDTH = 590


class ModulePicker(QDialog):
    """``chosen`` is the module identifier clicked (``""`` for « Vider l'emplacement »), ``None`` when cancelled."""

    def __init__(self, bridge: Bridge, slot: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge, self.slot = bridge, slot
        self.chosen: str | None = None
        self.setWindowTitle(tr("Choisir un module"))
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("QDialog { background: transparent; }")  # paintEvent draws the rounded window
        current = bridge.settings.compact_layout[slot]
        snap = bridge.snapshot

        title = label(tr("Emplacement {n} : choisir un module").format(n=slot + 1))
        style_title(title, 17)
        titlebar = TitleBar()
        bar = QHBoxLayout(titlebar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(title)
        bar.addStretch(1)
        close = tool_button("close", tr("Annuler"), self.reject)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the first card gets the keyboard focus, not the close button
        bar.addWidget(close)
        hint = label(
            tr(
                "Cliquez sur l'aperçu à afficher ici (valeurs de maintenant). Un module déjà affiché ailleurs échange sa place."
            ),
            muted=True,
            role="small",
        )

        inner = QWidget()
        body = QVBoxLayout(inner)
        body.setContentsMargins(0, 0, 8, 0)
        body.setSpacing(6)
        self.cards: dict[str, ModuleCard] = {}
        for key, name in CATEGORIES:
            body.addWidget(label(tr(name), role="section"))
            grid = QGridLayout()
            grid.setSpacing(8)
            for n, info in enumerate(m for m in MODULES if m.category == key):
                card = ModuleCard(n, COLUMNS, inner, preview=True)
                card.show_module(info.id, module_view(info.id, bridge, snap))
                card.setProperty("current", info.id == current)
                repolish(card)
                card.clicked.connect(lambda _slot, m=info.id: self._choose(m))
                grid.addWidget(card, n // COLUMNS, n % COLUMNS)
                self.cards[info.id] = card
            body.addLayout(grid)
            body.addSpacing(6)
        body.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)

        self.empty = button(tr("Vider l'emplacement"), slot=lambda: self._choose(EMPTY))
        self.empty.setEnabled(current != EMPTY)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 12)
        layout.setSpacing(8)
        layout.addWidget(titlebar)
        layout.addWidget(hint)
        layout.addWidget(scroll, 1)
        layout.addLayout(_row(self.empty, button(tr("Annuler"), slot=self.reject)))
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(WIDTH, min(640, screen.height() - 80))

    def _choose(self, module_id: str) -> None:
        self.chosen = module_id
        self.accept()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        paint_window(self, self.bridge.settings.illustrations)


def _row(left: QWidget, right: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addWidget(left)
    row.addStretch(1)
    row.addWidget(right)
    return row
