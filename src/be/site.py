"""The engine lab: one static Plotly page carrying the committed weekly curves (docs/data)."""

import datetime
import json
import re
from pathlib import Path
from string import Template

from be import plots

FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'
ICON = (
    "data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 16 16%22%3E"
    "%3Cpath d=%22M1 8h3l1-4 2 8 2-6 1 2h5%22 fill=%22none%22"
    " stroke=%22%232a78d6%22 stroke-width=%221.8%22 stroke-linejoin=%22round%22/%3E"
    "%3C/svg%3E"
)
HERE = Path(__file__).parent
CHARTS = (HERE / "charts.js").read_text(encoding="utf-8")
LAB = (HERE / "lab.html").read_text(encoding="utf-8")
PAGE = Template((HERE / "page.html").read_text(encoding="utf-8"))
REPO = "https://github.com/Dhirajdas18/backtest-engine"


def lab_section(d: dict) -> str:
    fc = {"emax": d.get("fc", {}).get("emax", {"1": 0})}
    lab = LAB.replace("$fc", json.dumps(fc, separators=(",", ":")))
    verdict = {k: {x: r[x] for x in ("forecast", "actual", "inside", "ew")}
               for k, r in d.get("verdict", {}).items()}
    lab = lab.replace("$verdict", json.dumps(verdict, separators=(",", ":")))
    rest = {k: v for k, v in d.items() if k not in ("fc", "verdict")}
    return lab.replace("$data", json.dumps(rest, separators=(",", ":"))) + charts_js(d)


def charts_js(d: dict) -> str:
    """The results charts (charts.js), drawn in the browser from the saved numbers."""
    data = {"cal": d.get("fc", {}).get("calibration", []),
            "verdict": {k: {x: r[x] for x in ("forecast", "actual", "ew")}
                        for k, r in d.get("verdict", {}).items()}}
    return ('\n<script id="be-charts" type="application/json">' + json.dumps(data) + "</script>\n"
            "<script>\n" + CHARTS + "</script>")


def method_section(_: dict) -> str:
    return """<ul class="plain">
<li>The engine walks through the days in order. Each morning it fills the orders decided at the
previous close at today’s opening price; each evening it values the holdings at the close and shows
the strategy the data up to today, never later. Asking for a later day raises an error.</li>
<li>Poisoned-future check: the run is repeated with every day after a cut date scrambled. A
strategy that sees only the past makes exactly the same decisions up to the cut.</li>
<li>Prices are adjusted for splits and bonuses. A stock that stops trading for good is sold at its
last close; a suspended stock is held and can’t be traded until it trades again.</li>
<li>Costs: Zerodha delivery charges (STT, stamp duty, exchange and SEBI fees, GST, ₹15.34 DP
charge per stock sold) and 0.05% slippage each side; idle cash earns 6.5% a year. No tax, no
dividends (the data has none). Growth is compounded over calendar time.</li>
<li>Data zones: development 2013–2020, validation 2020–2024, and a vault (Nov 2024 – Nov 2026)
that the code would not load until a frozen strategy opened it, once.</li>
<li>The synthetic vault assumes independent days and a fixed edge; the real forecasts are too narrow
if the edge shifts between past and vault. Research only, not investment advice.</li>
</ul>"""


SECTIONS = [
    ("Engine lab", "Compare the engine with a leaky backtest, switch costs and the stock list, "
     "open a synthetic vault, and see the real vault results. Research only, not investment "
     "advice.",
     lab_section),
    ("Method and caveats", "How the engine runs, and what the page leaves out.", method_section),
]


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def build_html(d: dict) -> str:
    parts, nav = [], []
    for title, blurb, make in SECTIONS:
        sid = _slug(title)
        nav.append(f'<li><a href="#{sid}">{title}</a></li>')
        parts.append(f'<section id="{sid}">\n<h2>{title}</h2>\n<p>{blurb}</p>\n{make(d)}\n'
                     "</section>")
    dk, s = plots.DARK, plots.SERIES
    return PAGE.substitute(
        updated=datetime.date.today().strftime("%d %b %Y").lstrip("0"),
        first=d["dates"][0][:7], last=d["dates"][-1][:7], icon=ICON, font=FONT, repo=REPO,
        surface=plots.SURFACE, text=plots.TEXT, text2=plots.TEXT_2, grid=plots.GRID,
        accent=s[0], accent2=s[1], green=s[2], violet=s[6], muted=plots.MUTED,
        d_surface=dk[plots.SURFACE], d_text=dk[plots.TEXT], d_text2=dk[plots.TEXT_2],
        d_grid=dk[plots.GRID], d_accent=dk[s[0]], d_accent2=dk[s[1]], d_green=dk[s[2]],
        d_violet=dk[s[6]], d_muted="#6b6a64",
        nav="\n".join(nav), sections="\n".join(parts),
    )
