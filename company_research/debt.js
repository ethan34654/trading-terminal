// Debt health of one company, as a tab of Company research (shell.js): can it pay its interest, what does it owe, and a bankruptcy
// risk score. Uses linesOverTime and chartNumbers from company_numbers.js.
(() => {
  const {add, day, compact, pick, foot} = companyResearch;
  document.head.append(Object.assign(document.createElement("style"), {textContent: `
    .debtZones{position:relative;margin:34px 0 26px;max-width:640px}
    .debtZones>div{display:flex;gap:2px}
    .debtZones>div span{height:14px;background:var(--edge)}
    .debtZones>div span:first-child{border-radius:4px 0 0 4px;background:var(--down)}
    .debtZones>div span:last-child{border-radius:0 4px 4px 0;background:var(--up)}
    .debtZones b{position:absolute;bottom:20px;translate:-50%;white-space:nowrap}
    .debtZones b::after{content:"";position:absolute;left:50%;bottom:-24px;width:4px;height:24px;margin-left:-2px;background:var(--text);border-radius:2px;box-shadow:0 0 0 2px var(--panel)}
    .debtZones small{position:absolute;top:18px;translate:-50%;white-space:nowrap}
  `}));
  const ZONES = {safe: "low-risk zone", between: "gray zone in the middle", distress: "high-risk zone"};
  const times = (n, short) => Math.abs(n) >= 100 || short && Number.isInteger(n) ? `${fixed(n, 0)}×` : `${fixed(Number(n.toFixed(1)) || 0, 1)}×`;
  const two = (n, short) => fixed(Number(n.toFixed(2)) || 0, short && Number.isInteger(n) ? 0 : 2);
  const month = iso => day(iso, {month: "short", year: "numeric"});

  function verdict(r) {
    const s = r.score, c = r.coverage;
    const about = {safe: "Companies with books like these rarely go bankrupt within two years.", between: "The score can't tell which way it goes. Many ordinary companies are here.",
      distress: "Its books look like those of companies that got into trouble. That is a warning and not a forecast: most companies that score this low never go bankrupt."}[s.zone];
    return [s.value == null ? `<b>${safe(r.name)} has no bankruptcy score.</b> ${sentence(safe(s.missing))}` : `<b>${safe(r.name)} is in the ${ZONES[s.zone]}, with a score of ${two(s.value)}.</b> ${about}`,
      c.value == null ? "" : c.value < 0 ? "Its operations lost money, so they didn't pay any of its interest." : c.value < 1 ? "Its operating income doesn't cover its interest." : c.value < c.thin ? "Its operating income covers its interest, but with little room for a bad year." : `Its operating income covers its interest ${times(c.value).slice(0, -1)} times, so it can pay it for now.`].filter(Boolean);
  }

  function gauge(s) {
    const low = Math.min(-1, s.value - 0.5), high = Math.max(5, s.value + 0.5), at = v => (v - low) / (high - low) * 100;
    return `<div class="debtZones" role="img" aria-label="Score ${two(s.value)}. High risk below ${s.distress}, low risk above ${s.safe}">
      <div><span style="flex:${at(s.distress)}"></span><span style="flex:${at(s.safe) - at(s.distress)}"></span><span style="flex:${100 - at(s.safe)}"></span></div>
      <b style="left:${at(s.value)}%">${two(s.value)}</b>
      <small style="left:${at(s.distress) / 2}%">High risk</small><small style="left:${at(s.distress)}%">${s.distress}</small><small style="left:${at(s.safe)}%">${s.safe}</small><small style="left:${(at(s.safe) + 100) / 2}%">Low risk</small></div>`;
  }

  add("debt", "Debt health", (box, r, part) => {
    const s = r.score, c = r.coverage, sign = currencySign(r.currency || "USD");
    const amount = n => n == null ? "n/a" : (n < 0 ? "−" : "") + sign + compact(Math.abs(n));
    const stat = (name, value, note) => `<div>${name}<b>${value}</b>${note}</div>`;
    const fact = name => r.facts.find(f => f.name === name);
    const ratio = (name, good) => { const f = fact(name); return f ? stat(name, f.value == null ? "n/a" : `${fixed(f.value, 2)}×`, f.value == null ? safe(f.missing) : good(f)) : ""; };
    const when = month(r.year_end), left = r.debt != null && r.cash != null ? r.debt - r.cash : null;
    const [first, ...more] = verdict(r);
    box.innerHTML = `
      <p>${first}</p>${s.value == null ? "" : gauge(s)}
      ${more.map(t => `<p>${t}</p>`).join("")}
      ${s.cautions.map(t => `<p class="dim">${safe(t)}</p>`).join("")}
      <div class="coStats">
        ${stat("Interest coverage", c.value == null ? "n/a" : times(c.value), c.value == null
          ? sentence(safe(c.missing)) + (c.older ? ` It was ${times(c.older.value)} in the year to ${month(c.older.end)}.` : "")
          : `Operating income of ${amount(c.profit)} against ${amount(c.interest)} of interest, year to ${when}.${c.rating ? ` Usual for a rating of about ${safe(c.rating)}.` : ""}${c.recent ? ` Past four quarters: ${times(c.recent.value)}.` : ""}`)}
        ${stat("Debt", amount(r.debt), left == null ? `At ${when}` : left > 0 ? `${amount(left)} more than its cash and short-term investments, at ${when}` : `${amount(-left)} less than its cash and short-term investments, at ${when}`)}
        ${r.due == null || r.cash == null ? "" : stat("Debt due within a year", amount(r.due), `It has ${amount(r.cash)} in cash and short-term investments, at ${when}`)}
        ${ratio("Debt to EBITDA", () => "Years of earnings before interest, tax and depreciation that its debt equals, latest quarter")}
        ${ratio("Debt to equity", () => "Debt compared with assets minus debts, latest quarter")}
        ${ratio("Current ratio", f => `What it can turn into cash within a year, against the bills of that year. ${f.value < 1 ? "Below 1 is common in businesses that are paid before their own bills are due, such as shops" : "Above 1 covers them"}`)}
      </div>
      <div data-id="dhPast" hidden><h3>Over the years</h3><div class="bar"><div data-id="dhWhich"></div><button type="button" class="plain" data-id="dhOthers">Compare with other companies</button></div>
        <div data-id="dhChart"></div><div class="read" data-id="dhRead"></div></div>
      ${s.value == null ? "" : `<h3>What the score is made of</h3>
      <div class="wide"><table data-id="dhParts"></table></div>
      <p>${s.recent ? `With the latest quarter, to ${month(s.recent.end)}, the score is <b>${two(s.recent.value)}</b>, in the ${ZONES[s.recent.zone]}. ` : ""}${s.first == null ? "" : `Altman's first version, made for manufacturers and with today's share price in it, gives <b>${two(s.first)}</b>. Its low-risk zone starts at ${s.first_safe} and its high-risk zone below ${s.first_distress}, so that is the ${ZONES[s.first_zone]}.`}</p>`}
      <div class="note"><div><b>The score</b> is the Z''-score that Edward Altman published in 1995. He compared companies that went bankrupt with ones that didn't, and found four ratios that told them apart. It needs only the company's books and works outside manufacturing too. It wasn't made for banks, insurers, real estate and companies that lend to their customers, so they have none here.</div>
        <div><b>It is a rough guide.</b> It knows nothing about new loans, lawsuits, a coming loss or whether banks will lend more. It gives false alarms, and a healthy score doesn't rule out trouble. Never buy or sell because of it alone.</div>
        <div><b>Interest coverage</b> is how many times a year of operating income pays the interest. Below 1 it has to use savings or borrow to pay. The rating is a guess from this one ratio, from Aswath Damodaran's table for large companies, and not an agency's.</div></div>
      ${foot(r, "Figures can have gaps or mistakes, so check the company's own report before relying on one.")}`;
    if (s.value != null) part("dhParts").innerHTML = `<tr><th>Ratio</th><th>Value</th><th>Weight</th><th>Points</th></tr>${s.parts.map(p => `<tr><td>${safe(p.name)}<small>${safe(p.about)}</small></td><td>${two(p.ratio)}</td><td>× ${p.weight}</td><td>${two(p.points)}</td></tr>`).join("")}
      <tr style="font-weight:600"><td>Score, year to ${when}</td><td></td><td></td><td>${two(s.value)}</td></tr>`;

    const VIEWS = {score: ["Bankruptcy risk score", "Bankruptcy risk score", two, [[s.safe, `Low risk above ${s.safe}`], [s.distress, `High risk below ${s.distress}`]]],
      cover: ["Interest coverage", "Interest cover", times, [[1, "1× only just pays the interest"]]]};
    const known = Object.keys(VIEWS).filter(key => r.history.filter(h => h[key] != null).length > 1);
    if (!known.length) return;
    let shown = known[0];
    const range = timeRanges.make("debt", part("dhChart"), {all: "All years there are", draw: () => draw()});
    part("dhPast").hidden = false;
    const draw = () => {
      const [name, , write, guides] = VIEWS[shown], years = range.cut(r.history.filter(h => h[shown] != null));
      linesOverTime(part("dhChart"), part("dhRead"), [{name: r.symbol, look: LINE_LOOKS[0], points: years.map(h => ({end: h.end, value: h[shown], group: h.end}))}],
        {write, guides, label: `${name} of ${r.name} by fiscal year`, step: 366, clip: shown === "cover", idle: "By fiscal year. Point at the chart to see one.",
          about: {title: `${r.symbol}: ${name.toLowerCase()} by fiscal year`, symbols: [r.symbol], y: shown === "cover" ? "Operating profit, times the interest" : "Z''-score of Altman", x: "Fiscal year ended", kind: "ratio", source: "Yahoo Finance and its reports to the SEC, worked out by this app"}});
    };
    pick(part("dhWhich"), "What to show", known.map(key => [key, VIEWS[key][0]]), shown, key => { shown = key; draw(); });
    part("dhOthers").onclick = () => chartNumbers(r.symbol, VIEWS[shown][1]);
    draw();
  });
})();
