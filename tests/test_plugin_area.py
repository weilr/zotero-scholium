"""Ask Scholium about an annotation of a PDF reader: the text of a highlight, and the picture of an area, which goes with the
question: attached for Codex, opened by Claude Code, and shown above the box and in the conversation."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const init = ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1', skills: ['zotero-scholium'] });
const reply = [init, said('答。'), ev({ type: 'result', subtype: 'success', is_error: false, result: '答。', session_id: 'S1', num_turns: 1 })];
const CACHE = '/data/cache/library/IMG1.png', AREA = '/data/scholium/papers/ATT1/figures/area-img1-20261223101500.png';
const anns = { HL1: { key: 'HL1', annotationType: 'highlight', annotationText: 'The  bound\nholds.', annotationPageLabel: 'iv', annotationPosition: '{"pageIndex": 3}' },
               IMG1: { key: 'IMG1', annotationType: 'image', annotationText: '', annotationPageLabel: '5', annotationPosition: '{"pageIndex": 4}', dateModified: '2026-12-23 10:15:00' },
               NT1: { key: 'NT1', annotationType: 'note', annotationText: '', annotationPosition: '{"pageIndex": 4}' } };
const make = async ({ agent = 'claude', cached = true, draws = false, locale = 'zh-CN' } = {}) => {
  const h = harness(Object.assign({ locale }, agent === 'codex' ? { prefs: { 'extensions.scholium.agent': 'codex' } } : { scripts: [reply, reply] }));
  const Z = h.zotero, by = Z.Items.getByLibraryAndKey;
  Z.Items.getByLibraryAndKey = (l, k) => anns[k] || (by ? by.call(Z.Items, l, k) : null);
  Z.Annotations = Object.assign(Z.Annotations || {}, { getCacheImagePath: a => '/data/cache/library/' + a.key + '.png' });
  Z.PDFWorker = { renderAttachmentAnnotations: async () => { h.log.drawn = (h.log.drawn || 0) + 1; if (draws) h.log.writes[CACHE] = 'png'; } };
  if (cached) h.log.writes[CACHE] = 'png';
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(40);
  const view = p.pane().doc.defaultView;
  const menu = (ids, reader = {}) => {
    const l = h.log.listeners.find(x => x.type === 'createAnnotationContextMenu'), items = [];
    l.handler({ reader: Object.assign({ itemID: 'ATT1', _window: view }, reader), doc: {}, params: { ids }, append: (...i) => items.push(...i) });
    return items;
  };
  return { h, p, menu };
};
const all = n => [n].concat((n.children || []).flatMap(all));
const images = n => all(n).filter(x => /scholium-quote-image/.test(String(x.className))).length;
(async () => {
  const facts = {};
  {
    const { h, p, menu } = await make();
    facts.menus = { highlight: menu(['HL1']).map(i => i.label), area: menu(['IMG1']).map(i => i.label), note: menu(['NT1']).length, two: menu(['HL1', 'IMG1']).length, gone: menu(['XX']).length,
                    ownWindow: menu(['HL1'], { _window: { location: { href: 'chrome://zotero/content/reader.xhtml' } } }).length };
    menu(['HL1'])[0].onCommand(); await settle(60);
    facts.highlight = p.pane().quote;
    menu(['IMG1'])[0].onCommand(); await settle(60);
    facts.area = { quote: p.pane().quote, copied: h.log.writes[AREA] || null, box: images(p.pane().quoteBox), text: all(p.pane().quoteBox).map(n => n.className === 'scholium-quote-text' ? n.textContent : '').join('') };
    p.pane().input.type('这是什么？'); p.pane().send.click(); await settle(700);
    const lines = Object.entries(h.log.writes).filter(([f]) => /conversations\/chat.*jsonl$/.test(f)).flatMap(([, s]) => s.split('\n')).filter(l => l.includes('"prompt"')).map(l => JSON.parse(l));
    facts.sent = { prompt: h.log.stdin[0], quote: lines[0] && lines[0].quote, shown: images(p.pane().list), left: p.pane().quote };
    h.runner.stop();
    facts.stopped = menu(['HL1']).length;
  }
  {
    const { h, p, menu } = await make({ agent: 'codex' });
    menu(['IMG1'])[0].onCommand(); await settle(60);
    p.pane().input.type('这是什么？'); p.pane().send.click(); await settle(900);
    const input = h.log.codexProcs.flatMap(x => x.sent).filter(m => m.method === 'turn/start').map(m => m.params.input)[0] || [];
    facts.codex = { images: input.filter(i => i.type === 'localImage').map(i => i.path), said: input[0] && input[0].text };
    const quote = { text: 'x', image: AREA };
    facts.steer = await h.runner.steerFromPane(p.pane(), 'x', quote);
    h.runner.stop();
  }
  {   // queued behind a turn under way: its row's Steer is off and says why
    const h = harness({ locale: 'zh-CN', prefs: { 'extensions.scholium.agent': 'codex' }, codex: { skillAt: 'workdir', scripts: [CODEX_SCRIPT.slice(0, 5).concat('WAIT')] } });
    h.log.writes[AREA] = 'png';
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(40);
    p.pane().input.type('第一个问题'); p.pane().send.click(); await settle(700);
    h.runner.setQuote(p.pane(), h.runner.quoteOf({ text: '框选的区域', page: 5, image: AREA }));
    p.pane().input.type('这是什么？'); p.pane().send.click(); await settle(200);
    facts.row = all(p.body).filter(n => n.tagName === 'button' && /引导|不能插进/.test(n.title || '')).map(b => [!!b.disabled, b.title]);
    facts.queued = h.runner.queue.length;
    h.runner.stop();
  }
  for (const [name, o] of [['drawn', { cached: false, draws: true }], ['none', { cached: false }]]) {
    const { h, p, menu } = await make(o);
    menu(['IMG1'])[0].onCommand(); await settle(80);
    facts[name] = { drawn: h.log.drawn || 0, quote: !!p.pane().quote };
    h.runner.stop();
  }
  {
    const h = harness();
    facts.kept = h.runner.quoteOf({ text: '框选的区域', page: 5, label: '5', image: AREA });
    facts.tag = h.runner.quoteTag(facts.kept);
    facts.foreign = ['/home/u/.ssh/id_rsa', '/home/u/p.png', '\\\\evil\\share\\figures\\area-a-1.png', '/data/scholium/papers/ATT1/figures/../../figures/area-a-1.png', '/data/other/figures/area-a-1.png']
      .map(image => h.runner.quoteOf({ text: 'x', page: 5, image }));
    facts.gone = ['claude', 'codex'].map(agent => h.runner.said({ agent, quote: facts.kept, areaThere: false, say: '这是什么？' }));
  }
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""
AREA = "/data/scholium/papers/ATT1/figures/area-img1-20261223101500.png"


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_which_annotations_can_be_asked_about(facts):
    assert facts["menus"] == {"highlight": ["问 Scholium"], "area": ["问 Scholium"], "note": 0, "two": 0, "gone": 0, "ownWindow": 0}
    assert facts["highlight"] == {"text": "The bound holds.", "page": "4", "label": "iv"}


def test_an_areas_picture_goes_above_the_box(facts):
    a = facts["area"]
    assert a["quote"] == {"text": "框选的区域", "page": "5", "area": True, "image": AREA} and a["copied"], "a file of the paper's own"
    assert a["box"] == 1 and "框选的区域" in a["text"]


def test_claude_code_is_told_to_open_it(facts):
    s = facts["sent"]
    assert f"用户框选了第 5 页的一块区域，图片是 {AREA}：先用 Read 打开，看过再回答。" in s["prompt"] and "这是什么？" in s["prompt"]
    assert s["quote"]["image"] == AREA and s["shown"] == 1 and s["left"] is None, "in the log and in the conversation"
    assert facts["tag"] == f"[p.5] (picture: {AREA})\n" and facts["kept"]["image"] == AREA


def test_a_picture_that_is_gone_or_not_the_plugins_is_not_named(facts):
    assert facts["foreign"] == [{"text": "x", "page": "5", "area": True}] * 5, "a path that areaImage did not make"
    for said in facts["gone"]:
        assert "它的图片已经不在了" in said and AREA not in said and "已附在" not in said


def test_a_queued_question_with_a_picture_cannot_be_steered(facts):
    assert facts["queued"] == 1 and facts["row"] == [[True, "带图片的问题不能插进正在进行的回答"]]


def test_codex_gets_it_with_the_message(facts):
    c = facts["codex"]
    assert c["images"] == [AREA] and "图片已附在这条消息里：先看图再回答。" in c["said"] and AREA not in c["said"].split("用户框选了")[1].split("\n")[0]
    assert facts["steer"] is False, "not steered into a turn under way, which takes words alone"


def test_an_area_without_a_picture_yet(facts):
    assert facts["drawn"] == {"drawn": 1, "quote": True} and facts["none"] == {"drawn": 1, "quote": False}
    assert facts["stopped"] == 0
