// How the account is spread out and its biggest drop. Uses $, api, money and clock from index.html.
(() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #riskStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 32px}
      #riskStats span,#riskNote,#riskParts .dim{color:var(--dim)}
      #riskStats b{display:block;font-size:20px;font-weight:600}
      #riskEarly{border-left:3px solid var(--act);padding:2px 0 2px 10px;margin:14px 0 0}
      #riskParts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,400px),1fr));gap:16px 32px;margin:16px 0 8px}
      #riskParts h3{font-size:14px;margin:0 0 4px}
      #riskParts td{vertical-align:top}
      #riskParts td:first-child{width:100%}
      #riskParts td:not(:first-child),#riskParts th{white-space:nowrap}
      #riskParts .bar{height:8px;margin-top:5px;background:var(--line)}
      #riskParts .bar i{display:block;height:100%;background:#c98500;border-radius:0 4px 4px 0}
      #riskParts .cash i{background:var(--dim)}
      #riskMsg{color:var(--act)}
    </style>
    <h2>Portfolio risk</h2>
    <div id="riskBody" hidden>
      <div id="riskStats"></div>
      <p id="riskEarly"></p>
      <div id="riskParts">
        <div><h3>By stock</h3><div class="scroll" tabindex="0" role="region" aria-label="Account by stock"><table id="riskStocks"></table></div></div>
        <div><h3>By sector</h3><div class="scroll" tabindex="0" role="region" aria-label="Account by sector"><table id="riskSectors"></table></div></div>
      </div>
    </div>
    <div id="riskNote">Loading…</div>
    <div id="riskMsg" role="status"></div>`;
  $("perfBody").closest("section").after(section);

  // Sector names come from Yahoo, so they can't be trusted as HTML
  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const pct = (n, digits = 1) => n > 0 && n < 0.5 / 10 ** (digits + 2) ? `under ${(1 / 10 ** digits).toFixed(digits)}%` : `${(n * 100).toFixed(digits)}%`;
  const stat = (name, value, detail) => `<div><span>${name}</span><b>${value}</b>${detail}</div>`;
  let latest = 0;    // so an older, slower reply can't replace a newer one

  function parts(el, title, rows, cash) {
    const row = (p, kind) => `<tr><td>${safe(p.name)}${p.symbols ? ` <span class="dim">${p.symbols.join(", ")}</span>` : ""}
      <div class="bar ${kind}"><i style="width:${p.weight * 100}%"></i></div></td><td>${money(p.value)}</td><td>${pct(p.weight)}</td></tr>`;
    el.innerHTML = `<tr><th>${title}</th><th>Value</th><th>Of account</th></tr>` +
      rows.map(p => row(p, "")).join("") + row({name: "Cash", ...cash}, "cash");
  }

  function dropStat(r) {
    if (r.drop_error) return stat("Biggest drop so far", "Unavailable", safe(r.drop_error));
    if (!r.drop || !r.drop.days) return stat("Biggest drop so far", "No history yet", "");
    const w = r.drop.worst;
    if (!w) return stat("Biggest drop so far", "None yet", "No day has ended below an earlier high");
    return stat("Biggest drop so far", `${pct(w.part, 2)}${w.amount === null ? "" : ` (${money(w.amount)})`}`,
      (w.amount === null ? `From ${day(w.from.time)} to ${day(w.to.time)}, leaving out cash you added or removed. `
        : `From ${money(w.from.value)} on ${day(w.from.time)} to ${money(w.to.value)} on ${day(w.to.time)}. `) +
      (r.drop.below_high >= 0.00005 ? `Now ${pct(r.drop.below_high, 2)} below its high.` : "Now back at its high."));
  }

  function early(r) {
    if (r.drop_error) return "";
    if (!r.first_trade) return "You haven't traded yet, so your account is all cash and there is no drop to measure.";
    const {days} = r.drop;
    const first = `Your first trade was on ${day(r.first_trade)}, so there is`;
    if (days < 1) return `${first} no history yet. The biggest drop needs market prices from at least one trading day.`;
    if (days === 1) return `${first} only one trading day of history. The biggest drop says almost nothing yet about how far your account could fall.`;
    if (days < 20) return `${first} only ${days} trading days of history. The biggest drop is likely to grow, and it's too early to judge your risk by it.`;
    return "";
  }

  function draw(r) {
    const [stock] = r.stocks, sector = r.sectors.find(s => !["Funds", "Unknown sector"].includes(s.name));
    $("riskStats").innerHTML =
      stat("Largest stock", stock ? `${stock.name}, ${pct(stock.weight)}` : "None", stock ? money(stock.value) : "You don't own any stocks") +
      stat("Largest sector", sector ? `${safe(sector.name)}, ${pct(sector.weight)}` : "None", sector ? money(sector.value) : stock ? "No stock with a known sector" : "You don't own any stocks") +
      stat("Cash", pct(r.cash.weight), money(r.cash.value)) + dropStat(r);
    $("riskEarly").textContent = early(r);
    $("riskEarly").hidden = !early(r);
    parts($("riskStocks"), "Stock", r.stocks, r.cash);
    parts($("riskSectors"), "Sector", r.sectors, r.cash);
    const funds = r.sectors.some(s => s.name === "Funds") ? " A fund can hold many sectors, so funds have their own row." : "";
    const unknown = r.no_sector.length ? ` Yahoo didn't give a sector for ${r.no_sector.join(", ")}. The app asks again after 15 minutes.` : "";
    $("riskNote").textContent = `Percentages are of your whole account, ${money(r.total)}. The biggest drop is the largest fall from a high to a later low, using the value at the end of each day and the latest prices. Cash you add or remove doesn't count as a rise or a drop.${funds}${unknown}`;
    $("riskBody").hidden = false;
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/risk");
      if (id !== latest) return;
      draw(r);
      $("riskMsg").textContent = "";
    } catch (e) {
      if (id !== latest) return;
      if ($("riskNote").textContent === "Loading…") $("riskNote").textContent = "";
      $("riskMsg").textContent = `Couldn't update your portfolio risk at ${clock()}: ${e.message}`;
    }
  }

  document.addEventListener("autorefresh", update);
  document.addEventListener("traded", update);
  document.addEventListener("cashchanged", update);
  update();
})();
