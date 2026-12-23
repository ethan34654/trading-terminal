// Cash flow by month or year, inside the Cash and dividends section from cash.js. Uses $, accountMoney, table and latestPortfolio from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const BARS = 12;    // periods in the chart. The table has all of them
  const box = document.createElement("div");
  box.innerHTML = `
    <style>
      #flow h3{margin:0}
      #flowHead{margin:18px 0 4px;padding-top:14px;border-top:1px solid var(--line);gap:12px}
      #flowPlot{position:relative;display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);height:150px;border-bottom:1px solid var(--line);margin-top:8px}
      #flowPlot div{display:flex;flex-direction:column;justify-content:flex-end;align-items:center;outline-offset:-2px}
      #flowPlot div:hover,#flowPlot div:focus-visible{background:rgba(142,163,181,.1)}
      #flowPlot i{display:block;width:24px;max-width:70%;background:var(--up);border-radius:4px 4px 0 0}
      #flowPlot b{font-weight:600;font-size:12px;margin-bottom:2px;white-space:nowrap}
      #flowAxis{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);text-align:center;color:var(--dim);font-size:12px;margin:4px 0 0}
      #flowTip{min-height:20px;color:var(--dim)}
      #flowTable{margin-top:8px}#flowTable td{white-space:nowrap}
    </style>
    <div id="flowHead" class="row">
      <h3 id="flowTitle"></h3>
      <select id="flowBy" aria-label="Group cash flow by"><option value="7">By month</option><option value="4">By year</option></select>
    </div>
    <div id="flowChart">
      <div id="flowTip"></div>
      <div id="flowPlot"></div>
      <div id="flowAxis" aria-hidden="true"></div>
    </div>
    <div class="scroll" tabindex="0" role="region" aria-label="Cash flow table"><table id="flowTable"></table></div>`;
  box.id = "flow";
  $("cashListTitle").before(box);

  const signed = n => (n > 0 ? "+" : "") + money(n);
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
      ...p.dividends.map(d => ({...d, kind: "dividends"})),
    ], size);
    const bars = rows.slice(-BARS), most = Math.max(...bars.map(r => r.dividends));
    $("flowTitle").textContent = "Cash flow";
    $("flowChart").hidden = !most;
    const sum = bars.reduce((n, r) => n + r.dividends, 0);
    const rest = `Dividend income: ${money(sum)} in the ${bars.length === 1 ? (size === 4 ? "year" : "month") : `${bars.length} ${size === 4 ? "years" : "months"}`} shown.`;
    $("flowTip").textContent = rest;
    $("flowPlot").innerHTML = bars.map(r => `<div tabindex="0" role="img" data-tip="${name(r.key)}: ${money(r.dividends)} in dividends" aria-label="${name(r.key)}: ${money(r.dividends)} in dividends">
      ${r.dividends === most ? `<b>${money(most)}</b>` : ""}<i style="height:${most ? r.dividends / most * 120 : 0}px"></i></div>`).join("");
    $("flowAxis").innerHTML = bars.map((r, i) => `<span>${name(r.key, true)}${size === 7 && (i === 0 || r.key.endsWith("-01")) ? `<br>${r.key.slice(0, 4)}` : ""}</span>`).join("");
    $("flowPlot").onpointerover = $("flowPlot").onfocusin = e => {
      const bar = e.target.closest("[data-tip]");
      if (bar) $("flowTip").textContent = bar.dataset.tip;
    };
    $("flowPlot").onpointerleave = $("flowPlot").onfocusout = () => $("flowTip").textContent = rest;
    const cells = r => [r.added, r.removed, r.dividends, r.added + r.removed + r.dividends].map(n => `<td>${n ? signed(n) : "–"}</td>`).join("");
    const all = rows.reduce((t, r) => ({added: t.added + r.added, removed: t.removed + r.removed, dividends: t.dividends + r.dividends}), {added: 0, removed: 0, dividends: 0});
    table($("flowTable"), [size === 4 ? "Year" : "Month", "Added", "Withdrawn", "Dividends", "Net"], [
      `<tr><td><b>Total</b></td>${cells(all)}</tr>`,
      ...rows.slice().reverse().map(r => `<tr><td>${name(r.key)}</td>${cells(r)}</tr>`)]);
  }

  $("flowBy").onchange = draw;
  document.addEventListener("portfolio", draw);
  if (latestPortfolio) draw();
})();
