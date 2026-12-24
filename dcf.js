// DCF valuation section. Uses $, api, money, tone and clock from index.html.
(() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #dcf label{display:grid;gap:4px;color:var(--dim)}
      #dcf label input{color:var(--text)}
      #dcf input[type=number]{width:130px}
      #dcf{align-items:end}
      #dcfMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #dcfCases{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:12px 0}
      #dcfCases>div{border:1px solid var(--line);padding:12px}
      #dcfCases b{display:block;font-size:20px;font-weight:600}
      #dcfCases span:first-child,#dcfNote{color:var(--dim)}
      #dcfTable{margin:12px 0}
      #dcfOut h3{font-size:14px;margin:20px 0 4px}
      #dcfGridNote{color:var(--dim)}
      #dcfGrid{margin:12px 0;min-width:560px}
      #dcfGrid span{display:block;font-size:12px}
      #dcfGrid .base{outline:2px solid var(--act);outline-offset:-2px;font-weight:600}
      #dcfWarn{color:var(--act);margin:8px 0;padding-left:18px}
    </style>
    <h2>DCF valuation</h2>
    <p>Estimates what a share is worth from the cash the company could make in the future. Leave a percentage empty to use one worked out from the company's own history.</p>
    <form id="dcf" class="row">
      <label>Company or ticker<input id="dcfSymbol" data-for="dcf" required maxlength="10"></label>
      <label>Year 1 growth %<input id="dcfGrowth" type="number" step="any" min="-50" max="100" placeholder="Auto"></label>
      <label>Discount rate %<input id="dcfDiscount" type="number" step="any" min="0.1" max="50" placeholder="Auto"></label>
      <label>Terminal growth %<input id="dcfTerminal" type="number" step="any" min="-5" max="10" placeholder="Auto"></label>
      <button>Calculate value</button>
      <button type="button" id="dcfReset" class="plain">Reset to auto</button>
    </form>
    <div id="dcfMsg" role="status"></div>
    <div id="dcfOut" hidden>
      <div id="dcfHead"></div>
      <div id="dcfCases"></div>
      <ul id="dcfWarn"></ul>
      <table id="dcfTable"></table>
      <h3>If the discount rate or growth is different</h3>
      <div id="dcfGridNote"></div>
      <table id="dcfGrid" aria-describedby="dcfGridNote"></table>
      <div id="dcfNote" class="note"></div>
    </div>`;
  $("panel-research").append(section);

  const fields = {growth: $("dcfGrowth"), discount: $("dcfDiscount"), terminal: $("dcfTerminal")};
  const cash = n => n == null ? "n/a" : money(n);
  const upside = n => n == null ? "n/a" : `${pct(Math.abs(n))} ${n >= 0 ? "above" : "below"} market`;
  let filled = {};   // numbers the model put in the boxes, so only the user's own are sent back
  let latest = 0;
  let calculating = 0;
  let result = null;   // the ticker and typed numbers behind the result on screen

  function clear() {
    Object.values(fields).forEach(f => f.value = "");
    filled = {};
    latest++;
    $("dcfOut").hidden = true;
    $("dcfMsg").textContent = "";
  }

  function draw(r) {
    $("dcfHead").textContent = `${r.name} (${r.symbol}), market price ${money(r.price)} `;
    $("dcfHead").append(Object.assign(document.createElement("button"), {type: "button", className: "link", textContent: "Tell me when this value changes",
      onclick: () => prepareAlert({kind: "value_change", symbol: r.symbol, option: "dcf"})}));
    $("dcfCases").innerHTML = r.cases.map(c => `<div><span>${c.case[0].toUpperCase() + c.case.slice(1)} case</span>
      <b>${cash(c.value)}</b><span class="${c.upside == null ? "" : tone(c.upside)}">${upside(c.upside)}</span></div>`).join("");
    $("dcfWarn").replaceChildren(...r.warnings.map(w => Object.assign(document.createElement("li"), {textContent: w})));
    const row = (name, cell) => `<tr><td>${name}</td>${r.cases.map(c => `<td>${cell(c)}</td>`).join("")}</tr>`;
    $("dcfTable").innerHTML = "<tr><th>Assumptions</th><th>Bear</th><th>Base</th><th>Bull</th></tr>" +
      row("Revenue growth, year 1", c => pct(c.rows[0].growth)) +
      row("Revenue growth, year 5", c => pct(c.rows[4].growth)) +
      row("Operating margin, year 5", c => pct(c.rows[4].margin)) +
      row("Growth after year 5", c => pct(c.terminal)) +
      row("Discount rate (WACC)", () => pct(r.inputs.discount)) +
      row("Free cash flow, year 5 ($ millions)", c => Math.round(c.rows[4].fcf).toLocaleString("en-US")) +
      row("Share of value from after year 5", c => pct(c.terminal_share));
    drawGrid(r);
    const a = r.assumptions;
    const investments = r.includes_investments ? "Cash includes short-term investments but not long-term ones."
      : "Cash leaves out short-term investments, so this undervalues companies that hold them.";
    const treasury = r.yield_date ? `The automatic discount rate starts from the 10-year US Treasury yield, ${pct(a.risk_free, 2)} on ${day(r.yield_date)}. ` : "";
    $("dcfNote").textContent = `Tax ${pct(a.tax)}, beta ${a.beta.toFixed(2)}. ` + treasury +
      `The forecast starts from the fiscal year ended ${day(r.fiscal_year_end)}. Cash and debt are from ${day(r.sheet_day)}, only the cash made after that day counts, and the value is as of ${day(r.today)}. ${investments} ` +
      (r.basis.others > 0 ? `${money(r.basis.others, "USD")} million belongs to other owners, such as partners in its subsidiaries, and is left out. ` : "") +
      "An estimate for learning, not investment advice.";
    $("dcfOut").hidden = false;
  }

  function drawGrid({price, sensitivity: {discounts, terminals, cells}}) {
    const cell = (c, isBase) => {
      return `<td${isBase ? ' class="base"' : ""}>${cash(c.value)}${c.upside == null ? "" : change(c.upside)}</td>`;
    };
    $("dcfGrid").innerHTML = `<tr><th>Discount rate</th>${terminals.map(t => `<th scope="col">${pct(t, 2)} growth</th>`).join("")}</tr>` +
      cells.map((row, i) => `<tr><th scope="row">${pct(discounts[i], 2)}</th>${row.map((c, j) => cell(c, i === 2 && j === 2)).join("")}</tr>`).join("");
    $("dcfGridNote").textContent = "Base case value per share. Each row is a discount rate, and each column is a growth rate after year 5. " +
      `The outlined cell is the base case above. The percentages compare each value with the market price of ${money(price)}.` +
      (cells.flat().some(c => c.value == null) ? " Cells show n/a where the discount rate isn't above zero and above growth." : "");
  }

  async function run() {
    const symbol = $("dcfSymbol").value.trim().toUpperCase();
    const query = new URLSearchParams();
    Object.entries(fields).forEach(([k, f]) => { if (f.value !== "" && f.value !== filled[k]) query.set(k, f.value); });
    const id = ++latest;
    $("dcfMsg").textContent = "Calculating…";
    calculating++;
    try {
      const r = await api(`/api/dcf/${encodeURIComponent(symbol)}?${query}`);
      if (id !== latest) return;
      Object.entries(fields).forEach(([k, f]) => {
        if (!query.has(k)) f.value = filled[k] = String(+(r.inputs[k] * 100).toFixed(2));
      });
      result = {symbol, query};
      draw(r);
      $("dcfMsg").textContent = "";
    } catch (e) {
      if (id !== latest) return;
      $("dcfOut").hidden = true;
      $("dcfMsg").textContent = e.message;
    } finally {
      calculating--;
    }
  }

  // Recalculates the result on screen at the latest price, without touching a box the user is in or has changed.
  async function update() {
    if ($("dcfOut").hidden || calculating) return;
    const {symbol, query} = result;
    const id = ++latest;
    try {
      const r = await api(`/api/dcf/${encodeURIComponent(symbol)}?${query}`);
      if (id !== latest) return;
      Object.entries(fields).forEach(([k, f]) => {
        if (!query.has(k) && f.value === filled[k] && f !== document.activeElement)
          f.value = filled[k] = String(+(r.inputs[k] * 100).toFixed(2));
      });
      draw(r);
      $("dcfMsg").textContent = `Updated at ${clock()}`;
    } catch (e) {
      if (id === latest) $("dcfMsg").textContent = `Couldn't update at ${clock()}: ${e.message}`;
    }
  }

  keepFresh($("dcfOut"), 3, update);
  $("dcf").onsubmit = e => { e.preventDefault(); run(); };
  $("dcfReset").onclick = () => { clear(); if ($("dcfSymbol").value.trim()) run(); };
  // Keeps the ticker and the numbers the user typed
  addClear($("dcfReset"), $("dcfOut"), $("dcfMsg"), () => {
    const typed = Object.entries(fields).filter(([k, f]) => f.value !== filled[k]).map(([, f]) => [f, f.value]);
    clear();
    typed.forEach(([f, value]) => f.value = value);
  });
  $("dcfSymbol").oninput = clear;    // one company's numbers shouldn't carry over to the next
})();
