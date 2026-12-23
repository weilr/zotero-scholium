"""The start of a Codex run: the list of the Codex plugins to switch off, which takes Codex more than half a second, holds up
the first run of a session only; the others take the last list, and what is listed meanwhile is for the next run."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
(async () => {
  const facts = {};
  const h = harness({ prefs: { 'extensions.scholium.agent': 'codex' }, codex: { skillAt: 'workdir' } });
  h.runner.start('x');
  const lists = [], waiting = [];
  h.runner.listCodexPlugins = () => new Promise((resolve, reject) => { waiting.push({ resolve, reject }); });
  const turns = () => h.log.codexProcs.flatMap(p => p.sent).filter(m => m.method === 'turn/start').map(m => m.params.disabledPluginIds || null);
  const p = await h.pane(h.item1); await settle(40);
  const ask = async q => { p.pane().input.type(q); p.pane().send.click(); await settle(500); };
  await ask('一');
  facts.first = { waits: turns().length === 0 };
  waiting[0].resolve(['a@m']); await settle(500);
  facts.first.then = turns();
  await ask('二');
  facts.second = { turns: turns(), asked: waiting.length };
  waiting[1].resolve(['a@m', 'b@m']); await settle(200);
  await ask('三');
  facts.third = { turns: turns(), asked: waiting.length };
  waiting[2].reject(Error('gone')); await settle(200);
  await ask('四');
  facts.fourth = turns().at(-1);
  h.runner.stop();
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_only_the_first_run_waits_for_the_plugins(facts):
    assert facts["first"] == {"waits": True, "then": [["a@m"]]}
    assert facts["second"] == {"turns": [["a@m"], ["a@m"]], "asked": 2}, "asked again, not waited for"


def test_a_plugin_switched_on_meanwhile_is_the_next_runs(facts):
    assert facts["third"] == {"turns": [["a@m"], ["a@m"], ["a@m", "b@m"]], "asked": 3}
    assert facts["fourth"] == ["a@m", "b@m"], "a list that failed leaves the last one"
