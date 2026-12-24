"""An agent's service that is not reached: the run is tried again up to three times, after a longer wait each time, which the
state line counts down and Try now ends; a failure in the end says what to look at, with the agent's own words."""
import pytest

from plugin_harness import NODE, PLUGIN, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const init = ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['zotero-scholium'] });
const lost = [init, said('API Error: Connection error.'), ev({ type: 'result', subtype: 'error_during_execution', is_error: true, result: 'API Error: Connection error.', session_id: 'S1' }), 'EXIT:1'];
const fine = [init, said('答。'), ev({ type: 'result', subtype: 'success', is_error: false, result: '答。', session_id: 'S1', num_turns: 1 })];
const wait = ms => new Promise(r => setTimeout(r, ms));
const ask = async (scripts, waits, locale = 'zh-CN') => {
  const h = harness({ locale, scripts });
  h.runner.NET_WAITS_MS = waits;
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(40);
  p.pane().input.type('问题'); p.pane().send.click(); await settle(250);
  return { h, p };
};
const shown = p => p.pane().list.children.map(run => run.children.map(c => [c.className, textOf(c)]).filter(([c]) => /final|info/.test(c)).map(([, t]) => t));
const marks = h => Object.entries(h.log.writes).filter(([f]) => /chat.*jsonl$/.test(f)).flatMap(([, s]) => s.split('\n')).filter(l => l.includes('"retry"')).map(l => JSON.parse(l)).map(e => [e.wait, e.n, e.of]);
(async () => {
  const facts = {};
  {   // all tries fail
    const { h, p } = await ask([lost, lost, lost, lost, lost], [20, 30, 40]);
    for (let i = 0; i < 12; i++) { await wait(20); await settle(60); }
    facts.all = { calls: h.log.calls.length, queue: h.runner.queue.length, shown: shown(p), marks: marks(h).length, notice: (h.log.notices || []).slice(-1).map(n => n.descriptions), retry: JSON.stringify(p.pane().list.children.at(-1).children.map(textOf)).includes('重试') };
    h.runner.stop();
  }
  {   // the third one answers
    const { h, p } = await ask([lost, lost, fine], [20, 30, 40]);
    for (let i = 0; i < 10; i++) { await wait(20); await settle(60); }
    const all = p.pane().list.children.map(textOf).join('|');
    facts.third = { calls: h.log.calls.length, shown: shown(p).flat(), text: all.includes('答。'), left: all.includes('API Error') };
    h.runner.stop();
  }
  {   // the wait: the state counts down, the button ends it; an update keeps the count of tries
    const { h, p } = await ask([lost, fine], [10000, 30000, 60000]);
    const at = () => ({ state: p.pane().state.textContent, button: p.pane().resume.hidden ? null : p.pane().resume.textContent });
    const first = at(); h.runner.queue[0].retryAt -= 4000; h.runner.paintPane(p.pane()); const later = at();
    facts.wait = { first, later, shown: shown(p).flat(), mark: marks(h), times: p.pane().list.children.map(textOf).join('|').split('API Error').length - 1 };
    p.pane().resume.click(); await settle(300);
    facts.wait.now = { calls: h.log.calls.length, after: at(), queue: h.runner.queue.length };
    h.runner.stop();
  }
  {
    const { h, p } = await ask([lost], [10000, 30000, 60000]);
    let kept = null; const set = h.zotero.Prefs.set; h.zotero.Prefs.set = function (n, v, g) { if (/carryOver/.test(n) && v) kept = JSON.parse(v); return set.call(this, n, v, g); };
    await h.runner.carryOver([]); facts.kept = JSON.stringify(kept).match(/"tries":(\d)/);
    h.runner.stop();
  }
  const failing = (words, limit = false) => [init, ev({ type: 'assistant', message: { content: [{ type: 'text', text: words }] }, session_id: 'S1', ...(limit ? { error: 'rate_limit' } : {}) }),
    ev({ type: 'result', subtype: 'success', is_error: true, result: words, session_id: 'S1' }), 'EXIT:1'];
  // other failures that Claude Code writes as its last message: one tried again, one that is not
  facts.others = {};
  for (const words of ['API Error: 529 Overloaded', 'Credit balance is too low']) {
    const { h, p } = await ask([failing(words), failing(words), failing(words), failing(words)], [20, 30, 40]);
    for (let i = 0; i < 12; i++) { await wait(20); await settle(60); }
    const runs = p.pane().list.children.filter(x => !x.hidden);
    facts.others[words] = { calls: h.log.calls.length, last: runs.at(-1).children.map(c => c.className).filter(c => /final|text/.test(c)), times: runs.map(textOf).join('|').split(words).length - 1, runs: runs.length };
    h.runner.stop();
  }
  // ■ and Undo of an edit while the failure is written: no further try
  for (const kind of ['stop', 'undo']) {
    const h = harness({ locale: 'zh-CN', scripts: kind === 'undo' ? [fine, lost, fine] : [lost, fine] }); h.runner.NET_WAITS_MS = [30, 30, 30]; h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40);
    const log = () => Object.entries(h.log.writes).filter(([f]) => /chat.*jsonl$/.test(f)).map(([, s]) => s).join('');
    if (kind === 'undo') { p.pane().input.type('问题'); p.pane().send.click(); await settle(300); }
    const before = log(), append = h.runner.appendLog; let pressed = 0, undo = null;
    h.runner.appendLog = async function (ctx, lines) {
      const r = await append.call(this, ctx, lines);
      if (lines.some(l => l.includes('"subtype":"retry"')) && !pressed++) { await wait(5); if (kind === 'undo') undo = h.runner.undoReplace([...h.runner.replaced.keys()][0]); else h.runner.cancel(); await wait(5); }
      return r;
    };
    if (kind === 'undo') h.runner.editTurn(p.pane(), h.runner.runsOf(p.pane().entries)[0].prompt, '新问题', null).catch(() => {});
    else { p.pane().input.type('问题'); p.pane().send.click(); }
    await settle(300); if (undo) await undo; for (let i = 0; i < 5; i++) { await wait(20); await settle(60); }
    facts[kind] = { pressed, calls: h.log.calls.length, same: log() === before, queue: h.runner.queue.length, said: p.pane().list.children.map(textOf).join('|').includes('已取消') };
    h.runner.stop();
  }
  // Zotero closed during a wait: the log says a further try comes, but none is waited for
  {
    const { h, p } = await ask([lost], [10000]); const log = Object.entries(h.log.writes).find(([f]) => /chat.*jsonl$/.test(f)); h.runner.stop();
    const g = harness({ locale: 'zh-CN', logs: { [log[0]]: log[1] } }); g.runner.start('x'); const q = await g.pane(g.item1); await settle(100);
    const text = q.pane().list.children.map(textOf).join('|'); facts.reopened = [text.includes('自动重试'), text.includes('连不上')]; g.runner.stop();
  }
  const r = harness({ locale: 'en-US' }).runner;
  const kinds = [['responseTooManyFailedAttempts', 429], ['responseStreamConnectionFailed', 403], ['httpConnectionFailed', null], ['responseStreamDisconnected', 502]];
  facts.status = kinds.map(([k, s]) => [r.unreachable('x', { [k]: { httpStatusCode: s } }), r.transient('x', { [k]: { httpStatusCode: s } })]);
  facts.limited = ['stream disconnected before completion: Rate limit reached for gpt. Please try again in 11s.'].map(s => [r.unreachable(s), r.transient(s, 'other')])[0];
  facts.words = ['workspace routing discovery failed', 'stream disconnected before completion: tls handshake eof', 'API Error: 529 overloaded', 'model gpt-9 is not available', 'the connection between layers'].map(s => r.failureWords(s, 'codex'));
  facts.kind = r.failureWords('x', 'codex', { httpConnectionFailed: { httpStatusCode: null } });
  facts.log = r.entries({ type: 'result', agent: 'codex', subtype: 'error_during_execution', is_error: true, unreachable: true, result: 'other' }).map(e => e.text);
  facts.old = r.entries({ type: 'scholium', subtype: 'retry' }).map(e => e.text);
  process.stdout.write(JSON.stringify(facts)); process.exit(0);
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""
LOST = "连不上 Claude Code 的服务：请检查网络或代理，然后重试。（API Error: Connection error.）"


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_three_more_tries_then_the_reason(facts):
    assert "NET_WAITS_MS: [10000, 30000, 60000]" in (PLUGIN / "modules" / "runner.js").read_text(encoding="utf-8")
    a = facts["all"]
    assert a["calls"] == 4 and a["queue"] == 0 and a["marks"] == 3
    assert [t for run in a["shown"] for t in run] == [LOST + "重试"], "only the last try's failure"
    assert a["retry"] is True, "with Retry"


def test_a_later_try_that_answers_leaves_no_failure(facts):
    assert facts["third"] == {"calls": 3, "shown": [], "text": True, "left": False}, "nor the message Claude Code wrote it in"


def test_the_wait_counts_down_and_can_be_ended(facts):
    w = facts["wait"]
    assert w["first"] == {"state": "10 秒后重试", "button": "立即重试"} and w["later"]["state"] == "6 秒后重试"
    assert w["shown"] == [LOST, "10 秒后自动重试（1/3）"] and w["mark"] == [[10, 1, 3]] and w["times"] == 1, "said once"
    assert w["now"]["calls"] == 2 and w["now"]["queue"] == 0 and w["now"]["after"]["button"] is None
    assert facts["kept"][1] == "1", "an update goes on counting"


def test_every_failure_is_shown_as_one(facts):
    o = facts["others"]
    assert o["API Error: 529 Overloaded"] == {"calls": 4, "last": ["scholium-entry final error"], "times": 1, "runs": 2}, "the question, and the last try's failure"
    assert o["Credit balance is too low"] == {"calls": 1, "last": ["scholium-entry final error"], "times": 1, "runs": 1}


def test_stop_and_undo_while_the_failure_is_written(facts):
    assert facts["stop"] == {"pressed": 1, "calls": 1, "same": False, "queue": 0, "said": True}
    assert facts["undo"] == {"pressed": 1, "calls": 2, "same": True, "queue": 0, "said": False}, "the log is as before the edit"


def test_a_wait_that_zotero_did_not_outlive_is_not_shown(facts):
    assert facts["reopened"] == [False, True]


def test_what_the_service_answered_is_no_missing_network(facts):
    assert facts["status"] == [[False, True], [False, False], [True, True], [False, True]]
    assert facts["limited"] == [False, True]


def test_the_words_of_a_failure(facts):
    lead = "Codex's service cannot be reached: check the network or the proxy, then try again. "
    assert facts["words"] == [lead + "(workspace routing discovery failed)", lead + "(stream disconnected before completion: tls handshake eof)",
                              "API Error: 529 overloaded", "model gpt-9 is not available", "the connection between layers"]
    assert facts["kind"] == lead + "(x)" and facts["log"] == [lead + "(other)"]
    assert facts["old"] == ["The connection failed; trying once more in 30 seconds"], "a log of an earlier version"
    for path in (PLUGIN / "content" / "i18n").glob("*.js"):
        text = path.read_text(encoding="utf-8")
        assert all(k in text for k in ("retryWait: s =>", "retryNow: ", "retryingIn: (s, n, of) =>", "unreachable: (a, said) =>")), path.name
