// ScholiumRunner, continued: the configurations of Claude Code and Codex the user switches between. A configuration is a
// name and a config folder (CLAUDE_CONFIG_DIR, CODEX_HOME), which holds the agent's sign-in, endpoint, models and sessions;
// only the name and the path are kept here, and nothing in the folder is read

Object.assign(ScholiumRunner, {
  CONFIG_DIRS: { claude: "CLAUDE_CONFIG_DIR", codex: "CODEX_HOME" },
  MANAGE_CONFIGS: "\n",   // the value of the section's select that opens the settings page; no configuration's id

  jsonPref(name) {
    try {
      const v = JSON.parse(String(this.getPref(name) || "{}"));
      return v && typeof v === "object" && !Array.isArray(v) ? v : {};
    } catch (e) { return {}; }
  },

  setPref(name, value) {
    try { Zotero.Prefs.set(this.pref + name, value, true); } catch (e) { this.log("preference not saved: " + e); }
  },

  // an agent's configurations, [{ id, name, dir }], beside its own folder, which is always there
  configs(agent) {
    const list = this.jsonPref("configs")[agent];
    const text = v => typeof v === "string" && !!v.trim();
    return (Array.isArray(list) ? list : []).filter(c => c && text(c.id) && text(c.name) && text(c.dir))
      .map(c => ({ id: c.id, name: c.name, dir: c.dir }));
  },

  // the configuration chosen for an agent; null for its own folder
  config(agent = this.agent()) {
    const id = this.getPref(agent + "Config");
    return (id && this.configs(agent).find(c => c.id === id)) || null;
  },

  // its folder; "" for the agent's own
  configDir(agent = this.agent()) {
    const c = this.config(agent);
    return c ? c.dir : "";
  },

  // the name of the configuration with this folder; the folder when none has it any more
  configName(agent, dir) {
    if (!dir) return this.text("configOwn");
    const c = this.configs(agent).find(c => this.sameDir(c.dir, dir));
    return c ? c.name : dir;
  },

  // an agent's name, with that of the configuration when it runs with another than its own: Codex · Team
  agentWith(agent, dir, short = false) {
    const c = dir && this.configs(agent).find(c => this.sameDir(c.dir, dir));
    return this.agentName(agent, short) + (c ? " · " + c.name : "");
  },

  // the agent's own folder: the one its variable names in Zotero's environment, else ~/.claude or ~/.codex; "" when unknown
  ownConfigDir(agent) {
    const home = this.home();
    return this.env(this.CONFIG_DIRS[agent]) || (home ? PathUtils.join(home, agent === "codex" ? ".codex" : ".claude") : "");
  },

  // why a run with a configuration's folder cannot start: the folder is not there, and the agent would make an empty one,
  // signed in to nothing. "" when it can
  async configProblem(agent, dir) {
    return dir && !(await this.isFolder(dir)) ? this.text("configMissing", this.configName(agent, dir), dir) : "";
  },

  // a sentence that tells the user to sign in, its command with the configuration's folder set for it
  loginText(agent, text, dir = this.configDir(agent)) {
    if (!dir) return text;
    const name = this.CONFIG_DIRS[agent], command = agent === "codex" ? "codex login" : "claude";
    const full = Services.appinfo.OS === "WINNT" ? `$env:${name}="${dir}"; ${command}` : `${name}="${dir}" ${command}`;
    return String(text).split(agent === "codex" ? /\bcodex login\b/ : /\bclaude\b/).join(full);
  },

  // whether a job goes on inside a session of the agent (after a limit or an update, or a compaction): it stays with the
  // folder that holds the session, whatever is chosen meanwhile
  inSession(job) { return !!(job && job.resume && (job.compact || (!job.say && !job.annotate))); },

  // the folder a job runs with
  homeOf(job) { return this.inSession(job) ? job.home || "" : this.configDir(job && job.agent === "codex" ? "codex" : "claude"); },

  // the model and the effort of a job's run: the ones chosen now, or, when its configuration is no longer the one chosen (a
  // run that goes on after a limit), those kept of it
  runModel(job) {
    const agent = this.agentOf(job), home = job && job.home;
    if (typeof home !== "string" || home === this.configDir(agent)) return this.modelPref(agent);
    const kept = this.configKept(agent, home).model;
    return typeof kept === "string" ? kept : agent === "claude" ? this.DEFAULT_MODEL : "";
  },

  runEffort(job) {
    const agent = this.agentOf(job), home = job && job.home;
    if (typeof home !== "string" || home === this.configDir(agent)) return this.effort(agent);
    const kept = this.configKept(agent, home);
    return typeof kept.used === "string" ? kept.used : kept.effort || this.DEFAULT_EFFORT;
  },

  // what is kept of a configuration while another one is chosen: { model, effort, used (the effort its model takes),
  // codexDefault, codexServers }
  configKey(agent, dir) { return dir ? agent + " " + dir : agent; },

  configKept(agent, dir) {
    const v = this.jsonPref("configKept")[this.configKey(agent, dir)];
    return v && typeof v === "object" ? v : {};
  },

  keepConfig(agent, dir, what) {
    const all = this.jsonPref("configKept"), key = this.configKey(agent, dir);
    all[key] = Object.assign({}, all[key], what);
    this.setPref("configKept", JSON.stringify(this.ofConfigs(all)));
  },

  // of an object with a key for each agent and folder (configKey), the parts of the configurations there are
  ofConfigs(all) {
    const keys = new Set(this.AGENTS.flatMap(a => [a].concat(this.configs(a).map(c => this.configKey(a, c.dir)))));
    return Object.fromEntries(Object.entries(all).filter(([k]) => keys.has(k)));
  },

  // another configuration for an agent's next runs; the runs going on keep theirs. Each has its model, its effort and its
  // model list
  chooseConfig(agent, id) {
    this.changeConfigs(agent, () => { this.setPref(agent + "Config", this.configs(agent).some(c => c.id === id) ? id : ""); });
  },

  // a change to an agent's configurations or to the one chosen; when it moves the agent to another folder, the choices of
  // the folder it leaves are kept and those of the other come back
  changeConfigs(agent, change) {
    const from = this.configDir(agent);
    const now = { model: this.modelPref(agent), effort: String(this.getPref(agent + "Effort") || ""), used: this.effort(agent) };
    if (agent === "codex") now.codexDefault = String(this.getPref("codexDefault") || "");
    change();
    const to = this.configDir(agent);
    if (to !== from) {
      this.keepConfig(agent, from, now);
      const kept = this.configKept(agent, to);
      this.setPref(agent + "Model", typeof kept.model === "string" ? kept.model : agent === "claude" ? this.DEFAULT_MODEL : "");
      if (typeof kept.effort === "string" && kept.effort) this.setPref(agent + "Effort", kept.effort);
      if (agent === "codex") this.setPref("codexDefault", typeof kept.codexDefault === "string" ? kept.codexDefault : "");
      delete this.models[agent];
      delete this.modelsAt[agent];
      delete this.modelsAsked[agent];
    }
    for (const pane of this.panes.values()) this.fillSelects(pane);
    if (to === from) return;
    this.loadModels(agent).catch(() => {});
    // the context a conversation holds is its session's in the folder chosen now
    for (const pane of [...this.panes.values()]) this.showConversation(pane).catch(e => this.log("section not shown: " + e));
    this.pump();   // what waits for the limit of the folder left may go on
  },

  // the section's select: a configuration, or the page where they are managed
  configPicked(pane) {
    const value = pane.config.value;
    if (value !== this.MANAGE_CONFIGS) { this.chooseConfig(this.agent(), value); return; }
    this.fillSelects(pane);   // the choice stays as it was
    this.openSettings();
  },

  // for the settings page: each agent's configurations, the one chosen and its own folder
  configList() {
    return Object.fromEntries(this.AGENTS.map(a => [a, { label: this.agentName(a), own: this.ownConfigDir(a), chosen: (this.config(a) || { id: "" }).id,
                                                        items: this.configs(a) }]));
  },

  // a folder as it was typed or pasted: without quotes, a separator at its end and . or .. in it, ~ for the home folder, and
  // on Windows with its own separators
  folderTyped(dir) {
    dir = this.pathTyped(dir);
    if (!dir) return "";
    if (/^~(?=[\\/]|$)/.test(dir) && this.home()) dir = this.home() + dir.slice(1);
    const win = Services.appinfo.OS === "WINNT", drive = win ? (/^[A-Za-z]:/.exec(dir) || [""])[0] : "";
    if (win ? !drive || !/^[\\/]/.test(dir.slice(2)) : !dir.startsWith("/")) return dir.replace(/(.)[\\/]+$/, "$1");   // a share, or no whole path
    const parts = [];
    for (const part of dir.slice(drive.length).split(win ? /[\\/]+/ : /\/+/)) {
      if (part === "..") parts.pop();
      else if (part && part !== ".") parts.push(part);
    }
    const sep = win ? "\\" : "/";
    return drive + sep + parts.join(sep);
  },

  // a path as it was typed or pasted, without the quotes of Windows' Copy as path
  pathTyped(path) { return String(path || "").trim().replace(/^"(.*)"$/, "$1").trim(); },

  // a configuration added (no id) or changed; what is wrong with it, or "" once it is saved. Without a name it gets its
  // folder's. wanted: whether it is still to be saved once the folder was looked at
  async saveConfig(agent, { id, name, dir, wanted = () => true }) {
    dir = this.folderTyped(dir);
    const there = !!dir && (await this.isFolder(dir));
    if (!wanted()) return "";
    if (!there) return this.text("configNoFolder");
    if (this.sameDir(dir, this.ownConfigDir(agent))) return this.text("configTaken", this.text("configOwn"));
    const list = this.configs(agent), twin = list.find(c => c.id !== id && this.sameDir(this.folderTyped(c.dir), dir));
    if (twin) return this.text("configTaken", twin.name);
    const entry = { id: id || String(Math.max(0, ...list.map(c => Number(c.id) || 0)) + 1), dir,
                    name: String(name || "").replace(/\s+/g, " ").trim().slice(0, 60) || dir.split(/[\\/]/).filter(Boolean).pop() || dir };
    const at = list.findIndex(c => c.id === id);
    if (at >= 0 && this.sameDir(this.folderTyped(list[at].dir), dir)) entry.dir = dir = list[at].dir;   // as it was written: what is kept for it is found by that
    // its folder renamed or moved: the model and the effort chosen for it go along
    let moved = null;
    if (at >= 0 && !this.sameDir(list[at].dir, dir)) {
      const now = this.config(agent);
      moved = Object.assign({}, this.configKept(agent, list[at].dir),
                            now && now.id === id ? { model: this.modelPref(agent), effort: String(this.getPref(agent + "Effort") || "") } : {});
    }
    if (at >= 0) list[at] = entry;
    else list.push(entry);
    this.changeConfigs(agent, () => {
      this.setConfigs(agent, list);
      if (moved && !Object.keys(this.configKept(agent, dir)).length) this.keepConfig(agent, dir, moved);
    });
    return "";
  },

  // a configuration taken off the list; its folder stays as it is. The agent's own is chosen in its place, so that one added
  // later with its id is not
  removeConfig(agent, id) {
    this.changeConfigs(agent, () => {
      if (this.getPref(agent + "Config") === id) this.setPref(agent + "Config", "");
      this.setConfigs(agent, this.configs(agent).filter(c => c.id !== id));
    });
  },

  setConfigs(agent, list) { this.setPref("configs", JSON.stringify(Object.assign(this.jsonPref("configs"), { [agent]: list }))); },

  // the Codex home folder of an earlier version's settings page becomes a configuration, chosen as it was, with the MCP
  // servers listed for it
  adoptCodexHome() {
    const dir = String(this.getPref("codexHome") || "").trim();
    if (!dir) return;
    const list = this.configs("codex");
    let entry = list.find(c => this.sameDir(c.dir, dir));
    if (!entry) {
      entry = { id: String(Math.max(0, ...list.map(c => Number(c.id) || 0)) + 1), name: dir.split(/[\\/]/).filter(Boolean).pop() || dir, dir };
      this.setConfigs("codex", list.concat(entry));
    }
    this.setPref("codexConfig", entry.id);
    this.setPref("codexHomeWas", entry.dir);   // agentState
    this.setPref("codexHome", "");
    const servers = String(this.getPref("codexServers") || "");
    if (servers) {
      try { this.keepConfig("codex", entry.dir, { codexServers: JSON.parse(servers) }); } catch (e) {}
      this.setPref("codexServers", "");
    }
  },
});
