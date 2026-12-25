// How the stock on the chart did in each month of the year, and how many years are behind that. Uses $, api, table, change,
// current and more from index.html. Nothing is downloaded until the section is on screen.
(() => {
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const section = document.createElement("section");
  section.id = "sea";
  section.innerHTML = `
    <style>
      #sea [hidden]{display:none}
      #seaPlot svg{display:block;width:100%;touch-action:pan-y}
      #seaPlot text{fill:var(--dim);font-size:12px}
      #seaPlot text.few{fill:var(--act)}
      #seaMsg{color:var(--act)}
      #seaYears td:not(:first-child),#seaYears th:not(:first-child){padding-inline:4px}
      #seaTable{min-width:560px}
      #seaYears{min-width:680px;font-size:13px}
    </style>
    <h2>Seasonality</h2>
    <form class="row"><label>Years<select id="seaCount"><option value="5">Past 5</option><option value="10">Past 10</option><option value="20" selected>Past 20</option><option value="40">All (up to 40)</option></select></label></form>
    <div id="seaMsg" role="status" class="hint">Open a stock above to see how it usually did in each month of the year.</div>
    <div id="seaBody" hidden>
      <p id="seaSays"></p>
      <div id="seaPlot"></div>
      <div id="seaRead" class="read"></div>
      <div class="key"><span><i class="block" style="background:var(--up)"></i>Middle result, a gain</span><span><i class="block" style="background:var(--down)"></i>Middle result, a loss</span><span><i style="width:3px;height:14px;background:var(--text)"></i>Middle half of the years</span><span id="seaFewKey"><svg width="14" height="12" aria-hidden="true"><rect width="14" height="12" fill="url(#seaUpFew)"/></svg>Fewer than 10 years, so weak evidence</span></div>
      <details><summary>The numbers of each month</summary><div class="scroll" tabindex="0" role="region" aria-label="The numbers of each month"><table id="seaTable"></table></div></details>
      <details style="margin-top:8px"><summary>Every year</summary><div class="scroll" tabindex="0" role="region" aria-label="Every month of every year"><table id="seaYears"></table></div></details>
      <div class="note"><p>A bar is the median: the stock did better in half of the years and worse in the other half. One extreme year can't move it much, unlike an average. Below each month is how many of its years ended higher.</p>
        <p>The check for luck compares the months within each year (Friedman's test). Most stocks also rise more often than they fall in any month, because stocks rose over time, so a green month alone is no pattern. Even a real one can disappear once people know about it.</p>
        <p>Returns include dividends, go up to the last finished month and are in the stock's own currency. Prices come from Yahoo.</p></div>
    </div>`;
  const place = () => $("cmp").after(section);
  place();
  addEventListener("DOMContentLoaded", place);    // after compare_chart.js has moved its own

  const short = i => MONTHS[i].slice(0, 3);
  let drawn = null;

  function plot() {
    const box = $("seaPlot"), wide = box.clientWidth;
    if (!drawn || !wide) return;
    const left = 44, right = 4, top = 10, slot = (wide - left - right) / 12, narrow = slot < 40;    // on a phone the years have their own row
    const tall = narrow ? 316 : 300, bottom = narrow ? 62 : 46, names = tall - bottom + 22, {months, few} = drawn;
    const some = months.filter(m => m.years);
    const values = some.flatMap(m => m.years >= 4 ? [m.low, m.high, m.median] : [m.median]).concat(0);
    const least = Math.min(...values), most = Math.max(...values), room = (most - least) * 0.06 || 0.01;
    const low = least < 0 ? least - room : 0, high = most > 0 ? most + room : 0;
    const y = v => top + (high - v) / (high - low) * (tall - top - bottom), bar = Math.min(slot - 4, 44);
    const step = [0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2].find(s => (high - low) / s < 7) || 5;
    const ticks = [];
    for (let v = Math.ceil(low / step); v * step <= high; v++) ticks.push(v * step);
    const hatch = (id, color) => `<pattern id="${id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="var(--${color})" opacity=".18"/><rect width="2" height="6" fill="var(--${color})"/></pattern>`;
    box.innerHTML = `<svg viewBox="0 0 ${wide} ${tall}" role="img" aria-label="Median return of ${safe(drawn.symbol)} in each month. The numbers are in the table below.">
      <defs>${hatch("seaUpFew", "up")}${hatch("seaDownFew", "down")}</defs>
      ${plotBox(left, top, wide - right, tall - bottom, months.map((_, i) => left + slot * i))}
      ${ticks.map(v => `<line x1="${left}" x2="${wide - right}" y1="${y(v)}" y2="${y(v)}" stroke="var(--${Math.abs(v) < 1e-9 ? "edge" : "grid"})"/><text x="${left - 6}" y="${y(v) + 4}" text-anchor="end">${pct(v, step < 0.01 ? 1 : 0)}</text>`).join("")}
      ${months.map((m, i) => {
        const x = left + slot * (i + 0.5), weak = m.years < few;
        if (!m.years) return `<text x="${x}" y="${names}" text-anchor="middle">${short(i).slice(0, slot < 28 ? 1 : 3)}</text>`;
        const color = m.median >= 0 ? "up" : "down", from = Math.min(y(0), y(m.median));
        return `<rect x="${x - bar / 2}" width="${bar}" y="${from}" height="${Math.max(1, Math.abs(y(m.median) - y(0)))}" rx="2" fill="${weak ? `url(#sea${color === "up" ? "Up" : "Down"}Few)` : `var(--${color})`}"/>` +
          (m.years >= 4 ? `<line x1="${x}" x2="${x}" y1="${y(m.high)}" y2="${y(m.low)}" stroke="var(--panel)" stroke-width="5"/><line x1="${x}" x2="${x}" y1="${y(m.high)}" y2="${y(m.low)}" stroke="var(--text)" stroke-width="2"/>` : "") +
          `<text x="${x}" y="${names}" text-anchor="middle">${short(i).slice(0, slot < 28 ? 1 : 3)}</text><text x="${x}" y="${names + 18}" text-anchor="middle" ${weak ? 'class="few"' : ""}>${m.up}${narrow ? "" : ` of ${m.years}`}</text>` +
          (narrow ? `<text x="${x}" y="${names + 34}" text-anchor="middle" ${weak ? 'class="few"' : ""}>${m.years}</text>` : "");
      }).join("")}
      <text x="0" y="${names + 18}">Up</text>${narrow ? `<text x="0" y="${names + 34}">Years</text>` : ""}</svg>`;
    graphs.add(box, () => ({title: `${drawn.symbol} by month of the year`, symbols: [drawn.symbol], y: "Middle result of the month, %", x: "Month", about: [["What a bar is", "The median change of the price in that month, over the years counted"]], chart: "column", plot: [1], source: "Yahoo Finance",
      columns: [["Month", "text"], ["Middle result", "change"], ["Average", "change"], ["Low end of the middle half", "change"], ["High end of the middle half", "change"], ["Years counted", "number"], ["Years it ended higher", "number"], ["Best", "change"], ["Best year", "text"], ["Worst", "change"], ["Worst year", "text"]],
      rows: () => drawn.months.map((m, i) => !m.years ? [MONTHS[i], null, null, null, null, 0] : [MONTHS[i], m.median, m.average, m.years >= 4 ? m.low : null, m.years >= 4 ? m.high : null, m.years, m.up, m.best.move, String(m.best.year), m.worst.move, String(m.worst.year)])}));
    const svg = box.firstChild, idle = "Point at a month for its numbers.";
    $("seaRead").textContent = idle;
    svg.onpointermove = svg.onpointerdown = e => {
      const i = Math.floor((e.clientX - svg.getBoundingClientRect().left - left) / slot), m = months[i];
      $("seaRead").innerHTML = !m?.years ? idle : `${MONTHS[i]}: middle result ${change(m.median)}, average ${change(m.average)}, higher in ${m.up} of ${m.years} years` +
        (m.years >= 4 ? `, and half of the years between ${signedPct(m.low)} and ${signedPct(m.high)}` : "");
    };
    svg.onpointerleave = () => $("seaRead").textContent = idle;
  }
  let width = 0;
  new ResizeObserver(() => {
    if ($("seaPlot").clientWidth === width) return;
    width = $("seaPlot").clientWidth;
    plot();
  }).observe($("seaPlot"));

  function says(r) {
    const some = r.months.map((m, i) => ({...m, i})).filter(m => m.years).sort((a, b) => b.median - a.median), [best, worst] = [some[0], some.at(-1)];
    const fewest = Math.min(...some.map(m => m.years)), most = Math.max(...some.map(m => m.years)), often = Math.round(r.luck * 100);
    const span = fewest === most ? `${most} ${most === 1 ? "year" : "years"}` : `${fewest} to ${most} years`;
    const evidence = fewest < r.few ? `<b>That is too few to call it a pattern.</b>`
      : r.luck === null ? "" : r.luck < 0.05 ? `The months differ more than luck usually explains: for a stock without any pattern, about ${often < 1 ? "1 in 100 or fewer" : `${often} in 100`} would look like this. That doesn't mean it will go on.`
      : `<b>This could well be luck:</b> of 100 stocks without any pattern, about ${often} would have months that differ this much.`;
    return `With ${span} behind each month, ${safe(r.symbol)} usually did best in ${MONTHS[best.i]} (${change(best.median)}) and worst in ${MONTHS[worst.i]} (${change(worst.median)}). ${evidence}` +
      (r.running ? ` ${MONTHS[r.running.month - 1]} so far, up to ${day(r.running.day)}: ${change(r.running.move)}.` : "");
  }

  function draw(r) {
    drawn = r;
    $("seaBody").hidden = false;    // first, because the chart needs its width
    $("seaSays").innerHTML = says(r);
    $("seaFewKey").hidden = !r.months.some(m => m.years && m.years < r.few);
    plot();
    table($("seaTable"), ["Month", "Years", "Ended higher", "Middle result", "Average", "Best", "Worst"], r.months.map((m, i) => !m.years ? `<tr><td>${MONTHS[i]}</td><td>0</td><td colspan="5"></td></tr>`
      : `<tr><td>${MONTHS[i]}</td><td>${m.years}</td><td>${pct(m.up / m.years, 0)}</td><td>${change(m.median)}</td><td>${change(m.average)}</td><td>${change(m.best.move)} in ${m.best.year}</td><td>${change(m.worst.move)} in ${m.worst.year}</td></tr>`));
    table($("seaYears"), ["Year", ...MONTHS.map((_, i) => short(i))], r.years.map(y => `<tr><td>${y.year}</td>${y.moves.map(v => `<td>${v === null ? "" : change(v)}</td>`).join("")}</tr>`));
  }

  let seen = false, shownFor = "", latest = 0;    // latest: so an older, slower reply can't replace a newer one
  async function load() {
    if (!current || !seen) return;
    const want = `${current} ${$("seaCount").value}`;
    if (want === shownFor) return;
    const id = ++latest;
    if (drawn?.symbol !== current) $("seaBody").hidden = true;    // one stock's months shouldn't stay under another's chart
    $("seaMsg").classList.remove("hint");
    $("seaMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/seasonality/${encodeURIComponent(current)}?years=${$("seaCount").value}`);
      if (id !== latest) return;
      shownFor = want;
      $("seaMsg").textContent = "";
      draw(r);
    } catch (e) {
      if (id === latest) $("seaMsg").textContent = `Couldn't show the months: ${e.message}`;
    }
  }
  keepFresh($("seaBody"), 180, async () => {
    if (drawn?.symbol !== current) return;
    const id = latest, r = await api(`/api/seasonality/${encodeURIComponent(current)}?years=${$("seaCount").value}`);
    return id === latest && (() => draw(r));
  });
  setup.boxes("seaCount");
  $("seaCount").onchange = load;
  new IntersectionObserver(([e]) => {
    seen = e.isIntersecting;
    load();
  }).observe($("seaMsg").previousElementSibling);
  // The chart writes its price here whenever it loads or refreshes
  new MutationObserver(load).observe($("quote"), {childList: true});
})();
