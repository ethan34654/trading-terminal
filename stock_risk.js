// Risk and beta of the stock on the chart, below its details: equity, asset and debt beta, what the debt adds, every month
// next to the S&P 500, and how the beta changed. Uses $, api, table, newChart, current and more from index.html.
(() => {
  const section = document.createElement("section");
  section.id = "sr";
  section.innerHTML = `
    <style>
      #sr{--business:#3987e5;--debt:#d95926}
      #sr [hidden]{display:none}
      #sr p b{font-weight:600}
      .srBars{position:relative;display:grid;grid-template-columns:auto minmax(0,1fr);gap:0 16px;margin:12px 0 4px}
      .srBars>*{padding:7px 0}
      .srTrack,.srOne{margin-right:84px}    /* room for the number after the longest bar */
      .srTrack{position:relative;height:34px}
      .srTrack .barLines{inset-block:0}
      .srTrack span{position:absolute;top:8px;height:18px}
      .srTrack em{position:absolute;top:8px;line-height:18px;z-index:1;font-style:normal;white-space:nowrap;background:var(--panel)}    /* over the market's line */
      .srTrack::before,.srTrack::after{content:"";position:absolute;top:0;bottom:0;left:var(--one);border-left:2px solid var(--dim)}
      .srTrack::before{left:var(--zero);border-left:1px solid var(--edge)}
      .srOne{position:relative;height:20px;padding:0!important;color:var(--dim)}
      .srOne>span{position:absolute;left:var(--one);translate:-50%;white-space:nowrap}
      .srPaid{display:flex;gap:2px;height:18px;margin:8px 0}
      .srPaid span{border-radius:3px;min-width:3px}
      .srPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));gap:0 28px}
      #srDots svg{display:block;width:100%;height:280px;touch-action:pan-y}
      #srDots text{fill:var(--dim);font-size:12px}
      #srMoving{height:280px}
    </style>
    <h2>Risk and beta</h2>
    <div id="srMsg" role="status" class="hint">Open a stock above to see how much it moves with the market, and how much of that comes from its debt.</div>
    <div id="srBody" hidden>
      <p id="srSays"></p>
      <div id="srFacts" class="facts" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr))"></div>
      <div id="srSplit"></div>
      <div class="srPair">
        <div id="srMonths"><h3>Each month next to the S&amp;P 500</h3><p id="srFit"></p><div id="srDots"></div><div id="srDotsRead" class="read"></div></div>
        <div id="srOver"><h3>How the beta changed</h3><p id="srOverSays"></p><div id="srMoving"></div><div id="srMovingRead" class="read"></div></div>
      </div>
      <p id="srFew" class="hint"></p>
      <details id="srMore"><summary>Other ways to measure beta, and every month</summary>
        <table id="srWays"></table>
        <div class="scroll" id="srListBox" tabindex="0" role="region" aria-label="Every month next to the S&amp;P 500" style="margin-top:14px"><table id="srList"></table></div></details>
      <div id="srNotes" class="note"></div>
    </div>`;
  $("stockName").closest("section").after(section);
  addEventListener("DOMContentLoaded", () => $("stockName").closest("section").after(section));    // stock.js moves its section then

  const round = n => Number(n.toFixed(2)) || 0, two = n => fixed(round(n), 2);
  const month = iso => day(iso, {month: "short", year: "numeric"});
  const big = n => `$${n.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 1})}`;
  const stat = (name, value, note) => `<div>${name}<b>${value}</b>${note}</div>`;
  const none = "Not available";

  // ---------------------------------------------------------------- betas as bars, with the market's 1 as a line
  function split(r) {
    const c = r.capital, equity = r.equity_beta, asset = c.asset, risky = c.debt_beta.value;
    if (equity == null) return "";
    const values = [0, equity, asset ?? 0, risky ?? 0], low = Math.min(...values), high = Math.max(1.25, ...values);
    const {at, lines, scale} = barGrid(low < 0 ? low * 1.3 - 0.1 : 0, high, (v, digits) => fixed(v, digits));
    const part = (from, to, color, gap = "0px") => `<span style="left:calc(${at(Math.min(from, to))}% + ${gap});width:calc(${Math.abs(at(to) - at(from))}% - ${gap});background:var(--${color});border-radius:3px"></span>`;
    const row = (name, value, parts, write = two(value)) => `<div>${name}</div><div class="srTrack">${lines}${parts}<em style="left:calc(${at(Math.max(value, 0))}% + 8px)">${write}</em></div>`;
    const added = asset != null && c.debt > 0 && asset >= 0;
    const lenders = c.asset == null ? 0 : c.debt / (c.debt + c.equity);
    return `<h3>${asset == null ? "Its beta next to the market" : "What is behind the beta"}</h3>
      ${asset == null ? "" : `<p>${added ? `Of the shares' beta of ${two(equity)}, <b>${two(asset)}</b> comes from the business and <b>${two(round(equity) - round(asset))}</b> from its debt. ` : c.debt > 0 ? "" : "It has no debt, so both betas are the same. "}Lenders are paid before shareholders, so debt makes the shares swing more than the business does.</p>`}
      <div class="srBars" style="--zero:${at(0)}%;--one:${at(1)}%" role="group" aria-label="Betas as bars">
        <div class="srOne"></div><div class="srOne"><span>S&amp;P 500 = 1</span></div>
        ${row("Equity beta", equity, added ? part(0, asset, "business") + part(asset, equity, "debt", "2px") : part(0, equity, "business"))}
        ${asset == null ? "" : row("Asset beta", asset, part(0, asset, "business"))}
        ${risky == null ? "" : row("Debt beta", risky, part(0, risky, "debt"), `about ${two(risky)}`)}
        <div></div><div class="srOne">${scale}</div>
      </div>
      ${added ? '<div class="key"><span><i class="block" style="background:var(--business)"></i>The business</span><span><i class="block" style="background:var(--debt)"></i>Its debt</span></div>' : ""}
      ${added ? `<h3>How much of the company is debt</h3><div class="srPaid" role="img" aria-label="Shareholders ${pct(1 - lenders)}, lenders ${pct(lenders)}"><span style="flex:${1 - lenders};background:var(--edge)"></span><span style="flex:${lenders};background:var(--debt)"></span></div>
        <div class="key"><span><i class="block" style="background:var(--edge)"></i>Shareholders ${pct(1 - lenders)}, ${big(c.equity)} at today's price</span><span><i class="block" style="background:var(--debt)"></i>Lenders ${pct(lenders)}, ${big(c.debt)} of debt</span></div>` : ""}`;
  }

  // ---------------------------------------------------------------- one dot a month
  let drawn = null;
  function dots() {
    const box = $("srDots"), m = drawn?.prices.month, wide = box.clientWidth;
    if (!m || !wide) return;
    const tall = 280, left = 46, bottom = 40, top = 8, right = 8;
    const most = key => Math.max(...m.points.map(p => Math.abs(p[key]))) * 1.08;
    const X = most("market"), Y = most("stock");
    const x = v => left + (v + X) / (2 * X) * (wide - left - right), y = v => top + (Y - v) / (2 * Y) * (tall - top - bottom);
    const ticks = most => {
      const step = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10].find(s => most / s < 3.5) || most;
      const n = Math.floor(most / step);
      return Array.from({length: 2 * n + 1}, (_, i) => (i - n) * step);
    };
    const line = v => m.level + m.beta * v;
    // The line stops where it would leave the chart
    const ends = (m.beta ? [(-Y - m.level) / m.beta, (Y - m.level) / m.beta].sort((a, b) => a - b) : [-X, X]).map(v => Math.max(-X, Math.min(X, v)));
    box.innerHTML = `<svg viewBox="0 0 ${wide} ${tall}" role="img" aria-label="${m.points.length} months of ${safe(drawn.symbol)} against the S&amp;P 500. The line through them has a slope of ${two(m.beta)}. The table below lists every month.">
      ${plotBox(left, top, wide - right, tall - bottom)}
      ${ticks(Y).map(v => `<line x1="${left}" x2="${wide - right}" y1="${y(v)}" y2="${y(v)}" stroke="var(--${v ? "grid" : "edge"})"/><text x="${left - 6}" y="${y(v) + 4}" text-anchor="end">${pct(v, 0)}</text>`).join("")}
      ${ticks(X).map(v => `<line x1="${x(v)}" x2="${x(v)}" y1="${top}" y2="${tall - bottom}" stroke="var(--${v ? "grid" : "edge"})"/><text x="${x(v)}" y="${tall - bottom + 16}" text-anchor="middle">${pct(v, 0)}</text>`).join("")}
      <text x="${(left + wide) / 2}" y="${tall - 4}" text-anchor="middle">S&amp;P 500 that month (across), ${safe(drawn.symbol)} (up)</text>
      <line x1="${x(ends[0])}" y1="${y(line(ends[0]))}" x2="${x(ends[1])}" y2="${y(line(ends[1]))}" stroke="var(--text)" stroke-width="2"/>
      ${m.points.map(p => `<circle cx="${x(p.market)}" cy="${y(p.stock)}" r="4" fill="var(--act)" stroke="var(--panel)"/>`).join("")}
      <circle data-ring r="7" fill="none" stroke="var(--text)" stroke-width="2" visibility="hidden"/></svg>`;
    graphs.add(box, () => ({title: `${drawn.symbol} against the S&P 500, month by month`, symbols: [drawn.symbol], y: `${drawn.symbol} that month, %`, x: "S&P 500 that month, %", about: [["Beta, the slope of the line", two(m.beta)], ["Explained by the market", pct(m.explained, 0)]], chart: "scatter", plot: [1, 2], source: "Yahoo Finance, with dividends",
      columns: [["S&P 500", "yield"], [drawn.symbol, "yield"], ["On the line", "yield"], ["Month", "date"]], rows: () => m.points.map(q => [q.market, q.stock, line(q.market), q.month])}));
    const svg = box.firstChild, ring = svg.querySelector("[data-ring]"), idle = "Point at a dot to see its month.";
    $("srDotsRead").textContent = idle;
    svg.onpointermove = svg.onpointerdown = e => {
      const at = svg.getBoundingClientRect(), px = e.clientX - at.left, py = e.clientY - at.top;
      const far = p => Math.hypot(x(p.market) - px, y(p.stock) - py);
      const near = m.points.reduce((a, b) => far(b) < far(a) ? b : a);
      const hit = far(near) < 24;
      ring.setAttribute("visibility", hit ? "visible" : "hidden");
      ring.setAttribute("cx", x(near.market));
      ring.setAttribute("cy", y(near.stock));
      $("srDotsRead").innerHTML = hit ? `${month(near.month)}: S&amp;P 500 ${change(near.market)}, ${safe(drawn.symbol)} ${change(near.stock)}` : idle;
    };
    svg.onpointerleave = () => {
      ring.setAttribute("visibility", "hidden");
      $("srDotsRead").textContent = idle;
    };
  }
  let width = 0;
  new ResizeObserver(() => {
    if ($("srDots").clientWidth === width) return;
    width = $("srDots").clientWidth;
    dots();
  }).observe($("srDots"));

  // ---------------------------------------------------------------- beta over time
  let moving = null, line = null, weeks = null;
  const range = timeRanges.make("beta", $("srMoving"), {draw: () => overTime(...weeks)});
  function overTime(found, symbol) {
    weeks = [found, symbol];
    const points = range.cut(graphs.zip(found.dates, found.values)), w = {dates: points.map(p => p[0]), values: points.map(p => p[1]), beta: found.beta};
    if (!moving) {
      moving = newChart($("srMoving"), {label: "Beta over the 2 years before each week", axis: n => fixed(n, 2)});
      line = moving.addLineSeries({color: "#e8b84a", lineWidth: 2, priceLineVisible: false});
      line.createPriceLine({price: 1, color: "#8ea3b5", lineWidth: 1, lineStyle: 0, axisLabelVisible: false, title: "S&P 500"});
      line.applyOptions({autoscaleInfoProvider: own => {    // so that the market's line is always in view
        const range = own();
        if (range) Object.assign(range.priceRange, {minValue: Math.min(0.9, range.priceRange.minValue), maxValue: Math.max(1.1, range.priceRange.maxValue)});
        return range;
      }});
      moving.subscribeCrosshairMove(e => {
        const v = e.seriesData.get(line)?.value;
        $("srMovingRead").textContent = v === undefined ? "Point at the chart to see a week." : `2 years to ${day(e.time)}: beta ${two(v)}`;
      });
    }
    line.setData(w.dates.map((time, i) => ({time, value: w.values[i]})));
    moving.timeScale().fitContent();
    graphs.add($("srMoving"), () => graphs.lines({title: `${symbol} beta over time${range.past && `, ${range.past}`}`, symbols: [symbol], y: "Beta, where the S&P 500 is 1", x: "2 years up to", at: ["2 years up to", "date"], kind: "ratio", source: "Yahoo Finance, by week"}, [{name: "Beta", points: graphs.zip(w.dates, w.values)}]));
    $("srMovingRead").textContent = "Point at the chart to see a week.";
    const first = w.values[0], now = w.beta;
    $("srOverSays").textContent = `Measured over the 2 years before each week. The thin line at 1 is the S&P 500. ${symbol} was at ${two(first)} in ${month(w.dates[0])} and is at ${two(now)} now` +
      (Math.abs(now - first) < 0.15 ? ", close to where it started." : `, so the stock moves ${Math.abs(now) > Math.abs(first) ? "more" : "less"} with the market than it did.`);
  }

  // ---------------------------------------------------------------- everything
  function says(r) {
    const b = r.equity_beta, size = Math.abs(b);
    if (b == null) return `There are too few months of prices to measure a beta. It needs ${r.months_needed}.`;
    if (size < 0.05) return `<b>${safe(r.symbol)} has hardly moved with the S&amp;P 500.</b> Its own news can still move it a lot.`;
    const like = size > 1.15 ? "It swings more than the market." : size < 0.85 ? "Market swings move it less than most stocks. Its own news can still move it a lot." : "It swings about as much as the market.";
    return `<b>When the S&amp;P 500 moved 1%, ${safe(r.symbol)} typically moved about ${two(size)}% ${b < 0 ? "the other way" : "the same way"}.</b> ${like}`;
  }

  function draw(r) {
    drawn = r;
    const {capital: c, prices: p} = r, d = c.debt_beta, m = p.month, s = p.swings, of = p.market_swings;
    $("srSays").innerHTML = says(r);
    $("srFacts").innerHTML =
      stat("Equity beta", r.equity_beta == null ? none : two(r.equity_beta), `The shares, as you would own them. ${r.from_yahoo ? "Past 5 years by month, from Yahoo" : r.equity_beta == null ? "" : `Past ${m.points.length} months, measured here${c.asset == null ? "" : ". Yahoo has none, so the DCF assumes 1"}`}`) +
      stat("Asset beta", c.asset == null ? none : two(c.asset), c.asset == null ? safe(c.missing) : "The business alone, as if it had no debt") +
      stat("Debt beta (estimate)", d.value == null ? none : `About ${two(d.value)}`, d.value == null ? safe(d.missing) : `Its lenders' risk. Its operating profit is ${d.times < 100 ? d.times.toFixed(1) : "over 100"} times its interest, which is usual for a rating of about ${d.rating}`) +
      (s ? stat("Yearly price swings", s.volatility == null ? none : pct(s.volatility, 0), s.volatility == null ? "It needs a year of prices" : `Volatility over the past year. S&amp;P 500: ${pct(of.volatility, 0)}`) +
        stat("Biggest fall", pct(s.fall, 0), `From a high to a later low since ${month(p.since)}. S&amp;P 500: ${pct(of.fall, 0)}`) : "");
    $("srSplit").innerHTML = split(r);
    graphs.add($("srSplit").querySelector(".srBars"), () => ({title: `${r.symbol} beta: its shares, business and debt`, symbols: [r.symbol], y: "Beta, where the S&P 500 is 1", about: c.asset == null ? [] : [["Debt", big(c.debt)], ["Market value", big(c.equity)]], chart: "bar", source: "Yahoo Finance, and worked out by this app",
      columns: [["Beta of", "text"], ["Beta", "ratio"]], rows: () => [["Shares (equity beta)", r.equity_beta], ["Business (asset beta)", c.asset], ["Debt (debt beta, estimate)", d.value], ["S&P 500", 1]].filter(row => row[1] != null)}));

    $("srMonths").hidden = !m;
    $("srOver").hidden = !p.week;
    $("srFew").textContent = p.problem || (!m ? `The charts need ${r.months_needed} whole months of prices.` : !p.week ? "The chart of how the beta changed needs a little over 2 years of prices." : "");
    if (m) {
      $("srFit").textContent = `Each dot is a month, and a steeper line means a higher beta. The market explains ${pct(m.explained, 0)} of its moves${m.explained > 0.995 ? "" : ", and the rest is its own"}.`;
      dots();
    } else $("srDots").replaceChildren();
    if (p.week) overTime(p.week, r.symbol);

    const way = (name, value, how) => `<tr><td>${name}</td><td>${two(value)}</td><td style="text-align:left;padding-left:20px">${how}</td></tr>`;
    table($("srWays"), ["Beta", "Now", "<span style=\"display:block;text-align:left;padding-left:14px\">How it is measured</span>"], [
      ...(r.from_yahoo ? [way("Yahoo's", r.equity_beta, "5 years of months. The DCF uses this one")] : []),
      ...(m ? [way("Measured here by month", m.beta, `${m.points.length} months against SPY, an S&amp;P 500 fund. Likely between ${two(m.low)} and ${two(m.high)}`)] : []),
      ...(p.week ? [way("Measured here by week", p.week.beta, "The past 2 years against SPY")] : []),
      ...(r.adjusted != null ? [way("Adjusted", r.adjusted, "Two thirds of the equity beta plus one third of 1, because betas tend to drift toward the market's")] : []),
      ...(c.asset_with_debt_risk != null ? [way("Asset beta with risky debt", c.asset_with_debt_risk, "Counts the estimated debt beta instead of treating the debt as free of risk")] : [])
    ], "Nothing could be measured.");
    $("srListBox").hidden = !m;
    if (m) table($("srList"), ["Month", "S&amp;P 500", safe(r.symbol)], m.points.toReversed().map(q => `<tr><td>${month(q.month)}</td><td>${change(q.market)}</td><td>${change(q.stock)}</td></tr>`));

    $("srNotes").innerHTML = [
      "<b>Beta</b> compares moves with the S&amp;P 500. Above 1 means bigger moves, below 1 smaller ones, and below 0 the other way. It only covers risk that comes from the market, not a company's own bad news, and past betas change.",
      ...(c.asset == null ? [] : [`<b>Asset beta</b> = equity beta ÷ (1 + (1 − tax) × debt ÷ market value), with ${big(c.debt)} of debt on ${day(c.debt_day)}, ${big(c.equity)} of market value and ${pct(c.tax)} tax. Debt and tax are the DCF's. It is useful for comparing companies with different amounts of debt.`]),
      ...(d.value == null ? [] : [`<b>Debt beta</b> can't be measured without bond prices, which aren't free. This estimate divides the ${pct(d.extra, 2)} a year that large companies with a similar rating pay above US Treasury bonds by a ${pct(d.extra / d.value, 0)} extra return of stocks. The table of ratings is Aswath Damodaran's from January 2026. The rating is a guess from one ratio, not an agency's, and part of the interest pays for expected losses, so the real beta can be quite different.`]),
      "Prices and company figures come from Yahoo Finance. Measured betas include dividends and use each stock's own currency. The different ways never agree exactly."
    ].map(t => `<p>${t}</p>`).join("");
    $("srBody").hidden = false;
  }

  let shownSymbol = null, missing = false, latest = 0;    // latest: so an older, slower reply can't replace a newer one
  const soon = retry(() => load(current));    // Yahoo often answers a moment later
  async function load(symbol) {
    const id = ++latest;
    if (symbol !== shownSymbol) {
      soon.worked();    // drops a retry for the stock before
      shownSymbol = null;
      $("srBody").hidden = true;
      $("srMsg").classList.remove("hint");
      $("srMsg").textContent = "Loading…";
    }
    try {
      const r = await api(`/api/stock-risk/${encodeURIComponent(symbol)}`);
      if (id !== latest) return;
      shownSymbol = symbol;
      missing = r.capital.again || !!r.prices.problem;
      if (missing) soon.failed(); else soon.worked();
      $("srMsg").textContent = "";
      $("srBody").hidden = false;    // first, because the charts need their width
      draw(r);
    } catch (e) {
      if (id === latest && symbol !== shownSymbol) $("srMsg").textContent = `Couldn't load the risk figures: ${e.message}`;
    }
  }

  // The chart writes its price here whenever it loads or refreshes. Betas hardly move in a day, so every hour is enough, unless Yahoo left something out
  new MutationObserver(() => { if (current && (missing || current !== shownSymbol)) load(current); }).observe($("quote"), {childList: true});
  if (current) load(current);
  keepFresh($("srBody"), 60, () => load(current));
})();
