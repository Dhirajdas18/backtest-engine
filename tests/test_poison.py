import numpy as np

import be.engine
from be.data import synthetic
from be.engine import run
from be.feed import View
from be.poison import poison_check
from be.strategies import MovingAverage, ma_weights
from be.vector import cagr, vector_backtest

B = synthetic(n_days=500, n_stocks=10, seed=3)


def test_engine_matches_vector_fractional():
    eng = run(B, lambda: MovingAverage(20, rebalance=1), cash=1.0, whole_shares=False).nav
    vec = vector_backtest(B, ma_weights(B, 20), lag=1)
    assert np.allclose(eng.to_numpy(), vec.to_numpy(), rtol=1e-9)


def test_poison_clean_for_ma():
    assert poison_check(B, lambda: MovingAverage(20, rebalance=5)) == []


def test_poison_catches_leaky_view(monkeypatch):
    class Peek(View):  # an engine bug that shows the strategy tomorrow's bar
        def __init__(self, bars, i):
            super().__init__(bars, min(i + 1, len(bars.close) - 1))

    monkeypatch.setattr(be.engine, "View", Peek)
    assert len(poison_check(B, lambda: MovingAverage(20, rebalance=1))) > 0


def test_lag0_inflates():
    b = synthetic(n_days=1500, n_stocks=20, seed=5)
    w = ma_weights(b, 20)
    honest, leaky = cagr(vector_backtest(b, w, lag=1)), cagr(vector_backtest(b, w, lag=0))
    assert leaky > honest + 0.05


def test_poison_clean_on_raw_prices_with_split():
    import pandas as pd

    from be.data import Bars

    f = pd.DataFrame(1.0, B.close.index, B.close.columns)
    f.iloc[:250, 0] = 0.5
    raw = Bars(B.open / f, B.close / f, B.volume, factor=f)
    assert poison_check(raw, lambda: MovingAverage(20, rebalance=1)) == []
