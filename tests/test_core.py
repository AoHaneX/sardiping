"""Pure calculations: latency, jitter, loss, units, traffic counters, state hysteresis, outages, slowdowns."""

from __future__ import annotations

import pytest

from sardiping.core.latency import LatencyWindow
from sardiping.core.outages import OutageTracker
from sardiping.core.slowdown import TransferWatcher, speed_drop
from sardiping.core.state import ConnectionAnalyzer, Evidence, Thresholds
from sardiping.core.traffic import TrafficMeter
from sardiping.core.units import (
    format_bytes,
    format_rate,
    format_rate_both,
    format_rate_other,
    mbps,
    mo_per_s,
    set_rate_unit,
)
from sardiping.models.records import ConnState


# --- latency, loss, jitter ------------------------------------------------------------------------------------------
def test_latency_statistics():
    w = LatencyWindow()
    for v in (10, 20, 30):
        w.add(v)
    assert (w.last(), w.average(), w.maximum(), w.minimum()) == (30, 20, 30, 10)


def test_a_lost_probe_is_never_a_zero_latency():
    w = LatencyWindow()
    for v in (10, None, 30):
        w.add(v)
    assert w.average() == 20  # the lost probe is not averaged as 0 ms
    assert w.minimum() == 10
    assert w.loss_pct() == pytest.approx(100 / 3)


def test_loss_is_none_without_probes_and_negative_times_are_refused():
    w = LatencyWindow()
    assert w.loss_pct() is None and w.average() is None
    with pytest.raises(ValueError):
        w.add(-1)


def test_jitter_is_unavailable_without_enough_measures():
    w = LatencyWindow()
    for v in (10, 12):
        w.add(v)
    assert w.jitter() is None


def test_jitter_is_the_mean_successive_difference():
    w = LatencyWindow()
    for v in (10, 20, 10, 20, 10):
        w.add(v)
    assert w.jitter() == 10


def test_jitter_skips_pairs_across_a_loss():
    w = LatencyWindow()
    for v in (10, None, 50, 52, 54, 56):  # the 10 -> 50 jump straddles a loss: not a variation
        w.add(v)
    assert w.jitter() == 2


def test_the_window_slides():
    w = LatencyWindow(size=3)
    for v in (None, None, None, 10, 10, 10):
        w.add(v)
    assert w.loss_pct() == 0 and w.count == 3
    assert w.total_sent == 6 and w.total_lost == 3


# --- units ----------------------------------------------------------------------------------------------------------
def test_conversion_between_megabits_and_megabytes():
    assert mbps(12_500_000) == 100.0  # 12.5 MB/s = 100 Mb/s
    assert mo_per_s(12_500_000) == 12.5
    assert format_rate(12_500_000) == "100 Mb/s"
    assert format_rate(1_000_000) == "8,0 Mb/s"
    assert format_rate_both(11_750_000) == "94,0 Mb/s (11,75 Mo/s)"
    assert format_rate(None) == "—"


def test_the_primary_unit_orders_both_rates_and_scales_byte_rates():
    set_rate_unit("mo_s")
    assert format_rate(11_750_000) == "11,75 Mo/s" and format_rate_other(11_750_000) == "94,0 Mb/s"
    assert format_rate_both(11_750_000) == "11,75 Mo/s (94,0 Mb/s)"
    assert format_rate(850_000) == "850 Ko/s" and format_rate(125_000_000) == "125,0 Mo/s"
    assert format_rate(1_000_000, "mbps") == "8,0 Mb/s"  # an explicit unit wins over the preference
    set_rate_unit("nonsense")  # a bad value falls back to megabits
    assert format_rate(1_000_000) == "8,0 Mb/s"


def test_rate_and_size_formatting_scales():
    assert format_rate(50_000) == "400 kb/s"
    assert format_rate(250_000_000) == "2,00 Gb/s"
    assert format_bytes(10_000_000) == "10,0 Mo"
    assert format_bytes(1_500_000_000) == "1,50 Go"


# --- traffic from counters ------------------------------------------------------------------------------------------
def test_rate_uses_the_time_that_really_elapsed():
    m = TrafficMeter()
    assert m.update(0.0, "eth", 0, 0).reason == "baseline"
    sample = m.update(2.0, "eth", 2000, 1000)  # 2 s elapsed, not the nominal 1 s
    assert (sample.rx_bps, sample.tx_bps) == (1000, 500)


