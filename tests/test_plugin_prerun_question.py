"""A question's first step run by the plugin before the agent starts: `extract` of each of its papers whose output folder
has no sentences.txt yet, the paper shown first, one after the other within one time, with the command the prompt names,
the agent's environment and the skill's script the agent finds; `status` is left to the agent. On success the prompt has
the paper's text; for a scanned PDF it says the paper is a scan without a text layer; a failure or a timeout leaves extract
to the agent; ■ stops it; the live line says the PDF is being read."""
import re

import pytest

from plugin_harness import NODE, run_scenarios
from zotero_scholium import cli

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const SKILL = '/home/u/.claude/skills/zotero-scholium';
const SCRIPT_PY = SKILL + '/scripts/scholium.py';
const OUT = '/data/scholium/papers/ATT1';
const init = ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['zotero-scholium'] });
const ending = text => [said(text), ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: 'S1', num_turns: 3 })];
const has = (n, cls) => typeof n.className === 'string' && n.className.split(' ').includes(cls);
const find = (n, cls) => has(n, cls) ? n : (n.children || []).map(c => find(c, cls)).find(Boolean) || null;
const base = (extra = {}) => Object.assign({ env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', SKILL + '/SKILL.md', SCRIPT_PY],
                                             scripts: [[init, ...ending('答。')]] }, extra);
const calls = h => h.log.scriptCalls.map(o => ({ command: o.command, args: o.arguments, workdir: o.workdir,
                                                  port: (o.environment || {}).SCHOLIUM_ZOTERO_PORT || null }));
