// ScholiumRunner, continued: words typed and not sent, kept in <data dir>/scholium/drafts.json until they are, so that they
// are in their box again after Zotero was closed or crashed, or the plugin was updated

Object.assign(ScholiumRunner, {
  DRAFTS_SAVE_MS: 800,   // how long after the last key they are written
  DRAFTS_DAYS: 60,       // an older one is let go
  DRAFTS_MAX: 200,       // how many are kept, the latest
  DRAFTS_CHARS: 100000,  // and how much of one
  draftsAt: new Map(),   // each one's words and when they were written so, by its key (unsentKey)
  draftsFile: null,      // what the file holds; null until it was read
  draftsTimer: null,
  draftsRetry: null,     // the next try to read a file that could not be read
  draftTwins: new Map(), // the key under which words given back (giveBack) are kept a second time: { other, text }

  draftsPath() { return PathUtils.join(this.root(), "drafts.json"); },

  // the words of unsent as the file has them: { key: { text, at } }, the latest first
  draftsText() {
    const now = Date.now(), all = [];
    for (const [key, words] of this.unsent) {
      const text = String(words || "").slice(0, this.DRAFTS_CHARS);
      if (!key || !text.trim()) continue;
      const had = this.draftsAt.get(key), at = had && had.text === text ? had.at : now;
      this.draftsAt.set(key, { text, at });
      all.push([key, { text, at }]);
    }
    all.sort((a, b) => b[1].at - a[1].at);
    return JSON.stringify(Object.fromEntries(all.slice(0, this.DRAFTS_MAX)));
  },

  // the words changed: written once no more keys come
  draftsLater() {
    if (this.stopped) return;
    clearTimeout(this.draftsTimer);
    this.draftsTimer = setTimeout(() => { this.saveDrafts(); }, this.DRAFTS_SAVE_MS);
  },

  // written at once, without a wait before the first call: Zotero ends once what it was asked to write is written
  saveDrafts() {
    clearTimeout(this.draftsTimer);
    this.draftsTimer = null;
    if (this.draftsFile === null) return Promise.resolve();   // not read yet: what it holds would go
    const text = this.draftsText();
    if (text === this.draftsFile) return Promise.resolve();
    this.draftsFile = text;
    const path = this.draftsPath();
    const failed = e => { this.log("drafts not saved: " + e); if (this.draftsFile === text) this.draftsFile = ""; };
    try {
      IOUtils.makeDirectory(this.root(), { createAncestors: true, ignoreExisting: true }).catch(() => {});
      return IOUtils.writeUTF8(path, text, { tmpPath: path + ".tmp" }).catch(failed);
    } catch (e) { failed(e); return Promise.resolve(); }
  },

  // read as the plugin starts: into the boxes that are open and empty, and for those that open later. A file that is there
  // and cannot be read is not written over: it is tried again. Read once more a while after an update, whose old copy may
  // stop, and write its words, after this one started
  async loadDrafts() {
    await this.settled();   // an earlier version's folders are where they belong
    let saved = {}, text = "{}";
    try { text = await IOUtils.readUTF8(this.draftsPath()); }
    catch (e) {
      if (!e || e.name !== "NotFoundError") {
        this.log("drafts not read: " + e);
        if (!this.stopped) this.draftsRetry = setTimeout(() => { this.loadDrafts().catch(() => {}); }, 10000);
        return;
      }
    }
    if (this.stopped || text === this.draftsFile) return;
    try { saved = JSON.parse(text); } catch (e) { this.log("drafts damaged: " + e); }
    this.draftsFile = text;
    const oldest = Date.now() - this.DRAFTS_DAYS * 86400000;
    for (const [key, d] of Object.entries(saved && typeof saved === "object" ? saved : {})) {
      if (!d || typeof d.text !== "string" || !d.text.trim() || !(d.at > oldest) || this.unsent.has(key)) continue;
      this.unsent.set(key, d.text);
      this.draftsAt.set(key, { text: d.text, at: d.at });
    }
    for (const pane of this.panes.values()) {
      const words = this.unsent.get(this.unsentKey(pane));
      if (!words || String(pane.input.value || "").trim()) continue;
      pane.input.value = words;
      this.fitInput(pane);
    }
  },

  // words added to those kept for a section's item in one of its conversations, after them; a box that shows them has them too
  addDraft(key, words) {
    const had = String(this.unsent.get(key) || "").trimEnd(), all = had ? had + "\n\n" + words : words;
    this.unsent.set(key, all);
    for (const p of this.panes.values()) if (this.unsentKey(p) === key) { p.input.value = all; this.fitInput(p); }
    this.draftsLater();
  },

  // Zotero closes with messages waiting: each goes back to the box of its conversation, before what is typed there, as does
  // the wish of an annotation that did not start. (An update hands the queue itself over: carryOver.) A question being edited
  // goes there too, once it has other words
  waitingToDrafts(update) {
    const waiting = new Map(), add = (key, words) => { waiting.set(key, (waiting.get(key) || []).concat(words)); };
    for (const edits of this.edits.values()) {
      for (const e of edits.values()) if (e.draft && String(e.text || "").trim()) add(e.draft, e.text.trim());
    }
    if (!update) this.queuedWords(add);
    for (const [key, list] of waiting) this.unsent.set(key, list.concat(String(this.unsent.get(key) || "").trim() || []).join("\n\n"));
  },

  queuedWords(add) {
    const running = new Set([...this.runs.values()].filter(r => r.logged || r.delivered).map(r => r.source));   // its log has the others' words
    const active = new Set([...this.active, ...[...this.runs.values()].map(r => r.source)]);
    for (const j of [...active].filter(a => a && !running.has(a) && !a.ended && !this.queue.includes(a)).concat(this.queue)) {
      const words = String((j.annotate ? j.extra : j.compact ? "" : j.say) || "").trim();
      if (!words || this.started(j) || j.logged || !j.att) continue;
      const kind = j.kind || "chat", index = this.indexes.get(this.keyOf(j.att));
      // the wishes of an annotation to come: with the session its tab shows next time
      const conv = j.conv || (kind === "annotate" && index && index.annotation[j.agent]) || "";
      const key = `${j.att.libraryID}/${j.typedAt || j.att.parentItemKey || j.att.key}/${kind}/${kind === "annotate" ? j.agent : ""}/${conv}`;
      add(key, words);
    }
  },
});
