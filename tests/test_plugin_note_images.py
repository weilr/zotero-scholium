"""A conversation saved as a note keeps its pictures: the figures an answer shows and the area a question was about, as Zotero
keeps those pasted into a note; one that cannot be had stays by its name."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const L = o => JSON.stringify(o) + '\n';
const DIR = '/data/scholium/papers/ATT1/conversations/', conv = 'chat-20261223-120000';
const FIG = '/data/scholium/papers/ATT1/figures/figure-2.png', AREA = '/data/scholium/papers/ATT1/figures/area-img1-20261223101500.png', GONE = '/data/scholium/papers/ATT1/figures/gone.png';
const ELSE = '/home/u/Pictures/photo.png';
const ANSWER = `图在这里：\n\n![Figure 2](<${FIG}>)\n\n红线在下。![没了](${GONE}) ![远](https://example.org/a.png)`;
const log = L({ type: 'scholium', subtype: 'run', agent: 'claude', user: '讲讲图 2', at: Date.now() - 9000 })
  + L({ type: 'scholium', subtype: 'prompt', text: '讲讲图 2', question: true, quote: { text: '框选的区域', page: '5', image: AREA } })
  + L({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1' })
  + L({ type: 'assistant', session_id: 'S1', message: { content: [{ type: 'text', text: ANSWER }] } })
  + L({ type: 'result', subtype: 'success', is_error: false, result: ANSWER, session_id: 'S1' })
  + L({ type: 'scholium', subtype: 'time', at: Date.now() - 1000 });
const png = (w, h) => { const b = new Uint8Array(30); b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]); new DataView(b.buffer).setUint32(16, w); new DataView(b.buffer).setUint32(20, h); return b; };
const save = async ({ readOnly = false, fails = false, second = false, group = false, text = null } = {}) => {
  const h = harness({ os: 'Linux', logs: { [DIR + conv + '.jsonl']: text === null ? log : log.split(JSON.stringify(ANSWER)).join(JSON.stringify(text)), [DIR + 'index.json']: JSON.stringify({ chat: conv, titles: {}, annotation: {} }) } });
  const htmls = [], imported = [];
  let note = null;
  h.zotero.Item = class { setNote(x) { this.html = x; htmls.push(x); } setTags() {} async saveTx() { if (second && this.id) throw Error('locked'); this.id = 77; } };
  h.zotero.Attachments = Object.assign(h.zotero.Attachments || {}, { importEmbeddedImage: async ({ blob, parentItemID }) => {
    if (fails) throw Error('disk full');
    imported.push([blob.type, blob.size, parentItemID]);
    return { key: 'IMG' + imported.length };
  } });
  if (readOnly) h.zotero.Libraries.get = () => ({ editable: true, filesEditable: false });
  h.runner.start('x');
  if (group) h.runner.groupOf = () => ({ id: 5 });
  const p = await h.pane(h.item1); await settle(60);
  const pane = p.pane();
  if (!pane.doc.defaultView.Blob) pane.doc.defaultView.Blob = Blob;
  await h.withFiles({ [FIG]: png(1280, 640), [AREA]: png(300, 200), [ELSE]: png(50, 50) }, async () => { note = await h.runner.saveAsNote(pane); await settle(40); });
  h.runner.stop();
  return { htmls, imported, note: !!note };
};
(async () => {
  const facts = { saved: await save(), readOnly: await save({ readOnly: true }), fails: await save({ fails: true }), second: await save({ second: true }),
    group: await save({ group: true, text: `![A](<${FIG}>) ![B](<${ELSE}>)` }), mine: await save({ text: `![A](<${FIG}>) ![B](<${ELSE}>) ![A2](<${FIG}>) \uE0000\uE001` }) };
  // A relative picture belongs to the conversation that was saved, even if another one opens during the read.
  for (const entry of ['conversation', 'answer']) {
    const other = 'chat-20261223-140000', path = DIR + conv + '.jsonl';
    const h = harness({ os: 'Linux', logs: { [path]: log.replaceAll(FIG, 'plot.png').replaceAll('红线在下。', '见 [#12]。'), [DIR + other + '.jsonl']: log,
      '/data/scholium/papers/ATT1/sentences.json': sentenceCache({ sentences: [{ id: 12, page: 4, text: 'Original' }] }),
      [DIR + 'index.json']: JSON.stringify({ chat: conv, titles: {}, annotation: {} }) } });
    h.zotero.Item = class { setNote(html) { this.html = html; } setTags() {} async saveTx() { this.id = 77; facts[entry] = [this.libraryID, this.parentID, this.html]; } };
    h.zotero.Attachments = { importEmbeddedImage: async () => ({ key: 'PIC' }) };
    h.runner.start('x');
    const pane = (await h.pane(h.item1)).pane(); await settle(40);
    pane.doc.defaultView.Blob = Blob;
    await h.withFiles({ [DIR + conv + '/plot.png']: png(200, 100), [DIR + other + '/plot.png']: png(400, 300) }, async () => {
      let release;
      const stat = h.io.stat;
      h.io.stat = async p => { if (p === path && !release) await new Promise(r => { release = r; }); return stat(p); };
      const button = n => String(n.className || '').split(' ').includes('note') ? n : (n.children || []).map(button).find(Boolean);
      if (entry === 'answer') button(pane.list).click();
      else { pane.more.click(); pane.popover.node.children.find(c => c.textContent === '存为笔记').click(); }
      await settle(10);
      await h.runner.openConv(pane, { key: 'ATT1', id: other });
      h.att1.parentID = h.att1.parentItemKey = 'ITEM2';   // the PDF was moved to another item
      release(); await settle(40);
    });
    h.runner.stop();
  }
  const h = harness();
  const win = { createImageBitmap: async b => { if (b === 'svg') throw Error('InvalidStateError'); return { width: 800, height: 400, close() {} }; } };
  facts.size = [];
  for (const [bytes, blob] of [[png(1280, 640)], [png(300, 200)], [png(600, 1200)], [new Uint8Array(40), 'jpeg'], [new Uint8Array(4), 'svg']]) facts.size.push(await h.runner.imageSize(bytes, blob, win));
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_the_pictures_are_the_notes_own(facts):
    first, last = facts["saved"]["htmls"]
    assert "〔图片：Figure 2〕" in first and "<img" not in first, "saved first: a picture needs its note"
    assert '<img alt="Figure 2" data-attachment-key="IMG2" width="640" height="320">' in last
    assert '<img alt="p.5 · 框选的区域" data-attachment-key="IMG1" width="300" height="200"></p></blockquote>' in last
    assert facts["saved"]["imported"] == [["image/png", 30, 77], ["image/png", 30, 77]]
    assert "〔图片：没了〕" in last and "〔图片：远〕" in last, "a file that is gone and an address on the web stay by their names"
    assert "\ue000" not in last


@pytest.mark.parametrize("entry", ["conversation", "answer"])
def test_switching_chats_during_save_keeps_the_original_picture(facts, entry):
    library, parent, html = facts[entry]
    assert (library, parent) == (1, "ITEM1")
    assert html.startswith("<h1>讲讲图 2</h1>" if entry == "answer" else "<h1>Scholium 对话：Paper ITEM1</h1>")
    assert 'href="zotero://open-pdf/library/items/ATT1?page=4"' in html
    assert '<img alt="Figure 2" data-attachment-key="PIC" width="200" height="100">' in html


def test_a_note_without_pictures_where_there_can_be_none(facts):
    for name in ("readOnly", "fails"):
        assert len(facts[name]["htmls"]) == 1 and "〔图片：Figure 2〕" in facts[name]["htmls"][0] and facts[name]["imported"] == [], name


def test_a_note_saved_without_its_pictures_is_there(facts):
    s = facts["second"]
    assert s["note"] is True and "〔图片：Figure 2〕" in s["htmls"][0], "the second save failed: the note is not reported as missing"


def test_a_groups_note_takes_only_the_plugins_pictures(facts):
    group, mine = facts["group"], facts["mine"]
    assert len(group["imported"]) == 2 and "〔图片：B〕" in group["htmls"][-1], "the area's and the figure's"
    last = mine["htmls"][-1]
    assert len(mine["imported"]) == 3 and "〔图片" not in last, "a picture shown twice is kept once"
    assert last.count('data-attachment-key="IMG2"') == 2 and "\ue0000\ue001" in last, "the text's own characters are no mark"


def test_a_pictures_size(facts):
    assert facts["size"] == [{"width": 640, "height": 320}, {"width": 300, "height": 200}, {"width": 240, "height": 480}, {"width": 640, "height": 320}, {}], "a JPEG's from the window, also under a PNG's name"
