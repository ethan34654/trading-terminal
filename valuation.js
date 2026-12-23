// Valuation calculators: every method side by side, and one of them in detail. Uses $, api, money, tone and clock from index.html.
(() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #val label,#valInputs label{display:grid;gap:4px;color:var(--dim)}
      #val,#valInputs{align-items:end}
      #valInputs{margin:12px 0}
      #valSymbol,#valInputs input{color:var(--text);width:130px}
      #valInputs input.wide{width:min(330px,80vw)}
      #valMsg,#valModelMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #valAll td:last-child,#valAll th:last-child{text-align:left;padding-left:20px;color:var(--dim)}
      #valAll{min-width:720px}
      #valAll td:not(:last-child){white-space:nowrap}
      #valAll tr.open{background:var(--bg)}
      #valAll tr.open td:first-child{box-shadow:inset 3px 0 var(--act);padding-left:12px}
      #valOut h3{font-size:16px;margin:24px 0 4px}
      #valOut h4{font-size:14px;margin:18px 0 4px}
      #valBig{font-size:24px;font-weight:600}
      #valOut .dim,#valNote{color:var(--dim)}
      #valOut p{margin:4px 0;max-width:80ch}
      #valWarn{color:var(--act);margin:8px 0;padding-left:18px}
      #valDetail table{margin:8px 0;min-width:560px}
      #valDetail .base{outline:2px solid var(--act);outline-offset:-2px;font-weight:600}
      #valDetail td .under{display:block;font-size:12px}
      #valDetail td{vertical-align:top}
      #valDetail td.why{text-align:left;color:var(--dim)}
    </style>
    <h2>Valuation calculators</h2>
    <form id="val" class="row">
      <label>Ticker<input id="valSymbol" required maxlength="10"></label>
      <button>Compare methods</button>
    </form>
    <div id="valMsg" role="status">Values a stock in five ways. Then open one to change its numbers.</div>
    <div id="valOut" hidden>
      <div id="valHead"></div>
      <table id="valAll"></table>
      <h3 id="valTitle"></h3>
      <p id="valAbout" class="dim"></p>
      <form id="valInputs" class="row"></form>
      <div id="valModelMsg" role="status"></div>
      <div id="valModel">
        <div id="valBig"></div>
        <div id="valChange"></div>
        <ul id="valWarn"></ul>
        <div id="valDetail"></div>
      </div>
      <p id="valNote">Estimates for learning, not investment advice. The methods often disagree, and the gap between them shows how uncertain a value is.</p>
    </div>`;
  $("panel-research").append(section);

  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const pct = (n, digits = 1) => n == null ? "n/a" : `${n < 0 ? "−" : ""}${Math.abs(n * 100).toFixed(digits)}%`;
  const times = n => n == null ? "n/a" : `${n.toFixed(n < 10 ? 2 : 1)}×`;
  const against = n => n == null ? "" : `<span class="${tone(n)}">${pct(Math.abs(n))} ${n >= 0 ? "above" : "below"}</span>`;
  const number = (key, label, min, max) => ({key, label, min, max});

  const MODELS = {
    dcf: {name: "DCF", suits: "Companies with steady free cash flow. Its details are in DCF valuation above."},
    dividends: {
      name: "Dividend discount", suits: "Companies that pay out most of their profit",
      about: "Adds up all future dividends in today's money. The dividend grows at one rate for 5 years and at another forever after that.",
      inputs: [number("growth", "Dividend growth, 5 years %", -50, 100), number("terminal", "Growth after year 5 %", -5, 10), number("discount", "Discount rate %", 0.1, 50)]
    },
    residual: {
      name: "Residual income", suits: "Banks, insurers and others whose assets are mostly on the books",
      about: "Starts from book value per share, then adds the profit above what shareholders ask for. That extra return shrinks in a straight line until it is gone.",
      inputs: [number("roe", "Return on equity %", -100, 300), number("book_growth", "Book value growth %", -20, 30),
        {...number("years", "Years until it's gone", 1, 30), whole: true}, number("discount", "Discount rate %", 0.1, 50)]
    },
    comparable: {
      name: "Comparable companies", suits: "Companies with several similar ones to compare",
      about: "Asks what the stock would cost if investors paid as much for its profit, sales and assets as they pay for similar companies.",
      inputs: [{key: "peers", label: "Compare with (up to 8 tickers)", text: true}, number("premium", "Premium or discount %", -90, 200)]
    },
    reverse: {
      name: "Reverse DCF", suits: "Checking what today's price already expects",
      about: "Turns the DCF around: it starts from today's price and finds the sales growth that would justify it.",
      inputs: [number("discount", "Discount rate %", 0.1, 50), number("terminal", "Growth after year 5 %", -5, 10), number("margin", "Operating margin %", -50, 100)]
    }
  };

  let shown = null;        // the last reply with every method
  let open = "dividends";
  let typed = {};          // {model: {input: what the user typed}}
  let results = {};        // {model: its last reply}
  let latest = 0, latestModel = 0;    // so an older, slower reply can't replace a newer one
  let timer;

  const automatic = model => shown.models.find(m => m.model === model);
  const changed = model => Object.keys(typed[model] || {}).length > 0;

  function drawAll() {
    $("valHead").textContent = `${shown.name} (${shown.symbol}), market price ${money(shown.price)}`;
    $("valAll").innerHTML = "<tr><th>Method</th><th>Value per share</th><th>Against the price</th><th>Suits</th></tr>" + shown.models.map(auto => {
      const model = MODELS[auto.model], r = results[auto.model] || auto;
      const name = auto.model === "dcf" ? model.name : `<button class="link" data-model="${auto.model}" aria-pressed="${auto.model === open}">${model.name}</button>`;
      const yours = changed(auto.model) ? ' <span class="dim">your numbers</span>' : "";
      const row = `<tr class="${auto.model === open ? "open" : ""}"><td>${name}${yours}</td>`;
      if (r.missing) return `${row}<td>n/a</td><td></td><td>${safe(r.missing)}</td></tr>`;
      if (auto.model === "reverse") return `${row}<td colspan="2">${r.implied == null ? "No growth rate fits" : `Needs ${pct(r.implied)} growth`}</td><td>${model.suits}</td></tr>`;
      return `${row}<td>${r.value == null ? "n/a" : money(r.value)}</td><td>${against(r.upside)}</td><td>${model.suits}</td></tr>`;
    }).join("");
  }

  const written = (input, r) => input.text || input.whole ? String(r.inputs[input.key]) : String(+(r.inputs[input.key] * 100).toFixed(2));

  // Leaves a box the user has changed or is in alone
  function fillInputs(r) {
    for (const input of MODELS[open].inputs) {
      const box = $(`val-${input.key}`);
      if (typed[open]?.[input.key] === undefined && r.inputs && box !== document.activeElement) box.value = written(input, r);
    }
  }

  function openModel(name) {
    open = name;
    const model = MODELS[name];
    $("valTitle").textContent = model.name;
    $("valAbout").textContent = model.about;
    $("valInputs").innerHTML = model.inputs.map(i => `<label>${i.label}<input id="val-${i.key}" data-key="${i.key}" ${i.text ? 'class="wide" maxlength="110"'
      : `type="number" step="${i.whole ? 1 : "any"}" min="${i.min}" max="${i.max}"`}></label>`).join("") +
      '<button type="button" class="plain" id="valReset">Reset to automatic</button>';
    for (const [key, value] of Object.entries(typed[name] || {})) if ($(`val-${key}`)) $(`val-${key}`).value = value;
    clearTimeout(timer);
    latestModel++;
    $("valModelMsg").textContent = "";
    drawModel(results[name] || automatic(name));
  }

  function drawModel(r) {
    drawAll();
    fillInputs(r);
    document.dispatchEvent(new CustomEvent("valued", {detail: {model: open, symbol: shown.symbol, price: shown.price, reply: r}}));   // workspace.js can save it
    $("valModel").hidden = !!r.missing;
    if (r.missing) {
      $("valModelMsg").textContent = r.missing;
      return;
    }
    const auto = automatic(open);
    if (open === "reverse") {
      $("valBig").textContent = r.implied == null ? "No growth rate fits today's price" : `Today's price needs sales to grow ${pct(r.implied)} next year`;
      $("valChange").textContent = (r.average == null ? "" : r.implied > 0.05 ? `Growth then slows to 5% by year 5, which averages ${pct(r.average)} a year. ` : "It then needs the same growth each year until year 5. ") +
        `Its sales changed by ${pct(r.past)} a year over the past ${r.past_years} years.` +
        (changed(open) && auto.implied != null && r.implied != null ? ` With the automatic numbers, the price needs ${pct(auto.implied)}.` : "");
    } else {
      $("valBig").innerHTML = r.value == null ? "n/a" : `${money(r.value)} per share`;
      const move = changed(open) && r.value != null && auto.value != null
        ? ` Your numbers ${r.value >= auto.value ? "add" : "take off"} ${money(Math.abs(r.value - auto.value))} compared with the automatic ${money(auto.value)}.` : "";
      $("valChange").innerHTML = r.value == null ? "" : `${against(r.upside)} the market price of ${money(shown.price)}.${move}`;
    }
    $("valWarn").replaceChildren(...r.warnings.map(w => Object.assign(document.createElement("li"), {textContent: w})));
    $("valDetail").innerHTML = DETAIL[open](r);
  }

  function grid(r, title, column) {
    const {rows, columns, cells} = r.grid;
    return `<h4>${title}</h4><p class="dim">Value per share. Each row is a discount rate. The outlined cell uses the numbers above.</p>
      <table><tr><th>Discount rate</th>${columns.map(c => `<th scope="col">${pct(c)} ${column}</th>`).join("")}</tr>` +
      cells.map((row, i) => `<tr><th scope="row">${pct(rows[i], 2)}</th>${row.map((v, j) => `<td${i === 2 && j === 2 ? ' class="base"' : ""}>${v == null ? "n/a"
        : `${money(v)}<span class="under ${tone(v - shown.price)}">${v >= shown.price ? "+" : "−"}${pct(Math.abs(v / shown.price - 1))}</span>`}</td>`).join("")}</tr>`).join("") + "</table>";
  }

  const DETAIL = {
    dividends: r => `<p>Its dividend is now ${money(r.facts.dividend)} per share a year.${r.facts.payout ? ` It pays out ${pct(r.facts.payout, 0)} of its profit.` : ""}
      ${pct(r.facts.later_share, 0)} of the value comes from after year 5.</p>` + grid(r, "If the discount rate or dividend growth is different", "growth"),
    residual: r => `<p>Book value is ${money(r.facts.book)} per share, and the extra profit ${r.facts.extra >= 0 ? "adds" : "takes off"} ${money(Math.abs(r.facts.extra))}.</p>` +
      grid(r, "If the discount rate or return on equity is different", "return") +
      `<h4>Year by year</h4><div class="scroll" tabindex="0" role="region" aria-label="Residual income year by year"><table><tr><th>Year</th><th>Return on equity</th><th>Book value at the start</th><th>Profit above what shareholders ask for</th></tr>${
        r.rows.map(y => `<tr><td>${y.year}</td><td>${pct(y.roe)}</td><td>${money(y.book)}</td><td>${money(y.extra)}</td></tr>`).join("")}</table></div>`,
    comparable: r => (r.low == null ? "" : `<p>The value is the middle of the ticked multiples below, which range from ${money(r.low)} to ${money(r.high)}.</p>`) +
      `<h4>What each multiple says</h4><table><tr><th>Multiple</th><th>${safe(shown.symbol)}</th><th>Middle of the others</th><th>Value per share</th><th>Against the price</th></tr>${
        r.methods.map(m => `<tr><td><label><input type="checkbox" data-use="${m.name}" ${m.used ? "checked" : ""} ${m.value == null ? "disabled" : ""}> ${m.name}</label></td><td>${times(m.own)}</td><td>${times(m.median)}</td>` +
          (m.value == null ? `<td colspan="2" class="why">${safe(m.missing)}</td></tr>` : `<td>${money(m.value)}</td><td>${against(m.value / shown.price - 1)}</td></tr>`)).join("")}</table>
      <h4>The companies</h4><table><tr><th>Company</th><th>Market value</th>${r.methods.map(m => `<th>${m.name}</th>`).join("")}</tr>${
        r.peers.map(p => `<tr><td>${safe(p.symbol)}${p.name ? `<span class="dim under">${safe(p.name)}</span>` : ""}</td>` + (p.problem ? `<td class="why" colspan="${r.methods.length + 1}">${safe(p.problem)}</td></tr>`
          : `<td>${p.cap ? `$${p.cap.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 1})}` : "n/a"}</td>${r.methods.map(m => `<td>${times(p.multiples[m.name])}</td>`).join("")}</tr>`)).join("")}</table>`,
    reverse: r => `<h4>What other growth rates would be worth</h4><table><tr><th>Sales growth next year</th><th>Value per share</th><th>Against the price</th></tr>${
      r.table.map(t => `<tr><td>${pct(t.growth)}</td><td>${t.value == null ? "n/a" : money(t.value)}</td><td>${t.value == null ? "" : against(t.value / shown.price - 1)}</td></tr>`).join("")}</table>
      <p class="dim">Uses the same model as DCF valuation above, with figures from the fiscal year ended ${r.fiscal_year_end}.</p>`
  };

  function modelUrl(model) {
    const query = new URLSearchParams(Object.entries(typed[model] || {}).filter(([, value]) => value.trim() !== ""));
    return `/api/valuation/${encodeURIComponent(shown.symbol)}/${model}?${query}`;
  }

  async function recalculate() {
    clearTimeout(timer);
    const id = ++latestModel, model = open;
    if (!$("valInputs").reportValidity()) return;
    if (!changed(model)) {
      delete results[model];
      $("valModelMsg").textContent = "";
      drawModel(automatic(model));
      return;
    }
    $("valModelMsg").textContent = "Calculating…";
    try {
      const r = await api(modelUrl(model));
      if (id !== latestModel) return;
      results[model] = r;
      $("valModelMsg").textContent = "";
      drawModel(r);
    } catch (e) {
      if (id === latestModel) $("valModelMsg").textContent = `${e.message}. The numbers below are from before this change.`;
    }
  }

  function clear() {
    latest++;
    latestModel++;
    clearTimeout(timer);
    shown = null;
    typed = {};
    results = {};
    $("valOut").hidden = true;
    $("valMsg").textContent = "Values a stock in five ways. Then open one to change its numbers.";
  }

  async function run() {
    const symbol = $("valSymbol").value.trim().toUpperCase();
    clear();
    const id = latest;
    $("valMsg").textContent = "Working out every method. The first time can take a few seconds…";
    try {
      const r = await api(`/api/valuation/${encodeURIComponent(symbol)}`);
      if (id !== latest) return;
      shown = r;
      // Start on a method that works for this company
      if (automatic(open).missing) open = r.models.find(m => m.model !== "dcf" && !m.missing)?.model || open;
      openModel(open);
      $("valOut").hidden = false;
      $("valMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("valMsg").textContent = e.message;
    }
  }

  // Follows the latest price, and keeps the numbers the user typed
  async function update() {
    if (!shown) return;
    const id = latest, model = latestModel;
    const mine = Object.keys(typed).filter(changed);
    try {
      const [all, ...own] = await Promise.all([api(`/api/valuation/${encodeURIComponent(shown.symbol)}`), ...mine.map(m => api(modelUrl(m)))]);
      if (id !== latest || model !== latestModel) return;    // something changed meanwhile, and the next refresh catches up
      shown = all;
      mine.forEach((m, i) => results[m] = own[i]);
      drawModel(results[open] || automatic(open));
      $("valMsg").textContent = `Updated at ${clock()}`;
    } catch (e) {
      if (id === latest) $("valMsg").textContent = `Couldn't update at ${clock()}: ${e.message}`;
    }
  }

  $("val").onsubmit = e => { e.preventDefault(); run(); };
  addClear($("val").querySelector("button"), $("valOut"), $("valMsg"), clear);
  $("valSymbol").oninput = clear;
  $("valAll").onclick = e => {
    const {model} = e.target.dataset;
    if (!model) return;
    openModel(model);
    $("valAll").querySelector(`[data-model=${model}]`).focus();
  };
  $("valInputs").oninput = e => {
    const {key} = e.target.dataset;
    typed[open] ??= {};
    if (e.target.value.trim() === "" && !e.target.validity.badInput) delete typed[open][key];    // empty means automatic
    else typed[open][key] = e.target.value;
    clearTimeout(timer);
    latestModel++;
    timer = setTimeout(recalculate, key === "peers" ? 1200 : 400);
  };
  $("valInputs").onsubmit = e => { e.preventDefault(); recalculate(); };
  $("valInputs").onclick = e => {
    if (e.target.id !== "valReset") return;
    delete typed[open];
    recalculate();
  };
  $("valDetail").onchange = e => {
    if (!e.target.dataset.use) return;
    const boxes = [...$("valDetail").querySelectorAll("[data-use]")];
    typed[open] ??= {};
    if (boxes.every(b => b.checked || b.disabled)) delete typed[open].use;
    else typed[open].use = boxes.filter(b => b.checked).map(b => b.dataset.use).join() || "none";
    recalculate();
  };
  document.addEventListener("autorefresh", update);
  $("valSymbol").value = $("symbol").value;
  $("search").addEventListener("submit", () => {
    clear();
    $("valSymbol").value = $("symbol").value;
  });
})();
