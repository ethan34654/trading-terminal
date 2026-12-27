// Figures of the stocks you hold and watch, in space that is otherwise empty: next to the search box of a section before you
// open a stock there, next to the news, and in the forecasting lab. Uses $, api, table, stockCell, monthLine, openChart and
// lastly the forms of the sections themselves, which is why it runs after them.
(() => {
  const AGE_MS = 15 * 60 * 1000, ROWS = 5, NEWS_ROWS = 11, REACH_ROWS = 8, TRADING_DAYS = 252;
  const style = document.createElement("style");
  style.textContent = `
    .glance{display:none}
    @media (min-width:900px){
      /* The last row takes up the rest, so a taller table doesn't pull the form apart */
      section.glancing{display:grid;grid-template-columns:minmax(0,1fr) 400px;grid-template-rows:repeat(8,auto) 1fr;column-gap:28px}
      .glancing>*{grid-column:1}
      .glancing>.glance{display:block;grid-column:2;grid-row:1/span 9;padding-left:20px;border-left:1px solid var(--line)}
      .folded>.glance{height:0;overflow:hidden}
    }
    .glance :is(th,td){padding:2px 0 2px 12px;font-size:13px;white-space:nowrap}
    .glance :is(th,td):first-child{padding-left:0}
    .glance tr:last-child td{border-bottom:0}
    #newsStocks table{font-size:13px}
    #newsStocks .monthLine{width:64px}
    #fcReach h3{margin-bottom:0}
    #fcReach .reach{display:grid;grid-template-columns:64px minmax(60px,1fr) 170px 60px;gap:0 14px;align-items:center;padding:7px 0;border-bottom:1px solid var(--line);text-align:right}
    #fcReach .reach:last-child{border:0}
    #fcReach .link{justify-self:start}
    #fcReach .bar{position:relative;height:12px}#fcReach .barLines{inset-block:-13px}#fcReach .barAxis{padding:2px 0}
    #fcReach .bar i{position:absolute;top:0;height:100%;border-radius:4px;background:#338ced;opacity:.75}
    #fcReach .bar b{position:absolute;left:50%;top:-4px;width:2px;height:20px;margin-left:-1px;background:var(--text)}
    @media (max-width:640px){#fcReach .reach{grid-template-columns:50px minmax(40px,1fr) 128px 50px;gap:0 8px;font-size:13px}}`;
  document.head.append(style);

  // ---------------------------------------------------------------- the figures
  const ratio = n => n == null ? "–" : `${n.toFixed(n < 10 ? 2 : 1)}×`, part = (n, digits = 1) => n == null ? "–" : pct(n, digits);
  const big = (n, currency) => n == null ? "–" : currencySign(currency) + n.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 1});
  const moved = n => n == null ? "–" : change(n);
  const reportDay = r => r.report ? day(r.report.from, {month: "short", day: "numeric"}) + (r.report.confirmed ? "" : ` <span class="quiet">est.</span>`) : "–";
  const MONTH = Math.sqrt(21 / TRADING_DAYS);

  // By the title of the section. The first column decides which stocks show and in what order. low: the smallest first.
  // result: what shows once a stock is open. Without a box to fill in, a click opens the stock's chart
  const SPOTS = {
    "Company research": {by: r => r.growth, cells: [["Sales growth", r => moved(r.growth)], ["Profit margin", r => part(r.margin)], ["Debt to equity", r => ratio(r.debt)]]},
    "Compare companies": {by: r => r.value, cells: [["Market value", r => big(r.value, r.currency)], ["Past year", r => moved(r.year)]]},
    "Chart company numbers": {by: r => r.margin, cells: [["Profit margin", r => part(r.margin)], ["Gross margin", r => part(r.gross)]]},
    "ETFs and funds": {by: r => r.fund ? r.year : null, cells: [["Yearly fee", r => part(r.fee, 2)], ["Yield", r => part(r.income)], ["Past year", r => moved(r.year)]]},
    "Valuation calculators": {by: r => r.pe, low: true, cells: [["P/E", r => ratio(r.pe)], ["Forward P/E", r => ratio(r.forward_pe)], ["Price to book", r => ratio(r.book)]]},
    "Valuation football field and short interest": {by: r => r.short, cells: [["Sold short", r => part(r.short)], ["Days to buy back", r => r.short_days == null ? "–" : r.short_days.toFixed(1)]]},
    "Earnings analysis": {by: r => r.report && Date.parse(r.report.from), low: true, cells: [["Next report", reportDay], ["Expected profit per share", r => r.report.eps == null ? "–" : money(r.report.eps, r.currency)]]},
    "Earnings reactions": {by: r => r.report && r.swings, cells: [["Usual move in a day", r => `±${part(r.swings / Math.sqrt(TRADING_DAYS))}`], ["Next report", reportDay]]},
    "Dividend center": {by: r => r.yield, cells: [["Dividend yield", r => part(r.yield)], ["Part of profit paid out", r => part(r.payout, 0)]]},
    "Option chain": {by: r => r.currency === "USD" ? r.swings : null, cells: [["Price", r => money(r.price, r.currency)], ["Usual move in a month", r => `±${part(r.swings * MONTH)}`]]},
    "Volatility surface explorer": {by: r => r.currency === "USD" ? r.month_swings : null, cells: [["Volatility, past month", r => part(r.month_swings)], ["Past year", r => part(r.swings)]]},
    "Suggested mix": {by: r => r.swings, low: true, only: "chart", cells: [["Volatility, past year", r => part(r.swings)], ["Past year", r => moved(r.year)]]}
  };
  const places = [];
  for (const [title, spot] of Object.entries(SPOTS)) {
    const section = [...document.querySelectorAll("#panels section")].find(s => s.querySelector("h2")?.textContent.trim() === title);
    if (!section) continue;
    const box = Object.assign(document.createElement("div"), {className: "glance"}), form = section.querySelector("form");
    const result = section.querySelector(":scope>[id$=Out]"), clear = result ? null : form.querySelector("button.plain");    // the football field has no box around its result, only a Clear button
    const place = {...spot, section, box, panel: section.closest("#panels>.panel")};
    place.arrange = () => section.classList.toggle("glancing", !!box.childElementCount && (result ? result.hidden : clear.hidden));
    new MutationObserver(place.arrange).observe(result || clear, {attributes: true, attributeFilter: ["hidden"]});
    box.onclick = e => {
      const {symbol} = e.target.dataset, input = form.querySelector("[data-ticker],input");
      if (!symbol) return;
      if (spot.only === "chart") return openChart(symbol);
      input.value = symbol;
      input.dispatchEvent(new Event("input", {bubbles: true}));
      form.requestSubmit();
    };
    section.append(box);
    places.push(place);
  }

  function fill({by, low, cells, box, only, arrange}, stocks) {
    const known = stocks.filter(r => by(r) != null).sort((a, b) => low ? by(a) - by(b) : by(b) - by(a)).slice(0, ROWS);
    box.replaceChildren();
    if (known.length) {
      const list = document.createElement("table");
      table(list, [known[0].fund && known.every(r => r.fund) ? "Your funds" : "Your stocks", ...cells.map(c => c[0])], known.map(r => `<tr><td><button type="button" class="link" data-symbol="${r.symbol}" title="${only ? "Open this stock" : `Use ${r.symbol} here`}">${r.symbol}</button></td>${cells.map(c => `<td>${c[1](r)}</td>`).join("")}</tr>`));
      box.append(list);
    }
    arrange();
  }

  // ---------------------------------------------------------------- next to the news
  function drawNews(stocks) {
    const known = stocks.filter(r => r.day != null).slice(0, NEWS_ROWS).sort((a, b) => b.day - a.day);
    $("newsStocks").replaceChildren();
    if (!known.length) return;
    const list = document.createElement("table");
    table(list, ["Your stocks", "Past month", "Price", "1 day"], known.map(r => `<tr>${stockCell(r.symbol)}<td>${monthLine(r.symbol)}</td><td>${money(r.price, r.currency)}</td><td>${change(r.day, 2)}</td></tr>`));
    $("newsStocks").append(list);
  }
  $("newsStocks").onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };

  // ---------------------------------------------------------------- the forecasting lab, before a model has run
  const reach = Object.assign(document.createElement("div"), {id: "fcReach", hidden: true});
  $("fcOut").before(reach);
  function drawReach(stocks) {
    const days = Number($("fcHorizon").value), known = stocks.filter(r => r.swings).slice(0, REACH_ROWS).map(r => ({...r, move: r.swings * Math.sqrt(days / TRADING_DAYS)})).sort((a, b) => b.move - a.move);
    reach.hidden = !known.length || !$("fcOut").hidden;
    if (!known.length) return;
    const {at, lines, scale} = barGrid(-known[0].move, known[0].move, signedTick);
    reach.innerHTML = `<h3>How far your stocks could move in ${days} trading days</h3>
      <p class="dim">If they keep swinging as they did over the past year, a price stays inside its bar about 2 times out of 3. The white line is today, and the bar says nothing about the direction.</p>`
      .replace("white", isLight() ? "dark" : "white") + known.map(r => `<div class="reach"><button type="button" class="link" data-symbol="${r.symbol}" title="Fill in ${r.symbol} above">${r.symbol}</button>
      <div class="bar">${lines}<i style="left:${at(-r.move)}%;right:${at(-r.move)}%"></i><b></b></div><span>${money(r.price * (1 - r.move), r.currency)} to ${money(r.price * (1 + r.move), r.currency)}</span><span>±${part(r.move)}</span></div>`).join("") + `<div class="reach barAxis"><span></span>${scale}</div>`;
    graphs.add(reach.querySelector(".reach"), () => ({title: `How far your stocks could move in ${days} trading days`, account: true, symbols: known.map(r => r.symbol), y: "Usual move up or down, %", about: [["How often it stays inside", "About 2 times out of 3"]], chart: "bar", plot: [1], source: "Yahoo Finance, swings of the past year",
      columns: [["Stock", "text"], ["Usual move", "yield"], ["Price now", "price"], ["Low end", "price"], ["High end", "price"], ["Currency", "text"]], rows: () => known.map(r => [r.symbol, r.move, r.price, r.price * (1 - r.move), r.price * (1 + r.move), r.currency])}));
  }
  reach.onclick = e => {
    if (!e.target.dataset.symbol) return;
    $("fcWhat").value = "stock";
    $("fcWhat").dispatchEvent(new Event("change", {bubbles: true}));
    $("fcSymbol").value = e.target.dataset.symbol;
    $("fcForm").scrollIntoView({behavior: "smooth", block: "nearest"});
    $("fcForm").querySelector("button:not([type])").focus({preventScroll: true});
  };
  $("fcHorizon").addEventListener("change", () => stocks && drawReach(stocks));
  document.addEventListener("themechange", () => stocks && drawReach(stocks));
  new MutationObserver(() => stocks && drawReach(stocks)).observe($("fcOut"), {attributes: true, attributeFilter: ["hidden"]});

  // ---------------------------------------------------------------- asks once one of these tabs is open
  let stocks = null, at = 0, latest = 0;
  const TABS = ["portfolio", "research", "forecast", "options", "news"].map(name => $(`panel-${name}`));
  async function update() {
    if (Date.now() - at < AGE_MS || !TABS.some(p => p.classList.contains("open"))) return;
    const id = ++latest;
    at = Date.now();
    try {
      const found = await api("/api/your-stocks");
      if (id !== latest) return;
      stocks = found;
      places.forEach(p => fill(p, stocks));
      drawNews(stocks);
      drawReach(stocks);
    } catch {
      if (id === latest) at = 0;    // the space stays empty until the next refresh
    }
  }
  addEventListener("hashchange", () => setTimeout(update));
  document.addEventListener("autorefresh", update);
  for (const name of ["traded", "watchlistchanged"]) document.addEventListener(name, () => { at = 0; update(); });
  update();
})();
