// Credit risk of one company, as a tab of Company research (shell.js): what its bonds pay above government bonds, how likely a
// default is by three ways, when its debt is due, and what happens to all that if things go wrong.
(() => {
  const {add, day, compact, bars, foot} = companyResearch;
  const OWN = LINE_LOOKS[0].color;
  document.head.append(Object.assign(document.createElement("style"), {textContent: `
    .crRow{display:grid;grid-template-columns:minmax(110px,190px) 1fr;gap:4px 14px;align-items:center;margin:10px 0;max-width:760px}
    .crRow>div{position:relative;margin-right:60px}.crRow .barLines{inset-block:-5px}.crRow:has(small) .barLines{inset-block:-3px;border-width:1px}
    .crRow em{position:absolute;margin-left:8px;font-style:normal;background:var(--panel)}
    .crRow i{display:block;position:relative;height:14px;margin-top:2px;min-width:2px;border-radius:0 4px 4px 0;background:var(--edge)}
    .crRow i.own{background:${OWN}}
    .crRow .own{font-weight:600}
    @media (max-width:640px){.crRow{grid-template-columns:1fr}.crRow .barLines{inset-block:-3px;border-width:1px}.crRow>span:empty{display:none}}
    .crChart svg{display:block;width:100%;height:280px;touch-action:pan-y}
    .crChart text{fill:var(--dim);font-size:12px}
    .crOwn{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:end;margin:12px 0}
    .crOwn input{display:block;width:120px;margin-top:4px}
    #coPart-credit td small{white-space:normal;max-width:34ch}
  `}));
  const points = n => `${fixed(n * 100, 2)}`;                                      // of a percentage
  const rate = n => n == null ? "n/a" : `${fixed(n * 100, 2)}%`;
  const chance = n => n == null ? "n/a" : n < 0.001 ? "under 0.1%" : `${fixed(n * 100, n < 0.0995 ? 1 : 0)}%`;
  const times = n => n == null ? "n/a" : Math.abs(n) >= 100 ? `${fixed(n, 0)}×` : `${fixed(Number(n.toFixed(1)) || 0, 1)}×`;
  const month = iso => day(iso, {month: "short", year: "numeric"});
  const stat = (name, value, note) => `<div>${name}<b>${value}</b>${note}</div>`;
  const row = (name, value, grid, write, own, note = "") => `<div class="crRow"><span${own ? ' class="own"' : ""}>${name}</span><div>${grid.lines}<em style="left:${grid.at(Math.max(value, 0))}%">${write(value)}</em><i${own ? ' class="own"' : ""} style="width:${grid.at(Math.max(value, 0))}%"></i></div>${note ? `<small style="grid-column:1/-1">${note}</small>` : ""}</div>`;

  const axis = grid => `<div class="crRow"><span></span><div>${grid.scale}</div></div>`;

  function verdict(r) {
    const s = r.spreads;
    if (!r.bonds.length) return r.no_lists ? "The lists of bond prices can't be reached right now, so its spread and rating group are missing. Try again later."
      : `<b>None of ${safe(r.name)}'s bonds are in the lists.</b> They hold most large bonds in US dollars, so it may borrow from banks or in other currencies, or only in small amounts.`;
    const group = r.group === "Investment grade" ? "investment grade" : r.group ? `in the group ${safe(r.group)}` : "without a known rating group";
    if (!s) return `<b>${safe(r.name)}'s bonds are ${group}.</b> All of them are due within a year, too soon for a useful spread.`;
    const at = r.group === "Investment grade" ? 1 : r.groups.indexOf(r.group), like = r.groups.indexOf(s.like);
    const says = s.count < 3 ? ` That is from only ${s.count === 1 ? "one bond" : "two bonds"}, which may be backed by its property, so it says less about the whole company.` : at < 0 || like < 0 ? "" : like > at ? ` That is closer to what bonds rated ${safe(s.like)} pay, so lenders see more risk than its rating group suggests.`
      : like < at && r.group !== "Investment grade" ? ` That is closer to what bonds rated ${safe(s.like)} pay, so lenders see less risk than its rating group suggests.` : r.group === "Investment grade" ? "" : s.spread > 1.3 * s.usual[r.group] ? " That is more than usual for its group, so lenders see more risk than in most of it." : s.spread < 0.7 * s.usual[r.group] ? " That is less than usual for its group, so lenders see less risk than in most of it." : " That is about usual for its group.";
    return `<b>${safe(r.name)}'s bonds are ${group} and pay ${points(s.spread)} percentage points a year more than US government bonds.</b>${says}`;
  }

  // Every bond as a dot by when it is due, over the line of government bonds
  function yields(box, read, r) {
    const idle = "Point at a dot to see the bond.";
    read.textContent = idle;
    const bonds = r.bonds, longest = Math.max(10, ...bonds.map(b => b.years)), end = Math.min(100, longest * 1.02);
    const line = r.curve.filter(([y]) => y < end), next = r.curve[line.length], before = line.at(-1);
    line.push([end, next ? before[1] + (next[1] - before[1]) * (end - before[0]) / (next[0] - before[0]) : before[1]]);
    const sorted = bonds.map(b => b.yield).sort((a, b) => a - b), usual = sorted[Math.floor((sorted.length - 1) * 0.9)];
    const top = Math.min(sorted.at(-1), Math.max(usual * 1.6, 0.1));    // one bond near default would flatten the rest
    const low = Math.floor(Math.min(sorted[0], ...line.map(p => p[1])) * 100 - 0.2) / 100, high = Math.ceil(Math.max(top, ...line.map(p => p[1])) * 100 + 0.2) / 100;
    const draw = () => {
      const wide = box.clientWidth, tall = 280, left = 44, right = 12, bottom = 40;
      if (!wide) return;
      const x = y => left + 6 + y / end * (wide - left - right - 12), y = v => 10 + (high - Math.min(v, high)) / (high - low) * (tall - 10 - bottom);
      const step = Math.max(1, Math.ceil((high - low) * 100 / 6)), marks = [];
      for (let v = Math.round(low * 100); v <= high * 100 + 1e-9; v += step) marks.push(v);
      const every = [1, 2, 5, 10, 20].find(n => end / n <= wide / 70) || 50, dates = [];
      for (let v = 0; v <= end; v += every) dates.push(v);
      box.innerHTML = `<svg role="img" aria-label="Yields of ${bonds.length} bonds by years until they are due, next to US government bonds. The table below has the numbers.">
        ${marks.map(v => `<line x1="${left}" x2="${wide - right}" y1="${y(v / 100)}" y2="${y(v / 100)}" stroke="var(--grid)"/><text x="${left - 8}" y="${y(v / 100) + 4}" text-anchor="end">${v}%</text>`).join("")}
        ${plotBox(left, 10, wide - right, tall - bottom, dates.map(x))}
        ${dates.map(v => `<text x="${x(v)}" y="${tall - 22}" text-anchor="middle">${v}</text>`).join("")}<text x="${(left + wide) / 2}" y="${tall - 4}" text-anchor="middle">Years until it is due</text>
        <path d="M${line.map(([a, v]) => `${x(a).toFixed(1)} ${y(v).toFixed(1)}`).join("L")}" fill="none" stroke="var(--dim)" stroke-width="2" stroke-dasharray="7 5"/>
        ${bonds.map(b => `<circle cx="${x(b.years).toFixed(1)}" cy="${y(b.yield).toFixed(1)}" r="4.5" fill="${OWN}" stroke="var(--panel)" stroke-width="1.5"/>`).join("")}
        <circle data-ring r="7" fill="${OWN}" stroke="var(--text)" stroke-width="2" visibility="hidden"/></svg>`;
      const ring = box.querySelector("[data-ring]");
      box.onpointermove = box.onpointerdown = e => {
        const at = box.getBoundingClientRect(), far = b => Math.hypot(x(b.years) - (e.clientX - at.left), y(b.yield) - (e.clientY - at.top));
        const b = bonds.reduce((a, c) => far(c) < far(a) ? c : a);
        ring.setAttribute("cx", x(b.years));
        ring.setAttribute("cy", y(b.yield));
        ring.setAttribute("visibility", "visible");
        read.innerHTML = `${safe(b.name)}: pays <b>${rate(b.yield)}</b> a year until ${day(b.maturity)}, <b>${points(b.spread)}</b> points more than a government bond. Coupon ${fixed(b.coupon, 2)}%, price ${fixed(b.price, 2)}`;
      };
      box.onpointerleave = () => { ring.setAttribute("visibility", "hidden"); read.textContent = idle; };
    };
    draw();
    graphs.add(box, () => ({title: `What the bonds of ${r.name} pay`, symbols: [r.symbol], y: "Yield, % a year", x: "Years until it is due", about: [["Prices of", day(r.bond_day)]], chart: "scatter", plot: [1, 2], source: "iShares' bond funds, and the US Treasury",
      columns: [["Years until due", "ratio"], ["Its bonds", "yield"], ["US government bonds", "yield"], ["Bond", "text"], ["Due", "date"], ["Spread", "yield"], ["Coupon, %", "rate"], ["Price", "price"]],
      rows: () => [...bonds.map(b => [b.years, b.yield, null, b.name, b.maturity, b.spread, b.coupon, b.price]), ...r.curve.map(([years, v]) => [years, null, v, "US government"])].sort((a, b) => a[0] - b[0])}));
    let last_ = box.clientWidth;
    new ResizeObserver(() => { if (box.clientWidth && box.clientWidth !== last_) { last_ = box.clientWidth; draw(); } }).observe(box);
  }

  function chancesPart(r) {
    const rows = [];
    if (r.past) rows.push([`Past defaults of its rating group`, r.past.rates[0], r.past.rates[1],
      `Average of ${r.past.row === "all investment grade companies" ? r.past.row : `companies rated ${r.past.row}`}, 1981 to 2024.${r.past.worst ? ` The group also has companies rated CCC or lower, of which ${chance(r.past.worst[1])} defaulted within five years.` : ""}`]);
    if (r.implied) rows.push(["Implied by its bond prices", r.implied[1], r.implied[5], `Lenders also want a reward for taking risk, so this is well above what usually happens. It assumes they get ${fixed(r.recovered * 100, 0)}% back after a default.`]);
    if (r.model.chances) rows.push(["Model with its share price", r.model.chances[1], r.model.chances[5],
      `Merton's model, from its market value, its debt and price swings of ${fixed(r.model.swings * 100, 0)}% a year. It assumes that the swings stay like that for all five years.`]);
    const grid = barGrid(0, Math.max(...rows.map(w => w[2]), 0.01), pctTick);
    return `<h3>How likely is a default?</h3><p>Nobody knows, so here are the answers of different methods. Where they disagree, the truth is uncertain.</p>
      ${rows.length ? `<p class="dim">Chance of a default within five years</p><div data-id="crChances">${rows.map(w => row(w[0], w[2], grid, chance, false, `Within one year: ${chance(w[1])}. ${w[3]}`)).join("")}${axis(grid)}</div>` : ""}
      ${r.model.missing ? `<p class="dim">No answer from the share price model. ${sentence(safe(r.model.missing))}</p>` : ""}`;
  }

  add("credit", "Credit risk", (box, r, part) => {
    const s = r.spreads, d = r.due, f = r.refinancing, t = r.today, sign = currencySign(r.currency || "USD");
    const amount = n => n == null ? "n/a" : (n < 0 ? "−" : "") + sign + compact(Math.abs(n));
    const newRate = f.new_from === "bonds" ? "what its bonds pay today" : `what companies rated about ${safe(f.new_from)} pay, which its interest coverage suggests`;
    const compared = s && Object.keys(s.usual).length, spreads = compared && barGrid(0, Math.max(s.spread, ...Object.values(s.usual)), (v, digits) => fixed(v * 100, Math.max(0, digits - 2)));
    box.innerHTML = `
      <p>${verdict(r)}</p>
      <div class="coStats">
        ${r.group ? stat("Rating group", safe(r.group), "Of the credit rating agencies, from the bond funds its bonds are in") : ""}
        ${s ? stat("Credit spread", `${points(s.spread)} points`, `What ${s.count === 1 ? "its bond pays" : `its ${s.count} bonds pay on average`} above US government bonds, on ${day(r.bond_day)}`) : ""}
        ${stat("Debt", amount(r.debt), r.debt_at ? `With leases, at ${month(r.debt_at)}` : "Yahoo has no debt figure for it")}
        ${t.cover == null ? "" : stat("Interest coverage", times(t.cover), `Operating profit compared with interest, year to ${month(r.until)}. Debt health has its history`)}
      </div>
      ${r.bonds.length && r.curve ? `<h3>What its bonds pay</h3>
        <div class="key"><span><i class="block" style="background:${OWN};border-radius:50%"></i>Its bonds</span><span><i class="dashed" style="border-color:var(--dim)"></i>US government bonds</span></div>
        <div class="crChart" data-id="crYields"></div><div class="read" data-id="crRead"></div>
        <details><summary>All ${r.bonds.length} bonds</summary><div class="scroll" tabindex="0" role="region" aria-label="Its bonds" style="margin-top:10px"><table data-id="crBonds"></table></div></details>` : ""}
      ${compared ? `<h3>Its spread next to other bonds</h3><p class="dim">Percentage points a year above US government bonds, for bonds that run equally long</p>
        <div data-id="crSpreads">${[...r.groups.filter(g => s.usual[g] != null).map(g => [safe(g), s.usual[g], false]), [safe(r.symbol), s.spread, true]].sort((a, b) => a[1] - b[1]).map(w => row(w[0], w[1], spreads, points, w[2])).join("")}${axis(spreads)}</div>` : ""}
      ${chancesPart(r)}
      <h3>When its debt is due</h3>
      ${d ? `<div data-id="crDue"></div>
        <p>From its annual report for the year to ${month(d.end)}, by fiscal year. It may have paid part of the first year's amount since then, or replaced it with new debt.${d.later == null ? " The report doesn't give the amount due after that in a form this app can read." : ""}${d.differs ? ` The amounts add up to ${amount(d.listed)}, but its balance sheet had ${amount(d.debt)} of debt with leases, so part of the debt is missing here or counted in another way.` : ""}</p>`
      : `<p>Its reports don't list this in a form this app can read. ${r.bonds.length ? "The chart above shows when its bonds are due, but not how much." : "Only companies that report to the SEC in US dollars can have it."}</p>`}
      ${f.covered == null && f.extra == null ? "" : `<h3>${d ? "Could it pay or replace that?" : "What would replacing debt cost?"}</h3><div class="coStats">
        ${f.covered == null ? "" : stat("Money for the first two years", times(f.covered), `${amount(f.cash)} in cash and short-term investments${f.left > 0 ? ` at ${month(d.end)} plus ${amount(f.left)} of free cash flow after dividends in that year` : f.left < 0 ? ` at ${month(d.end)}, and that year left no cash after dividends` : ""}, against ${amount(f.two_years)} due. ${f.covered >= 1 ? "It could pay that without new loans" : "It has to borrow again for the rest, as many healthy companies do"}`)}
        ${f.extra == null ? "" : stat("Replacing debt at today's rates", `${f.extra < 0 ? "−" : "+"}${amount(Math.abs(f.extra))} a year`, `Interest on the ${amount(f.soon)} due within ${f.soon_years === 1 ? "a year" : `${f.soon_years} years of that report`}, at ${rate(f.new_rate)} instead of about ${rate(f.paid_rate)} now. The new rate is ${newRate}`)}</div>`}
      ${r.no_cover && !r.model.chances ? "" : `<h3>What if things go wrong?</h3>${r.model.chances ? '<p class="dim">The chances of a default are from the model with the share price.</p>' : ""}
        <div class="wide"><table data-id="crWhat"></table></div>
        <form class="crOwn" data-id="crForm">
          <label>Operating profit, %<input name="profit" type="number" step="any" min="-200" max="200" value="-30" required></label>
          <label>Share price, %<input name="share" type="number" step="any" min="-99" max="200" value="-30" required></label>
          <label>Price swings, times<input name="swings" type="number" step="any" min="0.2" max="5" value="1.5" required></label>
          <label>New debt costs, + points<input name="rate" type="number" step="any" min="-5" max="30" value="2" required></label>
          <button>Try your own</button></form><div role="status" class="dim" data-id="crMsg"></div>
        ${r.no_cover ? `<p class="dim">No interest coverage here. ${sentence(safe(r.no_cover))}</p>` : ""}`}
      <div class="note"><div><b>The credit spread</b> is what a bond pays a year above a US government bond that runs equally long. It pays lenders for the risk of a default, and for a bond that is harder to sell. Prices are iShares' own estimates from the evening before, not offers.</div>
        <div><b>The rating group</b> comes from the bond funds that hold its bonds, because each of them only takes certain ratings. The exact letters of S&P, Moody's and Fitch, such as AA−, aren't free, so they aren't here.</div>
        <div><b>Default chances</b> are rough. The past ones are averages of S&P Global Ratings. The model says a company defaults when its business is worth less than its debt, and it knows nothing about its loan terms, its cash or whether banks will help.</div>
        <div><b>The what-if cases</b> are this app's own assumptions and not forecasts. Debt due soon is replaced at what new debt costs today plus the extra points, and the rest keeps its interest. In the crisis of 2008, bonds rated Baa, which is the same as BBB, paid about 4 points more than before. The rating next to an interest coverage is a guess from that one number, as in Debt health.</div></div>
      ${foot(r, "This is for learning, and not a credit rating or advice.")}`;

    if (r.bonds.length && r.curve) {
      yields(part("crYields"), part("crRead"), r);
      part("crBonds").innerHTML = `<tr><th>Bond</th><th>Due</th><th>Coupon</th><th>Price</th><th>Yield</th><th>Spread</th></tr>` +
        r.bonds.map(b => `<tr><td>${safe(b.name)}</td><td>${day(b.maturity)}</td><td>${fixed(b.coupon, 2)}%</td><td>${fixed(b.price, 2)}</td><td>${rate(b.yield)}</td><td>${points(b.spread)}</td></tr>`).join("");
    }
    if (d) bars(part("crDue"), [...d.years.map(y => [`To ${month(y.end)}`, y.amount]), ...(d.later == null ? [] : [["Later", d.later]])], amount, `Debt of ${r.name} by when it is due`, OWN,
      {symbols: [r.symbol], y: `Amount due, ${r.currency || "USD"}`, name: "Amount due", kind: "money", at: [["Fiscal year", "text"]], about: [["From its annual report for the year to", day(d.end)]], source: "Its annual report to the SEC"});
    const chances = [["Past defaults of its rating group", r.past && r.past.rates], ["Implied by its bond prices", r.implied && [r.implied[1], r.implied[5]]], ["Model with its share price", r.model.chances && [r.model.chances[1], r.model.chances[5]]]].filter(w => w[1]);
    graphs.add(part("crChances"), () => ({title: `How likely a default of ${r.name} is`, symbols: [r.symbol], y: "Chance, %", chart: "bar", plot: [2], source: "S&P Global Ratings, iShares and Yahoo Finance, worked out by this app",
      columns: [["Method", "text"], ["Within one year", "yield"], ["Within five years", "yield"]], rows: () => chances.map(([name, [one, five]]) => [name, one, five])}));
    if (compared) graphs.add(part("crSpreads"), () => ({title: `Credit spread of ${r.name} next to other bonds`, symbols: [r.symbol], y: "Percentage points a year above US government bonds", chart: "bar", about: [["Prices of", day(r.bond_day)]], source: "iShares' bond funds, and the US Treasury",
      columns: [["Bonds", "text"], ["Spread, percentage points", "ratio"]], rows: () => [...r.groups.filter(g => s.usual[g] != null).map(g => [g, s.usual[g] * 100]), [r.symbol, s.spread * 100]].sort((a, b) => a[1] - b[1])}));
    const table = part("crWhat");
    if (!table) return;
    const cover = !r.no_cover && t.cover != null, model = !!r.model.chances, signed = (n, unit) => `${n > 0 ? "+" : ""}${fixed(n, Number.isInteger(n) ? 0 : 1)}${unit}`;
    const assumed = ([profit, share, swings, extra]) => [profit && `profit ${signed(profit, "%")}`, share && `shares ${signed(share, "%")}`, swings !== 1 && `swings ×${swings}`, extra && `new debt ${signed(extra, Math.abs(extra) === 1 ? " point" : " points")}`].filter(Boolean).join(", ") || "nothing changes";
    const line = (name, note, x) => `<tr><td>${name}<small>${note}</small></td>${cover ? `<td${x.cover != null && x.cover < 1 ? ' class="down"' : ""}>${times(x.cover)}${x.rating ? `<small>like ${safe(x.rating)}</small>` : ""}</td>` : ""}${model ? `<td>${chance(x.chances[1])}</td><td>${chance(x.chances[5])}</td>` : ""}</tr>`;
    if (!cover && !model) {
      table.closest(".wide").previousElementSibling.remove();
      part("crForm").remove();
      table.closest(".wide").remove();
      return;
    }
    const known = `<tr><th>Case</th>${cover ? "<th>Interest coverage</th>" : ""}${model ? "<th>Default within 1 year</th><th>Within 5 years</th>" : ""}</tr>${line("Today", "with the interest it pays now", t)}${r.scenarios.map(x => line(safe(x.name), assumed(x.assumed), x)).join("")}`;
    table.innerHTML = known;
    let round = 0;
    part("crForm").onsubmit = async e => {
      e.preventDefault();
      const values = Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, Number(v)])), id = ++round;
      part("crMsg").textContent = "Working it out…";
      try {
        const x = await api(`/api/company/${encodeURIComponent(r.symbol)}/credit/scenario?${new URLSearchParams(values)}`);
        if (id !== round) return;
        table.innerHTML = known + line("Your own", assumed([values.profit, values.share, values.swings, values.rate]), x);
        part("crMsg").textContent = "Your own case is the last line of the table.";
      } catch (problem) {
        if (id === round) part("crMsg").textContent = problem.message;
      }
    };
  });
})();
