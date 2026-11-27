import json
from pathlib import Path

from be.site import build_html


def test_page_builds_from_committed_data():
    d = json.loads(Path("docs/data/core.json").read_text())
    html = build_html(d)
    assert '"poison":"clean"' in html and "Engine lab" in html
    assert set(d["curves"]) == {"50", "100", "200"}
