"""Several conversations of a paper beside each other, and what goes with each: its other papers, its draft, its place in the
section; the paper's other section; a hand-over over what the first agent wrote; an update with some of them under way."""
import pytest

from plugin_harness import NODE, run_scenarios
from test_plugin_answers import SCENARIOS as ANSWERS

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = ANSWERS.split("(async () => {")[0] + r"""
const CONFIGS = { [P + 'configs']: JSON.stringify({ claude: [{ id: '1', name: 'Work', dir: B }], codex: [] }) }, FOLDER = { [B + '/settings.json']: '{}' };
const P2 = [{ library: 1, key: 'ATT2', title: 'Other' }];
const names = p => (p.pane().others || []).map(o => o.title);
// each question of a conversation's log with the other papers it went with
const promptsOf = (h, conv) => h.log.writes[CONVS + conv + '.jsonl'].trim().split('\n').map(l => JSON.parse(l)).filter(e => e.type === 'scholium' && e.subtype === 'prompt')
  .map(e => [e.text, e.papers ? e.papers.map(x => x.title) : null]);
(async () => {
await scenario('papersDropped', async () => {
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '3' }, scripts: [held('甲', 'S1'), ok('乙', 'S2'), ok('丙', 'S1')] });
  h.runner.takePapers(p.pane(), P2, 'ATT1'); await h.runner.showConversation(p.pane()); await settle(30);
  await say(p, '比较两篇');
  const A = p.pane().shownConv, inA = names(p);
  p.pane().newChat.click(); await settle(60);
  const fresh = names(p);
  await say(p, '只问一篇');
  const B = p.pane().shownConv;
  await h.runner.openConv(p.pane(), { key: 'ATT1', id: A }); await settle(80);
  const back = names(p);
  p.pane().input.type('接着比较'); p.pane().send.click(); await settle(100);
  const queued = h.runner.queue.map(j => [j.say, j.conv === A, (j.papers || []).map(x => x.title)]);
  h.log.release(); await settle(900);
  const r = { inA, fresh, back, queued, prompts: promptsOf(h, A), prompt3: (h.log.stdin[2] || '').includes('ATT2/paper.json') };
  h.runner.stop();
  return r;
});
await scenario('papersAdded', async () => {
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '3' }, scripts: [ok('甲', 'S1'), held('乙', 'S2'), ok('丙', 'S2')] });
  h.runner.takePapers(p.pane(), P2, 'ATT1'); await h.runner.showConversation(p.pane()); await settle(30);
  await say(p, '比较两篇');
  const A = p.pane().shownConv;
  p.pane().newChat.click(); await settle(60);
  await say(p, '只问一篇');
  const B = p.pane().shownConv, inB = names(p);
  await h.runner.openConv(p.pane(), { key: 'ATT1', id: A }); await settle(80);
  const inA = names(p);
  await h.runner.openConv(p.pane(), { key: 'ATT1', id: B }); await settle(80);
  const back = names(p);
  p.pane().input.type('接着问这一篇'); p.pane().send.click(); await settle(100);
  h.log.release(); await settle(900);
  const r = { inB, inA, back, prompts: promptsOf(h, B), prompt3: (h.log.stdin[2] || '').includes('ATT2/paper.json') };
  h.runner.stop();
  return r;
});
await scenario('papersLost', async () => {
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '3' }, scripts: [ok('甲', 'S1'), held('乙', 'S1'), ok('丙', 'S1')] });
  h.runner.takePapers(p.pane(), P2, 'ATT1'); await h.runner.showConversation(p.pane()); await settle(30);
  await say(p, '比较两篇');
  await say(p, '再比较');
  const A = p.pane().shownConv, inA = names(p);
  if (p.pane().newChat.disabled) return { blocked: true };
  p.pane().newChat.click(); await settle(60);
  const fresh = names(p);
  await h.runner.openConv(p.pane(), { key: 'ATT1', id: A }); await settle(80);
  const back = names(p);
  p.pane().input.type('第三问'); p.pane().send.click(); await settle(100);
  h.log.release(); await settle(900);
  const r = { inA, fresh, back, prompts: promptsOf(h, A), third: (h.log.stdin[2] || '').includes('ATT2/paper.json') };
  h.runner.stop();
  return r;
});
await scenario('papersIntoNew', async () => {
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '3' }, scripts: [held('甲', 'S1'), ok('乙', 'S2')] });
  h.runner.takePapers(p.pane(), P2, 'ATT1'); await h.runner.showConversation(p.pane()); await settle(30);
  await say(p, '比较两篇');
  const A = p.pane().shownConv;
  if (p.pane().newChat.disabled) return { blocked: true };
  p.pane().newChat.click(); await settle(60);
  const fresh = names(p);
  await say(p, '只问这一篇');
  const B = p.pane().shownConv;
  const r = { fresh, other: B !== A, prompts: promptsOf(h, B), second: (h.log.stdin[1] || '').includes('ATT2/paper.json') };
  h.runner.stop();
  return r;
});
await scenario('otherSection', async () => {
  const seed = await start({ scripts: [ok('甲', 'S1')] });
  await say(seed.p, '第一段'); const files = ours(seed.h); seed.h.runner.stop();
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '3' }, logs: files, scripts: [held('乙', 'S1')] });
  const p2 = await h.pane(h.item1, { closest: s => s === 'item-details' ? { tabID: 'tab-r' } : null }); await settle(40);
  const A = p2.pane().shownConv;
  h.runner.paneFor = (w, k, t) => t ? p2.pane() : p.pane();
  h.paneWin.ZoteroPane = { getSelectedItems: () => [], selectItem: async () => {} };
  await h.runner.askPapers(h.paneWin, [h.item1, h.item2]); await settle(60);
  const shown = [p.pane().shownConv, p2.pane().shownConv === A && !!A];
  await say(p2, '在阅读器里接着问', 300);
  const running = { calls: h.log.calls.length, words: words(p2.pane()).join('|'), live: p2.pane().live, busy: p2.pane().busy };
  h.log.release(); await settle(600);
  const end = { shown: p2.pane().shownConv, words: words(p2.pane()).join('|') };
  h.runner.stop();
  return { shown, running, end };
});
await scenario('handAnnotOwn', async () => {
  const { h, p } = await start({ prefs: CONFIGS, logs: FOLDER, scripts: [limited('S1'), ok('高亮 1 条（核心 1 条），页边批注 0 条，剩余警告：无', 'S2')] });
  p.pane().tabAnnotate.click(); await settle(20);
  const before = h.att1.getAnnotations().length;
  h.att1.getAnnotations = () => [];
  p.pane().annotGo.click(); await settle(500);
  const paused = !!h.runner.paused;
  // what the first agent had written before the limit
  h.att1.getAnnotations = () => [h.ann('K1', 'highlight', '#ff6666'), h.ann('K2', 'highlight', '#ffd400')];
  h.runner.chooseConfig('claude', '1'); await settle(100);
  p.pane().handOver.click(); await settle(900);
  const s = h.log.stdin[1] || '';
  const r = { before, paused, says: s.split('\n').filter(l => /本工具的注释/.test(l)), confirmed: h.log.calls[1] && h.log.calls[1].opts.environment.SCHOLIUM_CONFIRMED, confirms: h.log.confirms.length };
  h.runner.stop();
  return r;
});
await scenario('handAnnotQueue', async () => {
  const { h, p } = await start({ scripts: [limited('S1')], codex: { scripts: [CODEX_FOLLOW, CODEX_FOLLOW], newThreads: true } });
  h.att1.getAnnotations = () => [];
  p.pane().tabAnnotate.click(); await settle(20);
  p.pane().agent.change('codex'); await settle(60);
  p.pane().annotGo.click(); await settle(700);
  const codexConv = p.pane().annot.shownConv;
  // a message queued for that session, held (as after a stop)
  const att = h.att1, job = { att, agent: 'codex', say: '把第一条改短', kind: 'annotate', qid: '7', conv: codexConv, title: 't', path: '/x/paper.pdf', parentKey: 'ITEM1' };
  h.runner.queue.push(job); h.runner.heldQueues.add(h.runner.queueKey(job)); h.runner.refresh();
  p.pane().agent.change('claude'); await settle(60);
  p.pane().annotGo.click(); await settle(500);
  const paused = Object.keys(h.runner.paused || {}), waits = h.runner.queue.map(j => [j.kind, j.agent, j.qid || null]);
  p.pane().agent.change('codex'); await settle(60);
  const offer = [p.pane().handOver.hidden, p.pane().handOver.textContent];
  p.pane().handOver.click(); await settle(900);
  const r = { codexConv, paused, waits, offer, after: h.runner.queue.map(j => [j.kind, j.agent, j.qid || null, j.say]), hint: p.pane().hint.textContent, codexTurns: h.log.codexProcs.flatMap(x => x.sent).filter(m => m.method === 'turn/start').length,
              notices: h.log.notices.map(n => n.descriptions).slice(-2), pausedNow: h.runner.paused };
  h.runner.stop();
  return r;
});
await scenario('handQueue', async () => {
  const { h, p } = await start({ scripts: [ok('零', 'S1'), held('x', 'S1').slice(0, 2).concat(limited('S1').slice(1))], codex: { scripts: [CODEX_FOLLOW, CODEX_FOLLOW, CODEX_FOLLOW], newThreads: true } });
  await say(p, '问零');
  await say(p, '问一');
  p.pane().input.type('问二'); p.pane().send.click(); await settle(60);
  p.pane().input.type('问三'); p.pane().send.click(); await settle(60);
  h.log.release(); await settle(300);
  p.pane().agent.change('codex'); await settle(60);
  p.pane().handOver.click(); p.pane().handOver.click(); await settle(1500);
  const turns = h.log.codexProcs.flatMap(x => x.sent).filter(m => m.method === 'turn/start').map(m => m.params.input[0].text.split('\n').filter(l => /^问|用户：问/.test(l)));
  const r = { turns, calls: h.log.calls.length, left: h.runner.queue.length, paused: h.runner.paused, log: (await h.runner.readLog('ATT1', p.pane().shownConv)).turns.map(t => [t.user, t.reply, t.agent]) };
  h.runner.stop();
  return r;
});
await scenario('againSteer', async () => {
  const { h, p } = await start({ prefs: { [P + 'agent']: 'codex' }, codex: { scripts: [[note('turn/started', { threadId: 'T1', turn: { id: 'TURN', status: 'inProgress' } }), 'WAIT'], CODEX_FOLLOW], newThreads: true } });
  await say(p, '总结方法', 500);
  const steered = await h.runner.steerFromPane(p.pane(), '只看第三节'); await settle(40);
  const proc = h.log.codexProcs.find(x => x.sent.some(m => m.method === 'turn/start'));
  const id = h.log.steers[0].expectedTurnId;
  proc.emit(CODEX_FOLLOW.slice(1).map(l => l.split('"TURN"').join(JSON.stringify(id))));
  await settle(600);
  const before = { runs: h.runner.runs.size, turns: (await h.runner.readLog('ATT1', p.pane().shownConv)).turns.map(x => x.user), again: all(p.pane().list, 'again').length };
  const b = all(p.pane().list, 'again')[0];
  if (!b) { h.runner.stop(); return { steered, before }; }
  b.click(); await settle(800);
  const turns = h.log.codexProcs.flatMap(x => x.sent).filter(m => m.method === 'turn/start').map(m => m.params.input[0].text.includes('只看第三节') || m.params.input[0].text.split('\n').slice(-3));
  const r = { steered, before, turns, log: (await h.runner.readLog('ATT1', p.pane().shownConv)).turns.map(x => x.user) };
  h.runner.stop();
  return r;
});
await scenario('update', async () => {
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '2' }, scripts: [held('甲', 'S1'), held('乙', 'S2')] });
  await say(p, '第一段'); const A = p.pane().shownConv;
  p.pane().newChat.click(); await settle(60);
  await say(p, '第二段'); const C = p.pane().shownConv;
  p.pane().newChat.click(); await settle(60);
  await say(p, '第三段', 60);
  p.pane().input.type('第三段的后续'); p.pane().send.click(); await settle(60);
  p.pane().input.type('草稿'); 
  const q = h.runner.queue.map(j => [j.say, j.qid, j.conv]);
  h.runner.stop(true); await settle(60);
  const carry = JSON.parse(h.store.get(P + 'carryOver')).jobs.map(j => [j.say, j.resume, j.conv === A ? 'A' : j.conv === C ? 'C' : j.conv, j.qid, j.newConv]);
  const h2 = harness({ prefs: Object.fromEntries(h.store), logs: h.log.writes, scripts: [ok('甲二', 'S1'), ok('乙二', 'S2'), ok('丙', 'S3'), ok('丙二', 'S3')] });
  h2.runner.start('x', true); const p2 = await h2.pane(h2.item1); await settle(2000);
  const logs = Object.keys(h2.log.writes).filter(f => /conversations\/chat-[^/]*\.jsonl$/.test(f));
  const turns = [];
  for (const f of logs) turns.push((await h2.runner.readLog('ATT1', /(chat-[^/]*)\.jsonl/.exec(f)[1])).turns.map(t => [t.user, t.reply]));
  const r = { q, carry, calls: h2.log.calls.map((c, i) => [resumed(h2, i), (h2.log.stdin[i] || '').split('\n').at(-1).slice(0, 40)]), turns, left: h2.runner.queue.length, shown: words(p2.pane()).join('|') };
  h2.runner.stop();
  return r;
});
await scenario('draft', async () => {
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '1' }, scripts: [held('甲', 'S1'), held('乙', 'S2')] });
  await say(p, '第一段'); const A = p.pane().shownConv;
  p.pane().newChat.click(); await settle(60);
  await say(p, '第二段', 60);
  p.pane().input.type('第二段的草稿');
  await h.runner.openConv(p.pane(), { key: 'ATT1', id: A }); await settle(60);
  const r0 = p.pane().input.value;
  h.log.release(); await settle(500);
  const convs2 = Object.keys(h.log.writes).filter(f => /conversations\/chat-[^/]*\.jsonl$/.test(f)).map(f => /(chat-[^/]*)\.jsonl/.exec(f)[1]).filter(x => x !== A);
  await h.runner.openConv(p.pane(), { key: 'ATT1', id: convs2[0] }); await settle(60);
  const inSecond = p.pane().input.value;
  p.pane().newChat.click(); await settle(60);
  const inNew = p.pane().input.value;
  h.runner.stop();
  return { r0, n: convs2.length, inSecond, inNew };
});
await scenario('wordsLost', async () => {
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '1' }, scripts: [held('甲', 'S1'), ok('乙', 'S2')], failLogWrites: (f, t) => /"subtype":"run"/.test(t) && /第二段/.test(t) });
  await say(p, '第一段'); const A = p.pane().shownConv;
  p.pane().newChat.click(); await settle(60);
  await say(p, '第二段很长的问题', 60);
  await h.runner.openConv(p.pane(), { key: 'ATT1', id: A }); await settle(60);
  h.log.release(); await settle(800);
  const kept = [...h.runner.unsent], locked = !!h.log.lockedOnce;
  p.pane().newChat.click(); await settle(60);
  const inNew = p.pane().input.value;
  p.pane().historyButton.click(); await settle(60);
  const rows = all(p.pane().popover.node, 'scholium-history-title').map(x => x.textContent);
  h.runner.stop();
  return { locked, kept, inNew, rows };
});
await scenario('scroll', async () => {
  const { h, p } = await start({ prefs: { [P + 'maxRuns']: '3' }, scripts: [ok('一', 'S1'), ok('二', 'S1'), ok('三', 'S1'), ok('四', 'S1'), held('甲', 'S2')] });
  for (const q of ['问一', '问二', '问三', '问四']) await say(p, q);
  const B = p.pane().shownConv;
  p.pane().newChat.click(); await settle(60);
  await say(p, '后台的问题');
  h.runner.lastEntries.clear();   // as after a restart: B is shown from its log
  await h.runner.openConv(p.pane(), { key: 'ATT1', id: B }); await settle(80);
  const list = p.pane().list, first = list.children[0];
  list.clientHeight = 10; list.scrollTop = 0;
  h.runner.refresh(); const before = list.scrollTop;
  h.log.release(); await settle(600);
  const r = { shown: p.pane().shownConv === B, runs: h.runner.runs.size, before, after: list.scrollTop, height: list.scrollHeight, same: list.children[0] === first };
  h.runner.stop();
  return r;
});
process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    got = run_scenarios(SCENARIOS, tmp_path_factory)
    assert not {k: v for k, v in got.items() if isinstance(v, dict) and "threw" in v}
    return got


def test_each_conversation_keeps_its_other_papers(facts):
    a = facts["papersDropped"]
    assert a["inA"] == a["back"] == ["Other"] and a["fresh"] == [] and a["queued"] == [["接着比较", True, ["Other"]]] and a["prompt3"] is True
    b = facts["papersAdded"]
    assert b["inB"] == b["back"] == [] and b["inA"] == ["Other"] and b["prompt3"] is False
    c = facts["papersLost"]
    assert c["inA"] == c["back"] == ["Other"] and c["third"] is True and [p[1] for p in c["prompts"]] == [["Other"]] * 3
    d = facts["papersIntoNew"]
    assert d["fresh"] == [] and d["other"] is True and d["second"] is False


def test_the_papers_other_section_goes_to_the_new_conversation_too(facts):
    o = facts["otherSection"]
    assert o["shown"] == [None, False], "Ask Scholium in the library starts a new conversation in the reader's section as well"
    assert o["running"]["live"] is True and "在阅读器里接着问" in o["running"]["words"]
    assert "在阅读器里接着问" in o["end"]["words"] and "乙" in o["end"]["words"]


def test_an_annotation_handed_over_replaces_what_the_first_one_wrote(facts):
    a = facts["handAnnotOwn"]
    assert len(a["says"]) == 1 and "已有 2 条" in a["says"][0] and "cleanup: true" in a["says"][0]
    assert a["confirmed"] == "cleanup_other:K1,K2" and a["confirms"] == 0


def test_an_annotation_is_not_handed_to_an_agent_with_queued_words(facts):
    q = facts["handAnnotQueue"]
    assert q["offer"][0] is True and ["annotate", "codex", "7", "把第一条改短"] in q["after"] and q["codexTurns"] == 1
    assert ["annotate", "claude", None, ""] in q["after"], "Claude Code's annotation waits on"


def test_a_question_handed_over_is_asked_once_with_what_waits_behind_it(facts):
    h = facts["handQueue"]
    assert h["calls"] == 2 and h["left"] == 0 and h["paused"] is None
    assert [t[0] for t in h["log"]] == ["问零", "问一", "问二", "问三"] and [t[2] for t in h["log"]][2:] == ["codex", "codex"]
    assert len(h["turns"]) == 3


def test_answer_again_keeps_the_words_steered_into_it(facts):
    a = facts["againSteer"]
    assert a["steered"] is True and a["turns"][-1] is True and a["log"] == ["总结方法\n\n只看第三节"]


def test_an_update_goes_on_with_every_conversation_once(facts):
    u = facts["update"]
    assert sorted(j[2] or "" for j in u["carry"]) == ["", "", "A", "C"] and u["left"] == 0 and len(u["calls"]) == 4
    assert sorted(t[0][0] for t in u["turns"]) == ["第一段", "第三段", "第二段"]
    assert [t[0] for t in next(t for t in u["turns"] if t[0][0] == "第三段")] == ["第三段", "第三段的后续"]


def test_a_draft_goes_with_the_conversation_it_was_typed_to(facts):
    d = facts["draft"]
    assert d == {"r0": "", "n": 1, "inSecond": "第二段的草稿", "inNew": ""}


def test_words_whose_log_refused_them_are_in_the_new_chats_box(facts):
    w = facts["wordsLost"]
    assert w["locked"] is True and w["inNew"] == "第二段很长的问题" and w["rows"] == ["第一段"]


def test_reading_one_conversation_is_left_alone_when_another_ends(facts):
    s = facts["scroll"]
    assert (s["shown"], s["runs"], s["before"], s["after"], s["same"]) == (True, 0, 0, 0, True)
