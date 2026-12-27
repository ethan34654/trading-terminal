// Transcripts of a company's earnings calls, as a tab of Company research (shell.js). Opening the tab only shows what is
// saved. A new transcript is fetched on a click, because each one takes a request from the key's daily limit.
(() => {
  const {add, day, foot} = companyResearch;

  function el(parent, tag, text = "", className = "") {
    const made = Object.assign(document.createElement(tag), {textContent: text, className});
    parent.append(made);
    return made;
  }

  // Puts text in an element with the words that were searched for marked
  function marked(parent, text, find) {
    const lower = text.toLowerCase();
    let from = 0;
    // Some letters change length in lower case, and then the places wouldn't fit
    for (let at; find && lower.length === text.length && (at = lower.indexOf(find, from)) >= 0; from = at + find.length) {
      parent.append(text.slice(from, at));
      el(parent, "mark", text.slice(at, at + find.length));
    }
    parent.append(text.slice(from));
  }

  add("calls", "Earnings calls", (box, r, part) => {
    const label = q => `Q${q.quarter[5]} of fiscal ${q.quarter.slice(0, 4)}${q.ends ? `, to ${day(q.ends, {month: "short", year: "numeric"})}` : ""}${q.saved ? " (saved)" : ""}`;
    box.innerHTML = `
      <style>
        .callText{max-height:75vh;overflow-y:auto;border-top:1px solid var(--line)}
        .callText>div{padding:12px 12px 12px 0;border-bottom:1px solid var(--line)}
        .callText p{white-space:pre-line;line-height:1.55}
        .callText mark{background:var(--act);color:var(--bg)}
        .callMsg{min-height:20px;margin:10px 0}
        .callKey{margin:0 0 16px}
        .callKey summary{cursor:pointer}
        .callKey a{color:var(--text)}
      </style>
      <p class="first">What managers said on the call about their results, and what analysts asked them.</p>
      <details class="callKey" data-id="keyBox">
        <summary data-id="keyTitle"></summary>
        <p>Transcripts come from Alpha Vantage and need your own free key. <a href="https://www.alphavantage.co/support/#api-key" target="_blank" rel="noopener noreferrer">Get a free key</a>, then paste it here. It allows about 25 requests a day.</p>
        <p>The key is kept in a file in your home folder on this computer, outside the app's folder. It is only sent to Alpha Vantage.</p>
        <form class="row" data-id="keyForm">
          <label>Alpha Vantage key<input data-id="keyInput" type="password" autocomplete="off" spellcheck="false" required maxlength="100"></label>
          <button>Save key</button>
          <button type="button" class="plain" data-id="keyRemove">Remove key</button>
        </form>
        <div class="callMsg" data-id="keyMsg" role="status"></div>
      </details>
      <form class="row" data-id="callForm">
        <label>Quarter<select data-id="callQuarter"></select></label>
        <button data-id="callGet"></button>
      </form>
      ${r.guessed ? "<p class=\"dim\">Yahoo didn't say when this company's fiscal year ends, so these are calendar quarters. Its own may be numbered differently.</p>" : ""}
      ${r.abroad ? "<p class=\"dim\">Alpha Vantage mostly has companies listed in the US. If this one also trades there, try its US ticker.</p>" : ""}
      <div class="callMsg" data-id="callMsg" role="status"></div>
      <div data-id="callOut" hidden>
        <div class="bar"><input data-id="callFind" type="search" placeholder="Find a word or a speaker" aria-label="Find in the transcript" style="min-width:240px"><span class="dim" data-id="callCount" role="status"></span></div>
        <div class="callText" data-id="callText" tabindex="0" role="region" aria-label="Transcript"></div>
        <div data-id="callFoot"></div>
      </div>`;
    const select = part("callQuarter"), say = text => part("callMsg").textContent = text;
    let hasKey = r.key, shown = null;
    let latest = 0;    // so an older, slower reply can't replace a newer one

    const chosen = () => r.quarters.find(q => q.quarter === select.value);

    function drawKey() {
      part("keyTitle").textContent = hasKey ? "Your Alpha Vantage key is saved" : "Add your free Alpha Vantage key";
      part("keyRemove").hidden = !hasKey;
      drawButton();
    }

    function drawButton() {
      part("callGet").textContent = chosen()?.saved ? "Show transcript" : "Get transcript";
      part("callGet").disabled = !chosen() || !hasKey && !chosen().saved;
    }

    function drawText() {
      const find = part("callFind").value.trim().toLowerCase();
      const found = shown.parts.filter(p => !find || `${p.speaker} ${p.title}\n${p.text}`.toLowerCase().includes(find));
      part("callText").replaceChildren(...found.map(p => {
        const row = document.createElement("div");
        marked(el(row, "b"), p.speaker || "Speaker not named", find);
        if (p.title) marked(el(row, "small"), p.title, find);
        marked(el(row, "p"), p.text, find);
        return row;
      }));
      part("callText").scrollTop = 0;
      const parts = shown.parts.length;
      part("callCount").textContent = !find ? "" : found.length ? `In ${found.length} of ${parts} ${parts === 1 ? "part" : "parts"} of the call` : "Nobody said that on this call.";
    }

    async function show() {
      const q = chosen(), id = ++latest;
      part("callOut").hidden = true;
      say("Loading…");
      try {
        // Only a click may send the POST, which can use up a request
        const reply = await api(`/api/company/${encodeURIComponent(r.symbol)}/calls/${q.quarter}`, undefined, q.saved ? "GET" : "POST");
        q.saved = true;
        [...select.options].find(o => o.value === q.quarter).textContent = label(q);
        if (id !== latest) return;
        shown = reply;
        part("callFind").value = "";
        part("callOut").hidden = false;
        part("callFoot").innerHTML = foot(reply, "It is saved on this computer, so opening it again uses no request. Transcripts can contain mistakes in names and numbers.");
        drawText();
        drawButton();
        say("");
      } catch (e) {
        if (id === latest) say(e.message);
      }
    }

    select.replaceChildren(...r.quarters.map(q => new Option(label(q), q.quarter)));
    select.value = (r.quarters.find(q => q.saved) || r.quarters.find(q => q.quarter === r.newest) || r.quarters[0])?.quarter ?? "";
    select.onchange = () => {
      latest++;
      part("callOut").hidden = true;
      say("");
      drawButton();
      if (chosen().saved) show();
    };
    part("callForm").onsubmit = e => { e.preventDefault(); show(); };
    part("callFind").oninput = drawText;
    part("keyForm").onsubmit = async e => {
      e.preventDefault();
      const key = part("keyInput").value;
      part("keyInput").value = "";    // it never stays on the page
      try {
        hasKey = (await api("/api/transcript-key", {key}, "PUT")).key;
        part("keyMsg").textContent = "";
        part("keyBox").open = false;
        say("Your key is saved. The first transcript you get shows whether it works.");
      } catch (e) {
        part("keyMsg").textContent = e.message;
      }
      drawKey();
    };
    part("keyRemove").onclick = async () => {
      try {
        hasKey = (await api("/api/transcript-key", undefined, "DELETE")).key;
        part("keyMsg").textContent = "The key is removed. Saved transcripts stay.";
      } catch (e) {
        part("keyMsg").textContent = e.message;
      }
      drawKey();
    };
    part("keyBox").open = !hasKey;
    drawKey();
    if (chosen()?.saved) show();
  });
})();
