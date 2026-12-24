"""A configuration in parts, and the previews of its first ones: `parts` adds the entries of files beside the configuration,
and what a preview (`preview_of`) wrote is that configuration's own: the write of the whole set keeps it, changes it in
place or deletes it, and leaves alone what a chat or another configuration wrote and what the user deleted. Every run uses the in-memory local API; nothing reaches a socket."""
import json

import pytest

from test_rewrite_in_place import S1, S2, S3, UpdatingApi, annotations, hl, record, run
from test_rewrite_in_place import paper  # noqa: F401 (a fixture)
from zotero_scholium import cli

ONE, TWO, THREE = hl((S1, "该方法提升了每个基准上的结果。")), hl((S2, "另一句话。")), hl((S3, "第三句。"))


def part(paper, name, **lists):
    (paper[0] / name).write_text(json.dumps(lists, ensure_ascii=False), encoding="utf8")
    return name


def preview(paper, monkeypatch, capsys, api, highlights):
    """What the plugin runs for the first parts: a configuration of its own, recorded as config.json's."""
    whole = paper[0] / "config.json"
    path = paper[0] / "preview.json"
    path.write_text(json.dumps({"pdf": paper[1], "item_key": "ITEM", "attachment_key": "ATT", "out_dir": str(paper[0] / "out"), "preview_pages": [],
                                "highlights": highlights, "preview_of": str(whole)}, ensure_ascii=False), encoding="utf8")
    monkeypatch.setattr(cli, "pick_backend", lambda *a: ("api", api, "test API"))
    try:
        cli.main(["--config", str(path), "--apply", "--allow-missed", "--allow-warnings"])
    except SystemExit:
        pass
    return json.loads(capsys.readouterr().out)


def test_the_parts_entries_are_the_configurations(paper, monkeypatch, capsys):
    api = UpdatingApi()
    names = [part(paper, "config-1.json", highlights=ONE), part(paper, "config-2.json", highlights=TWO, summaries=[])]
    code, report = run(paper, monkeypatch, capsys, {"parts": names, "highlights": THREE}, "--apply", api=api)
    assert not code and report["applied"] is True and report["highlights"] == 3
    assert sorted(a["annotationText"] for a in annotations(api).values()) == sorted([S1, S2, S3])


@pytest.mark.parametrize(("content", "words"), [
    ('{"highlights": [}', "parts: config-1.json: "),
    ('{"highlight": []}', "only lists of highlights, summaries, regions belong in a part, not highlight"),
    ('{"cleanup": true}', "not cleanup"),
    ('{"highlights": {}}', "not highlights"),
    ("[]", "not it"),
])
def test_a_part_that_is_wrong_ends_the_run(paper, monkeypatch, content, words):
    (paper[0] / "config-1.json").write_text(content, encoding="utf8")
    raw, problems = cli.with_parts({"parts": ["config-1.json"]}, str(paper[0] / "config.json"))
    assert len(problems) == 1 and words in problems[0]


def test_wrong_names_of_parts():
    assert cli.with_parts({"parts": "config-1.json"}, "config.json")[1] == ["parts must be a list of names of files beside the configuration"]
    for name in ("../elsewhere/x.json", "/etc/x.json", "C:\\x.json", "sub/x.json"):
        assert cli.with_parts({"parts": [name]}, "config.json")[1] == ["parts must be a list of names of files beside the configuration"], name
    assert "parts: gone.json: " in cli.with_parts({"parts": ["gone.json"]}, "config.json")[1][0]
    assert cli.with_parts({"highlights": []}, "config.json") == ({"highlights": []}, [])


