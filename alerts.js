// Smart alerts. Uses $, api, table, current and goToTab from index.html, openChart to open a stock and showPortfolio from portfolios.js.
(() => {
  const POLL_MS = 30 * 1000;    // only asks the app, not Yahoo
  const section = document.createElement("section");
  section.id = "alerts";
  section.innerHTML = `
    <style>
      #alerts .dim{color:var(--dim)}
      #alerts p{margin:0 0 10px;max-width:90ch}
      #alerts h3{font-size:14px;margin:18px 0 8px}
      #alerts label{display:flex;align-items:center;gap:6px}
      #alerts label[hidden]{display:none}
      #alertSymbol,#alertTarget{width:110px}
      #alertForm select{max-width:100%}
      #alertHint{margin:8px 0 0!important;min-height:20px}
      #alertMsg{min-height:20px;margin:4px 0 8px;color:var(--act)}
      #alerts td .plain{padding:4px 8px}
      #alerts .note{color:var(--dim);font-size:12px}
      #alertsOn :is(td,th):nth-child(2),#alertsDone :is(td,th):nth-child(2){text-align:left}
      #alertsDone .new td:first-child{box-shadow:inset 3px 0 var(--act)}
      #alertState{margin-top:8px!important}
      #alertState.bad{color:var(--down)}
      #alertBanner{margin-top:8px;color:var(--act)}
      #alertBanner[hidden]{display:none}
    </style>
    <h2>Smart alerts</h2>
    <p class="dim">Get told once when a stock does what you are waiting for. An alert never trades. <strong>Alerts are only checked while the app is running</strong> and your computer is awake.</p>
    <form id="alertForm" class="row">
      <label>Stock <input id="alertSymbol" required maxlength="10"></label>
      <select id="alertKind" aria-label="What to watch for">
        <optgroup label="Price">
          <option value="price_above">Price rises to</option>
          <option value="price_below">Price falls to</option>
          <option value="day_drop">Falls in one day by</option>
          <option value="loss">Falls below your average cost by</option>
        </optgroup>
        <optgroup label="RSI (14 days)">
          <option value="rsi_above">RSI rises above (overbought)</option>
          <option value="rsi_below">RSI falls below (oversold)</option>
        </optgroup>
        <optgroup label="Moving averages">
          <option value="cross_above">Crosses above</option>
          <option value="cross_below">Crosses below</option>
        </optgroup>
        <optgroup label="Valuation">
          <option value="ratio_below">Valuation falls below</option>
        </optgroup>
      </select>
      <select id="alertAverages" aria-label="Which averages">
        <option value="1/20">Price and its 20-day average</option>
        <option value="20/50">20-day and 50-day averages</option>
        <option value="50/200" selected>50-day and 200-day averages</option>
      </select>
      <select id="alertRatio" aria-label="Which ratio"></select>
      <label id="alertTargetBox"><span></span> <input id="alertTarget" type="number" required></label>
      <button>Set alert</button>
    </form>
    <p id="alertHint" class="dim"></p>
    <div id="alertMsg" role="status"></div>
    <table id="alertsOn"></table>
    <p id="alertState" class="dim"></p>
    <div id="alertDoneBox" hidden>
      <div class="row"><h3 id="alertDoneTitle">Went off</h3><button type="button" class="plain" id="alertSeen">Mark all as seen</button></div>
      <div class="scroll" tabindex="0" role="region" aria-labelledby="alertDoneTitle"><table id="alertsDone"></table></div>
    </div>
    <div class="row" id="alertDesktop" style="margin-top:12px" hidden>
      <button type="button" class="plain">Show desktop notifications too</button><span class="dim"></span>
    </div>`;
  $("orderForm").closest("section").after(section);
  const banner = document.createElement("div");    // above the tabs, so it shows on every one of them
  banner.id = "alertBanner";
  banner.setAttribute("role", "status");
  banner.hidden = true;
  $("stale").after(banner);

  // unit: before the number box. first: what the box starts with. hint: when it goes off
  const KINDS = {
    price_above: {name: a => `Rises to ${money(a.target, a.currency)}`, unit: "Price", hint: "Goes off when the price reaches your target or passes it."},
    price_below: {name: a => `Falls to ${money(a.target, a.currency)}`, unit: "Price", hint: "Goes off when the price reaches your target or passes it."},
    day_drop: {name: a => `Falls ${a.target}% in one day`, unit: "%", first: 5, hint: "Compares the latest price with the previous close."},
    loss: {name: a => `Falls ${a.target}% below your cost`, unit: "%", first: 10, hint: "For a stock you hold. Compares the latest price with your average cost, without dividends."},
    rsi_above: {name: a => `RSI rises above ${a.target}`, unit: "RSI", first: 70, hint: "RSI runs from 0 to 100 and shows how one-sided the recent price moves were. Above 70 is often called overbought. A strong stock can stay there for weeks."},
    rsi_below: {name: a => `RSI falls below ${a.target}`, unit: "RSI", first: 30, hint: "RSI runs from 0 to 100 and shows how one-sided the recent price moves were. Below 30 is often called oversold. A weak stock can stay there for weeks."},
    cross_above: {name: a => crossing(a, "above"), averages: true, hint: "Judged on closing prices, so it goes off after the market closes. The 50-day crossing above the 200-day is called a golden cross."},
    cross_below: {name: a => crossing(a, "below"), averages: true, hint: "Judged on closing prices, so it goes off after the market closes. The 50-day crossing below the 200-day is called a death cross."},
    ratio_below: {name: a => `${a.option} falls below ${a.target}`, unit: "", ratio: true, hint: "Uses the latest price and the company figures on its stock page. A low ratio can also mean the company is in trouble."}
  };
  const crossing = (a, way) => {
    const [fast, slow] = a.option.split("/");
    return `${fast === "1" ? "Price" : `${fast}-day average`} crosses ${way} the ${slow}-day average`;
  };

  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const when = s => new Date(s * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  const stock = a => `<button class="link" data-open="${safe(a.symbol)}" title="Open this stock">${safe(a.symbol)}</button>`;
  let latest = 0;          // so an older, slower reply can't replace a newer one
  let known = null;        // the alerts that went off before the last reply, to notice new ones
  let newest = 0;          // when the newest one on the page went off

  function draw(r) {
    if (!$("alertRatio").options.length) $("alertRatio").innerHTML = r.ratios.map(name => `<option>${safe(name)}</option>`).join("");
    table($("alertsOn"), ["Stock", "Alert", "Now", ""], r.on.map(a => `<tr><td>${stock(a)}</td>
      <td>${safe(KINDS[a.kind].name(a))}${a.met ? `<div class="note">Already true, so this waits for the next time it happens</div>` : ""}${a.note ? `<div class="note">${safe(a.note)}</div>` : ""}</td>
      <td>${safe(a.reading)}</td>
      <td><button class="plain" data-delete="${a.id}" aria-label="Delete the ${safe(a.symbol)} alert">Delete</button></td></tr>`),
      "No alerts are on.");

    let state = "";
    if (r.on.length) {
      if (r.problem) state = r.problem;
      else if (!r.open) state = "The market is closed. When it's open, alerts are checked about every 2 minutes.";
      else state = `Checked about every 2 minutes${r.checked ? `, last at ${new Date(r.checked * 1000).toLocaleTimeString()}` : ""}.`;
    }
    $("alertState").textContent = state;
    $("alertState").className = r.on.length && r.problem ? "bad" : "dim";

    newest = r.done.length ? r.done[0].fired : 0;
    $("alertDoneBox").hidden = !r.done.length;
    $("alertDoneTitle").textContent = r.unseen ? `Went off (${r.unseen} not seen yet)` : "Went off";
    $("alertSeen").hidden = !r.unseen;
    table($("alertsDone"), ["Stock", "What happened", "When", ""], r.done.map(a => `<tr class="${a.seen ? "" : "new"}"><td>${stock(a)}</td>
      <td>${safe(a.message)}</td><td>${when(a.fired)}</td>
      <td><button class="plain" data-on="${a.id}" aria-label="Turn the ${safe(a.symbol)} alert on again">Turn on again</button>
      <button class="plain" data-delete="${a.id}" aria-label="Delete the ${safe(a.symbol)} alert">Delete</button></td></tr>`));

    const unseen = r.done.filter(a => !a.seen);
    const other = r.elsewhere[0];    // the newest one from another portfolio, if there is none from this one
    banner.hidden = !r.unseen && !other;
    const text = !r.unseen && other ? `Alert in ${other.name}: ${other.message} ` : !r.unseen ? "" : r.unseen === 1 ? `Alert: ${unseen[0].message} ` : `${r.unseen} alerts went off. The newest: ${unseen[0].message} `;
    if (banner.dataset.text !== text) {    // rewriting it would make a screen reader say it again
      banner.dataset.text = text;
      banner.innerHTML = text && `${safe(text)}<button class="link">${r.unseen ? `See ${r.unseen === 1 ? "it" : "them"}` : `Open ${safe(other.name)}`}</button>`;
      banner.dataset.portfolio = r.unseen ? "" : other.portfolio;
    }

    const key = a => `alert-${a.id}-${a.fired}`;
    if (known && "Notification" in window && Notification.permission === "granted")
      [...unseen, ...r.elsewhere].filter(a => !known.has(key(a))).forEach(a => {
        const note = new Notification(`${a.symbol} alert`, {body: a.message, tag: key(a)});    // the tag stops two open pages from both showing it
        note.onclick = () => { window.focus(); see(a.portfolio); };
      });
    known = new Set([...r.done, ...r.elsewhere].map(key));
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/alerts");
      if (id === latest) draw(r);
    } catch (e) {
      if (id !== latest) return;
      $("alertState").textContent = "Can't reach the app. If it was stopped, alerts aren't being checked. Start it again with start.bat.";
      $("alertState").className = "bad";
    }
  }

  function see(portfolio) {
    if (portfolio) return showPortfolio(portfolio, "trade");
    goToTab("trade");
    $("alertDoneBox").scrollIntoView({behavior: "smooth", block: "center"});
  }
  banner.onclick = e => { if (e.target.tagName === "BUTTON") see(Number(banner.dataset.portfolio)); };

  function showKind() {
    const kind = $("alertKind").value, {unit, first, averages, ratio, hint} = KINDS[kind];
    $("alertAverages").hidden = !averages;
    $("alertRatio").hidden = !ratio;
    $("alertTargetBox").hidden = $("alertTarget").disabled = !!averages;
    $("alertTargetBox").firstElementChild.textContent = unit || "";
    const [min, max, step] = kind.startsWith("price") ? [0.01, 1000000, 0.01] : kind === "rsi_above" ? [50, 99, 1] : kind === "rsi_below" ? [1, 50, 1]
      : ratio ? [0.01, 10000, "any"] : [0.5, 99, 0.5];
    Object.assign($("alertTarget"), {min, max, step, value: first ?? ""});
    $("alertHint").textContent = hint;
  }
  $("alertKind").onchange = showKind;
  showKind();

  // The stock follows the chart until you type one yourself
  let typed = false;
  $("alertSymbol").oninput = () => typed = $("alertSymbol").value !== "";
  const follow = () => { if (!typed) $("alertSymbol").value = current || $("symbol").value; };
  new MutationObserver(follow).observe($("quote"), {childList: true});
  follow();

  // Runs one change at a time
  async function work(status, job) {
    $("alertForm").querySelector("button").disabled = true;
    $("alertMsg").textContent = status;
    try {
      $("alertMsg").textContent = await job();
    } catch (e) {
      $("alertMsg").textContent = e.message;
    }
    $("alertForm").querySelector("button").disabled = false;
    update();
  }
  const isOn = a => `Alert on: ${a.symbol}, ${KINDS[a.kind].name(a).replace(/^[RFCP](?=[a-z])/, c => c.toLowerCase())}. Now: ${a.reading}.` +
    (a.met ? " That is already true, so it waits for the next time it happens." : "");

  $("alertForm").onsubmit = e => {
    e.preventDefault();
    const kind = $("alertKind").value, {averages, ratio} = KINDS[kind];
    work("Setting…", async () => {
      const a = await api("/api/alerts", {symbol: $("alertSymbol").value, kind, target: averages ? null : Number($("alertTarget").value),
        option: averages ? $("alertAverages").value : ratio ? $("alertRatio").value : null});
      typed = false;
      follow();
      showKind();
      return isOn(a);
    });
  };

  section.addEventListener("click", e => {
    const {open, on, delete: remove} = e.target.dataset;
    if (open) openChart(open);
    if (on) work("Turning on…", async () => isOn(await api(`/api/alerts/${on}/on`, {})));
    if (remove) work("Deleting…", async () => {
      await api(`/api/alerts/${remove}`, null, "DELETE");
      return "Alert deleted";
    });
  });
  $("alertSeen").onclick = () => work("", async () => {
    await api("/api/alerts/seen", {up_to: newest});
    return "";
  });

  function showDesktop() {
    if (!("Notification" in window)) return;
    const {permission} = Notification;
    $("alertDesktop").hidden = false;
    $("alertDesktop").querySelector("button").hidden = permission !== "default";
    $("alertDesktop").querySelector("span").textContent = permission === "granted" ? "Desktop notifications show while this page is open, even in a background tab."
      : permission === "denied" ? "Desktop notifications are blocked for this page in your browser's settings." : "";
  }
  $("alertDesktop").querySelector("button").onclick = async () => {
    await Notification.requestPermission();
    showDesktop();
  };
  showDesktop();

  // Also while the page is hidden, for the desktop notifications
  setInterval(update, POLL_MS);
  update();
})();
