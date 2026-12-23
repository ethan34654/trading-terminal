// Corporate actions: what happened to your stocks, and the mergers and spin-offs you record so that your holdings follow them.
// Uses $, api, accountMoney, table, refresh, openChart, addClear and latestPortfolio from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const KINDS = {split: "Split", reverse: "Reverse split", "spin-off": "Spin-off", merger: "Merger papers", special: "Special dividend", buyback: "Buyback", "new shares": "New shares"};
  const hint = "Choose which stocks to check, then press Show actions.";
  const section = document.createElement("section");
  section.id = "caBox";
  section.innerHTML = `
    <style>
      #caBox h3{font-size:14px;margin:22px 0 8px;padding-top:14px;border-top:1px solid var(--line)}
      #caBox .dim,#caBox small{color:var(--dim)}
      #caBox small{display:block}
      #caBox p{margin:8px 0;max-width:90ch}
      #caMsg,#hcMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #hcForm{align-items:end;gap:12px}
      #hcForm label{display:grid;gap:4px;color:var(--dim)}
      #hcForm :is(input,select){color:var(--text)}
      #hcForm input[type=number]{width:110px}
      #hcForm [hidden]{display:none}
      .hcHint{border-left:3px solid var(--act);padding:4px 0 4px 10px;margin:10px 0}
      #caList{min-width:640px}
      #caList td{vertical-align:top}
      #caList td:nth-child(-n+2),#caList th{white-space:nowrap}
      #caList :is(td,th),#hcList :is(td,th):nth-child(2){text-align:left}
      #caList a{color:var(--text)}
      #caShares{min-width:640px}
    </style>
    <h2>Corporate actions</h2>
    <p>Splits, reverse splits and special dividends change your holdings and cash by themselves. For a merger or a spin-off, record what holders got and the app does the rest.</p>
    <div id="hcHints"></div>
    <details id="hcBox"><summary>Record a merger or spin-off</summary>
      <form id="hcForm" class="row" style="margin-top:12px">
        <label>What happened<select id="hcKind"><option value="merger">Bought, merged or renamed</option><option value="spin-off">Spun off a company</option></select></label>
        <label>Your stock<input id="hcSymbol" required maxlength="10" size="8"></label>
        <label>First day after it<input id="hcDate" type="date" required></label>
        <label id="hcCashBox">Cash per share, in the stock's currency<input id="hcCash" type="number" min="0" step="any" placeholder="0"></label>
        <label><span id="hcNewName">New ticker</span><input id="hcNew" maxlength="10" size="8"></label>
        <label>New shares<input id="hcShares" type="number" min="0" step="any" placeholder="1"></label>
        <label>for every … old<input id="hcPer" type="number" min="0.000001" step="any" value="1" required></label>
        <button>Record it</button>
      </form>
      <p id="hcHelp" class="dim"></p>
    </details>
    <div id="hcMsg" role="status"></div>
    <div id="hcDone" hidden><table id="hcList"></table>
      <p class="dim">What you paid moves along with the shares. The tax estimate treats a swap as a sale at your average cost, and counts the new shares as bought that day. Many countries have their own rules for this. The trading journal keeps following the original stock.</p></div>
    <h3>What happened to your stocks</h3>
    <form id="ca" class="row">
      <select id="caStocks" aria-label="Which stocks"><option value="held">Stocks you own</option><option value="watched">Your watchlist</option><option value="one">One stock</option></select>
      <input id="caSymbol" maxlength="10" size="10" placeholder="Ticker" aria-label="Ticker" hidden>
      <button>Show actions</button>
      <select id="caKind" aria-label="Kind of action"><option value="main">All but buybacks</option><option value="">All kinds</option>${Object.entries(KINDS).map(([k, name]) => `<option value="${k}">${name}</option>`).join("")}</select>
    </form>
    <div id="caMsg" role="status">${hint}</div>
    <div id="caOut" hidden>
      <div class="scroll" tabindex="0" role="region" aria-label="Corporate actions"><table id="caList"></table></div>
      <div id="caSharesBox"><h3>Share counts, buybacks and new shares</h3>
        <div class="scroll" tabindex="0" role="region" aria-label="Share counts"><table id="caShares"></table></div>
        <p class="dim">Buybacks and new shares don't change how many shares you own. They change how big a part of the company each one is.</p></div>
      <p id="caNote" class="dim"></p>
    </div>`;
  $("tradesTitle").closest("section").before(section);

  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const count = (n, word = "share") => `${n.toLocaleString("en-US", {maximumFractionDigits: 4})} ${word}${n === 1 ? "" : "s"}`;
  const link = symbol => `<button class="link" data-show="${safe(symbol)}" title="Show chart">${safe(symbol)}</button>`;

  // ---------------------------------------------------------------- your holdings
  let request = 0;    // so an older, slower reply can't replace a newer one

  function terms(c) {
    const shares = c.new_symbol && `${count(c.new_shares)} of ${c.new_symbol} for every ${c.per_shares === 1 ? "share" : count(c.per_shares)}`;
    return [c.cash && `${money(c.cash)} in cash per share`, shares].filter(Boolean).join(" and ");
  }

  function drawChanges(r) {
    $("hcHints").innerHTML = r.hints.map((h, i) => `<div class="hcHint">${h.kind === "merger"
      ? `Yahoo has ${h.date ? `had no prices for ${h.symbol} since ${day(h.date)}` : `no prices for ${h.symbol} anymore`}. If it was bought, merged or renamed, record what holders got.`
      : `Yahoo lists a ${h.new}-for-${h.old} split of ${h.symbol} on ${day(h.date)}, which is probably a spin-off. For now the app keeps its value as extra ${h.symbol} shares. Record the spin-off to hold the new company instead.`}
      <button type="button" class="link" data-hint="${i}">Record it</button></div>`).join("");
    $("hcHints").onclick = e => {
      const h = r.hints[e.target.dataset.hint];
      if (!h) return;
      $("hcKind").value = h.kind;
      $("hcSymbol").value = h.symbol;
      if (h.date && h.kind === "spin-off") $("hcDate").value = h.date;
      drawForm();
      $("hcBox").open = true;
      $(h.kind === "merger" ? "hcDate" : "hcNew").focus();
    };
    $("hcDone").hidden = !r.changes.length;
    table($("hcList"), ["Date", "What", "Your shares", "You got", ""], r.changes.map(c => `<tr><td>${day(c.did?.date || c.date)}</td>
      <td>${c.symbol} ${c.kind === "merger" ? "was exchanged" : `spun off ${c.new_symbol}`}<small>${terms(c)}</small></td><td>${c.did ? count(c.did.shares) : "n/a"}</td>
      <td>${c.did ? [c.did.received && `${count(c.did.received)} of ${c.new_symbol}`, c.did.cash >= 0.005 && `${money(c.did.cash)} in cash`].filter(Boolean).join("<br>") : "Nothing, because you had no shares that day"}</td>
      <td><button type="button" class="plain" data-undo="${c.id}" aria-label="Undo the change to ${c.symbol}">Undo</button></td></tr>`));
  }

  async function loadChanges() {
    const id = ++request;
    try {
      const r = await api("/api/holding-changes");
      if (id === request) drawChanges(r);
    } catch (e) {
      if (id === request) $("hcMsg").textContent = `Couldn't check your holdings: ${e.message}`;
    }
  }

  function changed(message) {
    $("hcMsg").textContent = message;
    refresh();
    document.dispatchEvent(new Event("traded"));    // loadChanges and the same sections need to reload as after a trade
  }

  function drawForm() {
    const merger = $("hcKind").value === "merger";
    $("hcCashBox").hidden = !merger;
    $("hcNewName").textContent = merger ? "New ticker, if any" : "New company's ticker";
    $("hcNew").required = $("hcShares").required = !merger;
    $("hcHelp").textContent = merger
      ? "The company's announcement has the terms. For a new ticker of the same company, enter 1 new share for every 1 old. Leave out what doesn't apply. Your saved trades stay as they are, and you can undo this."
      : "The company's announcement has the terms, such as 1 new share for every 4 old. A leftover part of a share is paid out in cash. Your saved trades stay as they are, and you can undo this.";
  }
  $("hcKind").onchange = drawForm;
  drawForm();

  $("hcForm").onsubmit = async e => {
    e.preventDefault();
    const button = $("hcForm").querySelector("button");
    button.disabled = true;    // so a double click can't record it twice
    $("hcMsg").textContent = "Checking the prices…";
    try {
      const merger = $("hcKind").value === "merger";
      const c = await api("/api/holding-changes", {kind: $("hcKind").value, symbol: $("hcSymbol").value, date: $("hcDate").value, new_symbol: $("hcNew").value,
        new_shares: Number($("hcShares").value), per_shares: Number($("hcPer").value), cash: merger ? Number($("hcCash").value) : 0});
      e.target.reset();
      drawForm();
      $("hcBox").open = false;
      changed(`Recorded. Your ${count(c.did.shares)} of ${c.symbol} brought ${[c.did.received && `${count(c.did.received)} of ${c.new_symbol}`, c.did.cash >= 0.005 && `${money(c.did.cash)} in cash`].filter(Boolean).join(" and ")}.` +
        (merger && !c.checked ? ` That makes each ${c.symbol} share worth ${money(c.worth)}. Yahoo has no old prices to check that against, so undo it if it looks wrong.` : ""));
    } catch (e) {
      $("hcMsg").textContent = e.message;
    }
    button.disabled = false;
  };

  // ---------------------------------------------------------------- the list
  let latest = 0, found = null;

  function draw() {
    const kind = $("caKind").value;
    const rows = found.stocks.flatMap(s => s.actions.map(a => ({...a, symbol: s.symbol}))).filter(a => !kind || (kind === "main" ? a.kind !== "buyback" : a.kind === kind)).sort((a, b) => a.date < b.date ? 1 : a.date > b.date ? -1 : 0);
    table($("caList"), ["Date", "Stock", "Kind", "What happened"], rows.map(a => `<tr><td>${day(a.date)}</td><td>${link(a.symbol)}</td><td>${KINDS[a.kind]}</td>
      <td>${a.url ? `<a href="${safe(a.url)}" target="_blank" rel="noopener noreferrer">${safe(a.title)}</a>` : safe(a.title)}<small>${safe(a.detail)}</small></td></tr>`), kind && kind !== "main" ? "None of this kind." : `None found in the past ${found.years} years.`);
    const counted = found.stocks.filter(s => s.shares);
    $("caSharesBox").hidden = !counted.length;
    const big = (n, currency) => n == null ? "n/a" : n.toLocaleString("en-US", {...(currency && {style: "currency", currency}), notation: "compact", maximumFractionDigits: 2});
    const change = n => n == null ? "n/a" : Math.abs(n) < 0.0005 ? "0.0%" : `${n < 0 ? "−" : "+"}${Math.abs(n * 100).toFixed(1)}%`;    // no color, because fewer shares is the good direction
    table($("caShares"), ["Stock", "Shares now", "Over a year", "Bought back, last fiscal year", "Sold new shares for"], counted.map(({symbol, currency, shares: s}) => {
      const y = s.years.at(-1);
      return `<tr><td>${link(symbol)}</td><td>${big(s.shares)}<small>${s.as_of ? day(s.as_of) : ""}</small></td><td>${change(s.change)}</td><td>${big(y?.bought_back, currency)}<small>${y ? `to ${day(y.end)}` : ""}</small></td><td>${big(y?.issued, currency)}</td></tr>`;
    }));
    const failed = found.stocks.filter(s => s.failed.length);
    $("caNote").textContent = [
      `Source: Yahoo Finance, downloaded ${new Date(found.checked_at * 1000).toLocaleString()}. Covers the past ${found.years} years.`,
      "Yahoo doesn't announce splits ahead of time. Merger papers show that a deal was filed, not that it was completed. The money in buybacks and new shares comes from the company's cash flow statements, and n/a means that Yahoo lists none.",
      found.left_out.length && `To limit requests, this leaves out ${found.left_out.join(", ")}.`,
      failed.length && `Yahoo didn't give everything: ${failed.map(s => `${s.symbol} (${s.failed.join(", ")})`).join("; ")}. The app asks again after 15 minutes.`].filter(Boolean).join(" ");
    $("caOut").hidden = false;
  }

  function clear() {
    latest++;
    found = null;
    $("caOut").hidden = true;
    $("caMsg").textContent = hint;
  }

  $("ca").onsubmit = async e => {
    e.preventDefault();
    clear();
    const id = latest;
    $("caMsg").textContent = "Loading. The first time takes a few seconds per stock…";
    try {
      const r = await api("/api/corporate-actions?" + new URLSearchParams({stocks: $("caStocks").value, symbol: $("caSymbol").value}));
      if (id !== latest) return;
      if (!r.stocks.length) return $("caMsg").textContent = $("caStocks").value === "held" ? "You don't own any stocks." : "Your watchlist is empty.";
      found = r;
      draw();
      $("caMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("caMsg").textContent = e.message;
    }
  };
  $("caKind").onchange = () => { if (found) draw(); };
  $("caStocks").onchange = () => {
    clear();
    const one = $("caStocks").value === "one";
    $("caSymbol").hidden = !one;
    $("caSymbol").required = one;
    if (one) $("caSymbol").value ||= $("symbol").value;
  };
  $("caSymbol").oninput = clear;
  addClear($("ca").querySelector("button"), $("caOut"), $("caMsg"), clear);

  section.addEventListener("click", async e => {
    const {show, undo} = e.target.dataset;
    if (show) openChart(show);
    if (!undo) return;
    e.target.disabled = true;
    try {
      await api(`/api/holding-changes/${undo}`, null, "DELETE");
      changed("Undone. Your holdings are back to what your trades say.");
    } catch (e2) {
      $("hcMsg").textContent = e2.message;
      e.target.disabled = false;
    }
  });
  document.addEventListener("traded", loadChanges);
  document.addEventListener("autorefresh", loadChanges);
  loadChanges();
})();
