"""Build site/index.html from the committed derived data in docs/data."""

import json
from pathlib import Path

from be.site import build_html


def main() -> None:
    d = json.loads(Path("docs/data/core.json").read_text())
    d["real"] = json.loads(Path("docs/data/costs.json").read_text())
    d["today"] = json.loads(Path("docs/data/universe.json").read_text())
    d["fc"] = json.loads(Path("docs/data/forecast.json").read_text())
    d["verdict"] = json.loads(Path("docs/data/verdict.json").read_text())
    out = Path("site/index.html")
    out.parent.mkdir(exist_ok=True)
    out.write_text(build_html(d), encoding="utf-8")
    print(f"{out} ({out.stat().st_size / 1e3:.0f} kB)")


if __name__ == "__main__":
    main()
