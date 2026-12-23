// ScholiumRunner, continued: the skill a run uses. The plugin carries one of its own version and keeps it in Zotero's profile, so
// that a run needs none installed in the agent, and one installed long ago does not hold back what the plugin does

Object.assign(ScholiumRunner, {
  // the plugin's own copy: the same path for every version, since a session's earlier messages name it. In Zotero's profile
  // and not in the plugin's folder (root), which the agents may write to: the plugin runs this script itself
  ownSkillDir() { return PathUtils.join(Zotero.Profile.dir, "scholium", "skill", "zotero-scholium"); },

  // that copy with every file as this package has it, looked at once a session; null for a package without the skill
  ownSkill() {
    if (!this.ownSkillReady) {
      this.ownSkillReady = this.writeOwnSkill().catch(async e => {
        this.log("own skill not written: " + e);
        this.ownSkillReady = null;   // tried again by the next run; meanwhile a complete one of before does
        return (await this.missingSkillFiles(this.ownSkillDir())).length ? null : this.ownSkillDir();
      });
    }
    return this.ownSkillReady;
  },

  async writeOwnSkill() {
    const dir = this.ownSkillDir(), files = [];
    for (const rel of this.SKILL_FILES) {
      const xhr = await Zotero.HTTP.request("GET", this.chrome + "skill/zotero-scholium/" + rel, { responseType: "arraybuffer" });
      files.push([PathUtils.join(dir, ...rel.split("/")), new Uint8Array(xhr.response)]);
    }
    for (const [path, bytes] of files) {
      const there = await IOUtils.read(path).then(b => b.length === bytes.length && b.every((x, i) => x === bytes[i]), () => false);
      if (there) continue;
      await IOUtils.makeDirectory(PathUtils.parent(path), { createAncestors: true, ignoreExisting: true });
      await IOUtils.write(path, bytes, { tmpPath: path + ".tmp" });
    }
    return dir;
  },

  // the version a copy's script names; "" when it cannot be read
  async scriptVersion(script) {
    try { return (/^__version__ = "([^"]+)"/m.exec(await IOUtils.readUTF8(script)) || [, ""])[1]; } catch (e) { return ""; }
  },

  // whether version a is higher than b, number by number
  higher(a, b) {
    const parts = v => String(v).split(/[^0-9]+/).filter(Boolean).map(Number);
    const x = parts(a), y = parts(b);
    for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
    return false;
  },

  // the skill of a run: { dir (its SKILL.md, templates and references), script, installed (dir is the agent's) }. A complete one
  // installed for the agent gives the words, which the user may have changed; the script is the plugin's own where that is of a
  // later version. Without one, all of it is the plugin's. null when there is none at all
  async skillFor(agent, config = this.configDir(agent)) {
    const found = await this.skillScript(agent, config), own = await this.ownSkill();
    const at = found ? PathUtils.parent(PathUtils.parent(found)) : null;
    if (!own) return at ? { dir: at, script: found, installed: true } : null;
    const mine = PathUtils.join(own, "scripts", "scholium.py");
    if (!at || (await this.missingSkillFiles(at)).length) return { dir: own, script: mine, installed: false };
    const later = this.higher(await this.scriptVersion(mine), await this.scriptVersion(found));
    return { dir: at, script: later ? mine : found, installed: true };
  },

  // the prompt's line on where the skill is: of every message, since the agent may not find it by itself (none installed, one
  // that is switched off or cannot be listed) or may know another copy from earlier in the conversation
  skillLines(job) {
    const s = job.skill;
    if (!s) return [];
    const quoted = p => (/[^\p{L}\p{N}\\/:._~-]/u.test(p) ? `"${p}"` : p);   // as a command takes it
    const zh = this.zh(), script = quoted(s.script), words = quoted(PathUtils.join(s.dir, "SKILL.md"));
    if (job.material) return [zh ? `scholium.py 用这一份：${script}（技能说明里写的位置以它为准）。` : `The scholium.py to run is ${script}, wherever the skill's description says it is.`];
    return [zh ? `zotero-scholium 技能的说明是 ${words}，scholium.py 是 ${script}：用到时以这两个位置为准，不要去别处找。`
               : `The zotero-scholium skill's description is ${words} and its scholium.py is ${script}: when you need them, use these and look nowhere else.`];
  },
});
