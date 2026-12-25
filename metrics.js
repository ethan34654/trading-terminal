// Volatility, beta, Sharpe ratio and Sortino ratio, at the end of the Portfolio risk section. Uses $, api, table and clock from index.html.
(() => {
  const box = document.createElement("div");
  box.innerHTML = `
    <style>
      #metrics{border-top:1px solid var(--line);margin-top:16px;padding-top:14px}
      #metrics h3{font-size:14px;margin:0 0 4px}
      #metrics p{margin:0 0 12px;max-width:90ch}
      #metricStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px 32px;margin-bottom:14px}
      #metricStats span,#metricNote{color:var(--dim)}
      #metricStats b{display:block;font-size:20px;font-weight:600}
      #metrics details{margin-bottom:12px}
      #metrics summary{cursor:pointer}
      #metricNote{padding-left:18px;margin:8px 0 0;max-width:90ch}
      #metricMsg{color:var(--act)}
    </style>
    <div id="metrics">
      <h3>How today's holdings would have moved over the past year</h3>
      <div id="metricBody" hidden>
        <p id="metricIntro"></p>
        <div id="metricStats"></div>
        <details><summary>Compare each stock</summary>
          <div class="scroll" tabindex="0" role="region" aria-label="Risk of each stock"><table id="metricTable"></table></div>
        </details>
        <details><summary>What these numbers mean and leave out</summary><ul id="metricNote"></ul></details>
      </div>
      <div id="metricMsg" role="status">Loading a year of prices…</div>
    </div>`;
  $("riskBody").closest("section").append(box);

  const two = n => n === null ? "n/a" : (Math.abs(n) < 0.005 ? 0 : n).toFixed(2).replace("-", "−");
  const stat = (name, value, detail) => `<div><span>${name}</span><b>${value}</b>${detail}</div>`;
  let latest = 0;    // so an older, slower reply can't replace a newer one

  function stats(r) {
    if (!r.account) return "";
    const move = Math.abs(r.account.beta);
    const way = r.account.beta < 0 ? "the other way" : "the same way";
    return stat("Volatility of your account", pct(r.account.volatility),
        `${r.together ? `Your stocks without the cash: ${pct(r.together.volatility)}. ` : ""}S&amp;P 500: ${pct(r.market.volatility)}.`) +
      stat("Beta of your account", two(r.account.beta),
        `When the S&amp;P 500 moved 1%, your account would have moved about ${move.toFixed(2)}% ${way}.${r.together ? ` Your stocks without the cash: ${two(r.together.beta)}.` : ""}`) + (!r.together ? "" :
      stat("Sharpe ratio of your stocks", two(r.together.sharpe), `S&amp;P 500: ${two(r.market.sharpe)}. Higher is better, but one year is too short to trust it.`) +
      stat("Sortino ratio of your stocks", two(r.together.sortino), `S&amp;P 500: ${two(r.market.sortino)}. Like the Sharpe ratio, but only falls count as risk.`));
  }

  function draw(r) {
    $("metricIntro").textContent = `These are not your account's results. They show how ${r.others ? "what" : "the stocks"} you hold today would have moved from ${day(r.from)} to ${day(r.to)}.`;
    $("metricStats").innerHTML = stats(r);
    const row = (name, m) => `<tr><td>${name}</td><td>${pct(m.volatility)}</td><td>${two(m.beta)}</td><td>${two(m.sharpe)}</td><td>${two(m.sortino)}</td></tr>`;
    table($("metricTable"), ["", "Volatility", "Beta", "Sharpe ratio", "Sortino ratio"], [
      ...(r.together ? [row("Your stocks together", r.together)] : []), ...r.stocks.map(s => row(s.symbol, s)), ...r.positions.map(p => row(safe(p.symbol), {...p, sharpe: null, sortino: null})), row("S&amp;P 500", r.market)
    ]);
    $("metricNote").innerHTML = [
      "<b>Volatility</b> is how much a year's return typically varies. At 20%, about two years in three would land within 20 points of the average, and the rest further away.",
      "<b>Beta</b> compares moves with the S&amp;P 500. Above 1 means bigger moves than the market, and below 1 means smaller ones.",
      `<b>Sharpe ratio</b> is the yearly return above a safe rate, divided by volatility. The safe rate is ${(r.risk_free * 100).toFixed(2)}%, ` +
        (r.risk_free_day ? `the average ${r.risk_free_name} of that year.` : "a stand-in, because the interest rates weren't available.") +
        " Over a single year, chance alone can easily move it by 1 or more. It leaves out your cash, which earns nothing in this app.",
      "<b>Sortino ratio</b> divides by the size of the falls instead of all moves, so big gains don't count against a stock. Chance moves it at least as much.",
      "The mix is kept at today's percentages all year. You chose these stocks knowing how their year went, so both ratios are probably flattering.",
      "The S&amp;P 500 is the fund SPY. Dividends count on both sides.",
      ...(r.others ? r.others.notes.map(safe) : [])
    ].map(text => `<li>${text}</li>`).join("");
    const missing = Object.entries(r.left_out);
    $("metricMsg").textContent = missing.length ? `Left out: ${missing.map(([s, why]) => `${s}, because ${why}`).join("; ")}. ` +
      (r.account ? "Its share of your money is counted as if it were spread over your other stocks." : "That is too much of your money to measure your account without it.") : "";
    $("metricBody").hidden = false;
  }

  async function update() {
    const id = ++latest;
    try {
      const r = await api("/api/metrics");
      if (id !== latest) return;
      if (r.stocks.length || r.market) return draw(r);
      $("metricBody").hidden = true;
      $("metricMsg").textContent = "You don't own anything but cash, so there is nothing to measure yet.";
    } catch (e) {
      if (id === latest) $("metricMsg").textContent = `Couldn't update these numbers at ${clock()}: ${e.message}`;
    }
  }

  keepFresh($("metricMsg").closest("section"), 3, update);
  document.addEventListener("traded", update);
  document.addEventListener("cashchanged", update);
  update();
})();
