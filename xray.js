// Portfolio X-ray: what you own through your funds, concentration warnings, fund overlap, what moved the funds, and the correlation table.
// Uses $, api, accountMoney, table, clock, goToTab, openChart, showBubble and bringUp from index.html, and fundPage from funds.js.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const section = document.createElement("section");
  section.id = "xray";
  section.innerHTML = `
    <style>
      #xray h3{font-size:14px;margin:20px 0 6px}#xray #corr h3,.xrayTwo h3{margin-top:4px}
      #xray p{margin:8px 0;max-width:90ch}
      #xray .dim,#xrayNote,#corrNote{color:var(--dim)}
      #xrayWarn{list-style:none;padding:0;margin:0 0 12px}
      #xrayWarn li{border-left:3px solid var(--down);padding:2px 0 2px 10px;margin:8px 0;max-width:90ch}
      #xrayWarn li.fine{border-color:var(--up)}
      #xrayLimits{margin:12px 0}
      #xrayLimits input{width:76px}
      #xrayFacts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr))}
      #xray{--own:#c98500;--through:#3987e5}
      #xray h3 small{font-weight:400;color:var(--dim);margin-left:8px}
      #xraySplit{display:flex;gap:2px;height:22px;margin:6px 0;border-radius:4px;overflow:hidden}
      #xraySplit i{min-width:2px}
      #xray .own{background:var(--own)}#xray .through{background:var(--through)}#xray .safe{background:#8ea3b5}#xray .bonds{background:#3bb0b0}#xray .abroad{background:#9887ef}#xray .money{background:var(--edge)}
      #xray .dark{background:repeating-linear-gradient(135deg,var(--edge) 0 3px,var(--line) 3px 7px)}
      .xrayBar{display:flex;height:10px;min-width:90px;border-radius:0 4px 4px 0;overflow:hidden}
      .xrayBar i{display:block;height:100%}
      #xrayCompanies td:nth-child(2){width:34%}
      #xrayCompanies td:first-child small,#xrayFunds td small{display:block;color:var(--dim)}
      #xrayCompanies td:not(:nth-child(-n+2)),#xray th,#xrayFunds td:not(:first-child),#xrayMoves td{white-space:nowrap}
      #xray tr.gray td{color:var(--dim)}
      #xrayParts,.xrayTwo{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr));gap:8px 32px}
      #xrayParts td:nth-child(2){width:44%}
      #xrayFind{list-style:none;padding:0;margin:8px 0 0}
      #xrayFind li{border-left:3px solid var(--through);padding:2px 0 2px 10px;margin:8px 0;max-width:110ch}
      #xrayPairs{width:100%;border-collapse:separate;border-spacing:2px;text-align:center}
      #xrayPairs :is(th,td){border:0;padding:0;min-width:64px}
      #xrayPairs th{padding:6px 4px;color:var(--text)}
      #xrayPairs th:first-child{text-align:right;position:sticky;left:0;background:var(--panel)}
      #xrayPairs td>*{display:block;width:100%;padding:8px 4px;border-radius:3px;font-weight:400;color:inherit;background:none}
      #xrayPairs td>button:hover{outline:2px solid var(--act)}
      #xrayPairScroll{overflow-x:auto}
      #xrayMoves{margin-top:4px}
      #xrayMoves[hidden],#xrayFundBox[hidden],#xrayFindBox[hidden]{display:none}
      .xrayMove{position:relative;height:10px;min-width:90px}
      .xrayMove i{position:absolute;height:100%}.xrayMove i.up{background:var(--up);border-radius:0 4px 4px 0}.xrayMove i.down{background:var(--down);border-radius:4px 0 0 4px}
      #xrayMoved td:nth-child(2){width:40%}
      @media (max-width:640px){#xrayCompanies :is(th,td):nth-child(3),#xrayCompanies :is(th,td):nth-child(4){display:none}#xrayCompanies td:nth-child(2){width:16%}.xrayBar,.xrayMove{min-width:44px}#xrayFunds :is(th,td):nth-child(4),#xrayMoved :is(th,td):nth-child(3){display:none}#xrayFunds td:last-child{white-space:normal}#xrayMoved td:nth-child(2){width:24%}#xray td{overflow-wrap:anywhere}#xray td:not(:first-child){overflow-wrap:normal}}
      #corr{border-top:1px solid var(--line);margin-top:16px;padding-top:14px}
      #corrHead{font-size:18px}
      #corrBox{overflow-x:auto}
      #corrTable{width:auto;border-collapse:separate;border-spacing:2px;text-align:center}
      #corrTable th,#corrTable td{border:0;padding:6px 4px;min-width:52px}
      #corrTable th:first-child{text-align:right;position:sticky;left:0;background:var(--panel)}
      #corrTable td:first-child{text-align:center}
      #corrTable td{color:#fff}
      #corrTable.wide{width:100%}
      #corrTable .rest{padding-left:20px;text-align:left;color:var(--text)}
      #corrTable.wide .rest{width:60%}
      #corrTable .rest>div{display:grid;grid-template-columns:44px 1fr;gap:10px;align-items:center;text-align:right}
      #corrTable th.rest{padding-left:74px;white-space:nowrap}
      #corrTable .rest .bar{position:relative;height:10px}
      #corrTable .rest .bar i{position:absolute;height:100%;background:var(--dim);border-radius:0 4px 4px 0}
      #corrTable .rest .bar i.less{border-radius:4px 0 0 4px}
      #corrTable .rest .bar b{position:absolute;top:-3px;width:1px;height:16px;background:var(--text)}
      #corrKey{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 0;color:var(--dim)}
      #corrKey i{width:120px;height:10px;background:linear-gradient(90deg in oklab,#2370cd,#383838,#b8383a)}
      #xrayMsg,#limitMsg,#corrMsg{color:var(--act)}
      #xrayLimits{align-items:center}
    </style>
    <h2>Portfolio X-ray</h2>
    <p>What you really own, counting the companies, sectors and countries inside every fund.</p>
    <div id="xrayBody" hidden>
      <div id="xrayFacts" class="facts"></div>
      <div id="xraySplitBox"><div id="xraySplit" role="img"></div><div id="xraySplitKey" class="key"></div><p id="xrayGaps" class="dim"></p></div>
      <ul id="xrayWarn"></ul>
      <form id="xrayLimits" class="row">
        <label for="limitCompany">Warn me above</label><input id="limitCompany" type="number" min="1" max="100" step="any" required aria-label="Most in one company, in percent">
        <label for="limitSector">% in one company, or</label><input id="limitSector" type="number" min="1" max="100" step="any" required aria-label="Most in one sector, in percent">
        <span>% in one sector</span><button class="plain">Save limits</button><span id="limitMsg" role="status"></span>
      </form>
      <div id="xrayFindBox"><h3>Hidden concentration</h3><ul id="xrayFind"></ul></div>
      <h3>By company</h3>
      <div id="xrayKey" class="key"><span><i class="block own"></i>Owned directly</span><span><i class="block through"></i>Through your funds</span></div>
      <div class="scroll" tabindex="0" role="region" aria-label="Account by company"><table id="xrayCompanies"></table></div>
      <div id="xrayParts">
        <div><h3>By sector</h3><table data-part="sectors"></table></div>
        <div><h3>By country</h3><table data-part="countries"></table><button type="button" class="link" id="xrayToCurrencies">See which currencies your account depends on</button></div>
      </div>
      <div id="xrayFundBox">
        <div class="xrayTwo">
          <div><h3>What your funds cost</h3><div class="scroll" tabindex="0" role="region" aria-label="Your funds, their fees and their lists" style="max-height:none"><table id="xrayFunds"></table></div></div>
          <div id="xrayPairBox"><h3>How much your funds overlap</h3><div id="xrayPairScroll" tabindex="0" role="region" aria-label="Overlap of each pair of funds"><table id="xrayPairs"></table></div><p id="xrayPairNote" class="dim" role="status">Loading…</p></div>
        </div>
        <h3>What moved your funds</h3>
        <div id="xrayPeriods" class="picks" role="group" aria-label="Over which time"></div>
        <p id="xrayMovesMsg" role="status">Loading the past prices of what is in your funds…</p>
        <div id="xrayMoves" hidden>
          <p id="xrayMovesHead"></p>
          <div class="xrayTwo">
            <div><h3>By company</h3><table id="xrayMoved"></table></div>
            <div><h3>By fund</h3><div class="scroll" tabindex="0" role="region" aria-label="What moved each fund" style="max-height:none"><table id="xrayMovedFunds"></table></div><h3 style="margin-top:20px">By sector, of the companies checked</h3><table id="xrayMovedSectors"></table></div>
          </div>
        </div>
      </div>
    </div>
    <div id="xrayNote" class="note">Loading…</div>
    <div id="xrayMsg" role="status"></div>
    <div id="corr">
      <h3>How your stocks move together</h3>
      <div id="corrBody" hidden>
        <p id="corrHead"></p>
        <p id="corrMore"></p>
        <div id="corrKey"><span>−1, opposite ways</span><i></i><span>1, always together. 0 means unrelated.</span></div>
        <div id="corrBox" tabindex="0" role="region" aria-label="Correlation of each pair of stocks"><table id="corrTable"></table></div>
        <p id="corrNote" class="note"></p>
      </div>
      <div id="corrMsg" role="status">Loading a year of prices…</div>
    </div>`;
  $("riskBody").closest("section").after(section);
  $("xrayToCurrencies").onclick = () => { goToTab("currencies"); bringUp($("fmMineMsg").closest("section")); };

  // Shown above the tabs, so a warning isn't missed on another tab
  const banner = document.createElement("div");
  banner.hidden = true;
  banner.id = "xrayNotice";
  banner.innerHTML = `<span id="xrayBanner"></span> <button type="button" class="link">See the X-ray</button> <button type="button" class="link" data-hide>Hide</button>`;
  const hidden = `hiddenWarning ${shownPortfolio.id}`;    // which warning you hid. Another one shows again
  let about = "";
  banner.querySelector("[data-hide]").onclick = () => {
    banner.hidden = true;
    try { localStorage.setItem(hidden, about); } catch { /* it comes back with the next update */ }
  };
  banner.querySelector("button").onclick = () => { goToTab("portfolio"); bringUp(section, {behavior: "smooth"}); };
  $("stale").after(banner);

  // Names come from Yahoo, so they can't be trusted as HTML
  const pct = (n, digits = 1) => n > 0 && n < 0.5 / 10 ** (digits + 2) ? `under ${fixed(1 / 10 ** digits, digits)}%` : `${fixed(n * 100, digits)}%`;
  const two = n => fixed(Math.abs(n) < 0.005 ? 0 : n, 2);
  const list = names => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  const PERIODS = {month: "1 month", quarter: "3 months", half: "6 months", year: "1 year"};
  const CASH_WORDS = {"Bonds in your funds": "safe", "Cash inside your funds": "money"};
  const ticker = /^[A-Z0-9.-]{1,10}$/;
  const open = (symbol, isFund) => ticker.test(symbol) ? `<button type="button" class="link" data-open="${symbol}"${isFund ? ' data-fund="1" title="Open this fund"' : ' title="Open this stock"'}>${symbol}</button>` : safe(symbol);
  let latest = 0, latestCorr = 0;    // so an older, slower reply can't replace a newer one

  const sources = (p, r) => {
    const from = Object.entries(p.from).sort((a, b) => b[1] - a[1]).map(([s]) => s), funds = from.filter(s => r.funds.includes(s));
    return (p.direct > 0 ? funds.length ? "directly and through " : "directly" : "through ") + list(funds.length > 4 ? [...funds.slice(0, 3), `${funds.length - 3} other funds`] : funds);
  };
  // at: a place on the scale of the column, for a part of the account
  const split = (p, whole, {at, lines}) => `${lines}<div class="xrayBar"><i class="own" style="width:${at(p.direct / whole)}%"></i><i class="through" style="width:${at((p.value - p.direct) / whole)}%"></i></div>`;
  const plainBar = (value, whole, {at, lines}, look) => `${lines}<div class="xrayBar"><i class="${look}" style="width:${Math.min(at(value / whole), 100)}%"></i></div>`;

  // Key figures, and where all the money is, with what nobody lists as a part of its own
  function drawFacts(r) {
    const s = r.summary, whole = r.total || 1, top = r.companies[0], fees = r.fees, gap = s.unlisted / whole;
    const fact = (name, value, about) => `<div>${name}<b>${value}</b>${about}</div>`;
    $("xrayFacts").innerHTML = (top ? fact("Largest company", `${safe(top.name)}, ${pct(top.value / whole)}`, r.funds.length ? `${pct(top.direct / whole)} directly, ${pct((top.value - top.direct) / whole)} inside funds` : safe(top.title)) : "") +
      (s.companies > 10 ? fact("10 largest companies", pct(s.ten / whole, 0), `${money(s.ten, 0)} of your account`) : "") +
      fact("Companies you own", `${gap > 0.02 ? "Over " : ""}${s.companies.toLocaleString("en-US")}`, r.funds.length ? "counting those inside your funds" : "all of them directly") +
      (s.equal ? fact("Spreads your money like", `${gap > 0.02 ? "at most " : ""}${fixed(s.equal, s.equal < 9.95 ? 1 : 0)} equal ones`, "The higher, the less depends on one company") : "") +
      (r.funds.length ? fact("Inside funds", pct(s.in_funds / whole, 0), `${money(s.in_funds, 0)} in ${r.funds.length} fund${r.funds.length > 1 ? "s" : ""}`) : "") +
      (fees.cost === null ? "" : fact("Fees of your funds", `${money(fees.cost)} a year`, `${fixed(fees.part * 100, 2)}% of the money in them${fees.missing.length ? `, without ${safe(list(fees.missing))}` : ""}`));
    $("xraySplitBox").hidden = !r.funds.length;
    const all = [["own", "Owned directly", s.direct], ["through", "In funds, company known", s.listed], ["dark", "In funds, not named by free lists", s.unlisted], ["safe", "Bonds, cash and other things in funds", s.other], ...ownMoney(r).map(([name, value, look]) => [look, name, Math.max(value, 0)])].filter(([, , n]) => n / whole > 0.0005);
    $("xraySplit").innerHTML = all.map(([look, , n]) => `<i class="${look}" style="flex:${n}"></i>`).join("");
    $("xraySplit").setAttribute("aria-label", all.map(([, name, n]) => `${name} ${pct(n / whole)}`).join(", "));
    graphs.add($("xraySplit"), () => ({title: "Where your money is, through your funds", account: true, y: "Part of the account, %", chart: "pie", plot: [1], source: "Yahoo Finance and the funds' own lists", columns: [["Part", "text"], [`Value, ${shownPortfolio.currency}`, "money"], ["Of account", "yield"]], rows: () => all.map(([, name, n]) => [name, n, n / whole])}));
    $("xraySplitKey").innerHTML = all.map(([look, name, n]) => `<span><i class="block ${look}"></i>${name} <b style="color:var(--text)">${pct(n / whole)}</b></span>`).join("");
    const partly = r.fund_rows.filter(f => !f.bets && !f.complete && f.known > 0 && f.known < 0.98), bets = r.fund_rows.filter(f => f.bets).map(f => f.symbol);
    $("xrayGaps").textContent = [partly.length && `Free lists name only ${list(partly.map(f => `${pct(f.known, 0)} of ${f.symbol}`))}, so you can own more of a company than shown here.`,
      r.closed_funds.length && `No free list says which companies are in ${list(r.closed_funds)}.`,
      r.unknown.some(s => r.funds.includes(s)) && `Yahoo didn't answer about ${list(r.unknown.filter(s => r.funds.includes(s)))}. The app asks again after 15 minutes.`,
      bets.length && `${list(bets)} multipl${bets.length > 1 ? "y" : "ies"} or reverse${bets.length > 1 ? "" : "s"} a market with contracts, so ${bets.length > 1 ? "they aren't" : "it isn't"} opened.`].filter(Boolean).join(" ");
    $("xrayGaps").hidden = !$("xrayGaps").textContent;
  }

  // What isn't in stocks or funds: [name, value, look]
  const ownMoney = r => [["Your single bonds", r.bonds, "bonds"], ["Your money in other currencies", r.other_currencies, "abroad"]].filter(([, value]) => value).concat([["Your cash", r.cash, "money"]]);

  function drawCompanies(r) {
    const whole = r.total || 1, grid = barGrid(0, Math.max(...r.companies.map(p => p.value), 1e-9) / whole, pctTick);
    const gray = (name, detail, value, look = "safe") => `<tr class="gray"><td>${safe(name)}${detail ? `<small>${detail}</small>` : ""}</td><td>${plainBar(value, whole, grid, look)}</td><td></td><td></td><td>${money(value)}</td><td>${pct(value / whole)}</td></tr>`;
    const more = r.smaller;
    table($("xrayCompanies"), ["Company", grid.head, "Directly", "Through funds", "Together", "Of account"], [...r.companies.map((p, i) =>
      `<tr data-company="${i}"><td>${open(p.name)}${p.title && p.title !== p.name ? ` <span class="dim">${safe(p.title)}</span>` : ""}${r.funds.length ? `<small>${safe(sources(p, r))}</small>` : ""}</td><td>${split(p, whole, grid)}</td><td>${p.direct ? money(p.direct) : ""}</td><td>${p.value - p.direct > 0.005 ? money(p.value - p.direct) : ""}</td><td>${money(p.value)}</td><td>${pct(p.value / whole)}</td></tr>`),
      ...(more.count ? [gray(`${more.count.toLocaleString("en-US")} smaller companies`, "each less than the ones above", more.value, "through")] : []),
      ...r.not_companies.filter(p => p.value > 0.005).map(p => gray(p.name, safe(`from ${list(Object.keys(p.from))}`), p.value, CASH_WORDS[p.name] || "dark")), ...ownMoney(r).map(([name, value, look]) => gray(name, "", value, look))]);
    $("xrayKey").hidden = !r.funds.length;
    graphs.add($("xrayCompanies").closest(".scroll"), () => r.companies.length ? {title: "What you really own, by company", account: true, y: "Part of the account, %", chart: "bar", plot: [1, 2], source: "Yahoo Finance and the funds' own lists",
      columns: [["Company", "text"], ["Owned directly", "yield"], ["Through funds", "yield"], ["Together", "yield"], [`Value, ${shownPortfolio.currency}`, "money"], ["Name", "text"], ["From", "text"]], rows: () => [...r.companies.map(p => [p.name, p.direct / whole, (p.value - p.direct) / whole, p.value / whole, p.value, p.title, sources(p, r)]),
        ...(more.count ? [[`${more.count} smaller companies`, null, more.value / whole, more.value / whole, more.value]] : []), ...r.not_companies.filter(p => p.value > 0.005).map(p => [p.name, null, null, p.value / whole, p.value]), ...ownMoney(r).map(([name, value]) => [name, null, null, value / whole, value])]} : null);
    const box = $("xrayCompanies");
    box.onmouseover = e => {
      const bar = e.target.closest(".xrayBar"), p = r.companies[bar?.closest("tr").dataset.company];
      if (!p) return hideBubble();
      const at = bar.getBoundingClientRect();
      showBubble(`<b>${safe(p.name)}, ${pct(p.value / whole)}</b><span>${Object.entries(p.from).sort((a, b) => b[1] - a[1]).map(([s, n]) => `${r.funds.includes(s) ? `Through ${safe(s)}` : "Directly"} ${money(n)}`).join("<br>")}</span>`, at.left + at.width / 2, at.top);
    };
    box.onmouseleave = hideBubble;
  }

  // Sectors and countries. A world fund brings dozens of countries with a crumb each, so those share a row
  function drawParts(r, id, title, smaller, most_rows) {
    const whole = r.total || 1, known = r[id].filter(p => !r.gray.includes(p.name)), grid = barGrid(0, Math.max(...known.map(p => p.value), 1e-9) / whole, pctTick);
    const crumbs = known.slice(most_rows), rows = crumbs.length > 1 ? known.slice(0, most_rows) : known;
    const line = (name, bar, value, gray) => `<tr${gray ? ' class="gray"' : ""}><td>${safe(name)}</td><td>${bar}</td><td>${money(value, 0)}</td><td>${pct(value / whole)}</td></tr>`;
    const plain = (value, look) => plainBar(value, whole, grid, look);
    const crumb = crumbs.reduce((sum, p) => sum + p.value, 0);
    table(section.querySelector(`[data-part=${id}]`), [title, grid.head, "Value", "Of account"], [...rows.map(p => line(p.name, split(p, whole, grid), p.value)),
      ...(crumbs.length > 1 ? [line(`${crumbs.length} ${smaller}`, plain(crumb, "through"), crumb)] : []),
      ...r[id].filter(p => r.gray.includes(p.name) && p.value / whole > 0.0005).map(p => line(p.name, plain(p.value, CASH_WORDS[p.name] || "dark"), p.value, true)), ...ownMoney(r).map(([name, value, look]) => line(name, plain(Math.max(value, 0), look), value, true))]);
  }

  function nameParts(r) {
    const whole = r.total || 1;
    for (const [id, name] of [["sectors", "Sector"], ["countries", "Country"]]) graphs.add(section.querySelector(`[data-part=${id}]`), () => r[id].length ? {title: `What you really own, by ${name.toLowerCase()}`, account: true, y: "Part of the account, %", chart: "bar", plot: [1], source: "Yahoo Finance and the funds' own lists",
      columns: [[name, "text"], ["Of account", "yield"], [`Value, ${shownPortfolio.currency}`, "money"], ["Owned directly", "yield"], ["Through funds", "yield"]],
      rows: () => [...r[id].map(p => [p.name, p.value / whole, p.value, p.direct / whole, (p.value - p.direct) / whole]), ...ownMoney(r).map(([name, value]) => [name, value / whole, value])]} : null);
  }

  function drawFunds(r) {
    $("xrayFundBox").hidden = !r.funds.length;
    if (!r.funds.length) return;
    const fee = n => n === null ? "Not known" : `${fixed(n * 100, 2)}%`;
    const where = f => f.bets ? "Contracts, not opened" : !f.answered && !f.known ? "Yahoo didn't answer" : !f.known ? "No free list" : `${f.known < 0.98 ? `${pct(f.known, 0)} named` : "All of it named"}<small>${safe(list([...new Set(f.lists.map(l => l.source))]))}${f.lists.some(l => l.date) ? `, ${day(f.lists.map(l => l.date).filter(Boolean).sort()[0])}` : ""}</small>`;
    table($("xrayFunds"), ["Fund", "Value", "Yearly fee", "A year", "What it holds"], [...r.fund_rows.map(f =>
      `<tr><td>${open(f.symbol, true)}<small>${safe(f.name)}</small></td><td>${money(f.value, 0)}</td><td>${fee(f.fee)}</td><td>${f.cost === null ? "" : money(f.cost)}</td><td>${where(f)}</td></tr>`),
      ...(r.fees.cost !== null && r.fund_rows.length > 1 ? [`<tr><td><b>Together</b></td><td><b>${money(r.summary.in_funds, 0)}</b></td><td><b>${fee(r.fees.part)}</b></td><td><b>${money(r.fees.cost)}</b></td><td></td></tr>`] : [])]);
    $("xrayPairBox").hidden = r.funds.length < 2;
  }

  // What the list of holdings doesn't show: the same company in several places, and funds that are mostly the same
  let shown = null, pairs = null;
  function drawFindings() {
    const r = shown, whole = r.total || 1, says = r.hidden.filter(p => p.value / whole >= 0.005).map(p => {
      const direct = p.direct / whole, times = Object.keys(p.from).length;
      return `<b>${safe(p.name)}</b> is in your account ${times} times: ${safe(sources(p, r))}. Together that is ${pct(p.value / whole)}, ${p.direct > 0 ? `while your holdings show only ${pct(direct)}` : "and none of it shows in your list of holdings"}.`;
    });
    const alike = (pairs?.pairs || []).filter(p => p.low >= 0.5).sort((a, b) => b.low - a.low);
    says.push(...alike.slice(0, 2).map(p => `<b>${p.a} and ${p.b}</b> are ${p.exact ? "" : "at least "}${pct(p.low, 0)} the same, so owning both spreads your risk less than two funds suggest.`));
    $("xrayFind").innerHTML = says.map(s => `<li>${s}</li>`).join("");
    $("xrayFindBox").hidden = !says.length;
  }

  function drawPairs() {
    const {symbols, pairs: all, left_out: out} = pairs, of = (a, b) => all.find(p => p.a === a && p.b === b || p.a === b && p.b === a);
    $("xrayPairs").innerHTML = symbols.length < 2 ? "" : `<tr><th><span class="unseen">Fund</span></th>${symbols.map(s => `<th scope="col">${s}</th>`).join("")}</tr>` + symbols.map((a, i) => `<tr><th scope="row">${a}</th>${symbols.map((b, j) => {
      const p = of(a, b);
      if (i === j) return `<td><span class="dim">–</span></td>`;
      const strong = Math.round(p.low * 100), text = `${p.exact ? "" : "≥ "}${pct(p.low, 0)}`;
      return `<td><button type="button" data-a="${a}" data-b="${b}" style="background:color-mix(in oklab,#2370cd ${strong}%,var(--line));color:${strong >= 60 ? "#fff" : "var(--text)"}" title="${a} and ${b}: ${p.exact ? "" : "at least "}${pct(p.low, 0)} the same${p.exact ? "" : `, at most ${pct(p.high, 0)}`}. Click for the details">${text}</button></td>`;
    }).join("")}</tr>`).join("");
    graphs.add($("xrayPairScroll"), () => symbols.length < 2 ? null : {title: "How much your funds overlap", account: true, symbols, y: "Part of two funds that is the same, %", chart: "bar", plot: [1], source: "The funds' own lists",
      columns: [["Funds", "text"], ["The same", "percent"], ["Known exactly", "text"]], rows: () => all.map(p => [`${p.a} and ${p.b}`, p.low, p.exact ? "Yes" : "No, at least this much"])});
    $("xrayPairNote").textContent = (symbols.length < 2 ? "This needs two funds with a list of what they hold." : `The part of two funds that is the same. Click one for the companies in both.${all.some(p => !p.exact) ? " ≥ means at least, because a free list leaves something out." : ""}`) + (out.length ? ` Not compared: ${list(out)}.` : "");
  }

  function warning(w, r) {
    const through = w.kind === "company" ? w.from.filter(s => r.funds.includes(s)) : [];
    return `<b>${safe(w.name)} is ${pct(w.weight)} of your account</b>, above your ${w.limit}% limit for one ${w.kind}. That is ${money(w.over)} over` +
      (through.length ? `, counting what ${safe(list(through))} ${through.length > 1 ? "hold" : "holds"} of it.` : ".");
  }

  function draw(r) {
    const n = r.warnings.length;
    $("xrayWarn").innerHTML = n ? r.warnings.map(w => `<li>${warning(w, r)}</li>`).join("")
      : r.companies.length || r.funds.length ? `<li class="fine">No company or sector is above your limits.</li>` : "";
    about = r.warnings.map(w => w.name).sort().join("|");
    let seen = null;
    try { seen = localStorage.getItem(hidden); } catch { /* then it shows */ }
    banner.hidden = !n || seen === about;
    if (n) $("xrayBanner").textContent = `Concentration warning: ${r.warnings[0].name} is ${pct(r.warnings[0].weight)} of your account${n > 1 ? `, and ${n - 1} more` : ""}.`;
    if (!$("xrayLimits").contains(document.activeElement)) {
      $("limitCompany").value = r.limits.company;
      $("limitSector").value = r.limits.sector;
    }
    shown = r;
    drawFacts(r);
    drawCompanies(r);
    drawParts(r, "sectors", "Sector", "smaller sectors", 12);
    drawParts(r, "countries", "Country", "smaller countries", 9);
    nameParts(r);
    drawFunds(r);
    drawFindings();
    const notes = [], methods = r.funds.length ? ["companies", "sectors", "countries", "spread", "overlap", "fees", "moves"] : ["sectors", "countries", "spread"];
    if (r.unknown.length) notes.push(`Yahoo gave no details for ${list(r.unknown)}. The app asks again after 15 minutes.`);
    const any = r.companies.length > 0 || r.funds.length > 0;
    $("xrayNote").innerHTML = any ? `${notes.map(safe).join(" ")}<ul>${methods.map(m => `<li><b>${safe(r.methods[m].name)}:</b> ${safe(r.methods[m].how)}</li>`).join("")}</ul>Many companies also earn money in other countries than their own.` : "You don't own any stocks, so your account is all cash.";
    $("xrayNote").classList.toggle("note", any);
    $("xrayBody").hidden = false;
  }

  // ---------------------------------------------------------------- what moved the funds
  let period = setup.read("fundMoves", "quarter", Object.keys(PERIODS)), latestPairs = 0, latestMoves = 0, seen = false;
  const points = n => `${n >= 0.00005 ? "+" : ""}${fixed(Math.abs(n) < 0.00005 ? 0 : n * 100, 2)}`;
  const signed = n => `<span class="${tone(Math.round(n * 100))}">${n > 0.005 ? "+" : ""}${money(n)}</span>`;
  function drawPeriods() {
    $("xrayPeriods").replaceChildren(...Object.entries(PERIODS).map(([key, name]) =>
      Object.assign(document.createElement("button"), {type: "button", textContent: name, ariaPressed: key === period, onclick: () => { period = key; setup.keep("fundMoves", key); drawPeriods(); loadMoves(); }})));
  }
  function drawMoves(r) {
    const m = r.moves;
    $("xrayMoves").hidden = !m;
    $("xrayMovesMsg").textContent = m ? "" : "Yahoo has no past prices for your funds right now.";
    if (!m) return;
    const up = m.companies.filter(c => c.gain > 0).slice(0, 6), down = m.companies.filter(c => c.gain < 0).slice(-6), rows = [...up, ...down];
    $("xrayMovesHead").innerHTML = `From ${day(r.from)} to ${day(r.to)}, what you hold in funds today ${m.gain >= 0 ? "gained" : "lost"} <b>${money(Math.abs(m.gain))}</b> (${signedPct(m.return, 2)}).` +
      (up.length ? ` ${safe(up[0].symbol)} helped most, with ${points(up[0].points)} points.` : "") + (down.length ? ` ${safe(down.at(-1).symbol)} cost most, with ${points(down.at(-1).points)} points.` : "") +
      ` The ${m.count} largest companies with prices are ${pct(m.covered, 0)} of the money in your funds.` + (m.missing.length ? ` Without ${safe(list(m.missing))}, which ${m.missing.length > 1 ? "have" : "has"} no prices for the whole time.` : "");
    const others = m.companies.filter(c => !rows.includes(c)), gain = others.reduce((sum, c) => sum + c.gain, 0), part = others.reduce((sum, c) => sum + c.points, 0);
    const all = [...rows.map(c => ({...c, name: `${open(c.symbol)} <span class="dim">${safe(c.name)}</span>`})), ...(others.length ? [{name: `${others.length} other large companies`, gain, points: part, gray: true}] : []), {name: "Everything else in your funds", gain: m.rest, points: m.rest_points, gray: true}];
    const bars = list => {
      const values = list.map(c => c.points), {at, lines, head} = barGrid(Math.min(0, ...values), Math.max(0, ...values), signedTick);
      return {head, draw: c => `${lines}<div class="xrayMove"><i class="${tone(c.points)}" style="left:${at(Math.min(c.points, 0))}%;width:${Math.abs(at(c.points) - at(0))}%"></i></div>`};
    };
    const bar = bars(all), sectors = {};
    for (const c of m.companies) {
      const s = sectors[c.sector || "Unknown sector"] ??= {name: c.sector || "Unknown sector", gain: 0, points: 0};
      s.gain += c.gain;
      s.points += c.points;
    }
    const bySector = Object.values(sectors).sort((a, b) => b.gain - a.gain), sectorBar = bars(bySector);
    table($("xrayMovedSectors"), ["Sector", sectorBar.head, "Added", "Points"], bySector.map(s => `<tr><td style="white-space:normal">${safe(s.name)}</td><td style="width:36%">${sectorBar.draw(s)}</td><td>${signed(s.gain)}</td><td>${points(s.points)}</td></tr>`));
    table($("xrayMoved"), ["Company", bar.head, "Its return", "Added", "Points"], all.map(c => `<tr${c.gray ? ' class="gray"' : ""}><td style="white-space:normal">${c.name}</td>
      <td>${bar.draw(c)}</td><td>${c.return === undefined ? "" : change(c.return)}</td><td>${signed(c.gain)}</td><td>${points(c.points)}</td></tr>`));
    const names = found => found.map(c => safe(c.symbol)).join(", ");
    table($("xrayMovedFunds"), ["Fund", "Its return", "Added", "Helped most", "Cost most", "Checked"], m.funds.map(f => `<tr><td>${open(f.symbol, true)}</td><td>${change(f.return)}</td><td>${signed(f.gain)}</td><td>${names(f.helped)}</td><td>${names(f.hurt)}</td><td>${f.covered ? pct(f.covered, 0) : ""}</td></tr>`));
  }
  function nameMoves(r) {
    const spec = {account: true, y: "Percentage points added to the return of your funds", about: [["Period", `${day(r.from)} to ${day(r.to)}`]], source: "Yahoo Finance and the funds' own lists"};
    for (const [id, title] of [["xrayMoved", "What moved your funds, by company"], ["xrayMovedSectors", "What moved your funds, by sector"], ["xrayMovedFunds", "What moved your funds, by fund"]]) graphs.table($(id), {title, ...spec});
  }
  async function loadMoves() {
    const id = ++latestMoves;
    if (!$("xrayMoves").hidden) $("xrayMovesMsg").textContent = "Updating…";
    try {
      const r = await api(`/api/xray/moves?period=${period}`);
      if (id !== latestMoves) return;
      drawMoves(r);
      if (r.moves) nameMoves(r);
    } catch (e) {
      if (id !== latestMoves) return;
      $("xrayMoves").hidden = true;
      $("xrayMovesMsg").textContent = `Couldn't work out what moved your funds: ${e.message}`;
    }
  }
  async function loadPairs() {
    const id = ++latestPairs;
    try {
      const r = await api("/api/xray/overlap");
      if (id !== latestPairs) return;
      pairs = r;
      drawPairs();
      drawFindings();
    } catch (e) {
      if (id === latestPairs) $("xrayPairNote").textContent = `Couldn't compare your funds: ${e.message}`;
    }
  }
  // Past prices of many companies are only loaded once someone gets there
  new IntersectionObserver(found => {
    if (!found.some(x => x.isIntersecting) || !shown?.funds.length || seen) return;
    seen = true;
    loadMoves();
  }, {rootMargin: "300px"}).observe($("xrayPeriods"));
  drawPeriods();
  section.addEventListener("click", e => {
    const {open: symbol, fund, a, b} = e.target.dataset;
    if (symbol) fund ? fundPage.open(symbol) : openChart(symbol);
    if (a) fundPage.open(a, b);
  });

  function drawCorrelation(r) {
    $("corrBody").hidden = r.count < 2;
    const missing = Object.entries(r.left_out).map(([s, why]) => `${s}, because ${why}`).join("; ");
    $("corrMsg").textContent = [r.count < 2 ? "This needs at least two stocks with a year of prices." : "", missing && `Left out: ${missing}.`].filter(Boolean).join(" ");
    if (r.count < 2) return;
    const spread = r.separate < 9.95 ? r.separate.toFixed(1) : Math.round(r.separate);
    $("corrHead").textContent = `Your ${r.count} stocks spread risk about as well as ${spread} unrelated ${spread === "1.0" ? "stock" : "stocks"} would.`;
    const [top] = r.closest;
    $("corrMore").textContent = `The average correlation between two of them is ${two(r.average)}. The closest pair is ${top.a} and ${top.b}, at ${two(top.value)}. ` +
      `Moves of the S&P 500 explain about ${Math.round(r.market * 100)}% of the ups and downs of your stocks together, and diversifying within US stocks removes little of that part. The last column is each stock's average with your others. The lower it is, the more that stock spreads your risk.`;
    const color = v => `color-mix(in oklab, ${v < 0 ? "#2370cd" : "#b8383a"} ${Math.round(Math.abs(v) * 100)}%, #383838)`;
    const wide = r.symbols.length <= 11, low = Math.min(0, ...r.with_others), span = Math.max(0, ...r.with_others) - low || 1;    // more stocks leave no room for bars
    const bar = n => `<div class="bar"><i class="${n < 0 ? "less" : ""}" style="left:${(Math.min(n, 0) - low) / span * 100}%;width:${Math.abs(n) / span * 100}%"></i><b style="left:${-low / span * 100}%"></b></div>`;
    $("corrTable").classList.toggle("wide", wide);
    $("corrTable").innerHTML = `<tr><th><span class="unseen">Name</span></th>${r.symbols.map(s => `<th scope="col">${s}</th>`).join("")}<th scope="col" class="rest">Average with the others</th></tr>` + r.matrix.map((row, i) =>
      `<tr><th scope="row">${r.symbols[i]}</th>${row.map((v, j) => i === j ? `<td style="color:var(--dim)">–</td>`
        : `<td style="background:${color(v)}" title="${r.symbols[i]} and ${r.symbols[j]}: ${two(v)}">${two(v)}</td>`).join("")}<td class="rest"><div>${two(r.with_others[i])}${wide ? bar(r.with_others[i]) : ""}</div></td></tr>`).join("");
    graphs.add($("corrBox"), () => ({title: "How your stocks move together", account: true, symbols: r.symbols, y: "Correlation of daily moves, from -1 to 1", about: [["Period", `${day(r.from)} to ${day(r.to)}`]], chart: "", source: "Yahoo Finance, with dividends",
      columns: [["Stock", "text"], ...r.symbols.map(s => [s, "ratio"]), ["Average with the others", "ratio"]], rows: () => r.matrix.map((row, i) => [r.symbols[i], ...row, r.with_others[i]])}));
    $("corrNote").textContent = `From daily moves between ${day(r.from)} and ${day(r.to)}, with dividends. In a market crash, stocks usually move together more than this.` +
      (r.count > r.symbols.length ? ` The table shows your ${r.symbols.length} largest stocks, and the numbers above it use all ${r.count}.` : "");
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/xray");
      if (id !== latest) return;
      const before = shown?.fund_rows.map(f => [f.symbol, f.known]).join();
      draw(r);
      $("xrayMsg").textContent = "";
      if (r.funds.length > 1 && before !== r.fund_rows.map(f => [f.symbol, f.known]).join()) loadPairs();    // prices don't change the overlap
      if (!r.funds.length) pairs = null;
      else if (seen) loadMoves();
    } catch (e) {
      if (id !== latest) return;
      if ($("xrayNote").textContent === "Loading…") $("xrayNote").textContent = "";
      $("xrayMsg").textContent = `Couldn't update the X-ray at ${clock()}: ${e.message}`;
    }
  }

  async function updateCorrelation() {
    const id = ++latestCorr;
    try {
      const r = await api("/api/correlation");
      if (id === latestCorr) drawCorrelation(r);
    } catch (e) {
      if (id === latestCorr) $("corrMsg").textContent = `Couldn't update the correlations at ${clock()}: ${e.message}`;
    }
  }

  $("xrayLimits").onsubmit = async e => {
    e.preventDefault();
    try {
      await api("/api/xray/limits", {company: Number($("limitCompany").value), sector: Number($("limitSector").value)});
      $("limitMsg").textContent = "Saved";
      update();
    } catch (error) {
      $("limitMsg").textContent = error.message;
    }
  };

  const updateAll = () => { update(); updateCorrelation(); };
  keepFresh($("xrayMsg").closest("section"), 3, updateAll);
  document.addEventListener("traded", updateAll);
  document.addEventListener("cashchanged", update);
  updateAll();
})();
