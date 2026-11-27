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


def report_universe(out_dir: Path) -> dict:
    """Survivorship bias on the engine: the 200-day rule and equal weight, realistic costs, on the
    point-in-time top 200, on it without stocks that later stopped trading, and on today's 200
    names; plus what a delisted stock is assumed to be worth."""
    from dataclasses import replace

    from be.costs import CostModel
    from be.data import load_lake
    from be.engine import run
    from be.strategies import EqualWeight, MovingAverage
    from be.vector import cagr

    raw = _cut(load_lake(raw=True))
    c, u = raw.close, raw.in_uni
    alive = c.notna()
    last_px = alive[::-1].idxmax()  # last date with a price, per stock
    ever = u.any()
    gone = ever & (last_px < c.index[-1])
    res = {"stocks": f"{int(ever.sum())} ever in the top 200, {int(gone.sum())} of them stopped "
                     f"trading before {c.index[-1]:%d %b %Y} (mergers, failures, renames)"}
    unis = {"point in time": u, "point in time, later-dead stocks removed": u & ~gone,
            "today's 200 names, whole history": alive & u.iloc[-1]}
    real = dict(cash=CASH, costs=CostModel(), min_trade=0.001, cash_rate=0.065)
    rules = {"200-day rule": lambda: MovingAverage(200, rebalance=5),
             "equal weight": lambda: EqualWeight(rebalance=21)}
    grid, navs = {}, {}
    for un, x in unis.items():
        b = replace(raw, in_uni=x)
        for rn, m in rules.items():
            r = run(b, m, **real)
            grid[un, rn] = cagr(r.nav)
            navs[un, rn] = r.nav
            out = r.trades[r.trades.date > r.trades.symbol.map(last_px)]
            res[f"{rn}, {un}"] = (f"{cagr(r.nav):+.2%} a year, worst fall {worst_fall(r.nav):.0%}"
                                  + (f", {len(out)} delisting cash-outs" if un == "point in time"
                                     else ""))
    for rn in rules:
        res[f"{rn}: survivorship bias"] = (
            f"today's names {(grid[list(unis)[2], rn] - grid['point in time', rn]) * 100:+.2f} "
            f"points a year, later-dead removed "
            f"{(grid[list(unis)[1], rn] - grid['point in time', rn]) * 100:+.2f} points")
    res["200-day rule minus equal weight"] = ", ".join(
        f"{un}: {(grid[un, '200-day rule'] - grid[un, 'equal weight']) * 100:+.2f} points"
        for un in unis)
    for dv in (0.5, 0.0):
        g = [cagr(run(raw, m, delist_value=dv, **real).nav) - grid["point in time", rn]
             for rn, m in rules.items()]
        res[f"delisted stocks worth {dv:.0%} of last close"] = (
            f"200-day rule {g[0] * 100:+.2f} points, equal weight {g[1] * 100:+.2f} points")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.4, 1]})
    ax = axes[0]
    for un, lab, col in [(list(unis)[2], "today's 200 names", plots.SERIES[1]),
                         ("point in time", "point in time", plots.SERIES[0])]:
        n = navs[un, "200-day rule"] / CASH
        ax.plot(n.index, n, color=col, lw=2)
        plots.label_line_end(ax, n.index[-1], n.iloc[-1], f"{lab} {n.iloc[-1]:.1f}x", col)
    ax.set_xlim(c.index[0], c.index[-1] + pd.Timedelta(days=1150))
    ax.set_yscale("log")
    ax.set_yticks([1, 2, 5, 10, 20], ["1x", "2x", "5x", "10x", "20x"])
    ax.minorticks_off()
    ax.set_title("200-day rule, ₹1 crore, after costs: which stock list", loc="left")
    ax.set_ylabel("growth of 1 (log scale)")
    ax = axes[1]
    x = np.arange(len(unis))
    for k, (rn, col) in enumerate([("200-day rule", plots.SERIES[0]),
                                   ("equal weight", plots.MUTED)]):
        ax.bar(x + (k - 0.5) * 0.38, [grid[un, rn] * 100 for un in unis], 0.36, color=col, label=rn)
    ax.set_xticks(x, ["point\nin time", "dead\nremoved", "today's\nnames"])
    ax.set_ylabel("growth a year (%)")
    ax.set_title("Growth a year by stock list", loc="left")
    ax.legend(frameon=False, loc="upper left")
    ax.grid(axis="x", visible=False)
    fig.subplots_adjust(wspace=0.3)
    plots.save(fig, out_dir, "universe")

    curves, stats = {}, {}
    for win in WINDOWS:
        b = replace(raw, in_uni=unis[list(unis)[2]])
        nav = (navs[list(unis)[2], "200-day rule"] if win == 200
               else run(b, lambda win=win: MovingAverage(win, rebalance=5), **real).nav)
        curves[str(win)] = [round(float(v), 4) for v in (nav / CASH).resample("W-FRI").last()]
        stats[str(win)] = [round(cagr(nav), 4), round(worst_fall(nav), 4)]
    (DATA / "universe.json").write_text(json.dumps({"curves": curves, "stats": stats}))
    return res


