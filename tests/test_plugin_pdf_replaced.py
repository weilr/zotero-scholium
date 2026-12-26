"""A PDF that could not be read (locked, damaged, a scan) and is replaced: each agent's session that was told so is told once that
it can be read now, whoever extracted the text."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const SKILL = '/home/u/.claude/skills/zotero-scholium', SCRIPT_PY = SKILL + '/scripts/scholium.py', OUT = '/data/scholium/papers/ATT1';
const PDF = 'D:/Zotero/storage/ATT1/paper.pdf';
const reply = n => [ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['zotero-scholium'] }),
               ev({ type: 'assistant', uuid: 'u' + n, message: { content: [{ type: 'text', text: '答' + n + '。' }] } }),
               ev({ type: 'result', subtype: 'success', is_error: false, result: '答' + n + '。', session_id: 'S1', num_turns: 1, uuid: 'r' + n })];
const TEXT = 'Index (line numbers of this file)\nmain text: lines 3-3\n#1 The bound holds.\n';
const make = async (extra = {}) => {
  const runs = { extract: [JSON.stringify({ error: 'x', unreadable: 'password' }), 4], text: TEXT };
  const h = harness(Object.assign({ locale: 'zh-CN', env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', SKILL + '/SKILL.md', SCRIPT_PY], scripts: [reply(1), reply(2), reply(3), reply(4), reply(5)],
                                    scriptRuns: runs }, extra));
  const S = h.runner.subprocess(), call = S.call;
  S.call = async o => {
    const ran = await call.call(S, o);
    if (o.arguments.includes('extract') && h.log.writes[OUT + '/sentences.txt']) {
      h.log.writes[OUT + '/sentences.json'] = JSON.stringify({ pdf_sha256: sha256(h.log.writes[PDF] || 'PDF'), rules: 1000, sentences: [{ id: 1, page: 1, text: 'The bound holds.' }], text_sha256: sha256(h.log.writes[OUT + '/sentences.txt']) });
      h.log.mtimes[OUT + '/sentences.json'] = ++h.log.clock;
    }
    return ran;
  };
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(60);
  return { h, p, runs };
};
const replace = (h, runs) => { runs.extract = ['412 sentences\n', 0]; h.log.writes[PDF] = 'without the password'; h.log.mtimes[PDF] = ++h.log.clock; };
const extracts = h => h.log.scriptCalls.filter(c => c.arguments.includes('extract')).length;
const ask = async (p, words = '这篇讲什么？') => { p.pane().input.type(words); p.pane().send.click(); await settle(700); };
const seen = (h, i) => { const s = String(h.log.stdin[i] || ''); return { sent: !!s, told: s.includes('用户换过了 PDF'), extract: s.includes('插件已经运行了 extract'), text: s.includes('The bound holds.'), locked: s.includes('打不开'),
   resumed: ((h.log.calls[i] || {opts:{arguments:[]}}).opts.arguments).includes('--resume') }; };
const chat = h => Object.entries(h.log.writes).filter(([f]) => /conversations\/chat.*jsonl$/.test(f)).map(([, s]) => s).join('');
(async () => {
  const facts = {};
  const scenario = async (n, f) => { try { facts[n] = await f(); } catch (e) { facts[n] = { threw: String(e.stack).slice(0, 600) }; } };
  await scenario('direct', async () => {
    const { h, p, runs } = await make();
    await ask(p); replace(h, runs); await ask(p, '再看');
    return { extracts: extracts(h), one: seen(h, 0), two: seen(h, 1) };
  });
  // the box gets the focus, as it does when the user types: the text is got ready before the question is sent
  await scenario('focus', async () => {
    const { h, p, runs } = await make();
    await ask(p); replace(h, runs);
    p.pane().input.fire('focus'); await settle(300); const ready = extracts(h);
    await ask(p, '再看');
    return { ready, extracts: extracts(h), one: seen(h, 0), two: seen(h, 1), prompt: h.log.stdin[1] };
  });
  // the question after the replacement is edited
  await scenario('edited', async () => {
    const { h, p, runs } = await make();
    await ask(p); replace(h, runs); await ask(p, '再看');
    const g = await make({ logs: Object.assign({}, h.log.writes), logTimes: Object.assign({}, h.log.mtimes), scripts: [reply(3), reply(4)] }); await settle(200);
    g.runs.extract = ['412 sentences\n', 0];
    const pane = g.p.pane(), view = g.h.runner.viewOf(pane, 'chat'), had = g.h.runner.runsOf(view.entries || []).length;
    await g.h.runner.editTurn(view, g.h.runner.runsOf(view.entries)[1].prompt, '改过的问题', null); await settle(700);
    return { had, extracts: extracts(g.h), two: seen(h, 1), edited: seen(g.h, 0), args: g.h.log.calls[0] && g.h.log.calls[0].opts.arguments.filter(a => /resume|fork|u\d$|^S1/.test(a)), prompt: g.h.log.stdin[0] };
  });
  // the session's third question tells nothing again
  await scenario('third', async () => {
    const { h, p, runs } = await make();
    await ask(p); replace(h, runs); await ask(p, '再看'); await ask(p, '还有呢');
    return { extracts: extracts(h), three: seen(h, 2), unread: (chat(h).match(/"unread"/g) || []).length };
  });
  await scenario('extract fails', async () => {
    const { h, p, runs } = await make();
    await ask(p); replace(h, runs); runs.extract = ['boom', 1]; await ask(p, '再看');
    return { extracts: extracts(h), two: seen(h, 1), prompt: h.log.stdin[1] };
  });
  await scenario('same stamp', async () => {
    const { h, p, runs } = await make();
    h.log.writes[PDF] = 'old'; await ask(p);
    h.log.writes[PDF] = 'new'; runs.extract = ['boom', 1]; await ask(p, '再看');
    return { extracts: extracts(h), two: seen(h, 1), prompt: h.log.stdin[1] };
  });
  // a scan (exit 3) that got a text layer, the box clicked as a user does
  await scenario('ocr', async () => {
    const { h, p, runs } = await make(); runs.extract = ['{"error": "no text layer"}', 3];
    p.pane().input.fire('focus'); await settle(200); await ask(p); replace(h, runs);
    p.pane().input.fire('focus'); p.pane().input.type('再'); await settle(300); await ask(p, '再看');
    return { first: String(h.log.stdin[0]).includes('扫描件'), ready: !!h.log.writes[OUT + '/sentences.txt'], two: seen(h, 1), unread: (chat(h).match(/"unread"/g) || []).length };
  });
  // Claude Code was told the PDF is locked; Codex answers the question after the replacement; then Claude Code again
  await scenario('shared', async () => {
    const { h, p, runs } = await make({ codex: { scripts: [CODEX_SCRIPT, CODEX_SCRIPT] } });
    await ask(p); replace(h, runs);
    h.runner.setPref('agent', 'codex'); await ask(p, '再看'); const turns = h.log.codexTurns;
    h.runner.setPref('agent', 'claude'); await ask(p, '还有呢');
    return { extracts: extracts(h), turns, claude: h.log.calls.length, last: seen(h, 1), prompt: h.log.stdin[1] };
  });
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


@pytest.mark.parametrize(("name", "turn"), [("direct", "two"), ("focus", "two"), ("ocr", "two"), ("edited", "edited"), ("shared", "last"), ("extract fails", "two")])
def test_a_session_told_the_pdf_is_unreadable_is_told_that_it_can_be_read_now(facts, name, turn):
    assert facts[name][turn]["resumed"] and facts[name][turn]["told"], facts[name]


def test_it_is_told_once(facts):
    assert not facts["third"]["three"]["told"] and facts["third"]["unread"] == 2
    assert facts["direct"]["extracts"] == facts["focus"]["extracts"] == 2, "extracted again only for the new file"
    assert facts["focus"]["ready"] == 2 and "sentences.txt，直接读它" in facts["focus"]["prompt"] and "运行 extract 读取正文" in facts["extract fails"]["prompt"]


def test_a_changed_pdf_with_the_same_size_and_date_gets_a_second_try(facts):
    attempt = facts["same stamp"]
    assert attempt["extracts"] == 2 and attempt["two"]["told"]
    assert "运行 extract 读取正文" in attempt["prompt"]
