"""Restarting an adapter: what is sent to PowerShell, and the Diagnostic page that drives it."""

from __future__ import annotations

import base64

import pytest
from test_ui import env, qapp, wait_for  # noqa: F401  (fixtures)

from sardiping.services import adapters
from sardiping.ui.pages.diagnostic import DiagnosticPage


def sent_command(monkeypatch, names: list[str], answer: str = "ok") -> tuple[str, str]:
    seen = {}

    def fake(script, environment, timeout=90):
        seen["command"] = base64.b64decode(environment["SARDIPING_ENCODED"]).decode("utf-16-le")
        return answer + "\r\n"

    monkeypatch.setattr(adapters, "run_powershell", fake)
    return adapters.control(names), seen.get("command", "")


CARDS = [
    adapters.NetAdapter("Ethernet", "Up", "802.3", True),
    adapters.NetAdapter("Wi-Fi", "Disabled", "Native 802.11", True),
    adapters.NetAdapter("Connexion réseau Bluetooth", "Disconnected", "BlueTooth", False),
    adapters.NetAdapter("Tailscale", "Up", "Unspecified", False),
]


def test_the_names_are_quoted_so_that_they_cannot_become_a_command(monkeypatch):
    outcome, command = sent_command(monkeypatch, ["Eth'; calc; '\u2019x", "Wi-Fi"])
    assert outcome == "ok"
    assert "@('Eth''; calc; ''\u2019\u2019x','Wi-Fi')" in command  # every quote doubled: still two strings
    assert (
        "Enable-NetAdapter" in command and "Restart-NetAdapter" in command
    )  # a disabled card is turned on, not only restarted


def test_the_answer_is_ok_down_denied_or_failed_and_bad_names_are_refused(monkeypatch):
    for answer, expected in (
        ("ok", "ok"),
        ("down", "down"),
        ("denied", "denied"),
        ("timeout", "timeout"),
        ("", "failed"),
        ("oops", "failed"),
    ):
        assert sent_command(monkeypatch, ["Ethernet"], answer)[0] == expected
    for names in ([], [""], ["a\nb"], ["x" * 300]):
        with pytest.raises(ValueError):
            adapters.control(names)


def test_adapters_are_read_with_their_kind_and_one_alone_is_still_a_list():
    one = adapters.parse_adapters(
        '{"Name":"Ethernet","Status":"Up","PhysicalMediaType":"802.3","HardwareInterface":true}'
    )
    assert one == [adapters.NetAdapter("Ethernet", "Up", "802.3", True)]
    assert adapters.parse_adapters("not json") == []


def test_each_scope_picks_the_real_cards_it_means_even_when_one_is_disabled():
    assert adapters.targets("wired", CARDS) == ["Ethernet"]
    assert adapters.targets("wifi", CARDS) == ["Wi-Fi"]  # disabled: pressing the button turns it on
    assert adapters.targets("all", CARDS) == ["Ethernet", "Wi-Fi"]  # neither Bluetooth nor the tunnel


def test_a_repair_restarts_its_cards_in_one_request_and_says_when_there_is_none(monkeypatch):
    sent = []
    monkeypatch.setattr(adapters, "list_adapters", lambda: CARDS)
    monkeypatch.setattr(adapters, "control", lambda names: sent.append(names) or "ok")
    assert adapters.repair("all") == "ok" and sent == [["Ethernet", "Wi-Fi"]]
    monkeypatch.setattr(adapters, "list_adapters", lambda: [CARDS[3]])
    assert adapters.repair("wired") == "none" and len(sent) == 1  # nothing to restart: no consent prompt either
    with pytest.raises(ValueError):
        adapters.repair("bluetooth")


def test_the_repair_script_waits_for_a_card_to_come_back_up(monkeypatch):
    command = sent_command(monkeypatch, ["Ethernet"])[1]
    assert "Where-Object Status -eq 'Up'" in command and "AddSeconds(30)" in command and "exit 3" in command


