import numpy as np
import pandas as pd

from be.data import Bars, synthetic
from be.feed import View
from be.poison import poison_check
from be.strategies import DeliveryRise, NearHigh, Reversal


def hand():
    idx = pd.bdate_range("2020-01-01", periods=6)
    c = pd.DataFrame({"A": [10, 10, 10, 10, 10, 8], "B": [10, 10, 10, 10, 10, 12],
                      "C": [10, 10, 10, 10, 10, 9], "D": [10] * 5 + [np.nan]}, idx, dtype=float)
    d = pd.DataFrame({"A": [30] * 6, "B": [30, 30, 30, 30, 60, 60], "C": [30, 30, 30, 30, 40, 40],
                      "D": [90] * 6}, idx, dtype=float)
    return Bars(c, c, c * 0 + 1e6, deliv=d)


def test_reversal_buys_biggest_losers():
    assert Reversal(lookback=1, top_n=2, rebalance=1)(View(hand(), 5)) == {"A": 0.5, "C": 0.5}


def test_delivery_rise_buys_biggest_rise_with_a_price_today():
    s = DeliveryRise(top_n=2, rebalance=1, short=2, long=6)
    assert s(View(hand(), 5)) == {"B": 0.5, "C": 0.5}  # D has no close today


def test_near_high_buys_closest_to_high():
    assert NearHigh(top_n=1, rebalance=1, window=6)(View(hand(), 5)) == {"B": 1.0}


def test_too_little_history_means_cash():
    assert NearHigh(top_n=1, rebalance=1, window=10)(View(hand(), 5)) == {}


def test_new_strategies_pass_the_poison_check():
    b = synthetic(n_days=400, n_stocks=12, seed=4)
    b.deliv = pd.DataFrame(np.random.default_rng(4).uniform(20, 80, b.close.shape),
                           b.close.index, b.close.columns)
    for make in (lambda: Reversal(5, 4, 5), lambda: DeliveryRise(4, 5, 20, 120),
                 lambda: NearHigh(4, 5, 252)):
        assert poison_check(b, make) == []
