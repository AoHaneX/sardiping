"""Plain records exchanged between the engine, the storage, the interface and the assistants API. No behaviour, no Qt."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class ConnState(StrEnum):
    STABLE = "stable"
    DEGRADED = "degraded"
    HIGH_LATENCY = "high_latency"
    PACKET_LOSS = "packet_loss"
    DNS_FAILURE = "dns_failure"
    OFFLINE = "offline"
    INTERFACE_DOWN = "interface_down"
    RECONNECTED = "reconnected"
    UNKNOWN = "unknown"
    PAUSED = "paused"


OUTAGE_STATES = frozenset({ConnState.OFFLINE, ConnState.INTERFACE_DOWN})


@dataclass(frozen=True)
class ProbeResult:
    """One probe. ``ok`` False with ``rtt_ms`` None is a missing answer, never a 0 ms latency."""

    ok: bool
    rtt_ms: float | None = None
    error: str = ""  # timeout | unreachable | dns | refused | blocked | unsupported | ...


@dataclass
class Event:
    ts: float  # wall-clock seconds
    kind: str  # outage_start | outage_end | reconnect | slowdown | dns_issue | interface_down | interface_up |
    # speed_drop | transfer_interrupted | monitor_pause | monitor_resume | resume | monitor_start | monitor_stop
    severity: str  # info | warning | critical
    title: str
    detail: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    id: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Outage:
    start: float
    end: float | None  # None while it lasts
    kind: str  # offline | interface_down
    reason: str = ""
    truncated: bool = False  # closed because monitoring stopped (sleep, pause, exit), not because the line came back
    id: int = 0

    def duration(self, now: float) -> float:
        return max(0.0, (self.end if self.end is not None else now) - self.start)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SpeedResult:
    ts: float
    kind: str  # full | quick | down | up | download
    status: str  # ok | cancelled | failed
    provider: str = ""
    server: str = ""
    down_bps: float | None = None  # bytes per second
    up_bps: float | None = None
    ping_ms: float | None = None
    jitter_ms: float | None = None
    peak_bps: float | None = None
    bytes_down: int = 0
    bytes_up: int = 0
    duration_s: float = 0.0
    method: str = ""  # how the latency was taken: http (speed tests are not ICMP)
    warnings: list[str] = field(default_factory=list)
    error: str = ""
    id: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Aggregate:
    """One minute of measurements (or one hour once folded): what the history and the statistics read."""

    ts: float  # start of the bucket
    covered_s: float  # seconds actually monitored inside the bucket
    samples: int = 0
    lost: int = 0
    lat_avg: float | None = None
    lat_max: float | None = None
    lat_min: float | None = None
    jitter: float | None = None
    rx_avg: float | None = None  # bytes per second
    tx_avg: float | None = None
    rx_max: float | None = None
    tx_max: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Adapter:
    name: str
    up: bool
    speed_mbps: int = 0
    mtu: int = 0
    ipv4: tuple[tuple[str, str], ...] = ()  # (address, netmask)
    is_loopback: bool = False
    is_virtual: bool = False
    is_wifi: bool = False

    @property
    def usable(self) -> bool:
        """Up, with a real IPv4 address (not link-local, not loopback)."""
        return self.up and not self.is_loopback and any(not a.startswith(("169.254.", "127.")) for a, _ in self.ipv4)


@dataclass(frozen=True)
class Gateway:
    address: str
    adapter: str | None  # the adapter whose subnet contains it
