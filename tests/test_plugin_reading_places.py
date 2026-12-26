"""The reading place of a conversation (it moves only for the user's own words) and the search over conversations: what is on
screen is found, whatever its formatting, and leads to its paper."""
import pytest

from plugin_harness import NODE, PLUGIN, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
// layout for the lists: heights from the text, a scrollTop kept within its range, nothing kept while hidden
const BaseEl = El;
const L = { W: 300, FORGET: true };
const heightOf = n => {
  if (!n || !n.tagName) return Math.ceil((((n && n.textContent) || '').length * 7) / L.W) * 18;
  if (n.hidden) return 0;
  if (n.tagName === 'img') return n.loadedHeight || 0;
  const own = n._text ? Math.ceil(n._text.length * 7 / L.W) * 18 : 0;
  return own + n.children.reduce((s, c) => s + heightOf(c), 0);
};
El = class extends BaseEl {
  constructor(tag) {
    super(tag);
    delete this.scrollTop; delete this.clientHeight; this._st = 0; this._ch = 100;
  }
  get seen() { for (let x = this; x; x = x.parent) { if (x.hidden || x.detached) return false; } return true; }
  get clientHeight() { return this.seen ? this._ch : 0; }
  set clientHeight(v) { this._ch = v; }
  get scrollHeight() { return this.className === 'scholium-log' ? (this.seen ? Math.max(this._ch, this.children.reduce((s, c) => s + heightOf(c), 0)) : 0) : this.children.length * 20; }
  get scrollTop() { if (!this.seen) { if (L.FORGET) this._st = 0; return 0; } return this.className === 'scholium-log' ? Math.min(this._st, this.scrollHeight - this._ch) : this._st; }
  getBoundingClientRect() {
    if (this.className === 'scholium-log' || !this.parent || this.parent.className !== 'scholium-log') return { top: 0, bottom: 100, height: this.seen ? 100 : 0, left: 0, right: 300, width: 300 };
    const list = this.parent, i = list.children.indexOf(this), top = list.children.slice(0, i).reduce((s, x) => s + heightOf(x), 0) - list.scrollTop, height = heightOf(this);
    return { top, bottom: top + height, height, left: 0, right: 300, width: 300 };
  }
  set scrollTop(v) { if (!this.seen) return; this._st = this.className === 'scholium-log' ? Math.max(0, Math.min(v, this.scrollHeight - this._ch)) : v; }
};
const forget = el => { if (el.className === 'scholium-log') el._st = 0; for (const c of el.children || []) if (c && c.tagName) forget(c); };
const P = 'extensions.scholium.';
const OUTD = '/data/scholium/papers/ATT1', CONVS = OUTD + '/conversations/';
const at = key => `/data/scholium/papers/${key}/conversations/`;
const init = s => ev({ type: 'system', subtype: 'init', apiKeySource: 'none', model: 'claude-opus-5-5', session_id: s });
const ok = (text, s) => [init(s), ev({ type: 'assistant', uuid: 'u-' + text.slice(0, 8), session_id: s, message: { content: [{ type: 'text', text }] } }),
                         ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: s })];
const held = (text, s) => [init(s), 'HOLD', ...ok(text, s).slice(1)];
const mklog = (user, reply, extra = []) => [{ type: 'scholium', subtype: 'run', agent: 'claude', user, at: 1000 }, { type: 'scholium', subtype: 'prompt', text: user, question: true },
  { type: 'system', subtype: 'init', session_id: 'S', model: 'm' }, ...extra, { type: 'assistant', uuid: 'u', session_id: 'S', message: { content: [{ type: 'text', text: reply }] } },
  { type: 'result', subtype: 'success', is_error: false, result: reply, session_id: 'S' }].map(e => JSON.stringify(e)).join('\n') + '\n';
