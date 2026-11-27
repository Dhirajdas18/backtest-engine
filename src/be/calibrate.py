"""Synthetic strategies with a known true Sharpe, to check the vault forecast is calibrated."""

import numpy as np

from .forecast import forecast

DAYS, YEARS_OBS, YEARS_VAULT, VOL = 252, 12, 2, 0.15


def _shocks(rng, shape, df=4):
    return rng.standard_t(df, shape) / np.sqrt(df / (df - 2))  # fat tails, unit variance


def _sr(r: np.ndarray) -> np.ndarray:
    return r.mean(axis=-1) / r.std(axis=-1, ddof=1) * np.sqrt(DAYS)


def avg_corr(r: np.ndarray) -> float:
    """Average pairwise correlation of the rows' returns (0 for one row)."""
    if len(r) < 2:
        return 0.0
    c = np.corrcoef(r)
    return float(c[~np.eye(len(r), dtype=bool)].mean())


def trial(true_sr, n: int, corr: float, rng, level: float = 0.9) -> dict:
    """Try `n` configs (true yearly Sharpe `true_sr`: one number or one per config) on 12 years,
    keep the best, forecast its 2-year vault, then draw the vault. Returns forecast, naive range
    (no haircut) and the result."""
    sd = VOL / np.sqrt(DAYS)
    mu = np.broadcast_to(np.asarray(true_sr, float), (n,)) * sd * np.sqrt(DAYS) / DAYS
    t = DAYS * YEARS_OBS
    common = _shocks(rng, (1, t))
    obs = mu[:, None] + sd * (np.sqrt(corr) * common + np.sqrt(1 - corr) * _shocks(rng, (n, t)))
    srs = _sr(obs)
    k = int(np.argmax(srs))
    vault = mu[k] + sd * _shocks(rng, DAYS * YEARS_VAULT)
    est = avg_corr(obs)  # estimated from the trials, as it would be in practice
    f = forecast(float(srs[k]), n, YEARS_OBS, YEARS_VAULT, corr=est, level=level)
    naive = forecast(float(srs[k]), 1, YEARS_OBS, YEARS_VAULT, level=level)
    return {"obs": float(srs[k]), "point": f.point, "low": f.low, "high": f.high,
            "naive_low": naive.low, "naive_high": naive.high, "vault": float(_sr(vault)),
            "true": float(np.broadcast_to(np.asarray(true_sr, float), (n,))[k])}
