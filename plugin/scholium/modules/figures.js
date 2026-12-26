// ScholiumRunner, continued: the paper's figures and tables as images for a question, so that the agent looks at a figure it is
// asked about instead of guessing from its caption: those the question names before the agent starts, the others meanwhile

Object.assign(ScholiumRunner, {
  FIGURE_MS: 15000,      // the longest a question waits for the images of the figures it names
  FIGURES_NAMED: 3,      // how many of those
  FIGURES_LISTED: 40,    // how many the prompt lists

  // a figure or table as users name it, in any case and with or without a space: the word, then a number or several (Figs.
  // 1 and 2, 图1和2, 图 2-4); 图 and 表 not as the end of another word (意图, 代表)
  FIGURE_NAMES: new RegExp("(?:(?<![\\p{L}\\d])(fig(?:ure|ura)?s?|abb(?:ildung(?:en)?)?|рис(?:ун\\p{L}+)?|tab(?:le|elle|leau|la|ela|ellen|leaux)?s?|табл(?:иц\\p{L}*)?)\\.?"
                           + "|(?<![意试試企])([图圖図]|그림)|(?<![代发發外])(表|표))"
                           + "\\s*((?:[a-z]\\.?)?\\d+(?:\\.\\d+)?|[ivx]{1,5}(?![\\p{L}]))(?:\\s?[a-h](?![\\p{L}]|\\s*\\d))?"
                           + "((?:\\s*(?:,|、|，|&|~|-|–|and|und|et|or|to|bis|和|与|與|及|至|到|と|и|y|e)\\s*[a-z]?\\d+(?:\\.\\d+)?(?:[a-h](?![\\p{L}]))?)*)", "giu"),

  // words that a question about a picture has, also without its number ("I don't understand this figure"). Not 意图, 图像编码
  // or 图神经网络, "figure out", an abbreviation, a risk (риски)
  FIGURE_WORDS: new RegExp("(?<![意試试企]|计算|計算)[图圖](?![像象灵靈书書谱譜神结結网網论論卷数數模层層])|図|[这這那上下此]张?表|表[格中里]|(?<!椭圆)曲线|(?<!橢圓)曲線|[横橫纵縱]坐标|[橫縱]座標|坐标轴|座標軸|[横橫纵縱]轴|[橫縱]軸"
                           + "|\\bfigures?\\b(?!\\s+(?:\\w+\\s+)?out\\b)|\\bfigs?\\.|\\btables?\\b|\\bplots?\\b|\\bcharts?\\b|\\bcurves?\\b|\\bdiagrams?\\b|\\b[xy][ -]axis\\b|\\bax[ei]s\\b"
                           + "|グラフ|그림|그래프|도표|\\bAbb\\.|\\bAbbildung|\\bTabelle|\\bDiagramm|\\bKurve|(?<![а-я])рисун|(?<![а-я])рис\\.|(?<![а-я])график|(?<![а-я])таблиц|(?<![а-я])диаграмм"
                           + "|\\bgráfic|\\bfigura|\\btabla|\\btabela|\\bcourbe|\\btableau|\\bgraphique|\\bcurva", "i"),

  // sentences.json's figures and tables that have a place, with the image file `scholium figures` writes for each: a label that
  // repeats has its page in the name (figure_files in the script)
  figureList(figures, sentences = null) {
    const out = [], seen = new Set();
    for (const f of Array.isArray(figures) ? figures : []) {
      if (!f || !Array.isArray(f.rect) || !(f.page > 0) || typeof f.number !== "string" || !["figure", "table"].includes(f.kind)) continue;
      let name = `${f.kind}-${f.number}`.replace(/[^A-Za-z0-9.]+/g, "-").replace(/^[-.]+|[-.]+$/g, "").toLowerCase();
      if (seen.has(name)) name += `-p${f.page}`;
      if (seen.has(name)) continue;
      seen.add(name);
      out.push({ label: `${f.kind === "table" ? "Table" : "Figure"} ${f.number}`, key: this.figureKey(f.kind, f.number), page: f.page, file: name + ".png" });
    }
    // a figure whose first caption stands on an earlier page than its first place here, as one on a rotated page that extract
    // passed over: the label alone does not tell which is meant
    const first = new Map();
    for (const s of sentences ? sentences.values() : []) {
      const key = this.captionKey(s.text);
      if (key && !(first.get(key) <= s.page)) first.set(key, s.page);
    }
    for (const f of out) if (first.get(f.key) < f.page && !out.some(o => o.key === f.key && o.page <= first.get(f.key))) f.unsure = first.get(f.key);
    return out;
  },

  // those of a list that some words name (图 2, fig. 3a, Table II, Figs. 1 and 2, 图 2-4), the first place of each
  figuresNamed(words, list) {
    const keys = [], text = String(words || "").replace(/[*_]+/g, " ");
    for (const m of text.matchAll(this.FIGURE_NAMES)) {
      const kind = m[3] || /^(?:tab|табл)/i.test(m[1] || "") ? "table" : "figure";
      const before = text.slice(Math.max(0, m.index - 48), m.index), first = this.moreFigures(before, m[4]);
      // 图 2-3 is a figure of a thesis when the paper has one of that number, else two figures
      const pair = /^\s*[-–]\s*(\d+)/.exec(m[5] || ""), one = pair && this.figureKey(kind, `${first}-${pair[1]}`);
      if (one && list.some(f => f.key === one)) { keys.push(one); continue; }
      const numbers = [first];
      for (const n of m[5].matchAll(/([^\d.]*?)((?:(?<![a-z])[a-z])?\d+(?:\.\d+)?)/gi)) {
        let next = this.moreFigures(before, n[2]);
        if (/[-–~至到]|\bto\b|\bbis\b/i.test(n[1])) {
          const from = /^([a-z]?)(\d+)$/i.exec(numbers[numbers.length - 1]);
          const to = /^([a-z]?)(\d+)$/i.exec(next);
          if (from && to && (!to[1] || from[1].toUpperCase() === to[1].toUpperCase())) {
            for (let i = Number(from[2]) + 1; i < Number(to[2]) && numbers.length < 10; i++) numbers.push(from[1] + i);
            next = from[1] + to[2];
          }
        }
        numbers.push(next);
      }
      keys.push(...numbers.map(n => this.figureKey(kind, n)));
    }
    return [...new Set(keys)].map(k => list.find(f => f.key === k)).filter(f => f && !f.unsure).slice(0, this.FIGURES_NAMED);
  },

  // the figures for a question's prompt: { dir, list, about (the words are about a picture), ready: [{ label, path }] (the
  // named ones, whose images were drawn or looked at now), several (the question has other papers too, whose figures
  // these are not) }; { cancelled } after ■; null for a paper without any, or with a copy of the skill that draws none
  async questionFigures(job, ctx) {
    const key = this.keyOf(job.att), out = this.outDir(key), dir = PathUtils.join(out, "figures");
    try {
      // The question just verified the text and its index. A paper with no images needs no second PDF read.
      const checked = this.citations.get(key);
      if (job.textReady && !job.pre && job.pdfHash && checked?.pdfHash === job.pdfHash && !checked.listed.length) return null;
      const index = await this.loadCitations(key, null, job.path);
      const list = (index && index.listed) || [];
      if (!list.length || !job.scriptRun || !job.scriptRun.command) return null;
      const script = job.skill ? job.skill.script : await this.questionScript(job);
      if (!script || !(await IOUtils.readUTF8(script).then(s => s.includes("def figures_main"), () => false))) return null;
      const question = job.say + (job.steered || "");
      const words = [job.quote && job.quote.text, question].filter(Boolean).join("\n");
      const several = (job.paperFiles || []).length > 0;
      const named = this.figuresNamed(words, list), about = named.length > 0 || this.FIGURE_WORDS.test(question) || question.search(this.FIGURE_NAMES) >= 0;
      const args = ["figures", "--config", this.paperPath(key), "--sentences", PathUtils.join(out, "sentences.json"), "--out", dir];
      const env = await this.agentEnv(job.agent === "codex", job.home);
      // the script knows which images are of this PDF and these places: it is asked also when they are there, unless it drew
      // them all in this session
      const ready = [], stamp = index.pdfHash + "|" + (index.stamp || ""), had = this.figuresDrawn.get(key);
      const add = async () => {
        const mark = await IOUtils.readUTF8(PathUtils.join(dir, "pdf.sha256")).catch(() => "");
        if (mark.trim().split(/\s+/, 1)[0] !== index.pdfHash) return;
        for (const f of named) {
          const path = PathUtils.join(dir, f.file);
          if (await this.exists(path)) ready.push({ label: f.label, path });
        }
      };
      if (!several && named.length && had?.done && had.hash === stamp) await add();
      if (named.length > ready.length && !several) {
        ready.length = 0;
        const r = await this.preRunner(job, ctx, script, env)(args.concat(named.flatMap(f => ["--only", f.label])), this.FIGURE_MS, out, { stderr: "stdout" });
        if (!r || (ctx.current && ctx.current.cancelled)) return { cancelled: true };
        if (r.late || r.exitCode !== 0) await this.preFailed(ctx, "figures", r);
        else await add();
      }
      this.drawFigures(key, stamp, { command: job.scriptRun.command, arguments: job.scriptRun.prefix.concat([script], args), workdir: out }, env);
      return { dir, list, about, ready, several, unavailable: !several && named.length > ready.length };
    } catch (e) {
      this.log("figures not prepared: " + e);
      return null;
    }
  },

  // all images of a paper, once a session for a PDF and its extract (hash), while the agent works: a later question about one
  // finds it
  drawFigures(key, hash, call, env) {
    const had = this.figuresDrawn.get(key);
    if (had && had.hash === hash) return;
    try { if (had && had.proc) had.proc.kill(); } catch (e) {}
    const drawing = { hash, proc: null };
    this.figuresDrawn.set(key, drawing);
    (async () => {
      drawing.proc = await this.subprocess().call(Object.assign({}, call, env));
      const r = await this.readOutput(drawing.proc, this.PRE_EXTRACT_MS);
      if (r.late || r.exitCode !== 0) throw new Error(`exit code ${r.exitCode}`);
      drawing.done = true;
    })().catch(e => {
      this.log("figures not drawn: " + e);
      if (this.figuresDrawn.get(key) === drawing) this.figuresDrawn.delete(key);
    }).finally(() => { drawing.proc = null; });
  },

  // the prompt's lines on them: of a session's first question the whole list, of a later one only when it is about a picture
  figureLines(job, first = true) {
    const f = job.figures;
    if (!f || !f.list || (!first && !f.about)) return [];
    if (f.unavailable) return [this.zh()
      ? "未能核对这篇论文的图和表的图片。请直接查看当前 PDF，不要读取或贴出缓存的图片。无法查看时说明限制，不要猜测图中数据。"
      : "Images of the figures and tables could not be verified. Check the current PDF directly. Do not read or embed cached images. If you cannot see the figure, say so and do not guess at its data."];
    const zh = this.zh(), codex = job.agent === "codex", names = f.ready.map(r => r.label).join(zh ? "、" : ", ");
    const list = f.list.slice(0, this.FIGURES_LISTED).map(x => (zh ? `${x.label}（p.${x.page}${x.unsure ? `；p.${x.unsure} 的那张没有图片` : ""}）${x.file}`
                                                                  : `${x.label} (p.${x.page}${x.unsure ? `; the one on p.${x.unsure} has no image` : ""}) ${x.file}`)).join(zh ? "；" : "; ");
    const files = f.ready.map(r => r.path).join(zh ? "、" : ", ");
    return [zh
      ? `图和表的图片（从 PDF 裁出，带图注）在 ${f.dir}：${list}。`
        + (f.ready.length ? (codex ? `用户问到的 ${names} 已附在这条消息里，先看图再回答。` : `用户问到 ${names}：先用 Read 打开 ${files}，看过再回答。`)
           : f.about ? "这个问题和图表有关：先打开对应的图片，看过再回答。" : "问题涉及某张图或表时，先打开它的图片，看过再回答。")
        + (f.several ? "这些只是当前这篇论文的图；问到其他论文的图时不要用它们，也不要弄混。" : "")
        + "按图里实际画的内容讲，并和图注、正文对照；图里读不出的数值就说读不出，不要编造示意数据。"
        + `用户问有没有某张图、或要你解释某张图时，把它贴在讲解前面：![Figure 2](<${PathUtils.join(f.dir, "figure-2.png")}>) 这种格式。`
      : `Images of the figures and tables (cut from the PDF, with their captions) are in ${f.dir}: ${list}. `
        + (f.ready.length ? (codex ? `${names}, which the user asks about, ${f.ready.length > 1 ? "are" : "is"} attached to this message: look before you answer. `
                                   : `The user asks about ${names}: open ${files} with Read before you answer. `)
           : f.about ? "This question is about a picture: open its image and look before you answer. " : "When a question is about a figure or table, open its image and look before you answer. ")
        + (f.several ? "They are the figures of the paper shown only: do not take them for another paper's. " : "")
        + "Explain what is drawn there, checked against the caption and the text; say so when a value cannot be read off, and never make up sample data. "
        + `When the user asks whether there is such a figure, or to explain one, put it before the explanation, as ![Figure 2](<${PathUtils.join(f.dir, "figure-2.png")}>).`];
  },
});
