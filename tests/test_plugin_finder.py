"""Finding a conversation: the history's search over the paper shown and the others, the runs of other papers in it, the way
to a paper, the notification that leads there; the place a conversation is read at; Zotero's font size."""
import re

import pytest

from plugin_harness import NODE, PLUGIN, run_scenarios
from test_plugin_answers import SCENARIOS as ANSWERS

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = ANSWERS.split("(async () => {")[0] + r"""
const log = (user, reply, extra = []) => [{ type: 'scholium', subtype: 'run', agent: 'claude', user, at: 1000 }, { type: 'scholium', subtype: 'prompt', text: user, question: true },
  { type: 'system', subtype: 'init', session_id: 'S', model: 'm' }, { type: 'user', message: { content: [{ type: 'tool_result', content: 'steps with Zebra' }] } }, ...extra,
  { type: 'result', subtype: 'success', is_error: false, result: reply, session_id: 'S' }].map(e => JSON.stringify(e)).join('\n') + '\n';
const at = key => `/data/scholium/papers/${key}/conversations/`;
const LOGS = { [at('ATT1') + 'chat-20261001-100000.jsonl']: log('核函数为什么不变', '因为它只看距离 [#3]。The Kernel is rotation invariant.'),
               [at('ATT1') + 'chat-20261002-100000.jsonl']: log('用了哪些数据', 'ImageNet 和 COCO'),
               [at('ATT2') + 'chat-20261003-100000.jsonl']: log('训练成本多少', '用 ImageNet 训练了三天'),
               [at('ATT2') + 'annotate-claude-20261003-110000.jsonl']: log('ImageNet 批注', 'x'),
               [at('GONE9999') + 'chat-20261004-100000.jsonl']: log('ImageNet 的旧论文', 'x') };
const rowsOf = p => p.pane().popover.node.children.filter(c => c.className !== 'scholium-history-search').map(c => c.className.includes('row')
  ? [find(c, 'scholium-history-title').textContent, find(c, 'scholium-history-time').textContent.replace(/^.*\d\d:\d\d$/, 'T'), (find(c, 'scholium-history-near') || {}).textContent || ''] : c.textContent);
const search = async (h, p, words) => { const b = p.pane().popover.search; h.runner.SEARCH_MS = 0; b.value = words; b.fire('input'); await settle(40); await h.runner.renderHistory(p.pane()); return rowsOf(p); };
(async () => {
  await scenario('search', async () => {
    const { h, p } = await start({ logs: LOGS });
    p.pane().historyButton.click(); await settle(60);
    const all = rowsOf(p), box = p.pane().popover.search;
    const r = { all, both: await search(h, p, 'imagenet'), title: await search(h, p, '核函数'), near: await search(h, p, 'KERNEL rotation'), two: await search(h, p, 'imagenet 三天'),
                steps: await search(h, p, 'zebra'), none: await search(h, p, 'nothing such'), same: p.pane().popover.search === box && p.pane().popover.node.children[0] === box, reads: h.runner.chatTexts.size };
    let stopped = false; box.fire('keydown', { key: 'Escape', preventDefault() {}, stopPropagation() { stopped = true; } }); await settle(60);
    r.escape = [stopped, box.value, rowsOf(p).length === all.length, !!p.pane().popover];
    // one of the paper shown
    await search(h, p, '数据'); all_rows(p)[0].children[0].click(); await settle(80);
    r.opened = [p.pane().shownConv, p.pane().popover];
    h.runner.stop();
    return r;
  });
  await scenario('release', async () => {
    const { h, p } = await start({ logs: LOGS });
    const open = async () => { p.pane().historyButton.click(); await settle(60); };
    await open();
    const hits = await search(h, p, 'imagenet');
    const sizes = [h.runner.chatTexts.size];
    h.runner.closePopover(p.pane(), 'history');
    await open(); h.fire(); await settle(50);
    sizes.push(h.runner.chatTexts.size);   // a quick return keeps the cache
    h.runner.closePopover(p.pane(), 'history');
    h.fire(); await settle(50);
    sizes.push(h.runner.chatTexts.size);
    await open();
    const again = await search(h, p, 'imagenet');
    h.runner.stop();
    return { sizes, same: JSON.stringify(hits) === JSON.stringify(again) };
  });
  await scenario('indexed', async () => {
    const a = 'chat-20261001-100000', b = 'chat-20261002-100000', file = id => at('ATT1') + id + '.jsonl';
    const h = harness({ logs: { [file(a)]: log('a', 'first evidence'), [file(b)]: log('b', 'other evidence'),
      [at('ATT1') + 'index.json']: JSON.stringify({ titles: { [a]: 'Kernel A', [b]: 'Kernel B' } }) }, logTimes: { [file(a)]: 1, [file(b)]: 2 } });
    const query = async words => (await h.runner.searchChats(words, ['ATT1'])).mine.map(c => [c.title, c.near]);
    const reads = () => h.log.reads.filter(p => p.endsWith('.jsonl')).length;
    const titles = await query('kernel'), byTitle = reads(), mixed = await query('kernel evidence');
    const plain = await query('first evidence'), chars = h.runner.chatTexts.get(file(a)).folded.length;
    const warm = reads();
    h.log.writes[file(a)] += log('more', 'additional evidence');   // same timestamp, different size
    return { titles, byTitle, mixed, plain, chars, warm, added: await query('additional'), total: reads() };
  });
  await scenario('cancelled', async () => {
    const h = harness({ logs: { [at('ATT2') + 'index.json']: '{}' } }), children = h.io.getChildren;
    const dirs = [];
    let going = false;
    h.io.getChildren = async dir => {
      dirs.push(dir);
      if (dir === h.runner.convDir('ATT1')) going = false;
      return children(dir);
    };
    const search = () => h.runner.searchChats('missing', ['ATT1'], () => going);
    const before = await search(), reads = dirs.length;
    going = true;
    const during = await search();
    return { before, reads, during, later: dirs.includes(h.runner.convDir('ATT2')) };
  });
  // another paper's: that paper is selected, its chat goes to the conversation found
  await scenario('elsewhere', async () => {
    const { h, p } = await start({ logs: LOGS });
    const q = await h.pane(h.item2); await settle(60);
    q.pane().tabAnnotate.click(); await h.runner.chooseConv('ATT2', null); await settle(20);
    h.runner.paneFor = (w, key) => (key === 'ATT2' ? q.pane() : p.pane());
    p.pane().doc.defaultView.ZoteroPane = { selectItem: async id => h.log.selected.push(id) };
    p.pane().historyButton.click(); await settle(60);
    await search(h, p, '训练成本');
    let gone = null; const go = h.runner.goToPaper; h.runner.goToPaper = function (...a) { return gone = go.apply(this, a); };
    all_rows(p)[0].children[0].click(); await gone; await settle(40);
    const r = { selected: h.log.selected.slice(-1)[0] === h.item2.id, conv: q.pane().shownConv, tab: q.pane().tab, words: words(q.pane()).join('|').includes('训练成本'), closed: !p.pane().popover };
    h.runner.stop();
    return r;
  });
  // what runs or waits for other papers is at the top, and follows their end
  await scenario('runs', async () => {
    const { h, p } = await start({ prefs: { [P + 'maxRuns']: '1' }, scripts: [held('甲', 'S1'), ok('乙', 'S2')] });
    const q = await h.pane(h.item2); await settle(40);
    await say(q, '另一篇的问题');
    p.pane().historyButton.click(); await settle(60);
    const running = rowsOf(p), own = q.pane().historyButton.click(); await settle(60);
    const inOwn = rowsOf(q);
    h.log.release(); await settle(500);
    const r = { running, inOwn, after: rowsOf(p) };
    h.runner.stop();
    return r;
  });
  await scenario('notified', async () => {
    const h = harness({ scripts: [ok('甲', 'S1')] });
    let listener = null, shown = null;
    const svc = { showAlertNotification: (img, title, body, clickable, cookie, l) => { listener = l; shown = [title, clickable]; } };
    h.runner.start('x'); const p = await h.pane(h.item1); await settle(60);
    h.runner.focused = () => false; h.setAlerts(svc);
    await say(p, '问一');
    const gone = []; h.runner.goToPaper = async (win, key, kind, conv) => { gone.push([key, kind, conv === p.pane().shownConv]); return true; };
    listener.observe(null, 'alertshow', ''); listener.observe(null, 'alertclickcallback', ''); await settle(20);
    const r = { clickable: shown[1], gone };
    h.runner.stop();
    return r;
  });

  await scenario('place', async () => {
    const many = Array.from({ length: 12 }, (_, i) => log('问' + i, '答' + i)).join('');
    const { h, p } = await start({ logs: { [CONVS + 'chat-20261001-100000.jsonl']: many, [CONVS + 'chat-20261002-100000.jsonl']: many }, scripts: [held('甲', 'S'), ok('乙', 'S'), ok('丙', 'S')] });
    const A = 'chat-20261001-100000', C = 'chat-20261002-100000', list = () => p.pane().list, open = async id => { await h.runner.openConv(p.pane(), { key: 'ATT1', id }); await settle(60); };
    await open(A);
    const end = list().scrollTop === list().scrollHeight;
    list().scrollTop = 40; await open(C);
    const other = list().scrollTop === list().scrollHeight; await open(A);
    const back = list().scrollTop;
    list().scrollTop = list().scrollHeight - 100; await open(C); await open(A);
    const wasAtEnd = list().scrollTop === list().scrollHeight;
    list().scrollTop = 40; p.pane().tabAnnotate.click(); await settle(10); list().scrollTop = 0; p.pane().tabChat.click(); await settle(10);
    const tab = list().scrollTop;
    // the user's own message goes to the end; one that waited does not take the reader away
    await say(p, '新问题'); const sent = list().scrollTop === list().scrollHeight;
    p.pane().input.type('排队的'); p.pane().send.click(); await settle(60);
    list().scrollTop = 40; h.log.release(); await settle(800);
    const r = { end, other, back, wasAtEnd, tab, sent, queued: list().scrollTop, asked: words(p.pane()).join('|').includes('排队的') };
    h.runner.stop();
    return r;
  });
  await scenario('font', async () => {
    const { h } = await start({});
    const win = h.zotero.getMainWindow(), scale = () => win.document.documentElement.style['scholium-scale'];
    const first = scale(); h.zotero.Prefs.set('fontSize', '1.3'); await settle(5); const later = scale();
    h.runner.stop(); h.zotero.Prefs.set('fontSize', '1.5'); await settle(5);
    return { first, later, stopped: scale() };
  });
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
function all_rows(p) { return p.pane().popover.node.children.filter(c => c.className.includes('scholium-history-row')); }
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    got = run_scenarios(SCENARIOS, tmp_path_factory)
    assert not {k: v for k, v in got.items() if isinstance(v, dict) and "threw" in v}
    return got


def test_the_search_finds_titles_and_words_in_every_paper(facts):
    s = facts["search"]
    assert {r[0] for r in s["all"] if isinstance(r, list)} == {"用了哪些数据", "核函数为什么不变"}
    assert s["both"][0] == "这篇论文" and s["both"][1][0] == "用了哪些数据" and "ImageNet 和 COCO" in s["both"][1][2]
    assert s["both"][2] == "其他论文" and s["both"][3][0] == "训练成本多少" and s["both"][3][2].startswith("Paper ITEM2 · ") and len(s["both"]) == 4, \
        "not an annotation session, nor a paper that is gone"
    assert s["title"] == ["这篇论文", ["核函数为什么不变", s["title"][1][1], ""]]
    assert "[#3]" not in s["near"][1][2] and "The Kernel is rotation invariant" in s["near"][1][2]
    assert [r[0] for r in s["two"] if isinstance(r, list)] == ["训练成本多少"], "all the words"
    assert s["steps"] == s["none"] == ["没有找到。"], "the agent's steps are not searched"
    assert s["same"] is True and s["escape"] == [True, "", True, True], "Esc empties the box first"
    assert s["opened"] == ["chat-20261002-100000", None]


def test_search_releases_cached_conversations_after_the_history_is_left_closed(facts):
    r = facts["release"]
    first, warm, closed = r["sizes"]
    assert first > 0 and warm == first and closed == 0 and r["same"]


def test_indexed_titles_skip_log_reads_and_mixed_matches_keep_their_excerpts(facts):
    s = facts["indexed"]
    assert s["titles"] == [["Kernel B", ""], ["Kernel A", ""]] and s["byTitle"] == 0
    assert s["mixed"] == [["Kernel B", "b other evidence"], ["Kernel A", "a first evidence"]] and s["warm"] == 2


def test_unformatted_text_keeps_one_copy_for_multiword_search(facts):
    s = facts["indexed"]
    assert s["plain"] == [["Kernel A", "a first evidence"]]
    assert s["chars"] == len("a\nfirst evidence")


def test_a_larger_log_is_searched_again_even_with_the_same_timestamp(facts):
    s = facts["indexed"]
    assert s["added"] == [["Kernel A", "a first evidence more additional evidence"]] and s["total"] == 3


def test_a_cancelled_search_stops_even_between_papers_without_any_chats(facts):
    assert facts["cancelled"] == {"before": None, "reads": 0, "during": None, "later": False}


def test_a_conversation_of_another_paper_opens_there(facts):
    assert facts["elsewhere"] == {"selected": True, "conv": "chat-20261003-100000", "tab": "chat", "words": True, "closed": True}


def test_the_runs_of_other_papers_come_first(facts):
    r = facts["runs"]
    assert r["running"][:2] == ["其他论文", ["Paper ITEM2", "正在回答", ""]] and "其他论文" not in r["inOwn"]
    assert "其他论文" not in r["after"]


def test_the_systems_notification_leads_to_its_paper(facts):
    assert facts["notified"] == {"clickable": True, "gone": [["ATT1", "chat", True]]}


def test_a_conversation_is_read_on_where_it_was_left(facts):
    p = facts["place"]
    assert p["end"] and p["other"] and p["back"] == 40 and p["wasAtEnd"] and p["tab"] == 40
    assert p["sent"] is True and p["asked"] is True and p["queued"] == 40


def test_the_text_follows_zoteros_font_size(facts):
    assert facts["font"] == {"first": "1", "later": "1.3", "stopped": "1.3"}
    css = (PLUGIN / "content" / "scholium.css").read_text(encoding="utf8")
    assert not re.search(r"font-size: [1-9][\d.]*px", css) and css.count("var(--scholium-scale, 1)") > 30