const ask = async (h, words = '这篇讲什么？') => {
  const p = await h.pane(h.item1); await settle(40);
  p.pane().input.type(words); p.pane().send.click();
  return p;
};
// the items list's context menu, there before the plugin starts, for a question about two papers (Ask Scholium)
const withMenu = h => {
  const win = h.zotero.getMainWindow();
  const popup = new El('menupopup');
  popup.id = 'zotero-itemmenu';
  win.document.documentElement.append(popup);
  win.ZoteroPane.getSelectedItems = () => [h.item1, h.item2];
  return popup;
};
const askBoth = async (h, popup) => {
  popup.fire('popupshowing', { target: popup });
  popup.children.find(c => c.id === 'scholium-ask-papers').fire('command'); await settle(40);
  return ask(h, '这两篇方法有什么不同？');
};
(async () => {
  const facts = {};
  const valid = { [OUT + '/sentences.txt']: 'a\n', [OUT + '/sentences.json']: sentenceCache({
    sentences: [{ id: 1, page: 15, text: 'Figure 1: old' }], text_sha256: sha256('a\n') }) };
  {
    const h = harness(base({ logs: valid, scripts: [[init, ...ending('A [#1]')], [init, ...ending('B [#1]')]] }));
    const digest = h.io.computeHexDigest;
    let reads = 0;
    h.io.computeHexDigest = async (path, algo) => {
      if (path.endsWith('/paper.pdf')) reads++;
      return digest(path, algo);
    };
    h.runner.start('x');
    const p = await ask(h); await settle(600);
    const first = reads;
    p.pane().input.type('再说说'); p.pane().send.click(); await settle(600);
    const chip = find(p.pane().list, 'scholium-cite');
    facts.reads = { first, later: reads - first, page: chip?.getAttribute('data-page') };
    h.runner.stop();
  }
  for (const [name, runs, locale, logs] of [['ok', { extract: ['412 sentences\n', 0] }, 'zh-CN', {}],
                                            ['okEnglish', { extract: ['412 sentences\n', 0] }, 'en-US', {}],
                                            ['there', { extract: ['412 sentences\n', 0] }, 'zh-CN', valid],
                                            ['missingJson', { extract: ['x', 0] }, 'zh-CN', { [OUT + '/sentences.txt']: 'a\n' }],
                                            ['wrongText', { extract: ['x', 0] }, 'zh-CN', { ...valid, [OUT + '/sentences.txt']: 'b\n' }],
                                            ['changed', { extract: ['', 1] }, 'zh-CN', { ...valid, 'D:/Zotero/storage/ATT1/paper.pdf': 'revision' }],
                                            ['fails', { extract: ['', 1] }, 'zh-CN', {}]]) {
    const h = harness(base({ locale, logs, scriptRuns: runs }));
    h.runner.start('x');
    await ask(h); await settle(600);
    facts[name] = { calls: calls(h), agent: h.log.calls.length, prompt: h.log.stdin[0] || null, cited: h.runner.citations.has('ATT1') };
    h.runner.stop();
  }
  for (const exitCode of [1, 3]) {
    const h = harness({ logs: valid });
    let release;
    const run = () => new Promise(done => { release = done; });
    const one = h.runner.preExtract(run, {}, 'ATT1', 3000);
    const two = h.runner.preExtract(run, {}, 'ATT1', 3000);
    release({ exitCode });
    facts['wait' + exitCode] = await Promise.all([one, two]);
  }
  {
    const h = harness({ logs: valid });
    await h.runner.loadCitations('ATT1');
    const before = h.runner.citations.get('ATT1').figures.size;
    h.log.writes['D:/Zotero/storage/ATT1/paper.pdf'] = 'new PDF';
    await h.runner.loadCitations('ATT1');
    facts.replaced = [before, h.runner.citations.has('ATT1')];
  }
  // A replacement with the same path, size and timestamps must also be noticed on a follow-up.
  {
    const pdf = 'D:/Zotero/storage/ATT1/paper.pdf';
    const h = harness(base({ logs: { ...valid, [pdf]: 'PDF' }, scriptRuns: { extract: ['', 1] },
                             scripts: [[init, ...ending('答。')], [init, ...ending('再答。')]] }));
    h.runner.start('x');
    await ask(h); await settle(600);
    const first = calls(h).length;
    h.log.writes[pdf] = 'NEW';
    await ask(h, '再看一下'); await settle(600);
    facts.newRevision = { first, after: calls(h).length, cited: h.runner.citations.has('ATT1'), prompt: h.log.stdin[1] };
    h.runner.stop();
  }
  // the same PDF, its text written by an earlier version: made anew, and the session that goes on is not told to read it again
  {
    const h = harness(base({ logs: { ...valid }, scriptRuns: { extract: ['412 sentences\n', 0] },
                             scripts: [[init, ...ending('答。')], [init, ...ending('再答。')], [init, ...ending('又答。')]] }));
    h.runner.start('x');
    await ask(h); await settle(600);
    const first = calls(h).length;
    h.log.writes[OUT + '/sentences.json'] = sentenceCache({ sentences: [{ id: 1, page: 15, text: 'Figure 1: old' }] });
    await ask(h, '再看一下'); await settle(600);
    facts.earlierVersion = { first, after: calls(h).length, prompt: h.log.stdin[1], resumed: h.log.calls[1].opts.arguments.includes('--resume') };
    h.runner.stop();
  }
  // a text of the PDF as it is, whose sentences an earlier version told: made anew once a session, whichever script writes it;
  // the old one serves when that fails
  {
    const older = { ...valid, [OUT + '/sentences.json']: sentenceCache({ sentences: [{ id: 1, page: 15, text: 'Figure 1: old' }], text_sha256: sha256('a\n'), rules: 1 }) };
    for (const [name, exit] of [['olderRules', 0], ['olderRulesFails', 1]]) {
      const h = harness(base({ logs: { ...older }, scriptRuns: { extract: ['412 sentences\n', exit] }, scripts: [[init, ...ending('答。')], [init, ...ending('再答。')]] }));
      h.runner.start('x');
      await ask(h); await settle(600);
      const extracts = () => calls(h).filter(c => c.args.includes('extract')).length, first = extracts();
      if (!exit) h.log.writes[OUT + '/sentences.json'] = sentenceCache({ sentences: [{ id: 1, page: 15, text: 'Figure 1: old' }],   // by an older script
                                                                         text_sha256: sha256(h.log.writes[OUT + '/sentences.txt']), rules: 0 });
      h.log.mtimes[OUT + '/sentences.json'] = h.log.clock + 5000;
      await ask(h, '再看一下'); await settle(600);
      facts[name] = { first, after: extracts(), prompt: h.log.stdin[0], next: h.log.stdin[1] };
      h.runner.stop();
    }
    const h = harness({}); facts.rules = h.runner.TEXT_RULES;
  }
  // while an older text is made anew (the box had the focus): a follow-up is not told to read it again, and when that fails or
  // is stopped the older text serves, and is made anew at the next question after a stop
  for (const [name, exit] of [['underWay', 0], ['underWayFails', 1]]) {
    const scriptRuns = { extract: ['412 sentences\n', 0] };
    const h = harness(base({ logs: { ...valid }, scriptRuns, scripts: [[init, ...ending('答。')], [init, ...ending('再答。')]] }));
    const S = h.runner.subprocess(), call = S.call; let open = null, gate = null;
    S.call = async o => { if (gate && o.arguments.includes('extract')) await gate; return call.call(S, o); };
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40);
    const older = () => { h.log.writes[OUT + '/sentences.json'] = sentenceCache({ sentences: [{ id: 1, page: 15, text: 'Figure 1: old' }], text_sha256: sha256('a\n'), rules: 0 });
                          h.log.mtimes[OUT + '/sentences.json'] = h.log.clock + 5000; h.runner.prepared.clear(); h.runner.extractedNow.clear(); };
    if (exit) { older(); scriptRuns.extract = ['', 1]; }
    else { p.pane().input.type('一'); p.pane().send.click(); await settle(600); older(); }
    gate = new Promise(r => { open = r; });
    p.pane().input.fire('focus'); await settle(60); const began = h.runner.extracting.size;
    p.pane().input.type('二'); p.pane().send.click(); await settle(150); open(); await settle(700);
    facts[name] = { began, prompt: h.log.stdin.at(-1), agents: h.log.calls.length };
    h.runner.stop();
  }
  // a scanned PDF: the agent is told the paper is a scan, and answers from its record and notes
  for (const locale of ['zh-CN', 'en-US']) {
    const h = harness(base({ locale, scriptRuns: { extract: ['{"error": "the PDF has no text layer"}', 3] } }));
    h.runner.start('x');
    await ask(h); await settle(600);
    facts['scanned_' + locale] = { agent: h.log.calls.length, prompt: h.log.stdin[0] || null,
                                   ends: convLines(h).filter(l => l.subtype === 'end').map(l => l.outcome) };
    h.runner.stop();
  }
  // a PDF that cannot be opened: the agent is told so, and does not try to read it another way
  for (const [locale, why] of [['zh-CN', 'password'], ['en-US', 'damaged']]) {
    const h = harness(base({ locale, scriptRuns: { extract: [JSON.stringify({ error: 'x', unreadable: why }), 4] } }));
    h.runner.start('x');
    await ask(h); await settle(600);
    facts['shut_' + locale] = { agent: h.log.calls.length, prompt: h.log.stdin[0] || null };
    h.runner.stop();
  }
  // the user replaces the PDF that could not be opened, and asks again in the same conversation; the first answer's notice
  {
    const runs = { extract: [JSON.stringify({ error: 'x', unreadable: 'password' }), 4] };
    const h = harness(base({ scriptRuns: runs }));
    h.runner.start('x');
    await ask(h); await settle(600);
    const n = h.log.notices.at(-1), first = calls(h).length;
    await ask(h); await settle(600);
    const same = calls(h).length;
    runs.extract = ['412 sentences\n', 0]; h.log.writes['D:/Zotero/storage/ATT1/paper.pdf'] = 'without the password';
    await ask(h); await settle(600);
    facts.newPdf = { first, same, then: calls(h).length, resumed: h.log.calls.at(-1).opts.arguments.includes('--resume'), prompts: h.log.stdin,
                       notice: n.descriptions, errors: n.errors };
    h.runner.stop();
  }
  // a scanned PDF shown with another paper: the other one's extract runs too
  {
    const h = harness(base({ scriptRuns: { extract: ['{"error": "the PDF has no text layer"}', 3] } }));
    const menu = withMenu(h);
    h.runner.start('x');
    await askBoth(h, menu); await settle(800);
    facts.scannedBoth = { calls: calls(h).map(c => c.workdir), agent: h.log.calls.length, prompt: h.log.stdin[0] || null };
    h.runner.stop();
  }
  // an extract that never ends: after its 180 s the agent does it; the live line says the PDF is being read meanwhile
  {
    const h = harness(base({ scriptRuns: { extract: 'OPEN' } }));
    h.runner.start('x');
    const p = await ask(h); await settle(300);
    const last = p.pane().list.children.at(-1);
    const head = last && find(last, 'scholium-fold-head');
    const during = { agent: h.log.calls.length, timers: h.live(), live: head ? head.textContent : null, title: p.view().stateTitle,
                     reading: h.runner.text('preRun') };
    h.fire(); await settle(600);
    facts.timeout = { during, agent: h.log.calls.length, prompt: h.log.stdin[0] || null };
    h.runner.stop();
  }
  // ■ while extract runs: it is killed and no agent starts
  {
    const h = harness(base({ scriptRuns: { extract: 'HOLD' } }));
    h.runner.start('x');
    await ask(h); await settle(300);
    const stopped = h.runner.cancel(); await settle(300);
    facts.stopped = { stopped, kills: h.log.scriptKills, agent: h.log.calls.length, job: !!h.runner.job, calls: h.log.scriptCalls.length };
    h.runner.stop();
  }
  // a follow-up in the session, and a question without the skill's script, run nothing before the agent
  {
    const h = harness(base({ scriptRuns: { extract: ['x', 0] }, scripts: [[init, ...ending('答。')], [init, ...ending('再答。')]] }));
    h.runner.start('x');
    await ask(h); await settle(600);
    const first = h.log.scriptCalls.length;
    delete h.log.writes[OUT + '/sentences.txt'];
    await ask(h, '还有呢？'); await settle(600);
    facts.followUp = { first, calls: h.log.scriptCalls.length, agent: h.log.calls.length };
    h.runner.stop();
  }
  {
    const h = harness(base({ present: ['/w/bin/uv.exe'], scriptRuns: { extract: ['x', 0] } }));
    h.runner.start('x');
    await ask(h); await settle(600);
    facts.noSkill = { calls: h.log.scriptCalls.length, agent: h.log.calls.length };
    h.runner.stop();
  }
  // a configuration without the skill: the script of the agent's own folder reads the paper, the answer comes
  {
    const B = 'D:/work/b';
    const bare = ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['other'] });
    const h = harness(base({ scriptRuns: { extract: ['x', 0] }, logs: { [B + '/settings.json']: '{}' }, scripts: [[bare, ...ending('答。')]],
                             prefs: { 'extensions.scholium.configs': JSON.stringify({ claude: [{ id: '1', name: 'Work', dir: B }], codex: [] }), 'extensions.scholium.claudeConfig': '1' } }));
    h.runner.start('x');
    await ask(h); await settle(600);
    facts.borrowed = { calls: calls(h).map(c => c.args[1]), dir: h.log.calls[0].opts.environment.CLAUDE_CONFIG_DIR, text: (h.log.stdin[0] || '').includes('paper-text'),
                       ends: convLines(h).filter(l => l.subtype === 'end').length };
    h.runner.stop();
  }
  // two papers: each one's extract, the paper shown first; the other's line says its sentences.txt is there
  {
    const h = harness(base({ scriptRuns: { extract: ['x', 0] } }));
    const menu = withMenu(h);
    h.runner.start('x');
    await askBoth(h, menu); await settle(800);
    facts.both = { calls: calls(h), agent: h.log.calls.length, prompt: h.log.stdin[0] || null };
    h.runner.stop();
  }
  // the other paper's sentences.txt is there already: only the paper shown is extracted
  {
    const h = harness(base({ scriptRuns: { extract: ['x', 0] }, logs: {
      '/data/scholium/papers/ATT2/sentences.txt': 'a\n', '/data/scholium/papers/ATT2/sentences.json': valid[OUT + '/sentences.json'] } }));
    const menu = withMenu(h);
    h.runner.start('x');
    await askBoth(h, menu); await settle(800);
    facts.otherThere = { calls: calls(h).map(c => c.workdir), prompt: h.log.stdin[0] || null };
    h.runner.stop();
  }
  // The second PDF was being read by another run or prepared when the user relinked it.
  for (const ahead of [true, false]) {
    const h = harness(base({ logs: { ...valid }, scriptRuns: { extract: ['ok', 0] } }));
    const menu = withMenu(h);
    h.runner.start('x');
    let release;
    const extract = () => new Promise(done => { release = done; });
    const old = h.runner.preExtract(extract, { job: { att: h.att2, path: '/old/scan.pdf' }, ahead }, 'ATT2', 60000);
    await askBoth(h, menu); await settle(400);
    const waiting = h.runner.extracting.get('ATT2').waited;
    release({ exitCode: 3 }); await old; await settle(800);
    facts[ahead ? 'preparedOther' : 'relinkedOther'] = { waiting, calls: calls(h).map(c => c.workdir), prompt: h.log.stdin[0] };
    h.runner.stop();
  }
  // A comparison starts with both papers, even when their sentence numbers overlap.
  for (const [name, locale, other] of [
    ['compare', 'zh-CN', '1 | Second finding.\n'],
    ['compareEnglish', 'en-US', '1 | Second finding.\n'],
    ['mainOnly', 'en-US', 'main text: lines 2-2\n1 | Second finding.\n' + 'appendix'.repeat(10)],
    ['tooLong', 'zh-CN', '很长'.repeat(20)],
    ['wrongOther', 'zh-CN', 'old revision'],
  ]) {
    const first = '1 | First finding.\n', logs = {};
    for (const [key, text] of [['ATT1', first], ['ATT2', other]]) {
      const dir = '/data/scholium/papers/' + key;
      logs[dir + '/sentences.txt'] = text;
      logs[dir + '/sentences.json'] = sentenceCache({ sentences: [{ id: 1, page: 1, text }],
        text_sha256: sha256(text === 'old revision' ? 'new revision' : text) });
    }
    const h = harness(base({ locale, logs, scriptRuns: { extract: ['', 1] },
                             scripts: [[init, ...ending('A')], [init, ...ending('B')]] }));
    const menu = withMenu(h);
    h.runner.QUESTION_TEXT_CHARS = 125;
    h.runner.start('x');
    await askBoth(h, menu); await settle(800);
    await ask(h, '第二篇呢？'); await settle(600);
    facts[name] = h.log.stdin.slice();
    h.runner.stop();
  }
  // the two extracts share one time: the second one gets what the first left
  {
    const h = harness(base({ scriptRuns: { extract: 'HOLD' } }));
    const menu = withMenu(h);
    h.runner.start('x');
    const CtxDate = h.runner.paintPane.constructor('return Date')();   // the plugin's own clock
    let now = 1e12;
    const real = CtxDate.now;
    CtxDate.now = () => now;
    await askBoth(h, menu); await settle(300);
    const first = h.live();
    now += 100000;   // the first extract took 100 s
    const proc = h.runner.current.proc;
    proc.out = ['x']; proc.exit = 0; h.log.writes['/data/scholium/papers/ATT1/sentences.txt'] = 'a\nb\n'; proc.gate(); await settle(300);
    const second = h.live();
    CtxDate.now = real;
    h.runner.cancel(); await settle(200);
    facts.budget = { first, second, calls: h.log.scriptCalls.length };
    h.runner.stop();
  }
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""

