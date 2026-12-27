"""Test isolation: Qt offscreen, a throw-away profile, never the real registry, tray or network."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))  # tests import their fakes as ``fakes``


@pytest.fixture(autouse=True)
def isolated_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("SARDIPING_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    yield


@pytest.fixture(autouse=True)
def no_internet_speed_test(monkeypatch):
    """The default server is Cloudflare's: a test that forgets to configure a local one must fail, not go online."""
    import httpx

    from sardiping.services.speedtest import CloudflareClient

    real, real_send, online = CloudflareClient.run, httpx.HTTPTransport.handle_request, []

    def guarded(self, kind, server, *args, **kwargs):
        if "cloudflare.com" in server.url:
            online.append(server.url)
            raise AssertionError("a test reached the real speed-test server")
        return real(self, kind, server, *args, **kwargs)

    def local_only(self, request):  # every other way out (real download, HTTPS probe, a new client): the same rule
        if request.url.host not in ("127.0.0.1", "localhost", "::1"):
            online.append(str(request.url))
            raise AssertionError(f"a test reached the Internet: {request.url.host}")
        return real_send(self, request)

    monkeypatch.setattr(CloudflareClient, "run", guarded)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", local_only)
    yield
    assert not online


@pytest.fixture(autouse=True)
def no_powershell_reading(monkeypatch):
    """The Applications page reads Windows' counters through PowerShell (30 s the first time): never in a test."""
    from sardiping.services import appusage, netvolume

    monkeypatch.setattr(appusage, "usage", lambda minutes: [])
    monkeypatch.setattr(
        netvolume, "run_powershell", lambda *args, **kwargs: "[]"
    )  # the total too: no network, zero bytes
    monkeypatch.setattr(netvolume, "_networks", None)


@pytest.fixture(autouse=True)
def no_adapter_change(monkeypatch):
    """The Diagnostic page lists the adapters when it opens (nothing real here) and a test never restarts one: that would
    be a real consent prompt and a real outage."""
    from sardiping.services import adapters, appusage

    reached = []  # also checked at the end: a thread that swallowed the error must not hide the attempt

    def fake(script, environment, timeout=90):
        if "RunAs" in script:
            reached.append(script[:40])
            raise AssertionError("a test changed a network adapter")
        return "[]"

    for module in (adapters, appusage):  # each module holds its own reference to the function
        monkeypatch.setattr(module, "run_powershell", fake)
    yield
    assert not reached


@pytest.fixture(autouse=True)
def no_consent_prompt_and_default_unit(monkeypatch):
    """A test never asks Windows for administrator rights (a real prompt on the user's screen), and the display unit
    (one process-wide preference) goes back to its default after each test."""
    from sardiping.core import units
    from sardiping.platform import live_channel

    asked = []

    def refused(name):
        asked.append(name)
        raise AssertionError("a test asked Windows for elevation")

    monkeypatch.setattr(live_channel, "start_elevated", refused)
    yield
    units.set_rate_unit("mbps")
    assert not asked


@pytest.fixture
def server():
    """A LibreSpeed-like server on loopback; ``server.cfg`` scripts its behaviour, ``server.url`` is its base URL."""
    from fakeserver import start_server

    httpd = start_server()
    yield httpd
    httpd.shutdown()
    httpd.server_close()
