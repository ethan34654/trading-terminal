// Economy dashboard: the US and Canada side by side, and other countries that you add. An overview: what goes deeper is in the Bonds,
// Currencies and Commodities tabs, and this links to them. Uses $, api, tone, clock, table and goToTab from index.html.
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
      #economyFigures{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:10px}
      @media (min-width:1240px){#economyFigures{grid-template-columns:repeat(4,minmax(0,1fr))}}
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
      .priceTable{min-width:780px}.priceTable td:first-child div{color:var(--dim);font-size:12px}
      .priceTable :is(th,td):last-child{width:116px;padding-left:20px}.priceTable svg{display:block;width:96px;height:28px;margin-left:auto}
      .economyHead .link{color:var(--dim)}
      :is(#economyEvents,#economyResults) :is(td,th):nth-child(-n+3){text-align:left}
      #economyEvents{min-width:640px}#economyEvents td:first-child{white-space:nowrap}:is(#economyEvents,#economyResults) .day td{color:var(--dim);padding-top:14px}
    </style>
    <section>
      <div class="row economyHead"><h2>The economy now</h2><div class="row"><select id="economyAdd" aria-label="Add an economy"></select><label for="economyYears" class="dim">All charts show</label>
        <select id="economyYears"></select>
        <button type="button" id="economyRefresh" class="plain">Refresh</button></div></div>
      <div id="economyMsg" role="status">Loading. The first time takes a few seconds…</div>
      <table id="economyGlance"></table>
    </section>
    <div id="economyBody" class="panel open" hidden></div>
    <section><div class="row economyHead"><h2>Currencies</h2><button type="button" class="link" data-tab="currencies">More in the Currencies tab</button></div><div class="economyMoney" data-group="currencies"></div></section>
    <section><div class="row economyHead"><h2>Commodities</h2><button type="button" class="link" data-tab="commodities">More in the Commodities tab</button></div><div class="economyMoney" data-group="commodities"></div></section>
    <section><div class="row economyHead"><h2>Coming announcements</h2><button type="button" class="link" data-tab="news" data-section="calBox">All of them in the Financial calendar</button></div><div id="calendarMsg" class="dim" role="status">Loading…</div>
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
  const escaped = text => { const el = document.createElement("i"); el.textContent = text; return el.innerHTML; };

  // ---- line charts. Each has its own range, and the list at the top sets them all. id: its name in the range's key
  const WHOLE = "All years there are";
  function timeChart(id, box, colors, label, draw) {
    const chart = newChart(box, {label});
    const lines = colors.map(color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false}));
    const range = timeRanges.make(`economy-${id}`, box, {all: WHOLE, draw});
    const made = {chart, lines, range, sets: [], hover: () => {}, draw() {
      this.sets.forEach((rows, i) => lines[i].setData(rows.map(([time, value]) => ({time, value}))));
      chart.timeScale().fitContent();
    }};
    chart.subscribeCrosshairMove(e => made.hover(typeof e.time === "string" ? e.time : e.time ? `${e.time.year}-${String(e.time.month).padStart(2, "0")}-${String(e.time.day).padStart(2, "0")}` : null));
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
    const maps = list.map(c => new Map(c.points.map(([d, v]) => [start(d), v])));
    const days = [...new Set(maps.flatMap(m => [...m.keys()]))].sort().reverse();
    return days.map(d => `<tr><td>${SPAN[longest](d)}</td>${maps.map((m, i) => `<td>${m.has(d) ? form(m.get(d)) + (list[i].found.every === "year" ? ` in all of ${d.slice(0, 4)}` : "") : ""}</td>`).join("")}</tr>`);
  }

  function buildSection({id, title, every, show, choices}) {
    const section = document.createElement("section");
    section.innerHTML = `<div class="row economyHead"><h2>${title}</h2><select id="${id}Choice" aria-label="Figure for ${title.toLowerCase()}">${choices.map(([key, name]) => `<option value="${key}">${name}</option>`).join("")}</select></div>
      <div class="key"></div>
      <div class="economyChart"></div><div class="read"></div><p class="note"></p>
      <details><summary>Show the numbers</summary><div class="scroll" tabindex="0" role="region" aria-label="Numbers for ${title.toLowerCase()}"><table></table></div></details>`;
    const chart = timeChart(id, section.querySelector(".economyChart"), COLORS, "The chosen figure in each country over time", () => draw());
    const numbers = section.querySelector("details");    // filled when it is opened, because ten years of days are long
    let fillNumbers = () => {};
    numbers.ontoggle = () => { if (numbers.open) fillNumbers(); };
    const draw = () => {
      const [key, name, about, own] = choices.find(c => c[0] === $(`${id}Choice`).value);
      const form = own || show;
      const list = shown().map(c => ({...c, found: figure(c.code, key)}));
      chart.range.cuts(list.map(c => c.found?.points || []), {inside: true}).forEach((points, i) => list[i].points = points);    // what the chart shows
      const {past} = chart.range;
      section.querySelector(".key").innerHTML = keyOf(list);
      chart.sets = COLORS.map((_, place) => list.find(c => c.place === place)?.points || []);
      for (const line of chart.lines) line.applyOptions({priceFormat: {type: "custom", minMove: 0.01, formatter: form}});
      const line = section.querySelector(".read");
      chart.hover = time => line.textContent = (time ? "" : "Latest: ") + list.map(({code, name, found}) => {
        const row = found && (time ? found.points.findLast(([d]) => d <= time) : found.points.at(-1));
        return row ? `${name} ${form(row[1])} (${SPAN[found.every || every](row[0])}${found.area ? `, ${found.area}` : ""})` : `${name}: ${found ? "no figure" : absent(code, key)}`;
      }).join(", ");
      chart.hover(null);
      chart.draw();
      // New jobs are a count of people, and all others percentages
      graphs.add(section.querySelector(".economyChart"), () => graphs.lines({title: `${name}: ${list.map(c => c.name).join(", ")}${past && `, ${past}`}`, y: own ? "People" : "%", kind: own ? "number" : "yield", per: own ? 1 : 100, about: [["What it is", about]], source: [...new Set(list.map(c => c.found?.source).filter(Boolean))].join(" and ")},
        list.filter(c => c.found).map(c => ({name: c.name + (c.found.area ? ` (${c.found.area})` : ""), points: c.points}))));
      const sources = [...new Set(list.map(c => c.found?.source).filter(Boolean))];
      section.querySelector("p.note").textContent = `${about} ${sources.length ? `Source: ${sources.join(" and ")}.` : ""}`;
      fillNumbers = () => table(numbers.querySelector("table"), [name, ...list.map(c => escaped(c.name) + (c.found?.area ? ` (${c.found.area})` : ""))], numberRows(list, every, form), "No figures in this time.");
      if (numbers.open) fillNumbers();
    };
    section.querySelector("select").onchange = draw;
    return {section, draw};
  }

  // ---- the bond market in short
  const SPREADS = [["us_slope", "US, 10-year minus 2-year"], ["ca_slope", "Canada, 10-year minus 2-year"],
    ["us_company", "US company bonds (Baa) minus 10-year government bond"], ["us_risky", "US high-risk company bonds minus government bonds"]];

  function buildBonds() {
    const section = document.createElement("section");
    section.innerHTML = `<div class="row economyHead"><h2>Bond market</h2><button type="button" class="link" data-tab="bonds">More in the Bonds tab</button></div><p class="dim" id="bondOnly" style="margin-bottom:12px" hidden>Only for the US and Canada, because no free source has all the yields of the other countries.</p><div class="economyPair" style="margin-top:12px">
      <div><h3>10-year minus 2-year yield</h3><div class="key">${keyOf(COUNTRIES.map(([, name, color]) => ({name, color})))}</div>
        <div class="economyChart"></div><div class="read"></div></div>
      <div><h3>Now and earlier</h3><table id="spreadTable"></table></div></div>
      <p class="note">10-year bonds usually pay more than 2-year ones. When they pay less, so below zero in the chart, investors expect rates to fall, and recessions have often followed, though not every time and with long delays.</p>
      <p class="note">Company bonds pay more than government bonds because companies can fail. That extra widens when investors get worried.</p><p class="note" id="bondSource"></p>`;
    const slope = timeChart("slope", section.querySelector(".economyChart"), [US, CA], "10-year minus 2-year yield over time", () => draw());
    for (const line of slope.lines) line.applyOptions({priceFormat: {type: "custom", minMove: 0.01, formatter: v => minus(v.toFixed(2))}});
    slope.lines[0].createPriceLine({price: 0, color: ink("#8ea3b5"), lineWidth: 1, lineStyle: 0, axisLabelVisible: false});
    const draw = () => {
      $("bondOnly").hidden = !places.some(code => others.names[code]);
      const whole = COUNTRIES.map(([code]) => latest.series[`${code}_slope`]?.points || []);
      slope.sets = slope.range.cuts(whole, {inside: true});
      slope.hover = time => section.querySelector(".economyChart+.read").textContent = `${time ? "" : "Latest: "}${readout(whole, day, points, time)}`;
      slope.hover(null);
      slope.draw();
      graphs.add(section.querySelector(".economyChart"), () => graphs.lines({title: `10-year minus 2-year government bond yield${slope.range.past && `, ${slope.range.past}`}`, y: "Percentage points", source: [...new Set(COUNTRIES.map(([code]) => latest.series[`${code}_slope`]?.source).filter(Boolean))].join(" and ")},
        COUNTRIES.map(([, name], i) => ({name, points: slope.sets[i]}))));
      const back = (rows, days) => { const limit = new Date(rows.at(-1)[0] + "T00:00Z"); limit.setUTCDate(limit.getUTCDate() - days); return rows.findLast(([d]) => d <= limit.toISOString().slice(0, 10)); };
      table($("spreadTable"), ["In percentage points", "Now", "A month earlier", "A year earlier"], SPREADS.filter(([key]) => latest.series[key]).map(([key, name]) => {
        const rows = latest.series[key].points, cell = row => `<td>${row ? minus(row[1].toFixed(2)) : "n/a"}</td>`;
        return `<tr><td>${name}</td>${cell(rows.at(-1))}${cell(back(rows, 30))}${cell(back(rows, 365))}</tr>`;
      }), "No figures.");
      const sources = [...new Set(["us_slope", "ca_slope", "us_company", "us_risky"].map(k => latest.series[k]?.source).filter(Boolean))];
      $("bondSource").textContent = `Source: ${sources.join(", ")}.`;
    };
    return {section, draw};
  }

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
      setup.boxes(...SECTIONS.map(s => `${s.id}Choice`));
    }
    parts.forEach(p => p.draw());
  }

  // ---- currencies and commodities
  const PERIODS = [["day", "1 day"], ["week", "1 week"], ["month", "1 month"], ["ytd", "This year"], ["year", "1 year"]];
  const price = v => v.toLocaleString("en-US", v < 10 ? {minimumFractionDigits: 4, maximumFractionDigits: 4} : {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const move = v => v === null ? "<td>n/a</td>" : `<td class="${tone(v)}">${v > 0 ? "+" : ""}${pct(v * 100, 2)}</td>`;
  // The past year as a small line without numbers, because those are next to it
  function trend(points) {
    const values = points.map(p => p[1]), low = Math.min(...values), span = Math.max(...values) - low || 1;
    return values.length < 2 ? "" : `<svg viewBox="0 0 96 28" aria-hidden="true"><path d="M${values.map((v, i) => `${(1 + i / (values.length - 1) * 94).toFixed(1)} ${(26 - (v - low) / span * 24).toFixed(1)}`).join("L")}" fill="none" stroke="${US}" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
  }
  const priceLists = [...panel.querySelectorAll(".economyMoney")].map(box => {
    const {group} = box.dataset;
    box.innerHTML = `<div class="dim" role="status">Loading…</div><div style="overflow-x:auto"><table class="priceTable"></table></div><p class="note"></p>`;
    return {group, status: box.firstElementChild, draw(rows) {
      if (!rows.length) return;
      // What the other tab calls it: USD/CAD, or CL for CL=F. The dollar index isn't a pair, so the Currencies tab has no chart of it
      const target = r => group === "commodities" ? r.symbol.replace("=F", "") : r.name.includes("/") ? r.name : "";
      const name = r => target(r) ? `<button type="button" class="link" data-tab="${group}" data-show="${target(r)}" title="See it up close in the ${group === "currencies" ? "Currencies" : "Commodities"} tab">${escaped(r.name)}</button>` : escaped(r.name);
      table(box.querySelector("table"), ["", "Price", ...PERIODS.map(p => p[1]), "Past year"], rows.map(r => `<tr><td>${name(r)}<div>${escaped(r.about)}${r.monthly ? `. Average of ${month(r.date)}, as there is no free daily price` : ""}</div></td><td>${price(r.price)}</td>${PERIODS.map(([key]) => move(r[key])).join("")}<td>${trend(r.points)}</td></tr>`));
      box.querySelector("p.note").textContent = `Click a name to see it up close. Prices from Yahoo, latest ${day(rows.map(r => r.date).sort().at(-1))}. They can be 10 to 15 minutes late.` + (group === "commodities" ? " These are futures, contracts for delivery in the coming months. A jump can come from the switch to the next contract. Coal is different: it is the International Monetary Fund's average price of each month, through FRED, and comes out a few weeks after the month ends." : " A higher USD/CAD means a weaker Canadian dollar.");
    }};
  });
  // Links to the tabs that go deeper. currency_market.js and commodities.js listen for these events
  panel.addEventListener("click", e => {
    const {tab, show, section} = e.target.dataset;
    if (!tab) return;
    goToTab(tab);
    if (section) bringUp($(section));
    if (show) document.dispatchEvent(new CustomEvent(tab === "currencies" ? "showpair" : "showcommodity", {detail: show}));
  });

  async function loadPrices() {
    try {
      const r = await api("/api/economy/prices");
      for (const {group, status, draw} of priceLists) {
        const rows = r[group], late = r.failed.filter(name => rows.some(row => row.name === name));
        status.textContent = rows.length ? late.length ? `There is no new price for ${late.join(", ")}, so the last known ones are shown.` : "" : "Yahoo didn't send these prices. Try again in 15 minutes.";
        draw(rows);
      }
    } catch (e) {
      for (const {status} of priceLists) status.textContent = `Couldn't update these at ${clock()}: ${e.message}`;
    }
  }

  const COMING = 6;    // announcements. financial_calendar.js has them all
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
      show($("economyEvents"), coming.slice(0, COMING), "No announcements listed.");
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
  // Rates come out daily and most other figures monthly
  keepFresh(panel, 60, async () => {
    if (!latest) return;
    const id = request, [r] = await Promise.all([api("/api/economy"), loadOthers()]);
    return id === request && (() => draw(r));
  });
  $("economyRefresh").onclick = update;
  timeRanges.together($("economyYears"), [...SECTIONS.map(s => s.id), "slope"].map(id => `economy-${id}`), {all: WHOLE, usual: `${setup.read("economyYears", "5")}y`});    // economyYears: what was remembered while all charts had one range

  // Reads nothing until the tab is opened. The app keeps each download for some hours, so opening it again is quick.
  const isOpen = () => panel.classList.contains("open");
  const onOpen = () => { if (isOpen() && !started) update(); };
  addEventListener("hashchange", onOpen);
  document.addEventListener("autorefresh", () => { if (isOpen()) { loadPrices(); loadCalendar(); } });
  onOpen();
})();
