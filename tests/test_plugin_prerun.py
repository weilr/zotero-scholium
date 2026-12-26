"""An annotation's first steps taken by the plugin before the agent starts: the paper's record read from Zotero, and extract
(with a profile also samples) with the command the prompt names, the agent's environment and the paper's output folder, the
skill's script being the one the agent finds. On success the prompt gives their results, and with the skill's own files at
hand everything there is to read; a scanned PDF ends the run before any agent with its card; a failure or a timeout leaves
them to the agent and is in the run's log; ■ stops them; the section's live line says the PDF is being read."""
import json
import re

import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const SKILL = '/home/u/.claude/skills/zotero-scholium';
const SCRIPT_PY = SKILL + '/scripts/scholium.py';
const init = ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['zotero-scholium'] });
const ending = text => [said(text), ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: 'S1', num_turns: 3 })];
const has = (n, cls) => typeof n.className === 'string' && n.className.split(' ').includes(cls);
const find = (n, cls) => has(n, cls) ? n : (n.children || []).map(c => find(c, cls)).find(Boolean) || null;
const base = (extra = {}) => Object.assign({ env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', SKILL + '/SKILL.md', SCRIPT_PY],
                                             scripts: [[init, ...ending('完成。')]] }, extra);
const calls = h => h.log.scriptCalls.map(o => ({ command: o.command, args: o.arguments, workdir: o.workdir,
                                                  port: (o.environment || {}).SCHOLIUM_ZOTERO_PORT || null }));
const annotate = async (h, item = h.item1) => {
  const p = await h.pane(item); await settle(40);
  const pane = p.pane();
  pane.tabAnnotate.click(); await settle(10);
  pane.annotGo.click();
  return { p, pane };
};
// what the run's log keeps of a step the plugin took and that failed
const failures = h => Object.entries(h.log.writes).filter(([p]) => /conversations.*\.jsonl$/.test(p)).flatMap(([, s]) => String(s).split('\n'))
  .filter(l => l.includes('"prefailed"')).map(l => JSON.parse(l)).map(({ step, exit, late, said }) => ({ step, exit, late, said }));
