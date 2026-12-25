// The Bonds tab: yield curves, credit spreads, a finder for single bonds and a calculator. my_bonds.js adds the bonds you own,
// and exchange.js the box to buy one.
// Uses $, api, newChart, ink, table, addClear, safe, day, fixed, tone and bringUp from index.html.
const bonds = (() => {
  const panel = $("panel-bonds");
  const BLUE = "#338ced", ORANGE = "#e76624", TEAL = "#3bb0b0", PINK = "#d31763", GRAY = "#8ea3b5";    // the first four are checked for color blindness on both backgrounds
  const rate = (v, digits = 2) => v == null ? "n/a" : `${fixed(v, digits)}%`;
  const points = (v, digits = 2) => v == null ? "n/a" : `${v > 0 ? "+" : ""}${fixed(v, digits)}`;
  const length = y => y < 0.99 ? `${Math.round(y * 12)} month${Math.round(y * 12) === 1 ? "" : "s"}` : `${+y.toFixed(1)} year${+y.toFixed(1) === 1 ? "" : "s"}`;
  const short = y => y < 0.99 ? `${Math.round(y * 12)}m` : `${y}y`;

  panel.insertAdjacentHTML("beforeend", `<style>
    #panel-bonds .bondPlot{position:relative;height:280px;touch-action:pan-y}
    #panel-bonds .bondPlot svg{display:block;width:100%;height:100%;overflow:visible}
    #panel-bonds .bondPlot text{fill:var(--dim);font-size:12px}
    #panel-bonds .bondPlot .label{fill:var(--text)}
    #panel-bonds .bondPlot .grid{stroke:var(--grid)}
    #panel-bonds .bondPlot .zero{stroke:var(--edge)}
    #panel-bonds .bondPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:16px 32px}
    #panel-bonds .bondPair>div{min-width:0}
    #panel-bonds .bondPair h3{margin-top:12px}
    #panel-bonds .bondLine{height:280px}
    #panel-bonds [role=status]{min-height:20px;margin:8px 0;color:var(--dim)}
    #panel-bonds .facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
    #panel-bonds .wide{overflow-x:auto}
    #panel-bonds td small{display:block;color:var(--dim)}
    #panel-bonds .plain[data-more]{margin-top:10px}
    #bondOut [hidden]{display:none!important}#bondNone{margin:12px 0}#bondFound .buyBond{padding:2px 8px;font-size:12px;line-height:20px}
    #bondFound{min-width:880px}#bondFound td:first-child{max-width:260px}#bondFound .link,#mineBonds .link{text-align:left}
    #bondFind .dot{cursor:pointer}
    #bondTheory{min-width:460px}
  </style>`);

  // ---------------------------------------------------------------- drawing
  // A box with an SVG that is drawn again when its width changes, and the line below it with what you point at.
  // draw(W, H) gives the drawing. point(x, y) gives the text for a place, or nothing
  function plot(box, name) {
    const made = {draw: null, point: null, idle: "", again() {
      const W = box.clientWidth, H = box.clientHeight;
      if (!made.draw || !W) return;
      box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${name}">${made.draw(W, H)}<g class="mark" pointer-events="none"></g></svg>`;
      read("");
    }, mark: html => { const g = box.querySelector(".mark"); if (g) g.innerHTML = html; }};
    const line = box.nextElementSibling;
    const read = text => { line.textContent = text || made.idle; if (!text) made.mark(""); };
    box.onpointermove = e => { const at = box.getBoundingClientRect(); if (made.point) read(made.point(e.clientX - at.left, e.clientY - at.top)); };
    box.onpointerleave = () => read("");
    new ResizeObserver(made.again).observe(box);
    return made;
  }
  function ticks(low, high, count) {
    const raw = (high - low) / count || 1, size = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * size).find(s => s >= raw * 0.999);
    const found = [];
    for (let v = Math.ceil(low / step - 1e-9) * step; v <= high + 1e-9; v += step) found.push(Math.abs(v) < 1e-9 ? 0 : v);
    return found;
  }
  const LEFT = 48, RIGHT = 16, TOP = 12, BOTTOM = 28;
  // The scales of a drawing and its horizontal lines. x is a function from 0 to 1, y a [low, high]
  function frame(W, H, y, write, count = 5) {
    const up = v => H - BOTTOM - (v - y[0]) / (y[1] - y[0] || 1) * (H - TOP - BOTTOM);
    return {up, across: part => LEFT + part * (W - LEFT - RIGHT), grid: ticks(...y, count).map(v => `<line class="${v ? "grid" : "zero"}" x1="${LEFT}" x2="${W - RIGHT}" y1="${up(v)}" y2="${up(v)}"/><text x="${LEFT - 8}" y="${up(v) + 4}" text-anchor="end">${write(v)}</text>`).join("") + plotBox(LEFT, TOP, W - RIGHT, H - BOTTOM)};
  }
  const path = (spots, color, look = "") => spots.length ? `<path d="M${spots.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L")}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" ${look}/>` : "";
  const dot = (x, y, color, r = 4) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" fill="${color}" stroke="var(--panel)" stroke-width="2"/>`;
  // A column with a round end away from its base
  function column(x, wide, from, to, color) {
    const r = Math.min(4, Math.abs(to - from), wide / 2), down = to > from ? -1 : 1;
    return Math.abs(to - from) < 0.5 ? "" : `<path d="M${x} ${from}V${to + down * r}Q${x} ${to} ${x + r} ${to}H${x + wide - r}Q${x + wide} ${to} ${x + wide} ${to + down * r}V${from}Z" fill="${color}"/>`;
  }
  const near = (list, value) => list.reduce((best, v, i) => Math.abs(v - value) < Math.abs(list[best] - value) ? i : best, 0);
  const upright = (x, H) => `<line x1="${x}" x2="${x}" y1="${TOP}" y2="${H - BOTTOM}" stroke="var(--dim)" stroke-dasharray="4 4"/>`;
  // The names below a drawing, each with a line above it. Leaves out names that would run into the one before
  function names(spots, H, room = 30) {
    let last = -Infinity;
    return spots.map(([x, text]) => x - last < room ? "" : (last = x, `<line class="grid" x1="${x}" x2="${x}" y1="${TOP}" y2="${H - BOTTOM}"/><text x="${x}" y="${H - 8}" text-anchor="middle">${text}</text>`)).join("");
  }
  const keyOf = list => list.map(([name, color, look = ""]) => `<span><i class="${look}" style="${look === "dashed" ? "border-color" : "background"}:${color}"></i>${name}</span>`).join("");

  // A chart over time. The answer draws lines, [{name, color, rows: [[day, value], ...]}, ...], and names them with about, see graphs.lines
  function timeline(box, label, write) {
    const chart = newChart(box, {label, axis: write});
    const line = box.nextElementSibling;
    let lines = [];
    chart.subscribeCrosshairMove(e => {
      const time = typeof e.time === "string" ? e.time : e.time ? `${e.time.year}-${String(e.time.month).padStart(2, "0")}-${String(e.time.day).padStart(2, "0")}` : null;
      line.textContent = say(time);
    });
    const say = time => {
      const parts = lines.map(l => { const row = time ? l.rows.findLast(([d]) => d <= time) : l.rows.at(-1); return row && [l.name, row]; }).filter(Boolean);
      return parts.length ? `${time ? day(time) : `Latest, ${day(parts[0][1][0])}`}: ${parts.map(([name, row]) => `${name ? `${name} ` : ""}${write(row[1])}`).join(", ")}` : "";
    };
    return (sets, about) => {
      graphs.add(box, () => graphs.lines(about, sets.map(s => ({name: s.name || about.name, points: s.rows}))));
      lines.forEach(l => chart.removeSeries(l.series));
      lines = sets.map(s => {
        const series = chart.addLineSeries({color: s.color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, priceFormat: {type: "custom", minMove: 0.01, formatter: write}});
        const rows = s.rows.filter(([, v]) => v != null);
        series.setData(rows.map(([time, value]) => ({time, value})));
        if (s.average != null) series.createPriceLine({price: s.average, color: ink(GRAY), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "middle"});
        return {...s, series, rows};
      });
      chart.timeScale().fitContent();
      line.textContent = say(null);
    };
  }

  // Runs work when the tab is open: the first time, after a problem, and again once it is older than fresh milliseconds.
  // The lists and yields come out once a day, so more often brings little
  const starts = [], renewals = [];
  const isOpen = () => panel.classList.contains("open");
  function whenOpen(message, work, fresh = 30 * 60 * 1000) {
    let at = 0, busy = null;
    const run = () => {
      if (busy || !isOpen() || Date.now() - at < fresh - 30 * 1000) return busy;
      return busy = work().then(() => at = Date.now(), e => message.textContent = `Couldn't load this at ${clock()}: ${e.message}`).finally(() => busy = null);
    };
    const again = async () => { await busy; at = 0; return run(); };
    starts.push(run);
    renewals.push(again);
    setTimeout(run);
    return again;
  }
  const renewAll = () => Promise.all(renewals.map(again => again()));
  addEventListener("hashchange", () => starts.forEach(run => run()));
  document.addEventListener("autorefresh", () => starts.forEach(run => run()));

  function section(html) {
    const made = document.createElement("section");
    made.innerHTML = html;
    panel.append(made);
    return made;
  }
  return {BLUE, ORANGE, TEAL, PINK, GRAY, LEFT, RIGHT, TOP, BOTTOM, rate, points, length, short, plot, ticks, frame, path, dot, column, near, upright, names, keyOf, timeline, whenOpen, renewAll, section};
})();

