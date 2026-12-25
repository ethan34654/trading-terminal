// A report about your portfolio, the market and the economy as an Excel file, and lists as Excel or CSV. Uses $, api and shownPortfolio from index.html.
(() => {
  // The sheets that report_excel.py writes, in the colors of their tabs
  const PARTS = [
    ["Portfolio", "#1A5FA8", ["Performance", "Value over time", "Bonds and cash", "Allocation", "Funds", "Risk", "Stress test", "Correlation", "Attribution", "Other mixes", "Outlook", "Income and dates", "Journal", "Sell ideas", "Tax estimate", "Valuation"]],
    ["Market", "#D08A00", ["Market", "Sectors", "Biggest moves", "World", "News"]],
    ["Economy", "#14906A", ["Economy", "Interest rates", "Jobs and growth", "Commodities, currencies", "Announcements"]],
  ];
  const section = document.createElement("section");
  section.id = "exportBox";
  section.innerHTML = `
    <style>
      #exportBox .files{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:10px;margin:0 0 12px}
      @media(min-width:900px){#exportBox .files{grid-template-columns:3fr 1fr}}
      #exportBox .files>div{display:flex;flex-direction:column;gap:8px;padding:12px;background:var(--bg);border:1px solid var(--line);border-radius:6px}
      #exportBox h3{margin:0;font-size:14px}
      #exportBox .files p{margin:0;color:var(--dim)}
      #exportBox .parts{display:grid;grid-template-columns:repeat(4,1fr);gap:10px 16px}
      #exportBox .parts>div:first-child{grid-column:span 2}
      #exportBox .parts>div:first-child ul{columns:2;column-gap:16px}
      #exportBox h4{margin:0 0 5px;padding:0 0 4px;border-bottom:2px solid var(--part);font-size:13px}
      #exportBox .parts ul{margin:0;padding:0;list-style:none}
      #exportBox .parts li{padding:1px 0;break-inside:avoid}
      @media(max-width:700px){#exportBox .parts{grid-template-columns:1fr 1fr}}
      #exportBox .files button{align-self:start;margin-top:auto}
      #exportMsg{min-height:20px;margin:0 0 8px;color:var(--act)}
      #exportBox .dim{color:var(--dim);margin:0;max-width:90ch}
    </style>
    <h2>Reports and export</h2>
    <p>One Excel file about the open portfolio, the market and the economy, with the same figures as this app.</p>
    <div class="files">
      <div><h3>Excel report</h3><p>A summary first, then a sheet for each subject below with charts and tables. It has the countries, indexes, time ranges and settings you picked on the page. Your trades and other lists are at the end.</p>
        <div class="parts">${PARTS.map(([name, color, sheets]) => `<div style="--part:${color}"><h4>${name}</h4><ul>${sheets.map(s => `<li>${s}</li>`).join("")}</ul></div>`).join("")}</div>
        <button type="button" data-file="portfolio.xlsx">Make Excel report</button></div>
      <div><h3>Single lists</h3><p>One list as a CSV file, or your watchlist and saved articles together.</p>
        <form class="row"><label>List <select id="exportList"></select></label><button class="plain">Save as CSV</button></form>
        <button type="button" class="plain" data-file="saved.xlsx">Watchlist and articles to Excel</button></div>
    </div>
    <div id="exportMsg" role="status"></div>
    <p class="note dim">The Journal sheet has the notes of your trading journal. The files hold everything you wrote, so check them before you share one. Prices come from Yahoo and can be delayed.</p>`;
  $("panel-portfolio").append(section);

  const GROUPS = {portfolio: "Portfolio", saved: "Saved lists"};
  api("/api/export").then(books => $("exportList").replaceChildren(...Object.entries(books).map(([book, lists]) => {
    const group = Object.assign(document.createElement("optgroup"), {label: GROUPS[book]});
    group.append(...Object.entries(lists).map(([key, name]) => new Option(name, key)));
    return group;
  }))).catch(e => $("exportMsg").textContent = `Couldn't load the lists: ${sentence(e.message)} Reload the page to try again.`);

  // Fetched first instead of followed as a link, so that a problem shows here and not on an empty page
  async function save(path, options = "") {
    const buttons = section.querySelectorAll("button");
    buttons.forEach(b => b.disabled = true);
    $("exportMsg").textContent = path === "portfolio.xlsx" ? "Collecting your portfolio, the market and the economy. The first report of the day can take a minute…" : "Making the file…";
    try {
      const reply = await fetch(`/api/export/${path}${options}`, {headers: {"X-Portfolio": shownPortfolio.id}});
      if (!reply.ok) throw new Error((await reply.json().catch(() => ({}))).detail || "The app couldn't make the file");
      const name = /filename="([^"]+)"/.exec(reply.headers.get("Content-Disposition"))[1];
      const link = Object.assign(document.createElement("a"), {href: URL.createObjectURL(await reply.blob()), download: name});
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      $("exportMsg").textContent = `Saved ${name} to your downloads`;
    } catch (e) {
      $("exportMsg").textContent = `Couldn't export: ${e.message}`;
    }
    buttons.forEach(b => b.disabled = false);
  }
  // What the other sections show now, as the options they ask the app with, so that the report has the same. They are only in this browser
  function picked() {
    const kept = key => { try { return JSON.parse(localStorage.getItem(key)) || {}; } catch { return {}; } };
    const filled = found => Object.fromEntries(Object.entries(found).filter(([, value]) => (value ?? "") !== ""));
    const value = id => $(id)?.value, number = id => value(id) ? Number(value(id)) : undefined;
    const time = kept("portfolioTime").ranges || {};
    const {country, answers} = kept("taxHome"), places = kept("economyCountries");
    return JSON.stringify({
      ...(Array.isArray(places) && {countries: {codes: places.filter(Boolean).join()}}),
      ...(country && answers?.[country] && {tax: {country, ...answers[country]}}),
      mixes: filled({...kept(`mix ${shownPortfolio.id}`), stocks: value("optStocks")}),
      outlook: filled({target: number("mcTarget"), years: number("mcYears"), monthly: number("mcMonthly")}),
      loss: filled({confidence: value("varHow"), days: value("varDays"), years: value("varYears")}),
      selling: filled({share: value("lqShare")}),
      why: filled({benchmark: value("whyIndex"), period: value("whyPeriod")}),
      actions: filled({stocks: value("caStocks"), symbol: value("caSymbol")}),
      market: filled({size: value("marketSize")}),
      // The time ranges of the graphs. A graph without enough days for its range shows all of them, and the report does the same
      benchmarks: filled({period: timeRanges.wanted("performance")}), falls: filled({period: timeRanges.wanted("ddAccount")}), rolling: filled({period: timeRanges.wanted("rrAccount")}),
      minutes: filled({period: time["1m"]}), hours: filled({period: time["1h"]}), days: filled({period: time["1d"]}),
      ranges: filled({vix: timeRanges.wanted("vix"), ...Object.fromEntries(["policy", "inflation", "jobs", "growth", "slope"].map(graph => [graph, timeRanges.wanted(`economy-${graph}`)]))}),
    });
  }
  section.addEventListener("click", e => { if (e.target.dataset.file) save(e.target.dataset.file, e.target.dataset.file === "portfolio.xlsx" ? `?picked=${encodeURIComponent(picked())}` : ""); });
  section.querySelector("form").onsubmit = e => {
    e.preventDefault();
    if ($("exportList").value) save(`${$("exportList").value}.csv`);
  };
})();
