// Any figure of up to five companies over time, on one chart. Also draws the history in Debt health (company_research/debt.js).
// Uses $, api, safe, day, pct, LINE_LOOKS, addClear, bringUp and goToTab from index.html, and the helpers of company_research/shell.js.

// Lines on a real time axis, so that fiscal years which end in different months stand where they belong. Lightweight Charts
// puts its dates at equal distances instead. series: [{name, look: one of LINE_LOOKS, points: [{end, value or null, group}, ...]}, ...], oldest
// first. Points of the same group are read out together. guides: [[value, name], ...] for lines across the chart. about: what it shows, for graphs.lines.
const lineColor = ({color, css = color}) => css;
const lineKey = look => `<i ${look.dashed ? `class="dashed" style="border-color:${lineColor(look)}"` : `style="background:${lineColor(look)}"`}></i>`;
function linesOverTime(box, read, series, {write, label, step, guides = [], clip = false, idle = "Point at the chart to see a period.", about}) {
  if (about) graphs.add(box, () => graphs.lines({at: [step < 30 ? "Week to" : "Period ended", "date"], ...about}, series.map(s => ({name: s.name, points: s.points.map(p => [p.end, p.value])}))));
  box.classList.add("lineChart");
  const DAY = 86400000, at = end => Date.parse(end) / DAY;
  const all = series.flatMap(s => s.points.map(p => ({...p, series: s, at: at(p.end)}))).filter(p => p.value != null);
  let place;    // of a point, in the last drawing
  const plain = html => html.replace(/<[^>]*>/g, "");

  function ticks(low, high, most) {
    const rough = (high - low) / most || 1, unit = 10 ** Math.floor(Math.log10(rough));
    const size = [1, 2, 2.5, 5, 10].find(n => n * unit >= rough) * unit, found = [];
    for (let v = Math.ceil(low / size - 1e-9) * size; v <= high + size * 1e-6; v += size) found.push(Math.abs(v) < size / 1e6 ? 0 : v);
    return found;
  }

  function draw() {
    const wide = box.clientWidth;
    if (!wide || !all.length) return;
    const tall = 300, top = 12, bottom = 26, right = wide < 500 ? 12 : 74;
    const values = all.map(p => p.value).sort((a, b) => a - b), of = part => values[Math.round((values.length - 1) * part)];
    let low = Math.min(0, values[0]), high = Math.max(...values, 0);
    if (!clip && low === 0 && values[0] > high * 0.6) low = Math.max(0, values[0] - (high - values[0]) * 0.5 - high * 0.02);    // lines close together, far from zero
    // One absurd multiple, such as after a year with hardly any profit, would flatten everything else
    if (clip && of(0.9) > 0 && high > of(0.9) * 2.5) high = of(0.9) * 1.6;
    for (const [v] of guides) { low = Math.min(low, v); high = Math.max(high, v * 1.05); }
    const marks = ticks(low, high, 5), names = marks.map(v => plain(write(v, true)));
    const left = Math.max(...names.map(n => n.length)) * 7 + 12;
    const first = Math.min(...all.map(p => p.at)), last = Math.max(...all.map(p => p.at)), span = last - first || 1;
    const x = d => left + 6 + (all.length > 1 && last > first ? (d - first) / span : 0.5) * (wide - left - right - 12);
    const y = v => top + (high - Math.min(v, high)) / (high - low || 1) * (tall - top - bottom);
    const cut = all.some(p => p.value > high);
    place = p => [x(p.at), y(p.value)];

    const from = new Date(first * DAY), to = new Date(last * DAY), dates = [];
    const months = span < 800 ? (wide < 500 ? 6 : 3) : 12, every = months === 12 ? Math.ceil(span / 365 * 46 / (wide - left - right)) : 1;
    for (let d = new Date(Date.UTC(from.getUTCFullYear(), 0)); d <= to; d.setUTCMonth(d.getUTCMonth() + months)) {
      if (d >= from && (months < 12 || (to.getUTCFullYear() - d.getUTCFullYear()) % every === 0)) dates.push(d.getTime() / DAY);
    }
    const written = d => new Date(d * DAY).toLocaleDateString("en-US", months === 12 ? {year: "numeric", timeZone: "UTC"} : {month: "short", year: "2-digit", timeZone: "UTC"});
    const dots = all.length / series.length <= wide / 14;
    const line = s => {
      let path = "", before = null;    // a missing period leaves a gap
      for (const p of s.points) {
        if (p.value == null) continue;
        path += `${before !== null && at(p.end) - before < step * 1.7 ? "L" : "M"}${x(at(p.end)).toFixed(1)} ${y(p.value).toFixed(1)}`;
        before = at(p.end);
      }
      return `<path d="${path}" fill="none" stroke="${lineColor(s.look)}"${s.look.dashed ? ' stroke-dasharray="7 5"' : ""} stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>` +
        (dots ? s.points.filter(p => p.value != null).map(p => `<circle cx="${x(at(p.end)).toFixed(1)}" cy="${y(p.value).toFixed(1)}" r="4" fill="${lineColor(s.look)}" stroke="var(--panel)" stroke-width="2"/>`).join("") : "");
    };
    // Names at the ends of the lines, where they don't run into each other. The legend has them all
    const ends = right < 50 || series.length < 2 ? [] : series.map(s => ({s, p: s.points.findLast(p => p.value != null)})).filter(e => e.p).map(e => ({...e, y: y(e.p.value)}));
    const clear = ends.filter(e => ends.every(o => o === e || Math.abs(o.y - e.y) >= 14));
    const shownDates = dates.filter(d => x(d) > left + 14 && x(d) < wide - 18);
    box.innerHTML = `<svg viewBox="0 0 ${wide} ${tall}" role="img" aria-label="${safe(label)}. The table below has every number.">
      ${plotBox(left, top, wide - right, tall - bottom, shownDates.map(x))}
      ${marks.map((v, i) => `<line x1="${left}" x2="${wide - right}" y1="${y(v)}" y2="${y(v)}" stroke="var(--${v ? "grid" : "edge"})"/><text x="${left - 6}" y="${y(v) + 4}" text-anchor="end">${names[i]}</text>`).join("")}
      ${shownDates.map(d => `<text x="${x(d)}" y="${tall - 6}" text-anchor="middle">${written(d)}</text>`).join("")}
      ${guides.map(([v]) => `<line x1="${left}" x2="${wide - right}" y1="${y(v)}" y2="${y(v)}" stroke="var(--dim)" stroke-width="1.5" stroke-dasharray="6 4"/>`).join("")}
      <line data-cross y1="${top}" y2="${tall - bottom}" stroke="var(--dim)" visibility="hidden"/>
      ${series.map(line).join("")}
      ${guides.map(([v, name]) => `<text x="${left + 6}" y="${y(v) - 5}" class="onLine">${safe(name)}</text>`).join("")}
      ${clear.map(e => `<text x="${x(at(e.p.end)) + 9}" y="${e.y + 4}" class="onLine">${safe(e.s.name)}</text>`).join("")}
      <g data-rings></g></svg>`;
    read.textContent = idle + (cut ? ` Values above ${plain(write(high))} don't fit and run along the top.` : "");
  }

  function show(e) {
    if (!place) return;
    const px = e.clientX - box.getBoundingClientRect().left, far = p => Math.abs(place(p)[0] - px);
    const near = all.reduce((a, b) => far(b) < far(a) ? b : a);
    // The other companies' points of the same period, or their nearest ones
    const shown = series.map(s => {
      const own = all.filter(p => p.series === s && p.group === near.group);
      return own.length ? own.reduce((a, b) => Math.abs(b.at - near.at) < Math.abs(a.at - near.at) ? b : a) : null;
    }).filter(Boolean);
    const cross = box.querySelector("[data-cross]");
    cross.setAttribute("x1", place(near)[0]);
    cross.setAttribute("x2", place(near)[0]);
    cross.setAttribute("visibility", "visible");
    box.querySelector("[data-rings]").innerHTML = shown.map(p => `<circle cx="${place(p)[0]}" cy="${place(p)[1]}" r="6" fill="${lineColor(p.series.look)}" stroke="var(--text)" stroke-width="2"/>`).join("");
    read.innerHTML = shown.map(p => `${series.length > 1 ? lineKey(p.series.look) : ""}<b>${series.length > 1 ? `${safe(p.series.name)} ` : ""}${write(p.value)}</b> ${step < 30 ? "on" : "to"} ${day(p.end)}`).join("<span> · </span>");
  }
  box.onpointermove = box.onpointerdown = show;
  box.onpointerleave = () => {
    box.querySelector("[data-cross]")?.setAttribute("visibility", "hidden");
    box.querySelector("[data-rings]")?.replaceChildren();
    if (all.length) draw();
  };
  draw();
  box.resized?.disconnect();
  let last = box.clientWidth;
  box.resized = new ResizeObserver(() => {
    if (!box.clientWidth || box.clientWidth === last) return;
    last = box.clientWidth;
    draw();
  });
  box.resized.observe(box);
}