// ------------------------------------------------------------------ yield curves
(() => {
  const {BLUE, ORANGE, TEAL, PINK, rate, points, length, short, plot, frame, path, dot, column, near, upright, names, keyOf, timeline, whenOpen, renewAll, section} = bonds;
  const COLORS = {us: BLUE, ca: ORANGE, eu: TEAL, real: PINK};
  const box = section(`
    <div class="row listHead"><h2>Yield curves</h2><button type="button" id="bondsRefresh" class="plain">Refresh</button></div>
    <p>What governments pay to borrow, from one month to 30 years. Compare countries, or today with any day since 1962.</p>
    <div id="curveMsg" role="status">Loading the yields of every day since 1962. The first time takes about 10 seconds…</div>
    <div id="curveBody" hidden>
      <div class="facts" id="curveFacts"></div>
      <div class="row"><div class="picks" id="curvePicks" role="group" aria-label="Curves to show"></div>
        <label>Compare with <select id="curveThen"><option value="month">A month earlier</option><option value="year" selected>A year earlier</option>
          <option value="2020-08-04">August 2020, record low rates</option><option value="2007-07-02">July 2007, before the financial crisis</option><option value="1981-09-30">September 1981, record high rates</option>
          <option value="pick">Another day…</option><option value="">Nothing</option></select></label>
        <input type="date" id="curveDate" aria-label="Day to compare with" hidden></div>
      <div class="key" id="curveKey"></div>
      <div class="bondPlot" id="curvePlot"></div><div class="read"></div>
      <p id="curveSays"></p>
      <div class="bondPair">
        <div><h3 id="curveMoveTitle"></h3><div class="bondPlot" id="curveMoves" style="height:220px"></div><div class="read"></div></div>
        <div><h3>Yields over time</h3>
          <div class="row"><select id="curveCountry" aria-label="Country"></select><select id="curveYears" aria-label="Period"><option value="1">1 year</option><option value="5">5 years</option><option value="10" selected>10 years</option><option value="20">20 years</option><option value="0">All</option></select></div>
          <div class="key" id="curveLinesKey"></div><div class="bondLine" id="curveLines" style="height:180px"></div><div class="read"></div></div>
      </div>
      <details><summary>Show the numbers</summary><div class="wide"><table id="curveNumbers" aria-label="Yields by length"></table></div></details>
      <p class="note">A yield curve usually slopes up, because lenders want more for waiting longer. When short loans pay more than long ones the curve is inverted: investors expect rates to fall. That has often come before a recession, though not every time and with long delays.</p>
      <p class="note">"US, above inflation" is what inflation-protected Treasuries (TIPS) pay on top of inflation. The euro curve is that of the euro countries with the best credit rating, such as Germany. Canada's 30-year point is the Bank of Canada's long-term benchmark bond.</p>
      <p class="note" id="curveSource"></p>
    </div>`);
  const body = $("curveBody"), message = $("curveMsg");
  let found = [], chosen = setup.read("curves", ["us", "ca"]), request = 0;
  setup.boxes("curveThen", "curveDate", "curveYears");
  setup.later("curveCountry");
  $("curveDate").hidden = $("curveThen").value !== "pick";
  const main = plot($("curvePlot"), "Yield curves. The numbers are in the table below"), moves = plot($("curveMoves"), "Change of each yield");
  const lines = timeline($("curveLines"), "Yields of a few lengths over time", v => rate(v));
  const picked = () => found.filter(c => chosen.includes(c.code));
  const thenKey = () => ["month", "year"].includes($("curveThen").value) ? $("curveThen").value : "then";
  const then = c => $("curveThen").value ? c[thenKey()] || [] : [];
  const thenName = () => thenKey() !== "then" ? $("curveThen").selectedOptions[0].textContent.toLowerCase() : $("curveDate").value ? day($("curveDate").value) : "";
  const at = (rows, years) => rows.find(([y]) => y === years)?.[1] ?? null;
  const scale = years => (Math.sqrt(years) - Math.sqrt(1 / 12)) / (Math.sqrt(30) - Math.sqrt(1 / 12));    // short loans would sit on top of each other on a plain scale

  function drawFacts() {
    const us = found.find(c => c.code === "us"), real = found.find(c => c.code === "real");
    if (!us) return $("curveFacts").innerHTML = "";
    const tile = (name, now, before, write = rate, extra = "") => `<div>${name}<b>${write(now)}</b>${before == null || now == null ? "" : `${points(now - before)} points in a year`}${extra}</div>`;
    const gap = key => at(us[key], 10) == null || at(us[key], 2) == null ? null : at(us[key], 10) - at(us[key], 2);
    $("curveFacts").innerHTML = tile("US 2-year", at(us.now, 2), at(us.year, 2)) + tile("US 10-year", at(us.now, 10), at(us.year, 10)) + tile("US 30-year", at(us.now, 30), at(us.year, 30)) +
      tile("10-year minus 2-year", gap("now"), gap("year"), v => v == null ? "n/a" : `${points(v)} points`) +
      (real ? tile("US 10-year, above inflation", at(real.now, 10), at(real.year, 10)) + `<div>Inflation expected for 10 years<b>${rate(at(us.now, 10) - at(real.now, 10))}</b>The gap between the two 10-year yields</div>` : "");
  }

  function draw() {
    const list = picked(), past = thenName();
    $("curvePicks").innerHTML = found.map(c => `<button type="button" data-code="${c.code}" aria-pressed="${chosen.includes(c.code)}">${c.name}</button>`).join("");
    $("curveKey").innerHTML = keyOf([...list.map(c => [c.name, COLORS[c.code]]), ...(past ? [[past[0].toUpperCase() + past.slice(1), "var(--dim)", "dashed"]] : [])]);
    const all = list.flatMap(c => [...c.now, ...then(c)]), lengths = [...new Set(all.map(p => p[0]))].sort((a, b) => a - b);
    let place = null;
    main.idle = list.map(c => `${c.name} on ${day(c.day)}`).join(", ") + (list.length ? ". Point at the chart to see the yields." : "Pick a curve above.");
    main.draw = (W, H) => {
      if (!all.length) return "";
      const low = Math.min(...all.map(p => p[1])), high = Math.max(...all.map(p => p[1])), f = frame(W, H, [Math.floor(low * 2) / 2, Math.ceil(high * 2) / 2 || 0.5], v => rate(v, high - low < 3 ? 1 : 0));
      place = ([years, v]) => [f.across(scale(years)), f.up(v)];
      return f.grid + names(lengths.map(y => [f.across(scale(y)), short(y)]), H, 26) +
        list.map(c => path(then(c).map(place), COLORS[c.code], 'stroke-dasharray="5 4" opacity=".7"')).join("") +
        list.map(c => path(c.now.map(place), COLORS[c.code]) + c.now.map(p => dot(...place(p), COLORS[c.code])).join("")).join("");
    };
    main.point = x => {
      if (!place || !lengths.length) return "";
      const years = lengths[near(lengths.map(y => place([y, 0])[0]), x)], here = place([years, 0])[0];
      main.mark(upright(here, $("curvePlot").clientHeight) + list.filter(c => at(c.now, years) != null).map(c => dot(...place([years, at(c.now, years)]), COLORS[c.code], 6)).join(""));
      return `${length(years)}: ${list.map(c => `${c.name} ${rate(at(c.now, years))}${past && at(then(c), years) != null ? ` (${past} ${rate(at(then(c), years))})` : ""}`).join(", ")}`;
    };
    main.again();
    graphs.add($("curvePlot"), () => graphs.lines({title: `Yield curve${list.length === 1 ? ` of ${list[0].name}` : "s"}${past ? `, now and ${past}` : ""}`, y: "Yield, % a year", x: "Years until the loan ends", at: ["Years to maturity", "ratio"], kind: "yield", per: 100, chart: "scatter",
      about: list.map(c => [c.name, `Yields of ${day(c.day)}`]), source: list.map(c => `${c.source} (${c.name})`).join(", ")}, list.flatMap(c => [{name: c.name, points: c.now}, ...(past ? [{name: `${c.name}, ${past}`, points: then(c)}] : [])])));

    const first = list[0];
    const steps = first ? first.now.filter(([y]) => at(then(first), y) != null).map(([y, v]) => [y, v - at(then(first), y)]) : [];
    $("curveMoveTitle").textContent = first && past ? `${first.name}: change since ${past.replace(/ earlier$/, " ago")}` : "Change of each yield";
    let slot = null;
    moves.idle = steps.length ? "In percentage points." : past ? "There are no yields for that day." : "Pick a day to compare with.";
    moves.draw = (W, H) => {
      if (!steps.length) return "";
      const values = steps.map(s => s[1]), f = frame(W, H, [Math.min(0, ...values) * 1.15, Math.max(0, ...values) * 1.15 || 0.1], v => points(v, 1), 4);
      slot = i => f.across((i + 0.5) / steps.length);
      const wide = Math.min(24, (slot(1) - slot(0)) * 0.7);
      return names(steps.map(([y], i) => [slot(i), short(y)]), H, 26) + f.grid + steps.map(([, v], i) => column(slot(i) - wide / 2, wide, f.up(0), f.up(v), v < 0 ? "var(--up)" : "var(--down)")).join("");
    };
    moves.point = x => {
      if (!slot || !steps.length) return "";
      const [years, v] = steps[near(steps.map((_, i) => slot(i)), x)];
      return `${length(years)}: ${points(v)} points, from ${rate(at(then(first), years))} to ${rate(at(first.now, years))}`;
    };
    moves.again();
    graphs.add($("curveMoves"), () => !steps.length ? null : {title: $("curveMoveTitle").textContent, y: "Change, percentage points", x: "Length of the loan", chart: "column", plot: [1], source: first.source,
      columns: [["Length", "text"], ["Change in percentage points", "number"], ["Yield then", "yield"], ["Yield now", "yield"]], rows: () => steps.map(([years, v]) => [length(years), v, at(then(first), years) / 100, at(first.now, years) / 100])});

    $("curveSays").textContent = list.map(c => {
      const start = c.now.find(([y]) => y >= 0.25), end = c.now.findLast(([y]) => y <= 10);
      if (!start || !end || end[0] <= start[0]) return "";
      const slope = end[1] - start[1], two = at(c.now, 2);
      const shape = slope < -0.1 ? "is inverted" : slope < 0.25 ? "is almost flat" : "slopes up", gap = two != null && end[0] === 10 && c.code !== "real" ? end[1] - two : null;
      return `${c.name}'s curve ${shape}: ${length(end[0])} pays ${fixed(Math.abs(slope), 2)} points ${slope < 0 ? "less" : "more"} than ${length(start[0])}${gap != null && gap < 0 && slope >= 0 ? ", but less than 2 years" : ""}.`;
    }).join(" ").replace("United States's", "The US").replaceAll("US, above inflation's", "The inflation-protected").replace("Euro area's", "The euro area's");
    table($("curveNumbers"), ["Length", ...list.flatMap(c => [safe(c.name), ...(past ? [safe(past[0].toUpperCase() + past.slice(1))] : [])])],
      lengths.map(y => `<tr><td>${length(y)}</td>${list.map(c => `<td>${at(c.now, y) == null ? "" : rate(at(c.now, y))}</td>${past ? `<td>${at(then(c), y) == null ? "" : rate(at(then(c), y))}</td>` : ""}`).join("")}</tr>`), "Pick a curve above.");
  }

  async function load() {
    const value = $("curveThen").value, date = value === "pick" ? $("curveDate").value : value, id = ++request;
    const r = await api(`/api/bonds/curves${/^\d{4}-/.test(date) ? `?day=${date}` : ""}`);
    if (id !== request) return;
    found = r.countries;
    message.textContent = r.failed.length ? `No answer for ${r.failed.join(" and ")}, so that curve is missing or older.` : "";
    body.hidden = false;
    const before = $("curveCountry").value || "us";
    $("curveCountry").replaceChildren(...found.map(c => new Option(c.name, c.code, c.code === before, c.code === before)));
    $("curveSource").textContent = `Sources: ${found.map(c => `${c.source} (${c.name}, since ${c.first.slice(0, 4)})`).join(", ")}.`;
    drawFacts();
    draw();
  }
  const say = e => message.textContent = `Couldn't load this: ${e.message}`;
  $("curvePicks").onclick = e => {
    const code = e.target.dataset.code;
    if (!code) return;
    chosen = chosen.includes(code) ? chosen.filter(c => c !== code) : [...chosen, code];
    setup.keep("curves", chosen);
    draw();
    $("curvePicks").querySelector(`[data-code=${code}]`).focus();
  };
  $("curveThen").onchange = () => {
    const value = $("curveThen").value;
    $("curveDate").hidden = value !== "pick";
    if (/^\d/.test(value)) $("curveDate").value = value;
    if (value === "pick" || /^\d/.test(value)) load().catch(say);
    else draw();
  };
  $("curveDate").onchange = () => { if ($("curveDate").value) load().catch(say); };
  $("curveDate").max = new Date().toISOString().slice(0, 10);
  $("curveDate").min = "1962-01-10";

  const LINES = [BLUE, ORANGE, TEAL, PINK];
  let asked = 0;
  async function loadLines() {
    const id = ++asked, r = await api(`/api/bonds/history?country=${$("curveCountry").value}&years=${$("curveYears").value}`);
    if (id !== asked) return;
    const sets = Object.entries(r.values).sort((a, b) => a[0] - b[0]).map(([years, values], i) => ({name: length(Number(years)), color: LINES[i], rows: r.days.map((d, n) => [d, values[n]])}));
    $("curveLinesKey").innerHTML = keyOf(sets.map(s => [s.name, s.color]));
    const place = $("curveCountry").selectedOptions[0].textContent, years = Number($("curveYears").value);
    lines(sets, {title: `Yields of ${place} over time, ${years ? `past ${years} year${years > 1 ? "s" : ""}` : "all years"}`, y: "Yield, % a year", kind: "yield", per: 100, source: found.find(c => c.code === $("curveCountry").value)?.source});
  }
  $("curveCountry").onchange = $("curveYears").onchange = () => loadLines().catch(say);
  whenOpen(message, async () => { await load(); await loadLines(); });
  $("bondsRefresh").onclick = async () => {
    $("bondsRefresh").disabled = true;
    await renewAll();
    $("bondsRefresh").disabled = false;
  };
})();

