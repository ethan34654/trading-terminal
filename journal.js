// Trading journal: a note for each trade, and which reasons worked. Uses $, api, money, accountMoney, tone, table, tradeList and clock from index.html.
(() => {
  // A reason gets a result once it has this many buys, in this many stocks, each made at least this many days ago
  const ENOUGH_BUYS = 10, ENOUGH_STOCKS = 5, ENOUGH_DAYS = 30;

  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #journalIntro,#journalCount,#journalReasonsNote,#journalList .dim{color:var(--dim)}
      #journalIntro,#journalReasonsNote{margin:0 0 10px;max-width:90ch}
      #journalMsg{min-height:20px;margin:4px 0;color:var(--act)}
      .journalForm{border-left:3px solid var(--act);padding:2px 0 2px 12px;margin:12px 0}
      .journalForm p{margin:0 0 8px;font-weight:600}
      .journalForm textarea{display:block;width:100%;max-width:90ch;min-height:70px;margin:8px 0;resize:vertical;font:inherit;color:inherit;background:var(--bg);border:1px solid var(--line);padding:7px 10px}
      .journalForm [role=status]{color:var(--act)}
      #journalList th,#journalList td{text-align:left;vertical-align:top}
      #journalList{table-layout:fixed;min-width:720px}    /* fixed widths, because measuring thousands of rows is slow */
      #journalList th:nth-child(1){width:110px}#journalList th:nth-child(2){width:210px}#journalList th:nth-child(4){width:150px}#journalList th:nth-child(5){width:110px}
      #journalList .text{white-space:pre-wrap;overflow-wrap:anywhere}
      #journal h3{font-size:14px;margin:18px 0 4px}
      #journalReasons th:last-child,#journalReasons td:last-child{text-align:left;padding-left:24px}
    </style>
    <div id="journal">
      <h2>Trading journal</h2>
      <p id="journalIntro">Write why you made each trade, then come back later to see how it turned out. <span class="note">Trades from before the journal, and orders that filled by themselves, are here too.</span></p>
      <div id="journalEdit"></div>
      <div id="journalMsg" role="status"></div>
      <div class="row listHead">
        <p id="journalCount">Loading…</p>
        <select id="journalShown" aria-label="How many journal trades to show">
          <option value="100">Last 100</option><option value="500">Last 500</option><option value="Infinity">All time</option>
        </select>
      </div>
      <div class="scroll" tabindex="0" role="region" aria-label="Trades and their notes"><table id="journalList"></table></div>
      <p id="journalReasonsNote" class="note"></p>
      <h3 id="journalReasonsHead" hidden>Which reasons worked</h3>
      <table id="journalReasons"></table>
    </div>`;
  $("panel-portfolio").append(section);

  // Notes are your own text and are never read as HTML
  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const time = t => new Date(t.ts.replace(" ", "T") + "Z");    // saved in UTC
  const dates = new Intl.DateTimeFormat("en-US", {month: "short", day: "numeric", year: "numeric"});
  const day = t => dates.format(time(t));
  const did = t => `${t.side === "buy" ? "Bought" : "Sold"} ${t.qty} ${t.symbol} at ${money(t.price, t.currency)}`;
  const percent = (profit, cost) => `${fixed(profit / cost * 100, 1)}%`;

  let trades = [], reasons = {buy: [], sell: []};
  let results = {};
  let newest = null;    // id of the newest trade already seen, to notice new ones
  let latest = 0;       // so an older, slower reply can't replace a newer one

  // One form is in the journal, and one is below Buy and Sell for the trade you just made
  function noteForm(parent, cancel, saved) {
    const form = document.createElement("form");
    form.className = "journalForm";
    form.hidden = true;
    form.innerHTML = `<p></p><select aria-label="Reason"></select>
      <textarea maxlength="2000" aria-label="Note" placeholder="In your own words (optional)"></textarea>
      <div class="row"><button>Save note</button><button type="button" class="plain">${cancel}</button><span role="status"></span></div>`;
    parent.append(form);
    const [title, select, text, status] = ["p", "select", "textarea", "[role=status]"].map(s => form.querySelector(s));
    const [save, close] = form.querySelectorAll("button");
    let trade = null;
    const changed = () => !form.hidden && (select.value !== trade.reason || text.value !== trade.note);
    close.onclick = () => form.hidden = true;
    form.onsubmit = async e => {
      e.preventDefault();
      const id = trade.id;
      save.disabled = close.disabled = select.disabled = text.disabled = true;
      status.textContent = "Saving…";
      try {
        const note = await api(`/api/journal/${id}`, {reason: select.value, note: text.value}, "PUT");
        const row = trades.find(t => t.id === id);
        if (row) Object.assign(row, {reason: note.reason, note: note.note});
        form.hidden = true;
        [editor, prompt].forEach(f => f.closeFor(id));    // the other form would still have the old note
        draw();
        loadTrades().catch(() => {});    // also drops a list that was asked for before this was saved
        saved(row || trade, note);
      } catch (e) {
        status.textContent = e.message;
      }
      save.disabled = close.disabled = select.disabled = text.disabled = false;
    };
    return {
      changed,
      busy: () => save.disabled,
      closeFor: id => { if (trade && trade.id === id) form.hidden = true; },
      open(t, question) {
        trade = {...t};
        title.textContent = question;
        select.innerHTML = `<option value="">Pick a reason</option>` + reasons[t.side].map(r => `<option>${safe(r)}</option>`).join("");
        select.value = t.reason;
        text.value = t.note;
        status.textContent = "";
        form.hidden = false;
      },
      focus: () => select.focus()
    };
  }

  const editor = noteForm($("journalEdit"), "Cancel", (t, note) =>
    $("journalMsg").textContent = `${note.reason || note.note ? "Note saved" : "Note removed"}. ${did(t)}.`);
  const prompt = noteForm($("msg").closest("section"), "Not now", (t, note) => {
    if (note.reason || note.note) $("msg").textContent = "Note saved. It's in the trading journal on the Portfolio tab.";
  });

  function resultOf(t) {
    if (t.side === "sell") return "";
    const r = results[t.id];
    if (!r) return `<span class="dim">…</span>`;
    if (r.error) return `<span class="dim">${r.error}</span>`;
    return `<span class="${tone(r.profit)}">${signed(r.profit)} (${percent(r.profit, r.cost)})</span><div class="dim">${r.state}</div>`;
  }

  function draw() {
    drawList();
    drawReasons();
  }

  function drawList() {
    const noted = trades.filter(t => t.reason || t.note).length;
    $("journalCount").textContent = trades.length ? `${noted} of ${trades.length} ${trades.length === 1 ? "trade has" : "trades have"} a note. Newest first.` : "";
    const shown = trades.slice(0, Number($("journalShown").value));
    tradeList($("journalList"), ["Date", "Trade", "Why", "Result so far", ""], shown.map(t => [t.id, `
      <td>${day(t)}</td><td>${did(t)}</td>
      <td>${t.reason ? `<strong>${safe(t.reason)}</strong>` : ""}${t.note ? `<div class="text">${safe(t.note)}</div>` : ""}${t.reason || t.note ? "" : `<span class="dim">No note yet</span>`}</td>
      <td>${resultOf(t)}</td>
      <td><button class="plain" data-note="${t.id}" aria-label="${t.reason || t.note ? "Edit" : "Add"} note: ${did(t)}, ${day(t)}">${t.reason || t.note ? "Edit" : "Add note"}</button></td>`]));
  }

  function drawReasons() {
    const buys = trades.filter(t => t.side === "buy");
    const used = reasons.buy.filter(r => buys.some(t => t.reason === r));
    const without = buys.filter(t => !t.reason).length;
    $("journalReasonsNote").textContent = !buys.length ? "Your buys are compared here by reason."
      : `A few trades can go well or badly by luck, so a reason gets a result only after ${ENOUGH_BUYS} buys in at least ${ENOUGH_STOCKS} different stocks, each made ${ENOUGH_DAYS} or more days ago. Even then, a rising market can make every reason look good.` +
        (without ? ` ${without} ${without === 1 ? "buy has" : "buys have"} no reason yet.` : "");
    $("journalReasonsHead").hidden = $("journalReasons").hidden = !used.length;
    table($("journalReasons"), ["Reason", "Buys", `${ENOUGH_DAYS}+ days old`, "Result"], used.map(reason => {
      const all = buys.filter(t => t.reason === reason);
      const old = all.filter(t => Date.now() - time(t) >= ENOUGH_DAYS * 24 * 3600 * 1000);
      return `<tr><td>${safe(reason)}</td><td>${all.length}</td><td>${old.length}</td><td>${verdict(old)}</td></tr>`;
    }));
  }

  function verdict(old) {
    const stocks = new Set(old.map(t => t.symbol)).size;
    if (old.length < ENOUGH_BUYS || stocks < ENOUGH_STOCKS) return "Too early to say";
    const known = old.map(t => results[t.id]);
    if (known.some(r => !r)) return "…";
    if (known.some(r => r.error)) return "Some prices are missing";
    const profit = known.reduce((sum, r) => sum + r.profit, 0), cost = known.reduce((sum, r) => sum + r.cost, 0);
    return `${known.filter(r => r.profit > 0).length} of ${known.length} made money, <span class="${tone(profit)}">${signed(profit)} (${percent(profit, cost)}) in total</span>`;
  }

  async function loadTrades() {
    const id = ++latest;
    const r = await api("/api/journal");
    if (id !== latest) return;
    ({trades, reasons} = r);
    draw();
    const top = trades[0], seen = newest;
    newest = top ? top.id : 0;
    // Asks about a new trade, unless you are still writing about the one before it
    if (seen !== null && newest > seen && !prompt.changed() && !prompt.busy())
      prompt.open(top, `${did(top)}. Why? (optional)`);
  }

  let resultsRequest = 0;
  async function loadResults() {
    const id = ++resultsRequest;
    const r = await api("/api/journal/results");
    if (id !== resultsRequest) return;
    results = r;
    draw();
  }

  async function update() {
    try {
      await loadTrades();
    } catch (e) {
      $("journalCount").textContent = `Couldn't load the journal at ${clock()}: ${e.message}`;
      return;
    }
    try {
      await loadResults();
      if ($("journalMsg").textContent.startsWith("Couldn't")) $("journalMsg").textContent = "";
    } catch (e) {
      $("journalMsg").textContent = `Couldn't update the results at ${clock()}: ${e.message}. You can still write notes.`;
    }
  }

  $("journalShown").onchange = drawList;
  $("journalList").onclick = e => {
    const id = Number(e.target.dataset.note);
    if (!id || editor.busy()) return;
    if (editor.changed()) {
      $("journalMsg").textContent = "Save or cancel the note you are writing first.";
      return;
    }
    const t = trades.find(t => t.id === id);
    $("journalMsg").textContent = "";
    editor.open(t, `${did(t)} on ${day(t)}. Why?`);
    editor.focus();
  };

  document.addEventListener("autorefresh", update);
  document.addEventListener("traded", update);
  update();
})();
