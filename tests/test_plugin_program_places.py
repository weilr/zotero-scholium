"""Which copy of Claude Code or Codex a run uses, and when one that is gone counts as being replaced: the placeholder of npm's
package beside a native installation, an app uninstalled long ago, a folder's time in the future, a Codex put back to an older
version."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const ok = text => [ev({ type: 'system', subtype: 'init', apiKeySource: 'none', model: 'claude-opus-5-5', session_id: 'S1' }), said(text),
                    ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: 'S1' })];
const until = async f => { for (let i = 0; i < 400 && !f(); i++) await new Promise(r => setTimeout(r, 5)); await settle(20); return !!f(); };
const facts = {};
const scenario = async (name, fn) => { try { facts[name] = await fn(); } catch (e) { facts[name] = { threw: String(e && e.stack || e).split('\n').slice(0, 4).join(' | ') }; } };
const LOCAL = '/home/u/.local/bin/claude.exe';
// world: { files: {path: size}, dirs: {path: age ms} }
const world = (h, w) => {
  const was = { exists: h.io.exists, stat: h.io.stat, kids: h.io.getChildren };
  const known = p => /claude|codex|OpenAI|\.local|localappdata|node_modules/i.test(p) && !/scholium|\.claude\/|\.codex\//.test(p);
  h.io.exists = async p => known(p) ? p in w.files || p in w.dirs : was.exists(p);
  h.io.stat = async p => { if (!known(p)) return was.stat(p); if (p in w.files) return { type: 'regular', size: w.files[p], lastModified: 0 }; if (p in w.dirs) return { type: 'directory', size: 0, lastModified: Date.now() - w.dirs[p] }; throw Error('NotFoundError'); };
  h.io.getChildren = async p => { if (!known(p)) return was.kids(p); if (!(p in w.dirs)) throw Error('NotFoundError'); return [...Object.keys(w.files), ...Object.keys(w.dirs)].filter(f => f.startsWith(p + '/') && !f.slice(p.length + 1).includes('/')); };
};
const open = async (h) => { h.runner.start('x'); const p = await h.pane(h.item1); await settle(40); const pane = p.pane();
  return { pane, ask: async t => { pane.input.type(t); pane.send.click(); await settle(60); }, shown: () => pane.list.children.map(textOf).join(' | '), updating: () => [...h.runner.runs.values()].some(r => r.updating) }; };
const HOUR = 3600000;
(async () => {
  // npm's package is only the placeholder (its install script never ran), and the native installation is there
  await scenario('placeholder and native', async () => {
    const h = harness({ updates: true, scripts: [ok('答')], present: [LOCAL] });
    const w = { files: { [CLAUDE]: 500, [LOCAL]: 2e8 }, dirs: { '/appdata/npm/node_modules/@anthropic-ai/claude-code/bin': 24 * HOUR, '/appdata/npm/node_modules/@anthropic-ai/claude-code': 24 * HOUR, '/appdata/npm/node_modules/@anthropic-ai': 24 * HOUR, '/home/u/.local/bin': HOUR } };
    world(h, w); const u = await open(h);
    await u.ask('问题'); await until(() => !h.runner.runs.size);
    return { calls: h.log.calls.map(c => c.opts.command), none: u.shown().includes(h.runner.text('noClaude')), noClaude: h.runner.text('noClaude') };
  });
  // the Codex app was used this session, then uninstalled some hours ago; AppData\Local changes all the time
  await scenario('app uninstalled long ago', async () => {
    const h = harness({ updates: true, prefs: { 'extensions.scholium.agent': 'codex' }, codex: { versions: { [CODEX_APP]: 'codex-cli 0.170.0\n' }, scripts: [CODEX_SCRIPT, CODEX_SCRIPT] } });
    const w = { files: { [CODEX_APP]: 1e8 }, dirs: { [CODEX_BIN]: HOUR, [CODEX_BIN + '/h1']: HOUR, '/localappdata/OpenAI/Codex': HOUR, '/localappdata/OpenAI': HOUR, '/localappdata': 60000 } };
    world(h, w); const u = await open(h);
    await u.ask('问题一'); await until(() => h.log.codexTurns === 1 && !h.runner.runs.size);
    w.files = {}; w.dirs = { '/localappdata': 60000 };
    const said = []; await h.runner.programMissing((...a) => said.push(a), 'codex');
    await u.ask('问题二'); await until(() => u.updating());
    const waits = u.updating(); h.runner.UPDATE_WAIT_S = 2; await until(() => !h.runner.runs.size);
    return { turns: h.log.codexTurns, waits, check: said[0] };
  });
  await scenario('folder time in the future', async () => {
    const h = harness({ updates: true, scripts: [ok('答')], present: [LOCAL] });
    const w = { files: { [LOCAL]: 2e8 }, dirs: { '/home/u/.local/bin': -30 * 24 * HOUR } };
    world(h, w); const u = await open(h);
    await u.ask('问题'); await until(() => !h.runner.runs.size);
    delete w.files[LOCAL];
    return { first: h.log.calls.length, replaced: await h.runner.beingReplaced('claude') };
  });
  // npm's Codex put back to an older version on purpose, a minute ago and done; the Codex app's is newer than it, older than before
  await scenario('codex pinned lower', async () => {
    const versions = { [CODEX_APP]: 'codex-cli 0.160.0\n', [CODEX_NPM]: 'codex-cli 0.170.0\n' };
    const h = harness({ updates: true, prefs: { 'extensions.scholium.agent': 'codex' }, codex: { versions, scripts: [CODEX_SCRIPT, CODEX_SCRIPT] } });
    const N = '/appdata/npm/node_modules/@openai';
    const w = { files: { [CODEX_APP]: 1e8, [CODEX_NPM]: 1e8 }, dirs: { [CODEX_BIN]: 99 * HOUR, [CODEX_BIN + '/h1']: 99 * HOUR, [N]: 60000, [N + '/codex']: 60000, [N + '/codex/bin']: 60000 } };
    world(h, w); const u = await open(h);
    await u.ask('问题一'); await until(() => h.log.codexTurns === 1 && !h.runner.runs.size);
    versions[CODEX_NPM] = 'codex-cli 0.150.0\n';
    await u.ask('问题二'); await until(() => u.updating() || h.log.codexTurns === 2);
    const waits = u.updating(); const from = h.log.versionCalls.length; h.runner.UPDATE_WAIT_S = 10; await until(() => !h.runner.runs.size);
    return { waits, turns: h.log.codexTurns, versionCallsWhileWaiting: h.log.versionCalls.length - from };
  });
  // the plugin stops while a run waits
  await scenario('plugin stops', async () => {
    const h = harness({ updates: true, scripts: [ok('一'), ok('二')], present: [LOCAL] });
    const w = { files: { [LOCAL]: 2e8 }, dirs: { '/home/u/.local/bin': 1000 } };
    world(h, w); const u = await open(h);
    await u.ask('一'); await until(() => !h.runner.runs.size);
    delete w.files[LOCAL]; await u.ask('二'); await until(() => u.updating());
    const errs = h.log.errors.length; h.runner.stop(); w.files[LOCAL] = 2e8; await new Promise(r => setTimeout(r, 60)); await settle(50);
    return { calls: h.log.calls.length, errors: h.log.errors.slice(errs).map(String) };
  });
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_a_native_claude_is_used_beside_npms_placeholder(facts):
    f = facts["placeholder and native"]
    assert len(f["calls"]) == 1 and f["calls"][0].endswith("/.local/bin/claude.exe") and not f["none"]


def test_an_app_uninstalled_long_ago_is_no_update(facts):
    assert not facts["app uninstalled long ago"]["waits"], facts["app uninstalled long ago"]


def test_a_folder_time_in_the_future_is_no_update(facts):
    assert not facts["folder time in the future"]["replaced"]


def test_a_codex_put_back_to_an_older_version_is_not_waited_for(facts):
    assert not facts["codex pinned lower"]["waits"], facts["codex pinned lower"]


def test_the_plugin_stops_while_a_run_waits(facts):
    assert facts["plugin stops"] == {"calls": 1, "errors": []}
