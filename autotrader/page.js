// The AutoTrader tab: strategies that trade by themselves in a paper account of their own.
// Uses $, api, table, money, pie, tone, fixed, stockCell, openChart, newChart, bringUp, watched and clock from index.html, and remover from elements.js.
(() => {
  const POLL_MS = 10 * 1000, FAR_MS = 60 * 1000;    // only asks the app, not Yahoo. Less often while another tab is open
  const ACCOUNT = "#c98500", SP500 = "#3987e5", WALK = "#00a888", STOCKS = "#8ea3b5";
  const panel = $("panel-autotrader"), tab = $("tab-autotrader");
  panel.innerHTML = `
    <style>
      #panel-autotrader .dim,#panel-autotrader section>p:not(.note){color:var(--dim)}
      #panel-autotrader [hidden]{display:none}
      #atState{display:flex;flex-wrap:wrap;gap:12px 20px;align-items:center;margin:4px 0 12px;padding:12px 14px;background:var(--bg);border:1px solid var(--line);border-left:4px solid var(--dim);border-radius:6px}
      #atState[data-state=running]{border-left-color:var(--up)}#atState[data-state=paused]{border-left-color:var(--act)}
      #atState>div:first-child{flex:1 1 320px}
      #atState b{display:block;font-size:20px;font-weight:600}
      #atState[data-state=running] b{color:var(--up)}#atState[data-state=paused] b{color:var(--act)}
      #atState .bad{color:var(--down)}
      .atMsg{min-height:20px;margin:8px 0;color:var(--act)}
      .atStats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}@media (max-width:640px){.atStats{grid-template-columns:repeat(2,minmax(0,1fr))}}
      .atChart{height:260px;margin:12px 0 6px}
      .atKey{display:flex;flex-wrap:wrap;gap:4px 20px;margin-top:12px;color:var(--dim)}
      .atKey i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
      .atRead{min-height:20px;color:var(--dim)}
      .atFeed{list-style:none;margin:0;padding:0}
      .atFeed li{display:grid;grid-template-columns:118px minmax(0,1fr);gap:4px 12px;padding:7px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
      .atFeed li:last-child{border:0}
      .atFeed time{color:var(--dim)}
      .atFeed .fill b.up,.atFeed .fill b.down{font-weight:600}
      @media (max-width:640px){.atFeed li{grid-template-columns:1fr}}
      .atWide{overflow-x:auto}.atWide table,#atTrades{min-width:760px}
      #panel-autotrader td small{display:block;color:var(--dim);font-size:12px}
      #atRows td:last-child{white-space:nowrap}
      #atRows td:last-child .row{justify-content:flex-end;flex-wrap:nowrap}
      .atPill{display:inline-block;padding:1px 9px;border:1px solid var(--edge);border-radius:10px;font-size:12px;color:var(--dim)}
      .atPill.on{border-color:var(--up);color:var(--up)}
      #atEditor,#atTest{margin-top:16px;padding:14px;border:1px solid var(--edge);border-radius:6px}
      #atEditor h3,#atTest h3{margin-top:0}
      #atEditor input[type=number],#atLimits input[type=number]{width:120px}
      #atEditor .wide{flex:1 1 100%}#atEditor .wide input{width:100%}
      #atEditor label small{max-width:220px;font-size:12px}
      #atBar{height:4px;background:var(--line);margin:8px 0}#atBar i{display:block;height:100%;width:0;background:var(--act)}
      .atUse{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:14px 24px;margin:12px 0 20px}
      .atUse>div>div{display:flex;justify-content:space-between;gap:12px}.atUse span+span{flex:none;color:var(--dim)}
      .atUse i{display:block;height:6px;margin-top:5px;border-radius:3px;background:linear-gradient(90deg,var(--c,var(--fill)) var(--part),var(--line) var(--part))}
      #atLimits fieldset{border:0;padding:0;margin:0 0 16px;min-width:0}
      #atLimits legend{padding:0 0 6px;font-weight:600}
      #atLimits .row{gap:12px 16px;align-items:end}#atLimits label.row{min-height:36px;gap:8px;align-items:center}
      #atStop{background:var(--down);color:var(--bg)}
      #tab-autotrader[data-state=running]::after{content:"";display:inline-block;width:8px;height:8px;margin:0 0 1px 6px;border-radius:50%;background:var(--up)}
      #atTrades td:not(:nth-child(n+6)){white-space:nowrap}#atTrades :is(td,th):is(:nth-child(2),:nth-child(6)){text-align:left;padding-left:20px}
      #atCurveNote{color:var(--dim)}
      .atOver label{display:grid;gap:4px;color:var(--dim)}.atOver input{color:var(--text)}
    </style>
    <section id="atOverview"><h2>AutoTrader</h2>
      <p>Strategies that buy and sell by themselves, with paper money in an account of their own. Your other portfolios are never touched. No real trades are placed.</p>
      <div id="atMsg" class="atMsg" role="status">Loading…</div>
      <form id="atBegin" class="row" hidden>
        <label>Starting cash, US dollars<input name="start" type="number" min="100" max="1000000000" step="0.01" required></label>
        <label class="row"><input name="starters" type="checkbox" checked> Add four strategies to start with</label>
        <button>Create the account</button>
      </form>
      <div id="atBody" hidden>
        <div id="atState"><div><b></b><span></span></div><div class="row"><button type="button" data-to="running"></button><button type="button" class="plain" data-to="paused">Pause</button><button type="button" class="plain" data-to="stopped">Stop</button></div></div>
        <div class="warn"><b>It only trades while this app is open</b> and the computer is awake. You can close the browser page, but not the app's window. After a restart it stays off until you press Resume.</div>
        <div id="atStats" class="facts atStats"></div>
        <form id="atCash" class="row" style="margin-top:12px"><label>Amount in USD<input name="amount" type="number" min="0.01" max="1000000000" step="0.01" required placeholder="e.g. 5000"></label><button class="plain" value="add">Add cash</button><button class="plain" value="remove">Withdraw cash</button></form>
        <div id="atCashMsg" class="atMsg" role="status"></div>
        <h3>Progress</h3>
        <p class="dim" style="margin-top:0">What it has gained or lost in dollars. Cash you add or withdraw doesn't count.</p>
        <div id="atSpans" class="picks" role="group" aria-label="Which days to show"><button type="button" data-span="today">Latest day</button><button type="button" data-span="all">Since the start</button></div>
        <div id="atCurve" hidden>
          <div class="atKey"><span><i style="background:${ACCOUNT}"></i>AutoTrader</span><span><i style="background:${SP500}"></i>Same money in the S&amp;P 500</span></div>
          <div class="atChart"></div><div class="atRead"></div>
        </div>
        <p id="atCurveNote" role="status">Loading…</p>
        <div class="atWide"><table id="atBench"></table></div>
        <h3>Where its money is</h3>
        <div id="atPie" class="pie"></div>
        <h3>Recent activity</h3>
        <ul id="atFeed" class="atFeed"></ul>
      </div>
      <p class="note"><b>Pause</b> stops new trades at once and keeps everything as it is. <b>Stop</b> also cancels orders that haven't filled. Neither sells anything, and while it is off, stop-losses don't work either.</p>
      <p class="note">It trades without asking you, within the limits under Risk and settings. Every half minute of market hours it looks at new prices. Signals use the closing prices of finished days, and stop-losses use the newest price.</p>
      <p class="note">An order fills at the opening price of the first full minute after it, plus half the spread, slippage and a commission. Prices come from Yahoo and can be delayed. If they are missing or more than 20 minutes old, it doesn't trade until they are back.</p>
      <p class="note">Cash you add isn't a gain, and cash you withdraw isn't a loss, so neither counts in the returns or the daily loss limit. The S&amp;P 500 line gets or loses the same amount at the same time. On that day, percentages count the cash as if it had been there all day.</p>
      <p class="note">You can withdraw cash that isn't invested or set aside for a waiting order. To take out more, sell something first.</p>
      <p class="note">Only stocks that trade in US dollars. It buys whole shares with cash it has, so it can't borrow or bet on falling prices.</p>
    </section>
    <section id="atStrategies" hidden><h2>Strategies</h2>
      <p>Each one follows its own rules on its own list of stocks. Return is what it added to the whole account.</p>
      <div class="atWide"><table id="atRows"></table></div>
      <div class="row" style="margin-top:12px"><button type="button" id="atAdd" class="plain">Add a strategy</button></div>
      <div id="atRowsMsg" class="atMsg" role="status"></div>
      <div><form id="atEditor" class="row" hidden></form><div id="atTest" hidden></div></div>
      <p class="note">One stock belongs to one strategy at a time. If two want the same one, the first gets it. A paused strategy does nothing at all: it doesn't buy, sell or use its stop-loss.</p>
      <p class="note"><b>Test on past prices</b> shows what a strategy would have done over the past years, with the same limits and costs. That is not what the AutoTrader has earned.</p>
    </section>
    <section id="atPositions" hidden><h2>Positions</h2>
      <div class="atWide"><table id="atHeld"></table></div>
      <div id="atHeldMsg" class="atMsg" role="status"></div>
      <p class="note">Sell places an order that fills within a few minutes while the market is open, also when the AutoTrader is paused or stopped. While the market is closed it waits for the next opening, as long as the app stays open.</p>
    </section>
    <section id="atHistory" hidden><h2>Trade history</h2>
      <div id="atTabs" class="picks" role="group" aria-label="What to show" style="margin-bottom:8px">
        <button type="button" data-list="trades">Trades</button><button type="button" data-list="activity">Activity</button><button type="button" data-list="everything">Every decision</button>
      </div>
      <div class="scroll" style="max-height:480px" tabindex="0" role="region" aria-label="Trade history"><table id="atTrades"></table><ul id="atLog" class="atFeed" hidden></ul></div>
      <div class="row" style="margin-top:8px"><button type="button" id="atMore" class="plain" hidden>Show older</button></div>
      <p class="note">Every decision also lists the signals, and why nothing was done with a stock on a day.</p>
    </section>
    <section id="atRisk" hidden><h2>Risk and settings</h2>
      <p>Every trade has to pass all of these limits, whatever a strategy wants. Percentages are of the AutoTrader's account.</p>
      <div id="atUse" class="atUse"></div>
      <form id="atLimits"></form>
      <div id="atLimitsMsg" class="atMsg" role="status"></div>
      <h3>Emergency stop</h3>
      <p class="dim">Switches the AutoTrader off and cancels every waiting order. It sells nothing.</p>
      <button type="button" id="atStop">Stop everything</button>
      <h3>Start over</h3>
      <p class="dim">Empties this account and gives it new cash. Strategies and limits stay, and the app first saves a copy of everything next to trades.db.</p>
      <div class="row atOver" style="align-items:end"><label>New starting cash, US dollars<input id="atNewCash" type="number" min="100" max="1000000000" step="0.01"></label></div>
      <div id="atOverMsg" class="atMsg" role="status"></div>
      <p class="note">The daily limits, on trades and on losses, only hold back buying. Selling always stays possible, so that a stop-loss can do its work. The daily loss counts from the last close.</p>
      <p class="note">After the daily loss limit nothing is bought until the next trading day, even if you press Resume.</p>
      <p class="note">A stop-loss sells at the next price after the stock fell below it. After a bad night that can be far below. For a sudden move of more than 20%, it waits for the first hour of the day in case it is a stock split.</p>
    </section>`;

  const safe = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  // A text from the log or a reason, which have days like 2026-12-01
  const prose = text => safe(text).replace(/\d{4}-\d\d-\d\d/g, day).replace(/(^|\s)-(?=\d)/g, "$1−");
  const sentence = text => prose(text && text[0].toUpperCase() + text.slice(1));
  const pct = (n, digits = 1) => n == null ? "n/a" : `${fixed((Math.abs(n) < 5 * 10 ** -(digits + 3) ? 0 : n) * 100, digits)}%`;
  const change = (n, digits = 2) => n == null ? "n/a" : `<span class="${tone(Number((n * 100).toFixed(digits)))}">${Number((n * 100).toFixed(digits)) > 0 ? "+" : ""}${pct(n, digits)}</span>`;
  const gain = n => n == null ? "" : `<span class="${tone(Math.round(n * 100))}">${n >= 0.005 ? "+" : ""}${money(Math.abs(n) < 0.005 ? 0 : n)}</span>`;
  const when = s => new Date(s * 1000).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const sections = ["atStrategies", "atPositions", "atHistory", "atRisk"];
  let now = null, account = null, editing = null, testing = null, seen = null, list = "trades", older = [];
  const isOpen = () => panel.classList.contains("open") && !document.hidden;

  // ---------------------------------------------------------------- the state
  const STATES = {running: "Running", paused: "Paused", stopped: "Stopped"};
  function drawState() {
    const box = $("atState"), {state, note, engine} = now;
    box.dataset.state = tab.dataset.state = state;
    tab.title = state === "running" ? "The AutoTrader is running" : "";
    box.querySelector("b").textContent = STATES[state];
    const says = state === "running" ? engine.text || "Looking at the market…" : state === "paused" ? `${note}. Nothing is traded until you press Resume.` : "Nothing is traded until you press Start.";
    box.querySelector("span").textContent = says;
    box.querySelector("span").className = state === "running" && engine.kind === "problem" ? "bad" : "dim";
    const [go, pause, stop] = box.querySelectorAll("button");
    go.textContent = state === "stopped" ? "Start" : "Resume";
    go.hidden = state === "running";
    pause.hidden = state !== "running";
    stop.hidden = state === "stopped";
  }
  const feedRow = r => {
    const [, first, rest] = r.kind === "fill" ? /^(BUY|SELL)([^]*)$/.exec(r.text) || [, "", r.text] : [, "", r.text];
    return `<li class="${r.kind}"><time>${when(r.at)}</time><span>${first ? `<b class="${first === "BUY" ? "up" : "down"}">${first}</b>` : ""}${prose(rest)}${r.strategy ? ` <span class="dim">${safe(r.strategy)}</span>` : ""}</span></li>`;
  };

  async function change_(url, body, method, message = $("atMsg")) {
    message.textContent = "";
    try {
      const r = await api(url, body, method);
      await update();
      return r ?? true;
    } catch (e) {
      message.textContent = e.message;
    }
  }
  const switchTo = async state => {
    if (await change_("/api/autotrader/state", {state})) loadHistory();
  };
  $("atState").onclick = e => { if (e.target.dataset.to) switchTo(e.target.dataset.to); };
  $("atStop").onclick = () => switchTo("stopped");
  $("atBegin").onsubmit = async e => {
    e.preventDefault();
    const {start, starters} = $("atBegin");
    if (await change_("/api/autotrader", {start: Number(start.value), starters: starters.checked})) loadAll();
  };

  $("atCash").onsubmit = async e => {
    e.preventDefault();
    const form = e.target, buttons = form.querySelectorAll("button"), kind = e.submitter?.value || "add";
    buttons.forEach(b => b.disabled = true);
    const r = await change_("/api/autotrader/cash", {kind, amount: Number(form.amount.value)}, "POST", $("atCashMsg"));
    buttons.forEach(b => b.disabled = false);
    if (!r) return;
    form.reset();
    $("atCashMsg").textContent = `${kind === "add" ? "Added" : "Withdrew"} ${money(Math.abs(r.amount))}.`;
  };

  // ---------------------------------------------------------------- what it is worth
  function drawAccount() {
    const a = account, today = a.today && a.today.date === new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"}) ? a.today : null;
    $("atStats").innerHTML = [
      ["Account value", money(a.total), `Started with ${money(a.start)}${a.added ? `, you added ${money(a.added)}` : ""}${a.withdrawn ? `, you withdrew ${money(a.withdrawn)}` : ""}`],
      ["Total return", change(a.return), gain(a.profit) || money(0)],
      ["Today", today ? change((today.percent || 0) / 100) : pct(0, 2), today ? gain(today.amount) : "No price moves yet today"],
      ["Cash", money(a.cash), `${pct(a.total ? a.cash / a.total : 0, 0)} of the account`],
      ["Open positions", a.positions.length, `${now.strategies.filter(s => s.status === "active").length} active strategies`],
      ["Trades", a.trades, `${money(a.costs)} in trading costs`]
    ].map(([name, value, about]) => `<div>${name}<b>${value}</b>${about}</div>`).join("");

    table($("atHeld"), ["Stock", "Past month", "Shares", "Avg cost", "Price", "Value", "Unrealized", "Stop-loss / take-profit", "Strategy", ""], a.positions.map(p => `<tr>${stockCell(p.symbol)}
      <td>${monthLine(p.symbol)}</td><td>${p.qty}</td><td>${money(p.avg)}</td><td>${money(p.price)}</td><td>${money(p.value)}<small>${pct(p.weight)} of the account</small></td>
      <td>${gain(p.pnl)}<small>${pct(p.price / p.avg - 1)}</small></td><td>${p.stop ? money(p.stop) : "off"} / ${p.profit ? money(p.profit) : "off"}${p.paused ? "<small>Not guarded while its strategy is paused</small>" : ""}</td>
      <td title="${prose(p.reason && `Bought because ${p.reason}`)}">${safe(p.strategy)}${p.since ? `<small>since ${when(p.since)}</small>` : ""}</td>
      <td>${now.waiting.some(o => o.symbol === p.symbol) ? '<span class="dim">Order waiting</span>' : `<button type="button" class="plain" data-sell="${p.symbol}" aria-label="Sell all ${p.symbol}">Sell</button>`}</td></tr>`), "The AutoTrader owns no stocks right now.");
    pie($("atPie"), [...a.positions, {name: "Cash", value: a.cash, color: "#8ea3b5"}], "The AutoTrader's money by stock", money);
    drawRows();
    drawUse();
  }
  $("atHeld").onclick = async e => {
    const {show, sell} = e.target.dataset;
    if (show) openChart(show);
    if (sell && await change_(`/api/autotrader/positions/${sell}/sell`, {}, "POST", $("atHeldMsg"))) {
      $("atHeldMsg").textContent = `Selling all ${sell}. The order waits for the next minute of market hours.`;
      drawAccount();
    }
  };

  // ---------------------------------------------------------------- the curve
  const chartOf = (box, colors) => {
    const chart = newChart(box, {autoSize: true, handleScroll: false, handleScale: false, layout: {background: {color: "#162433"}, textColor: "#8ea3b5"},
      grid: {vertLines: {visible: false}, horzLines: {color: "#223446"}}, localization: {priceFormatter: n => money(n).replace(/\.\d\d$/, "")}});
    const lines = colors.map(color => chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, priceFormat: {type: "price", precision: 0, minMove: 1}}));
    chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
    return {chart, lines};
  };
  const DAYS_ENOUGH = 5;    // trading days before the chart opens on all of them instead of on the latest one
  const plus = n => `${n >= 0.005 ? "+" : ""}${money(Math.abs(n) < 0.005 ? 0 : n)}`;
  const minute = t => new Date(t * 1000).toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"});
  let curve = null, points = [], span = null, curveAsked = 0, curveShown = 0, history = null, latestDay = null;
  // Both choices are loaded already, so switching asks for nothing and works at any speed
  $("atSpans").onclick = e => { if (e.target.dataset.span) { span = e.target.dataset.span; showCurve(); } };
  function drawLine(found, chosen) {
    points = found;
    $("atCurve").hidden = !points.length;
    if (!points.length) return;
    const read = $("atCurve").querySelector(".atRead"), hint = "Point at the chart to see a value.";
    if (!curve) {
      curve = chartOf($("atCurve").querySelector(".atChart"), [SP500, ACCOUNT]);
      curve.chart.applyOptions({localization: {priceFormatter: n => plus(Math.round(n)).replace(/\.\d\d$/, ""), timeFormatter: t => typeof t === "number" ? when(t) : day(t)}});
      curve.lines[1].createPriceLine({price: 0, color: "#8ea3b5", lineWidth: 1, lineStyle: 2, axisLabelVisible: false});
      curve.chart.subscribeCrosshairMove(e => {
        const p = points.find(p => p.time === e.time);
        read.textContent = p ? `${typeof p.time === "number" ? when(p.time) : day(p.time)}: AutoTrader ${plus(p.account - p.put_in)}, worth ${money(p.account)}. S&P 500 ${plus(p.sp500 - p.put_in)}, worth ${money(p.sp500)}` : hint;
      });
    }
    curve.lines.forEach(line => line.setData([]));    // minutes and days can't be in one chart
    // Minutes are seconds since 1970, which the chart would write in UTC. It writes days by itself (null)
    curve.chart.timeScale().applyOptions({timeVisible: chosen === "today", secondsVisible: false, tickMarkFormatter: t => typeof t === "number" ? minute(t) : null});
    curve.lines[0].setData(points.map(p => ({time: p.time, value: p.sp500 - p.put_in})));
    curve.lines[1].setData(points.map(p => ({time: p.time, value: p.account - p.put_in})));
    curve.chart.timeScale().fitContent();
    read.textContent = hint;
  }
  async function drawCurve() {
    const id = ++curveAsked, problems = [];
    const ask = url => api(url).catch(e => { problems.push(e.message); return null; });
    const [r, today] = await Promise.all([ask("/api/autotrader/performance"), ask("/api/autotrader/today")]);
    if (id < curveShown) return;    // a newer answer is on the page already
    curveShown = id;
    history = r || history;         // after a failed download the last figures stay
    latestDay = today || latestDay;
    showCurve(problems);
  }
  function showCurve(problems = []) {
    const r = history, today = latestDay;
    const days = r && r.points.length > 1 ? r.points : [];
    let chosen = span || (days.length > DAYS_ENOUGH ? "all" : "today");
    if (chosen === "all" && !days.length) chosen = "today";
    $("atSpans").querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.dataset.span === chosen));
    $("atSpans").querySelector("[data-span=all]").disabled = !days.length;
    drawLine(chosen === "all" ? days : today?.points || [], chosen);
    const empty = !today || points.length ? "" : today.missing.length ? `Yahoo isn't sending the day's prices of ${today.missing.join(", ")} right now. ` : "The line starts when the market opens. ";
    const about = chosen === "all" || !points.length ? "" : `${day(today.day)}, minute by minute. `;
    const trouble = problems.length ? `Couldn't load all of its history: ${problems[0]}. ` : "";
    if (!days.length) {
      $("atCurveNote").textContent = trouble + empty + about + "The comparison with the market starts with its first trade.";
      $("atBench").innerHTML = "";
      return;
    }
    const names = {account: "AutoTrader", SPY: "SPY, 500 large US companies", QQQ: "QQQ, 100 large Nasdaq companies"};
    const ratio = n => n == null ? "n/a" : fixed(n, 2);
    const rows = Object.entries(r.rows).map(([key, x]) => `<tr><td>${names[key]}</td><td>${change(x.return)}</td><td>${pct(x.worst_drop)}</td><td>${pct(x.volatility)}</td><td>${ratio(x.sharpe)}</td><td>${ratio(x.beta)}</td></tr>`);
    if (r.own) rows.push(`<tr><td>${safe(r.own.name)}, your own trades</td><td>${change(r.own.return)}</td><td colspan="4" class="dim">${r.own.from > days[0].time ? `since ${day(r.own.from)}` : ""}</td></tr>`);
    table($("atBench"), [`Since ${day(days[0].time)}`, "Return", "Biggest drop", "Volatility", "Sharpe ratio", "Beta"], rows);
    $("atCurveNote").textContent = trouble + empty + about + `These are its real paper results, dividends included. ` + (r.days < 20 ? `Only ${r.days} trading day${r.days === 1 ? "" : "s"} so far, far too few to judge it by. ` : "") +
      (r.days < r.min_days ? `Volatility and the ratios appear after ${r.min_days} trading days.` : "");
  }

  // ---------------------------------------------------------------- strategies
  const kindOf = key => now.kinds.find(k => k.key === key);
  const shown = (f, value) => f.options ? (f.options.find(([v]) => String(v) === String(value)) || [, value])[1] : value;
  const inWords = (f, value) => { const [, name, unit] = /^(.*?)(?:, (days|%))?$/.exec(f.label); return `${name} ${f.options && isNaN(value) && f.name !== "model" ? shown(f, value).toLowerCase() : shown(f, value)}${unit ? unit === "%" ? "%" : " days" : ""}`; };
  const settingsOf = s => kindOf(s.kind).fields.map(f => inWords(f, s.settings[f.name])).map((text, i) => i && !text.startsWith("RSI") ? text[0].toLowerCase() + text.slice(1) : text).join(", ");
  function drawRows() {
    const results = Object.fromEntries((account?.strategies || []).map(r => [r.id, r]));
    const figures = r => !r ? "<td></td><td></td><td></td>" : `<td>${change(r.return)}<small>${gain(r.profit) || money(0)}</small></td><td>${r.positions}</td>
      <td>${r.closed || "None"}<small>${r.closed ? `${pct(r.wins / r.closed, 0)} won, ${money(r.realized / r.closed)} on average` : ""}</small></td>`;
    table($("atRows"), ["Strategy", "Status", "Return", "Open", "Finished trades", ""], [...now.strategies.map(s => `<tr>
      <td><b>${safe(s.name)}</b><small>${safe(settingsOf(s))}</small><small>${s.symbols.join(", ")}. ${s.size}% of the account per stock</small></td>
      <td><span class="atPill ${s.status === "active" ? "on" : ""}">${s.status === "active" ? "Active" : "Paused"}</span></td>${figures(results[s.id])}
      <td><div class="row"><button type="button" class="plain" data-switch="${s.id}">${s.status === "active" ? "Pause" : "Switch on"}</button><button type="button" class="plain" data-edit="${s.id}">Edit</button><button type="button" class="plain" data-test="${s.id}">Test on past prices</button></div></td></tr>`),
      ...(account?.strategies || []).filter(r => r.deleted).map(r => `<tr class="dim"><td>${safe(r.name)}<small>Deleted</small></td><td></td>${figures(r)}<td></td></tr>`)], "No strategies yet. Add one below.");
    $("atAdd").disabled = now.strategies.length >= now.most_strategies;
  }
  $("atRows").onclick = async e => {
    const {switch: number, edit, test} = e.target.dataset, find = id => now.strategies.find(s => s.id === Number(id));
    if (number) await change_(`/api/autotrader/strategies/${number}/status`, {status: find(number).status === "active" ? "paused" : "active"}, "POST", $("atRowsMsg"));
    if (edit) openEditor(find(edit));
    if (test) openTest(find(test));
  };

  function openEditor(s) {
    editing = s || {kind: "average", name: "", settings: {}, symbols: [], size: 10, stop_loss: 0, take_profit: 0};
    $("atTest").hidden = true;
    drawEditor();
    $("atEditor").hidden = false;
    bringUp($("atEditor"), {block: "nearest"});
  }
  const input = f => f.options ? `<select name="${f.name}">${f.options.map(([v, name]) => `<option value="${safe(v)}" ${String(v) === String(f.value) ? "selected" : ""}>${safe(name)}</option>`).join("")}</select>`
    : `<input name="${f.name}" type="number" min="${f.min}" max="${f.max}" step="${f.step}" value="${f.value}" required>`;
  function drawEditor() {
    const s = editing, kind = kindOf(s.kind);
    $("atEditor").innerHTML = `<h3 class="wide">${s.id ? `Edit ${safe(s.name)}` : "New strategy"}</h3>
      ${s.id ? "" : `<label>Kind<select name="kind">${now.kinds.map(k => `<option value="${k.key}" ${k.key === s.kind ? "selected" : ""}>${safe(k.name)}</option>`).join("")}</select></label>`}
      <label>Name<input name="name" maxlength="40" value="${safe(s.name)}" placeholder="${safe(kind.name)}"></label>
      <p class="wide dim" style="margin:0">${safe(kind.about)}</p>${kind.warning ? `<div class="wide warn" style="margin:0">${safe(kind.warning)}</div>` : ""}
      <label class="wide">Stocks it may trade, up to ${now.most_stocks} tickers with commas in between<input name="symbols" value="${s.symbols.join(", ")}" placeholder="e.g. AAPL, MSFT, JPM" required></label>
      ${kind.fields.map(f => `<label title="${safe(f.hint)}">${safe(f.label)}${input({...f, value: s.settings[f.name] ?? f.value})}</label>`).join("")}
      <label>In each stock, % of the account<input name="size" type="number" min="0.5" max="100" step="0.5" value="${s.size}" required></label>
      <label>Own stop-loss, %<input name="stop_loss" type="number" min="0" max="90" step="0.5" value="${s.stop_loss || ""}" placeholder="${now.limits.stop_loss || "off"}"></label>
      <label>Own take-profit, %<input name="take_profit" type="number" min="0" max="1000" step="0.5" value="${s.take_profit || ""}" placeholder="${now.limits.take_profit || "off"}"></label>
      <div class="wide row"><button>Save</button><button type="button" class="plain" data-do="close">Cancel</button><button type="button" class="plain" data-do="watchlist">Use my watchlist</button></div>
      <p class="wide dim" style="margin:0">The limits under Risk and settings still apply. An own stop-loss or take-profit only counts if it is tighter than those.</p>
      <div class="wide atMsg" role="status" style="margin:0"></div>`;
    if (s.id) $("atEditor").querySelector("[data-do=watchlist]").after(elements.remover("Delete", "Click again to delete", async () => {
      await api(`/api/autotrader/strategies/${s.id}`, null, "DELETE");
      $("atEditor").hidden = true;
      update();
    }, `Delete ${s.name}`));
  }
  const sent = () => {
    const form = $("atEditor"), value = name => form.elements[name].value;
    return {name: value("name"), kind: editing.kind, symbols: value("symbols").toUpperCase().split(/[\s,;]+/).filter(Boolean), size: Number(value("size")), stop_loss: Number(value("stop_loss")), take_profit: Number(value("take_profit")),
      settings: Object.fromEntries(kindOf(editing.kind).fields.map(f => [f.name, value(f.name)]))};
  };
  $("atEditor").onchange = e => {
    if (e.target.name !== "kind") return;
    editing = {...editing, ...sent(), kind: e.target.value, settings: {}};
    drawEditor();
  };
  $("atEditor").onclick = e => {
    if (e.target.dataset.do === "close") $("atEditor").hidden = true;
    if (e.target.dataset.do === "watchlist") $("atEditor").elements.symbols.value = watched.slice(0, now.most_stocks).map(w => w.symbol).join(", ");
  };
  $("atEditor").onsubmit = async e => {
    e.preventDefault();
    const message = $("atEditor").querySelector("[role=status]"), button = $("atEditor").querySelector("button:not(.plain)");
    button.disabled = true;
    message.textContent = "Checking the stocks…";
    const {id} = editing;
    try {
      await api(`/api/autotrader/strategies${id ? `/${id}` : ""}`, sent(), id ? "PUT" : "POST");
      $("atEditor").hidden = true;
      await update();
      $("atRowsMsg").textContent = id ? "Saved. It counts from the next check." : "Added. It is paused until you switch it on.";
    } catch (error) {
      message.textContent = error.message;
    }
    button.disabled = false;
  };
  $("atAdd").onclick = () => openEditor();

  // ---------------------------------------------------------------- the test on past prices
  let testChart = null;
  async function openTest(s) {
    const id = {};
    testing = id;
    $("atEditor").hidden = true;
    const box = $("atTest");
    if (testChart) { chartParts.delete(testChart.chart); testChart.chart.remove(); testChart = null; }
    box.innerHTML = `<h3>${safe(s.name)} on past prices</h3>
      <div class="warn"><b>This is a calculation about the past.</b> It is not what the AutoTrader has earned, and past results don't predict future ones.</div>
      <form class="row"><label>Period<select>${now.test_years.map(y => `<option value="${y}" ${y === 5 ? "selected" : ""}>${y} years</option>`).join("")}</select></label><button>Run the test</button><button type="button" class="plain">Close</button></form>
      <div class="atMsg" role="status"></div><div id="atBar" hidden><i></i></div><div class="out"></div>`;
    box.hidden = false;
    bringUp(box, {block: "nearest"});
    const url = `/api/autotrader/strategies/${s.id}/test`, message = box.querySelector("[role=status]"), run = box.querySelector("button"), [, close] = box.querySelectorAll("button");
    close.onclick = () => { box.hidden = true; testing = null; api(url, null, "DELETE").catch(() => {}); };
    const follow = async () => {
      while (testing === id) {
        const r = await api(url);
        if (testing !== id) return;
        $("atBar").hidden = !r.progress;
        run.disabled = Boolean(r.progress);
        if (!r.progress) {
          message.textContent = r.error || "";
          if (r.result) drawTest(box.querySelector(".out"), r.result);
          return;
        }
        $("atBar").firstChild.style.width = pct(r.progress.part);
        message.textContent = `Working on ${r.progress.name || "past prices"}, ${pct(r.progress.part, 0)} done.${s.kind === "forecast" ? " A forecasting model has to be trained many times, so this can take some minutes. The rest of the app keeps working." : ""}`;
        await new Promise(done => setTimeout(done, 700));
      }
    };
    box.querySelector("form").onsubmit = async e => {
      e.preventDefault();
      try {
        await api(url, {years: Number(box.querySelector("select").value)});
        await follow();
      } catch (error) {
        message.textContent = error.message;
      }
    };
    follow().catch(e => message.textContent = e.message);
  }
  function drawTest(out, r) {
    const NAMES = {yours: ["With your settings", ACCOUNT], walk: ["Walk-forward", WALK], stocks: ["Just holding its stocks", STOCKS], market: ["S&P 500 (SPY)", SP500]};
    const w = r.rows.walk, m = r.rows.market, kind = kindOf(r.kind), f = r.forecasts;
    const VERDICT = {better: "That is clearly better", worse: "That is clearly worse", close: "That is no clear difference", few: "There were too few tests to tell"};
    out.innerHTML = `<p><b>${w.return > m.return ? "Walk-forward, it beat the S&amp;P 500" : "Walk-forward, it did worse than the S&amp;P 500"}: ${change(w.return, 1)} against ${change(m.return, 1)}</b> from ${day(r.from)} to ${day(r.to)}.
        It had ${pct(r.facts.walk.invested, 0)} of its money in stocks on average${r.facts.walk.invested < 0.8 ? ", so it could neither win nor lose as much" : ""}.</p>
      ${r.current ? "" : '<p class="warn">You changed this strategy after the test. Run it again to test the new settings.</p>'}
      ${f ? `<p>Its forecasts were off by ${pct(f.error, 2)} on average, and guessing “the price stays the same” by ${pct(f.same, 2)}. ${VERDICT[f.verdict]}, over ${f.tests} tests.</p>` : ""}
      <div class="atKey">${Object.values(NAMES).map(([name, color]) => `<span><i style="background:${color}"></i>${safe(name)}</span>`).join("")}</div><div class="atChart"></div><div class="atRead"></div>
      <div class="atWide"><table class="sum"></table></div>
      <p class="dim"><b>Walk-forward is the fairer line.</b> Each year used the settings, out of ${r.grid} tried, that did best in the two years before it. “With your settings” flatters a strategy if you try settings until one looks good.
        The stocks were picked today, knowing how they did, which flatters every line except the S&amp;P 500.</p>
      <details><summary>Settings and result of each walk-forward year</summary><table class="years"></table></details>
      <details><summary>Latest trades with your settings</summary><div class="scroll"><table class="past"></table></div></details>
      <p class="dim">Signals use closing prices and trade at the next day's open, with your spread, slippage and commission. A stop-loss is checked against each day's low. Dividends count on every line, and cash earns nothing. Pausing at the daily loss limit is left out. Uses the limits you had when you ran it, on ${when(r.at)}.${r.late ? " Some prices don't go back far enough, so it starts later than you asked." : ""}${r.unknown_sector.length ? ` The sector of ${r.unknown_sector.join(", ")} is unknown, so they count as one sector.` : ""}${Object.keys(r.left_out).length ? ` Left out: ${Object.keys(r.left_out).join(", ")}.` : ""}</p>`;
    const number = (n, form) => n == null ? "n/a" : form(n);
    table(out.querySelector(".sum"), [`${money(r.start).replace(".00", "")} became`, "", "Return", "Per year", "Biggest drop", "Sharpe ratio", "Trades won", "Average trade"], Object.entries(NAMES).map(([key, [name]]) => {
      const x = r.rows[key], t = r.facts[key];
      return `<tr><td>${safe(name)}</td><td>${money(x.final)}</td><td>${change(x.return, 1)}</td><td>${pct(x.yearly)}</td><td>${pct(x.worst_drop)}</td><td>${number(x.sharpe, n => fixed(n, 2))}</td>` +
        (t ? `<td>${pct(t.win_rate, 0)}<small>of ${t.trades}</small></td><td>${gain(t.average) || "n/a"}<small>${t.average_win == null ? "" : `won ${money(t.average_win)}`}${t.average_loss == null ? "" : `, lost ${money(-t.average_loss)}`}</small></td></tr>` : "<td></td><td></td></tr>");
    }));
    table(out.querySelector(".years"), ["Period", "Settings", "Return", "S&P 500"], r.periods.map(p => `<tr><td>${day(p.from)} to ${day(p.to)}</td>
      <td>${safe(kind.fields.filter(f => f.name in p.settings).map(f => inWords(f, p.settings[f.name])).join(", "))}</td><td>${change(p.return, 1)}</td><td>${change(p.market, 1)}</td></tr>`));
    table(out.querySelector(".past"), ["Stock", "Bought", "Sold", "Return", "Why sold"], r.trades.map(t => `<tr><td>${t.symbol}</td><td>${day(t.bought)}</td><td>${day(t.sold)}</td><td>${change(t.return, 1)}</td><td>${safe(t.why)}</td></tr>`), "No finished trades.");
    if (testChart) { chartParts.delete(testChart.chart); testChart.chart.remove(); }
    testChart = chartOf(out.querySelector(".atChart"), Object.values(NAMES).map(n => n[1]));
    Object.keys(NAMES).forEach((key, i) => testChart.lines[i].setData(r.times.map((time, n) => ({time, value: r.lines[key][n]}))));
    testChart.chart.timeScale().fitContent();
    const read = out.querySelector(".atRead"), places = new Map(r.times.map((t, i) => [t, i]));
    testChart.chart.subscribeCrosshairMove(e => {
      const at = places.get(e.time);
      read.textContent = at === undefined ? "Point at the chart to see a day's values." : `${day(e.time)}: ${Object.entries(NAMES).map(([key, [name]]) => `${name} ${money(r.lines[key][at])}`).join(", ")}`;
    });
    read.textContent = "Point at the chart to see a day's values.";
  }

  // ---------------------------------------------------------------- history
  async function loadHistory(more) {
    const id = list;
    $("atTabs").querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.dataset.list === list));
    try {
      if (list === "trades") {
        const count = more ? $("atTrades").rows.length - 1 + 100 : 100, r = await api(`/api/autotrader/trades?shown=${count}`);
        if (id !== list) return;
        table($("atTrades"), ["Time", "Trade", "Price", "Costs", "Profit", "Why", "Strategy"], r.trades.map(t => `<tr><td>${when(t.closed)}</td><td>${t.side === "buy" ? "Bought" : "Sold"} ${t.qty} ${t.symbol}</td>
          <td>${money(t.price)}<small>${money(t.fill)} with costs</small></td><td>${money(t.costs)}</td><td>${gain(t.profit)}</td><td>${sentence(t.reason)}</td><td>${safe(t.strategy)}</td></tr>`), "No trades yet.");
        $("atMore").hidden = r.trades.length >= r.count;
      } else {
        const r = await api(`/api/autotrader/log?everything=${list === "everything"}&before=${more ? older.at(-1).id : 0}`);
        if (id !== list) return;
        older = more ? [...older, ...r.rows] : r.rows;
        $("atLog").innerHTML = older.map(feedRow).join("") || "<li>Nothing yet.</li>";
        $("atMore").hidden = !r.more;
      }
      $("atTrades").hidden = list !== "trades";
      $("atLog").hidden = list === "trades";
    } catch {}    // the state box says so if the app can't be reached
  }
  $("atTabs").onclick = e => { if (e.target.dataset.list) { list = e.target.dataset.list; loadHistory(); } };
  $("atMore").onclick = () => loadHistory(true);

  // ---------------------------------------------------------------- risk
  const LIMITS = {
    "Sizes": [["position", "Most in one stock, %", 1, 100, 0.5], ["invested", "Most in stocks, %", 1, 100, 1], ["sector", "Most in one sector, %", 1, 100, 1], ["positions", "Most stocks at once", 1, 50, 1], ["trades", "Most trades a day", 1, 100, 1]],
    "Losses": [["daily_loss", "Daily loss limit, %", 0.1, 50, 0.1], ["stop_loss", "Stop-loss, % (0 is off)", 0, 90, 0.5], ["take_profit", "Take-profit, % (0 is off)", 0, 1000, 0.5], ["cooldown", "Days before buying again after a stop-loss", 0, 60, 1], ["pause_on_loss", "Pause at the daily loss limit"]],
    "Costs of a trade": [["spread", "Spread, %", 0, 5, 0.01], ["slippage", "Slippage, %", 0, 5, 0.01], ["commission", "Commission, $", 0, 100, 0.01]]
  };
  function drawUse() {
    const u = account.use, l = now.limits;
    const bar = (name, used, limit, text) => `<div><div><span>${name}</span><span>${text}</span></div><i style="--part:${Math.min(100, used / limit * 100).toFixed(1)}%;${used >= limit ? "--c:var(--down)" : ""}"></i></div>`;
    $("atUse").innerHTML = [["Largest stock", u.position, l.position], ["In stocks", u.invested, l.invested], [u.sector_name ? `Largest sector: ${safe(u.sector_name)}` : "Largest sector", u.sector, l.sector], ["Lost today", u.daily_loss, l.daily_loss]]
      .map(([name, used, limit]) => bar(name, used * 100, limit, `${pct(used)} of ${limit}%`)).join("") +
      bar("Stocks", u.positions, l.positions, `${u.positions} of ${l.positions}`) + bar("Trades today", u.trades, l.trades, `${u.trades} of ${l.trades}`);
  }
  function drawLimits() {
    if ($("atLimits").contains(document.activeElement) || $("atLimits").dataset.changed) return;    // not while you type
    $("atLimits").innerHTML = Object.entries(LIMITS).map(([group, fields]) => `<fieldset><legend>${group}</legend><div class="row">${fields.map(([name, label, min, max, step]) => step
      ? `<label style="display:grid;gap:4px;color:var(--dim)">${label}<input style="color:var(--text)" name="${name}" type="number" min="${min}" max="${max}" step="${step}" value="${now.limits[name]}" required></label>`
      : `<label class="row"><input name="${name}" type="checkbox" ${now.limits[name] ? "checked" : ""}> ${label}</label>`).join("")}</div></fieldset>`).join("") + "<button>Save limits</button>";
  }
  $("atLimits").oninput = () => { $("atLimits").dataset.changed = "1"; $("atLimitsMsg").textContent = "Not saved yet."; };
  $("atLimits").onsubmit = async e => {
    e.preventDefault();
    const body = Object.fromEntries(Object.values(LIMITS).flat().map(([name]) => { const box = $("atLimits").elements[name]; return [name, box.type === "checkbox" ? box.checked : Number(box.value)]; }));
    document.activeElement.blur();
    if (!await change_("/api/autotrader/limits", body, "PUT", $("atLimitsMsg"))) return;
    delete $("atLimits").dataset.changed;
    drawLimits();
    $("atLimitsMsg").textContent = "Saved. They count from now on.";
    if (account) drawAccount();
  };
  $("atNewCash").parentElement.after(elements.remover("Start over", "Click again to start over", async () => {
    try {
      const r = await api("/api/autotrader/start-over", {start: Number($("atNewCash").value)});
      $("atOverMsg").textContent = `Started over. The copy from before is ${r.copy}.`;
      account = history = latestDay = null;
      await loadAll();
    } catch (e) {
      $("atOverMsg").textContent = e.message;
    }
  }));

  // ---------------------------------------------------------------- loading
  let latest = 0, accountAt = 0, timer;
  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/autotrader");
      if (id !== latest) return;
      const before = now;
      now = r;
      if ($("atMsg").classList.contains("loading") || /^Couldn't reach/.test($("atMsg").textContent)) $("atMsg").textContent = "";
      $("atBegin").hidden = r.exists;
      $("atBody").hidden = !r.exists;
      sections.forEach(s => $(s).hidden = !r.exists);
      if (!r.exists) {
        $("atBegin").start.value ||= r.default_start;
        delete tab.dataset.state;
        return;
      }
      drawState();
      drawRows();
      drawLimits();
      $("atNewCash").value ||= r.start;
      $("atFeed").innerHTML = r.feed.map(feedRow).join("");
      const newest = r.feed[0]?.id;
      if (isOpen() && (seen !== newest || !before?.exists)) { seen = newest; loadAccount(); loadHistory(); drawCurve(); }
    } catch (e) {
      if (id !== latest) return;
      $("atMsg").textContent = `Couldn't reach the app at ${clock()}. If it was closed, the AutoTrader isn't trading. ${now ? "" : e.message}`;
      delete tab.dataset.state;
      if (now?.exists) { $("atState").dataset.state = "stopped"; $("atState").querySelector("b").textContent = "Not reachable"; $("atState").querySelector("span").textContent = ""; }
    }
  }
  let accountAsked = 0, accountShown = 0;
  async function loadAccount() {
    const id = ++accountAsked;
    accountAt = Date.now();
    try {
      const r = await api("/api/autotrader/account");
      if (id < accountShown) return;    // a newer answer is on the page already
      accountShown = id;
      account = r;
      drawAccount();
    } catch (e) {
      $("atMsg").textContent = `Couldn't value the account at ${clock()}: ${e.message}`;
      accountAt = 0;
    }
  }
  async function loadAll() {
    await update();
    if (!now?.exists) return;
    await Promise.all([loadAccount(), drawCurve(), loadHistory()]);
  }
  const poll = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (!document.hidden) await update();
      if (isOpen() && now?.exists && Date.now() - accountAt > FAR_MS) await Promise.all([loadAccount(), drawCurve()]);
      poll();
    }, isOpen() ? POLL_MS : FAR_MS);
  };
  let loaded = false;
  const opened = () => { if (isOpen()) { if (!loaded) { loaded = true; loadAll(); } else update(); poll(); } };
  addEventListener("hashchange", () => setTimeout(opened));
  document.addEventListener("visibilitychange", opened);
  if (isOpen()) opened();
  else { update(); poll(); }
})();
