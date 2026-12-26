"""An annotation in parts: of a long paper the agent writes the highlights as several files, and the plugin puts each into the
PDF while the agent writes the next. One showing at a time, always of all parts so far; none after the agent's own --apply
began, after one failed, or for a short paper or one that has annotations of the tool; ■ ends it and says what stays."""
import json

import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const SKILL = '/home/u/.claude/skills/zotero-scholium', CX = '/home/u/.codex/skills/zotero-scholium', OUT = '/data/scholium/papers/ATT1';
const init = ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['zotero-scholium'] });
const end = [said('完成。'), ev({ type: 'result', subtype: 'success', is_error: false, result: '完成。', session_id: 'S1', num_turns: 3 })];
const LONG = 'Index (line numbers of this file)\nmain text: lines 3-300\n' + ('12 ' + 'The model reads the sequence at once and keeps it. '.repeat(2) + '\n').repeat(298);
const part = (...ids) => JSON.stringify({ highlights: ids.map(id => ({ id, comment: '译' + id })), summaries: [{ id: ids[0], text: '批' + ids[0] }] });
const write = (n, text, id) => tool('Write', { file_path: `C:\\out\\config-X-${n}.json`, content: text }, id);
const ok = n => [JSON.stringify({ highlights: n, margin_texts: 1, applied: true }), 0];
const start = async (scripts, { runs = {}, text = LONG, agent = 'claude', extra = {} } = {}) => {
  const dir = agent === 'codex' ? CX : SKILL;
  const h = harness(Object.assign({ env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', dir + '/SKILL.md', dir + '/scripts/scholium.py'],
    scriptRuns: Object.assign({ extract: ['x', 0], text }, runs) },
    agent === 'codex' ? { prefs: { 'extensions.scholium.agent': 'codex' }, codex: { skillAt: 'workdir', scripts: [scripts] } } : { scripts: [scripts] }, extra));
  h.log.writes[dir + '/SKILL.md'] = '# The skill\n';
  h.log.writes[dir + '/scripts/scholium.py'] = extra.oldSkill ? '# an earlier version\n' : 'preview_of\n';
  h.runner.configStem = () => 'config-X';
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(40);
  p.pane().tabAnnotate.click(); await settle(10);
  h.runner.annotateFromPane(p.pane(), { extra: '' }); await settle(600);
  return { h, p };
};
const shows = h => h.log.scriptCalls.filter(c => c.arguments.includes('--config') && c.arguments.includes('--apply'));
const live = p => { const all = n => [n].concat((n.children || []).flatMap(all)); const n = all(p.pane().annot.list).find(x => x.className === 'scholium-working'); return n ? n.textContent : null; };
const failed = h => Object.entries(h.log.writes).filter(([f]) => /conversations.*\.jsonl$/.test(f)).flatMap(([, s]) => String(s).split('\n')).filter(l => l.includes('"prefailed"')).map(l => JSON.parse(l)).map(m => [m.step, m.said]);
(async () => {
  const facts = {};
  const PREVIEW = OUT + '/preview-config-X.json';
  // two parts, then the agent's own --apply, then a part that comes too late
  {
    const { h, p } = await start([init, write(1, part(1, 2), 'w1'), 'HOLD', write(2, part(7), 'w2'), 'HOLD',
                                  tool('Bash', { command: 'uv run scholium.py --config "C:/out/config-X.json" --apply' }, 'a1'), write(3, part(9), 'w3'), 'HOLD', ...end],
                                 { runs: { '--config': ok(2) } });
    const one = shows(h)[0], first = JSON.parse(h.log.writes[PREVIEW] || 'null');
    facts.first = { args: one && one.arguments, run: one && one.environment.SCHOLIUM_PLUGIN_RUN, held: one && one.environment.SCHOLIUM_HELD_BACK, workdir: one && one.workdir, config: first, live: live(p) };
    h.log.release(); await settle(300);
    facts.second = { shows: shows(h).length, config: JSON.parse(h.log.writes[PREVIEW]) };
    h.log.release(); await settle(300);
    facts.late = { shows: shows(h).length };
    facts.prompt = h.log.stdin[0];
    h.log.release(); await settle(500);
    facts.ended = { job: !!h.runner.job, failed: failed(h) };
    h.runner.stop();
  }
  // a part written while another is being shown: the next showing has all of them
  {
    const { h } = await start([init, write(1, part(1), 'w1'), write(2, part(2), 'w2'), write(3, part(3), 'w3'), 'HOLD', ...end], { runs: { '--config': 'HOLD' } });
    const during = shows(h).length, proc = h.runner.runs.size ? [...h.runner.runs.values()][0].partsProc : null;
    proc.out = [ok(1)[0]]; proc.exit = 0; if (proc.gate) proc.gate(); await settle(200);
    facts.gathered = { during, after: shows(h).length, config: JSON.parse(h.log.writes[PREVIEW]).highlights.map(x => x.id) };
    h.runner.cancel(); await settle(300);
    h.runner.stop();
  }
  // one that fails is the last, and the run goes on
  {
    const { h, p } = await start([init, write(1, part(1), 'w1'), 'HOLD', write(2, part(2), 'w2'), 'HOLD', ...end], { runs: { '--config': [JSON.stringify({ applied: false, apply_error: 'no answer' }), 1] } });
    h.log.release(); await settle(300);
    facts.fails = { shows: shows(h).length, live: live(p), failed: failed(h) };
    h.log.release(); await settle(400);
    facts.fails.job = !!h.runner.job;
    h.runner.stop();
  }
  // ■: the showing under way is killed; what is shown stays, and the run's end says so
  {
    const { h, p } = await start([init, write(1, part(1, 2), 'w1'), 'WAIT'], { runs: { '--config': ok(2) } });
    h.runner.cancel(); await settle(400);
    facts.stopped = { said: p.view('annotate').flat.map(e => e[1]).join(' | '), job: !!h.runner.job };
    h.runner.stop();
  }
  {
    const { h } = await start([init, write(1, part(1, 2), 'w1'), 'WAIT'], { runs: { '--config': 'HOLD' } });
    h.runner.cancel(); await settle(400);
    facts.killed = { kills: h.log.scriptKills, job: !!h.runner.job, failed: failed(h) };
    h.runner.stop();
  }
  // no parts: a short paper, a paper with the tool's annotations, files that are no parts
  {
    const { h } = await start([init, write(1, part(1), 'w1'), 'HOLD', ...end], { text: 'Index\nmain text: lines 3-9\n' + '12 A short text.\n'.repeat(9), runs: { '--config': ok(1) } });
    facts.short = { shows: shows(h).length, lines: /config-X-1\.json/.test(h.log.stdin[0]) };
    h.runner.stop();
  }
  {
    const { h } = await start([init, tool('Write', { file_path: OUT + '/config-X.json', content: part(1) }, 'w1'), tool('Write', { file_path: OUT + '/config-Y-1.json', content: part(1) }, 'w2'),
                               write(1, '{"highlights": [', 'w3'), write(2, '{"cleanup": true}', 'w4'), 'HOLD', ...end], { runs: { '--config': ok(1) } });
    facts.others = { shows: shows(h).length };
    h.runner.stop();
  }
  // Codex: the file is read once its change is made
  {
    const change = n => coItem('completed', { type: 'fileChange', id: 'f' + n, status: 'completed', changes: [{ path: 'D:\\out\\config-X-' + n + '.json', kind: { type: 'add' }, diff: '' }] });
    const s = await (async () => {
      const r = harness({ env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', CX + '/SKILL.md', CX + '/scripts/scholium.py'], prefs: { 'extensions.scholium.agent': 'codex' },
                          codex: { skillAt: 'workdir', scripts: [[change(1), change(2), 'WAIT']] }, scriptRuns: { extract: ['x', 0], text: LONG, '--config': ok(3) } });
      r.log.writes[CX + '/SKILL.md'] = '# The skill\n'; r.log.writes[CX + '/scripts/scholium.py'] = 'preview_of';
      r.log.writes[OUT + '/config-X-1.json'] = part(4); r.log.writes[OUT + '/config-X-2.json'] = part(5, 6);
      r.runner.configStem = () => 'config-X';
      r.runner.start('x');
      const p = await r.pane(r.item1); await settle(40);
      r.runner.annotateFromPane(p.pane(), { extra: '' }); await settle(900);
      return r;
    })();
    facts.codex = { shows: shows(s).length > 0, config: JSON.parse(s.log.writes[PREVIEW]).highlights.map(x => x.id) };
    s.runner.cancel(); await settle(200);
    s.runner.stop();
  }
  // an agent that ends before it wrote its configuration is told to go on, once; a write of paper.json is none
  const finish = tool('Bash', { command: 'uv run scholium.py --config "C:/out/config-X.json" --apply' }, 'z1');
  const wrong = tool('Bash', { command: 'uv run scholium.py --config "C:/out/paper.json" --apply' }, 'y1');
  const goes = async (first, then, { extra = '', runs = { '--config': ok(2) } } = {}) => {
    const h = harness({ env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', SKILL + '/SKILL.md', SKILL + '/scripts/scholium.py'], scriptRuns: Object.assign({ extract: ['x', 0], text: LONG }, runs), scripts: [first, then] });
    h.log.writes[SKILL + '/SKILL.md'] = '# The skill\n'; h.log.writes[SKILL + '/scripts/scholium.py'] = 'preview_of\n';
    h.runner.configStem = () => 'config-X';
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40);
    p.pane().tabAnnotate.click(); await settle(10);
    h.runner.annotateFromPane(p.pane(), { extra }); await settle(1200);
    const args = h.log.calls.map(c => c.opts.arguments);
    const out = { runs: args.length, resumed: args.slice(1).map(a => a[a.indexOf('--resume') + 1]), second: h.log.stdin[1] || null, said: p.view('annotate').flat.map(e => e[1]), job: !!h.runner.job, left: h.runner.queue.length };
    h.runner.stop();
    return out;
  };
  facts.goesOn = await goes([init, write(1, part(1), 'w1'), wrong, answer('{"applied": true}', false, 'y1'), ...end], [init, finish, answer('{"applied": true}', false, 'z1'), ...end]);
  facts.once = await goes([init, ...end], [init, ...end]);
  facts.wrote = await goes([init, finish, answer('{"applied": true}', false, 'z1'), ...end], [init, ...end]);
  facts.wish = await goes([init, ...end], [init, ...end], { extra: '这篇讲什么？' });
  {
    const { h, p } = await start(['WAIT'], { agent: 'codex' });
    const pane = p.pane();
    pane.input.type('只回答问题，不用批注'); h.runner.sendFromPane(pane, true); await settle(150);
    const proc = h.log.codexProcs.find(o => o.sent.some(m => m.method === 'turn/start'));
    proc.emit([coItem('completed', { type: 'agentMessage', id: 'm1', text: '这是回答。' }), turnDone({ id: 'U1', status: 'completed' })]);
    await settle(1200);
    facts.steered = { turns: h.log.codexTurns, steers: h.log.steers.length };
    h.runner.stop();
  }
  // an agent that ends before its own write again and again, with parts in the PDF: no finished annotation, but a failed one
  const logged = h => Object.entries(h.log.writes).filter(([f]) => /conversations.*\.jsonl$/.test(f)).flatMap(([, s]) => String(s).split('\n')).filter(l => l.includes('"scholium"')).map(l => JSON.parse(l))
    .filter(m => !['run', 'prompt', 'time'].includes(m.subtype)).map(m => [m.subtype, m.outcome || m.reason || m.count || null].filter(x => x !== null));
  const open = async (scripts, runs = { '--config': ok(2) }) => {
    const h = harness({ env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', SKILL + '/SKILL.md', SKILL + '/scripts/scholium.py'], scriptRuns: Object.assign({ extract: ['x', 0], text: LONG }, runs), scripts });
    h.log.writes[SKILL + '/SKILL.md'] = '# The skill\n'; h.log.writes[SKILL + '/scripts/scholium.py'] = 'preview_of\n';
    h.runner.configStem = () => 'config-X';
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40);
    p.pane().tabAnnotate.click(); await settle(10);
    h.runner.annotateFromPane(p.pane(), { extra: '' }); await settle(700);
    return { h, p };
  };
  {
    const { h } = await open([[init, write(1, part(1, 2), 'w1'), ...end], [init, ...end], [init, ...end]]);
    await settle(700);
    facts.twice = { runs: h.log.calls.length, log: logged(h) };
    h.runner.stop();
  }
  // a pause for a limit: the parts go on being shown, those of before it included, and the run is told to go on as well
  {
    const limit = [ev({ type: 'rate_limit_event', rate_limit_info: { status: 'rejected', resetsAt: 0 } }), ev({ type: 'result', subtype: 'success', is_error: true, result: "You've hit your limit", session_id: 'S1', num_turns: 2 })];
    const { h } = await open([[init, write(1, part(1, 2), 'w1'), 'HOLD', ...limit], [init, write(2, part(7), 'w2'), 'HOLD', ...end], [init, finish, answer('{"applied": true}', false, 'z1'), ...end]]);
    h.log.writes[OUT + '/config-X-1.json'] = part(1, 2);
    h.log.release(); await settle(500);
    const before = shows(h).length;
    h.runner.resumeQueue(); await settle(700);
    facts.paused = { before, after: shows(h).length, config: JSON.parse(h.log.writes[PREVIEW]).highlights.map(x => x.id) };
    h.log.release(); await settle(1000);
    Object.assign(facts.paused, { runs: h.log.calls.length, log: logged(h) });
    h.runner.stop();
  }
  // ■ while the continuation runs says what stays as well
  {
    const { h } = await open([[init, write(1, part(1, 2), 'w1'), ...end], [init, 'WAIT']]);
    h.runner.cancel(); await settle(400);
    facts.stoppedLater = logged(h);
    h.runner.stop();
  }
  // several commands in one line: the one that applies tells the configuration
  facts.chained = ['uv run scholium.py --config "/o/paper.json" --list && uv run scholium.py --config "/o/config-X.json" --apply', 'python scholium.py --config /o/config-X.json --apply; echo done',
                   'python scholium.py --config "/o/a b/config.json" --apply'].map(c => harness().runner.appliedConfig(c));
  // the agent's output fails to be read: the showing under way does not outlive the run
  {
    const { h } = await open([[init, write(1, part(1), 'w1'), 'WAIT']], { '--config': 'HOLD' });
    const run = [...h.runner.runs.values()][0];
    const showing = run.partsProc, ctx = { job: run.source, running: run, key: run.key, current: { cancelled: false }, showing: Promise.resolve() };
    await h.runner.endParts(ctx, true);
    facts.broken = { killed: showing.killed === true };
    h.runner.cancel(); await settle(300);
    h.runner.stop();
  }
  // what an annotation keeps goes over an update
  {
    const h = harness(); h.runner.start('x');
    const job = Object.assign(await h.runner.resolve(h.item1), { agent: 'claude', kind: 'annotate', conv: 'annotate-claude-1', resume: 'S1', whole: true, partsScript: '/s', shown: 4, unfinished: { parts: true } });
    h.runner.queue.push(job);
    await h.runner.carryOver([]);
    const kept = JSON.parse(h.store.get('extensions.scholium.carryOver') || '{}');
    const j = [].concat(kept.jobs || kept).find(x => x && x.key === 'ATT1') || {};
    facts.carried = { whole: j.whole, partsScript: j.partsScript, shown: j.shown, wroteSet: j.wroteSet, unfinished: j.unfinished };
    h.runner.queue.length = 0;
    h.runner.stop();
  }
  // which annotations are written in parts
  {
    const h = harness(), base = { annotate: true, own: 0, material: { parts: true, text: { text: 'x'.repeat(30000) } }, pre: { script: '/s' }, scriptRun: { command: 'uv' } };
    const is = more => h.runner.inParts(Object.assign({}, base, more));
    facts.which = { whole: is({}), again: is({ own: 3 }), resumed: is({ resume: 'S1' }), short: is({ material: { parts: true, text: { text: 'x'.repeat(20000) } } }), noText: is({ material: { parts: true, text: null } }), oldSkill: is({ material: { text: { text: 'x'.repeat(30000) } } }), question: is({ annotate: false }) };
  }
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""
OUT = "/data/scholium/papers/ATT1"


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_a_part_is_shown_as_soon_as_it_is_written(facts):
    f = facts["first"]
    assert f["args"][1].endswith("/scripts/scholium.py") and f["args"][2:] == ["--config", OUT + "/preview-config-X.json", "--apply", "--allow-missed", "--allow-warnings"]
    assert f["workdir"] == OUT and f["run"] == "1" and not f.get("held"), "what the user has to confirm is not let through"
    c = f["config"]
    assert [h["id"] for h in c["highlights"]] == [1, 2] and c["summaries"] == [{"id": 1, "text": "批1"}] and c["attachment_key"] == "ATT1"
    assert "cleanup" not in c and c["preview_of"] == OUT + "/config-X.json" and c["sentences"] == OUT + "/sentences.json"
    assert "已显示 3 条批注" in f["live"], "2 highlights and a margin note"


def test_each_showing_has_all_parts_so_far(facts):
    s = facts["second"]
    assert s["shows"] == 2 and [h["id"] for h in s["config"]["highlights"]] == [1, 2, 7]
    assert facts["gathered"] == {"during": 1, "after": 2, "config": [1, 2, 3]}, "one at a time, the next with what came meanwhile"


def test_nothing_is_shown_once_the_agent_applies_the_whole_set(facts):
    assert facts["late"]["shows"] == 2 and facts["ended"] == {"job": False, "failed": []}


def test_the_prompt_asks_for_parts_and_the_whole_set_at_the_end(facts):
    p = facts["prompt"]
    assert f"写成 {OUT} 里的一个文件 config-X-1.json、config-X-2.json" in p and '"parts": ["config-X-1.json", "config-X-2.json", …]' in p
    assert "读完直接开始写，写的顺序和分份见下面的规则。" in p and "这一步不能省" in p and "不设 cleanup" in p


def test_a_showing_that_fails_is_the_last_and_the_run_goes_on(facts):
    f = facts["fails"]
    assert f["shows"] == 1 and f["failed"] == [["parts", "no answer"]] and "已显示" not in f["live"] and f["job"] is False


def test_stop_says_what_stays_and_kills_a_showing(facts):
    assert "已显示的 3 条批注留在 PDF 里" in facts["stopped"]["said"] and facts["stopped"]["job"] is False
    assert facts["killed"] == {"kills": 1, "job": False, "failed": []}


def test_what_is_not_written_in_parts(facts):
    assert facts["short"] == {"shows": 0, "lines": False} and facts["others"] == {"shows": 0}
    assert facts["which"] == {"whole": True, "again": False, "resumed": False, "short": False, "noText": False, "oldSkill": False, "question": False}


def test_an_annotation_that_ends_before_it_wrote_goes_on_once(facts):
    g = facts["goesOn"]
    assert g["runs"] == 2 and g["resumed"] == ["S1"] and g["job"] is False and g["left"] == 0
    assert g["second"].startswith("批注还没有完成：还没有对你的配置 config-X.json 成功运行 --apply。") and "用 parts 列出所有份" in g["second"]
    assert any("批注还没写完，自动继续" in s for s in g["said"])
    assert facts["once"]["runs"] == 2, "not again and again"
    assert facts["wrote"]["runs"] == 1 and facts["wish"]["runs"] == 1, "one that wrote, and one whose extra words may be a question"


def test_a_steered_annotation_is_no_longer_an_unqualified_request_to_write(facts):
    assert facts["steered"] == {"turns": 1, "steers": 1}


def test_a_half_written_annotation_is_not_reported_as_finished(facts):
    assert facts["twice"] == {"runs": 2, "log": [["continue", "unfinished"], ["end", "failed"], ["shown", 3]]}


def test_a_pause_goes_on_with_the_parts(facts):
    p = facts["paused"]
    assert p["before"] == 1 and p["after"] == 2 and p["config"] == [1, 2, 7], "with the part of before the pause"
    assert p["runs"] == 3 and p["log"][:2] == [["continue"], ["continue", "unfinished"]] and p["log"][-1][0] == "counts"


def test_stop_in_the_continuation_says_what_stays(facts):
    assert facts["stoppedLater"] == [["continue", "unfinished"], ["end", "cancelled"], ["shown", 3]]


def test_the_configuration_of_the_command_that_applies(facts):
    assert facts["chained"] == ["/o/config-X.json", "/o/config-X.json", "/o/a b/config.json"]


def test_a_showing_does_not_outlive_a_run_that_broke(facts):
    assert facts["broken"] == {"killed": True}


def test_an_update_keeps_what_the_annotation_was(facts):
    assert facts["carried"] == {"whole": True, "partsScript": "/s", "shown": 4, "wroteSet": False, "unfinished": {"parts": True}}


def test_codex_parts_are_read_from_their_files(facts):
    assert facts["codex"] == {"shows": True, "config": [4, 5, 6]}


def test_every_language_has_the_words():
    from plugin_harness import PLUGIN
    for path in sorted((PLUGIN / "content" / "i18n").glob("*.js")):
        text = path.read_text(encoding="utf-8")
        assert "workingShown: (d, n) =>" in text and "shownStay: n =>" in text and "continuedUnfinished:" in text, path.name
