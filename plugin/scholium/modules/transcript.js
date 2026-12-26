// ScholiumRunner, continued: the transcript, its runs and the state line

Object.assign(ScholiumRunner, {
  // a run's transcript as it goes on, on the tab of its kind
  showLive(pane, run, checkedHash = null) {
    const view = this.viewOf(pane, run.kind);
    const before = this.unsentKey(pane);
    const key = run.key, conv = run.conv || null;
    if (view.shownKey !== key || view.shownConv !== conv) view.foldOpen = new Map();   // the steps opened are of the conversation shown
    if (view.shownPath !== run.path) this.keepPlace(view);
    Object.assign(view, { shownKey: key, shownConv: conv, shownAgent: run.agent || this.agent(), shownPath: run.path, live: true,
                          history: false, past: null, draft: null });
    try {
      this.renderTranscript(view, run.entries, true);
      if (run.draft) this.paintDraft(run);
    } catch (e) {}
    // the sentences the answers cite, read now: drawn again with their chips
    const had = this.citations.get(key);
    this.loadCitations(key, run.libraryID, checkedHash ? run.source.path : null, checkedHash).then(() => {
      if (this.citations.get(key) === had || !view.live || this.runOfView(view) !== run) return;
      view.draft = null;   // the redraw detaches the draft's node
      this.renderTranscript(view, run.entries, true);
      if (run.draft) this.paintDraft(run);
    }).catch(e => this.log("citations failed: " + e));
    this.swapUnsent(pane, before);
    if (view !== pane) this.paintPane(pane);
  },

  // the sections that show a run's transcript, once the new conversation it started has its log; the words typed
  // there meanwhile go on with it
  livePanes(run) {
    const key = run.key, id = run.conv;
    for (const pane of this.panes.values()) {
      const view = this.viewOf(pane, run.kind);
      if (!view.live || view.shownKey !== key || (view.shownConv && view.shownConv !== id)) continue;
      const before = this.unsentKey(pane, view);
      view.shownConv = id;
      view.shownPath = this.convPath(key, id);
      if (view.entries) view.drawn = view.shownPath;   // its list shows this conversation already: drawn again it stays where it is read
      if (view === pane && pane.othersFor === null) pane.othersFor = view.shownPath;   // its other papers stay its own
      const text = this.unsent.get(before);
      if (text) { this.forgetUnsent(before); this.unsent.set(this.unsentKey(pane, view), text); this.draftsLater(); }
    }
  },

  // The display limit can cut through an answer. Carry just its citation context across the cut,
  // including a previous cut, without changing the log or an entry shared with another view.
  trimEntries(entries) {
    const count = entries.length - this.MAX_ENTRIES;
    if (count <= 0) return;
    let { pdfHash, multi } = entries[0].clipped || {};
    for (let i = 0; i < count; i++) {
      const e = entries[i];
      if (e.kind === "run" && !e.compact) pdfHash = e.pdfHash || (e.continues ? pdfHash : undefined);
      if (e.kind === "prompt" && e.multi !== undefined) multi = e.multi;
    }
    entries.splice(0, count);
    if (entries.length && (pdfHash || multi)) entries[0] = { ...entries[0], clipped: { pdfHash, multi } };
  },

  // a transcript as runs: what each run of the agent showed, from its start line (or, in an earlier version's log, from
  // the user's words) on. The steps are the tool calls, their results and the agent's words between them; the answer is
  // what it wrote after its last step; the rest are the run's other lines (a failure, a notice): its lead before its
  // first step or answer, the others after. turn: the words the run answers, its own or, for a run that goes on with the
  // turn before (a second try, a continuation), those of the run before, which is then continued
  runsOf(entries) {
    const runs = [], clipped = entries[0]?.clipped;
    let run = null, previous = null, bare = false, multi = !!clipped?.multi;   // bare: the run has nothing yet but its start line
    const open = (at, continues = false, pdfHash = null) => {
      // a compaction is no turn: the run that goes on goes on with the last turn's run
      if (run && !run.compact) previous = run;
      const before = continues ? previous : null;
      if (before) {
        before.continued = true;
        // a try whose connection failed says nothing any more once the next one began, nor what it had begun to answer
        if (before.lead.concat(before.other).some(e => e.retry)) {
          for (const list of [before.lead, before.other]) list.splice(0, list.length, ...list.filter(e => !e.retry && !(e.kind === "final" && e.error)));
          before.answer = [];
          before.failedTry = true;
        }
      }
      run = { start: at, end: 0, prompt: null, turn: before ? before.turn : null, lead: [], steps: [], answer: [], other: [], model: "", home: "", multi };
      run.pdfHash = pdfHash || (before ? before.pdfHash : continues ? clipped?.pdfHash : undefined);
      runs.push(run);
    };
    for (const e of entries) {
      if (e.kind === "run") {
        // a compaction tried again stands for the try whose connection failed
        if (e.compact && run && run.compact && run.lead.concat(run.other).some(x => x.retry)) runs.pop();
        open(e.at, !!e.continues, e.pdfHash); run.compact = !!e.compact; run.home = e.home || ""; bare = true; continue;
      }
      // words steered into the turn under way start a segment that goes on with the turn
      if (e.kind === "prompt" && e.steer && run) {
        const home = run.home;
        open(0, true);
        Object.assign(run, { prompt: e, last: e, home });
        // Retry and handover use the latest wishes. Keep the original prompt unchanged for every redraw.
        if (run.turn?.annotate) run.turn = { ...run.turn, extra: [run.turn.extra, e.text].filter(Boolean).join("\n\n") };
        bare = false;
        continue;
      }
      if (!run || (e.kind === "prompt" && !bare)) open(0, false, !run && clipped?.pdfHash);
      bare = false;
      run.last = e;
      // a run's end line gives how long it ran, for a run whose log has no time line after it (an interrupted one)
      if (e.kind === "final" && e.duration >= 0 && run.start > 0 && !run.end) run.end = run.start + e.duration;
      // Claude Code writes a failure as its last message, too: it is shown once, as the failure
      if (e.kind === "final" && e.error && e.said) run.answer = run.answer.filter(a => String(a.text).trim() !== e.said);
      if (e.kind === "prompt") {
        run.prompt = run.turn = e;
        if (e.multi !== undefined) run.multi = multi = e.multi;
      }
      else if (e.kind === "tool" || e.kind === "result") { run.steps.push(...run.answer, e); run.answer = []; }
      else if (e.kind === "text") run.answer.push(e);
      else if (e.kind === "info" && e.model) run.model = e.text;
      else if (e.kind === "time") { if (e.waited) run.stopped = e.at; else run.end = e.at; }   // a stopped wait is no work of the run
      else if (e.kind === "compacting" || e.kind === "compacted" || e.kind === "compactFailed") run.other.push(e);
      else (run.steps.length || run.answer.length ? run.other : run.lead).push(e);
    }
    return runs;
  },

  // one run: the user's words; the lines before its steps; a line for its steps (what it does now while it runs, else how
  // long it worked; a click opens the steps); the answer; its other lines; then the model and the time with a copy button
  renderRun(view, run, index, live) {
    const node = this.withCites(view.shownKey, () => this.drawRun(view, run, index, live), this.shownFolder(view), run.multi, run.pdfHash);
    if (run.failedTry && !node.children.length) node.hidden = true;   // nothing is left of it, not its room either
    return node;
  },

  // the folder the shown conversation's agent runs in, which a relative image path in its answers starts from
  shownFolder(view) {
    return view.shownKey && view.shownConv ? this.workDir(view.shownKey, view.shownConv) : null;
  },

  drawRun(view, run, index, live) {
    if (run.compact) return this.compactNode(view, run, live, index);
    if (view.kind === "annotate" && run.turn && run.turn.annotate) return this.renderAnnotationRun(view, run, index, live);
    const doc = view.doc;
    const node = doc.createElement("div");
    node.className = "scholium-run";
    if (run.prompt) {
      const said = this.entryNode(doc, run.prompt);
      // the user's own words can be edited and asked again
      const editable = this.promptEditable(view, run);
      if (editable) {
        said.className += " editable";
        said.promptDrawn = run.prompt;   // found again by an edit that was not sent (editBack)
        said.append(this.iconButton(doc, "edit", this.text("editPrompt"), () => this.startEdit(view, run, said), "quiet edit-prompt"));
      }
      // the question being edited: its box stays, and stands for the words drawn now
      const e = view.editing;
      if (editable && e && this.isEditing(view, e, run.prompt)) { e.said = said; e.drawn = true; node.append(e.box); }
      else {
        node.append(said);
        // the section was drawn anew, or shows the conversation again: a question being edited there is still
        const kept = editable && !e && this.keptEdit(view, run.prompt);
        if (kept) this.startEdit(view, run, said, kept);
      }
    }
    // the question that replaced the ones after it a moment ago: Undo under it
    if (this.replaced.size && this.undoAt(view) === index) node.append(this.undoNode(view));
    // the last run of a view that failed, before its answer or within it, carries a retry on its failure line; on the
    // annotation tab, a run of words to the session. A queued message that failed has its Retry on its row
    const failedLast = !live && index === (view.runCount || 0) - 1 && !!view.pane && (view.kind === "chat" || !!run.turn)
      && !this.viewBusy(view)
      && !this.queue.some(j => j.failed && this.keyOf(j.att) === view.shownKey && (j.kind || "chat") === view.kind && (j.conv || null) === (view.shownConv || null));
    let retryable = failedLast ? [...run.lead, ...run.other].filter(e => e.kind === "final" && e.error).pop() : null;
    const line = e => {
      const n = this.entryNode(doc, e);
      if (e === retryable) {
        const again = () => this.retryFromView(view).catch(err => this.log("retry failed: " + err));
        if (e.skill) n.append(this.paneButton(doc, this.text("installSkill"), () => { this.installAndRetry(view, e.skill, again).catch(err => this.log("install failed: " + err)); }, "small"));
        n.append(this.iconButton(doc, "retry", this.text("retry"), again));
      }
      return n;
    };
    // a run stopped before any step: its stop after how long it worked
    const stopped = e => e.kind === "final" && e.cancelled;
    for (const e of run.lead) if (!stopped(e) && !(e.retry && !this.triesAgain(view, index))) node.append(line(e));
    if (run.steps.length || live) node.append(this.foldNode(view, run, index, live));
    else if (run.failedTry) {}   // how long a failed try took says nothing
    else if (run.start > 0 && run.end >= run.start) node.append(this.workedNode(view, run));
    for (const e of run.lead) if (stopped(e)) node.append(line(e));
    if (run.answerNodes) node.append(...run.answerNodes);
    else for (const e of run.answer) node.append(this.entryNode(doc, e));
    for (const e of run.other) {
      // the agent's own compaction in this run: a line with the sizes; its start has none
      if (e.kind === "compacted") {
        node.append(this.compactedLine(doc, e));
        continue;
      }
      if (e.kind === "compacting" || (e.retry && !this.triesAgain(view, index))) continue;
      node.append(line(e));
    }
    if (!live && run.answer.length) node.append(this.metaNode(doc, run, view, retryable ? -1 : index));
    return node;
  },

  // whether another try of the run at index, a view's last one, is waited for (not any more once Zotero was closed
  // meanwhile, nor under a run that others followed)
  triesAgain(view, index) {
    return index === (view.runCount || 0) - 1 && (this.queue.some(j => j.retried && this.keyOf(j.att) === view.shownKey && (j.kind || "chat") === view.kind && (j.conv || null) === (view.shownConv || null))
      || [...this.runs.values()].some(r => r.key === view.shownKey && r.kind === view.kind && (r.conv || null) === (view.shownConv || null)));
  },

  // the agent's own compaction within a run: a line with the sizes
  compactedLine(doc, e) {
    const n = doc.createElement("div");
    n.className = "scholium-compact";
    n.textContent = this.text("compactedAuto") + this.compactSizes(e);
    return n;
  },

  // a compaction: one line, while it runs (its words swept, with the time) and then how it ended
  compactNode(view, run, live, index = (view.runCount || 0) - 1) {
    const doc = view.doc;
    const node = doc.createElement("div");
    node.className = "scholium-compact" + (live ? " live" : "");
    if (live) {
      const now = doc.createElement("span");
      now.append(doc.createTextNode("◌ "), this.workingNode(view, (this.runOfView(view) || {}).updating ? "updatingAgent" : "compactingFor"));
      node.append(now);
      return node;
    }
    const lines = run.lead.concat(run.other);
    const done = lines.filter(e => e.kind === "compacted").pop(), again = this.triesAgain(view, index) && lines.find(e => e.retry);
    node.textContent = done ? this.text("compactedLine") + this.compactSizes(done) : again ? again.text : this.text("compactStopped");
    const failure = lines.find(e => (e.kind === "final" && e.error) || e.kind === "compactFailed");
    if (!live && !done && failure) node.title = failure.text || "";
    return node;
  },

  compactSizes(e) { return e.pre > 0 && e.post > 0 ? ` · ${this.kTokens(e.pre)} → ${this.kTokens(e.post)}` : ""; },

  // an annotation in the annotation tab: the wishes; while it runs what it does now (its raw steps on a click); then
  // its steps folded with the closing words among them, and a card of the numbers or of the failure. The
  // lines after the card's in the log follow the card. A try that the annotation went on from, or waits to go on from (a
  // second try, a continuation after a pause), shows its failure as a line: the card is the annotation's end
  renderAnnotationRun(view, run, index, live) {
    const doc = view.doc;
    const node = doc.createElement("div");
    node.className = "scholium-run";
    if (run.prompt) node.append(this.entryNode(doc, run.prompt));
    const lines = run.lead.concat(run.other);
    const counts = lines.find(e => e.kind === "counts");
    const goesOn = run.continued || (index === (view.runCount || 0) - 1
      && this.queue.some(j => this.keyOf(j.att) === view.shownKey && j.conv === view.shownConv && this.started(j)));
    const failure = live || goesOn ? null : lines.filter(e => e.kind === "final" && e.error).pop();
    const card = counts || failure;
    const lead = card && run.lead.includes(card) ? run.lead.slice(0, run.lead.indexOf(card)) : run.lead;
    for (const e of lead) node.append(this.entryNode(doc, e));
    const steps = run.steps.concat(run.answer);
    if (steps.length || live) node.append(this.foldNode(view, Object.assign({}, run, { steps, answer: [] }), index, live));
    if (counts) node.append(this.countsNode(doc, counts));
    else if (failure) node.append(this.failedCard(view, run, failure, index));
    for (const e of lines.slice(lead.length)) {
      if (e === card || e.kind === "compacting") continue;
      node.append(e.kind === "compacted" ? this.compactedLine(doc, e) : this.entryNode(doc, e));
    }
    return node;
  },

  // the card of a finished annotation: its warnings left, the numbers counted in Zotero, and its turns, tokens and end
  countsNode(doc, e) {
    const node = doc.createElement("div");
    node.className = "scholium-card";
    const title = doc.createElement("div");
    title.className = "scholium-card-title";
    // a run that left the paper none of the tool's annotations and notes says so, with what it said was left
    const none = !(e.highlights || e.margin || e.notes || e.readingNotes || e.areas);
    if (none) node.className += " none";
    // a scanned PDF's: its message, without a row of zeros
    title.textContent = e.scanned ? this.text("annotNoneScan", e.warnings)
      : none ? (e.warnings ? this.text("annotNoneWarn", e.warnings) : this.text("annotNone"))
      : e.warnings === "" ? this.text("annotDoneClean") : this.text("annotDone");
    // what is left, on a line of its own, its sentences as the chips of their pages
    let left = null;
    if (!none && !e.scanned && e.warnings) {
      left = doc.createElement("div");
      left.className = "scholium-card-left";
      const lead = this.text("annotDoneWarn", "").slice(this.text("annotDone").length).replace(/^[\s,，、]+/, "");
      this.inlineMarkdown(doc, left, lead.charAt(0).toUpperCase() + lead.slice(1) + this.sentenceRefs(e.warnings));
    }
    const nums = doc.createElement("div");
    nums.className = "scholium-card-nums";
    // framed figures and tables have a cell only when the run left some
    for (const [n, label] of [[e.highlights, "numHighlights"], [e.margin, "numMargin"], [e.notes, "numNotes"], [e.readingNotes, "numReading"]]
                             .concat(e.areas > 0 ? [[e.areas, "numAreas"]] : [])) {
      const cell = doc.createElement("div");
      const b = doc.createElement("b");
      b.textContent = String(n || 0);
      const s = doc.createElement("span");
      s.textContent = this.text(label, n || 0, e.core);
      cell.append(b, s);
      nums.append(cell);
    }
    const usage = doc.createElement("div");
    usage.className = "scholium-card-usage";
    usage.textContent = [e.turns > 0 ? this.text("turns", e.turns) : "", e.tokens > 0 ? this.text("tokens", this.kTokens(e.tokens)) : "",
                         e.at ? this.clock(e.at) : ""].filter(Boolean).join(" · ");
    node.append(...(e.scanned ? [title, usage] : [title, nums, left, usage].filter(Boolean)));
    return node;
  },

  // sentences that the agent named by their numbers (第 51、59 句, sentences 51 and 59), which say nothing to the user, as
  // citations, one after the other without commas, as those of one page are one chip then; one the paper does not have
  // leaves the words as they are
  sentenceRefs(text) {
    const map = this.cites && this.cites.map;
    const refs = (all, list) => {
      const ids = list.match(/\d+/g).map(Number), range = ids.length === 2 && /[–~至到-]|\bto\b/i.test(list);
      return map && ids.every(n => map.has(n)) ? ids.map(n => `[#${n}]`).join(range ? "–" : "") : all;
    };
    return String(text).replace(/第\s*(\d{1,6}(?:\s*[、,，和及与–~至到-]\s*\d{1,6})*)\s*句/g, refs)
      .replace(/\bsentences?\s+(#?\d{1,6}(?:\s*(?:,\s*and|,|and|&|–|-|to)\s*#?\d{1,6})*)/gi, refs)
      .replace(/(\[#\d{1,6}\])\s*(?:[、,，]|和|及|与|,?\s*and)\s*(?=\[#\d{1,6}\])/g, "$1");
  },

  // the card of a failed annotation: the reason, and on the view's last run while the paper does not annotate, Retry,
  // which annotates again with the same wishes
  failedCard(view, run, failure, index) {
    const doc = view.doc;
    const node = doc.createElement("div");
    node.className = "scholium-card failed";
    const text = doc.createElement("div");
    text.textContent = failure.cancelled ? this.text("cancelledTitle") : failure.text;
    node.append(text);
    const extra = (run.turn && run.turn.extra) || "";
    if (view.pane && index === (view.runCount || 0) - 1 && !this.busy(view.shownKey, "annotate")) {
      const again = () => { this.annotateFromPane(view.pane, { extra }); };
      if (failure.skill) node.append(this.paneButton(doc, this.text("installSkill"), () => { this.installAndRetry(view, failure.skill, again).catch(e => this.log("install failed: " + e)); }, "small"));
      node.append(this.iconButton(doc, "retry", this.text("retry"), again));
    }
    return node;
  },

  // the steps folded into one line, as in Codex; the reader's opening or closing wins. It is kept by the run's start,
  // which stays when the transcript's first lines go (an earlier version's run, without one, by its place). An
  // annotation going on offers its raw steps as details
  foldNode(view, run, index, live) {
    const doc = view.doc;
    const key = run.start || index;
    const open = view.foldOpen.get(key) === true;
    const node = doc.createElement("div");
    node.className = "scholium-fold";
    const head = doc.createElement("button");
    head.className = "scholium-fold-head" + (live ? " live" : "");
    if (live && view.kind === "annotate") {
      const more = doc.createElement("span");
      more.className = "scholium-fold-more";
      more.textContent = " " + this.text("details") + (open ? " ⌄" : " ›");
      head.append(this.workingNode(view, this.liveKey(run, view)), more);
    } else if (live) {
      head.append(this.workingNode(view, this.liveKey(run, view)));
      if (open) head.append(doc.createTextNode(" ⌄"));
    } else {
      head.textContent = this.workedText(run) + (open ? " ⌄" : " ›");
    }
    head.addEventListener("click", () => {
      // Older rows may have scrolled out of the transcript since this button was drawn.
      const rows = view.list.children;
      const at = rows[index]?.contains(node) ? index : [...rows].findIndex(row => row.contains(node));
      if (at >= 0) { view.foldOpen.set(key, !open); this.refreshRun(view, at); }
    });
    node.append(head);
    if (open) {
      const body = doc.createElement("div");
      body.className = "scholium-fold-body";
      for (const e of run.steps) body.append(this.entryNode(doc, e));
      node.append(body);
    }
    return node;
  },

  // a finished run without steps: how long it worked, with nothing to open
  workedNode(view, run) {
    const node = view.doc.createElement("div");
    node.className = "scholium-fold";
    const head = view.doc.createElement("div");
    head.className = "scholium-fold-head plain";
    head.textContent = this.workedText(run);
    node.append(head);
    return node;
  },

  // the live line's words: Working for 12s (or Compacting context for 12s), swept by a light; tick writes the time again
  // without drawing the run
  workingNode(view, key = "workingFor") {
    const span = view.doc.createElement("span");
    span.className = "scholium-working";
    // every redraw of the line starts the sweep at the same phase
    span.style.animationDelay = -(Date.now() % 2000) + "ms";
    const run = this.runOfView(view);
    span.textContent = this.text(key, this.durationWords(this.elapsed(run)), run && run.shown, run && run.agent);
    view.liveTime = { node: span, key };
    return span;
  },

  // the words of a run under way: the PDF read before the agent starts (preRun), a compaction, or the agent's work, with
  // the annotations shown so far (showParts)
  liveKey(run, view) {
    const going = this.runOfView(view);
    return going && going.updating ? "updatingAgent" : going && going.preRun ? "preRun" : this.compactingNow(run) ? "compactingFor" : going && going.shown ? "workingShown" : "workingFor";
  },

  // whether the agent compacts its context now, in a run under way: its last compaction line is the start of one
  compactingNow(run) {
    const last = (run.other || []).filter(e => e.kind === "compacting" || e.kind === "compacted" || e.kind === "compactFailed").pop();
    return !!last && last.kind === "compacting";
  },

  workedText(run) {
    return run.start > 0 && run.end >= run.start ? this.text("worked", this.durationWords(run.end - run.start)) : this.text("workedPlain");
  },

  // 6 分 17 秒 / 6m 17s
  durationWords(ms) {
    const all = Math.max(0, Math.round(ms / 1000));
    const h = Math.floor(all / 3600), m = Math.floor((all % 3600) / 60), s = all % 60;
    return this.text("durationWords", h, m, s);
  },

  // Opus 5.5 for claude-opus-5-5: the label the agent gave the model, else the name made readable
  modelLabel(id) {
    const name = String(id).replace(/^.* · /, "");
    for (const list of Object.values(this.models)) {
      const m = list.find(o => o.value === name);
      if (m) return m.label;
    }
    return this.claudeName(name) || name;
  },

  // "Claude Code · Opus 5.5" for the start of a run "Claude Code · claude-opus-5-5": the agent and the model's label, with
  // the name of the configuration it ran with (home: its folder) between them
  answeredBy(info, home = "") {
    const s = String(info), at = s.indexOf(" · ");
    if (at <= 0) return this.modelLabel(s);
    const agent = this.AGENTS.find(a => this.agentName(a) === s.slice(0, at));
    return `${agent ? this.agentWith(agent, home) : s.slice(0, at)} · ${this.modelLabel(s)}`;
  },

  // whether a run's question can be asked again as it is: the last one of a chat, not an annotation's
  canAnswerAgain(view, run, index) {
    const p = run.turn;
    return view.kind === "chat" && !!view.pane && !!view.shownKey && !!view.shownConv && index >= 0 && index === (view.runCount || 0) - 1
      && !!p && !p.annotate && !p.steer && typeof p.turn === "number";
  },

  // under a finished run's answer: who gave it (the agent and the model) and when it ended, and buttons: the last question
  // of a chat asked again, of the agent and the model chosen now (as an edit of it, with Undo), the answer as a note of the
  // paper, and a copy of it
  metaNode(doc, run, view, index) {
    const node = doc.createElement("div");
    node.className = "scholium-meta";
    const left = doc.createElement("span");
    const at = run.end || run.stopped;
    left.textContent = [run.model ? this.answeredBy(run.model, run.home) : "", at ? this.clock(at) : ""].filter(Boolean).join(" · ");
    const tools = doc.createElement("span");
    tools.className = "scholium-meta-tools";
    if (this.canAnswerAgain(view, run, index)) {
      tools.append(this.iconButton(doc, "retry", this.text("answerAgain"), () => {
        this.answerAgain(view, run.turn).catch(e => this.log("not asked again: " + e));
      }, "quiet again"));
    }
    if (view.pane && view.shownPath) {
      tools.append(this.iconButton(doc, "note", this.text("saveAnswer"), () => {
        this.saveAsNote(view.pane, run).catch(e => this.log("note failed: " + e));
      }));
    }
    tools.append(this.copyButton(doc, this.citedText(run.answer.map(e => e.text).join("\n\n"))));
    node.append(left, tools);
    return node;
  },

  HISTORY_SLICE_MS: 16,

  // Typeset the answers of a long chat off screen. Leave the current chat and its editor alone until
  // the new one is ready, and stop if the reader switches papers or starts another run meanwhile.
  async prepareHistory(pane, key, log, seq) {
    const runs = this.runsOf(log.entries), cites = this.citations.get(key), folder = this.workDir(key, log.id);
    let since = Date.now();
    for (const run of runs) {
      if (!run.answer.length) continue;
      run.answerNodes = this.withCites(key, () => run.answer.map(e => this.entryNode(pane.doc, e)), folder, run.multi, run.pdfHash);
      if (Date.now() - since >= this.HISTORY_SLICE_MS && run !== runs[runs.length - 1]) {
        await Zotero.Promise.delay(0);
        if (this.panes.get(pane.body) !== pane || pane.showing !== seq || this.citations.get(key) !== cites
            || this.runOfConv(key, "chat", log.id)) return null;
        since = Date.now();
      }
    }
    return { entries: log.entries, cites, runs };
  },

  // A normal follow-up adds just its start line. The log may have been parsed again since the last
  // answer, so compare its display entries, including the prompt, PDF and tool steps, before reusing rows.
  appendingTurn(view, entries) {
    const before = view.entries, next = entries[entries.length - 1];
    return view.kind === "chat" && !view.editing && !this.edits.size && !this.replaced.size
      && before && entries.length === before.length + 1 && next.kind === "run" && !next.continues && !next.compact
      && before.every((e, i) => e === entries[i] || JSON.stringify(e) === JSON.stringify(entries[i]));
  },

  // a view's whole transcript; the last run is live while the paper's run goes on
  renderTranscript(view, entries, live, prepared = null) {
    const cites = this.citations.get(view.shownKey);
    const runs = prepared && prepared.entries === entries && prepared.cites === cites ? prepared.runs : this.runsOf(entries);
    const stays = !!view.shownPath && view.drawn === view.shownPath;
    const extend = live && stays && view.drawnCites === cites && view.runCount > 1 && runs.length === view.runCount + 1
      && view.list.children.length === view.runCount && this.appendingTurn(view, entries);
    const up = stays && !this.atEnd(view.list) ? view.list.scrollTop : undefined;
    view.drawn = view.shownPath;
    view.drawnCites = cites;
    view.entries = entries;
    view.runCount = runs.length;   // before the runs are drawn: the last one carries the retry
    if (extend) {
      // Only the previous last row loses its Retry or Answer again button.
      const i = runs.length - 2;
      view.list.lastChild.replaceWith(this.renderRun(view, runs[i], i, false));
      view.list.append(this.renderRun(view, runs[i + 1], i + 1, true));
    } else this.redraw(view, null, () => view.list.replaceChildren(...runs.map((r, i) => this.renderRun(view, r, i, live && i === runs.length - 1))));
    // an edited question that waits for its run: Undo after the conversation
    if (this.replaced.size && this.undoAt(view) === runs.length) view.list.append(this.undoNode(view));
    view.head = this.headOf(runs);
    // the list goes to its end, unless a box being edited kept its place in it, or the reader is further up: drawn again it
    // stays there, and a conversation left there comes back there (places). The user's own message goes to the end
    if (!(view.editing && view.editing.drawn)) {
      if (view.toEnd) this.places.delete(this.placeKey(view));
      if (up !== undefined && !view.toEnd) view.list.scrollTop = up;
      else if (stays && view.list.clientHeight > 0) this.toListEnd(view);   // read at its end
      else this.toPlace(view);
    }
    view.toEnd = false;
  },

  // whether a list shows its end; a hidden one has no height to tell
  atEnd(list) {
    try { return !(list.clientHeight > 0) || list.scrollHeight - list.scrollTop - list.clientHeight < 40; } catch (e) { return true; }
  },

  // the places of a conversation in the library's section and in a reader's are two; which one a section is, is known while
  // it is in the window (sideOf), not once Zotero took it out
  placeKey(view) { return (this.sideOf(view) || "library") + ":" + view.shownPath; },

  sideOf(view) {
    try {
      if (view.list.isConnected) view.side = view.list.closest("#zotero-context-pane") ? "reader" : "library";
    } catch (e) {}
    return view.side;
  },

  // where a list is read: the run at its top and how far into it, which holds when the runs get another height (a wider
  // section, steps closed again); null at its end. undefined for a hidden list, which has no place
  placeOf(list) {
    if (!(list.clientHeight > 0)) return undefined;
    if (this.atEnd(list)) return null;
    const place = { top: list.scrollTop };
    try {
      const edge = list.getBoundingClientRect().top, rows = list.children;
      // The rows form a column. Skip hidden failed tries, whose rectangles have no place in that order.
      let run, r;
      for (let lo = 0, hi = rows.length; lo < hi;) {
        const mid = Math.floor((lo + hi) / 2);
        let i = mid;
        while (i < hi && rows[i].hidden) i++;
        if (i === hi) { hi = mid; continue; }
        const rect = rows[i].getBoundingClientRect();
        if (rect.bottom > edge + 1) { run = i; r = rect; hi = mid; }
        else lo = i + 1;
      }
      if (r && r.height > 0) Object.assign(place, { run, into: (edge - r.top) / r.height });
    } catch (e) {}
    return place;
  },

  // a list at its end, which it is to stay at while its size changes (followPlace)
  toListEnd(view) {
    view.list.scrollTop = view.list.scrollHeight;
    view.place = { path: view.shownPath, place: null };
  },

  // a list's place as the user scrolls: a section Zotero takes out of the window has none to ask for any more (dropPane). A
  // list at its end stays there when it gets another size: Zotero 7 draws a reader's first section before it has its height
  followPlace(view) {
    const win = view.doc && view.doc.defaultView;
    if (win && win.ResizeObserver) {
      try {
        const o = new win.ResizeObserver(() => {
          const at = view.place;
          if (at && at.path === view.shownPath && at.place === null && view.list.clientHeight > 0 && !this.atEnd(view.list)) view.list.scrollTop = view.list.scrollHeight;
        });
        o.observe(view.list);
        view.unfollow = () => o.disconnect();
      } catch (e) { this.log("list not followed: " + e); }
    }
    view.list.addEventListener("scroll", () => {
      const place = this.placeOf(view.list);
      if (place === undefined) return;
      this.sideOf(view);
      view.place = { path: view.shownPath, place };
    }, { passive: true });
  },

  // where a view's conversation is read, kept as the view goes on to another one or out of sight; none at its end
  keepPlace(view) {
    if (!view || !view.shownPath) return;
    let place = this.placeOf(view.list);
    if (place === undefined) place = view.place && view.place.path === view.shownPath && !view.scrollPending ? view.place.place : undefined;
    if (place === undefined) return;
    const key = this.placeKey(view);
    this.places.delete(key);
    if (place) this.places.set(key, place);
    if (this.places.size > 50) this.places.delete(this.places.keys().next().value);   // the oldest
  },

  // the list at the place kept, once, else at its end; when it is hidden, as it is shown again (setTab)
  toPlace(view) {
    const list = view.list;
    view.scrollPending = !list.clientHeight;
    if (view.scrollPending) return;
    const key = this.placeKey(view), place = this.places.get(key);
    this.places.delete(key);
    if (!place) { this.toListEnd(view); return; }
    list.scrollTop = place.top;
    const run = Number.isInteger(place.run) ? list.children[place.run] : null;
    if (!run) return;
    const r = run.getBoundingClientRect();
    if (r.height > 0) list.scrollTop += r.top - list.getBoundingClientRect().top + place.into * r.height;
  },

  // what tells the first run drawn: the last line of the transcript's first run while another run follows it (until
  // then the first run is the one that grows); it changes when the transcript's first run goes
  headOf(runs) { return runs.length > 1 ? runs[0].last : null; },

  // whether a view shows a run going on: the run of the conversation it shows
  showsRun(view) { return !!this.runOfView(view); },

  // one run drawn again, when its steps are opened or closed or it ended; live while it is the view's running run
  refreshRun(view, index) {
    const runs = this.runsOf(view.entries);
    if (!runs[index]) return;
    const old = view.list.children[index];
    this.redraw(view, old, () => {
      const node = this.renderRun(view, runs[index], index, this.showsRun(view) && index === runs.length - 1);
      old.replaceWith(node);
      if (view.draft && index === runs.length - 1) node.append(view.draft.node);   // the message being written stays last
    });
  },

  // the views of a paper's tab (a run, or { key, kind } of a job) draw their last run again once the agent no longer
  // works on it (a pause, the wait for a second try, an end before the run had its log), or when an annotation reaches a
  // step
  settleRun(of) {
    if (!of) return;
    for (const pane of this.panes.values()) {
      const view = this.viewOf(pane, of.kind || "chat");
      if (view.shownKey === of.key) this.refreshRun(view, view.runCount - 1);
    }
  },

  // the views that show a run's conversation, live: whether this view does
  showingRun(view, run) {
    return !!view.live && view.shownKey === run.key && (view.kind || "chat") === run.kind && (view.shownConv || null) === (run.conv || null);
  },

  // Keep the middle rows when a long chat rolls past the display limit. A continuation or a comparison
  // may inherit its question or PDF from the part that just went away. Redraw those if their context changed.
  trimRows(view, before, runs) {
    const lost = before.length - runs.length;
    if (lost < 0 || before.length !== view.runCount || this.headOf(before) !== view.head
        || view.list.children.length !== view.runCount || view.editing || this.replaced.size) return false;
    for (let i = 1; i < runs.length - 1; i++) {
      const a = before[i + lost], b = runs[i];
      if ((lost && !b.start) || a.last !== b.last || a.turn !== b.turn || a.multi !== b.multi || a.pdfHash !== b.pdfHash) return false;
    }
    for (let i = 0; i < lost; i++) view.list.children[0].remove();
    view.runCount = runs.length;
    view.head = this.headOf(runs);
    return true;
  },

  // entries of a run's transcript: the views that show it draw its last run again, or all of it once another run begins
  appendEntries(run, entries) {
    const added = this.addEntries(run.entries, entries);
    if (!added.length) return;
    const before = run.entries.length > this.MAX_ENTRIES ? this.runsOf(run.entries) : null;
    if (before) this.trimEntries(run.entries);
    for (const pane of this.panes.values()) {
      const view = this.viewOf(pane, run.kind);
      if (!this.showingRun(view, run)) continue;
      try {
        const list = view.list;
        const atBottom = view.toEnd || list.scrollHeight - list.scrollTop - list.clientHeight < 40;
        view.toEnd = false;
        const runs = this.runsOf(run.entries), live = this.alive(run);
        const kept = before ? this.trimRows(view, before, runs) : runs.length === view.runCount && this.headOf(runs) === view.head;
        if (!kept) this.renderTranscript(view, run.entries, live);
        else {
          const replace = i => {
            const old = list.children[i];
            this.redraw(view, old, () => old.replaceWith(this.renderRun(view, runs[i], i, live && i === runs.length - 1)));
          };
          if (before && runs.length > 1) replace(0);   // part of the first row may have gone, even if its last line stays
          replace(runs.length - 1);
        }
        if (view.draft) list.lastChild.append(view.draft.node);   // the draft stays last
        if (atBottom) list.scrollTop = list.scrollHeight;
      } catch (e) {}
    }
  },

  // a piece of the message a run's agent is writing: block names the message part it belongs to; the panes show it a
  // moment later, together with the pieces that follow
  growDraft(run, piece, block) {
    if (!piece) return;
    if (!run.draft) run.draft = { text: "", block };
    else if (run.draft.block !== block) run.draft.text += "\n\n";
    run.draft.text += piece;
    run.draft.block = block;
    if (!run.draftTimer) run.draftTimer = setTimeout(() => { run.draftTimer = null; this.paintDraft(run); }, this.DRAFT_MS);
  },

  // what a run showed of a message it ended before finishing (cancelled, failed), as the plugin's line for the log; null
  // when no message was being written. The draft goes.
  unfinished(run) {
    const text = run.draft ? run.draft.text.trim() : "";
    this.dropDraft(run);
    return text ? { type: "scholium", subtype: "unfinished", text } : null;
  },

  dropDraft(run) {
    if (!run.draft) return;
    run.draft = null;
    clearTimeout(run.draftTimer);
    run.draftTimer = null;
    this.paintDraft(run);
  },

  // a run's draft at the end of each view that shows its conversation, set as Markdown
  paintDraft(run) {
    for (const pane of this.panes.values()) {
      try {
        const view = this.viewOf(pane, run.kind);
        if (!this.showingRun(view, run)) continue;
        if (!run.draft) {
          if (view.draft) view.draft.node.remove();
          view.draft = null;
          continue;
        }
        const list = view.list;
        const atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
        if (!view.draft) {
          const node = this.entryNode(pane.doc, { kind: "text", text: "", draft: true });
          list.lastChild.append(node);   // in the last run
          view.draft = { node, content: node.children[0] };
        }
        // text selected in the draft stays selected: the draft is set again once the selection is gone
        const win = pane.doc.defaultView;
        const sel = win && typeof win.getSelection === "function" ? win.getSelection() : null;
        if (sel && !sel.isCollapsed && sel.containsNode(view.draft.node, true)) continue;
        const multi = !!(run.source && run.source.paperFiles && run.source.paperFiles.length);
        view.draft.content.replaceChildren(...this.withCites(view.shownKey, () => this.renderMarkdown(pane.doc, run.draft.text), this.shownFolder(view), multi, run.source?.pdfHash));
        if (atBottom) list.scrollTop = list.scrollHeight;
      } catch (e) {}
    }
  },

  // a run's transcript in the panes of its paper: an annotation's on its tab, a chat's where its conversation is the one shown
  startPanes(run, checkedHash = null) {
    const shows = pane => (pane.shownKey ? pane.shownKey === run.key && (pane.shownConv || null) === (run.conv || null) : this.chosenNow(run.key, run));
    for (const pane of this.panes.values()) if (pane.keys.includes(run.key) && (run.kind === "annotate" || shows(pane))) {
      // the section its words were sent from goes to the end; a run that waited or starts by itself takes no reader away
      const view = this.viewOf(pane, run.kind);
      view.toEnd = !!run.source && run.source.from === view;
      this.showLive(pane, run, checkedHash);
    }
    if (run.source) run.source.from = null;
  },

  // whether a chat's run is of the conversation the paper's messages go to, as the index says that was read; without one,
  // the paper's only run is
  chosenNow(key, run) {
    const index = this.indexes.get(key);
    if (index && Object.prototype.hasOwnProperty.call(index, "chat")) return (index.chat || null) === (run.conv || null);
    return this.paperRuns(key).filter(r => r.kind === "chat").length < 2;
  },

  succeeded(result) {
    return !!result && !result.is_error && (!result.subtype || result.subtype === "success");
  },

  // 完成 · 29 轮 · 2,568k tokens; the run's time is on its folded steps ("Worked for 6m 17s")
  outcome(result, cancelled = false) {
    const ended = result && ["cancelled", "interrupted"].includes(result.subtype) ? result.subtype : null;
    const parts = [this.text(cancelled ? "cancelled" : ended || (this.succeeded(result) ? "done" : "failed"))];
    if (result && result.num_turns > 0) parts.push(this.text("turns", result.num_turns));
    const tokens = this.tokenCounts(result).reduce((n, [, count]) => n + count, 0);
    if (tokens) parts.push(this.text("tokens", this.kTokens(tokens)));
    return parts.join(" · ");
  },

  tokenCounts(result) {
    const u = (result && result.usage) || {};
    return [["tokIn", "input_tokens"], ["tokCacheWrite", "cache_creation_input_tokens"],
            ["tokCacheRead", "cache_read_input_tokens"], ["tokOut", "output_tokens"]]
      .map(([label, k]) => [label, Number(u[k]) || 0]);
  },

  // the token counts behind the total, for the state line's tooltip
  tokenDetail(result) {
    const counts = this.tokenCounts(result);
    return counts.some(([, n]) => n) ? counts.map(([label, n]) => `${this.text(label)} ${this.kTokens(n)}`).join(" · ") : "";
  },

  // 21:05 today, otherwise with the date
  clock(ms) {
    const d = new Date(ms);
    const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    if (d.toDateString() === new Date().toDateString()) return hm;
    return `${this.text("monthDay", d.getMonth() + 1, d.getDate())} ${hm}`;
  },

  // the state line: this paper running, queued or paused, or its latest outcome; other papers' runs are
  // not shown here
  paintPane(pane) {
    this.keepAtEnd(pane, () => this.paintSection(pane));
  },

  paintSection(pane) {
    try {
      const tab = pane.tab;
      const view = this.viewOf(pane, tab);
      const run = this.paneRun(pane);
      const running = !!run;
      const pending = view.shownPath && this.pendingLogs.get(view.shownPath);
      const queuedAt = this.queue.indexOf(this.tabNext(pane));
      // a chat's outcome is its conversation's; the annotation tab's line has a deletion's only (an annotation's is its card)
      const latest = notes => notes.filter(Boolean).sort((a, b) => b.at - a.at)[0] || null;
      const note = tab === "annotate" ? latest(pane.keys.map(k => this.notes.get(`${k}/annotate`)))
        : latest(pane.keys.map(k => [k, this.notes.get(`${k}/chat`)]).filter(([k, n]) => n && (!n.conv || (k === pane.shownKey && n.conv === pane.shownConv)))
          .map(([, n]) => n)) || pane.past;
      // the limit the tab's next run waits for, named by the agent that hit it
      const hold = queuedAt >= 0 ? this.heldByLimit(this.queue[queuedAt]) : null;
      const paused = hold ? this.text(hold.throttled ? "throttledState" : hold.known ? "pausedState" : "pausedRetry", this.clock(hold.until),
                                      this.agentWith(hold.agent, hold.home)) : null;
      // a group's paper the user cannot write annotations to: the annotation tab says so and has no Annotate
      const readOnly = tab === "annotate" && !!pane.item && !this.writable(pane.item);
      const lines = [];
      let kind = "info", title = "";
      if (running) {
        lines.push(this.runningState(run));
        kind = "running";
      } else if (pending && (pending.unlogged.length || pending.restore)) {
        lines.push(this.text(pending.restore ? "undoNotRestored" : "logNotSaved"));
        kind = "error";
      } else if (queuedAt >= 0 && this.queue[queuedAt].retryAt > Date.now()) {
        lines.push(this.text("retryWait", Math.max(1, Math.ceil((this.queue[queuedAt].retryAt - Date.now()) / 1000))));
        kind = "paused";
      } else if (queuedAt >= 0) {
        // ahead of it, what runs first: not a held message, nor a run that waits for another limit
        const ahead = this.queue.slice(0, queuedAt).filter(j => !this.isHeld(j) && [null, hold].includes(this.heldByLimit(j))).length;
        if (!(paused && ahead === 0)) lines.push(this.text("queuedThis", ahead + this.runs.size));
        if (paused) { lines.push(paused); kind = "paused"; }
      } else if (readOnly) {
        lines.push(this.text("groupReadOnly"));
      } else if (note) {
        lines.push(note.text);
        kind = note.error ? "error" : "ok";
        title = note.title || "";
      }
      pane.state.className = `scholium-state ${kind}`;
      // one line, cut where the pane is narrow: the whole of it in the tooltip, with the tokens' detail of a finished run
      pane.state.textContent = lines.join(" · ");
      pane.state.title = [running ? this.runningTitle(run) : lines.join(" · "), title].filter(Boolean).join("\n");
      this.show(pane.state, lines.length > 0);
      const busy = !!running || queuedAt >= 0;
      // no ✎ on the questions while a run of the conversation goes or waits
      const chatBusy = this.tabBusy(pane, "chat");
      pane.chatView.className = "scholium-view chat" + (chatBusy ? " busy" : "");
      if (pane.editing) pane.editing.fit();   // ✓ of a question being edited, off while the chat runs
      // the views of the tabs and the dot on the tab whose run goes on out of sight
      this.show(pane.chatView, tab === "chat");
      this.show(pane.annotView, tab === "annotate");
      pane.tabChat.className = "scholium-tab" + (tab === "chat" ? " on" : "");
      pane.tabAnnotate.className = "scholium-tab" + (tab === "annotate" ? " on" : "");
      pane.tabChat.setAttribute("aria-selected", String(tab === "chat"));
      pane.tabAnnotate.setAttribute("aria-selected", String(tab === "annotate"));
      pane.tabChat.setAttribute("tabindex", tab === "chat" ? "0" : "-1");
      pane.tabAnnotate.setAttribute("tabindex", tab === "annotate" ? "0" : "-1");
      this.show(pane.tabChatDot, tab !== "chat" && this.busyKind(pane, "chat"));
      this.show(pane.tabAnnotateDot, tab !== "annotate" && this.busyKind(pane, "annotate"));
      this.show(pane.newChat, tab === "chat");
      this.show(pane.historyButton, tab === "chat");
      // an annotation waits behind the paper's chat; not behind another annotation
      pane.annotGo.disabled = this.busyKind(pane, "annotate") || readOnly;
      const retrying = queuedAt >= 0 && this.queue[queuedAt].retryAt > Date.now();
      this.show(pane.resume, !!hold || retrying);
      pane.resume.textContent = this.text(hold ? "resumeNow" : "retryNow");
      const to = hold ? this.handOverTo(this.queue[queuedAt]) : null;
      this.show(pane.handOver, !!to);
      if (to) {
        pane.handOver.textContent = this.text("handOver", to.name);
        pane.handOver.title = this.text("handOverTip", to.name);
      }
      // the agent stays while the conversation shown or the paper's annotation runs or waits for its turn; what waits for a
      // usage limit may be given to another one
      const waits = kind => {
        const jobs = this.queue.filter(j => pane.keys.includes(this.keyOf(j.att)) && (j.kind || "chat") === kind && !this.isHeld(j)
                                            && (kind === "annotate" || (j.conv || null) === (pane.shownConv || null)));
        return jobs.length > 0 && jobs.every(j => this.heldByLimit(j));
      };
      pane.agent.disabled = (chatBusy && !waits("chat")) || (this.busyKind(pane, "annotate") && !waits("annotate"));
      // another conversation of the paper that runs or waits: a dot on the history, whose row says so
      pane.newChat.disabled = !pane.shownConv;
      // the open list says which conversations run now
      if (pane.popover && pane.popover.name === "history") {
        const going = JSON.stringify([...this.active].concat(this.queue.filter(j => !this.isHeld(j))).filter(j => pane.keys.includes(this.keyOf(j.att)) && (j.kind || "chat") === "chat")
          .map(j => [j.conv || null, !!this.runOfJob(j)]).concat(this.runsElsewhere(pane.keys).map(r => [r.key, r.kind, r.running])));
        if (pane.popover.going !== going) {
          pane.popover.going = going;
          this.renderHistory(pane).catch(e => this.log("history failed: " + e));
        }
      }
      pane.historyButton.className = pane.historyButton.className.replace(/ others$/, "") + (this.othersGoing(pane) ? " others" : "");
      const asking = running ? !!run.asking : queuedAt >= 0 && this.asking(this.queue[queuedAt]);
      // a question while the conversation is a question's; a follow-up once it has turns of another kind (an earlier
      // version's annotation), and while such a run goes or waits
      pane.busy = this.tabBusy(pane, tab);
      this.show(pane.composer, !readOnly);
      this.paintHeld(pane);
      this.paintSaved(pane);
      // the annotation tab: extra wishes and Annotate until it shows a session; then words to the session, with Annotate
      // again beside the send button; while its run goes or waits, ■
      let placeholder;
      if (tab === "annotate") {
        const has = !!pane.annot.shownConv;
        placeholder = this.text(has || pane.busy ? "annotFollowUpHint" : "annotExtraHint");
        // again over the paper's Scholium annotations, of a session here or not
        pane.annotGo.textContent = this.text(has || pane.annot.own > 0 ? "redoTitle" : "annotateThis");
        this.show(pane.annotGo, !pane.busy);
        this.show(pane.send, has || pane.busy);
      } else {
        placeholder = this.text((pane.turns && !pane.question && !running) || (busy && !asking) ? "followPlaceholder" : "askPlaceholder");
        this.show(pane.annotGo, false);
        this.show(pane.send, true);
      }
      this.paintRing(pane);
      this.paintHint(pane);
      this.paintQueue(pane);
      this.paintPapers(pane);
      this.paintQuote(pane);
      // Changes to the text, width and font have their own handlers. A progress update needs only the button.
      if (placeholder !== pane.input.placeholder || !pane.unbox || !parseFloat(pane.input.style.height)) {
        pane.input.placeholder = placeholder;
        this.fitBox(pane);
      } else this.paintSend(pane);
    } catch (e) {}
  },

  // the other papers of the chat's conversation, as chips above its box; ✕ leaves one out of the next messages and gives
  // the focus to the next chip's ✕, else the previous one's, else the box
  paintPapers(pane) {
    const list = pane.tab === "chat" ? pane.others || [] : [];
    this.show(pane.papersBox, list.length > 0);
    // drawn again only when they change, so that ✕ keeps the focus
    const sig = JSON.stringify(list);
    if (pane.papersSig === sig) return;
    pane.papersSig = sig;
    const doc = pane.doc;
    const lead = doc.createElement("span");
    lead.className = "scholium-papers-lead";
    lead.textContent = this.text("papersLead");
    const drops = [];
    const chips = list.map((ref, i) => {
      const chip = doc.createElement("span");
      chip.className = "scholium-paper";
      const title = doc.createElement("span");
      title.className = "scholium-paper-title";
      title.textContent = ref.title || ref.key;
      chip.title = ref.title || ref.key;
      const drop = this.iconButton(doc, "close", this.text("paperRemove", ref.title || ref.key), () => {
        pane.others = (pane.others || []).filter(r => r.library !== ref.library || r.key !== ref.key);
        this.paintPapers(pane);
        this.paintSend(pane);
        const left = pane.paperDrops || [];
        try { (left[Math.min(i, left.length - 1)] || pane.input).focus(); } catch (e) {}
      });
      drops.push(drop);
      chip.append(title, drop);
      return chip;
    });
    pane.paperDrops = drops;
    pane.papersBox.replaceChildren(...(list.length ? [lead] : []), ...chips);
  },

  // the passage that goes with the next message, above the box of the chat tab; ✕ takes it away and gives the focus to
  // the box
  paintQuote(pane) {
    const q = pane.tab === "chat" ? pane.quote : null;
    this.show(pane.quoteBox, !!q);
    // drawn again only when the passage changes, so that ✕ keeps the focus
    const sig = q ? this.quoteLabel(q) + (q.image ? "\n" + q.image : "") : null;
    if (!q || pane.quoteSig === sig) { pane.quoteSig = sig; return; }
    pane.quoteSig = sig;
    const text = pane.doc.createElement("span");
    text.className = "scholium-quote-text";
    text.textContent = this.quoteLabel(q);
    const drop = this.iconButton(pane.doc, "close", this.text("quoteRemove"), () => {
      this.setQuote(pane, null);
      try { pane.input.focus(); } catch (e) {}
    });
    pane.quoteBox.replaceChildren(...(q.image ? [this.quoteImage(pane.doc, q)] : []), text, drop);
  },

  paintPanes() {
    for (const [body, pane] of this.panes) {
      if (body.isConnected === false) { this.dropPane(body); continue; }
      this.paintPane(pane);
    }
  },

  // whether a conversation of the paper other than the one the Chat tab shows runs or waits
  othersGoing(pane) {
    const other = j => pane.keys.includes(this.keyOf(j.att)) && (j.kind || "chat") === "chat" && (j.conv || null) !== (pane.shownConv || null);
    return [...this.active].some(other) || this.queue.some(j => other(j) && !this.isHeld(j));
  },

  // whether the Scholium section of the paper with this key is on screen in the focused window, on the tab of a run of
  // this kind, with a chat's conversation; it then shows what a corner notice or the system notification would say
  paneInView(key, kind = "chat", conv = undefined) {
    for (const [body, pane] of this.panes) {
      try {
        const win = pane.doc.defaultView;
        if (!pane.seen || !pane.keys.includes(key) || body.isConnected === false || !win || !win.document.hasFocus()) continue;
        if (pane.tab !== kind) continue;   // the other tab shows nothing of it
        if (kind === "chat" && conv !== undefined && (pane.shownConv || null) !== (conv || null)) continue;
        if (typeof body.checkVisibility === "function" && !body.checkVisibility({ visibilityProperty: true, checkVisibilityCSS: true })) continue;
        return true;
      } catch (e) {}
    }
    return false;
  },

  revealLog(path) {
    if (!path) return;
    try { Zotero.File.reveal(path); } catch (e) { this.log("reveal failed: " + e); }
  },
});
