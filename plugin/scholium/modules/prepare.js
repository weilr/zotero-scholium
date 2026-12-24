// ScholiumRunner, continued: a paper's text got ready while the user writes, so that the first question about it does not
// wait for the script to read the PDF

Object.assign(ScholiumRunner, {
  PREPARE_DWELL_MS: 300,   // the pointer rests on the saved prompts this long before the text is got ready

  // the chat's paper of a section: its text extracted in the background, as a run would do it, when the text there is none or
  // of another PDF. Once a session for a PDF as it is, also when that failed: the run then says so. A run that comes meanwhile
  // waits for it (preExtract). One at a time: the one of a paper left behind ends, unless a run waits for it. hover: only the
  // pointer is there, which starts nothing before the script worked once here (uv may have Python to download first). Never
  // throws; returns whether the text was extracted now
  async prepareText(pane, { hover = false } = {}) {
    if (!pane || pane.tab !== "chat" || !pane.item || this.stopped || (hover && !this.getPref("extracted"))) return false;
    let key = null, mine = null, out = null, made = false;
    try {
      await this.settled();   // an earlier version's folders are where they belong
      const job = await this.resolve(this.attOf(pane.item.libraryID, pane.shownKey) || pane.item);
      if (!job || this.discarded(job.att)) return false;
      key = this.keyOf(job.att);
      const stat = await IOUtils.stat(job.path), stamp = [job.path, stat.size, stat.lastModified].join("|"), had = this.prepared.get(key);
      if (this.stopped || (had && had.stamp === stamp) || this.extracting.has(key) || this.paperRuns(key).length) return false;
      this.leavePreparing();
      mine = { stamp, proc: null, stopped: false };
      this.prepared.set(key, mine);
      this.preparing = key;
      out = this.outDir(key);
      const txt = PathUtils.join(out, "sentences.txt");
      const index = (await this.exists(txt)) ? await this.loadCitations(key, null, job.path) : null;
      if (await this.textThere(key, index, txt) === "current") return false;
      const agent = this.agent(), home = this.configDir(agent);
      const configured = this.pathTyped(this.getPref(agent + "Path"));
      if (configured ? !(await this.exists(configured)) : agent === "claude" && !(await this.autoClaude())) return false;   // Codex's copies are not asked for their versions for this
      const runner = await this.scriptProgram(), skill = runner && runner.command ? await this.skillFor(agent, home) : null;
      if (!skill || mine.stopped) return false;
      made = !(await this.exists(out));
      await IOUtils.makeDirectory(out, { createAncestors: true, ignoreExisting: true });
      await this.writePaper(job.att, job.path, job.parentKey);
      const env = await this.agentEnv(agent === "codex", home);
      const run = async (args, ms, workdir, more = {}) => {
        if (mine.stopped) return null;
        const proc = mine.proc = await this.subprocess().call(Object.assign({ command: runner.command, arguments: runner.prefix.concat([skill.script], args), workdir }, env, more));
        if (mine.stopped) { try { proc.kill(); } catch (e) {} return null; }
        try { return await this.readOutput(proc, ms); } finally { mine.proc = null; }
      };
      const done = await this.preExtract(run, { running: {}, current: null, logPath: null, job, ahead: { pdf: job.path } }, key, this.PRE_EXTRACT_MS);
      return !!done && done.lines >= 0;
    } catch (e) {
      this.log("text not got ready: " + e);
      return false;
    } finally {
      if (mine && this.preparing === key) this.preparing = null;
      if (mine && mine.stopped && !this.stopped) await this.dropPrepared(key, mine, made ? out : null);
    }
  },

  // the text being got ready of a paper left behind, which no run waits for, is given up
  leavePreparing() {
    const mine = this.preparing && this.prepared.get(this.preparing), under = this.preparing && this.extracting.get(this.preparing);
    if (!mine || (under && under.waited)) return;
    mine.stopped = true;
    try { if (mine.proc) mine.proc.kill(); } catch (e) {}
  },

  // one given up: it may be tried again, and the folder made for it goes when nothing came to be there
  async dropPrepared(key, mine, out) {
    if (this.prepared.get(key) === mine) this.prepared.delete(key);
    if (!out || this.paperRuns(key).length || this.extracting.has(key)) return;
    try {
      const there = (await this.children(out)).filter(p => p !== this.paperPath(key));
      if (there.length) return;
      await IOUtils.remove(this.paperPath(key), { ignoreAbsent: true });
      await this.removeIfEmpty(out);
    } catch (e) { this.log("folder not removed: " + e); }
  },

  // the saved prompts, whose click sends at once: the text is got ready as the pointer rests on them
  prepareOnHover(pane, node) {
    let timer = null;
    node.addEventListener("mouseenter", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { if (this.panes.get(pane.body) === pane) this.prepareText(pane, { hover: true }); }, this.PREPARE_DWELL_MS);
    });
    node.addEventListener("mouseleave", () => clearTimeout(timer));
  },

  stopPreparing() {
    for (const p of this.prepared.values()) {
      p.stopped = true;
      try { if (p.proc) p.proc.kill(); } catch (e) {}
    }
    this.prepared.clear();
    this.preparing = null;
  },
});
