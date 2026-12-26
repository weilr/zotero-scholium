"""Citations and figure links belong to the PDF an answer used, even if its attachment key stays the same."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const PDF = 'D:/Zotero/storage/ATT1/paper.pdf', OUT = '/data/scholium/papers/ATT1/';
const put = (h, pdf, page) => {
  const text = '1 | Figure 1: ' + pdf + '\n';
  h.log.writes[PDF] = pdf;
  h.log.writes[OUT + 'sentences.txt'] = text;
  h.log.writes[OUT + 'sentences.json'] = sentenceCache({ pdf_sha256: sha256(pdf), text_sha256: sha256(text),
    sentences: [{ id: 1, text: 'Figure 1: ' + pdf, page, rects: [[1, 2, 3, 4]] }] });
  h.log.mtimes[OUT + 'sentences.json'] = ++h.log.clock;
};
const reply = text => [ev({ type: 'system', subtype: 'init', model: 'claude-opus-5-5', session_id: 'S1' }), said(text),
                       ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: 'S1' })];
const ask = async (pane, say) => { pane.input.type(say); pane.send.click(); await settle(600); };
const all = node => [node, ...(node.children || []).flatMap(all)];
const links = node => all(node).filter(n => ['scholium-cite', 'scholium-figref'].includes(n.className));
(async () => {
  const picture = ' ![Graph](<' + OUT + 'figures/figure-1.png>)';
  const h = harness({ os: 'Linux', claudeAt: '/home/u/.local/bin/claude',
                      scripts: [reply('Old [#1] and Figure 1.' + picture + ' ![Chart](chart.png)'), reply('New [#1] and Figure 1.' + picture)] });
  const r = h.runner, facts = {};
  put(h, 'old', 2);
  r.start('x');
  const pane = (await h.pane(h.item1)).pane(); await settle(60);
  await ask(pane, 'First question');
  const [chip, figure] = links(pane.list);
  const graph = () => all(pane.list).find(n => n.className === 'scholium-image' && n.getAttribute('alt') === 'Graph');
  const originalSrc = graph().getAttribute('src');
  const opened = () => h.log.readerOpened.splice(0).map(o => o.location.position.pageIndex + 1);
  chip.click(); figure.click(); await settle(60);
  facts.original = opened();
  // Same file name, size and timestamp. An open card and both links still refer to the earlier file.
  chip.fire('mouseenter');
  const locate = pane.popover.node.children[0].children[1];
  h.log.writes[PDF] = 'new';
  locate.click(); chip.click(); key(figure, { key: 'Enter' }); await settle(60);
  facts.stale = opened();
  facts.notice = pane.said?.text;
  // A new extraction reuses the same sentence and figure numbers for different content.
  put(h, 'new', 9);
  await ask(pane, 'Another question');
  facts.followUp = h.log.stdin[1];
  const pages = () => pane.list.children.map(row => links(row).map(link => Number(link.getAttribute('data-page'))));
  facts.live = pages();
  r.lastEntries.clear();
  await r.showConversation(pane); await settle(60);
  facts.reopened = pages();
  facts.pictures = pane.list.children.map(row => all(row).filter(n => n.className === 'scholium-image').map(n => n.getAttribute('alt')));
  const currentSrc = graph().getAttribute('src');
  r.openImageViewer = (_, image) => { facts.viewer = image; };
  graph().click();
  facts.src = [originalSrc, currentSrc];
  r.embedImages = async (_, images) => { facts.embedded = images.map(i => i.label); facts.noteImage = images.at(-1).path; return false; };
  h.zotero.Item = class { setNote(x) { facts.html = x; } setTags() {} async saveTx() {} };
  await r.saveAsNote(pane);
  // A steer and a continuation still belong to the original run. Older logs have no PDF hash.
  const entry = (subtype, props) => r.entries({ type: 'scholium', subtype, ...props });
  const answer = { kind: 'text', text: 'See [#1] and Figure 1.' };
  r.renderTranscript(pane, [
    ...entry('run', { user: 'Old', pdfHash: sha256('old') }), ...entry('prompt', { text: 'Old' }), answer,
    ...entry('steer', { text: 'More' }), answer, ...entry('run', { user: null }), answer,
    ...entry('run', { user: 'Legacy' }), ...entry('prompt', { text: 'Legacy' }), answer,
  ], false);
  facts.continued = pages();
  // A job waiting for a free slot may still have the path from before the attachment was relinked.
  r.pumpHeld = true;
  await r.send(h.att1, 'After relinking');
  const moved = '/other/paper.pdf';
  h.att1.getFilePathAsync = async () => moved;
  h.log.writes[moved] = 'new';
  h.log.writes[PDF] = 'old';
  r.pumpHeld = false; r.pump(); await settle(600);
  facts.queued = { path: JSON.parse(h.log.writes[OUT + 'paper.json']).pdf, sent: h.log.stdin.length,
                   pdf: r.runsOf(pane.entries).at(-1).pdfHash === sha256('new') };
  r.stop();
  // Another view may have already picked up the new index when this one is shown again.
  const other = harness({ scripts: [reply('First [#1]'), reply('Second [#1]'), reply('Third [#1]')] });
  put(other, 'same', 2);
  other.runner.start('x');
  const view = (await other.pane(other.item1)).pane(); await settle(60);
  const visible = () => links(view.list).map(n => Number(n.getAttribute('data-page')));
  await ask(view, 'One'); await ask(view, 'Two');
  put(other, 'same', 3);
  await other.runner.loadCitations('ATT1', 1, PDF);
  await other.runner.showConversation(view);
  facts.reindexed = visible();
  put(other, 'same', 4);
  await other.runner.loadCitations('ATT1', 1, PDF);
  await ask(view, 'Three');
  facts.beforeFollowUp = visible();
  other.runner.stop();
  // The display limit can leave the oldest answer without the run and prompt that identify its PDF.
  for (const [name, pdf, papers] of [['older', 'old', []], ['same', 'new', []], ['comparison', 'new', [{ key: 'ATT2' }]]]) {
    const t = harness(), a = t.runner, id = 'chat-limit', key = 'ATT1';
    const turn = (user, source, refs) => [
      ev({ type: 'scholium', subtype: 'run', user, pdfHash: sha256(source) }),
      ev({ type: 'scholium', subtype: 'prompt', text: user, papers: refs }),
      said(user + ' [#1] Figure 1.'), ev({ type: 'result', subtype: 'success', result: user }),
    ].join('');
    put(t, 'new', 5);
    a.start('x');
    const path = a.convPath(key, id);
    t.log.writes[path] = turn('first', pdf, papers) + turn('second', 'new', []);
    const v = (await t.pane(t.item1)).pane(); await settle(100);
    const count = () => v.list.children.map(row => links(row).length);
    const initial = count();
    v.live = true;
    a.MAX_ENTRIES = 5;
    a.appendEntries({ key, conv: id, kind: 'chat', entries: v.entries }, [{ kind: 'time', at: 123 }]);
    const clipped = count();
    a.MAX_ENTRIES = 4; a.parsedLogs.clear();
    await a.showConversation(v);
    facts['limit_' + name] = [initial, clipped, count(), v.entries.length];
    a.stop();
  }
  // A reader or another chat finishes loading the new index while an older PDF read is still outstanding.
  for (const result of ['old', 'mismatch', 'missing']) {
    const t = harness({}), a = t.runner, digest = t.io.computeHexDigest;
    let release;
    put(t, 'old', 2);
    t.io.computeHexDigest = async (path, algo) => {
      t.io.computeHexDigest = digest;
      const old = await digest(path, algo);
      await new Promise(ok => { release = ok; });
      if (result === 'missing') throw Error('gone');
      return result === 'old' ? old : digest(path, algo);
    };
    const reading = a.loadCitations('ATT1', 1, PDF); await settle(30);
    put(t, 'new', 7);
    await a.loadCitations('ATT1', 1, PDF);
    release(); await reading;
    facts[result] = a.citations.get('ATT1')?.map.get(1)?.page || null;
  }
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_clicks_on_visible_links_recheck_the_pdf(facts):
    assert facts["original"] == [2, 2]
    assert facts["stale"] == []
    assert "原 PDF" in facts["notice"]


def test_old_answers_cannot_cite_the_replacements_sentences_or_figures(facts):
    assert facts["reopened"] == facts["live"] == [[], [9, 9]]
    assert "忽略之前的原文和句子编号" in facts["followUp"] and "/ATT1/sentences.txt" in facts["followUp"]


def test_another_view_reloading_the_index_invalidates_all_the_visible_citations(facts):
    assert facts["reindexed"] == [3, 3]
    assert facts["beforeFollowUp"] == [4, 4, 4]


@pytest.mark.parametrize("name,links", [("older", 0), ("same", 2), ("comparison", 1)])
def test_clipping_a_prompt_keeps_its_answers_pdf_and_comparison_scope(facts, name, links):
    assert facts["limit_" + name] == [[links, 2], [links, 2], [links, 2], 4]


def test_saved_note_links_only_the_matching_answers(facts):
    old, new = facts["html"].split("Another question")
    assert "Old" in old and "Figure 1" in old and "open-pdf" not in old
    assert new.count("zotero://open-pdf/library/items/ATT1?page=9") == 2


def test_only_the_new_answer_uses_the_replaced_figure_file(facts):
    assert facts["pictures"] == [["Chart"], ["Graph"]]
    assert facts["embedded"] == ["Chart", "Graph"]


def test_the_viewer_and_chat_refresh_a_replaced_image_without_changing_its_file_path(facts):
    original, current = facts["src"]
    assert original != current
    assert facts["viewer"]["url"] == current
    assert facts["viewer"]["path"] == facts["noteImage"] == "/data/scholium/papers/ATT1/figures/figure-1.png"


def test_a_waiting_message_reads_the_relinked_file(facts):
    assert facts["queued"] == {"path": "/other/paper.pdf", "sent": 3, "pdf": True}


@pytest.mark.parametrize("result", ["old", "mismatch", "missing"])
def test_an_older_read_cannot_replace_or_clear_a_new_index(facts, result):
    assert facts[result] == 7


def test_steers_and_continuations_keep_the_pdf_and_legacy_answers_still_link(facts):
    assert facts["continued"] == [[], [], [], [9, 9]]
