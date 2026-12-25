// What a stock does after its earnings reports. Uses $, api, money, tone, current, addClear and goToTab from index.html, and stock.js's buttons.
(() => {
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #re label{display:grid;gap:4px;color:var(--dim)}
      #re{align-items:end}
      #reSymbol{color:var(--text)}
      #reMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #reOut h3{font-size:14px;margin:22px 0 8px;padding-top:14px;border-top:1px solid var(--line)}
      #reOut .dim,#reOut small{color:var(--dim)}
      #reOut small{display:block;font-size:12px}
      #reOut p{margin:8px 0;max-width:90ch}
      #reStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 32px;margin:12px 0}
      #reStats span:not(.up,.down){color:var(--dim)}
      #reStats b{display:block;font-size:20px;font-weight:600}
      #reGroups,#reReports{min-width:760px}
      #reGroups td,#reReports td{vertical-align:top;white-space:nowrap}
      #rePlot{position:relative}
      #rePlot svg{display:block;width:100%;height:240px}
      #rePlot svg:focus-visible{outline:2px solid var(--act)}
      #rePlot text{fill:var(--dim);font-size:12px}
      #rePlot text.name{fill:var(--text)}
    </style>
    <h2>Earnings reactions</h2>
    <p>Shows how a stock moved in the days and weeks after past reports, and how much more it swings then.</p>
    <form id="re" class="row">
      <label>Company or ticker<input id="reSymbol" data-for="company" data-ticker required placeholder="Company or ticker"></label>
      <button>Show reactions</button>
    </form>
    <div id="reMsg" role="status"></div>
    <div id="reOut" hidden>
      <div id="reHead"></div>
      <div id="reBody">
        <div id="reStats"></div>
        <p id="reLink"></p>
        <h3>Average move after a report</h3>
        <div class="scroll" tabindex="0" role="region" aria-label="Average move after a report"><table id="reGroups"></table></div>
        <div id="rePlotBox"><h3>Average path next to the S&amp;P 500</h3><div id="reKey" class="key"></div><div id="rePlot"></div></div>
        <h3 id="reListTitle">Every report</h3>
        <div class="scroll" tabindex="0" role="region" aria-labelledby="reListTitle"><table id="reReports"></table></div>
      </div>
      <p id="reNote" class="note dim"></p>
    </div>`;
  $("panel-research").append(section);

  const stat = (name, value, detail) => `<div><span>${name}</span><b>${value}</b>${detail}</div>`;
  const LINES = {beat: ["After beats", "var(--up)", ""], miss: ["After misses", "var(--down)", "6 4"]};    // dashes, so color isn't the only sign
  let latest = 0, shown = null;    // latest: so an older, slower reply can't replace a newer one

  function drawPlot() {
    const lines = Object.entries(shown.paths).filter(([, p]) => p);
    $("rePlotBox").hidden = !lines.length;
    if (!lines.length) return;
    const width = Math.max($("rePlot").clientWidth, 300), height = 240, left = 52, right = 96, top = 10, bottom = 38;
    const values = lines.flatMap(([, p]) => p.line), points = shown.before + shown.after + 1;
    const rough = (Math.max(...values, 0) - Math.min(...values, 0) || 0.01) / 4, power = 10 ** Math.floor(Math.log10(rough));
    const step = [1, 2, 2.5, 5, 10].map(n => n * power).find(n => n >= rough);
    const low = Math.floor(Math.min(...values, 0) / step) * step, high = Math.ceil(Math.max(...values, 0) / step) * step;
    const x = i => left + i / (points - 1) * (width - left - right), y = v => top + (high - v) / (high - low) * (height - top - bottom);
    const digits = step * 100 % 1 > 1e-6 ? step * 1000 % 1 > 1e-6 ? 2 : 1 : 0;
    let svg = "";
    for (let i = 0; low + i * step <= high + step / 2; i++) {
      const v = low + i * step;
      svg += `<line x1="${left}" x2="${width - right}" y1="${y(v)}" y2="${y(v)}" stroke="var(--${Math.abs(v) < 1e-9 ? "edge" : "grid"})"/><text x="${left - 8}" y="${y(v) + 4}" text-anchor="end">${Math.abs(v) < 1e-9 ? "0" : `${v < 0 ? "−" : "+"}${Math.abs(v * 100).toFixed(digits)}`}%</text>`;
    }
    svg += `<line x1="${x(shown.before)}" x2="${x(shown.before)}" y1="${top}" y2="${height - bottom}" stroke="var(--dim)" stroke-dasharray="2 3"/>`;
    const named = [-10, -5, 0, 5, 10, 15, 20];
    svg += plotBox(left, top, width - right, height - bottom, named.map(at => x(at + shown.before)));
    for (const at of named)
      svg += `<text x="${x(at + shown.before)}" y="${height - 20}" text-anchor="middle">${at === 0 ? "Report" : at < 0 ? `−${-at}` : `+${at}`}</text>`;
    svg += `<text x="${x((points - 1) / 2)}" y="${height - 4}" text-anchor="middle">Trading days before and after</text>`;
    const ends = lines.map(([name, p]) => ({name, y: y(p.line.at(-1)) + 4})).sort((a, b) => a.y - b.y);
    if (ends.length === 2 && ends[1].y - ends[0].y < 15) ends[1].y = ends[0].y + 15;
    for (const [name, p] of lines) {
      const [title, color, dash] = LINES[name];
      svg += `<polyline points="${p.line.map((v, i) => `${x(i)},${y(v)}`).join(" ")}" fill="none" stroke="${color}" stroke-width="2" stroke-dasharray="${dash}" stroke-linejoin="round"/>
        <text class="name" x="${width - right + 8}" y="${ends.find(e => e.name === name).y}">${title}</text>`;
    }
    $("rePlot").innerHTML = `<svg viewBox="0 0 ${width} ${height}" tabindex="0" role="img" aria-label="Average path of the stock minus the S&amp;P 500, from ${shown.before} trading days before a report to ${shown.after} after. The arrow keys move through the days.">${svg}<line id="reCross" y1="${top}" y2="${height - bottom}" stroke="var(--text)" visibility="hidden"/></svg>`;
    $("reKey").innerHTML = lines.map(([name, p]) => `<span><svg width="26" height="10" viewBox="0 0 26 10"><line x1="0" x2="26" y1="5" y2="5" stroke="${LINES[name][1]}" stroke-width="2" stroke-dasharray="${LINES[name][2]}"/></svg>${LINES[name][0]}, ${p.count} reports</span>`).join("");
    const {symbol, before} = shown;
    graphs.add($("rePlot"), () => ({title: `${symbol} around its earnings reports, against the S&P 500`, symbols: [symbol], y: "Average move minus that of the S&P 500, %", x: "Trading days from the last close before the report", source: "Yahoo Finance", plot: lines.map((_, i) => i + 1),
      columns: [["Trading days from the report", "number"], ...lines.map(([name, p]) => [`${LINES[name][0]} (${p.count} reports)`, "yield"])], rows: () => Array.from({length: points}, (_, i) => [i - before, ...lines.map(([, p]) => p.line[i])])}));
    const el = $("rePlot").firstChild;
    let at = shown.before;
    const show = i => {
      at = Math.min(Math.max(i, 0), points - 1);
      const away = at - shown.before;
      $("reCross").setAttribute("x1", x(at));
      $("reCross").setAttribute("x2", x(at));
      $("reCross").setAttribute("visibility", "visible");
      const box = el.getBoundingClientRect(), high = Math.min(...lines.map(([, p]) => y(p.line[at])));
      showBubble(`<b>${away === 0 ? "Last close before the report" : `Trading day ${away < 0 ? "−" : "+"}${Math.abs(away)}`}</b>` + lines.map(([name, p]) => `${LINES[name][0]} ${change(p.line[at])}`).join("<br>"), box.left + x(at) * box.width / width, box.top + high * box.height / height - 4);
    };
    const hide = () => { hideBubble(); $("reCross").setAttribute("visibility", "hidden"); };
    el.onmousemove = e => show(Math.round((e.offsetX * width / el.clientWidth - left) / (width - left - right) * (points - 1)));
    el.onmouseleave = hide;
    el.onfocus = () => show(at);
    el.onblur = hide;
    el.onkeydown = e => {
      const move = {ArrowLeft: -1, ArrowRight: 1}[e.key];
      if (!move) return;
      e.preventDefault();
      show(at + move);
    };
  }

  function draw(r) {
    $("reHead").textContent = r.name === r.symbol ? r.symbol : `${r.name} (${r.symbol})`;
    $("reOut").hidden = false;    // before the chart, which needs its width
    const v = r.volatility, all = r.groups.all;
    $("reBody").hidden = !v;
    const source = `Source: Yahoo Finance, downloaded ${new Date(r.checked_at * 1000).toLocaleString()}. Prices up to the close of ${day(r.price_date)}.`;
    if (!v) return $("reNote").textContent = `There are no past reports with prices to measure. ${source}`;
    $("reStats").innerHTML =
      stat("Typical move on a report", pct(v.on_report), `up or down, about ${money(r.price * v.on_report)} at the latest price`) +
      stat("Compared with a normal day", v.times == null ? "n/a" : `${v.times.toFixed(1)}×`, v.usual == null ? "" : `It usually moves ${pct(v.usual)}`) +
      stat("Biggest moves", `${v.biggest_up ? change(v.biggest_up.move) : "n/a"} / ${v.biggest_down ? change(v.biggest_down.move) : "n/a"}`, [v.biggest_up, v.biggest_down].filter(Boolean).map(m => day(m.date)).join(" and ")) +
      (v.before == null ? "" : stat("Volatility, 20 days before and after", `${pct(v.before)} / ${pct(v.after)}`, "a year, without the report day itself"));
    const k = r.link && r.link.value;
    $("reLink").textContent = k == null ? "" : k > 0.4 ? `Bigger surprises usually came with bigger moves in the same direction (correlation ${k.toFixed(2)} over ${r.link.count} reports).`
      : k < -0.4 ? `Bigger surprises often came with a move the other way (correlation ${k.toFixed(2).replace("-", "−")} over ${r.link.count} reports).`
      : `The size of the surprise said little about the move (correlation ${k.toFixed(2).replace("-", "−")} over ${r.link.count} reports). Guidance for the coming quarters often matters more.`;
    const names = {1: "First day", 5: "5 days", 20: "20 days", 60: "60 days"};
    const cell = g => g.count ? `<td>${change(g.average)}<small>${g.up} of ${g.count} up</small><small>${g.beyond == null ? "" : `${change(g.beyond)} against the S&amp;P`}</small></td>` : "<td>n/a</td>";
    $("reGroups").innerHTML = `<tr><th>Reports</th>${r.horizons.map(n => `<th>${names[n]}</th>`).join("")}</tr>` +
      [["All reports", all], ["Beat expectations", r.groups.beat], ["Missed expectations", r.groups.miss]].map(([name, g]) =>
        `<tr><td>${name}<small>${g.count} report${g.count === 1 ? "" : "s"}${g.count && g.count < 5 ? ", too few to say much" : ""}</small></td>${r.horizons.map(n => cell(g[n])).join("")}</tr>`).join("");
    drawPlot();
    const sign = {beat: "▲ beat", miss: "▼ missed", met: "matched"};
    $("reReports").innerHTML = `<tr><th>Reported</th><th>Profit per share</th><th>Overnight</th><th>Rest of that day</th>${r.horizons.map(n => `<th>${names[n]}</th>`).join("")}</tr>` + r.reports.map(e =>
      `<tr><td>${day(e.date)}<small>${{before: "before the open", after: "after the close", during: "during the day", unknown: "time not known"}[e.timing]}</small></td>
        <td>${e.actual.toFixed(2)}<small>${e.result ? `${sign[e.result]}${e.surprise ? ` by ${pct(Math.abs(e.surprise))}` : ""}` : "no estimate"}</small></td><td>${change(e.gap)}</td><td>${change(e.rest)}</td>${r.horizons.map(n => `<td>${change(e.moves[n])}</td>`).join("")}</tr>`).join("");
    $("reNote").textContent = [source, "Every move is measured from the last close before the news. When the time isn't known, the first day covers both days the news could have moved.",
      !r.market && "The S&P 500's prices are unavailable right now, so the comparison is missing.",
      "Sales surprises are in Earnings analysis above. These are averages of a few past reports, not a forecast of the next one."].filter(Boolean).join(" ");
  }

  function clear() {
    latest++;
    shown = null;
    $("reOut").hidden = true;
    $("reMsg").textContent = "";
  }

  $("re").onsubmit = async e => {
    e.preventDefault();
    clear();
    const id = latest;
    $("reMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/reactions/${encodeURIComponent($("reSymbol").value.trim().toUpperCase())}`);
      if (id !== latest) return;
      shown = r;
      draw(r);
      $("reMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("reMsg").textContent = e.message;
    }
  };

  keepFresh($("reOut"), 60, async () => {
    const id = latest, r = await api(`/api/reactions/${encodeURIComponent(shown.symbol)}`);
    return id === latest && (() => draw(shown = r));
  }, $("reMsg"));

  let width = 0;
  new ResizeObserver(() => {
    if (!shown?.volatility || $("rePlot").clientWidth === width) return;
    width = $("rePlot").clientWidth;
    drawPlot();
  }).observe($("rePlot"));

  addClear($("re").querySelector("button"), $("reOut"), $("reMsg"), clear);
  $("reSymbol").oninput = clear;

  const button = Object.assign(document.createElement("button"), {id: "stockReactions", textContent: "See how it reacts to earnings", className: "plain"});
  button.onclick = () => {
    $("reSymbol").value = current;
    goToTab("research");
    bringUp(section, {behavior: "smooth"});
    $("re").requestSubmit();
  };
  $("stockTest").parentElement.append(button);
  // Funds don't report earnings. stock.js hides its DCF button for them.
  const hide = () => button.hidden = $("stockDcf").hidden;
  new MutationObserver(hide).observe($("stockDcf"), {attributes: true, attributeFilter: ["hidden"]});
  hide();
})();
