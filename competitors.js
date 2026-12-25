// Two to five companies side by side. Uses $, api, money and openChart from index.html.
(() => {
  const MOST = 5, KEY = "rivals";
  const COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"];    // checked for color blindness in this order
  const section = document.createElement("section");
  section.id = "rivals";
  section.innerHTML = `
    <style>
      #rivals .dim,#rivals small{color:var(--dim)}
      #rivals p{margin:0 0 10px;max-width:90ch}
      #rivals i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
      #rivalPicked{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 0}
      #rivalPicked span{border:1px solid var(--line);border-radius:4px;padding:2px 2px 2px 10px}
      #rivalPicked button{background:none;color:var(--dim);padding:2px 8px;font-size:12px;line-height:20px}
      #rivalMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #rivalLeaders{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:12px 0 18px}
      #rivalLeaders>div{border:1px solid var(--line);padding:10px 12px}
      #rivalLeaders b{display:block;font-size:18px;font-weight:600}
      #rivalTable{table-layout:fixed}
      #rivalTable th:first-child{width:190px}
      @media (max-width:480px){#rivalTable th:first-child{width:130px}}
      #rivalTable :is(th,td){vertical-align:top}
      #rivalTable .group th{padding-top:20px;color:var(--text);font-weight:600;text-align:left}
      #rivalTable .best{background:#4cc9a01f;box-shadow:inset 0 -2px var(--up);font-weight:600}
      #rivalTable small{display:block;font-size:12px;line-height:1.35;font-weight:400}
      #rivals h3{font-size:14px;margin:22px 0 6px}
      #rivalChart{height:280px;margin:8px 0}
    </style>
    <h2>Compare companies</h2>
    <p class="dim">Put 2 to 5 companies side by side. The leader of each row and category is highlighted. Companies in the same business compare best.</p>
    <form id="rivalForm" class="row">
      <label>Company or ticker<input id="rivalSymbol" data-for="usd company" required></label>
      <button>Add company</button>
      <button type="button" class="plain" id="rivalClear">Clear</button>
    </form>
    <div id="rivalPicked"></div>
    <div id="rivalMsg" role="status"></div>
    <div id="rivalOut" hidden>
      <div id="rivalLeaders"></div>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Companies side by side"><table id="rivalTable"></table></div>
      <h3 id="rivalChartTitle"></h3>
      <div id="rivalKey" class="key"></div>
      <div id="rivalChart"></div>
      <div id="rivalDay" class="read"></div>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-labelledby="rivalChartTitle"><table id="rivalRange" data-name="What $100 in each became"></table></div>
      <p class="note dim" id="rivalNote"></p>
    </div>`;
  $("panel-research").append(section);

  // Names come from Yahoo, so they can't be trusted as HTML
  const WRITE = {
    times: n => `${n.toFixed(n < 10 ? 2 : 1)}×`,
    percent: pct,
    change
  };
  const ABOUT = {"Sales growth": "Latest quarter. ", "Profit growth": "Latest quarter. ", "Sales growth a year": "3-year average. ", "Profit growth a year": "3-year average. "};
  const big = n => n === null ? "" : `$${n.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 2})}`;
  const list = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];

  let picked = [];
  let colors = {};     // symbol -> its color, which it keeps when another company is removed
  let latest = 0;      // so an older, slower reply can't replace a newer one
  let result = null, chart, series = [];
  try {
    const saved = JSON.parse(localStorage.getItem(KEY));
    if (Array.isArray(saved)) picked = saved.filter(s => /^[A-Z0-9.-]{1,10}$/.test(s)).slice(0, MOST);
  } catch {}

  function drawPicked() {
    for (const s of Object.keys(colors)) if (!picked.includes(s)) delete colors[s];
    for (const s of picked) colors[s] ??= COLORS.find(c => !Object.values(colors).includes(c));
    $("rivalPicked").innerHTML = picked.map(s => `<span><i style="background:${colors[s]}"></i>${s}<button type="button" data-remove="${s}" aria-label="Remove ${s}">✕</button></span>`).join("");
    $("rivalClear").hidden = !picked.length;
    localStorage.setItem(KEY, JSON.stringify(picked));
  }

  async function update() {
    const id = ++latest;
    drawPicked();
    if (picked.length < 2) {
      $("rivalOut").hidden = true;
      $("rivalMsg").textContent = picked.length ? "Add at least one more company." : "";
      return;
    }
    $("rivalMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/competitors?symbols=${encodeURIComponent(picked.join(","))}`);
      if (id !== latest) return;
      draw(r);
      $("rivalMsg").textContent = "";
    } catch (e) {
      if (id !== latest) return;
      $("rivalOut").hidden = true;
      $("rivalMsg").textContent = e.message;
    }
  }

  keepFresh($("rivalOut"), 15, async () => {
    const id = latest, r = await api(`/api/competitors?symbols=${encodeURIComponent(picked.join(","))}`);
    return id === latest && (() => draw(r));
  }, $("rivalMsg"));

  function draw(r) {
    result = r;
    const {companies} = r;
    $("rivalLeaders").innerHTML = r.categories.map(c => `<div><span class="dim">${c.title}</span>
      <b>${c.leaders.length ? list(c.leaders) : "No leader"}</b>
      <small>${!c.compared ? "Not enough figures to compare" : `${c.leaders.length > 1 ? "Tied, each leads" : "Leads"} ${c.wins} of ${c.compared} measures`}</small></div>`).join("");

    const cell = (row, s) => {
      const f = row.facts[s];
      if (f.value === null) return `<td><span class="dim">Not available</span><small>${safe(f.missing)}</small></td>`;
      const best = row.leaders.includes(s);
      return `<td${best ? ' class="best"' : ""} title="${safe(f.period)}">${best ? '<span aria-label="Leads">★</span> ' : ""}${row.name === "Biggest drop" ? pct(f.value) : WRITE[f.kind](f.value)}</td>`;
    };
    $("rivalTable").style.minWidth = `${190 + companies.length * 120}px`;
    $("rivalTable").innerHTML = `<tr><th><span class="unseen">Name</span></th>${companies.map(c => `<th scope="col"><button class="link" data-open="${c.symbol}" title="Show chart">${c.symbol}</button><small>${safe(c.name)}</small></th>`).join("")}</tr>
      <tr><td>Price</td>${companies.map(c => `<td>${money(c.price)}</td>`).join("")}</tr>
      <tr><td>Market value</td>${companies.map(c => `<td>${big(c.value) || '<span class="dim">Not available</span>'}</td>`).join("")}</tr>
      <tr><td>Industry</td>${companies.map(c => `<td><small>${safe(c.industry)}</small></td>`).join("")}</tr>` +
      r.categories.map(c => `<tr class="group"><th scope="colgroup" colspan="${companies.length + 1}">${c.name}</th></tr>` +
        c.rows.map(row => `<tr><td>${row.name}<small>${ABOUT[row.name] || ""}${row.name === "Biggest drop" ? "Smallest leads" : row.better === "low" ? "Lowest leads" : "Highest leads"}</small></td>${companies.map(x => cell(row, x.symbol)).join("")}</tr>`).join("")).join("");

    const industries = new Set(companies.map(c => c.industry));
    $("rivalNote").textContent = (industries.size > 1 ? "These companies are in different industries, where normal levels of debt, margins and P/E differ, so be careful with who leads. " : "") +
      "Point at a number to see the period it covers. Companies can end their quarters on different dates. " +
      "The cheapest company isn't always the best buy, and past returns don't predict future ones. Figures come from Yahoo and can have gaps or mistakes.";
    $("rivalOut").hidden = false;    // before the chart, which needs a visible box to fit its lines to
    drawChart();
  }

  // Performance over time
  const range = timeRanges.make("rivals", $("rivalChart"), {draw: () => drawChart()});
  let lines = [];    // [symbol, points] of the range, where every company starts at $100

  function drawChart() {
    const cut = range.cuts(Object.values(result.lines));
    lines = Object.keys(result.lines).map((symbol, i) => [symbol, cut[i].map(p => ({time: p.time, value: p.value / cut[i][0].value * 100}))]);
    $("rivalRange").hidden = !lines.length;
    $("rivalChart").hidden = $("rivalKey").hidden = $("rivalDay").hidden = !lines.length;
    if (!lines.length) {
      $("rivalChartTitle").textContent = "There are no days with prices for all of these companies, so there is no chart.";
      return;
    }
    const since = day(lines[0][1][0].time, {month: "long", day: "numeric", year: "numeric"});
    $("rivalChartTitle").textContent = `What $100 in each became since ${since}, with dividends`;
    if (!chart) {
      chart = newChart($("rivalChart"), {label: "What $100 in each company became", axis: n => money(n)});
      chart.subscribeCrosshairMove(e => showDay(e.time));
    }
    series.forEach(s => chart.removeSeries(s));
    series = lines.map(([symbol, points]) => {
      const line = chart.addLineSeries({color: colors[symbol], lineWidth: 2, priceLineVisible: false, title: symbol});
      line.setData(points);
      return line;
    });
    chart.timeScale().fitContent();
    graphs.add($("rivalChart"), () => graphs.lines({title: `What $100 in each became${range.over}: ${lines.map(([s]) => s).join(", ")}`, symbols: lines.map(([s]) => s), y: "Worth, with dividends, USD", kind: "price", source: "Yahoo Finance"}, lines.map(([name, points]) => ({name, points: points.map(p => [p.time, p.value])}))));
    $("rivalKey").innerHTML = lines.map(([s]) => `<span><i style="background:${colors[s]}"></i>${s}</span>`).join("");
    table($("rivalRange"), ["Company", "$100 became", "Return", "Biggest drop"], lines.map(([s, points]) => {
      let high = 0, drop = 0;
      for (const {value} of points) { high = Math.max(high, value); drop = Math.min(drop, value / high - 1); }
      return `<tr><td>${s}</td><td>${money(points.at(-1).value)}</td><td>${change(points.at(-1).value / 100 - 1)}</td><td>${pct(drop)}</td></tr>`;
    }));
    showDay();
  }

  // Each company's value on the day under the pointer
  function showDay(time) {
    const at = time ? lines[0][1].findIndex(p => p.time === time) : -1;
    $("rivalDay").textContent = at < 0 ? "Point at the chart to see a day." : `${day(time)}: ${lines.map(([s, points]) => `${s} ${money(points[at].value)}`).join(", ")}`;
  }

  $("rivalForm").onsubmit = e => {
    e.preventDefault();
    const symbol = $("rivalSymbol").value.trim().toUpperCase();
    if (picked.includes(symbol)) $("rivalMsg").textContent = `${symbol} is already in the comparison.`;
    else if (picked.length === MOST) $("rivalMsg").textContent = `You can compare up to ${MOST} companies. Remove one first.`;
    else {
      picked.push(symbol);
      $("rivalSymbol").value = "";
      update();
    }
  };
  $("rivalClear").onclick = () => { picked = []; update(); };
  section.addEventListener("click", e => {
    const {remove, open} = e.target.dataset;
    if (remove) { picked = picked.filter(s => s !== remove); update(); }
    if (open) openChart(open);
  });
  // For other sections that put companies next to each other here
  window.compareCompanies = symbols => {
    picked = symbols.slice(0, MOST);
    goToTab("research");
    bringUp(section, {behavior: "smooth"});
    update();
  };
  drawPicked();
  update();
})();
