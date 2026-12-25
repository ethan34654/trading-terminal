// The Portfolio analytics section: one box with a view for each tool, so they don't all fill the page at once.
// The other files add their views with analytics.add. Uses $, api and clock from index.html.
const analytics = (() => {
  const section = document.createElement("section");
  section.id = "analytics";
  section.innerHTML = `
    <style>
      #anTabs{margin:12px 0 16px;padding-bottom:14px;border-bottom:1px solid var(--line)}
      #analytics p{margin:0 0 12px;max-width:90ch}
      #analytics h3{font-size:14px;margin:20px 0 6px}
      #analytics form,.anControls{align-items:end;margin-bottom:8px}
      #analytics .row label{display:grid;gap:4px;color:var(--dim)}
      #analytics .row label[hidden]{display:none}
      #analytics .row label input,#analytics .row label select{color:var(--text)}
      #analytics input[type=range]{padding:0;accent-color:var(--act);width:min(360px,70vw)}
      .anHead{font-size:18px}
      .anMsg{min-height:20px;margin:8px 0;color:var(--act)}
      .anMsg:empty{min-height:0;margin:0}
      .anStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px 32px;margin:12px 0}
      .anStats span,.anDim{color:var(--dim)}
      .anStats b{display:block;font-size:20px;font-weight:600}
      .anNote{color:var(--dim);padding-left:18px;max-width:90ch;margin:16px 0 0}
      .anChart{height:240px;margin:8px 0}
      .anPair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(440px,100%),1fr));gap:4px 32px;align-items:start}
      .anPair>div{min-width:0}
      .anMethod{margin-top:12px}
      .anMethod table{margin:8px 0;max-width:1100px}
      .anMethod :is(td,th){text-align:left!important}
      .anBar{height:8px;border-radius:0 4px 4px 0;min-width:1px}
    </style>
    <h2>Portfolio analytics</h2>
    <p>Where your risk comes from, what could go wrong, and how else your money could be split. Everything here is worked out from past prices and never trades.</p>
    <div id="anTabs" class="picks" role="tablist" aria-label="Portfolio analytics"></div>
    <div id="anViews"></div>`;
  $("riskBody").closest("section").after(section);

  const YOURS = "#c98500", MARKET = "#3987e5";    // the same as in the other charts
  const views = {};
  let open = null;

  const signed = signedPct;
  const notes = lines => `<ul class="anNote">${lines.filter(Boolean).map(l => `<li>${l}</li>`).join("")}</ul>`;
  const leftOut = r => {
    const names = Object.keys(r.left_out);
    return names.length && `Left out: ${names.map(s => `${s}, because ${r.left_out[s]}`).join("; ")}.`;
  };
  const others = r => r.others ? r.others.notes.map(safe) : [];    // how positions other than shares count
  // How a figure was worked out: its formula, and every number that went into it with where it came from. m: shared.method's in Python
  const asRead = i => i.unit === "percent" ? pct(i.value, 2) : i.unit === "money" ? accountMoney(i.value) : i.unit === "number" ? i.value.toLocaleString("en-US") : safe(i.value);
  const method = m => `<details class="anMethod"><summary>How this is worked out, and from what</summary><p>${safe(m.formula)}</p>
    <div class="scroll" tabindex="0" role="region" aria-label="What went into it"><table><tr><th>What went in</th><th>Value</th><th>Kind</th><th>Where from</th><th>Up to</th></tr>${m.inputs.map(i =>
      `<tr><td>${safe(i.name)}</td><td>${asRead(i)}</td><td>${safe(i.kind)}</td><td>${safe(i.source)}</td><td>${i.as_of ? day(i.as_of) : ""}</td></tr>`).join("")}</table></div>${m.notes.map(n => `<p class="anDim">${safe(n)}</p>`).join("")}</details>`;
  const stat = ([name, value, detail]) => `<div><span>${name}</span><b>${value}</b><span>${detail}</span></div>`;

  function show(key, focus) {
    open = key;
    for (const v of Object.values(views)) {
      v.tab.ariaSelected = v.key === key;
      v.tab.tabIndex = v.key === key ? 0 : -1;
      v.box.hidden = v.key !== key;
    }
    if (focus) views[key].tab.focus();
    if (views[key].stale) update(views[key]);
  }

  function choose(key, focus) {
    setup.keep("analyticsView", key);
    show(key, focus);
  }

  async function update(v) {
    if (!v.load) return;
    const id = ++v.request;    // so an older, slower reply can't replace a newer one
    v.stale = false;
    v.message.textContent = v.body.hidden ? "Working it out from past prices…" : "Updating…";
    try {
      await null;    // so that a view that opens at once has put back its choices first
      const r = await v.load();
      if (id !== v.request) return;
      v.message.textContent = "";
      v.body.hidden = false;
      v.draw(r);
    } catch (e) {
      if (id !== v.request) return;
      v.body.hidden = true;    // old numbers for other choices would be easy to misread
      v.message.textContent = e.message;
      v.stale = true;
    }
  }

  // view: {key, name, about, controls and html (both HTML), load() that gets the data, draw(data)}. Without load, the view does its own work.
  // html stays hidden until there is something to show.
  function add(view) {
    const box = document.createElement("div");
    box.id = `an-${view.key}`;
    box.setAttribute("role", "tabpanel");
    box.setAttribute("aria-labelledby", `anTab-${view.key}`);
    box.innerHTML = `<p class="anDim">${view.about}</p>${view.controls || ""}<div class="anMsg" role="status"></div><div class="anBody" hidden>${view.html}</div>`;
    const tab = Object.assign(document.createElement("button"), {type: "button", id: `anTab-${view.key}`, role: "tab", textContent: view.name});
    tab.setAttribute("aria-controls", box.id);
    tab.onclick = () => choose(view.key);
    const v = views[view.key] = {...view, box, tab, message: box.querySelector(".anMsg"), body: box.querySelector(".anBody"), request: 0, stale: true};
    $("anTabs").append(tab);
    $("anViews").append(box);
    box.hidden = true;
    // The first view, or the one you had open. Only that one asks for its numbers
    const last = setup.read("analyticsView", ""), first = Object.keys(views).length === 1;
    if (last ? view.key === last : first) show(view.key);
    const refresh = () => { v.stale = true; if (open === view.key) update(v); };    // now, or when it is opened
    return {box, message: v.message, body: v.body, update: () => update(v), refresh};
  }

  $("anTabs").onkeydown = e => {
    const keys = Object.keys(views), at = keys.indexOf(open);
    const to = {ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: -1}[e.key];
    if (to === undefined) return;
    e.preventDefault();
    choose(keys.at(to % keys.length), true);
  };

  // A chart of one or two lines over time. set(times, [{values, color}]) draws them, and read(i) gets the day pointed at, or -1.
  function lineChart(box, label, read) {
    let chart, series = [], days = [];
    function make() {
      chart = newChart(box, {label, axis: n => `${fixed(n, 0)}%`});
      chart.subscribeCrosshairMove(e => read(days.indexOf(e.time)));
    }
    return (times, lines, about) => {    // about: what it shows, see graphs.lines
      graphs.add(box, () => graphs.lines({kind: "yield", ...about}, lines.map(l => ({name: l.name, points: graphs.zip(times, l.values)}))));
      if (!chart) make();
      series.forEach(s => chart.removeSeries(s));
      days = times;
      series = lines.map(({values, color}) => {
        const line = chart.addLineSeries({color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false});
        line.setData(values.map((v, i) => ({time: times[i], value: v * 100})));
        return line;
      });
      chart.timeScale().fitContent();
      read(-1);
    };
  }

  // Other holdings give other answers. The open view follows at once, and the others when they are opened.
  function changed() {
    Object.values(views).forEach(v => { v.stale = true; });
    if (open && views[open].load) update(views[open]);
  }
  // The open view follows the prices. It works on daily ones, so it doesn't need to be quick
  keepFresh($("anViews"), 30, async () => {
    const v = views[open];
    if (!v?.load || v.stale || v.body.hidden) return;
    const id = v.request, r = await v.load();
    return id === v.request && v.key === open && (() => v.draw(r));
  }, () => views[open].message);
  document.addEventListener("traded", changed);
  document.addEventListener("cashchanged", changed);

  addEventListener("DOMContentLoaded", () => { if (!open) show(Object.keys(views)[0]); });    // if the one you had open doesn't exist anymore

  return {add, day, pct, signed, notes, leftOut, others, stat, method, lineChart, YOURS, MARKET};
})();
