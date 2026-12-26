// ScholiumRunner, continued: a problem's report: the setup check, the versions and the last failures as text without the
// user's folders, for the bug report's form on GitHub

Object.assign(ScholiumRunner, {
  ISSUES: "https://github.com/weilr/zotero-scholium/issues/new",
  REDACT_MAX: 8000,   // how much of a text is looked through
  REPORT_DAYS: 14,   // how old a conversation's log may be for its failures to be reported
  REPORT_LOGS: 20,   // the logs looked through, the newest
  REPORT_MAX: 5,     // the failures given, the newest

  // a text for others to read: the data directory and the user's home folder by their names, without a PDF's path (it names
  // the paper), a stored file's name, logins in addresses, mail addresses, and what looks like a key or follows its name.
  // Rather a word too many goes than one too few
  // names: what must not stay as well, as a paper's title and file name. Of a long text its beginning
  redacted(text, names = []) {
    const folder = path => {
      const parts = String(path || "").split(/[\\/]+/).filter(Boolean).map(p => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
      const root = /^[\\/]/.test(path);
      return parts.length > (root ? 0 : 1) ? new RegExp((root ? "(?<![\\\\/])[\\\\/]+" : "") + parts.join("[\\\\/]+") + "(?![\\w-]|\\.\\w)", "gi") : null;
    };
    let out = String(text || "").slice(0, this.REDACT_MAX).replace(/\\u([0-9a-f]{4})/gi, (m, hex) => String.fromCharCode(parseInt(hex, 16)));   // as JSON writes them
    // the longest first: a file's name has the title in it. A mark stands for them until the paths are done with
    const words = names.map(n => String(n || "").replace(/\.pdf$/i, "").trim()).filter(n => n.length >= 8).sort((a, b) => b.length - a.length);
    for (const name of words) out = out.split(name).join("\uE002");
    let data = "";
    try { data = Zotero.DataDirectory.dir; } catch (e) {}
    const folders = [[data, "<Zotero data>"], [this.home(), "~"]];
    for (const agent of this.AGENTS) for (const { name, dir } of this.configs(agent)) {
      folders.push([dir, "<config>"]);
      if (out.includes(name)) out = out.split(this.text("configMissing", name, dir)).join(this.text("configMissing", "<name>", "<config>"));
    }
    for (const [path, name] of folders.sort((a, b) => b[0].length - a[0].length)) {
      const re = folder(path);
      if (re) out = out.replace(re, name);
    }
    // a home folder written another way (a short name of Windows, another user's, a shell's /c/Users, the folder names of
    // Claude Code's projects), whose name may have spaces when the path goes on after it; a drive or a share with a name
    // A path can start at a drive letter or the first separator of a run. Trying every slash repeats the same search.
    out = out.replace(/(?:[A-Za-z]:|(?<![\\/])(?:[\\/]+(?:mnt[\\/]+)?[A-Za-z](?=[\\/]))?)[\\/]+(?:Users|home)[\\/]+(?:[^\\/"'<>|:\n]+(?=[\\/]|$)|[^\\/\s"'<>|:]+)/gi, "~")
      .replace(/(?:\b[A-Za-z]-|(?<![\w-]))-(?:Users|home)-[\w.-]+/gi, "<project>").replace(/\b(OneDrive - )[^\\/"'<>|\n]+/g, "$1<name>")
      .replace(/([\\/](?:media|Volumes)[\\/]+)[^\\/"'<>|:\n]+(?=[\\/])/g, "$1<name>").replace(/(^|[\s"'(=])[\\]{2,4}[^\\/\s"'<>|]+[\\]+[^\\/"'<>|\n]+(?=[\\])/g, "$1<share>");
    // a PDF by its name in Zotero's storage, elsewhere by its whole path (a folder may name it too) or, without one, with the
    // words before it back to a colon or a quotation mark (a name may have spaces, commas and brackets); a file of Zotero's
    // storage. No part of these patterns can match one text in two ways: a run of slashes would take them for ever
    if (/\.pdf\b|<PDF>/i.test(out)) {
      out = out.replace(/(\bstorage[\\/]+[^\\/"<>|\n]+[\\/]+)[^\\/"<>|\n]*?\.pdf\b/gi, "$1<PDF>")
        .replace(/(["'“‘])(?![^\n"”]{0,400}[\\/])[^\n"”]{0,400}?\.pdf(?=["'”’])/gi, "$1<PDF>")   // a name in quotes, whatever it has
        .replace(/(?:[A-Za-z]:|(?<![\\/]))(?:[\\/]+[^\\/"<>|\n:]+)*[\\/]+[^\\/"<>|\n:]*[^\\/"<>|\n:\s]\.pdf\b/gi, "<PDF>")
        .replace(/(^|[\\/"<>|\n]|: ?)([^\\/"<>|\n:]*[^\\/"<>|\n:\s])\.pdf\b/gi, (m, before, name) => before + (/^\s/.test(name) ? " " : "") + "<PDF>")
        .replace(/(?<![\\/])[\\/]+[^\\/"<>|\n:]+: ?<PDF>/g, "<PDF>");   // a name with a colon
    }
    out = out.replace(/(\bstorage[\\/]+[A-Z0-9]{8}[\\/]+)[^"<>|\n:]+/g, "$1<file>");
    // A header may carry several credentials. Signed URL parameters have no fixed names.
    out = out.replace(/(\b(?:cookie|authorization)[ \t]*[=:][ \t]*(?:(?:Bearer|Basic)[ \t]+)?)[^\r\n]+/gi, "$1<key>")
      .replace(/([?&#][\w.%~+-]+=)[^\s"'&#]+/g, "$1<key>");
    // Quoted values can contain spaces. In a second layer of JSON the closing quote is ambiguous, so drop the line's tail.
    out = out.replace(/((?:key|token|secret|passw(?:or)?d|pwd|authorization|cookie)\\*["']?(?:\s+(?:provided|given|used))?\s*[=:]\s*(?:(?:Bearer|Basic)\s+)?|--(?:api[-_]?key|token|secret|password)\s+)(\\+["'][^\r\n]*|"(?:\\.|[^"\\\r\n])*"?|'(?:\\.|[^'\\\r\n])*'?|[^\s"'&,;]+)/gi,
                      (m, label, value) => /^(?:expired|invalid|missing|required|rejected|revoked|unknown|none|null|undefined|not|is|was)\.?$/i.test(value) ? m : label + "<key>");
    // logins, mail addresses and keys by their shape
    return out.replace(/\uE002/g, "<title>").replace(/(:\/\/)[^\s\/"'<>]+@/g, "$1<login>@").replace(/(?<![\w.+-])[\w.+-]+@(?=[A-Za-z])[\w-]+(?:\.[\w-]+)*/g, "<mail>")
      .replace(/(\b(?:bearer|basic|x-api-key)\s+)[\w.~+\/=-]{8,}/gi, "$1<key>")
      .replace(/((?:api[-_]?key|token|secret|password)["']?\s+["']?)(?=[^\s"']*[\d_.+\/=-])[^\s"'<&,;]{8,}/gi, "$1<key>")
      .replace(/\b(?:sk|pk|rk|cr|sess|gsk|hf|ghp|gho|glpat|github_pat|xox[abp])[-_][\w*-]{8,}|\bAIza[\w-]{20,}|\bAKIA[A-Z0-9]{12,}|\b(?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{20,}\b|\beyJ[\w.-]{20,}|\b(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{32,}/g, "<key>");
  },

  // what names a paper: its title and its file's name
  paperNames(att) {
    const names = [];
    if (!att) return names;
    try { names.push(this.paperTitle(att)); } catch (e) {}
    try { names.push(att.attachmentFilename); } catch (e) {}
    return names.filter(Boolean);
  },

  // the failures of the last days that the logs keep, newest first: { at, agent, annotate, words (redacted before they are cut) };
  // one the user stopped is none
  async failures() {
    const logs = [];
    for (const dir of await this.children(PathUtils.join(this.root(), "papers"))) {
      for (const path of await this.children(PathUtils.join(dir, "conversations"))) {
        if (!/\.jsonl$/.test(path)) continue;
        try { logs.push({ path, dir, at: (await IOUtils.stat(path)).lastModified || 0 }); } catch (e) {}
      }
    }
    const since = Date.now() - this.REPORT_DAYS * 86400000, out = [];
    for (const log of logs.filter(l => l.at >= since).sort((a, b) => b.at - a.at).slice(0, this.REPORT_LOGS)) {
      let raw = "";
      try { raw = await IOUtils.readUTF8(log.path); } catch (e) { continue; }
      const annotate = /[\\/]annotate-[^\\/]*$/.test(log.path);
      const names = this.paperNames(this.attOfKey(PathUtils.filename ? PathUtils.filename(log.dir) : log.dir.split(/[\\/]/).pop()));
      let run = { at: log.at, agent: "" }, answer = "";
      for (const line of raw.split("\n")) {
        if (!/^\{"type":\s*"(?:scholium|result)"/.test(line)) continue;
        let e = null;
        try { e = JSON.parse(line); } catch (err) { continue; }
        if (e.subtype === "run" && e.at) { run = { at: e.at, agent: e.agent || "" }; answer = ""; }
        if (e.type === "result" && !e.is_error) answer = String(e.result || "");
        // the end of a run that had answered: an earlier version gave the answer's last line as what failed
        const why = e.subtype === "end" && !(e.text && answer.includes(e.text)) ? `: ${e.text || ""}` : "";
        // a failure that was tried again is no failure of its own
        if (e.subtype === "retry" && out.length && out[out.length - 1].run === run) out.pop();
        const words = e.subtype === "prefailed" ? `before the agent: ${e.step}${e.late ? ", out of time" : ""}${e.exit === null ? "" : `, exit code ${e.exit}`}${e.said ? ": " + e.said : ""}`
          : e.type === "result" && e.is_error ? (Array.isArray(e.errors) ? e.errors.join("; ") : "") || e.result || e.subtype
          : e.subtype === "end" && e.outcome !== "cancelled" ? `${e.outcome}${why}` : "";
        if (words && run.at >= since) out.push(Object.assign({ annotate, words: this.cut(this.redacted(words, names).replace(/\s+/g, " ").trim(), 400), run }, run));
      }
    }
    return out.sort((a, b) => b.at - a.at).slice(0, this.REPORT_MAX);
  },

  // the report's text: the setup check's (setupReport), then the failures
  async problemReport(lines) {
    const pad = n => String(n).padStart(2, "0");
    const when = at => { const d = new Date(at); return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`; };
    let failed = [];
    try { failed = await this.failures(); } catch (e) { this.log("failures not read: " + e); }
    return [await this.setupReport(lines), ""]
      .concat(failed.length ? ["Last failures:", ...failed.map(f => `${when(f.at)} ${f.annotate ? "annotate" : "chat"}, ${f.agent}: ${f.words}`)]
                            : ["No failures in the last days."]).join("\n");
  },

  // the settings page's Report a problem: the report on the clipboard, and the form in the browser with the versions
  // filled in; the user pastes the report there and sees what it says before sending it. The text
  async reportProblem(lines) {
    const text = await this.problemReport(lines);
    Zotero.Utilities.Internal.copyTextToClipboard(text);
    const q = { template: "bug_report.yml", scholium: this.version, zotero: Zotero.version, os: await this.osName() };
    Zotero.launchURL(this.ISSUES + "?" + Object.entries(q).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&"));
    return text;
  },
});
