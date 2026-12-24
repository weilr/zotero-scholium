"""What applied_keys.json remembers between runs: each configuration's own part of it, whatever a chat wrote in between; the
annotations the user deleted; a write that was killed or that failed half-way; and a neighbouring line, which is not the
same place. Every run uses the in-memory local API; nothing reaches a socket."""
import json

import pymupdf
import pytest

from test_parts import preview
from test_rewrite_in_place import S1, S2, S3, UpdatingApi, annotations, hl, record, run
from test_rewrite_in_place import paper  # noqa: F401 (a fixture)
from zotero_scholium import cli

ONE, TWO, THREE = hl((S1, "该方法提升了每个基准上的结果。")), hl((S2, "另一句话。")), hl((S3, "第三句。"))


def chat(paper, monkeypatch, capsys, api, highlights, *args, **more):
    """Another configuration of the same output folder, as the plugin's chat has one."""
    path = paper[0] / "config-chat.json"
    path.write_text(json.dumps(dict({"pdf": paper[1], "item_key": "ITEM", "attachment_key": "ATT", "out_dir": str(paper[0] / "out"),
                                     "preview_pages": [], "highlights": highlights}, **more), ensure_ascii=False), encoding="utf8")
    monkeypatch.setattr(cli, "pick_backend", lambda *a: ("api", api, "test API"))
    try:
        cli.main(["--config", str(path), "--apply", *args])
    except SystemExit:
        pass
    return json.loads(capsys.readouterr().out)


def comments(api):
    return {a["annotationText"]: a["annotationComment"] for a in annotations(api).values()}


def lines(paper, *texts, leading=11):
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, text in enumerate(texts):
            page.insert_text((72, 120 + i * leading), text, fontsize=10)
        doc.save(paper[1])


@pytest.mark.parametrize("showings", [1, 2])
def test_a_chats_write_between_the_parts_leaves_the_set_going(paper, monkeypatch, capsys, showings):
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE)
    assert chat(paper, monkeypatch, capsys, api, THREE)["applied"] is True
    if showings == 2:
        assert preview(paper, monkeypatch, capsys, api, ONE + TWO)["rewrite"] == {"created": 1, "updated": 0, "kept": 1, "removed": 0}
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    assert not code and report["applied"] is True and report["rewrite"]["removed"] == 0
    assert sorted(a["annotationText"] for a in annotations(api).values()) == sorted([S1, S2, S3]), "none twice, the chat's untouched"
    # a first part that comes after the whole set is too late, whatever the chat wrote since
    chat(paper, monkeypatch, capsys, api, ONE, "--accept", "duplicate_existing,user_overlap")
    assert preview(paper, monkeypatch, capsys, api, ONE)["superseded"] is True


def test_what_the_user_deleted_from_a_first_part_stays_deleted_after_a_chat(paper, monkeypatch, capsys):
    api = UpdatingApi()
    preview(paper, monkeypatch, capsys, api, ONE + TWO)
    del api.rows[next(k for k, a in annotations(api).items() if a["annotationText"] == S1)]
    chat(paper, monkeypatch, capsys, api, THREE)
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    assert not code and [x["text"] for x in report["left_out"]] == [S1[:60]] and set(comments(api)) == {S2, S3}


def test_a_correction_after_a_chats_write_is_not_held_back(paper, monkeypatch, capsys):
    """A sentence the correction drops is the configuration's own, though the chat wrote last."""
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    chat(paper, monkeypatch, capsys, api, THREE)
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + THREE, "cleanup": True}, "--apply", api=api)
    assert not code and report["applied"] is True and set(comments(api)) == {S1, S3}


def test_a_deleted_annotation_does_not_come_back_with_a_correction(paper, monkeypatch, capsys):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE + TWO + THREE}, "--apply", api=api)
    del api.rows["NEW1"]
    better = dict(TWO[0], comment="又一句话。")
    for _ in range(2):   # the record keeps it
        code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + [better] + THREE, "cleanup": True}, "--apply", api=api)
        assert not code and comments(api) == {S2: "又一句话。", S3: "第三句。"}
        assert "--accept user_deleted" in report["left_out"][0]["reason"]
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + [better] + THREE, "cleanup": True}, "--apply", "--accept", "user_deleted", api=api)
    assert not code and set(comments(api)) == {S1, S2, S3} and "left_out" not in report and "deleted" not in record(paper)


