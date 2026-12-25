// Stock ideas for the available cash. Uses $, api, money, table, clock, openChart and current from index.html.
// The parts of its cards, and the styles of the class ideaCards, are also for sell_ideas.js.
const ideaCard = (() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #ideasIntro,#ideasNote,.ideaCards .dim{color:var(--dim)}
      #ideasIntro{margin:0 0 8px}
      #ideasMsg{min-height:20px;color:var(--act)}
      #ideasHead{font-size:18px;margin:8px 0}
      .ideaCards{max-height:min(620px,75vh);margin:12px 0}
      .ideaCards article{border:1px solid var(--line);padding:14px;margin:0 0 12px}
      .ideaCards article:last-child{margin:0}
      .ideaCards .top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px 24px;align-items:start}
      .ideaCards h3{font-size:16px;margin:0}
      .ideaCards .amount{font-size:20px;font-weight:600}
      .ideaCards dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px 16px;margin:12px 0}
      .ideaCards dt{color:var(--dim)}
      .ideaCards dd{margin:0}
      .ideaCards .why{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:4px 24px}
      .ideaCards h4{font-size:14px;margin:0}
      .ideaCards .ideaYear{margin:8px 0}
      .ideaCards .ideaYear svg{display:block;width:100%;height:100px;overflow:visible}.ideaCards .ideaYear .plotBox{vector-effect:non-scaling-stroke}.ideaYear .plotBox *{vector-effect:inherit}
      .ideaPlot{display:grid;grid-template-columns:auto 1fr;gap:0 8px;margin:10px 0}.ideaAxis{position:relative;color:var(--dim);font-size:12px}.ideaAxis span{display:block;height:0;visibility:hidden}.ideaAxis b{position:absolute;right:0;translate:0 -50%;font-weight:400;white-space:nowrap}
      .ideaCards .ideaYear>div:last-child{display:flex;justify-content:space-between;color:var(--dim);font-size:12px}
      .ideaCards ul,#ideasRules ul{margin:4px 0 8px;padding-left:18px}
      .ideaCards details{margin:4px 0 12px}
      .ideaCards details p{margin:6px 0 0;max-width:90ch}
      #ideasOut summary{cursor:pointer}
      #ideasOthers td,#ideasOthers th{text-align:left}
      #ideasRules,#ideasRest{margin-top:12px}
      #ideasRest .scroll{margin-top:8px}
    </style>
    <h2>Stock ideas for your cash</h2>
    <p id="ideasIntro">Ideas to test with paper money, not advice. <span class="note">They come from simple rules that haven't been shown to beat the market. Nothing is bought unless you press Buy.</span></p>
    <div id="ideasMsg" role="status">Checking companies. The first time can take a minute…</div>
    <div id="ideasOut" hidden>
      <div id="ideasHead"></div>
      <div id="ideasList" class="ideaCards scroll" tabindex="0" role="region" aria-label="Stock ideas"></div>
      <div id="ideasNote" class="note"></div>
      <details id="ideasRules"><summary>How the rules work</summary><ul></ul></details>
      <details id="ideasRest"><summary>Stocks that were checked but not suggested</summary>
        <div class="scroll" tabindex="0" role="region" aria-label="Stocks that were checked but not suggested"><table id="ideasOthers"></table></div>
      </details>
    </div>`;
  $("panel-ideas").append(section);

  // Names and descriptions come from Yahoo, so they can't be trusted as HTML
  const pct = (n, digits = 0) => n == null ? "n/a" : fixed(n * 100, digits) + "%";
  const time = seconds => new Date(seconds * 1000).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
  const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  let latest = 0;    // so an older, slower reply can't replace a newer one

  // The past year as a line, in the space that a short list of weaknesses leaves
  // range: the list's time range. cutYears has cut the lines to it before
  function cutYears(range, items) {
    range.cuts(items.map(i => graphs.zip(i.year_days || [], i.year || []))).forEach((points, i) => Object.assign(items[i], {line: points.map(p => p[1]), line_days: points.map(p => p[0])}));
  }
  function yearLine({symbol, line: year, line_days: days, currency = "USD"}) {
    const money = n => inCurrency(n, currency);
    if (!year || year.length < 2) return "";
    const low = Math.min(...year), high = Math.max(...year), grid = roundTicks(low, high, 3), y = v => (grid.high - v) / (grid.high - grid.low) * 100, rose = year.at(-1) >= year[0];
    const points = year.map((c, i) => `${(i / (year.length - 1) * 400).toFixed(1)},${y(c).toFixed(1)}`);
    return `<div class="ideaYear"><div class="ideaPlot" data-year="${symbol}"><div class="ideaAxis" aria-hidden="true">${grid.ticks.map(v => `<span>${money(v)}</span><b style="top:${y(v)}%">${money(v)}</b>`).join("")}</div><svg viewBox="0 0 400 100" preserveAspectRatio="none" role="img" aria-label="${symbol} went from ${money(year[0])} to ${money(year.at(-1))}, between ${money(low)} and ${money(high)}">
        ${plotBox(0, 0, 400, 100, [100, 200, 300], grid.ticks.map(y))}<path d="M0,100L${points.join("L")}L400,100Z" fill="var(--${rose ? "up" : "down"})" opacity=".12"/><polyline points="${points.join(" ")}" fill="none" stroke="var(--${rose ? "up" : "down"})" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg></div>
      <div><span>${day(days[0])} ${money(year[0])}</span><span>Low ${money(low)}, high ${money(high)}</span><span>Now ${money(year.at(-1))}</span></div></div>`;
  }

  const fact = (name, value) => `<div><dt>${name}</dt><dd>${value}</dd></div>`;
  const list = (title, items, none, more = "") => `<div><h4>${title}</h4><ul>${(items.length ? items : [none]).map(x => `<li>${safe(x)}</li>`).join("")}</ul>${more}</div>`;

  // The line above each of these graphs, with its button for an Excel file. items: what the cards in the list were drawn from
  function nameYears(box, items, range) {
    for (const plot of box.querySelectorAll("[data-year]")) {
      const {symbol, line: year, line_days: days, currency = "USD"} = items.find(i => i.symbol === plot.dataset.year);
      graphs.add(plot, () => graphs.lines({title: `${symbol} price, ${range.past || "the past year"}`, symbols: [symbol], y: `Closing price, ${currency}`, kind: "price", source: "Yahoo Finance"}, [{name: "Closing price", points: graphs.zip(days, year)}]));
    }
  }

  function card(i) {
    const r = i.ratios;
    return `<article>
      <div class="top">
        <div><h3>${safe(i.name)} (${i.symbol})</h3><span class="dim">${safe(i.industry ? `${i.sector}, ${i.industry}` : i.sector)}</span></div>
        <div><div class="amount">${count(i.shares, "share")}, about ${money(i.cost)}</div>
          <span class="dim">${i.owned ? `With the ${money(i.owned)} you own, ` : ""}${pct(i.weight, 1)} of your account</span></div>
      </div>
      <dl>
        ${fact(`Price at ${time(i.priced_at)}`, money(i.price))}
        ${fact("P/E", r.pe.toFixed(1))}
        ${fact("Dividend yield", r.dividend_yield ? pct(r.dividend_yield, 1) : "None")}
        ${fact("Past year", change(r.year_change, 0))}
        ${fact("Worst drop in the past year", pct(r.worst_drop))}
      </dl>
      <div class="why">${list("In its favor", i.strengths, "No check stood out")}${list("Against it", i.weaknesses, "No check was weak, but the rules can't see everything", yearLine(i))}</div>
      ${i.about ? `<details data-about="${i.symbol}"><summary>What the company does</summary><p>${safe(i.about)}</p></details>` : ""}
      <button class="plain" data-idea="${i.symbol}" data-shares="${i.shares}">Open chart and fill in ${count(i.shares, "share")}</button>
    </article>`;
  }

  // The ideas are US stocks, so another portfolio's cash is counted in dollars here
  const cashOf = n => shownPortfolio.currency === "USD" ? `${money(n)} in cash` : `cash, which is ${money(n)} in US dollars`;

  function heading(r) {
    if (r.ideas.length) return `${count(r.ideas.length, "idea")} for your ${cashOf(r.cash)}.${r.ideas.length > 1 ? " Scroll to see them all." : ""} Buying all of them would leave ${money(r.cash_left)}.`;
    if (!r.passed) return "No stock passes the rules right now, so there is nothing to suggest. Keeping the cash is fine.";
    return `${count(r.passed, "stock")} passed the rules, but none fits your ${cashOf(r.cash)} and the ${pct(r.rules.max_weight)} limit per stock.`;
  }

  let last = null;
  const range = timeRanges.make("ideas", $("ideasList"), {all: "1 year", label: "Small charts show", draw: () => draw(last)});
  function draw(r) {
    last = r;
    cutYears(range, r.ideas);
    const open = [...$("ideasList").querySelectorAll("details[open]")].map(d => d.dataset.about);
    const place = $("ideasList").scrollTop;    // a refresh shouldn't move the list while it's being read
    $("ideasHead").textContent = heading(r);
    $("ideasList").innerHTML = r.ideas.map(card).join("");
    nameYears($("ideasList"), r.ideas, range);
    $("ideasList").querySelectorAll("details").forEach(d => d.open = open.includes(d.dataset.about));
    $("ideasList").hidden = !r.ideas.length;
    $("ideasList").scrollTop = place;
    const failed = r.failed.length ? ` Yahoo's data was unavailable for ${r.failed.join(", ")}.` : "";
    $("ideasNote").textContent = `Checked ${count(r.checked, "stock")}. Company figures are from ${time(r.checked_at)} or later, and are checked again every 6 hours. Prices of the ideas update every 3 minutes.${failed}`;
    const x = r.rules;
    $("ideasRules").querySelector("ul").innerHTML = [
      "It checks a fixed list of large US companies plus your watchlist. The list is made of companies that already did well, which says nothing about what comes next.",
      "Every idea must have made a profit, brought in more cash than it spent, and have a price above its 200-day average. The cash rule is skipped for financial companies.",
      `The score gives up to 40 points for a low price compared with profit and cash flow, 30 for profit margin, sales growth and low debt, and 30 for a rising price. An idea needs at least ${x.min_score}. For financial companies, cash flow and debt are left out and the rest is scaled to 100.`,
      `Up to ${x.max_ideas} ideas, with at most ${x.max_per_sector} from one sector.`,
      `Your cash is split evenly between them, in whole shares. No stock goes above ${pct(x.max_weight)} of your account, counting shares you own, so some cash usually stays unused.`,
      "The cutoffs are reasonable starting points. Only the price trend part can be tested on past prices, in the stock idea test below. The rules don't read news, forecasts or your DCF, and a high score can still lose money."
    ].map(text => `<li>${text}</li>`).join("");
    table($("ideasOthers"), ["Stock", "Why not"], r.others.map(o =>
      `<tr><td>${safe(o.name)}${o.name === o.symbol ? "" : ` (${o.symbol})`}</td><td>${safe(o.reason)}</td></tr>`), "Every stock was suggested.");
    $("ideasOut").hidden = false;
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/suggestions");
      if (id !== latest) return;
      draw(r);
      $("ideasMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("ideasMsg").textContent = `Couldn't update the ideas at ${clock()}: ${e.message}`;
    }
  }

  $("ideasList").onclick = async e => {
    const {idea, shares} = e.target.dataset;
    if (!idea) return;
    await openChart(idea);
    // Only once its chart is showing, because Buy trades the stock on the chart
    if (current === idea) $("qty").value = shares;
  };

  keepFresh($("ideasMsg").closest("section"), 3, update);
  document.addEventListener("traded", update);
  document.addEventListener("cashchanged", update);
  update();
  return {cutYears, yearLine, nameYears, fact, list, count};
})();
