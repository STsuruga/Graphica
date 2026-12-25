"""AI 連携のうち Graphica の側: 受け口、許可、見た目の変更と取り消し、環境設定。"""
import base64
import json
import subprocess
import sys
import tempfile
import time

import pandas as pd
import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from graphica.ai import link_file, tools
from graphica.ai.look_settings import DATASET_FIELDS, GRAPH_FIELDS
from graphica.core.axis_settings import AXIS_SETTING_DEFAULTS, axis_setting
from graphica.core.dataset import Dataset
from graphica.gui import app_settings
from graphica.gui.ai_link import server as server_module
from graphica.gui.dialogs import AiPermissionDialog, PreferencesDialog
from graphica.gui.main_app_window import MainAppWindow


@pytest.fixture(autouse=True)
def available(monkeypatch):
    """保留中も、隠してあるだけの機能が壊れていないことを確かめ続ける。"""
    monkeypatch.setattr("graphica.gui.ai_link.AVAILABLE", True)


@pytest.fixture
def window(monkeypatch):
    settings = app_settings.open_settings()
    app_settings.HAS_SHOWN_WELCOME.write(settings, True)
    window = MainAppWindow()
    df = pd.DataFrame({"時間": [0.0, 1.0, 2.0], "強度": [3.0, 9.0, 6.0], "メモ": ["a", "b", "c"]})
    window.tab_widget.currentWidget().add_dataset(Dataset("系列A", df, "時間", "強度"))
    yield window
    window.ai_link.stop()


@pytest.fixture
def tab(window):
    return window.tab_widget.currentWidget()


def run(window, tool, **arguments):
    """依頼して、すぐ返った返事。利用者の返事を待っているときは空のリスト。"""
    answers = []
    window.ai_link.run(tool, arguments, "test-client", lambda answer: answers.append(answer) or True)
    return answers


def ok(window, tool, **arguments):
    (answer,) = run(window, tool, **arguments)
    assert "error" not in answer, answer
    return answer["result"]


def refused(window, tool, **arguments):
    (answer,) = run(window, tool, **arguments)
    return answer["error"]


def change(window, tab, graph=None, dataset=None):
    arguments = {"tab_id": tab.document_id}
    if graph is not None:
        arguments["graphs"] = [{"graph": 1, "settings": graph}]
    if dataset is not None:
        arguments["datasets"] = [{"dataset_id": tab.project.datasets[0].dataset_id, "settings": dataset}]
    return ok(window, tools.CHANGE_LOOK, **arguments)


def axis(tab, key):
    return axis_setting(tab.project.all_plot_settings[0], key)


# --- 読む ---

def test_overview_has_names_and_ranges_but_not_the_values(window, tab):
    result = ok(window, tools.GET_OVERVIEW)
    (dataset,) = result["datasets"]
    assert dataset["columns"] == ["時間", "強度", "メモ"] and dataset["points"] == 3
    assert dataset["y"] == {"column": "強度", "min": 3.0, "max": 9.0}
    assert result["tab_id"] == tab.document_id and result["graph_image_allowed_without_asking"] is False
    assert "6.0" not in json.dumps(result)


@pytest.mark.parametrize("values, expected", [
    (pd.to_datetime(["2026-01-02", None, "2026-01-01"]), {"min": "2026-01-01 00:00:00", "max": "2026-01-02 00:00:00"}),
    ([float("nan")] * 3, {}), (["x", "y", "z"], {}), ([1.0, float("inf"), 2.0], {"min": 1.0, "max": 2.0}),
])
def test_overview_of_unusual_columns(window, tab, values, expected):
    ds = tab.project.datasets[0]
    ds.df = pd.DataFrame({"時間": [0, 1, 2], "強度": values})
    assert ok(window, tools.GET_OVERVIEW)["datasets"][0]["y"] == {"column": "強度", **expected}


def test_look_reads_every_setting(window, tab):
    result = ok(window, tools.GET_LOOK, tab_id=tab.document_id)
    assert set(result["graphs"][0]["settings"]) == {f.key for f in GRAPH_FIELDS}
    assert set(result["datasets"][0]["settings"]) == {f.key for f in DATASET_FIELDS}
    json.dumps(result)
    assert "graph must be" in refused(window, tools.GET_LOOK, tab_id=tab.document_id, graph=2)


# --- 設定の表が画面と食い違わない ---