OUT = "/data/scholium/papers/ATT1"
SCRIPT_PY = "/home/u/.claude/skills/zotero-scholium/scripts/scholium.py"
EXTRACT_ARGS = ["run", SCRIPT_PY, "extract", "--config", OUT + "/paper.json", "--sentences", OUT + "/sentences.json", "--out", OUT + "/sentences.txt"]
TEXT = re.compile(r"\n<(paper-text-[a-z0-9]+)>\nIndex \(line numbers of this file\)\nmain text: lines 7-9\n</\1>\n")


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_a_first_question_runs_extract_before_the_agent_and_says_so(facts):
    f = facts["ok"]
    assert [(c["command"], c["args"], c["workdir"], c["port"]) for c in f["calls"]] == [("/w/bin/uv.exe", EXTRACT_ARGS, OUT, "23119")]
    assert f["agent"] == 1 and len(TEXT.findall(f["prompt"])) == 1 and "不要再运行 extract" in f["prompt"]
    assert TEXT.search(facts["okEnglish"]["prompt"]) and "do not run extract again" in facts["okEnglish"]["prompt"]


def test_status_is_left_to_the_agent(facts):
    assert not any("status" in c["args"] for c in facts["ok"]["calls"])
    assert "status 的输出" not in facts["ok"]["prompt"]