// ------------------------------------------------------------------ credit spreads
(() => {
  const {BLUE, ORANGE, rate, points, plot, timeline, whenOpen, section, keyOf} = bonds;
  const MEANS = {AAA: "Safest", AA: "Very safe", A: "Safe", BBB: "Lowest investment grade", BB: "Highest high yield", B: "Risky", "CCC or lower": "Close to default"};
  section(`
    <h2>Credit spreads</h2>
    <p>How much more US-dollar company bonds pay than government bonds, by credit rating. Spreads widen when investors worry about defaults.</p>
    <div id="spreadMsg" role="status">Loading the spreads. The first time takes about 15 seconds…</div>
    <div id="spreadBody" hidden>
      <div class="bondPair" id="spreadPair">
        <div><h3 id="spreadRangeTitle"></h3><div class="key">${keyOf([["Now", BLUE, "block"], ["A year earlier", "var(--text)"], ["Lowest to highest", "var(--edge)", "block"]])}</div>
          <div class="bondPlot" id="spreadRange" style="height:300px"></div><div class="read"></div></div>
        <div><h3>Over time</h3><select id="spreadLine" aria-label="Which bonds"></select><div class="bondLine" id="spreadChart" style="margin-top:8px"></div><div class="read"></div></div>
      </div>
      <p id="spreadSays"></p>
      <div class="wide"><table id="spreadNumbers" aria-label="Spreads by rating" style="min-width:640px"></table></div>
      <h3>By industry</h3>
      <div class="row"><select id="industryPick" aria-label="Which companies"><option value="us">US-dollar bonds, investment grade</option><option value="canada">Canadian-dollar bonds</option></select></div>
      <div id="industryMsg" role="status">Loading the prices of single bonds…</div>
      <div class="bondPlot" id="industryPlot"></div><div class="read"></div>
      <p class="note">The spreads by rating are those of ICE BofA's bond indexes, which FRED may only show for the past three years. For a longer view, the list has Moody's spreads over the 10-year Treasury. They are for bonds of 20 years and more, so they aren't the same thing. The scale of the first chart is stretched at the safe end, because the riskiest spreads are more than ten times as wide.</p>
      <p class="note">The industries come from single bonds in iShares funds: the spread in the middle, with as many bonds above it as below. An industry shows when it has 15 bonds or more.</p>
    </div>`);
  const message = $("spreadMsg"), range = plot($("spreadRange"), "Spread of each rating now, a year earlier and its range. The numbers are in the table below"), bars = plot($("industryPlot"), "Spread by industry");
  const line = timeline($("spreadChart"), "Spread over time", v => `${fixed(v, 2)}`);
  let found = null, industries = null, ratings = [];
  // One range for both charts and the table. It offers what the line in the right chart can fill, which for Moody's is decades
  const years = timeRanges.make("spreads", $("spreadPair"), {all: "All years there are", draw: () => drawSpreads()});

  function drawSpreads() {
    const own = years.cut(found.lines[$("spreadLine").value]), last = own.at(-1)[0];
    ratings = found.rows.map(r => {
      const line = found.lines[r.name], used = years.used === "all" ? line : line.slice(timeRanges.startOf(line, timeRanges.since(last, years.used))), values = used.map(p => p[1]), sorted = values.toSorted((a, b) => a - b);
      return {...r, low: sorted[0], high: sorted.at(-1), since: used[0][0], wider: values.filter(v => v < r.now).length / values.length, middle: sorted[Math.floor(sorted.length / 2)]};
    });
    $("spreadRangeTitle").textContent = `Now, and the range since ${day(ratings[0].since)}`;
    drawRange();
    drawLine(own);
    drawNumbers();
  }
  function drawRange() {
    const rows = ratings.filter(r => !r.group), top = Math.max(...rows.map(r => r.high));
    let slot = 1;
    range.idle = "In percentage points above government bonds. Point at a rating for its numbers.";
    range.draw = (W, H) => {
      // A square root keeps the safe ratings readable next to the riskiest, whose spreads are more than ten times as wide
      const left = 96, x = v => left + Math.sqrt(v / top) * (W - left - 56), marks = [0, 0.5, 2, 5, 10, 15].filter(v => v <= top);
      slot = (H - 28) / rows.length;
      return plotBox(left, 0, W - 1, H - 28, marks.map(x)) + marks.map(v => `<text x="${x(v)}" y="${H - 8}" text-anchor="middle">${v}</text>`).join("") + rows.map((r, i) => {
        const y = slot * (i + 0.5);
        return `<text class="label" x="${left - 10}" y="${y + 4}" text-anchor="end">${r.name}</text><rect x="${x(r.low)}" y="${y - 5}" width="${x(r.high) - x(r.low)}" height="10" rx="4" fill="var(--edge)" opacity=".6"/>` +
          (r.year == null ? "" : `<line x1="${x(r.year)}" x2="${x(r.year)}" y1="${y - 9}" y2="${y + 9}" stroke="var(--text)" stroke-width="2"/>`) +
          `<circle cx="${x(r.now)}" cy="${y}" r="5" fill="${BLUE}" stroke="var(--panel)" stroke-width="1.5"/><text class="label" x="${x(r.high) + 10}" y="${y + 4}">${fixed(r.now, 2)}</text>`;
      }).join("");
    };
    range.point = (_, y) => { const r = rows[Math.floor(y / slot)]; return r ? `${r.name}: ${fixed(r.now, 2)} points now, ${r.year == null ? "" : `${fixed(r.year, 2)} a year earlier, `}between ${fixed(r.low, 2)} and ${fixed(r.high, 2)} since ${day(r.since)}` : ""; };
    range.again();
    graphs.add($("spreadRange"), () => ({title: `Credit spreads by rating, now and since ${day(rows[0].since)}`, y: "Spread over government bonds, percentage points", x: "Credit rating", chart: "column", plot: [1, 2, 3, 4], source: "ICE BofA bond indexes, from FRED",
      columns: [["Rating", "text"], ["Now", "number"], ["A year earlier", "number"], ["Lowest", "number"], ["Highest", "number"], ["Range since", "date"]], rows: () => rows.map(r => [r.name, r.now, r.year, r.low, r.high, r.since])}));
  }
  function drawLine(rows) {
    const name = $("spreadLine").value, known = ratings.find(r => r.name === name), values = rows.map(r => r[1]).toSorted((a, b) => a - b);
    line([{name: "", color: BLUE, rows, average: known ? known.middle : values[Math.floor(values.length / 2)]}], {name: "Spread", title: `Credit spread over time: ${$("spreadLine").selectedOptions[0].textContent}${years.past && `, ${years.past}`}`, y: "Spread over government bonds, percentage points",
      source: /^Moody/.test(name) ? "Moody's, from FRED" : "ICE BofA bond indexes, from FRED"});
  }
  function drawIndustries() {
    if (!industries) return;
    const rows = industries[$("industryPick").value], {ticks: marks, high: most, digits} = roundTicks(0, Math.max(...rows.map(r => r.spread)));
    $("industryPlot").style.height = `${rows.length * 26 + 24}px`;
    bars.idle = `In percentage points, ${day(industries.day)}.`;
    bars.draw = W => {
      const left = Math.min(230, W * 0.45), wide = W - left - 56;
      const x = v => left + v / most * wide, tall = rows.length * 26;
      return plotBox(left, 0, W - 1, tall, marks.map(x)) + marks.map(v => `<text x="${x(v)}" y="${tall + 17}" text-anchor="middle">${fixed(v, digits)}</text>`).join("") + rows.map((r, i) => `<text class="label" x="${left - 10}" y="${i * 26 + 17}" text-anchor="end">${safe(r.name.length > left / 7.2 ? `${r.name.slice(0, left / 7.2 - 2)}…` : r.name)}</text>
        <path d="M${left} ${i * 26 + 6}h${Math.max(0, r.spread / most * wide - 4)}q4 0 4 4v6q0 4 -4 4h${-Math.max(0, r.spread / most * wide - 4)}z" fill="${$("industryPick").value === "us" ? BLUE : ORANGE}"/><text class="label" x="${left + Math.max(4, r.spread / most * wide) + 8}" y="${i * 26 + 17}">${fixed(r.spread, 2)}</text>`).join("");
    };
    bars.point = (_, y) => { const r = rows[Math.floor(y / 26)]; return r ? `${r.name}: ${fixed(r.spread, 2)} points, the middle of ${r.count} bonds` : ""; };
    bars.again();
    graphs.add($("industryPlot"), () => ({title: `Credit spread by industry, ${$("industryPick").selectedOptions[0].textContent}`, y: "Industry", x: "Spread over government bonds, percentage points", about: [["Prices of", day(industries.day)]], chart: "bar", plot: [1],
      source: "Single bonds in iShares funds", columns: [["Industry", "text"], ["Middle spread, percentage points", "number"], ["Bonds counted", "number"]], rows: () => rows.map(r => [r.name, r.spread, r.count])}));
  }
  setup.later("spreadLine");
  setup.boxes("industryPick");
  $("spreadLine").onchange = drawSpreads;
  $("industryPick").onchange = drawIndustries;

  whenOpen(message, async () => {
    found = await api("/api/bonds/spreads");
    message.textContent = found.failed ? "FRED didn't send all of them, so some are missing or older." : "";
    $("spreadBody").hidden = false;
    const line = $("spreadLine").value;
    $("spreadLine").replaceChildren(...Object.keys(found.lines).map(n => new Option(/^Moody/.test(n) || /^All/.test(n) ? n : `Rated ${n}`, n)));
    if (found.lines[line]) $("spreadLine").value = line;
    drawSpreads();
  });
  function drawNumbers() {
    const all = ratings.find(r => r.name === "All high yield");
    if (all) $("spreadSays").textContent = `High-yield bonds pay ${fixed(all.now, 2)} points over Treasuries, wider than on ${Math.round(all.wider * 100)}% of days since ${day(all.since)}. ` +
      (all.wider > 0.8 ? "Investors are more worried than usual for that time." : all.wider < 0.2 ? "Investors are calmer than usual for that time." : "That is within the usual range of that time.");
    const move = (now, then) => then == null ? "<td>n/a</td>" : `<td>${points(now - then)}</td>`;
    table($("spreadNumbers"), ["Rating", "Yield", "Spread", "In a month", "In a year", `Lowest since ${day(ratings[0].since)}`, `Highest since ${day(ratings[0].since)}`], ratings.map(r =>
      `<tr><td>${r.name}${MEANS[r.name] ? `<small>${MEANS[r.name]}</small>` : ""}</td><td>${rate(r.yield)}</td><td>${fixed(r.now, 2)}</td>${move(r.now, r.month)}${move(r.now, r.year)}<td>${fixed(r.low, 2)}</td><td>${fixed(r.high, 2)}</td></tr>`));
  }
  whenOpen($("industryMsg"), async () => {
    industries = await api("/api/bonds/industries");
    $("industryMsg").textContent = "";
    drawIndustries();
  });
})();

