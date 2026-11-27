"""A range for a strategy's vault Sharpe (and return) above cash, from what it scored before the
vault and how many configs were tried to find it."""

from dataclasses import dataclass
from math import e, sqrt
from statistics import NormalDist

EULER = 0.5772156649
Z = NormalDist().inv_cdf


def expected_max(n: float) -> float:
    """Expected best of n independent standard normals (Bailey and Lopez de Prado)."""
    if n <= 1:
        return 0.0
    return (1 - EULER) * Z(1 - 1 / n) + EULER * Z(1 - 1 / (n * e))


def sharpe_se(sr: float, years: float, per_year: int = 252) -> float:
    """Sampling error of a yearly Sharpe estimated from `years` of iid daily returns (Lo)."""
    return sqrt((1 + sr**2 / (2 * per_year)) / years)


@dataclass
class Forecast:
    point: float
    low: float
    high: float
    haircut: float
    ret_low: float | None = None
    ret_high: float | None = None


def forecast(sr_obs: float, n: int, years_obs: float, years_vault: float, corr: float = 0.0,
             level: float = 0.9, vol: float | None = None) -> Forecast:
    """`sr_obs`: best config's Sharpe above cash before the vault; `n`: configs tried; `corr`: their
    average pairwise return correlation (equicorrelated trials: luck shrinks by sqrt(1 - corr))."""
    se = sharpe_se(sr_obs, years_obs)
    haircut = sqrt(max(1 - corr, 0)) * se * expected_max(n)
    point = sr_obs - haircut
    half = Z(0.5 + level / 2) * sqrt(se**2 + sharpe_se(point, years_vault) ** 2)
    f = Forecast(point, point - half, point + half, haircut)
    if vol is not None:
        f.ret_low, f.ret_high = f.low * vol, f.high * vol
    return f


def sharpe_diff(r1, r2, per_year: int = 252) -> dict:
    """Paired comparison of two strategies' daily excess returns over the same days: yearly Sharpe
    gap with Jobson-Korkie's z (Memmel's correction), and the t of the mean daily difference."""
    import numpy as np

    r1, r2 = np.asarray(r1, float), np.asarray(r2, float)
    t = len(r1)
    s1, s2 = r1.mean() / r1.std(ddof=1), r2.mean() / r2.std(ddof=1)
    rho = float(np.corrcoef(r1, r2)[0, 1]) if np.std(r1 - r2) > 0 else 1.0
    var = (2 - 2 * rho + 0.5 * (s1**2 + s2**2 - 2 * s1 * s2 * rho**2)) / t
    d = r1 - r2
    sd = d.std(ddof=1)
    return {"sr_gap": float((s1 - s2) * sqrt(per_year)),
            "z": float((s1 - s2) / sqrt(var)) if var > 0 else 0.0,
            "t_mean": float(d.mean() / (sd / sqrt(t))) if sd > 0 else 0.0,
            "corr": rho}