def test_counter_reset_rebases_without_a_spike():
    m = TrafficMeter()
    m.update(0.0, "eth", 10_000, 10_000)
    sample = m.update(1.0, "eth", 100, 100)
    assert sample.reason == "counter_reset" and sample.rx_bps is None
    assert m.update(2.0, "eth", 1100, 100).rx_bps == 1000  # and it measures again from the new baseline


def test_interface_change_rebases():
    m = TrafficMeter()
    m.update(0.0, "wifi", 10**9, 10**9)
    assert m.update(1.0, "eth", 5, 5).reason == "baseline"


def test_gap_after_sleep_does_not_produce_a_rate():
    m = TrafficMeter()
    m.update(0.0, "eth", 0, 0)
    sample = m.update(3600.0, "eth", 10**9, 10**9)
    assert sample.reason == "gap" and sample.rx_bps is None


def test_no_adapter_gives_no_rate_and_forgets_the_baseline():
    m = TrafficMeter()
    m.update(0.0, "eth", 0, 0)
    assert m.update(1.0, None).reason == "no_adapter"
    assert m.update(2.0, "eth", 50, 50).reason == "baseline"


# --- state machine --------------------------------------------------------------------------------------------------
def healthy(**kw) -> Evidence:
    base = dict(interface_up=True, gateway_ok=True, external_ok=3, external_total=3, dns_ok=True, deep_seq=1,
                probes_in_window=30, loss_pct=0.0, latency_ms=20.0, jitter_ms=2.0, probe_ok_streak=30)  # fmt: skip
    return Evidence(**(base | kw))


def test_stable_when_everything_answers():
    assert ConnectionAnalyzer().evaluate(0, healthy()).state == ConnState.STABLE


def test_unknown_without_any_measure():
    assert ConnectionAnalyzer().evaluate(0, Evidence()).state == ConnState.UNKNOWN


def test_one_failed_probe_is_not_an_outage():
    a = ConnectionAnalyzer()
    v = a.evaluate(0, healthy(probe_fail_streak=1, probe_ok_streak=0, external_ok=0, deep_seq=2))
    assert v.state == ConnState.STABLE


def test_outage_needs_failed_probes_and_repeated_deep_confirmations():
    a = ConnectionAnalyzer()
    down = dict(probe_fail_streak=3, probe_ok_streak=0, external_ok=0)
    assert a.evaluate(1, healthy(**down, deep_seq=2)).state == ConnState.STABLE  # one confirmation is not enough
    v = a.evaluate(2, healthy(**down, deep_seq=3))
    assert v.state == ConnState.OFFLINE
    assert any("passerelle" in r.lower() for r in v.reasons)  # the reasons name what was observed


def test_failed_probes_with_answering_destinations_are_not_an_outage():
    a = ConnectionAnalyzer()
    for seq in range(2, 8):
        v = a.evaluate(seq, healthy(probe_fail_streak=6, probe_ok_streak=0, external_ok=2, deep_seq=seq))
    assert v.state == ConnState.STABLE  # the pinged destination is down, the Internet is not


def test_reconnection_goes_through_reconnected_then_stable():
    a = ConnectionAnalyzer(Thresholds(reconnected_hold_s=10))
    down = dict(probe_fail_streak=3, probe_ok_streak=0, external_ok=0)
    a.evaluate(1, healthy(**down, deep_seq=2))
    assert a.evaluate(2, healthy(**down, deep_seq=3)).state == ConnState.OFFLINE
    assert (
        a.evaluate(3, healthy(probe_ok_streak=1, deep_seq=3)).state == ConnState.OFFLINE
    )  # hysteresis: one answer is not enough
    assert a.evaluate(4, healthy(probe_ok_streak=2, deep_seq=3)).state == ConnState.RECONNECTED
    assert a.evaluate(20, healthy(deep_seq=3)).state == ConnState.STABLE


def test_dns_failure_needs_confirmation_and_is_not_an_outage():
    a = ConnectionAnalyzer()
    assert a.evaluate(1, healthy(dns_ok=False, deep_seq=2)).state == ConnState.STABLE
    v = a.evaluate(2, healthy(dns_ok=False, deep_seq=3))
    assert v.state == ConnState.DNS_FAILURE
    assert a.evaluate(3, healthy(dns_ok=True, deep_seq=4)).state == ConnState.STABLE


