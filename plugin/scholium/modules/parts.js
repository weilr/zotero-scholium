// ScholiumRunner, continued: an annotation in parts. The agent writes the highlights and margin notes of a long paper as several
// files, one after the other; the plugin puts each into the PDF as soon as it is written, while the agent writes the next.
// The agent's own --apply of the whole configuration at the end checks everything, keeps what is there, corrects it and adds
// the rest, so that a part that could not be shown costs nothing

Object.assign(ScholiumRunner, {
  PARTS_FROM: 24000,    // the main text, in characters of English (textSize), from which an annotation is written in parts
  PART_MS: 60000,       // the longest one showing of the parts may take

  // whether this annotation is written in parts: a whole new one of a paper without annotations of the tool, whose text is
  // in the prompt and long enough for the wait to matter, with a copy of the skill that knows parts
  inParts(job) {
    const m = job.material;
    return !!(job.annotate && !job.resume && !job.own && m && m.parts && m.text && job.pre && job.pre.script && job.scriptRun && job.scriptRun.command
              && this.textSize(m.text.text) >= this.PARTS_FROM);
  },

  // what an annotation keeps over its runs (a pause for a limit, an update, the continuation of unwritten): whether it is
  // a whole one without extra instructions (whole), the script that shows its parts (partsScript), how many are shown
  // (shown), and that its agent wrote its own configuration (wroteSet)
  settleParts(job, running) {
    job.parts = this.inParts(job);
    if (job.material) job.whole = !job.extra && !job.steered;
    if (job.parts) job.partsScript = job.pre.script;
    else if (job.resume && job.partsScript && running.annotation && !job.say && !job.wroteSet && job.scriptRun && job.scriptRun.command) job.parts = true;
    running.shown = job.shown || 0;
  },

  // the name of a conversation's configuration without its extension; its parts add -1, -2, ...
  configStem(conv) { return conv ? `config-${conv}` : "config"; },

  // a JSON text the agent wrote, read through the slips the skill's script reads through too (mended_json): a comma too many
  // or missing between entries, and a backslash that is no escape
  agentsJSON(text) {
    text = String(text).replace(/^\ufeff/, "");
    const parts = text.split(/("(?:[^"\\]|\\[\s\S])*(?:"|$))/), open = [];
    parts.forEach((s, i) => {   // a name twice in one entry: two that ran together, of which one would be lost
      if (!(i % 2)) { for (const c of s) { if (c === "{" || c === "[") open.push(c === "{" ? new Set() : null); else if (c === "}" || c === "]") open.pop(); } return; }
      const names = open[open.length - 1];
      if (!names || !/^\s*:/.test(parts[i + 1] || "")) return;
      if (names.has(s)) throw new SyntaxError("a name twice in one entry");
      names.add(s);
    });
    try { return JSON.parse(text); } catch (e) {}
    return JSON.parse(parts.map((s, i) => {
      if (i % 2 && i > 2 && parts[i - 1].trim() === ":" && /^"(?:pdf|out_dir|sentences|note_html|data_dir)"$/.test(parts[i - 2]) && /^"(?:[A-Za-z]:\\[^\\"]|\\\\[^\\"])/.test(s)) return s.replace(/\\+/g, (m, at) => "\\".repeat(at === 1 ? 4 : 2));   // a path with single backslashes
      if (i % 2) return s.replace(/\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4})|\\/g, m => (m.length > 1 ? m : "\\\\")).replace(/\n/g, "\\n").replace(/\r/g, "").replace(/\t/g, "\\t");
      s = s.replace(/,(\s*,)+/g, ",").replace(/,(\s*[}\]])/g, "$1").replace(/([}\]])(\s*)(?=[{[])/g, "$1,$2");
      return i > 0 && i < parts.length - 1 && /^\s+$|[}\]]\s*$/.test(s) ? s.replace(/\s*$/, m => "," + m) : s;
    }).join(""));
  },

  // the agent wrote a file: a part of its annotation, with its text when the event has it, is shown
  async partWritten(ctx, path, text = null) {
    const { job, running } = ctx;
    if (!job.parts || running.partsOver) return;
    const name = String(path || "").split(/[\\/]/).pop(), stem = this.configStem(job.conv) + "-";
    const n = name.startsWith(stem) ? Number((/^(\d+)\.json$/.exec(name.slice(stem.length)) || [])[1]) : 0;
    if (!n) return;
    let part = null;
    try { part = this.agentsJSON(text === null ? await IOUtils.readUTF8(PathUtils.join(this.outDir(ctx.key), name)) : text); } catch (e) { return; }
    if (!part || typeof part !== "object") return;
    const list = k => (Array.isArray(part[k]) ? part[k] : []);
    if (!list("highlights").length && !list("summaries").length) return;
    if (!ctx.parts) ctx.parts = new Map();
    ctx.parts.set(n, { highlights: list("highlights"), summaries: list("summaries") });
    ctx.partsNew = true;
    if (!ctx.showing) ctx.showing = this.showParts(ctx).finally(() => { ctx.showing = null; });
  },

  // the parts written before those this run saw (before a pause), from their files
  async earlierParts(ctx) {
    const top = Math.max(...ctx.parts.keys()), name = this.configStem(ctx.job.conv);
    for (let n = 1; n < top; n++) {
      if (ctx.parts.has(n)) continue;
      try {
        const part = this.agentsJSON(await IOUtils.readUTF8(PathUtils.join(this.outDir(ctx.key), `${name}-${n}.json`)));
        const list = k => (Array.isArray(part[k]) ? part[k] : []);
        ctx.parts.set(n, { highlights: list("highlights"), summaries: list("summaries") });
      } catch (e) {}
    }
  },

  // the parts there are, shown one time after the other until none is new: a configuration of the plugin's own, recorded as
  // the agent's (preview_of), with which the tool touches only what these showings wrote. The first that fails is the last:
  // the agent's --apply writes them
  async showParts(ctx) {
    const { job, running, key } = ctx;
    const out = this.outDir(key), file = n => PathUtils.join(out, n), name = this.configStem(job.conv);
    try {
      while (ctx.partsNew && !this.partsDone(ctx)) {
        ctx.partsNew = false;
        await this.earlierParts(ctx);
        const parts = [...ctx.parts].sort((a, b) => a[0] - b[0]).map(([, p]) => p);
        const paper = JSON.parse(await IOUtils.readUTF8(this.paperPath(key)));
        const config = file(`preview-${name}.json`);
        await IOUtils.writeUTF8(config, JSON.stringify(Object.assign({}, paper, {
          highlights: parts.flatMap(p => p.highlights), summaries: parts.flatMap(p => p.summaries), sentences: file("sentences.json"),
          preview_of: file(name + ".json") })), { tmpPath: config + ".tmp" });
        const env = await this.agentEnv(job.agent === "codex", job.home);
        env.environment.SCHOLIUM_PLUGIN_RUN = "1";   // what the user did not confirm stays (user_edit, cleanup_other)
        if (this.partsDone(ctx)) return;
        const proc = await this.subprocess().call(Object.assign({ command: job.scriptRun.command, workdir: out,
          arguments: job.scriptRun.prefix.concat([job.partsScript, "--config", config, "--apply", "--allow-missed", "--allow-warnings"]) }, env));
        running.partsProc = proc;
        if (this.partsStopped(ctx)) { try { proc.kill(); } catch (e) {} }
        const r = await this.readOutput(proc, this.PART_MS);
        running.partsProc = null;
        let report = null;
        try { report = JSON.parse(r.out); } catch (e) {}
        if (this.partsStopped(ctx)) return;
        if (report && report.superseded) { running.partsOver = true; return; }   // the agent's own --apply was first
        if (!report || report.applied !== true) {
          running.partsOver = true;
          await this.preFailed(ctx, "parts", Object.assign({}, r, report ? { out: String(report.apply_error || "not applied") } : {}));
          return;
        }
        running.shown = job.shown = ["highlights", "underlines", "margin_texts", "sticky_notes"].reduce((sum, k) => sum + (Number(report[k]) || 0), 0);
        this.settleRun(running);
        this.refresh();
        await ScholiumToggle.showOnce();
      }
    } catch (e) {
      running.partsOver = true;
      running.partsProc = null;
      await this.preFailed(ctx, "parts", { out: String(e) });
    }
  },

  partsStopped(ctx) { return ctx.running.stopAsked || !this.alive(ctx.running) || !!(ctx.current && ctx.current.cancelled); },
  partsDone(ctx) { return ctx.running.partsOver || this.partsStopped(ctx); },

  // the agent writes the whole set itself now, or the run is over: no part is shown after it. One being shown ends first
  // (the tool writes one at a time, and refuses one that comes after the whole set), and is killed at ■ or when the run
  // failed (broken)
  async endParts(ctx, broken = false) {
    const { running } = ctx;
    running.partsOver = true;
    if (!ctx.showing) return;
    if (running.partsProc && (broken || this.partsStopped(ctx))) { try { running.partsProc.kill(); } catch (e) {} }
    await ctx.showing.catch(() => {});
  },

  // whether a run of an annotation ended without having written its own configuration, and not for a reason of its own:
  // changes the user has to confirm, or something missing on the computer
  openEnded(ctx) {
    const { job, running } = ctx;
    return !!(running.annotation && !job.say && !job.asked && !job.compact && ctx.session && !job.wroteSet && !ctx.missing
              && !this.heldBack.has(`${ctx.key}/${job.conv}`));
  },

  // such a one, as of an agent that stops early, is told to go on, once; not one with extra instructions of which nothing
  // is shown: they may have asked for something else
  unwritten(ctx) { return this.openEnded(ctx) && !ctx.job.unfinished && !!(ctx.job.whole || ctx.job.shown); },

  // and one that ends so again with parts in the PDF is no finished annotation
  halfDone(ctx) { return this.openEnded(ctx) && ctx.job.shown > 0; },

  // whether a command that wrote gave the agent's own configuration: paper.json, which is the plugin's, holds no entries
  ownConfig(config) { return String(config || "").split(/[\\/]/).pop() !== "paper.json"; },

  // the message that tells it
  unfinishedPrompt(job) {
    const name = this.configStem(job.conv), parts = job.unfinished.parts;
    return this.zh()
      ? `批注还没有完成：还没有对你的配置 ${name}.json 成功运行 --apply。接着做完，规则不变：`
        + (parts ? "把正文还没标的部分写成接下来的几份（写好的份不用重写），" : "把高亮和页边批注写全，")
        + `写好阅读笔记和配置${parts ? "（用 parts 列出所有份）" : ""}，再对它运行 --apply。确实写不了时，用一句话说明原因。`
      : `The annotation is not finished: --apply has not succeeded on your configuration ${name}.json yet. Finish it; the rules are unchanged: `
        + (parts ? "write what is still missing of the main text as the next parts (those written stay as they are), " : "write all highlights and margin notes, ")
        + `then the reading note and the configuration${parts ? " (its parts names all of them)" : ""}, and run --apply on it. If it really cannot be written, say why in one sentence.`;
  },

  // the prompt's lines on the parts
  partsLines(job) {
    if (!job.parts) return [];
    const name = this.configStem(job.conv), out = this.outDir(this.keyOf(job.att));
    const one = `${name}-1.json`, two = `${name}-2.json`;
    return [this.zh()
      ? `高亮和页边批注分份写，让它们尽早出现在 PDF 里：按正文顺序分成几份，每份约 12–15 条高亮，连同这几页的页边批注，写成 ${out} 里的一个文件 ${one}、${two}……。`
        + "每份是一个 JSON 对象，只有 highlights 和 summaries 两个列表。份数随内容定，标多少仍按技能和画像的标准，不为凑满一份多标。写完一份就写下一份，插件会自动把写好的显示在 PDF 里，不要为单份运行 --apply。"
        + "不要先把全部批注或译文想好再动笔：定下第一份那几页要标的句子就写出来，再看下一份；译文直接写进文件，不要先在思考里写一遍。"
        + `全部写完后，再写阅读笔记和配置 ${name}.json：配置里用 "parts": ["${one}", "${two}", …] 列出所有份，不再重复 highlights 和 summaries，不设 cleanup；`
        + "然后对这份配置运行 --apply，它检查并写入全部内容（这一步不能省）。报告要改哪一条，就改它所在的那一份，再运行 --apply。"
      : `Write the highlights and margin notes in parts, so that they appear in the PDF early: in the paper's order, about 12-15 highlights a part with the margin notes of the same pages, each part a file of its own in ${out}: ${one}, ${two}, ... `
        + "A part is a JSON object with only the lists highlights and summaries. The content decides how many parts there are; the skill and the profile decide what is worth a highlight, never the size of a part. Write one after the other; the plugin shows each in the PDF by itself, so do not run --apply for a part. "
        + "Do not work out all entries or translations before you write: choose the sentences of the first part's pages, write that part, then turn to the next; write the translations straight into the file, not first in your thoughts. "
        + `When all are written, write the reading note and the configuration ${name}.json, which names all parts ("parts": ["${one}", "${two}", ...]), does not repeat highlights and summaries and has no cleanup; `
        + "then run --apply on it: it checks and writes the whole set, and must not be left out. To correct an entry the report names, edit its part and run --apply again."];
  },
});
