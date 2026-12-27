"""Network use per application: how Windows' counters are read, labelled and summed (no PowerShell in tests)."""

from __future__ import annotations

import json

import pytest

from sardiping.services import appusage
from sardiping.services.appusage import UsageUnavailable, _rows, label_for, merge, sum_usage
from sardiping.services.appusage import usage as real_usage  # bound before the tests' guard replaces it

CHROME = r"\device\harddiskvolume3\program files\google\chrome\application\chrome.exe"


def test_usage_is_summed_by_program_whatever_its_path_or_network():
    rows = [
        {"profile": "Ethernet", "id": CHROME, "down": 100, "up": 10},
        {"profile": "Wi-Fi", "id": r"\device\harddiskvolume3\users\a\chrome.exe", "down": 50, "up": 5},
        {"profile": "Ethernet", "id": "OpenAI.Codex_2p2nqsd0c76g0", "down": 1, "up": 1},
        {"profile": "Ethernet", "id": "", "down": 7, "up": 0},
    ]
    uses = sum_usage(rows)
    assert [(u.name, u.down, u.up) for u in uses] == [
        ("chrome.exe", 150, 15),
        ("Système et autres", 7, 0),
        ("OpenAI.Codex", 1, 1),
    ]
    assert label_for(CHROME) == ("chrome.exe", CHROME)


def test_an_application_connected_now_is_listed_even_without_usage():
    uses = merge(sum_usage([{"id": CHROME, "down": 5, "up": 5}]), {"chrome.exe": 3, "steam.exe": 2})
    assert [(u.name, u.total, u.connections) for u in uses] == [("chrome.exe", 10, 3), ("steam.exe", 0, 2)]


def test_an_unreadable_answer_is_an_error_not_an_empty_list():
    assert _rows("") == [] and _rows("[]") == []
    with pytest.raises(UsageUnavailable):
        _rows("not json")


def test_a_network_joined_since_the_last_search_makes_the_next_reading_search_again(monkeypatch):
    calls, networks = [], {"count": 2}

    def read(minutes, profiles):
        calls.append((minutes, profiles))
        count = {"profile": "", "id": "#count", "down": networks["count"], "up": 0}
        return json.dumps([count, {"profile": "Ethernet", "id": CHROME, "down": 5_000_000, "up": 0}])

    monkeypatch.setattr(appusage, "_known", None)
    monkeypatch.setattr(appusage, "_powershell", read)
    assert real_usage(60)[0].name == "chrome.exe"  # a search over a month, then the reading itself
    networks["count"] = 3  # a hotspot was joined
    real_usage(60)
    assert calls[2:] == [(60, ["Ethernet"]), (appusage._MONTH, None), (60, ["Ethernet"])]
