"""The total and the recordings of the Applications page: Windows' total for three periods, and a recording of chosen
length (programs through the live helper, or the total only, without consent).

A mixin of ``AppsPage`` (apps.py): the methods are the page's own, kept here to keep each file readable.
"""

from __future__ import annotations

import contextlib
import threading
import time

from PySide6.QtCore import QTimer

from ...core.units import format_bytes, format_duration
from ...i18n import tr
from ...services import netvolume
from ...services.netvolume import Volume
from ...services.recording import MAX_MINUTES, MODE_APPS, MODE_TOTAL, NET_KEYS, Recording
from .apps_common import ASKING, FLUSH_S, RECORD, RECORD_SHOWN, TOTAL_PERIODS, Host, amounts_line, show_volume
from .recording import summary_lines


class RecordMixin(Host):
    def _recording_running(self) -> bool:
        return self.recording is not None and self.recording.state == "running"

    def _helper_recording(self) -> bool:
        """A running recording of programs: the only kind that needs the elevated helper."""
        return self._recording_running() and self.recording is not None and self.recording.mode == MODE_APPS

    def _load_totals(self) -> None:
        """Read Windows' total for the three periods (and a running total-only recording, to show its progress)."""
        if self._totals_busy:
            return
        self._totals_busy = True
        now = time.time()
        ranges = [(now - minutes * 60, now) for _name, minutes in TOTAL_PERIODS]
        rec = self.recording
        if rec is not None and rec.state == "running" and rec.mode == MODE_TOTAL:
            ranges.append((rec.started, now))
        threading.Thread(target=self._work_totals, args=(ranges,), name="sardiping-totals", daemon=True).start()

    def _work_totals(self, ranges: list[tuple[float, float]]) -> None:
        try:
            result: list[Volume] | str = netvolume.volumes(ranges)
        except netvolume.UsageUnavailable as error:
            result = str(error)
        except Exception:  # a failed reading must never take the application down
            result = tr("La lecture a échoué.")
        with contextlib.suppress(RuntimeError):  # the page may be gone by the time Windows answers
            self.totals_ready.emit(result)

    def _on_totals(self, result: object) -> None:
        self._totals_busy = False
        self.totals_at = time.monotonic()  # also after a failure: the next try is in TOTALS_S, not at every tick
        if isinstance(result, str):
            self.totals_status.setText(result)
            return
        volumes: list[Volume] = list(result)  # type: ignore[call-overload]
        for tile, volume in zip(self.tiles, volumes, strict=False):
            show_volume(tile, volume)
        self.totals_status.setText(tr("Compteur de Windows, mis à jour chaque minute environ"))
        rec = self.recording
        if len(volumes) > len(self.tiles) and rec is not None and rec.state == "running" and rec.mode == MODE_TOTAL:
            rec.volume = (volumes[-1].down, volumes[-1].up)  # what it has used so far
            if self.minutes == RECORD and self.isVisible():
                self._render()

    def _start_recording(self, minutes: int, mode: str = MODE_APPS) -> None:
        minutes = max(1, min(int(minutes), MAX_MINUTES))
        self.live_error = ""
        if mode == MODE_TOTAL:  # no consent, no helper: only the time to wait
            if not self._recording_running():
                self.recording = Recording(minutes * 60.0, time.time(), mode=MODE_TOTAL)
                if self.bridge.store is not None:
                    self.bridge.store.kv_set("running_recording", self.recording.running_dict())
                self._record_timer.start(1000)
                self._load_totals()
        else:
            self.pending_minutes = minutes
            if self.live_state == "on":
                self._begin_recording()
            elif (
                self.live_state != "asking"
            ):  # already asking: the live view started it, the recording begins on connection
                self._start_live()
        self._render()

    def _begin_recording(self) -> None:
        self.recording = Recording(self.pending_minutes * 60.0, time.time())
        self.pending_minutes = 0
        self._record_timer.start(1000)
        self._sync_idle()

    def _record_tick(self) -> None:
        rec = self.recording
        if rec is None or rec.state != "running":
            self._record_timer.stop()
        elif time.time() >= rec.started + rec.planned_s:
            self._end_recording("done", rec.started + rec.planned_s)

    def _end_recording(self, state: str, at: float | None = None) -> None:
        """End the recording ``at`` that instant (its planned end, even when SardiPing was closed until later)."""
        rec = self.recording
        if rec is None or rec.state != "running" or self._finishing:
            return
        now = time.time()
        at = now if at is None else min(at, now)
        if rec.mode == MODE_TOTAL:
            self._finishing = True  # Windows' counter takes about a minute to catch up with the last bytes
            QTimer.singleShot(round(max(0.0, at + FLUSH_S - now) * 1000), lambda: self._read_final(state, at))
            self._render()
        else:
            self._finalize(state, at)

    def _read_final(self, state: str, at: float) -> None:
        rec = self.recording
        if rec is None:
            return
        threading.Thread(
            target=self._work_final, args=(state, at, rec.started), name="sardiping-recording", daemon=True
        ).start()

    def _work_final(self, state: str, at: float, started: float) -> None:
        try:
            result: Volume | str = netvolume.volumes([(started, at)])[0]
        except netvolume.UsageUnavailable as error:
            result = str(error)
        except Exception:  # a failed reading must not lose the recording: it ends without a total
            result = tr("La lecture a échoué.")
        with contextlib.suppress(RuntimeError):
            self.final_ready.emit(state, at, result)

    def _on_final(self, state: str, at: float, result: object) -> None:
        rec = self.recording
        if rec is None or rec.state != "running":
            return
        rec.volume = (result.down, result.up) if isinstance(result, Volume) else None  # no so-far figure as a total
        rec.covered_s = max(0.0, at - rec.started)
        self._finalize(state, at)

    def _finalize(self, state: str, at: float) -> None:
        rec = self.recording
        if rec is None:
            return
        net: dict = {}
        if self.bridge.store is not None:
            stats = self.bridge.store.period_stats(rec.started, at)
            net = {k: v for k, v in stats.items() if k in NET_KEYS}
        rec.end(state, at, net)
        self._finishing = False
        self._record_timer.stop()
        if self.bridge.store is not None:
            self.bridge.store.kv_set("last_recording", rec.to_dict())  # the result survives closing SardiPing
            self.bridge.store.kv_set("running_recording", None)
        used = (
            tr("{total} utilisés en {duration}.").format(
                total=format_bytes(rec.down + rec.up), duration=format_duration(rec.covered_s)
            )
            if rec.mode == MODE_APPS or rec.volume is not None
            else tr("Windows n'a pas pu donner le total.")
        )
        self.bridge.notify.emit(tr("Enregistrement terminé") if state == "done" else tr("Enregistrement arrêté"), used)
        self._sync_idle()
        self._render()

    def _reset_recording(self) -> None:
        if self._recording_running():
            return
        self.recording = None
        if self.bridge.store is not None:
            self.bridge.store.kv_set("last_recording", None)
        self._render()

    def _reference_bps(self) -> float | None:
        """The last measured download rate, to say how much of it a recording used."""
        results = [r for r in self.bridge.last_results.values() if r.down_bps]
        return max(results, key=lambda r: r.ts).down_bps if results else None

    def _render_record(self) -> None:
        rec, panel = self.recording, self.record_panel
        if rec is None:
            self.status.setText("")
            asking = self.live_state == "asking" or bool(self.pending_minutes)
            panel.show_idle(tr(ASKING) if asking else self.live_error, busy=asking)
            return
        if rec.state == "running":
            now = time.time()
            self.status.setText(tr("Enregistrement en cours"))
            waiting = rec.mode == MODE_TOTAL and rec.volume is None
            panel.show_running(
                rec.progress(now),
                tr("Lecture du compteur de Windows…")
                if self._finishing
                else tr("{p} % · il reste {t}").format(
                    p=round(rec.progress(now) * 100), t=format_duration(rec.remaining_s(now))
                ),
                tr("Utilisé jusqu'ici : en attente de Windows…")
                if waiting
                else tr("Utilisé jusqu'ici : {total} (↓ {down} · ↑ {up}).").format(
                    total=format_bytes(rec.down + rec.up), down=format_bytes(rec.down), up=format_bytes(rec.up)
                ),
            )
            panel.stop.setEnabled(not self._finishing)  # the end is decided, only Windows' answer is awaited
        else:
            self.status.setText(tr("Enregistrement terminé") if rec.state == "done" else tr("Enregistrement arrêté"))
            panel.show_done(summary_lines(rec, self._reference_bps()))
        uses = rec.uses()
        if uses:
            self._table(uses, tr("Reçu · envoyé"), amounts_line, limit=RECORD_SHOWN, connections=False)
