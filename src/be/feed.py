"""What a strategy may see on a given day: everything up to and including today's close.

With raw prices (bars.factor set), past prices are adjusted for splits and bonuses up to today only:
raw x factor / today's factor. A split shows as no move, and no later split leaks in."""

import pandas as pd

from .data import Bars


class LookAheadError(Exception):
    """Raised when a strategy asks for data from after today."""


class View:
    def __init__(self, bars: Bars, i: int):
        self._bars, self._i = bars, i
        self.today: pd.Timestamp = bars.close.index[i]

    def _cut(self, df: pd.DataFrame | None) -> pd.DataFrame | None:
        return None if df is None else df.iloc[: self._i + 1]

    def _price(self, df: pd.DataFrame) -> pd.DataFrame:
        if self._bars.factor is None:
            return self._cut(df)
        f = self._cut(self._bars.factor).ffill()
        return self._cut(df) * f / f.iloc[-1]

    @property
    def close(self) -> pd.DataFrame:
        return self._price(self._bars.close)

    @property
    def open(self) -> pd.DataFrame:
        return self._price(self._bars.open)

    @property
    def volume(self) -> pd.DataFrame:
        return self._cut(self._bars.volume)

    @property
    def deliv(self) -> pd.DataFrame | None:
        return self._cut(self._bars.deliv)

    @property
    def in_uni(self) -> pd.DataFrame | None:
        return self._cut(self._bars.in_uni)

    def get(self, field: str, date) -> pd.Series:
        date = pd.Timestamp(date)
        if date > self.today:
            raise LookAheadError(f"{field} on {date.date()} asked for on {self.today.date()}")
        return getattr(self._bars, field).loc[date]
