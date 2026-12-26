"""An edit that waits for a free slot can fail before its replacement reaches the agent."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
(async () => {
  const turn = user => ev({ type: 'scholium', subtype: 'run', agent: 'claude', user })
    + ev({ type: 'scholium', subtype: 'prompt', text: user, question: true })
    + said('Answer ' + user) + ev({ type: 'result', subtype: 'success', is_error: false });
  const original = turn('First') + turn('Second'), facts = {};
  const submit = async (r, p) => {
    r.startEdit(p, r.runsOf(p.entries)[0], p.list.children[0].children.find(n => n.promptDrawn));
    p.editing.input.type('Revised');
    p.editing.box.children.at(-1).children[1].click(); await settle(150);
  };
  // If the program is missing, a preview must not mask the saved conversation until the next restart.
  {
    const h = harness({ logs: { [CONV1]: original }, claudeExists: false }), r = h.runner;
    r.start('x');
    const p = (await h.pane(h.item1)).pane(); await settle(80);
    const conv = p.shownConv, questions = () => r.runsOf(p.entries).map(x => x.prompt?.text);
    await submit(r, p); await settle(200);
    const after = questions();
    await r.newChat(p);
    await r.openConv(p, { key: 'ATT1', id: conv }); await settle(120);
    facts.missing = { after, back: questions(), draft: p.input.value, intact: h.log.writes[CONV1] === original };
    r.stop();
  }
  // A redraw can show Undo while attachment lookup is still keeping the edit out of the queue.
  for (const mode of ['undoBeforeQueue', 'quitBeforeQueue', 'updateBeforeQueue']) {
    const h = harness({ logs: { [CONV1]: original } }), r = h.runner, resolve = r.resolve;
    r.start('x');
    const p = (await h.pane(h.item1)).pane(); await settle(80);
    const key = r.unsentKey(p);
    let release;
    r.resolve = async item => { r.resolve = resolve; await new Promise(done => { release = done; }); return resolve.call(r, item); };
    await submit(r, p);
    if (mode === 'undoBeforeQueue') {
      await r.showConversation(p);
      p.list.children.find(n => n.className === 'scholium-undo').children.at(-1).click();
    } else {
      p.input.type('Later draft');
      r.stop(mode === 'updateBeforeQueue');
    }
    await settle(100);
    const draft = JSON.parse(h.log.writes['/data/scholium/drafts.json'] || '{}')[key]?.text;
    release(); await settle(500);
    facts[mode] = { intact: h.log.writes[CONV1] === original, sent: h.log.stdin.length, draft };
    if (!r.stopped) r.stop();
  }
  for (const mode of ['prompt', 'write', 'changed', 'update', 'away']) {
    let h = harness({ logs: { [CONV1]: original }, scripts: [['HOLD', ...SCRIPT], SCRIPT],
      failLogWrites: (path, text) => path === CONV1 && text.includes('Revised')
        && (mode === 'write' || mode === 'away' || (mode === 'prompt' && text.includes('"subtype":"prompt"'))) });
    let r = h.runner;
    r.start('x');
    await r.send(h.item2, 'Busy'); await settle(250);
    const p = (await h.pane(h.item1)).pane(); await settle(80);
    const key = r.unsentKey(p);
    if (mode === 'away') {
      p.input.type('Item draft');
      (await h.pane(h.att1)).pane().input.type('PDF draft');
    }
    await submit(r, p);
    const f = facts[mode] = { waiting: r.queue.some(j => j.edited) && h.log.writes[CONV1] === original };
    if (mode === 'away') await r.newChat(p);
    else if (mode !== 'prompt') { p.input.type('Dependent'); p.send.click(); await settle(100); }
    const expected = original + (mode === 'changed' ? turn('Elsewhere') : '');
    if (mode === 'changed') h.log.writes[CONV1] = expected;
    if (mode === 'update') {
      // The new copy has the queue preference but cannot recover the previous copy's in-memory preview.
      r.stop(true); await settle(100);
      h = harness({ logs: ours(h), prefs: Object.fromEntries(h.store) });
      r = h.runner;
      r.start('x', true);
    } else h.log.release();
    await settle(800);
    f.intact = h.log.writes[CONV1] === expected;
    f.sent = h.log.stdin.some(text => text.includes('Dependent') || text.includes('Revised'));
    f.held = r.queue.some(j => j.say === 'Dependent' && r.isHeld(j));
    r.stop(); await settle(100);
    const drafts = JSON.parse(h.log.writes['/data/scholium/drafts.json'] || '{}');
    f.item = drafts[key]?.text;
    f.pdf = drafts[key.replace('/ITEM1/', '/ATT1/')]?.text;
  }
  // The old copy has started the replacement write, but hasn't received its result when Zotero stops it.
  for (const mode of ['quit', 'early', 'earlyFail', 'undo']) {
    const h = harness({ logs: { [CONV1]: original } }), r = h.runner, write = h.io.writeUTF8;
    let release;
    h.io.writeUTF8 = async (path, text, options) => {
      if (path === CONV1 && options?.tmpPath && text.includes('Revised')) {
        await new Promise(done => { release = done; });
        if (mode === 'quit' || mode === 'earlyFail') throw Error('NotWritableError');
      }
      return write(path, text, options);
    };
    r.start('x');
    const p = (await h.pane(h.item1)).pane(); await settle(80);
    await submit(r, p);
    p.input.type('Later draft');
    const next = harness(), s = next.runner;
    next.log.writes = h.log.writes;
    next.log.mtimes = h.log.mtimes;
    if (mode !== 'quit') {
      // The two plugin copies share Zotero, the queue preference and the same files.
      next.zotero.Prefs = h.zotero.Prefs;
      next.zotero.ScholiumPendingLogs = r.pendingLogs;
      Object.defineProperty(next.zotero, 'ScholiumPendingEdits', {
        configurable: true, get: () => h.zotero.ScholiumPendingEdits,
      });
      s.start('x', true); await settle(100);
      h.zotero.ScholiumLogWriter = s;
    }
    const undo = mode === 'undo' && r.undoReplace('ATT1/' + p.shownConv);
    r.stop(mode !== 'quit'); await settle(300);
    const f = facts[mode] = { early: next.log.stdin.length };
    release(); await undo; await settle(800);
    if (mode === 'quit') s.start('x');
    else next.fire();
    await settle(500);
    const back = (await next.pane(next.item1)).pane(); await settle(100);
    f.sent = next.log.stdin.length;
    f.users = convLines(next).filter(l => l.subtype === 'prompt').map(l => l.text);
    f.drafts = back.input.value.split('\n\n').sort();
    f.answered = convLines(next).some(l => l.type === 'result' && l.result);
    s.stop();
  }
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_failed_prompt_write_keeps_the_original_turns_and_edit(facts):
    f = facts["prompt"]
    assert f["waiting"] and f["intact"] and not f["sent"]
    assert f["item"] == "Revised"


def test_missing_program_keeps_original_chat_visible_after_an_edit(facts):
    f = facts["missing"]
    assert f["intact"] and f["draft"] == "Revised"
    assert f["after"] == f["back"] == ["First", "Second"]


def test_undo_before_enqueue_cannot_send_the_edit_after_attachment_lookup(facts):
    assert facts["undoBeforeQueue"] == {"intact": True, "sent": 0}


@pytest.mark.parametrize("mode", ["quitBeforeQueue", "updateBeforeQueue"])
def test_stop_before_enqueue_saves_the_revision_without_waiting_for_attachment_lookup(facts, mode):
    f = facts[mode]
    assert f["intact"] and not f["sent"]
    assert sorted(f["draft"].split("\n\n")) == ["Later draft", "Revised"]


@pytest.mark.parametrize("mode", ["write", "changed", "update"])
def test_failed_edit_holds_followups_instead_of_sending_them_to_the_old_chat(facts, mode):
    f = facts[mode]
    assert f["waiting"] and f["held"] and not f["sent"] and f["intact"]


def test_failed_edit_after_switch_keeps_both_drafts_and_the_revision(facts):
    f = facts["away"]
    assert f["waiting"] and f["intact"] and not f["sent"]
    assert sorted(f["item"].split("\n\n")) == ["Item draft", "Revised"]
    assert f["pdf"] == "PDF draft"


def test_quit_during_a_failed_replacement_keeps_the_revision_and_a_later_draft(facts):
    f = facts["quit"]
    assert f["users"] == ["First", "Second"] and f["sent"] == 0
    assert f["drafts"] == ["Later draft", "Revised"]


@pytest.mark.parametrize("mode", ["early", "earlyFail", "undo"])
def test_update_never_sends_a_pending_edit_as_an_extra_turn(facts, mode):
    f = facts[mode]
    assert f["early"] == 0
    if mode == "undo" or (mode == "earlyFail" and not f["sent"]):
        assert f["users"] == ["First", "Second"] and not f["sent"]
        assert f["drafts"] == (["Later draft"] if mode == "undo" else ["Later draft", "Revised"])
    else:
        assert f["users"] == ["Revised"] and f["sent"] == 1 and f["answered"]
        assert f["drafts"] == ["Later draft"]
