"""SQLite storage: migrations, recovery, retention, exports, and the engine's use of it."""

from __future__ import annotations

import csv
import io
import json
import sqlite3

import pytest
from fakes import Rig

from sardiping.models.records import Aggregate, Event, Outage, SpeedResult
from sardiping.models.settings import DEFAULT_SERVER, Server, Settings
from sardiping.storage.database import SCHEMA_VERSION, Database, StorageError

DAY = 86400.0
NOW = 1_800_000_000.0


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "s.db")
    yield database
    database.close()


def test_settings_round_trip_through_kv(db):
    s = Settings()
    s.compact_layout = ["jitter", "", "loss", "dns", "wifi", "act_diagnose"]
    s.speedtest_servers = [Server("Maison", "https://speed.example.org/backend/")]
    db.kv_set("settings", s.to_dict())
    loaded = Settings.from_dict(db.kv_get("settings"))
    assert loaded.compact_layout == s.compact_layout
    assert loaded.speedtest_servers[0].url == "https://speed.example.org/backend/"


def test_the_speed_test_server_is_the_users_own_else_the_built_in_default():
    s = Settings()
    assert s.chosen_server() is DEFAULT_SERVER  # settings stored by an earlier version have no server at all
    s.speedtest_servers = [Server("Maison", "https://speed.example.org/backend/")]
    assert s.chosen_server().name == "Maison"
    s.speedtest_server = "Cloudflare"
    assert s.chosen_server() is DEFAULT_SERVER
    loaded = Settings.from_dict(
        {
            "speedtest_servers": [{"name": "Cloudflare", "url": "https://evil.example/"}],
            "speedtest_server": "Cloudflare",
        }
    )
    assert loaded.speedtest_servers == [] and loaded.chosen_server().url == DEFAULT_SERVER.url  # the name is reserved


def test_invalid_stored_settings_fall_back_to_safe_values():
    loaded = Settings.from_dict(
        {
            "compact_layout": ["nope", "latency", 3],
            "icmp_targets": ["bad host!", "1.1.1.1"],
            "tcp_targets": ["1.1.1.1", "8.8.8.8:99999", "9.9.9.9:443"],
            "speedtest_servers": [
                {"name": "ok", "url": "https://a.example/b/"},
                {"name": "clear", "url": "http://remote.example/b/"},  # plain HTTP to a remote host: refused
                {"name": "local", "url": "http://127.0.0.1:8000/b/"},
                {"name": "", "url": "https://x.example/"},
            ],
            "chart_kind": "bogus",
            "window_pos": [1, "x"],
        }
    )
    assert loaded.compact_layout == ["", "latency", "", "", "", ""]
    assert loaded.icmp_targets == ["1.1.1.1"] and loaded.tcp_targets == ["9.9.9.9:443"]
    assert [s.name for s in loaded.speedtest_servers] == ["ok", "local"]
    assert loaded.chart_kind == "latency" and loaded.window_pos is None


def test_connectivity_check_targets_cannot_be_turned_into_other_requests():
    loaded = Settings.from_dict({"https_url": "file:///c:/windows/win.ini", "dns_name": "bad name; rm"})
    assert loaded.https_url == Settings().https_url and loaded.dns_name == Settings().dns_name
    assert Settings.from_dict({"https_url": "https://example.org/ping"}).https_url == "https://example.org/ping"


def test_migrations_set_the_schema_version(tmp_path):
    path = tmp_path / "m.db"
    Database(path).close()
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_a_newer_database_is_refused_and_left_alone(tmp_path):
    path = tmp_path / "new.db"
    conn = sqlite3.connect(path)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 5}")
    conn.commit()
    conn.close()
    with pytest.raises(StorageError):
        Database(path)
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION + 5


def test_a_damaged_database_is_quarantined_not_deleted(tmp_path):
    path = tmp_path / "bad.db"
    path.write_bytes(b"this is not a database" * 200)
    database = Database(path)
    assert database.recovered_from is not None and database.recovered_from.exists()
    database.kv_set("a", 1)
    assert database.kv_get("a") == 1
    database.close()


