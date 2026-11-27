"""Example strategies. A strategy is a callable taking a View and returning target weights."""

import pandas as pd

from .feed import View


class MovingAverage:
    """Equal weight in every eligible stock whose close is above its `window`-day average;
    all cash when none is. Re-decides every `rebalance` days."""

    def __init__(self, window: int = 200, rebalance: int = 5):
        self.window, self.rebalance, self.calls = window, rebalance, 0

    def __call__(self, view: View) -> dict[str, float] | None:
        self.calls += 1
        if (self.calls - 1) % self.rebalance:
            return None
        recent = view.close.iloc[-self.window :]
        if len(recent) < self.window:
            return {}
        above = recent.iloc[-1] > recent.mean(skipna=False)
        if view.in_uni is not None:
            above &= view.in_uni.iloc[-1]
        names = list(above[above].index)
        return {s: 1 / len(names) for s in names}


def ma_weights(bars, window: int) -> pd.DataFrame:
    """The same rule decided every day, as a whole table (for the vectorised reference)."""
    c = bars.close
    above = (c > c.rolling(window).mean()).astype(float)
    if bars.in_uni is not None:
        above *= bars.in_uni
    return above.div(above.sum(axis=1), axis=0).fillna(0.0)


class EqualWeight:
    """Equal weight in each eligible stock with a close today, re-decided each `rebalance` days."""

    def __init__(self, rebalance: int = 21):
        self.rebalance, self.calls = rebalance, 0

    def __call__(self, view: View) -> dict[str, float] | None:
        self.calls += 1
        if (self.calls - 1) % self.rebalance:
            return None
        ok = view.close.iloc[-1].notna()
        if view.in_uni is not None:
            ok &= view.in_uni.iloc[-1]
        names = list(ok[ok].index)
        return {s: 1 / len(names) for s in names}
