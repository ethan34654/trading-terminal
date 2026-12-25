// Two sections of the Alternatives tab: private equity that trades on an exchange, and the private holdings you enter yourself. The
// section Your real estate comes last, because it counts those too. Uses alternatives from real_estate.js, bonds from bonds.js, elements,
// and $, api, table, change, pct, signed, money, accountMoney, pie, safe and day from index.html.
(() => {
  const {whenOpen, section, tile, times} = alternatives;
  const {BLUE, ORANGE, TEAL, GRAY, keyOf, timeline} = bonds;
  const upper = text => text[0].toUpperCase() + text.slice(1);
  const LOOKS = {firms: BLUE, funds: ORANGE, lenders: TEAL, SPY: GRAY};
  section(`
    <h2>Listed private equity</h2>
    <p>Private funds don't publish prices for free. These trade on an exchange every day, so they show how the business is doing.</p>
    <div id="listedMsg" role="status">Loading five years of prices…</div>
    <div id="listedOut" hidden>
      <div class="facts" id="listedFacts"></div>
      <h3 id="listedTitle"></h3><div class="key" id="listedKey"></div><div class="altLine" id="listedLines"></div><div class="read"></div>
      <div class="wide"><table id="listedTable" style="min-width:820px"></table></div>
      <p class="note" id="listedHow"></p>
      <p class="note">The names were picked by hand: large ones that trade every day. Firms earn fees from the funds they run, so their shares can move quite differently from what is inside those funds. Price to book compares a fund's price with what it says its investments are worth: 0.8× means that you pay 80 cents for each dollar. It is left out where Yahoo's price and book value are in different currencies.</p>
    </div>`);
  const lines = timeline($("listedLines"), "Growth of 100 dollars in each group and the S&P 500", v => `$${fixed(v, 0)}`);
  let found = null;
  const range = timeRanges.make("listed", $("listedLines"), {all: "5 years", draw: () => draw()});
  whenOpen($("listedMsg"), async () => { found = await api("/api/private/listed"); draw(); }, 6 * 3600 * 1000);
  function draw() {
    const r = found, here = Object.keys(r.lines), cut = range.cuts(here.map(key => r.lines[key].rows));
    const rowsOf = Object.fromEntries(here.map((key, i) => [key, cut[i].map(([d, v]) => [d, v / cut[i][0][1] * 100])])), over = range.past || "the past 5 years";    // each starts at $100
    $("listedTitle").textContent = `What $100 split evenly over each group on ${day(cut[0][0][0])} became`;
    const name = key => r.groups[key] || "S&P 500";
    $("listedMsg").textContent = r.missing.length ? `Yahoo didn't send ${r.missing.join(", ")}.` : "";
    $("listedOut").hidden = false;
    $("listedFacts").innerHTML = here.map(key => { const grown = rowsOf[key].at(-1)[1] / 100; return tile(safe(name(key)), change(grown - 1, range.used === "all" ? 0 : 1), `${upper(over)}${key === "SPY" ? "" : `, ${r.lines[key].members.length} of them`}`); }).join("");
    $("listedKey").innerHTML = keyOf(here.map(key => [safe(name(key)), LOOKS[key]]));
    lines(here.map(key => ({name: name(key), color: LOOKS[key], rows: rowsOf[key]})), {title: `Growth of $100 in listed private equity, ${over}`, y: "Worth, USD", kind: "price", source: "Yahoo Finance"});
    const row = (x, title, book) => `<tr><td>${title}</td><td>${change(x.ranges[range.used]?.return)}</td><td>${change(x.year)}</td><td>${change(x.three)}</td><td>${change(x.five)}</td><td>${change(x.ranges[range.used]?.drop, 0)}</td><td>${pct(x.volatility, 0)}</td><td>${x.beta == null ? "n/a" : fixed(x.beta, 2)}</td><td>${x.yield ? pct(x.yield) : "–"}</td><td>${book ? times(book, 2) : "–"}</td></tr>`;
    table($("listedTable"), ["Name", upper(over), "1 year", "3 years, per year", "5 years, per year", `Biggest drop, ${over}`, "Volatility", "Beta", "Dividend yield", "Price to book"], [
      ...Object.keys(r.groups).flatMap(group => [`<tr><td colspan="10" style="color:var(--act);font-size:12px;font-weight:600;padding-top:14px">${safe(r.groups[group])}</td></tr>`,
        ...r.rows.filter(x => x.group === group).map(x => row(x, `<button type="button" class="link" data-show="${x.symbol}" title="Open this stock">${safe(x.name)}</button><small>${x.symbol}</small>`, x.book))]),
      row(r.market, "<b>S&amp;P 500</b><small>SPY, for comparison</small>")]);
    $("listedHow").textContent = `${r.method} Up to ${day(r.day)}.`;
  }
  $("listedTable").onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };
})();

