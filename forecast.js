// Market Forecasting Lab and the forecast tools. Uses $, api, table, money and addClear from index.html.
// The models and tools come from the server, so a new file in forecast_models shows up here by itself.
(() => {
  const COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"];    // checked for color blindness in this order
  const ACTUAL = "var(--text)", PLAIN = "var(--dim)";
  const POLL_MS = 700;
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #fcForm,.fcTool form{align-items:end}
      #fcForm label:not(.pick),.fcTool form label{display:grid;gap:4px;color:var(--dim)}
      #fcForm label:not(.pick)>*,.fcTool form label>*{color:var(--text)}
      .fcTool form label{max-width:100%;grid-template-columns:minmax(0,max-content)}
      .fcTool select{max-width:100%}
      .fcTool form>label select{width:340px}    /* so it stays put when another tool is picked */
      #fcForm fieldset{flex-basis:100%;border:0;padding:0;margin:4px 0;display:flex;flex-wrap:wrap;gap:6px 28px;min-width:0}
      #fcForm legend{padding:0 0 4px;color:var(--dim)}
      #fcForm .pick{display:flex;gap:6px;align-items:center;cursor:pointer}
      #fcModels{border:1px solid var(--line);border-radius:4px}
      #fcForm .group{flex-basis:100%;display:flex;flex-wrap:wrap;gap:6px 20px;align-items:center;padding-right:12px}
      #fcForm .group+.group{border-top:1px solid var(--line)}
      #fcForm .group b{align-self:stretch;width:150px;padding:8px 12px;background:var(--bg);font-weight:600;font-size:12px;color:var(--dim)}
      @media (max-width:640px){#fcForm .group{padding:0 0 8px}#fcForm .group b{width:100%}#fcForm .group .pick{padding-left:12px}}
      #fcForm label[hidden]{display:none}
      #fcHeld{border:1px solid var(--line);border-left:3px solid var(--act);padding:2px 14px;margin:12px 0;max-width:90ch}
      #fcMsg,.fcMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #fcBar{height:4px;background:var(--line);margin:0 0 12px}
      #fcBar i{display:block;height:100%;background:var(--act);width:0}
      .fc p{margin:8px 0;max-width:90ch}
      .fc .dim,.fc small{color:var(--dim)}
      .fc small{display:block;font-size:12px;font-weight:400}
      .fcTool input[type=number]{width:130px}
      .fcHead{font-size:18px;max-width:90ch}
      .fc h3{font-size:14px;margin:22px 0 4px}
      .fc svg{display:block;width:100%;overflow:visible}
      .fc svg text{fill:var(--dim);font-size:12px}
      .fc svg .grid{stroke:var(--grid)}
      .fcKey{display:flex;flex-wrap:wrap;gap:6px 8px;margin:8px 0}
      .fcKey>*{display:inline-flex;align-items:center;gap:6px;padding:4px 10px;font-weight:400}
      .fcKey>button{background:none;color:var(--text);border:1px solid var(--line)}
      .fcKey>button[aria-pressed=true]{border-color:var(--act);background:var(--bg)}
      .fc .line{display:inline-block;width:16px;height:0;border-top:3px solid;vertical-align:middle;flex:none}
      .fc td .line{margin-right:8px}
      .fc .wide{overflow-x:auto}
      .fc .wide table{min-width:720px}
      .fc td,.fc th{vertical-align:top}
      .fc ul{color:var(--dim);padding-left:18px;max-width:90ch}
      .fcFacts{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:12px 0}
      .fcFacts>div{border:1px solid var(--line);padding:10px 12px}
      .fcFacts b{display:block;font-size:18px;font-weight:600}
    </style>
    <h2>Market Forecasting Lab</h2>
    <p class="dim">Run several forecasting models on one stock or on your whole portfolio, compare them on one chart, and see how right each one would have been on past prices.</p>
    <form id="fcForm" class="row">
      <label>What to forecast<select id="fcWhat"><option value="stock">One stock</option><option value="portfolio">My portfolio</option></select></label>
      <label id="fcStock">Company or ticker<input id="fcSymbol" data-for="usd" required></label>
      <label>Forecast<select id="fcKind"><option value="price">Price</option><option value="volatility">Volatility</option></select></label>
      <label>How far ahead<select id="fcHorizon"><option value="5">5 trading days</option><option value="30" selected>30 trading days</option><option value="90">90 trading days</option></select></label>
      <label>Test on the past<select id="fcYears"><option value="2">2 years</option><option value="5" selected>5 years</option><option value="10">10 years</option></select></label>
      <fieldset><legend id="fcMost"></legend><div id="fcModels" class="row" style="flex:1;gap:0"></div></fieldset>
      <button>Run models</button>
    </form>
    <div id="fcMsg" role="status"></div>
    <div id="fcBar" hidden><i></i></div>
    <div id="fcOut" hidden>
      <div class="fcHead" id="fcHead"></div>
      <p id="fcWhy"></p>
      <div id="fcHeld" hidden></div>
      <h3 id="fcChartTitle"></h3>
      <div class="fcKey" id="fcKey" role="group" aria-label="Model whose range and past forecasts are shown"></div>
      <div id="fcChart"></div><div class="read" id="fcChartRead"></div>
      <div id="fcVolBox"><h3>Expected volatility per year</h3><div id="fcVol"></div><div class="read" id="fcVolRead"></div></div>
      <div class="wide" tabindex="0" role="region" aria-label="Forecasts"><table id="fcNow"></table></div>
      <h3>Accuracy leaderboard</h3>
      <p class="dim" id="fcTested"></p>
      <div class="wide" tabindex="0" role="region" aria-label="Accuracy leaderboard"><table id="fcBoard"></table></div>
      <h3 id="fcPastTitle"></h3>
      <div id="fcPast"></div><div class="read" id="fcPastRead"></div>
      <ul id="fcNote" class="note"></ul>
    </div>`;
  section.classList.add("fc");
  $("panel-forecast").append(section);

  const worth = held => held ? accountMoney : n => money(n);    // the portfolio is worth something in its own currency
  const FORMATS = {percent: n => pct(n), money: n => money(n), number: n => n.toLocaleString("en-US", {maximumFractionDigits: 2})};
  const month = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", year: "numeric"});
  const mark = m => `<i class="line" style="border-color:${m.color};border-top-style:${m.style || "solid"}"></i>`;

  // Round steps for an axis between two values
  function ticks(low, high) {
    const raw = (high - low) / 6 || 1, size = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * size).find(s => s >= raw);
    const first = Math.ceil(low / step - 1e-9);
    return Array.from({length: Math.floor(high / step + 1e-9) - first + 1}, (_, i) => (first + i) * step);
  }

  /* Lines over shared positions 0 to count - 1. Empty values leave a gap.
     series: [{name, color, style, values}], band: {low, high, color, name}, ends: ranges after the last position, [{color, low, high, center}],
     at: [[position, text]] for the bottom axis, when(i): the position in words, idle: the text while nothing is pointed at,
     about: what it shows, see graphs.add, with places: the first columns of its table as [[name, kind, i => value], ...] and kind: that of the values */
  function lines(box, read, c) {
    const draw = () => {
      const W = Math.max(box.clientWidth, 280), H = W < 600 ? 240 : 320, LEFT = 62, TOP = 10, BOTTOM = 26;
      const RIGHT = 14 + (c.ends || []).length * 12;
      const all = [...c.series.flatMap(s => s.values), ...(c.band ? [...c.band.low, ...c.band.high] : []), ...(c.ends || []).flatMap(e => [e.low, e.high])].filter(v => v !== null);
      let low = Math.min(...all), high = Math.max(...all);
      const room = (high - low || Math.abs(high) || 1) * 0.05;
      low = low >= 0 ? Math.max(0, low - room) : low - room;
      high += room;
      const x = i => LEFT + i / Math.max(c.count - 1, 1) * (W - LEFT - RIGHT), y = v => TOP + (high - v) / (high - low) * (H - TOP - BOTTOM);
      const path = values => {
        let pen = "M";
        return values.map((v, i) => {
          if (v === null) { pen = "M"; return ""; }
          const step = `${pen}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
          pen = "L";
          return step;
        }).join("");
      };
      const DASH = {dashed: "7 5", dotted: "2 4"};
      let band = "";
      if (c.band) {
        const has = c.band.low.map((v, i) => i).filter(i => c.band.low[i] !== null);
        band = `<path d="M${has.map(i => `${x(i).toFixed(1)},${y(c.band.high[i]).toFixed(1)}`).join("L")}L${has.reverse().map(i => `${x(i).toFixed(1)},${y(c.band.low[i]).toFixed(1)}`).join("L")}Z" fill="${c.band.color}" opacity=".18"/>`;
      }
      const every = Math.ceil(c.at.length * 90 / (W - LEFT - RIGHT)), named = c.at.filter((_, n) => n % every === 0);    // so the dates don't touch
      box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img" aria-label="${safe(c.label)}">` +
        ticks(low, high).map(v => `<line class="grid" x1="${LEFT}" x2="${W - RIGHT}" y1="${y(v)}" y2="${y(v)}"/><text x="${LEFT - 8}" y="${y(v) + 4}" text-anchor="end">${c.axis(v)}</text>`).join("") +
        plotBox(LEFT, TOP, W - RIGHT, H - BOTTOM, named.map(([i]) => x(i))) + named.map(([i, text]) => `<text x="${x(i)}" y="${H - 6}" text-anchor="${i > c.count * 0.93 ? "end" : i < c.count * 0.05 ? "start" : "middle"}">${safe(text)}</text>`).join("") +
        band + (c.split === undefined ? "" : `<line class="grid" style="stroke:var(--dim)" stroke-dasharray="3 4" x1="${x(c.split)}" x2="${x(c.split)}" y1="${TOP}" y2="${H - BOTTOM}"/>`) +
        c.series.map(s => `<path d="${path(s.values)}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" ${DASH[s.style] ? `stroke-dasharray="${DASH[s.style]}"` : ""}/>`).join("") +
        (c.ends || []).map((e, n) => {
          const at = W - RIGHT + 12 + n * 12;
          return `<path d="M${at},${y(e.low)}V${y(e.high)}M${at - 3},${y(e.low)}h6M${at - 3},${y(e.high)}h6" stroke="${e.color}" stroke-width="2" fill="none"/><circle cx="${at}" cy="${y(e.center)}" r="4" fill="${e.color}"/>`;
        }).join("") +
        `<line class="cross" y1="${TOP}" y2="${H - BOTTOM}" stroke="${ACTUAL}" visibility="hidden"/></svg>`;
      read.textContent = c.idle;
      const picture = box.firstChild, cross = picture.querySelector(".cross");
      picture.onpointermove = e => {
        const spot = picture.getBoundingClientRect();
        const i = Math.max(0, Math.min(c.count - 1, Math.round(((e.clientX - spot.left) / spot.width * W - LEFT) / (W - LEFT - RIGHT) * (c.count - 1))));
        cross.setAttribute("x1", x(i));
        cross.setAttribute("x2", x(i));
        cross.setAttribute("visibility", "visible");
        read.innerHTML = `${safe(c.when(i))}: ` + c.series.filter(s => s.values[i] !== null)
          .map(s => `${mark(s)} ${safe(s.name)} <b>${c.format(s.values[i])}</b>`).join(" &nbsp; ") +
          (c.band && c.band.low[i] !== null ? ` &nbsp; Range of ${safe(c.band.name)} <b>${c.format(c.band.low[i])} to ${c.format(c.band.high[i])}</b>` : "");
      };
      picture.onpointerleave = () => {
        cross.setAttribute("visibility", "hidden");
        read.textContent = c.idle;
      };
    };
    const {places, kind, ...about} = c.about;
    graphs.add(box, () => ({...about, chart: "line", plot: c.series.map((_, n) => places.length + n), columns: [...places.map(([name, kind]) => [name, kind]), ...c.series.map(s => [s.name, kind]), ...(c.band ? [[`Low end of ${c.band.name}`, kind], [`High end of ${c.band.name}`, kind]] : [])],
      rows: () => Array.from({length: c.count}, (_, i) => [...places.map(([, , find]) => find(i)), ...c.series.map(s => s.values[i]), ...(c.band ? [c.band.low[i], c.band.high[i]] : [])])}));
    box.redraw = draw;
    if (!box.watched) {
      box.watched = new ResizeObserver(() => { if (box.clientWidth && box.clientWidth !== box.drawn) { box.drawn = box.clientWidth; box.redraw(); } });
      box.watched.observe(box);
    }
    box.drawn = box.clientWidth;
    draw();
  }

  // A few evenly spread dates for the bottom axis
  const dates = (days, most = 7) => {
    const count = Math.min(most, days.length);
    return Array.from({length: count}, (_, n) => Math.round(n * (days.length - 1) / Math.max(count - 1, 1))).map(i => [i, month(days[i])]);
  };

  // ---------------------------------------------------------------- the lab
  let offered = null, result = null, picked = null;
  let latest = 0, running = null;    // so an older, slower run can't replace a newer one

  const whole = () => $("fcWhat").value === "portfolio";
  const boxes = () => [...$("fcModels").querySelectorAll("input")];
  function limit() {
    const on = boxes().filter(b => b.checked).length;
    boxes().forEach(b => b.disabled = !b.checked && on >= offered.most);
  }
  function showModels() {
    const list = offered.models.filter(m => m.kind === $("fcKind").value && !m.baseline);
    let left = offered.most;
    $("fcModels").innerHTML = [...new Set(list.map(m => m.category))].map(name => `<div class="group"><b>${safe(name)}</b>${list.filter(m => m.category === name)
      .map(m => `<label class="pick" title="${safe(m.about)}"><input type="checkbox" value="${safe(m.key)}" ${m.checked && left-- > 0 ? "checked" : ""}>${safe(m.name)}</label>`).join("")}</div>`).join("");
    $("fcMost").textContent = `Models, up to ${offered.most}. Simple baselines are always included.`;
    limit();
  }

  const VERDICTS = {better: "Clearly better", worse: "Clearly worse", close: "Too close to call", few: "Too few tests"};
  const listed = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];

  // What the portfolio is made of, and why its past looks better than its future may be
  function portfolioNotes(held, price) {
    const SHOWN = 6, top = held.mix.slice(0, SHOWN), rest = held.mix.slice(SHOWN);
    const parts = [...top, ...(rest.length ? [[`${rest.length} more`, rest.reduce((sum, [, part]) => sum + part, 0)]] : [])];
    const out = Object.entries(held.left_out);
    return [
      `<b>Keep in mind:</b> you picked these stocks knowing how they did, so their past can look better than your future will. ${price ? "That flatters the growth and the Sharpe ratios below." : "Volatility suffers less from this than growth does."}`,
      `This is what today's mix would have been worth in the past: ${parts.map(([name, part]) => `${safe(name)} ${pct(part, 0)}`).join(", ")}. It ends at the ${accountMoney(held.value)} you have in stocks now.` +
        (held.cash > 0 ? ` Your ${accountMoney(held.cash)} in cash doesn't move, so it only counts in the last column of the first table.` : ""),
      ...(held.newer.length ? [`Newer stocks: ${held.newer.map(([s, from]) => `${safe(s)} has prices from ${day(from)}`).join(", ")}. Before that, that money counts as if it were spread over the others.`] : []),
      ...(out.length ? [`Left out: ${out.map(([s, why]) => `${safe(s)}, because ${safe(why)}`).join("; ")}. That money counts as if it were spread over the others.`] : [])
    ].map(text => `<p>${text}</p>`).join("");
  }

  function draw(r) {
    result = r;
    // A color belongs to a model for the whole result, whatever its place on the leaderboard
    const order = offered.models.map(m => m.key), byOrder = [...r.models].sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key));
    const real = byOrder.filter(m => !m.baseline), plain = byOrder.filter(m => m.baseline);
    real.forEach((m, i) => m.color = COLORS[i]);
    plain.forEach((m, i) => Object.assign(m, {color: PLAIN, style: i ? "dotted" : "dashed"}));
    r.ordered = [...real, ...plain];
    const best = r.models.find(m => !m.baseline), base = r.models.find(m => m.name === r.against), {tests} = r;
    const held = r.portfolio, it = held ? "portfolio" : "stock";
    picked = best || base;

    const better = r.models.filter(m => !m.baseline && m.against === "better").map(m => m.name);
    const versus = `“${r.against}”`, price = r.kind === "price";
    $("fcHead").textContent = `${r.symbol}, ${r.horizon} trading days ahead: ` + (!best ? "none of the models could run." : tests.count < r.min_tests ? `only ${tests.count} past tests fit in this period, too few to tell skill from luck.`
      : better.length ? `${listed(better)} clearly beat ${versus} in the past.` : `no model clearly beat ${versus} in the past.`);
    const off = m => price ? pct(m.test.mae) : `${(m.test.mae * 100).toFixed(1)} percentage points`;
    $("fcWhy").textContent = !best ? "" : `${best.name} came closest of the models, off by ${off(best)} on average over ${tests.count} tests. ${versus} was off by ${off(base)}. ` +
      (better.length ? "With several models tried at once, one can look good by luck, and past accuracy can fade." : price ? "That is the usual result: price moves are very hard to predict. Treat the forecasts below as possibilities." : "Treat the forecasts below as rough estimates.");

    $("fcHeld").hidden = !held;
    $("fcHeld").innerHTML = held ? portfolioNotes(held, price) : "";

    $("fcChartTitle").textContent = price ? "Forecasts next to each other" : held ? "How far the value could move" : "How far the price could move";
    $("fcVolBox").hidden = price;
    $("fcKey").innerHTML = `<span>${mark({color: ACTUAL})}${held ? "Value of today's mix" : "Actual price"}</span>` + r.ordered.map(m => `<button type="button" data-key="${safe(m.key)}">${mark(m)}${safe(m.name)}</button>`).join("");

    const end = m => m.path.center.at(-1), last = r.history.closes.at(-1);
    const money = worth(held);
    const range = m => `${money(m.path.low.at(-1))} to ${money(m.path.high.at(-1))}`;
    const about = m => `<td>${mark(m)}${safe(m.name)}${m.note ? `<small>${safe(m.note)}</small>` : ""}</td>`;
    const what = held ? "Value" : "Price", withCash = held && held.cash > 0;
    const account = m => withCash ? `<td>${money(m.path.low.at(-1) + held.cash)} to ${money(m.path.high.at(-1) + held.cash)}</td>` : "";
    table($("fcNow"), [...(price ? ["Model", `${what} in ${r.horizon} days`, "Change", "Likely range"] : ["Model", "Expected volatility per year", `Likely ${what.toLowerCase()} range`]), ...(withCash ? ["Likely range with your cash"] : [])],
      r.ordered.map(m => `<tr>${about(m)}${price ? `<td>${money(end(m))}</td><td>${change(end(m) / last - 1)}</td>` : `<td>${pct(m.expected_volatility)}</td>`}<td>${range(m)}</td>${account(m)}</tr>`));

    $("fcTested").textContent = `${tests.count} forecasts of ${r.horizon} trading days each, one after another, from ${day(tests.from)} to ${day(tests.to)}. ` +
      (price ? `The ${it} rose in ${pct(tests.rose, 0)} of them, so always guessing “up” would be right that often. ` + (tests.holding_sharpe === null ? "" : `Just holding it had a Sharpe ratio of ${tests.holding_sharpe.toFixed(2)}.`)
        : "Errors are in percentage points of yearly volatility.");
    const none = why => `<td title="${why}">n/a</td>`;
    const direction = m => m.test.direction === null ? none("It expects no change, so it has no direction") : `<td>${pct(m.test.direction, 0)}</td>`;
    const ratio = m => m.test.sharpe === null ? none("It never bought") : `<td>${m.test.sharpe.toFixed(2)}<small>Owned it ${pct(m.test.bought, 0)} of the time</small></td>`;
    table($("fcBoard"), ["Model, best first", "Average error (MAE)", "Error, large misses count more (RMSE)", "Right direction", `Landed in range (aim: ${pct(r.range, 0)})`, ...(price ? ["Sharpe ratio of following it"] : []), `Against ${versus}`],
      r.models.map((m, i) => `<tr><td>${i + 1}. ${mark(m)}${safe(m.name)}</td><td>${pct(m.test.mae, 2)}</td><td>${pct(m.test.rmse, 2)}</td>${direction(m)}<td>${pct(m.test.in_range, 0)}</td>${price ? ratio(m) : ""}` +
        `<td class="${m.against === "better" ? "up" : m.against === "worse" ? "down" : ""}">${m.against ? VERDICTS[m.against] : "The bar to beat"}</td></tr>`));

    const facts = byOrder.map(m => [m, offered.models.find(o => o.key === m.key)]);
    $("fcNote").innerHTML = [
      "Each test only uses prices from before its first day. The models train on up to four years before it, or eight for machine learning, then the test moves forward.",
      "A slow model isn't retrained for every test. It keeps its settings for up to about six months, and still sees every new price.",
      ...(r.late ? [`${held ? "Some of your stocks are" : "The stock is"} too new for the whole period, so the tests start once there are enough prices to train on.`] : []),
      `“Clearly” means the difference would rarely come from luck alone (about 1 time in 20). It takes at least ${r.min_tests} tests.`,
      `The likely range should hold the real ${held ? "value" : "price"} in ${pct(r.range, 0)} of cases. Far below that, a model is too sure of itself.`,
      ...(price ? [`Following a model means owning the ${it} only while it expects a rise, bought and sold at the next day's opening price. Cash earns the short-term rate of that time, such as that of 3-month Treasury bills. Trading costs and taxes are left out.`]
        : ["The direction is whether volatility went up or down from its recent level. The volatility that really happened is measured from daily closing prices."]),
      "Prices are adjusted for splits and dividends, up to the last finished trading day.",
      ...(held ? ["Your portfolio is treated like one stock. Every past day has today's percentages in each stock, as if you had traded back to them each day.", "Where a model below says “the stock”, read “your portfolio”."] : []),
      ...facts.map(([m, o]) => `<b>${safe(m.name)}:</b> ${safe(o.about)} It assumes: ${safe(o.assumes)}`)
    ].map(text => `<li>${text}</li>`).join("");
    $("fcOut").hidden = false;
    drawPicked();
  }

  // The charts that show one model's range or past forecasts
  const range = timeRanges.make("forecast", $("fcChart"), {all: "5 years", usual: "3mo", label: "Past shown", draw: () => drawPicked()});
  const volRange = timeRanges.make("forecast-volatility", $("fcVol"), {all: "5 years", usual: "3mo", label: "Past shown", draw: () => drawPicked()});
  const pastRange = timeRanges.make("forecast-tests", $("fcPast"), {all: "All tests", draw: () => drawPicked()});    // only what the chart shows. The leaderboard counts every test
  function drawPicked() {
    const r = result, m = picked, price = r.kind === "price";
    [...$("fcKey").querySelectorAll("button")].forEach(b => b.ariaPressed = String(b.dataset.key === m.key));
    // What a chart of the past and the coming days needs, for the past days that its range has
    function frame({length: before}) {
      const count = before + r.horizon, days = r.history.dates.slice(-before);
      return {before, days, places: [["Trading days from the latest price", "number", i => i - before + 1], ["Date", "date", i => i < before ? days[i] : null]], has: {
        count, split: before - 1, when: i => i < before ? day(days[i]) : `In ${i - before + 1} trading ${i === before ? "day" : "days"}`,
        at: [[0, day(days[0])], [Math.round(before / 2), day(days[Math.round(before / 2)])], ...(r.horizon / count > 0.2 ? [[before - 1, day(days.at(-1))]] : []), [count - 1, `+${r.horizon} days`]]}};
    }
    const {before, days, places, has} = frame(range.cut(r.history.dates)), past = r.history.closes.slice(-before), last = past.at(-1);
    const gap = n => Array(n).fill(null), future = values => [...gap(before - 1), last, ...values];
    // For their Excel files
    const what = r.portfolio ? "Today's mix of your stocks" : r.symbol, coming = {symbols: r.portfolio ? [] : [r.symbol], account: !!r.portfolio, x: "Trading days from the latest price", source: "Prices from Yahoo Finance. The forecasts are worked out by this app, and are not advice",
      about: [["Forecast for", `${r.horizon} trading days after ${day(days.at(-1))}`], ["Range shown", `${m.name}, ${pct(r.range, 0)} likely`]], places};
    lines($("fcChart"), $("fcChartRead"), {
      about: {...coming, title: `${what}: past ${r.portfolio ? "value" : "price"} and forecasts`, y: r.portfolio ? `Value, ${shownPortfolio.currency}` : "Price, USD", kind: r.portfolio ? "money" : "price"},
      ...has, format: worth(r.portfolio), axis: v => (r.portfolio ? currencySign(shownPortfolio.currency) : "$") + v.toLocaleString("en-US", {maximumFractionDigits: 2}), label: `Past ${r.portfolio ? "value" : "price"} and the forecasts`,
      series: [...(price ? r.ordered.map(o => ({name: o.name, color: o.color, style: o.style, values: future(o.path.center)})) : []), {name: r.portfolio ? "Value of today's mix" : "Actual price", color: ACTUAL, values: [...past, ...gap(r.horizon)]}],
      band: {low: future(m.path.low), high: future(m.path.high), color: m.color, name: m.name},
      ends: r.ordered.map(o => ({color: o.color, low: o.path.low.at(-1), high: o.path.high.at(-1), center: o.path.center.at(-1)})),
      idle: `The shaded area is the likely range of ${m.name}: the ${r.portfolio ? "value" : "price"} should land in it 8 times out of 10. The bars on the right compare every model's range on the last day. Pick another model above.`
    });
    const vol = price ? null : frame(volRange.cut(r.history.dates));
    if (vol) lines($("fcVol"), $("fcVolRead"), {
      about: {...coming, places: vol.places, about: coming.about.slice(0, 1), title: `${what}: past volatility and forecasts`, y: "Volatility, % a year", kind: "yield"},
      ...vol.has, format: n => pct(n), axis: v => pct(v, 0), label: "Past volatility and the forecasts",
      series: [...r.ordered.map(o => ({name: o.name, color: o.color, style: o.style, values: [...gap(vol.before), ...o.volatility]})), {name: "Measured over 21 days", color: ACTUAL, values: [...r.history.volatility.slice(-vol.before), ...gap(r.horizon)]}],
      idle: "The white line is the volatility of the past 21 days. The other lines are what each model expects for each coming day."
    });
    const tested = pastRange.cut(r.tests.days), recent = values => values.slice(-tested.length), t = m.test;
    $("fcPastTitle").textContent = price ? `${m.name}: predicted and actual returns` : `${m.name}: predicted and actual volatility`;
    lines($("fcPast"), $("fcPastRead"), {
      about: {...coming, title: `${what}: ${m.name}, predicted and actual ${price ? "returns" : "volatility"}${pastRange.past && `, ${pastRange.past}`}`, x: "Day the test ended", y: price ? `Return over ${r.horizon} trading days, %` : "Volatility, % a year", kind: "yield", about: [["Each row", `One test over ${r.horizon} trading days`]], places: [["Test ended on", "date", i => tested[i]]]},
      count: tested.length, when: i => `${r.horizon} trading days to ${day(tested[i])}`, at: dates(tested), format: price ? n => signedPct(n) : n => pct(n), axis: v => pct(v, 0), label: "Predicted and actual in each test",
      series: [{name: "Actual", color: ACTUAL, values: recent(t.actual)}, {name: `Predicted by ${m.name}`, color: m.color, style: m.style, values: recent(t.predicted)}],
      band: price ? {low: recent(t.low), high: recent(t.high), color: m.color, name: m.name} : null,
      idle: `White is what happened in each test, ${m.style || "colored"} is what the model said beforehand.${price ? " The shaded area is its likely range. A flat line means it hardly dared to predict a move." : ""}`
    });
  }
  $("fcKey").onclick = e => {
    const button = e.target.closest("button");
    if (!button) return;
    picked = result.ordered.find(m => m.key === button.dataset.key);
    drawPicked();
  };

  function stop() {
    latest++;
    if (running) api(`/api/forecast/runs/${running}`, null, "DELETE").catch(() => {});
    running = null;
    $("fcBar").hidden = true;
  }
  function clear() {
    stop();
    $("fcOut").hidden = true;
    $("fcMsg").textContent = "";
  }

  const begin = models => api("/api/forecast/runs", {symbol: whole() ? "" : $("fcSymbol").value, portfolio: whole(), kind: $("fcKind").value, horizon: Number($("fcHorizon").value), years: Number($("fcYears").value), models});
  const leftOut = r => Object.entries(r.errors).map(([name, why]) => `${name} was left out: ${why}.`).join(" ");
  // Waits for the result of a run, or stops when latest is no longer id
  async function follow(run, id, show = () => {}) {
    running = run.id;
    while (true) {
      await new Promise(done => setTimeout(done, POLL_MS));
      if (id !== latest) return;
      const now = await api(`/api/forecast/runs/${run.id}`);
      if (id !== latest) return;
      if (now.error) throw new Error(now.error);
      if (now.result) return now.result;
      if (now.progress.name) show(now.progress);
    }
  }
  // The tests take minutes of hard work and only use finished days, so a result on screen is renewed twice a day
  keepFresh($("fcOut"), 12 * 60, async () => {
    if (running) return;
    const id = latest, key = picked.key, run = await begin(boxes().filter(b => b.checked).map(b => b.value));
    if (id !== latest) return void api(`/api/forecast/runs/${run.id}`, null, "DELETE").catch(() => {});
    let found;
    try { found = await follow(run, id); } finally { if (id === latest) running = null; }
    return found && id === latest && (() => {
      draw(found);
      const same = found.ordered.find(m => m.key === key);    // the model you were looking at
      if (same) { picked = same; drawPicked(); }
    });
  }, $("fcMsg"));

  $("fcForm").onsubmit = async e => {
    e.preventDefault();
    if (!offered) return;
    clear();
    const id = latest, models = boxes().filter(b => b.checked).map(b => b.value);
    if (!models.length) {
      $("fcMsg").textContent = "Pick at least one model.";
      return;
    }
    $("fcMsg").textContent = "Getting past prices…";
    try {
      const run = await begin(models);
      if (id !== latest) {
        api(`/api/forecast/runs/${run.id}`, null, "DELETE").catch(() => {});
        return;
      }
      const found = await follow(run, id, ({name, part}) => {
        $("fcBar").hidden = false;
        $("fcBar").firstChild.style.width = pct(part);
        $("fcMsg").textContent = `Testing ${name} on past prices, ${pct(part, 0)} done. This can take a few minutes, and the rest of the app keeps working.`;
      });
      if (id !== latest) return;
      stop();
      draw(found);
      $("fcMsg").textContent = leftOut(found);
    } catch (err) {
      if (id !== latest) return;
      stop();
      $("fcMsg").textContent = err.message;
    }
  };
  addClear($("fcForm").querySelector("button"), $("fcOut"), $("fcMsg"), clear);
  // A result for other choices than the ones in the boxes would be easy to misread
  $("fcSymbol").oninput = $("fcHorizon").onchange = $("fcYears").onchange = clear;
  $("fcKind").onchange = () => { clear(); if (offered) showModels(); };
  $("fcModels").onchange = () => { clear(); limit(); };
  const showWhat = () => {
    $("fcStock").hidden = $("fcSymbol").disabled = whole();
    $("fcKind").options[0].textContent = whole() ? "Value" : "Price";
  };
  $("fcWhat").onchange = () => { clear(); showWhat(); };
  setup.boxes("fcWhat", "fcKind", "fcHorizon", "fcYears");
  showWhat();    // some browsers keep the choice when the page reloads

  // ---------------------------------------------------------------- the tools that aren't a forecast of one price
  function addTools(reports) {
    const tools = document.createElement("section");
    tools.className = "fc fcTool";
    tools.innerHTML = `<h2>Forecast tools</h2>
      <form class="row"><label>Tool<select></select></label><span class="row" style="align-items:end"></span><button>Show</button></form>
      <p class="dim"></p><div class="fcMsg" role="status"></div><div class="out" hidden></div>`;
    $("panel-forecast").append(tools);
    const find = s => tools.querySelector(s), form = find("form"), pick = find("select"), inputs = find("form span"), out = find(".out"), message = find(".fcMsg");
    let request = 0;
    pick.innerHTML = [...new Set(reports.map(r => r.category))].map(name => `<optgroup label="${safe(name)}">${reports.filter(r => r.category === name).map(r => `<option value="${safe(r.key)}">${safe(r.name)}</option>`).join("")}</optgroup>`).join("");
    const wipe = () => {
      request++;
      out.hidden = true;
      message.textContent = "";
    };
    const chosen = () => reports.find(r => r.key === pick.value);
    const field = b => b.type === "select" ? `<select name="${safe(b.name)}">${b.options.map(([value, label]) => `<option value="${safe(value)}" ${value === b.value ? "selected" : ""}>${safe(label)}</option>`).join("")}</select>`
      : b.label === "Compare with" ? `<input name="${safe(b.name)}" ${b.type === "ticker" ? "data-ticker data-example" : b.type === "tickers" ? "data-ticker data-many data-example" : ""} placeholder="${safe(b.value)} if left empty">`
      : `<input name="${safe(b.name)}" required ${b.type === "number" ? `type="number" step="any" ${b.min === undefined ? "" : `min="${b.min}"`} ${b.max === undefined ? "" : `max="${b.max}"`} value="${safe(b.value)}"` : `placeholder="${b.value ? `e.g. ${safe(b.value)}` : exampleTicker()}" ${b.type === "tickers" ? "data-ticker data-many data-example" : b.type !== "ticker" ? "" : b.value ? "data-ticker data-example" : "data-ticker"}`}>`;
    const show = () => {
      wipe();
      find("p").textContent = chosen().about;
      inputs.innerHTML = chosen().inputs.map(b => `<label>${safe(b.label)}${field(b)}</label>`).join("");
    };
    pick.onchange = show;
    inputs.oninput = wipe;
    show();
    addClear(form.querySelector("button"), out, message, wipe);

    const ask = () => api(`/api/forecast/reports/${pick.value}`, Object.fromEntries([...inputs.querySelectorAll("[name]")].map(b => [b.name, b.value.trim() || chosen().inputs.find(i => i.name === b.name).value])));
    keepFresh(out, 60, async () => {
      const id = request, r = await ask();
      return id === request && (() => drawReport(r));
    }, message);
    function drawReport(r) {
      const minus = text => String(text).replace(/(^|[\s(])-(?=[\d$])/g, "$1−");    // as in the rest of the app
      const part = (tag, text) => text ? `<${tag}>${safe(text)}</${tag}>` : "";
      out.innerHTML = (r.headline ? `<div class="fcHead">${safe(r.headline)}</div>` : "") +
        (r.facts ? `<div class="fcFacts">${r.facts.map(([label, value, why]) => `<div><span class="dim">${safe(label)}</span><b>${safe(minus(value))}</b>${part("small", why)}</div>`).join("")}</div>` : "") +
        (r.charts || []).map(c => `${part("h3", c.title)}<div class="fcKey">${c.series.map((s, i) => `<span>${mark({color: COLORS[s.color ?? i]})}${safe(s.name)}</span>`).join("")}</div><div class="plot"></div><div class="read"></div>`).join("") +
        (r.tables || []).map(t => `${part("h3", t.title)}<div class="wide"><table><tr>${t.head.map(h => `<th>${safe(h)}</th>`).join("")}</tr>${t.rows.map(row => `<tr>${row.map(cell => `<td>${safe(minus(cell ?? "n/a"))}</td>`).join("")}</tr>`).join("")}</table></div>`).join("") +
        (r.notes?.length ? `<h3>What to know</h3><ul>${r.notes.map(n => `<li>${safe(n)}</li>`).join("")}</ul>` : "");
      out.hidden = false;
      const plots = out.querySelectorAll(".plot");
      (r.charts || []).forEach((whole, i) => {
        const range = timeRanges.make(`report-${pick.value}-${i}`, plots[i], {all: "All days there are", draw: () => plot()});
        const plot = () => {
          const from = whole.dates.length - range.cut(whole.dates).length;
          // What money became starts over at the first day shown: at 0% for a return, or at $100
          const again = values => !from || !whole.grows ? values.slice(from) : values.slice(from).map(v => whole.format === "percent" ? (1 + v) / (1 + values[from]) - 1 : v / values[from] * 100);
          drawChart({...whole, title: range.past ? `${whole.title.replace(/, past 12 months$/, "")}, ${range.past}` : whole.title, dates: whole.dates.slice(from), series: whole.series.map(s => ({...s, values: again(s.values)}))}, i);
        };
        plot();
      });
      function drawChart(c, i) {
        lines(plots[i], plots[i].nextElementSibling, {
        about: {title: `${chosen().name}: ${c.title}`, symbols: [...inputs.querySelectorAll("[data-ticker]")].flatMap(b => b.value.toUpperCase().split(/[\s,]+/)).filter(Boolean), x: "Date", y: c.format === "percent" ? "%" : c.format === "money" ? "USD" : "Value",
          about: [...inputs.querySelectorAll("label")].map(l => [l.firstChild.textContent, l.querySelector("select")?.selectedOptions[0].textContent || l.querySelector("input")?.value || l.querySelector("input")?.placeholder || ""]), source: "Worked out by this app",
          kind: c.format === "percent" ? "yield" : c.format === "money" ? "price" : "number", places: [["Date", "date", i => c.dates[i]]]},
        count: c.dates.length, when: n => day(c.dates[n]), at: dates(c.dates), format: FORMATS[c.format], axis: c.format === "percent" ? v => +(v * 100).toFixed(2) + "%" : FORMATS[c.format], label: c.title,
        series: c.series.map((s, n) => ({...s, color: COLORS[s.color ?? n]})), idle: "Point at the chart for a day's values."
        });
      }
    }

    form.onsubmit = async e => {
      e.preventDefault();
      const id = ++request;
      message.textContent = "Working…";
      try {
        const r = await ask();
        if (id !== request) return;
        drawReport(r);
        message.textContent = "";
      } catch (err) {
        if (id !== request) return;
        out.hidden = true;
        message.textContent = err.message;
      }
    };
  }

  api("/api/forecast/models").then(found => {
    offered = found;
    showModels();
    if (found.reports.length) addTools(found.reports);
  }).catch(err => $("fcMsg").textContent = `Couldn't load the models: ${sentence(err.message)} Reload the page to try again.`);
})();
