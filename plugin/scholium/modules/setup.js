// ScholiumRunner, continued: the preferences and what they decide, the agent, model and effort chosen, finding Claude
// Code, Codex, uv and Python, installing the skill, the setup check, and starting a process

Object.assign(ScholiumRunner, {
  getPref(name) {
    try { return Zotero.Prefs.get(this.pref + name, true); } catch (e) { return undefined; }
  },

  // the send shortcut, the follow-up behaviour and the context ring, as the Scholium page of Zotero's settings has them
  sendShortcut() {
    const v = this.getPref("sendShortcut");
    return ["enter", "cmdIfMultiline", "cmdAlways"].includes(v) ? v : "cmdAlways";
  },

  followUpMode() { return this.getPref("followUpMode") === "steer" ? "steer" : "queue"; },

  contextRingOn() { return this.getPref("contextRing") !== false; },

  ESC_MS: 3000,   // the second Esc stops within this time
  SAID_MS: 3000,  // a word under the message box shows this long

  // what Enter does in a message box under the send shortcut: "send", "invert" (the other way than the follow-up
  // behaviour, for this message only), or null (a new line). As in Codex: with Enter sending, Ctrl+Enter inverts; else
  // Ctrl+Shift+Enter
  sendKey(e, text) {
    if (e.key !== "Enter" || e.isComposing) return null;
    const mod = !!(e.ctrlKey || e.metaKey), shortcut = this.sendShortcut();
    if (shortcut === "enter") return mod ? "invert" : e.shiftKey ? null : "send";
    if (mod) return e.shiftKey ? "invert" : "send";
    return shortcut === "cmdIfMultiline" && !e.shiftKey && !String(text).includes("\n") ? "send" : null;
  },

  // whether the agent takes words into an answer under way: Codex's turn/steer; Claude Code answers a second message only
  // after the first one's result
  canSteer(agent) { return agent === "codex"; },

  samePapers(a, b) {
    return a.length === b.length && a.every((p, i) => p.key === b[i].key && p.library === b[i].library);
  },

  // whether the box or a queued message can go into the turn the tab shows
  steerable(pane, job = null) {
    const run = this.paneRun(pane);
    if (!run || !pane.keys.includes(run.key) || run.kind !== pane.tab || run.source.compact) return false;
    if (job) {
      if (this.keyOf(job.att) !== run.key || (job.kind || "chat") !== run.kind) return false;
      if ((job.conv || run.kind === "chat") && (job.conv || null) !== (run.conv || null)) return false;
    }
    // A steer carries words only. A change of papers (including their order) needs its own turn.
    if (run.kind === "chat") {
      const papers = run.source.papers || [], next = job ? job.papers || papers : pane.others || [];
      if (!this.samePapers(papers, next)) return false;
    }
    // a turn being stopped takes no more words
    const current = run.current;
    return this.canSteer(run.agent) && !!current && !current.cancelled && typeof current.steer === "function";
  },

  // words into the answer under way, as Codex's Steer: given to the agent without stopping it, and logged as the user's
  async steerFromPane(pane, say, quote = null, job = null) {
    if (!this.steerable(pane, job) || (quote && quote.image)) return false;   // a picture goes with a message of its own
    const running = this.paneRun(pane);
    try { await running.current.steer(this.said({ say, quote })); }
    catch (e) { this.log("steer refused: " + e); return false; }
    // An extra instruction may have changed an annotation into a question.
    if (running.annotation) running.source.whole = false;
    const mark = Object.assign({ type: "scholium", subtype: "steer", text: say }, quote ? { quote } : {});
    if (running.log) await this.appendLog({ logPath: running.log }, [JSON.stringify(mark)]);
    if (this.alive(running)) {
      const view = this.viewOf(pane, running.kind);
      if (this.showingRun(view, running)) view.toEnd = true;   // the user's own words
      this.appendEntries(running, this.entries(mark));
    }
    return true;
  },

  // whether words sent to a section's busy paper are queued or steered into its run: steered only into a turn that takes
  // them (no compaction, no turn being stopped)
  followUpFor(pane, invert = false) {
    const want = invert ? (this.followUpMode() === "queue" ? "steer" : "queue") : this.followUpMode();
    return want === "steer" && this.steerable(pane) ? "steer" : "queue";
  },

  // a number of tokens, in thousands from 1000 (62k), grouped as the section's language groups digits (1,000k; 1.000k in
  // German)
  kTokens(n) {
    const v = Number(n) || 0;
    if (v < 1000) return String(v);
    const k = Math.round(v / 1000);
    try { return k.toLocaleString(this.lang()) + "k"; } catch (e) { return k.toLocaleString("en-US") + "k"; }
  },

  openSettings() {
    try { Zotero.Utilities.Internal.openPreferences(this.prefPaneID); } catch (e) { this.log("settings not opened: " + e); }
  },

  // the chosen agent: Claude Code until Codex is chosen
  agent() {
    return this.getPref("agent") === "codex" ? "codex" : "claude";
  },

  // the agent's name; `short` names the account whose usage limit it is
  agentName(agent, short = false) {
    return agent === "codex" ? "Codex" : short ? "Claude" : "Claude Code";
  },

  // the agent's chosen model; "" is the agent's own default
  modelPref(agent = this.agent()) {
    const value = this.getPref(agent + "Model");
    return typeof value === "string" ? value : agent === "claude" ? this.DEFAULT_MODEL : "";
  },

  // the effort a run gets: the chosen level, remembered across sessions, when the model accepts it;
  // else medium, or the model's lowest level; none for a model without levels
  effort(agent = this.agent()) {
    const levels = this.effortChoices(agent);
    const chosen = this.getPref(agent + "Effort");
    return levels.includes(chosen) ? chosen : levels.includes(this.DEFAULT_EFFORT) ? this.DEFAULT_EFFORT : levels[0] || "";
  },

  async exists(path) {
    try { return !!path && await IOUtils.exists(path); } catch (e) { return false; }
  },

  env(name) {
    try { return Services.env.get(name) || ""; } catch (e) { return ""; }
  },

  // the user's home directory ("" when unknown); PathUtils has no homeDir in Zotero
  home() {
    try {
      const path = Services.dirsvc.get("Home", Components.interfaces.nsIFile).path;
      if (path) return path;
    } catch (e) {}
    return this.env("USERPROFILE") || this.env("HOME");
  },

  // the agent's folder of the user's own skills, in the folder of a configuration (the one chosen; "": the agent's own)
  skillsDir(agent, dir = this.configDir(agent)) {
    const base = dir || this.ownConfigDir(agent);
    return base ? PathUtils.join(base, "skills") : "";
  },

  // Files used by the skill's workflow; agents/openai.yaml is optional display metadata. Check only file presence and
  // empty/non-file resources, not the syntax or contents of customized files.
  async missingSkillFiles(dir, files = this.SKILL_FILES) {
    const missing = [];
    for (const rel of files) {
      if (rel.startsWith("agents/")) continue;
      try {
        const stat = await IOUtils.stat(PathUtils.join(dir, ...rel.split("/")));
        if (stat.type === "directory" || stat.size === 0) missing.push(rel);
      } catch (e) { missing.push(rel); }
    }
    return missing;
  },

  async checkSkill(say, agent, dir) {
    const own = await this.ownSkill();
    if (!dir) {
      return own ? say(agent + "Skill", "ok", this.text("checkSkillOwn", agent), { kind: "skill", agent })
                 : say(agent + "Skill", "bad", this.text("checkSkillMissing"), { kind: "skill", agent });
    }
    const missing = await this.missingSkillFiles(dir);
    if (!missing.length) {
      const version = await this.scriptVersion(PathUtils.join(dir, "scripts", "scholium.py"));
      const mine = own ? await this.scriptVersion(PathUtils.join(own, "scripts", "scholium.py")) : "";
      return say(agent + "Skill", "ok", version && this.higher(mine, version) ? this.text("checkSkillOlder", dir, version, mine) : this.text("checkSkillAt", dir));
    }
    if (own) return say(agent + "Skill", "ok", this.text("checkSkillUnused", agent));
    const folder = this.skillsDir(agent);
    if (!folder) return say(agent + "Skill", "bad", this.text("skillNoHome"));
    say(agent + "Skill", "bad", this.text("checkSkillIncomplete", dir, missing.join(", "),
        PathUtils.join(folder, "zotero-scholium")), { kind: "skill", agent, repair: true });
  },

  // Install or repair only the user's skills folder, never a project or package cache. Add missing packaged files
  // byte for byte; every existing file, including a customized SKILL.md, stays untouched.
  async installSkill(agent) {
    const dir = this.skillsDir(agent);
    if (!dir) return "skillNoHome";
    const dest = PathUtils.join(dir, "zotero-scholium");
    if (!(await this.missingSkillFiles(dest)).length) return "skillThere";
    const files = [];
    try {
      for (const rel of this.SKILL_FILES) {
        if (await this.exists(PathUtils.join(dest, ...rel.split("/")))) continue;
        const xhr = await Zotero.HTTP.request("GET", this.chrome + "skill/zotero-scholium/" + rel, { responseType: "arraybuffer" });
        files.push([rel, new Uint8Array(xhr.response)]);
      }
    } catch (e) {
      this.log("skill not carried: " + e);
      return "skillNotCarried";
    }
    for (const [rel, bytes] of files) {
      const path = PathUtils.join(dest, ...rel.split("/"));
      if (await this.exists(path)) continue;
      await IOUtils.makeDirectory(PathUtils.parent(path), { createAncestors: true, ignoreExisting: true });
      await IOUtils.write(path, bytes, { mode: "create" });
    }
    if ((await this.missingSkillFiles(dest)).length) return "skillIncomplete";
    return "skillInstalled";
  },

  // Install the skill and retry: the run again once the skill is there; else what kept it, under the box
  async installAndRetry(view, agent, retry) {
    let outcome;
    try { outcome = await this.installSkill(agent); }
    catch (e) {
      this.log("skill not installed: " + e);
      if (view.pane) this.sayUnderBox(view.pane, this.text("skillFailed", String((e && e.message) || e)));
      return;
    }
    if (outcome === "skillInstalled" || outcome === "skillThere") return retry();
    if (view.pane) this.sayUnderBox(view.pane, this.text(outcome));
  },

  // The agents run without a shell. A folder or npm's Windows launcher cannot be used as the program.
  async programFile(path) {
    if (Services.appinfo.OS === "WINNT" && /\.(cmd|bat|ps1)$/i.test(path)) return false;
    return (await this.exists(path)) && !(await this.isFolder(path));
  },

  // claude.exe directly (the npm shim is a .cmd file, which cannot be started without a shell): the one set on the
  // settings page, else the one found
  async findClaude() {
    const configured = this.pathTyped(this.getPref("claudePath"));
    if (configured) return (await this.programFile(configured)) ? configured : null;
    return this.autoClaude();
  },

  // an agent's program for a run (last: where it was a moment ago), or null. A Codex that is being replaced is not given up
  // for an older copy, which may not read its config.toml
  async programNow(agent, last = null) {
    const path = last && (await this.programFile(last)) ? last : agent === "codex" ? await this.findCodex() : await this.findClaude();
    if (!path || (await this.placeholder(path))) return null;
    const was = this.programsSeen.get(agent), found = this.codexFound;
    const version = agent === "codex" && found && found.path === path ? found.version : null;
    if (was && was.path !== path && was.version && version && this.newer(was.version, version) && (await this.beingReplaced(agent))) return null;
    this.programsSeen.set(agent, { path, version: version || (was && was.path === path ? was.version : null) });
    this.updatesMissed.delete(agent);
    return path;
  },

  // the same as the agent is started. Claude Code and Codex update themselves, some weeks every day, and npm puts their
  // folder aside meanwhile: a program that is being replaced is waited for
  async programFor(agent, running, last = null) {
    const find = () => this.programNow(agent, last);
    const off = () => !this.alive(running) || running.stopAsked;
    let program = await find();
    if (!program && !off() && (await this.beingReplaced(agent))) {
      const show = on => { running.updating = on; this.refresh(); this.settleRun(running); };
      show(true);
      try {
        // the same file twice, a second apart: it is written as a whole
        const from = Date.now(), was = this.programsSeen.get(agent);
        for (let i = 0, had = ""; i < this.UPDATE_WAIT_S && Date.now() - from < this.UPDATE_WAIT_S * 1000 && !program && !off(); i++) {
          await Zotero.Promise.delay(1000);
          // finding Codex asks each copy for its version: seldom while the one used is not back
          const path = was && i % 10 !== 9 && !(await this.exists(was.path)) ? null : await find(), stat = path && (await IOUtils.stat(path).catch(() => null)), now = stat ? `${path}|${stat.size}` : "";
          if (now && now === had) program = path;
          had = now;
        }
      } finally { show(false); }
      if (!program && !off()) {   // it does not come back: the next message is told so at once
        this.updatesMissed.set(agent, Date.now());
        program = await find();   // or another copy
      }
    }
    return program;
  },

  // whether the program a run would use is not there because it is being replaced: the one set on the settings page, else
  // the one the last run used or npm's
  async beingReplaced(agent) {
    if (Date.now() - (this.updatesMissed.get(agent) || 0) < this.UPDATE_FRESH_MS) return false;
    const set = this.pathTyped(this.getPref(agent + "Path")), was = this.programsSeen.get(agent), appData = this.env("APPDATA");
    // npm's: Codex's program is there for one kind of processor
    const npm = Services.appinfo.OS !== "WINNT" || !appData ? [] : agent === "codex" ? this.codexNpm(appData) : [PathUtils.join(appData, "npm", "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")];
    let there = false;
    if (agent === "codex") for (const path of npm) there = there || (await this.exists(path));
    for (const path of set ? [set] : [was && was.path, ...(there ? [] : npm)]) if (path && (await this.replacedNow(path, !!was && path === was.path))) return true;
    return false;
  },

  // a program that is gone, or npm's placeholder: its folder, or the one above it (npm's: the nearest there is), changed in
  // the last minutes. One that no run of this session used counts only while npm has its package there or put aside (.claude-code-xxxx); so does npm's
  // that was used, since an uninstalled one leaves neither
  async replacedNow(path, used) {
    if ((await this.exists(path)) && !(await this.placeholder(path))) return false;
    const npm = /^(.*?[\\/]node_modules[\\/]@[^\\/]+)[\\/]([^\\/]+)/.exec(path);
    if (!npm && !used) return false;
    try {
      if (npm && !(await this.exists(PathUtils.join(npm[1], npm[2]))) && !(await IOUtils.getChildren(npm[1])).some(p => PathUtils.filename(p).startsWith(`.${npm[2]}-`))) return false;
      let dir = PathUtils.parent(path);
      for (let up = 1; dir && !(await this.exists(dir)); up++) dir = up > 1 && !npm ? null : PathUtils.parent(dir);
      const age = dir ? Date.now() - (await IOUtils.stat(dir)).lastModified : Infinity;
      return age < this.UPDATE_FRESH_MS && age > -60000;   // not one of the future, by another clock
    } catch (e) { return false; }
  },

  // whether claude.exe of npm's package is still the few bytes that stand there until the package's install script has run
  async placeholder(path) {
    if (!/[\\/]claude-code[\\/]bin[\\/]claude\.exe$/i.test(path)) return false;
    try { return (await IOUtils.stat(path)).size < 4096; } catch (e) { return true; }
  },

  // what the setup check says of a program that is not there
  async programMissing(say, agent) {
    if (await this.beingReplaced(agent)) return say(agent, "unknown", this.text("checkUpdating"));
    const path = this.pathTyped(this.getPref(agent + "Path"));
    if (path && (await this.exists(path))) return say(agent, "bad", this.text("checkProgramFile", agent + (Services.appinfo.OS === "WINNT" ? ".exe" : "")));
    return say(agent, "bad", this.text(path ? "checkProgramGone" : "checkNoProgram", agent));
  },

  // claude.exe where it is usually installed, or on the agent's PATH (agentPath)
  async autoClaude() {
    const home = this.home();
    const win = Services.appinfo.OS === "WINNT";
    const exe = win ? "claude.exe" : "claude";
    const candidates = [];
    const appData = this.env("APPDATA");
    if (win && appData) candidates.push(PathUtils.join(appData, "npm", "node_modules", "@anthropic-ai", "claude-code", "bin", exe));
    if (home) candidates.push(PathUtils.join(home, ".local", "bin", exe), PathUtils.join(home, ".claude", "local", exe));
    if (!win) candidates.push("/opt/homebrew/bin/claude", "/usr/local/bin/claude", "/usr/bin/claude");
    for (const c of candidates) if ((await this.programFile(c)) && !(await this.placeholder(c))) return c;
    return this.onPath([exe]);
  },

  // where npm's package of Codex has its program, under the user's APPDATA
  codexNpm(appData) {
    const pkg = PathUtils.join(appData, "npm", "node_modules", "@openai", "codex", "node_modules", "@openai");
    return [["x64", "x86_64-pc-windows-msvc"], ["arm64", "aarch64-pc-windows-msvc"]].flatMap(([arch, triple]) => {
      const vendor = PathUtils.join(pkg, "codex-win32-" + arch, "vendor", triple);
      return [PathUtils.join(vendor, "bin", "codex.exe"), PathUtils.join(vendor, "codex", "codex.exe")];
    });
  },

  // the codex executable: the one set on the settings page, else the one found
  async findCodex() {
    const configured = this.pathTyped(this.getPref("codexPath"));
    if (configured) return (await this.programFile(configured)) ? configured : null;
    return this.autoCodex();
  },

  // the newest codex executable among the usual places: the Codex app keeps its own copy in a folder
  // that changes with each update, npm's package carries a native one (its shim is a .cmd file), and
  // Cargo, Homebrew and the agent's PATH (agentPath) may hold others. An older Codex may not read a newer one's config.toml.
  async autoCodex() {
    const home = this.home();
    const win = Services.appinfo.OS === "WINNT";
    const exe = win ? "codex.exe" : "codex";
    const candidates = [];
    if (win) {
      const local = this.env("LOCALAPPDATA") || (home ? PathUtils.join(home, "AppData", "Local") : "");
      if (local) {
        const bin = PathUtils.join(local, "OpenAI", "Codex", "bin");
        try { for (const dir of await IOUtils.getChildren(bin)) candidates.push(PathUtils.join(dir, exe)); } catch (e) {}
        candidates.push(PathUtils.join(bin, exe));
      }
      const appData = this.env("APPDATA");
      if (appData) candidates.push(...this.codexNpm(appData));
    } else {
      candidates.push("/Applications/Codex.app/Contents/Resources/codex", "/opt/homebrew/bin/codex", "/usr/local/bin/codex");
    }
    if (home) candidates.push(PathUtils.join(home, ".cargo", "bin", exe), PathUtils.join(home, ".local", "bin", exe));
    const onPath = await this.onPath([exe]);
    if (onPath) candidates.push(onPath);
    let best = null;
    for (const path of new Set(candidates)) {
      if (!(await this.programFile(path))) continue;
      const version = await this.codexVersion(path);
      if (version && (!best || this.newer(version, best.version))) best = { path, version };
    }
    this.codexFound = best;
    return best ? best.path : null;
  },

  // the folder of the search program (rg) that comes with a codex executable, for Codex's PATH: codex-path (path in earlier
  // packages) beside the executable's folder in npm's package, the executable's own folder, or the one above it (the Codex
  // app's). null when the agent's PATH has rg, or none is there
  async codexTools(codex) {
    const rg = Services.appinfo.OS === "WINNT" ? "rg.exe" : "rg";
    if (await this.onPath([rg])) return null;
    const own = PathUtils.parent(codex), above = own && PathUtils.parent(own);
    for (const dir of [above && PathUtils.join(above, "codex-path"), above && PathUtils.join(above, "path"), own, above]) {
      if (dir && (await this.exists(PathUtils.join(dir, rg)))) return dir;
    }
    return null;
  },

  // the program of an agent the plugin finds by itself, whatever the settings page names: its grey text there
  foundProgram(agent) { return agent === "codex" ? this.autoCodex() : this.autoClaude(); },

  // the setup check of the settings page: a line to onLine as each check ends, { id, state: "ok" | "bad" | "unknown",
  // label, text, action? }, where an action ({ kind: "localApi" } or { kind: "skill", agent }, with its button's label)
  // goes to setupFix. Returns the lines
  async setupCheck(onLine) {
    const lines = [];
    const say = (id, state, text, action = null) => {
      // The configuration may be renamed or removed before the user copies the displayed result.
      const line = { id, state, label: this.text("checkLabel", id), text, reportText: this.redacted(text) };
      if (action) line.action = Object.assign({ label: this.text(action.kind === "localApi" ? "checkTurnOn" : action.repair ? "checkRepair" : "checkInstall") }, action);
      lines.push(line);
      try { if (onLine) onLine(line); } catch (e) { this.log("setup check line not shown: " + e); }
    };
    if (Zotero.Prefs.get("httpServer.localAPI.enabled")) say("localApi", "ok", this.text("checkApiOn"));
    else say("localApi", "bad", this.text("checkApiOff"), { kind: "localApi" });
    // what of an earlier version's folders could not be moved into the plugin's folder
    const left = this.migrateLeft || [];
    if (left.length) say("folders", "bad", this.text("checkFoldersLeft", left.length, left.slice(0, 3).join("; ")));
    let uv = false;
    for (const check of [() => this.checkClaude(say), () => this.checkCodex(say), async () => { uv = await this.checkUv(say); },
                         () => this.checkPython(say, uv)]) {
      try { await check(); } catch (e) { this.log("setup check failed: " + e); }
    }
    return lines;
  },

  // a setup check's lines as plain text, for a bug report: Scholium's and Zotero's versions and the system, then a line
  // per check with its mark; the user's folders by their names (redacted)
  async setupReport(lines) {
    const marks = { ok: "✓", bad: "✗", unknown: "–" };
    return [`Scholium ${this.version} · Zotero ${Zotero.version} · ${await this.osName()}`]
      .concat((lines || []).map(l => `${marks[l.state] || marks.unknown} ${l.label}: ${l.reportText ?? this.redacted(l.text)}`)).join("\n");
  },

  // the operating system and its version
  async osName() {
    let os = "";
    try { if (typeof Zotero.getOSVersion === "function") os = String(await Zotero.getOSVersion()).trim(); } catch (e) {}
    if (!os) { try { os = Services.appinfo.OS + " " + Services.sysinfo.getProperty("version"); } catch (e) { os = Services.appinfo.OS; } }
    return os;
  },

  // the setup check's text (setupReport) copied to the clipboard; the text
  async copySetup(lines) {
    const text = await this.setupReport(lines);
    Zotero.Utilities.Internal.copyTextToClipboard(text);
    return text;
  },

  // a setup check's action: Zotero's local API turned on, or the skill the plugin carries installed (installSkill); the
  // words of what kept it from being done, or null once it is done
  async setupFix(action) {
    if (action && action.kind === "localApi") {
      Zotero.Prefs.set("httpServer.localAPI.enabled", true);
      return null;
    }
    if (action && action.kind === "skill") {
      let outcome;
      try { outcome = await this.installSkill(action.agent === "codex" ? "codex" : "claude"); }
      catch (e) {
        this.log("skill not installed: " + e);
        return this.text("skillFailed", String((e && e.message) || e));
      }
      return outcome === "skillInstalled" || outcome === "skillThere" ? null : this.text(outcome);
    }
    return null;
  },

  // a short command's standard output; null when it did not start, failed, or gave no answer in CHECK_MS, after which it is
  // killed
  async checkOutput(command, args) {
    let proc;
    try { proc = await this.subprocess().call(Object.assign({ command, arguments: args, workdir: Zotero.DataDirectory.dir }, await this.agentEnv())); }
    catch (e) {
      this.log("setup check: not started: " + e);
      return null;
    }
    try {
      const { out, late } = await this.readOutput(proc, this.CHECK_MS);
      return late ? null : out;
    } catch (e) {
      this.log("setup check: no answer: " + e);
      return null;
    }
  },

  // a process's standard output { out, late, exitCode }, read until it ends and the process exits, until done(out) holds, or until
  // ms pass (late): the process is then killed and the reading ends, since a child it started may keep its output open.
  // After done(out), a process that has not exited by then is still killed at that time
  async readOutput(proc, ms, done = null) {
    let late = false, ended = false, timer = null, out = "", exitCode = null;
    const deadline = new Promise(resolve => { timer = setTimeout(() => { late = true; try { proc.kill(); } catch (e) {} resolve(); }, ms); });
    const read = (async () => {
      try { await proc.stdin.close(); } catch (e) {}
      for (;;) {
        const s = await proc.stdout.readString();
        if (late) return;
        if (!s) break;
        out += s;
        if (done && done(out)) return;
      }
      const r = await proc.wait();
      exitCode = r && typeof r.exitCode === "number" ? r.exitCode : null;
      ended = true;
    })();
    try { await Promise.race([read, deadline]); }
    finally {
      if (ended || late) clearTimeout(timer);
      else proc.wait().then(() => clearTimeout(timer), () => {});
    }
    return { out, late, exitCode };
  },

  // Claude Code: the program a run uses and whether it is signed in (only loggedIn of `claude auth status` is read), then
  // its skill
  async checkClaude(say) {
    let claude = await this.findClaude();
    if (claude && (await this.placeholder(claude))) claude = null;
    if (!claude) return this.programMissing(say, "claude");
    const problem = await this.configProblem("claude", this.configDir("claude"));
    if (problem) return say("claude", "bad", problem);
    const out = await this.checkOutput(claude, ["auth", "status"]);
    let signedIn = null;
    try {
      const v = JSON.parse(/\{[\s\S]*\}/.exec(String(out || ""))[0]).loggedIn;
      if (typeof v === "boolean") signedIn = v;
    } catch (e) {}
    if (signedIn === null) say("claude", "unknown", this.text("checkSignInUnknown", this.text("checkAuthSilent")));
    else if (signedIn) say("claude", "ok", this.text("checkSignedIn"));
    else say("claude", "bad", this.loginText("claude", this.text("checkSignedOut", "claude")));
    await this.checkSkill(say, "claude", await this.claudeSkillDir());
  },

  // the folder of the zotero-scholium skill Claude Code finds: in its skills folder, in the data directory's project skills
  // (a run's working directory), or in a plugin of its cache (plugins/cache/<marketplace>/<plugin>/<version>/skills), the
  // highest version there of those Claude Code has not left behind as orphaned (.orphaned_at); null when there is none
  async claudeSkillDir(config = this.configDir("claude")) {
    const user = this.skillsDir("claude", config);
    const dirs = (user ? [PathUtils.join(user, "zotero-scholium")] : [])
      .concat([PathUtils.join(Zotero.DataDirectory.dir, ".claude", "skills", "zotero-scholium")]);
    let incomplete = null;
    for (const dir of dirs) {
      if (!(await this.exists(PathUtils.join(dir, "SKILL.md")))) continue;
      if (!(await this.missingSkillFiles(dir)).length) return dir;
      if (!incomplete) incomplete = dir;
    }
    let level = user ? [PathUtils.join(PathUtils.parent(user), "plugins", "cache")] : [];
    for (let depth = 0; depth < 3 && level.length; depth++) {
      const next = [];
      for (const dir of level) { try { next.push(...await IOUtils.getChildren(dir)); } catch (e) {} }
      level = next;
    }
    const found = [];
    for (const dir of level) {
      const skill = PathUtils.join(dir, "skills", "zotero-scholium");
      if (!(await this.exists(PathUtils.join(dir, ".orphaned_at"))) && (await this.exists(PathUtils.join(skill, "SKILL.md")))) found.push([dir, skill]);
    }
    // 1.10.0 after 1.9.2; a name that is no version (a commit) before any version
    const parts = dir => (/^v?(\d+(?:\.\d+)*)(?:[-+].*)?$/.exec(String(dir).split(/[\\/]/).pop()) || [, ""])[1].split(".").filter(Boolean).map(Number);
    const newer = (a, b) => {
      const x = parts(a), y = parts(b);
      for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
      return x.length > y.length;
    };
    found.sort((a, b) => newer(a[0], b[0]) ? -1 : newer(b[0], a[0]) ? 1 : 0);
    for (const f of found) {
      if (!(await this.missingSkillFiles(f[1])).length) return f[1];
    }
    return incomplete || (found.length ? found[0][1] : null);
  },

  // Codex: the program a run uses, through `codex app-server` started as a run starts it: whether it is signed in
  // (account/read, by codexNoAccount) and whether it finds the skill (codexSkill); each answer is waited for CHECK_MS, and
  // the server is closed
  async checkCodex(say) {
    const codex = await this.findCodex();
    if (!codex) return this.programMissing(say, "codex");
    const problem = await this.configProblem("codex", this.configDir("codex"));
    if (problem) return say("codex", "bad", problem);
    const late = this.text("checkNoAnswer", Math.round(this.CHECK_MS / 1000));
    const first = e => String((e && e.message) || e).trim().split("\n")[0];
    const cwd = this.codexRoots()[0];
    let rpc = null, said = false;
    try {
      await IOUtils.makeDirectory(cwd, { createAncestors: true, ignoreExisting: true });
      rpc = await this.codexServer(codex, cwd);
      rpc.done.catch(() => {});
      await this.within(this.codexHello(rpc), this.CHECK_MS, late);
      let account = null, why = "";
      try { account = await this.within(rpc.request("account/read", {}), this.CHECK_MS, late); }
      catch (e) {
        if (!e || !e.refused) throw e;
        why = first(e);
      }
      said = true;
      if (why) say("codex", "unknown", this.text("checkSignInUnknown", why));
      else if (this.codexNoAccount(account)) say("codex", "bad", this.loginText("codex", this.text("checkSignedOut", "codex")));
      else say("codex", "ok", this.text("checkSignedIn"));
      let skill = null, unused = false;
      try { skill = await this.within(this.codexSkill(rpc, cwd), this.CHECK_MS, late); }
      catch (e) {   // switched off, or not to be listed: runs have the plugin's own
        if (first(e) === late || !(await this.ownSkill())) throw e;
        this.log("setup check, Codex's skill: " + e);
        unused = true;
      }
      if (unused) say("codexSkill", "ok", this.text("checkSkillUnused", "codex"));
      else await this.checkSkill(say, "codex", skill ? PathUtils.parent(skill.path) : null);
    } catch (e) {
      this.log("setup check of Codex: " + e);
      // a server that ended: the first line it wrote to stderr (a config.toml error, say), else the error's first line
      const wrote = rpc && !(e && e.refused) && first(e) !== late ? rpc.stderr.trim().split("\n")[0].trim() : "";
      if (said) say("codexSkill", "bad", first(e));
      else say("codex", "bad", this.text("checkCodexFailed", wrote ? this.text("codexExited", wrote) : first(e)));
    } finally {
      if (rpc) rpc.close();
    }
  },

  // the PATH of the user's login shell on macOS and Linux, read once a session: Zotero started from the Dock or a desktop
  // menu has a short PATH, without the folders of Homebrew, nvm or uv. "" on Windows, or when the shell fails or does not
  // print it in LOGIN_PATH_MS (it is then killed, and its output, which a child it started may keep open, is left)
  loginPath() {
    if (Services.appinfo.OS === "WINNT") return Promise.resolve("");
    if (!this.loginPathRead) this.loginPathRead = this.readLoginPath().catch(e => { this.log("login PATH not read: " + e); return ""; });
    return this.loginPathRead;
  },

  // $SHELL (else /bin/zsh) started as an interactive login shell that prints its PATH between two marks, so that what its
  // startup files print is left out; a mark starts and ends with @, which no variable name holds
  async readLoginPath() {
    const named = this.env("SHELL");
    const shell = named.startsWith("/") && (await this.exists(named)) ? named : (await this.exists("/bin/zsh")) ? "/bin/zsh" : "";
    if (!shell) return "";
    const mark = "@SCHOLIUM_PATH@";
    const proc = await this.subprocess().call({ command: shell, arguments: ["-ilc", `printf '%s' "${mark}$PATH${mark}"`] });
    const { out } = await this.readOutput(proc, this.LOGIN_PATH_MS, o => o.split(mark).length >= 3);
    const parts = out.split(mark);
    const path = parts.length >= 3 ? parts[1].trim() : "";
    return path.split(":").some(d => d.startsWith("/")) ? path : "";
  },

  // the PATH an agent's process is given, and on which the plugin looks for programs (onPath): on macOS and Linux the
  // login shell's (loginPath) before Zotero's, each folder once; then uv's folders (~/.local/bin, and ~/.cargo/bin outside
  // Windows) when they are there and missing. Zotero's own PATH when nothing is added
  async agentPath() {
    const win = Services.appinfo.OS === "WINNT";
    const sep = win ? ";" : ":";
    const own = this.env("PATH");
    const login = await this.loginPath();
    const key = d => (win ? d.replace(/^"(.*)"$/, "$1").replace(/(.)[\\/]+$/, "$1").toLowerCase() : d.replace(/(.)\/+$/, "$1"));
    const dirs = [], seen = new Set();
    for (const d of (login ? login.split(sep) : []).concat(own.split(sep))) {
      if (d && !seen.has(key(d))) { seen.add(key(d)); dirs.push(d); }
    }
    const home = this.home();
    const uvDirs = !home ? [] : [PathUtils.join(home, ".local", "bin")].concat(win ? [] : [PathUtils.join(home, ".cargo", "bin")]);
    let added = false;
    for (const d of uvDirs) {
      if (!seen.has(key(d)) && (await this.exists(d))) { seen.add(key(d)); dirs.push(d); added = true; }
    }
    return login || added ? dirs.join(sep) : own;
  },

  // the options of Subprocess.call for an agent's process, or a program of the setup check: Zotero's environment with
  // Python's output in UTF-8, the port of this Zotero's local server for the skill's script (zoteroPort), and the agent's
  // PATH (agentPath) when it is not Zotero's own. Codex's: uv's cache and the Pythons uv installs in
  // <data dir>/scholium/cache/uv, which its sandbox may write, unless the user set where they go. `dir`: the folder of the
  // agent's configuration (the one chosen; "": its own)
  async agentEnv(codex = false, dir = this.configDir(codex ? "codex" : "claude")) {
    const environment = { PYTHONIOENCODING: "utf-8", SCHOLIUM_ZOTERO_PORT: String(this.zoteroPort()) };
    const path = await this.agentPath();
    if (path !== this.env("PATH")) environment[this.pathName()] = path;
    if (codex) {
      const uv = this.uvDir();
      if (!this.env("UV_CACHE_DIR")) environment.UV_CACHE_DIR = PathUtils.join(uv, "cache");
      if (!this.env("UV_PYTHON_INSTALL_DIR")) environment.UV_PYTHON_INSTALL_DIR = PathUtils.join(uv, "python");
    }
    if (dir) environment[this.CONFIG_DIRS[codex ? "codex" : "claude"]] = dir;
    return { environment, environmentAppend: true };
  },

  // the port of this Zotero's local server (httpServer.port), 23119 unless the user changed it
  zoteroPort() {
    let port = 0;
    try { port = Number(Zotero.Prefs.get("httpServer.port")); } catch (e) {}
    return Number.isInteger(port) && port >= 1 && port <= 65535 ? port : 23119;
  },

  // the name of the PATH variable: on Windows the one the environment has (often Path), since a second spelling would be a
  // second variable
  pathName() {
    if (Services.appinfo.OS !== "WINNT") return "PATH";
    try { return Object.keys(this.subprocess().getEnvironment()).find(k => k.toUpperCase() === "PATH") || "PATH"; }
    catch (e) { return "PATH"; }
  },

  // the first of the names in a folder of the agent's PATH (agentPath), each name looked for in every folder before the
  // next; a folder that skip matches is passed over. null when there is none
  async onPath(names, skip = null) {
    const win = Services.appinfo.OS === "WINNT";
    const dirs = (await this.agentPath()).split(win ? ";" : ":").map(d => d.trim().replace(/^"(.*)"$/, "$1"))
      .filter(d => d && !(skip && skip.test(d)));
    for (const name of names) {
      for (const dir of dirs) {
        let path;
        try { path = PathUtils.join(dir, name); } catch (e) { continue; }   // a relative folder
        if (await this.programFile(path)) return path;
      }
    }
    return null;
  },

  // Python on the agent's PATH: python.exe on Windows, else python3 or python; a WindowsApps folder (the Microsoft Store's
  // alias) is passed over. null when there is none
  pathPython() {
    return this.onPath(Services.appinfo.OS === "WINNT" ? ["python.exe"] : ["python3", "python"], /[\\/]WindowsApps[\\/]?$/i);
  },

  // how the skill's script runs on this computer, for the prompts and the pre-run: { name ("uv run" when uv is on the
  // agent's PATH, else the Python found there, "python" when there is none), command (null when there is none), prefix
  // (its arguments before the script's path) }; files looked for, no process started
  async scriptProgram() {
    const uv = await this.onPath([Services.appinfo.OS === "WINNT" ? "uv.exe" : "uv"]);
    if (uv) return { name: "uv run", command: uv, prefix: ["run"] };
    const python = await this.pathPython();
    return { name: python ? python.split(/[\\/]/).pop().replace(/\.exe$/i, "") : "python", command: python, prefix: [] };
  },

  // the skill's script that reads a question's papers before the agent starts: the agent's own (skillScript), else the copy of
  // another configuration or of the other agent, which reads a PDF as well
  async questionScript(job) {
    const agent = this.agentOf(job), own = await this.skillScript(agent, job.home);
    if (own) return own;
    for (const a of [agent].concat(this.AGENTS.filter(x => x !== agent))) {
      for (const dir of [""].concat(this.configs(a).map(c => c.dir))) {
        const script = await this.skillScript(a, dir);
        if (script) return script;
      }
    }
    return null;
  },

  // the skill's script the agent runs: in the skill folder Claude Code finds (claudeSkillDir), or for Codex in its skills
  // folder, ~/.agents/skills or the data directory's .agents/skills, a complete one before one that lacks files; null when
  // none holds SKILL.md and scripts/scholium.py
  async skillScript(agent, config = this.configDir(agent)) {
    let dirs = [];
    if (agent === "codex") {
      const home = this.home();
      dirs = [this.skillsDir("codex", config), home ? PathUtils.join(home, ".agents", "skills") : "", PathUtils.join(Zotero.DataDirectory.dir, ".agents", "skills")]
        .filter(Boolean).map(d => PathUtils.join(d, "zotero-scholium"));
    } else {
      const dir = await this.claudeSkillDir(config);
      if (dir) dirs = [dir];
    }
    for (const files of [this.SKILL_FILES, ["SKILL.md", "scripts/scholium.py"]]) {
      for (const dir of dirs) if (!(await this.missingSkillFiles(dir, files)).length) return PathUtils.join(dir, "scripts", "scholium.py");
    }
    return null;
  },

  // whether two paths name one folder: separators and a trailing one aside, and on Windows the case
  sameDir(a, b) {
    const norm = p => {
      const s = String(p || "").replace(/\\/g, "/").replace(/(.)\/+$/, "$1");
      return Services.appinfo.OS === "WINNT" ? s.toLowerCase() : s;
    };
    return !!a && norm(a) === norm(b);
  },

  // uv on the agent's PATH and its version: the skill's script then runs as `uv run`, which provides Python and PyMuPDF.
  // Whether it answered
  async checkUv(say) {
    const uv = await this.onPath([Services.appinfo.OS === "WINNT" ? "uv.exe" : "uv"]);
    if (!uv) { say("uv", "unknown", this.text("checkNoUv")); return false; }
    const v = /\d+\.\d+\.\d+\S*/.exec(String((await this.checkOutput(uv, ["--version"])) || ""));
    if (!v) { say("uv", "unknown", this.text("checkUvSilent", uv)); return false; }
    say("uv", "ok", this.text("checkUv", v[0], uv));
    return true;
  },

  // that Python's version, and for 3.9 or later its PyMuPDF (imported as fitz before PyMuPDF 1.24); with uv (checkUv) a
  // missing or old one is no fault
  async checkPython(say, uv = false) {
    const python = await this.pathPython();
    if (!python) return say("python", uv ? "unknown" : "bad", this.text(uv ? "checkNoPythonUv" : "checkNoPython"));
    const out = await this.checkOutput(python, ["-c", "import sys; print(sys.version.split()[0]); import importlib.util as u; "
      + "m = __import__('pymupdf' if u.find_spec('pymupdf') else 'fitz'); print(m.VersionBind)"]);
    const [version, pymupdf] = String(out || "").split(/\r?\n/).map(s => s.trim());
    const v = /^(\d+)\.(\d+)/.exec(version || "");
    if (!v) return say("python", "unknown", this.text("checkPythonSilent", python));
    if (Number(v[1]) < 3 || (Number(v[1]) === 3 && Number(v[2]) < 9)) {
      return say("python", uv ? "unknown" : "bad", this.text(uv ? "checkPythonOldUv" : "checkPythonOld", version, python));
    }
    say("python", "ok", this.text("checkPython", version, python));
    if (/^\d+\.\d+/.test(pymupdf || "")) say("pymupdf", "ok", this.text("checkPymupdf", pymupdf));
    else say("pymupdf", uv ? "unknown" : "bad", this.text(uv ? "checkPymupdfUv" : "checkPymupdfMissing"));
  },

  // "codex-cli 0.160.0" -> [0, 160, 0, ""]; null when it does not start or answer
  async codexVersion(path) {
    try {
      const proc = await this.subprocess().call(Object.assign({ command: path, arguments: ["--version"], stderr: "stdout" }, await this.agentEnv()));
      const { out } = await this.readOutput(proc, 15000);
      const m = /(\d+)\.(\d+)\.(\d+)(-[\w.]+)?/.exec(out);
      return m ? [Number(m[1]), Number(m[2]), Number(m[3]), m[4] || ""] : null;
    } catch (e) { return null; }
  },

  // whether version a is newer than b; a pre-release comes before its release
  newer(a, b) {
    for (let i = 0; i < 3; i++) if (a[i] !== b[i]) return a[i] > b[i];
    return !a[3] && !!b[3];
  },

  subprocess() {
    const mod = ChromeUtils.importESModule("resource://gre/modules/Subprocess.sys.mjs");
    return mod.Subprocess || mod;
  },
});
