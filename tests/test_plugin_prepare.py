"""A paper's text got ready while the user writes: the box with the focus, or the pointer resting on the saved prompts,
starts the script's extract in the background; a question sent meanwhile waits for it instead of starting another."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const SKILL = '/home/u/.claude/skills/zotero-scholium', SCRIPT_PY = SKILL + '/scripts/scholium.py', OUT = '/data/scholium/papers/ATT1';
const reply = [ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['zotero-scholium'] }), said('答。'),
               ev({ type: 'result', subtype: 'success', is_error: false, result: '答。', session_id: 'S1', num_turns: 1 })];
const TEXT = 'Index (line numbers of this file)\nmain text: lines 3-3\n#1 The bound holds.\n';
const make = async (extra = {}) => {
  const h = harness(Object.assign({ locale: 'zh-CN', env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', SKILL + '/SKILL.md', SCRIPT_PY], scripts: [reply, reply],
                                    scriptRuns: { extract: ['x', 0], text: TEXT } }, extra));
  // the script leaves the index that says of which PDF and text it is
  const S = h.runner.subprocess(), call = S.call; h.gate = null;
  S.call = async o => {
    const version = sha256(h.log.writes['D:/Zotero/storage/ATT1/paper.pdf'] || 'PDF');
    const ran = await call.call(S, o);
    if (o.arguments.includes('extract') && h.gate) await h.gate;
    if (o.arguments.includes('extract') && h.log.writes[OUT + '/sentences.txt']) {
      h.log.writes[OUT + '/sentences.json'] = sentenceCache({ pdf_sha256: version, sentences: [{ id: 1, page: 1, text: 'The bound holds.' }], text_sha256: sha256(h.log.writes[OUT + '/sentences.txt']) });
    }
    return ran;
  };
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(60);
  return { h, p };
};
const extracts = h => h.log.scriptCalls.filter(c => c.arguments.includes('extract')).length;
const logs = h => Object.keys(h.log.writes).filter(f => /conversations\/.*jsonl$/.test(f)).length;
const ask = async (p, words = '这篇讲什么？') => { p.pane().input.type(words); p.pane().send.click(); await settle(700); };
const wait = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const facts = {};
  {
    const { h, p } = await make();
    p.pane().input.fire('focus'); await settle(200);
    const call = h.log.scriptCalls.find(c => c.arguments.includes('extract')) || { arguments: [] };
    facts.focus = { extracts: extracts(h), args: call.arguments.slice(call.arguments.indexOf('extract')), command: call.command, paper: !!h.log.writes[OUT + '/paper.json'], agents: h.log.calls.length, logs: logs(h),
                    state: p.pane().state.textContent, run: !!h.runner.job };
    p.pane().input.fire('focus'); await settle(100);
    facts.focus.again = extracts(h);
    await ask(p);
    facts.asked = { extracts: extracts(h), agents: h.log.calls.length, text: String(h.log.stdin[0]).includes('The bound holds.') };
    h.runner.stop();
  }
  {   // sent while the text is got ready
    const { h, p } = await make(); let open = null;
    h.gate = new Promise(r => { open = r; });
    p.pane().input.fire('focus'); await settle(100);
    await ask(p); const before = { extracts: extracts(h), agents: h.log.calls.length };
    open(); await settle(700);
    facts.meanwhile = { before, extracts: extracts(h), agents: h.log.calls.length, text: String(h.log.stdin[0]).includes('The bound holds.') };
    h.runner.stop();
  }
  {   // it fails: the question tries itself
    const { h, p } = await make({ scriptRuns: { extract: ['boom', 1] } }); let open = null;
    h.gate = new Promise(r => { open = r; });
    p.pane().input.fire('focus'); await settle(100);
    p.pane().input.type('这篇讲什么？'); p.pane().send.click(); await settle(200);
    open(); await settle(900);
    const log = Object.entries(h.log.writes).filter(([f]) => /conversations\/chat.*jsonl$/.test(f)).map(([, s]) => s).join('');
    facts.fails = { extracts: extracts(h), agents: h.log.calls.length, said: log.includes('"said":"boom"'), other: log.includes("another run's") };
    p.pane().input.fire('focus'); await settle(100); facts.fails.after = extracts(h);
    h.runner.stop();
  }
  for (const first of [0, 3]) {   // the file was replaced in place while the earlier result was being returned
    const pdf = 'D:/Zotero/storage/ATT1/paper.pdf', runs = { extract: ['x', first], text: TEXT };
    const { h, p } = await make({ logs: { [pdf]: 'PDF' }, scriptRuns: runs });
    let release; h.gate = new Promise(r => { release = r; });
    p.pane().input.fire('focus'); await settle(120);
    h.log.writes[pdf] = 'new';
    runs.extract = ['x', 0]; runs.text = TEXT.replace('The bound holds.', 'New conclusion.');
    await ask(p);
    const waited = h.runner.extracting.get('ATT1')?.waited;
    release(); await settle(700);
    facts['inPlace' + first] = { waited, extracts: extracts(h), prompt: h.log.stdin[0] };
    h.runner.stop();
  }
  for (const [name, extra, before] of [['tab', {}, async p => { p.pane().tabAnnotate.click(); await settle(20); }], ['noAgent', { claudeExists: false }, null],
                                       ['there', { logs: { [OUT + '/sentences.txt']: 'a\n', [OUT + '/sentences.json']: sentenceCache({ sentences: [{ id: 1, page: 1, text: 'a' }], text_sha256: sha256('a\n') }) } }, null]]) {
    const { h, p } = await make(extra);
    if (before) await before(p);
    p.pane().input.fire('focus'); await settle(200);
    facts[name] = extracts(h);
    h.runner.stop();
  }
  {   // the saved prompts; nothing by the pointer alone before the script worked here
    const { h, p } = await make(); h.runner.PREPARE_DWELL_MS = 20;
    p.pane().saved.fire('mouseenter'); await wait(40); await settle(100); facts.first = extracts(h);
    h.runner.setPref('extracted', true);
    p.pane().saved.fire('mouseenter'); p.pane().saved.fire('mouseleave'); await wait(40); await settle(100); const passed = extracts(h);
    p.pane().saved.fire('mouseenter'); await wait(40); await settle(200);
    facts.hover = [passed, extracts(h)];
    h.runner.stop();
  }
  {   // paper after paper: one at a time, and nothing is left of those the user only passed
    const { h, p } = await make({ scriptRuns: { extract: 'HOLD' } });
    p.pane().input.fire('focus'); await settle(150);
    const q = await h.pane(h.item2); await settle(60); q.pane().input.fire('focus'); await settle(300);
    const procs = [...h.runner.prepared.entries()];
    facts.passed = { extracts: extracts(h), now: procs.map(([k]) => k), left: Object.keys(h.log.writes).filter(f => f.startsWith(OUT + '/')), other: !!h.log.writes['/data/scholium/papers/ATT2/paper.json'] };
    p.pane().input.fire('focus'); await settle(150); facts.passed.back = extracts(h);
    h.runner.stop();
  }
  {   // the script hangs: a run that waits for it has one limit in all, not two
    const { h, p } = await make({ scriptRuns: { extract: 'HOLD' } }); h.runner.PRE_EXTRACT_MS = 300;
    p.pane().input.fire('focus'); await settle(60);
    await ask(p); await wait(700); await settle(500);
    facts.hangs = { extracts: extracts(h), agents: h.log.calls.length };
    h.runner.stop();
  }
  {   // the attachment is another file by then: its text is not the old one's
    const { h, p } = await make(); let open = null; h.gate = new Promise(r => { open = r; });
    p.pane().input.fire('focus'); await settle(100);
    const path = h.att1.getFilePathAsync; h.att1.getFilePathAsync = async () => '/other/paper.pdf';
    p.pane().input.type('这篇讲什么？'); p.pane().send.click(); await settle(200); open(); await settle(700);
    facts.relinked = { extracts: extracts(h), agents: h.log.calls.length }; h.att1.getFilePathAsync = path; h.runner.stop();
  }
  {   // stopped while the paper is looked up; a paper in the trash
    const { h, p } = await make(); const real = h.runner.resolve; let go = null; h.runner.resolve = async function (i) { await new Promise(r => { go = r; }); return real.call(this, i); };
    p.pane().input.fire('focus'); await settle(40); h.runner.stop(); if (go) go(); await settle(200); facts.late = extracts(h);
    const t = await make(); t.h.runner.discarded = () => true; t.p.pane().input.fire('focus'); await settle(200); facts.trashed = extracts(t.h); t.h.runner.stop();
  }
  {   // the plugin stops
    const { h, p } = await make({ scriptRuns: { extract: 'HOLD' } });
    p.pane().input.fire('focus'); await settle(200);
    const at = [...h.runner.prepared.values()][0], proc = at && at.proc;
    h.runner.stop();
    facts.stopped = { ran: !!proc, killed: !!(proc && proc.killed), left: h.runner.prepared.size };
  }
  process.stdout.write(JSON.stringify(facts)); process.exit(0);
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""
OUT = "/data/scholium/papers/ATT1"


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_the_box_with_the_focus_gets_the_text_ready(facts):
    f = facts["focus"]
    assert f["extracts"] == 1 and f["args"] == ["extract", "--config", OUT + "/paper.json", "--sentences", OUT + "/sentences.json", "--out", OUT + "/sentences.txt"]
    assert f["paper"] is True and f["command"] == "/w/bin/uv.exe"
    assert f["agents"] == 0 and f["logs"] == 0 and f["run"] is False, "no agent and no conversation"
    assert f["again"] == 1, "once"
    assert facts["asked"] == {"extracts": 1, "agents": 1, "text": True}, "the question has it"


@pytest.mark.parametrize("first", [0, 3])
def test_a_replacement_during_preparation_never_reuses_the_old_text_or_scan(facts, first):
    f = facts["inPlace" + str(first)]
    assert f["waited"] and f["extracts"] == 2
    assert "New conclusion." in f["prompt"] and "The bound holds." not in f["prompt"] and "扫描件" not in f["prompt"]


def test_a_question_sent_meanwhile_waits_for_it(facts):
    m = facts["meanwhile"]
    assert m["before"] == {"extracts": 1, "agents": 0}
    assert (m["extracts"], m["agents"], m["text"]) == (1, 1, True)


def test_a_question_tries_itself_when_that_failed(facts):
    f = facts["fails"]
    assert f["extracts"] == 2 and f["agents"] == 1 and f["said"] is True and f["other"] is False, "with its own reason in the log"
    assert f["after"] == 2, "not again for every focus"


def test_when_nothing_is_got_ready(facts):
    assert facts["tab"] == 0 and facts["noAgent"] == 0 and facts["there"] == 0


def test_the_pointer_resting_on_the_saved_prompts_counts(facts):
    assert facts["first"] == 0 and facts["hover"] == [0, 1]


def test_one_paper_at_a_time_and_nothing_left_behind(facts):
    assert facts["passed"] == {"extracts": 2, "now": ["ATT2"], "left": [], "other": True, "back": 3}


def test_a_script_that_hangs_costs_its_time_once(facts):
    assert facts["hangs"] == {"extracts": 1, "agents": 1}


def test_the_text_of_another_file_is_not_taken(facts):
    assert facts["relinked"] == {"extracts": 2, "agents": 1}


def test_nothing_starts_after_the_stop_or_for_the_trash(facts):
    assert facts["late"] == 0 and facts["trashed"] == 0


def test_the_plugins_stop_ends_it(facts):
    assert facts["stopped"] == {"ran": True, "killed": True, "left": 0}
