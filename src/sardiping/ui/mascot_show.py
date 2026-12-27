"""Click the mascot in the full window: its fish leaves the gauge, shows up around the window, comes back.

``core/mascotshow.py`` decides where everything is; this file draws it: the mascot label turns into the empty gauge
(the needle swings, as in the supplied animation) and a transparent layer over the whole window paints the fish and the
waves. The layer never takes a click, and anything that changes the window (resize, hide) ends the show on the spot.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QMouseEvent, QPainter, QPaintEvent, QPixmap, QRegion
from PySide6.QtWidgets import QLabel, QWidget

from ..core.mascotshow import CELLS_FISH, CELLS_WAVE, GROW, Frame, Logo, Piece, Show
from ..paths import asset

# Where things are in ``branding/mascot.webp`` (512 x 512), measured on the art: its cells are 8.64 px wide.
SIZE = 512.0
CELL = 8.64
FISH = (74.9 + 19 * CELL, 179.0 + 16 * CELL)  # centre of the fish
WAVES = ((36.6, 291.0), (476.4, 291.0))  # centres of the left and the right wave
RING = (255.5, 286.0, 358.0)  # centre and diameter of the gauge
SPARKLES = ((58, 162, 26, 26), (437, 377, 26, 26))  # left, top, width, height: kept in the empty logo
FRAME = 120  # one picture of the gauge in ``show/gauge.png`` (6 per row, 30 in all, 100 ms each)
FRAMES, PER_ROW, FRAME_S = 30, 6, 0.1
UP = 8  # the sprites are drawn one pixel per art cell: blown up here, then scaled smoothly like the logo is
TICK_MS = 16


@dataclass
class Art:
    fish: QPixmap
    wave: QPixmap
    gauge: list[QPixmap]


def load_art() -> Art | None:
    fish, wave, sheet = (QPixmap(str(asset("branding", "show", f"{name}.png"))) for name in ("fish", "wave", "gauge"))
    if fish.isNull() or wave.isNull() or sheet.isNull():
        return None  # the show is a decoration: without its pictures, a click does nothing

    def up(pixmap: QPixmap) -> QPixmap:
        return pixmap.scaled(
            pixmap.width() * UP,
            pixmap.height() * UP,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )

    frames = [sheet.copy(QRect(n % PER_ROW * FRAME, n // PER_ROW * FRAME, FRAME, FRAME)) for n in range(FRAMES)]
    return Art(up(fish), up(wave), frames)


class Overlay(QWidget):
    """Paints the pieces over the whole window; clicks go through."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        self.art: Art | None = None
        self.cell = 1.0
        self.pieces: tuple[Piece, ...] = ()

    def _rect(self, piece: Piece) -> QRectF:
        cells = CELLS_FISH if piece.kind == "fish" else CELLS_WAVE
        w, h = cells[0] * self.cell * piece.scale, cells[1] * self.cell * piece.scale
        return QRectF(piece.x - w / 2, piece.y - h / 2, w, h)

    def show_pieces(self, pieces: tuple[Piece, ...]) -> None:
        dirty = QRegion()
        for piece in (*self.pieces, *pieces):  # where they were and where they are: nothing else is repainted
            dirty = dirty.united(self._rect(piece).toAlignedRect().adjusted(-3, -3, 3, 3))
        self.pieces = pieces
        self.update(dirty)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        if self.art is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for piece in self.pieces:
            pixmap = self.art.fish if piece.kind == "fish" else self.art.wave
            painter.save()
            painter.setOpacity(piece.opacity)
            painter.translate(piece.x, piece.y)
            if piece.flip:
                painter.scale(-1, 1)
            target = self._rect(piece).translated(-piece.x, -piece.y)
            painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
            painter.restore()
        painter.end()


