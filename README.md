# Backtest Engine

[![CI](https://github.com/Dhirajdas18/backtest-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/Dhirajdas18/backtest-engine/actions/workflows/ci.yml)
[![Dashboard](https://github.com/Dhirajdas18/backtest-engine/actions/workflows/pages.yml/badge.svg)](https://dhirajdas18.github.io/backtest-engine/)

An event-driven backtest engine for NSE stocks built so that a backtest is an honest forecast of
unseen data: the strategy only ever sees the past, every try is counted, and the last two years
stay sealed until a strategy is frozen. Findings use a point-in-time universe of the 200
most-traded stocks from a local NSE bhavcopy archive (from 2013), delisted ones included; only
derived results are committed.

**Live engine lab: [dhirajdas18.github.io/backtest-engine](https://dhirajdas18.github.io/backtest-engine/)**,
pick a moving-average rule and compare the engine with the same rule run with one missing shift.

## Features

- [x] Core loop: a data view that can't see past today, next-open fills, a poisoned-future check
- [ ] Execution: Zerodha delivery costs, slippage and a cap on each day's volume, raw prices with splits and dividends
- [ ] Point-in-time universe: delistings and the size of survivorship bias
- [ ] Three zones: development, walk-forward validation and a sealed vault, with every run logged
- [ ] Predicting the vault: a range for unseen Sharpe and return after counting tries, checked on synthetic strategies
- [ ] Strategies on the engine: past repos' strategies reproduced, new ones designed before the vault opens
- [ ] Verdict: each vault opened once, predicted range against what happened

## Findings

### 1. One missing shift turned +17% a year into +56%

<a href="docs/img/core.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/core.png"><img src="docs/img/core.gif" alt="Growth of one rupee for the 200-day moving-average rule in the engine and with one missing shift, and growth a year for 50-, 100- and 200-day rules" width="720"></picture></a>

Each day the engine fills the orders decided at the previous close at today's open, values the book
at today's close, then shows the strategy a view of the data cut at today; asking for a later day
raises an error. The rule holds, in equal weights, every eligible stock (the point-in-time top 200
by turnover) whose adjusted close is above its 50-, 100- or 200-day average, re-decided weekly,
₹1 crore, whole shares, no costs yet. Jan 2013 – Nov 2024; the last 24 months of data are kept
sealed for later. The leaky version is the usual whole-table backtest with the decision traded at
the open of the day whose close made it.

- **The engine matches a whole-table backtest to 0.007%.** Run daily with fractional shares, its
  value stayed within 7.2e-05 of the reference (final 6.5208 vs 6.5203). Before delisted stocks
  were cashed out at their last close, nine dead stocks sat in the book and the gap reached 5.9%.
- **The poisoned-future check found nothing.** With every day after five cut dates scrambled, no
  decision up to a cut changed. With a deliberate bug that shows the strategy tomorrow's bar, the
  same check fails (test suite).
- **The leak is enormous, and worst for the fastest rule.** The 200-day rule made +17.4% a year in
  the engine against +55.5% with the shift missing; the 100-day +15.7% against +83.1%; the 50-day
  +15.4% against +134.4%, with a worst fall of 13% instead of 48%.
- **Before costs, none clearly beat holding everything.** Equal weight in all eligible stocks made
  +14.6% a year; the rules made +15.4% to +17.4% with worse falls (39–48%). Costs come in topic 2.
- **Day-by-day is fast enough.** 2,935 days × 556 stocks took 1.1 s in the engine against 0.01 s
  for the whole table.

## Quick start

```bash
uv sync
BE_LAKE_DIR=/path/to/lake uv run be report core   # topics: core
uv run python scripts/build_site.py                # site/index.html from docs/data
uv run pytest
```

The findings need a local NSE bhavcopy archive with `panel.parquet` (`BE_LAKE_DIR`); it is not
committed. Tests run on synthetic random walks.

## Design

- `src/be/data.py`: `Bars` (open, close, volume, universe as date × symbol tables), synthetic random
  walks, and the lake loader.
- `src/be/feed.py`: `View`, the strategy's window on the data, cut at today; `LookAheadError`.
- `src/be/engine.py`: the day-by-day loop: next-open fills, cash limits, whole shares, a cost in
  basis points, delisted stocks cashed out at their last close.
- `src/be/poison.py`: the poisoned-future check.
- `src/be/vector.py`: whole-table reference backtest (with a `lag` to show the leak), growth and Sharpe.
- `src/be/strategies.py`: the moving-average rule, as an engine strategy and as a whole table.
- `src/be/reports.py`, `plots.py`, `site.py`: report numbers and charts, chart style, the lab page.
- Conventions: decisions at the close, fills at the next open; growth compounded over calendar
  days; the vault (27 Nov 2024 onward) is not read before topic 7.
- Data: NSE daily bhavcopy archive (split- and bonus-adjusted prices, turnover rank), local only.
- Charts: every chart is a PNG plus an animated GIF made by `be report`.

Research only, not investment advice. MIT licence.
