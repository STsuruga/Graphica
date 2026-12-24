"""保存に失敗しても、上書き先の元のファイルが無傷で残る。"""
import os
import stat
import sys

import pandas as pd
import pytest

from graphica.core import atomic_write
from graphica.core.dataset import Dataset
from graphica.models.project import ProjectModel


def _project(name="kept"):
    project = ProjectModel()
    project.datasets = [Dataset(name=name, df=pd.DataFrame({"x": [1.0, 2.0], "y": [3.0, 4.0]}),
                                x_col_name="x", y_col_name="y")]
    return project


@pytest.fixture
def saved(tmp_path):
    path = tmp_path / "work.gra"
    _project().save_project(str(path))
    return path


def _assert_untouched(path, before):
    assert path.read_bytes() == before
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    reopened = ProjectModel()
    reopened.load_project(str(path))
    assert reopened.datasets[0].name == "kept"


def test_a_value_that_cannot_be_saved_leaves_the_old_file(saved):
    before = saved.read_bytes()
    project = _project("new")
    project.plugin_data = {"plugin": object()}
    with pytest.raises(TypeError):
        project.save_project(str(saved))
    _assert_untouched(saved, before)


def test_a_full_disk_leaves_the_old_file(saved, monkeypatch):
    before = saved.read_bytes()

    def no_space(fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(atomic_write.os, "fsync", no_space)
    with pytest.raises(OSError, match="No space left"):
        _project("new").save_project(str(saved))
    _assert_untouched(saved, before)


def test_a_failed_save_keeps_the_remembered_path(saved, tmp_path):
    project = _project()
    project.save_project(str(saved))
    project.plugin_data = {"plugin": object()}
    with pytest.raises(TypeError):
        project.save_project(str(tmp_path / "other.gra"))
    assert project.current_filepath == str(saved)
    assert not (tmp_path / "other.gra").exists()


def _refusing_replace(times):
    real, calls = os.replace, []

    def replace(src, dst):
        calls.append(dst)
        if len(calls) <= times:
            raise PermissionError(13, "Access is denied")
        real(src, dst)
    return replace


def test_a_file_held_for_a_moment_by_a_sync_app_is_retried(saved, monkeypatch):
    monkeypatch.setattr(atomic_write.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(atomic_write.os, "replace", _refusing_replace(2))
    _project("new").save_project(str(saved))
    reopened = ProjectModel()
    reopened.load_project(str(saved))
    assert reopened.datasets[0].name == "new"
    assert [p.name for p in saved.parent.iterdir()] == [saved.name]


def test_a_file_that_stays_locked_is_reported_and_left_alone(saved, monkeypatch):
    before = saved.read_bytes()
    monkeypatch.setattr(atomic_write.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(atomic_write.os, "replace", _refusing_replace(1000))
    with pytest.raises(PermissionError):
        _project("new").save_project(str(saved))
    _assert_untouched(saved, before)


def test_a_read_only_file_is_not_replaced(saved):
    before = saved.read_bytes()
    saved.chmod(stat.S_IREAD)
    try:
        with pytest.raises(PermissionError):
            _project("new").save_project(str(saved))
        _assert_untouched(saved, before)
    finally:
        saved.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_the_error_names_the_file_the_user_chose(tmp_path):
    missing = str(tmp_path / "no_such_folder" / "work.gra")
    with pytest.raises(FileNotFoundError) as caught:
        _project().save_project(missing)
    assert caught.value.filename == missing


def test_saving_through_a_link_updates_the_linked_file(saved, tmp_path):
    folder = tmp_path / "links"
    folder.mkdir()
    link = folder / "link.gra"
    try:
        link.symlink_to(saved)
    except OSError:
        pytest.skip("この環境ではリンクを作れない")
    _project("new").save_project(str(link))
    assert link.is_symlink()
    assert '"new"' in saved.read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows に実行権限などの区別は無い")
def test_the_permissions_of_the_file_are_kept(saved):
    saved.chmod(0o640)
    _project("new").save_project(str(saved))
    assert stat.S_IMODE(saved.stat().st_mode) == 0o640
