"""Run momentum-after-costs' own top-20 backtest (mo finding 4) on the lake cut at the end of
validation, and save what the engine needs to replay it. Run in mo's environment:

    uv run --project ../momentum-after-costs python scripts/mo_dump.py OUT_DIR   (needs BE_LAKE_DIR)

The lake copy is written with a date filter, so no vault row is read. OUT_DIR is local, never
committed: monthly.parquet (mo's month-end price index), mo.json (holdings and mo's results)."""

import json
import os
import shutil
import sys
from pathlib import Path

import pyarrow.parquet as pq

VAL_END = "2024-11-26"  # be.zones.VAL_END


def cut_lake(src: Path, dst: Path) -> None:
    import pandas as pd

    dst.mkdir(parents=True, exist_ok=True)
    end = pd.Timestamp(VAL_END)
    for name in ("panel.parquet", "actions.parquet", "universe.parquet"):
        if (src / name).exists():
            pq.read_table(src / name, filters=[("date", "<=", end)]).to_pandas().to_parquet(
                dst / name)
    if (src / "_ref" / "nse_ca").exists():
        shutil.copytree(src / "_ref" / "nse_ca", dst / "_ref" / "nse_ca", dirs_exist_ok=True)


def main(out: Path) -> None:
    lake = out / "lake"
    cut_lake(Path(os.environ["BE_LAKE_DIR"]), lake)
    os.environ["MO_LAKE_DIR"] = str(lake)
    from mo.momentum import backtest, cagr, delivery_costs, month_end_prices
    from mo.signals import score_frame, signal_panel
    from mo.universe import load_lake, load_universe

    px, _ = load_lake()
    monthly = month_end_prices(px)
    sc = score_frame(signal_panel(px, universe=load_universe()), "NSE-style volatility-adjusted")
    b = backtest(monthly, sc, top_n=20, costs=delivery_costs())
    e = b["equity"]
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    monthly.to_parquet(out / "monthly.parquet")
    (out / "mo.json").write_text(json.dumps({
        "holdings": {f"{d:%Y-%m-%d}": h for d, h in b["holdings"].items()},
        "start": f"{e.index[0]:%Y-%m-%d}", "end": f"{e.index[-1]:%Y-%m-%d}",
        "gross": cagr(e["gross"]), "net": cagr(e["net"]),
        "cost": float(b["cost"].sum() / yrs)}))
    print(f"mo top-20 {e.index[0]:%Y-%m} to {e.index[-1]:%Y-%m}: gross {cagr(e['gross']):.2%}, "
          f"net {cagr(e['net']):.2%}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