def test_fields_exist_and_every_choice_and_limit_survives_the_controls(window, tab, monkeypatch):
    """表の値を欄に入れて集め直しても変わらない(欄より広い範囲や、欄に無い選択肢を AI に見せない)。"""
    from graphica.core.dataset import linestyle_name
    assert {f.key for f in GRAPH_FIELDS} <= set(AXIS_SETTING_DEFAULTS)
    # 欄の値だけを見るので描き直さない(値の数だけ描くと遅い)
    monkeypatch.setattr(tab, "_update_plot_appearance", lambda: None)
    panel = tab.panels["axis_settings"]
    for field in GRAPH_FIELDS:
        values = list(field.choices.values()) + [v for v in (field.minimum, field.maximum) if v is not None]
        for value in values:
            panel._apply_settings_to_ui_controls({field.key: value})
            assert panel._gather_settings_from_ui()[field.key] == value, field.key
    combos = {b.key: b for b in tab.property_panel._binder.bindings}
    for field in DATASET_FIELDS:
        assert hasattr(tab.project.datasets[0], field.key)
        if field.kind != "choice":
            continue
        for value in field.choices.values():
            setattr(tab.project.datasets[0], field.key, value)
            tab.property_panel.update_ui_state()
            shown = tab.property_panel._binder.read(combos[field.key])
            assert (linestyle_name(shown) if field.key == "linestyle" else shown) == value, field.key


# --- 変える・戻す ---

def test_one_request_is_one_undo_step(window, tab):
    ds = tab.project.datasets[0]
    before_color = ds.color
    result = change(window, tab, {"title": "題", "grid_visible": True, "tick_font": {"size": 15}},
                    {"color": "#FF0000", "marker": "none"})
    assert result["changed"] is True
    assert (axis(tab, "title"), axis(tab, "grid_visible"), axis(tab, "tick_font")["size"]) == ("題", True, 15)
    assert (ds.color, ds.marker) == ("#ff0000", None)
    # 画面の欄とグラフも追いつく
    assert tab.ui.title_text_edit.text() == "題" and tab.canvas.all_axes[0].get_title() == "題"
    assert tab.undo_stack.count() == 1
    tab.undo_stack.undo()
    assert (axis(tab, "title"), axis(tab, "grid_visible"), ds.color, ds.marker) == ("", False, before_color, "o")
    assert tab.ui.title_text_edit.text() == ""
    tab.undo_stack.redo()
    assert axis(tab, "title") == "題" and ds.color == "#ff0000"


def test_undo_takes_back_the_users_later_change_before_the_ais(window, tab):
    change(window, tab, {"title": "AI の題"})
    tab.ui.x_label_text_edit.setText("手で書いた")
    tab.undo_stack.undo()
    assert (axis(tab, "title"), axis(tab, "x_label")) == ("AI の題", "")
    tab.undo_stack.undo()
    assert (axis(tab, "title"), axis(tab, "x_label")) == ("", "")


def test_undo_touches_only_what_the_ai_changed(window, tab):
    """読み込みのときに自動で入る軸ラベルのように、Undo に入らない変更は残る。"""
    change(window, tab, {"title": "AI の題"})
    with tab.panels["axis_settings"].without_undo():
        tab.ui.x_label_text_edit.setText("自動で入った")
    tab.undo_stack.undo()
    assert (axis(tab, "title"), axis(tab, "x_label")) == ("", "自動で入った")


def test_nothing_changes_when_one_value_is_bad(window, tab):
    error = refused(window, tools.CHANGE_LOOK, tab_id=tab.document_id,
                    graphs=[{"graph": 1, "settings": {"title": "題"}}],
                    datasets=[{"dataset_id": "nope", "settings": {"alpha": 0.5}}])
    assert "Nothing was changed" in error and "no such dataset" in error
    assert axis(tab, "title") == "" and tab.undo_stack.count() == 0


@pytest.mark.parametrize("settings, part", [
    ({"title": r"$\frac{a$"}, "mathtext"), ({"tick_font": {"family": "No Such Font 123"}}, "not installed"),
    ({"x_min": 1, "x_max": 1}, "different"), ({"x_min": 1, "x_autoscale": True}, "x_autoscale"),
    ({"x_major_tick_interval": 0}, "greater than 0"),
])
def test_settings_that_cannot_be_drawn_are_refused(window, tab, settings, part):
    assert part in refused(window, tools.CHANGE_LOOK, tab_id=tab.document_id,
                           graphs=[{"graph": 1, "settings": settings}])


def test_same_values_do_not_add_an_undo_step(window, tab):
    assert change(window, tab, {"title": ""})["changed"] is False
    assert tab.undo_stack.count() == 0


