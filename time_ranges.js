// The time range of a line graph: a list above it, such as "3 months" or "1 year", with only the ranges that the graph's days can fill.
// The graph, the numbers and tables that belong to it, and its Excel file all show the picked range. Loaded before the sections. Uses setup.js.
//
//   const range = timeRanges.make("vix", $("vixChart"), {all: "10 years", usual: "1y", draw});
// key: its name in what setup.js remembers. all: what the whole line is called. usual: the range before you pick one. draw: draws it again after a pick.
// few: what to say while there are too few days for a choice; without it the list hides then.
// Then each time it is drawn, either
//   range.cut(points)          the points of the range. A point is {time}, {end}, [day, ...] or a day such as "2026-01-31", oldest first
//   range.cuts([points, ...])  the same for several lines, which can have other days. With every, only ranges that all of them can fill
//   range.offer(ranges, used)  for a graph that the server cuts. It is asked with range.wanted, and answers which ranges there are, see ranges.py.
//                              No ranges at all, null, hides the list
// Figures that come out now and then, such as inflation, are cut with {inside: true}: only what is from the range itself. A line of prices also gets the last one before it, where its change starts.
//
//   timeRanges.together(select, ["a", "b"], {all, usual})    one list that sets the ranges of several graphs at once. Each can still have its own. Made before those graphs
// range.used is the one that shows. range.past says it in words, "the past year", and range.over fits after a sentence: " over the past year". Both are empty for the whole line.
const timeRanges = (() => {
  const NAMES = {"1w": "1 week", "1mo": "1 month", "3mo": "3 months", "6mo": "6 months", ytd: "This year", "1y": "1 year", "2y": "2 years", "3y": "3 years", "5y": "5 years", "10y": "10 years", "20y": "20 years"};
  const MONTHS = {"1mo": 1, "3mo": 3, "6mo": 6, "1y": 12, "2y": 24, "3y": 36, "5y": 60, "10y": 120, "20y": 240};
  const PAST = {"1w": "the past week", "1mo": "the past month", ytd: "this year", "1y": "the past year"};
  const FEWEST = 3;    // points for a line worth looking at
  document.head.append(Object.assign(document.createElement("style"), {textContent: `
    .rangeRow{margin:8px 0 0}
    .rangeRow label{display:flex;align-items:center;gap:8px;color:var(--dim)}
    .rangeRow span{color:var(--dim);font-size:12px}
    .rangeRow[hidden],.rangeRow:has(+[hidden]),.rangeRow:has(+.graphHead+[hidden]){display:none}
    .row>.rangeRow{margin:0}
    .dashItem .rangeRow{margin:0 0 4px}`}));

  const dayOf = p => typeof p === "string" ? p : Array.isArray(p) ? p[0] : p.time ?? p.end;

  // The day a range starts on, counted back from its last day
  function since(last, period) {
    if (period === "ytd") return `${last.slice(0, 4) - 1}-12-31`;
    const at = new Date(`${last}T00:00Z`), date = at.getUTCDate();
    if (period === "1w") at.setUTCDate(date - 7);
    else {
      at.setUTCDate(1);
      at.setUTCMonth(at.getUTCMonth() - MONTHS[period]);
      at.setUTCDate(Math.min(date, new Date(Date.UTC(at.getUTCFullYear(), at.getUTCMonth() + 1, 0)).getUTCDate()));    // a month before March 31 is the last day of February
    }
    return at.toISOString().slice(0, 10);
  }
  // Where a range starts in a line: its last point that is at least that old. from: the day the range starts on
  function startOf(points, from) {
    let low = 0, high = points.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (dayOf(points[middle]) <= from) low = middle + 1; else high = middle;
    }
    return Math.max(low - 1, 0);
  }
  function insideOf(points, from) {
    const first = points.findIndex(p => dayOf(p) >= from);
    return first < 0 ? points.length : first;
  }
  const lastOf = lists => lists.reduce((last, l) => l.length && dayOf(l.at(-1)) > last ? dayOf(l.at(-1)) : last, "");
  function possible(lists, {fewest = FEWEST, every = false, inside = false} = {}) {
    const last = lastOf(lists);
    return !last ? [] : Object.keys(NAMES).filter(p => {
      const starts = lists.map(l => (inside ? insideOf : startOf)(l, since(last, p)));
      return starts.some(Boolean) && lists[every ? "every" : "some"]((l, i) => (every && !l.length) || l.length - starts[i] >= fewest);
    });
  }

  const shared = {};    // key -> what is picked, for every list with that key
  const stateOf = (key, usual) => shared[key] ??= {wanted: setup.read(`range ${key}`, usual), ranges: [], used: "all", off: false, all: "All", few: "", lists: [], groups: [], show() {}};
  function pick(states, period, byHand) {
    for (const [key, state] of states) {
      state.wanted = state.used = period;
      if (byHand) setup.keep(`range ${key}`, period);
    }
    for (const [, state] of states) state.show();
    for (const one of new Set(states.flatMap(([, state]) => state.lists.map(l => l.draw)).filter(Boolean))) one();
  }

  function together(select, keys, {all = "All", usual = "all"} = {}) {
    const states = keys.map(key => [key, stateOf(key, usual)]);
    // What the graphs that are there now can all show
    function fill() {
      const on = states.map(([, state]) => state).filter(state => !state.off && state.ranges.length);
      const used = new Set(on.map(state => state.used)), choices = [...Object.keys(NAMES).filter(p => on.length && on.every(state => state.ranges.includes(p))).map(p => [p, NAMES[p]]), ["all", all]];
      const now = used.size === 1 && choices.some(([value]) => used.has(value)) ? [...used][0] : "";
      select.replaceChildren(...(now ? [] : [Object.assign(new Option(on.length ? "Different ranges" : "Loading…", ""), {disabled: true})]), ...choices.map(([value, text]) => new Option(text, value)));
      select.value = now;
      select.disabled = !on.length;
    }
    for (const [, state] of states) state.groups.push(fill);
    select.dataset.range = "";    // for steady in fresh.js
    select.onchange = e => pick(states, select.value, e.isTrusted);
    fill();
  }

  function make(key, box, {all = "All", usual = "all", draw, few = "", label = "Range"} = {}) {
    const state = Object.assign(stateOf(key, usual), {all, few, show});
    const row = Object.assign(document.createElement("div"), {className: "row rangeRow"}), list = document.createElement("select"), hint = document.createElement("span");
    list.dataset.range = "";
    const title = document.createElement("label");
    title.append(label, list);
    row.append(title, hint);
    if (!$(`range-${key}`)) list.id = `range-${key}`;
    const head = box.previousElementSibling;
    (head?.classList.contains("graphHead") ? head : box).before(row);
    list.onchange = e => pick([[key, state]], list.value, e.isTrusted);

    function fill({list: select, hint: words, row: line}) {
      const choices = [...state.ranges.map(p => [p, NAMES[p]]), ["all", state.all]], now = JSON.stringify(choices);
      if (select.dataset.choices !== now) {
        select.replaceChildren(...choices.map(([value, text]) => new Option(text, value)));
        select.dataset.choices = now;
      }
      if (select.value !== state.used) select.value = state.used;
      const none = !state.ranges.length;
      if (select.disabled !== none) select.disabled = none;
      const text = none ? state.few : "";
      if (words.textContent !== text) words.textContent = text;
      const hidden = state.off || (none && !state.few);
      if (line.hidden !== hidden) line.hidden = hidden;
    }
    function show() {
      state.lists = state.lists.filter(one => one.row.isConnected ? one.shown = true : !one.shown);    // a dashboard tile can be closed, and some graphs are made anew
      state.lists.forEach(fill);
      for (const one of state.groups) one();
    }
    state.lists.push({list, hint, row, draw, shown: false});
    show();

    function offer(ranges, used) {
      state.off = !ranges;
      state.ranges = (ranges ?? []).filter(p => NAMES[p] !== state.all);    // five years of days are the whole line of a graph with five years
      state.used = used ?? (state.ranges.includes(state.wanted) ? state.wanted : "all");
      show();
    }
    function cuts(lists, options) {
      offer(possible(lists, options));
      if (state.used === "all") return lists;
      const from = since(lastOf(lists), state.used);
      return lists.map(l => l.length && dayOf(l.at(-1)) >= from ? l.slice((options?.inside ? insideOf : startOf)(l, from)) : []);
    }
    return {
      row, offer, cuts,
      cut: (points, options) => cuts([points], options)[0],
      get wanted() { return state.wanted; },
      get used() { return state.used; },
      get past() { return past(state.used); },
      get over() { return state.used === "ytd" ? " this year" : past(state.used) && ` over ${past(state.used)}`; }
    };
  }
  const past = period => PAST[period] ?? (NAMES[period] ? `the past ${NAMES[period]}` : "");

  // The range picked for a graph, which it shows if its days can fill it. For the Excel report, see export.js
  const wanted = key => shared[key]?.wanted;

  return {make, together, since, startOf, past, wanted};
})();
