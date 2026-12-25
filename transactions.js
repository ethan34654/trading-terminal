// Transaction log: everything that moved cash or shares, and every order. Uses $, api, money, accountMoney, tone, table, sinceTrade, openChart and clock from index.html.
(() => {
  const section = document.createElement("section");
  section.id = "txBox";
  section.innerHTML = `
    <style>
      #txBox .dim{color:var(--dim)}
      #txCheck{margin:0 0 10px;padding:2px 0 2px 10px;border-left:3px solid var(--up);max-width:90ch}
      #txCheck.bad{border-color:var(--down)}
      #txCheck[hidden]{display:none}
      #txTable{min-width:760px;margin-top:0}
      #txTable :is(td,th):nth-child(-n+4){text-align:left}
      #txTable td{vertical-align:top}
      #txTable td:not(:nth-child(4)){white-space:nowrap}
      #txTable small{display:block;color:var(--dim)}
      #txCount{margin:8px 0 0}
      #txBox form{margin-bottom:12px}
    </style>
    <h2>Transaction log</h2>
    <p>Every trade, order, dividend, interest payment, split and cash change, with your cash after each one. It only shows what happened and can't be edited.</p>
    <form class="row">
      <label>Show <select id="txKind"><option value="">Everything</option><option value="trades">Buys and sells</option></select></label>
      <label>From <select id="txDays"><option value="">All time</option><option value="30">Past 30 days</option><option value="90">Past 90 days</option><option value="365">Past year</option></select></label>
      <label>Find <input id="txFind" type="search" placeholder="Stock, order 3, cancelled…"></label>
    </form>
    <p id="txCheck" hidden></p>
    <div class="scroll" tabindex="0" role="region" aria-label="Transaction log"><table id="txTable"></table></div>
    <p id="txCount" class="dim" role="status">Loading…</p>
    <div class="row"><button type="button" class="plain" id="txMore" hidden>Show more</button></div>`;
  $("panel-portfolio").append(section);
  section.querySelector("form").onsubmit = e => e.preventDefault();

  setup.later("txKind");
  setup.boxes("txDays");

  const STEP = 200;    // rows at a time, because years of trades would make the page slow
  const when = e => e.day ? day(e.day)
    : new Date(e.time * 1000).toLocaleString("en-US", {month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit"});
  const signed = n => Math.abs(n) < 0.005 ? "" : `<span class="${tone(n)}">${n > 0 ? "+" : ""}${accountMoney(n)}</span>`;
  const traded = e => e.kind === "buy" || e.kind === "sell";
  let log = null, limit = STEP, latest = 0;

  function draw() {
    if (!log) return;
    const kind = $("txKind").value, days = Number($("txDays").value), text = $("txFind").value.trim().toLowerCase().split(/\s+/);
    const since = days ? Date.now() / 1000 - days * 86400 : 0;
    const found = log.entries.filter(e => (!kind || e.kind === kind || kind === "trades" && traded(e)) && e.time >= since && text.every(t => `${e.symbol} ${log.kinds[e.kind]} ${e.text} ${e.ref} ${e.note}`.toLowerCase().includes(t)));
    table($("txTable"), ["When", "Kind", "Stock", "What happened", "Price", "Cash", "Cash after", "Price since then"], found.slice(0, limit).map(e =>
      `<tr><td>${when(e)}</td><td>${safe(log.kinds[e.kind])}</td><td>${e.symbol ? `<button type="button" class="link" data-show="${safe(e.symbol)}" title="Open this stock">${safe(e.symbol)}</button>` : ""}</td><td>${safe(e.text)}${e.ref || e.note ? `<small>${safe([e.ref, e.note].filter(Boolean).join(". "))}</small>` : ""}</td>
        <td>${e.price === null ? "" : accountMoney(e.price)}${e.local ? `<small>${money(...e.local)}</small>` : ""}</td><td>${signed(e.amount)}</td><td>${e.balance === null ? "n/a" : accountMoney(e.balance)}</td>
        <td>${traded(e) ? sinceTrade(e.symbol, new Date(e.time * 1000).toISOString().slice(0, 10), e.local ? e.local[0] : e.price) : ""}</td></tr>`),
      log.entries.length ? "Nothing matches." : "Nothing yet. Your first trade or cash change shows up here.");
    const n = Math.min(found.length, limit);
    $("txCount").textContent = found.length ? `Showing ${n.toLocaleString("en-US")} of ${found.length.toLocaleString("en-US")}, newest first. Times are in your computer's time zone. Dividends and splits only have a date. The last column says how far the price of a stock you still hold has moved since you bought or sold it.` : "";
    $("txMore").hidden = found.length <= limit;
    $("txCheck").hidden = false;
    $("txCheck").className = log.problem || log.matches ? "" : "bad";
    $("txCheck").textContent = log.problem ? `Prices are unavailable, so splits, mergers and balances are left out: ${log.problem}`
      : log.matches ? `Checked: ${accountMoney(log.start)} of starting cash plus every line below adds up to your ${accountMoney(log.cash)} in cash.`
      : `These lines add up to ${accountMoney(log.entries[0]?.balance ?? log.start)}, but your cash is ${accountMoney(log.cash)}. Something is missing from this list.`;
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/transactions");
      if (id !== latest) return;
      if (!log) $("txKind").append(...Object.entries(r.kinds).map(([key, name]) => new Option(name, key)));
      log = r;
      draw();
    } catch (e) {
      if (id === latest) $("txCount").textContent = `Couldn't update this at ${clock()}: ${e.message}`;
    }
  }
  for (const id of ["txKind", "txDays", "txFind"]) $(id).addEventListener("input", () => { limit = STEP; draw(); });
  $("txTable").onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };
  $("txMore").onclick = () => { limit += STEP; draw(); };

  // Reads nothing until the Portfolio tab is opened, and after that whenever the account was read again
  const isOpen = () => $("panel-portfolio").classList.contains("open");
  let stale = true;
  const updateIfOpen = () => { if (stale && isOpen()) { stale = false; update(); } };
  document.addEventListener("portfolio", () => { stale = true; updateIfOpen(); });
  addEventListener("hashchange", () => setTimeout(updateIfOpen));
  updateIfOpen();
})();
