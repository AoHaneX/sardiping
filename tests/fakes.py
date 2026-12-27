"""Scriptable stand-ins for every port of the engine: no test needs a network."""

from __future__ import annotations

from collections import deque

from sardiping.core.clock import FakeClock
from sardiping.models.records import Adapter, Gateway, ProbeResult
from sardiping.models.settings import Settings
from sardiping.services.monitor import MonitorEngine
from sardiping.services.probes import Probes


class FakeIcmp:
    def __init__(self) -> None:
        self.alive, self.rtt, self.down_hosts = True, 20.0, set()
        self.script: deque[float | None] = deque()  # next answers: a time, or None for no answer
        self.calls: list[str] = []

    def ping(self, host: str, timeout_ms: int) -> ProbeResult:
        self.calls.append(host)
        if self.script:
            value = self.script.popleft()
            return ProbeResult(True, value) if value is not None else ProbeResult(False, None, "timeout")
        if not self.alive or host in self.down_hosts:
            return ProbeResult(False, None, "timeout")
        return ProbeResult(True, self.rtt)


class FakeTcp:
    def __init__(self) -> None:
        self.alive, self.rtt, self.down_hosts = True, 25.0, set()
        self.calls: list[tuple[str, int]] = []

    def connect(self, host: str, port: int, timeout_ms: int) -> ProbeResult:
        self.calls.append((host, port))
        if not self.alive or host in self.down_hosts:
            return ProbeResult(False, None, "timeout")
        return ProbeResult(True, self.rtt)


class FakeDns:
    def __init__(self) -> None:
        self.alive = True

    def resolve(self, name: str, timeout_ms: int) -> ProbeResult:
        return ProbeResult(True, 12.0) if self.alive else ProbeResult(False, None, "dns")


class FakeHttp:
    def __init__(self) -> None:
        self.alive = True

    def check(self, url: str, timeout_ms: int) -> ProbeResult:
        return ProbeResult(True, 60.0) if self.alive else ProbeResult(False, None, "timeout")


class FakeNet:
    def __init__(self) -> None:
        self.adapter_list = [Adapter("Ethernet", True, 1000, 1500, (("192.168.1.20", "255.255.255.0"),))]
        self.rx = self.tx = 0
        self.gateway = Gateway("192.168.1.1", "Ethernet")
        self.signal: int | None = None

    def adapters(self) -> list[Adapter]:
        return list(self.adapter_list)

    def counters(self) -> dict[str, tuple[int, int]]:
        return {a.name: (self.rx, self.tx) for a in self.adapter_list}

    def default_gateway(self) -> Gateway | None:
        return self.gateway

    def wifi_signal(self) -> int | None:
        return self.signal

    def set_up(self, up: bool) -> None:
        a = self.adapter_list[0]
        self.adapter_list = [Adapter(a.name, up, a.speed_mbps, a.mtu, a.ipv4, a.is_loopback, a.is_virtual, a.is_wifi)]


class Rig:
    """An engine on a fake clock with fake probes; ``run(seconds)`` plays what the three threads would do."""

    def __init__(self, settings: Settings | None = None, store=None) -> None:
        self.icmp, self.tcp, self.dns, self.http, self.net = FakeIcmp(), FakeTcp(), FakeDns(), FakeHttp(), FakeNet()
        self.clock = FakeClock()
        self.settings = settings or Settings()
        self.engine = MonitorEngine(
            self.settings, Probes(self.icmp, self.tcp, self.dns, self.http, self.net), self.clock, store
        )
        self.elapsed = 0

    def run(self, seconds: int, rx_per_s: int = 0, tx_per_s: int = 0) -> None:
        for _ in range(seconds):
            self.clock.advance(1.0)
            self.elapsed += 1
            self.net.rx += rx_per_s
            self.net.tx += tx_per_s
            self.engine.tick_traffic()
            self.engine.tick_latency()
            if self.engine._deep_now.is_set() or self.elapsed % self.settings.deep_interval_s == 0:
                self.engine._deep_now.clear()
                self.engine.tick_deep()

    def network(self, up: bool) -> None:
        self.icmp.alive = self.tcp.alive = self.dns.alive = self.http.alive = up

    @property
    def state(self) -> str:
        return self.engine.snapshot().state.value

    def kinds(self) -> list[str]:
        return [e.kind for e in self.engine.drain_events()]
