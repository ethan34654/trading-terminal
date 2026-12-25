// Cash flow by month or year, inside the Cash and dividends section from cash.js. Uses $, accountMoney, table and latestPortfolio from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const BARS = 12;    // periods in the chart. The table has all of them
  const box = document.createElement("div");
  box.innerHTML = `
    <style>
      #flow h3{margin:0}
      #flowHead{margin:18px 0 4px;padding-top:14px;border-top:1px solid var(--line);gap:12px}
      #flowPlot{position:relative;display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);height:150px;border:1px solid var(--frame);margin:12px 0 0 60px}
      #flowPlot hr{position:absolute;inset-inline:0;margin:0;border:0;border-top:1px solid var(--grid)}#flowPlot em{position:absolute;right:calc(100% + 8px);translate:0 -50%;color:var(--dim);font-size:12px;font-style:normal;white-space:nowrap}
      #flowPlot div{position:relative;border-left:1px solid var(--grid);display:flex;flex-direction:column;justify-content:flex-end;align-items:center;outline-offset:-2px}
      #flowPlot div:hover,#flowPlot div:focus-visible{background:rgba(142,163,181,.1)}
      #flowPlot i{display:block;width:24px;max-width:70%;background:var(--up);border-radius:4px 4px 0 0}
      #flowPlot b{font-weight:600;font-size:12px;margin-bottom:2px;white-space:nowrap}
      #flowAxis{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);text-align:center;color:var(--dim);font-size:12px;margin:4px 0 0 60px}
      #flowTable{margin-top:8px}#flowTable td{white-space:nowrap}
    </style>
    <div id="flowHead" class="row">
      <h3 id="flowTitle"></h3>
      <select id="flowBy" aria-label="Group cash flow by"><option value="7">By month</option><option value="4">By year</option></select>
    </div>
    <div id="flowChart">
      <div><div id="flowPlot"></div><div id="flowAxis" aria-hidden="true"></div></div>
      <div id="flowTip" class="read"></div>
    </div>
    <div class="scroll" tabindex="0" role="region" aria-label="Cash flow table"><table id="flowTable"></table></div>`;
  box.id = "flow";
  $("cashListTitle").before(box);

  const today = () => new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"});    // as 2026-12-22, like the other dates
  const name = (key, short) => key.length === 4 ? key
    : new Date(key + "-01T00:00").toLocaleDateString("en-US", {month: short ? "short" : "long", ...(!short && {year: "numeric"})});

  // Every period from the first one with a change until now, so quiet months show as zero
  function periods(changes, size) {
    const found = new Map();
    const first = changes.reduce((d, c) => c.date < d ? c.date : d, today()), last = today().slice(0, size);
    let [year, month] = first.split("-").map(Number);
    for (;;) {
      const key = size === 4 ? String(year) : `${year}-${String(month).padStart(2, "0")}`;
      if (key > last) break;
      found.set(key, {key, added: 0, removed: 0, dividends: 0});
      if (size === 4 || ++month > 12) { year++; month = 1; }
    }
    for (const {date, amount, kind} of changes) {
      const row = found.get(date.slice(0, size));
      if (row) row[kind] += amount;
    }
    return [...found.values()];
  }

  function draw() {
    const p = latestPortfolio, size = Number($("flowBy").value);
    const rows = periods([
      ...p.cash_changes.map(c => ({...c, kind: c.amount > 0 ? "added" : "removed"})),
      ...[...p.dividends, ...p.interest].map(d => ({...d, kind: "dividends"})),
    ], size);
    const bars = rows.slice(-BARS), most = Math.max(...bars.map(r => r.dividends)), {ticks, high} = roundTicks(0, most * 1.12);    // room for the number above the longest bar
    $("flowTitle").textContent = "Cash flow";
    $("flowChart").hidden = !most;
    const sum = bars.reduce((n, r) => n + r.dividends, 0);
    const rest = `Dividends and interest: ${money(sum)} in the ${bars.length === 1 ? (size === 4 ? "year" : "month") : `${bars.length} ${size === 4 ? "years" : "months"}`} shown.`;
    $("flowTip").textContent = rest;
    $("flowPlot").innerHTML = ticks.map(v => `<hr style="bottom:${v / high * 100}%"><em aria-hidden="true" style="top:${100 - v / high * 100}%">${tickMoney(v)}</em>`).join("") + bars.map(r => `<div tabindex="0" role="img" data-tip="${name(r.key)}: ${money(r.dividends)} in dividends and interest" aria-label="${name(r.key)}: ${money(r.dividends)} in dividends and interest">
      ${r.dividends === most ? `<b>${money(most)}</b>` : ""}<i style="height:${r.dividends / high * 100}%"></i></div>`).join("");
    $("flowAxis").innerHTML = bars.map((r, i) => `<span>${name(r.key, true)}${size === 7 && (i === 0 || r.key.endsWith("-01")) ? `<br>${r.key.slice(0, 4)}` : ""}</span>`).join("");
    graphs.add($("flowPlot").parentElement, () => !most ? null : {title: `Dividends and interest by ${size === 4 ? "year" : "month"}`, account: true, y: `Received, ${shownPortfolio.currency}`, x: size === 4 ? "Year" : "Month", chart: "column", plot: [1],
      columns: [[size === 4 ? "Year" : "Month", "text"], ["Dividends and interest", "money"], ["Cash added", "money"], ["Cash withdrawn", "money"]], rows: () => bars.map(r => [name(r.key), r.dividends, r.added, r.removed])});
    $("flowPlot").onpointerover = $("flowPlot").onfocusin = e => {
      const bar = e.target.closest("[data-tip]");
      if (bar) $("flowTip").textContent = bar.dataset.tip;
    };
    $("flowPlot").onpointerleave = $("flowPlot").onfocusout = () => $("flowTip").textContent = rest;
    const cells = r => [r.added, r.removed, r.dividends, r.added + r.removed + r.dividends].map(n => `<td>${n ? signed(n) : "–"}</td>`).join("");
    const all = rows.reduce((t, r) => ({added: t.added + r.added, removed: t.removed + r.removed, dividends: t.dividends + r.dividends}), {added: 0, removed: 0, dividends: 0});
    table($("flowTable"), [size === 4 ? "Year" : "Month", "Added", "Withdrawn", "Dividends and interest", "Net"], [
      `<tr><td><b>Total</b></td>${cells(all)}</tr>`,
      ...rows.slice().reverse().map(r => `<tr><td>${name(r.key)}</td>${cells(r)}</tr>`)]);
  }

  setup.boxes("flowBy");
  $("flowBy").onchange = draw;
  document.addEventListener("portfolio", draw);
  if (latestPortfolio) draw();
})();
