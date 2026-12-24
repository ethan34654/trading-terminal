// The biggest drop of the account so far. metrics.js adds volatility and beta. How the money is spread out is in xray.js. Uses $, api, accountMoney, bringUp and clock from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #riskStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 32px}
      #riskStats span,#riskNote{color:var(--dim)}
      #riskStats b{display:block;font-size:20px;font-weight:600}
      #riskEarly{border-left:3px solid var(--act);padding:2px 0 2px 10px;margin:14px 0 0}
      #riskMsg{color:var(--act)}
      #riskMore{gap:6px 20px}
    </style>
    <h2>Portfolio risk</h2>
    <div id="riskBody" hidden>
      <div id="riskStats"></div>
      <p id="riskEarly"></p>
      <p class="row" id="riskMore"><button type="button" class="link" data-to="#xrayLimits">Largest companies and sectors, inside your funds too</button><button type="button" class="link" data-to="#anTabs" data-view="Drawdowns">Every drop, on a chart</button></p>
    </div>
    <div id="riskNote" class="note">Loading…</div>
    <div id="riskMsg" role="status"></div>`;
  $("perfBody").closest("section").after(section);

  // Sector names come from Yahoo, so they can't be trusted as HTML
  const pct = (n, digits = 1) => n > 0 && n < 0.5 / 10 ** (digits + 2) ? `under ${(1 / 10 ** digits).toFixed(digits)}%` : `${fixed(n * 100, digits)}%`;
  const stat = (name, value, detail) => `<div><span>${name}</span><b>${value}</b>${detail}</div>`;
  let latest = 0;    // so an older, slower reply can't replace a newer one

  function dropStat(r) {
    if (r.drop_error) return stat("Biggest drop so far", "Unavailable", safe(r.drop_error));
    if (!r.drop || !r.drop.days) return stat("Biggest drop so far", "No history yet", "");
    const w = r.drop.worst;
    if (!w) return stat("Biggest drop so far", "None yet", "No day has ended below an earlier high");
    return stat("Biggest drop so far", `${pct(w.part, 2)}${w.amount === null ? "" : ` (${money(w.amount)})`}`,
      (w.amount === null ? `From ${day(w.from.time)} to ${day(w.to.time)}, leaving out cash you added or withdrew. `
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
    $("riskStats").innerHTML = dropStat(r);
    $("riskEarly").textContent = early(r);
    $("riskEarly").hidden = !early(r);
    $("riskNote").textContent = "The biggest drop is the largest fall from a high to a later low, using the value at the end of each day and the latest prices. Cash you add or withdraw doesn't count as a rise or a drop.";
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

  $("riskMore").onclick = e => {
    const {to, view} = e.target.dataset;
    if (!to) return;
    if (view) [...$("anTabs").children].find(tab => tab.textContent === view).click();
    bringUp(document.querySelector(to).closest("section"), {behavior: "smooth"});
  };
  keepFresh($("riskMsg").closest("section"), 3, update);
  document.addEventListener("traded", update);
  document.addEventListener("cashchanged", update);
  update();
})();
