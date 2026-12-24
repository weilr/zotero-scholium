"""The configurations of Claude Code and Codex the user switches between: a name and a config folder each, never a key. The
runs' environment and logs, the sessions of a conversation in each folder, a usage limit that holds one configuration only,
the model, the effort and the model list of each, a folder that is not there, an edited question, an update, the section's
select, and the settings page."""
import json
import subprocess

import pytest

from plugin_harness import NODE, PLUGIN, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const facts = {};
const scenario = async (name, fn) => {
  try { facts[name] = await fn(); }
  catch (e) { facts[name] = { threw: String(e && e.stack || e).split('\n').slice(0, 4).join(' | ') }; }
};
const P = 'extensions.scholium.';
const B = 'D:/work/claude-b', C = 'D:/work/codex-c';
// two folders that are there
const FOLDERS = { [B + '/settings.json']: '{}', [C + '/config.toml']: '' };
const CONFIGS = JSON.stringify({ claude: [{ id: '1', name: 'Work', dir: B }], codex: [{ id: '1', name: 'Team', dir: C }] });
const init = s => ev({ type: 'system', subtype: 'init', apiKeySource: 'none', model: 'claude-opus-5-5', session_id: s });
const ok = (text, s) => [init(s), ev({ type: 'assistant', uuid: 'u-' + text, session_id: s, message: { content: [{ type: 'text', text }] } }),
                         ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: s })];
const limited = s => [init(s), ev({ type: 'rate_limit_event', rate_limit_info: { status: 'rejected', resetsAt: Math.floor(Date.now() / 1000) + 7200 } }),
                      ev({ type: 'result', subtype: 'success', is_error: true, result: "You've hit your limit", session_id: s })];
const start = async (extra = {}) => {
  const h = harness(Object.assign({}, extra, { prefs: Object.assign({ [P + 'configs']: CONFIGS }, extra.prefs), logs: Object.assign({}, FOLDERS, extra.logs) }));
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(60);
  return { h, p };
};
const say = async (p, text, wait = 400) => { p.pane().input.type(text); p.pane().send.click(); await settle(wait); };
// a Claude Code run: its folder, the session it resumes, and what of the conversation its prompt has
const call = (h, i) => {
  const c = h.log.calls[i];
  if (!c) return null;
  const a = c.opts.arguments, r = a.indexOf('--resume'), d = a.indexOf('--add-dir');
  return { dir: 'CLAUDE_CONFIG_DIR' in c.opts.environment ? c.opts.environment.CLAUDE_CONFIG_DIR : null, resume: r >= 0 ? a[r + 1] : null, skill: d >= 0 ? a[d + 1] : null,
           has: ['问一', '答一', '问二', '答二', '问三', '答三'].filter(w => (h.log.stdin[i] || '').includes(w)) };
};
const runLines = h => Object.entries(h.log.writes).filter(([k]) => /conversations\/chat-[^/]*\.jsonl$/.test(k)).flatMap(([, t]) => t.split('\n').filter(Boolean).map(l => JSON.parse(l)))
  .filter(l => l.type === 'scholium' && l.subtype === 'run').map(l => 'home' in l ? l.home : null);
