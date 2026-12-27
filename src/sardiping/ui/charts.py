"""Small QPainter charts: latency, used download / upload, loss and recent interruptions. No chart library.

``chart_data`` reads the engine's memory buffer (what the engine collects even while no window is open);
``ChartWidget`` only draws what it is given.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core.units import format_rate
from ..i18n import tr
from ..services.monitor import MonitorEngine
from .theme import DANGER, tokens

KINDS = (("latency", "Latence"), ("down", "Descendant"), ("up", "Montant"), ("loss", "Pertes"), ("outages", "Coupures"))


def nice_ceiling(value: float, floor: float) -> float:
    """The next 1, 2 or 5 times a power of ten above ``value`` (at least ``floor``): a readable top of the scale."""
    value = max(value, floor)
    magnitude = 10 ** math.floor(math.log10(value))
    return next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= value)


def chart_data(
    engine: MonitorEngine, kind: str, seconds: int
) -> tuple[list[tuple[float, float | None]], list[tuple[float, float]]]:
    """``(points, interruption bands)`` of the last ``seconds`` seconds."""
    now = engine.clock.wall()
    if kind == "outages":
        return [], [(max(o.start, now - seconds), o.end or now) for o in engine.recent_outages(seconds)]
    return engine.series(kind, seconds), []


def axis_label(kind: str, value: float) -> str:
    if kind == "latency":
        return f"{value:.0f} ms"
    if kind == "loss":
        return f"{value:.0f} %"
    return format_rate(value)


class ChartWidget(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind, self.seconds, self.now = "latency", 600, 0.0
        self.points: list[tuple[float, float | None]] = []
        self.bands: list[tuple[float, float]] = []
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName(tr("Graphique en temps réel"))

    def set_data(
        self,
        kind: str,
        points: list[tuple[float, float | None]],
        bands: list[tuple[float, float]],
        seconds: int,
        now: float,
    ) -> None:
        self.kind, self.points, self.bands, self.seconds, self.now = kind, points, bands, seconds, now
        values = [v for _, v in points if v is not None]
        self.setToolTip(
            "" if not values else tr("Dernière valeur : {v}").format(v=axis_label(kind, points[-1][1] or values[-1]))
        )
        self.update()

    def _x(self, ts: float, plot: QRectF) -> float:
        return plot.left() + plot.width() * min(1.0, max(0.0, (ts - (self.now - self.seconds)) / self.seconds))

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        plot = QRectF(60, 6, self.width() - 68, self.height() - 24)
        grid, muted, accent = (
            QColor(tokens("border.panel")),
            QColor(tokens("text.secondary")),
            QColor(tokens("text.accent")),
        )
        painter.setPen(muted)
        small = painter.font()
        small.setPixelSize(10)
        painter.setFont(small)
        span = f"{self.seconds // 60} min" if self.seconds >= 120 else f"{self.seconds} s"
        painter.drawText(QRectF(plot.left(), plot.bottom() + 4, 120, 14), Qt.AlignmentFlag.AlignLeft, "-" + span)
        painter.drawText(
            QRectF(plot.right() - 120, plot.bottom() + 4, 120, 14), Qt.AlignmentFlag.AlignRight, tr("maintenant")
        )
        values = [v for _, v in self.points if v is not None]

        if self.kind == "outages":
            painter.setPen(QPen(grid, 1))
            painter.drawRect(plot)
            painter.setPen(muted)
            if not self.bands:
                painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, tr("Aucune coupure sur la période"))
            for start, end in self.bands:
                x1, x2 = self._x(start, plot), self._x(end, plot)
                painter.fillRect(QRectF(x1, plot.top(), max(3.0, x2 - x1), plot.height()), QColor(DANGER))
            return

        floor = {"latency": 50.0, "loss": 10.0}.get(self.kind, 1_000_000 / 8)  # at least 50 ms, 10 %, 1 Mb/s
        top = nice_ceiling(max(values, default=0.0) * 1.15, floor)
        for i in range(3):  # three horizontal rules with their values
            y = plot.bottom() - plot.height() * i / 2
            painter.setPen(QPen(grid, 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(muted)
            painter.drawText(QRectF(0, y - 7, 56, 14), Qt.AlignmentFlag.AlignRight, axis_label(self.kind, top * i / 2))
        for start, end in self.bands:
            painter.fillRect(
                QRectF(
                    self._x(start, plot), plot.top(), max(2.0, self._x(end, plot) - self._x(start, plot)), plot.height()
                ),
                QColor(255, 107, 129, 50),
            )
        if not self.points:
            painter.setPen(muted)
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, tr("En attente de mesures…"))
            return

        def y_of(value: float) -> float:
            return plot.bottom() - plot.height() * min(value / top, 1.0)

        path, run = QPainterPath(), False  # a lost probe breaks the line: nothing is drawn at 0 ms
        lost: list[float] = []
        for ts, value in self.points:
            if value is None:
                run = False
                lost.append(self._x(ts, plot))
                continue
            point = QPointF(self._x(ts, plot), y_of(value))
            path.lineTo(point) if run else path.moveTo(point)
            run = True
        if self.kind in ("down", "up"):
            fill = QPolygonF([QPointF(plot.left(), plot.bottom())])
            for ts, value in self.points:
                fill.append(QPointF(self._x(ts, plot), y_of(value or 0.0)))
            fill.append(QPointF(self._x(self.points[-1][0], plot), plot.bottom()))
            painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 45))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(fill)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(accent, 1.6))
        painter.drawPath(path)
        painter.setPen(QPen(QColor(DANGER), 1.4))
        for x in lost[-120:]:  # lost probes: a red tick on the floor of the chart
            painter.drawLine(QPointF(x, plot.bottom() - 6), QPointF(x, plot.bottom()))
