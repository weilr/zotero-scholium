// ScholiumRunner, continued: a problem's report: the setup check, the versions and the last failures as text without the
// user's folders, for the bug report's form on GitHub

Object.assign(ScholiumRunner, {
  ISSUES: "https://github.com/weilr/zotero-scholium/issues/new",
  REPORT_DAYS: 14,   // how old a conversation's log may be for its failures to be reported
  REPORT_LOGS: 20,   // the logs looked through, the newest
  REPORT_MAX: 5,     // the failures given, the newest

  // a text for others to read: the data directory and the user's home folder by their names, without a PDF's file name (it
  // names the paper), mail addresses and what looks like a key
  redacted(text) {
    const folder = path => {
      const parts = String(path || "").split(/[\\/]+/).filter(Boolean).map(p => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
      const root = /^[\\/]/.test(path);
      return parts.length > (root ? 0 : 1) ? new RegExp((root ? "[\\\\/]+" : "") + parts.join("[\\\\/]+") + "(?![\\w-]|\\.\\w)", "gi") : null;
    };
    let out = String(text || "");
    let data = "";
    try { data = Zotero.DataDirectory.dir; } catch (e) {}
    for (const [path, name] of [[data, "<Zotero data>"], [this.home(), "~"]].sort((a, b) => b[0].length - a[0].length)) {
      const re = folder(path);
      if (re) out = out.replace(re, name);
    }
    // a home folder written another way (a short name of Windows, another user's), a PDF by its whole name (which may have an
    // apostrophe), and any long run of letters and digits
    return out.replace(/(?:[A-Za-z]:)?[\\/]+(?:Users|home)[\\/]+[^\\/\s"'<>|:]+/gi, "~")
      .replace(/([\\/])[^\\/"<>|\n]*?\.pdf\b/gi, "$1<PDF>").replace(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, "<mail>")
      .replace(/\b(?:sk|pk|rk|cr|ghp|gho|github_pat|xox[abp])[-_][\w-]{8,}|\bAIza[\w-]{20,}|\beyJ[\w.-]{20,}|(\bBearer\s+)[\w.~+\/=-]{12,}|\b(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{32,}/g,
               (m, bearer) => (bearer || "") + "<key>");
  },

  // the failures of the last days that the logs keep, newest first: { at, agent, annotate, words (redacted before they are cut) };
  // one the user stopped is none
  async failures() {
    const logs = [];
    for (const dir of await this.children(PathUtils.join(this.root(), "papers"))) {
      for (const path of await this.children(PathUtils.join(dir, "conversations"))) {
        if (!/\.jsonl$/.test(path)) continue;
        try { logs.push({ path, at: (await IOUtils.stat(path)).lastModified || 0 }); } catch (e) {}
      }
    }
    const since = Date.now() - this.REPORT_DAYS * 86400000, out = [];
    for (const log of logs.filter(l => l.at >= since).sort((a, b) => b.at - a.at).slice(0, this.REPORT_LOGS)) {
      let raw = "";
      try { raw = await IOUtils.readUTF8(log.path); } catch (e) { continue; }
      const annotate = /[\\/]annotate-[^\\/]*$/.test(log.path);
      let run = { at: log.at, agent: "" };
      for (const line of raw.split("\n")) {
        if (!/^\{"type":\s*"(?:scholium|result)"/.test(line)) continue;
        let e = null;
        try { e = JSON.parse(line); } catch (err) { continue; }
        if (e.subtype === "run" && e.at) run = { at: e.at, agent: e.agent || "" };
        const words = e.subtype === "prefailed" ? `before the agent: ${e.step}${e.late ? ", out of time" : ""}${e.exit === null ? "" : `, exit code ${e.exit}`}${e.said ? ": " + e.said : ""}`
          : e.type === "result" && e.is_error ? (Array.isArray(e.errors) ? e.errors.join("; ") : "") || e.result || e.subtype
          : e.subtype === "end" && e.outcome !== "cancelled" ? `${e.outcome}: ${e.text || ""}` : "";
        if (words && run.at >= since) out.push(Object.assign({ annotate, words: this.cut(this.redacted(words).replace(/\s+/g, " ").trim(), 400) }, run));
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
