{
  const box = document.createElement("section");
  box.innerHTML = `<h2>Valuation football field and short interest</h2>
    <form class="row" style="align-items:flex-end"><label style="display:grid;gap:4px;color:var(--dim)">Ticker<input data-ticker style="color:var(--text)" placeholder="AAPL" required maxlength="12"></label><button>Show</button> <button type="button" class="plain" hidden>Clear</button></form><div></div>`;
  $("panel-research").append(box);
  const out = box.querySelector("div");
  const clear = box.querySelector(".plain"), ticker = box.querySelector("input");
  let latest = 0;    // so a slow reply can't come back after Clear or another ticker
  clear.onclick = () => {
    latest++;
    out.innerHTML = "";
    ticker.value = "";
    clear.hidden = true;
    ticker.focus();
  };
  const LABELS = {dcf: "DCF", comparable: "Comparable companies", dividends: "Dividend discount", residual: "Residual income"};

  const stat = (name, value, note) => `<div><small style="color:var(--dim)">${name}</small><div style="font-size:1.5em;font-weight:700">${value}</div><small>${note}</small></div>`;
  const STATS = '<div data-stats style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px">';

  box.querySelector("form").onsubmit = async e => {
    e.preventDefault();
    out.textContent = "Loading…";
    clear.hidden = false;
    const id = ++latest;
    try {
      const wanted = encodeURIComponent(box.querySelector("input").value.trim());
      const [r, extra] = await Promise.all([api(`/api/valuation/${wanted}`), api(`/api/football-field/${wanted}`).catch(e => ({failed: e.message}))]);
      if (id !== latest) return;
      const m = r.market;
      const known = (v, write) => v == null ? "not available" : write(v);
      out.innerHTML = "<div data-field></div><div data-takeovers></div>";
      const field = out.querySelector("[data-field]");
      const draw = () => drawField(field, r, extra);
      draw();
      takeovers.show(out.querySelector("[data-takeovers]"), r, extra, draw);
      out.insertAdjacentHTML("beforeend", `
        <h3>Short interest</h3>
        ${STATS}
        ${stat("Share of float sold short", known(m.shortPercentOfFloat, v => (v * 100).toFixed(2) + "%"), "of the shares that trade")}
        ${stat("Days to cover", known(m.shortRatio, v => v.toFixed(1)), "at the usual daily volume")}
        ${stat("Shares short", known(m.sharesShort, v => v.toLocaleString()), "a month earlier: " + known(m.sharesShortPriorMonth, v => v.toLocaleString()))}
        </div><div data-short></div>`);
      shortInterest.show(out.querySelector("[data-stats]"), out.querySelector("[data-short]"), r.symbol, stat);
    } catch (error) {
      if (id !== latest) return;
      out.innerHTML = `<p>No football field: <span data-why></span></p><h3>Short interest</h3>${STATS}</div><div data-short></div>`;    // which funds have too
      out.querySelector("[data-why]").textContent = error.message;
      shortInterest.show(out.querySelector("[data-stats]"), out.querySelector("[data-short]"), ticker.value.trim().toUpperCase(), stat);
    }
  };

  function drawField(field, r, extra) {
    const m = r.market, rows = [], missing = [];
    for (const x of r.models) {
      if (!LABELS[x.model]) continue;
      const values = (x.grid ? x.grid.cells.flat() : [x.low, x.high, x.value]).filter(v => v != null);
      if (values.length) rows.push([LABELS[x.model], Math.min(...values), Math.max(...values)]);
      else missing.push([LABELS[x.model], x.missing || "It gives no value."]);
    }
    for (const [name, x] of [["Its own past multiples", extra.history], ["Takeovers you added", extra.takeovers]]) {
      if (x?.low != null) rows.push([name, x.low, x.high]);
      else missing.push([name, x?.missing || extra.failed]);
    }
    rows.push(["52-week trading range", m.fiftyTwoWeekLow, m.fiftyTwoWeekHigh], ["Analyst targets", m.targetLowPrice, m.targetHighPrice]);
    const shown = rows.filter(([, low, high]) => low != null && high != null);
    field.innerHTML = `<p>${r.symbol} now: <b style="color:var(--act)">$${r.price.toFixed(2)}</b> (dashed line). Scroll sideways to see the rest.</p>
      <div style="display:flex"><div data-names style="flex:0 0 170px;color:var(--dim)"></div><div data-plot style="flex:1;min-width:0;overflow-x:auto"></div></div>`;
    const plot = field.querySelector("[data-plot]");
    const view = plot.clientWidth || 800;
    const near = shown.filter(([, low]) => low <= r.price * 3).flatMap(([, low, high]) => [low, high]);
    const half = Math.max(...near.map(v => Math.abs(v - r.price)), r.price * 0.2) * 1.25;
    const scale = view / (half * 2), min = r.price - half;
    const max = Math.max(r.price + half, ...shown.map(([, , high]) => high + 110 / scale));
    const ROW = 56, H = shown.length * ROW, W = (max - min) * scale;
    const at = v => (v - min) * scale;
    const usd = v => "$" + v.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
    const text = (x, y, anchor, words, fill = "var(--text)") => `<text x="${x}" y="${y}" text-anchor="${anchor}" fill="${fill}" font-size="15">${words}</text>`;
    const unit = 10 ** Math.floor(Math.log10(half / 2));
    const step = unit * [1, 2, 5, 10].find(n => n * unit >= half / 2);
    let grid = "";
    for (let v = Math.ceil(Math.max(min, 0) / step) * step; v <= max; v += step) {
      grid += text(at(v), H + 22, "middle", usd(v), "var(--dim)");
    }
    grid += shown.map((_, i) => `<line x1="0" x2="${W}" y1="${i * ROW + ROW / 2}" y2="${i * ROW + ROW / 2}" stroke="var(--line)"/>`).join("") +
      `<line x1="0" x2="${W}" y1="${H}" y2="${H}" stroke="var(--line)" stroke-width="4"/>`;
    const bars = shown.map(([, low, high], i) => {
      const y = i * ROW + 14, mid = y + 19, left = at(low), right = at(high);
      return `<rect x="${left}" y="${y}" width="${Math.max(right - left, 3)}" height="28" rx="3" fill="#5b8def"/>` +
        text(left - 8, mid, "end", usd(low)) + text(right + 8, mid, "start", usd(high));
    }).join("");
    const price = `<line x1="${at(r.price)}" x2="${at(r.price)}" y1="0" y2="${H}" stroke="var(--act)" stroke-width="4" stroke-dasharray="14 9"/>`;
    field.querySelector("[data-names]").innerHTML = shown.map(([name]) => `<div style="height:${ROW}px;line-height:${ROW}px">${name}</div>`).join("");
    plot.innerHTML = `<svg width="${W}" height="${H + 30}" style="display:block" role="img" aria-label="${shown.map(([n, l, h]) => `${n}: ${usd(l)} to ${usd(h)}`).join(", ")}">${grid}${bars}${price}</svg>`;
    plot.scrollLeft = at(r.price) - view / 2;
    if (missing.length) {
      const note = Object.assign(document.createElement("div"), {className: "hint"});
      note.append(...missing.map(([name, why]) => Object.assign(document.createElement("p"), {textContent: `${name} isn't on the chart: ${why}`})));
      field.append(note);
    }
  }
}