const card = pane => {
  const c = pane.annot.list.children.at(-1) && pane.annot.list.children.at(-1).children.find(n => typeof n.className === 'string' && n.className.startsWith('scholium-card'));
  return c ? c.children[0].textContent : null;
};
// a sentences.txt of 1695 lines whose index puts the main text at lines 8-660, references and an appendix after it
const APPENDIX = 'Index (line numbers of this file)\nmain text: lines 8-660\nreferences: line 661 (p.11)\n' + 'x\n'.repeat(1692);
// a main text more than one Read takes: 1600 lines of 100 characters, then references and an appendix
const LONG = 'Index (line numbers of this file)\nmain text: lines 8-1600\nreferences: line 1601 (p.20)\n' + ('y'.repeat(100) + '\n').repeat(1700);
(async () => {
  const facts = {};
  for (const [name, runs, locale] of [['ok', { extract: ['412 sentences -> s.json\n', 0] }, 'zh-CN'],
                                      ['okEnglish', { extract: ['412 sentences -> s.json\n', 0] }, 'en-US'],
                                      ['appendix', { extract: ['x', 0], text: APPENDIX }, 'zh-CN'],
                                      ['appendixEnglish', { extract: ['x', 0], text: APPENDIX }, 'en-US'],
                                      ['long', { extract: ['x', 0], text: LONG }, 'zh-CN'],
                                      ['extractFails', { extract: ['Traceback\nOSError: no such file\n', 1] }, 'zh-CN'],
                                      ['scanned', { extract: ['{"error": "no text layer"}', 3] }, 'zh-CN']]) {
    const h = harness(base({ locale, scriptRuns: runs }));
    h.runner.start('x');
    const { pane } = await annotate(h); await settle(600);
    facts[name] = { calls: calls(h), agent: h.log.calls.length, prompt: h.log.stdin[0] || null, card: card(pane), job: !!h.runner.job,
                    failed: failures(h),
                    noText: h.runner.text('annotNoneWarn', h.runner.text('noTextLayer')) };
    h.runner.stop();
  }
  // an extract that never ends: after its 180 s the agent does it
  {
    const h = harness(base({ scriptRuns: { extract: 'OPEN' } }));
    h.runner.start('x');
    const { pane } = await annotate(h); await settle(100);
    const head = find(pane.annot.list.children.at(-1), 'scholium-fold-head');
    const during = { agent: h.log.calls.length, timers: h.live(), live: head ? head.textContent : null, reading: h.runner.text('preRun') };
    h.fire(); await settle(600);
    facts.timeout = { during, agent: h.log.calls.length, prompt: h.log.stdin[0] || null, calls: h.log.scriptCalls.length, failed: failures(h) };
    h.runner.stop();
  }
  // the tooltip while extract runs, then once the agent goes on from it
  {
    const h = harness(base({ scriptRuns: { extract: 'HOLD' },
                             scripts: [[init, tool('Read', { file_path: '/data/scholium/papers/ATT1/sentences.txt' }, 'r1'), answer('x', false, 'r1'), 'WAIT']] }));
    h.runner.start('x');
    const { p } = await annotate(h); await settle(100);
    const steps = [p.view().stateTitle];
    const extractProc = h.runner.current.proc;
    extractProc.out = ['412 sentences\n']; extractProc.exit = 0; if (extractProc.gate) extractProc.gate();
    h.log.writes['/data/scholium/papers/ATT1/sentences.txt'] = 'a\nb\n';
    await settle(300);
    steps.push(p.view().stateTitle);
    facts.steps = { steps, agent: h.log.calls.length, reading: h.runner.text('preRun') };
    h.runner.cancel(); await settle(200);
    h.runner.stop();
  }
  // ■ while extract runs: it is killed and no agent starts
  {
    const h = harness(base({ scriptRuns: { extract: 'HOLD' } }));
    h.runner.start('x');
    await annotate(h); await settle(100);
    const stopped = h.runner.cancel(); await settle(300);
    facts.stopped = { stopped, kills: h.log.scriptKills, agent: h.log.calls.length, job: !!h.runner.job, calls: h.log.scriptCalls.length };
    h.runner.stop();
  }
  // A child's open stdout, or a rejected read when the extractor is killed, must never start the agent.
  for (const how of ['held', 'rejected']) {
    const h = harness(base({ scriptRuns: { extract: 'OPEN' } }));
    const sub = h.runner.subprocess(), call = sub.call;
    sub.call = async opts => {
      const proc = await call(opts);
      if (opts.arguments.includes('extract')) {
        let abort;
        Object.defineProperty(proc, 'stdout', { value: {
          readString: () => new Promise((_, reject) => { abort = () => reject(Error('closed')); }),
          close: async force => { if (force) abort(); },
        } });
        if (how === 'rejected') proc.kill = () => abort();
      }
      return proc;
    };
    h.runner.start('x');
    await annotate(h); await settle(200);
    const stopped = h.runner.cancel(); await settle(400);
    facts[how] = { stopped, agent: h.log.calls.length, job: !!h.runner.job, failures: failures(h) };
    h.runner.stop();
  }
  // a paper in a group library: samples names the group
  {
    const h = harness(base({ groups: { 2: { groupID: 777 } }, scriptRuns: { samples: ['[]', 0], extract: ['x', 0] } }));
    h.log.writes[PROFILE_PATH] = '# Profile\n';
    h.runner.start('x');
    const g = h.groupPaper(2);
    await annotate(h, g.item); await settle(600);
    facts.group = { calls: calls(h), agent: h.log.calls.length };
    h.runner.stop();
  }
  // a question runs only extract (test_plugin_prerun_question.py), and an annotation without the skill's script nothing
  {
    const h = harness(base({ scriptRuns: { extract: ['x', 0] }, scripts: [[init, ...ending('答。')]] }));
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40);
    p.pane().input.type('这篇讲什么？'); p.pane().send.click(); await settle(400);
    facts.question = { calls: h.log.scriptCalls.length, agent: h.log.calls.length };
    h.runner.stop();
  }
  {
    const h = harness(base({ present: ['/w/bin/uv.exe'], scriptRuns: { extract: ['x', 0] } }));
    h.runner.start('x');
    await annotate(h); await settle(600);
    facts.noSkill = { calls: h.log.scriptCalls.length, agent: h.log.calls.length };
    h.runner.stop();
  }
  // ■ while the extract's process is being created: it is killed once it is there, and the run ends at once
  {
    const h = harness(base({ scriptRuns: { extract: 'HOLD' } }));
    h.runner.start('x');
    const S = h.runner.subprocess(), call = S.call;
    let release = null;
    S.call = async opts => {
      if (opts.arguments.some(a => /scholium\.py$/.test(String(a))) && !release) await new Promise(r => { release = r; });
      return call(opts);
    };
    await annotate(h); await settle(100);
    const pending = !!release && h.log.scriptCalls.length === 0;
    const stopped = h.runner.cancel();
    release(); await settle(400);
    facts.stopWhileCreated = { pending, stopped, kills: h.log.scriptKills, job: !!h.runner.job, agent: h.log.calls.length, timers: h.live() };
    h.runner.stop();
  }
  // a PDF that cannot be opened: no agent either, and what to do about it on the card and in the notice
  for (const why of ['password', 'damaged']) {
    const h = harness(base({ scriptRuns: { extract: [JSON.stringify({ error: 'the PDF cannot be opened', unreadable: why }, null, 1), 4] } }));
    h.runner.start('x');
    const { pane } = await annotate(h); await settle(600);
    const text = h.runner.text(why === 'password' ? 'pdfPassword' : 'pdfDamaged');
    facts['shut_' + why] = { agent: h.log.calls.length, card: card(pane) === h.runner.text('annotNoneScan', text), title: card(pane), notice: h.log.notices.at(-1).descriptions, text, failed: failures(h) };
    h.runner.stop();
  }
  // a scanned PDF's notice is the whole message, as an error
  {
    const h = harness(base({ scriptRuns: { extract: ['{"error": "no text layer"}', 3] } }));
    h.runner.start('x');
    await annotate(h); await settle(600);
    const n = h.log.notices.at(-1);
    facts.scannedNotice = { descriptions: n.descriptions, errors: n.errors, text: h.runner.text('noTextLayer') };
    h.runner.stop();
  }
  // a PDF without a parent item: its record has no item
  {
    const h = harness(base({ scriptRuns: { extract: ['x', 0] } }));
    h.runner.start('x');
    h.att1.parentID = null; h.att1.parentItemKey = undefined;
    await annotate(h, h.att1); await settle(600);
    facts.standalone = { calls: calls(h), agent: h.log.calls.length, prompt: h.log.stdin[0] || null };
    h.runner.stop();
  }
  // Codex: the prompt names the script the pre-run ran when Codex finds another copy of the skill
  for (const [name, dir] of [['codexOther', '/home/u/.agents/skills/zotero-scholium'], ['codexSame', '/home/u/.codex/skills/zotero-scholium']]) {
    const h = harness({ env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', dir + '/SKILL.md', dir + '/scripts/scholium.py'],
                        prefs: { 'extensions.scholium.agent': 'codex' }, codex: { skillAt: 'workdir' },
                        scriptRuns: { extract: ['x', 0] } });
    h.runner.start('x');
    await annotate(h); await settle(800);
    const start = h.log.codexProcs.flatMap(pr => pr.sent).find(m => m.method === 'turn/start');
    facts[name] = { script: (calls(h)[0] || {}).args, skill: start && (start.params.input.find(i => i.type === 'skill') || {}).path || null,
                    prompt: start ? start.params.input[0].text : null };
    h.runner.stop();
  }
  // Claude Code's plugin cache: the highest version of the skill that is not orphaned
  {
    const C = '/home/u/.claude/plugins/cache', P = C + '/m/scholium';
    const versions = ['1.2.0', '1.10.0', '2.0.0', '0.9.0'];
    const present = ['/w/bin/uv.exe', P + '/2.0.0/.orphaned_at'];
    for (const v of versions) present.push(`${P}/${v}/skills/zotero-scholium/SKILL.md`, `${P}/${v}/skills/zotero-scholium/scripts/scholium.py`);
    const h = harness({ env: { PATH: '/w/bin' }, present, dirs: { [C]: [C + '/m'], [C + '/m']: [P], [P]: versions.map(v => `${P}/${v}`) } });
    facts.cache = await h.runner.claudeSkillDir();
  }
  // the main text's line for Codex, which reads with its shell: no Read limit
  {
    const h = harness();
    const pre = { status: '{}', lines: 1695, main: [8, 660], script: '/s/zotero-scholium/scripts/scholium.py' };
    facts.agentLines = { claude: h.runner.preRunLines({ pre, att: h.att1, agent: 'claude' }).join('\n'),
                         codex: h.runner.preRunLines({ pre, att: h.att1, agent: 'codex' }).join('\n') };
    // a long main text without an appendix after it: its parts in a line of their own
    const long = { status: '{}', lines: 1500, main: [8, 1499], parts: [[1, 700], [701, 799]], script: '/s/zotero-scholium/scripts/scholium.py' };
    facts.partsOnly = { claude: h.runner.preRunLines({ pre: long, att: h.att1, agent: 'claude' }).join('\n'),
                        codex: h.runner.preRunLines({ pre: long, att: h.att1, agent: 'codex' }).join('\n') };
    // parts of lines 1 to the last that each fit one read; none when one read takes them
    const rows = n => Array.from({ length: n }, () => 'z'.repeat(92));   // 100 characters with Read's number
    facts.readParts = { fits: h.runner.readParts(rows(500), 500), split: h.runner.readParts(rows(1500), 1400),
                        // a Chinese line: 40 characters of about a token each
                        cjk: h.runner.readParts(Array.from({ length: 1000 }, () => '中'.repeat(40)), 1000) };
  }
  // a run whose pre-run waits for another run's extract of the paper: ■ ends the wait at once, so does the time it has,
  // and without either it takes what the other wrote
  {
    const h = harness();
    h.runner.start('x');
    const TXT = '/data/scholium/papers/ATT1/sentences.txt';
    const waitFor = async ms => {
      let release;
      const gate = new Promise(r => { release = r; });
      const extract = async () => { await gate; h.log.writes[TXT] = 'a\nb\nc\n'; return { exitCode: 0, out: '' }; };
      const first = h.runner.preExtract(extract, { current: null }, 'ATT1', 60000);
      const waiter = { id: 'rW' + ms, key: 'ATT1', kind: 'chat', current: null };
      h.runner.runs.set(waiter.id, waiter);
      let done;
      const second = h.runner.preExtract(extract, { current: null, running: waiter }, 'ATT1', ms).then(v => { done = v; return v; });
      await settle(20);
      return { release, first, second, waiter, done: () => done };
    };
    const a = await waitFor(60000);
    const stopped = h.runner.cancel(a.waiter);
    await settle(20);
    facts.waitStop = { stopped, during: a.done() || null };
    a.release(); await a.first;
    const b = await waitFor(300);
    await new Promise(r => setTimeout(r, 450)); await settle(20);
    facts.waitLate = b.done() === undefined ? 'waiting' : b.done();
    b.release(); await b.first;
    const c = await waitFor(60000);
    c.release();
    facts.waitDone = await c.second;
    h.runner.stop();
  }
  // the skill's own files at hand: the prompt has all there is to read, for each agent and language; a profile brings samples
  const FILES = { 'SKILL.md': '---\nname: zotero-scholium\n---\n\n# The skill\nRun it.\n', 'examples/config.template.json': '{"highlights": []}\n',
                  'examples/reading_note.template.html': '<h1>T</h1>\n', 'references/style-zh.md': '# 文风\n' };
  const material = async (name, { extra = '', agent = 'claude', locale = 'zh-CN', profile = false, runs = {}, text, skillAt = SKILL } = {}) => {
    const h = harness(Object.assign(base({ locale, scriptRuns: Object.assign({ extract: ['x', 0], text: text || APPENDIX }, runs) }),
                                    agent === 'codex' ? { prefs: { 'extensions.scholium.agent': 'codex' }, codex: { skillAt: 'workdir' } } : {},
                                    { present: ['/w/bin/uv.exe'].concat(Object.keys(FILES).map(f => `${skillAt}/${f}`), skillAt + '/scripts/scholium.py') }));
    for (const [f, s] of Object.entries(FILES)) h.log.writes[`${skillAt}/${f}`] = s;
    if (profile) h.log.writes[PROFILE_PATH] = '# Profile\n- follow the earlier annotations\n';
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40);
    h.runner.annotateFromPane(p.pane(), { extra }); await settle(800);
    const start = h.log.codexProcs.flatMap(pr => pr.sent).find(m => m.method === 'turn/start');
    facts[name] = { calls: calls(h).map(c => c.args.slice(2)), failed: failures(h), prompt: agent === 'codex' ? start && start.params.input[0].text : h.log.stdin[0] || null,
                    inputs: start ? start.params.input.map(i => i.type) : null };
    h.runner.stop();
  };
  await material('whole'); await material('wholeEnglish', { locale: 'en-US' });
  await material('wholeCodex', { agent: 'codex', skillAt: '/home/u/.codex/skills/zotero-scholium' });
  // what a failed step said is kept to its end, without the user's folders and the PDF's name
  {
    const h = harness(); h.runner.start('x');
    const home = h.runner.home(), said = [];
    h.runner.appendLog = async (ctx, l) => { said.push(...l); return true; };
    await h.runner.preFailed({ logPath: 'x' }, 'extract', { exitCode: 1, out: 'Traceback\n' + 'y'.repeat(200) + "\nFileDataError: Failed to open file '" + home + '/Zotero/storage/K/A SECRET TITLE ' + 'of a long paper '.repeat(20) + ".pdf' as type pdf." });
    facts.said = JSON.parse(said[0]).said;
    h.runner.stop();
  }
  // ■ before the extract's process is asked for is no failure; a run that waited for another's extract, which failed, says so
  {
    const h = harness(); h.runner.start('x');
    const said = []; h.runner.appendLog = async (ctx, l) => { said.push(...l.map(x => JSON.parse(x))); return true; };
    const stopped = await h.runner.preExtract(async () => null, { current: null, logPath: 'x' }, 'ATT1', 60000);
    let release; const gate = new Promise(r => { release = r; });
    const first = h.runner.preExtract(async () => { await gate; return { exitCode: 1, out: 'boom' }; }, { current: null, logPath: 'first' }, 'ATT1', 60000);
    const second = h.runner.preExtract(async () => null, { current: null, logPath: 'second', running: {} }, 'ATT1', 60000);
    release();
    facts.quiet = { stopped, first: await first, second: await second, said: said.map(m => [m.step, m.said]) };
    h.runner.stop();
  }
  await material('styled', { profile: true, runs: { samples: ['[{"title": "Earlier"}]\n', 0] } });
  await material('samplesFail', { profile: true, runs: { samples: ['', 2] } });
  await material('tooLong', { text: 'Index (line numbers of this file)\nmain text: lines 8-1800\nreferences: line 1801 (p.20)\n' + ('y'.repeat(100) + '\n').repeat(1900) });
  // the paper's record as `status` prints it
  {
    const h = harness({ existing: [['zotero-scholium'], ['zotero-scholium'], []], notes: [['zotero-scholium'], []] });
    Object.assign(h.item1, { getField: f => ({ title: 'A Title', date: '2017-06-12 June 2017', proceedingsTitle: 'Proc', DOI: '10.1/x' })[f] || '',
                             getCreators: () => [{ firstName: 'Ada', lastName: 'Ampère', creatorTypeID: 1 }, { lastName: 'A Group', fieldMode: 1, creatorTypeID: 1 },
                                                 { firstName: 'Ed', lastName: 'Itor', creatorTypeID: 2 }] });
    h.runner.start('x');
    const job = await h.runner.resolve(h.item1);
    facts.record = h.runner.paperRecord(Object.assign(job, { profile: PROFILE_PATH }));
    h.runner.stop();
  }
  // the paper's language against the user's, from its letters; the prompt then says whether each highlight has a translation
  {
    const EN = 'The model reads the whole sequence at once and keeps it. '.repeat(20), ZH = '该模型一次读入整个序列并保留它，SAA 方法。'.repeat(20);
    const JA = 'このモデルは系列全体を一度に読み込みます。'.repeat(20), RU = 'Модель читает всю последовательность сразу. '.repeat(20);
    facts.foreign = {};
    for (const locale of ['zh-CN', 'zh-TW', 'ja-JP', 'ru-RU', 'en-US', 'de']) {
      const h = harness({ locale });
      facts.foreign[locale] = [EN, ZH, JA, RU, 'short'].map(s => h.runner.foreignText(s));
      if (['en-US', 'de'].includes(locale)) (facts.foreignLatin = facts.foreignLatin || {})[locale] = h.runner.foreignText('Das Modell liest die ganze Folge auf einmal und behält sie. '.repeat(20));
    }
  }
  await material('foreign_', { text: 'Index\nmain text: lines 3-40\n' + '12 The model reads the whole sequence at once and keeps it.\n'.repeat(38) });
  await material('native', { text: 'Index\nmain text: lines 3-40\n' + '12 该模型一次读入整个序列并把它保留下来。\n'.repeat(38) });
  await material('foreignEnglish', { locale: 'en-US', text: 'Index\nmain text: lines 3-40\n' + '12 该模型一次读入整个序列并把它保留下来。\n'.repeat(38) });
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""

