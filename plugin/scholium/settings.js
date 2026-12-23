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
  // the configurations: for each agent its own folder and those the user added, each with a radio button that chooses it;
  // one being added or changed is a form in its place
  const HTML = "http://www.w3.org/1999/xhtml";
  let form = null;   // { agent, id } of the configuration in the form; id null for a new one
  const node = (tag, l10n = null, style = "") => {
    const el = document.createXULElement(tag);
    if (l10n && document.l10n) document.l10n.setAttributes(el, l10n);
    if (style) el.setAttribute("style", style);
    return el;
  };
  const button = (l10n, run, about = "") => {
    const b = node("button", l10n);
    if (about) b.setAttribute("tooltiptext", about);
    b.addEventListener("command", run);
    return b;
  };
  const field = (l10n, value) => {
    const label = document.createElementNS(HTML, "label");
    if (document.l10n) document.l10n.setAttributes(label, l10n);
    label.setAttribute("style", "min-width: 9em");
    const input = document.createElementNS(HTML, "input");
    input.setAttribute("type", "text");
    input.setAttribute("style", "flex: 1");
    input.value = value;
    input.id = l10n + "-input";
    label.setAttribute("for", input.id);
    const row = node("hbox");
    row.setAttribute("align", "center");
    row.append(label, input);
    return { row, input };
  };
  const formNode = (agent, c) => {
    const box = node("vbox", null, "padding: 6px 0 6px 22px");
    const name = field("scholium-config-name", c.name), dir = field("scholium-settings-config-folder", c.dir);
    dir.row.append(button("scholium-settings-browse", async () => { const path = await pick("scholium-settings-config-folder", true); if (path) dir.input.value = path; }));
    const wrong = node("description", null, "color: var(--accent-red)");
    wrong.hidden = true;
    wrong.setAttribute("role", "alert");
    const done = () => { form = null; draw(agent); };
    let saving = false;
    const save = async () => {
      if (saving) return;
      saving = true;
      let said;
      try { said = await Zotero.Scholium.saveConfig(agent, { id: c.id, name: name.input.value, dir: dir.input.value }); }
      catch (e) { said = String((e && e.message) || e); }
      saving = false;
      if (!said) { done(); return; }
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
    const buttons = node("hbox");
    buttons.append(button("scholium-config-save", save), button("scholium-config-cancel", done));
    box.append(name.row, dir.row, wrong, buttons);
    return { box, input: name.input };
  };
  // the list drawn anew; `focus`: the agent whose Add button gets the focus
  const draw = (focus = null) => {
    const plugin = Zotero.Scholium, box = document.getElementById("scholium-configs");
    if (!plugin || !plugin.configs || !box) return;
    box.replaceChildren();
    let target = null;
    for (const [agent, a] of Object.entries(plugin.configs())) {
      const head = node("label", null, "font-weight: 600; margin-top: 8px");
      head.textContent = a.label;
      box.append(head);
      for (const c of [{ id: "", name: "", dir: a.own }].concat(a.items)) {
        if (form && form.agent === agent && c.id && form.id === c.id) {
          const f = formNode(agent, c);
          box.append(f.box);
          target = f.input;
          continue;
        }
        const row = node("hbox");
        row.setAttribute("align", "center");
        const radio = document.createElementNS(HTML, "input");
        radio.setAttribute("type", "radio");
        radio.setAttribute("name", "scholium-config-" + agent);
        radio.id = `scholium-config-${agent}-${c.id || "own"}`;
        radio.checked = a.chosen === c.id;
        radio.addEventListener("change", () => { if (radio.checked) plugin.chooseConfig(agent, c.id); });
        const name = document.createElementNS(HTML, "label");
        name.setAttribute("for", radio.id);
        if (c.id) name.textContent = c.name;
        else if (document.l10n) document.l10n.setAttributes(name, "scholium-config-own");
        const dir = node("description", null, "flex: 1; color: var(--fill-secondary); overflow-wrap: anywhere; margin-inline-start: 8px");
        dir.textContent = c.dir;
        row.append(radio, name, dir);
        if (c.id) {
          row.append(button("scholium-config-edit", () => { form = { agent, id: c.id }; draw(); }, c.name),
                     button("scholium-config-remove", () => { plugin.removeConfig(agent, c.id); draw(agent); }, c.name));
        }
        box.append(row);
      }
      if (form && form.agent === agent && form.id === null) {
        const f = formNode(agent, { id: null, name: "", dir: "" });
        box.append(f.box);
        target = f.input;
      } else {
        const row = node("hbox");
        const add = button("scholium-config-add", () => { form = { agent, id: null }; draw(); }, a.label);
        row.append(add);
        box.append(row);
        if (focus === agent) target = add;
      }
    }
    if (target) { try { target.focus(); } catch (e) {} }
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
    const row = document.createXULElement("hbox");
    // a line with a button: the button in the middle of the line's height, as its words
    row.setAttribute("align", line.action ? "center" : "baseline");
    const mark = document.createXULElement("label");
    mark.textContent = MARKS[line.state] || MARKS.unknown;
    paintMark(mark, line.state);
    marks.push([mark, line.state]);
    const name = document.createXULElement("label");
    name.textContent = line.label;
    name.setAttribute("style", "font-weight: 600");
    const text = document.createXULElement("description");
    text.textContent = line.text;
    text.setAttribute("style", "flex: 1; overflow-wrap: anywhere");   // a long path wraps within the row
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
        button.remove();
        focusCheck();
      });
      buttons.set(line.id, button);
      row.append(button);
    }
    return row;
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
      if (copy && plugin.copy) copy.hidden = !shown.length;
      if (refocus !== null) {
        const button = buttons.get(refocus);
        refocus = null;
        if (button) { try { button.focus(); } catch (e) {} } else focusCheck();
      }
    }
  };
  // the lines shown, with the versions, as plain text on the clipboard; the button says Copied for a moment
  let copiedTimer = null;
  const copyLines = async () => {
    const plugin = Zotero.Scholium;
    const copy = document.getElementById("scholium-check-copy");
    if (!plugin || !plugin.copy || !copy || !shown.length) return;
    try { await plugin.copy(shown); } catch (e) { return; }
    if (!document.l10n) return;
    document.l10n.setAttributes(copy, "scholium-check-copied");
    clearTimeout(copiedTimer);
    copiedTimer = setTimeout(() => { document.l10n.setAttributes(copy, "scholium-check-copy"); }, 1500);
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
    // the boxes' grey text: the program the plugin finds by itself, or that it finds none
    for (const [id, agent] of [["scholium-claude-path", "claude"], ["scholium-codex-path", "codex"]]) {
      const input = document.getElementById(id);
      if (!input || !plugin) continue;
      plugin.found(agent).then(async path => {
        input.placeholder = path || (document.l10n ? await document.l10n.formatValue("scholium-settings-not-found") : "");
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
