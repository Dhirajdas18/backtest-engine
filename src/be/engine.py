"""Day-by-day backtest loop. Each day: fill yesterday's targets at today's open, value the book at
today's close, then show the strategy a View cut at today and take its new targets."""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data import Bars
from .feed import View

Targets = dict[str, float] | None  # weights of NAV; None = hold, {} = all cash


@dataclass
class Result:
    nav: pd.Series
    targets: dict[pd.Timestamp, Targets]
    trades: pd.DataFrame  # date, symbol, shares, price, cost


def _weights(t: dict[str, float], col: dict[str, int], n: int) -> np.ndarray:
    w = np.zeros(n)
    for s, x in t.items():
        if s not in col:
            raise ValueError(f"target for unknown symbol {s}")
        w[col[s]] = x
    if (w < 0).any() or w.sum() > 1 + 1e-9:
        raise ValueError(f"targets must be long-only and sum to at most 1, got {t}")
    return w


def run(
    bars: Bars,
    make_strategy: Callable[[], Callable[[View], Targets]],
    cash: float = 1e6,
    cost_bps: float = 0.0,
    whole_shares: bool = True,
    start=None,
    end=None,
) -> Result:
    idx, cols = bars.close.index, list(bars.close.columns)
    col = {s: j for j, s in enumerate(cols)}
    op, cl = bars.open.to_numpy(float), bars.close.to_numpy(float)
    i0 = 0 if start is None else idx.searchsorted(pd.Timestamp(start))
    i1 = len(idx) if end is None else idx.searchsorted(pd.Timestamp(end), side="right")
    fee = cost_bps / 1e4
    strat = make_strategy()
    shares = np.zeros(len(cols))
    last = np.full(len(cols), np.nan)  # last known close, for valuing a stock with no print
    # a stock past its final print ever (delisted, merged) is cashed out at its last close; one
    # that trades again later (a suspension) stays held and can't be traded meanwhile
    traded = ~np.isnan(cl)
    final = np.where(traded.any(axis=0), len(idx) - 1 - np.argmax(traded[::-1], axis=0), -1)
    pending: np.ndarray | None = None
    navs, targets, trades = [], {}, []

    for i in range(i0, i1):
        gone = (shares != 0) & (final < i)
        for j in np.flatnonzero(gone):
            cash += shares[j] * last[j] * (1 - fee)
            trades.append((idx[i], cols[j], -shares[j], last[j], abs(shares[j]) * last[j] * fee))
            shares[j] = 0
        if pending is not None:
            px = op[i]
            ok = ~np.isnan(px)
            mark = np.where(ok, px, last)
            nav_open = cash + np.nansum(shares * mark)
            want = np.where(ok, pending * nav_open / np.where(ok, px, 1), shares)
            if whole_shares:
                want = np.where(ok, np.floor(want + 1e-9), shares)
            delta = want - shares
            sells, buys = np.minimum(delta, 0), np.maximum(delta, 0)
            cash -= np.sum(sells * px, where=ok) * (1 - fee)  # sells add cash
            spend = np.sum(buys * px, where=ok) * (1 + fee)
            if spend > cash + 1e-9:  # costs or rounding left too little cash: scale buys down
                buys *= cash / spend
                if whole_shares:
                    buys = np.floor(buys)
                spend = np.sum(buys * px, where=ok) * (1 + fee)
            cash -= spend
            delta = sells + buys
            for j in np.flatnonzero(ok & (delta != 0)):
                trades.append((idx[i], cols[j], delta[j], px[j], abs(delta[j]) * px[j] * fee))
            shares = shares + np.where(ok, delta, 0)
            pending = None
        last = np.where(np.isnan(cl[i]), last, cl[i])
        navs.append(cash + np.nansum(np.where(shares != 0, shares * last, 0)))
        t = strat(View(bars, i))
        targets[idx[i]] = t
        if t is not None:
            pending = _weights(t, col, len(cols))

    trades = pd.DataFrame(trades, columns=["date", "symbol", "shares", "price", "cost"])
    return Result(pd.Series(navs, idx[i0:i1], name="nav"), targets, trades)