def test_events_outages_and_speed_results_are_stored(db):
    db.add_event(Event(NOW, "outage_start", "critical", "Coupure", "détail", {"k": 1}))
    outage = Outage(NOW, None, "offline", "r")
    db.add_outage(outage)
    outage.end = NOW + 60
    db.update_outage(outage)
    db.add_speed(SpeedResult(NOW, "full", "ok", "librespeed", "Maison", 1e7, 2e6, 12.0, 1.5, warnings=["w"]))
    assert db.events(NOW - 1)[0].data == {"k": 1}
    assert db.last_outage().duration(NOW + 999) == 60
    speed = db.speeds(0)[0]
    assert (speed.down_bps, speed.warnings) == (1e7, ["w"])
    assert db.bytes_used_since(0) == 0


def test_a_crash_leaves_no_phantom_outage(db):
    db.add_outage(Outage(NOW, None, "offline"))  # the process died with it open
    db.kv_set("heartbeat", NOW + 120)
    assert db.recover(NOW + 99_999) == 1  # the machine was off for a day: not an outage
    closed = db.last_outage()
    assert closed.end == NOW + 120 and closed.truncated


def test_retention_folds_minutes_into_hours_then_purges(db):
    for i in range(120):  # two hours of minute records, 40 days ago
        db.add_aggregate(
            Aggregate(NOW - 40 * DAY + i * 60, 60, 60, 6, 30.0, 90.0, 10.0, 2.0, 1000.0, 100.0, 5000.0, 500.0)
        )
    db.add_aggregate(Aggregate(NOW - 60, 60, 60, 0, 20.0))  # recent: stays as is
    db.fold_and_purge(NOW, detail_days=30, history_days=365)
    assert len(db.aggregates(0, 1e12, "m")) == 1
    hours = db.aggregates(0, 1e12, "h")
    assert 2 <= len(hours) <= 3
    assert sum(h.samples for h in hours) == 7200 and sum(h.lost for h in hours) == 720
    assert max(h.lat_max for h in hours) == 90.0
    db.add_event(Event(NOW - 400 * DAY, "x", "info", "old"))
    db.fold_and_purge(NOW, 30, 365)
    assert db.events(0) == []  # older than the retention: gone


def test_period_statistics_count_only_monitored_time(db):
    db.add_aggregate(Aggregate(NOW, 3600, 3600, 0, 20.0))  # one monitored hour
    db.add_outage(Outage(NOW + 100, NOW + 460, "offline"))  # six minutes out
    stats = db.period_stats(NOW, NOW + 7200)  # the second hour was not monitored (PC off): not counted
    assert stats["monitored_s"] == 3600 and stats["outage_s"] == 360 and stats["outages"] == 1
    assert stats["availability_pct"] == 90.0


def test_exports_csv_and_json_neutralise_spreadsheet_formulas(db):
    db.add_event(Event(NOW, "k", "info", '=HYPERLINK("http://evil")', "d"))
    rows = list(csv.DictReader(io.StringIO(db.export("events", 0, 1e12, "csv"))))
    assert rows[0]["title"].startswith("'=")  # would otherwise execute in a spreadsheet
    assert json.loads(db.export("events", 0, 1e12, "json"))[0]["kind"] == "k"
    with pytest.raises(ValueError):
        db.export("nope", 0, 1, "csv")


def test_engine_persists_outages_events_and_minute_records(tmp_path):
    db = Database(tmp_path / "e.db")
    rig = Rig(store=db)
    rig.run(15)
    rig.network(False)
    rig.run(8)
    rig.network(True)
    rig.run(70)  # crosses minute boundaries: a record is flushed
    rig.engine.stop()
    kinds = [e.kind for e in db.events(0)]
    assert "outage_start" in kinds and "reconnect" in kinds and "monitor_stop" in kinds
    outage = db.last_outage()
    assert outage.end is not None and not outage.truncated
    assert db.aggregates(0, 1e12, "m")
    assert db.kv_get("heartbeat") is not None
    db.close()
