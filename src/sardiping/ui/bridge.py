"""The one link between the Qt-free services and every window: a one-second poll, plus persistence of the settings.

Windows never talk to the engine threads. They read what the bridge publishes (``snapshot_ready``, ``event``,
``notify``, ``settings_changed``), so a hidden window costs nothing and the monitoring never waits for the interface.
"""

from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

from ..core.units import set_rate_unit
from ..i18n import tr
from ..models.records import Event, SpeedResult
from ..models.settings import Settings
from ..models.snapshot import Snapshot
from ..services import adapters
from ..services.actions import ActionRunner, Operation
from ..services.monitor import MonitorEngine
from ..storage.database import Database
from .modules.catalog import REPAIR_RESULT

log = logging.getLogger(__name__)
NOTIFY_FLAGS = {"outage": "notify_outage", "reconnect": "notify_reconnect", "degraded": "notify_degraded"}
RESULT_KINDS = ("full", "down", "up", "download")


class Bridge(QObject):
    snapshot_ready = Signal(object)  # Snapshot, once per second
    event = Signal(object)  # type: ignore[assignment]  # Event, as the engine records it; hides QObject.event, which nobody calls here
    notify = Signal(str, str)  # title, message: a notification the user asked for
    settings_changed = Signal()
    operation_changed = Signal(object)  # Operation | None: progress, then the finished one
    repair_done = Signal(str, str)  # scope, outcome (from the thread that waited for Windows)

    def __init__(
        self, engine: MonitorEngine, runner: ActionRunner, store: Database | None, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.engine, self.runner, self.store = engine, runner, store
        set_rate_unit(self.settings.rate_unit)
        self.snapshot: Snapshot = engine.snapshot()
        self.operation: Operation | None = None
        self.last_results: dict[str, SpeedResult] = {}
        self.repairs: dict[str, tuple[str, float]] = {}  # scope -> ("running" | outcome, when)
        self._announced: str | None = None  # id of the finished operation the windows were told about
        self._load_last_results()
        self.repair_done.connect(self._repaired)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.poll)

    @property
    def settings(self) -> Settings:
        return self.engine.settings

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    # --- repair: restart network cards (the « Redémarrer » modules) -----------------------------------------------
    def repair(self, scope: str) -> None:
        if self.repairs.get(scope, ("", 0.0))[0] == "running":
            return
        self.repairs[scope] = ("running", time.time())
        threading.Thread(target=self._repair_work, args=(scope,), daemon=True).start()
        self.poll()  # the card says « En cours » at once

    def _repair_work(self, scope: str) -> None:
        try:
            outcome = adapters.repair(scope)
        except Exception:  # whatever happens, the card must leave « En cours »
            log.exception("repair failed")
            outcome = "failed"
        self.repair_done.emit(scope, outcome)

    def _repaired(self, scope: str, outcome: str) -> None:
        self.repairs[scope] = (outcome, time.time())
        self.notify.emit("SardiPing", tr(REPAIR_RESULT[outcome][1]))
        self.poll()

    # --- poll ------------------------------------------------------------------------------------------------
    def poll(self) -> None:
        try:
            self.snapshot = self.engine.snapshot()
            for event in self.engine.drain_events():
                self._publish(event)
            self._follow_operation()
        except Exception:  # a display problem must never reach the monitoring threads
            log.exception("poll failed")
            return
        self.snapshot_ready.emit(self.snapshot)

    def _publish(self, event: Event) -> None:
        self.event.emit(event)
        flag = NOTIFY_FLAGS.get(str(event.data.get("notify", "")))
        if flag and getattr(self.settings, flag):
            self.notify.emit(event.title, event.detail)

    def _follow_operation(self) -> None:
        """Tell the windows about the running operation, then once about its end (even one that ended between two polls)."""
        latest = self.runner.latest()
        if latest is None:
            return
        if latest.state == "running":
            self.operation = latest
            self.operation_changed.emit(latest)
        elif latest.id != self._announced:
            self.operation, self._announced = latest, latest.id
            result = latest.result
            if result is not None and result.status == "ok":
                self.last_results["full" if result.kind == "quick" else result.kind] = result
            self.operation_changed.emit(latest)

    def _load_last_results(self) -> None:
        if self.store is None:
            return
        for kind in (*RESULT_KINDS, "quick"):  # a quick test stands for the full one while running (_follow_operation)
            key = "full" if kind == "quick" else kind
            found, known = self.store.speeds(0, kind=kind, limit=1), self.last_results.get(key)
            if found and found[0].status == "ok" and (known is None or found[0].ts > known.ts):
                self.last_results[key] = found[0]

    # --- settings --------------------------------------------------------------------------------------------
    def save_settings(self, apply: bool = True) -> None:
        """Persist the settings; ``apply`` hands them to the engine (needed for measurement settings only)."""
        set_rate_unit(self.settings.rate_unit)
        if self.store is not None:
            self.store.kv_set("settings", self.settings.to_dict())
        if apply:
            self.engine.apply_settings(self.settings)
        self.settings_changed.emit()

    def set_layout(self, layout: list[str]) -> None:
        self.settings.compact_layout = layout
        self.save_settings(apply=False)

    def toggle_pause(self) -> None:
        self.engine.resume() if self.snapshot.paused else self.engine.pause()
        self.poll()
