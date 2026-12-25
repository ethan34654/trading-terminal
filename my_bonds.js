// The section My bonds of the Bonds tab: the single bonds you bought or listed and the bond funds you hold, and what rates do to them.
// Uses bonds from bonds.js, exchange from exchange.js, and $, api, accountMoney, signed, money, table, tone, safe, day, fixed and pie from index.html.
(() => {
  const {BLUE, ORANGE, rate, points, plot, frame, column, near, names, keyOf, whenOpen, section} = bonds;
  section(`
    <h2>My bonds</h2>
    <p>The bonds and bond funds in this portfolio, and bonds you listed because you have them somewhere else, taken together. Listing a bond is no trade and doesn't use your cash.</p>
    <div id="mineMsg" role="status">Loading your bonds…</div>
    <div id="mineOut" hidden>
      <div class="facts" id="mineFacts"></div>
      <div class="wide"><table id="mineBonds" style="min-width:760px"></table></div>
      <div class="bondPair">
        <div><h3>If all yields move</h3><div class="bondPlot" id="mineMoves"></div><div class="read"></div></div>
        <div id="minePays"><h3>What your single bonds pay each year</h3><div class="key">${keyOf([["Coupons", BLUE, "block"], ["Face value back", ORANGE, "block"]])}</div><div class="bondPlot" id="minePayments"></div><div class="read"></div></div>
      </div>
      <h3>What could happen</h3>
      <div class="wide"><table id="mineScenarios"></table></div>
      <h3>By rating</h3>
      <div class="pie" id="mineRatings"></div>
      <p class="note">These are estimates from duration and convexity. They show the change in value right after yields move, without the interest you earn afterwards. Funds count with the average of their bonds. Their durations come from the lists of all their bonds that iShares and Vanguard publish. Vanguard's is of the end of a month.</p>
      <p class="note">Money in several currencies is converted at today's rate, and changes in exchange rates aren't part of the scenarios. Yields are averages by value. For inflation-protected bonds they include the inflation that investors expect.</p>
    </div>`);
  const message = $("mineMsg"), moves = plot($("mineMoves"), "Change in value when all yields move"), pays = plot($("minePayments"), "Payments by year");
  const RATING = {"US Treasuries": BLUE, "Canadian governments": "#3bb0b0", "A or better": "#7fb3ee", BBB: "#e8b84a", BB: ORANGE, "B or lower": "#d31763", "Not known": "#8ea3b5"};
  const ratingOf = b => ["treasury", "tips"].includes(b.kind) ? "US Treasuries" : b.kind === "canada government" ? "Canadian governments" : RATING[b.group] ? b.group : "Not known";
  const years = v => v == null ? "n/a" : `${fixed(v, 1)} years`;

  function draw(r) {
    const all = r.all, empty = !r.bonds.length && !r.funds.length;
    const said = [r.over.length && `${r.over.map(b => `${safe(b.name)} matured on ${day(b.maturity)}`).join(", ")}, so it no longer counts.`, r.unknown.length && `There is no reliable free duration for ${r.unknown.join(", ")}, so it isn't counted. Bond funds of iShares and most US ones of Vanguard are.`,
      r.silent.length && `No answer about ${r.silent.join(", ")}, so it isn't counted if it is a bond fund. Try again in 15 minutes.`,
      r.bonds.some(b => b.old) && "iShares no longer lists some of your bonds, so they keep the last known price or yield.", r.problem && `The bonds you bought and your bond funds are missing: ${sentence(r.problem)}`].filter(Boolean).join(" ");
    message.textContent = empty ? `You don't have any bonds yet. Open one above to buy it, or buy a bond fund such as AGG in the Trade tab.${said ? ` ${said}` : ""}` : said;
    $("mineOut").hidden = empty && !r.over.length;
    if ($("mineOut").hidden) return;
    const tile = (name, value, about = "") => `<div>${name}<b>${value}</b>${about}</div>`;
    $("mineFacts").innerHTML = !all ? "" : tile("Worth", accountMoney(all.value), `${r.bonds.length} bond${r.bonds.length === 1 ? "" : "s"} and ${r.funds.length} fund${r.funds.length === 1 ? "" : "s"}`) + tile("Yield", rate(all.yield), all.yield == null ? "" : `About ${accountMoney(all.value * all.yield / 100, 0)} a year`) +
      tile("Duration", years(all.duration), `Falls about ${fixed(all.duration, 1)}% when yields rise 1 point`) + tile("Convexity", fixed(all.convexity, 0)) + tile("A rise of 0.01 point costs", accountMoney(all.dv01), "Known as DV01");
    table($("mineBonds"), ["Bond or fund", "Face value", "Price", "Worth", "Yield", "Duration", "Matures", ""], [
      ...r.bonds.map(b => `<tr><td><button type="button" class="link" data-open="${b.id}">${safe(b.name)}</button><small>${rate(b.coupon)}, ${ratingOf(b)}${b.bought ? ", bought" : ", listed"}</small></td><td>${b.bought ? money(b.face, b.currency) : `<input type="number" min="1" step="any" value="${b.face}" data-face="${b.id}" aria-label="Face value of ${safe(b.name)}" style="width:110px;text-align:right"><small>${b.currency}</small>`}</td>
        <td>${fixed(b.price, 2)}${b.old ? `<small>${day(b.date)}</small>` : ""}</td><td>${accountMoney(b.value)}${b.bought ? `<small>${signed(b.pnl)}</small>` : ""}</td><td>${rate(b.yield)}</td><td>${years(b.duration)}</td><td>${day(b.maturity)}</td><td>${b.bought ? `<button type="button" class="plain" data-sell="${b.id}" aria-label="Sell ${safe(b.name)}">Sell</button>` : `<button type="button" class="plain" data-remove="${b.id}" aria-label="Remove ${safe(b.name)}">Remove</button>`}</td></tr>`),
      ...r.over.map(b => `<tr><td>${safe(b.name)}<small>Matured</small></td><td>${money(b.face, b.currency)}</td><td colspan="4"></td><td>${day(b.maturity)}</td><td><button type="button" class="plain" data-remove="${b.id}" aria-label="Remove ${safe(b.name)}">Remove</button></td></tr>`),
      ...r.funds.map(f => `<tr><td>${f.symbol}<small>Fund in this portfolio${f.bonds ? `, ${f.bonds.toLocaleString("en-US")} bonds` : ""}</small></td><td></td><td></td><td>${accountMoney(f.value)}</td><td>${rate(f.yield)}</td><td>${years(f.duration)}</td><td>${f.maturity ? `${years(f.maturity)}<small>on average</small>` : ""}</td><td></td></tr>`)]);
    if (!all) return;

    let slot = null;
    moves.idle = "Change in value. Point at a column for the amount.";
    moves.draw = (W, H) => {
      const values = all.moves.map(m => m.part * 100), f = frame(W, H, [Math.min(0, ...values) * 1.1, Math.max(0, ...values) * 1.1], v => `${points(v, 0)}%`);
      slot = i => f.across((i + 0.5) / values.length);
      return names(all.moves.map((m, i) => [slot(i), m.points ? points(m.points, 0) : "0"]), H, 20) + f.grid + values.map((v, i) => column(slot(i) - 12, 24, f.up(0), f.up(v), v < 0 ? "var(--down)" : "var(--up)")).join("");
    };
    moves.point = x => { const m = all.moves[near(all.moves.map((_, i) => slot(i)), x)]; return `Yields ${m.points ? `${m.points > 0 ? "rise" : "fall"} by ${Math.abs(m.points)} point${Math.abs(m.points) === 1 ? "" : "s"}` : "stay"}: ${signed(m.part * all.value)}, ${points(m.part * 100, 1)}%`; };
    moves.again();
    graphs.add($("mineMoves"), () => ({title: "Your bonds when all yields move", account: true, y: "Change in value", x: "Yields move by, percentage points", chart: "column", plot: [1],
      columns: [["Yields move by, points", "text"], ["Change in value", "yield"], [`Change, ${shownPortfolio.currency}`, "money"]], rows: () => all.moves.map(m => [points(m.points, 1), m.part, m.part * all.value])}));

    $("minePays").hidden = !r.payments.length;
    let year = null;
    pays.idle = "If every bond is paid on time.";
    pays.draw = (W, H) => {
      const f = frame(W, H, [0, Math.max(...r.payments.map(y => y.coupons + y.face)) * 1.05], v => v >= 1000 ? `${+(v / 1000).toFixed(1)}K` : fixed(v, 0)), first = r.payments[0].year, n = r.payments.at(-1).year - first + 1;
      year = y => f.across((y - first + 0.5) / n);
      const wide = Math.max(1, Math.min(24, (f.across(1) - f.across(0)) / n * 0.7));
      return names(r.payments.map(y => [year(y.year), y.year]), H, 44) + f.grid + r.payments.map(y => (y.face ? `<rect x="${year(y.year) - wide / 2}" y="${f.up(y.coupons)}" width="${wide}" height="${f.up(0) - f.up(y.coupons)}" fill="${BLUE}"/>${column(year(y.year) - wide / 2, wide, f.up(y.coupons) - 2, f.up(y.coupons + y.face), ORANGE)}`
        : column(year(y.year) - wide / 2, wide, f.up(0), f.up(y.coupons), BLUE))).join("");
    };
    pays.point = x => { const y = r.payments[near(r.payments.map(y => year(y.year)), x)]; return `${y.year}: ${accountMoney(y.coupons)} in coupons${y.face ? ` and ${accountMoney(y.face)} of face value back` : ""}`; };
    if (r.payments.length) pays.again();
    graphs.add($("minePayments"), () => !r.payments.length ? null : {title: "What your bonds pay each year", account: true, y: `Payments, ${shownPortfolio.currency}`, x: "Year", chart: "stacked",
      columns: [["Year", "text"], ["Coupons", "money"], ["Face value back", "money"]], rows: () => r.payments.map(y => [String(y.year), y.coupons, y.face])});

    table($("mineScenarios"), ["Scenario", "Change", "Part of your bonds"], all.scenarios.map(s => `<tr><td>${s.name}</td><td class="${tone(Math.round(s.change * 100))}">${signed(s.change)}</td><td class="${tone(Math.round(s.change * 100))}">${points(s.change / all.value * 100, 1)}%</td></tr>`));
    const parts = new Map();
    for (const b of r.bonds) parts.set(ratingOf(b), (parts.get(ratingOf(b)) || 0) + b.value);
    const funds = r.funds.reduce((n, f) => n + f.value, 0);
    $("mineRatings").hidden = $("mineRatings").previousElementSibling.hidden = !r.bonds.length;
    pie($("mineRatings"), [...[...parts].map(([name, value]) => ({name, value, color: RATING[name]})), ...(funds ? [{name: "Bond funds", value: funds, color: "#9887ef", last: true}] : [])], "Your bonds by rating", accountMoney);
  }

  const again = whenOpen(message, async () => {
    const r = await api("/api/bonds/mine");
    steady(message.closest("section"), () => draw(r));    // you may be typing a face value
  }, 3 * 60 * 1000);    // your bond funds follow their prices
  for (const event of ["bondschanged", "traded"]) document.addEventListener(event, again);
  const change = async work => {
    try {
      await work();
      await again();
    } catch (e) {
      message.textContent = `Couldn't change it: ${e.message}`;
    }
  };
  $("mineBonds").onclick = e => {
    const {open, remove, sell} = e.target.dataset;
    if (sell) exchange.sellBond(sell);
    if (open) bonds.openById(open);
    if (remove) change(() => api(`/api/bonds/mine/${encodeURIComponent(remove)}`, null, "DELETE"));
  };
  $("mineBonds").onchange = e => { if (e.target.dataset.face) change(() => api("/api/bonds/mine", {id: e.target.dataset.face, face: Number(e.target.value)})); };
})();
