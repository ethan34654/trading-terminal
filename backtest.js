// Strategy backtest section. Uses $, api, money, tone and table from index.html.
(() => {
  const STRATEGY = "#338ced", HOLD = "#e76624";
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #backtest{align-items:end}
      #backtest label{display:grid;gap:4px;color:var(--dim)}
      #backtest label>*{color:var(--text)}
      #backtest label[hidden]{display:none}
      #backtest input[type=number]{width:130px}
      #btRuleText{color:var(--dim);margin:0 0 12px}
      #btMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #btHead{font-size:18px}
      #btLegend{gap:16px;margin-top:12px;min-height:20px}
      #btLegend i{display:inline-block;width:16px;height:2px;margin-right:6px;vertical-align:middle}
      #btChart{height:300px;margin:8px 0 12px}
      #btNote{color:var(--dim);padding-left:18px}
      #btOut h3{font-size:14px;margin:12px 0 4px}
    </style>
    <h2>Strategy backtest</h2>
    <p id="btRuleText"></p>
    <form id="backtest" class="row">
      <label>Company or ticker<input id="btSymbol" required maxlength="10"></label>
      <label>Rule<select id="btRule">
        <option value="1 20">Price and its 20-day average</option>
        <option value="20 50">20-day and 50-day averages</option>
        <option value="50 200">50-day and 200-day averages</option>
        <option value="own">Your own averages</option>
      </select></label>
      <label class="btOwn" hidden>Short average, days<input id="btFast" type="number" min="1" max="249" step="1" value="10"></label>
      <label class="btOwn" hidden>Long average, days<input id="btSlow" type="number" min="2" max="250" step="1" value="100"></label>
      <label>Past prices<select id="btPeriod">
        <option value="1y">1 year</option><option value="2y">2 years</option>
        <option value="5y" selected>5 years</option><option value="10y">10 years</option>
      </select></label>
      <button>Run backtest</button>
    </form>
    <div id="btMsg" role="status"></div>
    <div id="btOut" hidden>
      <div id="btHead"></div>
      <div id="btLegend" class="row">
        <span><i style="background:${STRATEGY}"></i>The rule <b id="btStrategy"></b></span>
        <span><i style="background:${HOLD}"></i>Just holding <b id="btHold"></b></span>
        <span id="btDay"></span>
      </div>
      <div id="btChart"></div>
      <table id="btStats"></table>
      <ul id="btNote" class="note">
        <li>A signal uses the day's closing price, so the trade happens at the next day's opening price.</li>
        <li>Trading costs and taxes are left out. The rule trades more often than holding, so they would hurt it more.</li>
        <li>Cash earns no interest while the rule is out of the stock.</li>
        <li>Each trade uses all the money and can buy part of a share.</li>
        <li id="btStartNote"></li>
        <li>Prices are adjusted for splits and dividends, so both sides count dividends as reinvested, and older prices differ from what the stock traded at then.</li>
        <li>If the market is open, the last day uses the latest price instead of a close.</li>
        <li>This is one stock over one period. A rule that worked in the past can fail in the future.</li>
      </ul>
      <h3 id="btTradesTitle">Trades the rule made</h3>
      <div class="scroll" tabindex="0" role="region" aria-labelledby="btTradesTitle"><table id="btTrades"></table></div>
    </div>`;
  $("panel-research").append(section);

  const day = n => `${n}-day average`;
  const crossing = (fast, slow) => `${fast === 1 ? "the price closes" : `the ${day(fast)} crosses`} above ${fast === 1 ? "its" : "the"} ${day(slow)}`;
  function windows() {
    const rule = $("btRule").value;
    return rule === "own" ? [Number($("btFast").value), Number($("btSlow").value)] : rule.split(" ").map(Number);
  }
  function describe() {
    const own = $("btRule").value === "own";
    section.querySelectorAll(".btOwn").forEach(l => {
      l.hidden = !own;
      l.querySelector("input").required = own;
    });
    const [fast, slow] = windows();
    $("btRuleText").textContent = `Buy when ${fast && slow ? crossing(fast, slow) : "the short average crosses above the long one"}, and sell when it falls back below. How would that have done against just holding the stock?`;
  }

  const written = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const pct = n => fixed(n * 100, 1) + "%";
  let chart, strategy, hold, last;
  let latest = 0;

  function legend(date, a, b) {
    $("btDay").textContent = date ? written(date) : "";
    $("btStrategy").textContent = money(a);
    $("btHold").textContent = money(b);
  }

  // Made on the first run, because the chart can't measure itself while the section is hidden.
  function makeChart() {
    chart = newChart($("btChart"), {
      autoSize: true,
      handleScroll: false,
      handleScale: false,
      timeScale: {minBarSpacing: 0.01},   // the default can't fit 10 years on screen
      layout: {background: {color: "#162433"}, textColor: "#8ea3b5"},
      grid: {vertLines: {color: "#223446"}, horzLines: {color: "#223446"}},
      localization: {priceFormatter: n => "$" + Math.round(n).toLocaleString("en-US")}
    });
    const line = color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false});
    hold = line(HOLD);
    strategy = line(STRATEGY);
    chart.subscribeCrosshairMove(e => {
      const a = e.seriesData.get(strategy), b = e.seriesData.get(hold);
      if (a && b) legend(e.time, a.value, b.value);
      else legend(last.time, last.strategy, last.hold);
    });
  }

  function draw(r) {
    const s = r.strategy, h = r.hold;
    const gap = s.final - h.final;
    last = r.curve[r.curve.length - 1];
    $("btHead").textContent = `${r.symbol}, ${written(r.curve[0].time)} to ${written(last.time)}: ` +
      (Math.abs(gap) < 0.005 ? "the rule and just holding ended level."
        : `the rule ended ${money(Math.abs(gap))} ${gap > 0 ? "ahead of" : "behind"} just holding.`);
    $("btOut").hidden = false;
    if (!chart) makeChart();
    strategy.setData(r.curve.map(p => ({time: p.time, value: p.strategy})));
    hold.setData(r.curve.map(p => ({time: p.time, value: p.hold})));
    chart.timeScale().fitContent();
    legend(last.time, last.strategy, last.hold);

    $("btStartNote").textContent = (r.late ? `There aren't enough earlier prices, so the test starts once the ${day(r.slow)} is ready. ` : "") +
      `Holding buys on the first day. The rule stays in cash until ${crossing(r.fast, r.slow)} for the first time.`;
    const closed = r.trades.filter(t => t.sell_date);
    const wins = closed.filter(t => t.return > 0).length;
    const signed = n => `<td class="${tone(n)}">${n > 0 ? "+" : ""}${pct(n)}</td>`, date = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
    const perYear = x => x.yearly === null ? "<td>Under a year</td>" : signed(x.yearly);
    const result = x => signed(x.return);
    table($("btStats"), [`Starting with ${money(r.start)}`, "The rule", "Just holding"], [
      `<tr><td>Ended with</td><td>${money(s.final)}</td><td>${money(h.final)}</td></tr>`,
      `<tr><td>Total return</td>${result(s)}${result(h)}</tr>`,
      `<tr><td>Return per year</td>${perYear(s)}${perYear(h)}</tr>`,
      `<tr><td>Biggest drop from a high</td><td>${pct(s.worst_drop)}</td><td>${pct(h.worst_drop)}</td></tr>`,
      `<tr><td>Days owning the stock</td><td>${pct(r.time_in_market)}</td><td>100.0%</td></tr>`,
      `<tr><td>Times it bought</td><td>${r.trades.length}</td><td>1</td></tr>`,
      `<tr><td>Win rate (finished trades that made money)</td><td>${closed.length ? `${pct(wins / closed.length)} (${wins} of ${closed.length})` : "None finished"}</td><td>n/a</td></tr>`
    ]);
    table($("btTrades"), ["Bought", "Price", "Sold", "Price", "Result"], r.trades.slice().reverse().map(t =>
      `<tr><td>${date(t.buy_date)}</td><td>${money(t.buy_price)}</td><td>${t.sell_date ? date(t.sell_date) : "Still holding"}</td>` +
      `<td>${money(t.sell_date ? t.sell_price : r.last_price)}</td>${result(t)}</tr>`),
      `The rule buys when ${crossing(r.fast, r.slow)}. That never happened in this period, so it never bought.`);
  }

  $("backtest").onsubmit = async e => {
    e.preventDefault();
    const id = ++latest;
    const [fast, slow] = windows();
    if (fast >= slow) {
      $("btMsg").textContent = "The short average needs fewer days than the long one.";
      return;
    }
    $("btMsg").textContent = "Running…";
    try {
      const r = await api(`/api/backtest/${encodeURIComponent($("btSymbol").value)}?period=${$("btPeriod").value}&fast=${fast}&slow=${slow}`);
      if (id !== latest) return;
      draw(r);
      $("btMsg").textContent = "";
    } catch (err) {
      if (id !== latest) return;
      $("btOut").hidden = true;
      $("btMsg").textContent = err.message;
    }
  };

  // A result for other choices than the ones in the boxes would be easy to misread.
  function clear() {
    latest++;
    $("btOut").hidden = true;
    $("btMsg").textContent = "";
  }
  addClear($("backtest").querySelector("button"), $("btOut"), $("btMsg"), clear);
  $("btSymbol").oninput = clear;
  $("btPeriod").onchange = clear;
  $("btRule").onchange = $("btFast").oninput = $("btSlow").oninput = () => {
    clear();
    describe();
  };
  describe();
})();
