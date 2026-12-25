// How the page looks and folds: the height of the top bar, dark and light, folding sections, the buttons with long
// explanations, gray bars while something loads, and the logos and small price lines of stocks.
// Runs before the sections are made and finishes each one when it appears. Uses $, api, logos and bringUp's "unfold" from index.html.
(() => {
  const read = (key, otherwise) => { try { return JSON.parse(localStorage.getItem(key)) ?? otherwise; } catch { return otherwise; } };
  const keep = (key, value) => { try { localStorage.setItem(key, value); } catch {} };    // works without, until the page is reloaded

  // ---------------------------------------------------------------- the part of the top bar that stays in view
  const top = $("top");
  const measure = () => {
    const look = getComputedStyle(top);
    document.documentElement.style.setProperty("--top", look.position === "sticky" ? `${top.offsetHeight + parseFloat(look.top)}px` : "0px");
  };
  new ResizeObserver(measure).observe(top);
  addEventListener("resize", measure);
  measure();

  // ---------------------------------------------------------------- dark and light
  const theme = $("theme");
  const nameTheme = () => theme.title = theme.ariaLabel = isLight() ? "Switch to dark" : "Switch to light";
  theme.onclick = () => {
    const next = isLight() ? "dark" : "light";
    const change = () => {
      document.documentElement.dataset.theme = next;
      keep("theme", next);
      nameTheme();
      document.dispatchEvent(new Event("themechange"));    // the charts listen for this
    };
    // The browser fades from a picture of the old page to the new one, so the charts change together with the rest.
    // An older browser, or a computer that is set to less motion, switches at once
    if (!document.startViewTransition || matchMedia("(prefers-reduced-motion:reduce)").matches) return change();
    document.startViewTransition(change).ready.catch(() => {});    // the browser can skip the fade, and the page has changed all the same
  };
  nameTheme();

  // ---------------------------------------------------------------- sections that fold
  const LONG_TABS = ["panel-portfolio", "panel-research"];    // these start folded, except for their first section
  const FIRST = ["Holdings", "Company research"];
  const folds = read("folds", {});    // {tab and title: whether you left it open}
  const isOpen = section => folds[section.foldKey] ?? (!LONG_TABS.includes(section.closest("#panels>.panel").id) || FIRST.includes(section.foldTitle));

  function fold(section, open) {
    section.classList.toggle("folded", !open);
    section.querySelector(".fold").setAttribute("aria-expanded", open);
  }
  function setFold(section, open) {
    folds[section.foldKey] = open;
    keep("folds", JSON.stringify(folds));
    fold(section, open);
    section.closest("#panels>.panel").dispatchEvent(new Event("folded"));
  }

  // Puts the title in a button. Again if a script writes another title
  function dress(title) {
    const section = title.closest("section");
    if (!section || title.querySelector(".fold") || section.querySelector("h2") !== title || section.closest("#panel-dashboard")) return;
    const button = Object.assign(document.createElement("button"), {type: "button", className: "fold"});
    button.append(...title.childNodes);
    title.replaceChildren(button);
    title.classList.add("head");
    if (!section.foldKey) {
      section.foldTitle = button.textContent.trim();
      section.foldKey = `${section.closest("#panels>.panel").id.slice(6)}: ${title.id || section.foldTitle}`;
      section.addEventListener("unfold", () => setFold(section, true));
    }
    button.onclick = () => setFold(section, section.classList.contains("folded"));
    fold(section, isOpen(section));
    offerNotes(section);
  }

  // One button for a whole tab, next to the links to its sections
  window.foldAll = panel => {
    const button = Object.assign(document.createElement("button"), {type: "button"});
    const sections = () => [...panel.querySelectorAll("section")].filter(s => s.foldKey);
    const name = () => button.textContent = sections().some(s => s.classList.contains("folded")) ? "Open all" : "Close all";
    button.onclick = () => {
      const open = button.textContent === "Open all";
      sections().forEach(s => setFold(s, open));
    };
    panel.addEventListener("folded", name);
    name();
    return button;
  };

  // ---------------------------------------------------------------- long explanations behind a button
  // Everything with the class "note" is hidden where it stands, and the button shows a copy below the title
  const notesOf = section => [...section.querySelectorAll(".note:not([hidden],.loading)")].filter(n => n.textContent.trim() && !n.getClientRects().length && n.parentElement.getClientRects().length);

  function offerNotes(section) {
    const title = section.querySelector(".head"), notes = notesOf(section);
    let button = title.querySelector(".info");
    if (!notes.length) {
      if (button) closeNotes(section), button.remove();
      return;
    }
    if (!button) {
      button = Object.assign(document.createElement("button"), {type: "button", className: "info", title: "More about this section", ariaLabel: `More about ${section.foldTitle}`, ariaExpanded: "false"});
      button.onclick = () => button.ariaExpanded === "true" ? closeNotes(section) : openNotes(section);
      title.append(button);
    }
    if (section.aboutBox) fillNotes(section, notes);
  }
  function fillNotes(section, notes) {
    const copies = notes.map(note => {
      const copy = document.createElement(note.tagName === "UL" ? "ul" : "div");
      copy.innerHTML = note.innerHTML;    // it was on the page already
      copy.querySelectorAll("[id]").forEach(e => e.removeAttribute("id"));
      return copy;
    });
    if (copies.map(c => c.outerHTML).join("") !== section.aboutBox.innerHTML) section.aboutBox.replaceChildren(...copies);
  }
  function openNotes(section) {
    const title = section.querySelector(".head"), row = title.parentElement.classList.contains("row") ? title.parentElement : title;
    section.aboutBox = Object.assign(document.createElement("div"), {className: "about"});
    fillNotes(section, notesOf(section));
    row.after(section.aboutBox);
    title.querySelector(".info").ariaExpanded = "true";
  }
  function closeNotes(section) {
    section.aboutBox?.remove();
    section.aboutBox = null;
    section.querySelector(".info").ariaExpanded = "false";
  }

  // ---------------------------------------------------------------- gray bars while something loads
  const MESSAGES = "[role=status],.note,.loadable";
  const BUSY = /^(Loading|Working|Calculating|Running|Simulating|Trying|Downloading|Getting|Asking|Checking about)\b[^]*…$/;
  const drawn = place => [...place.querySelectorAll("tr:nth-child(2),svg,canvas,article")].some(e => e.getClientRects().length);
  const DONE = /^(Added|Saved|Withdrew|Removed|Bought|Sold|Exchanged|Placed|Order placed|Started over)\b/;
  const EMPTY = /^(You don't (own|have)|Nothing|No\b|None\b|This needs at least)/;
  function mark(message) {
    const text = message.textContent.trim(), failed = /^(Couldn't|Can't)\b/.test(text) || [...failures].some(f => text.includes(f));
    if (message.matches("[role=status]")) {
      message.classList.toggle("failed", failed);
      message.classList.toggle("quiet", !failed && EMPTY.test(text));
      message.classList.toggle("done", !failed && DONE.test(text));
    }
    const busy = !message.childElementCount && BUSY.test(message.textContent.trim());
    const place = message.closest("section");
    message.classList.toggle("loading", busy && !(place && drawn(place)));    // old numbers stay on screen while new ones load
  }

  // ---------------------------------------------------------------- what changes on the page
  const touched = new Set();
  let waiting = 0;
  function look() {
    waiting = 0;
    for (const section of touched) if (section.isConnected && section.foldKey) offerNotes(section);
    touched.clear();
    drawLines();
  }
  new MutationObserver(changes => {
    for (const {target, addedNodes} of changes) {
      if (target.closest(".about,.info")) continue;
      if (target.nodeName === "H2") dress(target);
      const message = target.closest(MESSAGES);
      if (message) mark(message);
      for (const node of addedNodes) {
        if (node.nodeType !== 1 || node.nodeName === "TBODY" || node.nodeName === "TR") continue;
        if (node.nodeName === "H2") dress(node);
        node.querySelectorAll("h2").forEach(dress);
        if (node.matches(MESSAGES)) mark(node);
        node.querySelectorAll(MESSAGES).forEach(mark);
      }
      const section = target.closest("section");
      if (section) touched.add(section);
    }
    waiting ||= setTimeout(look, 60);
  }).observe($("panels"), {childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"]});
  $("panels").querySelectorAll("h2").forEach(dress);

  // ---------------------------------------------------------------- the numbers of a chart next to the mouse
  // A chart writes what you point at in the line right after it, with the class "read". A mouse gets that in a bubble,
  // and the line itself is for a finger and the keyboard
  let line = null, idle = "";
  const readLine = e => {
    for (let at = e.target; at && at !== document; at = at.parentNode) if (at.nextElementSibling?.classList.contains("read")) return at.nextElementSibling;
    return null;
  };
  const leaveChart = () => {
    if (!line) return;
    line.style.visibility = "";
    line = null;
    hideBubble();
  };
  document.addEventListener("pointermove", e => {    // on its way down, so before the chart writes
    const found = e.pointerType === "mouse" ? readLine(e) : null;
    if (found !== line) {
      leaveChart();
      line = found;
      idle = found?.innerHTML;
    }
    if (found) requestAnimationFrame(() => {
      if (line !== found) return;
      const says = found.innerHTML, [, title, rest] = says.match(/^([^:<]{1,80}): ([^]+)$/) || [, "", says];
      found.style.visibility = says === idle ? "" : "hidden";
      if (says === idle) hideBubble();
      else showBubble(`${title ? `<b>${title}</b>` : ""}<span>${rest}</span>`, e.clientX, e.clientY);
    });
  }, true);
  document.documentElement.addEventListener("pointerleave", leaveChart);
  document.addEventListener("scroll", () => { leaveChart(); hideBubble(); }, true);

  // ---------------------------------------------------------------- logos and price lines of stocks
  // Neither event bubbles, so they are caught on their way down. Without a logo the letters below it stay
  document.addEventListener("load", e => {
    if (!e.target.matches?.(".logo img")) return;
    e.target.classList.add("there");
    logos.add(decodeURIComponent(e.target.src.split("/").pop()));
  }, true);
  document.addEventListener("error", e => { if (e.target.matches?.(".logo img")) e.target.remove(); }, true);

  const LINE_MS = 30 * 60 * 1000, RETRY_MS = 3 * 60 * 1000;
  const lines = new Map();    // {ticker: {closes, again}}. closes is null while there are none
  function picture(symbol, closes) {
    const low = Math.min(...closes), high = Math.max(...closes), move = closes.at(-1) / closes[0] - 1;
    const points = closes.map((c, i) => `${(i / (closes.length - 1) * 84).toFixed(1)},${(22 - (c - low) / (high - low || 1) * 20).toFixed(1)}`).join(" ");
    const says = `${symbol} ${move >= 0 ? "up" : "down"} ${Math.abs(move * 100).toFixed(1)}% over the past month`;
    return `<svg viewBox="0 0 84 24" role="img" aria-label="${says}"><title>${says}</title><polyline points="${points}" fill="none" stroke="var(--${move >= 0 ? "up" : "down"})" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
  }
  async function drawLines() {
    const places = [...document.querySelectorAll(".monthLine")], now = Date.now();
    for (const place of places) {
      const known = lines.get(place.dataset.line)?.closes;
      if (known && place.drawnFrom !== known) {
        place.innerHTML = picture(place.dataset.line, known);
        place.drawnFrom = known;
      }
    }
    const wanted = [...new Set(places.map(p => p.dataset.line))].filter(s => !(lines.get(s)?.again > now));
    if (!wanted.length) return;
    wanted.forEach(s => lines.set(s, {closes: lines.get(s)?.closes, again: now + RETRY_MS}));    // asked for, so not again
    const found = await api(`/api/lines?symbols=${wanted.map(encodeURIComponent).join(",")}`).catch(() => ({}));
    for (const [symbol, closes] of Object.entries(found)) if (closes.length > 1) lines.set(symbol, {closes, again: Date.now() + LINE_MS});
    if (Object.keys(found).length) drawLines();
  }
  document.addEventListener("autorefresh", drawLines);
})();
