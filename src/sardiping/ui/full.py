"""The full window (about 1100 x 750, resizable): navigation on the left, one page on the right.

Frameless like the compact one, with the same ReefKit title bar (drag to move, double-click to maximise, corner to resize).

It reads the same bridge and the same six-module layout as the compact window; opening or closing it never starts or
stops anything. Closing it only hides it. A click on the mascot plays its little escape (``mascot_show.py``).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QPaintEvent, QPixmap, QResizeEvent, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..i18n import tr
from ..models.snapshot import Snapshot
from ..paths import asset
from ..platform.autostart import Autostart
from .bridge import Bridge
from .frameless import FramelessWindow
from .mascot_show import MascotShow
from .modules.catalog import state_text
from .pages.apps import AppsPage
from .pages.dashboard import DashboardPage
from .pages.diagnostic import DiagnosticPage
from .pages.history import HistoryPage
from .pages.modules import ModulesPage
from .pages.settings import SettingsPage
from .pages.speed import SpeedPage
from .theme import app_icon, paint_window, style_title
from .widgets import TitleBar, button, label, set_tone, tool_button

PAGES = (
    ("dashboard", "Tableau de bord"),
    ("speed", "Tests de débit"),
    ("modules", "Modules"),
    ("diagnostic", "Diagnostic"),
    ("history", "Historique"),
    ("apps", "Applications"),
    ("settings", "Paramètres"),
)


class FullWindow(FramelessWindow):
    pin_setting = "full_on_top"
    compact_requested = Signal()
    quit_requested = Signal()

    def __init__(self, bridge: Bridge, autostart: Autostart) -> None:
        super().__init__(bridge)
        self.resize(1100, 750)
        self.setMinimumSize(860, 610)

        logo = label()
        logo.setPixmap(app_icon().pixmap(28, 28))
        brand = label("SardiPing")
        style_title(brand, 18)
        version = label(f"v{__version__}", role="small")
        titlebar = TitleBar()
        titlebar.double_clicked.connect(self._toggle_maximized)
        bar = QHBoxLayout(titlebar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(4)
        bar.addWidget(logo)
        bar.addSpacing(4)
        bar.addWidget(brand)
        bar.addWidget(version)
        bar.addStretch(1)
        bar.addWidget(self.pin)
        bar.addWidget(tool_button("minimize", tr("Réduire"), self.showMinimized))
        bar.addWidget(tool_button("close", tr("Fermer"), self.close))

        self.mascot = label()
        self.mascot.setPixmap(
            QPixmap(str(asset("branding", "mascot.webp"))).scaledToWidth(
                168, Qt.TransformationMode.SmoothTransformation
            )
        )
        self.mascot.setAccessibleName(tr("Mascotte de SardiPing"))
        self.mascot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side = QVBoxLayout()
        side.setSpacing(6)
        self.nav: dict[str, QPushButton] = {}
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self.pages["dashboard"] = DashboardPage(bridge)
        self.pages["speed"] = SpeedPage(bridge)
        self.pages["modules"] = ModulesPage(bridge)
        self.pages["diagnostic"] = DiagnosticPage(bridge)
        self.pages["history"] = HistoryPage(bridge)
        self.pages["apps"] = AppsPage(bridge)
        self.pages["settings"] = SettingsPage(bridge, autostart)
        for number, (key, name) in enumerate(PAGES, 1):
            nav = button(tr(name), "nav", slot=lambda k=key: self.goto(k))
            nav.setCheckable(True)
            nav.setAutoExclusive(True)
            self.nav[key] = nav
            side.addWidget(nav)
            QShortcut(QKeySequence(f"Ctrl+{number}"), self).activated.connect(lambda k=key: self.goto(k))
            page = self.pages[key]
            if key == "settings":
                self.stack.addWidget(page)
            else:
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setFrameShape(QFrame.Shape.NoFrame)
                scroll.setWidget(page)
                self.stack.addWidget(scroll)
        side.addStretch(1)
        side.addWidget(button(tr("Fenêtre compacte"), slot=self.compact_requested.emit))
        side.addWidget(self.mascot)
        nav_box = QWidget()
        nav_box.setFixedWidth(200)
        nav_box.setLayout(side)

        self.title = label()
        style_title(self.title, 22)
        self.pill = label(wrap=False)
        header = QHBoxLayout()
        header.addWidget(self.title)
        header.addStretch(1)
        header.addWidget(self.pill)
        right = QVBoxLayout()
        right.setSpacing(10)
        right.addLayout(header)
        right.addWidget(self.stack, 1)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(nav_box)
        body.addLayout(right, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(titlebar)
        layout.addLayout(body, 1)
        self.grip = QSizeGrip(self)  # a frameless window has no border to drag: the corner resizes it
        self.mascot_show = MascotShow(self, self.mascot)
        self.setFocus()
        bridge.snapshot_ready.connect(self._status)
        self.goto("dashboard")
        self._status(bridge.snapshot)

    def goto(self, key: str) -> None:
        keys = [k for k, _ in PAGES]
        self.stack.setCurrentIndex(keys.index(key))
        self.nav[key].setChecked(True)
        self.title.setText(tr(dict(PAGES)[key]))
        page = self.pages[key]
        if hasattr(page, "refresh") and key in ("dashboard",):
            page.refresh(self.bridge.snapshot)

    def current(self) -> str:
        return [k for k, _ in PAGES][self.stack.currentIndex()]

    def _status(self, snap: Snapshot) -> None:
        text, tone = state_text(snap)
        self.pill.setText(text)
        set_tone(self.pill, tone)

    def _toggle_maximized(self) -> None:
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.grip.move(self.width() - self.grip.width() - 4, self.height() - self.grip.height() - 4)
        self.grip.setVisible(not self.isMaximized())

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        paint_window(self, self.bridge.settings.illustrations, veil=185)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.quitting:
            event.accept()
        else:
            event.ignore()
            self.hide()
