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
    b = _cut(full)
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
    return b.map(lambda _, df: df.loc[START:PRE_VAULT_END])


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
    a_f = run(adj, m, cash=CASH, whole_shares=False).nav
    r_f = run(raw, m, cash=CASH, whole_shares=False).nav
    res["raw prices with splits vs adjusted prices, fractional shares"] = (
        f"largest NAV gap {(r_f / a_f - 1).abs().max():.1e} (relative)")
    res["costs paid, realistic run"] = (
        f"charges {per_yr(t.cost.sum()):.2%} of average NAV a year, slippage {per_yr(slip):.2%}")
    caps = []
    for c in CAPITALS:
        g = cagr(run(raw, m, cash=c, max_volume=0.01, **real).nav)
        caps.append(g)
        res[f"capacity, Rs {c / 1e7:,.0f} crore, at most 1% of daily volume"] = f"{g:+.2%}"

    # 3. dividends the lake leaves out: Yahoo total return minus price return, mab's five stocks
    yahoo = pd.read_parquet(os.environ["BE_MAB_PRICES"]).loc[START:PRE_VAULT_END]  # no vault years
    divs = {}
    for sym in list(MAB_01)[1:]:  # the five stocks (NIFTY is a price index)
        px = yahoo[["close", "adj_close"]].xs(sym, axis=1, level=1).dropna()
        divs[sym] = cagr(px["adj_close"]) - cagr(px["close"])
    res["dividends missed by the lake (Yahoo, Jan 2013 - Nov 2024)"] = (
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
                     f"trading before {c.index[-1]:%d %b %Y}",
           "the stocks that stopped trading": ", ".join(sorted(gone[gone].index))}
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
    hard = [(0.5, 10, 0.0, {"garch": True}), (0.5, 10, 0.0, {"drift": 0.5}),
            (0.5, 100, 0.0, {"drift": 0.5})]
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
    for sr, n, c, opt in hard:  # outside the forecast's own assumptions
        d = pd.DataFrame([trial(sr, n, c, rng, **opt) for _ in range(runs_each)])
        name = ("volatility clustering (GARCH)" if "garch" in opt
                else "edge shifts by ±0.5 in the vault")
        res[f"harder: {name}, true Sharpe {sr}, {n} configs"] = (
            f"90% range held {((d.low <= d.vault) & (d.vault <= d.high)).mean():.1%}; vault minus "
            f"forecast {(d.vault - d.point).mean():+.2f}")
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


MO_COSTS = dict(exchange=0.0000322, dp_charge=16.0, slippage=0.0005)  # mo's charges (mo/04)
SCORE_FROM = "2014-07-01"  # every new strategy has its history by then (top 200 starts 2014)
SETTINGS = {"universe": "lake top 200 by turnover, point in time", "prices": "raw, splits applied",
            "costs": "Zerodha delivery Nov 2026 + 5 bp slippage", "cash": 1e7, "cash_rate": 0.065,
            "min_trade": 0.001, "whole_shares": True}


def _families():
    from be.strategies import DeliveryRise, NearHigh, Reversal

    return {
        "short-term reversal": (Reversal, [{"lookback": lb, "top_n": n, "rebalance": 5}
                                           for lb in (5, 10, 21) for n in (20, 40)]),
        "delivery rise": (DeliveryRise, [{"top_n": n, "rebalance": r, "short": 20, "long": 120}
                                         for n in (20, 40) for r in (5, 21)]),
        "52-week high": (NearHigh, [{"top_n": n, "rebalance": r, "window": 252}
                                    for n in (20, 40) for r in (5, 21)]),
    }


