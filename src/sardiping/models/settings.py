"""User settings: one flat dataclass, stored as JSON in the ``kv`` table. Every value is checked and clamped on load."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from typing import Any
from urllib.parse import urlsplit

from .modules import DEFAULT_LAYOUT, clean_layout

_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9._-]{0,251}[A-Za-z0-9])?$")
LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1", "[::1]")
CHART_KINDS = ("latency", "down", "up", "loss", "outages")
RANGES: dict[str, tuple[float, float]] = {
    "latency_interval_s": (1.0, 60.0),  # one ping per second is the usual ceiling: never faster
    "traffic_interval_s": (0.5, 10.0),
    "deep_interval_s": (5.0, 600.0),
    "probe_timeout_ms": (200, 5000),
    "latency_warn_ms": (20, 2000),
    "loss_warn_pct": (1.0, 50.0),
    "jitter_warn_ms": (5, 500),
    "fail_streak": (2, 20),
    "detail_days": (1, 365),
    "history_days": (7, 3650),
    "speedtest_duration_s": (4, 30),
    "streams_down": (1, 8),
    "streams_up": (1, 8),
    "download_budget_mb": (10, 10_000),
    "daily_budget_mb": (100, 100_000),
    "assistant_max_test_mb": (10, 10_000),
}


@dataclass
class Server:
    """A speed-test server (LibreSpeed protocol, or Cloudflare's for the built-in default) or a download source.
    ``https`` is required unless it is loopback."""

    name: str
    url: str
    allow_http: bool = False  # explicit opt-in for a plain-HTTP server on a trusted network
    provider: str = "librespeed"  # librespeed | cloudflare; never stored: only the built-in default is not LibreSpeed

    def valid(self) -> bool:
        parts = urlsplit(self.url)
        if parts.scheme == "https":
            return bool(parts.hostname)
        return parts.scheme == "http" and bool(parts.hostname) and (parts.hostname in LOOPBACK_HOSTS or self.allow_http)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "url": self.url, "allow_http": self.allow_http}


# Used when the user configured nothing, so that "Test complet" always measures something (docs/mesures-reseau.md).
DEFAULT_SERVER = Server("Cloudflare", "https://speed.cloudflare.com", provider="cloudflare")


def _host_list(raw: object, default: list[str], port: bool = False) -> list[str]:
    if not isinstance(raw, list):
        return list(default)
    out: list[str] = []
    for item in raw:
        text = str(item).strip()
        host, _, number = text.rpartition(":") if port else (text, "", "")
        if port and not (number.isdigit() and 0 < int(number) < 65536):
            continue
        if _HOST.match(host if port else text) and text not in out:
            out.append(text)
    return out[:8] or list(default)


def _servers(raw: object) -> list[Server]:
    out: list[Server] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict):
            server = Server(
                str(item.get("name", "")).strip()[:60], str(item.get("url", "")).strip(), bool(item.get("allow_http"))
            )
            if server.name and server.name != DEFAULT_SERVER.name and server.valid():
                out.append(server)
    return out[:16]


@dataclass
class Settings:
    # --- measurement ---------------------------------------------------------------------------------------------
    latency_interval_s: float = 1.0
    traffic_interval_s: float = 1.0
    deep_interval_s: float = 10.0
    probe_timeout_ms: int = 1500
    interface: str = "auto"  # "auto" follows the default route
    icmp_targets: list[str] = field(
        default_factory=lambda: ["1.1.1.1", "8.8.8.8", "9.9.9.9"]
    )  # the first one is pinged
    tcp_targets: list[str] = field(default_factory=lambda: ["1.1.1.1:443", "8.8.8.8:443"])
    dns_name: str = "www.msftconnecttest.com"
    https_url: str = "https://cp.cloudflare.com/generate_204"  # TLS-valid, answers 204; msftconnecttest.com has no certificate for www.
    # --- alert thresholds ----------------------------------------------------------------------------------------
    latency_warn_ms: int = 150
    loss_warn_pct: float = 5.0
    jitter_warn_ms: int = 50
    fail_streak: int = 3
    # --- notifications -------------------------------------------------------------------------------------------
    notify_outage: bool = True
    notify_reconnect: bool = True
    notify_degraded: bool = True
    # --- history -------------------------------------------------------------------------------------------------
    detail_days: int = 30  # per-minute records; older ones are folded into hourly records
    history_days: int = 365  # events, outages, speed tests and hourly records
    # --- speed tests and downloads ---------------------------------------------------------------------------------
    speedtest_servers: list[Server] = field(default_factory=list)  # the user's own; the built-in default comes after
    speedtest_server: str = ""
    speedtest_duration_s: int = 10
    streams_down: int = 4
    streams_up: int = 3
    download_budget_mb: int = 1000  # per direction for a speed test, total for a real download test
    daily_budget_mb: int = 5000  # all active tests together, per day
    rate_unit: str = "mbps"  # primary unit of every displayed rate: mbps | mo_s
    # --- compact window ------------------------------------------------------------------------------------------
    compact_layout: list[str] = field(default_factory=lambda: list(DEFAULT_LAYOUT))
    compact_on_top: bool = False
    full_on_top: bool = False  # the same pin, for the full window
    compact_charts_open: bool = False
    compact_show_interface: bool = True
    compact_show_charts: bool = True
    chart_kind: str = "latency"
    window_pos: list[int] | None = None
    remember_position: bool = True
    close_to_tray: bool = True
    minimize_to_tray: bool = False
    start_mode: str = "compact"  # compact | full
    # --- system --------------------------------------------------------------------------------------------------
    assistant_api: bool = True
    assistant_tests: bool = True  # may an assistant start active tests (they use data)
    assistant_max_test_mb: int = 500
    illustrations: bool = True
    language: str = "fr"
    first_run_done: bool = False

    # ------------------------------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            data[f.name] = [s.to_dict() for s in value] if f.name == "speedtest_servers" else value
        return data

    @classmethod
    def from_dict(cls, raw: object) -> Settings:
        base = cls()
        if not isinstance(raw, dict):
            return base
        for f in fields(cls):
            if f.name not in raw:
                continue
            value, default = raw[f.name], getattr(base, f.name)
            if f.name == "speedtest_servers":
                setattr(base, f.name, _servers(value))
            elif f.name == "icmp_targets":
                base.icmp_targets = _host_list(value, default)
            elif f.name == "tcp_targets":
                base.tcp_targets = _host_list(value, default, port=True)
            elif f.name == "compact_layout":
                base.compact_layout = clean_layout(value)
            elif f.name == "window_pos":
                ok = (
                    isinstance(value, list)
                    and len(value) == 2
                    and all(isinstance(v, int) and abs(v) < 100_000 for v in value)
                )
                base.window_pos = list(value) if ok else None
            elif isinstance(default, bool):
                setattr(base, f.name, value if isinstance(value, bool) else default)
            elif isinstance(default, int | float) and not isinstance(default, bool):
                if isinstance(value, int | float) and not isinstance(value, bool):
                    low, high = RANGES.get(f.name, (float("-inf"), float("inf")))
                    number = min(max(value, low), high)
                    setattr(base, f.name, type(default)(number))
            elif isinstance(default, str) and isinstance(value, str):
                setattr(base, f.name, value.strip()[:300])
        if base.chart_kind not in CHART_KINDS:
            base.chart_kind = "latency"
        if base.rate_unit not in ("mbps", "mo_s"):
            base.rate_unit = "mbps"
        if base.start_mode not in ("compact", "full"):
            base.start_mode = "compact"
        defaults = cls()
        if urlsplit(base.https_url).scheme != "https" or not urlsplit(base.https_url).hostname:
            base.https_url = defaults.https_url  # the HTTPS check is HTTPS: nothing else is ever requested
        if not _HOST.match(base.dns_name):
            base.dns_name = defaults.dns_name
        if base.speedtest_server and base.speedtest_server not in {s.name for s in base.all_servers()}:
            base.speedtest_server = ""
        return base

    def all_servers(self) -> list[Server]:
        return [*self.speedtest_servers, DEFAULT_SERVER]

    def chosen_server(self) -> Server:
        """The selected speed-test server, else the user's first own one, else the built-in default."""
        servers = self.all_servers()
        return next((s for s in servers if s.name == self.speedtest_server), servers[0])
