// Liquidity risk: how long selling would take, and what it could cost. Uses analytics.js, and $, api and table from index.html.
(() => {
  const {add, day, pct, notes, leftOut, stat, method} = analytics;
  const whole = n => accountMoney(n, 0);
  const short = n => currencySign(shownPortfolio.currency) + new Intl.NumberFormat("en-US", {notation: "compact", maximumSignificantDigits: 3}).format(n);
  const HOURS = 6.5;    // in a trading day
  const TONE = {"Very easy": "up", Easy: "up", Slow: "warn", Hard: "down"};
  let data = null;

  function time(days) {
    const minutes = days * HOURS * 60;
    if (minutes < 1) return "under a minute";
    if (minutes < 90) return `${Math.round(minutes)} min`;
    if (days < 1) return `${fixed(days * HOURS, 1)} hours`;
    return days > 2520 ? "over 10 years" : days >= 9.95 ? `${Math.round(days).toLocaleString("en-US")} days` : `${fixed(days, 1)} days`;
  }
  const cost = part => part > 0 && part < 0.0001 ? "under 0.01%" : pct(part, part < 0.01 ? 2 : 1);
  const cents = n => n < 1 ? "under " + accountMoney(1, 0) : whole(n);
  // One color that gets stronger from an hour to a year
  const shade = days => `background:color-mix(in srgb,var(--down) ${Math.round(Math.min(Math.max((Math.log10(days * HOURS)) / Math.log10(252 * HOURS), 0), 1) * 45)}%,transparent)`;

  const view = add({
    key: "liquidity", name: "Liquidity",
    about: "How long it would take to sell what you hold without pushing the price down much, and what the selling itself could cost, on ordinary days and in a crisis.",
    controls: `<div class="row anControls">
      <label>Your part of each day's trading<select id="lqShare"><option value="0.05">5%, very careful</option><option value="0.1" selected>10%, usual</option><option value="0.2">20%, in a hurry</option></select></label>
      <label>Size of the account<select id="lqSize"></select></label>
    </div>`,
    html: `
      <style>
        #lqSizes td+td{min-width:88px}
        #lqSizes tr.now td:first-child{font-weight:600;color:var(--act)}
        #lqSizes small{display:block}
        .lqTag{display:inline-block;padding:0 8px;border:1px solid currentColor;border-radius:9px;font-size:12px}
        .lqTag.warn{color:var(--act)}
      </style>
      <p class="anHead" id="lqHead"></p>
      <div class="anStats" id="lqStats"></div>
      <h3 id="lqTitle"></h3>
      <div class="scroll" tabindex="0" role="region" aria-labelledby="lqTitle"><table id="lqTable"></table></div>
      <h3>If your account were larger</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Time and cost of selling by size of the account"><table id="lqSizes"></table></div>
      <div id="lqNotes"></div>`,
    load: () => api(`/api/liquidity?share=${$("lqShare").value}`),
    draw(r) {
      data = r;
      const picked = $("lqSize").value || "1";
      $("lqSize").replaceChildren(...r.sizes.map(s => new Option(s.size === 1 ? "Yours now" : `${s.size.toLocaleString("en-US")} times yours`, s.size)));
      $("lqSize").value = picked;
      drawSize();
      table($("lqSizes"), ["Money in stocks", ...r.sizes[0].markets.map(m => m.name)], r.sizes.map(s =>
        `<tr class="${s.size === 1 ? "now" : ""}"><td>${short(s.value)}${s.size === 1 ? " (yours)" : ""}</td>${s.markets.map(m => `<td style="${shade(m.days)}">${time(m.days)}<small>costs ${cost(m.cost)}</small></td>`).join("")}</tr>`));
      graphs.add($("lqSizes").closest(".scroll,.wide") || $("lqSizes"), () => ({title: "Time and cost of selling everything, by size of the account", account: true, y: "Trading days, and cost as % of what you sell", chart: "line", plot: r.sizes[0].markets.map((_, i) => 2 * i + 1), source: `Yahoo Finance, up to ${day(r.to)}, worked out by this app`,
        columns: [["Money in stocks", "money"], ...r.sizes[0].markets.flatMap(m => [[`${m.name}: trading days`, "ratio"], [`${m.name}: cost`, "yield"]])], rows: () => r.sizes.map(s => [s.value, ...s.markets.flatMap(m => [m.days, m.cost])])}));
      $("lqNotes").innerHTML = notes([
        `The time is for the slowest stock, when you are ${pct(r.share, 0)} of its trading each day. In a crisis it counts half of that, because fewer people want to buy.`,
        "The cost is an estimate of how far your own selling would push the price down: a day's volatility times the square root of your part of the day's trading. The gap between buying and selling prices isn't in free data and comes on top. It is tiny for large companies and can be 1% or more for very small ones.",
        `A crisis combines the trading of the quietest days of the past year with the wildest month each stock had in up to 10 years. ${r.sizes[0].stocks.some(s => s.fund) ? "Funds can be easier to sell than their own trading shows, because banks can trade what is inside them." : ""}`,
        `Paper trades in this app fill at once at the latest price, so this only matters for real money. Prices and volume: Yahoo Finance, up to ${day(r.to)}. Without your cash.`, leftOut(r)]) + method(r.method);
    }
  });
  setup.boxes("lqShare");
  setup.later("lqSize");
  $("lqShare").onchange = view.update;
  $("lqSize").onchange = () => { if (data) drawSize(); };

  function drawSize() {
    const r = data, s = r.sizes.find(s => s.size === Number($("lqSize").value)), [ordinary, , crisis] = s.markets;
    const who = s.size === 1 ? "all your stocks" : `an account ${s.size.toLocaleString("en-US")} times yours`;
    $("lqHead").textContent = `Selling ${who} would take ${time(ordinary.days)} on an ordinary day and ${time(crisis.days)} in a crisis. ${s.stocks.length > 1 ? `${ordinary.slowest} is the slowest to sell.` : ""}`;
    const room = r.room * r.sizes[0].value;
    $("lqStats").innerHTML = [
      ["Sold within a day", pct(ordinary.in_a_day, 0), `of your money in stocks. In a crisis: ${pct(crisis.in_a_day, 0)}`],
      ["Cost on an ordinary day", cents(ordinary.money), `${cost(ordinary.cost)} of what you sell`],
      ["Cost in a crisis", cents(crisis.money), `${cost(crisis.cost)} of what you sell, on top of the fall itself`],
      r.room >= 1 ? ["Room to grow", short(room), `in stocks, before selling everything takes more than an ordinary day (${r.room >= 10 ? Math.round(r.room).toLocaleString("en-US") : fixed(r.room, 1)} times now)`]
        : ["Sells within a day up to", short(room), "in stocks, split as they are now"],
    ].map(stat).join("");
    $("lqTitle").textContent = `Each stock${s.size === 1 ? "" : `, at ${s.size.toLocaleString("en-US")} times your account`}`;
    table($("lqTable"), ["Stock", "How easy", "You own", "Traded on an ordinary day", "Your part of it", "Time to sell", "In a crisis", "Cost", "In a crisis"], s.stocks.map(x => {
      const {ordinary: a, crisis: c} = x.markets;
      return `<tr><td>${x.symbol}</td><td><span class="lqTag ${TONE[x.grade]}">${x.grade}</span></td><td>${short(x.value)}</td><td>${short(x.volume)}</td><td>${cost(x.part_of_day)}</td><td>${time(a.days)}</td><td style="${shade(c.days)}">${time(c.days)}</td><td>${cost(a.cost)}</td><td>${cost(c.cost)}</td></tr>`;
    }));
  }
})();
