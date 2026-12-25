// Efficient frontier: thousands of ways to split money over some stocks, by risk and return. Uses analytics.js, and $, api, table, latestPortfolio and watched from index.html.
(() => {
  const {day, pct, signed, notes, leftOut, YOURS} = analytics;
  const MOST = 15, SHADES = ["#1d4168", "#1f5490", "#2a6bb5", "#4a8ed8", "#7fb3ee", "#bcd9f9"];    // from little to much return for the risk
  const {box, message, body} = analytics.add({
    key: "frontier", name: "Efficient frontier",
    about: "Pick some stocks to see thousands of ways to split money over them. The curved edge is the efficient frontier: the mixes that had the least risk for their return.",
    controls: `
      <style>
        #efStocks{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}
        #efStocks button{background:none;color:var(--text);border:1px solid var(--line);font-weight:400;padding:2px 8px;font-size:12px;line-height:18px}
        #efPlot{position:relative;height:420px;margin:8px 0;touch-action:pan-y;cursor:crosshair}
        #efPlot canvas,#efPlot svg{position:absolute;inset:0;width:100%;height:100%}
        #efPlot text{fill:var(--dim);font-size:12px}
        #efPlot .name{fill:var(--text);paint-order:stroke;stroke:var(--panel);stroke-width:4px;stroke-linejoin:round}
        #efPlot .grid{stroke:var(--grid)}
        #efKey .shades{display:inline-flex;margin-right:6px;vertical-align:middle}
        :root[data-theme=light] #efKey .shades{flex-direction:row-reverse}
        #efKey .shades i{margin:0;width:10px;height:8px}
        #efMix td:last-child{width:34%;min-width:130px}
        @media (max-width:480px){#efMix td:last-child{min-width:0}#efMix .extra{display:none}}
        #efMix .anBar{margin:4px 0 0 auto;border-radius:4px 0 0 4px}
        #efPick{margin:14px 0 6px}
      </style>
      <form id="efAdd" class="row">
        <label>Company or ticker to add<input id="efSymbol" data-ticker required></label>
        <button class="plain">Add</button>
        <button type="button" id="efMine" class="plain">Stocks I own and watch</button>
      </form>
      <div id="efStocks"></div>
      <form id="efForm" class="row">
        <label>Past prices<select id="efYears"><option value="1">1 year</option><option value="3">3 years</option><option value="5" selected>5 years</option><option value="10">10 years</option></select></label>
        <label>Most in one stock<select id="efLimit"><option value="100">No limit</option><option value="50">50%</option><option value="40">40%</option><option value="25">25%</option></select></label>
        <label>Expected return<select id="efReturns"><option value="past">Past average</option><option value="fair">Fair for its risk (CAPM)</option></select></label>
        <button id="efGo">Draw the frontier</button>
      </form>`,
    html: `
      <p class="anHead" id="efHead"></p>
      <div class="key" id="efKey"><span><span class="shades">${SHADES.map(c => `<i style="background:${c}"></i>`).join("")}</span>5,000 random mixes. The ones that stand out most have more return per risk</span><span><i style="background:${YOURS}"></i>Efficient frontier</span></div>
      <div id="efPlot"><canvas></canvas><svg role="img" aria-label="Risk and expected return of each mix. The table below has the numbers of the chosen mix."></svg></div>
      <div class="read" id="efRead"></div>
      <h3>Choose a mix on the frontier</h3>
      <div class="row" id="efPick">
        <label>Risk you accept (volatility)<input type="range" id="efRisk" min="0" max="1000"></label>
        <button type="button" class="plain" data-mix="low">Lowest risk</button>
        <button type="button" class="plain" data-mix="best">Best return for the risk</button>
        <button type="button" class="plain" data-mix="same">Same risk as mine</button>
      </div>
      <p id="efChosen" role="status"></p>
      <table id="efMix" aria-label="The chosen mix"></table>
      <div class="row" style="margin-top:10px"><button type="button" id="efUse">Use as my rebalancing targets</button></div>
      <h3>Fair check: did this work last year?</h3>
      <p id="efCheckText"></p>
      <table id="efCheck" aria-label="Fair check of last year"></table>
      <div id="efNotes"></div>`
  });

  let stocks = null;     // the picked tickers. null until the holdings have loaded, or the user picks one
  let result = null, chosen = null;
  let latest = 0;        // so an older, slower reply can't replace a newer one
  const idle = "Point at a dot to see its mix. Click to choose the frontier mix with that risk.";

  // ---------------------------------------------------------------- picking stocks
  const mine = () => [...new Set([...(latestPortfolio?.holdings || []).toSorted((a, b) => b.value - a.value).map(h => h.symbol), ...watched.map(w => w.symbol)])].slice(0, MOST);
  function drawStocks() {
    $("efStocks").replaceChildren(...(stocks || []).map(s => {
      const chip = Object.assign(document.createElement("button"), {type: "button", textContent: `${s} ✕`});
      chip.setAttribute("aria-label", `Remove ${s}`);
      chip.onclick = () => { stocks = stocks.filter(x => x !== s); drawStocks(); };
      return chip;
    }));
    clear();
  }
  function clear() {
    latest++;
    $("efGo").disabled = false;
    body.hidden = true;
    message.textContent = "";
  }
  function fill() {
    if (stocks) return;
    const found = mine();
    if (!found.length) return;
    $("efStocks").replaceChildren();
    stocks = found;
    drawStocks();
    stocks.auto = true;    // follows the holdings and the watchlist until the user changes it
  }
  document.addEventListener("portfolio", () => { if (stocks?.auto && body.hidden && mine().join() !== stocks.join()) stocks = null; fill(); });
  document.addEventListener("traded", clear);
  $("efMine").onclick = () => { stocks = mine(); drawStocks(); if (!stocks.length) message.textContent = "You don't own or watch any stocks yet. Add some above."; };
  $("efAdd").onsubmit = e => {
    e.preventDefault();
    const symbol = $("efSymbol").value.trim().toUpperCase();
    const say = text => { message.textContent = text; };
    if (!/^[A-Z0-9.-]{1,10}$/.test(symbol)) return say("Pick a stock from the list, or type its ticker.");
    if ((stocks || []).includes(symbol)) return say(`${symbol} is already in the list.`);
    if ((stocks || []).length >= MOST) return say(`This works with up to ${MOST} stocks. Remove one first.`);
    stocks = [...(stocks || []), symbol];
    $("efSymbol").value = "";
    drawStocks();
  };
  setup.boxes("efYears", "efLimit", "efReturns");
  $("efForm").onchange = clear;

  // ---------------------------------------------------------------- the chart
  const LEFT = 48, RIGHT = 16, TOP = 14, BOTTOM = 40;
  let scale = null;
  const ratio = p => (p.return - result.safe) / p.volatility;

  function ticks(low, high, count) {
    const raw = (high - low) / count, size = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * size).find(s => s >= raw);
    const found = [];
    for (let v = Math.ceil(low / step) * step; v <= high + 1e-9; v += step) found.push(v);
    return found;
  }

  function drawChart() {
    const plot = $("efPlot"), W = plot.clientWidth, H = plot.clientHeight;
    if (!result || !W) return;
    const {cloud} = result, points = [...result.stocks, ...result.frontier];
    // Without spreading, because thousands of arguments are slow
    const ends = (list, key) => [cloud[key], points.map(p => p[key])].flat().reduce(([a, b], v) => [Math.min(a, v), Math.max(b, v)], [Infinity, -Infinity]);
    const [x0, x1] = ends(points, "volatility"), [y0, y1] = ends(points, "return");
    const px = Math.max((x1 - x0) * 0.06, 0.005), py = Math.max((y1 - y0) * 0.06, 0.005);
    const x = v => LEFT + (v - x0 + px) / (x1 - x0 + 2 * px) * (W - LEFT - RIGHT), y = v => H - BOTTOM - (v - y0 + py) / (y1 - y0 + 2 * py) * (H - TOP - BOTTOM);
    scale = {x, y};

    const canvas = plot.querySelector("canvas"), sharp = devicePixelRatio || 1;
    canvas.width = W * sharp;
    canvas.height = H * sharp;
    const pen = canvas.getContext("2d");
    pen.scale(sharp, sharp);
    const ratios = cloud.return.map((r, i) => (r - result.safe) / cloud.volatility[i]);
    const [low, high] = ratios.reduce(([a, b], v) => [Math.min(a, v), Math.max(b, v)], [Infinity, -Infinity]);
    const shade = r => Math.min(SHADES.length - 1, Math.floor((r - low) / (high - low || 1) * SHADES.length));
    ratios.map((r, i) => [shade(r), i]).sort((a, b) => a[0] - b[0]).forEach(([s, i]) => {
      pen.fillStyle = SHADES[isLight() ? SHADES.length - 1 - s : s];    // the most return stands out on both
      pen.beginPath();
      pen.arc(x(cloud.volatility[i]), y(cloud.return[i]), 2, 0, 7);
      pen.fill();
    });

    // Each name goes to the first free place around its point, or is left out if there is none
    const taken = [];
    const name = (p, text) => {
      const w = text.length * 7 + 4, cx = x(p.volatility), cy = y(p.return);
      for (const [dx, dy, anchor] of [[10, 4, "start"], [-10, 4, "end"], [0, -12, "middle"], [0, 20, "middle"], [10, 20, "start"], [-10, -12, "end"], [10, -14, "start"], [-10, 20, "end"]]) {
        const left = cx + dx - (anchor === "end" ? w : anchor === "middle" ? w / 2 : 0), top = cy + dy - 11;
        if (left < LEFT || left + w > W || top < 0 || top + 14 > H - BOTTOM || taken.some(t => left < t[0] + t[2] && t[0] < left + w && top < t[1] + 14 && t[1] < top + 14)) continue;
        taken.push([left, top, w]);
        return `<text class="name" x="${cx + dx}" y="${cy + dy}" text-anchor="${anchor}">${text}</text>`;
      }
      return "";
    };
    const dot = (p, r, look) => {
      taken.push([x(p.volatility) - r, y(p.return) - 7, 2 * r]);
      return `<circle cx="${x(p.volatility)}" cy="${y(p.return)}" r="${r}" ${look}/>`;
    };
    const line = result.frontier.map((p, i) => `${i ? "L" : "M"}${x(p.volatility).toFixed(1)},${y(p.return).toFixed(1)}`).join("");
    const solid = `fill="${YOURS}" stroke="var(--panel)" stroke-width="2"`, first = result.frontier[0];
    const dots = result.stocks.map(p => dot(p, 4, `fill="var(--panel)" stroke="var(--text)" stroke-width="1.5"`)).join("") +
      dot(first, 6, solid) + dot(result.best, 6, solid) + (result.current ? dot(result.current, 6, `fill="var(--text)" stroke="var(--panel)" stroke-width="2"`) : "");
    const names = [name(result.best, "Best return for the risk"), name(first, "Lowest risk"), result.current ? name(result.current, "Your mix today") : "", ...result.stocks.map(p => name(p, p.symbol))].join("");
    const across = ticks(x0 - px, x1 + px, W < 500 ? 4 : 8);
    plot.querySelector("svg").innerHTML = plotBox(LEFT, TOP + 6, W - RIGHT, H - BOTTOM, across.map(x)) +
      ticks(y0 - py, y1 + py, 5).map(v => `<line class="grid" x1="${LEFT}" x2="${W - RIGHT}" y1="${y(v)}" y2="${y(v)}"/><text x="${LEFT - 8}" y="${y(v) + 4}" text-anchor="end">${Math.round(v * 1000) / 10}%</text>`).join("") +
      across.map(v => `<text x="${x(v)}" y="${H - 22}" text-anchor="middle">${Math.round(v * 1000) / 10}%</text>`).join("") +
      `<text x="${(LEFT + W) / 2}" y="${H - 4}" text-anchor="middle">Risk (volatility a year)</text><text x="${LEFT + 6}" y="${TOP}">Expected return a year</text>` +
      `<path d="${line}" fill="none" stroke="var(--panel)" stroke-width="6"/><path d="${line}" fill="none" stroke="${YOURS}" stroke-width="2.5" stroke-linejoin="round"/>${dots}${names}
       <circle id="efHover" r="6" fill="none" stroke="var(--text)" stroke-width="2" visibility="hidden"/><circle id="efMark" r="8" fill="none" stroke="var(--text)" stroke-width="2.5"/>`;
    mark();
    graphs.add(plot, () => {
      const {cloud, symbols} = result, mix = weights => symbols.map((_, i) => weights ? weights[i] : null);
      const row = (what, p, at, weights) => [p.volatility, ...[0, 1, 2, 3].map(i => i === at ? p.return : null), what, ...mix(weights)];
      return {title: `Risk and return of mixes of ${symbols.length} stocks`, symbols, account: !!result.current, y: "Expected return a year, %", x: "Risk (volatility a year), %", chart: "scatter", plot: [1, 2, 3, 4], source: "Worked out by this app from the prices of Yahoo Finance",
        columns: [["Risk", "yield"], ["Random mixes", "yield"], ["Best mix for each risk", "yield"], ["Single stocks", "yield"], ["Named mixes", "yield"], ["What it is", "text"], ...symbols.map(s => [`Part in ${s}`, "percent"])],
        rows: () => [row("Best return for the risk", result.best, 3, result.best.weights), row("Lowest risk", result.frontier[0], 3, result.frontier[0].weights), ...(result.current ? [row("Your mix today", result.current, 3, result.current.weights)] : []),
          ...result.stocks.map(p => row(`All in ${p.symbol}`, p, 2)), ...result.frontier.map(p => row("Best mix for this risk", p, 1, p.weights)), ...cloud.return.map((r, i) => row("Random mix", {return: r, volatility: cloud.volatility[i]}, 0, cloud.weights[i].map(w => w / 1000)))]};
    });
  }
  function mark() {
    if (!scale || !chosen || !$("efMark")) return;
    $("efMark").setAttribute("cx", scale.x(chosen.volatility));
    $("efMark").setAttribute("cy", scale.y(chosen.return));
  }
  const describe = weights => result.symbols.map((s, i) => [s, weights[i]]).filter(([, w]) => w >= 0.005).sort((a, b) => b[1] - a[1]).map(([s, w]) => `${s} ${pct(w, 0)}`).join(", ");

  const place = e => {
    const at = $("efPlot").getBoundingClientRect();
    return [e.clientX - at.left, e.clientY - at.top];
  };
  $("efPlot").onpointermove = e => {
    if (!scale) return;
    const [mx, my] = place(e), {cloud} = result;
    let best = null, near = 20 ** 2;
    const look = (p, what, bonus) => {
      const d = (scale.x(p.volatility) - mx) ** 2 + (scale.y(p.return) - my) ** 2 - bonus;    // the named points win over the dots around them
      if (d < near) [near, best] = [d, {...p, what}];
    };
    cloud.return.forEach((r, i) => look({return: r, volatility: cloud.volatility[i], at: i}, null, 0));
    result.stocks.forEach(p => look(p, `All in ${p.symbol}`, 60));
    look(result.frontier[0], "Lowest risk", 60);
    look(result.best, "Best return for the risk", 60);
    if (result.current) look(result.current, "Your mix today", 60);
    $("efHover").setAttribute("visibility", best ? "visible" : "hidden");
    if (!best) return $("efRead").textContent = idle;
    $("efHover").setAttribute("cx", scale.x(best.volatility));
    $("efHover").setAttribute("cy", scale.y(best.return));
    const weights = best.weights || (best.at === undefined ? null : cloud.weights[best.at].map(w => w / 1000));
    $("efRead").textContent = `${best.what || "Random mix"}: expected return ${pct(best.return)}, risk ${pct(best.volatility)}${weights ? `. ${describe(weights)}` : ""}`;
  };
  $("efPlot").onpointerleave = () => {
    $("efHover")?.setAttribute("visibility", "hidden");
    $("efRead").textContent = idle;
  };
  $("efPlot").onclick = e => {
    if (!scale) return;
    const [mx] = place(e), {frontier} = result, a = scale.x(frontier[0].volatility), b = scale.x(frontier.at(-1).volatility);
    choose(atRisk(frontier[0].volatility + Math.max(0, Math.min(1, (mx - a) / (b - a || 1))) * (frontier.at(-1).volatility - frontier[0].volatility)));
  };
  new ResizeObserver(drawChart).observe($("efPlot"));
  document.addEventListener("themechange", drawChart);

  // ---------------------------------------------------------------- the chosen mix
  // The frontier mix with a given risk, between the two points around it
  function atRisk(risk) {
    const f = result.frontier, i = Math.max(1, f.findIndex(p => p.volatility >= risk));
    if (f.length < 2 || risk <= f[0].volatility) return f[0];
    if (risk >= f.at(-1).volatility) return f.at(-1);
    const a = f[i - 1], b = f[i], part = (risk - a.volatility) / (b.volatility - a.volatility || 1), mix = (u, v) => u + part * (v - u);
    return {weights: a.weights.map((w, n) => mix(w, b.weights[n])), return: mix(a.return, b.return), volatility: risk};
  }

  function choose(p) {
    chosen = p;
    const f = result.frontier, low = f[0].volatility, high = f.at(-1).volatility, now = result.current;
    $("efRisk").value = high > low ? (p.volatility - low) / (high - low) * 1000 : 0;
    $("efRisk").setAttribute("aria-valuetext", `${pct(p.volatility)} volatility`);
    $("efChosen").innerHTML = `<b>${pct(p.volatility)} risk, ${pct(p.return)} expected return a year.</b> In about one year in six it would do worse than ${signed(p.return - p.volatility)}.` +
      (now ? ` Your mix today: ${pct(now.volatility)} risk and ${pct(now.return)} expected return.` : "");
    const rows = result.stocks.map((s, i) => ({...s, now: now?.weights[i], part: p.weights[i]})).sort((a, b) => b.part - a.part || (b.now || 0) - (a.now || 0));
    table($("efMix"), ["Stock", "Expected return", `<span class="extra">Volatility</span>`, ...(now ? ["Your mix today"] : []), "This mix"], rows.map(s =>
      `<tr><td>${s.symbol}</td><td>${pct(s.return)}</td><td><span class="extra">${pct(s.volatility)}</span></td>${now ? `<td>${pct(s.now)}</td>` : ""}<td><b>${pct(s.part)}</b>${s.part ? `<div class="anBar" style="width:${s.part * 100}%;background:${YOURS}"></div>` : ""}</td></tr>`));
    mark();
  }
  $("efRisk").oninput = () => {
    const f = result.frontier;
    choose(atRisk(f[0].volatility + $("efRisk").value / 1000 * (f.at(-1).volatility - f[0].volatility)));
  };
  $("efPick").onclick = e => {
    const which = e.target.dataset.mix;
    if (which) choose(which === "low" ? result.frontier[0] : which === "best" ? result.best : atRisk(result.current.volatility));
  };
  $("efUse").onclick = () => {
    // Percentages here are of these stocks alone, and Rebalance uses the whole account. Rounded down, so they can't pass 100%.
    const targets = Object.fromEntries(result.symbols.map((s, i) => [s, Math.floor(chosen.weights[i] * result.share * 1000) / 10]).filter(([s, w]) => w > 0 || latestPortfolio?.holdings.some(h => h.symbol === s)));
    document.dispatchEvent(new CustomEvent("usemix", {detail: targets}));    // rebalance.js listens for this
  };

  // ---------------------------------------------------------------- the answer
  function draw(r) {
    result = r;
    const {current: now, best, check} = r;
    const same = now && atRisk(now.volatility), gain = now && same.return - now.return;
    $("efHead").textContent = !now ? `The best return for the risk was ${pct(best.return)} a year at ${pct(best.volatility)} volatility.`
      : gain > 0.005 && now.volatility >= r.frontier[0].volatility ? `On these past prices, your mix was below the frontier. For the same risk, another mix had an expected return of ${pct(same.return)} instead of ${pct(now.return)}.`
      : "Your mix is about as good as these stocks allow for its risk.";
    $("efPick").querySelector("[data-mix=same]").hidden = !now;
    $("efRisk").disabled = r.frontier.length < 2;
    $("efUse").hidden = r.share < 0.001;
    $("efRead").textContent = idle;
    $("efCheck").hidden = !check;
    if (check) {
      const [bestThen, , equal] = check.rows;
      $("efCheckText").textContent = `These mixes were chosen with prices up to ${day(check.from)} only, then followed for the year after. The best one promised ${pct(bestThen.promised)} and made ${pct(bestThen.made)}. ` +
        (bestThen.made < equal.made ? "Simply splitting the money equally did better." : "It did better than an equal split that year, but one year can be luck.");
      table($("efCheck"), ["Mix chosen a year ago", "Expected return", "What it made", "Volatility"], check.rows.map(c =>
        `<tr><td>${c.name}</td><td>${c.promised === null ? "" : pct(c.promised)}</td><td>${signed(c.made)}</td><td>${pct(c.volatility)}</td></tr>`));
    } else $("efCheckText").textContent = "This needs at least two years of prices for every stock. Pick a longer period, or leave out the newest stock.";
    $("efNotes").innerHTML = notes([
      "This is what past prices say, not a forecast. The frontier leans on whatever went up most, and that often doesn't last.",
      r.returns === "past" ? "The expected return is each stock's average daily return, times 252 trading days. It is higher than the growth you would have seen, because ups and downs eat into growth."
        : `The expected return is a safe ${pct(r.safe)} plus ${pct(r.premium)} a year times the stock's beta. It ignores how well each stock did.`,
      `Return for the risk is the Sharpe ratio: the return above a safe ${pct(r.safe)}${!r.safe_day ? ", a stand-in because the interest rates weren't available" : r.returns === "past" ? `, the average ${r.safe_name} over that time` : `, the ${r.safe_name} on ${day(r.safe_day)}`}, divided by volatility.`,
      "Covariances are pulled a little towards an average (Ledoit-Wolf), because the plain ones are noisy. No borrowing and no bets against stocks. Taxes and trading costs are left out.",
      `Prices: Yahoo Finance, daily closes with dividends, ${day(r.from)} to ${day(r.to)}.${r.limited_by ? ` They can't go back further, because ${r.limited_by} has no earlier prices.` : ""}`,
      leftOut(r)]);
    body.hidden = false;
    choose(best);
    drawChart();
  }

  const ask = () => api("/api/frontier", {symbols: stocks, years: Number($("efYears").value), limit: Number($("efLimit").value), returns: $("efReturns").value});
  // It uses finished days, so there is something new once a day
  keepFresh(body, 180, async () => {
    const id = latest, r = await ask();
    if (id !== latest || r.to === result.to) return;
    return () => {
      const risk = chosen.volatility;
      draw(r);
      choose(atRisk(Math.min(Math.max(risk, r.frontier[0].volatility), r.frontier.at(-1).volatility)));    // the mix you were looking at
    };
  }, message);
  $("efForm").onsubmit = async e => {
    e.preventDefault();
    if ((stocks || []).length < 2) return message.textContent = "Pick at least 2 stocks.";
    clear();
    const id = latest;
    $("efGo").disabled = true;
    message.textContent = "Trying thousands of mixes. The first run of the day downloads years of prices…";
    try {
      const r = await ask();
      if (id !== latest) return;
      message.textContent = "";
      draw(r);
    } catch (err) {
      if (id === latest) message.textContent = err.message;
    } finally {
      if (id === latest) $("efGo").disabled = false;
    }
  };
  addClear($("efGo"), body, message, clear);
  fill();
})();
