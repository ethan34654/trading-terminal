// Research workspace: every company you research or watch, folders, memo templates and the decision log. Uses $, api, money,
// tone and clock from index.html. The page of one company is in company.js, which uses the helpers returned here.
const workspace = (() => {
  const style = document.createElement("style");
  style.textContent = `
    .wsPage{display:grid;grid-template-columns:minmax(0,1fr);gap:16px}
    .wsPage[hidden]{display:none}
    .wsPage .dim{color:var(--dim)}
    .wsPage p{margin:0 0 10px;max-width:90ch}
    .wsPage h3{font-size:14px;margin:18px 0 8px}
    .wsPage textarea{display:block;width:100%;min-height:80px;field-sizing:content;resize:vertical;font:inherit;color:inherit;background:var(--bg);border:1px solid var(--line);padding:7px 10px}
    .wsPage ::placeholder{color:var(--dim)}
    .wsPage .says{color:var(--act);min-height:20px;margin:6px 0}
    .wsPage .words th,.wsPage .words td{text-align:left;vertical-align:top}
    .wsPage .words .text{white-space:pre-wrap;overflow-wrap:anywhere}
    .wsPage td .dim{display:block;font-size:12px}
    .wsPage .wide{overflow-x:auto}
    .wsPage tr.group td{text-align:left;background:var(--bg);color:var(--dim);font-weight:600}
    .wsPage input.grow{flex:1;min-width:180px}
    .wsPage details{border-top:1px solid var(--line);padding:10px 0}
    .wsPage summary{cursor:pointer;overflow-wrap:anywhere}
    .wsPage details[open] summary{margin-bottom:10px}
    #wsShow{margin-top:12px}
    #wsTable{min-width:820px}
    #wsTable td:nth-child(2),#wsTable th:nth-child(2){text-align:left}
    #wsTable td:nth-child(1){max-width:230px;overflow-wrap:anywhere}`;
  document.head.append(style);

  // ---------------------------------------------------------------- helpers
  // Makes an element. Text is added as text and never as HTML, because it is your own or comes from other websites.
  function el(tag, props = {}, ...children) {
    const {aria = {}, data = {}, ...rest} = props;
    const made = Object.assign(document.createElement(tag), rest);
    for (const [name, value] of Object.entries(aria)) made.setAttribute(name === "role" ? "role" : `aria-${name}`, value);
    Object.assign(made.dataset, data);
    made.append(...children.flat().filter(c => c != null && c !== ""));
    return made;
  }
  const button = (text, onclick, props = {}) => el("button", {type: "button", className: "plain", textContent: text, onclick, ...props});
  const pct = (n, digits = 1) => `${n < 0 ? "−" : ""}${(Math.abs(n) * 100).toFixed(digits)}%`;
  const change = n => el("span", {className: tone(n)}, (n > 0 ? "+" : "") + pct(n));
  const day = when => new Date(typeof when === "number" ? when * 1000 : when + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const grid = (head, rows, props = {}) => el("table", props, el("tr", {}, head.map(h => el("th", {scope: "col"}, h))), rows);
  const row = (...cells) => el("tr", {}, cells.map(c => el("td", {}, c)));
  const picker = (options, value, label, onchange) => {
    const made = el("select", {onchange, aria: {label}}, options.map(o => Array.isArray(o) ? new Option(o[1], o[0]) : new Option(o, o)));
    made.value = value;
    return made;
  };

  // Asks for a second click, because what it removes can't be brought back
  function remover(text, sure, work, label = text) {
    let asked = false, timer;
    const made = button(text, async () => {
      if (!asked) {
        asked = true;
        made.textContent = sure;
        made.removeAttribute("aria-label");
        timer = setTimeout(reset, 6000);
        return;
      }
      clearTimeout(timer);
      made.disabled = true;
      try {
        await work();
      } catch (e) {
        made.title = made.textContent = `Couldn't remove it: ${e.message}`;
        timer = setTimeout(reset, 6000);
      }
      made.disabled = false;
    }, {aria: {label}});
    const reset = () => {
      asked = false;
      made.textContent = text;
      made.setAttribute("aria-label", label);
    };
    return made;
  }

  // A form that sends itself once at a time, and keeps what was typed if that fails
  function form(children, send, props = {}) {
    const says = el("div", {className: "says", aria: {role: "status"}});
    const made = el("form", {className: "row", ...props}, children);
    made.onsubmit = async e => {
      e.preventDefault();
      const buttons = made.querySelectorAll("button");
      buttons.forEach(b => b.disabled = true);
      says.textContent = "";
      try {
        says.textContent = await send() || "";
      } catch (e) {
        says.textContent = e.message;
      }
      buttons.forEach(b => b.disabled = false);
    };
    return [made, says];
  }

  // Saves boxes by itself shortly after the last key. says shows whether everything is saved.
  const unsaved = new Set();
  function autosave(boxes, says, send) {
    const read = () => JSON.stringify(boxes.map(b => b.value));
    let kept = read(), timer, busy = false;
    async function flush() {
      clearTimeout(timer);
      const text = read();
      if (busy) return;
      if (text === kept) {
        if (unsaved.delete(flush)) says.textContent = "Saved";    // typed back to what was saved before
        return;
      }
      busy = true;
      let failed = false;
      try {
        await send();
        kept = text;
        says.textContent = `Saved at ${clock()}`;
      } catch (e) {
        failed = true;
        says.textContent = `Not saved: ${e.message}. Your text is still in the box.`;
      }
      busy = false;
      if (read() === kept) unsaved.delete(flush);
      else if (!failed) flush();
    }
    for (const b of boxes) {
      b.addEventListener("input", () => {
        unsaved.add(flush);
        says.textContent = "Saving…";
        clearTimeout(timer);
        timer = setTimeout(flush, 800);
      });
      b.addEventListener("blur", flush);
    }
    // drop: stops saving, for a text that is being removed
    return {drop() { clearTimeout(timer); kept = read(); unsaved.delete(flush); }};
  }
  document.addEventListener("autorefresh", () => unsaved.forEach(flush => flush()));    // tries again what failed
  addEventListener("beforeunload", e => {
    if (!unsaved.size) return;
    unsaved.forEach(flush => flush());
    e.preventDefault();
  });

  // ---------------------------------------------------------------- saving a valuation
  // For each method, how to name the numbers it was made with. All are rates or words, because a stock split would change amounts per share.
  const METHODS = {
    dcf: ["DCF", {growth: "Sales growth in year 1", discount: "Discount rate", terminal: "Growth after year 5"}],
    dividends: ["Dividend discount", {growth: "Dividend growth, 5 years", terminal: "Growth after year 5", discount: "Discount rate"}],
    residual: ["Residual income", {roe: "Return on equity", book_growth: "Book value growth", years: "Years until the extra return is gone", discount: "Discount rate"}],
    comparable: ["Comparable companies", {peers: "Compared with", premium: "Premium or discount"}],
    reverse: ["Reverse DCF", {discount: "Discount rate", terminal: "Growth after year 5", margin: "Operating margin"}]
  };
  const methodName = model => METHODS[model][0];

  function asSaved({model, price, reply}, note) {
    const [method, names] = METHODS[model];
    const written = (key, x) => key === "years" || typeof x === "string" ? String(x) : pct(x, 2);
    const assumptions = Object.entries(names).map(([key, name]) => [name, written(key, reply.inputs[key])]);
    let value = reply.value ?? null, result = "";
    if (model === "dcf") {
      const base = reply.cases.find(c => c.case === "base");
      value = base.value;
      assumptions.push(["Operating margin in year 5", pct(base.rows[4].margin, 2)]);
    }
    if (model === "comparable") assumptions.push(["Multiples used", reply.methods.filter(m => m.used && m.value != null).map(m => m.name).join(", ")]);
    if (model === "reverse") result = reply.implied == null ? "No growth rate fits the price" : `Price needs ${pct(reply.implied)} sales growth next year`;
    return {method, value, result, assumptions, price, note};
  }

  // Adds "Save to research" to a calculator on the Research tab. Its last result arrives with the "valued" event.
  function savable(out, before, models) {
    let last = null;
    const note = el("input", {className: "grow", maxLength: 500, placeholder: "Note (optional)", aria: {label: "Note to save with this valuation"}});
    const send = el("button", {textContent: "Save this valuation"});
    const [box, says] = form([note, send], async () => {
      const {symbol} = last;
      await api(`/api/workspace/company/${encodeURIComponent(symbol)}/valuations`, asSaved(last, note.value));
      note.value = "";
      document.dispatchEvent(new CustomEvent("researched", {detail: symbol}));
      return `Saved to the valuation history of ${symbol}, on its page in the Workspace tab.`;
    });
    before.before(el("div", {className: "wsPage", style: "gap:0;margin-top:12px"}, box, says));
    let was = "";
    document.addEventListener("valued", ({detail}) => {
      if (!models.includes(detail.model)) return;
      last = detail;
      box.hidden = !!detail.reply.missing || (detail.model !== "reverse" && asSaved(detail, "").value == null);
      if (was !== (was = `${detail.symbol} ${detail.model}`)) says.textContent = "";
    });
  }
  savable($("dcfOut"), $("dcfTable"), ["dcf"]);
  savable($("valOut"), $("valNote"), ["dividends", "residual", "comparable", "reverse"]);

  // ---------------------------------------------------------------- the page with every company
  const home = el("div", {className: "wsPage", id: "wsHome"});
  $("panel-workspace").append(home);
  home.innerHTML = `
    <section>
      <h2>Research workspace</h2>
      <p class="dim">Each company has a page with its numbers, news and valuations next to your own arguments, price targets and memos. What you write stays on this computer.</p>
      <div id="wsOpen"></div>
      <div class="row" id="wsShow"></div>
      <div id="wsFolderBox"></div>
      <div id="wsMsg" class="says" role="status">Loading…</div>
      <div class="wide" id="wsList"></div>
      <p class="dim" id="wsNote" style="margin:10px 0 0"></p>
    </section>
    <section>
      <h2>Decision log</h2>
      <p class="dim">Your trades with the reason from the trading journal, and the decisions you wrote on a company's page, such as waiting or not buying.</p>
      <div class="scroll" id="wsLog" tabindex="0" role="region" aria-label="Decision log"></div>
    </section>
    <section>
      <h2>Memo templates</h2>
      <p class="dim">A new memo can start from one of these. {company}, {ticker}, {date} and {price} are filled in by themselves.</p>
      <div id="wsTemplates"></div>
      <div id="wsNewTemplate" style="margin-top:12px"></div>
    </section>`;

  const EVERYTHING = "all", WATCHED = "watched";
  let all = null, prices = {}, priced = "";
  let show = EVERYTHING, group = "category";

  const folderName = id => all.folders.find(f => f.id === id)?.name;
  const openPage = symbol => location.hash = `workspace/${symbol}`;

  // The box for a ticker. It adds to the folder on screen, or opens the company's page.
  const ticker = el("input", {required: true, placeholder: "Company or ticker", data: {ticker: ""}, aria: {label: "Company name or ticker to research"}});
  const go = el("button", {textContent: "Open research page"});
  $("wsOpen").append(...form([ticker, go], async () => {
    const symbol = ticker.value.trim().toUpperCase(), folder = Number(show);
    if (!folder) {
      ticker.value = "";
      openPage(symbol);
      return;
    }
    const url = `/api/workspace/company/${encodeURIComponent(symbol)}`;
    await api(`/api/stock/${encodeURIComponent(symbol)}`);    // so that a mistyped ticker isn't added
    const now = await api(url);
    await api(url, {folders: [...now.folders, folder]}, "PUT");
    ticker.value = "";
    await load();
    return `Added ${symbol} to ${folderName(folder)}`;
  }));

  const showing = picker([[EVERYTHING, "All companies"]], EVERYTHING, "Which companies to show", () => { show = showing.value; drawFolder(); drawList(); });
  const grouping = picker([["category", "Grouped by category"], ["folder", "Grouped by folder"], ["", "Not grouped"]], group, "How to group the companies", () => { group = grouping.value; drawList(); });
  const find = el("input", {type: "search", placeholder: "Find in this list", oninput: () => drawList(), aria: {label: "Find a company in this list"}});
  $("wsShow").append(showing, grouping, find, button("New folder", () => nameFolder()));

  // Asks for the name of a new folder, or a new name for one
  function nameFolder(folder) {
    const name = el("input", {required: true, maxLength: 80, value: folder?.name || "", placeholder: "Such as AI chips or Canadian banks", aria: {label: "Folder name"}});
    $("wsFolderBox").replaceChildren(...form([name, el("button", {textContent: folder ? "Rename" : "Create folder"}), button("Cancel", drawFolder)], async () => {
      const before = new Set(all.folders.map(f => f.id));
      all.folders = await api(`/api/workspace/folders${folder ? `/${folder.id}` : ""}`, {name: name.value}, folder ? "PUT" : "POST");
      if (!folder) show = String(all.folders.find(f => !before.has(f.id)).id);
      drawAll();
    }, {style: "margin-top:10px"}));
    name.focus();
  }

  function drawFolder() {
    const folder = all.folders.find(f => String(f.id) === show);
    go.textContent = folder ? `Add to ${folder.name}` : "Open research page";
    $("wsFolderBox").replaceChildren(...(folder ? [el("div", {className: "row", style: "margin-top:10px"},
      button("Rename folder", () => nameFolder(folder)),
      remover("Delete folder", "Delete it. The companies stay", async () => {
        all.folders = await api(`/api/workspace/folders/${folder.id}`, null, "DELETE");
        all.companies.forEach(c => c.folders = c.folders.filter(f => f !== folder.id));
        show = EVERYTHING;
        drawAll();
      }))] : []));
  }

  const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
  const work = c => [c.arguments && plural(c.arguments, "argument"), c.memos && plural(c.memos, "memo"), c.valuations && plural(c.valuations, "valuation"), c.decisions && plural(c.decisions, "decision")].filter(Boolean).join(", ");

  // The target you haven't reached yet that is closest to the price
  function nearest(p) {
    const waiting = Object.values(p?.targets || {}).filter(t => !t.reached && !t.late);
    return waiting.sort((a, b) => Math.abs(a.gap) - Math.abs(b.gap))[0];
  }

  function companyRow(c) {
    const p = prices[c.symbol], t = nearest(p);
    const category = picker([["", "None"], ...all.categories], c.category, `Category of ${c.symbol}`, async () => {
      category.disabled = true;
      try {
        await api(`/api/workspace/company/${encodeURIComponent(c.symbol)}`, {category: category.value}, "PUT");
        c.category = category.value;
      } catch (e) {
        $("wsMsg").textContent = `Couldn't save the category: ${e.message}`;
      }
      drawList();
    });
    return row(
      [el("button", {className: "link", type: "button", textContent: c.symbol, title: "Open its research page", onclick: () => openPage(c.symbol)}), c.name && el("span", {className: "dim"}, c.name)],
      category,
      !p ? "…" : p.error ? el("span", {className: "dim"}, p.error) : money(p.price, p.currency),
      p?.percent != null ? change(p.percent) : "",
      t ? [money(t.target, p?.currency), el("span", {className: "dim"}, `${pct(Math.abs(t.gap))} ${t.gap >= 0 ? "above" : "below"} the price`)] : c.targets ? el("span", {className: "dim"}, p ? "None waiting" : "…") : "",
      el("span", {className: "dim"}, work(c) || (c.watched ? "On your watchlist" : "Nothing yet")),
      c.updated ? day(c.updated) : "");
  }

  function drawList() {
    // A category list that is open would close when the table is drawn again
    if ($("wsList").contains(document.activeElement) && document.activeElement.tagName === "SELECT" && !document.activeElement.disabled) return;
    const wanted = find.value.trim().toLowerCase();
    const shown = all.companies.filter(c => (show === EVERYTHING || (show === WATCHED ? c.watched : c.folders.includes(Number(show)))) &&
      [c.symbol, c.name, c.category, c.thesis, ...c.folders.map(folderName)].join(" ").toLowerCase().includes(wanted));
    const groups = group === "category" ? [...all.categories.map(name => [name, c => c.category === name]), ["No category", c => !c.category]]
      : group === "folder" ? [...all.folders.map(f => [f.name, c => c.folders.includes(f.id)]), ["In no folder", c => !c.folders.length]] : [["", () => true]];
    const head = ["Company", "Category", "Price", "Today", "Your next target", "Your research", "Last worked on"];
    const body = groups.flatMap(([name, belongs]) => {
      const rows = shown.filter(belongs).map(companyRow);
      return rows.length && name ? [el("tr", {className: "group"}, el("td", {colSpan: head.length}, `${name} (${rows.length})`)), ...rows] : rows;
    });
    $("wsList").replaceChildren(...(body.length ? [grid(head, body, {id: "wsTable"})] : [el("p", {className: "dim"},
      !all.companies.length ? "No companies yet. Type one above to open its page. Everything on your watchlist shows up here too." : wanted ? "Nothing here matches that." : "Nothing here yet. Type a company above to add it.")]));
    $("wsNote").textContent = body.length ? priced : "";
  }

  // What was decided or traded, as cells. company.js shows the ones of one company.
  const logRow = (x, withStock, remove) => row(day(x.created),
    ...(withStock ? [el("button", {className: "link", type: "button", textContent: x.symbol, onclick: () => openPage(x.symbol)})] : []),
    x.side ? `${x.side === "buy" ? "Bought" : "Sold"} ${x.qty} at ${money(x.price, x.currency)}` : [x.decision, x.price && el("span", {className: "dim"}, `Price then ${money(x.price, x.currency)}`)],
    el("div", {className: "text"}, x.reason && el("b", {}, x.reason), x.reason && x.text && "\n", x.text || (x.side && !x.reason ? el("span", {className: "dim"}, "No reason in the journal yet") : "")),
    ...(remove ? [x.side ? "" : remove(x)] : []));

  function drawLog() {
    $("wsLog").replaceChildren(all.log.length ? grid(["Date", "Company", "Decision", "Why"], all.log.map(x => logRow(x, true)), {className: "words"})
      : el("p", {className: "dim"}, "Nothing yet. Buy or sell a stock, or write down a decision on a company's page."));
  }

  function templateBox(t) {
    const name = el("input", {value: t.name, maxLength: 80, required: true, className: "grow", aria: {label: "Template name"}});
    const body = el("textarea", {value: t.body, maxLength: 20000, aria: {label: "Template text"}});
    const says = el("div", {className: "says", aria: {role: "status"}}), title = el("summary", {}, t.name);
    const saving = autosave([name, body], says, async () => {
      if (!name.value.trim()) throw new Error("A template needs a name");
      Object.assign(t, await api(`/api/workspace/templates/${t.id}`, {name: name.value, body: body.value}, "PUT"));
      title.textContent = t.name;
    });
    return el("details", {data: {template: t.id}}, title, el("div", {className: "row", style: "margin-bottom:8px"}, name,
      remover("Remove", "Remove this template", async () => {
        await api(`/api/workspace/templates/${t.id}`, null, "DELETE");
        saving.drop();
        all.templates = all.templates.filter(x => x !== t);
        drawTemplates();
      }, `Remove template ${t.name}`)), body, says);
  }
  // Keeps the boxes that are already there, so a template being written isn't lost
  function drawTemplates() {
    const before = new Map([...$("wsTemplates").children].map(box => [Number(box.dataset.template), box]));
    $("wsTemplates").replaceChildren(...all.templates.map(t => before.get(t.id) || templateBox(t)));
  }
  async function addTemplate(name, body) {
    const added = await api("/api/workspace/templates", {name, body});
    all.templates.push(added);
    drawTemplates();
    return added;
  }
  const templateName = el("input", {required: true, maxLength: 80, placeholder: "Name of a new template", aria: {label: "Name of a new template"}});
  $("wsNewTemplate").append(...form([templateName, el("button", {className: "plain", textContent: "Add template"})], async () => {
    const added = await addTemplate(templateName.value, "{company} ({ticker})\n{date}, price {price}\n\n");
    templateName.value = "";
    const box = $("wsTemplates").querySelector(`[data-template="${added.id}"]`);
    box.open = true;
    box.querySelector("textarea").focus();
  }));

  function drawAll() {
    if (![EVERYTHING, WATCHED].includes(show) && !all.folders.some(f => String(f.id) === show)) show = EVERYTHING;
    showing.replaceChildren(new Option("All companies", EVERYTHING), new Option("Your watchlist", WATCHED), ...all.folders.map(f => new Option(`Folder: ${f.name}`, f.id)));
    showing.value = show;
    drawFolder();
    drawList();
    drawLog();
    drawTemplates();
  }

  let latest = 0;    // so an older, slower reply can't replace a newer one
  async function load() {
    const id = ++latest;
    try {
      const found = await api("/api/workspace");
      if (id !== latest) return;
      if (all) found.templates = found.templates.map(t => Object.assign(all.templates.find(x => x.id === t.id) || {}, t));    // the open boxes hold these
      const first = !all, naming = $("wsFolderBox").querySelector("form");
      all = found;
      if (first || !naming) drawAll();
      else { drawList(); drawLog(); drawTemplates(); }
      $("wsMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("wsMsg").textContent = `Couldn't load your research at ${clock()}: ${e.message}`;
      return;
    }
    try {
      const found = await api("/api/workspace/prices");
      if (id !== latest) return;
      prices = found;
      priced = `Prices from Yahoo at ${clock()}. They can be 15 minutes behind, and Today is the change since the previous close.`;
      drawList();
    } catch (e) {
      if (id === latest) $("wsMsg").textContent = `Couldn't load prices at ${clock()}: ${e.message}`;
    }
  }

  // Reads nothing until this page is on screen, and again whenever you come back to it
  const isOpen = () => $("panel-workspace").classList.contains("open") && !home.hidden;
  const refresh = () => { if (isOpen()) load(); };
  document.addEventListener("autorefresh", refresh);
  document.addEventListener("watchlistchanged", refresh);

  return {el, button, pct, change, day, grid, row, picker, remover, form, autosave, asSaved, methodName, logRow, addTemplate, home, refresh, isOpen, info: async () => all ||= await api("/api/workspace")};
})();
