# tests/test_suite_hygiene.py
"""
テストスイート自身の衛生状態に対するテスト(改善ボード E-3)。

このスイートの多くのテストは `PlotterApp` を組み立てたまま閉じずに終わる。
QApplication は生きたままなので、放っておくとウィジェットがプロセス内に
溜まり続ける。実測では `tests/test_main_window.py` の165件を通す間に
**生存ウィジェットが 16,707 → 98,525 個まで線形に増えて**いた。

これが効くのは「アプリ内の全ウィジェットを走査する処理」で、テーマ再適用
(`app.setStyleSheet()` は生きている全ウィジェットを再ポリッシュする)や
アイコンの一括更新がそれにあたる。結果として**後ろのテストほど遅くなり**、
同じテストが単独では 0.79 秒、165件の最後の方では 66 秒かかっていた。

`tests/conftest.py` の `destroy_leftover_windows` がこれを断っている。
このファイルは**その後始末が実際に効いていること**を固定する。ここが黙って
壊れると、症状は「テストが失敗する」ではなく「スイートがじわじわ遅くなる」
なので、普通のテストでは絶対に気づけない。

参考(E-3 で入れた対策と実測):

| 対策 | 効果 |
|---|---|
| 残ったウィンドウの破棄 | `test_main_window.py` 349秒 → 74秒 |
| テスト前の収集をやめる(件数は scripts/count_tests.py が見積もる) | 収集だけで 255秒 → 0 |
| 一括書き換え中の再描画停止 | `test_settings_mixin.py` 234秒 → 31秒 |
| **フルスイート全体** | **約35分 → 約17.5分** |
| チャンクを並列に流し、軽いファイルをまとめる | 約17.5分 → 約5分(4 コア) |
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from PySide6.QtWidgets import QApplication, QMainWindow

import tests.conftest as conftest_module


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _live_widget_count():
    return len(QApplication.allWidgets())


# --- 後始末フィクスチャ本体 ---

def test_the_teardown_fixture_is_autouse():
    """
    autouse を外すと、ウィンドウを閉じないテストがまた溜め始める。
    症状が「遅くなるだけ」で失敗しないため、設定自体を固定しておく。
    """
    fixture = conftest_module.destroy_leftover_windows
    # pytest のバージョンによって内部属性名が違う(8系は
    # _fixture_function_marker、それ以前は _pytestfixturefunction)ため、
    # 見つかった方を使う。どちらも無ければ pytest 側の仕様変更なので、
    # conftest のソースを直接見るところまで落とす。
    marker = getattr(fixture, "_fixture_function_marker", None) \
        or getattr(fixture, "_pytestfixturefunction", None)
    if marker is not None:
        assert marker.autouse is True
    else:
        source = (PROJECT_ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
        assert re.search(r"@pytest\.fixture\(autouse=True\)\s*\ndef destroy_leftover_windows",
                         source), "destroy_leftover_windows が autouse ではない"


# ★ 下の2件は「この順番で実行されること」に依存している(pytest はファイル内の
#   定義順に実行し、このリポジトリは実行順をランダム化するプラグインを入れて
#   いない)。前のテストが残したウィンドウが、次のテストが始まる時点で
#   片付いていることを見るため、どうしても2件に分ける必要がある。
_LEAKED = {}


def test_leaking_windows_on_purpose():
    """わざと閉じずにウィンドウを残す(直後のテストで回収を確認する)。"""
    _LEAKED["before"] = _live_widget_count()
    for _ in range(20):
        window = QMainWindow()
        window.show()
    assert _live_widget_count() > _LEAKED["before"]


def test_the_leaked_windows_are_gone_by_the_next_test():
    """
    ★ 本命。前のテストが残した20個のウィンドウが、このテストが始まる時点で
    破棄されていること。`close()` しただけでは C++ オブジェクトは生き残るので、
    `deleteLater()` + `sendPostedEvents(DeferredDelete)` まで行う必要がある。
    """
    assert "before" in _LEAKED, "前のテストが実行されていない(実行順の前提が崩れている)"
    assert _live_widget_count() <= _LEAKED["before"], (
        "前のテストが残したウィンドウが片付いていない。"
        "conftest の destroy_leftover_windows を確認すること"
    )


def test_top_level_windows_do_not_pile_up_within_one_test():
    """
    1テストの中で作った・閉じたウィンドウは、そのテストの中では残っていてよい
    (後始末はテスト後に走る)。ここでは「フィクスチャが走る前に勝手に消される」
    という逆の壊れ方をしていないことを確認する。
    """
    window = QMainWindow()
    window.show()
    assert window.isVisible()
    window.close()
    assert not window.isVisible()


def test_imported_libraries_are_frozen_out_of_garbage_collection():
    """conftest の gc.freeze() が外れると、回収のたびに読み込み済みのライブラリを走査して遅くなる(何も落ちない)。"""
    import gc

    assert gc.get_freeze_count() > 0


# --- チャンクランナーの設定 ---

def _runner_source():
    return (PROJECT_ROOT / "scripts" / "run_tests_chunked.sh").read_text(encoding="utf-8")


def test_chunk_runner_does_not_collect_before_running():
    """
    テストの前に収集すると、その間(Windows の CI で約 30 秒)ほかのコアが空く。ファイルごとに収集すると
    92 ファイルで約 255 秒かかった。件数は count_tests.py が import せずに見積もる。
    """
    source = _runner_source()
    assert "--collect-only" not in source
    assert "count_tests.py" in source


def test_max_cost_is_reasonable():
    match = re.search(r"^MAX_COST=(\d+)", _runner_source(), re.M)
    assert match, "MAX_COST が見つからない"
    max_cost = int(match.group(1))
    # 小さすぎるとプロセス起動の回数が増えるだけ(蓄積は conftest 側で断ってある)。
    # 大きすぎると、重いファイルが分かれず、最後に長いチャンクが 1 つ残る。
    assert 100 <= max_cost <= 2000, f"MAX_COST={max_cost} は想定外"


def test_test_count_estimate_follows_literal_parametrize():
    """重いファイルの分け方は件数の見積もりで決まる。特性テストは list(CASES) の形でパラメータ化している。"""
    sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
    try:
        from count_tests import count_tests
    finally:
        sys.path.pop(0)

    source = (
        "import pytest\n"
        "CASES = {'a': 1, 'b': 2, 'c': 3}\n"
        "def test_plain():\n    pass\n"
        "@pytest.mark.parametrize('name', list(CASES))\n"
        "def test_cases(name):\n    pass\n"
        "@pytest.mark.parametrize('x', [1, 2])\n"
        "@pytest.mark.parametrize('y', [f'{i}' for i in range(5)])\n"
        "def test_grid(x, y):\n    pass\n"
        "@pytest.mark.parametrize('v', make_values())\n"
        "def test_unknown(v):\n    pass\n"
        "class TestGroup:\n    def test_in_class(self):\n        pass\n"
    )
    assert count_tests(source) == 1 + 3 + 2 * 5 + 1 + 1


# --- 遅いテストを作らないための注意書き ---

def test_settings_mixin_bulk_mutation_still_suppresses_redraws():
    """
    ★ `_mutate_every_control` は約90個のコントロールを順に書き換える。
    そのたびに `_on_axis_setting_changed` → `_update_plot_appearance()`
    (tight_layout + draw)が走ると、1テスト35〜42秒・ファイル全体で234秒に
    なる(実測)。再描画を止める仕掛けが外れたら気づけるようにしておく。
    """
    import inspect
    import tests.test_settings_mixin as module

    source = inspect.getsource(module._mutate_every_control)
    assert "_without_live_redraw" in source


# --- 設定の一括隔離 ---

def test_app_settings_go_to_a_per_test_ini_not_the_registry(isolated_settings_file):
    """本体の QSettings("Graphica", "Graphica") がレジストリではなくこのテスト専用の INI を使う。"""
    from PySide6.QtCore import QSettings

    settings = QSettings("Graphica", "Graphica")
    assert settings.format() == QSettings.Format.IniFormat
    assert Path(settings.fileName()) == Path(isolated_settings_file)
    settings.setValue("probe", "1")
    settings.sync()
    assert QSettings("Graphica", "Graphica").value("probe") == "1"


def test_app_data_goes_to_a_temporary_folder_not_the_users(tmp_path):
    """オートセーブ・ログ・入れたプラグインの場所は、利用者の %LOCALAPPDATA%\\Graphica ではなく一時フォルダ。"""
    import tempfile

    from graphica.core.app_paths import get_app_data_dir, get_user_plugins_dir

    temp_root = Path(tempfile.gettempdir()).resolve()
    assert temp_root in Path(get_app_data_dir()).resolve().parents
    assert temp_root in Path(get_user_plugins_dir()).resolve().parents


def test_a_tab_autosaves_into_the_temporary_folder(tmp_path):
    import tempfile

    from graphica.gui.main_window import PlotterApp

    window = PlotterApp(run_startup_checks=False, tab_id=2)
    try:
        assert Path(tempfile.gettempdir()).resolve() in Path(window._autosave_filename).resolve().parents
    finally:
        window.close()


def test_each_test_starts_from_empty_settings():
    from PySide6.QtCore import QSettings

    assert QSettings("Graphica", "Graphica").value("probe") is None


def test_an_explicit_ini_path_is_left_alone(tmp_path):
    from PySide6.QtCore import QSettings

    path = tmp_path / "own.ini"
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    assert Path(settings.fileName()) == path


# --- モーダルの仕掛け線 ---

def test_an_unpatched_modal_raises_instead_of_hanging(modal_tripwire):
    from PySide6.QtWidgets import QDialog, QMessageBox

    with pytest.raises(AssertionError, match="QMessageBox.warning"):
        QMessageBox.warning(None, "題", "本文")
    with pytest.raises(AssertionError, match="QDialog.exec"):
        QDialog().exec()
    modal_tripwire.clear()


def test_print_dialogs_do_not_slip_past_the_tripwire(modal_tripwire):
    """QPrintDialog と QPageSetupDialog は exec を自前で持つので、別に差し替えてある。"""
    from PySide6.QtPrintSupport import QPageSetupDialog, QPrintDialog, QPrinter

    printer = QPrinter()
    with pytest.raises(AssertionError, match="QPrintDialog.exec"):
        QPrintDialog(printer).exec()
    with pytest.raises(AssertionError, match="QPageSetupDialog.exec"):
        QPageSetupDialog(printer).exec()
    modal_tripwire.clear()


def test_a_test_own_patch_wins_over_the_tripwire(monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    assert QMessageBox.question(None, "題", "本文") == QMessageBox.StandardButton.Yes


def test_a_swallowed_modal_still_fails_the_test(tmp_path):
    """アプリ側が例外を握りつぶしても、テストの終わりに失敗になる。"""
    test_file = tmp_path / "test_swallowed.py"
    test_file.write_text(
        "from PySide6.QtWidgets import QMessageBox\n"
        "def test_x():\n"
        "    try:\n"
        "        QMessageBox.information(None, 't', 'm')\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-q", "-p", "tests.conftest",
         "-p", "no:cacheprovider", "--rootdir", str(tmp_path)],
        cwd=PROJECT_ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )
    assert result.returncode != 0, result.stdout
    assert "QMessageBox.information" in result.stdout
    assert "1 passed, 1 error" in result.stdout


# --- 特性テスト用の ID と時刻の固定 ---

def test_ids_and_time_are_deterministic(deterministic_ids_and_time):
    import pandas as pd

    from graphica.core.dataset import Dataset
    from graphica.core.provenance import build_provenance

    first = Dataset(name="a", df=pd.DataFrame({"x": [1], "y": [2]}), x_col_name="x", y_col_name="y")
    second = Dataset(name="b", df=pd.DataFrame({"x": [1], "y": [2]}), x_col_name="x", y_col_name="y")
    assert (first.dataset_id, second.dataset_id) == ("0" * 31 + "1", "0" * 31 + "2")
    assert build_provenance("op", {}, [first])["timestamp"] == "2026-01-01T00:00:00+00:00"


def test_chunk_runner_also_runs_the_characterization_tests():
    """特性テストはサブフォルダにあるので、ランナーの対象に入れておかないと CI で回らない。"""
    assert "tests/characterization/test_*.py" in _runner_source()


def _bash():
    """Windows では PATH の bash が WSL(System32)のことがあるので、Git の bash を優先する。"""
    import shutil

    found = shutil.which("bash")
    if found and "system32" not in found.lower():
        return found
    for candidate in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"):
        if Path(candidate).exists():
            return candidate
    pytest.skip("Git の bash が見つからない")


def _runner_env(**overrides):
    """CI のジョブが設定したシャードとカバレッジの指定を、一時フォルダで動かすランナーに渡さない。"""
    env = {k: v for k, v in os.environ.items() if k not in ("GRAPHICA_TEST_SHARD", "GRAPHICA_COVERAGE")}
    env.update(overrides)
    return env


def test_chunk_runner_fails_a_file_that_cannot_be_collected(tmp_path):
    """import で落ちたテストファイルを黙って飛ばすと、その分のテストが消えたまま緑になる(K-30)。"""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    # 上の階層の pyproject.toml を拾うと、テスト ID がこのフォルダからの相対にならない
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tests_dir / "test_ok.py").write_text("def test_ok():\n    pass\n", encoding="utf-8")
    (tests_dir / "test_broken.py").write_text(
        "from graphica.no_such_module import nothing\n\n\ndef test_never():\n    pass\n", encoding="utf-8")
    (tests_dir / "test_empty.py").write_text("# テストが無いだけのファイルは失敗にしない\n", encoding="utf-8")
    result = subprocess.run(
        [_bash(), str(PROJECT_ROOT / "scripts" / "run_tests_chunked.sh")],
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        env=_runner_env(),
    )
    assert result.returncode != 0, result.stdout
    assert "!!! FAILED: tests/test_broken.py (collection failed)" in result.stdout
    assert "no_such_module" in result.stdout
    assert "!!! FAILED: tests/test_empty.py" not in result.stdout
    # まとめた残りのファイルは流れる
    assert "1 passed" in result.stdout


def test_chunk_runner_shards_split_the_chunks_without_overlap(tmp_path):
    """CI の各ジョブ(GRAPHICA_TEST_SHARD=i/n)が流すチャンクを合わせると、全部を 1 回ずつになる。"""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tests_dir / "test_a.py").write_text("".join(f"def test_a{i}():\n    pass\n" for i in range(5)), encoding="utf-8")
    (tests_dir / "test_b.py").write_text("".join(f"def test_b{i}():\n    pass\n" for i in range(3)), encoding="utf-8")
    # 重いファイル(130 件 × 重み 10)は 3 つに分かれる
    (tests_dir / "test_many.py").write_text(
        "import pytest\n\n# PlotterApp(\n\n\n@pytest.mark.parametrize('v', range(130))\n"
        "def test_param(v):\n    pass\n", encoding="utf-8")

    def run(shard):
        return subprocess.run(
            [_bash(), str(PROJECT_ROOT / "scripts" / "run_tests_chunked.sh")],
            cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
            env=_runner_env(GRAPHICA_TEST_SHARD=shard),
        )

    passed = []
    for shard in ("1/2", "2/2"):
        result = run(shard)
        assert result.returncode == 0, result.stdout
        assert f"=== shard {shard}:" in result.stdout
        counts = [int(n) for n in re.findall(r"^(\d+) passed", result.stdout, re.M)]
        assert counts, result.stdout
        passed.append(sum(counts))
    assert sum(passed) == 5 + 3 + 130
    # 433・433・433・8 の重さを交互に割り当てる(重い分割 2 つと、分割 1 つ + 軽いファイル)
    assert passed == [43 + 44, 43 + 8]

    # チャンクより多くシャードがあると、何も割り当たらないシャードは何も流さずに通る
    result = run("5/5")
    assert result.returncode == 0, result.stdout
    assert "=== 0 chunks" in result.stdout and "!!! FAILED" not in result.stdout

    result = run("3/2")
    assert result.returncode != 0
    assert "GRAPHICA_TEST_SHARD" in result.stdout


def test_chunk_runner_accepts_a_chunk_without_tests(tmp_path):
    """テストの無いファイルだけのチャンク(pytest の rc=5)は失敗にしない。"""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tests_dir / "test_empty.py").write_text("# テストが無いだけ\n", encoding="utf-8")
    result = subprocess.run(
        [_bash(), str(PROJECT_ROOT / "scripts" / "run_tests_chunked.sh")],
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        env=_runner_env(),
    )
    assert result.returncode == 0, result.stdout
    assert "!!! FAILED" not in result.stdout


def test_chunk_runner_shows_failures_that_came_before_a_crash(tmp_path):
    """途中でプロセスごと落ちると pytest は失敗の内容を出さない。落ちた原因の手がかりなので、ランナーが出す。"""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tests_dir / "test_crash.py").write_text(
        "import os\n\n\ndef test_fails_first():\n    assert 'clue' == 'other'\n\n\n"
        "def test_crashes():\n    os._exit(139)\n", encoding="utf-8")
    result = subprocess.run(
        [_bash(), str(PROJECT_ROOT / "scripts" / "run_tests_chunked.sh")],
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        env=_runner_env(),
    )
    assert result.returncode != 0, result.stdout
    assert "test_crash.py::test_fails_first (call)" in result.stdout
    assert "'clue' == 'other'" in result.stdout
    assert "!!! FAILED: test_crash (rc=139)" in result.stdout


def test_chunk_runner_runs_chunks_in_parallel_and_judges_each_one(tmp_path):
    """小さいファイルはまとめ、大きいファイルは分けて並列に流す。終了処理でだけ落ちたチャンクは警告、
    テストの失敗は失敗。空白や括弧を含むテスト ID も 1 つの引数のまま渡る。"""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    # 上の階層の pyproject.toml を拾うと、テスト ID がこのフォルダからの相対にならない
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tests_dir / "test_ok.py").write_text("def test_ok():\n    pass\n", encoding="utf-8")
    # test_export_preview_panel.py と同じく、全件パスのサマリーを出したあとで落ちる
    (tests_dir / "test_crash_at_exit.py").write_text(
        "import atexit, os\natexit.register(os._exit, 139)\n\n\ndef test_ok():\n    pass\n", encoding="utf-8")
    # ウィンドウを作るファイル(重いファイル)として数えられるよう、目印の文字列を入れておく
    (tests_dir / "test_many.py").write_text(
        "import pytest\n\n# PlotterApp(\n\n\n@pytest.mark.parametrize('v', [f'a b ({i})' for i in range(130)])\n"
        "def test_param(v):\n    assert v.startswith('a b (')\n", encoding="utf-8")
    result = subprocess.run(
        [_bash(), str(PROJECT_ROOT / "scripts" / "run_tests_chunked.sh")],
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        env=_runner_env(GRAPHICA_TEST_JOBS="2"),
    )
    assert result.returncode == 0, result.stdout
    assert "2 in parallel" in result.stdout
    # test_crash_at_exit と test_ok は小さいので 1 つのプロセスにまとまる
    assert "!!! WARN: test_crash_at_exit test_ok exited rc=139" in result.stdout
    assert "!!! FAILED" not in result.stdout
    # 重いファイル(130 件 × 重み 10)は、重さが MAX_COST(600)以下になるよう 3 つに分かれる
    assert result.stdout.count("43 passed") == 2 and "44 passed" in result.stdout

    (tests_dir / "test_broken_assert.py").write_text("def test_fails():\n    assert False\n", encoding="utf-8")
    result = subprocess.run(
        [_bash(), str(PROJECT_ROOT / "scripts" / "run_tests_chunked.sh")],
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        env=_runner_env(),
    )
    assert result.returncode != 0, result.stdout
    assert "!!! FAILED" in result.stdout
