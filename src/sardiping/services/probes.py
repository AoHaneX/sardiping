"""The ports the monitoring engine measures through, and their portable implementations (sockets, DNS, HTTPS).

The engine only knows the ``Protocol`` classes, so every test replaces them with fakes and no test needs a network.
Windows-specific parts (ICMP through the IP Helper API, adapters, gateway, Wi-Fi signal) live in ``platform/``.
"""

from __future__ import annotations

import socket
import threading
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from .. import __version__
from ..models.records import Adapter, Gateway, ProbeResult

USER_AGENT = f"SardiPing/{__version__} (connectivity check)"


class IcmpProber(Protocol):
    def ping(self, host: str, timeout_ms: int) -> ProbeResult: ...


class TcpProber(Protocol):
    def connect(self, host: str, port: int, timeout_ms: int) -> ProbeResult: ...


class DnsResolver(Protocol):
    def resolve(self, name: str, timeout_ms: int) -> ProbeResult: ...


class HttpChecker(Protocol):
    def check(self, url: str, timeout_ms: int) -> ProbeResult: ...


class NetInfo(Protocol):
    def adapters(self) -> list[Adapter]: ...

    def counters(self) -> dict[str, tuple[int, int]]:
        """Per adapter ``(bytes received, bytes sent)``, cumulative."""
        ...

    def default_gateway(self) -> Gateway | None: ...

    def wifi_signal(self) -> int | None:
        """Signal quality in percent of the connected Wi-Fi adapter, None when there is none."""
        ...


@dataclass
class Probes:
    icmp: IcmpProber
    tcp: TcpProber
    dns: DnsResolver
    http: HttpChecker
    net: NetInfo


def _ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000.0


class SocketTcpProber:
    """TCP connect time. A refused connection still proves the host answered, so it counts as reachable."""

    def connect(self, host: str, port: int, timeout_ms: int) -> ProbeResult:
        start = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=timeout_ms / 1000.0):
                return ProbeResult(True, _ms(start))
        except (ConnectionRefusedError, ConnectionResetError):
            return ProbeResult(True, _ms(start), "refused")
        except TimeoutError:
            return ProbeResult(False, None, "timeout")
        except socket.gaierror:
            return ProbeResult(False, None, "dns")
        except OSError:
            return ProbeResult(False, None, "unreachable")


class SystemDnsResolver:
    """Resolves through the system resolver (what applications use). The answer may come from the OS cache.

    ``getaddrinfo`` cannot be given a timeout: the lookup runs in a daemon thread, and while one is still stuck no
    second one is started (the answer is then a timeout, which is exactly what an unresponsive resolver deserves).
    """

    def __init__(self) -> None:
        self._busy: threading.Thread | None = None

    def resolve(self, name: str, timeout_ms: int) -> ProbeResult:
        if self._busy is not None and self._busy.is_alive():
            return ProbeResult(False, None, "timeout")
        box: list[ProbeResult] = []
        start = time.perf_counter()

        def work() -> None:
            try:
                socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)
                box.append(ProbeResult(True, _ms(start)))
            except OSError:
                box.append(ProbeResult(False, None, "dns"))

        thread = threading.Thread(target=work, name="sardiping-dns", daemon=True)
        self._busy = thread
        thread.start()
        thread.join(timeout_ms / 1000.0)
        return box[0] if box else ProbeResult(False, None, "timeout")


class HttpxChecker:
    """Time to the response headers of one HTTPS request on a fresh connection (TLS certificate verified)."""

    def check(self, url: str, timeout_ms: int) -> ProbeResult:
        timeout = httpx.Timeout(timeout_ms / 1000.0)
        start = time.perf_counter()
        try:
            with (
                httpx.Client(
                    timeout=timeout, verify=True, follow_redirects=False, headers={"User-Agent": USER_AGENT}
                ) as client,
                client.stream("GET", url) as response,
            ):
                ok = 200 <= response.status_code < 300  # a redirect is what a captive portal or a proxy answers
                return ProbeResult(ok, _ms(start) if ok else None, "" if ok else f"http_{response.status_code}")
        except httpx.TimeoutException:
            return ProbeResult(False, None, "timeout")
        except httpx.HTTPError:
            return ProbeResult(False, None, "unreachable")
        except (OSError, ValueError):
            return ProbeResult(False, None, "unreachable")
