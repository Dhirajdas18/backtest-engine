import json
from pathlib import Path

from be.site import build_html


def test_page_builds_from_committed_data():
    d = json.loads(Path("docs/data/core.json").read_text())
    d["real"] = json.loads(Path("docs/data/costs.json").read_text())
    d["today"] = json.loads(Path("docs/data/universe.json").read_text())
    assert all(len(d["today"]["curves"][w]) == len(d["dates"]) for w in d["curves"])
    d["fc"] = json.loads(Path("docs/data/forecast.json").read_text())
    assert d["fc"]["emax"]["1"] == 0
    d["verdict"] = json.loads(Path("docs/data/verdict.json").read_text())
    assert len(d["verdict"]) == 3 and "$verdict" not in build_html(d)
    assert all(len(d["real"]["curves"][w]) == len(d["dates"]) for w in d["curves"])
    html = build_html(d)
    assert '"poison":"clean"' in html and "Engine lab" in html
    for h in ("A synthetic vault you can open", "The real vaults: forecast against what happened"):
        assert h in html
    assert 'id="v-cover"' in html and 'id="v-real"' in html and '"calibration"' not in html
    assert '"cal": [' in html
    assert set(d["curves"]) == {"50", "100", "200"}
