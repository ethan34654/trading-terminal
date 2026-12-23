// How a company might react to the economy. Uses $, api, money, tone, table and addClear from index.html.
(() => {
  const idle = "Pick an example, or type a ticker and at least one change.";
  const EXAMPLES = [
    ["A bank when interest rates rise 1 point", "JPM", {rates: 1}], ["An airline when oil rises 30%", "DAL", {oil: 30}],
    ["A technology company when borrowing costs rise 1 point", "MSFT", {rates: 1}], ["A Canadian oil producer when oil falls 20%", "CNQ", {oil: -20}],
  ];
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #react{align-items:end}
      #react label{display:grid;gap:4px;color:var(--dim)}
      #react :is(input,select){color:var(--text);width:140px}
      #reactExamples{margin:8px 0 14px}
      #reactMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #reactOut h3{margin-top:20px}
      #reactStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px}
      #reactStats>div{border:1px solid var(--line);padding:12px}
      #reactStats span{color:var(--dim)}#reactStats b{display:block;font-size:24px;font-weight:600}
      #reactTable{margin-top:8px;min-width:620px}
    </style>
    <h2>How might a company react?</h2>
    <p style="margin:0">Changes something in the economy and shows how the stock moved with it in the past, and what a different interest rate does to the company's DCF value.</p>
    <div id="reactExamples" class="row">${EXAMPLES.map(([name], i) => `<button type="button" class="plain" data-example="${i}">${name}</button>`).join("")}</div>
    <form id="react" class="row">
      <label>Ticker<input id="reactSymbol" data-ticker required placeholder="JPM"></label>
      <label>Interest rates, points<input id="reactRates" type="number" step="any" min="-5" max="5" placeholder="0"></label>
      <label>Oil price, %<input id="reactOil" type="number" step="any" min="-80" max="200" placeholder="0"></label>
      <label>USD/CAD, %<input id="reactCad" type="number" step="any" min="-40" max="60" placeholder="0"></label>
      <label>Stock market, %<input id="reactMarket" type="number" step="any" min="-80" max="100" placeholder="0"></label>
      <label>Learn from<select id="reactYears"><option value="2">2 years</option><option value="5" selected>5 years</option><option value="10">10 years</option></select></label>
      <button>Show reaction</button>
    </form>
    <div id="reactMsg" role="status">${idle}</div>
    <div id="reactOut" hidden><div id="reactStats"></div>
      <h3>What moved the stock in past weeks</h3><div style="overflow-x:auto"><table id="reactTable"></table></div><div id="reactNotes"></div></div>`;
  $("panel-economy").append(section);

  const fields = {rates: $("reactRates"), oil: $("reactOil"), cad: $("reactCad"), market: $("reactMarket")};
  const minus = text => text.replace("-", "−");
  const pct = (v, digits = 1) => minus(`${v.toFixed(digits)}%`);
  const signed = (v, digits = 1) => (Number(v.toFixed(digits)) > 0 ? "+" : "") + pct(v, digits);
  const big = v => Math.abs(v) >= 1e9 ? `$${(v / 1e9).toFixed(1)} billion` : `$${Math.round(v / 1e6).toLocaleString("en-US")} million`;
  const NAMES = {
    market: ["The stock market rises 1%", (v) => `the stock market ${turn(v)} ${pct(Math.abs(v))}`], rates: ["The 10-year US yield rises 0.25 points", v => `interest rates ${v > 0 ? "rise" : "fall"} ${Math.abs(v)} ${Math.abs(v) === 1 ? "point" : "points"}`],
    oil: ["Oil rises 1%", v => `oil ${turn(v)} ${pct(Math.abs(v))}`], cad: ["USD/CAD rises 1%, so the Canadian dollar weakens", v => `USD/CAD ${turn(v)} ${pct(Math.abs(v))}`],
  };
  const turn = v => v > 0 ? "rises" : "falls";
  const box = (title, big, tone, text) => `<div><span>${title}</span><b class="${tone}">${big}</b>${text}</div>`;

  function draw(r) {
    const s = r.stock, used = s.parts.filter(p => p.size), v = r.value;
    const list = used.map(p => NAMES[p.driver][1](p.size)), story = list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list[0];
    const unsure = s.low < 0 && s.high > 0;
    let boxes = box(`${r.symbol}'s stock if ${story}`, unsure ? "No clear link" : signed(s.effect), unsure ? "" : tone(s.effect),
      `Likely between ${signed(s.low)} and ${signed(s.high)}, if the past repeats${used.some(p => p.driver === "market") ? "" : " and the stock market as a whole stands still"}.`);
    if (v?.values) boxes += box("DCF value per share, base case", signed(v.change * 100), tone(v.change), `From ${money(v.values[0])} to ${money(v.values[1])}, because the discount rate goes from ${pct(v.discounts[0] * 100)} to ${pct(v.discounts[1] * 100)}.`);
    if (v && v.debt) boxes += box("Yearly interest on its debt", `${v.extra_interest > 0 ? "+" : "−"}${big(Math.abs(v.extra_interest))}`, "", `${v.of_profit === null ? "It made no operating profit last year." : `That is ${pct(Math.abs(v.of_profit) * 100)} of last year's operating profit.`} Counts all ${big(v.debt)} of debt as if it were renewed at the new rate, which takes years. It also holds ${big(v.cash)} in cash and short-term investments, whose interest moves too.`);
    $("reactStats").innerHTML = boxes;
    table($("reactTable"), ["In a week when only this changes", `${r.symbol} moved`, "Likely between", "Clear link?"], s.parts.map(p =>
      `<tr><td>${NAMES[p.driver][0]}</td><td class="${p.clear ? tone(p.per_step) : ""}">${signed(p.per_step, 2)}</td><td>${signed(p.low, 2)} and ${signed(p.high, 2)}</td><td>${p.clear ? "Yes" : "No, could be zero"}</td></tr>`));
    const far = used.filter(p => Math.abs(p.driver === "rates" ? p.size : Math.log1p(p.size / 100) * 100) > p.largest * 1.001).map(p => ({market: "the stock market", rates: "interest rates", oil: "oil", cad: "USD/CAD"})[p.driver]);
    const notes = [
      `This is not a forecast. It comes from ${s.weeks} weeks of prices up to ${new Date(s.to + "T00:00").toLocaleDateString("en-US", {month: "long", day: "numeric", year: "numeric"})}, and these four together explain ${Math.round(s.explained * 100)}% of ${r.symbol}'s weekly moves. The rest is the company's own news and everything else.`,
      far.length ? `A change this big in ${far.join(" and ")} never happened within one week of that time, so it stretches small moves into a large one. Treat it as a rough direction.` : "",
      used.some(p => p.driver === "rates") ? "Why rates move matters. They can rise because the economy is strong, which helps many companies, or because of inflation, which hurts. The past mixes both." : "",
      v?.values ? "The two boxes answer different questions, so they can disagree. The DCF changes only the interest rate and leaves sales and profits as they were. Its other numbers are the automatic ones from the Research tab." : "",
      v && !v.values ? "The DCF gives no value above zero for this company, so its change isn't shown." : "", r.why_no_value ? `No DCF value: ${r.why_no_value}.` : "",
      "Prices come from Yahoo. Rates are the 10-year US Treasury yield and oil is Brent, also for Canadian companies.",
    ].filter(Boolean);
    $("reactNotes").replaceChildren(...notes.map(text => Object.assign(document.createElement("p"), {textContent: text})));
    $("reactOut").hidden = false;
  }

  let latest = 0;
  async function run() {
    const id = ++latest;
    const symbol = $("reactSymbol").value.trim();
    const query = new URLSearchParams({years: $("reactYears").value});
    for (const [name, field] of Object.entries(fields)) if (field.value) query.set(name, field.value);
    $("reactOut").hidden = true;
    $("reactMsg").textContent = "Calculating…";
    try {
      const r = await api(`/api/economy/company/${encodeURIComponent(symbol)}?${query}`);
      if (id !== latest) return;
      draw(r);
      $("reactMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("reactMsg").textContent = e.message;
    }
  }
  $("react").onsubmit = e => { e.preventDefault(); run(); };
  $("reactExamples").onclick = e => {
    const example = EXAMPLES[e.target.dataset.example];
    if (!example) return;
    $("reactSymbol").value = example[1];
    for (const [name, field] of Object.entries(fields)) field.value = example[2][name] ?? "";
    run();
  };
  addClear($("react").querySelector("button:not([type])"), $("reactOut"), $("reactMsg"), () => {
    latest++;
    $("react").reset();
    $("reactOut").hidden = true;
    $("reactMsg").textContent = idle;
  });
})();
