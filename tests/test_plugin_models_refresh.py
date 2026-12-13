"""The agents' model lists asked again once old, so a model released while Zotero runs is offered, and every page of
Codex's list."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const facts = {};
const scenario = async (name, fn) => {
  try { facts[name] = await fn(); }
  catch (e) { facts[name] = { threw: String(e && e.stack || e).split('\n').slice(0, 3).join(' | ') }; }
};
const NEW = { id: 'gpt-6.2-sol', model: 'gpt-6.2-sol', displayName: 'GPT-6.2-Sol', description: 'New', hidden: false, isDefault: true,
              supportedReasoningEfforts: CODEX_MODELS[0].supportedReasoningEfforts, defaultReasoningEffort: 'low' };
// the settings layer opened again
const reopen = async p => {
  if (p.pane().popover) { p.pane().chip.click(); await settle(5); }
  p.pane().chip.click(); await settle(5);
};
const age = (h, agent) => { h.runner.modelsAt[agent] -= 600001; h.runner.modelsAsked[agent] -= 600001; };
(async () => {
  // Codex: a list younger than ten minutes is kept; an older one is asked again when a section is drawn or its settings
  // open, and a failed request keeps the list shown
  await scenario('codexRefresh', async () => {
    let calls = 0, released = false, fails = false;
    const h = harness({ prefs: { 'extensions.scholium.agent': 'codex' }, codex: { answers: { 'model/list': () => {
      calls++;
      if (fails) return { error: { code: -32600, message: 'offline' } };
      return { result: { data: released ? [NEW].concat(CODEX_MODELS) : CODEX_MODELS, nextCursor: null } };
    } } } });
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(200);
    const first = { calls, models: p.view().models };
    const option = p.pane().model.children[1];
    const p2 = await h.pane(h.item2); await settle(200);
    await reopen(p); await settle(200);
    const fresh = { calls, kept: p.pane().model.children[1] === option };
    released = true;
    age(h, 'codex');
    await reopen(p); await settle(200);
    const old = { calls, models: p.view().models, other: p2.view().models };
    age(h, 'codex');
    const unchanged = p.pane().model.children[1];
    await h.pane(h.item1); await settle(200);
    const same = { calls, kept: h.runner.models.codex[1].value, refilled: p.pane().model.children[1] !== unchanged };
    fails = true;
    age(h, 'codex');
    await reopen(p); await settle(200);
    const failed = { calls, models: p.view().models };
    await reopen(p); await settle(200);
    h.runner.stop();
    return { first, fresh, old, same, failed, retried: calls };
  });

  for (const openPipe of ['stdout', 'stderr']) {
    await scenario('codexTimeout_' + openPipe, async () => {
      let calls = 0;
      const h = harness({ prefs: { 'extensions.scholium.agent': 'codex' },
        codex: { openPipe, answers: { 'model/list': () => ++calls === 1 ? 'HOLD' : undefined } } });
      h.runner.start('x');
      const p = await h.pane(h.item1); await settle(200);
      h.fire(); await settle(100);   // the server is killed, but its child keeps one pipe open
      const loading = h.runner.modelsLoading.codex;
      age(h, 'codex');
      await reopen(p); await settle(200);
      const models = p.view().models;
      h.runner.stop();
      return { loading, calls, models };
    });
  }

  // Claude Code: the same, through its stream-json initialize
  await scenario('claudeRefresh', async () => {
    const h = harness();
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(200);
    const first = h.log.modelCalls.length;
    await reopen(p); await settle(200);
    const fresh = h.log.modelCalls.length;
    age(h, 'claude');
    await reopen(p); await settle(200);
    h.runner.stop();
    return { first, fresh, old: h.log.modelCalls.length };
  });

  // Codex's list in pages: each page asked with the cursor the one before named
  await scenario('codexPages', async () => {
    const asked = [];
    const h = harness({ prefs: { 'extensions.scholium.agent': 'codex' }, codex: { answers: { 'model/list': params => {
      asked.push(params.cursor || null);
      return { result: params.cursor === 'c2' ? { data: CODEX_MODELS.slice(2), nextCursor: null }
                                              : { data: [NEW].concat(CODEX_MODELS.slice(0, 2)), nextCursor: 'c2' } };
    } } } });
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(300);
    const models = p.view().models;
    h.runner.stop();
    return { asked, models };
  });

  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""

LISTED = ["", "gpt-6.1-sol", "gpt-6-astra", "gpt-6-luna", "gpt-5.5"]
RELEASED = ["", "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-astra", "gpt-6-luna", "gpt-5.5"]


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_a_codex_model_released_while_zotero_runs_is_offered(facts):
    r = facts["codexRefresh"]
    assert r["first"] == {"calls": 1, "models": LISTED}
    assert r["fresh"] == {"calls": 1, "kept": True}, "a list younger than ten minutes is not asked again"
    assert r["old"] == {"calls": 2, "models": RELEASED, "other": RELEASED}
    assert r["same"] == {"calls": 3, "kept": "gpt-6.2-sol", "refilled": False}, "an unchanged list leaves the selects alone"
    assert r["failed"] == {"calls": 4, "models": RELEASED}, "a failed request keeps the list shown"
    assert r["retried"] == 4, "a failed request is repeated at most once a minute"


def test_claude_codes_model_list_is_asked_again_once_old(facts):
    assert facts["claudeRefresh"] == {"first": 1, "fresh": 1, "old": 2}


def test_every_page_of_codexs_model_list_is_read(facts):
    assert facts["codexPages"] == {"asked": [None, "c2"], "models": RELEASED}


@pytest.mark.parametrize("pipe", ["stdout", "stderr"])
def test_codex_model_timeout_allows_refresh_even_with_an_open_pipe(facts, pipe):
    assert facts["codexTimeout_" + pipe] == {"loading": False, "calls": 2, "models": LISTED}
