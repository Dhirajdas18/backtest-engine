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
- [x] Execution: Zerodha delivery costs, slippage and a cap on each day's volume, raw prices with splits and bonuses
- [x] Point-in-time universe: delistings and the size of survivorship bias
- [x] Three zones: development, walk-forward validation and a sealed vault, with every run logged
- [x] Predicting the vault: a range for unseen Sharpe and return after counting tries, checked on synthetic strategies
- [x] Strategies on the engine: past repos' strategies reproduced, new ones designed before the vault opens
- [x] Verdict: each vault opened once, predicted range against what happened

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
  value stayed within 7.2e-05 of the reference (final 6.5208 vs 6.5203).
- **The poisoned-future check found nothing.** With every day after five cut dates scrambled, no
  decision up to a cut changed. With a deliberate bug that shows the strategy tomorrow's bar, the
  same check fails (test suite).
- **The leak is enormous, and worst for the fastest rule.** The 200-day rule made +17.4% a year in
  the engine against +55.5% with the shift missing; the 100-day +15.7% against +83.1%; the 50-day
  +15.4% against +134.4%, with a worst fall of 13% instead of 48%.
- **Before costs, none clearly beat holding everything.** Equal weight in all eligible stocks made
  +14.6% a year; the rules made +15.4% to +17.4% with worse falls (39–48%). Costs: finding 2.
- **Day-by-day is fast enough.** 2,935 days × 556 stocks took 1.1 s in the engine against 0.01 s
  for the whole table.

### 2. Costs took 1.8 points a year off the 200-day rule, and the engine reproduces mab to 0.03

<a href="docs/img/costs.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/costs.png"><img src="docs/img/costs.gif" alt="Growth a year of the 200-day rule as each layer of realism is added, and at four sizes of capital with a 1% volume cap" width="720"></picture></a>

The engine now pays Zerodha delivery charges (STT, stamp duty, exchange and SEBI fees, GST, ₹15.34
DP charge per stock per sell day) and fills 0.05% worse than the open on each side. It trades raw
prices in whole shares, applies splits and bonuses to the holding (a bonus fraction is paid in
cash), skips orders under 0.1% of NAV, can earn interest on idle cash, and can cap each order at a
share of the stock's previous-day volume. The strategy sees prices adjusted for splits up to today
only. Same 200-day rule as finding 1, weekly, ₹1 crore, Jan 2013 – Nov 2024.

- **The engine reproduces moving-average-backtest's first finding.** On mab's own Yahoo data, the
  200-day rule on NIFTY and five large caps came within 0.030 points a year of mab's numbers at
  every stage (signal close, next open, after costs), e.g. NIFTY 8.38% / 8.63% / 7.16% against
  8.38% / 8.63% / 7.14%. With interest switched off in both, the gap is 0.000 on the three series checked
  (TCS, ITC, RELIANCE), so the rest matches the one convention that differs: mab adds 6.5%/252
  a trading day where this engine compounds by calendar days.
- **Raw prices with splits change nothing, as they should.** With fractional shares the raw run
  matched the adjusted run to 4e-15; with whole shares +17.43% against +17.40%.
- **Costs and slippage took 1.75 points a year.** +17.37% before, +15.62% after; charges came to
  1.01% of NAV a year and slippage to 0.42%. Skipping orders under 0.1% of NAV cut trades from
  70,200 to 25,205 and cost 0.06 points. 6.5% on idle cash gave back 0.72: +16.34% after all.
- **The rule holds up to about ₹100 crore.** Capped at 1% of a stock's daily volume it made
  +16.33% at ₹1 crore, +16.62% at ₹100 crore, +15.59% at ₹1,000 crore and +12.92% at ₹10,000 crore.
- **The lake has no dividends, so every result here is short by them.** On mab's five stocks Yahoo's
  total return beat price return by 0.83% (RELIANCE) to 3.31% (ITC) a year, 2.11% on average
  (Jan 2013 – Nov 2024).
  Rules that hold stocks less of the time miss less of it.

### 3. Backtesting on today's 200 names added 9 points a year

<a href="docs/img/universe.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/universe.png"><img src="docs/img/universe.gif" alt="Growth of one rupee for the 200-day rule on the point-in-time top 200 and on today's 200 names, and growth a year by stock list for the rule and equal weight" width="720"></picture></a>

