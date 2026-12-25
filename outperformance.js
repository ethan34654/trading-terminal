// Why the account beat or trailed an index: a bar for each reason, by month, by sector and by stock. Uses $, api, table, pct,
// change, signedPct, day, safe, tone, fixed, clock, showBubble, hideBubble and openChart from index.html.
(() => {
  // The colors of a column's parts. Neighbors can be told apart with color blindness too
  const PARTS = [
    {name: "Sectors", keys: ["sectors"], color: "#338ced"}, {name: "Stock picks", keys: ["picks"], color: "#e76624"}, {name: "Cash", keys: ["cash"], color: "#00a888"},
    {name: "Currencies", keys: ["currency"], color: "#d28e05"}, {name: "Everything else", keys: ["funds", "other", "timing", "rest"], color: "#8ea3b5"}];
  const REASONS = {
    sectors: ["Sectors", "Having more or less in a sector than the index"], picks: ["Stock picks", "Your stocks against the same sector of the index"],
    cash: ["Cash", "Money that wasn't invested"], currency: ["Currencies", "Exchange rates, on your side and the index's"],
    funds: ["Your funds", "Funds you own against the index"], other: ["Shorts, options, bonds and other currencies", "Each against the index"],
    timing: ["Time of your trades", "From your price to that day's close"], rest: ["Fees and small differences", "What the sectors don't explain"]};
  const ALWAYS = ["sectors", "picks", "cash"];    // the others only show if they did something
  const NOT_SECTORS = {"Funds": "Your funds", "Short positions and options": "Short positions and options", "Single bonds": "Single bonds", "Other currencies": "Money in other currencies", "Unknown sector": "Unknown sector"};

  const section = document.createElement("section");
  section.id = "why";
  section.innerHTML = `
    <style>
      #why h3{font-size:14px;margin:24px 0 6px}
      #why p{margin:8px 0;max-width:90ch}
      #why .dim,#whyNote,#why small{color:var(--dim)}
      #why label{display:grid;gap:4px;color:var(--dim)}#why label select{color:var(--text)}
      #whyHead{font-size:18px}
      #whyMsg{color:var(--act)}#whyMsg.wait{color:var(--dim)}
      .whyStep{display:grid;grid-template-columns:minmax(150px,290px) 1fr 92px;gap:0 20px;align-items:center}
      .whyStep>span{padding:7px 0}
      .whyStep.end{font-weight:600}.whyStep.end>*{border-top:1px solid var(--line)}
      .whyStep small{display:block}
      .whyStep>span:last-child{text-align:right;font-variant-numeric:tabular-nums}
      .whyBar{position:relative;align-self:stretch;min-height:36px;border:solid var(--frame);border-width:0 1px}
      .whyStep:first-child .whyBar{border-top-width:1px}.whyStep.end .whyBar{border-bottom-width:1px}
      .whyBar i{position:absolute;top:50%;height:18px;translate:0 -50%;border-radius:3px;min-width:2px}
      .whyBar i.up{background:var(--up)}.whyBar i.down{background:var(--down)}.whyBar i.all{background:var(--edge)}
      .whyBar b{position:absolute;top:0;bottom:0;width:1px;background:var(--grid)}.whyBar b.zero{background:var(--edge)}
      .whyScale{position:relative;height:22px;color:var(--dim);font-size:12px}
      .whyScale span{position:absolute;top:5px;translate:-50% 0;white-space:nowrap}
      #whyColumns{display:grid;grid-template-columns:auto 1fr;gap:0 8px;margin-top:8px}
      #whyAxis{position:relative;width:52px;color:var(--dim);font-size:12px}
      #whyAxis span{position:absolute;right:0;translate:0 -50%}
      #whyPlot{position:relative;display:flex;height:240px;border:1px solid var(--frame)}
      #whyPlot>hr{position:absolute;left:0;right:0;margin:0;border:0;border-top:1px solid var(--grid)}#whyPlot>hr.zero{border-color:var(--edge)}
      #whyPlot button{position:relative;flex:1;min-width:0;padding:0;background:none;border-radius:0;cursor:default}
      #whyPlot button:is(:hover,:focus-visible){background:var(--hover)}
      #whyPlot button i{position:absolute;left:50%;width:min(64%,34px);translate:-50% 0;border-bottom:2px solid var(--panel);box-sizing:border-box}
      #whyPlot button em{position:absolute;left:50%;width:9px;height:9px;translate:-50% -50%;rotate:45deg;background:var(--text);border:2px solid var(--panel);box-sizing:content-box}
      #whyNames{grid-column:2;display:flex;color:var(--dim);font-size:12px}
      #whyNames span{flex:1;min-width:0;text-align:center;white-space:nowrap}
      #why .key em{display:inline-block;width:8px;height:8px;rotate:45deg;background:var(--text);margin:0 7px 1px 2px}
      .bubble .whyTip{display:grid;grid-template-columns:1fr auto;gap:2px 16px;text-align:left}.bubble .whyTip b{text-align:right;margin:0;font-weight:600}
      #whySectors td:first-child,#whyStocks td:first-child{width:34%;min-width:170px}
      .whyPair{margin-top:5px}
      .whyPair i{display:block;height:6px;border-radius:0 3px 3px 0}.whyPair i+i{margin-top:2px}
      .whyPair .mine,#why .key .mine{background:#c98500}.whyPair .index,#why .key .index{background:#3987e5}
      .whyLine{position:relative;height:8px;margin-top:5px}
      .whyLine i{position:absolute;height:100%}.whyLine i.up{background:var(--up);border-radius:0 4px 4px 0}.whyLine i.down{background:var(--down);border-radius:4px 0 0 4px}
      .whyLine b{position:absolute;top:-3px;height:14px;width:1px;background:var(--dim)}
      #whyNote{max-width:90ch;margin-top:16px}
      @media (max-width:640px){.whyStep{grid-template-columns:1fr auto}.whyStep .whyBar{grid-row:2;grid-column:1/-1;min-height:26px;border-width:1px!important}
        .whyBar i{height:12px}.whyStep.end>span{border:0}.whyScale{grid-column:1/-1}.whyScale span:first-child{translate:0}.whyScale span:last-child{translate:-100% 0}}
    </style>
    <h2>Why you beat or trailed an index</h2>
    <p>Splits the difference between your return and an index into its reasons.</p>
    <div class="row">
      <label>Compare with<select id="whyIndex"><option value="SPY">S&amp;P 500</option><option value="XIU">S&amp;P/TSX 60</option><option value="QQQ">Nasdaq 100</option></select></label>
      <label>Period<select id="whyPeriod"><option value="all">Since your first trade</option><option value="month">Past month</option><option value="quarter">Past 3 months</option><option value="this_year">This year</option><option value="year">Past year</option></select></label>
    </div>
    <div id="whyMsg" role="status"></div>
    <div id="whyBody" hidden>
      <p id="whyHead"></p>
      <div id="whySteps"></div>
      <h3 id="whyPeriodTitle"></h3>
      <div id="whyKey" class="key"></div>
      <div id="whyColumns"><div id="whyAxis" aria-hidden="true"></div><div id="whyPlot" role="group" aria-label="The reasons in each part of the period. The table below has the numbers."></div><div id="whyNames" aria-hidden="true"></div></div>
      <details><summary>These numbers as a table</summary><div class="scroll" tabindex="0" role="region" aria-label="Reasons by period"><table id="whyPeriods"></table></div></details>
      <h3>By sector</h3>
      <div class="key"><span><i class="mine"></i>Part of your account</span><span><i class="index"></i>Part of the index</span></div>
      <div class="scroll" tabindex="0" role="region" aria-label="Reasons by sector" style="max-height:none"><table id="whySectors"></table></div>
      <div id="whyStockBox"><h3>By stock</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Your stocks against their sectors" style="max-height:560px"><table id="whyStocks"></table></div></div>
      <div id="whyMoneyBox"><h3>By currency</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Exchange rates"><table id="whyMoney"></table></div></div>
      <div id="whyNote" class="note"></div>
    </div>`;
  ($("gainNote") || $("benchNote") || $("perfBody")).closest("section").after(section);

  // Differences between two percentages are in percentage points
  const points = n => `${n >= 0.00005 ? "+" : ""}${fixed(Math.abs(n) < 0.00005 ? 0 : n * 100, 2)}`;
  const colored = n => n == null ? "" : `<span class="${tone(Math.round(n * 1e4))}">${points(n)}</span>`;
  const size = n => fixed(Math.abs(n * 100), 2);
  const small = n => Math.abs(n) < 0.00005;
  const list = names => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  const part = n => n == null ? "" : pct(n);

  function headline(r) {
    const gap = r.yours - r.index;
    const text = `Your account returned ${signedPct(r.yours, 2)}` + (small(gap) ? `, the same as the ${r.name}.` : `, ${size(gap)} points ${gap > 0 ? "more" : "less"} than the ${r.name}, which returned ${signedPct(r.index, 2)}.`);
    const sorted = Object.entries(r.effects).filter(([key, n]) => key !== "rest" && !small(n)).sort((a, b) => b[1] - a[1]);
    const best = sorted[0], worst = sorted.at(-1), name = key => REASONS[key][0].toLowerCase();
    return text + (best?.[1] > 0 ? ` What helped most: ${name(best[0])}, ${points(best[1])}.` : "") + (worst?.[1] < 0 ? ` What cost most: ${name(worst[0])}, ${points(worst[1])}.` : "");
  }

  const scale = (low, high) => { const t = roundTicks(low, high); return {...t, write: n => signedTick(n, t.digits)}; };

  // For the lines above the graphs
  const aboutIt = r => ({account: true, y: "Percentage points", about: [["Compared with", r.name], ["Period", `${day(r.from)} to ${day(r.to)}`]], source: "Yahoo Finance and iShares Canada"});

  // From the index's return, one reason at a time, to yours
  function drawSteps(r) {
    let at = r.index;
    const steps = [{name: `${r.name}`, from: 0, to: r.index, whole: true}];
    for (const [key, [name, about]] of Object.entries(REASONS)) {
      const n = r.effects[key];
      if (small(n) && !ALWAYS.includes(key)) continue;
      steps.push({name, about, from: at, to: at + n, n});
      at += n;
    }
    steps.push({name: "Your account", from: 0, to: r.yours, whole: true, end: true});
    const ends = steps.flatMap(s => [s.from, s.to]), {ticks, low, high, write} = scale(Math.min(...ends), Math.max(...ends)), span = high - low, x = n => (n - low) / span * 100;
    const lines = ticks.map(n => `<b class="${n ? "" : "zero"}" style="left:${x(n)}%"></b>`).join("");
    $("whySteps").innerHTML = steps.map(s => `<div class="whyStep ${s.end ? "end" : ""}"><span>${s.name}${s.about ? `<small>${s.about}</small>` : ""}</span>
      <div class="whyBar">${lines}<i class="${s.whole ? "all" : tone(s.n)}" style="left:${x(Math.min(s.from, s.to))}%;width:${Math.abs(s.to - s.from) / span * 100}%"></i></div>
      <span>${s.whole ? signedPct(s.to, 2) : colored(s.n)}</span></div>`).join("") +
      `<div class="whyStep" aria-hidden="true"><span></span><div class="whyScale">${ticks.map(n => `<span style="left:${x(n)}%">${write(n)}</span>`).join("")}</div><span></span></div>`;
    graphs.add($("whySteps"), () => ({title: `From the return of the ${r.name} to yours`, ...aboutIt(r), chart: "bar", plot: [1], columns: [["Step", "text"], ["Percentage points", "ratio"], ["Return so far, %", "ratio"]], rows: () => steps.map(s => [s.name, (s.whole ? s.to : s.n) * 100, s.to * 100])}));
  }

  const partsOf = effects => PARTS.map(p => ({...p, n: p.keys.reduce((sum, key) => sum + effects[key], 0)}));
  function drawColumns(r) {
    const unit = r.periods[0].name.startsWith("Week") ? "week" : r.periods[0].name.startsWith("Q") ? "quarter" : "month";
    $("whyPeriodTitle").textContent = `By ${unit}`;
    $("whyKey").innerHTML = PARTS.map(p => `<span><i style="background:${p.color}"></i>${p.name}</span>`).join("") + `<span><em></em>Your return minus the index's</span>`;
    const columns = r.periods.map(p => {
      let up = 0, down = 0;
      const pieces = partsOf(p.effects).filter(x => !small(x.n)).map(x => x.n > 0 ? {...x, from: up, to: up += x.n} : {...x, to: down, from: down += x.n});
      return {...p, pieces, up, down, gap: p.yours - p.index};
    });
    let top = Math.max(0.001, ...columns.map(c => c.up)), bottom = Math.min(0, ...columns.map(c => c.down));
    const {ticks, write, ...ends} = scale(bottom, top);
    ({low: bottom, high: top} = ends);
    const y = n => (top - n) / (top - bottom) * 100;
    $("whyAxis").innerHTML = ticks.map(n => `<span style="top:${y(n)}%">${write(n)}</span>`).join("");
    $("whyPlot").innerHTML = ticks.map(n => `<hr class="${n ? "" : "zero"}" style="top:${y(n)}%">`).join("") + columns.map((c, i) =>
      `<button type="button" data-at="${i}" aria-label="${c.name}: ${points(c.gap)} points against the index">${c.pieces.map(p => `<i style="top:${y(p.to)}%;height:${y(p.from) - y(p.to)}%;background:${p.color}"></i>`).join("")}<em style="top:${y(c.gap)}%"></em></button>`).join("");
    const every = Math.ceil(columns.length / Math.max(2, Math.floor((section.clientWidth - 90) / 84)));
    graphs.add($("whyColumns"), () => ({title: `Why you beat or trailed the ${r.name}, by ${unit}`, ...aboutIt(r), x: `Each ${unit}`, chart: "stacked", plot: PARTS.map((_, i) => i + 1),
      columns: [["Period", "text"], ...PARTS.map(p => [p.name, "ratio"]), ["Your return minus the index's", "ratio"], ["Your return, %", "ratio"], [`${r.name}, %`, "ratio"]], rows: () => columns.map(c => [c.name, ...partsOf(c.effects).map(p => p.n * 100), c.gap * 100, c.yours * 100, c.index * 100])}));
    $("whyNames").innerHTML = columns.map((c, i) => `<span>${i % every ? "" : c.name.replace("Week of ", "")}</span>`).join("");
    const show = e => {
      const at = e.target.closest?.("button")?.dataset.at;
      if (at === undefined) return hideBubble();
      const c = columns[at], box = e.target.closest("button").getBoundingClientRect();
      const lines = [["Your account", signedPct(c.yours, 2)], [safe(r.name), signedPct(c.index, 2)], ["Difference", points(c.gap)], ...partsOf(c.effects).map(p => [p.name, points(p.n)])];
      showBubble(`<b>${c.name}</b><span class="whyTip">${lines.map(([name, n]) => `<span>${name}</span><b>${n}</b>`).join("")}</span>`, box.left + box.width / 2, box.top + 10);
    };
    $("whyPlot").onpointerover = $("whyPlot").onclick = show;
    $("whyPlot").onfocusin = show;
    $("whyPlot").onpointerleave = $("whyPlot").onfocusout = hideBubble;
    table($("whyPeriods"), ["Period", "Your account", r.name, "Difference", ...PARTS.map(p => p.name)], columns.toReversed().map(c =>
      `<tr><td>${c.name}</td><td>${change(c.yours, 2)}</td><td>${change(c.index, 2)}</td><td>${colored(c.gap)}</td>${partsOf(c.effects).map(p => `<td>${colored(p.n)}</td>`).join("")}</tr>`));
  }

  function drawTables(r) {
    const most = Math.max(...r.sectors.flatMap(s => [Math.abs(s.weight), s.index_weight || 0]), 0.01);
    table($("whySectors"), ["Sector", "Part of your account", "Part of the index", "Your return in it", "The index's", "Added to your return", "From its size", "From your picks"], r.sectors.map(s =>
      `<tr><td>${safe(NOT_SECTORS[s.name] || s.name)}<div class="whyPair"><i class="mine" style="width:${Math.abs(s.weight) / most * 100}%"></i><i class="index" style="width:${(s.index_weight || 0) / most * 100}%"></i></div></td>
        <td>${pct(s.weight)}</td><td>${part(s.index_weight)}</td><td>${s.return == null || s.name === "Short positions and options" ? "" : change(s.return)}</td><td>${s.index_return == null ? "" : change(s.index_return)}</td><td>${colored(s.added)}</td><td>${colored(s.from_sector)}</td><td>${colored(s.from_picks)}</td></tr>`));
    $("whyStockBox").hidden = !r.stocks.length;
    const low = Math.min(0, ...r.stocks.map(s => s.effect)), span = Math.max(0, ...r.stocks.map(s => s.effect)) - low || 1, x = n => (n - low) / span * 100;
    const against = s => s.group === "Funds" || s.group === "Unknown sector" ? `the ${r.name}` : s.group;
    table($("whyStocks"), ["Stock", "Effect", "Its return", "Compared with", "Which returned", "Part of your account"], r.stocks.map(s =>
      `<tr><td><button type="button" class="link" data-show="${safe(s.symbol)}" title="Open this stock">${safe(s.symbol)}</button><div class="whyLine"><i class="${tone(s.effect)}" style="left:${x(Math.min(0, s.effect))}%;width:${Math.abs(s.effect) / span * 100}%"></i><b style="left:${x(0)}%"></b></div></td>
        <td>${colored(s.effect)}</td><td>${change(s.return)}</td><td>${safe(against(s))}</td><td>${change(s.against)}</td><td>${pct(s.weight)}</td></tr>`));
    graphs.table($("whySectors"), {title: `Your sectors against the ${r.name}`, ...aboutIt(r), y: "Part of your account and of the index, %", chart: "bar", plot: [1, 2]});
    graphs.table($("whyStocks"), {title: "Your stocks against their sectors", ...aboutIt(r), y: "Effect in percentage points", chart: "bar", plot: [1]});
    $("whyMoneyBox").hidden = !r.currencies.length;
    table($("whyMoney"), ["Currency", "Added to your return", "Added to the index's", "Effect"], r.currencies.map(c => `<tr><td>${safe(c.name)}</td><td>${colored(c.yours)}</td><td>${colored(c.index)}</td><td>${colored(c.effect)}</td></tr>`));
  }

  function draw(r) {
    $("whyBody").hidden = !r.days;
    $("whyMsg").className = "wait";
    $("whyMsg").textContent = r.days ? "" : "Nothing to explain yet. This starts after the first full trading day that follows your first trade.";
    if (!r.days) return;
    $("whyHead").textContent = headline(r);
    drawSteps(r);
    drawColumns(r);
    drawTables(r);
    const unknown = r.stocks.filter(s => s.group === "Unknown sector").map(s => s.symbol);
    $("whyNote").textContent = [
      `From the close on ${day(r.from)} to the close on ${day(r.to)}, with dividends on both sides. Today counts once it is over.`,
      r.cut && "The lists of companies in the index don't go back further.",
      "Effects are in percentage points and add up to the difference. Returns by sector and stock leave exchange rates out, and parts of the account are averages over the period.",
      `The ${r.name}'s sectors come from the companies that iShares Canada lists at the end of each month, moved forward with Yahoo's prices. The newest list is from ${day(r.list_day)}. Its return is that of the fund ${r.benchmark}.`,
      r.stocks.some(s => s.group === "Funds") && "Funds you own are compared with the whole index, because their sectors aren't known for past days.",
      unknown.length && `The sector of ${list(unknown)} isn't known right now, so ${unknown.length > 1 ? "they are" : "it is"} compared with the whole index.`,
      r.missing.length && `Yahoo has no prices for ${list(r.missing)}.`,
      r.days < 60 && "Over a few weeks, most of this is chance."].filter(Boolean).join(" ");
  }

  let latest = 0, shown = null, seen = false;    // latest: so an older, slower reply can't replace a newer one
  async function update() {
    const id = ++latest;
    $("whyMsg").className = "wait";
    $("whyMsg").textContent = shown ? "Updating…" : "Working it out from the prices of every company in the index. The first time each day can take half a minute…";
    try {
      const r = await api(`/api/outperformance?benchmark=${$("whyIndex").value}&period=${$("whyPeriod").value}`);
      if (id !== latest) return;
      shown = r;
      draw(r);
    } catch (e) {
      if (id !== latest) return;
      $("whyBody").hidden = true;    // old numbers for other choices would be easy to misread
      shown = null;
      $("whyMsg").className = "";
      $("whyMsg").textContent = `Couldn't work this out at ${clock()}: ${e.message}`;
    }
  }

  // Its last day is always a finished one, so there is something new once a day
  keepFresh($("whyBody"), 180, async () => {
    const id = latest, r = await api(`/api/outperformance?benchmark=${$("whyIndex").value}&period=${$("whyPeriod").value}`);
    return id === latest && JSON.stringify(r) !== JSON.stringify(shown) && (() => draw(shown = r));
  });

  $("whyIndex").value = shownPortfolio.currency === "CAD" ? "XIU" : "SPY";
  setup.boxes("whyIndex", "whyPeriod");
  $("whyIndex").onchange = $("whyPeriod").onchange = update;
  $("whyStocks").onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };
  // It needs the prices of up to 500 companies, so it waits until the section is open and in view
  let inView = false;
  const start = () => {
    if (seen || !inView || section.classList.contains("folded")) return;
    seen = true;
    update();
  };
  new IntersectionObserver(entries => { inView = entries.at(-1).isIntersecting; start(); }).observe(section);
  $("panel-portfolio").addEventListener("folded", start);    // look.js says so when a section opens
  document.addEventListener("traded", () => { if (seen) update(); });
  let width = 0;
  new ResizeObserver(() => {
    if (!shown?.days || Math.abs(section.clientWidth - width) < 20 || !section.clientWidth) return;
    width = section.clientWidth;
    drawColumns(shown);
  }).observe(section);
})();