def test_interface_down_is_confirmed_then_cleared():
    a = ConnectionAnalyzer()
    assert a.evaluate(1, healthy(interface_up=False, iface_seq=1)).state == ConnState.STABLE
    assert a.evaluate(2, healthy(interface_up=False, iface_seq=1)).state == ConnState.STABLE  # the same reading again
    assert a.evaluate(3, healthy(interface_up=False, iface_seq=2)).state == ConnState.INTERFACE_DOWN
    assert a.evaluate(4, healthy(interface_up=True, iface_seq=3)).state in (ConnState.RECONNECTED, ConnState.STABLE)


def test_latency_flag_has_hysteresis():
    a = ConnectionAnalyzer(Thresholds(latency_warn_ms=100))
    assert a.evaluate(0, healthy(latency_ms=120)).state == ConnState.HIGH_LATENCY
    assert a.evaluate(1, healthy(latency_ms=90)).state == ConnState.HIGH_LATENCY  # between 80 and 100: still raised
    assert a.evaluate(2, healthy(latency_ms=70)).state == ConnState.STABLE


def test_loss_and_latency_together_are_degraded():
    a = ConnectionAnalyzer(Thresholds(latency_warn_ms=100, loss_warn_pct=5))
    assert a.evaluate(0, healthy(loss_pct=10)).state == ConnState.PACKET_LOSS
    assert a.evaluate(1, healthy(loss_pct=10, latency_ms=200)).state == ConnState.DEGRADED


def test_loss_is_ignored_with_too_few_probes():
    assert ConnectionAnalyzer().evaluate(0, healthy(loss_pct=50, probes_in_window=4)).state == ConnState.STABLE


def test_a_test_in_progress_freezes_the_degradation_flags():
    a = ConnectionAnalyzer(Thresholds(latency_warn_ms=100))
    assert a.evaluate(0, healthy(latency_ms=400, loaded=True)).state == ConnState.STABLE  # bufferbloat under a test


def test_grace_after_resume_hides_outage_candidates():
    a = ConnectionAnalyzer()
    down = dict(probe_fail_streak=5, probe_ok_streak=0, external_ok=0, grace=True)
    a.evaluate(1, healthy(**down, deep_seq=2))
    assert a.evaluate(2, healthy(**down, deep_seq=3)).state == ConnState.UNKNOWN


def test_paused_state():
    assert ConnectionAnalyzer().evaluate(0, Evidence(paused=True)).state == ConnState.PAUSED


# --- outages --------------------------------------------------------------------------------------------------------
def test_outage_starts_at_the_first_failed_probe_and_closes_on_recovery():
    t = OutageTracker()
    action, outage = t.update(ConnState.OFFLINE, now=100.0, onset=95.0, reason="x")
    assert action == "opened" and outage.start == 95.0
    assert t.update(ConnState.OFFLINE, 101.0, None, "x")[0] == ""
    action, closed = t.update(ConnState.RECONNECTED, 130.0, None, "")
    assert action == "closed" and closed.duration(130.0) == 35.0 and not closed.truncated


def test_truncation_at_a_suspension_is_flagged():
    t = OutageTracker()
    t.update(ConnState.OFFLINE, 100.0, 100.0, "x")
    closed = t.truncate(160.0)
    assert closed.end == 160.0 and closed.truncated
    assert t.truncate(200.0) is None


# --- slowdowns ------------------------------------------------------------------------------------------------------
def test_a_drop_of_used_rate_alone_is_not_a_slowdown():
    w = TransferWatcher()
    for i in range(5):
        w.update(i, 5_000_000, probes_failing=False)
    assert not any(w.update(5 + i, 0.0, probes_failing=False) for i in range(5))


def test_interrupted_transfer_needs_failing_probes():
    w = TransferWatcher()
    for i in range(5):
        w.update(i, 5_000_000, probes_failing=False)
    assert [w.update(5 + i, 0.0, probes_failing=True) for i in range(3)] == [False, True, False]


def test_speed_drop_is_confirmed_against_comparable_tests_only():
    assert speed_drop(30, [100, 95, 105]) == pytest.approx(0.3)
    assert speed_drop(90, [100, 95, 105]) is None
    assert speed_drop(10, [100, 95]) is None  # too few earlier tests to call it a drop
