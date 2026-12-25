// The menu that switches between portfolios, and the list to add, rename and remove them.
// Uses $, api, table, tone, inCurrency, clock and shownPortfolio from index.html.

// Shows another portfolio. The whole page loads again, so that nothing on it can still be about the old one.
function showPortfolio(id, tab) {
  document.cookie = `trading_portfolio=${id}; path=/; max-age=31536000; samesite=strict`;
  if (tab) location.hash = tab;
  location.reload();
}

(() => {
  // The cookie is shared by all windows. The one in use sets it, so that its links and reloads stay with its portfolio.
  const keep = () => document.cookie = `trading_portfolio=${shownPortfolio.id}; path=/; max-age=31536000; samesite=strict`;
  addEventListener("focus", keep);
  if (document.hasFocus()) keep();

  const box = document.createElement("div");
  box.style.display = "contents";    // its bar is a part of the top bar
  box.innerHTML = `
    <style>
      #pfBar{flex-wrap:nowrap;flex:none}
      #pfPick{position:relative;width:150px;min-width:0;height:32px;overflow:hidden;white-space:nowrap}
      #pfPick::picker-icon{position:absolute;right:10px;top:11px;margin:0;background:var(--bg);outline:9px solid var(--bg)}    /* over the end of a long name */
      @media (min-width:1001px){#pfPick{width:180px}}
      @media (max-width:640px){#pfPick{width:104px}}
      #pfPanel{position:absolute;z-index:7;left:0;right:0;top:calc(100% + 1px);max-height:calc(100dvh - var(--top) - 24px);overflow:auto;padding:14px;background:var(--panel);border:1px solid var(--dim);border-radius:0 0 6px 6px;box-shadow:0 8px 24px #0008}
      #pfPanel h3{font-size:14px;margin:18px 0 8px}
      #pfPanel .dim{color:var(--dim)}
      #pfPanel p{margin:8px 0 0;max-width:90ch}
      #pfList td .plain{padding:4px 8px}
      #pfList td:last-child{white-space:nowrap}
      #pfList input{width:180px;padding:4px 8px}
      #pfNew label{display:flex;align-items:center;gap:6px;min-width:0;max-width:100%}
      #pfNew input,#pfNew select{min-width:0;flex:0 1 auto}
      #pfNew input[name=start]{width:120px}
      #pfMsg{min-height:20px;margin-top:8px;color:var(--act)}
      #pfAsk{border-left:3px solid var(--act);padding:2px 0 2px 12px;margin:12px 0}
    </style>
    <div id="pfBar" class="row">
      <select id="pfPick" aria-label="Portfolio"></select>
      <button type="button" class="plain" id="pfManage" aria-label="Manage portfolios" aria-expanded="false" aria-controls="pfPanel">Manage</button>
    </div>`;
  const panel = document.createElement("div");
  panel.id = "pfPanel";
  panel.hidden = true;
  panel.innerHTML = `
    <h2>Portfolios</h2>
    <table id="pfList"></table>
    <p id="pfTogether" class="dim"></p>
    <div id="pfAsk" hidden></div>
    <h3>New portfolio</h3>
    <form id="pfNew" class="row">
      <label>Name <input name="name" required maxlength="40" placeholder="Long-term ideas"></label>
      <label>Currency <select name="currency"></select></label>
      <label>Starting cash <input name="start" type="number" min="1" max="1000000000" step="0.01" value="100000" required></label>
      <button>Create</button>
      <button type="button" class="plain" id="pfCancel">Cancel</button>
    </form>
    <div id="pfMsg" role="status"></div>
    <p class="dim">Each portfolio has its own cash, trades, orders, alerts, dividends, targets and journal. Your watchlist, screens and saved articles are shared. Orders, alerts and dividend reinvestment keep working in every portfolio, also in the ones you aren't looking at.</p>
    <p class="dim">A portfolio's currency can't be changed later, because its whole history is counted in it. You can buy stocks in any currency either way.</p>`;
  $("account").prepend(box);
  $("top").append(panel);

  let all = [], values = {}, renaming = null;
  let latest = 0;    // so an older, slower reply can't replace a newer one

  function drawPick() {
    $("pfPick").replaceChildren(...all.map(p => new Option(`${p.name} (${p.currency})`, p.id, false, p.id === shownPortfolio.id)));
  }
  all = [shownPortfolio];
  drawPick();
  $("pfPick").onchange = () => showPortfolio($("pfPick").value);

  function drawList() {
    table($("pfList"), ["Name", "Currency", "Worth", "Total return", "Cash", ""], all.map(p => {
      const v = values[p.id], shown = p.id === shownPortfolio.id;
      const amounts = !v ? "<td>…</td><td></td><td></td>" : v.error ? `<td colspan="3" class="dim">${safe(v.error)}</td>`
        : `<td>${inCurrency(v.total, p.currency)}</td><td class="${tone(v.return)}">${inCurrency(v.return, p.currency)}${v.put_in > 0 ? ` (${fixed(v.return / v.put_in * 100, 2)}%)` : ""}</td><td>${inCurrency(v.cash, p.currency)}</td>`;
      if (p.id === renaming) return `<tr><td colspan="5"><input id="pfName" value="${safe(p.name)}" maxlength="40" aria-label="New name"></td>
        <td><button type="button" data-save="${p.id}">Save</button> <button type="button" class="plain" data-stop>Cancel</button></td></tr>`;
      return `<tr><td>${safe(p.name)}${shown ? ' <span class="dim">open now</span>' : ""}</td><td>${p.currency}</td>${amounts}
        <td>${shown ? "" : `<button type="button" class="plain" data-open="${p.id}" aria-label="Open ${safe(p.name)}">Open</button> `}<button type="button" class="plain" data-rename="${p.id}" aria-label="Rename ${safe(p.name)}">Rename</button>
          ${p.id === 1 ? "" : `<button type="button" class="plain" data-remove="${p.id}" aria-label="Remove ${safe(p.name)}">Remove</button>`}</td></tr>`;
    }));
  }

  async function load() {
    const r = await api("/api/portfolios");
    all = r.portfolios;
    drawPick();
    drawList();
    if (!$("pfNew").currency.options.length) $("pfNew").currency.replaceChildren(...Object.entries(r.currencies).map(([code, name]) => new Option(`${code}, ${name}`, code, false, code === shownPortfolio.currency)));
    $("pfNew").querySelector("button").disabled = all.length >= r.most;
  }

  async function loadValues() {
    const id = ++latest;
    try {
      const r = await api("/api/portfolios/values");
      if (id !== latest) return;
      values = Object.fromEntries(r.portfolios.map(v => [v.id, v]));
      if (!renaming) drawList();
      $("pfTogether").textContent = r.portfolios.length < 2 ? "" : r.together === null ? "The total isn't known while a portfolio can't be valued."
        : `All of them together are worth ${inCurrency(r.together, r.currency)} at today's exchange rates.`;
    } catch (e) {
      if (id === latest) $("pfTogether").textContent = `Couldn't work out the values at ${clock()}: ${e.message}`;
    }
  }

  // Runs one change at a time
  async function work(status, job) {
    $("pfMsg").textContent = status;
    panel.querySelectorAll("button").forEach(b => b.disabled = true);
    let done = "";
    try {
      done = await job();
    } catch (e) {
      done = e.message;
    }
    panel.querySelectorAll("button").forEach(b => b.disabled = false);
    try {
      await load();
    } catch (e) {
      done ||= e.message;
    }
    $("pfMsg").textContent = done;
  }

  // Closes without making one, and forgets what was typed
  $("pfCancel").onclick = () => {
    $("pfNew").reset();
    $("pfNew").currency.value = shownPortfolio.currency;
    $("pfMsg").textContent = "";
    $("pfAsk").hidden = true;
    renaming = null;
    $("pfManage").click();
    $("pfManage").focus();
  };
  $("pfManage").onclick = () => {
    panel.hidden = !panel.hidden;
    $("pfManage").setAttribute("aria-expanded", !panel.hidden);
    $("pfManage").textContent = panel.hidden ? "Manage" : "Done";
    if (!panel.hidden) { drawList(); load().catch(e => $("pfMsg").textContent = e.message); loadValues(); }
  };
  $("pfNew").onsubmit = e => {
    e.preventDefault();
    const {name, currency, start} = $("pfNew");
    work("Creating…", async () => {
      const made = await api("/api/portfolios", {name: name.value, currency: currency.value, start: Number(start.value)});
      showPortfolio(made.id);
      return `Opening ${made.name}…`;
    });
  };
  const rename = id => work("Saving…", async () => {
    const saved = await api(`/api/portfolios/${id}`, {name: $("pfName").value}, "PUT");
    renaming = null;
    if (saved.id === shownPortfolio.id) shownPortfolio.name = saved.name;
    return "Renamed";
  });
  $("pfList").onkeydown = e => {
    if (e.target.id !== "pfName") return;
    if (e.key === "Enter") rename(renaming);
    if (e.key === "Escape") { renaming = null; drawList(); }
  };
  $("pfList").onclick = e => {
    const {open, rename: name, save, remove} = e.target.dataset;
    if (open) showPortfolio(open);
    if (name) { renaming = Number(name); drawList(); $("pfName").select(); }
    if (save) rename(save);
    if ("stop" in e.target.dataset) { renaming = null; drawList(); }
    if (!remove) return;
    const p = all.find(p => p.id === Number(remove));
    $("pfAsk").hidden = false;
    $("pfAsk").innerHTML = `<p style="margin:0 0 8px">Remove <b>${safe(p.name)}</b> with all its trades, orders, alerts and notes? The app first saves a copy of everything next to trades.db.</p>
      <div class="row"><button type="button" data-yes="${p.id}">Remove it</button><button type="button" class="plain" data-no>Keep it</button></div>`;
    $("pfAsk").querySelector("[data-no]").focus();
  };
  $("pfAsk").onclick = e => {
    const {yes} = e.target.dataset;
    if (!yes && !("no" in e.target.dataset)) return;
    $("pfAsk").hidden = true;
    if (yes) work("Removing…", async () => {
      const gone = await api(`/api/portfolios/${yes}`, null, "DELETE");
      if (gone.id === shownPortfolio.id) showPortfolio(1);
      loadValues();
      return `Removed. The copy from before is ${gone.copy}.`;
    });
  };
  document.addEventListener("autorefresh", () => { if (!panel.hidden) loadValues(); });
  load().catch(() => {});    // refresh() says so if the app can't be reached
})();