def test_the_whole_set_keeps_what_the_previews_wrote(paper, monkeypatch, capsys):
    api = UpdatingApi()
    first = preview(paper, monkeypatch, capsys, api, ONE)
    assert first["applied"] is True and set(annotations(api)) == {"NEW1"}
    second = preview(paper, monkeypatch, capsys, api, ONE + TWO)
    assert second["rewrite"] == {"created": 1, "updated": 0, "kept": 1, "removed": 0}
    names = [part(paper, "config-1.json", highlights=ONE), part(paper, "config-2.json", highlights=TWO), part(paper, "config-3.json", highlights=THREE)]
    code, report = run(paper, monkeypatch, capsys, {"parts": names}, "--apply", api=api)
    assert not code and report["applied"] is True
    assert report["rewrite"] == {"created": 1, "updated": 0, "kept": 2, "removed": 0} and api.deleted == [] and api.updated == []
    assert record(paper)["config"] == str(paper[0] / "config.json")


def test_an_entry_the_agent_changed_or_dropped_after_its_preview(paper, monkeypatch, capsys):
    """Dropped ones are the configuration's own: no cleanup_other holds the write back."""
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE + TWO)
    code, report = run(paper, monkeypatch, capsys, {"highlights": hl((S1, "该方法在每个基准上都提升了结果。"), (S3, "第三句。"))}, "--apply", api=api)
    assert not code and report["applied"] is True, report.get("apply_error")
    assert report["rewrite"] == {"created": 1, "updated": 1, "kept": 0, "removed": 1} and api.deleted == ["NEW2"]


def test_what_the_user_changed_in_a_preview_is_theirs(paper, monkeypatch, capsys):
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE)
    api.rows["NEW1"]["data"].update(annotationComment="我改过的译文。", dateModified="2026-11-10T13:00:00Z")
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    assert report["applied"] is True and [k["keys"] for k in report["users_kept"]] == [["NEW1"]]
    assert annotations(api)["NEW1"]["annotationComment"] == "我改过的译文。" and len(annotations(api)) == 2


def test_a_preview_leaves_out_what_it_cannot_place(paper, monkeypatch, capsys):
    api = UpdatingApi()
    report = preview(paper, monkeypatch, capsys, api, ONE + hl(("A sentence that is not in the paper at all.", "没有这句。")))
    assert report["applied"] is True and len(report["missed"]) == 1 and set(annotations(api)) == {"NEW1"}


def test_what_a_chat_wrote_meanwhile_is_left_alone(paper, monkeypatch, capsys):
    """On a sentence of a later part, and on one of its own: neither changed nor deleted, by the previews and by the whole set."""
    monkeypatch.setenv("SCHOLIUM_PLUGIN_RUN", "1")
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE)
    (paper[0] / "chat").mkdir()
    chat = paper[0] / "chat" / "config-chat.json"
    chat.write_text(json.dumps({"pdf": paper[1], "item_key": "ITEM", "attachment_key": "ATT", "out_dir": str(paper[0] / "out-chat"), "preview_pages": [],
                                "highlights": [dict(TWO[0], comment="与第 3 节矛盾", color="#5fb236")]}, ensure_ascii=False), encoding="utf8")
    try:
        cli.main(["--config", str(chat), "--apply"])
    except SystemExit:
        pass
    capsys.readouterr()
    theirs = dict(annotations(api)["NEW2"])
    report = preview(paper, monkeypatch, capsys, api, ONE + TWO + THREE)
    assert report["applied"] is True and [x["reason"] for x in report["left_out"]] == ["over an annotation that is there"]
    assert annotations(api)["NEW2"] == theirs and len(annotations(api)) == 3
    code, whole = run(paper, monkeypatch, capsys, {"highlights": ONE + THREE}, "--apply", api=api)
    assert not code and whole["applied"] is True and whole["rewrite"] == {"created": 0, "updated": 0, "kept": 2, "removed": 0}
    assert annotations(api)["NEW2"] == theirs and api.deleted == []


def test_the_whole_set_does_not_overwrite_a_chats_sentence(paper, monkeypatch, capsys):
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE)
    record_path = paper[0] / "out" / "applied_keys.json"
    kept = record_path.read_text(encoding="utf8")
    run(paper, monkeypatch, capsys, {"highlights": [dict(TWO[0], comment="聊天写的")], "out_dir": str(paper[0] / "elsewhere")}, "--apply", api=api)
    record_path.write_text(kept, encoding="utf8")
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    assert report["applied"] is False and [w["kind"] for w in report["style_warnings"]] == ["user_overlap"]
    assert annotations(api)["NEW2"]["annotationComment"] == "聊天写的"


