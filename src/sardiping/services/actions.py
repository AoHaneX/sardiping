"""Active measurements (speed test, real download, diagnostic): one at a time, cancellable, budgeted, never on the UI thread.

Each start returns an ``Operation`` at once; the work runs in a daemon thread and the interface (or an assistant,
through the local API) polls the operation: phase, progress, current rate, then the result. While one runs, the
monitoring engine is told so (latency and loss are then measured under load) and the result is stored and remembered.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from ..core.clock import local_day_start
from ..core.units import bytes_from_mb
from ..i18n import tr
from ..models.records import SpeedResult
from ..models.settings import Server
from ..storage.database import Database
from .diagnostics import Report, run_diagnostic
from .download import download_source, run_download
from .monitor import MonitorEngine
from .probes import Probes
from .speedtest import CloudflareClient, LibreSpeedClient, Progress, RunOptions, SpeedProvider

log = logging.getLogger("sardiping.actions")
SPEED_KINDS = ("quick", "full", "down", "up")
KINDS = (*SPEED_KINDS, "download", "diagnostic")
KEPT_OPERATIONS = 20


class ActionError(Exception):
    """A request refused before anything ran. ``code``: busy | budget | invalid."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Operation:
    id: str
    kind: str
    source: str  # app | assistant
    started: float
    state: str = "running"  # running | done | cancelled | failed
    phase: str = ""
    fraction: float = 0.0
    rate_bps: float | None = None
    bytes: int = 0
    total_bytes: int | None = None  # the volume asked for (real download test)
    result: SpeedResult | None = None
    report: Report | None = None
    error: str = ""
    cancel: threading.Event = field(default_factory=threading.Event, repr=False)
    finished: threading.Event = field(default_factory=threading.Event, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "state": self.state,
            "phase": self.phase,
            "progress": round(self.fraction, 3),
            "rate_bps": self.rate_bps,
            "bytes": self.bytes,
            "total_bytes": self.total_bytes,
            "error": self.error,
            "result": self.result.to_dict() if self.result else None,
            "diagnostic": self.report.to_dict() if self.report else None,
        }