def test_one_end_of_a_range_keeps_the_other_as_shown(window, tab):
    high = tab.canvas.all_axes[0].get_xlim()[1]
    change(window, tab, {"x_min": -5, "y_major_tick_interval": 2})
    assert tab.canvas.all_axes[0].get_xlim() == pytest.approx((-5, high))
    assert (axis(tab, "x_autoscale"), axis(tab, "y_major_tick_mode")) == (False, 1)


def test_choosing_a_legend_place_drops_the_dragged_position(window, tab):
    tab.project.all_plot_settings[0]["legend_position"] = [0.1, 0.2]
    change(window, tab, {"legend_loc": "upper left"})
    assert axis(tab, "legend_position") is None
    tab.undo_stack.undo()
    assert axis(tab, "legend_position") == [0.1, 0.2]


def test_undo_after_the_subplot_was_removed(window, tab):
    tab.subplot_cols_spinbox.setValue(2)
    ok(window, tools.CHANGE_LOOK, tab_id=tab.document_id, graphs=[{"graph": 2, "settings": {"title": "右"}}])
    assert tab.project.all_plot_settings[1]["title"] == "右"
    tab.subplot_cols_spinbox.setValue(1)
    tab.undo_stack.undo()
    assert tab.project.all_plot_settings[1]["title"] == "右"
    tab.undo_stack.undo()
    assert tab.project.all_plot_settings[1]["title"] == ""


def test_ai_can_undo_only_its_own_latest_change(window, tab):
    undo = {"tab_id": tab.document_id}
    assert "no AI change" in refused(window, tools.UNDO_LAST_AI_CHANGE, **undo)
    change(window, tab, {"title": "1"})
    change(window, tab, {"title": "2"})
    ok(window, tools.UNDO_LAST_AI_CHANGE, **undo)
    assert axis(tab, "title") == "1"
    ok(window, tools.UNDO_LAST_AI_CHANGE, **undo)
    assert axis(tab, "title") == ""
    change(window, tab, {"title": "3"})
    ds = tab.project.datasets[0]
    tab.push_dataset_property_command(ds, {"alpha": ds.alpha}, {"alpha": 0.5}, "手の変更")
    assert "no AI change" in refused(window, tools.UNDO_LAST_AI_CHANGE, **undo)
    assert axis(tab, "title") == "3" and ds.alpha == 0.5
    # 利用者が自分の変更を戻しても、もう AI からは戻せない
    tab.undo_stack.undo()
    assert "no AI change" in refused(window, tools.UNDO_LAST_AI_CHANGE, **undo)


def test_notice_undoes_the_change(window, tab):
    notice = window.ai_link.notice
    change(window, tab, {"title": "題"})
    assert not notice.isHidden() and "test-client" in notice.label.text()
    notice.undo_button.click()
    assert axis(tab, "title") == "" and notice.isHidden()


def test_notice_goes_away_when_the_user_undoes(window, tab):
    change(window, tab, {"title": "題"})
    tab.undo_stack.undo()
    assert window.ai_link.notice.isHidden()


# --- 断る ---

def test_a_tab_that_is_not_in_front_is_not_touched(window, tab):
    window.add_new_project_tab()
    for tool in (tools.GET_LOOK, tools.CHANGE_LOOK, tools.GET_GRAPH_IMAGE, tools.UNDO_LAST_AI_CHANGE):
        assert "not in front" in refused(window, tool, tab_id=tab.document_id)


def test_opening_another_project_changes_the_tab_id(window, tab, tmp_path):
    old = tab.document_id
    window.ai_link.permission.allow_document(old)
    path = str(tmp_path / "a.gra")
    tab.project.save_project(path)
    tab._load_project_from_path(path)
    assert tab.document_id != old
    assert not window.ai_link.permission.allowed(tab.document_id)


def test_changes_are_refused_while_a_dialog_is_open(window, tab, monkeypatch):
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: window))
    assert "busy" in refused(window, tools.CHANGE_LOOK, tab_id=tab.document_id)
    assert "busy" in refused(window, tools.GET_GRAPH_IMAGE, tab_id=tab.document_id)
    ok(window, tools.GET_OVERVIEW)


def test_unknown_tools_and_arguments_are_refused(window):
    assert "Unknown tool" in refused(window, "save_project")
    assert "Unknown arguments" in refused(window, tools.GET_OVERVIEW, path="C:/x")


# --- 画像の許可 ---

def _dialog(window):
    return window.ai_link._dialog


