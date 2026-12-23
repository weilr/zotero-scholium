"""The start and the end of a Codex run: the account check that is not waited for, the second try after a connection Codex
gave up on, whatever it calls the error, and the search program (rg) that comes with Codex on its PATH."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const facts = {};
const scenario = async (name, fn) => {
  try { facts[name] = await fn(); }
  catch (e) { facts[name] = { threw: String(e && e.stack || e).split('\n').slice(0, 3).join(' | ') }; }
};
const CODEX = { 'extensions.scholium.agent': 'codex' };
const methods = proc => proc.sent.map(m => m.method).filter(m => typeof m === 'string');
const ask = async (h, wait = 500) => {
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(40);
  p.pane().input.type('问题'); p.pane().send.click(); await settle(wait);
  return p;
};
const lost = kind => note('error', { error: { message: 'Reconnecting... 5/5', codexErrorInfo: { [kind]: { httpStatusCode: null } }, additionalDetails: 'workspace routing discovery failed' },
                                     willRetry: true, threadId: 'T1', turnId: 'TURN' });
const failed = info => turnDone({ status: 'failed', error: { message: 'workspace routing discovery failed', codexErrorInfo: info, additionalDetails: null } });
const began = note('turn/started', { threadId: 'T1', turn: { id: 'TURN', status: 'inProgress' } });
const words = coItem('completed', { type: 'agentMessage', id: 'm1', text: '先看摘要。' });
(async () => {
  // account/read takes its time: the turn begins without it
  await scenario('accountHeld', async () => {
    const h = harness({ prefs: CODEX, codex: { scripts: [CODEX_FOLLOW], answers: { 'account/read': () => 'HOLD' } } });
    const p = await ask(h);
    const r = { sent: methods(h.log.codexProcs.at(-1)), busy: p.pane().busy, turns: h.log.codexTurns };
    h.runner.stop();
    return r;
  });

  // the connection is lost for good, and Codex ends the turn with an error of kind "other"
  for (const [name, script] of [['lostOther', [began, lost('responseStreamDisconnected'), failed('other')]],
                                ['lostNoKind', [began, lost('responseStreamDisconnected'), failed(null)]],
                                ['otherAlone', [began, failed('other')]],
                                ['backThenOther', [began, lost('responseStreamDisconnected'), words, failed('other')]],
                                ['lostThenLimit', [began, lost('responseStreamDisconnected'), failed('usageLimitExceeded')]],
                                ['lostUnauthorized', [began, lost('unauthorized'), failed('other')]]]) {
    await scenario(name, async () => {
      const h = harness({ prefs: CODEX, codex: { scripts: [script, CODEX_FOLLOW] } });
      const p = await ask(h);
      const waiting = h.runner.queue.filter(j => j.retried).length;
      if (waiting) { h.runner.queue[0].retryAt = 0; await new Promise(r => setTimeout(r, 60)); await settle(600); }
      const r = { waiting, turns: h.log.codexTurns, queue: h.runner.queue.length, busy: p.pane().busy };
      h.runner.stop();
      return r;
    });
  }

  // rg: the folder that comes with the Codex found, after the PATH there is; none when the PATH has one or Codex has none
  const VENDOR = '/appdata/npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc';
  const path = async (codexPath, present, extra = {}) => {
    const h = harness(Object.assign({ prefs: Object.assign({ 'extensions.scholium.codexPath': codexPath }, CODEX), present: [codexPath].concat(present), env: { Path: 'C:/bin;C:/tools', PATH: 'C:/bin;C:/tools' } }, extra));
    await ask(h, 300);
    const e = h.log.codexCalls.at(-1).environment;
    h.runner.stop();
    return { Path: e.Path === undefined ? null : e.Path, PATH: e.PATH === undefined ? null : e.PATH };
  };
  await scenario('rg', async () => ({
    npm: await path(VENDOR + '/bin/codex.exe', [VENDOR + '/codex-path/rg.exe']),
    earlier: await path(VENDOR + '/codex/codex.exe', [VENDOR + '/path/rg.exe']),
    app: await path('/localappdata/OpenAI/Codex/bin/h9/codex.exe', ['/localappdata/OpenAI/Codex/bin/rg.exe']),
    there: await path(VENDOR + '/bin/codex.exe', [VENDOR + '/codex-path/rg.exe', 'C:/tools/rg.exe']),
    none: await path(VENDOR + '/bin/codex.exe', []),
    mac: await path('/Applications/Codex.app/Contents/Resources/codex', ['/Applications/Codex.app/Contents/Resources/rg'], { os: 'Darwin', env: { PATH: '/usr/bin' } }),
  }));

  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_the_turn_does_not_wait_for_the_account_check(facts):
    a = facts["accountHeld"]
    assert "account/read" in a["sent"] and "turn/start" in a["sent"] and a["turns"] == 1 and a["busy"] is False, a


@pytest.mark.parametrize("name", ["lostOther", "lostNoKind"])
def test_a_connection_codex_gave_up_on_is_tried_once_more(facts, name):
    assert facts[name] == {"waiting": 1, "turns": 2, "queue": 0, "busy": False}


@pytest.mark.parametrize("name", ["otherAlone", "backThenOther", "lostThenLimit", "lostUnauthorized"])
def test_other_failures_are_not_tried_again_for_it(facts, name):
    assert facts[name]["waiting"] == 0 and facts[name]["turns"] == 1, facts[name]


def test_codex_finds_the_search_program_that_comes_with_it(facts):
    r = facts["rg"]
    vendor = "/appdata/npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc"
    assert r["npm"] == {"Path": "C:/bin;C:/tools;" + vendor + "/codex-path", "PATH": None}, "under the name the environment has"
    assert r["earlier"]["Path"].endswith(";" + vendor + "/path") and r["app"]["Path"].endswith(";/localappdata/OpenAI/Codex/bin")
    assert r["mac"]["PATH"].endswith(":/Applications/Codex.app/Contents/Resources")
    assert r["there"] == r["none"] == {"Path": None, "PATH": None}
