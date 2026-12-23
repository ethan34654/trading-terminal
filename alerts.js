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
    <p class="dim">Get told once when a stock or your account does what you are waiting for. An alert never trades. <strong>Alerts are only checked while the app is running</strong> and your computer is awake.</p>
    <form id="alertForm" class="row">
      <label id="alertSymbolBox">Stock <input id="alertSymbol" required maxlength="10"></label>
      <select id="alertKind" aria-label="What to watch for">
        <optgroup label="Price">
          <option value="price_above">Price rises to</option>
          <option value="price_below">Price falls to</option>
          <option value="day_drop">Falls in one day by</option>
          <option value="day_rise">Rises in one day by</option>
          <option value="loss">Falls below your average cost by</option>
          <option value="gain">Rises above your average cost by</option>
          <option value="year_high">New 1-year high</option>
          <option value="year_low">New 1-year low</option>
        </optgroup>
        <optgroup label="RSI (14 days)">
          <option value="rsi_above">RSI rises above (overbought)</option>
          <option value="rsi_below">RSI falls below (oversold)</option>
        </optgroup>
        <optgroup label="Moving averages">
          <option value="cross_above">Crosses above</option>
          <option value="cross_below">Crosses below</option>
        </optgroup>
        <optgroup label="MACD and Bollinger Bands">
          <option value="macd_above">MACD crosses above its signal line</option>
          <option value="macd_below">MACD crosses below its signal line</option>
          <option value="band_above">Price rises above the upper band</option>
          <option value="band_below">Price falls below the lower band</option>
        </optgroup>
        <optgroup label="Valuation">
          <option value="ratio_below">Valuation falls below</option>
          <option value="ratio_above">Valuation rises above</option>
        </optgroup>
        <optgroup label="Coming dates">
          <option value="earnings_soon">Earnings report is near</option>
          <option value="ex_dividend_soon">Ex-dividend date is near</option>
        </optgroup>
        <optgroup label="Your whole account">
          <option value="total_above">Account rises to</option>
          <option value="total_below">Account falls to</option>
          <option value="account_day_drop">Account falls in one day by</option>
          <option value="account_drawdown">Account falls below its high by</option>
          <option value="stock_weight">One stock is more than</option>
          <option value="sector_weight">One sector is more than</option>
          <option value="cash_below">Cash falls below</option>
        </optgroup>
      </select>
      <select id="alertAverages" aria-label="Which averages">
        <option value="1/20">Price and its 20-day average</option>
        <option value="20/50">20-day and 50-day averages</option>
        <option value="50/200" selected>50-day and 200-day averages</option>
      </select>
      <select id="alertRatio" aria-label="Which ratio"></select>
      <label id="alertTargetBox"><span></span> <input id="alertTarget" type="number" required> <span></span></label>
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

  // unit: before the number box, and after: behind it. first: what the box starts with. hint: when it goes off. account: about no single stock
  // range: the lowest and highest number, and the step, if they aren't those of a percentage. none: takes no number
  const AMOUNT = [0.01, 1e12, 0.01], OWN = currencySign(shownPortfolio.currency), WHOLE = [1, 100, 1];
  const KINDS = {
    price_above: {name: a => `Rises to ${money(a.target, a.currency)}`, unit: "Price", hint: "Goes off when the price reaches your target or passes it."},
    price_below: {name: a => `Falls to ${money(a.target, a.currency)}`, unit: "Price", hint: "Goes off when the price reaches your target or passes it."},
    day_drop: {name: a => `Falls ${a.target}% in one day`, unit: "%", first: 5, hint: "Compares the latest price with the previous close."},
    loss: {name: a => `Falls ${a.target}% below your cost`, unit: "%", first: 10, hint: "For a stock you hold. Compares the latest price with your average cost, without dividends."},
    rsi_above: {name: a => `RSI rises above ${a.target}`, unit: "RSI", first: 70, hint: "RSI runs from 0 to 100 and shows how one-sided the recent price moves were. Above 70 is often called overbought. A strong stock can stay there for weeks."},
    rsi_below: {name: a => `RSI falls below ${a.target}`, unit: "RSI", first: 30, hint: "RSI runs from 0 to 100 and shows how one-sided the recent price moves were. Below 30 is often called oversold. A weak stock can stay there for weeks."},
    cross_above: {name: a => crossing(a, "above"), averages: true, hint: "Judged on closing prices, so it goes off after the market closes. The 50-day crossing above the 200-day is called a golden cross."},
    cross_below: {name: a => crossing(a, "below"), averages: true, hint: "Judged on closing prices, so it goes off after the market closes. The 50-day crossing below the 200-day is called a death cross."},
    ratio_below: {name: a => `${a.option} falls below ${a.target}`, unit: "", ratio: true, hint: "Uses the latest price and the company figures on its stock page. A low ratio can also mean the company is in trouble."},
    ratio_above: {name: a => `${a.option} rises above ${a.target}`, unit: "", ratio: true, hint: "Uses the latest price and the company figures on its stock page."},
    day_rise: {name: a => `Rises ${a.target}% in one day`, unit: "%", first: 5, hint: "Compares the latest price with the previous close."},
    gain: {name: a => `Rises ${a.target}% above your cost`, unit: "%", first: 20, range: [0.5, 10000, 0.5], hint: "For a stock you hold. Compares the latest price with your average cost, without dividends."},
    year_high: {name: () => "New 1-year high", none: true, hint: "Goes off when the price rises above its highest price of the past year."},
    year_low: {name: () => "New 1-year low", none: true, hint: "Goes off when the price falls below its lowest price of the past year."},
    macd_above: {name: () => "MACD crosses above its signal line", none: true, hint: "Judged on closing prices, with 12, 26 and 9 days, so it goes off after the market closes. Often read as the price gaining strength. It gives many false signs when a stock moves sideways."},
    macd_below: {name: () => "MACD crosses below its signal line", none: true, hint: "Judged on closing prices, with 12, 26 and 9 days, so it goes off after the market closes. Often read as the price losing strength. It gives many false signs when a stock moves sideways."},
    band_above: {name: () => "Price rises above the upper Bollinger Band", none: true, hint: "The band is two standard deviations above the 20-day average, and moves with the price during the day."},
    band_below: {name: () => "Price falls below the lower Bollinger Band", none: true, hint: "The band is two standard deviations below the 20-day average, and moves with the price during the day."},
    earnings_soon: {name: a => `Earnings report within ${weekdays(a.target)}`, unit: "Within", after: "weekdays", first: 3, range: [1, 30, 1], hint: "Uses the date in Yahoo's calendar, which can be an estimate and can move."},
    ex_dividend_soon: {name: a => `Ex-dividend date within ${weekdays(a.target)}`, unit: "Within", after: "weekdays", first: 3, range: [1, 30, 1], hint: "You need to own the stock before the ex-dividend date to get the dividend. Yahoo lists the date once the company has announced it."},
    total_above: {account: true, name: a => `Rises to ${accountMoney(a.target)}`, unit: OWN, range: AMOUNT, hint: "Everything in your account, cash included. Adding cash counts too."},
    total_below: {account: true, name: a => `Falls to ${accountMoney(a.target)}`, unit: OWN, range: AMOUNT, hint: "Everything in your account, cash included. Removing cash counts too."},
    account_day_drop: {account: true, name: a => `Falls ${a.target}% in one day`, unit: "%", first: 3, hint: "Compares your account with the previous close. Cash you add or remove doesn't count."},
    account_drawdown: {account: true, name: a => `Falls ${a.target}% below its high`, unit: "%", first: 10, hint: "Compares your account with its highest value since your first trade. Cash you add or remove doesn't count."},
    stock_weight: {account: true, name: a => `One stock is more than ${a.target}%`, unit: "%", first: 20, range: WHOLE, hint: "Goes off when your largest holding is more than this part of the account, cash included."},
    sector_weight: {account: true, name: a => `One sector is more than ${a.target}%`, unit: "%", first: 40, range: WHOLE, hint: "Goes off when your largest sector is more than this part of the account, cash included. What is inside funds isn't counted."},
    cash_below: {account: true, name: a => `Cash falls below ${accountMoney(a.target)}`, unit: OWN, range: AMOUNT, hint: "Goes off after a trade or an order leaves less cash than this."}
  };
  const weekdays = n => n === 1 ? "1 weekday" : `${n} weekdays`;
  const whose = a => a.symbol || a.name || "Your account";
  const crossing = (a, way) => {
    const [fast, slow] = a.option.split("/");
    return `${fast === "1" ? "Price" : `${fast}-day average`} crosses ${way} the ${slow}-day average`;
  };

  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const when = s => new Date(s * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  const stock = a => !a.symbol ? "Your account" : `<button class="link" data-open="${safe(a.symbol)}" title="Open this stock">${safe(a.symbol)}</button>`;
  let latest = 0;          // so an older, slower reply can't replace a newer one
  let known = null;        // the alerts that went off before the last reply, to notice new ones
  let newest = 0;          // when the newest one on the page went off

  function draw(r) {
    if (!$("alertRatio").options.length) $("alertRatio").innerHTML = r.ratios.map(name => `<option>${safe(name)}</option>`).join("");
    table($("alertsOn"), ["Stock", "Alert", "Now", ""], r.on.map(a => `<tr><td>${stock(a)}</td>
      <td>${safe(KINDS[a.kind].name(a))}${a.met ? `<div class="note">Already true, so this waits for the next time it happens</div>` : ""}${a.note ? `<div class="note">${safe(a.note)}</div>` : ""}</td>
      <td>${safe(a.reading)}</td>
      <td><button class="plain" data-delete="${a.id}" aria-label="Delete the ${safe(whose(a))} alert">Delete</button></td></tr>`),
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
      <td><button class="plain" data-on="${a.id}" aria-label="Turn the ${safe(whose(a))} alert on again">Turn on again</button>
      <button class="plain" data-delete="${a.id}" aria-label="Delete the ${safe(whose(a))} alert">Delete</button></td></tr>`));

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
        const note = new Notification(`${whose(a)} alert`, {body: a.message, tag: key(a)});    // the tag stops two open pages from both showing it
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
    const kind = $("alertKind").value, {unit, after, first, averages, ratio, hint, range, none, account} = KINDS[kind];
    $("alertSymbolBox").hidden = $("alertSymbol").disabled = !!account;
    $("alertAverages").hidden = !averages;
    $("alertRatio").hidden = !ratio;
    $("alertTargetBox").hidden = $("alertTarget").disabled = !!(averages || none);
    $("alertTargetBox").firstElementChild.textContent = unit === "%" ? "" : unit || "";
    $("alertTargetBox").lastElementChild.textContent = unit === "%" ? "%" : after || "";
    const [min, max, step] = range ? range : kind.startsWith("price") ? [0.01, 1000000, 0.01] : kind === "rsi_above" ? [50, 99, 1] : kind === "rsi_below" ? [1, 50, 1]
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
  const isOn = a => `Alert on: ${whose(a)}, ${KINDS[a.kind].name(a).replace(/^[RFCPNEO](?=[a-z])/, c => c.toLowerCase())}. Now: ${a.reading}.` +
    (a.met ? " That is already true, so it waits for the next time it happens." : "");

  $("alertForm").onsubmit = e => {
    e.preventDefault();
    const kind = $("alertKind").value, {averages, ratio, none, account} = KINDS[kind];
    work("Setting…", async () => {
      const a = await api("/api/alerts", {symbol: account ? "" : $("alertSymbol").value, kind, target: averages || none ? null : Number($("alertTarget").value),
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
