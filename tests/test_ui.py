"""The interface: module catalogue, compact window, layout persistence, keyboard, compact <-> full, notifications."""

from __future__ import annotations

import time

import pytest
from fakes import Rig
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton, QWidget

from sardiping.models.modules import DEFAULT_LAYOUT, MODULES, SLOTS, assign, clean_layout, swap
from sardiping.models.records import ConnState, Event, SpeedResult
from sardiping.models.settings import Server, Settings
from sardiping.models.snapshot import Snapshot
from sardiping.platform.autostart import Autostart, MemoryRunKey
from sardiping.services.actions import ActionRunner
from sardiping.storage.database import Database
from sardiping.ui.bridge import Bridge
from sardiping.ui.charts import ChartWidget, nice_ceiling
from sardiping.ui.modules.catalog import ACTIONS, render, state_text
from sardiping.ui.shell import Shell
from sardiping.ui.theme import load_fonts, stylesheet


def wait_for(condition, seconds: float = 3.0) -> bool:
    """Let the event loop run until ``condition()`` holds (an answer that comes from another thread)."""
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        QTest.qWait(10)
    return bool(condition())


def listed(page) -> list:
    """The program names on the Applications page (the total's tiles use the same label, and are left out)."""
    from sardiping.ui.widgets import ElidedLabel

    return [w for w in page.findChildren(ElidedLabel) if w.parent().objectName() != "tile"]


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    load_fonts()
    app.setStyleSheet(stylesheet())
    return app


@pytest.fixture
def env(qapp, tmp_path):
    store = Database(tmp_path / "ui.db")
    rig = Rig(store=store)
    rig.run(30, 500_000, 50_000)
    runner = ActionRunner(rig.engine, rig.engine.probes, store)
    bridge = Bridge(rig.engine, runner, store)
    bridge.poll()
    shell = Shell(bridge, Autostart(MemoryRunKey()), tray=False)
    yield shell, bridge, rig
    shell.compact.quitting = shell.full.quitting = True
    shell.compact.close()
    shell.full.close()
    store.close()


# --- catalogue and layout (no screen needed) ---------------------------------------------------------------------------
def test_every_module_has_a_view_and_the_two_lists_agree():
    snap, settings = Snapshot(), Settings()
    for module in MODULES:
        view = render(module.id, snap, settings)
        assert view.value, module.id
    assert set(ACTIONS) == {m.id for m in MODULES if m.category in ("action", "restart")}
    assert [m.id for m in MODULES if m.category == "restart"] == [
        "act_restart_wired",
        "act_restart_wifi",
        "act_restart_all",
    ]
    with pytest.raises(KeyError):
        render("nope", snap, settings)


def test_an_unknown_value_is_a_dash_never_a_zero():
    empty = Snapshot()  # nothing measured yet
    for module_id in (
        "latency",
        "latency_avg",
        "latency_max",
        "jitter",
        "loss",
        "down_rate",
        "up_rate",
        "wifi",
        "dns",
        "availability",
    ):
        assert render(module_id, empty, Settings()).value == "—", module_id
    assert render("last_down", empty, Settings()).caption == "aucun test mesuré"


def test_used_and_measured_rates_are_labelled_apart():
    snap = Snapshot(rx_bps=1_250_000, last_down_bps=12_500_000, last_test_ts=1.0, ts=100.0)
    assert render("down_rate", snap, Settings()).caption.endswith("utilisé")
    assert render("last_down", snap, Settings()).caption.startswith("mesuré")
    assert render("down_rate", snap, Settings(rate_unit="mo_s")).value == "1,25 Mo/s"


def test_states_have_words_and_a_tone():
    assert {s: state_text(Snapshot(state=s))[1] for s in (ConnState.STABLE, ConnState.OFFLINE, ConnState.DEGRADED)} == {
        ConnState.STABLE: "ok", ConnState.OFFLINE: "bad", ConnState.DEGRADED: "warn",
    }  # fmt: skip
    assert all(state_text(Snapshot(state=s))[0] for s in ConnState)


def test_the_layout_always_has_six_slots_and_never_the_same_module_twice():
    assert (
        SLOTS == 6
        and len(DEFAULT_LAYOUT) == 6
        and DEFAULT_LAYOUT == ["status", "latency", "loss", "outages_today", "act_speedtest", ""]
    )
    assert clean_layout(["latency", "nope", 3]) == ["latency", "", "", "", "", ""]
    assert clean_layout(None) == DEFAULT_LAYOUT
    moved = assign(DEFAULT_LAYOUT, 0, "loss")  # loss was in slot 2: the two slots swap
    assert moved[0] == "loss" and moved[2] == "status" and sorted(moved) == sorted(DEFAULT_LAYOUT)
    assert assign(DEFAULT_LAYOUT, 2, "")[2] == "" and swap(DEFAULT_LAYOUT, 0, 4)[0] == "act_speedtest"
    with pytest.raises(ValueError):
        assign(DEFAULT_LAYOUT, 0, "rm -rf")