The same 200-day rule as finding 2, and equal weight in every eligible stock rebalanced monthly,
both with Zerodha costs, slippage and 6.5% on idle cash, ₹1 crore, Jan 2013 – Nov 2024. Three stock
lists: the top 200 by turnover at each date (point in time); the same without the stocks that
later stopped trading; and the 200 names in the top 200 on the last day, allowed over the whole
history whenever they had a price, which is what backtesting today's index members does.

- **Today's names inflated the rule by 9.23 points a year** (+25.57% against +16.34%), and equal
  weight by 8.05 (+23.10% against +15.05%). ₹1 grew to 15.0 instead of 6.1. By construction,
  today's list holds only stocks that ended in the top 200.
- **Dropping the dead alone did much less:** +0.23 points for the rule, +0.73 for equal weight. 506
  stocks were in the top 200 at some point; 64 stopped trading before the end; the list includes mergers
  such as HDFC, failures such as DHFL and JETAIRWAYS, and symbol changes such as CASTROL. The lake
  can't tell these apart.
- **What a dead stock is worth matters less than which stocks you allow.** Cashed out at its last
  close (13 times for the rule), the rule made +16.34%. Assuming half that value cost 0.61 points
  a year; assuming nothing, 1.24. For equal weight, 0.35 and 0.77.
- **The rule still beat equal weight on every stock list,** by 0.8–2.5 points a year, before any
  test of whether that gap is real. That test comes with the zones and trial counting.

### 4. The vault is shut by code, and validation was a boom, not a test of the pick

<a href="docs/img/zones.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/zones.png"><img src="docs/img/zones.gif" alt="Sharpe above cash on development against validation for 14 moving-average configs, and Sharpe of the best config, the median config and equal weight" width="720"></picture></a>

The data now has three zones: development (Jan 2013 – Nov 2020), validation (Nov 2020 – Nov 2024, four
yearly walk-forward folds) and the vault (Nov 2024 – Nov 2026). Loading the lake stops at the end of
validation unless the call carries a key that only `Vault.open` hands out, and only while it runs.
A strategy must be frozen (its config hashed and written to `runs/vault.json`) before its vault opens;
it opens once, and a failed opening still counts. Every run goes to `runs/log.jsonl`; a trial is a
distinct config, so reruns don't add trials. The demo below uses the moving-average rule, a past
strategy that never faces the vault: 14 configs (20- to 300-day, weekly or monthly), realistic costs
as in finding 2, Sharpe above 6.5% cash.

- **14 trials logged.** The best on development was the 250-day rule, monthly: Sharpe 0.39.
- **The same config made 1.03 on validation, and so did the walk-forward,** which picked 250-day
  monthly in all four folds using only data before each fold.
- **That jump is the period, not the pick.** All 14 configs did better on validation than on
  development; the median made 0.98 and equal weight 0.99 (0.28 on development). Development and
  validation ranks agreed only loosely (rank correlation 0.44).
- **So a good validation score says little on its own.** It has to be judged against the market
  over the same dates and against the number of tries. Turning that into a forecast for the vault
  is the next step.

### 5. The forecast holds 9 times in 10, but two years of vault can't tell much

<a href="docs/img/forecast.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/forecast.png"><img src="docs/img/forecast.gif" alt="Average vault minus forecast and how often the 90% range held, with and without the haircut for tries, on synthetic zero-edge strategies" width="720"></picture></a>

The forecast for a strategy's vault takes the best config's Sharpe above cash before the vault and
subtracts what luck alone would add when picking the best of N tries: the expected best of N
normal draws times the Sharpe's sampling error, shrunk by √(1 − ρ) for tries whose returns move
together (ρ, their average correlation, estimated from the tries). The 90% range adds the sampling
error of the estimate and of a 2-year vault. Return above cash is that range times volatility. It was
checked on synthetic strategies with a known true Sharpe (0, 0.5 or 1), fat-tailed daily returns,
12 years before a 2-year vault, 1, 10 or 100 configs, correlation 0 or 0.7, 1,000 runs each.

- **The range held 88.7–93.6% of the time in every scenario,** and the forecast missed by at most
  0.05 on average whenever the tries shared one true edge.
- **Without the haircut, the best of 100 looked 0.75 Sharpe better than it was** (0.43 for the
  best of 10), and its range held only 74–79% of the time with independent tries.
- **When the tries truly differ, the haircut is cautious:** with edges spread 0.5 ± 0.3, the vault
  beat the forecast by 0.17 (10 configs) and 0.28 (100), while the range still held 89.5–89.7%.
