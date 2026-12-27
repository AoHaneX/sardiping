"""The monitoring engine, driven step by step with a fake clock and fake probes (no thread, no network)."""

from __future__ import annotations

import pytest
from fakes import Rig

from sardiping.models.records import Aggregate, Event, Outage
from sardiping.models.settings import Settings
from sardiping.storage.database import Database

DAY = 86400


@pytest.fixture
def rig() -> Rig:
    r = Rig()
    r.run(15)  # a healthy start: baselines, a first deep check, enough probes
    return r


def test_healthy_connection_is_stable_with_real_measures(rig):
    snap = rig.engine.snapshot()
    assert rig.state == "stable"
    assert snap.latency_ms == 20.0 and snap.loss_pct == 0.0 and snap.method == "icmp"
    assert snap.gateway == "192.168.1.1" and snap.gateway_ok is True and snap.dns_ok is True
    assert snap.interface == "Ethernet" and snap.interface_up is True


def test_used_rate_comes_from_the_counters(rig):
    rig.run(3, rx_per_s=2_000_000, tx_per_s=500_000)
    snap = rig.engine.snapshot()
    assert snap.rx_bps == pytest.approx(2_000_000) and snap.tx_bps == pytest.approx(500_000)


def test_one_lost_probe_does_not_raise_anything(rig):
    rig.icmp.script.append(None)
    rig.run(1)
    rig.run(3)
    assert rig.state == "stable"
    assert "outage_start" not in rig.kinds()


def test_outage_is_detected_confirmed_and_recorded_from_its_first_failed_probe(rig):
    rig.engine.drain_events()
    start = rig.clock.wall()
    rig.network(False)
    rig.run(8)
    assert rig.state == "offline"
    events = rig.engine.drain_events()
    assert [e.kind for e in events] == ["outage_start"]
    assert events[0].data["notify"] == "outage" and events[0].severity == "critical"
    outage = rig.engine._tracker.current
    assert start < outage.start <= start + 2  # dated at the first unanswered probe, not at the confirmation
    assert rig.engine.snapshot().outages_today == 1 and rig.engine.snapshot().last_outage_ongoing


def test_reconnection_closes_the_outage_and_notifies(rig):
    rig.network(False)
    rig.run(8)
    rig.engine.drain_events()
    rig.network(True)
    rig.run(6)
    assert rig.state == "reconnected"
    events = rig.engine.drain_events()
    assert [e.kind for e in events] == ["reconnect"] and events[0].data["notify"] == "reconnect"
    assert rig.engine._tracker.current is None
    rig.run(15)
    assert rig.state == "stable"  # the outage's own failed probes do not read as packet loss afterwards


def test_icmp_blocked_but_internet_working_is_not_an_outage(rig):
    rig.icmp.alive = False  # ping filtered, TCP, DNS and HTTPS fine
    rig.run(12)
    snap = rig.engine.snapshot()
    assert snap.state.value == "stable" and snap.method == "tcp" and snap.icmp_blocked
    assert "outage_start" not in rig.kinds()
    assert any("TCP" in r for r in snap.reasons)  # the interface says it is a TCP measure, not a ping


def test_icmp_comes_back_after_being_blocked(rig):
    rig.icmp.alive = False
    rig.run(12)
    rig.icmp.alive = True
    rig.run(12)
    assert rig.engine.snapshot().method == "icmp" and not rig.engine.snapshot().icmp_blocked


def test_dns_failure_is_distinguished_from_an_outage(rig):
    rig.dns.alive = False
    rig.run(25)
    assert rig.state == "dns_failure"
    assert "outage_start" not in rig.kinds()
    rig.dns.alive = True
    rig.run(25)
    assert rig.state in ("stable", "reconnected")


def test_the_pinged_destination_failing_moves_to_another_one(rig):
    rig.icmp.down_hosts.add("1.1.1.1")
    rig.run(12)
    assert rig.state == "stable"
    assert rig.engine.snapshot().target == "8.8.8.8"


def test_interface_disconnected_is_an_outage_of_its_own_kind(rig):
    rig.net.set_up(False)
    rig.run(8)
    assert rig.state == "interface_down"
    assert rig.engine._tracker.current.kind == "interface_down"
    rig.net.set_up(True)
    rig.run(6)
    assert rig.state in ("reconnected", "stable")


def test_no_adapter_gives_no_rate_and_no_crash(rig):
    rig.net.adapter_list = []
    rig.run(5, rx_per_s=1000)
    snap = rig.engine.snapshot()
    assert snap.rx_bps is None and snap.interface is None and snap.interface_up is False


def test_counter_reset_does_not_create_a_spike(rig):
    rig.run(3, rx_per_s=1_000_000)
    rig.net.rx = 0  # driver reset
    rig.run(1)
    assert rig.engine.snapshot().rx_bps is None
    rig.run(2, rx_per_s=1_000_000)
    assert rig.engine.snapshot().rx_bps == pytest.approx(1_000_000)


def test_interface_change_rebases_the_meter(rig):
    rig.run(2, rx_per_s=1000)
    rig.settings.interface = "Wi-Fi"  # not there: no reading, no rate
    rig.run(2, rx_per_s=1000)
    assert rig.engine.snapshot().rx_bps is None


