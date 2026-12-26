"""描く役との約束(core/render_protocol.py)の、頼みの読み方。"""
import json
import os

import pytest

from graphica.core.render_protocol import BAD_REQUEST, BadRequest, encode, parse_request

HERE = os.path.abspath(os.sep)
PROJECT = os.path.join(HERE, "data", "p1.gra")
PNG = os.path.join(HERE, "data", "r1.png")


def _line(**changes):
    request = {"type": "render", "id": 7, "project": PROJECT, "size_mm": [85, 60], "outputs": {"png": PNG}, **changes}
    return json.dumps({key: value for key, value in request.items() if value is not ...}).encode("utf-8")


def test_a_request_with_only_the_required_items_gets_the_defaults():
    request = parse_request(_line())
    assert (request.id, request.project, request.size_mm, request.outputs) == (7, PROJECT, (85.0, 60.0), (("png", PNG),))
    assert (request.dpi, request.transparent, request.svg_text_as_path, request.crop_outside_frame) == (300, False, False, False)
    assert (request.font_pt, request.font) == (None, None)


def test_outputs_keep_the_written_order_and_unknown_items_are_ignored():
    svg = os.path.join(HERE, "data", "r1.svg")
    request = parse_request(_line(outputs={"svg": svg, "png": PNG}, something_new=[1, 2]))
    assert [fmt for fmt, _target in request.outputs] == ["svg", "png"]


@pytest.mark.parametrize("changes", [
    {"type": "unknown"}, {"project": ...}, {"project": "p1.gra"}, {"project": PNG}, {"project": 3},
    {"size_mm": [85]}, {"size_mm": [85, 0]}, {"size_mm": [85, -1]}, {"size_mm": ["85", 60]}, {"size_mm": [True, 60]},
    {"size_mm": [85, float("nan")]}, {"size_mm": [85, float("inf")]},
    {"dpi": 0}, {"dpi": "300"}, {"transparent": 1}, {"svg_text_as_path": "false"}, {"crop_outside_frame": None},
    {"outputs": {}}, {"outputs": [PNG]}, {"outputs": {"bmp": PNG}}, {"outputs": {"png": "r1.png"}},
    {"outputs": {"png": PNG, "pdf": PNG}}, {"outputs": {"png": PROJECT}},
    {"outputs": {"png": os.path.join(HERE, "data", "other.gra")}},
    {"font_pt": 0}, {"font_pt": "8"}, {"font_pt": 1e6}, {"font": ""}, {"font": 3},
])
def test_a_wrong_request_is_refused_with_its_id(changes):
    with pytest.raises(BadRequest) as error:
        parse_request(_line(**changes))
    assert (error.value.code, error.value.request_id) == (BAD_REQUEST, 7)


@pytest.mark.parametrize("line", [
    b"", b"not json", b"\xff\xfe", b"[1]", pytest.param(b"[" * 100000, id="deep"), _line(id=...), _line(id="7"), _line(id=True), _line(id=1.5),
])
def test_a_line_whose_id_cannot_be_read_is_refused_without_an_id(line):
    with pytest.raises(BadRequest) as error:
        parse_request(line)
    assert error.value.request_id is None


def test_a_message_is_one_line_of_utf8():
    data = encode({"message": "1行目\n2行目"})
    assert data.count(b"\n") == 1 and data.endswith(b"\n")
    assert json.loads(data.decode("utf-8")) == {"message": "1行目\n2行目"}
