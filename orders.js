// Limit and stop orders. Uses $, api, money, table, clock, current and refresh from index.html.
(() => {
  const POLL_MS = 20 * 1000;    // only asks the app, not Yahoo
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #ordersIntro,#ordersState,#ordersHint{color:var(--dim)}
      #ordersIntro{margin:0 0 10px;max-width:90ch}
      #orderForm label{display:flex;align-items:center;gap:6px}
      #orderForm input{width:110px}
      #ordersHint{margin:8px 0 0;min-height:20px}
      #ordersMsg{min-height:20px;margin:4px 0 8px;color:var(--act)}
      #ordersState.bad{color:var(--down)}
      #orders td:last-child,#ordersClosed th:last-child,#ordersClosed td:last-child{text-align:right}
      #orders .note{color:var(--dim);font-size:12px}
      #ordersOld{margin-top:12px}
      #ordersOld summary{cursor:pointer}
      #ordersOld .scroll{margin-top:8px}
    </style>
    <h2>Limit and stop orders</h2>
    <p id="ordersIntro">Buy or sell by itself at a price you set, with paper money. <strong>This only works while the app is running</strong> and your computer is awake. This page can be closed. Prices come from Yahoo and can be delayed, so a fill can show up here some minutes after it happened.</p>
    <form id="orderForm" class="row">
      <label>Stock <input id="orderSymbol" required maxlength="10"></label>
      <select id="orderType" aria-label="Order type">
        <option value="buy limit">Buy if it falls to (limit)</option>
        <option value="sell limit">Sell if it rises to (limit)</option>
        <option value="sell stop">Sell if it falls to (stop)</option>
        <option value="buy stop">Buy if it rises to (stop)</option>
      </select>
      <label>Price $ <input id="orderPrice" type="number" min="0.01" step="0.01" required></label>
      <label>Shares <input id="orderQty" type="number" min="1" step="1" value="1" required></label>
      <button>Place order</button>
    </form>
    <p id="ordersHint"></p>
    <div id="ordersMsg" role="status"></div>
    <table id="orders"></table>
    <p id="ordersState" role="status"></p>
    <details id="ordersOld" hidden><summary>Filled and cancelled orders (last 20)</summary>
      <div class="scroll" tabindex="0" role="region" aria-label="Filled and cancelled orders"><table id="ordersClosed"></table></div>
    </details>`;
  $("search").closest("section").after(section);

  const HINTS = {
    "buy limit": "Buys at your price or lower. If the stock is already below your price, it buys at the next market price.",
    "sell limit": "Sells at your price or higher, to take a profit. If the stock is already above your price, it sells at the next market price.",
    "sell stop": "Sells once the stock drops to your price, to limit a loss. If it opens below your price, it sells at that lower opening price.",
    "buy stop": "Buys once the stock climbs to your price. If it opens above your price, it buys at that higher opening price."
  };
  const NAMES = {"buy limit": "Buy at or below", "sell limit": "Sell at or above", "sell stop": "Sell if it falls to", "buy stop": "Buy if it rises to"};
  const name = o => NAMES[`${o.side} ${o.kind}`];
  const when = s => new Date(s * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  let latest = 0;       // so an older, slower reply can't replace a newer one
  let filled = null;    // ids of the filled orders already seen, to notice new fills

  function draw(r) {
    table($("orders"), ["Stock", "Order", "Price", "Shares", "Placed", ""], r.waiting.map(o => `<tr>
      <td>${o.symbol}${o.note ? `<div class="note">${o.note}</div>` : ""}</td><td>${name(o)}</td><td>${money(o.price)}</td><td>${o.qty}</td><td>${when(o.placed)}</td>
      <td><button class="plain" data-cancel="${o.id}" aria-label="Cancel the ${o.symbol} order">Cancel</button></td></tr>`),
      "No orders are waiting.");
    table($("ordersClosed"), ["Stock", "Order", "Price", "Shares", "Time", "Result"], r.closed.map(o => `<tr>
      <td>${o.symbol}</td><td>${name(o)}</td><td>${money(o.price)}</td><td>${o.qty}</td><td>${when(o.closed)}</td>
      <td>${o.status === "filled" ? `${o.side === "buy" ? "Bought" : "Sold"} at ${money(o.fill)}` : o.note ? `Cancelled. ${o.note}` : "Cancelled by you"}</td></tr>`));
    $("ordersOld").hidden = !r.closed.length;

    let state = "";
    if (r.waiting.length) {
      if (r.problem) state = `The last check failed: ${r.problem}. It tries again every minute.`;
      else if (!r.open) state = "The market is closed. Orders wait for the next regular session, 9:30 AM to 4:00 PM New York time.";
      else state = r.checked ? `Checked every minute, last at ${new Date(r.checked * 1000).toLocaleTimeString()}.${r.newest ? ` The newest price from Yahoo is from ${when(r.newest)}.` : ""}` : "Checking prices…";
    }
    $("ordersState").textContent = state;
    $("ordersState").className = r.waiting.length && r.problem ? "bad" : "";

    const done = r.closed.filter(o => o.status === "filled");
    const fresh = filled ? done.filter(o => !filled.has(o.id)) : [];
    filled = new Set(done.map(o => o.id));
    if (!fresh.length) return;
    $("ordersMsg").textContent = "Filled: " + fresh.map(o => `${o.side === "buy" ? "bought" : "sold"} ${o.qty} ${o.symbol} at ${money(o.fill)}`).join(", ");
    refresh();
    document.dispatchEvent(new Event("traded"));
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/orders");
      if (id === latest) draw(r);
    } catch (e) {
      if (id !== latest) return;
      $("ordersState").textContent = "Can't reach the app. If it was stopped, orders aren't being watched. Start it again with start.bat.";
      $("ordersState").className = "bad";
    }
  }

  const hint = () => $("ordersHint").textContent = HINTS[$("orderType").value];
  $("orderType").onchange = hint;
  hint();

  // The stock follows the chart until you type one yourself
  let typed = false;
  $("orderSymbol").oninput = () => typed = $("orderSymbol").value !== "";
  const follow = () => { if (!typed) $("orderSymbol").value = current || $("symbol").value; };
  new MutationObserver(follow).observe($("quote"), {childList: true});
  follow();

  $("orderForm").onsubmit = async e => {
    e.preventDefault();
    const button = $("orderForm").querySelector("button");
    const [side, kind] = $("orderType").value.split(" ");
    button.disabled = true;
    $("ordersMsg").textContent = "Placing…";
    try {
      const o = await api("/api/orders", {symbol: $("orderSymbol").value, side, kind, qty: Number($("orderQty").value), price: Number($("orderPrice").value)});
      $("ordersMsg").textContent = `Order placed: ${name(o).toLowerCase()} ${money(o.price)}, ${o.qty} ${o.symbol}`;
      $("orderPrice").value = "";
      typed = false;
      follow();
      update();
    } catch (e) {
      $("ordersMsg").textContent = e.message;
    }
    button.disabled = false;
  };

  $("orders").onclick = async e => {
    const id = e.target.dataset.cancel;
    if (!id) return;
    e.target.disabled = true;
    try {
      await api(`/api/orders/${id}`, null, "DELETE");
      $("ordersMsg").textContent = "Order cancelled";
    } catch (e) {
      $("ordersMsg").textContent = e.message;
    }
    update();
  };

  document.addEventListener("visibilitychange", () => { if (!document.hidden) update(); });
  setInterval(() => { if (!document.hidden) update(); }, POLL_MS);
  update();
})();
