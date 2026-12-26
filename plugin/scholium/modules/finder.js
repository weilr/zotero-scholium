// ScholiumRunner, continued: finding conversations: the history's search over the paper shown and all others, the runs of
// other papers, and the way to a paper's conversation

Object.assign(ScholiumRunner, {
  SEARCH_MS: 200,   // from the last key typed to the search
  SEARCH_MAX: 40,   // the conversations of other papers it shows, the newest
  SEARCH_SLICE_MS: 30,   // how long it searches before the window has a turn

  // the PDF of a key of keyOf, whatever its library; null when it is not there
  attOfKey(key) {
    const m = /^([A-Z0-9]+)(?:_([gl])(\d+))?$/.exec(String(key || ""));
    if (!m) return null;
    try {
      const library = !m[2] ? Zotero.Libraries.userLibraryID : m[2] === "g" ? Zotero.Groups.getLibraryIDFromGroupID(Number(m[3])) : Number(m[3]);
      return (library && Zotero.Items.getByLibraryAndKey(library, m[1])) || null;
    } catch (e) { return null; }
  },

  paperTitle(att) {
    try { return ((att.parentID && Zotero.Items.get(att.parentID)) || att).getDisplayTitle(); } catch (e) { return ""; }
  },

  // the items of the group libraries among these keys, which Zotero loads only once a group is opened
  async loadLibraries(keys) {
    const ids = new Set(keys.map(k => /_g(\d+)$/.exec(k)).filter(Boolean).map(m => Number(m[1])));
    for (const id of ids) {
      try {
        const library = Zotero.Libraries.get(Zotero.Groups.getLibraryIDFromGroupID(id));
        if (library && library.waitForDataLoad) await library.waitForDataLoad("item");
      } catch (e) { this.log(`group ${id} not loaded: ` + e); }
    }
  },

  // the words of a conversation, the user's with the passages they quote and the answers', of a run that did not end its
  // answer what it wrote; read again when its log changed. With them how they are searched (searchable)
  async chatText(c) {
    const had = this.chatTexts.get(c.path);
    if (had && had.at === c.at && had.size === c.size) return had.text;
    const parts = [];
    let raw = "", left = [];   // left: what a run wrote since its last step, before its result
    try { raw = await IOUtils.readUTF8(c.path); } catch (e) { return ""; }
    for (const line of raw.split("\n")) {
      const codex = /^\{"method":\s*"item\/completed"/.test(line);
      if (codex && !line.includes('"agentMessage"')) {   // the agent's steps, and what it wrote between them, are not searched
        if (/"type":\s*"(?:commandExecution|fileChange|mcpToolCall|webSearch)"/.test(line)) left = [];
        continue;
      }
      if (!codex && !/^\{"type":\s*"(?:scholium|result|assistant)"/.test(line)) continue;
      let e = null;
      try { e = JSON.parse(line); } catch (err) { continue; }
      if (codex) {
        const item = (e.params && e.params.item) || {};
        if (item.type === "agentMessage" && item.text) left.push(String(item.text));
      } else if (e.type === "assistant") {
        for (const c of (e.message && Array.isArray(e.message.content) && e.message.content) || []) {
          if (c && c.type === "text" && c.text) left.push(String(c.text));
          else if (c && c.type === "tool_use") left = [];
        }
      } else if (e.type === "result") {
        const text = !e.is_error && typeof e.result === "string" ? e.result : "";
        parts.push(...left.filter(t => !text.includes(t)), text);
        left = [];
      } else if (e.subtype === "run") { parts.push(...left); left = []; }
      else if (e.subtype === "unfinished") left.push(String(e.text || ""));
      else if (e.subtype === "prompt" || e.subtype === "steer") {
        if (e.quote && e.quote.text) parts.push(String(e.quote.text));
        parts.push(String(e.text || ""));
      }
    }
    const text = parts.concat(left).join("\n");
    this.chatTexts.set(c.path, { at: c.at, size: c.size, text, folded: this.searchable(text) });
    return text;
  },

  // letters and quotation marks as they are compared
  fold(s) { return String(s || "").normalize("NFKC").toLowerCase().replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"'); },

  // a text as it is shown, without the marks of the formatting and the citations, which may stand within a phrase
  shownWords(text) {
    return String(text || "").replace(/\s*\[#\d+\]/g, "").replace(/\[([^\]\n]*)\]\([^()\s]*\)/g, "$1").replace(/[*`]+|(?<![\p{L}\p{N}])_+|_+(?![\p{L}\p{N}])/gu, "");
  },

  // what the words are looked for in: the text as it is written and as it is shown
  searchable(text) {
    const folded = this.fold(text), shown = this.shownWords(text);
    return shown === text ? folded : folded + "\n" + this.fold(shown);
  },

  // where words are found in a conversation: "title", "text", or null when it does not have them all
  found(words, title, folded) {
    const head = this.fold(title);
    if (!words.length || !words.every(w => head.includes(w) || folded.includes(w))) return null;
    return words.every(w => head.includes(w)) ? "title" : "text";
  },

  // some of a text around the first of the words that it has, as it is shown
  excerpt(words, text) {
    const flat = this.shownWords(text).replace(/\s+/g, " ").normalize("NFC"), folded = this.fold(flat), word = words.find(w => folded.includes(w));
    const at = word ? folded.indexOf(word) : 0;
    // Folding makes some characters longer (… ½ ﬁ) and others shorter. Narrow the hit to a small piece before folding
    // individual characters.
    let from = 0, n = 0;
    for (const size of [2048, 64, 1]) {
      while (n < at && from < flat.length) {
        let to = Math.min(flat.length, from + size);
        while (/[\uDC00-\uDFFF\p{Grapheme_Extend}]/u.test(flat.charAt(to))) to++;   // keep pairs and combining marks together
        const more = this.fold(flat.slice(from, to)).length;
        if (size > 1 && n + more > at) break;
        n += more;
        from = to;
      }
    }
    from = Math.max(0, from - 24);
    if (/[\uDC00-\uDFFF]/.test(flat.charAt(from))) from += 1;
    return (from > 0 ? "…" : "") + this.cut(flat.slice(from), 90);
  },

  searchWords(typed) { return this.fold(typed).split(/\s+/).filter(Boolean); },

  // the conversations that have all the words, of the paper shown (own) and of the others, newest first: { key, id, path, at,
  // title, near, paper }; more: how many of the others are left out. null once going() says that the search is over
  async searchChats(typed, own, going = () => true) {
    if (!going()) return null;
    const words = this.searchWords(typed), mine = [], others = [];
    const keys = [...new Set(own.concat((await this.children(PathUtils.join(this.root(), "papers"))).map(p => PathUtils.filename ? PathUtils.filename(p) : p.split(/[\\/]/).pop())))];
    await this.loadLibraries(keys);
    let since = Date.now();
    for (const key of keys) {
      if (!going()) return null;
      const att = this.attOfKey(key);
      if (!att || this.discarded(att)) continue;
      for (const c of await this.conversations(key)) try {
        if (Date.now() - since > this.SEARCH_SLICE_MS) { await Zotero.Promise.delay(0); since = Date.now(); }   // the window goes on meanwhile
        if (!going()) return null;
        const title = await this.convTitle(key, c.id);
        let text = "";
        if (!this.found(words, title, "")) {   // a match in the title alone needs no excerpt
          if (!going()) return null;
          text = await this.chatText(c);
          const kept = this.chatTexts.get(c.path);
          if (!text || !kept || !this.found(words, title, kept.folded)) continue;
        }
        (own.includes(key) ? mine : others).push(Object.assign(c, { title, text, att }));
      } catch (e) { this.log(`conversation ${c.path} not searched: ` + e); }
    }
    if (!going()) return null;
    const newest = list => list.sort((a, b) => b.at - a.at);
    // the words around a hit, only for those that are shown
    const shown = (list, of) => list.map(({ text, att, ...c }) => Object.assign(c, { near: text ? this.excerpt(words, text) : "", paper: of ? this.paperTitle(att) : "" }));
    return { mine: shown(newest(mine), false), others: shown(newest(others).slice(0, this.SEARCH_MAX), true), more: Math.max(0, others.length - this.SEARCH_MAX) };
  },

  // what runs or waits for papers other than those shown: { key, kind, conv, title, running }
  runsElsewhere(keys) {
    const seen = new Set(), out = [];
    for (const j of [...this.active].concat(this.queue.filter(q => !this.isHeld(q)))) {
      const key = this.keyOf(j.att), kind = j.kind || "chat", id = [key, kind, j.conv || ""].join("/");
      if (keys.includes(key) || seen.has(id)) continue;
      seen.add(id);
      out.push({ key, kind, conv: j.conv || null, title: j.title || this.paperTitle(j.att), running: !!this.runOfJob(j) });
    }
    return out.sort((a, b) => b.running - a.running);
  },

  // a paper selected in the library with its section on a tab; conv: the conversation its chat goes to, when given
  async goToPaper(win, key, kind = "chat", conv = null) {
    await this.loadLibraries([key]);
    const att = this.attOfKey(key);
    if (!att || !win || !win.ZoteroPane) return false;
    if (kind === "chat" && conv) await this.chooseConv(key, conv);
    try { if (win.Zotero_Tabs) win.Zotero_Tabs.select("zotero-pane"); } catch (e) {}
    // an item with several PDFs shows the one Zotero opens: another one is selected itself
    let shown = null;
    try { shown = att.parentID ? await this.resolve(Zotero.Items.get(att.parentID)) : null; } catch (e) {}
    try { await win.ZoteroPane.selectItem(shown && shown.att.id === att.id ? att.parentID : att.id); } catch (e) { this.log("paper not selected: " + e); return false; }
    let pane = null;
    for (let i = 0; i < 20 && !(pane = this.paneFor(win, key)); i++) await Zotero.Promise.delay(50);
    if (!pane) return false;
    pane.preferKey = key;
    this.setTab(pane, kind);
    for (const p of [...this.panes.values()]) if (p.keys.includes(key)) await this.showConversation(p);
    await this.revealSection(win, pane);
    return true;
  },

  // the history's search box, which stays while the rows under it change; ↓ goes to the first row
  searchBox(pane) {
    const input = pane.doc.createElement("input");
    input.className = "scholium-history-search";
    input.setAttribute("type", "text");
    input.setAttribute("no-native", "true");
    input.setAttribute("no-windows-native", "true");
    input.setAttribute("aria-label", this.text("historySearch"));
    input.placeholder = this.text("historySearch");
    let timer = null;
    const typed = e => {
      if (e && e.isComposing) return;   // an input method's word is searched once it is whole
      clearTimeout(timer);
      timer = setTimeout(() => { this.renderHistory(pane).catch(e => this.log("history failed: " + e)); }, this.SEARCH_MS);
    };
    input.addEventListener("input", typed);
    input.addEventListener("compositionend", () => typed());
    input.addEventListener("keydown", e => {
      if (e.isComposing) return;   // the keys of an input method's word are its own
      if (e.key === "Escape" && input.value) {   // first the words, then the layer
        e.preventDefault();
        e.stopPropagation();
        input.value = "";
        this.renderHistory(pane).catch(err => this.log("history failed: " + err));
      } else if (e.key === "ArrowDown") {
        const row = [...(pane.popover ? pane.popover.node.children : [])].find(r => /^scholium-history-row/.test(r.className));
        const first = row && this.firstControl(row);
        if (first) { e.preventDefault(); e.stopPropagation(); first.focus(); }
      }
    });
    return input;
  },

  // a row of the history that leads elsewhere or says where words were found: a line, its time or state, and a line under it
  foundRow(pane, title, side, under, go) {
    const doc = pane.doc, row = doc.createElement("div"), open = doc.createElement("button");
    const span = (cls, text) => { const s = doc.createElement("span"); s.className = cls; s.textContent = text; return s; };
    row.className = "scholium-history-row found";
    open.className = "scholium-history-open";
    open.title = [title, under].filter(Boolean).join("\n");
    const line = span("scholium-history-line", "");
    line.append(span("scholium-history-title", title), span("scholium-history-time", side));
    open.append(line);
    if (under) open.append(span("scholium-history-near", under));
    open.addEventListener("click", () => { go().catch(e => this.log("not opened: " + e)); });
    row.append(open);
    return row;
  },
});
