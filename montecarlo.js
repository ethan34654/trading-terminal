// Monte Carlo simulator of the account's future. Uses $, api, table and latestPortfolio from index.html.
(() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #mcForm{align-items:end}
      #mcForm label{display:grid;gap:4px;color:var(--dim)}
      #mcForm input{color:var(--text);width:150px}
      #mcMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #mcHead{font-size:18px;max-width:90ch}
      #mcOut p{margin:8px 0;max-width:90ch}
      #mcOut h3{font-size:14px;margin:18px 0 4px}
      #mcCase{margin-top:14px}
      #mcCharts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr));gap:0 32px}
      #mcCharts svg{display:block;width:100%;height:auto;overflow:visible}
      #mcCharts text{fill:var(--dim);font-size:12px}
      #mcCharts .grid{stroke:var(--grid)}
      #mcCharts .goal{stroke:var(--dim);stroke-width:1.5;stroke-dasharray:6 4}
      #mcCharts .goalText{fill:var(--text)}
      #mcOut summary{cursor:pointer;margin-top:8px}
      #mcNote{color:var(--dim);padding-left:18px;max-width:90ch}
    </style>
    <h2>Monte Carlo simulator</h2>
    <p>Plays out 10,000 possible futures for your account, using how the stocks you hold have really moved, one by one and together.</p>
    <form id="mcForm" class="row">
      <label>Amount you want to reach (${shownPortfolio.currency})<input id="mcTarget" type="number" min="1" step="any" required></label>
      <label>In how many years<input id="mcYears" type="number" min="1" max="30" step="1" value="10" required></label>
      <label>Added each month (${shownPortfolio.currency})<input id="mcMonthly" type="number" min="0" step="any" value="0" required></label>
      <button>Run the simulation</button>
    </form>
    <div id="mcMsg" role="status"></div>
    <div id="mcOut" hidden>
      <div id="mcHead"></div>
      <p id="mcWhy"></p>
      <table id="mcTable"></table>
      <div id="mcCase" class="row"><label for="mcPick">Show in the charts:</label><select id="mcPick"></select></div>
      <div id="mcCharts">
        <div><h3>Range of possible values over time</h3><div id="mcFan"></div><div class="read" id="mcFanRead"></div></div>
        <div><h3 id="mcBarsTitle"></h3><div id="mcBars"></div><div class="read" id="mcBarsRead"></div></div>
      </div>
      <details><summary>The values year by year</summary><div class="scroll" tabindex="0" role="region" aria-label="Values year by year"><table id="mcYearly"></table></div></details>
      <ul id="mcNote" class="note"></ul>
    </div>`;
  ($("optForm") || $("riskBody")).closest("section").after(section);

  const COLOR = "#3987e5", W = 520, H = 260, LEFT = 58, RIGHT = 12, TOP = 22, BOTTOM = 26;
  const short = n => (n < 0 ? "−" : "") + currencySign(shownPortfolio.currency) + new Intl.NumberFormat("en-US", {notation: "compact", maximumFractionDigits: Math.abs(n) >= 1e6 ? 2 : Math.abs(n) >= 1e4 ? 0 : 1}).format(Math.abs(n));
  const whole = n => accountMoney(n, 0);    // cents would look more exact than a simulation is
  const chance = n => n > 0 && n < 0.01 ? "under 1%" : n < 1 && n > 0.99 ? "over 99%" : `${Math.round(n * 100)}%`;
  const NAMES = {past: "If the past average continues", ordinary: "If returns are ordinary"};
  let result = null;
  let latest = 0;    // so an older, slower reply can't replace a newer one

  // Round steps for an axis from 0 to about max
  function ticks(max) {
    const raw = max / 4, size = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * size).find(s => s >= raw);
    return Array.from({length: Math.floor(max / step) + 1}, (_, i) => i * step);
  }
  const svg = (label, inside) => `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${label}">${inside}</svg>`;

  function drawFan(r, c) {
    const months = r.years * 12, max = Math.max(...c.bands[95], r.target <= 1.5 * Math.max(...c.bands[95]) ? r.target : 0) * 1.05;
    const x = m => LEFT + m / months * (W - LEFT - RIGHT), y = v => H - BOTTOM - v / max * (H - TOP - BOTTOM);
    const line = band => band.map((v, m) => `${m ? "L" : "M"}${x(m).toFixed(1)},${y(v).toFixed(1)}`).join("");
    const area = (low, high) => `${line(high)}${low.map((v, m) => [v, m]).reverse().map(([v, m]) => `L${x(m).toFixed(1)},${y(v).toFixed(1)}`).join("")}Z`;
    const every = Math.max(1, Math.ceil(r.years / 6));
    const years = Array.from({length: Math.floor(r.years / every) + 1}, (_, i) => i * every);
    const goal = r.target <= max ? `<line class="goal" x1="${LEFT}" x2="${W - RIGHT}" y1="${y(r.target)}" y2="${y(r.target)}"/><text class="goalText" x="${LEFT + 4}" y="${y(r.target) - 5}">Your goal, ${short(r.target)}</text>` : "";
    $("mcFan").innerHTML = svg("Range of simulated account values over time", ticks(max).map(v => `<line class="grid" x1="${LEFT}" x2="${W - RIGHT}" y1="${y(v)}" y2="${y(v)}"/><text x="${LEFT - 8}" y="${y(v) + 4}" text-anchor="end">${short(v)}</text>`).join("") +
      plotBox(LEFT, TOP, W - RIGHT, H - BOTTOM, years.map(n => x(n * 12))) + years.map(n => `<text x="${x(n * 12)}" y="${H - 8}" text-anchor="middle">${n ? n : "Now"}</text>`).join("") +
      `<path d="${area(c.bands[5], c.bands[95])}" fill="${COLOR}" opacity=".18"/><path d="${area(c.bands[25], c.bands[75])}" fill="${COLOR}" opacity=".3"/>
       ${goal}<path d="${line(c.bands[50])}" fill="none" stroke="${COLOR}" stroke-width="2" stroke-linejoin="round"/>
       <line id="mcCross" y1="${TOP}" y2="${H - BOTTOM}" stroke="var(--text)" visibility="hidden"/>`);
    const idle = "The line is the middle result. Half of the runs are in the darker band, and 90% are in the lighter one. The bottom axis is years. Point at the chart for a year's values.";
    $("mcFanRead").textContent = idle;
    const named = title => ({title, account: true, about: [["Returns", NAMES[$("mcPick").value]], ["You put in", `${whole(r.start)} now${r.monthly ? ` and ${whole(r.monthly)} a month` : ""}`], ["Your goal", whole(r.target)]], source: "Simulated by this app from prices of Yahoo Finance. Not a forecast"});
    graphs.add($("mcFan"), () => ({...named(`What your account could be worth over ${r.years} ${r.years === 1 ? "year" : "years"}`), y: `Value, ${shownPortfolio.currency}`, x: "Years from now", chart: "line", plot: [2, 3, 4, 5, 6],
      columns: [["Months from now", "number"], ["Years from now", "ratio"], ["Bad: 5% end lower", "money"], ["25% end lower", "money"], ["Middle", "money"], ["25% end higher", "money"], ["Good: 5% end higher", "money"]],
      rows: () => c.bands[50].map((_, m) => [m, m / 12, ...[5, 25, 50, 75, 95].map(q => c.bands[q][m])])}));
    graphs.add($("mcBars"), () => ({...named(`Where the simulated runs ended after ${r.years} ${r.years === 1 ? "year" : "years"}`), y: "Part of the runs, %", x: `Value at the end from, ${shownPortfolio.currency}`, chart: "column", plot: [2],
      columns: [["Ended from", "money"], ["Up to", "money"], ["Part of the runs", "yield"]], rows: () => c.bars.parts.map((p, i) => [c.bars.from + i * c.bars.width, i === c.bars.parts.length - 1 ? null : c.bars.from + (i + 1) * c.bars.width, p])}));
    const picture = $("mcFan").firstChild, cross = $("mcCross");
    picture.onpointermove = e => {
      const box = picture.getBoundingClientRect();
      const m = Math.max(0, Math.min(months, Math.round(((e.clientX - box.left) / box.width * W - LEFT) / (W - LEFT - RIGHT) * months)));
      cross.setAttribute("x1", x(m));
      cross.setAttribute("x2", x(m));
      cross.setAttribute("visibility", "visible");
      const when = m % 12 ? `${Math.floor(m / 12)} years and ${m % 12} months` : `${m / 12} years`;
      $("mcFanRead").textContent = `After ${when}: middle ${whole(c.bands[50][m])}. Half of the runs are between ${whole(c.bands[25][m])} and ${whole(c.bands[75][m])}, and 90% between ${whole(c.bands[5][m])} and ${whole(c.bands[95][m])}.`;
    };
    picture.onpointerleave = () => {
      cross.setAttribute("visibility", "hidden");
      $("mcFanRead").textContent = idle;
    };
  }

  function drawBars(r, c) {
    $("mcBarsTitle").textContent = `Where the runs ended after ${r.years} ${r.years === 1 ? "year" : "years"}`;
    const {from, width, parts} = c.bars, n = parts.length, max = Math.max(...parts) * 1.1;
    const slot = (W - LEFT - RIGHT) / n, x = v => LEFT + (v - from) / width * slot, y = p => H - BOTTOM - p / max * (H - TOP - BOTTOM);
    const even = Math.max(LEFT, Math.min(W - RIGHT, x(r.put_in)));    // left of it a run ended with less than was put in
    const column = (p, i) => {
      const left = LEFT + i * slot + 1, w = slot - 2, top = y(p), round = Math.min(4, H - BOTTOM - top, w / 2);
      return p ? `<path d="M${left},${H - BOTTOM}V${top + round}q0,${-round} ${round},${-round}h${w - 2 * round}q${round},0 ${round},${round}V${H - BOTTOM}Z"/>` : "";
    };
    const half = (id, from, to, color) => `<clipPath id="${id}"><rect x="${from}" y="0" width="${Math.max(0, to - from)}" height="${H}"/></clipPath><g fill="${color}" clip-path="url(#${id})">${parts.map(column).join("")}</g>`;
    const every = Math.ceil(n / 6);
    const labels = Array.from({length: n}, (_, i) => i).filter(i => i % every === 0 && i < n - 1);
    const at = x(r.target), inside = at >= LEFT && at <= W - RIGHT - slot, flip = at > W * 0.65;
    $("mcBars").innerHTML = svg("How many simulated runs ended at each value", ticks(max).map(p => `<line class="grid" x1="${LEFT}" x2="${W - RIGHT}" y1="${y(p)}" y2="${y(p)}"/><text x="${LEFT - 8}" y="${y(p) + 4}" text-anchor="end">${+(p * 100).toFixed(1)}%</text>`).join("") +
      plotBox(LEFT, TOP, W - RIGHT, H - BOTTOM, labels.map(i => LEFT + i * slot)) + half("mcLoss", 0, even, "var(--down)") + half("mcGain", even, W, "var(--up)") + labels.map(i => `<text x="${LEFT + i * slot}" y="${H - 8}" text-anchor="middle">${short(from + i * width)}</text>`).join("") +
      (inside ? `<line class="goal" x1="${at}" x2="${at}" y1="${TOP - 8}" y2="${H - BOTTOM}"/><text class="goalText" x="${at + (flip ? -6 : 6)}" y="${TOP - 6}" text-anchor="${flip ? "end" : "start"}">Your goal, ${short(r.target)}</text>` : "") +
      parts.map((_, i) => `<rect data-i="${i}" x="${LEFT + i * slot}" y="${TOP}" width="${slot}" height="${H - TOP - BOTTOM}" fill="transparent"/>`).join(""));
    const idle = `Each bar is the part of the runs that ended in that range. Red is less than the ${whole(r.put_in)} you put in, and green is more. The last bar holds everything above it. Point at a bar for its numbers.`;
    $("mcBarsRead").textContent = idle;
    const picture = $("mcBars").firstChild;
    picture.onpointermove = e => {
      const i = Number(e.target.dataset.i ?? -1);
      if (i < 0) return;
      const low = from + i * width;
      $("mcBarsRead").textContent = `${pct(parts[i])} of the runs: ended ${i === n - 1 ? `at ${whole(low)} or more` : `between ${whole(low)} and ${whole(low + width)}`}`;
    };
    picture.onpointerleave = () => $("mcBarsRead").textContent = idle;
  }

  function drawCase() {
    const c = result.cases[$("mcPick").value];
    drawFan(result, c);
    drawBars(result, c);
    table($("mcYearly"), ["After", "Bad (5%)", "Middle", "Good (95%)"], Array.from({length: result.years}, (_, i) => (i + 1) * 12).map(m =>
      `<tr><td>${m / 12} ${m === 12 ? "year" : "years"}</td><td>${whole(c.bands[5][m])}</td><td>${whole(c.bands[50][m])}</td><td>${whole(c.bands[95][m])}</td></tr>`));
  }
  $("mcPick").onchange = drawCase;

  function draw(r) {
    result = r;
    const {past, ordinary} = r.cases, both = [past, ordinary];
    $("mcHead").textContent = `Chance of having ${whole(r.target)} after ${r.years} ${r.years === 1 ? "year" : "years"}: ${chance(past.reach)} if ${r.others ? "your positions" : "your stocks"} keep their past average, or ${chance(ordinary.reach)} if their returns are ordinary.`;
    $("mcWhy").textContent = `Your account would have averaged ${pct(past.average)} a year since ${day(r.from)}. ` + (past.average > ordinary.average
      ? "Stocks picked after they did well rarely keep that up, so trust the ordinary column more."
      : "A few years say little about the average to come, so look at both columns.");
    const row = (name, value) => `<tr><td>${name}</td>${both.map(c => `<td>${value(c)}</td>`).join("")}</tr>`;
    const loss = c => c.bad_loss > 0 ? `Lose ${whole(c.bad_loss)} or more` : `Make ${whole(-c.bad_loss)} or less`;
    table($("mcTable"), ["", NAMES.past, NAMES.ordinary], [
      row("Average return a year", c => pct(c.average)),
      row(`Chance of reaching ${whole(r.target)}`, c => `<b>${chance(c.reach)}</b>`),
      row("Middle result", c => whole(c.end[50])),
      row("90% of the runs end between", c => `${whole(c.end[5])} and ${whole(c.end[95])}`),
      row("Chance of ending with less than you put in", c => chance(c.lose)),
      row("The worst 1 run in 20", loss),
      row("Biggest drop along the way, typical run", c => pct(c.drop.typical)),
      row("Biggest drop along the way, worst 1 run in 20", c => `${pct(c.drop.bad)} or more`)
    ]);
    const picked = $("mcPick").value || "ordinary";
    $("mcPick").innerHTML = Object.entries(NAMES).map(([id, name]) => `<option value="${id}">${name}</option>`).join("");
    $("mcPick").value = picked;
    const missing = Object.entries(r.left_out).map(([s, why]) => `${s}, because ${why}`).join("; ");
    $("mcNote").innerHTML = [
      `<b>Each simulated month</b> is 21 trading days in a row, picked at random from ${day(r.from)} to ${day(r.to)}. All your stocks take the same days, so their real swings and correlations are kept.` +
        (r.limited_by ? ` It can't go back further, because ${r.limited_by} has no earlier prices.` : "") + " Something worse than anything in that period can still happen.",
      `<b>Ordinary returns</b> are a safe rate of ${pct(r.risk_free)}, ${r.risk_free_day ? "the 10-year US Treasury yield" : "a stand-in because today's Treasury yield wasn't available"}, plus ${pct(r.premium)} a year times your stocks' beta of ${r.beta.toFixed(2)}. Both are assumptions, not forecasts.`,
      `<b>Your mix stays as it is today</b>, with ${pct(r.in_stocks)} in stocks${r.others ? `, your ${r.others.kinds.join(", ")}` : ""} and the rest in cash that earns nothing. Money you add is split the same way.`,
      ...(r.others ? [...r.others.notes.map(safe), "For ordinary returns, a bond earns its yield, money in other currencies earns nothing, and a short position loses what its stock is expected to make."] : []),
      `${r.monthly ? `You put in ${whole(r.put_in)} in total: ${whole(r.start)} now and ${whole(r.monthly)} at the end of each month` : `You start with ${whole(r.start)} and add nothing`}. Taxes, costs and inflation are left out, so the same amount will buy less by then.`,
      ...(missing ? [`Left out: ${missing}. Its money is counted as if it were spread over your other stocks.`] : [])
    ].map(text => `<li>${text}</li>`).join("");
    $("mcOut").hidden = false;
    drawCase();
  }

  // Suggests a goal of about one and a half times the account, until the user types one
  const suggest = () => { if (!$("mcTarget").value && latestPortfolio?.total > 0) $("mcTarget").value = Number((latestPortfolio.total * 1.5).toPrecision(2)); };
  document.addEventListener("portfolio", suggest);
  suggest();

  const ask = () => api("/api/montecarlo", {target: Number($("mcTarget").value), years: Number($("mcYears").value), monthly: Number($("mcMonthly").value)});
  let shownFor = null;    // the numbers in the boxes that the result is for
  const typed = () => ["mcTarget", "mcYears", "mcMonthly"].map(id => $(id).value).join();
  keepFresh($("mcOut"), 60, async () => {
    const id = latest;
    if (typed() !== shownFor) return;    // you are about to ask for something else
    const r = await ask();
    return id === latest && typed() === shownFor && (() => draw(r));
  }, $("mcMsg"));

  $("mcForm").onsubmit = async e => {
    e.preventDefault();
    const id = ++latest;
    const button = $("mcForm").querySelector("button");
    button.disabled = true;
    $("mcMsg").textContent = "Simulating… The first run of the day downloads up to 10 years of prices.";
    try {
      const wanted = typed(), r = await ask();
      if (id !== latest) return;
      shownFor = wanted;
      draw(r);
      $("mcMsg").textContent = "";
    } catch (error) {
      if (id === latest) $("mcMsg").textContent = error.message;
    } finally {
      if (id === latest) button.disabled = false;
    }
  };
  addClear($("mcForm").querySelector("button"), $("mcOut"), $("mcMsg"), () => {
    latest++;
    $("mcForm").querySelector("button").disabled = false;
    $("mcOut").hidden = true;
    $("mcMsg").textContent = "";
  });
})();
