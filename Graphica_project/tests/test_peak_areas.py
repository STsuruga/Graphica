"""ピークの面積: ノイズ・離れ方・背景を変えても、式で分かる正解に近いこと。"""
import numpy as np
import pytest

from graphica.core.peak_areas import measure_peak_areas

AREA = np.sqrt(2 * np.pi)


def _gauss(x, center, height, sigma=0.5):
    return height * np.exp(-(x - center) ** 2 / (2 * sigma ** 2))


def _measure(x, y, centers):
    """頂点は、それぞれの中心の近くでいちばん高い点。"""
    peaks = [int(np.argmax(np.where(np.abs(x - center) < 0.4, y, -np.inf))) for center in centers]
    return measure_peak_areas(x, y, np.array(peaks))


@pytest.mark.parametrize("length", [5, 20, 100])
@pytest.mark.parametrize("noise", [0, 0.02, 0.1])
def test_the_area_does_not_grow_with_the_measured_range(length, noise):
    x = np.linspace(-length / 2, length / 2, 100 * length + 1)
    y = 100 + _gauss(x, 0, 10) + np.random.default_rng(1).normal(0, noise, len(x))
    result = _measure(x, y, [0])
    np.testing.assert_allclose(result.area, [5 * AREA], rtol=0.02)
    np.testing.assert_allclose(result.centroid, [0], atol=0.01)


@pytest.mark.parametrize("step, noise, tolerance", [(0.02, 0.03, 0.01), (0.02, 0.1, 0.02), (0.1, 0.03, 0.01),
                                                    (0.1, 0.1, 0.06)])
def test_noise_does_not_shift_the_areas(step, noise, tolerance):
    centers, heights = [10, 30, 33, 60, 90], np.array([4, 9, 5, 7, 3])
    x = np.arange(0, 100 + step / 2, step)
    clean = sum(_gauss(x, c, h) for c, h in zip(centers, heights))
    areas = [_measure(x, clean + np.random.default_rng(seed).normal(0, noise, len(x)), centers).area
             for seed in range(30)]
    np.testing.assert_allclose(np.mean(areas, axis=0), heights * 0.5 * AREA, rtol=tolerance)


def test_only_peaks_that_really_overlap_are_marked():
    x = np.linspace(0, 40, 4001)
    y = _gauss(x, 10, 10) + _gauss(x, 12.2, 6) + _gauss(x, 30, 8)
    assert _measure(x, y, [10, 12.2, 30]).overlapped.tolist() == [True, True, False]


def test_long_tails_of_a_neighbour_are_shared_at_the_valley():
    x = np.linspace(0, 100, 10001)
    y = sum(h / (1 + ((x - c) / 0.3) ** 2) for c, h in [(30, 9), (33, 5)])
    np.testing.assert_allclose(_measure(x, y, [30, 33]).area, np.array([9, 5]) * 0.3 * np.pi, rtol=0.05)


def test_peaks_far_apart_on_a_broad_background_keep_their_own_baseline():
    x = np.linspace(0, 100, 10001)
    y = _gauss(x, 50, 5, sigma=20) + _gauss(x, 30, 9) + _gauss(x, 45, 7)
    np.testing.assert_allclose(_measure(x, y, [30, 45]).area[0], 4.5 * AREA, rtol=0.12)


def test_uneven_spacing_and_repeated_x():
    x = np.sort(np.concatenate([np.linspace(0, 10, 2001), np.linspace(4, 6, 500), [5.0, 5.0]]))
    np.testing.assert_allclose(_measure(x, _gauss(x, 5, 3), [5]).area, [1.5 * AREA], rtol=1e-3)
