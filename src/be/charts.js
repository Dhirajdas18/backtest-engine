(() => {
  const D = JSON.parse(document.getElementById("be-charts").textContent);
  const el = (id) => document.getElementById(id);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const narrow = () => el("v-cover").clientWidth < 560;
  const base = (x, y, extra = {}) => Object.assign({
    margin: { l: 64, r: 16, t: 8, b: narrow() ? 110 : 80 },
    paper_bgcolor: css("--surface"), plot_bgcolor: css("--surface"),
    font: { family: getComputedStyle(document.body).fontFamily, color: css("--text-2"), size: 12 },
    xaxis: Object.assign({ gridcolor: css("--grid") }, x), yaxis: Object.assign({ gridcolor: css("--grid") }, y),
    legend: { orientation: "h", x: 0, y: narrow() ? -0.32 : -0.22, yanchor: "top" } }, extra);
  const cfg = { displaylogo: false, responsive: true };
  const pct = "%{y:.1%}";
  function draw() {
    const edge = +el("v-edge").value;  // saved calibration, independent tries (corr 0)
    const rows = D.cal.filter((r) => r.edge === edge && r.corr === 0);
    const x = rows.map((r) => `${r.n} config${r.n === 1 ? "" : "s"} tried`);
    Plotly.react("v-cover", [
      { type: "bar", name: "no haircut", x, y: rows.map((r) => r.naive_cover), marker: { color: css("--muted") },
        hovertemplate: `%{x}: range held ${pct}<extra>no haircut</extra>` },
      { type: "bar", name: "with haircut", x, y: rows.map((r) => r.cover), marker: { color: css("--accent") },
        hovertemplate: `%{x}: range held ${pct}<extra>with haircut</extra>` },
      { x: [x[0], x[x.length - 1]], y: [0.9, 0.9], mode: "lines", name: "target 90%",
        line: { color: css("--text"), dash: "dash", width: 1 }, hoverinfo: "skip" }],
      base({ title: { text: `True edge ${edge}: 1,000 simulated vaults each` } },
           { title: { text: "Share of vaults inside the 90% range" }, range: [0, 1], tickformat: ".0%" },
           { barmode: "group" }), cfg);
    const k = Object.keys(D.verdict), V = k.map((s) => D.verdict[s]);
    Plotly.react("v-real", [
      { x: V.map((r) => r.forecast.point), y: k, mode: "markers", name: "forecast and 90% range",
        marker: { color: css("--accent"), size: 10, symbol: "line-ns-open", line: { width: 3 } },
        error_x: { type: "data", symmetric: false, color: css("--accent"), thickness: 2, width: 6,
                   array: V.map((r) => r.forecast.high - r.forecast.point),
                   arrayminus: V.map((r) => r.forecast.point - r.forecast.low) },
        customdata: V.map((r) => [r.forecast.low, r.forecast.high]),
        hovertemplate: "%{y}: forecast %{x:.2f}, range %{customdata[0]:.2f} to %{customdata[1]:.2f}<extra></extra>" },
      { x: V.map((r) => r.actual), y: k, mode: "markers", name: "vault", marker: { color: css("--accent-2"), size: 12 },
        hovertemplate: "%{y}: vault %{x:.2f}<extra></extra>" },
      { x: V.map((r) => r.ew), y: k, mode: "markers", name: "equal weight", marker: { color: css("--muted"), size: 11, symbol: "diamond" },
        hovertemplate: "%{y}: equal weight %{x:.2f}<extra></extra>" }],
      base({ title: { text: "Sharpe above cash, after costs" }, zeroline: true, zerolinecolor: css("--text-2") },
           { automargin: true }), cfg);
  }
  el("v-edge").addEventListener("change", draw);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  draw();
})();
