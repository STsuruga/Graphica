"""プラグインのデータをプロジェクトファイルに保存する窓口(ctx.project_data など、プラグイン API 2.3)のテスト。"""
import json

import numpy as np
import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.models.project import ProjectModel
from graphica.plugin.testing import FakePluginContext
from tests.test_main_window import _make_isolated_plotter_app


@pytest.fixture
def make_window(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    return lambda: _make_isolated_plotter_app(tmp_path, monkeypatch)


@pytest.fixture
def window(make_window):
    return make_window()


def _dataset(name="D"):
    return Dataset(name=name, df=pd.DataFrame({"x": [0.0, 1.0], "y": [1.0, 2.0]}), x_col_name="x", y_col_name="y")


def test_data_is_saved_in_the_project_and_read_back_in_another_tab(make_window, tmp_path):
    window, path = make_window(), str(tmp_path / "p.gra")
    window._add_dataset(_dataset(), None, select=True)
    window.plugin_context("sheet").set_project_data({"cells": {"A1": "=B1*2", "B1": 1.5}, "名前": "表"})
    window._save_project_to_path(path)

    other = make_window()
    other._load_project_from_path(path)

    assert other.plugin_context("sheet").project_data() == {"cells": {"A1": "=B1*2", "B1": 1.5}, "名前": "表"}
    assert other.plugin_context("another").project_data() is None
    assert not other.has_unsaved_changes()


def test_a_project_without_plugin_data_is_written_as_before(window, tmp_path):
    path = tmp_path / "p.gra"
    window._save_project_to_path(str(path))
    assert "plugin_data" not in json.loads(path.read_text(encoding="utf-8"))


def test_data_of_a_plugin_that_is_not_installed_survives_open_and_save(tmp_path):
    first, second = str(tmp_path / "a.gra"), str(tmp_path / "b.gra")
    project = ProjectModel()
    project.plugin_data = {"missing": [1, 2]}
    project.save_project(first)
    reopened = ProjectModel()
    reopened.load_project(first)
    reopened.save_project(second)
    last = ProjectModel()
    last.load_project(second)
    assert last.plugin_data == {"missing": [1, 2]}


def test_opening_a_project_without_data_clears_the_previous_one(window, tmp_path):
    empty = str(tmp_path / "empty.gra")
    ProjectModel().save_project(empty)
    window.plugin_context("sheet").set_project_data({"a": 1})
    window._load_project_from_path(empty)
    assert window.plugin_context("sheet").project_data() is None


def test_malformed_plugin_data_does_not_stop_the_project_from_opening(tmp_path):
    path = tmp_path / "p.gra"
    ProjectModel().save_project(str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["plugin_data"] = ["壊れた形"]
    path.write_text(json.dumps(data), encoding="utf-8")
    project = ProjectModel()
    project.load_project(str(path))
    assert project.plugin_data == {}


@pytest.mark.parametrize("make_ctx", [lambda window: window.plugin_context("p"), lambda window: FakePluginContext()],
                         ids=["real", "fake"])
def test_values_are_copied_checked_and_removable(window, make_ctx):
    ctx = make_ctx(window)
    source = {"rows": [1, 2], 3: np.float64(0.5), "array": np.array([1, 2])}
    ctx.set_project_data(source)
    source["rows"].append(99)
    ctx.project_data()["rows"].append(99)
    # 保存して開き直したときと同じ形(キーは文字列、numpy は素の値)で返る
    assert ctx.project_data() == {"rows": [1, 2], "3": 0.5, "array": [1, 2]}

    loop = []
    loop.append(loop)
    for bad, error in ((object(), TypeError), (loop, ValueError)):
        with pytest.raises(error):
            ctx.set_project_data(bad)
    assert ctx.project_data()["rows"] == [1, 2]

    ctx.set_project_data(None)
    assert ctx.project_data() is None


def test_removing_the_data_leaves_nothing_in_the_project(window):
    ctx = window.plugin_context("p")
    ctx.set_project_data({"a": 1})
    ctx.set_project_data(None)
    assert window.project.plugin_data == {}


@pytest.mark.parametrize("save", [
    lambda window, path: window._save_project_to_path(path),
    lambda window, path: (setattr(window, "_autosave_filename", path), window.auto_save()),
], ids=["save", "autosave"])
def test_edits_still_in_the_plugin_window_are_collected_before_saving(window, tmp_path, save):
    ctx, path = window.plugin_context("sheet"), str(tmp_path / "p.gra")
    ctx.on_project_saving(lambda: ctx.set_project_data({"edited": True}))
    save(window, path)
    project = ProjectModel()
    project.load_project(path)
    assert project.plugin_data == {"sheet": {"edited": True}}


def test_changed_plugin_data_counts_as_unsaved(window, tmp_path):
    window._save_project_to_path(str(tmp_path / "p.gra"))
    assert not window.has_unsaved_changes()
    ctx, edited = window.plugin_context("sheet"), {}
    ctx.on_project_saving(lambda: ctx.set_project_data(edited or None))
    assert not window.has_unsaved_changes()
    edited["A1"] = 1
    assert window.has_unsaved_changes()


def test_a_new_tab_holding_only_plugin_data_is_unsaved(window):
    """グラフをまだ作っていなくても、シートだけのタブを確認なしに閉じない。"""
    ctx = window.plugin_context("sheet")
    assert not window.has_unsaved_changes()
    ctx.on_project_saving(lambda: ctx.set_project_data({"A1": 1}))
    assert window.has_unsaved_changes()


def test_an_open_plugin_window_does_not_write_the_old_project_into_the_new_one(window, tmp_path):
    path = str(tmp_path / "new.gra")
    project = ProjectModel()
    project.datasets = [_dataset("新しい方")]
    project.plugin_data = {"sheet": "new"}
    project.save_project(path)

    ctx, shown, events = window.plugin_context("sheet"), {"text": "old"}, []

    def reload():
        shown["text"] = ctx.project_data()
        events.append(("loaded", [ds.name for ds in ctx.datasets()]))

    ctx.on_project_loaded(reload)
    ctx.on_project_saving(lambda: ctx.set_project_data(shown["text"]))
    ctx.on_datasets_changed(lambda: events.append(("changed", None)))
    window._load_project_from_path(path)

    assert events[0] == ("loaded", ["新しい方"])  # 描き直しの通知より先
    assert window.project.plugin_data == {"sheet": "new"}
    assert not window.has_unsaved_changes()


def test_a_failing_plugin_does_not_stop_saving_or_opening(window, tmp_path):
    ctx, path = window.plugin_context("broken"), str(tmp_path / "p.gra")

    def fail():
        raise RuntimeError("壊れたプラグイン")

    ctx.on_project_saving(fail)
    ctx.on_project_loaded(fail)
    window._add_dataset(_dataset(), None, select=True)
    window._save_project_to_path(path)
    window._load_project_from_path(path)
    assert [ds.name for ds in window.project.datasets] == ["D"]
    assert window._current_project_path == path


def test_fake_context_saves_and_loads_like_the_real_one():
    ctx = FakePluginContext(datasets=[_dataset()], project_data={"n": 1})
    seen = []
    ctx.on_project_saving(lambda: ctx.set_project_data({"n": 2}))
    ctx.on_project_loaded(lambda: seen.append((ctx.project_data(), ctx.datasets())))
    assert ctx.project_data() == {"n": 1}
    assert ctx.save_project() == {"n": 2}
    ctx.load_project({"n": 3})
    assert seen == [({"n": 3}, [])]
