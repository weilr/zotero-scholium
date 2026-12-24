"""A follow-up on an annotation names entries as the user sees them, "the one on page 5": the prompt says which entries of the
configuration, which has the numbers of their sentences only, are on which page."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
(async () => {
  const facts = {};
  const map = new Map([[6, { page: 1 }], [7, { page: 1 }], [17, { page: 2 }], [18, { page: 2 }], [31, { page: 12 }], [3, { page: 1 }], [22, { page: 2 }]]);
  const at = (opts = {}) => {
    const h = harness(opts), r = h.runner;
    r.loadCitations = async () => ({ map });
    return { h, r, job: { att: h.att1, conv: 'annotate-codex-1', path: 'C:/p.pdf', say: '第 2 页那条译文改短', own: 9 } };
  };
  const files = (h, r, set, more = {}) => {
    const dir = r.outDir('ATT1');
    h.log.writes[dir + '/config-annotate-codex-1.json'] = typeof set === 'string' ? set : JSON.stringify(set);
    for (const [n, s] of Object.entries(more)) h.log.writes[dir + '/' + n] = JSON.stringify(s);
  };
  {
    const { h, r, job } = at();
    files(h, r, { highlights: [{ id: 6, core: true }, { ids: [17, 18] }, { id: 31 }, { page: 12, text: 'A sentence given by its text and page' }, { id: 7 }],
                  summaries: [{ id: 3, text: '…' }, { id: 22, text: '…' }, { page: 1, place: 'top', text: '全文总结' }] });
    facts.zh = await r.entriesByPage(job);
    job.byPage = facts.zh; facts.prompt = r.followUpPrompt(job);
    // a comma the agent left behind the last entry; the parts of a long paper's set
    files(h, r, '{"highlights": [{"id": 6},]}'); facts.slip = await r.entriesByPage(job);
    files(h, r, { parts: ['config-annotate-codex-1-1.json', '../x.json'] }, { 'config-annotate-codex-1-1.json': { highlights: [{ id: 7 }], summaries: [{ id: 22 }] } });
    facts.parts = await r.entriesByPage(job);
    // written from another conversation's configuration
    files(h, r, {}, { 'config-other.json': { highlights: [{ id: 31 }] } });
    facts.applied = await r.entriesByPage(Object.assign({}, job, { applied: { config: r.outDir('ATT1') + '/config-other.json' } }));
    // highlights the user deleted meanwhile; a frame by its figure's number; another PDF's configuration; no index of this PDF
    map.set(6, { page: 1, text: 'The method improves the result on every benchmark.' }); map.set(7, { page: 1, text: 'Another sentence of an earlier session.' }); map.set(17, { page: 2, text: 'A third one that goes on over the page.' });
    h.att1.getAnnotations = () => ['The method improves the result on every bench-\nmark.', 'A third one that goes on'].map((annotationText, i) => ({ key: 'K' + i, annotationType: 'highlight', annotationText, hasTag: t => t === 'zotero-scholium', getTags: () => [{ tag: 'zotero-scholium' }], isAnnotation: () => true }));
    files(h, r, { highlights: [{ id: 6 }, { id: 7 }, { id: 17 }], regions: [{ figure: 2 }, { page: 2, table: 1 }] }); facts.gone = await r.entriesByPage(job);
    files(h, r, { attachment_key: 'OTHER', highlights: [{ id: 6 }] }); facts.other = await r.entriesByPage(job);
    r.loadCitations = async () => undefined; files(h, r, { highlights: [{ id: 6 }, { page: 1, text: 'x' }] }); facts.noIndex = await r.entriesByPage(job);
    r.loadCitations = async () => ({ map });
    files(h, r, { highlights: [] }); facts.empty = await r.entriesByPage(job);
    files(h, r, 'not json'); facts.broken = await r.entriesByPage(job);
    h.runner.stop();
  }
  {
    const { h, r, job } = at({ locale: 'en-US' });
    files(h, r, { highlights: [{ id: 6 }, { id: 17 }], summaries: [{ id: 22 }] });
    facts.en = await r.entriesByPage(job);
    h.runner.stop();
  }
  process.stdout.write(JSON.stringify(facts)); process.exit(0);
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_the_entries_are_told_by_their_page(facts):
    said = facts["zh"]
    assert "p.1 高亮 6、7，页边批注 3、“全文总结”；p.2 高亮 17–18，页边批注 22；p.12 高亮 31、“A sentence given by its”。" in said
    assert "用户说第几页、最后一页的某一条时，以这里为准。" in said and said in facts["prompt"]


def test_in_english(facts):
    assert "p.1 highlights 6; p.2 highlights 17, margin notes 22. Go by these" in facts["en"]


def test_a_slip_parts_and_another_configuration(facts):
    assert "p.1 高亮 6。" in facts["slip"] and "config-other.json" in facts["applied"] and "p.12 高亮 31。" in facts["applied"]
    assert "p.1 高亮 7；p.2 页边批注 22。" in facts["parts"]


def test_highlights_the_user_deleted_are_named_apart(facts):
    assert "p.1 高亮 6、7；p.2 高亮 17，图框 “Table 1”。其中高亮 7 现在不在 Zotero 里（用户删掉了，或没有写入），不算在内。" in facts["gone"]


def test_nothing_is_said_when_nothing_is_known(facts):
    """Nor when only some of the pages are, or the configuration is another PDF's."""
    assert [facts[k] for k in ("empty", "broken", "other", "noIndex")] == [None] * 4
