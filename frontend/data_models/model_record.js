// Model record: how good the forecasting models have been over all the stocks they were tested on, and what became of
// earlier forecasts. Uses $, api, table, money, clock and latestPortfolio from index.html, and the styles of data_quality.js.
(() => {
  const panel = $("panel-quality"), POLL_MS = 1000;
  const score = document.createElement("section"), saved = document.createElement("section");
  score.innerHTML = `
    <style>
      :is(#mrBoard,#mrLiveTable) td{white-space:nowrap}
      #mrRun{align-items:end;margin:12px 0}
      #mrRun label{display:grid;gap:4px;color:var(--dim)}#mrRun label>*{color:var(--text)}
      #mrStocks{width:300px;max-width:100%}
      #mrBar{height:4px;background:var(--line);margin:0 0 12px}#mrBar i{display:block;height:100%;width:0;background:var(--act)}
      .mrTitle{font-size:18px;max-width:90ch}
      #panel-quality h3{font-size:14px;margin:22px 0 4px}
      .mrChart{max-width:900px}
      .mrChart svg{display:block;width:100%}.mrChart text{fill:var(--dim);font-size:12px}.mrChart .name{fill:var(--text)}
      .mrChart g:hover rect.hit{fill:var(--hover)}
      .mrYears td:not(:first-child){text-align:center}.mrYears th:not(:first-child){text-align:center}
      #mrSaved details{border-top:1px solid var(--line);padding:10px 0}#mrSaved summary{width:auto}
      #mrSaved summary small{display:block;padding-left:15px}
      #mrSaved .row{margin-top:8px}
      #panel-quality ul{color:var(--dim);padding-left:18px;max-width:90ch}
    </style>
    <div class="row dqHead"><h2>Model scorecard</h2><div class="row">
      <select id="mrKind" aria-label="What the models forecast"><option value="price">Price</option><option value="volatility">Volatility</option></select>
      <select id="mrHorizon" aria-label="How far ahead"><option value="5">5 trading days ahead</option><option value="30" selected>30 trading days ahead</option><option value="90">90 trading days ahead</option></select></div></div>
    <p class="dim">How good the models of the Forecast tab were on past prices, over all the stocks you tested them on. Every run of the forecasting lab on a stock adds to this.</p>
    <form id="mrRun" class="row">
      <label>Stocks to test<input id="mrStocks" data-ticker data-many data-example data-for="usd" required placeholder="e.g. AAPL, KO, JPM"></label>
      <label>Models<select id="mrModels"><option value="all">All of them</option><option value="usual">Only the usual ones, quicker</option></select></label>
      <label>Test on the past<select id="mrYears"><option value="2">2 years</option><option value="5" selected>5 years</option><option value="10">10 years</option></select></label>
      <button>Test models</button><button type="button" id="mrStop" class="plain" hidden>Stop</button>
    </form>
    <div class="dqMsg" id="mrMsg" role="status"></div>
    <div id="mrBar" hidden><i></i></div>
    <div id="mrOut" hidden>
      <div class="mrTitle" id="mrTitle"></div>
      <h3 id="mrChartTitle"></h3><div id="mrChart" class="mrChart"></div><div class="read" id="mrRead"></div>
      <div class="dqWide" tabindex="0" role="region" aria-label="Model scorecard"><table id="mrBoard"></table></div>
      <h3>Is a model getting better or worse?</h3>
      <p class="note dim">The same comparison for each year on its own. One year holds few tests, so look for a pattern and not at a single number.</p>
      <div class="dqWide" tabindex="0" role="region" aria-label="Scores by year"><table id="mrYearTable" class="mrYears"></table></div>
      <h3>How to read this</h3><ul id="mrNotes"></ul>
    </div>`;
  saved.innerHTML = `<h2>Saved forecasts</h2>
    <p>Each run of the lab on a stock also saves its forecast from that day. Once the days have passed, the app checks it against what happened. <span class="note">No model could have seen the answer, so this is the fairest test, but it takes months to fill.</span></p>
    <div class="dqMsg" id="mrSavedMsg" role="status"></div><div id="mrLive" hidden><div class="dqWide" tabindex="0" role="region" aria-label="Results of saved forecasts"><table id="mrLiveTable"></table></div></div><div id="mrSaved"></div>`;
  panel.append(score, saved);

  const signed = signedPct;
  const count = (n, one, more = one + "s") => `${n.toLocaleString("en-US")} ${n === 1 ? one : more}`;
  const listed = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
  const color = (n, least = 0.0005) => Math.abs(n) < least ? "" : n > 0 ? "up" : "down";
  const VERDICTS = {better: ["up", "Clearly better"], worse: ["down", "Clearly worse"], close: ["", "Too close to call"], few: ["", "Too few periods"]};
  const verdict = (m, r) => { const [look, word] = VERDICTS[m.verdict]; return `<td class="${look}">${word}${m.verdict === "few" ? `<small>${m.periods} of ${r.min_periods}</small>` : ""}</td>`; };

  // One bar per model: right and green for smaller errors than the baseline, left and red for larger ones
  function bars(box, read, models, idle) {
    const draw = () => {
      const W = Math.max(box.clientWidth, 300), ROW = 26, NAME = W < 560 ? 130 : 210, PAD = 56, TOP = 20;
      const {ticks, low, high, digits} = roundTicks(Math.min(0, ...models.map(m => m.skill)), Math.max(0, ...models.map(m => m.skill))), span = high - low;
      const x = v => NAME + PAD + (v - low) / span * (W - NAME - 2 * PAD), zero = x(0), bottom = TOP + models.length * ROW + 4, H = bottom + 20;
      const letters = Math.floor(NAME / 7);
      box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img" aria-label="${safe(models.map(m => `${m.name} ${signed(m.skill)}`).join(", "))}">
        <text x="${zero - 6}" y="12" text-anchor="end">${zero > NAME + 110 ? "Larger errors" : ""}</text><text x="${zero + 6}" y="12">${W - zero > 110 ? "Smaller errors" : ""}</text>` + plotBox(NAME, TOP, W - 1, bottom, ticks.map(x)) + ticks.map(v => `<text x="${x(v)}" y="${H - 5}" text-anchor="middle">${signedTick(v, digits)}</text>`).join("") + models.map((m, i) => {
        const y = TOP + i * ROW, to = x(m.skill), wide = Math.abs(to - zero), r = Math.min(4, wide), up = m.skill >= 0, side = up ? 1 : -1;
        const shape = `M${zero},${y + 5}h${side * (wide - r)}q${side * r},0 ${side * r},${r}v${16 - 2 * r}q0,${r} ${-side * r},${r}h${-side * (wide - r)}z`;
        return `<g data-i="${i}"><rect class="hit" x="0" y="${y}" width="${W}" height="${ROW}" fill="transparent"/><text class="name" x="0" y="${y + 17}">${safe(m.name.length > letters ? m.name.slice(0, letters - 1) + "…" : m.name)}</text>
          <path d="${shape}" fill="var(--${up ? "up" : "down"})"/><text x="${to + side * 6}" y="${y + 17}" text-anchor="${up ? "start" : "end"}">${signed(m.skill)}</text></g>`;
      }).join("") + `<line x1="${zero}" x2="${zero}" y1="${TOP}" y2="${bottom}" stroke="var(--dim)"/></svg>`;
      read.textContent = idle;
      box.firstChild.onpointermove = e => {
        const m = models[e.target.closest("g")?.dataset.i];
        read.textContent = m ? `${m.name}: ${m.stocks.map(s => `${s.symbol} ${signed(s.skill)}`).join(", ")}` : idle;
      };
      box.firstChild.onpointerleave = () => read.textContent = idle;
    };
    box.redraw = draw;
    if (!box.watched) {
      box.watched = new ResizeObserver(() => { if (box.clientWidth && box.clientWidth !== box.drawn) { box.drawn = box.clientWidth; box.redraw(); } });
      box.watched.observe(box);
    }
    box.drawn = box.clientWidth;
    draw();
  }

  function drawScore(r) {
    const t = r.tested, price = r.kind === "price", against = `“${r.against}”`;
    $("mrOut").hidden = !t.models.length;
    if (!t.models.length) return;
    const real = t.models.filter(m => !m.baseline), better = real.filter(m => m.verdict === "better").map(m => m.name), few = real.every(m => m.verdict === "few");
    $("mrTitle").textContent = !real.length ? "" : few ? "There are too few tests yet to tell skill from luck." : better.length ? `${listed(better)} clearly beat ${against}.` : `No model clearly beat ${against}, which takes no skill at all.`;
    $("mrChartTitle").textContent = `Average error compared with ${against}`;
    const tested = [...new Set(t.models.flatMap(m => m.stocks.map(s => s.symbol)))];
    graphs.add($("mrChart"), () => ({title: `How each model's error compares with ${against}`, symbols: tested, about: [["Tests", `${day(t.from)} to ${day(t.to)}`]], y: "Model", x: "Errors smaller (+) or larger (−) than the baseline's, %", chart: "bar", plot: [1], source: "Tests by this app on prices of Yahoo Finance",
      columns: [["Model", "text"], ["All stocks", "yield"], ...tested.map(s => [s, "yield"])], rows: () => t.models.map(m => [m.name, m.skill, ...tested.map(s => m.stocks.find(x => x.symbol === s)?.skill)])}));
    bars($("mrChart"), $("mrRead"), t.models, `Tested on ${listed(t.stocks)}, from ${day(t.from)} to ${day(t.to)}. Point at a model to see each stock.`);
    table($("mrBoard"), ["Model, best first", "Errors against the baseline", "Stocks where it was better", ...(price ? ["Right direction"] : []), `Landed in range (aim: ${pct(r.range, 0)})`, "Tests", "Verdict"], t.models.map((m, i) =>
      `<tr><td>${i + 1}. ${safe(m.name)}${m.baseline ? "<small>Simple baseline</small>" : ""}</td><td class="${color(m.skill)}">${pct(Math.abs(m.skill))} ${m.skill >= 0 ? "smaller" : "larger"}</td><td>${m.stocks.filter(s => s.skill > 0).length} of ${m.stocks.length}</td>` +
      (price ? `<td>${m.direction === null ? "n/a" : pct(m.direction, 0)}</td>` : "") + `<td>${pct(m.in_range, 0)}${Math.abs(m.in_range - r.range) > 0.1 ? `<small>${m.in_range < r.range ? "Too sure of itself" : "Too cautious"}</small>` : ""}</td><td>${m.tests.toLocaleString("en-US")}<small>${count(m.periods, "period")}</small></td>${verdict(m, r)}</tr>`));
    const years = [...new Set(t.models.flatMap(m => Object.keys(m.years)))].sort();
    table($("mrYearTable"), ["Model", ...years], t.models.map(m => `<tr><td>${safe(m.name)}</td>${years.map(y => m.years[y] == null ? `<td class="dim">n/a</td>` : `<td class="${color(m.years[y], 0.005)}">${signed(m.years[y], 0)}</td>`).join("")}</tr>`));
    const uneven = new Set(t.models.map(m => m.stocks.map(s => s.symbol).sort().join())).size > 1;
    $("mrNotes").innerHTML = [
      `${against} is the simplest guess, so a model is only worth using if its errors are clearly smaller. +10% means errors 10% smaller. Every stock counts equally.`,
      ...(uneven ? ["Not every model was tested on the same stocks, so part of a difference can come from the stocks. Test all models on the same list to compare them fairly."] : []),
      ...(t.rose !== null ? [`Prices rose in ${pct(t.rose, 0)} of these tests, so always guessing “up” would be right that often.`] : []),
      `Stocks tend to move together, so tests from the same weeks count as one period. “Clearly” needs at least ${r.min_periods} periods and a difference that would rarely come from luck, about 1 time in 20. With many models, one can still get there by luck.`,
      "Only the newest test of each model on each stock counts. These are stocks you chose today, knowing how they did.",
    ].map(text => `<li>${safe(text)}</li>`).join("");
  }

  function drawSaved(r) {
    const {groups, done, models} = r.live, price = r.kind === "price", opened = new Set([...$("mrSaved").querySelectorAll("details[open]")].map(d => d.dataset.key));
    $("mrSavedMsg").textContent = !groups.length ? "Nothing saved for this choice yet. Test a model above, or run one on the Forecast tab." :
      `${count(groups.length, "forecast")} saved, ${done} finished.` + (done ? "" : " Results show up here once the first one finishes.");
    $("mrLive").hidden = !models.length;
    if (models.length) table($("mrLiveTable"), ["Model, best first", `Errors against “${r.against}”`, "Landed in range", "Finished forecasts", "Verdict"], models.map((m, i) =>
      `<tr><td>${i + 1}. ${safe(m.name)}</td><td class="${color(m.skill)}">${pct(Math.abs(m.skill))} ${m.skill >= 0 ? "smaller" : "larger"}</td><td>${pct(m.in_range, 0)}</td><td>${m.tests}<small>${count(m.periods, "period")}</small></td>${verdict(m, r)}</tr>`));
    $("mrSaved").innerHTML = groups.map(g => {
      const first = g.models[0], over = first.actual !== null, key = `${g.symbol} ${g.start}`, passed = first.passed;
      const at = passed ? passed - 1 : 0, inside = m => over ? m.low <= m.moved && m.moved <= m.high : m.path.low[at] <= m.moved && m.moved <= m.path.high[at];
      const status = passed === null ? "no newer prices from Yahoo" : over ? `finished ${day(first.end)}, the price moved ${signed(first.moved)}${price ? "" : ` with ${pct(first.actual)} volatility`}` : passed ? `${passed} of ${first.horizon} days passed, the price moved ${signed(first.moved)} so far` : `waiting for the next closing price`;
      return `<details data-key="${safe(key)}" ${opened.has(key) ? "open" : ""}><summary>${safe(g.symbol)}, from ${day(g.start)}<small>${count(g.models.length, "model")}, ${status}${passed ? `. ${g.models.filter(inside).length} of ${g.models.length} have it in their range` : ""}</small></summary>
        <div class="dqWide"><table><tr><th>Model</th><th>${price ? "Expected change" : "Expected volatility per year"}</th><th>Likely price range</th><th>${over ? "Off by" : "Now"}</th></tr>${[...g.models].sort((a, b) => over ? Math.abs(a.predicted - a.actual) - Math.abs(b.predicted - b.actual) : a.baseline - b.baseline).map(m =>
          `<tr><td>${safe(m.name)}</td><td>${price ? change(m.predicted) : pct(m.predicted)}</td><td>${signed(m.low)} to ${signed(m.high)}</td><td>${over ? `${(Math.abs(m.predicted - m.actual) * 100).toFixed(1)} points` : !passed ? "Too early" : inside(m) ? "✓ In range" : "✕ Out of range"}</td></tr>`).join("")}</table></div>
        <div class="row"><button type="button" class="plain" data-symbol="${safe(g.symbol)}" data-start="${g.start}" aria-label="Remove the saved forecast for ${safe(g.symbol)} from ${day(g.start)}">Remove</button></div></details>`;
    }).join("");
  }

  let latest = 0;
  const chosen = () => ({kind: $("mrKind").value, horizon: Number($("mrHorizon").value)});
  async function load() {
    const id = ++latest, {kind, horizon} = chosen();
    try {
      const r = await api(`/api/models/record?kind=${kind}&horizon=${horizon}`);
      if (id !== latest) return;
      drawScore(r);
      drawSaved(r);
      if (!job) $("mrMsg").textContent = r.tested.models.length ? "" : "Nothing tested for this choice yet. Press Test models to start. A stock takes a minute or two.";
    } catch (e) {
      if (id === latest) $("mrMsg").textContent = `Couldn't load the scorecard at ${clock()}: ${e.message}`;
    }
  }
  setup.boxes("mrKind", "mrHorizon");
  $("mrKind").onchange = $("mrHorizon").onchange = load;
  $("mrSaved").onclick = async e => {
    const {symbol, start} = e.target.dataset;
    if (!symbol) return;
    e.target.disabled = true;
    try {
      await api("/api/models/saved/remove", {symbol, start, ...chosen()});
    } catch (err) {
      $("mrSavedMsg").textContent = err.message;
    }
    load();
  };

  keepFresh($("mrSaved").closest("section"), 30, () => { if (!job) return load(); });

  // ---- tests, with the lab's own runs: one stock and a few models at a time
  let job = null;
  const wait = ms => new Promise(done => setTimeout(done, ms));
  async function runOne(mine, ask, show) {
    const run = await api("/api/forecast/runs", ask);
    mine.run = run.id;
    while (true) {
      if (job !== mine) return api(`/api/forecast/runs/${run.id}`, null, "DELETE").catch(() => {});
      const now = await api(`/api/forecast/runs/${run.id}`);
      if (now.error) throw new Error(now.error);
      if (now.result) return Object.entries(now.result.errors).map(([name, why]) => `${name} was left out for ${ask.symbol}: ${why}`);
      show(now.progress);
      await wait(POLL_MS);
    }
  }
  function finish(message) {
    job = null;
    $("mrBar").hidden = $("mrStop").hidden = true;
    $("mrRun").querySelector("button").disabled = false;
    $("mrMsg").textContent = message;
  }
  $("mrStop").onclick = () => {
    if (job.run) api(`/api/forecast/runs/${job.run}`, null, "DELETE").catch(() => {});
    finish("Stopped. The stocks that were done are kept.");
    load();
  };
  $("mrRun").onsubmit = async e => {
    e.preventDefault();
    const mine = job = {run: null}, {kind, horizon} = chosen(), years = Number($("mrYears").value), problems = [];
    const symbols = [...new Set($("mrStocks").value.toUpperCase().split(/[\s,]+/).filter(Boolean))];
    $("mrRun").querySelector("button").disabled = true;
    $("mrStop").hidden = $("mrBar").hidden = false;
    $("mrBar").firstChild.style.width = 0;
    $("mrMsg").textContent = "Getting past prices…";
    try {
      const offered = await api("/api/forecast/models");
      const keys = offered.models.filter(m => m.kind === kind && !m.baseline && ($("mrModels").value === "all" || m.checked)).map(m => m.key);
      const parts = Array.from({length: Math.ceil(keys.length / offered.most)}, (_, i) => keys.slice(i * offered.most, (i + 1) * offered.most));
      for (const [s, symbol] of symbols.entries()) {
        try {
          for (const [p, models] of parts.entries()) {
            const left = await runOne(mine, {symbol, kind, horizon, years, models}, progress => {
              const done = (s + (p + progress.part) / parts.length) / symbols.length;
              $("mrBar").firstChild.style.width = pct(done);
              $("mrMsg").textContent = `Testing ${progress.name || "models"} on ${symbol}, ${pct(done, 0)} of everything done. Keep this page open. You can use the other tabs meanwhile.`;
            });
            if (job !== mine) return;
            problems.push(...left);
          }
        } catch (err) {
          if (job !== mine) return;
          problems.push(`${symbol} was left out: ${err.message}`);
        }
        load();
      }
      finish(problems.length ? problems.map(p => p.replace(/\.?$/, ".")).join(" ") : `Tested ${count(symbols.length, "stock")} and saved today's forecasts.`);
    } catch (err) {
      if (job === mine) finish(err.message);
    }
  };

  // The example in the empty box is your largest holdings
  const suggest = () => {
    if (!latestPortfolio) return;
    const held = latestPortfolio.holdings.filter(h => h.currency === "USD").sort((a, b) => b.value - a.value).map(h => h.symbol);
    $("mrStocks").placeholder = "e.g. " + [...new Set([...held, ...(held.length < 3 ? ["AAPL", "KO", "JPM"] : [])])].slice(0, 5).join(", ");
  };
  const onOpen = () => { if (panel.classList.contains("open")) { suggest(); if (!job) load(); } };
  document.addEventListener("portfolio", suggest);
  addEventListener("hashchange", onOpen);
  suggest();
  onOpen();
})();