(() => {
  const {compact, pick} = companyResearch;
  const MOST = LINE_LOOKS.length, KEY = "companyNumbers";
  const section = document.createElement("section");
  section.id = "cn";
  section.innerHTML = `
    <style>
      .lineChart svg{display:block;width:100%;height:300px;touch-action:pan-y}
      .lineChart text{fill:var(--dim);font-size:12px}
      .lineChart .onLine{fill:var(--text);paint-order:stroke;stroke:var(--panel);stroke-width:4px;stroke-linejoin:round}
      .lineChart+.read i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
      :is(#cnPicked,.lineChart+.read) i.dashed{height:0!important;background:none;border-top:3px dashed}
      #cn [hidden]{display:none}
      #cn .dim,#cn small{color:var(--dim)}
      #cnPicked{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
      #cnPicked:empty{display:none}
      #cnPicked span{border:1px solid var(--line);border-radius:4px;padding:2px 2px 2px 10px}
      #cnPicked i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
      #cnPicked button{background:none;color:var(--dim);padding:2px 8px;font-size:12px;line-height:20px}
      #cnMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #cnBar{display:flex;flex-wrap:wrap;gap:10px 20px;align-items:center;margin:12px 0}
      #cnBar label{color:var(--dim)}
      #cnTable small{display:block;font-weight:400}
      #cnTable td{vertical-align:top}
    </style>
    <h2>Chart company numbers</h2>
    <p>Pick up to ${MOST} companies and any number, such as revenue, margins or P/E, to see how it changed over the years.</p>
    <form id="cnForm" class="row">
      <label>Company or ticker<input id="cnSymbol" data-for="company" data-ticker required></label>
      <button>Add company</button>
    </form>
    <div id="cnPicked"></div>
    <div id="cnMsg" role="status"></div>
    <div id="cnOut" hidden>
      <div id="cnBar">
        <label>Number <select id="cnMeasure"></select></label>
        <div id="cnSpan"></div><div id="cnView"></div><div id="cnYears"></div>
      </div>
      <h3 id="cnTitle"></h3>
      <p id="cnAbout" class="dim"></p>
      <div id="cnKey" class="key"></div>
      <div id="cnChart"></div>
      <div id="cnRead" class="read"></div>
      <div id="cnGaps"></div>
      <details id="cnMore"><summary>All the numbers</summary><div class="scroll" tabindex="0" role="region" aria-label="All the numbers by period" style="margin-top:10px"><table id="cnTable"></table></div></details>
      <div class="note" id="cnNote"></div>
    </div>`;
  $("rivals").after(section);    // Compare companies

  let picked = [], looks = {}, state = {measure: "sales", span: "years", view: "values", years: 10};
  try {
    const saved = JSON.parse(localStorage.getItem(KEY)) || {};
    if (Array.isArray(saved.picked)) picked = saved.picked.filter(s => /^[A-Z0-9.-]{1,10}$/.test(s)).slice(0, MOST);
    for (const key of Object.keys(state)) if (typeof saved[key] === typeof state[key]) state[key] = saved[key];
  } catch {}
  const keep = () => { try { localStorage.setItem(KEY, JSON.stringify({picked, ...state})); } catch {} };
  const loaded = new Map();    // symbol -> its numbers, or {problem}
  let groups = null, measures = new Map(), latest = 0;

  const month = iso => day(iso, {month: "short", year: "numeric"});
  const list = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
  const isAmount = m => ["money", "per share", "count"].includes(m.kind);
  // short: for the axis, where a round number needs no decimals
  const written = {
    money: (n, currency, short) => sign(n) + currencySign(currency) + size(n, short), count: (n, _, short) => sign(n) + size(n, short), "per share": (n, currency) => money(n, currency),
    percent: (n, _, short) => pct(n, short ? 0 : 1), times: (n, _, short) => `${fixed(n, short && Number.isInteger(n) ? 0 : Math.abs(n) < 100 ? 1 : 0)}×`, score: (n, _, short) => fixed(n, short && Number.isInteger(n) ? 0 : 1),
  };
  const sign = n => n < 0 ? "−" : "";
  const size = (n, short) => short ? Math.abs(n).toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 1}) : compact(Math.abs(n));

  // ---------------------------------------------------------------- what is on the chart
  // A company's fiscal year belongs to the calendar year that most of it was in, so NVIDIA's year to January 2026 is next to others' 2025
  function groupOf(end, span) {
    const middle = new Date(Date.parse(end) - (span === "years" ? 183 : span === "quarters" ? 45 : 0) * 86400000);
    return span === "years" ? `${middle.getUTCFullYear()}` : `${middle.getUTCFullYear()} Q${Math.floor(middle.getUTCMonth() / 3) + 1}`;
  }

  // {span, currency, series, missing: [[symbol, why], ...]}
  function selection(m) {
    const weekly = groups[0].measures.includes(m), span = weekly ? "weeks" : state.span, view = isAmount(m) && !weekly ? state.view : "values";
    const ready = picked.filter(s => loaded.get(s)?.spans), missing = [];
    const used = [...new Set(ready.map(s => loaded.get(s).currency))];
    const convert = used.length > 1 && ["money", "per share"].includes(m.kind) && view === "values", currency = convert ? "USD" : used[0] || "USD";
    const since = state.years ? new Date(Date.now() - (state.years * 365.25 + (span === "years" ? 120 : 20)) * 86400000).toISOString().slice(0, 10) : "";
    let series = [];
    for (const symbol of ready) {
      const r = loaded.get(symbol);
      let points;
      if (weekly) points = (r.weeks[m.key] || []).map(([end, value]) => ({end, value}));
      else {
        const s = r.spans[span], rates = convert && r.currency !== "USD" ? s.per_dollar?.[m.level ? "at" : "over"] : null;
        const values = (view === "growth" ? s.growth : s.values)[m.key] || [];
        if (values.length && convert && r.currency !== "USD" && !rates) { missing.push([symbol, `it reports in ${r.currency}, and there are no exchange rates right now`]); continue; }
        points = s.ends.map((end, i) => ({end, value: values[i] == null ? null : rates ? rates[i] ? values[i] / rates[i] : null : values[i]})).filter((_, i) => i < values.length);
      }
      points = points.filter(p => p.end >= since).map(p => ({...p, group: groupOf(p.end, span)}));
      if (!points.some(p => p.value != null)) missing.push([symbol, r.missing[m.key] || (weekly ? "there is no such multiple, for example because it made losses or owes more than it owns" : view === "growth" ? "there is no change to show, for example because the earlier number is missing or negative" : "Yahoo and the SEC have no such number for it")]);
      else series.push({symbol, name: symbol, look: looks[symbol], points});
    }
    let base = null;
    if (view === "index" && series.length) {
      // All start at 100 in the first period in which each of them has a number above zero
      const positive = s => new Set(s.points.filter(p => p.value > 0).map(p => p.group));
      base = [...positive(series[0])].sort().find(g => series.every(s => positive(s).has(g)));
      series = base ? series.map(s => {
        const from = s.points.findIndex(p => p.group === base && p.value > 0), start = s.points[from].value;
        return {...s, points: s.points.slice(from).map(p => ({...p, value: p.value == null ? null : p.value / start * 100}))};
      }) : [];
    }
    return {weekly, span, view, currency, convert, series, missing, base};
  }

  // What a kind of figure counts, and how Excel writes it
  const UNITS = {money: ["money", c => c], "per share": ["price", c => `${c} per share`], count: ["number", () => "Number"], percent: ["yield", () => "%"], times: ["ratio", () => "Times"], score: ["ratio", () => "Score"]};

  function draw() {
    const m = measures.get(state.measure) || measures.get("sales");
    $("cnMeasure").value = m.key;
    const c = selection(m), {span, view} = c, others = picked.filter(s => loaded.get(s)?.problem);
    $("cnOut").hidden = !picked.some(s => loaded.get(s)?.spans);
    if ($("cnOut").hidden) return;
    pick($("cnSpan"), "Period", [["years", "By year"], ["quarters", "By quarter"]], state.span, key => set({span: key}));
    pick($("cnView"), "What to show", [["values", "Amounts"], ["growth", "Change on a year earlier"], ["index", "Start at 100"]], state.view, key => set({view: key}));
    pick($("cnYears"), "How far back", [[5, "5 years"], [10, "10 years"], [0, "All"]], state.years, key => set({years: key}));
    $("cnSpan").hidden = $("cnYears").hidden = c.weekly;
    $("cnView").hidden = c.weekly || !isAmount(m);

    const write = view === "growth" ? (n, short) => signedPct(n, short ? 0 : 1) : view === "index" ? n => Math.round(n).toLocaleString("en-US") : (n, short) => written[m.kind](n, c.currency, short);
    const score = m.kind === "score", quarterly = span === "quarters";
    $("cnTitle").textContent = `${m.name}${view === "growth" ? ", change on a year earlier," : view === "index" ? ", starting at 100," : ""}${c.weekly ? " by week" : quarterly ? " by quarter" : " by fiscal year"}`;
    $("cnAbout").textContent = [m.about && `${m.about}.`, score && quarterly && "Each quarter uses the profit of the four quarters up to it.", c.convert && `These companies report in different currencies, so everything is in US dollars at the rates of ${m.level ? "that day" : "that time"}.`,
      view === "index" && c.base && `100 is each company's number in ${c.base}, so the lines show who grew faster and not who is larger.`].filter(Boolean).join(" ");
    const {series} = c;
    $("cnChart").hidden = $("cnRead").hidden = $("cnKey").hidden = $("cnMore").hidden = !series.length;
    $("cnKey").innerHTML = series.map(s => `<span>${lineKey(s.look)}${s.symbol} <small>${safe(loaded.get(s.symbol).name)}</small></span>`).join("");

    // Whose fiscal years don't line up. Weekly multiples have no such trouble
    const lastEnd = s => loaded.get(s.symbol).spans.years.ends.at(-1), ends = c.weekly ? [] : series.filter(lastEnd).map(s => [s.symbol, day(lastEnd(s), {month: "long"})]);
    const uneven = new Set(ends.map(e => e[1])).size > 1;
    const byMonth = Object.entries(Object.groupBy(ends, e => e[1])).map(([name, of]) => `${list(of.map(e => e[0]))} in ${name}`);
    const gaps = [
      uneven && `Fiscal years don't line up: they end for ${list(byMonth)}. Each dot stands at the end of its own ${quarterly ? "quarter" : "year"}, and the numbers you point at are from periods that mostly overlap.`,
      ...c.missing.map(([s, why]) => `${s} isn't on the chart. ${sentence(why[0].toUpperCase() + why.slice(1))}`),
      view === "index" && !c.base && !c.missing.length && "There is no period in which all of these companies have a number above zero, so they can't start together.",
      ...others.map(s => `${s} couldn't be loaded: ${sentence(loaded.get(s).problem)}`)].filter(Boolean);
    $("cnGaps").innerHTML = gaps.map(t => `<p class="dim">${safe(t)}</p>`).join("");
    if (series.length) linesOverTime($("cnChart"), $("cnRead"), series, {write, label: $("cnTitle").textContent, step: span === "years" ? 366 : quarterly ? 92 : 7,
      about: {title: `${$("cnTitle").textContent}: ${list(series.map(s => s.symbol))}`, symbols: series.map(s => s.symbol), about: [["Figure", m.name], ...(m.about ? [["What it is", m.about]] : [])], source: "Yahoo Finance and the companies' reports to the SEC",
        y: view === "growth" ? `${m.name}, % change on a year earlier` : view === "index" ? `${m.name}, ${c.base} = 100` : `${m.name}, ${UNITS[m.kind][1](c.currency || "each company's own currency")}`, kind: view === "growth" ? "change" : view === "index" ? "ratio" : UNITS[m.kind][0]}, clip: m.kind === "times" && view === "values",
      guides: view === "index" ? [[100, "Start"]] : score ? [[2.6, "Low risk above 2.6"], [1.1, "High risk below 1.1"]] : m.key === "Interest cover" ? [[1, "1× only just pays the interest"]] : []});

    // The table has a row for each period. By week that would be hundreds, so it has the last week of each quarter
    const rows = [...new Set(series.flatMap(s => s.points.map(p => p.group)))].sort().reverse();
    $("cnTable").innerHTML = `<tr><th>${c.weekly ? "End of" : "Mostly in"}</th>${series.map(s => `<th scope="col">${s.symbol}</th>`).join("")}</tr>` + rows.map(g => `<tr><td>${g}</td>${series.map(s => {
      const p = s.points.findLast(p => p.group === g && p.value != null);
      return p ? `<td>${write(p.value)}<small>${c.weekly ? day(p.end) : `to ${month(p.end)}`}</small></td>` : '<td class="dim">n/a</td>';
    }).join("")}</tr>`).join("");
    $("cnNote").innerHTML = `<div>Amounts and ratios are the ones in Financial statements. Yahoo has about 4 years and 5 quarters of them. Older ones come from the company's own reports to the SEC, back to about 2009, and only where both sources agree on the periods they share. Otherwise a number has a shorter history. Companies that don't report to the SEC in US dollars only have Yahoo's.</div>
      <div>P/E and the other multiples cover up to 5 years, by week, and are worked out as in the valuation football field: today's share count and prices, with each report counted from 45 days after its quarter ended. They have gaps while a company makes losses.</div>
      <div>Yahoo's figures can have gaps or mistakes, and companies don't all count the same way, so check the company's own report before relying on one.</div>`;
  }

  function set(changes) {
    Object.assign(state, changes);
    keep();
    draw();
  }

  // ---------------------------------------------------------------- companies
  function drawPicked() {
    for (const s of Object.keys(looks)) if (!picked.includes(s)) delete looks[s];
    for (const s of picked) looks[s] ??= LINE_LOOKS.find(look => !Object.values(looks).includes(look));    // which it keeps when another one goes
    $("cnPicked").innerHTML = picked.map(s => `<span>${lineKey(looks[s])}${s}<button type="button" data-remove="${s}" aria-label="Remove ${s}">✕</button></span>`).join("");
  }

  const soon = retry(update);    // Yahoo often answers a moment later
  async function update() {
    const id = ++latest;
    drawPicked();
    keep();
    if (!picked.length) {
      $("cnOut").hidden = true;
      $("cnMsg").textContent = "";
      return;
    }
    const wanted = picked.filter(s => !loaded.get(s)?.spans);
    if (wanted.length || !groups) $("cnMsg").textContent = `Loading ${list(wanted.length ? wanted : picked)}…`;
    try {
      groups ??= await api("/api/company-numbers");
    } catch (e) {
      if (id === latest) $("cnMsg").textContent = e.message;
      return;
    }
    if (!measures.size) {
      measures = new Map(groups.flatMap(g => g.measures.map(m => [m.key, m])));
      $("cnMeasure").innerHTML = groups.map(g => `<optgroup label="${safe(g.group)}">${g.measures.map(m => `<option value="${safe(m.key)}">${safe(m.name)}</option>`).join("")}</optgroup>`).join("");
    }
    await Promise.all(wanted.map(async s => loaded.set(s, await api(`/api/company-numbers/${encodeURIComponent(s)}`).catch(e => ({problem: e.message})))));
    if (id !== latest) return;
    if (picked.some(s => loaded.get(s).problem?.includes("again"))) soon.failed(); else soon.worked();
    const none = !picked.some(s => loaded.get(s)?.spans);
    $("cnMsg").textContent = none ? loaded.get(picked[0]).problem : "";
    draw();
  }

  keepFresh($("cnOut"), 180, async () => {
    const id = latest, found = await Promise.all(picked.map(async s => [s, await api(`/api/company-numbers/${encodeURIComponent(s)}`)]));
    if (id !== latest) return;
    return () => {
      found.forEach(([s, r]) => loaded.set(s, r));
      draw();
    };
  }, $("cnMsg"));

  $("cnForm").onsubmit = e => {
    e.preventDefault();
    const symbol = $("cnSymbol").value.trim().toUpperCase();
    if (picked.includes(symbol) && loaded.get(symbol)?.spans) $("cnMsg").textContent = `${symbol} is already on the chart.`;
    else if (picked.length === MOST && !picked.includes(symbol)) $("cnMsg").textContent = `You can chart up to ${MOST} companies. Remove one first.`;
    else {
      if (!picked.includes(symbol)) picked.push(symbol);
      $("cnSymbol").value = "";
      update();
    }
  };
  $("cnMeasure").onchange = () => set({measure: $("cnMeasure").value});
  $("cnPicked").onclick = e => {
    if (!e.target.dataset.remove) return;
    picked = picked.filter(s => s !== e.target.dataset.remove);
    update();
  };
  addClear($("cnForm").querySelector("button"), $("cnOut"), $("cnMsg"), () => { picked = []; update(); });

  // For other sections, as chartNumbers("AAPL", "sales"). The company joins the ones already here
  window.chartNumbers = (symbol, measure) => {
    if (!picked.includes(symbol)) picked = [...picked.slice(0, MOST - 1), symbol];
    state.measure = measure;
    goToTab("research");
    bringUp(section, {behavior: "smooth"});
    update();
  };

  // Its numbers are only fetched once the section is open and in view, because they take a few seconds
  drawPicked();
  if (picked.length) {
    let inView = false, waiting = true;
    const start = () => {
      if (!waiting || !inView || section.classList.contains("folded")) return;
      waiting = false;
      eye.disconnect();
      update();
    };
    const eye = new IntersectionObserver(seen => { inView = seen.at(-1).isIntersecting; start(); });
    eye.observe(section);
    $("panel-research").addEventListener("folded", start);    // look.js says so when a section opens
  }
})();
