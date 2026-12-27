"""A timed recording of the network use over minutes, hours or days. Two modes:

``MODE_APPS``: what each program received and sent, second by second from the live helper (``platform/live_channel.py``,
administrator consent) and summed in memory. Closing SardiPing before the end loses it.

``MODE_TOTAL``: the machine's total, read from Windows' own counter at the end (``services/netvolume.py``), no rights needed.
Windows goes on counting while SardiPing is closed, so this recording is kept in the database while it runs and is taken
up again (or finished, if its time has passed) the next time SardiPing starts.

The network's own averages (ping, losses, outages) are read from the history afterwards (``Database.period_stats``). Only
the finished result is kept (one JSON value in the database).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .appusage import AppUse

MAX_MINUTES = 7 * 24 * 60
MODE_APPS, MODE_TOTAL = "apps", "total"
FINISHED = (
    "done",
    "stopped",
    "interrupted",
)  # a recording that ended: as planned, by the user, or when the helper left
NET_KEYS = (
    "availability_pct", "loss_pct", "latency_avg_ms", "latency_max_ms", "outages", "outage_s", "monitored_s",
)  # fmt: skip


@dataclass
class Recording:
    planned_s: float
    started: float  # wall clock
    covered_s: float = 0.0  # the seconds the samples really cover (a sleeping computer leaves gaps)
    apps: dict[str, AppUse] = field(default_factory=dict)  # lower-case name -> bytes received and sent
    peak_down: float = 0.0  # bytes per second, busiest sample
    peak_up: float = 0.0
    state: str = "running"  # running | done | stopped | interrupted
    ended: float | None = None
    net: dict[str, Any] = field(default_factory=dict)  # the network's averages over the recording, from the history
    mode: str = MODE_APPS
    volume: tuple[int, int] | None = (
        None  # MODE_TOTAL: bytes received and sent, as Windows counted them (None: unknown)
    )

    def add(self, span: float, rows: list[tuple[str, int, int]]) -> None:
        """Count one sample: ``rows`` are ``(program, bytes received, bytes sent)`` over ``span`` seconds."""
        if self.state != "running" or span <= 0 or self.mode != MODE_APPS:
            return
        self.covered_s += span
        down = up = 0
        for name, received, sent in rows:
            use = self.apps.setdefault(name.lower(), AppUse(name, ""))
            use.down += received
            use.up += sent
            down += received
            up += sent
        self.peak_down = max(self.peak_down, down / span)
        self.peak_up = max(self.peak_up, up / span)

    def end(self, state: str, now: float, net: dict[str, Any] | None = None) -> None:
        self.state, self.ended, self.net = state, now, net or {}

    @property
    def down(self) -> int:
        return (self.volume or (0, 0))[0] if self.mode == MODE_TOTAL else sum(u.down for u in self.apps.values())

    @property
    def up(self) -> int:
        return (self.volume or (0, 0))[1] if self.mode == MODE_TOTAL else sum(u.up for u in self.apps.values())

    @property
    def avg_down(self) -> float:
        return self.down / self.covered_s if self.covered_s else 0.0

    @property
    def avg_up(self) -> float:
        return self.up / self.covered_s if self.covered_s else 0.0

    def progress(self, now: float) -> float:
        """0 to 1 on the wall clock (the time left is what the user waits for)."""
        return 1.0 if self.state != "running" else min(1.0, max(0.0, (now - self.started) / self.planned_s))

    def remaining_s(self, now: float) -> float:
        return max(0.0, self.started + self.planned_s - now)

    def uses(self) -> list[AppUse]:
        """The programs that moved data, biggest first."""
        return sorted((u for u in self.apps.values() if u.total), key=lambda u: u.total, reverse=True)

    def running_dict(self) -> dict[str, Any]:
        """What a running ``MODE_TOTAL`` recording needs to be taken up again after SardiPing was closed."""
        return {"planned_s": self.planned_s, "started": self.started, "mode": self.mode}

    def to_dict(self) -> dict[str, Any]:
        return {
            "planned_s": self.planned_s, "started": self.started, "ended": self.ended, "state": self.state,
            "covered_s": self.covered_s, "peak_down": self.peak_down, "peak_up": self.peak_up, "net": self.net,
            "apps": [[u.name, u.down, u.up] for u in self.apps.values()], "mode": self.mode,
            "volume": None if self.volume is None else list(self.volume),
        }  # fmt: skip

    @classmethod
    def from_dict(cls, data: Any, running: bool = False) -> Recording | None:
        """A recording read back from the database: a finished one, or (``running=True``) one still going, which only
        ``MODE_TOTAL`` can be. ``None`` for anything unreadable."""
        try:
            if not isinstance(data, dict):
                return None
            if running:
                if data.get("mode") != MODE_TOTAL:
                    return None
                return cls(
                    max(60.0, float(data["planned_s"])), float(data["started"]), mode=MODE_TOTAL,
                )  # fmt: skip
            if data.get("state") not in FINISHED:
                return None
            rec = cls(float(data["planned_s"]), float(data["started"]), state=data["state"])
            rec.mode = MODE_TOTAL if data.get("mode") == MODE_TOTAL else MODE_APPS
            volume = data.get("volume")
            rec.volume = (max(0, int(volume[0])), max(0, int(volume[1]))) if isinstance(volume, list) else None
            rec.ended = None if data.get("ended") is None else float(data["ended"])
            rec.covered_s = max(0.0, float(data.get("covered_s", 0)))
            rec.peak_down, rec.peak_up = (
                max(0.0, float(data.get("peak_down", 0))),
                max(0.0, float(data.get("peak_up", 0))),
            )
            net = data.get("net", {})
            rec.net = {k: v for k, v in net.items() if k in NET_KEYS} if isinstance(net, dict) else {}
            for name, down, up in data.get("apps", []):
                use = rec.apps.setdefault(str(name).lower(), AppUse(str(name), ""))
                use.down += max(0, int(down))
                use.up += max(0, int(up))
            return rec
        except (KeyError, IndexError, TypeError, ValueError):
            return None