def test_a_set_whose_annotations_were_all_cleared_is_written_anew(paper, monkeypatch, capsys):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    for k in list(annotations(api)):
        del api.rows[k]
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO, "cleanup": True}, "--apply", api=api)
    assert not code and set(comments(api)) == {S1, S2} and "left_out" not in report


def test_the_same_sentence_on_another_page_is_not_the_deleted_one(paper, monkeypatch, capsys):
    with pymupdf.open() as doc:
        for _ in range(2):
            doc.new_page().insert_text((72, 120), S1)
        doc.save(paper[1])
    api, both = UpdatingApi(), [dict(ONE[0], page=1), dict(ONE[0], page=2)]
    run(paper, monkeypatch, capsys, {"highlights": both}, "--apply", api=api)
    del api.rows["NEW1"]
    run(paper, monkeypatch, capsys, {"highlights": both, "cleanup": True}, "--apply", api=api)
    assert [json.loads(a["annotationPosition"])["pageIndex"] for a in annotations(api).values()] == [1]


@pytest.mark.parametrize("theirs", ["tag", "chat"])
def test_a_highlight_on_the_next_line_does_not_take_the_place_of_another(paper, monkeypatch, capsys, theirs):
    """Lines set close: the boxes of the words of two lines overlap by more than two points."""
    lines(paper, S1, S2, S3)
    api = UpdatingApi()
    if theirs == "chat":
        chat(paper, monkeypatch, capsys, api, ONE)
    else:
        run(paper, monkeypatch, capsys, {"highlights": ONE}, "--apply", api=api)
        api.rows["NEW1"]["data"]["tags"].append({"tag": "important"})
    before = json.dumps(annotations(api), sort_keys=True)
    code, report = run(paper, monkeypatch, capsys, {"highlights": TWO, "cleanup": True}, "--apply", api=api)
    assert code == 2 and report["applied"] is False and json.dumps(annotations(api), sort_keys=True) == before
    assert [w["kind"] for w in report["style_warnings"]] == [{"tag": "user_edit", "chat": "cleanup_other"}[theirs]]


@pytest.mark.parametrize(("words", "asks"), [("这一节只在一个数据集上做了比较，结论还不够稳。", False), ("作者没有给出显存的数字。", True)])
def test_the_tag_on_a_margin_note_goes_with_its_words(paper, monkeypatch, capsys, words, asks):
    """A note reworded in its place keeps the user's tag; another note in that place does not get it."""
    api = UpdatingApi()
    note = lambda text: {"summaries": [{"page": 1, "anchor": S1, "text": text}], "cleanup": True}
    run(paper, monkeypatch, capsys, note("这一节只在一个数据集上做了比较，结论不够稳。"), "--apply", api=api)
    api.rows["NEW1"]["data"]["tags"].append({"tag": "todo"})
    code, report = run(paper, monkeypatch, capsys, note(words), "--apply", api=api)
    assert [w["kind"] for w in report.get("style_warnings") or []] == (["user_edit"] if asks else [])
    assert annotations(api)["NEW1"]["annotationComment"] == ("这一节只在一个数据集上做了比较，结论不够稳。" if asks else words)


@pytest.mark.parametrize("what", ["create", "update"])
def test_a_write_that_was_killed_is_the_tools_own(paper, monkeypatch, capsys, what):
    api = UpdatingApi()
    if what == "update":
        run(paper, monkeypatch, capsys, {"highlights": ONE}, "--apply", api=api)
    real = getattr(api, what)

    def killed(items):
        real(items)
        raise KeyboardInterrupt
    monkeypatch.setattr(api, what, killed)
    second = [dict(ONE[0], comment="该方法改进了每个基准上的结果。")]
    with pytest.raises(KeyboardInterrupt):
        run(paper, monkeypatch, capsys, {"highlights": second, "cleanup": True}, "--apply", api=api)
    capsys.readouterr()
    monkeypatch.setattr(api, what, real)
    assert comments(api) == {S1: second[0]["comment"]} and "intent" in record(paper)
    third = [dict(ONE[0], comment="该方法提高了每个基准上的结果。")]
    code, report = run(paper, monkeypatch, capsys, {"highlights": third, "cleanup": True}, "--apply", api=api)
    assert not code and report["applied"] is True and comments(api) == {S1: third[0]["comment"]} and "intent" not in record(paper)


