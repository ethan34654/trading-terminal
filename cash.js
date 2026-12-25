// Cash: adding and withdrawing it, the dividends and interest paid into it, and how it adds up. Uses $, api, accountMoney, table, refresh and latestPortfolio from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #cashTop{display:flex;flex-wrap:wrap;gap:8px 48px;margin:14px 0 0}
      #cashSum{flex:1 1 300px;width:auto;max-width:460px;align-self:flex-start}
      #cashOver{flex:1 1 320px;min-width:0}
      #cashOver h3{margin:6px 0 4px}
      #cashChart{height:190px}
      #cashSum tr:last-child td{border-bottom:0;font-weight:600}
      #cashMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #cashBody h3{font-size:14px;margin:16px 0 4px}
      #cashBody .dim,#cashNote{color:var(--dim)}
      #cashNote p{margin:8px 0 0}
      #cashList td:nth-child(2),#cashList th:nth-child(2){text-align:left}
      #cashList td:not(:nth-child(2)){white-space:nowrap}
    </style>
    <h2>Cash and dividends</h2>
    <div id="cashBody" hidden>
      <div id="cashTop"><table id="cashSum" data-name="Where your cash comes from"></table>
        <div id="cashOver" hidden><h3>Your cash over time</h3><div id="cashChart"></div><div id="cashDay" class="read"></div></div></div>
      <h3 id="cashListTitle">Dividends, interest and cash changes</h3>
      <div class="scroll" tabindex="0" role="region" aria-labelledby="cashListTitle"><table id="cashList"></table></div>
    </div>
    <div id="cashNote" class="note">
      <p>Dividends are paid into your cash by themselves, before tax, on the ex-dividend date. Real companies pay days or weeks later, but free data often leaves out that date. You get a dividend if you owned the shares before that day, even if you have sold them since. Any that came up while the app was off are added the next time you open it.</p>
      <p>Cash you add or withdraw doesn't count as a profit or a loss.</p>
    </div>`;
  $("holdings").closest("section").after(section);
  // Next to the account's numbers, because this section starts folded.
  $("accountStats").insertAdjacentHTML("afterend", `
    <form id="cashForm" class="row" style="margin-top:12px">
      <label>Amount in ${shownPortfolio.currency}<input id="cashAmount" type="number" min="0.01" max="1000000000" step="0.01" required placeholder="e.g. 5000"></label>
      <button name="kind" value="add" class="plain">Add cash</button>
      <button name="kind" value="remove" class="plain">Withdraw cash</button>
    </form>
    <div id="cashMsg" role="status"></div>`);

  const perShare = n => accountMoney(n, 6);

  // The cash at the end of every day since the day before it first changed. The chart spaces its points evenly, so days without a change count too
  let chart, line, days = new Map(), all = [];
  const range = timeRanges.make("cash", $("cashChart"), {all: "Since your cash first changed", few: "Shorter ranges appear as your history grows.", draw: () => draw()});
  function everyDay(p) {
    all = [];
    if (!p.cash_days.length) return;
    const changed = new Map(p.cash_days), today = new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"});
    const at = new Date(p.cash_days[0][0] + "T00:00Z"), last = [today, p.cash_days.at(-1)[0]].sort()[1];
    at.setUTCDate(at.getUTCDate() - 1);
    let cash = p.start;
    for (let date; (date = at.toISOString().slice(0, 10)) <= last; at.setUTCDate(at.getUTCDate() + 1)) all.push([date, cash = changed.get(date) ?? cash]);
  }
  function drawChart() {
    $("cashOver").hidden = !all.length;
    if (!all.length) return;
    if (!chart) {
      chart = newChart($("cashChart"), {label: "Your cash at the end of each day", axis: n => money(n, 0), rightPriceScale: {entireTextOnly: true}});
      line = chart.addLineSeries({color: "#c98500", lineWidth: 2, lineType: 1, priceLineVisible: false, priceFormat: {type: "price", precision: 0, minMove: 1}});    // 1: in steps
      chart.subscribeCrosshairMove(e => showDay(e.time));
    }
    line.setData([...days].map(([time, value]) => ({time, value})));
    chart.timeScale().fitContent();
    graphs.add($("cashChart"), () => graphs.lines({title: `Your cash at the end of each day${range.past && `, ${range.past}`}`, account: true, y: `Cash, ${shownPortfolio.currency}`, kind: "money"}, [{name: "Cash", points: [...days]}]));
    showDay();
  }
  const showDay = date => $("cashDay").textContent = days.has(date) ? `${day(date)}: ${money(days.get(date))} in cash` : "Point at the chart to see a day's cash.";

  function draw() {
    const p = latestPortfolio;
    everyDay(p);
    days = new Map(range.cut(all));
    // A range starts with the cash at the end of its first day, and the table and the list count what moved it after that
    const part = range.used !== "all", first = part ? [...days][0] : ["", p.start], inRange = x => x.date > first[0];
    const moved = what => p.cash_parts.reduce((sum, [date, name, amount]) => name === what && date > first[0] ? sum + amount : sum, 0);
    const rows = [[part ? `Cash on ${day(first[0])}` : "Starting cash", money(first[1])], ["Added", signed(moved("added"))], ["Withdrawn", signed(moved("withdrawn"))],
      ["Dividends", signed(moved("dividends"))], ["Spent on shares", signed(moved("bought"))], ["From selling shares", signed(moved("sold"))],
      ...(p.other_trades.length || p.bond_trades.length || p.currency_trades.length ? [["Short sales, minus buying back", signed(moved("shorts"))], ["Options sold, minus bought", signed(moved("options"))], ["Dividends owed on short positions", signed(moved("owed"))],
        ["Bonds sold or paid back, minus bought", signed(moved("bonds"))], ["Interest from bonds", signed(moved("interest"))], ["From other currencies, minus put into them", signed(moved("currencies"))]].filter((_, i) => moved(["shorts", "options", "owed", "bonds", "interest", "currencies"][i])) : []),
      ["Cash now", money(p.cash)]];
    $("cashSum").innerHTML = rows.map(([name, value]) => `<tr><td>${name}</td><td>${value}</td></tr>`).join("");
    const list = [
      ...p.dividends.map(d => ({...d, what: `Dividend from ${d.symbol} <span class="dim">${d.shares.toLocaleString("en-US")} ${d.shares === 1 ? "share" : "shares"} at ${perShare(d.per_share)}</span>`})),
      ...p.cash_changes.map(c => ({...c, what: c.amount > 0 ? "You added cash" : "You withdrew cash"})),
      ...p.owed.map(d => ({...d, what: `Dividend you owed on ${d.symbol} <span class="dim">short ${d.shares.toLocaleString("en-US")} ${d.shares === 1 ? "share" : "shares"} at ${perShare(d.per_share)}</span>`})),
      ...p.interest.map(x => ({...x, what: `Interest from ${safe(x.name)}`})), ...p.repaid.map(x => ({...x, what: `${safe(x.name)} was paid back`})),
    ].filter(inRange).reverse().sort((a, b) => a.date < b.date ? 1 : a.date > b.date ? -1 : 0);
    table($("cashList"), ["Date", "What", "Amount"],
      list.map(x => `<tr><td>${day(x.date)}</td><td>${x.what}</td><td>${signed(x.amount)}</td></tr>`),
      part ? `Nothing ${range.used === "ytd" ? "" : "in "}${range.past}.` : "Nothing yet. Dividends and interest show up here once a stock or bond you own pays them.");
    $("cashBody").hidden = false;
    drawChart();    // after the box shows, because the chart fits its lines to it
  }

  $("cashForm").onsubmit = async e => {
    e.preventDefault();
    const buttons = e.target.querySelectorAll("button"), kind = e.submitter?.value || "add";
    buttons.forEach(b => b.disabled = true);    // so a double click can't add it twice
    $("cashMsg").textContent = kind === "add" ? "Adding…" : "Withdrawing…";
    try {
      const {amount} = await api("/api/cash", {kind, amount: Number($("cashAmount").value)});
      $("cashMsg").textContent = `${amount > 0 ? "Added" : "Withdrew"} ${money(Math.abs(amount))}.`;
      $("cashAmount").value = "";
      refresh();
      document.dispatchEvent(new Event("cashchanged"));    // performance.js, risk.js, metrics.js and suggest.js listen for this
    } catch (e) {
      $("cashMsg").textContent = e.message;
    }
    buttons.forEach(b => b.disabled = false);
  };
  document.addEventListener("portfolio", draw);
  if (latestPortfolio) draw();    // it can load before this script does
})();
