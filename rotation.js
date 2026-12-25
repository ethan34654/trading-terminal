// Sector rotation in the Market tab: which sectors gain or lose strength against the S&P 500. Its numbers come with those of
// market.js. Uses $, day, safe, signedPct, table and tone from index.html.
(() => {
  const GROUPS = {    // where on the chart: name, color, what it means
    leading: ["Leading", "var(--up)", "ahead and still gaining"], weakening: ["Weakening", "var(--act)", "ahead but losing ground"],
    lagging: ["Lagging", "var(--down)", "behind and still losing"], improving: ["Improving", "#338ced", "behind but gaining ground"]};
  const VIEWS = {quarter: ["3 months", "1 month"], year: ["1 year", "3 months"]};
  const SHORT = {"Communication Services": "Communication", "Consumer Cyclical": "Cyclical", "Consumer Defensive": "Defensive", "Financial Services": "Financials", "Basic Materials": "Materials"};
  const EDGE = {left: 46, right: 12, top: 12, bottom: 40}, FONT = 12;
  const section = document.createElement("section");
  section.id = "rotation";
  section.innerHTML = `
    <style>
      #rotationHead{justify-content:space-between}
      #rotationHead h2{margin:0}
      #rotation #rotationSays{max-width:none;color:var(--text)!important}
      #rotationMain{display:grid;grid-template-columns:minmax(0,1fr);gap:10px 24px}
      @media (min-width:1240px){#rotationMain{grid-template-columns:minmax(0,3fr) minmax(0,2fr)}}
      #rotationMain>div{min-width:0}
      #rotationChart{height:500px}
      #rotationChart svg{display:block;width:100%;height:100%;user-select:none;-webkit-user-select:none}
      #rotationChart text{font-size:${FONT}px;fill:var(--dim)}
      #rotationChart .corner{font-weight:600;paint-order:stroke;stroke:var(--panel);stroke-width:4px}
      #rotationChart .name{fill:var(--text);paint-order:stroke;stroke:var(--panel);stroke-width:3px}
      #rotationChart .sector{cursor:pointer;outline:none}
      #rotationChart .old{visibility:hidden}
      #rotationChart .tail{opacity:.6}
      #rotationChart .picked .old{visibility:visible}
      #rotationChart .hit{fill:none;stroke:transparent;stroke-width:16;stroke-linecap:round;stroke-linejoin:round;pointer-events:stroke}
      #rotationChart .picked .tail{opacity:1}
      #rotationChart .picked .dot{stroke:var(--text)}
      #rotationChart .picking .sector:not(.picked){opacity:.2}
      #rotationTable i{display:inline-block;width:10px;height:10px;margin-right:6px;border-radius:50%}
      #rotationTable td:not(:first-child){white-space:nowrap}
      #rotationTable .link{text-align:left}
      #rotationTable :is(th,td):last-child{text-align:right}
      @media (max-width:640px){#rotationChart{height:420px}#rotationTable :is(th,td):last-child{display:none}}
    </style>
    <div id="rotationHead" class="row"><h2>Sector rotation</h2>
      <div class="picks" role="group" aria-label="Length of time"><button type="button" data-view="quarter">Past 3 months</button><button type="button" data-view="year">Past year</button></div></div>
    <p id="rotationSays"></p>
    <div id="rotationMain">
      <div><div id="rotationChart"></div><div id="rotationDay" class="read"></div></div>
      <div><div class="hint">Points ahead of the S&amp;P 500 over each length of time</div><table id="rotationTable"></table></div>
    </div>
    <div id="rotationNote" class="note"></div>`;
  $("sectorBox").after(section);

  let found = null, view = "quarter";
  try { if (VIEWS[localStorage.getItem("rotationView")]) view = localStorage.getItem("rotationView"); } catch { /* starts with 3 months */ }
  const points = n => `${signedPct(n).replace("%", "")}`;    // percentage points
  const ends = row => [row.trail[0], row.trail.at(-1)];
  const list = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
  const svg = (tag, looks, text) => {
    const made = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(looks)) made.setAttribute(name, value);
    if (text) made.textContent = text;
    return made;
  };
  const hint = () => $("rotationDay").textContent = "Point at a sector to see its numbers. Click it to see its companies.";
  const describe = row => {
    const [first, now] = ends(row), [long, short] = VIEWS[view];
    return `${safe(row.name)}: ${GROUPS[now.group][0]}. ${points(now.ahead)} points against the S&amp;P 500 over ${long}, ${points(now.lately)} over ${short}. ` +
      `On ${day(first.date, {month: "short", day: "numeric"})} it was ${GROUPS[first.group][0].toLowerCase()}.`;
  };

  // ---------------------------------------------------------------- the chart
  // Round steps for about `count` lines between -most and most
  function steps(most, count) {
    const rough = 2 * most / count, size = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 5, 10].map(n => n * size).find(s => s >= rough);
    const lines = [];
    for (let i = -Math.floor(most / step); i * step <= most; i++) lines.push(i * step);
    return lines;
  }

  function drawChart(rows) {
    const box = $("rotationChart"), width = box.clientWidth, height = box.clientHeight;
    if (!width || !rows.length) return box.replaceChildren();
    const small = width < 560, all = rows.flatMap(r => r.trail);
    const reach = key => Math.max(0.01, ...all.map(p => Math.abs(p[key]))) * 1.12;
    const mostX = reach("ahead"), mostY = reach("lately");
    const x = v => EDGE.left + (v + mostX) / (2 * mostX) * (width - EDGE.left - EDGE.right);
    const y = v => EDGE.top + (mostY - v) / (2 * mostY) * (height - EDGE.top - EDGE.bottom);
    const left = EDGE.left, right = width - EDGE.right, top = EDGE.top, bottom = height - EDGE.bottom, [long, short] = VIEWS[view];
    const root = svg("svg", {role: "group", "aria-label": "Sectors by strength against the S&P 500. The table has the same numbers."});

    const corners = [];
    for (const [group, x1, y1, anchor] of [["improving", left, top, "start"], ["leading", right, top, "end"], ["lagging", left, bottom, "start"], ["weakening", right, bottom, "end"]]) {
      const [name, color] = GROUPS[group];
      corners.push(svg("text", {class: "corner", x: x1 + (anchor === "start" ? 8 : -8), y: y1 === top ? top + 18 : bottom - 10, "text-anchor": anchor, style: `fill:${color}`}, name));
      root.append(svg("rect", {x: Math.min(x1, x(0)), y: Math.min(y1, y(0)), width: Math.abs(x(0) - x1), height: Math.abs(y(0) - y1), style: `fill:${color}`, opacity: 0.06}));
    }
    const mark = v => `${v > 0 ? "+" : ""}${String(Number((v * 100).toFixed(1))).replace("-", "−")}`;
    for (const v of steps(mostX, small ? 5 : 9)) {
      root.append(svg("line", {x1: x(v), x2: x(v), y1: top, y2: bottom, style: `stroke:var(--${v ? "grid" : "edge"})`}));
      root.append(svg("text", {x: x(v), y: bottom + 16, "text-anchor": "middle"}, mark(v)));
    }
    for (const v of steps(mostY, 7)) {
      root.append(svg("line", {x1: left, x2: right, y1: y(v), y2: y(v), style: `stroke:var(--${v ? "grid" : "edge"})`}));
      root.append(svg("text", {x: left - 6, y: y(v) + 4, "text-anchor": "end"}, mark(v)));
    }
    root.append(svg("rect", {x: left, y: top, width: right - left, height: bottom - top, style: "fill:none;stroke:var(--line)"}));
    root.append(svg("text", {x: (left + right) / 2, y: height - 6, "text-anchor": "middle"}, `Points ahead of the S&P 500, past ${long}`));
    root.append(svg("text", {transform: `translate(11 ${(top + bottom) / 2}) rotate(-90)`, "text-anchor": "middle"}, `Points ahead, past ${short}`));

    root.append(...corners);

    // Each name goes where it covers the fewest dots and other names
    const dots = rows.map(r => ({x: x(ends(r)[1].ahead), y: y(ends(r)[1].lately)})), taken = dots.map(d => [d.x - 7, d.y - 7, d.x + 7, d.y + 7]);
    const measure = document.createElement("canvas").getContext("2d");
    measure.font = `${FONT}px ${getComputedStyle(document.body).fontFamily}`;
    const covered = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
    rows.forEach((row, i) => {
      const {x: cx, y: cy} = dots[i], name = small ? SHORT[row.name] || row.name : row.name, wide = measure.measureText(name).width, color = GROUPS[ends(row)[1].group][1];
      const places = [[cx + 10, cy + 4], [cx - 10 - wide, cy + 4], [cx - wide / 2, cy - 11], [cx - wide / 2, cy + 20], [cx + 8, cy - 9], [cx + 8, cy + 17], [cx - 8 - wide, cy - 9], [cx - 8 - wide, cy + 17]]
        .map(([tx, ty], order) => {
          const area = [tx - 2, ty - 11, tx + wide + 2, ty + 3];
          const outside = area[0] < left || area[2] > right || area[1] < top || area[3] > bottom;
          return {tx, ty, area, cost: taken.reduce((sum, t, j) => sum + (j === i ? 0 : covered(area, t)), 0) + (outside ? 1e6 : 0) + order};
        });
      const best = places.reduce((a, b) => b.cost < a.cost ? b : a);
      taken.push(best.area);
      const path = row.trail.map(p => `${x(p.ahead).toFixed(1)},${y(p.lately).toFixed(1)}`);
      const group = svg("g", {class: "sector", tabindex: 0, role: "button", "aria-label": `${row.name}, ${GROUPS[ends(row)[1].group][0]}. Show its companies`});
      const tail = (points, looks) => svg("polyline", {class: looks, points: points.join(" "), style: `fill:none;stroke:${color};stroke-width:2;stroke-linejoin:round;stroke-linecap:round`});
      // The last week always shows, and the weeks before it only for the sector you point at. Eleven whole trails would be a tangle
      group.append(tail(path.slice(0, -1), "tail old"), tail(path.slice(-2), "tail"),
        ...row.trail.slice(0, -1).map((p, n) => svg("circle", {class: n === row.trail.length - 2 ? "tail" : "tail old", cx: x(p.ahead), cy: y(p.lately), r: 2.5, style: `fill:${color}`})),
        svg("polyline", {class: "hit", points: `${path.slice(-2).join(" ")} ${cx + 0.1},${cy}`}),
        svg("circle", {class: "dot", cx, cy, r: 6, style: `fill:${color}`, stroke: "var(--panel)", "stroke-width": 2}),
        svg("text", {class: "name", x: best.tx, y: best.ty}, name));
      group.row = row;
      root.append(group);
    });
    box.replaceChildren(root);
    graphs.add(box, () => ({title: `Sector rotation, past ${long}`, y: `Points ahead of the S&P 500, past ${short}`, x: `Points ahead of the S&P 500, past ${long}`, about: [["Each row", "A sector at the end of a week. The latest one is where its dot is"], ["Measured by", "The SPDR fund of each sector, without dividends"]], chart: "scatter", plot: [1], source: "Yahoo Finance",
      columns: [[`Points ahead, past ${long}`, "number"], [`Points ahead, past ${short}`, "number"], ["Sector", "text"], ["Date", "date"], ["Group", "text"]], rows: () => rows.flatMap(r => r.trail.toReversed().map(t => [t.ahead * 100, t.lately * 100, r.name, t.date, GROUPS[t.group][0]]))}));
    picked = null;
    hint();
  }
  let picked = null;
  function pick(sector) {
    const root = $("rotationChart").firstChild;
    if (!root || sector === picked) return;
    picked = sector;
    root.classList.toggle("picking", !!sector);
    for (const g of root.querySelectorAll(".sector")) g.classList.toggle("picked", g === sector);
    if (sector) $("rotationDay").innerHTML = describe(sector.row); else hint();
  }
  const open = sector => {
    $("mapSector").value = sector.row.name;
    $("mapSector").dispatchEvent(new Event("change"));
    bringUp($("mapBox"), {behavior: "smooth"});
  };
  const chart = $("rotationChart"), at = e => e.target.closest?.(".sector") || null;
  chart.addEventListener("pointermove", e => pick(at(e)));    // after look.js, which notes what the line below says before that
  chart.addEventListener("pointerleave", () => pick(null));
  chart.addEventListener("focusin", e => pick(at(e)));
  chart.addEventListener("focusout", () => pick(null));
  chart.onclick = e => { if (at(e)) open(at(e)); };
  chart.onkeydown = e => {
    if (!at(e) || !["Enter", " "].includes(e.key)) return;
    e.preventDefault();
    open(at(e));
  };

  // ---------------------------------------------------------------- everything else
  function draw() {
    for (const b of section.querySelectorAll("[data-view]")) b.setAttribute("aria-pressed", b.dataset.view === view);
    const rows = found?.[view] || [], [long, short] = VIEWS[view];
    $("rotationMain").style.display = rows.length ? "" : "none";
    if (!rows.length) {
      $("rotationSays").textContent = "This needs the prices of the S&P 500 and the sector funds, which Yahoo didn't give right now.";
      return;
    }
    const start = day(rows[0].trail[0].date, {month: "long", day: "numeric"});
    const moved = group => rows.filter(r => ends(r)[1].group === group && ends(r)[0].group !== group).map(r => r.name);
    const news = Object.entries(GROUPS).map(([group, [name]]) => [name.toLowerCase(), moved(group)]).filter(([, names]) => names.length).map(([name, names]) => `${list(names)} ${names.length > 1 ? "are" : "is"} now ${name}`);
    $("rotationSays").textContent = news.length ? `Since ${start}: ${news.join("; ")}.` : `No sector has changed places since ${start}.`;
    drawChart(rows);
    table($("rotationTable"), ["Sector", "Now", long, short, `On ${day(rows[0].trail[0].date, {month: "short", day: "numeric"})}`], rows.map(r => {
      const [first, now] = ends(r), [name, color] = GROUPS[now.group];
      return `<tr><td><button class="link" data-sector="${safe(r.name)}" title="Show its companies">${safe(r.name)}</button></td><td><i style="background:${color}"></i>${name}</td>
        <td class="${tone(now.ahead)}">${points(now.ahead)}</td><td class="${tone(now.lately)}">${points(now.lately)}</td><td class="quiet">${GROUPS[first.group][0]}</td></tr>`;
    }));
    $("rotationNote").innerHTML = `<p>A point is one percentage point of price change more than the S&amp;P 500. Further right means a sector did better over the past ${long}. Further up means it did better over the past ${short}, so it is gaining strength.</p>
      <p>${Object.values(GROUPS).map(([name, , means]) => `<b>${name}</b> is ${means}`).join(", ")}. The line behind each dot shows its last week. Point at a dot to see its past 6 weeks. Sectors often move clockwise through the four parts, but not always, and the chart says nothing certain about what comes next.</p>
      <p>Each sector is measured by its SPDR fund. Dividends don't count.</p>`;
  }
  section.querySelector(".picks").onclick = e => {
    if (!e.target.dataset.view) return;
    view = e.target.dataset.view;
    try { localStorage.setItem("rotationView", view); } catch { /* lasts until the page is closed */ }
    draw();
  };
  document.addEventListener("marketdata", e => {
    if (JSON.stringify(e.detail.rotation) === JSON.stringify(found) && found) return;    // redrawing would lose the focused dot
    found = e.detail.rotation;
    draw();
  });
  let width = 0;
  new ResizeObserver(([box]) => {
    if (Math.abs(box.contentRect.width - width) < 1) return;
    width = box.contentRect.width;
    if (found) drawChart(found[view]);
  }).observe(chart);
})();
