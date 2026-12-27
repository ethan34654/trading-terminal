// The profit of each stock. Uses $, api, accountMoney, table, tone and clock from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const gains = document.createElement("section");
  gains.innerHTML = `
    <style>
      #gainHead{font-size:18px;margin:0 0 8px}
      #gainBody .scroll{max-height:560px}
      #gainTable td:first-child{width:36%;min-width:130px}
      #gainTable .bar{position:relative;height:8px;margin-top:5px}
      #gainTable .bar i{position:absolute;top:0;height:100%}
      #gainTable .bar i.up{background:var(--up);border-radius:0 4px 4px 0}
      #gainTable .bar i.down{background:var(--down);border-radius:4px 0 0 4px}
      #gainTable .bar b{position:absolute;top:-3px;height:14px;width:1px;background:var(--dim)}
      #gainTable .dim,#gainNote{color:var(--dim)}
      #gainMsg{color:var(--act)}
      #gainNote{max-width:90ch;margin-top:8px}
    </style>
    <h2>Where your profit came from</h2>
    <div id="gainBody" hidden>
      <p id="gainHead"></p>
      <div class="scroll" tabindex="0" role="region" aria-label="Profit of each stock"><table id="gainTable"></table></div>
    </div>
    <div id="gainNote" class="note">Loading…</div>
    <div id="gainMsg" role="status"></div>`;
  ($("benchNote") || $("perfBody")).closest("section").after(gains);

  const percent = n => signedPct(n, 2);

  $("gainTable").onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };

  let latestGains = 0;    // so an older, slower reply can't replace a newer one

  function drawGains(r) {
    $("gainBody").hidden = !r.stocks.length;
    if (!r.stocks.length) {
      $("gainNote").textContent = "Nothing yet. This starts with your first trade.";
      return;
    }
    const cents = n => Math.round(n * 100) / 100;
    const best = r.stocks[0], worst = r.stocks.at(-1);
    $("gainHead").textContent = `Your account has ${cents(r.total) < 0 ? "lost" : "made"} ${money(Math.abs(r.total))} so far.` +
      (cents(best.profit) > 0 ? ` ${best.symbol} added the most, ${money(best.profit)}.` : "") +
      (cents(worst.profit) < 0 ? ` ${worst.symbol} cost you the most, ${money(-worst.profit)}.` : "");
    const rows = [...r.stocks, ...(r.other ? [{symbol: "Other changes to your cash", profit: r.other, held: true}] : [])];
    const low = Math.min(0, ...rows.map(s => s.profit)), high = Math.max(0, ...rows.map(s => s.profit)), span = high - low || 1;
    const zero = -low / span * 100;
    const bar = n => `<div class="bar"><i class="${tone(n)}" style="left:${n < 0 ? (n - low) / span * 100 : zero}%;width:${Math.abs(n) / span * 100}%"></i><b style="left:${zero}%"></b></div>`;
    const part = n => r.most_put_in > 0 ? percent(n / r.most_put_in) : "–", colored = n => r.most_put_in > 0 ? change(n / r.most_put_in, 2) : "–";
    table($("gainTable"), ["Stock", "Profit", "From price", "From dividends and interest", "Added to your return", "On what you paid"], rows.map(s =>
      `<tr><td>${s.symbol.includes(" ") ? s.symbol : `<button type="button" class="link" data-show="${s.symbol}" title="Open this stock">${s.symbol}</button>`}${s.held ? "" : ` <span class="dim">${s.stock ? "closed" : "sold"}</span>`}${bar(s.profit)}</td><td class="${tone(cents(s.profit))}">${signed(s.profit)}</td>` +
      (s.bought || s.stock ? `<td class="${tone(cents(s.profit - s.dividends))}">${signed(s.profit - s.dividends)}</td><td>${money(s.dividends)}</td>` : "<td></td><td></td>") +
      `<td>${colored(s.profit)}</td><td>${s.bought && !s.stock ? change(s.profit / s.bought, 2) : ""}</td></tr>`));
    graphs.table($("gainTable"), {title: "Where your profit came from", account: true, y: `Profit or loss, ${shownPortfolio.currency}`, source: "Your trades, at the prices of Yahoo Finance", chart: "bar", plot: [1]});
    $("gainNote").textContent = `Counts everything since your first trade, including stocks you have sold. "Added to your return" is each profit as part of ${money(r.most_put_in)}, the most you have put in at one time, so the column adds up to your total return of ${part(r.total)}.`;
  }

  async function updateGains() {
    const id = ++latestGains;
    try {
      const r = await api("/api/attribution");
      if (id !== latestGains) return;
      drawGains(r);
      $("gainMsg").textContent = "";
    } catch (e) {
      if (id !== latestGains) return;
      if ($("gainNote").textContent === "Loading…") $("gainNote").textContent = "";
      $("gainMsg").textContent = `Couldn't update your profits at ${clock()}: ${e.message}`;
    }
  }

  keepFresh($("gainMsg").closest("section"), 3, updateGains);
  document.addEventListener("traded", updateGains);
  document.addEventListener("cashchanged", updateGains);
  updateGains();
})();
