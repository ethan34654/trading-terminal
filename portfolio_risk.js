// Risk by holding, and factor exposure. Uses analytics.js, and $, api and table from index.html.
(() => {
  const {add, day, pct, signed, notes, leftOut, stat, YOURS, MARKET} = analytics;

  // ---------------------------------------------------------------- risk by holding
  add({
    key: "risk", name: "Risk by holding",
    about: "How much of your stocks' ups and downs comes from each one. A stock can be a small part of your money and a big part of your risk.",
    html: `
      <style>
        #rcTable td:nth-child(2){width:44%;min-width:150px}
        #rcTable .anBar+.anBar{margin-top:2px}
      </style>
      <p class="anHead" id="rcHead"></p>
      <div class="anStats" id="rcStats"></div>
      <div class="key"><span><i class="block" style="background:${MARKET}"></i>Part of your money in stocks</span><span><i class="block" style="background:${YOURS}"></i>Part of the risk</span></div>
      <div class="scroll" tabindex="0" role="region" aria-label="Risk of each holding"><table id="rcTable"></table></div>
      <div id="rcNotes"></div>`,
    load: () => api("/api/risk-by-holding"),
    draw(r) {
      const top = r.stocks[0], most = Math.max(...r.stocks.map(s => Math.max(s.money, s.risk)));
      $("rcHead").textContent = r.stocks.length === 1 ? `All of the risk comes from ${top.symbol}, the only stock you hold.`
        : `${top.symbol} adds the most risk: it is ${pct(top.money, 0)} of your money in stocks and ${pct(top.risk, 0)} of the risk.`;
      $("rcStats").innerHTML = [
        ["Volatility of your stocks", pct(r.volatility), "together, over the past year"],
        ["If they all moved in step", pct(r.separately), "their own volatilities, averaged"],
        ["Removed by spreading", pct(1 - r.volatility / r.separately, 0), "because they don't all move together"],
      ].map(stat).join("");
      const bar = (n, color) => `<div class="anBar" style="width:${Math.max(n, 0) / most * 100}%;background:${color}"></div>`;
      table($("rcTable"), ["Stock", "", "Money", "Risk", "Risk for its size", "Own volatility"], r.stocks.map(s =>
        `<tr><td>${s.symbol}</td><td>${bar(s.money, MARKET)}${bar(s.risk, YOURS)}</td><td>${pct(s.money)}</td><td><b>${pct(s.risk)}</b></td><td>${(s.risk / s.money).toFixed(1)}×</td><td>${pct(s.volatility)}</td></tr>`));
      $("rcNotes").innerHTML = notes([
        "The parts add up to 100%. A stock adds more when it swings a lot, or when it moves together with the rest of your stocks.",
        r.stocks.some(s => s.risk < 0) && "A negative part means the stock usually moved against the others and made the whole steadier.",
        "Selling a little of a stock with a high “risk for its size” lowers your risk the most.",
        `Prices: Yahoo Finance, ${day(r.from)} to ${day(r.to)}, with today's mix on every day. Cash is left out, because it doesn't move.`, leftOut(r)]);
    }
  });

  // ---------------------------------------------------------------- factors
  // What a number above 0 and below 0 says
  const LIKE = {
    Market: ["Moves with the whole market. 1 is the same size of moves", "", ""],
    Size: ["Small against large companies", "small companies", "large companies"],
    Value: ["Cheap against expensive stocks", "cheap value stocks", "expensive growth stocks"],
    Profitability: ["High against low profits", "very profitable companies", "less profitable companies"],
    Investment: ["Careful against heavy spending on growth", "companies that invest cautiously", "companies that invest heavily"],
    Momentum: ["Recent winners against recent losers", "recent winners", "recent losers"],
  };
  add({
    key: "factors", name: "Factor exposure",
    about: "Most stocks follow a few shared forces, called factors. This shows which ones your stocks lean towards together, such as value, growth or momentum.",
    html: `
      <style>
        #fxRows{display:grid;grid-template-columns:minmax(120px,240px) 1fr 52px;gap:14px 16px;align-items:center;margin:14px 0}
        #fxRows small{display:block;color:var(--dim)}
        #fxRows b{text-align:right}
        .fxTrack{position:relative;height:22px}
        .fxTrack i{position:absolute}
        .fxTrack .zero{top:0;bottom:0;width:1px;background:var(--dim)}
        .fxTrack .range{top:9px;height:4px;border-radius:2px;background:${YOURS};opacity:.45}
        .fxTrack .dot{top:5px;width:12px;height:12px;margin-left:-6px;border-radius:6px;background:${YOURS}}
        .fxTrack .dot.unclear{background:var(--panel);border:2px solid ${YOURS}}
      </style>
      <p class="anHead" id="fxHead"></p>
      <div id="fxRows"></div>
      <div class="key"><span>The line shows the likely range. A hollow dot can't be told from 0.</span></div>
      <h3>Each stock</h3>
      <div class="scroll" tabindex="0" role="region" aria-label="Factor exposure of each stock"><table id="fxTable"></table></div>
      <div id="fxNotes"></div>`,
    load: () => api("/api/factor-exposure"),
    draw(r) {
      const {factors, explained, alpha, alpha_clear} = r.mix, two = n => `${n > 0 ? "+" : ""}${fixed(n, 2)}`;
      const like = factors.filter(f => f.name !== "Market" && f.clear && Math.abs(f.value) >= 0.1).sort((a, b) => Math.abs(b.value) - Math.abs(a.value)).map(f => LIKE[f.name][f.value > 0 ? 1 : 2]);
      $("fxHead").textContent = `Together, your stocks move like ${like.length ? [like.slice(0, -1).join(", "), like.at(-1)].filter(Boolean).join(" and ") : "the market as a whole"}. These factors explain ${pct(explained, 0)} of their daily moves.`;
      const low = Math.min(-0.2, ...factors.map(f => f.low)), high = Math.max(0.2, ...factors.map(f => f.high)), at = v => `${(v - low) / (high - low) * 100}%`;
      $("fxRows").innerHTML = factors.map(f => `<div>${f.name}<small>${LIKE[f.name][0]}</small></div>
        <div class="fxTrack"><i class="zero" style="left:${at(0)}"></i><i class="range" style="left:${at(f.low)};width:${(f.high - f.low) / (high - low) * 100}%"></i><i class="dot ${f.clear ? "" : "unclear"}" style="left:${at(f.value)}"></i></div><b>${two(f.value)}</b>`).join("");
      table($("fxTable"), ["Stock", "Part of your stocks", ...factors.map(f => f.name), "Moves explained"], r.stocks.map(s =>
        `<tr><td>${s.symbol}</td><td>${pct(s.money)}</td>${s.factors.map(f => `<td class="${f.clear ? "" : "anDim"}">${two(f.value)}</td>`).join("")}<td>${pct(s.explained, 0)}</td></tr>`));
      $("fxNotes").innerHTML = notes([
        "These say how the prices move, not what the companies are. In the table, dimmed numbers can't be told from 0.",
        `The part the factors don't explain made ${signed(alpha)} a year, ${alpha_clear ? "more than luck alone would usually give. You picked these stocks knowing that, so don't count on it" : "which could be luck"}.`,
        "Factor names are from Fama and French: size, value, profitability and investment, plus momentum. They cover US stocks.",
        `Factors: Kenneth French's website at Dartmouth College, updated about once a month. Prices: Yahoo Finance. Both from ${day(r.from)} to ${day(r.to)}, with today's mix on every day.`,
        r.limited_by && `It can't go back further, because ${r.limited_by} has no earlier prices.`, leftOut(r)]);
    }
  });
})();
