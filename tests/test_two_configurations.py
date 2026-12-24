"""Two configurations write to one paper, an annotation's and a chat's, and the user changes things in between: each run touches only
what its configuration wrote, loses no word of the user's, writes nothing twice, and reports what it did. The in-memory local API
stands in for Zotero."""
import collections
import json
import random
import shutil

import pymupdf
import pytest

from test_rewrite_in_place import UpdatingApi, annotations
from test_rewrite_safety import bump
from zotero_scholium import cli

S = ["The method improves the result on every benchmark.", "Another sentence written in an earlier session.", "A third sentence that a later run adds to the set.",
     "Errors fall with the number of samples in the test.", "Two data sets were used in all of the experiments.", "The authors leave the last case to future work."]
LONG = "这一段把方法讲得很长，说明了它怎样在每个基准上提升结果，也说明了哪些条件下不成立，还给出了作者的理由和他们没有验证的部分。" * 2
mark = lambda i, comment: {"page": 1, "text": S[i], "comment": comment}
note = lambda i, text: {"page": 1, "anchor": S[i], "text": text}


@pytest.fixture
def two(tmp_path, monkeypatch, capsys):
    """write(name, highlights, summaries, ...): one run of a configuration; api: what is in Zotero."""
    pdf = tmp_path / "paper.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, s in enumerate(S):
            page.insert_text((72, 90 + 125 * i), s)
        doc.save(pdf)

    class Two:
        api = UpdatingApi()

        def fresh(self):
            shutil.rmtree(tmp_path / "out", ignore_errors=True)
            self.api = UpdatingApi()

        def write(self, name, highlights=(), summaries=(), *args, **more):
            monkeypatch.setattr(cli, "pick_backend", lambda *a: ("api", self.api, "test API"))
            path = tmp_path / f"{name}.json"
            path.write_text(json.dumps({"pdf": str(pdf), "item_key": "ITEM", "attachment_key": "ATT", "out_dir": str(tmp_path / "out"), "preview_pages": [],
                                        **({"highlights": list(highlights)} if highlights else {}), **({"summaries": list(summaries)} if summaries else {}), **more}, ensure_ascii=False), encoding="utf8")
            try:
                cli.main(["--config", str(path), "--apply", *args])
            except SystemExit:
                pass
            return json.loads(capsys.readouterr().out)

        def now(self):
            return {k: a["annotationComment"] for k, a in annotations(self.api).items()}
    return Two()


def kinds(report):
    return [w["kind"] for w in report.get("style_warnings", []) if w["kind"] != "core_count"]


def test_a_note_at_a_sentence_where_the_chat_has_one(two):
    two.write("main", [mark(0, "第一句译文。")])
    two.write("chat", [], [note(1, "对话写的边注，讲了另一句话。")])
    report = two.write("main", [mark(0, "第一句译文。")], [note(1, "这里的新边注说的是别的事。")])
    assert report["applied"] is True and two.now() == {"NEW1": "第一句译文。", "NEW2": "对话写的边注，讲了另一句话。", "NEW3": "这里的新边注说的是别的事。"}
    # and a redo of the one asks before it deletes the other's
    report = two.write("main", [mark(0, "第一句译文。")], [note(1, "又换了一种说法，还是说这件事。")], cleanup=True)
    assert report["applied"] is False and [w["keys"] for w in report["style_warnings"] if w["kind"] == "cleanup_other"] == [["NEW2"]]


def test_a_sentence_the_chat_highlighted_is_refused(two):
    two.write("main", [mark(0, "第一句译文。")])
    two.write("chat", [mark(1, "对话写的译文。")])
    report = two.write("main", [mark(0, "第一句译文。"), mark(1, "主配置的译文。")])
    assert report["applied"] is False and kinds(report) == ["duplicate_existing"] and two.now()["NEW2"] == "对话写的译文。" and "changes" not in report


def test_a_longer_note_beside_the_chats_is_changed_and_the_chats_stays_where_it_is(two):
    two.write("main", [mark(0, "第一句译文。")], [note(0, "短边注。")])
    two.write("chat", [], [note(0, "对话写的边注，在主配置那条旁边。")])
    place = annotations(two.api)["NEW3"]["annotationPosition"]
    report = two.write("main", [mark(0, "第一句译文。")], [note(0, LONG)])
    assert report["applied"] is True and report["rewrite"] == {"created": 0, "updated": 1, "kept": 1, "removed": 0} and two.now()["NEW2"] == LONG
    assert annotations(two.api)["NEW3"]["annotationPosition"] == place and two.api.deleted == []
    before = annotations(two.api)["NEW2"]["annotationPosition"]
    two.write("main", [mark(0, "第一句译文。")], [note(0, LONG)])
    assert annotations(two.api)["NEW2"]["annotationPosition"] == before, "nothing changed: nothing moves"


@pytest.mark.parametrize("cleanup", [True, False])
def test_two_notes_with_the_same_words_are_told_by_their_sentence(two, cleanup):
    two.write("main", [], [note(0, "一条边注。"), note(2, "一条边注。")], "--accept", "same_comment,duplicate_comment,repeated")
    bump(two.api, "NEW2", annotationComment="用户给其中一条写的话。")
    report = two.write("main", [], [note(0, "工具改了第一条。"), note(2, "一条边注。")], cleanup=cleanup)
    assert report["applied"] is True and kinds(report) == [] and two.now() == {"NEW1": "工具改了第一条。", "NEW2": "用户给其中一条写的话。"}


