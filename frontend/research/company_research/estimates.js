// Analyst estimates, price targets and ratings, as a tab of Company research (shell.js).
(() => {
  const {add, safe, day, pct, change, compact, none, foot} = companyResearch;
  // Blue for buy and orange for sell around a neutral gray, so it also works for color blindness
  const RATING_COLORS = ["#2f7fd6", "#8dbbee", "#6f7f8d", "#f0a884", "#e0672f"];
  const perShare = n => n == null ? none : (n < 0 ? "−" : "") + Math.abs(n).toFixed(2);
  const quarter = iso => day(iso, {month: "short", year: "numeric"});

  function targetPlot(t) {
    const low = Math.min(t.low ?? t.mean, t.current, t.mean), high = Math.max(t.high ?? t.mean, t.current, t.mean), at = n => `${4 + (n - low) / (high - low || 1) * 92}%`;
    const mark = (n, color, name, above) => `<i style="position:absolute;left:${at(n)};top:26px;width:12px;height:12px;border-radius:50%;margin-left:-6px;background:${color};box-shadow:0 0 0 2px var(--panel)"></i>
      <span style="position:absolute;left:clamp(60px,${at(n)},calc(100% - 60px));${above ? "top:0" : "top:46px"};transform:translateX(-50%);white-space:nowrap">${name} ${money(n)}</span>`;
    return `<div style="position:relative;height:70px;margin:12px 0" role="img" aria-label="Price ${money(t.current)}, average target ${money(t.mean)}, from ${money(t.low ?? t.mean)} to ${money(t.high ?? t.mean)}">
      <div style="position:absolute;left:${at(t.low ?? t.mean)};right:calc(100% - ${at(t.high ?? t.mean)});top:30px;height:4px;border-radius:2px;background:#338ced"></div>
      ${mark(t.mean, "#338ced", "Average target", true)}${mark(t.current, "var(--text)", "Price now", false)}</div>`;
  }

  function ratingRows(r) {
    const key = r.rating_names.map((n, i) => `<span style="white-space:nowrap"><i style="display:inline-block;width:12px;height:12px;margin-right:6px;vertical-align:-1px;background:${RATING_COLORS[i]}"></i>${n}</span>`).join("");
    return `<div style="display:flex;flex-wrap:wrap;gap:4px 18px;margin-bottom:10px">${key}</div>` + r.ratings.map(m => {
      const name = m.months_ago === 0 ? "This month" : m.months_ago === 1 ? "Last month" : `${m.months_ago} months ago`;
      return `<div style="display:grid;grid-template-columns:110px minmax(0,1fr);align-items:center;margin:6px 0"><span class="dim">${name}</span>
        <div style="display:flex;gap:2px" role="img" aria-label="${name}: ${m.counts.map((c, i) => `${c} ${r.rating_names[i]}`).join(", ")}">${m.counts.map((c, i) => c ? `<span title="${r.rating_names[i]}: ${c} of ${m.total}" style="flex:${c};min-width:22px;padding:3px 0;text-align:center;font-weight:600;color:${i === 0 || i === 2 ? "#fff" : "#0a1118"};background:${RATING_COLORS[i]}">${c}</span>` : "").join("")}</div></div>`;
    }).join("");
  }

  add("estimates", "Analyst estimates", (box, r, part) => {
    const t = r.targets;
    const head = p => `<th scope="col">${p.name}${p.ends ? `<small>to ${quarter(p.ends)}</small>` : ""}</th>`;
    const block = (title, key, write) => {
      const cells = work => r.periods.map(p => `<td>${p[key] ? work(p[key]) : none}</td>`).join("");
      const currency = r.periods.find(p => p[key]?.currency)?.[key].currency;
      return `<tr class="group"><th scope="colgroup" colspan="${r.periods.length + 1}">${title}${currency ? `, in ${safe(currency)}` : ""}</th></tr>
        <tr><td>Average estimate</td>${cells(x => `<b>${write(x.average)}</b>`)}</tr>
        <tr><td>Lowest to highest</td>${cells(x => `${write(x.low)} to ${write(x.high)}`)}</tr>
        <tr><td>Same period a year earlier</td>${cells(x => write(x.year_ago))}</tr>
        <tr><td>Expected growth</td>${cells(x => change(x.growth))}</tr>
        <tr><td>Analysts</td>${cells(x => x.analysts ?? none)}</tr>`;
    };
    const moved = r.periods.filter(p => p.revisions);
    box.innerHTML = `
      <p class="first">These are analysts' estimates, not this app's forecasts. The app's own numbers are in the Forecast tab and in the valuation sections further down.</p>
      ${t ? `<h3>Price targets for the next 12 months</h3>${targetPlot(t)}
        <p>${t.analysts ? `${t.analysts} analysts expect` : "Analysts expect"} ${money(t.mean)} on average, which is ${pct(Math.abs(t.upside))} ${t.upside < 0 ? "below" : "above"} the price now.${t.low != null && t.high != null ? ` Their targets run from ${money(t.low)} to ${money(t.high)}.` : ""} Targets are often wrong.</p>` : ""}
      ${r.ratings.length ? `<h3>Ratings</h3>${ratingRows(r)}` : ""}
      ${r.periods.length ? `<h3>Estimates</h3><div class="wide" tabindex="0" role="region" aria-label="Estimates"><table style="min-width:620px"><tr><th><span class="unseen">Name</span></th>${r.periods.map(head).join("")}</tr>
        ${block("Earnings per share", "eps", perShare)}${block("Revenue", "sales", compact)}</table></div>` : ""}
      ${moved.length ? `<h3>How the earnings estimates changed</h3><div class="wide" tabindex="0" role="region" aria-label="Changes of the estimates"><table style="min-width:700px">
        <tr><th><span class="unseen">Name</span></th>${moved[0].revisions.points.map(([ago]) => `<th scope="col">${ago ? `${ago} days ago` : "Now"}</th>`).join("")}<th scope="col">90-day change</th><th scope="col">Past 30 days</th></tr>
        ${moved.map(p => `<tr><td>${p.name}</td>${p.revisions.points.map(([, v]) => `<td>${perShare(v)}</td>`).join("")}<td>${p.revisions.percent == null ? perShare(p.revisions.change) : change(p.revisions.percent)}</td>
          <td>${p.revisions.up == null ? none : `${p.revisions.up} raised, ${p.revisions.down ?? 0} lowered`}</td></tr>`).join("")}</table></div>` : ""}
      ${r.surprises.length ? `<h3>Past earnings surprises</h3><div class="wide"><table><tr><th>Quarter ended</th><th>Expected</th><th>Actual</th><th>Surprise</th></tr>
        ${r.surprises.map(s => `<tr><td>${quarter(s.quarter)}</td><td>${perShare(s.expected)}</td><td>${perShare(s.actual)}</td><td>${change(s.surprise)}</td></tr>`).join("")}</table></div>
        <p data-id="estMore"></p>` : ""}
      ${foot(r)}`;
    const more = part("estMore");
    if (more) {
      const b = Object.assign(document.createElement("button"), {type: "button", className: "plain", textContent: "See every past report and what the stock did"});
      b.onclick = () => {
        goToTab("research");    // the company page has this button too
        $("epsSymbol").value = r.symbol;
        $("epsSymbol").dispatchEvent(new Event("input", {bubbles: true}));
        $("eps").closest("section").scrollIntoView({behavior: "smooth"});
        $("eps").requestSubmit();
      };
      more.append(b);
    }
  });
})();
