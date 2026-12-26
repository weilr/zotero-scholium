"""Pictures in answers: a local image file shown in the transcript (an absolute path, a file:/// address, or a path relative
to the conversation's folder), opened larger over the window; a web image, a shared folder's file and a file of another
type are not loaded. The paper's figures and tables an answer names (Fig. 3, Table II, 图 1) open in the reader, where
extract found them or at their caption."""
import json

import pytest

from plugin_harness import NODE, run_scenarios
from zotero_scholium import cli

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

# captions, and sentences that only begin with a figure's name, as the script and the plugin have to tell them alike
CAPTIONS = {
    "Fig. 1 | Overview": "figure 1", "Extended Data Fig. 2 | More.": "figure E2", "Extended Data Table 1 | Data.": "table E1",
    "Supplementary Figure 3. Ablation.": "figure S3", "Supplementary Table S2: Data.": "table S2", "Figure 2-3. Title": "figure 2-3",
    "补充图1：结构": "figure S1", "補充材料表 2：數據": "table S2", "补充 图 S2：消融": "figure S2",
    "扩展数据图 3：误差": "figure E3", "擴展數據 表1：精度": "table E1", "补充图1 所示为输入": None,
    "Abb. 3: Aufbau.": "figure 3", "Tabelle 2: Werte.": "table 2", "Figura 2. Esquema.": "figure 2", "Tableau 1 – Données.": "table 1",
    "Рис. 1. Схема.": "figure 1", "Таблица 2. Данные": "table 2", "그림 3. 구조": "figure 3", "표 2. 결과": "table 2", "図3 構成": "figure 3",
    "圖 4 架構": "figure 4", "表 3-2 参数": "table 3-2", "图2-3系统结构图": "figure 2-3", "图 2–3 系统结构": "figure 2-3", "表 2 与其他方法的比较": "table 2",
    "图 3 中国地图": "figure 3", "图 3 所示为网络结构": None, "图 3 为系统结构": None, "图 3 和图 4 给出": None, "表 2 列出了结果": None, "图2-3中的状态": None,
    "図3 は構成": None, "Figure 1 shows the grid.": None, "Figures 2–4 show": None, "Figure 2.4 shows": None, "Abb. 3 zeigt": None,
    "表 2 汇总了结果": None, "图 3 可知该方法": None, "图 3 和 4 给出": None, "图 3 左侧为输入": None, "图 3 上方为输入": None, "图 3 进一步说明了": None, "图 3 所展示的": None, "图 6 右侧中脑梗死": "figure 6", "图 6 分别在两种条件下的结果": "figure 6", "表 2 汇总统计": "table 2", "图 3 和谐度": "figure 3",
    "图 1 右侧颈内动脉闭塞的图像": "figure 1", "图 3 左半结肠癌患者的生存曲线": "figure 3",
    "FIG. 1 (color online). The gap": "figure 1", "FIG. 2 (COLOR ONLINE). THE GAP": "figure 2", "Fig. 1 (left) shows": None, "TABLEAU 1. Données": "table 1", "SUPPLEMENTARY FIG. 2. More": "figure S2"}

