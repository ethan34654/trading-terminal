// A company's SEC filings with search and bookmarks, as a tab of Company research (shell.js). Uses savedItems from bookmarks.js.
(() => {
  const {add, safe, day, foot} = companyResearch;
  const FIRST = 40;    // listed before "Show more"

  function el(parent, tag, text = "", className = "") {
    const made = Object.assign(document.createElement(tag), {textContent: text, className});
    parent.append(made);
    return made;
  }

  add("filings", "SEC filings", (box, r, part) => {
    const groups = Object.entries(r.groups).filter(([key]) => r.filings.some(f => f.group === key));
    box.innerHTML = `
      <style>
        .filList{border-top:1px solid var(--line)}
        .filList>div{display:grid;grid-template-columns:104px minmax(0,1fr) auto;gap:2px 16px;padding:10px 0;border-bottom:1px solid var(--line)}
        .filList a{color:var(--text)}
        .filList .saveItem{align-self:start}
        .filMsg{margin:10px 0}
        @media (max-width:640px){.filList>div{grid-template-columns:minmax(0,1fr) auto}.filList .what{grid-column:1/-1;grid-row:2}}
      </style>
      ${r.complete ? "" : "<p style=\"color:var(--act)\">The SEC's own list isn't available for this company right now, so this is Yahoo's shorter one. It has no insider trade forms.</p>"}
      <div class="bar"><select data-id="filGroup" aria-label="Kind of filing"></select><input data-id="filFind" type="search" placeholder="Find by form, topic, person or year" aria-label="Find in the filings" style="min-width:280px"></div>
      <div data-id="filMsg" class="filMsg dim" role="status"></div>
      <div data-id="filList" class="filList"></div>
      <button type="button" data-id="filMore" class="plain" style="margin-top:10px"></button>
      <h3>Search elsewhere</h3>
      <p><a style="color:var(--text)" target="_blank" rel="noopener noreferrer" href="https://www.sec.gov/edgar/search/#/ciks=${String(r.cik).padStart(10, "0")}">Search the words inside its filings on the SEC's website</a></p>
      <p><a style="color:var(--text)" target="_blank" rel="noopener noreferrer" href="https://www.sec.gov/edgar/browse/?CIK=${r.cik}">See the SEC's full list for it</a></p>
      ${r.canadian ? '<p>This company is Canadian and also files at home. SEDAR+ has no free data feed, so search there by name: <a style="color:var(--text)" target="_blank" rel="noopener noreferrer" href="https://www.sedarplus.ca/">open SEDAR+</a></p>' : ""}
      ${foot(r, `${r.complete_since ? `The SEC's list here goes back to ${day(r.complete_since)}. ` : ""}${r.left_out ? `${r.left_out.toLocaleString("en-US")} filings are left out, ${r.price_sheets === r.left_out ? "which are" : "mostly"} older price sheets of debt and notes it sold. ` : ""}What insiders traded comes from Yahoo, by the day of the trade, so forms about the same day show the same trades. Saved filings are in the News tab, where you can add notes.`)}`;
    let group = groups.some(g => g[0] === "annual") ? "main" : "all", all = false;
    group = setup.read("filings", group, ["main", "all", ...groups.map(g => g[0])]);
    const MAIN = ["annual", "quarterly", "announcement", "proxy"];

    function build(f) {
      const row = document.createElement("div");
      const when = el(row, "div", day(f.filed));
      el(when, "small", f.form);
      const what = el(row, "div", "", "what");
      const link = el(what, "a", f.about ? `${f.name}: ${f.about}` : f.name);
      link.href = f.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      if (f.period && ["annual", "quarterly"].includes(f.group)) el(what, "small", `For the ${f.group === "annual" ? "year" : "quarter"} to ${day(f.period)}`);
      if (f.trades?.length) {    // one day can have several forms
        if (f.trades.length > 1) el(what, "small", "Trades on that day:");
        f.trades.slice(0, 3).forEach(t => el(what, "small", t));
        if (f.trades.length > 3) el(what, "small", `and ${f.trades.length - 3} more that day`);
      }
      row.append(savedItems.button({key: `filing|${f.id}`, kind: "filing", about: [r.symbol], title: `${r.name}: ${link.textContent} (${f.form})`, source: "SEC", url: f.url, time: f.filed}));
      return row;
    }

    function draw() {
      const words = part("filFind").value.toLowerCase().split(/\s+/).filter(Boolean);
      const found = r.filings.filter(f => (group === "all" || (group === "main" ? MAIN.includes(f.group) : f.group === group)) &&
        words.every(w => `${f.form} ${f.name} ${f.about} ${(f.trades || []).join(" ")} ${r.groups[f.group]} ${f.filed} ${day(f.filed)}`.toLowerCase().includes(w)));
      const shown = all ? found : found.slice(0, FIRST);
      part("filList").replaceChildren(...shown.map(build));
      part("filMsg").textContent = !found.length ? "No filings match." : `${found.length} ${found.length === 1 ? "filing" : "filings"}, newest first`;
      part("filMore").hidden = found.length <= shown.length;
      part("filMore").textContent = `Show the other ${found.length - shown.length}`;
    }
    part("filGroup").replaceChildren(...[["main", "Main reports"], ...groups, ["all", "All filings"]].map(([key, name]) => new Option(name, key, false, key === group)));
    part("filGroup").onchange = () => { group = part("filGroup").value; setup.keep("filings", group); all = false; draw(); };
    part("filFind").oninput = () => { all = false; draw(); };
    part("filMore").onclick = () => { all = true; draw(); };
    draw();
  });
})();
