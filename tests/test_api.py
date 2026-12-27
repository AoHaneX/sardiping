"""The assistants contract: operations, permissions, what must never be possible, and the ``--api`` relay."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fakes import Rig
from PySide6.QtCore import QCoreApplication

from sardiping import __version__, agent
from sardiping.models.records import Event, Outage
from sardiping.models.settings import Server, Settings
from sardiping.paths import asset
from sardiping.platform.api_channel import ApiServer
from sardiping.services import netvolume
from sardiping.services.actions import ActionRunner
from sardiping.services.api import API_VERSION, SardiPingApi
from sardiping.storage.database import Database

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_OPERATIONS = {
    "app.info", "app.status", "network.status", "network.usage", "network.volume", "latency.stats",
    "outages.history", "speedtest.history", "connection.statistics", "diagnose", "speedtest.run", "download.run",
    "test.result", "test.cancel",
}  # fmt: skip


@pytest.fixture
def api(server, tmp_path):
    settings = Settings()
    settings.speedtest_servers = [Server("local", server.url)]
    settings.speedtest_duration_s = 1
    store = Database(tmp_path / "a.db")
    rig = Rig(settings, store)
    rig.run(20, 200_000, 50_000)
    yield SardiPingApi(rig.engine, ActionRunner(rig.engine, rig.engine.probes, store)), rig
    store.close()


def ask(api, op, **args):
    return api.handle({"api": API_VERSION, "op": op, "args": args})


def wait(api, op_id):
    api.runner.wait(op_id, 15)
    return ask(api, "test.result", operation=op_id)["result"]


def test_the_surface_is_exactly_the_documented_one(api):
    """No operation changes a setting, runs a command, reads a file or touches Windows: adding one must be deliberate."""
    assert set(api[0].operations()) == EXPECTED_OPERATIONS


def test_the_marker_read_by_reefkit_tools_matches_the_application():
    marker = json.loads(asset("agent.json").read_text(encoding="utf-8"))
    assert marker == {"api": API_VERSION, "version": __version__}


def test_wrong_version_unknown_operation_and_bad_arguments(api):
    a, _ = api
    assert a.handle({"api": 99, "op": "app.info"})["error"]["code"] == "incompatible"
    assert ask(a, "nope")["error"]["code"] == "unknown_operation"
    assert a.handle({"api": 1, "op": 3})["error"]["code"] == "invalid_input"
    assert ask(a, "latency.stats", seconds="x")["error"]["code"] == "invalid_input"
    assert ask(a, "outages.history", days=0)["error"]["code"] == "invalid_input"
    assert ask(a, "speedtest.history", kind="rm -rf")["error"]["code"] == "invalid_input"


def test_switching_assistants_off_blocks_everything_but_the_version(api):
    a, rig = api
    rig.settings.assistant_api = False
    assert ask(a, "app.info")["ok"] is True
    for op in sorted(EXPECTED_OPERATIONS - {"app.info"}):
        assert ask(a, op)["error"]["code"] == "disabled", op
    assert a.runner.active() is None


def test_network_status_separates_used_from_measured_and_leaks_no_address(api):
    a, rig = api
    result = ask(a, "network.status")["result"]
    assert result["state"] == "stable" and result["latency"]["method"] == "icmp"
    assert result["used"]["down"]["bytes_per_s"] == pytest.approx(200_000, rel=0.05)
    assert result["used"]["down"]["mbps"] == pytest.approx(1.6, rel=0.05)
    assert result["measured"] == {"down": None, "up": None, "at": None}  # nothing was measured: nothing is invented
    text = json.dumps(result)
    assert "192.168" not in text and "1.1.1.1" not in text  # no local or destination address


def test_the_total_volume_of_any_period_comes_from_windows_and_the_period_is_checked_first(api, monkeypatch):
    a, rig = api
    seen: list[list] = []

    def volumes(ranges):
        seen.append(ranges)
        return [netvolume.Volume(7_000_000_000, 300_000_000)]

    monkeypatch.setattr(netvolume, "volumes", volumes)
    now = rig.engine.clock.wall()
    day = ask(a, "network.volume")["result"]  # nothing asked: the last day
    assert (day["down_bytes"], day["up_bytes"], day["total_bytes"]) == (7_000_000_000, 300_000_000, 7_300_000_000)
    assert day["duration_s"] == 86_400 and day["approximate"] is False and seen[-1] == [(now - 86_400, now)]
    since = ask(a, "network.volume", since=now - 600, until=now - 60)["result"]  # what an assistant noted earlier
    assert (since["since"], since["until"], since["duration_s"], since["approximate"]) == (
        now - 600,
        now - 60,
        540,
        False,
    )
    assert ask(a, "network.volume", seconds=120)["result"]["approximate"] is True  # under five minutes
    assert ask(a, "network.volume", until=now + 5_000)["result"]["until"] == now  # the future is not read
    bad = [
        {"seconds": 10}, {"seconds": 61 * 86_400}, {"since": now - 600, "seconds": 600}, {"since": now - 30},
        {"since": now - 61 * 86_400}, {"since": now, "until": now - 600}, {"until": "x"},
    ]  # fmt: skip
    for args in bad:
        assert ask(a, "network.volume", **args)["error"]["code"] == "invalid_input", args
    assert len(seen) == 4  # a refused period never reaches Windows
    monkeypatch.setattr(netvolume, "volumes", lambda ranges: (_ for _ in ()).throw(netvolume.UsageUnavailable("no")))
    assert ask(a, "network.volume")["error"] == {"code": "unavailable", "message": "no", "data": {}}


def test_the_diagnostic_result_leaks_no_address(api):
    a, _ = api
    op = ask(a, "diagnose")["result"]
    text = json.dumps(wait(a, op["id"]))
    assert "192.168" not in text and "1.1.1.1" not in text


def test_every_read_operation_is_json_serialisable_and_answers_without_internet(api):
    a, rig = api
    rig.network(False)
    rig.run(30)
    for op in ("app.status", "network.status", "network.usage", "network.volume", "latency.stats", "outages.history",
               "speedtest.history", "connection.statistics"):  # fmt: skip
        answer = ask(a, op)
        assert answer["ok"] is True, (op, answer)
        json.dumps(answer)
    assert ask(a, "network.status")["result"]["state"] == "offline"
    assert ask(a, "outages.history")["result"]["count"] >= 1


def test_latency_stats_live_and_from_history(api):
    a, rig = api
    live = ask(a, "latency.stats", seconds=60)["result"]
    assert live["source"] == "live" and live["avg_ms"] == pytest.approx(20.0) and live["loss_pct"] == 0
    rig.run(70)  # minute records are flushed
    assert ask(a, "latency.stats", seconds=86400)["result"]["source"] == "history"


def test_history_and_statistics_read_the_store(api):
    a, rig = api
    now = a.engine.clock.wall()
    a.engine.store.add_outage(Outage(now - 3600, now - 3500, "offline", "test"))
    a.engine.store.add_event(Event(now - 60, "slowdown", "warning", "Ralentissement"))
    out = ask(a, "outages.history", days=1)["result"]
    assert out["count"] == 1 and out["outages"][0]["duration_s"] == 100
    stats = ask(a, "connection.statistics")["result"]
    assert stats["outages"] == 1 and stats["events"] == {"slowdown": 1}


def test_the_outage_totals_cover_the_period_not_just_the_listed_outages(api):
    a, _ = api
    now = a.engine.clock.wall()
    for i in range(60):
        a.engine.store.add_outage(Outage(now - 3600 + i * 50, now - 3600 + i * 50 + 10, "offline", "test"))
    out = ask(a, "outages.history", days=1, limit=50)["result"]
    assert out["count"] == 60 and out["total_s"] == 600 and len(out["outages"]) == 50 and out["truncated"]


def test_a_speed_test_is_an_operation_with_progress_and_a_result(api):
    a, _ = api
    started = ask(a, "speedtest.run", kind="quick")["result"]
    assert started["state"] == "running" and started["poll_with"]["op"] == "test.result"
    done = wait(a, started["id"])
    assert done["state"] == "done" and done["result"]["down_bps"] > 0 and done["poll_with"] is None
    assert ask(a, "speedtest.history")["result"]["results"][0]["id"] == done["result"]["id"]
    assert ask(a, "network.status")["result"]["measured"]["down"]["bytes_per_s"] == pytest.approx(
        done["result"]["down_bps"], rel=1e-3
    )
    assert ask(a, "test.result")["result"]["id"] == started["id"]  # no id: the latest one


def test_assistant_tests_respect_the_permission_and_the_volume_limit(api):
    a, rig = api
    rig.settings.assistant_max_test_mb = 50
    assert ask(a, "download.run", size_mb=51)["error"]["code"] == "budget"
    assert ask(a, "download.run", size_mb=5, url="https://example.org/big.bin")["error"]["code"] == "forbidden"
    assert ask(a, "download.run")["error"]["code"] == "invalid_input"
    rig.settings.assistant_tests = False
    assert ask(a, "speedtest.run")["error"]["code"] == "forbidden"
    assert ask(a, "download.run", size_mb=5)["error"]["code"] == "forbidden"
    assert ask(a, "diagnose")["ok"] is True  # light, reads only: allowed
    assert wait(a, ask(a, "test.result")["result"]["id"])["diagnostic"]["cause"] == "none"


def test_an_assistant_cannot_start_two_tests_nor_cancel_the_users_test(api, server):
    a, _ = api
    server.cfg.delay = 0.6
    users = a.runner.start("down")  # started from the application
    assert ask(a, "speedtest.run")["error"]["code"] == "busy"
    assert ask(a, "test.cancel")["error"]["code"] == "forbidden"
    assert a.runner.cancel(users.id)
    a.runner.wait(users.id, 10)
    mine = ask(a, "speedtest.run", kind="down")["result"]
    assert ask(a, "test.cancel", operation=mine["id"])["result"] == {"cancelled": True}
    assert wait(a, mine["id"])["state"] == "cancelled"


def test_the_status_names_the_server_in_use_the_default_one_when_none_is_configured(api):
    a, rig = api
    assert ask(a, "app.status")["result"]["speedtest_server"] == "local"
    rig.settings.speedtest_servers = []
    assert ask(a, "app.status")["result"]["speedtest_server"] == "Cloudflare"


# --- the channel and the --api relay -----------------------------------------------------------------------------------
def through_the_channel(a, tmp_path, op: str, args: dict | None = None) -> dict:
    """A separate process asks, as ``SardiPing.exe --api`` does, while this thread serves the channel."""
    QCoreApplication.instance() or QCoreApplication([])
    name = "sardiping-test-" + tmp_path.name
    channel = ApiServer(name, a.prepare)
    assert channel.listening
    code = (
        "import json, sys; from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]);"
        "from sardiping.platform.api_channel import call;"
        "print(json.dumps(call(sys.argv[1], {'api': 1, 'op': sys.argv[2], 'args': json.loads(sys.argv[3])}, 20)))"
    )
    env = {
        "PYTHONPATH": str(ROOT / "src"),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PATH": os.environ.get("PATH", ""),
    }
    command = [sys.executable, "-c", code, name, op, json.dumps(args or {})]
    process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, text=True)  # noqa: S603
    deadline = time.monotonic() + 30
    while process.poll() is None and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)
    channel._server.close()
    return json.loads(process.stdout.read())


def test_the_local_channel_round_trip(api, tmp_path):
    answer = through_the_channel(api[0], tmp_path, "network.status")
    assert answer["ok"] is True and answer["result"]["state"] == "stable"


def test_a_slow_reading_is_answered_by_the_channel_without_holding_the_application(api, tmp_path, monkeypatch):
    """The reading takes seconds in real life: it runs on another thread and the Qt thread keeps serving (and painting)."""
    import threading

    a, _ = api
    threads: list[str] = []

    def volumes(ranges):
        threads.append(threading.current_thread().name)
        time.sleep(0.3)
        return [netvolume.Volume(5, 6)]

    monkeypatch.setattr(netvolume, "volumes", volumes)
    answer = through_the_channel(a, tmp_path, "network.volume", {"seconds": 3600})
    assert answer["ok"] is True and (answer["result"]["down_bytes"], answer["result"]["up_bytes"]) == (5, 6)
    assert threads == ["sardiping-api"]  # not the thread that owns the engine
    monkeypatch.setattr(netvolume, "volumes", lambda ranges: (_ for _ in ()).throw(netvolume.UsageUnavailable("no")))
    refused = through_the_channel(a, tmp_path, "network.volume")
    assert refused["error"]["code"] == "unavailable"


def test_the_relay_never_starts_the_application_unless_allowed():
    nobody = lambda name, message, timeout: None  # noqa: E731
    launched: list[int] = []

    def launch() -> int:
        launched.append(1)
        return 4242

    request = {"api": 1, "op": "network.status"}
    assert agent.answer(request, call=nobody, launch=launch, name="x")["error"]["code"] == "not_running"
    status = agent.answer({"api": 1, "op": "app.status"}, call=nobody, launch=launch, name="x")
    assert status["result"] == {"running": False, "version": __version__, "api": 1} and not launched
    stuck = agent.answer({**request, "start_app": True}, call=nobody, launch=launch, name="x", start_timeout_s=0.3)
    assert stuck["error"]["code"] == "app_unavailable" and launched == [1]
    assert agent.answer({"api": 2, "op": "x"})["error"]["code"] == "invalid_input"
    for bad in ("abc", -1, float("nan"), [1]):  # a malformed timeout is an answer, not a silence
        assert (
            agent.answer({**request, "timeout_s": bad}, call=nobody, launch=launch, name="x")["error"]["code"]
            == "invalid_input"
        )