def test_questions_only_reuse_complete_matching_files(facts):
    for case in ("changed", "missingJson", "wrongText"):
        assert len(facts[case]["calls"]) == 1, case
    assert "已有就直接读" not in facts["changed"]["prompt"]
    assert not facts["changed"]["cited"]
    assert facts["replaced"] == [1, False]


def test_a_waiter_never_uses_an_old_text_after_a_failed_extract(facts):
    assert facts["wait1"] == [None, None]
    assert facts["wait3"] == [{"scanned": True}] * 2


def test_a_cached_paper_without_images_is_hashed_once_per_question(facts):
    assert facts["reads"] == {"first": 1, "later": 1, "page": "15"}


def test_a_follow_up_revalidates_the_pdf_even_at_the_same_timestamp(facts):
    r = facts["newRevision"]
    assert (r["first"], r["after"], r["cited"]) == (0, 1, False)
    assert "旧的提取结果已失效" in r["prompt"]


def test_a_session_does_not_read_the_same_paper_again_after_an_update(facts):
    r = facts["earlierVersion"]
    assert (r["first"], r["after"], r["resumed"]) == (0, 1, True)
    assert "extract" not in r["prompt"] and "再看一下" in r["prompt"]


def test_a_text_told_by_earlier_rules_is_made_anew_once(facts):
    assert facts["rules"] == cli.TEXT_RULES
    r = facts["olderRules"]
    assert (r["first"], r["after"]) == (1, 1) and "paper-text" in r["prompt"] and "extract" not in r["next"]
    r = facts["olderRulesFails"]
    assert (r["first"], r["after"]) == (1, 1), "not tried again before every question"
    assert re.search(r"\n<(paper-text-\w+)>\na\n</\1>\n", r["prompt"]) and "已失效" not in r["prompt"], "the text that is there serves"


