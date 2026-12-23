// Limit, stop and stop-limit orders, and the list of every order. Uses $, api, money, currentCurrency, table, clock, current and refresh from index.html.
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
      #orders .note{color:var(--dim);font-size:12px}
      #orderForm label[hidden]{display:none}
      #ordersTabs{margin-bottom:8px}
      #ordersTabs [aria-pressed=true]{border-color:var(--act);color:var(--act)}
      #ordersMore{color:var(--dim);margin:8px 0 0}
      #ordersMore:empty{display:none}
    </style>
    <h2>Orders</h2>
    <p id="ordersIntro">Buy or sell by itself at a price you set, with paper money. <strong>This only works while the app is running</strong> and your computer is awake. This page can be closed. Prices come from Yahoo and can be delayed, so a fill can show up here some minutes after it happened. Prices are in the currency the stock trades in.</p>
    <form id="orderForm" class="row">
      <label>Stock <input id="orderSymbol" required maxlength="10"></label>
      <select id="orderType" aria-label="Order type">
        <option value="buy limit">Buy if it falls to (limit)</option>
        <option value="sell limit">Sell if it rises to (limit)</option>
        <option value="sell stop">Sell if it falls to (stop)</option>
        <option value="buy stop">Buy if it rises to (stop)</option>
        <option value="sell stop-limit">Sell if it falls to (stop-limit)</option>
        <option value="buy stop-limit">Buy if it rises to (stop-limit)</option>
      </select>
      <label><span id="orderPriceName">Price</span> <input id="orderPrice" type="number" min="0.01" step="0.01" required></label>
      <label id="orderLimitBox" hidden>Limit <input id="orderLimit" type="number" min="0.01" step="0.01"></label>
      <label>Shares <input id="orderQty" type="number" min="1" step="1" value="1" required></label>
      <button>Place order</button>
    </form>
    <p id="ordersHint"></p>
    <div id="ordersMsg" role="status"></div>
    <div id="ordersTabs" class="row" role="group" aria-label="Which orders to show">
      <button type="button" class="plain" data-list="waiting">Waiting</button>
      <button type="button" class="plain" data-list="filled">Filled</button>
      <button type="button" class="plain" data-list="cancelled">Cancelled</button>
    </div>
    <div class="scroll" tabindex="0" role="region" aria-label="Orders"><table id="orders"></table></div>
    <p id="ordersMore"></p>
    <p id="ordersState" role="status"></p>`;
  $("search").closest("section").after(section);

  const HINTS = {
    "buy limit": "Buys at your price or lower. If the stock is already below your price, it buys at the next market price.",
    "sell limit": "Sells at your price or higher, to take a profit. If the stock is already above your price, it sells at the next market price.",
    "sell stop": "Sells once the stock drops to your price, to limit a loss. If it opens below your price, it sells at that lower opening price.",
    "buy stop": "Buys once the stock climbs to your price. If it opens above your price, it buys at that higher opening price.",
    "sell stop-limit": "Once the stock drops to your stop, it sells, but never below your limit. If it opens below the limit, it waits for the price to come back, so you can be left holding a falling stock.",
    "buy stop-limit": "Once the stock climbs to your stop, it buys, but never above your limit. If it opens above the limit, it waits for the price to come back, so you can miss the rise."
  };
  const NAMES = {"buy limit": "Buy at or below", "sell limit": "Sell at or above", "sell stop": "Sell if it falls to", "buy stop": "Buy if it rises to",
    "sell stop-limit": "Sell if it falls to", "buy stop-limit": "Buy if it rises to", "buy market": "Buy now (market)", "sell market": "Sell now (market)", "buy dividends": "Buy with dividends"};
  const TITLES = {waiting: "Waiting", filled: "Filled", cancelled: "Cancelled"};
  const name = o => NAMES[`${o.side} ${o.kind}`];
  const price = o => o.price === null ? "Market price" : o.limit_price ? `${money(o.price, o.currency)}, limit ${money(o.limit_price, o.currency)}` : money(o.price, o.currency);
  const notes = o => [o.triggered ? `Reached its stop, waiting for ${money(o.limit_price, o.currency)} or better` : "", o.note]
    .filter(Boolean).map(text => `<div class="note">${text}</div>`).join("");
  const when = s => new Date(s * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  let latest = 0;       // so an older, slower reply can't replace a newer one
  let list = "waiting", last = null;    // the list on screen, and the newest reply
  let filled = null;    // ids of the filled orders already seen, to notice new fills

  function draw(r) {
    last = r;
    $("ordersTabs").querySelectorAll("button").forEach(b => {
      b.textContent = `${TITLES[b.dataset.list]} (${r.counts[b.dataset.list].toLocaleString("en-US")})`;
      b.setAttribute("aria-pressed", b.dataset.list === list);
    });
    if (list === "waiting") table($("orders"), ["Stock", "Order", "Price", "Shares", "Placed", ""], r.waiting.map(o => `<tr>
      <td>${o.symbol}${notes(o)}</td><td>${name(o)}</td><td>${price(o)}</td><td>${o.qty}</td><td>${when(o.placed)}</td>
      <td><button class="plain" data-cancel="${o.id}" aria-label="Cancel the ${o.symbol} order">Cancel</button></td></tr>`),
      "No orders are waiting.");
    else table($("orders"), ["Stock", "Order", "Price", "Shares", "Time", "Result"], r[list].map(o => `<tr>
      <td>${o.symbol}</td><td>${name(o)}</td><td>${price(o)}</td><td>${o.qty}</td><td>${when(o.closed)}</td>
      <td>${o.status === "filled" ? `${o.side === "buy" ? "Bought" : "Sold"} at ${money(o.fill, o.currency)}` : o.note ? `Cancelled. ${o.note}` : "Cancelled by you"}</td></tr>`),
      list === "filled" ? "Nothing has filled yet." : "No order was cancelled.");
    $("ordersMore").textContent = r[list].length < r.counts[list] ? `The newest ${r[list].length} are listed.` : "";

    let state = "";
    if (r.waiting.length) {
      if (r.problem) state = `The last check failed: ${r.problem}. It tries again every minute.`;
      else if (!r.open) state = "The market is closed. Orders wait for the next regular session, 9:30 AM to 4:00 PM New York time.";
      else state = r.checked ? `Checked every minute, last at ${new Date(r.checked * 1000).toLocaleTimeString()}.${r.newest ? ` The newest price from Yahoo is from ${when(r.newest)}.` : ""}` : "Checking prices…";
    }
    $("ordersState").textContent = state;
    $("ordersState").className = r.waiting.length && r.problem ? "bad" : "";

    const done = r.filled.filter(o => o.id);    // not the ones from the Buy and Sell buttons or from dividends
    const fresh = filled ? done.filter(o => !filled.has(o.id)) : [];
    filled = new Set(done.map(o => o.id));
    if (!fresh.length) return;
    $("ordersMsg").textContent = "Filled: " + fresh.map(o => `${o.side === "buy" ? "bought" : "sold"} ${o.qty} ${o.symbol} at ${money(o.fill, o.currency)}`).join(", ");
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

  $("ordersTabs").onclick = e => {
    if (!e.target.dataset.list || !last) return;
    list = e.target.dataset.list;
    draw(last);
  };
  document.addEventListener("traded", () => update());    // the Buy and Sell buttons

  function hint() {
    const both = $("orderType").value.endsWith("stop-limit");
    $("ordersHint").textContent = HINTS[$("orderType").value];
    $("orderPriceName").textContent = both ? "Stop" : "Price";
    $("orderLimitBox").hidden = !both;
    $("orderLimit").required = both;
    if (!both) $("orderLimit").value = "";
  }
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
      const o = await api("/api/orders", {symbol: $("orderSymbol").value, side, kind, qty: Number($("orderQty").value), price: Number($("orderPrice").value),
        limit_price: kind === "stop-limit" ? Number($("orderLimit").value) : null});
      $("ordersMsg").textContent = `Order placed: ${name(o).toLowerCase()} ${price(o)}, ${o.qty} ${o.symbol}`;
      $("orderPrice").value = $("orderLimit").value = "";
      list = "waiting";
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
