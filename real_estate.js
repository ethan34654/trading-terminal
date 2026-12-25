// The Alternatives tab: US real estate funds (REITs), one of them up close, the housing market and your own real estate.
// private_investments.js adds listed private equity and your private holdings. Uses the drawing helpers of bonds.js, and $, api, table,
// change, pct, day, money, accountMoney, pie, safe and more from index.html. Nothing is downloaded until the tab is opened.
const alternatives = (() => {
  const panel = $("panel-alternatives");
  panel.insertAdjacentHTML("beforeend", `<style>
    #panel-alternatives [hidden]{display:none}
    #panel-alternatives .dim,#panel-alternatives td small{color:var(--dim)}
    #panel-alternatives td small{display:block}
    #panel-alternatives .facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
    #panel-alternatives .wide{overflow-x:auto}
    #panel-alternatives [role=status]{min-height:20px;margin:8px 0;color:var(--dim)}
    #panel-alternatives .link{text-align:left}
    .altPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:8px 32px}.altPair>div{min-width:0}
    #homeOut .altPair{grid-template-columns:repeat(2,minmax(0,1fr))}@media (max-width:800px){#homeOut .altPair{grid-template-columns:minmax(0,1fr)}}
    #reitYears{height:330px}#panel-alternatives .pie{gap:16px 28px;margin-top:8px}#panel-alternatives .pie svg{width:190px}#panel-alternatives .pie ul{column-gap:20px}#panel-alternatives .pie li{padding:6px 4px}
    .altPlot{position:relative;height:230px;touch-action:pan-y}.altPlot svg{display:block;width:100%;height:100%;overflow:visible}
    .altPlot text{fill:var(--dim);font-size:12px}.altPlot .grid{stroke:var(--grid)}.altPlot .zero{stroke:var(--edge)}
    .altLine{height:230px}
    .altBar{display:grid;grid-template-columns:minmax(50px,1fr) 58px;gap:8px;align-items:center}
    .altBar>i{position:relative;height:12px}.altBar>i>i{position:absolute;top:0;height:100%}#reitKinds td>.barLines{right:72px}#reitKinds th .barScale{margin-right:66px}
    .altMeter{display:inline-block;width:56px;height:6px;margin-right:8px;border-radius:3px;background:var(--edge);vertical-align:middle;overflow:hidden}.altMeter i{display:block;height:100%;background:#338ced}
    #reitKinds{min-width:860px}#reitKinds th:nth-child(4),#reitKinds td:nth-child(4){width:24%}
    #reitTable{min-width:940px}#reitTable tr.shown td:first-child{box-shadow:inset 3px 0 var(--act)}
    #reitTable td:first-child{max-width:270px}#reitTable td:first-child small{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #reitTable td:nth-child(n+2){white-space:nowrap}
    #reitTable .mark{color:var(--act)}
    #reitSteps td:last-child{width:34%}
  </style>`);
  // Runs work when the tab is open: the first time, after a problem, and again once it is older than fresh milliseconds
  const jobs = [];
  function whenOpen(message, work, fresh = 30 * 60 * 1000) {
    let at = 0, busy = null;
    const run = () => {
      if (busy || !panel.classList.contains("open") || Date.now() - at < fresh - 30 * 1000) return busy;    // the page's refresh doesn't come to the second
      return busy = work().then(() => at = Date.now(), e => message.textContent = `Couldn't load this at ${clock()}: ${e.message}`).finally(() => busy = null);
    };
    jobs.push(run);
    setTimeout(run);
    return async () => { await busy; at = 0; return run(); };
  }
  const runAll = () => jobs.forEach(run => run());
  addEventListener("hashchange", runAll);
  document.addEventListener("autorefresh", runAll);

  function section(html) {
    const made = document.createElement("section");
    made.innerHTML = html;
    panel.append(made);
    return made;
  }
  const tile = (name, value, about = "") => `<div>${name}<b>${value}</b>${about}</div>`;
  const times = (v, digits = 1) => v == null ? "n/a" : `${fixed(v, digits)}×`;
  const big = (n, currency = "USD") => n == null ? "n/a" : inCurrency(n, currency, 0).replace(/[\d,.]+/, Math.abs(n).toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 1, minimumFractionDigits: 1}));
  // A bar that goes left or right from the zero line, for a cell. The grid is that of its column
  const bar = (v, {at, lines}) => {
    if (v == null) return `${lines}<span>n/a</span>`;
    const zero = at(0), long = Math.abs(at(v) - zero);
    return `${lines}<div class="altBar"><i><i style="left:${v < 0 ? zero - long : zero}%;width:${long}%;background:var(--${v < 0 ? "down" : "up"})"></i></i>${change(v)}</div>`;
  };
  // What a number is and how it was worked out, in a list. method: the app's, {key: {name, how, source}}
  const howTo = method => `<ul>${Object.values(method).map(m => `<li><b>${safe(m.name)}:</b> ${safe(m.how)}.${m.source ? ` From ${safe(m.source)}${m.kind === "estimate" ? ", an estimate of this app" : ""}.` : ""}</li>`).join("")}</ul>`;
  return {panel, whenOpen, section, tile, times, big, bar, howTo};
})();

