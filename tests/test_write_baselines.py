"""Edits after a save and before its read-back or rollback are still the user's. In-memory Zotero only."""
import json

import pytest

from test_rewrite_in_place import FIRST, UpdatingApi, annotations, notes, paper, record, run  # noqa: F401
from test_rewrite_safety import NOTE_A, NOTE_B, bump, note_run
from test_run_safeguards import note_row
from zotero_scholium import cli


@pytest.mark.parametrize("action", ["again", "cleanup", "retag"])
def test_an_edit_to_a_new_annotation_before_readback_stays(paper, monkeypatch, capsys, action):
    api = UpdatingApi()
    create = api.create

    def meanwhile(items):
        result = create(items)
        bump(api, "NEW1", annotationComment="我自己的译文。", tags=[{"tag": cli.TAG}, {"tag": "mine"}])
        api.rows = dict(reversed(api.rows.items()))   # the reader lists them in another order
        return result

    api.create = meanwhile
    run(paper, monkeypatch, capsys, {"highlights": FIRST}, "--apply", api=api)
    api.create = create
    assert record(paper)["written"]["NEW1"]["tags"] == []
    config = {"highlights": FIRST}
    if action == "cleanup":
        config = {"highlights": FIRST[1:], "cleanup": True}
    elif action == "retag":
        config = {"highlights": [dict(FIRST[0], tags=["method"]), FIRST[1]]}
    code, report = run(paper, monkeypatch, capsys, config, "--apply", api=api)
    assert annotations(api)["NEW1"]["annotationComment"] == "我自己的译文。"
    assert {"tag": "mine"} in annotations(api)["NEW1"]["tags"]
    if action == "cleanup":
        assert code == 2 and "user_edit" in report["apply_error"] and api.deleted == []
    else:
        assert not code and report["users_kept"][0]["keys"] == ["NEW1"]


@pytest.mark.parametrize("interrupt", [False, True])
def test_a_note_edited_before_readback_is_never_adopted(paper, monkeypatch, capsys, interrupt):
    api = UpdatingApi()
    create = api.create
    mine = "<h1>Paper</h1><p>My own paragraph.</p>"

    def meanwhile(items):
        result = create(items)
        if items and items[0]["itemType"] == "note":
            bump(api, result[0][0], note=mine)
            if interrupt:
                raise KeyboardInterrupt
        return result

    api.create = meanwhile
    if interrupt:
        with pytest.raises(KeyboardInterrupt):
            note_run(paper, monkeypatch, capsys, NOTE_A, api)
    else:
        note_run(paper, monkeypatch, capsys, NOTE_A, api)
    api.create = create
    [key] = notes(api)
    code, report = note_run(paper, monkeypatch, capsys, NOTE_A, api)
    assert not code and report["users_kept"][0]["keys"] == [key]
    code, report = note_run(paper, monkeypatch, capsys, NOTE_B, api)
    assert code == 2 and "user_edit" in report["apply_error"]
    assert api.trashed == [] and notes(api)[key]["note"] == mine


@pytest.mark.parametrize("markup", [False, True])
def test_only_zoteros_wrapper_is_accepted_when_the_note_is_read_back(paper, monkeypatch, capsys, markup):
    api = UpdatingApi()
    create = api.create

    def wrapped(items):
        result = create(items)
        if items and items[0]["itemType"] == "note":
            body = NOTE_A.replace("reading", "<strong>reading</strong>") if markup else NOTE_A
            api.rows[result[0][0]]["data"]["note"] = '<div data-schema-version="9">' + body + '</div>'
        return result

    api.create = wrapped
    note_run(paper, monkeypatch, capsys, NOTE_A, api)
    [key] = notes(api)
    api.create = create
    code, report = note_run(paper, monkeypatch, capsys, NOTE_B, api)
    assert not code and report["applied"] is True
    if markup:
        assert api.trashed == [key] and "<strong>" in notes(api)[key]["note"]
    else:
        assert api.trashed == [] and notes(api)[key]["note"] == NOTE_B


@pytest.mark.parametrize("edit", [{"annotationComment": "我自己的译文。"}, {"tags": []}, {"tags": [{"tag": cli.TAG}, {"tag": "mine"}]}])
def test_a_note_failure_never_rolls_back_a_changed_annotation(paper, monkeypatch, capsys, edit):
    api = UpdatingApi()
    create = api.create

    def refused(items):
        if items and items[0]["itemType"] == "note":
            bump(api, "NEW1", **edit)
            return [], [{"message": "note refused"}]
        return create(items)

    api.create = refused
    code, report = note_run(paper, monkeypatch, capsys, NOTE_A, api)
    assert code == 2 and "NEW1" in report["result"]["undoError"]
    assert api.deleted == [] and annotations(api)["NEW1"].items() >= edit.items()


