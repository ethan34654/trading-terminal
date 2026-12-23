// Suggested weights for the stocks you own and watch. Uses $, api, accountMoney and table from index.html.
(() => {
  const money = accountMoney;    // every amount here is in the portfolio's currency
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #optForm{align-items:end}
      #optForm label{display:grid;gap:4px;color:var(--dim)}
      #optForm select{color:var(--text)}
      #optMsg{min-height:20px;margin:8px 0;color:var(--act)}
      #optHead{font-size:18px;max-width:90ch}
      #optOut p{margin:8px 0;max-width:90ch}
      #optCheck{border-left:3px solid var(--act);padding:2px 0 2px 10px}
      #optOut h3{font-size:14px;margin:16px 0 4px}
      #optTable small{display:block;color:var(--dim);font-weight:400;white-space:nowrap}#optTable b>small{display:inline;color:inherit}
      @media (max-width:640px){#optTable :is(th,td){padding-inline:2px}#optTable th{font-size:12px}#optTable b>small{display:block}#optTable :is(th,td):nth-child(2){display:none}}    /* the volatility of each stock, so that the rest fits */
      #optNote{color:var(--dim);padding-left:18px;max-width:90ch}
    </style>
    <h2>Suggested mix</h2>
    <p>Looks for a steadier way to split the money you have in stocks. It only suggests. It never trades, and it leaves your cash alone.</p>
    <form id="optForm" class="row">
      <label>Choose from<select id="optStocks"><option value="all">Stocks I own and watch</option><option value="owned">Only stocks I own</option></select></label>
      <button>Suggest a mix</button>
    </form>
    <div id="optMsg" role="status"></div>
    <div id="optOut" hidden>
      <div id="optHead"></div>
      <p id="optCheck"></p>
      <h3>The mix</h3>
      <div class="scroll" style="max-height:none" tabindex="0" role="region" aria-label="Suggested mix"><table id="optTable"></table></div>
      <h3>How each mix would have moved over the past year</h3>
      <table id="optMixes"></table>
      <ul id="optNote" class="note"></ul>
    </div>`;
  $("riskBody").closest("section").after(section);

  const SMALL = 0.01;    // a smaller difference in volatility isn't worth trading for
  let latest = 0;        // so an older, slower reply can't replace a newer one

  const leftOut = r => Object.entries(r.left_out).map(([s, why]) => `${s}, because ${why}`).join("; ");

  function headline({current, suggested}) {
    if (!current) return `You don't own any of these stocks yet. This mix would have had a volatility of ${pct(suggested.volatility)} over the past year.`;
    const gain = current.volatility - suggested.volatility;
    if (gain < SMALL) return `Your mix is already about as steady as these stocks allow, so there is little to gain from changing it.`;
    return `This mix would have moved less than yours over the past year: ${pct(suggested.volatility)} volatility instead of ${pct(current.volatility)}.`;
  }

  function check({current, equal, check}, tooNew, stocks) {
    if (!check) return `The suggested mix looks better here than it should, because it was chosen from the same year of prices. The fair check needs two years of prices${tooNew.length ? `, and ${tooNew.join(", ")} ${tooNew.length > 1 ? "don't" : "doesn't"} have them` : ""}.`;
    const flattering = "The suggested mix looks better here than it should, because it was chosen from the same year of prices. Here is a fairer check.";
    const found = `A mix chosen the same way a year ago, without seeing the past year, had ${pct(check.volatility)} volatility.`;
    const others = current ? `Your mix had ${pct(current.volatility)}, and an equal split of all ${stocks} stocks had ${pct(equal.volatility)}.`
      : `An equal split of all ${stocks} stocks had ${pct(equal.volatility)}.`;
    const beatsYours = !current || current.volatility - check.volatility >= SMALL;
    const beatsEqual = equal.volatility - check.volatility >= SMALL;
    const meaning = !beatsYours ? "So the method didn't make your mix clearly steadier, and there is little reason to follow this suggestion."
      : beatsEqual ? "So the method did help in that year."
      : current ? "So spreading your money more evenly did most of the work, and the exact percentages added little."
      : "So the exact percentages added little to simply splitting the money equally.";
    return `${flattering} ${found} ${others} ${meaning}`;
  }

  function draw(r) {
    const m = r.mixes;
    $("optHead").textContent = headline(m);
    $("optCheck").textContent = check(m, r.too_new, r.stocks.length);
    // How many to buy or sell, and that as a part of the shares you own now
    const step = s => {
      if (!s.shares) return "<td>Keep</td>";
      const part = !s.owned ? "New" : s.shares === -s.owned ? "−100%" : signedPct(s.shares / s.owned);
      return `<td><b class="${tone(s.shares)}">${s.shares > 0 ? "Buy" : "Sell"} ${Math.abs(s.shares)}<small> ${part}</small></b><small>${money(Math.abs(s.shares) * s.price)}</small></td>`;
    };
    const own = s => s.owned ? `<td>${s.owned}<small>${money(s.owned * s.price)}</small></td>` : `<td class="dim">None</td>`;
    const used = r.stocks.filter(s => s.suggested || s.owned), unused = r.stocks.filter(s => !s.suggested && !s.owned);
    table($("optTable"), ["Stock", "Volatility", ...(r.invested ? ["Shares you own", "Now"] : []), "Suggested", ...(r.invested ? ["Change"] : [])], used.map(s =>
      `<tr><td>${s.symbol}</td><td>${pct(s.volatility)}</td>${r.invested ? `${own(s)}<td>${pct(s.current)}</td>` : ""}<td><b>${pct(s.suggested)}</b></td>${r.invested ? step(s) : ""}</tr>`));
    const row = (name, x) => x ? [`<tr><td>${name}</td><td>${pct(x.volatility)}</td><td>${x.beta.toFixed(2)}</td><td>${pct(x.worst_drop)}</td></tr>`] : [];
    table($("optMixes"), ["", "Volatility", "Beta", "Biggest drop"], [
      ...row("Your mix today", m.current), ...row("Suggested mix", m.suggested),
      ...row("Fair check: mix chosen a year ago", m.check), ...row(`Equal split of all ${r.stocks.length} stocks`, m.equal)
    ]);
    $("optNote").innerHTML = [
      "It aims for the smallest ups and downs, not the highest return. Past returns say little about future ones, so it ignores them. Steadier stocks can also earn less.",
      `It assumes stocks will keep moving, and moving together, roughly as they did from ${day(r.from)} to ${day(r.to)}. In a crash, most stocks tend to fall together.`,
      `No stock gets more than ${Math.round(r.limit * 100)}% of the money in stocks. A part under ${Math.round(r.least * 100)}% becomes zero.`,
      "A stock at 0% isn't a bad company. It moved a lot, or moved much like the others.",
      ...(r.invested ? [`The percentages under Now and Suggested are of the ${money(r.invested)} you have in these stocks. The percentage next to a change is of the shares you own now. Shares are rounded to whole ones, so the result won't match exactly. Trading costs and taxes are left out.`] : []),
      ...(unused.length ? [`On your watchlist and not in the mix: ${unused.map(s => s.symbol).join(", ")}.`] : []),
      ...(Object.keys(r.left_out).length ? [`Left out: ${leftOut(r)}. Any money you have in ${Object.keys(r.left_out).length > 1 ? "them" : "it"} stays as it is.`] : [])
    ].map(text => `<li>${text}</li>`).join("");
    $("optOut").hidden = false;
  }

  function tooFew(r) {
    const missing = leftOut(r);
    return `There ${r.too_few === 1 ? "is" : "are"} ${r.too_few} usable ${r.too_few === 1 ? "stock" : "stocks"} to choose from, and a useful suggestion needs at least ${r.min_stocks}. ` +
      `Add stocks to your watchlist and choose "Stocks I own and watch".${missing ? ` Left out: ${missing}.` : ""}`;
  }

  // Only runs when asked, because it can download prices for the whole watchlist.
  $("optForm").onsubmit = async e => {
    e.preventDefault();
    const id = ++latest;
    const button = $("optForm").querySelector("button");
    button.disabled = true;
    $("optMsg").textContent = "Loading two years of prices…";
    try {
      const r = await api(`/api/optimize?stocks=${$("optStocks").value}`);
      if (id !== latest) return;
      $("optMsg").textContent = "";
      $("optOut").hidden = true;
      if (r.mixes) draw(r);
      else $("optMsg").textContent = tooFew(r);
    } catch (err) {
      if (id !== latest) return;
      $("optOut").hidden = true;
      $("optMsg").textContent = err.message;
    } finally {
      if (id === latest) button.disabled = false;
    }
  };

  // A suggestion for other holdings or another choice of stocks would be easy to misread.
  function clear(text) {
    latest++;
    $("optForm").querySelector("button").disabled = false;
    const had = !$("optOut").hidden;
    $("optOut").hidden = true;
    $("optMsg").textContent = had ? text : "";
  }
  addClear($("optForm").querySelector("button"), $("optOut"), $("optMsg"), () => clear(""));
  $("optStocks").onchange = () => clear("");
  document.addEventListener("traded", () => clear("Your holdings changed. Click Suggest a mix for a new suggestion."));
})();
