// The account next to indices and funds from the benchmark library, in percent or money. It is the second view of the section in performance.js. Uses $, api, table, tone and clock from index.html.
(() => {
  const ACCOUNT = "#c98500";
  const LOOKS = LINE_LOOKS;    // one for each benchmark at once
  const benchmarks = document.createElement("div");
  benchmarks.innerHTML = `
    <style>
      #benchHead{font-size:18px;margin:0 0 8px}
      #benchChart{height:320px;margin:8px 0}
      #benchNote,#benchTable .dim,#libraryTable .dim,#libraryNote{color:var(--dim)}
      #benchTable .dim,#libraryTable .dim{display:block}
      .benchAt{white-space:nowrap}
      .benchAt i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
      .benchAt i.dashed{height:0;border-top:3px dashed}
      .read .benchAt+.benchAt{margin-left:14px}
      .bubble .benchAt{display:flex;align-items:center;margin:2px 0!important}
      .bubble .benchAt b{margin-left:auto;padding-left:16px;font-weight:600}
      #benchMsg{color:var(--act)}
      #benchNote{max-width:90ch;margin-top:8px}
      #benchUnit{margin-top:12px}
      #benchPicks{margin-top:12px}
      #benchPicks span{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--line);border-radius:4px;padding:2px 2px 2px 10px}
      #benchPicks span button{background:none;color:var(--dim);padding:2px 8px;font-size:12px;line-height:20px}
      #benchPicks form{display:flex;gap:8px}
      #benchPicks input{width:130px}
      #benchLibrary{margin-top:12px}
      #libraryTable td:first-child{max-width:340px}
      #libraryTable tr.group th{text-align:left;color:var(--text);font-weight:600;padding-top:14px}
      #libraryTable label{display:flex;gap:8px;align-items:baseline;cursor:pointer}
    </style>
    <div id="benchBody" hidden>
      <p id="benchHead"></p>
      <div class="scroll" tabindex="0" role="region" aria-label="Your account and the benchmarks" style="max-height:none"><table id="benchTable"></table></div>
      <div id="benchUnit" class="picks" role="group" aria-label="What the graph counts"><button type="button" data-unit="percent">Percent</button><button type="button" data-unit="money">Money (${shownPortfolio.currency})</button></div>
      <div id="benchKey" class="key"></div>
      <div id="benchChart"></div>
      <div id="benchDay" class="read"></div>
    </div>
    <div id="benchNote" class="note">Loading…</div>
    <div id="benchPicks" class="row" hidden>
      <div id="benchPicked" class="row"></div>
      <select id="benchAdd" aria-label="Add a benchmark"></select>
      <form id="benchOther"><input data-ticker aria-label="Company or ticker of another stock or fund to compare with" required><button class="plain">Add</button></form>
    </div>
    <div id="benchMsg" role="status"></div>
    <details id="benchLibrary"><summary>Benchmark library: past returns of every index and fund</summary>
      <p id="libraryNote" role="status">Loading…</p>
      <div class="scroll" tabindex="0" role="region" aria-label="Benchmark library" style="max-height:560px"><table id="libraryTable"></table></div>
    </details>`;
  $("vs-all").append(benchmarks);

  const percent = (n, digits = 2) => signedPct(n, digits);
  const two = n => n === null ? "–" : fixed(Math.abs(n) < 0.005 ? 0 : n, 2);
  const list = (names, word) => names.length > 1 ? `${names.slice(0, -1).join(", ")} ${word} ${names.at(-1)}` : names[0];

  // ---------------------------------------------------------------- funds
  let chart, accountLine, fundLines, shown = null;
  const looks = new Map();    // {name: its place in LOOKS}, so a benchmark keeps its color when you add or drop another
  let inMoney = false;    // whether the graph shows what each is worth instead of its return
  try { inMoney = localStorage.getItem("benchUnit") === "money"; } catch { /* starts with percent */ }
  const range = timeRanges.make("performance", $("benchChart"), {all: "Since your first trade", few: "Shorter ranges appear as your history grows.", draw: () => updateFunds()});    // the same range as the graph with the S&P 500, which is the other view of this section
  let latest = 0;    // so an older, slower reply can't replace a newer one

  function makeChart() {
    chart = newChart($("benchChart"), {label: "Your account and the benchmarks you picked", axis: n => inMoney ? accountMoney(n, 0) : `${n > 0 ? "+" : ""}${fixed(n, 1)}%`});
    const line = (color, lineWidth, dashed) => chart.addLineSeries({color, lineWidth, lineStyle: dashed ? 2 : 0, priceLineVisible: false});
    fundLines = LOOKS.map(({color, dashed}) => line(color, 2, dashed));
    accountLine = line(ACCOUNT, 3);    // last, so it is on top
    chart.subscribeCrosshairMove(e => showDay(shown ? shown.times.indexOf(e.time) : -1));
  }

  function showDay(i) {
    $("benchDay").innerHTML = i < 0 ? "Point at the chart to see a day's numbers."
      : `${day(shown.times[i])}: ` + Object.entries(shown.lines).sort((a, b) => b[1][i] - a[1][i]).map(([name, line]) => `<span class="benchAt">${named(name)} <b>${accountMoney(shown.worth[name][i])} (${percent(line[i] - 1)})</b></span>`).join("");
  }

  function chooseLooks(funds) {
    for (const name of looks.keys()) if (!funds.includes(name)) looks.delete(name);
    for (const name of funds) if (!looks.has(name)) looks.set(name, LOOKS.findIndex((_, i) => ![...looks.values()].includes(i)));
  }
  // A name with the line it has in the chart
  function named(name) {
    const {color, css = color, dashed} = name === "account" ? {color: ACCOUNT} : LOOKS[looks.get(name)];
    return `<i ${dashed ? `class="dashed" style="border-color:${css}"` : `style="background:${css}"`}></i>${name === "account" ? "Your account" : safe(name)}`;
  }

  function drawChart() {
    if (!chart) makeChart();
    for (const b of $("benchUnit").children) b.setAttribute("aria-pressed", (b.dataset.unit === "money") === inMoney);
    const points = name => name ? shown.times.map((time, i) => ({time, value: inMoney ? shown.worth[name][i] : (shown.lines[name][i] - 1) * 100})) : [];
    accountLine.setData(points("account"));
    fundLines.forEach((line, i) => line.setData(points([...looks.keys()].find(name => looks.get(name) === i))));
    // Four labels at most next to the axis, because more would cover each other. The table has every return
    fundLines.forEach(line => line.applyOptions({lastValueVisible: looks.size <= 3}));
    $("benchKey").innerHTML = Object.keys(shown.lines).map(name => `<span>${named(name)}</span>`).join("");
    chart.timeScale().fitContent();
    showDay(-1);
    graphs.add($("benchChart"), () => graphs.lines({title: (inMoney ? "Your account and the same money in each benchmark" : "Your account and the benchmarks you picked") + (range.past && `, ${range.past}`), account: true, source: "Yahoo Finance",
      y: inMoney ? `Value, ${shownPortfolio.currency}` : `Return since ${range.used === "all" ? "your first trade" : day(shown.times[0])}, %`, kind: inMoney ? "money" : "yield"},
      Object.entries(shown.lines).map(([name, line]) => ({name: name === "account" ? "Your account" : name, points: graphs.zip(shown.times, inMoney ? shown.worth[name] : line.map(v => v - 1))}))));
  }
  $("benchUnit").onclick = e => {
    if (!e.target.dataset.unit) return;
    inMoney = e.target.dataset.unit === "money";
    try { localStorage.setItem("benchUnit", e.target.dataset.unit); } catch { /* it lasts until the page is closed */ }
    drawChart();
  };

  function drawFunds(r) {
    drawPicks(r);
    range.offer(r.ranges, r.range);
    $("benchBody").hidden = !r.days;
    if (!r.days) {
      $("benchNote").textContent = "Nothing to compare yet. This starts the trading day after your first trade.";
      return;
    }
    shown = r;
    const funds = Object.keys(r.rows).filter(name => name !== "account"), own = r.rows.account.return;
    const beaten = funds.filter(name => own > r.rows[name].return);
    $("benchHead").textContent = !funds.length ? `Your account returned ${percent(own)}${range.over}.`
      : `Your account returned ${percent(own)}${range.over}, ` + (beaten.length === funds.length ? `more than ${list(funds, "and")}.`
        : beaten.length ? `more than ${list(beaten, "and")} but not ${list(funds.filter(f => !beaten.includes(f)), "or")}.` : `less than ${list(funds, "and")}.`);
    const enough = r.days >= r.min_days;
    const row = (name, title, about) => {
      const m = r.rows[name];
      const cents = n => Math.round(n * 100) / 100, gap = cents(r.rows.account.earned) - cents(m.earned);    // so it matches the two amounts as shown
      return `<tr><td>${title}<span class="dim">${about}</span></td><td>${accountMoney(m.worth)}</td><td class="${tone(cents(m.earned))}">${signed(m.earned)}</td><td class="${tone(m.return)}">${percent(m.return)}</td>
        <td>${name === "account" ? "" : `<span class="${tone(cents(gap))}">${signed(gap)}</span><span class="dim">${percent(own - m.return)}</span>`}</td><td>${percent(m.worst_drop)}</td>` +
        (enough ? `<td>${(m.volatility * 100).toFixed(1)}%</td><td>${two(m.sharpe)}</td><td>${two(m.sortino)}</td><td>${two(m.beta)}</td>` : "") + "</tr>";
    };
    table($("benchTable"), ["", "Same money there", "Earned", "Return", "You against it", "Biggest drop", ...(enough ? ["Volatility", "Sharpe", "Sortino", "Beta"] : [])],
      [row("account", "Your account", "Cash included"), ...funds.map(name => row(name, safe(name), safe(r.about[name])))]);
    chooseLooks(funds);
    drawChart();
    $("benchNote").textContent = `${r.days} trading ${r.days === 1 ? "day" : "days"} since ${day(r.times[0])}, ${r.range === "all" ? "the last close before your first trade" : "where this range starts. The table counts from there too"}. ` +
      (enough ? `The ratios use a safe rate of ${(r.risk_free * 100).toFixed(2)}%, ${r.risk_free_day ? `the average ${r.risk_free_name} over that time` : "a stand-in because the interest rates weren't available"}. Under a few years chance can move them a lot. Beta is against SPY. `
        : `Volatility, Sharpe, Sortino and beta of your own results need ${r.range === "all" ? "" : "a range of "}at least ${r.min_days} trading days, because fewer say almost nothing. ${r.range === "all" ? "Until then" : "Meanwhile"}, Portfolio risk shows them for the stocks you hold today. `) +
      `Each benchmark's amounts are what your money would have become there, put in and taken out on the same days as yours. ` +
      "Dividends count on every side, unless a line says otherwise. Cash you add or withdraw doesn't count as a return, so this can differ a little from the percentage above, " +
      `which is your profit ${r.range === "all" ? "" : "since your first trade "}as part of the money you put in.` +
      (shownPortfolio.currency === "USD" ? "" : ` Everything is counted in ${shownPortfolio.currency}, at each day's exchange rate.`) +
      (r.missing.length ? ` Yahoo had no usable prices for ${r.missing.join(", ")}.` : "");
  }

  // ---------------------------------------------------------------- picking them
  let picked = [], most = 0;

  function drawPicks(r) {
    ({picked, most} = r);
    $("benchPicks").hidden = false;
    $("benchPicked").innerHTML = picked.map(n => `<span title="${safe(r.about[n])}">${safe(n)}${picked.length > 1 ? `<button type="button" data-drop="${safe(n)}" aria-label="Stop comparing with ${safe(n)}">✕</button>` : "&nbsp;&nbsp;"}</span>`).join("");
    $("benchAdd").innerHTML = `<option value="">Add from the library</option>` + Object.entries(r.library).map(([group, funds]) =>
      `<optgroup label="${safe(group)}">${Object.entries(funds).map(([n, about]) => `<option value="${safe(n)}" ${picked.includes(n) ? "disabled" : ""}>${safe(n)}: ${safe(about)}</option>`).join("")}</optgroup>`).join("");
    $("benchAdd").disabled = $("benchOther").querySelector("button").disabled = picked.length >= most;
    $("libraryTable").querySelectorAll("input").forEach(markPicked);
  }

  function markPicked(box) {
    box.checked = picked.includes(box.value);
    box.disabled = box.checked ? picked.length === 1 : picked.length >= most;
  }

  // One change after the other, each made to the list that the one before it left behind. change: a function from the old list to the new one
  let saving = Promise.resolve();
  function pick(change) {
    const mine = saving.then(() => save(change));
    saving = mine;
    return mine;
  }
  async function save(change) {
    $("benchMsg").textContent = "Loading…";
    try {
      ({names: picked} = await api("/api/benchmarks", {names: change(picked)}, "PUT"));
      updateFunds();
      return true;
    } catch (e) {
      $("benchMsg").textContent = e.message;
      $("libraryTable").querySelectorAll("input").forEach(markPicked);
    }
  }
  $("benchPicked").onclick = e => { if (e.target.dataset.drop) { const gone = e.target.dataset.drop; pick(old => old.filter(n => n !== gone)); } };
  $("benchAdd").onchange = () => { const name = $("benchAdd").value; if (name) pick(old => [...old, name]); };
  $("benchOther").onsubmit = async e => {
    e.preventDefault();
    const box = $("benchOther").querySelector("input");
    const name = box.value; if (await pick(old => [...old, name]) && box.value === name) box.value = "";
  };

  // ---------------------------------------------------------------- the whole library
  let libraryLoaded = false;
  $("benchLibrary").ontoggle = async () => {
    if (!$("benchLibrary").open || libraryLoaded) return;
    $("libraryNote").textContent = "Loading up to 10 years of prices…";
    try {
      const r = await api("/api/benchmarks/library");
      libraryLoaded = true;
      const cell = (n, digits = 1) => n === null ? "<td>–</td>" : `<td class="${tone(n)}">${percent(n, digits)}</td>`;
      const head = ["Compare with", "1 month", "This year", "1 year", "5 years, per year", "10 years, per year", "Biggest drop", "Volatility"];
      table($("libraryTable"), head, Object.entries(r.groups).flatMap(([group, funds]) => [`<tr class="group"><th colspan="${head.length}">${safe(group)}</th></tr>`,
        ...Object.entries(funds).map(([n, x]) => `<tr><td><label><input type="checkbox" value="${safe(n)}"><span>${safe(n)}<span class="dim">${safe(x.about)}</span></span></label></td>
          ${cell(x.month)}${cell(x.this_year)}${cell(x.year)}${cell(x.five)}${cell(x.ten)}<td>${percent(x.worst_drop, 0)}</td><td>${x.volatility === null ? "–" : (x.volatility * 100).toFixed(0) + "%"}</td></tr>`)]));
      $("libraryTable").querySelectorAll("input").forEach(markPicked);
      $("libraryNote").textContent = `Up to ${day(r.to)}, counted in ${r.currency} at each day's exchange rate, so the same fund shows other returns in a portfolio with another currency. The biggest drop is over the past 10 years, or since the fund started, and volatility over the past year. A dash means that it is too new. Past returns say little about future ones. Prices come from Yahoo.` +
        (r.missing.length ? ` Yahoo had no prices for ${list(r.missing, "and")}.` : "");
    } catch (e) {
      $("libraryNote").textContent = `Couldn't load the library: ${sentence(e.message)} Close this and open it again to retry.`;
    }
  };
  keepFresh($("benchLibrary"), 180, async () => {
    if (!libraryLoaded) return;
    libraryLoaded = false;
    await $("benchLibrary").ontoggle();
  });
  $("libraryTable").onchange = e => { const {value, checked} = e.target; pick(old => checked ? [...old, value] : old.filter(n => n !== value)); };

  async function updateFunds() {
    const id = ++latest;
    try {
      const r = await api(`/api/benchmarks?period=${range.wanted}`);
      if (id !== latest) return;
      drawFunds(r);
      $("benchMsg").textContent = "";
    } catch (e) {
      if (id !== latest) return;
      if ($("benchNote").textContent === "Loading…") $("benchNote").textContent = "";
      $("benchMsg").textContent = `Couldn't update the comparison at ${clock()}: ${e.message}`;
    }
  }

  keepFresh(benchmarks, 3, updateFunds);
  document.addEventListener("traded", updateFunds);
  document.addEventListener("cashchanged", updateFunds);
  updateFunds();
})();
