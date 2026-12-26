"""Questions about figures: the images of the figures a question names are there before the agent starts (attached for Codex,
to be opened for Claude Code), the others are drawn meanwhile, and the prompt asks to look at them."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const SKILL = '/home/u/.claude/skills/zotero-scholium', CX = '/home/u/.codex/skills/zotero-scholium', OUT = '/data/scholium/papers/ATT1', DIR = OUT + '/figures';
const init = ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['zotero-scholium'] });
const reply = [init, said('答。'), ev({ type: 'result', subtype: 'success', is_error: false, result: '答。', session_id: 'S1', num_turns: 1 })];
const at = { rect: [1, 2, 3, 4] };
const FIGS = [{ kind: 'figure', number: '1', page: 2, ...at }, { kind: 'figure', number: '2', page: 4, ...at }, { kind: 'table', number: 'II', page: 5, ...at },
              { kind: 'figure', number: '1', page: 9, ...at }, { kind: 'figure', number: '7', page: 9 }];
const calls = h => h.log.scriptCalls.filter(c => c.arguments.includes('figures')).map(c => c.arguments.slice(c.arguments.indexOf('--out') + 1));
const ask = async (questions, { agent = 'claude', figures = FIGS, locale = 'zh-CN', runs = {}, old = false, drawn = [], quote = null } = {}) => {
  const dir = agent === 'codex' ? CX : SKILL;
  const h = harness(Object.assign({ locale, env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', dir + '/SKILL.md', dir + '/scripts/scholium.py'],
    scriptRuns: Object.assign({ extract: ['x', 0], figures: ['{}', 0] }, runs) },
    agent === 'codex' ? { prefs: { 'extensions.scholium.agent': 'codex' }, codex: { skillAt: 'workdir' } } : { scripts: questions.map(() => reply) }));
  h.log.writes[dir + '/scripts/scholium.py'] = old ? '# earlier' : 'def figures_main(argv):';
  h.runner.start('x');
  h.runner.loadCitations = async () => ({ listed: h.runner.figureList(figures), pdfHash: 'H', map: new Map(), figures: new Map() });
  for (const f of drawn) h.log.writes[DIR + '/' + f] = f === 'pdf.sha256' ? 'H' : 'png';
  const S = h.runner.subprocess(), call = S.call;   // the script writes the images it is asked for
  S.call = async o => { if (o.arguments.includes('figures') && !(runs.figures && runs.figures[1])) { h.log.writes[DIR + '/pdf.sha256'] = 'H'; for (const [i, a] of o.arguments.entries()) if (a === '--only') h.log.writes[DIR + '/' + o.arguments[i + 1].toLowerCase().replace(' ', '-') + '.png'] = 'png'; } return call(o); };
  const p = await h.pane(h.item1); await settle(40);
  for (const q of questions) {
    if (quote) h.runner.setQuote ? h.runner.setQuote(p.pane(), quote) : 0;
    p.pane().input.type(q); p.pane().send.click(); await settle(700);
  }
  const turns = h.log.codexProcs.flatMap(x => x.sent).filter(m => m.method === 'turn/start').map(m => m.params.input);
  const prompts = agent === 'codex' ? turns.map(i => i[0].text) : h.log.stdin.slice();
  const line = s => String(s || '').split('\n').find(l => /图和表的图片|Images of the figures/.test(l)) || null;
  const out = { calls: calls(h), lines: prompts.map(line), images: turns.map(i => i.filter(x => x.type === 'localImage').map(x => x.path)), drawing: h.runner.figuresDrawn.size,
                failed: Object.values(h.log.writes).some(s => String(s).includes('"step":"figures"')), job: !!h.runner.job };
  h.runner.stop();
  out.left = h.runner.figuresDrawn.size;
  return out;
};
(async () => {
  const facts = {};
  {
    const h = harness();
    facts.list = h.runner.figureList(FIGS).map(f => [f.label, f.page, f.file]);
    const list = h.runner.figureList(FIGS);
    facts.named = Object.fromEntries(['图2 里的红线是什么', 'Explain Fig. 2b and Table II', '我没看懂这个图', 'figure 9', '图 1、图 2、表 II、图 1 有什么关系'].map(q => [q, h.runner.figuresNamed(q, list).map(f => f.label)]));
    facts.about = Object.fromEntries(['我没看懂这个图', '横轴是什么意思', 'what does the curve show', '这个方法的主要贡献', 'the stable version', '意图是什么', '图神经网络怎么用', 'why a new loss'].map(q => [q, h.runner.FIGURE_WORDS.test(q)]));
  }
  facts.named1 = await ask(['图 2 的曲线说明什么？', '这篇的贡献是什么？', '我没看懂这个图']);
  facts.codex = await ask(['Figure 2 和表 II 说明什么？'], { agent: 'codex' });
  facts.there = await ask(['图 2 说明什么？', '图 2 的横轴呢？'], { drawn: ['pdf.sha256', 'figure-2.png'] });
  facts.stale = await ask(['图 2 说明什么？'], { drawn: ['pdf.sha256', 'figure-2.png'], runs: { figures: ['boom', 1] }, agent: 'codex' });
  // A linked PDF and its sentence index can both be replaced without changing their size or time.
  {
    const pdf = 'D:/Zotero/storage/ATT1/paper.pdf', file = DIR + '/figure-1.png', stamp = DIR + '/pdf.sha256';
    const script = SKILL + '/scripts/scholium.py';
    const h = harness({ scriptRuns: { figures: ['{}', 0] }, logs: { [script]: 'def figures_main(argv):' } });
    const r = h.runner, files = h.log.writes;
    const job = { att: h.att1, path: pdf, skill: { script }, scriptRun: { command: 'uv', prefix: [] }, say: '图 1', agent: 'claude' };
    const put = (text, page) => {
      files[pdf] = text;
      files[OUT + '/sentences.json'] = sentenceCache({ pdf_sha256: sha256(text), sentences: [{ id: 1, page, text }],
                                                      figures: [{ kind: 'figure', number: '1', page, ...at }] });
    };
    const draw = () => { files[file] = files[pdf]; files[stamp] = sha256(files[pdf]) + ' coords 2'; };
    const S = r.subprocess(), call = S.call;
    S.call = async o => { if (o.arguments.includes('--only')) draw(); return call(o); };
    const running = { id: 'fig', source: job };
    const askOne = async () => {
      const images = await r.questionFigures(job, { running }); await settle(50);
      return images?.ready.map(i => files[i.path]);
    };
    r.start('x'); r.runs.set(running.id, running);
    put('old', 1);
    const first = await askOne();
    put('new', 9);
    const index = await r.loadCitations('ATT1', null, pdf, sha256('new'));
    const next = await askOne();
    files[file] = 'other'; files[stamp] = sha256('other') + ' coords 2';
    facts.revision = { first, next, page: index?.map.get(1)?.page, restored: await askOne(), reused: await askOne() };
    r.runs.delete(running.id);
    r.stop();
  }
  // names in other words, and words that are not about a picture
  {
    const h = harness(), list = h.runner.figureList(FIGS.concat([{ kind: 'table', number: '1', page: 6, ...at }, { kind: 'figure', number: '3', page: 6, ...at }]));
    const named = q => h.runner.figuresNamed(q, list).map(f => f.label).join(',');
    facts.ways = Object.fromEntries(['explain figure 2', 'what does fig. 2 show?', 'see table 1', '解释一下图2', '讲讲图 2', '这张图2', '论文图2', '解释表 1', '圖 2', '図2を説明して', '그림 2', '표 1', 'Abb. 2', 'рис. 2',
      'Figura 2', 'Tableau 1', 'Figs. 1 and 2', '图1和2', '图 1-3', 'Fig. 2(a)', '意图 2', '代表 1', 'table ii'].map(q => [q, named(q)]));
    facts.ordinary = ['What does the abbreviation SGD mean?', 'How did they figure out the constant?', 'fight overfitting', '图像编码器用的什么模型', '坐标下降法怎么收敛', '计算图怎么构建', '图数据集有哪些',
      '椭圆曲线加密是什么', 'Каковы риски?', 'второй параграф'].filter(q => h.runner.FIGURE_WORDS.test(q) || named(q));
    const more = h.runner.figureList(['1', '2', '3', '2-3', 'S1', 'S2', 'S3', 'E2', 'E3'].map(number => ({ kind: 'figure', number, page: 2, ...at })));
    const requests = ['补充**图1**', '**補充材料**圖1', 'Supplementary **Fig. 1**', 'Supplementary Figs. 2-3', '扩展数据图 2-3',
                      '图 2-3', '图S1和S2', 'Figure S1–S3', 'Fig. S1, S2 and S3', '图1与S3', 'Figure 2a and 3b'];
    facts.supplements = requests.map(q => h.runner.figuresNamed(q, more).map(f => f.label));
    // a figure whose caption stands on an earlier page than its first place: which one is meant is not known
    const turned = [{ kind: 'figure', number: '2', page: 3, ...at }], says = new Map([['a', { page: 2, text: 'Figure 2: The error.' }], ['b', { page: 3, text: 'Figure 2: Another seed.' }]]);
    const l = h.runner.figureList(turned, says);
    facts.turned = { named: h.runner.figuresNamed('图 2', l).length, line: h.runner.figureLines({ agent: 'claude', figures: { dir: DIR, list: l, about: true, ready: [] } })[0], sure: h.runner.figuresNamed('图 2', h.runner.figureList(turned, new Map([['b', { page: 3, text: 'Figure 2: Another seed.' }]]))).length };
    facts.several = h.runner.figureLines({ agent: 'claude', figures: { dir: DIR, list, about: true, ready: [], several: true } })[0];
  }
  // ■ while the named figure is drawn: the agent is not started
  for (const agent of ['claude', 'codex']) {
    const dir = agent === 'codex' ? CX : SKILL;
    const h = harness(Object.assign({ locale: 'zh-CN', env: { PATH: '/w/bin' }, present: ['/w/bin/uv.exe', dir + '/SKILL.md', dir + '/scripts/scholium.py'], scriptRuns: { extract: ['x', 0], figures: ['HOLD', 0] } },
      agent === 'codex' ? { prefs: { 'extensions.scholium.agent': 'codex' }, codex: { skillAt: 'workdir' } } : { scripts: [reply] }));
    h.log.writes[dir + '/scripts/scholium.py'] = 'def figures_main(argv):';
    h.runner.start('x');
    h.runner.loadCitations = async () => ({ listed: h.runner.figureList(FIGS), pdfHash: 'H', map: new Map(), figures: new Map() });
    const p = await h.pane(h.item1); await settle(40);
    p.pane().input.type('图 2 说明什么？'); p.pane().send.click(); await settle(300);
    const held = calls(h).length;
    h.runner.cancel(); await settle(900);
    facts['stopped ' + agent] = { held, claude: h.log.calls.length, turns: h.log.codexProcs.flatMap(x => x.sent).filter(m => m.method === 'turn/start').length, running: !!h.runner.job };
    h.runner.stop();
  }
  facts.plain = await ask(['这篇的贡献是什么？']);
  facts.english = await ask(['What does Figure 2 show?'], { locale: 'en-US' });
  facts.none = await ask(['图 2 说明什么？'], { figures: [] });
  facts.old = await ask(['图 2 说明什么？'], { old: true });
  facts.fails = await ask(['图 2 说明什么？'], { runs: { figures: ['boom', 1] } });
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""
DIR = "/data/scholium/papers/ATT1/figures"


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_the_files_have_the_names_the_script_gives(facts):
    from zotero_scholium import cli
    at = {"rect": [1, 2, 3, 4]}
    figs = [{"kind": "figure", "number": "1", "page": 2, **at}, {"kind": "figure", "number": "2", "page": 4, **at}, {"kind": "table", "number": "II", "page": 5, **at},
            {"kind": "figure", "number": "1", "page": 9, **at}, {"kind": "figure", "number": "7", "page": 9}]
    assert facts["list"] == [[f"{f['kind'].capitalize()} {f['number']}", f["page"], f["file"]] for f in cli.figure_files(figs)]
    assert [f[2] for f in facts["list"]] == ["figure-1.png", "figure-2.png", "table-ii.png", "figure-1-p9.png"]


def test_which_figures_a_question_names(facts):
    assert facts["named"] == {"图2 里的红线是什么": ["Figure 2"], "Explain Fig. 2b and Table II": ["Figure 2", "Table II"], "我没看懂这个图": [], "figure 9": [],
                              "图 1、图 2、表 II、图 1 有什么关系": ["Figure 1", "Figure 2", "Table II"]}
    assert facts["about"] == {"我没看懂这个图": True, "横轴是什么意思": True, "what does the curve show": True, "这个方法的主要贡献": False, "the stable version": False,
                              "意图是什么": False, "图神经网络怎么用": False, "why a new loss": False}


def test_the_named_figures_image_is_there_before_the_agent_starts(facts):
    f = facts["named1"]
    assert f["calls"] == [[DIR, "--only", "Figure 2"], [DIR]], "the named one first, then all, once"
    first, second, third = f["lines"]
    assert f"用户问到 Figure 2：先用 Read 打开 {DIR}/figure-2.png，看过再回答。" in first and "Table II（p.5）table-ii.png" in first
    assert "不要编造示意数据" in first and f"![Figure 2](<{DIR}/figure-2.png>)" in first
    assert second is None, "a later question that is not about a picture"
    assert "这个问题和图表有关：先打开对应的图片，看过再回答。" in third


def test_codex_gets_the_images_with_the_message(facts):
    c = facts["codex"]
    assert c["images"] == [[DIR + "/figure-2.png", DIR + "/table-ii.png"]] and "Figure 2、Table II 已附在这条消息里，先看图再回答。" in c["lines"][0]


def test_the_script_looks_at_an_image_that_is_there_once_a_session(facts):
    t = facts["there"]
    assert t["calls"] == [[DIR, "--only", "Figure 2"], [DIR]], "the second question finds all of them drawn"
    assert all("先用 Read 打开" in line for line in t["lines"])


def test_an_image_the_script_could_not_look_at_is_not_given(facts):
    assert facts["stale"]["images"] == [[]] and "已附在这条消息里" not in facts["stale"]["lines"][0]
    assert DIR not in facts["stale"]["lines"][0], "the agent must not be told to read the previous image either"


def test_a_matching_new_sentence_index_is_available_on_the_first_read(facts):
    assert facts["revision"].get("page") == 9


def test_an_image_cache_belongs_to_the_current_pdf_even_when_timestamps_match(facts):
    f = facts["revision"]
    assert f["first"] == ["old"] and f["next"] == ["new"]
    assert f["restored"] == f["reused"] == ["new"]


def test_the_ways_a_figure_is_named(facts):
    ways = facts["ways"]
    assert ways.pop("意图 2") == "" and ways.pop("代表 1") == ""
    assert ways.pop("Figs. 1 and 2") == ways.pop("图1和2") == "Figure 1,Figure 2" and ways.pop("图 1-3") == "Figure 1,Figure 2,Figure 3"
    assert ways.pop("table ii") == "Table II"
    for q in ("see table 1", "解释表 1", "표 1", "Tableau 1"):
        assert ways.pop(q) == "Table 1", q
    assert set(ways.values()) == {"Figure 2"}, ways
    assert facts["ordinary"] == []


def test_a_figure_that_may_be_another_is_not_given_as_the_one_meant(facts):
    t = facts["turned"]
    assert t["named"] == 0 and t["sure"] == 1 and "Figure 2（p.3；p.2 的那张没有图片）figure-2.png" in t["line"]
    assert "这些只是当前这篇论文的图" in facts["several"]


def test_marked_and_numbered_supplements_do_not_select_main_figures(facts):
    assert facts["supplements"] == [
        ["Figure S1"], ["Figure S1"], ["Figure S1"], ["Figure S2", "Figure S3"], ["Figure E2", "Figure E3"],
        ["Figure 2-3"], ["Figure S1", "Figure S2"], ["Figure S1", "Figure S2", "Figure S3"],
        ["Figure S1", "Figure S2", "Figure S3"], ["Figure 1", "Figure S3"], ["Figure 2", "Figure 3"],
    ]


def test_stop_while_a_figure_is_drawn_starts_no_agent(facts):
    for agent in ("claude", "codex"):
        assert facts["stopped " + agent] == {"held": 1, "claude": 0, "turns": 0, "running": False}, agent


def test_a_first_question_lists_the_images(facts):
    p = facts["plain"]
    assert p["calls"] == [[DIR]] and "问题涉及某张图或表时，先打开它的图片，看过再回答。" in p["lines"][0]
    assert "open " + DIR + "/figure-2.png with Read before you answer." in facts["english"]["lines"][0] and "never make up sample data" in facts["english"]["lines"][0]


def test_without_figures_or_with_an_earlier_skill_nothing_changes(facts):
    for name in ("none", "old"):
        assert facts[name]["calls"] == [] and facts[name]["lines"] == [None] and facts[name]["job"] is False, name


def test_a_failure_leaves_the_question_to_go_on(facts):
    f = facts["fails"]
    assert f["failed"] is True and f["job"] is False and "查看当前 PDF" in f["lines"][0] and DIR not in f["lines"][0]
    assert facts["plain"]["left"] == 0, "the plugin's stop ends the drawing"
