// Remembers how you left each tab: its lists, checkboxes, views, and the company, fund or option chain that was open.
// A section names what it wants remembered, right after it made its boxes and before it loads anything. Uses $ from index.html.
// What you type into a form that trades or orders isn't remembered, and neither is a search for words.
const setup = (() => {
  const KEY = "setup";
  let saved = {};
  try {
    const kept = JSON.parse(localStorage.getItem(KEY));
    if (kept && typeof kept === "object" && !Array.isArray(kept)) saved = kept;
  } catch { /* nothing usable was saved */ }

  // For a choice that isn't a box on the page, such as a view with its own buttons. allowed: the choices there are now, if known
  function read(key, otherwise, allowed) {
    const value = Object.hasOwn(saved, key) ? saved[key] : otherwise;
    return value !== null && typeof value === typeof otherwise && (!allowed || allowed.includes(value)) ? value : otherwise;
  }
  function keep(key, value) {
    if (JSON.stringify(saved[key]) === JSON.stringify(value)) return;
    saved[key] = value;
    try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* lasts until the page is closed */ }
  }

  const valueOf = box => box.type === "checkbox" ? box.checked : box.value;
  function put(box, value) {
    if (typeof value !== typeof valueOf(box)) return;
    if (box.type === "checkbox") box.checked = value;
    else if (box.nodeName !== "SELECT" || [...box.options].some(o => o.value === value)) box.value = value;
  }

  // Lists, checkboxes and sliders by their id. Only what you change yourself is saved, not what the page sets
  function boxes(...ids) {
    for (const id of ids) put($(id), saved[id]);
    for (const id of ids) $(id).addEventListener("change", e => {
      if (e.isTrusted) setTimeout(() => ids.forEach(one => keep(one, valueOf($(one)))));    // after the section, which can change another box because of this one
    });
  }

  // The same for a list that gets its choices later. Until then it has only the saved one, which the section finds as its choice
  function later(...ids) {
    for (const id of ids) {
      const list = $(id), value = saved[id];
      if (typeof value === "string" && value && ![...list.options].some(o => o.value === value)) {
        const own = new Option(value, value, false, true);
        list.append(own);
        const filled = new MutationObserver(() => {
          const real = [...list.options].find(o => o !== own && o.value === value), chosen = own.selected;
          if (own.isConnected && !real) return;
          filled.disconnect();
          own.remove();
          if (real && chosen) real.selected = true;
        });
        filled.observe(list, {childList: true, subtree: true});
      }
      boxes(id);
    }
  }

  // A group of checkboxes, by the ones that are off, so that a kind added in a later version starts on
  function group(id) {
    const all = () => [...$(id).querySelectorAll("input[type=checkbox]")], off = read(id, []);
    if (Array.isArray(off)) for (const box of all()) if (off.includes(box.value)) box.checked = false;
    $(id).addEventListener("change", e => {
      if (e.isTrusted && e.target.type === "checkbox") keep(id, all().filter(b => !b.checked).map(b => b.value));
    });
  }

  // A form that opens one company or fund: the last one opens again when you open its tab, unless something else is opened there first.
  // out: what the form shows. After its Clear button nothing is remembered
  function open(tab, form, box, out) {
    const key = `open ${box}`, panel = $(`panel-${tab}`);
    form.addEventListener("submit", () => { if ($(box).value.trim()) keep(key, $(box).value.trim().toUpperCase()); });
    form.addEventListener("click", e => { if (e.isTrusted && e.target.closest("[aria-label^='Clear ']")) keep(key, ""); });
    let done = false;
    const start = () => {
      if (done || !panel.classList.contains("open")) return;
      done = true;
      const last = read(key, "");
      if (!/^[A-Z0-9.^=-]{1,15}$/.test(last) || $(box).value.trim() || !out.hidden) return;
      $(box).value = last;
      form.requestSubmit();
    };
    addEventListener("hashchange", () => setTimeout(start));    // after what opened the tab has filled in its own
    addEventListener("load", start);
  }

  return {read, keep, boxes, later, group, open};
})();
