// What makes the page work like a terminal: the market bar at the very top, keyboard shortcuts, the list of sections beside
// the two long tabs, and the Trade tab with its watchlist next to the chart. Runs after the sections are made.
// Uses $, api, tabs, goToTab, openChart, safe, change, fixed, day and lastChart from index.html.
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
  async function loadTape() {
    try {
      const r = await api("/api/tape");
      ({open, until} = r);
      items.innerHTML = r.items.map(i => {
        const price = i.price.toLocaleString("en-US", {minimumFractionDigits: i.digits, maximumFractionDigits: i.digits});
        const moved = i.yield ? `<span>${i.change > 0 ? "+" : ""}${fixed(i.change, 2)}</span>` : change(i.change, 2);    // a rate that rises is neither good nor bad
        return `<button type="button" data-tab="${i.tab}" title="Since the close before. Latest price: ${day(i.date)}"><b>${safe(i.name)}</b> ${price}${i.yield ? "%" : ""} ${moved}</button>`;
      }).join("");
    } catch { /* it keeps what it had, and the next refresh tries again */ }
    drawState();
  }
  items.onclick = e => { const to = e.target.closest("button"); if (to) goToTab(to.dataset.tab); };
  setInterval(drawState, 10000);
  document.addEventListener("autorefresh", loadTape);
  drawState();
  loadTape();

  // ---------------------------------------------------------------- keyboard: G and then a letter opens a tab
  const KEYS = {d: "dashboard", t: "trade", p: "portfolio", i: "ideas", r: "research", f: "forecast", o: "options", m: "market", e: "economy", b: "bonds",
    c: "currencies", k: "commodities", a: "alternatives", n: "news", q: "quality"};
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
