// What makes the page work like a terminal: the market bar at the very top, keyboard shortcuts, the list of sections beside
// the two long tabs, and the Trade tab with its watchlist next to the chart. Runs after the sections are made.
// Uses $, api, tabs, goToTab, openChart, safe, change, fixed, money, day, watched, latestPortfolio and lastChart from index.html.
(() => {
  // ---------------------------------------------------------------- the market bar
  const bar = $("tape"), items = bar.querySelector(".quotes"), state = $("marketState");
  let until = null, open = null;
  function drawState() {
    const now = new Date(), clock = now.toLocaleTimeString("en-US", {timeZone: "America/New_York", hour: "numeric", minute: "2-digit"});
    if (until && now / 1000 >= until) {    // the bell rang since the last answer
      open = !open;
      until = null;
      loadTape();
    }
    const at = until && new Date(until * 1000).toLocaleString("en-US", {hour: "numeric", minute: "2-digit"});
    state.className = open ? "open" : "";
    state.textContent = open === null ? "" : open ? "US market open" : "US market closed";
    state.title = !at ? "" : open ? `Closes at ${at} your time` : `Opens at ${at} your time`;
    $("nyTime").textContent = `${clock} New York`;
  }
  // Mostly the main markets. In between, one other group at a time: your own stocks, big moves, sectors, the world and more
  const MAIN_MS = 20000, OTHER_MS = 10000, OTHERS_KEPT_MS = 3 * 60000;
  let main = [], others = [], loadedOthers = 0, now = null, next = 0, timer;    // now: the name of the group it shows, or null for the main markets
  function ownStocks() {
    const found = new Map(watched.filter(w => !w.error && w.percent !== null).map(w => [w.symbol, {price: w.price, currency: w.currency, change: w.percent / 100}]));
    for (const s of latestPortfolio?.today?.stocks || []) {
      const held = latestPortfolio.holdings.find(h => h.symbol === s.symbol);
      if (held && !s.name && s.percent !== null) found.set(s.symbol, {price: held.local_price, currency: held.currency, change: s.percent / 100});
    }
    return [...found].map(([symbol, s]) => ({name: symbol, symbol, digits: 2, ...s})).sort((a, b) => Math.abs(b.change) - Math.abs(a.change)).slice(0, 8);
  }
  const groups = () => [{name: "Your stocks", items: ownStocks()}, ...others].filter(g => g.items.length);
  function drawItems() {
    const group = now && groups().find(g => g.name === now);
    items.innerHTML = (group ? `<span>${safe(group.name)}:</span>` : "") + (group ? group.items : main).map(i => {
      const price = i.digits === null ? "" : i.currency ? money(i.price, i.currency) : i.price.toLocaleString("en-US", {minimumFractionDigits: i.digits, maximumFractionDigits: i.digits});
      const moved = i.yield ? `<span>${i.change > 0 ? "+" : ""}${fixed(i.change, 2)}</span>` : change(i.change, 2);    // a rate that rises is neither good nor bad
      const to = i.symbol ? `data-stock="${safe(i.symbol)}"` : `data-tab="${i.tab}"`;
      return `<button type="button" ${to} title="${i.company ? `${safe(i.company)}. ` : ""}Since the close before.${i.date ? ` Latest price: ${day(i.date)}` : ""}"><b>${safe(i.name)}</b> ${price}${i.yield ? "%" : ""} ${moved}</button>`;
    }).join("");
  }
  async function loadTape() {
    try {
      const r = await api("/api/tape");
      ({open, until} = r);
      main = r.items;
      if (!now) drawItems();
    } catch { /* it keeps what it had, and the next refresh tries again */ }
    drawState();
  }
  async function loadOthers() {
    if (Date.now() - loadedOthers < OTHERS_KEPT_MS) return;
    loadedOthers = Date.now();
    try { others = (await api("/api/tape/more")).groups; } catch { /* your own stocks still take their turn */ }
    if (!others.length) loadedOthers = 0;    // Yahoo can refuse just after the app starts, so the next turn asks again
  }

  let still = false;    // you stopped it
  try { still = localStorage.getItem("tapeStill") === "yes"; } catch { /* it moves */ }
  const pause = $("tapePause");
  function drawPause() {
    pause.textContent = still ? "▶" : "❚❚";
    pause.title = still ? "Show other markets and your stocks in turn" : "Keep the main markets here";
    pause.setAttribute("aria-label", pause.title);
  }
  function show(name) {
    now = name;
    drawItems();
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) items.animate([{opacity: 0}, {opacity: 1}], 400);
  }
  function turn() {
    clearTimeout(timer);
    if (still) return;
    timer = setTimeout(() => {
      // Not while you point at it or use it with the keyboard, and not in a tab of the browser you aren't looking at
      if (!document.hidden && !items.matches(":hover,:focus-within")) {
        const all = groups();
        if (now) show(null);
        else if (all.length) show(all[next++ % all.length].name);
        loadOthers();
      }
      turn();
    }, now ? OTHER_MS : MAIN_MS);
  }
  pause.onclick = () => {
    still = !still;
    try { localStorage.setItem("tapeStill", still ? "yes" : "no"); } catch { /* it lasts until the page is closed */ }
    drawPause();
    if (still && now) show(null);
    if (!still) loadOthers();
    turn();
  };
  items.onclick = e => {
    const to = e.target.closest("button")?.dataset;
    if (to?.stock) openChart(to.stock);
    else if (to) goToTab(to.tab);
  };
  setInterval(drawState, 10000);
  document.addEventListener("autorefresh", loadTape);
  drawPause();
  drawState();
  loadTape();
  if (!still) setTimeout(loadOthers, 5000);    // after what the page needs first
  turn();

  // ---------------------------------------------------------------- keyboard: G and then a letter opens a tab
  const KEYS = {d: "dashboard", t: "trade", p: "portfolio", i: "ideas", r: "research", f: "forecast", o: "options", m: "market", e: "economy", b: "bonds",
    c: "currencies", k: "commodities", n: "news", q: "quality"};
  for (const [key, name] of Object.entries(KEYS)) $(`tab-${name}`).title = `G then ${key.toUpperCase()}`;
  const help = $("keys");
  const keyRow = (keys, what) => `<li><span>${keys.map(k => `<kbd>${k}</kbd>`).join(" ")}</span>${what}</li>`;
  help.querySelector("ul").innerHTML = keyRow(["/"], "Search") + keyRow(["?"], "Show this list") +
    Object.entries(KEYS).map(([key, name]) => keyRow(["G", key.toUpperCase()], $(`tab-${name}`).textContent)).join("");
  $("keysOpen").onclick = () => help.showModal();
  help.onclick = e => { if (e.target === help) help.close(); };    // the dark part around it
  let pressedG = 0;
  document.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey || help.open || e.target.closest?.("input,select,textarea,[contenteditable]")) return;
    const key = e.key.toLowerCase(), second = Date.now() - pressedG < 1500;
    pressedG = 0;
    if (second && KEYS[key]) {
      goToTab(KEYS[key]);
      e.preventDefault();
    } else if (key === "g") pressedG = Date.now();
    else if (key === "?") {
      e.preventDefault();
      help.showModal();
    }
  });

  // ---------------------------------------------------------------- the list of sections marks the one you are looking at
  const lists = [...document.querySelectorAll(".jump")];
  let waiting = false;
  function markSection() {
    waiting = false;
    const line = $("top").getBoundingClientRect().bottom + 60;
    for (const list of lists) {
      if (!list.parentElement.classList.contains("open")) continue;
      const sections = [...list.parentElement.querySelectorAll(":scope>section")];
      const here = sections.findLast(s => s.getBoundingClientRect().top <= line) || sections[0];
      const title = here.querySelector("h2").textContent.trim();
      for (const b of list.querySelectorAll(".group button")) {
        if (b.textContent !== title) b.removeAttribute("aria-current");
        else if (!b.hasAttribute("aria-current")) {
          b.setAttribute("aria-current", "true");
          const box = b.closest(".jump>div"), room = box.clientHeight;    // the list scrolls by itself on a low screen
          if (b.offsetTop < box.scrollTop || b.offsetTop + b.offsetHeight > box.scrollTop + room) box.scrollTop = b.offsetTop - room / 2;
        }
      }
    }
  }
  const markSoon = () => { if (!waiting) { waiting = true; requestAnimationFrame(markSection); } };
  addEventListener("scroll", markSoon, {passive: true});
  new MutationObserver(markSoon).observe($("panels"), {subtree: true, attributes: true, attributeFilter: ["class"]});
  markSoon();

  // ---------------------------------------------------------------- the Trade tab
  // The watchlist and the forms for orders and alerts come right after the chart, also for the keyboard. Other sections
  // still move when the page has loaded, so this waits for them
  addEventListener("DOMContentLoaded", () => {
    const [watch, orders, alerts] = ["watch", "orderForm", "alertForm"].map(id => $(id).closest("section"));
    watch.id = "watchSection";
    orders.classList.add("half");
    alerts.classList.add("half");
    $("search").closest("section").after(watch, orders, alerts);
  });

  $("msg").before($("cost"));    // after the button for shorting

  // The first visit shows the stock you had open last, or your largest holding
  const trade = $("panel-trade");
  function openLast() {
    if (!trade.classList.contains("open") || asked) return;
    const symbol = lastChart?.symbol || latestPortfolio?.holdings.toSorted((a, b) => b.value - a.value)[0]?.symbol;
    if (symbol) load(symbol);
  }
  new MutationObserver(openLast).observe(trade, {attributes: true, attributeFilter: ["class"]});
  document.addEventListener("portfolio", openLast);
  openLast();
})();
