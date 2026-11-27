import numpy as np
import pandas as pd
import pytest

from be.costs import CostModel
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


STT_ONLY = CostModel(0, 0.001, 0, 0, 0, 0, 0, 0)  # 0.1% each side, nothing else


def test_proportional_cost_charged():
    r = run(B3, once({"A": 0.5, "B": 0.5}), cash=1000, costs=STT_ONLY, whole_shares=False)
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


def plan(*days):
    """Strategy that returns days[k] on day k (None once the list runs out)."""

    def make():
        def strat(view):
            k = len(view.close) - 1
            return days[k] if k < len(days) else None

        return strat

    return make


def test_slippage_costs_and_dp_known_answer():
    c = CostModel(0, 0.001, 0, 0, 0, 0, dp_charge=5, slippage=0.01)
    b = bars([[10, 20], [10, 20], [12, 20]], [[10, 20], [12, 20], [12, 20]])
    r = run(b, plan({"A": 1.0}, {}), cash=1000, costs=c, whole_shares=False)
    n = 1000 / (10.1 * 1.001)  # buy fills 1% above the open; cost scales the buy to fit cash
    assert r.trades["shares"].iloc[0] == pytest.approx(n)
    assert r.nav.iloc[2] == pytest.approx(n * 11.88 * 0.999 - 5)


def test_dp_charged_once_per_stock_per_sell_day():
    c = CostModel(0, 0, 0, 0, 0, 0, dp_charge=5, slippage=0)
    b = bars([[10, 20]] * 3, [[10, 20]] * 3)
    r = run(b, plan({"A": 0.5, "B": 0.5}, {}), cash=1000, costs=c, whole_shares=False)
    assert r.trades["cost"].tolist() == [0, 0, 5, 5]
    assert r.nav.iloc[2] == pytest.approx(990)


def test_buy_never_leaves_cash_negative():
    c = CostModel(0, 0.01, 0, 0, 0, 0, 0, slippage=0.05)
    b = bars([[7, 3]] * 3, [[7, 3]] * 3)
    r = run(b, plan({"A": 0.6, "B": 0.4}), cash=1000, costs=c)
    spent = (r.trades["shares"] * r.trades["price"] + r.trades["cost"]).sum()
    assert 0 <= 1000 - spent < 15


def test_cash_interest_by_calendar_days():
    idx = pd.bdate_range("2020-01-02", periods=3)  # Thu, Fri, Mon
    f = lambda: pd.DataFrame(10.0, idx, ["A", "B"])  # noqa: E731
    r = run(Bars(f(), f(), f()), plan({}), cash=1000, cash_rate=0.065)
    assert r.nav.tolist() == pytest.approx([1000, 1000 * 1.065 ** (1 / 365),
                                            1000 * 1.065 ** (4 / 365)])


def test_min_trade_skips_dust_but_not_full_exit():
    b = bars([[10, 20], [10, 20], [11, 20], [11, 20]], [[10, 20], [11, 20], [11, 20], [11, 20]])
    r = run(b, plan({"A": 0.5}, {"A": 0.5}, {}), cash=1000, whole_shares=False, min_trade=0.05)
    # day 2 drift trade (sell ~2.4% of NAV) is dust and skipped; day 3 exit sells everything
    assert r.trades["shares"].tolist() == pytest.approx([50, -50])


def test_volume_cap_spreads_a_big_order():
    b = bars([[10, 20]] * 4, [[10, 20]] * 4)
    b.volume.loc[:] = 1000.0
    r = run(b, plan({"A": 1.0}), cash=1e6, max_volume=0.1)
    assert r.trades["shares"].tolist() == [100, 100, 100]  # 10% of yesterday's volume a day


def test_split_doubles_shares_and_keeps_nav():
    b = bars([[100, 20], [100, 20], [50, 20], [50, 20]], [[100, 20], [100, 20], [50, 20], [55, 20]])
    b.factor = pd.DataFrame([[0.5, 1], [0.5, 1], [1, 1], [1, 1]], b.close.index, ["A", "B"])
    r = run(b, plan({"A": 1.0}), cash=1000)
    assert r.nav.tolist() == pytest.approx([1000, 1000, 1000, 1100])
    assert r.trades["shares"].tolist() == [10]


def test_bonus_fraction_paid_in_cash():
    b = bars([[100, 20], [100, 20], [100 / 1.5, 20]], [[100, 20], [100, 20], [100 / 1.5, 20]])
    b.factor = pd.DataFrame([[2 / 3, 1], [2 / 3, 1], [1, 1]], b.close.index, ["A", "B"])
    r = run(b, plan({"A": 0.7}), cash=1000)  # 7 shares, 3:2 bonus = 10.5 -> 10 + cash
    assert r.nav.tolist() == pytest.approx([1000, 1000, 1000])


def test_raw_prices_with_split_match_adjusted():
    from be.data import synthetic
    from be.strategies import MovingAverage

    adj = synthetic(n_days=300, n_stocks=4, seed=1)
    f = pd.DataFrame(1.0, adj.close.index, adj.close.columns)
    f.iloc[:150, 0] = 0.5  # S00 split 2:1 on day 150: raw prices before it are twice the adjusted
    raw = Bars(adj.open / f, adj.close / f, adj.volume, factor=f)
    m = lambda: MovingAverage(20, rebalance=1)  # noqa: E731
    a = run(adj, m, whole_shares=False).nav
    r = run(raw, m, whole_shares=False).nav
    assert np.allclose(a.to_numpy(), r.to_numpy(), rtol=1e-9)


def test_delist_value_scales_cash_out():
    b = bars([[10, 20], [10, 20], [np.nan, 20], [np.nan, 20]],
             [[10, 20], [12, 20], [np.nan, 20], [np.nan, 20]])
    r = run(b, once({"A": 1.0}), cash=1000, delist_value=0.5)
    assert r.trades["price"].tolist() == [10, 6]
    assert list(r.nav) == [1000, 1200, 600, 600]


def test_total_loss_delisting_pays_no_charges():
    b = bars([[10, 20], [10, 20], [np.nan, 20]], [[10, 20], [12, 20], [np.nan, 20]])
    r = run(b, once({"A": 1.0}), cash=1000, costs=CostModel(dp_charge=15.34), delist_value=0.0)
    assert 0 <= r.nav.iloc[-1] < 15  # only the cash left after the buy
    assert r.trades["cost"].iloc[-1] == 0


def test_equal_weight_holds_every_eligible_stock_with_a_price():
    from be.strategies import EqualWeight

    b = bars([[10, 20]] * 3, [[10, np.nan], [10, 20], [10, 20]])
    s = EqualWeight(rebalance=1)
    from be.feed import View
    assert s(View(b, 0)) == {"A": 1.0}
    assert s(View(b, 1)) == {"A": 0.5, "B": 0.5}
