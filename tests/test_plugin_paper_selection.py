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

  // An edit restores the queued selection, but must not replace a different draft or quoted image.
  const area = '/data/scholium/papers/ATT1/figures/area-1.png';
  for (const change of ['empty', 'papers', 'image', 'same']) {
    const k = harness({ script: [SCRIPT[0], 'WAIT'] }), s = k.runner;
    s.start('x');
    const p = (await k.pane(k.item1)).pane(); await settle(60);
    s.takePapers(p, [second], 'ATT1');
    p.input.type('Compare'); p.send.click(); await settle(500);
    const quote = s.quoteOf({ text: 'Area', page: 1, image: area });
    s.setQuote(p, quote);
    p.input.type('About this figure'); p.send.click(); await settle(200);
    const row = s.queue.find(j => j.qid);
    if (change === 'papers' || change === 'empty') p.paperDrops[0].click();
    if (change === 'papers' || change === 'same') { s.setQuote(p, { ...quote }); p.input.type('Draft'); }
    if (change === 'image') s.setQuote(p, { ...quote, image: area.replace('1.png', '2.png') });
    s.editQueued(p, row.qid);
    facts[change] = { box: p.input.value, papers: p.paperDrops.length, image: p.quote?.image,
                      queued: s.queue.includes(row), hint: !!p.said?.text };
    if (change === 'empty') {
      p.send.click(); await settle(200);
      facts.resent = s.queue.map(j => [j.say, j.papers.map(ref => ref.key), j.quote.image]);
    }
    s.cancel(); await settle(60); s.stop();
  }

  // Dropping the last chip is a choice too. Keep it when returning to the item, only in that conversation.
  {
    const k = harness(), s = k.runner;
    s.start('x');
    let p = (await k.pane(k.item1)).pane(); await settle(60);
    const { body, doc } = p;
    const show = async item => { s.renderPane(doc, body, item); await settle(100); return s.panes.get(body); };
    const compare = async label => {
      s.takePapers(p, [second], 'ATT1'); await s.showConversation(p); await settle(60);
      p.input.type(label); p.send.click(); await settle(500);
      return p.shownConv;
    };
    const first = await compare('Earlier comparison');
    p.newChat.click(); await settle(100);
    await compare('New comparison');
    p.paperDrops[0].click(); p.input.type('Just the first');
    await show(k.item2); p = await show(k.item1);
    facts.returned = [p.input.value, p.others.length];
    await show(k.item2); await s.chooseConv('ATT1', first); p = await show(k.item1);
    facts.other = [p.input.value, p.others.map(ref => ref.key)];
    s.stop();
  }

  // The item stays open. Each conversation has its own selection, including a quoted area.
  for (const active of [false, true]) {
    const k = harness({ prefs: { 'extensions.scholium.maxRuns': 2 }, scripts: [SCRIPT, active ? [SCRIPT[0], 'WAIT'] : SCRIPT, SCRIPT] }), s = k.runner;
    s.start('x');
    const p = (await k.pane(k.item1)).pane(); await settle(60);
    const choose = async id => { await s.chooseConv('ATT1', id); await s.showConversation(p); await settle(100); };
    const box = () => [p.input.value, p.others.map(ref => ref.key), p.quote?.image || p.quote?.text || null];
    s.takePapers(p, [second], 'ATT1'); await s.showConversation(p);
    p.input.type('Compare'); p.send.click(); await settle(500);
    const a = p.shownConv;
    p.paperDrops[0].click();
    s.setQuote(p, { text: 'Area', page: '3', image: area });
    p.input.type('Only A');
    p.newChat.click(); await settle(120);
    const blank = box();
    p.input.type('Next chat'); p.send.click(); await settle(500);
    const b = p.shownConv;
    s.setQuote(p, { text: 'Other passage', page: '4' }); p.input.type('Draft B');
    await choose(a); const first = box();
    await choose(b); const other = box();
    await choose(a); p.send.click(); await settle(500);
    const last = convLines(k, 'ATT1', 0).filter(l => l.subtype === 'prompt').at(-1);
    facts['switch' + active] = { blank, first, other, sent: [last?.text, last?.papers, last?.quote?.image] };
    if (active) { s.cancel(); await settle(60); }
    s.stop();
  }

  // A comparison opened from the library has a fresh box. The earlier chat keeps its own passage.
  {
    const k = harness(), s = k.runner;
    s.start('x');
    const p = (await k.pane(k.item1)).pane(); await settle(60);
    p.input.type('One'); p.send.click(); await settle(500);
    const a = p.shownConv;
    s.setQuote(p, { text: 'First passage', page: '1' }); p.input.type('Draft');
    await s.askPapers(k.paneWin, [k.item1, k.item2]); await settle(100);
    facts.newPair = [p.others.length, p.input.value, p.quote?.text];
    await s.openConv(p, { key: 'ATT1', id: a }); await settle(100);
    facts.beforePair = [p.others.length, p.input.value, p.quote?.text];
    s.stop();
  }

  // The attachment lookup may finish after a change of chat, also before a first message has a conversation id.
  for (const fresh of [false, true]) {
    const k = harness(), s = k.runner;
    s.start('x');
    const p = (await k.pane(k.item1)).pane(); await settle(60);
    p.input.type('One'); p.send.click(); await settle(500);
    const a = p.shownConv;
    p.newChat.click(); await settle(100);
    if (!fresh) { p.input.type('Two'); p.send.click(); await settle(500); }
    const b = p.shownConv;
    const resolve = s.resolve;
    let resume;
    const hold = new Promise(done => { resume = done; });
    s.resolve = async item => { await hold; return resolve.call(s, item); };
    s.setQuote(p, { text: 'Quoted once', page: '2' });
    p.input.type('Quote question'); p.send.click(); await settle(60);
    await s.openConv(p, { key: 'ATT1', id: a }); await settle(90);
    resume(); await settle(700);
    const stays = p.shownConv === a;
    const questions = [0, 1].map(i => convLines(k, 'ATT1', i).filter(l => l.subtype === 'prompt').map(l => [l.text, l.quote?.text]));
    if (fresh) { p.newChat.click(); await settle(100); }
    else await s.openConv(p, { key: 'ATT1', id: b });
    facts['late' + fresh] = { stays, questions, box: [p.input.value, p.quote?.text] };
    s.stop();
  }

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


