"""`be report <topic>`: each topic's numbers and charts. Every README figure is printed here."""

import json
import os
import time
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from be import plots

START = "2013-01-01"
# the vault (last 24 months of the lake) starts the next day and stays untouched
PRE_VAULT_END = "2024-11-26"
CASH = 1e7
WINDOWS = [50, 100, 200]
DATA = Path("docs/data")


def worst_fall(nav) -> float:
    return float((nav / nav.cummax() - 1).min())


def report_core(out_dir: Path) -> dict:
    """The core loop on NSE stocks (lake top 200 by turnover, point in time), Jan 2013 - Nov 2024:
    the engine against the whole-table reference, speed, the poisoned-future check, and what one
    missing shift does to a moving-average rule."""
    from be.data import load_lake
    from be.engine import run
    from be.poison import poison_check
    from be.strategies import MovingAverage, ma_weights
    from be.vector import cagr, vector_backtest

    full = load_lake()
    b = type(full)(*(getattr(full, f).loc[START:PRE_VAULT_END]
                     for f in ("open", "close", "volume", "in_uni")))
    res = {"data": f"{b.close.index[0]:%d %b %Y} - {b.close.index[-1]:%d %b %Y}, "
                   f"{len(b.close)} days, {b.close.shape[1]} stocks ever in the data, "
                   f"{int(b.in_uni.sum(axis=1).median())} eligible on a typical day"}

    w200 = ma_weights(b, 200)
    t0 = time.perf_counter()
    eng = run(b, lambda: MovingAverage(200, rebalance=1), cash=1.0, whole_shares=False).nav
    t_eng = time.perf_counter() - t0
    t0 = time.perf_counter()
    vec = vector_backtest(b, w200, lag=1)
    t_vec = time.perf_counter() - t0
    gap = (eng / vec - 1).abs()
    res["engine vs whole-table reference (200-day rule, daily, fractional shares)"] = (
        f"largest NAV gap {gap.max():.2e} (relative), final NAV {eng.iloc[-1]:.4f} vs "
        f"{vec.iloc[-1]:.4f}")
    res["speed"] = (f"engine {t_eng:.1f} s, whole-table {t_vec:.2f} s "
                    f"({t_eng / t_vec:.0f}x slower), {len(b.close)} days x "
                    f"{b.close.shape[1]} stocks")

    leaks = poison_check(b, lambda: MovingAverage(200, rebalance=5), n_cuts=5)
    res["poisoned-future check (200-day rule, 5 cut days)"] = (
        "no decision changed" if not leaks else f"leaks on {[f'{d:%Y-%m-%d}' for d in leaks]}")

    curves, rows, stats = {}, {}, {}
    for win in WINDOWS:
        w = ma_weights(b, win)
        honest_eng = run(b, lambda win=win: MovingAverage(win, rebalance=5), cash=CASH).nav
        honest = vector_backtest(b, w, lag=1)
        leaky = vector_backtest(b, w, lag=0)
        rows[win] = (cagr(honest_eng), cagr(honest), cagr(leaky))
        res[f"{win}-day rule"] = (
            f"engine (weekly, whole shares, Rs 1 crore) {cagr(honest_eng):+.1%} a year, "
            f"worst fall {worst_fall(honest_eng):.0%}; whole-table daily {cagr(honest):+.1%}; "
            f"same table with the shift missing {cagr(leaky):+.1%}, "
            f"worst fall {worst_fall(leaky):.0%}")
        curves[win] = {"honest": honest_eng / CASH, "leaky": leaky}
        stats[str(win)] = {"honest": [round(cagr(honest_eng), 4), round(worst_fall(honest_eng), 4)],
                           "leaky": [round(cagr(leaky), 4), round(worst_fall(leaky), 4)]}
    eq = b.close.pct_change(fill_method=None).where(b.in_uni.shift(1, fill_value=False))
    eq_nav = (1 + eq.mean(axis=1).fillna(0)).cumprod()
    res["equal weight in all eligible stocks, daily"] = f"{cagr(eq_nav):+.1%} a year"

    # chart: honest vs leaky NAV (200-day), and CAGR by window
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.4, 1]})
    ax = axes[0]
    c = curves[200]
    for key, lab, col in [("leaky", "shift missing", plots.SERIES[1]),
                          ("honest", "engine", plots.SERIES[0])]:
        ax.plot(c[key].index, c[key], color=col, lw=2)
        plots.label_line_end(ax, c[key].index[-1], c[key].iloc[-1],
                             f"{lab} {c[key].iloc[-1]:.0f}x", col)
    ax.set_xlim(c["honest"].index[0], c["honest"].index[-1] + pd.Timedelta(days=1100))
    ax.set_yscale("log")
    ticks = [1, 10, 100, 1000, 10000]
    ticks = [t for t in ticks if t <= c["leaky"].max() * 1.5]
    ax.set_yticks(ticks, [f"{t:,}x" for t in ticks])
    ax.minorticks_off()
    ax.set_title("200-day rule: one missing shift vs the engine", loc="left")
    ax.set_ylabel("growth of 1 (log scale)")
    ax = axes[1]
    x = np.arange(len(WINDOWS))
    ax.bar(x - 0.2, [rows[w][0] * 100 for w in WINDOWS], 0.38, color=plots.SERIES[0],
           label="engine")
    ax.bar(x + 0.2, [rows[w][2] * 100 for w in WINDOWS], 0.38, color=plots.SERIES[1],
           label="shift missing")
    ax.set_xticks(x, [f"{w}-day" for w in WINDOWS])
    ax.set_ylabel("growth a year (%)")
    ax.set_title("Same rules, growth a year", loc="left")
    ax.legend(frameon=False)
    fig.subplots_adjust(wspace=0.3)
    plots.save(fig, out_dir, "core")

    DATA.mkdir(parents=True, exist_ok=True)
    weekly = {str(win): {k: [round(float(v), 4) for v in s.resample("W-FRI").last()]
                         for k, s in cv.items()} for win, cv in curves.items()}
    dates = [f"{d:%Y-%m-%d}" for d in curves[200]["honest"].resample("W-FRI").last().index]
    (DATA / "core.json").write_text(json.dumps(
        {"dates": dates, "curves": weekly, "stats": stats,
         "poison": "clean" if not leaks else "leak"}))
    return res


