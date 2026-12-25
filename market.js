// Market dashboard. Uses $, api, money, tone, clock and openChart from index.html.
(() => {
  const VIX_LINE = "#3987e5";
  const panel = $("panel-market");
  panel.innerHTML = `
    <style>
      #panel-market .dim,#panel-market p{color:var(--dim)}
      #panel-market p{margin:8px 0 0;max-width:90ch}
      #panel-market h3{font-size:14px;margin:0 0 4px}
      #marketHead{justify-content:space-between}
      #marketHead h2{margin:0}
      #marketMsg{min-height:20px;margin:8px 0;color:var(--dim)}
      .marketStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px 32px}
      .marketStats div>span:first-child{color:var(--dim)}
      .marketStats b{display:block;font-size:20px;font-weight:600}
      .marketPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));gap:20px 32px;margin-top:20px}
      .marketPair>div{min-width:0}
      .marketPair table{table-layout:fixed}
      .marketPair th:first-child{width:50%}
      .marketPair td:first-child div{color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      @media (max-width:480px){.marketPair th:first-child{width:34%}.marketPair :is(th,td){padding:6px 3px}}
      #sectorTable{border-collapse:separate;border-spacing:2px;min-width:680px}
      #sectorTable td,#sectorTable th{border:0;padding:7px 8px;white-space:nowrap}
      #sectorTable .index td{padding-top:12px}
      #mapHead{justify-content:space-between}
      #mapHead h2{margin:0}
      #companyMap{position:relative;height:520px;margin-top:12px}
      #companyMap button{border-radius:0;position:absolute;padding:0;overflow:hidden;border:1px solid var(--panel);color:var(--text);line-height:1.15;font-weight:600}
      #companyMap button span{display:block;font-weight:400;font-size:.8em}
      #companyMap button:is(:hover,:focus-visible){outline:2px solid var(--act);outline-offset:-2px;z-index:1}
      #mapList{margin-top:8px}
      #mapList summary{cursor:pointer}
      #mapTable{min-width:760px}
      #breadthBar{display:flex;gap:2px;height:14px;margin:12px 0 6px}
      #breadthBar i{min-width:2px}
      #vixChart{height:200px;margin:14px 0 4px}
    </style>
    <section>
      <div id="marketHead" class="row"><h2 id="marketTitle">Market today</h2>
        <div class="row"><label for="marketSize" class="dim">Count companies worth</label>
          <select id="marketSize"><option value="0">any amount</option><option value="2" selected>$2 billion or more</option>
            <option value="10">$10 billion or more</option><option value="200">$200 billion or more</option></select>
          <button type="button" id="marketRefresh" class="plain">Refresh</button></div></div>
      <div id="marketMsg" role="status">Loading the whole market. The first time takes a few seconds…</div>
      <div id="marketStats" class="marketStats"></div>
    </section>
    <div id="marketBody" class="panel open" hidden>
      <section id="sectorBox"><h2>Sectors</h2><table id="sectorTable"></table><p id="sectorNote" class="note"></p></section>
      <section id="mapBox">
        <div id="mapHead" class="row"><h2>Companies in a sector</h2>
          <div class="row"><select id="mapSector" aria-label="Sector"></select><select id="mapPeriod" aria-label="Length of time"></select></div></div>
        <div id="companyMap" role="group" aria-label="Heatmap of the sector's companies"></div>
        <div id="mapDay" class="read">Loading…</div>
        <details id="mapList"><summary>Show as a list</summary><div class="scroll" style="margin-top:8px" tabindex="0" role="region" aria-label="Companies in the sector"><table id="mapTable"></table></div></details>
        <p id="mapNote" class="note"></p>
      </section>
      <section id="stocksBox">
        <h2>Rising and falling stocks</h2>
        <div id="breadthBar" aria-hidden="true"></div><div id="breadthKey" class="key"></div>
        <div id="breadthStats" class="marketStats"></div>
        <div class="marketPair"><div><h3>Biggest gainers</h3><table id="gainers"></table></div><div><h3>Biggest losers</h3><table id="losers"></table></div></div>
        <div class="marketPair">
          <div><h3 id="highsTitle"></h3><div class="scroll" tabindex="0" role="region" aria-labelledby="highsTitle"><table id="highs"></table></div></div>
          <div><h3 id="lowsTitle"></h3><div class="scroll" tabindex="0" role="region" aria-labelledby="lowsTitle"><table id="lows"></table></div></div>
        </div>
        <p id="stocksNote" class="note"></p>
      </section>
      <section id="vixBox"><h2>Volatility</h2><div id="vixStats" class="marketStats"></div>
        <div id="vixChart"></div><div id="vixDay" class="read"></div><p id="vixNote" class="note"></p></section>
    </div>`;
  $("marketBody").style.display = "none";    // .panel sets its own display, which beats the hidden attribute

  const percent = n => signedPct(n, 2);
  const share = part => part === null ? "n/a" : `${Math.round(part * 100)}%`;
  const stat = (name, value, detail) => `<div><span>${name}</span><b>${value}</b>${detail}</div>`;
  const escaped = text => { const el = document.createElement("i"); el.textContent = text; return el.innerHTML.replaceAll('"', "&quot;"); };
  const worth = billions => billions >= 1000 ? `$${(billions / 1000).toFixed(2)}T` : billions >= 1 ? `$${billions.toFixed(1)}B` : `$${Math.round(billions * 1000)}M`;
  const show = (id, on) => $(id).style.display = on ? "" : "none";

  // The move that gets the full color, because 2% is a lot in a day and little in a year
  const PERIODS = {day: ["1 day", 2], week: ["1 week", 4], month: ["1 month", 8], quarter: ["3 months", 12], ytd: ["This year", 25], year: ["1 year", 25]};
  function color(part, full) {
    const strength = Math.min(Math.abs(part || 0) * 100 / full, 1) * 45;    // stays dark enough to read the number on it
    return `color-mix(in srgb, var(--${part >= 0 ? "up" : "down"}) ${strength.toFixed(0)}%, var(--bg))`;
  }
  const heat = window.marketHeat = (part, full) => part === null ? "<td>n/a</td>" : `<td style="background:${color(part, full)}">${percent(part)}</td>`;

  function drawSectors(r) {
    $("sectorTable").innerHTML = `<tr><th>Sector</th>${Object.values(PERIODS).map(([name]) => `<th>${name}</th>`).join("")}<th>Stocks rising</th></tr>` +
      r.sectors.map(s => {
        const n = s.fund && r.stocks && r.stocks.sectors[s.name];
        const counted = n ? n.rising + n.falling + n.flat : 0;
        const name = s.fund ? `<button class="link" data-sector="${s.name}" title="Show its companies">${s.name}</button>` : s.name;
        return `<tr${s.fund ? "" : ' class="index"'}><td>${name}</td>${Object.entries(PERIODS).map(([key, [, full]]) => heat(s[key], full)).join("")}
          <td>${counted ? `${n.rising} of ${counted}` : ""}</td></tr>`;
      }).join("");
    const names = Object.values(PERIODS).map(([name]) => name);
    graphs.add($("sectorTable").closest(".scroll,.wide") || $("sectorTable"), () => !r.sectors.length ? null : {title: "How each sector of the S&P 500 moved", y: "Sector", x: "Change in price, %", about: [["Prices of", day(r.sectors[0].date || r.stocks?.day || r.volatility?.date)], ["Measured by", "The SPDR fund of each sector, without dividends"]], chart: "bar", plot: [1], source: "Yahoo Finance",
      columns: [["Sector", "text"], ...names.map(name => [name, "yield"]), ["Stocks rising", "number"], ["Stocks counted", "number"]], rows: () => r.sectors.map(s => {
        const n = s.fund && r.stocks?.sectors[s.name];
        return [s.name, ...Object.keys(PERIODS).map(key => s[key]), n ? n.rising : null, n ? n.rising + n.falling + n.flat : null];
      })});
    const missing = r.failed.prices.length;
    $("sectorNote").textContent = (r.sectors.length ? "Each sector is measured by its SPDR fund, which holds the sector's companies in the S&P 500. Price only, without dividends. A stronger color is a bigger move for that length of time. Click a sector to see its companies." : "Sector prices are unavailable right now.") +
      (missing ? ` Yahoo didn't give prices for ${r.failed.prices.join(", ")}.` : "");
  }

  // The heatmap of one sector's companies
  const SECTORS = ["Technology", "Communication Services", "Consumer Cyclical", "Consumer Defensive", "Energy", "Financial Services", "Healthcare", "Industrials", "Basic Materials", "Real Estate", "Utilities"];
  const COMPANY_FULL = 2;     // single companies move about twice as much as a whole sector
  const SMALL_SCREEN = 30;    // companies shown on a phone, where more would be too small to tap
  $("mapSector").replaceChildren(...SECTORS.map(s => new Option(s, s)));
  $("mapPeriod").replaceChildren(...Object.entries(PERIODS).map(([key, [name]]) => new Option(name, key)));
  let map = null, mapRequest = 0;

  // Splits a box into tiles whose areas match the values, as close to squares as it can (a squarified treemap). values: largest first
  function tiles(values, width, height) {
    const scale = width * height / values.reduce((sum, v) => sum + v, 0);
    const areas = values.map(v => v * scale), found = [];
    let x = 0, y = 0, w = width, h = height;
    for (let i = 0; i < areas.length;) {
      const side = Math.min(w, h);
      const worst = (row, sum) => Math.max(side * side * row[0] / (sum * sum), sum * sum / (side * side * row.at(-1)));
      let row = [areas[i]], sum = areas[i];
      while (i + row.length < areas.length) {
        const next = areas[i + row.length];
        if (worst([...row, next], sum + next) > worst(row, sum)) break;
        row.push(next);
        sum += next;
      }
      const thick = sum / side;
      let along = 0;
      for (const area of row) {
        const long = area / thick;
        found.push(w >= h ? {x, y: y + along, w: thick, h: long} : {x: x + along, y, w: long, h: thick});
        along += long;
      }
      if (w >= h) { x += thick; w -= thick; } else { y += thick; h -= thick; }
      i += row.length;
    }
    return found;
  }

  const mapHint = () => $("mapDay").textContent = "Point at a company to see its name and value. Click it to open its chart.";
  function drawMap() {
    const box = $("companyMap"), width = box.clientWidth, height = box.clientHeight;
    if (!map || !width) return;
    const period = $("mapPeriod").value, full = PERIODS[period][1] * COMPANY_FULL;
    const shown = map.companies.slice(0, width < 480 ? SMALL_SCREEN : map.companies.length);
    box.replaceChildren(...tiles(shown.map(c => c.cap), width, height).map((t, i) => {
      const c = shown[i], b = document.createElement("button");
      b.type = "button";
      b.dataset.show = c.symbol;
      b.company = c;
      b.style.cssText = `left:${t.x}px;top:${t.y}px;width:${t.w}px;height:${t.h}px;background:${color(c[period], full)};font-size:${Math.max(10, Math.min(26, t.w / 5, t.h / 3))}px`;
      b.setAttribute("aria-label", `${c.symbol}, ${percent(c[period])}, ${c.name}`);
      if (t.w >= c.symbol.length * 7 + 4 && t.h >= 15) {
        b.textContent = c.symbol;
        if (t.w >= 46 && t.h >= 30) b.append(Object.assign(document.createElement("span"), {textContent: percent(c[period])}));
      }
      return b;
    }));
    mapHint();
    const sector = map.sector, companies = map.companies;
    graphs.add(box, () => ({title: `${sector} companies by size and ${PERIODS[period][0].toLowerCase()} move`, about: [["Sector", sector], ["In the graph", `The ${shown.length} largest. A box is as large as the company is worth, and colored by its move`]], y: "Company", x: "Worth, billion USD", chart: "bar", plot: [2], source: "Yahoo Finance",
      columns: [["Ticker", "text"], ["Company", "text"], ["Worth, billion USD", "number"], ["Price", "price"], ...Object.values(PERIODS).map(([name]) => [name, "yield"])], rows: () => companies.map(c => [c.symbol, c.name, c.cap, c.price, ...Object.keys(PERIODS).map(key => c[key])])}));
    $("mapTable").innerHTML = `<tr><th>Company</th><th>Worth</th>${Object.values(PERIODS).map(([name]) => `<th>${name}</th>`).join("")}</tr>` +
      map.companies.map(c => `<tr><td><button class="link" data-show="${escaped(c.symbol)}" title="Show chart">${escaped(c.symbol)}</button> <span class="dim">${escaped(c.name)}</span></td><td>${worth(c.cap)}</td>
        ${Object.keys(PERIODS).map(key => `<td class="${c[key] === null ? "" : tone(c[key])}">${percent(c[key])}</td>`).join("")}</tr>`).join("");
    const blank = shown.filter(c => c[period] === null).length;
    $("mapNote").innerHTML = `Shows the ${shown.length} largest of ${map.count.toLocaleString()} ${escaped(map.sector)} companies in Yahoo's list, including foreign ones that trade in the US. A bigger box is a company worth more, and a stronger color is a bigger move. Price only, without dividends.` +
      (map.failed ? " Yahoo didn't give all the past prices. Try again in a few minutes." : blank ? ` ${blank} ${blank === 1 ? "has" : "have"} no price from that long ago, such as newly listed companies, and ${blank === 1 ? "stays" : "stay"} dark.` : "") +
      ` <button class="link" data-show="${map.fund}">Show the chart of the sector's fund, ${map.fund}</button>`;
  }

  async function loadMap() {
    const id = ++mapRequest, sector = $("mapSector").value;
    if (map?.sector !== sector) {
      map = null;
      for (const part of ["companyMap", "mapTable", "mapNote"]) $(part).replaceChildren();
      $("mapDay").textContent = `Loading ${sector} companies…`;
    }
    try {
      const r = await api(`/api/market/companies?sector=${encodeURIComponent(sector)}`);
      if (id !== mapRequest || JSON.stringify(r) === JSON.stringify(map)) return;    // redrawing would lose the focused box
      map = r;
      drawMap();
    } catch (e) {
      if (id === mapRequest) $("mapDay").textContent = `Couldn't update the companies at ${clock()}: ${e.message}`;
    }
  }
  const describe = c => `${escaped(`${c.name} (${c.symbol})`)}: worth ${worth(c.cap)}, price ${money(c.price)}. ` + Object.entries(PERIODS).map(([key, [name]]) => `${name} ${change(c[key], 2)}`).join(", ");
  for (const type of ["pointerover", "focusin"]) $("companyMap").addEventListener(type, e => {
    const tile = e.target.closest("button");
    if (tile) $("mapDay").innerHTML = describe(tile.company);
  });
  $("companyMap").onpointerleave = () => { if (map) mapHint(); };
  setup.boxes("marketSize", "mapSector", "mapPeriod");
  $("mapSector").onchange = loadMap;
  $("mapPeriod").onchange = drawMap;
  let mapWidth = 0;
  new ResizeObserver(([box]) => {
    if (Math.abs(box.contentRect.width - mapWidth) < 1) return;
    mapWidth = box.contentRect.width;
    drawMap();
  }).observe($("companyMap"));

  const stockRows = rows => rows.map(s => `<tr><td><button class="link" data-show="${escaped(s.symbol)}" title="Show chart">${escaped(s.symbol)}</button><div title="${escaped(s.name)}">${escaped(s.name)}</div></td>
    <td>${worth(s.cap)}</td><td>${money(s.price)}</td><td class="${tone(s.change)}">${percent(s.change / 100)}</td></tr>`);

  function drawStocks(r) {
    const s = r.stocks;
    show("stocksBox", s);
    if (!s) return;
    const parts = [["rising", "Rising", "var(--up)"], ["flat", "Unchanged", "var(--dim)"], ["falling", "Falling", "var(--down)"]];
    $("breadthBar").innerHTML = parts.map(([key, , color]) => s[key] ? `<i style="flex:${s[key]};background:${color}"></i>` : "").join("");
    $("breadthKey").innerHTML = parts.map(([key, name, color]) => `<span><i class="block" style="background:${color}"></i>${name} ${s[key].toLocaleString()} (${share(s.count ? s[key] / s.count : null)})</span>`).join("");
    graphs.add($("breadthBar"), () => ({title: `Stocks rising and falling on ${day(s.day)}`, y: "Stocks", chart: "column", plot: [1], source: "Yahoo Finance", columns: [["Direction", "text"], ["Stocks", "number"], ["Part", "yield"]], rows: () => parts.map(([key, name]) => [name, s[key], s.count ? s[key] / s.count : null])}));
    $("breadthStats").innerHTML =
      stat("Above their 50-day average", share(s.over_50), "The trend of the past 2 to 3 months") +
      stat("Above their 200-day average", share(s.over_200), "The trend of most of a year") +
      stat("New 1-year highs and lows", `${s.highs_count} and ${s.lows_count}`, s.highs_count === s.lows_count ? "Equally many" : s.highs_count > s.lows_count ? "More highs than lows" : "More lows than highs");
    const head = ["Stock", "Worth", "Price", "Change"];
    table($("gainers"), head, stockRows(s.gainers), "No stock rose.");
    table($("losers"), head, stockRows(s.losers), "No stock fell.");
    for (const [key, name] of [["highs", "highs"], ["lows", "lows"]]) {
      const count = s[`${key}_count`];
      $(`${key}Title`).textContent = `New 1-year ${name}: ${count}` + (count > s[key].length ? `, largest ${s[key].length} shown` : "");
      table($(key), head, stockRows(s[key]), `No stock reached a new 1-year ${key === "highs" ? "high" : "low"}.`);
    }
    $("stocksNote").textContent = `Counts ${s.count.toLocaleString()} companies that traded on ${day(s.day)}, from Yahoo's lists of stocks above $5 on the New York Stock Exchange and Nasdaq. A new high or low means the price touched it at some point that day.` +
      (r.failed.stocks.length ? ` Yahoo's lists for ${r.failed.stocks.join(", ")} couldn't be read, so those stocks are missing.` : "");
  }

  let chart, line, vix = [], volatility = null;
  const range = timeRanges.make("vix", $("vixChart"), {all: "10 years", usual: "1y", draw: () => drawVolatility(volatility)});
  function drawVolatility(v) {
    show("vixBox", v);
    volatility = v;
    if (!v) return;
    vix = range.cut(v.history);
    // For the picked range, as the server does it for the past year: on how many of the days before it was lower
    const before = vix.slice(0, -1), rank = before.length < 2 ? null : before.reduce((sum, p) => sum + (p.value < v.vix ? 1 : p.value === v.vix ? 0.5 : 0), 0) / before.length;
    const over = range.past || "the past 10 years", values = vix.map(p => p.value);
    const calm = v.vix_3m === null ? "" : v.vix < v.vix_3m ? "Below that of the next 3 months, which is usual" : "Above that of the next 3 months, a sign of stress";
    $("vixStats").innerHTML =
      stat("VIX, expected over the next month", v.vix.toFixed(1), v.change === null ? "" : `${v.change > 0 ? "+" : ""}${fixed(v.change, 1)} since the day before`) +
      stat(`Compared with ${over}`, rank === null ? "n/a" : `Higher than ${share(rank)}`, "of the days") +
      stat(`Lowest and highest, ${over}`, `${Math.min(...values).toFixed(1)} to ${Math.max(...values).toFixed(1)}`, "At the close") +
      (v.vix_3m === null ? "" : stat("Expected over the next 3 months", v.vix_3m.toFixed(1), calm)) +
      (v.actual === null ? "" : stat("S&P 500, past 20 trading days", v.actual.toFixed(1), "How much it really moved")) +
      (v.nasdaq === null ? "" : stat("VXN, the same for the Nasdaq 100", v.nasdaq.toFixed(1), "Expected over the next month"));
    if (!chart) {
      chart = newChart($("vixChart"), {label: "The VIX"});
      line = chart.addLineSeries({color: VIX_LINE, lineWidth: 2, priceLineVisible: false});
      chart.subscribeCrosshairMove(e => showDay(vix.find(p => p.time === e.time)));
    }
    line.setData(vix);
    chart.timeScale().fitContent();
    graphs.add($("vixChart"), () => graphs.lines({title: `VIX, the expected volatility of the S&P 500, ${over}`, y: "Volatility, % a year", source: "Cboe, from Yahoo Finance"}, [{name: "VIX", points: vix.map(p => [p.time, p.value])}]));
    showDay();
    $("vixNote").textContent = `The VIX comes from the prices of S&P 500 options. All of these are yearly rates in percent. A VIX of ${v.vix.toFixed(1)} means traders expect a typical day to move the S&P 500 by about ${v.daily.toFixed(1)}% up or down.`;
  }
  const showDay = p => $("vixDay").textContent = p ? `${day(p.time)}: VIX ${p.value.toFixed(2)}` : "Point at the chart to see a day's value.";

  function draw(r) {
    const s = r.stocks, v = r.volatility, index = r.sectors.find(x => !x.fund);
    const date = s?.day || index?.date || v?.date;
    $("marketTitle").textContent = `Market on ${day(date, {weekday: "long", month: "long", day: "numeric"})}`;
    $("marketMsg").textContent = `Updated at ${new Date(r.at * 1000).toLocaleTimeString()}. ` + (r.open ? "Updates every 10 minutes or so while this tab is open." : "The market is closed, so these are the latest prices.");
    $("marketStats").innerHTML =
      (index ? stat("S&P 500", change(index.day, 2), `${change(index.ytd, 2)} this year`) : "") +
      (s ? stat("Stocks rising", share(s.count ? s.rising / s.count : null), `${s.rising.toLocaleString()} of ${s.count.toLocaleString()}`) : "") +
      (v ? stat("VIX", v.vix.toFixed(1), `About ${v.daily.toFixed(1)}% a day expected`) : "");
    $("marketBody").hidden = false;
    $("marketBody").style.display = "";
    drawSectors(r);
    document.dispatchEvent(new CustomEvent("marketdata", {detail: r}));    // rotation.js listens for this
    drawStocks(r);
    drawVolatility(v);
  }

  let latest = 0, loaded = false;    // latest: so an older, slower reply can't replace a newer one
  async function update() {
    const id = ++latest;
    $("marketRefresh").disabled = true;
    try {
      const r = await api(`/api/market?size=${$("marketSize").value}`);
      if (id !== latest) return;
      loaded = true;
      draw(r);
      loadMap();
    } catch (e) {
      if (id === latest) $("marketMsg").textContent = `Couldn't update this at ${clock()}: ${e.message}`;
    } finally {
      if (id === latest) $("marketRefresh").disabled = false;
    }
  }

  // Reads nothing until the tab is opened, because it takes about 40 requests to Yahoo. The app keeps the answer for 10 minutes.
  const isOpen = () => panel.classList.contains("open");
  const onOpen = () => { if (isOpen() && !loaded) update(); };
  addEventListener("hashchange", onOpen);
  document.addEventListener("autorefresh", () => { if (isOpen()) update(); });
  $("marketSize").onchange = $("marketRefresh").onclick = update;
  panel.onclick = e => {
    const {show, sector} = e.target.closest("button")?.dataset || {};
    if (show) openChart(show);
    if (sector) {
      $("mapSector").value = sector;
      bringUp($("mapBox"), {behavior: "smooth"});
      loadMap();
    }
  };
  onOpen();
})();
