// World indexes in the Market tab. Uses $, api, change, clock, day, pct, safe, table and tone from index.html, and marketHeat from market.js.
(() => {
  const DAY_FULL = 2;    // the move in percent that gets the full color, as for a sector's day
  const panel = $("panel-market"), section = document.createElement("section");
  section.id = "world";
  section.innerHTML = `
    <style>
      #worldBody{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px 28px}
      #worldBody[hidden]{display:none}
      @media (max-width:1239px){#worldBody{grid-template-columns:minmax(0,1fr)}}
      #worldBody>div{container-type:inline-size;min-width:0}
      #worldBody h3{display:flex;justify-content:space-between;align-items:baseline;margin:6px 0}
      #worldBody h3 span{color:var(--dim);font-size:12px;font-weight:400}
      #worldBody :is(th,td):not(:first-child){white-space:nowrap}
      #worldBody small{display:block;color:var(--dim)}
      #worldBody small.on::before{content:"";display:inline-block;width:6px;height:6px;margin-right:5px;border-radius:50%;background:var(--up);vertical-align:1px}
      #worldBody svg{display:block;width:72px;height:24px;margin-left:auto;overflow:visible}
      #worldMsg:not(:empty){margin:8px 0}
      @container (max-width:540px){#worldBody .extra{display:none}}
      @container (max-width:430px){#worldBody .line{display:none}}
    </style>
    <h2>World indexes</h2>
    <div id="worldMsg" role="status">Loading the world's stock indexes…</div>
    <div id="worldBody" hidden></div>
    <div class="note"><p>The 1 day change is that of each market's latest trading day, compared with the close before. A green dot means the market is open now. Otherwise you see the date of its latest prices.</p>
      <p>Prices come from Yahoo and can be 15 to 20 minutes late. Every change is in the index's own currency. Dividends don't count, except in the DAX, so the DAX looks a few percent a year stronger next to the others than it was. The small line shows the past year.</p></div>`;
  $("marketBody").before(section);

  function line(row) {
    if (!row.line.length) return "";
    const low = Math.min(...row.line), high = Math.max(...row.line), last = row.line.length - 1;
    const points = row.line.map((v, i) => `${(i / last * 72).toFixed(1)},${(22 - (v - low) / (high - low || 1) * 20).toFixed(1)}`).join(" ");
    return `<svg viewBox="0 0 72 24" aria-hidden="true"><polyline points="${points}" fill="none" stroke="var(--${row.year >= 0 ? "up" : "down"})" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
  }
  const level = n => n.toLocaleString("en-US", {minimumFractionDigits: n < 10000 ? 2 : 0, maximumFractionDigits: n < 10000 ? 2 : 0});
  const cells = row => `<tr><td>${safe(row.name)}<small class="${row.open ? "on" : ""}">${safe(row.place)}${row.open ? ", open" : `, ${day(row.date, {month: "short", day: "numeric"})}`}</small></td>
    <td class="line">${line(row)}</td><td>${level(row.price)}</td>${marketHeat(row.day, DAY_FULL)}
    <td class="extra">${change(row.month)}</td><td>${change(row.ytd)}</td><td class="extra">${change(row.year)}</td></tr>`;
  // table() writes plain headings, and these columns come and go with the room there is
  const head = `<tr><th>Index</th><th class="line">Past year</th><th>Level</th><th>1 day</th><th class="extra">1 month</th><th>This year</th><th class="extra">1 year</th></tr>`;

  function draw(r) {
    $("worldBody").hidden = false;
    $("worldBody").innerHTML = r.regions.filter(g => g.indexes.length).map(({name, indexes}) =>
      `<div><h3>${name}<span>${indexes.filter(i => i.day > 0).length} of ${indexes.length} rising</span></h3><table>${head}${indexes.map(cells).join("")}</table></div>`).join("");
    graphs.add($("worldBody"), () => ({title: "World indexes", y: "Change in the index's own currency, %", chart: "bar", plot: [3], source: "Yahoo Finance",
      columns: [["Index", "text"], ["Region", "text"], ["Level", "price"], ["1 day", "points"], ["1 month", "change"], ["This year", "change"], ["1 year", "change"], ["Place", "text"], ["Prices of", "date"]], rows: () => r.regions.flatMap(g => g.indexes.map(i => [i.name, g.name, i.price, i.day, i.month, i.ytd, i.year, i.place, i.date]))}));
    $("worldMsg").textContent = [r.missing.length && `Yahoo has no price for ${r.missing.join(", ")} right now.`, r.failed && "Some past prices didn't arrive, so their changes are missing."].filter(Boolean).join(" ");
  }

  let latest = 0, loaded = false;    // latest: so an older, slower reply can't replace a newer one
  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/world");
      if (id !== latest) return;
      loaded = true;
      draw(r);
    } catch (e) {
      if (id === latest) $("worldMsg").textContent = `Couldn't update the indexes at ${clock()}: ${e.message}`;
    }
  }
  const isOpen = () => panel.classList.contains("open");
  const onOpen = () => { if (isOpen() && !loaded) update(); };
  addEventListener("hashchange", onOpen);
  document.addEventListener("autorefresh", () => { if (isOpen()) update(); });
  $("marketRefresh").addEventListener("click", update);
  onOpen();
})();
