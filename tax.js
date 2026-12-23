// Tax estimate for Canada: capital gains and dividends by year, and what selling a stock now would add. Uses $, api, table and latestPortfolio from index.html.
(() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #taxForm label,#taxSale label{display:grid;gap:4px;color:var(--dim)}
      #taxForm input,#taxForm select,#taxSale input,#taxSale select{color:var(--text)}
      #taxForm,#taxSale{align-items:end}
      #taxIncome,#taxQty{width:130px}
      #taxMsg,#taxSaleMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #taxStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 32px;margin:12px 0}
      #taxStats span,#taxNote{color:var(--dim)}
      #taxStats b{display:block;font-size:20px;font-weight:600}
      #taxBody h3{font-size:14px;margin:18px 0 6px}
      #taxSaleOut{border-left:3px solid var(--act);padding:2px 0 2px 10px;max-width:90ch}
      #taxNote{padding-left:18px;max-width:100ch}
      #taxYears td,#taxYears th,#taxSales td,#taxSales th{white-space:nowrap}
      #taxSales .denied{color:var(--dim)}
    </style>
    <h2>Tax estimate (Canada)</h2>
    <p>What this account would owe if it were real and in a regular, taxable account. Amounts are in Canadian dollars. Nothing is taken out of your cash.</p>
    <form id="taxForm" class="row">
      <label>Province or territory<select id="taxProvince"><option value="ON">Ontario</option></select></label>
      <label>Your other income in a year, C$<input id="taxIncome" type="number" min="0" max="100000000" step="any" required></label>
      <button>Update</button>
    </form>
    <div id="taxMsg" role="status">Loading…</div>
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
      <h3>How it is worked out</h3>
      <ul id="taxNote"></ul>
    </div>`;
  $("cashForm").closest("section").after(section);

  const cad = n => (Math.abs(n) < 0.005 ? 0 : n).toLocaleString("en-CA", {style: "currency", currency: "CAD"}).replace("$", "C$");
  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const count = n => `${n.toLocaleString("en-US", {maximumFractionDigits: 4})} ${n === 1 ? "share" : "shares"}`;
  let request = 0, saleRequest = 0;    // so an older, slower reply can't replace a newer one
  let sold = "";                       // what the holdings list was made from

  // Kept in this browser only
  const saved = JSON.parse(localStorage.getItem("tax") || "{}");
  $("taxIncome").value = saved.income ?? 60000;
  let province = saved.province || "ON";

  const query = () => `/api/tax?province=${province}&income=${encodeURIComponent($("taxIncome").value || 0)}`;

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

  function draw(r) {
    $("taxProvince").innerHTML = Object.entries(r.provinces).map(([k, name]) => `<option value="${k}">${name}</option>`).join("");
    $("taxProvince").value = province;
    const y = r.years.find(y => y.year === r.this_year);
    const net = y.gains + y.losses;
    $("taxStats").innerHTML = [
      [`Estimated tax for ${y.year}`, cad(y.tax), "on top of the tax on your other income"],
      [net < 0 ? "Net capital loss" : "Net capital gain", cad(Math.abs(net)), `${y.sales} ${y.sales === 1 ? "sale" : "sales"}, tax ${cad(y.gains_tax)}`],
      ["Dividends", cad(y.dividends), `tax ${cad(y.dividend_tax)}, of which the US keeps ${cad(y.withheld)}`],
      ...(y.losses_left > 0.005 ? [["Losses to use in later years", cad(y.losses_left), "they lower future capital gains"]] : []),
    ].map(([name, value, more]) => `<div><span>${name}</span><b>${value}</b><span>${more}</span></div>`).join("");
    table($("taxYears"), ["Tax year", "Gains", "Losses", "Taxable half", "Dividends", "Tax on gains", "Tax on dividends", "Total tax"], r.years.map(y =>
      `<tr><td>${y.year}</td><td>${cad(y.gains)}</td><td>${cad(y.losses)}</td><td>${cad(y.taxable)}</td><td>${cad(y.dividends)}</td><td>${cad(y.gains_tax)}</td><td>${cad(y.dividend_tax)}</td><td><b>${cad(y.tax)}</b></td></tr>`));
    table($("taxSales"), ["Date", "Stock", "Shares", "Sold for", "Cost", "Gain or loss"], r.sales.map(s =>
      `<tr><td>${day(s.date)}${s.year !== Number(s.date.slice(0, 4)) ? ` <span class="denied">counts in ${s.year}</span>` : ""}</td><td>${s.symbol}</td><td>${s.qty.toLocaleString("en-US", {maximumFractionDigits: 4})}</td><td>${cad(s.proceeds)}</td><td>${cad(s.cost)}</td>
        <td>${cad(s.gain)}${s.denied > 0.005 ? `<div class="denied">${cad(s.denied)} of loss doesn't count yet</div>` : ""}${s.watch_until ? `<div class="denied">Buying ${s.symbol} by ${day(s.watch_until)} could cancel this loss</div>` : ""}</td></tr>`),
      "No sales yet. Only shares you have sold can have a taxable gain.");
    $("taxNote").innerHTML = [
      `It uses federal and provincial rates for ${r.rates_year}${r.years.some(y => y.year !== r.rates_year) ? ", for every year shown" : ""}, and only the basic personal credit. Ontario's health premium and other credits, deductions and benefits are left out.`,
      "Half of a capital gain is added to your income. Losses lower gains in the same year, and what is left carries forward.",
      `Each purchase and sale is converted at that day's exchange rate, so a stock can have a gain in Canadian dollars even if its US price didn't move. The latest rate is ${r.rate.toFixed(4)} (${day(r.rate_date)}).`,
      "If you sell at a loss and also buy the same stock from 30 days before to 30 days after, and still own shares at the end of that time, some or all of the loss doesn't count yet. It is added to the cost of the shares you keep.",
      "All dividends are treated as foreign, which suits US companies: fully taxed, with 15% kept by the US and counted towards your Canadian tax. Canadian companies' dividends are usually taxed less than shown here.",
      "A TFSA or RRSP works differently. Gains inside them aren't taxed each year. The app also ignores exchange gains on US dollars you hold as cash.",
      "This is a learning tool, not tax advice.",
    ].map(text => `<li>${text}</li>`).join("");
    $("taxBody").hidden = false;
    fillStocks();
  }

  async function load() {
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

  $("taxForm").onsubmit = e => {
    e.preventDefault();
    province = $("taxProvince").value;
    localStorage.setItem("tax", JSON.stringify({province, income: Number($("taxIncome").value)}));
    $("taxMsg").textContent = "Updating…";
    clearSale();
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
      const {sale: s, this_year} = await api(`${query()}&symbol=${encodeURIComponent($("taxSymbol").value)}&qty=${$("taxQty").value}`);
      if (id !== saleRequest) return;
      $("taxSaleMsg").textContent = "";
      const raw = s.gain - s.denied;
      $("taxSaleOut").textContent = [
        `Selling ${count(s.qty)} of ${s.symbol} now would bring in about ${cad(s.proceeds)}, for a ${raw < 0 ? "loss" : "gain"} of ${cad(Math.abs(raw))}.`,
        s.denied > 0.005 ? `${cad(s.denied)} of that loss wouldn't count yet, because you bought ${s.symbol} in the past 30 days and would still own some.` : "",
        s.extra_tax > 0.005 ? `It would add about ${cad(s.extra_tax)} to your ${this_year} tax.`
          : s.extra_tax < -0.005 ? `It would lower your ${this_year} tax by about ${cad(-s.extra_tax)}.` : `It wouldn't change your ${this_year} tax.`,
        s.gain < -0.005 ? `Buying ${s.symbol} again within 30 days could cancel the loss.` : "",
      ].filter(Boolean).join(" ");
      $("taxSaleOut").hidden = false;
    } catch (err) {
      if (id === saleRequest) $("taxSaleMsg").textContent = err.message;
    }
  };
  document.addEventListener("portfolio", () => { fillStocks(); load(); });
  load();
})();