def test_image_is_sent_only_after_the_user_allows_it(window, tab):
    request = {"tab_id": tab.document_id}
    answers = run(window, tools.GET_GRAPH_IMAGE, **request)
    assert answers == [] and "系列A" not in _dialog(window).message_label.text()
    assert "already asking" in refused(window, tools.GET_GRAPH_IMAGE, **request)
    assert "already asking" in refused(window, tools.CHANGE_LOOK, **request)
    _dialog(window).once_button.click()
    assert base64.b64decode(answers[0]["image"]).startswith(b"\x89PNG")
    # 「今回だけ」は1回で消える
    assert run(window, tools.GET_GRAPH_IMAGE, **request) == []
    _dialog(window).document_button.click()
    assert "image" in run(window, tools.GET_GRAPH_IMAGE, **request)[0]
    assert "image" in run(window, tools.GET_GRAPH_IMAGE, **request)[0]
    # 許可はその文書だけ。設定は変わらない
    assert app_settings.AI_SCOPE.read(app_settings.open_settings()) == app_settings.AI_SCOPE_OVERVIEW
    other = window.add_new_project_tab()
    assert run(window, tools.GET_GRAPH_IMAGE, tab_id=other.document_id) == []
    _dialog(window).reject()


def test_once_is_kept_when_the_bridge_had_stopped_waiting(window, tab):
    window.ai_link.run(tools.GET_GRAPH_IMAGE, {"tab_id": tab.document_id}, "c", lambda _answer: False)
    _dialog(window).once_button.click()
    assert "image" in run(window, tools.GET_GRAPH_IMAGE, tab_id=tab.document_id)[0]
    assert run(window, tools.GET_GRAPH_IMAGE, tab_id=tab.document_id) == []
    _dialog(window).reject()


def test_turning_off_while_being_asked_closes_the_question(window, tab):
    answers = run(window, tools.GET_GRAPH_IMAGE, tab_id=tab.document_id)
    window.ai_link.stop()
    assert "declined" in answers[0]["error"] and _dialog(window) is None


def test_closing_the_question_means_no_and_it_is_not_repeated(window, tab):
    request = {"tab_id": tab.document_id}
    answers = run(window, tools.GET_GRAPH_IMAGE, **request)
    _dialog(window).reject()
    assert "declined" in answers[0]["error"]
    assert "declined" in refused(window, tools.GET_GRAPH_IMAGE, **request)
    assert _dialog(window) is None


def test_switching_tabs_while_being_asked_sends_nothing(window, tab):
    answers = run(window, tools.GET_GRAPH_IMAGE, tab_id=tab.document_id)
    window.add_new_project_tab()
    _dialog(window).once_button.click()
    assert "not in front" in answers[0]["error"] and "image" not in answers[0]


def test_the_setting_allows_images_without_asking(window, tab):
    app_settings.AI_SCOPE.write(window.ai_link._settings, app_settings.AI_SCOPE_IMAGE)
    assert "image" in run(window, tools.GET_GRAPH_IMAGE, tab_id=tab.document_id)[0]
    assert ok(window, tools.GET_OVERVIEW)["graph_image_allowed_without_asking"] is True


def test_once_expires():
    now = [0.0]
    permission = server_module.ImagePermission(clock=lambda: now[0])
    permission.allow_once("d")
    assert permission.allowed("d")
    now[0] += server_module.ONCE_SECONDS + 1
    assert not permission.allowed("d")


def test_enter_and_escape_do_not_allow(qapp):
    dialog = AiPermissionDialog("<b>x</b>", "p")
    assert dialog.deny_button.isDefault() and dialog.choice == dialog.DENY
    assert "<b>x</b>" in dialog.message_label.text()
    dialog.deleteLater()


# --- 受け口 ---

def _turn_on(window):
    app_settings.AI_LINK_ENABLED.write(window.ai_link._settings, True)
    window.ai_link.refresh_from_settings()


