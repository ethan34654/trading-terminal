// Technical analysis on the price chart: Bollinger Bands, RSI, MACD, Fibonacci levels, support and resistance, and
// trendlines. Uses $, api, inCurrency, currentCurrency, chart, candles, current, candleTime and shown from index.html.
(() => {
  const money = n => inCurrency(n, currentCurrency);
  const TOOLS = {sma: "SMA 20", bands: "Bollinger Bands", rsi: "RSI", macd: "MACD", fib: "Fibonacci", levels: "Support and resistance"};
  const FROM_APP = ["bands", "rsi", "macd", "levels"];    // technical.py works these out. The rest needs only the candles
  const RATIOS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
  const [UP, DOWN, BLUE, AMBER, VIOLET, PALE, WHITE] = ["#4cc9a0", "#f0776c", "#5a9fe0", "#c98f1e", "#a585e8", "#a9bac8", "#ffffff"];
  const NEAR = 10;    // pixels, for snapping to a candle and for clicking a line

  const tools = document.createElement("div");
  tools.innerHTML = `
    <style>
      #taTools{margin-top:12px}
      #taHint{color:var(--act)}
      #taHint:not(:empty){margin-top:8px}
      #chart.picking{cursor:crosshair}
      .taHead{color:var(--dim)}
      .taHead b{color:var(--text);font-weight:600}
      .taHead i{display:inline-block;width:12px;height:3px;margin:0 5px 0 10px;vertical-align:middle}
      .taPane{height:120px;margin:4px 0 12px}
      #taText{color:var(--dim);margin-bottom:12px}
      #taText p{margin:0 0 6px}
      #taText b{color:var(--text);font-weight:600}
    </style>
    <div class="picks" id="taTools" role="group" aria-label="Technical analysis">
      ${Object.entries(TOOLS).map(([key, name]) => `<button type="button" class="plain" data-tool="${key}">${name}</button>`).join("")}
      <button type="button" class="plain" id="taDraw">Draw trendline</button>
      <button type="button" class="plain" id="taRemove" hidden>Remove selected line</button>
      <button type="button" class="plain" id="taClear" hidden>Remove all lines</button>
    </div>
    <div id="taHint" role="status"></div>`;
  $("chart").before(tools);
  const below = document.createElement("div");
  below.innerHTML = `
    <div id="taRsi" hidden><div class="taHead"></div><div class="taPane"></div></div>
    <div id="taMacd" hidden><div class="taHead"></div><div class="taPane"></div></div>
    <div id="taText"><p id="taBands"></p><p id="taLevels"></p>
      <p id="taFib" hidden><span></span> <button type="button" class="link" id="taFibPick">Choose my own two points</button>
        <button type="button" class="link" id="taFibAuto">Go back to automatic</button></p></div>`;
  $("chart").after(below);

  // ---------------------------------------------------------------- what is remembered, in this browser
  // on: tools switched on. lines and fib: per stock, as {from, to, gap, start, end}. from and to are the times of candles and gap how
  // many candles are between them. start and end are prices divided by the opening price of the candle `to`, because Yahoo
  // rewrites past prices after a split or dividend, and this way a line stays on the same candles.
  const saved = {on: [], lines: {}, fib: {}};
  try {
    Object.assign(saved, JSON.parse(localStorage.getItem("technical")));
  } catch { /* nothing usable was saved */ }
  const save = () => {
    try {
      localStorage.setItem("technical", JSON.stringify(saved));
    } catch {
      $("taHint").textContent = "This browser won't save your lines and tools, so they last until you close the page.";
    }
  };
  const on = tool => saved.on.includes(tool) !== (tool === "sma");
  // Lines belong to the candles they were drawn on, because days, hours and minutes don't share their positions
  const place = () => shown.interval === "1d" ? current : `${current} ${shown.interval}${outsideToo() && " with outside hours"}`;
  const lines = () => saved.lines[place()] || [];
  const unit = () => ({"1d": "day", "1h": "hour", "1m": "minute"})[shown.interval];

  let key = "";            // stock and range on the chart
  let bars = [];           // its candles
  let at = new Map();      // day -> position in bars
  let data = null;         // technical.py's answer for the same stock and range
  let request = 0;         // so an older, slower reply can't replace a newer one
  let problem = "";
  let picking = null;      // {kind: "line" or "fib", first: {time, price}} while two points are being picked
  let pointer = null;      // where the second point would go
  let selected = null;     // a line of lines()
  let hovered = null;      // position under the crosshair


  // ---------------------------------------------------------------- shapes drawn over a series
  // A shape goes from position i1 and price p1 to i2 and p2. onward: it continues to the right edge.
  function layer(chart, series) {
    let update = () => {};
    const self = {
      shapes: [],
      set(shapes) { self.shapes = shapes; update(); },
      place(s) {    // in pixels
        const time = chart.timeScale();
        const [x1, x2, y1, y2] = [time.logicalToCoordinate(s.i1), time.logicalToCoordinate(s.i2), series.priceToCoordinate(s.p1), series.priceToCoordinate(s.p2)];
        if ([x1, x2, y1, y2].includes(null)) return null;
        const end = s.onward ? Math.max(x2, time.width()) : x2;
        return {x1, y1, x2, y2, endX: end, endY: x2 === x1 ? y2 : y1 + (y2 - y1) * (end - x1) / (x2 - x1)};
      }
    };
    const paint = ctx => {
      let lastLabel = null;
      ctx.font = "11px system-ui,sans-serif";
      ctx.textBaseline = "bottom";
      for (const s of self.shapes) {
        const p = self.place(s);
        if (!p) continue;
        if (s.arrow) {    // the chart's own markers take so much room in a low chart that they turn its scale upside down
          const way = s.arrow === "up" ? 1 : -1, tip = p.y1 + way * 7;
          ctx.fillStyle = ink(s.color);
          ctx.beginPath();
          ctx.moveTo(p.x1, tip);
          ctx.lineTo(p.x1 - 4, tip + way * 7);
          ctx.lineTo(p.x1 + 4, tip + way * 7);
          ctx.fill();
          continue;
        }
        ctx.strokeStyle = ctx.fillStyle = ink(s.color.slice(0, 7)) + s.color.slice(7);    // some end in how see-through they are
        ctx.lineWidth = s.width || 1;
        ctx.setLineDash(s.dash || []);
        ctx.beginPath();
        ctx.moveTo(p.x1, p.y1);
        ctx.lineTo(p.endX, p.endY);
        ctx.stroke();
        if (s.dots) for (const [x, y] of [[p.x1, p.y1], [p.x2, p.y2]]) {
          ctx.beginPath();
          ctx.arc(x, y, 4, 0, 2 * Math.PI);
          ctx.fill();
        }
        if (s.label && (lastLabel === null || Math.abs(p.y1 - lastLabel) >= 13)) {    // no labels on top of each other
          const x = Math.max(p.x1, 0) + 4;
          ctx.fillStyle = ink("#111b26cc");    // keeps it readable over candles
          ctx.fillRect(x - 2, p.y1 - 14, ctx.measureText(s.label).width + 4, 13);
          ctx.fillStyle = ink(PALE);
          ctx.fillText(s.label, x, p.y1 - 1);
          lastLabel = p.y1;
        }
      }
    };
    const view = {zOrder: () => "top", renderer: () => ({draw: target => target.useMediaCoordinateSpace(({context}) => {
      context.save();
      paint(context);
      context.restore();
    })})};
    series.attachPrimitive({attached: p => update = p.requestUpdate, paneViews: () => [view]});
    return self;
  }
  const onPrice = layer(chart, candles);

  // ---------------------------------------------------------------- bands and levels on the price chart
  const bandLine = () => chart.addLineSeries({color: BLUE, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false});
  const [upper, lower] = [bandLine(), bandLine()];
  let levelLines = [];
  moreLines = () => on("bands") && data ? [["Upper Bollinger Band", upper.data()], ["Lower Bollinger Band", lower.data()]] : [];    // for the Excel file of the chart
  // The same for a chart below it. kinds: [[name, how to find it in a day's numbers], ...]
  function namePane(pane, name, y, about, kinds) {
    const {symbol, interval, period} = shown, daily = interval === "1d";
    graphs.add(pane, () => !data || !bars.length ? null : {title: `${name} of ${symbol}, ${CANDLES[interval]} candles, ${SIZES[interval].ranges[period] || period}`, symbols: [symbol], about: [["How it is worked out", about]], y, x: daily ? "Trading day" : "Date and time where it trades",
      source: "Worked out by this app from the prices of Yahoo Finance", columns: [[daily ? "Date" : "Date and time", daily ? "date" : "minute"], ["Closing price", "price"], ...kinds.map(([title]) => [title, "number"])], plot: kinds.map((_, i) => i + 2),
      rows: () => bars.map(b => { const d = days.get(b.time); return [b.time, b.close, ...kinds.map(([, find]) => d ? find(d) : null)]; })});
  }

  // ---------------------------------------------------------------- the RSI and MACD charts below it
  let over = null;     // the chart under the pointer. The others only copy its crosshair
  function watchPointer(el, c) {
    el.addEventListener("pointerenter", () => over = c);
    el.addEventListener("pointerleave", () => { over = null; point(null); });
  }
  watchPointer($("chart"), chart);
  const panes = {};    // made on first use, because a chart can't measure itself while it is hidden
  function makePane(box, label, build) {
    const pane = newChart(box.querySelector(".taPane"), {
      label, fit: false,    // they follow the price chart
      timeScale: {visible: false},
      rightPriceScale: {scaleMargins: {top: 0.08, bottom: 0.08}}
    });
    const made = {box, chart: pane, ...build(pane)};
    pane.timeScale().subscribeSizeChange(() => { align(); follow(); });
    watchPointer(box.querySelector(".taPane"), pane);
    pane.subscribeCrosshairMove(e => { if (over === pane) point(e.time ? e.logical : null, pane); });
    return made;
  }
  const line = (pane, color, more) => pane.addLineSeries({color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, ...more});
  const BUILD = {
    rsi: () => makePane($("taRsi"), "RSI", pane => {
      const main = line(pane, VIOLET, {autoscaleInfoProvider: () => ({priceRange: {minValue: 0, maxValue: 100}})});
      for (const price of [70, 30]) main.createPriceLine({price, color: ink(PALE), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: ""});
      return {main, marks: layer(pane, main)};
    }),
    macd: () => makePane($("taMacd"), "MACD", pane => {
      const bars = pane.addHistogramSeries({priceLineVisible: false, lastValueVisible: false});
      const signal = line(pane, AMBER), main = line(pane, BLUE);
      return {bars, signal, main, marks: layer(pane, main)};
    })
  };
  const openPanes = () => Object.values(panes).filter(p => !p.box.hidden);

  // The same days have to be above each other, so the price labels on the right need the same width everywhere
  function align() {
    const all = [chart, ...openPanes().map(p => p.chart)];
    const width = Math.max(...all.map(c => c.priceScale("right").width()));
    if (openPanes().length) for (const c of all) if (c.priceScale("right").width() < width) c.priceScale("right").applyOptions({minimumWidth: width});
  }
  function follow() {
    const range = chart.timeScale().getVisibleLogicalRange();
    if (range) for (const p of openPanes()) p.chart.timeScale().setVisibleLogicalRange(range);
  }
  chart.timeScale().subscribeVisibleLogicalRangeChange(follow);
  chart.timeScale().subscribeSizeChange(() => { align(); follow(); });

  // Shows the same day on every chart
  function point(i, from) {
    hovered = i !== null && bars[i] ? i : null;
    const bar = bars[hovered], day = bar && days.get(bar.time);
    const move = (c, series, value) => {
      if (c === from) return;
      if (bar && value != null) c.setCrosshairPosition(value, bar.time, series);
      else c.clearCrosshairPosition();
    };
    move(chart, candles, bar && bar.close);
    for (const p of openPanes()) move(p.chart, p.main, day && day[p === panes.rsi ? "rsi" : "macd"]);
    drawHeads();
  }

  // ---------------------------------------------------------------- drawing it all
  let days = new Map();    // day -> technical.py's numbers for it
  const fixed = (n, digits) => (n < 0 ? "−" : "") + Math.abs(n).toFixed(digits);
  const column = (name, more = () => ({})) => bars.map(b => {
    const d = days.get(b.time);
    return d && d[name] !== null ? {time: b.time, value: d[name], ...more(d)} : {time: b.time};    // keeps the days in step
  });
  const digits = () => bars.length && bars.at(-1).close < 50 ? 3 : 2;

  function drawHeads() {
    const bar = bars[hovered ?? bars.length - 1], d = bar && days.get(bar.time);
    const missing = problem || (data ? "not enough prices yet" : "loading…");
    const when = hovered === null ? "" : `${shown.interval === "1d" ? " on" : ","} ${candleTime(bar.time)}`;
    if (on("rsi")) {
      const last = data && data.divergences.filter(x => at.has(x.from)).at(-1);
      const zone = d && (d.rsi >= 70 ? ", overbought (70 or more)" : d.rsi <= 30 ? ", oversold (30 or less)" : ", between oversold (30) and overbought (70)");
      $("taRsi").querySelector(".taHead").innerHTML = `RSI, 14 ${unit()}s: ${d && d.rsi !== null ? `<b>${d.rsi.toFixed(1)}</b>${zone}${when}` : missing}.` +
        (!data ? "" : last ? ` Latest divergence: <b>${last.kind}</b>, ${candleTime(last.from)} to ${candleTime(last.to)}. The price made a ${last.kind === "bullish" ? "lower low while the RSI made a higher one" : "higher high while the RSI made a lower one"}.`
          : " No divergences in this range.");
    }
    if (on("macd")) {
      const last = data && data.crossovers.filter(x => at.has(x.time)).at(-1);
      const value = (color, name, n) => `<i style="background:${ink(color)}"></i>${name} <b>${fixed(n, digits())}</b>`;
      $("taMacd").querySelector(".taHead").innerHTML = `MACD, 12, 26 and 9 ${unit()}s:${d && d.signal !== null ? `${value(BLUE, "MACD", d.macd)}${value(AMBER, "signal", d.signal)}${when}` : ` ${missing}`}.` +
        (!data ? "" : last ? ` Latest crossover: <b>${last.way}</b> on ${candleTime(last.time)}.` : " No crossovers in this range.");
    }
  }

  // The two points of a saved line on today's chart, or null if its newer point is before the range
  function resolve(l) {
    const i2 = at.get(l.to);
    return i2 === undefined ? null : {i1: i2 - l.gap, i2, p1: l.start * bars[i2].open, p2: l.end * bars[i2].open};
  }
  function fibPoints() {
    const own = saved.fib[place()] && resolve(saved.fib[place()]);
    if (own) return {...own, own: true};
    if (bars.length < 2) return null;
    let [high, low] = [0, 0];
    bars.forEach((b, i) => {
      if (b.high > bars[high].high) high = i;
      if (b.low < bars[low].low) low = i;
    });
    if (high === low) return null;
    const [lowest, highest] = [{i: low, p: bars[low].low}, {i: high, p: bars[high].high}];
    const [a, b] = low < high ? [lowest, highest] : [highest, lowest];
    return {i1: a.i, p1: a.p, i2: b.i, p2: b.p};
  }

  function drawShapes() {
    const shapes = [];
    const fib = on("fib") ? fibPoints() : null;
    if (fib) {
      shapes.push({...fib, color: PALE, dash: [2, 4]});
      for (const r of RATIOS) {
        const p = fib.p2 + (fib.p1 - fib.p2) * r;
        shapes.push({i1: fib.i1, i2: fib.i2, p1: p, p2: p, onward: true, color: PALE + "99", label: `${+(r * 100).toFixed(1)}%  ${money(p)}`});
      }
    }
    if (on("rsi") && data) for (const x of data.divergences) if (at.has(x.from) && at.has(x.to))
      shapes.push({i1: at.get(x.from), i2: at.get(x.to), p1: x.price[0], p2: x.price[1], color: x.kind === "bullish" ? UP : DOWN, dash: [5, 3], width: 2});
    for (const l of lines()) {
      const p = resolve(l);
      if (p) shapes.push({...p, line: l, onward: true, color: WHITE, width: l === selected ? 3 : 1.5, dots: l === selected});
    }
    if (picking && picking.first && pointer && at.has(picking.first.time)) shapes.push({i1: at.get(picking.first.time), p1: picking.first.price, i2: pointer.i, p2: pointer.price, color: WHITE, width: 1.5, dash: [4, 4], dots: true});
    onPrice.set(shapes);

    $("taFib").hidden = !on("fib");
    if (!$("taFib").hidden) {
      const older = saved.fib[place()] && !(fib && fib.own) ? " Your own points are from before this range, so these are the automatic ones." : "";
      const side = up => up ? "high" : "low";
      const start = fib && (bars[fib.i1] ? ` on ${candleTime(bars[fib.i1].time)}` : "");
      $("taFib").firstElementChild.innerHTML = !fib ? "<b>Fibonacci:</b> not enough prices."
        : fib.own ? `<b>Fibonacci</b> between your points, ${money(fib.p1)}${start} and ${money(fib.p2)} on ${candleTime(bars[fib.i2].time)}.`
        : `<b>Fibonacci</b> from the range's ${side(fib.p1 > fib.p2)} of ${money(fib.p1)}${start} to its ${side(fib.p2 > fib.p1)} of ${money(fib.p2)} on ${candleTime(bars[fib.i2].time)}.${older}`;
      $("taFibAuto").hidden = !saved.fib[place()];
    }
    const mine = lines(), older = mine.filter(l => !resolve(l)).length;
    $("taClear").hidden = !mine.length;
    $("taRemove").hidden = !selected;
    $("taDraw").setAttribute("aria-pressed", Boolean(picking && picking.kind === "line"));
    $("taDraw").textContent = picking ? "Cancel drawing" : "Draw trendline";
    $("chart").classList.toggle("picking", Boolean(picking));
    $("taHint").textContent = picking ? (picking.first ? "Now click the second point." : `Click the first point on the chart${picking.kind === "fib" ? ", where the move started" : ""}. It snaps to a candle's open, high, low or close when you are close to one.`)
      : selected ? "Line selected."
      : older ? `${older === 1 ? "1 line was" : `${older} lines were`} drawn on candles before this range. Pick a longer range to see ${older === 1 ? "it" : "them"}.` : "";
  }

  document.addEventListener("themechange", () => draw());
  function draw() {
    tools.querySelectorAll("[data-tool]").forEach(b => b.setAttribute("aria-pressed", on(b.dataset.tool)));
    for (const name of ["rsi", "macd"]) {
      $(name === "rsi" ? "taRsi" : "taMacd").hidden = !on(name);
      if (on(name) && !panes[name]) panes[name] = BUILD[name]();
    }
    sma.applyOptions({visible: on("sma")});
    const bands = on("bands") && data;
    upper.setData(bands ? column("upper") : []);
    lower.setData(bands ? column("lower") : []);
    if (on("rsi")) {
      namePane($("taRsi").querySelector(".taPane"), "RSI", "Index from 0 to 100", `The relative strength index over 14 ${unit()}s. 70 or more is called overbought, 30 or less oversold.`, [["RSI", d => d.rsi]]);
      panes.rsi.main.setData(column("rsi"));
      panes.rsi.marks.set(!data ? [] : data.divergences.filter(x => at.has(x.from) && at.has(x.to)).map(x =>
        ({i1: at.get(x.from), i2: at.get(x.to), p1: x.rsi[0], p2: x.rsi[1], color: x.kind === "bullish" ? UP : DOWN, dash: [5, 3], width: 2})));
    }
    if (on("macd")) {
      const p = panes.macd;
      namePane($("taMacd").querySelector(".taPane"), "MACD", `Price, ${currentCurrency}`, `The 12-${unit()} average of the price minus the 26-${unit()} one. The signal is its 9-${unit()} average.`,
        [["MACD", d => d.macd], ["Signal", d => d.signal], ["MACD minus signal", d => d.signal === null ? null : d.macd - d.signal]]);
      p.chart.applyOptions({localization: {priceFormatter: n => fixed(n, digits())}});
      p.main.setData(column("macd"));
      p.signal.setData(column("signal"));
      p.bars.setData(bars.map(b => {
        const d = days.get(b.time);
        return d && d.signal !== null ? {time: b.time, value: d.macd - d.signal, color: d.macd >= d.signal ? UP + "80" : DOWN + "80"} : {time: b.time};
      }));
      p.marks.set(!data ? [] : data.crossovers.filter(x => at.has(x.time)).map(x => {
        const [i, price] = [at.get(x.time), days.get(x.time).macd];
        return {i1: i, i2: i, p1: price, p2: price, arrow: x.way, color: x.way === "up" ? UP : DOWN};
      }));
    }
    levelLines.forEach(l => candles.removePriceLine(l));
    const levels = on("levels") && data?.levels || [];
    levelLines = levels.map(l => candles.createPriceLine({price: l.price, color: ink(l.kind === "support" ? UP : DOWN), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: l.kind === "support" ? "S" : "R"}));

    const waiting = problem || "loading…";
    const today = data && bars.length && days.get(bars.at(-1).time);
    $("taBands").hidden = !on("bands");
    $("taBands").innerHTML = `<b>Bollinger Bands</b> (blue): ` + (!data ? waiting : !today || today.upper === null ? "not enough prices yet."
      : `${money(today.lower)} to ${money(today.upper)}, two standard deviations around the 20-${unit()} average. The latest price is ${bars.at(-1).close > today.upper ? "above" : bars.at(-1).close < today.lower ? "below" : "inside"} them.`);
    $("taLevels").hidden = !on("levels");
    const list = kind => levels.filter(l => l.kind === kind).sort((a, b) => b.price - a.price)
      .map(l => `${money(l.price)} (turned ${l.turns} times, last on ${day(l.last)})`).join(", ") || "none found";
    $("taLevels").innerHTML = data && !data.levels ? "<b>Support and resistance:</b> Yahoo didn't send the daily prices they come from. Try again in 15 minutes."
      : data ? `<b>Resistance</b> (R) above the price: ${list("resistance")}. <b>Support</b> (S) below it: ${list("support")}.${shown.interval === "1d" ? "" : " They come from the past year of 1-day candles, because turns within a day are mostly noise."}` : `<b>Support and resistance:</b> ${waiting}`;
    drawHeads();
    drawShapes();
    align();
    follow();
  }

  async function load() {
    if (!current || !FROM_APP.some(on)) return;
    const id = ++request, want = key;
    try {
      const r = await api(`/api/technical/${encodeURIComponent(current)}?period=${shown.period}&interval=${shown.interval}${outsideToo()}`);
      if (id !== request || want !== key) return;
      data = r;
      days = new Map(r.days.map(d => [d.time, d]));
      problem = "";
    } catch (e) {
      if (id !== request || want !== key) return;
      problem = `couldn't load (${e.message})`;    // numbers already on screen stay
    }
    draw();
  }

  // The price is written here whenever the chart loads or refreshes
  function changed() {
    const now = `${current} ${shown.period} ${shown.interval} ${outsideToo()}`;
    if (now !== key) {    // one stock's lines shouldn't stay over another's candles
      key = now;
      data = picking = pointer = selected = hovered = null;
      days = new Map();
      problem = "";
    }
    bars = candles.data();
    at = new Map(bars.map((b, i) => [b.time, i]));
    if (shown.interval === "1m" && bars.length) {    // Yahoo has dropped these minutes, so the lines on them can never show again
      const old = l => l.to < bars.at(-1).time - 14 * 86400;
      if (lines().some(old)) remove(l => !old(l));
      if (saved.fib[place()] && old(saved.fib[place()])) delete saved.fib[place()];
    }
    draw();
    load();
  }
  new MutationObserver(changed).observe($("quote"), {childList: true});

  // ---------------------------------------------------------------- picking points and lines
  function under(e) {
    if (!e.point || !bars.length) return null;
    const i = Math.min(Math.max(Math.round(chart.timeScale().coordinateToLogical(e.point.x)), 0), bars.length - 1);
    const near = ["high", "low", "open", "close"].map(k => bars[i][k])
      .map(price => ({price, away: Math.abs(candles.priceToCoordinate(price) - e.point.y)})).sort((a, b) => a.away - b.away)[0];
    return {i, price: near.away <= NEAR ? near.price : candles.coordinateToPrice(e.point.y)};
  }
  function distance(p, {x, y}) {
    const [dx, dy] = [p.endX - p.x1, p.endY - p.y1];
    const along = Math.min(Math.max(((x - p.x1) * dx + (y - p.y1) * dy) / (dx * dx + dy * dy || 1), 0), 1);
    return Math.hypot(x - p.x1 - along * dx, y - p.y1 - along * dy);
  }
  function pick(kind) {
    picking = picking ? null : {kind};
    pointer = selected = null;
    drawShapes();
  }

  chart.subscribeCrosshairMove(e => {
    if (over !== chart) return;
    point(e.time ? e.logical : null, chart);
    if (picking && picking.first) {
      pointer = under(e);
      drawShapes();
    }
  });
  chart.subscribeClick(e => {
    if (!picking) {
      const found = !e.point ? [] : onPrice.shapes.filter(s => s.line).map(s => ({line: s.line, place: onPrice.place(s)}))
        .filter(f => f.place).map(f => ({...f, away: distance(f.place, e.point)})).filter(f => f.away <= NEAR).sort((a, b) => a.away - b.away)[0];
      const line = found && found.line || null;
      if (line !== selected) { selected = line; drawShapes(); }
      return;
    }
    const spot = under(e);
    if (!spot) return;
    if (!picking.first || !at.has(picking.first.time)) {
      picking.first = {time: bars[spot.i].time, price: spot.price};
      drawShapes();
      return;
    }
    const first = {i: at.get(picking.first.time), price: picking.first.price};
    if (first.i === spot.i) {
      $("taHint").textContent = "Pick a different candle for the second point.";
      return;
    }
    const [a, b] = first.i < spot.i ? [first, spot] : [spot, first];
    const made = {from: bars[a.i].time, to: bars[b.i].time, gap: b.i - a.i, start: a.price / bars[b.i].open, end: b.price / bars[b.i].open};
    if (picking.kind === "fib") saved.fib[place()] = made;
    else saved.lines[place()] = [...lines(), made];
    picking = pointer = null;
    drawShapes();
    save();
  });

  function remove(keep) {
    saved.lines[place()] = lines().filter(keep);
    if (!lines().length) delete saved.lines[place()];
    selected = null;
    drawShapes();
    save();
  }
  $("taDraw").onclick = () => pick("line");
  $("taRemove").onclick = () => remove(l => l !== selected);
  $("taClear").onclick = () => remove(() => false);
  $("taFibPick").onclick = () => pick("fib");
  $("taFibAuto").onclick = () => {
    delete saved.fib[place()];
    drawShapes();
    save();
  };
  addEventListener("keydown", e => {
    if (e.target.closest("input,select,textarea")) return;
    if (e.key === "Escape" && (picking || selected)) {
      picking = pointer = selected = null;
      drawShapes();
    } else if ((e.key === "Delete" || e.key === "Backspace") && selected) {
      e.preventDefault();
      remove(l => l !== selected);
    }
  });
  tools.addEventListener("click", e => {
    const tool = e.target.dataset.tool;
    if (!tool) return;
    saved.on = saved.on.includes(tool) ? saved.on.filter(t => t !== tool) : [...saved.on, tool];
    if (picking && picking.kind === "fib" && !on("fib")) picking = pointer = null;
    save();
    draw();
    if (on(tool) && FROM_APP.includes(tool) && !data) load();
  });

  if (current) changed();
  else draw();
})();
