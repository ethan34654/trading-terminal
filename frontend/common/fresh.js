// Keeps what is on screen up to date. Uses clock from index.html, which sends "autorefresh" every few minutes.
//
//   keepFresh(place, minutes, work, message)
//
// place: the element with the numbers. Nothing is asked while it is hidden, folded, in another tab or scrolled far away. It catches
//   up when it comes back into view.
// work: gets the numbers again and gives a function that draws them, or nothing if there is nothing to draw or it has drawn them
//   itself. An error leaves the old numbers on screen, and it tries again a few minutes later.
// message: optional, the element that says when it was updated, or a function that gives it
const {keepFresh, steady} = (() => {
  const NEAR = 300;                   // pixels outside the window that count as on screen
  const EARLY_MS = 30 * 1000;         // the page's refresh doesn't come to the second
  const AGAIN_MS = 3 * 60 * 1000;     // after a problem
  const jobs = [];

  const onScreen = place => {
    if (document.hidden || place.classList.contains("folded") || place.closest(".folded")) return false;
    const box = place.getBoundingClientRect();
    return box.width > 0 && box.bottom > -NEAR && box.top < innerHeight + NEAR;
  };

  async function run(job) {
    if (job.busy) return;
    if (job.place.hidden) return job.at = Date.now();    // whatever shows here next is new
    if (Date.now() - job.at < job.wait - EARLY_MS || !onScreen(job.place)) return;
    job.busy = true;
    const say = text => {
      const message = typeof job.message === "function" ? job.message() : job.message;
      if (message) message.textContent = text;
    };
    try {
      const draw = await job.work();
      job.at = Date.now();
      if (typeof draw === "function" && !job.place.hidden) {
        steady(job.place, draw);
        say(`Updated at ${clock()}`);
      }
    } catch (e) {
      job.at = Date.now() - job.wait + AGAIN_MS;
      if (!job.place.hidden) say(`Couldn't update at ${clock()}: ${e.message}`);
    }
    job.busy = false;
  }

  const runAll = () => jobs.forEach(run);
  document.addEventListener("autorefresh", runAll);
  document.addEventListener("folded", runAll, true);    // look.js says so when a section opens
  const eye = new IntersectionObserver(seen => {
    for (const {target, isIntersecting} of seen) if (isIntersecting) jobs.filter(j => j.place === target).forEach(run);
  }, {rootMargin: `${NEAR}px`});

  function keepFresh(place, minutes, work, message) {
    jobs.push({place, wait: minutes * 60 * 1000, work, message, at: Date.now(), busy: false});
    eye.observe(place);
  }

  // Draws new numbers without losing your place: what you typed or picked, open parts, the cursor, and how far lists are scrolled
  function steady(place, draw) {
    const where = el => {    // its id, or the way to it from the nearest element with one
      const path = [];
      for (; el !== place && !el.id; el = el.parentElement) path.unshift([...el.parentElement.children].indexOf(el));
      return [el === place ? null : el.id, path];
    };
    const find = ([id, path]) => path.reduce((el, i) => el?.children[i], id ? document.getElementById(id) : place);
    const all = selector => [...place.querySelectorAll(selector)];
    const same = (el, tag) => el?.tagName === tag;
    const boxes = all("input,select,textarea").filter(b => b.type !== "file" && !("range" in b.dataset))    // time_ranges.js knows what its lists show
      .map(b => [where(b), b.tagName, b.type, b.value, b.checked]);
    const open = all("details").map(d => [where(d), d.open]);
    const pressed = all("button[aria-pressed=true]").map(b => [where(b), b.textContent]);
    const scrolled = [place, ...all("*")].filter(el => el.scrollTop || el.scrollLeft).map(el => [where(el), el.tagName, el.scrollTop, el.scrollLeft]);
    const cursor = place.contains(document.activeElement) && document.activeElement !== place ? document.activeElement : null;
    const spot = cursor && [where(cursor), cursor.tagName, cursor.selectionStart ?? null, cursor.selectionEnd ?? null];

    draw();

    for (const [at, text] of pressed) {
      const b = find(at);
      if (same(b, "BUTTON") && b.textContent === text && b.getAttribute("aria-pressed") === "false") b.click();
    }
    for (const [at, tag, type, value, checked] of boxes) {
      const b = find(at);
      if (!same(b, tag) || b.type !== type) continue;
      if (type === "checkbox" || type === "radio") b.checked = checked;
      else if (b.value !== value) {
        const drawn = b.value;
        b.value = value;
        if (tag !== "SELECT") continue;
        if (b.selectedIndex < 0) b.value = drawn;    // the choice is gone
        else b.dispatchEvent(new Event("change"));    // so that what depends on it follows
      }
    }
    for (const [at, was] of open) {
      const d = find(at);
      if (same(d, "DETAILS") && d.open !== was) d.open = was;
    }
    for (const [at, tag, top, left] of scrolled) {
      const el = find(at);
      if (same(el, tag)) [el.scrollTop, el.scrollLeft] = [top, left];
    }
    if (cursor && document.activeElement !== cursor) {
      const el = find(spot[0]);
      if (same(el, spot[1])) {
        el.focus({preventScroll: true});
        if (spot[2] !== null) try { el.setSelectionRange(spot[2], spot[3]); } catch { /* a number box has no selection */ }
      }
    }
  }
  return {keepFresh, steady};
})();
