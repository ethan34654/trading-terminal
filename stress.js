// Stress test: past crashes on today's holdings, and a fall you make up. Uses analytics.js, and $, api, table and tone from index.html.
(() => {
  const {add, day, pct, signed, notes, others} = analytics;
  const whole = n => accountMoney(n, 0);    // cents would look more exact than this is
  let data = null;

  const {box} = add({
    key: "stress", name: "Stress test",
    about: "What past crashes would do to what you hold today, and how your account could react to a fall you make up.",
    html: `
      <style>
        #stTable td:first-child{width:38%;min-width:170px}
        #stTable .inside td{padding:0 0 10px;border-bottom:1px solid var(--line)}
        #stTable .inside table{width:auto;min-width:min(420px,100%);margin-left:12px}
        #stTable .inside td td{padding:4px 12px 4px 0;border:0;width:auto;min-width:0}
        #stOut{border-left:3px solid var(--act);padding:2px 0 2px 10px;margin-top:12px}
      </style>
      <p class="anHead" id="stHead"></p>
      <h3>If a past crash happened again</h3>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Past crashes"><table id="stTable"></table></div>
      <h3>Make up a fall</h3>
      <div class="row anControls">
        <label>What falls<select id="stWhat"></select></label>
        <label><span>By <b id="stSize"></b></span><input type="range" id="stFall" min="5" max="80" step="5" value="20"></label>
      </div>
      <p id="stOut" role="status"></p>
      <div id="stNotes"></div>`,
    load: () => api("/api/stress"),
    draw
  });

  setup.later("stWhat");
  setup.boxes("stFall");

  function draw(r) {
    data = r;
    const worst = r.crashes.toSorted((a, b) => a.amount - b.amount)[0];
    $("stHead").textContent = worst.amount < 0 ? `Of these, “${worst.name}” would hit what you hold hardest: your account would lose about ${whole(-worst.amount)}, or ${pct(-worst.account)}.` : "None of these crashes would have cost today's holdings money.";
    table($("stTable"), ["Crash", "S&amp;P 500", "Your account", "Change", "S&amp;P 500 back at its high"], r.crashes.map((c, i) =>
      `<tr><td><button class="link" data-crash="${i}" aria-expanded="false">${c.name}</button><div class="anDim">${day(c.from)} to ${day(c.to)}${c.estimated ? `. ${pct(c.estimated, 0)} of ${r.others ? "your positions" : "your stocks"} estimated` : ""}</div></td>
        <td>${change(c.market)}</td><td>${change(c.account)}</td><td class="${tone(c.amount)}">${whole(c.amount)}</td><td>${c.back ? day(c.back) : "Not yet"}</td></tr>`));
    const picked = $("stWhat").value, sectors = [...new Set(r.holdings.map(h => h.sector).filter(Boolean))].sort(), stocks = [...new Set(r.holdings.map(h => h.stock).filter(Boolean))];
    graphs.add($("stTable").closest(".scroll,.wide") || $("stTable"), () => ({title: "Your stocks in past crashes", account: true, y: "Change of your account and of the S&P 500, %", chart: "bar", plot: [1, 2], source: `Yahoo Finance, up to ${day(r.to)}`,
      columns: [["Crash", "text"], ["S&P 500", "change"], ["Your account", "change"], [`Change, ${r.currency}`, "money"], ["From", "date"], ["To", "date"], ["S&P 500 back at its high", "date"], [`Part of your ${r.others ? "positions" : "stocks"} estimated`, "percent"]], rows: () => r.crashes.map(c => [c.name, c.market, c.account, c.amount, c.from, c.to, c.back, c.estimated])}));
    const group = (label, options) => {
      const g = Object.assign(document.createElement("optgroup"), {label});
      g.append(...options.map(([text, value]) => new Option(text, value)));
      return g;
    };
    $("stWhat").replaceChildren(new Option("The whole stock market", "market"), ...(stocks.length ? [group("One sector", sectors.map(s => [s, `sector:${s}`])), group("One stock", stocks.map(s => [s, `stock:${s}`]))] : []));
    if ([...$("stWhat").options].some(o => o.value === picked)) $("stWhat").value = picked;
    const guessed = [...new Set(r.holdings.filter(h => !h.measured).map(h => h.stock))];
    $("stNotes").innerHTML = notes([
      "Past crashes use each stock's real change between the S&P 500's high and low, with dividends. Click a crash to see every stock. Your own low could have come earlier or later.",
      ...(r.currency === "USD" && !r.converted ? [] : [`Everything is counted in ${r.currency} at the exchange rates of those days, ${r.currency === "USD" ? "also stocks from other countries" : "also the S&P 500. The day it was back at its high goes by the index itself, in US dollars"}.`]),
      "A stock that wasn't trading yet gets the market's fall times its beta, which is marked as estimated.",
      "Companies change. A stock that held up in 2008 can be the one that falls next time, and the next crash won't copy an old one.",
      `A made-up market fall moves each stock by its beta over the past two years. In real crashes stocks often fall together more than that.${guessed.length ? ` ${guessed.join(", ")} had too few prices for a beta, so it counts as 1.` : ""}`,
      `A made-up fall of one sector or stock moves nothing else. Your cash stays the same. Prices: Yahoo Finance, up to ${day(r.to)}.`,
      r.others && "Past crashes count bonds and options as if the whole crash came at once, so without the interest or the time in between. For these and short positions, the change is a part of what the position is worth now.", ...others(r)]);
    shock();
  }

  $("stTable").onclick = e => {
    const button = e.target.closest("[data-crash]");
    if (!button) return;
    const row = button.closest("tr"), open = button.ariaExpanded === "true";
    button.ariaExpanded = !open;
    if (open) return row.nextElementSibling.remove();
    row.insertAdjacentHTML("afterend", `<tr class="inside"><td colspan="5"><table>${data.crashes[button.dataset.crash].stocks.map(s =>
      `<tr><td>${safe(s.symbol)}</td><td class="${tone(s.amount)}">${s.change === null ? "" : signed(s.change)}</td><td>${whole(s.amount)}</td><td class="anDim">${s.estimated ? "Estimated" : ""}</td></tr>`).join("")}</table></td></tr>`);
  };

  function shock() {
    const fall = $("stFall").value / 100, [kind, name] = $("stWhat").value.split(/:(.*)/);
    $("stSize").textContent = pct(fall, 0);
    // An option doesn't follow its stock in a straight line. Its curve has what it gains at each of the moves in data.curve
    const gain = (h, move) => {
      if (!h.curve) return h.value * move;
      const i = Math.max(1, data.curve.findIndex(x => x >= move)), [a, b] = [data.curve[i - 1], data.curve[i]];
      return h.curve[i - 1] + (h.curve[i] - h.curve[i - 1]) * (move - a) / (b - a);
    };
    const falls = h => kind === "market" ? Math.max(-1, Math.min(1, h.beta * fall)) : (kind === "sector" ? h.sector : h.stock) === name ? fall : 0;
    const hit = data.holdings.map(h => ({...h, lost: falls(h) ? -gain(h, -falls(h)) : 0}))
      .filter(h => Math.abs(h.lost) > 0.005).sort((a, b) => b.lost - a.lost);
    const lost = hit.reduce((n, h) => n + h.lost, 0);
    $("stOut").textContent = `Your account would ${lost < 0 ? "gain" : "lose"} about ${whole(Math.abs(lost))}, or ${pct(Math.abs(lost) / data.total)}, and be worth ${whole(data.total - lost)}. ` +
      (hit.length > 1 ? `Most of it from ${hit.slice(0, 3).map(h => `${h.symbol} (${whole(h.lost)})`).join(", ")}.` : "");
  }
  box.querySelector(".anControls").oninput = shock;
})();
