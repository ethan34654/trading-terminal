// Click a number to see where it came from: its source and date, how it was worked out, and every number that went in.
// An answer of the app can have a "trail", which describes its numbers by the names they have on the page (trails/ in Python).
// This file finds a number by the name above it, next to it or at the start of its row, so the sections don't have to do anything.
// A small sign shows only where a number is late, an estimate or has a gap. Uses $, api, money, accountMoney, pct, day, safe
// and goToTab from index.html, which also sends every answer here as the event "answer".
(() => {
  // [the start of the answer's address, where its numbers are, the name of the figure for cells without one of their own].
  // Where two answers describe the same number, the first one here counts
  const PLACES = [
    ["/api/sources/prices", "section:has(>#holdings),#watchSection,#ticker,.dashItem[aria-label=Watchlist]"],
    ["/api/sources/prices", ".glance"],
    ["/api/portfolio", "section:has(>#holdings),#worth,#summary,#posStats,#flowTable,.dashItem[aria-label=Holdings]"],
    ["/api/performance", "#perfStats"],
    ["/api/portfolio-time", "#ptStats"],
    ["/api/attribution", "#gainTable"],
    ["/api/benchmarks", "#benchTable"],
    ["/api/outperformance", "#why"],
    ["/api/risk", "#riskStats"],
    ["/api/metrics", "#metricStats,#metricTable"],
    ["/api/value-at-risk", "#an-var"],
    ["/api/risk-by-holding", "#an-risk"],
    ["/api/factor-exposure", "#an-factors"],
    ["/api/liquidity", "#an-liquidity"],
    ["/api/stress", "#an-stress"],
    ["/api/drawdown", "#an-falls,#an-rolling"],
    ["/api/frontier", "#an-frontier"],
    ["/api/harvest", "#an-harvest"],
    ["/api/xray", "#xray"],
    ["/api/correlation", "#corrTable", "Correlation"],
    ["/api/montecarlo", "section:has(#mcTable)"],
    ["/api/optimize", "#optGrid", "Part of the mix"],
    ["/api/optimize", "section:has(#optTable)"],
    ["/api/transactions", "#txTable"],
    ["/api/corporate-actions", "#caShares"],
    ["/api/tax", "section:has(#taxStats)"],
    ["/api/upcoming", "section:has(#divStats)"],
    ["/api/stock/", "section:has(#stockGroups)"],
    ["/api/stock-risk/", "#sr"],
    ["/api/dcf/", "section:has(#dcfTable)", "Value per share"],
    ["/api/valuation/", "#valDetail", "Value per share"],
    ["/api/valuation/", "section:has(#valAll),section:has([data-field])"],
    ["/api/short-interest/", "section:has([data-short])"],
    ["/api/earnings/", "section:has(#epsStats)"],
    ["/api/dividend-center/", "section:has(#dcStats)"],
    ["/api/company/*/statements", "#coPart-statements", "Reported figure"],
    ["/api/company/*/estimates", "#coPart-estimates", "Analysts' estimate"],
    ["/api/company/*/debt", "#coPart-debt"],
    ["/api/company/*/credit", "#coPart-credit"],
    ["/api/company/*/peers", "#coPart-peers", "Ratio"],
    ["/api/company/*/ownership", "#coPart-ownership", "Reported holding"],
    ["/api/company-numbers/", "#cnTable", "Company number"],
    ["/api/fund/", "#funds"],
    ["/api/backtest/", "section:has(#btStats)", "Backtest result"],
    ["/api/options/chain/", "section:has(#ocTable)", "Option price"],
    ["/api/options/strategy", "section:has(#osFacts)", "Profit or loss"],
    ["/api/options/surface/", "section:has(#vsFacts)", "Implied volatility"],
    ["/api/market", "#panel-market"],
    ["/api/network", "#netInfo", "Correlation"],
    ["/api/network/stress", "#netStress,#netUp,#netDown", "Correlation"],
    ["/api/network", "#netSectors", "Correlation"],
    ["/api/suggestions", "#ideasList"],
    ["/api/sell-ideas", "#sellList"],
    ["/api/world", "#world", "Index level"],
    ["/api/economy/prices", "#panel-economy"],
    ["/api/economy/calendar", "#economyEvents,#economyResults", "Announcement"],
    ["/api/economy/countries", "#economyGlance"],
    ["/api/economy", "#panel-economy", "Economic figure"],
    ["/api/bonds/curves", "section:has(#curveFacts)", "Yield"],
    ["/api/bonds/spreads", "section:has(#spreadNumbers)"],
    ["/api/bonds/find", "section:has(#bondFound)"],
    ["/api/currency-market/pair", "section:has(#fmPairFacts)"],
    ["/api/currency-market/exposure", "section:has(#fmMine)"],
    ["/api/currency-market/forward", "section:has(#fmForwardTable)"],
    ["/api/currency-market/interest", "section:has(#fmRates)"],
    ["/api/currency-market", "section:has(#fmRank)"],
    ["/api/currency-market", "#fmMatrix", "Correlation"],
    ["/api/currency-market", "section:has(#fmSwings)"],
    ["/api/commodities", "#comTogether", "Correlation"],
    ["/api/commodities", "#comYears", "Return in a year"],
    ["/api/commodities", "#panel-commodities"],
    ["/api/commodities/", "#comContracts"],
    ["/api/reits/", "section:has(#reitFacts)"],
    ["/api/reits", "#panel-alternatives section:has(#reitTop),#panel-alternatives section:has(#reitTable)"],
    ["/api/housing", "section:has(#homeFacts)"],
    ["/api/private/listed", "section:has(#listedFacts)"],
    ["/api/private/mine", "section:has(#ownTable)"],
    ["/api/real-estate/mine", "section:has(#estateFacts)"],
  ].map(([start, where, other]) => ({where, other, key: start, test: new RegExp(`^${start.replace("*", "[^/]+")}${start.endsWith("/") ? "[^/]+" : ""}$`)}));
  // Numbers that stand by themselves
  const ALONE = {total: "Account value", today: "Today's change", quote: "Price", quoteMove: "Change"};

  const style = document.createElement("style");
  // The signs: a clock, about equal, and a circle with gaps. Their second text is what a screen reader says
  const sign = path => `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12' fill='none' stroke='%23000' stroke-width='1.4' stroke-linecap='round'%3E${path}%3C/svg%3E")`;
  style.textContent = `
    [data-how]{cursor:pointer}
    [data-how]:hover,[data-how]:focus-visible{text-decoration:underline dotted var(--dim) 1px;text-underline-offset:4px}
    [data-mark]::after{content:""/"";display:inline-block;width:9px;height:9px;margin-left:4px;vertical-align:baseline;background:var(--faint);-webkit-mask:var(--sign) center/contain no-repeat;mask:var(--sign) center/contain no-repeat}
    [data-mark=delayed]{--sign:${sign("%3Ccircle cx='6' cy='6' r='4.8'/%3E%3Cpath d='M6 3.4V6l1.8 1.2'/%3E")}}[data-mark=delayed]::after{content:""/" (late)"}
    [data-mark=estimated]{--sign:${sign("%3Cpath d='M1.5 4.6c1.5-1.7 3-1.7 4.5 0s3 1.7 4.5 0M1.5 8.4c1.5-1.7 3-1.7 4.5 0s3 1.7 4.5 0'/%3E")}}[data-mark=estimated]::after{content:""/" (estimate)"}
    [data-mark=missing]{--sign:${sign("%3Ccircle cx='6' cy='6' r='4.6' stroke-dasharray='2.2 2.6'/%3E")}}[data-mark=missing]::after{content:""/" (something is missing)"}
    #trail{position:absolute;z-index:15;width:min(430px,calc(100vw - 16px));max-height:min(560px,calc(100vh - 32px));overflow:auto;padding:12px 14px;background:var(--panel);border:1px solid var(--edge);border-radius:6px;box-shadow:0 8px 24px #0006;font-size:12px;text-align:left}
    #trail[hidden]{display:none}
    #trail:focus{outline:none}
    #trail header{display:flex;align-items:baseline;gap:10px}
    #trail header b{font-size:14px}#trail header span{margin-left:auto;font-size:14px;font-weight:600;white-space:nowrap}
    #trail p{margin:6px 0;color:var(--dim)}
    #trail p.how{color:var(--text)}
    #trail table{margin:8px 0}
    #trail td{padding:5px 0;vertical-align:top;border-color:var(--line)}
    #trail td:first-child{padding-right:12px}
    #trail td:last-child:not(:first-child){font-weight:600;white-space:nowrap}
    #trail td.text:last-child:not(:first-child){font-weight:400;white-space:normal;overflow-wrap:anywhere;min-width:110px}
    #trail small{display:block;color:var(--dim);font-weight:400}
    #trail footer{display:flex;gap:16px;margin-top:10px;padding-top:8px;border-top:1px solid var(--line)}
    #trail footer button,#trail td button{padding:0;background:none;color:var(--link);font-weight:400;text-align:left}
    #trail [data-mark]{color:var(--text)}
    #trail .sign::after{margin:0 6px 0 0}
  `;
  document.head.append(style);

  // ---------------------------------------------------------------- the answers
  const answers = new Map();    // {key of a place: {asked, at, url, figures}}
  const plain = text => (text || "").replace(/\s+/g, " ").trim().toLowerCase();
  document.addEventListener("answer", ({detail: {url, data, asked}}) => {
    const path = url.split("?")[0], keys = new Set(PLACES.filter(p => p.test.test(path)).map(p => p.key));
    for (const key of keys) {
      if (answers.get(key)?.asked > asked) continue;    // an older, slower answer
      if (!data?.trail) { answers.delete(key); continue; }
      const figures = new Map();
      for (const f of data.trail) for (const name of [f.name, ...f.also || []]) if (!figures.has(plain(name))) figures.set(plain(name), f);
      answers.set(key, {asked, at: Date.now(), url, figures});
    }
    if (keys.size) markSoon();
  });

  // A name on the page can go on after the figure's, as in "Value at risk, 1 day". The longest name that fits counts
  function named(figures, label) {
    label = plain(label);
    if (!label) return null;
    if (figures.has(label)) return figures.get(label);
    let best = "";
    for (const name of figures.keys()) if (name.length > best.length && label.startsWith(name) && /[\s,(:]/.test(label[name.length])) best = name;
    return best ? figures.get(best) : null;
  }
  function detailOf(figure, ...labels) {
    const rows = figure.rows;
    if (!rows) return null;
    for (const label of labels) {
      if (!label) continue;
      if (rows[label]) return {name: label, ...rows[label]};
      const low = plain(label), name = Object.keys(rows).filter(k => low.startsWith(plain(k))).sort((a, b) => b.length - a.length)[0];
      if (name) return {name, ...rows[name]};
    }
    return null;
  }

  // ---------------------------------------------------------------- from a number to its figure
  const before = (box, number) => {    // the text of a tile above its number
    let text = "";
    for (const node of box.childNodes) {
      if (node === number || node.contains(number)) break;
      text += ` ${node.textContent}`;
    }
    return text;
  };
  const headOf = cell => {
    const heads = cell.closest("table").rows[0]?.cells || [];
    for (let i = cell.cellIndex; i > 0; i--) if (heads[i] && !heads[i].querySelector(".unseen") && plain(heads[i].textContent)) return heads[i];    // a bar next to a number has no name
    return heads[0];
  };
  const rowName = cell => {
    const first = cell.parentElement.cells[0], stock = first.querySelector("[data-show],[data-symbol],[data-open]");
    return [stock && (stock.dataset.show || stock.dataset.symbol || stock.dataset.open), first.querySelector("small") ? before(first, first.querySelector("small")) : first.textContent, first.textContent];
  };

  // {number, labels: names to look for, rows: names of its row or column}, or null if this isn't a number
  function spot(target) {
    const alone = target.closest("#total,#today,#quote,#quoteMove");
    if (alone) return {number: alone, labels: [ALONE[alone.id]], rows: alone.id.startsWith("quote") && typeof current !== "undefined" ? [current] : []};
    const cell = target.closest("td,th[scope=row]");
    if (cell && !target.closest("#trail")) {
      if (!cell.closest("table") || cell.parentElement.rowIndex === 0 || cell.colSpan > 1 || !/\d|n\/a|–|about/i.test(cell.textContent)) return null;
      const head = headOf(cell).textContent, row = rowName(cell);
      if (cell.cellIndex === 0) return cell.tagName === "TH" ? {number: cell, labels: [head], rows: []} : null;
      return {number: cell, labels: [head, ...row.slice(1)], rows: [...row, head]};
    }
    const summary = target.closest("#summary>div");
    if (summary) return {number: summary.lastElementChild, labels: [summary.querySelector("small").textContent], rows: []};
    const name = target.closest("dt");    // of a ratio, whose number opens a comparison
    if (name) return {number: name, labels: [name.textContent], rows: [], value: name.nextElementSibling?.querySelector("b")?.textContent};
    const number = target.closest("b"), tile = number?.parentElement;
    if (!tile?.matches("div")) return null;
    return {number, labels: [before(number.parentElement, number)], rows: []};
  }

  function find(target) {
    const found = target.closest && !target.closest("a,button,input,select,label,summary,textarea,svg,.bubble,#trail") && spot(target);
    if (!found?.number) return null;
    let general = null;    // a figure that knows its rows, but not this one, only counts if no other place has it
    for (const place of PLACES) {
      const answer = answers.get(place.key);
      if (!answer || !found.number.closest(place.where)) continue;
      for (const label of found.labels) {
        const figure = named(answer.figures, label);
        const row = figure && detailOf(figure, ...found.rows);
        if (figure && (row || !figure.rows)) return {...found, answer, figure, row};
        if (figure) general ||= {...found, answer, figure, row};
      }
      const other = place.other && answer.figures.get(plain(place.other));
      if (other && !general && found.number.closest("table")) return {...found, answer, figure: other, row: detailOf(other, ...found.rows)};
    }
    return general;
  }

  // ---------------------------------------------------------------- the signs, and what can be reached with the keyboard
  let waiting = false;
  function markSoon() {
    if (waiting) return;
    waiting = true;
    setTimeout(() => { waiting = false; mark(); }, 60);
  }
  const put = (el, value) => { if (value) { if (el.dataset.mark !== value) el.dataset.mark = value; } else if (el.dataset.mark) delete el.dataset.mark; };
  function mark() {
    const stops = new Set(), heads = new Map();
    for (const place of PLACES) {
      if (!answers.has(place.key)) continue;
      for (const box of document.querySelectorAll(place.where)) {
        if (!box.closest(".panel.open,#top")) continue;    // the others get theirs when they are opened
        for (const number of box.querySelectorAll("div>b,dt,#summary>div>:last-child,#total,#today,#quote,#quoteMove")) {
          if (number.closest("td,button,a,.tv-lightweight-charts")) continue;
          const found = find(number);
          if (!found || found.number !== number) continue;
          stops.add(number);
          put(number, found.row?.mark || found.figure.mark);
        }
        for (const table of box.matches("table") ? [box] : box.querySelectorAll("table")) {
          if (table.closest(".tv-lightweight-charts") || heads.has(table)) continue;
          heads.set(table, true);
          let first = null;
          const rows = [...table.rows].slice(1, 400), general = new Set();
          for (const row of rows) for (const cell of row.cells) {
            const found = find(cell);
            if (!found || found.number !== cell) { if (cell.dataset.mark) put(cell); continue; }
            first ||= cell;
            // A whole column of estimates has one sign, at its name
            const head = headOf(cell), column = found.figure.mark && named(found.answer.figures, head.textContent) === found.figure;
            if (column) general.add(head);
            put(cell, found.row?.mark || (column ? "" : found.figure.mark));
          }
          for (const head of table.rows[0]?.cells || []) put(head, general.has(head) ? named(answers.get(place.key).figures, head.textContent)?.mark : "");
          if (first) stops.add(first);
        }
      }
    }
    for (const el of stops) if (!el.hasAttribute("tabindex")) {
      el.tabIndex = 0;
      el.dataset.stop = "";
    }
  }
  new MutationObserver(markSoon).observe($("panels"), {childList: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden"]});
  new MutationObserver(markSoon).observe($("top"), {childList: true, subtree: true});

  // Which numbers can be clicked only shows when the pointer is on one
  document.addEventListener("pointerover", e => {
    const found = e.target.dataset?.how === undefined && find(e.target);
    if (!found || found.number.dataset.how !== undefined) return;
    if (getComputedStyle(found.number).cursor === "pointer") return;    // a click already does something here
    found.number.dataset.how = "";
    if (!found.number.title) found.number.title = "Click to see where this comes from";
  });

  // ---------------------------------------------------------------- the box
  const box = Object.assign(document.createElement("div"), {id: "trail", hidden: true, tabIndex: -1});
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-labelledby", "trailName");
  document.body.append(box);
  let shown = null, path = [], from = null;

  const big = n => n.toLocaleString("en-US", {notation: Math.abs(n) >= 1e6 ? "compact" : "standard", maximumFractionDigits: Math.abs(n) >= 1e6 ? 2 : Math.abs(n) >= 100 ? 2 : 4}).replace("-", "−");
  function written({value, unit}) {
    if (value == null) return "Not available";
    if (typeof value !== "number") return String(value);
    if (unit === "percent") return pct(value, 2);
    if (unit === "money") return accountMoney(value);
    if (unit === "points") return `${big(value)} points`;
    if (unit === "times") return `${big(value)}×`;
    if (/^[A-Z]{3}$/.test(unit)) return Math.abs(value) >= 1e6 ? `${big(value)} ${unit}` : money(value, unit);
    return big(value);
  }
  const KINDS = {"market price": "Market price", "published data": "Published data", calculated: "Calculated", "your choice": "Your choice", estimate: "Estimate", assumption: "Assumption"};
  const WHY = {delayed: "This number is late.", estimated: "This is an estimate, not a reported number.", missing: "Something is missing here."};
  const dated = d => /^\d{4}-\d\d-\d\d/.test(d) ? day(d) : d;

  // What the box says, in one form for the page and for Copy
  function about() {
    const {figure: f, row, value} = path.at(-1);
    const inputs = row?.inputs?.length ? row.inputs : f.inputs, mark = row?.mark || f.mark;
    return {name: f.name, row: row?.name, value, kind: KINDS[row?.kind || f.kind] || "", source: row?.source || f.source, as_of: row?.as_of || f.as_of,
      formula: row?.formula || f.formula, inputs, mark, why: mark && (row?.why || f.why || WHY[mark]), notes: [...row?.notes || [], ...f.notes || []], missing: f.missing, at: new Date(shown.answer.at)};
  }

  function draw() {
    const a = about(), can = name => shown.answer.figures.get(plain(name)), here = path.at(-1).figure;
    const line = [a.kind, a.source && `from ${a.source.replace(/^(Your|What|The|Bond|Futures|Option|Prices|Past|Reports|Shares|Fund|Growth) /, w => w.toLowerCase())}`, a.as_of && `data up to ${dated(a.as_of)}`].filter(Boolean).join(", ");
    box.innerHTML = `<header><b id="trailName">${safe(a.name)}${a.row && plain(a.row) !== plain(a.name) ? `, ${safe(a.row)}` : ""}</b>${a.value ? `<span>${safe(a.value)}</span>` : ""}</header>
      <p>${safe(line)}</p>
      ${a.mark ? `<p><span class="sign" data-mark="${safe(a.mark)}"></span>${safe(a.why)}</p>` : ""}
      ${a.formula ? `<p class="how">${safe(a.formula)}</p>` : ""}
      ${a.inputs.length ? `<table>${a.inputs.map((i, n) => {
        const next = can(i.name), text = written(i);
        return `<tr><td>${next && next !== here ? `<button type="button" data-next="${n}" title="See how this was worked out">${safe(i.name)}</button>` : safe(i.name)}<small>${[KINDS[i.kind], safe(i.source), i.as_of && dated(i.as_of)].filter(Boolean).join(" · ")}</small></td><td class="${typeof i.value === "string" ? "text" : ""}">${safe(text)}</td></tr>`;
      }).join("")}</table>` : ""}
      ${a.notes.map(n => `<p>${safe(n)}</p>`).join("")}
      ${a.missing ? `<p>If data is missing: ${safe(a.missing[0].toLowerCase() + a.missing.slice(1))}</p>` : ""}
      <footer>${path.length > 1 ? `<button type="button" data-do="back">Back</button>` : ""}<button type="button" data-do="copy">Copy</button><button type="button" data-do="sources">Data sources</button>
      <small style="margin-left:auto">Loaded ${shown.answer.at ? new Date(shown.answer.at).toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"}) : ""}</small></footer>`;
  }
  function place() {
    const r = shown.number.getBoundingClientRect(), wide = Math.min(document.documentElement.clientWidth, document.body.getBoundingClientRect().right);
    const {offsetWidth: w, offsetHeight: h} = box, room = innerHeight - r.bottom;
    const top = room > h + 12 || room > r.top ? Math.min(r.bottom + 6, Math.max(8, innerHeight - h - 8)) : Math.max(8, r.top - h - 6);
    box.style.left = `${Math.max(8, Math.min(wide - w - 8, r.left)) + scrollX}px`;
    box.style.top = `${top + scrollY}px`;
  }
  const shownText = number => {
    const small = number.querySelector("small,.local");
    return (small ? before(number, small) || number.textContent : number.textContent).replace(/\s+/g, " ").trim().slice(0, 40);
  };
  function open(found, focus) {
    shown = found;
    from = found.number;
    path = [{figure: found.figure, row: found.row, value: found.value || shownText(found.number)}];
    box.hidden = false;
    draw();
    place();
    if (focus) box.focus({preventScroll: true});
  }
  function close(back) {
    if (box.hidden) return;
    box.hidden = true;
    if (back && from?.isConnected) from.focus({preventScroll: true});
  }

  const asText = () => {
    const a = about();
    return [`${a.name}${a.row ? `, ${a.row}` : ""}: ${a.value || ""}`, [a.kind, a.source, a.as_of].filter(Boolean).join(", "), a.why, a.formula,
      ...a.inputs.map(i => `- ${i.name}: ${typeof i.value === "number" ? i.value : i.value ?? "not available"}${i.unit && !["text", "number"].includes(i.unit) && typeof i.value === "number" ? ` (${i.unit === "money" ? shownPortfolio.currency : i.unit === "percent" ? "1 = 100%" : i.unit})` : ""}  [${[i.kind, i.source, i.as_of].filter(Boolean).join(", ")}]`),
      ...a.notes, a.missing && `If data is missing: ${a.missing}`, `Loaded ${a.at.toISOString()} from ${shown.answer.url}`].filter(Boolean).join("\n");
  };
  box.onclick = async e => {
    const {next, do: what} = e.target.dataset;
    if (next !== undefined) {
      const input = about().inputs[next], figure = shown.answer.figures.get(plain(input.name));
      path.push({figure, row: detailOf(figure, path[0].row?.name, input.name), value: written(input)});
    } else if (what === "back") path.pop();
    else if (what === "sources") { close(); return goToTab("quality"); }
    else if (what === "copy") {
      try {
        await navigator.clipboard.writeText(asText());
        e.target.textContent = "Copied";
      } catch { e.target.textContent = "Couldn't copy"; }
      return;
    } else return;
    draw();
    place();
    box.focus({preventScroll: true});
  };

  document.addEventListener("click", e => {
    if (box.contains(e.target) || !e.target.isConnected) return;    // the box may just have drawn itself again
    const found = !String(getSelection()) && find(e.target);
    if (!found || (found.number.dataset.how === undefined && getComputedStyle(found.number).cursor === "pointer")) return close();
    if (!box.hidden && from === found.number) return close();
    open(found);
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !box.hidden) { e.stopPropagation(); return close(true); }
    const cell = document.activeElement;
    if (e.ctrlKey || e.metaKey || e.altKey || cell?.dataset?.stop === undefined) return;
    if (e.key === "Enter" || e.key === " ") {
      const found = find(cell);
      if (found) { e.preventDefault(); open(found, true); }
    }
    const step = {ArrowDown: [1, 0], ArrowUp: [-1, 0], ArrowRight: [0, 1], ArrowLeft: [0, -1]}[e.key];
    if (!step || !cell.matches("td,th")) return;
    // The arrow keys move between the numbers of a table, which is one stop for Tab
    const table = cell.closest("table");
    for (let r = cell.parentElement.rowIndex + step[0], c = cell.cellIndex + step[1]; table.rows[r]?.cells[c]; r += step[0], c += step[1]) {
      const next = table.rows[r].cells[c];
      if (find(next)?.number !== next) continue;
      e.preventDefault();
      cell.tabIndex = -1;
      next.tabIndex = 0;
      next.dataset.stop = "";
      return next.focus();
    }
  });
  addEventListener("resize", () => close());
  addEventListener("hashchange", () => close());

  // ---------------------------------------------------------------- where the latest prices are from
  let askedFor = "", askedAt = 0;
  async function prices() {
    const symbols = [current, ...latestPortfolio?.holdings.map(h => h.symbol) || [], ...watched.map(w => w.symbol)].join();
    if (!symbols || (symbols === askedFor && Date.now() - askedAt < 60_000)) return;
    askedFor = symbols;
    askedAt = Date.now();
    await api(`/api/sources/prices${current ? `?chart=${encodeURIComponent(current)}` : ""}`).catch(() => { askedFor = ""; });    // the numbers are there without it
  }
  document.addEventListener("portfolio", prices);
  document.addEventListener("watchlistchanged", prices);
  document.addEventListener("chartchosen", prices);
  prices();
  window.trails = {answers, PLACES, find};    // to look into them from the browser's console
})();
