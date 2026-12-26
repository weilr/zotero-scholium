// the Scholium page of Zotero's settings: the buttons that choose an agent's program, the configurations, and the setup check
{
  // a file or folder the user picks; null when they pick none
  const pick = async (title, folder = false) => {
    const { FilePicker } = ChromeUtils.importESModule("chrome://zotero/content/modules/filePicker.mjs");
    const fp = new FilePicker();
    fp.init(window, document.l10n ? await document.l10n.formatValue(title) : "", folder ? fp.modeGetFolder : fp.modeOpen);
    if (!folder) fp.appendFilters(fp.filterAll);   // the claude and codex executables are no app bundles
    return await fp.show() === fp.returnOK ? fp.file : null;
  };
  const browse = async (pref, title) => {
    const path = await pick(title);
    if (path) Zotero.Prefs.set("extensions.scholium." + pref, path, true);
  };
  // the configurations, in the agent's card: its own folder and those the user added, each with a radio button that chooses
  // it; one being added or changed is a form in its place
  const HTML = "http://www.w3.org/1999/xhtml";
  let form = null;   // { agent, id, name, dir } of the configuration in the form: id null for a new one, name and dir as typed
  let opened = false;   // the form was opened by the press that draws the list
  const drafts = new Map();   // the words of a form left for another one, by its agent and configuration: there when it is opened again
  const open = (agent, id) => {
    if (form && form.typed) {
      form.typed();
      const key = form.agent + " " + form.id;
      if (form.name !== form.was.name || form.dir !== form.was.dir) drafts.set(key, { name: form.name, dir: form.dir });
      else drafts.delete(key);
    }
    form = Object.assign({ agent, id }, drafts.get(agent + " " + id) || {});
    opened = true;
    draw();
  };
  const words = (el, l10n) => { if (l10n && document.l10n) document.l10n.setAttributes(el, l10n); return el; };
  const node = (tag, cls = "", l10n = null) => {
    const el = document.createXULElement(tag);
    if (cls) el.setAttribute("class", cls);
    return words(el, l10n);
  };
  const html = (tag, cls = "", l10n = null) => {
    const el = document.createElementNS(HTML, tag);
    if (cls) el.setAttribute("class", cls);
    return words(el, l10n);
  };
  const button = (l10n, run, about = "", cls = "", id = "") => {
    const b = node("button", cls, l10n);
    if (id) b.id = id;
    if (about) b.setAttribute("tooltiptext", about);
    b.addEventListener("command", run);
    return b;
  };
  const field = (l10n, value) => {
    const label = html("label", "", l10n);
    const input = html("input");
    input.setAttribute("type", "text");
    input.value = value;
    input.id = l10n + "-input";
    label.setAttribute("for", input.id);
    const row = node("hbox", "scholium-set-field");
    row.append(label, input);
    return { row, input };
  };
  const formNode = (agent, c) => {
    const box = node("vbox", "scholium-set-form");
    const mine = form;   // what was typed stays when the list is drawn again
    if (typeof mine.name !== "string") Object.assign(mine, { name: c.name, dir: c.dir });
    mine.was = { name: c.name, dir: c.dir };
    const name = field("scholium-config-name", mine.name), dir = field("scholium-settings-config-folder", mine.dir);
    mine.typed = () => { mine.name = name.input.value; mine.dir = dir.input.value; };
    dir.row.append(button("scholium-settings-browse", async () => { const path = await pick("scholium-settings-config-folder", true); if (path) dir.input.value = path; }));
    const wrong = node("description", "scholium-set-wrong");
    wrong.hidden = true;
    wrong.setAttribute("role", "alert");
    const done = saved => { drafts.delete(agent + " " + c.id); if (form === mine) form = null; if (saved === true) stale(); draw(agent); };
    let saving = false;
    const save = async () => {
      if (saving) return;
      saving = true;
      let said;
      try { said = await Zotero.Scholium.saveConfig(agent, { id: c.id, name: name.input.value, dir: dir.input.value, wanted: () => form === mine }); }
      catch (e) { said = String((e && e.message) || e); }
      saving = false;
      if (form !== mine) return;   // cancelled while the folder was looked at
      if (!said) { done(true); return; }
      wrong.textContent = said;
      wrong.hidden = false;
      dir.input.focus();
    };
    box.addEventListener("keydown", e => {
      if (e.isComposing || (e.key !== "Enter" && e.key !== "Escape") || (e.target && e.target.localName !== "input")) return;
      e.preventDefault();
      e.stopPropagation();   // Escape closes the form, not the window
      if (e.key === "Enter") save();
      else done();
    });
    const buttons = node("hbox", "scholium-set-buttons");
    const keep = button("scholium-config-save", save);
    keep.setAttribute("default", "true");
    buttons.append(button("scholium-config-cancel", () => done()), keep);
    box.append(name.row, dir.row, wrong, buttons);
    return { box, input: name.input };
  };
  // the list drawn anew; `focus`: the agent whose Add button gets the focus. Without it a control that had the focus has it
  // again, a form's with its cursor
  const draw = (focus = null) => {
    const plugin = Zotero.Scholium;
    if (!plugin || !plugin.configs) return;
    let target = null, had = null;
    const at = document.activeElement;
    if (form && form.typed) form.typed();
    if (at && focus === null) had = { id: at.id, start: at.selectionStart, end: at.selectionEnd };
    for (const [agent, a] of Object.entries(plugin.configs())) {
      const box = document.getElementById("scholium-configs-" + agent);
      if (!box) continue;
      const adding = !!form && form.agent === agent && form.id === null;
      const head = node("hbox", "scholium-set-row"), title = node("label", "scholium-set-title");
      const add = button("scholium-config-add", () => open(agent, null), a.label, "", "scholium-config-add-" + agent);
      title.textContent = a.label;
      add.disabled = adding;
      head.append(title, add);
      box.replaceChildren(head);
      if (focus === agent) target = add;
      for (const c of [{ id: "", name: "", dir: a.own }].concat(a.items)) {
        if (form && form.agent === agent && c.id && form.id === c.id) {
          const f = formNode(agent, c);
          box.append(f.box);
          if (opened || focus === null) target = f.input;
          continue;
        }
        const row = node("hbox", "scholium-set-row");
        const radio = html("input");
        radio.setAttribute("type", "radio");
        radio.setAttribute("name", "scholium-config-" + agent);
        radio.id = `scholium-config-${agent}-${c.id || "own"}`;
        radio.checked = a.chosen === c.id;
        radio.addEventListener("change", () => { if (radio.checked) { plugin.chooseConfig(agent, c.id); stale(); } });
        const label = html("label", "scholium-set-words"), dir = html("span", "scholium-set-dir");
        const name = html("span", "", c.id ? null : "scholium-config-own");
        label.setAttribute("for", radio.id);
        if (c.id) name.textContent = c.name;
        dir.textContent = c.dir;
        label.append(name, dir);
        row.append(radio, label);
        if (c.id) {
          row.append(button("scholium-config-edit", () => open(agent, c.id), c.name, "scholium-set-plain", `scholium-config-edit-${agent}-${c.id}`),
                     button("scholium-config-remove", () => { if (form && form.agent === agent && form.id === c.id) form = null; drafts.delete(agent + " " + c.id); plugin.removeConfig(agent, c.id); stale(); draw(agent); }, c.name, "scholium-set-plain", `scholium-config-remove-${agent}-${c.id}`));
        }
        box.append(row);
      }
      if (adding) {
        const f = formNode(agent, { id: null, name: "", dir: "" });
        box.append(f.box);
        if (opened || focus === null) target = f.input;
      }
    }
    const again = had && had.id ? document.getElementById(had.id) : null;
    if (again && again !== at && /^scholium-config/.test(had.id)) target = again;
    else if (had && target && !opened) target = null;   // the form was there before: the focus stays where it is
    opened = false;
    if (target) { try { target.focus(); if (target === again && typeof had.start === "number") target.setSelectionRange(had.start, had.end); } catch (e) {} }
  };
  // the setup check: a line per check as it ends (its mark, its name, a sentence, and its action's button); an action
  // done runs the check again, one not done shows why in place of the sentence
  const MARKS = { ok: "✓", bad: "✗", unknown: "–" };
  // the marks' green and red at least 3:1 on the page's ground, in the light and the dark theme
  const COLOURS = { light: { ok: "#1d8746", bad: "#c42131" }, dark: { ok: "#4cd27f", bad: "#ff7b84" } };
  const dark = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const marks = [];   // [mark, state] of the lines shown
  const paintMark = (mark, state) => {
    const colour = COLOURS[dark && dark.matches ? "dark" : "light"][state] || "var(--fill-secondary)";
    mark.setAttribute("style", "color: " + colour + "; font-weight: 600; min-width: 1.2em");
  };
  if (dark && typeof dark.addEventListener === "function") dark.addEventListener("change", () => { for (const [m, s] of marks) paintMark(m, s); });
  let checking = false, again = false, shown = [];
  // the control that gets the focus back once the check that an action ran has ended: that line's button if it is there
  // again, else Check
  let refocus = null, buttons = new Map();
  const lineNode = line => {
    const row = node("hbox", "scholium-set-row");
    // a line with a button: the button in the middle of the line's height, as its words
    row.setAttribute("align", line.action ? "center" : "baseline");
    const mark = document.createXULElement("label");
    mark.textContent = MARKS[line.state] || MARKS.unknown;
    paintMark(mark, line.state);
    marks.push([mark, line.state]);
    const name = node("label", "scholium-set-name");
    name.textContent = line.label;
    const text = node("description", "scholium-set-text");
    text.textContent = line.text;
    row.append(mark, name, text);
    if (line.action) {
      const button = document.createXULElement("button");
      button.setAttribute("label", line.action.label);
      button.addEventListener("command", async () => {
        const plugin = Zotero.Scholium;
        if (!plugin || !plugin.fix || button.disabled) return;
        button.disabled = true;
        let said = null;
        try { said = await plugin.fix(line.action); } catch (e) { said = String((e && e.message) || e); }
        if (!said) { refocus = line.id; check(); return; }
        text.textContent = line.text = said;   // Copy gives the line as shown
        delete line.reportText;   // redact the new message when copied
        button.remove();
        focusCheck();
      });
      buttons.set(line.id, button);
      row.append(button);
    }
    return row;
  };
  // the check's lines are of the configurations of then: gone once another one is chosen, so that a report checks again
  const stale = () => {
    if (checking) { again = true; return; }
    const box = document.getElementById("scholium-check-lines"), copy = document.getElementById("scholium-check-copy");
    if (box) box.replaceChildren();
    if (copy) copy.hidden = true;
    shown = [];
    marks.length = 0;
  };
  const focusCheck = () => { try { document.getElementById("scholium-check-run")?.focus(); } catch (e) {} };
  // the button is disabled while the check runs; an action done meanwhile runs it again once it ends. Copy shows once a
  // check has ended
  const check = async () => {
    if (checking) { again = true; return; }
    const plugin = Zotero.Scholium;
    const run = document.getElementById("scholium-check-run");
    const box = document.getElementById("scholium-check-lines");
    const copy = document.getElementById("scholium-check-copy");
    if (!plugin || !plugin.setupCheck || !run || !box) return;
    checking = true;
    run.disabled = true;
    if (copy) copy.hidden = true;
    const report = document.getElementById("scholium-check-report");   // it reports the check's lines: not before they are there
    if (report) report.disabled = true;
    try {
      do {
        again = false;
        box.replaceChildren();
        shown = [];
        marks.length = 0;
        buttons = new Map();
        await plugin.setupCheck(line => { shown.push(line); box.append(lineNode(line)); }).catch(() => {});
      } while (again);
    } finally {
      checking = false;
      run.disabled = false;
      if (report) report.disabled = false;
      if (copy && plugin.copy) copy.hidden = !shown.length;
      if (refocus !== null) {
        const button = buttons.get(refocus);
        refocus = null;
        if (button) { try { button.focus(); } catch (e) {} } else focusCheck();
      }
    }
  };
  // the lines shown, with the versions, as plain text on the clipboard; the button says Copied for a moment
  const copiedTimers = {};
  const copied = id => {
    const button = document.getElementById(id);
    if (!document.l10n || !button) return;
    document.l10n.setAttributes(button, "scholium-check-copied");
    clearTimeout(copiedTimers[id]);
    copiedTimers[id] = setTimeout(() => { document.l10n.setAttributes(button, id); }, 1500);
  };
  const copyLines = async () => {
    const plugin = Zotero.Scholium;
    if (!plugin || !plugin.copy || !shown.length) return;
    try { await plugin.copy(shown); } catch (e) { return; }
    copied("scholium-check-copy");
  };
  // a problem's report: a check first when none was run, then its lines with the last failures on the clipboard and the
  // form opened in the browser
  let reporting = false;
  const report = async () => {
    const plugin = Zotero.Scholium, button = document.getElementById("scholium-check-report");
    if (checking || reporting || !button) return;
    reporting = true;
    button.disabled = true;
    try {
      if (!shown.length) await check();
      button.disabled = true;   // the check's end switched it on
      await plugin.report(shown);
      copied("scholium-check-report");
    } catch (e) { Zotero.logError(e); }
    finally { reporting = false; button.disabled = false; }
  };
  const wire = () => {
    document.getElementById("scholium-claude-browse")?.addEventListener("command", () => { browse("claudePath", "scholium-settings-claude"); });
    document.getElementById("scholium-codex-browse")?.addEventListener("command", () => { browse("codexPath", "scholium-settings-codex"); });
    draw();
    // another one chosen in the section meanwhile
    if (typeof window !== "undefined" && window.addEventListener) window.addEventListener("focus", () => { if (!form) draw(); });
    const plugin = typeof Zotero !== "undefined" ? Zotero.Scholium : null;
    if (plugin && plugin.setupCheck) document.getElementById("scholium-check-run")?.addEventListener("command", () => { check(); });
    if (plugin && plugin.copy) document.getElementById("scholium-check-copy")?.addEventListener("command", () => { copyLines(); });
    if (plugin && plugin.report) document.getElementById("scholium-check-report")?.addEventListener("command", () => { report(); });
    // the boxes' grey text: the program the plugin finds by itself, or that it finds none
    for (const [id, agent] of [["scholium-claude-path", "claude"], ["scholium-codex-path", "codex"]]) {
      const input = document.getElementById(id);
      if (!input || !plugin) continue;
      plugin.found(agent).then(async path => {
        input.placeholder = !document.l10n ? path || "" : path ? await document.l10n.formatValue("scholium-settings-found", { path })
          : await document.l10n.formatValue("scholium-settings-not-found");
      }).catch(() => {});
    }
  };
  // zotero loads this script before it inserts the page's markup, then fires `load` on each top-level node of it
  let wired = false;
  document.addEventListener("load", event => {
    if (wired || !event.target?.classList?.contains("scholium-settings")) return;
    wired = true;
    wire();
  }, true);
}
