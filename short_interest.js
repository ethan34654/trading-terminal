// The short interest part of the football field section (football.js): squeeze signs, borrow fee and past reports.
// Uses api and money from index.html, and the helpers of company_research/shell.js.
const shortInterest = (() => {
  const style = document.createElement("style");
  style.textContent = `
    .siMore p{max-width:90ch}
    .siMore h4{font-size:14px;margin:22px 0 6px}
    .siMore .wide{overflow-x:auto}
    .siMore [data-bars]{margin:12px 0}
    .siMore .signs :is(td,th):last-child{text-align:left;padding-left:20px}
    .siMore .met{color:var(--act);font-weight:600}`;
  document.head.append(style);

  const moved = n => `${n > 0 ? "+" : ""}${pct(n)}`;
  // key: [what it is, how to write it]. The first four mean shorts are under pressure, the last two could force them to buy
  const SIGNS = {
    crowded: ["Part of the float sold short", pct],
    slow: ["Days to cover", n => n.toFixed(1)],
    fee: ["Borrow fee a year", n => pct(n, 2)],
    rising: ["Shares short since the report before", moved],
    climbing: ["Price over the past month", moved, change],
    busy: ["Trading this week against normal", n => `${n.toFixed(1)}×`]
  };
  const MEASURES = {short: "Shares short", percent: "Part of float", days: "Days to cover"};

  function verdict(signs) {
    const count = group => signs.filter(s => s.group === group && s.met).length;
    const pressure = count("pressure"), trigger = count("trigger");
    if (pressure >= 2 && trigger) return "Several signs of a possible short squeeze: many shares are short or hard to buy back, and the price or trading is moving against short sellers.";
    if (pressure >= 2) return "Short sellers would have trouble getting out quickly, but neither the price nor trading is pushing them to.";
    if (pressure && trigger) return "A few signs, but short positions are only partly stretched.";
    return "Few signs of a short squeeze right now.";
  }

  // stats: the three figures football.js drew from Yahoo, which these newer ones replace. stat: how it draws one
  async function show(stats, box, symbol, stat) {
    const {safe, day, compact, pick, bars} = companyResearch;
    const url = `/api/short-interest/${encodeURIComponent(symbol)}`;
    box.className = "siMore";
    box.innerHTML = '<p class="hint" role="status">Loading past reports…</p>';
    let r;
    try {
      r = await api(url);
    } catch (e) {
      box.textContent = `Couldn't load the past reports: ${e.message}`;
      return;
    }
    const {latest} = r, none = "Not available";
    const change = latest.change == null ? "" : `${moved(latest.change)} since the ${r.full ? "report before" : "month before"}`;
    stats.innerHTML = stat("Share of float sold short", latest.percent == null ? none : pct(latest.percent, 2), "Of the shares that trade") +
      stat("Days to cover", latest.days == null ? none : latest.days.toFixed(1), "At the usual daily volume") +
      stat("Shares short", latest.short.toLocaleString("en-US", {maximumFractionDigits: 0}), change) +
      stat("Worth", `${currencySign(r.currency)}${compact(latest.short * r.price)}`, "All shorted shares at the latest price") +
      stat("Borrow fee", "…", "Checking a broker's public list");

    const recent = r.rows.slice(-24);
    box.innerHTML = `<p>${r.old ? "This report is old, so the stock may have stopped trading or changed its ticker. " : ""}From the report for ${day(latest.date)}.${r.rank == null ? "" :
        ` Fewer shares were short in ${pct(r.rank, 0)} of the reports since ${day(r.rows[0].date, {month: "short", year: "numeric"})}.`} A short seller borrows shares, sells them and hopes to buy them back cheaper, so high numbers mean many investors expect the price to fall.</p>
      <h4>Signs of a short squeeze</h4><p data-verdict></p>
      <div class="wide"><table class="signs" data-signs></table></div>
      <p class="note hint">In a squeeze, a rising price forces short sellers to buy back shares, which pushes it up further. The limits are common rules of thumb. Most stocks that reach them never squeeze, so this isn't a prediction.</p>
      <h4>Past reports</h4>
      ${r.full ? "" : "<p>FINRA, which has the full history, can't be reached right now. These are the two latest reports from Yahoo.</p>"}
      <div data-pick></div><div data-bars></div>
      <details><summary style="cursor:pointer">All ${r.rows.length} reports</summary><div class="scroll" tabindex="0" role="region" aria-label="All short interest reports"><table>
        <tr><th>Report for</th><th>Shares short</th><th>Change</th><th>Part of float</th><th>Days to cover</th><th>Price then</th></tr>
        ${r.rows.toReversed().map(x => `<tr><td>${day(x.date)}</td><td>${compact(x.short)}</td><td>${x.change == null ? "" : moved(x.change)}</td><td>${x.percent == null ? "n/a" : pct(x.percent, 2)}</td><td>${x.days == null ? "n/a" : x.days.toFixed(1)}</td><td>${x.price == null ? "n/a" : money(x.price, r.currency)}</td></tr>`).join("")}</table></div></details>
      <p class="note hint">Source: ${safe(r.source)}. Reports are made twice a month and come out about a week and a half later. Shares are adjusted for splits, and every part of the float uses today's float, because past ones aren't free.</p>`;
    const at = name => box.querySelector(`[data-${name}]`);

    const drawBars = key => {
      const write = {short: compact, percent: n => pct(n), days: n => n.toFixed(1)}[key];
      bars(at("bars"), recent.map(x => [day(x.date, {month: "short", day: "numeric"}), x[key]]), write, MEASURES[key], undefined, {title: `${symbol} short interest: ${MEASURES[key].toLowerCase()}`, symbols: [symbol], source: r.source,
        y: {short: "Shares sold short", percent: "Part of the shares that trade, %", days: "Days to buy them back"}[key], kind: {short: "number", percent: "yield", days: "ratio"}[key], at: [["Report for", "date"], recent.map(x => x.date)]});
    };
    const usable = Object.entries(MEASURES).filter(([key]) => recent.some(x => x[key] != null));
    pick(at("pick"), "What to show", usable, "short", drawBars);
    drawBars("short");

    const {signs} = r;
    const drawSigns = () => {
      at("verdict").textContent = verdict(signs);
      at("signs").innerHTML = "<tr><th>Sign</th><th>Now</th><th>Counts from</th><th>Seen</th></tr>" + signs.map(s => {
        const [name, write, show = write] = s.key === "rising" && !r.full ? ["Shares short since a month before", moved] : SIGNS[s.key];
        return `<tr><td>${name}</td><td>${s.value == null ? "n/a" : show(s.value)}</td><td>${write(s.limit)}</td><td class="${s.met ? "met" : ""}">${s.met == null ? "Unknown" : s.met ? "Yes" : "No"}</td></tr>`;
      }).join("");
    };
    drawSigns();

    const fee = await api(`${url}/fee`).catch(e => ({fee: null, missing: e.message}));
    const place = stats.lastElementChild;
    if (fee.fee == null) place.outerHTML = stat("Borrow fee", none, safe(fee.missing));
    else {
      place.outerHTML = stat("Borrow fee", `${pct(fee.fee, 2)} a year`, `At Interactive Brokers${fee.available == null ? "" : `, with ${fee.more ? "over " : ""}${compact(fee.available)} shares to lend`}. Other brokers can differ`);
      Object.assign(signs.find(s => s.key === "fee"), {value: fee.fee, met: fee.met});
      drawSigns();
    }
  }
  return {show};
})();
