// Rebalancing: target parts for each stock, and the trades that reach them. Uses $, api, accountMoney, table and latestPortfolio from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #rebTargets{margin:8px 0}
      #rebTargets :is(th,td):nth-child(2){width:44%;padding-inline:24px}
      #rebTargets .aim{position:relative;height:10px;background:var(--line);border-radius:0 4px 4px 0}
      #rebTargets .aim i{position:absolute;left:0;height:100%;background:var(--fill);border-radius:0 4px 4px 0}
      #rebTargets .aim i.up{background:var(--up)}#rebTargets .aim i.down{background:var(--down)}
      #rebTargets .aim b{position:absolute;top:-5px;width:3px;height:20px;margin-left:-1px;background:var(--text);border-radius:1px;box-shadow:0 0 0 1px var(--panel)}
      @media (max-width:640px){#rebTargets :is(th,td):nth-child(2),#rebKey,#rebTable :is(th,td):nth-child(5){display:none}}    /* the bars, and the part after the trades */
      #rebTargets input{width:90px;text-align:right}
      #rebSum{margin:8px 0;font-weight:600}
      #rebSum.over{color:var(--down)}
      #rebMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #rebOut h3{font-size:14px;margin:16px 0 4px}
      #rebOut p{margin:8px 0;max-width:90ch}
      #rebNote{color:var(--dim)}
      #rebForm label{color:var(--dim)}
    </style>
    <h2>Rebalance</h2>
    <p>You pick the percentages here: choose how much of your account each stock should be, and the app lists the trades that get you there. To let the app pick them, use Suggested mix. It only suggests, and never trades.</p>
    <form id="rebAdd" class="row">
      <label>Company or ticker<input id="rebSymbol" required></label>
      <button class="plain">Add a stock</button>
      <button type="button" id="rebEqual" class="plain">Split equally</button>
      <button type="button" id="rebCurrent" class="plain">Use today's mix</button>
    </form>
    <form id="rebForm">
      <div id="rebKey" class="key" hidden><span><i class="block" style="background:var(--fill)"></i>Now</span><span><i class="block" style="background:var(--up)"></i>To buy</span><span><i class="block" style="background:var(--down)"></i>To sell</span><span><i style="width:3px;height:14px;background:var(--text)"></i>Your target</span></div>
      <table id="rebTargets"></table>
      <div id="rebSum" role="status"></div>
      <div class="row">
        <label for="rebIgnore">Leave a stock alone if it is off by</label>
        <select id="rebIgnore">
          <option value="0">nothing, always trade</option><option value="1" selected>1 point or less</option>
          <option value="2">2 points or less</option><option value="5">5 points or less</option>
        </select>
        <button>Suggest trades</button>
      </div>
    </form>
    <div id="rebMsg" role="status"></div>
    <div id="rebOut" hidden>
      <h3 id="rebHead"></h3>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-labelledby="rebHead"><table id="rebTable" class="mix"></table></div>
      <p id="rebNote" class="note"></p>
    </div>`;
  ($("optForm") || $("holdings")).closest("section").after(section);

  const pct = n => `${n.toFixed(1)}%`;
  const submit = $("rebForm").querySelector("button:not([type])");
  let targets = null;      // {symbol: what is typed in its box}, once the saved ones have loaded
  let request = 0;         // so an older, slower reply can't replace a newer one

  const held = () => Object.fromEntries((latestPortfolio?.holdings || []).map(h => [h.symbol, h.value / latestPortfolio.total * 100]));
  const symbols = () => [...new Set([...Object.keys(held()), ...Object.keys(targets)])];
  const typed = s => (targets[s] ?? "") === "" ? null : Number(targets[s]);

  function sum() {
    const now = held(), all = symbols(), most = Math.max(1, ...all.map(s => Math.max(now[s] || 0, Math.min(typed(s) || 0, 100))));
    for (const s of all) {
      const [bar, gap, mark] = section.querySelector(`[data-aim="${s}"]`).children;
      const have = now[s] || 0, want = typed(s) === null ? have : Math.max(0, Math.min(typed(s), 100));
      // As the server does: a small difference is left alone, but a target of 0 always sells everything
      const trade = Math.abs(want - have) > Number($("rebIgnore").value) || want === 0 && have > 0;
      bar.style.width = `${(trade ? Math.min(have, want) : have) / most * 100}%`;
      gap.className = trade ? tone(want - have) : "";
      gap.style.left = `${Math.min(have, want) / most * 100}%`;
      gap.style.width = `${trade ? Math.abs(want - have) / most * 100 : 0}%`;
      mark.hidden = typed(s) === null;
      mark.style.left = `${want / most * 100}%`;
    }
    $("rebKey").hidden = !all.length;
    const asked = all.reduce((n, s) => n + (typed(s) || 0), 0);
    const kept = all.reduce((n, s) => n + (typed(s) === null ? now[s] || 0 : 0), 0);
    const cash = 100 - asked - kept;
    $("rebSum").classList.toggle("over", cash < -0.005);
    $("rebSum").textContent = !all.length ? "" : cash < -0.005 ? `That is ${pct(-cash)} too much. Lower a target.`
      : `Leaves ${pct(Math.max(cash, 0))} in cash${kept ? `, and ${pct(kept)} in stocks without a target` : ""}.`;
  }

  // Leaves the boxes alone unless the list of stocks changed, so a refresh can't interrupt typing
  function draw(fill) {
    if (!targets || !latestPortfolio) return;
    const now = held(), all = symbols();
    if (!fill && $("rebTargets").dataset.stocks === all.join()) {
      all.forEach(s => section.querySelector(`[data-now="${s}"]`).textContent = pct(now[s] || 0));
      return sum();
    }
    $("rebTargets").dataset.stocks = all.join();
    table($("rebTargets"), ["Stock", "", "Now", "Target %", ""], all.map(s =>
      `<tr><td>${s}</td><td><div class="aim" data-aim="${s}"><i></i><i></i><b></b></div></td><td data-now="${s}">${pct(now[s] || 0)}</td>
        <td><input type="number" min="0" max="100" step="any" data-target="${s}" placeholder="Keep" aria-label="Target percent for ${s}"></td>
        <td>${s in now ? "" : `<button type="button" class="plain" data-drop="${s}" aria-label="Remove ${s}">Remove</button>`}</td></tr>`),
      "Buy a stock, or add one above to set a target for it.");
    all.forEach(s => section.querySelector(`[data-target="${s}"]`).value = targets[s] ?? "");
    $("rebEqual").disabled = $("rebCurrent").disabled = !all.length;
    sum();
  }

  function clear(text = "") {
    request++;
    submit.disabled = false;
    $("rebMsg").textContent = $("rebOut").hidden ? "" : text;
    $("rebOut").hidden = true;
  }

  function show(r) {
    const trades = r.stocks.filter(s => s.shares), sells = trades.filter(s => s.shares < 0), profit = sells.reduce((n, s) => n + s.profit, 0);
    const kept = r.stocks.filter(s => s.target === null).map(s => s.symbol);
    $("rebHead").textContent = trades.length ? `${trades.length} ${trades.length === 1 ? "trade" : "trades"} to reach your targets` : "No trades needed. Every stock is close enough to its target.";
    const order = [...sells, ...trades.filter(s => s.shares > 0), ...r.stocks.filter(s => !s.shares)];
    table($("rebTable"), ["Stock", "Shares you own", "Now", "Target", "After", "Change"], [
      ...order.map(s => `<tr><td>${s.symbol}</td>${ownCell(s.owned, s.price)}<td>${pct(s.now)}</td><td>${s.target === null ? "None" : `<b>${pct(s.target)}</b>`}</td><td>${pct(s.after)}</td>${tradeCell(s.shares, s.owned, s.price)}</tr>`),
      `<tr><td>Cash</td><td><small>${money(r.cash.owned)}</small></td><td>${pct(r.cash.now)}</td><td><b>${pct(r.cash.target)}</b></td><td>${pct(r.cash.after)}</td><td><small>${signed(r.cash.amount - r.cash.owned)}</small></td></tr>`]);
    $("rebNote").textContent = [
      sells.length && trades.length > sells.length ? "Sell first, so there is cash for the buys." : "",
      sells.length ? `The sells would lock in a ${profit < 0 ? "loss" : "profit"} of ${money(Math.abs(profit))}. The tax estimate on this tab shows what selling could mean for tax.` : "",
      trades.length ? "Shares are whole, so the result can be slightly off target. Prices move, so ask again if you wait. The percentage next to a change is of the shares you own now." : "",
      kept.length ? `No target, so left as is: ${kept.join(", ")}.` : "", "Your targets are saved."].filter(Boolean).join(" ");
    $("rebOut").hidden = false;
  }

  $("rebAdd").onsubmit = e => {
    e.preventDefault();
    const symbol = $("rebSymbol").value.trim().toUpperCase();
    if (!targets) return;
    clear();
    if (!/^[A-Z0-9.-]{1,10}$/.test(symbol)) return $("rebMsg").textContent = "Pick a stock from the list, or type its ticker.";
    targets[symbol] ??= "";
    $("rebSymbol").value = "";
    draw(true);
    section.querySelector(`[data-target="${symbol}"]`).focus();
  };
  $("rebEqual").onclick = () => {
    clear();
    const all = symbols(), each = Math.floor(1000 / all.length) / 10;    // rounded down, so they can't pass 100%
    all.forEach(s => targets[s] = String(each));
    draw(true);
  };
  $("rebCurrent").onclick = () => {
    clear();
    const now = held();
    symbols().forEach(s => targets[s] = String(Math.floor((now[s] || 0) * 10) / 10));
    draw(true);
  };
  $("rebTargets").oninput = e => { targets[e.target.dataset.target] = e.target.value; clear(); sum(); };
  $("rebTargets").onclick = e => {
    if (!e.target.dataset.drop) return;
    delete targets[e.target.dataset.drop];
    clear();
    draw(true);
  };
  $("rebIgnore").onchange = () => { clear(); if (targets && latestPortfolio) sum(); };
  // An added stock that isn't owned and has no number would do nothing, so it counts as 0
  const ask = () => api("/api/rebalance", {targets: Object.fromEntries(symbols().filter(s => typed(s) !== null || !(s in held())).map(s => [s, typed(s) || 0])), ignore: Number($("rebIgnore").value)});
  keepFresh($("rebOut"), 15, async () => {
    const id = request, r = await ask();
    return id === request && (() => show(r));
  }, $("rebMsg"));
  $("rebForm").onsubmit = async e => {
    e.preventDefault();
    if (!targets) return;
    clear();
    if ($("rebSum").classList.contains("over")) return $("rebMsg").textContent = "Your targets add up to more than 100%.";
    const id = request;
    submit.disabled = true;
    $("rebMsg").textContent = "Working out the trades…";
    try {
      const r = await ask();
      if (id !== request) return;
      $("rebMsg").textContent = "";
      show(r);
    } catch (err) {
      if (id === request) $("rebMsg").textContent = err.message;
    } finally {
      if (id === request) submit.disabled = false;
    }
  };

  addClear(submit, $("rebOut"), $("rebMsg"), () => clear());    // the targets stay

  async function load() {
    try {
      targets = await api("/api/targets");
      draw(true);
    } catch (e) {
      $("rebMsg").textContent = e.message;
    }
  }
  document.addEventListener("portfolio", () => targets ? draw() : load());
  document.addEventListener("traded", () => clear("Your holdings changed. Click Suggest trades again."));
  document.addEventListener("cashchanged", () => clear("Your cash changed. Click Suggest trades again."));
  // frontier.js sends a mix here: {symbol: percent of the account}. It replaces all the targets.
  document.addEventListener("usemix", e => {
    if (!targets) return;
    clear();
    targets = Object.fromEntries(Object.entries(e.detail).map(([s, percent]) => [s, String(percent)]));
    draw(true);
    $("rebMsg").textContent = "These targets are the mix you chose. Click Suggest trades to see the trades.";
    bringUp(section, {behavior: "smooth"});
  });
  load();
})();
