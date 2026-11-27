import numpy as np
import pandas as pd
import pytest

from be.data import Bars
from be.engine import run


def bars(opens, closes):
    idx = pd.bdate_range("2020-01-01", periods=len(opens))
    o = pd.DataFrame(opens, idx, ["A", "B"], dtype=float)
    c = pd.DataFrame(closes, idx, ["A", "B"], dtype=float)
    return Bars(o, c, c * 0 + 1e6)


def once(targets):
    """Strategy that sets `targets` on day 0, then holds."""

    def make():
        def strat(view):
            return targets if len(view.close) == 1 else None

        return strat

    return make


B3 = bars([[10, 20], [10, 20], [11, 18]], [[10, 20], [12, 22], [11, 18]])


def test_known_answer_two_stocks():
    r = run(B3, once({"A": 0.5, "B": 0.5}), cash=1000)
    assert list(r.nav) == [1000, 1150, 1000]  # 50 A + 25 B bought at day-1 open
    assert list(r.trades["shares"]) == [50, 25]


def test_cost_bps_charged():
    r = run(B3, once({"A": 0.5, "B": 0.5}), cash=1000, cost_bps=10, whole_shares=False)
    assert r.nav.iloc[1] == pytest.approx(1150 / 1.001)
    assert r.trades["cost"].sum() == pytest.approx(1000 / 1.001 * 0.001)


def test_whole_shares_floor():
    b = bars([[30, 20], [30, 20]], [[30, 20], [30, 20]])
    r = run(b, once({"A": 0.5}), cash=1000)
    assert r.trades["shares"].tolist() == [16]  # 500 / 30 = 16.7


def test_nan_open_skips_order_and_keeps_position():
    b = bars([[10, 20], [10, np.nan], [10, 20]], [[10, 20], [10, 20], [10, 20]])
    r = run(b, once({"A": 0.5, "B": 0.5}), cash=1000)
    assert r.trades["symbol"].tolist() == ["A"]
    assert r.nav.iloc[-1] == 1000


def test_nan_close_uses_last_close():
    b = bars([[10, 20], [10, 20], [10, 20]], [[10, 20], [12, 20], [np.nan, 20]])
    r = run(b, once({"A": 1.0}), cash=1000)
    assert r.nav.iloc[-1] == 1200


def test_none_holds_and_empty_goes_to_cash():
    b = bars([[10, 20], [10, 20], [12, 20], [12, 20]], [[10, 20], [10, 20], [12, 20], [12, 20]])

    def make():
        def strat(view):
            return {0: {"A": 1.0}, 1: None, 2: {}}.get(len(view.close) - 1)

        return strat

    r = run(b, make, cash=1000)
    assert r.trades["shares"].tolist() == [100, -100]  # bought day 1, sold day 3 open
    assert r.nav.iloc[-1] == 1200


def test_bad_targets_raise():
    with pytest.raises(ValueError, match="ZZZ"):
        run(B3, once({"ZZZ": 1.0}))
    with pytest.raises(ValueError, match="long-only"):
        run(B3, once({"A": 0.8, "B": 0.4}))
    with pytest.raises(ValueError, match="long-only"):
        run(B3, once({"A": -0.1}))


def test_delisted_stock_cashed_at_last_close():
    b = bars([[10, 20], [10, 20], [np.nan, 20], [np.nan, 20]],
             [[10, 20], [12, 20], [np.nan, 20], [np.nan, 20]])  # A never trades after day 1
    r = run(b, once({"A": 1.0}), cash=1000)
    assert r.trades["shares"].tolist() == [100, -100]
    assert r.trades["price"].tolist() == [10, 12]
    assert list(r.nav) == [1000, 1200, 1200, 1200]
