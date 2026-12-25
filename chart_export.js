// The line above every graph: what it shows, what its two sides count, and a button that saves its points as an Excel file.
// Loaded before the rest of the page, because every section draws with it. chart_export.py makes the file.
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
    .graphHead .plain{flex:none;display:inline-flex;align-items:center;gap:5px;padding:2px 8px;font-size:12px;color:var(--dim)}
    .graphHead .plain:hover:enabled{color:var(--text)}
    .graphHead svg{display:block;width:13px;height:13px;fill:none;stroke:currentColor;stroke-width:1.5}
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
    const same = text => text.trim().toLowerCase() === written(title).trim().toLowerCase();
    for (let el = head.previousElementSibling || head.parentElement?.previousElementSibling, i = 0; el && i < 4; el = el.previousElementSibling, i++) if (/^H[2-4]$/.test(el.tagName)) return same(el.textContent);
    return false;
  }

  // inside: puts the line in the box, for one that is written anew each time and whose place on the page leaves no room above it
  function add(box, read, {inside = false} = {}) {
    if (!box) return;
    let head = heads.get(box);
    if (!head) {
      head = Object.assign(document.createElement("div"), {className: "graphHead"});
      head.innerHTML = `<div><b></b><span></span> <span class="problem" role="status"></span></div><button type="button" class="plain">${ICON}Excel</button>`;
      head.lastChild.onclick = e => { e.stopPropagation(); save(head); };
      heads.set(box, head);
    }
    head.read = read;
    if (inside) { if (box.firstChild !== head) box.prepend(head); }
    else if (box.previousElementSibling !== head) box.before(head);
    const spec = read();
    head.hidden = !spec;
    if (!spec) return;
    const [title, sides] = head.querySelectorAll("b,span");
    title.textContent = written(spec.title);
    title.hidden = headed(head, spec.title);
    sides.textContent = written(sidesOf(spec));
    head.lastChild.title = "Save the numbers of this graph as an Excel file";
    head.lastChild.setAttribute("aria-label", `Save the numbers of “${written(spec.title)}” as an Excel file`);
  }

  async function save(head) {
    const button = head.lastChild, problem = head.querySelector(".problem");
    problem.textContent = "";
    button.disabled = true;
    try {
      const {rows, columns, ...spec} = head.read() || {};
      const list = rows ? rows() : [];
      if (!list.length) throw new Error("this graph has no numbers yet");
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
  function words(cell) {
    const copy = cell.cloneNode(true);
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
  // {columns, rows} of a table on the page. The names above groups of rows become a column of their own
  function read(table) {
    const list = [...table.rows], head = [];
    for (const cell of list[0]?.cells || []) for (let i = 0; i < cell.colSpan; i++) head.push(words(cell)[0]);
    const rows = [], groups = [];
    let group = "";
    for (const row of list.slice(1)) {
      if (row.cells.length === 1 && head.length > 1) { group = words(row.cells[0])[0]; continue; }
      const cells = [];
      for (const cell of row.cells) { cells.push(words(cell)); for (let i = 1; i < cell.colSpan; i++) cells.push(["", ""]); }
      rows.push(cells);
      groups.push(group);
    }
    const columns = [], made = rows.map(() => []);
    head.forEach((name, c) => {
      const texts = rows.map(r => r[c] || ["", ""]), found = texts.map(([text]) => number(text)), known = found.filter(Boolean);
      if (texts.every(([text]) => !text)) return;    // only bars
      const numeric = c > 0 && known.length && texts.every(([text], i) => found[i] || EMPTY.test(text));
      const units = new Set(known.map(n => n.unit)), signs = [...new Set(known.map(n => n.sign))];
      const kind = !numeric || units.size > 1 ? "text" : known[0].unit === "percent" && known.some(n => n.fine) ? "yield" : known[0].unit;
      columns.push([(name || (c ? `Column ${c + 1}` : "Name")) + (kind === "money" && signs.length === 1 ? `, ${signs[0]}` : ""), kind]);
      texts.forEach(([text, small], i) => made[i].push(kind === "text" ? EMPTY.test(text) ? null : c || !small ? text : `${text} (${small})` : found[i]?.value ?? null));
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

  return {add, table, join, zip, lines, read};
})();
