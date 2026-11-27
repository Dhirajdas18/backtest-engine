"""Three data zones. Development is free; validation runs are logged and counted; the vault (the
last 24 months of the lake) can only be read inside `Vault.open`, once per strategy, with the config
frozen beforehand. Log and lock are JSON files committed to the repo, so the history is public."""

import hashlib
import json
import secrets
from datetime import UTC, datetime
from pathlib import Path

DEV_END, VAL_END, VAULT_END = "2020-11-26", "2024-11-26", "2026-11-26"
_live: set[str] = set()  # tokens of keys handed out by an opening that is still running


class VaultError(Exception):
    """Raised when the vault rules would be broken."""


class VaultKey:
    def __init__(self, token: str):
        self.token = token


def lake_end(key: VaultKey | None = None):
    """Last date anyone may load: end of validation, or the vault's end during an opening."""
    import pandas as pd

    return pd.Timestamp(VAULT_END if key is not None and key.token in _live else VAL_END)


def cut(bars, zone: str):
    """Bars limited to the development or validation dates."""
    lo, hi = {"dev": (None, DEV_END), "val": (DEV_END, VAL_END)}.get(zone, (0, 0))
    if hi == 0:
        raise ValueError(f"zone must be 'dev' or 'val' (the vault opens via Vault.open): {zone}")
    def f(_, df):
        df = df.loc[:hi]
        return df if lo is None else df[df.index > lo]

    return bars.map(f)


def config_hash(name: str, params: dict) -> str:
    blob = json.dumps({"name": name, "params": params}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class RunLog:
    """Append-only run log. A trial is a distinct config; reruns of one config add no trials."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def record(self, name: str, params: dict, zone: str, metrics: dict) -> str:
        h = config_hash(name, params)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        row = {"hash": h, "name": name, "params": params, "zone": zone, "metrics": metrics,
               "at": _now()}
        with self.path.open("a") as f:
            f.write(json.dumps(row, sort_keys=True, default=str) + "\n")
        return h

    def rows(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()]

    def trials(self, name: str | None = None) -> int:
        return len({r["hash"] for r in self.rows() if name is None or r["name"] == name})


class Vault:
    """freeze(name, params) once, then open(name, params, fn) once; fn(key) may load the vault."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.entries: dict = json.loads(self.path.read_text()) if self.path.exists() else {}

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.entries, indent=1, sort_keys=True, default=str) + "\n")

    def freeze(self, name: str, params: dict, forecast: dict | None = None) -> str:
        """Record the config, the forecast made before the vault, and the code's git commit (the
        hash covers only the params, so the commit pins what code they ran on)."""
        if name in self.entries:
            raise VaultError(f"{name} is already frozen as {self.entries[name]['hash']}")
        import subprocess

        h = config_hash(name, params)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=False).stdout.strip() or None
        self.entries[name] = {"hash": h, "params": params, "frozen_at": _now(),
                              "forecast": forecast, "commit": commit}
        self._save()
        return h

    def open(self, name: str, params: dict, fn):
        e = self.entries.get(name)
        if e is None:
            raise VaultError(f"{name} is not frozen")
        if e["hash"] != config_hash(name, params):
            raise VaultError(f"{name}: config differs from the one frozen ({e['hash']})")
        if "opened_at" in e:
            raise VaultError(f"{name}: vault already opened at {e['opened_at']}")
        e["opened_at"] = _now()
        self._save()  # the opening counts from here, even if fn fails
        key = VaultKey(secrets.token_hex(8))
        _live.add(key.token)
        try:
            result = fn(key)
        except Exception as err:
            e["result"] = f"failed: {err}"
            self._save()
            raise
        finally:
            _live.discard(key.token)
        e["result"] = result
        self._save()
        return result