SCENARIOS = r"""
const facts = {};
const scenario = async (name, fn) => {
  try { facts[name] = await fn(); }
  catch (e) { facts[name] = { threw: String(e && e.stack || e).split('\n').slice(0, 3).join(' | ') }; }
};
const all = n => [n, ...((n && n.children) || []).flatMap(all)];
const reply = text => [ev({ type: 'system', subtype: 'init', apiKeySource: 'none', model: 'claude-opus-5-5', session_id: 'S1' }), said(text),
                       ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: 'S1' })];
// the answer of a question asked in the section
const ask = async (h, text) => {
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(40);
  const pane = p.pane();
  pane.input.type('问题'); pane.send.click(); await settle(500);
  const answer = pane.list.children.at(-1).children.find(c => c.className.startsWith('scholium-entry text'));
  return { p, pane, answer };
};
const SPATH = '/data/scholium/papers/ATT1/sentences.json';
(async () => {
  await scenario('images', async () => {
    const text = ['![示意图](<D:/Zotero/scholium/papers/ATT1/a b.png>)', '![](diagram.png)', '![](file:///D:/x/y%20z.svg)',
                  '![远程](https://example.org/x.png)', '![共享](\\\\server\\share\\x.png)', '![](file://server/share/x.png)',
                  '![](D:/x/notes.txt)', '![](../up.png)', '[网页](<https://example.org/x>)'].join('\n\n');
    const h = harness({ scripts: [reply(text)] });
    const { pane, answer } = await ask(h, text);
    const nodes = all(answer);
    const imgs = nodes.filter(n => n.tagName === 'img');
    const links = nodes.filter(n => n.className === 'scholium-link').map(n => [n.textContent, n.getAttribute('data-href'), n.title]);
    const folder = h.runner.shownFolder(pane);
    const shown = imgs.map(i => [i.getAttribute('src'), i.getAttribute('alt'), i.title, i.getAttribute('role')]);
    // a click opens the viewer over the window; a click on the picture shows it at its own size and back; Esc closes it
    const root = h.paneDoc.documentElement;
    const viewer = () => root.children.find(c => c.className && c.className.startsWith('scholium-viewer')) || null;
    imgs[0].click();
    const v = viewer();
    const big = all(v).find(n => n.tagName === 'img');
    const bar = all(v).find(n => n.className === 'scholium-viewer-bar');
    const opened = { cls: v.className, src: big.getAttribute('src'), label: v.getAttribute('aria-label'), bar: bar.children.map(c => c.textContent) };
    big.click();
    const actual = viewer().className;
    big.click();
    const fitted = viewer().className;
    const key = { key: 'Escape', isComposing: false, preventDefault() { this.prevented = true; }, stopPropagation() {} };
    for (const f of (h.paneWin.listeners.keydown || []).slice()) f(key);
    const escClosed = { gone: !viewer(), prevented: !!key.prevented, listeners: (h.paneWin.listeners.keydown || []).length };
    // × closes it; so does a click beside the picture, and opening another replaces it
    imgs[1].click();
    all(viewer()).find(n => n.className && n.className.includes('glyph close')).click();
    const xClosed = !viewer();
    imgs[1].click();
    const stage = all(viewer()).find(n => n.className === 'scholium-viewer-stage');
    stage.fire('click', { target: big });
    const stays = !!viewer();
    stage.fire('click', { target: stage });
    const besideClosed = !viewer();
    imgs[0].click(); imgs[1].click();
    const one = root.children.filter(c => c.className && c.className.startsWith('scholium-viewer')).length;
    h.runner.closeImageViewer();
    // a file that cannot be shown: its text in its place, its path as tooltip
    imgs[0].fire('error');
    const missing = all(answer).find(n => n.className === 'scholium-image-missing');
    // as a note's HTML: the picture's place is marked for noteWithImages, and its file is not named
    const note = h.runner.withCites('ATT1', () => h.runner.noteHtml(h.paneDoc, 'T', [{ kind: 'prompt', text: '问题' }, { kind: 'text', text }]));
    h.runner.stop();
    return { shown, folder, links, opened, actual, fitted, escClosed, xClosed, stays, besideClosed, one,
             missing: missing ? [missing.textContent, missing.title] : null, gone: imgs[0].removed,
             note: [/\uE000[a-z0-9]+-\d+\uE001/.test(note), note.includes('<img'), note.includes('file:')] };
  });

  await scenario('figures', async () => {
    const sentences = sentenceCache({ sentences: [
      { id: 5, page: 7, para: 2, text: 'FIG. 3. Coordinate transformation from an irregular domain.', rects: [[55, 100, 557, 118]] },
      { id: 6, page: 7, para: 3, text: 'Figure 3 shows the grid we use.', rects: [[55, 90, 300, 98]] },
      { id: 7, page: 7, para: 4, text: 'Figure 2.4 shows the results.' },
      { id: 9, page: 9, para: 4, text: 'TABLE II. Algorithm for flow prediction.', rects: [[55, 600, 557, 612]] },
      { id: 12, page: 5, para: 1, text: 'FIG. 1. The overall architecture.', rects: [[55, 105, 557, 125]] }],
      figures: [{ kind: 'figure', number: '1', page: 5, rect: [53, 98, 559, 705] }, { kind: 'figure', number: '1', page: 20, rect: [1, 2, 3, 4] },
                { kind: 'table', number: 'A.2', page: 21, rect: [10, 20, 30, 40] }] });
    const text = '如图 1 所示，见 Fig. 3a 和 Table II；FIGURE 1 与 Figs. 3 同上。Table A.2 和表 A.2。Figure 2、示意图 2、代表 2 个通道、图 9 之外的 [图 1](https://example.org) 不变。';
    const h = harness({ scripts: [reply(text)], logs: { [SPATH]: sentences } });
    const { pane, answer } = await ask(h, text);
    const refs = all(answer).filter(n => n.className === 'scholium-figref');
    const list = refs.map(n => n.textContent);
    const opens = [];
    for (const r of refs.slice(0, 3)) { r.click(); await settle(30); opens.push(h.log.readerOpened.at(-1).location); }
    // its card: the page, Locate and the caption
    refs[1].fire('mouseenter'); await settle(10);
    const card = pane.popover && pane.popover.name === 'cite' ? pane.popover.node : null;
    const cardText = card ? [card.children[0].children[0].textContent, card.children.slice(1).map(c => c.textContent)] : null;
    h.runner.stop();
    return { list, opens, cardText, text: answer.textContent };
  });

  await scenario('captions', async () => { const h = harness({}); return CAPTIONS.map(s => [s, h.runner.captionKey(s)]); });

  await scenario('targets', async () => {
    const figure = (number, page) => ({ kind: 'figure', number, page, rect: [1, 2, 3, 4] });
    const sentences = sentenceCache({ sentences: [
      { id: 1, page: 2, text: 'Figure 2: Original.', rotated: true },
      { id: 2, page: 9, text: 'Figure 2: Appendix.' }],
      figures: [figure('1', 1), figure('S1', 5), figure('E1', 6), figure('2', 9)] });
    const text = 'Supplementary **Fig. 1** and Fig. 1, **Supplementary** Fig. 1, Extended Data *Fig. 1*, 补充**图 1**。补充图1，補充材料圖1，擴展數據圖1，填充图1。Fig. 2.';
    const h = harness({ scripts: [reply(text)], logs: { [SPATH]: sentences } });
    const { answer } = await ask(h, text);
    const refs = all(answer).filter(n => n.className === 'scholium-figref');
    refs.at(-1).click(); await settle(30);
    h.runner.stop();
    return { pages: refs.map(n => n.getAttribute('data-page')), opened: h.log.readerOpened.at(-1).location };
  });

  await scenario('long', async () => {
    const h = harness(), r = h.runner, doc = h.paneDoc;
    const paragraph = doc.createElement('p'), text = 'See **Supplementary** Fig. 1 and Fig. 1. '.repeat(250);
    const get = Object.getOwnPropertyDescriptor(El.prototype, 'textContent').get;
    let chars = 0;
    Object.defineProperty(paragraph, 'textContent', { get() { const s = get.call(this); chars += s.length; return s; } });
    const figures = new Map([['figure 1', { page: 1 }], ['figure S1', { page: 2 }]]);
    r.citations.set('ATT1', { map: new Map(), figures });
    r.withCites('ATT1', () => r.inlineMarkdown(doc, paragraph, text));
    const refs = all(paragraph).filter(n => n.className === 'scholium-figref');
    return { chars, length: text.length, count: refs.length, right: refs.every((n, i) => Number(n.getAttribute('data-page')) === (i%2 ? 1 : 2)) };
  });

  // the names of figures in answers in other languages, of those that belong to a supplement, and of a thesis (图 2-3)
  await scenario('names', async () => {
    const at = { page: 5, rect: [1, 2, 3, 4] }, f = (kind, number) => ({ kind, number, ...at });
    const sentences = sentenceCache({ sentences: [{ id: 1, page: 5, text: 'A.' }], figures: ['1', '2', '3', 'S4', 'E2', '2-3'].map(n => f('figure', n)).concat([f('table', '2')]) });
    const text = 'Abb. 3, Tabelle 2, la figura 2, le tableau 2, Рис. 1, 図3, 圖 1, 그림 2, 표 2, 목표 2, Supplementary Fig. 4, Extended Data Fig. 2, Supplementary Fig. 1, 图 2-3, 图 1-3, Figs. 1–3, 通过图2, 示意图2, на рисунках 1.';
    const h = harness({ scripts: [reply(text)], logs: { [SPATH]: sentences } });
    const { answer } = await ask(h, text);
    const list = h.runner.figureList(['1', '2', '3', 'S1', 'S2', 'S4', '2-3'].map(n => f('figure', n)).concat([f('table', '2')])), named = q => h.runner.figuresNamed(q, list).map(x => x.label);
    const out = { refs: all(answer).filter(n => n.className === 'scholium-figref').map(n => n.textContent), text: answer.textContent === text,
                  asked: ['图 2-3 说明什么', '图 1-3 说明什么', 'Supplementary Fig. 4?', '补充图 4 呢', 'Fig. 2?', 'Supplementary Figs. 1 and 2', 'la figura 2 e 3', 'в таблицу 2', 'Fig. 2e'].map(named) };
    h.runner.stop();
    return out;
  });

  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios("const CAPTIONS = " + json.dumps(list(CAPTIONS), ensure_ascii=False) + ";\n" + SCENARIOS, tmp_path_factory)


def test_the_script_and_the_plugin_tell_captions_alike(facts):
    assert dict(facts["captions"]) == CAPTIONS
    for text, key in CAPTIONS.items():
        m = cli.CAPTION_RE.match(text)
        assert (" ".join(cli.named_figure(m)) if m else None) == key, text


def test_a_rotated_page_caption_precedes_an_appendix_figure_of_the_same_number(facts):
    assert facts["targets"]["opened"] == {"pageIndex": 1}


def test_supplement_and_extended_data_labels_survive_emphasis(facts):
    assert facts["targets"]["pages"] == ["5", "1", "5", "6", "5", "5", "5", "6", "2"]


def test_figure_links_do_not_read_the_whole_paragraph_at_each_label(facts):
    f = facts["long"]
    assert f["count"] == 500 and f["right"]
    assert f["chars"] <= 2 * f["length"]


def test_figures_are_named_in_other_languages_and_of_a_supplement(facts):
    f = facts["names"]
    assert f["refs"] == ["Abb. 3", "Tabelle 2", "figura 2", "tableau 2", "Рис. 1", "図3", "圖 1", "그림 2", "표 2", "Fig. 4", "Fig. 2", "图 2-3", "图 1", "Figs. 1", "图2", "рисунках 1"], \
        "not 목표 2 (a goal), nor a figure 1 of a supplement that the paper does not have"
    assert f["text"], "the text stays as it was"
    assert f["asked"] == [["Figure 2-3"], ["Figure 1", "Figure 2", "Figure 3"], ["Figure S4"], ["Figure S4"], ["Figure 2"],
                          ["Figure S1", "Figure S2"], ["Figure 2", "Figure 3"], ["Table 2"], ["Figure 2"]]


def test_a_local_image_file_is_shown_in_the_answer(facts):
    f = facts["images"]
    assert "threw" not in f, f
    title = "（点击放大）"
    assert f["shown"] == [
        ["file:///D:/Zotero/scholium/papers/ATT1/a%20b.png", "示意图", "示意图" + title, "button"],
        ["file:///" + f["folder"].lstrip("/") + "/diagram.png", "diagram.png", "diagram.png" + title, "button"],
        ["file:///D:/x/y%20z.svg", "y%20z.svg", "y%20z.svg" + title, "button"],
    ], "an absolute path (in <…> with a space), one relative to the conversation's folder, a file:/// address"
    assert f["folder"].startswith("/data/scholium/papers/ATT1/conversations/")


def test_other_images_are_not_loaded(facts):
    links = facts["images"]["links"]
    assert ["远程", "https://example.org/x.png", "https://example.org/x.png"] in links, "a web image is a link, not loaded"
    assert ["共享", None, "\\\\server\\share\\x.png"] in links, "a shared folder's file is not loaded"
    assert ["x.png", None, "file://server/share/x.png"] in links
    assert ["notes.txt", None, "D:/x/notes.txt"] in links and ["up.png", None, "../up.png"] in links
    assert ["网页", "https://example.org/x", "https://example.org/x"] in links, "a link's address may be in <…>"


def test_a_picture_opens_larger_over_the_window(facts):
    f = facts["images"]
    assert f["opened"] == {"cls": "scholium-viewer", "src": "file:///D:/Zotero/scholium/papers/ATT1/a%20b.png", "label": "示意图",
                           "bar": ["示意图", "D:\\Zotero\\scholium\\papers\\ATT1\\a b.png", ""]}
    assert f["actual"] == "scholium-viewer actual" and f["fitted"] == "scholium-viewer"
    assert f["escClosed"] == {"gone": True, "prevented": True, "listeners": 0}
    assert f["xClosed"] and f["stays"] and f["besideClosed"] and f["one"] == 1


def test_a_picture_that_cannot_be_shown_leaves_its_text(facts):
    f = facts["images"]
    assert f["missing"] == ["〔图片无法显示：示意图〕", "D:\\Zotero\\scholium\\papers\\ATT1\\a b.png"] and f["gone"] is True
    assert f["note"] == [True, False, False], "a note marks the picture's place, and does not name the file"


def test_the_papers_figures_named_in_an_answer_open_in_the_reader(facts):
    f = facts["figures"]
    assert "threw" not in f, f
    assert f["list"] == ["图 1", "Fig. 3a", "Table II", "FIGURE 1", "Figs. 3", "Table A.2", "表 A.2"], \
        "the sentence about Figure 2.4 is no caption of Figure 2; 示意图 2, 代表 2 and a link's text stay text"
    assert f["opens"] == [{"position": {"pageIndex": 4, "rects": [[53, 98, 559, 705]]}},       # where extract found it, its first place
                          {"position": {"pageIndex": 6, "rects": [[55, 100, 557, 118]]}},      # at its caption
                          {"position": {"pageIndex": 8, "rects": [[55, 600, 557, 612]]}}]
    assert f["cardText"] == ["第 7 页", ["FIG. 3. Coordinate transformation from an irregular domain."]]
    assert f["text"].endswith("不变。")