def test_the_backdrop_keeps_its_size_when_the_chart_folds_and_only_loses_its_bottom():
    from sardiping.ui.theme import backdrop_rect

    folded = backdrop_rect(380, 390, 1216, 829, fit_height=564)  # the chart is folded: the window is 174 px shorter
    assert folded == backdrop_rect(380, 564, 1216, 829)  # the same picture as with the chart open
    assert folded != backdrop_rect(380, 390, 1216, 829)  # (without it the picture would zoom out)
    assert folded.top() == 0 and folded.height() >= 564  # pinned to the top; the window just shows less of it
    wide = backdrop_rect(1100, 750, 1216, 829)  # the full window: the picture covers it, centred
    assert wide.left() <= 0 and wide.width() >= 1100 and wide.height() >= 750


def test_charts_scale_and_draw_with_gaps_and_nothing(qapp):
    assert nice_ceiling(37, 10) == 50 and nice_ceiling(1, 10) == 10 and nice_ceiling(120, 10) == 200
    chart = ChartWidget()
    chart.resize(400, 140)
    for kind, points in (
        ("latency", [(1.0, 20.0), (2.0, None), (3.0, 30.0)]),
        ("down", [(1.0, 1e6), (2.0, 2e6)]),
        ("loss", []),
        ("outages", []),
    ):
        chart.set_data(kind, points, [(1.0, 2.0)], 10, 3.0)
        assert not chart.grab().isNull()


# --- compact window ----------------------------------------------------------------------------------------------------
def test_the_compact_window_opens_small_with_six_modules_and_a_folded_chart(env):
    shell, bridge, _ = env
    shell.compact.show()
    assert len(shell.compact.grid.cards) == 6 and not shell.compact.chart_box.isVisible()
    assert 360 <= shell.compact.width() <= 420 and shell.compact.height() <= 420
    assert [c.module_id for c in shell.compact.grid.cards] == DEFAULT_LAYOUT
    assert shell.compact.status.text() == "Connexion stable"


def test_unfolding_the_chart_grows_the_window_without_touching_the_services(env):
    shell, bridge, rig = env
    shell.compact.show()
    engine, runner, before = bridge.engine, bridge.runner, shell.compact.height()
    shell.compact._toggle_charts()
    assert (
        shell.compact.chart_box.isVisible() and shell.compact.height() > before and bridge.settings.compact_charts_open
    )
    area = shell.compact.screen().availableGeometry()
    assert shell.compact.frameGeometry().bottom() <= area.bottom() + 1  # never past the screen
    shell.compact._toggle_charts()
    assert not shell.compact.chart_box.isVisible() and shell.compact.height() == before
    assert bridge.engine is engine and bridge.runner is runner  # nothing was recreated


def test_choosing_a_module_replaces_it_and_the_layout_survives_a_restart(env, qapp):
    shell, bridge, rig = env
    shell.compact.grid.choose(1, "dns")
    shell.compact.grid.choose(0, "act_diagnose")
    assert [c.module_id for c in shell.compact.grid.cards][:2] == ["act_diagnose", "dns"]
    shell.compact.grid.choose(4, "")  # an empty slot is allowed
    assert shell.compact.grid.cards[4].property("empty") is True
    reopened = Settings.from_dict(bridge.store.kv_get("settings"))  # what the next start reads
    assert reopened.compact_layout == ["act_diagnose", "dns", "loss", "outages_today", "", ""]
    shell.compact.reset_layout()
    assert (
        bridge.settings.compact_layout == DEFAULT_LAYOUT
        and bridge.store.kv_get("settings")["compact_layout"] == DEFAULT_LAYOUT
    )


def test_modules_can_be_reordered_by_dragging_and_by_keyboard(env, qapp):
    shell, bridge, _ = env
    shell.compact.show()
    grid = shell.compact.grid
    grid.cards[0].moved.emit(0, 3)  # what a drop of slot 0 onto slot 3 emits
    assert bridge.settings.compact_layout[0] == "outages_today" and bridge.settings.compact_layout[3] == "status"
    QTest.keyClick(grid.cards[3], Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier)  # slot 3 -> slot 2
    assert bridge.settings.compact_layout[2] == "status"
    QTest.keyClick(
        grid.cards[2], Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier
    )  # 2 is the left column: right = 3
    assert bridge.settings.compact_layout[3] == "status"
    QTest.keyClick(grid.cards[0], Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier)  # nothing to the left of slot 0
    QTest.keyClick(grid.cards[5], Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)  # nothing below the last row
    assert bridge.settings.compact_layout[3] == "status"


