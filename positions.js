// Short selling, and the list of your short positions and options. Placing an option trade starts in options.js, which uses paper.ticket from here.
// Uses $, api, money, accountMoney, signed, tone, table, day, tradeTime, both, current, latestPortfolio, refresh, goToTab and bringUp from index.html.
const paper = (() => {
  const count = n => n.toLocaleString("en-US", {maximumFractionDigits: 2});
  const plural = (n, word) => `${count(n)} ${word}${n === 1 ? "" : "s"}`;
  const style = document.createElement("style");
  style.textContent = `
    div.ticket ul{color:inherit;margin:8px 0;padding-left:18px;max-width:90ch;display:grid;gap:4px}
    .ticket [role=status]{min-height:20px;margin:8px 0 0;color:var(--act)}
    #shortBox{margin-top:12px;padding-top:12px;border-top:1px solid var(--line)}
    #shortBox h3{margin-top:0}
    #shortQty,#posQty{width:110px}
    #posTables .hint{margin:6px 0 0}
    #posTables h3{margin:16px 0 4px}
    #posTables .wide{overflow-x:auto}
    #posTables table{min-width:760px}
    #posHistory{min-width:640px}
    #posHistory :is(th,td):nth-child(2),#posHistory :is(th,td):nth-child(3){text-align:left}
    #posAct{margin-top:12px;padding:4px 14px 12px;border:1px solid var(--act);border-radius:6px}
    .posLine{padding-left:10px;border-left:3px solid var(--act);color:var(--dim)}
    #posNotice{padding:10px 14px;background:var(--panel);border:1px solid var(--act);border-radius:6px}
    #posNotice p{margin:0 0 8px;max-width:90ch}
    #posNotice p:last-of-type{margin:0}
    #posNotice .row{margin-top:10px}`;
  document.head.append(style);

  // ---------------------------------------------------------------- what a trade does, in words
  // r: the app's answer to a trade, or to the question what it would do
  function freeCash(r) {
    return Math.abs(r.free - r.free_before) < 0.005 ? "" : `Your free cash goes from ${accountMoney(r.free_before)} to ${accountMoney(r.free)}.`;
  }
  function shortText(r) {
    const price = money(r.local_price, r.currency), sum = accountMoney(r.qty * r.price);
    if (r.side === "short") return [
      `Shorting ${plural(r.qty, "share")} of ${r.symbol} at ${price} brings in ${sum}.`,
      `${accountMoney(r.backing)} has to stay in your cash until you buy them back: the ${sum}, and ${accountMoney(r.backing - r.cash)} of your own.`,
      freeCash(r),
      `If nothing else changes, the app buys them back by itself above a stock price of about ${accountMoney(r.bought_back_at)}.`];
    return [`Buying back ${plural(r.qty, "share")} of ${r.symbol} at ${price} costs ${sum}, and ends that part of your short position ${outcome(r.profit)}.`, freeCash(r)];
  }
  const outcome = n => Math.abs(n) < 0.005 ? "without a profit or a loss" : `with a ${n < 0 ? "loss" : "profit"} of ${accountMoney(Math.abs(n))}`;
  function optionText(r, closing) {
    const total = r.legs.reduce((sum, l) => sum + l.total, 0), single = r.legs.length === 1;
    const each = r.legs.map(l => `${l.contracts > 0 ? "Buy" : "Sell"} ${plural(Math.abs(l.contracts), "contract")} of ${l.name} at ${money(l.local_price)} a share.`);
    const kept = r.backing, brought = r.cash;
    const lines = [...each];
    if (r.shares) lines.push(`Buy ${plural(r.shares, "share")} of ${r.symbol} at ${accountMoney(r.share_price)}, for ${accountMoney(r.shares * r.share_price)}.`);
    lines.push(`${single ? "In all, this" : `The ${r.legs.length} options together`} ${total < 0 ? "costs" : "brings in"} ${accountMoney(Math.abs(total))}${single ? ", for 100 shares a contract" : ""}.`.replace("together costs", "together cost").replace("together brings", "together bring"));
    if (kept > 0.005) lines.push(`${accountMoney(kept)} has to stay in your cash${brought > 0 ? ", including what this brings in" : ""}, because that is what ${r.open_ended ? "backs it now" : "it can still cost you at most"}.`);
    else if (!closing && Math.abs(r.profit) < 0.005 && r.legs.some(l => l.contracts < 0)) lines.push("It needs no extra cash behind it, because shares you own or options you have for the same day back it.");
    if (kept < -0.005) lines.push(`This sets ${accountMoney(-kept)} of your cash free that backed something else.`);
    if (r.open_ended) lines.push("A sold call can lose more than that, without a limit. If the stock rises and too little cash is left behind it, the app buys the call back by itself.");
    if (closing || Math.abs(r.profit) > 0.005) lines.push(`It ends something you had, ${outcome(r.profit)}.`);
    if (r.estimated) lines.push("Yahoo has no price for this option, so an estimate is used.");
    lines.push(freeCash(r));
    return lines;
  }
  function done(r) {
    if (r.side) return `${r.side === "short" ? "Shorted" : "Bought back"} ${plural(r.qty, "share")} of ${r.symbol} at ${money(r.local_price, r.currency)}.`;
    if (r.legs.length > 1) return `Done: ${r.legs.length} options on ${r.symbol}${r.shares ? ` and ${plural(r.shares, "share")}` : ""}.`;
    const [l] = r.legs;
    return `${l.contracts > 0 ? "Bought" : "Sold"} ${plural(Math.abs(l.contracts), "contract")} of ${l.name} at ${money(l.local_price)} a share.`;
  }

  // Shows what a trade would do, and a button that does it. ask: {path, body, button} for one trade. With text and done, two functions
  // that put the app's answer into words, it is for other trades than those of this file
  function ticket(box) {
    box.classList.add("ticket");
    box.innerHTML = `<ul></ul><div class="row"><button type="button" class="go" hidden></button></div><div role="status"></div>`;
    const list = box.querySelector("ul"), go = box.querySelector(".go"), says = box.querySelector("[role=status]");
    let asked = 0, ask = null, busy = false;
    function clear(message = "") {
      asked++;
      ask = null;
      list.replaceChildren();
      go.hidden = true;
      says.textContent = message;
    }
    async function show(wanted, keepMessage = false) {
      const id = ++asked;
      ask = null;
      go.disabled = true;
      if (!keepMessage) says.textContent = "";
      try {
        const r = await api(wanted.path, {...wanted.body, preview: true});
        if (id !== asked) return;
        ask = wanted;
        list.replaceChildren(...(wanted.text ? wanted.text(r) : r.side ? shortText(r) : optionText(r, wanted.path.endsWith("close"))).filter(Boolean).map(textContent => Object.assign(document.createElement("li"), {textContent})));
        go.textContent = wanted.button;
        go.hidden = go.disabled = false;
      } catch (e) {
        if (id === asked) clear(e.message);
      }
    }
    go.onclick = async () => {
      if (!ask || busy) return;
      busy = go.disabled = true;
      const {path, body, after, done: said = done} = ask, id = asked;
      says.textContent = "Working…";
      try {
        const r = await api(path, body);
        if (id === asked) clear();
        says.textContent = said(r);
        refresh();
        document.dispatchEvent(new Event("traded"));
        after?.();
      } catch (e) {
        says.textContent = e.message;
        go.disabled = false;
      }
      busy = false;
    };
    return {show, clear};
  }

  // ---------------------------------------------------------------- shorting, next to the Buy and Sell buttons
  const open = Object.assign(document.createElement("button"), {type: "button", id: "shortOpen", className: "plain", disabled: true, textContent: "Short or buy back"});
  open.setAttribute("aria-expanded", "false");
  $("msg").before(open);
  const box = document.createElement("div");
  box.id = "shortBox";
  box.hidden = true;
  box.innerHTML = `
    <h3 id="shortTitle"></h3>
    <p>Shorting is a bet that a stock falls. You borrow shares and sell them now, and you have to buy them back later. If the price fell, you keep the difference. If it rose, you pay it, and a price can rise without a limit.</p>
    <div class="row">
      <div class="picks" role="group" aria-label="What to do"><button type="button" data-short="short">Short</button><button type="button" data-short="cover">Buy back</button></div>
      <label for="shortQty">Shares</label><input id="shortQty" type="number" min="1" step="1" value="1">
    </div>
    <div id="shortTicket"></div>
    <details><summary>The rules for short positions</summary><ul id="shortRules"></ul></details>`;
  open.closest(".row").after(box);
  const RULES = [
    "What the sale brings in stays in your cash, together with half of what the shares are worth from your own money. Together they back the short position, and you can't spend them until you buy the shares back. The amount moves with the stock's price.",
    "Once your cash no longer covers what buying back costs plus 30%, the app buys the shares back by itself at the latest price, the largest position first. It checks every few minutes while it is running, and right away when you start it. After a sudden jump you can still lose more than you had set aside.",
    "Between the two levels you get a warning, and you can't use cash for anything new until there is enough again.",
    "If the company pays a dividend while you are short, you owe it, and it comes out of your cash. Splits are followed by themselves.",
    "You can't short a stock that you own, or buy one that you are short.",
    "Real brokers charge a fee for borrowing, and can ask for the shares back at any time. Both are left out here. The Research tab shows the fee of a stock under short interest. Interest on your cash is left out too."];
  $("shortRules").innerHTML = RULES.map(r => `<li>${r}</li>`).join("");
  const shortTicket = ticket($("shortTicket"));
  let side = "short", shownFor = null, wait;
  const position = symbol => latestPortfolio?.shorts.find(s => s.symbol === symbol);

  function drawShort(keepMessage = false) {
    if (box.hidden || !current) return;
    const have = position(current);
    if (shownFor !== current) {
      shownFor = current;
      side = have ? "cover" : "short";
      $("shortQty").value = have ? have.qty : $("qty").value;
    }
    $("shortTitle").textContent = have ? `You are short ${plural(have.qty, "share")} of ${current}` : `Short ${current}`;
    box.querySelectorAll("[data-short]").forEach(b => {
      b.setAttribute("aria-pressed", b.dataset.short === side);
      b.disabled = b.dataset.short === "cover" && !have;
    });
    const qty = Number($("shortQty").value);
    if (!Number.isInteger(qty) || qty < 1) return shortTicket.clear("Enter a whole number of shares.");
    shortTicket.show({path: "/api/short", body: {symbol: current, side, qty}, button: `${side === "short" ? "Short" : "Buy back"} ${plural(qty, "share")} of ${current}`,
      after: () => { shownFor = null; }}, keepMessage);
  }
  open.onclick = () => {
    box.hidden = !box.hidden;
    open.setAttribute("aria-expanded", !box.hidden);
    shownFor = null;
    drawShort();
  };
  box.onclick = e => {
    if (!e.target.dataset.short) return;
    side = e.target.dataset.short;
    const have = position(current);
    if (side === "cover" && have) $("shortQty").value = have.qty;
    drawShort();
  };
  $("shortQty").oninput = () => { clearTimeout(wait); wait = setTimeout(drawShort, 250); };
  new MutationObserver(() => { if (shownFor !== current) drawShort(); }).observe($("quote"), {childList: true});    // another stock is on the chart

  // ---------------------------------------------------------------- the list in the Portfolio tab
  const section = document.createElement("section");
  section.innerHTML = `
    <h2>Short positions and options</h2>
    <p>Bets on falling stocks, and calls and puts, all with paper money. Short a stock on the Trade tab, and trade options on the Options tab.</p>
    <div id="posStats" class="facts" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr))" hidden></div>
    <div id="posTables"></div>
    <div id="posAct" hidden><h3 id="posActTitle"></h3>
      <div class="row"><label for="posQty" id="posQtyName"></label><input id="posQty" type="number" min="1" step="1"><button type="button" class="plain" id="posCancel">Never mind</button></div>
      <div id="posTicket"></div></div>
    <div id="posMsg" role="status"></div>
    <details id="posPast" hidden><summary>Every short sale and option trade</summary><div class="scroll" tabindex="0" role="region" aria-label="Every short sale and option trade"><table id="posHistory"></table></div></details>
    <ul class="note">${RULES.map(r => `<li>${r}</li>`).join("")}</ul>
    <ul class="note">
      <li>An option you bought can lose no more than you paid. You buy at the price sellers ask and sell at the price buyers offer. One contract is for 100 shares. Only options on US stocks can be traded.</li>
      <li>An option you sold ties up the most it can still cost you on its last day, minus what options you bought for the same day would bring in. A call you sold is backed by shares you own, if you have 100 for each contract. Without them, it is treated like a short position: what buying it back costs plus half of the shares' value.</li>
      <li>On its last day an option ends by itself, soon after the market closes at 4 PM New York time, or the next time you start the app. What it is worth then is paid in cash. Two cases move shares, as in a real account: a call you sold takes the shares you own at the strike, and a put you sold buys you shares at the strike.</li>
      <li>In real life an option can be used before its last day. Here that never happens.</li>
      <li>Option prices come from Yahoo with a delay of about 15 minutes. Where one is missing, it is worked out from the stock's price and marked as an estimate, also for past days in your charts. So results are close to real life, but not exact.</li>
    </ul>`;
  $("holdings").closest("section").after(section);
  const act = ticket($("posTicket"));
  let acting = null, actWait;

  // A line in Holdings, which is open when this section isn't
  const more = Object.assign(document.createElement("p"), {id: "posMore", hidden: true});
  $("holdings").after(more);
  more.onclick = e => { if (e.target.closest("button")) bringUp(section, {behavior: "smooth"}); };

  const cell = (text, kind = "") => `<td class="${kind}">${text}</td>`;
  function draw() {
    const p = latestPortfolio, any = p.shorts.length || p.options.length;
    $("posStats").hidden = !any;
    const profit = [...p.shorts, ...p.options].reduce((sum, x) => sum + x.pnl, 0), closing = p.others - p.bond_value - p.currency_value;
    $("posStats").innerHTML = [["Profit or loss so far", `<span class="${tone(profit)}">${signed(profit)}</span>`, "On what is open now"],
      [closing < 0 ? "Closing it all costs" : "Closing it all brings in", accountMoney(Math.abs(closing)), "At the latest prices"],
      ["Cash that backs it", accountMoney(p.backing), "You can't spend this part"], ["Free cash", accountMoney(p.free), `Of ${accountMoney(p.cash)} in cash`]]
      .map(([name, value, text]) => `<div>${name}<b>${value}</b><small class="hint">${text}</small></div>`).join("");
    const shorts = p.shorts.map(s => `<tr>${stockCell(s.symbol)}${cell(count(s.qty))}${cell(accountMoney(s.avg))}${cell(accountMoney(s.price))}${cell(accountMoney(-s.value))}${cell(signed(s.pnl), tone(s.pnl))}
      ${cell(s.owed ? accountMoney(s.owed) : "–")}${cell(accountMoney(s.bought_back_at))}<td><button type="button" class="plain" data-cover="${s.symbol}">Buy back</button></td></tr>`);
    const left = o => o.over ? "Waits for the closing price" : o.days ? plural(o.days, "day") : "Today";
    const options = p.options.map((o, i) => `<tr><td><button type="button" class="link" data-show="${o.symbol}" title="Open this stock">${o.symbol}</button> ${o.name.slice(o.symbol.length + 1)}</td>${cell(o.contracts > 0 ? "Bought" : "Sold")}${cell(count(Math.abs(o.contracts)))}
      ${cell(accountMoney(o.avg))}${cell(accountMoney(o.price) + (o.estimated ? `<small class="local">estimate</small>` : ""))}${cell(accountMoney(o.value))}${cell(signed(o.pnl), tone(o.pnl))}${cell(left(o))}
      <td>${o.over ? "" : `<button type="button" class="plain" data-close="${i}">Close</button>`}</td></tr>`);
    const block = (title, html) => `<h3>${title}</h3><div class="wide">${html}</div>`;
    $("posTables").innerHTML = !any ? `<p class="empty">Nothing is open right now.</p>` :
      (shorts.length ? block("Short positions", `<table><tr>${["Stock", "Shares", "Sold at", "Price now", "Buying back costs", "Profit or loss", "Dividends you paid", "App buys back above", ""].map(h => `<th>${h || `<span class="unseen">Actions</span>`}</th>`).join("")}</tr>${shorts.join("")}</table>`) : "") +
      (options.length ? block("Options", `<table><tr>${["Option", "You", "Contracts", "Price then", "Price now", "Worth", "Profit or loss", "Time left", ""].map(h => `<th>${h || `<span class="unseen">Actions</span>`}</th>`).join("")}</tr>${options.join("")}</table><p class="hint">Prices are for one share. A contract is for 100.</p>`) : "");
    $("posPast").hidden = !p.other_trades.length;
    table($("posHistory"), ["When", "What", "", "How many", "Price a share", "Cash"], p.other_trades.map(t => {
      const cash = t.qty * t.size * t.price * (t.side === "sell" ? 1 : -1);
      return `<tr><td>${tradeTime(t.ts)}</td><td>${t.what}</td><td>${t.name}${t.note && t.note !== "expired" ? ` <span class="hint">${t.note === "forced" ? "by the app, because too little cash was left" : t.note}</span>` : ""}</td><td>${count(t.qty)}</td><td>${both(t.price, t.local_price, t.currency)}</td><td>${signed(cash)}</td></tr>`;
    }));
    more.hidden = !any;
    more.innerHTML = any ? `You also have ${[p.shorts.length ? plural(p.shorts.length, "short position") : "", p.options.length ? plural(p.options.length, "option") : ""].filter(Boolean).join(" and ")}, with a ${profit < 0 ? "loss" : "profit"} of <span class="${tone(profit)}">${accountMoney(Math.abs(profit))}</span> so far. <button type="button" class="link">Show them</button>` : "";
    if (acting && !find(acting)) stopActing();
    lines(p);
    notice(p);
    if (!box.hidden) drawShort(true);
  }

  // Closing one of them, in a box below the tables
  const find = a => a.symbol ? latestPortfolio.shorts.find(s => s.symbol === a.symbol) : latestPortfolio.options.find(o => o.name === a.name);
  function stopActing() {
    acting = null;
    $("posAct").hidden = true;
    act.clear();
  }
  function preview() {
    const it = find(acting), qty = Number($("posQty").value), have = acting.symbol ? it.qty : Math.abs(it.contracts);
    if (!(qty > 0) || qty > have || qty % 1 && qty !== have) return act.clear(`Enter a whole number up to ${count(have)}.`);
    const button = acting.symbol ? `Buy back ${plural(qty, "share")} of ${it.symbol}` : `${it.contracts > 0 ? "Sell" : "Buy back"} ${plural(qty, "contract")}`;
    const after = () => { $("posMsg").textContent = $("posTicket").querySelector("[role=status]").textContent; stopActing(); };
    act.show(acting.symbol ? {path: "/api/short", body: {symbol: it.symbol, side: "cover", qty}, button, after}
      : {path: "/api/options/close", body: {symbol: it.symbol, kind: it.kind, strike: it.strike, expiry: it.expiry, contracts: qty === have ? null : qty}, button, after});
  }
  section.addEventListener("click", e => {
    const {cover, close, show} = e.target.dataset;
    if (show) return openChart(show);
    if (!cover && close === undefined) return;
    acting = cover ? {symbol: cover} : {name: latestPortfolio.options[close].name};
    const it = find(acting);
    $("posActTitle").textContent = cover ? `Buy back ${cover}` : `Close ${it.name}`;
    $("posQtyName").textContent = cover ? "Shares" : "Contracts";
    $("posQty").value = $("posQty").max = cover ? it.qty : Math.abs(it.contracts);
    $("posMsg").textContent = "";
    $("posAct").hidden = false;
    $("posAct").scrollIntoView({behavior: "smooth", block: "nearest"});
    preview();
  });
  $("posQty").oninput = () => { clearTimeout(actWait); actWait = setTimeout(() => acting && preview(), 250); };
  $("posCancel").onclick = stopActing;

  // ---------------------------------------------------------------- sections that only know shares and cash say so
  const namesOf = p => [p.shorts.length || p.options.length ? "short positions and options" : "", p.bonds.length ? "single bonds" : "", p.currencies.length ? "money in other currencies" : ""].filter(Boolean);
  const listed = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
  // names: such as "short positions and options and single bonds". tied: whether something backs a position
  const LINES = (names, tied) => ({
    ...Object.fromEntries(["Portfolio risk", "Portfolio analytics", "Monte Carlo simulator", "Suggested mix"].map(title => [title, `Your ${names} count as cash here, at what closing or selling them now would leave you with. What they could still gain or lose isn't included.`])),
    "Market Forecasting Lab": `In a forecast of your whole portfolio, your ${names} count as cash, at what closing or selling them now would leave you with.`,
    "Rebalance": `This only uses your free cash. Your ${names}${tied ? ", and the cash that backs positions," : ""} stay as they are.`,
    "Stock ideas for your cash": `This only uses your free cash${tied ? ", without what backs your short positions and sold options" : ""}. Your ${names} stay as they are.`,
    ...(tied && {"Portfolio X-ray": "Your short positions and options count as cash here, at what closing them now would leave you with.", "Dividend forecast": "Dividends that you may owe on stocks you are short aren't subtracted here."})
  });
  function pastLines(p) {
    const other = p.other_trades.length, own = p.bond_trades.length || p.currency_trades.length;
    if (!other && !own) return {};
    const what = listed([other ? "short sales and options" : "", p.bond_trades.length ? "single bonds" : "", p.currency_trades.length ? "currencies" : ""].filter(Boolean));
    return {"Tax estimate": `Profits and losses from ${what}${p.interest.length ? ", and the interest from your bonds," : ""} aren't in this estimate. Most countries tax them too.`,
      "Trading journal": `This is about shares you own. ${[other && "Short sales and options are listed under Short positions and options.", own && "Bond and currency trades are listed under Bonds and currencies."].filter(Boolean).join(" ")}`};
  }
  function lines(p) {
    const names = namesOf(p), wanted = {...(names.length && LINES(listed(names), p.shorts.length || p.options.length)), ...pastLines(p)};
    for (const title of $("panels").querySelectorAll("section h2")) {
      const text = wanted[title.textContent.trim()], home = title.closest("section"), place = title.closest(".row") || title;
      const now = home.querySelector(".posLine");
      if (!text) now?.remove();
      else if (!now) place.after(Object.assign(document.createElement("p"), {className: "posLine", textContent: text}));
    }
  }

  // ---------------------------------------------------------------- what needs attention, on every tab
  const note = Object.assign(document.createElement("div"), {id: "posNotice", hidden: true});
  $("notices").append(note);
  const seenKey = `boughtBack ${shownPortfolio.id}`;
  const seen = () => { try { return localStorage.getItem(seenKey) || ""; } catch { return ""; } };
  function notice(p) {
    const news = p.forced.filter(t => t.ts > seen());
    const said = [];
    if (p.missing_cash > 0.005) said.push(`Your cash is ${accountMoney(p.missing_cash)} short of what has to back your short positions and sold options. Add cash or close a position. If it gets much worse, the app closes the largest one by itself.`);
    if (news.length) said.push(`Too little cash was left behind your positions, so the app closed ${news.map(t => `${count(t.qty)} ${t.size === 1 ? `shares of ${t.symbol}` : `of ${t.name}`} at ${accountMoney(t.price)} on ${tradeTime(t.ts)}`).join(", and ")}.`);
    note.hidden = !said.length;
    note.innerHTML = said.map(t => `<p>${t}</p>`).join("") + `<div class="row"><button type="button" class="plain" data-see>Show my positions</button>${news.length ? `<button type="button" class="plain" data-ok>OK, hide this</button>` : ""}</div>`;
    note.onclick = e => {
      if ("see" in e.target.dataset) goToTab("portfolio"), bringUp(section);
      if (!("ok" in e.target.dataset)) return;
      try { localStorage.setItem(seenKey, news[0].ts); } catch {}
      note.hidden = true;
      if (p.missing_cash > 0.005) notice({...p, forced: []});
    };
  }

  (window.dashboardWidgets ??= []).push({
    id: "positions", name: "Short positions and options", group: "Portfolio", size: [6, 6], on: ["portfolio"],
    open: () => { goToTab("portfolio"); bringUp(section, {behavior: "smooth"}); },
    async draw(place) {
      if (!latestPortfolio) await new Promise(ready => document.addEventListener("portfolio", ready, {once: true}));
      const {el, grid, row} = elements, p = latestPortfolio, gain = n => el("span", {className: tone(n)}, signed(n));
      const rows = [...p.shorts.map(s => row(`${s.symbol} short`, count(s.qty), accountMoney(s.value), gain(s.pnl))), ...p.options.map(o => row(o.name, count(o.contracts), accountMoney(o.value), gain(o.pnl)))];
      place.replaceChildren(rows.length ? grid(["Position", "How many", "Worth", "Profit or loss"], rows) : el("p", {className: "dim"}, "Nothing is open right now."));
      return {source: "Prices: Yahoo", at: Date.now()};
    }
  });

  document.addEventListener("portfolio", draw);
  if (latestPortfolio) draw();    // it can load before this script does
  return {ticket};
})();
