// Earnings analysis of one company. Uses $, api, money, tone, current and goToTab from index.html, and stock.js's buttons.
(() => {
  const hint = "Shows how a company's results compared with what analysts expected, and what its stock did next.";
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #eps label{display:grid;gap:4px;color:var(--dim)}
      #epsSymbol{color:var(--text)}
      #eps{align-items:end}
      #epsMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #epsStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 32px;margin:12px 0}
      #epsStats>div>span,#epsOut .dim{color:var(--dim)}
      #epsStats b{display:block;font-size:20px;font-weight:600}
      #epsOut h3{font-size:14px;margin:20px 0 4px}
      #epsPlot{position:relative}
      #epsPlot svg{display:block;width:100%;height:220px}
      #epsPlot text{fill:var(--dim);font-size:12px}
      #epsPlot .hit{fill:transparent}
      #epsPlot g:focus{outline:none}
      #epsPlot g:hover .hit,#epsPlot g:focus-visible .hit{fill:var(--line);opacity:.5}
      #epsTip{position:absolute;top:0;pointer-events:none;background:var(--bg);border:1px solid var(--line);padding:6px 10px;white-space:nowrap}
      #epsKey{display:flex;flex-wrap:wrap;gap:4px 18px;color:var(--dim)}
      #epsKey svg{width:12px;height:12px;margin-right:6px;vertical-align:-1px}
      #epsReports{min-width:940px}#epsYears{min-width:560px}
      #epsReports td{vertical-align:top;white-space:nowrap}
      #epsReports small,#epsYears small{display:block;font-size:12px}
      #epsNote p{margin:8px 0 0;max-width:90ch;color:var(--dim)}
      #stockDcf[hidden]~:is(#stockEps,#stockVal){display:none}
    </style>
    <h2>Earnings analysis</h2>
    <form id="eps" class="row">
      <label>Ticker<input id="epsSymbol" required maxlength="10"></label>
      <button>Show earnings</button>
    </form>
    <div id="epsMsg" role="status">${hint}</div>
    <div id="epsOut" hidden>
      <div id="epsHead"></div>
      <div id="epsNext"></div>
      <div id="epsPast">
        <div id="epsStats"></div>
        <h3>Profit per share against what analysts expected</h3>
        <div id="epsKey"></div>
        <div id="epsPlot"></div>
        <h3 id="epsReportsTitle">Every report</h3>
        <div class="scroll" tabindex="0" role="region" aria-labelledby="epsReportsTitle"><table id="epsReports"></table></div>
      </div>
      <div id="epsGrowth">
        <h3>Growth by fiscal year</h3>
        <table id="epsYears"></table>
      </div>
      <div id="epsNote"></div>
    </div>`;
  $("panel-research").append(section);

  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const day = (iso, part = {month: "short", day: "numeric", year: "numeric"}) => new Date(iso + "T00:00").toLocaleDateString("en-US", part);
  const pct = n => `${(Math.abs(n) * 100).toFixed(1)}%`;
  const change = n => n == null ? "n/a" : Math.abs(n) < 0.0005 ? "0.0%" : `<span class="${tone(n)}">${n < 0 ? "−" : "+"}${pct(n)}</span>`;
  const small = text => `<small class="dim">${text}</small>`;
  const TIMING = {before: "Before the market opened", after: "After the market closed", during: "During the trading day", unknown: "Time not known"};
  let latest = 0;    // so an older, slower reply can't replace a newer one
  let shown = null;  // the reply on screen

  const inCurrency = (currency, options) => n => n == null ? "n/a" : n.toLocaleString("en-US", {style: "currency", currency, ...options});
  // Up for a beat and down for a miss, so the color isn't the only sign
  const mark = (x, y, r) => r.surprise == null || r.actual === r.expected ? `<circle cx="${x}" cy="${y}" r="5" fill="var(--text)"/>`
    : r.actual > r.expected ? `<path d="M${x} ${y - 6}l6.5 11h-13z" fill="var(--up)"/>` : `<path d="M${x} ${y + 6}l6.5 -11h-13z" fill="var(--down)"/>`;
  const expectedMark = (x, y) => `<circle cx="${x}" cy="${y}" r="5" fill="none" stroke="var(--dim)" stroke-width="2"/>`;

  function drawPlot(rows) {
    const list = rows.slice(0, 12).reverse();
    const values = list.flatMap(r => [r.actual, r.expected]).filter(v => v != null);
    const width = Math.max($("epsPlot").clientWidth, 300), height = 220, left = 52, bottom = 24, top = 12;
    let low = Math.min(0, ...values), high = Math.max(0, ...values);
    const rough = (high - low || 1) / 4, power = 10 ** Math.floor(Math.log10(rough));
    const step = [1, 2, 2.5, 5, 10].map(n => n * power).find(n => n >= rough);
    low = Math.floor(low / step) * step;
    high = Math.ceil(high / step) * step || step;
    const y = v => top + (high - v) / (high - low) * (height - top - bottom);
    const slot = (width - left) / list.length;
    let lines = "";
    for (let i = 0; low + i * step <= high + step / 2; i++) {
      const v = low + i * step;
      lines += `<line x1="${left}" x2="${width}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${left - 8}" y="${y(v) + 4}" text-anchor="end">${v.toFixed(step < 0.1 ? 2 : step % 1 ? (step === 0.25 ? 2 : 1) : 0)}</text>`;
    }
    const every = Math.ceil(64 / slot);
    $("epsPlot").innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="group" aria-label="Actual and expected profit per share for the last ${list.length} reports. The table below has every number.">${lines}` +
      list.map((r, i) => {
        const x = left + slot * (i + 0.5);
        const label = (list.length - 1 - i) % every ? "" : `<text x="${Math.min(x, width - 22)}" y="${height - 6}" text-anchor="middle">${day(r.date, {month: "short", year: "2-digit"}).replace(" ", " ’")}</text>`;
        return `<g data-at="${i}" tabindex="0" aria-label="${day(r.date)}: actual ${r.actual}, expected ${r.expected ?? "not known"}"><rect class="hit" x="${left + slot * i}" y="0" width="${slot}" height="${height - bottom}"/>` +
          (r.expected == null ? "" : expectedMark(x, y(r.expected))) + mark(x, y(r.actual), r) + label + "</g>";
      }).join("") + '</svg><div id="epsTip" hidden></div>';
    const show = e => {
      const g = e.target.closest("[data-at]");
      $("epsTip").hidden = !g;
      if (!g) return;
      const r = list[g.dataset.at], x = left + slot * (Number(g.dataset.at) + 0.5);
      $("epsTip").innerHTML = `<b>${day(r.date)}</b><br>Actual ${r.actual.toFixed(2)}<br>Expected ${r.expected == null ? "n/a" : r.expected.toFixed(2)}<br>Surprise ${change(r.surprise)}`;
      $("epsTip").style.left = `${x < width / 2 ? x + slot / 2 : Math.max(0, x - slot / 2 - $("epsTip").offsetWidth)}px`;
    };
    const svg = $("epsPlot").firstChild;
    svg.onmousemove = show;
    svg.addEventListener("focusin", show);
    svg.onmouseleave = () => $("epsTip").hidden = true;
    svg.addEventListener("focusout", () => $("epsTip").hidden = true);
  }

  function drawNext(r) {
    if (!r.next) return $("epsNext").textContent = "Yahoo has no date for its next report.";
    const n = r.next, when = n.from === n.to ? day(n.from) : `${day(n.from)} to ${day(n.to)}`;
    const sales = inCurrency("USD", {notation: "compact", maximumFractionDigits: 2});
    const expect = [n.eps != null && `${n.eps.toFixed(2)} profit per share`, n.sales != null && `${sales(n.sales)} in sales`].filter(Boolean).join(" and ");
    $("epsNext").textContent = `Next report: ${when} (${n.confirmed ? "confirmed" : "an estimate"}).${expect ? ` Analysts expect ${expect}.` : ""}`;
  }

  function draw(r) {
    const rows = r.reports, s = r.summary;
    const big = inCurrency(r.currency, {notation: "compact", maximumFractionDigits: 2});
    $("epsHead").textContent = `${r.name} (${r.symbol})`;
    drawNext(r);
    $("epsPast").hidden = !rows.length;
    $("epsGrowth").hidden = !r.years.length;
    $("epsOut").hidden = false;    // before the plot, which needs its width
    if (rows.length) {
      const stat = (name, value, detail) => `<div><span>${name}</span><b>${value}</b>${detail}</div>`;
      const after = (what, found) => found.count ? `${change(found.average)} on average after ${found.count} ${what}` : `No ${what} to measure`;
      $("epsStats").innerHTML =
        stat("Beat expectations", s.judged ? `${s.beat} of ${s.judged} reports` : "n/a", s.met ? `and matched them ${s.met === 1 ? "once" : `${s.met} times`}` : "profit per share") +
        stat("Typical surprise", s.surprise == null ? "n/a" : change(s.surprise), "the middle one of all reports") +
        stat("Typical price move", s.typical_move == null ? "n/a" : pct(s.typical_move), "up or down, first day after a report") +
        `<div><span>First day after</span><div>${after("beats", s.after_beat)}</div><div>${after("misses", s.after_miss)}</div></div>`;
      const icon = shape => `<svg viewBox="-7 -7 14 14">${shape}</svg>`;
      $("epsKey").innerHTML = `<span>${icon(expectedMark(0, 0))}Expected</span><span>${icon(mark(0, 0, {surprise: 1, actual: 1, expected: 0}))}Actual, above expected</span>
        <span>${icon(mark(0, 0, {surprise: -1, actual: 0, expected: 1}))}Actual, below expected</span><span>${icon(mark(0, 0, {surprise: null}))}Actual, the same or nothing to compare</span>`;
      drawPlot(rows);
      $("epsReports").innerHTML = "<tr><th>Reported</th><th>Profit per share</th><th>Surprise</th><th>On a year earlier</th><th>Sales</th><th>Sales surprise</th><th>On a year earlier</th><th>Stock, first day</th><th>S&amp;P 500, same day</th><th>Stock, 5 days</th></tr>" +
        rows.map(e => `<tr><td>${day(e.date)}${small(TIMING[e.timing])}</td>
          <td>${e.actual.toFixed(2)}${small(`expected ${e.expected == null ? "n/a" : e.expected.toFixed(2)}`)}</td><td>${change(e.surprise)}</td><td>${change(e.eps_growth)}</td>
          <td>${big(e.sales)}${small(e.expected_sales == null ? "" : `expected ${big(e.expected_sales)}`)}</td><td>${change(e.sales_surprise)}</td><td>${change(e.sales_growth)}</td>
          <td>${change(e.day)}</td><td>${change(e.market)}</td><td>${change(e.week)}</td></tr>`).join("");
    }
    const cell = (value, growth) => `<td>${value}<small>${growth == null ? "" : change(growth)}</small></td>`;
    $("epsYears").innerHTML = "<tr><th>Fiscal year ended</th><th>Sales</th><th>Profit</th><th>Profit per share</th></tr>" + r.years.map(y =>
      `<tr><td>${day(y.end)}</td>${cell(big(y.sales), y.sales_growth)}${cell(big(y.profit), y.profit_growth)}${cell(y.eps == null ? "n/a" : y.eps.toFixed(2), y.eps_growth)}</tr>`).join("");
    const tracked = rows.some(e => e.expected_sales != null);
    $("epsNote").innerHTML = [
      rows.length && !tracked && (r.currency === "USD"
        ? `Sales surprises start with the next report. Free data has no past sales estimates, so the app now saves the estimate for ${safe(r.symbol)} before each report and compares it afterwards.`
        : `There are no sales surprises, because ${safe(r.symbol)} reports in ${safe(r.currency)} and Yahoo doesn't say which currency its estimates are in.`),
      rows.length && "Profit per share here is the figure analysts follow, which often leaves out one-time items. The yearly table uses the official one, so the two can differ.",
      rows.length && "The first day compares the last close before the report with the first close after it. When the time isn't known, it covers both days the news could have moved. A few reports are too few to predict the next one.",
      "Growth shows n/a when the earlier number is missing or was a loss.",
      r.missing.includes("reports") && "Yahoo's past reports are unavailable right now. The app asks again after 15 minutes.",
      r.missing.includes("statements") && "Yahoo's sales and yearly figures are unavailable right now. The app asks again after 15 minutes.",
    ].filter(Boolean).map(text => `<p>${text}</p>`).join("");
  }

  function clear() {
    latest++;
    shown = null;
    $("epsOut").hidden = true;
    $("epsMsg").textContent = hint;
  }

  async function run() {
    clear();
    const id = latest;
    $("epsMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/earnings/${encodeURIComponent($("epsSymbol").value.trim().toUpperCase())}`);
      if (id !== latest) return;
      shown = r;
      draw(r);
      $("epsMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("epsMsg").textContent = e.message;
    }
  }

  let width = 0;
  new ResizeObserver(() => {
    if (!shown?.reports.length || $("epsPlot").clientWidth === width) return;
    width = $("epsPlot").clientWidth;
    drawPlot(shown.reports);
  }).observe($("epsPlot"));

  $("eps").onsubmit = e => { e.preventDefault(); run(); };
  addClear($("eps").querySelector("button"), $("epsOut"), $("epsMsg"), clear);
  $("epsSymbol").oninput = clear;
  $("epsSymbol").value = $("symbol").value;
  $("search").addEventListener("submit", () => {
    clear();
    $("epsSymbol").value = $("symbol").value;
  });

  // Next to the DCF and backtest buttons in the stock details
  const button = (id, text, form, input) => {
    const made = Object.assign(document.createElement("button"), {id, textContent: text, className: "plain"});
    made.onclick = () => {
      input.value = current;
      input.dispatchEvent(new Event("input", {bubbles: true}));    // clears the last company's numbers
      goToTab("research");
      form.closest("section").scrollIntoView({behavior: "smooth"});
      form.requestSubmit();
    };
    $("stockTest").after(made);
  };
  button("stockEps", "See its earnings", $("eps"), $("epsSymbol"));
  button("stockVal", "Compare valuation methods", $("val"), $("valSymbol"));
})();
