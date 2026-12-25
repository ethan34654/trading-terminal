// The Company research section: one ticker box and a tab for each part. statements.js, estimates.js, calls.js, ownership.js,
// filings.js, peers.js, debt.js and credit.js add the parts with companyResearch.add. Uses $, api, tone, current, goToTab and addClear from index.html.
const companyResearch = (() => {
  const section = document.createElement("section");
  section.id = "co";
  section.innerHTML = `
    <style>
      :is(#co,.coPart) [hidden]{display:none}
      :is(#co,.coPart) :is(.dim,small){color:var(--dim)}
      :is(#co,.coPart) small{display:block;font-size:12px;font-weight:400}
      #coMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #coName{font-size:18px;margin:4px 0 10px}
      .coPart{border-top:1px solid var(--line);margin-top:14px;padding-top:14px}
      .coPart h3{font-size:14px;margin:26px 0 8px;padding-top:16px;border-top:1px solid var(--line)}
      .coPart>h3:first-child,.coPart .first{margin-top:0;padding-top:0;border-top:0}
      .coPart p{margin:8px 0;max-width:90ch}
      .coPart .bar{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;margin-bottom:12px}
      .coStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px 32px;margin:0 0 4px}
      .coStats b{display:block;font-size:20px;font-weight:600}
      .coPart .wide{overflow-x:auto}
      .coPart td{vertical-align:top}
      .coPart td:not(:first-child){white-space:nowrap}
      .coPart .group th{text-align:left;color:var(--text);font-weight:600;padding-top:18px}
      .coPart .names :is(th,td):nth-child(2),.coPart .names :is(th,td):nth-child(4){text-align:left}
      .coBars svg{display:block;width:100%;height:200px}
      .coBars text{fill:var(--dim);font-size:12px}
      .coBars .value{fill:var(--text)}
      .coFoot{margin-top:16px!important;color:var(--dim);font-size:12px}
    </style>
    <h2>Company research</h2>
    <p>Financial statements, analyst estimates, earnings calls, owners and SEC filings of one company, how it compares with its industry and competitors, how well it can carry its debt, and how likely it is to default.</p>
    <form id="coForm" class="row">
      <label>Company or ticker<input id="coSymbol" data-for="company" data-ticker required></label>
      <button>Show company</button>
    </form>
    <div id="coMsg" role="status"></div>
    <div id="coOut" hidden>
      <div id="coName"></div>
      <div class="picks" id="coTabs" role="tablist" aria-label="Parts of company research"></div>
    </div>`;
  $("panel-research").prepend(section);

  const parts = new Map();    // key -> {tab, box, draw, address, symbol, data}
  let symbol = null, open = null;
  let round = 0;              // so a reply for an earlier company is dropped

  const day = (iso, part = {month: "short", day: "numeric", year: "numeric"}) => new Date(iso.length === 7 ? iso + "-01T00:00" : iso.length > 10 ? iso : iso + "T00:00").toLocaleDateString("en-US", part);
  const none = '<span class="dim">n/a</span>';
  const pct = (n, digits = 1) => n == null ? none : `${n < 0 ? "−" : ""}${(Math.abs(n) * 100).toFixed(digits)}%`;
  const change = n => n == null ? none : Math.abs(n) < 0.0005 ? "0.0%" : `<span class="${tone(n)}">${n > 0 ? "+" : ""}${pct(n)}</span>`;
  // Always 3 digits or more, as 1.16B, 45.8B and 416.2B, so numbers below each other line up
  const compact = n => {
    if (n == null) return none;
    const size = Math.abs(n), digits = size < 1000 ? 0 : String(Math.trunc(size)).length % 3 === 1 ? 2 : 1;
    return (n < 0 ? "−" : "") + size.toLocaleString("en-US", {notation: "compact", minimumFractionDigits: digits, maximumFractionDigits: digits});
  };

  // The parts find their own elements by data-id
  const within = box => id => box.querySelector(`[data-id="${id}"]`);

  // Buttons of which one is chosen. options: [[key, name], ...]
  function pick(box, label, options, chosen, onpick) {
    box.className = "picks";
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", label);
    box.replaceChildren(...options.map(([key, name]) => {
      const b = Object.assign(document.createElement("button"), {type: "button", textContent: name});
      b.ariaPressed = key === chosen;
      b.onclick = () => {
        [...box.children].forEach(other => other.ariaPressed = other === b);
        onpick(key);
      };
      return b;
    }));
  }

  // One series of bars, oldest first, each with its value above it. points: [[label, value or null], ...]
  // color: for amounts that are neither good nor bad. Without it, bars are green above zero and red below
  // about: what it shows, for graphs.add, with kind: that of the values, and at: [the name and kind of the places, the places if they aren't the labels]
  function bars(box, points, write, title, color, about) {
    if (about) {
      const {kind = "number", at: [place, places] = [["Period", "text"]], ...rest} = about;
      graphs.add(box, () => points.some(p => p[1] != null) ? {title, chart: "column", x: place[0], ...rest, columns: [place, [rest.name || rest.y, kind]], rows: () => points.map(([label, v], i) => [places ? places[i] : label, v])} : null);
    }
    box.className = "coBars";
    const draw = () => {
      const width = Math.max(box.clientWidth, 280), height = 200, top = 22, bottom = 24;
      const values = points.map(p => p[1] ?? 0), {ticks, high, low} = roundTicks(Math.min(0, ...values), Math.max(0, ...values)), names = ticks.map(v => write(v));
      const left = Math.max(...names.map(n => n.length)) * 7 + 14;
      const room = height - top - bottom - (low < 0 ? 16 : 0), scale = room / (high - low), zero = top + high * scale;
      const slot = (width - left) / points.length, wide = Math.min(56, slot * 0.6);
      const every = Math.ceil(58 / slot);    // so the labels don't run into each other
      box.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${safe(title)}. ${points.map(([l, v]) => `${l}: ${v == null ? "not available" : write(v)}`).join(", ").replace(/<[^>]*>/g, "")}">` + plotBox(left, 1, width - 1, height - bottom, points.map((_, i) => left + slot * i), ticks.map(v => zero - v * scale)) +
        ticks.map((v, i) => `<text x="${left - 8}" y="${zero - v * scale + 4}" text-anchor="end">${names[i]}</text>`).join("") +
        points.map(([label, v], i) => {
          const x = left + slot * (i + 0.5), size = Math.abs(v ?? 0) * scale, up = (v ?? 0) >= 0, y = up ? zero - size : zero;
          const r = Math.min(4, size, wide / 2), from = x - wide / 2;
          const shape = up ? `M${from} ${zero}V${y + r}q0 ${-r} ${r} ${-r}h${wide - 2 * r}q${r} 0 ${r} ${r}V${zero}z` : `M${from} ${zero}V${zero + size - r}q0 ${r} ${r} ${r}h${wide - 2 * r}q${r} 0 ${r} ${-r}V${zero}z`;
          const said = (points.length - 1 - i) % every === 0, at = Math.max(left + 28, Math.min(x, width - 28));    // so the outer labels aren't cut off
          return `<g><title>${safe(label)}: ${v == null ? "not available" : write(v)}</title><rect x="${left + slot * i}" y="0" width="${slot}" height="${height}" fill="transparent"/>` +
            (v ? `<path d="${shape}" fill="${color || `var(--${up ? "up" : "down"})`}"/>` : "") +
            (said ? `<text class="value" x="${at}" y="${up ? y - 6 : zero + size + 14}" text-anchor="middle">${v == null ? "n/a" : write(v)}</text><text x="${at}" y="${height - 5}" text-anchor="middle">${safe(label)}</text>` : "") + "</g>";
        }).join("") + `<line x1="${left}" x2="${width}" y1="${zero}" y2="${zero}" stroke="var(--dim)"/></svg>`;
    };
    draw();
    box.resized?.disconnect();
    let last = box.clientWidth;
    box.resized = new ResizeObserver(() => {
      if (!box.clientWidth || box.clientWidth === last) return;
      last = box.clientWidth;
      draw();
    });
    box.resized.observe(box);
  }

  function foot(r, more = "") {
    return `<p class="coFoot">Source: ${safe(r.source)}.${r.downloaded ? ` Downloaded ${new Date(r.downloaded).toLocaleString("en-US", {dateStyle: "medium", timeStyle: "short"})}.` : ""} ${more}</p>`;
  }

  async function show(key) {
    open = key;
    for (const [k, p] of parts) {
      p.tab.ariaSelected = k === key;
      p.tab.tabIndex = k === key ? 0 : -1;
      p.box.hidden = k !== key;
    }
    const part = parts.get(key), id = round, wanted = symbol;
    if (!wanted || part.symbol === wanted) return;    // already there or on its way
    part.symbol = wanted;
    part.data = null;
    part.box.innerHTML = '<p class="dim" role="status">Loading…</p>';
    try {
      const r = await api(part.address(wanted));
      if (id !== round) return;
      $("coName").innerHTML = `<b>${safe(r.name)}</b>${r.name === r.symbol ? "" : ` <span class="dim">${r.symbol}</span>`}`;
      part.data = r;
      part.box.replaceChildren();
      part.draw(part.box, r, within(part.box));
    } catch (e) {
      if (id !== round) return;
      part.symbol = null;    // choosing the tab again asks again
      part.box.innerHTML = `<p role="status">${safe(e.message)}</p>`;
    }
  }

  // address: where the part's data is, if that isn't just its key
  function add(key, name, draw, address = wanted => `/api/company/${encodeURIComponent(wanted)}/${key}`) {
    const tab = Object.assign(document.createElement("button"), {type: "button", id: `coTab-${key}`, textContent: name, role: "tab"});
    const box = Object.assign(document.createElement("div"), {id: `coPart-${key}`, className: "coPart", hidden: true, role: "tabpanel"});
    tab.setAttribute("aria-controls", box.id);
    box.setAttribute("aria-labelledby", tab.id);
    tab.onclick = () => { setup.keep("companyPart", key); show(key); };
    $("coTabs").append(tab);
    $("coOut").append(box);
    parts.set(key, {tab, box, draw, address, symbol: null});
    if (!open || key === setup.read("companyPart", "")) open = key;
  }

  $("coTabs").onkeydown = e => {
    const tabs = [...$("coTabs").children], at = tabs.indexOf(e.target);
    const to = {ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: -1}[e.key];
    if (to === undefined || at < 0) return;
    e.preventDefault();
    const tab = tabs.at(to % tabs.length);
    tab.click();
    tab.focus();
  };

  function clear() {
    round++;
    symbol = null;
    parts.forEach(p => { p.symbol = p.data = null; p.box.replaceChildren(); });
    $("coOut").hidden = true;
    $("coMsg").textContent = "";
  }

  // Drawn again only if something changed, and not while you are typing in it
  const facts = r => JSON.stringify({...r, downloaded: null});
  keepFresh($("coOut"), 60, async () => {
    const id = round, part = parts.get(open), wanted = symbol;
    if (!wanted || part.symbol !== wanted || !part.data) return;
    const r = await api(part.address(wanted));
    if (id !== round || part !== parts.get(open) || facts(r) === facts(part.data) || part.box.contains(document.activeElement) && document.activeElement.matches("input")) return;
    return () => {
      part.data = r;
      part.box.replaceChildren();
      part.draw(part.box, r, within(part.box));
    };
  }, $("coMsg"));

  $("coForm").onsubmit = e => {
    e.preventDefault();
    clear();
    symbol = $("coSymbol").value.trim().toUpperCase();
    $("coName").innerHTML = `<b>${safe(symbol)}</b>`;
    $("coOut").hidden = false;
    $("coMsg").textContent = "";
    show(open);
  };
  addClear($("coForm").querySelector("button"), $("coOut"), $("coMsg"), clear);
  $("coSymbol").oninput = clear;
  setup.open("research", $("coForm"), "coSymbol", $("coOut"));

  // Opens a company here from anywhere on the page, as companyResearch.open("AAPL", "filings")
  function openCompany(wanted, key = open) {
    $("coSymbol").value = wanted;
    open = key;
    goToTab("research");
    section.scrollIntoView({behavior: "smooth"});
    $("coForm").requestSubmit();
  }

  const button = Object.assign(document.createElement("button"), {type: "button", className: "plain", textContent: "Financials, analysts, owners and filings"});
  button.onclick = () => openCompany(current);
  $("stockDcf").before(button);
  const forFunds = () => button.hidden = $("stockDcf").hidden;    // stock.js hides that one for funds, which have none of this
  new MutationObserver(forFunds).observe($("stockDcf"), {attributes: true, attributeFilter: ["hidden"]});
  forFunds();

  return {add, open: openCompany, safe, day, pct, change, compact, none, pick, bars, foot};
})();
