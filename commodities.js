// The Commodities tab: prices, one commodity with its futures contracts, returns by year, volatility and correlations.
// Uses $, api, table, change, pct, signedPct, day, newChart and more from index.html. Nothing is downloaded until the tab is opened.
(() => {
  const BLUE = "#338ced", ORANGE = "#e76624";    // checked for color blindness on both backgrounds
  const GROUPS = ["Energy", "Metals", "Crops", "Livestock"];
  const panel = $("panel-commodities");
  panel.innerHTML = `
    <style>
      #panel-commodities [hidden]{display:none}
      #panel-commodities .dim{color:var(--dim)}
      #panel-commodities .scroll{max-height:none}
      #comPrices{min-width:760px}#comPrices td small{display:block;color:var(--dim)}
      #panel-commodities .group td{color:var(--act);font-size:12px;font-weight:600;padding-top:14px;text-align:left}
      #comPrices tr.shown td:first-child{box-shadow:inset 3px 0 var(--act);padding-left:10px}
      .comRange{position:relative;display:inline-block;width:110px;height:4px;border-radius:2px;background:var(--edge);vertical-align:middle}
      .comRange i{position:absolute;top:-4px;width:12px;height:12px;margin-left:-6px;border-radius:50%;background:${BLUE};border:2px solid var(--panel)}
      .comChart{height:260px}#comSwing{height:180px}
      .comPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:8px 32px;margin-top:8px}.comPair>div{min-width:0}
      #comFacts{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr))}
      #comTop{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}
      #comCurve svg{display:block;width:100%}#comCurve text{fill:var(--dim);font-size:12px}
      .comHeat{border-collapse:separate;border-spacing:2px;font-size:12px}
      .comHeat td,.comHeat th{border:0}.comHeat td:not(:first-child){text-align:center;border-radius:3px;padding:5px 3px}.comHeat th:not(:first-child){text-align:center}
      .comHeat td:first-child,.comHeat th:first-child{position:sticky;left:0;background:var(--panel);white-space:nowrap;z-index:1}
      #comYears{min-width:860px}#comTogether{min-width:1000px}
      #comTogether th:not(:first-child){vertical-align:bottom;padding:2px 0}#comTogether th span{writing-mode:vertical-rl;rotate:180deg;white-space:nowrap}
      #comTogether td:not(:first-child){padding:5px 0;min-width:32px}
      .comBars{display:grid;grid-template-columns:auto minmax(60px,1fr);gap:6px 12px;align-items:center}
      .comBars{position:relative;gap:0 12px}.comBars h3{grid-column:1;margin:0;padding:12px 0 2px;font-size:12px;color:var(--act)}
      .comBars>div{position:relative;align-self:stretch;margin-right:56px}.comBars>:is(span,.comBar){padding:3px 0;min-height:24px}.comBar em{position:absolute;margin-left:8px;font-style:normal;background:var(--panel)}.comBars i{display:block;position:relative;height:14px;margin-top:2px;min-width:2px;border-radius:0 4px 4px 0;background:${BLUE}}
    </style>
    <section><div class="row listHead"><h2>Commodity prices</h2><button type="button" id="comRefresh" class="plain">Refresh</button></div>
      <div id="comMsg" role="status">Loading. The first time of a day takes some seconds…</div>
      <div id="comTop" class="facts"></div>
      <div class="scroll" tabindex="0" role="region" aria-label="Commodity prices"><table id="comPrices"></table></div>
      <div class="note"><p>Most prices are those of the nearest futures contract: an agreement to buy or sell at a set price in a coming month. They come from Yahoo and are from the last finished trading day.</p>
        <p><b>Coal and nickel are monthly.</b> No free source has a daily price for them that is still updated. They are the average of a whole month for Australian coal, the usual yardstick for Asia, and for nickel. The International Monetary Fund publishes them through FRED, a few weeks after the month ends. Their changes compare months, so "1 month" is the newest month against the one before.</p>
        <p>These are changes in price, not what an investor would have earned. Someone who holds futures has to swap each contract for a later one that costs more or less, and funds that do this can end up far away from the price itself.</p></div></section>
    <section id="comOne"><h2>One commodity up close</h2>
      <form class="row"><label>Commodity<select id="comPick"></select></label><label>Both charts show<select id="comSpan"></select></label></form>
      <div id="comFacts" class="facts"></div>
      <h3 id="comPriceTitle">Price</h3><div id="comPrice" class="comChart"></div><div class="read" id="comPriceRead"></div>
      <div class="note"><p>How much it swung is the volatility over the three months before each day, as a percentage a year. Higher means wilder. The step when one contract takes over from the last counts too, which matters most for natural gas and livestock.</p>
        <p>The futures chart shows what each delivery month costs today. When later months cost less (traders call it backwardation), buyers are paying extra to have it now, which often means it is scarce. When they cost more (contango), there is usually enough, and the difference pays for storage. It isn't a forecast. Heating fuels cost more for winter and gasoline for summer, so the comparison is with the same season a year later.</p>
        <p>Contracts that nobody traded in the past month are left out. This app can't trade futures.</p></div>
      <p id="comMonthly" class="dim" hidden>This one has a single average price for each month, so there is no day-to-day volatility. There is no free source for its futures contracts either.</p>
      <div id="comDaily"><h3>How much it swung</h3><div id="comSwing"></div><div class="read" id="comSwingRead"></div>
        <h3>Futures prices by delivery month</h3><div id="comCurveMsg" role="status"></div>
        <div id="comCurveBody"><p id="comCurveSays"></p><div class="key"><span><i style="background:${BLUE}"></i><span id="comNow"></span></span><span><i class="dashed" style="border-color:var(--dim)"></i><span id="comThen"></span></span></div>
          <div id="comCurve"></div><div class="read" id="comCurveRead"></div>
          <details><summary>The contracts</summary><p id="comSize" class="dim"></p><div class="scroll" tabindex="0" role="region" aria-label="Futures contracts"><table id="comContracts"></table></div></details></div></div>
      </section>
    <section><h2>Commodity returns by year</h2><p>How much each price rose or fell in each calendar year.</p>
      <div class="scroll" tabindex="0" role="region" aria-label="Returns by year"><table id="comYears" class="comHeat"></table></div>
      <div class="note"><p>From the last price of one year to the last of the next. For coal and nickel, from the average of one December to that of the next. Gaps are years before Yahoo has usable prices.</p></div></section>
    <section><h2>How much commodity prices swing</h2>
      <div class="picks" role="group" aria-label="What to measure" id="comSwingBy"><button type="button" data-by="swing">Day to day, past year</button><button type="button" data-by="month_swing">Month to month, 5 years, with coal and nickel</button></div>
      <p id="comSwingSays" class="dim"></p><div id="comBars"></div>
      <div class="note"><p>Day to day is volatility: how far the daily changes of the past year spread, as a percentage a year. For comparison, the S&amp;P 500 is usually between 10% and 20%.</p><p>Month to month is the middle size of the change in the average price from one month to the next, up or down, over the past five years. It is measured in the same way for all, so coal and nickel can be compared too.</p></div></section>
    <section><h2>Commodities that move together</h2>
      <div class="picks" role="group" aria-label="Which changes to compare" id="comPairsBy"><button type="button" data-by="days">Daily changes, past year</button><button type="button" data-by="months">Monthly changes, 5 years, with coal and nickel</button></div>
      <p id="comPairsSays" class="dim"></p>
      <div class="key"><span><i class="block" style="background:${BLUE}"></i>Same direction</span><span><i class="block" style="background:${ORANGE}"></i>Opposite directions</span><span>A stronger color is a closer link</span></div>
      <div class="scroll" tabindex="0" role="region" aria-label="Correlations"><table id="comTogether" class="comHeat"></table></div>
      <div class="note"><p>1 means that two always moved in step, 0 that there was no link and −1 that they always moved in opposite directions. The S&amp;P 500 and the US dollar, against six other currencies, are there for comparison.</p><p>A link in the past doesn't say why, and it can change. Monthly numbers rest on only 60 months, so one below about 0.25 either way could be chance.</p></div></section>`;

  // ---------------------------------------------------------------- writing numbers
  const price = (c, v) => c.sign ? c.sign + v.toLocaleString("en-US", {minimumFractionDigits: c.digits, maximumFractionDigits: c.digits}) : `${v.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2})}¢`;
  const SOURCES = "Yahoo Finance, and the International Monetary Fund for coal and nickel";    // for the Excel files
  const unitOf = c => `${c.sign === "€" ? "euros" : c.sign ? "US dollars" : "US cents"} ${c.unit.replace("cents ", "")}`;
  const month = iso => day(iso, {month: "short", year: "numeric"});
  const dated = c => c.monthly ? `${month(c.date)} average` : day(c.date, {month: "short", day: "numeric"});
  const paint = (color, strength) => `background:color-mix(in srgb,${color} ${Math.round(Math.min(1, strength) * 60)}%,transparent)`;
  const groups = rows => GROUPS.map(name => [name, rows.filter(r => r.group === name)]).filter(g => g[1].length);

  // ---------------------------------------------------------------- what is chosen, remembered in this browser
  let data = null, details = {}, chosen = {id: "CL", swing: "swing", pairs: "days"};
  try { chosen = {...chosen, ...JSON.parse(localStorage.getItem("commodities"))}; } catch { /* nothing usable was saved */ }
  if (!["swing", "month_swing"].includes(chosen.swing)) chosen.swing = "swing";
  if (!["days", "months"].includes(chosen.pairs)) chosen.pairs = "days";
  const keep = () => { try { localStorage.setItem("commodities", JSON.stringify(chosen)); } catch { /* lasts until the page is closed */ } };
  const one = () => data.rows.find(r => r.id === chosen.id) || data.rows[0];

  // ---------------------------------------------------------------- the table of prices
  function drawPrices() {
    const best = data.rows.filter(r => r.moves.ytd !== null).sort((a, b) => b.moves.ytd - a.moves.ytd), wild = data.rows.filter(r => r.swing !== null).sort((a, b) => b.swing - a.swing)[0];
    $("comTop").innerHTML = [...(best.length > 1 ? [["Biggest rise this year", best[0], change(best[0].moves.ytd)], ["Biggest fall this year", best.at(-1), change(best.at(-1).moves.ytd)]] : []),
      ...(wild ? [["Wildest day to day", wild, pct(wild.swing, 0)]] : [])].map(([name, c, value]) => `<div>${name}<b>${value}</b>${c.name}</div>`).join("");
    const range = c => c.high > c.low ? `<span class="comRange" title="Past year: ${price(c, c.low)} to ${price(c, c.high)}"><i style="left:${((c.price - c.low) / (c.high - c.low) * 100).toFixed(1)}%"></i></span>` : "";
    table($("comPrices"), ["Commodity", "Price", "1 month", "This year", "1 year", "5 years, per year", "Low to high, past year"], groups(data.rows).flatMap(([name, rows]) => [
      `<tr class="group"><td colspan="7">${name}</td></tr>`,
      ...rows.map(c => `<tr class="${c === one() ? "shown" : ""}"><td><button type="button" class="link" data-id="${c.id}" title="See it up close">${c.name}</button><small>${c.sign === "€" ? "Euros" : c.sign ? "US dollars" : "US"} ${c.unit}</small></td>
        <td>${price(c, c.price)}<small class="${c.old ? "down" : ""}">${dated(c)}${c.old ? ", old" : ""}</small></td>
        ${["month", "ytd", "year", "five"].map(k => `<td>${change(c.moves[k])}</td>`).join("")}<td>${range(c)}</td></tr>`)]));
  }
  $("comPrices").onclick = e => {
    if (!e.target.dataset.id) return;
    pick(e.target.dataset.id);
    bringUp($("comOne"), {behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
  };

  // ---------------------------------------------------------------- one commodity
  // Each chart has its own range, and the list at the top sets both
  const charts = {}, RANGED = {comPrice: "commodity-price", comSwing: "commodity-swing"}, WHOLE = "All years there are", redraw = () => { if (data) drawOne(); };
  timeRanges.together($("comSpan"), Object.values(RANGED), {all: WHOLE, usual: "5y"});
  const ranges = Object.fromEntries(Object.entries(RANGED).map(([id, key]) => [id, timeRanges.make(key, $(id), {all: WHOLE, draw: redraw})]));
  const timeOf = t => typeof t === "string" ? t : t ? `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}` : null;
  function line(id, rows, label, write, says, about) {    // about: what it shows, see graphs.lines
    const made = charts[id] ||= (() => {
      const chart = newChart($(id), {label}), series = chart.addLineSeries({color: BLUE, lineWidth: 2, priceLineVisible: false});
      const made = {chart, series};
      chart.subscribeCrosshairMove(e => $(`${id}Read`).textContent = made.says(made.rows.find(([d]) => d === timeOf(e.time))));
      return made;
    })();
    made.rows = ranges[id].cut(rows);
    made.says = says;
    made.series.applyOptions({priceFormat: {type: "custom", minMove: 0.0001, formatter: write}});
    made.series.setData(made.rows.map(([time, value]) => ({time, value})));
    made.chart.timeScale().fitContent();
    const now = made.rows, {past} = ranges[id];
    graphs.add($(id), () => graphs.lines({...about, title: `${about.title}${past && `, ${past}`}`, source: one().monthly ? "International Monetary Fund, from FRED" : "Yahoo Finance"}, [{name: about.name, points: now}]));
    $(`${id}Read`).textContent = says(null);
  }

  function drawOne() {
    const c = one(), found = details[c.id];
    $("comPick").value = c.id;
    const facts = [[c.monthly ? "Average price" : "Price", price(c, c.price), `${dated(c)}, ${c.sign ? "" : "US cents "}${c.unit.replace("cents ", "")}`], ["Past year", change(c.moves.year), `${price(c, c.low)} to ${price(c, c.high)}`],
      ["Past 10 years, per year", change(c.moves.ten), c.moves.ten === null ? "No prices that far back" : "Price only"],
      ...(c.swing === null ? [] : [["Volatility, past year", pct(c.swing, 0), "From daily changes, a year"]]), ...(c.month_swing === null ? [] : [["Usual month", `±${pct(c.month_swing)}`, "Middle change of the average price, 5 years"]])];
    $("comFacts").innerHTML = facts.map(([name, value, about]) => `<div>${name}<b>${value}</b>${about}</div>`).join("");
    $("comPriceTitle").textContent = c.monthly ? "Average price of each month" : "Price";
    line("comPrice", c.points, "Price of the chosen commodity over time", v => price(c, v), row => row ? `${c.monthly ? month(row[0]) : day(row[0])}: ${price(c, row[1])}` : c.monthly ? "One point for each month." : "One point for each week.",
      {title: `${c.name}: ${c.monthly ? "average price of each month" : "price"}`, name: "Price", y: `Price, ${unitOf(c)}`, kind: "price"});
    $("comDaily").hidden = c.monthly;
    $("comMonthly").hidden = !c.monthly;
    if (c.monthly) return ranges.comSwing.offer(null);    // the list at the top shouldn't count a chart that isn't there
    if (found) line("comSwing", found.swings, "Volatility of the chosen commodity over time", v => pct(v, 0), row => row ? `${day(row[0])}: ${pct(row[1], 0)} a year` : "Volatility over the three months before each day.",
      {title: `${c.name}: volatility`, name: "Volatility", y: "Volatility over 3 months, % a year", kind: "yield"});
    drawCurve(c, found);
  }

  function drawCurve(c, found) {
    const curve = found?.curve;
    $("comCurveBody").hidden = !curve;
    $("comCurveMsg").textContent = !found ? "Loading the contracts…" : found.error ? `Couldn't load the contracts: ${found.error}` : curve ? "" : "Yahoo sent no contracts for this one. Try again in 15 minutes.";
    if (!curve) return;
    const rows = curve.rows, s = curve.slope;
    $("comNow").textContent = day(curve.day);
    $("comThen").textContent = "A month earlier";
    $("comCurveSays").textContent = (s ? Math.abs(s.change) < 0.01 ? `Delivery in ${month(s.to)} costs about the same as in ${month(s.from)}.`
      : `Delivery in ${month(s.to)} costs ${pct(Math.abs(s.change))} ${s.change < 0 ? "less" : "more"} than in ${month(s.from)}. ${s.change < 0 ? "Buyers are paying extra to have it sooner (backwardation)." : "Later delivery costs extra, as it usually does when there is enough (contango)."}` : "") +
      (rows.length < found.few ? ` Yahoo only has ${rows.length} ${rows.length === 1 ? "contract" : "contracts"} of this one.` : "");
    $("comSize").textContent = `Traded on ${found.contract.exchange}. One contract is ${found.contract.size}, and its code starts with ${found.contract.symbol}.`;
    const all = Math.max(...rows.map(r => r.traded));
    table($("comContracts"), ["Delivery", "Price", "Against the nearest", "Over the past month", "Contracts traded, past month"], rows.map(r => `<tr><td>${month(r.month)}</td><td>${price(c, r.price)}</td><td>${r === rows[0] ? "" : signedPct(r.price / rows[0].price - 1)}</td>
      <td>${change(r.before === null ? null : r.price / r.before - 1)}</td><td>${r.traded.toLocaleString("en-US")}${r.traded === all ? " (most)" : ""}</td></tr>`));
    plotCurve();
  }

  function plotCurve() {
    const c = data && one(), curve = c && !c.monthly && details[c.id]?.curve, box = $("comCurve"), wide = box.clientWidth;
    if (!curve || !wide) return;
    const rows = curve.rows, tall = 240, left = 64, right = 16, top = 12, bottom = 28;
    const at = r => Number(r.month.slice(0, 4)) * 12 + Number(r.month.slice(5, 7)), first = at(rows[0]), span = at(rows.at(-1)) - first || 1;
    const values = rows.flatMap(r => r.before === null ? [r.price] : [r.price, r.before]), room = (Math.max(...values) - Math.min(...values)) * 0.08 || values[0] * 0.02;
    const low = Math.min(...values) - room, high = Math.max(...values) + room;
    const x = r => left + (at(r) - first) / span * (wide - left - right), y = v => top + (high - v) / (high - low) * (tall - top - bottom);
    const size = 10 ** Math.floor(Math.log10((high - low) / 4)), step = [1, 2, 5, 10].map(n => n * size).find(n => (high - low) / n <= 5) || size * 10;
    const ticks = [];
    for (let n = Math.ceil(low / step); n * step <= high; n++) ticks.push(n * step);
    const path = part => rows.filter(r => r[part] !== null).map((r, i) => `${i ? "L" : "M"}${x(r).toFixed(1)} ${y(r[part]).toFixed(1)}`).join("");
    let last = -99;
    const names = rows.filter(r => { const fits = x(r) - last > (last === x(rows[0]) ? 100 : 74) && x(r) < wide - 30; if (fits) last = x(r); return fits; });
    box.innerHTML = `<svg viewBox="0 0 ${wide} ${tall}" height="${tall}" role="img" aria-label="Futures prices of ${c.name} by delivery month. The numbers are in the table below.">
      ${plotBox(left, top, wide - right, tall - bottom, names.map(x), ticks.map(y))}
      ${ticks.map(v => `<text x="${left - 8}" y="${y(v) + 4}" text-anchor="end">${price({...c, digits: step >= 1 ? 0 : Math.min(3, Math.ceil(-Math.log10(step)))}, v)}</text>`).join("")}
      ${names.map(r => `<text x="${x(r)}" y="${tall - 6}" text-anchor="${r === rows[0] ? "start" : "middle"}">${month(r.month)}</text>`).join("")}
      <path d="${path("before")}" fill="none" stroke="var(--dim)" stroke-width="2" stroke-dasharray="4 4"/><path d="${path("price")}" fill="none" stroke="${BLUE}" stroke-width="2"/>
      ${rows.map(r => `<circle cx="${x(r)}" cy="${y(r.price)}" r="4" fill="${BLUE}" stroke="var(--panel)" stroke-width="2"/>`).join("")}<line id="comCross" y1="${top}" y2="${tall - bottom}" stroke="var(--dim)" visibility="hidden"/></svg>`;
    graphs.add(box, () => ({title: `${c.name}: futures prices by delivery month`, y: `Price, ${unitOf(c)}`, x: "Delivery month", about: [["Prices of", day(curve.day)], ["Exchange", details[c.id].contract.exchange]], source: "Yahoo Finance", plot: [1, 2],
      columns: [["Delivery", "date"], ["Price", "price"], ["Price a month earlier", "price"], ["Contracts traded, past month", "number"]], rows: () => rows.map(r => [`${r.month.slice(0, 7)}-01`, r.price, r.before, r.traded])}));
    const idle = "Point at a month for its price.", cross = $("comCross");
    $("comCurveRead").textContent = idle;
    box.onpointermove = box.onpointerdown = e => {
      const px = e.clientX - box.getBoundingClientRect().left, r = rows.reduce((a, b) => Math.abs(x(b) - px) < Math.abs(x(a) - px) ? b : a);
      cross.setAttribute("x1", x(r));
      cross.setAttribute("x2", x(r));
      cross.setAttribute("visibility", "visible");
      $("comCurveRead").textContent = `${month(r.month)}: ${price(c, r.price)}${r.before === null ? "" : `, a month earlier ${price(c, r.before)}`}`;
    };
    box.onpointerleave = () => { cross.setAttribute("visibility", "hidden"); $("comCurveRead").textContent = idle; };
  }
  let width = 0;
  new ResizeObserver(() => {
    if ($("comCurve").clientWidth === width) return;
    width = $("comCurve").clientWidth;
    plotCurve();
  }).observe($("comCurve"));

  async function loadOne() {
    const {id, monthly} = one();
    if (monthly || details[id]?.curve) return;
    delete details[id];
    try { details[id] = await api(`/api/commodities/${id}`); } catch (e) { details[id] = {swings: [], curve: null, error: e.message}; }
    if (one().id === id) drawOne();
  }
  function pick(id) {
    chosen.id = id;
    keep();
    for (const row of $("comPrices").rows) row.classList.toggle("shown", row.querySelector("[data-id]")?.dataset.id === id);
    if (details[id]?.error) delete details[id];
    drawOne();
    loadOne();
  }
  $("comPick").onchange = () => pick($("comPick").value);
  $("comPick").form.onsubmit = e => e.preventDefault();

  // ---------------------------------------------------------------- all of them
  function drawYears() {
    const now = data.years.at(-1);
    $("comYears").innerHTML = `<tr><th><span class="unseen">Commodity</span></th>${data.years.map(y => `<th>${y}${y === now ? " so far" : ""}</th>`).join("")}</tr>` + data.rows.map(c => `<tr><td>${c.name}</td>${data.years.map(y => {
      const v = c.years[y];
      return v === undefined ? "<td></td>" : `<td style="${paint(`var(--${v < 0 ? "down" : "up"})`, Math.abs(v) / 0.6)}">${signedPct(v, 0)}</td>`;
    }).join("")}</tr>`).join("");
    nameYears();
  }

  const nameYears = () => graphs.add($("comYears").closest(".scroll,.wide") || $("comYears"), () => ({title: "How each commodity's price changed, year by year", y: "Commodity", x: "Change in price in the year, %", chart: "", source: SOURCES,
    columns: [["Commodity", "text"], ...data.years.map((y, i) => [`${y}${i === data.years.length - 1 ? " so far" : ""}`, "yield"])], rows: () => data.rows.map(c => [c.name, ...data.years.map(y => c.years[y])])}));
  const press = (box, by) => box.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.dataset.by === by));
  function drawSwings() {
    const by = chosen.swing, rows = data.rows.filter(r => r[by] !== null), grid = barGrid(0, Math.max(...rows.map(r => r[by])), pctTick);
    press($("comSwingBy"), by);
    $("comSwingSays").textContent = by === "swing" ? "Volatility a year, from daily changes. Coal and nickel aren't here, because they only have monthly prices." : "The middle size of the change from one month's average price to the next.";
    $("comBars").innerHTML = `<div class="comBars">${groups(rows).map(([name, own]) => `<h3>${name}</h3><div>${grid.lines}</div>${own.sort((a, b) => b[by] - a[by]).map(r => `<span>${r.name}</span><div class="comBar">${grid.lines}<em style="left:${grid.at(r[by])}%">${pct(r[by], by === "swing" ? 0 : 1)}</em><i style="width:${grid.at(r[by])}%"></i></div>`).join("")}`).join("")}<span></span>${grid.scale}</div>`;
    nameSwings();
  }
  const nameSwings = () => graphs.add($("comBars"), () => {
    const by = chosen.swing, rows = data.rows.filter(r => r[by] !== null).sort((a, b) => b[by] - a[by]);
    return {title: by === "swing" ? "Volatility of each commodity, past year" : "Usual change of each commodity from month to month", y: "Commodity", x: by === "swing" ? "Volatility, % a year" : "Middle size of a month's change, %", chart: "bar", plot: [2], source: SOURCES,
      columns: [["Commodity", "text"], ["Group", "text"], [by === "swing" ? "Volatility a year" : "Usual change in a month", "yield"]], rows: () => rows.map(r => [r.name, r.group, r[by]])};
  });
  $("comSwingBy").onclick = e => { if (data && e.target.dataset.by) chosen.swing = e.target.dataset.by, keep(), drawSwings(); };

  function drawPairs() {
    const r = data[chosen.pairs], name = id => data.names[id] || data.rows.find(c => c.id === id)?.name || id;
    const short = id => name(id).replace("Natural gas, US (Henry Hub)", "Gas, US").replace("Natural gas, Europe (TTF)", "Gas, Europe").replace(", Australia", "");
    press($("comPairsBy"), chosen.pairs);
    $("comTogether").innerHTML = "";
    if (!r) return $("comPairsSays").textContent = "There aren't enough prices for this right now. Try again in 15 minutes.";
    $("comPairsSays").textContent = chosen.pairs === "days" ? `${r.count} trading days up to ${day(r.to)}. Coal and nickel aren't here, because they only have monthly prices.` : `Changes in the average price of ${r.count} months, ${month(r.from)} to ${month(r.to)}.`;
    graphs.add($("comTogether").closest(".scroll"), () => ({title: "Commodities that move together", y: "Correlation, from −1 to 1", about: [["Compared", chosen.pairs === "days" ? "Daily changes, past year" : "Monthly changes, 5 years"], ["Up to", day(r.to)]], chart: "", source: SOURCES,
      columns: [["Commodity", "text"], ...r.ids.map(id => [name(id), "number"])], rows: () => r.matrix.map((row, i) => [name(r.ids[i]), ...row])}));
    $("comTogether").innerHTML = `<tr><th><span class="unseen">Commodity</span></th>${r.ids.map(id => `<th scope="col"><span>${safe(short(id))}</span></th>`).join("")}</tr>` + r.matrix.map((row, i) => `<tr><td>${safe(short(r.ids[i]))}</td>${row.map((v, j) => i === j ? "<td></td>"
      : v === null ? "<td>n/a</td>" : `<td style="${paint(v < 0 ? ORANGE : BLUE, Math.abs(v))}" title="${safe(short(r.ids[i]))} and ${safe(short(r.ids[j]))}: ${fixed(v, 2)}">${fixed(Math.round(v * 100) / 100 || 0, 2).replace("0.", ".")}</td>`).join("")}</tr>`).join("");
  }
  $("comPairsBy").onclick = e => { if (data && e.target.dataset.by) chosen.pairs = e.target.dataset.by, keep(), drawPairs(); };

  // ---------------------------------------------------------------- loading
  const FRESH_MS = 9.5 * 60 * 1000;    // the app asks Yahoo for the latest prices every 10 minutes
  let started = 0, busy = false, loading = null;
  const load = () => busy ? loading : loading = read();
  async function read() {
    busy = $("comRefresh").disabled = true;
    try {
      const found = await api("/api/commodities");
      if (found.days?.to !== data?.days?.to) details = {};    // the contracts change once a day
      data = found;
      started = Date.now();
      steady(panel, () => {
        $("comPick").replaceChildren(...groups(data.rows).map(([name, rows]) => {
          const group = Object.assign(document.createElement("optgroup"), {label: name});
          group.append(...rows.map(c => new Option(c.name + (c.monthly ? " (monthly)" : ""), c.id)));
          return group;
        }));
        drawPrices();
        drawOne();
        drawYears();
        drawSwings();
        drawPairs();
      });
      $("comMsg").textContent = (data.at ? `Click a name to see it up close. Latest prices from ${new Date(data.at * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"})}, which can be 10 to 15 minutes late. ` : "Click a name to see it up close. Prices are from the last finished day. ") + "Coal and nickel are averages of a whole month." + (data.missing.length ? ` No answer for ${data.missing.join(", ")}, so ${data.missing.length > 1 ? "they are" : "it is"} left out for now.` : "");
      loadOne();
    } catch (e) {
      $("comMsg").textContent = `Couldn't load commodities at ${clock()}: ${e.message}`;
    }
    busy = $("comRefresh").disabled = false;
  }
  $("comRefresh").onclick = load;
  const onOpen = () => { if (panel.classList.contains("open") && Date.now() - started > FRESH_MS) load(); };
  addEventListener("hashchange", onOpen);
  document.addEventListener("showcommodity", e => {    // from the Economy tab, such as CL
    if (data) pick(e.detail);
    else {
      chosen.id = e.detail;
      keep();
    }
    onOpen();
    bringUpLoading($("comOne"), loading);
  });
  document.addEventListener("autorefresh", onOpen);
  onOpen();
})();