def test_an_empty_slot_opens_the_picker_and_the_picked_module_takes_the_slot(env, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from sardiping.ui.modules import picker as picker_module

    shell, bridge, _ = env
    grid = shell.compact.grid
    grid.choose(3, "")
    seen: list[picker_module.ModulePicker] = []

    def fake_exec(self):  # the picker is modal: this stands for the user clicking the preview of "dns"
        seen.append(self)
        self.cards["dns"].clicked.emit(0)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(picker_module.ModulePicker, "exec", fake_exec)
    grid.cards[3].clicked.emit(3)  # a click on the «+»
    assert seen and bridge.settings.compact_layout[3] == "dns"
    monkeypatch.setattr(picker_module.ModulePicker, "exec", lambda self: QDialog.DialogCode.Rejected)
    grid.cards[3].menu_requested.emit(3)  # the ⋯ button opens the same window; cancelling changes nothing
    assert bridge.settings.compact_layout[3] == "dns"


def test_the_picker_previews_every_module_once_and_marks_the_current_one(env):
    from sardiping.models.modules import MODULES
    from sardiping.ui.modules.picker import ModulePicker

    shell, bridge, _ = env
    picker = ModulePicker(bridge, 0, shell.compact)
    assert list(picker.cards) == [m.id for m in MODULES]  # all of them, in their categories
    assert [i for i, c in picker.cards.items() if c.property("current")] == ["status"]
    assert picker.cards["latency_avg"].value.text() == "20 ms"  # the preview shows today's value
    assert picker.empty.isEnabled()
    picker.cards["jitter"].clicked.emit(0)
    assert picker.chosen == "jitter" and picker.result() == picker.DialogCode.Accepted
    bridge.set_layout(["", *bridge.settings.compact_layout[1:]])
    assert not ModulePicker(bridge, 0, shell.compact).empty.isEnabled()  # nothing to empty


def test_the_state_card_says_one_word_and_no_card_text_is_cut(env):
    from PySide6.QtGui import QFontMetrics

    from sardiping.models.modules import MODULES
    from sardiping.ui.modules.catalog import STATE_SHORT, render

    shell, bridge, _ = env
    shell.compact.grid.choose(0, "status")
    shell.compact.show()
    card = shell.compact.grid.cards[0]
    assert render("status", bridge.snapshot, bridge.settings).value == "Stable"
    assert card.value.text() == "Stable"
    assert set(STATE_SHORT) == set(ConnState)  # a state added later needs its word
    texts = [(card.value, text) for text in STATE_SHORT.values()] + [(card.title, m.title) for m in MODULES]
    for label, text in texts:
        assert QFontMetrics(label.font()).horizontalAdvance(text) <= label.width(), text  # the whole text is visible


def test_hovering_a_module_shows_its_name_and_what_it_means_for_a_non_expert(env):
    from html import escape

    from PySide6.QtCore import QEvent, QPoint
    from PySide6.QtGui import QHelpEvent

    from sardiping.models.modules import MODULES
    from sardiping.ui.modules.card import ABOUT, TITLES

    shell, bridge, _ = env
    shell.compact.show()
    assert all(m.about for m in MODULES)
    for card in shell.compact.grid.cards[:5]:  # the empty slot has its own tooltip
        # the labels let the mouse through, else hovering the title or the value would show only their own text
        assert all(w.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) for w in (card.title, card.value))
        QApplication.sendEvent(card, QHelpEvent(QEvent.Type.ToolTip, QPoint(20, 20), card.mapToGlobal(QPoint(20, 20))))
        assert escape(TITLES[card.module_id]) in card.toolTip() and escape(ABOUT[card.module_id]) in card.toolTip()
    state = shell.compact.grid.cards[0]
    assert state.module_id == "status" and "Connexion stable" in state.toolTip()  # the short word's whole sentence


def test_the_keyboard_reaches_every_card_and_enter_runs_an_action(env, qapp, monkeypatch):
    from sardiping.ui import actions

    shell, bridge, _ = env
    bridge.settings.daily_budget_mb = 0  # the action is refused, so no real test starts...
    monkeypatch.setattr(actions, "show_error", lambda *a, **k: None)  # ...and the refusal dialog would block
    shell.compact.show()
    cards = shell.compact.grid.cards
    assert all(c.focusPolicy() == Qt.FocusPolicy.StrongFocus for c in cards)
    asked: list[str] = []
    shell.compact.grid.action_requested.connect(asked.append)
    QTest.keyClick(cards[4], Qt.Key.Key_Return)  # slot 4 holds the speed test
    assert asked == ["full"]
    assert cards[1].accessibleName().startswith("Latence/Ping : 20 ms")  # a screen reader gets title and value


def test_a_click_on_a_curve_module_opens_the_chart_on_that_curve(env):
    shell, bridge, _ = env
    shell.compact.grid.module_opened.emit("loss")
    assert bridge.settings.compact_charts_open and bridge.settings.chart_kind == "loss"
    shell.compact.show()
    assert shell.compact.chart_box.isVisible() and shell.compact.chart.kind == "loss"


def test_position_and_always_on_top_are_remembered_only_when_asked(env):
    shell, bridge, _ = env
    shell.compact.show()
    shell.compact.move(40, 60)
    shell.compact._store_position()
    assert bridge.settings.window_pos == [shell.compact.x(), shell.compact.y()]
    shell.compact.pin.setChecked(True)
    assert bridge.settings.compact_on_top and Settings.from_dict(bridge.store.kv_get("settings")).compact_on_top
    assert not bridge.settings.full_on_top  # each window has its own pin
    shell.full.pin.setChecked(True)
    assert bridge.settings.full_on_top and Settings.from_dict(bridge.store.kv_get("settings")).full_on_top
    shell.full.pages["settings"].save()  # saving another setting never takes a pin back
    assert bridge.settings.full_on_top and bridge.settings.compact_on_top
    bridge.settings.compact_show_charts = bridge.settings.compact_show_interface = False
    bridge.save_settings(apply=False)
    assert not shell.compact.toggle.isVisible() and not shell.compact.interface.isVisible()


