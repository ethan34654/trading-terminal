// A company's ratios next to its industry's and its competitors', as a tab of Company research (shell.js) and under the numbers
// of a stock's own page (stock.js). Uses $, api, look.js and compareCompanies from competitors.js.
(() => {
  const {add, open, safe, none, foot} = companyResearch;
  const KEY = "ownCompetitors", KEEP_MS = 10 * 60 * 1000, CUT = 2.5;
  const plain = (n, digits = 1) => (n > 0 ? "+" : "") + pct(n, digits);
  const WRITE = {times: n => `${n.toFixed(Math.abs(n) < 10 ? 2 : 1)}×`, percent: n => pct(n), change: n => plain(n), number: n => n.toFixed(2)};
  const write = (m, n) => n == null ? none : WRITE[m.kind](n);
  const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

  document.head.append(Object.assign(document.createElement("style"), {textContent: `
    .peerBars{display:grid;grid-template-columns:minmax(100px,30%) minmax(0,1fr) auto;gap:6px 12px;align-items:center;margin:10px 0}
    .peerBars>span{overflow-wrap:anywhere;line-height:1.25}
    .peerBars>b,#stockGroups .peerBars>b{font-size:14px;text-align:right;font-weight:400}
    .peerBars>.own,#stockGroups .peerBars>b.own{font-weight:600}
    .peerBars>hr{grid-column:1/-1;width:100%;margin:2px 0;border:0;border-top:1px solid var(--line)}
    .peerBar{position:relative;align-self:stretch;min-height:18px}.peerBar .barLines{inset-block:-3px}
    .peerBar i{position:absolute;top:50%;height:14px;translate:0 -50%;min-width:2px;border-radius:2px;background:var(--edge)}
    .peerBar .own{background:var(--act)}
    .peerBar .middle{background:#338ced}
    .peerBar .cut{mask:linear-gradient(90deg,#000 80%,#0000)}
    .peerBar .cut.less{mask:linear-gradient(270deg,#000 80%,#0000)}
    .peerBars+p,.peerPanel .dim{color:var(--dim)}
    .coPart [data-id="peerList"]{width:min(340px,100vw - 64px)}
    .coPart .peerTable .on .link{color:var(--act)}
    .coPart .peerTable .link{text-align:left}
    .coPart .peerTable td:first-child{white-space:normal}
    #stockGroups [data-fact].canCompare{padding:0;background:none;color:inherit;text-align:left;text-decoration:underline dotted var(--edge) 1px;text-underline-offset:4px;cursor:pointer}
    #stockGroups [data-fact].canCompare:hover{text-decoration-color:var(--act)}
    #stockGroups [data-fact].up{color:var(--up)}#stockGroups [data-fact].down{color:var(--down)}
    #stockGroups .against{color:var(--text);margin-top:2px}
    #stockGroups .peerPanel{margin:14px 0 4px;padding:12px 14px;background:var(--bg);border:1px solid var(--line);border-radius:6px}
    #stockGroups .peerPanel h4{margin:0;font-size:14px}
  `}));

  // ---------------------------------------------------------------- the numbers
  let own = {};    // {company: the competitors you named for it}
  try { own = JSON.parse(localStorage.getItem(KEY)) || {}; } catch {}
  const address = symbol => `/api/company/${encodeURIComponent(symbol)}/peers${own[symbol] ? `?competitors=${encodeURIComponent(own[symbol].join(","))}` : ""}`;
  function setOwn(symbol, list) {
    if (list) own[symbol] = list;
    else delete own[symbol];
    try { localStorage.setItem(KEY, JSON.stringify(own)); } catch {}
  }

  const groupName = r => r.industry.kind === "sector" ? `${r.industry.name} sector` : `${r.industry.name} industry`;
  const aboutIndustry = r => {
    const {kind, own_industry: name, listed, answered, fewest} = r.industry;
    if (!answered) return "Yahoo has no list of companies for its industry right now, so there are no industry numbers.";
    return (kind === "sector" ? `${listed ? `Yahoo lists only ${many(listed, "other company", "other companies")} in ${name}, too few to compare with` : `Yahoo gave no list of companies in ${name || "its industry"}`}, so the whole ${r.industry.name} sector stands in for the industry. ` : "") +
      `The ${kind} number is the median of the ${answered} largest other companies in the ${groupName(r)} on Yahoo: half are higher and half are lower. Fewer than ${fewest} companies with a figure is too few, and then there is none.`;
  };
  const aboutCompetitors = r => r.chosen ? "You picked these competitors."
    : r.competitors.length ? `The app picked the ${r.competitors.length > 1 ? `${r.competitors.length} largest companies` : "only other company"} in the same industry, so some may not be real rivals.${r.industry.kind === "sector" ? " This industry has few companies, so it is worth naming your own." : ""}`
    : "Yahoo lists no other companies in its industry. Name some yourself.";

  // For the line above those bars
  const about = (r, m) => ({title: `${r.symbol}: ${m.name} against its industry and competitors`, symbols: [r.symbol], y: `${m.name}, ${{times: "times", percent: "%", change: "% change", number: "number"}[m.kind]}`, about: [["Period", m.period], ["Industry", groupName(r)]], chart: "bar", source: "Yahoo Finance",
    columns: [["Company", "text"], [m.name, {times: "ratio", percent: "yield", change: "change", number: "ratio"}[m.kind]], ["Ticker", "text"]], rows: () => [[r.name, m.value, r.symbol], [`${r.industry.kind === "sector" ? "Sector" : "Industry"} median`, m.industry.median], ["Competitors' median", m.competitors.median],
      ...r.competitors.filter(c => !c.problem).map(c => [c.name, m.each[c.symbol], c.symbol]).sort((a, b) => (b[1] ?? -Infinity) - (a[1] ?? -Infinity))]});

  // One measure as bars: the company, the two medians, then each competitor from high to low
  function bars(r, m) {
    const each = r.competitors.filter(c => !c.problem).map(c => ({name: c.name, title: `${c.name} (${c.symbol})`, value: m.each[c.symbol]}));
    each.sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity));
    const top = [{name: r.name, value: m.value, look: "own"}, {name: `${r.industry.kind === "sector" ? "Sector" : "Industry"} median`, value: m.industry.median, look: "middle"},
      {name: "Competitors' median", value: m.competitors.median, look: "middle"}];
    const values = [...top, ...each].map(x => x.value).filter(v => v != null);
    if (!values.length) return `<p>There is no figure to show.</p>`;
    // One extreme competitor would squeeze the others, so a bar far longer than the company's and the medians' is cut short
    const usual = CUT * Math.max(...top.map(x => Math.abs(x.value ?? 0))) || Infinity;
    const high = Math.min(usual, Math.max(0, ...values)), low = Math.min(usual, -Math.min(0, ...values)), grid = barGrid(-low, high, (v, digits) => m.kind === "times" ? `${fixed(v, digits)}×` : m.kind === "number" ? fixed(v, digits) : (m.kind === "change" ? signedTick : pctTick)(v, digits)), {at} = grid;
    const line = x => {
      const v = x.value, end = v == null ? 0 : Math.max(grid.low, Math.min(v, grid.high)), cut = v > grid.high || v < grid.low;
      return `<span class="${x.look === "own" ? "own" : ""}" title="${safe(x.title || x.name)}">${safe(x.name)}</span>
        <div class="peerBar" aria-hidden="true">${grid.lines}${v == null ? "" : `<i class="${x.look || ""}${cut ? ` cut${v < 0 ? " less" : ""}` : ""}" style="left:${at(Math.min(end, 0))}%;width:${Math.abs(at(end) - at(0))}%"></i>`}</div>
        <b class="${x.look === "own" ? "own" : ""}">${write(m, v)}</b>`;
    };
    return `<div class="peerBars">${top.map(line).join("")}${each.length ? "<hr>" : ""}${each.map(line).join("")}<span></span>${grid.scale}</div>
      <p>${sentence(r, m)}${values.some(v => v > grid.high || v < grid.low) ? " A bar that fades out is too long to fit." : ""}</p>`;
  }

  function sentence(r, m) {
    const i = m.industry, total = r.industry.answered, where = r.industry.kind;
    if (!total) return aboutIndustry(r);
    if (i.median == null) return `Only ${i.count} of the ${total} companies in the ${where} have this figure, too few for a median.`;
    const same = i.count - i.below - i.above;
    const rank = m.value == null ? `${safe(r.name)} has no figure: ${safe(m.missing)}.`
      : `${safe(r.name)} is higher than ${i.below} and lower than ${i.above} of the ${i.count} companies in the ${where} with this figure${same ? `, and equal to ${same}` : ""}.`;
    return `${rank} The middle half of them is between ${write(m, i.low)} and ${write(m, i.high)}.${i.count < total ? ` The other ${total - i.count} have none, for example because they made a loss or pay no dividend.` : ""}`;
  }

  // ---------------------------------------------------------------- the tab of Company research
  add("peers", "Industry and competitors", (box, first, part) => {
    let r = first, chosen = "P/E", round = 0;
    box.innerHTML = `
      <h3 class="first" data-id="peerTitle"></h3>
      <div data-id="peerBars"></div>
      <div class="wide" tabindex="0" role="region" aria-label="All figures" style="margin-top:16px"><table class="peerTable" data-id="peerTable"></table></div>
      <p class="dim" data-id="peerIndustry"></p>
      <h3>Competitors</h3>
      <p class="dim" data-id="peerAbout"></p>
      <form class="row" data-id="peerForm">
        <label>Tickers, with commas between them<input data-id="peerList" data-ticker data-many data-example data-for="company" required maxlength="120" autocomplete="off"></label>
        <button>Use these</button>
        <button type="button" class="plain" data-id="peerAuto">Let the app pick</button>
        <button type="button" class="plain" data-id="peerSide">Compare past performance too</button>
      </form>
      <div data-id="peerMsg" role="status" style="color:var(--act);margin:8px 0"></div>
      <div data-id="peerFoot"></div>`;

    function draw() {
      const rows = r.measures.filter(m => m.value != null || m.industry.median != null || m.competitors.count);
      const m = rows.find(x => x.name === chosen) || rows[0], shown = r.competitors.filter(c => !c.problem);
      part("peerTitle").textContent = m ? m.name : "No figures";
      part("peerBars").innerHTML = m ? `<p class="dim">${safe(m.period)}.</p>${bars(r, m)}` : "<p>Yahoo has no ratios for this company.</p>";
      if (m) graphs.add(part("peerBars").querySelector(".peerBars"), () => about(r, m));
      part("peerTable").style.minWidth = `${360 + shown.length * 80}px`;
      let group = "";
      part("peerTable").innerHTML = `<tr><th><span class="unseen">Figure</span></th><th scope="col">${safe(r.symbol)}</th><th scope="col">${r.industry.kind === "sector" ? "Sector" : "Industry"}<small>median</small></th><th scope="col">Competitors<small>median</small></th>${shown.map(c => `<th scope="col" title="${safe(c.name)}">${safe(c.symbol)}</th>`).join("")}</tr>` +
        rows.map(x => {
          const title = x.group === group ? "" : `<tr class="group"><th scope="colgroup" colspan="${4 + shown.length}">${safe(group = x.group)}</th></tr>`;
          return `${title}<tr class="${x === m ? "on" : ""}"><td><button type="button" class="link" data-measure="${safe(x.name)}" title="Show it as bars">${safe(x.name)}</button></td><td${x.missing ? ` title="${safe(x.missing)}"` : ""}><b>${write(x, x.value)}</b></td>
            <td title="From ${many(x.industry.count, "company", "companies")}">${write(x, x.industry.median)}</td><td title="From ${many(x.competitors.count, "company", "companies")}">${write(x, x.competitors.median)}</td>${shown.map(c => `<td>${write(x, x.each[c.symbol])}</td>`).join("")}</tr>`;
        }).join("");
      const out = r.competitors.filter(c => c.problem);
      part("peerIndustry").textContent = aboutIndustry(r);
      part("peerAbout").textContent = aboutCompetitors(r) + (out.length ? ` Left out: ${out.map(c => `${c.symbol} (${c.problem})`).join(", ")}.` : "");
      const list = r.competitors.map(c => c.symbol).join(", ");
      part("peerList").value = r.chosen ? list : "";    // the app's own pick is only an example
      part("peerList").placeholder = `e.g. ${list || "AAPL, MSFT"}`;
      part("peerAuto").hidden = !r.chosen;
      part("peerSide").hidden = !shown.length;
      part("peerFoot").innerHTML = foot(r, "A higher or lower number isn't better by itself. Companies end their quarters on different dates, and Yahoo's figures can have gaps or mistakes.");
    }

    async function change(list) {
      const before = own[r.symbol], id = ++round;
      setOwn(r.symbol, list);
      part("peerMsg").textContent = "Loading…";
      try {
        const next = await api(address(r.symbol));
        if (id !== round || !box.contains(part("peerMsg"))) return;
        r = next;
        part("peerMsg").textContent = "";
        draw();
        forget(r.symbol);
      } catch (e) {
        if (id !== round) return;
        setOwn(r.symbol, before);    // so that a wrong ticker isn't asked for again next time
        part("peerMsg").textContent = e.message;
      }
    }
    part("peerForm").onsubmit = e => {
      e.preventDefault();
      change(part("peerList").value.toUpperCase().split(/[\s,]+/).filter(Boolean));
    };
    part("peerAuto").onclick = () => change(null);
    part("peerSide").onclick = () => compareCompanies([r.symbol, ...r.competitors.filter(c => !c.problem).map(c => c.symbol)]);
    part("peerTable").onclick = e => {
      if (!e.target.dataset.measure) return;
      chosen = e.target.dataset.measure;
      draw();
      [...part("peerTable").querySelectorAll("[data-measure]")].find(b => b.dataset.measure === chosen).focus({preventScroll: true});
      part("peerTitle").scrollIntoView({block: "nearest"});
    };
    draw();
  }, address);

  // ---------------------------------------------------------------- the numbers on the stock's own page
  const known = new Map();    // symbol -> {at, reply}
  const forget = symbol => { known.delete(symbol); if (stock?.symbol === symbol) decorate(); };
  function ask(symbol) {
    const hit = known.get(symbol);
    if (hit && Date.now() - hit.at < KEEP_MS) return hit.reply;
    const reply = api(address(symbol));
    known.set(symbol, {at: Date.now(), reply});
    reply.catch(() => known.delete(symbol));
    return reply;
  }

  const button = Object.assign(document.createElement("button"), {type: "button", className: "plain", id: "stockPeers", textContent: "Compare with industry and competitors"});
  const message = Object.assign(document.createElement("div"), {id: "stockPeersMsg"});
  message.setAttribute("role", "status");
  message.style.color = "var(--act)";
  $("stockDcf").before(button);
  $("stockGroups").before(message);
  let stock = null, on = false, picked = null, latest = 0;    // on: numbers show below each figure. picked: the figure whose bars are open

  // Draws everything again, because stock.js writes the figures anew every 3 minutes
  async function decorate() {
    const id = ++latest, groups = $("stockGroups");
    button.ariaPressed = on;
    button.textContent = on ? "Hide industry and competitors" : "Compare with industry and competitors";
    button.hidden = stock.fund || stock.company_missing || !stock.groups.some(g => g.name === "Value");
    if (button.hidden || !on && !picked) {
      message.textContent = "";
      groups.querySelectorAll(".against,.peerPanel").forEach(e => e.remove());
      return;
    }
    const slow = setTimeout(() => { if (id === latest) message.textContent = "Loading the industry's numbers…"; }, 150);
    let r;
    try {
      r = await ask(stock.symbol);
    } catch (e) {
      if (id === latest) message.textContent = `Couldn't compare it: ${e.message}`;
      return;
    } finally {
      clearTimeout(slow);
    }
    if (id !== latest) return;
    message.textContent = "";
    groups.querySelectorAll(".against,.peerPanel").forEach(e => e.remove());
    for (const m of r.measures) {
      const place = [...groups.querySelectorAll("dt")].find(dt => dt.textContent === m.name)?.nextElementSibling;
      if (!place) continue;
      if (on && (m.industry.median != null || m.competitors.median != null)) {
        const against = document.createElement("small");
        against.className = "against";
        against.innerHTML = `${r.industry.kind === "sector" ? "Sector" : "Industry"} ${write(m, m.industry.median)} · Competitors ${write(m, m.competitors.median)}`;
        place.append(against);
      }
      if (picked === m.name) {
        const panel = document.createElement("div");
        panel.className = "peerPanel";
        panel.innerHTML = `<h4>${safe(m.name)} against its industry and competitors</h4>${bars(r, m)}
          <p class="dim">${safe(aboutIndustry(r))} ${safe(aboutCompetitors(r))}</p>
          <div class="row"><button type="button" class="plain" data-all>All figures, and change the competitors</button><button type="button" class="plain" data-close>Close</button></div>`;
        place.closest("dl").after(panel);
        graphs.add(panel.querySelector(".peerBars"), () => about(r, m));
      }
    }
  }

  document.addEventListener("stockdrawn", e => {
    if (stock?.symbol !== e.detail.symbol) picked = null;
    stock = e.detail;
    if (!stock.fund && !stock.company_missing) {
      const names = stock.groups.filter(g => g.name !== "Price").flatMap(g => g.facts).map(f => f.name).filter(n => n !== "Market value");
      for (const b of $("stockGroups").querySelectorAll("[data-fact]")) {
        if (!names.includes(b.dataset.fact)) continue;
        b.classList.add("canCompare");
        b.title = "Compare with its industry and competitors";
        b.tabIndex = 0;
        b.setAttribute("role", "button");
      }
    }
    decorate();
  });
  button.onclick = () => { on = !on; if (!on) picked = null; decorate(); };
  $("stockGroups").addEventListener("click", e => {
    if (e.target.closest("[data-all]")) return open(stock.symbol, "peers");
    const name = e.target.closest(".canCompare")?.dataset.fact;
    if (!name && !e.target.closest("[data-close]")) return;
    picked = name && name !== picked ? name : null;
    decorate();
  });
  $("stockGroups").addEventListener("keydown", e => {
    if (!e.target.matches(".canCompare") || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    e.target.click();
  });
})();