def report_strategies(out_dir: Path) -> dict:
    """(a) mo's momentum replayed on the engine (mab: topic 2). (b) three new strategies: every
    config logged, best on development, validation next to equal weight, then the config with the
    best Sharpe on all pre-vault data is frozen for the vault, with its forecast."""
    import pandas as pd

    from be.calibrate import avg_corr
    from be.costs import CostModel
    from be.data import Bars, load_lake
    from be.engine import run
    from be.forecast import forecast
    from be.strategies import EqualWeight
    from be.vector import cagr, sharpe
    from be.zones import DEV_END, RunLog, Vault, config_hash

    res = {}
    # (a) mo/04 on the engine, both on the lake cut at the end of validation
    d = Path(os.environ["BE_MO_DUMP"])
    mo = json.loads((d / "mo.json").read_text())
    m = pd.read_parquet(d / "monthly.parquet")
    picks = {pd.Timestamp(k): v for k, v in mo["holdings"].items()}
    mb = Bars(m.shift(1), m, m * 0 + 1e12)  # fill at the signal close, as mo does
    replay = lambda: (lambda v: {s: 1 / len(picks[v.today]) for s in picks[v.today]}  # noqa: E731
                      if v.today in picks else None)
    g = [cagr(run(mb, replay, cash=1e6, costs=c, whole_shares=False, start=mo["start"]).nav)
         for c in (None, CostModel(**MO_COSTS))]
    res["mo/04 top-20 momentum, engine vs mo's own code"] = (
        f"{mo['start'][:7]} to {mo['end'][:7]}: gross {g[0]:.2%} vs {mo['gross']:.2%}, after costs "
        f"{g[1]:.2%} vs {mo['net']:.2%}")

    # (b) new strategies
    raw = _cut(load_lake(raw=True))
    real = dict(cash=SETTINGS["cash"], costs=CostModel(), min_trade=SETTINGS["min_trade"],
                cash_rate=SETTINGS["cash_rate"])
    log, vault = RunLog(RUNS / "log.jsonl"), Vault(RUNS / "vault.json")
    sh = lambda nav: sharpe(nav, 0.065)  # noqa: E731
    eq = run(raw, lambda: EqualWeight(21), **real).nav.loc[SCORE_FROM:]
    res["equal weight, monthly"] = (f"Sharpe above cash {sh(eq.loc[:DEV_END]):.2f} development, "
                                    f"{sh(eq.loc[DEV_END:]):.2f} validation, {sh(eq):.2f} all; "
                                    f"{cagr(eq):+.2%} a year")
    out, curves = {}, {}
    for fam, (cls, grid) in _families().items():
        navs = {}
        for cfg in grid:
            nav = run(raw, lambda cfg=cfg, cls=cls: cls(**cfg), **real).nav.loc[SCORE_FROM:]
            k = config_hash(fam, cfg)
            navs[k] = (cfg, nav)
            for zone, part in (("dev", nav.loc[:DEV_END]), ("val", nav.loc[DEV_END:])):
                log.record(fam, cfg | SETTINGS, zone, {"sharpe_above_cash": round(sh(part), 4),
                                                       "cagr": round(cagr(part), 4)})
        dev_best = max(navs, key=lambda k: sh(navs[k][1].loc[:DEV_END]))
        best = max(navs, key=lambda k: sh(navs[k][1]))
        cfg, nav = navs[best]
        rets = np.array([v.pct_change(fill_method=None).fillna(0).to_numpy()
                         for _, v in navs.values()])
        yrs = (nav.index[-1] - nav.index[0]).days / 365.25
        vol = float(nav.pct_change(fill_method=None).std() * np.sqrt(len(nav) / yrs))
        n = log.trials(fam)
        f = forecast(sh(nav), n, yrs, 2, corr=avg_corr(rets), vol=vol)
        dc, dn = navs[dev_best]
        res[f"{fam}: best on development"] = (
            f"{dc}: Sharpe {sh(dn.loc[:DEV_END]):.2f} development, {sh(dn.loc[DEV_END:]):.2f} "
            f"validation")
        res[f"{fam}: frozen config (best on all pre-vault data)"] = (
            f"{cfg}: Sharpe above cash {sh(nav):.2f}, {cagr(nav):+.2%} a year, worst fall "
            f"{worst_fall(nav):.0%}; {n} trials, correlation {avg_corr(rets):.2f}")
        res[f"{fam}: vault forecast"] = (
            f"Sharpe {f.point:.2f} (haircut {f.haircut:.2f}), 90% range {f.low:.2f} to "
            f"{f.high:.2f}; return above cash {f.ret_low:+.1%} to {f.ret_high:+.1%} a year")
        params = {"strategy": cls.__name__, **cfg, **SETTINGS}
        if fam in vault.entries:
            if vault.entries[fam]["hash"] != config_hash(fam, params):
                raise RuntimeError(f"{fam} is frozen with a different config")
        else:
            vault.freeze(fam, params, forecast={"point": f.point, "low": f.low, "high": f.high,
                                                "ret_low": f.ret_low, "ret_high": f.ret_high})
        out[fam] = {"params": params, "forecast": {"point": f.point, "low": f.low, "high": f.high,
                                                   "ret_low": f.ret_low, "ret_high": f.ret_high,
                                                   "haircut": f.haircut},
                    "sharpe_pre_vault": sh(nav), "trials": n}
        curves[fam] = nav / nav.iloc[0]
    res["frozen"] = f"{', '.join(out)} in {RUNS / 'vault.json'}"

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.4, 1]})
    ax = axes[0]
    for (fam, c), col in zip(curves.items(), plots.SERIES, strict=False):
        ax.plot(c.index, c, color=col, lw=2)
        plots.label_line_end(ax, c.index[-1], c.iloc[-1], f"{fam} {c.iloc[-1]:.1f}x", col)
    e1 = eq / eq.iloc[0]
    ax.plot(e1.index, e1, color=plots.MUTED, lw=1.5)
    plots.label_line_end(ax, e1.index[-1], e1.iloc[-1] * 0.9, f"equal weight {e1.iloc[-1]:.1f}x",
                         plots.MUTED)  # nudged down: it ends close to delivery rise
    ax.axvline(pd.Timestamp(DEV_END), color=plots.TEXT_2, lw=1, ls="--")
    ax.set_xlim(e1.index[0], e1.index[-1] + pd.Timedelta(days=1250))
    ax.set_yscale("log")
    ax.set_yticks([1, 2, 5], ["1x", "2x", "5x"])
    ax.minorticks_off()
    ax.set_title("Frozen configs, 2014-2024 (dashed: validation)", loc="left")
    ax.set_ylabel("growth of 1 (log scale)")
    ax = axes[1]
    fams = list(out)
    for i, fam in enumerate(fams):
        fc = out[fam]["forecast"]
        ax.plot([fc["low"], fc["high"]], [i, i], color=plots.SERIES[i], lw=6, solid_capstyle="butt")
        ax.plot([fc["point"]], [i], "o", color=plots.TEXT, ms=6)
        ax.text(fc["high"] + 0.05, i, f"{fc['point']:.2f}", va="center", color=plots.TEXT,
                fontsize=10)
    ax.axvline(0, color=plots.MUTED, lw=1)
    ax.set_yticks(range(len(fams)), fams)
    ax.set_ylim(-0.6, len(fams) - 0.4)
    ax.invert_yaxis()
    ax.set_xlabel("vault Sharpe above cash: forecast and 90% range")
    ax.set_title("What each vault should show", loc="left")
    ax.grid(axis="y", visible=False)
    fig.subplots_adjust(wspace=0.45)
    plots.save(fig, out_dir, "strategies")
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "strategies.json").write_text(json.dumps(out, default=str))
    return res


