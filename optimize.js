// Suggested mix: five ways to split your money over the stocks you own and watch, under limits you set. Uses $, api, accountMoney and table from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const SECTORS = ["Technology", "Financial Services", "Healthcare", "Consumer Cyclical", "Communication Services", "Industrials", "Consumer Defensive", "Energy", "Utilities", "Basic Materials", "Real Estate"];
  const KINDS = ["Stocks", "Bonds", "Commodities", "Crypto", "Cash", "Other"], KIND_WORD = {stock: "One stock", sector: "A sector", type: "A type of investment"};
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #optForm{align-items:end}
      #optForm input{width:112px}
      #optSetup{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:10px;margin:10px 0}
      #optSetup>div{padding:8px 12px 10px;background:var(--bg);border:1px solid var(--line);border-radius:4px}
      #optSetup h3{margin:0 0 2px}
      #optSetup p{margin:0 0 8px;color:var(--dim);font-size:12px}
      #optSetup form.row{gap:8px}
      #optSetup form.row :is(input,select){background:var(--panel);max-width:180px}
      #optSetup input[type=number]{width:84px}
      .optList{list-style:none;margin:8px 0 0;padding:0}
      .optList li{display:flex;justify-content:space-between;gap:10px;align-items:center;padding:4px 0;border-top:1px solid var(--line)}
      .optList button{padding:0 6px}
      #optMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #optHead{font-size:18px;margin:12px 0 2px;max-width:100ch}
      #optAim{color:var(--dim);margin:0 0 8px}
      #optCheck{border-left:3px solid var(--act);padding:2px 0 2px 10px;max-width:115ch}
      #optSides{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(0,1fr);gap:4px 32px}
      @media (max-width:1000px){#optSides{grid-template-columns:minmax(0,1fr)}}
      .optBar{position:relative;height:8px;min-width:60px;background:var(--line);border-radius:0 4px 4px 0}
      .optBar i{position:absolute;left:0;height:100%;background:var(--fill);border-radius:0 4px 4px 0}
      .optBar b{position:absolute;top:-4px;width:3px;height:16px;margin-left:-1px;background:var(--text);border-radius:1px;box-shadow:0 0 0 1px var(--panel)}
      #optTable :is(th,td):nth-child(2){width:26%}
      #optParts td:nth-child(2){width:40%}#optParts td:first-child{white-space:nowrap}
      #optParts tr.title th{padding-top:12px;color:var(--text);font-weight:600}
      #optGrid td:not(:first-child),#optGrid th:not(:first-child){text-align:center}
      #optGrid td:not(:first-child){border:1px solid var(--panel)}
      #optGrid :is(.on){box-shadow:inset 0 -2px var(--act)}
      #optMixes td.best{color:var(--up);font-weight:600}
      #optMixes tr.on td:first-child{box-shadow:inset 3px 0 var(--act);padding-left:10px}
      #optBasis{margin:14px 0 0}
      #optBasis td{text-align:left;vertical-align:top}#optBasis th{text-align:left}
      @media (max-width:640px){#optTable :is(th,td):is(:nth-child(2),.extra,:has(>.extra)),#optMixes :is(.extra,th:has(>.extra)){display:none}}    /* so that the rest fits */
    </style>
    <h2>Suggested mix</h2>
    <p>The app picks the percentages here, by five methods and within the limits you set. To set your own percentages, use Rebalance. It only suggests, and never trades.</p>
    <form id="optForm" class="row">
      <label>Choose from<select id="optStocks"><option value="all">Stocks I own and watch</option><option value="owned">Only stocks I own</option></select></label>
      <label>Most in one stock %<input id="optMost" type="number" min="1" max="100" step="any" placeholder="25, or 40"></label>
      <label>Least in each %<input id="optLeast" type="number" min="0" max="30" step="any" placeholder="None"></label>
      <label>Most in one sector %<input id="optSector" type="number" min="1" max="100" step="any" placeholder="No limit"></label>
      <label>Account kept in cash %<input id="optCash" type="number" min="0" max="99" step="any" placeholder="As it is"></label>
      <button>Suggest a mix</button>
    </form>
    <div id="optSetup">
      <div>
        <h3>More limits</h3><p>For one stock, sector or type of investment. Funds count as what they hold.</p>
        <form id="optLimit" class="row">
          <label>Limit<select id="optKind">${Object.entries(KIND_WORD).map(([k, name]) => `<option value="${k}">${name}</option>`).join("")}</select></label>
          <label>Which<select id="optName" required></select></label>
          <label>Least %<input id="optLow" type="number" min="0" max="100" step="any" placeholder="0"></label>
          <label>Most %<input id="optHigh" type="number" min="0" max="100" step="any" placeholder="100"></label>
          <button class="plain">Add</button>
        </form>
        <ul id="optLimits" class="optList"></ul>
      </div>
      <div>
        <h3>Your expectations, for Black-Litterman</h3><p>What you think a stock will return in a year. Without any, it follows the market.</p>
        <form id="optView" class="row">
          <label>I expect<select id="optWho" required></select></label>
          <label>to<select id="optBeats"></select></label>
          <label>% a year<input id="optPercent" type="number" min="-90" max="200" step="any" required></label>
          <label>How sure<select id="optSure"><option value="low">A little</option><option value="medium" selected>Fairly</option><option value="high">Very</option></select></label>
          <button class="plain">Add</button>
        </form>
        <ul id="optViews" class="optList"></ul>
      </div>
      <div>
        <h3>Risk and return, for Mean-variance</h3><p>It looks for the most return within the risk you accept. Efficient frontier, in Portfolio analytics, draws every level of risk.</p>
        <form id="optTaste" class="row">
          <label>Risk I accept %<input id="optRisk" type="number" min="1" max="200" step="any" placeholder="As now"></label>
          <label>Expected return<select id="optReturns"><option value="fair">Fair for its risk (CAPM)</option><option value="past">Past average</option></select></label>
        </form>
      </div>
    </div>
    <div id="optMsg" role="status"></div>
    <div id="optOut" hidden>
      <div id="optPick" class="picks" role="group" aria-label="Method"></div>
      <div id="optHead"></div>
      <p id="optAim"></p>
      <div id="optStats" class="anStats"></div>
      <p id="optCheck"></p>
      <div id="optSides">
        <div>
          <h3>The mix</h3>
          <div class="key"><span><i class="block" style="background:var(--fill)"></i>Suggested</span><span id="optNowKey"><i style="width:3px;height:14px;background:var(--text)"></i>Your mix today</span></div>
          <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Suggested mix"><table id="optTable" class="mix"></table></div>
          <div class="row" style="margin-top:10px"><button type="button" id="optUse">Use as my rebalancing targets</button></div>
        </div>
        <div><h3>What it holds</h3><table id="optParts"></table></div>
      </div>
      <div id="optMarketBox"><h3>From the market's returns to yours</h3><div class="scroll" tabindex="0" role="region" aria-label="Returns behind Black-Litterman"><table id="optMarket"></table></div></div>
      <h3>All methods side by side</h3>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Every stock's part in each method"><table id="optGrid"></table></div>
      <h3>How each mix would have moved over the past year</h3>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Each mix over the past year"><table id="optMixes"></table></div>
      <details id="optBasis"><summary>Inputs and formulas</summary><div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Inputs and formulas"><table id="optInputs"></table></div></details>
      <ul id="optNote" class="note"></ul>
    </div>`;
  $("riskBody").closest("section").after(section);

  const SMALL = 0.01;    // a smaller difference in volatility isn't worth trading for
  let latest = 0;        // so an older, slower reply can't replace a newer one
  let result = null, shown = "steady";

  // ---------------------------------------------------------------- limits and expectations, kept in this browser for each portfolio
  const key = `mix ${shownPortfolio.id}`, FIELDS = {most: "optMost", least: "optLeast", sector: "optSector", cash: "optCash", risk: "optRisk"};
  const saved = (() => { try { return JSON.parse(localStorage.getItem(key)) || {}; } catch { return {}; } })();
  const limits = Array.isArray(saved.limits) ? saved.limits : [], views = Array.isArray(saved.views) ? saved.views : [];
  for (const [name, id] of Object.entries(FIELDS)) $(id).value = saved[name] ?? "";
  if (saved.returns) $("optReturns").value = saved.returns;
  const number = id => $(id).value === "" ? null : Number($(id).value);
  const choices = () => ({...Object.fromEntries(Object.entries(FIELDS).map(([name, id]) => [name, number(id)])), returns: $("optReturns").value, limits, views});
  const keep = () => { try { localStorage.setItem(key, JSON.stringify(choices())); } catch { /* they last until the page is reloaded */ } };

  const candidates = () => [...new Set([...(latestPortfolio?.holdings || []).map(h => h.symbol), ...($("optStocks").value === "all" ? watched.map(w => w.symbol) : [])])];
  function options(select, names, first = []) {
    const before = select.value;
    select.replaceChildren(...first, ...names.map(n => new Option(n, n)));
    if ([...select.options].some(o => o.value === before)) select.value = before;
  }
  function drawNames() {
    const mine = candidates(), kind = $("optKind").value;
    options($("optName"), kind === "stock" ? mine : kind === "sector" ? SECTORS : KINDS);
    options($("optWho"), mine);
    const before = $("optBeats").value;
    $("optBeats").replaceChildren(new Option("return", ""), ...mine.map(s => new Option(`beat ${s} by`, s)));
    $("optBeats").value = mine.includes(before) ? before : "";
  }
  const range = x => x.least && x.most < 100 ? `${x.least}% to ${x.most}%` : x.least ? `at least ${x.least}%` : `at most ${x.most}%`;
  const SURE = {low: "a little sure", medium: "fairly sure", high: "very sure"};
  function drawLists() {
    const list = (box, rows, text, what) => box.replaceChildren(...rows.map((row, i) => {
      const line = document.createElement("li"), drop = Object.assign(document.createElement("button"), {type: "button", className: "plain", textContent: "✕"});
      line.append(text(row), drop);
      drop.setAttribute("aria-label", `Remove the ${what} ${text(row)}`);
      drop.onclick = () => { rows.splice(i, 1); drawLists(); changed(); };
      return line;
    }));
    list($("optLimits"), limits, x => `${x.name}: ${range(x)}`, "limit");
    list($("optViews"), views, v => `${v.symbol} ${v.beats ? `beats ${v.beats} by` : "returns"} ${v.percent}% a year, ${SURE[v.confidence]}`, "expectation");
  }
  function changed() {
    keep();
    clear("Your choices changed. Click Suggest a mix for a new suggestion.");
  }
  $("optKind").onchange = drawNames;
  $("optLimit").onsubmit = e => {
    e.preventDefault();
    const x = {kind: $("optKind").value, name: $("optName").value, least: number("optLow") ?? 0, most: number("optHigh") ?? 100};
    const say = text => { clear(""); $("optMsg").textContent = text; };
    if (!x.least && x.most === 100) return say("Type the least, the most, or both.");
    if (x.least > x.most) return say("The least can't be more than the most.");
    const at = limits.findIndex(y => y.kind === x.kind && y.name === x.name);
    at < 0 ? limits.push(x) : limits.splice(at, 1, x);
    $("optLow").value = $("optHigh").value = "";
    drawLists();
    changed();
  };
  $("optView").onsubmit = e => {
    e.preventDefault();
    const v = {symbol: $("optWho").value, beats: $("optBeats").value || null, percent: number("optPercent"), confidence: $("optSure").value};
    if (v.symbol === v.beats) { clear(""); return $("optMsg").textContent = "Pick two different stocks."; }
    const at = views.findIndex(w => w.symbol === v.symbol && w.beats === v.beats);
    at < 0 ? views.push(v) : views.splice(at, 1, v);
    $("optPercent").value = "";
    shown = "views";    // the method that uses it
    drawLists();
    changed();
  };
  $("optTaste").onsubmit = e => { e.preventDefault(); $("optForm").requestSubmit(); };
  [...Object.values(FIELDS), "optReturns"].forEach(id => $(id).addEventListener("change", changed));
  for (const name of ["portfolio", "watchlistchanged"]) document.addEventListener(name, drawNames);
  drawNames();
  drawLists();

  // ---------------------------------------------------------------- the answer
  const leftOut = r => Object.entries(r.left_out).map(([s, why]) => `${s}, because ${why}`).join("; ");
  const times = n => `${fixed(n, 2)}×`;

  function headline(mix, now) {
    const risk = pct(mix.volatility);
    if (!now) return `This mix would have had a volatility of ${risk} over the past year.`;
    const gain = now.volatility - mix.volatility;
    if (mix.key === "steady" && gain < SMALL && gain > -SMALL) return "Your mix is already about as steady as these stocks and limits allow, so there is little to gain from changing it.";
    if (Math.abs(gain) < SMALL) return `This mix would have moved about as much as yours over the past year: ${risk} volatility against ${pct(now.volatility)}.`;
    return `This mix would have moved ${gain > 0 ? "less" : "more"} than yours over the past year: ${risk} volatility instead of ${pct(now.volatility)}.`;
  }

  function check(mix, r) {
    const flattering = "A mix looks better here than it should, because it was chosen from the same year of prices.";
    if (!mix.check) return `${flattering} The fair check needs two years of prices${r.too_new.length ? `, and ${r.too_new.join(", ")} ${r.too_new.length > 1 ? "don't" : "doesn't"} have them` : ""}.`;
    const {current: now, equal} = r, then = mix.check, says = x => `${pct(x.volatility)} volatility and returned ${signedPct(x.made)}`;
    const found = `<b>Fair check:</b> chosen the same way a year ago${mix.key === "views" ? " and without your expectations" : ""}, without seeing the past year, it had ${says(then)}. ` +
      `${now ? `Your mix had ${says(now)}, and an` : "An"} equal split of all ${r.stocks.length} stocks had ${says(equal)}.`;
    if (["return", "views"].includes(mix.key)) return `${flattering} ${found} One year says little about returns.`;
    const beatsYours = !now || now.volatility - then.volatility >= SMALL, beatsEqual = equal.volatility - then.volatility >= SMALL;
    return `${flattering} ${found} ` + (!beatsYours ? "So the method didn't make your mix clearly steadier, and there is little reason to follow it."
      : beatsEqual ? "So the method did help in that year."
      : now ? "So spreading your money more evenly did most of the work, and the exact percentages added little."
      : "So the exact percentages added little to simply splitting the money equally.");
  }

  const bar = (part, now, most) => `<div class="optBar"><i style="width:${Math.min(part / most, 1) * 100}%"></i>${!now ? "" : `<b style="left:${Math.min(now / most, 1) * 100}%"></b>`}</div>`;

  function drawMix() {
    const r = result, mix = r.mixes.find(m => m.key === shown) || r.mixes[0], now = r.current, trades = mix.shares !== null;
    for (const b of $("optPick").children) b.setAttribute("aria-pressed", b.dataset.method === mix.key);
    $("optHead").textContent = headline(mix, now);
    $("optAim").textContent = mix.aim;
    $("optCheck").innerHTML = check(mix, r);
    const against = (value, text) => now ? `Your mix: ${text(value(now))}` : "Over the past year";
    const rows = r.stocks.map((s, i) => ({...s, part: mix.weights[i], risk: mix.risk[i], change: trades ? mix.shares[i] : 0})).sort((a, b) => b.part - a.part || (b.current || 0) - (a.current || 0) || a.symbol.localeCompare(b.symbol));
    const riskiest = rows.reduce((a, b) => b.risk > a.risk ? b : a);
    $("optStats").innerHTML = [
      ["Volatility", pct(mix.volatility), against(x => x.volatility, pct)],
      ["Biggest drop", pct(mix.worst_drop), against(x => x.worst_drop, pct)],
      ...(mix.expected === null ? [] : [["Expected return a year", pct(mix.expected), mix.expected_now === null ? "An estimate" : `An estimate. Your mix: ${pct(mix.expected_now)}`]]),
      ["Diversification", times(mix.diversification), against(x => x.diversification, times)],
      ["Stocks in the mix", mix.stocks, `Out of ${r.stocks.length}`],
      ["Adds the most risk", riskiest.symbol, `${pct(riskiest.risk)} of all risk, with ${pct(riskiest.part)} of the money`]
    ].map(([name, value, detail]) => `<div><span>${name}</span><b>${value}</b><span>${detail}</span></div>`).join("");

    const used = rows.filter(s => s.part || s.owned), unused = rows.filter(s => !s.part && !s.owned), most = Math.max(...used.map(s => Math.max(s.part, s.current || 0)));
    $("optNowKey").hidden = !now;
    table($("optTable"), ["Stock", "", ...(now ? ["You own", "Now"] : []), "Suggested", `<span class="extra">Part of risk</span>`, ...(trades ? ["Change"] : [])], used.map(s =>
      `<tr><td><button type="button" class="link" data-symbol="${s.symbol}" title="${safe(s.name)}">${s.symbol}</button></td><td>${bar(s.part, s.current, most)}</td>${now ? `${ownCell(s.owned, s.price)}<td>${pct(s.current)}</td>` : ""}<td><b>${pct(s.part)}</b></td><td class="extra">${pct(s.risk)}</td>${trades ? tradeCell(s.change, s.owned, s.price) : ""}</tr>`));
    $("optUse").hidden = r.share < 0.001;

    // Sectors and types, with your limit where there is one
    const parts = (title, what) => {
      const names = [...new Set([...Object.keys(mix[what]), ...Object.keys(now?.[what] || {})])].map(name => ({name, part: mix[what][name] || 0, now: now ? now[what][name] || 0 : null}))
        .filter(x => x.part >= 0.0005 || x.now >= 0.0005).sort((a, b) => b.part - a.part || b.now - a.now);
      const small = names.filter(x => x.part < 0.01 && (x.now || 0) < 0.01 && !limits.some(l => l.name === x.name));
      if (small.length > 1) {    // one row for all that hardly matter
        const sum = key => small.reduce((n, x) => n + (x[key] || 0), 0);
        names.splice(0, names.length, ...names.filter(x => !small.includes(x)), {name: `${small.length} smaller ones`, part: sum("part"), now: now ? sum("now") : null, title: small.map(x => x.name).join(", ")});
      }
      const top = Math.max(...names.map(x => Math.max(x.part, x.now || 0)), 0.01);
      // A limit shows where you set it for this one, or where the mix ran into it
      const rule = ({name, part}) => { const g = r.groups.find(g => g.name === name && (limits.some(l => l.name === name) || part > g.most - 0.002)); return g ? `<small class="local">${range({least: Math.round(g.least * 1000) / 10, most: Math.round(g.most * 1000) / 10})}</small>` : ""; };
      return names.length ? `<tr class="title"><th>${title}</th><th></th>${now ? "<th>Now</th>" : ""}<th>Suggested</th></tr>` +
        names.map(x => `<tr><td title="${safe(x.title)}">${safe(x.name)}${rule(x)}</td><td>${bar(x.part, x.now, top)}</td>${now ? `<td>${pct(x.now)}</td>` : ""}<td><b>${pct(x.part)}</b></td></tr>`).join("") : "";
    };
    $("optParts").innerHTML = parts("Sector", "sectors") + parts("Type of investment", "kinds");

    // The returns behind Black-Litterman
    $("optMarketBox").hidden = mix.key !== "views";
    if (r.market) table($("optMarket"), ["Stock", "Part of what they are all worth", "Return the market implies", "What you expect", "Return used", "In the mix"], r.market.map((m, i) => ({...m, part: mix.weights[i]})).sort((a, b) => b.weight - a.weight).map(m => {
      const said = views.filter(v => v.symbol === m.symbol || v.beats === m.symbol).map(v => !v.beats ? `${v.percent}%` : v.symbol === m.symbol ? `beats ${v.beats} by ${v.percent}%` : `trails ${v.symbol} by ${v.percent}%`).join(", ");
      return `<tr><td>${m.symbol}</td><td>${m.known ? pct(m.weight) : "Unknown"}</td><td>${pct(m.implied)}</td><td>${said || `<span class="quiet">–</span>`}</td><td><b class="${Math.abs(m.blended - m.implied) < 0.0005 ? "" : tone(m.blended - m.implied)}">${pct(m.blended)}</b></td><td>${pct(m.part)}</td></tr>`;
    }));

    // Every method: a darker cell is a bigger part
    const inAny = r.stocks.map((s, i) => ({...s, i})).filter(s => s.current || r.mixes.some(m => m.weights[s.i])).sort((a, b) => mix.weights[b.i] - mix.weights[a.i] || (b.current || 0) - (a.current || 0));
    const top = Math.max(...inAny.flatMap(s => [s.current || 0, ...r.mixes.map(m => m.weights[s.i])]));
    const cell = part => part >= 0.0005 ? `<td style="background:color-mix(in srgb,#3987e5 ${Math.round(8 + part / top * 52)}%,transparent)">${pct(part)}</td>` : `<td class="quiet">–</td>`;
    table($("optGrid"), ["Stock", ...(now ? ["Your mix today"] : []), ...r.mixes.map(m => m.key === mix.key ? `<span class="on">${m.name}</span>` : m.name)], inAny.map(s => `<tr><td>${s.symbol}</td>${now ? cell(s.current) : ""}${r.mixes.map(m => cell(m.weights[s.i])).join("")}</tr>`));

    // Green marks the best method in each column
    const COLUMNS = [["Volatility", m => m.volatility, pct, -1], ["Biggest drop", m => m.worst_drop, pct, 1, true], ["Beta", m => m.beta, n => fixed(n, 2), 0, true], ["Diversification", m => m.diversification, times, 1, true],
      ["Fair check: volatility", m => m.check?.volatility, pct, -1], ["Fair check: return", m => m.check?.made, signedPct, 1]];
    const best = COLUMNS.map(([, value, , way]) => { const all = r.mixes.map(value).filter(n => n != null); return way && all.length ? (way > 0 ? Math.max : Math.min)(...all) : null; });
    const line = (name, m, method) => `<tr${m === mix ? ` class="on"` : ""}><td>${name}</td>${COLUMNS.map(([, value, text, , extra], i) => { const n = value(m); return `<td class="${extra ? "extra" : ""}${method && n != null && n === best[i] ? " best" : ""}">${n == null ? "–" : text(n)}</td>`; }).join("")}</tr>`;
    // These were never chosen from prices, so their past year is already fair
    const plain = m => ({...m, check: r.mixes.some(x => x.check) ? m : null});
    table($("optMixes"), ["Mix", ...COLUMNS.map(([name, , , , extra]) => extra ? `<span class="extra">${name}</span>` : name)], [
      ...(now ? [line("Your mix today", plain(now))] : []), ...r.mixes.map(m => line(m.name, m, true)), line(`Equal split of all ${r.stocks.length} stocks`, plain(r.equal))]);

    const own = r.groups.filter(g => limits.some(l => l.name === g.name)), x = r.inputs, source = (what, value, from) => `<tr><td>${what}</td><td>${value}</td><td>${from}</td></tr>`;
    table($("optInputs"), ["Input", "Value", "Where it comes from"], [
      source("Prices", `${x.days} trading days, ${day(r.from)} to ${day(r.to)}`, "Yahoo Finance, daily closes with dividends, in this portfolio's currency"),
      source("Covariances Σ and volatilities σ", `Pulled ${pct(x.pull)} towards an average`, "Calculated from the prices (Ledoit-Wolf), times 252 trading days"),
      source("Limits", `At most ${pct(r.limit, 0)} in one stock${number("optSector") === null ? "" : `, and ${number("optSector")}% in any sector`}${own.length ? `. ${own.map(g => `${safe(g.name)} ${range({least: Math.round(g.least * 1000) / 10, most: Math.round(g.most * 1000) / 10})}`).join(", ")}` : ""}`, "Your choices, or the usual limit"),
      source("Sectors and types", "What each stock is, or what a fund holds", "Yahoo Finance"),
      source("Safe rate", pct(x.safe, 2), x.safe_day ? `10-year US Treasury yield on ${day(x.safe_day)}` : "A stand-in, because today's Treasury yield wasn't available"),
      source("Mean-variance: risk accepted", pct(x.risk), {asked: "Your choice", yours: "The volatility of your mix today, from Σ", equal: "The volatility of an equal split, from Σ"}[x.risk_is]),
      source("Mean-variance: expected returns μ", x.returns === "fair" ? `Safe rate + beta × ${pct(x.premium)}` : "Average daily return × 252", x.returns === "fair" ? "CAPM, an estimate. Beta is against SPY over the same year" : "Past prices. It says little about the future"),
      ...(r.market ? [source("Black-Litterman: market weights", "Market value of each company, or the assets of a fund", "Yahoo Finance. For the fair check, moved back a year with the price"),
        source("Black-Litterman: price of risk δ", fixed(x.aversion, 2), `${pct(x.premium)} market premium ÷ the variance of SPY over the same year`),
        source("Black-Litterman: how sure", Object.entries(x.confidence).map(([k, n]) => `${{low: "a little", medium: "fairly", high: "very"}[k]} ${pct(n, 0)}`).join(", "), "How far a single expectation moves the market's return towards yours")] : []),
      ...r.mixes.map(m => source(m.name, m.formula, m.aim)),
      ...(x.check_from ? [source("Fair check", `Chosen from ${day(x.check_from)} to ${day(x.check_to)}`, `Measured from ${day(r.from)} to ${day(r.to)}`)] : [])
    ]);

    $("optNote").innerHTML = [
      "Lowest risk, Risk parity and Maximum diversification ignore returns, because past ones say little about future ones. Steadier stocks can also earn less. Mean-variance and Black-Litterman use expected returns, which are estimates.",
      `It assumes stocks will keep moving, and moving together, roughly as they did from ${day(r.from)} to ${day(r.to)}. In a crash, most stocks tend to fall together.`,
      `Limits are parts of the mix, without your cash. ${$("optMost").value ? "" : `No stock gets more than ${pct(r.limit, 0)} unless you allow more. `}A part under ${pct(r.least, 0)} becomes zero, except in Risk parity or where you set a least.`,
      "Diversification is the average volatility of the stocks divided by the volatility of the mix. At 1× mixing them helps nothing.",
      "A stock at 0% isn't a bad company. It didn't fit the goal of this method.",
      ...(trades ? [`The changes split ${money(r.invested)}${Math.abs(r.invested - r.owned) > 1 ? `, which leaves ${pct(r.cash.after)} of your account in cash instead of ${pct(r.cash.now)}` : ", which is what you have in these stocks now"}. Shares are rounded to whole ones, so the result won't match exactly. Trading costs and taxes are left out.`] : []),
      ...(r.no_sector.length ? [`Yahoo gives no sector for ${r.no_sector.join(", ")}, so sector limits don't count ${r.no_sector.length > 1 ? "them" : "it"}.`] : []),
      ...(r.market?.some(m => !m.known) ? [`Yahoo gives no market value for ${r.market.filter(m => !m.known).map(m => m.symbol).join(", ")}. Black-Litterman starts with none of it.`] : []),
      ...(r.unused.length ? [`Not used, because it isn't among these stocks: ${r.unused.map(safe).join(", ")}.`] : []),
      ...(unused.length ? [`On your watchlist and not in this mix: ${unused.map(s => s.symbol).join(", ")}.`] : []),
      ...(Object.keys(r.left_out).length ? [`Left out: ${leftOut(r)}. Any money you have in ${Object.keys(r.left_out).length > 1 ? "them" : "it"} stays as it is.`] : [])
    ].map(text => `<li>${text}</li>`).join("");
  }

  function draw(r) {
    result = r;
    $("optPick").replaceChildren(...r.mixes.map(m => {
      const b = Object.assign(document.createElement("button"), {type: "button", textContent: m.name, title: m.aim});
      b.dataset.method = m.key;
      b.onclick = () => { shown = m.key; drawMix(); };
      return b;
    }));
    drawMix();
    $("optOut").hidden = false;
  }
  $("optTable").onclick = e => { if (e.target.dataset.symbol) openChart(e.target.dataset.symbol); };
  $("optUse").onclick = () => {
    // Percentages here are of the mix, and Rebalance uses the whole account. Rounded down, so they can't pass 100%
    const mix = result.mixes.find(m => m.key === shown) || result.mixes[0];
    const targets = Object.fromEntries(result.stocks.map((s, i) => [s.symbol, Math.floor(mix.weights[i] * result.share * 1000) / 10, s.owned]).filter(([, w, owned]) => w > 0 || owned));
    document.dispatchEvent(new CustomEvent("usemix", {detail: targets}));    // rebalance.js listens for this
  };

  function tooFew(r) {
    const missing = leftOut(r);
    return `There ${r.too_few === 1 ? "is" : "are"} ${r.too_few} usable ${r.too_few === 1 ? "stock" : "stocks"} to choose from, and a useful suggestion needs at least ${r.min_stocks}. ` +
      `Add stocks to your watchlist and choose "Stocks I own and watch".${missing ? ` Left out: ${missing}.` : ""}`;
  }

  // Only runs when asked, because it can download prices for the whole watchlist.
  $("optForm").onsubmit = async e => {
    e.preventDefault();
    if (!$("optTaste").reportValidity()) return;
    const id = ++latest;
    const button = $("optForm").querySelector("button");
    button.disabled = true;
    $("optMsg").textContent = "Loading two years of prices…";
    try {
      const {least, ...rest} = choices();
      const r = await api("/api/optimize", {stocks: $("optStocks").value, least: least ?? 0, ...rest});
      if (id !== latest) return;
      $("optMsg").textContent = "";
      $("optOut").hidden = true;
      if (r.mixes) draw(r);
      else $("optMsg").textContent = tooFew(r);
    } catch (err) {
      if (id !== latest) return;
      $("optOut").hidden = true;
      $("optMsg").textContent = err.message;
    } finally {
      if (id === latest) button.disabled = false;
    }
  };

  // A suggestion for other holdings, limits or another choice of stocks would be easy to misread.
  function clear(text) {
    latest++;
    $("optForm").querySelector("button").disabled = false;
    const had = !$("optOut").hidden;
    $("optOut").hidden = true;
    $("optMsg").textContent = had ? text : "";
  }
  addClear($("optForm").querySelector("button"), $("optOut"), $("optMsg"), () => clear(""));
  $("optStocks").onchange = () => { drawNames(); clear(""); };
  document.addEventListener("traded", () => clear("Your holdings changed. Click Suggest a mix for a new suggestion."));
  document.addEventListener("cashchanged", () => { if ($("optCash").value) clear("Your cash changed. Click Suggest a mix for a new suggestion."); });
})();
