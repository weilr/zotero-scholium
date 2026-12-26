"""A turn's papers when steering Codex and when saving the conversation as a note."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
(async () => {
  const h = harness({ prefs: { 'extensions.scholium.agent': 'codex', 'extensions.scholium.followUpMode': 'steer' },
                      codex: { scripts: [[codexNote('turn/started', { threadId: 'T1', turn: { id: 'TURN' } }), 'WAIT']] } });
  const r = h.runner, facts = {};
  r.start('x');
  const pane = (await h.pane(h.item1)).pane(); await settle(60);
  const second = { library: 1, key: 'ATT2', title: 'Paper ITEM2' };
  r.takePapers(pane, [second], 'ATT1');
  pane.input.type('Compare both'); pane.send.click(); await settle(400);
  const send = async (say, invert = false) => {
    pane.input.type(say); r.sendFromPane(pane, invert); await settle(100);
  };
  await send('Both again');
  await send('Queued with both', true);
  const both = r.queue.find(j => j.qid);
  const can = patch => r.steerable(pane, { ...both, ...patch });
  facts.match = [can({ papers: [{ ...second, title: 'Renamed' }] }), can({ papers: [{ ...second, key: 'ATT3' }] }),
                 can({ papers: [{ ...second, library: 2 }] }), can({ conv: 'another-chat' })];
  pane.input.type('One only');
  pane.paperDrops[0].click();
  facts.tip = pane.send.title;
  pane.send.click(); await settle(100);
  // The row still goes with its own selection even though the box now shows only one paper.
  await r.steerQueued(pane, both.qid);
  const one = r.queue.find(j => j.qid);
  if (one) {
    facts.can = r.steerable(pane, one);
    await r.steerQueued(pane, one.qid);
  }
  facts.steers = h.log.steers.map(s => s.input[0].text);
  facts.queue = r.queue.map(j => [j.say, j.papers]);
  h.runner.cancel(); await settle(100);
  r.stop();

  const g = harness(), runner = g.runner;
  const map = new Map([[1, { page: 2, text: 'Figure 1: Method.' }]]);
  runner.citations.set('ATT1', { map, figures: runner.paperFigures([], map) });
  const entries = [
    { kind: 'prompt', text: 'Compare', multi: true }, { kind: 'text', text: 'Other Figure 1 and primary [#1]' },
    { kind: 'prompt', text: 'Only the first', multi: false }, { kind: 'text', text: 'Primary Figure 1' },
  ];
  facts.note = runner.withCites('ATT1', () => runner.noteHtml(g.paneDoc, 'Title', entries, { pdf: runner.pdfAddress(g.att1) }));
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_steer_requires_the_same_papers_for_the_box_and_each_queued_row(facts):
    assert facts["match"] == [True, False, False, False]
    assert facts["steers"] == ["Both again", "Queued with both"]
    assert facts["queue"] == [["One only", []]]
    assert facts["can"] is False and facts["tip"] == "排队"


def test_saving_all_turns_links_only_unambiguous_figures(facts):
    link = '<a href="zotero://open-pdf/library/items/ATT1?page=2">'
    assert f"Other Figure 1 and primary [{link}p.2</a>]" in facts["note"]
    assert f"Primary {link}Figure 1</a>" in facts["note"]
