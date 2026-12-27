// Global search at the top of the page: companies, sectors, financial metrics, sections of the app, and your own notes.
// Uses $, api, goToTab, openChart and tabs from index.html, and the selects of market.js, screener.js and forecast.js.
(() => {
  const WAIT_MS = 200, SECTIONS_SHOWN = 6;
  const box = document.createElement("div");
  box.id = "gs";
  box.innerHTML = `
    <style>
      #gs{position:relative;flex:1 1 130px;min-width:0}
      #gsBox{width:100%}
      #gs #gsList{left:auto;width:max(100%,min(420px,100vw - 40px))}
      #gsBox::placeholder{color:var(--dim)}
      #gsList{position:absolute;z-index:20;left:0;right:0;top:calc(100% + 4px);max-height:min(560px,70vh);overflow:auto;background:var(--panel);border:1px solid var(--dim);border-radius:6px;box-shadow:0 8px 24px #0008}
      #gsList[hidden]{display:none}
      #gsList h3{margin:0;padding:10px 12px 4px;font-size:12px;color:var(--dim);font-weight:600}
      #gsList [role=group]+[role=group]{border-top:1px solid var(--line)}
      #gsList [role=option]{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 16px;padding:8px 12px;cursor:pointer}
      #gsList [role=option]:is([aria-selected=true],:hover){background:var(--line)}
      #gsList b,#gsList span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
      #gsList b{font-weight:600}
      #gsList small{color:var(--dim);font-size:12px;align-self:center}
      #gsList span{grid-column:1/-1;color:var(--dim);font-size:12px}
      #gsList span:empty{display:none}
      #gsList p{margin:0;padding:10px 12px;color:var(--dim)}
      .gsFound{outline:2px solid var(--act);outline-offset:4px}
    </style>
    <input id="gsBox" type="search" role="combobox" autocomplete="off" spellcheck="false" aria-label="Search everything" aria-autocomplete="list" aria-expanded="false" aria-controls="gsList"
      placeholder="Search (press /)" title="Companies, sectors, metrics, sections of the app and your own notes">
    <div id="gsList" role="listbox" aria-label="Search results" hidden></div>`;
  $("account").append(box);
  const input = $("gsBox"), list = $("gsList");

  // Other words for sections, because people don't search for their exact titles
  const ALSO = {
    "Holdings": "add withdraw deposit cash pie chart allocation positions shares currency exchange rate", "Cash and dividends": "deposit withdraw money balance", "Bonds and currencies": "buy sell single bond treasury corporate interest coupon maturity fx forex foreign cash", "Exchange money": "buy sell currency currencies fx forex convert foreign cash euro yen trade", "Short positions and options": "short selling sell borrow buy back cover calls puts expired margin", "Efficient frontier": "markowitz optimization", "Portfolio analytics": "efficient frontier markowitz optimization value at risk var cvar expected shortfall liquidity risk contribution factor exposure quality risk stress test crash drawdown rolling returns factor tax-loss harvesting",
    "Monte Carlo simulator": "simulation future", "Your portfolio over time": "performance graph chart account value minute hour day intraday today", "Your account against the indexes": "s&p 500 benchmark benchmarks returns spy qqq xiu index sharpe sortino volatility performance", "Why you beat or trailed an index": "performance attribution allocation selection sector currency effect benchmark outperform brinson",
    "Your stocks to consider selling": "sell recommendation recommend exit trim take profit cut losses ideas",
    "Suggested mix": "portfolio optimization optimizer mean-variance risk parity maximum diversification black-litterman constrained minimum variance allocation sector limits", "Portfolio X-ray": "largest company sector concentration diversification correlation country currency sector", "Portfolio risk": "volatility beta drawdown sharpe sortino", "Corporate actions": "split merger spin-off buyback", "Tax estimate": "taxes capital gains",
    "Company research": "income statement balance sheet cash flow financial statements analyst estimates price targets owners institutional insider sec filings 10-K 10-Q 8-K sedar debt health interest coverage bankruptcy risk altman z-score credit risk credit spread rating default probability debt maturity refinancing earnings call transcript", "ETFs and funds": "etf fund holdings fee expense ratio mer overlap compare funds index fund", "Compare stocks and indexes": "relative performance s&p 500 nasdaq dow same start lines", "Seasonality": "months of the year january december best month pattern", "Chart company numbers": "revenue margins p/e over time history compare companies fundamentals", "DCF valuation": "discounted cash flow intrinsic value wacc",
    "Valuation football field and short interest": "short squeeze borrow fee days to cover sold short precedent transactions takeovers past multiples comparable dcf", "Valuation calculators": "dividend discount residual income comparable reverse dcf", "Greeks calculator": "price of an option implied volatility delta gamma theta vega rho black-scholes", "Strategy builder": "options covered call put spread iron condor payoff",
    "Option chain": "trade buy sell calls puts strike implied volatility open interest", "Volatility surface explorer": "implied volatility smile skew term structure historical realized 3d", "Technical analysis": "", "Risk and beta": "equity levered unlevered asset debt beta volatility market risk capm", "Orders": "limit stop stop-limit", "Smart alerts": "notification price alert portfolio alert valuation risk breach economic event", "Trading journal": "notes reasons trades patterns habits mistakes win rate profit factor expectancy disposition effect analytics",
    "Transaction log": "recent trades buys sells audit history every transaction", "Reports and export": "download excel xlsx report csv spreadsheet backup", "Financial calendar": "earnings calendar dates dividends economic events", "Volatility": "vix", "World indexes": "global stock markets asia europe americas nikkei ftse dax cac hang seng shanghai kospi nifty tsx stoxx dow nasdaq s&p 500", "Sector rotation": "relative rotation graph rrg relative strength momentum leading weakening lagging improving", "Market correlation network": "graph clusters bonds commodities stress",
    "Market Forecasting Lab": "arima garch lstm xgboost random forest prediction model", "Strategy backtest": "moving average crossover",
    "Currencies": "usd cad fx exchange rate", "Currency ranking": "fx forex strongest weakest performance", "Your portfolio's currencies": "currency exposure fx risk hedge", "Exchange rate chart": "fx forex eur/usd usd/jpy gbp/usd usd/cad history", "Forward rates": "fx hedge hedging futures", "Interest rates by currency": "differential carry", "Currency volatility and correlations": "fx forex", "Commodities": "coal oil gasoline gold silver platinum natural gas copper palladium corn wheat soybeans coffee sugar cocoa cotton cattle hogs",
    "Commodity prices": "coal oil wti brent gasoline natural gas ttf henry hub gold silver platinum palladium copper aluminum aluminium nickel corn wheat soybeans coffee sugar cocoa cotton cattle hogs energy metals crops",
    "One commodity up close": "futures curve contracts contango backwardation expiry coal oil gold volatility", "Commodity returns by year": "coal oil gold history past performance", "How much commodity prices swing": "volatility risk coal oil gold",
    "Commodities that move together": "correlation matrix heatmap s&p 500 dollar coal oil gold",
    "REITs at a glance": "real estate property funds alternative investments vnq cap rate p/ffo warehouses offices malls apartments hotels data centers healthcare", "Find a REIT": "real estate investment trust list screener price to ffo dividend yield", "One REIT up close": "funds from operations ffo real estate payout cap rate",
    "Homes and commercial property": "house prices mortgage rate housing market case-shiller rent vacancy real estate canada", "Listed private equity": "alternative investments blackstone kkr apollo bdc business development company private credit funds",
    "Your private investments": "private equity property rental house irr tvpi dpi pme venture fund capital call distribution mortgage", "Your real estate": "real estate exposure reit property funds",
    "Yield curves": "government bonds treasury interest rates inverted real yield", "Credit spreads": "corporate bonds rating high yield junk investment grade", "Find a bond": "buy corporate government bonds price coupon maturity yield to maturity ytm duration rating", "Bond calculator": "buy yield to maturity ytm current yield duration convexity price coupon", "My bonds": "bond portfolio duration convexity interest rate risk",
  };
  // The Economy tab builds these only when it is first opened, so they aren't on the page yet
  const LATER = [["Interest rates", "economy", "central bank fed policy rate ecb countries"], ["Inflation", "economy", "cpi ppi prices"], ["Jobs", "economy", "unemployment employment payrolls"], ["Economic growth", "economy", "gdp"],
    ["Bond market", "economy", "treasury spread recession inverted company high yield"]];
  const words = text => text.toLowerCase().match(/[a-z0-9]+/g) || [];
  const hits = (text, wanted, whole = 0) => { const have = words(text); return wanted.length > 0 && wanted.every(w => have.some(h => w.length > whole ? h.startsWith(w) : h === w)); };
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";

  // Shows something on a tab and marks it for a moment. A tab that loads its content first gets some time
  function reveal(tab, find) {
    goToTab(tab);
    const until = Date.now() + 15000, id = ++revealing;
    (function look() {
      if (id !== revealing) return;
      const target = find();
      if (!target || !target.offsetParent) { if (Date.now() < until) setTimeout(look, 200); return; }
      bringUp(target, {behavior: calm(), block: target.tagName === "SECTION" ? "start" : "center"});
      target.classList.add("gsFound");
      setTimeout(() => target.classList.remove("gsFound"), 2500);
    })();
  }
  let revealing = 0;
  const sectionCalled = (tab, title) => () => [...document.querySelectorAll(`#panel-${tab} section`)].find(s => s.querySelector("h2")?.textContent === title);
  function choose(select, value) {
    select.value = value;
    select.dispatchEvent(new Event("change", {bubbles: true}));
  }

  function findSections(text) {
    const wanted = words(text), found = [], seen = new Set();
    const add = (title, where, also, go) => {
      const key = `${title} ${where}`;
      if (seen.has(key)) return;
      seen.add(key);
      if (hits(title, wanted)) found.push([0, {title, note: where, go}]);
      else if (hits(`${title} ${where} ${also}`, wanted, 2)) found.push([1, {title, note: where, go}]);
    };
    for (const tab of tabs) {
      const name = tab.id.slice(4);
      add(`${tab.textContent} tab`, "", "", () => goToTab(name));
      for (const h of $(`panel-${name}`).querySelectorAll("section h2")) {
        const title = h.textContent.trim();
        if (title && h.id !== "stockName") add(title, tab.textContent, ALSO[title] || "", () => reveal(name, () => h.closest("section")));
      }
    }
    for (const [title, tab, also] of LATER) add(title, "Economy", also, () => reveal(tab, sectionCalled(tab, title)));
    const tool = document.querySelector("#panel-forecast .fcTool select");
    for (const option of tool?.options || []) add(option.textContent, "Forecast", option.parentElement.label || "", () => {
      choose(tool, option.value);
      reveal("forecast", () => tool.closest("section"));
    });
    return found.sort((a, b) => a[0] - b[0]).slice(0, SECTIONS_SHOWN).map(f => f[1]);
  }

  function openMetric(m) {
    if (m.fact) return reveal("trade", () => [...document.querySelectorAll("#stockGroups dt")].find(dt => dt.textContent === m.fact)?.parentElement
      || document.querySelector("#stockGroups dt") && (/est price$/.test(m.fact) ? $("stockRange") : m.fact === "Beta" ? $("srSplit").closest("section") : null));
    openFilter(m);
  }
  const openFilter = m => reveal("ideas", () => {
    const filter = $("screenFilters").querySelector(`[data-min="${m.filter}"]`);
    filter?.focus({preventScroll: true});
    return filter?.parentElement;
  });
  const openOwn = {
    journal: () => reveal("portfolio", sectionCalled("portfolio", "Trading journal")), saved: () => reveal("news", () => $("savedBox")),
  };

  // Each group with its best score, so that the group the search most likely means comes first
  function groups(text, companies, r) {
    const typed = text.toLowerCase(), upper = text === text.toUpperCase();
    const score = title => title.toLowerCase() === typed ? 3 : title.toLowerCase().startsWith(typed) ? 2 : 1;
    const best = items => Math.max(...items.map(i => i.score ?? score(i.title)));
    const found = [
      {name: "Companies and funds", items: companies.map(c => (
        {title: c.name, note: c.symbol, detail: `${c.kind === "ETF" ? "ETF" : c.exchange || "Stock"}, open its chart`, go: () => openChart(c.symbol), score: c.symbol.toLowerCase() === typed ? (upper ? 4 : 2.5) : score(c.name)}))},
      {name: "Sectors", items: r.sectors.map(s => ({title: s, note: "Market", detail: "Its largest companies and how they moved", go: () => { choose($("mapSector"), s); reveal("market", () => $("mapBox")); }}))},
      {name: "Financial metrics", items: r.metrics.flatMap((m, i) => [{title: m.name, note: m.fact ? current ? `See it for ${current}` : "Trade tab, once a stock is open" : "Stock screener", detail: m.meaning, go: () => openMetric(m), score: m.exact ? 5 : undefined},
        ...(m.fact && m.filter && !i ? [{title: `Find stocks by ${m.name === "P/E" ? m.name : m.name[0].toLowerCase() + m.name.slice(1)}`, note: "Stock screener", go: () => openFilter(m), score: 0}] : [])])},
      {name: "Sections of the app", items: findSections(text)},
      {name: "Your notes and saved items", items: r.own.map(o => ({title: o.title, note: [o.kind, o.symbol].filter(Boolean).join(", "), detail: o.text, go: () => openOwn[o.opens](o)}))},
    ].filter(g => g.items.length);
    return found.map(g => [best(g.items), g]).sort((a, b) => b[0] - a[0]).map(g => g[1]);
  }

  let shown = [], marked = -1, timer, latest = 0, waiting = null;
  function close() {
    clearTimeout(timer);
    latest++;
    waiting = null;
    list.hidden = true;
    marked = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  function make(tag, text, props = {}) { return Object.assign(document.createElement(tag), {textContent: text, ...props}); }    // as text, never as HTML

  function draw(found, message) {
    shown = [];
    marked = -1;
    input.removeAttribute("aria-activedescendant");
    list.replaceChildren(...found.map((g, n) => {
      const group = make("div", "", {role: "group"});
      group.setAttribute("aria-labelledby", `gsGroup-${n}`);
      group.append(make("h3", g.name, {id: `gsGroup-${n}`}), ...g.items.map(item => {
        const row = make("div", "", {id: `gsItem-${shown.length}`, role: "option", ariaSelected: "false"});
        row.dataset.at = shown.push(item) - 1;
        row.append(make("b", item.title), make("small", item.note || ""), make("span", item.detail || ""));
        return row;
      }));
      return group;
    }), ...(message ? [make("p", message)] : []));
    list.hidden = false;
    list.scrollTop = 0;
    input.setAttribute("aria-expanded", "true");
  }

  function search() {
    const text = input.value.trim();
    close();
    if (!text) return;
    const id = latest;
    const run = async () => {
      let companies = [], problem = "";
      const nothing = {metrics: [], sectors: [], own: []};
      const own = api(`/api/global-search?q=${encodeURIComponent(text)}`).catch(() => { problem = "The app didn't answer. "; return nothing; });
      const names = api(`/api/search?q=${encodeURIComponent(text)}`).then(found => { companies = found; }, () => { problem += "Yahoo's name search didn't answer, so companies are missing."; });
      const r = await own;
      if (id !== latest) return;
      let waitingForNames = true;
      names.then(() => waitingForNames = false);
      await Promise.race([names, new Promise(done => setTimeout(done, 300))]);    // often quick enough to draw only once
      if (id !== latest) return;
      if (waitingForNames) {
        draw(groups(text, [], r), "Looking for companies…");
        await names;
        if (id !== latest) return;
      }
      const at = marked >= 0 ? shown[marked] : null;
      const found = groups(text, companies, r);
      draw(found, problem || (found.length ? "" : `Nothing found for "${text}".`));
      if (at) mark(shown.findIndex(i => i.title === at.title && i.note === at.note));
    };
    timer = setTimeout(() => waiting = run(), WAIT_MS);
  }

  function mark(to) {
    const rows = list.querySelectorAll("[role=option]");
    if (!rows.length || to < -1) return;
    marked = to === -1 ? rows.length - 1 : to % rows.length;
    rows.forEach((r, i) => r.ariaSelected = String(i === marked));
    input.setAttribute("aria-activedescendant", rows[marked].id);
    rows[marked].scrollIntoView({block: "nearest"});
  }
  function pick(item) {
    if (!item) return;
    close();
    input.value = "";
    input.blur();
    item.go();
  }

  input.oninput = search;
  input.onfocus = () => { if (input.value.trim() && list.hidden) search(); };
  input.onblur = close;
  input.onkeydown = async e => {
    if (e.key === "Escape") {
      if (list.hidden) input.blur();
      else close();
    } else if (e.key === "ArrowDown") mark(marked + 1);
    else if (e.key === "ArrowUp") mark(marked - 1 < 0 ? -1 : marked - 1);
    else if (e.key === "Enter") {
      if (marked >= 0) return e.preventDefault(), pick(shown[marked]);
      e.preventDefault();
      const id = latest;
      if (!waiting) { await new Promise(done => setTimeout(done, WAIT_MS + 20)); }    // Enter came before the search began
      await waiting;
      if (id === latest) pick(shown[0]);
      return;
    } else return;
    e.preventDefault();
  };
  list.onmousedown = e => e.preventDefault();    // keeps the box focused until the click
  list.onclick = e => { const row = e.target.closest("[role=option]"); if (row) pick(shown[row.dataset.at]); };

  document.addEventListener("keydown", e => {
    const typing = e.target.closest?.("input,select,textarea,[contenteditable]");
    if (!(e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) && !(e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) return;
    e.preventDefault();
    input.focus();
    input.select();
  });
})();
