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


def _garch(rng, t: int, a: float = 0.08, b: float = 0.9) -> np.ndarray:
    """A volatility path with clustering (GARCH(1,1), long-run variance 1), one per run."""
    s2, e2, out = 1.0, 1.0, np.empty(t)
    for i in range(t):
        s2 = (1 - a - b) + a * e2 + b * s2
        out[i] = np.sqrt(s2)
        e2 = s2 * rng.standard_normal() ** 2
    return out


def trial(true_sr, n: int, corr: float, rng, level: float = 0.9, garch: bool = False,
          drift: float = 0.0) -> dict:
    """Try `n` configs (true yearly Sharpe `true_sr`: one number or one per config) on 12 years,
    keep the best, forecast its 2-year vault, then draw the vault. Returns forecast, naive range
    (no haircut) and the result."""
    sd = VOL / np.sqrt(DAYS)
    mu = np.broadcast_to(np.asarray(true_sr, float), (n,)) * sd * np.sqrt(DAYS) / DAYS
    t = DAYS * YEARS_OBS
    vol = _garch(rng, t) if garch else 1.0  # market-wide clustering, shared by every config
    common = _shocks(rng, (1, t))
    obs = mu[:, None] + sd * vol * (np.sqrt(corr) * common
                                    + np.sqrt(1 - corr) * _shocks(rng, (n, t)))
    srs = _sr(obs)
    k = int(np.argmax(srs))
    # drift: the true edge moves between the past and the vault (a period effect), sd `drift`
    mu_v = mu[k] + (drift * rng.standard_normal() * sd * np.sqrt(DAYS) / DAYS if drift else 0.0)
    vv = _garch(rng, DAYS * YEARS_VAULT) if garch else 1.0
    vault = mu_v + sd * vv * _shocks(rng, DAYS * YEARS_VAULT)
    est = avg_corr(obs)  # estimated from the trials, as it would be in practice
    f = forecast(float(srs[k]), n, YEARS_OBS, YEARS_VAULT, corr=est, level=level)
    naive = forecast(float(srs[k]), 1, YEARS_OBS, YEARS_VAULT, level=level)
    return {"obs": float(srs[k]), "point": f.point, "low": f.low, "high": f.high,
            "naive_low": naive.low, "naive_high": naive.high, "vault": float(_sr(vault)),
            "true": float(np.broadcast_to(np.asarray(true_sr, float), (n,))[k]),
            "true_vault": float(mu_v * DAYS / (sd * np.sqrt(DAYS)))}
