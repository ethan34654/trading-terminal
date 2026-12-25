// Stocks, funds and indexes on one chart, as lines that start together at 0%. Uses $, api, table, change, newChart, LINE_LOOKS,
// current and more from index.html. Nothing is downloaded until the section is on screen.
(() => {
  const PERIODS = {"1mo": "1 month", "6mo": "6 months", ytd: "This year", "1y": "1 year", "5y": "5 years", "10y": "10 years", max: "All (up to 40 years)"};
  const USUAL = "^SP500TR";    // next to the stock on the chart, until something is picked
  const section = document.createElement("section");
  section.id = "cmp";
  section.innerHTML = `
    <style>
      #cmp [hidden]{display:none}
      #cmpPicked{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
      #cmpPicked span{display:inline-flex;align-items:center;border:1px solid var(--line);border-radius:4px;padding:2px 2px 2px 10px}
      #cmpPicked i,#cmpTable i{display:inline-block;flex:none;width:14px;height:3px;margin-right:8px;vertical-align:middle}
      #cmp i.dashed{height:0!important;border-top:3px dashed}
      #cmpPicked button{background:none;color:var(--dim);padding:2px 8px;font-size:12px;line-height:20px}
      #cmpChart{height:340px;margin:12px 0 8px}
      #cmpMsg{color:var(--act);margin-top:8px}
      #cmpDay span{display:inline-flex;align-items:center;margin-right:14px}
      @media (max-width:640px){#cmpTable :is(th,td):last-child{display:none}}
      .bubble .cmpAt{display:flex;align-items:center;text-align:left;margin:2px 0}
      .cmpAt i{display:inline-block;flex:none;width:14px;height:3px;margin-right:8px}
      .cmpAt i.dashed{height:0;border-top:3px dashed}
      .cmpAt b{margin-left:auto;padding-left:16px;font-weight:600}
    </style>
    <h2>Compare stocks and indexes</h2>
    <div class="row">
      <form id="cmpAdd" class="row"><label>Company or ticker<input data-ticker required></label><button>Add</button></form>
      <form class="row"><label>Index<select id="cmpIndex"><option value="">Add an index…</option></select></label>
        <label>Time<select id="cmpPeriod">${Object.entries(PERIODS).map(([value, name]) => `<option value="${value}">${name}</option>`).join("")}</select></label></form>
    </div>
    <div id="cmpPicked" role="group" aria-label="What is on the chart"></div>
    <div id="cmpMsg" role="status"></div>
    <div id="cmpBody" hidden>
      <div id="cmpChart"></div>
      <div id="cmpDay" class="read"></div>
      <table id="cmpTable"></table>
      <p id="cmpSays" class="hint"></p>
      <div class="note"><p>Every line starts at 0% on the same day, so the highest one at the end grew the most. Dividends count for stocks and funds. Yahoo has most indexes only without them, which makes an index look 1% to 4% a year weaker than it was.</p>
        <p>Each line is in its own currency and goes up to the last finished trading day. Biggest drop is the largest fall from a high to a later low. Past returns say little about future ones.</p></div>
    </div>`;
  const place = () => $("sr").after(section);
  place();
  addEventListener("DOMContentLoaded", place);    // stock.js and stock_risk.js move their sections then

  // ---------------------------------------------------------------- what is picked, remembered in this browser
  let picks = null, most = LINE_LOOKS.length;    // null: the stock on the chart next to the S&P 500
  let names = {};      // {Yahoo's name of an index: what to call it}
  const looks = new Map();    // {ticker: its place in LINE_LOOKS}, so a line keeps its color when another one goes
  try {
    const kept = JSON.parse(localStorage.getItem("compareChart"));
    if (Array.isArray(kept.picks)) picks = kept.picks.filter(s => /^[A-Z0-9.^-]{1,10}$/.test(s)).slice(0, most);
    if (PERIODS[kept.period]) $("cmpPeriod").value = kept.period;
  } catch { /* nothing usable was saved */ }
  if (!$("cmpPeriod").value || !localStorage.getItem("compareChart")) $("cmpPeriod").value = "1y";
  const keep = () => { try { localStorage.setItem("compareChart", JSON.stringify({picks, period: $("cmpPeriod").value})); } catch { /* lasts until the page is closed */ } };
  const picked = () => picks || (current ? [current, USUAL] : []);
  const name = symbol => safe(names[symbol] || symbol);
  const mark = symbol => {
    const {color, css = color, dashed} = LINE_LOOKS[looks.get(symbol)];
    return `<i ${dashed ? `class="dashed" style="border-color:${css}"` : `style="background:${css}"`}></i>`;
  };

  function drawPicks() {
    const now = picked();
    for (const symbol of looks.keys()) if (!now.includes(symbol)) looks.delete(symbol);
    for (const symbol of now) if (!looks.has(symbol)) looks.set(symbol, LINE_LOOKS.findIndex((_, i) => ![...looks.values()].includes(i)));
    $("cmpPicked").innerHTML = now.map(s => `<span>${mark(s)}${name(s)}<button type="button" data-drop="${safe(s)}" aria-label="Remove ${name(s)}">✕</button></span>`).join("") +
      (picks && current && !now.includes(current) && now.length < most ? `<button type="button" class="link" data-add="${safe(current)}">Add ${safe(current)}, the stock above</button>` : "");
    const full = now.length >= most;
    $("cmpAdd").querySelector("button").disabled = $("cmpIndex").disabled = full;
    for (const option of $("cmpIndex").options) option.disabled = now.includes(option.value);
  }

  // ---------------------------------------------------------------- the chart
  let chart, lines, drawn = null;
  function makeChart() {
    chart = newChart($("cmpChart"), {label: "Returns of the stocks and indexes you picked, from the same starting day", axis: n => `${n > 0 ? "+" : ""}${fixed(n, Math.abs(n) < 10 ? 1 : 0)}%`});
    lines = LINE_LOOKS.map(({color, dashed}) => chart.addLineSeries({color, lineWidth: 2, lineStyle: dashed ? 2 : 0, priceLineVisible: false}));
    lines[0].createPriceLine({price: 0, color: "#8ea3b5", lineWidth: 1, lineStyle: 0, axisLabelVisible: false, title: ""});
    chart.subscribeCrosshairMove(e => showDay(drawn ? drawn.times.indexOf(e.time) : -1));
  }
  function showDay(i) {
    $("cmpDay").innerHTML = i < 0 ? "Point at the chart to see a day's returns."
      : `${day(drawn.times[i])}: ` + Object.entries(drawn.lines).sort((a, b) => b[1][i] - a[1][i]).map(([s, line]) => `<span class="cmpAt">${mark(s)}${name(s)} <b>${signedPct(line[i])}</b></span>`).join("");
  }
  const list = found => found.length > 1 ? `${found.slice(0, -1).join(", ")} and ${found.at(-1)}` : found[0];

  function draw(r) {
    drawn = r;
    $("cmpBody").hidden = false;    // first, because the chart needs its width
    if (!chart) makeChart();
    const at = new Map(Object.keys(r.lines).map(s => [looks.get(s), s]));
    lines.forEach((line, i) => {
      line.setData(at.has(i) ? r.lines[at.get(i)].map((v, d) => ({time: r.times[d], value: v * 100})) : []);
      line.applyOptions({lastValueVisible: at.size <= 3});    // more labels would cover each other, and the table has every return
    });
    chart.timeScale().fitContent();
    const all = Object.keys(r.lines), called = s => names[s] ? `${names[s]} (${s})` : s;
    graphs.add($("cmpChart"), () => graphs.lines({title: `Returns compared: ${all.map(s => names[s] || s).join(", ")}, ${PERIODS[$("cmpPeriod").value]}`, symbols: all.filter(s => !names[s]), y: "Return since the first day, %", kind: "yield", source: "Yahoo Finance"},
      all.map(s => ({name: called(s), points: graphs.zip(r.times, r.lines[s])}))));
    showDay(-1);
    const rows = Object.entries(r.rows).sort((a, b) => b[1].return - a[1].return), years = rows.some(([, x]) => x.per_year !== null);
    table($("cmpTable"), ["", "Return", ...(years ? ["Per year"] : []), "Biggest drop", "$1,000 became"], rows.map(([s, x]) =>
      `<tr><td>${mark(s)}${name(s)}</td><td>${change(x.return)}</td>${years ? `<td>${change(x.per_year)}</td>` : ""}<td>${pct(x.drop)}</td><td>$${Math.round(1000 * (1 + x.return)).toLocaleString("en-US")}</td></tr>`));
    const since = Object.entries(r.since), ended = Object.entries(r.ended);
    $("cmpSays").textContent = `From ${day(r.times[0])} to ${day(r.times.at(-1))}.` +
      (since.length ? ` ${since.map(([s, from]) => `${names[s] || s} only has prices since ${from}`).join(", ")}, so every line starts later than you picked.` : "") +
      (ended.length ? ` ${ended.map(([s, to]) => `${names[s] || s} has no prices after ${to}`).join(", ")}, so its line stays flat from there.` : "") +
      (r.without_dividends.length ? ` ${list(r.without_dividends.map(s => names[s] || s))} ${r.without_dividends.length > 1 ? "leave" : "leaves"} out dividends.` : "");
  }

  // ---------------------------------------------------------------- loading
  let seen = false, stale = true, latest = 0;    // latest: so an older, slower reply can't replace a newer one
  async function load(added) {
    drawPicks();
    if (!seen) return stale = true;
    stale = false;
    const id = ++latest, now = picked();
    if (!now.length) {
      drawn = null;
      $("cmpBody").hidden = true;
      $("cmpMsg").classList.add("hint");
      $("cmpMsg").textContent = `Add up to ${most} stocks, funds or indexes to see which did best.`;
      return;
    }
    $("cmpMsg").classList.remove("hint");
    $("cmpMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/compare-chart?period=${$("cmpPeriod").value}&symbols=${now.map(encodeURIComponent).join(",")}`);
      if (id !== latest) return;
      draw(r);
      $("cmpMsg").textContent = r.missing.length ? `Couldn't get prices for ${r.missing.join(", ")}. Check the ticker, or try again in 15 minutes.` : "";
    } catch (e) {
      if (id !== latest) return;
      $("cmpMsg").textContent = `Couldn't compare these: ${e.message}`;
      stale = true;    // the next refresh tries again
    }
  }
  function pick(change) {
    picks = [...new Set(change(picked()))].slice(0, most);
    keep();
    load();
  }

  async function start() {
    try {
      ({indexes: names, most} = await api("/api/compare-chart/indexes"));
      $("cmpIndex").append(...Object.entries(names).map(([symbol, text]) => new Option(text, symbol)));
    } catch { return started = false; }    // the lines work without, and the next visit asks again
    drawPicks();
    if (drawn) draw(drawn);    // with the names
  }
  let started = false;
  new IntersectionObserver(async ([e]) => {
    seen = e.isIntersecting;
    if (!seen) return;
    if (!started) {
      started = true;
      await start();
    }
    if (stale && seen) load();
  }).observe($("cmpMsg"));

  $("cmpAdd").onsubmit = e => {
    e.preventDefault();
    const box = $("cmpAdd").querySelector("input"), symbol = box.value.trim().toUpperCase();
    box.value = "";
    pick(old => [...old, symbol]);
  };
  $("cmpIndex").onchange = () => {
    const symbol = $("cmpIndex").value;
    $("cmpIndex").value = "";
    if (symbol) pick(old => [...old, symbol]);
  };
  $("cmpPeriod").onchange = () => { keep(); load(); };
  $("cmpPicked").onclick = e => {
    const {drop, add} = e.target.dataset;
    if (drop) pick(old => old.filter(s => s !== drop));
    if (add) pick(old => [...old, add]);
  };
  document.addEventListener("autorefresh", () => load());    // the app keeps finished days, so this rarely asks Yahoo
  let last = current;
  new MutationObserver(() => {
    if (current === last) return;
    last = current;
    if (picks) drawPicks(); else load();
  }).observe($("quote"), {childList: true});
  drawPicks();
})();
