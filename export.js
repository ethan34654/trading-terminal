// Export of your portfolio, watchlist and saved articles to Excel or CSV. Uses $, api and shownPortfolio from index.html.
(() => {
  const section = document.createElement("section");
  section.id = "exportBox";
  section.innerHTML = `
    <style>
      #exportBox form{margin-top:12px}
      #exportMsg{min-height:20px;margin:8px 0 0;color:var(--act)}
      #exportBox .dim{color:var(--dim);margin:8px 0 0;max-width:90ch}
    </style>
    <h2>Export</h2>
    <p>Save the open portfolio, or your watchlist and saved articles, as a file for Excel, Google Sheets or Numbers. <span class="note">An Excel file has every list on its own sheet, and a CSV file has one list.</span></p>
    <div class="row">
      <button type="button" data-book="portfolio">Portfolio to Excel</button>
      <button type="button" data-book="saved">Watchlist and articles to Excel</button>
    </div>
    <form class="row">
      <label>One list <select id="exportList"></select></label>
      <button class="plain">Save as CSV</button>
    </form>
    <div id="exportMsg" role="status"></div>
    <p class="note dim">The files hold everything you wrote, such as trade notes, so check them before you share one. Prices come from Yahoo and can be delayed.</p>`;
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
    $("exportMsg").textContent = "Making the file…";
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
  section.addEventListener("click", e => { if (e.target.dataset.book) save(`${e.target.dataset.book}.xlsx`); });
  section.querySelector("form").onsubmit = e => {
    e.preventDefault();
    if ($("exportList").value) save(`${$("exportList").value}.csv`);
  };
})();
