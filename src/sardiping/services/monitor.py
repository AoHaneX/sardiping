"""The monitoring engine: it measures, decides and remembers, whatever windows are open. No Qt.

Three threads (latency, traffic, deep check) each run a ``tick_*`` method on their own schedule; a tick never starts
while the previous one of the same kind is still running, and a late tick is skipped rather than caught up, so probes
never pile up. The ticks are public so that tests drive the engine step by step with a fake clock and fake probes.

Everything shared (state, window, series) is guarded by one lock; probes run outside of it. The windows read
``snapshot()`` and ``drain_events()``; nothing here knows about them.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from statistics import median
from typing import Any

from .. import __version__
from ..core.clock import Clock, SystemClock, local_day_start
from ..core.latency import LatencyWindow
from ..core.outages import OutageTracker
from ..core.slowdown import TransferWatcher, speed_drop
from ..core.state import ConnectionAnalyzer, Evidence, Thresholds, Verdict
from ..core.traffic import TrafficMeter
from ..core.units import format_duration, format_rate
from ..i18n import tr
from ..models.records import (
    Adapter,
    Aggregate,
    ConnState,
    Event,
    Gateway,
    Outage,
    ProbeResult,
    SpeedResult,
)
from ..models.settings import Settings
from ..models.snapshot import Snapshot
from ..storage.database import Database
from .probes import Probes

log = logging.getLogger(__name__)

SERIES_LEN = 1800  # points kept for the charts: 30 minutes at one reading per second
FAST_DEEP_S = 3.0  # deep checks while probes fail: confirm (or clear) an outage quickly
MIN_DEEP_SPACING_S = 2.0
GRACE_S = 20.0  # after a resume from sleep, outages are not declared while the adapters come back
GATEWAY_PORTS = (443, 80, 53)  # a box that filters ICMP often still answers on one of these
PURGE_EVERY_S = 86400.0  # old minute records are folded into hours and the retention applied once a day


@dataclass
class _Deep:
    gateway: Gateway | None = None
    gateway_ok: bool | None = None
    external_ok: int = 0
    external_total: int = 0
    dns_ok: bool | None = None
    dns_ms: float | None = None
    https_ok: bool | None = None
    wifi: int | None = None
    hosts_ok: dict[str, bool] = field(default_factory=dict)
    icmp_any: bool = False
    icmp_results: list[bool] = field(default_factory=list)  # in the order of the settings lists
    tcp_results: list[bool] = field(default_factory=list)
    tcp_any: bool = False


@dataclass
class _Bucket:
    ts: float
    covered_s: float = 0.0  # monitored time
    rate_s: float = 0.0  # of which with a measured rate (no counters while the interface is down)
    samples: int = 0
    lost: int = 0
    rtts: list[float] = field(default_factory=list)
    rx_bytes: float = 0.0
    tx_bytes: float = 0.0
    rx_max: float = 0.0
    tx_max: float = 0.0


@dataclass
class _Day:
    start: float
    covered_s: float = 0.0
    outages: int = 0
    outage_s: float = 0.0


def thresholds_from(s: Settings) -> Thresholds:
    return Thresholds(latency_warn_ms=s.latency_warn_ms, loss_warn_pct=s.loss_warn_pct, jitter_warn_ms=s.jitter_warn_ms,
                      fail_streak=s.fail_streak)  # fmt: skip


def _split_target(text: str) -> tuple[str, int]:
    host, _, port = text.rpartition(":")
    return host, int(port)


class MonitorEngine:
    def __init__(
        self, settings: Settings, probes: Probes, clock: Clock | None = None, store: Database | None = None
    ) -> None:
        self.clock: Clock = clock or SystemClock()
        self.probes, self.store = probes, store
        self._lock = threading.RLock()
        self._settings = settings
        self._analyzer = ConnectionAnalyzer(thresholds_from(settings))
        self._window = LatencyWindow(60)
        self._meter = TrafficMeter()
        self._watcher = TransferWatcher()
        self._tracker = OutageTracker()
        self._series: dict[str, deque[tuple[float, float | None]]] = {
            k: deque(maxlen=SERIES_LEN) for k in ("latency", "rx", "tx")
        }
        self._events: deque[Event] = deque(maxlen=200)
        self._outages: deque[Outage] = deque(maxlen=50)
        self._method, self._primary, self._icmp_blocked = "icmp", 0, False
        self._fail_streak = self._ok_streak = 0
        self._onset: float | None = None
        self._deep: _Deep | None = None
        self._deep_seq = 0
        self._adapters: list[Adapter] = []
        self._adapters_at = -1e9
        self._adapters_seq = self._iface_seq = 0  # readings of the adapters; the one the interface state comes from
        self._gateway: Gateway | None = None
        self._interface: str | None = None
        self._interface_up: bool | None = None
        self._rx: float | None = None
        self._tx: float | None = None
        self._paused = False
        self._test_active = False
        self._grace_until = -1.0
        self._verdict = Verdict(ConnState.UNKNOWN)
        self._last_tick: tuple[float, float] | None = None  # (monotonic, wall) of the previous traffic tick
        self._last_resume_notice = -1e9
        self._bucket: _Bucket | None = None
        self._day = _Day(local_day_start(self.clock.wall()))
        self._last_outage: Outage | None = None
        self._last_speed: tuple[float | None, float | None, float | None] = (None, None, None)
        self._stop = threading.Event()
        self._deep_now = threading.Event()
        self._threads: list[threading.Thread] = []
        self._last_deep_run = -1e9

    # ================================================================================================================
    # lifecycle
    # ================================================================================================================
    def start(self) -> None:
        now = self.clock.wall()
        with self._lock:
            if self.store is not None:
                self._safe(self.store.recover, now)
                self._load_stats(now)
                if (
                    self.store.recovered_from is not None
                ):  # the history starts empty: say why, and where the old file is
                    self._emit(Event(now, "database_recovered", "warning", tr("Base de données illisible mise de côté."),
                                     tr("L'ancien fichier est conservé : {path}").format(path=self.store.recovered_from)))  # fmt: skip
            self._emit(Event(now, "monitor_start", "info", tr("Surveillance démarrée."), data={"version": __version__}))
        for name, tick, interval in (
            ("latency", self.tick_latency, lambda: self._settings.latency_interval_s),
            ("traffic", self.tick_traffic, lambda: self._settings.traffic_interval_s),
        ):
            self._spawn(name, tick, interval)
        self._spawn("deep", self.tick_deep, self._deep_interval, self._deep_now)
        self._spawn("housekeeping", self.tick_housekeeping, lambda: 3600.0)  # first pass at once, then hourly

    def stop(self) -> None:
        self._stop.set()
        self._deep_now.set()
        for thread in self._threads:
            thread.join(timeout=5.0)
        self._threads.clear()
        now = self.clock.wall()
        with self._lock:
            self._close_open_outage(now)
            self._flush_bucket(now)
            self._emit(Event(now, "monitor_stop", "info", tr("Surveillance arrêtée.")))

    def _spawn(
        self, name: str, tick: Callable[[], None], interval: Callable[[], float], wake: threading.Event | None = None
    ) -> None:
        def run() -> None:
            due = time.monotonic()
            while not self._stop.is_set():
                try:
                    tick()
                except Exception:  # noqa: BLE001 - one failed tick must never stop the monitoring
                    log.exception("The %s tick failed", name)
                due += interval()
                delay = due - time.monotonic()
                if delay < 0:
                    due, delay = time.monotonic(), 0.0  # late: skip, never catch up with a burst
                (wake or self._stop).wait(delay)
                if wake is not None:
                    wake.clear()

        thread = threading.Thread(target=run, name=f"sardiping-{name}", daemon=True)
        self._threads.append(thread)
        thread.start()

    def _deep_interval(self) -> float:
        with self._lock:
            urgent = self._fail_streak >= 2 or self._analyzer.hard_state is not None
            return min(self._settings.deep_interval_s, FAST_DEEP_S) if urgent else self._settings.deep_interval_s

    def apply_settings(self, settings: Settings) -> None:
        with self._lock:
            self._settings = settings
            self._analyzer.th = thresholds_from(settings)
            self._primary = 0
        self._deep_now.set()

    def pause(self) -> None:
        now = self.clock.wall()
        with self._lock:
            if self._paused:
                return
            self._close_open_outage(now)
            self._flush_bucket(now)
            self._paused = True
            self._reset_measures()
            self._verdict = Verdict(ConnState.PAUSED, (tr("Surveillance suspendue."),))
            self._emit(Event(now, "monitor_pause", "info", tr("Surveillance suspendue par l'utilisateur.")))

    def resume(self) -> None:
        now = self.clock.wall()
        with self._lock:
            if not self._paused:
                return
            self._paused = False
            self._grace_until = self.clock.monotonic() + GRACE_S
            self._last_tick = None
            self._verdict = Verdict(ConnState.UNKNOWN)
            self._emit(Event(now, "monitor_resume", "info", tr("Surveillance reprise.")))
        self._deep_now.set()

    @property
    def paused(self) -> bool:
        return self._paused

    def set_test_active(self, active: bool) -> None:
        """An active test loads the line: latency and loss are then measured under load, not on an idle connection."""
        with self._lock:
            self._test_active = active

    def notify_resume(self) -> None:
        """Windows says the PC woke up: handle it at once instead of waiting for the gap detector."""
        now_m, now_w = self.clock.monotonic(), self.clock.wall()
        with self._lock:
            if self._paused or now_m - self._last_resume_notice < 5.0:
                return
            self._last_resume_notice = now_m
            last_w = self._last_tick[1] if self._last_tick else now_w
            self._handle_gap(now_m, now_w, last_w, now_w - last_w)
            self._last_tick = (now_m, now_w)  # else the next traffic tick sees the same gap and handles it again

    # ================================================================================================================
    # ticks
    # ================================================================================================================
    def tick_latency(self) -> None:
        with self._lock:
            if self._paused:
                return
            s, method, idx = self._settings, self._method, self._primary
            icmp, tcp = s.icmp_targets, s.tcp_targets
        if method == "icmp" or not tcp:
            result = self.probes.icmp.ping(icmp[idx % len(icmp)], s.probe_timeout_ms)
        else:
            host, port = _split_target(tcp[idx % len(tcp)])
            result = self.probes.tcp.connect(host, port, s.probe_timeout_ms)
        now_m, now_w = self.clock.monotonic(), self.clock.wall()
        with self._lock:
            if self._paused or method != self._method:  # the method changed while this probe was in flight: stale
                return
            self._record_probe(result, now_w)
            self._evaluate(now_m, now_w)
            if self._fail_streak >= 2:
                self._deep_now.set()  # confirm quickly with the other destinations

    def tick_traffic(self) -> None:
        now_m, now_w = self.clock.monotonic(), self.clock.wall()
        with self._lock:
            previous = self._last_tick
            if previous is not None:
                gap = max(now_w - previous[1], now_m - previous[0])
                if gap > max(10.0, 5 * self._settings.traffic_interval_s):
                    self._handle_gap(now_m, now_w, previous[1], gap)
                    previous = None  # the time asleep is not monitored time
            self._last_tick = (now_m, now_w)
            if self._paused:
                return
            interface = self._settings.interface
            refresh = now_m - self._adapters_at > 2.0
        adapters = self._read(self.probes.net.adapters) if refresh else None
        counters = self._read(self.probes.net.counters) or {}
        with self._lock:
            if self._paused:
                return
            if adapters is not None:
                self._adapters, self._adapters_at = adapters, now_m
                self._adapters_seq += 1
            key = self._pick_interface(interface)
            rx, tx = counters.get(key, (None, None)) if key else (None, None)
            sample = self._meter.update(now_m, key, rx, tx)
            self._rx, self._tx = sample.rx_bps, sample.tx_bps
            dt = now_m - previous[0] if previous else 0.0
            self._series["rx"].append((now_w, sample.rx_bps))
            self._series["tx"].append((now_w, sample.tx_bps))
            self._account_traffic(now_w, dt, sample.rx_bps, sample.tx_bps)
            if not self._test_active and self._watcher.update(now_m, sample.rx_bps, self._fail_streak > 0):
                self._emit(Event(now_w, "transfer_interrupted", "warning", tr("Interruption pendant un transfert."),
                                 tr("Le débit reçu s'est effondré alors que les sondes restaient sans réponse."),
                                 {"notify": "degraded"}))  # fmt: skip
            self._evaluate(now_m, now_w)

    def tick_deep(self) -> None:
        now_m = self.clock.monotonic()
        with self._lock:
            if self._paused or now_m - self._last_deep_run < MIN_DEEP_SPACING_S:
                return
            self._last_deep_run = now_m
            s = self._settings
        net = self.probes.net
        adapters = self._read(net.adapters)
        gateway = self._read(net.default_gateway)
        deep = self._run_checks(s, gateway)
        with self._lock:
            if self._paused:
                return
            if adapters is not None:
                self._adapters, self._adapters_at = adapters, self.clock.monotonic()
                self._adapters_seq += 1
            self._gateway = gateway
            self._deep, self._deep_seq = deep, self._deep_seq + 1
            self._adapt_method(deep)
            self._evaluate(self.clock.monotonic(), self.clock.wall())

    def tick_housekeeping(self) -> None:
        """Once a day, off every other thread: fold minute records older than ``detail_days`` into hours, drop what is older
        than ``history_days``. The date of the last pass is stored, so a restart does not repeat it."""
        if self.store is None:
            return
        now = self.clock.wall()
        if now - (self.store.kv_get("last_purge", 0.0) or 0.0) < PURGE_EVERY_S:
            return
        with self._lock:
            detail, history = self._settings.detail_days, self._settings.history_days
        # shortcut: the very first pass over a year of minutes holds the database ~1 s (later ones are tiny)
        self.store.fold_and_purge(now, detail, history)
        self.store.kv_set("last_purge", now)

    # ================================================================================================================
    # measurement helpers
    # ================================================================================================================
    @staticmethod
    def _read(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - an unreadable adapter list is "unknown", not a crash
            log.exception("A network information call failed")
            return None

    def _run_checks(self, s: Settings, gateway: Gateway | None) -> _Deep:
        p, t = self.probes, s.probe_timeout_ms
        deep = _Deep(gateway=gateway)
        with ThreadPoolExecutor(max_workers=10, thread_name_prefix="sardiping-deep") as pool:
            icmp = {h: pool.submit(p.icmp.ping, h, t) for h in s.icmp_targets}
            tcp = {x: pool.submit(p.tcp.connect, *_split_target(x), t) for x in s.tcp_targets}
            gw_icmp = pool.submit(p.icmp.ping, gateway.address, t) if gateway else None
            dns = pool.submit(p.dns.resolve, s.dns_name, max(t, 2500)) if s.dns_name else None
            https = pool.submit(p.http.check, s.https_url, max(t, 2500)) if s.https_url else None
            wifi = pool.submit(p.net.wifi_signal) if any(a.is_wifi and a.usable for a in self._adapters) else None
            gw_ok = gw_icmp.result().ok if gw_icmp else None
            if gateway and not gw_ok:  # the box may only filter ICMP: try the ports it usually serves, in parallel
                ports = [pool.submit(p.tcp.connect, gateway.address, port, t) for port in GATEWAY_PORTS]
                gw_ok = any(f.result().ok for f in ports)
            icmp_r = {h: f.result() for h, f in icmp.items()}
            tcp_r = {x: f.result() for x, f in tcp.items()}
            dns_r = dns.result() if dns else None
            https_r = https.result() if https else None
            deep.wifi = self._read(wifi.result) if wifi else None
        tcp_by_host: dict[str, bool] = {}
        for target, result in tcp_r.items():
            host = _split_target(target)[0]
            tcp_by_host[host] = tcp_by_host.get(host, False) or result.ok
        hosts = list(dict.fromkeys([*icmp_r, *tcp_by_host]))
        deep.hosts_ok = {h: bool((icmp_r.get(h) and icmp_r[h].ok) or tcp_by_host.get(h)) for h in hosts}
        deep.icmp_results, deep.tcp_results = [r.ok for r in icmp_r.values()], [r.ok for r in tcp_r.values()]
        deep.external_total = len(hosts) + (1 if https_r else 0)
        deep.external_ok = sum(deep.hosts_ok.values()) + (1 if https_r and https_r.ok else 0)
        deep.gateway_ok = gw_ok
        deep.dns_ok = None if dns_r is None else dns_r.ok
        deep.dns_ms = dns_r.rtt_ms if dns_r else None
        deep.https_ok = None if https_r is None else https_r.ok
        deep.icmp_any, deep.tcp_any = any(r.ok for r in icmp_r.values()), any(r.ok for r in tcp_r.values())
        return deep

    def _adapt_method(self, deep: _Deep) -> None:
        """Choose how latency is measured. ICMP blocked while TCP works switches to TCP (and says so); and back."""
        icmp_any, tcp_any = deep.icmp_any, deep.tcp_any
        s = self._settings
        if self._method == "icmp" and self._fail_streak >= 2 and not icmp_any and tcp_any and s.tcp_targets:
            self._method, self._icmp_blocked = "tcp", True
            self._window.clear()
            self._fail_streak = 0
            self._emit(Event(self.clock.wall(), "icmp_blocked", "info", tr("Ping ICMP filtré."),
                             tr("TCP répond : la latence est désormais mesurée en TCP (ce n'est pas un ping ICMP).")))  # fmt: skip
        elif self._method == "tcp" and icmp_any:
            self._method, self._icmp_blocked = "icmp", False
            self._window.clear()
            self._fail_streak = 0
        elif self._fail_streak >= 2 and deep.external_ok:
            # the pinged destination is the one that fails: move to the first one that answers with the same method
            results = deep.icmp_results if self._method == "icmp" else deep.tcp_results
            if results and not results[self._primary % len(results)]:
                better = next((i for i, ok in enumerate(results) if ok), None)
                if better is not None:
                    self._primary, self._fail_streak = better, 0
                    self._window.clear()

    def _pick_interface(self, wanted: str) -> str | None:
        if self._adapters_seq == 0:  # no reading yet: the interface is unknown, not down
            self._interface_up = None
            return None
        self._iface_seq = self._adapters_seq
        usable = [a for a in self._adapters if a.usable]
        self._interface_up = bool(usable) if wanted == "auto" else any(a.name == wanted for a in usable)
        if wanted != "auto":
            self._interface = wanted if self._interface_up else None
        else:
            by_gateway = self._gateway.adapter if self._gateway else None
            physical = [a.name for a in usable if not a.is_virtual]
            self._interface = (
                by_gateway
                if by_gateway in {a.name for a in usable}
                else next(iter(physical or [a.name for a in usable]), None)
            )
        return self._interface

    # ================================================================================================================
    # recording
    # ================================================================================================================
    def _record_probe(self, result: ProbeResult, now_w: float) -> None:
        rtt = result.rtt_ms if result.ok else None
        self._window.add(rtt)
        if result.ok:
            self._ok_streak, self._fail_streak, self._onset = self._ok_streak + 1, 0, None
        else:
            self._ok_streak, self._fail_streak = 0, self._fail_streak + 1
            self._onset = self._onset or now_w
        self._series["latency"].append((now_w, rtt))
        b = self._bucket_for(now_w)
        b.samples += 1
        if rtt is None:
            b.lost += 1
        else:
            b.rtts.append(rtt)

    def _account_traffic(self, now_w: float, dt: float, rx: float | None, tx: float | None) -> None:
        if dt <= 0:
            return
        b = self._bucket_for(now_w)
        b.covered_s += dt  # monitored time, with or without counters: the availability divides by it
        if rx is not None and tx is not None:
            b.rate_s += dt
            b.rx_bytes += rx * dt
            b.tx_bytes += tx * dt
            b.rx_max, b.tx_max = max(b.rx_max, rx), max(b.tx_max, tx)
        if local_day_start(now_w) != self._day.start:
            self._day = _Day(local_day_start(now_w))
        self._day.covered_s += dt

    def _bucket_for(self, now_w: float) -> _Bucket:
        minute = float(int(now_w // 60) * 60)
        if self._bucket is not None and self._bucket.ts != minute:
            self._flush_bucket(now_w)
        if self._bucket is None:
            self._bucket = _Bucket(minute)
        return self._bucket

    def _flush_bucket(self, now_w: float) -> None:
        b, self._bucket = self._bucket, None
        if b is None or self.store is None or (b.samples == 0 and b.covered_s == 0):
            return
        answered = len(b.rtts)
        rate_s = b.rate_s or 1.0
        agg = Aggregate(
            b.ts, b.covered_s, b.samples, b.lost,
            sum(b.rtts) / answered if answered else None, max(b.rtts) if answered else None,
            min(b.rtts) if answered else None, self._window.jitter(),
            b.rx_bytes / rate_s if b.rate_s else None, b.tx_bytes / rate_s if b.rate_s else None,
            b.rx_max if b.rate_s else None, b.tx_max if b.rate_s else None,
        )  # fmt: skip
        self._safe(self.store.add_aggregate, agg)
        self._safe(self.store.kv_set, "heartbeat", now_w)

    def _reset_measures(self) -> None:
        self._analyzer.reset()
        self._window.clear()
        self._meter.reset()
        self._watcher.reset()
        self._fail_streak = self._ok_streak = 0
        self._onset = None
        self._rx = self._tx = None
        self._deep = None

    def _safe(self, fn: Callable[..., Any], *args: Any) -> Any:
        try:
            return fn(*args)
        except Exception:  # noqa: BLE001 - a storage problem must not stop the measurements
            log.exception("A storage call failed")
            return None

    def _emit(self, event: Event) -> None:
        self._events.append(event)
        if self.store is not None:
            self._safe(self.store.add_event, event)

    # ================================================================================================================
    # decisions
    # ================================================================================================================
    def _evidence(self, now_m: float) -> Evidence:
        d, w = self._deep, self._window
        return Evidence(
            grace=now_m < self._grace_until,
            interface_up=self._interface_up,
            iface_seq=self._iface_seq,
            gateway_ok=d.gateway_ok if d else None,
            external_ok=d.external_ok if d else None,
            external_total=d.external_total if d else 0,
            dns_ok=d.dns_ok if d else None,
            deep_seq=self._deep_seq,
            probe_fail_streak=self._fail_streak,
            probe_ok_streak=self._ok_streak,
            probes_in_window=w.count,
            loss_pct=w.loss_pct(),
            latency_ms=w.recent_average(10),
            jitter_ms=w.jitter(),
            icmp_blocked=self._icmp_blocked,
            loaded=self._test_active,
        )

    def _evaluate(self, now_m: float, now_w: float) -> None:
        verdict = self._analyzer.evaluate(now_m, self._evidence(now_m))
        previous, self._verdict = self._verdict, verdict
        if verdict.state != previous.state:
            self._on_transition(previous.state, verdict, now_w)

    def _on_transition(self, before: ConnState, after: Verdict, now_w: float) -> None:
        state = after.state
        reason = " ".join(after.reasons)[:400]
        action, outage = self._tracker.update(state, now_w, self._onset, reason)
        if action == "opened" and outage is not None:
            self._safe(self._persist_outage, outage)
            self._outages.append(outage)
            self._last_outage = outage
            self._day.outages += 1
            label = (
                tr("Connexion Internet probablement indisponible.")
                if state == ConnState.OFFLINE
                else tr("Interface réseau déconnectée.")
            )
            self._emit(Event(now_w, "outage_start" if state == ConnState.OFFLINE else "interface_down", "critical", label, reason,
                             {"notify": "outage", "outage_kind": outage.kind}))  # fmt: skip
        elif action == "changed" and outage is not None:
            self._safe(self._persist_outage, outage)
        elif action == "closed" and outage is not None:
            self._safe(self._persist_outage, outage)
            self._day.outage_s += outage.duration(now_w)
            self._window.clear()  # the failed probes of the outage must not read as packet loss afterwards
            self._fail_streak = 0
            lasted = format_duration(outage.duration(now_w))
            self._emit(Event(now_w, "reconnect", "info", tr("Connexion rétablie."),
                             tr("Coupure de {d}.").format(d=lasted), {"notify": "reconnect", "seconds": outage.duration(now_w)}))  # fmt: skip
        if state == ConnState.DNS_FAILURE:
            self._emit(Event(now_w, "dns_issue", "warning", tr("Panne DNS probable."), reason, {"notify": "degraded"}))
        elif before == ConnState.DNS_FAILURE:
            self._emit(Event(now_w, "dns_ok", "info", tr("La résolution DNS fonctionne de nouveau.")))
        if state in (ConnState.DEGRADED, ConnState.HIGH_LATENCY, ConnState.PACKET_LOSS) and before not in (
            ConnState.DEGRADED, ConnState.HIGH_LATENCY, ConnState.PACKET_LOSS,
        ):  # fmt: skip
            self._emit(
                Event(
                    now_w,
                    "slowdown",
                    "warning",
                    tr("Connexion dégradée."),
                    reason,
                    {"notify": "degraded", "state": state.value},
                )
            )

    def _persist_outage(self, outage: Outage) -> None:
        if self.store is None:
            return
        if outage.id:
            self.store.update_outage(outage)
        else:
            self.store.add_outage(outage)

    def _close_open_outage(self, at_wall: float) -> None:
        closed = self._tracker.truncate(at_wall)
        if closed is not None:
            self._safe(self._persist_outage, closed)
            self._day.outage_s += closed.duration(at_wall)

    def _handle_gap(self, now_m: float, now_w: float, last_w: float, gap: float) -> None:
        """The monitoring was not running for ``gap`` seconds (sleep, hibernation, frozen process): not an outage."""
        self._close_open_outage(last_w)
        self._flush_bucket(last_w)
        self._reset_measures()
        self._grace_until = now_m + GRACE_S
        self._verdict = Verdict(ConnState.UNKNOWN)
        self._emit(Event(now_w, "resume", "info", tr("Reprise après une interruption de la surveillance."),
                         tr("{d} non surveillées (veille, hibernation ou arrêt) : ce n'est pas une coupure.").format(d=format_duration(gap)),
                         {"seconds": gap}))  # fmt: skip
        self._deep_now.set()

    # ================================================================================================================
    # reading
    # ================================================================================================================
    def _load_stats(self, now: float) -> None:
        if self.store is None:
            return
        start = local_day_start(now)
        stats = self._safe(self.store.period_stats, start, now) or {}
        self._day = _Day(start, stats.get("monitored_s", 0.0), stats.get("outages", 0), stats.get("outage_s", 0.0))
        self._last_outage = self._safe(self.store.last_outage)
        speeds = self._safe(self.store.speeds, 0, 1e12, "", 20) or []
        down = next((r for r in speeds if r.down_bps and r.status == "ok" and r.kind != "download"), None)
        up = next((r for r in speeds if r.up_bps and r.status == "ok"), None)
        stamp = max((r.ts for r in (down, up) if r), default=None)
        self._last_speed = (down.down_bps if down else None, up.up_bps if up else None, stamp)

    def note_speedtest(self, result: SpeedResult) -> None:
        """A speed test finished: remember it as the last *measured* rate, and compare it to comparable earlier tests."""
        with self._lock:
            if result.status != "ok":
                return
            down, up, ts = self._last_speed
            if result.kind != "download":
                down, up = result.down_bps or down, result.up_bps or up
            self._last_speed = (down, up, result.ts)
        if self.store is None or not result.down_bps or result.kind == "download":
            return
        previous = [
            r.down_bps for r in self._safe(self.store.speeds, 0, result.ts - 1, result.kind, 20) or []
            if r.server == result.server and r.status == "ok" and r.down_bps
        ]  # fmt: skip
        share = speed_drop(result.down_bps, previous)
        if share is not None:
            usual = median(previous)
            detail = tr("Ce test donne {a} contre {b} habituellement sur le même serveur ({p} %).")
            with self._lock:
                self._emit(Event(result.ts, "speed_drop", "warning", tr("Débit disponible en baisse."),
                                 detail.format(a=format_rate(result.down_bps), b=format_rate(usual), p=round(share * 100)),
                                 {"notify": "degraded", "share": share}))  # fmt: skip

    def snapshot(self) -> Snapshot:
        now_w = self.clock.wall()
        with self._lock:
            w, d, v = self._window, self._deep, self._verdict
            adapter = next((a for a in self._adapters if a.name == self._interface), None)
            open_outage = self._tracker.current
            open_s = open_outage.duration(now_w) if open_outage else 0.0
            outage_s = self._day.outage_s + open_s
            covered = self._day.covered_s
            last = self._last_outage
            target = (
                self._settings.icmp_targets[self._primary % len(self._settings.icmp_targets)]
                if self._method == "icmp"
                else (
                    self._settings.tcp_targets[self._primary % len(self._settings.tcp_targets)]
                    if self._settings.tcp_targets
                    else ""
                )
            )
            return Snapshot(
                ts=now_w, state=v.state, reasons=v.reasons, paused=self._paused, test_active=self._test_active,
                interface=self._interface, interface_up=self._interface_up, link_mbps=adapter.speed_mbps if adapter else None,
                is_wifi=bool(adapter and adapter.is_wifi), gateway=self._gateway.address if self._gateway else None,
                gateway_ok=d.gateway_ok if d else None,
                latency_ms=w.last(), latency_avg_ms=w.average(), latency_max_ms=w.maximum(), latency_min_ms=w.minimum(),
                jitter_ms=w.jitter(), loss_pct=w.loss_pct(), probes=w.count, method=self._method if w.count else "none",
                target=target, icmp_blocked=self._icmp_blocked,
                rx_bps=self._rx, tx_bps=self._tx, peak_rx_bps=self._meter.peak_rx, peak_tx_bps=self._meter.peak_tx,
                dns_ok=d.dns_ok if d else None, dns_ms=d.dns_ms if d else None, https_ok=d.https_ok if d else None,
                external_ok=d.external_ok if d else None, external_total=d.external_total if d else 0,
                wifi_signal=d.wifi if d else None,
                outages_today=self._day.outages, outage_seconds_today=outage_s,
                availability_pct=None if covered < 30 else round(100.0 * max(0.0, 1 - outage_s / covered), 2),
                last_outage_start=last.start if last else None,
                last_outage_seconds=last.duration(now_w) if last else None,
                last_outage_ongoing=bool(open_outage),
                last_down_bps=self._last_speed[0], last_up_bps=self._last_speed[1], last_test_ts=self._last_speed[2],
            )  # fmt: skip

    def drain_events(self) -> list[Event]:
        with self._lock:
            events = list(self._events)
            self._events.clear()
            return events

    def series(self, kind: str, seconds: int = 600) -> list[tuple[float, float | None]]:
        """Recent points for the charts: ``latency`` (ms, None = lost), ``down`` / ``up`` (bytes/s), ``loss`` (%)."""
        now = self.clock.wall()
        with self._lock:
            if kind == "loss":
                points = [(t, v) for t, v in self._series["latency"] if t >= now - seconds]
                return [(t, 100.0 * sum(1 for _, x in points[max(0, i - 9): i + 1] if x is None) / len(points[max(0, i - 9): i + 1]))
                        for i, (t, _) in enumerate(points)]  # fmt: skip
            key = {"latency": "latency", "down": "rx", "up": "tx"}[kind]
            return [(t, v) for t, v in self._series[key] if t >= now - seconds]

    def recent_outages(self, seconds: int = 3600) -> list[Outage]:
        now = self.clock.wall()
        with self._lock:
            return [o for o in self._outages if (o.end if o.end is not None else now) >= now - seconds]

    @property
    def settings(self) -> Settings:
        return self._settings
