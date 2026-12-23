// Dividend center of one stock: history, growth, payout, sustainability score, dates and expected income.
// Uses $, api, money, tone, current, addClear and goToTab from index.html, and stock.js's buttons.
(() => {
  const hint = "Shows how a stock's dividend has grown, whether the company can afford it, and what it could pay you.";
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #dc,#dcPlan{align-items:end}
      #dc label,#dcPlan label{display:grid;gap:4px;color:var(--dim)}
      #dc input,#dcPlan input{color:var(--text)}
      #dcPlan input{width:130px}
      #dcMsg,#dcPlanMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #dcOut h3{font-size:14px;margin:22px 0 8px;padding-top:14px;border-top:1px solid var(--line)}
      #dcOut .dim,#dcOut small{color:var(--dim)}
      #dcOut p{margin:8px 0;max-width:90ch}
      .dcStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 32px;margin:12px 0}
      .dcStats span:not(.up,.down){color:var(--dim)}
      .dcStats b{display:block;font-size:20px;font-weight:600}
      #dcScore{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
      #dcScore b{font-size:30px}
      #dcChecks td:nth-child(n+2):not(:last-child),#dcChecks th:nth-child(n+2):not(:last-child){text-align:left}
      #dcChecks td{vertical-align:top}#dcChecks{min-width:560px}#dcChecks small{display:block}
      #dcChart{position:relative}
      #dcChart svg{display:block;width:100%;height:200px}
      #dcChart text{fill:var(--dim);font-size:12px}
      #dcChart .hit{fill:transparent}
      #dcChart g:focus{outline:none}
      #dcChart g:hover .hit,#dcChart g:focus-visible .hit{fill:var(--line);opacity:.5}
      #dcTip{position:absolute;top:0;pointer-events:none;background:var(--bg);border:1px solid var(--line);padding:6px 10px;white-space:nowrap}
      #dcPayouts,#dcPlanRows{min-width:560px}
    </style>
    <h2>Dividend center</h2>
    <form id="dc" class="row">
      <label>Ticker<input id="dcSymbol" data-ticker required placeholder="Company or ticker"></label>
      <button>Show dividends</button>
    </form>
    <div id="dcMsg" role="status">${hint}</div>
    <div id="dcOut" hidden>
      <div id="dcHead"></div>
      <div id="dcBody">
        <div id="dcStats" class="dcStats"></div>
        <p id="dcNext"></p>
        <div id="dcScoreBox"><h3>Can it keep paying?</h3><div id="dcScore"></div><div class="scroll" tabindex="0" role="region" aria-label="Checks behind the score"><table id="dcChecks"></table></div>
          <p class="dim">A rule of thumb from past figures, with limits chosen for this app. A high score doesn't promise that the dividend continues.</p></div>
        <h3>Dividends per share by year</h3>
        <div id="dcGrowth" class="dcStats"></div>
        <div id="dcChart"></div>
        <div id="dcPayoutBox"><h3>What part of its earnings goes to dividends</h3><div class="scroll" tabindex="0" role="region" aria-label="Payout ratios"><table id="dcPayouts"></table></div></div>
        <div id="dcPlanBox">
          <h3>What reinvesting could do</h3>
          <form id="dcPlan" class="row">
            <label>Shares<input id="dcShares" type="number" min="0.01" max="1000000000" step="any" required></label>
            <label>Years<input id="dcYears" type="number" min="1" max="40" step="1" value="10" required></label>
            <label>Dividend growth, % a year<input id="dcDivGrowth" type="number" min="-50" max="50" step="any" required></label>
            <label>Price growth, % a year<input id="dcPriceGrowth" type="number" min="-50" max="50" step="any" required></label>
            <button>Calculate</button>
          </form>
          <div id="dcPlanMsg" role="status"></div>
          <div id="dcPlanOut" hidden><div id="dcPlanStats" class="dcStats"></div>
            <div class="scroll" tabindex="0" role="region" aria-label="Projection by year"><table id="dcPlanRows"></table></div></div>
          <p class="dim">This only works out your own assumptions. It isn't a forecast. It counts parts of shares and leaves out tax and fees.</p>
        </div>
        <h3 id="dcListTitle">Every dividend</h3>
        <div class="scroll" tabindex="0" role="region" aria-labelledby="dcListTitle"><table id="dcList"></table></div>
      </div>
      <p id="dcNote" class="dim"></p>
    </div>`;
  $("panel-research").append(section);

  const safe = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const perShare = n => n.toLocaleString("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 4});
  const pct = (n, digits = 1) => n == null ? "n/a" : `${n < 0 ? "−" : ""}${Math.abs(n * 100).toFixed(digits)}%`;
  const change = n => n == null ? "n/a" : `<span class="${tone(n)}">${n < 0 ? "" : "+"}${pct(n)}</span>`;
  const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const stat = (name, value, detail) => `<div><span>${name}</span><b>${value}</b>${detail}</div>`;
  let latest = 0, planned = 0, shown = null;    // latest, planned: so an older, slower reply can't replace a newer one

  function drawChart() {
    const thisYear = Number(shown.today.slice(0, 4));
    const list = shown.years.slice(-20);
    const width = Math.max($("dcChart").clientWidth, 300), height = 200, left = 52, bottom = 24, top = 8;
    const total = y => y.regular + y.special;
    const rough = (Math.max(...list.map(total)) || 1) / 4, power = 10 ** Math.floor(Math.log10(rough));
    const step = [1, 2, 2.5, 5, 10].map(n => n * power).find(n => n >= rough);
    const high = Math.ceil(Math.max(...list.map(total)) / step - 1e-9) * step || step;
    const y = v => top + (1 - v / high) * (height - top - bottom);
    const slot = (width - left) / list.length, bar = Math.min(slot * 0.66, 34);
    const digits = step >= 1 && step % 1 === 0 ? 0 : step >= 0.1 && Math.abs(step * 10 % 1) < 1e-9 ? 1 : step >= 0.01 ? 2 : 3;
    let lines = "";
    for (let v = 0; v <= high + step / 2; v += step)
      lines += `<line x1="${left}" x2="${width}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${left - 8}" y="${y(v) + 4}" text-anchor="end">$${v.toFixed(digits)}</text>`;
    const every = Math.ceil(44 / slot);
    const block = (x, from, to, style) => {    // round at the top only
      const h = y(from) - y(to), r = Math.min(4, h, bar / 2);
      return h <= 0 ? "" : `<path d="M${x} ${y(from)}v${-(h - r)}q0 ${-r} ${r} ${-r}h${bar - 2 * r}q${r} 0 ${r} ${r}v${h - r}z" ${style}/>`;
    };
    $("dcChart").innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="group" aria-label="Dividends per share for each of the last ${list.length} years">${lines}` + list.map((r, i) => {
      const x = left + slot * i + (slot - bar) / 2;
      return `<g data-at="${i}" tabindex="0" aria-label="${r.year}: ${perShare(total(r))}"><rect class="hit" x="${left + slot * i}" y="0" width="${slot}" height="${height - bottom}"/>` +
        block(x, 0, r.regular, r.year === thisYear ? 'fill="var(--act)" fill-opacity=".45" stroke="var(--act)"' : 'fill="var(--act)"') +
        (r.special ? block(x, r.regular, total(r), 'fill="none" stroke="var(--text)" stroke-dasharray="3 3"') : "") +
        ((list.length - 1 - i) % every ? "" : `<text x="${x + bar / 2}" y="${height - 6}" text-anchor="middle">${r.year}</text>`) + "</g>";
    }).join("") + `</svg><div id="dcTip" hidden></div><p class="dim">${thisYear} is so far this year.${list.some(r => r.special) ? " Dashed blocks are special dividends." : ""} Amounts are in today's shares.</p>`;
    const svg = $("dcChart").firstChild;
    const show = e => {
      const g = e.target.closest("[data-at]");
      $("dcTip").hidden = !g;
      if (!g) return;
      const i = Number(g.dataset.at), r = list[i], x = left + slot * i;
      $("dcTip").innerHTML = `<b>${r.year}${r.year === thisYear ? " so far" : ""}</b><br>${perShare(r.regular)} in ${count(r.count, "payment")}${r.special ? `<br>${perShare(r.special)} special` : ""}`;
      $("dcTip").style.left = `${x < width / 2 ? x + slot + 6 : Math.max(0, x - 6 - $("dcTip").offsetWidth)}px`;
    };
    svg.onmousemove = show;
    svg.addEventListener("focusin", show);
    svg.onmouseleave = () => $("dcTip").hidden = true;
    svg.addEventListener("focusout", () => $("dcTip").hidden = true);
  }

  // What it pays, and when. Also on the company's page.
  const paysHtml = r => {
    const p = r.expected.payments, now = r.payouts[0];
    return stat("Expected over the next 12 months", p.length ? `${perShare(r.per_share)} per share` : "Nothing", p.length ? `${pct(r.yield, 2)} of the ${money(r.price)} price` : "No regular pattern to go by") +
      stat("Paid over the past 12 months", `${perShare(r.paid_past_year)} per share`, "Special dividends included") +
      (r.held ? stat(`Your ${r.held.toLocaleString("en-US")} ${r.held === 1 ? "share" : "shares"} could pay`, p.length ? `About ${money(r.held * r.per_share)}` : "Nothing", "Over the next 12 months, before tax") : "") +
      (now ? stat("Goes to dividends", now.of_profit == null ? "n/a" : pct(now.of_profit, 0), now.of_profit == null ? "There was no profit to compare with" : `of profit, ${now.label === "year" ? `year to ${day(now.end)}` : `12 months to ${day(now.end)}`}`) : "");
  };
  const nextText = r => {
    const last = r.payments[0], next = r.expected.payments[0];
    return `Last ex-dividend date: ${day(last.date)}, ${perShare(last.amount)} per share. ` +
      (next ? `Next one: ${next.due ? "due about now" : day(next.date)} (${next.listed ? "from Yahoo's calendar" : "an estimate"}). Own the stock before that day to get it.` : "No next one is expected.");
  };
  const growthHtml = r => [1, 3, 5, 10].map(n => stat(`Growth, ${n === 1 ? "past year" : `past ${n} years`}`, change(r.growth[n]), r.growth[n] == null ? "Too little to compare" : n === 1 ? "" : "a year")).join("") +
      stat("Raised", `${count(r.record.raises, "year")} in a row`, r.record.last_cut ? `Last cut in ${r.record.last_cut}` : `No cut since ${r.record.since}, the first year Yahoo has`);

  function draw(r) {
    $("dcHead").textContent = `${r.name} (${r.symbol})`;
    $("dcOut").hidden = false;    // before the chart, which needs its width
    $("dcBody").hidden = !r.pays;
    const source = `Source: Yahoo Finance, downloaded ${new Date(r.checked_at * 1000).toLocaleString()}. Price from ${day(r.price_date)}.`;
    if (!r.pays) return $("dcNote").textContent = `${r.symbol} has never paid a dividend, as far as Yahoo knows. ${source}`;
    const p = r.expected.payments;
    $("dcStats").innerHTML = paysHtml(r);
    $("dcNext").textContent = nextText(r);

    $("dcScoreBox").hidden = !r.score;
    if (r.score) {
      $("dcScore").innerHTML = r.score.score === null ? "Too little is known about this company for a score." : `<b>${r.score.score}</b><span class="dim">out of 100</span><span>${r.score.label}</span>`;
      $("dcChecks").innerHTML = "<tr><th>Check</th><th>Found</th><th>Points</th></tr>" + r.score.checks.map(c =>
        `<tr><td>${c.name}<small>${c.rule}</small></td><td>${c.found}</td><td>${c.got === null ? "not counted" : `${c.got.toFixed(0)} of ${c.points}`}</td></tr>`).join("");
    }
    $("dcGrowth").innerHTML = growthHtml(r);
    drawChart();
    const big = n => n == null ? "n/a" : n.toLocaleString("en-US", {style: "currency", currency: r.currency, notation: "compact", maximumFractionDigits: 2});
    $("dcPayoutBox").hidden = !r.payouts.length;
    const part = (ratio, amount) => amount == null ? "n/a" : ratio == null ? "it was negative" : pct(ratio, 0);
    $("dcPayouts").innerHTML = "<tr><th>Period</th><th>Paid as dividends</th><th>Profit</th><th>Part of profit</th><th>Free cash flow</th><th>Part of free cash flow</th></tr>" + r.payouts.map(y =>
      `<tr><td>${y.label === "year" ? "Fiscal year" : "12 months"} to ${day(y.end)}</td><td>${big(y.dividends)}</td><td>${big(y.profit)}</td><td>${part(y.of_profit, y.profit)}</td><td>${big(y.free)}</td><td>${part(y.of_free, y.free)}</td></tr>`).join("");
    $("dcPlanBox").hidden = !p.length;
    $("dcPlanOut").hidden = true;
    $("dcPlanMsg").textContent = "";
    planned++;
    if (p.length) {
      const g = r.growth[5] ?? r.growth[3] ?? r.growth[1] ?? 0, usual = (Math.min(Math.max(g, 0), 0.08) * 100).toFixed(1);    // faster growth rarely lasts
      $("dcShares").value = r.held || 100;
      $("dcDivGrowth").value = $("dcPriceGrowth").value = usual;
    }
    $("dcList").innerHTML = "<tr><th>Ex-dividend date</th><th>Per share</th></tr>" + r.payments.map(x =>
      `<tr><td>${day(x.date)}</td><td>${x.special ? '<span class="dim">special </span>' : ""}${perShare(x.amount)}</td></tr>`).join("");
    $("dcNote").textContent = [source, "The next 12 months repeat what it pays now, so a raise or a cut would change them.",
      r.fund && "Funds pass on what their stocks pay, so there is no payout ratio or score.",
      r.statements_missing && "Yahoo's company figures are unavailable right now, so parts are missing. The app asks again after 15 minutes."].filter(Boolean).join(" ");
  }

  $("dcPlan").onsubmit = async e => {
    e.preventDefault();
    const r = shown, id = ++planned;
    try {
      const rows = await api("/api/dividend-projection?" + new URLSearchParams({price: r.price, a_year: r.expected.a_year, per_share: r.per_share,
        shares: $("dcShares").value, years: $("dcYears").value, growth: $("dcDivGrowth").value, price_growth: $("dcPriceGrowth").value}));
      if (id !== planned) return;
      const end = rows.at(-1), shares = n => n.toLocaleString("en-US", {maximumFractionDigits: 1});
      $("dcPlanStats").innerHTML = stat(`Income in year ${end.year}, reinvesting`, money(end.income), `with ${shares(end.shares)} shares`) +
        stat(`Income in year ${end.year}, taking the cash`, money(end.cash_income), `with ${shares(Number($("dcShares").value))} shares`) +
        stat("Worth at the end, reinvesting", money(end.value), `${money(end.cash_value)} if you keep the dividends as cash`);
      $("dcPlanRows").innerHTML = "<tr><th>Year</th><th>Shares</th><th>Income, reinvesting</th><th>Worth, reinvesting</th><th>Income, taking the cash</th><th>Worth with the cash</th></tr>" + rows.map(y =>
        `<tr><td>${y.year}</td><td>${shares(y.shares)}</td><td>${money(y.income)}</td><td>${money(y.value)}</td><td>${money(y.cash_income)}</td><td>${money(y.cash_value)}</td></tr>`).join("");
      $("dcPlanOut").hidden = false;
      $("dcPlanMsg").textContent = "";
    } catch (e) {
      if (id === planned) $("dcPlanMsg").textContent = e.message;
    }
  };

  function clear() {
    latest++;
    planned++;
    shown = null;
    $("dcOut").hidden = true;
    $("dcMsg").textContent = hint;
  }

  $("dc").onsubmit = async e => {
    e.preventDefault();
    clear();
    const id = latest;
    $("dcMsg").textContent = "Loading…";
    try {
      const r = await api(`/api/dividend-center/${encodeURIComponent($("dcSymbol").value.trim().toUpperCase())}`);
      if (id !== latest) return;
      shown = r;
      draw(r);
      $("dcMsg").textContent = "";
    } catch (e) {
      if (id === latest) $("dcMsg").textContent = e.message;
    }
  };

  let width = 0;
  new ResizeObserver(() => {
    if (!shown?.pays || $("dcChart").clientWidth === width) return;
    width = $("dcChart").clientWidth;
    drawChart();
  }).observe($("dcChart"));

  addClear($("dc").querySelector("button"), $("dcOut"), $("dcMsg"), clear);
  $("dcSymbol").oninput = clear;
  $("dcSymbol").value = $("symbol").value;
  $("search").addEventListener("submit", () => {
    clear();
    $("dcSymbol").value = $("symbol").value;
  });

  const button = Object.assign(document.createElement("button"), {id: "stockDividends", textContent: "See its dividends", className: "plain"});
  function openCenter(symbol) {
    $("dcSymbol").value = symbol;
    goToTab("research");
    section.scrollIntoView({behavior: "smooth"});
    $("dc").requestSubmit();
  }
  button.onclick = () => openCenter(current);
  $("stockTest").parentElement.append(button);

  // A short version on the company's page in the Workspace tab, see company.js
  (window.companySections ||= []).push({id: "dividends", title: "Dividends", order: 54, async show(box, symbol) {
    const r = await api(`/api/dividend-center/${encodeURIComponent(symbol)}`);
    const source = `Source: Yahoo Finance, downloaded ${new Date(r.checked_at * 1000).toLocaleString()}.`;
    if (!r.pays) {
      box.innerHTML = `<p class="dim">${safe(r.symbol)} has never paid a dividend, as far as Yahoo knows. ${source}</p>`;
      return;
    }
    const s = r.score;
    box.innerHTML = `<div class="dcStats">${paysHtml(r)}${s && s.score !== null ? stat("Can it keep paying?", `${s.score} out of 100`, `${s.label}, by a rule of thumb`) : ""}</div><p>${nextText(r)}</p>
      <h3>Growth of the dividend</h3><div class="dcStats">${growthHtml(r)}</div><p class="dim">${source}</p>`;
    const more = Object.assign(document.createElement("button"), {type: "button", className: "plain", textContent: "See every dividend and what reinvesting could do"});
    more.onclick = () => openCenter(symbol);
    box.append(more);
  }});
})();
