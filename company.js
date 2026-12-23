// The research page of one company, at an address such as #workspace/MSFT. Uses $, api, money, accountMoney, tone, clock, openChart, goToTab,
// watched, changeWatchlist and latestPortfolio from index.html, savedItems from bookmarks.js and the helpers of workspace.js.
//
// Another script can add a section to the page, whether it loads before or after this file:
//
//   (window.companySections ||= []).push({
//     id: "dividends", title: "Dividends", order: 55,    // order decides its place, see the numbers below. short: a shorter title for the links
//     async show(box, symbol, page) { box.textContent = (await api(`/api/dividends/${encodeURIComponent(symbol)}`)).text; }
//   });
//
// show is called once each time a company is opened, when its section comes near the screen. box is a new, empty element,
// so a slow reply can't end up under another company. If show throws, the page says so and offers to try again.
// page.saved: what the person saved. page.stock: a promise of /api/stock. page.on(name, work): calls work(page) after
// "saved", "prices" or "portfolio" changed, until another company is opened.
(() => {
  const {el, button, pct, change, day, grid, row, picker, remover, form, autosave, asSaved, methodName, logRow, addTemplate, home} = workspace;
  const sections = window.companySections ||= [];
  const place = symbol => encodeURIComponent(symbol);
  const dim = (...text) => el("span", {className: "dim"}, ...text);
  const hint = text => el("p", {className: "dim"}, text);

  const style = document.createElement("style");
  style.textContent = `
    #coHead h2{font-size:22px;margin:0}
    #coHead .price{font-size:24px;font-weight:600;margin-right:8px}
    #coHead label.pick{white-space:nowrap}
    #coHead .row{margin-top:10px}
    #coLinks{position:sticky;top:var(--tabs);z-index:4;flex-wrap:nowrap;gap:6px 15px;overflow-x:auto;background:var(--bg);padding:10px 0;margin:-6px 0}
    #coLinks button{flex:none}
    #panels #coSections section{scroll-margin-top:calc(var(--tabs) + 52px)}
    #coSections,.coTwo{display:grid;grid-template-columns:minmax(0,1fr);gap:16px}
    #coSections .waiting{min-height:140px}
    .coTwo{gap:24px;margin-bottom:14px}
    @media (min-width:760px){.coTwo{grid-template-columns:repeat(2,minmax(0,1fr))}}
    .coTwo>div{border-top:3px solid var(--line);padding-top:8px}
    .coTwo>.for{border-color:var(--up)}.coTwo>.against{border-color:var(--down)}
    .coTwo h3{margin-top:0}
    .coTwo article{padding:10px 0;border-bottom:1px solid var(--line)}
    .coTwo article div:first-child{white-space:pre-wrap;overflow-wrap:anywhere}
    .coTwo article.wrong div:first-child{color:var(--dim);text-decoration:line-through}
    .coTwo article .row{margin-top:6px}
    .coTwo form{margin-top:10px}
    .coFacts{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(170px,42%),1fr));gap:14px 24px;margin:0}
    .coFacts dt{color:var(--dim)}.coFacts dd{margin:0;font-size:18px;font-weight:600}
    .coFacts small{display:block;font-size:12px;font-weight:400;color:var(--dim)}
    .coEvent{display:grid;grid-template-columns:96px minmax(0,1fr) auto;gap:2px 14px;padding:9px 0;border-bottom:1px solid var(--line)}
    .coEvent a{color:var(--text)}
    .coEvent>div{overflow-wrap:anywhere}
    #coSections td.differs{font-weight:600;box-shadow:inset 2px 0 var(--act)}
    #coSections label.box{display:grid;gap:4px;color:var(--dim)}
    #coSections label.box input{color:var(--text)}
    #coSections form.boxes{align-items:end}`;
  document.head.append(style);

  const box = el("div", {className: "wsPage", id: "wsCompany", hidden: true});
  $("panel-workspace").append(box);
  let page = null;    // the company on screen

  // ---------------------------------------------------------------- the page itself
  function newPage(symbol, saved, info) {
    const listeners = {};
    const made = {
      symbol, saved, info, prices: null, open: true,
      stock: api(`/api/stock/${place(symbol)}`),
      on(name, work) { (listeners[name] ||= []).push(work); },
      tell(name) { (listeners[name] || []).forEach(work => work(made)); },
      // After saving something: the server answers with all that is saved about the company
      update(now) {
        made.saved = now;
        made.tell("saved");
      },
      async save(what, body, method) { made.update(await api(`/api/workspace/${what}`, body, method)); },
      async loadPrices() {
        try {
          made.prices = await api(`/api/workspace/company/${place(symbol)}/prices`);
        } catch (e) {
          made.prices = {error: e.message};
        }
        if (made.open) made.tell("prices");
      }
    };
    made.stock.catch(() => {});    // each section that needs it says so itself
    return made;
  }

  let latest = 0;
  async function open(symbol) {
    const id = ++latest;
    if (page) page.open = false;
    page = null;
    home.hidden = true;
    box.hidden = false;
    box.replaceChildren(el("section", {}, el("p", {className: "dim"}, `Opening ${symbol}…`)));
    let saved, info;
    try {
      [saved, info] = await Promise.all([api(`/api/workspace/company/${place(symbol)}`), workspace.info()]);
    } catch (e) {
      if (id === latest) box.replaceChildren(el("section", {}, back(), el("p", {}, `Couldn't open ${symbol}: ${e.message}`), button("Try again", () => open(symbol))));
      return;
    }
    if (id !== latest) return;
    const made = page = newPage(symbol, saved, info);
    const list = [...sections].sort((a, b) => a.order - b.order);
    const holder = el("div", {id: "coSections"});
    const links = el("div", {id: "coLinks", className: "jump", aria: {role: "navigation", label: "Sections of this page"}},
      list.map(s => el("button", {type: "button", textContent: s.short || s.title, onclick: () => $(`co-${s.id}`).scrollIntoView()})));
    box.replaceChildren(head(made), links, holder);
    const show = async (section, body) => {
      const target = el("div", {}, dim("Loading…"));
      const inside = el("div");
      body.replaceChildren(target);
      try {
        await section.show(inside, symbol, made);
        body.replaceChildren(inside);
      } catch (e) {
        target.replaceChildren(el("p", {}, `Couldn't load this at ${clock()}: ${e.message}`), button("Try again", () => show(section, body)));
      }
      body.classList.remove("waiting");
    };
    const near = new IntersectionObserver(seen => {
      for (const {isIntersecting, target} of seen) {
        if (!isIntersecting) continue;
        near.unobserve(target);
        show(target.section, target.lastChild);
      }
    }, {rootMargin: "300px"});
    for (const section of list) {
      const made = el("section", {id: `co-${section.id}`}, el("h2", {}, section.title), el("div", {className: "waiting"}));
      made.section = section;
      holder.append(made);
      near.observe(made);
    }
    // A ticker that doesn't exist gets no page to write on, but what you saved about a company that is gone stays open
    made.on("prices", ({prices, saved}) => {
      if (prices.unknown && !saved.saved) box.replaceChildren(el("section", {}, back(), el("p", {style: "margin-top:12px"}, `There is no page for ${symbol}: ${prices.error}`)));
    });
    made.loadPrices();
  }

  const back = () => button("All companies", () => { goingHome = true; location.hash = "workspace"; });

  function head(page) {
    const {symbol} = page;
    const name = el("h2", {}, page.saved.name ? `${page.saved.name} (${symbol})` : symbol), kind = dim(), price = el("div", {style: "margin-top:6px"}, "Loading the price…");
    const says = el("div", {className: "says", aria: {role: "status"}});
    page.stock.then(s => {
      name.textContent = s.name === symbol ? symbol : `${s.name} (${symbol})`;
      kind.textContent = s.kind;
    }, () => {});
    const attempt = async work => {
      says.textContent = "";
      try {
        await work();
      } catch (e) {
        says.textContent = `Couldn't save it: ${e.message}`;
      }
    };
    const change_ = body => attempt(() => page.save(`company/${place(symbol)}`, body, "PUT"));

    const watch = button("Add to watchlist", async () => {
      watch.disabled = true;
      await changeWatchlist("Adding…", async () => {
        watched.push(await api("/api/watchlist", {symbol}));
        return `Added ${symbol}`;
      });
      if (!isWatched()) says.textContent = $("watchMsg").textContent;
      drawWatch();
    });
    const isWatched = () => watched.some(w => w.symbol === symbol);
    const drawWatch = () => { watch.disabled = isWatched(); watch.textContent = isWatched() ? "On your watchlist" : "Add to watchlist"; };
    drawWatch();

    const category = picker([["", "None"], ...page.info.categories], page.saved.category, "Category", () => change_({category: category.value}));
    const folders = el("div", {className: "row"});
    const drawFolders = async () => {
      page.info = await workspace.info();
      folders.replaceChildren("Folders:", ...(page.info.folders.length ? page.info.folders.map(f => {
        const tick = el("input", {type: "checkbox", checked: page.saved.folders.includes(f.id),
          onchange: () => change_({folders: tick.checked ? [...page.saved.folders, f.id] : page.saved.folders.filter(x => x !== f.id)})});
        return el("label", {className: "pick"}, tick, ` ${f.name}`);
      }) : [dim("none yet. Make one under All companies.")]));
    };
    drawFolders();
    const forget = remover("Remove this research", "Remove everything saved here. Trades and the watchlist stay", async () => {
      await api(`/api/workspace/company/${place(symbol)}`, null, "DELETE");
      goingHome = true;
      location.hash = "workspace";
    });
    const drawSaved = () => {
      forget.hidden = !page.saved.saved;
      category.value = page.saved.category;
      drawFolders();
    };
    drawSaved();
    page.on("saved", drawSaved);
    page.on("prices", ({prices: p}) => {
      price.replaceChildren(...(p.error ? [`No price: ${p.error}`]
        : [el("span", {className: "price"}, money(p.price, p.currency)), ...(p.percent == null ? [] : [change(p.percent), " since the previous close. "]), dim(`Price from ${day(p.day)}, read from Yahoo at ${clock()}`)]));
    });
    return el("section", {id: "coHead"}, el("div", {className: "row listHead", style: "margin-top:0"}, name, back()), kind, price,
      el("div", {className: "row"}, button("Open chart and trade", () => openChart(symbol)), watch, el("label", {}, "Category ", category)), folders, says, forget);
  }

  // ---------------------------------------------------------------- sections
  const add = (order, id, title, show, short) => sections.push({order, id, title, show, short});

  add(10, "position", "Your position", async (box, symbol, page) => {
    let inside = null;    // what the funds you own hold of it
    const draw = () => {
      if (!latestPortfolio) return box.replaceChildren(hint("Your portfolio hasn't loaded yet."));
      const h = latestPortfolio.holdings.find(h => h.symbol === symbol), {total} = latestPortfolio;
      const fact = (name, value, note) => el("div", {}, el("dt", {}, name), el("dd", {}, value, note && el("small", {}, note)));
      const funds = inside && inside.part > 0 ? hint(`Funds you own hold about ${accountMoney(inside.part)} more of it (${inside.names.join(", ")}). Together that is ${pct((inside.part + (h?.value || 0)) / total)} of your account.`) : "";
      box.replaceChildren(...(h ? [el("dl", {className: "coFacts"},
        fact("Shares", h.qty.toLocaleString("en-US"), `Average cost ${accountMoney(h.avg)}`),
        fact("Value", accountMoney(h.value), `At ${accountMoney(h.price)}`),
        fact("Part of your account", pct(h.value / total), `Of ${accountMoney(total)}`),
        fact("Unrealized profit", el("span", {className: tone(h.pnl)}, accountMoney(h.pnl)), `${pct(h.price / h.avg - 1)} against your cost, without dividends`))]
        : [hint("You don't own any shares of it.")]), ...(funds ? [el("div", {style: "margin-top:12px"}, funds)] : []));
    };
    draw();
    page.on("portfolio", draw);
    if (latestPortfolio?.holdings.length) api("/api/xray").then(x => {
      const found = x.companies.find(c => c.name === symbol);
      const from = Object.entries(found?.from || {}).filter(([s]) => s !== symbol);
      inside = {part: from.reduce((sum, [, value]) => sum + value, 0), names: from.map(([s]) => s)};
      draw();
    }, () => {});    // the shares you own directly are still right
  }, "Position");

  const STATES = [["open", "Still open"], ["held up", "Held up"], ["proved wrong", "Proved wrong"]];
  add(20, "thesis", "Investment thesis", async (box, symbol, page) => {
    const thesis = el("textarea", {value: page.saved.thesis, maxLength: 5000, placeholder: "In a few sentences: why would you own it, or not?", aria: {label: "Your thesis"}});
    const says = el("div", {className: "says", aria: {role: "status"}});
    autosave([thesis], says, () => page.save(`company/${place(symbol)}`, {thesis: thesis.value}, "PUT"));
    const side = (key, title, placeholder) => {
      const list = el("div"), text = el("textarea", {required: true, maxLength: 1000, placeholder, style: "min-height:60px", aria: {label: placeholder}});
      const draw = () => {
        const mine = page.saved.arguments.filter(a => a.side === key);
        list.replaceChildren(...(mine.length ? mine.map(a => {
          const state = picker(STATES, a.state, `How this argument turned out: ${a.text}`, async () => {
            try {
              await page.save(`arguments/${a.id}`, {state: state.value}, "PUT");
            } catch (e) {
              state.value = a.state;
              says.textContent = `Couldn't save it: ${e.message}`;
            }
          });
          return el("article", {className: a.state === "proved wrong" ? "wrong" : ""}, el("div", {}, a.text),
            el("div", {className: "row"}, dim(day(a.created)), state, remover("Remove", "Remove this argument", () => page.save(`arguments/${a.id}`, null, "DELETE"), `Remove argument: ${a.text}`)));
        }) : [hint("None yet.")]));
      };
      draw();
      page.on("saved", draw);
      return el("div", {className: key}, el("h3", {}, title), list, ...form([text, el("button", {className: "plain", textContent: "Add argument"})], async () => {
        await page.save(`company/${place(symbol)}/arguments`, {side: key, text: text.value.trim()});
        text.value = "";
      }));
    };
    box.append(thesis, says, el("div", {className: "coTwo"}, side("for", "Bullish arguments", "A reason it could do well"), side("against", "Bearish arguments", "A reason it could do badly")),
      hint("Come back after an earnings report and mark which arguments held up."));
  }, "Thesis");

  const labelled = (text, input) => el("label", {className: "box"}, text, input);
  add(30, "targets", "Your price targets", async (box, symbol, page) => {
    const list = el("div", {className: "wide"});
    const progress = t => {
      const p = page.prices?.targets?.[t.id];
      if (!p) return dim(page.prices ? "No price right now" : "…");
      if (p.reached) return [el("span", {className: "up"}, `Reached on ${day(p.reached)}`), p.late && dim("After your date")];
      const left = `${pct(Math.abs(p.gap))} ${p.gap >= 0 ? "above" : "below"} the price`;
      return p.late ? ["Not reached by your date", dim(left)] : left;
    };
    const draw = () => list.replaceChildren(...(page.saved.targets.length ? [grid(["Target", "Set on", "Price then", "By", "Now", "Note", ""], page.saved.targets.map(t => {
      const p = page.prices?.targets?.[t.id];    // in today's shares, after any split
      return row(money(p?.target ?? t.target, page.prices?.currency), day(t.created), money(p?.start ?? t.price, page.prices?.currency), t.due ? day(t.due) : "No date", progress(t), el("div", {className: "text"}, t.note),
        remover("Remove", "Remove it", () => page.save(`targets/${t.id}`, null, "DELETE"), `Remove target ${money(t.target, page.prices?.currency)}`));
    }), {className: "words"})] : [hint("None yet. A target can be above the price, such as where you would sell, or below it, such as where you would buy.")]));
    const target = el("input", {type: "number", required: true, min: 0.0001, step: "any", placeholder: "Price", style: "width:120px"});
    const due = el("input", {type: "date"});
    const note = el("input", {maxLength: 500, placeholder: "What it is based on"});
    draw();
    page.on("saved", draw);
    page.on("prices", draw);
    box.append(list, ...form([labelled("Target price", target), labelled("By (optional)", due), labelled("Note (optional)", note), el("button", {textContent: "Save target"})], async () => {
      await page.save(`company/${place(symbol)}/targets`, {target: Number(target.value), due: due.value || null, note: note.value});
      target.value = due.value = note.value = "";
      page.loadPrices();
    }, {className: "row boxes", style: "margin-top:12px"}),
      hint("To get a message when the price is reached, add a smart alert on the Trade tab too. Targets are adjusted for stock splits."));
  }, "Targets");

  add(40, "valuation", "Valuation", async (box, symbol, page) => {
    const now = el("div"), history = el("div"), compared = el("div"), says = el("div", {className: "says", aria: {role: "status"}});
    const ticked = new Set();
    const result = v => {
      const p = page.prices?.valuations?.[v.id];
      return v.value == null ? v.result : money(p?.value ?? v.value, page.prices?.currency);
    };
    const priceThen = v => money(page.prices?.valuations?.[v.id]?.price ?? v.price, page.prices?.currency);
    const against = v => {
      const p = page.prices, value = p?.valuations?.[v.id]?.value;
      return value == null || !p.price ? "" : [`${pct(Math.abs(value / p.price - 1))} ${value >= p.price ? "above" : "below"}`];
    };

    // The saved ones next to each other, with the numbers that differ marked
    function compare() {
      const chosen = page.saved.valuations.filter(v => ticked.has(v.id)).reverse();
      if (chosen.length < 2) return compared.replaceChildren(page.saved.valuations.length > 1 ? hint("Tick two or more to compare what they assumed.") : "");
      const names = [...new Set(chosen.flatMap(v => v.assumptions.map(([name]) => name)))];
      const line = (name, cells, mark = true) => {
        const differ = mark && new Set(cells).size > 1;
        return el("tr", {}, el("td", {}, name), cells.map(c => el("td", {className: differ ? "differs" : ""}, c)));
      };
      compared.replaceChildren(el("h3", {}, "Side by side, oldest first"), el("div", {className: "wide"}, grid(["", ...chosen.map(v => `${v.method}, ${day(v.created)}`)], [
        line("Result", chosen.map(result), false), line("Price then", chosen.map(priceThen), false),
        ...names.map(name => line(name, chosen.map(v => v.assumptions.find(([n]) => n === name)?.[1] ?? "Not used")))], {className: "words"})), hint("The marked numbers are the ones that differ."));
    }
    function draw() {
      const {valuations} = page.saved;
      for (const id of ticked) if (!valuations.some(v => v.id === id)) ticked.delete(id);
      history.replaceChildren(el("h3", {}, "Your saved valuations"), ...(valuations.length ? [el("div", {className: "wide"}, grid(["Compare", "Date", "Method", "Value per share", "Price then", "Against the price now", "Note", ""], valuations.map(v =>
        row(el("input", {type: "checkbox", checked: ticked.has(v.id), aria: {label: `Compare ${v.method} from ${day(v.created)}`}, onchange: e => { ticked[e.target.checked ? "add" : "delete"](v.id); compare(); }}),
          day(v.created), v.method, result(v), priceThen(v), against(v), el("div", {className: "text"}, v.note),
          remover("Remove", "Remove it", () => page.save(`valuations/${v.id}`, null, "DELETE"), `Remove ${v.method} from ${day(v.created)}`))), {className: "words"}))]
        : [hint("None yet. Save one from the table above, or work with your own numbers in the calculators and save it there.")]));
      compare();
    }
    draw();
    page.on("saved", draw);
    page.on("prices", draw);
    box.append(now, says, history, compared);

    const open = button("Use your own numbers in the calculators", () => {
      $("valSymbol").value = symbol;
      $("valSymbol").dispatchEvent(new Event("input", {bubbles: true}));    // clears the last company's numbers
      goToTab("research");
      $("val").closest("section").scrollIntoView();
      $("val").requestSubmit();
    });
    now.append(dim("Working out every method. The first time can take a few seconds…"));
    api(`/api/valuation/${place(symbol)}`).then(all => {
      const save = m => {
        const made = button("Save", async () => {
          made.disabled = true;
          says.textContent = "";
          try {
            const reply = m.model === "dcf" ? await api(`/api/dcf/${place(symbol)}`) : m;
            await page.save(`company/${place(symbol)}/valuations`, asSaved({model: m.model, price: reply.price ?? all.price, reply}, ""));
            says.textContent = `Saved ${methodName(m.model)}`;
            page.loadPrices();
          } catch (e) {
            says.textContent = `Couldn't save it: ${e.message}`;
          }
          made.disabled = false;
        }, {aria: {label: `Save ${methodName(m.model)}`}});
        return made;
      };
      now.replaceChildren(el("div", {className: "wide"}, grid(["Method, with automatic numbers", "Value per share", "Against the price", ""], all.models.map(m => m.missing ? row(methodName(m.model), "n/a", dim(m.missing), "")
        : m.model === "reverse" ? row(methodName(m.model), m.implied == null ? "No growth rate fits" : `Needs ${pct(m.implied)} sales growth`, "", save(m))
        : row(methodName(m.model), m.value == null ? "n/a" : money(m.value), m.upside == null ? "" : `${pct(Math.abs(m.upside))} ${m.upside >= 0 ? "above" : "below"}`, m.value == null ? "" : save(m))), {className: "words"})),
        el("p", {className: "dim", style: "margin-top:10px"}, `Estimates for learning, compared with ${money(all.price)}. The methods often disagree, and the gap shows how uncertain a value is.`), open);
    }, e => now.replaceChildren(hint(`No automatic valuation: ${e.message}`)));
  });

  const short = n => n.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 2});
  const WRITE = {
    times: n => `${n.toFixed(n < 10 ? 2 : 1)}×`, percent: n => pct(n), "small percent": n => pct(n, 2), change: n => (n > 0 ? "+" : "") + pct(n),
    money, "big money": (n, currency) => `${currencySign(currency)}${short(n)}`, count: short, number: n => n.toFixed(2)
  };
  add(50, "figures", "Key figures", async (box, symbol, page) => {
    const s = await page.stock.catch(() => page.stock = api(`/api/stock/${place(symbol)}`));    // a second try after a failed first one
    for (const g of s.groups) box.append(el("h3", {}, g.name), el("dl", {className: "coFacts"}, g.facts.map(f => el("div", {}, el("dt", {}, f.name),
      el("dd", {}, f.value === null ? dim("n/a") : WRITE[f.kind](f.value, s.currency), el("small", {}, f.value === null ? f.missing : f.period))))));
    if (s.about) box.append(el("details", {style: "margin-top:14px"}, el("summary", {}, s.fund ? "What the fund does" : "What the company does"), el("p", {}, s.about)));
    box.append(hint(s.company_missing ? "Yahoo's company figures are unavailable right now, so only prices are shown." : `Source: Yahoo Finance, read at ${clock()}. Figures can have gaps or mistakes.`));
  }, "Figures");

  // Quick ones from the forecasting lab, tested on the past two years like every forecast there
  const QUICK = {kind: "price", horizon: 30, years: 2, models: ["ets", "bayes"]};
  add(60, "forecast", "Forecast", async (box, symbol, page) => {
    const out = el("div"), says = el("div", {className: "says", aria: {role: "status"}});
    const lab = button("Open the forecasting lab", () => {
      goToTab("forecast");
      $("fcSymbol").value = symbol;
      $("fcSymbol").dispatchEvent(new Event("input", {bubbles: true}));
      $("fcSymbol").closest("section").scrollIntoView();
    });
    const run = button(`Forecast the next ${QUICK.horizon} trading days`, async () => {
      run.disabled = true;
      says.textContent = "Getting past prices…";
      try {
        const {id} = await api("/api/forecast/runs", {symbol, ...QUICK});
        let now;
        do {
          await new Promise(done => setTimeout(done, 700));
          if (!page.open) return api(`/api/forecast/runs/${id}`, null, "DELETE").catch(() => {});
          now = await api(`/api/forecast/runs/${id}`);
          if (now.progress.name) says.textContent = `Testing the models on past prices: ${Math.round(now.progress.part * 100)}%`;
        } while (!now.result && !now.error);
        if (now.error) throw new Error(now.error);
        draw(now.result);
        says.textContent = "";
      } catch (e) {
        says.textContent = e.message;
      }
      run.disabled = false;
    });
    const VERDICT = {better: "Clearly better", worse: "Clearly worse", close: "Too close to call", few: "Too few tests"};
    function draw(r) {
      const last = r.history.closes.at(-1), better = r.models.filter(m => m.against === "better");
      out.replaceChildren(el("p", {}, r.tests.count < r.min_tests ? `Only ${r.tests.count} past tests fit in this period, too few to tell skill from luck. Read these as possibilities and not as predictions.` : better.length ? `${better.map(m => m.name).join(" and ")} clearly beat “${r.against}” in ${r.tests.count} past tests.`
        : `No model clearly beat “${r.against}” in ${r.tests.count} past tests, so read these as possibilities and not as predictions.`),
        el("div", {className: "wide"}, grid(["Model, best first", `Price in ${r.horizon} days`, "Change", `Likely range (${Math.round(r.range * 100)}%)`, "Average error in the past", `Against “${r.against}”`], r.models.map(m => {
          const [center, low, high] = ["center", "low", "high"].map(part => m.path[part].at(-1));
          return row(m.name, money(center), change(center / last - 1), `${money(low)} to ${money(high)}`, pct(m.test.mae), m.against ? VERDICT[m.against] : "The bar to beat");
        }), {className: "words"})), el("p", {className: "dim", style: "margin-top:10px"}, `Calculated at ${clock()} from daily prices up to ${day(r.history.dates.at(-1))}. No forecast is guaranteed.`));
    }
    box.append(out, el("div", {className: "row"}, run, lab), says, hint("This compares two quick models with simple guesses. The lab has every model."));
  });

  add(70, "news", "News and events", async (box, symbol) => {
    const FIRST = 12;
    const r = await api(`/api/workspace/company/${place(symbol)}/events`);
    const line = e => {
      const title = e.url ? el("a", {href: e.url, target: "_blank", rel: "noopener noreferrer"}, e.title) : e.title;    // events.py only lets http and https links through
      const more = [savedItems.kinds[e.kind], e.kind === "news" && `Source: ${e.source}`, e.detail].filter(Boolean).join(" · ");
      return el("div", {className: "coEvent"}, el("div", {}, day(e.time.slice(0, 10))), el("div", {}, title, el("div", {className: "dim"}, more)),
        savedItems.button({key: e.key, kind: e.kind, about: e.about, title: e.title, source: e.source, url: e.url, time: e.time}));
    };
    const coming = r.events.filter(e => e.coming).reverse(), past = r.events.filter(e => !e.coming);
    if (coming.length) box.append(el("h3", {style: "margin-top:0"}, "Coming up"), ...coming.map(line));
    box.append(el("h3", {}, "News and past events"), ...(past.length ? past.slice(0, FIRST).map(line) : [hint("None in the past year.")]));
    if (past.length > FIRST) {
      const more = button(`Show all ${past.length}`, () => more.replaceWith(...past.slice(FIRST).map(line)), {style: "margin-top:10px"});
      box.append(more);
    }
    const missing = r.failed.flatMap(f => f.what);
    box.append(el("p", {className: "dim", style: "margin-top:10px"}, (missing.length ? `Yahoo didn't give the ${missing.join(", ")}. ` : "") + "Source: Yahoo Finance. Saved items and their notes are in the News tab."));
  }, "News");

  add(80, "memos", "Memos", async (box, symbol, page) => {
    const list = el("div"), boxes = new Map();    // by memo id, so a memo being written is never drawn again
    function memoBox(memo) {
      let seen = memo.updated;
      const title = el("input", {value: memo.title, maxLength: 200, className: "grow", placeholder: "Title", aria: {label: "Title of the memo"}});
      const body = el("textarea", {value: memo.body, maxLength: 200000, style: "min-height:260px", aria: {label: "Memo"}});
      const says = el("div", {className: "says", aria: {role: "status"}});
      const name = el("span"), when = dim();
      const label = () => { name.textContent = title.value.trim() || "Untitled memo"; when.textContent = `  Started ${day(memo.created)}, changed ${day(seen)}`; };
      const saving = autosave([title, body], says, async () => {
        seen = (await api(`/api/workspace/memos/${memo.id}`, {title: title.value, body: body.value, seen}, "PUT")).updated;
        label();
      });
      label();
      const template = button("Save as template", async () => {
        try {
          await addTemplate(title.value.trim().slice(0, 80) || "My template", body.value.slice(0, 20000));
          says.textContent = "Saved. You can change it under Memo templates, on the page with all companies.";
        } catch (e) {
          says.textContent = `Couldn't save the template: ${e.message}`;
        }
      });
      return el("details", {}, el("summary", {}, name, when), el("div", {className: "row", style: "margin-bottom:8px"}, title, template,
        remover("Remove", "Remove this memo", async () => { await page.save(`memos/${memo.id}`, null, "DELETE"); saving.drop(); }, "Remove memo")), body, says);
    }
    const draw = () => {
      list.replaceChildren(...(page.saved.memos.length ? page.saved.memos.map(m => {
        if (!boxes.has(m.id)) boxes.set(m.id, memoBox(m));
        return boxes.get(m.id);
      }) : [hint("None yet. Memos save by themselves while you type.")]));
    };
    const templates = () => [["", "Empty memo"], ...page.info.templates.map(t => [t.id, t.name])];
    const from = picker(templates(), page.info.templates[0]?.id ?? "", "Start from a template");
    from.onfocus = async () => {    // one may have been added since
      page.info = await workspace.info();
      const {value} = from;
      from.replaceChildren(...templates().map(([id, name]) => new Option(name, id)));
      from.value = value;
      if (from.selectedIndex < 0) from.value = "";
    };
    draw();
    page.on("saved", draw);
    box.append(list, ...form([from, el("button", {textContent: "New memo"})], async () => {
      const template = page.info.templates.find(t => String(t.id) === from.value);
      const stock = await page.stock.catch(() => null), today = new Date().toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
      const price = page.prices?.price ?? stock?.price;
      const words = {company: stock?.name || page.saved.name || symbol, ticker: symbol, date: today, price: price ? money(price, page.prices?.currency) : "unknown"};
      const before = new Set(page.saved.memos.map(m => m.id));
      await page.save(`company/${place(symbol)}/memos`, {title: `${template?.name || "Memo"}, ${today}`, body: (template?.body || "").replace(/\{(company|ticker|date|price)\}/g, (_, word) => words[word])});
      const added = boxes.get(page.saved.memos.find(m => !before.has(m.id)).id);
      added.open = true;
      added.querySelector("textarea").focus();
    }, {style: "margin-top:12px"}));
  });

  add(90, "decisions", "Decisions and trades", async (box, symbol, page) => {
    const list = el("div", {className: "scroll", tabIndex: 0, aria: {role: "region", label: "Decisions and trades"}});
    const draw = () => list.replaceChildren(...(page.saved.log.length ? [grid(["Date", "Decision", "Why", ""], page.saved.log.map(x => logRow(x, false, d =>
      remover("Remove", "Remove it", () => page.save(`decisions/${d.id}`, null, "DELETE"), `Remove decision from ${day(d.created)}`))), {className: "words"})] : [hint("None yet.")]));
    const decision = picker(page.info.decisions, page.info.decisions[0], "Your decision");
    const why = el("input", {required: true, maxLength: 2000, className: "grow", placeholder: "Why?", aria: {label: "Why?"}});
    draw();
    page.on("saved", draw);
    box.append(list, ...form([decision, why, el("button", {textContent: "Save decision"})], async () => {
      await page.save(`company/${place(symbol)}/decisions`, {decision: decision.value, text: why.value.trim(), price: page.prices?.price ?? null});
      why.value = "";
    }, {style: "margin-top:12px"}), el("div", {className: "row"}, dim("Buys and sells show up here by themselves. Their reasons are written in the trading journal."),
      button("Open the trading journal", () => { goToTab("portfolio"); $("journal").scrollIntoView(); })));
  }, "Decisions");

  // ---------------------------------------------------------------- the address
  let goingHome = false;    // whether the person asked for the page with all companies
  function follow(cameFrom) {
    const [tab, wanted] = location.hash.slice(1).split("/");
    if (tab !== "workspace") return;
    const symbol = /^[A-Z0-9.-]{1,10}$/.test(wanted || "") ? wanted : null;
    if (!symbol && page && !goingHome && cameFrom !== "workspace") {    // back from another tab, so stay on the company
      history.replaceState(null, "", `#workspace/${page.symbol}`);
      return;
    }
    goingHome = false;
    if (symbol) {
      if (symbol !== page?.symbol) {
        open(symbol);
        if (cameFrom !== undefined) $("panels").scrollIntoView();
      }
      return;
    }
    latest++;
    if (page) page.open = false;
    page = null;
    box.hidden = true;
    box.replaceChildren();
    home.hidden = false;
    if (cameFrom === "workspace") $("panels").scrollIntoView();
    workspace.refresh();
  }
  addEventListener("hashchange", e => follow((new URL(e.oldURL).hash.slice(1) || "trade").split("/")[0]));
  follow();

  const onScreen = () => page && $("panel-workspace").classList.contains("open");
  async function reload() {
    const now = page;
    const saved = await api(`/api/workspace/company/${place(now.symbol)}`).catch(() => null);
    if (saved && now.open) now.update(saved);
  }
  document.addEventListener("autorefresh", () => { if (onScreen()) page.loadPrices(); });
  document.addEventListener("portfolio", () => page?.tell("portfolio"));
  document.addEventListener("traded", () => { if (page) reload(); });
  document.addEventListener("researched", e => { if (page?.symbol === e.detail) reload().then(() => page?.loadPrices()); });
  addEventListener("hashchange", () => { if (onScreen()) reload(); });    // a journal note may have been written on another tab

  // The way in from the Trade tab
  $("stockDcf").before(button("Open research page", () => location.hash = `workspace/${current}`), " ");
})();
