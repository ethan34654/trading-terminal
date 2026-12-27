// The line above every graph: what it shows, what its two sides count, and a button that saves its points as an Excel file.
// Every other table of the page gets the button too, by itself, see the end of this file. Loaded before the rest of the page, because every section draws with it. chart_export.py makes the file.
//
// graphs.add(box, read) each time a graph is drawn. read() is asked again when the button is clicked, so the file has what is on the
// screen then. It gives nothing if there is no graph, or
//   {title, x, y: what the bottom and the side count, symbols: [tickers, whose names the file looks up], about: [[name, text], ...],
//    account: true for a graph of the open portfolio, source, chart: "line", "column", "bar", "stacked", "scatter", "pie", "candles" or "",
//    plot: [columns that are drawn], columns: [[name, kind], ...], rows: a function that gives the rows}
// The kinds are those of Column in chart_export.py. A percentage is a fraction, so 0.05 with "percent" is 5%.
const graphs = (() => {
  document.head.append(Object.assign(document.createElement("style"), {textContent: `
    .graphHead{display:flex;gap:4px 12px;align-items:center;margin:8px 0 4px;min-width:0;text-align:left}
    .graphHead>div{flex:1;min-width:0;color:var(--dim);font-size:12px;line-height:1.35}
    .graphHead b{color:var(--text);font-weight:600;font-size:13px;margin-right:8px}
    .graphHead .plain{flex:none;display:inline-flex;align-items:center;gap:5px;color:var(--dim)}
    .graphHead .plain:hover:enabled{color:var(--text)}
    /* Many sections stretch every svg in them to the size of their graph, and the button's icon has to stay small there too */
    .graphHead .plain svg{display:block;flex:none;width:13px!important;height:13px!important;margin:0;fill:none;stroke:currentColor;stroke-width:1.5}
    .graphHead .plain path{stroke:inherit;stroke-width:inherit;fill:none}
    .graphHead .problem{color:var(--down)}
    .graphHead:has(+[hidden]),.graphHead:has(+:empty){display:none}
    .pie>.graphHead{flex:1 0 100%;margin-bottom:-12px}
    .dashItem .graphHead{margin:0 0 2px}.dashItem .graphHead b{display:none}`}));
  const ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v8M4.500 7 8 10.500 11.500 7M2.500 13.500h11"/></svg>';
  const heads = new WeakMap();    // {box: its line}
  const minus = text => String(text).replace(/−/g, "-");
  // Some names come ready for the page, with &amp; for &
  const plainText = text => { const box = document.createElement("textarea"); box.innerHTML = text; return box.value; };
  const written = text => /&[a-z#0-9]+;/i.test(text) ? plainText(text) : String(text);

  // Bars lie on their side. A pie, a table and a graph of links have no side for what they count
  const sidesOf = ({x, y, chart = "line"}) => (chart === "bar" && !x ? [y && `Across: ${y}`] : [y && `${["pie", ""].includes(chart) ? "Shows" : "Up"}: ${y}`, x && `Across: ${x}`]).filter(Boolean).join(". ");

  // Whether the heading just above says the same already
  function headed(head, title) {
    const same = text => text.replace(/\s+/g, " ").trim().toLowerCase() === written(title).trim().toLowerCase();
    for (let el = head.previousElementSibling || head.parentElement?.previousElementSibling, i = 0; el && i < 4; el = el.previousElementSibling, i++) if (/^(H[2-4]|SUMMARY)$/.test(el.tagName)) return same(el.textContent);
    return false;
  }

  function line(box) {
    const head = Object.assign(document.createElement("div"), {className: "graphHead"});
    head.innerHTML = `<div><b></b><span></span> <span class="problem" role="status"></span></div><button type="button" class="plain">${ICON}Excel</button>`;
    head.lastChild.onclick = e => { e.stopPropagation(); save(head); };
    heads.set(box, head);
    return head;
  }

  // inside: puts the line in the box, for one that is written anew each time and whose place on the page leaves no room above it
  function add(box, read, {inside = false} = {}) {
    if (!box) return;
    const head = heads.get(box) || line(box);
    head.read = read;
    head.table = null;    // no longer one that a table got by itself
    if (inside) { if (box.firstChild !== head) box.prepend(head); }
    else if (box.previousElementSibling !== head) box.before(head);
    const spec = read();
    head.hidden = !spec;
    if (!spec) return;
    const [title, sides] = head.querySelectorAll("b,span");
    title.textContent = written(spec.title);
    title.hidden = headed(head, spec.title);
    sides.textContent = written(sidesOf(spec));
    label(head, spec.title, "graph");
  }

  function label(head, title, what) {
    head.lastChild.title = `Save the numbers of this ${what} as an Excel file`;
    head.lastChild.setAttribute("aria-label", `Save the numbers of “${written(title)}” as an Excel file`);
  }

  async function save(head) {
    const button = head.lastChild, problem = head.querySelector(".problem");
    problem.textContent = "";
    button.disabled = true;
    try {
      const {rows, columns, ...spec} = head.read() || {};
      const list = rows ? rows() : [];
      if (!list.length) throw new Error(`this ${head.table ? "table" : "graph"} has no numbers yet`);
      const body = JSON.stringify({...spec, columns: columns.map(([name, kind]) => ({name, kind})), rows: list.map(row => row.map(v => typeof v === "number" && !Number.isFinite(v) ? null : v ?? null))},
        (_, v) => typeof v === "string" ? minus(written(v)) : v);
      const reply = await fetch("/api/export/graph", {method: "POST", headers: {"Content-Type": "application/json", "X-Portfolio": shownPortfolio.id}, body})
        .catch(() => { throw new Error("the app isn't answering. Check that its window is still open."); });
      if (!reply.ok) throw new Error((await reply.json().catch(() => ({}))).detail || "the app couldn't make the file");
      const name = /filename="([^"]+)"/.exec(reply.headers.get("Content-Disposition"))[1];
      const link = Object.assign(document.createElement("a"), {href: URL.createObjectURL(await reply.blob()), download: name});
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    } catch (e) {
      problem.textContent = `Couldn't export: ${e.message}`;
    }
    button.disabled = false;
  }

  // Lines that have their own dates or places, as one row for each place. sets: [[[place, value], ...], ...]
  function join(sets) {
    const rows = new Map();
    sets.forEach((points, i) => points.forEach(([at, value]) => {
      if (!rows.has(at)) rows.set(at, [at, ...sets.map(() => null)]);
      rows.get(at)[i + 1] = value;
    }));
    return [...rows.values()].sort((a, b) => a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0);
  }

  // The points of a line from two lists of the same length
  const zip = (places, values) => places.map((at, i) => [at, values[i]]);
  // A graph of lines. sets: [{name, points: [[place, value], ...], kind}, ...]. at: the name and kind of the places, per: what the values
  // are divided by, which is 100 for percentages that aren't fractions
  const lines = ({at = ["Date", "date"], kind = "number", per = 1, ...spec}, sets) => !sets.some(s => s.points.length) ? null : ({x: at[0], chart: "line", ...spec,
    columns: [at, ...sets.map(s => [s.name, s.kind || kind])], rows: () => join(sets.map(s => s.points.map(([x, v]) => [x, v == null ? null : v / per])))});

  // ---------------------------------------------------------------- bars inside a table, and tables whose cells are colored
  // The table on the page has their numbers, so it is read from there. Numbers become numbers again, as exact as the page writes them
  const HIDDEN = ".unseen,.barScale,.barLines,.logo,.monthLine,svg,style,button.plain";
  function words(cell, full) {
    const copy = cell.cloneNode(true), boxes = [...cell.querySelectorAll("input,select,textarea")];
    copy.querySelectorAll("input,select,textarea").forEach((x, i) => {    // what is filled in, which a copy doesn't have
      const box = boxes[i];
      x.replaceWith(box.type === "checkbox" ? box.checked ? "Yes" : "No" : box.tagName === "SELECT" ? box.selectedOptions[0]?.textContent || "" : box.value);
    });
    if (full) {    // what stands on a line of its own, such as the name of a company below its ticker, is a detail like small text
      const now = [...cell.querySelectorAll("*")];
      [...copy.querySelectorAll("*")].forEach((x, i) => {
        if (x.matches("[aria-hidden]") && x.textContent.trim().length < 2) x.textContent = "";
        else if (x.previousSibling && x.previousSibling.textContent.trim() && !/^(inline|none)/.test(getComputedStyle(now[i]).display)) x.classList.add("dim");
      });
    }
    copy.querySelectorAll(HIDDEN).forEach(x => x.remove());
    const small = [...copy.querySelectorAll("small,.dim,.anDim,.local")].filter(x => x !== copy).map(x => { const text = x.textContent.trim(); x.remove(); return text; }).filter(Boolean);
    const main = copy.textContent.replace(/\s+/g, " ").trim();
    return main ? [main, small.join(", ")] : [small.join(", "), ""];
  }
  const NUMBER = /^([+±-]*)([^\d\s.,+±-]{0,4})([\d,]*\.?\d+)([KMBT]?)(%|×| points?)?$/;
  function number(text) {
    const m = NUMBER.exec(minus(text));
    if (!m) return null;
    const value = Number(m[3].replace(/,/g, "")) * ({K: 1e3, M: 1e6, B: 1e9, T: 1e12}[m[4]] || 1) * (m[1].includes("-") ? -1 : 1);
    return {value: m[5] === "%" ? Number((value / 100).toPrecision(12)) : value, unit: m[5] === "%" ? "percent" : m[2] ? "money" : "number", sign: m[2], fine: /\.\d\d/.test(m[3])};
  }
  const EMPTY = /^(n\/a|–|-|Not available|)$/;
  const DAY = /^[A-Z][a-z]{2} \d{1,2}, \d{4}$/;
  // {columns, rows} of a table on the page. The names above groups of rows become a column of their own. full: also what is written
  // small next to a number, as one more column, and dates as dates
  function read(table, {full = false} = {}) {
    const list = [...table.rows], head = [], named = !!list[0]?.querySelector("th:not([scope=row])");    // some have no names above their columns
    for (const cell of list[0]?.cells || []) for (let i = 0; i < cell.colSpan; i++) head.push(named ? words(cell, full)[0] : i || cell.cellIndex ? "Value" : "Name");
    const double = full && named && list.length > 2 && list[1].cells.length === head.length && [...list[1].cells].every(cell => cell.tagName === "TH");    // names above names, such as Calls above Bid
    if (double) [...list[1].cells].forEach((cell, i) => { const name = words(cell, full)[0]; head[i] = head[i] && name && head[i] !== name ? `${head[i]}: ${name}` : head[i] || name; });
    const rows = [], groups = [];
    let group = "";
    for (const row of list.slice(named + double)) {
      if (row.cells.length === 1 && head.length > 1) { group = words(row.cells[0], full)[0]; continue; }
      const cells = [];
      for (const cell of row.cells) { cells.push(words(cell, full)); for (let i = 1; i < cell.colSpan; i++) cells.push(["", ""]); }
      rows.push(cells);
      groups.push(group);
    }
    const columns = [], made = rows.map(() => []);
    head.forEach((name, c) => {
      const texts = rows.map(r => r[c] || ["", ""]), found = texts.map(([text]) => number(text)), known = found.filter(Boolean);
      if (texts.every(([text]) => !text)) return;    // only bars
      // full: a few that aren't numbers, such as "~ 43.6×", stay in a column of numbers as they are
      const numeric = known.length && (full ? (c > 0 || texts.every(([text]) => /[.$]/.test(text) || EMPTY.test(text))) && known.length >= .7 * texts.filter(([text]) => !EMPTY.test(text)).length : c > 0 && texts.every(([text], i) => found[i] || EMPTY.test(text)));
      const units = new Set(known.map(n => n.unit)), signs = [...new Set(known.map(n => n.sign))];
      const kind = full && numeric && (units.size > 1 || units.has("money") && signs.length > 1) ? "mixed" : !numeric || units.size > 1 ? "text" : known[0].unit === "percent" && known.some(n => n.fine) ? "yield" : known[0].unit;
      const called = name.replace(/ [▲▼]$/, "") || (!c ? "Name" : full ? "Note" : `Column ${c + 1}`);
      if (full && kind === "text" && texts.some(([text]) => DAY.test(text)) && texts.every(([text]) => DAY.test(text) || EMPTY.test(text))) {
        columns.push([called, "date"]);
        texts.forEach(([text], i) => made[i].push(DAY.test(text) ? new Date(`${text} UTC`).toISOString().slice(0, 10) : null));
      } else {
        columns.push([called + (kind === "money" && signs.length === 1 ? `, ${signs[0]}` : ""), kind]);
        texts.forEach(([text, small], i) => made[i].push(kind === "text" ? EMPTY.test(text) ? null : c && !full || !small ? text : `${text} (${small})` : kind === "mixed" && found[i] ? text : found[i]?.value ?? (EMPTY.test(text) ? null : text)));
      }
      if (!full || kind === "text" || !texts.some(([, small]) => small)) return;
      const notes = texts.map(([, small]) => number(small)), whole = notes.every((n, i) => n ? n.unit === "percent" : !texts[i][1]);
      columns.push([`${called}, ${whole && !called.includes("%") ? "%" : "details"}`, whole ? "yield" : "text"]);
      texts.forEach(([, small], i) => made[i].push(whole ? notes[i]?.value ?? null : small || null));
    });
    if (groups.some(Boolean)) {
      columns.splice(1, 0, ["Group", "text"]);
      made.forEach((row, i) => row.splice(1, 0, groups[i]));
    }
    return {columns, rows: () => made};
  }
  // A table with bars or colored cells. spec: as for add, without columns and rows, or a function that gives it
  function table(el, spec, options) {
    if (!el) return;
    let place = el;
    for (const box of [el.parentElement, el.parentElement?.parentElement]) if (box && /auto|scroll/.test(getComputedStyle(box).overflowX)) { place = box; break; }    // inside it the line would scroll away
    add(place, () => {
      const now = typeof spec === "function" ? spec() : spec;
      return now && el.rows.length > 1 ? {chart: "", ...now, ...read(el)} : null;
    }, options);
  }

  // ---------------------------------------------------------------- every other table
  // They get the button by themselves, so a new table has it too. The name of the file comes from the headings above the table, or from
  // data-name of the table where those don't fit
  const MINE = "#panel-portfolio,#panel-dashboard,#orders,#ordersDone,#mineBonds,#mineScenarios,#ownTable,#estateTable,#sellKeep,#fmMine,#newsStocks,.glance";    // about the open portfolio
  const ABOUT = "#coSymbol,#cnSymbol,#dcfSymbol,#valSymbol,#epsSymbol,#reSymbol,#dcSymbol,#btSymbol,#fundSymbol,#reitSymbol,#ocSymbol,#vsSymbol,[data-for='dollar reports']";    // the boxes that ask which company a section is about
  const asked = new WeakMap();    // {table: the ticker its section was asked about when it was drawn}
  const own = new Map();    // {table: its line, made here}
  const clean = el => { const copy = el.cloneNode(true); copy.querySelectorAll("button.info,svg,style,.unseen").forEach(x => x.remove()); return [...copy.childNodes].map(x => x.textContent).join(" ").replace(/\s+/g, " ").trim(); };
  const tickerOf = section => {
    if (section.closest("#panel-trade") && section.querySelector("#srWays,#seaTable")) return current;
    return section.querySelector(ABOUT)?.value.trim().toUpperCase() || "";
  };
  const plain = name => /[.!…]$|^(Show|The chart as|These numbers)\b/.test(name) || name.length > 90 ? "" : name;    // not "Show the numbers"
  function nameOf(table) {
    const section = table.closest("section,.dashItem"), all = [...(section?.querySelectorAll("h2,h3,h4,summary") || [])];
    const about = section?.foldTitle || (all[0] ? clean(all[0]) : "");
    const near = all.filter(h => h.offsetParent && h.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING && (h.tagName !== "SUMMARY" || h.parentElement.contains(table))).at(-1);
    const label = (table.dataset.name || table.getAttribute("aria-label") || table.closest(".scroll,.wide")?.getAttribute("aria-label") || "").trim();
    const beside = table.closest(".glance,#newsStocks");    // your stocks, next to a form or the news
    const heading = beside ? "" : table.dataset.name || (near && near !== all[0] ? clean(near) : ""), part = beside ? "Your stocks" : plain(label) || plain(heading), symbol = beside ? "" : asked.get(table);
    return {heading, title: `${symbol ? `${symbol} ` : ""}${about}${part && part.toLowerCase() !== about.toLowerCase() ? `: ${part}` : ""}`.trim() || "Table", symbol};
  }
  const filled = table => {
    const first = table.rows[0];
    return !!first && [...table.rows].some(row => row.cells.length > 1 && !(row === first && row.querySelector("th:not([scope=row])")));
  };
  // Where the line goes: above the box the table scrolls in, and above a row of boxes if the table is in one
  function placeOf(table) {
    let place = table.closest("section .scroll,section .wide,.dashItem .scroll,.dashItem .wide") || table;
    if (place === table) for (const box of [table.parentElement, table.parentElement.parentElement]) if (!box.matches("section,.panel,.dashItem,.dashBody") && /auto|scroll/.test(getComputedStyle(box).overflowX)) { place = box; break; }
    for (let i = 0; i < 3; i++) {
      const box = getComputedStyle(place.parentElement);
      if (place.parentElement.matches("section,.panel,.dashItem")) break;
      if (!(box.display === "flex" && !box.flexDirection.startsWith("column")) && !(box.display === "grid" && box.gridTemplateColumns.split(" ").length > 1)) break;
      place = place.parentElement;
    }
    return place;
  }
  function look() {
    const drop = (table, head) => {
      own.delete(table);
      if (head.table) { head.remove(); heads.delete(head.box); }    // otherwise a graph uses it now
    };
    for (const [table, head] of own) if (!head.table || !table.isConnected || !head.box.isConnected) drop(table, head);
    for (const table of document.querySelectorAll("#panels table")) {
      let head = own.get(table), covered = false;
      if (!table.offsetParent) { if (head?.offsetParent) drop(table, head); continue; }    // only the table was hidden
      if (table.closest(".tv-lightweight-charts") || table.parentElement.closest("td")) continue;
      for (let box = table; box && !box.matches("section,.dashItem"); box = box.parentElement) if (heads.has(box) && heads.get(box) !== head) covered = true;
      if (covered || !filled(table)) { if (head) drop(table, head); continue; }
      if (!head) {
        const box = placeOf(table);
        own.set(table, head = Object.assign(line(box), {box, table}));
      }
      if (head.box.previousElementSibling !== head) head.box.before(head);
      const {heading, title} = nameOf(table), shown = head.querySelector("b");
      const quiet = !heading || headed(head, heading);
      if (shown.hidden !== quiet) shown.hidden = quiet;    // only a change, because the page is watched
      if (head.said === title + heading) continue;
      head.said = title + heading;
      shown.textContent = heading;
      label(head, title, "table");
      head.read = () => {
        const {title, symbol} = nameOf(table), {columns, rows} = read(table, {full: true});
        return {title: title.slice(0, 300), symbols: symbol ? [symbol] : [], account: !!table.closest(MINE), chart: "", about: [["What it has", "What the page showed when this file was saved"]], columns, rows};
      };
    }
  }
  let waiting = false;
  function lookSoon() {
    if (waiting) return;
    waiting = true;
    setTimeout(() => { waiting = false; look(); }, 150);
  }
  document.addEventListener("DOMContentLoaded", () => new MutationObserver(changes => {
    for (const {type, target} of changes) if (type === "childList" && target.nodeType === 1) {
      const table = target.closest("table") || target.querySelector?.(":scope>table"), section = table?.closest("section");
      if (section) asked.set(table, tickerOf(section));
    }
    lookSoon();
  }).observe(document.getElementById("panels"), {childList: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden", "open"]}));

  return {add, table, join, zip, lines, read};
})();
