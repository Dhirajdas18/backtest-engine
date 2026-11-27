"""Daily bars: synthetic paths for tests, or a local NSE bhavcopy lake (BE_LAKE_DIR/panel.parquet)."""

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass
class Bars:
    """Wide date x symbol frames on one shared index and column set."""

    open: pd.DataFrame
    close: pd.DataFrame
    volume: pd.DataFrame
    in_uni: pd.DataFrame | None = None


def synthetic(n_days: int = 750, n_stocks: int = 20, seed: int = 0) -> Bars:
    """Zero-edge random walks: 18% vol a year, no drift; open = previous close with overnight noise."""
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


def load_lake(lake_dir: str | Path | None = None) -> Bars:
    """Split- and bonus-adjusted open/close, volume and the point-in-time universe flag from the lake."""
    lake_dir = lake_dir or os.environ.get("BE_LAKE_DIR")
    if not lake_dir:
        raise FileNotFoundError("set BE_LAKE_DIR to a bhavcopy lake folder with panel.parquet")
    p = pd.read_parquet(
        Path(lake_dir) / "panel.parquet",
        columns=["date", "symbol", "adj_open", "adj_close", "volume", "in_uni"],
    )
    wide = lambda c: p.pivot_table(index="date", columns="symbol", values=c).sort_index()  # noqa: E731
    close = wide("adj_close")
    fit = lambda df: df.reindex(index=close.index, columns=close.columns)  # noqa: E731
    in_uni = fit(wide("in_uni")).fillna(0).astype(bool)
    return Bars(fit(wide("adj_open")), close, fit(wide("volume")), in_uni)