def test_a_question_sent_while_an_older_text_is_made_anew(facts):
    r = facts["underWay"]
    assert (r["began"], r["agents"]) == (1, 2) and "extract" not in r["prompt"]
    r = facts["underWayFails"]
    assert r["began"] == 1 and "<paper-text" in r["prompt"] and "已失效" not in r["prompt"], "the text that is there serves"


def test_a_text_already_there_goes_with_the_question_and_a_failed_extract_is_left_to_the_agent(facts):
    t = facts["there"]
    assert t["calls"] == [] and t["agent"] == 1 and re.search(r"\n<(paper-text-\w+)>\na\n</\1>\n", t["prompt"])
    f = facts["fails"]
    assert len(f["calls"]) == 1 and f["agent"] == 1 and "插件已经运行了 extract" not in f["prompt"]
    assert "（已有就直接读 sentences.txt）" in f["prompt"] and "paper-text" not in f["prompt"]


SCAN = {"zh-CN": "\n这篇论文的 PDF 是扫描件，没有文字层：extract 读不出它的正文，不要运行 extract。按它的题录和笔记（status）回答；"
                 "问题需要正文时，告诉用户先做 OCR 文字识别（例如 ocrmypdf，或 Acrobat 的“识别文本”）。\n",
        "en-US": "\nThe paper's PDF is a scan without a text layer: extract cannot read its text, so do not run extract. Answer from its "
                 "record and notes (status); when the question needs the text, tell the user to run OCR on it first (e.g. ocrmypdf, "
                 "or Acrobat's Recognize Text).\n"}


