"""The skill a run uses: the plugin's own copy when none is installed in the agent or the installed one is incomplete; an
installed one's words, which the user may have changed, with the plugin's script where that is of a later version."""
import pytest

from plugin_harness import NODE, PLUGIN, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const USER = '/home/u/.claude/skills/zotero-scholium', CX = '/home/u/.codex/skills/zotero-scholium', OWN = '/profile/scholium/skill/zotero-scholium';
const noSkill = ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['other'] });
const end = [said('完成。'), ev({ type: 'result', subtype: 'success', is_error: false, result: '完成。', session_id: 'S1', num_turns: 3 })];
const applies = [tool('Bash', { command: 'uv run scholium.py --config "/o/config-1.json" --apply' }, 'z'), answer('{"applied": true}', false, 'z')];
const words = (who, rel, v) => (rel === 'scripts/scholium.py' ? `# ${who}\n__version__ = "${v}"\n` : rel === 'SKILL.md' ? `---\nname: x\n---\n# ${who} words\n` : `${who} ${rel}`);
const make = ({ installed = null, omit = [], agent = 'claude', carried = true, scripts = [[noSkill, ...applies, ...end], [noSkill, ...applies, ...end]], extract = ['x', 0], locale = 'zh-CN' } = {}) => {
  const h = harness(Object.assign({ locale, env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe'], scriptRuns: { extract } },
                                  agent === 'codex' ? { prefs: { 'extensions.scholium.agent': 'codex' }, codex: { skillAt: installed ? 'workdir' : 'none' } } : { scripts }));
  const dir = agent === 'codex' ? CX : USER;
  if (installed) for (const rel of h.runner.SKILL_FILES) if (!omit.includes(rel)) h.log.writes[dir + '/' + rel] = words('installed', rel, installed);
  h.log.fetched = 0;
  if (carried) h.zotero.HTTP = { request: async (m, url) => { h.log.fetched++; const rel = url.split('/zotero-scholium/')[1]; return { response: new TextEncoder().encode(words('own', rel, '0.3.0')).buffer }; } };
  h.runner.start('x');
  return h;
};
const script = h => (h.log.scriptCalls[0] || { arguments: [] }).arguments.find(a => /scholium\.py$/.test(a)) || null;
const annotate = async h => { const p = await h.pane(h.item1); await settle(40); p.pane().tabAnnotate.click(); await settle(10); h.runner.annotateFromPane(p.pane(), { extra: '' }); await settle(900); return p; };
const whose = s => (String(s).match(/own words|installed words/) || [null])[0];
const line = s => String(s || '').split('\n').filter(l => /scholium\.py 用这一份|技能的说明是/.test(l)).map(l => l.replace(/^- /, ''));
(async () => {
  const facts = {};
  for (const [name, o] of [['none', {}], ['older', { installed: '0.2.3' }], ['newer', { installed: '0.4.0' }], ['same', { installed: '0.3.0' }], ['incomplete', { installed: '0.4.0', omit: ['references/style-zh.md'] }]]) {
    const h = make(o);
    const p = await annotate(h);
    facts[name] = { script: script(h), words: whose(h.log.stdin[0]), lines: line(h.log.stdin[0]), agent: h.log.calls.length, killed: h.log.kills, flat: p.view('annotate').flat.map(e => e[1]).join(' | ').slice(-200) };
    if (name === 'none') {
      facts.files = Object.keys(h.log.writes).filter(f => f.startsWith(OWN)).map(f => f.slice(OWN.length + 1)).sort();
      facts.named = h.runner.SKILL_FILES.slice().sort();
      const before = h.log.fetched;
      await h.runner.ownSkill();
      facts.fetchedOnce = h.log.fetched === before && before === h.runner.SKILL_FILES.length;
    }
    h.runner.stop();
  }
  // without the paper's text the prompt names the description too; of an installed one that Claude Code does not list as well
  for (const [name, o] of [['noText', {}], ['unlisted', { installed: '0.4.0' }]]) {
    const h = make(Object.assign({ extract: ['', 1] }, o));
    await annotate(h);
    facts[name] = { lines: line(h.log.stdin[0]), killed: h.log.kills };
    h.runner.stop();
  }
  // each message of a conversation names them, as they are by then
  {
    const h = make({ installed: '0.3.0' });
    const p = await h.pane(h.item1); await settle(40);
    p.pane().input.type('这篇讲什么？'); p.pane().send.click(); await settle(900);
    for (const f of Object.keys(h.log.writes)) if (f.startsWith(USER)) delete h.log.writes[f];
    p.pane().input.type('给第一句加高亮'); p.pane().send.click(); await settle(900);
    facts.follow = h.log.stdin.map(line);
    h.runner.stop();
  }
  // Codex: an incomplete copy in its folder, a complete one in ~/.agents/skills
  {
    const h = make({ agent: 'codex', installed: '0.4.0', omit: ['references/style-zh.md'] });
    for (const rel of h.runner.SKILL_FILES) h.log.writes['/home/u/.agents/skills/zotero-scholium/' + rel] = words('installed', rel, '0.4.0');
    facts.complete = (await h.runner.skillFor('codex')).dir;
    h.runner.stop();
  }
  // a file of the own copy that cannot be replaced: the complete one of before
  {
    const h = make({});
    await h.runner.ownSkill();
    h.runner.ownSkillReady = null;
    h.log.writes[OWN + '/SKILL.md'] = 'earlier';
    const io = h.runner.writeOwnSkill;
    h.runner.writeOwnSkill = async () => { throw Error('in use'); };
    facts.locked = [await h.runner.ownSkill(), h.runner.ownSkillReady];
    delete h.log.writes[OWN + '/SKILL.md'];
    facts.lockedPart = await h.runner.ownSkill();
    h.runner.writeOwnSkill = io;
    h.runner.stop();
  }
  // paths as a command takes them
  {
    const h = make({});
    facts.quoted = ["/a/b-c_d.e", "C:\\Users\\李\\z", "/Application Support/z", "C:\\Users\\O'Brien\\z", '/a&b/z'].map(dir => h.runner.skillLines({ material: {}, skill: { dir, script: dir } })[0].includes(`"${dir}"`));
    h.runner.stop();
  }
  {
    const h = make({ agent: 'codex' });
    const p = await h.pane(h.item1); await settle(40);
    p.pane().input.type('这篇讲什么？'); p.pane().send.click(); await settle(900);
    const turn = h.log.codexProcs.flatMap(x => x.sent).find(m => m.method === 'turn/start');
    facts.codex = { items: turn && turn.params.input.map(i => i.type), lines: turn && line(turn.params.input[0].text), script: script(h) };
    h.runner.stop();
  }
  // a package that carries none: as before
  {
    const h = make({ carried: false });
    const p = await annotate(h);
    facts.nothing = { own: await h.runner.ownSkill(), flat: p.view('annotate').flat.map(e => e[1]).join(' | ').includes(h.runner.text('noSkill', 'claude')), lines: line(h.log.stdin[0]) };
    h.runner.stop();
  }
  // the setup check
  for (const [name, o] of [['checkNone', {}], ['checkOlder', { installed: '0.2.3' }], ['checkSame', { installed: '0.3.0' }], ['checkPart', { installed: '0.1.8', omit: ['references/batch.md'] }]]) {
    const h = make(o), lines = [];
    await h.runner.checkSkill((id, state, text, action) => lines.push([id, state, text, action ? action.kind : null]), 'claude', o.installed ? USER : null);
    facts[name] = lines;
    h.runner.stop();
  }
  const h = harness();
  facts.higher = [['0.2.10', '0.2.9'], ['0.2.4', '0.2.4'], ['0.2', '0.2.1'], ['1.0', '0.9.9'], ['', '0.1'], ['0.1', '']].map(([a, b]) => h.runner.higher(a, b));
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""
USER, OWN = "/home/u/.claude/skills/zotero-scholium", "/profile/scholium/skill/zotero-scholium"
OWN_LINE = f"scholium.py 用这一份：{OWN}/scripts/scholium.py（技能说明里写的位置以它为准）。"


def both(words, script):
    return f"zotero-scholium 技能的说明是 {words}/SKILL.md，scholium.py 是 {script}/scripts/scholium.py：用到时以这两个位置为准，不要去别处找。"


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_a_run_needs_no_installed_skill(facts):
    n = facts["none"]
    assert n["script"] == OWN + "/scripts/scholium.py" and n["words"] == "own words" and n["lines"] == [OWN_LINE]
    assert n["agent"] == 1 and n["killed"] == 0 and "完成。" in n["flat"], "Claude Code lists no such skill, and the run goes on"
    assert facts["files"] == facts["named"] and facts["fetchedOnce"] is True


def test_an_installed_one_gives_the_words_and_the_later_script_runs(facts):
    assert facts["older"]["words"] == "installed words" and facts["older"]["script"] == OWN + "/scripts/scholium.py" and facts["older"]["lines"] == [OWN_LINE]
    for name in ("newer", "same"):
        assert facts[name]["script"] == USER + "/scripts/scholium.py" and facts[name]["words"] == "installed words" and facts[name]["lines"] == [OWN_LINE.replace(OWN, USER)], name
    assert facts["incomplete"]["script"] == OWN + "/scripts/scholium.py" and facts["incomplete"]["words"] == "own words"


def test_without_the_text_the_prompt_says_where_the_description_is(facts):
    assert facts["noText"] == {"lines": [both(OWN, OWN)], "killed": 0}
    assert facts["unlisted"] == {"lines": [both(USER, USER)], "killed": 0}


def test_each_message_names_them_as_they_are_by_then(facts):
    assert facts["follow"] == [[both(USER, USER)], [both(OWN, OWN)]], "the installed one was removed in between"


def test_a_complete_copy_goes_before_one_that_lacks_files(facts):
    assert facts["complete"] == "/home/u/.agents/skills/zotero-scholium"


def test_a_copy_that_cannot_be_written_anew_is_used_as_it_is(facts):
    assert facts["locked"] == [OWN, None] and facts["lockedPart"] is None


def test_paths_are_quoted_where_a_command_needs_it(facts):
    assert facts["quoted"] == [False, False, True, True, True]


def test_codex_runs_without_it_too(facts):
    c = facts["codex"]
    assert c["items"] == ["text"] and c["script"] == OWN + "/scripts/scholium.py" and c["lines"] == [both(OWN, OWN)]


def test_a_package_without_the_skill_asks_for_it_as_before(facts):
    assert facts["nothing"] == {"own": None, "flat": True, "lines": []}


def test_the_setup_check(facts):
    assert facts["checkNone"] == [["claudeSkill", "ok", "没有装在 Claude Code 里，不影响使用：Scholium 自带一份。只有要在 Zotero 之外使用时才需要安装。", "skill"]]
    assert facts["checkOlder"] == [["claudeSkill", "ok", f"已找到：{USER}（版本 0.2.3）。Scholium 使用自带的 0.3.0 版脚本。", None]]
    assert facts["checkSame"] == [["claudeSkill", "ok", f"已找到：{USER}", None]]
    assert facts["checkPart"] == [["claudeSkill", "ok", "Claude Code 里的技能用不了（不完整、已停用或列不出来），不影响使用：Scholium 使用自带的一份。", None]]
    assert facts["higher"] == [True, False, False, True, False, True]
    for path in (PLUGIN / "content" / "i18n").glob("*.js"):
        text = path.read_text(encoding="utf-8")
        assert "checkSkillOwn: a =>" in text and "checkSkillOlder: (dir, v, own) =>" in text and "checkSkillUnused: a =>" in text, path.name