// ------------------------------------------------------------------ REITs
(() => {
  const {whenOpen, section, tile, times, big, bar, howTo} = alternatives;
  const {BLUE, ORANGE, plot, frame, column, near, names, keyOf} = bonds;
  const LENDERS = "Mortgage lenders";
  section(`
    <div class="row listHead"><h2>REITs at a glance</h2><button type="button" id="reitRefresh" class="plain">Refresh</button></div>
    <p class="dim">Real estate investment trusts own buildings and pay out most of what they earn. These are the ones listed in the US that are worth more than $1 billion.</p>
    <div id="reitMsg" role="status">Loading over 100 REITs. The first time takes about 10 seconds…</div>
    <div id="reitTop" class="facts"></div>
    <div class="wide"><table id="reitKinds"></table></div>
    <div class="note"><p>Price changes of a kind are averages by market value, without dividends. The other columns are the middle REIT of its kind.</p>
      <p>Profit says little about a REIT, because it counts a yearly loss in value that buildings rarely have. Funds from operations (FFO) add that back, so price to FFO is what P/E is for other companies. Property yield is what all of its buildings earn compared with what they cost at today's share price, so it can be put next to the interest on a government bond.</p><div id="reitHow"></div></div>`);
  section(`
    <h2>Find a REIT</h2>
    <form class="row"><div class="picks" id="reitPicks" role="group" aria-label="Kind of property"></div><label>Order by<select id="reitSort"><option value="cap">Market value</option><option value="yield">Highest dividend yield</option><option value="p_ffo">Lowest price to FFO</option>
      <option value="property_yield">Highest property yield</option><option value="debt_part">Least debt</option><option value="payout">Smallest part paid out</option><option value="year">Best year</option><option value="growth">Fastest FFO growth</option></select></label></form>
    <div class="scroll" tabindex="0" role="region" aria-label="REITs" style="max-height:480px;margin-top:10px"><table id="reitTable"><tr><td class="loading">Loading…</td></tr></table></div>
    <p class="note">FFO is an estimate of this app from the past four reported quarters, because no free source collects what companies publish. A <b>~</b> means that it is less sure: much of the property is in joint ventures, whose depreciation isn't in the statements, or another way to work it out gives a quite different number. Mortgage lenders own loans instead of buildings, so they have a price to book value in its place.</p>`);
  section(`
    <h2>One REIT up close</h2>
    <form id="reitForm" class="row"><label>REIT or ticker<input id="reitSymbol" data-for="reit" data-ticker data-example required placeholder="e.g. WELL"></label><button>Show REIT</button></form>
    <div id="reitOneMsg" role="status">Click a name in the table above, or type any REIT, such as O or REI-UN.TO.</div>
    <div id="reitOne" hidden>
      <div id="reitName" style="font-size:16px;margin:6px 0"></div>
      <div id="reitFacts" class="facts"></div>
      <div class="altPair" id="reitDetail">
        <div><h3>FFO and dividends per share</h3><div class="key">${keyOf([["Estimated FFO", BLUE, "block"], ["Dividends", ORANGE, "block"]])}</div><div class="altPlot" id="reitYears"></div><div class="read"></div></div>
        <div><h3>From profit to FFO, past four quarters</h3><div class="wide"><table id="reitSteps"></table></div>
          <h3>Next to others of its kind</h3><div class="wide"><table id="reitPeers"></table></div></div>
      </div>
      <p id="reitWhy" class="dim" hidden></p>
      <div class="row" style="margin-top:12px"><button type="button" class="plain" id="reitChart">Open its chart</button><button type="button" class="plain" id="reitDividends">See its dividend history</button><button type="button" class="plain" id="reitDebt">See its debt and statements</button></div>
      <p class="note" id="reitDays"></p>
      <p class="note">Dividends are those of a calendar year, by the day a new buyer no longer gets them, so a year can have 11 or 13 monthly ones. The FFO of a year uses the average number of shares of that year, and the latest FFO uses the shares there are today.</p>
    </div>`);

  let data = null, one = null, chosen = setup.read("reitKind", ""), request = 0;
  const years = plot($("reitYears"), "Estimated FFO and dividends per share by year");
  const shown = r => r.kind === LENDERS ? (r.book == null ? "n/a" : `${times(r.book)}<small>price to book</small>`) : r.p_ffo == null ? "n/a" : `${r.doubt ? `<span class="mark" title="${r.doubt === "joint" ? "Much is in joint ventures, so FFO is probably higher and this lower" : "Another way to work it out gives a quite different number"}">~</span> ` : ""}${times(r.p_ffo)}`;

  function draw() {
    const m = data.middle, lead = data.fund && data.stocks ? data.fund.change - data.stocks.change : null;
    $("reitTop").innerHTML = [
      ...(data.fund ? [tile("All US REITs, past year", change(data.fund.change), lead == null ? "With dividends (VNQ)" : `With dividends. ${fixed(Math.abs(lead) * 100, 1)} points ${lead < 0 ? "behind" : "ahead of"} the S&amp;P 500`)] : []),
      tile("Dividend yield", pct(m.yield), "Middle of those that own buildings"), tile("Price to FFO", times(m.p_ffo), "Estimated, middle REIT"),
      tile("Property yield", pct(m.property_yield), data.bond && m.property_yield != null ? `${fixed(Math.abs(m.property_yield - data.bond.rate) * 100, 1)} points ${m.property_yield < data.bond.rate ? "below" : "above"} the 10-year bond` : "Estimated, middle REIT"),
      tile("Debt", pct(m.debt_part, 0), "Of what the whole company is worth")].join("");
    const all = data.kinds.map(k => k.year).filter(v => v != null), grid = barGrid(Math.min(0, ...all), Math.max(0, ...all), signedTick);
    table($("reitKinds"), ["What they own", "Market value", "This year", `Past year${grid.scale}`, "Dividend yield", "Price to FFO", "Property yield", "Debt", "Paid out"], data.kinds.map(k => `<tr><td><button type="button" class="link" data-kind-name="${k.kind}" title="Show only these below">${k.kind}</button><small>${k.count} REITs</small></td>
      <td>${big(k.cap)}</td><td>${change(k.ytd)}</td><td>${bar(k.year, grid)}</td><td>${pct(k.yield)}</td><td>${k.kind === LENDERS ? shown(k) : times(k.p_ffo)}</td><td>${pct(k.property_yield)}</td><td>${pct(k.debt_part, 0)}</td><td>${pct(k.payout, 0)}</td></tr>`));
    $("reitHow").innerHTML = howTo(data.method);
    if (!data.kinds.some(k => k.kind === chosen)) chosen = "";
    $("reitPicks").innerHTML = ["", ...data.kinds.map(k => k.kind)].map(k => `<button type="button" data-pick="${k}">${k || `All ${data.rows.length}`}</button>`).join("");
    $("reitMsg").textContent = `Prices from ${when(data.at)}, and figures from the latest reports. Price changes are up to the last close.` + (data.missing.length ? ` Yahoo has no statements for ${data.missing.join(", ")} yet.` : "");
    drawTable();
  }

  const UP_FIRST = ["p_ffo", "debt_part", "payout"];
  function drawTable() {
    const by = $("reitSort").value, up = UP_FIRST.includes(by) ? 1 : -1;
    const rows = data.rows.filter(r => !chosen || r.kind === chosen).sort((a, b) => (a[by] == null) - (b[by] == null) || up * (a[by] - b[by]));
    $("reitPicks").querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.dataset.pick === chosen));
    table($("reitTable"), ["REIT", "Price", "Market value", "This year", "Past year", "Dividend yield", "Price to FFO", "Paid out", "Property yield", "Debt", "FFO growth"], rows.map(r => `<tr class="${one?.symbol === r.symbol ? "shown" : ""}"><td><button type="button" class="link" data-one="${r.symbol}" title="See it up close">${r.symbol}</button><small title="${safe(r.name)}">${safe(r.name)}</small></td>
      <td>${money(r.price)}</td><td>${big(r.cap)}</td><td>${change(r.ytd)}</td><td>${change(r.year)}</td><td>${pct(r.yield)}</td><td>${shown(r)}</td><td>${pct(r.payout, 0)}</td><td>${pct(r.property_yield)}</td>
      <td>${r.debt_part == null ? "n/a" : `<span class="altMeter"><i style="width:${Math.min(1, Math.max(0, r.debt_part)) * 100}%"></i></span>${pct(r.debt_part, 0)}`}</td><td>${change(r.growth)}</td></tr>`), "No REITs of this kind.");
  }

  function drawOne() {
    const r = one, kind = data?.kinds.find(k => k.kind === r.kind), lender = r.kind === LENDERS, own = v => money(v, r.currency);
    $("reitName").innerHTML = `<b>${safe(r.name)}</b> <span class="dim">${r.symbol}, ${safe(r.kind.toLowerCase())}</span>`;
    $("reitFacts").innerHTML = [tile("Price", own(r.price), `Worth ${big(r.cap, r.currency)}`), tile("Dividend yield", pct(r.yield), r.dividend ? `${own(r.dividend)} a year` : "No dividend rate at Yahoo"),
      ...(lender || !r.comparable ? [tile("Price to book", times(r.book, 2), "Below 1 is less than its books say")] : [tile("Price to FFO", shown(r), r.ffo == null ? "" : `${own(r.ffo)} of FFO per share`), tile("Paid out", pct(r.payout, 0), "Dividends as a part of FFO"),
        tile("Property yield", pct(r.property_yield), "Earnings against the whole company"), tile("Debt", pct(r.debt_part, 0), r.cover == null ? "Of the whole company" : `Earns its interest ${times(r.cover)}`)])].join("");
    $("reitDetail").hidden = !r.steps;
    $("reitWhy").hidden = !r.why && !r.doubt;
    $("reitWhy").textContent = [r.why && `No FFO: ${sentence(r.why)}`, r.doubt === "joint" && "A good part of its property is in joint ventures. Their depreciation isn't in the statements, so its real FFO is probably higher than this.",
      r.doubt === "apart" && "Take this FFO with care: earnings minus interest, which should be close to it, gives a quite different number."].filter(Boolean).join(" ");
    $("reitDays").textContent = [r.until && `FFO is for the four quarters up to ${day(r.until)}`, r.balance_day && `debt is that of ${day(r.balance_day)}`].filter(Boolean).join(", and ") + (r.until || r.balance_day ? ". Source: Yahoo Finance." : "Source: Yahoo Finance.");
    if (!r.steps) return;
    const grid = barGrid(0, Math.max(...r.steps.map(s => Math.abs(s[1]))), v => big(v));
    table($("reitSteps"), ["Step", "Amount", grid.head], r.steps.map(([name, v], i) => `<tr><td>${i === 3 ? `<b>${name}</b>` : name}</td><td>${v > 0 && i && i < 3 ? "+" : ""}${big(v)}</td><td>${grid.lines}<div style="height:12px;width:${grid.at(Math.abs(v))}%;min-width:${v ? 2 : 0}px;border-radius:0 3px 3px 0;background:${i === 3 ? BLUE : v < 0 ? "var(--down)" : "var(--edge)"}"></div></td></tr>`));
    graphs.add($("reitSteps").closest(".wide"), () => ({title: `${r.symbol}: from profit to funds from operations`, symbols: [r.symbol], about: [["Period", `Four quarters up to ${day(r.until)}`]], y: "Step", x: `Amount, ${r.currency}`, chart: "bar", source: "Yahoo Finance. FFO is an estimate of this app",
      columns: [["Step", "text"], ["Amount", "number"]], rows: () => r.steps}));
    const against = [["Price to FFO", "p_ffo", v => times(v)], ["Dividend yield", "yield", v => pct(v)], ["Property yield", "property_yield", v => pct(v)], ["Debt", "debt_part", v => pct(v, 0)], ["FFO growth, latest year", "growth", v => pct(v)]];
    table($("reitPeers"), ["", r.symbol, kind ? `Middle of ${kind.count}` : "Middle"], against.map(([name, key, write]) => `<tr><td>${name}</td><td>${write(r[key])}</td><td>${kind ? write(kind[key]) : "n/a"}</td></tr>`));
    const now = {end: r.until, ffo: r.ffo, paid: r.dividend, now: true}, rows = [...r.years.filter(y => y.ffo != null), now], label = y => y.now ? "Now" : y.end.slice(0, 4);
    let place = null;
    years.idle = "Now is the past four quarters and a year of dividends at the current rate.";
    years.draw = (W, H) => {
      const values = rows.flatMap(y => [y.ffo, y.paid || 0]), f = frame(W, H, [Math.min(0, ...values) * 1.1, Math.max(...values) * 1.08], v => own(v));
      place = i => f.across((i + 0.5) / rows.length);
      const wide = Math.min(30, W / rows.length / 4);
      return names(rows.map((y, i) => [place(i), label(y)]), H) + f.grid + rows.map((y, i) => column(place(i) - wide - 1, wide, f.up(0), f.up(y.ffo), BLUE) + (y.paid ? column(place(i) + 1, wide, f.up(0), f.up(y.paid), ORANGE) : "")).join("");
    };
    years.point = x => { const y = rows[near(rows.map((_, i) => place(i)), x)]; return `${label(y)}: FFO ${own(y.ffo)}${y.paid ? `, dividends ${own(y.paid)}, which is ${y.ffo > 0 ? pct(y.paid / y.ffo, 0) : "n/a"} of it` : ""}`; };
    years.again();
    graphs.add($("reitYears"), () => ({title: `${r.symbol}: funds from operations and dividends per share`, symbols: [r.symbol], y: `Per share, ${r.currency}`, x: "Fiscal year", chart: "column", source: "Yahoo Finance. FFO is an estimate of this app",
      columns: [["Year", "text"], ["Estimated FFO per share", "price"], ["Dividends per share", "price"]], rows: () => rows.map(y => [y.now ? "Past four quarters" : y.end.slice(0, 4), y.ffo, y.paid])}));
  }

  async function open(symbol, scroll) {
    const id = ++request;
    $("reitSymbol").value = symbol;
    $("reitOneMsg").textContent = "Loading…";
    if (scroll) bringUp($("reitForm").closest("section"), {behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
    try {
      const found = await api(`/api/reits/${encodeURIComponent(symbol)}`);
      if (id !== request) return;
      one = found;
      $("reitOneMsg").textContent = "";
      $("reitOne").hidden = false;
      drawOne();
      if (data) drawTable();
    } catch (e) {
      if (id !== request) return;
      $("reitOneMsg").textContent = e.message;
      $("reitOne").hidden = true;
    }
  }
  $("reitForm").onsubmit = e => { e.preventDefault(); open($("reitSymbol").value); };
  $("reitTable").onclick = e => { if (e.target.dataset.one) open(e.target.dataset.one, true); };
  $("reitPicks").onclick = e => { if (e.target.dataset.pick !== undefined) chosen = e.target.dataset.pick, setup.keep("reitKind", chosen), drawTable(); };
  $("reitKinds").onclick = e => {
    if (!e.target.dataset.kindName) return;
    chosen = e.target.dataset.kindName;
    setup.keep("reitKind", chosen);
    drawTable();
    bringUp($("reitPicks").closest("section"), {behavior: "smooth"});
  };
  setup.boxes("reitSort");
  $("reitSort").onchange = () => { if (data) drawTable(); };
  $("reitSort").form.onsubmit = e => e.preventDefault();
  $("reitChart").onclick = () => openChart(one.symbol);
  // The other sections have a form with one ticker box, so this fills it in and sends it
  const send = (box, tab) => {
    goToTab(tab);
    $(box).value = one.symbol;
    $(box).form.requestSubmit();
    bringUp($(box).closest("section"));
  };
  $("reitDividends").onclick = () => send("dcSymbol", "research");
  $("reitDebt").onclick = () => send("coSymbol", "research");
  const again = whenOpen($("reitMsg"), async () => {
    data = await api("/api/reits");
    draw();
    if (one) drawOne();
  }, 15 * 60 * 1000);
  $("reitRefresh").onclick = async () => {
    $("reitRefresh").disabled = true;
    await again();
    $("reitRefresh").disabled = false;
  };
})();

