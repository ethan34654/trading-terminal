// Stock screener with alerts. Uses $, api, money, table, clock, goToTab and openChart from index.html.
(() => {
  const POLL_MS = 30 * 1000;    // only asks the app, not Yahoo
  const section = document.createElement("section");
  section.id = "screener";
  section.innerHTML = `
    <style>
      #screener .dim,#screenHelp{color:var(--dim)}
      #screener p{margin:0 0 10px;max-width:90ch}
      #screener h3{font-size:14px;margin:18px 0 8px}
      #screenFilters{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:8px 24px;margin:12px 0}
      #screenFilters div{display:grid;grid-template-columns:minmax(0,1fr) 84px 84px;gap:6px;align-items:center}
      #screenFilters input{width:100%;padding:5px 8px}
      #screenFilters small{color:var(--dim);display:block}
      #screenSectors div{display:flex;flex-wrap:wrap;gap:6px 18px;margin:8px 0}
      #screener summary{cursor:pointer}
      #screenMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #screenSave{margin-top:12px}
      #screenResults td:nth-child(2),#screenResults th:nth-child(2),#screenAlerts :is(td,th):nth-child(2),#screenUnclear :is(td,th),#screenSaved :is(td,th):nth-child(2){text-align:left}
      #screenUnclearBox{margin-top:12px}
      #screenUnclearBox .scroll{margin-top:8px}
      #screener .new td:first-child{box-shadow:inset 3px 0 var(--act)}
      #screenState.bad{color:var(--down)}
      #screenBanner{margin-top:8px;color:var(--act)}
      #screenBanner[hidden]{display:none}
      #tab-ideas[data-new]::after{content:attr(data-new);margin-left:6px;padding:1px 7px;border-radius:9px;background:var(--act);color:var(--bg);font-size:12px}
    </style>
    <h2>Stock screener</h2>
    <p class="dim">Set your own filters to list the US stocks that pass them. Save a screen, and the app checks it by itself and tells you when a new stock passes. <span class="note">Passing your filters doesn't make a stock a good buy.</span></p>
    <div id="screenAlertBox" hidden>
      <div class="row"><h3 id="screenAlertTitle">New matches</h3><button type="button" class="plain" id="screenSeen">Mark all as seen</button></div>
      <div class="scroll" tabindex="0" role="region" aria-labelledby="screenAlertTitle"><table id="screenAlerts"></table></div>
    </div>
    <h3>Saved screens</h3>
    <table id="screenSaved"></table>
    <p id="screenState" class="dim" style="margin-top:8px"></p>
    <form id="screenForm">
      <div class="row"><h3 id="screenTitle">New screen</h3>
        <select id="screenExample" aria-label="Fill in an example"><option value="">Fill in an example…</option></select>
        <button type="button" class="plain" id="screenClear">Clear filters</button></div>
      <div id="screenHelp">Leave a box empty to skip it. Point at a name to see what it means.</div>
      <div id="screenFilters"></div>
      <details id="screenSectors"><summary></summary><div></div></details>
      <div class="row" id="screenSave">
        <button>Show matches</button>
        <input id="screenName" maxlength="60" placeholder="Name, e.g. Cheap dividends" aria-label="Name of the screen">
        <button type="button" class="plain" id="screenKeep">Save and watch</button>
        <button type="button" class="plain" id="screenCopy" hidden>Save as a new screen</button>
      </div>
    </form>
    <div id="screenMsg" role="status"></div>
    <div id="screenOut" hidden>
      <h3 id="screenHead"></h3>
      <div class="scroll" tabindex="0" role="region" aria-labelledby="screenHead"><table id="screenResults"></table></div>
      <p id="screenNote" class="note dim" style="margin-top:8px"></p>
      <details id="screenUnclearBox"><summary></summary>
        <div class="scroll" tabindex="0" role="region" aria-label="Stocks that couldn't be judged"><table id="screenUnclear"></table></div>
      </details>
    </div>`;
  $("panel-ideas").append(section);
  const banner = document.createElement("div");    // above the tabs, so it shows on every one of them
  banner.id = "screenBanner";
  banner.setAttribute("role", "status");
  banner.hidden = true;
  $("stale").after(banner);

  const EXAMPLES = {
    "Growing, profitable, low debt, not expensive": {pe: [null, 20], roe: [15, null], growth: [15, null], debt_equity: [null, 1], cash_margin: [0, null]},
    "Cheap dividend payers": {cap: [10, null], pe: [null, 15], dividend: [3, null]},
    "Near their high and rising": {cap: [2, null], year: [30, null], high: [-5, null], average: [5, null]},
    "Profitable and not expensive": {cap: [10, null], forward_pe: [null, 20], roe: [15, null]},
  };
  $("screenExample").innerHTML += Object.keys(EXAMPLES).map(name => `<option>${name}</option>`).join("");

  // Names come from Yahoo and from the user, so they can't be trusted as HTML
  const count = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : word.endsWith("ch") ? "es" : "s"}`;
  const stockLink = s => `<button class="link" data-open="${safe(s.symbol)}" title="Show chart">${safe(s.symbol)}</button> <span class="dim">${safe(s.name)}</span>`;
  let metrics = null, sectors = [];
  let screens = [], newest = 0;    // the newest alert on the page
  let editing = null;              // the id of the saved screen in the form
  let latest = 0, job = 0;         // so an older, slower reply can't replace a newer one

  const CHANGES = ["year", "growth"];
  const unitOf = key => metrics.find(m => m.key === key).unit;
  const label = key => metrics.find(m => m.key === key).label;
  const amount = (n, unit) => unit.startsWith("$") ? `$${n.toLocaleString("en-US", {maximumFractionDigits: 2})}${unit.slice(1)}` : `${n.toLocaleString("en-US", {maximumFractionDigits: 2})}${unit}`;

  function show(key, value) {
    if (value === null) return `<span class="dim">no data</span>`;
    if (value === "never") return `<span class="dim">${{pe: "loss", forward_pe: "loss", growth: "no sales before", margin: "no sales", cash_margin: "no sales"}[key] || "negative"}</span>`;
    if (key === "price") return money(value);
    if (key === "cap") return `$${value.toLocaleString("en-US", {maximumFractionDigits: value < 10 ? 1 : 0})}B`;
    if (key === "volume") return `$${value.toLocaleString("en-US", {maximumFractionDigits: value < 10 ? 1 : 0})}M`;
    const written = value.toFixed(key === "debt_equity" ? 2 : 1).replace("-", "−") + (unitOf(key).startsWith("%") ? "%" : "");
    return CHANGES.includes(key) ? `<span class="${tone(value)}">${value > 0 ? "+" : ""}${written}</span>` : written;
  }

  function describe(rules) {
    const parts = Object.entries(rules.filters).map(([key, {min, max}]) => {
      const {label, unit} = metrics.find(m => m.key === key);
      if (min !== null && max !== null) return `${label} ${amount(min, unit)} to ${amount(max, unit)}`;
      return min !== null ? `${label} at least ${amount(min, unit)}` : `${label} at most ${amount(max, unit)}`;
    });
    if (rules.sectors.length) parts.push(rules.sectors.join(" or "));
    return parts.join(", ");
  }

  // The form

  function build(r) {
    ({metrics, sectors} = r);
    $("screenFilters").innerHTML = metrics.map(m => `<div title="${safe(m.help)}"><span>${m.label}${m.unit ? `<small>${m.unit}</small>` : ""}</span>
      <input type="number" step="any" data-min="${m.key}" placeholder="At least" aria-label="${m.label}, at least">
      <input type="number" step="any" data-max="${m.key}" placeholder="At most" aria-label="${m.label}, at most"></div>`).join("");
    $("screenSectors").querySelector("div").innerHTML = sectors.map(s => `<label><input type="checkbox" value="${s}"> ${s}</label>`).join("");
    nameSectors();
    fillForm(setup.read("screenRules", {sectors: [], filters: {}}));
  }

  const checkedSectors = () => [...$("screenSectors").querySelectorAll("input:checked")].map(b => b.value);
  const nameSectors = () => $("screenSectors").querySelector("summary").textContent = `Sectors: ${checkedSectors().join(", ") || "all"}`;
  $("screenSectors").onchange = nameSectors;

  function readForm() {
    const filters = {};
    for (const {key} of metrics) {
      const [min, max] = ["min", "max"].map(end => {
        const box = $("screenFilters").querySelector(`[data-${end}="${key}"]`);
        if (box.validity.badInput) throw new Error(`${label(key)} needs a number`);
        return box.value === "" ? null : Number(box.value);
      });
      if (min !== null && max !== null && min > max) throw new Error(`${label(key)}: the lowest value is above the highest`);
      if (min !== null || max !== null) filters[key] = {min, max};
    }
    return {sectors: checkedSectors(), filters};
  }

  function fillForm(rules, screen = null) {
    editing = screen && screen.id;
    $("screenFilters").querySelectorAll("input").forEach(box => {
      const limits = rules.filters[box.dataset.min || box.dataset.max];
      box.value = (limits && limits[box.dataset.min ? "min" : "max"]) ?? "";
    });
    $("screenSectors").querySelectorAll("input").forEach(b => b.checked = rules.sectors.includes(b.value));
    nameSectors();
    $("screenName").value = screen ? screen.name : "";
    nameForm();
  }

  function nameForm() {
    const screen = screens.find(s => s.id === editing);
    if (!screen) editing = null;
    $("screenTitle").textContent = screen ? `Saved screen: ${screen.name}` : "New screen";
    $("screenKeep").textContent = screen ? "Save changes" : "Save and watch";
    $("screenCopy").hidden = !screen;
  }

  // Runs one request from the form at a time. task gets a function that says if it's still wanted
  async function work(status, task) {
    const id = ++job, wanted = () => id === job;
    const buttons = section.querySelectorAll("#screenForm button, #screenSaved button");
    buttons.forEach(b => b.disabled = b !== closeButton || task !== matches);    // a save or a delete can't be stopped halfway
    $("screenMsg").textContent = status;
    // Reading company figures for the first time can take a minute or two, so show how far it is
    const progress = setInterval(async () => {
      const {reading} = await api("/api/screener").catch(() => ({}));
      if (reading && wanted()) $("screenMsg").textContent = `Reading company figures: ${reading[0].toLocaleString("en-US")} of ${reading[1].toLocaleString("en-US")}…`;
    }, 2000);
    try {
      const text = await task(wanted) || "";
      if (wanted()) $("screenMsg").textContent = text;
    } catch (e) {
      if (wanted()) $("screenMsg").textContent = e.message;
    }
    clearInterval(progress);
    if (wanted()) finish();
  }
  function finish() {
    job++;    // so a late progress reply can't put its message back
    section.querySelectorAll("#screenForm button, #screenSaved button").forEach(b => b.disabled = false);
  }

  async function matches(wanted) {
    const rules = readForm(), r = await api("/api/screener/run", rules);
    if (!wanted()) return;
    setup.keep("screenRules", rules);
    ran = rules;
    drawResults(r);
  }
  let ran = null;    // the filters of the results on screen, because the form can have others by now
  keepFresh($("screenOut"), 30, async () => {
    const id = job, r = await api("/api/screener/run", ran);
    return id === job && (() => drawResults(r));
  }, $("screenMsg"));

  // Closes the matches and keeps the filters
  const closeButton = addClear($("screenForm").querySelector("#screenSave button"), $("screenOut"), $("screenMsg"), () => {
    finish();
    $("screenOut").hidden = true;
    $("screenMsg").textContent = "";
  });
  closeButton.textContent = "Clear results";
  closeButton.setAttribute("aria-label", "Clear results");

  const LOADING = "Checking about 3,000 stocks. This can take half a minute…";
  $("screenForm").onsubmit = e => {
    e.preventDefault();
    if (metrics) work(LOADING, matches);
  };
  $("screenExample").onchange = e => {
    const example = EXAMPLES[e.target.value];
    e.target.value = "";
    if (!example || !metrics) return;
    fillForm({sectors: [], filters: Object.fromEntries(Object.entries(example).map(([k, [min, max]]) => [k, {min, max}]))});
    $("screenMsg").textContent = "Filled in. Change the numbers as you like, then click Show matches.";
  };
  $("screenClear").onclick = () => {
    if (!metrics) return;
    fillForm({sectors: [], filters: {}});
    setup.keep("screenRules", {sectors: [], filters: {}});
    $("screenOut").hidden = true;
    $("screenMsg").textContent = "";
  };

  function save(id) {
    if (!metrics) return;
    work(LOADING, async wanted => {
      const name = $("screenName").value.trim();
      if (!name) {
        $("screenName").focus();
        throw new Error("Type a name for the screen first");
      }
      const saved = await api(`/api/screener/screens${id ? `/${id}` : ""}`, {name, rules: readForm()}, id ? "PUT" : "POST");
      editing = saved.id;
      await update();
      await matches(wanted);
      return `Saved ${saved.name}. The stocks that pass now are the starting point, and you'll be told about new ones.`;
    });
  }
  $("screenKeep").onclick = () => save(editing);
  $("screenCopy").onclick = () => save(null);
  $("screenName").onkeydown = e => {
    if (e.key !== "Enter") return;
    e.preventDefault();    // Enter in the name box saves, instead of only showing the matches
    $("screenKeep").click();
  };

  // Results

  function drawResults(r) {
    const used = Object.keys(r.rules.filters);
    const columns = metrics.map(m => m.key).filter(k => ["price", "cap", "pe", "dividend", "year"].includes(k) || used.includes(k));
    const more = r.passed_count > r.passed.length ? `, the ${r.passed.length} largest are listed` : "";
    $("screenHead").textContent = r.passed_count ? `${count(r.passed_count, "stock")} ${r.passed_count === 1 ? "passes" : "pass"}${more}` : "No stock passes these filters";
    table($("screenResults"), ["Stock", "Sector", ...columns.map(label)], r.passed.map(s =>
      `<tr><td>${stockLink(s)}</td><td>${s.sector}</td>${columns.map(k => `<td>${show(k, s[k])}</td>`).join("")}</tr>`), "Try wider limits.");
    $("screenNote").textContent = covered(r.coverage);
    $("screenUnclearBox").hidden = !r.unclear_count;
    $("screenUnclearBox").querySelector("summary").textContent =
      `${count(r.unclear_count, "stock")} couldn't be judged, because Yahoo has no usable figure for a filter${r.unclear_count > r.unclear.length ? ` (${r.unclear.length} listed)` : ""}`;
    table($("screenUnclear"), ["Stock", "Missing"], r.unclear.map(s => `<tr><td>${stockLink(s)}</td><td>${s.missing.map(label).join(", ")}</td></tr>`));
    $("screenOut").hidden = false;
  }

  function covered(c) {
    const failed = c.failed.map(f => `${f.sector} (${f.at ? `using figures from ${when(f.at)}` : "not included"})`);
    return `Checked ${count(c.stocks, "stock")} above $5 on the New York Stock Exchange and Nasdaq, from Yahoo's lists for the 11 sectors`
      + (c.at ? `, read on ${when(c.at)}.` : ".")
      + (failed.length ? ` Yahoo's list was unavailable for ${failed.join(", ")}.` : "")
      + (c.short ? ` Yahoo left out ${count(c.short, "stock")} from its own lists this time.` : "")
      + (c.no_answer ? ` Yahoo didn't send company figures for ${count(c.no_answer, "stock")}, so try again in 15 minutes.` : "")
      + " Funds such as ETFs aren't included.";
  }

  // Saved screens and alerts

  function draw(r) {
    if (!metrics) build(r);
    screens = r.screens;
    nameForm();
    table($("screenSaved"), ["Name", "Filters", "Passing now", ""], screens.map(s => `<tr><td>${safe(s.name)}</td><td>${safe(describe(s.rules))}</td>
      <td>${s.checked ? s.passing.toLocaleString("en-US") : "Not checked yet"}</td>
      <td><button class="plain" data-show="${s.id}" aria-label="Show matches for ${safe(s.name)}">Show</button>
      <button class="plain" data-delete="${s.id}" aria-label="Delete ${safe(s.name)}">Delete</button></td></tr>`),
      "None yet. Set filters below, then click Save and watch.");

    let state = "";
    if (screens.length) {
      const c = r.coverage;
      if (r.problem) state = r.problem;
      else if (r.busy) state = "Checking now…";
      else if (c.failed.length) state = `Yahoo's lists couldn't be read for ${c.failed.length === 11 ? "any sector" : c.failed.map(f => f.sector).join(", ")}. The app tries again every 15 minutes, and stocks it can't check don't count as new.`;
      else state = `${c.at ? `Last checked ${when(c.at)}. ` : ""}${r.open ? "Checked every 30 minutes" : "The market is closed. When it's open, screens are checked every 30 minutes"} while the app is running, even if this page is closed.`;
    }
    $("screenState").textContent = state;
    $("screenState").className = screens.length && (r.problem || r.coverage.failed.length) ? "bad" : "dim";

    newest = r.alerts.length ? r.alerts[0].id : 0;
    $("screenAlertBox").hidden = !r.alerts.length;
    $("screenAlertTitle").textContent = r.unseen ? `New matches (${r.unseen} not seen yet)` : "New matches";
    $("screenSeen").hidden = !r.unseen;
    table($("screenAlerts"), ["Stock", "Passed", "Price then", "Found", "Now"], r.alerts.map(a => `<tr class="${a.seen ? "" : "new"}"><td>${stockLink(a)}</td>
      <td>${safe(a.screen)}</td><td>${money(a.price)}</td><td>${when(a.at)}</td><td>${a.passes ? "Still passes" : "No longer passes"}</td></tr>`));

    const fresh = r.alerts.filter(a => !a.seen);
    banner.hidden = !r.unseen;
    const text = r.unseen ? `${count(r.unseen, "new screener match")}: ${fresh.slice(0, 5).map(a => a.symbol).join(", ")}${r.unseen > 5 ? " and more" : ""}. ` : "";
    if (banner.dataset.text !== text) {    // rewriting it would make a screen reader say it again
      banner.dataset.text = text;
      banner.innerHTML = text && `${safe(text)}<button class="link">See ${r.unseen === 1 ? "it" : "them"}</button>`;
    }
    if (r.unseen) $("tab-ideas").dataset.new = r.unseen;
    else delete $("tab-ideas").dataset.new;
    document.title = document.title.replace(/^\(\d+\) /, "").replace(/^/, r.unseen ? `(${r.unseen}) ` : "");
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/screener");
      if (id === latest) draw(r);
    } catch (e) {
      if (id !== latest) return;
      $("screenState").textContent = "Can't reach the app. If it was stopped, your screens aren't being checked. Start it again with start.bat.";
      $("screenState").className = "bad";
    }
  }

  banner.onclick = e => {
    if (e.target.tagName !== "BUTTON") return;
    goToTab("ideas");
    bringUp($("screenAlertBox"), {behavior: "smooth"});
  };
  $("screenSeen").onclick = async () => {
    try {
      await api("/api/screener/seen", {up_to: newest});
    } catch (e) {
      $("screenMsg").textContent = e.message;
    }
    update();
  };
  section.addEventListener("click", e => {
    const {open, show, delete: remove} = e.target.dataset;
    if (open) openChart(open);
    if (show) {
      const screen = screens.find(s => s.id === Number(show));
      fillForm(screen.rules, screen);
      work(LOADING, matches).then(() => $("screenHead").scrollIntoView({behavior: "smooth", block: "center"}));
    }
    if (remove) {
      const screen = screens.find(s => s.id === Number(remove));
      if (!confirm(`Delete ${screen.name} and its alerts?`)) return;
      work("Deleting…", async () => {
        await api(`/api/screener/screens/${remove}`, null, "DELETE");
        await update();
        return `Deleted ${screen.name}`;
      });
    }
  });

  // Also while the page is hidden, so the count in the browser tab's title stays current
  setInterval(update, POLL_MS);
  update();
})();
