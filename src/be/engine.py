"""Day-by-day backtest loop. Each day: add interest, apply splits, cash out delisted stocks, fill
yesterday's targets at today's open, value the book at today's close, then show the strategy a View
cut at today and take its new targets."""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .costs import CostModel
from .data import Bars
from .feed import View

Targets = dict[str, float] | None  # weights of NAV; None = hold, {} = all cash
FREE = CostModel.free()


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
    costs: CostModel | None = None,
    whole_shares: bool = True,
    cash_rate: float = 0.0,
    min_trade: float = 0.0,
    max_volume: float | None = None,
    delist_value: float = 1.0,
    start=None,
    end=None,
) -> Result:
    """`cash_rate`: yearly interest on idle cash, by calendar days. `min_trade`: skip orders smaller
    than this share of NAV (a full exit always goes through). `max_volume`: buy or sell at most this
    share of a stock's previous-day volume; the rest retries at later opens until new targets.
    `delist_value`: share of the last close received for a stock that never trades again."""
    costs = costs or FREE
    idx, cols = bars.close.index, list(bars.close.columns)
    col = {s: j for j, s in enumerate(cols)}
    op, cl = bars.open.to_numpy(float), bars.close.to_numpy(float)
    vol = bars.volume.to_numpy(float)
    fac = None if bars.factor is None else bars.factor.ffill().to_numpy(float)
    i0 = 0 if start is None else idx.searchsorted(pd.Timestamp(start))
    i1 = len(idx) if end is None else idx.searchsorted(pd.Timestamp(end), side="right")
    buy_rate, slip = costs.buy_cost(1.0), costs.slippage  # buy charges are proportional
    strat = make_strategy()
    shares = np.zeros(len(cols))
    last = np.full(len(cols), np.nan)  # last known close, for valuing a stock with no print
    # a stock past its final print ever (delisted, merged) is cashed out at its last close; one
    # that trades again later (a suspension) stays held and can't be traded meanwhile
    traded = ~np.isnan(cl)
    final = np.where(traded.any(axis=0), len(idx) - 1 - np.argmax(traded[::-1], axis=0), -1)
    pending: np.ndarray | None = None
    navs, targets, trades = [], {}, []

    def sell_cost(n, px):
        return costs.sell_cost(n * px) if n * px > 0 else 0.0  # nothing received, no DP charge

    for i in range(i0, i1):
        if i > i0:
            cash *= (1 + cash_rate) ** ((idx[i] - idx[i - 1]).days / 365)
            if fac is not None:  # split or bonus: factor = adjusted / raw price
                r = fac[i] / fac[i - 1]
                for j in np.flatnonzero((shares != 0) & np.isfinite(r) & (np.abs(r - 1) > 1e-9)):
                    shares[j] *= r[j]
                    last[j] /= r[j]
                    if whole_shares:  # fractional entitlement paid in cash
                        frac = shares[j] - np.floor(shares[j] + 1e-9)
                        cash += max(frac, 0) * last[j]
                        shares[j] -= max(frac, 0)
        for j in np.flatnonzero((shares != 0) & (final < i)):
            px = last[j] * delist_value
            fee = sell_cost(shares[j], px)
            cash += shares[j] * px - fee
            trades.append((idx[i], cols[j], -shares[j], px, fee))
            shares[j] = 0
        if pending is not None:
            px = op[i]
            ok = ~np.isnan(px)
            mark = np.where(ok, px, last)
            nav_open = cash + np.nansum(shares * mark)
            safe = np.where(ok, px, 1)
            want = np.where(ok, pending * nav_open / safe, shares)
            if whole_shares:
                want = np.where(ok, np.floor(want + 1e-9), shares)
            delta = np.where(ok, want - shares, 0)
            delta[(np.abs(delta) * safe < min_trade * nav_open) & (want != 0)] = 0
            clipped = False
            if max_volume is not None:
                cap = max_volume * np.nan_to_num(vol[i - 1]) if i > 0 else np.zeros(len(cols))
                if whole_shares:
                    cap = np.floor(cap)
                clipped = bool((np.abs(delta) > cap + 1e-9).any())
                delta = np.clip(delta, -cap, cap)
            sells, buys = np.minimum(delta, 0), np.maximum(delta, 0)
            sell_px, buy_px = safe * (1 - slip), safe * (1 + slip)
            for j in np.flatnonzero(sells):
                n = -sells[j]
                fee = sell_cost(n, sell_px[j])
                cash += n * sell_px[j] - fee
                trades.append((idx[i], cols[j], -n, sell_px[j], fee))
            spend = np.sum(buys * buy_px) * (1 + buy_rate)
            if spend > cash + 1e-9:  # costs or rounding left too little cash: scale buys down
                buys *= max(cash, 0) / spend
                if whole_shares:
                    buys = np.floor(buys)
            for j in np.flatnonzero(buys):
                fee = buys[j] * buy_px[j] * buy_rate
                cash -= buys[j] * buy_px[j] + fee
                trades.append((idx[i], cols[j], buys[j], buy_px[j], fee))
            shares = shares + sells + buys
            if not clipped:
                pending = None
        last = np.where(np.isnan(cl[i]), last, cl[i])
        navs.append(cash + np.nansum(np.where(shares != 0, shares * last, 0)))
        t = strat(View(bars, i))
        targets[idx[i]] = t
        if t is not None:
            pending = _weights(t, col, len(cols))

    trades = pd.DataFrame(trades, columns=["date", "symbol", "shares", "price", "cost"])
    return Result(pd.Series(navs, idx[i0:i1], name="nav"), targets, trades)
