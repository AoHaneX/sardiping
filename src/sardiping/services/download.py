"""Real download test: pull a known volume from one source, count it, throw it away.

Unlike the speed test (parallel streams on a purpose-built server) this is **one** ordinary HTTPS download, which is
what a user feels when fetching a file. The source is either a speed-test server (``garbage.php`` or Cloudflare's
``__down`` send random data of the requested size) or a URL the user gives. Nothing is written to disk and nothing is kept in memory
beyond one 64 kB chunk. The answer never depends on the content, so no personal data is involved.
"""

from __future__ import annotations

import math
import threading
import time
from urllib.parse import urlsplit

import httpx

from ..i18n import tr
from ..models.records import SpeedResult
from ..models.settings import Server
from .speedtest import CHUNK, USER_AGENT, CloudflareClient, Progress, _rate

MIB = 1 << 20


def download_source(server: Server, url: str, size_bytes: int) -> tuple[str, dict[str, str], str]:
    """``(request url, query parameters, label)``. A user URL wins over the selected server; a refused address: ValueError."""
    if url:
        candidate = Server(urlsplit(url).hostname or "", url)
        if not candidate.valid():
            raise ValueError(tr("Adresse de téléchargement refusée : HTTPS est exigé."))
        return url, {}, candidate.name
    base = server.url if server.url.endswith("/") else server.url + "/"
    if (
        server.provider == "cloudflare"
    ):  # a bigger request is refused by the server: the result then says "smaller file"
        return base + "__down", {"bytes": str(min(size_bytes, CloudflareClient.max_request_bytes))}, server.name
    return base + "garbage.php", {"ckSize": str(max(1, math.ceil(size_bytes / MIB)))}, server.name


def run_download(
    url: str,
    params: dict[str, str],
    label: str,
    size_bytes: int,
    progress: Progress,
    cancel: threading.Event,
    timeout_s: float = 15.0,
    max_s: float | None = None,
) -> SpeedResult:
    """Download up to ``size_bytes`` and report average and peak rate. The result has ``kind='download'``."""
    result = SpeedResult(time.time(), "download", "ok", "http", label, method="http")
    started = time.monotonic()
    received, samples = 0, [(0.0, 0)]
    limit = (
        max_s if max_s is not None else max(60.0, size_bytes / 250_000)
    )  # a line under 2 Mb/s is not worth waiting for
    try:
        with (
            httpx.Client(
                timeout=httpx.Timeout(timeout_s),
                verify=True,
                follow_redirects=False,
                headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
            ) as client,
            client.stream("GET", url, params=params) as response,
        ):
            if 300 <= response.status_code < 400:
                raise _Refused(tr("Le serveur redirige : indiquez l'adresse finale du fichier."))
            if response.status_code != 200:
                raise _Refused(tr("Le serveur a répondu HTTP {code}.").format(code=response.status_code))
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                result.warnings.append(tr("Contenu compressé : le débit mesuré est celui des octets transférés."))
            announced = response.headers.get("content-length")
            if announced and announced.isdigit() and int(announced) < size_bytes:
                result.warnings.append(tr("Le fichier est plus petit que le volume demandé : test limité à sa taille."))
            tick = started
            for chunk in response.iter_raw(CHUNK):
                if cancel.is_set():
                    result.status = "cancelled"
                    break
                received += len(chunk)
                now = time.monotonic()
                if now - started > limit:  # the timeout is per read: a server that drips bytes never trips it
                    raise _Refused(tr("Le serveur est trop lent : test interrompu."))
                if now - tick >= 0.25:
                    tick = now
                    samples.append((now - started, received))
                    recent = [s for s in samples if s[0] >= now - started - 1.0]
                    span = recent[-1][0] - recent[0][0]
                    progress(
                        "download",
                        min(received / size_bytes, 1.0),
                        (recent[-1][1] - recent[0][1]) / span if span else None,
                        received,
                    )
                if received >= size_bytes:
                    break  # the volume asked for, not a byte more
    except _Refused as refusal:
        result.status, result.error = "failed", str(refusal)
    except httpx.TimeoutException:
        result.status, result.error = "failed", tr("Le serveur n'a pas répondu à temps.")
    except httpx.HTTPError as error:
        result.status, result.error = "failed", tr("Serveur injoignable : {detail}").format(detail=type(error).__name__)
    elapsed = time.monotonic() - started
    samples.append((elapsed, received))
    result.duration_s, result.bytes_down = elapsed, received
    if result.status == "ok" and received == 0:
        result.status, result.error = "failed", tr("Aucune donnée reçue.")
    if received:
        result.down_bps = received / elapsed if elapsed > 0 else None
        _, result.peak_bps = _rate(samples, 0.0)
    return result


class _Refused(Exception):
    pass
