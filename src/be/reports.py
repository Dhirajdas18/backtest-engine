"""`be report <topic>`: each topic's numbers and charts. Every README figure is printed here."""

import json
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


REPORTS = {"core": report_core}