const long = n => ('A sentence of the answer that goes on for a while. ').repeat(n);
const start = async (extra = {}) => {
  const h = harness(extra);
  const show = h.runner.show; h.runner.show = function (el, v) { show.call(this, el, v); if (!v && L.FORGET) forget(el); };
  h.runner.start('x'); const p = await h.pane(h.item1); await settle(60); return { h, p };
};
const say = async (p, text, wait = 400) => { p.pane().input.type(text); p.pane().send.click(); await settle(wait); };
const find = (n, cls) => String(n.className || '').split(' ').includes(cls) ? n : (n.children || []).map(c => find(c, cls)).find(Boolean) || null;
const all = (n, cls) => (String(n.className || '').split(' ').includes(cls) ? [n] : []).concat(...(n.children || []).map(c => all(c, cls)));
const words = v => v.list.children.map(textOf);
const rowEls = p => p.pane().popover.node.children.filter(c => c.className.includes('scholium-history-row'));
const rowsOf = p => p.pane().popover.node.children.filter(c => c.className !== 'scholium-history-search').map(c => c.className.includes('row')
  ? [find(c, 'scholium-history-title').textContent, (find(c, 'scholium-history-time') || {}).textContent || '', (find(c, 'scholium-history-near') || {}).textContent || ''] : c.textContent);
const search = async (h, p, w) => { if (!p.pane().popover) { p.pane().historyButton.click(); await settle(60); } const b = p.pane().popover.search; h.runner.SEARCH_MS = 0; b.value = w; b.fire('input'); await settle(60); await h.runner.renderHistory(p.pane()); return rowsOf(p); };
const place = p => { const l = p.pane().list; return { top: l.scrollTop, end: l.scrollHeight - l.clientHeight }; };
const facts = {};
const scenario = async (name, fn) => {
  try { facts[name] = await fn(); }
  catch (e) { facts[name] = { threw: String(e && e.stack || e).split('\n').slice(0, 5).join(' | ') }; }
};
const done = () => { process.stdout.write(JSON.stringify(facts)); process.exit(0); };

