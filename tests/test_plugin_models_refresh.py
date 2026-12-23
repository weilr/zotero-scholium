"""The agents' model lists asked again once old, so a model released while Zotero runs is offered, every page of Codex's
list, the version in the names of Claude Code's models when it gives the family alone, and the last list kept for the next
start of Zotero."""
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

  // Claude Code with an endpoint of the user's own lists its aliases without their versions
  await scenario('claudeAliases', async () => {
    const m = (value, displayName, resolvedModel) => ({ value, displayName, resolvedModel, description: '', supportsEffort: true, supportedEffortLevels: ['low', 'high'] });
    const h = harness({ models: [m('default', 'Default (recommended)', 'claude-opus-5-6'), m('opus', 'Opus', 'claude-opus-5-6'), m('sonnet', 'Sonnet', 'claude-sonnet-5'),
                                 m('haiku', 'Haiku', 'claude-haiku-4-5-20251001'), m('claude-opus-5-5', 'Opus 5.5', 'claude-opus-5-5'), m('mine', 'My model', 'my-model-1'), m('bare', 'Opus')] });
    h.runner.start('x');
    const p = await h.pane(h.item1); await settle(200);
    const v = p.view();
    const r = { labels: v.modelLabels, values: v.models, chip: textOf(p.pane().chip), alone: h.runner.modelOptions([m('default', 'Default', 'claude-opus-5-6')])[0].label,
                names: ['claude-opus-5-6', 'claude-sonnet-5', 'claude-haiku-4-5-20251001', 'claude-opus-4-20250514', 'claude-fable-5-1[1m]', 'claude-3-5-sonnet-20241022', 'gpt-6-sol', '']
                  .map(id => h.runner.claudeName(id)) };
    h.runner.stop();
    return r;
  });

  // the lists of the last start are there before the agent answers, and stay when it does not
  await scenario('saved', async () => {
    const LISTS = 'extensions.scholium.modelLists';
    const one = harness({ prefs: { 'extensions.scholium.agent': 'codex' } });
    one.runner.start('x');
    const a = await one.pane(one.item1); await settle(200);
    one.runner.choose('agent', 'claude'); await settle(200);
    const claude = a.view().modelLabels;
    const kept = one.store.get(LISTS);
    one.runner.stop();
    const next = async (lists, extra = {}) => {
      const h = harness(Object.assign({ prefs: { [LISTS]: lists }, models: 'silent' }, extra));
      h.runner.start('x');
      const p = await h.pane(h.item1);
      const atOnce = p.view().modelLabels; await settle(200);
      const r = { atOnce, after: p.view().modelLabels, asked: h.log.modelCalls.length };
      h.runner.stop();
      return r;
    };
    return { claude, keys: Object.keys(JSON.parse(kept)).sort(), fields: Object.keys(JSON.parse(kept).claude[0]).sort(), leak: kept.includes('someone@example.com'),
             again: await next(kept), answered: await next(JSON.stringify({ claude: [{ value: '', label: 'Old default', title: '', efforts: [] }] }), { models: 'ok' }),
             broken: [await next('{not json'), await next(JSON.stringify({ claude: [{ value: 1 }] })), await next(JSON.stringify({ claude: 'x' }))].map(r => r.atOnce) };
  });

  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""

LISTED = ["", "gpt-6.1-sol", "gpt-6-astra", "gpt-6-luna", "gpt-5.5"]
RELEASED = ["", "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-astra", "gpt-6-luna", "gpt-5.5"]


CLAUDE = ["Claude Code 默认（Fable 5.1）", "Opus 5.5", "Fable 5.1", "Haiku 4.5", "Opus 4.6", "Sonnet 4.6"]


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


def test_claude_codes_aliases_are_shown_with_their_version(facts):
    a = facts["claudeAliases"]
    assert a["labels"] == ["Claude Code 默认（Opus 5.6）", "Opus 5.6", "Sonnet 5", "Haiku 4.5", "Opus 5.5", "My model", "Opus"]
    assert a["values"] == ["", "opus", "sonnet", "haiku", "claude-opus-5-5", "mine", "bare"], "the values passed to --model stay"
    assert a["chip"].startswith("Opus 5.6") and a["alone"] == "Claude Code 默认（Opus 5.6）"
    assert a["names"] == ["Opus 5.6", "Sonnet 5", "Haiku 4.5", "Opus 4", "Fable 5.1", "", "", ""]


def test_the_last_model_list_is_there_at_the_next_start(facts):
    s = facts["saved"]
    assert s["claude"] == CLAUDE and s["keys"] == ["claude", "codex"]
    assert s["fields"] == ["efforts", "label", "title", "value"] and s["leak"] is False, "what the selects show, nothing of the account"
    assert s["again"] == {"atOnce": CLAUDE, "after": CLAUDE, "asked": 1}, "shown at once, asked again, and kept without an answer"
    assert s["answered"] == {"atOnce": ["Old default", "opus"], "after": CLAUDE, "asked": 1}
    assert s["broken"] == [["Claude Code 默认", "opus"]] * 3
