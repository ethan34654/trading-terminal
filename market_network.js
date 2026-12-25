// Market correlation network: a graph of what moves together, and how that changes under stress.
// Uses $, api, table, clock, openChart and latestPortfolio from index.html.
(() => {
  const KINDS = {stock: ["Company", "#338ced"], bond: ["Bond fund", "#e76624"], commodity: ["Commodity fund", "#00a888"]};    // checked for color blindness
  const OPPOSITE = "var(--down)", LINK = "var(--dim)";
  const TOO_CLOSE = 30, STEPS = 420;    // pixels between two names, and rounds of arranging
  const KEY = "networkAdded";
  const section = document.createElement("section");
  section.id = "network";
  section.innerHTML = `
    <style>
      #network h3{font-size:14px;margin:24px 0 4px}
      #network .dim,#network p{color:var(--dim)}
      #network p{margin:8px 0;max-width:90ch}
      #netForm label,#netAdd label{display:grid;gap:4px;color:var(--dim)}
      #netForm,#netAdd{align-items:end;gap:10px 16px}
      #netForm select{color:var(--text)}
      #netForm input[type=range]{width:170px;height:35px;padding:0;accent-color:var(--act);background:none;border:0}
      #netForm .check{display:flex;align-items:center;gap:8px;min-height:35px;color:var(--text)}
      #netAdd{margin-top:12px}
      #netAdd input{color:var(--text)}
      #netAdded{display:flex;flex-wrap:wrap;gap:8px}
      #netMsg{min-height:20px;margin:10px 0;color:var(--act)}
      #netSays{font-size:18px;color:var(--text)!important}
      #netMain{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:16px}
      #netBox{position:relative;height:640px;background:var(--bg);border:1px solid var(--line);border-radius:6px;overflow:hidden}
      #netGraph{display:block;width:100%;height:100%;cursor:grab;user-select:none;-webkit-user-select:none;touch-action:pan-x pan-y}
      #netGraph.moving{cursor:grabbing}
      #netGraph.near{touch-action:none}
      #netGraph text{font-size:11px;fill:var(--text);paint-order:stroke;stroke:var(--bg);stroke-width:3px;pointer-events:none}
      #netGraph .area{font-size:12px;font-weight:600;fill:var(--act)}
      #netGraph .node{cursor:pointer}
      #netGraph .node .hit{fill:transparent}
      #netGraph .node .dot{stroke:var(--bg);stroke-width:2px}
      #netGraph .node.picked .dot{stroke:var(--text)}
      #netGraph .faded{opacity:.2}
      #netGraph text.faded{opacity:.4}
      #netZoom{position:absolute;right:8px;top:8px;display:flex;gap:4px}
      #netZoom button{min-width:36px;background:var(--panel)}
      #netInfo{height:640px;overflow:auto}
      #netInfo h3{margin-top:0}
      #netInfo h3:not(:first-child){margin-top:16px}
      #netInfo td{padding:4px;overflow-wrap:anywhere}
      #netInfo td:last-child{width:52px}
      #netStress{border-collapse:separate;border-spacing:2px;min-width:900px}
      #netStress :is(th,td){border:0;padding:6px}
      #netStress td:not(:first-child){color:#fff;text-align:center}
      #netStress th:not(:first-child){text-align:center;vertical-align:bottom;font-weight:400}
      #netStress th small{display:block}
      #netStress .group td{color:var(--dim);padding-top:12px;text-align:left}
      #netScale{display:flex;flex-wrap:wrap;gap:6px;align-items:center;color:var(--dim);margin:8px 0}
      #netScale i{width:120px;height:10px;background:linear-gradient(90deg in oklab,#2370cd,#383838,#b8383a)}
      #network td:first-child .link{text-align:left}
      .netPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));gap:0 32px}
      .netWide{overflow-x:auto}
      @media (max-width:860px){#netMain{grid-template-columns:minmax(0,1fr)}#netInfo{height:auto}}
      @media (max-width:640px){#netBox{height:460px}}
    </style>
    <h2>Market correlation network</h2>
    <p>Shows which large companies, bonds and commodities move together from day to day. <span class="note">Two that are linked usually rise and fall on the same days, so owning both spreads less risk than it seems.</span></p>
    <form id="netForm" class="row">
      <label>Time<select id="netPeriod"><option>Loading…</option></select></label>
      <label>Highlight<select id="netFocus"><option value="">Everything</option></select></label>
      <label><span>Show links from <b id="netFromNow"></b></span><input id="netFrom" type="range" min="0.2" max="0.9" step="0.05" value="0.5"></label>
      <label class="check"><input id="netOwn" type="checkbox">Leave out moves of the whole market</label>
    </form>
    <div id="netMsg" role="status">Loading 10 years of prices. The first time each day takes some seconds…</div>
    <div id="netBody" hidden>
      <p id="netSays"></p>
      <div id="netKey" class="key"></div>
      <div id="netMain">
        <div id="netBox"><svg id="netGraph" role="img" aria-label="Network graph. The lists next to it and below it have the same information."></svg>
          <div id="netZoom"><button type="button" class="plain" data-zoom="1.4" aria-label="Zoom in">+</button><button type="button" class="plain" data-zoom="0.714" aria-label="Zoom out">−</button><button type="button" class="plain" data-zoom="0">Reset</button></div></div>
        <div id="netInfo" tabindex="0" role="region" aria-label="Closest links"></div>
      </div>
      <p id="netNote" class="note"></p>
      <form id="netAdd" class="row"><label>Company or ticker to add<input id="netSymbol" data-for="north america" data-ticker required></label><button>Add</button>
        <button type="button" id="netMine" class="plain">Add what I own</button><div id="netAdded"></div></form>
      <h3>Do sectors stick together?</h3>
      <div class="netWide"><table id="netSectors" style="min-width:560px"></table></div>
      <p class="note">The average over all pairs of the companies on the graph, for the time picked above.</p>
      <div id="netUnder" hidden>
        <h3>What changes when the market is under stress</h3>
        <p id="netStressSays"></p>
        <div id="netScale"><span>−1, opposite ways</span><i></i><span>1, always together. 0 means unrelated.</span></div>
        <div class="netWide" tabindex="0" role="region" aria-label="Correlations in calm and stressed markets"><table id="netStress"></table></div>
        <p id="netStressNote" class="note"></p>
        <div class="netPair"><div><h3>Pairs that got closer</h3><table id="netUp"></table></div><div><h3>Pairs that grew apart</h3><table id="netDown"></table></div></div>
        <p class="note">These are the pairs with the biggest change from calm days to stress days. They are picked from thousands, so chance plays a part in who is on top.</p>
      </div>
    </div>`;
  $("panel-market").append(section);

  // Names come from Yahoo, so they can't be trusted as HTML
  const two = v => v === null ? "n/a" : (Math.abs(v) < 0.005 ? 0 : v).toFixed(2).replace("-", "−");
  const drop = change => `${Math.round(change * 100)}%`.replace("-", "−");
  const color = v => v === null ? "#383838" : `color-mix(in oklab, ${v < 0 ? "#2370cd" : "#b8383a"} ${Math.round(Math.abs(v) * 100)}%, #383838)`;    // as in the X-ray
  const list = names => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  const calmly = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const svg = $("netGraph"), box = $("netBox");
  let added = [];
  try {
    const saved = JSON.parse(localStorage.getItem(KEY));
    if (Array.isArray(saved)) added = saved.filter(s => typeof s === "string");
  } catch {}    // nothing saved, or not readable
  let data = null, nodes = [], matrix = [], tree = [], pairs = [];
  let view = {k: 1, x: 0, y: 0}, hovered = null, width = 0, height = 0, arranged = "";
  let period = setup.read("networkPeriod", "1y"), focus = setup.read("networkFocus", "");    // focus: "", "group:Energy" or a symbol

  // ---------------------------------------------------------------- arranging
  // The strongest links that connect everything without a circle (a maximum spanning tree), so that nothing floats around loose
  function spanning() {
    const best = nodes.map(() => ({v: -2, from: -1})), inside = nodes.map(() => false), found = [];
    let at = 0;
    for (let n = 1; n < nodes.length; n++) {
      inside[at] = true;
      let next = -1;
      nodes.forEach((_, j) => {
        if (inside[j]) return;
        const v = matrix[at][j] ?? -1;
        if (v > best[j].v) best[j] = {v, from: at};
        if (next < 0 || best[j].v > best[next].v) next = j;
      });
      found.push([best[next].from, next]);
      at = next;
    }
    return found;
  }

  // Pulls linked ones together and pushes everything else apart, always with the same outcome for the same numbers
  function arrange() {
    const n = nodes.length, w = width, h = height, springs = new Map();
    const spring = (i, j) => springs.set(i < j ? i * n + j : j * n + i, Math.max(matrix[i][j] ?? 0, 0.1));
    tree.forEach(([i, j]) => spring(i, j));
    nodes.forEach((_, i) => matrix[i].map((v, j) => [v ?? -1, j]).filter(([v, j]) => j !== i && v > 0.25).sort((a, b) => b[0] - a[0]).slice(0, 4).forEach(([, j]) => spring(i, j)));
    const groups = [...new Set(nodes.map(p => p.group))], ideal = Math.sqrt(w * h / n) * 0.8;
    nodes.forEach((p, i) => {    // start in a circle, each group in its own part
      const angle = (groups.indexOf(p.group) + (i % 8) / 10) / groups.length * 2 * Math.PI, r = 0.25 + (i % 3) * 0.07;
      p.x = w / 2 + Math.cos(angle) * w * r;
      p.y = h / 2 + Math.sin(angle) * h * r;
    });
    for (let step = 0; step < STEPS; step++) {
      const heat = Math.max(w, h) / 12 * (1 - step / STEPS) ** 1.5 + 0.2;
      nodes.forEach(p => { p.fx = (w / 2 - p.x) * 0.35 * h / w; p.fy = (h / 2 - p.y) * 0.35 * w / h; });
      for (let i = 0; i < n; i++) for (let j = 0; j < i; j++) {
        const a = nodes[i], b = nodes[j], dx = a.x - b.x || 0.01, dy = a.y - b.y || 0.01, d2 = dx * dx + dy * dy;
        const push = ideal * ideal / Math.max(d2, 25) * (d2 < TOO_CLOSE * TOO_CLOSE ? 2 : 1);
        a.fx += dx * push; a.fy += dy * push; b.fx -= dx * push; b.fy -= dy * push;
      }
      for (const [key, v] of springs) {
        const a = nodes[Math.floor(key / n)], b = nodes[key % n], dx = a.x - b.x, dy = a.y - b.y;
        const pull = Math.hypot(dx, dy) / ideal * (0.3 + 1.6 * v * v);
        a.fx -= dx * pull; a.fy -= dy * pull; b.fx += dx * pull; b.fy += dy * pull;
      }
      for (const p of nodes) {
        const force = Math.hypot(p.fx, p.fy) || 1, move = Math.min(force, heat);
        p.x += p.fx / force * move;
        p.y += p.fy / force * move;
      }
    }
    // Fill the box
    const xs = nodes.map(p => p.x), ys = nodes.map(p => p.y), [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    nodes.forEach(p => {
      p.x = 34 + (p.x - x0) / (x1 - x0 || 1) * (w - 68);
      p.y = 50 + (p.y - y0) / (y1 - y0 || 1) * (h - 76);
    });
    const room = width < 480 ? 14 : 19;    // keeps the dots of a tight group from covering each other
    for (let round = 0; round < 80; round++) for (let i = 0; i < n; i++) for (let j = 0; j < i; j++) {
      const a = nodes[i], b = nodes[j], dx = a.x - b.x || 0.01, dy = a.y - b.y || 0.01, d = Math.hypot(dx, dy);
      if (d >= room) continue;
      const push = (room - d) / d / 2;
      a.x += dx * push; a.y += dy * push; b.x -= dx * push; b.y -= dy * push;
    }
    view = {k: 1, x: 0, y: 0};
  }

  // ---------------------------------------------------------------- drawing
  const from = () => Number($("netFrom").value);
  const links = i => matrix[i].filter((v, j) => j !== i && v !== null && Math.abs(v) >= from()).length;
  const picked = () => nodes.findIndex(p => p.symbol === focus);
  const at = p => [p.x * view.k + view.x, p.y * view.k + view.y];
  const shape = (kind, r) => kind === "stock" ? `<circle class="dot" r="${r}" fill="${KINDS[kind][1]}"/>`
    : kind === "bond" ? `<rect class="dot" x="${-r}" y="${-r}" width="${2 * r}" height="${2 * r}" fill="${KINDS[kind][1]}"/>`
    : `<path class="dot" d="M0 ${-r * 1.35}L${r * 1.35} 0L0 ${r * 1.35}L${-r * 1.35} 0Z" fill="${KINDS[kind][1]}"/>`;

  function draw() {
    if (!data || !width) return;
    const limit = from(), one = hovered ?? (picked() >= 0 ? picked() : null), group = focus.startsWith("group:") ? focus.slice(6) : null;
    const spots = nodes.map(at), sizes = nodes.map((_, i) => (5 + Math.min(Math.sqrt(links(i)), 7) * 0.7) * (width < 480 ? 0.75 : 1));
    const lit = nodes.map((p, i) => one !== null ? i === one || Math.abs(matrix[one][i] ?? 0) >= limit : !group || p.group === group);
    // One path for each strength, because thousands of separate lines would be slow
    const paths = {};
    const add = (name, i, j) => paths[name] = (paths[name] || "") + `M${spots[i][0].toFixed(1)} ${spots[i][1].toFixed(1)}L${spots[j][0].toFixed(1)} ${spots[j][1].toFixed(1)}`;
    let count = 0;
    for (const [i, j, v] of pairs) {
      if (Math.abs(v) < limit) continue;
      count++;
      const on = one !== null ? i === one || j === one : !group || (lit[i] && lit[j]);
      add(`${on ? "on" : "off"} ${v < 0 ? "against" : Math.min(3, Math.floor((v - limit) / (1 - limit) * 4))}`, i, j);
    }
    for (const [i, j] of tree) if (Math.abs(matrix[i][j] ?? 0) < limit) add(one !== null || group ? "off weak" : "on weak", i, j);
    const crowd = one !== null || group ? 1 : Math.min(1, Math.max(0.18, Math.sqrt(170 / Math.max(count, 1))));
    const lines = Object.entries(paths).sort(([a]) => a.startsWith("on") ? 1 : -1).map(([name, d]) => {
      const [state, strength] = name.split(" ");
      const look = strength === "weak" ? `stroke="${LINK}" stroke-width="1" stroke-dasharray="1 4" opacity="${state === "on" ? 0.55 : 0.15}"`
        : strength === "against" ? `stroke="${OPPOSITE}" stroke-width="1.5" stroke-dasharray="6 4" opacity="${state === "on" ? 0.9 : 0.06}"`
        : `stroke="${LINK}" stroke-width="${1 + strength * 0.7}" opacity="${state === "on" ? (0.35 + strength * 0.18) * crowd : 0.05}"`;
      return `<path fill="none" ${look} d="${d}"/>`;
    }).join("");

    // Names go where there is room, the best connected first. Zooming in makes room for the rest
    const taken = spots.map(([x, y], i) => [x - sizes[i], y - sizes[i], x + sizes[i], y + sizes[i]]);
    const free = r => r[0] > 2 && r[2] < width - 2 && r[1] > 2 && r[3] < height - 2 && !(r[2] > width - 150 && r[1] < 46) && !taken.some(t => t[0] < r[2] && t[2] > r[0] && t[1] < r[3] && t[3] > r[1]);
    const areas = data.groups.map(name => {
      const own = nodes.map((p, i) => i).filter(i => nodes[i].group === name && nodes[i].kind === "stock");
      if (own.length < 3) return "";
      const middle = k => own.map(i => spots[i][k]).sort((a, b) => a - b)[Math.floor(own.length / 2)], mx = middle(0), my = middle(1);
      const near = own.filter(i => Math.hypot(spots[i][0] - mx, spots[i][1] - my) < Math.min(width, height) * 0.2 * view.k);
      if (near.length < own.length * 0.6) return "";    // too scattered to call it a cluster
      const xs = near.map(i => spots[i][0]), ys = near.map(i => spots[i][1]), half = name.length * 3.5 + 4, x = (Math.min(...xs) + Math.max(...xs)) / 2;
      const top = Math.min(...ys), bottom = Math.max(...ys);
      for (const [cx, cy] of [[x, top - 24], [x, bottom + 28], [x, top - 38], [x, bottom + 42], [Math.max(...xs) + half + 30, my], [Math.min(...xs) - half - 30, my]]) {
        const spot = [cx - half, cy - 11, cx + half, cy + 4];
        if (!free(spot)) continue;
        taken.push(spot);
        return `<text class="area${(one !== null || group) && group !== name ? " faded" : ""}" text-anchor="middle" x="${cx.toFixed(1)}" y="${cy.toFixed(1)}">${safe(name)}</text>`;
      }
      return "";
    }).join("");
    const order = nodes.map((_, i) => i).sort((a, b) => (b === one) - (a === one) || lit[b] - lit[a] || (nodes[a].kind === "stock") - (nodes[b].kind === "stock") || sizes[b] - sizes[a]);
    const labels = [];
    for (const i of order) {
      const [x, y] = spots[i], r = sizes[i] + 3, wide = nodes[i].label.length * 6.6 + 2;
      const options = [[x + r, y + 4, "start", x + r], [x, y - r - 2, "middle", x - wide / 2], [x, y + r + 9, "middle", x - wide / 2], [x - r, y + 4, "end", x - r - wide]];
      const spot = options.map(o => [o, [o[3], o[1] - 9, o[3] + wide, o[1] + 2]]).find(([, rect]) => free(rect)) || (i === one && [options[1], [0, 0, 0, 0]]);
      if (!spot) continue;
      taken.push(spot[1]);
      labels.push(`<text class="${lit[i] ? "" : "faded"}" text-anchor="${spot[0][2]}" x="${spot[0][0].toFixed(1)}" y="${spot[0][1].toFixed(1)}">${safe(nodes[i].label)}</text>`);
    }
    const dots = nodes.map((p, i) => `<g class="node${lit[i] ? "" : " faded"}${i === picked() ? " picked" : ""}" data-node="${i}" transform="translate(${spots[i][0].toFixed(1)} ${spots[i][1].toFixed(1)})"><circle class="hit" r="${sizes[i] + 6}"/>${shape(p.kind, sizes[i])}</g>`).join("");
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.classList.toggle("near", view.k > 1.01);
    svg.innerHTML = lines + dots + areas + labels.join("");
    $("netFromNow").textContent = limit.toFixed(2);
    const whole = pairs.length;
    $("netSays").textContent = `${count.toLocaleString("en-US")} of ${whole.toLocaleString("en-US")} pairs are linked at ${limit.toFixed(2)} or more, which is ${whole ? count && count / whole < 0.01 ? "under 1" : Math.round(count / whole * 100) : 0}%.`;
  }

  const zoomTo = (k, x = width / 2, y = height / 2) => {
    k = Math.min(6, Math.max(1, k));
    view = {k, x: x - (x - view.x) * k / view.k, y: y - (y - view.y) * k / view.k};
    keepInside();
  };
  function keepInside() {
    view.x = Math.min(0, Math.max(width * (1 - view.k), view.x));
    view.y = Math.min(0, Math.max(height * (1 - view.k), view.y));
    draw();
  }

  // ---------------------------------------------------------------- lists
  const button = p => `<button type="button" class="link" data-pick="${safe(p.symbol)}" title="${safe(p.name)}">${safe(p.label)}</button>`;
  const heading = text => `<h3>${text}</h3>`;
  const small = rows => `<table>${rows.join("")}</table>`;

  function drawInfo() {
    const i = picked(), info = $("netInfo");
    info.scrollTop = 0;
    if (i < 0) {
      const group = focus.startsWith("group:") ? focus.slice(6) : null;
      const rows = pairs.filter(([a, b]) => !group || nodes[a].group === group || nodes[b].group === group);
      const row = ([a, b, v]) => `<tr><td>${button(nodes[a])} and ${button(nodes[b])}</td><td>${two(v)}</td></tr>`;
      const against = rows.filter(p => p[2] < 0).slice(-6).reverse();
      info.innerHTML = heading("Move together most") + small(rows.slice(0, group ? 8 : 10).map(row)) +
        (against.length ? heading("Move opposite ways most") + small(against.map(row)) : "") + `<p>Click a name or a dot to see what it moves with.</p>`;
      return;
    }
    const p = nodes[i], others = nodes.map((q, j) => [q, matrix[i][j], j]).filter(([, v, j]) => j !== i && v !== null).sort((a, b) => b[1] - a[1]);
    const row = ([q, v]) => `<tr><td>${button(q)} <span class="dim">${q.label === q.name ? "" : safe(q.name)}</span></td><td>${two(v)}</td></tr>`;
    info.innerHTML = heading(safe(p.kind === "stock" ? `${p.name} (${p.symbol})` : p.label)) +
      `<p>${p.kind === "stock" ? safe(p.group) : `${safe(p.name)}, measured by the fund ${p.symbol}`}. ${links(i) === 1 ? "1 link" : `${links(i)} links`}.</p>
       <div class="row"><button type="button" class="plain" data-show="${safe(p.symbol)}">Show chart</button><button type="button" class="plain" data-pick="">Show everything</button></div>` +
      heading("Moves most like") + small(others.slice(0, 8).map(row)) + heading("Moves least like") + small(others.slice(-5).reverse().map(row));
  }

  function drawSectors() {
    table($("netSectors"), ["Sector", "Inside the sector", "With other sectors", "Closest other sector"], data.sectors.map(s =>
      `<tr><td><button type="button" class="link" data-pick="group:${s.sector}" title="Highlight on the graph">${s.sector}</button></td><td>${two(s.inside)}</td><td>${two(s.outside)}</td><td>${s.nearest ? `${s.nearest}, ${two(s.nearest_value)}` : ""}</td></tr>`), "No sector has enough companies with prices.");
  }

  // The graph and the lists next to it are drawn from every pair of this table
  function nameNetwork() {
    const time = data.periods.find(p => p.id === data.period);
    graphs.add($("netMain"), () => ({title: `Correlation network${time ? `, ${time.name.toLowerCase()}` : ""}`, y: "Correlation of daily moves, from -1 to 1", about: [["Period", `${day(data.from)} to ${day(data.to)}, ${data.days} trading days`], ["Moves of the whole market", data.market ? "Counted" : "Taken out"], ["Links shown from", String(from())]],
      chart: "", source: "Yahoo Finance", columns: [["Name", "text"], ["Ticker", "text"], ["Group", "text"], ...nodes.map(p => [p.label, "ratio"])], rows: () => nodes.map((p, i) => [p.name || p.label, p.symbol, p.group, ...matrix[i]])}));
  }

  function drawStress(r) {
    const known = Object.fromEntries(data.periods.map(p => [p.id, p])), columns = r.columns.map(c => known[c]);
    if (columns.some(c => !c)) return;    // a new day began between the two answers
    const detail = p => `${p.days.toLocaleString("en-US")} days${p.change == null ? "" : `, ${drop(p.change)}`}`;
    const GROUPS = {stocks: "Companies with each other, on average", Bonds: "Bonds with the S&amp;P 500", Commodities: "Commodities with the S&amp;P 500"};
    let group = "";
    $("netStress").innerHTML = `<tr><th><span class="unseen">Name</span></th>${columns.map(p => `<th scope="col">${p.name}<small>${detail(p)}</small></th>`).join("")}</tr>` + r.rows.map(row => {
      const head = row.group === group ? "" : `<tr class="group"><td colspan="${columns.length + 1}">${GROUPS[row.group]}</td></tr>`;
      group = row.group;
      return `${head}<tr><td>${safe(row.name)}</td>${row.values.map(v => `<td style="background:${color(v)}">${two(v)}</td>`).join("")}</tr>`;
    }).join("");
    graphs.table($("netStress"), {title: "Correlations in calm and stressed markets", y: "Correlation, from -1 to 1", source: "Yahoo Finance"});
    const calm = r.columns.indexOf("calm"), stress = r.columns.indexOf("stress"), all = r.rows[0]?.values;
    $("netStressSays").textContent = calm < 0 || !all ? "Yahoo didn't give the VIX, so calm and stress days are missing for now."
      : `The average correlation between two companies goes from ${two(all[calm])} on calm days to ${two(all[stress])} on stress days. ${all[stress] > all[calm] + 0.1 ? "So spreading money over many stocks helps least when it is needed most." : ""}`;
    $("netStressNote").textContent = (calm < 0 ? "" : `Calm days are the half of the past 10 years with the lowest VIX, the market's expected swings, at ${known.calm.vix.toFixed(1)} or less the day before. Stress days are the fifth with the highest, at ${known.stress.vix.toFixed(1)} or more. `) +
      `The falls are every drop of the S&P 500 of at least 15% in that time, from its high to its low. A short fall has few days, so its numbers are rough. Every column uses the same ${r.companies} companies.`;
    const named = symbol => nodes.find(p => p.symbol === symbol);
    const row = p => `<tr><td>${[p.a, p.b].map(s => named(s) ? button(named(s)) : s).join(" and ")}</td><td>${two(p.calm)}</td><td>${two(p.stress)}</td></tr>`;
    for (const [id, rows] of [["netUp", r.changed.up], ["netDown", r.changed.down]]) table($(id), ["Pair", "Calm days", "Stress days"], rows.map(row), "None.");
    $("netUnder").hidden = false;
  }

  function fillChoices() {
    const group = (label, options) => {
      const g = Object.assign(document.createElement("optgroup"), {label});
      g.append(...options);
      return g;
    };
    const times = data.periods.map(p => [p.id, new Option(p.name + (p.change == null ? "" : `, ${drop(p.change)}`), p.id)]);
    $("netPeriod").replaceChildren(group("Up to now", times.filter(([id]) => /^\d/.test(id)).map(t => t[1])), group("Calm and stress", times.filter(([id]) => !/^\d/.test(id)).map(t => t[1])));
    $("netPeriod").value = period;
    $("netFocus").replaceChildren(new Option("Everything", ""), ...data.groups.map(name => group(name, [new Option(`All of ${name}`, `group:${name}`),
      ...nodes.filter(p => p.group === name).map(p => new Option(p.kind === "stock" && p.name !== p.symbol ? `${p.symbol}, ${p.name}` : p.label, p.symbol))])));
    $("netFocus").value = focus;
    $("netAdded").replaceChildren(...added.map(s => Object.assign(document.createElement("button"), {type: "button", className: "plain", textContent: `Remove ${s}`, onclick: () => change(added.filter(x => x !== s))})));
  }

  function drawNote() {
    const notes = [`From daily price changes on ${data.days.toLocaleString("en-US")} trading days between ${day(data.from)} and ${day(data.to)}. A correlation of 1 means always together, 0 unrelated and −1 always opposite. It describes the past and doesn't say why two move together.`,
      "Dots that move alike are placed close to each other where possible, and keep their place when you pick another time. A dotted line is a weak link that only keeps the graph in one piece.",
      data.market ? "" : "Each pair's correlation is what is left after taking out the moves they share with the S&P 500.",
      "The companies are eight well-known large ones from each sector, picked by hand. Bonds and commodities are measured by funds.",
      data.too_new.length ? `${list(data.too_new)} ${data.too_new.length > 1 ? "have" : "has"} no prices for much of this time, so ${data.too_new.length > 1 ? "they aren't" : "it isn't"} shown.` : "",
      data.missing.length ? `Yahoo didn't give prices for ${list(data.missing)}.` : ""];
    $("netNote").textContent = notes.filter(Boolean).join(" ");
  }

  // ---------------------------------------------------------------- loading
  let latest = 0, stressDay = "";
  async function load(message = "Calculating…") {
    const id = ++latest;
    if (data) $("netMsg").textContent = message;
    try {
      const r = await api(`/api/network?${new URLSearchParams({period, market: !$("netOwn").checked, added: added.join(",")})}`);
      if (id !== latest) return;
      show(r);
      const refused = Object.keys(r.refused);
      $("netMsg").textContent = refused.map(s => r.refused[s]).join(" ");
      if (refused.length) keep(added.filter(s => !refused.includes(s)));
      fillChoices();
      if (stressDay === r.periods[2].days + r.to) return;
      const s = await api("/api/network/stress");
      if (id !== latest) return;
      drawStress(s);
      stressDay = r.periods[2].days + r.to;
    } catch (e) {
      if (id !== latest) return;
      $("netMsg").textContent = `Couldn't update the network at ${clock()}: ${e.message}`;
      if (!data) period = "1y";    // in case the remembered time is the problem
      if (data) { period = data.period; $("netPeriod").value = period; $("netOwn").checked = !data.market; }
    }
  }

  function show(r) {
    const before = new Map(nodes.map(p => [p.symbol, p]));
    data = {...r, groups: [...new Set(r.nodes.map(p => p.group))]};
    nodes = r.nodes.map(p => ({...p}));
    matrix = r.matrix;
    pairs = nodes.flatMap((_, i) => matrix[i].slice(0, i).map((v, j) => [i, j, v])).filter(p => p[2] !== null).sort((a, b) => b[2] - a[2]);
    tree = spanning();
    hovered = null;
    if (focus && !focus.startsWith("group:") && picked() < 0) focus = "";
    $("netBody").hidden = false;
    width = box.clientWidth;
    height = box.clientHeight;
    // Dots keep their place when only the time changes, so that you can see which links appear
    const key = `${r.market} ${added} ${width}`;
    if (key === arranged && nodes.every(p => before.has(p.symbol))) nodes.forEach(p => Object.assign(p, {x: before.get(p.symbol).x, y: before.get(p.symbol).y}));
    else if (width) { arrange(); arranged = key; }
    draw();
    drawInfo();
    drawSectors();
    nameNetwork();
    drawNote();
  }

  function keep(symbols) {
    added = symbols;
    try { localStorage.setItem(KEY, JSON.stringify(added)); } catch {}    // works without, until the page is reloaded
  }
  function change(symbols) {
    keep(symbols);
    return load("Loading prices…");
  }
  function pick(what) {
    focus = what;
    setup.keep("networkFocus", what);
    $("netFocus").value = what;
    hovered = null;
    hideBubble();
    draw();
    drawInfo();
  }

  // ---------------------------------------------------------------- pointer
  const pointers = new Map();
  let drag = null;
  const place = e => { const r = svg.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const nodeAt = e => { const g = e.target.closest?.(".node"); return g ? Number(g.dataset.node) : null; };
  svg.onpointerdown = e => {
    if (e.button) return;
    pointers.set(e.pointerId, place(e));
    drag = pointers.size === 1 ? {node: nodeAt(e), start: place(e), last: place(e), moved: false} : {pinch: true, moved: true};
  };
  svg.onpointermove = e => {
    const [x, y] = place(e);
    if (!pointers.has(e.pointerId)) {
      const over = nodeAt(e);
      if (over !== hovered) { hovered = over; draw(); }
      return tip(x, y);
    }
    if (pointers.size === 2) {
      const gap = () => { const [a, b] = [...pointers.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]); };
      const was = gap();
      pointers.set(e.pointerId, [x, y]);
      const [a, b] = [...pointers.values()];
      return zoomTo(view.k * gap() / (was || 1), (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
    }
    pointers.set(e.pointerId, [x, y]);
    if (!drag.moved && Math.hypot(x - drag.start[0], y - drag.start[1]) < 5) return;
    if (!drag.moved) { drag.moved = true; svg.setPointerCapture(e.pointerId); svg.classList.add("moving"); hideBubble(); }
    const [dx, dy] = [x - drag.last[0], y - drag.last[1]];
    drag.last = [x, y];
    if (drag.node != null) {
      const p = nodes[drag.node];
      p.x = Math.min(width - 8, Math.max(8, p.x + dx / view.k));
      p.y = Math.min(height - 8, Math.max(8, p.y + dy / view.k));
      draw();
    } else {
      view.x += dx;
      view.y += dy;
      keepInside();
    }
  };
  const release = e => {
    if (!pointers.delete(e.pointerId)) return;
    svg.classList.remove("moving");
    if (e.type === "pointerup" && drag && !drag.moved) pick(drag.node === null || nodes[drag.node].symbol === focus ? "" : nodes[drag.node].symbol);
    if (!pointers.size) drag = null;
    else drag = {pinch: true, moved: true, node: null, last: [...pointers.values()][0]};
  };
  svg.onpointerup = svg.onpointercancel = release;
  addEventListener("pointerup", release);    // let go outside the graph
  svg.onpointerleave = () => {
    if (hovered !== null) { hovered = null; draw(); }
    hideBubble();
  };
  // A plain wheel scrolls the page, as over the other charts
  svg.addEventListener("wheel", e => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    zoomTo(view.k * Math.exp(-e.deltaY / 300), ...place(e));
  }, {passive: false});

  function tip(x, y) {
    const p = nodes[hovered];
    if (!p) return hideBubble();
    const i = picked(), best = nodes.map((q, j) => [q, matrix[hovered][j], j]).filter(([, v, j]) => j !== hovered && v !== null).sort((a, b) => b[1] - a[1])[0];
    const box = $("netGraph").getBoundingClientRect();
    showBubble(`<b>${safe(p.name)}</b>${p.symbol}, ${safe(p.group)}<br>${links(hovered)} links` +
      (i >= 0 && i !== hovered ? `<br>${two(matrix[i][hovered])} with ${safe(nodes[i].label)}` : best ? `<br>Closest: ${safe(best[0].label)}, ${two(best[1])}` : ""), box.left + x, box.top + y);
  }

  // ---------------------------------------------------------------- controls
  const line = (look, text) => `<span><svg width="26" height="12" aria-hidden="true"><path d="M0 6H26" ${look}/></svg>${text}</span>`;
  $("netKey").innerHTML = Object.entries(KINDS).map(([kind, [name]]) => `<span><svg width="16" height="16" viewBox="-8 -8 16 16" aria-hidden="true">${shape(kind, 5)}</svg>${name}</span>`).join("") +
    line(`stroke="${LINK}" stroke-width="3"`, "Moves together, thicker is stronger") + line(`stroke="${OPPOSITE}" stroke-width="2" stroke-dasharray="6 4"`, "Moves opposite ways") + "<span>A bigger dot has more links</span>";
  setup.boxes("netOwn", "netFrom");
  $("netFromNow").textContent = from().toFixed(2);
  $("netForm").onsubmit = e => e.preventDefault();
  $("netPeriod").onchange = () => { period = $("netPeriod").value; setup.keep("networkPeriod", period); load(); };
  $("netOwn").onchange = () => load();
  $("netFrom").oninput = () => { $("netFromNow").textContent = from().toFixed(2); draw(); };
  $("netFrom").onchange = drawInfo;
  $("netFocus").onchange = () => pick($("netFocus").value);
  $("netZoom").onclick = e => {
    const by = e.target.dataset.zoom;
    if (by) zoomTo(by === "0" ? 1 : view.k * by, ...(picked() < 0 ? [] : at(nodes[picked()])));    // around the picked one
  };
  $("netAdd").onsubmit = e => {
    e.preventDefault();
    const symbol = $("netSymbol").value.trim().toUpperCase();
    $("netSymbol").value = "";
    if (nodes.some(p => p.symbol === symbol)) return pick(symbol);
    change([...new Set([...added, symbol])]).then(() => { if (nodes.some(p => p.symbol === symbol)) pick(symbol); });
  };
  $("netMine").onclick = () => {
    const own = (latestPortfolio?.holdings || []).map(h => h.symbol), more = own.filter(s => !added.includes(s) && !nodes.some(p => p.symbol === s));
    if (!own.length) $("netMsg").textContent = "You don't own any stocks yet.";
    else if (!more.length) $("netMsg").textContent = "Everything you own is on the graph already.";
    else change([...added, ...more]);
  };
  section.onclick = e => {
    const {pick: what, show: chart} = e.target.closest("button")?.dataset || {};
    if (chart) openChart(chart);
    if (what === undefined) return;
    pick(what);
    if (!$("netInfo").contains(e.target)) $("netMain").scrollIntoView({behavior: calmly() ? "auto" : "smooth", block: "nearest"});
  };
  new ResizeObserver(() => {
    if (!data || !box.clientWidth || Math.abs(box.clientWidth - width) < 1) return;
    width = box.clientWidth;
    height = box.clientHeight;
    arrange();
    arranged = `${data.market} ${added} ${width}`;
    draw();
  }).observe(box);
  $("netFromNow").textContent = from().toFixed(2);

  // Reads nothing until someone gets near it on the Market tab, because it takes 14 requests to Yahoo the first time each day
  new IntersectionObserver((seen, observer) => {
    if (!seen.some(s => s.isIntersecting)) return;
    observer.disconnect();
    load();
  }, {rootMargin: "400px"}).observe(section);
  // It uses finished days, so there is something new once a day
  keepFresh($("netBody"), 180, () => load());
  document.addEventListener("autorefresh", () => {
    if (data === null && $("panel-market").classList.contains("open") && $("netMsg").textContent.startsWith("Couldn't")) load();
  });
})();