const scroll = (p, to) => { const l = p.pane().list; l.scrollTop = to; l.fire('scroll'); };
const A = 'chat-20261001-100000', C = 'chat-20261002-100000';
const many = Array.from({ length: 10 }, (_, i) => mklog('question ' + i, long(12))).join('');
const two = { [CONVS + A + '.jsonl']: many, [CONVS + C + '.jsonl']: many };
const open = async (h, p, id) => { await h.runner.openConv(p.pane(), { key: 'ATT1', id }); await settle(60); };
const one = (user, reply, extra) => ({ [CONVS + A + '.jsonl']: mklog(user, reply, extra) });
const runTop = (p, i) => p.pane().list.children.slice(0, i).reduce((s, x) => s + heightOf(x), 0);
const runAt = p => { let k = 0; while (runTop(p, k + 1) <= place(p).top) k++; return k; };
(async () => {
  // ---- the place
  for (const reopened of [false, true]) await scenario(reopened ? 'queuedReopened' : 'queuedNew', async () => {
    const { h, p } = await start({ scripts: [held(long(80), 'S1'), held('two', 'S1')] });
    await say(p, 'first'); await say(p, 'second', 60);
    if (reopened) {
      await h.runner.openConv(p.pane(), { key: 'ATT1', id: p.pane().shownConv }); await settle(40);
      // Force a redraw while the next run is still checking the file and has no transcript yet.
      const hash = h.runner.fileHash;
      h.runner.fileHash = async function (path) {
        this.fileHash = hash;
        await this.showConversation(p.pane());
        return hash.call(this, path);
      };
    }
    const go = h.runner.startPanes; let before = null;   // the reader goes up as soon as the answer is there
    h.runner.startPanes = function (run) { scroll(p, 300); before = place(p).top; return go.call(this, run); };
    h.log.release(); await settle(600);
    const r = { before, after: place(p).top, runs: p.pane().list.children.length }; h.runner.stop(); return r;
  });
  await scenario('waits', async () => {
    const { h, p } = await start({ logs: two, prefs: { 'extensions.scholium.maxRuns': '1' }, scripts: [held('other paper', 'S2'), held('mine', 'S')] });
    const q = await h.pane(h.item2); await settle(40);
    await open(h, p, A); await say(q, 'the other paper');
    const from = place(p).top; await say(p, 'my question'); scroll(p, 500);
    h.log.release(); await settle(600);
    const r = { after: place(p).top, runs: p.pane().list.children.length }; h.runner.stop(); return r;
  });
  await scenario('own', async () => {   // the user's words sent while reading further up
    const { h, p } = await start({ logs: two, scripts: [held('mine', 'S')] });
    const q = await h.pane(h.item1); await settle(60);
    await open(h, p, A); await open(h, q, A); scroll(p, 500); scroll(q, 700);
    await say(p, 'my question');
    const a = place(p), b = place(q); h.runner.stop(); return { end: a.top === a.end, other: b.top };
  });
  await scenario('followUps', async () => {
    const { h, p } = await start({ logs: two, scripts: [ok('first', 'S'), ok('second', 'S'), ok('third', 'S')] });
    await open(h, p, A);
    const pane = p.pane(), rows = () => pane.list.children, original = rows().slice();
    const kept = () => original.filter((row, i) => row === rows()[i]).length;
    const again = () => rows().map((row, i) => find(row, 'again') ? i : -1).filter(i => i >= 0);
    await say(p, 'more');   // the open log
    const first = [kept(), again()];
    await say(p, 'go on');   // the same history parsed again, including the previous answer
    const second = [kept(), again()];
    const path = pane.shownPath;
    h.log.writes[path] = h.log.writes[path].replaceAll('question 6', 'updated question');
    await say(p, 'last');
    const updated = textOf(rows()[6]).includes('updated question');
    h.runner.stop(); return { first, second, updated, count: rows().length };
  });
  await scenario('secondTry', async () => {
    const lost = [init('S'), 'HOLD', ev({ type: 'result', subtype: 'error_during_execution', is_error: true, result: 'API Error: Connection error.', session_id: 'S' }), 'EXIT:1'];
    const { h, p } = await start({ logs: two, scripts: [lost, held('mine', 'S')] });
    await open(h, p, A); await say(p, 'my question'); scroll(p, 500);
    h.log.release(); for (let i = 0; i < 30; i++) { await new Promise(r => setTimeout(r, 10)); await settle(5); }
    const r = { after: place(p).top, calls: h.log.calls.length }; h.runner.stop(); return r;
  });
  await scenario('sections', async () => {   // the library's and a reader's
    const { h, p } = await start({ logs: two });
    await open(h, p, A);
    const q = await h.pane(h.item1); await settle(60); await open(h, q, A);
    const inReader = q.pane().list; inReader.isConnected = true; inReader.closest = s => (s === '#zotero-context-pane' ? {} : null);
    scroll(p, 500); p.pane().tabAnnotate.click(); await settle(10);
    await open(h, q, C); await open(h, q, A); const reader = place(q);
    p.pane().tabChat.click(); await settle(10);
    const r = { reader: reader.top === reader.end, back: place(p).top }; h.runner.stop(); return r;
  });
  await scenario('width', async () => {
    const { h, p } = await start({ logs: two });
    await open(h, p, A); scroll(p, runTop(p, 4) + 60); const left = runAt(p);
    await open(h, p, C); L.W = 600; await open(h, p, A); const r = { left, back: runAt(p) }; L.W = 300; h.runner.stop(); return r;
  });
  await scenario('longScroll', async () => {
    const { h, p } = await start({ logs: { [CONVS + A + '.jsonl']: mklog('q', 'a').repeat(128) } });
    const rows = p.pane().list.children;
    rows[64].hidden = true;   // a failed try hidden by the next one
    let reads = 0;
    for (const row of rows) {
      const rect = row.getBoundingClientRect;
      row.getBoundingClientRect = () => { reads++; return row.hidden ? { bottom: 0, height: 0 } : rect.call(row); };
    }
    const places = [63, 65, 110].map(i => {
      reads = 0; scroll(p, runTop(p, i) + heightOf(rows[i]) / 2);
      return { ...p.pane().place.place, reads };
    });
    h.runner.stop(); return places;
  });
  await scenario('switchWhileDrawing', async () => {
    const { h, p } = await start();
    const r = h.runner, make = r.entryNode;
    h.log.writes[CONVS + A + '.jsonl'] = mklog('earlier', 'a lengthy answer').repeat(90);
    h.log.writes[CONVS + C + '.jsonl'] = mklog('latest', 'just this one');
    let drawn = 0, resume, pauseAt = 0;
    r.entryNode = function (doc, entry) {
      if (entry.text === 'a lengthy answer') drawn++;
      return make.call(this, doc, entry);
    };
    r.HISTORY_SLICE_MS = 0;
    h.zotero.Promise.delay = async ms => {
      if (!ms && drawn && !resume) {
        pauseAt = drawn;
        await new Promise(resolve => { resume = resolve; });
      }
    };
    const pending = open(h, p, A); await settle(200);
    await open(h, p, C);
    if (resume) resume();
    await pending;
    const switched = p.pane().shownConv === C && words(p.pane()).length === 1 && words(p.pane())[0].includes('just this one');
    const cancelledAt = drawn;
    await open(h, p, A);
    const rows = words(p.pane()).filter(s => s.includes('a lengthy answer')).length;
    h.runner.stop(); return { pauseAt, cancelledAt, switched, rows, drawn };
  });
  await scenario('closed', async () => {   // the element is out of the page before the plugin hears of it
    const connected = Object.getOwnPropertyDescriptor(El.prototype, 'isConnected'), closest = El.prototype.closest;
    Object.defineProperty(El.prototype, 'isConnected', { configurable: true, get() { return this.seen; }, set() {} });
    El.prototype.closest = function (s) { return this.className === 'scholium-log' ? (this.seen && s === '#zotero-context-pane' ? {} : null) : closest ? closest.call(this, s) : null; };
    const { h, p } = await start({ logs: two });
    await open(h, p, A); scroll(p, 500);
    p.body.detached = true; h.log.sections[0].onDestroy({ body: p.body });
    const kept = [...h.runner.places.keys()].map(k => k.split(':')[0]);
    const q = await h.pane(h.item1); await settle(60); if (q.pane().shownConv !== A) await open(h, q, A);
    const r = { kept, top: place(q).top }; h.runner.stop();
    if (connected) Object.defineProperty(El.prototype, 'isConnected', connected); else delete El.prototype.isConnected;
    El.prototype.closest = closest; return r;
  });
  await scenario('font', async () => {
    const { h, p } = await start({ logs: two });
    await open(h, p, A); const real = h.runner.scaleFont; h.runner.scaleFont = () => { L.W = 200; };
    const before = place(p).end; h.zotero.Prefs.set('fontSize', '1.5');
    const r = { end: place(p).top === place(p).end, grown: place(p).end > before }; L.W = 300; h.runner.scaleFont = real; h.runner.stop(); return r;
  });
  // ---- the search
  await scenario('formatted', async () => {
    const { h, p } = await start({ logs: one('q', '它的**核函数**只看距离[#3]，所以**旋转**不变性成立。The *kernel*-based `score_fn` is **rotation**-invariant [#4][#5], see [the *code*](https://example.org/a). It’s so.') });
    const out = {}; for (const w of ['核函数只看', '只看距离，所以', '旋转不变性', 'kernel-based', 'rotation-invariant', 'score_fn', 'the code', '**旋转**', 'nothing', "it's", 'it’s']) out[w] = (await search(h, p, w)).length > 1;
    h.runner.stop(); return out;
  });
  await scenario('near', async () => {
    const h = harness(), r = h.runner, out = {};
    for (const [k, s] of [['dots', '先看……再看……'], ['ligature', 'ﬁrst oﬃcial eﬀect ½ ™ '], ['math', '𝑥𝑦𝑧 is the vector '], ['accents', 'cafe\u0301 e\u0301te\u0301 '], ['plain', 'before it ']]) {
      const text = s.repeat(30) + 'the ZEBRA stands here' + ' and more'.repeat(20);
      out[k] = r.found(['zebra'], 't', r.searchable(text)) + ':' + r.excerpt(['zebra'], text);
      out[k + ' far'] = 'text:' + r.excerpt(['zebra'], s.repeat(3000) + 'the ZEBRA stands here' + ' and more'.repeat(20));
    }
    return out;
  });
  await scenario('longExcerpt', async () => {
    const r = harness().runner, fold = r.fold;
    let calls = 0;
    r.fold = function (s) { calls++; return fold.call(this, s); };
    const near = r.excerpt(['zebra'], '中ﬁ🙂'.repeat(450) + 'ZEBRA');
    return { near, calls, combined: r.excerpt(['zebra'], 'あｶﾞ'.repeat(900) + 'ZEBRA') };
  });
  await scenario('answers', async () => {
    const J = x => JSON.stringify(x) + '\n', run = { type: 'scholium', subtype: 'run', agent: 'claude', user: 'q', at: 1000 };
    const stopped = J(run) + J({ type: 'scholium', subtype: 'prompt', text: 'why', question: true, quote: { text: 'a quoted giraffe', page: '3' } }) + J({ type: 'scholium', subtype: 'unfinished', text: 'striped because' }) + J({ type: 'scholium', subtype: 'end', outcome: 'cancelled', text: 'x' });
    const said = t => J({ type: 'assistant', message: { content: [{ type: 'text', text: t }] } }), item = i => J({ method: 'item/completed', params: { item: i } });
    const more = J(run) + said('let me look') + J({ type: 'assistant', message: { content: [{ type: 'tool_use', id: 't', name: 'Read', input: {} }] } }) + said('First part.') + said('Second part.') + J({ type: 'result', result: 'Second part.' });
    const codex = J(run) + item({ type: 'agentMessage', text: 'looking around' }) + item({ type: 'commandExecution', command: 'x' }) + item({ type: 'agentMessage', text: 'Codex answers.' }) + J({ type: 'result', result: { a: 1 } }) + 'null\n{"type":"result"}\n';
    const h = harness({ logs: { '/a': stopped, '/b': more, '/c': codex } });
    const texts = {}; for (const f of ['/a', '/b', '/c']) texts[f] = await h.runner.chatText({ path: f, at: 1 });
    return texts;
  });
  await scenario('badLog', async () => {
    const { h, p } = await start({ logs: { [CONVS + A + '.jsonl']: 'null\n' + mklog('one', 'zebra'), [CONVS + C + '.jsonl']: mklog('two', 'zebra') } });
    const real = h.runner.convTitle; h.runner.convTitle = function (k, id) { if (id === C) throw Error('broken'); return real.call(this, k, id); };
    const r = (await search(h, p, 'zebra')).length; h.runner.stop(); return r;
  });
  await scenario('group', async () => {
    const h = harness({ groups: { 5: { groupID: 77 } }, logs: { [at('ATT9_g77') + C + '.jsonl']: mklog('group question', 'zebra answer') } });
    h.groupPaper(5, 'ATT9', 'ITEM9');
    const get = h.zotero.Items.getByLibraryAndKey, lib = h.zotero.Libraries.get; let loaded = 0;
    h.zotero.Items.getByLibraryAndKey = (l, key) => { if (l === 5 && !loaded) throw Error('Item 9 not yet loaded'); return get(l, key); };
    h.zotero.Libraries.get = id => Object.assign(lib.call(h.zotero.Libraries, id) || {}, id === 5 ? { waitForDataLoad: async t => { loaded += t === 'item'; } } : {});
    h.runner.start('x'); const p = await h.pane(h.item1); await settle(40);
    const r = { rows: (await search(h, p, 'zebra')).length, loaded: loaded > 0 }; h.runner.stop(); return r;
  });
  await scenario('secondPdf', async () => {
    const h = harness({ secondPdf: true, logs: { [at('ATT3') + C + '.jsonl']: mklog('about the supplement', 'zebra answer') } });
    const chosen = []; h.runner.start('x'); await h.pane(h.item1); await settle(60);
    const win = { ZoteroPane: { selectItem: async id => { chosen.push(id); } } };
    h.runner.paneFor = () => null;
    await h.runner.goToPaper(win, 'ATT3', 'chat', C); await h.runner.goToPaper(win, 'ATT1', 'chat', A);
    h.runner.stop(); return chosen;
  });
  await scenario('visible', async () => {
    const { h, p } = await start({}); let asked = null;
    p.body.checkVisibility = o => { asked = o; return true; };
    h.runner.paneFor(null, 'ATT1'); h.runner.stop(); return asked;
  });
  // ---- the history
  await scenario('rows', async () => {
    const { h, p } = await start({ scripts: [held('x', 'S1')], logs: { [CONVS + A + '.jsonl']: mklog('one', 'zebra'), [CONVS + C + '.jsonl']: mklog('two', 'zebra') } });
    const q = await h.pane(h.item2); await settle(40); await say(q, 'other');
    p.pane().historyButton.click(); await settle(60);
    let active = null;
    Object.defineProperty(h.paneDoc, 'activeElement', { get: () => active, set: v => { active = v; } });
    El.prototype.focus = function () { active = this; };
    h.paneDoc.activeElement = rowEls(p)[2].children[1];   // the second conversation's rename button
    h.log.release(); await settle(300);
    const r = { focused: rowEls(p).map(row => row.children.map(b => b === active)) };
    for (let i = 0; i < 40; i++) h.runner.queue.push({ att: Object.assign({}, h.att2, { key: 'W' + i, id: 'W' + i }), kind: 'annotate', annotate: true, title: 'Waiting paper ' + i });
    await h.runner.renderHistory(p.pane());
    const list = rowsOf(p); r.others = list.slice(0, 8).map(x => (typeof x === 'string' ? x : x[0])); h.runner.queue.length = 0; h.runner.stop(); return r;
  });
  // Zotero 7 draws a reader's first section before it has its size: the list is at its end once it has one, and the box is
  // as high as its words then; a list read further up stays there
  await scenario('sized', async () => {
    const { h, p } = await start({ logs: two });
    const l = p.pane().list, input = p.pane().input; l._ch = 100000; await open(h, p, A); const flat = place(p);
    l._ch = 100; h.resize(l); const end = place(p);
    scroll(p, 500); l._ch = 200; h.resize(l); const kept = place(p).top; l._ch = 100;
    let fits = 0; const fit = h.runner.fitBox; h.runner.fitBox = function (x) { fits++; return fit.call(this, x); };
    input._ch = 0; Object.defineProperty(input, 'clientWidth', { configurable: true, get() { return this.cw || 0; } });
    h.resize(input); input.cw = 284; h.resize(input); h.resize(input); const first = fits; input.cw = 567; h.resize(input);
    const watched = () => h.observers.resize.filter(o => !o.off && (o.els.includes(l) || o.els.includes(input))).length, during = watched();
    h.log.sections[0].onDestroy({ body: p.body });
    const r = { flat: flat.top, end: end.top === end.end && end.end > 0, kept, first, fits, during, after: watched() }; h.runner.stop(); return r;
  });
  // ---- a later review
  await scenario('compact', async () => {
    const { h, p } = await start({ logs: two, scripts: [held('mine', 'S')] });
    await open(h, p, A); scroll(p, 500); await say(p, '/compact'); const a = place(p); h.runner.stop(); return a.top === a.end;
  });
  await scenario('confirmed', async () => {
    const { h, p } = await start({ logs: two, scripts: [held('mine', 'S')] });
    await open(h, p, A); scroll(p, 500);
    h.runner.heldBack.set('ATT1/' + A, { keys: { cleanup_other: ['K1'] }, seq: 0 }); h.runner.refresh();
    p.pane().heldRow.children[2].click(); await settle(400); const a = place(p); h.runner.stop(); return a.top === a.end;
  });
  await scenario('intro', async () => {   // Claude's session left further up, Codex has none, back
    const S = 'annotate-claude-20261001-100000';
    const { h, p } = await start({ logs: { [CONVS + S + '.jsonl']: many, [CONVS + 'index.json']: JSON.stringify({ current: {}, titles: {}, annotation: { claude: S } }) } });
    p.pane().tabAnnotate.click(); await settle(60);
    const v = p.pane().annot; v.list.scrollTop = 500; v.list.fire('scroll');
    p.pane().agent.change('codex'); await settle(80); const none = v.shownConv;
    p.pane().agent.change('claude'); await settle(80); const r = { none, top: v.list.scrollTop }; h.runner.stop(); return r;
  });
  await scenario('sameTitle', async () => {   // two conversations with one title, drawn again
    const { h, p } = await start({ logs: { [CONVS + A + '.jsonl']: mklog('same', 'older'), [CONVS + C + '.jsonl']: mklog('same', 'newer') } });
    let active = null; Object.defineProperty(h.paneDoc, 'activeElement', { get: () => active, set: v => { active = v; } }); El.prototype.focus = function () { active = this; };
    p.pane().historyButton.click(); await settle(60);
    active = rowEls(p)[1].children[2]; const of = rowEls(p)[1].of;
    await h.runner.renderHistory(p.pane()); const same = rowEls(p)[1].children[2] === active;
    active.click(); await settle(60); const gone = [...h.runner.deleting.values()].map(d => 'ATT1/' + d.id);
    const undo = rowEls(p).some(r => /deleted/.test(r.className) && r.children.includes(active));
    h.runner.stop(); return { same, right: gone.length === 1 && gone[0] === of, undo };
  });
  await scenario('excerpts', async () => {   // only for the conversations shown
    const logs = {}; for (let i = 0; i < 60; i++) logs[at('ATT2') + `chat-20261001-1${String(i).padStart(5, '0')}.jsonl`] = mklog('q' + i, 'zebra ' + i);
    const { h } = await start({ logs }); let n = 0; const real = h.runner.excerpt; h.runner.excerpt = function (...a) { n++; return real.apply(this, a); };
    const r = await h.runner.searchChats('zebra', ['ATT1']); h.runner.stop(); return { others: r.others.length, more: r.more, n, near: r.others.every(c => /zebra/.test(c.near)) };
  });
  await scenario('exits', async () => {   // the answer came, then the program failed
    const { h, p } = await start({ scripts: [[...ok('So.\n\nThe secret conclusion.', 'S1'), 'EXIT:1']] });
    await say(p, 'q'); await settle(300);
    const end = Object.entries(h.log.writes).filter(([f]) => /chat.*jsonl$/.test(f)).flatMap(([, s]) => s.split('\n')).filter(l => l.includes('"end"')).map(l => JSON.parse(l).text);
    h.runner.stop(); return end;
  });
  await scenario('composing', async () => {
    const { h, p } = await start({ logs: one('q', 'zebra') }); let n = 0;
    p.pane().historyButton.click(); await settle(60); h.runner.SEARCH_MS = 0; h.runner.renderHistory = async () => { n++; };
    const b = p.pane().popover.search; b.value = 'ze'; b.fire('input', { isComposing: true }); await new Promise(r => setTimeout(r, 30)); const during = n;
    b.fire('compositionend'); await new Promise(r => setTimeout(r, 30)); const r = { during, after: n }; h.runner.stop(); return r;
  });
  done();
})();
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_a_reader_further_up_stays_there(facts):
    for name in ("queuedNew", "queuedReopened"):
        f = facts[name]
        assert f["before"] == f["after"] == 300 and f["runs"] == 2, (name, f)
    assert facts["waits"] == {"after": 500, "runs": 11}, "a message that waited for a free place"
    assert facts["secondTry"] == {"after": 500, "calls": 2}


