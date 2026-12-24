// Market news section. Uses $, api and clock from index.html, and savedItems from bookmarks.js.
(() => {
  const HOUR = 60 * 60 * 1000, RETRY = 5 * 60 * 1000;
  const section = document.createElement("section");
  section.innerHTML = `
    <style>
      #newsHead{justify-content:space-between}
      #newsHead h2{margin:0}
      #newsMsg{min-height:20px;margin:8px 0;color:var(--dim)}
      /* Every article is a third of the box, so exactly 3 show at a time */
      #newsBox{height:33em;overflow-y:auto;border:1px solid var(--line)}
      #newsWide{display:grid;gap:16px}
      #newsStocks{display:none}
      @media (min-width:900px){#newsWide:has(#newsStocks:not(:empty)):has(#newsBox:not([hidden])){grid-template-columns:minmax(0,1fr) 340px}#newsWide:has(#newsStocks:not(:empty)) #newsBox{height:37em}#newsStocks:not(:empty){display:block}}
      #newsBox article{height:33.333%;padding:0 12px;border-bottom:1px solid var(--line);display:flex;flex-direction:column;justify-content:center;gap:2px}
      #newsBox article:last-child{border-bottom:0}
      #newsBox h3{font-size:15px;margin:0}
      #newsBox p{margin:0}
      #newsBox h3,#newsBox p{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;overflow-wrap:anywhere;flex-shrink:0}
      #newsBox .about,#newsBox .from{color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex-shrink:0}
      #newsBox .about .saveItem{float:right;margin-left:12px}
      #newsBox b{color:var(--act);font-weight:600}
      #newsBox a{color:var(--text)}
    </style>
    <div id="newsHead" class="row"><h2 id="newsTitle">News for your stocks and the market</h2>
      <button type="button" id="newsRefresh" class="plain">Refresh news</button></div>
    <div id="newsMsg" role="status">Loading…</div>
    <div id="newsWide"><div id="newsBox" tabindex="0" role="region" aria-labelledby="newsTitle" hidden></div><div id="newsStocks"></div></div>`;
  $("panel-news").prepend(section);    // above the saved articles from bookmarks.js

  // Headlines come from other websites, so they only ever go in as text, never as HTML.
  function add(parent, tag, text, className = "") {
    const el = document.createElement(tag);
    el.textContent = text;
    el.className = className;
    parent.append(el);
    return el;
  }

  function draw(articles) {
    $("newsBox").replaceChildren(...articles.map(a => {
      const box = document.createElement("article");
      const about = add(box, "div", "", "about");
      add(about, "b", a.about.join(", "));
      about.append(` · ${new Date(a.time).toLocaleString("en-US", {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"})}`);
      about.append(savedItems.button({key: a.url, kind: "news", about: a.about, title: a.title, source: a.source, url: a.url, time: a.time}));
      add(box, "h3", a.title);
      if (a.summary) add(box, "p", a.summary);
      const from = add(box, "div", "Source: ", "from");
      const link = add(from, "a", a.source);
      link.href = a.url;    // news.py only lets http and https links through
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      if (a.site !== a.source) from.append(` (${a.site})`);
      return box;
    }));
    $("newsBox").hidden = !articles.length;
    $("newsBox").scrollTop = 0;
  }

  let timer, due = 0;
  function schedule(wait) {
    due = Date.now() + wait;
    clearTimeout(timer);
    timer = setTimeout(autoUpdate, wait);
  }

  async function update(fresh) {
    if ($("newsRefresh").disabled) return;
    $("newsRefresh").disabled = true;
    if (fresh) $("newsMsg").textContent = "Getting the latest news…";
    let wait = RETRY;
    try {
      const r = await api(`/api/news${fresh ? "?fresh=true" : ""}`);
      draw(r.articles);
      const at = new Date(Date.now() - r.age * 1000).toLocaleTimeString();
      $("newsMsg").textContent = `Updated at ${at}. Updates every hour.` +
        (r.articles.length ? "" : " No news from the last 7 days was found.") +
        (r.failed.length ? ` Couldn't reach ${r.failed.join(" or ")} for some of it.` : "");
      wait = Math.max(HOUR - r.age * 1000, 1000);
    } catch (e) {
      $("newsMsg").textContent = `Couldn't update the news at ${clock()}: ${e.message}`;
    }
    $("newsRefresh").disabled = false;
    schedule(wait);
  }

  // A hidden tab waits, then catches up when you come back to it.
  function autoUpdate() {
    if (!document.hidden && Date.now() >= due) update(false);
  }
  document.addEventListener("visibilitychange", autoUpdate);
  $("newsRefresh").onclick = () => update(true);
  update(false);
})();