OUT = "/data/scholium/papers/ATT1"
SCRIPT_PY = "/home/u/.claude/skills/zotero-scholium/scripts/scholium.py"
STATUS = ('{"item":{"key":"ITEM1","title":"Paper ITEM1","year":"","authors":[],"date":"","venue":"","doi":"","url":""},'
          '"pdfs":[{"key":"ATT1","this_paper":true,"own":0,"others":0,"own_by_type":{},"own_by_color":{}}],"notes":[],"profile":null}')
EXTRACT_ARGS = ["run", SCRIPT_PY, "extract", "--config", OUT + "/paper.json", "--sentences", OUT + "/sentences.json", "--out", OUT + "/sentences.txt"]
ZH_LINES = ("插件已经运行了 status（第 1 步）和 extract（第 2 步），不要再运行它们（用户的附加要求需要 extract 的其他选项时除外）：\n"
            f"- status 的输出：{STATUS}\n"
            f"- extract 写好了 {OUT}/sentences.txt（2 行，开头几行是索引）和同一目录的 sentences.json\n")
EN_LINES = ("The plugin has already run status (step 1) and extract (step 2); do not run them again unless the user's extra instructions need other extract options:\n"
            f"- status output: {STATUS}\n"
            f"- extract wrote {OUT}/sentences.txt (2 lines; its first lines are the index) and sentences.json beside it\n")


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_extract_runs_before_the_agent_with_its_command_and_environment(facts):
    f = facts["ok"]
    assert [(c["command"], c["args"], c["workdir"], c["port"]) for c in f["calls"]] == [
        ("/w/bin/uv.exe", EXTRACT_ARGS, OUT, "23119")], "the record comes from Zotero itself, and samples needs a profile"
    assert f["agent"] == 1 and ZH_LINES in f["prompt"]
    assert ZH_LINES.split("\n")[0] in f["prompt"] and f["prompt"].count("status") >= 2
    assert EN_LINES in facts["okEnglish"]["prompt"]
    assert "正文是第" not in f["prompt"] and "The main text is" not in facts["okEnglish"]["prompt"], "nothing follows the main text"


