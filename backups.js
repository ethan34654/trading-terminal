// The section "Backups" in the Data & models tab. Also sends what the browser remembers to the app, so that the copies have it.
// Uses $, api, safe, clock, when, day, sentence and shownPortfolio from index.html, and elements.js.
(() => {
  const {el, button, remover} = elements;
  const SETTINGS_MS = 60 * 1000, SAID = "put back";
  const section = el("section", {id: "backups"});
  section.innerHTML = `
    <style>
      #backupNotice{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:center;padding:5px 12px;background:var(--panel);border:1px solid var(--line);border-left:3px solid var(--act);border-radius:4px}
      #backupNotice.bad{border-left-color:var(--down)}
      #backupList:empty{display:none}
      #backups .dim{color:var(--dim)}
      #backups #backupList{list-style:none;margin:10px 0 0;padding:0;max-height:360px;overflow:auto;border-top:1px solid var(--line)}
      #backupList li{display:grid;grid-template-columns:minmax(150px,220px) minmax(0,1fr) auto;gap:2px 16px;align-items:center;padding:6px 0;border-bottom:1px solid var(--line)}
      #backupFolder{overflow-wrap:anywhere}
      @media (max-width:640px){#backupList li{grid-template-columns:minmax(0,1fr) auto}#backupList li>:nth-child(2){grid-row:2;grid-column:1/-1}}
    </style>
    <h2>Backups</h2>
    <p class="dim">The app saves a copy of your trades, notes, watchlist, layout and settings every day it runs.</p>
    <div class="row"><button type="button" id="backupNow" class="plain">Save a copy now</button><span id="backupMsg" role="status"></span></div>
    <ul id="backupList" tabindex="0" aria-label="Backups"></ul>
    <p class="note" id="backupNote"></p>`;
  $("panel-quality").append(section);

  const notice = el("div", {id: "backupNotice", hidden: true, role: "status"});
  $("notices").append(notice);
  function tell(text, bad = false) {
    notice.replaceChildren(el("span", {}, text), button("Close", () => notice.hidden = true, {className: "link"}));
    notice.classList.toggle("bad", bad);
    notice.hidden = false;
  }

  // ---------------------------------------------------------------- what the browser remembers
  let sent = null, still = false, busy = false;    // still: a restored copy is about to replace it
  const remembered = () => JSON.stringify({values: Object.fromEntries(Object.entries(localStorage))});
  async function sendSettings(leaving = false) {
    if (still) return;
    try {
      const now = remembered();
      if (now === sent) return;
      if (leaving) {    // the page may be gone before an answer comes, and the browser only finishes small requests then
        fetch("/api/settings", {method: "PUT", keepalive: true, headers: {"Content-Type": "application/json", "X-Portfolio": shownPortfolio.id}, body: now}).catch(() => {});
        return;
      }
      await api("/api/settings", JSON.parse(now), "PUT");
      sent = now;
    } catch { /* the next time sends it */ }
  }
  setTimeout(sendSettings, 10000);    // after what the page needs first
  setInterval(sendSettings, SETTINGS_MS);
  document.addEventListener("visibilitychange", () => { if (document.hidden) sendSettings(true); });

  // ---------------------------------------------------------------- backups
  const KINDS = {daily: "Daily", yours: "Saved by you", "before-restore": "Before you put back a copy", older: "Before a change of the trades file"};
  const many = (n, what) => `${n.toLocaleString("en-US")} ${what}${n === 1 ? "" : "s"}`;
  const size = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : `${(n / 1e6).toFixed(1)} MB`;
  function row(c) {
    const what = c.inside ? `${many(c.inside.trades, "trade")}${c.inside.last ? `, the last one on ${day(c.inside.last)}` : ""}` : "Can't be read";
    const back = remover("Put back", "Replace everything with this copy?", () => restore(c), `Put back the copy of ${when(c.at)}`);
    back.disabled = !c.inside || busy;
    return el("li", {}, el("span", {}, when(c.at)), el("span", {className: "dim"}, `${KINDS[c.kind]}. ${what}. ${size(c.size)}`), back);
  }
  async function drawBackups() {
    try {
      const r = await api("/api/backups");
      $("backupList").replaceChildren(...r.copies.map(row));
      $("backupNote").innerHTML = `The copies are in the folder <span id="backupFolder">${safe(r.folder)}</span>. The app keeps those of the last ${r.days} days it ran, and the first one of each of the last ${r.months} months. ` +
        "Copy that folder to another place now and then, because it is lost too if the computer breaks. Putting back a copy replaces the trades, notes and settings of all portfolios with those of that moment. What you have now is saved first, so you can go back.";
      if (r.problem) tell(r.problem, true);
    } catch (e) {
      $("backupMsg").textContent = `Couldn't list the backups: ${e.message}`;
    }
  }
  $("backupNow").onclick = async () => {
    $("backupNow").disabled = true;
    try {
      await sendSettings();
      await api("/api/backups", {});
      $("backupMsg").textContent = `Saved a copy at ${clock()}`;
      await drawBackups();
    } catch (e) {
      $("backupMsg").textContent = e.message;
    }
    $("backupNow").disabled = busy;
  };
  function work(on) {
    busy = on;
    for (const b of [$("backupNow"), ...$("backupList").querySelectorAll("button")]) b.disabled = on;
  }
  async function restore(copy) {
    if (busy) return;
    work(true);
    try {
      await sendSettings();
      const r = await api("/api/backups/restore", {name: copy.name});
      if (r.settings) {
        try {
          localStorage.clear();
          for (const [key, value] of Object.entries(r.settings)) localStorage.setItem(key, value);
        } catch { /* the trades are back all the same */ }
      }
      still = true;
      try { sessionStorage.setItem(SAID, `The copy of ${when(copy.at)} is back. What you had before is in the list of backups, under Data & models`); } catch { /* then it only reloads */ }
      return location.reload();    // everything on the page is from before
    } catch (e) {
      tell(sentence(e.message), true);
    }
    work(false);
    drawBackups();
  }

  try {
    const says = sessionStorage.getItem(SAID);
    sessionStorage.removeItem(SAID);
    if (says) tell(sentence(says));
  } catch { /* nothing to say */ }

  const isOpen = () => $("panel-quality").classList.contains("open");
  const onOpen = () => { if (isOpen()) drawBackups(); };
  addEventListener("hashchange", onOpen);
  onOpen();
  api("/api/backups").then(r => { if (r.problem) tell(r.problem, true); }).catch(() => {});
})();