@pytest.mark.parametrize("partial", [False, True])
def test_api_success_indices_identify_each_submitted_annotation(paper, monkeypatch, capsys, partial):
    monkeypatch.setenv("APPDATA", str(paper[0]))
    api, memory = cli.LocalApi("SID"), UpdatingApi()
    api.key, api.item, api.children = "KEY", memory.item, memory.children

    def exchange(method, path, body=None, headers=None, timeout=60):
        assert method == "POST"
        keys, _ = memory.create(body)
        bump(memory, keys[1], annotationComment="我自己的译文。")
        success = {"1": {"key": keys[1]}}
        if partial:
            memory.rows.pop(keys[0])
        else:
            success["0"] = {"key": keys[0]}
        return 200, {}, json.dumps({"successful": success, "failed": {"0": {"message": "refused"}} if partial else {}})

    monkeypatch.setattr(cli, "http", exchange)
    code, _ = run(paper, monkeypatch, capsys, {"highlights": FIRST}, "--apply", api=api)
    assert code == (2 if partial else 0)
    written = record(paper)["written"]
    assert written["NEW2"]["comment"] == cli._annotation_print(FIRST[1]["comment"])
    assert ("NEW1" in written) != partial
    if not partial:
        assert written["NEW1"]["comment"] == cli._annotation_print(FIRST[0]["comment"])


def test_a_rollback_retry_checks_the_current_version_again(paper, monkeypatch, capsys):
    monkeypatch.setenv("APPDATA", str(paper[0]))
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    api, memory, sent = cli.LocalApi("SID"), UpdatingApi(), []
    api.key, api.item, api.children = "KEY", memory.item, memory.children
    api.library_version = lambda: str(10 + len(sent))

    def exchange(method, path, body=None, headers=None, timeout=60):
        if method == "POST":
            if body[0]["itemType"] == "note":
                return 500, {}, "note failed"
            keys, _ = memory.create(body)
            return 200, {}, json.dumps({"successful": {i: {"key": k, "version": 1} for i, k in enumerate(keys)}})
        assert method == "DELETE"
        sent.append(headers["If-Unmodified-Since-Version"])
        bump(memory, "NEW1", annotationComment="我自己的译文。")
        return 412, {}, "conflict"

    monkeypatch.setattr(cli, "http", exchange)
    code, report = note_run(paper, monkeypatch, capsys, NOTE_A, api)
    assert code == 2 and sent == ["10"] and "NEW1" in report["result"]["undoError"]


def test_a_partial_rollback_reports_only_the_surviving_batch(tmp_path, monkeypatch):
    from test_apply_safety import HIGHLIGHT, config

    path = tmp_path / "note.html"
    path.write_text(NOTE_A, encoding="utf8")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    api, memory = cli.LocalApi("SID"), UpdatingApi()
    api.key, api.item, api.children = "KEY", memory.item, memory.children
    api.library_version = lambda: "10"

    def exchange(method, path, body=None, headers=None, timeout=60):
        if method == "POST":
            if body[0]["itemType"] == "note":
                return 500, {}, "note failed"
            keys, _ = memory.create(body)
            return 200, {}, json.dumps({"successful": {i: {"key": k, "version": 1} for i, k in enumerate(keys)}})
        assert method == "DELETE"
        memory.delete(path.split("itemKey=")[1].split(","))
        bump(memory, "NEW51", annotationComment="我自己的译文。")
        return 204, {}, ""

    monkeypatch.setattr(cli, "http", exchange)
    result = cli.api_apply(config(note_html=str(path)), [HIGHLIGHT] * 51, api)
    assert result["createdKeys"] == list(memory.rows) == ["NEW51"]
    assert result["created"] == {"highlight": 1} and "NEW51" in result["undoError"]


