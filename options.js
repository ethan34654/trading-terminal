// Options tab: option chain, buying and selling options with paper money, strategy builder and Greeks calculator. Uses $, api, money, tone,
// addClear, current and latestPortfolio from index.html, and paper from positions.js.
(() => {
  const END = "#3987e5", BEFORE = "#d95926";    // the lines at and before expiration, checked for color blindness
  const NEAR = 12;                              // strikes shown on each side of today's price
  const WAIT_MS = 150;                          // while a slider moves
  const style = document.createElement("style");
  style.textContent = `
    .opt label{display:grid;gap:4px;color:var(--dim)}
    .opt label input,.opt label select{color:var(--text)}
    .opt .row{align-items:end}
    .opt h3{font-size:14px;margin:20px 0 6px}
    .opt p{margin:8px 0;max-width:90ch}
    .opt .msg{min-height:20px;margin:8px 0;color:var(--act)}
    .opt .dim{color:var(--dim)}
    .opt .facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:12px;margin:12px 0}
    .opt .facts>div{border:1px solid var(--line);padding:10px 12px}
    .opt .facts b{display:block;font-size:20px;font-weight:600}
    .opt .facts span{color:var(--dim);font-size:13px}
    .opt svg{display:block;overflow:visible;touch-action:pan-y}
    .opt svg text{fill:var(--dim);font-size:12px}
    .opt svg .grid{stroke:var(--grid)}
    .opt svg .now{stroke:var(--dim);stroke-dasharray:5 4}
    .opt svg text.strong{fill:var(--text)}
    .opt summary{cursor:pointer;margin-top:10px}
    .opt ul{color:var(--act);margin:8px 0;padding-left:18px}
    #ocTable{min-width:860px}
    #ocBox{max-height:520px}
    #ocTable td{padding:4px 6px}
    #ocTable th,#ocTable td{text-align:right}
    #ocTable .strike{text-align:center;background:var(--bg);font-weight:600;border:solid var(--line);border-width:0 1px 1px}
    #ocTable th.strike{color:var(--text)}
    #ocTable .in{background:var(--mark)}
    #ocTable .group{text-align:center;color:var(--text);font-weight:600}
    #ocTable thead th{z-index:1}
    #ocTable thead tr:nth-child(2) th{top:32px}
    #ocTable .today td{text-align:center;color:var(--act);border-bottom:1px solid var(--act);padding:3px}
    #otBox,#osTrade{margin-top:14px;padding:4px 14px 12px;border:1px solid var(--act);border-radius:6px}
    #otBox .row{align-items:center}
    #otBox h3,#osTrade p{margin-top:8px}
    #osCards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:12px;margin-top:12px}
    @media (min-width:1100px){#osCards{grid-template-columns:repeat(3,minmax(0,1fr))}}
    #osCards button{display:grid;grid-template-columns:104px minmax(0,1fr);gap:4px 12px;align-items:center;align-content:center;padding:10px 12px;background:var(--bg);color:var(--dim);border:1px solid var(--line);border-radius:6px;font-weight:400;font-size:13px;text-align:left}
    #osCards button:hover:enabled{filter:none;border-color:var(--dim)}
    #osCards button[aria-pressed=true]{border-color:var(--act);box-shadow:inset 0 0 0 1px var(--act)}
    #osCards svg{grid-row:1/3;overflow:hidden}
    #osCards b{align-self:end;color:var(--text);font-size:14px;font-weight:600}
    #osCards span{align-self:start}
    #otContracts{width:110px}
    #osLegs{max-width:720px}
    #osLegs input,#osLegs select{width:130px}
    #osAhead{width:min(320px,70vw);padding:0}
    #ogCharts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:0 32px}
    #ogFacts{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
    #ogForm input,#ogForm select{width:130px}`;
  document.head.append(style);

  const add = html => {
    const section = document.createElement("section");
    section.className = "opt";
    section.innerHTML = html;
    $("panel-options").append(section);
    return section;
  };
  add(`
    <h2>Option chain</h2>
    <p>A call is the right to buy a stock at a set price, the strike. A put is the right to sell at it. One contract is for 100 shares.</p>
    <form id="ocForm" class="row">
      <label>Company or ticker<input id="ocSymbol" data-for="options" data-ticker required></label>
      <button>Show options</button>
    </form>
    <div id="ocMsg" class="msg" role="status"></div>
    <div id="ocOut" hidden>
      <p id="ocHead"></p>
      <div class="row">
        <label>Expires on<select id="ocExpiry"></select></label>
        <label>Strikes<select id="ocShown"><option value="near">Near today's price</option><option value="all">All</option></select></label>
      </div>
      <div class="facts" id="ocFacts"></div>
      <p class="dim">Click a price to buy or sell that option with paper money. A lighter background means the option already has value if used now.</p>
      <div class="scroll" id="ocBox" tabindex="0" role="region" aria-label="Option chain"><table id="ocTable"></table></div>
      <div id="otBox" hidden>
        <h3 id="otTitle"></h3>
        <div class="row">
          <div class="picks" role="group" aria-label="Buy or sell"><button type="button" data-side-of="buy">Buy</button><button type="button" data-side-of="sell">Sell</button></div>
          <label for="otContracts">Contracts</label><input id="otContracts" type="number" min="1" max="1000" step="1" value="1">
          <button type="button" class="link" id="otGreeks">Open it in the Greeks calculator</button>
        </div>
        <p id="otAbout"></p>
        <div id="otTicket"></div>
      </div>
      <p class="note dim" id="ocNote"></p>
    </div>`);
  const builder = add(`
    <h2>Strategy builder</h2>
    <p id="osHint" class="dim" role="status">Green is a profit and red a loss, from a falling stock on the left to a rising one on the right. Pick one, then show a stock's options above to see its real numbers.</p>
    <div id="osCards" role="group" aria-label="Strategies"></div>
    <div id="osBody" hidden>
      <div class="row">
        <label>Strategy<select id="osPick"></select></label>
        <label>Contracts<input id="osContracts" type="number" min="1" max="1000" step="1" value="1"></label>
        <label>Prices<select id="osFill"><option value="market">Buy at ask, sell at bid</option><option value="middle">Middle of bid and ask</option></select></label>
      </div>
      <p id="osAbout"></p>
      <table id="osLegs"></table>
      <div id="osMsg" class="msg" role="status"></div>
      <div id="osOut" hidden>
        <p id="osHead"></p>
        <div class="facts" id="osFacts"></div>
        <ul id="osWarn"></ul>
        <div class="row"><button type="button" id="osOpen">Trade this with paper money</button></div>
        <div id="osTrade" hidden><p>This uses the prices of right now. It buys at the ask and sells at the bid, whatever prices you picked above.</p><div id="osTicket"></div></div>
        <h3>Profit or loss at each stock price</h3>
        <div class="key"><span><i style="background:${END}"></i>At expiration</span><span><i style="background:${BEFORE}"></i><span id="osWhen"></span></span></div>
        <div id="osChart"></div>
        <div class="read" id="osRead"></div>
        <label>Move the orange line to another day<input id="osAhead" type="range" min="0" step="1" value="0"></label>
        <details><summary>The chart as a table</summary><div class="scroll" tabindex="0" role="region" aria-label="Profit at each stock price"><table id="osTable"></table></div></details>
        <h3>How the whole position reacts today</h3>
        <div class="facts" id="osGreeks"></div>
        <p class="note dim" id="osNote"></p>
      </div>
    </div>`);
  const calculator = add(`
    <h2>Greeks calculator</h2>
    <p>The Greeks say how much an option's price changes when one thing changes. Click a price in the chain to fill this in, or type your own numbers. With its real price, you also see the volatility that the price implies.</p>
    <form id="ogForm" class="row">
      <label>Option<select id="ogKind"><option value="call">Call</option><option value="put">Put</option></select></label>
      <label>Stock price ($)<input id="ogStock" type="number" min="0.01" step="any" value="100" required></label>
      <label>Strike ($)<input id="ogStrike" type="number" min="0.01" step="any" value="100" required></label>
      <label>Days left<input id="ogDays" type="number" min="0.01" max="3650" step="any" value="30" required></label>
      <label>Volatility % a year<input id="ogVolatility" type="number" min="1" max="1000" step="any" value="30" required></label>
      <label>Interest rate %<input id="ogRate" type="number" min="-5" max="50" step="any" value="4" required></label>
      <label>Dividend yield %<input id="ogDividend" type="number" min="0" max="50" step="any" value="0" required></label>
      <label>Its real price ($)<input id="ogReal" type="number" min="0.01" step="any" placeholder="If you know it"></label>
      <button>Calculate</button>
    </form>
    <div id="ogMsg" class="msg" role="status"></div>
    <div id="ogOut" hidden>
      <p id="ogHead"></p>
      <div class="facts" id="ogFacts"></div>
      <div class="row"><label>Show in the charts<select id="ogMeasure"></select></label></div>
      <div id="ogCharts"></div>
      <p class="note dim">Prices and Greeks are per share, so multiply by 100 for a contract. They come from a binomial tree, which counts that options on US stocks can be used on any day. It assumes that volatility stays the same and prices never jump. Real prices differ.</p>
    </div>`);

  const moment = iso => new Date(iso).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  const count = n => n == null ? "–" : n.toLocaleString("en-US");
  const price = n => n == null ? "–" : n.toFixed(2);
  const signed = (n, digits) => n == null ? "n/a" : `${n < 0 ? "−" : "+"}${Math.abs(n).toFixed(digits)}`;
  const signedMoney = n => n == null ? "n/a" : `${n < 0 ? "−" : "+"}${money(Math.abs(n))}`;
  const days = n => { const d = Math.ceil(n); return `${d} ${d === 1 ? "day" : "days"}`; };
  const fact = (name, value, text = "", kind = "") => `<div><span>${name}</span><b class="${kind}">${value}</b><span>${text}</span></div>`;

  // Round steps for an axis from low to high
  function ticks(low, high, wanted = 5) {
    const raw = (high - low) / wanted || 1, size = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * size).find(s => s >= raw);
    const from = Math.ceil(low / step - 1e-9);
    return Array.from({length: Math.floor(high / step + 1e-9) - from + 1}, (_, i) => (from + i) * step);
  }

  // As many decimals as an axis with these steps needs
  const decimals = step => [0, 1, 2, 3, 4, 5, 6].find(d => Math.abs(step * 10 ** d - Math.round(step * 10 ** d)) < 1e-6) ?? 7;
  const axisMoney = (v, step) => `${v < 0 ? "−" : ""}$${Math.abs(v).toLocaleString("en-US", {minimumFractionDigits: decimals(step), maximumFractionDigits: decimals(step)})}`;

  /* Draws lines over a number axis. lines: [{color, points: [[x, y], ...]}]. Options: label is for screen readers, height, xText and yText write the axis,
     now marks a vertical line with a label, dots: [[x, label], ...] sit on the zero line, areas colors profit and loss,
     read(x, ys) gives the text while pointing, and idle the text otherwise. */
  function plot(box, reader, lines, {label, height = 220, xText, yText, now, dots = [], areas = false, read, idle, about}) {    // about: what it shows, see graphs.add, with columns: the names and kinds of x and of the lines
    graphs.add(box, () => ({chart: "scatter", ...about, rows: () => lines[0].points.map((p, i) => [p[0] / (about.per || 1), ...lines.map(l => l.points[i][1])])}));
    const W = Math.max(280, box.clientWidth), LEFT = 62, RIGHT = 16, TOP = 24, BOTTOM = 26, id = box.id || Math.random().toString(36).slice(2);
    const xs = lines[0].points.map(p => p[0]), all = lines.flatMap(l => l.points.map(p => p[1])).filter(v => v != null);
    let low = Math.min(...all, areas ? 0 : Infinity), high = Math.max(...all, areas ? 0 : -Infinity);
    const room = (high - low || Math.abs(high) || 1) * 0.08;
    low -= room; high += room;
    const [x0, x1] = [xs[0], xs.at(-1)];
    const x = v => LEFT + (v - x0) / (x1 - x0) * (W - LEFT - RIGHT), y = v => height - BOTTOM - (v - low) / (high - low) * (height - TOP - BOTTOM);
    const path = points => points.filter(p => p[1] != null).map(([a, b], i) => `${i ? "L" : "M"}${x(a).toFixed(1)},${y(b).toFixed(1)}`).join("");
    const yTicks = ticks(low, high), xTicks = ticks(x0, x1, Math.max(2, Math.floor(W / 110)));
    const zero = y(0), closed = areas ? `${path(lines[0].points)}L${x(x1)},${zero}L${x(x0)},${zero}Z` : "";
    const flip = now && x(now.x) > W * 0.7;
    box.innerHTML = `<svg width="${W}" height="${height}" role="img" aria-label="${label}">
      ${yTicks.map(v => `<line class="grid" x1="${LEFT}" x2="${W - RIGHT}" y1="${y(v)}" y2="${y(v)}"/><text x="${LEFT - 8}" y="${y(v) + 4}" text-anchor="end">${yText(v, yTicks[1] - yTicks[0])}</text>`).join("")}
      ${plotBox(LEFT, TOP, W - RIGHT, height - BOTTOM, xTicks.map(x))}
      ${xTicks.map(v => `<text x="${x(v)}" y="${height - 6}" text-anchor="middle">${xText(v, xTicks[1] - xTicks[0])}</text>`).join("")}
      ${areas ? `<clipPath id="${id}up"><rect x="0" y="0" width="${W}" height="${Math.max(0, zero)}"/></clipPath><clipPath id="${id}down"><rect x="0" y="${zero}" width="${W}" height="${height}"/></clipPath>
        <path d="${closed}" fill="var(--up)" opacity=".16" clip-path="url(#${id}up)"/><path d="${closed}" fill="var(--down)" opacity=".16" clip-path="url(#${id}down)"/>
        <line x1="${LEFT}" x2="${W - RIGHT}" y1="${zero}" y2="${zero}" stroke="var(--dim)"/>` : ""}
      ${now ? `<line class="now" x1="${x(now.x)}" x2="${x(now.x)}" y1="${TOP - 8}" y2="${height - BOTTOM}"/><text x="${x(now.x) + (flip ? -6 : 6)}" y="${TOP - 10}" text-anchor="${flip ? "end" : "start"}">${now.label}</text>` : ""}
      ${[...lines].reverse().map(l => `<path d="${path(l.points)}" fill="none" stroke="${l.color}" stroke-width="2" stroke-linejoin="round"/>`).join("")}
      ${dots.map(([v]) => `<circle cx="${x(v)}" cy="${zero}" r="5" fill="var(--text)" stroke="var(--panel)" stroke-width="2"/>`).join("")}
      <line class="cross" y1="${TOP}" y2="${height - BOTTOM}" stroke="var(--text)" visibility="hidden"/>
      <rect x="${LEFT}" y="0" width="${W - LEFT - RIGHT}" height="${height}" fill="transparent"/></svg>`;
    reader.textContent = idle;
    const picture = box.firstChild, cross = picture.querySelector(".cross");
    picture.onpointermove = e => {
      const want = x0 + (e.clientX - picture.getBoundingClientRect().left - LEFT) / (W - LEFT - RIGHT) * (x1 - x0);
      const i = xs.reduce((best, v, n) => Math.abs(v - want) < Math.abs(xs[best] - want) ? n : best, 0);
      cross.setAttribute("x1", x(xs[i]));
      cross.setAttribute("x2", x(xs[i]));
      cross.setAttribute("visibility", "visible");
      reader.textContent = read(xs[i], lines.map(l => l.points[i][1]));
    };
    picture.onpointerleave = () => {
      cross.setAttribute("visibility", "hidden");
      reader.textContent = idle;
    };
  }

  // ---------------------------------------------------------------- option chain
  let chain = null;
  let chainAsked = 0;    // so an older, slower reply can't replace a newer one

  function drawChain() {
    const {rows, stock} = chain, above = rows.findIndex(r => r.strike >= stock), split = above < 0 ? rows.length : above;
    const shown = $("ocShown").value === "all" ? rows : rows.slice(Math.max(0, split - NEAR), split + NEAR);
    const head = ["Last", "Bid", "Ask", "Volume", "Open interest", "Implied vol."];
    const cells = (row, kind) => {
      const o = row[kind], own = kind === "call" ? row.strike < stock : row.strike > stock, mark = own ? ' class="in"' : "";
      if (!o) return `<td${mark}>–</td>`.repeat(head.length);
      const pick = (value, title) => value == null ? "–" : `<button type="button" class="link" data-kind="${kind}" data-strike="${row.strike}" title="${title}">${price(value)}</button>`;
      const list = [pick(o.last, o.traded ? `Last traded ${moment(o.traded)}` : "Last trade"), pick(o.bid, "What buyers offer"), pick(o.ask, "What sellers ask"), count(o.volume), count(o.open_interest), o.volatility ? pct(o.volatility) : "–"];
      return list.map(c => `<td${mark}>${c}</td>`).join("");
    };
    const today = `<tr class="today"><td colspan="13">${chain.symbol} is at ${money(stock)}</td></tr>`;
    const first = shown.findIndex(r => r.strike >= stock);
    const body = shown.map((r, i) => (i === first ? today : "") + `<tr>${cells(r, "call")}<td class="strike">${price(r.strike)}</td>${cells(r, "put")}</tr>`).join("") + (first < 0 ? today : "");
    const names = head.map(h => `<th scope="col">${h}</th>`).join("");
    $("ocTable").innerHTML = `<thead><tr><th class="group" colspan="6">Calls</th><th class="strike"><span class="unseen">Strike</span></th><th class="group" colspan="6">Puts</th></tr><tr>${names}<th class="strike" scope="col">Strike</th>${names}</tr></thead><tbody>${body}</tbody>`;
    const line = $("ocTable").querySelector(".today");
    $("ocBox").scrollTop = line.offsetTop - $("ocBox").clientHeight / 2;
  }

  // Also on the company's page
  function chainFacts(c) {
    const move = c.volatility && c.volatility * Math.sqrt(c.years);
    const total = (kind, field) => c.rows.reduce((sum, r) => sum + (r[kind]?.[field] || 0), 0);
    const calls = total("call", "open_interest"), puts = total("put", "open_interest");
    return [
      fact("Implied volatility", pct(c.volatility), "A year, from the options closest to today's price"),
      fact("Expected move", move ? `±${pct(move)}` : "n/a", move ? `${money(c.stock * Math.exp(-move))} to ${money(c.stock * Math.exp(move))} by this date, about 2 times out of 3` : "Too few prices"),
      fact("Volume, calls and puts", `${count(total("call", "volume"))} and ${count(total("put", "volume"))}`, "Contracts traded in the last session, on this date's options"),
      fact("Open interest, calls and puts", `${count(calls)} and ${count(puts)}`, calls ? `Contracts still open. ${(puts / calls).toFixed(2)} puts for each call` : "Contracts still open")
    ].join("");
  }
  const expiryList = c => c.expiries.map(e => `<option value="${e.date}">${day(e.date)} (${days(e.days)})</option>`).join("");

  function showChain(first = true) {
    const c = chain;
    $("ocHead").textContent = `${c.name} (${c.symbol}), ${money(c.stock)}. Prices from ${moment(c.at)}${c.open ? "" : ", when the market last closed"}.`;
    $("ocExpiry").innerHTML = expiryList(c);
    $("ocExpiry").value = c.expiry;
    $("ocFacts").innerHTML = chainFacts(c);
    $("ocNote").textContent = `Source: Yahoo Finance${c.delay ? `, delayed by about ${c.delay} minutes` : ""}. Implied volatility is worked out here with a binomial tree, which counts that these options can be used on any day, and a safe rate of ${pct(Math.expm1(c.rate))} from US Treasury yields. ` +
      "A dash means there is no number, or no volatility explains the price." + (c.unusual ? ` Left out: ${c.unusual} options changed by a split or merger.` : "");
    $("ocOut").hidden = false;
    drawChain();
    if (picked && (picked.symbol !== c.symbol || picked.expiry !== c.expiry)) closeTicket();
    if (first) strikes = typed = null;
    $("osHint").hidden = $("osCards").hidden = true;
    $("osBody").hidden = false;
    $("osAhead").max = Math.floor(c.days);
    if (first) $("osAhead").value = Math.floor(c.days / 2);
    buildStrategy();
  }

  async function loadChain(symbol, expiry) {
    const id = ++chainAsked;
    $("ocMsg").textContent = "Loading…";
    try {
      const found = await api(`/api/options/chain/${encodeURIComponent(symbol)}${expiry ? `?expiry=${expiry}` : ""}`);
      if (id !== chainAsked) return;
      chain = found;
      showChain();
      $("ocMsg").textContent = "";
    } catch (e) {
      if (id !== chainAsked) return;
      $("ocMsg").textContent = e.message;
      if (expiry && chain) $("ocExpiry").value = chain.expiry;
      else hideChain();
    }
  }
  // Waits while you are buying something or typing a price, because the numbers would change under your hands
  keepFresh($("panel-options"), 5, async () => {
    if (!chain || picked || !$("osTrade").hidden || $("osLegs").contains(document.activeElement)) return;
    const id = chainAsked, found = await api(`/api/options/chain/${encodeURIComponent(chain.symbol)}?expiry=${chain.expiry}`);
    if (id !== chainAsked || !chain || picked || !$("osTrade").hidden || $("osLegs").contains(document.activeElement)) return;
    return () => {
      chain = found;
      showChain(false);
    };
  }, () => $("ocMsg"));
  function hideChain() {
    chain = null;
    asked++;
    closeTicket();
    $("ocOut").hidden = $("osBody").hidden = $("osOut").hidden = true;
    $("osHint").hidden = $("osCards").hidden = false;
    drawCards();
    $("osLegs").innerHTML = $("osMsg").textContent = "";
  }

  $("ocForm").onsubmit = e => { e.preventDefault(); loadChain($("ocSymbol").value.trim().toUpperCase()); };
  setup.open("options", $("ocForm"), "ocSymbol", $("ocOut"));
  $("ocExpiry").onchange = () => loadChain(chain.symbol, $("ocExpiry").value);
  setup.boxes("ocShown");
  $("ocShown").onchange = drawChain;
  addClear($("ocForm").querySelector("button"), $("ocOut"), $("ocMsg"), () => {
    chainAsked++;
    hideChain();
    $("ocMsg").textContent = "";
  });

  $("ocTable").onclick = e => {
    const {kind, strike} = e.target.dataset;
    if (!kind) return;
    const same = picked && picked.kind === kind && picked.strike === Number(strike);
    picked = {symbol: chain.symbol, expiry: chain.expiry, kind, strike: Number(strike), side: same ? picked.side : "buy"};
    drawTicket();
    $("otBox").scrollIntoView({behavior: "smooth", block: "nearest"});
  };

  // ---------------------------------------------------------------- buying or selling one option
  let picked = null, ticketWait;    // the option that was clicked: {symbol, expiry, kind, strike, side}
  const ticket = paper.ticket($("otTicket"));
  function closeTicket() {
    picked = null;
    $("otBox").hidden = true;
    ticket.clear();
  }
  function drawTicket() {
    const {symbol, expiry, kind, strike, side} = picked, contracts = Number($("otContracts").value), strikeText = money(strike).replace(/\.00$/, "");
    $("otBox").hidden = false;
    $("otTitle").textContent = `${symbol} ${strikeText} ${kind}, ${day(expiry)}`;
    $("otBox").querySelectorAll("[data-side-of]").forEach(b => b.setAttribute("aria-pressed", b.dataset.sideOf === side));
    const right = `${kind === "call" ? "buy" : "sell"} 100 shares at ${strikeText}`;
    $("otAbout").textContent = side === "buy"
      ? `Each contract gives you the right to ${right}. It gains when the stock ${kind === "call" ? "rises" : "falls"}, and you can lose no more than you pay. On ${day(expiry)} it ends by itself, and what it is worth then is paid into your cash.`
      : `You are paid now, and in return someone else has the right to ${right}. ` + (kind === "call"
        ? `If the stock ends above the strike on ${day(expiry)}, your shares are sold at the strike. Without shares, you pay the difference in cash.`
        : `If the stock ends below the strike on ${day(expiry)}, you buy the shares at the strike.`);
    if (!Number.isInteger(contracts) || contracts < 1 || contracts > 1000) return ticket.clear("Contracts has to be a whole number from 1 to 1,000.");
    ticket.show({path: "/api/options/trade", body: {symbol, expiry, legs: [{kind, strike, contracts: side === "buy" ? contracts : -contracts}]},
      button: `${side === "buy" ? "Buy" : "Sell"} ${contracts} contract${contracts === 1 ? "" : "s"}`});
  }
  $("otBox").onclick = e => {
    if (!e.target.dataset.sideOf) return;
    picked.side = e.target.dataset.sideOf;
    drawTicket();
  };
  $("otContracts").oninput = () => { clearTimeout(ticketWait); ticketWait = setTimeout(() => picked && drawTicket(), 250); };
  $("otGreeks").onclick = () => {
    const {kind, strike} = picked, o = chain.rows.find(r => r.strike === strike)[kind];
    const fill = {ogKind: kind, ogStock: chain.stock, ogStrike: strike, ogDays: chain.days.toFixed(2), ogVolatility: ((o.volatility || chain.volatility || 0.3) * 100).toFixed(1),
      ogRate: (Math.expm1(chain.rate) * 100).toFixed(2), ogDividend: (Math.expm1(chain.dividend) * 100).toFixed(2), ogReal: o.price ? +o.price.toFixed(4) : ""};
    Object.entries(fill).forEach(([id, value]) => $(id).value = value);
    $("ogForm").requestSubmit();
    bringUp(calculator, {behavior: "smooth"});
  };

  // ---------------------------------------------------------------- strategy builder
  let plans = [];
  let strikes = null, typed = null;    // what the user picked. null lets the server choose
  let asked = 0, wait, result = null;
  const planned = () => plans.find(p => p.key === $("osPick").value);

  // Rows are made once for each strategy and then only updated, so a box keeps its place while someone tabs through
  function drawLegs(r) {
    const plan = planned(), list = $("osLegs");
    const offered = kind => chain.rows.filter(row => row[kind] && (row[kind].price || r.strikes.includes(row.strike))).map(row => `<option value="${row.strike}">${price(row.strike)}</option>`).join("");
    list.innerHTML = "<tr><th>You</th><th>Strike</th><th>Price a share</th><th>Total</th></tr>" + plan.legs.map(([kind, n, place], i) =>
      `<tr><td>${n > 0 ? "Buy" : "Sell"} <span></span></td><td>${kind === "stock" ? "" : `<select data-place="${place}" aria-label="Strike of the ${n > 0 ? "bought" : "sold"} ${kind}">${offered(kind)}</select>`}</td>
       <td><input data-leg="${i}" type="number" min="0" step="any" aria-label="Price of the ${n > 0 ? "bought" : "sold"} ${kind}"></td><td></td></tr>`).join("");
    list.dataset.of = legsOf();
  }
  const legsOf = () => [chain.symbol, chain.expiry, chain.at, $("osPick").value].join();

  function updateLegs(r) {
    if ($("osLegs").dataset.of !== legsOf()) drawLegs(r);
    [...$("osLegs").rows].slice(1).forEach((row, i) => {
      const leg = r.legs[i], select = row.querySelector("select"), input = row.querySelector("input");
      row.querySelector("span").textContent = leg.kind === "stock" ? `${count(r.size)} shares` : `${r.contracts} ${leg.kind}${r.contracts === 1 ? "" : "s"}`;
      if (select) select.value = leg.strike;
      if (input !== document.activeElement || !leg.typed) input.value = +leg.price.toFixed(4);
      row.cells[3].textContent = leg.count > 0 ? `You pay ${money(leg.price * r.size)}` : `You get ${money(leg.price * r.size)}`;
    });
  }

  function drawPayoff() {
    const r = result, change = v => `${v >= r.stock ? "+" : "−"}${Math.abs((v / r.stock - 1) * 100).toFixed(1)}%`;
    const when = r.ahead >= r.days - 0.01 ? "At expiration" : r.ahead < 1 ? "Today" : `In ${days(r.ahead)}`;
    const known = r.curve.some(p => p[2] != null);
    $("osWhen").textContent = `${when}, estimated`;
    $("osWhen").parentElement.hidden = !known;
    const lines = [{color: END, points: r.curve.map(p => [p[0], p[1]])}];
    if (known) lines.push({color: BEFORE, points: r.curve.map(p => [p[0], p[2]])});
    plot($("osChart"), $("osRead"), lines, {
      about: {title: `${planned().name} on ${r.symbol}: profit or loss at each stock price`, symbols: [r.symbol], y: "Profit or loss, USD", x: `Price of ${r.symbol}, USD`, source: "Prices from Yahoo Finance. The value before expiration is an estimate",
        about: [["Expires on", day(r.expiry)], ["Stock price now", money(r.stock)], ["Legs", r.legs.map(l => l.kind === "stock" ? `${count(r.size)} shares at ${money(l.price)}` : `${l.count > 0 ? "Buy" : "Sell"} ${r.contracts} ${l.kind} at a strike of ${money(l.strike)} for ${money(l.price)}`).join("; ")], ["Breaks even at", r.even.map(v => money(v)).join(" and ") || "Never"]],
        columns: [[`${r.symbol} at`, "price"], ["Profit or loss at expiration", "money"], ...(known ? [[`${when}, estimated`, "money"]] : [])]},
      label: "Profit or loss at each stock price", height: 320, areas: true, now: {x: r.stock, label: `${r.symbol} today, ${money(r.stock)}`}, dots: r.even.filter(v => v >= r.curve[0][0] && v <= r.curve.at(-1)[0]).map(v => [v]),
      xText: axisMoney, yText: axisMoney,
      read: (x, [end, before]) => `With ${r.symbol} at ${money(x)} (${change(x)}): ${signedMoney(end)} at expiration${before == null ? "" : `, and about ${signedMoney(before)} ${when === "Today" ? "today" : when === "At expiration" ? "just before it" : when.toLowerCase()}`}.`,
      idle: r.even.length ? "The white dots are where it breaks even at expiration. Point at the chart for the profit at a price." : "Point at the chart for the profit at a price."
    });
    const sample = r.curve.filter((_, i) => i % 8 === 0 || i === r.curve.length - 1);
    $("osTable").innerHTML = `<tr><th>${r.symbol} at</th><th>Change</th><th>${when}, estimated</th><th>At expiration</th></tr>` +
      sample.map(([s, end, before]) => `<tr><td>${money(s)}</td><td>${change(s)}</td><td class="${tone(before)}">${signedMoney(before)}</td><td class="${tone(end)}">${signedMoney(end)}</td></tr>`).join("");
  }

  // Trading the strategy, in a box that opens below its numbers and closes when they change
  const strategyTicket = paper.ticket($("osTicket"));
  function closeStrategy() {
    $("osTrade").hidden = true;
    $("osOpen").hidden = false;
    strategyTicket.clear();
  }
  $("osOpen").onclick = () => {
    const r = result, sold = (latestPortfolio?.options || []).filter(o => o.symbol === r.symbol && o.kind === "call" && o.contracts < 0).reduce((n, o) => n - o.contracts * 100, 0);
    const held = Math.max(0, (latestPortfolio?.holdings.find(h => h.symbol === r.symbol)?.qty || 0) - (r.strategy === "covered_call" ? sold : 0));    // without the shares behind calls you sold before
    const contracts = Number($("osContracts").value), shares = r.legs[0].kind === "stock" ? Math.max(0, Math.ceil(r.size - held)) : 0;
    $("osTrade").hidden = false;
    $("osOpen").hidden = true;
    strategyTicket.show({path: "/api/options/trade", button: `Trade ${planned().name.toLowerCase()}`, body: {symbol: r.symbol, expiry: r.expiry, strategy: r.strategy, shares,
      legs: r.legs.filter(l => l.kind !== "stock").map(l => ({kind: l.kind, strike: l.strike, contracts: Math.sign(l.count) * contracts}))}});
  };

  function drawStrategy(r) {
    result = r;
    closeStrategy();
    updateLegs(r);
    const owns = r.legs[0].kind === "stock", options = r.options_cost;
    $("osHead").textContent = owns
      ? `The shares cost ${money(r.legs[0].price * r.size)}, and the option ${options > 0 ? "costs" : "pays you"} ${money(Math.abs(options))}. Expires ${day(r.expiry)}.`
      : `You ${r.cost > 0 ? "pay" : "receive"} ${money(Math.abs(r.cost))} to open it. Expires ${day(r.expiry)}.`;
    const ends = v => `${v >= r.stock ? "+" : "−"}${Math.abs((v / r.stock - 1) * 100).toFixed(1)}% from today`;
    const ties = {covered_call: "What the shares cost, minus the premium", protective_put: "The shares and the put", cash_secured_put: "Cash to buy the shares, minus the premium"}[r.strategy] || "The most it can lose";
    $("osFacts").innerHTML = [
      fact("Maximum profit", r.best == null ? "No limit" : signedMoney(r.best), r.best != null && r.ties_up > 0 ? `${pct(r.best / r.ties_up)} of the money it ties up` : "At expiration", r.best == null || r.best > 0 ? "up" : "down"),
      fact("Maximum loss", r.worst == null ? "No limit" : signedMoney(-r.worst), "At expiration", r.worst == null || r.worst > 0 ? "down" : "up"),
      fact("Breaks even at", r.even.length ? r.even.map(v => money(v)).join(" and ") : "Never", r.even.map(ends).join(" and ")),
      fact("Chance of a profit", pct(r.chance, 0), "An estimate from implied volatility, not a forecast"),
      fact("Money it ties up", r.ties_up == null ? "n/a" : money(Math.max(0, r.ties_up)), ties)
    ].join("");
    const warnings = [...r.warnings];
    if (owns && latestPortfolio) {
      const held = latestPortfolio.holdings.find(h => h.symbol === r.symbol)?.qty || 0;
      if (held) warnings.push(`Your paper account holds ${count(held)} ${r.symbol} shares, and this needs ${count(r.size)}. The numbers assume you buy them all at the price above. If you trade it, only the missing ones are bought.`);
    }
    $("osWarn").replaceChildren(...warnings.map(textContent => Object.assign(document.createElement("li"), {textContent})));
    const g = r.greeks;
    $("osGreeks").innerHTML = [
      fact("Delta", signed(g.delta, 1), `Like owning ${Math.abs(g.delta ?? 0).toFixed(0)} shares${g.delta < 0 ? " short" : ""}. ${signedMoney(g.delta)} if the stock rises $1`),
      fact("Gamma", signed(g.gamma, 2), "Change in delta if the stock rises $1"),
      fact("Theta", signedMoney(g.theta), "For each day that passes"),
      fact("Vega", signedMoney(g.vega), "If implied volatility rises by 1 point"),
      fact("Rho", signedMoney(g.rho), "If interest rates rise by 1 point")
    ].join("");
    $("osNote").textContent = `Option prices from ${moment(r.at)}, Yahoo Finance. The numbers at expiration follow from the prices alone. The orange line, the chance and the Greeks are estimates from a model that assumes the volatility stays the same. ` +
      "Fees, taxes and dividends on shares are left out. Options on US stocks can be used early, so a sold option can be called in before its last day. With paper money here, that doesn't happen.";
    $("osOut").hidden = false;
    drawPayoff();
  }

  async function buildStrategy() {
    if (!chain || !plans.length) return;
    const id = ++asked, plan = planned(), contracts = Number($("osContracts").value);
    $("osAbout").textContent = `${plan.about} ${plan.when}`;
    if (!Number.isInteger(contracts) || contracts < 1 || contracts > 1000) {
      $("osMsg").textContent = "Contracts has to be a whole number from 1 to 1,000.";
      return;
    }
    try {
      const r = await api("/api/options/strategy", {symbol: chain.symbol, expiry: chain.expiry, strategy: plan.key, strikes, prices: typed, contracts,
        fill: $("osFill").value, ahead: Number($("osAhead").value)});
      if (id !== asked) return;
      strikes = r.strikes;
      $("osMsg").textContent = "";
      drawStrategy(r);
    } catch (e) {
      if (id !== asked) return;
      $("osMsg").textContent = e.message;
      $("osOut").hidden = true;    // so the old numbers don't stand under the new choice
      if ($("osLegs").dataset.of !== legsOf()) $("osLegs").innerHTML = "";
    }
  }

  $("osPick").onchange = () => { strikes = typed = null; buildStrategy(); };
  $("osContracts").onchange = buildStrategy;
  $("osFill").onchange = () => { typed = null; buildStrategy(); };
  $("osAhead").oninput = () => { clearTimeout(wait); wait = setTimeout(buildStrategy, WAIT_MS); };
  $("osLegs").onchange = e => {
    const {place, leg} = e.target.dataset, legs = planned().legs;
    typed ??= legs.map(() => null);
    if (place !== undefined) {
      strikes = strikes.map((s, i) => i === Number(place) ? Number(e.target.value) : s);
      legs.forEach((l, i) => { if (l[2] === Number(place)) typed[i] = null; });    // a price belongs to its strike
    } else typed[leg] = e.target.value === "" ? null : Number(e.target.value);
    buildStrategy();
  };
  // Before a stock is chosen: the shape of each strategy, with its strikes at usual distances. 0 is today's price and 1 a typical move
  function shape(legs) {
    const places = legs.filter(l => l[2] !== null).length, [own] = legs;
    const at = places === 1 ? [own[0] === "stock" && legs[1][0] === "call" ? 0.5 : -0.5] : places === 2 ? (legs[0][0] === "call" ? [0, 1] : [-1, 0]) : [-1.5, -0.7, 0.7, 1.5];
    const worth = s => legs.reduce((sum, [kind, n, place]) => sum + n * (kind === "stock" ? s : Math.max(0, kind === "call" ? s - at[place] : at[place] - s)), 0);
    const steps = Array.from({length: 89}, (_, i) => (i - 44) / 20), odds = steps.map(s => Math.exp(-s * s / 2));    // what it costs is what it pays on average
    const cost = steps.reduce((sum, s, i) => sum + worth(s) * odds[i], 0) / odds.reduce((a, b) => a + b), profit = steps.map(s => worth(s) - cost);
    const size = Math.max(...profit.map(Math.abs)), points = profit.map((p, i) => `${(i / 88 * 104).toFixed(1)},${(30 - p / size * 26).toFixed(1)}`).join("L");
    const half = (color, y) => `<svg y="${y}" width="104" height="30" viewBox="0 ${y} 104 30"><path d="M0,30L${points}L104,30Z" fill="${color}" opacity=".22"/><path d="M${points}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round"/></svg>`;
    return `<svg width="104" height="60" viewBox="0 0 104 60" aria-hidden="true">${half("var(--up)", 0)}${half("var(--down)", 30)}<path d="M0,30H104" stroke="var(--dim)"/><path d="M52,2V58" stroke="var(--dim)" stroke-dasharray="3 3" opacity=".6"/></svg>`;
  }
  const drawCards = () => $("osCards").innerHTML = plans.map(p => `<button type="button" data-plan="${p.key}" aria-pressed="${p.key === $("osPick").value}">${shape(p.legs)}<b>${p.name}</b><span>${p.when}</span></button>`).join("");
  $("osCards").onclick = e => {
    const plan = e.target.closest("[data-plan]")?.dataset.plan;
    if (!plan) return;
    $("osPick").value = plan;
    drawCards();
    $("ocSymbol").focus();    // the stock is what is still missing
  };

  api("/api/options/strategies").then(found => {
    plans = found;
    $("osPick").innerHTML = found.map(p => `<option value="${p.key}">${p.name}</option>`).join("");
    drawCards();
    buildStrategy();
  }).catch(e => $("osHint").textContent = `Couldn't load the strategies: ${sentence(e.message)} Reload the page to try again.`);

  // ---------------------------------------------------------------- Greeks calculator
  const MEASURES = {price: ["Option price", 2, "$"], delta: ["Delta", 3, ""], gamma: ["Gamma", 4, ""], theta: ["Theta", 4, "$"], vega: ["Vega", 4, "$"], rho: ["Rho", 4, "$"]};
  const AXES = {stock: ["the stock price", axisMoney, v => `With the stock at ${money(v)}`], volatility: ["volatility", v => `${+v.toFixed(1)}%`, v => `At ${v.toFixed(1)}% volatility`],
    days: ["time left", v => `${+v.toFixed(2)} d`, v => `With ${v.toFixed(1)} days left`], rate: ["the interest rate", v => `${+v.toFixed(2)}%`, v => `At a rate of ${v.toFixed(1)}%`]};
  $("ogMeasure").innerHTML = Object.entries(MEASURES).map(([key, [name]]) => `<option value="${key}">${name}</option>`).join("");
  const UNITS = {stock: ["Stock price, USD", "price"], volatility: ["Volatility, % a year", "yield"], days: ["Days left", "ratio"], rate: ["Interest rate, % a year", "yield"]};    // for the Excel files
  let greeks = null, greeksAsked = 0;

  function drawGreekCharts() {
    const key = $("ogMeasure").value, [name, digits, unit] = MEASURES[key];
    const write = v => `${v < 0 ? "−" : ""}${unit}${Math.abs(v).toFixed(digits)}`;
    $("ogCharts").innerHTML = Object.entries(AXES).map(([axis, [label]]) => `<div><h3>${name} and ${label}</h3><div id="og-${axis}"></div><div class="read"></div></div>`).join("");
    for (const [axis, [, xText, where]] of Object.entries(AXES)) {
      const box = $(`og-${axis}`);
      plot(box, box.nextElementSibling, [{color: END, points: greeks.curves[axis].map(p => [p.x, p[key]])}], {
        about: {title: `${name} of the option and ${AXES[axis][0]}`, y: unit ? `${name}, USD` : name, x: UNITS[axis][0], source: "Worked out by this app with the Black-Scholes formula", per: UNITS[axis][1] === "yield" ? 100 : 1,
          about: [["Option", $("ogKind").selectedOptions[0].textContent], ...["Stock", "Strike", "Days", "Volatility", "Rate", "Dividend"].map(n => [$(`og${n}`).closest("label").firstChild.textContent, $(`og${n}`).value])], columns: [UNITS[axis], [name, "rate"]]},
        label: `${name} and ${AXES[axis][0]}`, now: {x: greeks.now[axis], label: "Your number"}, xText,
        yText: (v, step) => `${v < 0 ? "−" : ""}${unit}${Math.abs(v).toFixed(decimals(step))}`,
        read: (x, [v]) => `${where(x)}: ${name.toLowerCase()} ${write(v)}.`, idle: axis === "days" ? "Time runs from right to left here." : ""
      });
    }
  }

  function drawGreeks(r) {
    greeks = r;
    $("ogHead").innerHTML = `This ${r.kind} is worth <b>${money(r.price)}</b> a share in theory, or ${money(r.price * 100)} a contract. ${money(r.own)} of that is value it would have if used now, and the rest is for the time left.`;
    $("ogFacts").innerHTML = [
      fact("Delta", signed(r.delta, 3), "Dollars it gains if the stock rises $1"),
      fact("Gamma", signed(r.gamma, 4), "How much delta changes if the stock rises $1"),
      fact("Theta", signed(r.theta, 4), "Dollars for each day that passes"),
      fact("Vega", signed(r.vega, 4), "Dollars if volatility rises by 1 point"),
      fact("Rho", signed(r.rho, 4), "Dollars if interest rates rise by 1 point"),
      fact("Breaks even at", money(r.even), "Stock price at expiration that earns back the price"),
      fact("Chance it ends with value", pct(r.chance, 0), "If the stock grows only at the interest rate above. Not a forecast"),
      ...(r.real ? [fact("Implied volatility", r.implied === null ? "None fits" : pct(r.implied), r.implied === null ? `No volatility gives ${money(r.real)}. Check the numbers, or the price is out of date` : `A year, from its real price of ${money(r.real)}`)] : [])
    ].join("");
    $("ogOut").hidden = false;
    drawGreekCharts();
  }
  $("ogMeasure").onchange = drawGreekCharts;
  $("ogForm").onsubmit = async e => {
    e.preventDefault();
    const id = ++greeksAsked, number = name => Number($(name).value);
    try {
      const r = await api("/api/options/greeks", {kind: $("ogKind").value, stock: number("ogStock"), strike: number("ogStrike"), days: number("ogDays"), volatility: number("ogVolatility"), rate: number("ogRate"), dividend: number("ogDividend"), real: number("ogReal") || null});
      if (id !== greeksAsked) return;
      drawGreeks(r);
      $("ogMsg").textContent = "";
    } catch (error) {
      if (id !== greeksAsked) return;
      $("ogOut").hidden = true;
      $("ogMsg").textContent = error.message;
    }
  };
  addClear($("ogForm").querySelector("button"), $("ogOut"), $("ogMsg"), () => {
    greeksAsked++;
    $("ogOut").hidden = true;
    $("ogMsg").textContent = "";
  });

  // The charts are drawn to the width they have, so they are drawn again when it changes
  let width = 0;
  new ResizeObserver(() => {
    if (builder.clientWidth === width) return;
    width = builder.clientWidth;
    if (result && !$("osOut").hidden) drawPayoff();
    if (greeks && !$("ogOut").hidden) drawGreekCharts();
  }).observe(builder);
})();
