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
      #stockGroups dl{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(165px,42%),1fr));gap:14px 24px;margin:0}
      #stockGroups dt{color:var(--dim)}
      #stockGroups dd{margin:0}
      #stockGroups b{display:block;font-size:18px;font-weight:600}
      #stockGroups .none{font-size:14px;font-weight:400}
      #stockGroups small{display:block;font-size:12px;line-height:1.35}
      #stockTop{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px 32px}
      #stockRange{flex:0 1 420px;min-width:min(100%,280px);margin-bottom:12px;color:var(--dim);font-size:12px}
      #stockRange:empty{display:none}
      #stockRange>div{display:flex;justify-content:space-between;gap:12px}
      #stockRange .track{position:relative;height:6px;margin:9px 0;background:var(--line);border-radius:3px}
      #stockRange i{position:absolute;top:-4px;width:14px;height:14px;margin-left:-7px;border:2px solid var(--panel);border-radius:50%;background:var(--act)}
      #stockRange b{color:var(--text);font-weight:600}
      #stockGroups .salesBar{grid-column:2/-1;color:var(--dim)}
      #stockGroups .salesBar>div{display:flex;gap:2px;height:22px;margin:6px 0 8px}
      #stockGroups .salesBar i{display:block;border-radius:3px}
      #stockGroups .salesBar small{display:flex;flex-wrap:wrap;gap:2px 18px}
      #stockGroups .salesBar small b{display:inline;font-size:12px;color:var(--text)}
      #stockGroups .salesBar small i{display:inline-block;width:10px;height:10px;margin-right:6px}
      @media (max-width:900px){#stockGroups .salesBar{grid-column:1/-1}}
      #stockAbout{margin:16px 0 0}
      #stockAbout summary{cursor:pointer}
      #stockAbout p{margin:6px 0 0;max-width:90ch}
      #stockNote{margin:14px 0 0}
      #stockMsg{color:var(--act)}
    </style>
    <h2 id="stockName">Stock details</h2>
    <div id="stockMsg" role="status" class="hint">Open a stock above to see its ratios, its past year and what the company does.</div>
    <div id="stockBody" hidden>
      <div id="stockTop"><div><div id="stockKind"></div><div id="stockPrice"></div></div><div id="stockRange"></div></div>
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
  const short = n => n.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 2});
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
    : `<b class="${verdict(f)}" data-fact="${safe(f.name)}">${WRITE[f.kind](f.value)}</b><small>${safe(f.period)}</small>`}</dd></div>`;

  // Where today's price is between the lowest and highest of the past year
  function drawRange(r) {
    const facts = r.groups.flatMap(g => g.facts), low = facts.find(f => f.name === "Lowest price"), high = facts.find(f => f.name === "Highest price");
    const part = high.value > low.value ? Math.max(0, Math.min(1, (r.price - low.value) / (high.value - low.value))) : null;
    $("stockRange").innerHTML = part === null ? "" : `<div><span>${low.period === "Past year" ? "Between its low and high of the past year" : `Between its low and high. ${safe(low.period)}`}</span><b>${pct(part, 0)} of the way up</b></div>
      <div class="track"><i style="left:${part * 100}%"></i></div><div><span>${money(low.value, currency)}</span><span>${money(high.value, currency)}</span></div>`;
    return part !== null;
  }

  // What is left of sales after each kind of cost, next to the margins it comes from
  function salesBar(facts) {
    const [gross, profit] = ["Gross margin", "Profit margin"].map(name => facts.find(f => f.name === name)?.value);
    if (gross == null || profit == null || profit < 0 || gross < profit || gross > 1) return "";
    const sign = currencySign(currency), parts = [["Making what it sells", 1 - gross, "var(--edge)"], ["Everything else, such as staff, research and tax", gross - profit, "var(--dim)"], ["Profit", profit, "var(--up)"]];
    const dollars = parts.map(p => Math.round(p[1] * 100));
    dollars[1] = 100 - dollars[0] - dollars[2];    // so that they add up
    return `<div class="salesBar">Where ${sign}100 of its sales goes<div role="img" aria-label="${parts.map(([name], i) => `${name} ${sign}${dollars[i]}`).join(", ")}">${parts.map(([name, part, color]) => `<i style="flex:${part} 0 0;background:${color}" title="${name}"></i>`).join("")}</div>
      <small>${parts.map(([name, , color], i) => `<span><i style="background:${color}"></i>${name} <b>${sign}${dollars[i]}</b></span>`).join("")}</small></div>`;
  }

  function draw(r) {
    currency = r.currency;
    $("stockName").textContent = r.name === r.symbol ? r.symbol : `${r.name} (${r.symbol})`;
    $("stockKind").textContent = r.kind;
    const move = r.change === null ? "" : `<span class="${tone(r.change)}">${r.change < 0 ? "−" : "+"}${money(Math.abs(r.change), currency)} (${pct(r.percent, 2)})</span> since the previous close. `;
    $("stockPrice").innerHTML = `<b>${money(r.price, currency)}</b>${move}Price from ${r.price_date}.`;
    const inRange = drawRange(r);    // then the bar has the lowest and highest price
    $("stockGroups").innerHTML = r.groups.map(g => `<h3>${safe(g.name)}</h3><dl>${g.facts.filter(f => !inRange || !["Lowest price", "Highest price"].includes(f.name)).map(fact).join("")}${g.name === "Profit and growth" ? salesBar(g.facts) : ""}</dl>`).join("");
    $("stockDcf").hidden = r.fund;
    $("stockAbout").hidden = !r.about;
    $("stockAbout").querySelector("summary").textContent = r.fund ? "What the fund does" : "What the company does";
    $("stockAbout").querySelector("p").textContent = r.about;
    $("stockNote").textContent = r.company_missing ? "Yahoo's company figures are unavailable right now, so only prices are shown. This tries again every 3 minutes."
      : "Figures come from Yahoo and can have gaps or mistakes. A high or low ratio means little by itself, so compare it with similar companies.";
    $("stockBody").hidden = false;
    document.dispatchEvent(new CustomEvent("stockdrawn", {detail: r}));    // company_research/peers.js adds the industry's numbers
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
