// Tax-loss harvesting simulator. Uses analytics.js, the answers saved by tax.js, and $, api and table from index.html.
(() => {
  const {add, day, notes, stat} = analytics;
  let picked = null;      // the ticked stocks, or null for every stock at a loss
  let answers = "";       // the tax answers that picked belongs to

  const view = add({
    key: "harvest", name: "Tax-loss harvesting",
    about: "Selling a stock at a loss can lower the tax on your gains. This finds your holdings at a loss and works out what selling them now would do. It never trades.",
    html: `
      <style>
        #thTable td:first-child label{display:flex;gap:8px;align-items:center;cursor:pointer}
        #thTable input{accent-color:var(--act);width:16px;height:16px;padding:0}
      </style>
      <p class="anHead" id="thHead"></p>
      <div class="anStats" id="thStats"></div>
      <div class="scroll" tabindex="0" role="region" aria-label="Holdings at a loss"><table id="thTable"></table></div>
      <div id="thNotes"></div>`,
    async load() {
      const home = JSON.parse(localStorage.getItem("taxHome") || "{}");
      if (!home.country || !home.answers?.[home.country]) throw new Error("This needs to know where you pay tax. Choose your country under Tax estimate on this tab and click Estimate my tax, then open this again.");
      const query = new URLSearchParams({country: home.country, ...home.answers[home.country]});
      if (String(query) !== answers) [answers, picked] = [String(query), null];
      if (picked) query.set("picked", [...picked].join());
      return api(`/api/harvest?${query}`);
    },
    draw(r) {
      const cash = n => (Math.abs(n) < 0.005 ? 0 : n).toLocaleString(r.currency === "INR" ? "en-IN" : "en-US", {style: "currency", currency: r.currency});
      const net = n => `${n < 0 ? "Loss" : "Gain"} of ${cash(Math.abs(n))}`, all = r.stocks.length;
      const denied = r.stocks.filter(s => s.denied > 0.005);
      $("thHead").textContent = !all ? "None of your holdings is at a loss right now, so there is nothing to harvest."
        : !r.picked.length ? "Tick a stock to see what selling it would do."
        : r.saved > 0.005 ? `Selling ${r.picked.length === 1 ? r.picked[0] : `these ${r.picked.length} stocks`} now would lower your ${r.label} tax by about ${cash(r.saved)}.`
        : r.after.losses_left > r.before.losses_left + 0.005 ? `It wouldn't lower your ${r.label} tax, but it would leave ${cash(r.after.losses_left)} of losses to use against later gains.`
        : `Selling these wouldn't change your ${r.label} tax.`;
      $("thStats").innerHTML = !all ? "" : [
        [`Realized in ${r.label} so far`, net(r.before.net), `tax on it ${cash(r.before.gains_tax)}`],
        ["After these sales", net(r.after.net), `tax on it ${cash(r.after.gains_tax)}`],
        ["Losses left for later years", cash(r.after.losses_left), "they can lower tax on future gains"],
      ].map(stat).join("");
      const focused = document.activeElement?.dataset.harvest;
      table($("thTable"), ["Sell", "Shares", "Worth now", "Cost", "Loss", ...(r.terms ? ["Held"] : [])], r.stocks.map(s =>
        `<tr><td><label><input type="checkbox" data-harvest="${s.symbol}" ${r.picked.includes(s.symbol) ? "checked" : ""}>${s.symbol}</label></td><td>${s.qty.toLocaleString("en-US")}</td><td>${cash(s.proceeds)}</td><td>${cash(s.cost)}</td>
          <td>${cash(s.loss)}${s.denied > 0.005 ? `<div class="anDim">${cash(s.denied)} doesn't count yet</div>` : ""}</td>${r.terms ? `<td>${s.short && s.long ? "Mixed" : s.long ? "Long-term" : "Short-term"}</td>` : ""}</tr>`), "No holdings at a loss.");
      if (focused) $("thTable").querySelector(`[data-harvest="${focused}"]`)?.focus();
      const until = r.stocks.find(s => s.watch_until)?.watch_until;
      $("thNotes").innerHTML = notes([
        r.winners.length && all && `If you also want to sell a stock at a gain, a loss can cover it. Your biggest gains now: ${r.winners.filter(w => w.gain > 0.005).slice(0, 3).map(w => `${w.symbol} ${cash(w.gain)}`).join(", ")}.`,
        denied.length && `Part of the loss on ${denied.map(s => s.symbol).join(", ")} doesn't count yet, because you bought shares in the past 30 days.`,
        until && `${r.watch.replace("{symbol}", "the same stock").replace("{date}", day(until))}. People often hold a different company or fund in the meantime, so they stay invested.`,
        "This mostly delays tax. New shares bought later at a lower price will have a bigger gain when you sell them.",
        `It uses the rules for ${r.country} and your answers from the Tax estimate, and assumes a regular, taxable account.${r.currency === "USD" ? "" : ` Amounts are in ${r.currency}, with each trade at that day's exchange rate, so they differ from the profit in US dollars.`}`,
        "Prices: Yahoo Finance, the latest it has. This is a learning tool, not tax advice."]);
    }
  });
  $("thTable").onchange = () => {
    picked = new Set([...$("thTable").querySelectorAll("input:checked")].map(b => b.dataset.harvest));
    view.update();
  };
  document.addEventListener("traded", () => { picked = null; }, true);    // before analytics.js asks again
  $("taxForm").addEventListener("submit", () => setTimeout(view.refresh));    // tax.js saves the new answers first
})();
