// Fund pages: what an ETF costs and holds, and how much two funds have in common. Uses $, api, money, safe, pct, day,
// pie, newChart, showBubble, addClear, openChart, goToTab and bringUp from index.html. fundPage.open("XIU.TO") opens a fund from anywhere on the page, and
// fundPage.open("SPY", "QQQ") their overlap.
const fundPage = (() => {
  const COLORS = {a: "#338ced", b: "#e76624"};    // the first fund and the second one, in every chart that has both
  // The largest holdings in the ring. Neighbors can be told apart with color blindness too, and the rest is gray
  const RING = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"], REST = "#8ea3b5";
  const TIMES = {"1y": "1 year", "5y": "5 years", "10y": "10 years", max: "All"};
  const section = document.createElement("section");
  section.id = "funds";
  section.innerHTML = `
    <style>
      #funds .dim,#funds small{color:var(--dim)}
      #funds h3{margin:22px 0 6px}
      #fundName{font-size:18px;font-weight:600;margin:12px 0 0}
      #fundStats,#fundBoth{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
      #fundStats b,#fundBoth b{display:block;margin:2px 0;font-size:20px;font-weight:600;color:var(--text)}
      #fundParts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:0 32px}
      #funds .long td:first-child{width:100%}
      #funds .long td{vertical-align:top}
      #funds .long td:not(:first-child),#funds .long th{white-space:nowrap}
      #funds .bar{height:6px;margin-top:5px;background:var(--line);border-radius:0 3px 3px 0}
      #funds .bar i{display:block;height:100%;background:var(--fill);border-radius:0 3px 3px 0}
      @media (max-width:640px){#funds .long th:not(:first-child){white-space:normal}}
      #fundView{margin:8px 0}#fundView[hidden]{display:none}
      #fundCompare{border-top:1px solid var(--line);margin-top:22px}
      #funds{--a:${COLORS.a};--b:${COLORS.b}}
      #funds i.a{background:var(--a)!important}#funds i.b{background:var(--b)!important}
      #funds .pair{margin-top:5px}
      #funds .pair i{display:block;height:7px;border-radius:0 3px 3px 0}
      #funds .pair i+i{margin-top:2px}
      #funds .growth{height:260px;margin:8px 0}
      #funds .grown[hidden]{display:none}
      #funds .grown .key b{margin-left:6px;font-weight:600}
      #fundRing[hidden]{display:none}
      #fundRing{margin-bottom:20px}
      #fundRing li b{overflow-wrap:anywhere}
      #fundCircles{display:flex;flex-wrap:wrap;gap:16px 40px;align-items:center;margin:12px 0}
      #fundCircles svg{display:block;width:min(100%,340px)}
      #fundCircles circle{fill-opacity:.38;stroke-width:1.5}
      #fundCircles .a{fill:var(--a);stroke:var(--a)}#fundCircles .b{fill:var(--b);stroke:var(--b)}
      #fundCircles .spot{fill:transparent}#fundCircles .spot:hover{fill:var(--text);fill-opacity:.12}
      #fundCircles text{fill:var(--text);font-size:13px;text-anchor:middle;pointer-events:none}
      #fundCircles text.much{font-size:20px;font-weight:600}
      #fundCircles ul{flex:1 1 260px;margin:0;padding:0;list-style:none}
      #fundCircles li{display:flex;gap:16px;justify-content:space-between;padding:8px 4px;border-bottom:1px solid var(--line)}
      #fundCircles li:last-child{border:0}#fundCircles li small{display:block}
      #fundCircles li b{font-weight:600;white-space:nowrap}
      #fundSides{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:0 32px}
      #fundScale{display:flex;height:22px;margin:12px 0 6px;overflow:hidden;border-radius:4px;background:var(--line)}
      #fundScale i{background:var(--fill)}
      #fundScale i+i,#funds .key .maybe{background:repeating-linear-gradient(135deg,var(--fill) 0 3px,var(--line) 3px 8px)}
      #funds .key .same{background:var(--fill)}#funds .key .other{background:var(--line)}
      #fundWhy{border-left:3px solid var(--edge);padding-left:12px}
    </style>
    <h2>ETFs and funds</h2>
    <p>What a fund holds and costs, and how much two funds have in common.</p>
    <form id="fundForm" class="row">
      <label>Fund name or ticker<input id="fundSymbol" data-for="fund" data-ticker data-example required placeholder="e.g. XIU.TO or SPY"></label>
      <button>Show fund</button>
    </form>
    <div id="fundMsg" role="status"></div>
    <div id="fundOut" hidden>
      <div id="fundName"></div>
      <div id="fundKind" class="dim"></div>
      <div id="fundStats" data-stats></div>
      <div id="fundNotes"></div>
      <div class="row"><button type="button" class="plain" id="fundChart">Show its price chart</button></div>
      <div id="fundGrown" class="grown"></div>
      <h3 id="fundListTitle"></h3>
      <div id="fundView" class="picks" role="group" aria-label="Which holdings to show"></div>
      <p id="fundListNote" class="dim"></p>
      <div id="fundRing" class="pie"></div>
      <div class="scroll" tabindex="0" role="region" aria-label="What the fund holds"><table id="fundList" class="long"></table></div>
      <div id="fundParts"></div>
      <details id="fundAbout"><summary>What the fund does</summary><p></p></details>
      <div id="fundCompare">
        <h3>Overlap with another fund</h3>
        <p class="dim">Two funds with a high overlap are mostly the same investment, so owning both spreads your risk little.</p>
        <form id="fundOther" class="row">
          <label><span id="fundOtherName">Compare with</span><input id="fundSecond" data-for="fund" data-ticker data-example required placeholder="e.g. QQQ or VFV.TO"></label>
          <button>Compare</button>
        </form>
        <div id="fundOtherMsg" role="status"></div>
        <div id="fundOverlap" hidden></div>
        <div id="fundGrownBoth" class="grown" hidden></div>
      </div>
      <p class="note dim">The fee is taken out of the fund bit by bit, so you never get a bill for it. The overlap adds up, for each company, the smaller of its two parts. If Apple is 8% of one fund and 5% of the other, that is 5% in common. Two share classes of a company count as one, and cash is left out. A bond only counts as the same if it is exactly the same bond. Foreign stocks often have no ticker in these lists and are matched by name, so the overlap of two world funds can be a little higher than shown. Lists come from the fund's own website where the app can read it, and otherwise from Yahoo, which usually has only the ten largest holdings.</p>
    </div>`;
  $("panel-research").append(section);

  const compact = n => n.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 1});
  const fee = n => n == null ? "Not available" : pct(n, n < 0.001 && flat(n, 2) !== n * 100 ? 3 : 2);
  const small = n => n > 0 && n < 0.0001 ? "under 0.01%" : pct(n, 2);
  const list = names => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  const stat = (name, value, about) => `<div>${name}<b>${value}</b><small>${about}</small></div>`;
  const bar = (n, whole) => `<div class="bar"><i style="width:${Math.min(1, n / whole) * 100}%"></i></div>`;
  const opens = /^[A-Z0-9.-]{1,10}$/;    // tickers the chart can show
  let fund = null, latest = 0, latestOther = 0;    // so an older, slower reply can't replace a newer one

  // A holding with its ticker, which opens its chart, or its fund page if it is a fund
  const holding = h => `${opens.test(h.symbol) ? `<button type="button" class="link" data-open="${h.symbol}" ${h.fund ? 'data-fund="1" title="Open this fund"' : 'title="Open this stock"'}>${h.symbol}</button> ` : ""}<span class="dim">${safe(h.name)}</span>`;
  const partList = (title, rows) => !rows.length ? "" : `<div><h3>${title}</h3><table class="long">${rows.map(r => `<tr><td>${safe(r.name)}${bar(r.part, Math.max(...rows.map(x => x.part)))}</td><td>${pct(r.part)}</td></tr>`).join("")}</table></div>`;

  // "Yahoo lists its 10 largest holdings, 44% of the fund."
  const from = l => `${safe(l.source)}${l.date ? `, ${day(l.date)}` : ""}`;

  // Where $1,000 in the fund goes: its largest holdings, and one part for the rest. Left out where it would say nothing:
  // one holding, contracts that add up to more than the fund, or hundreds of holdings that are all tiny
  function drawRing(rows) {
    const top = rows.slice(0, RING.length), known = top.reduce((n, h) => n + h.part, 0), put = money(1000, fund.currency).replace(".00", "");
    $("fundRing").hidden = fund.bets || rows.length < 2 || known < 0.05 || known > 1.005 || top.some(h => h.part < 0);
    if ($("fundRing").hidden) return;
    const parts = top.map((h, i) => ({...(opens.test(h.symbol) ? {symbol: h.symbol} : {name: safe(h.name)}), value: h.part, color: RING[i]}));
    if (known < 0.995) parts.push({name: "Everything else", value: 1 - known, color: REST, last: true});
    pie($("fundRing"), parts, `Where ${put} in ${fund.symbol} goes`, n => money(1000 * n, fund.currency), {title: `Largest holdings of ${fund.symbol}`, symbols: [fund.symbol], account: false, y: "Part of the fund", chart: "pie", source: fund.listed?.source,
      about: fund.listed?.date ? [["Holdings of", day(fund.listed.date)]] : [], columns: [["Holding", "text"], ["Part of the fund", "yield"], ["Part of the whole", "yield"]]});
    $("fundRing").querySelector("svg").insertAdjacentHTML("beforeend", `<text x="21" y="20.5" text-anchor="middle" font-size="3.4" font-weight="600" fill="var(--text)">${put}</text><text x="21" y="24.5" text-anchor="middle" font-size="2.6" fill="var(--dim)">in the fund</text>`);
    $("fundRing").onclick = e => {
      const h = top.find(h => h.symbol === e.target.dataset.show);
      if (h) h.fund ? open(h.symbol) : openChart(h.symbol);
    };
  }

  // The returns of one fund, or of two that start together, over a time that you pick
  function growth(box, title) {
    box.innerHTML = `<h3>${title}</h3><div class="picks" role="group" aria-label="How far back"></div><div class="body"><div class="growth"></div><div class="read"></div><div class="key"></div><p class="dim"></p></div><p class="dim" role="status"></p>`;
    const [body, place, read, key, says, message] = [".body", ".growth", ".read", ".key", ".body p", "[role=status]"].map(x => box.querySelector(x));
    let chart, lines, drawn, shown = [], period = setup.read("fundReturns", "5y", Object.keys(TIMES)), latest = 0;
    const idle = "Point at the chart to see a day's returns.";
    const mark = i => `<i class="${"ab"[i]}"></i>`;
    function make() {
      chart = newChart(place, {label: title, axis: n => `${n > 0 ? "+" : ""}${fixed(n, Math.abs(n) < 10 ? 1 : 0)}%`});
      lines = Object.values(COLORS).map(color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false}));
      lines[0].createPriceLine({price: 0, color: "#8ea3b5", lineWidth: 1, lineStyle: 0, axisLabelVisible: false, title: ""});
      chart.subscribeCrosshairMove(e => {
        const at = drawn ? drawn.times.indexOf(e.time) : -1;
        read.innerHTML = at < 0 ? idle : `${day(e.time)}: ${shown.map(f => `${f.symbol} ${change(drawn.lines[f.symbol][at])}`).join(", ")}`;
      });
    }
    async function load() {
      const id = ++latest, funds = shown;
      box.querySelector(".picks").replaceChildren(...Object.entries(TIMES).map(([value, name]) =>
        Object.assign(document.createElement("button"), {type: "button", textContent: name, ariaPressed: value === period, onclick: () => { period = value; setup.keep("fundReturns", value); load(); }})));
      message.textContent = "Loading…";
      try {
        const r = await api(`/api/compare-chart?period=${period}&symbols=${funds.map(f => encodeURIComponent(f.symbol)).join(",")}`);
        if (id !== latest) return;
        if (r.missing.length) throw new Error(`Yahoo has no prices for ${list(r.missing)} right now`);
        drawn = r;
        body.hidden = false;    // first, because the chart needs its width
        if (!chart) make();
        lines.forEach((line, i) => line.setData(funds[i] ? r.lines[funds[i].symbol].map((v, d) => ({time: r.times[d], value: v * 100})) : []));
        chart.timeScale().fitContent();
        graphs.add(place, () => graphs.lines({title: `Return of ${funds.map(f => f.symbol).join(" and ")}, ${TIMES[period]}`, symbols: funds.map(f => f.symbol), y: "Return since the start, with dividends, %", kind: "yield", source: "Yahoo Finance"}, funds.map(f => ({name: f.symbol, points: graphs.zip(r.times, r.lines[f.symbol])}))));
        read.textContent = idle;
        key.innerHTML = funds.map((f, i) => `<span>${mark(i)}${f.symbol}<b>${change(r.rows[f.symbol].return)}</b>${r.rows[f.symbol].per_year == null ? "" : `, ${change(r.rows[f.symbol].per_year)} a year`}. Biggest drop ${pct(r.rows[f.symbol].drop, 0)}</span>`).join("");
        const young = Object.entries(r.since);
        says.textContent = `From ${day(r.times[0])}, with dividends.` + (young.length ? ` ${young.map(([s, from]) => `${s} only has prices since ${from}`).join(", ")}.` : "") +
          (new Set(funds.map(f => f.currency)).size > 1 ? ` Each fund is in its own currency, so part of the difference is the exchange rate.` : "");
        message.textContent = "";
      } catch (error) {
        if (id !== latest) return;
        body.hidden = true;
        message.textContent = `Couldn't draw the returns: ${error.message}`;
      }
    }
    body.hidden = true;
    return {
      show(...funds) { shown = funds; box.hidden = false; body.hidden = true; load(); },
      again: load,
      hide() { latest++; box.hidden = true; }};
  }
  const grown = growth($("fundGrown"), "How it has done"), grownBoth = growth($("fundGrownBoth"), "How both have done");

  function drawList(view) {
    const inside = view === "inside", rows = inside ? fund.companies : fund.holdings, count = inside ? fund.company_count : fund.count, l = fund.listed;
    $("fundListTitle").textContent = "What it holds";
    $("fundView").hidden = !fund.companies.length;
    $("fundView").replaceChildren(...[["own", "Its own holdings"], ["inside", "Companies inside its funds"]].map(([key, name]) =>
      Object.assign(document.createElement("button"), {type: "button", textContent: name, ariaPressed: key === view, onclick: () => drawList(key)})));
    const shown = rows.length < count ? ` The table shows the ${rows.length} largest.` : "";
    $("fundListNote").innerHTML = !l ? "The app couldn't get a list of its holdings right now." : !rows.length ? "No free source lists what it holds. That is normal for funds that own gold, currencies or contracts instead of shares."
      : inside ? `${fund.through.complete ? `All ${count.toLocaleString("en-US")} companies and bonds in the funds it holds.` : `The ${count.toLocaleString("en-US")} companies that are known, ${pct(fund.through.known, 0)} of the fund. For some of its funds, only the largest holdings are free.`}${shown}`
      : l.complete ? `All ${count.toLocaleString("en-US")} holdings. Source: ${from(l)}.${shown}`
      : `The ${count} holding${count === 1 ? "" : "s"} that Yahoo lists, ${pct(l.known, 0)} of the fund. The rest isn't in a free source that the app can read.`;
    drawRing(rows);
    $("fundList").closest(".scroll").hidden = !rows.length;
    $("fundList").innerHTML = `<tr><th>Holding</th><th>Part of the fund</th></tr>` + rows.map(h => `<tr><td>${holding(h)}${bar(h.part, rows[0].part)}</td><td>${small(h.part)}</td></tr>`).join("");
  }

  function draw(r, first = true) {
    fund = r;
    const cost = r.fee == null ? "" : `${money(10000 * r.fee, r.currency)} a year on ${money(10000, r.currency).replace(".00", "")}`;
    $("fundName").textContent = `${r.name} (${r.symbol})`;
    $("fundKind").textContent = r.kind;
    $("fundStats").innerHTML = stat("Yearly fee", fee(r.fee), cost || "Yahoo has no figure for it") +
      stat("Money in the fund", r.size == null ? "Not available" : `${currencySign(r.currency)}${compact(r.size)}`, r.started ? `Started ${day(r.started, {month: "short", year: "numeric"})}` : "") +
      stat("Income paid out", r.yield == null ? "Not available" : pct(r.yield), "Past 12 months, as part of its price") +
      stat("Holdings", r.listed?.complete ? r.count.toLocaleString("en-US") : r.count ? `${r.count} known` : "Not available", r.top_ten == null || r.count <= 10 ? "" : `The 10 largest are ${pct(r.top_ten, 0)} of it`) +
      (r.turnover ? stat("Turnover", pct(r.turnover, 0), "Part of its holdings it replaced in a year") : "");
    $("fundNotes").innerHTML = r.bets ? `<p id="fundWhy">This fund multiplies or reverses the daily moves of its market with contracts, so its list of holdings says little about how it behaves.</p>` : "";
    drawList(r.companies.length && r.through.known > 0.5 && r.count === 1 ? "inside" : "own");
    graphs.add($("fundParts"), () => r.assets.length + r.sectors.length + r.ratings.length ? {title: `What is in ${r.symbol}`, symbols: [r.symbol], y: "Part of the fund, %", chart: "bar", plot: [2], source: "Yahoo Finance",
      columns: [["Part", "text"], ["Group", "text"], ["Of the fund", "yield"]], rows: () => [["Stocks and bonds", r.assets], ["Sectors", r.sectors], ["Credit ratings of its bonds", r.ratings]].flatMap(([group, rows]) => rows.map(x => [x.name, group, x.part]))} : null);
    $("fundParts").innerHTML = partList("Stocks and bonds", r.assets.length > 1 ? r.assets : []) + partList("Sectors", r.sectors) + partList("Credit ratings of its bonds", r.ratings);
    $("fundAbout").hidden = !r.about;
    $("fundAbout").open = false;
    $("fundAbout").querySelector("p").textContent = r.about;
    $("fundOtherName").textContent = `Compare ${r.symbol} with`;
    $("fundOut").hidden = false;
    if (first) grown.show(r);
  }

  function sourceNote(r) {
    const open = [r.a, r.b].filter(f => !f.complete);
    if (!open.length) return "";
    const known = open.map(f => `${pct(f.known, 0)} of ${f.symbol}`);
    return `<p id="fundWhy"><b>Why "at least":</b> free sources list only the largest holdings of ${list(open.map(f => f.symbol))}, which is ${list(known)}. What is in the rest can only add to the overlap${r.high < 0.995 ? `, up to ${pct(r.high, 0)} at most` : ""}.</p>`;
  }

  const onlyIn = (f, rows) => !rows.length ? "" : `<div><h3>Only in ${f.symbol}</h3><table class="long">${rows.map(h => `<tr><td>${holding(h)}</td><td>${small(h.part)}</td></tr>`).join("")}</table></div>`;

  // How far apart two circles of radius 1 are when this part of each lies in the other
  function apart(part) {
    let near = 0, far = 2;
    for (let i = 0; i < 40; i++) {
      const d = (near + far) / 2, inBoth = (2 * Math.acos(d / 2) - d / 2 * Math.sqrt(4 - d * d)) / Math.PI;
      if (inBoth > part) near = d; else far = d;
    }
    return near;
  }

  // Two equal circles, one for each fund, that cover each other as much as the funds do
  function circles(r, exact) {
    const {a, b} = r, R = 78, same = r.low > 0.995, none = r.low < 0.0005;
    const d = same ? 0 : none ? 2 * R + 8 : apart(r.low) * R, left = 170 - d / 2, right = 170 + d / 2, y = 108;
    const half = Math.sqrt(Math.max(0, R * R - d * d / 4)), part = pct(r.low, 0), rest = pct(1 - r.low, 0), least = exact ? "" : "At least ", most = exact ? "" : "At most ";
    const large = rows => rows.filter(h => (h.part ?? h.both) >= 0.001), names = rows => large(rows).slice(0, 3).map(h => safe(h.name)).join(", ");
    const both = same || none ? "" : `<path class="spot" data-at="both" d="M170 ${y - half}A${R} ${R} 0 0 1 170 ${y + half}A${R} ${R} 0 0 1 170 ${y - half}Z"/>`;
    const text = (x, at, says, much) => `<text x="${x}" y="${at}" ${much ? 'class="much"' : ""}>${says}</text>`;
    const box = $("fundCircles");
    box.innerHTML = `<svg viewBox="0 0 340 192" role="img" aria-label="${least}${part} of ${a.symbol} and of ${b.symbol} is the same. The list next to it has the numbers.">
        <circle class="a" cx="${left}" cy="${y}" r="${R}"/><circle class="b" cx="${right}" cy="${y}" r="${R}"/>
        ${same ? `<circle class="spot" data-at="both" cx="170" cy="${y}" r="${R}"/>` : `<circle class="spot" data-at="a" cx="${left}" cy="${y}" r="${R}"/><circle class="spot" data-at="b" cx="${right}" cy="${y}" r="${R}"/>`}${both}
        ${same ? text(170, 20, `${a.symbol} and ${b.symbol}`) : text(left - R / 2, 20, a.symbol) + text(right + R / 2, 20, b.symbol)}
        ${2 * R - d > 56 ? text(170, y + 7, part, true) : ""}
      </svg>
      <ul><li><span>In common${large(r.shared).length ? `<small>Mostly ${names(r.shared)}</small>` : ""}</span><b>${least}${part}</b></li>
        ${same ? "" : [[a, r.only_a, b], [b, r.only_b, a]].map(([f, only, other]) => `<li><span>The rest of ${f.symbol}${a.complete && b.complete && large(only).length ? `<small>Not in ${other.symbol}: ${names(only)}</small>` : ""}</span><b>${most}${rest}</b></li>`).join("")}</ul>`;
    graphs.add(box, () => ({title: `Overlap of ${a.symbol} and ${b.symbol}`, symbols: [a.symbol, b.symbol], about: [["In common", `${least}${part} of each fund`], ["Companies in both", String(r.shared_count)], ["Lists", exact ? "All holdings of both" : "Only the holdings that free sources list, so the overlap can be larger"]], y: "Holding", x: "Part of the fund, %", chart: "bar",
      source: [...new Set([...a.lists, ...b.lists].map(l => l.source))].join(", "), plot: [1, 2], columns: [["Holding", "text"], [`Part of ${a.symbol}`, "yield"], [`Part of ${b.symbol}`, "yield"], ["In common", "yield"], ["Ticker", "text"]],
      rows: () => [...r.shared.map(h => [h.name, h.a, h.b, Math.min(h.a, h.b), h.symbol]), ...r.only_a.map(h => [h.name, h.part, null, null, h.symbol]), ...r.only_b.map(h => [h.name, null, h.part, null, h.symbol])]}));
    box.onmouseover = e => {
      const at = e.target.dataset?.at;
      if (!at) return;
      const place = box.querySelector("svg").getBoundingClientRect(), scale = place.width / 340;
      const x = at === "both" ? 170 : at === "a" ? left - (R - Math.max(0, R - d / 2)) / 2 : right + (R - Math.max(0, R - d / 2)) / 2;
      showBubble(at === "both" ? `<b>In common</b><span>${least}${part}</span>` : `<b>The rest of ${(at === "a" ? a : b).symbol}</b><span>${most}${rest}</span>`, place.left + x * scale, place.top + y * scale, "big");
    };
    box.onmouseout = e => { if (e.target.dataset?.at) hideBubble(); };
  }

  const pair = (h, whole) => `<div class="pair"><i class="a" style="width:${h.a / whole * 100}%"></i><i class="b" style="width:${h.b / whole * 100}%"></i></div>`;
  const pairKey = (a, b) => `<div class="key"><span><i class="block a"></i>${a.symbol}</span><span><i class="block b"></i>${b.symbol}</span></div>`;
  const sides = (title, rows, a, b) => {
    const whole = Math.max(...rows.map(h => Math.max(h.a, h.b)));
    return `<div><h3>${title}</h3>${pairKey(a, b)}<table class="long"><tr><th></th><th>${a.symbol}</th><th>${b.symbol}</th></tr>${rows.map(h => `<tr><td>${safe(h.name)}${pair(h, whole)}</td><td>${pct(h.a)}</td><td>${pct(h.b)}</td></tr>`).join("")}</table></div>`;
  };

  function drawOverlap(r) {
    const {a, b} = r, complete = a.complete && b.complete, exact = r.exact || r.high - r.low < 0.005;
    const widest = Math.max(...r.shared.map(h => Math.max(h.a, h.b))), mixed = r.assets.some(h => Math.abs(h.a - h.b) >= 0.05);
    const same = r.same_funds.filter(s => s.part > 0.005);
    const lists = {};    // {where from: the funds}
    for (const l of [...a.lists, ...b.lists]) (lists[from(l)] ??= new Set()).add(l.symbol);
    const dates = Object.entries(lists).map(([source, funds]) => `${list([...funds])} from ${source}${source === "Yahoo" ? " (the largest holdings)" : ""}`);
    $("fundOverlap").innerHTML = `
      <div id="fundBoth" data-stats>
        ${stat("In common", `${exact ? "" : "At least "}${pct(r.low, 0)}`, `of ${a.symbol} and of ${b.symbol}`)}
        ${stat("Companies in both", `${exact || complete ? "" : "At least "}${r.shared_count.toLocaleString("en-US")}`, exact || complete ? "Two share classes count as one" : "Counted from the lists that are free")}
      </div>
      <div id="fundCircles"></div>
      ${exact ? "" : `<div id="fundScale" role="img" aria-label="At least ${pct(r.low, 0)} in common, at most ${pct(r.high, 0)}"><i style="width:${r.low * 100}%"></i><i style="width:${(r.high - r.low) * 100}%"></i></div>
      <div class="key"><span><i class="block same"></i>In common</span><span><i class="block maybe"></i>Can't be known from free lists</span><span><i class="block other"></i>Different</span></div>`}
      ${same.length ? `<p>${same.map(s => s.symbol === a.symbol || s.symbol === b.symbol ? `${s.symbol === a.symbol ? b.symbol : a.symbol} holds ${s.symbol} itself (${pct(s.part, 0)})` : `Both hold the fund ${s.symbol} (${pct(s.part, 0)})`).join(". ")}. That part counts as the same in full.</p>` : ""}
      ${exact ? "" : sourceNote(r)}
      ${a.bets || b.bets ? `<p id="fundWhy">${list([a, b].filter(f => f.bets).map(f => f.symbol))} multiplies or reverses the moves of its market with contracts, which this overlap doesn't count.</p>` : ""}
      ${!r.shared.length ? `<p>${exact ? "They have no company in common." : "No company is on both lists."}</p>` : `<h3>${r.shared.length < r.shared_count ? `The ${r.shared.length} largest in both` : "In both"}</h3>${pairKey(a, b)}
      <div class="scroll" tabindex="0" role="region" aria-label="Holdings in both funds"><table class="long"><tr><th>Holding</th><th>Of ${a.symbol}</th><th>Of ${b.symbol}</th></tr>
        ${r.shared.map(h => `<tr><td>${holding(h)}${pair(h, widest)}</td><td>${small(h.a)}</td><td>${small(h.b)}</td></tr>`).join("")}</table></div>`}
      ${complete ? `<div id="fundParts">${onlyIn(a, r.only_a)}${onlyIn(b, r.only_b)}</div>` : ""}
      <div id="fundSides">${r.sectors.length ? sides("Sectors", r.sectors, a, b) : ""}${mixed ? sides("Stocks and bonds", r.assets, a, b) : ""}</div>
      <p class="dim">Lists: ${dates.join("; ")}.</p>`;
    circles(r, exact);
    $("fundOverlap").hidden = false;
    grownBoth.show(a, b);
  }

  function clearOther() {
    latestOther++;
    $("fundOverlap").hidden = true;
    grownBoth.hide();
    $("fundOtherMsg").textContent = "";
  }
  function clear() {
    latest++;
    fund = null;
    clearOther();
    grown.hide();
    $("fundOut").hidden = true;
    $("fundMsg").textContent = "";
  }

  // What a fund holds changes once a day at most, so it is only drawn again when it did
  keepFresh($("fundOut"), 60, async () => {
    const id = latest, r = await api(`/api/fund/${encodeURIComponent(fund.symbol)}`);
    if (id !== latest) return;
    grown.again();
    if (!$("fundGrownBoth").hidden) grownBoth.again();
    if (JSON.stringify(r) !== JSON.stringify(fund)) return () => draw(r, false);
  }, $("fundMsg"));

  let second = null;    // the fund to compare with as soon as the first one is there. See open
  $("fundForm").onsubmit = async e => {
    e.preventDefault();
    clear();
    const id = latest;
    $("fundMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/fund/${encodeURIComponent($("fundSymbol").value.trim().toUpperCase())}`);
      if (id !== latest) return;
      draw(r);
      $("fundMsg").textContent = "";
      if (second) {
        $("fundSecond").value = second;
        $("fundOther").requestSubmit();
        bringUp($("fundCompare"));
      }
      second = null;
    } catch (error) {
      if (id !== latest) return;
      second = null;
      $("fundMsg").textContent = error.message;
    }
  };
  $("fundOther").onsubmit = async e => {
    e.preventDefault();
    clearOther();
    const id = latestOther;
    $("fundOtherMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/fund-overlap?a=${encodeURIComponent(fund.symbol)}&b=${encodeURIComponent($("fundSecond").value.trim().toUpperCase())}`);
      if (id !== latestOther) return;
      drawOverlap(r);
      $("fundOtherMsg").textContent = "";
    } catch (error) {
      if (id === latestOther) $("fundOtherMsg").textContent = error.message;
    }
  };
  addClear($("fundForm").querySelector("button"), $("fundOut"), $("fundMsg"), () => { clear(); $("fundSymbol").value = ""; });
  $("fundSymbol").oninput = clear;
  setup.open("research", $("fundForm"), "fundSymbol", $("fundOut"));
  $("fundSecond").oninput = clearOther;
  $("fundChart").onclick = () => openChart(fund.symbol);
  section.addEventListener("click", e => {
    const {open: symbol, fund: isFund} = e.target.dataset;
    if (symbol) isFund ? open(symbol) : openChart(symbol);
  });

  // With other: also how much the two have in common
  function open(symbol, other = null) {
    second = other;
    $("fundSymbol").value = symbol;
    goToTab("research");
    bringUp(section, {behavior: other ? "auto" : "smooth"});
    $("fundForm").requestSubmit();
  }

  // On the stock page, only for funds
  const button = Object.assign(document.createElement("button"), {type: "button", className: "plain", textContent: "What it holds and overlap", hidden: true});
  button.onclick = () => open(current);
  $("stockDcf").before(button);
  document.addEventListener("stockdrawn", e => button.hidden = !e.detail.fund);

  return {open};
})();
