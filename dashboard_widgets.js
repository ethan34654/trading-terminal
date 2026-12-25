// The widgets of the sections that existed before the dashboard. How to offer one from another file is in dashboard.js.
// Uses the helpers of elements.js, and from index.html latestPortfolio, recentTrades, watched, openChart and goToTab.
(() => {
  const {el, change, grid, row} = elements;
  const brief = iso => day(iso, {month: "short", day: "numeric"});    // the widgets are small
  const add = def => (window.dashboardWidgets ??= []).push(def);
  const style = document.createElement("style");
  style.textContent = `
    .dashBody table{margin:0}
    .dashBody .dim,.dashStats span{color:var(--dim)}
    .dashBody p{margin:0 0 8px}
    .dashStats{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:12px 20px}
    .dashStats b{display:block;font-size:20px;font-weight:600}
    .dashStats b *{color:inherit}
    .dashStats b .up{color:var(--up)}.dashStats b .down{color:var(--down)}
    .dashStats small{display:block;color:var(--dim);font-size:12px}
    .dashBody .words :is(th,td){text-align:left}
    .dashPie{container-type:size}
    .dashPie .pie{margin:0;gap:12px 24px;justify-content:center}
    .dashPie .pie>svg{width:clamp(120px,min(100cqw,60cqh),240px)}
    .dashPie .pie ul{flex:1 1 200px;grid-template-columns:auto 1fr auto auto;gap:0 16px}
    .dashPie .pie li{padding:5px 2px}
    .dashPie .pie li i{margin-right:-4px}
    @container (min-width:430px){.dashPie .pie>svg{width:clamp(120px,min(45cqw,92cqh),260px)}}
    .dashNews{list-style:none;margin:0;padding:0}
    .dashNews li{padding:8px 0;border-bottom:1px solid var(--line)}
    .dashNews li:last-child{border:0}
    .dashNews a{display:block;color:var(--text);overflow-wrap:anywhere}
    .dashChart{display:flex;flex-direction:column;overflow:hidden}
    .dashChart>:last-child{flex:1;min-height:0}
    .dashChart>p{margin:0 0 6px}`;
  document.head.append(style);

  // Opens a tab at the section that holds the element
  const openAt = (tab, id) => () => {
    goToTab(tab);
    if (id) bringUp($(id).closest("section"), {behavior: "smooth"});
  };
  const stock = symbol => el("button", {type: "button", className: "link", textContent: symbol, title: "Open this stock", onclick: () => openChart(symbol)});
  const marked = symbol => {    // with its logo, for a list of stocks
    const made = el("span", {className: "stock", innerHTML: logo(symbol)});
    made.append(stock(symbol));
    return made;
  };
  const month = symbol => el("span", {className: "monthLine", data: {line: symbol}});
  const colored = (n, text) => el("span", {className: tone(n)}, text);
  const stat = (name, value, detail) => el("div", {}, el("span", {}, name), el("b", {}, value), el("small", {}, detail));
  const list = (box, head, rows, empty, props) => box.replaceChildren(rows.length ? grid(head, rows, props) : el("p", {className: "dim"}, empty));

  // The account is loaded by the page itself, which sends "portfolio" when it has it
  const PRICES = "Prices: Yahoo";
  let accountAt = 0;
  document.addEventListener("portfolio", () => accountAt = Date.now());
  const nextAccount = () => new Promise((done, fail) => {
    const look = () => latestPortfolio ? done(latestPortfolio) : portfolioProblem && fail(new Error(portfolioProblem));
    document.addEventListener("portfolio", look, {once: true});
    document.addEventListener("portfolioproblem", look, {once: true});
    look();
  });
  const accountInfo = () => ({source: PRICES, at: accountAt || Date.now()});

  add({
    id: "performance", name: "Your account and the S&P 500", group: "Portfolio", size: [8, 8], on: ["performance"],
    open: openAt("portfolio", "perfNote"),
    async draw(box) {
      const r = await performanceNow();
      const points = r.points, now = points.at(-1);
      if (points.length < 2) {
        box.textContent = r.first_trade ? "The comparison starts when there are market prices for the trading day after your first trade." : "Nothing to compare yet. The chart starts with your first trade.";
        box.dashLines = null;
        return {source: PRICES, at: r.at};
      }
      if (!box.dashLines) {
        box.classList.add("dashChart");
        const text = el("p"), place = el("div");
        box.replaceChildren(text, place);
        timeRanges.make("performance", place);    // the same list as in the Portfolio tab, so both show one range
        const chart = newChart(place, {label: "Your account and the S&P 500", axis: n => accountMoney(n, 0)});
        const line = color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false, priceFormat: {type: "price", precision: 0, minMove: 1}});
        const lines = {sp500: line("#3987e5"), account: line("#c98500")};
        box.dashLines = {chart, text, place, ...lines};
      }
      const {chart, text, place, account, sp500} = box.dashLines;
      const key = (color, name, value) => el("span", {style: "margin-right:18px;display:inline-block"}, el("i", {style: `display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle;background:${color}`}), `${name} `, el("strong", {}, accountMoney(value)));
      text.replaceChildren(key("#c98500", "Your account", now.account), key("#3987e5", "Same money in the S&P 500", now.sp500));
      account.setData(points.map(p => ({time: p.time, value: p.account})));
      sp500.setData(points.map(p => ({time: p.time, value: p.sp500})));
      graphs.add(place, () => graphs.lines({title: `Your account and the same money in the S&P 500${r.range === "all" ? "" : `, ${timeRanges.past(r.range)}`}`, account: true, y: `Value, ${shownPortfolio.currency}`, kind: "money", source: "Yahoo Finance. The S&P 500 counts dividends (^SP500TR)"},
        [{name: "Your account", points: points.map(p => [p.time, p.account])}, {name: "Same money in the S&P 500", points: points.map(p => [p.time, p.sp500])}]));
      chart.timeScale().fitContent();
      return {source: PRICES, at: r.at};
    }
  });

  add({
    id: "holdings", name: "Holdings", group: "Portfolio", size: [6, 7], on: ["portfolio"], open: openAt("portfolio", "holdings"),
    async draw(box) {
      const p = await nextAccount();
      list(box, ["Stock", "Past month", "Shares", "Value", "Unrealized"], p.holdings.toSorted((a, b) => b.value - a.value).map(h =>
        row(marked(h.symbol), month(h.symbol), h.qty, accountMoney(h.value), colored(h.pnl, signed(h.pnl)))), "You don't own any stocks yet.");
      return accountInfo();
    }
  });

  add({
    id: "mix", name: "Where your money is", group: "Portfolio", size: [4, 8], on: ["portfolio"], open: openAt("portfolio", "holdings"),
    async draw(box) {
      const p = await nextAccount();
      let place = box.querySelector(".pie");
      if (!place) {
        place = el("div", {className: "pie"});
        box.classList.add("dashPie");
        box.replaceChildren(place);
      }
      pie(place, [...p.holdings, ...ownParts(p),
        {name: p.shorts.length || p.options.length ? "Cash, shorts and options" : "Cash", value: p.cash + p.others - p.bond_value - p.currency_value, color: "#8ea3b5", last: true}], "Your money by stock", accountMoney);
      return accountInfo();
    }
  });

  add({
    id: "trades", name: "Recent trades", group: "Portfolio", size: [6, 7], on: ["portfolio"], open: () => { $("txKind").value = "trades"; $("txKind").dispatchEvent(new Event("input")); openAt("portfolio", "txBox")(); },
    async draw(box) {
      await nextAccount();
      list(box, ["Stock", "Side", "Shares", "Price", "Time"], recentTrades.slice(0, 20).map(([time, symbol, side, qty, , , currency, price]) =>
        row(stock(symbol), side === "buy" ? "Buy" : "Sell", qty, money(price, currency), tradeTime(time))), "No trades yet.");
      return {source: "The latest 20", at: accountAt || Date.now()};
    }
  });

  add({
    id: "orders", name: "Waiting orders", group: "Portfolio", size: [6, 5], on: ["traded"], open: openAt("trade", "orders"),
    async draw(box, {get}) {
      const r = await get("/api/orders");
      list(box, ["Stock", "Order", "Shares", "Price"], r.waiting.map(o =>
        row(stock(o.symbol), `${o.side === "buy" ? "Buy" : "Sell"}, ${o.kind}`, o.qty, o.price === null ? "Market price" : money(o.price, o.currency))), "No orders are waiting.");
      return r.waiting.length && !r.open ? "The market is closed" : "";
    }
  });

  // The page doesn't say when it has new watchlist prices, only when a stock is added or removed
  new MutationObserver(() => document.dispatchEvent(new Event("watchlistdrawn"))).observe($("watchlist"), {childList: true});
  let watchedAt = $("watchlist").querySelector("th") ? Date.now() : 0;    // the list can be there before this runs
  document.addEventListener("watchlistdrawn", () => watchedAt = Date.now());
  add({
    id: "watchlist", name: "Watchlist", group: "Stocks", size: [6, 7], on: ["watchlistdrawn"], open: openAt("trade", "watchlist"),
    async draw(box) {
      if (!watchedAt) {
        const message = $("watchMsg").textContent;
        if (message && message !== "Loading prices…") throw new Error(message);
        await new Promise(done => document.addEventListener("watchlistdrawn", done, {once: true}));
      }
      list(box, ["Stock", "Past month", "Price", "Change", "Change %"], watched.map(w => w.error ? el("tr", {}, el("td", {}, marked(w.symbol)), el("td", {colSpan: 4}, w.error))
        : row(marked(w.symbol), month(w.symbol), money(w.price, w.currency), w.change === null ? "n/a" : colored(w.change, signed(w.change, w.currency)), w.change === null ? "n/a" : colored(w.change, `${w.percent > 0 ? "+" : ""}${fixed(w.percent, 2)}%`))),
        "Your watchlist is empty.");
      return {source: PRICES, at: watchedAt};
    }
  });

  add({
    id: "chart", name: "Price chart", group: "Stocks", size: [6, 7], stock: true, follows: true, open: symbol => openChart(symbol),
    clear(box) { if (box.dashCandles) dropChart(box.dashCandles.chart); },
    async draw(box, {stock, follow, get}) {
      const {period, interval} = follow || {period: "1y", interval: "1d"}, daily = interval === "1d";
      const q = await get(`/api/quote/${encodeURIComponent(stock)}?period=${period}&interval=${interval}`);
      if (!box.dashCandles) {
        box.classList.add("dashChart");
        const text = el("p"), place = el("div");
        box.replaceChildren(text, place);
        const chart = newChart(place, {label: "Price of the stock"});
        box.dashCandles = {chart, text, place, series: chart.addCandlestickSeries({upColor: "#4cc9a0", downColor: "#f0776c", borderVisible: false, wickUpColor: "#4cc9a0", wickDownColor: "#f0776c"})};
      }
      const {chart, text, place, series} = box.dashCandles, first = q.candles[0];
      text.replaceChildren(el("strong", {}, money(q.price, q.currency)), " ", change(q.price / first.close - 1), ` since ${candleTime(first.time)}${daily ? ", including dividends" : ""}`);
      chart.applyOptions({timeScale: {timeVisible: !daily}});
      series.setData(q.candles);
      graphs.add(place, () => candleGraph(q, {period, interval}));
      chart.timeScale().fitContent();
      return follow ? `${PRICES}. Shows what you last opened in Trade` : PRICES;
    }
  });

  add({
    id: "alerts", name: "Alerts that went off", group: "Stocks", size: [6, 5], open: openAt("trade", "alertsOn"),
    async draw(box, {get}) {
      const r = await get("/api/alerts");
      list(box, ["Stock", "What happened", "When"], r.done.slice(0, 20).map(a =>
        row(a.symbol ? stock(a.symbol) : a.kind.startsWith("economy") ? "Economy" : "Your account", a.message, when(a.fired))),
        r.on.length ? "None yet." : "No alerts are on. You can set them on the Trade tab.", {className: "words"});
      return `${r.on.length} ${r.on.length === 1 ? "alert is" : "alerts are"} on`;
    }
  });

  const percent = n => n === null ? "n/a" : colored(n, signedPct(n, 2));
  add({
    id: "market", name: "Market today", group: "Markets and news", size: [4, 6], open: openAt("market"),
    async draw(box, {get}) {
      const r = await get("/api/market?size=2"), index = r.sectors.find(s => !s.fund), {stocks, volatility} = r;
      box.replaceChildren(el("div", {className: "dashStats"},
        index && stat("S&P 500", percent(index.day), ["On ", brief(index.date)]),
        stocks && stat("Stocks rising", stocks.count ? `${Math.round(stocks.rising / stocks.count * 100)}%` : "n/a", `Of ${stocks.count.toLocaleString("en-US")}`),
        volatility && stat("VIX", volatility.vix.toFixed(1), "Expected swings")));
      return {source: "Source: Yahoo", at: r.at * 1000};
    }
  });

  add({
    id: "sectors", name: "Sectors", group: "Markets and news", size: [4, 9], open: openAt("market", "sectorTable"),
    async draw(box, {get}) {
      const r = await get("/api/market?size=2");
      list(box, ["Sector", "1 day", "This year"], r.sectors.map(s => row(s.name, percent(s.day), percent(s.ytd))), "Sector prices are unavailable right now.");
      return {source: "Source: Yahoo", at: r.at * 1000};
    }
  });

  add({
    id: "economy", name: "Economy", group: "Markets and news", size: [4, 7], every: 60, open: openAt("economy"),
    async draw(box, {get}) {
      const r = await get("/api/economy");
      const cell = (key, digits) => {
        const last = r.series[key]?.points.at(-1);
        return last ? el("span", {title: `Figure of ${last[0]}`}, `${last[1].toFixed(digits)}%`.replace("-", "−")) : "n/a";
      };
      box.replaceChildren(grid(["", "US", "Canada"], [["policy", "Central bank rate", 2], ["10y", "10-year bond", 2], ["cpi", "Inflation", 1], ["unemployment", "Unemployment", 1], ["gdp_year", "GDP, past year", 1]]
        .map(([key, name, digits]) => row(name, cell(`us_${key}`, digits), cell(`ca_${key}`, digits)))));
      return {source: "Sources: FRED, Federal Reserve, Bank of Canada, Statistics Canada", at: r.at * 1000};
    }
  });

  add({
    id: "news", name: "News", group: "Markets and news", size: [6, 8], every: 60, open: openAt("news"),
    async draw(box, {get}) {
      const r = await get("/api/news");
      box.replaceChildren(r.articles.length ? el("ul", {className: "dashNews"}, r.articles.map(a => el("li", {},
        el("a", {href: a.url, target: "_blank", rel: "noopener noreferrer"}, a.title),
        el("span", {className: "dim"}, `${a.about.join(", ")} · ${a.source}`)))) : el("p", {className: "dim"}, "No news from the last 7 days was found."));
      return {source: "", at: Date.now() - r.age * 1000};
    }
  });

  add({
    id: "earnings", name: "Next earnings reports", group: "Markets and news", size: [6, 8], every: 60, on: ["traded", "watchlistchanged"], open: openAt("news", "calBox"),
    async draw(box, {get}) {
      const {reports} = (await get("/api/upcoming")).earnings;
      list(box, ["Stock", "Report date", "Date is"], reports.map(e =>
        row(stock(e.symbol), e.from === e.to ? brief(e.from) : `${brief(e.from)} to ${brief(e.to)}`, e.confirmed ? "Confirmed" : "Estimate")),
        "No upcoming dates for the stocks you own or watch.");
      return "Source: Yahoo";
    }
  });
})();
