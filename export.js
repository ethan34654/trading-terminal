// Reports about your portfolio as Excel and PowerPoint files, and lists as Excel or CSV. Uses $, api and shownPortfolio from index.html.
(() => {
  const section = document.createElement("section");
  section.id = "exportBox";
  section.innerHTML = `
    <style>
      #exportBox .files{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:10px;margin:0 0 12px}
      #exportBox .files>div{display:flex;flex-direction:column;gap:8px;padding:12px;background:var(--bg);border:1px solid var(--line);border-radius:6px}
      #exportBox h3{margin:0;font-size:14px}
      #exportBox .files p{margin:0;color:var(--dim)}
      #exportBox .files ul{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:3px 12px;margin:0;padding:0;list-style:none}
      #exportBox .files li::before{content:"";display:inline-block;width:6px;height:6px;margin:0 7px 2px 0;border-radius:50%;background:var(--act)}
      #exportBox .files button{align-self:start;margin-top:auto}
      #exportMsg{min-height:20px;margin:0 0 8px;color:var(--act)}
      #exportBox .dim{color:var(--dim);margin:0;max-width:90ch}
    </style>
    <h2>Reports and export</h2>
    <p>A report about the open portfolio, with charts and the numbers behind them. <span class="note">Both files have the same figures as the page.</span></p>
    <div class="files">
      <div><h3>Excel report</h3><p>Every number, with charts, formulas and each list on its own sheet.</p>
        <ul><li>Performance</li><li>Benchmarks</li><li>Holdings</li><li>Allocation</li><li>Risk</li><li>Attribution</li><li>Theses</li><li>Valuations</li><li>Market and news</li><li>Methods</li><li>Trades and cash</li><li>Dividends</li></ul>
        <button type="button" data-file="portfolio.xlsx">Make Excel report</button></div>
      <div><h3>PowerPoint report</h3><p>About 15 slides to present or print. Charts and tables can be edited.</p>
        <ul><li>At a glance</li><li>Benchmarks</li><li>Holdings</li><li>Inside your funds</li><li>Risk</li><li>Past crashes</li><li>Attribution</li><li>Profit by stock</li><li>Theses</li><li>Valuations</li><li>Market and news</li><li>Methods</li></ul>
        <button type="button" data-file="report.pptx">Make PowerPoint report</button></div>
      <div><h3>Single lists</h3><p>One list as a CSV file, or your watchlist and saved articles together.</p>
        <form class="row"><label>List <select id="exportList"></select></label><button class="plain">Save as CSV</button></form>
        <button type="button" class="plain" data-file="saved.xlsx">Watchlist and articles to Excel</button></div>
    </div>
    <div id="exportMsg" role="status"></div>
    <p class="note dim">Theses are the notes of your trading journal. The files hold everything you wrote, so check them before you share one. Prices come from Yahoo and can be delayed.</p>`;
  $("panel-portfolio").append(section);

  const GROUPS = {portfolio: "Portfolio", saved: "Saved lists"};
  api("/api/export").then(books => $("exportList").replaceChildren(...Object.entries(books).map(([book, lists]) => {
    const group = Object.assign(document.createElement("optgroup"), {label: GROUPS[book]});
    group.append(...Object.entries(lists).map(([key, name]) => new Option(name, key)));
    return group;
  }))).catch(e => $("exportMsg").textContent = `Couldn't load the lists: ${sentence(e.message)} Reload the page to try again.`);

  // Fetched first instead of followed as a link, so that a problem shows here and not on an empty page
  async function save(path) {
    const buttons = section.querySelectorAll("button");
    buttons.forEach(b => b.disabled = true);
    $("exportMsg").textContent = /report|portfolio/.test(path) ? "Collecting prices, risk and valuations. The first report of the day can take a minute…" : "Making the file…";
    try {
      const reply = await fetch(`/api/export/${path}`, {headers: {"X-Portfolio": shownPortfolio.id}});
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
  section.addEventListener("click", e => { if (e.target.dataset.file) save(e.target.dataset.file); });
  section.querySelector("form").onsubmit = e => {
    e.preventDefault();
    if ($("exportList").value) save(`${$("exportList").value}.csv`);
  };
})();