def _excess(nav):
    r = nav.pct_change(fill_method=None).dropna()
    days = nav.index.to_series().diff().dt.days.loc[r.index]
    return r - (1.065 ** (days / 365) - 1)


def measure(bars, params: dict, start, end) -> dict:
    """Rebuild a frozen strategy from its params, run it from the first day (signals need history)
    and score [start, end] against equal weight on the same dates."""
    import inspect

    import pandas as pd

    import be.strategies as strategies
    from be.costs import CostModel
    from be.engine import run
    from be.forecast import sharpe_diff
    from be.strategies import EqualWeight
    from be.vector import cagr, sharpe

    cls = getattr(strategies, params["strategy"])
    cfg = {k: params[k] for k in inspect.signature(cls).parameters if k in params}
    kw = dict(cash=params["cash"], costs=CostModel(), min_trade=params["min_trade"],
              cash_rate=params["cash_rate"], whole_shares=params["whole_shares"])
    out = {}
    for name, make in (("strategy", lambda: cls(**cfg)), ("equal weight", lambda: EqualWeight(21))):
        nav = run(bars, make, **kw).nav
        prev = nav.loc[:pd.Timestamp(start) - pd.Timedelta(days=1)]
        part = pd.concat([prev.iloc[-1:], nav.loc[start:end]])  # from the close before start
        ex = _excess(part)
        yrs = (part.index[-1] - part.index[0]).days / 365.25
        out[name] = {"sharpe": sharpe(part, 0.065),
                     "excess_return": float(ex.mean() * len(ex) / yrs),
                     "cagr": float(cagr(part)), "worst_fall": worst_fall(part), "years": yrs,
                     "weekly": [round(float(v), 4) for v in
                                (part / part.iloc[0]).resample("W-FRI").last()],
                     "ex": ex}
    out["paired"] = sharpe_diff(out["strategy"]["ex"], out["equal weight"]["ex"])
    for k in ("strategy", "equal weight"):
        out[k].pop("ex")
    return out


