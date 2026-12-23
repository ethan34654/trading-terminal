// The account next to SPY, QQQ and XIU, and the profit of each stock. Uses $, api, money, table, tone and clock from index.html.
(() => {
  const ACCOUNT = "#c98500", FUND = "#3987e5";
  const benchmarks = document.createElement("section");
  benchmarks.innerHTML = `
    <style>
      #benchHead{font-size:18px;margin:0 0 8px}
      #benchKey{display:flex;flex-wrap:wrap;gap:8px 20px;align-items:center;margin-top:14px}
      #benchKey i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
      #benchChart{height:220px;margin:8px 0}
      #benchDay{min-height:20px}
      #benchDay,#benchNote,#benchTable .dim,#gainNote{color:var(--dim)}
      #benchTable .dim{display:block}
      #benchMsg,#gainMsg{color:var(--act)}
      #benchNote,#gainNote{max-width:100ch;margin-top:8px}
    </style>
    <h2>Your returns against SPY, QQQ and XIU</h2>
    <div id="benchBody" hidden>
      <p id="benchHead"></p>
      <table id="benchTable"></table>
      <div id="benchKey"><span><i style="background:${ACCOUNT}"></i>Your account</span>
        <span><i style="background:${FUND}"></i><select id="benchFund" aria-label="Fund to draw in the chart"></select></span></div>
      <div id="benchChart"></div>
      <div id="benchDay"></div>
    </div>
    <div id="benchNote">Loading…</div>
    <div id="benchMsg" role="status"></div>`;
  const gains = document.createElement("section");
  gains.innerHTML = `
    <style>
      #gainHead{font-size:18px;margin:0 0 8px}
      #gainBody .scroll{max-height:560px}
      #gainTable td:first-child{width:36%;min-width:130px}
      #gainTable .bar{position:relative;height:8px;margin-top:5px}
      #gainTable .bar i{position:absolute;top:0;height:100%}
      #gainTable .bar i.up{background:var(--up);border-radius:0 4px 4px 0}
      #gainTable .bar i.down{background:var(--down);border-radius:4px 0 0 4px}
      #gainTable .bar b{position:absolute;top:-3px;height:14px;width:1px;background:var(--dim)}
      #gainTable .dim{color:var(--dim)}
    </style>
    <h2>Where your profit came from</h2>
    <div id="gainBody" hidden>
      <p id="gainHead"></p>
      <div class="scroll" tabindex="0" role="region" aria-label="Profit of each stock"><table id="gainTable"></table></div>
    </div>
    <div id="gainNote">Loading…</div>
    <div id="gainMsg" role="status"></div>`;
  $("perfBody").closest("section").after(benchmarks, gains);

  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const sign = n => n > 0 ? "+" : "";
  const percent = n => `${sign(n)}${((Math.abs(n) < 0.00005 ? 0 : n) * 100).toFixed(2)}%`;
  const signed = n => sign(n) + money(n);
  const two = n => n === null ? "–" : (Math.abs(n) < 0.005 ? 0 : n).toFixed(2);

  // ---------------------------------------------------------------- funds
  let chart, accountLine, fundLine, shown = null;
  let latest = 0, latestGains = 0;    // so an older, slower reply can't replace a newer one

  function makeChart() {
    chart = LightweightCharts.createChart($("benchChart"), {
      autoSize: true,
      handleScroll: false,    // always shows the whole history, so the page scrolls normally over it
      handleScale: false,
      layout: {background: {color: "#162433"}, textColor: "#8ea3b5"},
      grid: {vertLines: {visible: false}, horzLines: {color: "#223446"}},
      localization: {priceFormatter: n => `${sign(n)}${n.toFixed(1)}%`}
    });
    const line = color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false});
    fundLine = line(FUND);
    accountLine = line(ACCOUNT);
    chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
    chart.subscribeCrosshairMove(e => showDay(shown ? shown.times.indexOf(e.time) : -1));
  }

  function showDay(i) {
    const fund = $("benchFund").value;
    $("benchDay").textContent = i < 0 ? "Point at the chart to see a day's returns."
      : `${day(shown.times[i])}: your account ${percent(shown.lines.account[i] - 1)}` + (fund ? `, ${fund} ${percent(shown.lines[fund][i] - 1)}` : "");
  }

  function drawChart() {
    if (!chart) makeChart();
    const points = name => name ? shown.lines[name].map((v, i) => ({time: shown.times[i], value: (v - 1) * 100})) : [];
    accountLine.setData(points("account"));
    fundLine.setData(points($("benchFund").value));
    chart.timeScale().fitContent();
    showDay(-1);
  }
  $("benchFund").onchange = drawChart;

  function drawFunds(r) {
    $("benchBody").hidden = !r.days;
    if (!r.days) {
      $("benchNote").textContent = "Nothing to compare yet. This starts the trading day after your first trade.";
      return;
    }
    shown = r;
    const funds = Object.keys(r.rows).filter(name => name !== "account"), own = r.rows.account.return;
    const beaten = funds.filter(name => own > r.rows[name].return);
    $("benchHead").textContent = !funds.length ? `Your account returned ${percent(own)}.`
      : `Your account returned ${percent(own)}, ` + (beaten.length === funds.length ? `more than ${funds.join(", ")}.`
        : beaten.length ? `more than ${beaten.join(" and ")} but not ${funds.filter(f => !beaten.includes(f)).join(" or ")}.` : `less than ${funds.join(", ")}.`);
    const enough = r.days >= r.min_days;
    const row = (name, title, about) => {
      const m = r.rows[name];
      return `<tr><td>${title}<span class="dim">${about}</span></td><td class="${tone(m.return)}">${percent(m.return)}</td><td>${name === "account" ? "" : percent(own - m.return)}</td><td>${percent(m.worst_drop)}</td>` +
        (enough ? `<td>${(m.volatility * 100).toFixed(1)}%</td><td>${two(m.sharpe)}</td><td>${two(m.sortino)}</td><td>${two(m.beta)}</td>` : "") + "</tr>";
    };
    table($("benchTable"), ["", "Return", "You against it", "Biggest drop", ...(enough ? ["Volatility", "Sharpe", "Sortino", "Beta"] : [])],
      [row("account", "Your account", "Cash included"), ...funds.map(name => row(name, name, r.about[name]))]);
    const picked = $("benchFund").value;
    $("benchFund").innerHTML = funds.map(name => `<option>${name}</option>`).join("");
    if (funds.includes(picked)) $("benchFund").value = picked;
    drawChart();
    $("benchNote").textContent = `${r.days} trading ${r.days === 1 ? "day" : "days"} since ${day(r.times[0])}, the last close before your first trade. ` +
      (enough ? `The ratios use a safe rate of ${(r.risk_free * 100).toFixed(2)}%, and under a few years chance can move them a lot. Beta is against SPY. `
        : `Volatility, Sharpe, Sortino and beta of your own results appear after ${r.min_days} trading days, because fewer say almost nothing. Until then, Portfolio risk shows them for the stocks you hold today. `) +
      "Dividends count on every side. Cash you add or remove doesn't count as a return, so this can differ a little from the percentage above, which is your profit as part of the money you put in." +
      (r.missing.length ? ` Yahoo had no usable prices for ${r.missing.join(", ")}.` : "");
  }

  // ---------------------------------------------------------------- profit of each stock
  function drawGains(r) {
    $("gainBody").hidden = !r.stocks.length;
    if (!r.stocks.length) {
      $("gainNote").textContent = "Nothing yet. This starts with your first trade.";
      return;
    }
    const cents = n => Math.round(n * 100) / 100;
    const best = r.stocks[0], worst = r.stocks.at(-1);
    $("gainHead").textContent = `Your account has ${cents(r.total) < 0 ? "lost" : "made"} ${money(Math.abs(r.total))} so far.` +
      (cents(best.profit) > 0 ? ` ${best.symbol} added the most, ${money(best.profit)}.` : "") +
      (cents(worst.profit) < 0 ? ` ${worst.symbol} cost you the most, ${money(-worst.profit)}.` : "");
    const rows = [...r.stocks, ...(r.other ? [{symbol: "Other changes to your cash", profit: r.other, held: true}] : [])];
    const low = Math.min(0, ...rows.map(s => s.profit)), high = Math.max(0, ...rows.map(s => s.profit)), span = high - low || 1;
    const zero = -low / span * 100;
    const bar = n => `<div class="bar"><i class="${tone(n)}" style="left:${n < 0 ? (n - low) / span * 100 : zero}%;width:${Math.abs(n) / span * 100}%"></i><b style="left:${zero}%"></b></div>`;
    const part = n => r.most_put_in > 0 ? percent(n / r.most_put_in) : "–";
    table($("gainTable"), ["Stock", "Profit", "From price", "From dividends", "Added to your return", "On what you paid"], rows.map(s =>
      `<tr><td>${s.symbol}${s.held ? "" : ` <span class="dim">sold</span>`}${bar(s.profit)}</td><td class="${tone(s.profit)}">${signed(s.profit)}</td>` +
      (s.bought ? `<td>${signed(s.profit - s.dividends)}</td><td>${money(s.dividends)}</td>` : "<td></td><td></td>") +
      `<td>${part(s.profit)}</td><td>${s.bought ? percent(s.profit / s.bought) : ""}</td></tr>`));
    $("gainNote").textContent = `Counts everything since your first trade, including stocks you have sold. "Added to your return" is each profit as part of ${money(r.most_put_in)}, the most you have put in at one time, so the column adds up to your total return of ${part(r.total)}.`;
  }

  async function updateFunds() {
    const id = ++latest;
    try {
      const r = await api("/api/benchmarks");
      if (id !== latest) return;
      drawFunds(r);
      $("benchMsg").textContent = "";
    } catch (e) {
      if (id !== latest) return;
      if ($("benchNote").textContent === "Loading…") $("benchNote").textContent = "";
      $("benchMsg").textContent = `Couldn't update the comparison at ${clock()}: ${e.message}`;
    }
  }

  async function updateGains() {
    const id = ++latestGains;
    try {
      const r = await api("/api/attribution");
      if (id !== latestGains) return;
      drawGains(r);
      $("gainMsg").textContent = "";
    } catch (e) {
      if (id !== latestGains) return;
      if ($("gainNote").textContent === "Loading…") $("gainNote").textContent = "";
      $("gainMsg").textContent = `Couldn't update your profits at ${clock()}: ${e.message}`;
    }
  }

  const update = () => { updateFunds(); updateGains(); };
  document.addEventListener("autorefresh", update);
  document.addEventListener("traded", update);
  document.addEventListener("cashchanged", update);
  update();
})();