class MascotShow(QObject):
    def __init__(self, window: QWidget, mascot: QLabel, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(window)
        self.window_, self.mascot, self.clock = window, mascot, clock
        self.running = False
        self._art: Art | None = None
        self._overlay: Overlay | None = None
        self._show: Show | None = None
        self._original, self._sparkles = QPixmap(), QPixmap()  # the logo as it was, and its sparkles alone
        self._frame_key: tuple[int, int] | None = None
        self._t0 = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(lambda: self.render(self.clock() - self._t0))
        mascot.setCursor(Qt.CursorShape.PointingHandCursor)
        mascot.installEventFilter(self)
        window.installEventFilter(self)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        kind = event.type()
        if obj is self.mascot and kind == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton and self.mascot.rect().contains(event.position().toPoint()):
                self.start()
        elif obj is self.window_ and self.running and kind in (QEvent.Type.Resize, QEvent.Type.Hide):
            self.stop()  # the places it planned no longer exist
        return False

    def start(self, seed: int | None = None) -> None:
        pixmap = self.mascot.pixmap()
        if self.running or pixmap.isNull():
            return
        self._art = self._art or load_art()
        if self._art is None:
            return
        window, k = self.window_, pixmap.width() / SIZE
        origin = self.mascot.mapTo(
            window,
            QPoint((self.mascot.width() - pixmap.width()) // 2, (self.mascot.height() - pixmap.height()) // 2),
        )

        def at(point: tuple[float, float]) -> tuple[float, float]:
            return origin.x() + point[0] * k, origin.y() + point[1] * k

        logo = Logo(at(FISH), at(WAVES[0]), at(WAVES[1]), CELL * k)
        nav = self.mascot.parentWidget() or self.mascot
        half_w, half_h = CELLS_FISH[0] * logo.cell * GROW / 2, CELLS_FISH[1] * logo.cell * GROW / 2
        left = nav.mapTo(window, QPoint(nav.width(), 0)).x() + 16
        area = (left + half_w, 60 + half_h, window.width() - 16 - half_w, window.height() - 16 - half_h)
        if seed is None:
            seed = random.randrange(1 << 30)  # an animation seed, nothing to protect  # nosec B311
        self._show = Show(logo, area, seed)
        self._original, self._sparkles = pixmap, self._sparkle_layer(pixmap)
        self._frame_key = None
        if self._overlay is None:
            self._overlay = Overlay(window)
        self._overlay.art, self._overlay.cell = self._art, logo.cell
        self._overlay.setGeometry(window.rect())
        self._overlay.show()
        self._overlay.raise_()
        self.running, self._t0 = True, self.clock()
        self._timer.start()
        self.render(0.0)

    def render(self, t: float) -> None:
        if not self.running or self._show is None or self._overlay is None or self._art is None:
            return
        if t >= self._show.duration:
            self.stop()
            return
        frame: Frame = self._show.at(t)
        self._set_logo(frame.empty, int(t / FRAME_S) % FRAMES)
        self._overlay.show_pieces(frame.pieces)

    def stop(self) -> None:
        self._timer.stop()
        if self.running:
            self.running = False
            self.mascot.setPixmap(self._original)
            if self._overlay is not None:
                self._overlay.show_pieces(())
                self._overlay.hide()

    @staticmethod
    def _sparkle_layer(logo: QPixmap) -> QPixmap:
        """The two sparkles of the logo alone: they stay when the fish has left."""
        source = QPixmap(str(asset("branding", "mascot.webp")))
        layer = QPixmap(source.size())
        layer.fill(Qt.GlobalColor.transparent)
        painter = QPainter(layer)
        for x, y, w, h in SPARKLES:
            painter.drawPixmap(x, y, source, x, y, w, h)
        painter.end()
        return layer.scaled(
            logo.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
        )

    def _set_logo(self, empty: float, picture: int) -> None:
        """The logo, ``empty`` of the way to the empty gauge (cross-faded: the label is repainted only when it changed)."""
        key = (round(empty * 40), picture if empty > 0 else -1)
        if key == self._frame_key or self._art is None:
            return
        self._frame_key = key
        if empty <= 0:
            self.mascot.setPixmap(self._original)
            return
        image = QPixmap(self._original.size())
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(1 - empty)
        painter.drawPixmap(0, 0, self._original)
        painter.setOpacity(empty)
        painter.drawPixmap(0, 0, self._sparkles)
        k = image.width() / SIZE
        ring = self._art.gauge[picture]
        painter.drawPixmap(
            QRectF((RING[0] - RING[2] / 2) * k, (RING[1] - RING[2] / 2) * k, RING[2] * k, RING[2] * k),
            ring,
            QRectF(ring.rect()),
        )
        painter.end()
        self.mascot.setPixmap(image)