VAULT_START = "2024-11-27"


def _verdict_outputs(results: dict, fcs: dict, pre: dict, out_dir: Path) -> dict:
    """Printed lines, chart and lab data from vault results (also used on a dry run)."""
    res, rows = {}, {}
    for fam, r in results.items():
        f, s_, e = fcs[fam], r["strategy"], r["equal weight"]
        inside = f["low"] <= s_["sharpe"] <= f["high"]
        rin = f["ret_low"] <= s_["excess_return"] <= f["ret_high"]
        p = r["paired"]
        rows[fam] = {"forecast": f, "actual": s_["sharpe"], "inside": inside,
                     "ret": s_["excess_return"], "ret_inside": rin, "ew": e["sharpe"],
                     "weekly": s_["weekly"], "ew_weekly": e["weekly"], "paired": p,
                     "pre_paired": pre[fam]}
        res[f"{fam}: vault"] = (
            f"Sharpe above cash {s_['sharpe']:.2f} against forecast {f['point']:.2f} (90% range "
            f"{f['low']:.2f} to {f['high']:.2f}: {'inside' if inside else 'outside'}); return "
            f"above cash {s_['excess_return']:+.1%} a year (range {f['ret_low']:+.1%} to "
            f"{f['ret_high']:+.1%}: {'inside' if rin else 'outside'}); {s_['cagr']:+.1%} a year, "
            f"worst fall {s_['worst_fall']:.0%}")
        res[f"{fam}: against equal weight"] = (
            f"vault: Sharpe {s_['sharpe']:.2f} vs {e['sharpe']:.2f}, gap {p['sr_gap']:+.2f}, z "
            f"{p['z']:+.2f}, mean-difference t {p['t_mean']:+.2f}, correlation {p['corr']:.2f}; "
            f"before the vault: gap {pre[fam]['sr_gap']:+.2f}, z {pre[fam]['z']:+.2f}")
    n_in = sum(r["inside"] for r in rows.values())
    e0 = next(iter(results.values()))["equal weight"]
    res["equal weight in the vault"] = (f"Sharpe above cash {e0['sharpe']:.2f}, {e0['cagr']:+.1%} "
                                        f"a year, worst fall {e0['worst_fall']:.0%}")
    res["inside the 90% range"] = (f"{n_in} of {len(rows)} (one shared 2-year vault: the results "
                                   "are correlated, so this is a small-sample check, not a "
                                   "calibration test)")

    order = [f for f in _families() if f in rows]  # same order and colours as finding 6
    color = {f: plots.SERIES[i] for i, f in enumerate(_families())}
    rows = {f: rows[f] for f in order}
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axes[0]
    ew = next(iter(rows.values()))["ew_weekly"]
    lines = [(f, r["weekly"], color[f]) for f, r in rows.items()] + [
        ("equal weight", ew, plots.MUTED)]
    for _, y, col in lines:
        ax.plot(range(len(y)), y, color=col, lw=2 if col != plots.MUTED else 1.5)
    ends = sorted(lines, key=lambda x: x[1][-1])
    ys = [ends[0][1][-1]]
    for _, y, _ in ends[1:]:  # keep end labels at least 0.025 apart
        ys.append(max(y[-1], ys[-1] + 0.025))
    for (f, y, col), yl in zip(ends, ys, strict=True):
        plots.label_line_end(ax, len(y) - 1, yl, f"{f} {y[-1]:.2f}x", col)
    ax.set_xlim(0, len(ew) * 1.45)
    marks = ((0, "start"), (52, "1 year"), (104, "2 years"))
    ticks = [(t, lab) for t, lab in marks if t < len(ew)]
    ax.set_xticks([t for t, _ in ticks], [lab for _, lab in ticks])
    ax.set_title("The vault: growth of 1 after costs", loc="left")
    ax.set_ylabel("growth of 1")
    ax = axes[1]
    for i, r in enumerate(rows.values()):
        f = r["forecast"]
        col = color[order[i]]
        ax.plot([f["low"], f["high"]], [i, i], color=col, lw=6, solid_capstyle="butt", alpha=0.45)
        ax.plot([f["point"]], [i], "|", color=plots.TEXT, ms=14, mew=2)
        ax.plot([r["actual"]], [i], "o", color=col, ms=9, mec=plots.TEXT)
        ax.text(max(f["high"], r["actual"]) + 0.08, i, f"{r['actual']:.2f}", va="center",
                color=plots.TEXT, fontsize=10)
    ax.axvline(0, color=plots.MUTED, lw=1)
    ax.set_yticks(range(len(rows)), list(rows))
    ax.set_ylim(-0.6, len(rows) - 0.4)
    ax.invert_yaxis()
    ax.set_xlabel("Sharpe above cash: range and forecast (bar, tick) vs vault (dot)")
    ax.set_title("Forecast against the vault", loc="left")
    ax.grid(axis="y", visible=False)
    fig.subplots_adjust(wspace=0.45)
    plots.save(fig, out_dir, "verdict")
    return res, rows


