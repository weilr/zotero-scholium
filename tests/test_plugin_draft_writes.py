"""Draft persistence with slow I/O, a locked file and an update's late read."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const path = '/data/scholium/drafts.json';
const disk = h => Object.values(JSON.parse(h.log.writes[path] || '{}')).map(d => d.text).sort();
const start = async h => {
  h.runner.DRAFTS_SAVE_MS = 1200;   // the harness advances these timers explicitly
  h.runner.start('x');
  const p = await h.pane(h.item1); await settle(80);
  return p.pane().input;
};
(async () => {
  const facts = {};
  for (const close of [false, true]) {
    const h = harness(), input = await start(h), write = h.io.writeUTF8;
    let release;
    h.io.writeUTF8 = async (p, t, opt) => {
      if (p === path && t.includes('older draft')) await new Promise(ok => { release = ok; });
      return write(p, t, opt);
    };
    input.type('older draft'); h.fire(); await settle(30);
    input.type('latest draft');
    if (close) h.runner.stop(); else h.fire();
    await settle(30);
    release(); await settle(60);
    facts[close ? 'close' : 'typing'] = disk(h);
    if (!close) h.runner.stop();
  }
  {
    const h = harness(), input = await start(h), write = h.io.writeUTF8;
    let locked = true;
    h.io.writeUTF8 = async (p, t, opt) => {
      if (p === path && locked) throw Error('temporarily locked');
      return write(p, t, opt);
    };
    input.type('keep this'); h.fire(); await settle(40);
    locked = false; h.fire(); await settle(40);
    facts.writeRetry = disk(h);
    h.runner.stop();
  }
  {
    const saved = JSON.stringify({ '1/ITEM2/chat//': { text: 'other paper', at: Date.now() } });
    const h = harness({ logs: { [path]: saved } }), read = h.io.readUTF8;
    let locked = true;
    h.io.readUTF8 = async p => {
      if (p === path && locked) throw Error('temporarily locked');
      return read(p);
    };
    const input = await start(h);
    input.type('during lock'); h.fire(); await settle(60);
    facts.whileLocked = disk(h);
    locked = false; h.fire(); await settle(50); h.fire(); await settle(50);
    facts.readRetry = disk(h);
    h.runner.stop();
  }
  {
    const h = harness(), input = await start(h), read = h.io.readUTF8;
    input.type('deleted'); await h.runner.saveDrafts();
    let release;
    h.io.readUTF8 = async p => {
      const text = await read(p);
      if (p === path) await new Promise(ok => { release = ok; });
      return text;
    };
    const pending = h.runner.loadDrafts(); await settle(30);
    input.type(''); await h.runner.saveDrafts();
    release(); await pending;
    facts.cleared = input.value;
    h.runner.stop(); await settle(60);
    facts.reopened = disk(h);
  }
  for (const delayed of ['startup', 'update']) {
    const old = JSON.stringify({ '1/ITEM1/chat//': { text: 'saved before', at: Date.now() - 5000 } });
    const h = harness({ logs: { [path]: old } }), read = h.io.readUTF8;
    let locked = delayed === 'startup';
    h.io.readUTF8 = async p => {
      if (p === path && locked) throw Error('locked');
      return read(p);
    };
    const input = await start(h);
    input.type('changed my mind'); input.type('');
    if (!locked) await h.runner.saveDrafts();
    locked = false;
    h.log.writes[path] = old;
    await h.runner.loadDrafts();
    const value = input.value;
    h.runner.stop(); await settle(60);
    facts[delayed] = { value, disk: disk(h) };
  }
  {
    const broken = '{"still here"';
    const h = harness({ logs: { [path]: broken } });
    await start(h);
    h.runner.stop(); await settle(50);
    facts.notOverwritten = h.log.writes[path] === broken;
  }
  // The old copy may finish writing after its replacement has already shown an earlier draft.
  for (const mode of ['untouched', 'removed', 'local', 'saved', 'cleared']) {
    const key = '1/ITEM1/chat//', at = Date.now() - 2000;
    const h = harness({ logs: { [path]: JSON.stringify({ [key]: { text: 'initial', at } }) } });
    const input = await start(h);
    if (mode === 'cleared') input.type('');
    if (mode === 'local' || mode === 'saved') input.type('mine');
    if (mode === 'saved') await h.runner.saveDrafts();
    h.log.writes[path] = JSON.stringify(mode === 'removed' ? {} : { [key]: { text: 'last edit', at: Date.now() + 1 } });
    await h.runner.loadDrafts();
    h.runner.stop(); await settle(50);
    facts['after-' + mode] = [input.value, disk(h)];
  }
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { console.error(e.stack || e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


@pytest.mark.parametrize("case", ["typing", "close"])
def test_a_slow_write_cannot_overwrite_the_latest_draft(facts, case):
    assert facts[case] == ["latest draft"]


def test_a_brief_write_lock_recovers_without_another_keystroke(facts):
    assert facts["writeRetry"] == ["keep this"]


def test_a_load_retry_saves_new_words_and_preserves_other_papers(facts):
    assert facts["whileLocked"] == ["other paper"]
    assert facts["readRetry"] == ["during lock", "other paper"]


def test_a_late_read_cannot_restore_a_cleared_draft(facts):
    assert facts["cleared"] == "" and facts["reopened"] == []


@pytest.mark.parametrize("when", ["startup", "update"])
def test_an_old_file_cannot_undo_a_deliberate_clear(facts, when):
    assert facts[when] == {"value": "", "disk": []}


def test_a_damaged_draft_file_is_not_replaced_when_no_one_has_typed(facts):
    assert facts["notOverwritten"]


@pytest.mark.parametrize(("mode", "text"), [
    ("untouched", "last edit"), ("removed", ""), ("local", "mine"), ("saved", "mine"), ("cleared", ""),
])
def test_an_update_reconciles_only_untouched_drafts(facts, mode, text):
    assert facts["after-" + mode] == [text, [text] if text else []]
