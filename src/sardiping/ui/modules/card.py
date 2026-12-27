"""One module slot: a title, a value, a caption. Click runs/opens it; the ⋯ button or a right click replaces it;
dragging it onto another slot swaps the two; Ctrl+arrows move it from the keyboard; Enter or Space clicks it.
An empty slot is a big «+» that opens the choice. ``preview=True`` is the same card inside the module picker: it only
shows, and a click picks it."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QDrag, QDragEnterEvent, QDropEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from ...i18n import tr
from ...models.modules import EMPTY, MODULES
from ..widgets import ElidedLabel, repolish, set_tone
from .catalog import ACTIONS, View

MIME = "application/x-sardiping-slot"
TITLES = {m.id: m.title for m in MODULES}
ABOUT = {m.id: m.about for m in MODULES}
TIP_WIDTH = 340
COLUMNS_STEP: dict[int, int] = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}


class ModuleCard(QFrame):
    clicked = Signal(int)
    menu_requested = Signal(int)
    moved = Signal(int, int)  # from slot, to slot

    def __init__(self, slot: int, columns: int = 2, parent: QWidget | None = None, preview: bool = False) -> None:
        super().__init__(parent)
        self.slot, self.columns, self.module_id, self.preview = slot, columns, EMPTY, preview
        self.setObjectName("card")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(not preview)
        self.setMinimumSize(168, 76)
        self._press: QPoint | None = None
        self.title = ElidedLabel("small")
        self.config = QToolButton()
        self.config.setText("...")
        self.config.setProperty("role", "flat")
        self.config.setToolTip(tr("Remplacer ce module"))
        self.config.setAccessibleName(tr("Remplacer ce module"))
        self.config.setCursor(Qt.CursorShape.PointingHandCursor)
        self.config.clicked.connect(lambda: self.menu_requested.emit(self.slot))
        self.value = ElidedLabel("stat")
        self.caption = ElidedLabel("small")
        for part in (self.title, self.value, self.caption):
            part.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents
            )  # the card's tooltip covers the whole card
        self._detail = ""
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.title, 1)
        top.addWidget(self.config)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 4, 8)
        layout.setSpacing(0)
        layout.addLayout(top)
        layout.addWidget(self.value)
        layout.addWidget(self.caption)
        if preview:
            self.config.hide()
        else:
            self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.customContextMenuRequested.connect(lambda _pos: self.menu_requested.emit(self.slot))

    # --- content ---------------------------------------------------------------------------------------------
    def show_module(self, module_id: str, view: View | None) -> None:
        self.module_id = module_id
        empty = module_id == EMPTY
        action = module_id in ACTIONS
        for name, on in (("empty", empty), ("action", action)):
            if self.property(name) != on:
                self.setProperty(name, on)
                repolish(self)
                repolish(self.value)  # its style depends on the card's properties (the big «+» of an empty slot)
        for part in (self.title, self.caption):
            part.setVisible(not empty)
        self.config.setVisible(not empty and not self.preview)
        self.value.setAlignment(
            Qt.AlignmentFlag.AlignCenter if empty else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.setToolTip(tr("Ajouter un module") if empty else "")
        if empty:
            self.value.setText("+")
            set_tone(self.value, "")
            self.setAccessibleName(tr("Emplacement vide : ajouter un module"))
        elif view is not None:
            self.title.setText(TITLES[module_id])
            self.value.setText(view.value)
            self._detail = view.detail
            self.caption.setText(view.caption)
            set_tone(self.value, view.tone)
            self.setAccessibleName(f"{TITLES[module_id]} : {view.detail or view.value}, {view.caption}")

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and self.module_id != EMPTY:
            self.setToolTip(self._tip())  # made when asked: the texts may have been cut by the card's width since
        return super().event(event)

    def _tip(self) -> str:
        """Name, then what it means for someone who is no expert; then what the card shows if it cannot show it whole."""
        paragraphs = [f"<b>{escape(TITLES[self.module_id])}</b>", escape(tr(ABOUT[self.module_id]))]
        if self._detail:
            paragraphs.append(escape(self._detail))
        elif any(QLabel.text(part) != part.text() for part in (self.value, self.caption)):
            paragraphs.append(escape(f"{self.value.text()} · {self.caption.text()}"))
        body = "".join(f'<p style="margin:0 0 4px 0">{text}</p>' for text in paragraphs)
        return f'<table width="{TIP_WIDTH}"><tr><td>{body}</td></tr></table>'  # wide enough for two lines of text

    # --- mouse: click or drag ----------------------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
            self.setFocus()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return
        if (event.position().toPoint() - self._press).manhattanLength() < QApplication.startDragDistance():
            return
        self._press = None
        if self.module_id == EMPTY or self.preview:
            return
        mime = QMimeData()
        mime.setData(MIME, str(self.slot).encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self.grab().scaledToWidth(120))
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if (
            self._press is not None
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit(self.slot)
        self._press = None

    # --- drops -------------------------------------------------------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()
            self.setProperty("drop", True)
            repolish(self)

    def dragLeaveEvent(self, _event: QEvent) -> None:  # noqa: N802
        self.setProperty("drop", False)
        repolish(self)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self.dragLeaveEvent(event)
        source = int(bytes(event.mimeData().data(MIME).data()).decode() or -1)
        if source >= 0 and source != self.slot:
            event.acceptProposedAction()
            self.moved.emit(source, self.slot)

    # --- keyboard ----------------------------------------------------------------------------------------------
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key, ctrl = event.key(), bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self.slot)
        elif key in (Qt.Key.Key_Menu, Qt.Key.Key_F10) and (
            key == Qt.Key.Key_Menu or event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.menu_requested.emit(self.slot)
        elif ctrl and key in (*COLUMNS_STEP, Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = COLUMNS_STEP.get(key, -self.columns if key == Qt.Key.Key_Up else self.columns)
            target = self.slot + step
            parent = self.parentWidget()
            layout = parent.layout() if parent is not None else None
            if (
                layout is not None
                and 0 <= target < layout.count()
                and (key not in COLUMNS_STEP or target // self.columns == self.slot // self.columns)
            ):
                self.moved.emit(self.slot, target)
        else:
            super().keyPressEvent(event)