def report_verdict(out_dir: Path) -> dict:
    """Open each frozen strategy's vault once (2024-11-27 to 2026-11-26) and compare it with its
    forecast and with equal weight. An opened vault is never reopened: results come from
    runs/vault.json."""
    from be.data import load_lake
    from be.zones import VAULT_END, Vault

    vault = Vault(RUNS / "vault.json")
    # forecasts as committed before the openings (runs/forecasts.json), never the rewritable
    # docs/data/strategies.json
    fcs = json.loads((RUNS / "forecasts.json").read_text())["forecasts"]
    raw = load_lake(raw=True)  # stops at the end of validation
    pre = {fam: measure(raw, e["params"], SCORE_FROM, PRE_VAULT_END)["paired"]
           for fam, e in vault.entries.items()}

    def opening(params):
        def fn(key):
            bars = load_lake(raw=True, key=key)
            if f"{bars.close.index[-1]:%Y-%m-%d}" != VAULT_END:
                raise RuntimeError(f"lake ends {bars.close.index[-1]:%Y-%m-%d}, not {VAULT_END}")
            return measure(bars, params, VAULT_START, VAULT_END)
        return fn

    results = {}
    for fam, e in vault.entries.items():
        if "opened_at" not in e:
            vault.open(fam, e["params"], opening(e["params"]))
        results[fam] = vault.entries[fam]["result"]
    res, rows = _verdict_outputs(results, fcs, pre, out_dir)
    res["opened"] = ", ".join(f"{k} at {v['opened_at']}" for k, v in vault.entries.items())
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "verdict.json").write_text(json.dumps(rows, default=str))
    return res


REPORTS = {"core": report_core, "costs": report_costs, "universe": report_universe,
           "zones": report_zones, "forecast": report_forecast,
           "strategies": report_strategies, "verdict": report_verdict}
