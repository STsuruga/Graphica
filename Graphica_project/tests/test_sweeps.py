"""行の並びを、X が行って帰る所で区切る部品。"""
import numpy as np
import pytest

from graphica.core.sweeps import rising_sweeps

UP = np.linspace(-1, 1, 501)


def _lengths(x):
    return [len(rows) for rows in rising_sweeps(x)]


@pytest.mark.parametrize("x, lengths", [
    (UP, [501]),
    (UP[::-1], [501]),
    (np.random.default_rng(0).permutation(UP), [501]),
    (np.r_[UP, UP[::-1]], [501, 501]),
    (np.r_[UP, UP[-2::-1]], [501, 500]),
    (np.r_[np.linspace(0, -1, 50), UP, np.linspace(1, 0, 50)], [50, 501, 50]),
    (np.r_[UP, UP[::-1], UP, UP[::-1]], [501] * 4),
    (np.r_[UP, UP, UP], [501] * 3),
], ids=["昇順", "降順", "ばらばら", "往復", "折り返しが1点", "途中から始まる往復", "2周", "同じ向きに3回"])
def test_rows_are_split_where_x_turns_back(x, lengths):
    assert _lengths(x) == lengths
    for rows in rising_sweeps(x):
        assert np.all(np.diff(x[rows]) >= 0)
    assert sorted(np.concatenate(rising_sweeps(x))) == list(range(len(x)))


def test_measurement_jitter_is_not_a_turn():
    jitter = np.random.default_rng(0).normal(0, 0.003, 1002)
    assert _lengths(UP + jitter[:501]) == [501]
    assert _lengths(np.r_[UP, UP[::-1]] + jitter) == [501, 501]


def test_few_points_stay_together_and_unreadable_x_is_left_out():
    assert _lengths([1, 2, 3, 1, 2, 3]) == [6]
    assert rising_sweeps([]) == []
    assert [rows.tolist() for rows in rising_sweeps([np.nan, 3, 1, np.inf, 2])] == [[2, 4, 1]]