def test_the_prompt_says_where_the_main_text_ends_when_an_appendix_follows(facts):
    assert ("（1695 行，开头几行是索引）和同一目录的 sentences.json\n- 正文是第 8–660 行，之后是参考文献和附录：批注整篇时先只读到第 660 行"
            "（Read 的 limit 设为 660），附录只读正文点名的必要部分；用户限定了页码或范围时按页读\n") in facts["appendix"]["prompt"]
    assert ("(1695 lines; its first lines are the index) and sentences.json beside it\n- The main text is lines 8-660; the references "
            "and the appendix follow: for the whole paper, read only up to line 660 first (Read with limit 660), and of the appendix "
            "only the parts the main text names as essential; when the user limits the pages or scope, read those pages\n"
            ) in facts["appendixEnglish"]["prompt"]


def test_a_failure_leaves_it_to_the_agent_and_is_in_the_runs_log(facts):
    f = facts["extractFails"]
    assert len(f["calls"]) == 1 and f["agent"] == 1
    assert "插件已经运行了 status" not in f["prompt"]
    assert f["failed"] == [{"step": "extract", "exit": 1, "late": False, "said": "Traceback\nOSError: no such file"}]
    assert facts["ok"]["failed"] == []


def test_a_scanned_pdf_ends_the_run_before_any_agent(facts):
    f = facts["scanned"]
    assert len(f["calls"]) == 1 and f["agent"] == 0 and f["prompt"] is None
    assert f["card"] == f["noText"] and f["job"] is False


