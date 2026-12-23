// Data quality: whether each source works, whether your stocks' data has holes, and whether two sources agree.
// Uses $, api, table, clock, openChart and goToTab from index.html. model_record.js adds its sections below these.
(() => {
  const panel = $("panel-quality");
  panel.innerHTML = `
    <style>
      #panel-quality .dim,#panel-quality small{color:var(--dim)}
      #panel-quality small{display:block;font-size:12px}
      #panel-quality td,#panel-quality th{vertical-align:top}
      .dqHead{justify-content:space-between}.dqHead h2{margin:0}
      .dqMsg{min-height:20px;margin:8px 0;color:var(--dim)}
      .dqTiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:12px 0}
      .dqTiles>div{border:1px solid var(--line);border-radius:4px;padding:10px 12px}
      .dqTiles b{display:block;font-size:20px;font-weight:600}
      .dqWide{overflow-x:auto}.dqWide table{min-width:760px}
      .dqText td:not(:first-child),.dqText th:not(:first-child){text-align:left}
      .dqState{white-space:nowrap}.dqState i{display:inline-block;width:18px;font-style:normal;font-weight:600}
      .dqState.ok i{color:var(--up)}.dqState.look i{color:var(--act)}.dqState.bad i{color:var(--down)}
      .dqPast{display:flex;gap:2px;margin-bottom:4px}
      .dqPast i{width:6px;height:16px;border-radius:2px;background:var(--up)}
      .dqPast .look{height:11px;margin-top:5px;background:var(--act)}.dqPast .bad{height:6px;margin-top:10px;background:var(--down)}
      #dqPairs td:not(:first-child){white-space:nowrap}
    </style>
    <section>
      <div class="row dqHead"><h2>Data sources</h2><button type="button" id="dqAgain" class="plain">Check again</button></div>
      <div class="dqMsg" id="dqMsg" role="status">Asking every source. This takes about 10 seconds…</div>
      <div class="dqTiles" id="dqTiles" hidden></div>
      <div class="dqWide" tabindex="0" role="region" aria-label="Data sources"><table id="dqSources" class="dqText"></table></div>
      <p class="note dim" id="dqNote"></p>
    </section>
    <section>
      <h2>Your stocks' data</h2>
      <div class="dqMsg" id="dqStocksMsg" role="status">Checking five years of prices for each stock…</div>
      <div class="dqWide" tabindex="0" role="region" aria-label="Your stocks' data"><table id="dqStocks" class="dqText"></table></div>
      <p class="note dim">Covers the stocks you hold and watch. Missing days are only counted for US stocks, because other countries have their own holidays. Company figures count what the stock details on the Trade tab show. Sales are compared for companies that file yearly reports with the SEC.</p>
    </section>
    <section>
      <h2>Do two sources agree?</h2>
      <div class="dqMsg" id="dqPairsMsg" role="status">Comparing Yahoo with official figures…</div>
      <div class="dqWide" tabindex="0" role="region" aria-label="Yahoo next to official figures"><table id="dqPairs"></table></div>
    </section>`;

  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const day = iso => new Date(iso.slice(0, 10) + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const readable = text => safe(text).replace(/\b\d{4}-\d\d-\d\d\b/g, day);    // the server writes days as 2026-12-22
  // Each state has its own sign and word, so that nobody has to go by the color
  const STATES = {ok: ["ok", "✓", "Good"], late: ["bad", "✕", "Out of date"], partial: ["look", "!", "Partly"], down: ["bad", "✕", "No answer"], look: ["look", "!", "Worth a look"], problem: ["bad", "✕", "Problem"]};
  const state = name => { const [look, sign, word] = STATES[name]; return `<span class="dqState ${look}"><i aria-hidden="true">${sign}</i>${word}</span>`; };
  const tiles = {};
  function tile(name, value, about) {
    tiles[name] = [value, about];
    $("dqTiles").hidden = false;
    $("dqTiles").innerHTML = ["Sources working", "Stocks without issues", "Figures that agree"].filter(n => tiles[n])
      .map(n => `<div><span class="dim">${n}</span><b>${tiles[n][0]}</b><small>${safe(tiles[n][1])}</small></div>`).join("");
  }

  function drawSources(r) {
    const good = r.sources.filter(s => s.status === "ok").length, not = r.sources.filter(s => s.status !== "ok").map(s => s.name);
    tile("Sources working", `${good} of ${r.sources.length}`, not.length ? `Look at ${not.join(", ")}` : "All answered with up-to-date data");
    const when = at => new Date(at * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
    // Trouble first, and otherwise in the app's own order
    const rows = [...r.sources].sort((a, b) => (a.status === "ok") - (b.status === "ok"));
    table($("dqSources"), ["Source", "Now", "Newest data", "Answered in", "Past checks", "Used in"], rows.map(s => `<tr><td>${safe(s.name)}<small>${safe(s.gives)}</small></td>
      <td>${state(s.status)}${s.note ? `<small>${readable(s.note)}</small>` : ""}</td><td>${s.newest ? day(s.newest) : `<span class="dim">Has no date</span>`}</td><td>${s.seconds.toFixed(1)} s</td>
      <td><div class="dqPast">${s.checks.map(c => `<i class="${STATES[c.status][0]}" title="${when(c.at)}: ${STATES[c.status][2]}"></i>`).join("")}</div><small>Answered ${s.answered} of ${s.count}</small></td><td>${safe(s.used)}</td></tr>`));
    $("dqMsg").textContent = `Checked ${when(r.at)}.`;
    $("dqNote").textContent = `The app checks when you open this tab, at most every 30 minutes, and keeps the results for ${r.keep_days} days. A tall green bar is a good check, a middle one was partly out of date, and a short red one failed. “Out of date” allows for how often each source normally updates, including weekends.`;
  }

  const big = n => Math.abs(n) < 0.0005 ? "match" : `up to ${(Math.abs(n) * 100).toFixed(1)}% apart`;
  function drawStocks(r) {
    const good = r.stocks.filter(s => s.status === "ok").length;
    if (r.stocks.length) tile("Stocks without issues", `${good} of ${r.stocks.length}`, good === r.stocks.length ? "Nothing odd in their prices or figures" : "The reasons are in the table below");
    table($("dqStocks"), ["Stock", "Now", "Prices", "Large one-day moves", "Company figures", "Sales against the SEC"], r.stocks.map(s => {
      const h = s.history, name = `<td><button class="link" data-show="${safe(s.symbol)}" title="Show chart">${safe(s.symbol)}</button>${s.name ? `<small>${safe(s.name)}</small>` : ""}</td>`;
      const now = `<td>${state(s.status)}${s.reasons.map(x => `<small>${readable(x)}</small>`).join("")}</td>`;
      if (!h) return `<tr>${name}${now}<td colspan="4"></td></tr>`;
      const moves = h.moves.slice(-3).reverse().map(m => `<small>${day(m.day)}: ${m.change > 0 ? "+" : "−"}${Math.abs(m.change * 100).toFixed(0)}%${m.split ? ", like a split" : ""}</small>`).join("");
      const widest = s.sales && s.sales.map(x => x.gap).sort((a, b) => Math.abs(b) - Math.abs(a))[0];
      return `<tr>${name}${now}<td>${h.count.toLocaleString("en-US")} days<small>${day(h.from)} to ${day(h.newest)}</small>${h.missing.length ? `<small>Missing: ${h.missing.slice(-3).map(day).join(", ")}${h.missing.length > 3 ? " and more" : ""}</small>` : ""}</td>
        <td>${h.moves.length || "None"}${moves}</td><td>${s.company_missing ? "Not sent" : s.figures ? `${s.figures - s.gaps.length} of ${s.figures}` : "None expected"}${s.gaps.length ? `<small>No ${safe(s.gaps.join(", "))}</small>` : ""}</td>
        <td>${s.sales ? `${s.sales.length} years ${big(widest)}` : `<span class="dim">Not compared</span>`}</td></tr>`;
    }), "You don't hold or watch any stocks yet.");
    $("dqStocksMsg").textContent = !r.stocks.length ? "" : "A large move of over 25% in a day is often real, such as after earnings. It only counts as an issue if it looks like a stock split that Yahoo didn't list." +
      (r.left_out.length ? ` Only the first ${r.stocks.length} are checked. Left out: ${r.left_out.join(", ")}.` : "");
  }

  function drawPairs(rows) {
    const good = rows.filter(r => r.status === "ok").length;
    tile("Figures that agree", `${good} of ${rows.length}`, "Yahoo next to an official source");
    const gap = (r, v) => `${v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)}${r.percent ? "%" : " points"}`;
    const n = v => v.toLocaleString("en-US", v < 10 ? {minimumFractionDigits: 3, maximumFractionDigits: 3} : {minimumFractionDigits: 2, maximumFractionDigits: 2});
    table($("dqPairs"), ["Figure", "Now", "Yahoo", "Official", "Usual gap", "Widest gap"], rows.map(r => `<tr><td>${safe(r.name)}<small>${safe(r.source)}</small><small>${safe(r.why)}</small></td><td>${state(r.status)}</td>` +
      (r.found ? `<td>${n(r.found.ours)}<small>${day(r.found.day)}</small></td><td>${n(r.found.official)}<small>${day(r.found.day)}</small></td><td>${gap(r, r.found.typical)}<small>Fine up to ${gap(r, r.fine)}</small></td><td>${gap(r, r.found.widest)}<small>${day(r.found.widest_day)}</small></td>`
        : `<td colspan="4">One of the two didn't answer</td>`) + "</tr>"));
    $("dqPairsMsg").textContent = "The same number from two places, over about the past three months.";
  }

  async function part(path, message, draw) {
    try {
      draw(await api(path));
    } catch (e) {
      message.textContent = `Couldn't check at ${clock()}: ${e.message}`;
    }
  }
  let started = false;
  async function update(fresh) {
    started = true;
    $("dqAgain").disabled = true;
    if (fresh) $("dqMsg").textContent = "Asking every source. This takes about 10 seconds…";
    // One after another, so that the checks don't slow each other's answers down
    await part(`/api/quality/sources?fresh=${fresh}`, $("dqMsg"), drawSources);
    await Promise.all([part("/api/quality/stocks", $("dqStocksMsg"), drawStocks), part("/api/quality/pairs", $("dqPairsMsg"), drawPairs)]);
    $("dqAgain").disabled = false;
  }
  $("dqAgain").onclick = () => update(true);
  $("dqStocks").onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };

  // Nothing is asked until the tab is opened
  const onOpen = () => { if (panel.classList.contains("open") && !started) update(false); };
  addEventListener("hashchange", onOpen);
  for (const name of ["traded", "watchlistchanged"]) document.addEventListener(name, () => started = false);
  onOpen();
})();
