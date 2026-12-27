// What the account was worth by minute, hour or day, with the gain over the range you pick. portfolio_time.py works it out.
// Uses $, api, retry, accountMoney, signed, signedPct, tone, candleTime, clock and newChart from index.html, and graphs from chart_export.js.
(() => {
  const SIZES = {    // portfolio_time.py has the same list
    "1m": {name: "1 minute", ranges: {"1d": "1 day", "5d": "5 days", "7d": "7 days"}, usual: "1d"},
    "1h": {name: "1 hour", ranges: {"5d": "5 days", "1mo": "1 month", "6mo": "6 months"}, usual: "5d"},
    "1d": {name: "1 day", ranges: {"1mo": "1 month", "6mo": "6 months", "1y": "1 year", "all": "Since your first trade"}, usual: "all"}
  };
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #ptPick{align-items:end;margin-bottom:12px}
      #ptSizes{display:grid;gap:4px;color:var(--dim)}
      #ptStats h3{font-size:14px;margin:14px 0 6px}
      #ptStats h3 small{color:var(--dim);font-size:12px;font-weight:400;margin-left:8px}
      #ptStats>div{display:flex;flex-wrap:wrap;gap:8px 32px}
      #ptStats .name,#ptStats .more{color:var(--dim)}
      #ptStats b{display:block;font-size:20px;font-weight:600}
      #ptStats .small b{font-size:16px}
      #ptPoint br{display:none}    /* the bubble next to the mouse has lines, and this is one */
      #ptGap{margin:4px 0}#ptGap:empty{display:none}
      #ptChart{height:300px;margin:12px 0 8px}
      #ptMsg{color:var(--dim)}
    </style>
    <h2>Your portfolio over time</h2>
    <div id="ptPick" class="row">
      <div id="ptSizes"><span id="ptSizesName">One point is</span><div class="picks" role="group" aria-labelledby="ptSizesName">
        ${Object.entries(SIZES).map(([size, {name}]) => `<button type="button" data-step="${size}">${name}</button>`).join("")}</div></div>
      <label>Range<select id="ptRange"></select></label>
      <div class="picks" id="ptOf" role="group" aria-label="What the graph shows"><button type="button" data-of="value">Worth</button><button type="button" data-of="gain">Gain or loss</button></div>
    </div>
    <p id="ptEmpty" hidden></p>
    <div id="ptBody" hidden>
      <div id="ptStats"></div>
      <div id="ptChart"></div>
      <div id="ptPoint" class="read"></div>
      <p id="ptGap"></p>
    </div>
    <div id="ptNote" class="note"></div>
    <div id="ptMsg" role="status">Loading…</div>`;
  $("perfBody").closest("section").before(section);

  let size = "1m", ranges = {};    // {size: the range you last had with it}
  let of = "value";    // what the line is: the whole account, or only what it gained, which cash you add doesn't move
  try {
    const kept = JSON.parse(localStorage.getItem("portfolioTime"));
    if (SIZES[kept?.size]) size = kept.size;
    if (kept?.of === "gain") of = "gain";
    for (const [s, range] of Object.entries(kept?.ranges || {})) if (SIZES[s]?.ranges[range]) ranges[s] = range;
  } catch { /* starts with today by the minute */ }
  const rangeNow = () => ranges[size] || SIZES[size].usual;

  function drawPick() {
    section.querySelectorAll("[data-step]").forEach(b => b.setAttribute("aria-pressed", b.dataset.step === size));
    section.querySelectorAll("[data-of]").forEach(b => b.setAttribute("aria-pressed", b.dataset.of === of));
    $("ptRange").replaceChildren(...Object.entries(SIZES[size].ranges).map(([value, name]) => new Option(name, value, false, value === rangeNow())));
  }
  function pick() {
    try { localStorage.setItem("portfolioTime", JSON.stringify({size, ranges, of})); } catch { /* it lasts until the page is closed */ }
    drawPick();
  }

  let chart, line, startLine, shown = null;
  const startOf = r => of === "gain" ? 0 : r.base;
  function makeChart() {
    chart = newChart($("ptChart"), {label: "What your portfolio was worth over time", axis: n => of === "gain" ? signed(n).replace(/\.\d+$/, "") : accountMoney(n, 0)});
    line = chart.addLineSeries({color: "#c98500", lineWidth: 2, priceLineVisible: false,
      autoscaleInfoProvider: usual => {    // the dashed line stays in view
        const found = usual(), base = startOf(shown);
        if (found?.priceRange) found.priceRange = {minValue: Math.min(found.priceRange.minValue, base), maxValue: Math.max(found.priceRange.maxValue, base)};
        return found;
      }});
    chart.subscribeCrosshairMove(e => showPoint(shown?.points.find(p => p.time === e.time)));
  }
  const gained = p => `<span class="${tone(Math.round(p.gain * 100))}">${signed(p.gain)} (${signedPct(p.growth - 1, 2)})</span>`;
  const UNIT = {"1m": "minute", "1h": "hour", "1d": "day"};
  const when = t => candleTime(t).replace(/, \d{4}$/, "");
  // Each point's change from the one before it. The first one's is from the start of the range
  const stepsOf = r => r.points.map((p, i) => {
    const before = r.points[i - 1] || {gain: 0, growth: 1};
    return {time: p.time, gain: p.gain - before.gain, part: before.growth ? p.growth / before.growth - 1 : null};
  });
  const moved = (gain, part, digits = 2) => `<span class="${tone(Math.round(gain * 100))}">${signed(gain)}${part == null ? "" : ` (${signedPct(part, digits)})`}</span>`;
  function showPoint(p) {
    const step = p && shown.steps[shown.points.indexOf(p)];
    $("ptPoint").innerHTML = p ? `${candleTime(p.time).replaceAll(":", "\u2236")}: ${accountMoney(p.value)}, <br>${gained(p)} since the start, <br>${moved(step.gain, step.part, 3)} from the ${UNIT[shown.size]} before` : "Point at the graph to see a moment's numbers.";    // look.js ends the title at the first colon, so the clock has another sign
  }

  function draw(r) {
    const daily = r.size === "1d", {points} = r;
    r.steps = stepsOf(r);
    shown = r;
    $("ptBody").hidden = !points.length;
    $("ptEmpty").hidden = Boolean(points.length);
    if (!points.length) {
      $("ptEmpty").textContent = !r.first_trade ? "Nothing to show yet. The graph starts with your first trade."
        : daily ? "The graph by day starts when there are market prices for the next trading day." : "The graph starts when the market is open after your first trade.";
      $("ptNote").textContent = "";
      return;
    }
    const now = points.at(-1);
    const stat = (name, value, more = "") => `<div><span class="name">${name}</span><b>${value}</b><span class="more">${more}</span></div>`;
    const change = (name, x, digits = 2) => stat(name, `<span class="${tone(Math.round(x.gain * 100))}">${signed(x.gain)}</span>`, x.part == null ? "" : `<span class="${tone(Math.round(x.gain * 100))}">${signedPct(x.part, digits)}</span>`);
    const NAMES = {minute: "Past minute", hour: "Past hour", day: "Past day", week: "Past 7 days", month: "Past month", year: "Past year", all: "Since your first trade"};
    const highest = points.reduce((a, b) => b.value > a.value ? b : a), lowest = points.reduce((a, b) => b.value < a.value ? b : a);
    const steps = r.steps.slice(daily ? 1 : 0), rise = steps.reduce((a, b) => b.gain > a.gain ? b : a), fall = steps.reduce((a, b) => b.gain < a.gain ? b : a);    // the first day is the starting line
    // The largest fall from a high to a later low, without cash you took out
    let top = 1, drop = 0;
    for (const p of points) { top = Math.max(top, p.growth); drop = Math.min(drop, p.growth / top - 1); }
    const cash = now.value - r.base - now.gain, unit = UNIT[r.size];
    $("ptStats").innerHTML = `<h3>Up or down compared with before${r.compared_at ? `<small>up to ${candleTime(r.compared_at)}, New York time</small>` : ""}</h3>
      <div>${Object.entries(NAMES).filter(([key]) => r.compared[key]).map(([key, name]) => change(name, r.compared[key], key === "minute" ? 3 : 2)).join("")}</div>
      <h3>On this graph</h3>
      <div>${stat("Worth now", accountMoney(now.value))}${change("Gain or loss", {gain: now.gain, part: now.growth - 1})}
        ${stat("Highest", accountMoney(highest.value), when(highest.time))}${stat("Lowest", accountMoney(lowest.value), when(lowest.time))}</div>
      <div class="small" style="margin-top:8px">${rise.gain > 0.005 ? stat(`Best ${unit}`, moved(rise.gain, rise.part), when(rise.time)) : ""}${fall.gain < -0.005 ? stat(`Worst ${unit}`, moved(fall.gain, fall.part), when(fall.time)) : ""}
        ${stat("Biggest drop", pct(drop, 2), "from a high to a later low")}${stat("At the start", accountMoney(r.base))}${Math.abs(cash) >= 0.005 ? stat(cash > 0 ? "Cash you added" : "Cash you withdrew", accountMoney(Math.abs(cash)), "not a gain or a loss") : ""}</div>`;
    const gap = r.gap, time = t => candleTime(t).split(", ").at(-1);
    $("ptGap").textContent = gap ? `Yahoo has no prices for ${gap.symbols.join(", ")} between ${time(gap.since)} and ${time(gap.until)} on ${when(gap.until).split(",")[0]}. The line keeps ${gap.symbols.length > 1 ? "their" : "its"} last price until then, so the last step can be a jump to the closing price.` : "";

    if (!chart) makeChart();
    chart.applyOptions({timeScale: {timeVisible: !daily}});
    line.setData(points.map(p => ({time: p.time, value: p[of]})));
    if (startLine) line.removePriceLine(startLine);
    startLine = line.createPriceLine({price: startOf(r), color: "#8ea3b5", lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: ""});
    chart.timeScale().fitContent();
    const range = SIZES[r.size].ranges[r.period];
    graphs.add($("ptChart"), () => graphs.lines({title: `${of === "gain" ? "What your portfolio gained or lost" : "What your portfolio was worth"}, by ${UNIT[r.size]}, ${range[0].toLowerCase()}${range.slice(1)}${daily ? "" : ", New York time"}`,
      account: true, y: `${of === "gain" ? "Gain or loss" : "Value"}, ${shownPortfolio.currency}`, at: daily ? ["Date", "date"] : ["Time", "minute"], kind: "money", source: "Yahoo Finance", plot: [of === "gain" ? 2 : 1]},
      [{name: "Value", points: points.map(p => [p.time, p.value])}, {name: "Gain or loss", points: points.map(p => [p.time, p.gain])}, {name: "Gain or loss, %", kind: "yield", points: points.map(p => [p.time, p.growth - 1])},
        {name: `Change from the ${UNIT[r.size]} before`, points: r.steps.map(p => [p.time, p.gain])}, {name: `Change from the ${UNIT[r.size]} before, %`, kind: "yield", points: r.steps.map(p => [p.time, p.part])}]));
    showPoint();

    $("ptNote").textContent = `The dashed line is what you had at the start${daily ? "" : ": the close before this range, or your money before your first trade"}. Gains count from there. The past minute and hour count while the market is open, so just after it opens they start from the close before, and the first one of a day includes what changed overnight. Cash you add or withdraw changes what it is worth, but it isn't a gain or a loss. ` +
      (daily ? "Each day has its closing price, and the newest point follows the latest prices." : `Times are New York time, during US market hours. ${r.size === "1m" ? "Yahoo only keeps 1-minute prices for about a week. " : ""}Each point is the end of its ${r.size === "1m" ? "minute" : "hour"}, and the newest one follows the latest prices.`) +
      (r.abroad ? " Exchange rates change once a day here." : "") + (r.others ? " Bonds, options and money in other currencies get one price a day, at the end of the day." : "") +
      (r.daily_only.length ? ` There are no ${r.size === "1m" ? "1-minute" : "hourly"} prices for ${r.daily_only.join(", ")}, so their closing prices are used.` : "") +
      (r.missing.length ? ` No prices found for ${r.missing.join(", ")}, so the price you last traded at is used.` : "");
  }

  // Asked for when the section is on screen. If something changes while it isn't, it catches up when it comes back
  let latest = 0, seen = false, stale = true;
  const again = retry(() => update());
  async function update() {
    if (!seen) return stale = true;
    stale = false;
    const id = ++latest;
    if (!shown || shown.size !== size || shown.period !== rangeNow()) $("ptMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/portfolio-time?size=${size}&period=${rangeNow()}`);
      if (id !== latest) return;
      again.worked();
      draw(r);
      $("ptMsg").textContent = `Updated at ${clock()}`;
    } catch (e) {
      if (id !== latest) return;
      $("ptMsg").textContent = `Couldn't update the graph at ${clock()}: ${e.message}`;
      if (shown) [size, ranges[shown.size]] = [shown.size, shown.period];    // the buttons say again what is on the graph
      drawPick();
      again.failed();
    }
  }

  $("ptSizes").onclick = e => {
    if (!e.target.dataset.step || e.target.dataset.step === size) return;
    size = e.target.dataset.step;
    pick();
    update();
  };
  $("ptRange").onchange = () => { ranges[size] = $("ptRange").value; pick(); update(); };
  $("ptOf").onclick = e => {
    if (!e.target.dataset.of) return;
    of = e.target.dataset.of;
    pick();
    if (shown?.points.length) draw(shown);
  };
  drawPick();
  new IntersectionObserver(([box]) => {
    seen = box.isIntersecting;
    if (seen && stale) update();
  }, {rootMargin: "300px"}).observe($("ptPick"));    // a folded section hides it
  for (const event of ["autorefresh", "traded", "cashchanged"]) document.addEventListener(event, update);
})();
