"""A question that asks for a highlight or two: the prompt has the entries' form, the file and the command, so that the agent need not
read the skill's description, --help and status first (a real run took 48 s, 30 of them for that)."""
import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
(async () => {
  const facts = {};
  for (const locale of ['zh-CN', 'en-US']) {
    const h = harness({ locale }), r = h.runner;
    const job = { att: h.att1, conv: 'chat-1', agent: 'codex', say: 'x', parentKey: 'ITEM1', paperText: { text: '1 | A sentence.', last: 0, lines: 1 },
                  skill: { dir: '/s', script: '/my skills/scholium.py' }, scriptRun: { name: 'python', command: 'C:/python.exe', prefix: [] } };
    const at = (more, own) => r.quickLines(Object.assign({}, job, more), own);
    facts[locale] = { first: at({}, 0), set: at({ applied: { config: '/data/scholium/papers/ATT1/config-annotate-codex-1.json', at: 1, agent: 'codex' } }, 9),
                      unknown: at({}, 9), noScript: at({ scriptRun: { name: 'python', command: null, prefix: [] } }, 0), noSkill: at({ skill: null }, 0),
                      prompt: r.textPrompt(job, 0) };
    r.stop();
  }
  process.stdout.write(JSON.stringify(facts)); process.exit(0);
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_new_entries_go_to_the_conversations_own_file(facts):
    [line] = facts["zh-CN"]["first"]
    assert '{"id": 句子编号, "core": false, "comment": "这一句的译文"}' in line and "新建 /data/scholium/papers/ATT1/config-chat-1.json，只写要加的条目" in line
    assert '运行 python "/my skills/scholium.py" --config /data/scholium/papers/ATT1/config-chat-1.json --apply' in line
    assert "- " + line in facts["zh-CN"]["prompt"]
    [line] = facts["en-US"]["first"]
    assert "Make /data/scholium/papers/ATT1/config-chat-1.json with just the new entries" in line and "- " + line in facts["en-US"]["prompt"]


def test_with_a_set_there_its_configuration_is_edited(facts):
    for locale, words in (("zh-CN", '编辑 /data/scholium/papers/ATT1/config-annotate-codex-1.json，设 "cleanup": true。'), ("en-US", 'Edit /data/scholium/papers/ATT1/config-annotate-codex-1.json and set "cleanup": true.')):
        [line] = facts[locale]["set"]
        assert words in line and "--config /data/scholium/papers/ATT1/config-annotate-codex-1.json --apply" in line and "config-chat-1" not in line


def test_nothing_is_said_without_a_script_or_a_known_configuration(facts):
    assert [facts["zh-CN"][k] for k in ("unknown", "noScript", "noSkill")] == [[], [], []]