def test_the_full_window_dashboard_follows_the_state_without_leaving_the_page(env):
    shell, bridge, rig = env
    shell.full.show()
    shell.full.goto("dashboard")
    dash = shell.full.pages["dashboard"]
    before = dash.state.text()
    rig.network(False)
    rig.run(120)  # two minutes without a network
    bridge.poll()
    assert dash.state.text() != before
    assert dash.state.text() == shell.full.pill.text()  # the same words as the pill of the title bar


def test_both_windows_are_frameless_with_the_unified_title_bar(env):
    shell, _, _ = env
    for window, expected in (
        (
            shell.compact,
            ["Ouvrir le tableau de bord", "Toujours au premier plan", "Options de la fenêtre", "Réduire", "Fermer"],
        ),
        (shell.full, ["Toujours au premier plan", "Réduire", "Fermer"]),
    ):
        assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
        bar = window.findChild(QWidget, "titlebar")
        assert [b.toolTip() for b in bar.findChildren(QToolButton)] == expected
    shell.compact.show()
    shell.compact.titlebar.double_clicked.emit()  # the title bar's shortcut to the full window
    assert shell.full.isVisible()
    shell.full.hide()
    shell.full.goto("history")
    shell.compact.home.click()  # the anchor: the dashboard of the full window
    assert shell.full.isVisible() and shell.full.current() == "dashboard"


# --- compact <-> full --------------------------------------------------------------------------------------------------
def test_switching_between_the_windows_keeps_the_same_services_running(env, qapp):
    shell, bridge, rig = env
    shell.start(background=False)
    assert shell.compact.isVisible() and not shell.full.isVisible()
    shell.compact.full_requested.emit("history")
    assert shell.full.isVisible() and shell.full.current() == "history"
    shell.full.close()  # closing the full window only hides it
    assert not shell.full.isVisible() and shell.compact.isVisible()
    assert rig.engine.snapshot().state == ConnState.STABLE


def test_closing_the_compact_window_hides_it_with_a_tray_and_quits_without(env):
    shell, bridge, _ = env
    asked: list[bool] = []
    shell.compact.quit_requested.disconnect()
    shell.compact.quit_requested.connect(lambda: asked.append(True))
    shell.compact.show()
    shell.compact.close()  # no notification-area icon to come back from: the window asks to quit instead
    assert asked == [True] and shell.compact.isVisible()
    shell.compact.to_tray = True
    shell.compact.close()
    assert not shell.compact.isVisible() and asked == [True]  # hidden, monitoring goes on