(async () => {
  // each folder has its own session of the conversation, given what it has not seen; back in the first, its session goes on
  await scenario('switching', async () => {
    const { h, p } = await start({ scripts: [ok('答一', 'S1'), ok('答二', 'S2'), ok('答三', 'S1'), ok('答四', 'S2')], present: [B + '/skills/zotero-scholium'] });
    await say(p, '问一');
    p.pane().config.change('1'); await settle(60);
    await say(p, '问二');
    p.pane().config.change(''); await settle(60);
    await say(p, '问三');
    p.pane().config.change('1'); await settle(60);
    await say(p, '问四');
    const r = { calls: [0, 1, 2, 3].map(i => call(h, i)), homes: runLines(h) };
    h.runner.stop();
    return r;
  });

  await scenario('codex', async () => {
    const { h, p } = await start({ prefs: { [P + 'agent']: 'codex' }, codex: { scripts: [CODEX_FOLLOW, CODEX_FOLLOW, CODEX_FOLLOW], newThreads: true } });
    await say(p, '问一', 600);
    h.runner.chooseConfig('codex', '1'); await settle(200);
    await say(p, '问二', 600);
    h.runner.chooseConfig('codex', ''); await settle(200);
    await say(p, '问三', 600);
    const turns = h.log.codexProcs.map((x, i) => [x, h.log.codexCalls[i]]).filter(([x]) => x.sent.some(m => m.method === 'turn/start'))
      .map(([x, o]) => ({ home: o.environment.CODEX_HOME === undefined ? null : o.environment.CODEX_HOME,
                          open: x.sent.filter(m => ['thread/start', 'thread/resume'].includes(m.method)).map(m => [m.method, m.params.threadId || null]) }));
    // a thread waits to be archived by a run with the folder that holds it
    h.runner.queueArchive('OLD', C); h.runner.queueArchive('OWN');
    const list = JSON.parse(h.store.get(P + 'codexArchive'));
    h.runner.chooseConfig('codex', '1'); await settle(100);
    await say(p, '问四', 600);
    const r = { turns, homes: runLines(h), list, left: h.store.get(P + 'codexArchive'),
                archived: h.log.codexProcs.at(-1).sent.concat(...h.log.codexProcs.map(x => x.sent)).filter(m => m.method === 'thread/archive').some(m => m.params.threadId === 'OLD') };
    h.runner.stop();
    return r;
  });

  // chosen while a run goes on: that run keeps its folder, what waits behind it takes the new one
  await scenario('whileRunning', async () => {
    const { h, p } = await start({ scripts: [[init('S1'), 'HOLD'].concat(ok('答一', 'S1').slice(1)), ok('答二', 'S2')] });
    p.pane().input.type('问一'); p.pane().send.click();
    for (let i = 0; i < 3000 && !h.log.release; i++) await tick();
    p.pane().input.type('问二'); p.pane().send.click(); await settle(40);
    h.runner.chooseConfig('claude', '1'); await settle(40);
    h.log.release(); await settle(600);
    const r = { calls: [0, 1].map(i => call(h, i)), homes: runLines(h) };
    h.runner.stop();
    return r;
  });

  // a usage limit holds the runs of its configuration; another one goes on, and the interrupted run continues in its own
  await scenario('limit', async () => {
    const { h, p } = await start({ scripts: [limited('S1'), ok('答二', 'S2'), ok('答一', 'S1')] });
    const p2 = await h.pane(h.item2); await settle(40);
    await say(p, '问一');
    const held = { keys: Object.keys(h.runner.paused || {}), calls: h.log.calls.length };
    h.runner.chooseConfig('claude', '1'); await settle(40);
    await say(p2, '问二');
    const other = { calls: h.log.calls.length, second: call(h, 1), waiting: h.runner.queue.length, paused: Object.keys(h.runner.paused || {}) };
    p.pane().resume.click(); await settle(500);
    const r = { held, other, third: call(h, 2), after: { paused: h.runner.paused, queue: h.runner.queue.length } };
    h.runner.stop();
    return r;
  });

  // an update hands the pause and the interrupted run over with their folder
  await scenario('update', async () => {
    const { h, p } = await start({ prefs: { [P + 'claudeConfig']: '1' }, scripts: [limited('S1')] });
    await say(p, '问一');
    await h.runner.stop(true); await settle(200);
    const carried = JSON.parse(h.store.get(P + 'carryOver'));
    const g = harness({ prefs: { [P + 'configs']: CONFIGS, [P + 'carryOver']: JSON.stringify(carried) }, logs: Object.assign({}, h.log.writes), scripts: [ok('答一', 'S1')] });
    g.runner.start('x', true); await settle(300);
    const paused = Object.values(g.runner.paused || {}).map(q => [q.agent, q.home]);
    const before = g.log.calls.length;
    g.runner.resumeQueue(); await settle(400);
    const r = { homes: carried.jobs.map(j => j.home), pauses: Object.values(carried.paused), paused, before, run: call(g, 0) };
    g.runner.stop();
    return r;
  });

  // an edited question whose first answer came with another configuration
  await scenario('edit', async () => {
    const { h, p } = await start({ scripts: [ok('答一', 'S1'), ok('答二', 'S1'), ok('新答', 'S2'), ok('答三', 'S9')] });
    await say(p, '问一'); await say(p, '问二');
    h.runner.chooseConfig('claude', '1'); await settle(60);
    const conv = p.pane().shownConv;
    const prompt = (await h.runner.readLog('ATT1', conv)).entries.find(e => e.kind === 'prompt' && e.turn === 1);
    await h.runner.editTurn(p.pane(), prompt, '新问二'); await settle(500);
    h.runner.endReplaced('ATT1/' + conv);
    h.runner.chooseConfig('claude', ''); await settle(60);
    await say(p, '问三');
    const args = h.log.calls[3].opts.arguments;
    const r = { edited: call(h, 2), back: call(h, 3), point: args.includes('--resume-session-at') ? args[args.indexOf('--resume-session-at') + 1] : null };
    h.runner.stop();
    return r;
  });

  // the model, the effort and the list of each configuration
  await scenario('models', async () => {
    const { h, p } = await start({});
    const of = () => ({ model: p.view().model, effort: p.view().effort, labels: p.view().modelLabels.length, chip: p.pane().chip.title, config: p.pane().config.value,
                        configs: p.pane().config.children.map(o => o.textContent) });
    p.pane().model.change('haiku'); p.pane().model.change('sonnet-x'); p.pane().model.change('claude-opus-4-6'); p.pane().effort.change('max');
    const own = of();
    h.runner.chooseConfig('claude', '1'); await settle(200);
    const work = of();
    p.pane().model.change('fable'); p.pane().effort.change('low');
    h.runner.chooseConfig('claude', ''); await settle(100);
    const back = of();
    h.runner.chooseConfig('claude', '1'); await settle(100);
    const again = of();
    const asked = h.log.modelCalls.map(o => (o.opts || o).environment.CLAUDE_CONFIG_DIR || null);
    const lists = Object.keys(JSON.parse(h.store.get(P + 'modelLists')));
    h.runner.removeConfig('claude', '1'); await settle(100);
    const removed = Object.assign(of(), { kept: Object.keys(JSON.parse(h.store.get(P + 'configKept'))), files: Object.keys(h.log.writes).filter(f => f.startsWith(B)), pref: h.store.get(P + 'claudeConfig') });
    h.runner.stop();
    return { own, work, back, again, asked, lists, removed };
  });

  // a list that arrives after another configuration was chosen is not that one's
  await scenario('lateList', async () => {
    const { h, p } = await start({ models: 'open' });
    const first = h.runner.modelsLoading.claude;
    h.runner.chooseConfig('claude', '1'); await settle(60);
    const second = h.runner.modelsLoading.claude;
    const r = { first: first && first.home, second: second && second.home, calls: h.log.modelCalls.length };
    h.fire(); await settle(60);
    h.runner.stop();
    return r;
  });

  // a folder that is not there: nothing is started with it
  await scenario('gone', async () => {
    const lists = JSON.stringify({ claude: [{ id: '1', name: 'Old', dir: 'D:/nowhere' }], codex: [{ id: '1', name: 'Old', dir: 'D:/nowhere' }] });
    const out = {};
    for (const agent of ['claude', 'codex']) {
      const { h, p } = await start({ prefs: { [P + 'configs']: lists, [P + 'agent']: agent, [P + agent + 'Config']: '1' } });
      await say(p, '问一');
      const lines = [];
      await h.zotero.Scholium.setupCheck(l => lines.push(l));
      out[agent] = { runs: h.log.calls.length + h.log.codexTurns, lists: h.log.modelCalls.length, servers: h.log.codexCalls.filter(o => o.environment.CODEX_HOME === 'D:/nowhere').length,
                     said: p.view().flat.map(e => e[1]).filter(t => String(t).includes('D:/nowhere')).length > 0, check: lines.find(l => l.id === agent), skill: lines.some(l => l.id === agent + 'Skill') };
      h.runner.stop();
    }
    return out;
  });

  await scenario('saving', async () => {
    const { h } = await start({ prefs: { [P + 'configs']: '' }, present: [] });
    const r = h.runner, s = h.zotero.Scholium;
    const own = r.ownConfigDir('claude');
    const said = [await s.saveConfig('claude', { name: 'x', dir: '' }), await s.saveConfig('claude', { name: 'x', dir: 'D:/nowhere' }),
                  await s.saveConfig('claude', { name: '  Work   one ', dir: '"' + B + '/"' }), await s.saveConfig('claude', { name: 'again', dir: B + '/' }),
                  await s.saveConfig('claude', { name: '', dir: C }), await s.saveConfig('codex', { name: '', dir: C })];
    const list = s.configs();
    s.chooseConfig('claude', '2');
    const chosen = r.configDir('claude');
    await s.saveConfig('claude', { id: '2', name: 'Renamed', dir: C });
    const renamed = [r.config('claude'), r.configDir('claude')];
    s.chooseConfig('claude', 'no such');
    const none = r.configDir('claude');
    s.chooseConfig('claude', '2'); s.removeConfig('claude', '2');
    await s.saveConfig('claude', { name: 'Later', dir: C }); const later = r.configDir('claude'); s.removeConfig('claude', '2');
    // a folder in other words is the same one; renamed on the disk it keeps its model; a program pasted with quotes
    const real = r.isFolder; r.isFolder = async () => true;
    const words = []; for (const d of [B + '/./', B + '/../' + B.split('/').pop(), B.replace(/\//g, '//'), B.replace(/\//g, '\\')]) words.push(await s.saveConfig('claude', { name: 'x', dir: d }));
    const typed = ['D:\\', '"D:/a b/"', '\\\\srv\\share\\x\\', '~/x'].map(d => r.folderTyped(d));
    s.chooseConfig('claude', '1'); r.setPref('claudeModel', 'haiku'); await s.saveConfig('claude', { id: '1', name: 'Work one', dir: 'D:/moved' });
    const moved = [r.config('claude').dir, r.modelPref('claude')]; await s.saveConfig('claude', { id: '1', name: 'Work one', dir: B }); s.chooseConfig('claude', '');
    // the same folder in another spelling stays as it was written, for what is kept of it
    r.setConfigs('claude', [{ id: '1', name: 'Work one', dir: 'd:\\work\\\\b\\' }]); s.chooseConfig('claude', '1'); r.setPref('claudeModel', 'haiku');
    await s.saveConfig('claude', { id: '1', name: 'New name', dir: 'D:/Work/b' }); const spelled = [r.config('claude').dir, r.config('claude').name, r.modelPref('claude')];
    r.setConfigs('claude', [{ id: '1', name: 'Work one', dir: B }]); s.chooseConfig('claude', '');
    const late = await s.saveConfig('claude', { name: 'late', dir: 'D:/late', wanted: () => false }), after = r.configs('claude').length; r.isFolder = real;
    const exists = r.exists; r.exists = async p => p === 'D:/bin/claude.exe'; r.setPref('claudePath', ' "D:/bin/claude.exe" '); const program = await r.findClaude(); r.exists = exists; r.setPref('claudePath', '');
    const more = { words, typed, moved, spelled, late, after, program, home: r.home() };
    h.store.set(P + 'configs', '{broken'); const broken = r.configs('claude');
    h.store.set(P + 'configs', JSON.stringify({ claude: [{ id: '1', name: 'a' }, null, { id: '2', name: 'b', dir: B, key: 'sk-secret' }] })); const odd = r.configs('claude');
    const out = { more, said, list, chosen, renamed, none, removed: r.configDir('claude'), later, broken, odd, own,
                  login: [r.loginText('claude', r.text('notSignedIn', 'claude'), B), r.loginText('codex', r.text('notSignedIn', 'codex'), ''), r.loginText('claude', r.text('notSignedIn', 'claude'), 'D:/$&')] };
    r.stop();
    const mac = harness({ os: 'Darwin', prefs: { [P + 'configs']: CONFIGS, [P + 'claudeConfig']: '1' }, logs: FOLDERS });
    out.mac = mac.runner.loginText('claude', 'run claude');
    return out;
  });

  // Manage… opens the settings page and leaves the choice
  await scenario('manage', async () => {
    const { h, p } = await start({ prefs: { [P + 'claudeConfig']: '1' } });
    p.pane().config.change(h.runner.MANAGE_CONFIGS); await settle(20);
    const r = { opened: h.log.openedPrefs.length, value: p.pane().config.value, chosen: h.runner.configDir('claude') };
    h.runner.stop();
    return r;
  });

  // an earlier version's Codex home folder: its sessions go on in it, though its logs name no folder
  await scenario('adopted', async () => {
    const DIR = '/data/scholium/papers/ATT1/conversations/', conv = 'chat-20261101-120000';
    const L = o => JSON.stringify(o) + '\n';
    const log = L({ type: 'scholium', subtype: 'run', agent: 'codex', user: '问一', at: 1000 }) + L({ type: 'scholium', subtype: 'prompt', text: '问一', question: true })
      + L({ type: 'system', subtype: 'init', agent: 'codex', model: 'gpt-6-luna', session_id: 'T7' })
      + L({ method: 'item/completed', params: { item: { type: 'agentMessage', id: 'm', text: '答一' }, threadId: 'T7', turnId: 'K1' } })
      + L({ method: 'turn/completed', params: { threadId: 'T7', turn: { id: 'K1', status: 'completed' } } })
      + L({ type: 'result', agent: 'codex', subtype: 'success', is_error: false, result: '答一', session_id: 'T7' }) + L({ type: 'scholium', subtype: 'time', at: 2000 });
    const h = harness({ prefs: { [P + 'agent']: 'codex', [P + 'codexHome']: C, [P + 'codexServers']: '["mine"]' }, codex: { scripts: [CODEX_FOLLOW] },
                        logs: Object.assign({ [DIR + conv + '.jsonl']: log, [DIR + 'index.json']: JSON.stringify({ chat: conv, titles: {}, annotation: {} }) }, FOLDERS) });
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(60);
    await say(p, '问二', 600);
    const run = h.log.codexProcs.map((x, i) => [x, h.log.codexCalls[i]]).find(([x]) => x.sent.some(m => m.method === 'turn/start'));
    const opened = run[0].sent.find(m => ['thread/start', 'thread/resume'].includes(m.method));
    const r = { home: run[1].environment.CODEX_HOME, open: [opened.method, opened.params.threadId || null], servers: Object.keys((opened.params.config || {}).mcp_servers || {}),
                prefs: [h.store.get(P + 'codexHome'), h.store.get(P + 'codexServers'), h.store.get(P + 'codexConfig')] };
    h.runner.stop();
    return r;
  });

  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""

B, C = "D:/work/claude-b", "D:/work/codex-c"


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    got = run_scenarios(SCENARIOS, tmp_path_factory)
    assert not {k: v for k, v in got.items() if isinstance(v, dict) and "threw" in v}
    return got


def test_each_configuration_has_its_own_session_of_a_conversation(facts):
    s = facts["switching"]
    a, b, c, d = s["calls"]
    assert [x["dir"] for x in s["calls"]] == [None, B, None, B] and s["homes"] == [None, B, None, B], "the log names the folder"
    assert [x["resume"] for x in s["calls"]] == [None, None, "S1", "S2"], "a new session, then each folder's own goes on"
    assert b["has"] == ["问一", "答一", "问二"], "the new session is given the conversation"
    assert c["has"] == ["问二", "答二", "问三"], "the one that goes on is given what it has not seen"
    assert d["has"] == ["问三", "答三"]
    assert b["skill"] == B + "/skills/zotero-scholium", "the skill of the folder"


def test_codex_runs_with_the_folder_and_its_own_threads(facts):
    c = facts["codex"]
    assert [t["home"] for t in c["turns"]] == [None, C, None] and c["homes"] == [None, C, None, C]
    assert [t["open"][0] for t in c["turns"]] == [["thread/start", None], ["thread/start", None], ["thread/resume", "T1"]]
    assert c["list"] == [{"id": "OLD", "home": C}, "OWN"]
    assert c["archived"] is True and c["left"] == '["OWN"]', "a run archives the threads of its own folder only"


def test_a_run_keeps_its_configuration_and_what_waits_takes_the_new_one(facts):
    w = facts["whileRunning"]
    assert [c["dir"] for c in w["calls"]] == [None, B] and w["homes"] == [None, B]
    assert w["calls"][1]["resume"] is None and w["calls"][1]["has"] == ["问一", "答一", "问二"]


def test_a_usage_limit_holds_its_configuration_only(facts):
    r = facts["limit"]
    assert r["held"] == {"keys": ["claude"], "calls": 1}
    assert r["other"]["calls"] == 2 and r["other"]["second"]["dir"] == B, "the other configuration goes on"
    assert r["other"]["waiting"] == 1 and r["other"]["paused"] == ["claude"]
    assert r["third"]["dir"] is None and r["third"]["resume"] == "S1", "the interrupted run continues where its session is"
    assert r["after"] == {"paused": None, "queue": 0}


def test_an_update_keeps_the_folder_of_a_paused_run(facts):
    u = facts["update"]
    assert u["homes"] == [B] and [(p["agent"], p["home"]) for p in u["pauses"]] == [("claude", B)]
    assert u["paused"] == [["claude", B]] and u["before"] == 0
    assert u["run"]["dir"] == B and u["run"]["resume"] == "S1", "though the agent's own folder is chosen in the new copy"


def test_an_edited_question_after_a_switch(facts):
    e = facts["edit"]
    assert e["edited"]["dir"] == B and e["edited"]["resume"] is None and e["edited"]["has"] == ["问一", "答一", "问二"], "新问二"
    assert e["back"]["dir"] is None and e["back"]["resume"] == "S1" and e["point"] == "u-答一", "the first folder's session goes back to before it"


def test_each_configuration_has_its_model_effort_and_list(facts):
    m = facts["models"]
    assert (m["own"]["model"], m["own"]["effort"], m["own"]["config"]) == ("claude-opus-4-6", "max", "")
    assert m["own"]["configs"] == ["默认", "Work", "管理配置…"] and "Work" not in m["own"]["chip"]
    assert (m["work"]["model"], m["work"]["config"]) == ("opus", "1") and m["work"]["chip"].startswith("Claude Code · Work · Opus 5.5")
    assert (m["back"]["model"], m["back"]["effort"]) == ("claude-opus-4-6", "max")
    assert (m["again"]["model"], m["again"]["effort"]) == ("fable", "low")
    assert m["asked"][:2] == [None, B] and m["lists"] == ["claude", "claude " + B]
    assert m["removed"]["config"] == "" and m["removed"]["pref"] == "" and m["removed"]["model"] == "claude-opus-4-6"
    assert m["removed"]["kept"] == ["claude"] and m["removed"]["files"] == [B + "/settings.json"], "its folder stays as it is"


def test_a_model_list_belongs_to_the_configuration_it_was_asked_for(facts):
    assert facts["lateList"] == {"first": "", "second": B, "calls": 2}


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_a_folder_that_is_not_there_starts_nothing(facts, agent):
    g = facts["gone"][agent]
    assert g["runs"] == g["lists"] == g["servers"] == 0 and g["said"] is True
    assert g["check"]["state"] == "bad" and "D:/nowhere" in g["check"]["text"] and "Old" in g["check"]["text"] and g["skill"] is False


def test_saving_choosing_and_removing(facts):
    s = facts["saving"]
    B, C = (p.replace("/", "\\") for p in (globals()["B"], globals()["C"]))   # as Windows takes them
    assert s["said"] == ["请选择一个已有的文件夹。"] * 2 + ["", "配置「Work one」已经在用这个文件夹。", "", ""]
    assert s["list"]["claude"]["items"] == [{"id": "1", "name": "Work one", "dir": B}, {"id": "2", "name": "codex-c", "dir": C}]
    assert s["list"]["codex"]["items"] == [{"id": "1", "name": "codex-c", "dir": C}] and s["list"]["claude"]["own"] == s["own"]
    assert s["chosen"] == C and s["renamed"] == [{"id": "2", "name": "Renamed", "dir": C}, C] and s["none"] == "" and s["removed"] == s["later"] == "", "one added later is not chosen by itself"
    assert s["broken"] == [] and s["odd"] == [{"id": "2", "name": "b", "dir": B.replace("\\", "/")}], "only the three fields are taken"
    B = B.replace("\\", "/")
    assert f'$env:CLAUDE_CONFIG_DIR="{B}"; claude' in s["login"][0] and "Claude Code" in s["login"][0]
    assert "CODEX_HOME" not in s["login"][1] and 'CLAUDE_CONFIG_DIR="D:/$&"; claude' in s["login"][2]
    assert s["mac"] == f'run CLAUDE_CONFIG_DIR="{B}" claude'


def test_a_folder_and_a_program_as_they_are_typed(facts):
    m = facts["saving"]["more"]
    assert m["words"] == ["配置「Work one」已经在用这个文件夹。"] * 4
    assert m["typed"] == ["D:\\", "D:\\a b", "\\\\srv\\share\\x", m["home"] + "/x"]
    assert m["moved"] == ["D:\\moved", "haiku"], "the model chosen goes along"
    assert m["spelled"] == ["d:\\work\\\\b\\", "New name", "haiku"]
    assert m["late"] == "" and m["after"] == 1, "cancelled while the folder was looked at"
    assert m["program"] == "D:/bin/claude.exe"


def test_manage_opens_the_settings_and_leaves_the_choice(facts):
    assert facts["manage"] == {"opened": 1, "value": "1", "chosen": B}


def test_an_earlier_codex_home_folder_goes_on_as_a_configuration(facts):
    a = facts["adopted"]
    assert a["home"] == C and a["open"] == ["thread/resume", "T7"] and a["servers"] == ["mine"] and a["prefs"] == ["", "", "1"]


PAGE = r"""
const vm = require('node:vm');
const fs = require('node:fs');
class El {
  constructor(tag) { this.localName = tag; this.attrs = {}; this.children = []; this.listeners = {}; this.hidden = false; this.value = ''; this.checked = false; }
  set textContent(v) { this.children = []; this.own = String(v); }
  get textContent() { return this.children.length ? this.children.map(c => c.textContent).join('') : this.own || ''; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  append(...n) { this.children.push(...n); }
  replaceChildren(...n) { this.children = n; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  async fire(t, e = {}) { for (const f of this.listeners[t] || []) await f(Object.assign({ preventDefault() {}, stopPropagation() { e.stopped = true; } }, e)); await new Promise(r => setTimeout(r, 2)); }
  focus() { document.active = this; }
}
const boxes = { 'scholium-configs-claude': new El('vbox'), 'scholium-configs-codex': new El('vbox') };
const box = new El('vbox');
box.append(...Object.values(boxes));
let listener = null, picked = null;
const l10n = new Map();
const document = { active: null, getElementById: id => boxes[id] || null, createXULElement: t => new El(t), createElementNS: (ns, t) => new El(t),
                   l10n: { setAttributes: (el, id) => l10n.set(el, id), formatValue: async id => id }, addEventListener: (t, f) => { listener = f; } };
class FilePicker { init(w, title, mode) { this.mode = mode; } appendFilters() {} async show() { this.file = picked; return picked ? 0 : 1; } }
Object.assign(FilePicker.prototype, { filterAll: 1, modeOpen: 0, modeGetFolder: 2, returnOK: 0 });
const state = { claude: { label: 'Claude Code', own: 'O', chosen: '', items: [{ id: '1', name: 'Work', dir: 'W' }] }, codex: { label: 'Codex', own: 'X', chosen: '', items: [] } };
const calls = [];
const Scholium = { configs: () => JSON.parse(JSON.stringify(state)), found: async () => null, setupCheck: async () => {}, copy: async () => {},
  chooseConfig: (a, id) => { calls.push(['choose', a, id]); state[a].chosen = id; },
  removeConfig: (a, id) => { calls.push(['remove', a, id]); state[a].items = state[a].items.filter(c => c.id !== id); },
  saveConfig: async (a, c) => { calls.push(['save', a, c]); if (!c.dir) return 'no folder'; if (c.id) Object.assign(state[a].items.find(i => i.id === c.id), c); else state[a].items.push(Object.assign({}, c, { id: '9' })); return ''; } };
const win = { listeners: {}, addEventListener(t, f) { this.listeners[t] = f; } };
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), { window: win, document, Zotero: { Scholium, Prefs: { set() {} } }, setTimeout, clearTimeout, ChromeUtils: { importESModule: () => ({ FilePicker }) } });
listener({ target: { classList: { contains: c => c === 'scholium-settings' } } });
const all = n => [n, ...n.children.flatMap(all)];
const find = id => all(box).filter(n => l10n.get(n) === id);
const input = id => all(box).find(n => n.id === id);
const rows = () => all(box).filter(n => n.attrs.type === 'radio').map(n => [n.id, n.checked]);
(async () => {
  const out = { first: rows(), heads: all(box).filter(n => n.attrs.class === 'scholium-set-title').map(n => n.textContent), adds: find('scholium-config-add').length };
  const radio = all(box).find(n => n.id === 'scholium-config-claude-1'); radio.checked = true; await radio.fire('change');
  // add: refused without a folder, which the picker then gives; Enter saves
  await find('scholium-config-add')[1].fire('command');
  out.formFocus = document.active === input('scholium-config-name-input');
  input('scholium-config-name-input').value = 'Team';
  await find('scholium-config-save')[0].fire('command');
  const wrong = all(box).find(n => n.attrs.role === 'alert');
  out.refused = [wrong.textContent, wrong.hidden];
  picked = 'T'; await find('scholium-settings-browse')[0].fire('command');
  const formBox = () => all(box).find(n => n.attrs.class === 'scholium-set-form');
  out.addOff = find('scholium-config-add').map(b => !!b.disabled);
  const form = formBox();
  await form.fire('keydown', { key: 'Enter', target: input('scholium-config-name-input') });
  out.added = rows(); out.addFocus = document.active === find('scholium-config-add')[1];
  // edit, given up with Escape, which stays in the form
  await find('scholium-config-edit')[0].fire('command');
  out.editing = [input('scholium-config-name-input').value, input('scholium-settings-config-folder-input').value];
  const esc = { key: 'Escape', target: input('scholium-config-name-input') };
  win.listeners.focus();   // the window's focus coming back leaves a form alone
  out.formStays = !!input('scholium-config-name-input');
  await formBox().fire('keydown', esc);
  out.escaped = [!input('scholium-config-name-input'), calls.filter(c => c[0] === 'save').length];
  state.codex.chosen = '9'; win.listeners.focus(); out.refreshed = rows();
  // what is typed in a form stays when another configuration is chosen or removed
  state.claude.items.push({ id: '3', name: 'Third', dir: 'Z' }); win.listeners.focus();
  await find('scholium-config-add')[1].fire('command');
  input('scholium-config-name-input').value = 'New one'; input('scholium-settings-config-folder-input').value = 'N';
  await find('scholium-config-remove').find(b => b.id === 'scholium-config-remove-claude-3').fire('command');
  out.typed = [input('scholium-config-name-input').value, input('scholium-settings-config-folder-input').value];
  // Cancel while the folder is looked at: nothing is saved, and a form opened meanwhile stays
  const save = Scholium.saveConfig; let look = null, asked = null;
  Scholium.saveConfig = async (a, c) => { await new Promise(r => { look = r; }); asked = c.wanted(); return ''; };
  const saving = find('scholium-config-save')[0].fire('command');
  await find('scholium-config-cancel')[0].fire('command');
  await find('scholium-config-edit')[0].fire('command');
  look(); await saving; await new Promise(r => setTimeout(r, 5));
  out.cancelled = [asked, !!input('scholium-config-name-input')];
  Scholium.saveConfig = save; await find('scholium-config-cancel')[0].fire('command');
  // a form left for another one has its words again when it is opened again, not once it was cancelled
  await find('scholium-config-add')[1].fire('command'); input('scholium-config-name-input').value = 'Draft';
  await find('scholium-config-edit')[0].fire('command'); const other = input('scholium-config-name-input').value;
  await find('scholium-config-add')[1].fire('command'); out.draft = [other, input('scholium-config-name-input').value];
  await find('scholium-config-cancel')[0].fire('command'); await find('scholium-config-add')[1].fire('command'); out.draft.push(input('scholium-config-name-input').value);
  await find('scholium-config-cancel')[0].fire('command');
  calls.splice(calls.findIndex(c => c[0] === 'remove'), 1);
  // the words of a configuration that was removed do not come back with a later one of its id
  state.claude.items.push({ id: '7', name: 'Old', dir: 'OLD' }); win.listeners.focus();
  const button = id => all(box).find(n => n.id === id);
  await button('scholium-config-edit-claude-7').fire('command'); input('scholium-config-name-input').value = 'Old changed';
  await button('scholium-config-edit-claude-1').fire('command'); await find('scholium-config-cancel')[0].fire('command');
  await button('scholium-config-remove-claude-7').fire('command'); calls.splice(calls.findIndex(c => c[0] === 'remove'), 1);
  state.claude.items.push({ id: '7', name: 'New', dir: 'NEW' }); win.listeners.focus();
  await button('scholium-config-edit-claude-7').fire('command'); out.anew = [input('scholium-config-name-input').value, input('scholium-settings-config-folder-input').value];
  await find('scholium-config-cancel')[0].fire('command'); state.claude.items.pop(); win.listeners.focus();
  await find('scholium-config-remove')[0].fire('command');
  out.calls = calls; out.last = rows();
  process.stdout.write(JSON.stringify(out));
})();
"""


def test_the_settings_page_adds_edits_chooses_and_removes():
    done = subprocess.run([NODE, "-e", PAGE, str(PLUGIN / "settings.js")], capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    p = json.loads(done.stdout)
    assert p["first"] == [["scholium-config-claude-own", True], ["scholium-config-claude-1", False], ["scholium-config-codex-own", True]]
    assert p["heads"] == ["Claude Code", "Codex"] and p["adds"] == 2 and p["formFocus"] is True
    assert p["refused"] == ["no folder", False] and p["addOff"] == [False, True]
    assert p["added"][-1] == ["scholium-config-codex-9", False] and p["addFocus"] is True
    assert p["editing"] == ["Work", "W"] and p["formStays"] is True and p["escaped"] == [True, 2]
    assert ["scholium-config-codex-9", True] in p["refreshed"]
    assert p["typed"] == ["New one", "N"] and p["cancelled"] == [False, True]
    assert p["anew"] == ["New", "NEW"]
    assert p["draft"] == ["Work", "Draft", ""]
    assert p["calls"] == [["choose", "claude", "1"], ["save", "codex", {"id": None, "name": "Team", "dir": ""}],
                          ["save", "codex", {"id": None, "name": "Team", "dir": "T"}], ["remove", "claude", "1"]]
    assert [r[0] for r in p["last"]] == ["scholium-config-claude-own", "scholium-config-codex-own", "scholium-config-codex-9"]


def test_no_key_is_asked_for_or_kept():
    source = (PLUGIN / "modules" / "configs.js").read_text(encoding="utf8") + (PLUGIN / "settings.js").read_text(encoding="utf8")
    for word in ("API_KEY", "AUTH_TOKEN", "oauth", "credentials", "logins", 'type", "password"'):
        assert word not in source, word
