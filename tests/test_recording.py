"""The timed recording: what it sums, what it keeps, what its summary says."""

from __future__ import annotations

from sardiping.core.units import set_rate_unit
from sardiping.services.recording import MODE_APPS, MODE_TOTAL, Recording
from sardiping.ui.pages.recording import summary_lines


def _recording() -> Recording:
    rec = Recording(planned_s=3600, started=1_000.0)
    rec.add(1.0, [("Chrome.exe", 4_000_000, 500_000), ("discord.exe", 20_000, 10_000)])
    rec.add(1.0, [("chrome.exe", 6_000_000, 100_000)])  # the same program under another case is the same program
    rec.add(0.0, [("ignored.exe", 9, 9)])  # a sample that covers no time counts for nothing
    return rec


def test_a_recording_sums_programs_and_remembers_the_peak():
    rec = _recording()
    assert rec.covered_s == 2.0 and rec.down == 10_020_000 and rec.up == 610_000
    assert [(u.name, u.total) for u in rec.uses()] == [("Chrome.exe", 10_600_000), ("discord.exe", 30_000)]
    assert (rec.peak_down, rec.peak_up) == (6_000_000, 510_000)  # the busiest second, in bytes per second
    assert rec.avg_down == 5_010_000
    rec.end("stopped", 2_000.0)
    rec.add(1.0, [("late.exe", 1, 1)])  # nothing is counted once it ended
    assert rec.down == 10_020_000


def test_only_a_finished_recording_comes_back_from_the_database():
    rec = _recording()
    assert Recording.from_dict(rec.to_dict()) is None  # still running: never stored, never restored
    rec.end("done", 4_600.0, {"latency_avg_ms": 23.4, "bogus": 1})
    back = Recording.from_dict(rec.to_dict())
    assert back is not None and back.state == "done" and back.net == {"latency_avg_ms": 23.4}
    assert [(u.name, u.down, u.up) for u in back.uses()] == [
        ("Chrome.exe", 10_000_000, 600_000),
        ("discord.exe", 20_000, 10_000),
    ]
    assert Recording.from_dict(None) is None and Recording.from_dict({"state": "done"}) is None
    assert Recording.from_dict({**rec.to_dict(), "apps": [["x", "many", 1]]}) is None


def test_the_summary_gives_volume_rates_use_of_the_line_and_ping():
    set_rate_unit("mbps")
    rec = _recording()
    rec.end(
        "done", 4_600.0,
        {"latency_avg_ms": 23.4, "latency_max_ms": 120, "loss_pct": 0.2, "availability_pct": 99.9, "outages": 1, "outage_s": 180},
    )  # fmt: skip
    lines = summary_lines(rec, reference_bps=12_525_000)  # a last test of 100,2 Mb/s
    assert lines[0].startswith("Terminé : 2 s enregistrés sur 1 h 00 min prévus")
    assert lines[1] == "Données utilisées : 10,6 Mo (↓ 10,0 Mo · ↑ 610 Ko)."
    assert lines[2] == (
        "Débit moyen : ↓ 40,1 Mb/s · ↑ 2,4 Mb/s ; pic : ↓ 48,0 Mb/s · ↑ 4,1 Mb/s."
        " Le descendant moyen représente 40 % de votre dernier test de débit (100 Mb/s)."
    )
    assert (
        lines[3]
        == "Ping moyen : 23,4 ms (maximum 120 ms) · pertes : 0,20 % · disponibilité : 99,90 % · coupures : 1 (3 min 00 s)."
    )
    rec.net = {}
    assert summary_lines(rec)[3] == "Ping : aucune mesure sur cette période."


def test_a_total_only_recording_takes_its_figures_from_windows_and_is_taken_up_again():
    rec = Recording(planned_s=3600, started=1_000.0, mode=MODE_TOTAL)
    rec.add(1.0, [("chrome.exe", 9, 9)])  # the helper's samples are not its business
    assert (rec.down, rec.up, rec.covered_s) == (0, 0, 0.0)
    assert Recording.from_dict(rec.running_dict(), running=True).mode == MODE_TOTAL  # type: ignore[union-attr]
    assert Recording.from_dict(Recording(60, 1.0).running_dict(), running=True) is None  # programs need the helper
    assert Recording.from_dict({"mode": MODE_TOTAL, "planned_s": "x", "started": 1}, running=True) is None
    rec.volume, rec.covered_s = (5_000_000_000, 400_000_000), 3_600.0
    rec.end("done", 4_600.0)
    back = Recording.from_dict(rec.to_dict())
    assert back is not None and back.mode == MODE_TOTAL and (back.down, back.up) == (5_000_000_000, 400_000_000)
    assert back.avg_down == 5_000_000_000 / 3_600
    assert Recording.from_dict({**rec.to_dict(), "volume": [1]}) is None  # a half-written figure is no figure


def test_the_total_only_summary_has_no_peak_and_says_where_the_total_comes_from():
    set_rate_unit("mbps")
    rec = Recording(
        planned_s=3600, started=1_000.0, mode=MODE_TOTAL, covered_s=3_600.0, volume=(5_000_000_000, 400_000_000)
    )
    rec.end("done", 4_600.0)
    lines = summary_lines(rec)
    assert lines[1] == "Données utilisées : 5,40 Go (↓ 5,00 Go · ↑ 400,0 Mo)."
    assert lines[2] == "Débit moyen : ↓ 11,1 Mb/s · ↑ 889 kb/s." and "pic" not in lines[2]
    assert lines[-1] == "Total lu dans le compteur de Windows, sans le détail par programme."
    rec.volume = None  # Windows did not answer: no invented zero
    lines = summary_lines(rec)
    assert lines[1] == "Données utilisées : Windows n'a pas pu donner le total."
    assert not any(line.startswith("Débit moyen") for line in lines)
    assert Recording(60, 1.0).mode == MODE_APPS
