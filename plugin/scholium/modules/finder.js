// ScholiumRunner, continued: finding conversations: the history's search over the paper shown and all others, the runs of
// other papers, and the way to a paper's conversation

Object.assign(ScholiumRunner, {
  SEARCH_MS: 200,   // from the last key typed to the search
  SEARCH_MAX: 40,   // the conversations of other papers it shows, the newest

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

  // the words of a conversation, the user's and the answers', read again when its log changed
  async chatText(c) {
    const had = this.chatTexts.get(c.path);
    if (had && had.at === c.at) return had.text;
    const parts = [];
    let raw = "";
    try { raw = await IOUtils.readUTF8(c.path); } catch (e) { return ""; }
    for (const line of raw.split("\n")) {
      if (!/^\{"type":\s*"(?:scholium|result)"/.test(line)) continue;   // the agent's steps are not searched
      let e = null;
      try { e = JSON.parse(line); } catch (err) { continue; }
      if (e.type === "result" ? !e.is_error : e.subtype === "prompt" || e.subtype === "steer") parts.push(String((e.type === "result" ? e.result : e.text) || ""));
    }
    const text = parts.join("\n");
    this.chatTexts.set(c.path, { at: c.at, text });
    return text;
  },

  // where words are found in a conversation: "" for its title, some of the text around the first of them for its text, null
  // when it does not have them all
  found(words, title, text) {
    const low = s => String(s || "").normalize("NFKC").toLowerCase();
    const all = low(title) + "\n" + low(text);
    if (!words.length || !words.every(w => all.includes(w))) return null;
    if (words.every(w => low(title).includes(w))) return "";
    const flat = String(text).replace(/\[#\d+\]/g, "").replace(/\s+/g, " "), at = low(flat).indexOf(words.find(w => low(flat).includes(w)) || words[0]);
    const from = Math.max(0, at - 24);
    return (from > 0 ? "…" : "") + this.cut(flat.slice(from), 90);
  },

  searchWords(typed) { return String(typed || "").normalize("NFKC").toLowerCase().split(/\s+/).filter(Boolean); },

  // the conversations that have all the words, of the paper shown (own) and of the others, newest first: { key, id, path, at,
  // title, near, paper }. null once going() says that the search is over
  async searchChats(typed, own, going = () => true) {
    const words = this.searchWords(typed), mine = [], others = [];
    const keys = [...new Set(own.concat((await this.children(PathUtils.join(this.root(), "papers"))).map(p => PathUtils.filename ? PathUtils.filename(p) : p.split(/[\\/]/).pop())))];
    for (const key of keys) {
      const att = this.attOfKey(key);
      if (!att || this.discarded(att)) continue;
      for (const c of await this.conversations(key)) {
        if (!going()) return null;
        const title = await this.convTitle(key, c.id), near = this.found(words, title, await this.chatText(c));
        if (near !== null) (own.includes(key) ? mine : others).push(Object.assign(c, { title, near, paper: own.includes(key) ? "" : this.paperTitle(att) }));
      }
    }
    const newest = list => list.sort((a, b) => b.at - a.at);
    return going() ? { mine: newest(mine), others: newest(others).slice(0, this.SEARCH_MAX) } : null;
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
    return out;
  },

  // a paper selected in the library with its section on a tab; conv: the conversation its chat goes to, when given
  async goToPaper(win, key, kind = "chat", conv = null) {
    const att = this.attOfKey(key);
    if (!att || !win || !win.ZoteroPane) return false;
    if (kind === "chat" && conv) await this.chooseConv(key, conv);
    try { if (win.Zotero_Tabs) win.Zotero_Tabs.select("zotero-pane"); } catch (e) {}
    try { await win.ZoteroPane.selectItem(att.parentID || att.id); } catch (e) { this.log("paper not selected: " + e); return false; }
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
    input.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { this.renderHistory(pane).catch(e => this.log("history failed: " + e)); }, this.SEARCH_MS);
    });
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
