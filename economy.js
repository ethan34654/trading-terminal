// Economy dashboard: the US and Canada side by side. Uses $, api, tone, clock and table from index.html.
(() => {
  const US = "#338ced", CA = "#e76624";    // checked for color blindness on this background
  const COUNTRIES = [["us", "United States", US], ["ca", "Canada", CA]];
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
      #economyGlance td{width:36%}#economyGlance td:first-child{width:28%}
      #economyGlance td div{color:var(--dim);font-size:12px}
      .economyHead{justify-content:space-between}.economyHead h2{margin:0}
      .economyKey{display:flex;flex-wrap:wrap;gap:4px 20px;margin:12px 0 4px}
      .economyKey i{display:inline-block;width:14px;height:0;border-top:3px solid;margin-right:6px;vertical-align:middle}
      .economyKey i.then{border-top-style:dashed}
      .economyChart{height:240px}
      .economyDay{min-height:20px;margin-top:4px}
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
      <div class="row economyHead"><h2>The economy now</h2><div class="row"><label for="economyYears" class="dim">Charts show</label>
        <select id="economyYears"><option value="2">2 years</option><option value="5" selected>5 years</option><option value="10">10 years</option></select>
        <button type="button" id="economyRefresh" class="plain">Refresh</button></div></div>
      <div id="economyMsg" role="status">Loading. The first time takes a few seconds…</div>
      <table id="economyGlance"></table>
    </section>
    <div id="economyBody" class="panel open" hidden></div>
    <section id="fxSection"><h2>Currencies</h2><div class="economyMoney" data-group="currencies"></div></section>
    <section><h2>Commodities</h2><div class="economyMoney" data-group="commodities"></div></section>
    <section><h2>Coming announcements</h2><div id="calendarMsg" class="dim" role="status">Loading…</div>
      <table id="economyEvents"></table>
      <details id="economyPast"><summary>Results of the past week</summary><table id="economyResults"></table></details>
      <p id="calendarNote" class="note"></p></section>`;
  const body = $("economyBody");
  body.style.display = "none";    // .panel sets its own display, which beats the hidden attribute

  const day = (iso, options = {month: "short", day: "numeric", year: "numeric"}) => new Date(iso.slice(0, 10) + "T00:00").toLocaleDateString("en-US", options);
  const month = iso => day(iso, {month: "short", year: "numeric"});
  const quarter = iso => `Q${Math.ceil(Number(iso.slice(5, 7)) / 3)} ${iso.slice(0, 4)}`;
  const minus = text => text.replace("-", "−");
  const pct = (v, digits = 1) => minus(`${v.toFixed(digits)}%`);
  const points = v => minus(`${v.toFixed(2)} points`);
  const people = v => `${v > 0 ? "+" : ""}${minus(Math.round(v * 1000).toLocaleString("en-US"))}`;
  const exact = v => pct(v, 2);
  const since = () => { const d = new Date(); d.setFullYear(d.getFullYear() - $("economyYears").value); return d.toISOString().slice(0, 10); };
  const escaped = text => { const el = document.createElement("i"); el.textContent = text; return el.innerHTML; };

  // ---- line charts. Each remembers its data, so that the length of time can change without a new download
  const charts = [];
  function timeChart(box, colors) {
    const chart = newChart(box, {
      autoSize: true, handleScroll: false, handleScale: false,    // so the page scrolls normally over it
      layout: {background: {color: "#162433"}, textColor: "#8ea3b5"},
      grid: {vertLines: {visible: false}, horzLines: {color: "#223446"}},
      timeScale: {borderColor: "#2a3d50"}, rightPriceScale: {borderColor: "#2a3d50"},
    });
    const lines = colors.map(color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false}));
    const made = {chart, lines, sets: [], hover: () => {}, draw() {
      const from = since();
      this.sets.forEach((rows, i) => lines[i].setData(rows.filter(([d]) => d >= from).map(([time, value]) => ({time, value}))));
      chart.timeScale().fitContent();
    }};
    chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
    chart.subscribeCrosshairMove(e => made.hover(typeof e.time === "string" ? e.time : e.time ? `${e.time.year}-${String(e.time.month).padStart(2, "0")}-${String(e.time.day).padStart(2, "0")}` : null));
    charts.push(made);
    return made;
  }

  // The figures that a chart can show. when: how to write its date. show: how to write its value
  const SECTIONS = [
    {id: "policy", title: "Interest rates", when: day, show: exact, choices: [
      ["policy", "Central bank rate", "The rate that the Federal Reserve and the Bank of Canada set. Loans, mortgages and savings follow it. The US line is the top of the Fed's range."],
      ["2y", "2-year government bond", "What investors ask to lend to the government for 2 years. It moves with where they expect the central bank's rate to go."],
      ["10y", "10-year government bond", "The safe return that mortgages, company loans and stock values are measured against."]]},
    {id: "inflation", title: "Inflation", when: month, show: v => pct(v), choices: [
      ["cpi", "Consumer prices (CPI)", "How much more households pay than a year earlier. Both central banks aim for 2%, the Fed by a similar measure called PCE. US prices of October 2025 were never collected because of a government shutdown, so October 2026 has no figure."],
      ["core", "Consumer prices without food and energy", "Food and energy prices jump around, so this shows the underlying trend better."],
      ["ppi", "Producer prices (PPI)", "What producers get for their goods, compared with a year earlier. It can reach shops later. The US figure also covers services and Canada's covers only industrial goods, so compare each with its own past."]]},
    {id: "jobs", title: "Jobs", when: month, show: v => pct(v), choices: [
      ["unemployment", "Unemployment rate", "People without a job who are looking for one, as a part of the workforce. The two countries count slightly differently, which makes Canada's rate about 1 point higher."],
      ["jobs", "Employment growth, past year", "How many more people have a job than a year earlier. The US figure asks employers and the Canadian one asks households."],
      ["new_jobs", "New jobs each month", "The change since the month before. Canada has about an eighth of the US workforce, so its numbers are smaller, and they jump around more.", people]]},
    {id: "growth", title: "Economic growth", when: quarter, show: v => pct(v), choices: [
      ["gdp_year", "GDP, past year", "How much more the country produces than a year earlier, after inflation."],
      ["gdp", "GDP, quarter at a yearly rate", "One quarter's growth, as if it went on for a year. This is the number in most US headlines."]]},
  ];

  function readout(set, when, show, time) {
    return COUNTRIES.map(([, name], i) => {
      const row = time ? set[i].findLast(([d]) => d <= time) : set[i].at(-1);
      return row ? `${name} ${show(row[1])} (${when(row[0])})` : `${name}: no figure`;
    }).join(", ");
  }

  function buildSection({id, title, when, show, choices}) {
    const section = document.createElement("section");
    section.innerHTML = `<div class="row economyHead"><h2>${title}</h2><select id="${id}Choice" aria-label="Figure for ${title.toLowerCase()}">${choices.map(([key, name]) => `<option value="${key}">${name}</option>`).join("")}</select></div>
      <div class="economyKey">${COUNTRIES.map(([, name, color]) => `<span><i style="border-color:${color}"></i>${name}</span>`).join("")}</div>
      <div class="economyChart"></div><div class="economyDay dim"></div><p class="note"></p>
      <details><summary>Show the numbers</summary><div class="scroll" tabindex="0" role="region" aria-label="Numbers for ${title.toLowerCase()}"><table></table></div></details>`;
    const chart = timeChart(section.querySelector(".economyChart"), [US, CA]);
    const draw = () => {
      const [key, name, about, own] = choices.find(c => c[0] === $(`${id}Choice`).value);
      const form = own || show;
      const found = COUNTRIES.map(([code]) => latest.series[`${code}_${key}`]);
      chart.sets = found.map(f => f ? f.points : []);
      for (const line of chart.lines) line.applyOptions({priceFormat: {type: "custom", minMove: 0.01, formatter: form}});
      const line = section.querySelector(".economyDay");
      chart.hover = time => line.textContent = `${time ? "" : "Latest: "}${readout(chart.sets, when, form, time)}`;
      chart.hover(null);
      chart.draw();
      const sources = [...new Set(found.filter(Boolean).map(f => f.source))];
      section.querySelector("p.note").textContent = `${about} ${sources.length ? `Source: ${sources.join(" and ")}.` : ""}`;
      const maps = chart.sets.map(rows => new Map(rows));
      const days = [...new Set(chart.sets.flatMap(rows => rows.map(r => r[0])))].sort().reverse().slice(0, 60);
      table(section.querySelector("details table"), [name, "United States", "Canada"], days.map(d => `<tr><td>${when(d)}</td>${maps.map(m => `<td>${m.has(d) ? form(m.get(d)) : ""}</td>`).join("")}</tr>`), "No figures.");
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
    section.innerHTML = `<h2>Bond market</h2><div class="economyPair">
      <div><h3>Yield curves</h3><div class="economyKey">${COUNTRIES.map(([, name, color]) => `<span><i style="border-color:${color}"></i>${name}</span>`).join("")}<span><i class="then" style="border-color:var(--dim)"></i>A year earlier</span></div>
        <div id="curveChart"></div><div class="dim" id="curveDay"></div>
        <details><summary>Show the numbers</summary><table id="curveTable"></table></details></div>
      <div><h3>10-year minus 2-year yield</h3><div class="economyKey">${COUNTRIES.map(([, name, color]) => `<span><i style="border-color:${color}"></i>${name}</span>`).join("")}</div>
        <div class="economyChart"></div><div class="economyDay dim"></div></div></div>
      <table id="spreadTable" style="margin-top:16px"></table>
      <p class="note">A yield curve shows what governments pay to borrow for a short or a long time. It usually slopes up. When 2-year yields are above 10-year ones, so below zero on the right, investors expect rates to fall, and recessions have often followed, though not every time and with long delays.</p>
      <p class="note">Company bonds pay more than government bonds because companies can fail. That extra widens when investors get worried.</p><p id="bondSource"></p>`;
    const slope = timeChart(section.querySelector(".economyChart"), [US, CA]);
    for (const line of slope.lines) line.applyOptions({priceFormat: {type: "custom", minMove: 0.01, formatter: v => minus(v.toFixed(2))}});
    slope.lines[0].createPriceLine({price: 0, color: ink("#8ea3b5"), lineWidth: 1, lineStyle: 0, axisLabelVisible: false});
    const draw = () => {
      slope.sets = COUNTRIES.map(([code]) => latest.series[`${code}_slope`]?.points || []);
      slope.hover = time => section.querySelector(".economyDay").textContent = `${time ? "" : "Latest: "}${readout(slope.sets, day, points, time)}`;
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
    const s = latest.series;
    const last = key => s[key]?.points.at(-1);
    const before = (key, back) => s[key]?.points.at(-1 - back);
    const cell = (key, form, when, back, word) => {
      const now = last(key), then = before(key, back);
      return now ? `<td><b>${form(now[1])}</b><div>${when(now[0])}${then ? `, ${form(then[1])} ${word || `in ${when(then[0])}`}` : ""}</div></td>` : "<td><span>No figure right now</span></td>";
    };
    const range = us => us && last("us_policy") ? `<td><b>${last("us_policy_low") ? `${pct(last("us_policy_low")[1], 2)} to ` : ""}${pct(last("us_policy")[1], 2)}</b><div>${day(last("us_policy")[0])}${before("us_policy", 52) ? `, top was ${pct(before("us_policy", 52)[1], 2)} a year earlier` : ""}</div></td>` : us ? "<td><span>No figure right now</span></td>" : cell("ca_policy", exact, day, 52, "a year earlier");
    const row = (name, key, form, when, back, word) => `<tr><td>${name}</td>${["us", "ca"].map(c => cell(`${c}_${key}`, form, when, back, word)).join("")}</tr>`;
    $("economyGlance").innerHTML = "<tr><th></th><th>United States</th><th>Canada</th></tr>" +
      `<tr><td>Central bank rate</td>${range(true)}${range(false)}</tr>` +
      row("Inflation, past year", "cpi", v => pct(v), month, 1) +
      row("Unemployment rate", "unemployment", v => pct(v), month, 1) +
      row("New jobs in the month", "new_jobs", people, month, 1) +
      row("Economic growth, yearly rate", "gdp", v => pct(v), quarter, 1) +
      row("10-year government bond", "10y", exact, day, 52, "a year earlier") +
      (last("us_gdp_now") && last("us_gdp_now")[0] > (last("us_gdp")?.[0] || "") ? `<tr><td>Growth estimate, ${quarter(last("us_gdp_now")[0])}</td><td><b>${pct(last("us_gdp_now")[1])}</b><div>GDPNow, a running estimate by the Atlanta Fed, not an official figure</div></td><td><span>No similar free source</span></td></tr>` : "");
  }

  let latest = null, parts = null;
  function draw(r) {
    latest = r;
    $("economyMsg").textContent = `Downloaded ${new Date(r.at * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"})}. Statistics come out weeks after the month or quarter they describe, so each shows its own date.` +
      (r.failed.length ? ` No answer from ${r.failed.join(" and ")}, so some figures are missing or older.` : "");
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
    box.innerHTML = `<div class="dim" role="status">Loading…</div><div style="overflow-x:auto"><table class="priceTable"></table></div><div class="economyKey" hidden><span></span></div><div class="economyChart"></div><div class="economyDay dim"></div><p class="note"></p>`;
    const chart = timeChart(box.querySelector(".economyChart"), [US]);
    chart.lines[0].applyOptions({priceFormat: {type: "custom", minMove: 0.0001, formatter: price}});
    const made = {rows: [], shown: null, status: box.firstElementChild, draw() {
      const row = this.rows.find(r => r.symbol === this.shown) || this.rows[0];
      if (!row) return;
      this.shown = row.symbol;
      table(box.querySelector("table"), ["", "Price", ...PERIODS.map(p => p[1])], this.rows.map(r => `<tr class="${r === row ? "shown" : ""}"><td><button class="link" data-price="${r.symbol}" aria-pressed="${r === row}" title="Show its chart">${escaped(r.name)}</button><div>${escaped(r.about)}</div></td><td>${price(r.price)}</td>${PERIODS.map(([key]) => move(r[key])).join("")}</tr>`));
      chart.sets = [row.points];
      const line = box.querySelector(".economyDay");
      chart.hover = time => { const p = time && row.points.findLast(([d]) => d <= time); line.textContent = p ? `${row.name}, ${day(p[0])}: ${price(p[1])}` : `${row.name}, weekly. Point at the chart to see a value. Click another name to show it here.`; };
      chart.hover(null);
      chart.draw();
      box.querySelector("p.note").textContent = `Prices from Yahoo, latest ${day(this.rows.map(r => r.date).sort().at(-1))}. They can be 10 to 15 minutes late.` + (box.dataset.group === "commodities" ? " These are futures, contracts for delivery in the coming months. A jump can come from the switch to the next contract." : " A higher USD/CAD means a weaker Canadian dollar.") + (years() > 5 ? " These charts go back 5 years." : "");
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
        made.status.textContent = made.rows.length ? "" : "Yahoo didn't send these prices. Try again in 15 minutes.";
        made.draw();
      }
      if (r.failed.length) priceCharts[0].made.status.textContent = `Yahoo didn't update ${r.failed.join(", ")}.`;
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

  let request = 0, started = false;
  async function update() {
    const id = ++request;
    started = true;
    $("economyRefresh").disabled = true;
    const rest = Promise.all([loadPrices(), loadCalendar()]);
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
  $("economyYears").onchange = () => { parts?.forEach(p => p.draw()); priceCharts.forEach(m => m.made.draw()); };

  // Reads nothing until the tab is opened. The app keeps each download for some hours, so opening it again is quick.
  const isOpen = () => panel.classList.contains("open");
  const onOpen = () => { if (isOpen() && !started) update(); };
  addEventListener("hashchange", onOpen);
  document.addEventListener("autorefresh", () => { if (isOpen()) { loadPrices(); loadCalendar(); } });
  onOpen();
})();
