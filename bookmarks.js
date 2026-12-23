// Saved articles and events with notes. Uses $, api and goToTab from index.html. news.js and events.js add its Save buttons.
const savedItems = (() => {
  const KINDS = {news: "News", earnings: "Earnings", dividend: "Dividend", split: "Stock split", insider: "Insider trade", rating: "Analyst rating", filing: "Company report"};
  const section = document.createElement("section");
  section.id = "savedBox";
  section.innerHTML = `
    <style>
      .saveItem{background:none;color:var(--dim);padding:0;text-decoration:underline;font-weight:400}
      #savedBox .dim,#savedMsg{color:var(--dim)}
      #savedMsg:not(:empty){margin:8px 0}
      #savedList article{padding:12px 0;border-top:1px solid var(--line)}
      #savedList article:first-child{border-top:0}
      #savedList h3{font-size:15px;margin:2px 0;overflow-wrap:anywhere}
      #savedList a{color:var(--text)}
      #savedList textarea{display:block;width:100%;min-height:60px;margin:8px 0;font:inherit;color:inherit;background:var(--bg);border:1px solid var(--line);padding:7px 10px;resize:vertical}
    </style>
    <div class="row listHead"><h2>Saved articles and events</h2>
      <input id="savedFind" type="search" placeholder="Find by stock, title or note" aria-label="Find in saved articles and events"></div>
    <div id="savedMsg" role="status">Loading…</div>
    <div id="savedList"></div>`;
  $("panel-news").append(section);

  let items = new Map();    // by key
  let loaded = false;
  const buttons = new Set();

  function add(parent, tag, text = "", className = "") {
    const el = document.createElement(tag);
    el.textContent = text;    // headlines come from other websites, so never as HTML
    el.className = className;
    parent.append(el);
    return el;
  }
  const when = iso => new Date(iso.length > 10 ? iso : iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});

  function label(b) {
    const item = items.get(b.item.key);
    b.textContent = !item ? "Save" : item.note ? "Saved, see note" : "Saved, add a note";
    b.setAttribute("aria-label", `${b.textContent}: ${b.item.title}`);
    b.disabled = !loaded;
  }
  function relabel() {
    for (const b of buttons) b.isConnected ? label(b) : buttons.delete(b);
  }

  // A button that saves an article or event, and then leads to its note
  function button(item) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "saveItem";
    b.item = item;
    label(b);
    setTimeout(() => buttons.add(b));    // once it's on the page
    b.onclick = async () => {
      if (items.has(item.key)) return open(item.key);
      b.disabled = true;
      try {
        const saved = await api("/api/bookmarks", item);
        items = new Map([[saved.key, saved], ...items]);
        draw();
        b.focus();
      } catch (e) {
        label(b);
        b.textContent = `Couldn't save it: ${sentence(e.message)} Try again`;
      }
    };
    return b;
  }

  function open(key) {
    goToTab("news");    // the company page has Save buttons too
    $("savedFind").value = "";
    filter();
    const box = [...$("savedList").children].find(el => el.item.key === key);
    bringUp(box, {behavior: "smooth", block: "center"});
    box.querySelector("textarea").focus({preventScroll: true});
  }

  function filter() {
    const find = $("savedFind").value.trim().toLowerCase();
    let shown = 0;
    for (const el of $("savedList").children) {
      const {about, title, source, note} = el.item;
      el.hidden = !`${about.join(" ")} ${title} ${source} ${note}`.toLowerCase().includes(find);
      shown += !el.hidden;
    }
    $("savedMsg").textContent = !loaded ? $("savedMsg").textContent
      : !items.size ? "Nothing saved yet. Click Save next to an article or event to keep it here with your own note."
      : shown ? "" : "Nothing saved matches that.";
  }

  function build(item) {
    const box = document.createElement("article");
    box.item = item;
    add(box, "div", `${item.about.join(", ")} · ${KINDS[item.kind] || item.kind} · ${when(item.time)}`, "dim");
    const title = add(box, "h3");
    if (item.url) {
      const link = add(title, "a", item.title);
      link.href = item.url;    // bookmarks.py only lets http and https links through
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    } else title.textContent = item.title;
    if (item.source) add(box, "div", `Source: ${item.source}`, "dim");
    const note = add(box, "textarea");
    note.value = item.note;
    note.maxLength = 5000;
    note.placeholder = "Your note";
    note.setAttribute("aria-label", `Your note on ${item.title}`);
    const row = add(box, "div", "", "row");
    const save = add(row, "button", "Save note");
    const remove = add(row, "button", "Remove", "plain");
    const says = add(row, "span", "", "dim");
    says.setAttribute("role", "status");
    save.disabled = true;
    note.oninput = () => {
      save.disabled = note.value.trim() === box.item.note;
      says.textContent = save.disabled ? "" : "Not saved yet";
    };
    save.onclick = async () => {
      const sent = note.value;
      save.disabled = true;
      try {
        box.item = await api(`/api/bookmarks/${item.id}`, {note: sent}, "PUT");
        items.set(item.key, box.item);
        relabel();
        says.textContent = note.value === sent ? "Note saved" : "Not saved yet";
      } catch (e) {
        says.textContent = `Couldn't save the note: ${e.message}`;
      }
      save.disabled = note.value.trim() === box.item.note;
    };
    remove.onclick = async () => {
      if ((box.item.note || note.value.trim()) && !remove.sure) {    // a note can't be brought back
        remove.sure = true;
        remove.textContent = "Remove it and its note";
        setTimeout(() => { remove.sure = false; remove.textContent = "Remove"; }, 6000);
        return;
      }
      try {
        await api(`/api/bookmarks/${item.id}`, null, "DELETE");
        items.delete(item.key);
        draw();
      } catch (e) {
        says.textContent = `Couldn't remove it: ${e.message}`;
      }
    };
    return box;
  }

  // Keeps the boxes that are already there, so a note being written isn't lost
  function draw() {
    const before = new Map([...$("savedList").children].map(el => [el.item.key, el]));
    $("savedList").replaceChildren(...[...items.values()].map(item => before.get(item.key) || build(item)));
    filter();
    relabel();
  }

  async function load() {
    try {
      items = new Map((await api("/api/bookmarks")).map(item => [item.key, item]));
      loaded = true;
      draw();
    } catch (e) {
      $("savedMsg").textContent = `Couldn't load what you saved: ${e.message}`;
    }
  }
  $("savedFind").oninput = filter;
  document.addEventListener("autorefresh", () => { if (!loaded) load(); });
  load();
  return {button, kinds: KINDS};
})();
