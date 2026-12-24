// The dividend forecast. The earnings dates are in financial_calendar.js. Uses $, api, accountMoney, clock and openChart from index.html.
(() => {
  const HOUR = 60 * 60 * 1000;
  const dividends = document.createElement("section");
  dividends.innerHTML = `
    <style>
      .upNote,.upDim{color:var(--dim)}
      .upNote p{margin:8px 0 0}
      .upNote p:has(>.note:only-child){margin:0}
      .upMsg{color:var(--act)}
      .upTag{white-space:nowrap}
      .upTag::before{content:"";display:inline-block;width:8px;height:8px;margin-right:6px;border-radius:50%;border:2px solid var(--dim)}
      .upTag.sure::before{background:var(--up);border-color:var(--up)}
      #divWarn{border-left:3px solid var(--act);padding:2px 0 2px 10px;margin:0 0 14px}
      #divStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 32px}
      #divStats span{color:var(--dim)}
      #divStats b{display:block;font-size:20px;font-weight:600}
      #divBody h3{font-size:14px;margin:16px 0 4px}
      #divNext .month td{color:var(--dim);background:var(--bg)}
      #divNext td,#divNext th,#divStocks td:not(:last-child){white-space:nowrap}
      #divStocks td{vertical-align:top}
      #divStocks td:last-child,#divStocks th:last-child{text-align:left;padding-left:20px;min-width:240px}
    </style>
    <h2>Dividend forecast</h2>
    <p id="divWarn">This is only an estimate. When a stock really does pay a dividend, the app adds the actual amount to your cash, and Cash and dividends above lists it.</p>
    <div id="divBody" hidden>
      <div id="divStats"></div>
      <h3>By stock</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Dividend forecast by stock"><table id="divStocks"></table></div>
      <h3>Expected dividends by date</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Expected dividends by date"><table id="divNext"></table></div>
    </div>
    <div id="divNote" class="upNote loadable">Loading…</div>
    <div id="divMsg" class="upMsg" role="status"></div>`;
  $("journalList").closest("section").before(dividends);

  const at = iso => new Date(iso + "T00:00");
  const day = (iso, year = true) => at(iso).toLocaleDateString("en-US", {month: "short", day: "numeric", ...(year && {year: "numeric"})});
  const perShare = (n, currency) => inCurrency(n, currency, 4);
  const tag = (sure, text) => `<span class="upTag${sure ? " sure" : ""}">${text}</span>`;
  const link = symbol => `<button class="link" data-show="${symbol}" title="Show chart">${symbol}</button>`;
  const paragraphs = lines => lines.filter(Boolean).map(text => `<p>${text}</p>`).join("");
  const note = text => `<span class="note">${text}</span>`;    // a long explanation, behind the button of look.js
  const often = {1: "once a year", 2: "twice a year", 4: "every 3 months", 12: "every month", 52: "every week"};

  function assumption(s) {
    const left = s.one_off.length ? ` Leaves out ${s.one_off.map(o => `${perShare(o.amount, s.currency)} on ${day(o.date)}`).join(" and ")}, which looks like a one-time payment.` : "";
    const why = {
      none: "No regular dividends in the past 5 years.",
      new: `Only one regular dividend so far, on ${s.last && day(s.last)}. That's too few to see a pattern.`,
      stopped: `No dividend since ${s.last && day(s.last)}, so none is expected.`,
    }[s.why];
    if (why) return why + left;
    const amounts = s.payments.map(p => p.amount);
    const pays = s.a_year === 52 || s.a_year === 12 || s.a_year === 4 ? `Pays ${often[s.a_year]}.` : `Pays about ${often[s.a_year]}.`;
    return `${pays} ` + {
      latest: `Assumes it keeps paying its latest ${perShare(amounts[0] ?? 0, s.currency)}.`,
      average: `Assumes its average of the past year, ${perShare(amounts[0] ?? 0, s.currency)}.`,
      repeat: "Assumes the same amounts as last time.",
    }[s.basis] + left;
  }

  function drawDividends(r) {
    const d = r.dividends;
    if (!d) {
      $("divBody").hidden = true;
      $("divNote").textContent = "";
      $("divMsg").textContent = `Couldn't load your holdings at ${clock()}: ${r.problem}`;
      return;
    }
    $("divMsg").textContent = "";
    const failed = d.failed.length ? `Yahoo didn't give past dividends for ${d.failed.join(", ")}, so the forecast leaves ${d.failed.length === 1 ? "it" : "them"} out. The app asks again after 15 minutes.` : "";
    $("divBody").hidden = !d.stocks.length;
    if (!d.stocks.length) {
      $("divNote").innerHTML = paragraphs([failed || "You don't own any stocks, so there is nothing to forecast."]);
      return;
    }
    const all = d.stocks.flatMap(s => s.payments.map(p => ({...p, symbol: s.symbol, qty: s.qty, currency: s.currency, total: p.amount * s.qty * s.rate})))
      .sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : a.symbol < b.symbol ? -1 : 1);
    const stat = (name, value, detail) => `<div><span>${name}</span><b>${value}</b>${detail}</div>`;
    const [next] = all;
    $("divStats").innerHTML =
      stat("Could pay over the next 12 months", `About ${accountMoney(d.income)}`, "Before tax") +
      stat("Compared with their value today", `${(d.income / d.value * 100).toFixed(2)}%`, `of ${accountMoney(d.value)} in stocks`) +
      (next ? stat("Next one", `${next.symbol}, ${next.due ? "due about now" : day(next.date)}`, `About ${accountMoney(next.total)}, ${next.listed ? "date from Yahoo's calendar" : "estimated date"}`) : "");
    $("divStocks").innerHTML = "<tr><th>Stock</th><th>Shares</th><th>Next 12 months</th><th>Of its value</th><th>How it's worked out</th></tr>" +
      d.stocks.map(s => `<tr><td>${link(s.symbol)}</td><td>${s.qty}</td><td>${accountMoney(s.income)}</td><td>${(s.income / s.value * 100).toFixed(2)}%</td><td>${assumption(s)}</td></tr>`).join("");
    let month = "";
    table($("divNext"), ["Stock", "Own it before", "Date is", "Per share", "Shares", "Could pay"], all.map(p => {
      const name = at(p.date).toLocaleDateString("en-US", {month: "long", year: "numeric"});
      const total = all.filter(q => q.date.slice(0, 7) === p.date.slice(0, 7)).reduce((sum, q) => sum + q.total, 0);
      const head = name === month ? "" : `<tr class="month"><td colspan="5">${name}</td><td>${accountMoney(total)}</td></tr>`;
      month = name;
      return `${head}<tr><td>${link(p.symbol)}</td><td>${p.due ? "about now" : day(p.date)}</td><td>${tag(p.listed, p.listed ? "Listed by Yahoo" : "Estimate")}</td>
        <td>${perShare(p.amount, p.currency)}</td><td>${p.qty}</td><td>${accountMoney(p.total)}</td></tr>`;
    }), "None of your stocks is expected to pay a dividend.");
    $("divNote").innerHTML = paragraphs([
      note("Every amount is an estimate, even where Yahoo lists the date. Companies can raise, cut or stop dividends at any time."),
      note("“Own it before” is the ex-dividend date: you need to own the stock before that day to get the payment. This app adds the money to your cash that day. In real life it usually arrives days or weeks later."),
      failed,
    ]);
  }

  let latest = 0, updated = 0;    // latest: so an older, slower reply can't replace a newer one

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/upcoming");
      if (id !== latest) return;
      drawDividends(r);
      updated = r.problem ? 0 : Date.now();
    } catch (e) {
      if (id !== latest) return;
      if ($("divNote").textContent === "Loading…") $("divNote").textContent = "";
      $("divMsg").textContent = `Couldn't update this at ${clock()}: ${e.message}`;
      updated = 0;
    }
  }

  // These hardly change, so every hour is enough. After a problem the next refresh tries again.
  document.addEventListener("autorefresh", () => { if (Date.now() - updated >= HOUR) update(); });
  document.addEventListener("traded", update);
  dividends.onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };
  update();
})();
