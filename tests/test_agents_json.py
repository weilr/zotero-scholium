"""A configuration the agent edited by hand: slips that leave no doubt are read through, by the script and by the plugin alike;
others are told with the line they are in."""
import json
import time

import pytest

from plugin_harness import NODE, run_scenarios
from zotero_scholium import cli

SLIPS = {
    "a comma behind the last entry": ('{"highlights": [\n {"id": 1, "comment": "一"},\n {"id": 2, "comment": "二"},\n ],\n "cleanup": true}',
                                      {"highlights": [{"id": 1, "comment": "一"}, {"id": 2, "comment": "二"}], "cleanup": True}),
    "a comma and an empty line": ('{"highlights": [\n {"id": 1},\n \n ],\n "summaries": [],}', {"highlights": [{"id": 1}], "summaries": []}),
    "two commas": ('{"highlights": [{"id": 1},, {"id": 2}]}', {"highlights": [{"id": 1}, {"id": 2}]}),
    "no comma between entries": ('{"highlights": [\n {"id": 1}\n {"id": 2}\n ]\n "cleanup": false}', {"highlights": [{"id": 1}, {"id": 2}], "cleanup": False}),
    "no comma behind a text": ('{"id": 1, "comment": "一"\n "core": true}', {"id": 1, "comment": "一", "core": True}),
    "a backslash that is no escape": (r'{"comment": "用 \midrule 分隔，\\toprule 在上，换\n行，\u4e00"}', {"comment": "用 \\midrule 分隔，\\toprule 在上，换\n行，一"}),
    "a line break in a text": ('{"comment": "第一行\n第二行"}', {"comment": "第一行\n第二行"}),
    "a path with single backslashes": (r'{"pdf": "D:\Zotero\storage\new\table.pdf", "out_dir": "\\server\share\x", "ok": "C:\\a\\b"}',
                                        {"pdf": "D:\\Zotero\\storage\\new\\table.pdf", "out_dir": "\\\\server\\share\\x", "ok": "C:\\a\\b"}),
    "escapes of a comment are left as they are": (r'{"comment": "\\alpha 叫\"学习率\"。\n第二行", "note": "Q:\n为什么？",}', {"comment": '\\alpha 叫"学习率"。\n第二行', "note": "Q:\n为什么？"}),
    "commas and brackets in texts stay": ('{"comment": "a, ] b } { c,, \\" d", "x": [1, 2,]}', {"comment": 'a, ] b } { c,, " d', "x": [1, 2]}),
}


@pytest.mark.parametrize("text, means", SLIPS.values(), ids=SLIPS)
def test_the_script_reads_through_a_slip(tmp_path, text, means):
    f = tmp_path / "config.json"
    f.write_bytes(text.encode())
    with pytest.raises(ValueError):
        json.loads(text)
    assert cli.agents_json(str(f)) == means


def test_a_name_twice_is_refused_also_in_valid_json(tmp_path):
    f = tmp_path / "config.json"
    f.write_text('{"highlights": [{"id": 1, "comment": "一", "id": 2, "comment": "二"}]}', encoding="utf8")
    with pytest.raises(ValueError, match="'id' is there twice in one entry"):
        cli.agents_json(str(f))


@pytest.mark.parametrize("text", ['{"a": [1, 2, {"b": "\\u4e00 \\\\ x"}], "c": null}', "[]", '{"a": "x, ]"}'])
def test_valid_json_is_read_as_it_is(tmp_path, text):
    f = tmp_path / "config.json"
    f.write_text(text, encoding="utf8")
    assert cli.agents_json(str(f)) == json.loads(text) == json.loads(cli.mended_json(text))


RAN_TOGETHER = '{"highlights": [\n {"id": 1, "comment": "一"\n "id": 2, "comment": "二"}\n ]}'


def test_two_entries_that_ran_together_are_not_made_one(tmp_path):
    """The braces between them are gone: one of the two would be lost, and a rewrite would delete its annotation."""
    f = tmp_path / "config.json"
    f.write_text(RAN_TOGETHER, encoding="utf8")
    with pytest.raises(ValueError, match="config.json is no valid JSON"):
        cli.agents_json(str(f))


def test_an_open_text_is_told_at_once(tmp_path):
    f = tmp_path / "config.json"
    f.write_text('{"a": "' + '\\"' * 100000, encoding="utf8")
    start = time.monotonic()
    with pytest.raises(ValueError):
        cli.agents_json(str(f))
    assert time.monotonic() - start < 2


def test_what_cannot_be_read_is_told_with_its_line(tmp_path, capsys):
    f = tmp_path / "config.json"
    f.write_text('{"highlights": [\n {"id": 1, "comment": "他说"好"，然后走了"},\n {"id": 2}\n]}', encoding="utf8")
    with pytest.raises(SystemExit) as e:
        cli.main(["--config", str(f), "--apply"])
    assert "config.json is no valid JSON" in str(e.value) and '2: {"id": 1, "comment": "他说"好"，然后走了"},' in str(e.value)


@pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")
def test_the_plugin_reads_through_the_same_slips(tmp_path_factory):
    texts = [t for t, _ in SLIPS.values()]
    got = run_scenarios("""
    const runner = harness().runner, facts = { got: %s.map(t => runner.agentsJSON(t)), bad: false };
    try { runner.agentsJSON('{"a": "x"b"}'); } catch (e) { facts.bad = true; }
    try { runner.agentsJSON(%s); facts.together = true; } catch (e) { facts.together = false; }
    facts.bom = runner.agentsJSON('\\ufeff{"a": 1}');
    console.log(JSON.stringify(facts));
    """ % (json.dumps(texts), json.dumps(RAN_TOGETHER)), tmp_path_factory)
    assert got["got"] == [m for _, m in SLIPS.values()] and got["bad"] is True and got["together"] is False and got["bom"] == {"a": 1}
