// Finds a stock by company name in every box that takes a ticker. Uses $, api and current from index.html.
(() => {
  const BOXES = "#symbol,#watchSymbol,#orderSymbol,#alertSymbol,#dcfSymbol,#valSymbol,#epsSymbol,#btSymbol,#rebSymbol,#rivalSymbol,#fcSymbol,[data-ticker]";
  // An empty box only has a dimmed example: the stock on the chart, or AAPL before there is one. data-chart: the box uses
  // the stock on the chart when it is left empty. data-example: the box has its own example.
  function examples() {
    for (const input of document.querySelectorAll(BOXES)) {
      input.autocomplete = "off";    // some browsers fill in the last ticker after a reload
      if ("chart" in input.dataset) input.required = !current;
      if (!("example" in input.dataset)) input.placeholder = "chart" in input.dataset && current ? `${current} if left empty` : exampleTicker();
    }
  }
  addEventListener("DOMContentLoaded", examples);    // after every section has added its boxes
  new MutationObserver(examples).observe($("quote"), {childList: true});    // the chart writes its price here

  const WAIT_MS = 200;    // after the last key, so not every letter is a search
  const list = document.createElement("div");
  list.id = "matches";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "Matching stocks");
  list.hidden = true;
  const style = document.createElement("style");
  style.textContent = `
    #matches{position:absolute;z-index:10;min-width:280px;max-width:calc(100vw - 32px);background:var(--panel);border:1px solid var(--dim);border-radius:6px;box-shadow:0 8px 24px #0008}
    #matches div{display:flex;gap:10px;padding:8px 10px;cursor:pointer}
    #matches div[aria-selected=true],#matches div:hover{background:var(--line)}
    #matches b{min-width:52px}
    #matches span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #matches small{color:var(--dim)}`;
  document.body.append(style, list);    // on the page itself, because the sections cut off what sticks out

  const known = new Set();    // tickers from the matches, which don't need another search
  let box = null;             // the box the list belongs to
  let marked = -1;
  let timer;
  let latest = 0;             // so an older, slower reply can't replace a newer one
  let filling = false;

  const find = text => api(`/api/search?q=${encodeURIComponent(text)}`).then(found => {
    found.forEach(m => known.add(m.symbol));
    return found;
  });

  function close() {
    clearTimeout(timer);
    latest++;
    list.hidden = true;
    marked = -1;
    if (box) {
      box.setAttribute("aria-expanded", "false");
      box.removeAttribute("aria-activedescendant");
    }
  }

  function show(found) {
    // Names come from Yahoo, so they are added as text and not as HTML
    const part = (tag, text) => Object.assign(document.createElement(tag), {textContent: text});
    list.replaceChildren(...found.map((m, i) => {
      const row = document.createElement("div");
      row.id = `match-${i}`;
      row.role = "option";
      row.dataset.symbol = m.symbol;
      row.append(part("b", m.symbol), part("span", m.name), part("small", m.kind === "ETF" ? "ETF" : m.exchange));
      return row;
    }));
    marked = -1;
    list.hidden = !found.length;
    box.setAttribute("aria-expanded", String(!list.hidden));
    const at = box.getBoundingClientRect();
    list.style.top = `${at.bottom + scrollY + 2}px`;
    list.style.left = `${Math.max(8, Math.min(at.left, document.documentElement.clientWidth - list.offsetWidth - 8)) + scrollX}px`;
  }

  function mark(to) {
    const rows = [...list.children];
    marked = (to + rows.length) % rows.length;
    rows.forEach((r, i) => r.ariaSelected = i === marked);
    box.setAttribute("aria-activedescendant", rows[marked].id);
  }

  // The input event lets the section know, as if the ticker had been typed
  function fill(input, symbol) {
    filling = true;
    input.value = symbol;
    input.dispatchEvent(new Event("input", {bubbles: true}));
    filling = false;
  }

  function pick(row) {
    const input = box;
    close();
    fill(input, row.dataset.symbol);
    if (input.id === "symbol") input.form.requestSubmit();
  }

  function complain(input, text) {
    input.setCustomValidity(text);
    input.reportValidity();
  }

  document.addEventListener("focusin", e => {
    if (!e.target.matches(BOXES) || e.target.role === "combobox") return;
    e.target.removeAttribute("maxlength");    // names are longer than tickers
    e.target.role = "combobox";
    e.target.setAttribute("aria-autocomplete", "list");
    e.target.setAttribute("aria-controls", "matches");
    e.target.setAttribute("aria-expanded", "false");
  });

  document.addEventListener("input", e => {
    if (!e.target.matches(BOXES)) return;
    e.target.setCustomValidity("");
    if (filling) return;
    close();
    box = e.target;
    const text = box.value.trim();
    if (!text) return;
    const id = latest;
    timer = setTimeout(async () => {
      const found = await find(text).catch(() => []);    // the ticker alone still works
      if (id === latest) show(found);
    }, WAIT_MS);
  });

  document.addEventListener("keydown", e => {
    if (!e.target.matches(BOXES)) return;
    e.target.setCustomValidity("");
    if (list.hidden) return;
    if (e.key === "ArrowDown") mark(marked + 1);
    else if (e.key === "ArrowUp") mark(marked < 0 ? -1 : marked - 1);
    else if (e.key === "Escape") close();
    else if (e.key === "Enter" && marked >= 0) pick(list.children[marked]);
    else return;
    e.preventDefault();
  });

  document.addEventListener("focusout", e => {
    if (!e.target.matches(BOXES)) return;
    e.target.setCustomValidity("");
    close();
  });
  list.onmousedown = e => e.preventDefault();    // keeps the box focused until the click
  list.onclick = e => { const row = e.target.closest("[role=option]"); if (row) pick(row); };

  // Turns a name into its ticker first, then sends the form again, so the sections only ever see tickers
  document.addEventListener("submit", async e => {
    const input = e.target.querySelector(BOXES);
    if (!input || input.disabled) return;
    close();
    const text = input.value.trim();
    if (!text || text.toUpperCase() === current || known.has(text.toUpperCase())) return;
    e.preventDefault();
    e.stopPropagation();
    const {form} = input;
    let symbol = text.toUpperCase();
    let problem = `No US stock or ETF found for "${text}"`;
    try {
      const [first] = await find(text);
      if (first) symbol = first.symbol;
    } catch (error) {
      problem = error.message;
    }
    if (input.value.trim() !== text) return;    // typed on meanwhile
    if (!/^[A-Z0-9.-]{1,10}$/.test(symbol)) return complain(input, problem);
    known.add(symbol);
    const isName = symbol !== text.toUpperCase();
    fill(input, symbol);
    // An order waits for a second click, because the first match may not be the company that was meant
    if (isName && input.id === "orderSymbol") $("ordersMsg").textContent = `"${text}" was changed to ${symbol}. Check it, then click Place order again.`;
    else form.requestSubmit();
  }, true);
})();
