"""A question's first step run by the plugin before the agent starts: `extract` of each of its papers whose output folder
has no sentences.txt yet, the paper shown first, one after the other within one time, with the command the prompt names,
the agent's environment and the skill's script the agent finds; `status` is left to the agent. On success the prompt has
the paper's text; for a scanned PDF it says the paper is a scan without a text layer; a failure or a timeout leaves extract
to the agent; ■ stops it; the live line says the PDF is being read."""
import re

import pytest

from plugin_harness import NODE, run_scenarios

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
  // a scanned PDF: the agent is told the paper is a scan, and answers from its record and notes
  for (const locale of ['zh-CN', 'en-US']) {
    const h = harness(base({ locale, scriptRuns: { extract: ['{"error": "the PDF has no text layer"}', 3] } }));
    h.runner.start('x');
    await ask(h); await settle(600);
    facts['scanned_' + locale] = { agent: h.log.calls.length, prompt: h.log.stdin[0] || null,
                                   ends: convLines(h).filter(l => l.subtype === 'end').map(l => l.outcome) };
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


def test_a_follow_up_revalidates_the_pdf_even_at_the_same_timestamp(facts):
    r = facts["newRevision"]
    assert (r["first"], r["after"], r["cited"]) == (0, 1, False)
    assert "旧的提取结果已失效" in r["prompt"]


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
    assert TEXT.search(b["prompt"]) and "- /data/scholium/papers/ATT2/paper.json（Paper ITEM2；sentences.txt 已写好）\n" in b["prompt"]
    o = facts["otherThere"]
    assert o["calls"] == [OUT] and "- /data/scholium/papers/ATT2/paper.json（Paper ITEM2；sentences.txt 已写好）\n" in o["prompt"]


def test_the_extracts_of_several_papers_share_one_time(facts):
    b = facts["budget"]
    assert 180000 in b["first"] and 80000 in b["second"] and b["calls"] == 2
