// Currencies tab: which currencies rise, your portfolio's currencies, one pair in detail, forward rates, interest rates, and
// what moves together. Uses $, api, table, pct, change, day, fixed, safe, accountMoney, newChart and the like from index.html.
(() => {
  const ONE = "#338ced", OTHER = "#e76624";    // the colors of the Economy tab
  const panel = $("panel-currencies");
  panel.innerHTML = `
    <style>
      #panel-currencies .dim{color:var(--dim)}
      #panel-currencies .fmHead{justify-content:space-between}#panel-currencies .fmHead h2{margin:0}
      #panel-currencies td>small{display:block;color:var(--dim)}
      .fmWide{overflow-x:auto}.fmWide table{min-width:720px}
      .fmBar{position:relative;height:12px;min-width:120px}
      .fmBar i{position:absolute;top:0;height:100%;border-radius:0 4px 4px 0;background:var(--up)}
      .fmBar i.less{border-radius:4px 0 0 4px}.fmBar i.down{background:var(--down)}.fmBar i.plainBar{background:${ONE}}.fmBar i.grey{background:var(--dim)}
      .fmBar b{position:absolute;top:-3px;width:1px;height:18px;background:var(--dim)}.fmBar b.now{width:3px;margin-left:-1px;background:var(--act)}
      #fmRank td:nth-child(2),#fmMine td:nth-child(2),#fmSwings td:nth-child(2),#fmRates td:nth-child(2){width:30%}
      @media (max-width:640px){#fmRank .fmBar,#fmMine .fmBar{min-width:64px}#fmRank td:nth-child(2),#fmMine td:nth-child(2){width:64px}#fmRank td:first-child,#fmMine td:first-child{white-space:nowrap}}
      #fmRank td.on{background:var(--hover);font-weight:600}
      .fmChart{height:320px}.fmSmall{height:220px}
      .fmPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:20px 32px}.fmPair>div{min-width:0}
      #panel-currencies .fmFacts{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr))}
      #fmMatrixBox{overflow-x:auto}
      #fmMatrix{width:auto;border-collapse:separate;border-spacing:2px;text-align:center;font-size:12px}
      #fmMatrix :is(th,td){border:0;padding:5px 2px;min-width:44px}#fmMatrix td{color:#fff}
      #fmMatrix th:first-child{position:sticky;left:0;background:var(--panel);text-align:right;padding-right:6px}
      #fmMatrix tr>:nth-child(2){text-align:center}
      .fmScale{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 0;color:var(--dim)}
      .fmScale i{width:120px;height:10px;background:linear-gradient(90deg in oklab,#2370cd,#383838,#b8383a)}
    </style>
    <section>
      <div class="row fmHead"><h2>Currency ranking</h2><div class="row"><label for="fmBase" class="dim">Measured in</label><select id="fmBase"></select><button type="button" id="fmRefresh" class="plain">Refresh</button></div></div>
      <div id="fmRankMsg" role="status">Loading exchange rates…</div>
      <div id="fmRankBody" hidden>
        <div class="picks" id="fmPeriods" role="group" aria-label="Period of the bars"></div>
        <p id="fmRankHead"></p>
        <div class="fmWide" tabindex="0" role="region" aria-label="Currency ranking"><table id="fmRank"></table></div>
        <p id="fmRankNote" class="note"></p>
      </div>
    </section>
    <section>
      <h2>Your portfolio's currencies</h2>
      <div id="fmMineMsg" role="status">Loading your holdings…</div>
      <div id="fmMineBody" hidden>
        <p id="fmMineHead"></p>
        <div class="fmFacts facts" id="fmMineFacts"></div>
        <div class="row"><span class="dim" id="fmShockName">If a currency moves by</span><div class="picks" id="fmShock" role="group" aria-labelledby="fmShockName"></div></div>
        <div class="fmWide" tabindex="0" role="region" aria-label="Your account by currency"><table id="fmMine"></table></div>
        <p id="fmMineNote" class="note"></p>
      </div>
    </section>
    <section>
      <h2>Exchange rate chart</h2>
      <div class="picks" id="fmMajors" role="group" aria-label="Main currency pairs"></div>
      <form class="row" id="fmForm" style="margin-top:10px">
        <label>1 unit of<select id="fmOne"></select></label>
        <button type="button" class="plain" id="fmSwap">Swap</button>
        <label>costs in<select id="fmOther"></select></label>
        <label>Chart shows<select id="fmYears"><option value="1">1 month</option><option value="6">6 months</option><option value="12" selected>1 year</option><option value="60">5 years</option><option value="180">15 years</option></select></label>
      </form>
      <div id="fmPairMsg" role="status">Loading…</div>
      <div id="fmPairBody" hidden>
        <div class="fmFacts facts" id="fmPairFacts"></div>
        <div class="fmChart" id="fmPrice"></div><div class="read"></div>
        <div class="fmPair">
          <div><h3>How much it moves</h3><div class="fmSmall" id="fmVol"></div><div class="read"></div></div>
          <div><h3>Interest rates</h3><div class="key" id="fmInterestKey"></div><div class="fmSmall" id="fmInterest"></div><div class="read"></div></div>
        </div>
        <p id="fmPairNote" class="note"></p>
      </div>
    </section>
    <section>
      <h2>Forward rates</h2>
      <div id="fmForwardMsg" role="status">Loading…</div>
      <div id="fmForwardBody" hidden>
        <p id="fmForwardHead"></p>
        <div class="fmPair">
          <div><div class="key"><span><i style="background:${ONE}"></i>Exchange rate</span><span><i class="dashed" style="border-color:${OTHER}"></i>Forward rate</span></div><div class="fmSmall" id="fmForward"></div><div class="read"></div></div>
          <div><table id="fmForwardTable"></table></div>
        </div>
        <p id="fmForwardNote" class="note"></p>
      </div>
    </section>
    <section>
      <h2>Interest rates by currency</h2>
      <div id="fmRatesMsg" role="status">Loading…</div>
      <div id="fmRatesBody" hidden>
        <p id="fmRatesHead"></p>
        <table id="fmRates"></table>
        <p id="fmRatesNote" class="note"></p>
      </div>
    </section>
    <section>
      <h2>Currency volatility and correlations</h2>
      <div id="fmTogetherMsg" role="status">Loading…</div>
      <div id="fmTogetherBody" hidden>
        <h3>How much each one moves</h3>
        <div class="key"><span><i class="block" style="background:${ONE}"></i>Past year</span><span><i class="block" style="background:var(--act);width:3px"></i>Past month</span></div>
        <table id="fmSwings"></table>
        <h3>Which ones move together</h3>
        <p id="fmMatrixHead"></p>
        <div class="fmScale"><span>−1, opposite ways</span><i></i><span>1, always together. 0 means unrelated.</span></div>
        <div id="fmMatrixBox" tabindex="0" role="region" aria-label="Correlation of each pair of currencies"><table id="fmMatrix"></table></div>
        <p id="fmTogetherNote" class="note"></p>
      </div>
    </section>`;

  // ---------------------------------------------------------------- what is chosen
  const PERIODS = [["day", "1 day"], ["week", "1 week"], ["month", "1 month"], ["quarter", "3 months"], ["ytd", "This year"], ["year", "1 year"]];
  const MAJORS = [["EUR", "USD"], ["USD", "JPY"], ["GBP", "USD"], ["USD", "CAD"], ["AUD", "USD"], ["USD", "CHF"]];
  const AVERAGE = "AVG", KEY = "currencyMarket";
  let names = {USD: "US dollar"};
  const chosen = {base: null, period: "month", one: "EUR", other: "USD", shock: 10};
  try { Object.assign(chosen, JSON.parse(localStorage.getItem(KEY))); } catch {}
  const keep = () => { try { localStorage.setItem(KEY, JSON.stringify(chosen)); } catch {} };    // works without, until the page is reloaded
  if (!PERIODS.some(p => p[0] === chosen.period)) chosen.period = "month";

  const the = code => code === AVERAGE ? "the average currency" : `the ${(names[code] || code).replace(/^Euro$/, "euro")}`;
  const upper = text => text[0].toUpperCase() + text.slice(1);
  const price = v => v.toLocaleString("en-US", v < 20 ? {minimumFractionDigits: 4, maximumFractionDigits: v < 0.1 ? 6 : 4} : {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const rate = v => `${fixed(v, 2)}%`;
  const bar = (n, {at, lines}, look = n < 0 ? "down" : "", mark = null) =>
    `${lines}<div class="fmBar"><i class="${look} ${n < 0 ? "less" : ""}" style="left:${at(Math.min(n, 0))}%;width:${Math.abs(at(n) - at(0))}%"></i>${mark === null ? "" : `<b class="now" style="left:${at(mark)}%"></b>`}</div>`;
  const gridOf = (values, write) => barGrid(Math.min(0, ...values), Math.max(0, ...values), write);
  const facts = rows => rows.map(([name, value, about, look = ""]) => `<div>${name}<b class="${look}">${value}</b>${about}</div>`).join("");
  const monthOf = (iso, every) => every === "month" ? day(iso, {month: "short", year: "numeric"}) : day(iso);

  // Shows a message instead of the body, or keeps the older numbers and says that they are older
  function failed(id, e) { $(`${id}Msg`).textContent = `Couldn't update this at ${clock()}: ${e.message}`; }
  function ready(id, note = "") { $(`${id}Msg`).textContent = note; $(`${id}Body`).hidden = false; }

  function lineChart(id, label, looks, axis) {
    const chart = newChart($(id), {label, axis}), read = $(id).nextElementSibling;
    const lines = looks.map(look => chart.addLineSeries({lineWidth: 2, priceLineVisible: false, lastValueVisible: false, priceFormat: {type: "custom", minMove: 0.000001, formatter: axis}, ...look}));
    let says = () => "";
    chart.subscribeCrosshairMove(e => read.textContent = says(typeof e.time === "string" ? e.time : null));
    return {show(sets, words, about, names) {    // about and names: what it shows and its lines, see graphs.lines
      graphs.add($(id), () => graphs.lines(about, names.map((name, i) => ({name, points: sets[i] || []}))));
      lines.forEach((line, i) => line.setData((sets[i] || []).map(([time, value]) => ({time, value}))));
      says = words;
      read.textContent = words(null);
      chart.timeScale().fitContent();
    }};
  }
  const at = (rows, time) => time ? rows.findLast(([d]) => d <= time) : rows.at(-1);

  // ---------------------------------------------------------------- ranking, volatility and correlations
  let ranked = null, rankId = 0;
  async function loadRanking() {
    const id = ++rankId;
    try {
      const r = await api(`/api/currency-market?base=${chosen.base}`);
      if (id !== rankId) return;
      names = r.names;
      ranked = r;
      fillSelects();
      drawRanking();
      drawTogether();
      drawRates();
    } catch (e) {
      if (id === rankId) { failed("fmRank", e); failed("fmTogether", e); }
    }
  }
  function drawRanking() {
    const r = ranked, key = chosen.period, period = PERIODS.find(p => p[0] === key)[1];
    const rows = r.rows.filter(x => x[key] !== null).sort((a, b) => b[key] - a[key]);
    ready("fmRank", r.failed.length ? `Yahoo didn't send rates for ${r.failed.join(", ")}.` : "");
    if (!rows.length) return;
    $("fmPeriods").innerHTML = PERIODS.map(([k, name]) => `<button type="button" data-period="${k}" aria-pressed="${k === key}">${name}</button>`).join("");
    const when = key === "ytd" ? "this year" : key === "day" ? "in the past day" : `in the past ${period.replace(/^1 /, "")}`;
    const words = x => `${the(x.code)} (${signedPct(x[key])})`;
    $("fmRankHead").textContent = `Strongest ${when}: ${words(rows[0])}. Weakest: ${words(rows.at(-1))}. Measured against ${the(r.base)}.`;
    const grid = gridOf(rows.map(x => x[key]), signedTick), average = r.base === AVERAGE;
    table($("fmRank"), ["Currency", grid.head, ...(average ? [] : [`Price in ${r.base}`]), ...PERIODS.map(p => p[1])], rows.map(x =>
      `<tr><td>${average ? safe(x.name) : `<button class="link" data-pair="${x.code}" title="Show its chart">${safe(x.name)}</button>`}<small>${x.code}</small></td><td>${bar(x[key], grid)}</td>${average ? "" : `<td>${price(x.rate)}</td>`}${PERIODS.map(([k]) => `<td class="${k === key ? "on" : ""}">${change(x[k])}</td>`).join("")}</tr>`));
    graphs.add($("fmRank"), () => ({title: `Currencies against ${average ? "their average" : r.base}, ${period}`, y: "Currency", x: `Change, ${period}, %`, chart: "bar", plot: [2 + !average], source: "Yahoo Finance", columns: [["Currency", "text"], ["Code", "text"], ...(average ? [] : [[`Price in ${r.base}`, "rate"]]), [period, "yield"], ...PERIODS.filter(p => p[0] !== key).map(p => [p[1], "yield"])],
      rows: () => rows.map(x => [x.name, x.code, ...(average ? [] : [x.rate]), x[key], ...PERIODS.filter(p => p[0] !== key).map(([k]) => x[k])])}));
    $("fmRankNote").textContent = (average ? `The average counts all ${r.rows.length} currencies here equally. ` : "The price is what one unit of a currency costs. Click a name for its chart. ") +
      `Exchange rates from Yahoo, latest ${day(rows.map(x => x.date).sort().at(-1))}, and may be delayed. Days on which one rate was far from the days around it are left out as mistakes in the data. The Hong Kong dollar is tied to the US dollar, and China steers the yuan, so these two move little against it.`;
  }
  $("fmPeriods").onclick = e => {
    if (!e.target.dataset.period) return;
    chosen.period = e.target.dataset.period;
    keep();
    drawRanking();
    $("fmPeriods").querySelector("[aria-pressed=true]").focus();
  };
  $("fmBase").onchange = e => { chosen.base = e.target.value; keep(); loadRanking(); };
  $("fmRank").onclick = e => { if (e.target.dataset.pair) { showPair(e.target.dataset.pair, ranked.base); bringUp($("fmMajors").closest("section"), {behavior: "smooth"}); } };

  function drawTogether() {
    const r = ranked, c = r.correlations, rows = [...r.rows].sort((a, b) => b.volatility_year - a.volatility_year);
    ready("fmTogether");
    const grid = gridOf(rows.flatMap(x => [x.volatility_month, x.volatility_year]), pctTick);
    table($("fmSwings"), ["Currency", grid.head, "Past month", "Past year"], rows.map(x => `<tr><td>${safe(x.name)}</td><td>${bar(x.volatility_year, grid, "plainBar", x.volatility_month)}</td><td>${pct(x.volatility_month)}</td><td>${pct(x.volatility_year)}</td></tr>`));
    graphs.add($("fmSwings"), () => ({title: `How far each currency swings against ${the(r.base)}`, y: "Currency", x: "Volatility, % a year", chart: "bar", source: "Yahoo Finance", columns: [["Currency", "text"], ["Past month", "yield"], ["Past year", "yield"]], rows: () => rows.map(x => [x.name, x.volatility_month, x.volatility_year])}));
    graphs.add($("fmMatrixBox"), () => ({title: "Currencies that move together", y: "Correlation, from −1 to 1", about: [["Measured against", the(r.base)], ["Daily changes", `${day(c.from)} to ${day(c.to)}`]], chart: "", source: "Yahoo Finance", columns: [["Currency", "text"], ...c.codes.map(s => [s, "number"])], rows: () => c.matrix.map((row, i) => [c.codes[i], ...row])}));
    const two = v => fixed(Math.abs(v) < 0.005 ? 0 : v, 2), color = v => `color-mix(in oklab, ${v < 0 ? "#2370cd" : "#b8383a"} ${Math.round(Math.abs(v) * 100)}%, #383838)`;
    const [near] = c.closest, [far] = c.furthest;
    $("fmMatrixHead").textContent = near ? `Closest: ${names[near.a]} and ${names[near.b]}, at ${two(near.value)}. Least alike: ${names[far.a]} and ${names[far.b]}, at ${two(far.value)}. Both measured against ${the(r.base)}.` : "";
    $("fmMatrix").innerHTML = `<tr><th><span class="unseen">Name</span></th>${c.codes.map(s => `<th scope="col">${s}</th>`).join("")}</tr>` + c.matrix.map((row, i) =>
      `<tr><th scope="row">${c.codes[i]}</th>${row.map((v, j) => i === j ? `<td style="color:var(--dim)">–</td>` : v === null ? "<td>n/a</td>" : `<td style="background:${color(v)}" title="${safe(names[c.codes[i]])} and ${safe(names[c.codes[j]])}: ${two(v)}">${two(v)}</td>`).join("")}</tr>`).join("");
    $("fmTogetherNote").textContent = `Volatility is how far a currency typically moves in a year, worked out from its daily changes: in about two of three years it ends within that distance of where it began. Correlations use daily changes from ${day(c.from)} to ${day(c.to)}. ` +
      `Everything is measured against ${the(r.base)}, so when that one moves by itself, all others seem to move together. “Measured in” at the top of this tab changes it. Similar currencies are next to each other.`;
  }

  // ---------------------------------------------------------------- your portfolio
  let mine = null, mineId = 0;
  async function loadMine() {
    const id = ++mineId;
    try {
      const r = await api("/api/currency-market/exposure");
      if (id === mineId) { mine = r; drawMine(); }
    } catch (e) {
      if (id === mineId) failed("fmMine", e);
    }
  }
  function drawMine() {
    const r = mine, own = r.currency, money = accountMoney, ownName = the(own);
    ready("fmMine", [r.no_rates.length && `Yahoo has no exchange rates for ${r.no_rates.join(", ")} right now.`,
      r.unread.length && `Yahoo gave no details for ${r.unread.join(", ")}, so ${r.unread.length > 1 ? "they count" : "it counts"} as not known. The app asks again after 15 minutes.`].filter(Boolean).join(" "));
    const size = chosen.shock / 100, abroad = r.rows.filter(x => x.code !== own && x.code !== "?"), unknown = r.rows.find(x => x.code === "?");
    const part = r.total > 0 ? r.foreign / r.total : 0;
    $("fmMineHead").textContent = abroad.length ? `${unknown?.part >= 0.01 ? "At least " : ""}${pct(part, 0)} of your account depends on currencies other than ${ownName}. If they all fell ${chosen.shock}% against it, you would lose about ${money(r.foreign * size, 0)}.`
      : `Nothing in your account is known to depend on a currency other than ${ownName}.`;
    $("fmMineFacts").innerHTML = facts([
      ["In other currencies", money(r.foreign, 0), `${pct(part)} of your account`],
      ...(r.swing === null ? [] : [["Usual swing in a year", `±${money(r.swing, 0)}`, "from exchange rates alone"]]),
      ...(r.gain === null ? [] : [["Exchange rates, past year", signed(r.gain), "on what you own today", tone(r.gain)]]),
      ...(r.so_far === null ? [] : [["Exchange rates, since you bought", signed(r.so_far), "on what is priced in other currencies", tone(r.so_far)]]),
    ]);
    $("fmShock").innerHTML = [5, 10, 20].map(n => `<button type="button" data-shock="${n}" aria-pressed="${n === chosen.shock}">${n}%</button>`).join("");
    const grid = gridOf([...r.rows.map(x => x.part), 0.0001], pctTick);
    const sources = list => list.slice(0, 4).map(f => safe(f.name)).join(", ") + (list.length > 4 ? ` and ${list.length - 4} more` : "");
    // A world fund brings dozens of currencies with a crumb each, so those share a row
    const crumbs = abroad.filter(x => x.part < 0.005), together = crumbs.length > 2;
    const rest = {code: "+", name: `${crumbs.length} smaller currencies`, from: crumbs.map(x => ({name: x.name})), value: crumbs.reduce((sum, x) => sum + x.value, 0), part: crumbs.reduce((sum, x) => sum + x.part, 0), month: null, year: null};
    const rows = together ? [...r.rows.filter(x => !crumbs.includes(x) && x !== unknown), rest, ...(unknown ? [unknown] : [])] : r.rows;
    table($("fmMine"), ["Currency", grid.head, "Value", "Of account", "1 month", "1 year", `A ${chosen.shock}% move`], rows.map(x => {
      const foreign = x.code !== own && x.code !== "?";
      return `<tr><td>${x.code === "?" ? "Not known" : safe(x.name)}<small>${sources(x.from)}</small></td><td>${bar(Math.max(x.part, 0), {...grid, at: v => Math.max(0, grid.at(v))}, foreign ? "plainBar" : "grey")}</td><td>${money(x.value, 0)}</td><td>${pct(x.part)}</td>` +
        (foreign ? `<td>${x.code === "+" ? "" : change(x.month)}</td><td>${x.code === "+" ? "" : change(x.year)}</td><td>±${money(Math.abs(x.value) * size, 0)}</td>` : `<td colspan="3" class="dim">${x.code === own ? "Your portfolio's own currency" : ""}</td>`) + "</tr>";
    }));
    graphs.add($("fmMine"), () => ({title: "Currencies your account depends on", account: true, y: "Currency", x: "Part of the account, %", chart: "bar", plot: [2], source: "Yahoo Finance and the lists of the funds", columns: [["Currency", "text"], ["Value", "money"], ["Part of your account", "yield"], ["Change in 1 month", "yield"], ["Change in 1 year", "yield"]],
      rows: () => r.rows.map(x => [x.code === "?" ? "Not known" : x.name, x.value, x.part, x.month, x.year])}));
    $("fmMineNote").textContent = `A company counts in the currency it reports its results in, so a Japanese company bought in New York counts as yen. A fund counts by what its holdings are priced in, and a fund that hedges its currencies counts in its own. ` +
      `${unknown ? "“Not known” is the part of funds that no free list says. " : ""}Many companies also earn money in other currencies, which no free source breaks down. 1 month and 1 year are how each currency moved against ${ownName}. The swing uses the past year, and in about two of three years exchange rates move your account by less than that. Your own bonds and money in other currencies count in their currency. Short positions and options count as cash.`;
  }
  $("fmShock").onclick = e => {
    if (!e.target.dataset.shock) return;
    chosen.shock = Number(e.target.dataset.shock);
    keep();
    drawMine();
    $("fmShock").querySelector("[aria-pressed=true]").focus();
  };

  // ---------------------------------------------------------------- one pair
  let pair = null, pairId = 0;
  const priceChart = lineChart("fmPrice", "Exchange rate over time", [{color: ONE}], price);
  const volChart = lineChart("fmVol", "Volatility of the exchange rate over time", [{color: ONE}], v => `${fixed(v, 1)}%`);
  const interestChart = lineChart("fmInterest", "Interest rates of both currencies over time", [{color: ONE}, {color: OTHER}], rate);
  let forward = null;
  const pastRange = timeRanges.make("forward", $("fmForward"), {all: "1 year", label: "Past prices", draw: () => drawForward(forward)});
  const forwardChart = lineChart("fmForward", "Past exchange rate and forward rates", [{color: ONE}, {color: OTHER, lineStyle: 2}], price);

  function fillSelects() {
    const options = Object.entries(names).map(([code, name]) => [`${name} (${code})`, code]);
    const fill = (el, list, value) => { if (el.options.length !== list.length) el.replaceChildren(...list.map(o => new Option(...o))); el.value = value; };
    fill($("fmBase"), [...options, ["Average of all", AVERAGE]], chosen.base);
    fill($("fmOne"), options, chosen.one);
    fill($("fmOther"), options, chosen.other);
  }
  function showPair(one, other) {
    if (one === other) other = one === "USD" ? "EUR" : "USD";
    Object.assign(chosen, {one, other});
    keep();
    fillSelects();
    drawMajors();
    loadPair();
    loadForward();
  }
  function drawMajors() {
    $("fmMajors").innerHTML = MAJORS.map(([a, b]) => `<button type="button" data-one="${a}" data-other="${b}" aria-pressed="${a === chosen.one && b === chosen.other}">${a}/${b}</button>`).join("");
  }
  $("fmMajors").onclick = e => {
    const {one, other} = e.target.dataset;
    if (!one) return;
    showPair(one, other);
    $("fmMajors").querySelector("[aria-pressed=true]").focus();
  };
  $("fmForm").onsubmit = e => e.preventDefault();
  $("fmOne").onchange = e => showPair(e.target.value, e.target.value === chosen.other ? chosen.one : chosen.other);    // picking the same one twice swaps them
  $("fmOther").onchange = e => showPair(e.target.value === chosen.one ? chosen.other : chosen.one, e.target.value);
  $("fmSwap").onclick = () => showPair(chosen.other, chosen.one);
  $("fmYears").onchange = () => { if (pair) drawPair(); };

  async function loadPair() {
    const id = ++pairId;
    if (pair && (pair.one !== chosen.one || pair.other !== chosen.other)) $("fmPairMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/currency-market/pair?one=${chosen.one}&other=${chosen.other}`);
      if (id === pairId) { pair = r; drawPair(); }
    } catch (e) {
      if (id === pairId) failed("fmPair", e);
    }
  }
  const back = months => { const d = new Date(); d.setMonth(d.getMonth() - months); return d.toISOString().slice(0, 10); };
  function drawPair() {
    const r = pair, months = Number($("fmYears").value), from = back(months), longer = back(Math.max(months, 12)), title = `${r.one}/${r.other}`;
    ready("fmPair");
    const shown = r.points.filter(([d]) => d >= from), moved = shown.length > 1 ? shown.at(-1)[1] / shown[0][1] - 1 : null;
    const [a, b] = [r.interest[r.one], r.interest[r.other]];
    $("fmPairFacts").innerHTML = facts([
      [`1 ${r.one} costs`, `${price(r.rate)} ${r.other}`, day(r.date)],
      [$("fmYears").selectedOptions[0].text, signedPct(moved), "change over the chart", tone(moved)],
      ["Past year's range", `${price(r.low)} to ${price(r.high)}`, r.place === null ? "" : `now ${pct(r.place, 0)} of the way up`],
      ["Volatility, 3 months", pct(r.volatility), `higher than on ${pct(r.calmer, 0)} of days since ${r.volatility_since.slice(0, 4)}`],
      ["Interest rate gap", a && b ? `${a.now >= b.now ? "+" : ""}${fixed(a.now - b.now, 2)} points` : "n/a", a && b ? `${r.one} ${rate(a.now)}, ${r.other} ${rate(b.now)}` : `no rate for ${[r.one, r.other].filter(c => !r.interest[c]).join(" and ")} right now`],
    ]);
    priceChart.show([shown], time => { const p = at(shown, time); return p ? `${title}, ${day(p[0])}: ${price(p[1])}` : ""; },
      {title: `${title} exchange rate, ${$("fmYears").selectedOptions[0].text}`, y: `Price of 1 ${r.one} in ${r.other}`, kind: "rate", source: "Yahoo Finance"}, [`1 ${r.one} in ${r.other}`]);
    const vol = r.volatility_points.filter(([d]) => d >= from);
    volChart.show([vol], time => { const p = at(vol, time); return p ? `${time ? "" : "Latest, "}${day(p[0])}: ${fixed(p[1], 1)}% a year` : ""; },
      {title: `Volatility of ${title}, ${$("fmYears").selectedOptions[0].text}`, y: "Volatility over 3 months, % a year", kind: "yield", per: 100, source: "Yahoo Finance"}, ["Volatility"]);
    const sets = [r.one, r.other].map(c => (r.interest[c]?.points || []).filter(([d]) => d >= longer));
    $("fmInterestKey").innerHTML = [r.one, r.other].map((c, i) => `<span><i style="background:${[ONE, OTHER][i]}"></i>${c}${r.interest[c] ? "" : ", none right now"}</span>`).join("");
    interestChart.show(sets, time => [r.one, r.other].map((c, i) => { const p = at(sets[i], time); return p ? `${c} ${rate(p[1])} (${monthOf(p[0], r.interest[c].every)})` : `${c} no figure`; }).join(", "),
      {title: `Interest rates of ${r.one} and ${r.other}`, y: "Interest rate, % a year", kind: "yield", per: 100, source: [...new Set([a, b].filter(Boolean).map(x => x.source).filter(Boolean))].join(", ")}, [r.one, r.other]);
    $("fmPairNote").textContent = `A rising line means that ${the(r.one)} gets stronger against ${the(r.other)}. Volatility is worked out from the daily changes of the past 3 months. ` +
      `Money tends to move to currencies that pay more interest, so a change in the gap often moves the exchange rate, but a high rate alone doesn't make a currency rise. ` +
      (a && b && a.kind !== b.kind ? `The two interest rates aren't of the same kind (${r.one}: ${a.kind}, ${r.other}: ${b.kind}), so the gap is approximate. ` : "") + "The chart of interest rates shows at least a year, because many of them come out once a month.";
  }

  // ---------------------------------------------------------------- forward rates
  let forwardId = 0;
  async function loadForward() {
    const id = ++forwardId;
    try {
      const r = await api(`/api/currency-market/forward?one=${chosen.one}&other=${chosen.other}`);
      if (id === forwardId) drawForward(r);
    } catch (e) {
      if (id === forwardId) failed("fmForward", e);
    }
  }
  function drawForward(r) {
    forward = r;
    if (!r.rows.length) {
      $("fmForwardBody").hidden = true;
      const why = r.missing.map(c => names[c]).join(" or the ");
      $("fmForwardMsg").textContent = r.expected?.length ? `No forward rates for the ${why} right now. Try again in 15 minutes.` : `No free source has reliable forward rates for the ${why}.`;
      return;
    }
    ready("fmForward");
    const last = r.rows.at(-1), up = last.change >= 0, some = Math.abs(last.change) >= 0.0005;
    $("fmForwardHead").textContent = `Agreeing today to exchange ${r.one} for ${r.other} in ${last.name} gives about ${price(last.rate)}, ` +
      (some ? `${pct(Math.abs(last.change))} ${up ? "above" : "below"} today's ${price(r.rate)}.` : `the same as today's ${price(r.rate)}.`);
    // A point for each weekday, because the chart gives every point the same room and the months ahead would shrink to nothing
    const ends = [[r.rate_day, r.rate], ...r.rows.map(x => [x.day, x.rate])], line = [ends[0]];
    for (let i = 1; i < ends.length; i++) {
      const [start, end] = [ends[i - 1], ends[i]].map(([d]) => Date.parse(d));
      for (let t = start + 864e5; t <= end; t += 864e5) if (t === end || new Date(t).getUTCDay() % 6) line.push([new Date(t).toISOString().slice(0, 10), ends[i - 1][1] * (ends[i][1] / ends[i - 1][1]) ** ((t - start) / (end - start))]);
    }
    const past = pastRange.cut(r.past);
    forwardChart.show([past, line], time => {
      if (!time || time <= r.rate_day) { const p = at(past, time) || past[0]; return `${r.one}/${r.other}, ${day(p[0])}: ${price(p[1])}`; }
      const p = at(line, time);
      return `Forward for ${day(p[0])}: ${price(p[1])}`;
    }, {title: `${r.one}/${r.other}: ${pastRange.past || "the past year"} and forward rates`, y: `Price of 1 ${r.one} in ${r.other}`, kind: "rate", about: [["Forward rates", "Not a forecast. They make up for the gap in interest rates"]], source: "Yahoo Finance and futures of the Chicago Mercantile Exchange"}, ["Exchange rate", "Forward rate"]);
    table($("fmForwardTable"), ["Exchange in", "Rate", "Against today", "As a yearly rate"], [`<tr><td>Today</td><td>${price(r.rate)}</td><td></td><td></td></tr>`, ...r.rows.map(x =>
      `<tr><td>${x.name}<small>${day(x.day)}</small></td><td>${price(x.rate)}</td><td>${signedPct(x.change, 2)}</td><td>${signedPct(x.yearly, 2)}</td></tr>`)]);
    $("fmForwardNote").textContent = `A forward rate is not a forecast. It makes up for the gap in interest rates: the currency that pays less interest costs more later. The yearly rate is about what hedging adds or costs. ` +
      (r.day ? `Worked out from the currency futures of the Chicago Mercantile Exchange on ${day(r.day)}, through Yahoo: today's rate, moved by the steps between contracts for different dates. ` : "") +
      (r.estimated.length ? `There are no futures on Yahoo for ${r.estimated.map(c => the(c)).join(" and ")}, so that part is an estimate from 3-month interest rates, and stops at 3 months. ` : "") +
      (r.rows.length < 4 && !r.estimated.length ? "Later dates are missing because no contract with a price goes that far. " : "") + "Banks add their own margin.";
  }

  // ---------------------------------------------------------------- interest rates
  let interest = null;
  async function loadRates() {
    try {
      interest = await api("/api/currency-market/interest");
      drawRates();
    } catch (e) {
      failed("fmRates", e);
    }
  }
  function drawRates() {
    if (!interest || !ranked) return;    // the gap needs the currency that everything is measured in
    const rows = Object.entries(interest.rates).sort((a, b) => b[1].now - a[1].now);
    if (!rows.length) { $("fmRatesMsg").textContent = "No interest rates right now. Try again in 15 minutes."; return; }
    ready("fmRates", interest.failed.length ? `No answer from ${interest.failed.join(" and ")}, so some rates are missing or older.` : "");
    const base = interest.rates[ranked.base], grid = gridOf(rows.map(r => r[1].now), (v, digits) => `${fixed(v, digits)}%`);
    $("fmRatesHead").textContent = `Highest: ${the(rows[0][0])} at ${rate(rows[0][1].now)}. Lowest: ${the(rows.at(-1)[0])} at ${rate(rows.at(-1)[1].now)}.`;
    table($("fmRates"), ["Currency", grid.head, "Interest rate", ...(base ? [`Against ${ranked.base}`] : [])], rows.map(([code, r]) => `<tr><td>${safe(names[code])}<small>${upper(r.kind)}, ${monthOf(r.day, r.every)}</small></td><td>${bar(r.now, grid, "plainBar")}</td><td>${rate(r.now)}</td>` +
      (base ? `<td>${code === ranked.base ? "" : `${r.now > base.now ? "+" : ""}${fixed(r.now - base.now, 2)} points`}</td>` : "") + "</tr>"));
    graphs.add($("fmRates"), () => ({title: "Interest rate of each currency", y: "Currency", x: "Interest rate, % a year", chart: "bar", plot: [2], source: [...new Set(rows.map(r => r[1].source))].join("; "),
      columns: [["Currency", "text"], ["Code", "text"], ["Interest rate", "yield"], ["Kind of rate", "text"], ["Date", "date"]], rows: () => rows.map(([code, r]) => [names[code], code, r.now / 100, upper(r.kind), r.day])}));
    const missing = Object.keys(names).filter(c => !interest.rates[c]);
    $("fmRatesNote").textContent = `Most are what banks charge each other for 3 months, as the average of a month. For the pound it is the overnight rate, and for the rupee and the real the central bank's rate, because nothing better is free, so compare those with care. ` +
      `${missing.length ? `Missing: ${missing.map(c => names[c]).join(", ")}. ` : ""}Sources: ${[...new Set(rows.map(r => r[1].source))].join("; ")}.`;
  }

  // ---------------------------------------------------------------- reads nothing until the tab is opened
  let started = false, loading = null;
  const isOpen = () => panel.classList.contains("open");
  function start() {
    if (!isOpen() || started) return;
    started = true;
    chosen.base ||= shownPortfolio.currency;
    drawMajors();
    loading = Promise.all([loadRanking(), loadMine(), loadPair(), loadForward(), loadRates()]);
  }
  addEventListener("hashchange", start);
  document.addEventListener("showpair", e => {    // from the Economy tab, such as USD/CAD
    const [one, other] = e.detail.split("/");
    if (started) showPair(one, other);
    else {
      Object.assign(chosen, {one, other});
      keep();
      start();
    }
    bringUpLoading($("fmMajors").closest("section"), loading);
  });
  const prices = () => Promise.all([loadRanking(), loadMine(), loadPair(), loadForward()]);
  document.addEventListener("autorefresh", () => { if (started && isOpen()) prices(); });
  keepFresh($("fmRatesMsg").closest("section"), 180, () => { if (started) return loadRates(); });    // most are averages of a month
  $("fmRefresh").onclick = async () => {
    $("fmRefresh").disabled = true;
    await Promise.all([prices(), loadRates()]);
    $("fmRefresh").disabled = false;
  };
  for (const event of ["traded", "cashchanged"]) document.addEventListener(event, () => { if (started) loadMine(); });
  start();
})();