def test_a_change_of_the_users_after_a_killed_write_is_still_theirs(paper, monkeypatch, capsys):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE}, "--apply", api=api)
    real = api.update
    monkeypatch.setattr(api, "update", lambda items: (real(items), (_ for _ in ()).throw(KeyboardInterrupt())))
    with pytest.raises(KeyboardInterrupt):
        run(paper, monkeypatch, capsys, {"highlights": [dict(ONE[0], comment="第二版。")], "cleanup": True}, "--apply", "--allow-warnings", api=api)
    capsys.readouterr()
    monkeypatch.setattr(api, "update", real)
    api.rows["NEW1"]["data"]["annotationComment"] = "我自己写的。"
    code, report = run(paper, monkeypatch, capsys, {"highlights": [dict(ONE[0], comment="第三版的译文在这里。")], "cleanup": True}, "--apply", api=api)
    assert code == 2 and "user_edit" in [w["kind"] for w in report["style_warnings"]] and comments(api) == {S1: "我自己写的。"}


@pytest.mark.parametrize("change", [{"annotationColor": "#a28ae5"}, {"annotationPosition": None}])
def test_what_the_user_changes_after_a_killed_write_is_theirs(paper, monkeypatch, capsys, change):
    """A colour or a place, which the write itself did not set so."""
    api = UpdatingApi()
    real = api.create
    monkeypatch.setattr(api, "create", lambda items: (real(items), (_ for _ in ()).throw(KeyboardInterrupt())))
    with pytest.raises(KeyboardInterrupt):
        run(paper, monkeypatch, capsys, {"highlights": ONE}, "--apply", api=api)
    capsys.readouterr()
    monkeypatch.setattr(api, "create", real)
    data = api.rows["NEW1"]["data"]
    if change.get("annotationPosition", 0) is None:
        pos = json.loads(data["annotationPosition"])
        pos["rects"] = [[r[0] + 40, r[1], r[2] + 40, r[3]] for r in pos["rects"]]
        change = {"annotationPosition": json.dumps(pos)}
    data.update(change)
    before = dict(data)
    code, report = run(paper, monkeypatch, capsys, {"highlights": [dict(ONE[0], comment="第二版的译文在这里。")], "cleanup": True}, "--apply", api=api)
    after = api.rows["NEW1"]["data"]
    assert code == 0 and [k["keys"] for k in report["users_kept"]] == [["NEW1"]] and after["annotationComment"] == "第二版的译文在这里。"
    assert all(after[f] == before[f] for f in ("annotationColor", "annotationPosition"))


def test_a_killed_removal_is_not_the_users(paper, monkeypatch, capsys):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    real = api.delete
    monkeypatch.setattr(api, "delete", lambda *a, **k: (real(*a, **k), (_ for _ in ()).throw(KeyboardInterrupt())))
    with pytest.raises(KeyboardInterrupt):
        run(paper, monkeypatch, capsys, {"highlights": ONE, "cleanup": True}, "--apply", api=api)
    capsys.readouterr()
    monkeypatch.setattr(api, "delete", real)
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO, "cleanup": True}, "--apply", api=api)
    assert not code and set(comments(api)) == {S1, S2} and "left_out" not in report


@pytest.mark.parametrize("kind", ["region", "highlight"])
def test_only_the_one_the_user_deleted_is_left_out(paper, monkeypatch, capsys, kind):
    """Two alike on a page: framed areas have no text, and a phrase may be highlighted at two places."""
    with pymupdf.open() as doc:
        doc.new_page()
        for y in (120, 300):
            doc[0].insert_text((72, y), S1)
        doc[0].insert_text((72, 500), S2)
        doc.save(paper[1])
    two = ({"regions": [{"page": 1, "rect": [60, 100, 300, 140]}, {"page": 1, "rect": [60, 280, 300, 320]}]} if kind == "region" else
           {"highlights": [dict(ONE[0], occurrence=1), dict(ONE[0], occurrence=2)]})
    more = lambda words: dict(two, highlights=two.get("highlights", []) + [dict(TWO[0], comment=words)])
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, more("另一句话。"), "--apply", api=api)
    alike = [k for k, a in annotations(api).items() if a.get("annotationText") != S2]
    assert len(alike) == 2
    kept = json.loads(annotations(api)[alike[1]]["annotationPosition"])["rects"]
    del api.rows[alike[0]]
    for words in ("又一句话。", "再改一次的话。"):
        code, report = run(paper, monkeypatch, capsys, dict(more(words), cleanup=True), "--apply", api=api)
        assert not code and len(report["left_out"]) == 1 and report["rewrite"]["removed"] == 0
        assert [json.loads(a["annotationPosition"])["rects"] for k, a in annotations(api).items() if k in alike] == [kept] and len(annotations(api)) == 2