@pytest.mark.parametrize(("why", "words"), [("password", "需要密码才能打开"), ("damaged", "打不开")])
def test_a_pdf_that_cannot_be_opened_ends_the_run_before_any_agent(facts, why, words):
    f = facts["shut_" + why]
    assert f["agent"] == 0 and f["failed"] == [] and words in f["text"]
    assert f["text"] in f["title"] and f["notice"] == [f["text"]]


def test_an_extract_that_never_ends_is_given_up_and_left_to_the_agent(facts):
    t = facts["timeout"]
    assert t["during"]["agent"] == 0 and 180000 in t["during"]["timers"]
    assert t["during"]["live"] and t["during"]["reading"] in t["during"]["live"], "the live line says the PDF is being read"
    assert t["agent"] == 1 and t["calls"] == 1 and "插件已经运行了 status" not in t["prompt"]
    assert [(f["step"], f["late"]) for f in t["failed"]] == [("extract", True)]


def test_stop_during_the_pre_run_starts_no_agent(facts):
    s = facts["stopped"]
    assert s == {"stopped": True, "kills": 1, "agent": 0, "job": False, "calls": 1}


@pytest.mark.parametrize("pipe", ["held", "rejected"])
def test_stopping_an_extract_closes_the_pipe_without_falling_back_to_an_agent(facts, pipe):
    assert facts[pipe] == {"stopped": True, "agent": 0, "job": False, "failures": []}


