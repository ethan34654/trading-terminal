// Prices before and after market hours: a line below the price of the stock on the chart, and a small one in the watchlist.
// Uses $, api, money, change, day, current, watched, drawWatchlist and outsideCells from index.html.
(() => {
  const line = $("extendedLine");
  const NAMES = {before: "Pre-market", after: "After hours"};

  // ---------------------------------------------------------------- the stock on the chart
  let request = 0, symbol = null;    // request: so an older, slower reply can't replace a newer one
  const today = () => new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"});
  function when({time, day: date}) {
    const clock = new Date(time * 1000).toLocaleTimeString("en-US", {timeZone: "UTC", hour: "numeric", minute: "2-digit"});    // New York's clock, written as if it were UTC
    return `${date === today() ? "" : `${day(date, {weekday: "short", month: "short", day: "numeric"})}, `}${clock} New York`;
  }
  async function load() {
    if (!current) return;
    if (current !== symbol) line.replaceChildren();    // one stock's prices shouldn't stand under another's
    symbol = current;
    const id = ++request;
    try {
      const r = await api(`/api/extended-hours/${encodeURIComponent(symbol)}`);
      if (id !== request) return;
      line.innerHTML = r.sessions.map(s => {
        const than = s.kind === "after" ? "Compared with the close of that day" : "Compared with the close of the day before";
        return `<span title="${than}. Few people trade then, so prices can jump.">${NAMES[s.kind]} <b>${money(s.price, r.currency)}</b> ${change(s.change, 2)} · ${when(s)}</span>`;
      }).join("");
    } catch {
      if (id === request) line.replaceChildren();    // an old price would look like the latest one
    }
  }
  new MutationObserver(load).observe($("quote"), {childList: true});    // the chart writes its price here
  load();

  // ---------------------------------------------------------------- the watchlist
  let prices = {}, asked = 0;
  const SHORT = {before: "Pre", after: "After"};    // the watchlist is narrow
  outsideCells = w => {
    const p = prices[w.symbol];
    return p ? [`<small class="local" title="${NAMES[p.kind]}, compared with the latest close">${SHORT[p.kind]} ${money(p.price, w.currency)}</small>`, `<small class="local">${change(p.change, 2)}</small>`] : ["", ""];
  };
  async function loadWatched() {
    const id = ++asked;
    const found = await api("/api/extended-hours").catch(() => ({}));
    if (id !== asked) return;
    prices = found;
    if (watched.length) drawWatchlist();
  }
  document.addEventListener("autorefresh", loadWatched);
  document.addEventListener("watchlistchanged", loadWatched);    // also after Refresh prices
  loadWatched();
})();
