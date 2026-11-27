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
