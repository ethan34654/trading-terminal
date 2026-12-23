// The Scores tab, called Stock Intelligence: a company's scores, what they are based on, and the app's other research next to them, at an
// address such as #intelligence/MSFT. Uses $, api, money, clock, goToTab, watched and latestPortfolio from index.html and the
// helpers of workspace.js. The rules of the scores are in intelligence.py. How much each category counts is kept in this browser.
(() => {
  const {el, button, pct, change, day, grid, row} = workspace;
  const KEYS = ["fundamental", "technical", "valuation", "risk"], EVEN = 50;
  const WEIGHTS = "intelligenceWeights";
  const place = symbol => encodeURIComponent(symbol);
  const dim = (...text) => el("span", {className: "dim"}, ...text);
  const hint = text => el("p", {className: "dim"}, text);
  const points = n => n == null ? "n/a" : String(Math.round(n));
  const words = {className: "words"};
  const wide = (...inside) => el("div", {className: "wide"}, ...inside);

  const style = document.createElement("style");
  style.textContent = `
    #siTop{display:grid;grid-template-columns:minmax(0,1fr);gap:18px;margin-top:14px}
    #siTop[hidden]{display:none}
    #siTop h3{font-size:20px;margin:0}
    .siTotal{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px}
    .siTotal b{font-size:44px;line-height:1;font-weight:600}
    .siCards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:12px}
    .siCard{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:6px;padding:12px}
    .siCard b{font-size:26px;font-weight:600}
    .siCard small{display:block;margin-bottom:12px;color:var(--dim);font-size:12px;line-height:1.35}
    .siBar{height:8px;border-radius:4px;background:var(--line);margin:8px 0;overflow:hidden}
    .siBar i{display:block;height:100%;border-radius:4px;background:#338ced}
    .siCard label{display:block;margin-top:auto;padding-top:10px;border-top:1px solid var(--line)}
    .siCard input{width:100%;margin:6px 0 0;padding:0;accent-color:var(--act)}
    #panel-intelligence summary b{display:inline-block;min-width:110px;font-weight:600}
    #panel-intelligence td.num{white-space:nowrap}
    #panel-intelligence tr.this td{background:var(--bg);font-weight:600}
    #panel-intelligence .waiting{min-height:120px}
    #siPicks{margin-top:10px}
    .siMini{display:grid;grid-template-columns:auto minmax(40px,1fr) auto;gap:6px 12px;align-items:center;max-width:460px}
    .siMini .siBar{margin:0}`;
  document.head.append(style);

  // ---------------------------------------------------------------- how much each category counts
  let weights = Object.fromEntries(KEYS.map(k => [k, EVEN]));
  const readWeights = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(WEIGHTS));
      if (KEYS.every(k => Number.isFinite(saved[k]) && saved[k] >= 0 && saved[k] <= 100)) weights = Object.fromEntries(KEYS.map(k => [k, saved[k]]));
    } catch {}
  };
  readWeights();
  // Only categories with a score take part, so the others share what a missing one would have counted
  function overall(categories) {
    const counted = categories.filter(c => c.score != null && weights[c.key] > 0), sum = counted.reduce((s, c) => s + weights[c.key], 0);
    return sum ? counted.reduce((s, c) => s + c.score * weights[c.key], 0) / sum : null;
  }
  const share = key => {
    const sum = KEYS.reduce((s, k) => s + weights[k], 0);
    return sum ? weights[key] / sum : 0;
  };
  const bar = score => el("div", {className: "siBar"}, el("i", {style: `width:${score ?? 0}%`}));

  // ---------------------------------------------------------------- the page
  const main = el("section", {}, el("h2", {}, "Stock Intelligence"),
    el("p", {}, "One company scored from 0 to 100 on its results, price trend, valuation and risk, with everything each score is based on. The scoring rules are this app's own."));
  const input = el("input", {required: true, placeholder: "Company or ticker", aria: {label: "Company name or ticker to score"}, data: {ticker: ""}});
  const ask = el("form", {className: "row"}, input, el("button", {textContent: "Show scores"}));
  const says = el("div", {className: "says", aria: {role: "status"}}), picks = el("div", {className: "row", id: "siPicks"});
  const top = el("div", {id: "siTop", hidden: true});
  main.append(ask, says, picks, top);
  const rest = el("div", {className: "wsPage", hidden: true});
  $("panel-intelligence").append(el("div", {className: "wsPage"}, main), rest);

  let page = null, latest = 0;    // the company on screen
  ask.onsubmit = e => {
    e.preventDefault();
    const symbol = input.value.trim().toUpperCase();
    if (!/^[A-Z0-9.-]{1,10}$/.test(symbol)) says.textContent = "Pick a company from the list, or type a ticker such as MSFT.";
    else if (location.hash === `#intelligence/${symbol}`) open(symbol);
    else location.hash = `intelligence/${symbol}`;
  };

  function drawPicks() {
    const mine = [...new Set([...(latestPortfolio?.holdings || []), ...watched].filter(s => s.currency === "USD").map(s => s.symbol))].slice(0, 12);
    picks.replaceChildren(...(mine.length ? [dim("Yours:"), ...mine.map(s => button(s, () => location.hash = `intelligence/${s}`))] : []));
  }
  for (const event of ["portfolio", "watchlistchanged"]) document.addEventListener(event, drawPicks);
  drawPicks();

  async function open(symbol) {
    const id = ++latest;
    if (page) page.open = false;
    page = null;
    input.value = symbol;
    top.hidden = rest.hidden = true;
    says.textContent = `Scoring ${symbol}. The first time can take a few seconds…`;
    let scored;
    try {
      scored = await api(`/api/intelligence/${place(symbol)}`);
    } catch (e) {
      if (id === latest) says.textContent = e.message;
      return;
    }
    if (id !== latest) return;
    says.textContent = "";
    page = {symbol, scored, open: true, redraw: []};
    drawTop(page);
    drawRest(page);
    top.hidden = rest.hidden = false;
  }

  function drawTop(page) {
    const {scored, symbol} = page, big = el("b"), note = dim(), shares = {}, sliders = {};
    const update = () => {
      const value = overall(scored.categories), missing = scored.categories.filter(c => c.score == null && weights[c.key] > 0).map(c => c.name.toLowerCase());
      big.textContent = points(value);
      note.textContent = value == null ? "Give a category with a score some weight to get a total." : `out of 100 overall, with your weights${missing.length ? `. There is no ${missing.join(" or ")} score, so the others count for more` : ""}`;
      for (const k of KEYS) {
        shares[k].textContent = pct(share(k), 0);
        sliders[k].value = weights[k];
        sliders[k].setAttribute("aria-valuetext", `${pct(share(k), 0)} of the total`);
      }
      page.redraw.forEach(work => work());
    };
    const changed = () => { localStorage.setItem(WEIGHTS, JSON.stringify(weights)); update(); };
    const cards = scored.categories.map(c => {
      shares[c.key] = el("span");
      sliders[c.key] = el("input", {type: "range", min: 0, max: 100, step: 5, oninput: e => { weights[c.key] = Number(e.target.value); changed(); }});
      return el("div", {className: "siCard"}, el("div", {}, c.name), el("div", {}, el("b", {}, points(c.score)), c.score == null ? "" : dim(" / 100")), bar(c.score),
        el("small", {}, c.score == null ? "Too few figures for a score. The table below says what is missing." : c.about),
        el("label", {}, "Counts for ", shares[c.key], sliders[c.key]));
    });
    const stamp = scored.read ? `, company figures read ${new Date(scored.read).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"})}` : "";
    top.replaceChildren(
      el("div", {}, el("h3", {}, `${scored.name} (${symbol})`), dim([scored.sector, scored.industry].filter(Boolean).join(", "))),
      el("div", {className: "siTotal"}, big, note),
      el("div", {className: "siCards"}, cards),
      el("div", {className: "row"}, button("Count all the same", () => { KEYS.forEach(k => weights[k] = EVEN); changed(); }),
        button("Open research page", () => location.hash = `workspace/${symbol}`), button("Open chart and trade", () => openChart(symbol))),
      el("p", {className: "dim", style: "margin:0"}, `Scores describe the past and the latest closing price. They haven't been tested as a way to pick stocks and don't predict returns. Source: Yahoo Finance. Prices up to the close of ${day(scored.price_day)}${stamp}.`));
    update();
  }

  // ---------------------------------------------------------------- the sections below, each loaded when it comes near the screen
  const parts = [];
  const part = (title, show) => parts.push({title, show});
  function drawRest(page) {
    const load = async (p, body) => {
      const inside = el("div");
      body.replaceChildren(dim("Loading…"));
      try {
        await p.show(inside, page.symbol, page);
        body.replaceChildren(inside);
      } catch (e) {
        body.replaceChildren(el("p", {}, `Couldn't load this at ${clock()}: ${e.message}`), button("Try again", () => load(p, body)));
      }
      body.classList.remove("waiting");
    };
    const shown = new Map();    // section -> its part
    const near = new IntersectionObserver(seen => {
      for (const {isIntersecting, target} of seen) {
        if (!isIntersecting || !page.open) continue;
        near.unobserve(target);
        load(shown.get(target), target.lastChild);
      }
    }, {rootMargin: "300px"});
    rest.replaceChildren(...parts.map(p => {
      const made = el("section", {}, el("h2", {}, p.title), el("div", {className: "waiting"}));
      shown.set(made, p);
      near.observe(made);
      return made;
    }));
  }

  const WRITE = {
    times: n => `${n.toFixed(n < 10 ? 2 : 1)}×`, percent: n => pct(n), change: n => (n > 0 ? "+" : "") + pct(n),
    "small change": n => (n > 0 ? "+" : "") + pct(n, 2), points: n => `${n > 0 ? "+" : ""}${pct(n).replace("%", "")} points`, number: n => n.toFixed(2)
  };
  part("What each score is based on", (box, symbol, page) => {
    for (const c of page.scored.categories) {
      const all = c.measures.reduce((s, m) => s + (m.score == null ? 0 : m.points), 0);
      box.append(el("details", {open: c.key === "fundamental"}, el("summary", {}, el("b", {}, c.name), points(c.score), c.covered < 1 ? dim(`, ${pct(c.covered, 0)} of its points have figures`) : ""),
        wide(grid(["Measure", "Now", "Score", "Part of this category", "How it is scored"], c.measures.map(m => {
          const write = WRITE[m.kind];
          return row([m.name, m.period && dim(m.period)], m.value == null ? ["n/a", dim(m.missing)] : write(m.value), m.score == null ? dim("Left out") : points(m.score),
            m.score == null ? "" : pct(m.points / all, 0), m.rule || `0 at ${write(m.zero_at)}, 100 at ${write(m.full_at)}`);
        }), words))));
    }
    box.append(hint("Between its two ends a measure's score follows a straight line. A figure that is missing is left out, and the others count for more. A loss counts as zero. A category needs figures for half of its points. The limits are choices made for this app, the same for every industry, so compare companies in the same business."));
  });

  const compact = n => n == null ? "n/a" : `${n < 0 ? "−" : ""}${Math.abs(n).toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 1})}`;
  part("Financial performance", async (box, symbol) => {
    const r = await api(`/api/company/${place(symbol)}/statements`), {ends, statements, ratios} = r.years;
    if (!ends.length) return box.append(hint("Yahoo has no yearly statements for it."));
    const rows = Object.fromEntries(statements.flatMap(s => s.rows.map(x => [x.key, x])));
    const order = ends.map((_, i) => ends.length - 1 - i);    // oldest first
    const lines = ["sales", "profit", "free_cash"].filter(k => rows[k]).map(k => row(rows[k].name, ...order.map(i => [compact(rows[k].values[i]), rows[k].year[i] == null ? "" : el("span", {className: "dim"}, change(rows[k].year[i]))])));
    for (const name of ["Operating margin", "Net margin", "Return on equity"]) {
      const found = ratios.find(x => x.name === name);
      if (found) lines.push(row(name, ...order.map(i => found.values[i] == null ? "n/a" : pct(found.values[i]))));
    }
    box.append(wide(grid(["Fiscal year to", ...order.map(i => new Date(ends[i] + "T00:00").toLocaleDateString("en-US", {month: "short", year: "numeric"}))], lines)),
      el("p", {className: "dim", style: "margin-top:10px"}, `In ${r.currency || "the company's currency"}, with the change on the year before. Source: ${r.source}${r.downloaded ? `, read ${day(r.downloaded.slice(0, 10))}` : ""}.`),
      button("Open the full statements", () => {
        $("coSymbol").value = symbol;
        goToTab("research");
        $("coForm").requestSubmit();
        $("co").scrollIntoView();
      }));
  });

  part("If it goes badly or well", async (box, symbol) => {
    const [dcf, targets, all] = await Promise.allSettled([api(`/api/dcf/${place(symbol)}`), api(`/api/company/${place(symbol)}/estimates`), api(`/api/valuation/${place(symbol)}`)]);
    const price = all.value?.price ?? dcf.value?.price ?? targets.value?.targets?.current;
    if (!price) throw new Error(all.reason?.message || "no valuation is available");
    const cell = value => value == null ? "" : [money(value), el("span", {className: "dim"}, `${pct(Math.abs(value / price - 1))} ${value >= price ? "above" : "below"}`)];
    const lines = [], missing = [];
    if (dcf.value) lines.push(row(["Discounted cash flow", dim("This app's bear, base and bull case")], ...["bear", "base", "bull"].map(c => cell(dcf.value.cases.find(x => x.case === c).value))));
    else missing.push(`Discounted cash flow: ${dcf.reason.message}`);
    const t = targets.value?.targets;
    if (t) lines.push(row(["Analysts' price targets", dim(`Lowest, average and highest${t.analysts ? ` of ${t.analysts} analysts` : ""}`)], cell(t.low), cell(t.mean), cell(t.high)));
    else missing.push("Analysts' price targets: Yahoo has none");
    for (const m of all.value?.models || []) {
      const name = workspace.methodName(m.model);
      if (m.model === "dcf" || m.model === "reverse") continue;
      if (m.value == null) missing.push(`${name}: ${m.missing || "no value"}`);
      else lines.push(row([name, dim(m.model === "comparable" ? "Lowest, middle and highest of the multiples" : "With automatic numbers")], cell(m.low), cell(m.value), cell(m.high)));
    }
    if (all.reason) missing.push(`Other methods: ${all.reason.message}`);
    box.append(hint(`What a share could be worth, next to the latest price of ${money(price)}. These estimates don't count toward the valuation score, because they rest on guesses about the future.`),
      lines.length ? wide(grid(["", "Low", "Middle", "High"], lines)) : hint("None of the methods fits this company."),
      ...(missing.length ? [el("p", {className: "dim", style: "margin-top:10px"}, missing.map(m => m.replace(/\.$/, "")).join(". ") + ".")] : []));
  });

  // Different kinds of models from the forecasting lab that only take a moment
  const QUICK = {kind: "price", horizon: 30, years: 5, models: ["bayes", "linear", "kalman", "reversion", "xgboost"]};
  const VERDICT = {better: "Clearly better", worse: "Clearly worse", close: "Too close to call", few: "Too few tests"};
  part("Do the forecasting models agree?", async (box, symbol, page) => {
    const {id} = await api("/api/forecast/runs", {symbol, ...QUICK});
    let now;
    do {
      await new Promise(done => setTimeout(done, 700));
      if (!page.open) return void api(`/api/forecast/runs/${id}`, null, "DELETE").catch(() => {});
      now = await api(`/api/forecast/runs/${id}`);
    } while (!now.result && !now.error);
    if (now.error) throw new Error(now.error);
    const r = now.result, last = r.history.closes.at(-1), models = r.models.filter(m => QUICK.models.includes(m.key));
    const moves = models.map(m => m.path.center.at(-1) / last - 1), rise = moves.filter(x => x > 0).length, better = models.filter(m => m.against === "better").length;
    const sorted = [...moves].sort((a, b) => a - b), middle = sorted.length % 2 ? sorted[(sorted.length - 1) / 2] : (sorted[sorted.length / 2 - 1] + sorted[sorted.length / 2]) / 2;
    if (!models.length) throw new Error("none of the models could run");
    box.append(el("p", {}, `${rise} of ${models.length} models expect a higher price in ${r.horizon} trading days. The middle forecast is `, change(middle), `. In ${r.tests.count} past tests, ${better || "none"} of them clearly beat “${r.against}”${better ? "." : ", so their agreement says little."}`),
      wide(grid(["Model", `Change in ${r.horizon} days`, `Likely range (${Math.round(r.range * 100)}%)`, "Average error in the past", `Against “${r.against}”`],
        models.map((m, i) => row(m.name, change(moves[i]), `${money(m.path.low.at(-1))} to ${money(m.path.high.at(-1))}`, pct(m.test.mae), VERDICT[m.against])), words)),
      el("p", {className: "dim", style: "margin-top:10px"}, `Forecasts don't count toward the scores, and none is guaranteed. From daily prices up to ${day(r.history.dates.at(-1))}.${Object.keys(r.errors).length ? ` Couldn't run: ${Object.keys(r.errors).join(", ")}.` : ""}`),
      button("Open the forecasting lab", () => {
        $("fcSymbol").value = symbol;
        $("fcSymbol").dispatchEvent(new Event("input", {bubbles: true}));
        goToTab("forecast");
        $("fcSymbol").closest("section").scrollIntoView();
      }));
  });

  part("Market regime", async (box, symbol) => {
    const read = s => api("/api/forecast/reports/regimes", {symbol: s, method: "hmm", years: "10"});
    const [own, market] = await Promise.allSettled([read(symbol), read("SPY")]);
    if (own.reason && market.reason) throw own.reason;
    const cells = r => r.value ? r.value.facts.map(f => f[1]) : null, names = (own.value || market.value).facts.map(f => f[0]);
    const mine = cells(own), theirs = cells(market);
    box.append(wide(grid(["", symbol, "US stock market (SPY)"], names.map((name, i) => row(name, mine?.[i] ?? "n/a", theirs?.[i] ?? "n/a")), words)),
      ...[own, market].filter(r => r.reason).map(r => el("p", {className: "dim", style: "margin-top:10px"}, r.reason.message)),
      el("p", {className: "dim", style: "margin-top:10px"}, "A Hidden Markov Model's reading of the past 10 years of prices, or as many as there are. A regime says how prices have been moving. It isn't a signal to buy or sell."));
  });

  part("Next to similar companies", async (box, symbol, page) => {
    const r = await api(`/api/intelligence/${place(symbol)}/peers`), found = r.companies.filter(c => c.categories), failed = r.companies.filter(c => c.problem);
    if (!found.length) return box.append(hint("Yahoo has no list of similar companies for it."));
    const holder = el("div", {className: "wide"});
    const draw = () => {
      const lines = [{...page.scored, self: true}, ...found].map(c => ({...c, total: overall(c.categories)})).sort((a, b) => (b.total ?? -1) - (a.total ?? -1));
      holder.replaceChildren(grid(["Company", "Overall", "Fundamental", "Technical", "Valuation", "Risk"], lines.map(c => {
        const made = row([c.self ? c.symbol : button(c.symbol, () => location.hash = `intelligence/${c.symbol}`, {className: "link", title: "Show its scores"}), dim(c.name)],
          points(c.total), ...KEYS.map(k => points(c.categories.find(x => x.key === k).score)));
        if (c.self) made.className = "this";
        return made;
      })));
    };
    draw();
    page.redraw.push(draw);
    box.append(holder, el("p", {className: "dim", style: "margin-top:10px"}, `The largest other companies in ${r.industry || "the same industry"} on Yahoo, by the same rules and your weights, highest first.${failed.length ? ` Left out: ${failed.map(f => `${f.symbol} (${f.problem})`).join(", ")}.` : ""}`));
  });

  part("Fit with your portfolio", async (box, symbol) => {
    const r = await api(`/api/intelligence/${place(symbol)}/portfolio`);
    if (r.owned) box.append(el("p", {}, `It is ${pct(r.owned)} of your account now.`));
    if (r.together == null && !r.stocks.length) return box.append(hint(Object.keys(r.left_out).length ? "Your other stocks have too few past prices to compare with." : `You own no ${r.owned ? "other " : ""}stocks yet, so there is nothing to compare it with.`));
    const how = r.together > 0.7 ? "It moved much like your other stocks, so it would spread your risk little." : r.together > 0.4 ? "It moved partly with your other stocks." : "It moved mostly on its own, so it would spread your risk more.";
    box.append(...(r.together == null ? [] : [el("p", {}, `Correlation with your other stocks together: ${r.together.toFixed(2)}. ${how}`)]),
      wide(grid(["Your stock", "Part of your account", "Correlation"], r.stocks.map(s => row(s.symbol, pct(s.part), s.with.toFixed(2))))),
      el("p", {className: "dim", style: "margin-top:10px"}, `Daily returns from ${day(r.from)} to ${day(r.to)}. 1 means they moved together, 0 that they had nothing to do with each other. Correlations often rise in a crash.${Object.entries(r.left_out).map(([s, why]) => ` ${s} is left out, because ${why}.`).join("")}`));
  });

  // ---------------------------------------------------------------- the scores in other places
  // Rows with a bar for each category, for the company page and the dashboard
  function mini(scored) {
    readWeights();
    const line = (name, score) => [el("span", {}, name), bar(score), el("span", {}, points(score))];
    return el("div", {className: "siMini"}, line("Overall", overall(scored.categories)), scored.categories.flatMap(c => line(c.name, c.score)));
  }
  (window.companySections ||= []).push({id: "scores", order: 45, title: "Stock Intelligence scores", short: "Scores", async show(box, symbol) {
    const scored = await api(`/api/intelligence/${place(symbol)}`);
    box.append(mini(scored), el("p", {className: "dim", style: "margin-top:12px"}, `Out of 100, by this app's own rules and your weights. Higher valuation and risk scores mean cheaper and steadier. Not a prediction. Prices up to ${day(scored.price_day)}.`),
      button("See what they are based on", () => location.hash = `intelligence/${symbol}`));
  }});
  (window.dashboardWidgets ??= []).push({id: "intelligence", name: "Stock Intelligence", group: "Stocks", size: [4, 7], stock: true,
    open: stock => location.hash = `intelligence/${stock}`,
    async draw(box, {stock, get}) {
      const scored = await get(`/api/intelligence/${place(stock)}`);
      box.replaceChildren(mini(scored));
      return `This app's own scores out of 100, from Yahoo figures and prices up to ${day(scored.price_day)}`;
    }});

  // ---------------------------------------------------------------- the address
  function follow() {
    const [tab, wanted] = location.hash.slice(1).split("/");
    if (tab !== "intelligence") return;
    if (/^[A-Z0-9.-]{1,10}$/.test(wanted || "")) {
      if (wanted === page?.symbol) return;
      open(wanted);
      if (main.getBoundingClientRect().top < 0) $("panels").scrollIntoView();
    } else if (page) history.replaceState(null, "", `#intelligence/${page.symbol}`);    // back from another tab
  }
  addEventListener("hashchange", follow);
  follow();
})();
