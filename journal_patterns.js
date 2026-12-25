// The part of the trading journal that looks for patterns: how your sales went, habits that may cost you money, and your buys by reason.
// Uses $, api, accountMoney, signed, tone, change, pct, fixed, table, day, safe, showBubble and openChart from index.html. journal.js makes the section.
(() => {
  const box = document.createElement("div");
  box.id = "jp";
  box.innerHTML = `
    <style>
      #jp h3{font-size:14px;margin:22px 0 4px;padding-top:14px;border-top:1px solid var(--line)}
      #jp .dim,#jp small{color:var(--dim)}#jp small{display:block}
      #jpFacts{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr))}
      #jpPlots{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));gap:10px;margin:10px 0}
      #jpPlots>div{padding:8px 12px;background:var(--bg);border:1px solid var(--line);border-radius:6px;min-width:0}
      #jpPlots h4{margin:0}
      #jpPlots>div>div>svg{display:block;width:100%;height:220px}
      #jpPlots text,#jp .range text{fill:var(--dim);font-size:12px}
      #jpHabits,#jpGroups{min-width:760px}
      #jp :is(#jpHabits,#jpGroups) :is(th,td){text-align:left;vertical-align:top}
      #jpHabits td:nth-child(1){width:38%}#jpHabits td:nth-child(2){min-width:190px}#jpHabits td:nth-child(3){width:210px}#jpHabits td:last-child{text-align:right}
      #jpHabits b,#jpGroups b{font-weight:600}
      #jp .range{display:block;width:190px;height:18px}
      #jp .verdict{display:inline-block;padding:1px 8px;border:1px solid var(--edge);border-radius:10px;color:var(--dim);font-size:12px;white-space:nowrap}
      #jp .verdict.up{color:var(--up);border-color:var(--up)}#jp .verdict.down{color:var(--down);border-color:var(--down)}#jp .verdict.maybe{color:var(--act);border-color:var(--act)}
      #jp .detail>td{background:var(--bg);padding:10px 14px}#jp .detail p{margin:0 0 8px}
      #jp .detail .scroll{max-height:220px}#jp .detail table{width:auto;min-width:420px}
    </style>
    <h3>What your trades show</h3>
    <div id="jpMsg" role="status"></div>
    <div id="jpOut" hidden>
      <div id="jpFacts" class="facts"></div>
      <div id="jpPlots">
        <div><h4>How your sales ended</h4><div id="jpSpread"></div></div>
        <div><h4>How long you held them</h4><div id="jpHeld"></div></div>
      </div>
      <h3>Habits that can cost money</h3>
      <p id="jpSummary"></p>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Habits that can cost money"><table id="jpHabits"></table></div>
      <h3>Which buys did well</h3>
      <div class="picks" id="jpBy" role="group" aria-label="Compare your buys by"></div>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Which buys did well"><table id="jpGroups"></table></div>
      <p id="jpLeft" class="dim"></p>
    </div>
    <p id="jpNote" class="note"></p>`;
  $("journal").append(box);

  const count = (n, one, many = `${one}s`) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;
  const points = n => `${flat(n, 1) > 0 ? "+" : ""}${fixed(flat(n, 1), 1)}`;
  const listed = names => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  let shown = null, by = setup.read("journalBy", "reason"), open = null, stale = true, inView = false, latest = 0;

  // ---------------------------------------------------------------- key figures
  function drawFacts(f) {
    const stat = (name, value, detail, color = "") => `<div>${name}<b class="${color}">${value}</b>${detail}</div>`;
    const few = f.sales < shown.rules.trades ? "Few sales, so this can still change a lot" : "";
    $("jpFacts").innerHTML = [
      stat("Sales that made money", pct(f.win_rate, 0), few || `${f.wins} of ${f.sales}. Your real rate is likely ${pct(f.win_low, 0)} to ${pct(f.win_high, 0)}`),
      stat("Needed to break even", f.needed === null ? "n/a" : pct(f.needed, 0), f.needed === null ? "Needs a gain and a loss" : "At the size of your usual gain and loss"),
      stat("Average gain", f.average_win === null ? "n/a" : signed(f.average_win), count(f.wins, "sale"), "up"),
      stat("Average loss", f.average_loss === null ? "n/a" : signed(-f.average_loss), count(f.losses, "sale"), "down"),
      stat("Won for each 1 lost", f.profit_factor === null ? "n/a" : f.profit_factor.toFixed(2), "Above 1 made money. Also called profit factor"),
      stat("Average result of a sale", signed(f.average), `${signed(f.won - f.lost)} in all`, tone(Math.round(f.average * 100)))
    ].join("");
  }

  // ---------------------------------------------------------------- charts of the sales
  const round = (rough, steps) => steps.find(s => s >= rough) || steps.at(-1);
  const frame = (id, label, draw) => {
    const wide = Math.max($(id).clientWidth, 280), tall = 220;
    $(id).innerHTML = `<svg viewBox="0 0 ${wide} ${tall}" role="img" aria-label="${label}">${draw(wide, tall)}</svg>`;
    return $(id).firstChild;
  };

  function drawSpread(sales) {
    const parts = sales.map(s => s.part).sort((a, b) => a - b), at = q => parts[Math.round(q * (parts.length - 1))];
    // Steps that fit the middle of the sales. What is further out goes in the first and last bar
    const step = round(Math.max(at(.95) - at(.05), .02) / 10, [.01, .02, .05, .1, .2, .5, 1, 2, 5, 10]);
    const low = Math.min(-1, Math.max(Math.floor(at(0) / step + 1e-9), Math.floor(at(.05) / step) - 1)), high = Math.max(1, Math.min(Math.floor(at(1) / step + 1e-9) + 1, Math.ceil(at(.95) / step) + 1));
    const bars = Array.from({length: high - low}, (_, i) => ({from: low + i, n: 0}));
    for (const p of parts) bars[Math.min(high - low - 1, Math.max(0, Math.floor(p / step + 1e-9) - low))].n++;
    const most = Math.max(4, ...bars.map(b => b.n)), line = round(most / 4, [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000]);
    const edge = n => pct(n * step, 0);
    const says = b => b.from === low && parts[0] < low * step ? `Below ${edge(b.from + 1)}` : b.from === high - 1 && parts.at(-1) >= high * step ? `${edge(b.from)} or more` : `${edge(b.from)} to ${edge(b.from + 1)}`;
    const svg = frame("jpSpread", `Number of sales by result, from ${edge(low)} to ${edge(high)}`, (wide, tall) => {
      const left = 30, bottom = 38, top = 10, one = (wide - left - 20) / bars.length, y = n => top + (1 - n / most) * (tall - top - bottom), base = y(0);
      const every = Math.ceil(bars.length * 44 / (wide - left)), named = bars.map((_, i) => low + i).concat(high).filter(n => n % every === 0), place = n => left + (n - low) * one;
      let out = plotBox(left, top, wide - 20, base, named.map(place));
      for (let n = line; n <= most; n += line) out += `<line x1="${left}" x2="${wide - 20}" y1="${y(n)}" y2="${y(n)}" stroke="var(--grid)"/><text x="${left - 6}" y="${y(n) + 4}" text-anchor="end">${n}</text>`;
      bars.forEach((b, i) => {
        const h = base - y(b.n), r = Math.min(4, h, one / 2 - 1), x = left + i * one + 1, w = one - 2;
        if (b.n) out += `<path d="M${x} ${base}v${r - h}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}v${h - r}z" fill="var(--${b.from < 0 ? "down" : "up"})"/>`;
        out += `<rect data-i="${i}" x="${left + i * one}" y="${top}" width="${one}" height="${base - top}" fill="transparent"/>`;
      });
      for (const n of named) out += `<text x="${place(n)}" y="${tall - 20}" text-anchor="middle">${edge(n)}</text>`;
      return `${out}<line x1="${left}" x2="${wide - 20}" y1="${base}" y2="${base}" stroke="var(--edge)"/><text x="${(wide + left) / 2}" y="${tall - 3}" text-anchor="middle">Gain or loss of each sale</text>`;
    });
    graphs.add($("jpSpread"), () => ({title: "How your sales ended", account: true, y: "Sales", x: "Gain or loss of each sale", chart: "column", plot: [1], columns: [["Gain or loss", "text"], ["Sales", "number"]], rows: () => bars.map(b => [says(b), b.n])}));
    svg.onmousemove = e => {
      const b = bars[e.target.dataset.i];
      if (b) showBubble(`<b>${count(b.n, "sale")}</b><span>${says(b)}</span>`, e.clientX, e.clientY); else hideBubble();
    };
    svg.onmouseleave = hideBubble;
  }

  function drawHeld(sales) {
    const dots = sales.slice(-1000);    // a chart of more is only a blur
    const parts = dots.map(s => s.part).sort((a, b) => a - b), longest = Math.max(...dots.map(s => s.days), 1);
    const step = round((Math.max(parts.at(-1), 0) - Math.min(parts[0], 0) || .1) / 4, [.01, .02, .05, .1, .2, .25, .5, 1, 2, 5, 10, 20]);
    const low = Math.floor(Math.min(parts[0], 0) / step), high = Math.ceil(Math.max(parts.at(-1), 0) / step) || 1;
    let spots = [];
    const svg = frame("jpHeld", "Each sale by the days you held the shares and its gain or loss", (wide, tall) => {
      const left = 46, bottom = 38, top = 10, right = 12;
      // The square root gives short holding times, which are the most common, more room
      const x = d => left + Math.sqrt(d / longest) * (wide - left - right), y = v => top + (high * step - v) / ((high - low) * step) * (tall - top - bottom);
      let last = -60;
      const named = [0, 7, 30, 90, 180, 365, 730, 1825, 3650].filter(d => d <= longest && x(d) - last > 44 && (last = x(d), true));
      let out = plotBox(left, top, wide - right, tall - bottom, named.map(x));
      for (let n = low; n <= high; n++) out += `<line x1="${left}" x2="${wide - right}" y1="${y(n * step)}" y2="${y(n * step)}" stroke="var(--${n ? "grid" : "edge"})"/><text x="${left - 6}" y="${y(n * step) + 4}" text-anchor="end">${pct(n * step, 0)}</text>`;
      for (const d of named) out += `<text x="${x(d)}" y="${tall - 20}" text-anchor="middle">${d}</text>`;
      spots = dots.map(s => ({s, x: x(s.days), y: y(s.part)}));
      // A loss is a hollow diamond, so color isn't the only sign
      out += spots.map(({s, x, y}) => s.part < 0 ? `<path d="M${x} ${y - 5}l5 5l-5 5l-5 -5z" fill="var(--bg)" stroke="var(--down)" stroke-width="2"/>` : `<circle cx="${x}" cy="${y}" r="4.5" fill="var(--up)" stroke="var(--bg)" stroke-width="1"/>`).join("");
      return `${out}<text x="${(wide + left) / 2}" y="${tall - 3}" text-anchor="middle">Days held</text>`;
    });
    const f = shown.facts;
    $("jpHeld").insertAdjacentHTML("beforeend", `<div class="key"><span><svg width="12" height="12"><circle cx="6" cy="6" r="4.5" fill="var(--up)"/></svg>Gain${f.days_won === null ? "" : `, usually after ${count(Math.round(f.days_won), "day")}`}</span>
      <span><svg width="12" height="12"><path d="M6 1l5 5l-5 5l-5 -5z" fill="none" stroke="var(--down)" stroke-width="2"/></svg>Loss${f.days_lost === null ? "" : `, usually after ${count(Math.round(f.days_lost), "day")}`}</span></div>`);
    graphs.add($("jpHeld"), () => ({title: "How long you held each stock you sold", account: true, y: "Gain or loss, %", x: "Days held", chart: "scatter", plot: [1], columns: [["Days held", "number"], ["Gain or loss, %", "yield"], [`Gain or loss, ${shownPortfolio.currency}`, "money"], ["Stock", "text"], ["Sold on", "date"]],
      rows: () => dots.map(s => [Math.round(s.days), s.part, s.profit, s.symbol, s.date])}));
    svg.onmousemove = e => {
      const at = svg.getBoundingClientRect(), far = p => Math.hypot(p.x - (e.clientX - at.left), p.y - (e.clientY - at.top));
      const near = spots.reduce((a, b) => far(b) < far(a) ? b : a);
      if (far(near) > 24) return hideBubble();
      showBubble(`<b>${near.s.symbol}, sold ${day(near.s.date)}</b><span>${change(near.s.part)} (${signed(near.s.profit)}) after ${count(Math.round(near.s.days), "day")}</span>`, at.left + near.x, at.top + near.y);
    };
    svg.onmouseleave = hideBubble;
  }

  // ---------------------------------------------------------------- habits and groups
  // The difference as a dot, its 95% range as a line, and zero in the middle
  function range(e, widest, color) {
    const x = v => 95 + Math.max(-1, Math.min(1, v / widest)) * 90;
    return `<svg class="range" viewBox="0 0 190 18" role="img" aria-label="${points(e.value)} points, likely between ${points(e.low)} and ${points(e.high)}">
      <line x1="95" x2="95" y1="0" y2="18" stroke="var(--edge)"/><line x1="${x(e.low)}" x2="${x(e.high)}" y1="9" y2="9" stroke="${color}" stroke-width="2"/><circle cx="${x(e.value)}" cy="9" r="4.5" fill="${color}"/></svg>`;
  }
  const difference = (e, widest, color) => `${range(e, widest, color)}<small>${points(e.value)} points (${points(e.low)} to ${points(e.high)})</small>`;
  const COLORS = {up: "var(--up)", down: "var(--down)", maybe: "var(--act)", "": "var(--dim)"};
  const chip = (look, text) => `<span class="verdict ${look}">${text}</span>`;

  // How many trades there are, and what is still missing before a habit can be judged
  function amount(s) {
    const {trades, stocks} = shown.rules;
    return `<div>${s.count.toLocaleString("en-US")}${s.count < trades ? ` of ${trades}` : ""} <span class="dim">${s.name.toLowerCase()}${s.stocks < stocks ? `, in ${s.stocks} of ${stocks} stocks` : ""}</span></div>`;
  }

  function drawHabits() {
    const all = shown.habits, look = h => h.verdict === "clear" ? h.costly ? "down" : "up" : h.verdict === "maybe" ? "maybe" : "";
    const widest = Math.max(.01, ...all.filter(h => h.estimate && h.unit !== "share").flatMap(h => [Math.abs(h.estimate.low), Math.abs(h.estimate.high)]));
    const says = {early: "Too early to say", none: "No clear pattern", maybe: "Could be luck"};
    const judged = all.filter(h => h.verdict !== "early"), clear = all.filter(h => h.verdict === "clear"), kept = clear.find(h => h.unit === "share" && h.costly), bad = clear.filter(h => h.costly && h !== kept), good = clear.filter(h => !h.costly);
    const named = list => listed(list.map(h => h.title.toLowerCase()));
    $("jpSummary").textContent = !judged.length ? `Not enough trades yet to judge any of these. Each one needs at least ${shown.rules.trades} trades in ${shown.rules.stocks} different stocks on both sides, because fewer say more about luck than about you.`
      : `${judged.length} of ${all.length} have enough trades to judge. ` + (bad.length ? `Clearly costing you: ${named(bad)}. ` : "None of them is clearly costing you money. ") + (kept ? "You clearly sell winners more often than losers, and Selling too early shows whether that cost you. " : "") + (good.length ? `Working in your favor: ${named(good)}.` : "");
    table($("jpHabits"), ["Habit", "Trades", "Difference", "Verdict", ""], all.map(h => {
      const text = h.verdict === "clear" ? h.unit === "share" ? h.costly ? "Clear habit" : "Good habit" : h.costly ? "Costs you" : "In your favor" : says[h.verdict], sides = h.sides.filter(s => s.name);
      return `<tr><td><b>${h.title}</b><small>${h.text || `${h.how.split(". ")[0].replace(/\.$/, "")}.`}</small></td><td>${sides.map(amount).join("")}</td>
        <td>${h.estimate ? difference(h.estimate, h.unit === "share" ? Math.max(Math.abs(h.estimate.low), Math.abs(h.estimate.high)) : widest, COLORS[look(h)]) : `<span class="dim">–</span>`}</td><td>${chip(look(h), text)}</td>
        <td><button type="button" class="plain" data-how="${h.key}" aria-expanded="${open === h.key}" aria-label="Details: ${h.title}">${open === h.key ? "Close" : "Details"}</button></td></tr>${open === h.key ? detail(h) : ""}`;
    }));
  }

  function detail(h) {
    const value = v => h.unit === "share" ? v ? "Sold" : "Kept" : change(v), group = h.sides[0];
    const cut = group.count > h.trades.length ? ` The newest ${h.trades.length} of ${group.count.toLocaleString("en-US")} are listed.` : "";
    return `<tr class="detail"><td colspan="5"><p>${h.how}${h.missing ? ` ${count(h.missing, "trade")} left out, because a price was missing.` : ""}</p>
      ${h.trades.length ? `<p class="dim">${group.name}:${cut}</p><div class="scroll" tabindex="0" role="region" aria-label="Trades behind this"><table><tr><th>Date</th><th>Stock</th><th>${h.unit === "share" ? "What you did" : "Against the S&amp;P 500"}</th></tr>
        ${h.trades.map(t => `<tr><td>${day(t.date)}</td><td><button type="button" class="link" data-show="${t.symbol}" title="Open this stock">${t.symbol}</button></td><td>${value(t.value)}</td></tr>`).join("")}</table></div>` : ""}</td></tr>`;
  }

  function drawGroups() {
    if (!shown.groups.some(g => g.key === by)) by = shown.groups[0]?.key;
    $("jpBy").innerHTML = shown.groups.map(g => `<button type="button" data-by="${g.key}" aria-pressed="${g.key === by}">${g.title}</button>`).join("");
    const group = shown.groups.find(g => g.key === by), says = {early: "Too early to say", none: "No clear difference", maybe: "Could be luck"};
    const widest = Math.max(.01, ...group.rows.filter(r => r.estimate).flatMap(r => [Math.abs(r.estimate.low), Math.abs(r.estimate.high)]));
    table($("jpGroups"), [group.title, "Buys", `${shown.rules.days}+ days old`, "Made money", "Result so far", "Against the S&P 500", "Next to your other buys", "Verdict"], group.rows.map(r => {
      const look = r.verdict === "clear" ? r.estimate.value > 0 ? "up" : "down" : r.verdict === "maybe" ? "maybe" : "", wait = `<span class="dim">–</span>`;
      return `<tr><td><b>${safe(r.name)}</b></td><td>${r.buys}</td><td>${r.old}<small>${count(r.stocks, "stock")}</small></td><td>${r.shown ? pct(r.made_money / r.old, 0) : wait}</td>
        <td>${r.shown ? `<span class="${tone(r.profit)}">${signed(r.profit)}</span><small>${signedPct(r.profit / r.cost)}</small>` : wait}</td><td>${r.shown ? `${change(r.average)}<small>on average</small>` : wait}</td>
        <td>${r.estimate ? difference(r.estimate, widest, COLORS[look]) : wait}</td><td>${chip(look, r.verdict === "clear" ? look === "up" ? "Did better" : "Did worse" : says[r.verdict])}</td></tr>`;
    }));
  }

  function draw() {
    const r = shown, any = r.buys + r.sales.length > 0;
    $("jpOut").hidden = !any;
    $("jpMsg").textContent = any ? "" : "No trades to look at yet. This fills in after you buy and sell.";
    if (!any) return $("jpNote").textContent = "";
    $("jpFacts").hidden = $("jpPlots").hidden = !r.sales.length;
    if (r.sales.length) {
      drawFacts(r.facts);
      drawSpread(r.sales);
      drawHeld(r.sales);
    } else $("jpMsg").textContent = "Nothing sold yet, so there are no gains or losses to compare. Your buys are below.";
    drawHabits();
    drawGroups();
    const left = [r.automatic && `${count(r.automatic, "automatic trade")}, such as reinvested dividends`, r.unmatched && `${count(r.unmatched, "sale")} of shares that came from a merger`, r.missing && `${count(r.missing, "buy")} without a price`].filter(Boolean);
    $("jpLeft").textContent = left.length ? `Not judged: ${listed(left)}.` : "";
    $("jpNote").textContent = `A few trades can go well or badly by luck. So a habit or a reason is judged only after ${r.rules.trades} trades in at least ${r.rules.stocks} different stocks, with as many to compare them with, and buys count once they are ${r.rules.days} days old. ` +
      "A range shows where the real difference likely lies, in 95 of 100 cases. Trades of the same stock count as related, and the more is checked at once, the stronger a pattern has to be. “Could be luck” would stand out only if it were the one thing you checked. " +
      `Even a clear pattern describes the past and doesn't prove what caused it. How long you held a stock can also follow from how it did. A sale uses up your oldest shares first. Dividends are left out everywhere here. Prices are Yahoo's, up to ${day(r.price_date)}, in your portfolio's currency, and the S&P 500 is its index without dividends.`;
  }

  // ---------------------------------------------------------------- loading, only while it is on screen because it needs prices from further back
  async function load() {
    if (!inView || !stale) return;
    stale = false;
    const id = ++latest;
    if (!shown) $("jpMsg").textContent = "Loading…";
    try {
      const r = await api("/api/journal/patterns");
      if (id !== latest) return;
      shown = r.habits ? r : {buys: 0, sales: []};
      draw();
    } catch (e) {
      if (id !== latest) return;
      stale = true;    // tries again at the next refresh
      $("jpMsg").textContent = `Couldn't look for patterns at ${clock()}: ${e.message}`;
    }
  }
  const renew = () => { stale = true; load(); };
  new IntersectionObserver(seen => { inView = seen.at(-1).isIntersecting; load(); }).observe(box);
  for (const event of ["autorefresh", "traded", "journalnote"]) document.addEventListener(event, renew);

  let width = 0;
  new ResizeObserver(() => {
    if (!shown?.sales.length || $("jpPlots").clientWidth === width) return;
    width = $("jpPlots").clientWidth;
    drawSpread(shown.sales);
    drawHeld(shown.sales);
  }).observe($("jpPlots"));

  box.addEventListener("click", e => {
    const {how, by: chosen, show} = e.target.dataset;
    if (show) openChart(show);
    if (chosen) by = chosen, setup.keep("journalBy", by), drawGroups(), $("jpBy").querySelector(`[data-by="${chosen}"]`).focus();
    if (how) open = open === how ? null : how, drawHabits(), $("jpHabits").querySelector(`[data-how="${how}"]`).focus();
  });
})();
