// A company's SEC filings with search and bookmarks, as a tab of Company research (shell.js). Uses savedItems from bookmarks.js.
(() => {
  const {add, safe, day, compact, none, foot} = companyResearch;
  const FIRST = 40;    // listed before "Show more"

  function el(parent, tag, text = "", className = "") {
    const made = Object.assign(document.createElement(tag), {textContent: text, className});
    parent.append(made);
    return made;
  }

  // Who traded what, read from an insider form when asked
  function insiderButton(f, cik, under) {
    const b = Object.assign(document.createElement("button"), {type: "button", className: "link", textContent: "Show who and what"});
    b.onclick = async () => {
      b.disabled = true;
      b.textContent = "Loading…";
      try {
        const r = await api(`/api/insider-form/${cik}/${f.id}/${encodeURIComponent(f.document.split("/").at(-1))}`);
        const people = r.people.map(p => `${p.name}${p.role ? ` (${p.role})` : ""}`).join(", ");
        const box = el(under, "div");
        box.innerHTML = `<b>${safe(people)}</b>` + (r.trades.length ? `<table style="margin-top:4px"><tr><th>Date</th><th>What</th><th>Shares</th><th>Price</th><th>Held after</th></tr>
          ${r.trades.map(t => `<tr><td>${t.date ? day(t.date) : none}</td><td>${safe(t.what)}</td><td class="${t.got ? "up" : "down"}">${t.got ? "+" : "−"}${t.shares == null ? "?" : t.shares.toLocaleString("en-US")}</td><td>${t.price ? money(t.price) : none}</td><td>${t.after == null ? none : compact(t.after)}</td></tr>`).join("")}</table>` : '<div class="dim">No trades of ordinary shares in it.</div>') +
          (r.options ? `<div class="dim">It also reports ${r.options} ${r.options === 1 ? "trade" : "trades"} of options or share units.</div>` : "") +
          (r.planned ? '<div class="dim">Made under a plan that was set up earlier.</div>' : "");
        b.remove();
      } catch (e) {
        b.disabled = false;
        b.textContent = `${e.message} Try again`;
      }
    };
    return b;
  }

  add("filings", "SEC filings", (box, r) => {
    const groups = Object.entries(r.groups).filter(([key]) => r.filings.some(f => f.group === key));
    box.innerHTML = `
      <style>
        #filList{border-top:1px solid var(--line)}
        #filList>div{display:grid;grid-template-columns:104px minmax(0,1fr) auto;gap:2px 16px;padding:10px 0;border-bottom:1px solid var(--line)}
        #filList a{color:var(--text)}
        #filList .saveItem{align-self:start}
        #filMsg{margin:10px 0}
        @media (max-width:640px){#filList>div{grid-template-columns:minmax(0,1fr) auto}#filList .what{grid-column:1/-1;grid-row:2}}
      </style>
      ${r.complete ? "" : "<p style=\"color:var(--act)\">The SEC's website isn't answering, so this is Yahoo's shorter list. It has no insider trade forms. The app asks the SEC again after 15 minutes.</p>"}
      <div class="bar"><select id="filGroup" aria-label="Kind of filing"></select><input id="filFind" type="search" placeholder="Find by form, topic or year" aria-label="Find in the filings" style="min-width:240px"></div>
      <div id="filMsg" class="dim" role="status"></div>
      <div id="filList"></div>
      <button type="button" id="filMore" class="plain" style="margin-top:10px"></button>
      <h3>Search elsewhere</h3>
      <p><a style="color:var(--text)" target="_blank" rel="noopener noreferrer" href="https://www.sec.gov/edgar/search/#/ciks=${String(r.cik).padStart(10, "0")}">Search the words inside its filings on the SEC's website</a></p>
      ${r.canadian ? '<p>This company is Canadian and also files at home. SEDAR+ has no free data feed, so search there by name: <a style="color:var(--text)" target="_blank" rel="noopener noreferrer" href="https://www.sedarplus.ca/">open SEDAR+</a></p>' : ""}
      ${foot(r, `${r.complete_since ? `The SEC's list here goes back to ${day(r.complete_since)}. ` : ""}${r.left_out ? `${r.left_out} older filings are left out. ` : ""}Saved filings are in the News tab, where you can add notes.`)}`;
    let group = groups.some(g => g[0] === "annual") ? "main" : "all", all = false;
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
      if (["3", "4", "5", "4/A", "3/A", "5/A"].includes(f.form) && f.document.endsWith(".xml")) el(what, "div").append(insiderButton(f, r.cik, what));
      row.append(savedItems.button({key: `filing|${f.id}`, kind: "filing", about: [r.symbol], title: `${r.name}: ${link.textContent} (${f.form})`, source: "SEC", url: f.url, time: f.filed}));
      return row;
    }

    function draw() {
      const words = $("filFind").value.toLowerCase().split(/\s+/).filter(Boolean);
      const found = r.filings.filter(f => (group === "all" || (group === "main" ? MAIN.includes(f.group) : f.group === group)) &&
        words.every(w => `${f.form} ${f.name} ${f.about} ${r.groups[f.group]} ${f.filed} ${day(f.filed)}`.toLowerCase().includes(w)));
      const shown = all ? found : found.slice(0, FIRST);
      $("filList").replaceChildren(...shown.map(build));
      $("filMsg").textContent = !found.length ? "No filings match." : `${found.length} ${found.length === 1 ? "filing" : "filings"}, newest first`;
      $("filMore").hidden = found.length <= shown.length;
      $("filMore").textContent = `Show the other ${found.length - shown.length}`;
    }
    $("filGroup").replaceChildren(...[["main", "Main reports"], ...groups, ["all", "All filings"]].map(([key, name]) => new Option(name, key, false, key === group)));
    $("filGroup").onchange = () => { group = $("filGroup").value; all = false; draw(); };
    $("filFind").oninput = () => { all = false; draw(); };
    $("filMore").onclick = () => { all = true; draw(); };
    draw();
  });
})();
