// Small conveniences: undo for the watchlist, the most shares you can buy, the stocks you opened last, sorting by a column,
// the price in the browser's own tab, and a button back to the top.
// Uses $, api, load, current, currentCurrency, costPrice, drawCost, lastChart, latestPortfolio, watched and changeWatchlist from index.html.
(() => {
  const style = document.createElement("style");
  style.textContent = `
    #recent{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;margin-top:8px;color:var(--dim)}
    #recent[hidden]{display:none}
    #recent .link,#qty~.link{font-weight:400}
    .sortBy{padding:0;background:none;color:inherit;font:inherit}
    .sortBy:hover:enabled{filter:none;color:var(--text)}
    [aria-sort] .sortBy{color:var(--text)}
    #toTop{position:fixed;right:18px;bottom:18px;z-index:5;background:var(--panel)}
  `;
  document.head.append(style);
  const button = (text, className) => Object.assign(document.createElement("button"), {type: "button", className, textContent: text});
  const read = key => { try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } };
  const keep = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* it lasts until the page is closed */ } };

  // ---------------------------------------------------------------- undo after removing a stock from the watchlist
  const said = $("watchMsg");
  new MutationObserver(() => {
    const removed = said.children.length ? null : said.textContent.match(/^Removed (\S+)$/)?.[1];
    if (!removed) return;
    const undo = button("Undo", "link");
    undo.onclick = () => changeWatchlist("Adding…", async () => {
      const row = await api("/api/watchlist", {symbol: removed});
      watched.push(row);
      return `Added ${row.symbol} again`;
    });
    said.append(" ", undo);
  }).observe(said, {childList: true});

  // ---------------------------------------------------------------- as many shares as you can buy, or all you own
  const most = button("", "link"), all = button("", "link");
  $("qty").after(most, all);
  function drawAmounts() {
    const p = latestPortfolio, own = Math.floor(p?.holdings.find(h => h.symbol === current)?.qty || 0);
    // What a stock in another currency costs from your main cash depends on the exchange rate, which isn't known here
    const cash = payHeld() ? heldMoney() : currentCurrency === p?.currency ? p.free : 0, can = p && costPrice > 0 ? Math.floor(cash / costPrice) : 0;
    for (const [b, n, text, title] of [[most, can, "Most I can buy", "As many shares as your cash pays for at this price"], [all, own, "All I own", "Every whole share you own"]]) {
      b.hidden = !(n > 0);
      b.textContent = `${text}: ${n.toLocaleString("en-US")}`;
      b.title = title;
      b.onclick = () => {
        $("qty").value = n;
        drawCost();
      };
    }
  }
  new MutationObserver(drawAmounts).observe($("quote"), {childList: true});    // the chart writes its price here
  document.addEventListener("portfolio", drawAmounts);
  $("wallet").addEventListener("change", drawAmounts);
  drawAmounts();

  // ---------------------------------------------------------------- the stocks you opened last
  const recent = Object.assign(document.createElement("div"), {id: "recent"}), kept = read("recentStocks");
  let opened = Array.isArray(kept) ? kept.filter(s => /^[A-Z0-9.^=-]{1,15}$/.test(s)) : [];    // they become buttons, so nothing else gets in
  $("search").after(recent);
  function drawRecent() {
    if (current && opened[0] !== current) {
      opened = [current, ...opened.filter(s => s !== current)].slice(0, 8);
      keep("recentStocks", opened);
    }
    const others = opened.filter(s => s !== current);
    recent.hidden = !others.length;
    recent.replaceChildren("Opened before:", ...others.map(s => {
      const b = button(s, "link");
      b.dataset.symbol = s;
      b.onclick = () => {
        $("symbol").value = s;
        load(s);
      };
      return b;
    }));
  }
  new MutationObserver(drawRecent).observe($("quote"), {childList: true});
  drawRecent();

  // A click in a filled-in box selects it all, so you can type the next stock or number right away
  for (const box of [$("symbol"), $("qty")]) {
    let entered = false;
    box.addEventListener("pointerdown", () => entered = document.activeElement !== box);
    box.addEventListener("click", () => { if (entered) box.select(); });
  }

  // ---------------------------------------------------------------- sort a table by clicking the name of a column
  // Highest first, then lowest first, then the usual order again. Names start with A
  function sortable(table) {
    const key = `sort-${table.id}`, plain = [];
    let by = read(key);    // {column, up}
    const valueOf = (row, column) => {
      const cell = row.cells[column]?.cloneNode(true);
      if (!cell || cell.colSpan > 1) return null;
      if (!column) return row.querySelector("[data-show]")?.dataset.show || cell.textContent;
      cell.querySelectorAll("small").forEach(s => s.remove());    // a second amount below the first
      const text = cell.textContent.replace("−", "-").replace(/[^\d.-]/g, "");
      return text && !isNaN(text) ? Number(text) : null;
    };
    const nameOf = cell => cell.textContent.replace(/ [▲▼]$/, "");
    function order() {
      const [head, ...rows] = plain, column = by ? [...head.cells].findIndex(c => nameOf(c) === by.column) : -1;
      if (column >= 0) {
        const values = new Map(rows.map(r => [r, valueOf(r, column)]));
        rows.sort((a, b) => {
          const [x, y] = [values.get(a), values.get(b)];
          if (x === null || y === null) return (x === null) - (y === null);    // what has no number is always last
          return (typeof x === "string" ? x.localeCompare(y) : x - y) * (by.up ? 1 : -1);
        });
      }
      head.after(...rows);
      for (const c of head.cells) {
        const b = c.querySelector(".sortBy");
        if (!b) continue;
        const name = nameOf(c), on = by?.column === name;
        b.textContent = on ? `${name} ${by.up ? "▲" : "▼"}` : name;
        if (on) c.ariaSort = by.up ? "ascending" : "descending";
        else c.removeAttribute("aria-sort");
      }
    }
    function start() {
      plain.splice(0, Infinity, ...table.rows);
      if (plain.length < 3) return;    // nothing to sort
      for (const [i, c] of [...plain[0].cells].entries()) {
        const name = c.textContent;
        if (c.querySelector(".unseen") || name === "Past month") continue;    // buttons and pictures
        const b = button(name, "sortBy");
        b.title = "Sort by this column";
        b.onclick = () => {
          const first = !i;    // a name goes up first, a number down
          by = by?.column !== name ? {column: name, up: first} : by.up === first ? {column: name, up: !first} : null;
          keep(key, by);
          order();
        };
        c.replaceChildren(b);
      }
      order();
    }
    new MutationObserver(start).observe(table, {childList: true});    // only a new table, not the rows that move
    start();
  }
  sortable($("holdings"));
  sortable($("watchlist"));

  // ---------------------------------------------------------------- the browser's own tab says what is open
  function drawTitle() {
    const name = document.querySelector("#tabs [aria-selected=true]")?.textContent.trim();
    const stock = $("panel-trade").classList.contains("open") && $("quote").textContent;
    const move = $("quoteMove").textContent.match(/\((.+)\)/)?.[1];
    const count = document.title.match(/^\(\d+\) /)?.[0] || "";    // new matches of your screens, from screener.js
    document.title = count + (stock ? `${stock}${move ? ` ${move}` : ""}` : `${name ? `${name} · ` : ""}Trading terminal`);
  }
  for (const id of ["quote", "quoteMove"]) new MutationObserver(drawTitle).observe($(id), {childList: true});
  new MutationObserver(drawTitle).observe($("tabs"), {subtree: true, attributes: true, attributeFilter: ["aria-selected"]});
  drawTitle();

  // ---------------------------------------------------------------- back to the top of a long tab
  const up = Object.assign(button("↑ Top", "plain"), {id: "toTop", hidden: true, title: "Back to the top of this tab"});
  up.onclick = () => scrollTo({top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
  document.body.append(up);
  addEventListener("scroll", () => up.hidden = scrollY < innerHeight, {passive: true});
})();
