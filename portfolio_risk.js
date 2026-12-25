// Risk by holding, and factor exposure. Uses analytics.js, and $, api and table from index.html.
(() => {
  const {add, day, pct, signed, notes, leftOut, others, stat, method, YOURS, MARKET} = analytics;

  const signedPoints = n => `${n > 0 ? "+" : ""}${fixed(flat(n, 1), 1)} points`;

  // ---------------------------------------------------------------- risk by holding
  add({
    key: "risk", name: "Risk by holding",
    about: "How much of your ups and downs comes from each thing you hold, and how much of what you lose on the worst days. A stock can be a small part of your money and a big part of your risk.",
    html: `
      <style>
        :is(#rcTable,#rcSectors) td:nth-child(2){width:30%;min-width:130px}
        :is(#rcTable,#rcSectors) .anBar+.anBar{margin-top:2px}
      </style>
      <p class="anHead" id="rcHead"></p>
      <div class="anStats" id="rcStats"></div>
      <div class="key"><span><i class="block" style="background:${MARKET}"></i><span id="rcMoney"></span></span><span><i class="block" style="background:${YOURS}"></i>Part of the risk</span></div>
      <div class="scroll" tabindex="0" role="region" aria-label="Risk of each holding"><table id="rcTable"></table></div>
      <h3>By sector</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Risk of each sector"><table id="rcSectors"></table></div>
      <div id="rcNotes"></div>`,
    load: () => api("/api/risk-by-holding"),
    draw(r) {
      const top = r.stocks[0], grid = barGrid(0, Math.max(...[...r.stocks, ...r.sectors].map(s => Math.max(Math.abs(s.money), s.risk))), pctTick);
      const all = r.others, whole = all ? "your account" : "your stocks";
      $("rcMoney").textContent = all ? "Size, as part of your account" : "Part of your money in stocks";
      $("rcHead").textContent = r.stocks.length === 1 ? `All of the risk comes from ${top.symbol}, the only ${all ? "position" : "stock"} you hold.`
        : all ? `${top.symbol} adds the most risk: its size is ${pct(Math.abs(top.money), 0)} of your account, and it causes ${pct(top.risk, 0)} of the risk.`
        : `${top.symbol} adds the most risk: it is ${pct(top.money, 0)} of your money in stocks and ${pct(top.risk, 0)} of the risk.`;
      $("rcStats").innerHTML = [
        [`Volatility of ${whole}`, pct(r.volatility), all ? "with today's positions, over the past year" : "together, over the past year"],
        ["If they all moved in step", pct(r.separately), "their own volatilities, averaged"],
        ["Removed by spreading", pct(1 - r.volatility / r.separately, 0), "because they don't all move together"],
        ...(r.worst ? [["Average loss on the worst days", pct(r.worst.loss), `of ${whole}, on the worst ${r.worst.days} days since ${day(r.worst.from)}`]] : []),
      ].map(stat).join("");
      const bar = (n, color) => `<div class="anBar" style="width:${grid.at(Math.max(n, 0))}%;background:${color}"></div>`;
      const bars = s => `<td>${grid.lines}${bar(Math.abs(s.money), MARKET)}${bar(s.risk, YOURS)}</td><td>${pct(s.money)}</td><td><b>${pct(s.risk)}</b></td>`;
      const size = s => { if (Math.abs(s.money) < 1e-9) return "<td></td>"; const n = s.risk / Math.abs(s.money); return `<td class="${n >= 1.25 ? "down" : n <= 0.8 ? "up" : ""}">${fixed(n, 1)}×</td>`; };
      table($("rcTable"), [all ? "Position" : "Stock", grid.head, all ? "Size" : "Money", "Risk", "Risk for its size", "Loss on the worst days", "Own volatility", "Volatility of all if you sold it"], r.stocks.map(s =>
        `<tr><td>${safe(s.symbol)}</td>${bars(s)}${size(s)}<td>${pct(s.worst_days)}</td><td>${pct(s.volatility)}</td><td>${r.stocks.length > 1 ? `${pct(s.without)} <span class="anDim">(${signedPoints(s.without - r.volatility)})</span>` : "none left"}</td></tr>`));
      table($("rcSectors"), [all ? "Sector or kind" : "Sector", grid.head, all ? "Size" : "Money", "Risk", "Risk for its size", all ? "Positions" : "Stocks"], r.sectors.map(s => `<tr><td>${safe(s.name)}</td>${bars(s)}${size(s)}<td>${s.symbols.map(safe).join(", ")}</td></tr>`));
      graphs.table($("rcTable"), {title: "What your risk comes from, by stock", account: true, y: "Part of the money and part of the risk, %", source: "Yahoo Finance, past year", chart: "bar", plot: [1, 2]});
      graphs.table($("rcSectors"), {title: "What your risk comes from, by sector", account: true, y: "Part of the money and part of the risk, %", source: "Yahoo Finance, past year", chart: "bar", plot: [1, 2]});
      $("rcNotes").innerHTML = notes([
        "The parts add up to 100%. A stock adds more when it swings a lot, or when it moves together with the rest of what you hold.",
        r.stocks.some(s => s.risk < 0) && "A negative part means the stock usually moved against the others and made the whole steadier.",
        r.worst && `“Loss on the worst days” is each stock's part of what ${whole} lost on the worst 5% of days since ${day(r.worst.from)}. It can differ from its part of the risk, because some stocks fall harder than usual when everything falls.`,
        "“If you sold it” keeps the money as cash. Funds are one sector here. The X-ray looks inside them.",
        r.no_sector.length > 0 && `Yahoo didn't give a sector for ${r.no_sector.join(", ")}. The app asks again after 15 minutes.`,
        "Selling a little of a stock with a high “risk for its size” lowers your risk the most.",
        `Prices: Yahoo Finance, ${day(r.from)} to ${day(r.to)}, with today's mix on every day. ${all ? "Your cash is part of the account but doesn't move." : "Cash is left out, because it doesn't move."}`, all && "A size below zero is a position that gains when prices fall.", ...others(r), leftOut(r)]) + method(r.method);
    }
  });

  // ---------------------------------------------------------------- factors
  // What a number above 0 and below 0 says
  const LIKE = {
    Market: ["Moves with the whole market. 1 is the same size of moves", "", ""],
    Size: ["Small against large companies", "small companies", "large companies"],
    Value: ["Cheap against expensive stocks", "cheap value stocks", "expensive growth stocks"],
    Profitability: ["Companies with high against low profits", "very profitable companies", "less profitable companies"],
    Investment: ["Careful against heavy spending on growth", "companies that invest cautiously", "companies that invest heavily"],
    Momentum: ["Recent winners against recent losers", "recent winners", "recent losers"],
  };
  const label = name => name === "Profitability" ? "Quality" : name;    // what most people call it
  add({
    key: "factors", name: "Factor exposure",
    about: "Most stocks follow a few shared forces, called factors. This shows which ones your stocks lean towards together, how much of your risk each one is, and what interest rates, oil or the dollar could do.",
    html: `
      <style>
        .fxTable{table-layout:auto}
        .fxTable td:first-child{min-width:150px;max-width:280px;white-space:normal}
        .fxTable small{display:block;color:var(--dim)}
        .fxTable td.track{width:34%;min-width:170px}
        .fxTable td.part{width:16%;min-width:110px;text-align:left}
        @media (max-width:640px){.fxTable td:first-child{min-width:110px}.fxTable td.track{width:auto;min-width:96px}.fxTable td.part{min-width:60px}}
        .fxTrack{position:relative;height:22px}
        .fxTrack i{position:absolute}
        .fxTrack .zero{top:0;bottom:0;width:1px;background:var(--dim)}
        .fxTrack .range{top:9px;height:4px;border-radius:2px;background:${YOURS};opacity:.45}
        .fxTrack .dot{top:5px;width:12px;height:12px;margin-left:-6px;border-radius:6px;background:${YOURS}}
        .fxTrack .dot.unclear{background:var(--panel);border:2px solid ${YOURS}}
      </style>
      <p class="anHead" id="fxHead"></p>
      <div class="anStats" id="fxStats"></div>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Factor exposure of your stocks together"><table id="fxRows" class="fxTable"></table></div>
      <div class="key"><span>The line shows the likely range. A hollow dot can't be told from 0.</span></div>
      <h3 id="fxEconomyTitle">If something changes in the economy</h3>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-labelledby="fxEconomyTitle"><table id="fxEconomy" class="fxTable"></table></div>
      <h3>Each stock</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Factor exposure of each stock"><table id="fxTable"></table></div>
      <div id="fxNotes"></div>`,
    load: () => api("/api/factor-exposure"),
    draw(r) {
      const {factors, explained, alpha, alpha_clear} = r.mix, two = n => `${n > 0 ? "+" : ""}${fixed(n, 2)}`;
      const like = factors.filter(f => f.name !== "Market" && f.clear && Math.abs(f.value) >= 0.1).sort((a, b) => Math.abs(b.value) - Math.abs(a.value)).map(f => LIKE[f.name][f.value > 0 ? 1 : 2]);
      $("fxHead").textContent = `Together, ${r.others ? "your positions" : "your stocks"} move like ${like.length ? [like.slice(0, -1).join(", "), like.at(-1)].filter(Boolean).join(" and ") : "the market as a whole"}. These factors explain ${pct(explained, 0)} of their daily moves.`;
      const market = factors.find(f => f.name === "Market"), rest = factors.reduce((n, f) => n + f.risk, 0) - market.risk;
      $("fxStats").innerHTML = [
        ["Risk from the whole market", pct(market.risk, 0), "falls with everyone else's stocks"],
        ["Risk from the other factors", pct(rest, 0), rest < 0 ? "below 0: they work against your other risks" : "such as size, value and momentum"],
        ["Risk from your own picks", pct(1 - explained, 0), "news about single companies. More different stocks lower it"],
      ].map(stat).join("");
      // One line for each row: a dot with its likely range, on one scale for the whole table
      const track = (rows, write) => {
        const {at, lines, head} = barGrid(Math.min(0, ...rows.map(f => f.low)), Math.max(0, ...rows.map(f => f.high)), write);
        return {head, lines, draw: (f, value) => `<td class="track">${lines}<div class="fxTrack"><i class="zero" style="left:${at(0)}%"></i><i class="range" style="left:${at(f.low)}%;width:${at(f.high) - at(f.low)}%"></i><i class="dot ${f.clear ? "" : "unclear"}" style="left:${at(value)}%"></i></div></td>`};
      };
      const line = track(factors, (v, digits) => fixed(v, digits)), parts = barGrid(0, Math.max(...factors.map(f => f.risk), 1 - explained), pctTick);
      const part = n => `<td class="part">${parts.lines}${n > 0 ? `<div class="anBar" style="width:${parts.at(n)}%;background:${YOURS}"></div>` : ""}</td><td>${pct(n, 0)}</td>`;
      table($("fxRows"), ["Factor", line.head, "Exposure", parts.head, "Part of the risk", "Return from it, a year"], [
        ...factors.map(f => `<tr><td>${label(f.name)}<small>${LIKE[f.name][0]}</small></td>${line.draw(f, f.value)}<td><b>${two(f.value)}</b></td>${part(f.risk)}<td>${change(f.earned)}</td></tr>`),
        `<tr><td>Your own picks<small>What the factors don't explain</small></td><td class="track">${line.lines}</td><td></td>${part(1 - explained)}<td>${change(alpha)}</td></tr>`]);
      const react = track(r.economy, signedTick);
      table($("fxEconomy"), ["Change", react.head, r.others ? "Your account" : "Your stocks", "Likely range"], r.economy.map(e =>
        `<tr><td>${e.name}<small>${e.what}</small></td>${react.draw(e, e.effect)}<td class="${e.clear ? "" : "anDim"}"><b>${signed(e.effect)}</b></td><td>${signed(e.low)} to ${signed(e.high)}</td></tr>`),
        "Yahoo didn't send enough prices for this. Try again in 15 minutes.");
      graphs.add($("fxRows").closest(".scroll,.wide") || $("fxRows"), () => ({title: "The factors your stocks move with", account: true, y: "Exposure, and part of the risk in %", chart: "bar", plot: [1], source: "Kenneth French's data library and Yahoo Finance",
        columns: [["Factor", "text"], ["Exposure", "ratio"], ["Likely from", "ratio"], ["Likely to", "ratio"], ["Part of the risk", "percent"], ["Return from it, a year", "change"]], rows: () => [...factors.map(f => [f.name, f.value, f.low, f.high, f.risk, f.earned]), ["Your own picks", null, null, null, 1 - explained, alpha]]}));
      graphs.add($("fxEconomy").closest(".scroll,.wide") || $("fxEconomy"), () => r.economy.length ? {title: "How your stocks react to the economy", account: true, y: `Change of your ${r.others ? "account" : "stocks"}, %`, about: [["Up to", day(r.economy_to)]], chart: "bar", plot: [1], source: "Yahoo Finance",
        columns: [["Change", "text"], [r.others ? "Your account" : "Your stocks", "points"], ["Likely from", "points"], ["Likely to", "points"], ["What it is", "text"]], rows: () => r.economy.map(e => [e.name, e.effect, e.low, e.high, e.what])} : null);
      table($("fxTable"), [r.others ? "Position" : "Stock", r.others ? "Part of your account" : "Part of your stocks", ...factors.map(f => label(f.name)), "Moves explained"], r.stocks.map(s =>
        `<tr><td>${safe(s.symbol)}</td><td>${pct(s.money)}</td>${s.factors.map(f => `<td class="${f.clear ? "" : "anDim"}">${two(f.value)}</td>`).join("")}<td>${pct(s.explained, 0)}</td></tr>`));
      $("fxNotes").innerHTML = notes([
        "These say how the prices move, not what the companies are. In the table, dimmed numbers can't be told from 0.",
        `The part the factors don't explain made ${signed(alpha)} a year, ${alpha_clear ? "more than luck alone would usually give. You picked these stocks knowing that, so don't count on it" : "which could be luck"}.`,
        "A part of the risk below 0 means the factor steadied your stocks. All parts add up to 100%.",
        r.economy.length && `The changes in the economy come from ${r.economy[0].weeks} weeks up to ${day(r.economy_to)}. They leave out what the whole stock market did in the same week, so a crash that comes with them would be on top.`,
        "Factor names are from Fama and French: size, value, profitability (here “Quality”) and investment, plus momentum. They cover US stocks.",
        `Factors: Kenneth French's website at Dartmouth College, updated about once a month. Prices: Yahoo Finance. Both from ${day(r.from)} to ${day(r.to)}, with today's mix on every day.`,
        r.limited_by && `It can't go back further, because ${r.limited_by} has no earlier prices.`,
        r.others && "In the table of each position, a short position shows how its stock moves, and its part is below zero.", ...others(r), leftOut(r)]) + method(r.method);
    }
  });
})();
