// The part of the football field (football.js) below its chart: takeovers the user adds, and how its own past multiples were worked out.
// Uses api, money and tone from index.html, and safe, day and compact from company_research/shell.js.
const takeovers = (() => {
  const style = document.createElement("style");
  style.textContent = `
    .ffMore form{align-items:end;margin:10px 0}
    .ffMore label{display:grid;gap:4px;color:var(--dim)}
    .ffMore :is(input,select){color:var(--text)}
    .ffMore details{margin:12px 0}
    .ffMore summary{cursor:pointer;padding:4px 0}
    .ffMore p{max-width:90ch}
    .ffMore .wide{overflow-x:auto}
    .ffMore .says{min-height:20px;color:var(--act)}`;
  document.head.append(style);
  const times = n => `${n.toFixed(1)}×`;

  // redraw: draws the chart again after a change
  function show(box, r, extra, redraw) {
    const {safe} = companyResearch;
    box.className = "ffMore";
    if (extra.failed) return;    // the chart already says so
    const past = extra.history;
    box.innerHTML = `${past.parts ? `<details><summary>How the range of its own past multiples is made</summary><p class="hint">${safe(past.about)} The bar is the middle of what these say. Weeks after a loss are left out.</p>
        <div class="wide"><table><tr><th>Multiple</th><th>Now</th><th>Usually between</th><th>Value per share</th></tr>${past.parts.map(p => `<tr><td>${p.name}</td><td>${times(p.own)}</td>
          <td>${times(p.multiples[0])} and ${times(p.multiples[2])}</td><td>${money(p.low)} to ${money(p.high)}</td></tr>`).join("")}</table></div></details>` : ""}
      <h3>Takeovers of similar companies</h3>
      <p class="note hint">Also called precedent transactions. No free source has reliable takeover multiples, so nothing is filled in for you. Company announcements and news about a deal often give them.</p>
      <div data-list></div>
      <form class="row"><label>Deal<input name="name" required maxlength="100" placeholder="Buyer, company, year"></label>
        <label>Multiple of<select name="measure"><option>EV/EBITDA</option><option>EV/Sales</option><option>P/E</option></select></label>
        <label>Multiple paid<input name="multiple" type="number" required min="0.01" max="1000" step="any" placeholder="12.5" style="width:120px"></label><button>Add takeover</button></form>
      <div class="says" role="status"></div>`;
    const list = box.querySelector("[data-list]"), form = box.querySelector("form"), says = box.querySelector(".says");
    const url = `/api/football-field/${encodeURIComponent(r.symbol)}/deals`;
    const draw = () => {
      const {deals} = extra.takeovers;
      list.innerHTML = deals.length ? `<div class="wide"><table><tr><th>Deal</th><th>Multiple paid</th><th>${safe(r.symbol)} at that multiple</th><th></th></tr>${deals.map(d => `<tr><td>${safe(d.name)}</td><td>${times(d.multiple)} ${d.measure}</td>
        <td>${d.value == null ? "Doesn't work with its figures" : `${money(d.value)} <span class="${tone(d.value - r.price)}">${(Math.abs(d.value / r.price - 1) * 100).toFixed(1)}% ${d.value >= r.price ? "above" : "below"}</span>`}</td>
        <td><button type="button" class="plain" data-remove="${d.id}" aria-label="Remove ${safe(d.name)}">Remove</button></td></tr>`).join("")}</table></div>` : "";
    };
    const change = async work => {
      const buttons = box.querySelectorAll("button");
      buttons.forEach(b => b.disabled = true);
      says.textContent = "";
      try {
        extra.takeovers = await work();
        draw();
        redraw();
        return true;
      } catch (e) {
        says.textContent = `Couldn't save it: ${e.message}`;
      } finally {
        buttons.forEach(b => b.disabled = false);
      }
    };
    form.onsubmit = async e => {
      e.preventDefault();
      const {name, measure, multiple} = form.elements;
      if (await change(() => api(url, {name: name.value.trim(), measure: measure.value, multiple: Number(multiple.value)}))) name.value = multiple.value = "";
    };
    list.onclick = e => { if (e.target.dataset.remove) change(() => api(`${url}/${e.target.dataset.remove}`, null, "DELETE")); };
    draw();
  }
  return {show};
})();