def test_what_the_user_deleted_meanwhile_does_not_come_back(paper, monkeypatch, capsys):
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE)
    api.rows.pop("NEW1")
    second = preview(paper, monkeypatch, capsys, api, ONE + TWO)
    assert second["applied"] is True and [x["reason"] for x in second["left_out"]] == ["the user deleted it after it was shown: left out as they want, nothing to correct or to report"]
    third = preview(paper, monkeypatch, capsys, api, ONE + TWO + THREE)
    assert third["applied"] is True and sorted(a["annotationText"] for a in annotations(api).values()) == sorted([S2, S3]), "nor at the one after"
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO + THREE}, "--apply", api=api)
    assert not code and report["applied"] is True and len(report["left_out"]) == 1
    assert sorted(a["annotationText"] for a in annotations(api).values()) == sorted([S2, S3])


def test_a_preview_after_the_whole_set_was_written_changes_nothing(paper, monkeypatch, capsys):
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE)
    whole = hl((S1, "改正后的译文。")) + TWO + THREE
    run(paper, monkeypatch, capsys, {"highlights": whole}, "--apply", api=api)
    before = json.dumps(annotations(api), sort_keys=True)
    late = preview(paper, monkeypatch, capsys, api, ONE + TWO)
    assert late["applied"] is False and late["superseded"] is True and json.dumps(annotations(api), sort_keys=True) == before
    # corrections after it go on as they always did
    code, again = run(paper, monkeypatch, capsys, {"highlights": whole[:2], "cleanup": True}, "--apply", api=api)
    assert again["rewrite"] == {"created": 0, "updated": 0, "kept": 2, "removed": 1}


def test_a_part_that_the_whole_set_does_not_name_ends_the_run(paper, monkeypatch, capsys):
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE + TWO)
    part(paper, "config-1.json", highlights=ONE)
    part(paper, "config-2.json", highlights=TWO)
    for config in ({"parts": ["config-1.json"]}, {"parts": ["config-1.json"], "cleanup": True}, {"cleanup": True}):
        path = paper[0] / "config.json"
        path.write_text(json.dumps(dict({"pdf": paper[1], "item_key": "ITEM", "attachment_key": "ATT", "out_dir": str(paper[0] / "out")}, **config)), encoding="utf8")
        with pytest.raises(SystemExit) as e:
            cli.main(["--config", str(path), "--apply"])
        assert "config-2.json is beside the configuration but not in its parts" in str(e.value) and api.deleted == []


def test_a_set_without_entries_does_not_delete_what_was_shown(paper, monkeypatch, capsys):
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE)
    path = paper[0] / "config.json"
    path.write_text(json.dumps({"pdf": paper[1], "item_key": "ITEM", "attachment_key": "ATT", "out_dir": str(paper[0] / "out"), "cleanup": True}), encoding="utf8")
    with pytest.raises(SystemExit) as e:
        cli.main(["--config", str(path), "--apply"])
    assert "holds nothing to write" in str(e.value) and set(annotations(api)) == {"NEW1"}


def test_a_configuration_with_nothing_to_write_is_no_success(paper, monkeypatch):
    path = paper[0] / "paper.json"   # the plugin's, given in place of the agent's own
    path.write_text(json.dumps({"pdf": paper[1], "item_key": "ITEM", "attachment_key": "ATT", "out_dir": str(paper[0] / "out")}), encoding="utf8")
    api = UpdatingApi()
    monkeypatch.setattr(cli, "pick_backend", lambda *a: ("api", api, "test API"))
    with pytest.raises(SystemExit) as e:
        cli.main(["--config", str(path), "--apply"])
    assert "paper.json holds nothing to write" in str(e.value) and "of your own" in str(e.value) and api.n == 0
