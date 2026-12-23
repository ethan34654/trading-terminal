// Cash: adding and withdrawing it, the dividends paid into it, and how it adds up. Uses $, api, accountMoney, table, refresh and latestPortfolio from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #cashSum{max-width:460px;margin:14px 0 0}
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
      <table id="cashSum"></table>
      <h3 id="cashListTitle">Dividends and cash changes</h3>
      <div class="scroll" tabindex="0" role="region" aria-labelledby="cashListTitle"><table id="cashList"></table></div>
    </div>
    <div id="cashNote" class="note">
      <p>Dividends are paid into your cash by themselves, before tax, on the ex-dividend date. Real companies pay days or weeks later, but free data often leaves out that date. You get a dividend if you owned the shares before that day, even if you have sold them since. Any that came up while the app was off are added the next time you open it.</p>
      <p>Cash you add or withdraw doesn't count as a profit or a loss.</p>
    </div>`;
  $("holdings").closest("section").after(section);
  // Next to the account's numbers, because this section starts folded. The AutoTrader has the same form
  $("accountStats").insertAdjacentHTML("afterend", `
    <form id="cashForm" class="row" style="margin-top:12px">
      <label>Amount in ${shownPortfolio.currency}<input id="cashAmount" type="number" min="0.01" max="1000000000" step="0.01" required placeholder="e.g. 5000"></label>
      <button name="kind" value="add" class="plain">Add cash</button>
      <button name="kind" value="remove" class="plain">Withdraw cash</button>
    </form>
    <div id="cashMsg" role="status"></div>`);

  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const perShare = n => accountMoney(n, 6);
  const total = list => list.reduce((sum, x) => sum + x.amount, 0);
  const signed = n => (n > 0 ? "+" : "") + money(n);

  function draw() {
    const p = latestPortfolio;
    const added = p.cash_changes.filter(c => c.amount > 0), removed = p.cash_changes.filter(c => c.amount < 0);
    const rows = [["Starting cash", money(p.start)], ["Added", signed(total(added))], ["Withdrawn", signed(total(removed))],
      ["Dividends", signed(total(p.dividends))], ["Spent on shares", signed(-p.bought || 0)], ["From selling shares", signed(p.sold)],
      ["Cash now", money(p.cash)]];
    $("cashSum").innerHTML = rows.map(([name, value]) => `<tr><td>${name}</td><td>${value}</td></tr>`).join("");
    const list = [
      ...p.dividends.map(d => ({...d, what: `Dividend from ${d.symbol} <span class="dim">${d.shares.toLocaleString("en-US")} ${d.shares === 1 ? "share" : "shares"} at ${perShare(d.per_share)}</span>`})),
      ...p.cash_changes.map(c => ({...c, what: c.amount > 0 ? "You added cash" : "You withdrew cash"})),
    ].reverse().sort((a, b) => a.date < b.date ? 1 : a.date > b.date ? -1 : 0);
    table($("cashList"), ["Date", "What", "Amount"],
      list.map(x => `<tr><td>${day(x.date)}</td><td>${x.what}</td><td>${signed(x.amount)}</td></tr>`),
      "Nothing yet. Dividends show up here once a stock you own pays one.");
    $("cashBody").hidden = false;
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
