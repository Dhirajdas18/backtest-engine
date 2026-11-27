import pandas as pd
import pytest

from be.data import synthetic
from be.zones import DEV_END, VAL_END, RunLog, Vault, VaultError, cut, lake_end


def test_lake_stops_before_vault_without_key():
    assert lake_end(None) == pd.Timestamp(VAL_END)


def test_cut_dev_and_val():
    b = synthetic(n_days=3000)  # 2010 - 2021
    assert cut(b, "dev").close.index[-1] <= pd.Timestamp(DEV_END)
    assert cut(b, "val").close.index[0] > pd.Timestamp(DEV_END)
    with pytest.raises(ValueError):
        cut(b, "vault")


def test_run_log_counts_distinct_configs(tmp_path):
    log = RunLog(tmp_path / "log.jsonl")
    h1 = log.record("ma", {"window": 200}, "dev", {"sharpe": 0.5})
    h2 = log.record("ma", {"window": 200}, "dev", {"sharpe": 0.5})  # a rerun
    log.record("ma", {"window": 100}, "dev", {"sharpe": 0.4})
    log.record("other", {}, "val", {"sharpe": 0.1})
    assert h1 == h2 and len(h1) == 12
    assert log.trials("ma") == 2 and log.trials() == 3
    assert len((tmp_path / "log.jsonl").read_text().splitlines()) == 4


def test_vault_opens_once_with_frozen_config(tmp_path):
    v = Vault(tmp_path / "vault.json")
    with pytest.raises(VaultError):
        v.open("new", {"a": 1}, lambda key: 1.0)  # not frozen
    v.freeze("new", {"a": 1})
    with pytest.raises(VaultError):
        v.freeze("new", {"a": 2})  # frozen once
    with pytest.raises(VaultError):
        v.open("new", {"a": 2}, lambda key: 1.0)  # not the frozen config
    assert v.open("new", {"a": 1}, lambda key: {"sharpe": 0.3}) == {"sharpe": 0.3}
    with pytest.raises(VaultError):
        v.open("new", {"a": 1}, lambda key: 1.0)  # second opening
    assert Vault(tmp_path / "vault.json").entries["new"]["result"] == {"sharpe": 0.3}


def test_failed_opening_still_counts(tmp_path):
    v = Vault(tmp_path / "vault.json")
    v.freeze("x", {})

    def boom(key):
        raise RuntimeError("bug")

    with pytest.raises(RuntimeError):
        v.open("x", {}, boom)
    assert v.entries["x"]["result"] == "failed: bug"
    with pytest.raises(VaultError):
        v.open("x", {}, lambda key: 1.0)


def test_vault_key_lifts_the_cut(tmp_path):
    v = Vault(tmp_path / "vault.json")
    v.freeze("k", {})
    assert v.open("k", {}, lambda key: lake_end(key)) == pd.Timestamp("2026-11-26")


def test_freeze_stores_forecast_and_commit(tmp_path):
    v = Vault(tmp_path / "vault.json")
    v.freeze("f", {"a": 1}, forecast={"point": 0.4})
    e = Vault(tmp_path / "vault.json").entries["f"]
    assert e["forecast"] == {"point": 0.4} and "commit" in e