# mab/01's own numbers (moving-average-backtest, honesty_steps in src/mab/reports.py), % a year:
# 200-day rule from day 300, Rs 10 lakh, cash at 6.5%; signal close free / next open free / + costs
# and mab's backtest() with rf=0, free, next open (one-off check of the interest convention)
MAB_01_RF0 = {"TCS": 4.012, "ITC": 2.843, "RELIANCE": 9.162}
MAB_01 = {"NIFTY": (8.377, 8.626, 7.139), "RELIANCE": (11.722, 10.995, 9.644),
          "HDFCBANK": (9.437, 8.045, 6.459), "INFY": (8.594, 8.794, 7.470),
          "TCS": (5.416, 6.144, 4.213), "ITC": (5.609, 5.679, 4.097)}
CAPITALS = [1e7, 1e9, 1e10, 1e11]  # Rs 1 crore to Rs 10,000 crore


def _cut(b):
    return type(b)(*(None if getattr(b, f) is None else getattr(b, f).loc[START:PRE_VAULT_END]
                     for f in ("open", "close", "volume", "in_uni", "factor")))


def report_costs(out_dir: Path) -> dict:
    """Execution realism: reproduce mab/01 on its own data, then add raw prices with splits, Zerodha
    costs and slippage, interest on idle cash and a volume cap to the lake's 200-day rule."""
    import pandas as pd

    from be.costs import CostModel
    from be.data import load_lake, load_mab
    from be.engine import run
    from be.strategies import MovingAverage
    from be.vector import cagr

    zer = CostModel()
    res = {}
    # 1. mab/01 on mab's own Yahoo data (a past strategy: reproduction only)
    gaps, gaps0 = [], []
    for sym, pub in MAB_01.items():
        b = load_mab(sym)
        at_close = type(b)(b.close.shift(1).fillna(b.open), b.close, b.volume)
        kw = dict(cash=1e6, whole_shares=False, min_trade=0.001, start=b.close.index[300])
        mine = [cagr(run(x, lambda: MovingAverage(200, 1), costs=c, cash_rate=0.065, **kw).nav)
                for x, c in [(at_close, None), (b, None), (b, zer)]]
        gaps += [abs(m * 100 - p) for m, p in zip(mine, pub, strict=True)]
        res[f"mab/01 {sym}: signal close / next open / + costs"] = (
            " / ".join(f"{m:.2%}" for m in mine) + "; mab printed "
            + " / ".join(f"{p:.2f}%" for p in pub))
        free0 = cagr(run(b, lambda: MovingAverage(200, 1), **kw).nav)
        if sym in MAB_01_RF0:
            gaps0.append(abs(free0 * 100 - MAB_01_RF0[sym]))
    res["mab/01 largest gap"] = (f"{max(gaps):.3f} points a year; with interest off in both "
                                 f"engines {max(gaps0):.3f} (TCS, ITC, RELIANCE)")

    # 2. the lake's 200-day rule, weekly, Rs 1 crore, Jan 2013 - Nov 2024
    adj, raw = _cut(load_lake()), _cut(load_lake(raw=True))
    m = lambda: MovingAverage(200, rebalance=5)  # noqa: E731
    real = dict(costs=zer, min_trade=0.001, cash_rate=0.065)
    steps = [("adjusted prices, free (topic 1)", adj, {}),
             ("raw prices, splits and bonuses", raw, {}),
             ("skip orders under 0.1% of NAV", raw, {"min_trade": 0.001}),
             ("+ Zerodha costs and slippage", raw, {"min_trade": 0.001, "costs": zer}),
             ("+ 6.5% a year on idle cash", raw, real)]
    vals, runs = [], {}
    for name, b, kw in steps:
        r = run(b, m, cash=CASH, **kw)
        runs[name] = r
        vals.append(cagr(r.nav))
        res[f"200-day rule: {name}"] = (f"{cagr(r.nav):+.2%} a year, worst fall "
                                        f"{worst_fall(r.nav):.0%}, {len(r.trades):,} trades")
    r = runs["+ 6.5% a year on idle cash"]
    t = r.trades
    yrs = (r.nav.index[-1] - r.nav.index[0]).days / 365.25
    slip = (t.shares.abs() * t.price * zer.slippage / (1 + zer.slippage * np.sign(t.shares))).sum()
    per_yr = lambda x: x / r.nav.mean() / yrs  # noqa: E731
    res["costs paid, realistic run"] = (
        f"charges {per_yr(t.cost.sum()):.2%} of average NAV a year, slippage {per_yr(slip):.2%}")
    caps = []
    for c in CAPITALS:
        g = cagr(run(raw, m, cash=c, max_volume=0.01, **real).nav)
        caps.append(g)
        res[f"capacity, Rs {c / 1e7:,.0f} crore, at most 1% of daily volume"] = f"{g:+.2%}"

    # 3. dividends the lake leaves out: Yahoo total return minus price return, mab's five stocks
    yahoo, divs = pd.read_parquet(os.environ["BE_MAB_PRICES"]), {}
    for sym in list(MAB_01)[1:]:  # the five stocks (NIFTY is a price index)
        px = yahoo[["close", "adj_close"]].xs(sym, axis=1, level=1).dropna()
        divs[sym] = cagr(px["adj_close"]) - cagr(px["close"])
    res["dividends missed by the lake (Yahoo, 2013-2026)"] = (
        ", ".join(f"{k} {v:.2%}" for k, v in divs.items())
        + f"; average {np.mean(list(divs.values())):.2%} a year")

    # chart: realism steps and capacity
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.4, 1]})
    ax = axes[0]
    labels = ["adjusted,\nfree", "raw +\nsplits", "skip tiny\norders", "+ costs,\nslippage",
              "+ interest\non cash"]
    cols = [plots.MUTED] + [plots.SERIES[0]] * 4
    ax.bar(range(len(vals)), [v * 100 for v in vals], 0.6, color=cols)
    for i, v in enumerate(vals):
        ax.text(i, v * 100 + 0.3, f"{v:.1%}", ha="center", color=plots.TEXT, fontsize=10)
    ax.set_xticks(range(len(vals)), labels)
    ax.set_ylim(0, max(vals) * 100 * 1.18)
    ax.set_ylabel("growth a year (%)")
    ax.set_title("200-day rule, ₹1 crore: each layer of realism", loc="left")
    ax.grid(axis="x", visible=False)
    ax = axes[1]
    x = np.arange(len(CAPITALS))
    ax.bar(x, [g * 100 for g in caps], 0.6, color=plots.SERIES[0])
    for i, g in enumerate(caps):
        ax.text(i, g * 100 + 0.3, f"{g:.1%}", ha="center", color=plots.TEXT, fontsize=10)
    ax.set_xticks(x, ["₹1 cr", "₹100 cr", "₹1,000 cr", "₹10,000 cr"])
    ax.set_ylim(0, max(caps) * 100 * 1.18)
    ax.set_ylabel("growth a year (%)")
    ax.set_title("Bigger money, capped at 1% of daily volume", loc="left")
    ax.grid(axis="x", visible=False)
    fig.subplots_adjust(wspace=0.3)
    plots.save(fig, out_dir, "costs")

    # lab data: realistic engine curves for each rule
    curves, stats = {}, {}
    for win in WINDOWS:
        rule = lambda win=win: MovingAverage(win, rebalance=5)  # noqa: E731
        nav = (runs["+ 6.5% a year on idle cash"].nav if win == 200
               else run(raw, rule, cash=CASH, **real).nav)
        curves[str(win)] = [round(float(v), 4) for v in (nav / CASH).resample("W-FRI").last()]
        stats[str(win)] = [round(cagr(nav), 4), round(worst_fall(nav), 4)]
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "costs.json").write_text(json.dumps({"curves": curves, "stats": stats}))
    return res


REPORTS = {"core": report_core, "costs": report_costs}
