"""What the user has written or stored stays: a write to Zotero that fails half-way, a colleague's annotation in a group, a saved
prompt edited in one section while another changes the list, and the words typed in the profile editor during a save."""
import subprocess

import json
import pytest

from plugin_harness import BOOTSTRAP, LOAD_PLUGIN, NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

# a small Zotero whose items behave as Zotero 7's and 10's do: save() leaves the object with the new values, a rollback puts the
# database back but not the objects, isEditable() refuses another member's annotation, and an unopened group's items are not there
WORLD = LOAD_PLUGIN + r"""
const vm = require('node:vm');
function world({ loaded = true, me = 1, sharedLib = 2 } = {}) {
  const db = new Map(), objs = new Map(); let seq = 100, tx = null, isLoaded = loaded; const calls = [];
  const F = ['annotationType', 'annotationComment', 'annotationColor', 'annotationText', 'annotationPageLabel', 'annotationSortIndex', 'annotationPosition'];
  class Item {
    constructor(type) { this.itemType = type; this._tags = []; }
    isAnnotation() { return this.itemType === 'annotation'; }
    getTags() { return this._tags; } setTags(t) { this._tags = t.map(x => ({ tag: x.tag })); }
    addTag(t) { this._tags.push({ tag: t }); } removeTag(t) { this._tags = this._tags.filter(x => x.tag !== t); }
    row() { return Object.fromEntries(F.map(f => [f, this[f]]).concat([['tags', this._tags.map(t => t.tag)], ['dateModified', this.dateModified], ['by', this.by]])); }
    load(r) { for (const f of F) this[f] = r[f]; this._tags = r.tags.map(tag => ({ tag })); this.dateModified = r.dateModified; }
    async save() {
      if (!tx) throw Error('no transaction');
      const isNew = !this.id;
      try {
        if (this.by && this.by !== me) throw Error('Cannot edit item in library Lab');
        if (this.annotationColor && !/^#[0-9a-f]{6}$/.test(this.annotationColor)) throw Error('Invalid color');
      } catch (e) { if (!isNew) this.load(db.get(this.id)); throw e; }
      if (isNew) { this.id = ++seq; this.key = 'KEY' + this.id; this.by = me; objs.set(this.id, this); tx.push(() => objs.delete(this.id)); }
      this.dateModified = '2026-12-24 10:00:00';
      db.set(this.id, this.row());
    }
    isEditable(op = 'edit') { return op !== 'edit' || !this.by || this.by === me; }
    async reload(types, unchanged) { calls.push('reload ' + this.key + ' ' + unchanged); if (this.id && db.has(this.id)) this.load(db.get(this.id)); }
    async erase() { db.delete(this.id); tx.commit.push(() => objs.delete(this.id)); }
  }
  const att = { id: 1, key: 'ATT', libraryID: sharedLib, parentID: null, getAnnotations: trashed => [...objs.values()].filter(o => o.isAnnotation() && (trashed || !o.deleted)) };
  const get = id => { if (Array.isArray(id)) return id.map(get).filter(Boolean); if (!isLoaded) throw Error('Zotero.Item ' + id + ' not yet loaded'); return id === 1 ? att : objs.get(id) || false; };
  const lib = { id: sharedLib, libraryType: 'group', editable: true, filesEditable: true, waitForDataLoad: async t => { calls.push('waitForDataLoad ' + t); isLoaded = true; } };
  const Zotero = {
    debug() {}, Item, DataDirectory: { dir: 'D' }, Libraries: { userLibraryID: 1, get: id => (id === sharedLib ? lib : id === 1 ? {} : false) },
    Groups: { getLibraryIDFromGroupID: g => (g === 77 ? sharedLib : false) },
    Items: { get, getByLibraryAndKey: (l, k) => (l === sharedLib && k === 'ATT' ? get(1) : false), trashTx: async () => {} },
    Prefs: { get: () => false, set() {} }, Reader: { _readers: [] }, Server: { Endpoints: {} },
    DB: { executeTransaction: async f => { const before = new Map(db); tx = []; tx.commit = []; try { const r = await f(); for (const c of tx.commit) c(); return r; } catch (e) { for (const [k] of [...db]) db.delete(k); for (const [k, v] of before) db.set(k, v); for (const u of tx) u(); throw e; } finally { tx = null; } } },
  };
  const context = vm.createContext({ Zotero, setTimeout, clearTimeout });
  loadPlugin(context, process.argv[2]);
  const E = context.ScholiumEndpoints; E.token = 'T'.repeat(40); E.version = '0.2.4'; E.register();
  const call = async (path, data, headers = { 'X-Annotate-Token': E.token }) => { const ep = new Zotero.Server.Endpoints[path](); const [status, , body] = await ep.init({ method: 'POST', headers, data }); return { status, body: JSON.parse(body) }; };
  const add = (key, comment, by) => { const a = new Item('annotation'); Object.assign(a, { id: ++seq, key, by, annotationType: 'highlight', annotationComment: comment, annotationColor: '#ffd400', annotationText: 't', annotationPosition: '{}', dateModified: '2026-12-01 00:00:00' }); a._tags = [{ tag: 'zotero-scholium' }]; objs.set(a.id, a); db.set(a.id, a.row()); return a; };
  return { call, add, db, objs, calls, E };
}
const show = w => ({ list: null, db: [...w.db.values()].map(r => [r.annotationComment, r.annotationColor, r.by, r.tags.join(',')]).sort() });
(async () => {
  const facts = {}, body = more => Object.assign({ attachmentKey: 'ATT', groupID: 77, group_id: 77, libraryID: 2, tag: 'zotero-scholium', annotations: [], rewrite: true, cleanup: false }, more);
  const listed = async w => (await w.call('/scholium/list', { attachmentKey: 'ATT', libraryID: 2 })).body;
  {   // the second change is refused: nothing is written, and the listing says what is stored
    const w = world(); w.add('A', 'old A', 1); w.add('B', 'old B', 1);
    const r = await w.call('/scholium/apply', body({ updates: [{ key: 'A', comment: 'new A' }, { key: 'B', color: 'no colour' }] }));
    facts.refused = { status: r.status, listed: (await listed(w)).annotations.map(a => a.comment).sort(), db: show(w).db.map(x => x[0]), reloads: w.calls.filter(c => c.startsWith('reload')) };
  }
  {   // a colleague's annotation of the tool: written anew with the change
    const w = world(); w.add('MINE', 'old mine', 1); w.add('THEIRS', 'old theirs', 7);
    const r = await w.call('/scholium/apply', body({ updates: [{ key: 'MINE', comment: 'new mine' }, { key: 'THEIRS', comment: 'new theirs', color: '#ff6666' }] }));
    facts.colleague = { status: r.status, created: r.body.createdKeys && r.body.createdKeys.length, updated: r.body.updatedKeys, removed: r.body.removed, db: show(w).db, listed: ((await listed(w)).annotations || []).length };
  }
  {   // deleted in the items list: in Zotero's trash
    const w = world(); w.add('A', 'old A', 1); w.add('GONE', 'deleted', 1).deleted = true;
    const list = await listed(w), r = await w.call('/scholium/apply', body({ cleanup: true, updates: [{ key: 'A', comment: 'new A' }] }));
    facts.trash = { listed: list.annotations.map(a => a.comment), status: r.status, removed: r.body.removed, db: show(w).db.map(x => x[0]) };
  }
  {
    const w = world({ loaded: false }); w.add('A', 'old A', 1);
    facts.group = { list: (await listed(w)).ok, waited: w.calls.includes('waitForDataLoad item') };
    const v = world({ loaded: false }); v.add('A', 'old A', 1);
    facts.group.apply = (await v.call('/scholium/apply', body({ updates: [{ key: 'A', comment: 'new' }] }))).status;
  }
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { console.error(e); process.exitCode = 1; });
"""

