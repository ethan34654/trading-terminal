// Options tab: the volatility surface explorer. Uses $, api, money and addClear from index.html, and the .opt looks from options.js.
(() => {
  const FIRST = "#3987e5", SECOND = "#d95926", THIRD = "#199e70";    // checked for color blindness on this background
  const RAMP = ["#1c3f69", "#1b64be", "#338ced", "#84b9f3", "#dcebfd"].map(h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)));    // low to high
  const TALL = 480, NEAR_PX = 40;
  const style = document.createElement("style");
  style.textContent = `
    .vs .key i.dot{width:8px;height:8px;border-radius:50%}
    .vs .key i.band{height:10px;opacity:.35}
    .vs .pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:0 32px}
    .vs .pair>div{min-width:0}
    .vs h3+p{margin-top:0}
    #vsCanvas{display:block;width:100%;height:${TALL}px;cursor:grab;touch-action:pan-y}
    #vsCanvas:active{cursor:grabbing}
    #vsCanvas:focus-visible{outline:2px solid var(--act);outline-offset:-2px}
    #vsHeat{max-height:none}
    #vsHeat table{min-width:760px;border-collapse:separate;border-spacing:2px}
    #vsHeat td,#vsHeat th{border:0;padding:6px 4px;text-align:center;box-shadow:none}
    #vsHeat th:first-child{text-align:left;white-space:nowrap}
    #vsHeat .here{color:var(--act)}
    #vsScale{display:flex;align-items:center;gap:8px;color:var(--dim);font-size:13px;margin:8px 0}
    #vsScale i{width:160px;height:10px;border-radius:2px}
    #vsNumbers{min-width:680px}`;
  document.head.append(style);

  const section = document.createElement("section");
  section.className = "opt vs";
  section.innerHTML = `
    <h2>Volatility surface explorer</h2>
    <p>Implied volatility is how much movement the price of an option expects. <span class="note">It differs from strike to strike and from date to date, and this shows the whole picture for one stock.</span></p>
    <form id="vsForm" class="row">
      <label>Company or ticker<input id="vsSymbol" data-for="options" data-ticker required></label>
      <button>Show surface</button>
    </form>
    <div id="vsMsg" class="msg" role="status"></div>
    <div id="vsOut" hidden>
      <p id="vsHead"></p>
      <div class="facts" id="vsFacts"></div>
      <h3>The surface</h3>
      <div class="row"><label>Show as<select id="vsView"><option value="3d">3D surface</option><option value="heat">Heat map with numbers</option></select></label></div>
      <div id="vsScale"></div>
      <div>
      <div id="vs3d">
        <canvas id="vsCanvas" tabindex="0" role="img" aria-label="Implied volatility by strike and expiration date in 3D. The heat map has the same numbers as a table."></canvas>
        <div class="read" id="vsRead"></div>
      </div>
      <div id="vsHeat" class="scroll" tabindex="0" role="region" aria-label="Implied volatility by strike and expiration date" hidden></div>
      </div>
      <h3>Volatility smile</h3>
      <p class="dim">Each dot is a real option: puts below today's price, calls above it.</p>
      <div class="row">
        <label>Expires on<select id="vsOne"></select></label>
        <label>Compare with<select id="vsTwo"></select></label>
      </div>
      <div class="key" id="vsSmileKey"></div>
      <div id="vsSmile"></div><div class="read"></div>
      <div class="pair">
        <div>
          <h3>Term structure</h3>
          <p class="dim">Implied volatility at today's price, for each expiration date.</p>
          <div id="vsTerm"></div><div class="read"></div>
        </div>
        <div>
          <h3>Volatility skew</h3>
          <p class="dim">Calls minus puts, equally far from today's price. Red means that protection against a fall costs more.</p>
          <div id="vsSkew"></div><div class="read"></div>
        </div>
      </div>
      <h3>Historical and implied volatility</h3>
      <div id="vsPast" class="pair">
        <div>
          <p class="dim">How much the stock moved in each 21 trading days of the past year, and what its options expect for the next month.</p>
          <div class="key"><span><i style="background:${FIRST}"></i>Real, past 21 days</span><span><i style="background:${SECOND}"></i>Implied now, next 30 days</span></div>
          <div id="vsReal"></div><div class="read"></div>
        </div>
        <div>
          <p class="dim">Is implied volatility high for its length? The band holds 8 of 10 periods of that length in the past 3 years.</p>
          <div class="key"><span><i class="band" style="background:${FIRST}"></i>Usual range</span><span><i style="background:${FIRST}"></i>Middle</span><span><i style="background:${THIRD}"></i>Real, latest</span><span><i style="background:${SECOND}"></i>Implied now</span></div>
          <div id="vsCone"></div><div class="read"></div>
        </div>
      </div>
      <p id="vsNoPast" hidden>There aren't enough past prices to compare with.</p>
      <details><summary>The numbers for each date</summary><div class="scroll" tabindex="0" role="region" aria-label="Volatility for each expiration date"><table id="vsNumbers"></table></div></details>
      <p class="note dim" id="vsNote"></p>
    </div>`;
  $("panel-options").append(section);

  const shortDay = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "2-digit"});
  const moment = iso => new Date(iso).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  const points = n => n == null ? "n/a" : `${n < 0 ? "−" : "+"}${Math.abs(n * 100).toFixed(1)}`;
  const days = n => { const d = Math.ceil(n); return `${d} ${d === 1 ? "day" : "days"}`; };
  const place = p => Math.abs(p - 1) < 1e-6 ? "Today" : `${p > 1 ? "+" : "−"}${+Math.abs((p - 1) * 100).toFixed(1)}%`;
  const fact = (name, value, text) => `<div><span>${name}</span><b>${value}</b><span>${text}</span></div>`;
  let data = null, asked = 0;

  function ticks(low, high, wanted = 5) {
    const raw = (high - low) / wanted || 1, size = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * size).find(s => s >= raw * 0.999);
    const from = Math.ceil(low / step - 1e-9);
    return Array.from({length: Math.floor(high / step + 1e-9) - from + 1}, (_, i) => (from + i) * step);
  }

  // Colors of the surface
  const range = () => {
    const all = data.surface.flat().filter(v => v != null).sort((a, b) => a - b);
    return [all[0], Math.max(all.at(-1), all[0] + 0.001)];
  };
  function shade(v, [low, high]) {
    const t = Math.min(1, Math.max(0, (v - low) / (high - low))) * (RAMP.length - 1), i = Math.min(RAMP.length - 2, Math.floor(t));
    return RAMP[i].map((c, n) => Math.round(c + (RAMP[i + 1][n] - c) * (t - i)));
  }
  const rgb = c => `rgb(${c.join()})`;

  // ---------------------------------------------------------------- flat charts
  /* series: [{color, name, points: [[x, y], ...], dots}], band: [[x, low, high], ...], bars: true draws the first series as bars from zero.
     x can be stretched with scale, a function such as Math.sqrt, so that near dates don't pile up. read(x, [y of each series]) gives the text. */
  function plot(box, series, {label, height = 260, scale = v => v, xTicks, xText, yText = v => `${Math.round(v * 1000) / 10}%`, band = [], bars = false, marks = [], read, idle = "", about}) {    // about: what it shows, for graphs.add
    graphs.add(box, () => ({symbols: [data.symbol], source: "Worked out by this app from the option prices of Yahoo Finance", ...about, about: [["Option prices of", moment(data.at)], ["Stock price", money(data.stock)], ...(about.about || [])]}));
    const reader = box.nextElementSibling, W = Math.max(280, box.clientWidth), LEFT = 52, RIGHT = 16, TOP = 24, BOTTOM = 26;
    const every = series.flatMap(s => s.points), xs = [...every.map(p => p[0]), ...band.map(b => b[0])].map(scale), ys = [...every.map(p => p[1]), ...band.flatMap(b => b.slice(1)), ...(bars ? [0] : [])];
    let low = Math.min(...ys), high = Math.max(...ys), x0 = Math.min(...xs), x1 = Math.max(...xs);
    const room = Math.max((high - low) * 0.08, 0.005);
    low = bars ? low - (low < 0 ? room : 0) : Math.max(0, low - room);
    high += bars && high <= 0 ? 0 : room;
    const side = (x1 - x0 || 1) * (bars ? 0.5 / Math.max(1, series[0].points.length - 1) : 0);
    x0 -= side; x1 += side || (x1 === x0 ? 1 : 0);
    const x = v => LEFT + (scale(v) - x0) / (x1 - x0) * (W - LEFT - RIGHT), y = v => height - BOTTOM - (v - low) / (high - low) * (height - TOP - BOTTOM);
    const path = list => list.map(([a, b], i) => `${i ? "L" : "M"}${x(a).toFixed(1)},${y(b).toFixed(1)}`).join("");
    let last = -Infinity;    // labels that would touch the one before are skipped
    const across = xTicks.filter(v => x(v) >= LEFT - 1 && x(v) <= W - RIGHT + 1 && (x(v) - last >= 58 ? (last = x(v), true) : false));
    const wide = bars ? Math.min(24, (W - LEFT - RIGHT) / series[0].points.length - 2) : 0;
    const bar = ([a, v]) => {    // rounded where it ends, straight on the zero line
      const h = Math.abs(y(v) - y(0)), r = Math.min(4, h, wide / 2), s = v < 0 ? 1 : -1, l = x(a) - wide / 2;
      return `<path fill="var(--${v < 0 ? "down" : "up"})" d="M${l},${y(0)}v${s * (h - r)}q0,${s * r} ${r},${s * r}h${wide - 2 * r}q${r},0 ${r},${-s * r}v${-s * (h - r)}Z"/>`;
    };
    box.innerHTML = `<svg width="${W}" height="${height}" role="img" aria-label="${label}">
      ${ticks(low, high).map(v => `<line class="grid" x1="${LEFT}" x2="${W - RIGHT}" y1="${y(v)}" y2="${y(v)}"/><text x="${LEFT - 8}" y="${y(v) + 4}" text-anchor="end">${yText(v)}</text>`).join("")}
      ${plotBox(LEFT, TOP, W - RIGHT, height - BOTTOM, across.map(x))}
      ${across.map(v => `<text x="${Math.min(x(v), W - 24)}" y="${height - 6}" text-anchor="middle">${xText(v)}</text>`).join("")}
      ${band.length ? `<path d="${path(band.map(b => [b[0], b[2]]))}${path([...band].reverse().map(b => [b[0], b[1]])).replace("M", "L")}Z" fill="${FIRST}" opacity=".2"/>` : ""}
      ${marks.map(m => { const end = x(m.x) > W * 0.6; return `<line class="now" x1="${x(m.x)}" x2="${x(m.x)}" y1="${TOP - 8}" y2="${height - BOTTOM}"/><text x="${x(m.x) + (end ? -6 : 6)}" y="${TOP - 10}" text-anchor="${end ? "end" : "start"}">${m.label}</text>`; }).join("")}
      ${bars ? `${series[0].points.map(bar).join("")}<line x1="${LEFT}" x2="${W - RIGHT}" y1="${y(0)}" y2="${y(0)}" stroke="var(--dim)"/>` : [...series].reverse().map(s =>
        `<path d="${path(s.points)}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round"/>` + (s.dots ? s.points.map(([a, b]) => `<circle cx="${x(a)}" cy="${y(b)}" r="${s.points.length > 60 ? 2.5 : 4}" fill="${s.color}" stroke="var(--panel)"/>`).join("") : "")).join("")}
      <line class="cross" y1="${TOP}" y2="${height - BOTTOM}" stroke="var(--text)" visibility="hidden"/>
      <rect x="${LEFT}" y="0" width="${W - LEFT - RIGHT}" height="${height}" fill="transparent"/></svg>`;
    reader.textContent = idle;
    const picture = box.firstChild, cross = picture.querySelector(".cross");
    const places = [...new Set(series[0].points.map(p => p[0]))];
    picture.onpointermove = e => {
      const at = e.clientX - picture.getBoundingClientRect().left, closest = list => list.reduce((a, b) => Math.abs(x(b) - at) < Math.abs(x(a) - at) ? b : a);
      const v = closest(places);
      cross.setAttribute("x1", x(v));
      cross.setAttribute("x2", x(v));
      cross.setAttribute("visibility", "visible");
      reader.textContent = read(v, series.map(s => s.points.reduce((a, b) => Math.abs(b[0] - v) < Math.abs(a[0] - v) ? b : a)));
    };
    picture.onpointerleave = () => {
      cross.setAttribute("visibility", "hidden");
      reader.textContent = idle;
    };
  }

  // ---------------------------------------------------------------- 3D surface
  let turn = -0.7, tilt = 0.5, spot = null, corners = [];

  function draw3d() {
    const canvas = $("vsCanvas"), W = canvas.clientWidth, sharp = devicePixelRatio || 1;
    if (!W) return;
    const HEIGHT = Math.min(TALL, Math.round(W * 0.85));    // no empty space around it on a phone
    canvas.style.height = `${HEIGHT}px`;
    canvas.width = W * sharp;
    canvas.height = HEIGHT * sharp;
    const c = canvas.getContext("2d"), {places, surface, smiles} = data, colors = range(), css = getComputedStyle(document.documentElement);
    c.scale(sharp, sharp);
    c.font = `12px ${getComputedStyle(document.body).fontFamily}`;
    const steps = ticks(...colors, 4), low = Math.min(colors[0], steps[0]), high = colors[1];
    const roots = smiles.map(s => Math.sqrt(s.days)), first = roots[0], length = roots.at(-1) - first || 1;
    const X = p => (p - 1) / (places.at(-1) - 1), Y = i => (roots[i] - first) / length * 2 - 1, Z = v => (v - low) / (high - low) * 1.1 - 0.55;
    // On a narrow screen the box is smaller, but its height isn't squeezed as much
    const size = Math.min(W / 4.2, HEIGHT / 2.8), [sinA, cosA, sinB, cosB] = [Math.sin(turn), Math.cos(turn), Math.sin(tilt), Math.cos(tilt)];
    const at = (x, y, z) => { const a = x * cosA - y * sinA, b = x * sinA + y * cosA; return [W / 2 + a * size, HEIGHT / 2 + 4 - (b * sinB + z * cosB) * size, b * cosB - z * sinB]; };
    const line = (a, b, color) => { c.strokeStyle = color; c.beginPath(); c.moveTo(a[0], a[1]); c.lineTo(b[0], b[1]); c.stroke(); };
    const grid = css.getPropertyValue("--line").trim(), dim = css.getPropertyValue("--dim").trim(), bottom = -0.55;

    // The walls at the back, the floor, and their labels at the front
    const backX = at(1, 0, 0)[2] > at(-1, 0, 0)[2] ? 1 : -1, backY = at(0, 1, 0)[2] > at(0, -1, 0)[2] ? 1 : -1;
    const strikes = places.filter((_, i) => i % 4 === 0);
    for (const p of strikes) { line(at(X(p), -1, bottom), at(X(p), 1, bottom), grid); line(at(X(p), backY, bottom), at(X(p), backY, 0.55), grid); }
    smiles.forEach((_, i) => { line(at(-1, Y(i), bottom), at(1, Y(i), bottom), grid); line(at(backX, Y(i), bottom), at(backX, Y(i), 0.55), grid); });
    for (const v of steps) { line(at(-1, backY, Z(v)), at(1, backY, Z(v)), grid); line(at(backX, -1, Z(v)), at(backX, 1, Z(v)), grid); }
    c.fillStyle = dim;
    const write = (text, [x, y], out) => { c.textAlign = Math.abs(out) < 6 ? "center" : out > 0 ? "left" : "right"; c.fillText(text, x, y + 4); };
    let last = null;    // a label that would touch the one before is skipped
    const touches = (text, [x, y]) => last && Math.abs(x - last[0]) < c.measureText(text).width + 8 && Math.abs(y - last[1]) < 14;
    for (const p of strikes) {
      const s = at(X(p), -backY * 1.13, bottom);
      if (touches(place(p), s)) continue;
      last = s;
      write(place(p), s, s[0] - at(X(p), 0, bottom)[0]);
    }
    last = null;
    smiles.forEach((s, i) => {
      const here = at(-backX * 1.1, Y(i), bottom), text = W < 500 ? `${Math.ceil(s.days)}d` : shortDay(s.expiry);
      if (touches(text, here)) return;
      last = here;
      write(text, here, here[0] - at(0, Y(i), bottom)[0]);
    });
    // The height is written on the outer edge of a back wall
    const edge = [[backX, -backY], [-backX, backY]].map(([x, y]) => [x, y, at(x, y, 0)[0]]).sort((a, b) => a[2] - b[2])[0];
    for (const v of steps) { const s = at(edge[0], edge[1], Z(v)); write(pct(v, 0), [s[0] - 8, s[1]], -9); }

    const spots = surface.map((row, i) => row.map((v, j) => v == null ? null : at(X(places[j]), Y(i), Z(v))));
    corners = spots.flatMap((row, i) => row.map((s, j) => s && {x: s[0], y: s[1], deep: s[2], i, j})).filter(Boolean);
    const tiles = [];
    for (let i = 0; i + 1 < spots.length; i++) for (let j = 0; j + 1 < places.length; j++) {
      const ring = [[i, j], [i, j + 1], [i + 1, j + 1], [i + 1, j]].filter(([a, b]) => spots[a][b]);    // three corners still make a tile, for a clean edge
      if (ring.length < 3) continue;
      const mean = f => ring.reduce((sum, k) => sum + f(k), 0) / ring.length;
      tiles.push({ring: ring.map(([a, b]) => spots[a][b]), deep: mean(([a, b]) => spots[a][b][2]), color: shade(mean(([a, b]) => surface[a][b]), colors)});
    }
    tiles.sort((a, b) => b.deep - a.deep);
    c.lineJoin = "round";
    for (const t of tiles) {
      c.beginPath();
      t.ring.forEach(([x, y], n) => n ? c.lineTo(x, y) : c.moveTo(x, y));
      c.closePath();
      c.fillStyle = rgb(t.color);
      c.fill();
      c.strokeStyle = "#0a111880";
      c.stroke();
    }
    if (spots.length === 1) for (const s of corners) { c.fillStyle = FIRST; c.beginPath(); c.arc(s.x, s.y, 3, 0, 7); c.fill(); }
    // Today's price runs over the surface as a line
    const here = places.findIndex(p => Math.abs(p - 1) < 1e-6);
    c.strokeStyle = css.getPropertyValue("--act").trim();
    c.lineWidth = 2;
    c.beginPath();
    let drawing = false;
    for (const row of spots) { const s = row[here]; if (s) drawing ? c.lineTo(s[0], s[1]) : c.moveTo(s[0], s[1]); drawing = !!s; }
    c.stroke();
    const mark = spot && spots[spot.i]?.[spot.j];
    if (mark) { c.beginPath(); c.arc(mark[0], mark[1], 5, 0, 7); c.fillStyle = "#fff"; c.fill(); c.strokeStyle = "#111b26"; c.stroke(); }
    $("vsRead").textContent = mark ? describe(spot.i, spot.j) : "The yellow line is today's price. Drag to turn the surface, or use the arrow keys. Point at it for a number.";
  }
  const describe = (i, j) => `Strike ${money(data.stock * data.places[j])} (${Math.abs(data.places[j] - 1) < 1e-6 ? "today's price" : `${place(data.places[j])} from today`}), ${day(data.smiles[i].expiry)}: ${pct(data.surface[i][j])} implied volatility.`;

  let held = null, frame = 0;
  const redraw = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => data && draw3d()); };
  document.addEventListener("themechange", redraw);
  const rotate = (a, b) => { turn += a; tilt = Math.min(1.35, Math.max(0.1, tilt + b)); redraw(); };
  $("vsCanvas").onpointerdown = e => { held = [e.clientX, e.clientY]; e.target.setPointerCapture(e.pointerId); };
  $("vsCanvas").onpointermove = e => {
    if (held) {
      rotate((e.clientX - held[0]) * 0.008, (e.clientY - held[1]) * 0.006);
      held = [e.clientX, e.clientY];
      return;
    }
    const box = e.target.getBoundingClientRect(), x = e.clientX - box.left, y = e.clientY - box.top;
    const near = corners.map(s => ({...s, far: Math.hypot(s.x - x, s.y - y)})).filter(s => s.far < NEAR_PX).sort((a, b) => a.far - b.far);
    const front = near.filter(s => s.far < near[0].far + 5).sort((a, b) => a.deep - b.deep)[0];    // of two that lie over each other, the one in front
    if (front?.i === spot?.i && front?.j === spot?.j) return;
    spot = front || null;
    redraw();
  };
  $("vsCanvas").onpointerup = $("vsCanvas").onpointercancel = () => held = null;
  $("vsCanvas").onpointerleave = () => { if (spot && !held) { spot = null; redraw(); } };
  $("vsCanvas").onkeydown = e => {
    const by = {ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, 0.08], ArrowDown: [0, -0.08]}[e.key];
    if (!by) return;
    e.preventDefault();
    rotate(...by);
  };

  // The surface and the heat map show the same numbers, so the one line above them serves both
  function nameSurface() {
    const {symbol, stock, places: strikes, surface: levels, smiles: dates} = data;
    graphs.add($("vs3d").parentElement, () => ({title: `${symbol} implied volatility surface`, symbols: [symbol], y: "Implied volatility, % a year", x: "Strike and expiration date", about: [["Option prices of", moment(data.at)], ["Stock price", money(stock)]], chart: "", source: "Worked out by this app from the option prices of Yahoo Finance",
      columns: [["Expires on", "date"], ["Days left", "ratio"], ...strikes.map(p => [`${place(p)}, strike ${money(stock * p)}`, "yield"])], rows: () => dates.map((s, i) => [s.expiry, s.days, ...levels[i]])}));
  }

  function drawHeat() {
    const {places, surface, smiles} = data, colors = range(), columns = places.map((_, j) => j).filter(j => j % 2 === 0);
    $("vsHeat").innerHTML = `<table><tr><th scope="col">Expires on</th>${columns.map(j => `<th scope="col"${Math.abs(places[j] - 1) < 1e-6 ? ' class="here"' : ""}>${place(places[j])}<br>${money(data.stock * places[j])}</th>`).join("")}</tr>` +
      smiles.map((s, i) => `<tr><th scope="row">${day(s.expiry)}</th>${columns.map(j => {
        const v = surface[i][j];
        if (v == null) return `<td class="dim" title="No strikes here with a usable price">–</td>`;
        const c = shade(v, colors), light = c[0] * 0.3 + c[1] * 0.59 + c[2] * 0.11 > 125;
        return `<td style="background:${rgb(c)};color:${light ? "#0a1118" : "#fff"}" title="${describe(i, j)}">${pct(v)}</td>`;
      }).join("")}</tr>`).join("") + "</table>";
  }

  // ---------------------------------------------------------------- the rest
  function drawSmile() {
    const find = id => data.smiles.find(s => s.expiry === $(id).value), one = find("vsOne"), two = find("vsTwo"), picked = [one, two].filter((s, i, all) => s && all.indexOf(s) === i), colors = [FIRST, SECOND];
    const all = picked.flatMap(s => s.points.map(p => p.at)), dollars = ticks(Math.min(...all) * data.stock, Math.max(...all) * data.stock, 6);
    $("vsSmileKey").innerHTML = picked.map((s, i) => `<span><i class="dot" style="background:${colors[i]}"></i>${day(s.expiry)} (${days(s.days)})</span>`).join("");
    plot($("vsSmile"), picked.map((s, i) => ({color: colors[i], dots: true, points: s.points.map(p => [p.at, p.volatility])})), {
      about: {title: `${data.symbol} volatility smile, ${picked.map(s => day(s.expiry)).join(" and ")}`, y: "Implied volatility, % a year", x: "Strike, USD", chart: "scatter", plot: [1, 2].slice(0, picked.length), columns: [["Strike", "price"], ...picked.map(s => [`Expires ${day(s.expiry)}`, "yield"]), ["Option", "text"], ["Strike against the stock price", "yield"]],
        rows: () => picked.flatMap((s, i) => s.points.map(p => [p.strike, ...picked.map((_, n) => n === i ? p.volatility : null), p.kind, p.at - 1]))},
      label: "Implied volatility at each strike", height: 320, xTicks: dollars.map(v => v / data.stock), xText: v => money(v * data.stock).replace(".00", ""), marks: [{x: 1, label: `${data.symbol} today, ${money(data.stock)}`}],
      read: v => picked.map(s => {
        const p = s.points.reduce((a, b) => Math.abs(b.at - v) < Math.abs(a.at - v) ? b : a);
        return `${day(s.expiry)}: the ${money(p.strike)} ${p.kind} has ${pct(p.volatility)} implied volatility.`;
      }).join(" "),
      idle: "Point at the chart for the volatility of an option."
    });
  }

  const DAYS = [7, 14, 30, 60, 90, 180, 365, 545, 730], span = d => d < 30 ? `${d} d` : d < 350 ? `${Math.round(d / 30.4)} mo` : `${+(d / 365).toFixed(1)} yr`;
  function drawTerm() {
    const {smiles} = data, when = v => smiles.find(s => s.days === v);
    // The chart ends on the last day, so earnings after it don't fit
    const until = data.earnings && (new Date(data.earnings) - new Date(data.at)) / 864e5, fits = until > smiles[0].days && until < smiles.at(-1).days;
    plot($("vsTerm"), [{color: FIRST, dots: true, points: smiles.map(s => [s.days, s.level])}], {
      about: {title: `${data.symbol} implied volatility by expiration date`, y: "Implied volatility, % a year", x: "Expiration date", chart: "line", plot: [1], columns: [["Expires on", "date"], ["Implied volatility", "yield"], ["Days left", "ratio"]], rows: () => smiles.map(s => [s.expiry, s.level, s.days])},
      label: "Implied volatility for each expiration date", scale: Math.sqrt, xTicks: DAYS, xText: span, marks: fits ? [{x: until, label: `Earnings${data.earnings_estimated ? ", estimated" : ""}`}] : [],
      read: v => `${day(when(v).expiry)} (${days(v)}): ${pct(when(v).level)} a year. That is a move of ±${pct(when(v).level * Math.sqrt(v / 365))} by then, about 2 times out of 3.`,
      idle: "Point at the chart for a date."
    });
    const known = smiles.map((s, i) => ({...s, i})).filter(s => s.tilt != null), box = $("vsSkew");
    box.hidden = !known.length;
    if (!known.length) { box.nextElementSibling.textContent = "Too few strikes to measure it."; return; }
    plot(box, [{points: known.map((s, i) => [i, s.tilt])}], {
      about: {title: `${data.symbol} volatility skew by expiration date`, y: "Calls minus puts, percentage points", x: "Expiration date", chart: "column", plot: [1], about: [["Options compared", "Those with a delta of 0.25"]], columns: [["Expires on", "date"], ["Calls minus puts, percentage points", "number"], ["Calls", "yield"], ["Puts", "yield"], ["Days left", "ratio"]], rows: () => known.map(s => [s.expiry, s.tilt * 100, s.call, s.put, s.days])},
      label: "Implied volatility of calls minus that of puts, for each expiration date", bars: true, xTicks: known.map((_, i) => i), xText: i => span(Math.round(known[i].days)), yText: v => `${v < 0 ? "−" : v > 0 ? "+" : ""}${+Math.abs(v * 100).toFixed(1)}`,
      read: i => `${day(known[i].expiry)}: calls ${pct(known[i].call)}, puts ${pct(known[i].put)}, so ${points(known[i].tilt)} points.`,
      idle: "In percentage points, for options with a delta of 0.25. Point at a bar for more."
    });
  }

  const pastRange = timeRanges.make("realVolatility", $("vsReal"), {all: "1 year", draw: () => drawPast()});
  function drawPast() {
    const r = data.real;
    $("vsPast").hidden = !r;
    $("vsNoPast").hidden = !!r;
    if (!r) return;
    const stamp = d => Date.parse(d + "T00:00"), shown = pastRange.cut(r.past), past = shown.map(([d, v]) => [stamp(d), v]), ends = [past[0][0], past.at(-1)[0]];
    const every = [...new Set(shown.map(([d]) => d.slice(0, 7)))].slice(1).map(m => stamp(m + "-01")), short = every.length < 3;    // short: too few months for the axis, so it shows weeks
    const marks = short ? shown.filter((_, i) => i % Math.ceil(shown.length / 6) === 0).map(([d]) => stamp(d)) : every.filter((_, i) => every.length < 7 || i % 2 === 0);
    const over = pastRange.past || "the past year", below = shown.filter(([, v]) => v < data.month).length / shown.length;
    plot($("vsReal"), [{color: FIRST, points: past}, {color: SECOND, points: ends.map(x => [x, data.month])}], {
      about: {title: `${data.symbol} real volatility over ${over}, and implied volatility now`, y: "Volatility, % a year", x: "21 trading days up to", chart: "line", plot: [1, 2], columns: [["21 trading days up to", "date"], ["Real volatility", "yield"], ["Implied now, next 30 days", "yield"]], rows: () => shown.map(([d, v]) => [d, v, data.month])},
      label: `How much the stock moved over ${over} next to implied volatility now`, xTicks: marks, xText: t => new Date(t).toLocaleDateString("en-US", {month: "short", ...(short ? {day: "numeric"} : {year: "2-digit"})}),
      read: (t, [p]) => `The 21 trading days up to ${new Date(t).toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"})}: ${pct(p[1])} a year. Options now expect ${pct(data.month)}.`,
      idle: `The real number was below today's implied one on ${pct(below, 0)} of ${pastRange.past ? "these" : "the"} days.`
    });
    const w = r.windows, now = data.smiles.filter(s => s.days <= 400);
    plot($("vsCone"), [{color: FIRST, points: w.map(p => [p.days, p.usual])}, {color: THIRD, dots: true, points: w.map(p => [p.days, p.now])}, ...(now.length ? [{color: SECOND, dots: true, points: now.map(s => [s.days, s.level])}] : [])], {
      about: {title: `${data.symbol} volatility cone`, y: "Volatility, % a year", x: "Length, calendar days", chart: "scatter", plot: [1, 2, 3, 4, 5], columns: [["Days", "ratio"], ["Low end of the usual range", "yield"], ["Middle", "yield"], ["High end of the usual range", "yield"], ["Real, latest", "yield"], ["Implied now", "yield"]],
        rows: () => [...w.map(p => [p.days, p.low, p.usual, p.high, p.now, null]), ...now.map(s => [s.days, null, null, null, null, s.level])].sort((a, b) => a[0] - b[0])},
      label: "Usual range of real volatility by length, next to implied volatility", scale: Math.sqrt, band: w.map(p => [p.days, p.low, p.high]), xTicks: DAYS, xText: span,
      read: v => { const p = w.find(p => p.days === v); return `Over ${p.length} trading days: usually ${pct(p.low, 0)} to ${pct(p.high, 0)}, middle ${pct(p.usual, 0)}, latest ${pct(p.now, 0)}.${now.length ? ` Options with about that long left: ${pct(now.reduce((a, b) => Math.abs(b.days - v) < Math.abs(a.days - v) ? b : a).level, 0)}.` : ""}`; },
      idle: "Orange above the band means that options are expensive next to the past, and below it that they are cheap."
    });
  }

  function facts() {
    const {smiles, real, month} = data, near = list => list.reduce((a, b) => Math.abs(b.days - 30) < Math.abs(a.days - 30) ? b : a);
    const early = near(smiles), late = smiles.reduce((a, b) => Math.abs(b.days - 365) < Math.abs(a.days - 365) ? b : a), slope = late.level - early.level;
    const tilted = smiles.filter(s => s.tilt != null), t = tilted.length ? near(tilted) : null;
    const list = [fact("Implied volatility, next 30 days", pct(month), `A year. A move of ±${pct(month * Math.sqrt(30 / 365))} in 30 days, about 2 times out of 3`)];
    list.push(real ? fact("Real volatility, past 21 trading days", pct(real.month), `Implied is ${points(month - real.month)} points from it. Options usually expect a bit more than happens`) : fact("Real volatility", "n/a", "Not enough past prices"));
    list.push(early === late ? fact("Term structure", "n/a", "Only one date to look at") : fact("Term structure", Math.abs(slope) < 0.01 ? "Flat" : slope > 0 ? "Rising" : "Falling",
      `${pct(early.level)} in ${days(early.days)}, ${pct(late.level)} in ${days(late.days)}. ${Math.abs(slope) < 0.01 ? "The near and far future look equally calm" : slope > 0 ? "The usual shape in calm times" : "The market expects the near future to be wilder"}`));
    list.push(t ? fact("Skew", `${points(t.tilt)} points`, Math.abs(t.tilt) < 0.005 ? `In ${days(t.days)}. Calls and puts cost about the same` : `In ${days(t.days)}. ${t.tilt < 0 ? "Puts cost more than calls, so falls are feared more than rises are hoped for" : "Calls cost more than puts, so people pay up for a rise"}`) : fact("Skew", "n/a", "Too few strikes"));
    return list.join("");
  }

  function drawView() {
    const flat = $("vsView").value === "heat";
    $("vs3d").hidden = flat;
    $("vsHeat").hidden = !flat;
    flat ? drawHeat() : draw3d();
    nameSurface();
  }
  function drawAll() {
    drawView();
    drawSmile();
    drawTerm();
    drawPast();
  }

  function show() {
    const d = data, [low, high] = range(), list = d.smiles.map(s => `<option value="${s.expiry}">${day(s.expiry)} (${days(s.days)})</option>`).join("");
    const closest = want => d.smiles.reduce((a, b) => Math.abs(b.days - want) < Math.abs(a.days - want) ? b : a).expiry;
    $("vsHead").textContent = `${d.name} (${d.symbol}), ${money(d.stock)}. Prices from ${moment(d.at)}${d.open ? "" : ", when the market last closed"}.` +
      (d.smiles.filter(s => !s.quoted).length > d.smiles.length / 2 ? " There are few bids and asks right now, so most of this comes from the day's last trades and is rougher. It is best while the market is open." : "");
    $("vsFacts").innerHTML = facts();
    $("vsScale").innerHTML = `${pct(low, 0)}<i style="background:linear-gradient(90deg,${RAMP.map(rgb).join()})"></i>${pct(high, 0)} implied volatility`;
    $("vsOne").innerHTML = list;
    $("vsTwo").innerHTML = `<option value="">Nothing</option>${list}`;
    $("vsOne").value = closest(30);
    $("vsTwo").value = closest(180) === closest(30) ? "" : closest(180);
    $("vsNumbers").innerHTML = "<tr><th>Expires on</th><th>Days</th><th>At today's price</th><th>Puts, delta 0.25</th><th>Calls, delta 0.25</th><th>Calls minus puts</th><th>Expected move</th><th>Strikes used</th></tr>" +
      d.smiles.map(s => `<tr><td>${day(s.expiry)}</td><td>${Math.ceil(s.days)}</td><td>${pct(s.level)}</td><td>${pct(s.put)}</td><td>${pct(s.call)}</td><td${s.tilt == null ? "" : ` class="${s.tilt < 0 ? "down" : "up"}"`}>${points(s.tilt)}</td><td>±${pct(s.level * Math.sqrt(s.days / 365))}</td><td>${s.points.length}${s.quoted ? "" : "*"}</td></tr>`).join("");
    $("vsNote").textContent = `Source: Yahoo Finance${d.delay ? `, delayed by about ${d.delay} minutes` : ""}. Up to 13 dates between a week and two years are shown. The volatilities are worked out here from the middle of bid and ask, counting that these options can be used on any day, and can differ a little from the option chain above, because here calls and puts are first lined up with each other. ` +
      "Between strikes the surface is filled in, and where there are no usable prices it is left open. Yahoo has no past implied volatility, so the past is how much the stock really moved." +
      (d.smiles.some(s => !s.quoted) ? " Dates marked with * had no bids and asks, so the day's last trades are used." : "") + (d.missing ? ` ${d.missing} ${d.missing === 1 ? "date was" : "dates were"} left out for lack of usable prices.` : "");
    $("vsOut").hidden = false;
    drawAll();
  }

  function hide() {
    data = spot = null;
    $("vsOut").hidden = true;
  }
  $("vsForm").onsubmit = async e => {
    e.preventDefault();
    const id = ++asked;
    $("vsMsg").textContent = "Loading the options of every date…";
    try {
      const found = await api(`/api/options/surface/${encodeURIComponent($("vsSymbol").value.trim().toUpperCase())}`);
      if (id !== asked) return;
      data = found;
      spot = null;
      show();
      $("vsMsg").textContent = "";
    } catch (error) {
      if (id !== asked) return;
      hide();
      $("vsMsg").textContent = error.message;
    }
  };
  keepFresh($("vsOut"), 15, async () => {
    const id = asked, found = await api(`/api/options/surface/${encodeURIComponent(data.symbol)}`);
    return id === asked && (() => {
      data = found;
      spot = null;
      show();
    });
  }, $("vsMsg"));
  addClear($("vsForm").querySelector("button"), $("vsOut"), $("vsMsg"), () => {
    asked++;
    hide();
    $("vsMsg").textContent = "";
  });
  setup.boxes("vsView");
  $("vsView").onchange = drawView;
  $("vsOne").onchange = $("vsTwo").onchange = drawSmile;

  let width = 0;    // the charts are drawn to the width they have
  new ResizeObserver(() => {
    if (section.clientWidth === width) return;
    width = section.clientWidth;
    if (data) drawAll();
  }).observe(section);
})();
