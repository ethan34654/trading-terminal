// Institutions, funds and insiders that own the company, as a tab of Company research (shell.js).
(() => {
  const {add, safe, day, pct, change, compact, none, bars, foot} = companyResearch;
  const month = iso => day(iso, {month: "short", year: "numeric"});

  add("ownership", "Owners", (box, r, part) => {
    const {totals, owners} = r.history;
    const quarters = totals.map(t => t.reported);
    const stat = (name, value, about) => `<div><span class="dim">${name}</span><b>${value}</b><small>${about}</small></div>`;
    const list = (title, rows, about) => !rows.length ? "" : `<h3>${title}</h3><p class="dim">${about}</p>
      <div class="wide" tabindex="0" role="region" aria-label="${title}"><table style="min-width:640px"><tr><th>Name</th><th>Part of the company</th><th>Shares</th><th>Change in shares</th><th>Worth</th><th>Reported for</th></tr>
      ${rows.map(h => `<tr><td>${safe(h.name)}</td><td>${pct(h.percent, 2)}</td><td>${compact(h.shares)}</td><td>${change(h.change)}</td><td>${h.value == null ? none : "$" + compact(h.value)}</td><td>${day(h.reported)}</td></tr>`).join("")}</table></div>`;
    const known = Object.entries(owners).filter(([, held]) => quarters.filter(q => held[q] != null).length > 1)
      .sort((a, b) => (b[1][quarters.at(-1)] ?? 0) - (a[1][quarters.at(-1)] ?? 0));
    const half = r.half_year;
    box.innerHTML = `
      <div class="coStats">
        ${stat("Held by institutions", pct(r.institutions_percent), r.institutions_count ? `${r.institutions_count.toLocaleString("en-US")} of them, such as fund companies and banks` : "Such as fund companies and banks")}
        ${stat("Held by insiders", pct(r.insiders_percent, 2), "Directors, executives and other owners close to the company")}
        ${half ? stat("Insider trades, past 6 months", `${compact(half.got.shares ?? 0)} got, ${compact(half.sold.shares ?? 0)} sold`, "Shares. Those they got include awards from the company, not only shares they paid for") : ""}
      </div>
      <h3>Part held by institutions over time</h3>
      ${totals.length > 1 ? '<div data-id="ownBars"></div>' : `<p>The history starts now${r.quarter ? `, with the reports for ${month(r.quarter)}` : ""}. Free data only has the latest quarter, so the app saves ${safe(r.symbol)} from today on and adds each new quarter while it's running.</p>`}
      ${known.length ? `<div class="wide" style="margin-top:12px"><table><tr><th>Part of the company</th>${quarters.map(q => `<th>${month(q)}</th>`).join("")}</tr>
        ${known.map(([name, held]) => `<tr><td>${safe(name)}</td>${quarters.map(q => `<td>${pct(held[q], 2)}</td>`).join("")}</tr>`).join("")}</table></div>` : ""}
      ${list("Largest institutions", r.institutions, "The change is against each one's report for the quarter before.")}
      ${list("Largest funds", r.funds, "Many of these belong to the institutions above, so don't add the two together.")}
      ${r.insiders.length ? `<h3>Insiders</h3><div class="wide" tabindex="0" role="region" aria-label="Insiders"><table class="names" style="min-width:640px"><tr><th>Name</th><th>Role</th><th>Shares</th><th>Latest trade</th><th>Date</th></tr>
        ${r.insiders.map(i => `<tr><td>${safe(i.name)}</td><td>${safe(i.role)}</td><td>${compact(i.shares)}</td><td>${safe(i.last) || none}</td><td>${i.date ? day(i.date) : none}</td></tr>`).join("")}</table></div>` : ""}
      ${foot(r, "Institutions have up to 45 days after a quarter ends to report, so these numbers are always some weeks old.")}`;
    if (totals.length > 1) bars(part("ownBars"), totals.map(t => [month(t.reported), t.percent]), n => pct(n), "Part held by institutions", undefined,
      {title: `${r.symbol}: part held by institutions`, symbols: [r.symbol], y: "Part of the shares, %", kind: "yield", source: "Yahoo Finance, saved by this app each quarter", at: [["Quarter ended", "date"], totals.map(t => t.reported)]});
  });
})();