def twice(paper):
    with pymupdf.open() as doc:
        doc.new_page()
        for y, text in ((120, S1), (300, S2), (500, S1)):
            doc[0].insert_text((72, y), text)
        doc.save(paper[1])
    return dict(ONE[0], occurrence=1, comment="前一处。"), dict(ONE[0], occurrence=2, comment="后一处。")


def test_the_same_words_elsewhere_are_not_the_deleted_ones(paper, monkeypatch, capsys):
    """Which of two equal sentences the user deleted, only its place says; and the other one, written later, does not undo it."""
    first, second = twice(paper)
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": TWO + [second]}, "--apply", api=api)
    del api.rows["NEW2"]
    for words in ("另一句话。", "又改了的一句话。"):
        code, report = run(paper, monkeypatch, capsys, {"highlights": [dict(TWO[0], comment=words), first, second], "cleanup": True}, "--apply", api=api)
        assert not code and len(report["left_out"]) == 1 and sorted(a["annotationComment"] for a in annotations(api).values()) == sorted([words, "前一处。"])


def test_a_corrected_frame_is_not_the_deleted_one(paper, monkeypatch, capsys):
    api, frame = UpdatingApi(), lambda *r: {"regions": [{"page": 1, "rect": list(r)}], "highlights": TWO}
    run(paper, monkeypatch, capsys, frame(60, 100, 300, 140), "--apply", api=api)
    del api.rows[next(k for k, a in annotations(api).items() if a["annotationType"] == "image")]
    code, report = run(paper, monkeypatch, capsys, dict(frame(60, 200, 400, 300), cleanup=True), "--apply", api=api)
    assert not code and "left_out" not in report and report["rewrite"]["created"] == 1


def test_a_chats_highlight_of_the_same_words_elsewhere_is_asked_about(paper, monkeypatch, capsys):
    first, second = twice(paper)
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": TWO}, "--apply", api=api)
    chat(paper, monkeypatch, capsys, api, [first])
    code, report = run(paper, monkeypatch, capsys, {"highlights": TWO + [second], "cleanup": True}, "--apply", api=api)
    assert code == 2 and [w["kind"] for w in report["style_warnings"]] == ["cleanup_other"] and len(annotations(api)) == 2


def test_what_the_user_deletes_after_a_stopped_write_stays_deleted(paper, monkeypatch, capsys):
    api = UpdatingApi()
    real = api.create
    monkeypatch.setattr(api, "create", lambda items: (real(items), (_ for _ in ()).throw(KeyboardInterrupt())))
    with pytest.raises(KeyboardInterrupt):
        run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    capsys.readouterr()
    monkeypatch.setattr(api, "create", real)
    del api.rows["NEW1"]
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO, "cleanup": True}, "--apply", api=api)
    assert not code and set(comments(api)) == {S2} and len(report["left_out"]) == 1


def test_a_write_whose_answer_was_lost_is_remembered(paper, monkeypatch, capsys):
    api = UpdatingApi()
    real = api.create
    monkeypatch.setattr(api, "create", lambda items: (real(items), ([], [{"message": "create failed (HTTP 0): timed out"}]))[1])
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE}, "--apply", api=api)
    assert code == 2 and "intent" in record(paper)
    monkeypatch.setattr(api, "create", real)
    code, report = run(paper, monkeypatch, capsys, {"highlights": [dict(ONE[0], comment="第二版的译文在这里。")], "cleanup": True}, "--apply", api=api)
    assert not code and report["rewrite"] == {"created": 0, "updated": 1, "kept": 0, "removed": 0}


