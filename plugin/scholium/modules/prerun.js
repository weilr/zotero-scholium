// ScholiumRunner, continued: the plugin's own first steps of a run (the skill's extract), and what the skill's
// script held back and the user confirmed

Object.assign(ScholiumRunner, {
  // the skill's script as the agent runs it, for the plugin's own first steps (preRun, preRunQuestion): with the command
  // its prompt names (scriptProgram), the agent's environment, in a paper's output folder, within a time; the process is
  // the run's current one, which ■ kills. null after ■ or a stop, and once one came while the process was being created
  preRunner(job, ctx, script, env) {
    const runner = job.scriptRun || {}, running = ctx.running, key = ctx.key;
    return async (args, ms, workdir, more = {}) => {
      if (running.stopAsked || !this.alive(running)) return null;
      const proc = await this.subprocess().call(Object.assign({ command: runner.command, arguments: runner.prefix.concat([script], args),
                                                                 workdir }, env, more));
      if (running.stopAsked || !this.alive(running)) {   // the plugin stopped, or ■, while the process was being created
        try { proc.kill(); } catch (e) {}
        ctx.current = { key, proc, cancelled: true };
        return null;
      }
      running.current = ctx.current = { key, proc, cancelled: false };
      try { return await this.readOutput(proc, ms); }
      catch (e) { if (!ctx.current.cancelled) throw e; return null; }   // a closed pipe on Stop is no reason to start the agent
      finally { running.current = null; }
    };
  },

  // All papers in one question share this much text, in characters of English (textSize): about 45,000 tokens.
  QUESTION_TEXT_CHARS: 160000,

  // the text of the paper shown for the prompt of a question that starts a session, so that the agent answers from it instead
  // of reading the skill's files and the text piece by piece: { text, lines }; of a longer paper its main text, with
  // the lines it takes and what the file has after it: { text, lines, last }. null when neither fits, or without a
  // text that is the PDF's of now. `main`: the main text alone also of a shorter paper, when more than the references'
  // heading follows it
  async questionText(job, main = false) {
    if (job.resume || !(job.textReady || (job.pre && job.pre.lines >= 0))) return null;
    const first = await this.listingText(this.keyOf(job.att), this.QUESTION_TEXT_CHARS, main);
    if (!first || main || !job.paperFiles || !job.paperFiles.length) return first;
    let left = this.QUESTION_TEXT_CHARS - this.textSize(first.text);
    for (const f of job.paperFiles) {
      if (!f.sentences || f.scanned || left <= 0) continue;
      f.listing = await this.listingText(f.key, left);
      if (f.listing) left -= this.textSize(f.listing.text);
    }
    return first;
  },

  async listingText(key, limit, main = false) {
    try {
      const all = (await IOUtils.readUTF8(PathUtils.join(this.outDir(key), "sentences.txt"))).replace(/\r\n?/g, "\n");
      const lines = all.replace(/\n$/, "").split("\n");
      if (!all.trim()) return null;
      const index = /^main text: lines (\d+)-(\d+)$/m.exec(all.slice(0, 4000)), last = index ? Number(index[2]) : 0;
      if (this.textSize(all) <= limit && !(main && last > 0 && last + 3 < lines.length)) {
        return { text: all.trimEnd(), lines: lines.length };
      }
      const text = last > 0 && last < lines.length ? lines.slice(0, last).join("\n") : "";
      return text && this.textSize(text) <= limit ? { text, lines: lines.length, last } : null;
    } catch (e) { this.log("text not read: " + e); return null; }
  },

  // the most of sentences.txt one read of Claude Code takes, in characters: Read refuses more than 25,000 tokens, and the
  // listing with Read's line numbers runs about 2.8 characters a token
  READ_PART_CHARS: 56000,

  // a text's length in characters of English for the tokens it takes: a Chinese, Japanese or Korean character is about a
  // token of its own
  textSize(text) { return text.length + 2 * (text.match(/[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/g) || []).length; },

  // lines 1 to `last` of a file's lines as parts that one read each takes: [[offset, limit], ...], or null when one does
  readParts(lines, last) {
    const parts = [];
    let from = 1, size = 0;
    for (let i = 1; i <= last && i <= lines.length; i++) {
      const add = this.textSize(lines[i - 1]) + 8;   // the line and the number Read puts before it
      if (size + add > this.READ_PART_CHARS && i > from) { parts.push([from, i - from]); from = i; size = 0; }
      size += add;
    }
    if (from <= last) parts.push([from, last - from + 1]);
    return parts.length > 1 ? parts : null;
  },

  // whether a paper is in another language than the user's, by the letters of its text and, among Latin ones, by English's
  // commonest words: true, false, or null when they do not tell (a German user and a French paper)
  foreignText(text) {
    const count = re => (String(text).slice(0, 60000).match(re) || []).length;
    const n = { han: count(/[\u3400-\u9fff]/g), kana: count(/[\u3040-\u30ff]/g), hangul: count(/[\uac00-\ud7af]/g), cyrillic: count(/[\u0400-\u04ff]/g),
                latin: count(/[A-Za-z]/g) / 4 };   // a word of Latin letters weighs about as much as a character
    const all = Object.values(n).reduce((a, b) => a + b, 0);
    if (all < 50) return null;
    const is = n.kana > 0.1 * all ? "ja" : n.hangul > 0.3 * all ? "ko" : n.cyrillic > 0.3 * all ? "ru" : n.han > 0.3 * all ? "zh" : "latin";
    const own = String(this.lang()).slice(0, 2), user = ["ja", "ko", "ru", "zh"].includes(own) ? own : "latin";
    if (is !== "latin" || user !== "latin") return is !== user;
    // both in Latin letters: English is told by its commonest words; two other languages are not told apart
    const words = String(text).slice(0, 60000).match(/[A-Za-z\u00c0-\u024f]+/g) || [];
    const english = words.filter(w => /^(?:the|of|and|is|are|that|with|we|this|from|by|which)$/i.test(w)).length > 0.08 * words.length;
    return english ? own !== "en" : own === "en" ? true : null;
  },

  // `extract` of a paper (its key of keyOf) into its output folder by a preRunner: { lines (of sentences.txt), foreign
  // (foreignText, when the letters tell), main (its
  // index's main text lines [first, last], when the index gives them), parts (readParts of lines 1 to the main text's
  // last, when one read does not take them) }; { scanned } for a PDF without a text layer (exit code 3) or one that cannot be opened (4; why: its text); { cancelled }
  // after ■; null when it failed or did not end in time
  // Another run of the paper that extracts it now: this one waits for that extract and takes what it wrote.
  async preExtract(run, ctx, k, ms, pdf = ctx.job && ctx.job.path) {
    const began = Date.now();
    const out = this.outDir(k), txt = PathUtils.join(out, "sentences.txt");
    const lines = async () => {
      const text = await IOUtils.readUTF8(txt);
      const all = text.split(/\r?\n/);
      const main = /^main text: lines (\d+)-(\d+)\r?$/m.exec(text.slice(0, 4000));
      const parts = main ? this.readParts(all, Number(main[2])) : null;
      const foreign = this.foreignText(text);
      return Object.assign({ lines: all.length - (/\n$/.test(text) ? 1 : 0) }, foreign === null ? {} : { foreign },
                           main ? { main: [Number(main[1]), Number(main[2])] } : {}, parts ? { parts } : {});
    };
    const other = this.extracting.get(k);
    // An in-place replacement can keep the path, date and size. A foreground job already checked its own PDF.
    const hash = pdf && ((ctx.job?.path === pdf && ctx.job.pdfHash) || this.fileHash(pdf).catch(() => null));
    if (other) {
      other.waited = true;
      // ■, which finds no process of this run to kill, or the time this run has ends the wait
      const running = ctx.running || {};
      let timer = null, changed = pdf && other.pdf && other.pdf !== pdf;
      const waited = await Promise.race([
        Promise.all([other, other.hash, hash]).then(([result, before, now]) => {
          if (pdf && other.pdf && (!before || before !== now)) changed = true;
          return result;
        }, () => null),
        new Promise(resolve => { running.onStopAsked = () => resolve("stopped"); if (running.stopAsked) resolve("stopped"); }),
        new Promise(resolve => { timer = setTimeout(() => resolve("late"), ms); })]);
      clearTimeout(timer);
      running.onStopAsked = null;
      if (waited === "stopped") return { cancelled: true };
      // An earlier text can survive a failed extract. Share the result, not whatever file was left behind.
      if (waited && waited !== "late" && !waited.cancelled && !changed) return waited;
      // Retry a failed prefetch or an extraction of another file within the original time limit.
      const left = ms - (Date.now() - began);
      if ((other.ahead || changed) && !ctx.ahead && waited !== "late" && !other.late && left > 1000) {
        if (this.extracting.get(k) === other) this.extracting.delete(k);
        return this.preExtract(run, ctx, k, left, pdf);
      }
      await this.preFailed(ctx, "extract", { late: waited === "late", out: "another run's extract of the paper gave nothing" });
      return null;
    }
    const mine = (async () => {
      const extract = await run(["extract", "--config", this.paperPath(k), "--sentences", PathUtils.join(out, "sentences.json"), "--out", txt],
                                ms, out, { stderr: "stdout" });   // what it says when it fails (preFailed)
      if (ctx.current && ctx.current.cancelled) return { cancelled: true };
      if (!extract) return null;   // ■ or a stop before the process was there
      this.extractedNow.add(k);
      if (!extract.late && extract.exitCode === 3) return { scanned: true };
      if (!extract.late && extract.exitCode === 4) return { scanned: true, why: /"unreadable":\s*"password"/.test(extract.out) ? "pdfPassword" : "pdfDamaged" };
      if (extract.late || extract.exitCode !== 0) {
        mine.late = !!extract.late;
        await this.preFailed(ctx, "extract", extract);
        return null;
      }
      if (!this.getPref("extracted")) this.setPref("extracted", true);   // the script works here (prepareText)
      return lines();
    })();
    mine.ahead = !!ctx.ahead;
    mine.pdf = pdf;
    mine.hash = hash;
    this.extracting.set(k, mine);
    try { return await mine; }
    finally { if (this.extracting.get(k) === mine) this.extracting.delete(k); }
  },

  // a step of the pre-run that failed: the run's log keeps which one and why (the end of what it said, where the reason
  // stands, without the user's folders), since the agent then does it without a word
  async preFailed(ctx, step, result) {
    const r = result || {};
    const mark = { type: "scholium", subtype: "prefailed", step, exit: typeof r.exitCode === "number" ? r.exitCode : null, late: !!r.late,
                   said: step === "samples" && r.exitCode === 0 ? ""
                     : this.redacted(String(r.out || "").slice(-4000), this.paperNames(ctx.job && ctx.job.att)).trim().slice(-300) };   // samples are the user's annotations
    this.log("pre-run failed: " + JSON.stringify(mark));
    try { if (ctx.logPath) await this.appendLog(ctx, [JSON.stringify(mark)]); } catch (e) { this.log("pre-run's failure not logged: " + e); }
  },

  // `samples` of the papers annotated before this one, as JSON, by a preRunner; null when it failed: the agent asks for them
  // itself where the profile wants them
  async preSamples(run, job, ctx) {
    const group = this.groupOf(job.att.libraryID);
    const r = await run(["samples", "--exclude", job.parentKey || job.att.key].concat(group ? ["--group", String(group)] : []),
                        this.PRE_SAMPLES_MS, this.outDir(this.keyOf(job.att)));
    if (!r || (ctx.current && ctx.current.cancelled)) return null;
    try { if (!r.late && r.exitCode === 0) return JSON.stringify(JSON.parse(r.out)); } catch (e) {}
    await this.preFailed(ctx, "samples", r);
    return null;
  },

  // what the skill's `status` prints of the paper, read from Zotero itself: the item's citation, its PDFs with the
  // annotations on each (the tool's by type and colour, the others' number), its notes, and the profile
  paperRecord(job) {
    const VENUES = ["publicationTitle", "proceedingsTitle", "conferenceName", "bookTitle", "university", "repository", "publisher"];
    const safe = (read, other) => { try { const v = read(); return v === undefined || v === null || v === false ? other : v; } catch (e) { return other; } };
    const parent = job.att.parentID ? safe(() => Zotero.Items.get(job.att.parentID), null) : null;
    const field = name => String(safe(() => parent.getField(name), "") || "");
    const tally = list => list.reduce((n, k) => { n[k] = (n[k] || 0) + 1; return n; }, {});
    const pdf = att => {
      const all = safe(() => att.getAnnotations(), []), own = all.filter(a => ScholiumToggle.isOwn(a));
      return { key: att.key, this_paper: att === job.att || undefined, own: own.length, others: all.length - own.length,
               own_by_type: tally(own.map(a => a.annotationType)), own_by_color: tally(own.map(a => a.annotationColor)) };
    };
    const people = safe(() => parent.getCreators(), []).filter(c => safe(() => Zotero.CreatorTypes.getName(c.creatorTypeID), "author") === "author")
      .map(c => [c.firstName, c.lastName].filter(Boolean).join(" "));
    const date = field("date");
    const item = parent ? { key: parent.key, title: (field("title") || safe(() => parent.getDisplayTitle(), "")).slice(0, 200),
                            year: (/\d{4}/.exec(date) || [""])[0],
                            authors: people.slice(0, 12).concat(people.length > 12 ? [`… ${people.length - 12} more`] : []),
                            date, venue: VENUES.map(field).find(Boolean) || "", doi: field("DOI"), url: field("url") } : null;
    const ids = parent ? safe(() => parent.getAttachments(), []) : [];
    const pdfs = [...new Set([job.att].concat(safe(() => Zotero.Items.get(ids), []).filter(a => a && a.attachmentContentType === "application/pdf")))];
    const notes = parent ? safe(() => Zotero.Items.get(parent.getNotes()), []).filter(n => safe(() => n.isNote(), false)) : [];
    const plain = html => String(html || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    return { item, pdfs: pdfs.map(pdf),
             notes: notes.map(n => ({ key: n.key, title: String(safe(() => n.getNoteTitle(), "")).slice(0, 100),
                                      own: safe(() => n.getTags(), []).some(t => t.tag === ScholiumToggle.tag),
                                      characters: plain(safe(() => n.getNote(), "")).length, modified: String(n.dateModified || "").slice(0, 10) })),
             profile: job.profile || null };
  },

  // what an annotation's agent reads before it writes, for its prompt (materialLines), so that it writes in its first
  // answers: { files: [{ path, text }] (the skill's description, the profile, paper.json and the templates), skill (its
  // folder), parts (inParts), text (the main text, questionText; null when it is too long) }. null without the skill's own files: the agent
  // then reads them as the skill says
  async annotationMaterial(job) {
    const p = job.pre;
    if (!p || !p.status || !p.script || job.resume) return null;
    const skill = job.skill ? job.skill.dir : PathUtils.parent(PathUtils.parent(p.script)), at = (...parts) => PathUtils.join(skill, ...parts);
    const paths = [at("SKILL.md"), at("examples", "config.template.json"), at("examples", "reading_note.template.html"),
                   this.zh() ? at("references", "style-zh.md") : null, this.paperPath(this.keyOf(job.att)), job.profile];
    const files = [];
    for (const path of paths.filter(Boolean)) {
      try {
        const text = (await IOUtils.readUTF8(path)).replace(/\r\n?/g, "\n").trimEnd();
        files.push({ path, text: files.length ? text : text.replace(/^---\n[\s\S]*?\n---\n+/, "") });   // SKILL.md without its front matter
      } catch (e) {
        this.log("not read for the prompt: " + path + ": " + e);
        if (!files.length) return null;
      }
    }
    // whether this copy of the skill's script takes an annotation in parts (parts.js): one of an earlier version does not
    const parts = await IOUtils.readUTF8(p.script).then(s => s.includes("preview_of"), () => false);
    return { files, skill, parts, text: await this.questionText(job, true) };
  },

  // an annotation's first steps, taken by the plugin before the agent starts: the paper's record, read from Zotero
  // (paperRecord); `extract` within PRE_EXTRACT_MS and, when there is a profile, which may ask to follow earlier
  // annotations, `samples` within PRE_SAMPLES_MS, by the script the agent runs (skillFor, preRunner).
  // { status (the record as JSON), samples (JSON), lines (of sentences.txt), main, parts, script }; { scanned } for a PDF
  // without a text layer; { cancelled } after ■; null when extract failed, and the agent runs it itself. The live line says
  // the PDF is read
  async preRun(job, ctx) {
    const script = job.scriptRun && job.scriptRun.command && job.skill ? job.skill.script : null;
    if (!script) {
      await this.preFailed(ctx, job.scriptRun && job.scriptRun.command ? "skill" : "python", null);
      return null;
    }
    const key = this.keyOf(job.att), running = ctx.running;
    const run = this.preRunner(job, ctx, script, await this.agentEnv(job.agent === "codex", job.home));
    running.preRun = true;
    this.refresh();
    this.settleRun(running);
    try {
      this.advance(ctx, "extract");   // the agent's steps go on after it
      const extract = await this.preExtract(run, ctx, key, this.PRE_EXTRACT_MS);
      if (!extract || extract.cancelled || extract.scanned) return extract;
      const samples = job.profile ? await this.preSamples(run, job, ctx) : null;
      if (ctx.current && ctx.current.cancelled) return { cancelled: true };
      return Object.assign({ status: JSON.stringify(this.paperRecord(job)), lines: extract.lines, script },
                           "foreign" in extract ? { foreign: extract.foreign } : {}, extract.main ? { main: extract.main } : {}, extract.parts ? { parts: extract.parts } : {}, samples ? { samples } : {});
    } catch (e) {
      await this.preFailed(ctx, "extract", { out: String(e) });
      return null;
    } finally {
      running.preRun = false;
      this.refresh();
      this.settleRun(running);
    }
  },

  TEXT_RULES: 3,               // of the script (its TEXT_RULES)
  extractedNow: new Set(),     // the papers whose text was made this session, by whichever script there is, or could not be

  // whether a paper's sentences.txt is of its PDF as it is now (index: loadCitations with the PDF): "current", "older" when an
  // earlier version made it, whose sentences are told less well, or null
  async textThere(key, index, txt) {
    if (!index || !index.textHash || index.textHash !== await this.fileHash(txt).catch(() => null)) return null;
    return index.rules >= this.TEXT_RULES || this.extractedNow.has(key) ? "current" : "older";
  },

  // a question's first step, run by the plugin before the agent starts as preRun runs it, also with another agent's copy of
  // the skill's script (questionScript): `extract` of each of its papers
  // without a matching text and index, the paper shown first, one after the other, all within PRE_EXTRACT_MS.
  // `status` is left to the agent: a question needs the paper's record (authors, venue, notes) only now and then. { lines,
  // script } when the paper shown was extracted; { scanned } when it has no text layer (its other papers are extracted all
  // the same, and the agent is told it is a scan); { cancelled } after ■; null
  // otherwise, and the agent runs extract itself. Each other paper's entry of job.paperFiles says whether its
  // sentences.txt is there (sentences) or it has no text layer (scanned)
  async preRunQuestion(job, ctx) {
    const key = this.keyOf(job.att), running = ctx.running;
    const papers = [];
    job.staleText = job.textReady = job.sameText = false;
    for (const f of [null, ...(job.paperFiles || [])]) {
      if (f && f.missing) continue;
      const k = f ? f.key : key, txt = PathUtils.join(this.outDir(k), "sentences.txt");
      const exists = await this.exists(txt);
      const under = this.extracting.get(k);
      // a session that goes on without a text extracts none, unless the PDF that could not be read is another file now
      const changed = !f && (job.pdfChanged || (!!job.unread && job.unread !== (await this.pdfStamp(job.path))));
      if (job.resume && !exists && !changed && !(under && !under.ahead)) continue;
      if (exists) {   // also while it is made anew: when that fails, the one that is there serves
        const index = await this.loadCitations(k, null, f ? f.pdf : job.path, f ? null : job.pdfHash);
        const there = await this.textThere(k, index, txt);
        if (there) {   // an older one serves when it cannot be made anew
          if (f) f.sentences = true;
          else job.textReady = true;
          if (there === "current" && !this.extracting.has(k)) continue;
        }
        // written by an earlier version, or for a part of the pages, from the same PDF: made anew, but a session that goes on
        // has read it, and the numbers it knows stay good (keep_numbers)
        if (!f && job.resume && index && index.pdfHash) job.sameText = true;
      }
      (f || job).staleText = exists && !(f ? f.sentences : job.textReady);
      papers.push(f);
    }
    const script = papers.length && job.scriptRun && job.scriptRun.command ? (job.skill ? job.skill.script : await this.questionScript(job)) : null;
    if (!script || !this.alive(running)) return null;
    const run = this.preRunner(job, ctx, script, await this.agentEnv(job.agent === "codex", job.home));
    const until = Date.now() + this.PRE_EXTRACT_MS;
    let pre = null;
    running.preRun = true;
    this.refresh();
    this.settleRun(running);
    try {
      for (const f of papers) {
        const left = until - Date.now();
        if (left < 1000 || running.stopAsked || !this.alive(running)) break;   // the rest are the agent's
        const done = await this.preExtract(run, ctx, f ? f.key : key, left, f ? f.pdf : job.path);
        if (done && done.cancelled) return done;
        if (f) Object.assign(f, done && done.lines >= 0 ? { sentences: true } : done && done.scanned ? { scanned: true, why: done.why } : {});
        else if (done && done.scanned) pre = { scanned: true, why: done.why };
        else if (done) pre = { lines: done.lines, script };
      }
      return pre;
    } catch (e) {
      await this.preFailed(ctx, "extract", { out: String(e) });
      return pre;
    } finally {
      running.preRun = false;
      this.refresh();
      this.settleRun(running);
    }
  },

  // a PDF as it is now, to tell that the user replaced it
  async pdfStamp(path) {
    try { const s = await IOUtils.stat(path); return `${s.size}|${s.lastModified}`; } catch (e) { return ""; }
  },

  // a scanned PDF found by the pre-run: the run ends as an agent's does that found it, with the card that says so
  scannedEnd(ctx) {
    ctx.current = { key: ctx.key, proc: null, cancelled: false };
    ctx.exitCode = 0;
    ctx.missing = (ctx.job.pre && ctx.job.pre.why) || "noTextLayer";
    ctx.result = { type: "result", subtype: "success", is_error: false, result: this.text(ctx.missing), num_turns: 0 };
  },

  // the skill's script refuses --accept user_edit and cleanup_other unless the user clicked the current report's action
  // for those annotations and notes (heldBack), or by Annotate again, for
  // the tool's annotations that its deletion first left (taskPrompt's one exception). { kind: [keys] }
  confirmedFor(job, key) {
    const kinds = {};
    if (job.annotate && job.own > 0) kinds.cleanup_other = job.att.getAnnotations().filter(a => ScholiumToggle.isOwn(a)).map(a => a.key);
    const held = job.conv ? this.heldBack.get(`${key}/${job.conv}`) : null;
    const confirmation = job.confirmation;
    if (held && confirmation && held.confirmation === confirmation && confirmation.held === held
        && confirmation.keys === JSON.stringify(held.keys) && confirmation.job === job
        && confirmation.key === key && confirmation.conv === job.conv && confirmation.kind === (job.kind || "chat")
        && job.say && !job.compact && !job.annotate
        && (job.sentSeq || 0) > held.seq) {
      for (const [kind, keys] of Object.entries(held.keys)) kinds[kind] = [...new Set((kinds[kind] || []).concat(keys))];
      job.confirmedHeld = held;
    }
    return kinds;
  },

  // what a conversation's runs hold back, one file per conversation: runs of a paper at once do not share it
  heldPath(key, conv = null) { return PathUtils.join(this.outDir(key), conv ? `held_back-${conv}.json` : "held_back.json"); },

  // What the script held back belongs to this report. A button can approve it once, and new ordinary words discard it.
  async keepHeld(ctx) {
    const { job, key } = ctx;
    let held = null;
    const path = this.heldPath(key, job.conv);
    if (await this.exists(path)) {
      try { held = JSON.parse(await IOUtils.readUTF8(path)); } catch (e) {}
      await IOUtils.remove(path, { ignoreAbsent: true }).catch(() => {});
    }
    const keys = {};
    for (const kind of ["user_edit", "cleanup_other"]) {
      const list = held && Array.isArray(held[kind]) ? held[kind].filter(k => typeof k === "string" && k) : [];
      if (list.length) keys[kind] = list;
    }
    const at = `${key}/${job.conv}`;
    if (job.conv && Object.keys(keys).length) this.heldBack.set(at, { keys, seq: this.sendSeq });
    else if (job.confirmedHeld && this.heldBack.get(at) === job.confirmedHeld) this.heldBack.delete(at);
  },
});
