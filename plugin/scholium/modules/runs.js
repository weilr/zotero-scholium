// ScholiumRunner, continued: starting runs, the pauses for usage limits, and the end of a run

Object.assign(ScholiumRunner, {
  // whether a queued paper's conversation has its run already: one waiting for its second try, for a limit to reset,
  // or handed over by an update
  started(job) {
    return !!(job.retried || job.interrupted || (job.resume && !job.say && !job.annotate && !job.compact));
  },

  // a paper whose run waited ends as cancelled, in its log and its sections
  async endWaiting(job) {
    const key = this.keyOf(job.att);
    if ((job.kind || "chat") === "chat") this.notes.set(`${key}/chat`, { text: this.text("cancelled"), error: true, at: Date.now(), conv: job.conv || null });
    else this.notes.delete(`${key}/annotate`);
    if (job.conv) {
      const path = this.convPath(key, job.conv);
      const marks = [await this.logEnd(path, "cancelled", this.text("cancelled"))]
        .concat(job.shown && !job.wroteSet ? [{ type: "scholium", subtype: "shown", count: job.shown }] : [], [{ type: "scholium", subtype: "time", at: Date.now(), waited: true }]);
      await this.appendLog({ logPath: path }, marks.slice(1).map(m => JSON.stringify(m)));
      const kept = this.lastEntries.get(path);   // the run that waited, as it was shown: with its end
      if (kept) this.addEntries(kept, marks.flatMap(m => this.entries(m)));
    }
    this.refresh();
    for (const pane of [...this.panes.values()]) if (pane.keys.includes(key)) await this.showConversation(pane);
  },

  // the runs going on at once: the settings' number, 1 to 6
  maxRuns() {
    const n = Number(this.getPref("maxRuns"));
    return Number.isInteger(n) && n >= 1 && n <= 6 ? n : this.MAX_RUNS_DEFAULT;
  },

  // whether a queued job may start now: not held (Resume, a failed message before it, a usage limit of its agent), not
  // waiting for its second try, not already starting; nothing of its conversation going on or queued before it, and no
  // other annotation of its paper going on or queued before it
  mayStart(job, placed = false) {
    // placed: asked again of a job starting, once place() gave it its conversation
    if ((!placed && this.active.has(job)) || this.isHeld(job) || this.heldByLimit(job) || (job.retryAt || 0) > Date.now()) return false;
    const key = this.keyOf(job.att), kind = job.kind || "chat", conv = job.conv || null;
    const blocks = j => {
      if (this.keyOf(j.att) !== key) return false;
      const k = j.kind || "chat";
      return (k === kind && (j.conv || null) === conv) || (kind === "annotate" && k === "annotate");
    };
    for (const a of this.active) if (a !== job && blocks(a)) return false;
    // a held message (Resume, a usage limit) holds its own conversation only
    for (const q of this.queue) { if (q === job) break; if (!this.isHeld(q) && !this.heldByLimit(q) && blocks(q)) return false; }
    return true;
  },

  // every queued job that may start starts, in the queue's order, until as many run as the settings allow; one waiting
  // for its second try starts when its time comes. An agent's usage limit holds that agent's jobs only
  pump() {
    if (this.pumpHeld || this.stopped) return;
    const now = Date.now();
    for (const job of [...this.queue]) {
      if (this.active.size >= this.maxRuns()) break;
      if (!this.queue.includes(job)) continue;
      if (this.discarded(job.att)) { this.queue.splice(this.queue.indexOf(job), 1); this.log("left out, in the trash: " + this.keyOf(job.att)); continue; }
      if (!this.mayStart(job)) continue;
      this.startRun(job).catch(e => this.log("run not handled: " + e));
    }
    // A retry already due waits for a free slot or a resume, without polling.
    const next = Math.min(...this.queue.map(j => j.retryAt > now ? j.retryAt : Infinity));
    if (next < Infinity && !this.retryWait) {
      this.retryWait = true;
      Zotero.Promise.delay(Math.min(next - now, 1000)).then(() => {
        this.retryWait = false;
        // the seconds left count down
        for (const pane of this.panes.values()) { const j = this.tabNext(pane); if (j && j.retryAt > Date.now()) this.paintPane(pane); }
        this.pump();
      });
    }
    this.refresh();
  },

  // one queued job's run and what follows it: a queued message takes its conversation as it is now, staying in the queue
  // meanwhile so that a stop hands it over; the job counts as going on (active) until its outcome is handled
  async startRun(job) {
    this.active.add(job);
    job.ended = false;
    try {
      if (job.qid) {
        job.own = job.att.getAnnotations().filter(a => ScholiumToggle.isOwn(a)).length;
        await this.place(job);
        // place() gave it a conversation that runs, or one with words queued before it, or held: it waits in the queue
        if (!this.mayStart(job, true)) return;
      }
      if (this.stopped) return;
      const at = this.queue.indexOf(job);
      if (at < 0) return;   // taken out of the queue meanwhile
      this.queue.splice(at, 1);
      let outcome = null;
      try { outcome = await this.run(job); }
      catch (e) {
        job.ended = true;   // handled here, not handed over to an update (carryOver) while what follows waits
        const message = String(e && e.message || e).slice(0, 300);
        const run = this.runOfJob(job);
        if (run) this.dropDraft(run);
        // nothing of a run that failed before its first line reached the log: its words go back, an annotation's wishes
        // with the words queued for its session to come; the paper's sections show its conversations as their logs have
        // them (no run to retry there), a chat's state line the failure
        const unlogged = !job.logPath;
        if (unlogged) {
          this.handBack(job);
          for (const pane of this.panes.values()) if (pane.keys.includes(this.keyOf(job.att))) this.viewOf(pane, job.kind || "chat").live = false;
        } else if (run) this.appendEntries(run, this.entries(await this.logEnd(job.logPath, "failed", message)));
        this.notice(job, `${this.text("failed")} · ${message}`, true);
        this.finish(job, false, message, unlogged && (job.kind || "chat") === "chat" ? `${this.text("failed")} · ${message}` : undefined);
        if (unlogged && run && run.path) this.lastEntries.delete(run.path);   // its log has nothing of it: its run is not shown
        if (unlogged) for (const pane of [...this.panes.values()]) if (pane.keys.includes(this.keyOf(job.att))) await this.showConversation(pane);
        this.log("run failed: " + e);
        if (!job.logPath) outcome = { ok: false, delivered: false };   // its words reached nothing
      }
      job.ended = true;
      // a queued message that did not reach the agent goes back to the head of its queue, marked, and its queue waits for it
      if (job.qid && outcome && !outcome.delivered && !outcome.cancelled && !outcome.limited && !outcome.retry && !outcome.fresh) {
        job.failed = true;
        job.logged = job.logged || !!job.logPath;
        this.queue.splice(this.backAt(job, this.nextRow(job, 0)), 0, job);
        this.refresh();
        this.settleRun(this.tabOf(job));   // its Retry is on its row
      }
      if (outcome && outcome.limited) this.pause(job, outcome);
      if (outcome && outcome.unwritten) {   // an annotation that ended before it wrote: its session goes on, as after a pause
        this.endRun(this.runOfJob(job));
        this.queue.unshift(Object.assign({}, job, { resume: outcome.session, unfinished: { parts: !!outcome.parts }, say: "", extra: "", asked: false, annotate: false,
                                                    question: false, fresh: false, logged: false, throttled: false, updated: false, retried: false,
                                                    retryAt: 0, qid: null, rewind: null }));
        this.refresh();
        this.settleRun(this.tabOf(job));
      }
      if (outcome && outcome.retry) {
        // the message was sent: what waits for the second try is no queued row
        const tries = this.triesOf(job);
        this.queue.unshift(Object.assign({}, job, { retried: true, tries: tries + 1, retryAt: Date.now() + this.NET_WAITS_MS[Math.min(tries, this.NET_WAITS_MS.length - 1)], qid: null }));
        this.refresh();
        this.settleRun(this.tabOf(job));   // the paper is busy again: no retry button
      }
      if (outcome && outcome.fresh) {
        this.queue.unshift(outcome.fresh);
        this.refresh();
      }
    } finally {
      this.active.delete(job);
      this.pump();
    }
  },

  // the usage limit, or a limit of the service: the interrupted paper waits at the head of the queue and continues
  // its conversation when the limit resets; no other run of its agent with that configuration starts meanwhile, the other
  // agent's go on, and so do the agent's own with another configuration
  pause(job, { until, session, throttled }) {
    this.endRun(this.runOfJob(job));
    // a question stays one when its conversation continues; an annotation that continued a question's conversation
    // has its prompt there. A run after the wait may have its second try again. A queued message that was sent is no row.
    // An edited question's new session goes on as it is; until there is one, the run goes back to the point again
    this.queue.unshift(Object.assign({}, job, { retried: false, retryAt: 0, qid: null },
                                     session ? { resume: session, say: "", extra: "", asked: !!(job.say || job.asked),
                                                 annotate: false, question: false, fresh: false, logged: false,
                                                 throttled: !!throttled, updated: false, rewind: session === job.resume ? job.rewind || null : null }
                                             : { interrupted: true, logged: true }));
    this.settleRun(this.tabOf(job));   // the paper waits: no retry
    const wait = until ? Math.max(until - Date.now(), 0) + 60000 : this.RETRY_MS;
    const agent = this.agentOf(job), home = job.home || "";
    this.endPause(agent, home);
    const held = { agent, home, until: Date.now() + wait, known: !!until, throttled: !!throttled, timer: setTimeout(() => { this.resumeQueue(agent, home); }, wait) };
    this.paused = Object.assign(this.paused || {}, { [this.configKey(agent, home)]: held });
    const line = this.text(throttled ? "throttledState" : until ? "pausedState" : "pausedRetry", this.clock(held.until), this.agentWith(agent, home));
    this.notice(job, line, true);
    if (!this.focused()) this.notify(this.text(throttled ? "throttleTitle" : "limitTitle", this.agentWith(agent, home, true)), line, job);
    this.refresh();
  },

  // the time a limit's message names ("约 24 分钟后重置", "try again in 24 minutes"), as a moment; null without one
  // or beyond six hours
  resetFrom(text) {
    const s = String(text || "");
    const m = /(\d+(?:\.\d+)?)\s*(分钟|小时)\s*后/.exec(s)
      || /\bin\s+(?:about\s+|~\s*)?(\d+(?:\.\d+)?)\s*(minutes?|mins?|hours?|hrs?)\b/i.exec(s);
    if (!m) return null;
    const ms = Number(m[1]) * (/^(小时|hour|hr)/i.test(m[2]) ? 3600000 : 60000);
    return ms > 0 && ms <= 6 * 3600000 ? Date.now() + ms : null;
  },

  // an agent's runs with a configuration's folder go on (Continue now, or its reset came); all without an agent named
  resumeQueue(agent = null, home = "") {
    if (!this.paused) return;
    for (const p of Object.values(this.paused)) if (!agent || (p.agent === agent && (p.home || "") === home)) this.endPause(p.agent, p.home);
    this.refresh();
    this.pump();
  },

  agentOf(job) { return job && job.agent === "codex" ? "codex" : "claude"; },

  // the pause of an agent's runs with a configuration's folder ("": its own) while its limit holds, or null
  pauseOf(agent, home = "") { return (this.paused && this.paused[this.configKey(agent, home)]) || null; },

  pauseOfJob(job) { return this.pauseOf(this.agentOf(job), this.homeOf(job)); },

  endPause(agent, home = "") {
    const p = this.pauseOf(agent, home);
    if (!p) return;
    clearTimeout(p.timer);
    delete this.paused[this.configKey(agent, home)];
    if (!Object.keys(this.paused).length) this.paused = null;
  },

  // the next run of the tab a section shows that waits in the queue: of the conversation shown, or an annotation
  tabNext(pane) {
    const conv = this.viewOf(pane, pane.tab).shownConv || null;
    return this.queue.find(j => pane.keys.includes(this.keyOf(j.att)) && (j.kind || "chat") === pane.tab && !this.isHeld(j)
                                && (pane.tab === "annotate" || (j.conv || null) === conv)) || null;
  },

  // who may take over a run that waits for a usage limit: the agent and the configuration chosen now, unless they are the
  // ones that reached it or have a limit of their own. null for a compaction, which is the session's own, and for an
  // annotation while messages wait for an annotation session of either agent, which a new one would discard
  handOverTo(job) {
    const hold = job && !job.qid && !job.compact ? this.pauseOfJob(job) : null;
    if (!hold) return null;
    const agent = this.agent(), home = this.configDir(agent), other = agent !== hold.agent;
    if ((!other && home === (hold.home || "")) || this.pauseOf(agent, home)) return null;
    if (job.kind === "annotate" && [this.agentOf(job), agent].some(a => this.annotationQueued(this.keyOf(job.att), a).length)) return null;
    return { agent, name: other ? this.agentWith(agent, home) : this.configName(agent, home) };
  },

  // the run the tab waits for goes to them at once, in its place in the queue: a question is asked again in its
  // conversation, which they are given, an annotation starts anew
  async handOver(pane) {
    const job = this.tabNext(pane), to = this.handOverTo(job);
    if (!to) return false;
    const key = this.keyOf(job.att), hold = this.pauseOfJob(job), was = this.agentOf(job), chat = (job.kind || "chat") === "chat";
    const next = Object.assign({}, job, { agent: to.agent, resume: null, rewind: null, interrupted: false, retried: false, retryAt: 0,
                                          throttled: false, updated: false, asked: false, fresh: false, home: undefined });
    if (this.started(job)) {
      const log = job.conv ? await this.readLog(key, job.conv) : null;
      const turn = log && log.turns[log.turns.length - 1];
      if (!turn) return false;
      if (turn.annotate) {
        const said = this.runsOf(log.entries).filter(r => r.turn?.annotate).pop()?.turn;
        Object.assign(next, { annotate: true, say: "", extra: (said && said.extra) || "", conv: null, logged: false, turnAt: null, annotationQueue: null });
      } else Object.assign(next, { say: turn.user, quote: turn.quote || null, logged: true, retry: true });
    }
    if (!next.annotate) next.retry = !!next.conv;   // in its own conversation, whichever one is shown
    // what the interrupted annotation wrote is there: the new one replaces it
    else Object.assign(next, { own: job.att.getAnnotations().filter(a => ScholiumToggle.isOwn(a)).length, confirmed: undefined });
    await this.place(next);
    const at = this.queue.indexOf(job);
    if (at < 0 || this.active.has(job)) return false;   // it went on, or was stopped, meanwhile
    this.queue.splice(at, 1, next);
    // the messages queued behind the question go to the same agent
    if (chat) for (const q of this.queue) if (q.qid && this.queueKey(q) === this.queueKey(next) && this.agentOf(q) === was) q.agent = to.agent;
    if (hold && !this.queue.some(j => !this.isHeld(j) && this.pauseOfJob(j) === hold)) this.endPause(hold.agent, hold.home);
    this.refresh();
    this.pump();
    return true;
  },

  // the pause a queued run waits for: its agent's, or that of a run of its conversation (of its paper's annotation) ahead of
  // it, which goes first
  heldByLimit(job) {
    if (!this.paused) return null;
    const own = this.pauseOfJob(job);
    if (own) return own;
    const kind = job.kind || "chat", same = j => kind === "annotate" || (j.conv || null) === (job.conv || null);
    for (const j of this.queue) {
      if (j === job) break;
      if (this.keyOf(j.att) === this.keyOf(job.att) && (j.kind || "chat") === kind && same(j) && !this.isHeld(j) && this.pauseOfJob(j)) return this.pauseOfJob(j);
    }
    return null;
  },

  // whether a Zotero main window has the focus: a corner notice is for then, the system notification for the rest
  focused() {
    return this.windows().some(win => { try { return win.document.hasFocus(); } catch (e) { return false; } });
  },

  // a short notice in the corner of the window that closes by itself, while Zotero is in front; left out while
  // the paper's Scholium section is on screen, whose state line says the same
  notice(job, text, error = false) {
    if (!this.focused() || this.paneInView(this.keyOf(job.att), job.kind || "chat", job.conv || null)) return;
    try {
      const pw = new Zotero.ProgressWindow({ closeOnClick: true });
      pw.changeHeadline(this.text("headline"));
      let icon = null;
      try { if (job.att) icon = job.att.getItemTypeIconName(); } catch (e) {}
      const line = new pw.ItemProgress(icon, job.title);
      if (error) line.setError(); else line.setProgress(100);
      // a description per line: a description shows its text without line breaks. Zotero turns <a …>…</a> in it
      // into a link with the attributes it names; the agent's words are text, so a joiner follows each <
      const joiner = String.fromCharCode(0x2060);
      for (const part of String(text).split("\n")) pw.addDescription(part.replace(/</g, "<" + joiner));
      pw.show();
      pw.startCloseTimer(error ? 2 * this.NOTICE_MS : this.NOTICE_MS);
    } catch (e) { this.log("notice failed: " + e); }
  },

  // record the end of one paper: its section keeps the outcome in short, the transcript has the rest
  finish(job, ok, summary, outcome, detail, answered = false) {
    this.endRun(this.runOfJob(job));
    // A failed edit that never wrote its first line must not leave a truncated preview in the section.
    const preview = job.edited && job.conv && !job.logPath;
    if (preview) this.lastEntries.delete(this.convPath(this.keyOf(job.att), job.conv));
    const title = this.text(ok && job.compact ? "compactedTitle" : answered ? "answered" : ok ? "finished" : this.asking(job) ? "failedAsk" : "failedLine", job.title);
    // a chat's outcome is its state line's; an annotation's is its card, and a deletion's note before it goes
    if ((job.kind || "chat") === "chat") {
      this.notes.set(`${this.keyOf(job.att)}/chat`, { text: outcome || this.text(ok ? "done" : "failed"), error: !ok, at: Date.now(),
                                              title: detail || "", conv: job.conv || null });
    } else if (job.logPending) this.notes.set(`${this.keyOf(job.att)}/annotate`, {
      text: outcome, error: true, at: Date.now(), conv: job.conv || null, pendingLog: job.logPath });
    else this.notes.delete(`${this.keyOf(job.att)}/annotate`);
    if (!this.focused() && !job.undone) this.notify(title, ok && !answered ? this.brief(summary) : summary || "", job);
    this.refresh();
    // the sections of the paper take what its log now says of the conversation; without a log, they draw the run ended
    if ((job.logPath || preview) && !job.logPending) {
      for (const pane of [...this.panes.values()]) {
        // a section that shows another conversation of the paper stays as it is
        if (!pane.keys.includes(this.keyOf(job.att))) continue;
        if (job.kind === "annotate") this.showAnnotation(pane).catch(e => this.log("section not shown: " + e));
        else if ((pane.shownConv || null) === (job.conv || null)) this.showConversation(pane).catch(e => this.log("section not shown: " + e));
      }
    } else this.settleRun(this.tabOf(job));
  },

  // the run's last line for a notice, a line per part, without the note's title:
  // 高亮 47 条（核心 13 条），页边批注 24 条，笔记《…》，剩余警告：…。 -> 高亮 47 条（核心 13 条）/ 页边批注 24 条 / 剩余警告：…
  // 47 highlights (13 core), 24 margin notes, note “…”, remaining warnings: none -> the same three parts
  brief(summary) {
    return String(summary || "")
      .replace(/(^|[，,；;])\s*[^，,；;。]*笔记[^，,；;。《]*《[^》]*》|(^|[，,；;])\s*(?:the\s+|reading\s+)?note\s*(?:“[^”]*”|"[^"]*"|‘[^’]*’|'[^']*')/gi, "")
      .replace(/[。.]\s*$/, "")
      .split(/\s*[，；;]\s*|,\s+/).map(part => part.trim()).filter(Boolean).slice(0, 4)
      .map(part => (part.length > 40 ? part.slice(0, 39) + "…" : part)).join("\n");
  },

  // the sections of the running paper, each second: their time so far, and the context its session takes up
  async tick(run) {
    while (this.alive(run)) {
      await Zotero.Promise.delay(this.TICK_MS);
      if (!this.alive(run)) break;
      const words = this.durationWords(this.elapsed(run, true));
      for (const pane of this.panes.values()) {
        if (!pane.keys.includes(run.key)) continue;
        try {
          // the line belongs to the tab that shows the run's conversation; the other tab's outcome stays
          if (this.runOfView(this.viewOf(pane, pane.tab)) === run) {
            pane.state.textContent = this.runningState(run);
            pane.state.title = this.runningTitle(run);
          }
          for (const view of this.paneViews(pane)) {
            if (this.runOfView(view) !== run) continue;
            const t = view.liveTime;
            const key = t && (t.key || "workingFor");
            if (t && t.node.isConnected) t.node.textContent = this.text(key === "workingFor" && run.shown ? "workingShown" : key, words, run.shown, run.agent);
          }
          this.paintRing(pane);
        } catch (e) {}
      }
    }
  },

  // a run that ■ or Esc stopped before its log had the user's words: it ends as cancelled, the words go back to the box and
  // a queued message to the head of its queue, held as the stop holds it; nothing when the plugin stopped meanwhile
  halted(job, running, redraw = false) {
    if (!this.alive(running)) return;
    const message = this.text("cancelled");
    if (job.qid) {
      this.queue.splice(this.backAt(job, this.nextRow(job, 0)), 0, job);
      this.heldQueues.add(this.queueKey(job));
    } else if (!job.undone) this.handBack(job, redraw);
    this.appendEntries(running, [{ kind: "final", text: message, error: true, cancelled: true }]);
    if (!job.undone) this.notice(job, message, true);
    this.finish(job, false, message, this.outcome(null, true));
    return { ok: false, delivered: false, cancelled: true };
  },

  // the words a job's run line gives its turn: the user's, or the annotation's request with its extra wishes
  turnWords(job) { return job.say || this.annotateWords(job); },

  annotateWords(job) { return this.text("annotateThis") + (job.extra ? "\n" + this.text("extraLabel") + job.extra : ""); },

  // the old turns a job's words left behind (leftAt): a list, or the one index an earlier copy kept
  leftOf(at) { return (Array.isArray(at) ? at : [at]).filter(i => Number.isInteger(i)); },
});