// ------------------------------------------------------------------ the housing market
(() => {
  const {whenOpen, section, tile} = alternatives;
  const {BLUE, ORANGE, keyOf, timeline} = bonds;
  const chart = (id, title, key) => `<div><h3>${title}</h3><div class="key">${keyOf(key)}</div><div class="altLine" id="${id}"></div><div class="read"></div></div>`;
  section(`
    <h2>Homes and commercial property</h2>
    <p>House prices, mortgage rates and the state of rental and commercial property, over up to 20 years.</p>
    <div id="homeMsg" role="status">Loading the figures from FRED…</div>
    <div id="homeOut" hidden><div class="facts" id="homeFacts"></div><div class="row"><label class="dim">All four graphs show <select id="homeSpan"></select></label></div><div class="altPair" id="homeCharts">
      ${chart("homePrices", "House prices after inflation", [["US", BLUE], ["Canada", ORANGE]])}
      ${chart("homeRates", "What borrowing costs in the US", [["30-year mortgage", ORANGE], ["10-year government bond", BLUE]])}
      ${chart("homeShops", "US commercial property prices, change in a year", [["Offices, shops, warehouses and apartments", BLUE]])}
      ${chart("homeStress", "Signs of trouble in the US", [["Empty rental homes", BLUE], ["Late commercial property loans", ORANGE]])}
    </div><p class="note" id="homeSources"></p><p class="note">The monthly payment is worked out for the middle new house at today's 30-year rate, with 20% paid up front, without taxes and insurance. House prices after inflation come out a few months late, and the latest quarters can still be corrected.</p></div>`);
  const per = v => `${fixed(v, 1)}%`, lines = {homePrices: timeline($("homePrices"), "House prices after inflation", v => fixed(v, 0)), homeRates: timeline($("homeRates"), "Mortgage rate and government bond yield", v => `${fixed(v, 2)}%`),
    homeShops: timeline($("homeShops"), "Commercial property prices", per), homeStress: timeline($("homeStress"), "Empty rental homes and late loans", per)};
  let found = null;
  // The figures of each graph. Each has its own range, and the list at the top sets all four. Most figures come out every three months, so those start at a year
  const FIGURES = {homePrices: ["QUSR628BIS", "QCAR628BIS"], homeRates: ["MORTGAGE30US", "DGS10"], homeShops: ["COMREPUSQ159N"], homeStress: ["RRVRUSQ156N", "DRCRELEXFACBS"]};
  timeRanges.together($("homeSpan"), Object.keys(FIGURES), {all: "20 years", usual: setup.read("range housing", "all")});    // range housing: what was remembered while they had one range
  const ranges = Object.fromEntries(Object.keys(FIGURES).map(id => [id, timeRanges.make(id, $(id), {all: "20 years", draw: () => draw()})]));
  whenOpen($("homeMsg"), async () => { found = await api("/api/housing"); draw(); }, 6 * 3600 * 1000);
  function draw() {
    const r = found, s = r.series, rowsOf = Object.fromEntries(Object.entries(FIGURES).flatMap(([id, keys]) => ranges[id].cuts(keys.map(k => s[k]?.rows || []), {every: true}).map((rows, i) => [keys[i], rows]))), month = iso => day(iso, {month: "short", year: "numeric"});
    const points = x => x.before == null ? "" : `${x.now >= x.before ? "+" : "−"}${fixed(Math.abs(x.now - x.before), 2)} points in a year`;
    const line = (key, name, color, scaled) => rowsOf[key]?.length ? [{name, color, rows: scaled ? rowsOf[key].map(([d, v]) => [d, v / rowsOf[key][0][1] * 100]) : rowsOf[key]}] : [];
    const over = id => ranges[id].past && `, ${ranges[id].past}`, start = (rowsOf.QUSR628BIS || rowsOf.QCAR628BIS)?.[0]?.[0], hundred = start ? `${month(start)} = 100` : "Index";
    const from = (...keys) => [...new Set(keys.map(key => s[key]?.source).filter(Boolean))].join(", ");
    $("homeMsg").textContent = r.missing.length ? `FRED didn't send: ${r.missing.join(", ")}. The app asks again in 15 minutes.` : "";
    $("homeFacts").innerHTML = [s.CSUSHPISA && tile("US house prices", change(s.CSUSHPISA.before && s.CSUSHPISA.now / s.CSUSHPISA.before - 1), `In a year, to ${month(s.CSUSHPISA.day)}`),
      s.QCAR628BIS && tile("Canada, after inflation", change(s.QCAR628BIS.before && s.QCAR628BIS.now / s.QCAR628BIS.before - 1), `In a year, to ${month(s.QCAR628BIS.day)}`),
      s.MORTGAGE30US && tile("30-year mortgage, US", `${fixed(s.MORTGAGE30US.now, 2)}%`, points(s.MORTGAGE30US)),
      r.home && tile("Payment on a new house", `${money(r.home.payment).replace(/\.\d+/, "")} a month`, `Middle price ${inCurrency(r.home.price, "USD", 0)}${r.home.before ? `, ${signedPct(r.home.payment / r.home.before - 1)} in a year` : ""}`),
      s.COMREPUSQ159N && tile("Commercial property, US", change(s.COMREPUSQ159N.now / 100), `In a year, to ${month(s.COMREPUSQ159N.day)}`),
      s.DRCRELEXFACBS && tile("Late commercial loans", `${fixed(s.DRCRELEXFACBS.now, 2)}%`, points(s.DRCRELEXFACBS))].filter(Boolean).join("");
    $("homeOut").hidden = false;
    $("homePrices").parentElement.querySelector("h3").textContent = `House prices after inflation, ${hundred}`;
    lines.homePrices([...line("QUSR628BIS", "US", BLUE, true), ...line("QCAR628BIS", "Canada", ORANGE, true)], {title: `House prices after inflation${over("homePrices")}`, y: `Index, ${hundred}`, source: from("QUSR628BIS", "QCAR628BIS")});
    lines.homeRates([...line("MORTGAGE30US", "Mortgage", ORANGE), ...line("DGS10", "Bond", BLUE)], {title: `US 30-year mortgage rate and 10-year government bond${over("homeRates")}`, y: "% a year", kind: "yield", per: 100, source: from("MORTGAGE30US", "DGS10")});
    lines.homeShops(line("COMREPUSQ159N", "", BLUE), {title: `US commercial property prices${over("homeShops")}`, name: "Change in a year", y: "Change in a year, %", kind: "yield", per: 100, source: from("COMREPUSQ159N")});
    lines.homeStress([...line("RRVRUSQ156N", "Empty rentals", BLUE), ...line("DRCRELEXFACBS", "Late loans", ORANGE)], {title: `Empty rental homes and late commercial property loans in the US${over("homeStress")}`, y: "% of homes, % of loans", kind: "yield", per: 100, source: from("RRVRUSQ156N", "DRCRELEXFACBS")});
    $("homeSources").textContent = "Sources: " + Object.values(s).map(x => `${x.name}: ${x.source}, up to ${day(x.day)}`).join(". ") + ".";
  }
})();
