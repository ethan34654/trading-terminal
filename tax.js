// Tax estimate for the country you live in: gains, dividends and interest by year, and what selling a stock now would add. Uses $, api, table and latestPortfolio from index.html.
(() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #taxForm label,#taxSale label{display:grid;gap:4px;color:var(--dim)}
      #taxForm input,#taxForm select,#taxSale input,#taxSale select{color:var(--text)}
      #taxForm,#taxSale{align-items:end}
      #taxForm input,#taxQty{width:130px}
      #taxFields{display:contents}
      #taxMsg,#taxSaleMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #taxStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 32px;margin:12px 0}
      #taxStats span,#taxNote{color:var(--dim)}
      #taxStats b{display:block;font-size:20px;font-weight:600}
      #taxBody h3{font-size:14px;margin:18px 0 6px}
      #taxSaleOut{border-left:3px solid var(--act);padding:2px 0 2px 10px;max-width:90ch}
      #taxNote{padding-left:18px;max-width:90ch}
      #taxYears td,#taxYears th,#taxSales td,#taxSales th{white-space:nowrap}
      #taxSales .denied{color:var(--dim)}
    </style>
    <h2>Tax estimate</h2>
    <p>What this account would owe if it were real and in a regular, taxable account. Nothing is taken out of your cash.</p>
    <form id="taxForm" class="row">
      <label>Which country do you live in?<select id="taxCountry" required><option value="">Choose your country</option></select></label>
      <div id="taxFields"></div>
      <button id="taxGo" hidden>Estimate my tax</button>
    </form>
    <div id="taxMsg" role="status"></div>
    <div id="taxBody" hidden>
      <div id="taxStats"></div>
      <h3>What if I sell now?</h3>
      <form id="taxSale" class="row">
        <label>Stock<select id="taxSymbol"></select></label>
        <label>Shares<input id="taxQty" type="number" min="1" step="1" required></label>
        <button>Estimate the tax</button>
      </form>
      <div id="taxSaleMsg" role="status"></div>
      <div id="taxSaleOut" hidden></div>
      <h3>By year</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Tax by year"><table id="taxYears"></table></div>
      <h3>Your sales</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Sales and their gains"><table id="taxSales"></table></div>
      <ul id="taxNote" class="note"></ul>
    </div>`;
  $("cashSum").closest("section").after(section);

  let currency = "USD";
  const cash = n => (Math.abs(n) < 0.005 ? 0 : n).toLocaleString(currency === "INR" ? "en-IN" : "en-US", {style: "currency", currency});
  const symbolOf = code => (0).toLocaleString("en-US", {style: "currency", currency: code, maximumFractionDigits: 0}).replace("0", "").trim();
  const count = n => `${n.toLocaleString("en-US", {maximumFractionDigits: 4})} ${n === 1 ? "share" : "shares"}`;
  let request = 0, saleRequest = 0;    // so an older, slower reply can't replace a newer one
  let sold = "";                       // what the holdings list was made from
  let countries = null;

  // The country and its answers are kept in this browser only: {country, answers: {CA: {income, choice}, ...}}
  const home = {answers: {}, ...JSON.parse(localStorage.getItem("taxHome") || "{}")};
  let ready = false;    // whether the chosen country has all its answers

  const query = () => `/api/tax?${new URLSearchParams({country: home.country, ...home.answers[home.country]})}`;

  // The questions for the chosen country, filled with the answers from last time
  function ask(code) {
    const c = countries[code], old = home.answers[code] || {};
    $("taxGo").hidden = !c;
    $("taxFields").innerHTML = !c ? "" : [
      c.choice ? `<label>${c.choice.question}<select name="choice">${Object.entries(c.choice.options).map(([k, name]) => `<option value="${k}">${name}</option>`).join("")}</select></label>` : "",
      c.asks_income ? `<label>Your other income in a year, ${symbolOf(c.currency)}<input name="income" type="number" min="0" max="1000000000" step="any" required placeholder="Before tax"></label>` : "",
      ...c.extras.map(x => `<label>${x.question}<input name="${x.key}" type="number" min="0" max="100" step="any" required></label>`),
    ].join("");
    $("taxFields").querySelectorAll("[name]").forEach(el => {
      const usual = el.name === "choice" ? c.choice.usual : c.extras.find(x => x.key === el.name)?.usual;
      el.value = old[el.name] ?? usual ?? "";
    });
  }

  function hide(text = "") {
    request++;
    ready = false;
    clearSale();
    $("taxBody").hidden = true;
    $("taxMsg").textContent = text;
  }

  function fillStocks() {
    const holdings = latestPortfolio?.holdings || [];
    const key = holdings.map(h => `${h.symbol}:${h.qty}`).join();
    if (key === sold) return;
    sold = key;
    const chosen = $("taxSymbol").value;
    $("taxSymbol").innerHTML = holdings.map(h => `<option>${h.symbol}</option>`).join("");
    if (holdings.some(h => h.symbol === chosen)) $("taxSymbol").value = chosen;
    $("taxSale").hidden = !holdings.length;
    allShares();
    if (!holdings.length) $("taxSaleMsg").textContent = "You don't own any stocks right now.";
  }
  function allShares() {
    const h = latestPortfolio?.holdings.find(h => h.symbol === $("taxSymbol").value);
    $("taxQty").max = $("taxQty").value = h ? h.qty : "";
    clearSale();
  }
  function clearSale() {
    saleRequest++;
    $("taxSaleOut").hidden = true;
    $("taxSaleMsg").textContent = "";
  }

  const amount = s => `${(s.what === "bond" ? s.qty * 100 : s.qty).toLocaleString("en-US", {maximumFractionDigits: s.what === "stock" ? 4 : 2})}${s.what === "bond" ? " face value" : ""}`;

  // How long the shares in a sale were held, for the countries where that changes the tax
  const held = s => Math.abs(s.short) > 0.005 && Math.abs(s.long) > 0.005 ? `${cash(s.long)} long-term, ${cash(s.short)} short-term`
    : Math.abs(s.long) > 0.005 ? "Long-term" : Math.abs(s.short) > 0.005 ? "Short-term" : "";

  function draw(r) {
    currency = r.currency;
    const y = r.years.find(y => y.year === r.this_year);
    const net = y.gains + y.losses;
    $("taxStats").innerHTML = [
      [`Estimated tax for ${y.label}`, cash(y.tax), r.others ? "on your gains, dividends and interest" : "on your gains and dividends"],
      [net < 0 ? "Net capital loss" : "Net capital gain", cash(Math.abs(net)), `${y.sales} ${y.sales === 1 ? "sale" : "sales"}, tax ${cash(y.gains_tax)}`],
      ["Dividends", cash(y.dividends), `tax ${cash(y.dividend_tax)}${y.withheld > 0.005 ? `, of which the US keeps ${cash(y.withheld)}` : ""}`],
      ...(r.others ? [["Interest", cash(y.interest), "from your bonds"], ...(Math.abs(y.as_income) > 0.005 ? [["Taxed like income", cash(y.as_income), "gains less losses on bonds or other currencies"]] : []),
        ["Tax on interest and other income", cash(y.income_tax), "at the rates for your income"]] : []),
      ...(y.losses_left > 0.005 ? [["Losses to use in later years", cash(y.losses_left), "they lower future capital gains"]] : []),
    ].map(([name, value, more]) => `<div><span>${name}</span><b>${value}</b><span>${more}</span></div>`).join("");
    table($("taxYears"), ["Tax year", "Gains", "Losses", "Taxable gains", "Dividends", "Tax on gains", "Tax on dividends", ...(r.others ? ["Interest", "Like income", "Tax on both"] : []), "Total tax"], r.years.map(y =>
      `<tr><td>${y.label}</td><td>${cash(y.gains)}</td><td>${cash(y.losses)}</td><td>${cash(y.taxable)}</td><td>${cash(y.dividends)}</td><td>${cash(y.gains_tax)}</td><td>${cash(y.dividend_tax)}</td>${r.others ? `<td>${cash(y.interest)}</td><td>${cash(y.as_income)}</td><td>${cash(y.income_tax)}</td>` : ""}<td><b>${cash(y.tax)}</b></td></tr>`));
    table($("taxSales"), ["Date", r.others ? "What" : "Stock", r.others ? "Amount" : "Shares", "Sold for", "Cost", "Gain or loss"], r.sales.map(s =>
      `<tr><td>${day(s.date)}${r.years.length > 1 ? ` <span class="denied">counts in ${r.years.find(y => y.year === s.year).label}</span>` : ""}</td><td>${safe(s.symbol)}</td><td>${amount(s)}</td><td>${cash(s.proceeds)}</td><td>${cash(s.cost)}</td>
        <td>${cash(s.gain)}${r.terms && s.treated === "gain" ? `<div class="denied">${held(s)}</div>` : ""}${s.treated === "income" ? `<div class="denied">Taxed like income</div>` : s.treated ? "" : `<div class="denied">Not in this estimate</div>`}${s.denied > 0.005 ? `<div class="denied">${cash(s.denied)} of loss doesn't count yet</div>` : ""}${s.watch_until ? `<div class="denied">${r.watch.replace("{symbol}", safe(s.symbol)).replace("{date}", day(s.watch_until))}</div>` : ""}</td></tr>`),
      r.others ? "No sales yet. Only what you have sold can have a taxable gain." : "No sales yet. Only shares you have sold can have a taxable gain.");
    $("taxNote").innerHTML = [
      ...(r.other_years ? [`Every year shown uses the ${r.rates_label} rates, so other years are less exact.`] : []),
      ...r.notes.slice(0, -1),
      ...(r.currency === r.own ? [] : [`Each trade and dividend is converted to ${r.currency} at that day's exchange rate, so a stock can have a gain even if its price didn't move. The latest rate is ${r.rate.toFixed(4)} for 1 ${r.own} (${day(r.rate_date)}). Gains on the ${r.own} you hold as cash are left out.`]),
      r.notes.at(-1),
    ].map(text => `<li>${text}</li>`).join("");
    $("taxBody").hidden = false;
    fillStocks();
  }

  async function load() {
    if (!ready) return;
    const id = ++request;
    try {
      const r = await api(query());
      if (id !== request) return;
      $("taxMsg").textContent = "";
      draw(r);
    } catch (e) {
      if (id === request) $("taxMsg").textContent = e.message;
    }
  }

  // Asks for the country first. If it was answered before, goes straight to the estimate.
  async function start() {
    try {
      countries ??= await api("/api/tax/countries");
    } catch (e) {
      return $("taxMsg").textContent = e.message;
    }
    if ($("taxCountry").options.length > 1) return;
    $("taxCountry").insertAdjacentHTML("beforeend", Object.entries(countries).map(([k, c]) => `<option value="${k}">${c.name}</option>`).join(""));
    if (!countries[home.country]) return;
    $("taxCountry").value = home.country;
    ask(home.country);
    ready = $("taxForm").checkValidity();
    if (ready) $("taxMsg").textContent = "Loading…";
    load();
  }

  $("taxCountry").onchange = () => {
    ask($("taxCountry").value);
    hide();
  };
  addClear($("taxGo"), $("taxBody"), $("taxMsg"), () => hide());    // the answers stay
  // An estimate for other answers would be easy to misread
  $("taxFields").oninput = () => hide("Click Estimate my tax to use your new answers.");
  $("taxForm").onsubmit = e => {
    e.preventDefault();
    hide("Working it out…");
    home.country = $("taxCountry").value;
    home.answers[home.country] = Object.fromEntries([...$("taxFields").querySelectorAll("[name]")].map(el => [el.name, el.value]));
    localStorage.setItem("taxHome", JSON.stringify(home));
    ready = true;
    load();
  };
  addClear($("taxSale").querySelector("button"), $("taxSaleOut"), $("taxSaleMsg"), clearSale);
  $("taxSymbol").onchange = allShares;
  $("taxQty").oninput = clearSale;
  $("taxSale").onsubmit = async e => {
    e.preventDefault();
    clearSale();
    const id = saleRequest;
    $("taxSaleMsg").textContent = "Working it out…";
    try {
      const {sale: s, this_label} = await api(`${query()}&symbol=${encodeURIComponent($("taxSymbol").value)}&qty=${$("taxQty").value}`);
      if (id !== saleRequest) return;
      $("taxSaleMsg").textContent = "";
      const raw = s.gain - s.denied;
      $("taxSaleOut").textContent = [
        `Selling ${count(s.qty)} of ${s.symbol} now would bring in about ${cash(s.proceeds)}, for a ${raw < 0 ? "loss" : "gain"} of ${cash(Math.abs(raw))}.`,
        s.denied > 0.005 ? `${cash(s.denied)} of that loss wouldn't count yet, because you bought ${s.symbol} in the past 30 days and would still own some.` : "",
        s.extra_tax > 0.005 ? `It would add about ${cash(s.extra_tax)} to your ${this_label} tax.`
          : s.extra_tax < -0.005 ? `It would lower your ${this_label} tax by about ${cash(-s.extra_tax)}.` : `It wouldn't change your ${this_label} tax.`,
        s.watch_until ? `Buying ${s.symbol} again within 30 days could change that.` : "",
      ].filter(Boolean).join(" ");
      $("taxSaleOut").hidden = false;
    } catch (err) {
      if (id === saleRequest) $("taxSaleMsg").textContent = err.message;
    }
  };
  document.addEventListener("portfolio", () => { fillStocks(); countries ? load() : start(); });
  start();
})();
