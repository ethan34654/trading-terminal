// Dividend reinvestment, inside the Cash and dividends section from cash.js. Uses $, api, accountMoney, table and latestPortfolio from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const box = document.createElement("div");
  box.innerHTML = `
    <style>
      #dripSwitch{display:flex;gap:8px;align-items:center;font-weight:600;width:fit-content;cursor:pointer}
      #dripSwitch input{width:18px;height:18px;margin:0;accent-color:var(--act)}
      #drip{margin:16px 0;padding:14px 0 2px;border:solid var(--line);border-width:1px 0}
      #drip h3{font-size:14px;margin:0 0 8px}
      #dripMsg{color:var(--act)}
      #dripNote{color:var(--dim);margin:8px 0;max-width:90ch}
      #dripTables:not([hidden]){display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));gap:8px 48px;align-items:start}
      #dripWaiting,#dripBought{margin-top:8px}
    </style>
    <h3>Dividend reinvestment</h3>
    <label id="dripSwitch"><input type="checkbox" id="dripOn" disabled> Reinvest my dividends</label>
    <p id="dripNote"></p>
    <div id="dripMsg" role="status"></div>
    <div id="dripTables" hidden>
      <table id="dripWaiting"></table>
      <table id="dripBought"></table>
    </div>`;
  box.id = "drip";
  $("cashBody").before(box);

  let request = 0;    // so an older, slower reply can't replace a newer one

  function draw(r) {
    $("dripOn").checked = r.on;
    $("dripOn").disabled = false;
    $("dripNote").textContent = r.on
      ? "Each stock's dividends are saved up until they cover a whole share, then the app buys it at the latest price. Until then the money stays in your cash. If you spend it on something else, the purchase waits until you have enough cash."
      : "Turn this on to put new dividends back into the stock that paid them. Dividends you already have stay in cash.";
    $("dripMsg").textContent = r.problem ? `Couldn't check for dividends to reinvest: ${r.problem}` : "";
    const held = Object.fromEntries((latestPortfolio?.holdings || []).map(h => [h.symbol, h]));
    const waiting = Object.entries(r.waiting).filter(([s]) => held[s]);
    $("dripWaiting").hidden = !r.on;
    table($("dripWaiting"), ["Stock", "Dividends saved up", "Price of a share"],
      waiting.map(([s, amount]) => `<tr><td>${s}</td><td>${money(amount)}</td><td>${money(held[s].price)}</td></tr>`),
      "No dividends waiting. The next one a stock pays will show up here.");
    $("dripBought").hidden = !r.bought.length;
    table($("dripBought"), ["Bought with dividends", "Stock", "Shares", "Price"],
      r.bought.map(b => `<tr><td>${day(b.date)}</td><td>${b.symbol}</td><td>${b.qty}</td><td>${money(b.price)}</td></tr>`));
    $("dripTables").hidden = !r.on && !r.bought.length;
  }

  async function load(body) {
    const id = ++request;
    try {
      const r = await api("/api/reinvest", body, body ? "PUT" : "GET");
      if (id === request) draw(r);
    } catch (e) {
      if (id !== request) return;
      if (body) $("dripOn").checked = !body.on;
      $("dripMsg").textContent = e.message;
    }
  }

  $("dripOn").onchange = () => load({on: $("dripOn").checked});
  document.addEventListener("portfolio", () => load());
  if (latestPortfolio) load();
})();
