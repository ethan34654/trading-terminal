// The Portfolio analytics section: one box with a view for each tool, so they don't all fill the page at once.
// The other files add their views with analytics.add. Uses $, api and clock from index.html.
const analytics = (() => {
  const section = document.createElement("section");
  section.id = "analytics";
  section.innerHTML = `
    <style>
      #anTabs{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 16px;padding-bottom:14px;border-bottom:1px solid var(--line)}
      #anTabs button{background:none;color:var(--dim);border:1px solid var(--line);font-weight:400}
      #anTabs button:hover{color:var(--text)}
      #anTabs button[aria-selected=true]{color:var(--text);border-color:var(--act);font-weight:600}
      #analytics p{margin:0 0 12px;max-width:90ch}
      #analytics h3{font-size:14px;margin:20px 0 6px}
      #analytics form,.anControls{align-items:end;margin-bottom:8px}
      #analytics .row label{display:grid;gap:4px;color:var(--dim)}
      #analytics .row label input,#analytics .row label select{color:var(--text)}
      #analytics input[type=range]{padding:0;accent-color:var(--act);width:min(360px,70vw)}
      .anHead{font-size:18px}
      .anMsg{min-height:20px;margin:8px 0;color:var(--act)}
      .anMsg:empty{min-height:0;margin:0}
      .anStats{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px 32px;margin:12px 0}
      .anStats span,.anDim{color:var(--dim)}
      .anStats b{display:block;font-size:20px;font-weight:600}
      .anNote{color:var(--dim);padding-left:18px;max-width:90ch;margin:16px 0 0}
      .anKey{display:flex;flex-wrap:wrap;gap:4px 20px;color:var(--dim);margin:8px 0}
      .anKey i{display:inline-block;width:14px;height:8px;margin-right:6px}
      .anChart{height:240px;margin:8px 0}
      .anRead{min-height:20px;color:var(--dim)}
      .anBar{height:8px;border-radius:0 4px 4px 0;min-width:1px}
    </style>
    <h2>Portfolio analytics</h2>
    <p>Where your risk comes from, what could go wrong, and how else your money could be split. Everything here is worked out from past prices and never trades.</p>
    <div id="anTabs" role="tablist" aria-label="Portfolio analytics"></div>
    <div id="anViews"></div>`;
  $("riskBody").closest("section").after(section);

  const YOURS = "#c98500", MARKET = "#3987e5";    // the same as in the other charts
  const views = {};
  let open = null;

  const day = iso => new Date(iso + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const flat = (n, digits) => Math.abs(n) < 0.5 / 10 ** digits ? 0 : n;    // no "-0.0"
  const pct = (n, digits = 1) => `${fixed(flat(n * 100, digits), digits)}%`;
  const signed = (n, digits = 1) => `${flat(n * 100, digits) > 0 ? "+" : ""}${pct(n, digits)}`;
  const notes = lines => `<ul class="anNote">${lines.filter(Boolean).map(l => `<li>${l}</li>`).join("")}</ul>`;
  const leftOut = r => {
    const names = Object.keys(r.left_out);
    return names.length && `Left out: ${names.map(s => `${s}, because ${r.left_out[s]}`).join("; ")}.`;
  };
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

  async function update(v) {
    if (!v.load) return;
    const id = ++v.request;    // so an older, slower reply can't replace a newer one
    v.stale = false;
    v.message.textContent = v.body.hidden ? "Working it out from past prices…" : "Updating…";
    try {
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
    tab.onclick = () => show(view.key);
    const v = views[view.key] = {...view, box, tab, message: box.querySelector(".anMsg"), body: box.querySelector(".anBody"), request: 0, stale: true};
    $("anTabs").append(tab);
    $("anViews").append(box);
    box.hidden = true;
    if (!open) show(view.key);
    const refresh = () => { v.stale = true; if (open === view.key) update(v); };    // now, or when it is opened
    return {box, message: v.message, body: v.body, update: () => update(v), refresh};
  }

  $("anTabs").onkeydown = e => {
    const keys = Object.keys(views), at = keys.indexOf(open);
    const to = {ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: -1}[e.key];
    if (to === undefined) return;
    e.preventDefault();
    show(keys.at(to % keys.length), true);
  };

  // A chart of one or two lines over time. set(times, [{values, color}]) draws them, and read(i) gets the day pointed at, or -1.
  function lineChart(box, read) {
    let chart, series = [], days = [];
    function make() {
      chart = LightweightCharts.createChart(box, {
        autoSize: true,
        handleScroll: false,    // always shows everything, so the page scrolls normally over it
        handleScale: false,
        layout: {background: {color: "#162433"}, textColor: "#8ea3b5"},
        grid: {vertLines: {visible: false}, horzLines: {color: "#223446"}},
        localization: {priceFormatter: n => `${fixed(n, 0)}%`}
      });
      chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
      chart.subscribeCrosshairMove(e => read(days.indexOf(e.time)));
    }
    return (times, lines) => {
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
  document.addEventListener("traded", changed);
  document.addEventListener("cashchanged", changed);

  return {add, day, pct, signed, notes, leftOut, stat, lineChart, YOURS, MARKET};
})();