def test_the_page_lists_the_adapters_and_restarts_the_chosen_one(env, monkeypatch):  # noqa: F811
    _shell, bridge, _rig = env
    done = []
    monkeypatch.setattr(
        adapters,
        "list_adapters",
        lambda: [adapters.NetAdapter("Ethernet", "Disabled"), adapters.NetAdapter("Wi-Fi", "Up")],
    )
    monkeypatch.setattr(adapters, "control", lambda names: done.append(names) or "ok")
    page = DiagnosticPage(bridge)
    page.show()
    assert wait_for(lambda: page.adapters.count() == 2)
    assert "Désactivé" in page.adapters.itemText(0)
    page.adapters.setCurrentIndex(1)
    page.restart.click()
    assert wait_for(lambda: bool(done))
    assert done == [["Wi-Fi"]]
    assert wait_for(lambda: "redémarré" in page.repair_note.text())
    page.close()


def test_a_restart_module_runs_once_shows_its_progress_and_tells_how_it_ended(env, monkeypatch):  # noqa: F811
    import threading

    from sardiping.ui.actions import trigger
    from sardiping.ui.modules.grid import action_view

    _shell, bridge, _rig = env
    go, calls, said = threading.Event(), [], []
    monkeypatch.setattr(adapters, "repair", lambda scope: calls.append(scope) or go.wait(5) and "ok")
    bridge.notify.connect(lambda title, text: said.append(text))
    assert action_view("restart_wired", bridge, 0.0).caption == "coupe quelques secondes"
    trigger(bridge, "restart_wired")
    trigger(bridge, "restart_wired")  # a second click while it runs does nothing
    assert action_view("restart_wired", bridge, 0.0).value == "En cours"
    assert action_view("restart_wifi", bridge, 0.0).value == "Lancer"  # the other modules are not concerned
    go.set()
    assert wait_for(lambda: bridge.repairs["wired"][0] == "ok")
    assert calls == ["wired"] and said == ["La connexion a été redémarrée."]
    assert action_view("restart_wired", bridge, bridge.repairs["wired"][1]).caption.startswith("fait")
    assert bridge.runner.active() is None  # it is not a speed test


def test_two_repairs_never_run_at_the_same_time(monkeypatch):
    import threading

    inside, release, answers = threading.Event(), threading.Event(), []

    def slow(script, environment, timeout=90):
        inside.set()
        release.wait(5)
        return "ok"

    monkeypatch.setattr(adapters, "run_powershell", slow)
    first = threading.Thread(target=lambda: answers.append(adapters.control(["Ethernet"])))
    first.start()
    assert inside.wait(5)
    assert adapters.control(["Wi-Fi"]) == "busy"  # asked from the other window, while the first waits for Windows
    release.set()
    first.join(5)
    assert answers == ["ok"] and adapters.control(["Wi-Fi"]) == "ok"  # the lock is free again


def test_a_repair_that_breaks_still_ends_its_card_and_can_be_asked_again(env, monkeypatch):  # noqa: F811
    _shell, bridge, _rig = env
    calls = []

    def broken(scope):
        calls.append(scope)
        raise RuntimeError("PowerShell answered nonsense")

    monkeypatch.setattr(adapters, "repair", broken)
    bridge.repair("wired")
    assert wait_for(lambda: bridge.repairs["wired"][0] == "failed")
    bridge.repair("wired")  # not stuck on « En cours »
    assert wait_for(lambda: len(calls) == 2)


def test_the_diagnostic_button_stays_off_while_a_repair_waits_for_windows(env, monkeypatch):  # noqa: F811
    import threading

    _shell, bridge, _rig = env
    release = threading.Event()
    monkeypatch.setattr(adapters, "list_adapters", lambda: [adapters.NetAdapter("Ethernet", "Up")])
    monkeypatch.setattr(adapters, "control", lambda names: release.wait(5) and "ok")
    page = DiagnosticPage(bridge)
    page.show()
    assert wait_for(lambda: page.adapters.count() == 1)
    page.restart.click()
    page.hide()
    page.show()  # showing the page again lists the adapters again
    assert wait_for(lambda: page.adapters.count() == 1)
    assert not page.restart.isEnabled()
    release.set()
    assert wait_for(lambda: page.restart.isEnabled())
    page.close()
