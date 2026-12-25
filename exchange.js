// Buying and selling single bonds, exchanging money into other currencies, and the list of both in the Portfolio tab.
// Uses paper.ticket from positions.js, and $, api, money, accountMoney, signed, tone, table, day, tradeTime, fixed, safe, latestPortfolio,
// shownPortfolio, goToTab and bringUp from index.html.
const exchange = (() => {
  const home = shownPortfolio.currency;
  const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
  const whole = (n, currency) => money(n, currency).replace(/\.00$/, "");    // face values are round
  const rateText = n => n.toLocaleString("en-US", n < 20 ? {minimumFractionDigits: 4, maximumFractionDigits: n < 0.1 ? 6 : 4} : {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const smallest = kind => ["treasury", "tips"].includes(kind) ? 100 : 1000;    // as in bond_positions.py
  const style = document.createElement("style");
  style.textContent = `
    .exchangeBox{margin:12px 0;padding:4px 14px 12px;border:1px solid var(--act);border-radius:6px}
    .exchangeBox h3{margin:10px 0 4px}
    .exchangeBox label{display:grid;gap:4px;color:var(--dim)}
    .exchangeBox .row{align-items:end}
    #holdOwn .wide{overflow-x:auto}
    #holdOwn h3{margin:16px 0 4px}
    #holdOwn td small{display:block;color:var(--dim)}
    #holdBonds{min-width:980px}#holdMoney{min-width:640px}#holdPast{min-width:680px}
    #holdBonds td:first-child{max-width:250px}#holdBonds .link{text-align:left}
    #holdPast :is(th,td):nth-child(2){text-align:left}
    #cashByCurrency{margin:16px 0}#cashByCurrency .wide{overflow-x:auto}#cashByCurrency td small{display:block;color:var(--dim)}#cashByCurrency .sum td{font-weight:600}#cashByCurrency h3{margin:0 0 4px}
    #holdQty{width:140px}
    #exMsg{min-height:20px;margin:8px 0 0;color:var(--dim)}`;
  document.head.append(style);

  // ---------------------------------------------------------------- what a trade does, in words
  function bondText(r) {
    const abroad = r.currency !== home, buying = r.side === "buy", own = r.value / r.rate;
    const grown = r.factor !== 1 ? `, all times ${fixed(r.factor, 4)} for the inflation since it came out` : "";
    const lines = [`${buying ? "Buying" : "Selling"} ${whole(r.face, r.currency)} of face value ${buying ? "costs" : "brings in"} ${money(own, r.currency)}${abroad ? `, which is ${accountMoney(r.value)}` : ""}.`,
      `For each 100 of face value that is a price of ${fixed(r.price, 2)}, plus ${fixed(r.accrued, 2)} of interest since the last coupon${grown}.`];
    if (buying) lines.push(r.next_amount > 0.005 ? `It pays ${money(r.next_amount, r.currency)} on ${day(r.next)}, then every six months, and ${r.kind === "tips" ? "the face value with the inflation until then" : `the ${whole(r.face, r.currency)}`} back on ${day(r.maturity)}.${r.kind === "tips" ? " The payments grow with inflation." : ""}`
      : `It pays no interest. You get the ${whole(r.face, r.currency)} back on ${day(r.maturity)}.`);
    else lines.push(`${outcome(r.profit, "This ends that part of the bond")} The interest you received isn't counted in that.`);
    lines.push(`The price is the one of ${day(r.price_date)}, carried on to today.`, freeCash(r));
    return lines;
  }
  const outcome = (n, start) => `${start} ${Math.abs(n) < 0.005 ? "without a profit or a loss" : `with a ${n < 0 ? "loss" : "profit"} of ${accountMoney(Math.abs(n))}`}.`;
  const freeCash = r => Math.abs(r.free - r.free_before) < 0.005 ? "" : `Your free cash goes from ${accountMoney(r.free_before)} to ${accountMoney(r.free)}.`;
  function exchangeText(r) {
    return [`You give ${money(r.sold_amount, r.sold)} and get ${money(r.bought_amount, r.bought)}.`, `1 ${r.sold} is ${rateText(r.rate)} ${r.bought} now, and 1 ${r.bought} is ${rateText(1 / r.rate)} ${r.sold}.`,
      Math.abs(r.profit) < 0.005 ? "" : outcome(r.profit, `This ends that part of your ${r.sold}`), freeCash(r)];
  }
  const bondDone = r => `${r.side === "buy" ? "Bought" : "Sold"} ${whole(r.face, r.currency)} of face value of ${r.name} for ${accountMoney(r.value)}.`;
  const exchangeDone = r => `Exchanged ${money(r.sold_amount, r.sold)} for ${money(r.bought_amount, r.bought)}.`;
  const bondOrder = (id, side, face, currency) => ({path: "/api/bonds/trade", body: {id, side, face}, button: `${side === "buy" ? "Buy" : "Sell"} ${whole(face, currency)} of face value`, text: bondText, done: bondDone});
  const exchangeOrder = body => ({path: "/api/currencies/exchange", body, button: "Exchange", text: exchangeText, done: exchangeDone});

  // ---------------------------------------------------------------- buying a bond, in the calculator of the Bonds tab
  let buying = 0;
  async function buyBox(place, b) {
    const id = ++buying;
    place.innerHTML = `<div class="exchangeBox"><h3>Buy this bond with paper money</h3><div data-in role="status">Checking whether it can be bought…</div></div>`;
    const inside = place.querySelector("[data-in]");
    let r;
    try {
      r = await api(`/api/bonds/tradable/${encodeURIComponent(b.id)}`);
    } catch (e) {
      if (id === buying) inside.textContent = `Couldn't check whether it can be bought: ${e.message}`;
      return;
    }
    if (id !== buying) return;
    if (r.problem) return inside.textContent = /[.!?]$/.test(r.problem) ? r.problem : `${r.problem}.`;
    const mine = () => latestPortfolio?.bonds.find(x => x.id === b.id);
    inside.removeAttribute("role");
    inside.innerHTML = `<div class="row"><label>Face value, ${b.currency}<input type="number" min="${r.step}" step="${r.step}" value="${Math.max(10000, r.step)}" style="width:140px"></label><span class="hint">In steps of ${whole(r.step, b.currency)}</span></div><p data-have></p><div data-ticket></div>`;
    const input = inside.querySelector("input"), t = paper.ticket(inside.querySelector("[data-ticket]"));
    const have = () => { const m = mine(); inside.querySelector("[data-have]").textContent = m ? `You own ${whole(m.face, m.currency)} of face value of it. You can sell it on the Portfolio tab, under Bonds and currencies.` : ""; };
    let wait;
    const show = () => {
      const face = Number(input.value);
      if (!(face > 0) || face % r.step) return t.clear(`Enter a face value in steps of ${whole(r.step, b.currency)}.`);
      t.show(bondOrder(b.id, "buy", face, b.currency));
    };
    input.oninput = () => { t.clear(); clearTimeout(wait); wait = setTimeout(show, 250); };
    // The box is replaced with the next bond, so it stops listening then
    const follow = () => { if (inside.isConnected) have(); else document.removeEventListener("portfolio", follow); };
    document.addEventListener("portfolio", follow);
    have();
    show();
  }

  // ---------------------------------------------------------------- exchanging money, in the Currencies tab
  const box = document.createElement("section");
  box.id = "exSection";
  box.innerHTML = `
    <h2>Exchange money</h2>
    <p>Hold paper money in other currencies. It gains when a currency rises against your portfolio's, and loses when it falls.</p>
    <p id="exHave"></p>
    <form class="row" id="exForm">
      <label>Amount<input id="exAmount" type="number" min="0" step="any" value="1000" required style="width:140px"></label>
      <label>That is what you<select id="exOf"><option value="sell">give</option><option value="buy">get</option></select></label>
      <label>You give<select id="exSell"></select></label>
      <button type="button" class="plain" id="exSwap">Swap</button>
      <label>You get<select id="exBuy"></select></label>
    </form>
    <div id="exTicket"></div>
    <div id="exMsg" role="status">Loading the currencies…</div>
    <p class="note">Exchanges use Yahoo's latest rate, without a fee. Banks and brokers add a margin, often 0.1% to 3%. You can only give money that you have, so you can't bet on a currency falling with borrowed money. Money in other currencies earns no interest here, just like your cash.</p>
    <p class="note">You can pay for a stock with money you hold in its currency: pick it next to the Buy button on the Trade tab. Bonds, orders that wait for a price, and dividends use the cash in your portfolio's currency.</p>`;
  $("fmMineMsg").closest("section").after(box);
  const swap = paper.ticket($("exTicket"));
  let swapWait, filled = false;
  function showSwap(keepMessage = false) {
    const amount = Number($("exAmount").value), sell = $("exSell").value, buy = $("exBuy").value;
    if (!filled) return;
    if (!(amount > 0)) return swap.clear("Enter an amount.");
    if (sell === buy) return swap.clear("Pick two different currencies.");
    swap.show(exchangeOrder({sell, buy, amount, of: $("exOf").value}), keepMessage);
  }
  async function fill() {
    if (filled || !$("panel-currencies").classList.contains("open")) return;
    try {
      const {names} = await api("/api/currencies");
      if (filled) return;
      const options = Object.entries(names).sort((a, b) => a[1].localeCompare(b[1])).map(([code, name]) => [`${name} (${code})`, code]);
      for (const [name, value] of [["exSell", home], ["exBuy", home === "EUR" ? "USD" : "EUR"]]) {
        $(name).replaceChildren(...options.map(o => new Option(...o)));
        $(name).value = value;
      }
      filled = true;
      $("exMsg").textContent = "";
      showSwap();
    } catch (e) {
      $("exMsg").textContent = `Couldn't load the currencies: ${e.message}`;
    }
  }
  function drawHave() {
    const p = latestPortfolio;
    $("exHave").textContent = `You have ${accountMoney(p.free)} of free cash${p.currencies.length ? `, and ${p.currencies.map(c => money(c.amount, c.currency)).join(", ")}` : ""}.`;
  }
  $("exForm").onsubmit = e => { e.preventDefault(); showSwap(); };
  $("exForm").oninput = () => { swap.clear(); clearTimeout(swapWait); swapWait = setTimeout(showSwap, 250); };
  $("exSwap").onclick = () => {
    [$("exSell").value, $("exBuy").value] = [$("exBuy").value, $("exSell").value];
    showSwap();
  };
  addEventListener("hashchange", () => setTimeout(fill));
  setTimeout(fill);

  // ---------------------------------------------------------------- the list in the Portfolio tab
  const section = document.createElement("section");
  section.id = "holdOwn";
  section.innerHTML = `
    <h2>Bonds and currencies</h2>
    <p>Single bonds, and money in other currencies, all with paper money. <button type="button" class="link" data-go="bonds">Find a bond to buy</button> or <button type="button" class="link" data-go="currencies">exchange money</button>.</p>
    <div id="holdStats" class="facts" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr))" hidden></div>
    <div id="holdTables"></div>
    <div id="holdAct" class="exchangeBox" hidden><h3 id="holdActTitle"></h3>
      <div class="row"><label><span id="holdQtyName"></span><input id="holdQty" type="number" min="0" step="any"></label><button type="button" class="plain" id="holdCancel">Never mind</button></div>
      <div id="holdTicket"></div></div>
    <div id="holdMsg" role="status"></div>
    <details id="holdOld" hidden><summary>Every bond and currency trade, and what your bonds paid</summary><div class="scroll" tabindex="0" role="region" aria-label="Every bond and currency trade"><table id="holdPast"></table></div></details>
    <ul class="note">
      <li>Free prices of bonds come out once a day. So a bond trades at the price of the last evening from iShares, carried on to today, plus the interest since the last coupon. There is no fee and no gap between buying and selling prices. Real brokers take a bit of the price instead, often 0.1% to 1%.</li>
      <li>Interest comes into your cash by itself, twice a year, and so does the face value at the end, also if the app was off that day. Interest in another currency is converted at that day's rate.</li>
      <li>The issuer always pays in full and on time here, and never pays back early. Many real company bonds can be paid back early, and a few issuers go bankrupt.</li>
      <li>iShares stops listing most bonds in their last year. Yours then keeps the yield it had, so its price moves towards 100 until it is paid back. You can still sell it.</li>
      <li>For inflation-protected Treasuries you type the face value they came out with. Its growth with US inflation is part of the price, the interest and what you get back.</li>
    </ul>`;
  $("holdings").closest("section").after(section);
  const act = paper.ticket($("holdTicket"));
  let acting = null, wait;

  // All cash by currency, below the box for adding cash in Holdings
  const cashBox = Object.assign(document.createElement("div"), {id: "cashByCurrency", hidden: true});
  cashBox.innerHTML = `<h3>Your cash by currency</h3><div class="wide"><table id="cashCurrencies"></table></div><p class="hint"><button type="button" class="link">Exchange money</button></p>`;
  $("cashMsg").after(cashBox);
  cashBox.querySelector("button").onclick = () => { goToTab("currencies"); setTimeout(() => bringUp(box, {behavior: "smooth"})); };
  function drawCash(p) {
    cashBox.hidden = !p.currencies.length;
    if (cashBox.hidden) return;
    const all = p.cash + p.currency_value, part = n => all > 0 ? pct(n / all) : "n/a";
    const row = (name, amount, rate, value) => `<tr><td>${name}</td><td>${amount}</td><td>${rate}</td><td>${accountMoney(value)}</td><td>${part(value)}</td></tr>`;
    const main = new Intl.DisplayNames("en-US", {type: "currency"}).of(home).replace(/ \S+$/, last => last.toLowerCase());
    table($("cashCurrencies"), ["Currency", "Amount", `Rate, ${home}`, "Worth", "Part of your cash"], [row(`${main}<small>Main cash</small>`, accountMoney(p.cash), "", p.cash),
      ...[...p.currencies].sort((a, b) => b.value - a.value).map(c => row(safe(c.name), money(c.amount, c.currency), rateText(c.rate), c.value)),
      `<tr class="sum"><td>All cash</td><td></td><td></td><td>${accountMoney(all)}</td><td>${part(all)}</td></tr>`]);
  }

  // A line in Holdings, which is open when this section isn't
  const more = Object.assign(document.createElement("p"), {id: "holdMore", hidden: true});
  $("holdings").after(more);
  more.onclick = e => { if (e.target.closest("button")) bringUp(section, {behavior: "smooth"}); };

  const KIND = {treasury: "US Treasury", tips: "Inflation-protected Treasury", "canada government": "Canadian government"};
  const cell = (text, kind = "") => `<td class="${kind}">${text}</td>`;
  const small = text => text ? `<small>${text}</small>` : "";
  const heads = names => `<tr>${names.map(h => `<th>${h || `<span class="unseen">Actions</span>`}</th>`).join("")}</tr>`;
  const profitOf = p => [...p.bonds, ...p.currencies].reduce((sum, x) => sum + x.pnl, 0), interestOf = p => p.interest.reduce((sum, x) => sum + x.amount, 0);
  const abroad = b => b.currency !== home;
  function draw() {
    const p = latestPortfolio, any = p.bonds.length + p.currencies.length > 0, past = p.bond_trades.length + p.currency_trades.length > 0;
    const profit = profitOf(p), interest = interestOf(p);
    $("holdStats").hidden = !past;
    $("holdStats").innerHTML = [["Bonds", accountMoney(p.bond_value), plural(p.bonds.length, "bond")], ["Other currencies", accountMoney(p.currency_value), p.currencies.length === 1 ? "1 currency" : `${p.currencies.length} currencies`],
      ["Profit or loss so far", `<span class="${tone(Math.round(profit * 100))}">${signed(profit)}</span>`, "On what you have now, without interest"], ["Interest received", accountMoney(interest), "From all your bonds, also earlier ones"]]
      .map(([name, value, text]) => `<div>${name}<b>${value}</b><small class="hint">${text}</small></div>`).join("");
    const bonds = p.bonds.map((b, i) => `<tr><td><button type="button" class="link" data-bond="${safe(b.id)}" title="Open it in the bond calculator">${safe(b.name)}</button>${small(safe(KIND[b.kind] || b.sector || ""))}</td>
      ${cell(whole(b.face, b.currency))}${cell(fixed(b.local_avg, 2))}${cell(fixed(b.price * b.factor + b.accrued * b.factor, 2) + small(b.old ? `price of ${day(b.price_date)}` : `${fixed(b.accrued * b.factor, 2)} of it interest`))}
      ${cell(accountMoney(b.value) + small(abroad(b) ? money(b.value / b.rate, b.currency) : ""))}${cell(signed(b.pnl) + small(abroad(b) ? `${accountMoney(b.rate_pnl)} from the exchange rate` : ""), tone(Math.round(b.pnl * 100)))}${cell(accountMoney(b.interest))}
      ${cell(b.next_amount > 0.005 ? `${accountMoney(b.next_amount)}${small(day(b.next))}` : "None")}${cell(day(b.maturity))}<td><button type="button" class="plain" data-sell="${i}" aria-label="Sell ${safe(b.name)}">Sell</button></td></tr>`);
    const coins = p.currencies.map((c, i) => `<tr>${cell(safe(c.name))}${cell(money(c.amount, c.currency))}${cell(rateText(c.avg))}${cell(rateText(c.rate))}${cell(accountMoney(c.value))}${cell(signed(c.pnl), tone(Math.round(c.pnl * 100)))}
      <td><button type="button" class="plain" data-back="${i}" aria-label="Exchange ${safe(c.name)} back">Exchange back</button></td></tr>`);
    $("holdTables").innerHTML = !any ? `<p class="empty">You have no single bonds and no money in other currencies.</p>` :
      (bonds.length ? `<h3>Bonds</h3><div class="wide" tabindex="0" role="region" aria-label="Your bonds"><table id="holdBonds">${heads(["Bond", "Face value", "You paid", "Worth now", "Value", "Profit or loss", "Interest so far", "Next interest", "Paid back", ""])}${bonds.join("")}</table></div><p class="hint">What you paid and what it is worth now are for each 100 of face value, with the interest since the last coupon. The day a coupon is paid, a bond is worth that much less.</p>` : "") +
      (coins.length ? `<h3>Money in other currencies</h3><div class="wide" tabindex="0" role="region" aria-label="Your money in other currencies"><table id="holdMoney">${heads(["Currency", "Amount", `You paid, ${home}`, `Rate now, ${home}`, "Worth", "Profit or loss", ""])}${coins.join("")}</table></div>` : "");
    $("holdOld").hidden = !past;
    const rows = [...p.bond_trades.map(t => ({at: t.ts, when: tradeTime(t.ts), text: `${t.side === "buy" ? "Bought" : "Sold"} ${whole(t.face, t.currency)} of face value of ${safe(t.name)}`, cash: t.side === "buy" ? -t.value : t.value})),
      ...p.currency_trades.map(t => ({at: t.ts, when: tradeTime(t.ts), text: `Exchanged ${money(t.sold_amount, t.sold)} for ${money(t.bought_amount, t.bought)}`, cash: t.sold === home ? -t.value : t.bought === home ? t.value : null})),
      ...p.interest.map(x => ({at: x.date, when: day(x.date), text: `Interest from ${safe(x.name)}`, cash: x.amount})), ...p.repaid.map(x => ({at: x.date, when: day(x.date), text: `${safe(x.name)} was paid back`, cash: x.amount}))].sort((a, b) => a.at < b.at ? 1 : a.at > b.at ? -1 : 0);
    table($("holdPast"), ["When", "What", "Cash"], rows.map(r => `<tr><td>${r.when}</td><td>${r.text}</td><td>${r.cash === null ? "" : signed(r.cash)}</td></tr>`));
    more.hidden = !any;
    more.innerHTML = any ? `You also have ${[p.bonds.length && `${plural(p.bonds.length, "bond")} worth ${accountMoney(p.bond_value)}`, p.currencies.length && `${accountMoney(p.currency_value)} in ${p.currencies.length === 1 ? p.currencies[0].currency : `${p.currencies.length} other currencies`}`].filter(Boolean).join(" and ")}${Math.abs(profit) < 0.005 ? "" : `, with a ${profit < 0 ? "loss" : "profit"} of <span class="${tone(profit)}">${accountMoney(Math.abs(profit))}</span> so far`}. <button type="button" class="link">Show them</button>` : "";
    if (acting && !find()) stopActing();
    drawHave();
    drawCash(p);
    if ($("panel-currencies").classList.contains("open") && !$("exTicket").querySelector(".go").hidden) showSwap(true);
  }

  // Selling one of them, in a box below the tables
  const find = () => acting.bond ? latestPortfolio.bonds.find(b => b.id === acting.bond) : latestPortfolio.currencies.find(c => c.currency === acting.currency);
  function stopActing() {
    acting = null;
    $("holdAct").hidden = true;
    act.clear();
  }
  function preview() {
    const it = find(), n = Number($("holdQty").value), have = acting.bond ? it.face : it.amount;
    const after = () => { $("holdMsg").textContent = $("holdTicket").querySelector("[role=status]").textContent; stopActing(); };
    if (!(n > 0) || n > have + 0.005) return act.clear(`Enter an amount up to ${money(have, it.currency)}.`);
    if (!acting.bond) return act.show({...exchangeOrder({sell: it.currency, buy: home, amount: n, of: "sell"}), button: `Exchange ${money(n, it.currency)}`, after});
    const step = smallest(it.kind);
    if (n !== have && n % step) return act.clear(`Enter a face value in steps of ${whole(step, it.currency)}, or all ${whole(have, it.currency)}.`);
    act.show({...bondOrder(it.id, "sell", n, it.currency), after});
  }
  section.addEventListener("click", e => {
    const {go, bond, sell, back} = e.target.dataset;
    if (go) return goToTab(go), setTimeout(() => bringUp(go === "bonds" ? $("bondForm").closest("section") : box, {behavior: "smooth"}));
    if (bond) return goToTab("bonds"), openBond(bond);
    if (sell === undefined && back === undefined) return;
    acting = sell !== undefined ? {bond: latestPortfolio.bonds[sell].id} : {currency: latestPortfolio.currencies[back].currency};
    const it = find();
    $("holdActTitle").textContent = acting.bond ? `Sell ${it.name}` : `Exchange ${it.name} for ${home}`;
    $("holdQtyName").textContent = acting.bond ? `Face value, ${it.currency}` : `Amount, ${it.currency}`;
    $("holdQty").value = acting.bond ? it.face : it.amount.toFixed(2);
    $("holdMsg").textContent = "";
    $("holdAct").hidden = false;
    $("holdAct").scrollIntoView({behavior: "smooth", block: "nearest"});
    preview();
  });
  $("holdQty").oninput = () => { act.clear(); clearTimeout(wait); wait = setTimeout(() => acting && preview(), 250); };
  $("holdCancel").onclick = stopActing;

  // The bond calculator knows only bonds that iShares still lists. My bonds has the others
  function openBond(id) {
    if (latestPortfolio.bonds.find(b => b.id === id)?.old) bringUp($("mineMsg").closest("section"), {behavior: "smooth"});
    else bonds.openById(id);
  }
  // Shows the box for selling a bond, for My bonds in the Bonds tab
  function sellBond(id) {
    goToTab("portfolio");
    bringUp(section);
    const i = latestPortfolio?.bonds.findIndex(b => b.id === id) ?? -1;
    section.querySelector(`[data-sell="${i}"]`)?.click();
  }

  (window.dashboardWidgets ??= []).push({
    id: "bondsmoney", name: "Bonds and currencies", group: "Portfolio", size: [6, 6], on: ["portfolio"],
    open: () => { goToTab("portfolio"); bringUp(section, {behavior: "smooth"}); },
    async draw(place) {
      if (!latestPortfolio) await new Promise(ready => document.addEventListener("portfolio", ready, {once: true}));
      const {el, grid, row} = elements, p = latestPortfolio, gain = n => el("span", {className: tone(Math.round(n * 100))}, signed(n));
      const rows = [...p.bonds.map(b => row(b.name, whole(b.face, b.currency), accountMoney(b.value), gain(b.pnl))), ...p.currencies.map(c => row(`${c.name} cash`, money(c.amount, c.currency), accountMoney(c.value), gain(c.pnl)))];
      place.replaceChildren(rows.length ? grid(["What", "Amount", "Worth", "Profit or loss"], rows) : el("p", {className: "dim"}, "You have no single bonds and no money in other currencies."));
      return {source: "Prices: iShares, once a day, and Yahoo", at: Date.now()};
    }
  });

  document.addEventListener("portfolio", draw);
  if (latestPortfolio) draw();    // it can load before this script does
  return {buyBox, sellBond, smallest};
})();
