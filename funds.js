// Fund pages: what an ETF costs and holds, and how much two funds have in common. Uses $, api, money, safe, pct, day,
// addClear, openChart, goToTab and bringUp from index.html. fundPage.open("XIU.TO") opens a fund from anywhere on the page.
const fundPage = (() => {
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
      #fundScale{display:flex;height:22px;margin:12px 0 6px;overflow:hidden;border-radius:4px;background:var(--line)}
      #fundScale i{background:var(--fill)}
      #fundScale i+i,#funds .key .maybe{background:repeating-linear-gradient(135deg,var(--fill) 0 3px,var(--line) 3px 8px)}
      #funds .key .same{background:var(--fill)}#funds .key .other{background:var(--line)}
      #fundWhy{border-left:3px solid var(--edge);padding-left:12px}
    </style>
    <h2>ETFs and funds</h2>
    <p>What a fund holds and costs, and how much two funds have in common.</p>
    <form id="fundForm" class="row">
      <label>Fund name or ticker<input id="fundSymbol" data-ticker data-example required placeholder="e.g. XIU.TO or SPY"></label>
      <button>Show fund</button>
    </form>
    <div id="fundMsg" role="status"></div>
    <div id="fundOut" hidden>
      <div id="fundName"></div>
      <div id="fundKind" class="dim"></div>
      <div id="fundStats" data-stats></div>
      <div id="fundNotes"></div>
      <div class="row"><button type="button" class="plain" id="fundChart">Show its price chart</button></div>
      <h3 id="fundListTitle"></h3>
      <div id="fundView" class="picks" role="group" aria-label="Which holdings to show"></div>
      <p id="fundListNote" class="dim"></p>
      <div class="scroll" tabindex="0" role="region" aria-label="What the fund holds"><table id="fundList" class="long"></table></div>
      <div id="fundParts"></div>
      <details id="fundAbout"><summary>What the fund does</summary><p></p></details>
      <div id="fundCompare">
        <h3>Overlap with another fund</h3>
        <p class="dim">Two funds with a high overlap are mostly the same investment, so owning both spreads your risk little.</p>
        <form id="fundOther" class="row">
          <label><span id="fundOtherName">Compare with</span><input id="fundSecond" data-ticker data-example required placeholder="e.g. QQQ or VFV.TO"></label>
          <button>Compare</button>
        </form>
        <div id="fundOtherMsg" role="status"></div>
        <div id="fundOverlap" hidden></div>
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
  const partList = (title, rows) => !rows.length ? "" : `<div><h3>${title}</h3><table class="long">${rows.map(r => `<tr><td>${safe(r.name)}${bar(r.part, rows[0].part)}</td><td>${pct(r.part)}</td></tr>`).join("")}</table></div>`;

  // "Yahoo lists its 10 largest holdings, 44% of the fund."
  const from = l => `${safe(l.source)}${l.date ? `, ${day(l.date)}` : ""}`;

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
    $("fundList").closest(".scroll").hidden = !rows.length;
    $("fundList").innerHTML = `<tr><th>Holding</th><th>Part of the fund</th></tr>` + rows.map(h => `<tr><td>${holding(h)}${bar(h.part, rows[0].part)}</td><td>${small(h.part)}</td></tr>`).join("");
  }

  function draw(r) {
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
    $("fundParts").innerHTML = partList("Stocks and bonds", r.assets.length > 1 ? r.assets : []) + partList("Sectors", r.sectors) + partList("Credit ratings of its bonds", r.ratings);
    $("fundAbout").hidden = !r.about;
    $("fundAbout").open = false;
    $("fundAbout").querySelector("p").textContent = r.about;
    $("fundOtherName").textContent = `Compare ${r.symbol} with`;
    $("fundOut").hidden = false;
  }

  function sourceNote(r) {
    const open = [r.a, r.b].filter(f => !f.complete);
    if (!open.length) return "";
    const known = open.map(f => `${pct(f.known, 0)} of ${f.symbol}`);
    return `<p id="fundWhy"><b>Why "at least":</b> free sources list only the largest holdings of ${list(open.map(f => f.symbol))}, which is ${list(known)}. What is in the rest can only add to the overlap${r.high < 0.995 ? `, up to ${pct(r.high, 0)} at most` : ""}.</p>`;
  }

  const onlyIn = (f, rows) => !rows.length ? "" : `<div><h3>Only in ${f.symbol}</h3><table class="long">${rows.map(h => `<tr><td>${holding(h)}</td><td>${small(h.part)}</td></tr>`).join("")}</table></div>`;

  function drawOverlap(r) {
    const {a, b} = r, complete = a.complete && b.complete, exact = r.exact || r.high - r.low < 0.005;
    const same = r.same_funds.filter(s => s.part > 0.005);
    const lists = {};    // {where from: the funds}
    for (const l of [...a.lists, ...b.lists]) (lists[from(l)] ??= new Set()).add(l.symbol);
    const dates = Object.entries(lists).map(([source, funds]) => `${list([...funds])} from ${source}${source === "Yahoo" ? " (the largest holdings)" : ""}`);
    $("fundOverlap").innerHTML = `
      <div id="fundBoth" data-stats>
        ${stat("In common", `${exact ? "" : "At least "}${pct(r.low, 0)}`, `of ${a.symbol} and of ${b.symbol}`)}
        ${stat("Companies in both", `${exact || complete ? "" : "At least "}${r.shared_count.toLocaleString("en-US")}`, exact || complete ? "Two share classes count as one" : "Counted from the lists that are free")}
      </div>
      <div id="fundScale" role="img" aria-label="${exact ? "" : "At least "}${pct(r.low, 0)} in common${exact ? "" : `, at most ${pct(r.high, 0)}`}"><i style="width:${r.low * 100}%"></i>${exact ? "" : `<i style="width:${(r.high - r.low) * 100}%"></i>`}</div>
      <div class="key"><span><i class="block same"></i>In common</span>${exact ? "" : `<span><i class="block maybe"></i>Can't be known from free lists</span>`}<span><i class="block other"></i>Different</span></div>
      ${same.length ? `<p>${same.map(s => s.symbol === a.symbol || s.symbol === b.symbol ? `${s.symbol === a.symbol ? b.symbol : a.symbol} holds ${s.symbol} itself (${pct(s.part, 0)})` : `Both hold the fund ${s.symbol} (${pct(s.part, 0)})`).join(". ")}. That part counts as the same in full.</p>` : ""}
      ${exact ? "" : sourceNote(r)}
      ${a.bets || b.bets ? `<p id="fundWhy">${list([a, b].filter(f => f.bets).map(f => f.symbol))} multiplies or reverses the moves of its market with contracts, which this overlap doesn't count.</p>` : ""}
      ${!r.shared.length ? `<p>${exact ? "They have no company in common." : "No company is on both lists."}</p>` : `<h3>${r.shared.length < r.shared_count ? `The ${r.shared.length} largest in both` : "In both"}</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Holdings in both funds"><table class="long"><tr><th>Holding</th><th>Of ${a.symbol}</th><th>Of ${b.symbol}</th></tr>
        ${r.shared.map(h => `<tr><td>${holding(h)}${bar(h.both, r.shared[0].both)}</td><td>${small(h.a)}</td><td>${small(h.b)}</td></tr>`).join("")}</table></div>`}
      ${complete ? `<div id="fundParts">${onlyIn(a, r.only_a)}${onlyIn(b, r.only_b)}</div>` : ""}
      <p class="dim">Lists: ${dates.join("; ")}.</p>`;
    $("fundOverlap").hidden = false;
  }

  function clearOther() {
    latestOther++;
    $("fundOverlap").hidden = true;
    $("fundOtherMsg").textContent = "";
  }
  function clear() {
    latest++;
    fund = null;
    clearOther();
    $("fundOut").hidden = true;
    $("fundMsg").textContent = "";
  }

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
    } catch (error) {
      if (id === latest) $("fundMsg").textContent = error.message;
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
  $("fundSecond").oninput = clearOther;
  $("fundChart").onclick = () => openChart(fund.symbol);
  section.addEventListener("click", e => {
    const {open: symbol, fund: isFund} = e.target.dataset;
    if (symbol) isFund ? open(symbol) : openChart(symbol);
  });

  function open(symbol) {
    $("fundSymbol").value = symbol;
    goToTab("research");
    bringUp(section, {behavior: "smooth"});
    $("fundForm").requestSubmit();
  }

  // On the stock page, only for funds
  const button = Object.assign(document.createElement("button"), {type: "button", className: "plain", textContent: "What it holds and overlap", hidden: true});
  button.onclick = () => open(current);
  $("stockDcf").before(button);
  document.addEventListener("stockdrawn", e => button.hidden = !e.detail.fund);

  return {open};
})();