// ------------------------------------------------------------------ your own private investments
(() => {
  const {whenOpen, section, tile, times, howTo} = alternatives;
  const COLORS = {property: "#338ced", equity: "#e76624", company: "#3bb0b0", credit: "#9887ef", other: "#8ea3b5"};
  section(`
    <h2>Your private investments</h2>
    <p>A house you rent out, a private equity fund, a stake in a friend's company: list what has no market price. It is no trade and doesn't use your cash.</p>
    <div id="ownMsg" role="status">Loading your list…</div>
    <div id="ownOut" hidden>
      <div class="facts" id="ownFacts"></div>
      <div class="wide"><table id="ownTable" style="min-width:900px"></table></div>
      <div id="ownFlows" hidden></div>
      <div class="altPair"><div><h3>By kind</h3><div class="pie" id="ownPie"></div></div><div><h3>With your account</h3><div class="pie" id="ownWhole"></div></div></div>
      <div class="note" id="ownHow"></div>
      <p class="note">These numbers are only as good as the value you type. Funds send one each quarter, and for a property you can use what similar ones sold for. Rent and other income only count in the return if you add them as money you got back, and loan payments as money you put in. The comparison with the S&amp;P 500 runs up to the day of that value. Amounts in other currencies are added up at today's exchange rate.</p>
    </div>
    <h3 id="ownTitle">Add one</h3>
    <form id="ownForm" class="row">
      <label>Kind<select id="ownKind"></select></label>
      <label>Name<input id="ownName" maxlength="80" required placeholder="e.g. Flat on Elm Street"></label>
      <label>Currency<select id="ownCurrency"></select></label>
      <label>Worth now<input id="ownValue" type="number" min="0" step="any" required style="width:130px"></label>
      <label>Value from<input id="ownDay" type="date" required></label>
      <label>Still owed on it<input id="ownOwed" type="number" min="0" step="any" value="0" style="width:120px"></label>
      <label>Income a year, after costs<input id="ownIncome" type="number" step="any" value="0" style="width:120px"></label>
      <label class="first">First money you put in<input id="ownPaid" type="number" min="0" step="any" style="width:130px"></label>
      <label class="first">On<input id="ownPaidDay" type="date"></label>
      <button id="ownSave">Add to my list</button><button type="button" class="plain" id="ownCancel" hidden>Cancel</button>
    </form>
    <div id="ownFormMsg" role="status"></div>`);
  let data = null, open = null, editing = null;
  const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const message = $("ownMsg"), formMessage = $("ownFormMsg");

  function drawFlows() {
    const box = $("ownFlows"), i = data.rows.find(r => r.id === open);
    box.hidden = !i;
    if (!i) return box.replaceChildren();
    const {el, button, grid, row, remover} = elements;
    const rows = i.flows.map(f => row(day(f.day), f.amount > 0 ? "You put in" : "You got back", money(Math.abs(f.amount), i.currency),
      remover("Remove", "Click again to remove", async () => { await api(`/api/private/mine/${i.id}/flows/${f.id}`, null, "DELETE"); await changed(); }, `Remove the payment of ${day(f.day)}`)));
    const date = el("input", {type: "date", required: true, max: today(), value: today()}), amount = el("input", {type: "number", min: "0.01", step: "any", required: true}), way = el("select", {}, new Option("I put in", "1"), new Option("I got back", "-1"));
    const said = el("div", {aria: {role: "status"}});
    const form = el("form", {className: "row"}, el("label", {}, "Day", date), el("label", {}, "Which way", way), el("label", {}, `Amount in ${i.currency}`, amount), el("button", {textContent: "Add payment"}), button("Close", () => { open = null; drawFlows(); }));
    form.onsubmit = async e => {
      e.preventDefault();
      try {
        await api(`/api/private/mine/${i.id}/flows`, {day: date.value, amount: way.value * amount.value});
        await changed();
      } catch (error) { said.textContent = error.message; }
    };
    box.replaceChildren(el("h3", {}, `Money in and out of ${i.name}`), rows.length ? grid(["Day", "", "Amount", ""], rows) : el("p", {className: "dim"}, "Nothing yet. With what you paid in and got back, the table can show your return."), form, said);
  }

  function draw() {
    const r = data, none = !r.rows.length;
    message.textContent = none ? "Nothing here yet. Add your first one below." : r.problem ? `Your account is missing here: ${sentence(r.problem)}` : "";
    $("ownOut").hidden = none;
    if (!$("ownKind").options.length) {
      $("ownKind").replaceChildren(...Object.entries(r.kinds).map(([key, name]) => new Option(name, key)));
      $("ownCurrency").replaceChildren(...Object.keys(r.currencies).map(c => new Option(c, c, c === r.currency, c === r.currency)));
    }
    if (none) return;
    const all = r.account == null ? null : r.account + r.worth;
    $("ownFacts").innerHTML = [tile("Worth, after debt", accountMoney(r.worth, 0), all > 0 ? `${pct(r.worth / all)} of everything you have` : ""), tile("Paid in", accountMoney(r.paid, 0)), tile("Got back", accountMoney(r.received, 0)),
      ...(r.owed ? [tile("Still owed", accountMoney(r.owed, 0))] : []), ...(r.income ? [tile("Income a year", accountMoney(r.income, 0), "After costs, before loan payments")] : [])].join("");
    table($("ownTable"), ["Investment", "Worth, after debt", "Paid in", "Got back", "Gain", "Money multiple", "Return a year", "Against the S&P 500", "Debt", ""], r.rows.map(i => `<tr><td><b>${safe(i.name)}</b><small>${safe(r.kinds[i.kind])}${i.income_yield ? `, earns ${pct(i.income_yield)}` : ""}</small></td>
      <td>${money(i.net, i.currency)}<small class="${i.old ? "down" : ""}">${day(i.day)}${i.old ? ", old" : ""}</small></td><td>${money(i.paid, i.currency)}</td><td>${money(i.received, i.currency)}</td><td>${i.gain == null ? "n/a" : `<span class="${tone(i.gain)}">${signed(i.gain, i.currency)}</span>`}</td>
      <td>${times(i.multiple, 2)}</td><td>${i.late ? `<span title="Money moved after the day of its value. Type a newer value">Needs a newer value</span>` : i.irr == null ? "n/a" : change(i.irr)}</td>
      <td>${i.market == null ? "n/a" : `<span class="${tone(Math.round((i.market - 1) * 100))}">${times(i.market, 2)}</span><small>${Math.abs(i.market - 1) < 0.005 ? "the same" : i.market > 1 ? "did better" : "did worse"}</small>`}</td><td>${i.owed ? pct(i.owed_part, 0) : "None"}</td>
      <td><div class="row" style="flex-wrap:nowrap;justify-content:end"><button type="button" class="plain" data-flows="${i.id}">Payments</button><button type="button" class="plain" data-edit="${i.id}">Edit</button><span data-remove="${i.id}"></span></div></td></tr>`));
    $("ownTable").querySelectorAll("[data-remove]").forEach(place => {
      const i = r.rows.find(x => x.id === Number(place.dataset.remove));
      place.append(elements.remover("Remove", "Click again to remove", async () => { await api(`/api/private/mine/${i.id}`, null, "DELETE"); await changed(); }, `Remove ${i.name}`));
    });
    drawFlows();
    const kinds = Object.keys(r.kinds).map(k => ({name: safe(r.kinds[k]), value: r.rows.filter(i => i.kind === k).reduce((n, i) => n + i.worth, 0), color: COLORS[k]}));
    pie($("ownPie"), kinds, "Your private investments by kind", accountMoney);
    pie($("ownWhole"), [{name: "Your account", value: r.account || 0, color: "#338ced"}, {name: "Private investments", value: r.worth, color: "#e76624"}], "Your account and your private investments", accountMoney);
    $("ownHow").innerHTML = howTo(r.method);
  }

  function edit(i) {
    editing = i?.id ?? null;
    $("ownTitle").textContent = i ? `Edit ${i.name}` : "Add one";
    $("ownSave").textContent = i ? "Save changes" : "Add to my list";
    $("ownCancel").hidden = !i;
    $("ownForm").querySelectorAll(".first").forEach(l => l.hidden = !!i);
    $("ownName").value = i?.name ?? "";
    $("ownValue").value = i?.value ?? "";
    $("ownOwed").value = i?.owed ?? 0;
    $("ownIncome").value = i?.income ?? 0;
    $("ownDay").value = i?.day ?? today();
    $("ownPaid").value = $("ownPaidDay").value = "";
    if (i) $("ownKind").value = i.kind, $("ownCurrency").value = i.currency;
    formMessage.textContent = "";
  }
  $("ownDay").max = $("ownPaidDay").max = today();
  edit(null);
  $("ownCancel").onclick = () => edit(null);
  $("ownForm").onsubmit = async e => {
    e.preventDefault();
    const item = {kind: $("ownKind").value, name: $("ownName").value, currency: $("ownCurrency").value, value: Number($("ownValue").value), day: $("ownDay").value, owed: Number($("ownOwed").value), income: Number($("ownIncome").value)};
    const paid = Number($("ownPaid").value), when = $("ownPaidDay").value;
    if (!editing && (paid > 0) !== !!when) return formMessage.textContent = "Type both the amount and the day of the first money, or leave both empty.";
    try {
      if (editing) await api(`/api/private/mine/${editing}`, item, "PUT");
      else await api("/api/private/mine", {...item, flows: paid > 0 ? [{day: when, amount: paid}] : []});
      const said = editing ? "Saved" : `Added ${item.name}`;
      edit(null);
      await changed();
      formMessage.textContent = said;
    } catch (error) { formMessage.textContent = error.message; }
  };
  $("ownTable").onclick = e => {
    const {flows, edit: number} = e.target.dataset;
    if (flows) {
      open = open === Number(flows) ? null : Number(flows);
      drawFlows();
      if (open) $("ownFlows").scrollIntoView({block: "nearest"});
    }
    if (number) {
      edit(data.rows.find(i => i.id === Number(number)));
      $("ownTitle").scrollIntoView({block: "center"});
      $("ownValue").focus({preventScroll: true});
    }
  };
  const again = whenOpen(message, async () => { data = await api("/api/private/mine"); draw(); }, 3 * 60 * 1000);
  const changed = async () => { await again(); document.dispatchEvent(new Event("privatechanged")); };
  document.addEventListener("traded", again);
})();

