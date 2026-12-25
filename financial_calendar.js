// Financial calendar: earnings, dividends and economic announcements by month. Uses $, api, money, accountMoney, clock and openChart from index.html.
(() => {
  const HOUR = 60 * 60 * 1000, COMING = 12, IN_CELL = 3;
  const KINDS = {earnings: "Earnings", dividend: "Dividends", economy: "Economy"};
  const COUNTRY = {US: "US", CA: "Canada"};
  const style = document.createElement("style");    // also used by the dashboard's widget
  style.textContent = `
    .cal-dot{display:inline-block;width:9px;height:9px;margin-right:6px;border-radius:2px;background:var(--act)}
    .cal-dot.dividend{background:var(--up)}.cal-dot.economy{background:#5a9fe0}
    .cal-list{list-style:none;margin:0;padding:0}
    .cal-list li{display:grid;grid-template-columns:92px minmax(0,1fr);gap:2px 12px;padding:7px 0;border-top:1px solid var(--line)}
    .cal-list li:first-child{border-top:0}
    @media (min-width:900px){#calList:has(li:nth-child(5)){columns:2;column-gap:32px}#calList li{break-inside:avoid}}
    .cal-list .dim,.cal-list small{color:var(--dim)}
    .cal-list small{display:block;font-size:12px}
    #calHead{justify-content:space-between}#calHead h2{margin:0}
    #calTools{margin:12px 0;column-gap:18px}
    #calTools label{display:flex;align-items:center;gap:6px}
    #calMonth{min-width:140px;text-align:center}
    #calGrid{table-layout:fixed;text-align:left}
    #calGrid th{padding:4px 6px;text-align:left}
    #calGrid td{height:92px;padding:0;border:1px solid var(--line);vertical-align:top}
    #calGrid td.other{background:var(--bg)}
    #calGrid button{display:block;width:100%;height:100%;min-height:92px;padding:5px 6px;background:none;color:var(--text);text-align:left;font-weight:400;border-radius:0;vertical-align:top}
    #calGrid button>*{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px}
    #calGrid button{display:flex;flex-direction:column;justify-content:flex-start;align-items:stretch;gap:2px}
    #calGrid .n{color:var(--dim);font-size:13px}
    #calGrid .today .n{color:var(--act);font-weight:600}
    #calGrid button:hover:enabled{filter:none;background:var(--line)}
    #calGrid button[aria-pressed=true]{box-shadow:inset 0 0 0 2px var(--act)}
    #calGrid button:disabled{opacity:1}
    #calGrid .more{color:var(--dim)}
    #calDay{font-size:14px;margin:16px 0 4px}
    #calMsg:not(:empty){color:var(--dim);margin:8px 0}
    #calNote{color:var(--dim);margin:12px 0 0;max-width:90ch}
    @media (max-width:640px){
      #calGrid td,#calGrid button{height:54px;min-height:54px}
      #calGrid button{flex-flow:row wrap;align-content:flex-start;gap:3px;padding:4px}
      #calGrid .n{flex-basis:100%}#calGrid .ev{width:9px;height:9px;font-size:0;line-height:0;flex:none}#calGrid .more{display:none}
    }`;
  const section = document.createElement("section");
  section.id = "calBox";
  section.innerHTML = `
    <div class="row" id="calHead"><h2>Financial calendar</h2>
      <div class="row"><button type="button" class="plain" id="calBack" aria-label="Month before">‹</button><strong id="calMonth" aria-live="polite"></strong>
        <button type="button" class="plain" id="calNext" aria-label="Month after">›</button><button type="button" class="plain" id="calToday">Today</button></div></div>
    <div class="row" id="calTools">
      ${Object.entries(KINDS).map(([key, name]) => `<label><input type="checkbox" value="${key}" checked><span><i class="cal-dot ${key}"></i>${name}</span></label>`).join("")}
      <select id="calCountry" aria-label="Economic announcements of"><option value="">US and Canada</option><option value="US">US only</option><option value="CA">Canada only</option></select>
    </div>
    <div id="calMsg" role="status">Loading. The first time takes a few seconds…</div>
    <table id="calGrid"></table>
    <h3 id="calDay"></h3>
    <ul class="cal-list" id="calList"></ul>
    <p id="calNote" class="note">Earnings and dividends are for the stocks you hold or watch. Dates come from Yahoo and the central banks, and can change. A dividend's day is its ex-dividend date: you need to own the stock before then. Most dividends are estimates from what the company paid before. Economic announcements are listed about three weeks ahead, and shown in your computer's time zone.</p>`;
  document.head.append(style);
  $("newsBox").closest("section").after(section);
  setup.group("calTools");
  setup.boxes("calCountry");

  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const at = day => new Date(day + "T00:00");
  const long = day => at(day).toLocaleDateString("en-US", {weekday: "long", month: "long", day: "numeric"});
  const brief = day => at(day).toLocaleDateString("en-US", {month: "short", day: "numeric"});
  const time = e => new Date(e.time).toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"});
  const value = (v, unit) => unit === "K" ? Math.round(v * 1000).toLocaleString("en-US").replace("-", "−") : `${v}${unit}`.replace("-", "−");

  // One event as {day, title, detail}, ready to show
  function read(e) {
    if (e.kind === "economy") {
      const numbers = [["Result", e.actual], ["expected", e.expected], ["last time", e.previous]].filter(([, v]) => v !== null).map(([name, v]) => `${name} ${value(v, e.unit)}`).join(", ");
      return {...e, day: iso(new Date(e.time)), title: e.name, detail: [`${COUNTRY[e.country]}, ${time(e)}`, e.period, numbers && numbers[0].toUpperCase() + numbers.slice(1)].filter(Boolean).join(". ")};
    }
    const own = e.held ? "You own it" : "On your watchlist", sure = e.kind === "earnings" ? (e.sure ? "Confirmed date" : "Estimated date") : e.sure ? "Date listed by Yahoo" : "Estimated date and amount";
    if (e.kind === "earnings") return {...e, day: e.date, title: `${e.symbol} earnings`, detail: [own, e.until ? `Some day until ${brief(e.until)}` : sure, e.eps !== null && `Expected profit ${money(e.eps, e.currency)} a share`].filter(Boolean).join(". ")};
    return {...e, day: e.date, title: `${e.symbol} ex-dividend`, detail: [own, sure, e.amount && `About ${accountMoney(e.amount)} for your shares`].filter(Boolean).join(". ")};
  }
  const sorted = events => events.map(read).sort((a, b) => a.day < b.day ? -1 : a.day > b.day ? 1 : (a.time || "") < (b.time || "") ? -1 : (a.time || "") > (b.time || "") ? 1 : a.title < b.title ? -1 : 1);
  const line = (e, withDay) => `<li><span class="dim">${withDay ? brief(e.day) : e.time ? time(e) : ""}</span><div><i class="cal-dot ${e.kind}" title="${KINDS[e.kind]}"></i>${e.symbol
    ? `<button class="link" data-open="${safe(e.symbol)}" title="Open this stock">${safe(e.symbol)}</button>${safe(e.title.slice(e.symbol.length))}` : safe(e.title)}<small>${safe(e.detail)}${withAlert(e)}</small></div></li>`;
  // A button that fills in the alert form on the Trade tab. Only for what is still to come and has a kind of alert
  function withAlert(e) {
    const kind = {earnings: "earnings_soon", dividend: "ex_dividend_soon", economy: "economy_soon"}[e.kind];
    if (e.kind === "economy" ? !e.topic || new Date(e.time) < new Date() : e.day < iso(new Date())) return "";
    return ` <button type="button" class="link" data-alert="${kind}" data-symbol="${safe(e.symbol || "")}" data-option="${e.topic ? `${e.country}:${e.topic}` : ""}" aria-label="Set an alert for ${safe(e.title)}">Set alert</button>`;
  }
  const alertFor = ({alert: kind, symbol, option}) => prepareAlert({kind, symbol, option});

  let events = null, shownMonth = new Date(new Date().getFullYear(), new Date().getMonth(), 1), picked = null;

  function draw() {
    $("calMonth").textContent = shownMonth.toLocaleDateString("en-US", {month: "long", year: "numeric"});
    if (!events) return;
    const kinds = [...$("calTools").querySelectorAll("input:checked")].map(b => b.value), country = $("calCountry").value;
    $("calCountry").disabled = !kinds.includes("economy");
    const wanted = events.filter(e => kinds.includes(e.kind) && (!country || !e.country || e.country === country));
    const byDay = new Map();
    for (const e of wanted) byDay.set(e.day, [...(byDay.get(e.day) || []), e]);
    const today = iso(new Date()), month = shownMonth.getMonth(), first = new Date(shownMonth);
    first.setDate(1 - first.getDay());
    let html = `<tr>${["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map(d => `<th scope="col">${d}</th>`).join("")}</tr>`;
    for (const d = first; d.getMonth() === month || d <= shownMonth;) {
      html += "<tr>";
      for (let i = 0; i < 7; i++, d.setDate(d.getDate() + 1)) {
        if (d.getMonth() !== month) { html += `<td class="other"></td>`; continue; }
        const key = iso(d), found = byDay.get(key) || [], few = found.length > IN_CELL + 1 ? found.slice(0, IN_CELL) : found;
        html += `<td class="${key === today ? "today" : ""}"><button type="button" data-day="${key}" aria-pressed="${key === picked}" ${found.length ? "" : "disabled"} aria-label="${long(key)}, ${found.length} ${found.length === 1 ? "event" : "events"}"><span class="n">${d.getDate()}</span>${
          few.map(e => `<span class="ev" title="${safe(e.title)}"><i class="cal-dot ${e.kind}"></i>${e.country ? `${e.country}: ` : ""}${safe(e.title)}</span>`).join("")}${few.length < found.length ? `<span class="more">${found.length - few.length} more</span>` : ""}</button></td>`;
      }
      html += "</tr>";
    }
    $("calGrid").dataset.name = $("calMonth").textContent;    // for its Excel file
    $("calGrid").innerHTML = html;
    const list = picked ? byDay.get(picked) || [] : wanted.filter(e => e.day >= today).slice(0, COMING);
    $("calDay").textContent = picked ? long(picked) : "Coming up";
    $("calList").innerHTML = list.map(e => line(e, !picked)).join("") || `<li><span></span><div class="dim">Nothing listed.</div></li>`;
  }

  let latest = 0, updated = 0;
  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/financial-calendar");
      if (id !== latest) return;
      events = sorted(r.events);
      $("calMsg").textContent = [...r.problems, r.no_date.length && `Yahoo has no coming earnings date for ${r.no_date.join(", ")}.`].filter(Boolean).join(" ");
      updated = r.problems.length ? 0 : Date.now();
      draw();
    } catch (e) {
      if (id !== latest) return;
      $("calMsg").textContent = `Couldn't update this at ${clock()}: ${e.message}`;
      updated = 0;
    }
  }
  function move(by) {
    shownMonth = by ? new Date(shownMonth.getFullYear(), shownMonth.getMonth() + by, 1) : new Date(new Date().getFullYear(), new Date().getMonth(), 1);
    picked = null;
    draw();
  }
  $("calBack").onclick = () => move(-1);
  $("calNext").onclick = () => move(1);
  $("calToday").onclick = () => move(0);
  $("calTools").onchange = draw;
  section.onclick = e => {
    const day = e.target.closest("[data-day]")?.dataset.day, {open} = e.target.dataset;
    if (open) openChart(open);
    if (e.target.dataset.alert) alertFor(e.target.dataset);
    if (!day) return;
    picked = picked === day ? null : day;
    draw();
    $("calGrid").querySelector(`[data-day="${day}"]`)?.focus();    // drawing made a new button
  };
  draw();

  // Reads nothing until the News tab is opened. The app keeps the dates for some hours, so opening it again is quick
  const isOpen = () => $("panel-news").classList.contains("open");
  let stale = true;
  const updateIfOpen = () => { if (isOpen() && (stale || Date.now() - updated >= HOUR)) { stale = false; update(); } };
  addEventListener("hashchange", () => setTimeout(updateIfOpen));
  document.addEventListener("autorefresh", updateIfOpen);
  for (const name of ["traded", "watchlistchanged"]) document.addEventListener(name, () => { stale = true; updateIfOpen(); });
  updateIfOpen();

  // A small version for the dashboard, which does nothing where there is no dashboard
  (window.dashboardWidgets ??= []).push({
    id: "calendar", name: "Financial calendar", group: "Markets and news", size: [6, 7],
    open: () => { goToTab("news"); bringUp(section); },
    async draw(box, {get}) {
      const r = await get("/api/financial-calendar"), today = iso(new Date());
      const coming = sorted(r.events).filter(e => e.day >= today).slice(0, COMING);
      box.innerHTML = `<ul class="cal-list">${coming.map(e => line(e, true)).join("") || "<li><span></span><div>Nothing listed.</div></li>"}</ul>`;
      box.onclick = e => {
        if (e.target.dataset.open) openChart(e.target.dataset.open);
        if (e.target.dataset.alert) alertFor(e.target.dataset);
      };
      return "Source: Yahoo and the central banks";
    },
  });
})();