def test_a_group_paper_gives_samples_its_group(facts):
    g = facts["group"]
    assert g["calls"][1]["args"] == ["run", SCRIPT_PY, "samples", "--exclude", "ITEM1", "--group", "777"] and g["agent"] == 1
    assert [c["workdir"] for c in g["calls"]] == ["/data/scholium/papers/ATT1_g777"] * 2


def test_a_question_runs_only_extract_and_a_missing_skill_nothing_before_the_agent(facts):
    assert facts["question"] == {"calls": 1, "agent": 1}, "a question's pre-run: test_plugin_prerun_question.py"
    assert facts["noSkill"] == {"calls": 0, "agent": 1}


def test_the_live_lines_steps_follow_the_pre_run(facts):
    s = facts["steps"]
    during_extract, agent = s["steps"]
    assert during_extract.startswith("第 1/4 步 提取句子 · 已用 ")
    assert s["agent"] == 1 and agent.startswith("第 2/4 步 通读论文 · 已用 "), "the agent goes on after extract"


def test_stop_while_the_pre_runs_process_is_created_kills_it_and_ends_the_run(facts):
    s = facts["stopWhileCreated"]
    assert s["pending"] and s["stopped"]
    assert s == dict(s, kills=1, job=False, agent=0) and 180000 not in s["timers"], "no wait for the extract's deadline"


def test_a_scanned_pdfs_notice_is_its_whole_message_as_an_error(facts):
    n = facts["scannedNotice"]
    assert n["descriptions"] == [n["text"]] and n["errors"] == 1


def test_a_pdf_without_a_parent_has_a_record_without_an_item(facts):
    s = facts["standalone"]
    assert '- status 的输出：{"item":null,"pdfs":[{"key":"ATT1","this_paper":true,' in s["prompt"] and len(s["calls"]) == 1
    assert s["agent"] == 1 and "插件已经运行了 status" in s["prompt"]


