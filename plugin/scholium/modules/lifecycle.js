// ScholiumRunner, continued: the runner's start, hand-over and stop

Object.assign(ScholiumRunner, {
  // `update`: this copy may replace another (an update or a downgrade), which may hand papers over (carryOver); at
  // Zotero's start a hand-over that no copy took is dropped
  start(pluginID, update = false) {
    this.pluginID = pluginID;
    this.stopped = false;
    this.adoptCodexHome();
    // Zotero keeps this recovery queue while a plugin copy is disabled or replaced.
    this.pendingLogs = Zotero.ScholiumPendingLogs || this.pendingLogs;
    Zotero.ScholiumPendingLogs = this.pendingLogs;
    Zotero.ScholiumLogWriter = this;
    for (const [path, pending] of this.pendingLogs) {
      const r = pending.restore;
      if (r) {
        this.replaced.set(`${r.key}/${r.conv}`, r);
        this.notes.set(`${r.key}/chat`, { text: this.text("undoNotRestored"), error: true, at: Date.now(), conv: r.conv });
      } else if (pending.completed) {
        const done = pending.completed;
        this.notes.set(`${done.key}/${done.kind}`, { text: this.text("logNotSaved"), error: true, at: Date.now(), conv: done.conv,
          pendingLog: path });
      }
    }
    this.startFolders();
    this.loadDrafts().catch(e => this.log("drafts not read: " + e));
    if (this.pendingLogs.size) this.scheduleLogRetry();
    // more runs at once allowed in the settings: what waits starts
    try { this.maxRunsObserver = Zotero.Prefs.registerObserver(this.pref + "maxRuns", () => this.pump(), true); }
    catch (e) { this.log("settings not observed: " + e); }
    try { this.fontObserver = Zotero.Prefs.registerObserver("fontSize", () => {
      // a list read at its end stays there with the taller lines
      const ends = [...this.panes.values()].flatMap(p => this.paneViews(p)).filter(v => v.list.clientHeight > 0 && this.atEnd(v.list));
      for (const win of this.windows()) this.scaleFont(win);
      for (const pane of this.panes.values()) this.fitBox(pane);
      for (const v of ends) v.list.scrollTop = v.list.scrollHeight;
    }); }
    catch (e) { this.log("font size not observed: " + e); }
    this.registerPane(pluginID);
    try {
      // a handler left registered (see unregisterReaderListener) does nothing once this copy stopped
      const handler = this.menuHandler = event => { if (this.menuHandler === handler) this.contextMenuItem(event); };
      Zotero.Reader.registerEventListener("createViewContextMenu", this.menuHandler, pluginID);
      const ofOne = this.annotationMenuHandler = event => { if (this.annotationMenuHandler === ofOne) this.annotationMenuItem(event); };
      Zotero.Reader.registerEventListener("createAnnotationContextMenu", ofOne, pluginID);
    } catch (e) { this.log("context menu not registered: " + e); }
    // the Scholium page of Zotero's settings; Zotero removes it when the plugin stops
    if (Zotero.PreferencePanes && this.rootURI) {
      Zotero.PreferencePanes.register({ pluginID, src: this.rootURI + "settings.xhtml", label: "Scholium",
                                        image: this.chrome + "icon20.svg", scripts: [this.rootURI + "settings.js"],
                                        stylesheets: [this.chrome + "settings.css"] })
        .then(id => { this.prefPaneID = id; }, e => this.log("settings page not registered: " + e));
    }
    // the settings page asks what the plugin finds by itself, for the grey text of the program boxes, and runs the setup check
    this.settingsApi = { found: agent => this.foundProgram(agent), setupCheck: onLine => this.setupCheck(onLine), fix: action => this.setupFix(action),
                         copy: lines => this.copySetup(lines), report: lines => this.reportProblem(lines), configs: () => this.configList(), saveConfig: (agent, c) => this.saveConfig(agent, c),
                         removeConfig: (agent, id) => this.removeConfig(agent, id), chooseConfig: (agent, id) => this.chooseConfig(agent, id) };
    Zotero.Scholium = this.settingsApi;
    for (const win of this.windows()) this.addToWindow(win);
    if (!update) {
      if (this.getPref("carryOver")) { try { Zotero.Prefs.set(this.pref + "carryOver", "", true); } catch (e) {} }
      return;
    }
    // Zotero's handlers for an update do not wait for each other: the copy it replaces may stop after this one
    // started, so its papers are looked for again a moment later
    this.restoreQueue().catch(e => this.log("queue not restored: " + e));
    this.restoreTimer = setTimeout(() => {
      this.restoreQueue().catch(e => this.log("queue not restored: " + e));
      this.loadDrafts().catch(e => this.log("drafts not read: " + e));
    }, 5000);
  },

  // the papers still to do when an update replaces this copy, the running one first, as a preference that the new
  // copy reads when it starts (restoreQueue): the running paper continues its conversation, the others start; a pause
  // for a limit and a wait for a second try go on
  async carryOver(runs) {
    // Only a flag goes into the preference. The original log and its preview stay in memory across the update.
    const edits = new Map();
    const pendingEdit = j => {
      if (!j.edited) return;
      const id = `${this.keyOf(j.att)}/${j.conv}`, r = this.replaced.get(id);
      if (!r || r.cut === undefined || r.restoring) return;
      edits.set(id, Object.assign({}, r, { timer: null }));
      return true;
    };
    const plain = j => ({ key: j.att.key, libraryID: j.att.libraryID, typedAt: j.typedAt, agent: j.agent, extra: j.extra || "", say: j.say || "",
                          pendingEdit: pendingEdit(j),
                          resume: j.resume || null, home: j.home || "", asked: !!j.asked, question: !!j.question, annotate: !!j.annotate, own: j.own || 0,
                          interrupted: !!j.interrupted, updated: !!j.updated, fresh: !!j.fresh, conv: j.conv || null, asking: !!j.asking,
                          logged: !!j.logged, throttled: !!j.throttled, retried: !!j.retried, tries: j.tries || 0, retryAt: j.retryAt || 0, kind: j.kind || "chat",
                          compact: !!j.compact, qid: j.qid || null, failed: !!j.failed, quote: j.quote || null, rewind: j.rewind || null,
                          turnAt: Number.isInteger(j.turnAt) ? j.turnAt : null, leftAt: this.leftOf(j.leftAt),
                          newConv: !!j.newConv, papers: Array.isArray(j.papers) ? j.papers : null, annotationQueue: j.annotationQueue || null,
                          whole: !!j.whole, partsScript: j.partsScript || null, shown: j.shown || 0, wroteSet: !!j.wroteSet, unfinished: j.unfinished || null });
    const jobs = [], writes = [];
    for (const running of [].concat(runs || [])) {
      if (!running || !running.source || running.source.undone) continue;
      const j = running.source;
      if (running.editWrite) {
        // Snapshot before stop clears the queue. A rejected write leaves the preview for the new copy to retry.
        const job = plain(j);
        jobs.push(job);
        writes.push(running.editWrite.then(() => {
          job.logged = true;
          delete job.pendingEdit;
          edits.delete(`${this.keyOf(j.att)}/${j.conv}`);
        }));
        continue;
      }
      // once the agent has answered to the prompt the conversation holds it, and the paper continues there (a queued
      // message that was sent, too: no row); before that the paper is handed over as it was queued, the user's words with
      // it. A compaction is handed over as one, with its focus: the new copy compacts again. An edited question goes back
      // to its point until the agent made a new session of it
      jobs.push(running.session && running.delivered && !j.compact
        ? Object.assign(plain(j), { resume: running.session, say: "", extra: "", asked: !!(j.say || j.asked), annotate: false, compact: false,
                                    question: false, fresh: false, logged: false, throttled: false, retried: false, retryAt: 0,
                                    updated: true, qid: null, rewind: running.session === j.resume ? j.rewind || null : null })
        : Object.assign(plain(j), { logged: !!(j.logged || running.logged) }));
    }
    const deleting = new Map();
    for (const j of this.queue) {
      const job = plain(j);
      const entry = j.qid && j.conv && this.deleting.get(this.convPath(this.keyOf(j.att), j.conv));
      if (entry) deleting.set(job, entry);
      jobs.push(job);
    }
    // a job between the queue and its run (it waits for the folders or its log to be written): as it was queued
    const going = new Set([].concat(runs || []).map(r => r && r.source));
    for (const j of this.active || []) if (!going.has(j) && !this.queue.includes(j) && !j.ended) jobs.push(plain(j));
    // each pause, by its agent and its configuration's folder (configKey): { until, known, throttled, agent and home when
    // it is not the agent's own folder }
    const paused = this.paused ? Object.fromEntries(Object.entries(this.paused).map(([k, p]) =>
      [k, Object.assign({ until: p.until, known: p.known, throttled: !!p.throttled }, p.home ? { agent: p.agent, home: p.home } : {})])) : null;
    const held = [...this.heldQueues];
    // Stop clears the queue immediately. Keep its snapshot until the pending deletions have succeeded or failed.
    if (deleting.size || writes.length) await Promise.allSettled(writes.concat([...deleting.values()].map(d => d.finishing)));
    const kept = jobs.filter(j => !deleting.get(j)?.deleted);
    if (!kept.length) return;
    if (edits.size) Zotero.ScholiumPendingEdits = edits;
    Zotero.Prefs.set(this.pref + "carryOver", JSON.stringify({ jobs: kept, paused, held }), true);
    // The new copy may already have checked twice while a deletion was pending.
    const owner = Zotero.ScholiumLogWriter;
    if (owner && owner !== this && !owner.stopped) await owner.restoreQueue();
  },

  // the papers an update interrupted (carryOver), queued again once
  async restoreQueue() {
    await this.settled();
    if (this.stopped) return;   // a copy stopped while it waited: what was handed over stays for the next one
    const raw = this.getPref("carryOver");
    if (!raw) return;
    try { Zotero.Prefs.set(this.pref + "carryOver", "", true); } catch (e) {}
    let saved = null;
    try { saved = JSON.parse(raw); } catch (e) { return; }
    const jobs = [];
    const edits = Zotero.ScholiumPendingEdits;
    delete Zotero.ScholiumPendingEdits;
    for (const s of (saved && Array.isArray(saved.jobs) && saved.jobs) || []) {
      const att = s && Zotero.Items.getByLibraryAndKey(s.libraryID, s.key);
      const job = att ? await this.resolve(att) : null;
      // a paper's chat and its annotation are handed over each, with the messages queued behind them
      const kind = s && s.kind === "annotate" ? "annotate" : "chat";
      const qid = s && typeof s.qid === "string" && s.qid ? s.qid : null;
      const conv = s && typeof s.conv === "string" && s.conv ? s.conv : null;   // each conversation's run is handed over
      // its conversation busy here already, as busy() tells a paper's: starting, running or queued (a paper's annotation:
      // any of its annotations)
      const key = job && this.keyOf(job.att);
      const mine = (k, c) => (k || "chat") === kind && (kind === "annotate" || (c || null) === conv);
      const going = job && ([...this.active].some(j => this.keyOf(j.att) === key && mine(j.kind, j.conv))
                            || this.paperRuns(key).some(r => mine(r.kind, r.conv))
                            || this.queue.some(j => this.keyOf(j.att) === key && mine(j.kind, j.conv) && !this.isHeld(j)));
      if (!job || (!qid && (going
                            || jobs.some(j => !j.qid && this.keyOf(j.att) === this.keyOf(job.att) && j.kind === kind && (j.conv || null) === conv)))) continue;
      const agent = s.agent === "codex" ? "codex" : "claude";
      Object.assign(job, { agent, extra: String(s.extra || ""), say: String(s.say || ""), resume: s.resume || null, home: typeof s.home === "string" ? s.home : this.configDir(agent), asked: !!s.asked,
                           question: !!s.question, annotate: !!s.annotate, own: Number(s.own) || 0, updated: !!s.updated, fresh: !!s.fresh,
                           conv: typeof s.conv === "string" && s.conv ? s.conv : null, asking: !!(s.asking || s.question),
                           logged: !!s.logged, newConv: !!s.newConv, interrupted: !!s.interrupted, throttled: !!s.throttled, retried: !!s.retried, tries: Number(s.tries) || 0,
                           retryAt: Number(s.retryAt) || 0, kind, compact: !!s.compact, qid, failed: !!(qid && s.failed),
                            quote: this.quoteOf(s.quote), rewind: this.pointOf(s.rewind),
                            annotationQueue: s.annotationQueue && typeof s.annotationQueue === "object" ? s.annotationQueue : null,
                           turnAt: Number.isInteger(s.turnAt) ? s.turnAt : null, leftAt: this.leftOf(s.leftAt),
                           whole: !!s.whole, partsScript: typeof s.partsScript === "string" ? s.partsScript : null, shown: Number(s.shown) || 0, wroteSet: !!s.wroteSet,
                           unfinished: s.unfinished && typeof s.unfinished === "object" ? { parts: !!s.unfinished.parts } : null },
                    Array.isArray(s.papers) ? { papers: s.papers.filter(r => r && typeof r.key === "string" && r.key) } : {});
      if (s.typedAt === job.att.key || s.typedAt === job.att.parentItemKey) job.typedAt = s.typedAt;
      if (s.pendingEdit) {
        const id = `${key}/${conv}`, r = edits && edits.get(id);
        if (!r || r.path !== this.convPath(key, conv)) {
          this.heldQueues.add(this.queueKey(job));
          this.giveBack(job);
          continue;
        }
        job.edited = true;
        this.replaced.set(id, r);
        r.timer = setTimeout(() => this.undoTimeUp(id), this.UNDO_MS);
      }
      if (qid) this.qseq = Math.max(this.qseq, Number(qid) || 0);
      // a copy before the paper's conversations hands over its one conversation per agent, which became that agent's
      // first: a paper interrupted there has its turn in that log; an annotation not begun starts a session of its own
      if (!("conv" in s)) {
        if (!job.say && !job.resume) job.annotate = true;
        // a question that goes on is the conversation's already; words whose run had begun are the last turn of its log,
        // asked again there
        if (job.resume) job.question = false;
        const legacy = job.say ? await this.readLog(this.keyOf(job.att), this.LEGACY[agent]) : null;
        const last = legacy && legacy.turns[legacy.turns.length - 1];
        const begun = !!last && !last.done && last.user === job.say;
        if (job.resume || job.interrupted || job.retried || begun) job.conv = this.LEGACY[agent];
        else {
          if (job.annotate) job.kind = "annotate";
          await this.place(job);
        }
        if (job.interrupted || begun) job.logged = true;
        if (begun) job.turnAt = legacy.turns.length - 1;
        // that copy kept neither of these for a follow-up
        job.own = job.att.getAnnotations().filter(a => ScholiumToggle.isOwn(a)).length;
        const log = await this.readLog(this.keyOf(job.att), job.conv);
        if (!job.annotate) job.asking = !!(job.question || (log && log.question));
      }
      jobs.push(job);
    }
    if (!jobs.length) return;
    for (const k of (Array.isArray(saved.held) && saved.held) || []) if (typeof k === "string") this.heldQueues.add(k);
    // a limit that still holds: its agent's runs wait for it, as before the update. An earlier copy's one pause held the
    // queue behind the paper the limit interrupted, at its head: it is that paper's agent's (should another paper's run be
    // at the head, its agent waits for that reset instead, as the whole queue did before)
    const p = saved.paused && typeof saved.paused === "object" ? saved.paused : {};
    const head = (Array.isArray(saved.jobs) && saved.jobs[0]) || {};
    const pauses = "until" in p ? { [this.agentOf(head)]: p } : p;
    for (const [k, q] of Object.entries(pauses)) {
      const agent = q && typeof q.home === "string" ? q.agent : k, home = (q && typeof q.home === "string" && q.home) || "";
      if (!this.AGENTS.includes(agent) || !q || !(q.until > Date.now()) || this.pauseOf(agent, home)) continue;
      this.paused = Object.assign(this.paused || {}, { [this.configKey(agent, home)]: { agent, home, until: q.until, known: !!q.known, throttled: !!q.throttled,
                                                                  timer: setTimeout(() => { this.resumeQueue(agent, home); }, q.until - Date.now()) } });
    }
    this.enqueue(jobs);
  },

  // `update`: an update or a downgrade replaces this copy, which hands the papers still to do over to the new one.
  // The running paper's log records that its run was interrupted.
  stop(update = false) {
    this.waitingToDrafts(update);
    this.saveDrafts();
    this.stopped = true;
    if (Zotero.ScholiumLogWriter === this) delete Zotero.ScholiumLogWriter;
    const running = [...this.runs.values()].filter(r => !r.gone);
    for (const r of running) {
      if (!r.log) continue;
      const mark = { type: "scholium", subtype: "end", outcome: "interrupted", text: this.text("interruptedLine"),
                     duration_ms: Date.now() - r.started };
      this.appendLog({ logPath: r.log }, [JSON.stringify(mark)]).catch(() => {});
    }
    clearTimeout(this.logRetryTimer);
    this.logRetryTimer = null;
    this.retryLogs().catch(e => this.log("logs not saved while stopping: " + e));
    // Finish outstanding deletions before handing their queued messages over.
    for (const path of [...this.deleting.keys()]) this.finishDelete(path).catch(() => {});
    if (update) this.carryOver(running).catch(e => this.log("queue not kept: " + e));
    clearTimeout(this.restoreTimer);
    clearTimeout(this.migrateRetry);
    this.migrateRetry = null;
    if (this.maxRunsObserver) {
      try { Zotero.Prefs.unregisterObserver(this.maxRunsObserver); } catch (e) {}
      this.maxRunsObserver = null;
    }
    if (this.fontObserver) {
      try { Zotero.Prefs.unregisterObserver(this.fontObserver); } catch (e) {}
      this.fontObserver = null;
    }
    clearTimeout(this.searchIdle);
    this.chatTexts.clear();
    if (this.migrateDone) this.migrateDone();   // what waits for the second try goes on, to find the plugin stopped
    if (this.editor) this.closeProfile(this.editor, false);
    this.closeImageViewer();
    for (const p of Object.values(this.paused || {})) this.endPause(p.agent, p.home);
    this.paused = null;
    this.queue = [];
    for (const r of this.removedQueued.values()) clearTimeout(r.timer);
    this.removedQueued.clear();
    // an edit's old conversation can no longer come back: the threads only it used are archived
    for (const r of this.replaced.values()) {
      clearTimeout(r.timer);
      if (r.failed || r.restoring) continue;
      try { this.archiveReplaced(r); } catch (e) {}
    }
    this.replaced.clear();
    if (this.savedRemoved) clearTimeout(this.savedRemoved.timer);
    this.savedRemoved = null;
    this.heldQueues.clear();
    this.qseq = 0;
    this.heldBack.clear();   // a confirmation is the next message's to this copy
    this.cancel();
    for (const r of running) {
      try { if (r.current) r.current.proc.kill(); } catch (e) {}   // without waiting for Codex to end its turn
      try { if (r.partsProc) r.partsProc.kill(); } catch (e) {}
      this.endRun(r);
    }
    this.katexLib = undefined;
    this.i18n = {};
    this.mathCache.clear();
    this.citations.clear();
    this.citationReads.clear();
    for (const d of this.figuresDrawn.values()) { try { if (d.proc) d.proc.kill(); } catch (e) {} }
    this.figuresDrawn.clear();
    this.stopPreparing();
    this.ownSkillReady = null;
    try { if (this.codexRefresh) this.codexRefresh.close(); } catch (e) {}
    this.unsent.clear();
    this.edits.clear();
    clearTimeout(this.draftsRetry);
    this.draftsAt.clear();
    this.draftTwins.clear();
    this.draftsFile = null;
    for (const win of this.windows()) this.removeFromWindow(win);
    try { if (this.paneID) Zotero.ItemPaneManager.unregisterSection(this.paneID); } catch (e) {}
    // Zotero takes a section's button out of the reader's sidenav only through an open reader's item pane: once the reader
    // tabs are closed it stays there, hidden, and comes back with its old icon. The sidenav's own removePane takes it away
    for (const win of this.windows()) {
      try {
        const nav = this.paneID && win.document.getElementById("zotero-context-pane-sidenav");
        if (nav && typeof nav.removePane === "function") nav.removePane(this.paneID);
      } catch (e) {}
    }
    this.paneID = null;
    unregisterReaderListener("createViewContextMenu", this.menuHandler);
    this.menuHandler = null;
    unregisterReaderListener("createAnnotationContextMenu", this.annotationMenuHandler);
    this.annotationMenuHandler = null;
    this.pendingQuotes.clear();
    this.pendingPapers.clear();
    this.prefPaneID = null;
    if (Zotero.Scholium === this.settingsApi) delete Zotero.Scholium;   // a newer copy's stays
    this.settingsApi = null;
    for (const body of [...this.panes.keys()]) this.dropPane(body);
    this.notes.clear();
    this.runs.clear();
    this.active.clear();
  },
});