@pytest.mark.parametrize("locale", ["zh-CN", "en-US"])
def test_a_question_about_a_scanned_pdf_runs_and_is_told_so(facts, locale):
    s = facts["scanned_" + locale]
    assert s["agent"] == 1 and s["ends"] == [] and s["prompt"].count(SCAN[locale]) == 1
    assert "插件已经运行了 extract" not in s["prompt"] and "The plugin has already run extract" not in s["prompt"]


@pytest.mark.parametrize(("locale", "said"), [
    ("zh-CN", "这篇论文的 PDF 打不开（需要密码）：不要运行 extract，也不要用别的办法读它。"),
    ("en-US", "The paper's PDF cannot be opened (the file is damaged or no PDF): do not run extract, nor try to read it another way.")])
def test_a_question_about_a_pdf_that_cannot_be_opened(facts, locale, said):
    s = facts["shut_" + locale]
    assert s["agent"] == 1 and s["prompt"].count(said) == 1 and "扫描件" not in s["prompt"] and "is a scan" not in s["prompt"]


def test_a_replaced_pdf_is_read_in_the_same_conversation(facts):
    f = facts["newPdf"]
    assert (f["first"], f["same"], f["then"]) == (1, 1, 2) and f["resumed"], "extracted again only once the file is another one"
    assert "用户换过了 PDF" not in f["prompts"][1] and "用户换过了 PDF，现在能读了" in f["prompts"][2] and "插件已经运行了 extract" in f["prompts"][2]
    assert f["errors"] == 0 and not any("需要密码" in d for d in f["notice"]), "the notice of an answered question is its answer"