def test_codex_is_told_which_copys_script_ran_when_it_finds_another(facts):
    other, same = facts["codexOther"], facts["codexSame"]
    assert other["script"][1] == "/home/u/.agents/skills/zotero-scholium/scripts/scholium.py"
    assert other["skill"] is None, "not a second description beside the one named"
    assert "插件已经运行了 status" in other["prompt"] and "scholium.py 是 /home/u/.agents/skills/zotero-scholium/scripts/scholium.py：" in other["prompt"]
    assert "scholium.py 是 /home/u/.codex/skills/zotero-scholium/scripts/scholium.py：" in same["prompt"] and same["skill"] == "/home/u/.codex/skills/zotero-scholium/SKILL.md"
    assert same["script"][1] == "/home/u/.codex/skills/zotero-scholium/scripts/scholium.py"
    assert "插件已经运行了 status" in same["prompt"]


def test_claude_codes_plugin_cache_gives_the_highest_version_that_is_not_orphaned(facts):
    assert facts["cache"] == "/home/u/.claude/plugins/cache/m/scholium/1.10.0/skills/zotero-scholium"


def test_the_prompt_names_the_files_to_read_in_one_response(facts):
    skill = "/home/u/.claude/skills/zotero-scholium"
    assert (f"\n- 接下来要读的文件在同一次回复里一起读：sentences.txt，{skill}/examples/config.template.json，{OUT}/paper.json，"
            f"写阅读笔记时还有 {skill}/examples/reading_note.template.html 和 {skill}/references/style-zh.md；"
            "阅读笔记先写成文件，再运行 apply\n") in facts["ok"]["prompt"]
    assert (f"\n- Read the files the next step needs in one response: sentences.txt, {skill}/examples/config.template.json, "
            f"{OUT}/paper.json, and for a reading note {skill}/examples/reading_note.template.html; write the reading "
            "note's file before running --apply\n") in facts["okEnglish"]["prompt"]
    assert "style-zh.md" not in facts["okEnglish"]["prompt"], "the Chinese style is the Chinese prompt's"


def test_a_long_main_text_is_read_in_parts_that_one_read_each_takes(facts):
    assert facts["readParts"] == {"fits": None, "split": [[1, 560], [561, 560], [1121, 280]],
                                  "cjk": [[1, 437], [438, 437], [875, 126]]}
    long = facts["long"]["prompt"]
    assert "批注整篇时先只读到第 1600 行，分 4 段读（Read 一次最多约 2.5 万 token），这几段在同一次回复里一起读：offset 1 limit " in long
    assert "Read 的 limit 设为" not in long
    p = facts["partsOnly"]
    assert "- 批注整篇时正文较长，分 2 段读（Read 一次最多约 2.5 万 token），这几段在同一次回复里一起读：offset 1 limit 700，offset 701 limit 799" in p["claude"]
    assert "- 批注整篇时正文较长，分 2 段读：第 1–700 行，第 701–1499 行" in p["codex"]


def test_codex_is_told_to_write_its_files_with_apply_patch(facts):
    line = "- 配置文件和阅读笔记用 apply_patch 写成文件，不要在 shell 命令或脚本里拼出文件内容；运行 apply 之前确认配置文件已经写好。"
    assert line in facts["codexSame"]["prompt"]
    assert "apply_patch" not in facts["ok"]["prompt"], "not Claude Code's"


def test_codex_is_told_where_the_main_text_ends_without_a_read_limit(facts):
    a = facts["agentLines"]
    assert "先只读到第 660 行（Read 的 limit 设为 660），" in a["claude"]
    assert "先只读到第 660 行，附录只读正文点名的必要部分" in a["codex"] and "Read 的 limit" not in a["codex"]


def test_a_wait_for_another_runs_extract_ends_at_a_stop_or_in_time(facts):
    assert facts["waitStop"] == {"stopped": True, "during": {"cancelled": True}}, "■ ends the wait at once"
    assert facts["waitLate"] is None, "out of time: the agent extracts itself"
    assert facts["waitDone"] == {"lines": 3}, "otherwise what the other run wrote"


def blocks(prompt):
    """{ name or path: text } of the marks in a prompt."""
    return {m[2] or m[1]: m[4] for m in re.finditer(r'<([a-z-]+)-([a-z0-9]{4,8})(?: path="([^"]*)")?>\n(.*?)\n</\1-\2>', prompt, re.S)
            for m in [(m[0], m[1], m[3], m[2], m[4])]}


