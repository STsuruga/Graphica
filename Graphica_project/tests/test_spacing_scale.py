"""余白(margin・padding・spacing)が theme.SPACING_SCALE の段階から選ばれていること。

外すときは、その行に「段階外: 理由」と書く(コードは # の、QSS は /* */ のコメント)。
"""
import ast
import re
from pathlib import Path

import pytest

import graphica
from graphica.gui import theme

GUI_DIR = Path(graphica.__file__).parent / "gui"
SPACING_CALLS = {"setContentsMargins", "setSpacing", "setHorizontalSpacing", "setVerticalSpacing", "addSpacing"}
REASON = re.compile(r"段階外:\s*\S+")

# まだ段階にそろえていない所(次の PR で空にする)
PENDING_FILES = {
    "ai_link/notice.py", "builders/canvas_area.py", "builders/dataset_panel.py", "dialogs/app.py",
    "dialogs/analysis.py", "dialogs/appearance.py", "page_preview.py", "shell/bottom_panel.py",
    "shell/dataset_page.py", "shell/fit_result_view.py", "shell/header.py", "shell/layout_popover.py",
    "shell/plugin_page.py", "shell/rail.py", "shell/settings_popover.py", "shell/side_pages.py",
    "shell/empty_state.py", "shell/removal_notice.py", "widgets/update_stale_notice.py", "shell/start_screen.py", "widgets/cards.py", "widgets/type_tiles.py",
}
# QSS は、右の欄だけ済んでいる
DONE_SELECTORS = re.compile(r"QDockWidget Q(Push|Line|Spin|Double|Combo)|inspector_|property_subsection|segment|sliderValue"
                            r"|primaryButton|lite_more|mathtext_preview")


def _module_numbers(tree):
    """モジュールの先頭で決めた整数の定数。"""
    numbers = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, int):
            numbers.update({target.id: node.value.value for target in node.targets if isinstance(target, ast.Name)})
    return numbers


def _off_scale_calls(source, path="", known=None):
    tree = ast.parse(source)
    lines = source.splitlines()
    numbers = {**(known or {}), **_module_numbers(tree)}
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in SPACING_CALLS):
            continue
        values = [arg.value if isinstance(arg, ast.Constant) else numbers.get(arg.id) if isinstance(arg, ast.Name) else None
                  for arg in node.args]
        bad = [value for value in values if value is not None and value not in theme.SPACING_SCALE]
        if bad and not REASON.search("\n".join(lines[node.lineno - 1:node.end_lineno])):
            found.append(f"{path}:{node.lineno} {node.func.attr} {bad}")
    return found


def _known_numbers():
    known = {}
    for path in GUI_DIR.rglob("*.py"):
        known.update(_module_numbers(ast.parse(path.read_text(encoding="utf-8"))))
    return known


def _off_scale_rules(template):
    found = []
    for selector, body in re.findall(r"([^{}]+)\{\{(.*?)\}\}", template, re.DOTALL):
        name = " ".join(re.sub(r"/\*.*?\*/", "", selector, flags=re.DOTALL).split())
        for line in body.splitlines():
            rule = re.match(r"\s*((?:margin|padding)(?:-\w+)?|spacing)\s*:\s*([^;]+);", line)
            if rule is None or REASON.search(line):
                continue
            values = [abs(int(value)) for value in re.findall(r"-?\d+", rule.group(2))]
            if any(value not in theme.SPACING_SCALE for value in values):
                found.append(f"{name}: {rule.group(0).strip()}")
    return found


def test_the_layouts_use_the_spacing_scale():
    known = _known_numbers()
    found = []
    for path in sorted(GUI_DIR.rglob("*.py")):
        name = path.relative_to(GUI_DIR).as_posix()
        off = _off_scale_calls(path.read_text(encoding="utf-8"), name, known)
        if name in PENDING_FILES:
            assert off, f"{name} はもう済んでいるので PENDING_FILES から外す"
        else:
            found += off
    assert found == []


def test_the_stylesheet_uses_the_spacing_scale():
    found = [rule for rule in _off_scale_rules(theme._FLAT_QSS_TEMPLATE) if DONE_SELECTORS.search(rule.split(": ")[0])]
    assert found == []


@pytest.mark.parametrize("code,count", [
    ("layout.setSpacing(10)", 1), ("layout.setSpacing(8)", 0), ("layout.setSpacing(gap)", 0),
    ("GAP = 9\nlayout.setContentsMargins(0, GAP, 4, 0)", 1),
    ("layout.setSpacing(10)  # 段階外: 欄の左端をそろえる", 0), ("layout.setSpacing(10)  # 段階外:", 1),
])
def test_a_value_off_the_scale_is_found(code, count):
    assert len(_off_scale_calls(code)) == count


def test_a_rule_off_the_scale_is_found():
    template = "QLabel#a {{\n    padding: 5px 8px;\n    margin: -4px 0;\n}}\nQLabel#b {{\n    padding: 5px; /* 段階外: 円に収める */\n}}"
    assert _off_scale_rules(template) == ["QLabel#a: padding: 5px 8px;"]
