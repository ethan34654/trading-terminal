// Drawdowns and rolling returns, of today's mix or of the account itself. Uses analytics.js, and $, api, table and tone from index.html.
(() => {
  const {add, day, pct, signed, notes, leftOut, others, stat, lineChart, YOURS, MARKET} = analytics;

  const controls = id => `<div class="row anControls">
    <label>Show<select id="${id}Of"><option value="mix">Today's mix on past prices</option><option value="account">My account's own history</option></select></label>
    <label id="${id}YearsBox">Past prices<select id="${id}Years"><option value="1">1 year</option><option value="3">3 years</option><option value="5" selected>5 years</option><option value="10">10 years</option></select></label>
  </div>`;
  const key = `<div class="key"><span><i style="background:${YOURS}"></i><span class="who"></span></span><span class="market"><i style="background:${MARKET}"></i>S&amp;P 500 (SPY)</span></div>`;
  const load = id => () => api(`/api/drawdown?of=${$(`${id}Of`).value}&years=${$(`${id}Years`).value}&period=${ranges[id].wanted}`);
  // Today's mix has its own list of years. The account's own history gets a list above the graph
  const ranges = {};
  const rangeOf = (id, view, box) => ranges[id] = timeRanges.make(`${id}Account`, box, {all: "Since your first trade", few: "Shorter ranges appear as your history grows.", draw: view.update});
  const who = id => $(`${id}Of`).value === "mix" ? "Today's mix" : "Your account";
  const lines = (id, r) => [...(r.market ? [{name: "S&P 500 (SPY)", values: r.market, color: MARKET}] : []), {name: who(id), values: r.yours, color: YOURS}];
  const sources = (id, r) => [
    who(id) === "Today's mix" && `These are not your account's results. They show ${r.others ? "today's positions, as parts of your whole account with its cash," : "today's stocks at today's percentages"} on every past day${r.others ? "" : ", without cash"}. You know now which stocks did well, so the past looks better than it would have been.`,
    who(id) !== "Today's mix" && "Cash you added or withdrew doesn't count as a rise or a fall.",
    `Prices: Yahoo Finance, ${day(r.times[0])} to ${day(r.times.at(-1))}, with dividends.${r.limited_by ? ` They can't go back further, because ${r.limited_by} has no earlier prices.` : ""}`, ...others(r), leftOut(r)];

  function listen(id, view) {
    setup.boxes(`${id}Of`, `${id}Years`);
    $(`${id}YearsBox`).hidden = $(`${id}Of`).value !== "mix";
    view.box.querySelector(".anControls").onchange = () => {
      $(`${id}YearsBox`).hidden = $(`${id}Of`).value !== "mix";
      view.update();
    };
  }
  function label(view, id, r) {
    ranges[id].offer(r.ranges, r.range);
    view.box.querySelector(".who").textContent = who(id);
    view.box.querySelector(".market").hidden = !r.below.market;
  }

  // ---------------------------------------------------------------- drawdowns
  let down = null, chart = null;
  const falls = add({
    key: "falls", name: "Drawdowns",
    about: "How far the value was below its last high on each day, how long each fall took and how long the way back was.",
    controls: controls("dd"),
    html: `<p class="anHead" id="ddHead"></p>${key}<div id="ddChart" class="anChart"></div><div id="ddRead" class="read"></div>
      <h3 id="ddTitle">Deepest falls</h3><div class="scroll" tabindex="0" role="region" aria-labelledby="ddTitle"><table id="ddTable"></table></div><div id="ddNotes"></div>`,
    load: load("dd"),
    draw(r) {
      down = r;
      label(falls, "dd", r);
      const name = who("dd");
      $("ddHead").textContent = `${name} fell ${pct(-r.worst.yours)} at worst${r.worst.market === undefined ? "" : `, and the S&P 500 ${pct(-r.worst.market)}`}. ` +
        (r.now < -0.0005 ? `It is ${pct(-r.now)} below its high now.` : "It is at its high now.");
      chart ??= lineChart($("ddChart"), "How far below its last high the value was", i => {
        $("ddRead").textContent = i < 0 ? "Point at the chart to see a day." : `${day(down.times[i])}: ${who("dd").toLowerCase()} ${pct(-down.below.yours[i])} below its high${down.below.market ? `, S&P 500 ${pct(-down.below.market[i])}` : ""}`;
      });
      chart(r.times, lines("dd", r.below), {title: `${name}: how far below its last high${ranges.dd.past && `, ${ranges.dd.past}`}`, account: true, y: "Below the last high, %", source: "Yahoo Finance, with dividends"});
      const days = n => `${n} trading ${n === 1 ? "day" : "days"}`;
      table($("ddTable"), ["High", "Low", "Fall", "Way down", "Back at the high", "Way back"], r.falls.map(f =>
        `<tr><td>${day(f.from)}</td><td>${day(f.low)}</td><td class="down">${pct(f.depth)}</td><td>${days(f.days_down)}</td><td>${f.back ? day(f.back) : "Not yet"}</td><td>${f.back ? days(f.days_up) : ""}</td></tr>`),
        "No falls of 1% or more.");
      $("ddNotes").innerHTML = notes([`Measured at each day's close${ranges.dd.used === "all" ? "" : ", with highs counted from the start of the range"}. A fall of 50% needs a rise of 100% to get back.`, ...sources("dd", r)]);
    }
  });
  rangeOf("dd", falls, $("ddChart"));
  listen("dd", falls);

  // ---------------------------------------------------------------- rolling returns
  let rolled = null, moving = null;
  const picked = () => rolled.rolling.find(p => p.key === $("rrPeriod").value);
  const roll = add({
    key: "rolling", name: "Rolling returns",
    about: "The return over the 30 days, 90 days or year before each day. It shows how much your result depends on when you start and stop.",
    controls: controls("rr"),
    html: `<p class="anHead" id="rrHead"></p>
      <div class="row"><label>Return over<select id="rrPeriod"><option value="30">30 days</option><option value="90" selected>90 days</option><option value="365">1 year</option></select></label></div>
      <div id="rrBody">${key}<div id="rrChart" class="anChart"></div><div id="rrRead" class="read"></div></div>
      <h3>All periods</h3><div class="scroll" tabindex="0" role="region" aria-label="Rolling returns"><table id="rrTable"></table></div><div id="rrNotes"></div>`,
    load: load("rr"),
    draw(r) {
      rolled = r;
      label(roll, "rr", r);
      const rows = r.rolling.flatMap(p => p.missing ? [`<tr><td>${p.name}</td><td colspan="6">Needs ${p.missing} more trading ${p.missing === 1 ? "day" : "days"}</td></tr>`]
        : Object.entries(p.stats).map(([k, s]) => `<tr><td>${p.name}<div class="anDim">${k === "yours" ? who("rr") : "S&amp;P 500"}</div></td><td>${change(s.latest)}</td><td>${change(s.middle)}</td>
          <td>${change(s.best)}<div class="anDim">to ${day(s.best_day)}</div></td><td>${change(s.worst)}<div class="anDim">to ${day(s.worst_day)}</div></td><td>${pct(s.positive, 0)}</td></tr>`));
      table($("rrTable"), ["Period", "Latest", "Middle", "Best", "Worst", "Times it made money"], rows);
      $("rrNotes").innerHTML = notes(["30 days, 90 days and 1 year are counted as 21, 63 and 252 trading days.", "The periods overlap, so one crash shows up in many of them.", ...sources("rr", r)]);
      drawPeriod();
    }
  });
  function drawPeriod() {
    const p = picked();
    $("rrBody").hidden = !!p.missing;
    if (p.missing) return $("rrHead").textContent = `There is too little history for returns over ${p.name}. It needs ${p.missing} more trading ${p.missing === 1 ? "day" : "days"}.`;
    const {yours} = p.stats;
    $("rrHead").textContent = `Over ${p.name}, ${who("rr").toLowerCase()} made between ${signed(yours.worst)} and ${signed(yours.best)}` + (p.beat === null ? "." : `, and beat the S&P 500 ${pct(p.beat, 0)} of the time.`);
    moving ??= lineChart($("rrChart"), "Returns over the chosen period, by the day it ended", i => {
      const p = picked();
      $("rrRead").textContent = i < 0 ? "Point at the chart to see a day." : `${p.name} to ${day(p.times[i])}: ${who("rr").toLowerCase()} ${signed(p.lines.yours[i])}${p.lines.market ? `, S&P 500 ${signed(p.lines.market[i])}` : ""}`;
    });
    moving(p.times, lines("rr", p.lines), {title: `${who("rr")}: returns over ${p.name}${ranges.rr.past && `, ${ranges.rr.past}`}`, account: true, y: `Return over ${p.name}, %`, x: "Day the period ended", source: "Yahoo Finance, with dividends"});
  }
  setup.boxes("rrPeriod");
  $("rrPeriod").onchange = drawPeriod;
  rangeOf("rr", roll, $("rrPeriod").closest(".row"));    // not at the graph, which hides when a range is too short for it
  $("rrPeriod").closest(".row").append(ranges.rr.row);
  listen("rr", roll);
})();
