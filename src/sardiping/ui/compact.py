"""The compact window: what stays on screen all day. Status, six modules, an optional live chart, nothing else.

It is a frameless window with the unified ReefKit title bar (logo, name, pin, options, minimise, close); the system still
moves it by that bar, so snapping and the taskbar behave. Its size follows its content: opening the chart grows it downwards without touching the services, and it never grows
past the screen. Everything here is optional and stored in the settings: always on top, remembered position, hidden
elements, minimise to the notification area.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QPoint, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QMoveEvent, QPaintEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLayout,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..models.modules import DEFAULT_LAYOUT
from ..models.snapshot import Snapshot
from ..paths import asset
from .actions import trigger
from .bridge import Bridge
from .charts import KINDS, ChartWidget, chart_data
from .frameless import FramelessWindow
from .modules.catalog import CHART_OF, PAGE_OF, state_text
from .modules.grid import ModuleGrid
from .theme import app_icon, paint_window, style_title
from .widgets import ElidedLabel, TitleBar, button, label, set_tone, tool_button

WIDTH = 380
CHART_SECONDS = 300
CHART_HEIGHT = 140


class CompactWindow(FramelessWindow):
    pin_setting = "compact_on_top"
    full_requested = Signal(str)  # page name
    quit_requested = Signal()

    def __init__(self, bridge: Bridge) -> None:
        super().__init__(bridge)
        self.to_tray = False  # a tray icon exists to come back from
        self._saved_pos = QTimer(self)
        self._saved_pos.setSingleShot(True)
        self._saved_pos.setInterval(600)
        self._saved_pos.timeout.connect(self._store_position)
        self._placed = False

        self.logo = label()
        self.logo.setPixmap(app_icon().pixmap(28, 28))
        name = label("SardiPing")
        style_title(name, 17)
        self.pill = QFrame()
        self.pill.setObjectName("pill")
        self.status = label(wrap=False)  # tone colours the text
        pill_layout = QHBoxLayout(self.pill)
        pill_layout.setContentsMargins(10, 2, 10, 2)
        pill_layout.addWidget(self.status)
        self.home = tool_button("home", tr("Ouvrir le tableau de bord"), lambda: self.full_requested.emit("dashboard"))
        self.options = tool_button("settings", tr("Options de la fenêtre"), self._options_menu)
        self.titlebar = TitleBar()
        self.titlebar.double_clicked.connect(lambda: self.full_requested.emit("dashboard"))
        header = QHBoxLayout(self.titlebar)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)
        header.addWidget(self.logo)
        header.addSpacing(4)
        header.addWidget(name)
        header.addStretch(1)
        for item in (
            self.home,
            self.pin,
            self.options,
            tool_button("minimize", tr("Réduire"), self.showMinimized),
            tool_button("close", tr("Fermer"), self.close),
        ):
            header.addWidget(item)
        self.interface = ElidedLabel("small")
        info = QHBoxLayout()
        info.setSpacing(10)
        info.addWidget(self.pill)
        info.addWidget(self.interface, 1)
        self.grid = ModuleGrid(bridge, 2)
        self.grid.action_requested.connect(lambda kind: trigger(bridge, kind, self))
        self.grid.module_opened.connect(self._module_opened)

        self.toggle = button("", slot=self._toggle_charts)
        self.toggle.setObjectName("link")
        self.toggle.setCheckable(False)
        self.toggle.setAccessibleName(tr("Afficher ou masquer l'évolution en temps réel"))
        self.chart_box = QWidget()
        self.chart = ChartWidget()
        self.chart.setFixedHeight(CHART_HEIGHT)
        self.chips = QButtonGroup(self)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        for key, name_ in KINDS:
            chip = button(tr(name_), "chipsmall")
            chip.setCheckable(True)
            chip.setProperty("kind", key)
            self.chips.addButton(chip)
            chips.addWidget(chip)
        chips.addStretch(1)
        self.chips.buttonClicked.connect(lambda chip: self._set_kind(chip.property("kind")))
        box = QVBoxLayout(self.chart_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        box.addLayout(chips)
        box.addWidget(self.chart)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 12)
        layout.setSpacing(8)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)  # the window is exactly as big as its content
        layout.addWidget(self.titlebar)
        layout.addLayout(info)
        layout.addWidget(self.grid)
        layout.addWidget(self.toggle)
        layout.addWidget(self.chart_box)
        self.grid.setMinimumWidth(WIDTH - 28)  # the window is 380 px wide at least, whatever the texts say

        bridge.snapshot_ready.connect(self.refresh)
        bridge.operation_changed.connect(lambda _op: self.refresh(bridge.snapshot))
        bridge.settings_changed.connect(self.apply_settings)
        self.apply_settings()
        self.refresh(bridge.snapshot)
        self.setFocus()

    # --- settings and content ----------------------------------------------------------------------------------
    def apply_settings(self) -> None:
        s = self.bridge.settings
        self.interface.setVisible(s.compact_show_interface)
        self.toggle.setVisible(s.compact_show_charts)
        self.chart_box.setVisible(s.compact_show_charts and s.compact_charts_open)
        self.toggle.setText(tr("Évolution en temps réel"))
        self.toggle.setIcon(QIcon(str(asset("icons", "arrow-up.png" if s.compact_charts_open else "arrow-down.png"))))
        for chip in self.chips.buttons():
            chip.setChecked(chip.property("kind") == s.chart_kind)
        if self.pin.isChecked() != s.compact_on_top:
            self.pin.setChecked(s.compact_on_top)
        self.grid.refresh(self.bridge.snapshot)
        self._fit()

    def refresh(self, snap: Snapshot) -> None:
        text, tone = state_text(snap)
        self.status.setText(text)
        set_tone(self.status, tone)
        set_tone(self.pill, tone)
        if snap.interface:
            speed = f" · {snap.link_mbps} Mb/s" if snap.link_mbps else ""
            self.interface.setText(tr("Interface : {name}").format(name=snap.interface) + speed)
        else:
            self.interface.setText(tr("Aucune interface réseau active"))
        if snap.test_active:
            self.interface.setText(self.interface.text() + " · " + tr("test en cours"))
        self.grid.refresh(snap)
        if self.chart_box.isVisible() and self.isVisible():
            s = self.bridge.settings
            points, bands = chart_data(self.bridge.engine, s.chart_kind, CHART_SECONDS)
            self.chart.set_data(s.chart_kind, points, bands, CHART_SECONDS, snap.ts)

    # --- chart section -----------------------------------------------------------------------------------------
    def _toggle_charts(self) -> None:
        s = self.bridge.settings
        s.compact_charts_open = not s.compact_charts_open
        self.bridge.save_settings(apply=False)
        self.refresh(self.bridge.snapshot)

    def _set_kind(self, kind: str) -> None:
        self.bridge.settings.chart_kind = kind
        self.bridge.save_settings(apply=False)
        self.refresh(self.bridge.snapshot)

    def _module_opened(self, module_id: str) -> None:
        if kind := CHART_OF.get(module_id):
            s = self.bridge.settings
            s.chart_kind, s.compact_charts_open = kind, True
            self.bridge.save_settings(apply=False)
        elif page := PAGE_OF.get(module_id):
            self.full_requested.emit(page)

    def _fit(self) -> None:
        """Resize to the content, keep the chart inside the screen, and keep the window from hanging off its bottom."""
        screen = self.screen() or QApplication.primaryScreen()
        room = screen.availableGeometry().height()
        self.chart.setFixedHeight(max(70, min(CHART_HEIGHT, room - 420)))
        self.adjustSize()
        if self.isVisible():
            area = screen.availableGeometry()
            overflow = self.frameGeometry().bottom() - area.bottom()
            if overflow > 0:
                self.move(self.x(), max(area.top(), self.y() - overflow))

    # --- menu of options ---------------------------------------------------------------------------------------
    def _options_menu(self) -> None:
        s, menu = self.bridge.settings, QMenu(self)

        def check(text: str, value: bool, slot: Callable[[bool], None]) -> QAction:
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(value)
            action.toggled.connect(slot)
            return action

        menu.addAction(tr("Ouvrir la fenêtre complète")).triggered.connect(
            lambda: self.full_requested.emit("dashboard")
        )
        menu.addSeparator()
        check(tr("Toujours au premier plan"), s.compact_on_top, self.pin.setChecked)
        check(tr("Mémoriser la position"), s.remember_position, lambda on: self._set("remember_position", on))
        check(
            tr("Réduire dans la zone de notification"), s.minimize_to_tray, lambda on: self._set("minimize_to_tray", on)
        )
        menu.addSeparator()
        check(
            tr("Afficher l'interface réseau"),
            s.compact_show_interface,
            lambda on: self._set("compact_show_interface", on),
        )
        check(
            tr("Afficher l'évolution en temps réel"),
            s.compact_show_charts,
            lambda on: self._set("compact_show_charts", on),
        )
        menu.addSeparator()
        menu.addAction(tr("Rétablir la disposition par défaut")).triggered.connect(self.reset_layout)
        menu.addAction(tr("Paramètres…")).triggered.connect(lambda: self.full_requested.emit("settings"))
        menu.addSeparator()
        menu.addAction(tr("Quitter SardiPing")).triggered.connect(self.quit_requested)
        menu.exec(self.options.mapToGlobal(QPoint(0, self.options.height())))

    def _set(self, name: str, value: bool) -> None:
        setattr(self.bridge.settings, name, value)
        self.bridge.save_settings(apply=False)

    def reset_layout(self) -> None:
        self.bridge.set_layout(list(DEFAULT_LAYOUT))

    # --- window behaviour --------------------------------------------------------------------------------------
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._placed:
            self._placed = True
            self._place()
        self.refresh(self.bridge.snapshot)

    def _place(self) -> None:
        s = self.bridge.settings
        area = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        saved = s.window_pos
        if (
            s.remember_position
            and saved
            and any(sc.availableGeometry().contains(QPoint(*saved)) for sc in QApplication.screens())
        ):
            self.move(*saved)
        else:
            self.move(area.right() - self.width() - 24, area.top() + 60)

    def moveEvent(self, event: QMoveEvent) -> None:  # noqa: N802
        super().moveEvent(event)
        if self._placed and self.bridge.settings.remember_position:
            self._saved_pos.start()

    def _store_position(self) -> None:
        self.bridge.settings.window_pos = [self.x(), self.y()]
        self.bridge.save_settings(apply=False)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            if self.bridge.settings.minimize_to_tray and self.to_tray:
                QTimer.singleShot(0, self.hide)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.quitting:
            event.accept()
        elif self.bridge.settings.close_to_tray and self.to_tray:
            event.ignore()
            self.hide()  # monitoring goes on; the notification-area icon brings the window back
        else:
            event.ignore()
            self.quit_requested.emit()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        # The picture keeps the size it has when the chart is open: folding the chart only hides its lower part.
        layout = self.layout()
        grown = (
            0 if self.chart_box.isVisible() or layout is None else self.chart_box.sizeHint().height() + layout.spacing()
        )
        paint_window(self, self.bridge.settings.illustrations, fit_height=self.height() + grown)