def test_the_prompt_has_all_there_is_to_read(facts):
    skill = "/home/u/.claude/skills/zotero-scholium"
    prompt = facts["whole"]["prompt"]
    b = blocks(prompt)
    assert b[skill + "/SKILL.md"] == "# The skill\nRun it.", "without its front matter"
    assert b[skill + "/examples/config.template.json"] == '{"highlights": []}' and b[skill + "/references/style-zh.md"] == "# 文风"
    assert b[skill + "/examples/reading_note.template.html"] == "<h1>T</h1>" and '"attachment_key": "ATT1"' in b[OUT + "/paper.json"]
    assert b["status"] == STATUS and "samples" not in b
    text = b["paper-text"].split("\n")
    assert text[0] == "Index (line numbers of this file)" and len(text) == 660, "the main text; the appendix stays in its file"
    assert f"论文正文到 {OUT}/sentences.txt 的第 660 行为止；后面的参考文献和附录（到第 1695 行）在这个文件里，只读正文点名的必要部分和用户要求的部分。" in prompt
    assert prompt.startswith("按 zotero-scholium 技能的说明，为下面这篇论文标注") and "插件已经运行了 status" not in prompt
    assert "不要再调用技能，不要再读这些文件，也不要再运行 status、extract（" in prompt
    assert prompt.index("</paper-text-") < prompt.index("- 条目 key：ITEM1") < prompt.index("最后的回复只写一行中文")
    english = facts["wholeEnglish"]["prompt"]
    assert english.startswith("Follow the zotero-scholium skill's description below to annotate the paper below")
    assert "Do not call the skill, read these files or run status or extract again" in english
    assert skill + "/references/style-zh.md" not in blocks(english) and len(blocks(english)["paper-text"].split("\n")) == 660


def test_codex_gets_the_material_in_place_of_the_skill_item(facts):
    c = facts["wholeCodex"]
    assert c["inputs"] == ["text"] and "# The skill" in c["prompt"] and "apply_patch" in c["prompt"]
    assert facts["codexSame"]["skill"], "without the material the skill goes along as before"


def test_a_failed_steps_words_are_kept_to_their_end_without_the_papers_name(facts):
    assert facts["said"].endswith("\nFileDataError: Failed to open file '~/Zotero/storage/K/<PDF>' as type pdf.")
    assert "SECRET" not in facts["said"] and len(facts["said"]) <= 300


def test_only_an_extract_that_failed_is_noted(facts):
    assert facts["quiet"] == {"stopped": None, "first": None, "second": None,
                              "said": [["extract", "boom"], ["extract", "another run's extract of the paper gave nothing"]]}


def test_a_text_too_long_for_the_prompt_is_read_in_parts(facts):
    p = facts["tooLong"]["prompt"]
    assert "paper-text" not in blocks(p) and "论文正文太长，没有附上：\n- extract 写好了 " in p and "这几段在同一次回复里一起读" in p


def test_a_profile_brings_the_earlier_annotations_samples(facts):
    s = facts["styled"]
    assert [c[0] for c in s["calls"]] == ["extract", "samples"] and s["calls"][1] == ["samples", "--exclude", "ITEM1"]
    assert blocks(s["prompt"])["samples"] == '[{"title":"Earlier"}]' and "# Profile" in blocks(s["prompt"])["/data/scholium/profile.md"]
    assert "也不要再运行 status、extract、samples（" in s["prompt"]
    f = facts["samplesFail"]
    assert "samples" not in blocks(f["prompt"]) and "samples" not in f["prompt"].split("（用户的附加要求")[0].split("也不要再运行")[1]
    assert f["failed"] == [{"step": "samples", "exit": 2, "late": False, "said": ""}]


def test_the_record_is_what_status_prints(facts):
    r = facts["record"]
    assert r["item"] == {"key": "ITEM1", "title": "A Title", "year": "2017", "authors": ["Ada Ampère", "A Group"], "date": "2017-06-12 June 2017",
                         "venue": "Proc", "doi": "10.1/x", "url": ""}
    assert r["pdfs"][0] == {"key": "ATT1", "this_paper": True, "own": 2, "others": 1, "own_by_type": {"highlight": 2}, "own_by_color": {"#ffd400": 2}}
    assert [(n["key"], n["own"]) for n in r["notes"]] == [("N0", True), ("N1", False)] and r["profile"] == "/data/scholium/profile.md"


def test_the_prompt_says_whether_the_highlights_are_translated(facts):
    #                                 English Chinese Japanese Russian too short
    assert facts["foreign"] == {"zh-CN": [True, False, True, True, None], "zh-TW": [True, False, True, True, None],
                                "ja-JP": [True, True, False, True, None], "ru-RU": [True, True, True, False, None],
                                "en-US": [False, True, True, True, None], "de": [True, True, True, True, None]}
    assert facts["foreignLatin"] == {"en-US": True, "de": None}, "a German paper"
    assert "默认做重点句高亮（论文不是中文，每条高亮都要有评论 comment，只写这句的中文译文）、页边批注和阅读笔记；" in facts["foreign_"]["prompt"]
    assert "默认做重点句高亮（论文本身是中文，不加评论）、页边批注和阅读笔记；" in facts["native"]["prompt"]
    assert ("by default key-sentence highlights (the paper is not in the user's language: every highlight has a comment, which is only the "
            "sentence's translation), margin notes") in facts["foreignEnglish"]["prompt"]
    assert "默认做重点句高亮（评论只写译文，论文本身是中文时不加评论）、页边批注和阅读笔记；" in facts["ok"]["prompt"], "a text that does not tell"