def test_a_scanned_pdf_shown_with_another_paper_still_has_the_others_extract(facts):
    b = facts["scannedBoth"]
    assert b["calls"] == [OUT, "/data/scholium/papers/ATT2"] and b["agent"] == 1 and SCAN["zh-CN"] in b["prompt"]


def test_an_extract_that_never_ends_is_given_up_and_left_to_the_agent(facts):
    t = facts["timeout"]
    # the time left of the 180 s, less the milliseconds spent before the extract started
    assert t["during"]["agent"] == 0 and any(179000 < ms <= 180000 for ms in t["during"]["timers"])
    assert t["during"]["live"] and t["during"]["reading"] in t["during"]["live"], "the live line says the PDF is being read"
    assert t["during"]["title"].startswith(t["during"]["reading"] + " · "), "and so does the state line's tooltip"
    assert t["agent"] == 1 and "插件已经运行了 extract" not in t["prompt"]


def test_stop_during_the_questions_extract_starts_no_agent(facts):
    assert facts["stopped"] == {"stopped": True, "kills": 1, "agent": 0, "job": False, "calls": 1}


def test_a_follow_up_and_a_missing_skill_run_nothing_before_the_agent(facts):
    assert facts["followUp"] == {"first": 1, "calls": 1, "agent": 2}
    assert facts["noSkill"] == {"calls": 0, "agent": 1}


def test_a_configuration_without_the_skill_borrows_the_script(facts):
    assert facts["borrowed"] == {"calls": [SCRIPT_PY], "dir": "D:/work/b", "text": True, "ends": 0}


def test_a_question_about_two_papers_extracts_each_the_paper_shown_first(facts):
    b = facts["both"]
    assert [c["workdir"] for c in b["calls"]] == [OUT, "/data/scholium/papers/ATT2"] and b["agent"] == 1
    assert b["calls"][1]["args"][3:5] == ["--config", "/data/scholium/papers/ATT2/paper.json"]
    assert len(TEXT.findall(b["prompt"])) == 2 and "Paper ITEM2" in b["prompt"]
    o = facts["otherThere"]
    assert o["calls"] == [OUT] and re.search(r"\n<(paper-text-\w+)>\na\n</\1>\n", o["prompt"])


@pytest.mark.parametrize("case", ["compare", "compareEnglish", "mainOnly"])
def test_the_first_question_includes_each_papers_text_once(facts, case):
    first, later = facts[case]
    assert first.index("First finding.") < first.index("Paper ITEM2") < first.index("Second finding.") < first.index("这两篇")
    blocks = re.findall(r"<(paper-text-\w+)>\n(.*?)\n</\1>", first, re.S)
    assert len(blocks) == 2 and blocks[0][0] != blocks[1][0]
    assert "First finding." in blocks[0][1] and "Second finding." in blocks[1][1]
    assert "appendixappendix" not in first and "paper-text-" not in later and "Paper ITEM2" in later
    if case == "mainOnly":
        assert "/ATT2/sentences.txt" in first and "1-2" in first


def test_other_papers_share_the_budget_and_never_supply_stale_text(facts):
    long, stale = facts["tooLong"][0], facts["wrongOther"][0]
    assert "很长" not in long and "First finding." in long and "/ATT2/sentences.txt" in long
    assert "不要先去读技能、画像或文件" not in long and "直接读" in long
    assert "old revision" not in stale and "旧提取已失效" in stale


@pytest.mark.parametrize("case", ["preparedOther", "relinkedOther"])
def test_a_concurrent_extraction_of_an_old_secondary_pdf_is_not_reused(facts, case):
    r = facts[case]
    assert r["waiting"] and r["calls"] == ["/data/scholium/papers/ATT2"]
    assert TEXT.search(r["prompt"]) and "扫描件" not in r["prompt"]


def test_the_extracts_of_several_papers_share_one_time(facts):
    b = facts["budget"]
    assert 180000 in b["first"] and 80000 in b["second"] and b["calls"] == 2
