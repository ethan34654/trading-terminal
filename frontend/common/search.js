// Finds a stock by company name in every box that takes a ticker, and shows the list under other boxes that suggest something. Uses $, api and current from index.html.
(() => {
  const BOXES = "#symbol,#watchSymbol,#orderSymbol,#alertSymbol,#dcfSymbol,#valSymbol,#epsSymbol,#btSymbol,#rebSymbol,#rivalSymbol,#fcSymbol,[data-ticker]";
  // A box with data-suggest finds something else than stocks. Its section gives it suggest = {find(text), nothing(text)}, where
  // find gives rows as from /api/search. symbol is what a click fills in, and it sends the form too
  const LISTS = `${BOXES},[data-suggest]`;
  // An empty box only has a dimmed example: the stock on the chart, or AAPL before there is one. data-chart: the box uses
  // the stock on the chart when it is left empty. data-example: the box has its own example. data-for: what the
  // section can open, one of search.py's USES, so that the list has nothing that it would refuse,
  // or "held" for one of your own stocks. data-many: the box takes several tickers with commas between them.
  // AAPL is an example that suits every section, unlike the stock on the chart, which can be a fund or foreign.
  function example(input) {
    const use = input.dataset.for;
    if (use === "held") return `e.g. ${latestPortfolio?.holdings[0]?.symbol || "AAPL"}`;
    return !use || use === "north america" || use === "usd" && current && !current.includes(".") || use === "company" && kinds.get(current) === "Stock" ? exampleTicker() : "e.g. AAPL";
  }
  const kinds = new Map();    // ticker -> "Stock", "ETF" or "Fund", from the matches
  function examples() {
    for (const input of document.querySelectorAll(BOXES)) {
      input.autocomplete = "off";    // some browsers fill in the last ticker after a reload
      if ("chart" in input.dataset) input.required = !current;
      if (!("example" in input.dataset)) input.placeholder = "chart" in input.dataset && current ? `${current} if left empty` : example(input);
    }
  }
  addEventListener("DOMContentLoaded", examples);    // after every section has added its boxes
  document.addEventListener("portfolio", examples);
  new MutationObserver(examples).observe($("quote"), {childList: true});    // the chart writes its price here

  const WAIT_MS = 200;    // after the last key, so not every letter is a search
  const list = document.createElement("div");
  list.id = "matches";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "Suggestions");
  list.hidden = true;
  const style = document.createElement("style");
  style.textContent = `
    #matches{position:absolute;z-index:10;min-width:280px;max-width:calc(100vw - 32px);background:var(--panel);border:1px solid var(--dim);border-radius:6px;box-shadow:0 8px 24px #0008}
    #matches div{display:flex;gap:10px;padding:8px 10px;cursor:pointer}
    #matches div[aria-selected=true],#matches div:hover{background:var(--line)}
    #matches b{min-width:52px}#matches b:has(+span:empty){flex:1}#matches b+span:empty{display:none}
    #matches span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #matches small{color:var(--dim)}
    #matches p{margin:0;padding:8px 10px;color:var(--dim)}`;
  document.body.append(style, list);    // on the page itself, because the sections cut off what sticks out

  const known = new Set();    // tickers from the matches, which don't need another search
  let box = null;             // the box the list belongs to
  let marked = -1;
  let timer;
  let latest = 0;             // so an older, slower reply can't replace a newer one
  let filling = false;

  // What you own needs no search, and Yahoo no longer finds a company that was bought up
  const ownStocks = text => {
    const start = text.toLowerCase();
    return (latestPortfolio?.holdings || []).map(h => ({symbol: h.symbol, name: names[h.symbol] || "", kind: "Stock", exchange: "You own this"}))
      .filter(m => m.symbol.toLowerCase().startsWith(start) || ` ${m.name.toLowerCase()}`.includes(` ${start}`)).slice(0, 8);
  };
  const find = async (text, use = "") => use === "held" ? ownStocks(text) : api(`/api/search?q=${encodeURIComponent(text)}&use=${encodeURIComponent(use)}`).then(found => {
    found.forEach(m => { known.add(m.symbol); kinds.set(m.symbol, m.kind); });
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

  // What a box takes, for the message when nothing fits
  const WANTED = {company: "company", "usd company": "company that trades in US dollars", "dollar reports": "company that trades and reports in US dollars", dcf: "company that a DCF suits",
    fund: "fund", reit: "REIT", options: "stock or ETF with options", usd: "stock or ETF in US dollars"};
  const nothing = (input, text) => input.dataset.for === "held" ? `None of your stocks matches "${text}"` : `No ${WANTED[input.dataset.for] || "US or Canadian stock or ETF"} found for "${text}"`;

  function show(found, text) {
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
    if (!found.length) list.append(part("p", box.suggest ? box.suggest.nothing(text) : nothing(box, text)));
    marked = -1;
    list.hidden = false;
    box.setAttribute("aria-expanded", String(!list.hidden));
    const at = box.getBoundingClientRect();
    list.style.top = `${at.bottom + scrollY + 2}px`;
    list.style.left = `${Math.max(8, Math.min(at.left, document.documentElement.clientWidth - list.offsetWidth - 8)) + scrollX}px`;
  }

  function mark(to) {
    const rows = [...list.querySelectorAll("[role=option]")];
    if (!rows.length) return;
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

  // What is being typed: all of the box, or what comes after the last comma. After tickers with only spaces between them, the last one
  function lastPart(input) {
    if (!("many" in input.dataset)) return input.value.trim();
    const last = input.value.split(",").at(-1).trimStart();
    return last === last.toUpperCase() ? last.split(/\s+/).at(-1) : last;
  }

  function pick(row) {
    const input = box;
    close();
    if ("many" in input.dataset) return fill(input, `${input.value.slice(0, input.value.length - lastPart(input).length)}${row.dataset.symbol}, `);
    fill(input, row.dataset.symbol);
    if (input.id === "symbol" || input.suggest) input.form.requestSubmit();
  }

  function complain(input, text) {
    input.setCustomValidity(text);
    input.reportValidity();
  }

  document.addEventListener("focusin", e => {
    if (!e.target.matches(LISTS) || e.target.role === "combobox") return;
    e.target.removeAttribute("maxlength");    // names are longer than tickers
    e.target.role = "combobox";
    e.target.setAttribute("aria-autocomplete", "list");
    e.target.setAttribute("aria-controls", "matches");
    e.target.setAttribute("aria-expanded", "false");
  });

  document.addEventListener("input", e => {
    if (!e.target.matches(LISTS)) return;
    e.target.setCustomValidity("");
    if (filling) return;
    close();
    box = e.target;
    const text = lastPart(box).trim();
    if (!text) return;
    const id = latest;
    timer = setTimeout(async () => {
      const found = await (box.suggest ? box.suggest.find(text) : find(text, box.dataset.for)).catch(() => null);    // the ticker alone still works
      if (id === latest && found) show(found, text);
    }, WAIT_MS);
  });

  document.addEventListener("keydown", e => {
    if (!e.target.matches(LISTS)) return;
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
    if (!e.target.matches(LISTS)) return;
    e.target.setCustomValidity("");
    close();
  });
  list.onmousedown = e => e.preventDefault();    // keeps the box focused until the click
  list.onclick = e => { const row = e.target.closest("[role=option]"); if (row) pick(row); };

  const TICKER = /^[A-Z0-9.-]{1,10}$/;
  // The ticker that was meant, in capitals, or the text itself if nothing fits
  async function resolve(text, use) {
    const wanted = text.toUpperCase(), fits = await find(text, use);
    if (fits.some(m => m.symbol === wanted)) return wanted;
    // A real ticker that this section can't open is sent as it is. The section says why, and another stock would be a surprise
    if (use && TICKER.test(wanted) && (await find(text)).some(m => m.symbol === wanted)) return wanted;
    return fits[0]?.symbol || wanted;
  }
  const settled = new WeakMap();    // box -> its text once that needs no search
  function isSettled(input) {
    const text = input.value.trim(), ticker = text.toUpperCase();
    return !text || input.disabled || settled.get(input) === text || !("many" in input.dataset) && (ticker === current || known.has(ticker));
  }

  // Turns names into tickers first, then sends the form again, so the sections only ever see tickers
  document.addEventListener("submit", async e => {
    const input = [...e.target.querySelectorAll(BOXES)].find(i => !isSettled(i));
    if (!input) return;
    close();
    e.preventDefault();
    e.stopPropagation();
    const text = input.value.trim(), {form} = input, {for: use} = input.dataset, many = "many" in input.dataset;
    let result = text.toUpperCase(), problem = nothing(input, text);
    try {
      if (many) {
        // Tickers with only spaces between them are fine too, so those aren't taken for a name
        const parts = text.split(",").map(p => p.trim()).filter(Boolean).flatMap(p => p === p.toUpperCase() ? p.split(/\s+/) : [p]);
        const found = await Promise.all(parts.map(p => resolve(p, use)));
        const wrong = found.findIndex(s => !TICKER.test(s));
        result = found.join(", ");
        if (wrong >= 0) return complain(input, nothing(input, parts[wrong]));
      } else result = await resolve(text, use);
    } catch (error) {
      problem = error.message;
    }
    if (input.value.trim() !== text) return;    // typed on meanwhile
    if (many ? !result.split(/[\s,]+/).every(s => !s || TICKER.test(s)) : !TICKER.test(result)) return complain(input, problem);
    const isName = result !== text.toUpperCase();
    fill(input, result);
    settled.set(input, result);
    // An order waits for a second click, because the first match may not be the company that was meant
    if (isName && input.id === "orderSymbol") $("ordersMsg").textContent = `"${text}" was changed to ${result}. Check it, then click Place order again.`;
    else form.requestSubmit();
  }, true);
})();