def _in_process(arguments, given=b""):
    """本番と同じく別のプロセスからつなぐ。終わるまでこちらのイベントを回す(同じプロセスのスレッドだと、
    QLocalSocket の待ちが Python のロックを握ったままになり、こちらが答えられない)。"""
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as out:
        source.write(given)
        source.seek(0)
        process = subprocess.Popen([sys.executable, *arguments], stdin=source, stdout=out, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 20
            while process.poll() is None and time.monotonic() < deadline:
                QTest.qWait(10)
            assert process.poll() is not None, "終わらない"
        finally:
            process.kill()
            process.wait()
        out.seek(0)
        return process.returncode, out.read()


def _through_the_bridge(tool, **arguments):
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
    code, output = _in_process(["-m", "graphica.ai.bridge"], json.dumps(request).encode() + b"\n")
    assert code == 0, output
    return json.loads(output)["result"]


def test_off_by_default(window):
    assert not window.ai_link.is_active() and window.header.ai_button.isHidden()
    assert link_file.read_link_info() is None


def test_requests_come_through_the_bridge(window, tab):
    _turn_on(window)
    assert window.ai_link.is_active() and not window.header.ai_button.isHidden()
    answer = _through_the_bridge(tools.GET_OVERVIEW)
    assert json.loads(answer["content"][0]["text"])["tab_id"] == tab.document_id
    app_settings.AI_SCOPE.write(window.ai_link._settings, app_settings.AI_SCOPE_IMAGE)
    answer = _through_the_bridge(tools.GET_GRAPH_IMAGE, tab_id=tab.document_id)
    assert [c["type"] for c in answer["content"]] == ["text", "image"]
    app_settings.AI_LINK_ENABLED.write(window.ai_link._settings, False)
    window.ai_link.refresh_from_settings()
    assert link_file.read_link_info() is None and window.header.ai_button.isHidden()


@pytest.mark.parametrize("line", [
    b'{"token": "wrong", "tool": "get_overview", "arguments": {}}\n', b"not json\n", b"[]\n", b"5\n",
    b"x" * (server_module.MAX_REQUEST_BYTES + 1),
], ids=["token", "text", "list", "number", "large"])
def test_a_request_without_the_token_is_dropped_unanswered(window, monkeypatch, line):
    _turn_on(window)
    monkeypatch.setattr(window.ai_link, "run", lambda *_a: pytest.fail("実行してはいけない"))
    code = ("import sys; from PySide6.QtNetwork import QLocalSocket as S; s = S(); s.connectToServer(sys.argv[1]); "
            "assert s.waitForConnected(2000); s.write(sys.stdin.buffer.read()); s.flush(); "
            "s.waitForDisconnected(5000); print(len(s.readAll().data()), s.state().name)")
    status, output = _in_process(["-c", code, link_file.read_link_info().name], line)
    assert status == 0, output
    assert output.split() == [b"0", b"UnconnectedState"]


def test_a_second_graphica_waits_for_the_first(window, monkeypatch):
    first = link_file.new_link_info()
    link_file.write_link_info(first)
    monkeypatch.setattr(window.ai_link, "_another_graphica_is_listening", lambda: True)
    _turn_on(window)
    assert not window.ai_link.is_active() and link_file.read_link_info() == first
    monkeypatch.setattr(window.ai_link, "_another_graphica_is_listening", lambda: False)
    window.ai_link._takeover_timer.timeout.emit()
    assert window.ai_link.is_active() and link_file.read_link_info() != first


def test_closing_the_window_closes_the_link(window):
    _turn_on(window)
    window.close()
    assert not window.ai_link.is_active() and link_file.read_link_info() is None


# --- 環境設定 ---

def test_preferences_turn_it_on_and_off(window, tab, monkeypatch):
    def choose(enabled, image):
        def exec_(dialog):
            assert dialog.tabs.currentWidget().widget() is dialog.ai_page
            dialog.ai_page.enabled_checkbox.setChecked(enabled)
            (dialog.ai_page.image_radio if image else dialog.ai_page.overview_radio).setChecked(True)
            return PreferencesDialog.DialogCode.Accepted
        monkeypatch.setattr(PreferencesDialog, "exec", exec_)
        window.header.ai_button.click()

    choose(True, True)
    assert window.ai_link.is_active()
    assert app_settings.AI_SCOPE.read(tab.settings) == app_settings.AI_SCOPE_IMAGE
    choose(False, False)
    assert not window.ai_link.is_active()


def test_while_on_hold_it_is_hidden_and_stays_closed_even_if_it_was_turned_on(window, monkeypatch):
    monkeypatch.setattr("graphica.gui.ai_link.AVAILABLE", False)
    app_settings.AI_LINK_ENABLED.write(window.ai_link._settings, True)

    window.ai_link.refresh_from_settings()

    assert not window.ai_link.is_active()
    assert window.header.ai_button.isHidden()
    dialog = PreferencesDialog(False, 5, ai_link_enabled=True, ai_scope="image")
    assert "AI" not in "".join(dialog.tabs.tabText(i) for i in range(dialog.tabs.count()))
    assert dialog.get_ai_link_settings() == (True, "image")


def test_ai_settings_are_not_exported():
    keys = {s.key for s in app_settings.EXPORTED_SETTINGS}
    assert not keys & {app_settings.AI_LINK_ENABLED.key, app_settings.AI_SCOPE.key}


def test_copy_the_registration_text(qapp):
    dialog = PreferencesDialog(False, 5)
    dialog.ai_page.client_combo.setCurrentIndex(1)
    dialog.ai_page.copy_button.click()
    assert QApplication.clipboard().text().startswith("claude mcp add --scope user graphica -- ")
    dialog.deleteLater()
