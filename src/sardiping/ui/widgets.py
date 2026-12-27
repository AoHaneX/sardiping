"""Shared widgets and helpers. ``paint_framed`` is the template's, ``WheelGuard`` JellyTimer's; the rest is small glue."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..paths import asset
from .theme import tokens


def paint_framed(widget: QWidget, image: QPixmap, corner: tuple[int, int]) -> None:
    """Draw a framed picture in nine parts: corners keep their shape, edges and middle stretch with the window.

    ``corner`` is the (width, height) of a corner in the picture's own pixels; it is scaled to the window's width.
    """
    if image.isNull():
        return
    painter = QPainter(widget)
    w, h, iw, ih = widget.width(), widget.height(), image.width(), image.height()
    scale = w / iw
    cw, ch = min(corner[0] * scale, w / 2), min(corner[1] * scale, h / 2)
    sw, sh = corner
    xs, ys = [0.0, cw, w - cw, float(w)], [0.0, ch, h - ch, float(h)]
    sx, sy = [0, sw, iw - sw, iw], [0, sh, ih - sh, ih]
    for row in range(3):
        for col in range(3):
            target = QRectF(xs[col], ys[row], xs[col + 1] - xs[col], ys[row + 1] - ys[row])
            source = QRectF(sx[col], sy[row], sx[col + 1] - sx[col], sy[row + 1] - sy[row])
            painter.drawPixmap(target, image, source)


class WheelGuard(QObject):
    """Install on the application: spin boxes, combo boxes and sliders react to the wheel only after a mouse click.

    Otherwise the wheel scrolls the page and the pointer passing over a field would change its value by accident.
    A field that merely received the focus (first field of a page, Tab key) does not count: it must be clicked.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._clicked: QWidget | None = None

    @staticmethod
    def _field(widget: QWidget) -> QWidget | None:
        field: QWidget | None = widget
        while field is not None and not isinstance(field, QAbstractSpinBox | QComboBox | QSlider):
            field = None if field.isWindow() else field.parentWidget()  # an open combo list is a window: leave it alone
        return field

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if not isinstance(watched, QWidget):
            return False
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            field = self._field(watched)
            if isinstance(field, QSpinBox | QDoubleSpinBox) and field is not self._clicked:
                QTimer.singleShot(0, field.selectAll)  # after the click placed the cursor: typing replaces the number
            self._clicked = field  # a click anywhere else makes the next field click necessary again
            return False
        if (
            kind == QEvent.Type.FocusIn
            and isinstance(event, QFocusEvent)
            and event.reason() != Qt.FocusReason.MouseFocusReason
        ):
            self._clicked = None  # focus by Tab or by the window opening is not a click
            return False
        if kind != QEvent.Type.Wheel:
            return False
        field = self._field(watched)
        if field is None or field is self._clicked:
            return False
        page = field.parentWidget()
        while page is not None and not isinstance(page, QAbstractScrollArea):
            page = page.parentWidget()
        if page is not None:
            QApplication.sendEvent(page.viewport(), event)  # the page scrolls instead (an ignored wheel is not relayed)
        return True


def label(text: str = "", muted: bool = False, role: str = "", wrap: bool | None = None) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # names are user data: never interpreted as HTML
    if muted:
        widget.setProperty("muted", True)
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(muted if wrap is None else wrap)
    widget.setMinimumWidth(1)  # a long text is clipped, never a horizontal scroll bar
    return widget


def button(text: str, role: str = "", slot: Callable[..., object] | None = None, tip: str = "") -> QPushButton:
    widget = QPushButton(text)
    if role:
        widget.setProperty("role", role)
    if slot:
        widget.clicked.connect(lambda _checked=False: slot())
    if tip:
        widget.setToolTip(tip)
        widget.setAccessibleName(tip)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def repolish(widget: QWidget) -> None:
    """Apply a changed dynamic property (``tone``, ``drop``...) to the stylesheet."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def set_tone(widget: QWidget, tone: str) -> None:
    if widget.property("tone") != tone:
        widget.setProperty("tone", tone)
        repolish(widget)


class Panel(QFrame):
    """Rounded translucent night-blue panel, optionally with a section title."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(14, 12, 14, 12)
        self.body.setSpacing(8)
        if title:
            self.body.addWidget(label(title, role="section"))

    def add(self, widget: QWidget | QLayout) -> None:
        if isinstance(widget, QWidget):
            self.body.addWidget(widget)
        else:
            self.body.addLayout(widget)


def row(*items: QWidget | int | None, spacing: int = 8) -> QHBoxLayout:
    """A horizontal layout: widgets, an int for a fixed gap, None for a stretch."""
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, int):
            layout.addSpacing(item)
        else:
            layout.addWidget(item)
    return layout


class ElidedLabel(QLabel):
    """A one-line label that cuts its text with an ellipsis instead of widening its window (the full text is the tooltip)."""

    def __init__(self, role: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(1)
        if role:
            self.setProperty("role", role)

    def setText(self, text: str) -> None:  # noqa: N802 - Qt API name
        self._full = text
        self.setToolTip(text)
        self._elide()

    def text(self) -> str:
        return self._full

    def _elide(self) -> None:
        shown = QFontMetrics(self.font()).elidedText(self._full, Qt.TextElideMode.ElideRight, max(1, self.width()))
        super().setText(shown)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._elide()


def table(headers: list[str]) -> QTableWidget:
    """A read-only table: whole-row selection, the last column takes the width, no vertical header."""
    widget = QTableWidget(0, len(headers))
    widget.setHorizontalHeaderLabels(headers)
    widget.verticalHeader().setVisible(False)
    widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    widget.setAlternatingRowColors(True)
    widget.horizontalHeader().setStretchLastSection(True)
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    widget.horizontalHeader().setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Stretch)
    return widget