def test_a_group_copy_keeps_the_old_users_edits_out_of_the_tool_baseline():
    from test_apply_safety import HIGHLIGHT

    old = dict(HIGHLIGHT, key="OLD", tags=[cli.TAG, "mine"], comment="my translation")
    fresh = dict(HIGHLIGHT, text="An extra sentence.")
    last = {"printVersion": cli.PRINT_VERSION, "written": {"OLD": cli.written_fields(HIGHLIGHT)}}
    listing = {"annotations": [old]}
    plan = {"create": [1], "remove": [], "keep": [], "update": [{"key": "OLD", "index": 0, "fields": {"color": "#ff6666"}}],
            "theirs": {"OLD": ["comment"]}}
    intent = cli.intended([HIGHLIGHT, fresh], plan, listing, last, "plugin")
    submitted = cli._created_fields(intent, {"createdKeys": ["ADDED", "COPY"], "updatedKeys": []}, {})
    assert submitted["ADDED"]["text"] == cli.written_fields(fresh)["text"]
    assert submitted["COPY"]["tags"] == [] and submitted["COPY"]["comment"] == last["written"]["OLD"]["comment"]
    assert submitted["COPY"]["color"] == "#ff6666"


def test_versioned_note_title_is_the_one_submitted(paper, monkeypatch, capsys):
    api = UpdatingApi([note_row("USER", "<h1>Paper</h1><p>My note</p>")])
    note_run(paper, monkeypatch, capsys, NOTE_A, api)
    assert "(v2," in notes(api)["NEW3"]["note"]
    code, report = note_run(paper, monkeypatch, capsys, NOTE_B, api)
    assert not code and report["result"]["noteUpdated"] and api.trashed == []


@pytest.mark.parametrize("change", ["remove", "untag", "offline"])
def test_submit_record_survives_a_missing_readback(paper, monkeypatch, capsys, change):
    api = UpdatingApi()
    create, children = api.create, api.children

    def meanwhile(items):
        result = create(items)
        if change == "remove":
            api.rows.pop("NEW1")
        elif change == "untag":
            bump(api, "NEW1", tags=[])
        else:
            bump(api, "NEW1", annotationComment="我自己的译文。")
            api.children = lambda *args: (_ for _ in ()).throw(RuntimeError("offline"))
        return result

    api.create = meanwhile
    run(paper, monkeypatch, capsys, {"highlights": FIRST}, "--apply", api=api)
    api.create, api.children = create, children
    code, report = run(paper, monkeypatch, capsys, {"cleanup": True, "highlights": FIRST}, "--apply", api=api)
    assert not code and api.n == 2
    if change == "offline":
        assert annotations(api)["NEW1"]["annotationComment"] == "我自己的译文。"
    else:
        assert len(report["left_out"]) == 1


@pytest.mark.parametrize("key", ["NEW1", "NEW2"], ids=["updated", "kept"])
@pytest.mark.parametrize("change", ["remove", "untag"])
def test_existing_annotations_lost_before_readback_stay_out(paper, monkeypatch, capsys, key, change):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": FIRST}, "--apply", api=api)
    update = api.update

    def meanwhile(items):
        result = update(items)
        if change == "remove":
            api.rows.pop(key)
        else:
            bump(api, key, tags=[])
        return result

    api.update = meanwhile
    config = {"highlights": [dict(FIRST[0], comment="重新翻译。"), FIRST[1]], "cleanup": True}
    run(paper, monkeypatch, capsys, config, "--apply", api=api)
    assert record(paper)["updatedKeys"] == (["NEW1"] if key == "NEW2" else [])
    api.update = update
    code, report = run(paper, monkeypatch, capsys, config, "--apply", api=api)
    assert not code and api.n == 2 and len(report["left_out"]) == 1


@pytest.mark.parametrize("saved", ["note", "annotation"])
def test_partial_update_uses_the_keys_the_api_confirmed(paper, monkeypatch, capsys, saved):
    monkeypatch.setenv("APPDATA", str(paper[0]))
    api, memory = cli.LocalApi("SID"), UpdatingApi()
    note_run(paper, monkeypatch, capsys, NOTE_A, memory)
    [key] = notes(memory)
    api.key, api.item, api.children = "KEY", memory.item, memory.children

    def exchange(method, path, body=None, headers=None, timeout=60):
        assert method == "POST" and [item["key"] for item in body] == [key, "NEW1"]
        i = 0 if saved == "note" else 1
        memory.update([body[i]])
        return 200, {}, json.dumps({"successful": {i: {"key": body[i]["key"]}}, "failed": {1 - i: {"message": "conflict"}}})

    monkeypatch.setattr(cli, "http", exchange)
    path = paper[0] / "note.html"
    path.write_text(NOTE_B, encoding="utf8")
    config = {"highlights": [dict(FIRST[0], comment="重新翻译。"), FIRST[1]], "cleanup": True,
              "note_html": str(path), "note_replace": True, "note_title_prefix": "Paper"}
    code, report = run(paper, monkeypatch, capsys, config, "--apply", api=api)
    assert code == 2 and report["applied"] == "partial"
    written = record(paper)
    assert written["updatedKeys"] == (["NEW1"] if saved == "annotation" else [])
    assert written["noteKeys"] == ([key] if saved == "note" else [])
    assert written["notes"][key] == cli.note_prints(notes(memory)[key]["note"])
    code, _ = note_run(paper, monkeypatch, capsys, NOTE_A, memory)
    assert not code and not memory.trashed and notes(memory)[key]["note"] == NOTE_A


