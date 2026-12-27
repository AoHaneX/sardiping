"""Stable, JSON-friendly facade over the running application: the contract ReefKit Tools drives SardiPing with.

``SardiPingApi.call(op, args)`` is the whole surface (``domain.action`` operations, plain dicts in and out);
``handle`` wraps it for the local channel (``platform/api_channel.py``). It reads the engine of the instance that
runs; it never opens the database by itself and never measures anything on its own.

Policy (docs/reefkit-tools.md):
* everything but ``app.info`` answers ``disabled`` when the user switched assistants off;
* reading is free; the three active operations (``speedtest.run``, ``download.run``, ``diagnose``) use data or load
  the line, so ``speedtest.run`` and ``download.run`` also need "Autoriser les tests actifs" and stay under the
  assistant volume limit, itself under the user's per-test and daily budgets;
* an explicit request is the authorisation to run a test inside those limits: nothing asks twice;
* there is deliberately **no** operation that changes a setting, runs a command, reads a file, downloads from a
  chosen address or touches Windows network configuration. No public IP, MAC address or Wi-Fi name is returned.

Rates are bytes per second unless a key says otherwise. ``used`` is what the machine transfers right now; ``measured``
is what a speed test found the line able to carry: the two are never mixed.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import Any

from .. import __version__
from ..core.clock import local_day_start
from ..core.latency import LatencyWindow
from ..core.units import mbps, mo_per_s
from ..storage.database import Database
from . import netvolume
from .actions import ActionError, ActionRunner, Operation
from .monitor import MonitorEngine

log = logging.getLogger(__name__)
API_VERSION = 1
DAY = 86400.0
LIVE_WINDOW_S = 3600  # shorter windows come from the memory buffer, longer ones from the recorded aggregates
VOLUME_MAX_S = 60 * DAY  # Windows' data-usage counter keeps at least 60 days
Answer = dict[str, Any]


class ApiError(Exception):
    def __init__(self, message: str, code: str = "invalid_input", data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code, self.data = code, data or {}


def _number(args: dict[str, Any], key: str, low: float, high: float, default: float | None = None) -> float:
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ApiError(f"{key}: number expected")
    if not low <= value <= high:
        raise ApiError(f"{key}: between {low:g} and {high:g} expected")
    return float(value)


def rate(bps: float | None) -> dict[str, float] | None:
    return (
        None
        if bps is None
        else {"bytes_per_s": round(bps, 1), "mbps": round(mbps(bps), 3), "mo_per_s": round(mo_per_s(bps), 3)}
    )


class SardiPingApi:
    def __init__(self, engine: MonitorEngine, runner: ActionRunner) -> None:
        self.engine, self.runner = engine, runner
        self._ops = {name[3:].replace("_", ".", 1): getattr(self, name) for name in dir(self) if name.startswith("op_")}

    # --- dispatch ------------------------------------------------------------------------------------------------
    def operations(self) -> list[str]:
        return sorted(self._ops)

    def call(self, op: str, args: dict[str, Any] | None = None) -> Any:
        """The operation's result, or for a slow one the function that reads it (see ``prepare``)."""
        handler = self._ops.get(op)
        if handler is None:
            raise ApiError(f"Unknown operation: {op}", "unknown_operation")
        if args is not None and not isinstance(args, dict):
            raise ApiError("args: object expected")
        try:
            return handler(dict(args or {}))
        except (ApiError, ActionError):
            raise
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ApiError(f"Invalid request ({type(exc).__name__}: {exc})") from exc

    def handle(self, message: dict[str, Any]) -> Answer:
        """One request: ``{"api", "op", "args"}`` in, ``{"ok", "result" | "error"}`` out (waits for a slow reading)."""
        answer = self.prepare(message)
        return answer if isinstance(answer, dict) else answer()

    def prepare(self, message: dict[str, Any]) -> Answer | Callable[[], Answer]:
        """What the local channel calls, on the Qt thread: the answer, or for a slow reading (Windows PowerShell,
        seconds) a function that returns it and that the channel runs on another thread."""
        op = message.get("op")
        try:
            if message.get("api") != API_VERSION:
                raise ApiError(f"This SardiPing speaks interface {API_VERSION}.", "incompatible")
            if not isinstance(op, str):
                raise ApiError("op: text expected")
            if op != "app.info" and not self.engine.settings.assistant_api:
                raise ApiError(
                    "Assistants are not allowed to use SardiPing: switch it on in Settings, Assistants.", "disabled"
                )
            result = self.call(op, message.get("args"))
        except Exception as exc:  # noqa: BLE001 - one broken request must never take the monitoring down
            return self._failure(op, exc)
        if callable(result):
            return lambda: self._finish(op, result)
        return {"ok": True, "result": result}

    def _finish(self, op: str, work: Callable[[], dict[str, Any]]) -> Answer:
        try:
            return {"ok": True, "result": work()}
        except Exception as exc:  # noqa: BLE001
            return self._failure(op, exc)

    @staticmethod
    def _failure(op: object, exc: Exception) -> Answer:
        if isinstance(exc, ApiError):
            return {"ok": False, "error": {"code": exc.code, "message": str(exc), "data": exc.data}}
        if isinstance(exc, ActionError):
            return {"ok": False, "error": {"code": exc.code, "message": exc.message, "data": {}}}
        log.error("Assistant request %s failed", op, exc_info=exc)
        return {"ok": False, "error": {"code": "internal", "message": "Unexpected error; see sardiping.log."}}

    # --- helpers -------------------------------------------------------------------------------------------------
    def _store(self) -> Database:
        if self.engine.store is None:
            raise ApiError("The history is not available.", "unavailable")
        return self.engine.store

    @staticmethod
    def _operation(op: Operation) -> dict[str, Any]:
        data = op.to_dict()
        data["poll_with"] = {"op": "test.result", "args": {"operation": op.id}} if op.state == "running" else None
        return data

    # --- state ---------------------------------------------------------------------------------------------------
    def op_app_info(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"app": "sardiping", "version": __version__, "api": API_VERSION}

    def op_app_status(self, args: dict[str, Any]) -> dict[str, Any]:
        snap, active = self.engine.snapshot(), self.runner.active()
        s = self.engine.settings
        return {
            "running": True,
            "pid": os.getpid(),
            "version": __version__,
            "api": API_VERSION,
            "monitoring": "paused" if snap.paused else "running",
            "active_test": self._operation(active) if active else None,
            "assistant_tests": s.assistant_tests,
            "assistant_max_test_mb": s.assistant_max_test_mb,
            "speedtest_server": s.chosen_server().name,
        }

    def op_network_status(self, args: dict[str, Any]) -> dict[str, Any]:
        n = self.engine.snapshot()
        return {
            "state": n.state.value,
            "reasons": list(n.reasons),
            "monitoring_paused": n.paused,
            "interface": {
                "name": n.interface,
                "up": n.interface_up,
                "link_mbps": n.link_mbps,
                "wifi": n.is_wifi,
                "wifi_signal_pct": n.wifi_signal,
            },  # fmt: skip
            "gateway_ok": n.gateway_ok,
            "latency": {
                "method": n.method,
                "now_ms": n.latency_ms,
                "avg_ms": n.latency_avg_ms,
                "max_ms": n.latency_max_ms,
                "jitter_ms": n.jitter_ms,
                "loss_pct": n.loss_pct,
                "probes": n.probes,
                "icmp_blocked": n.icmp_blocked,
            },  # fmt: skip
            "dns_ok": n.dns_ok,
            "https_ok": n.https_ok,
            "external_reachable": [n.external_ok, n.external_total],
            "used": {"down": rate(n.rx_bps), "up": rate(n.tx_bps)},
            "measured": {"down": rate(n.last_down_bps), "up": rate(n.last_up_bps), "at": n.last_test_ts},
            "test_in_progress": n.test_active,
            "now": n.ts,
        }

    def op_network_usage(self, args: dict[str, Any]) -> dict[str, Any]:
        """The *used* rate (what the machine transfers), never the available rate: see ``speedtest.run`` for that."""
        seconds = int(_number(args, "seconds", 10, LIVE_WINDOW_S, 60))
        n = self.engine.snapshot()
        out: dict[str, Any] = {
            "window_s": seconds,
            "rate_kind": "used",
            "now": {"down": rate(n.rx_bps), "up": rate(n.tx_bps)},
        }
        for key, name in (("down", "down"), ("up", "up")):
            values = [v for _, v in self.engine.series(key, seconds) if v is not None]
            out[name] = {"average": rate(sum(values) / len(values)) if values else None,
                         "peak": rate(max(values)) if values else None, "samples": len(values)}  # fmt: skip
        return out

    def op_network_volume(self, args: dict[str, Any]) -> Callable[[], dict[str, Any]]:
        """What the whole connection received and sent over a period, from Windows' own data-usage counter (as in
        Settings > Network > Data usage): any period up to 60 days, the arguments checked now, the reading made later
        (``prepare``). ``since`` and ``until`` are epoch seconds (``until`` defaults to now), or ``seconds`` before
        ``until``; one day when nothing is given."""
        now = self.engine.clock.wall()
        until = min(_number(args, "until", 0, 4e9, now), now)
        if "since" in args:
            if "seconds" in args:
                raise ApiError("since and seconds cannot be combined")
            since = _number(args, "since", 0, 4e9)
        else:
            since = until - _number(args, "seconds", 60, VOLUME_MAX_S, DAY)
        if not 60 <= until - since <= VOLUME_MAX_S or now - since > VOLUME_MAX_S:
            raise ApiError("since: a period of 60 seconds to 60 days, started less than 60 days ago, expected")

        def read() -> dict[str, Any]:
            try:
                volume = netvolume.volumes([(since, until)])[0]
            except netvolume.UsageUnavailable as exc:
                raise ApiError(str(exc), "unavailable") from exc
            return {
                "since": since,
                "until": until,
                "duration_s": round(until - since, 1),
                "down_bytes": volume.down,
                "up_bytes": volume.up,
                "total_bytes": volume.total,
                "source": "windows",
                "approximate": until - since < 300,  # Windows moves its counter about once a minute
            }

        return read

    def op_latency_stats(self, args: dict[str, Any]) -> dict[str, Any]:
        seconds = int(_number(args, "seconds", 10, 30 * DAY, 600))
        if seconds <= LIVE_WINDOW_S:
            window = LatencyWindow(max(60, seconds))
            for _, value in self.engine.series("latency", seconds):
                window.add(value)
            return {"window_s": seconds, "source": "live", "method": self.engine.snapshot().method, "samples": window.count,
                    "avg_ms": window.average(), "min_ms": window.minimum(), "max_ms": window.maximum(),
                    "jitter_ms": window.jitter(), "loss_pct": window.loss_pct()}  # fmt: skip
        now = self.engine.clock.wall()
        stats = self._store().period_stats(now - seconds, now)
        return {"window_s": seconds, "source": "history", "avg_ms": stats["latency_avg_ms"], "max_ms": stats["latency_max_ms"],
                "loss_pct": stats["loss_pct"], "monitored_s": stats["monitored_s"]}  # fmt: skip

    # --- history -------------------------------------------------------------------------------------------------
    def op_outages_history(self, args: dict[str, Any]) -> dict[str, Any]:
        days, limit = _number(args, "days", 1, 365, 7), int(_number(args, "limit", 1, 200, 50))
        now = self.engine.clock.wall()
        outages = self._store().outages(now - days * DAY, now, 100_000)  # the totals cover the whole period
        return {
            "days": days,
            "count": len(outages),
            "total_s": round(sum(o.duration(now) for o in outages), 1),
            "truncated": len(outages) > limit,  # only the ``limit`` most recent are listed
            "outages": [
                o.to_dict() | {"duration_s": round(o.duration(now), 1), "ongoing": o.end is None}
                for o in outages[:limit]
            ],
        }

    def op_speedtest_history(self, args: dict[str, Any]) -> dict[str, Any]:
        days, limit = _number(args, "days", 1, 365, 30), int(_number(args, "limit", 1, 100, 20))
        kind = str(args.get("kind", ""))
        if kind not in ("", "quick", "full", "down", "up", "download"):
            raise ApiError("kind: quick, full, down, up or download expected")
        now = self.engine.clock.wall()
        results = self._store().speeds(now - days * DAY, now, kind, limit)
        return {"days": days, "count": len(results), "rate_kind": "measured", "results": [r.to_dict() for r in results]}

    def op_connection_statistics(self, args: dict[str, Any]) -> dict[str, Any]:
        days = _number(args, "days", 1, 365, 1)
        now = self.engine.clock.wall()
        since = local_day_start(now) if days == 1 else now - days * DAY
        store = self._store()
        stats = store.period_stats(since, now)
        events = store.events(since, now, ("slowdown", "speed_drop", "dns_issue", "transfer_interrupted"), 100_000)
        counts: dict[str, int] = {}
        for event in events:
            counts[event.kind] = counts.get(event.kind, 0) + 1
        tests = [r for r in store.speeds(since, now, limit=100_000) if r.status == "ok" and r.kind != "download"]
        down, up = [r.down_bps for r in tests if r.down_bps], [r.up_bps for r in tests if r.up_bps]
        return {
            "since": since,
            "until": now,
            "period": "today" if days == 1 else f"{days:g} days",
            **stats,
            "events": counts,
            "measured": {
                "tests": len(tests),
                "down_avg": rate(sum(down) / len(down)) if down else None,
                "down_max": rate(max(down)) if down else None,
                "up_avg": rate(sum(up) / len(up)) if up else None,
                "up_max": rate(max(up)) if up else None,
            },  # fmt: skip
        }

    # --- active operations ----------------------------------------------------------------------------------------
    def _allow_tests(self) -> None:
        if not self.engine.settings.assistant_tests:
            raise ApiError(
                "Assistants may not start tests that use data: switch it on in Settings, Assistants.", "forbidden"
            )

    def op_diagnose(self, args: dict[str, Any]) -> dict[str, Any]:
        """Starts the diagnostic (a few seconds, light) and returns its operation; poll ``test.result``."""
        return self._operation(self.runner.start("diagnostic", source="assistant"))

    def op_speedtest_run(self, args: dict[str, Any]) -> dict[str, Any]:
        self._allow_tests()
        kind = str(args.get("kind", "full"))
        if kind not in ("quick", "full", "down", "up"):
            raise ApiError("kind: quick, full, down or up expected")
        return self._operation(
            self.runner.start(kind, max_mb=self.engine.settings.assistant_max_test_mb, source="assistant")
        )

    def op_download_run(self, args: dict[str, Any]) -> dict[str, Any]:
        """A real download of ``size_mb`` from the *configured* server. No address is accepted from an assistant."""
        self._allow_tests()
        if "url" in args:
            raise ApiError("url: an assistant may not choose the download address", "forbidden")
        size = _number(args, "size_mb", 1, 10_000)
        limit = self.engine.settings.assistant_max_test_mb
        if size > limit:
            raise ApiError(f"size_mb: at most {limit} MB for an assistant", "budget", {"max_mb": limit})
        return self._operation(self.runner.start("download", size_mb=size, max_mb=limit, source="assistant"))

    def op_test_result(self, args: dict[str, Any]) -> dict[str, Any]:
        op_id = args.get("operation")
        op = self.runner.get(op_id) if isinstance(op_id, str) else self.runner.latest()
        if op is None:
            raise ApiError("Unknown operation.", "unknown_operation")
        return self._operation(op)

    def op_test_cancel(self, args: dict[str, Any]) -> dict[str, Any]:
        op_id = args.get("operation")
        op = self.runner.get(op_id) if isinstance(op_id, str) else self.runner.active()
        if op is not None and op.source != "assistant":
            raise ApiError("This test was started by the user: an assistant may only cancel its own.", "forbidden")
        return {"cancelled": op is not None and self.runner.cancel(op.id)}
