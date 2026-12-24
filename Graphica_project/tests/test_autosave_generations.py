"""自動保存の世代: 書けなかったときと、中身が空のときは、前の世代を押し出さない。"""
import os

import pandas as pd
import pytest

from graphica.core.dataset import Dataset
from graphica.gui import project_files
from graphica.gui.main_window import PlotterApp
from graphica.models.project import ProjectModel


def _dataset(name):
    return Dataset(name=name, df=pd.DataFrame({"x": [0.0, 1.0], "y": [1.0, 2.0]}), x_col_name="x", y_col_name="y")


def _names_in(path):
    project = ProjectModel()
    project.load_project(str(path))
    return [ds.name for ds in project.datasets]


@pytest.fixture
def tab(qapp, tmp_path):
    window = PlotterApp(run_startup_checks=False, tab_id=2)
    window._autosave_filename = str(tmp_path / "autosave.gra")
    yield window
    window.close()


@pytest.fixture
def three_generations(tab, tmp_path):
    for name in ("a", "b", "c"):
        tab._add_dataset(_dataset(name))
        tab.auto_save()
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert sorted(before) == ["autosave.1.gra", "autosave.2.gra", "autosave.gra"]
    return before


def _files(tmp_path):
    return {p.name: p.read_bytes() for p in tmp_path.iterdir()}


def test_failed_autosaves_keep_every_generation(tab, tmp_path, three_generations):
    tab.project.plugin_data = {"plugin": object()}
    for _ in range(3):
        tab.auto_save()
        assert "失敗" in tab.statusBar().currentMessage()
    assert _files(tmp_path) == three_generations


def test_a_failure_while_moving_the_generations_keeps_the_newest(tab, tmp_path, three_generations, monkeypatch):
    def refuse(app, previous):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(project_files, "rotate_autosave_generations", refuse)
    tab._add_dataset(_dataset("d"))
    tab.auto_save()
    assert _names_in(tmp_path / "autosave.gra") == ["a", "b", "c", "d"]
    assert _files(tmp_path).keys() == three_generations.keys()


def test_an_empty_document_does_not_push_out_the_previous_work(tab, tmp_path, three_generations):
    empty = PlotterApp(run_startup_checks=False, tab_id=2)
    empty._autosave_filename = tab._autosave_filename
    for _ in range(3):
        empty.auto_save()
    assert _files(tmp_path) == three_generations
    assert empty._last_autosave_time is None


def test_a_document_with_only_plugin_data_is_saved(tab, tmp_path):
    tab.project.plugin_data = {"sheet": {"cells": [1]}}
    tab.auto_save()
    assert os.listdir(tmp_path) == ["autosave.gra"]


def test_generations_move_once_per_successful_save(tab, tmp_path, three_generations):
    tab._add_dataset(_dataset("d"))
    tab.auto_save()
    assert _names_in(tmp_path / "autosave.gra") == ["a", "b", "c", "d"]
    assert _names_in(tmp_path / "autosave.1.gra") == ["a", "b", "c"]
    assert _names_in(tmp_path / "autosave.2.gra") == ["a", "b"]
    assert len(os.listdir(tmp_path)) == 3