def test_a_set_cleared_and_another_written_forgets_the_first(paper, monkeypatch, capsys):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    for k in list(annotations(api)):
        del api.rows[k]
    run(paper, monkeypatch, capsys, {"highlights": THREE, "cleanup": True}, "--apply", api=api)
    code, report = run(paper, monkeypatch, capsys, {"highlights": THREE + TWO, "cleanup": True}, "--apply", api=api)
    assert not code and set(comments(api)) == {S2, S3} and "left_out" not in report


def test_a_restored_annotation_is_there_again(paper, monkeypatch, capsys):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    gone = api.rows.pop("NEW1")
    chat(paper, monkeypatch, capsys, api, THREE)
    api.rows["NEW1"] = gone
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + TWO + THREE, "cleanup": True}, "--apply", api=api)
    assert not code and report["rewrite"] == {"created": 0, "updated": 0, "kept": 3, "removed": 0} and "NEW1" in annotations(api)


def test_a_deleted_sentence_the_chat_wrote_again_stays(paper, monkeypatch, capsys):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    del api.rows["NEW1"]
    chat(paper, monkeypatch, capsys, api, ONE)
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE + [dict(TWO[0], comment="又一句话。")], "cleanup": True}, "--apply", api=api)
    assert not code and comments(api) == {S1: ONE[0]["comment"], S2: "又一句话。"} and "left_out" not in report


def test_a_first_part_is_shown_after_a_whole_set_that_was_refused(paper, monkeypatch, capsys):
    api = UpdatingApi()
    real = api.create

    def refused(items):
        raise RuntimeError("database is locked")
    monkeypatch.setattr(api, "create", refused)
    run(paper, monkeypatch, capsys, {"highlights": ONE}, "--apply", api=api)
    monkeypatch.setattr(api, "create", real)
    assert preview(paper, monkeypatch, capsys, api, ONE)["applied"] is True


def test_a_removal_that_failed_is_tried_again_without_asking(paper, monkeypatch, capsys):
    api = UpdatingApi()
    run(paper, monkeypatch, capsys, {"highlights": ONE + TWO}, "--apply", api=api)
    real = api.delete

    def locked(*a, **k):
        raise RuntimeError("database is locked")
    monkeypatch.setattr(api, "delete", locked)
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE, "cleanup": True}, "--apply", api=api)
    assert report["applied"] == "partial" and record(paper)["pendingKeys"] == ["NEW2"]
    monkeypatch.setattr(api, "delete", real)
    code, report = run(paper, monkeypatch, capsys, {"highlights": ONE, "cleanup": True}, "--apply", api=api)
    assert not code and report["applied"] is True and set(comments(api)) == {S1} and "pendingKeys" not in record(paper)


def test_a_write_that_wrote_nothing_leaves_the_record_as_it_was(paper, monkeypatch, capsys):
    api = UpdatingApi()
    real = api.create
    monkeypatch.setattr(api, "create", lambda items: ([], [{"message": "refused"}]))
    code, _ = run(paper, monkeypatch, capsys, {"highlights": ONE}, "--apply", api=api)
    assert code == 2 and not (paper[0] / "out" / "applied_keys.json").exists()
    monkeypatch.setattr(api, "create", real)
    run(paper, monkeypatch, capsys, {"highlights": ONE}, "--apply", api=api)
    before = record(paper)
    monkeypatch.setattr(api, "create", lambda items: ([], [{"message": "refused"}]))
    run(paper, monkeypatch, capsys, {"highlights": TWO}, "--apply", api=api)
    assert record(paper) == before


def test_a_removal_whose_answer_was_lost_is_not_a_failure(monkeypatch):
    api, sent, there = cli.LocalApi.__new__(cli.LocalApi), [], {"K1", "K2"}
    api.key, api.keys, api.server_id, api.lib, api.lock = "k", {}, "SID", "/api/users/0", None
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)

    def http(method, path, body=None, headers=None, timeout=60):
        if method == "GET":
            return 200, {"Last-Modified-Version": "7"}, "[]"
        sent.append(path)
        there.clear()
        return 0, {}, "timed out"
    monkeypatch.setattr(cli, "http", http)
    calls = []

    def check(batch):
        calls.append(list(batch))
        if len(calls) > 1 and not there:
            raise cli.AlreadyGone
    assert api.delete(["K1", "K2"], check=check) == 2 and len(sent) == 1
