// The widgets of the sections that existed before the dashboard. How to offer one from another file is in dashboard.js.
// Uses the helpers of workspace.js, and from index.html latestPortfolio, recentTrades, watched, openChart and goToTab.
(() => {
  const {el, change, grid, row} = workspace;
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
    .dashBars{display:grid;gap:10px}
    .dashBars span+span{float:right}
    .dashBars i{display:block;height:6px;margin-top:4px;border-radius:3px;background:linear-gradient(90deg,var(--act) var(--part),var(--line) var(--part))}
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
    if (id) $(id).closest("section").scrollIntoView({behavior: "smooth"});
  };
  const stock = symbol => el("button", {type: "button", className: "link", textContent: symbol, title: "Open this stock", onclick: () => openChart(symbol)});
  const colored = (n, text) => el("span", {className: tone(n)}, text);
  const stat = (name, value, detail) => el("div", {}, el("span", {}, name), el("b", {}, value), el("small", {}, detail));
  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric"});
  const share = part => `${(part * 100).toFixed(1)}%`;
  const list = (box, head, rows, empty, props) => box.replaceChildren(rows.length ? grid(head, rows, props) : el("p", {className: "dim"}, empty));

  // The account is loaded by the page itself, which sends "portfolio" when it has it
  const PRICES = "Prices: Yahoo";
  let accountAt = 0;
  document.addEventListener("portfolio", () => accountAt = Date.now());
  const nextAccount = () => new Promise((done, fail) => {
    const look = () => {
      const problem = !portfolioLoaded && $("total").textContent !== "Loading…" && $("total").textContent;
      if (latestPortfolio) done(latestPortfolio);
      else if (problem) fail(new Error(problem));
      else return;
      watch.disconnect();
    };
    const watch = new MutationObserver(look);
    watch.observe($("total"), {childList: true});
    document.addEventListener("portfolio", look, {once: true});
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
        const chart = LightweightCharts.createChart(place, {
          autoSize: true, handleScroll: false, handleScale: false,
          layout: {background: {color: "#162433"}, textColor: "#8ea3b5"},
          grid: {vertLines: {visible: false}, horzLines: {color: "#223446"}},
          localization: {priceFormatter: n => accountMoney(n, 0)}
        });
        const line = color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false, priceFormat: {type: "price", precision: 0, minMove: 1}});
        const lines = {sp500: line("#3987e5"), account: line("#c98500")};
        chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
        box.dashLines = {chart, text, ...lines};
      }
      const {chart, text, account, sp500} = box.dashLines;
      const key = (color, name, value) => el("span", {style: "margin-right:18px;display:inline-block"}, el("i", {style: `display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle;background:${color}`}), `${name} `, el("strong", {}, accountMoney(value)));
      text.replaceChildren(key("#c98500", "Your account", now.account), key("#3987e5", "Same money in the S&P 500", now.sp500));
      account.setData(points.map(p => ({time: p.time, value: p.account})));
      sp500.setData(points.map(p => ({time: p.time, value: p.sp500})));
      chart.timeScale().fitContent();
      return {source: PRICES, at: r.at};
    }
  });

  add({
    id: "holdings", name: "Holdings", group: "Portfolio", size: [6, 7], on: ["portfolio"], open: openAt("portfolio", "holdings"),
    async draw(box) {
      const p = await nextAccount();
      list(box, ["Stock", "Shares", "Value", "Unrealized"], p.holdings.toSorted((a, b) => b.value - a.value).map(h =>
        row(stock(h.symbol), h.qty, accountMoney(h.value), colored(h.pnl, accountMoney(h.pnl)))), "You don't own any stocks yet.");
      return accountInfo();
    }
  });

  add({
    id: "mix", name: "Where your money is", group: "Portfolio", size: [4, 8], on: ["portfolio"], open: openAt("portfolio", "holdings"),
    async draw(box) {
      const p = await nextAccount();
      const parts = [...p.holdings.map(h => [stock(h.symbol), h.value]), ["Cash", p.cash]].sort((a, b) => b[1] - a[1]);
      box.replaceChildren(el("div", {className: "dashBars"}, parts.map(([name, value]) => {
        const part = p.total > 0 ? value / p.total : 0, bar = el("i", {aria: {hidden: "true"}});
        bar.style.setProperty("--part", `${Math.max(0, Math.min(1, part)) * 100}%`);
        return el("div", {}, el("span", {}, name), el("span", {}, share(part)), bar);
      })));
      return accountInfo();
    }
  });

  add({
    id: "trades", name: "Recent trades", group: "Portfolio", size: [6, 7], on: ["portfolio"], open: openAt("portfolio", "trades"),
    async draw(box) {
      await nextAccount();
      list(box, ["Stock", "Side", "Shares", "Price", "Time (UTC)"], recentTrades.slice(0, 20).map(([time, symbol, side, qty, , , currency, price]) =>
        row(stock(symbol), side, qty, money(price, currency), time.slice(0, 16))), "No trades yet.");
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
  let watchedAt = 0;
  document.addEventListener("watchlistdrawn", () => watchedAt = Date.now());
  add({
    id: "watchlist", name: "Watchlist", group: "Stocks", size: [6, 7], on: ["watchlistdrawn"], open: openAt("trade", "watchlist"),
    async draw(box) {
      if (!watchedAt) {
        const message = $("watchMsg").textContent;
        if (message && message !== "Loading prices…") throw new Error(message);
        await new Promise(done => document.addEventListener("watchlistdrawn", done, {once: true}));
      }
      list(box, ["Stock", "Price", "Change", "Change %"], watched.map(w => w.error ? el("tr", {}, el("td", {}, stock(w.symbol)), el("td", {colSpan: 3}, w.error))
        : row(stock(w.symbol), money(w.price, w.currency), w.change === null ? "n/a" : colored(w.change, money(w.change, w.currency)), w.change === null ? "n/a" : colored(w.change, `${w.percent.toFixed(2)}%`))),
        "Your watchlist is empty.");
      return {source: PRICES, at: watchedAt};
    }
  });

  add({
    id: "chart", name: "Price chart", group: "Stocks", size: [6, 7], stock: true, open: symbol => openChart(symbol),
    async draw(box, {stock, get}) {
      const q = await get(`/api/quote/${encodeURIComponent(stock)}?period=1y`);
      if (!box.dashCandles) {
        box.classList.add("dashChart");
        const text = el("p"), place = el("div");
        box.replaceChildren(text, place);
        const chart = LightweightCharts.createChart(place, {
          autoSize: true, handleScroll: false, handleScale: false,
          layout: {background: {color: "#162433"}, textColor: "#8ea3b5"}, grid: {vertLines: {visible: false}, horzLines: {color: "#223446"}}
        });
        chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
        box.dashCandles = {chart, text, series: chart.addCandlestickSeries({upColor: "#4cc9a0", downColor: "#f0776c", borderVisible: false, wickUpColor: "#4cc9a0", wickDownColor: "#f0776c"})};
      }
      const {chart, text, series} = box.dashCandles, first = q.candles[0];
      text.replaceChildren(el("strong", {}, money(q.price, q.currency)), " ", change(q.price / first.close - 1), ` since ${new Date(first.time + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"})}, including dividends`);
      series.setData(q.candles);
      chart.timeScale().fitContent();
      return PRICES;
    }
  });

  add({
    id: "alerts", name: "Alerts that went off", group: "Stocks", size: [6, 5], open: openAt("trade", "alertsOn"),
    async draw(box, {get}) {
      const r = await get("/api/alerts");
      list(box, ["Stock", "What happened", "When"], r.done.slice(0, 20).map(a =>
        row(a.symbol ? stock(a.symbol) : "Your account", a.message, new Date(a.fired * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}))),
        r.on.length ? "None yet." : "No alerts are on. You can set them on the Trade tab.", {className: "words"});
      return `${r.on.length} ${r.on.length === 1 ? "alert is" : "alerts are"} on`;
    }
  });

  add({
    id: "research", name: "Companies you research", group: "Stocks", size: [6, 6], on: ["researched", "watchlistchanged"], open: openAt("workspace"),
    async draw(box, {get}) {
      const {companies} = await get("/api/workspace");
      list(box, ["Company", "Category", "Last change"], companies.filter(c => c.updated).slice(0, 20).map(c => {
        const page = el("button", {type: "button", className: "link", textContent: c.symbol, title: "Open its research page", onclick: () => location.hash = `workspace/${c.symbol}`});
        return row([page, ` ${c.name || ""}`], c.category || "", workspace.day(c.updated));
      }), "No research yet. You can start on the Workspace tab.");
      return "";
    }
  });

  const percent = n => n === null ? "n/a" : colored(n, `${n > 0 ? "+" : ""}${(n * 100).toFixed(2)}%`);
  add({
    id: "market", name: "Market today", group: "Markets and news", size: [4, 6], open: openAt("market"),
    async draw(box, {get}) {
      const r = await get("/api/market?size=2"), index = r.sectors.find(s => !s.fund), {stocks, volatility, mood} = r;
      box.replaceChildren(el("div", {className: "dashStats"},
        index && stat("S&P 500", percent(index.day), ["On ", day(index.date)]),
        stocks && stat("Stocks rising", stocks.count ? `${Math.round(stocks.rising / stocks.count * 100)}%` : "n/a", `Of ${stocks.count.toLocaleString("en-US")}`),
        volatility && stat("VIX", volatility.vix.toFixed(1), "Expected swings"),
        mood && stat("Mood", `${Math.round(mood.score)} of 100`, "The app's own score")));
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
    id: "earnings", name: "Next earnings reports", group: "Markets and news", size: [6, 8], every: 60, on: ["traded", "watchlistchanged"], open: openAt("portfolio", "earnTable"),
    async draw(box, {get}) {
      const {reports} = (await get("/api/upcoming")).earnings;
      list(box, ["Stock", "Report date", "Date is"], reports.map(e =>
        row(stock(e.symbol), e.from === e.to ? day(e.from) : `${day(e.from)} to ${day(e.to)}`, e.confirmed ? "Confirmed" : "Estimate")),
        "No upcoming dates for the stocks you own or watch.");
      return "Source: Yahoo";
    }
  });
})();
