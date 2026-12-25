// Which of your own stocks to consider selling. Uses $, api, money, accountMoney, table, clock, openChart and current from
// index.html, and ideaCard from suggest.js.
(() => {
  const {cutYears, yearLine, nameYears, fact, list, count} = ideaCard;
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #sellIntro{margin:0 0 8px;color:var(--dim)}
      #sellMsg{min-height:20px;color:var(--act)}
      #sellHead{font-size:18px;margin:8px 0}
      #sellRules ul{margin:4px 0 8px;padding-left:18px}
      #sellOut summary{cursor:pointer}
      #sellKeep :is(td,th):is(:first-child,:last-child){text-align:left}
      #sellRules,#sellRest{margin-top:12px}
      #sellRest .scroll{margin-top:8px}
    </style>
    <h2>Your stocks to consider selling</h2>
    <p id="sellIntro">Ideas to test with paper money, not advice. <span class="note">They come from simple rules that haven't been tested on past prices, and a stock can rise right after you sell it. Nothing is sold unless you press Sell.</span></p>
    <div id="sellMsg" role="status">Checking the stocks you own…</div>
    <div id="sellOut" hidden>
      <div id="sellHead"></div>
      <div id="sellList" class="ideaCards scroll" tabindex="0" role="region" aria-label="Your stocks to consider selling"></div>
      <div id="sellNote" class="note"></div>
      <details id="sellRules"><summary>How the rules work</summary><ul></ul></details>
      <details id="sellRest"><summary>Stocks you can keep</summary>
        <div class="scroll" tabindex="0" role="region" aria-label="Stocks you can keep"><table id="sellKeep"></table></div>
      </details>
    </div>`;
  $("panel-ideas").append(section);
  let latest = 0;    // so an older, slower reply can't replace a newer one

  function card(i) {
    const r = i.ratios, all = i.kind === "all";
    return `<article>
      <div class="top">
        <div><h3>${safe(i.name)} (${i.symbol})</h3><span class="dim">${safe(i.industry ? `${i.sector}, ${i.industry}` : i.sector)}</span></div>
        <div><div class="amount">Sell ${all ? `all ${count(i.shares, "share")}` : `${i.shares} of ${count(i.owned, "share")}`}, about ${accountMoney(i.proceeds)}</div>
          <span class="dim">${pct(i.weight)} of your account now${all ? "" : `, ${pct(i.weight_after)} after`}</span></div>
      </div>
      <dl>
        ${fact("Price", money(i.price, i.currency))}
        ${fact("Profit or loss on this sale", `<span class="${tone(i.gain)}">${signed(i.gain)}</span>`)}
        ${i.score == null ? "" : fact("Score", `${i.score} of 100`)}
        ${r ? fact("P/E", r.pe == null ? "n/a" : fixed(r.pe, 1)) + fact("Past year", change(r.year_change, 0)) + fact("Worst drop in the past year", pct(r.worst_drop, 0)) : ""}
      </dl>
      <div class="why">${list("Why sell", i.why, "")}${list("Why you might keep it", i.against, i.score == null ? "The rules can't score this stock, so look into it yourself" : "No check stood out", yearLine(i))}</div>
      ${i.calls ? `<p>You sold calls on ${i.symbol}. You may have to close those before you can sell these shares.</p>` : ""}
      <button class="plain" data-sell="${i.symbol}" data-shares="${i.shares}">Open chart and fill in ${count(i.shares, "share")}</button>
    </article>`;
  }

  function heading(r) {
    if (!r.owned) return "You don't own any stocks yet. Once you do, they are checked here.";
    if (r.ideas.length) return `${count(r.ideas.length, "stock")} to consider selling, out of the ${r.owned} you own.${r.ideas.length > 1 ? " Scroll to see them all." : ""} Selling would bring in about ${accountMoney(r.proceeds)}.`;
    if (r.failed.length === r.owned) return "Your stocks couldn't be checked, because Yahoo's data was unavailable.";
    return `Nothing to sell. The rules found no reason to sell ${r.failed.length ? "the stocks that could be checked" : r.owned === 1 ? "the stock you own" : `any of the ${r.owned} stocks you own`}.`;
  }

  let last = null;
  const range = timeRanges.make("sellIdeas", $("sellList"), {all: "1 year", label: "Small charts show", draw: () => draw(last)});
  function draw(r) {
    last = r;
    cutYears(range, r.ideas);
    const place = $("sellList").scrollTop;    // a refresh shouldn't move the list while it's being read
    $("sellHead").textContent = heading(r);
    $("sellList").innerHTML = r.ideas.map(card).join("");
    nameYears($("sellList"), r.ideas, range);
    $("sellList").hidden = !r.ideas.length;
    $("sellList").scrollTop = place;
    $("sellNote").textContent = `Updated at ${clock()}. Prices update every 3 minutes, and company figures every hour. The profit or loss is before tax, and Tax estimate in the Portfolio tab shows what a sale does to your tax.${r.failed.length ? ` Yahoo's data was unavailable for ${r.failed.join(", ")}.` : ""}`;
    const x = r.rules;
    $("sellRules").querySelector("ul").innerHTML = [
      `Sell all: the price is below its 200-day average and the stock scores below ${x.max_score} out of 100. Both must be true, so a good company in a dip and a weak one that is rising are kept.`,
      "The score uses the same checks as the ideas to buy: price compared with profit and cash flow, profit margin, sales growth, debt and price trend. A figure that Yahoo doesn't have is left out, so missing data is never a reason to sell.",
      `Sell part: one company is more than ${pct(x.trim_above, 0)} of your account. The amount brings it back to about ${pct(x.max_weight, 0)}, in whole shares.`,
      "Funds are left out, because they hold many companies. Real estate and utilities don't get a score, but can be too large a part of your account.",
      "The cutoffs are reasonable starting points and haven't been tested on past prices. The rules don't know why you bought a stock, what you paid, or the news."
    ].map(text => `<li>${text}</li>`).join("");
    $("sellRest").hidden = !r.keep.length;
    table($("sellKeep"), ["Stock", "Part of your account", "Score", "Why keep it"], r.keep.map(k =>
      `<tr><td>${safe(k.name)}${k.name === k.symbol ? "" : ` (${k.symbol})`}</td><td>${pct(k.weight)}</td><td>${k.score ?? "–"}</td><td>${safe(k.reason)}</td></tr>`), "");
    $("sellRules").hidden = !r.owned;
    $("sellOut").hidden = false;
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/sell-ideas");
      if (id !== latest) return;
      draw(r);
      $("sellMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("sellMsg").textContent = `Couldn't check your stocks at ${clock()}: ${e.message}`;
    }
  }

  $("sellList").onclick = async e => {
    const {sell, shares} = e.target.dataset;
    if (!sell) return;
    await openChart(sell);
    // Only once its chart is showing, because Sell trades the stock on the chart
    if (current === sell) $("qty").value = shares;
  };

  keepFresh(section, 3, update);
  document.addEventListener("traded", update);
  document.addEventListener("cashchanged", update);
  update();
})();
