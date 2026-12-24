// The dashboard: widgets that you add, drag, resize and rearrange. Uses $, api, retry, clock, lastChart, goToTab and REFRESH_MS from
// index.html and the helpers of elements.js. The widgets of the existing sections are in dashboard_widgets.js.
//
// Any script can offer a widget, before or after this one has loaded:
//
//   (window.dashboardWidgets ??= []).push({
//     id: "movers",                      // saved with the layout, so don't change it later
//     name: "Biggest movers",
//     group: "Markets and news",         // its heading in the list of widgets
//     size: [6, 7],                      // columns out of 12, and rows of 44 pixels
//     open: stock => goToTab("market"),  // optional: what a click on the title does
//     stock: true,                       // optional: every copy of the widget shows a stock that the person picks
//     follows: true,                     // optional, with stock: shows the stock last opened in Trade until the person fixes it to one.
//                                        // draw then also gets follow: {symbol, period, interval}, or null for a fixed one
//     clear(box) {},                     // optional: runs before box is thrown away, for example to drop a chart
//     on: ["portfolio"],                 // optional: events on the document after which it is drawn again
//     every: 60,                         // optional: minutes between updates, if 3 is too often
//     async draw(box, {stock, get}) {    // fills box, which stays the same element for every update
//       const r = await get("/api/movers");    // like api, but widgets that ask for the same get one answer
//       box.textContent = r.text;              // text from outside never goes in as HTML, and there are no ids in here
//       return "Source: Yahoo";                // the line below it. Or {source, at}, if the figures are from an earlier time
//     }
//   });
//
// draw only runs while the dashboard is on screen. If it throws, the box keeps what it had and the message is shown below it.
(() => {
  const {el, button, remover} = elements;
  const COLUMNS = 12, ROW = 44, GAP = 10;    // a row includes the gap below it
  const MIN_W = 3, MIN_H = 3, MAX_H = 24;
  const PHONE = 700;                         // narrower than this, the widgets stand below each other
  const SHARE_MS = 60 * 1000;
  // What a new dashboard starts with. Nothing here that makes many requests, because this is the first page of the app
  const STANDARD = [["performance", 0, 0, 8, 8], ["mix", 8, 0, 4, 8], ["holdings", 0, 8, 6, 7], ["watchlist", 6, 8, 6, 7], ["news", 0, 15, 6, 8], ["earnings", 6, 15, 6, 8]];

  const style = document.createElement("style");
  style.textContent = `
    #dashBar{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;justify-content:space-between}
    #dashBar h2{margin:0}
    #dashBar.on{position:sticky;top:var(--top);z-index:4;background:var(--panel);border:1px solid var(--act);border-radius:6px;padding:10px 14px}
    #dashHint{margin:0;color:var(--dim)}
    #dashHint[hidden]{display:none}
    #dashSays{color:var(--act)}
    #dashSays:empty{display:none}
    #dash{position:relative}
    .dashItem{position:absolute;display:flex;flex-direction:column;background:var(--panel);border:1px solid var(--line);border-radius:4px;overflow:hidden;scroll-margin-top:calc(var(--top) + 130px)}
    .dashItem header{flex:none;display:flex;align-items:center;gap:8px;min-height:36px;padding:4px 12px 0}
    .dashItem h3{font-size:14px;margin:0;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .dashItem h3 button{display:block;max-width:100%;padding:0;background:none;color:inherit;text-align:left;overflow:hidden;text-overflow:ellipsis}
    .dashItem h3 button:hover:enabled{filter:none;text-decoration:underline}
    .dashItem h3 button:focus-visible{outline-offset:-2px}
    .dashBody{flex:1;min-height:0;overflow:auto;padding:4px 12px}
    .dashItem footer{flex:none;padding:4px 12px 6px;color:var(--dim);font-size:12px}
    .dashItem footer.bad{color:var(--act)}
    .dashItem :is(.dashMove,.dashRemove,.dashSize,form){display:none}
    #dash.on .dashItem{border-color:var(--edge)}
    #dash.on .dashItem header{cursor:grab;touch-action:none;user-select:none;background:var(--bg);padding-block:4px}
    #dash.on .dashBody{opacity:.55;margin-top:4px}
    #dash.on .dashItem :is(.dashMove,.dashRemove){display:block;background:none;color:var(--dim);padding:4px 8px;font-size:16px;line-height:1.2}
    #dash.on .dashItem :is(.dashMove,.dashRemove):hover:enabled{filter:none;color:var(--text)}
    #dash.on .dashMove{cursor:grab;margin-left:-8px}
    #dash.on .dashRemove{margin-right:-8px}
    #dash.on .dashSize{display:block;position:absolute;right:0;bottom:0;width:28px;height:28px;padding:0;background:none;cursor:nwse-resize;touch-action:none}
    #dash.narrow .dashSize{cursor:ns-resize!important}
    .dashSize::after{content:"";position:absolute;right:6px;bottom:6px;width:10px;height:10px;border:solid var(--dim);border-width:0 2px 2px 0}
    #dash.on .dashSize:is(:hover,:focus-visible)::after{border-color:var(--act)}
    #dash.on .dashSize:focus-visible{outline-offset:-4px}
    #dash.on .dashItem form{display:flex;gap:8px;padding:6px 36px 8px 14px}
    #dash.on .dashItem form input{width:110px;flex:0 1 auto;min-width:0}
    .dashItem form [hidden]{display:none}
    #dash.on .dashItem form+footer{display:none}
    #dash.on .dashItem.held{z-index:3;border-color:var(--act);box-shadow:0 8px 24px #0008}
    #dash.on .dashItem.held header{cursor:grabbing}
    #dashGhost{position:absolute;border:2px dashed var(--act);border-radius:6px}
    #dashEmpty{color:var(--dim);margin:0}
    @media (prefers-reduced-motion:no-preference){#dash.on .dashItem:not(.held){transition:left .15s,top .15s}}`;
  document.head.append(style);

  const panel = $("panel-dashboard");
  const grid = el("div", {id: "dash"});
  const says = el("span", {id: "dashSays", aria: {role: "status"}});
  const spoken = el("span", {aria: {role: "status"}, style: "position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)"});
  const bar = el("div", {id: "dashBar"}), hint = el("p", {id: "dashHint"});
  panel.append(bar, hint, grid, spoken);

  const offered = () => window.dashboardWidgets || [];
  const find = type => offered().find(d => d.id === type);
  // A widget that follows the Trade tab shows the stock last opened there, or before there is one the stock it had
  const follows = item => Boolean(find(item.type)?.follows && !item.pinned);
  const stockOf = item => follows(item) && lastChart?.symbol || item.stock;
  const nameOf = item => `${find(item.type)?.name || "Missing widget"}${stockOf(item) ? `: ${stockOf(item)}` : ""}`;
  const isOpen = () => panel.classList.contains("open") && !document.hidden;

  let items = [];          // [{id, type, stock, pinned, wide, narrow, node, ...}]
  let editing = false, loaded = false;
  let phone = false;       // whether the widgets stand below each other now
  let undoDrag = null;     // set while a widget is being dragged or resized

  // ---------------------------------------------------------------- where the widgets go
  // A box is {id, x, y, w, h}. Boxes always fall upwards until they touch another one, so their order from top to bottom,
  // together with their column and size, says everything about the layout.
  const columns = () => phone ? 1 : COLUMNS;
  const inOrder = (a, b) => a.y - b.y || a.x - b.x;
  const besides = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w;    // they share a column

  function stack(boxes) {
    const bottom = Array(columns()).fill(0);
    return boxes.map(b => {
      const y = Math.max(...bottom.slice(b.x, b.x + b.w));
      bottom.fill(y + b.h, b.x, b.x + b.w);
      return {...b, y};
    });
  }

  function boxesNow() {
    if (!phone) return stack(items.map(i => ({id: i.id, ...i.wide})).sort(inOrder));
    // Until something is moved on a phone, it follows the wide layout. What was added since then comes last.
    const wide = items.toSorted((a, b) => inOrder(a.wide, b.wide));
    return stack(wide.map((i, at) => ({id: i.id, x: 0, w: 1, y: i.narrow?.y ?? 1e6 + at, h: i.narrow?.h ?? i.wide.h})).sort(inOrder));
  }

  // The boxes after one of them is held at column x with its top at y, which can be between two rows
  function moved(boxes, id, x, y) {
    const from = boxes.find(b => b.id === id), others = boxes.filter(b => b !== from).sort(inOrder);
    const held = {...from, x};
    // A box makes way once the edge that comes towards it is past its middle
    const edge = b => b.y >= from.y + from.h ? y + from.h : y;
    const at = others.findIndex(b => besides(b, held) && b.y + b.h / 2 > edge(b));
    others.splice(at < 0 ? others.length : at, 0, held);
    return stack(others);
  }

  function resized(boxes, id, w, h) {
    return stack(boxes.toSorted(inOrder).map(b => b.id !== id ? b
      : {...b, w: phone ? 1 : Math.max(MIN_W, Math.min(COLUMNS - b.x, w)), h: Math.max(MIN_H, Math.min(MAX_H, h))}));
  }

  function put(node, b) {
    node.style.left = `calc((100% + ${GAP}px) * ${b.x / columns()})`;
    node.style.width = `calc((100% + ${GAP}px) * ${b.w / columns()} - ${GAP}px)`;
    node.style.top = `${b.y * ROW}px`;
    node.style.height = `${b.h * ROW - GAP}px`;
  }

  function place(boxes, except) {
    for (const b of boxes) if (b.id !== except) put(items.find(i => i.id === b.id).node, b);
    grid.style.height = `${Math.max(0, ...boxes.map(b => b.y + b.h)) * ROW}px`;
  }

  function keep(boxes) {
    for (const {id, x, y, w, h} of boxes) {
      const item = items.find(i => i.id === id);
      if (phone) item.narrow = {y, h};
      else item.wide = {x, y, w, h};
    }
    place(boxes);
    save();
  }

  // ---------------------------------------------------------------- saving
  let saving = false, again = false;
  let unsaved = null;    // after a problem: what to save once more, {standard}
  const saveAgain = retry(() => { if (unsaved) save(unsaved.standard); });
  const written = () => items.map(({id, type, stock, pinned, wide, narrow}) => ({id, type, stock, pinned, wide, narrow}));
  async function save(standard = false) {
    if (saving) return again = true;
    saving = true;
    try {
      await api("/api/dashboard", {widgets: standard ? null : written()}, "PUT");
      says.textContent = "";
      unsaved = null;
      saveAgain.worked();
    } catch (e) {
      says.textContent = `The layout isn't saved yet: ${e.message}`;
      unsaved = {standard};
      saveAgain.failed();
    }
    saving = false;
    if (again) {
      again = false;
      save();
    }
  }

  // ---------------------------------------------------------------- filling the widgets
  const answers = new Map();
  function get(url) {
    const had = answers.get(url);
    if (had && Date.now() - had.at < SHARE_MS) return had.reply;
    const reply = api(url);
    answers.set(url, {at: Date.now(), reply});
    reply.catch(() => { if (answers.get(url)?.reply === reply) answers.delete(url); });
    return reply;
  }

  async function fill(item) {
    const def = find(item.type);
    if (!def) return;
    if (!isOpen()) return item.stale = true;
    if (def.stock && !stockOf(item)) {
      delete item.body.dataset.waiting;
      item.body.replaceChildren(el("p", {className: "dim"}, follows(item) ? "This shows the stock you last opened in the Trade tab. Open one there first." : "No stock picked yet. Click Customize, then type a company or ticker in this widget."));
      item.stale = false;
      item.drawn = Date.now();
      return;
    }
    if (item.busy) return item.again = true;
    item.busy = true;
    item.stale = false;
    const {body, foot} = item, stock = stockOf(item);
    let text, bad = false;
    try {
      const found = await def.draw(body, {stock, get, follow: follows(item) ? lastChart : null}) || "";
      const {source, at = Date.now()} = typeof found === "string" ? {source: found} : found;
      const then = new Date(at), today = then.toDateString() === new Date().toDateString();
      text = `${source ? `${source}. ` : ""}Updated ${today ? `at ${then.toLocaleTimeString()}` : then.toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"})}`;
      item.drawn = Date.now();
      item.retry.worked();
    } catch (e) {
      text = `Couldn't update this at ${clock()}: ${e.message}`;
      bad = true;
      item.drawn = 0;
      item.retry.failed();
    }
    item.busy = false;
    if (body === item.body) {    // another stock may have been picked meanwhile
      if (body.dataset.waiting) {
        delete body.dataset.waiting;
        if (bad) body.replaceChildren();
      }
      foot.textContent = foot.title = text;
      foot.classList.toggle("bad", bad);
    }
    if (item.again) {
      item.again = false;
      fill(item);
    }
  }

  const waitOf = item => (find(item.type)?.every || 0) * 60 * 1000 || REFRESH_MS;
  // A refresh comes every 3 minutes and not to the second, so it counts what is due within the next half minute
  const due = item => item.stale || Date.now() - (item.drawn || 0) >= waitOf(item) - 30 * 1000;
  const fillDue = () => { if (isOpen()) items.filter(due).forEach(fill); };
  const heard = new Set();
  function listen(def) {
    for (const name of def?.on || []) {
      if (heard.has(name)) continue;
      heard.add(name);
      document.addEventListener(name, () => {
        answers.clear();
        items.filter(i => find(i.type)?.on?.includes(name)).forEach(fill);
      });
    }
  }

  // ---------------------------------------------------------------- one widget
  function build(item) {
    const def = find(item.type);
    item.retry = retry(() => { if (items.includes(item) && !item.drawn) fill(item); });
    const move = el("button", {type: "button", className: "dashMove", textContent: "⠿", title: "Drag, or use the arrow keys"});
    const remove = el("button", {type: "button", className: "dashRemove", textContent: "×", title: "Remove", onclick: () => drop(item)});
    const size = el("button", {type: "button", className: "dashSize", title: "Drag, or use the arrow keys"});
    const title = el("h3"), head = el("header", {}, move, title, remove);
    item.foot = el("footer");
    item.node = el("article", {className: "dashItem"}, head, item.foot, size);
    if (def?.stock) {
      const only = def.follows && el("select", {aria: {label: "Stock of this widget"}, onchange: () => {
        const from = stockOf(item);
        item.pinned = only.value === "one";
        input.hidden = show.hidden = !item.pinned;
        if (item.pinned) {
          item.stock = from || "";    // keeps showing the one on screen until another is typed
          input.value = "";
          input.focus();
        }
        item.stock ||= null;
        entitle();
        renew();
        save();
        fill(item);
      }}, new Option("Follow Trade", "trade", !item.pinned, !item.pinned), new Option("One stock", "one", Boolean(item.pinned), Boolean(item.pinned)));
      const show = el("button", {className: "plain", textContent: "Show", hidden: follows(item)});
      const input = el("input", {hidden: follows(item), required: true, placeholder: exampleTicker(), autocomplete: "off", data: {ticker: ""}, aria: {label: "Company or ticker for this widget"}});
      const pick = el("form", {onsubmit: e => {
        e.preventDefault();
        item.stock = input.value = input.value.trim().toUpperCase();
        entitle();
        renew();
        save();
        fill(item);
      }}, only || "", input, show);
      item.foot.before(pick);
    }
    function entitle() {
      const name = nameOf(item);
      title.replaceChildren(def?.open && !editing && (stockOf(item) || !def.stock) ? el("button", {type: "button", textContent: name, title: "Open the full section", onclick: () => def.open(stockOf(item))}) : name);
      item.node.setAttribute("aria-label", name);
      move.setAttribute("aria-label", `Move ${name}`);
      size.setAttribute("aria-label", `Resize ${name}`);
      remove.setAttribute("aria-label", `Remove ${name}`);
    }
    function renew() {    // a new box, so that nothing of another stock stays in it
      const body = el("div", {className: "dashBody loadable", inert: editing}, def ? "Loading…" : "This version of the app doesn't have this widget.");
      if (def) body.dataset.waiting = "yes";
      if (item.body) {
        def?.clear?.(item.body);
        item.body.replaceWith(body);
      }
      else head.after(body);
      item.body = body;
      item.foot.textContent = "";
      item.drawn = 0;
    }
    item.entitle = entitle;
    item.renew = renew;
    entitle();
    renew();
    head.onpointerdown = e => { if (!e.target.closest(".dashRemove")) hold(e, item, head, "move"); };
    size.onpointerdown = e => hold(e, item, size, "size");
    move.onkeydown = e => nudge(e, item, "move");
    size.onkeydown = e => nudge(e, item, "size");
    grid.append(item.node);
    listen(def);
  }

  function hold(e, item, grip, how) {
    if (!editing || e.button || undoDrag) return;
    const start = boxesNow(), from = start.find(b => b.id === item.id), box = item.node.getBoundingClientRect();
    const unit = (grid.clientWidth + GAP) / columns();
    const inside = {x: e.clientX - box.left, y: e.clientY - box.top};    // where in the widget it was taken
    let at = {x: e.clientX, y: e.clientY}, now = start, frame;
    const ghost = el("div", {id: "dashGhost"});
    grip.setPointerCapture(e.pointerId);
    item.node.classList.add("held");
    if (how === "move") {
      put(ghost, from);
      grid.append(ghost);
    }

    function follow() {
      const area = grid.getBoundingClientRect();
      if (how === "move") {
        const left = Math.max(0, Math.min(area.width - box.width, at.x - inside.x - area.left)), top = Math.max(0, at.y - inside.y - area.top);
        now = moved(start, item.id, Math.min(columns() - from.w, Math.round(left / unit)), top / ROW);
        place(now, item.id);
        item.node.style.left = `${left}px`;
        item.node.style.top = `${top}px`;
        put(ghost, now.find(b => b.id === item.id));
      } else {
        const right = at.x + box.width - inside.x - area.left, bottom = at.y + box.height - inside.y - area.top;
        now = resized(start, item.id, Math.round((right + GAP) / unit) - from.x, Math.round((bottom + GAP) / ROW) - from.y);
        place(now);
      }
    }
    // Near the top or bottom of the window the page scrolls along
    function scroll() {
      const top = bar.getBoundingClientRect().bottom + 30, low = innerHeight - 50;
      const speed = at.y < top ? Math.max(-14, (at.y - top) / 4) : at.y > low ? Math.min(14, (at.y - low) / 4) : 0;
      const before = scrollY;
      if (speed) scrollBy(0, speed);
      if (scrollY !== before) follow();
      frame = requestAnimationFrame(scroll);
    }
    function end(saved) {
      cancelAnimationFrame(frame);
      grip.onpointermove = grip.onpointerup = grip.onpointercancel = null;
      undoDrag = null;
      ghost.remove();
      item.node.classList.remove("held");
      if (saved && JSON.stringify(now) !== JSON.stringify(start)) keep(now);
      else place(start);
    }
    grip.onpointermove = e => { at = {x: e.clientX, y: e.clientY}; follow(); };
    grip.onpointerup = () => end(true);
    grip.onpointercancel = () => end(false);
    undoDrag = () => end(false);
    frame = requestAnimationFrame(scroll);
  }
  addEventListener("keydown", e => { if (e.key === "Escape") undoDrag?.(); });

  // The same with the arrow keys
  function nudge(e, item, how) {
    const [dx, dy] = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[e.key] || [];
    if (dx === undefined || !editing || undoDrag) return;
    e.preventDefault();
    const start = boxesNow(), me = start.find(b => b.id === item.id);
    let now;
    if (how === "size") now = resized(start, item.id, me.w + dx, me.h + dy);
    else if (dx) now = moved(start, item.id, Math.max(0, Math.min(columns() - me.w, me.x + dx)), me.y);
    else {
      // Up and down change places with the next widget in that direction
      const next = start.filter(b => besides(b, me) && (dy < 0 ? b.y < me.y : b.y > me.y)).sort((a, b) => dy * inOrder(a, b))[0];
      now = next ? moved(start, item.id, me.x, dy < 0 ? next.y : next.y + next.h - me.h + 0.5) : start;
    }
    if (JSON.stringify(now) === JSON.stringify(start)) return;
    keep(now);
    const b = now.find(b => b.id === item.id);
    spoken.textContent = phone ? `Place ${now.toSorted(inOrder).indexOf(b) + 1} of ${now.length}, ${b.h} rows high` : `Column ${b.x + 1}, row ${b.y + 1}, ${b.w} columns wide, ${b.h} rows high`;
    item.node.scrollIntoView({block: "nearest"});
  }

  // ---------------------------------------------------------------- adding and removing
  const newId = () => {
    let n = 1;
    while (items.some(i => i.id === `w${n}`)) n++;
    return `w${n}`;
  };

  function add(type) {
    const def = find(type), [w, h] = def.size;
    // The highest free place that is wide enough
    const boxes = items.map(i => i.wide);
    const spots = Array.from({length: COLUMNS - w + 1}, (_, x) => ({x, y: Math.max(0, ...boxes.filter(b => besides(b, {x, w})).map(b => b.y + b.h)), w, h}));
    const item = {id: newId(), type, stock: null, pinned: false, wide: spots.sort(inOrder)[0], narrow: null};
    items.push(item);
    build(item);
    keep(boxesNow());
    fill(item);
    drawBar();
    item.node.scrollIntoView({behavior: "smooth", block: "nearest"});
    item.node.querySelector(def.follows ? "form select" : def.stock ? "form input" : ".dashMove").focus({preventScroll: true});
    spoken.textContent = `Added ${def.name}`;
  }

  function drop(item) {
    items = items.filter(i => i !== item);
    item.node.remove();
    keep(boxesNow());
    drawBar();
    spoken.textContent = `Removed ${nameOf(item)}`;
    bar.querySelector("select")?.focus({preventScroll: true});
  }

  function drawBar() {
    bar.classList.toggle("on", editing);
    hint.hidden = !editing;
    $("dashEmpty")?.remove();
    if (!items.length && loaded) grid.before(el("p", {id: "dashEmpty"}, editing ? "Pick a widget above and click Add." : "No widgets here. Click Customize to add some."));
    if (!editing) {
      bar.replaceChildren(el("h2", {}, "Your dashboard"), says, button("Customize", () => edit(true), {disabled: !loaded}));
      return;
    }
    // Each widget is there once, except those that show a stock you pick
    const free = offered().filter(d => d.stock || !items.some(i => i.type === d.id));
    const groups = [...new Set(free.map(d => d.group))];
    const list = el("select", {aria: {label: "Widget to add"}}, groups.map(g =>
      el("optgroup", {label: g}, free.filter(d => d.group === g).map(d => new Option(d.name, d.id)))));
    bar.replaceChildren(
      el("div", {className: "row"}, list, el("button", {type: "button", textContent: "Add widget", disabled: !free.length, onclick: () => add(list.value)})),
      says,
      el("div", {className: "row"}, remover("Start over", "Back to the standard dashboard?", startOver), button("Done", () => edit(false))));
    hint.textContent = `Drag a widget by its top to move it, or by its lower right corner to resize it. Changes are saved as you make them.${phone ? " On a small screen this only changes how the dashboard looks on small screens." : ""}`;
  }

  function edit(on) {
    editing = on;
    grid.classList.toggle("on", on);
    for (const i of items) {
      i.body.inert = on;    // so that a drag or a tap doesn't press something in the widget
      i.entitle();
    }
    if (!on) sortNodes();
    drawBar();
    bar.querySelector(on ? "select" : "button").focus({preventScroll: true});
  }

  // Puts the widgets on the page in the order you see them, for the Tab key and screen readers
  function sortNodes() {
    boxesNow().sort(inOrder).forEach((b, at) => {
      const {node, body} = items.find(i => i.id === b.id);
      if (grid.children[at] === node) return;
      const top = body.scrollTop;    // moving it on the page would lose this
      grid.insertBefore(node, grid.children[at] || null);
      body.scrollTop = top;
    });
  }

  function show(widgets) {
    // A layout from before widgets could follow the Trade tab doesn't say which ones do. One price chart follows then. Several
    // were there to see different stocks, so only the first does
    const met = new Set();
    for (const w of (widgets || []).toSorted((a, b) => inOrder(a.wide, b.wide))) {
      w.pinned ??= met.has(w.type);
      met.add(w.type);
    }
    items.forEach(i => find(i.type)?.clear?.(i.body));
    items = widgets || STANDARD.filter(([type]) => find(type)).map(([type, x, y, w, h], i) => ({id: `w${i + 1}`, type, stock: null, wide: {x, y, w, h}, narrow: null}));
    grid.replaceChildren();
    items.forEach(build);
    place(boxesNow());
    sortNodes();
    fillDue();
  }

  async function startOver() {
    show(null);
    drawBar();
    await save(true);
  }

  const startAgain = retry(() => { if (!loaded) start(); });
  async function start() {
    const early = earlyLayout;
    earlyLayout = null;    // after a problem, the next try asks again
    try {
      const {widgets} = await (early || api("/api/dashboard"));
      loaded = true;
      says.textContent = "";
      show(widgets);
      startAgain.worked();
    } catch (e) {
      says.textContent = `Couldn't load the dashboard at ${clock()}: ${e.message}`;
      startAgain.failed();
    }
    drawBar();
  }

  new ResizeObserver(() => {
    const now = grid.clientWidth < PHONE;
    if (now === phone) return;
    undoDrag?.();
    phone = now;
    grid.classList.toggle("narrow", phone);
    place(boxesNow());
    if (!editing) sortNodes();
    drawBar();
  }).observe(grid);

  document.addEventListener("chartchosen", () => {    // another stock, range or candle size in Trade
    for (const item of items.filter(follows)) {
      item.entitle();
      item.renew();
      fill(item);
    }
  });
  document.addEventListener("autorefresh", () => {
    if (!loaded) return start();
    fillDue();
    if (unsaved) save(unsaved.standard);
  });
  document.addEventListener("visibilitychange", fillDue);
  new MutationObserver(fillDue).observe(panel, {attributes: true, attributeFilter: ["class"]});    // when the tab opens
  drawBar();
  // After all scripts, because any of them can add widgets
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", start);
  else start();
})();
