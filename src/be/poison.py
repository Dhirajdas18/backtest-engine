"""Poisoned-future check: rerun with every bar after a cut day scrambled. A strategy that sees
only the past makes the same decisions up to the cut; any change means the future leaked in."""

import numpy as np
import pandas as pd

from .data import Bars
from .engine import run


def _poison(bars: Bars, cut: int, rng: np.random.Generator) -> Bars:
    n = len(bars.close)
    order = np.r_[np.arange(cut + 1), rng.permutation(np.arange(cut + 1, n))]
    noise = np.r_[np.ones(cut + 1), rng.lognormal(0, 0.2, n - cut - 1)][:, None]

    def mix(df, scale):
        if df is None:
            return None
        a = df.to_numpy()[order]
        return pd.DataFrame(a * noise if scale else a, df.index, df.columns)

    return Bars(mix(bars.open, 1), mix(bars.close, 1), mix(bars.volume, 1), mix(bars.in_uni, 0),
                mix(bars.factor, 0))


def poison_check(bars: Bars, make_strategy, n_cuts: int = 5, seed: int = 0, **run_kw):
    """Cut days (from 20% to 90% through the data) whose decisions changed. [] = no leak found."""
    rng = np.random.default_rng(seed)
    n = len(bars.close)
    cuts = np.sort(rng.choice(np.arange(int(n * 0.2), int(n * 0.9)), n_cuts, replace=False))
    idx = bars.close.index
    base = run(bars, make_strategy, end=idx[cuts[-1]], **run_kw).targets
    leaks = []
    for cut in cuts:
        t = run(_poison(bars, cut, rng), make_strategy, end=idx[cut], **run_kw).targets
        if any(t[d] != base[d] for d in t):
            leaks.append(idx[cut])
    return leaks