def test_the_users_own_words_go_to_the_end_where_they_were_sent(facts):
    assert facts["own"] == {"end": True, "other": 700}


def test_follow_ups_keep_unchanged_rows_and_move_answer_again_to_the_new_tail(facts):
    assert facts["followUps"] == {"first": [9, [10]], "second": [9, [11]], "updated": True, "count": 13}


def test_the_librarys_place_and_a_readers_are_two(facts):
    assert facts["sections"] == {"reader": True, "back": 500}


def test_the_place_is_the_run_read_whatever_its_height(facts):
    assert facts["width"] == {"left": 4, "back": 4}


def test_scrolling_a_long_conversation_finds_the_visible_run_without_measuring_every_row(facts):
    places = facts["longScroll"]
    assert [(p["run"], p["into"]) for p in places] == [(63, 0.5), (65, 0.5), (110, 0.5)]
    assert max(p["reads"] for p in places) < 16


def test_large_histories_yield_and_stop_when_another_chat_opens(facts):
    f = facts["switchWhileDrawing"]
    assert 0 < f["pauseAt"] == f["cancelledAt"] < 90
    assert f["switched"] and f["rows"] == 90 and f["drawn"] == f["pauseAt"] + 90


def test_a_section_taken_out_of_the_page_keeps_its_place(facts):
    assert facts["closed"] == {"kept": ["reader"], "top": 500}, "a reader's tab that was closed"