@pytest.mark.parametrize("change", [{"annotationColor": "#5fb236"}, {"tags": [{"tag": "zotero-scholium"}, {"tag": "todo"}]}], ids=["colour", "tag"])
def test_other_words_under_the_users_colour_or_tag_are_asked_and_not_written_beside_it(two, change):
    two.write("main", [], [note(0, "这一节只在一个数据集上做了比较。")])
    bump(two.api, "NEW1", **change)
    report = two.write("main", [], [note(0, "作者没有给出显存。")])
    assert report["applied"] is False and kinds(report) == ["user_edit"] and two.now() == {"NEW1": "这一节只在一个数据集上做了比较。"}


def test_what_an_earlier_run_wrote_stays_its_own(two):
    two.write("main", [mark(0, "第一句译文。")])
    two.write("main", [mark(1, "第二句译文。")])   # new entries only
    report = two.write("main", [mark(1, "第二句译文。")], cleanup=True)
    assert report["applied"] is True and two.api.deleted == ["NEW1"] and kinds(report) == []


def test_a_change_that_did_not_happen_is_not_named(two):
    two.write("main", [mark(0, "第一句译文。"), mark(1, "第二句译文。")])
    two.api.update = lambda changes: ([], [{"key": "NEW1", "message": "version conflict"}])
    report = two.write("main", [mark(0, "改过的译文。"), mark(1, "第二句译文。"), mark(2, "第三句译文。")])
    assert report["applied"] == "partial" and "changes" not in report


def test_words_the_user_changes_after_a_killed_write_do_not_hide_whose_it_is(two):
    real = two.api.create

    def killed(items):
        real(items)
        raise KeyboardInterrupt
    two.api.create = killed
    with pytest.raises(KeyboardInterrupt):
        two.write("main", [mark(0, "第一句译文。")])
    two.api.create = real
    bump(two.api, "NEW1", annotationComment="我自己的译文。")
    report = two.write("main", [mark(0, "第一句译文。"), mark(1, "第二句译文。")])
    assert report["applied"] is True and two.now() == {"NEW1": "我自己的译文。", "NEW2": "第二句译文。"}


@pytest.mark.parametrize("seeds", [range(0, 12), range(12, 24)], ids=["a", "b"])
def test_at_random(two, seeds):
    """Entries added, changed, dropped; runs with and without cleanup; the user edits, colours, tags, moves and deletes."""
    for seed in seeds:
        rnd, log, owner, serial = random.Random(seed), [], {}, 0
        two.fresh()
        confs = {"main": {}, "chat": {}}
        for _ in range(12):
            before = {k: dict(a) for k, a in annotations(two.api).items()}
            if rnd.random() < 0.3 and before:
                key, what = rnd.choice(sorted(before)), rnd.choice(["comment", "color", "tag", "move", "delete"])
                serial += 1
                log.append((what, key))
                if what == "comment":
                    bump(two.api, key, annotationComment=f"我自己写的第{serial}种说法。")
                elif what == "color":
                    bump(two.api, key, annotationColor="#5fb236")
                elif what == "tag":
                    bump(two.api, key, tags=two.api.rows[key]["data"]["tags"] + [{"tag": "mine"}])
                elif what == "delete":
                    del two.api.rows[key]
                elif before[key]["annotationType"] == "text":
                    pos = json.loads(before[key]["annotationPosition"])
                    pos["rects"] = [[r[0], r[1] - 20, r[2], r[3] - 20] for r in pos["rects"]]
                    bump(two.api, key, annotationPosition=json.dumps(pos))
                continue
            name = rnd.choice(["main", "main", "chat"])
            conf, other = confs[name], confs["chat" if name == "main" else "main"]
            for _ in range(rnd.choice([0, 1, 2])):
                serial += 1
                entry = rnd.choice(["mark", "note"]), rnd.randrange(6)
                if entry in conf and rnd.random() < 0.4 and len(conf) > 1:
                    del conf[entry]
                elif entry[0] == "note" or entry not in other:
                    conf[entry] = rnd.choice(["该方法提升了结果%d。", "这段给出数据，也说明了作者没有验证的那部分条件%d。"]) % serial
            if not conf:
                continue
            cleanup = rnd.random() < 0.3
            report = two.write(name, [mark(i, c) for (k, i), c in conf.items() if k == "mark"], [note(i, c) for (k, i), c in conf.items() if k == "note"],
                               "--accept", "layout,same_comment,duplicate_comment,repeated,user_overlap", cleanup=cleanup)
            log.append((name, cleanup, dict(conf), report["applied"], report.get("apply_error")))
            after = annotations(two.api)
            created, lost = set(after) - set(before), set(before) - set(after)
            changed = {k for k in set(before) & set(after) if any(before[k].get(f) != after[k].get(f) for f in ("annotationComment", "annotationColor", "annotationPosition", "annotationText"))}
            owner.update({k: name for k in created})
            assert not [k for k in lost | changed if owner[k] != name], (seed, log, "another configuration's")
            assert cleanup or not lost, (seed, log, "deleted without cleanup")
            for k, a in before.items():
                if a["annotationComment"].startswith("我自己"):
                    assert k in after and after[k]["annotationComment"] == a["annotationComment"], (seed, log, "the user's words")
                if {"tag": "mine"} in a.get("tags", []):
                    assert k in after and {"tag": "mine"} in after[k]["tags"], (seed, log, "the user's tag")
            twice = [t for t, n in collections.Counter(a["annotationText"] for a in after.values() if a["annotationType"] == "highlight").items() if n > 1]
            assert not twice, (seed, log, twice)
            if report["applied"] is True:
                said = report.get("changes", {})
                assert [len(said.get(k, [])) for k in ("added", "changed", "deleted")] == [len(created), len(changed), len(lost)], (seed, log, said)
            else:
                assert not (created or lost or changed) and "changes" not in report, (seed, log, "refused, and yet written")
