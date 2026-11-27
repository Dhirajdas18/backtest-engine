import pytest

from be.data import synthetic
from be.feed import LookAheadError, View


def test_synthetic_shapes():
    b = synthetic(n_days=100, n_stocks=5, seed=1)
    assert b.close.shape == (100, 5) == b.open.shape == b.volume.shape
    assert (b.close > 0).all().all()


def test_view_hides_future():
    b = synthetic(n_days=50, n_stocks=3)
    v = View(b, 9)
    assert v.today == b.close.index[9]
    assert len(v.close) == len(v.open) == len(v.volume) == 10
    assert v.close.index[-1] == v.today


def test_view_get_future_raises():
    b = synthetic(n_days=50, n_stocks=3)
    v = View(b, 9)
    assert v.get("close", b.close.index[9]).equals(b.close.iloc[9])
    with pytest.raises(LookAheadError):
        v.get("close", b.close.index[10])
