// Income statement, balance sheet, cash flow and ratios, as a tab of Company research (shell.js). Uses chartNumbers from company_numbers.js.
(() => {
  const {add, safe, day, pct, change, compact, none, pick, bars, foot} = companyResearch;
  const month = iso => day(iso, {month: "short", year: "numeric"});

  // More of these is good. A rising cost isn't, so the other rows stay without a color.
  const GOOD = ["sales", "gross", "operating", "pretax", "profit", "eps", "start_profit", "operating_cash", "free_cash", "equity"];

  add("statements", "Financial statements", (box, r, part) => {
    box.innerHTML = `
      <div class="bar"><div data-id="fsWhich"></div><div data-id="fsSpan"></div></div>
      <div class="bar" data-id="fsViewRow"><span class="dim">Show</span><div data-id="fsView"></div></div>
      <div data-id="fsBarsBox"><h3 class="first" data-id="fsTitle"></h3><div data-id="fsBars"></div><button type="button" class="plain" data-id="fsOthers" style="margin-top:10px">Compare with other companies, over more years</button></div>
      <div class="wide" tabindex="0" role="region" aria-label="Figures by period" style="margin-top:16px"><table data-id="fsTable"></table></div>
      <p class="note dim" data-id="fsNote"></p>
      <div data-id="fsLong" hidden><h3>Longer history</h3><div class="bar"><div data-id="fsLongPick"></div><div data-id="fsLongSpan"></div></div><div class="bar"><span class="dim">Show</span><div data-id="fsLongView"></div></div><div data-id="fsLongBars"></div>
        <p class="note dim">Source: the company's own reports to the SEC, in USD. A quarter that a company only reported as part of a longer period is worked out from the difference. Net income here can include the part for preferred shares, so it can be slightly higher than above.</p></div>
      ${foot(r, `${r.currency ? `Amounts are in ${safe(r.currency)}. ` : ""}Figures can have gaps or mistakes, so check the company's own report before relying on one.`)}`;
    let which = setup.read("statement", "income", [...r.years.statements.map(s => s.key), "ratios"]), span = setup.read("statementSpan", "years", ["years", "quarters"]), view = setup.read("statementView", "values"), row = null;

    const write = {
      money: compact, count: compact, "per share": n => n == null ? none : (n < 0 ? "−" : "") + Math.abs(n).toFixed(2),
      percent: n => pct(n), times: n => n == null ? none : `${n.toFixed(2)}×`,
    };
    const plain = html => html.replace(/<[^>]*>/g, "");

    function draw() {
      const data = r[span], ratios = which === "ratios", ends = data.ends;
      part("fsViewRow").hidden = ratios;
      const statement = data.statements.find(s => s.key === which);
      const rows = ratios ? data.ratios : statement.rows;
      // The bars follow the row that was clicked
      const chosen = rows.find(x => x.name === row) || rows.find(x => x.key === "assets") || rows.find(x => x.key === "operating_cash") || rows[0];
      part("fsBarsBox").hidden = !chosen;
      if (!chosen) return part("fsTable").innerHTML = '<tr><td class="dim">Yahoo has no figures for this.</td></tr>';
      const shown = ratios ? "values" : view === "quarter" && span === "years" ? "values" : view;
      const cells = x => x[shown].map(n => shown === "values" ? write[x.kind](n) : shown === "part" ? pct(n) : GOOD.includes(x.key) ? change(n) : change(n).replace(/<span class="(up|down)">/, "<span>"));
      const useful = shown === "part" ? rows.filter(x => x.part.some(n => n != null)) : rows;
      part("fsTable").style.minWidth = `${210 + ends.length * 90}px`;
      part("fsTable").innerHTML = `<tr><th>${span === "years" ? "Fiscal year ended" : "Quarter ended"}</th>${ends.map(e => `<th scope="col">${month(e)}</th>`).join("")}</tr>` +
        useful.map(x => `<tr${x.total ? ' style="font-weight:600"' : ""}><td><button type="button" class="link" data-row="${safe(x.name)}" style="text-align:left;font-weight:inherit${x === chosen ? ";color:var(--act)" : ""}" title="Show it in the chart">${safe(x.name)}</button>${x.about ? `<small>${safe(x.about)}</small>` : ""}</td>${cells(x).map(c => `<td>${c}</td>`).join("")}</tr>`).join("");
      part("fsTitle").textContent = `${chosen.name} by ${span === "years" ? "fiscal year" : "quarter"}`;
      bars(part("fsBars"), ends.map((e, i) => [month(e), chosen.values[i]]).reverse(), n => plain(write[chosen.kind](n)), part("fsTitle").textContent, undefined, {title: `${r.symbol} ${part("fsTitle").textContent.toLowerCase()}`, symbols: [r.symbol], name: chosen.name,
        y: `${chosen.name}, ${{money: r.currency || "its currency", count: "number", "per share": `${r.currency || "its currency"} per share`, percent: "%", times: "times"}[chosen.kind]}`, kind: {money: "money", count: "number", "per share": "price", percent: "yield", times: "ratio"}[chosen.kind],
        about: [["Report", ratios ? "Ratios" : statement.name]], source: "Yahoo Finance", at: [[span === "years" ? "Fiscal year ended" : "Quarter ended", "date"], ends.toReversed()]});
      part("fsOthers").onclick = () => chartNumbers(r.symbol, chosen.key === "start_profit" ? "profit" : chosen.key || chosen.name);
      part("fsNote").textContent = "Click a row to see it in the chart. " + (
        shown === "part" ? (which === "balance" ? "Each line is shown as part of total assets." : "Each line is shown as part of revenue in the same period.")
        : shown === "year" ? "Change against the same period a year earlier. It shows n/a after a loss or when the earlier period is missing." + (span === "quarters" ? " Yahoo only has about 5 quarters, so older ones have nothing to compare with." : "")
        : shown === "quarter" ? "Change against the quarter before. Many companies sell more in some seasons, so the change on a year earlier is often fairer."
        : which === "cash" ? "Money going out is negative."
        : ratios && span === "quarters" ? "Returns on equity and assets are only shown by year, because one quarter's profit is too short for them." : "");
    }

    function drawView() {
      const options = [["values", "Amounts"], ["part", which === "balance" ? "Part of total assets" : "Part of revenue"], ["year", "Change on a year earlier"]];
      if (span === "quarters") options.push(["quarter", "Change on the quarter before"]);
      if (!options.some(o => o[0] === view)) view = "values";
      pick(part("fsView"), "What to show", options, view, key => { view = key; setup.keep("statementView", key); draw(); });
    }
    pick(part("fsWhich"), "Statement", [...r.years.statements.map(s => [s.key, s.name]), ["ratios", "Ratios"]], which, key => { which = key; setup.keep("statement", key); row = null; drawView(); draw(); });
    pick(part("fsSpan"), "Period", [["years", "By year"], ["quarters", "By quarter"]], span, key => { span = key; setup.keep("statementSpan", key); drawView(); draw(); });
    part("fsTable").onclick = e => {
      if (!e.target.dataset.row) return;
      row = e.target.dataset.row;
      draw();
      [...part("fsTable").querySelectorAll("[data-row]")].find(b => b.dataset.row === row)?.focus({preventScroll: true});
    };
    drawView();
    draw();

    if (r.long) {
      let name = r.long.years[0].name, by = "years", growing = false;
      const drawLong = () => {
        const figure = r.long[by].find(l => l.name === name) || r.long[by][0];
        name = figure.name;
        const label = end => by === "years" ? end.slice(0, 4) : day(end, {month: "short", year: "2-digit"}).replace(" ", " ’");
        bars(part("fsLongBars"), figure.points.map(([end, value, change]) => [label(end), growing ? change : value]), n => plain(growing ? pct(n, 0) : compact(n)), name, undefined, {title: `${r.symbol} ${name.toLowerCase()}${growing ? ", change on a year earlier," : ""} by ${by === "years" ? "year" : "quarter"}, longer history`, symbols: [r.symbol], name,
          y: `${name}, ${growing ? "% change on a year earlier" : "USD"}`, kind: growing ? "change" : "money", source: "The company's own reports to the SEC", at: [["Period ended", "date"], figure.points.map(([end]) => end)]});
      };
      const drawFigures = () => pick(part("fsLongPick"), "Figure", r.long[by].map(l => [l.name, l.name]), r.long[by].some(l => l.name === name) ? name : r.long[by][0].name, key => { name = key; drawLong(); });
      part("fsLong").hidden = false;
      drawFigures();
      pick(part("fsLongSpan"), "Period", [["years", "By year"], ["quarters", "By quarter"]].filter(o => r.long[o[0]].length), by, key => { by = key; drawFigures(); drawLong(); });
      pick(part("fsLongView"), "What to show", [[false, "Amounts"], [true, "Change on a year earlier"]], growing, key => { growing = key; drawLong(); });
      drawLong();
    }
  });
})();