SCENARIOS = r"""
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const facts = {}, KEY = 'extensions.scholium.savedPrompts', P = l => ({ label: l, prompt: 'words of ' + l });
  const names = h => h.runner.savedPrompts().map(p => p.label + ':' + p.prompt);
  const items = pane => pane.saved.children.filter(c => c.className === 'scholium-saved-item');
  const field = (pane, cls) => pane.savedEdit.editor.children.find(c => c.className === cls);
  for (const [name, act] of [['deleted', h => h.runner.removeSaved(0)], ['moved', h => h.runner.moveSaved(3, 0)], ['itself', h => h.runner.removeSaved(2)], ['alone', () => {}]]) {
    const h = harness({ prefs: { [KEY]: JSON.stringify(['A', 'B', 'C', 'D'].map(P)) } }); h.runner.start('x');
    const p = await h.pane(h.item1), q = await h.pane(h.item1); await settle(40);
    h.runner.editSaved(p.pane(), 2); field(p.pane(), 'scholium-saved-prompt').value = 'C corrected';
    act(h); await settle(10);
    field(p.pane(), 'scholium-saved-prompt').fire('keydown', { key: 'Enter', ctrlKey: true }); await settle(10);
    facts[name] = names(h); h.runner.stop();
  }
  {   // the section drawn again while a new prompt is written; what a dragged prompt carries
    const h = harness({}); h.runner.start('x'); const p = await h.pane(h.item1); await settle(40);
    let carried = null; items(p.pane())[1].fire('dragstart', { dataTransfer: { setData: (t, v) => { carried = v; } } });
    facts.carried = carried === h.runner.savedPrompts()[1].prompt;
    h.runner.editSaved(p.pane(), -1); field(p.pane(), 'scholium-saved-prompt').value = 'half a prompt';
    h.runner.renderPane(p.pane().doc, p.pane().body, h.item1); await settle(20);
    facts.draft = p.pane().savedEdit ? field(p.pane(), 'scholium-saved-prompt').value : null; h.runner.stop();
  }
  const PATH = '/data/scholium/profile.md';
  const editor = async (before = () => {}) => {
    const h = harness({ confirm: false }); h.log.writes[PATH] = '- old rule\n'; h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40); before(h);
    profileFrom(p.pane()); await settle(20);
    return { h, ed: h.runner.editor };
  };
  const gate = () => { let open; const g = new Promise(r => { open = r; }); return [g, open]; };
  {   // typed while the file is written
    const { h, ed } = await editor(); const [g, open] = gate(), write = h.io.writeUTF8;
    ed.input.type('- one\n'); h.io.writeUTF8 = async (p, t, o) => { if (p === PATH) await g; return write(p, t, o); };
    const saving = h.runner.saveProfile(ed); await settle(10); ed.input.type('- one\n- two\n'); open(); await saving;
    facts.saved = [h.log.writes[PATH], ed.dirty, ed.input.value]; const again = await h.runner.saveProfile(ed); facts.savedAgain = [again, h.log.writes[PATH], ed.dirty]; h.runner.stop();
  }
  {   // typed while it is read again
    const { h, ed } = await editor(); h.log.writes[PATH] = '- changed elsewhere\n'; const [g, open] = gate(), read = h.io.readUTF8;
    h.io.readUTF8 = async p => { const t = await read(p); if (p === PATH) await g; return t; };
    const loading = h.runner.loadProfile(ed); await settle(10); ed.input.type('- typed\n'); open(); await loading;
    facts.reread = [ed.input.value, ed.dirty]; h.runner.stop();
  }
  {   // before it is there
    let open = null; const { h, ed } = await editor(x => { x.runner.migratedAll = new Promise(r => { open = r; }); });
    const waiting = ed.input.readOnly; open(); await settle(30); facts.waiting = [waiting, ed.input.readOnly, ed.input.value]; h.runner.stop();
  }
  // a question edited and sent with the check mark, where nothing can be sent: the words are in their box again
  const CONV = '/data/scholium/papers/ATT1/conversations/claude-20261001-120000.jsonl', L = o => JSON.stringify(o) + '\n';
  const turn = (n, words) => L({ type: 'scholium', subtype: 'run', agent: 'claude', user: words, at: 1000 + n }) + L({ type: 'scholium', subtype: 'prompt', text: words, question: n === 1 })
    + L({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1' }) + L({ type: 'assistant', uuid: 'u' + n, session_id: 'S1', message: { content: [{ type: 'text', text: 'answer' }] } })
    + L({ type: 'result', subtype: 'success', is_error: false, result: 'answer', session_id: 'S1' });
  const answeredBy = (id, text) => [ev({ type: 'system', subtype: 'init', apiKeySource: 'none', model: 'claude-opus-5-5', session_id: id }), ev({ type: 'assistant', uuid: 'z', session_id: id, message: { content: [{ type: 'text', text }] } }),
    ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: id, num_turns: 1, usage: {} })];
  const deep = (n, c) => { if (String(n.className || '').split(' ').includes(c)) return n; for (const x of n.children || []) { const r = deep(x, c); if (r) return r; } return null; };
  facts.edits = {};
  for (const [name, opts, before] of [
    ['noFile', {}, h => { h.runner.resolve = async () => null; }],
    ['noApi', {}, h => { h.runner.localApiReady = () => false; }],
    ['cut', { failLogWrites: (p, t, o) => p === CONV && !(o && o.mode) }, () => {}],
    ['changed', {}, h => { h.log.writes[CONV] = turn(1, 'one') + turn(2, 'other words'); h.log.mtimes[CONV] = ++h.log.clock; }],
  ]) {
    const h = harness(Object.assign({ logs: { [CONV]: turn(1, 'one') + turn(2, 'two') } }, opts)); h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40); const said = []; const say = h.runner.sayUnderBox; h.runner.sayUnderBox = function (x, words) { said.push(words); return say.call(this, x, words); };
    deep(p.pane().list.children.filter(c => c.className === 'scholium-run')[1], 'edit-prompt').click(); before(h);
    deep(p.pane().list, 'scholium-edit-input').type('two, much better'); deep(p.pane().list, 'scholium-edit-tools').children[1].click(); await settle(80);
    const now = deep(p.pane().list, 'scholium-edit-input');
    facts.edits[name] = [now ? now.value : null, p.pane().input.value, said.length]; h.runner.stop();
  }
  // a run whose log just stops (Zotero crashed): said, with a way to go on; not while it is going on, nor once another run followed
  {
    const T = '/data/scholium/papers/ATT1/conversations/', A = T + 'annotate-claude-20261220-100000.jsonl', at = Date.now() - 3600000;
    const begun = (user, more, id) => L({ type: 'scholium', subtype: 'run', agent: 'claude', user, at }) + L(Object.assign({ type: 'scholium', subtype: 'prompt', text: user }, more))
      + L({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: id }) + L({ type: 'assistant', uuid: id, session_id: id, message: { content: [{ type: 'text', text: 'half an ans' }] } });
    const logs = { [CONV]: begun('one', { question: true }, 'S1'), [A]: begun('annotate', { annotate: true }, 'S2'),
                   [T + 'index.json']: JSON.stringify({ chat: 'claude-20261001-120000', titles: {}, annotation: { claude: 'annotate-claude-20261220-100000' } }) };
    const h = harness({ logs, scripts: [[...answeredBy('S1', 'whole answer')]] }); h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40); const words = n => (n.children && n.children.length ? n.children.map(words).join('|') : n.textContent || '');
    const said = h.runner.text('interruptedLine');
    facts.cut = { chat: words(p.pane().list).includes(said), state: p.pane().state.textContent, annot: words(p.pane().annot.list).includes(said),
                  card: !!deep(p.pane().annot.list, 'failed') };
    await h.runner.retryFromView(h.runner.viewOf(p.pane(), 'chat')); await settle(20);
    facts.cut.while = words(p.pane().list).split(said).length - 1;
    await settle(400);
    const log = await h.runner.readLog('ATT1', p.pane().shownConv);
    Object.assign(facts.cut, { after: log.entries.filter(e => e.text === said).length, last: log.entries.filter(e => e.kind === 'text').pop().text, result: log.result.is_error }); h.runner.stop();
  }
  // words typed and not sent, and messages waiting, over the end of Zotero: the next session is another harness with the first one's files
  {
    const FILE = '/data/scholium/drafts.json', next = async (from, more = {}) => {
      const h = harness(Object.assign({ logs: Object.assign({}, from) }, more)); h.runner.start('x', !!more.update); const p = await h.pane(h.item1); await settle(60); return { h, p, pane: p.pane() }; };
    const files = h => Object.fromEntries(Object.entries(h.log.writes).filter(([k]) => /\.jsonl?$/.test(k)));
    const a = await next({}); a.pane.input.type('half a question'); await wait(900);
    facts.drafts = { typed: JSON.parse(a.h.log.writes[FILE] || '{}'), later: null };
    const crash = await next(files(a.h));   // without a stop
    facts.drafts.afterCrash = crash.pane.input.value; crash.pane.tabAnnotate.click(); await settle(5); facts.drafts.otherTab = crash.pane.input.value;
    crash.pane.tabChat.click(); await settle(5); crash.pane.input.type('half a question, longer'); crash.h.runner.stop(); await settle(10);
    const quit = await next(files(crash.h)); facts.drafts.afterQuit = quit.pane.input.value;
    quit.pane.input.type(''); await wait(900); const gone = await next(files(quit.h)); facts.drafts.emptied = [gone.pane.input.value, quit.h.log.writes[FILE]];
    a.h.runner.stop(); quit.h.runner.stop(); gone.h.runner.stop();
    // two messages queued behind a run, words in the box, and Zotero is closed
    const b = await next({}, { gateFirst: true }); b.pane.input.type('first'); b.pane.send.click(); await settle(60);
    for (const w of ['second', 'third']) { b.pane.input.type(w); b.pane.send.click(); await settle(30); }
    b.pane.input.type('typed since'); facts.drafts.queued = b.h.runner.queue.length; b.h.runner.stop(); await settle(20);
    const c = await next(files(b.h)); facts.drafts.fromQueue = c.pane.input.value; c.h.runner.stop();
    // the same with the PDF's own row selected
    const row = harness({ gateFirst: true }); row.runner.start('x'); const rp = await row.pane(row.att1); await settle(40);
    for (const w of ['first', 'second']) { rp.pane().input.type(w); rp.pane().send.click(); await settle(60); }
    row.runner.stop(); await settle(20); const again = harness({ logs: files(row) }); again.runner.start('x'); const ap = await again.pane(again.att1); await settle(60);
    facts.drafts.fromPdfRow = ap.pane().input.value; again.runner.stop();
    // an update hands the queue over itself: only what is typed is a draft
    const d = await next({}, { gateFirst: true }); d.pane.input.type('first'); d.pane.send.click(); await settle(60); d.pane.input.type('second'); d.pane.send.click(); await settle(30);
    d.pane.input.type('typed since'); d.h.runner.stop(true); await settle(20); facts.drafts.update = Object.values(JSON.parse(d.h.log.writes[FILE])).map(x => x.text);
    // A PDF's chat and annotation wait behind another paper through an update, then Zotero closes.
    const busy = await next({}, { gateFirst: true }); busy.pane.input.type('busy'); busy.pane.send.click(); await settle(60);
    const pdf = (await busy.h.pane(busy.h.att2)).pane(); await settle(40);
    for (const w of ['first', 'second', 'other']) { pdf.input.type(w); pdf.send.click(); await settle(30); }
    pdf.input.type('typed'); pdf.tabAnnotate.click(); pdf.input.type('extra'); pdf.annotGo.click(); await settle(40);
    pdf.input.type('followup'); pdf.send.click(); await settle(30); busy.h.runner.stop(true); await settle(20);
    const pref = 'extensions.scholium.carryOver', carried = JSON.parse(busy.h.store.get(pref));
    carried.jobs.find(j => j.say === 'other').typedAt = 'ITEM1';   // an unrelated key cannot redirect a draft
    const updated = await next(files(busy.h), { gateFirst: true, update: true, prefs: { [pref]: JSON.stringify(carried) } });
    updated.h.runner.stop(); await settle(20);
    const opened = await next(files(updated.h)), row2 = (await opened.h.pane(opened.h.att2)).pane(); await settle(40);
    const chat = row2.input.value; row2.tabAnnotate.click(); await settle(20);
    facts.drafts.pdfUpdate = [chat, row2.input.value, (await opened.h.pane(opened.h.item2)).pane().input.value]; opened.h.runner.stop();
    // an old one, a damaged file, and a file that was not read before the stop
    const old = JSON.stringify({ '1/PARENT1/chat//': { text: 'long ago', at: Date.now() - 90 * 86400000 } });
    const e = await next({ [FILE]: old }), f = await next({ [FILE]: '{"half' }); f.pane.input.type('new'); f.h.runner.stop(); await settle(10);
    const early = harness({ logs: { [FILE]: old } }); early.runner.start('x'); early.runner.stop(); await settle(20);
    facts.drafts.odd = [e.pane.input.value, Object.values(JSON.parse(f.h.log.writes[FILE])).map(x => x.text), early.log.writes[FILE] === old]; e.h.runner.stop();
  }
  // an edited question whose box leaves the list: the section drawn again, another conversation and back, another section that asks
  // the question again; and Zotero closed meanwhile
  {
    const T2 = turn(1, 'one') + turn(2, 'two'), at = async (more = {}) => { const h = harness(Object.assign({ logs: { [CONV]: T2 } }, more)); h.runner.start('x'); const p = await h.pane(h.item1); await settle(40); return { h, p }; };
    const edit = (p, words) => { deep(p.pane().list.children.filter(c => c.className === 'scholium-run')[1], 'edit-prompt').click(); deep(p.pane().list, 'scholium-edit-input').type(words); };
    const shown = p => { const n = deep(p.pane().list, 'scholium-edit-input'); return n && n.value; };
    const a = await at(); edit(a.p, 'better'); a.h.runner.renderPane(a.p.pane().doc, a.p.pane().body, a.h.item1); await a.h.runner.loadPane(a.p.pane().body); await settle(40);
    const again = shown(a.p); await a.h.runner.chooseConv('ATT1', null); await a.h.runner.showConversation(a.p.pane()); await settle(20); const away = shown(a.p);
    await a.h.runner.chooseConv('ATT1', 'claude-20261001-120000'); await a.h.runner.showConversation(a.p.pane()); await settle(20);
    facts.editKept = { again, away, back: shown(a.p) };
    a.h.runner.stop(); await settle(10); facts.editKept.closed = Object.values(JSON.parse(a.h.log.writes['/data/scholium/drafts.json'])).map(x => x.text);
    const b = await at({ scripts: [answeredBy('S2', 'B')] }), q = await b.h.pane(b.h.item1); await settle(40); edit(b.p, 'mine'); edit(q, 'theirs');
    deep(q.pane().list, 'scholium-edit-tools').children[1].click(); await settle(300);
    facts.editKept.other = [shown(b.p), b.p.pane().input.value, q.pane().input.value]; b.h.runner.stop();
    const c = await at(); edit(c.p, 'dropped'); deep(c.p.pane().list, 'scholium-edit-tools').children[0].click(); c.h.runner.renderPane(c.p.pane().doc, c.p.pane().body, c.h.item1); await c.h.runner.loadPane(c.p.pane().body); await settle(40);
    facts.editKept.cancelled = [shown(c.p), c.h.runner.edits.size]; c.h.runner.stop();
    // the section shows another paper as Zotero closes; the section is gone; nothing was changed in the box
    const FILE = '/data/scholium/drafts.json', disk = h => (h.log.writes[FILE] ? Object.entries(JSON.parse(h.log.writes[FILE])).map(([k, v]) => [k, v.text]) : []);
    const d = await at(); edit(d.p, 'better'); d.h.runner.renderPane(d.p.pane().doc, d.p.pane().body, d.h.item2); await settle(30); d.h.runner.stop(); await settle(10);
    const e = await at(); edit(e.p, 'better'); e.h.runner.dropPane(e.p.pane().body); e.h.runner.stop(); await settle(10);
    const f = await at(); edit(f.p, 'two'); f.h.runner.dropPane(f.p.pane().body); const size = f.h.runner.edits.size; f.h.runner.stop(); await settle(10);
    facts.editKept.elsewhere = [disk(d.h), disk(e.h), size, disk(f.h)];
    // the file cannot be read for a moment: what it holds is not written over; an old copy that stops after the new one started
    const held = JSON.stringify({ '1/ITEM2/chat//': { text: 'of another paper', at: Date.now() } }), g = harness({ logs: { [FILE]: held } }), read = g.io.readUTF8; let locked = true;
    g.io.readUTF8 = async p => { if (p === FILE && locked) throw Object.assign(new Error('locked'), { name: 'OperationError' }); return read(p); };
    g.runner.start('x'); const gp = await g.pane(g.item1); await settle(30); gp.pane().input.type('new'); await wait(900); const during = g.log.writes[FILE] === held; locked = false; await g.runner.loadDrafts(); gp.pane().input.type('new words'); await wait(900);
    facts.editKept.locked = [during, disk(g).map(x => x[1]).sort()]; g.runner.stop();
    const n = await at(); n.h.log.writes[FILE] = JSON.stringify({ '1/ITEM1/chat//claude-20261001-120000': { text: 'of the old copy', at: Date.now() } }); await n.h.runner.loadDrafts(); facts.editKept.late = n.p.pane().input.value; n.h.runner.stop();
  }
  {   // the answer came whole, then the program ended with an error of its own (a hook, the network): one call, no failure
    const h = harness({ scripts: [[...answeredBy('S1', 'whole answer'), 'STDERR:SessionEnd hook timed out\n', 'EXIT:1'], answeredBy('S1', 'asked again')] }); h.runner.NET_WAITS_MS = [10, 10, 10]; h.runner.start('x');
    const p = await h.pane(h.item1); await settle(20); p.pane().input.type('q'); p.pane().send.click(); await wait(150); await settle(100);
    const log = await h.runner.readLog('ATT1', p.pane().shownConv); facts.answeredOnce = [h.log.calls.length, log.turns.at(-1).reply, log.entries.filter(e => e.error).length]; h.runner.stop();
  }
  {   // a draft sent from one section leaves the other one's box too
    const h = harness({ gateFirst: true }); h.runner.start('x'); const p = await h.pane(h.item1), q = await h.pane(h.item1); await settle(30);
    p.pane().input.type('same words'); const mirrored = q.pane().input.value; p.pane().send.click(); p.pane().input.type('and more'); await settle(80);
    facts.bothBoxes = [mirrored, p.pane().input.value, q.pane().input.value, h.runner.queue.length + h.runner.runs.size]; h.runner.stop();
  }
  {   // a paper and its PDF selected together are one
    const h = harness({}); h.runner.start('x');
    const reg = id => ({ id, isRegularItem: () => true }), pdf = (id, parentID) => ({ id, parentID, isRegularItem: () => false, isPDFAttachment: () => true });
    const n = list => h.runner.askable({ ZoteroPane: { getSelectedItems: () => list } }).map(i => i.id);
    facts.papers = [n([reg(1), pdf(2, 1)]), n([reg(1), pdf(2, 1), reg(3), pdf(4, 3)]), n([pdf(2, 1), pdf(4, 3), pdf(5, 3)])]; h.runner.stop();
  }
  process.stdout.write(JSON.stringify(facts)); process.exit(0);
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def stored():
    done = subprocess.run([NODE, "-e", WORLD, str(BOOTSTRAP), str(BOOTSTRAP)], capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


TOKEN = LOAD_PLUGIN + r"""
const vm = require('node:vm');
(async () => {
  const out = {};
  for (const [name, OS, files] of [['new', 'Linux', {}], ['kept', 'Darwin', { 'D/scholium.token': 'A'.repeat(24) }], ['windows', 'WINNT', {}]]) {
    const disk = Object.assign({}, files), modes = {};
    const context = vm.createContext({
      Zotero: { debug() {}, DataDirectory: { dir: 'D' }, Utilities: { randomString: n => 'R'.repeat(n) } }, Services: { appinfo: { OS } },
      PathUtils: { join: (...p) => p.join('/') },
      IOUtils: { exists: async p => p in disk, readUTF8: async p => disk[p], writeUTF8: async (p, t) => { disk[p] = t; }, setPermissions: async (p, m) => { modes[p] = m.toString(8); } },
    });
    loadPlugin(context, process.argv[1]);
    const token = await context.ScholiumEndpoints.loadToken();
    out[name] = { same: Object.values(disk).every(t => t === token), files: Object.keys(disk).sort(), modes };
  }
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exitCode = 1; });
"""


def test_both_files_of_the_token_are_the_users_alone():
    done = subprocess.run([NODE, "-e", TOKEN, str(BOOTSTRAP)], capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    files = ["D/scholium-bridge.token", "D/scholium.token"]
    for name in ("new", "kept"):
        assert out[name] == {"same": True, "files": files, "modes": {f: "600" for f in files}}
    assert out["windows"] == {"same": True, "files": files, "modes": {}}


def test_a_refused_write_is_not_listed_as_done(stored):
    r = stored["refused"]
    assert r["status"] == 500 and r["db"] == ["old A", "old B"] and r["listed"] == ["old A", "old B"]
    assert "reload A true" in r["reloads"], "read from the database again"


def test_a_colleagues_annotation_is_written_anew(stored):
    c = stored["colleague"]
    assert c["status"] == 200 and c["updated"] == ["MINE"] and c["created"] == 1 and c["removed"] == 1 and c["listed"] == 2
    assert c["db"] == [["new mine", "#ffd400", 1, "zotero-scholium"], ["new theirs", "#ff6666", 1, "zotero-scholium"]]


def test_an_annotation_in_the_trash_is_not_there(stored):
    assert stored["trash"] == {"listed": ["old A"], "status": 200, "removed": 0, "db": ["deleted", "new A"]}


def test_a_group_that_was_not_opened_is_loaded(stored):
    assert stored["group"] == {"list": True, "waited": True, "apply": 200}


def test_an_edited_prompt_changes_itself_alone(facts):
    w = lambda *names: [f"{n}:words of {n}" for n in names]
    assert facts["alone"] == w("A", "B") + ["C:C corrected"] + w("D")
    assert facts["deleted"] == w("B") + ["C:C corrected"] + w("D")
    assert facts["moved"] == w("D", "A", "B") + ["C:C corrected"]
    assert facts["itself"] == w("A", "B", "D") + ["C:C corrected"], "deleted meanwhile: kept as a new one"


def test_a_prompt_being_written_survives_a_redraw_and_carries_its_words(facts):
    assert facts["draft"] == "half a prompt" and facts["carried"] is True


def test_the_profile_keeps_what_is_typed_meanwhile(facts):
    assert facts["saved"] == ["- one\n", True, "- one\n- two\n"], "still to be saved"
    assert facts["savedAgain"] == [True, "- one\n- two\n", False]
    assert facts["reread"] == ["- typed\n", True]
    assert facts["waiting"] == [True, False, "- old rule\n"]


def test_an_edited_question_that_was_not_sent_keeps_its_words(facts):
    words = "two, much better"
    assert facts["edits"]["noFile"] == [words, "", 0] and facts["edits"]["noApi"] == [words, "", 0], "Zotero's dialog said why"
    assert facts["edits"]["cut"] == [words, "", 1]
    assert facts["edits"]["changed"] == [None, words, 1], "its question is gone: the box of the conversation"


def test_a_run_that_zotero_did_not_survive_is_not_shown_as_finished(facts):
    cut = facts["cut"]
    assert cut["chat"] and cut["annot"] and cut["card"] and "中断" in cut["state"]
    assert cut["while"] == 1 and cut["after"] == 1, "the retry's own run is no interrupted one"
    assert cut["last"] == "whole answer" and cut["result"] is False


def test_words_not_sent_are_there_after_zotero_was_closed(facts):
    d = facts["drafts"]
    assert [v["text"] for v in d["typed"].values()] == ["half a question"]
    assert d["afterCrash"] == "half a question" and d["otherTab"] == "", "in the box of its own tab"
    assert d["afterQuit"] == "half a question, longer" and d["emptied"] == ["", "{}"]
    assert d["queued"] == 2 and d["fromQueue"] == "second\n\nthird\n\ntyped since" and d["fromPdfRow"] == "second"
    assert d["update"] == ["typed since"]
    assert d["odd"] == ["", ["new"], True]


def test_the_pdf_keeps_its_queued_chat_and_annotation_after_an_update_and_quit(facts):
    assert facts["drafts"]["pdfUpdate"] == ["first\n\nsecond\n\ntyped", "extra\n\nfollowup", "other"]


def test_an_edit_outlives_its_box(facts):
    e = facts["editKept"]
    assert e["again"] == "better" and e["away"] is None and e["back"] == "better", "the section drawn again; another conversation and back"
    assert e["closed"] == ["better"]
    assert e["other"] == [None, "mine", "mine"], "the other section asked the question again: these words are in the box"
    assert e["cancelled"] == [None, 0]
    key = "1/ITEM1/chat//claude-20261001-120000"
    assert e["elsewhere"] == [[[key, "better"]], [[key, "better"]], 0, []], "kept for the paper of the question; an unchanged one is not kept"
    assert e["locked"] == [True, ["new words", "of another paper"]] and e["late"] == "of the old copy"


def test_an_answered_question_is_not_asked_again(facts):
    assert facts["answeredOnce"] == [1, "whole answer", 0]


def test_a_draft_sent_from_one_section_leaves_the_others_box(facts):
    assert facts["bothBoxes"] == ["same words", "and more", "and more", 1], "the box of a conversation is the same in two sections"


def test_a_paper_selected_with_its_pdf_counts_once(facts):
    assert facts["papers"] == [[1], [1, 3], [2, 4, 5]]
