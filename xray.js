// Portfolio X-ray, concentration warnings and correlation table. Uses $, api, accountMoney, table, clock and goToTab from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const section = document.createElement("section");
  section.id = "xray";
  section.innerHTML = `
    <style>
      #xray h3{font-size:14px;margin:0 0 4px}
      #xray p{margin:8px 0;max-width:90ch}
      #xray .dim,#xrayNote,#corrNote{color:var(--dim)}
      #xrayWarn{list-style:none;padding:0;margin:0 0 12px}
      #xrayWarn li{border-left:3px solid var(--down);padding:2px 0 2px 10px;margin:8px 0;max-width:90ch}
      #xrayWarn li.fine{border-color:var(--up)}
      #xrayLimits{margin:12px 0}
      #xrayLimits input{width:76px}
      #xrayParts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,400px),1fr));gap:20px 32px;margin:16px 0 8px}
      #xrayParts td{vertical-align:top}
      #xrayParts td:first-child{width:100%}
      #xrayParts td:not(:first-child),#xrayParts th{white-space:nowrap}
      #xrayParts .bar{height:8px;margin-top:5px;background:var(--line)}
      #xrayParts .bar i{display:block;height:100%;background:var(--fill);border-radius:0 4px 4px 0}
      #xrayParts .grey i{background:var(--dim)}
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
    <p>What your account really depends on. If a fund you own holds a company, that part of the fund counts towards the company.</p>
    <div id="xrayBody" hidden>
      <ul id="xrayWarn"></ul>
      <form id="xrayLimits" class="row">
        <label for="limitCompany">Warn me above</label><input id="limitCompany" type="number" min="1" max="100" step="any" required aria-label="Most in one company, in percent">
        <label for="limitSector">% in one company, or</label><input id="limitSector" type="number" min="1" max="100" step="any" required aria-label="Most in one sector, in percent">
        <span>% in one sector</span><button class="plain">Save limits</button><span id="limitMsg" role="status"></span>
      </form>
      <div id="xrayParts">${[["companies", "By company"], ["sectors", "By sector"], ["countries", "By country"], ["currencies", "By currency"]].map(([id, name]) =>
        `<div><h3>${name}</h3><div class="scroll" tabindex="0" role="region" aria-label="Account ${name.toLowerCase()}"><table data-part="${id}"></table></div>${id === "currencies" ? `<button type="button" class="link" id="xrayToCurrencies">See what exchange rates do to your account, also inside funds</button>` : ""}</div>`).join("")}</div>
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
  const pct = n => n > 0 && n < 0.0005 ? "under 0.1%" : `${fixed(n * 100, 1)}%`;
  const two = n => fixed(Math.abs(n) < 0.005 ? 0 : n, 2);
  const list = names => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  const GREY = ["Smaller companies in your funds", "Funds", "Unknown sector", "Unknown country", "Unknown currency"];
  let latest = 0, latestCorr = 0;    // so an older, slower reply can't replace a newer one

  function parts(r, id, title) {
    const whole = r.total || 1;
    const row = (name, value, detail, grey) => `<tr><td>${safe(name)}${detail ? ` <span class="dim">${detail}</span>` : ""}
      <div class="bar ${grey ? "grey" : ""}"><i style="width:${Math.min(value / whole, 1) * 100}%"></i></div></td><td>${money(value)}</td><td>${pct(value / whole)}</td></tr>`;
    const source = p => {
      const from = Object.keys(p.from);
      if (id !== "companies") return safe(from.join(", "));
      const funds = from.filter(s => r.funds.includes(s)), direct = from.length > funds.length;
      return safe(p.title || "") + (funds.length ? `${p.title ? ", " : ""}${direct ? "partly " : ""}through ${safe(list(funds))}` : "");
    };
    section.querySelector(`[data-part=${id}]`).innerHTML = `<tr><th>${title}</th><th>Value</th><th>Of account</th></tr>` +
      r[id].map(p => row(p.name, p.value, source(p), GREY.includes(p.name))).join("") +
      row("Cash", r.cash, id === "currencies" ? r.currency : "", true);
  }

  function warning(w, r) {
    const through = w.kind === "company" ? w.from.filter(s => r.funds.includes(s)) : [];
    return `<b>${safe(w.name)} is ${pct(w.weight)} of your account</b>, above your ${w.limit}% limit for one ${w.kind}. That is ${money(w.over)} over` +
      (through.length ? `, counting what ${safe(list(through))} ${through.length > 1 ? "hold" : "holds"} of it.` : ".");
  }

  function draw(r) {
    const n = r.warnings.length;
    $("xrayWarn").innerHTML = n ? r.warnings.map(w => `<li>${warning(w, r)}</li>`).join("")
      : r.companies.length ? `<li class="fine">No company or sector is above your limits.</li>` : "";
    about = r.warnings.map(w => w.name).sort().join("|");
    let seen = null;
    try { seen = localStorage.getItem(hidden); } catch { /* then it shows */ }
    banner.hidden = !n || seen === about;
    if (n) $("xrayBanner").textContent = `Concentration warning: ${r.warnings[0].name} is ${pct(r.warnings[0].weight)} of your account${n > 1 ? `, and ${n - 1} more` : ""}.`;
    if (!$("xrayLimits").contains(document.activeElement)) {
      $("limitCompany").value = r.limits.company;
      $("limitSector").value = r.limits.sector;
    }
    parts(r, "companies", "Company");
    parts(r, "sectors", "Sector");
    parts(r, "countries", "Country");
    parts(r, "currencies", "Currency");
    const notes = ["Country is where a company has its head office, and currency is what it reports its results in. Many companies earn money in other places too." + (r.traded_in.length > 1 || r.traded_in.some(c => c !== r.currency) ? " What a stock is priced in can be yet another one, and the Holdings table shows that." : "")];
    if (r.funds.length) notes.push("Yahoo lists only a fund's largest holdings, usually ten, so the rest is one row. It doesn't give countries or currencies for funds.");
    if (r.closed_funds.length) notes.push(`Yahoo didn't say what ${list(r.closed_funds)} holds, so it counts as unknown for now.`);
    if (r.unknown.length) notes.push(`Yahoo gave no details for ${list(r.unknown)}. The app asks again after 15 minutes.`);
    $("xrayNote").textContent = r.companies.length ? notes.join(" ") : "You don't own any stocks, so your account is all cash.";
    $("xrayNote").classList.toggle("note", r.companies.length > 0);
    $("xrayBody").hidden = false;
  }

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
    $("corrNote").textContent = `From daily moves between ${day(r.from)} and ${day(r.to)}, with dividends. In a market crash, stocks usually move together more than this.` +
      (r.count > r.symbols.length ? ` The table shows your ${r.symbols.length} largest stocks, and the numbers above it use all ${r.count}.` : "");
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/xray");
      if (id !== latest) return;
      draw(r);
      $("xrayMsg").textContent = "";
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
  document.addEventListener("autorefresh", updateAll);
  document.addEventListener("traded", updateAll);
  document.addEventListener("cashchanged", update);
  updateAll();
})();
