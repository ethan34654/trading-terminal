// Economy dashboard: the US and Canada side by side, and other countries that you add. Uses $, api, tone, clock and table from index.html.
(() => {
  const US = "#338ced", CA = "#e76624";    // checked for color blindness on this background
  const COUNTRIES = [["us", "United States", US], ["ca", "Canada", CA]];
  const COLORS = [US, CA, "#3bb0b0", "#d31763"];    // no four others were found that all people can tell apart on both backgrounds, so four countries at most
  const panel = $("panel-economy");
  panel.innerHTML = `
    <style>
      #panel-economy .dim,#panel-economy p{color:var(--dim)}
      #panel-economy p{margin:8px 0 0;max-width:90ch}
      #panel-economy h3{font-size:14px;margin:0 0 4px}
      #economyFigures{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:16px}
      #economyFigures>section{min-width:0}#economyFigures select{max-width:100%}
      #economyMsg{min-height:20px;margin:8px 0;color:var(--dim)}
      #economyGlance td span{color:var(--dim)}
      #economyGlance{table-layout:fixed}#economyGlance :is(th,td):first-child{width:24%}#economyGlance td{vertical-align:top}
      #economyGlance th button{margin-left:6px;padding:0 6px;font-weight:400}
      @media (max-width:640px){#economyGlance.many{width:auto;min-width:640px}}
      #economyAdd{max-width:180px}
      #economyGlance td div{color:var(--dim);font-size:12px}
      .economyHead{justify-content:space-between}.economyHead h2{margin:0}
      .economyChart{height:240px}
      .economyPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:24px 32px}
      .economyPair>div{min-width:0}
      #panel-economy details{margin-top:8px}#panel-economy summary{cursor:pointer;color:var(--dim)}
      #curveChart{position:relative;height:240px}#curveChart svg{display:block;width:100%;height:100%}
      #curveChart text{fill:var(--dim);font-size:12px}#curveChart .grid{stroke:var(--grid)}
      .priceTable{min-width:700px}.priceTable td:first-child div{color:var(--dim);font-size:12px}
      .priceTable tr.shown td:first-child{box-shadow:inset 3px 0 var(--act);padding-left:10px}
      :is(#economyEvents,#economyResults) :is(td,th):nth-child(-n+3){text-align:left}
      #economyEvents{min-width:640px}#economyEvents td:first-child{white-space:nowrap}:is(#economyEvents,#economyResults) .day td{color:var(--dim);padding-top:14px}
    </style>
    <section>
      <div class="row economyHead"><h2>The economy now</h2><div class="row"><select id="economyAdd" aria-label="Add an economy"></select><label for="economyYears" class="dim">Charts show</label>
        <select id="economyYears"><option value="2">2 years</option><option value="5" selected>5 years</option><option value="10">10 years</option></select>
        <button type="button" id="economyRefresh" class="plain">Refresh</button></div></div>
      <div id="economyMsg" role="status">Loading. The first time takes a few seconds…</div>
      <table id="economyGlance"></table>
    </section>
    <div id="economyBody" class="panel open" hidden></div>
    <section id="fxSection"><h2>Currencies</h2><div class="economyMoney" data-group="currencies"></div>
      <p><button type="button" class="link" id="economyToCurrencies">See more currencies, forward rates and your own exposure</button></p></section>
    <section><h2>Commodities</h2><p style="margin:0 0 8px"><a href="#commodities" style="color:inherit">Futures contracts, past years and what moves together are in the Commodities tab</a></p><div class="economyMoney" data-group="commodities"></div></section>
    <section><h2>Coming announcements</h2><div id="calendarMsg" class="dim" role="status">Loading…</div>
      <table id="economyEvents"></table>
      <details id="economyPast"><summary>Results of the past week</summary><table id="economyResults"></table></details>
      <p id="calendarNote" class="note"></p></section>`;
  const body = $("economyBody");
  body.style.display = "none";    // .panel sets its own display, which beats the hidden attribute

  const month = iso => day(iso, {month: "short", year: "numeric"});
  const quarter = iso => `Q${Math.ceil(Number(iso.slice(5, 7)) / 3)} ${iso.slice(0, 4)}`;
  const minus = text => text.replace("-", "−");
  const pct = (v, digits = 1) => minus(`${v.toFixed(digits)}%`);
  const points = v => minus(`${v.toFixed(2)} points`);
  const people = v => `${v > 0 ? "+" : ""}${minus(Math.round(v * 1000).toLocaleString("en-US"))}`;
  const exact = v => pct(v, 2);
  const SPAN = {day, month, quarter, year: iso => iso.slice(0, 4)};    // how to write the date of a figure that comes out this often
  const since = () => { const d = new Date(); d.setFullYear(d.getFullYear() - $("economyYears").value); return d.toISOString().slice(0, 10); };
  const escaped = text => { const el = document.createElement("i"); el.textContent = text; return el.innerHTML; };

  // ---- line charts. Each remembers its data, so that the length of time can change without a new download
  const charts = [];
  function timeChart(box, colors, label) {
    const chart = newChart(box, {label});
    const lines = colors.map(color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false}));
    const made = {chart, lines, sets: [], hover: () => {}, draw() {
      const from = since();
      this.sets.forEach((rows, i) => lines[i].setData(rows.filter(([d]) => d >= from).map(([time, value]) => ({time, value}))));
      chart.timeScale().fitContent();
    }};
    chart.subscribeCrosshairMove(e => made.hover(typeof e.time === "string" ? e.time : e.time ? `${e.time.year}-${String(e.time.month).padStart(2, "0")}-${String(e.time.day).padStart(2, "0")}` : null));
    charts.push(made);
    return made;
  }

  // The figures that a chart can show. when: how to write its date. show: how to write its value
  const SECTIONS = [
    {id: "policy", title: "Interest rates", every: "day", show: exact, choices: [
      ["policy", "Central bank rate", "The rate that each country's central bank sets. Loans, mortgages and savings follow it. The US line is the top of the Fed's range. Germany, France, Italy and Spain share the European Central Bank's rate, here the one it pays banks on their deposits. It is also shown for the European Union, though some members, such as Poland and Sweden, have their own."],
      ["2y", "2-year government bond", "What investors ask to lend to the government for 2 years. It moves with where they expect the central bank's rate to go."],
      ["10y", "10-year government bond", "The safe return that mortgages, company loans and stock values are measured against. For the US and Canada this is the yield of each day, and for other countries the average of each month."]]},
    {id: "inflation", title: "Inflation", every: "month", show: v => pct(v), choices: [
      ["cpi", "Consumer prices (CPI)", "How much more households pay than a year earlier. The Fed and the Bank of Canada aim for 2%, the Fed by a similar measure called PCE. US prices of October 2025 were never collected because of a government shutdown, so October 2026 has no figure."],
      ["core", "Consumer prices without food and energy", "Food and energy prices jump around, so this shows the underlying trend better."],
      ["ppi", "Producer prices (PPI)", "What producers get for their goods, compared with a year earlier. It can reach shops later. The US figure also covers services and Canada's covers only industrial goods, so compare each with its own past."]]},
    {id: "jobs", title: "Jobs", every: "month", show: v => pct(v), choices: [
      ["unemployment", "Unemployment rate", "People without a job who are looking for one, as a part of the workforce. The two countries count slightly differently, which makes Canada's rate about 1 point higher than the US one. For the others it is the version of the OECD or Eurostat, which counts everyone the same way."],
      ["jobs", "Employment growth, past year", "How many more people have a job than a year earlier. The US figure asks employers, the European Union's combines several counts, and those of other countries ask households. Outside the US and Canada it is a figure for each quarter."],
      ["new_jobs", "New jobs each month", "The change since the month before. Canada has about an eighth of the US workforce, so its numbers are smaller, and they jump around more.", people]]},
    {id: "growth", title: "Economic growth", every: "quarter", show: v => pct(v), choices: [
      ["gdp_year", "GDP, past year", "How much more the country produces than a year earlier, after inflation. For China there is only one figure for each whole year."],
      ["gdp", "GDP, quarter at a yearly rate", "One quarter's growth, as if it went on for a year. This is the number in most US headlines."]]},
  ];

  // ---- the countries that are shown. Each keeps its color while it is there: its place in this list
  const KEY = "economyCountries";
  let others = {names: {}, lacking: {}, series: {}, failed: []}, loadingOthers = false;
  const nameOf = code => COUNTRIES.find(c => c[0] === code)?.[1] || others.names[code];
  let places = (() => {
    try {
      const kept = JSON.parse(localStorage.getItem(KEY));
      if (Array.isArray(kept) && kept.some(Boolean)) return COLORS.map((_, i) => /^[a-z]{2}$/.test(kept[i]) && kept.indexOf(kept[i]) === i ? kept[i] : null);
    } catch {}
    return ["us", "ca", null, null];
  })();
  const shown = () => places.map((code, place) => ({code, place, name: nameOf(code), color: COLORS[place]})).filter(c => c.name);
  const figure = (code, key) => latest?.series[`${code}_${key}`] || others.series[`${code}_${key}`];
  const absent = (code, key) => others.lacking[code]?.includes(key) ? "no free source" : loadingOthers && others.names[code] ? "loading" : "no figure right now";

  function choose(change) {
    change();
    try { localStorage.setItem(KEY, JSON.stringify(places)); } catch {}    // works without, until the page is reloaded
    drawPicker();
    if (latest) draw(latest);
    return loadOthers();
  }
  function drawPicker() {
    const select = $("economyAdd"), full = places.every(Boolean);
    const free = [...COUNTRIES.map(([code, name]) => [code, name]), ...Object.entries(others.names)].filter(([code]) => !places.includes(code));
    select.replaceChildren(new Option(full ? "Four at most" : "Add an economy…", ""), ...(full ? [] : free.map(([code, name]) => new Option(name, code))));
    select.disabled = full || !free.length;
  }
  $("economyAdd").onchange = e => { const code = e.target.value; if (code) choose(() => places[places.indexOf(null)] = code); };
  $("economyGlance").onclick = e => {
    const code = e.target.dataset.remove;
    if (!code) return;
    choose(() => places[places.indexOf(code)] = null);
    $("economyAdd").focus();    // the button is gone
  };

  function readout(set, when, show, time) {
    return COUNTRIES.map(([, name], i) => {
      const row = time ? set[i].findLast(([d]) => d <= time) : set[i].at(-1);
      return row ? `${name} ${show(row[1])} (${when(row[0])})` : `${name}: no figure`;
    }).join(", ");
  }
  const keyOf = list => list.map(({name, color}) => `<span><i style="background:${color}"></i>${escaped(name)}</span>`).join("");

  // The numbers below a chart, a row per date. Countries can publish one figure more or less often, so then a row is
  // as long as the longest of their periods and has each one's last figure in it
  const LENGTHS = ["day", "month", "quarter"];
  function numberRows(list, every, form) {
    const longest = LENGTHS[Math.max(LENGTHS.indexOf(every), ...list.map(c => LENGTHS.indexOf(c.found?.every)))];
    const mixed = list.some(c => c.found && (c.found.every || every) !== longest);
    const start = d => !mixed || longest === "day" ? d : longest === "month" ? `${d.slice(0, 7)}-01` : `${d.slice(0, 5)}${String(Math.floor((d.slice(5, 7) - 1) / 3) * 3 + 1).padStart(2, "0")}-01`;
    const maps = list.map(c => new Map((c.found?.points || []).map(([d, v]) => [start(d), v])));
    const days = [...new Set(maps.flatMap(m => [...m.keys()]))].sort().reverse().slice(0, 60);
    return days.map(d => `<tr><td>${SPAN[longest](d)}</td>${maps.map((m, i) => `<td>${m.has(d) ? form(m.get(d)) + (list[i].found.every === "year" ? ` in all of ${d.slice(0, 4)}` : "") : ""}</td>`).join("")}</tr>`);
  }

  function buildSection({id, title, every, show, choices}) {
    const section = document.createElement("section");
    section.innerHTML = `<div class="row economyHead"><h2>${title}</h2><select id="${id}Choice" aria-label="Figure for ${title.toLowerCase()}">${choices.map(([key, name]) => `<option value="${key}">${name}</option>`).join("")}</select></div>
      <div class="key"></div>
      <div class="economyChart"></div><div class="read"></div><p class="note"></p>
      <details><summary>Show the numbers</summary><div class="scroll" tabindex="0" role="region" aria-label="Numbers for ${title.toLowerCase()}"><table></table></div></details>`;
    const chart = timeChart(section.querySelector(".economyChart"), COLORS, "The chosen figure in each country over time");
    const draw = () => {
      const [key, name, about, own] = choices.find(c => c[0] === $(`${id}Choice`).value);
      const form = own || show;
      const list = shown().map(c => ({...c, found: figure(c.code, key)}));
      section.querySelector(".key").innerHTML = keyOf(list);
      chart.sets = COLORS.map((_, place) => list.find(c => c.place === place)?.found?.points || []);
      for (const line of chart.lines) line.applyOptions({priceFormat: {type: "custom", minMove: 0.01, formatter: form}});
      const line = section.querySelector(".read");
      chart.hover = time => line.textContent = (time ? "" : "Latest: ") + list.map(({code, name, found}) => {
        const row = found && (time ? found.points.findLast(([d]) => d <= time) : found.points.at(-1));
        return row ? `${name} ${form(row[1])} (${SPAN[found.every || every](row[0])}${found.area ? `, ${found.area}` : ""})` : `${name}: ${found ? "no figure" : absent(code, key)}`;
      }).join(", ");
      chart.hover(null);
      chart.draw();
      const sources = [...new Set(list.map(c => c.found?.source).filter(Boolean))];
      section.querySelector("p.note").textContent = `${about} ${sources.length ? `Source: ${sources.join(" and ")}.` : ""}`;
      table(section.querySelector("details table"), [name, ...list.map(c => escaped(c.name) + (c.found?.area ? ` (${c.found.area})` : ""))], numberRows(list, every, form), "No figures.");
    };
    section.querySelector("select").onchange = draw;
    return {section, draw};
  }

  // ---- yield curves and spreads
  const MATURITY = y => y < 1 ? `${y * 12} months` : y === 1 ? "1 year" : `${y} years`;
  const SPREADS = [["us_slope", "US, 10-year minus 2-year", points], ["ca_slope", "Canada, 10-year minus 2-year", points],
    ["us_company", "US company bonds (Baa) minus 10-year government bond", points], ["us_risky", "US high-risk company bonds minus government bonds", points]];

  function buildBonds() {
    const section = document.createElement("section");
    section.innerHTML = `<h2>Bond market</h2><p class="dim" id="bondOnly" style="margin-bottom:12px" hidden>Only for the US and Canada, because no free source has all the yields of the other countries.</p><div class="economyPair">
      <div><h3>Yield curves</h3><div class="key">${COUNTRIES.map(([, name, color]) => `<span><i style="background:${color}"></i>${name}</span>`).join("")}<span><i class="dashed" style="border-color:var(--dim)"></i>A year earlier</span></div>
        <div id="curveChart"></div><div class="read" id="curveDay"></div>
        <details><summary>Show the numbers</summary><table id="curveTable"></table></details></div>
      <div><h3>10-year minus 2-year yield</h3><div class="key">${COUNTRIES.map(([, name, color]) => `<span><i style="background:${color}"></i>${name}</span>`).join("")}</div>
        <div class="economyChart"></div><div class="read"></div></div></div>
      <table id="spreadTable" style="margin-top:16px"></table>
      <p class="note">A yield curve shows what governments pay to borrow for a short or a long time. It usually slopes up. When 2-year yields are above 10-year ones, so below zero on the right, investors expect rates to fall, and recessions have often followed, though not every time and with long delays.</p>
      <p class="note">Company bonds pay more than government bonds because companies can fail. That extra widens when investors get worried.</p><p><button type="button" class="link" id="toBonds">See more in the Bonds tab</button>: more countries and years, single bonds, and what rates do to yours.</p><p id="bondSource"></p>`;
    section.querySelector("#toBonds").onclick = () => goToTab("bonds");
    const slope = timeChart(section.querySelector(".economyChart"), [US, CA], "10-year minus 2-year yield over time");
    for (const line of slope.lines) line.applyOptions({priceFormat: {type: "custom", minMove: 0.01, formatter: v => minus(v.toFixed(2))}});
    slope.lines[0].createPriceLine({price: 0, color: ink("#8ea3b5"), lineWidth: 1, lineStyle: 0, axisLabelVisible: false});
    const draw = () => {
      $("bondOnly").hidden = !places.some(code => others.names[code]);
      slope.sets = COUNTRIES.map(([code]) => latest.series[`${code}_slope`]?.points || []);
      slope.hover = time => section.querySelector(".economyChart+.read").textContent = `${time ? "" : "Latest: "}${readout(slope.sets, day, points, time)}`;
      slope.hover(null);
      slope.draw();
      drawCurve();
      const back = (rows, days) => { const limit = new Date(rows.at(-1)[0] + "T00:00Z"); limit.setUTCDate(limit.getUTCDate() - days); return rows.findLast(([d]) => d <= limit.toISOString().slice(0, 10)); };
      table($("spreadTable"), ["Yield difference", "Now", "A month earlier", "A year earlier"], SPREADS.filter(([key]) => latest.series[key]).map(([key, name, form]) => {
        const rows = latest.series[key].points, cell = row => `<td>${row ? form(row[1]) : "n/a"}</td>`;
        return `<tr><td>${name}</td>${cell(rows.at(-1))}${cell(back(rows, 30))}${cell(back(rows, 365))}</tr>`;
      }), "No figures.");
      const sources = [...new Set(["us_slope", "ca_slope", "us_company", "us_risky"].map(k => latest.series[k]?.source).filter(Boolean))];
      $("bondSource").textContent = `Source: ${sources.join(", ")}.`;
    };
    return {section, draw};
  }

  function drawCurve() {
    const box = $("curveChart"), width = box?.clientWidth, height = box?.clientHeight;
    if (!width) return;    // also before the first figures, when the chart does not exist
    const curves = COUNTRIES.filter(([code]) => latest.curves[code]).map(([code, name, color]) => ({name, color, ...latest.curves[code]}));
    const all = curves.flatMap(c => [...c.now.points, ...c.year_ago.points]);
    if (!all.length) { box.textContent = "No figures right now."; return; }
    const low = Math.floor(Math.min(...all.map(p => p[1])) * 2) / 2, high = Math.ceil(Math.max(...all.map(p => p[1])) * 2) / 2 || 1;
    const maturities = [...new Set(all.map(p => p[0]))].sort((a, b) => a - b);
    // Evenly spaced, because the short maturities would sit on top of each other on a true scale
    const x = m => 40 + maturities.indexOf(m) / Math.max(1, maturities.length - 1) * (width - 64), y = v => 10 + (high - v) / (high - low || 1) * (height - 40);
    const step = high - low > 3 ? 1 : 0.5;
    let grid = "";
    for (let v = low; v <= high + 1e-9; v += step) grid += `<line class="grid" x1="40" x2="${width - 24}" y1="${y(v)}" y2="${y(v)}"/><text x="34" y="${y(v) + 4}" text-anchor="end">${v.toFixed(1)}</text>`;
    const path = (rows, color, dash) => rows.length ? `<path d="M${rows.map(([m, v]) => `${x(m).toFixed(1)} ${y(v).toFixed(1)}`).join("L")}" fill="none" stroke="${color}" stroke-width="2" ${dash ? 'stroke-dasharray="4 4" opacity=".7"' : ""}/>` : "";
    box.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Yield curves of the US and Canada">${grid}
      ${maturities.map(m => `<text x="${x(m)}" y="${height - 6}" text-anchor="middle">${m < 1 ? `${m * 12}m` : `${m}y`}</text>`).join("")}
      ${curves.map(c => path(c.year_ago.points, c.color, true) + path(c.now.points, c.color) + c.now.points.map(([m, v]) => `<circle cx="${x(m)}" cy="${y(v)}" r="4" fill="${c.color}" stroke="var(--panel)" stroke-width="2"/>`).join("")).join("")}
      <line id="curveCross" y1="10" y2="${height - 30}" stroke="var(--dim)" visibility="hidden"/><g id="curveHover" pointer-events="none"></g></svg>`;
    const at = (rows, m) => { const p = rows.find(p => p[0] === m); return p ? pct(p[1], 2) : "n/a"; };
    const idle = () => { $("curveDay").textContent = curves.map(c => `${c.name} on ${day(c.now.day)}`).join(", ") + ". Yields in percent a year."; $("curveCross").setAttribute("visibility", "hidden"); $("curveHover").innerHTML = ""; };
    box.onpointermove = e => {
      const at_x = e.clientX - box.getBoundingClientRect().left, m = maturities.reduce((a, b) => Math.abs(x(b) - at_x) < Math.abs(x(a) - at_x) ? b : a);
      $("curveCross").setAttribute("x1", x(m)); $("curveCross").setAttribute("x2", x(m)); $("curveCross").setAttribute("visibility", "visible");
      const at_y = e.clientY - box.getBoundingClientRect().top;
      const values = curves.flatMap(c => [...c.now.points, ...c.year_ago.points]).filter(p => p[0] === m).map(p => p[1]);
      const v = values.reduce((a, b) => Math.abs(y(b) - at_y) < Math.abs(y(a) - at_y) ? b : a);
      const tag = (left, top, wide, words) => `<rect x="${left}" y="${top}" width="${wide}" height="20" rx="3" fill="var(--text)"/><text x="${left + wide / 2}" y="${top + 14}" text-anchor="middle" style="fill:var(--bg);font-weight:700">${words}</text>`;
      const dots = curves.flatMap(c => c.now.points.filter(p => p[0] === m).map(p => `<circle cx="${x(m)}" cy="${y(p[1])}" r="7" fill="${c.color}"/>`)).join("");
      $("curveCross").setAttribute("stroke-dasharray", "6 6");
      $("curveHover").innerHTML = `<line x1="40" x2="${width - 24}" y1="${y(v)}" y2="${y(v)}" stroke="var(--dim)" stroke-dasharray="6 6"/>${dots}` +
        tag(0, y(v) - 10, 40, v.toFixed(2)) + tag(Math.min(x(m) - 24, width - 48), height - 20, 48, m < 1 ? `${m * 12}m` : `${m}y`);
      $("curveDay").textContent = `${MATURITY(m)}: ` + curves.map(c => `${c.name} ${at(c.now.points, m)}, a year earlier ${at(c.year_ago.points, m)}`).join(". ");
    };
    box.onpointerleave = idle;
    idle();
    table($("curveTable"), ["Length of the loan", ...curves.flatMap(c => [c.name, "A year earlier"])], maturities.map(m => `<tr><td>${MATURITY(m)}</td>${curves.map(c => `<td>${at(c.now.points, m)}</td><td>${at(c.year_ago.points, m)}</td>`).join("")}</tr>`));
  }
  new ResizeObserver(drawCurve).observe(panel);

  // ---- the table at the top
  function drawGlance() {
    const list = shown(), upper = text => text[0].toUpperCase() + text.slice(1);
    // yearAgo: compare with a year earlier and not with the figure before
    const cell = (code, key, form, every, yearAgo) => {
      const found = figure(code, key), now = found?.points.at(-1);
      if (!now) return `<td><span>${upper(absent(code, key))}</span></td>`;
      const often = found.every || every, when = SPAN[often], then = found.points.at(-1 - (yearAgo ? {day: 52, month: 12}[often] : 1));    // days are kept as weeks
      const low = code === "us" && key === "policy" ? figure("us", "policy_low")?.points.at(-1) : null;
      return `<td><b>${low ? `${form(low[1])} to ` : ""}${form(now[1])}</b><div>${when(now[0])}${then ? `, ${low ? "top was " : ""}${form(then[1])} ${yearAgo ? "a year earlier" : `in ${when(then[0])}`}` : ""}${key === "policy" && often === "month" ? ". Overnight rate between banks" : ""}${found.area ? `. For the ${found.area}` : ""}</div></td>`;
    };
    const row = (name, ...how) => `<tr><td>${name}</td>${list.map(c => cell(c.code, ...how)).join("")}</tr>`;
    const home = list.some(c => !others.names[c.code]), away = list.some(c => others.names[c.code]);
    const guess = list.some(c => c.code === "us") && figure("us", "gdp_now")?.points.at(-1);
    $("economyGlance").classList.toggle("many", list.length > 2);
    $("economyGlance").innerHTML = `<tr><th><span class="unseen">Name</span></th>${list.map(({code, name}) => `<th>${escaped(name)}${list.length > 1 ? `<button type="button" class="plain" data-remove="${code}" title="Remove ${escaped(name)}" aria-label="Remove ${escaped(name)}">×</button>` : ""}</th>`).join("")}</tr>` +
      row("Central bank rate", "policy", exact, "day", true) +
      row("Inflation, past year", "cpi", v => pct(v), "month") +
      row("Unemployment rate", "unemployment", v => pct(v), "month") +
      (home ? row("New jobs in the month", "new_jobs", people, "month") : "") +
      (away ? row("Employment growth, past year", "jobs", v => pct(v), "month") : "") +
      row("Economic growth, yearly rate", "gdp", v => pct(v), "quarter") +
      (away ? row("Economic growth, past year", "gdp_year", v => pct(v), "quarter") : "") +
      row("10-year government bond", "10y", exact, "day", true) +
      (guess && guess[0] > (figure("us", "gdp")?.points.at(-1)[0] || "") ? `<tr><td>Growth estimate, ${quarter(guess[0])}</td>${list.map(c => c.code === "us" ? `<td><b>${pct(guess[1])}</b><div>GDPNow, a running estimate by the Atlanta Fed, not an official figure</div></td>` : "<td><span>No similar free source</span></td>").join("")}</tr>` : "");
  }

  let latest = null, parts = null;
  function draw(r) {
    latest = r;
    const failed = [...new Set([...r.failed, ...others.failed])];
    $("economyMsg").textContent = `Downloaded ${when(r.at)}. Statistics come out weeks after the month or quarter they describe, so each shows its own date.` +
      (failed.length ? ` No answer from ${failed.join(" and ")}, so some figures are missing or older.` : "");
    drawGlance();
    body.hidden = false;
    body.style.display = "";
    if (!parts) {
      parts = [...SECTIONS.map(buildSection), buildBonds()];
      const pair = document.createElement("div");
      pair.id = "economyFigures";
      pair.append(...parts.slice(0, -1).map(p => p.section));
      body.append(pair, parts.at(-1).section);
    }
    parts.forEach(p => p.draw());
  }

  // ---- currencies and commodities
  const PERIODS = [["day", "1 day"], ["week", "1 week"], ["month", "1 month"], ["ytd", "This year"], ["year", "1 year"]];
  const price = v => v.toLocaleString("en-US", v < 10 ? {minimumFractionDigits: 4, maximumFractionDigits: 4} : {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const move = v => v === null ? "<td>n/a</td>" : `<td class="${tone(v)}">${v > 0 ? "+" : ""}${pct(v * 100, 2)}</td>`;
  const priceCharts = [...panel.querySelectorAll(".economyMoney")].map(box => {
    box.innerHTML = `<div class="dim" role="status">Loading…</div><div style="overflow-x:auto"><table class="priceTable"></table></div><div class="key" hidden><span></span></div><div class="economyChart"></div><div class="read"></div><p class="note"></p>`;
    const chart = timeChart(box.querySelector(".economyChart"), [US], "Price over time");
    chart.lines[0].applyOptions({priceFormat: {type: "custom", minMove: 0.0001, formatter: price}});
    const made = {rows: [], shown: null, status: box.firstElementChild, draw() {
      const row = this.rows.find(r => r.symbol === this.shown) || this.rows[0];
      if (!row) return;
      this.shown = row.symbol;
      table(box.querySelector("table"), ["", "Price", ...PERIODS.map(p => p[1])], this.rows.map(r => `<tr class="${r === row ? "shown" : ""}"><td><button class="link" data-price="${r.symbol}" aria-pressed="${r === row}" title="Show its chart">${escaped(r.name)}</button><div>${escaped(r.about)}${r.monthly ? `. Average of ${month(r.date)}, as there is no free daily price` : ""}</div></td><td>${price(r.price)}</td>${PERIODS.map(([key]) => move(r[key])).join("")}</tr>`));
      chart.sets = [row.points];
      const line = box.querySelector(".read");
      chart.hover = time => { const p = time && row.points.findLast(([d]) => d <= time); line.textContent = p ? `${row.name}, ${row.monthly ? month(p[0]) : day(p[0])}: ${price(p[1])}` : `${row.name}, ${row.monthly ? "monthly" : "weekly"}. Point at the chart to see a value. Click another name to show it here.`; };
      chart.hover(null);
      chart.draw();
      box.querySelector("p.note").textContent = `Prices from Yahoo, latest ${day(this.rows.map(r => r.date).sort().at(-1))}. They can be 10 to 15 minutes late.` + (box.dataset.group === "commodities" ? " These are futures, contracts for delivery in the coming months. A jump can come from the switch to the next contract. Coal is different: it is the International Monetary Fund's average price of each month, through FRED, and comes out a few weeks after the month ends." : " A higher USD/CAD means a weaker Canadian dollar.") + (years() > 5 && !row.monthly ? " These charts go back 5 years." : "");
    }};
    box.onclick = e => { if (e.target.dataset.price) { made.shown = e.target.dataset.price; made.draw(); box.querySelector(`[data-price="${CSS.escape(made.shown)}"]`).focus(); } };
    return {group: box.dataset.group, ...made, made};
  });
  function years() { return Number($("economyYears").value); }

  async function loadPrices() {
    try {
      const r = await api("/api/economy/prices");
      for (const {group, made} of priceCharts) {
        made.rows = r[group];
        const late = r.failed.filter(name => made.rows.some(row => row.name === name));
        made.status.textContent = made.rows.length ? late.length ? `There is no new price for ${late.join(", ")}, so the last known ones are shown.` : "" : "Yahoo didn't send these prices. Try again in 15 minutes.";
        made.draw();
      }
    } catch (e) {
      for (const {made} of priceCharts) made.status.textContent = `Couldn't update these at ${clock()}: ${e.message}`;
    }
  }

  // ---- calendar, in the time zone of the person's computer
  const FLAG = {US: "United States", CA: "Canada"};
  const value = (v, unit) => v === null ? "" : unit === "K" ? minus(`${Math.round(v * 1000).toLocaleString("en-US")}`) : minus(`${v}${unit}`);
  function eventRows(events) {
    let lastDay = "";
    return events.flatMap(e => {
      const when = new Date(e.time), title = when.toLocaleDateString("en-US", {weekday: "long", month: "long", day: "numeric"});
      const head = title === lastDay ? [] : [`<tr class="day"><td colspan="6">${title}</td></tr>`];
      lastDay = title;
      return [...head, `<tr><td>${when.toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"})}</td><td>${FLAG[e.country]}</td><td>${escaped(e.name)}${e.period ? ` <span class="dim">${escaped(e.period)}</span>` : ""}</td><td>${value(e.previous, e.unit)}</td><td>${value(e.expected, e.unit)}</td><td>${value(e.actual, e.unit)}</td></tr>`];
    });
  }
  async function loadCalendar() {
    try {
      const r = await api("/api/economy/calendar");
      const head = ["Time", "Country", "Announcement", "Last time", "Expected", "Result"], now = new Date();
      const coming = r.events.filter(e => new Date(e.time) >= now), past = r.events.filter(e => new Date(e.time) < now).reverse();
      const show = (el, events, empty) => {
        const expected = events.some(e => e.expected !== null), actual = events.some(e => e.actual !== null);
        table(el, head, eventRows(events), empty);
        if (!expected || !actual) for (const row of el.rows) if (row.cells.length === 6) { if (!actual) row.cells[5].remove(); if (!expected) row.cells[4].remove(); }
      };
      show($("economyEvents"), coming, "No announcements listed.");
      show($("economyResults"), past, "No results listed.");
      $("calendarMsg").textContent = "Stocks, bonds and currencies often jump when one of these is a surprise." + (r.failed ? " Yahoo didn't answer, so this list is older." : "");
      $("calendarNote").textContent = `Times are in your computer's time zone. The list comes from Yahoo, which looks about three weeks ahead and can miss some, so later dates have only the interest rate decisions, from the central banks. Dates can change.`;
    } catch (e) {
      $("calendarMsg").textContent = `Couldn't update the calendar at ${clock()}: ${e.message}`;
    }
  }

  let asked = 0;
  async function loadOthers() {
    const id = ++asked, codes = places.filter(code => code && !COUNTRIES.some(c => c[0] === code));
    loadingOthers = codes.some(code => !Object.keys(others.series).some(key => key.startsWith(`${code}_`)));
    if (loadingOthers && latest) draw(latest);
    let found;
    try {
      if (!Object.keys(others.names).length) {    // the list is ready at once and the figures can take a while
        others = await api("/api/economy/countries");
        drawPicker();
        if (latest) draw(latest);
      }
      found = await api(`/api/economy/countries?codes=${codes.join(",")}`);
    } catch (e) {
      found = {...others, failed: ["the sources of the other countries"]};
    }
    if (id !== asked) return;
    others = found;
    loadingOthers = false;
    drawPicker();
    if (latest) draw(latest);
  }

  let request = 0, started = false;
  async function update() {
    const id = ++request;
    started = true;
    $("economyRefresh").disabled = true;
    const rest = Promise.all([loadPrices(), loadCalendar(), loadOthers()]);
    try {
      const r = await api("/api/economy");
      if (id === request) draw(r);
    } catch (e) {
      if (id === request) $("economyMsg").textContent = `Couldn't update this at ${clock()}: ${e.message}`;
    }
    await rest;
    if (id === request) $("economyRefresh").disabled = false;
  }
  $("economyRefresh").onclick = update;
  $("economyToCurrencies").onclick = () => goToTab("currencies");
  $("economyYears").onchange = () => { parts?.forEach(p => p.draw()); priceCharts.forEach(m => m.made.draw()); };

  // Reads nothing until the tab is opened. The app keeps each download for some hours, so opening it again is quick.
  const isOpen = () => panel.classList.contains("open");
  const onOpen = () => { if (isOpen() && !started) update(); };
  addEventListener("hashchange", onOpen);
  document.addEventListener("autorefresh", () => { if (isOpen()) { loadPrices(); loadCalendar(); } });
  onOpen();
})();
