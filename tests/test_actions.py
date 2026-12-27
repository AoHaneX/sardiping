"""Speed test, real download, diagnostic and their runner, against a local LibreSpeed-like server (no Internet)."""

from __future__ import annotations

import threading
import time

import pytest
from fakes import Rig

from sardiping.models.records import SpeedResult
from sardiping.models.settings import DEFAULT_SERVER, Server, Settings
from sardiping.services.actions import ActionError, ActionRunner
from sardiping.services.diagnostics import run_diagnostic
from sardiping.services.download import CHUNK, download_source, run_download
from sardiping.services.probes import HttpxChecker
from sardiping.services.speedtest import CloudflareClient, LibreSpeedClient, RunOptions, _Counter, _Failure
from sardiping.storage.database import Database

NO_PROGRESS = lambda *a: None  # noqa: E731


def opts(**kw) -> RunOptions:
    base = {"duration_s": 0.8, "streams_down": 2, "streams_up": 2, "timeout_s": 3.0, "ping_count": 6}
    return RunOptions(**{**base, **kw})


def speed(server, kind="full", cancel=None, **kw):
    return LibreSpeedClient().run(
        kind, Server("local", server.url), opts(**kw), NO_PROGRESS, cancel or threading.Event()
    )


# --- speed test ------------------------------------------------------------------------------------------------------
def test_full_speed_test_measures_everything_and_never_calls_telemetry(server):
    result = speed(server)
    assert result.status == "ok", result.error
    assert result.down_bps > 0 and result.up_bps > 0 and result.bytes_down > 0 and result.bytes_up > 0
    assert result.ping_ms is not None and result.jitter_ms is not None and result.method == "http"
    assert result.peak_bps >= min(result.down_bps, result.up_bps)
    assert not any("telemetry" in hit for hit in server.cfg.hits)
    assert len([h for h in server.cfg.hits if "empty.php" in h and "r=" in h]) >= 7  # 6 pings + the dropped first


def test_the_default_server_speaks_cloudflares_endpoints(server):
    result = CloudflareClient().run(
        "full", Server("Cloudflare", server.url, provider="cloudflare"), opts(), NO_PROGRESS, threading.Event()
    )
    assert result.status == "ok", result.error
    assert result.provider == "Cloudflare" and result.down_bps > 0 and result.up_bps > 0 and result.ping_ms is not None
    assert any("__down?bytes=0" in h for h in server.cfg.hits) and any("__up" in h for h in server.cfg.hits)
    assert not any("empty.php" in h or "garbage.php" in h or "telemetry" in h for h in server.cfg.hits)
    # the real download test asks Cloudflare for at most what it answers (a bigger request gets a 403)
    url, params, _ = download_source(DEFAULT_SERVER, "", 500_000_000)
    assert url.endswith("/__down") and params == {"bytes": "99000000"}


def test_the_volume_budget_counts_each_direction_so_a_fast_line_still_gets_an_upload(server):
    result = speed(server, duration_s=20.0, max_bytes=2_000_000)
    assert result.status == "ok" and 2_000_000 <= result.bytes_down < 2_000_000 + 4 * CHUNK
    assert result.bytes_up >= 2_000_000 and result.up_bps and any("budget" in w for w in result.warnings)


def test_download_only_leaves_upload_empty(server):
    result = speed(server, "down")
    assert result.status == "ok" and result.up_bps is None and result.bytes_up == 0


def test_a_dead_server_fails_without_inventing_a_figure():
    result = LibreSpeedClient().run(
        "full", Server("x", "http://127.0.0.1:9/"), opts(timeout_s=1.0), NO_PROGRESS, threading.Event()
    )
    assert result.status == "failed" and result.down_bps is None and result.up_bps is None and result.error


def test_an_http_error_is_reported(server):
    server.cfg.status = 404
    result = speed(server)
    assert result.status == "failed" and "404" in result.error and result.down_bps is None


def test_a_slow_server_times_out(server):
    server.cfg.delay = 1.0
    result = speed(server, timeout_s=0.3)
    assert result.status == "failed" and result.down_bps is None


def test_a_remote_server_without_tls_is_refused():
    result = LibreSpeedClient().run(
        "full", Server("x", "http://speed.example.org/"), opts(), NO_PROGRESS, threading.Event()
    )
    assert result.status == "failed" and "HTTPS" in result.error