- **It is less sure when the market changes.** Outside its own assumptions: with volatility
  clustering (GARCH) the range still held 91.7% (true Sharpe 0.5, 10 configs); when the true edge
  shifted by a random ±0.5 Sharpe between the past and the vault, it held only 84.6% (10 configs)
  and 83.9% (100). The synthetic test assumes independent days and a fixed edge, so it checks the
  arithmetic more than the market.
- **Two years is short.** Topic 4's best moving-average config scored 0.61 over 11.9 years; with 14
  tries at an average correlation of 0.97 the haircut is only 0.09, and its vault forecast is a
  Sharpe of 0.52 with a 90% range of −0.74 to 1.78, or −13.1% to +31.5% a year above cash. That
  family never opens a vault (it is a past strategy); the new strategies in topic 6 will.
- **Try it:** the lab has a synthetic vault you can open as many times as you like.

### 6. Momentum reproduced to 0.01 point; three new strategies frozen before the vault

<a href="docs/img/strategies.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/strategies.png"><img src="docs/img/strategies.gif" alt="Growth of one rupee for the three frozen strategies and equal weight, 2014 to 2024, and each strategy's vault forecast with its 90% range" width="720"></picture></a>

**Reproduction.** momentum-after-costs' top-20 portfolio (its finding 4) was run by its own code and
replayed on the engine, both on the lake cut at the end of validation, so no vault row was read
(`scripts/mo_dump.py`). With mo's conventions (fill at the signal close, its charges, fractional
shares, ₹10 lakh) the engine made 30.46% a year before costs against mo's 30.46%, and 28.57% after
against 28.56%, Jan 2014 – Nov 2024. moving-average-backtest was reproduced in finding 2. A
low-volatility strategy and the reference model's signal were not: no earlier repo published a
low-volatility strategy result, and the reference model saves its portfolio values but not its daily targets.

**New strategies.** Three rules never run as strategies in earlier repos, each a small grid of
configs, all logged. Not unseen ideas: momentum-after-costs saw the one-month reversal signal fail
(its finding 1), and the reference model uses delivery share and one-month return among its inputs,
over data that includes the vault years. The rules: short-term reversal (buy the 20 or 40 biggest losers over 5, 10 or 21 days, weekly; 6
configs), delivery rise (buy the 20 or 40 stocks whose 20-day delivery share rose most above its
120-day mean, weekly or monthly; 4) and 52-week high (buy the 20 or 40 closest to their 252-day high,
weekly or monthly; 4). Top 200 point in time, raw prices, Zerodha costs, slippage, 6.5% on cash,
₹1 crore, scored from July 2014. Each rule's config with the best Sharpe above cash on all pre-vault
data is frozen in `runs/vault.json` (it was also the best on development in all three), whatever it
showed.

- **52-week high:** 40 stocks, monthly. Sharpe 0.56 (0.40 development, 0.81 validation), +16.10% a
  year, worst fall 40%. Vault forecast 0.47, 90% range −0.80 to 1.74.
- **Delivery rise:** 20 stocks, monthly. Sharpe 0.48 (0.19, 0.97), +14.77% a year, worst fall 44%.
  Forecast 0.40, range −0.87 to 1.68.
- **Short-term reversal:** 40 losers over 21 days, weekly. Sharpe −0.07 (−0.21, 0.23), +2.18% a year,
  worst fall 63%. Forecast −0.16, range −1.43 to 1.11.
- **Equal weight, same costs:** Sharpe 0.41 (0.09, 0.99), +13.25% a year. Whether the two winners'
  edge over it is real is not tested here; the vault will show whether their forecasts hold.

### 7. All three vaults landed inside their ranges, in a flat market where none beat equal weight

<a href="docs/img/verdict.png"><picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/img/verdict.png"><img src="docs/img/verdict.gif" alt="Growth of one rupee in the vault for the three strategies and equal weight, and each strategy's forecast range against its vault Sharpe" width="720"></picture></a>

The verdict code was committed before any vault was opened. Each frozen strategy's vault (27 Nov
2024 – 26 Nov 2026) was then opened once through `Vault.open`, running the strategy from 2013 so
its signals had their history and scoring only the vault days. The openings and results are in
`runs/vault.json`; the forecasts are the ones committed before the openings (`runs/forecasts.json`,
from commit 5d1a019), and the engine, strategy and cost code was unchanged between the freeze and
the opening. Same costs and settings as when frozen; equal weight on the same days for
comparison, with a paired test (Jobson-Korkie with Memmel's correction, and a t-test of the daily
differences).