RUNS = Path("runs")


def report_zones(out_dir: Path) -> dict:
    """Three zones on a 14-config moving-average family (a past strategy: zones demo only, it never
    faces the vault): every config logged and counted, the best on development, then a walk-forward
    pick each validation year using only data before that year."""
    import pandas as pd

    from be.costs import CostModel
    from be.data import load_lake
    from be.engine import run
    from be.strategies import MovingAverage
    from be.vector import cagr, sharpe
    from be.zones import DEV_END, VAL_END, RunLog

    raw = _cut(load_lake(raw=True))
    real = dict(cash=CASH, costs=CostModel(), min_trade=0.001, cash_rate=0.065)
    log = RunLog(RUNS / "log.jsonl")
    configs = [{"window": w, "rebalance": r} for w in (20, 50, 100, 150, 200, 250, 300)
               for r in (5, 21)]
    folds = list(zip(pd.date_range(DEV_END, VAL_END, freq=pd.DateOffset(years=1))[:-1],
                     pd.date_range(DEV_END, VAL_END, freq=pd.DateOffset(years=1))[1:], strict=True))
    navs, dev_s, val_s = {}, {}, {}
    for cfg in configs:
        nav = run(raw, lambda cfg=cfg: MovingAverage(**cfg), **real).nav
        key = f"{cfg['window']}d/{'weekly' if cfg['rebalance'] == 5 else 'monthly'}"
        navs[key] = nav
        dev, val = nav.loc[:DEV_END], nav.loc[DEV_END:]
        dev_s[key], val_s[key] = sharpe(dev, 0.065), sharpe(val, 0.065)
        log.record("moving-average", cfg, "dev", {"sharpe_above_cash": round(dev_s[key], 4),
                                                  "cagr": round(cagr(dev), 4)})
        log.record("moving-average", cfg, "val", {"sharpe_above_cash": round(val_s[key], 4),
                                                  "cagr": round(cagr(val), 4)})
    best = max(dev_s, key=dev_s.get)
    res = {"zones": f"development {START} - {DEV_END}, validation to {VAL_END} "
                    f"({len(folds)} yearly folds), vault after that (not loaded)",
           "trials logged for moving-average": f"{log.trials('moving-average')} distinct configs "
                                               f"({RUNS / 'log.jsonl'})",
           "best on development": f"{best}, Sharpe above cash {dev_s[best]:.2f}",
           "same config on validation": f"Sharpe above cash {val_s[best]:.2f}"}
    rets, picks = [], []
    for a, b in folds:
        pick = max(navs, key=lambda k: sharpe(navs[k].loc[:a], 0.065))
        picks.append(f"{b:%Y}: {pick}")
        r = navs[pick].pct_change(fill_method=None)
        rets.append(r[(r.index > a) & (r.index <= b)])
    wf = (1 + pd.concat(rets)).cumprod()
    wf = pd.concat([pd.Series([1.0], [navs[best].loc[:DEV_END].index[-1]]), wf])
    res["walk-forward picks (best on all data before each fold)"] = ", ".join(picks)
    res["walk-forward on validation"] = (f"Sharpe above cash {sharpe(wf, 0.065):.2f}, "
                                         f"{cagr(wf):+.2%} a year")
    med = float(np.median(list(val_s.values())))
    res["validation Sharpe across all 14 configs"] = (f"median {med:.2f}, range "
                                                      f"{min(val_s.values()):.2f} to "
                                                      f"{max(val_s.values()):.2f}")
    from be.strategies import EqualWeight

    eq = run(raw, lambda: EqualWeight(rebalance=21), **real).nav
    eq_d, eq_v = sharpe(eq.loc[:DEV_END], 0.065), sharpe(eq.loc[DEV_END:], 0.065)
    log.record("equal-weight", {"rebalance": 21}, "val", {"sharpe_above_cash": round(eq_v, 4)})
    better = sum(val_s[k] > dev_s[k] for k in val_s)
    res["equal weight, same costs"] = (
        f"Sharpe above cash {eq_d:.2f} on development, {eq_v:.2f} on validation; configs better "
        f"on validation than development: {better} of 14")
    rk = pd.Series(dev_s).rank().corr(pd.Series(val_s).rank())
    res["rank correlation, development vs validation Sharpe"] = f"{rk:.2f}"

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.1, 1]})
    ax = axes[0]
    ax.scatter(list(dev_s.values()), list(val_s.values()), s=40, color=plots.SERIES[0], zorder=3)
    ax.scatter([dev_s[best]], [val_s[best]], s=90, color=plots.SERIES[1], zorder=4)
    ax.annotate(f"best on development ({best})", (dev_s[best], val_s[best]),
                xytext=(0, -60), textcoords="offset points", ha="center", color=plots.TEXT_2,
                arrowprops={"arrowstyle": "-", "color": plots.MUTED},
                fontsize=9)
    lo = min(min(dev_s.values()), min(val_s.values())) - 0.1
    hi = max(max(dev_s.values()), max(val_s.values())) + 0.1
    ax.plot([lo, hi], [lo, hi], color=plots.MUTED, lw=1, ls="--")
    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_xlabel("Sharpe above cash, development (2013-2020)")
    ax.set_ylabel("Sharpe above cash, validation (2020-2024)")
    ax.set_title("14 configs: development vs validation", loc="left")
    ax = axes[1]
    bars = [("best config\n2013-20", dev_s[best], plots.MUTED),
            ("best config\n2020-24", val_s[best], plots.SERIES[0]),
            ("median config\n2020-24", med, plots.SERIES[0]),
            ("equal weight\n2020-24", eq_v, plots.MUTED)]
    ax.bar(range(4), [v for _, v, _ in bars], 0.6, color=[c for *_, c in bars])
    for i, (_, v, _) in enumerate(bars):
        ax.text(i, v + 0.02, f"{v:.2f}", ha="center", color=plots.TEXT, fontsize=10)
    ax.set_xticks(range(4), [n for n, *_ in bars], fontsize=9)
    ax.set_ylabel("Sharpe above cash")
    ax.set_title("Sharpe above cash", loc="left")
    ax.grid(axis="x", visible=False)
    fig.subplots_adjust(wspace=0.3)
    plots.save(fig, out_dir, "zones")
    return res