// ------------------------------------------------------------------ your real estate, wherever it is
(() => {
  const {whenOpen, section, tile} = alternatives;
  const WHERE = {stock: "Stocks and REITs", fund: "Inside funds", own: "Your own property"}, COLORS = {stock: "#338ced", fund: "#e76624", own: "#3bb0b0"};
  section(`
    <h2>Your real estate</h2>
    <p>How much of your money depends on property: REITs and property companies you own, the part inside your funds, and your own property after debt.</p>
    <div id="estateMsg" role="status">Loading…</div>
    <div id="estateOut" hidden>
      <div class="facts" id="estateFacts"></div>
      <div class="altPair"><div><h3>What kind of property</h3><div class="pie" id="estatePie"></div></div>
        <div><h3>Where it comes from</h3><div class="wide"><table id="estateTable"></table></div></div></div>
      <p class="note" id="estateHow"></p>
      <p class="note">Your house isn't here unless you added it to your private investments. The X-ray in the Portfolio tab shows all sectors of your account, without private investments.</p>
    </div>`);
  const message = $("estateMsg");
  const again = whenOpen(message, async () => {
    const r = await api("/api/real-estate/mine"), empty = !r.rows.length;
    const silent = r.unknown.length ? ` Yahoo didn't say what ${r.unknown.join(", ")} ${r.unknown.length > 1 ? "are, so they aren't" : "is, so it isn't"} counted. The app asks again after 15 minutes.` : "";
    message.textContent = (empty ? "You have no real estate, neither directly nor inside your funds." : "") + silent;
    $("estateOut").hidden = empty;
    if (empty) return;
    const part = v => r.everything > 0 ? `${pct(v / r.everything)} of everything you have` : "";
    $("estateFacts").innerHTML = tile("Real estate in all", accountMoney(r.total, 0), part(r.total)) + Object.keys(WHERE).map(w => tile(WHERE[w], accountMoney(r.totals[w], 0), r.totals[w] ? part(r.totals[w]) : "None")).join("");
    const palette = ["#338ced", "#e76624", "#3bb0b0", "#9887ef", "#e8b84a", "#d31763", "#7fb3ee", "#4cc9a0", "#f0776c"];
    pie($("estatePie"), r.kinds.map(([name, value], i) => ({name: safe(name), value, color: name.startsWith("In funds") ? "#8ea3b5" : palette[i % palette.length], last: name.startsWith("In funds")})), "Your real estate by kind of property", accountMoney);
    table($("estateTable"), ["Holding", "Worth", "Real estate in it", "Amount"], r.rows.map(x => `<tr><td>${x.symbol ? `<button type="button" class="link" data-show="${x.symbol}" title="Open this stock">${x.symbol}</button>` : `<b>${safe(x.name)}</b>`}
      <small><i style="display:inline-block;width:8px;height:8px;margin-right:6px;background:${COLORS[x.where]}"></i>${x.symbol ? safe(x.name) : `Worth ${accountMoney(x.whole, 0)}${x.owed ? `, ${accountMoney(x.owed, 0)} owed` : ""}`}</small></td><td>${accountMoney(x.value)}</td><td>${pct(x.part)}</td><td>${accountMoney(x.amount)}</td></tr>`));
    const sources = [...new Set(r.rows.filter(x => x.where === "fund").map(x => `${x.symbol}: ${x.source}${x.date ? `, ${day(x.date)}` : ""}`))];
    $("estateHow").textContent = `${r.method}${sources.length ? ` What the funds hold: ${sources.join("; ")}.` : ""}`;
  }, 3 * 60 * 1000);
  $("estateTable").onclick = e => { if (e.target.dataset.show) openChart(e.target.dataset.show); };
  for (const event of ["traded", "privatechanged"]) document.addEventListener(event, again);
})();