def test_the_full_window_navigates_with_the_keyboard_and_shows_the_same_layout(env, qapp):
    shell, bridge, _ = env
    shell.full.show()
    shell.full.activateWindow()
    assert QTest.qWaitForWindowActive(shell.full)  # a window shortcut only fires in the active window
    QTest.keyClick(shell.full, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    assert shell.full.current() == "modules"
    QTest.keyClick(shell.full, Qt.Key.Key_4, Qt.KeyboardModifier.ControlModifier)
    assert shell.full.current() == "diagnostic"
    shell.full.goto("dashboard")
    assert [c.module_id for c in shell.full.pages["dashboard"].grid.cards] == bridge.settings.compact_layout
    assert shell.full.size().width() == 1100 and shell.full.size().height() == 750
    for key in shell.full.pages:
        shell.full.goto(key)
        assert not shell.full.pages[key].grab().isNull()


def test_the_modules_page_shows_every_module_and_frames_those_of_the_compact_window(env, monkeypatch):
    from sardiping.models.modules import MODULES
    from sardiping.ui.pages import modules

    shell, bridge, _ = env
    started: list[str] = []
    monkeypatch.setattr(modules, "trigger", lambda _bridge, kind, _parent: started.append(kind))
    page = shell.full.pages["modules"]
    assert set(page.cards) == {m.id for m in MODULES}
    assert all(card.value.text() for card in page.cards.values())
    framed = {module_id for module_id, card in page.cards.items() if card.property("current")}
    assert framed == set(bridge.settings.compact_layout) - {""}
    page.cards["act_speedtest"].clicked.emit(0)
    page.cards["latency"].clicked.emit(0)  # a monitoring module only shows
    assert started == ["full"]
    bridge.set_layout(["latency", "loss", "", "", "", ""])
    assert {m for m, card in page.cards.items() if card.property("current")} == {"latency", "loss"}


def test_start_mode_and_background_start(env):
    shell, bridge, _ = env
    bridge.settings.start_mode = "full"
    shell.start(background=False)
    assert shell.full.isVisible() and not shell.compact.isVisible()


# --- business states are not error dialogs ------------------------------------------------------------------------------
def test_an_outage_is_shown_as_a_state_not_as_an_error_dialog(env, monkeypatch):
    shell, bridge, rig = env
    from sardiping.ui import actions, errors

    shown: list[str] = []
    monkeypatch.setattr(errors, "show_error", lambda *a, **k: shown.append("dialog"))
    monkeypatch.setattr(actions, "show_error", lambda *a, **k: shown.append("dialog"))
    shell.compact.grid.choose(0, "latency")
    shell.compact.show()
    rig.network(False)
    rig.run(12)
    bridge.poll()
    assert (
        shell.compact.status.text() == "Internet probablement coupé" and shell.compact.status.property("tone") == "bad"
    )
    assert shell.compact.grid.cards[0].value.text() == "—"  # no answer is not "0 ms"
    assert shown == []


def test_a_refused_action_uses_the_common_error_dialog(env, monkeypatch):
    shell, bridge, _ = env
    from sardiping.ui import actions

    shown: list[tuple] = []
    monkeypatch.setattr(actions, "show_error", lambda parent, message, **kw: shown.append((message, kw["title"])))
    bridge.settings.daily_budget_mb = 0  # nothing left to spend today
    actions.trigger(bridge, "full", shell.compact)
    assert shown and shown[0][1] == "Test impossible" and "budget" in shown[0][0]


def test_the_result_panel_shows_the_measures_a_test_took_and_the_reason_of_a_failure(qapp):
    from sardiping.models.records import SpeedResult
    from sardiping.ui.pages.speed import ResultView

    view = ResultView()
    quick = SpeedResult(
        1.0, "quick", "ok", "Cloudflare", "Cloudflare", down_bps=12_500_000, ping_ms=20.0, jitter_ms=2.0
    )
    view.show_result(quick)
    assert [k for k, tile in view.tiles.items() if not tile.isHidden()] == ["down", "ping", "jitter"]  # no upload asked
    assert view.status.text() == "Terminé" and view.tiles["down"].value.text() == "100 Mb/s"
    view.show_result(SpeedResult(2.0, "full", "failed", "x", "x", error="Le serveur a répondu HTTP 500."))
    assert all(tile.isHidden() for tile in view.tiles.values()) and view.error.text().endswith("HTTP 500.")
    assert view.status.text() == "Échec" and view.error.property("tone") == "bad"


def test_the_applications_page_lists_the_biggest_and_sums_the_rest(env, monkeypatch):
    from PySide6.QtWidgets import QLabel

    from sardiping.services import appusage
    from sardiping.services.appusage import AppUse

    shell, _, _ = env
    page = shell.full.pages["apps"]
    monkeypatch.setattr(appusage, "connections_now", lambda: {"app0.exe": 2})
    page._on_loaded(1440, [AppUse(f"app{i}.exe", "", 1000 - i) for i in range(25)])
    names = [w.text() for w in listed(page)]
    assert names == [f"app{i}.exe" for i in range(20)] + ["5 autres applications"]
    shares = [w.text() for w in page.findChildren(QLabel) if w.text().endswith(" %")]
    assert shares[0] == "4,0 %" and shares[-1] == "20 %"  # app0: 1000 of 24 700 bytes; the five summed apps: 4 890
    page._on_loaded(1440, "Windows n'a pas fourni les données.")  # an error replaces the list, never a made-up one
    assert not listed(page) and page.grid.itemAt(0).widget().text().startswith("Windows")


def test_a_failed_reading_of_windows_is_not_retried_at_every_tick(env, monkeypatch):
    from sardiping.services import appusage

    shell, _, _ = env
    page = shell.full.pages["apps"]
    page.show()
    tries = []

    def failing(minutes):
        tries.append(minutes)
        raise appusage.UsageUnavailable("no PowerShell")

    monkeypatch.setattr(appusage, "usage", failing)
    page._choose(1440)
    assert wait_for(lambda: tries and not page._busy)
    page._tick()
    page._tick()  # five seconds later, twice: no new PowerShell
    QTest.qWait(50)
    assert len(tries) == 1 and "no PowerShell" in page.grid.itemAt(0).widget().text()


def test_the_history_period_starts_at_midnight_for_today_and_exports_what_it_shows(env, monkeypatch, tmp_path):
    import json

    from PySide6.QtWidgets import QFileDialog

    from sardiping.core.clock import local_day_start

    shell, bridge, _ = env
    page = shell.full.pages["history"]
    since, until = page._bounds()
    assert since == local_day_start(until)
    page.period.setCurrentIndex(1)  # 7 days
    since, until = page._bounds()
    assert until - since == 7 * 86400
    bridge.store.add_event(Event(until - 60, "slowdown", "warning", "Ralentissement", "d"))
    for fmt in ("csv", "json"):
        target = tmp_path / f"events.{fmt}"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, _t=target, **k: (str(_t), ""))
        page._export(fmt)
        assert "Ralentissement" in target.read_text(encoding="utf-8")
    assert [e["title"] for e in json.loads((tmp_path / "events.json").read_text(encoding="utf-8"))] == [
        "Ralentissement"
    ]