def report_forecast(out_dir: Path) -> dict:
    """Calibration of the vault forecast on synthetic strategies with a known true Sharpe, then the
    forecast for topic 4's moving-average family (a demo: that family never opens a vault)."""
    import pandas as pd

    from be.calibrate import avg_corr, trial
    from be.costs import CostModel
    from be.data import load_lake
    from be.engine import run
    from be.forecast import forecast
    from be.strategies import MovingAverage
    from be.vector import sharpe
    from be.zones import RunLog

    rng = np.random.default_rng(0)
    runs_each = 1000
    scen = [(sr, n, c) for sr in (0.0, 0.5, 1.0) for n in (1, 10, 100) for c in (0.0, 0.7)]
    scen += [("0.5 ± 0.3", n, 0.0) for n in (10, 100)]
    rows, res = [], {}
    for sr, n, c in scen:
        out = [trial(rng.normal(0.5, 0.3, n) if isinstance(sr, str) else sr, n, c, rng)
               for _ in range(runs_each)]
        d = pd.DataFrame(out)
        row = {"edge": sr, "n": n, "corr": c,
               "cover": float(((d.low <= d.vault) & (d.vault <= d.high)).mean()),
               "naive_cover": float(((d.naive_low <= d.vault) & (d.vault <= d.naive_high)).mean()),
               "err": float((d.vault - d.point).mean()),
               "naive_err": float((d.vault - d.obs).mean())}
        rows.append(row)
        res[f"true Sharpe {sr}, {n} configs, correlation {c}"] = (
            f"90% range held {row['cover']:.1%} (naive {row['naive_cover']:.1%}); vault minus "
            f"forecast {row['err']:+.2f} (naive {row['naive_err']:+.2f})")
    t = pd.DataFrame(rows)
    res["over all scenarios"] = (f"coverage {t.cover.min():.1%} to {t.cover.max():.1%}, error "
                                 f"{t.err.min():+.2f} to {t.err.max():+.2f}; naive error "
                                 f"{t.naive_err.min():+.2f} to {t.naive_err.max():+.2f} "
                                 f"({runs_each} runs each, fat-tailed daily returns, 12 years "
                                 "observed, 2-year vault)")

    # the topic-4 family: forecast only
    raw = _cut(load_lake(raw=True))
    real = dict(cash=CASH, costs=CostModel(), min_trade=0.001, cash_rate=0.065)
    navs = {(w, r): run(raw, lambda w=w, r=r: MovingAverage(w, rebalance=r), **real).nav
            for w in (20, 50, 100, 150, 200, 250, 300) for r in (5, 21)}
    srs = {k: sharpe(v, 0.065) for k, v in navs.items()}
    best = max(srs, key=srs.get)
    rets = np.array([v.pct_change(fill_method=None).fillna(0).to_numpy() for v in navs.values()])
    rho = avg_corr(rets)
    nb = navs[best]
    years = (nb.index[-1] - nb.index[0]).days / 365.25
    vol = float(nb.pct_change(fill_method=None).std() * np.sqrt(len(nb) / years))
    n = RunLog(RUNS / "log.jsonl").trials("moving-average")
    f = forecast(srs[best], n, years, 2, corr=rho, vol=vol)
    res["moving-average family, best on all pre-vault data"] = (
        f"{best[0]}-day, {'weekly' if best[1] == 5 else 'monthly'}: Sharpe above cash "
        f"{srs[best]:.2f} over {years:.1f} years, {n} trials, average correlation {rho:.2f}")
    res["its vault forecast (not opened)"] = (
        f"Sharpe {f.point:.2f} after a {f.haircut:.2f} haircut, 90% range {f.low:.2f} to "
        f"{f.high:.2f}; return above cash {f.ret_low:+.1%} to {f.ret_high:+.1%} a year")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    labs = [f"{r['n']}" for r in rows if r["edge"] == 0.0 and r["corr"] == 0.0]
    for ax, key, nkey, ttl, ylab in [
            (axes[0], "err", "naive_err", "Vault minus forecast, true edge 0",
             "Sharpe points (0 = right on average)"),
            (axes[1], "cover", "naive_cover", "How often the 90% range held, true edge 0",
             "share of runs")]:
        sel = [r for r in rows if r["edge"] == 0.0 and r["corr"] == 0.0]
        x = np.arange(len(sel))
        ax.bar(x - 0.2, [r[nkey] for r in sel], 0.38, color=plots.MUTED, label="no haircut")
        ax.bar(x + 0.2, [r[key] for r in sel], 0.38, color=plots.SERIES[0], label="with haircut")
        ax.set_xticks(x, [f"{lab} config{'s' if lab != '1' else ''} tried" for lab in labs])
        ax.set_title(ttl, loc="left")
        ax.set_ylabel(ylab)
        ax.grid(axis="x", visible=False)
        ax.axhline(0.9 if key == "cover" else 0, color=plots.TEXT, lw=1, ls="--")
    axes[1].set_ylim(0, 1.0)
    axes[0].legend(frameon=False, loc="lower left")
    fig.subplots_adjust(wspace=0.3)
    plots.save(fig, out_dir, "forecast")

    DATA.mkdir(parents=True, exist_ok=True)
    from be.forecast import expected_max

    (DATA / "forecast.json").write_text(json.dumps(
        {"calibration": rows, "emax": {str(k): round(expected_max(k), 6) for k in (1, 10, 100)}},
        default=str))
    return res


REPORTS = {"core": report_core, "costs": report_costs, "universe": report_universe,
           "zones": report_zones, "forecast": report_forecast}
