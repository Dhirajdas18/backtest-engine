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


class _TopN:
    """Equal weight in the `top_n` eligible stocks with the highest score and a close today,
    re-decided every `rebalance` days; all cash while the score needs more history."""

    need = 1

    def __init__(self, top_n: int, rebalance: int):
        self.top_n, self.rebalance, self.calls = top_n, rebalance, 0

    def score(self, view: View) -> pd.Series:
        raise NotImplementedError

    def __call__(self, view: View) -> dict[str, float] | None:
        self.calls += 1
        if (self.calls - 1) % self.rebalance:
            return None
        if len(view.close) < self.need:
            return {}
        s = self.score(view).where(view.close.iloc[-1].notna())
        if view.in_uni is not None:
            s = s.where(view.in_uni.iloc[-1])
        names = list(s.dropna().nlargest(self.top_n).index)
        return {n: 1 / len(names) for n in names}


class Reversal(_TopN):
    """Buy the biggest losers over the last `lookback` days."""

    def __init__(self, lookback: int, top_n: int, rebalance: int = 5):
        super().__init__(top_n, rebalance)
        self.lookback = lookback
        self.need = lookback + 1

    def score(self, view):
        c = view.close
        return -(c.iloc[-1] / c.iloc[-1 - self.lookback] - 1)


class DeliveryRise(_TopN):
    """Buy the stocks whose `short`-day mean delivery share rose most above its `long`-day mean."""

    def __init__(self, top_n: int, rebalance: int, short: int = 20, long: int = 120):
        super().__init__(top_n, rebalance)
        self.short, self.long, self.need = short, long, long

    def score(self, view):
        d = view.deliv.iloc[-self.long:]
        return d.iloc[-self.short:].mean() - d.mean()


class NearHigh(_TopN):
    """Buy the stocks closest to their highest close of the last `window` days."""

    def __init__(self, top_n: int, rebalance: int, window: int = 252):
        super().__init__(top_n, rebalance)
        self.window, self.need = window, window

    def score(self, view):
        c = view.close.iloc[-self.window:]
        return c.iloc[-1] / c.max()