def test_the_live_view_asks_only_on_the_button_then_shows_rates_in_the_chosen_unit(env, monkeypatch):
    from PySide6.QtWidgets import QLabel

    from sardiping.platform import live_channel

    shell, bridge, _ = env
    asked: list[str] = []
    monkeypatch.setattr(live_channel, "start_elevated", lambda name: asked.append(name) or True)
    bridge.settings.rate_unit = "mo_s"
    bridge.save_settings(apply=False)
    page = shell.full.pages["apps"]
    page._choose(0)
    assert not asked and page.live_state == "off"  # looking at the live view asks nothing: only its button does
    page._start_live()
    assert wait_for(lambda: asked) and asked == [page.live_server.name] and page.live_state == "asking"
    page.live_server.connected.emit()
    for _ in range(3):
        page.live_server.sample.emit(1.0, [("chrome.exe", 2_000_000, 500_000), ("Discord.exe", 10_000, 0)])
    page._render()  # a hidden page does not redraw on each sample
    assert [w.text() for w in listed(page)] == ["chrome.exe", "Discord.exe"]
    texts = [w.text() for w in page.findChildren(QLabel)]
    assert "↓ 2,00 Mo/s   ↑ 500 Ko/s" in texts and page.status.text() == "En direct : ↓ 2,01 Mo/s  ↑ 500 Ko/s au total"
    page._stop_live()
    assert page.live_state == "off" and page.live_server is None


def test_a_refused_consent_prompt_leaves_the_live_view_off_with_a_reason(env, monkeypatch):
    from sardiping.platform import live_channel

    shell, _, _ = env
    monkeypatch.setattr(live_channel, "start_elevated", lambda name: False)  # the user answered "No"
    page = shell.full.pages["apps"]
    page._choose(0)
    page._start_live()
    assert wait_for(lambda: page.live_state == "failed")
    assert page.live_server is None and "refusée" in page.live_error
    assert any(b.text() == "Réessayer" for b in page.findChildren(QPushButton))


def test_a_program_that_appeared_stays_in_the_live_list_down_to_zero(env, monkeypatch):
    from PySide6.QtWidgets import QLabel

    from sardiping.services import appusage

    shell, _, _ = env
    monkeypatch.setattr(appusage, "connections_now", lambda: {})
    page = shell.full.pages["apps"]
    page._choose(0)
    page.live_state = "on"
    page._on_sample(1.0, [("chrome.exe", 2_000_000, 0), ("Discord.exe", 50_000, 0), ("noise.exe", 40, 0)])
    page._render()
    assert [w.text() for w in listed(page)] == ["chrome.exe", "Discord.exe"]  # noise never joins
    for _ in range(3):
        page._on_sample(1.0, [("Discord.exe", 50_000, 0)])  # chrome falls silent: it leaves the 3-second average
    page._render()
    assert [w.text() for w in listed(page)] == ["Discord.exe", "chrome.exe"]
    assert [w.text() for w in page.findChildren(QLabel) if w.text().endswith("%")][-2:] == ["100 %", "0 %"]


def test_the_live_list_keeps_its_scroll_position_while_it_redraws(env, monkeypatch):
    from PySide6.QtWidgets import QScrollArea

    from sardiping.services import appusage

    shell, _, _ = env
    monkeypatch.setattr(appusage, "connections_now", lambda: {})
    shell.full.show()
    shell.full.goto("apps")
    page = shell.full.pages["apps"]
    page._choose(0)
    page.live_state = "on"
    rows = [(f"app{i:02d}.exe", 5000 + i * 100, 0) for i in range(45)]
    page._on_sample(1.0, rows)
    page._render()
    area = shell.full.stack.currentWidget()
    assert isinstance(area, QScrollArea)
    bar = area.verticalScrollBar()
    assert wait_for(lambda: bar.maximum() > 0)
    bar.setValue(bar.maximum())
    kept = bar.value()
    for _ in range(5):
        page._on_sample(1.0, rows)
        QTest.qWait(30)
        assert bar.value() == kept


def test_a_recording_follows_the_consent_runs_for_its_time_and_keeps_its_summary(env, monkeypatch):
    from sardiping.platform import live_channel

    shell, bridge, _ = env
    asked: list[str] = []
    monkeypatch.setattr(live_channel, "start_elevated", lambda name: asked.append(name) or True)
    page = shell.full.pages["apps"]
    page._choose(-1)
    page.record_panel.start_requested.emit(30, "apps")
    assert (
        wait_for(lambda: asked) and page.recording is None and page.pending_minutes == 30
    )  # nothing runs before consent
    page.live_server.connected.emit()
    rec = page.recording
    assert rec is not None and rec.state == "running" and rec.planned_s == 1800 and not page._idle.isActive()
    page.live_server.sample.emit(1.0, [("chrome.exe", 3_000_000, 200_000)])
    assert rec.down == 3_000_000
    rec.started -= 1801  # the time is up
    page._record_tick()
    assert rec.state == "done" and page._idle.isActive()  # the helper may now go, a minute after nobody needs it
    assert bridge.store.kv_get("last_recording")["state"] == "done"
    page._choose(-1)
    assert "Données utilisées : 3,2 Mo" in page.record_panel.summary.text()
    page._reset_recording()
    assert page.recording is None and bridge.store.kv_get("last_recording") is None


