// Details of the stock on the chart: ratios, past year and what the company does. Uses $, api, money, tone, current,
// openChart and goToTab from index.html. openChart("AAPL") opens a stock from anywhere on the page.
(() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #stockKind,#stockNote,#stockGroups small,#stockGroups .none{color:var(--dim)}
      #stockPrice{margin:6px 0 10px}
      #stockPrice b{font-size:24px;font-weight:600;margin-right:8px}
      #stockGroups h3{font-size:14px;margin:18px 0 8px;padding-top:12px;border-top:1px solid var(--line)}
      #stockGroups dl{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(200px,42%),1fr));gap:14px 24px;margin:0}
      #stockGroups dt{color:var(--dim)}
      #stockGroups dd{margin:0}
      #stockGroups b{display:block;font-size:18px;font-weight:600}
      #stockGroups .none{font-size:14px;font-weight:400}
      #stockGroups small{display:block;font-size:12px;line-height:1.35}
      #stockAbout{margin:16px 0 0}
      #stockAbout summary{cursor:pointer}
      #stockAbout p{margin:6px 0 0;max-width:90ch}
      #stockNote{margin:14px 0 0}
      #stockMsg{color:var(--act)}
    </style>
    <h2 id="stockName">Stock details</h2>
    <div id="stockMsg" role="status" class="hint">Open a stock above to see its ratios, its past year and what the company does.</div>
    <div id="stockBody" hidden>
      <div id="stockKind"></div>
      <div id="stockPrice"></div>
      <div class="row">
        <button class="plain" id="stockDcf">Estimate its value (DCF)</button>
        <button class="plain" id="stockTest">Backtest it</button>
      </div>
      <div id="stockGroups"></div>
      <details id="stockAbout"><summary></summary><p></p></details>
      <p id="stockNote" class="note"></p>
    </div>`;
  const place = () => $("search").closest("section").after(section);
  place();
  addEventListener("DOMContentLoaded", place);    // the orders put themselves below the chart too, and belong under these details

  // Yahoo's texts can't be trusted as HTML
  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const short = n => n.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 2});
  const pct = (n, digits = 1) => `${n < 0 ? "−" : ""}${(Math.abs(n) * 100).toFixed(digits)}%`;
  let currency = "USD";    // what the stock trades in
  const WRITE = {
    times: n => `${n.toFixed(n < 10 ? 2 : 1)}×`,
    percent: n => pct(n),
    "small percent": n => pct(n, 2),
    change: n => (n > 0 ? "+" : "") + pct(n),
    money: n => money(n, currency),
    "big money": n => `${currencySign(currency)}${short(n)}`,
    count: short,
    number: n => n.toFixed(2)
  };
  let shownSymbol = null;    // whose details are on screen
  let latest = 0;            // so an older, slower reply can't replace a newer one

  const CHANGES = ["Sales growth", "Profit growth", "Price change"];
  const verdict = f => CHANGES.includes(f.name) ? tone(f.value) : "";
  const fact = f => `<div><dt>${safe(f.name)}</dt><dd>${f.value === null
    ? `<b class="none">Not available</b><small>${safe(f.missing)}</small>`
    : `<b class="${verdict(f)}">${WRITE[f.kind](f.value)}</b><small>${safe(f.period)}</small>`}</dd></div>`;

  function draw(r) {
    currency = r.currency;
    $("stockName").textContent = r.name === r.symbol ? r.symbol : `${r.name} (${r.symbol})`;
    $("stockKind").textContent = r.kind;
    const move = r.change === null ? "" : `<span class="${tone(r.change)}">${r.change < 0 ? "−" : "+"}${money(Math.abs(r.change), currency)} (${pct(r.percent, 2)})</span> since the previous close. `;
    $("stockPrice").innerHTML = `<b>${money(r.price, currency)}</b>${move}Price from ${r.price_date}.`;
    $("stockGroups").innerHTML = r.groups.map(g => `<h3>${safe(g.name)}</h3><dl>${g.facts.map(fact).join("")}</dl>`).join("");
    $("stockDcf").hidden = r.fund;
    $("stockAbout").hidden = !r.about;
    $("stockAbout").querySelector("summary").textContent = r.fund ? "What the fund does" : "What the company does";
    $("stockAbout").querySelector("p").textContent = r.about;
    $("stockNote").textContent = r.company_missing ? "Yahoo's company figures are unavailable right now, so only prices are shown. This tries again every 3 minutes."
      : "Figures come from Yahoo and can have gaps or mistakes. A high or low ratio means little by itself, so compare it with similar companies.";
    $("stockBody").hidden = false;
  }

  async function load(symbol) {
    const id = ++latest;
    if (symbol !== shownSymbol) {    // one company's numbers shouldn't stay under another's chart
      shownSymbol = null;
      $("stockBody").hidden = true;
      $("stockAbout").open = false;
      $("stockName").textContent = symbol;
      $("stockMsg").classList.remove("hint");
      $("stockMsg").textContent = "Loading…";
    }
    try {
      const r = await api(`/api/stock/${encodeURIComponent(symbol)}`);
      if (id !== latest) return;
      shownSymbol = symbol;
      draw(r);
      $("stockMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("stockMsg").textContent = `Couldn't load the details: ${e.message}`;
    }
  }

  // The stock is kept in the address (#trade/AAPL), so a reload stays on it and the Back button returns to the last one
  const [TRADE, inAddress] = ["trade", () => (location.hash.match(/^#trade\/([A-Z0-9.-]{1,10})$/) || [])[1]];
  function updateAddress() {
    const [tab, symbol] = location.hash.slice(1).split("/");
    if ((tab && tab !== TRADE) || symbol === current) return;
    if (symbol) location.hash = `${TRADE}/${current}`;
    else history.replaceState(null, "", `#${TRADE}/${current}`);
  }
  addEventListener("hashchange", () => {
    const symbol = inAddress();
    if (symbol && symbol !== current) openChart(symbol);
    else if (current && !symbol) updateAddress();
  });

  // The chart writes its price here whenever it loads or refreshes
  new MutationObserver(() => {
    updateAddress();
    load(current);
  }).observe($("quote"), {childList: true});
  if (current) { updateAddress(); load(current); }

  function openIn(form, input) {
    input.value = current;
    input.dispatchEvent(new Event("input", {bubbles: true}));    // clears the last company's numbers
    goToTab("research");
    bringUp(form.closest("section"), {behavior: "smooth"});
    form.requestSubmit();
  }
  $("stockDcf").onclick = () => openIn($("dcf"), $("dcfSymbol"));
  $("stockTest").onclick = () => openIn($("backtest"), $("btSymbol"));
})();