@pytest.mark.parametrize("change", ["none", "wrapper", "version", "markup", "words"])
def test_a_stopped_note_update_requires_the_submitted_html(paper, monkeypatch, capsys, change):
    api = UpdatingApi([note_row("USER", "<h1>Paper</h1><p>My note</p>")] if change == "version" else [])
    note_run(paper, monkeypatch, capsys, NOTE_A, api)
    [key] = record(paper)["noteKeys"]
    first = notes(api)[key]["note"]
    update = api.update

    def interrupted(items):
        update(items)
        if change == "wrapper":
            notes(api)[key]["note"] = '<div data-schema-version="9">' + NOTE_B + '</div>'
        elif change == "markup":
            bump(api, key, note=NOTE_B.replace("reading", "<strong>reading</strong>"))
        elif change == "words":
            bump(api, key, note=NOTE_B.replace("reading", "reading with my own words"))
        raise KeyboardInterrupt

    api.update = interrupted
    with pytest.raises(KeyboardInterrupt):
        note_run(paper, monkeypatch, capsys, NOTE_B, api)
    api.update = update
    code, report = note_run(paper, monkeypatch, capsys, NOTE_A, api)
    assert not code and not api.trashed
    if change in ("markup", "words"):
        assert report["users_kept"][0]["keys"] == [key] and notes(api)[key]["note"] not in (NOTE_A, NOTE_B)
    else:
        assert report["result"]["noteUpdated"] and notes(api)[key]["note"] == first


@pytest.mark.parametrize("action,when,edit", [
    ("update", 2, {"annotationComment": "我自己的译文。"}),
    ("remove", 2, {"annotationPosition": '{"pageIndex": 0, "rects": [[20, 30, 40, 50]]}'}),
    ("remove", 3, {"tags": [{"tag": cli.TAG}, {"tag": "mine"}]}),
])
def test_an_edit_with_the_same_version_and_date_stops_the_api_write(paper, monkeypatch, capsys, action, when, edit):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": FIRST}, "--apply", api=api)
    children, reads = api.children, []

    def meanwhile(key, item_type=None):
        if key == "ATT":
            reads.append(key)
            if len(reads) == when:
                annotations(api)["NEW1"].update(edit)
        return children(key, item_type)

    api.children = meanwhile
    highlights = [dict(FIRST[0], comment="改过的译文。"), FIRST[1]] if action == "update" else FIRST[1:]
    code, report = run(paper, monkeypatch, capsys, {"highlights": highlights, "cleanup": True}, "--apply", api=api)
    assert code == 2 and not api.updated and not api.deleted
    assert annotations(api)["NEW1"].items() >= edit.items()
    if when == 2:
        assert "changed since they were read" in report["apply_error"]
    else:
        assert "NEW1" in report["result"]["removeError"]


def test_api_rechecks_content_on_delete_retry_and_ignores_tag_order(paper, monkeypatch, capsys):
    monkeypatch.setenv("APPDATA", str(paper[0]))
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    api, memory, sent = cli.LocalApi("SID"), UpdatingApi(), []
    highlights = [dict(FIRST[0], tags=["method"]), FIRST[1]]
    run(paper, monkeypatch, capsys, {"highlights": highlights}, "--apply", api=memory)
    api.key, api.item = "KEY", memory.item
    api.library_version = lambda: str(10 + len(sent))

    def children(key, item_type=None):
        if key == "ATT":
            annotations(memory)["NEW1"]["tags"].reverse()
        return memory.children(key, item_type)

    def exchange(method, path, body=None, headers=None, timeout=60):
        assert method == "DELETE"
        sent.append(headers["If-Unmodified-Since-Version"])
        annotations(memory)["NEW1"]["annotationComment"] = "我自己的译文。"
        return 412, {}, "conflict"

    api.children = children
    monkeypatch.setattr(cli, "http", exchange)
    code, report = run(paper, monkeypatch, capsys, {"highlights": FIRST[1:], "cleanup": True}, "--apply", api=api)
    assert code == 2 and sent == ["10"] and "NEW1" in report["result"]["removeError"]