class ActionRunner:
    def __init__(
        self, engine: MonitorEngine, probes: Probes, store: Database | None, provider: SpeedProvider | None = None
    ) -> None:
        self.engine, self.probes, self.store = engine, probes, store
        self.provider = provider  # forces one back end for every server (tests); else the server's own
        self._clients: dict[str, SpeedProvider] = {"librespeed": LibreSpeedClient(), "cloudflare": CloudflareClient()}
        self._ops: OrderedDict[str, Operation] = OrderedDict()
        self._lock = threading.Lock()

    # --- queries -------------------------------------------------------------------------------------------------
    def get(self, op_id: str) -> Operation | None:
        with self._lock:
            return self._ops.get(op_id)

    def active(self) -> Operation | None:
        with self._lock:
            return next((o for o in self._ops.values() if o.state == "running"), None)

    def latest(self) -> Operation | None:
        with self._lock:
            return next(reversed(self._ops.values()), None)

    def last_report(self) -> Report | None:
        with self._lock:
            return next((o.report for o in reversed(self._ops.values()) if o.report), None)

    def used_today(self) -> int:
        return self.store.bytes_used_since(local_day_start(time.time())) if self.store else 0

    # --- control -------------------------------------------------------------------------------------------------
    def cancel(self, op_id: str | None = None) -> bool:
        op = self.get(op_id) if op_id else self.active()
        if op is None or op.state != "running":
            return False
        op.cancel.set()
        return True

    def start(
        self,
        kind: str,
        *,
        size_mb: float | None = None,
        url: str = "",
        max_mb: float | None = None,
        source: str = "app",
    ) -> Operation:
        """Check the request, then run it in the background. ``max_mb`` lowers the per-test volume (assistants)."""
        if kind not in KINDS:
            raise ActionError("invalid", tr("Test inconnu."))
        settings = self.engine.settings
        phases = 2 if kind == "full" else 1  # the budget is per direction: a full test moves data both ways
        cap = bytes_from_mb(
            min(settings.download_budget_mb, max_mb / phases) if max_mb else settings.download_budget_mb
        )
        left = bytes_from_mb(settings.daily_budget_mb) - self.used_today()
        server, target, total = settings.chosen_server(), None, None
        if kind != "diagnostic" and left <= 0:
            raise ActionError("budget", tr("Le budget quotidien de données de test est atteint."))
        if kind == "download":
            total = bytes_from_mb(size_mb or 0)
            if total <= 0:
                raise ActionError("invalid", tr("Indiquez un volume à télécharger."))
            if total > cap:
                raise ActionError(
                    "budget", tr("Volume demandé supérieur au budget par test ({mb} Mo).").format(mb=cap // 1_000_000)
                )
            if total > left:
                raise ActionError("budget", tr("Volume demandé supérieur au budget quotidien restant."))
            try:
                target = download_source(server, url, total)
            except ValueError as error:
                raise ActionError("invalid", str(error)) from error
        with self._lock:
            if any(o.state == "running" for o in self._ops.values()):
                raise ActionError("busy", tr("Un test est déjà en cours."))
            op = Operation(uuid.uuid4().hex[:8], kind, source, time.time(), total_bytes=total)
            self._ops[op.id] = op
            while len(self._ops) > KEPT_OPERATIONS:
                self._ops.popitem(last=False)
        threading.Thread(
            target=self._work, args=(op, server, target, min(cap, left // phases)), name="sardiping-action", daemon=True
        ).start()
        return op

    def wait(self, op_id: str, timeout: float) -> Operation | None:
        op = self.get(op_id)
        if op is not None:
            op.finished.wait(timeout)
        return op

    # --- worker --------------------------------------------------------------------------------------------------
    @staticmethod
    def _progress(op: Operation) -> Progress:
        def update(phase: str, fraction: float, rate: float | None, moved: int) -> None:
            op.phase, op.fraction, op.rate_bps, op.bytes = phase, fraction, rate, moved

        return update

    def _work(
        self, op: Operation, server: Server, target: tuple[str, dict[str, str], str] | None, max_bytes: int
    ) -> None:
        settings, loaded = self.engine.settings, op.kind != "diagnostic"
        if loaded:
            self.engine.set_test_active(True)
        try:
            progress = self._progress(op)
            if op.kind == "diagnostic":
                op.report = run_diagnostic(self.probes, settings, self.engine.snapshot().interface, op.cancel, progress)
                op.state = "cancelled" if op.cancel.is_set() else "done"
            else:
                if op.kind == "download" and target is not None and op.total_bytes is not None:  # both set by start()
                    result = run_download(*target[:3], op.total_bytes, progress, op.cancel)
                else:
                    opts = RunOptions(
                        settings.speedtest_duration_s, settings.streams_down, settings.streams_up, max_bytes
                    )
                    client = self.provider or self._clients[server.provider]
                    result = client.run(op.kind, server, opts, progress, op.cancel)
                op.result, op.state = result, ("done" if result.status == "ok" else result.status)
                op.error = result.error
                self._remember(result)
        except Exception as error:  # a test must never take the application down
            log.exception("action %s failed", op.kind)
            op.state, op.error = "failed", tr("Le test a échoué : {detail}").format(detail=type(error).__name__)
        finally:
            if loaded:
                self.engine.set_test_active(False)
            op.fraction = 1.0 if op.state == "done" else op.fraction
            op.finished.set()

    def _remember(self, result: SpeedResult) -> None:
        if self.store is not None and (result.bytes_down or result.bytes_up or result.status == "ok"):
            try:
                self.store.add_speed(result)
            except Exception:
                log.exception("could not store the result")
        self.engine.note_speedtest(result)
