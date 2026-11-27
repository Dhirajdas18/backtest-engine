import numpy as np
import pytest

from be.calibrate import trial
from be.forecast import expected_max, forecast, sharpe_se


def test_expected_max_matches_simulation():
    assert expected_max(1) == 0
    sim = np.random.default_rng(0).standard_normal((20000, 100)).max(axis=1).mean()
    assert expected_max(100) == pytest.approx(sim, rel=0.02)


def test_no_haircut_for_one_try_or_identical_tries():
    for n, corr in [(1, 0.0), (50, 1.0)]:
        f = forecast(0.8, n, 12, 2, corr=corr)
        assert f.haircut == pytest.approx(0) and f.point == pytest.approx(0.8)


def test_range_width_and_haircut_grow_as_expected():
    a, b = forecast(0.8, 10, 12, 2), forecast(0.8, 100, 12, 2)
    assert b.haircut > a.haircut > 0
    sd = np.sqrt(sharpe_se(0.8, 12) ** 2 + sharpe_se(a.point, 2) ** 2)
    assert a.high - a.low == pytest.approx(2 * 1.6449 * sd, rel=1e-3)
    assert forecast(0.8, 10, 12, 2, corr=0.75).haircut == pytest.approx(a.haircut / 2)


def test_return_range_scales_by_vol():
    f = forecast(0.8, 1, 12, 2, vol=0.2)
    assert f.ret_low == pytest.approx(f.low * 0.2) and f.ret_high == pytest.approx(f.high * 0.2)


def test_zero_edge_coverage_near_90():
    rng = np.random.default_rng(1)
    hits = [(lambda t: t["low"] <= t["vault"] <= t["high"])(trial(0.0, 20, 0.0, rng))
            for _ in range(400)]
    assert 0.85 <= np.mean(hits) <= 0.96
