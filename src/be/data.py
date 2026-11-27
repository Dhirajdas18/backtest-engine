"""Daily bars: synthetic paths for tests, or a local NSE bhavcopy lake (BE_LAKE_DIR)."""

import os
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import pandas as pd

from .zones import lake_end


@dataclass
class Bars:
    """Wide date x symbol frames on one shared index and column set."""

    open: pd.DataFrame
    close: pd.DataFrame
    volume: pd.DataFrame
    in_uni: pd.DataFrame | None = None
    factor: pd.DataFrame | None = None  # adj / raw price; a change means a split or bonus
    deliv: pd.DataFrame | None = None  # delivery share of volume (%), known after the close

    def map(self, fn) -> "Bars":
        """A copy with fn(name, frame) applied to every field that is set."""
        return Bars(**{f.name: None if (v := getattr(self, f.name)) is None else fn(f.name, v)
                       for f in fields(self)})


def synthetic(n_days: int = 750, n_stocks: int = 20, seed: int = 0) -> Bars:
    """Zero-edge random walks: 18% vol a year, no drift; open = last close + overnight noise."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2010-01-01", periods=n_days)
    cols = [f"S{i:02d}" for i in range(n_stocks)]
    night = rng.normal(0, 0.004, (n_days, n_stocks))
    day = rng.normal(0, 0.18 / np.sqrt(252), (n_days, n_stocks))
    log_close = np.log(100) + np.cumsum(night + day, axis=0)
    close = np.exp(log_close)
    open_ = np.exp(log_close - day)
    vol = rng.integers(10_000, 1_000_000, (n_days, n_stocks)).astype(float)
    f = lambda a: pd.DataFrame(a, idx, cols)  # noqa: E731
    return Bars(f(open_), f(close), f(vol))


def load_lake(lake_dir: str | Path | None = None, raw: bool = False, key=None) -> Bars:
    """Open, close, volume and the point-in-time universe flag. Split/bonus-adjusted prices by
    default; `raw=True` gives traded prices plus `factor` (adjusted / raw), so the engine can apply
    splits and bonuses to a holding. The lake has no dividends. Rows stop at the end of validation
    unless `key` comes from a running `Vault.open`."""
    lake_dir = lake_dir or os.environ.get("BE_LAKE_DIR")
    if not lake_dir:
        raise FileNotFoundError("set BE_LAKE_DIR to a bhavcopy lake folder with panel.parquet")
    o, c = ("open", "close") if raw else ("adj_open", "adj_close")
    cols = ["date", "symbol", o, c, "volume", "in_uni", "deliv_pct"] + (["factor"] if raw else [])
    p = pd.read_parquet(Path(lake_dir) / "panel.parquet", columns=cols,
                        filters=[("date", "<=", lake_end(key))])
    wide = lambda f: p.pivot_table(index="date", columns="symbol", values=f).sort_index()  # noqa: E731
    close = wide(c)
    fit = lambda df: df.reindex(index=close.index, columns=close.columns)  # noqa: E731
    in_uni = fit(wide("in_uni")).fillna(0).astype(bool)
    factor = fit(wide("factor")) if raw else None
    return Bars(fit(wide(o)), close, fit(wide("volume")), in_uni, factor, fit(wide("deliv_pct")))


def load_mab(symbol: str, path: str | Path | None = None) -> Bars:
    """One series from moving-average-backtest's Yahoo table (BE_MAB_PRICES), adjusted as mab does:
    close = Yahoo's dividend- and split-adjusted close, open scaled by the same day's factor."""
    path = path or os.environ.get("BE_MAB_PRICES")
    if not path:
        raise FileNotFoundError("set BE_MAB_PRICES to moving-average-backtest's prices.parquet")
    t = pd.read_parquet(path)
    df = pd.concat({f: t[f][symbol] for f in ("open", "close", "adj_close")}, axis=1).dropna()
    f = lambda s: s.to_frame(symbol)  # noqa: E731
    k = df["adj_close"] / df["close"]
    return Bars(f(df["open"] * k), f(df["adj_close"]), f(df["close"] * 0 + 1e12))
