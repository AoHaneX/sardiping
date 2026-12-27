"""The machine's total from Windows' counter: summing, searching the networks once, searching again for a new one."""

from __future__ import annotations

import json

from sardiping.services import netvolume
from sardiping.services.netvolume import Volume, sum_ranges


def test_the_rows_are_summed_by_period_and_the_profile_count_row_is_left_out():
    rows = [
        {"profile": "", "i": -1, "down": 46, "up": 0},  # the profile count, not a volume
        {"profile": "Ethernet", "i": 0, "down": 100, "up": 10},
        {"profile": "Wi-Fi", "i": 0, "down": 50, "up": -5},  # a negative never lowers the total
        {"profile": "Ethernet", "i": 1, "down": 1_000, "up": 100},
        {"profile": "Ethernet", "i": 7, "down": 9, "up": 9},  # a period nobody asked for
    ]
    assert sum_ranges(rows, 2) == [Volume(150, 10), Volume(1_000, 100)]
    assert Volume(150, 10).total == 160 and sum_ranges([], 2) == [Volume(), Volume()]


def test_networks_are_searched_once_then_again_only_when_a_network_was_joined(monkeypatch):
    profiles = {"Ethernet": 5_000_000, "Old hotel Wi-Fi": 10}  # bytes over the month
    count, calls = [46], []

    def fake_powershell(script, environment, timeout=90):
        calls.append(environment["SARDIPING_PROFILES"])
        only = json.loads(environment["SARDIPING_PROFILES"] or "null")
        rows = [{"profile": "", "i": -1, "down": count[0], "up": 0}]
        for name, down in profiles.items():
            if only is None or name in only:
                rows += [
                    {"profile": name, "i": i, "down": down, "up": down // 10}
                    for i, _ in enumerate(json.loads(environment["SARDIPING_RANGES"]))
                ]
        return json.dumps(rows)

    monkeypatch.setattr(netvolume, "run_powershell", fake_powershell)
    monkeypatch.setattr(netvolume, "_networks", None)
    assert netvolume.volumes([(0, 10), (0, 20)]) == [Volume(5_000_000, 500_000)] * 2
    assert calls == ["", '["Ethernet"]']  # all the networks once, then only the one that carried data
    netvolume.volumes([(0, 10)])
    assert calls[2:] == ['["Ethernet"]']  # nothing new: one reading
    count[0] = 47  # a network was joined
    netvolume.volumes([(0, 10)])
    assert calls[3:] == ['["Ethernet"]', "", '["Ethernet"]']  # the reading showed it, the search was made again
    assert netvolume.volumes([]) == []