def test_resume_from_sleep_is_not_an_outage(rig):
    rig.network(False)
    rig.run(8)
    assert rig.state == "offline"
    rig.engine.drain_events()
    rig.clock.suspend(3600)  # the PC slept for an hour with an outage open
    rig.network(True)
    rig.run(2)
    kinds = rig.kinds()
    assert "resume" in kinds and "outage_start" not in kinds
    assert rig.engine._tracker.current is None  # closed (truncated) at the last tick before the sleep
    assert rig.engine.snapshot().outage_seconds_today < 60  # the hour of sleep is not counted


def test_failures_right_after_a_resume_wait_for_the_adapters_to_return(rig):
    rig.engine.notify_resume()
    rig.network(False)
    rig.run(8)
    assert rig.state == "unknown"  # grace period: Wi-Fi is still reconnecting
    rig.run(25)
    assert rig.state == "offline"  # but a real outage is declared once the grace is over


def test_pause_stops_measuring_and_is_not_an_outage(rig):
    rig.network(False)
    rig.run(8)
    rig.engine.pause()
    sent = len(rig.icmp.calls)
    rig.run(10)
    assert rig.state == "paused" and len(rig.icmp.calls) == sent
    assert rig.engine._tracker.current is None
    rig.engine.resume()
    rig.network(True)
    rig.run(3)
    assert rig.state != "paused"


def test_a_test_in_progress_does_not_degrade_the_state(rig):
    rig.engine.set_test_active(True)
    rig.icmp.rtt = 600.0
    rig.run(15)
    assert rig.state == "stable" and rig.engine.snapshot().test_active


def test_high_latency_is_reported(rig):
    rig.icmp.rtt = 400.0
    rig.run(15)
    assert rig.state == "high_latency"
    assert "slowdown" in rig.kinds()


def test_works_without_any_internet_access():
    r = Rig()
    r.network(False)
    r.run(30)
    assert r.state == "offline"  # nothing raised, nothing invented
    assert r.engine.snapshot().latency_avg_ms is None and r.engine.snapshot().latency_ms is None


def test_settings_are_clamped_to_reasonable_values():
    s = Settings.from_dict({"latency_interval_s": 0.001, "deep_interval_s": 0, "fail_streak": 999})
    assert s.latency_interval_s == 1.0 and s.deep_interval_s == 5.0 and s.fail_streak == 20


def test_series_for_the_charts(rig):
    rig.icmp.script.extend([20.0, None, 30.0])
    rig.run(3)
    latency = rig.engine.series("latency", 60)
    assert [v for _, v in latency[-3:]] == [20.0, None, 30.0]  # a lost probe stays a gap, never 0
    assert max(v for _, v in rig.engine.series("loss", 60)) > 0


def test_a_single_reading_without_an_interface_is_not_a_cut(rig):
    rig.net.set_up(False)
    seen = rig.engine._adapters_seq
    for _ in range(60):  # the adapters are read every few seconds, not at every tick
        if rig.engine._adapters_seq != seen:
            break
        rig.run(1)
    else:
        pytest.fail("the adapters were never read")
    rig.net.set_up(True)  # back before the second reading
    rig.run(4)
    assert "interface_down" not in rig.kinds() and rig.state != "interface_down"


def test_availability_counts_the_time_the_interface_was_unplugged(rig):
    rig.run(3600)
    rig.net.set_up(False)
    rig.run(1800)
    assert rig.state == "interface_down"
    assert rig.engine.snapshot().availability_pct == pytest.approx(
        66.7, abs=0.5
    )  # not 50: no counters, still monitored


def test_waking_up_writes_one_resume_event(rig):
    rig.engine.drain_events()
    rig.clock.suspend(600)
    rig.engine.notify_resume()
    rig.run(2)
    assert rig.kinds().count("resume") == 1


def test_old_minutes_are_folded_once_a_day_and_an_open_outage_is_kept(tmp_path):
    store = Database(tmp_path / "h.db")
    rig = Rig(Settings(detail_days=2, history_days=10), store)
    now = rig.clock.wall()
    for i in range(120):  # two hours of minute records, five days old
        store.add_aggregate(Aggregate(now - 5 * DAY + i * 60, 60, 60, 6))
    store.add_event(Event(now - 20 * DAY, "x", "info", "older than the history"))
    store.add_outage(Outage(now - 20 * DAY, None, "offline"))  # old, and still open: it must stay
    rig.engine.tick_housekeeping()
    assert store.aggregates(0, 1e12, "m") == [] and 2 <= len(store.aggregates(0, 1e12, "h")) <= 3
    assert store.events(0) == [] and store.last_outage() is not None
    store.add_aggregate(Aggregate(now - 5 * DAY + 9000, 60, 60, 0))
    rig.engine.tick_housekeeping()  # the same day: nothing runs again
    assert len(store.aggregates(0, 1e12, "m")) == 1
    rig.clock.advance(DAY + 1)
    rig.engine.tick_housekeeping()
    assert store.aggregates(0, 1e12, "m") == []
    store.close()


def test_a_damaged_database_is_announced_in_the_history(tmp_path):
    path = tmp_path / "bad.db"
    path.write_bytes(b"this is not a database" * 200)
    store = Database(path)
    engine = Rig(store=store).engine
    engine.start()
    engine.stop()
    event = next(e for e in store.events(0) if e.kind == "database_recovered")
    assert ".corrupt" in event.detail
    store.close()