// ------------------------------------------------------------------ finding a bond
(() => {
  const {BLUE, ORANGE, TEAL, PINK, GRAY, rate, points, plot, frame, path, names, keyOf, ticks, whenOpen, section} = bonds;
  const GROUPS = {"A or better": BLUE, BBB: TEAL, BB: ORANGE, "B or lower": PINK};    // any other bond is gray
  const KINDS = {company: "US dollar, investment grade companies", "high yield": "US dollar, high yield companies", usd: "US dollar, companies and Treasuries", treasury: "US Treasuries", tips: "US Treasuries, inflation-protected (TIPS)",
    "canada government": "Canadian dollar, governments", "canada company": "Canadian dollar, companies"};
  section(`
    <h2>Find a bond</h2>
    <p>Prices and yields of about 15,000 single bonds of governments and companies. Click <b>Buy</b> to buy one with paper money, or its name to see what it pays. Both open it in the calculator below.</p>
    <form id="bondForm" class="row">
      <label>Who issued it, or CUSIP<input id="bondText" data-suggest autocomplete="off" placeholder="e.g. Apple"></label>
      <label>Kind<select id="bondKind">${Object.entries(KINDS).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
      <label id="bondGroupBox">Rating<select id="bondGroup"><option value="">Any</option>${[...Object.keys(GROUPS), "Investment grade"].map(g => `<option value="${g}">${g === "Investment grade" ? "BBB or better, group unknown" : g}</option>`).join("")}</select></label>
      <label>Matures in<select id="bondLength"><option value="0,200">Any time</option><option value="0,3">Less than 3 years</option><option value="3,7">3 to 7 years</option><option value="7,12">7 to 12 years</option><option value="12,200">12 years or more</option></select></label>
      <label>Yield at least, %<input id="bondLeast" type="number" step="0.1" min="0" max="100" style="width:110px"></label>
      <label>Order<select id="bondSort"><option value="size">Most held first</option><option value="yield">Highest yield</option><option value="spread">Widest spread</option><option value="maturity">Matures soonest</option><option value="price">Lowest price</option><option value="name">Name</option></select></label>
      <button>Find bonds</button>
    </form>
    <div id="bondMsg" role="status">Loading the lists of bonds. The first time takes some seconds…</div>
    <div id="bondOut" hidden>
      <div class="key" id="bondKey"></div>
      <div class="bondPlot" id="bondFind" style="height:340px"></div><div class="read"></div>
      <div id="bondNone" hidden></div>
      <div class="wide"><table id="bondFound"></table></div>
      <button type="button" class="plain" id="bondMore" data-more>Show more</button>
      <p class="note">The prices are what iShares reckons each bond in its funds was worth on the last evening. They aren't offers: a broker's price differs, often by half a point or more for a small amount. Bonds that no iShares fund holds, most municipal ones for example, aren't here.</p>
      <p class="note">The yield counts on the worst case for you, such as the company repaying the bond early. The lists stop at 50%, so a yield of 50% means 50% or more: investors expect a default. The yield of inflation-protected bonds comes on top of inflation.</p>
      <p class="note">Exact ratings such as AA− are sold by the rating agencies. The group here comes from the iShares funds that hold only A or better, BBB or BB bonds. With "likely", it is the group of the same issuer's other bonds. The spread compares a bond with a government bond that matures at the same time.</p>
    </div>`);
  const message = $("bondMsg"), chart = plot($("bondFind"), "Yield and years to maturity of the bonds found. The table below has the numbers");
  let rows = [], asked = 0, last = "", spots = [];
  const colorOf = g => GROUPS[g] || GRAY;
  const kindOf = b => b.kind === "treasury" ? "US Treasury" : b.kind === "tips" ? "Inflation-protected" : b.sector;

  function draw(r) {
    const shownGroups = new Set(r.dots.map(d => d[4]));
    const kind = $("bondKind").value, curve = kind === "tips" ? "Treasuries above inflation" : kind.startsWith("canada") ? "Government of Canada yield curve" : "Treasury yield curve";
    const others = kind === "treasury" || kind === "tips" ? "Each bond" : kind === "canada government" ? "Canada, provinces and cities" : kind.startsWith("canada") ? "Each bond" : kind === "usd" ? "Treasuries, and companies whose group isn't known" : "BBB or better, group unknown";
    $("bondKey").innerHTML = keyOf([...Object.entries(GROUPS).filter(([g]) => shownGroups.has(g)).map(([g, c]) => [g, c, "block"]), ...([...shownGroups].some(g => !GROUPS[g]) ? [[others, GRAY, "block"]] : []), [curve, "var(--text)", "dashed"]]);
    const most = r.dots.length ? Math.min(40, Math.max(3, ...r.dots.map(d => d[2]))) : 30, yields = r.dots.map(d => d[3]).toSorted((a, b) => a - b);
    // The few bonds near default would press all others flat, so they sit on the upper edge
    const cap = yields.length ? Math.min(yields.at(-1), Math.max(yields[Math.floor(yields.length * 0.98)] * 1.15, 6)) : 8;
    chart.idle = `${r.count > r.dots.length ? `${r.dots.length.toLocaleString("en-US")} of the ${r.count.toLocaleString("en-US")} bonds, evenly chosen. ` : ""}Click a dot to open the bond.` + (yields.at(-1) > cap ? ` Yields above ${rate(cap, 0)} sit on the upper edge.` : "") + (r.dots.some(d => d[2] > 40) ? " Maturities beyond 40 years sit on the right edge." : "");
    chart.draw = (W, H) => {
      const low = Math.min(yields[0] ?? 0, ...r.curve.map(p => p[1])), f = frame(W, H, [Math.max(-1, Math.floor(low - 0.3)), cap], v => rate(v, 0)), x = y => f.across(Math.min(y, most) / most);
      spots = r.dots.map(d => [x(d[2]), f.up(Math.min(d[3], cap)), d]);
      const lengths = ticks(0, most, W < 500 ? 4 : 8);
      return f.grid + names(lengths.map(y => [x(y), y === 0 ? "0" : `${y}y`]), H) + spots.map(([cx, cy, d]) => `<circle class="dot" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="3.5" fill="${colorOf(d[4])}" opacity=".65"/>`).join("") +
        path(r.curve.filter(p => p[0] <= most).map(([y, v]) => [x(y), f.up(v)]), "var(--text)", 'stroke-dasharray="6 4"');
    };
    const closest = (x, y) => { let best = null, near = 16 ** 2; for (const s of spots) { const d = (s[0] - x) ** 2 + (s[1] - y) ** 2; if (d < near) [near, best] = [d, s]; } return best; };
    chart.point = (x, y) => {
      const s = closest(x, y);
      chart.mark(s ? `<circle cx="${s[0]}" cy="${s[1]}" r="7" fill="none" stroke="var(--text)" stroke-width="2"/>` : "");
      return s ? `${s[2][1]}: ${rate(s[2][3])}, matures in ${fixed(s[2][2], 1)} years${s[2][4] ? `, ${s[2][4]}` : ""}` : "";
    };
    graphs.add($("bondFind"), () => !r.dots.length ? null : {title: `Yield and years to maturity: ${KINDS[kind]}`, y: "Yield, % a year", x: "Years to maturity", about: [["Prices of", day(r.day)], ["Bonds shown", `${r.dots.length.toLocaleString("en-US")} of ${r.count.toLocaleString("en-US")} found`]],
      chart: "scatter", plot: [1], source: "Bonds in iShares funds", columns: [["Years to maturity", "ratio"], ["Yield", "yield"], ["Bond", "text"], ["Rating", "text"], [curve, "yield"]],
      rows: () => [...r.dots.map(d => [d[2], d[3] / 100, d[1], d[4] || "Not known", null]), ...r.curve.map(([y, v]) => [y, null, curve, null, v / 100])]});
    $("bondFind").onclick = e => { const at = $("bondFind").getBoundingClientRect(), s = closest(e.clientX - at.left, e.clientY - at.top); if (s) open(s[2][0]); };
    chart.again();
  }
  function drawRows(count) {
    table($("bondFound"), ["Bond", "", "Coupon", "Matures", "Price", "Yield", "Current yield", "Spread", "Duration", "Rating"], rows.map(b => `<tr><td><button type="button" class="link" data-id="${b.id}">${safe(b.name)}</button><small>${safe(kindOf(b))}</small></td>
      <td>${b.problem ? `<small title="${safe(b.problem)}">Can't be bought</small>` : `<button type="button" class="buyBond" data-buy="${b.id}" aria-label="Buy ${safe(b.name)}, ${rate(b.coupon)}, ${day(b.maturity)}">Buy</button>`}</td><td>${rate(b.coupon)}</td><td>${day(b.maturity)}</td><td>${fixed(b.price, 2)}</td><td>${rate(b.yield)}</td><td>${rate(b.current)}</td><td>${b.spread == null ? "n/a" : points(b.spread)}</td><td>${b.duration == null ? "n/a" : `${fixed(b.duration, 1)} years`}</td>
      <td>${b.group === "Investment grade" ? "BBB or better" : b.group || ""}${b.likely ? "<small>likely</small>" : ""}</td></tr>`), "No bonds fit.");
    $("bondMore").hidden = rows.length >= count;
  }
  function choices() {
    const [low, high] = $("bondLength").value.split(","), rated = ["usd", "company", "high yield"].includes($("bondKind").value);
    return {kind: $("bondKind").value, group: rated ? $("bondGroup").value : "", low, high, ...($("bondLeast").value && {least: $("bondLeast").value})};
  }
  // The list under the box, which search.js shows: only what finds bonds with the other choices as they are
  $("bondText").suggest = {
    find: async text => (await api(`/api/bonds/suggest?${new URLSearchParams({...choices(), text})}`)).map(s => ({symbol: s.text, name: s.about, exchange: s.about ? "" : `${s.count.toLocaleString("en-US")} bond${s.count === 1 ? "" : "s"}`})),
    nothing: text => `No bonds from "${text}" with your other choices. Press Enter to see why`
  };
  async function find(more = false) {
    const id = ++asked;
    if (!more) last = new URLSearchParams({...choices(), text: $("bondText").value, sort: $("bondSort").value});
    const r = await api(`/api/bonds/find?${last}${more ? `&more=${rows.length}` : ""}`);
    if (id !== asked) return;
    rows = more ? [...rows, ...r.rows] : r.rows;
    said(r);
    $("bondOut").hidden = false;
    drawRows(r.count);
    drawNone(r.nothing);
    if (!more) draw(r);
  }
  // What to try when nothing was found
  function drawNone(why) {
    const text = $("bondText").value.trim(), count = n => `${n.toLocaleString("en-US")} bond${n === 1 ? "" : "s"}`;
    $("bondNone").hidden = !why;
    for (const el of [$("bondFind"), $("bondKey"), $("bondFind").nextElementSibling]) el.hidden = !!why;
    $("bondFound").closest(".wide").hidden = !!why;
    if (!why) return;
    const other = why.others.map(([kind, n]) => `<button type="button" class="plain" data-kind="${kind}">${KINDS[kind]}: ${count(n)}</button>`).join("");
    $("bondNone").innerHTML = why.same ? `<p>${count(why.same)} from “${safe(text)}” ${why.same === 1 ? "is" : "are"} here, but not with your other conditions.</p><div class="row"><button type="button" class="plain" data-free>Show ${why.same === 1 ? "it" : "them"}</button></div>`
      : other ? `<p>No bond from “${safe(text)}” is of this kind. There are some of another kind:</p><div class="row">${other}</div>`
      : why.rater ? `<p>“${safe(text)}” is a company that rates bonds. This box looks for who issued a bond, such as a bank or a government. Type an issuer, for example Royal Bank, or clear the box and pick a group under Rating.</p><div class="row"><button type="button" class="plain" data-clear>Clear the box</button></div>`
      : text ? `<p>No issuer or CUSIP here fits “${safe(text)}”. Check the spelling, or type only the first word of the name. Bonds that no iShares fund holds aren't in the lists.</p><div class="row"><button type="button" class="plain" data-clear>Clear the box</button></div>`
      : `<p>No bond fits all of these conditions. Try a lower yield, or any rating and time.</p><div class="row"><button type="button" class="plain" data-free>Clear the conditions</button></div>`;
  }
  let listed = null;    // the day of the prices on screen
  function said(r) {
    listed = r.day;
    message.textContent = `${r.count.toLocaleString("en-US")} bond${r.count === 1 ? "" : "s"}, prices of ${day(r.day)}.` + (r.failed.length ? ` iShares didn't send the lists of ${r.failed.join(", ")}, so some bonds or ratings are missing.` : "");
  }
  const trying = work => work.catch(e => message.textContent = `Couldn't search: ${e.message}`);
  $("bondForm").onsubmit = e => { e.preventDefault(); trying(find()); };
  for (const name of ["bondKind", "bondGroup", "bondLength", "bondSort"]) $(name).addEventListener("change", () => trying(find()));
  $("bondKind").addEventListener("change", () => $("bondGroupBox").hidden = !["usd", "company", "high yield"].includes($("bondKind").value));
  setup.boxes("bondKind", "bondGroup", "bondLength", "bondLeast", "bondSort");
  $("bondGroupBox").hidden = !["usd", "company", "high yield"].includes($("bondKind").value);
  $("bondMore").onclick = () => trying(find(true));
  $("bondNone").onclick = e => {
    const {kind, clear, free} = e.target.dataset;
    if (!e.target.closest("button")) return;
    if (kind) $("bondKind").value = kind;
    if (clear !== undefined) $("bondText").value = "";
    if (kind || free !== undefined) $("bondGroup").value = $("bondLeast").value = "", $("bondLength").value = "0,200";
    $("bondGroupBox").hidden = !["usd", "company", "high yield"].includes($("bondKind").value);
    trying(find());
  };
  $("bondFound").onclick = e => {
    const {id, buy} = e.target.dataset;
    if (id || buy) open(id || buy, !!buy);
  };
  async function open(id, buy) {
    try {
      const b = rows.find(b => b.id === id) || await api(`/api/bonds/one/${encodeURIComponent(id)}`);
      bonds.open(b, buy === true);
    } catch (e) {
      message.textContent = `Couldn't open it: ${e.message}`;
    }
  }
  bonds.openById = open;
  // Later only a list with other prices is drawn again. It keeps the search on screen, whatever is in the boxes by now
  whenOpen(message, async () => {
    if (!last) return find();
    const id = asked, r = await api(`/api/bonds/find?${last}`);
    if (id !== asked || r.day === listed) return;
    rows = r.rows;
    said(r);
    steady($("bondOut"), () => { drawRows(r.count); drawNone(r.nothing); draw(r); });
  });
})();

// ------------------------------------------------------------------ calculator
(() => {
  const {BLUE, ORANGE, rate, points, plot, frame, path, dot, column, near, upright, names, keyOf, section} = bonds;
  section(`
    <h2>Bond calculator</h2>
    <p>What a bond pays you, and how its price moves when interest rates change.</p>
    <form id="calcForm" class="row">
      <label>Coupon, % a year<input id="calcCoupon" type="number" min="0" max="100" step="any" value="4.5" required style="width:120px"></label>
      <label>Matures on<input id="calcMaturity" type="date" required></label>
      <label>Coupons a year<select id="calcOften"><option value="2">2, usual in the US and Canada</option><option value="1">1</option><option value="4">4</option></select></label>
      <label>Type the<select id="calcKnown"><option value="price">Price</option><option value="rate">Yield</option></select></label>
      <label><span id="calcName">Price for 100 of face value</span><input id="calcValue" type="number" step="any" value="97" required style="width:150px"></label>
      <button>Calculate</button>
    </form>
    <div id="calcMsg" role="status">Click a bond above, or type one here.</div>
    <div id="calcOut" hidden>
      <div id="calcBond"></div>
      <div class="facts" id="calcFacts"></div>
      <div class="bondPair">
        <div><h3>Price when its yield changes</h3><div class="key">${keyOf([["Price", BLUE], ["What duration alone says", ORANGE, "dashed"]])}</div><div class="bondPlot" id="calcCurve"></div><div class="read"></div></div>
        <div><h3>What it pays each year, for 100 of face value</h3><div class="key">${keyOf([["Coupons", BLUE, "block"], ["Face value back", ORANGE, "block"]])}</div><div class="bondPlot" id="calcFlows"></div><div class="read"></div></div>
      </div>
      <h3>If its yield moves</h3>
      <div class="wide"><table id="bondTheory"></table></div>
      <p class="note">Yield to maturity is what you earn a year if you buy at this price, hold the bond to the end, and everything is paid. Current yield is only the coupon compared with the price.</p>
      <p class="note">Duration says how far the price moves: with a duration of 7, it falls by about 7% when its yield rises by 1 point. Convexity is the bend in the line: prices rise a little more than duration says when yields fall, and fall a little less when they rise.</p>
      <p class="note">This is right for bonds with a fixed coupon until the end. Many company bonds can be repaid early, and some change their coupon later. For those the figures from iShares are better, and they show here when they differ. Accrued interest counts the days since the last coupon, so it can differ by a cent or two from a broker's.</p>
    </div>`);
  const message = $("calcMsg"), out = $("calcOut"), curve = plot($("calcCurve"), "Price of the bond at different yields. The table below has the numbers"), flow = plot($("calcFlows"), "Payments of the bond in each year");
  $("calcMaturity").value = `${new Date().getFullYear() + 10}-11-15`;
  let bond = null, asked = 0;

  function draw(r) {
    const tile = (name, value, about = "") => `<div>${name}<b>${value}</b>${about}</div>`;
    $("calcFacts").innerHTML = ($("calcKnown").value === "price" ? tile(bond?.kind === "tips" ? "Yield above inflation" : "Yield to maturity", rate(r.yield)) : tile("Price", fixed(r.price, 2), "For 100 of face value")) +
      tile("Current yield", rate(r.current_yield)) + tile("Duration", `${fixed(r.modified, 2)} years`, `Falls ${fixed(r.modified, 1)}% when its yield rises 1 point`) +
      tile("Convexity", fixed(r.convexity, r.convexity < 10 ? 1 : 0), `Average wait for your money: ${fixed(r.macaulay, 1)} years`) +
      tile("Accrued interest", fixed(r.accrued, 2), `You pay ${fixed(r.paid, 2)} in all`) + tile("Next coupon", day(r.next, {month: "short", day: "numeric"}), `${r.payments} payment${r.payments === 1 ? "" : "s"} to go`);
    let place = null;
    curve.idle = "Point at the line to see a price.";
    curve.draw = (W, H) => {
      const all = r.moves.flatMap(m => [m.price, m.line]), f = frame(W, H, [Math.max(0, Math.min(...all) * 0.98), Math.max(...all) * 1.01], v => fixed(v, 0));
      place = (m, key) => [f.across((m.points + 3) / 6), f.up(Math.max(0, m[key]))];
      const now = r.moves.find(m => !m.points);
      return f.grid + names(r.moves.filter(m => Number.isInteger(m.points)).map(m => [place(m, "price")[0], rate(m.yield, 1)]), H, 38) + path(r.moves.map(m => place(m, "line")), ORANGE, 'stroke-dasharray="6 4"') + path(r.moves.map(m => place(m, "price")), BLUE) + dot(...place(now, "price"), BLUE, 6);
    };
    curve.point = x => {
      const m = r.moves[near(r.moves.map(m => place(m, "price")[0]), x)];
      curve.mark(upright(place(m, "price")[0], $("calcCurve").clientHeight) + dot(...place(m, "price"), BLUE, 5));
      return `Yield ${rate(m.yield)}: price ${fixed(m.price, 2)}, ${points((m.price - r.price) / r.price * 100, 1)}%. Duration alone says ${fixed(m.line, 2)}`;
    };
    curve.again();
    const named = () => [["Bond", `${bond ? `${bond.name}, ` : ""}${rate(Number($("calcCoupon").value))} coupon, matures ${day($("calcMaturity").value)}`]];
    graphs.add($("calcCurve"), () => ({title: "Price of the bond when its yield changes", about: named(), y: "Price for 100 of face value", x: "Yield, % a year", chart: "scatter", plot: [2, 3], source: "Worked out by this app",
      columns: [["Its yield", "yield"], ["Yield moves by, points", "number"], ["Price", "price"], ["What duration alone says", "price"], ["With convexity", "price"]], rows: () => r.moves.map(m => [m.yield / 100, m.points, m.price, m.line, m.curve])}));
    let slot = null;
    flow.idle = `${fixed(r.years.reduce((n, y) => n + y.coupons, 0), 2)} of coupons in all, and 100 back in ${r.years.at(-1).year}.`;
    flow.draw = (W, H) => {
      const f = frame(W, H, [0, Math.max(...r.years.map(y => y.coupons + y.face)) * 1.05], v => fixed(v, 0)), n = r.years.length;
      slot = i => f.across((i + 0.5) / n);
      const wide = Math.max(1, Math.min(24, (f.across(1) - f.across(0)) / n * 0.7));
      return names(r.years.map((y, i) => [slot(i), y.year]), H, 44) + f.grid + r.years.map((y, i) => y.face ? `<rect x="${slot(i) - wide / 2}" y="${f.up(y.coupons)}" width="${wide}" height="${f.up(0) - f.up(y.coupons)}" fill="${BLUE}"/>${column(slot(i) - wide / 2, wide, f.up(y.coupons) - 2, f.up(y.coupons + 100), ORANGE)}`
        : column(slot(i) - wide / 2, wide, f.up(0), f.up(y.coupons), BLUE)).join("");
    };
    flow.point = x => { const y = r.years[near(r.years.map((_, i) => slot(i)), x)]; return `${y.year}: ${fixed(y.coupons, 2)} in coupons${y.face ? ", and 100 of face value back" : ""}`; };
    flow.again();
    graphs.add($("calcFlows"), () => ({title: "What the bond pays each year", about: named(), y: "Paid for 100 of face value", x: "Year", chart: "stacked", source: "Worked out by this app",
      columns: [["Year", "text"], ["Coupons", "price"], ["Face value back", "price"]], rows: () => r.years.map(y => [String(y.year), y.coupons, y.face])}));
    table($("bondTheory"), ["Its yield", "Moves by", "Price", "Change", "Duration alone says", "With convexity"], r.moves.filter(m => [-2, -1, -0.5, 0, 0.5, 1, 2].includes(m.points)).map(m =>
      `<tr><td>${rate(m.yield)}</td><td>${m.points ? points(m.points, 1) : "Now"}</td><td>${fixed(m.price, 2)}</td><td class="${tone(m.price - r.price)}">${m.points ? `${points((m.price / r.price - 1) * 100, 1)}%` : ""}</td><td>${fixed(m.line, 2)}</td><td>${fixed(m.curve, 2)}</td></tr>`));
  }
  function drawBond(r) {
    if (!bond) return $("calcBond").replaceChildren();
    const b = bond, own = b.kind === "tips" ? b.real : b.ytw;
    const differs = own != null && !b.kind.startsWith("canada") && Math.abs(own - r.yield) > 0.15;
    $("calcBond").innerHTML = `<h3>${safe(b.name)}, ${rate(b.coupon)}, matures ${day(b.maturity)}</h3>
      <p>${[b.kind === "treasury" ? "US Treasury" : b.kind === "tips" ? "Inflation-protected US Treasury" : safe(b.sector), b.group && `${b.group === "Investment grade" ? "BBB or better" : b.group}${b.likely ? " (likely)" : ""}`, b.spread != null && `${points(b.spread)} points over a government bond`, b.issued && `issued ${day(b.issued)}`, b.cusip && `CUSIP ${safe(b.cusip)}`, `price of ${day(b.date)}`].filter(Boolean).join(" · ")}</p>
      ${differs ? `<p>iShares gives a yield of ${rate(own)} and a duration of ${fixed(b.duration, 1)} years. They differ from the figures below, which don't know that this bond can be repaid early, changes its coupon or may not pay in full. Go by the ones from iShares.</p>` : ""}
      <div id="calcBuy"></div>
      <details><summary>Do you have this bond somewhere else?</summary><p>List it under My bonds to see its risks there. That is no trade and doesn't use your cash.</p>
      <form class="row" id="calcAdd"><label>Face value you own, ${b.currency}<input id="calcFace" type="number" min="1" step="any" value="10000" required style="width:140px"></label><button class="plain">Add to my bonds</button><span id="calcAdded" role="status"></span></form></details>`;
    exchange.buyBox($("calcBuy"), b);
    $("calcAdd").onsubmit = async e => {
      e.preventDefault();
      try {
        const r = await api("/api/bonds/mine", {id: b.id, face: Number($("calcFace").value)});
        $("calcAdded").textContent = `Added ${r.name}. It is under My bonds below.`;
        document.dispatchEvent(new Event("bondschanged"));
      } catch (error) {
        $("calcAdded").textContent = `Couldn't add it: ${error.message}`;
      }
    };
  }
  async function work() {
    const id = ++asked, known = $("calcKnown").value;
    message.textContent = "Calculating…";
    try {
      const r = await api("/api/bonds/calculate", {coupon: Number($("calcCoupon").value), maturity: $("calcMaturity").value, often: Number($("calcOften").value), [known]: Number($("calcValue").value)});
      if (id !== asked) return;
      out.hidden = false;
      drawBond(r);
      draw(r);
      message.textContent = "";
    } catch (e) {
      if (id !== asked) return;
      out.hidden = true;
      message.textContent = e.message;
    }
  }
  const nameValue = () => $("calcName").textContent = $("calcKnown").value === "price" ? "Price for 100 of face value" : "Yield, % a year";
  $("calcForm").onsubmit = e => { e.preventDefault(); work(); };
  $("calcForm").oninput = () => bond = null;    // it is another bond now
  $("calcKnown").onchange = () => {
    nameValue();
    $("calcValue").value = $("calcKnown").value === "price" ? 97 : 5;
  };
  addClear($("calcForm").querySelector("button"), out, message, () => { asked++; bond = null; out.hidden = true; message.textContent = "Click a bond above, or type one here."; });
  // buy: goes to the box that buys it, and not to the top of the calculator
  bonds.open = async (b, buy = false) => {
    bond = b;
    $("calcCoupon").value = b.coupon;
    $("calcMaturity").value = b.maturity;
    $("calcOften").value = "2";
    $("calcKnown").value = "price";
    nameValue();
    $("calcValue").value = b.price;
    if (!buy) bringUp($("calcForm").closest("section"), {behavior: "smooth"});
    await work();
    if (!buy || bond !== b || !$("calcBuy")) return;
    bringUp($("calcBond"), {behavior: "smooth", block: "center"});
    $("calcBuy").querySelector("input")?.focus({preventScroll: true});
  };
})();