def test_a_larger_font_keeps_the_end_in_view(facts):
    assert facts["font"] == {"end": True, "grown": True}


def test_words_split_by_formatting_and_citations_are_found(facts):
    f = dict(facts["formatted"])
    assert f.pop("nothing") is False and all(f.values()), f


def test_the_excerpt_shows_the_words_found(facts):
    for name, near in facts["near"].items():
        assert "ZEBRA stands here" in near and near.startswith("text:…"), (name, near)


def test_a_distant_hit_preserves_the_context_without_folding_every_character(facts):
    hit = facts["longExcerpt"]
    assert hit["near"] == "…" + "中ﬁ🙂" * 6 + "ZEBRA"
    assert hit["combined"] == "…" + "あｶﾞ" * 8 + "ZEBRA"
    assert hit["calls"] < 100


def test_what_a_conversation_shows_is_searched(facts):
    a = facts["answers"]
    assert a["/a"].split("\n") == ["a quoted giraffe", "why", "striped because"]
    assert a["/b"] == "First part.\nSecond part." and "let me look" not in a["/b"]
    assert a["/c"].strip() == "Codex answers."


def test_one_damaged_log_does_not_end_the_search(facts):
    assert facts["badLog"] == 2, "the heading and the other conversation"


def test_a_group_that_was_not_opened_is_searched(facts):
    assert facts["group"] == {"rows": 2, "loaded": True}


