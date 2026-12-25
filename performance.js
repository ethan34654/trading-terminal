// Account value compared with the S&P 500, and the switch to the other indexes, which benchmarks.js draws in the same section. Uses $, api, retry, accountMoney, tone and clock from index.html.
const performanceNow = (() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const ACCOUNT = "#c98500", SP500 = "#3987e5";
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #vsPick{margin-bottom:12px}
      #perfStats{display:flex;flex-wrap:wrap;gap:8px 32px}
      #perfStats .name{color:var(--dim)}
      #perfStats i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
      #perfStats b{display:block;font-size:20px;font-weight:600}
      #perfChart{height:260px;margin:12px 0 8px}
      #perfNote{color:var(--dim)}
      #perfEarly:empty{display:none}
      #perfMsg{color:var(--act)}
    </style>
    <h2>Your account against the indexes</h2>
    <div id="vsPick" class="picks" role="group" aria-label="What to compare with">
      <button type="button" data-vs="sp500">S&amp;P 500</button><button type="button" data-vs="all">All indexes</button></div>
    <div id="vs-sp500">
    <div id="perfBody" hidden>
      <div id="perfStats"></div>
      <div id="perfChart"></div>
      <div id="perfDay" class="read"></div>
      <p id="perfEarly"></p>
    </div>
    <div id="perfNote" class="note">Loading…</div>
    <div id="perfMsg" role="status"></div>
    </div>
    <div id="vs-all" hidden></div>`;
  $("holdings").closest("section").after(section);

  // Which of the two graphs shows
  function show(view) {
    for (const b of $("vsPick").children) {
      b.setAttribute("aria-pressed", b.dataset.vs === view);
      $(`vs-${b.dataset.vs}`).hidden = b.dataset.vs !== view;
    }
  }
  let view = "sp500";
  try { if (localStorage.getItem("comparedWith") === "all") view = "all"; } catch { /* starts with the S&P 500 */ }
  show(view);
  $("vsPick").onclick = e => {
    const {vs} = e.target.dataset;
    if (!vs) return;
    show(vs);
    try { localStorage.setItem("comparedWith", vs); } catch { /* it lasts until the page is closed */ }
  };

  const dollars = n => accountMoney(n, 0);
  const day = (iso, year) => new Date(iso + "T00:00").toLocaleDateString("en-US",
    {month: "short", day: "numeric", ...(year && {year: "numeric"})});
  const percent = n => signedPct(n, 2);

  const range = timeRanges.make("performance", $("perfChart"), {all: "Since your first trade", few: "Shorter ranges appear as your history grows.", draw: () => {
    $("perfMsg").textContent = "Updating…";
    update();
  }});

  let chart, account, sp500;
  let points = [];
  let last = null, problem = "";    // the reply on screen, and what went wrong since
  let latest = 0;    // so an older, slower reply can't replace a newer one

  // Made on first use, because the chart needs a visible box to fit its lines to.
  function makeChart() {
    chart = newChart($("perfChart"), {label: "Your account and the same money in the S&P 500", axis: dollars});
    const line = color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false, priceFormat: {type: "price", precision: 0, minMove: 1}});
    sp500 = line(SP500);
    account = line(ACCOUNT);
    chart.subscribeCrosshairMove(e => showDay(points.find(p => p.time === e.time)));
  }

  function showDay(p) {
    $("perfDay").textContent = p ? `${day(p.time, true)}: your account ${money(p.account)}, S&P 500 ${money(p.sp500)}`
      : "Point at the chart to see a day's values.";
  }

  function draw(r) {
    points = r.points;
    range.offer(r.ranges, r.range);
    const days = points.length - 1;    // the first point is the starting line
    $("perfBody").hidden = days < 1;
    if (!points.length) {
      $("perfNote").textContent = "Nothing to compare yet. The chart starts with your first trade.";
      return;
    }
    if (days < 1) {
      $("perfNote").textContent = `Your first trade was on ${day(r.first_trade, true)}. The comparison starts when there are market prices for the next trading day.`;
      return;
    }
    const start = points[0], now = points[days];
    const cents = n => Math.round(n * 100);
    const gap = (cents(now.account) - cents(now.sp500)) / 100;    // so it matches the two totals as shown
    // Cash added since the first trade isn't profit. Percentages are of the most money put in at one time.
    const profit = value => value - r.put_in;
    const stat = (name, color, value) => `<div><span class="name"><i style="background:${color}"></i>${name}</span>
      <b>${money(value)}</b><span class="${tone(profit(value))}">${signed(profit(value))} (${percent(profit(value) / r.most_put_in)})</span></div>`;
    $("perfStats").innerHTML = stat("Your account", ACCOUNT, now.account) + stat("Same money in the S&amp;P 500", SP500, now.sp500) +
      `<div><span class="name">Difference</span><b>${money(Math.abs(gap))} (${pct(Math.abs(gap) / r.most_put_in, 2)})</b>${gap === 0 ? "Level with the S&amp;P 500" : `${gap > 0 ? "Ahead of" : "Behind"} the S&amp;P 500`}</div>`;

    if (days > 1) {
      const moves = points.slice(1).map((p, i) => ({time: p.time, part: p.growth / points[i].growth - 1})).sort((a, b) => b.part - a.part);
      const moved = (name, {time, part}) => `<div><span class="name">${name}</span><b>${change(part, 2)}</b>${day(time, true)}</div>`;
      $("perfStats").innerHTML += moved("Your best day", moves[0]) + moved("Your worst day", moves.at(-1));
    }

    if (!chart) makeChart();
    account.setData(points.map(p => ({time: p.time, value: p.account})));
    sp500.setData(points.map(p => ({time: p.time, value: p.sp500})));
    chart.timeScale().fitContent();
    graphs.add($("perfChart"), () => graphs.lines({title: `Your account and the same money in the S&P 500${range.past && `, ${range.past}`}`, account: true, y: `Value, ${shownPortfolio.currency}`, kind: "money", source: "Yahoo Finance. The S&P 500 counts dividends (^SP500TR)"},
      [{name: "Your account", points: points.map(p => [p.time, p.account])}, {name: "Same money in the S&P 500", points: points.map(p => [p.time, p.sp500])}]));
    showDay();

    const early = r.range !== "all" ? "" : days === 1 ? "There is only one trading day so far, so each line is just a start and an end. The chart adds a point every trading day. "
      : days < 20 ? `Only ${days} trading days so far, which is too few to judge your trades by. ` : "";
    const changes = !r.changes ? "" : ` Cash you added or withdrew goes in or out of both lines, so it can make them jump without being a profit or a loss. Percentages are of ${money(r.most_put_in)}, ${r.range === "all" ? "the most you have put in at one time" : "the most that was in at one time, counting what the account was worth at the start"}.` +
      (points.some(p => p.sp500 < 0) ? " The S&P 500 line is below zero where you had taken out more than that side was worth." : "");
    const missing = r.missing.length ? `No prices found for ${r.missing.join(", ")}, so the price you last traded at is used.` : "";
    $("perfEarly").textContent = early + missing;
    $("perfNote").textContent = `Both start at ${dollars(start.account)} at the ${day(start.time, true)} close, ${r.range === "all" ? "the last one before your first trade" : "where this range starts, and every number here counts from there"}. Both count dividends: yours go to your cash, and the S&P 500's are reinvested.${shownPortfolio.currency === "USD" ? "" : ` The S&P 500 is counted in ${shownPortfolio.currency} too, at each day's exchange rate.`}${changes}`;
  }

  const again = retry(() => update());
  async function update() {
    const id = ++latest;
    try {
      const r = await api(`/api/performance?period=${range.wanted}`);
      if (id !== latest) return;
      last = {...r, at: Date.now()};
      problem = "";
      again.worked();
      draw(r);
      $("perfMsg").textContent = "";
      document.dispatchEvent(new Event("performance"));    // the dashboard listens for this
    } catch (e) {
      if (id !== latest) return;
      if ($("perfNote").textContent === "Loading…") $("perfNote").textContent = "";
      $("perfMsg").textContent = `Couldn't update the comparison at ${clock()}: ${e.message}`;
      problem = e.message;
      again.failed();
      document.dispatchEvent(new Event("performance"));
    }
  }

  document.addEventListener("autorefresh", update);
  document.addEventListener("traded", update);
  document.addEventListener("cashchanged", update);
  update();

  // For the dashboard: the numbers on screen, or the next ones if there are none yet
  return async () => {
    if (!last && !problem) await new Promise(done => document.addEventListener("performance", done, {once: true}));
    if (!last) throw new Error(problem);
    return last;
  };
})();