def fill_table(widget: QTableWidget, rows: list[list[str]]) -> None:
    widget.setRowCount(len(rows))
    for r, cells in enumerate(rows):
        for c, text in enumerate(cells):
            widget.setItem(r, c, QTableWidgetItem(text))


class TitleBar(QWidget):
    """The title bar of a frameless window: dragging it moves the window (the system handles snapping)."""

    double_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("titlebar")

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemMove()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()


def tool_button(
    icon_name: str, tip: str, slot: Callable[..., object] | None = None, checkable: bool = False
) -> QToolButton:
    """Icon-only button of the title bar: the shared ReefKit PNG (pin, settings, minimize, close)."""
    widget = QToolButton()
    widget.setIcon(QIcon(str(asset("icons", f"{icon_name}.png"))))
    widget.setIconSize(QSize(20, 20))
    widget.setToolTip(tip)
    widget.setAccessibleName(tip)
    widget.setCheckable(checkable)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot is not None:
        widget.clicked.connect(lambda _checked=False: slot())
    return widget


class StatTile(QFrame):
    """One measure: its name (with a "?" bubble when it is explained), the figure large, a small caption."""

    def __init__(self, name: str, explain: tuple[str, str] | None = None) -> None:
        super().__init__()
        self.setObjectName("tile")
        self.title = tr(explain[0]) if explain else name  # what a screen reader says first
        self.value, self.caption = ElidedLabel("stat"), ElidedLabel("small")
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(label(name, role="small", wrap=False), 1)
        if explain:
            top.addWidget(help_button(tr(explain[0]), tr(explain[1])))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 6, 8)
        layout.setSpacing(0)
        layout.addLayout(top)
        layout.addWidget(self.value)
        layout.addWidget(self.caption)

    def show_value(self, value: str, caption: str, spoken: str = "") -> None:
        self.value.setText(value)
        self.caption.setText(caption)
        self.setAccessibleName(f"{self.title} : {spoken or f'{value}, {caption}'}")


class HelpBubble(QFrame):
    """A speech bubble: the mascot explains a figure in a few lines. Any click outside, or Escape, closes it."""

    WIDTH, TAIL = 380, 10

    def __init__(self, title: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._tail_x, self._above = 30.0, False
        mascot = QLabel()
        mascot.setPixmap(
            QPixmap(str(asset("branding", "mascot.webp"))).scaledToWidth(76, Qt.TransformationMode.SmoothTransformation)
        )
        mascot.setAccessibleName(tr("Mascotte de SardiPing"))
        column = QVBoxLayout()
        column.setSpacing(4)
        column.addWidget(label(title, role="accent", wrap=False))
        column.addWidget(label(text, wrap=True))
        self.body = QHBoxLayout(self)
        self.body.setSpacing(12)
        self.body.addWidget(mascot, 0, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(column, 1)
        self.setFixedWidth(self.WIDTH)

    def show_at(self, anchor: QWidget) -> None:
        """Open under ``anchor`` (above it when the screen is too short), the tail pointing at its middle."""
        centre = anchor.mapToGlobal(anchor.rect().center())
        screen = (QGuiApplication.screenAt(centre) or QGuiApplication.primaryScreen()).availableGeometry()
        self.body.setContentsMargins(14, 14 + self.TAIL, 16, 14)
        height = self.body.totalHeightForWidth(self.WIDTH)
        self._above = centre.y() + anchor.height() // 2 + height > screen.bottom()
        self.body.setContentsMargins(
            14, 14 + (0 if self._above else self.TAIL), 16, 14 + (self.TAIL if self._above else 0)
        )
        self.setFixedHeight(height)
        left = min(max(screen.left() + 6, centre.x() - 30), screen.right() - self.WIDTH - 6)
        self._tail_x = min(max(float(centre.x() - left), 20.0), self.WIDTH - 20.0)  # stays on the bubble
        top = centre.y() - anchor.height() // 2 - height if self._above else centre.y() + anchor.height() // 2
        self.move(left, top)
        self.show()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, tail, x = float(self.width()), float(self.height()), float(self.TAIL), self._tail_x
        top, bottom = (1.0, h - tail - 1) if self._above else (tail + 1, h - 1)
        path = QPainterPath()
        path.addRoundedRect(QRectF(1.0, top, w - 2, bottom - top), 14, 14)
        edge, tip = (bottom, h - 1) if self._above else (top, 1.0)
        arrow = QPainterPath()
        arrow.addPolygon(QPolygonF([QPointF(x - 8, edge), QPointF(x, tip), QPointF(x + 8, edge)]))
        arrow.closeSubpath()
        shape = path.united(arrow)
        painter.fillPath(shape, QColor(tokens("surface.dialog")))
        painter.setPen(QPen(QColor(tokens("border.focus")), 1.5))
        painter.drawPath(shape)


def help_button(title: str, text: str) -> QToolButton:
    """A small round "?" : a click opens the mascot's speech bubble explaining ``title``."""
    widget = QToolButton()
    widget.setText("?")
    widget.setProperty("role", "help")
    widget.setToolTip(tr("Une explication"))
    widget.setAccessibleName(f"{tr('Explication')} : {title}")
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(lambda _checked=False: HelpBubble(title, text, widget).show_at(widget))
    return widget