def test_cancelling_stops_the_test_quickly(server):
    cancel = threading.Event()
    threading.Timer(0.4, cancel.set).start()
    started = time.monotonic()
    result = speed(server, cancel=cancel, duration_s=30.0)
    assert result.status == "cancelled" and time.monotonic() - started < 3.0


# --- real download test ----------------------------------------------------------------------------------------------
def download(server, size, cancel=None, path="garbage.php", params=None):
    params = {"ckSize": "5"} if params is None else params
    return run_download(server.url + path, params, "local", size, NO_PROGRESS, cancel or threading.Event())


def test_real_download_stops_at_the_requested_volume(server):
    result = download(server, 2_000_000)
    assert result.status == "ok" and result.kind == "download"
    assert 2_000_000 <= result.bytes_down < 2_000_000 + 2 * CHUNK
    assert result.down_bps > 0 and result.peak_bps >= result.down_bps


def test_real_download_warns_when_the_file_is_smaller_than_asked(server):
    result = download(server, 3_000_000, params={"ckSize": "1"})
    assert result.bytes_down == 1 << 20 and result.warnings


@pytest.mark.parametrize("status", [404, 302])
def test_real_download_refuses_bad_answers(server, status):
    server.cfg.status = status
    result = download(server, 1_000_000)
    assert result.status == "failed" and result.bytes_down == 0 and result.error


def test_real_download_can_be_cancelled(server):
    cancel = threading.Event()
    cancel.set()
    result = download(server, 5_000_000, cancel=cancel)
    assert result.status == "cancelled" and result.bytes_down <= CHUNK


# --- runner ----------------------------------------------------------------------------------------------------------
@pytest.fixture
def runner(server, tmp_path):
    settings = Settings()
    settings.speedtest_servers = [Server("local", server.url)]
    settings.speedtest_duration_s = 1
    store = Database(tmp_path / "r.db")
    rig = Rig(settings, store)
    yield ActionRunner(rig.engine, rig.engine.probes, store), rig
    store.close()


def finish(runner, op):
    assert runner.wait(op.id, 15) is op and op.finished.is_set()
    return op


def test_runner_runs_stores_and_remembers_a_speed_test(runner, server):
    run, rig = runner
    op = run.start("quick")
    assert rig.engine.snapshot().test_active  # latency and loss are now read under load
    finish(run, op)
    assert op.state == "done" and op.result.down_bps > 0 and op.fraction == 1.0
    assert not rig.engine.snapshot().test_active
    assert run.store.speeds(0)[0].id == op.result.id
    assert rig.engine.snapshot().last_down_bps == op.result.down_bps
    assert run.get(op.id).to_dict()["result"]["kind"] == "quick"


def test_runner_allows_one_test_at_a_time(runner, server):
    run, _ = runner
    server.cfg.delay = 0.5
    first = run.start("down")
    with pytest.raises(ActionError) as busy:
        run.start("quick")
    assert busy.value.code == "busy"
    assert run.cancel(first.id) and not run.cancel("nope")
    finish(run, first)
    assert first.state == "cancelled"


def test_runner_measures_with_the_default_server_when_none_is_configured(runner):
    run, rig = runner
    rig.settings.speedtest_servers = []
    seen = []

    class Stub:
        name = "Stub"

        def run(self, kind, server, options, progress, cancel):
            seen.append((server, options.max_bytes))
            return SpeedResult(time.time(), kind, "ok", self.name, server.name, down_bps=1.0, up_bps=1.0)

    run._clients["cloudflare"] = Stub()
    op = finish(run, run.start("full"))
    assert op.state == "done" and seen == [(DEFAULT_SERVER, 1_000_000_000)]  # 1 000 Mo per direction by default


