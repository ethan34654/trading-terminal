// Test of the stock idea rules on past prices. Uses $, api, money, tone and table from index.html.
(() => {
  const LINES = [["rule", "#c98500", "Trend rules"], ["equal", "#d55181", "All the listed stocks"], ["sp500", "#3987e5", "S&amp;P 500"]];
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #itForm{align-items:end}
      #itForm label{display:grid;gap:4px;color:var(--dim)}
      #itForm select{color:var(--text)}
      #itMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #itHead{font-size:18px;max-width:90ch}
      #itOut p{margin:8px 0;max-width:90ch}
      #itWarn{border-left:3px solid var(--act);padding:2px 0 2px 10px}
      #itLegend{gap:16px;margin-top:12px;min-height:20px}
      #itOut i{display:inline-block;width:16px;height:3px;margin-right:6px;vertical-align:middle}
      #itChart{height:300px;margin:8px 0 12px}
      #itNote{color:var(--dim);padding-left:18px;max-width:90ch}
      #itOut h3{font-size:14px;margin:16px 0 4px}
      #itOut details{margin-top:12px}
      #itOut summary{cursor:pointer}
      #itOut details .scroll{margin-top:8px}
      #itPicks td,#itPicks th{text-align:left}
    </style>
    <h2>Would the stock idea rules have worked?</h2>
    <p>Tests the <strong>price trend part</strong> of the stock idea score on past prices. <span class="note">The rest of the score, 70 of its 100 points, can't be tested, because free data doesn't show what a company's profits, cash flow and debt looked like on each past day.</span></p>
    <form id="itForm" class="row">
      <label>Past prices<select id="itYears"><option value="5">5 years</option><option value="10" selected>10 years</option></select></label>
      <button>Run the test</button>
    </form>
    <div id="itMsg" role="status"></div>
    <div id="itOut" hidden>
      <div id="itHead"></div>
      <p id="itMeaning"></p>
      <p id="itTies"></p>
      <p id="itWarn">The list was picked today from companies that are large and successful now. Someone choosing back then couldn't have known that, so this result is better than a real one would have been. Comparing with all the listed stocks is the fairer check, because both sides get that same head start.</p>
      <div id="itLegend" class="row">
        ${LINES.map(([key, color, name]) => `<span><i style="background:${color}"></i>${name} <b id="it-${key}"></b></span>`).join("")}
        <span id="itDay"></span>
      </div>
      <div id="itChart"></div>
      <table id="itStats"></table>
      <h3>Year by year</h3>
      <table id="itByYear"></table>
      <h3>How the test works and what it leaves out</h3>
      <ul id="itNote" class="note"></ul>
      <details><summary>Stocks the rules picked each month</summary>
        <div class="scroll" tabindex="0" role="region" aria-label="Stocks the rules picked each month"><table id="itPicks"></table></div>
      </details>
    </div>`;
  $("ideasList").closest("section").after(section);

  const pct = (n, digits = 1) => fixed(n * 100, digits) + "%";
  const dollars = n => "$" + Math.round(n).toLocaleString("en-US");
  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  let chart, series, last;
  let latest = 0;    // so an older, slower reply can't replace a newer one

  function legend(p) {
    $("itDay").textContent = day(p.time);
    LINES.forEach(([key]) => $(`it-${key}`).textContent = dollars(p[key]));
  }

  // Made on the first run, because the chart can't measure itself while the section is hidden.
  function makeChart() {
    chart = newChart($("itChart"), {
      autoSize: true,
      handleScroll: false,
      handleScale: false,
      timeScale: {minBarSpacing: 0.01},   // the default can't fit 10 years on screen
      layout: {background: {color: "#162433"}, textColor: "#8ea3b5"},
      grid: {vertLines: {visible: false}, horzLines: {color: "#223446"}},
      localization: {priceFormatter: dollars}
    });
    series = Object.fromEntries(LINES.slice().reverse().map(([key, color]) =>
      [key, chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false})]));
    chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
    chart.subscribeCrosshairMove(e => {
      const values = Object.fromEntries(LINES.map(([key]) => [key, e.seriesData.get(series[key])?.value]));
      legend(values.rule === undefined ? last : {time: e.time, ...values});
    });
  }

  function meaning(x, t) {
    const list = x.rule.final > x.sp500.final && x.equal.final > x.sp500.final
      ? " Holding every stock on the list beat the S&P 500 too, so much of that lead came from the list." : "";
    if (t.months && t.beat_equal > 0.1 && t.beat_equal < 0.9)
      return `This test doesn't show that the trend rules help pick stocks. Whether they beat holding the whole list came down to how equal scores were settled.${list}`;
    if (x.rule.final <= x.equal.final) return `In this test, the trend rules didn't help pick stocks.${list}`;
    return `In this test, the trend rules picked better than average from the list. That is one stretch of the past, and it doesn't show that they will keep working.${list}`;
  }

  function tieNote(t, r) {
    if (!t.months) return "";
    return `Part of this is luck. In ${t.months} of ${r.months} months, stocks had equal scores and the app chose by alphabet. ` +
      `With ${t.orders} other ways of settling those ties, the rules beat the S&P 500 in ${pct(t.beat_sp500, 0)} of them and all the listed stocks in ${pct(t.beat_equal, 0)}. ` +
      `Nine in ten ended between ${dollars(t.low)} and ${dollars(t.high)}.`;
  }

  function draw(r) {
    const x = r.results;
    const against = (gap, name) => Math.abs(gap) < 0.5 ? `level with ${name}` : `${dollars(Math.abs(gap))} ${gap > 0 ? "ahead of" : "behind"} ${name}`;
    const gapSp500 = x.rule.final - x.sp500.final, gapEqual = x.rule.final - x.equal.final;
    last = r.curve[r.curve.length - 1];
    $("itHead").textContent = `${dollars(r.start)} from ${day(r.curve[0].time)} to ${day(last.time)}: the trend rules ended ` +
      `${against(gapSp500, "the S&P 500")} and ${against(gapEqual, `holding all ${r.stocks} listed stocks`)}.`;
    $("itMeaning").textContent = meaning(x, r.ties);
    $("itTies").textContent = tieNote(r.ties, r);
    $("itTies").hidden = !r.ties.months;
    $("itOut").hidden = false;
    if (!chart) makeChart();
    LINES.forEach(([key]) => series[key].setData(r.curve.map(p => ({time: p.time, value: p[key]}))));
    chart.timeScale().fitContent();
    legend(last);

    const row = (name, v) => `<tr><td>${name}</td><td>${dollars(v.final)}</td><td class="${tone(v.yearly)}">${pct(v.yearly)}</td><td>${pct(v.worst_drop)}</td></tr>`;
    table($("itStats"), [`Starting with ${dollars(r.start)}`, "Ended with", "Average per year", "Biggest drop"], [
      row("Trend rules", x.rule),
      row(`All ${r.stocks} stocks, made equal again every month`, x.equal),
      row(`All ${r.stocks} stocks, bought once and left alone (not on the chart)`, x.once),
      row("S&amp;P 500", x.sp500)
    ]);
    const change = n => `<td class="${tone(n)}">${pct(n)}</td>`;
    const part = y => y === Number(last.time.slice(0, 4)) || (y === r.years[0].year && r.curve[0].time.slice(5, 7) !== "01");
    table($("itByYear"), ["Year", "Trend rules", "All the listed stocks", "S&amp;P 500"], r.years.map(y =>
      `<tr><td>${y.year}${part(y.year) ? " (part)" : ""}</td>${change(y.rule)}${change(y.equal)}${change(y.sp500)}</tr>`));

    $("itNote").innerHTML = [
      `Once a month, it scores the stocks with the two price checks: the change over a year, and the 50-day average against the 200-day average. As in the stock ideas, a stock must be above its 200-day average and score at least ${r.min_score} of 100, with up to ${r.slots} stocks and ${r.per_sector} per sector.`,
      "Each decision only uses prices up to the last trading day of the month. It buys and sells at the next day's opening price.",
      `Each pick gets ${pct(1 / r.slots, 0)} of the money. The stock ideas stop at 10% per stock, which would leave half in cash and mostly test the cash. When fewer than ${r.slots} stocks pass, the rest stays in cash and earns no interest. On average ${pct(r.cash, 0)} was in cash.`,
      `Selling is this test's own choice: a stock is sold when it's no longer picked. The stock ideas only suggest buying. On average ${r.new_per_month.toFixed(1)} of the picks were new each month.`,
      "Trading costs and taxes are left out. The rules trade every month, so both would hurt them more than holding.",
      "Dividends are counted as reinvested on every side. The S&amp;P 500 is the fund SPY, whose small yearly fee is included.",
      "Your watchlist isn't part of the test. Sectors are the ones companies have today.",
      "If the market was open, the last day uses the latest price instead of a close. Prices are kept for up to 12 hours.",
      ...(r.late.length ? [`Not on the market yet when the test starts: ${r.late.join(", ")}. They join later, except in the row that buys once.`] : []),
      ...(r.missing.length ? [`<strong>Yahoo had no prices for ${r.missing.join(", ")}, so the test ran without ${r.missing.length > 1 ? "them" : "it"}.</strong>`] : [])
    ].map(text => `<li>${text}</li>`).join("");
    table($("itPicks"), ["Bought on", "Stocks and their trend scores"], r.picks.slice().reverse().map(p =>
      `<tr><td>${day(p.date)}</td><td>${p.stocks.map(s => `${s.symbol} ${s.score}`).join(", ") || "None passed, all in cash"}</td></tr>`));
  }

  // Only runs when asked, never on the automatic refresh, because it downloads years of prices for every stock.
  $("itForm").onsubmit = async e => {
    e.preventDefault();
    const id = ++latest;
    const button = $("itForm").querySelector("button");
    button.disabled = true;
    $("itMsg").textContent = "Downloading years of prices for 32 stocks. The first run can take a minute…";
    try {
      const r = await api(`/api/idea-test?years=${$("itYears").value}`);
      if (id !== latest) return;
      draw(r);
      $("itMsg").textContent = "";
    } catch (err) {
      if (id !== latest) return;
      $("itOut").hidden = true;
      $("itMsg").textContent = err.message;
    } finally {
      if (id === latest) button.disabled = false;
    }
  };

  function clear() {
    latest++;
    $("itForm").querySelector("button").disabled = false;
    $("itOut").hidden = true;
    $("itMsg").textContent = "";
  }
  addClear($("itForm").querySelector("button"), $("itOut"), $("itMsg"), clear);
  $("itYears").onchange = clear;    // a result for another period than the one in the box would be easy to misread
})();
