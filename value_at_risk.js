// Value at risk and expected shortfall. Uses analytics.js, and $, api, table, change and newChart from index.html.
(() => {
  const {add, day, pct, signed, notes, leftOut, others, stat, method, YOURS, MARKET} = analytics;
  const whole = n => accountMoney(n, 0);    // cents would look more exact than this is
  const W = 620, H = 250, LEFT = 40, RIGHT = 8, TOP = 24, BOTTOM = 24;
  const PASSED = "#f0776c", CALM = "#46607a";
  const VERDICT = {fits: ["up", "Fits"], "too calm": ["down", "Too calm"], "too careful": ["", "Too careful"]};
  let shown = null, chart = null, series = [];

  const view = add({
    key: "var", name: "Value at risk",
    about: "How much your account could lose on a bad day, week or month. Value at risk (VaR) is where the bad ones start, and expected shortfall is how bad they are on average.",
    controls: `<div class="row anControls">
      <label>How bad<select id="varHow"><option value="0.9">The worst 1 in 10 (90%)</option><option value="0.95" selected>The worst 1 in 20 (95%)</option><option value="0.975">The worst 1 in 40 (97.5%)</option><option value="0.99">The worst 1 in 100 (99%)</option></select></label>
      <label>Over<select id="varDays"><option value="1">1 day</option><option value="5">1 week</option><option value="21">1 month</option></select></label>
      <label>Past prices<select id="varYears"><option value="1">1 year</option><option value="3">3 years</option><option value="5" selected>5 years</option><option value="10">10 years</option></select></label>
    </div>`,
    html: `
      <style>
        #varBars svg{display:block;width:100%;height:auto}
        #varBars text{fill:var(--dim);font-size:12px}
        #varBars .grid{stroke:var(--grid)}
        #varBars .limit{stroke:var(--text);stroke-dasharray:4 3}
        #varBars .limitText{fill:var(--text)}
        #varBars [data-i]:hover{fill:var(--hover)}
        #varWorst td:nth-child(n+2){white-space:nowrap}
        @media (min-width:1000px){#varTest{grid-template-columns:minmax(0,2fr) minmax(0,1fr)}}
        #varFew{border-left:3px solid var(--act);padding:2px 0 2px 10px}
      </style>
      <p class="anHead" id="varHead"></p>
      <p id="varFew"></p>
      <div class="anStats" id="varStats"></div>
      <div class="anPair">
        <div><h3 id="varBarsTitle"></h3><div id="varBars"></div><div class="read" id="varBarsRead"></div></div>
        <div>
          <h3>Three ways to work it out</h3><div class="scroll" tabindex="0" role="region" aria-label="Three ways to work it out"><table id="varWays"></table></div>
          <h3 id="varWorstTitle"></h3><div class="scroll" tabindex="0" role="region" aria-labelledby="varWorstTitle"><table id="varWorst"></table></div>
        </div>
      </div>
      <div id="varCheck">
        <h3>Would the limits have worked?</h3>
        <p class="anDim" id="varCheckText"></p>
        <div class="anPair" id="varTest">
          <div><div class="key"><span><i class="block" style="background:${CALM}"></i>Each day</span><span><i class="block" style="background:var(--down)"></i>Fell past the first limit</span><span><i style="background:${MARKET}"></i>Limit from the past as it was</span><span><i style="background:${YOURS}"></i>At that day's volatility</span></div>
            <div id="varChart" class="anChart"></div><div class="read" id="varRead"></div></div>
          <div class="scroll" tabindex="0" role="region" aria-label="How often each limit was passed"><table id="varTested"></table></div>
        </div>
      </div>
      <div id="varNotes"></div>`,
    load: () => api(`/api/value-at-risk?confidence=${$("varHow").value}&days=${$("varDays").value}&years=${$("varYears").value}&tested=${range.wanted}`),
    draw
  });
  setup.boxes("varHow", "varDays", "varYears");
  view.box.querySelector(".anControls").onchange = view.update;
  // Which of the tested days show. The limits themselves always come from all days before
  const range = timeRanges.make("limits", $("varChart"), {all: "All tested days", draw: view.update});

  function drawBars(r) {
    const {from, width, parts} = r.bars, n = parts.length, slot = (W - LEFT - RIGHT) / n, max = Math.max(...parts) * 1.08;
    const x = v => LEFT + (v - from) / width * slot, y = p => H - BOTTOM - p / max * (H - TOP - BOTTOM), at = x(-r.var), split = Math.round((-r.var - from) / width);
    const raw = max / 4, size = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * size).find(s => s >= raw);
    const span = n * width, gap = [0.0025, 0.005, 0.01, 0.02, 0.025, 0.05, 0.1, 0.2].find(g => span / g <= 9) || 0.5;
    const marks = Array.from({length: Math.floor((from + span) / gap) - Math.ceil(from / gap) + 1}, (_, i) => (Math.ceil(from / gap) + i) * gap);
    $("varBars").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="How often your account would have gained or lost each amount">` +
      Array.from({length: Math.floor(max / step) + 1}, (_, i) => i * step).map(p => `<line class="grid" x1="${LEFT}" x2="${W - RIGHT}" y1="${y(p)}" y2="${y(p)}"/><text x="${LEFT - 6}" y="${y(p) + 4}" text-anchor="end">${+(p * 100).toFixed(1)}%</text>`).join("") +
      plotBox(LEFT, TOP, W - RIGHT, H - BOTTOM, marks.map(x)) + parts.map((p, i) => p ? `<rect x="${LEFT + i * slot + 1}" y="${y(p)}" width="${slot - 2}" height="${H - BOTTOM - y(p)}" rx="1.5" fill="${i < split ? "var(--down)" : MARKET}"/>` : "").join("") +
      marks.map(v => `<text x="${x(v)}" y="${H - 6}" text-anchor="middle">${signed(v, gap < 0.01 ? 2 : gap === 0.025 ? 1 : 0)}</text>`).join("") +
      `<line class="limit" x1="${at}" x2="${at}" y1="${TOP - 10}" y2="${H - BOTTOM}"/><text class="limitText" x="${at - 6}" y="${TOP - 10}" text-anchor="end">VaR ${pct(-r.var, 1)}</text>` +
      parts.map((_, i) => `<rect data-i="${i}" x="${LEFT + i * slot}" y="${TOP}" width="${slot}" height="${H - TOP - BOTTOM}" fill="transparent"/>`).join("") + "</svg>";
    const idle = `Red is past the limit: ${pct(1 - r.confidence, r.confidence === 0.975 ? 1 : 0)} of the ${r.period}s. The outer bars hold everything beyond them. Point at a bar for its numbers.`;
    $("varBarsRead").textContent = idle;
    graphs.add($("varBars"), () => ({title: `What today's account would have done in a ${r.period}`, account: true, y: `Part of the ${r.period}s, %`, x: `Gain or loss in a ${r.period}, from`, chart: "column", plot: [2], source: "Yahoo Finance, with dividends",
      about: [["Prices", `${day(r.from)} to ${day(r.to)}`], [`Value at risk, ${pct(r.confidence, r.confidence === 0.975 ? 1 : 0)}`, `${pct(r.var, 2)} of the account, ${accountMoney(r.var_money)}`], ["First and last row", "They hold everything beyond them"]],
      columns: [["From", "yield"], ["To", "yield"], [`Part of the ${r.period}s`, "yield"]], rows: () => parts.map((p, i) => [from + i * width, from + (i + 1) * width, p])}));
    const picture = $("varBars").firstChild;
    picture.onpointermove = e => {
      const i = Number(e.target.dataset?.i ?? -1), low = from + i * width;
      if (i < 0) return;
      const range = i === 0 ? `lost ${pct(-low - width, 1)} or more` : i === n - 1 ? `${signed(low)} or more` : `between ${signed(low, 2)} and ${signed(low + width, 2)}`;
      $("varBarsRead").textContent = `${pct(parts[i])} of the ${r.period}s: ${range}`;
    };
    picture.onpointerleave = () => { $("varBarsRead").textContent = idle; };
  }

  function drawCheck(r) {
    const c = r.check;
    $("varCheck").hidden = !c;
    if (!c) return;
    range.offer(c.ranges, c.range);
    $("varCheckText").textContent = `For each of the past ${c.days.toLocaleString("en-US")} trading days, a one-day limit was set from only the ${c.window} days before it. A good limit is passed about ${fixed(c.expected, 0)} times. Far more often means it is too calm.`;
    table($("varTested"), ["Method", "Passed", "Should be about", "Result"], c.rows.map(w => {
      const [color, text] = VERDICT[w.verdict];
      return `<tr><td>${w.name}</td><td>${w.passed}</td><td>${fixed(c.expected, 0)}</td><td class="${color}">${text}</td></tr>`;
    }));
    if (!chart) {
      chart = newChart($("varChart"), {label: "Each day's result and the loss limits known the day before", axis: n => `${fixed(n, 1)}%`});
      chart.subscribeCrosshairMove(e => read(shown.check?.times.indexOf(e.time) ?? -1));
    }
    series.forEach(s => chart.removeSeries(s));
    const quiet = {priceLineVisible: false, lastValueVisible: false}, days = chart.addHistogramSeries({...quiet, color: CALM});
    days.setData(c.times.map((time, i) => ({time, value: c.returns[i] * 100, ...(c.returns[i] < -c.limits.past[i] && {color: ink(PASSED)})})));
    series = [days, ...[["past", MARKET], ["now", YOURS]].map(([key, color]) => {
      const line = chart.addLineSeries({...quiet, color, lineWidth: 2, crosshairMarkerVisible: false});
      line.setData(c.times.map((time, i) => ({time, value: -c.limits[key][i] * 100})));
      return line;
    })];
    chart.timeScale().fitContent();
    graphs.add($("varChart"), () => graphs.lines({title: `Each day's result and the loss limits known the day before${range.past && `, ${range.past}`}`, account: true, y: "Gain or loss in a day, %", kind: "yield", about: [["Level", pct(r.confidence, r.confidence === 0.975 ? 1 : 0)]], source: "Yahoo Finance, with dividends"},
      [{name: "Result of the day", points: graphs.zip(c.times, c.returns)}, {name: "Limit from the past as it was", points: graphs.zip(c.times, c.limits.past.map(v => -v))}, {name: "Limit at that day's volatility", points: graphs.zip(c.times, c.limits.now.map(v => -v))}]));
    read(-1);
  }
  function read(i) {
    const c = shown.check;
    $("varRead").textContent = i < 0 ? "Point at the chart to see a day." : `${day(c.times[i])}: ${signed(c.returns[i], 2)}. Limits: ${signed(-c.limits.past[i], 2)} and ${signed(-c.limits.now[i], 2)}`;
  }
  document.addEventListener("themechange", () => { if (shown) drawCheck(shown); });

  function draw(r) {
    shown = r;
    const one = Math.round(1 / (1 - r.confidence)), p = r.period, now = r.methods.find(w => w.key === "now");
    const wild = r.volatility_now / r.volatility_usual;
    $("varHead").textContent = r.var > 0 ? `On 1 ${p} in ${one}, your account could lose ${whole(r.var_money)} (${pct(r.var)}) or more. The average loss on those ${p}s is ${whole(r.shortfall_money)}.`
      : `Even on the worst 1 ${p} in ${one}, your account wouldn't have lost money in this period.`;
    $("varFew").textContent = r.few ? `This is a rough estimate. Only about ${fixed(r.separate, 0) === "0" ? "one" : fixed(r.separate, 0)} separate ${p}${r.separate >= 1.5 ? "s" : ""} this bad fits in these prices. Pick more years or a lower level for a steadier one.` : "";
    $("varFew").hidden = !r.few;
    $("varStats").innerHTML = [
      [`Value at risk, 1 ${p}`, `${whole(r.var_money)}`, `${pct(r.var, 2)} of your account`],
      ["Expected shortfall", `${whole(r.shortfall_money)}`, `${pct(r.shortfall, 2)}, the average of the worst ${p}s`],
      ["The same money in the S&amp;P 500", whole(r.market.var * r.total), `VaR ${pct(r.market.var, 2)}, shortfall ${pct(r.market.shortfall, 2)}`],
      ["Volatility now", pct(r.volatility_now), wild > 1.15 ? `wilder than the usual ${pct(r.volatility_usual)}, so losses could be larger: VaR ${whole(now.var_money)}` : wild < 0.87 ? `calmer than the usual ${pct(r.volatility_usual)}: VaR ${whole(now.var_money)}` : `about the usual ${pct(r.volatility_usual)}`],
    ].map(stat).join("");
    $("varBarsTitle").textContent = `What today's account would have done in a ${p}`;
    drawBars(r);
    table($("varWays"), ["Method", "Value at risk", "", "Expected shortfall", ""], r.methods.map(w =>
      `<tr><td>${w.name}</td><td><b>${whole(w.var_money)}</b></td><td class="anDim">${pct(w.var)}</td><td><b>${whole(w.shortfall_money)}</b></td><td class="anDim">${pct(w.shortfall)}</td></tr>`));
    $("varWorstTitle").textContent = `The worst ${p}s for what you hold today`;
    table($("varWorst"), [r.days === 1 ? "Day" : "Up to", "Your account", "", "S&amp;P 500", "Cost you most"], r.worst.map(w =>
      `<tr><td>${day(w.to)}</td><td>${change(w.change)}</td><td class="down">${whole(w.change * r.total)}</td><td>${change(w.market)}</td><td>${safe(w.most)} <span class="anDim">${signed(w.most_change)}</span></td></tr>`), "No losses in this period.");
    drawCheck(r);
    $("varNotes").innerHTML = notes([
      "VaR isn't the most you can lose. It says where the bad cases start, and the worst one can be several times larger. The stress test shows what whole crashes would do.",
      "“The past at today's volatility” makes past moves larger when the market is wild now and smaller when it is calm. “Normal distribution” is the textbook formula, which makes very bad days look rarer than they are.",
      `These are not your account's results. They show today's mix on every past ${p}, with ${r.others ? "your cash" : `the ${pct(1 - r.in_stocks, 0)} in cash`} not moving.${r.days > 1 ? ` The ${p}s overlap, so there are fewer separate ones than it seems.` : ""}`,
      `Prices: Yahoo Finance, ${day(r.from)} to ${day(r.to)}, with dividends.${r.limited_by ? ` They can't go back further, because ${r.limited_by} has no earlier prices.` : ""}`,
      !r.check && "The check of the limits needs about three years of prices for every stock.", ...others(r), leftOut(r)]) + method(r.method);
  }
})();
