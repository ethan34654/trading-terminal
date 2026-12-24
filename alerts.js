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
      #alerts label[hidden]{display:none}
      #alertTarget{width:110px}
      #alertForm select{max-width:100%}
      #alertHint{margin:8px 0 0!important;min-height:20px}
      #alertMsg{min-height:20px;margin:4px 0 8px;color:var(--act)}
      #alerts td .plain{padding:4px 8px}
      #alerts .note{color:var(--dim);font-size:12px}
      #alertsOn :is(td,th):is(:nth-child(2),:nth-child(3)),#alertsDone :is(td,th):nth-child(2){text-align:left}
      #alertsDone .new td:first-child{box-shadow:inset 3px 0 var(--act)}
      #alertsDone td:nth-child(2){white-space:pre-line}
      #alertsDone td:nth-child(3){white-space:nowrap}
      #alertDoneBox .scroll{max-height:460px}
      @media (min-width:1240px){#alertLists:not(:has([hidden]#alertDoneBox)){display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px}#alertLists h3{margin-top:0}}
      @media (max-width:640px){#alertsOn :is(td,th):nth-child(2){display:none}#alertsDone td:nth-child(3){white-space:normal}}
      #alertState{margin-top:8px!important}
      #alertState.bad{color:var(--down)}
      #alertSets{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin:0 0 14px}
      #alertSets>div{display:flex;flex-direction:column;gap:6px;padding:10px 12px;background:var(--bg);border:1px solid var(--line);border-top:3px solid var(--group);border-radius:6px}
      #alertSets b{font-size:14px}
      #alertSets p{margin:0;flex:1;color:var(--dim);font-size:12px}
      #alertSets button{align-self:flex-start;padding:5px 10px}
      #alertSets .set{color:var(--up);font-size:12px;line-height:30px}
      #alerts .g-price{--group:#5a9fe0}#alerts .g-value{--group:#a98be8}#alerts .g-risk{--group:var(--down)}#alerts .g-dates{--group:var(--act)}#alerts .g-economy{--group:var(--up)}
      #alerts .tag{display:inline-block;padding:0 6px;border-left:3px solid var(--group);color:var(--dim);font-size:12px}
      #alerts .near{display:block;width:100%;min-width:90px;height:5px;margin-top:5px;background:var(--line);border-radius:3px;overflow:hidden}
      #alerts .near i{display:block;height:100%;background:var(--link)}
      #alerts .near.close i{background:var(--act)}#alerts .near.over i{background:var(--down)}
      #alertRepeatBox{display:flex;align-items:center;gap:6px;align-self:end;padding:8px 0}
      #alertBanner{margin-top:8px;color:var(--act)}
      #alertBanner[hidden]{display:none}
    </style>
    <h2>Smart alerts</h2>
    <p class="dim">Get told once when a stock or your account does what you are waiting for. An alert never trades. <strong>Alerts are only checked while the app is running</strong> and your computer is awake.</p>
    <div id="alertSets"></div>
    <form id="alertForm" class="row">
      <label id="alertSymbolBox">Company or ticker<input id="alertSymbol" data-for="north america" data-chart required></label>
      <label>What to watch for<select id="alertKind">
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
          <option value="value_discount">Price is below its estimated value by</option>
          <option value="value_premium">Price is above its estimated value by</option>
          <option value="value_change">Estimated value changes by</option>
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
        <optgroup label="Risk of your account">
          <option value="risk_above">Risk rises above</option>
          <option value="risk_share">One stock causes more of the risk than</option>
        </optgroup>
        <optgroup label="Economy">
          <option value="economy_soon">An announcement is near</option>
          <option value="economy_result">A result comes out</option>
        </optgroup>
      </select></label>
      <label>Averages<select id="alertAverages">
        <option value="1/20">Price and its 20-day average</option>
        <option value="20/50">20-day and 50-day averages</option>
        <option value="50/200" selected>50-day and 200-day averages</option>
      </select></label>
      <label>Ratio<select id="alertRatio"></select></label>
      <label>Estimate<select id="alertValue"></select></label>
      <label>Measure<select id="alertMeasure"></select></label>
      <label>Announcements<select id="alertTopic"></select></label>
      <label id="alertTargetBox"><span></span><input id="alertTarget" type="number" required></label>
      <label id="alertRepeatBox"><input type="checkbox" id="alertRepeat">Keep it on after it goes off</label>
      <button>Set alert</button>
    </form>
    <p id="alertHint" class="dim"></p>
    <div id="alertMsg" role="status"></div>
    <div id="alertLists"><div>
    <h3>On now</h3>
    <table id="alertsOn"></table>
    <p id="alertState" class="dim"></p></div>
    <div id="alertDoneBox" hidden>
      <div class="row"><h3 id="alertDoneTitle">Went off</h3><button type="button" class="plain" id="alertSeen">Mark all as seen</button></div>
      <div class="scroll" tabindex="0" role="region" aria-labelledby="alertDoneTitle"><table id="alertsDone"></table></div>
    </div></div>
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
  // list: the box with its choices, if it has one. repeat: stays on unless you say otherwise. falls: goes off when the number gets low enough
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
    value_discount: {name: a => `Price ${a.target}% below ${estimate(a)}`, unit: "%", first: 20, range: [1, 95, 1], list: "alertValue", hint: "Compares the latest price with an estimate of what a share is worth. The DCF uses its automatic numbers, not ones you typed. An estimate can be wrong for a long time."},
    value_premium: {name: a => `Price ${a.target}% above ${estimate(a)}`, unit: "%", first: 20, range: [1, 1000, 1], list: "alertValue", hint: "Compares the latest price with an estimate of what a share is worth. The DCF uses its automatic numbers, not ones you typed. An estimate can be wrong for a long time."},
    value_change: {name: a => `${upper(estimate(a))} changes by ${a.target}%`, unit: "%", first: 10, range: [1, 500, 1], list: "alertValue", repeat: true, hint: "Goes off when the estimate itself moves up or down by this much since you set the alert, or since it last went off."},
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
    total_below: {account: true, name: a => `Falls to ${accountMoney(a.target)}`, unit: OWN, range: AMOUNT, hint: "Everything in your account, cash included. Withdrawing cash counts too."},
    account_day_drop: {account: true, name: a => `Falls ${a.target}% in one day`, unit: "%", first: 3, hint: "Compares your account with the previous close. Cash you add or withdraw doesn't count."},
    account_drawdown: {account: true, name: a => `Falls ${a.target}% below its high`, unit: "%", first: 10, hint: "Compares your account with its highest value since your first trade. Cash you add or withdraw doesn't count."},
    stock_weight: {account: true, name: a => `One stock is more than ${a.target}%`, unit: "%", first: 20, range: WHOLE, hint: "Goes off when your largest holding is more than this part of the account, cash included."},
    sector_weight: {account: true, name: a => `One sector is more than ${a.target}%`, unit: "%", first: 40, range: WHOLE, hint: "Goes off when your largest sector is more than this part of the account, cash included. What is inside funds isn't counted."},
    cash_below: {account: true, name: a => `Cash falls below ${accountMoney(a.target)}`, unit: OWN, range: AMOUNT, hint: "Goes off after a trade or an order leaves less cash than this."},
    risk_above: {account: true, name: a => `${lists.alertMeasure[a.option] || "Risk"} rises above ${a.target}${a.option === "beta" ? "" : "%"}`, unit: "", list: "alertMeasure", repeat: true, range: [0.1, 500, 0.1],
      hint: "The same numbers as in Portfolio, for today's holdings on past prices, cash included. Worked out again about once an hour and after each trade."},
    risk_share: {account: true, name: a => `One stock causes more than ${a.target}% of the risk`, unit: "%", first: 40, range: [5, 100, 1], repeat: true, hint: "How much of the ups and downs of your stocks comes from one of them, as in Risk by holding. A stock that moves a lot can cause more risk than its part of your money."},
    economy_soon: {economy: true, name: a => `${lists.alertTopic[a.option] || "Announcement"}, within ${weekdays(a.target)}`, unit: "Within", after: "weekdays", first: 1, range: [1, 15, 1], list: "alertTopic", repeat: true, hint: "Goes off once for each announcement. Dates come from Yahoo, about three weeks ahead, and from the central banks."},
    economy_result: {economy: true, none: true, name: a => `${lists.alertTopic[a.option] || "Announcement"}, results`, list: "alertTopic", repeat: true, hint: "Tells you the result next to what was expected, usually within 15 minutes after Yahoo has it. If the app was off, you get results of the past week when you open it."}
  };
  const weekdays = n => n === 1 ? "1 weekday" : `${n} weekdays`;
  const lists = {alertValue: {}, alertMeasure: {}, alertTopic: {}};    // the choices, as the app names them: {box: {option: name}}
  const estimate = a => a.option === "dcf" ? "its DCF value" : "the analysts' target";
  const upper = text => text[0].toUpperCase() + text.slice(1);
  const FIRST = {var95: 3, var99: 5, shortfall95: 4, volatility: 25, beta: 1.2};    // what the number box starts with for each measure of risk
  const isEconomy = a => a.kind.startsWith("economy");
  const whose = a => a.symbol || (isEconomy(a) ? "Economy" : a.name || "Your account");
  const GROUPS = {price: "Price", value: "Valuation", risk: "Risk", dates: "Dates", economy: "Economy"};
  const groupOf = ({kind}) => isEconomy({kind}) ? "economy" : /^(value|ratio)/.test(kind) ? "value" : /^(risk|account|stock_|sector_)/.test(kind) ? "risk" : kind.endsWith("_soon") ? "dates" : "price";
  const FALLS = ["price_below", "rsi_below", "ratio_below", "total_below", "cash_below", "earnings_soon", "ex_dividend_soon"];
  // How near an alert is to going off, as a bar that is full when it does
  function near(a) {
    const {level} = a.start;
    if (level == null || !a.target) return "";
    const part = Math.max(0, Math.min(1, FALLS.includes(a.kind) ? level <= a.target ? 1 : a.target / level : level / a.target));
    return `<span class="near ${part >= 1 ? "over" : part >= .8 ? "close" : ""}" title="${Math.round(part * 100)}% of the number you set"><i style="width:${(part * 100).toFixed(1)}%"></i></span>`;
  }
  const SETS = {
    valuation: ["value", "Valuation changes", "The analysts' average target of a stock you own moves by 10%. Covers your 10 largest."],
    risk: ["risk", "Risk breaches", "Value at Risk above 3% in a day, one stock causing over 40% of the risk, or a fall of 10% from your high."],
    economy: ["economy", "Economic events", "Interest rates, inflation and jobs in the US and Canada: a weekday ahead, and again with the result."]
  };
  const crossing = (a, way) => {
    const [fast, slow] = a.option.split("/");
    return `${fast === "1" ? "Price" : `${fast}-day average`} crosses ${way} the ${slow}-day average`;
  };

  const stock = a => !a.symbol ? whose({...a, name: ""}) : `<button class="link" data-open="${safe(a.symbol)}" title="Open this stock">${safe(a.symbol)}</button>`;
  let latest = 0;          // so an older, slower reply can't replace a newer one
  let known = null;        // the alerts that went off before the last reply, to notice new ones
  let newest = 0;          // when the newest one on the page went off

  function draw(r) {
    if (!$("alertRatio").options.length) $("alertRatio").innerHTML = r.ratios.map(name => `<option>${safe(name)}</option>`).join("");
    for (const [box, choices] of [["alertValue", r.values], ["alertMeasure", r.measures], ["alertTopic", r.announcements]]) {
      if ($(box).options.length) continue;
      lists[box] = choices;
      $(box).innerHTML = Object.entries(choices).map(([key, name]) => `<option value="${key}">${safe(name)}</option>`).join("");
      showFirst();
    }
    const sets = Object.entries(SETS).map(([key, [group, name, about]]) => `<div class="g-${group}"><b>${name}</b><p>${about}</p>${r.sets[key]
      ? `<span class="set">✓ ${r.sets[key]} on</span>` : `<button type="button" class="plain" data-set="${key}">Turn on</button>`}</div>`).join("");
    if ($("alertSets").drawn !== sets) $("alertSets").innerHTML = $("alertSets").drawn = sets;    // so a button keeps the focus
    const order = Object.keys(GROUPS), on = r.on.toSorted((a, b) => order.indexOf(groupOf(a)) - order.indexOf(groupOf(b)));
    table($("alertsOn"), ["Stock", "Type", "Alert", "Now", ""], on.map(a => `<tr><td>${stock(a)}</td>
      <td><span class="tag g-${groupOf(a)}">${GROUPS[groupOf(a)]}</span></td><td>${safe(KINDS[a.kind].name(a))}${a.met ? `<div class="note">Already true, so this waits for the next time it happens</div>` : ""}${a.note ? `<div class="note">${safe(a.note)}</div>` : ""}</td>
      <td>${safe(a.reading)}${near(a)}</td>
      <td><button class="plain" data-delete="${a.id}" aria-label="Delete the ${safe(whose(a))} alert">Delete</button></td></tr>`),
      "No alerts are on.");

    let state = "";
    if (r.on.length) {
      if (r.problem) state = r.problem;
      else if (!r.open) state = `The market is closed. When it's open, alerts are checked about every 2 minutes.${r.on.some(isEconomy) ? " Economic announcements are checked at any hour." : ""}`;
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
      <td>${r.on.some(b => ["symbol", "kind", "option", "target"].every(k => a[k] === b[k])) ? `<span class="note">Still on</span>` : `<button class="plain" data-on="${a.id}" aria-label="Turn the ${safe(whose(a))} alert on again">Turn on again</button>`}
      <button class="plain" data-delete="${a.id}" aria-label="Delete the ${safe(whose(a))} alert">Delete</button></td></tr>`));

    const unseen = r.done.filter(a => !a.seen);
    const other = r.elsewhere[0];    // the newest one from another portfolio, if there is none from this one
    banner.hidden = !r.unseen && !other;
    const text = !r.unseen && other ? `Alert in ${other.name}: ${other.message} ` : !r.unseen ? "" : r.unseen === 1 ? `Alert: ${unseen[0].message} ` : `${r.unseen} alerts went off. The newest: ${unseen[0].message} `;
    if (banner.dataset.text !== text) {    // rewriting it would make a screen reader say it again
      banner.dataset.text = text;
      banner.innerHTML = text && `${safe(text)}<button class="link">${r.unseen ? `See ${r.unseen === 1 ? "it" : "them"}` : `Open ${safe(other.name)}`}</button>`;
      banner.dataset.portfolio = r.unseen || !other ? "" : other.portfolio;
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
    bringUp($("alertDoneBox"), {behavior: "smooth", block: "center"});
  }
  banner.onclick = e => { if (e.target.tagName === "BUTTON") see(Number(banner.dataset.portfolio)); };

  function showKind() {
    const kind = $("alertKind").value, {unit, after, first, averages, ratio, hint, range, none, account, economy, list, repeat} = KINDS[kind];
    $("alertSymbolBox").hidden = $("alertSymbol").disabled = !!(account || economy);
    for (const box in lists) $(box).parentElement.hidden = box !== list;
    $("alertRepeat").checked = !!repeat;
    $("alertAverages").parentElement.hidden = !averages;
    $("alertRatio").parentElement.hidden = !ratio;
    $("alertTargetBox").hidden = $("alertTarget").disabled = !!(averages || none);
    $("alertTargetBox").firstElementChild.textContent = unit === "%" ? "Percent" : after ? `${unit}, ${after}` : unit || "Value";
    const [min, max, step] = range ? range : kind.startsWith("price") ? [0.01, 1000000, 0.01] : kind === "rsi_above" ? [50, 99, 1] : kind === "rsi_below" ? [1, 50, 1]
      : ratio ? [0.01, 10000, "any"] : [0.5, 99, 0.5];
    Object.assign($("alertTarget"), {min, max, step, value: first ?? ""});
    $("alertHint").textContent = hint;
    showFirst();
  }
  function showFirst() {
    if ($("alertKind").value !== "risk_above") return;
    const measure = $("alertMeasure").value;
    $("alertTarget").value = FIRST[measure] ?? "";
    $("alertTargetBox").firstElementChild.textContent = measure === "beta" ? "Beta" : "Percent";
  }
  $("alertMeasure").onchange = showFirst;
  $("alertKind").onchange = showKind;
  showKind();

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
  const isOn = a => `Alert on: ${whose(a)}, ${KINDS[a.kind].name(a).replace(/^[RFCPNEOVT](?=[a-z])/, c => c.toLowerCase())}. Now: ${a.reading}.` +
    (a.met ? " That is already true, so it waits for the next time it happens." : "");

  $("alertForm").onsubmit = e => {
    e.preventDefault();
    const kind = $("alertKind").value, {averages, ratio, none, account, economy, list} = KINDS[kind];
    work("Setting…", async () => {
      const a = await api("/api/alerts", {symbol: account || economy ? "" : $("alertSymbol").value.trim() || current, kind, target: averages || none ? null : Number($("alertTarget").value),
        option: averages ? $("alertAverages").value : ratio ? $("alertRatio").value : list ? $(list).value : null, repeat: $("alertRepeat").checked});
      $("alertSymbol").value = "";
      showKind();
      return isOn(a);
    });
  };

  section.addEventListener("click", e => {
    const {open, on, delete: remove, set} = e.target.dataset;
    if (set) work("Setting these takes a few seconds…", async () => {
      const {made, skipped} = await api("/api/alerts/set", {name: set});
      return [`${made} ${made === 1 ? "alert is" : "alerts are"} on now, and ${made === 1 ? "it stays" : "they stay"} on after going off.`, skipped.length && `Left out: ${skipped.join(". ")}.`].filter(Boolean).join(" ");
    });
    if (open) openChart(open);
    if (on) work("Turning on…", async () => isOn(await api(`/api/alerts/${on}/on`, {})));
    if (remove) work("Deleting…", async () => {
      await api(`/api/alerts/${remove}`, null, "DELETE");
      return "Alert deleted";
    });
  });
  // For buttons elsewhere on the page: opens the form with these filled in, and the person sets the alert
  window.prepareAlert = ({kind, symbol = "", option}) => {
    goToTab("trade");
    $("alertKind").value = kind;
    showKind();
    $("alertSymbol").value = symbol;
    if (option) $(KINDS[kind].list).value = option;
    showFirst();
    bringUp($("alertForm"), {behavior: "smooth", block: "center"});
    $("alertForm").querySelector("button:not([type])").focus({preventScroll: true});
  };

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