def test_runner_enforces_the_per_test_and_daily_budgets(runner, server):
    run, rig = runner
    rig.settings.download_budget_mb, rig.settings.daily_budget_mb = 100, 150
    with pytest.raises(ActionError) as too_big:
        run.start("download", size_mb=101)
    assert too_big.value.code == "budget"
    with pytest.raises(ActionError) as capped:  # an assistant may lower the limit, never raise it
        run.start("download", size_mb=60, max_mb=50)
    assert capped.value.code == "budget"
    from sardiping.models.records import SpeedResult

    run.store.add_speed(SpeedResult(time.time(), "download", "ok", bytes_down=100_000_000))
    with pytest.raises(ActionError) as day:
        run.start("download", size_mb=60)
    assert day.value.code == "budget"
    with pytest.raises(ActionError) as nothing:
        run.start("download", size_mb=0)
    assert nothing.value.code == "invalid"


def test_runner_real_download_through_the_configured_server(runner):
    run, _ = runner
    op = finish(run, run.start("download", size_mb=1))
    assert op.state == "done" and op.result.kind == "download" and op.total_bytes == 1_000_000


def test_runner_reports_a_failed_test_without_crashing(runner, server):
    run, rig = runner
    server.cfg.status = 500
    op = finish(run, run.start("full"))
    assert op.state == "failed" and "500" in op.error
    assert not rig.engine.snapshot().test_active and run.active() is None


# --- diagnostic ------------------------------------------------------------------------------------------------------
def diagnose(rig):
    return run_diagnostic(rig.engine.probes, rig.settings, None, threading.Event())


def test_diagnostic_all_green():
    report = diagnose(Rig())
    assert report.cause == "none" and {c.status for c in report.checks} == {"ok"}
    assert report.adapter == {"name": "Ethernet", "speed_mbps": 1000, "wifi": False}  # no IP address in the report


def test_diagnostic_icmp_filtered_but_internet_fine():
    rig = Rig()
    rig.icmp.alive = False
    report = diagnose(rig)
    assert report.cause == "none" and "TCP" in report.get("internet").detail
    assert report.get("latency").status == "skipped"  # no burst of pings that would only show 100 % loss


def test_diagnostic_probable_causes():
    rig = Rig()
    rig.dns.alive = False
    assert diagnose(rig).cause == "dns"
    rig = Rig()
    rig.http.alive = False
    assert diagnose(rig).cause == "https"
    rig = Rig()
    rig.icmp.rtt = 400.0
    assert diagnose(rig).cause == "degraded"
    rig = Rig()
    rig.network(False)
    rig.icmp.down_hosts = {"192.168.1.1"}
    rig.tcp.down_hosts = {"192.168.1.1"}
    assert diagnose(rig).cause == "local"
    rig = Rig()
    rig.icmp.down_hosts = {"1.1.1.1", "8.8.8.8", "9.9.9.9"}
    rig.tcp.down_hosts = {"1.1.1.1", "8.8.8.8"}
    report = diagnose(rig)
    assert report.cause == "provider" and "probablement" in report.verdict  # never a certainty about the provider
    rig = Rig()
    rig.net.set_up(False)
    rig.network(False)
    assert diagnose(rig).cause == "interface"


def test_diagnostic_can_be_cancelled():
    cancel = threading.Event()
    cancel.set()
    assert run_diagnostic(Rig().engine.probes, Settings(), None, cancel).cause == "cancelled"


def test_a_server_that_is_too_slow_ends_the_real_download_and_the_ping(server):
    params = {"ckSize": "5"}
    result = run_download(
        server.url + "garbage.php", params, "local", 5_000_000, NO_PROGRESS, threading.Event(), max_s=0.0
    )
    assert result.status == "failed" and "trop lent" in result.error
    server.cfg.delay = 0.2  # every answer arrives inside the timeout, but ten of them do not
    result = speed(server, timeout_s=0.3)
    assert result.status == "failed" and "trop lentement" in result.error


def test_an_error_after_some_data_is_a_warning_not_a_silent_success():
    def worker(stop, counter):
        counter.add(1_000_000)
        raise _Failure("the server cut the connection")

    warnings: list[str] = []
    rate, _ = LibreSpeedClient._transfer(
        "down", 1, worker, 0.6, _Counter(None), NO_PROGRESS, threading.Event(), warnings
    )
    assert any("interrompu" in w for w in warnings)


def test_a_redirect_is_not_an_https_success(server):
    server.cfg.status = 302
    answer = HttpxChecker().check(server.url, 2000)
    assert not answer.ok and answer.error == "http_302"
    server.cfg.status = 204
    assert HttpxChecker().check(server.url, 2000).ok