- **All three results fell inside their 90% ranges.** 52-week high: Sharpe above cash −0.14 against
  a forecast of 0.47; delivery rise 0.11 against 0.40; short-term reversal −0.03 against −0.16.
  Return above cash was inside its range for all three too (−2.2%, +2.3% and −0.5% a year).
- **The vault was a flat market.** Equal weight made a Sharpe of 0.07 (+6.4% a year, about cash).
  The strategies made +2.9% (52-week high), +7.1% (delivery rise) and +3.6% (reversal) a year,
  with worst falls of 19–23%.
- **None beat equal weight by more than luck, before or in the vault.** In the vault the Sharpe gaps
  were −0.21 (z −0.69), +0.04 (z +0.15) and −0.11 (z −0.40). Before it, 52-week high led by 0.15
  (z +1.18) and delivery rise by 0.06 (z +0.49); reversal trailed by 0.49 (z −4.25).
- **Three on one shared vault is a small check, not a calibration.** The results move together
  (all three were held to the same two years), so "3 of 3 inside" says the ranges were not too
  narrow this time. Finding 5's synthetic test supports the ranges when the edge holds still; if it
  shifts between past and vault, they are too narrow (84–85% instead of 90%). Two of
  the three came in below their forecasts, and the ranges were wide enough (about ±1.3 Sharpe)
  that only a large miss could have shown up.

## Quick start

```bash
uv sync
BE_LAKE_DIR=/path/to/lake uv run be report core   # topics: core, costs, universe, zones, forecast, strategies, verdict
uv run python scripts/build_site.py                # site/index.html from docs/data
uv run pytest
```

The findings need a local NSE bhavcopy archive with `panel.parquet` (`BE_LAKE_DIR`); it is not
committed. `be report costs` also needs moving-average-backtest's `data/prices.parquet`
(`BE_MAB_PRICES`); `be report strategies` needs the output folder of `scripts/mo_dump.py`
(`BE_MO_DUMP`). Tests run on synthetic random walks.

## Design

- `src/be/data.py`: `Bars` (open, close, volume, universe, split factor, delivery share as date ×
  symbol tables), synthetic random walks, the lake loader (stops at the end of validation without a
  vault key) and mab's Yahoo table.
- `src/be/feed.py`: `View`, the strategy's window on the data, cut at today, prices adjusted for
  splits up to today only; `LookAheadError`.
- `src/be/engine.py`: the day-by-day loop: next-open fills, Zerodha charges and slippage, whole
  shares, cash limits, interest on cash, skipped tiny orders, a volume cap, splits and bonuses,
  delisted stocks cashed out at a share of their last close.
- `src/be/costs.py`: the Zerodha delivery cost model, in rupees per order.
- `src/be/poison.py`: the poisoned-future check. `src/be/vector.py`: whole-table reference, growth,
  Sharpe.
- `src/be/strategies.py`: moving average, equal weight, short-term reversal, delivery rise, 52-week
  high.
- `src/be/zones.py`: zone dates, the run log and the vault (freeze, open once).
- `src/be/forecast.py`, `calibrate.py`: the vault forecast, the paired Sharpe test, synthetic
  strategies for calibration.
- `src/be/reports.py`, `plots.py`, `site.py`: report numbers and charts, chart style, the lab page.
  `scripts/mo_dump.py`: momentum-after-costs' own backtest on a lake copy cut before the vault.
- Conventions: decisions at the close, fills at the next open; growth compounded over calendar days;
  the lake's vault rows (27 Nov 2024 onward) were not read before topic 7. Two reference sets do
  reach into those years: moving-average-backtest's Yahoo prices for its reproduction (finding 2), a
  past strategy only, and NSE's corporate-action list copied by `scripts/mo_dump.py`.
- Known limits, left as they were when the vaults opened so the results stay comparable: an order
  for a stock with no opening price is dropped until the next rebalance, not carried; on a split day
  the volume cap uses the pre-split volume; a sale worth less than the ₹15.34 DP charge can leave
  cash slightly negative; the Sharpe-gap test annualises by 252 days and `sharpe` subtracts cash as a
  simple rate (about 0.2 points a year stricter than compounding); finding 1's equal-weight benchmark
  skips returns across price gaps.
- Data: NSE daily bhavcopy archive (raw and adjusted prices, turnover rank, delivery share), local
  only.
- Charts: every chart is a PNG plus an animated GIF made by `be report`.

Research only, not investment advice. MIT licence.
