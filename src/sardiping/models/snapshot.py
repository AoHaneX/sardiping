"""The single read-only picture of the connection that every window, the tray and the assistants API read."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .records import ConnState


@dataclass(frozen=True)
class Snapshot:
    ts: float = 0.0  # wall clock of this picture
    state: ConnState = ConnState.UNKNOWN
    reasons: tuple[str, ...] = ()
    paused: bool = False
    test_active: bool = False  # an active test (speed test, download, diagnostic) is loading the line
    # --- adapter -------------------------------------------------------------------------------------------------
    interface: str | None = None
    interface_up: bool | None = None
    link_mbps: int | None = None
    is_wifi: bool = False
    gateway: str | None = None
    gateway_ok: bool | None = None
    # --- latency (all from one window of probes) -------------------------------------------------------------------
    latency_ms: float | None = None
    latency_avg_ms: float | None = None
    latency_max_ms: float | None = None
    latency_min_ms: float | None = None
    jitter_ms: float | None = None
    loss_pct: float | None = None
    probes: int = 0  # probes in the window
    method: str = "none"  # icmp | tcp | none: how the latency is measured (tcp is not a ping)
    target: str = ""
    icmp_blocked: bool = False  # ICMP unanswered while TCP works: the line is up, the ping is filtered
    # --- usage (bytes per second) ----------------------------------------------------------------------------------
    rx_bps: float | None = None
    tx_bps: float | None = None
    peak_rx_bps: float = 0.0
    peak_tx_bps: float = 0.0
    # --- deep check ----------------------------------------------------------------------------------------------
    dns_ok: bool | None = None
    dns_ms: float | None = None
    https_ok: bool | None = None
    external_ok: int | None = None
    external_total: int = 0
    wifi_signal: int | None = None  # percent
    # --- statistics ----------------------------------------------------------------------------------------------
    outages_today: int = 0
    outage_seconds_today: float = 0.0
    availability_pct: float | None = None  # over the period the app really monitored
    last_outage_start: float | None = None
    last_outage_seconds: float | None = None
    last_outage_ongoing: bool = False
    last_down_bps: float | None = None  # last *measured* available rate (active test), distinct from the used rate
    last_up_bps: float | None = None
    last_test_ts: float | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["state"] = self.state.value
        data["reasons"] = list(self.reasons)
        return data
