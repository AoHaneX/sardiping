"""Speed test over plain HTTP(S), written natively: the LibreSpeed protocol and Cloudflare's public endpoints.

Why not ``librespeed-cli`` / ``speedtest-go``: both are LGPL-3.0, ``librespeed-cli`` sends its result to librespeed.org
unless told otherwise, and shipping a second executable would add weight for what is four HTTP requests. The LibreSpeed
protocol is the one every LibreSpeed server answers: ``empty.php`` (latency and upload sink) and ``garbage.php?ckSize=N``
(N MiB of incompressible data). The default server is Cloudflare's (``__down?bytes=N``, ``__up``): the same three
requests, other paths (``CloudflareClient``). SardiPing never calls ``telemetry.php``, never sends a result anywhere,
verifies TLS; the server sees the IP address of the test, as any server does (docs/mesures-reseau.md).

How the figures are taken
* latency: ``ping_count`` GET ``empty.php`` on one kept-alive connection (the first request, which pays the TCP/TLS
  handshake, is dropped); it is an HTTP round trip, not an ICMP one. Jitter is the usual mean absolute difference.
* download / upload: ``streams`` parallel connections for ``duration_s`` seconds; the rate is the bytes moved after a
  warm-up (TCP slow start) divided by the time after it. Upload counts the bytes handed to the socket, so it can
  overestimate by the size of the OS send buffer (a few hundred kB), which the warm-up absorbs for any real line.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Protocol

import httpx

from .. import __version__
from ..core.latency import LatencyWindow
from ..i18n import tr
from ..models.records import SpeedResult
from ..models.settings import Server

USER_AGENT = f"SardiPing/{__version__} (speed test)"
CHUNK = 65536
TICK_S = 0.2
Progress = Callable[[str, float, float | None, int], None]  # phase, fraction 0..1, bytes/s now, bytes so far


@dataclass
class RunOptions:
    duration_s: float = 10.0
    streams_down: int = 4
    streams_up: int = 3
    max_bytes: int | None = None  # per direction: stop moving data once this many bytes went through (the budget)
    timeout_s: float = 10.0
    ping_count: int = 10


class SpeedProvider(Protocol):
    """A speed-test back end. Add another one by implementing ``run``; the app only calls this."""

    name: str

    def run(
        self, kind: str, server: Server, opts: RunOptions, progress: Progress, cancel: threading.Event
    ) -> SpeedResult: ...


class _Cancelled(Exception):
    pass


class _Failure(Exception):
    pass


class _Counter:
    def __init__(self, limit: int | None) -> None:
        self.total, self.limit, self._lock = 0, limit, threading.Lock()

    def add(self, n: int) -> None:
        with self._lock:
            self.total += n

    @property
    def full(self) -> bool:
        return self.limit is not None and self.total >= self.limit


def _rate(samples: list[tuple[float, int]], grace: float) -> tuple[float | None, float | None]:
    """(average, peak) bytes per second from ``(elapsed, cumulative bytes)`` samples, ignoring the warm-up."""
    kept = [s for s in samples if s[0] >= grace]
    if len(kept) < 2 or kept[-1][0] - kept[0][0] <= 0:
        return None, None
    average = (kept[-1][1] - kept[0][1]) / (kept[-1][0] - kept[0][0])
    peak = average
    for i, (t, b) in enumerate(kept):
        j = next((k for k in range(i + 1, len(kept)) if kept[k][0] - t >= 1.0), None)
        if j is not None:
            peak = max(peak, (kept[j][1] - b) / (kept[j][0] - t))
    return average, peak


def _random_block() -> bytes:
    return os.urandom(1 << 20)  # incompressible, so no link or proxy can shrink what is sent


class LibreSpeedClient:
    name = "LibreSpeed"
    # the three requests of the protocol: (path, query) of the latency probe and of one download, path of the upload sink
    ping_request: tuple[str, dict[str, str | int]] = ("empty.php", {})
    down_request: tuple[str, dict[str, str | int]] = ("garbage.php", {"ckSize": 100})
    up_path = "empty.php"

    def run(
        self, kind: str, server: Server, opts: RunOptions, progress: Progress, cancel: threading.Event
    ) -> SpeedResult:
        result = SpeedResult(time.time(), kind, "ok", self.name, server.name, method="http")
        started = time.monotonic()
        try:
            if not server.valid():
                raise _Failure(tr("Adresse de serveur refusée : HTTPS est exigé."))
            base = server.url if server.url.endswith("/") else server.url + "/"
            with httpx.Client(
                timeout=httpx.Timeout(opts.timeout_s),
                verify=True,
                follow_redirects=False,
                headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
                limits=httpx.Limits(max_connections=max(opts.streams_down, opts.streams_up) + 2),
            ) as client:
                self._ping(client, base, opts, result, progress, cancel)
                if kind in ("quick", "full", "down"):
                    duration = min(opts.duration_s, 4.0) if kind == "quick" else opts.duration_s
                    down = _Counter(opts.max_bytes)
                    result.down_bps, result.peak_bps = self._transfer(
                        "down",
                        opts.streams_down,
                        self._download_worker(client, base),
                        duration,
                        down,
                        progress,
                        cancel,
                        result.warnings,
                    )
                    result.bytes_down = down.total
                    self._need_data(down, result.down_bps)
                if kind in ("full", "up"):
                    up = _Counter(opts.max_bytes)
                    result.up_bps, peak = self._transfer(
                        "up",
                        opts.streams_up,
                        self._upload_worker(client, base),
                        opts.duration_s,
                        up,
                        progress,
                        cancel,
                        result.warnings,
                    )
                    result.bytes_up = up.total
                    result.peak_bps = max(result.peak_bps or 0.0, peak or 0.0) or None
                    self._need_data(up, result.up_bps)
                if opts.max_bytes is not None and max(result.bytes_down, result.bytes_up) >= opts.max_bytes:
                    result.warnings.append(
                        tr("Mesure arrêtée par le budget de volume : le débit peut être sous-estimé.")
                    )
        except _Cancelled:
            result.status = "cancelled"
        except _Failure as error:
            result.status, result.error = "failed", str(error)
        except httpx.TimeoutException:
            result.status, result.error = "failed", tr("Le serveur n'a pas répondu à temps.")
        except httpx.HTTPError as error:
            result.status, result.error = (
                "failed",
                tr("Serveur injoignable : {detail}").format(detail=type(error).__name__),
            )
        result.duration_s = time.monotonic() - started
        return result

    # ------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _need_data(counter: _Counter, rate: float | None) -> None:
        if counter.total == 0 or rate is None:
            raise _Failure(tr("Aucune donnée reçue : le serveur ne suit pas le protocole attendu ou coupe la mesure."))

    def _ping(
        self,
        client: httpx.Client,
        base: str,
        opts: RunOptions,
        result: SpeedResult,
        progress: Progress,
        cancel: threading.Event,
    ) -> None:
        window = LatencyWindow(opts.ping_count)
        started = time.monotonic()
        for i in range(opts.ping_count + 1):
            if cancel.is_set():
                raise _Cancelled
            if (
                time.monotonic() - started > 3 * opts.timeout_s
            ):  # each request has its own timeout; the whole has this one
                raise _Failure(tr("Le serveur répond trop lentement pour mesurer la latence."))
            start = time.perf_counter()
            path, query = self.ping_request
            response = client.get(base + path, params={**query, "r": os.urandom(4).hex()})
            if response.status_code != 200:
                raise _Failure(tr("Le serveur a répondu HTTP {code}.").format(code=response.status_code))
            if i:  # the first request pays the connection set-up
                window.add((time.perf_counter() - start) * 1000.0)
            progress("ping", i / opts.ping_count, None, 0)
        result.ping_ms, result.jitter_ms = window.average(), window.jitter()

    def _download_worker(self, client: httpx.Client, base: str) -> Callable[[threading.Event, _Counter], None]:
        path, query = self.down_request

        def work(stop: threading.Event, counter: _Counter) -> None:
            while not stop.is_set() and not counter.full:
                with client.stream("GET", base + path, params={**query, "r": os.urandom(4).hex()}) as response:
                    if response.status_code != 200:
                        raise _Failure(tr("Le serveur a répondu HTTP {code}.").format(code=response.status_code))
                    for chunk in response.iter_raw(CHUNK):
                        counter.add(len(chunk))
                        if stop.is_set() or counter.full:
                            return

        return work

    def _upload_worker(self, client: httpx.Client, base: str) -> Callable[[threading.Event, _Counter], None]:
        block = _random_block()

        def work(stop: threading.Event, counter: _Counter) -> None:
            def body() -> Iterator[bytes]:
                for _ in range(8):  # 8 MiB per request, then a new one on the same connection
                    for offset in range(0, len(block), CHUNK):
                        if stop.is_set() or counter.full:
                            return
                        counter.add(CHUNK)
                        yield block[offset : offset + CHUNK]

            while not stop.is_set() and not counter.full:
                response = client.post(base + self.up_path, content=body(), params={"r": os.urandom(4).hex()})
                if response.status_code != 200 and not stop.is_set():
                    raise _Failure(tr("Le serveur a répondu HTTP {code}.").format(code=response.status_code))

        return work

    @staticmethod
    def _transfer(
        phase: str,
        streams: int,
        worker: Callable[[threading.Event, _Counter], None],
        duration_s: float,
        counter: _Counter,
        progress: Progress,
        cancel: threading.Event,
        warnings: list[str],
    ) -> tuple[float | None, float | None]:
        stop, errors = threading.Event(), []

        def guarded() -> None:
            try:
                worker(stop, counter)
            except (httpx.HTTPError, _Failure) as error:
                errors.append(error)

        threads = [threading.Thread(target=guarded, name=f"sardiping-{phase}", daemon=True) for _ in range(streams)]
        for thread in threads:
            thread.start()
        samples: list[tuple[float, int]] = [(0.0, 0)]
        start = time.monotonic()
        while True:
            time.sleep(TICK_S)
            elapsed = time.monotonic() - start
            samples.append((elapsed, counter.total))
            recent = [s for s in samples if s[0] >= elapsed - 1.0]
            span = recent[-1][0] - recent[0][0]
            now_bps = (recent[-1][1] - recent[0][1]) / span if span > 0 else None
            progress(phase, min(elapsed / duration_s, 1.0), now_bps, counter.total)
            if cancel.is_set():
                stop.set()
                raise _Cancelled
            if elapsed >= duration_s or counter.full or all(not t.is_alive() for t in threads):
                break
        stop.set()
        for thread in threads:
            thread.join(3.0)
        if errors and counter.total == 0:
            raise errors[0]
        if errors:
            warnings.append(tr("Un transfert a été interrompu par une erreur : le débit peut être sous-estimé."))
        average, peak = _rate(samples, min(1.5, 0.2 * duration_s))
        if average is None and counter.total:  # stopped inside the warm-up (tiny budget): a rough figure, flagged
            warnings.append(tr("Mesure trop courte : le débit est approximatif."))
            average, peak = _rate(samples, 0.0)
        return average, peak


class CloudflareClient(LibreSpeedClient):
    """The default server: Cloudflare's public speed-test endpoints (``__down?bytes=N`` sends N random bytes, ``__up`` takes
    any body), measured exactly like the LibreSpeed ones. SardiPing does not run Cloudflare's script, so no result is sent."""

    name = "Cloudflare"
    max_request_bytes = 99_000_000  # verified 2026-12-26: __down answers 403 from 100 000 000 bytes on
    ping_request = ("__down", {"bytes": 0})
    down_request = ("__down", {"bytes": 50_000_000})
    up_path = "__up"