def test_a_total_only_recording_needs_no_consent_and_takes_its_total_from_windows(env, monkeypatch):
    from sardiping.platform import live_channel
    from sardiping.services import netvolume
    from sardiping.ui.pages import apps_record

    shell, bridge, _ = env
    asked: list[str] = []
    reads: list[list] = []
    monkeypatch.setattr(live_channel, "start_elevated", lambda name: asked.append(name) or True)
    monkeypatch.setattr(apps_record, "FLUSH_S", 0)  # the real wait for Windows' counter is 75 s

    def volumes(ranges):
        reads.append(list(ranges))
        return [netvolume.Volume(7_000_000_000, 300_000_000) for _ in ranges]

    monkeypatch.setattr(netvolume, "volumes", volumes)
    page = shell.full.pages["apps"]
    page._choose(-1)
    page.record_panel.start_requested.emit(5, "total")
    rec = page.recording
    assert rec is not None and rec.mode == "total" and rec.state == "running"
    assert not asked and page.live_server is None  # no consent, no helper
    assert bridge.store.kv_get("running_recording")["mode"] == "total"  # a closed SardiPing can pick it up again
    rec.started -= 301  # the time is up
    page._record_tick()
    assert wait_for(lambda: rec.state == "done")
    assert (rec.down, rec.up) == (7_000_000_000, 300_000_000) and rec.covered_s == 300
    assert reads[-1] == [(rec.started, rec.ended)]  # the counter was read between its start and its planned end
    assert bridge.store.kv_get("running_recording") is None and bridge.store.kv_get("last_recording")["mode"] == "total"
    page._choose(-1)
    assert "Données utilisées : 7,30 Go" in page.record_panel.summary.text()


def test_a_total_only_recording_goes_on_after_a_restart_and_ends_at_its_planned_time(env, monkeypatch):
    from sardiping.services import netvolume
    from sardiping.ui.pages import apps, apps_record

    _, bridge, _ = env
    monkeypatch.setattr(apps_record, "FLUSH_S", 0)
    monkeypatch.setattr(
        netvolume, "volumes", lambda ranges: [netvolume.Volume(2_000_000_000, 100_000_000)] * len(ranges)
    )
    started = time.time() - 3600  # SardiPing was closed for an hour of a half-hour recording
    bridge.store.kv_set("running_recording", {"planned_s": 1800, "started": started, "mode": "total"})
    page = apps.AppsPage(bridge)
    rec = page.recording
    assert rec is not None and rec.state == "running" and rec.mode == "total"
    assert wait_for(lambda: rec.state == "done", 5)
    assert rec.ended == pytest.approx(started + 1800) and rec.covered_s == pytest.approx(1800)
    assert rec.down == 2_000_000_000 and bridge.store.kv_get("running_recording") is None
    bridge.store.kv_set(
        "running_recording", {"planned_s": 1800, "started": started, "mode": "apps"}
    )  # needs the helper
    assert (
        apps.AppsPage(bridge).recording is not None and apps.AppsPage(bridge).recording.state == "done"
    )  # the old result


def test_the_total_panel_shows_the_three_periods_and_keeps_them_when_windows_does_not_answer(env, monkeypatch):
    from sardiping.services import netvolume

    shell, _, _ = env
    page = shell.full.pages["apps"]
    monkeypatch.setattr(
        netvolume,
        "volumes",
        lambda ranges: [netvolume.Volume(1_000_000_000 * (i + 1), 100_000_000) for i, _ in enumerate(ranges)],
    )
    page._load_totals()
    assert wait_for(lambda: page.tiles[2].value.text() != "—")
    assert [tile.value.text() for tile in page.tiles] == ["1,10 Go", "2,10 Go", "3,10 Go"]
    assert page.tiles[0].caption.text() == "↓ 1,00 Go   ↑ 100,0 Mo"

    def broken(ranges):
        raise netvolume.UsageUnavailable("Windows ne répond pas.")

    monkeypatch.setattr(netvolume, "volumes", broken)
    page._load_totals()
    assert wait_for(lambda: page.totals_status.text() == "Windows ne répond pas.")
    assert page.tiles[0].value.text() == "1,10 Go"  # the last figure stays, with the reason below


def test_the_window_stays_alive_while_windows_asks_for_consent(env, monkeypatch):
    import threading

    from sardiping.platform import live_channel

    shell, _, _ = env
    answer = threading.Event()
    monkeypatch.setattr(live_channel, "start_elevated", lambda name: answer.wait(10))  # the open consent prompt
    page = shell.full.pages["apps"]
    page._choose(0)
    page._start_live()  # returns at once: a call that waited for the answer would whiten the window (not responding)
    assert page.live_state == "asking" and not answer.is_set()
    answer.set()  # the user says yes: only then does the page start waiting for the helper
    assert wait_for(lambda: page.live_server is not None and page.live_server._timeout.isActive())