def test_edit_queued_restores_its_papers_and_quoted_image(facts):
    area = "/data/scholium/papers/ATT1/figures/area-1.png"
    assert facts["empty"] == {"box": "About this figure", "papers": 1, "image": area, "queued": False, "hint": False}
    assert facts["resent"] == [["About this figure", ["ATT2"], area]]
    assert facts["same"] == {**facts["empty"], "box": "About this figure\n\nDraft"}


def test_edit_queued_keeps_a_conflicting_draft_and_the_queued_message(facts):
    area = "/data/scholium/papers/ATT1/figures/area-"
    assert facts["papers"] == {"box": "Draft", "papers": 0, "image": area + "1.png", "queued": True, "hint": True}
    assert facts["image"] == {"box": "", "papers": 1, "image": area + "2.png", "queued": True, "hint": True}


def test_leaving_a_paper_keeps_the_last_removal_in_its_own_conversation(facts):
    assert facts["returned"] == ["Just the first", 0]
    assert facts["other"] == ["", ["ATT2"]]


@pytest.mark.parametrize("active", ["true", "false"])
def test_switching_chats_keeps_each_drafts_quote_and_papers(facts, active):
    got = facts["switch" + active]
    area = "/data/scholium/papers/ATT1/figures/area-1.png"
    assert got["blank"] == ["", [], None]
    assert got["first"] == ["Only A", [], area]
    assert got["other"] == ["Draft B", [], "Other passage"]
    assert got["sent"] == ["Only A", [], area]


def test_starting_a_comparison_leaves_the_old_chats_quote_alone(facts):
    assert facts["newPair"] == [1, "", None]
    assert facts["beforePair"] == [0, "Draft", "First passage"]


@pytest.mark.parametrize("fresh", ["true", "false"])
def test_a_delayed_send_uses_the_original_chat_and_consumes_its_quote_once(facts, fresh):
    got = facts["late" + fresh]
    second = [] if fresh == "true" else [["Two", None]]
    assert got["questions"] == [[["One", None]], second + [["Quote question", "Quoted once"]]]
    assert got["stays"] and got["box"] == ["", None]


def test_saving_all_turns_links_only_unambiguous_figures(facts):
    link = '<a href="zotero://open-pdf/library/items/ATT1?page=2">'
    assert f"Other Figure 1 and primary [{link}p.2</a>]" in facts["note"]
    assert f"Primary {link}Figure 1</a>" in facts["note"]
