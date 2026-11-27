"""Whole-table backtest: fast, and the reference the engine must match. `lag` is when a decision
made at day t's close starts earning: lag=1 is the next open (honest); lag=0 trades at the open
of the same day whose close made the decision, the one-missing-shift leak."""

import numpy as np
import pandas as pd


def vector_backtest(bars, weights: pd.DataFrame, lag: int = 1) -> pd.Series:
    """NAV at each close, starting at 1, rebalanced to `weights` at every open, no costs."""
    o, c = bars.open, bars.close
    w = weights.shift(lag).fillna(0.0)
    # no open tomorrow (delisted or suspended): the position ends at today's close
    open_to_open = (o.shift(-1).fillna(c) / o - 1).fillna(0.0)
    nav_open = np.cumprod(np.r_[1.0, 1 + (w * open_to_open).sum(axis=1).to_numpy()[:-1]])
    intraday = (w * (c / o - 1).fillna(0.0)).sum(axis=1).to_numpy()
    return pd.Series(nav_open * (1 + intraday), c.index, name="nav")


def cagr(nav: pd.Series) -> float:
    """Growth a year, by calendar days."""
    years = (nav.index[-1] - nav.index[0]).days / 365.25
    return (nav.iloc[-1] / nav.iloc[0]) ** (1 / years) - 1


def sharpe(nav: pd.Series, rf: float = 0.0) -> float:
    """Annualised Sharpe of daily returns above a yearly cash rate, by calendar time."""
    r = nav.pct_change(fill_method=None).dropna()
    per_year = len(r) / ((nav.index[-1] - nav.index[0]).days / 365.25)
    ex = r - rf / per_year
    return float(ex.mean() / ex.std() * np.sqrt(per_year)) if ex.std() > 0 else float("nan")
