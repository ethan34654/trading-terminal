// Event tracker: earnings, dividends, splits, insider trades, analyst ratings, SEC reports and news of each stock.
// Uses $, api, clock, openChart and watched from index.html, and savedItems from bookmarks.js.
(() => {
  const HOUR = 60 * 60 * 1000;
  const FIRST = 60;    // events listed before "Show more"
  const KINDS = savedItems.kinds;
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #eventsBox .dim,#eventsMsg,#eventsNote{color:var(--dim)}
      #eventsMsg{min-height:20px;margin:8px 0}
      #eventKinds{display:flex;flex-wrap:wrap;gap:6px 18px;margin:12px 0 0}
      #eventKinds label{white-space:nowrap}
      #eventsBox h3{font-size:14px;margin:14px 0 4px}
      #eventsBox .events{max-height:520px;overflow:auto;border-top:1px solid var(--line)}
      #eventsBox .event{display:grid;grid-template-columns:96px 130px minmax(0,1fr) auto;gap:2px 14px;padding:9px 0;border-bottom:1px solid var(--line)}
      #eventsBox .event>div{min-width:0;overflow-wrap:anywhere}
      #eventsBox .event a{color:var(--text)}
      #eventsBox .event .saveItem{text-align:right;align-self:start}
      #eventsNote p{margin:8px 0 0;max-width:90ch}
      @media (max-width:640px){#eventsBox .event{grid-template-columns:minmax(0,1fr) auto}#eventsBox .event .what{grid-column:1/-1}#eventsBox .event .saveItem{grid-column:1/-1;text-align:left}}
    </style>
    <h2>Events and news by stock</h2>
    <div class="row">
      <select id="eventList" aria-label="Which stocks"><option value="held">Stocks you own</option><option value="watched">Your watchlist</option></select>
      <select id="eventStock" aria-label="One stock or all"><option value="">All of them</option></select>
      <select id="eventDays" aria-label="How far back"><option value="30">Past 30 days</option><option value="90" selected>Past 90 days</option><option value="365">Past year</option></select>
    </div>
    <div id="eventKinds" role="group" aria-label="Kinds of events"></div>
    <div id="eventsMsg" role="status">Loading…</div>
    <div id="comingBox" hidden><h3 id="comingTitle">Coming up</h3><div id="coming" class="events" tabindex="0" role="region" aria-labelledby="comingTitle"></div></div>
    <div id="pastBox" hidden><h3 id="pastTitle">Past events and news</h3><div id="past" class="events" tabindex="0" role="region" aria-labelledby="pastTitle"></div></div>
    <button type="button" id="eventsMore" class="plain" style="margin-top:10px" hidden></button>
    <div id="eventsNote" class="note"></div>`;
  section.id = "eventsBox";
  $("savedBox").before(section);
  $("eventKinds").innerHTML = Object.entries(KINDS).map(([key, name]) => `<label><input type="checkbox" value="${key}" checked> ${name}</label>`).join("");

  setup.boxes("eventList", "eventDays");
  setup.later("eventStock");
  setup.group("eventKinds");

  let found = null, all = false;    // found: the last reply. all: whether to list more than the first ones

  function add(parent, tag, text = "", className = "") {
    const el = document.createElement(tag);
    el.textContent = text;    // names and headlines come from other websites, so never as HTML
    el.className = className;
    parent.append(el);
    return el;
  }

  const year = new Date().getFullYear();
  function when(iso) {
    const day = new Date(iso.length > 10 ? iso : iso + "T00:00");
    return day.toLocaleDateString("en-US", {month: "short", day: "numeric", ...(day.getFullYear() !== year && {year: "numeric"})});
  }

  function build(e) {
    const row = document.createElement("div");
    row.className = "event";
    const stocks = add(row, "div");
    e.about.forEach((symbol, i) => {
      if (i) stocks.append(", ");
      const b = add(stocks, "button", symbol, "link");
      b.dataset.show = symbol;
      b.title = "Show chart";
    });
    const kind = add(row, "div", when(e.time));
    add(kind, "div", KINDS[e.kind], "dim");
    const what = add(row, "div", "", "what");
    if (e.url) {
      const link = add(what, "a", e.title);
      link.href = e.url;    // events.py and news.py only let http and https links through
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    } else what.append(e.title);
    const more = [e.detail, e.kind === "news" && `Source: ${e.source}`].filter(Boolean).join(" · ");
    if (more) add(what, "div", more, "dim");
    row.append(savedItems.button({key: e.key, kind: e.kind, about: e.about, title: e.title, source: e.source, url: e.url, time: e.time}));
    return row;
  }

  function draw() {
    const stock = $("eventStock").value;
    const kinds = new Set([...$("eventKinds").querySelectorAll(":checked")].map(box => box.value));
    const since = new Date(found.today + "T00:00Z");
    since.setUTCDate(since.getUTCDate() - Number($("eventDays").value));
    const first = since.toISOString().slice(0, 10);
    const shown = found.events.filter(e => kinds.has(e.kind) && (!stock || e.about.includes(stock)) && e.time.slice(0, 10) >= first);
    const coming = shown.filter(e => e.coming).reverse(), past = shown.filter(e => !e.coming);    // the next one first
    $("coming").replaceChildren(...coming.map(build));
    $("past").replaceChildren(...past.slice(0, all ? past.length : FIRST).map(build));
    $("comingBox").hidden = !coming.length;
    $("pastBox").hidden = !past.length;
    $("eventsMore").hidden = past.length <= FIRST;
    $("eventsMore").textContent = all ? "Show fewer" : `Show all ${past.length}`;
    $("eventsMsg").textContent = !found.stocks.length
      ? ($("eventList").value === "held" ? "Buy a stock to follow its events here." : "Your watchlist is empty. Add a stock to it on the Trade tab.")
      : shown.length ? "" : "Nothing matches these choices.";

    const notes = [
      found.problem && "Your holdings couldn't be loaded, so this includes every stock you have traded.",
      found.left_out.length && `To limit requests to Yahoo, this covers ${found.stocks.length} stocks and leaves out ${found.left_out.join(", ")}.`,
      found.failed.length && `Yahoo didn't give everything: ${found.failed.map(f => `${f.symbol} (${f.what.join(", ")})`).join("; ")}. The app asks again after 15 minutes.`,
      found.stocks.length && "Analyst ratings list only upgrades, downgrades and first ratings. Yahoo doesn't announce splits ahead of time, so one shows up on the day it happens, or earlier in the news. Company reports are the ones US-listed companies must file when something important happens.",
    ];
    $("eventsNote").replaceChildren(...notes.filter(Boolean).map(text => Object.assign(document.createElement("p"), {textContent: text})));
  }

  let latest = 0, updated = 0, stale = true;    // latest: so an older, slower reply can't replace a newer one
  async function update() {
    const id = ++latest;
    stale = false;
    if (!found) $("eventsMsg").textContent = "Loading. The first time takes a second or two per stock…";
    try {
      const r = await api(`/api/events?stocks=${$("eventList").value}`);
      if (id !== latest) return;
      found = r;
      const stock = $("eventStock").value;
      $("eventStock").replaceChildren(new Option("All of them", ""), ...r.stocks.map(s => new Option(s, s, false, s === stock)));
      draw();
      updated = r.problem || r.failed.length ? 0 : Date.now();
    } catch (e) {
      if (id !== latest) return;
      $("eventsMsg").textContent = `Couldn't update this at ${clock()}: ${e.message}`;
      updated = 0;
    }
  }

  // Reads nothing until the News tab is opened, because each stock takes several requests
  const isOpen = () => $("panel-news").classList.contains("open");
  const updateIfOpen = () => { if (isOpen() && (stale || Date.now() - updated >= HOUR)) update(); };
  const changed = () => { stale = true; updateIfOpen(); };
  addEventListener("hashchange", () => { if (stale) updateIfOpen(); });
  document.addEventListener("autorefresh", updateIfOpen);
  document.addEventListener("traded", () => { if ($("eventList").value === "held") changed(); });
  document.addEventListener("watchlistchanged", () => { if (found && $("eventList").value === "watched" && watched.map(w => w.symbol).join() !== [...found.stocks, ...found.left_out].join()) changed(); });
  $("eventList").onchange = () => {
    found = null;
    all = false;
    $("eventStock").value = "";
    setup.keep("eventStock", "");
    for (const id of ["comingBox", "pastBox", "eventsMore"]) $(id).hidden = true;
    $("eventsNote").replaceChildren();
    update();
  };
  $("eventStock").onchange = $("eventDays").onchange = $("eventKinds").onchange = () => { all = false; if (found) draw(); };
  $("eventsMore").onclick = () => {
    all = !all;
    draw();
    if (!all) $("eventsMore").scrollIntoView({block: "nearest"});    // the button moved up with the end of the list
  };
  section.onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };
  updateIfOpen();
})();