def test_a_second_pdf_is_selected_itself(facts):
    assert facts["secondPdf"] == ["ATT3", "ITEM1"]
    assert facts["visible"] == {"visibilityProperty": True, "checkVisibilityCSS": True}, "the name on Zotero 10, and the one on Zotero 7"


def test_the_list_and_the_box_follow_the_size_they_get(facts):
    assert facts["sized"] == {"flat": 0, "end": True, "kept": 500, "first": 1, "fits": 2, "during": 2, "after": 0}


def test_the_words_of_an_empty_box_are_as_strong_on_zotero_7():
    css = (PLUGIN / "content" / "scholium.css").read_text(encoding="utf-8")
    rule = css[css.index(".scholium-input::placeholder"):]
    rule = rule[:rule.index("}")]
    assert ".scholium-history-search::placeholder" in rule and "opacity: 1" in rule and "var(--fill-secondary)" in rule


def test_every_way_of_sending_goes_to_the_end(facts):
    assert facts["compact"] is True and facts["confirmed"] is True


def test_the_annotation_tab_keeps_its_place_while_the_other_agent_has_no_session(facts):
    assert facts["intro"] == {"none": None, "top": 500}


def test_the_focus_stays_on_its_conversation_when_titles_are_the_same(facts):
    assert facts["sameTitle"] == {"same": True, "right": True, "undo": True}, "and goes to Undo once it is deleted"


def test_the_words_around_a_hit_are_made_for_the_rows_shown(facts):
    assert facts["excerpts"] == {"others": 40, "more": 20, "n": 40, "near": True}


def test_a_program_that_fails_after_its_answer_is_no_failure(facts):
    assert facts["exits"] == [], "nor is the answer's last line given as a reason"


def test_the_historys_rows(facts):
    r = facts["rows"]
    assert r["focused"] == [[False, False, False], [False, True, False]], "the row with the focus has it again, on the same button"
    assert r["others"][0] == "其他论文" and r["others"][6] == "另有 35 个没有列出" and len(r["others"]) == 8
    assert facts["composing"] == {"during": 0, "after": 1}
    for path in (PLUGIN / "content" / "i18n").glob("*.js"):
        assert "moreRows: n =>" in path.read_text(encoding="utf-8"), path.name
