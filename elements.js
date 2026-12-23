// Small helpers for sections that build their page from elements instead of HTML text. Uses tone from index.html.
const elements = (() => {
  // Makes an element. Text is added as text and never as HTML, because it is your own or comes from other websites.
  function el(tag, props = {}, ...children) {
    const {aria = {}, data = {}, ...rest} = props;
    const made = Object.assign(document.createElement(tag), rest);
    for (const [name, value] of Object.entries(aria)) made.setAttribute(name === "role" ? "role" : `aria-${name}`, value);
    Object.assign(made.dataset, data);
    made.append(...children.flat().filter(c => c != null && c !== ""));
    return made;
  }
  const button = (text, onclick, props = {}) => el("button", {type: "button", className: "plain", textContent: text, onclick, ...props});
  const pct = (n, digits = 1) => `${n < 0 ? "−" : ""}${(Math.abs(n) * 100).toFixed(digits)}%`;
  const change = n => el("span", {className: tone(n)}, (n > 0 ? "+" : "") + pct(n));
  const day = when => new Date(typeof when === "number" ? when * 1000 : when + "T00:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  const grid = (head, rows, props = {}) => el("table", props, el("tr", {}, head.map(h => el("th", {scope: "col"}, h))), rows);
  const row = (...cells) => el("tr", {}, cells.map(c => el("td", {}, c)));

  // Asks for a second click, because what it removes can't be brought back
  function remover(text, sure, work, label = text) {
    let asked = false, timer;
    const made = button(text, async () => {
      if (!asked) {
        asked = true;
        made.textContent = sure;
        made.removeAttribute("aria-label");
        timer = setTimeout(reset, 6000);
        return;
      }
      clearTimeout(timer);
      made.disabled = true;
      try {
        await work();
      } catch (e) {
        made.title = made.textContent = `Couldn't remove it: ${e.message}`;
        timer = setTimeout(reset, 6000);
      }
      made.disabled = false;
    }, {aria: {label}});
    const reset = () => {
      asked = false;
      made.textContent = text;
      made.setAttribute("aria-label", label);
    };
    return made;
  }

  return {el, button, pct, change, day, grid, row, remover};
})();
