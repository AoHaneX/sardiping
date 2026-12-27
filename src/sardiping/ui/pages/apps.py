"""Applications: the total used over a day, a week, a month and who used it (Windows' own counters), who is connected now,
and, once the user has agreed to the Windows consent prompt, who uses it this second (the live view) or over a recording of
chosen length. A recording can also be the total only: no consent, and it goes on while SardiPing is closed."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent, QShowEvent
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from ...i18n import tr
from ...platform import live_channel
from ...services import appusage
from ...services.appusage import AppUse
from ...services.recording import Recording
from ..bridge import Bridge
from ..widgets import ElidedLabel, Panel, StatTile, button, help_button, label, row
from .apps_common import (
    HELP,
    HELP_CONNECTIONS,
    HELP_TOTAL,
    LIVE,
    LIVE_S,
    PERIODS,
    RECORD,
    SHOWN,
    TOTAL_PERIODS,
    TOTALS_S,
    USAGE_S,
    amounts_line,
    share_text,
    show_volume,
)
from .apps_live import IDLE_MS, SMOOTH, LiveMixin
from .apps_record import RecordMixin
from .recording import RecordPanel


class AppsPage(LiveMixin, RecordMixin, QWidget):
    loaded = Signal(int, object)  # minutes, list[AppUse] or an error text
    totals_ready = Signal(object)  # list[Volume] (the periods, then the running recording if any) or an error text
    final_ready = Signal(str, float, object)  # state, end of the recording, its Volume or an error text
    elevated = Signal(str, bool)  # server name, whether Windows started the helper (the user said yes)

    def __init__(self, bridge: Bridge) -> None:
        super().__init__()
        self.bridge = bridge
        self.minutes, self._busy, self._updated = 1440, False, 0.0  # _updated: when the usage was last read
        self._usage: list[AppUse] = []
        self._error = ""
        self.live_server: live_channel.LiveServer | None = None
        self.live_state, self.live_error = "off", ""  # off | asking | on | failed
        self._samples: deque[tuple[float, dict[str, tuple[str, int, int]]]] = deque(maxlen=SMOOTH)
        self._known: dict[str, str] = {}  # live: every program that showed traffic since the live view started
        self._last_active: dict[str, float] = {}
        self._connections: dict[str, int] = {}
        self._connections_at = 0.0
        self.totals_at, self._totals_busy = float("-inf"), False  # when the total was last read (monotonic)
        self._finishing = False  # a total-only recording is waiting for Windows' counter, then reading it
        self.recording: Recording | None = None  # the one running, or the last one that ended
        self.pending_minutes = 0  # a recording asked for, waiting for Windows' consent
        resumed = None
        if bridge.store is not None:
            self.recording = Recording.from_dict(bridge.store.kv_get("last_recording"))
            resumed = Recording.from_dict(bridge.store.kv_get("running_recording"), running=True)
        self.status = label(muted=True, role="small", wrap=False)
        self.loading = QProgressBar()  # the first reading of Windows' counters takes about 40 s
        self.loading.setRange(0, 0)
        self.loading.setTextVisible(False)
        self.loading.setFixedHeight(6)
        self.loading.hide()
        self.tiles = [StatTile(tr(name)) for name, _minutes in TOTAL_PERIODS]
        for tile in self.tiles:
            show_volume(tile, None)
        self.totals_status = label(muted=True, role="small", wrap=False)
        totals = Panel()
        totals.add(
            row(
                label(tr("Consommation totale"), role="section"),
                help_button(tr(HELP_TOTAL[0]), tr(HELP_TOTAL[1])),
                None,
            )
        )
        totals.add(row(*self.tiles))
        totals.add(self.totals_status)
        self.chips = QButtonGroup(self)
        chips = QHBoxLayout()
        for name, minutes in PERIODS:
            chip = button(tr(name), "chip")
            chip.setCheckable(True)
            chip.setChecked(minutes == self.minutes)
            chip.clicked.connect(lambda _c=False, m=minutes: self._choose(m))
            self.chips.addButton(chip)
            chips.addWidget(chip)
        chips.addStretch(1)
        self.record_panel = RecordPanel()
        self.record_panel.start_requested.connect(self._start_recording)
        self.record_panel.stop_requested.connect(lambda: self._end_recording("stopped"))
        self.record_panel.reset_requested.connect(self._reset_recording)
        self.record_panel.hide()
        self.grid = QGridLayout()  # one grid for the header and every line, so the columns line up
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(8)
        self.grid.setColumnStretch(0, 1)
        head = Panel()
        head.add(
            row(label(tr("Consommation par application"), role="section"), help_button(tr(HELP[0]), tr(HELP[1])), None)
        )
        head.add(chips)
        head.add(self.status)
        head.add(self.loading)
        head.add(self.record_panel)
        head.add(self.grid)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(totals)
        layout.addWidget(head)
        layout.addStretch(1)
        self.loaded.connect(self._on_loaded)
        self.totals_ready.connect(self._on_totals)
        self.final_ready.connect(self._on_final)
        self.elevated.connect(self._on_elevated)
        self.live = QTimer(self)
        self.live.timeout.connect(self._tick)
        self._idle = QTimer(self)  # the elevated helper does not stay on for a page nobody looks at
        self._idle.setSingleShot(True)
        self._idle.setInterval(IDLE_MS)
        self._idle.timeout.connect(self._stop_live)
        self._record_timer = QTimer(self)  # ends a recording on time even when the page is hidden
        self._record_timer.timeout.connect(self._record_tick)
        if resumed is not None:  # a total-only recording that was running when SardiPing was closed
            self.recording = resumed
            self._record_timer.start(1000)

    # --- data ------------------------------------------------------------------------------------------------------
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self.live.start(LIVE_S * 1000)
        self._sync_idle(shown=True)
        QTimer.singleShot(300, self._tick)  # a page only passed through (the self-test) reads nothing

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        super().hideEvent(event)
        self.live.stop()
        self._sync_idle(shown=False)

    def _tick(self) -> None:
        if not self.isVisible():
            return
        if time.monotonic() - self.totals_at > TOTALS_S:
            self._load_totals()
        if self.minutes > 0 and time.monotonic() - self._updated > USAGE_S:
            self._start()
        self._render()

    def _choose(self, minutes: int) -> None:
        self.minutes = minutes
        if minutes > 0:
            self._usage, self._updated = [], 0.0
        self._sync_idle()
        self._render()
        if minutes > 0:
            self._start()

    def _start(self) -> None:
        if self._busy:
            return  # _on_loaded starts again when the answer is for another period
        self._busy = True
        self.loading.setVisible(True)
        self.status.setText(tr("Lecture des données de Windows… (la première fois, jusqu'à une minute)"))
        threading.Thread(target=self._work, args=(self.minutes,), name="sardiping-appusage", daemon=True).start()

    def _work(self, minutes: int) -> None:
        try:
            result: list[AppUse] | str = appusage.usage(minutes)
        except appusage.UsageUnavailable as error:
            result = str(error)
        except Exception:  # a failed reading must never take the application down
            result = tr("La lecture a échoué.")
        self.loaded.emit(minutes, result)

    def _on_loaded(self, minutes: int, result: object) -> None:
        self._busy = False
        self.loading.setVisible(False)
        if minutes != self.minutes:
            if self.minutes > 0:
                self._start()  # the answer is for a period no longer shown
            return
        if isinstance(result, str):
            self._usage, self._error = [], result
        else:
            self._usage, self._error = list(result), ""  # type: ignore[call-overload]
        self._updated = time.monotonic()  # also after a failure: the next try is in USAGE_S, not at the next tick
        self._render()

    # --- view ------------------------------------------------------------------------------------------------------
    def _clear(self) -> None:
        while (item := self.grid.takeAt(0)) is not None:
            if (old := item.widget()) is not None:
                old.setParent(None)  # gone at once; deleteLater alone leaves it a child until the event loop runs
                old.deleteLater()

    def _render(self) -> None:
        # the page may not shrink during the rebuild, or the scroll area sends the list back to the top
        self.setMinimumHeight(self.height())
        self.setUpdatesEnabled(False)
        try:
            self._clear()
            self.record_panel.setVisible(self.minutes == RECORD)
            if self.minutes == LIVE:
                self._render_live()
            elif self.minutes == RECORD:
                self._render_record()
            else:
                self._render_usage()
        finally:
            self.setUpdatesEnabled(True)
            QTimer.singleShot(0, lambda: self.setMinimumHeight(0))

    def _message(self, text: str) -> None:
        self.grid.addWidget(label(text, muted=True), 0, 0, 1, 5)

    def _render_usage(self) -> None:
        if self._error or (self._updated and not self._usage):
            self.status.setText("")
            self._message(self._error or tr("Aucune consommation trouvée sur cette période."))
            return
        if not self._updated:
            return  # nothing read yet: the status line says so, and no figure is invented
        uses = appusage.merge(self._usage, appusage.connections_now())
        self.status.setText(tr("Compteur de Windows, mis à jour environ toutes les heures"))
        self._table(uses, tr("Reçu · envoyé"), amounts_line)

    def _table(
        self, uses: list[AppUse], amounts_title: str, amounts_text: Callable[[AppUse], str], total: int | None = None, limit: int | None = SHOWN,
        connections: bool = True,
    ) -> None:  # fmt: skip
        if total is None:
            total = sum(u.total for u in uses)  # the shares are of everything listed, not only of what is shown
        top = uses if limit is None else uses[:limit]
        if limit is not None and len(uses) > limit:
            rest = uses[limit:]
            top = [
                *top,
                AppUse(
                    tr("{n} autres applications").format(n=len(rest)),
                    "",
                    sum(u.down for u in rest),
                    sum(u.up for u in rest),
                    sum(u.connections for u in rest),
                ),
            ]
        amounts = label(amounts_title, role="small", wrap=False)
        amounts.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        share = label("%", role="small", wrap=False)
        share.setToolTip(tr("Pourcentage d'utilisation"))
        share.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.grid.addWidget(label(tr("Application"), role="small", wrap=False), 0, 0)
        self.grid.addWidget(amounts, 0, 2)
        self.grid.addWidget(share, 0, 3)
        if connections:
            holder = QWidget()
            holder_row = QHBoxLayout(holder)
            holder_row.setContentsMargins(0, 0, 0, 0)
            holder_row.addWidget(label(tr("Connexions"), role="small", wrap=False))
            holder_row.addWidget(help_button(tr(HELP_CONNECTIONS[0]), tr(HELP_CONNECTIONS[1])))
            self.grid.addWidget(holder, 0, 4, Qt.AlignmentFlag.AlignCenter)
        for number, use in enumerate(top, 1):
            self._line(number, use, total, amounts_text(use), connections)

    def _line(self, number: int, use: AppUse, total: int, amount_text: str, connections: bool = True) -> None:
        name = ElidedLabel()
        name.setText(use.name)
        name.setToolTip(use.detail or use.name)
        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setValue(round(use.total / total * 1000) if total else 0)  # the bar is the share, like the figure beside it
        bar.setTextVisible(False)
        bar.setFixedSize(150, 8)
        amounts = label(amount_text, wrap=False)
        amounts.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        percent = share_text(use.total, total)
        part = label(percent, wrap=False)
        part.setToolTip(tr("Pourcentage d'utilisation"))
        part.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        count = label(str(use.connections) if use.connections else "—", wrap=False)
        count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setAccessibleName(f"{use.name} : {amount_text}, {percent}, {use.connections} {tr('connexions')}")
        widgets = (name, bar, amounts, part, count) if connections else (name, bar, amounts, part)
        for column, widget in enumerate(widgets):
            self.grid.addWidget(widget, number, column, Qt.AlignmentFlag.AlignVCenter)