def test_the_primary_unit_chosen_in_settings_applies_to_every_screen(env):
    from sardiping.core.units import format_rate

    shell, bridge, _ = env
    page = shell.full.pages["settings"]
    combo = page.inputs["rate_unit"]
    combo.setCurrentIndex(combo.findData("mo_s"))
    page.save()
    assert bridge.settings.rate_unit == "mo_s" and format_rate(1_250_000) == "1,25 Mo/s"
    combo = page.inputs["rate_unit"]
    combo.setCurrentIndex(combo.findData("mbps"))
    page.save()
    assert format_rate(1_250_000) == "10,0 Mb/s"


# --- an action card follows a running test ------------------------------------------------------------------------------
def test_the_speed_test_card_shows_progress_and_then_the_last_result(env, server):
    shell, bridge, rig = env
    rig.settings.speedtest_servers = [Server("local", server.url)]
    rig.settings.speedtest_duration_s = 1
    shell.compact.show()
    op = bridge.runner.start("full")
    bridge.poll()
    card = shell.compact.grid.cards[4]
    assert card.value.property("tone") == "warn" and "annuler" in card.caption.text()
    bridge.runner.wait(op.id, 20)
    bridge.poll()
    assert op.state == "done" and card.value.text() == "Lancer" and card.caption.text().startswith("↓")
    assert shell.full.pages["speed"].result.status.text() == "Terminé"


# --- notifications -----------------------------------------------------------------------------------------------------
def test_notifications_follow_the_user_choices(env):
    _, bridge, _ = env
    sent: list[str] = []
    bridge.notify.connect(lambda title, text: sent.append(title))
    outage = Event(1.0, "outage_start", "critical", "Coupure", "détail", {"notify": "outage"})
    bridge._publish(outage)
    bridge.settings.notify_outage = False
    bridge._publish(outage)
    bridge._publish(Event(2.0, "monitor_start", "info", "Démarrage"))  # not a notification kind
    assert sent == ["Coupure"]


def test_settings_page_clamps_what_the_user_types_and_refuses_unsafe_servers(env):
    shell, bridge, rig = env
    page = shell.full.pages["settings"]
    page.inputs["latency_interval_s"].setValue(1.0)
    page.inputs["icmp_targets"].setText("9.9.9.9, bad host!, 1.0.0.1")
    page.server_name.setText("Distant")
    page.server_url.setText("http://speed.example.org/backend/")
    page._add_server()
    assert page.servers == [] and "https" in page.server_message.text()  # plain HTTP to a remote host: refused
    page.server_name.setText("Local")
    page.server_url.setText("https://speed.example.org/backend/")
    page._add_server()
    page.save()
    assert bridge.settings.icmp_targets == ["9.9.9.9", "1.0.0.1"]
    assert [s.name for s in bridge.settings.speedtest_servers] == ["Local"]
    assert bridge.engine.settings is bridge.settings  # the engine reads the very object the page edited
    assert Settings.from_dict(bridge.store.kv_get("settings")).icmp_targets == ["9.9.9.9", "1.0.0.1"]


def test_the_last_result_is_the_same_before_and_after_a_restart(env):
    _shell, bridge, _ = env
    now = time.time()
    bridge.store.add_speed(SpeedResult(now - 600, "full", "ok", "librespeed", "A", 1e7, 1e6))
    bridge.store.add_speed(SpeedResult(now - 60, "quick", "ok", "librespeed", "A", 2e7, 2e6))  # the newer one
    assert Bridge(bridge.engine, bridge.runner, bridge.store).last_results["full"].kind == "quick"


def test_a_chosen_interface_that_is_absent_stays_chosen(env):
    shell, bridge, _ = env
    bridge.settings.interface = "Wi-Fi 2"  # not among the adapters of the rig
    page = shell.full.pages["settings"]
    page.load()
    assert "indisponible" in page.inputs["interface"].currentText()
    page.save()
    assert bridge.settings.interface == "Wi-Fi 2"


def test_a_share_reads_as_a_whole_number_a_decimal_or_less_than_one():
    from sardiping.ui.pages.apps import share_text

    assert [share_text(p, 200) for p in (26, 9.2, 1.2, 0.5)] == ["13 %", "4,6 %", "< 1 %", "< 1 %"]
    assert (
        share_text(0, 200) == "0 %" and share_text(5, 0) == "—"
    )  # a silent program stays at 0 %, nothing used shows a dash


def test_a_click_on_the_mascot_plays_its_escape_and_the_logo_comes_back_as_it_was(env):
    shell, _, _ = env
    full = shell.full
    full.show()
    show, original = full.mascot_show, full.mascot.pixmap().cacheKey()
    QTest.mouseClick(full.mascot, Qt.MouseButton.LeftButton)
    assert show.running
    show.render(1.0)  # the fish is at its first spot, the logo is the empty gauge
    assert show._overlay.isVisible() and show._overlay.pieces
    assert full.mascot.pixmap().cacheKey() != original
    full.resize(full.width() + 40, full.height())  # the places it planned are gone: it stops there and then
    QTest.qWait(30)
    assert not show.running and full.mascot.pixmap().cacheKey() == original and not show._overlay.isVisible()
    QTest.mouseClick(full.mascot, Qt.MouseButton.LeftButton)
    show.render(show._show.duration)
    assert not show.running and full.mascot.pixmap().cacheKey() == original
