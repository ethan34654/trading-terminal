{
  const box = document.createElement("section");
  box.innerHTML = `<h2>Valuation football field and short interest</h2>
    <form class="row" style="align-items:flex-end"><label style="display:grid;gap:4px;color:var(--dim)">Ticker<input data-ticker style="color:var(--text)" placeholder="AAPL" required maxlength="12"></label><button>Show</button> <button type="button" class="plain" hidden>Clear</button></form><div></div>`;
  $("panel-research").append(box);
  const out = box.querySelector("div");
  const clear = box.querySelector(".plain"), ticker = box.querySelector("input");
  clear.onclick = () => {
    out.innerHTML = "";
    ticker.value = "";
    clear.hidden = true;
    ticker.focus();
  };
  const LABELS = {dcf: "DCF", comparable: "Comparable companies", dividends: "Dividend discount", residual: "Residual income"};

  box.querySelector("form").onsubmit = async e => {
    e.preventDefault();
    out.textContent = "Loading…";
    clear.hidden = false;
    try {
      const r = await api(`/api/valuation/${encodeURIComponent(box.querySelector("input").value.trim())}`);
      const m = r.market, rows = [];
      for (const x of r.models) {
        if (!LABELS[x.model]) continue;
        const values = (x.grid ? x.grid.cells.flat() : [x.low, x.high, x.value]).filter(v => v != null);
        if (values.length) rows.push([LABELS[x.model], Math.min(...values), Math.max(...values)]);
      }
      rows.push(["52-week trading range", m.fiftyTwoWeekLow, m.fiftyTwoWeekHigh], ["Analyst targets", m.targetLowPrice, m.targetHighPrice]);
      const known = (v, write) => v == null ? "not available" : write(v);
      const shown = rows.filter(([, low, high]) => low != null && high != null);
      out.innerHTML = `<p>${r.symbol} now: <b style="color:var(--act)">$${r.price.toFixed(2)}</b> (dashed line). Scroll sideways to see the rest.</p>
        <div style="display:flex"><div data-names style="flex:0 0 170px;color:var(--dim)"></div><div data-plot style="flex:1;min-width:0;overflow-x:auto"></div></div>`;
      const plot = out.querySelector("[data-plot]");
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
      out.querySelector("[data-names]").innerHTML = shown.map(([name]) => `<div style="height:${ROW}px;line-height:${ROW}px">${name}</div>`).join("");
      plot.innerHTML = `<svg width="${W}" height="${H + 30}" style="display:block" role="img" aria-label="${shown.map(([n, l, h]) => `${n}: ${usd(l)} to ${usd(h)}`).join(", ")}">${grid}${bars}${price}</svg>`;
      plot.scrollLeft = at(r.price) - view / 2;
      const stat = (name, value, note) => `<div><small style="color:var(--dim)">${name}</small><div style="font-size:1.5em;font-weight:700">${value}</div><small>${note}</small></div>`;
      out.insertAdjacentHTML("beforeend", `
        <h3>Short interest</h3>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px">
        ${stat("Share of float sold short", known(m.shortPercentOfFloat, v => (v * 100).toFixed(2) + "%"), "of the shares that trade")}
        ${stat("Days to cover", known(m.shortRatio, v => v.toFixed(1)), "at the usual daily volume")}
        ${stat("Shares short", known(m.sharesShort, v => v.toLocaleString()), "a month earlier: " + known(m.sharesShortPriorMonth, v => v.toLocaleString()))}
        </div>`);
    } catch (error) {
      out.textContent = error.message;
    }
  };
}
