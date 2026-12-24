"""Claude Code or Codex replacing itself while a message is sent: npm puts the program's folder aside, a few bytes stand in its
place until the install script has run, and the message waits until the whole program is there."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const ok = text => [ev({ type: 'system', subtype: 'init', apiKeySource: 'none', model: 'claude-opus-5-5', session_id: 'S1' }), said(text),
                    ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: 'S1' })];
const until = async f => { for (let i = 0; i < 400 && !f(); i++) await new Promise(r => setTimeout(r, 5)); await settle(20); return !!f(); };
const facts = {};
const scenario = async (name, fn) => {
  try { facts[name] = await fn(); }
  catch (e) { facts[name] = { threw: String(e && e.stack || e).split('\n').slice(0, 3).join(' | ') }; }
};
// a section whose claude.exe is as `is` says: gone, the package's placeholder, or there
const updating = async (scripts, more = {}) => {
  const h = harness({ scripts, updates: true, ...more }), is = { now: 'there', looks: 0 };
  const was = { exists: h.io.exists, stat: h.io.stat }, own = p => /claude-code[\\/]bin[\\/]claude\.exe$/.test(p);
  h.io.exists = async p => { if (!own(p)) return was.exists(p); is.looks++; return is.now !== 'gone' && is.now !== 'uninstalled'; };
  // npm's folders changed just now: the package's own stays, its program goes (uninstalled: neither is there)
  const npm = /@anthropic-ai([\\/]claude-code([\\/]bin)?)?$/, dirs = h.io.exists;
  h.io.exists = async p => (npm.test(p) ? is.now !== 'uninstalled' || /anthropic-ai$/.test(p) : dirs(p));
  h.io.getChildren = async p => { if (npm.test(p)) return is.now === 'uninstalled' ? [] : [p + '/claude-code']; throw Error('NotFoundError'); };
  h.io.stat = async p => { if (npm.test(p)) return { type: 'directory', lastModified: Date.now() - (is.age || 0), size: 0 }; if (!own(p)) return was.stat(p); if (is.now === 'gone' || is.now === 'uninstalled') throw Error('NotFoundError'); return { type: 'regular', lastModified: 0, size: is.now === 'there' ? 1e6 : 500 }; };
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(40);
  const pane = p.pane(), ask = async text => { pane.input.type(text); pane.send.click(); await settle(60); };
  const live = () => { const l = h.runner.viewOf(pane, 'chat').liveTime; return l ? l.node.textContent : null; };
  return { h, is, pane, ask, live, shown: () => pane.list.children.map(textOf).join(' | ') };
};
(async () => {
  await scenario('waits', async () => {
    const { h, is, pane, ask, live, shown } = await updating([ok('第一个回答'), ok('第二个回答')]);
    await ask('问题一'); await settle(300);
    const out = { first: h.log.calls.length };
    is.now = 'gone'; await ask('问题二'); await until(() => /更新/.test(live()));
    Object.assign(out, { asked: shown().includes('问题二'), live: live(), title: pane.state.title, gone: h.log.calls.length });
    is.now = 'placeholder'; const from = is.looks; await until(() => is.looks > from + 4);
    out.placeholder = h.log.calls.length;
    is.now = 'there'; await until(() => shown().includes('第二个回答') && !h.runner.runs.size);
    return Object.assign(out, { then: h.log.calls.length, answered: shown().includes('第二个回答'), missing: shown().includes(h.runner.text('noClaude')) });
  });
  await scenario('stopped', async () => {
    const { h, is, pane, ask } = await updating([ok('第一个回答')]);
    await ask('问题一'); await settle(300);
    is.now = 'gone'; await ask('问题二'); await until(() => [...h.runner.runs.values()].some(r => r.updating));
    pane.send.click(); await until(() => !h.runner.runs.size);   // ■
    const looks = is.looks; is.now = 'there'; await new Promise(r => setTimeout(r, 40));
    return { calls: h.log.calls.length, runs: h.runner.runs.size, still: is.looks === looks };
  });
  // the time runs out; and a computer that never had it is told at once
  await scenario('never back', async () => {
    const { h, is, pane, ask, shown } = await updating([ok('第一个回答')]);
    await ask('问题一'); await settle(300);
    h.runner.UPDATE_WAIT_S = 3; is.now = 'gone'; await ask('问题二'); await until(() => h.log.notices.length && !h.runner.runs.size);
    return { calls: h.log.calls.length, missing: shown().includes(h.runner.text('noClaude')), again: shown().includes(h.runner.text('retry')), runs: h.runner.runs.size };
  });
  await scenario('never there', async () => {
    const { h, is, ask, shown } = await updating([]);
    is.now = 'uninstalled'; is.looks = 0; await ask('问题一'); await settle(60);
    return { missing: shown().includes(h.runner.text('noClaude')), runs: h.runner.runs.size, looks: is.looks };
  });
  // gone while the text is read, after it was found
  await scenario('later', async () => {
    const { h, is, ask, live, shown } = await updating([ok('第一个回答')]);
    const text = h.runner.questionText;
    h.runner.questionText = async function (...a) { is.now = 'gone'; return text.apply(this, a); };
    await ask('问题一'); await until(() => /更新/.test(live()));
    const out = { calls: h.log.calls.length, live: live() };
    is.now = 'there'; await until(() => shown().includes('第一个回答') && !h.runner.runs.size);
    return Object.assign(out, { then: h.log.calls.length, answered: shown().includes('第一个回答') });
  });
  // a path that is wrong, or a program that was removed, is no update
  for (const how of ['wrong path', 'uninstalled', 'gone long ago']) await scenario(how, async () => {
    const { h, is, ask, shown } = await updating([ok('第一个回答')]);
    await ask('问题一'); await until(() => shown().includes('第一个回答') && !h.runner.runs.size);
    if (how === 'wrong path') h.store.set('extensions.scholium.claudePath', 'C:/wrong/claude.exe');
    else if (how === 'uninstalled') is.now = 'uninstalled';
    else { is.now = 'gone'; is.age = 3600000; }
    let waited = false; const f = h.runner.programFor; h.runner.programFor = function (...a) { waited = true; return f.apply(this, a); };
    await ask('问题二'); await until(() => h.log.notices.length && !h.runner.runs.size);
    const said = []; await h.runner.checkClaude((...a) => said.push(a));
    return { waited, state: said[0][1], text: said[0][2], gone: h.runner.text('checkProgramGone'), none: h.runner.text('checkNoProgram', 'claude') };
  });
  // the message after one whose program did not come back is told so at once
  await scenario('second', async () => {
    const { h, is, ask, shown } = await updating([ok('第一个回答'), ok('第三个回答')]);
    await ask('问题一'); await until(() => shown().includes('第一个回答') && !h.runner.runs.size);
    h.runner.UPDATE_WAIT_S = 3; is.now = 'gone'; await ask('问题二'); await until(() => h.log.notices.length && !h.runner.runs.size);
    const again = await h.runner.beingReplaced('claude');
    is.now = 'there'; await ask('问题三'); await until(() => shown().includes('第三个回答'));
    is.now = 'gone';
    return { again, answered: shown().includes('第三个回答'), later: await h.runner.beingReplaced('claude') };
  });
  await scenario('compaction', async () => {
    const { h, is, pane, ask, live, shown } = await updating([ok('第一个回答')]);
    await ask('问题一'); await until(() => shown().includes('第一个回答') && !h.runner.runs.size);
    is.now = 'gone'; h.runner.UPDATE_WAIT_S = 40; await ask('/compact 方法');
    await until(() => [...h.runner.runs.values()].some(r => r.updating));
    const out = { live: live(), title: pane.state.title };
    h.runner.UPDATE_WAIT_S = 0; await until(() => !h.runner.runs.size);
    return Object.assign(out, { box: pane.input.value });
  });
  await scenario('confirmed', async () => {
    const { h, is, pane, ask, shown } = await updating([ok('第一个回答'), ok('第二个回答')]);
    await ask('问题一'); await until(() => shown().includes('第一个回答') && !h.runner.runs.size);
    const r = h.runner, at = 'ATT1/' + pane.shownConv, idle = () => !r.runs.size && !r.active.size;
    r.heldBack.set(at, { keys: { user_edit: ['A1', 'A2'] }, seq: r.sendSeq }); r.paintPane(pane);
    is.now = 'gone'; r.UPDATE_WAIT_S = 3; pane.heldRow.children[2].click();
    await until(() => h.log.notices.length && idle());
    const offered = await until(() => r.heldBack.has(at) && !pane.heldRow.hidden);
    is.now = 'there'; pane.heldRow.children[2].click(); await until(() => h.log.calls.length === 2 && idle());
    return { offered, env: h.log.calls.at(-1).opts.environment.SCHOLIUM_CONFIRMED };
  });
  // npm's newer Codex is being replaced while the Codex app's older one is there
  await scenario('codex', async () => {
    const h = harness({ updates: true, prefs: { 'extensions.scholium.agent': 'codex' }, codex: { versions: { [CODEX_APP]: 'codex-cli 0.130.0\n', [CODEX_NPM]: 'codex-cli 0.170.0\n' }, scripts: [CODEX_SCRIPT, CODEX_SCRIPT, CODEX_SCRIPT] } });
    let gone = false; const was = { exists: h.io.exists, stat: h.io.stat }, npm = /@openai([\\/]codex)?$/;
    h.io.exists = async p => (npm.test(p) ? true : p === CODEX_NPM && gone ? false : was.exists(p));
    h.io.stat = async p => (npm.test(p) ? { type: 'directory', lastModified: Date.now(), size: 0 } : was.stat(p));
    h.runner.start('x'); const p = await h.pane(h.item1); await settle(40); const pane = p.pane();
    const ask = async t => { pane.input.type(t); pane.send.click(); await settle(60); }, runs = () => h.log.codexCalls.filter(c => c.arguments && c.arguments[0] === 'app-server').map(c => c.command === CODEX_NPM ? 'npm' : 'app');
    await ask('问题一'); await until(() => h.log.codexTurns === 1 && !h.runner.runs.size);
    const before = runs().length; gone = true; await ask('问题二'); await until(() => [...h.runner.runs.values()].some(r => r.updating));
    const waits = runs().length === before; gone = false; await until(() => h.log.codexTurns === 2 && !h.runner.runs.size);
    const then = runs().slice(before); gone = true; h.runner.UPDATE_WAIT_S = 3; const from = runs().length;
    await ask('问题三'); await until(() => h.log.codexTurns === 3 && !h.runner.runs.size);
    return { waits, then: [...new Set(then)], late: [...new Set(runs().slice(from))] };
  });
  await scenario('texts', async () => {
    const h = harness({ updates: true, claudeExists: false }), dir = '/appdata/npm/node_modules/@anthropic-ai', was = { stat: h.io.stat, kids: h.io.getChildren };
    const seen = async (age, kids) => {
      h.io.stat = async p => (p === dir ? { type: 'directory', lastModified: Date.now() - age, size: 0 } : was.stat(p));
      const there = h.io.exists; h.io.exists = async p => p === dir || there(p);
      h.io.getChildren = async p => (p === dir ? kids.map(k => dir + '/' + k) : was.kids(p));
      return h.runner.beingReplaced('claude');
    };
    return { aside: await seen(1000, ['.claude-code-aB3', 'sdk']), old: await seen(3600000, ['.claude-code-aB3']), none: await seen(1000, ['sdk']),
             check: (await seen(1000, ['.claude-code-aB3'])) && (await h.runner.programMissing((...a) => a, 'claude')) };
  });
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_a_message_waits_for_a_program_that_is_being_replaced(facts):
    f = facts["waits"]
    assert "threw" not in f, f
    assert f["first"] == f["gone"] == f["placeholder"] == 1, "nothing is started while it is gone, nor the placeholder"
    assert f["asked"], "the question stands in the conversation meanwhile"
    assert f["live"].startswith("Claude Code 正在更新，完成后继续 · ") and "Claude Code 正在更新" in f["title"]
    assert f["then"] == 2 and f["answered"] and not f["missing"]


def test_stop_ends_the_wait(facts):
    assert facts["stopped"] == {"calls": 1, "runs": 0, "still": True}


def test_a_program_that_does_not_come_back_is_reported(facts):
    assert facts["never back"] == {"calls": 1, "missing": True, "again": True, "runs": 0}
    f = facts["never there"]
    assert f["missing"] and f["runs"] == 0 and f["looks"] <= 2, "one that was never there is not waited for"


def test_a_program_that_goes_while_the_text_is_read(facts):
    f = facts["later"]
    assert "threw" not in f, f
    assert f["calls"] == 0 and "正在更新" in f["live"] and f["then"] == 1 and f["answered"]


def test_a_folder_that_npm_has_put_aside(facts):
    f = facts["texts"]
    assert "threw" not in f, f
    assert f["aside"] and not f["old"] and not f["none"] and f["check"] == ["claude", "unknown", "正在更新，稍后再检查一次。"]


def test_a_program_that_is_missing_is_not_said_to_update(facts):
    for how in ("wrong path", "uninstalled", "gone long ago"):
        f = facts[how]
        assert "threw" not in f, f
        assert not f["waited"] and f["state"] == "bad" and f["text"] == f["gone" if how == "wrong path" else "none"], how


def test_the_message_after_a_wait_in_vain_does_not_wait(facts):
    assert facts["second"] == {"again": False, "answered": True, "later": True}, "and once the program was there again, it is waited for"


def test_a_compaction_waits_and_gives_its_words_back(facts):
    f = facts["compaction"]
    assert "threw" not in f, f
    assert "正在更新" in f["live"] and "正在更新" in f["title"] and f["box"] == "/compact 方法"


def test_what_the_user_allowed_outlives_a_program_that_did_not_come_back(facts):
    assert facts["confirmed"] == {"offered": True, "env": "user_edit:A1,A2"}


def test_an_older_codex_is_used_only_when_the_newer_one_does_not_come_back(facts):
    assert facts["codex"] == {"waits": True, "then": ["npm"], "late": ["app"]}
