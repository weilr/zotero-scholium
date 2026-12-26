"""Sentences that PyMuPDF's blocks cut: text set with wide spacing, a column's end, a formula's indices; and what is not one
sentence. The numbers of the sentences stay those an earlier answer cited when the paper is extracted again."""
import ast
import json
import re
from pathlib import Path

import pymupdf
import pytest

from zotero_scholium import cli

BODY = ["The network keeps the state of every passage and", "passes it on to the next one in the order of the", "text, so that later passages can use the evidence",
        "found before. We train it on three data sets with", "the same split and report the mean of five runs of"]
FIRST = ("The network keeps the state of every passage and passes it on to the next one in the order of the text, so that later passages "
         "can use the evidence found before.")
REST = ["every model with its own seed on the same net-", "work. The spread is small."]
OVER = "every model with its own seed on the same network."
SECOND = "We train it on three data sets with the same split and report the mean of five runs of"
CHINESE = ["本文提出残差门控检索网络，它在片段之间传递一个低维的状态向量，并用门控", "机制决定保留多少历史信息。在三个公开数据集上，两部分的权重分别为一点零和",
           "0.3，召回率比最强的基线平均高出四个百分点，说明收益来自对历史信息的筛", "选。"]


RUNNING = ["The network keeps the state of every passage and passes it on", "to the next one in the order of the text so that later ones can",
           "use the evidence found before and the gate decides how much of", "it is kept at every single step which agrees with the way people"]


def put(page, x, y, lines, size=10, pitch=1.2, font="helv"):
    for i, line in enumerate(lines):
        page.insert_text((x, y + i * size * pitch), line, fontsize=size, fontname=font)


def sentences(tmp_path, draw):
    path = str(tmp_path / "p.pdf")
    with pymupdf.open() as doc:
        doc.new_page()
        draw(doc[0])
        doc.save(path)
    items = cli.sentence_rects(path, cli.extract_sentences(path))
    assert all("rects" in i for i in items if "id" in i), "each one is found on the page"
    return [i["text"] for i in items if "id" in i]


@pytest.mark.parametrize("pitch", [1.2, 1.6, 2.0, 2.6])
def test_the_line_spacing_does_not_matter(tmp_path, pitch):
    assert sentences(tmp_path, lambda p: put(p, 60, 100, BODY + ["every model."], pitch=pitch)) == [FIRST, SECOND + " every model."]


@pytest.mark.parametrize("pitch", [1.3, 1.8, 2.4])
def test_nor_in_a_chinese_thesis(tmp_path, pitch):
    assert sentences(tmp_path, lambda p: put(p, 60, 100, CHINESE, size=11, pitch=pitch, font="china-s")) == [
        "本文提出残差门控检索网络，它在片段之间传递一个低维的状态向量，并用门控机制决定保留多少历史信息。",
        "在三个公开数据集上，两部分的权重分别为一点零和0.3，召回率比最强的基线平均高出四个百分点，说明收益来自对历史信息的筛选。"]


def test_a_sentence_goes_on_in_the_next_column(tmp_path):
    def draw(p):
        put(p, 50, 640, BODY)
        put(p, 310, 100, ["every model. The spread of the runs is small."])
    assert sentences(tmp_path, draw) == [FIRST, SECOND + " every model.", "The spread of the runs is small."]


def test_a_sentence_goes_on_behind_the_indices_of_a_formula(tmp_path):
    start = "The class function of the set of points x = {x"
    w = pymupdf.get_text_length(start, fontsize=10)

    def draw(p):
        put(p, 50, 100, [start])
        put(p, 50 + w, 96, ["N"], size=6)
        put(p, 50 + w + 1, 103, ["i=1"], size=6)
        put(p, 50 + w + 12, 100, ["} is defined by the gate."])
    got = sentences(tmp_path, draw)
    assert len(got) == 1 and got[0].startswith("The class function") and got[0].endswith("is defined by the gate.")


@pytest.mark.parametrize(("lines", "parts"), [
    (BODY + ["L = min x + y", "where x is the state and y the cost of a step."], 4),                     # a formula of its own
    (["We make these contributions to the field in this", "• a gate that decides how much history is kept", "• a data set of questions about several passages",
      "• an analysis of the cost of every single step of"], 4),
    (["Method Recall Time Memory", "Ours best 91.2 1.9 200", "ColBERT late interaction 87.0 14.7 900", "dense baseline 80.1 1.2 180"], 4),
    (BODY[:3] + ["Figure 3: the recall of every method on the data", "sets of the paper and on their mean."], 2),
])
def test_lines_that_are_no_sentence_stay_apart(tmp_path, lines, parts):
    assert len(sentences(tmp_path, lambda p: put(p, 60, 100, lines, pitch=2))) == parts


@pytest.mark.parametrize("size", [8, 9])
def test_a_footnote_is_no_part_of_the_line_above_it(tmp_path, size):
    def draw(p):
        put(p, 60, 640, RUNNING)
        put(p, 60, 640 + 36 + 26, ["The code and the data sets are available at the address of the project."], size=size)
    assert sentences(tmp_path, draw)[-1].startswith("The code and")


@pytest.mark.parametrize(("heading", "font"), [("3.4. Influence of the size of the state on the recall at ten", "helv"), ("Influence of the size of the state on the recall at ten", "heit")])
def test_a_heading_in_the_texts_size_is_no_part_of_it(tmp_path, heading, font):
    def draw(p):
        put(p, 60, 100, RUNNING)
        put(p, 60, 160, [heading], font=font)
        put(p, 60, 178, ["The sparse baseline weighs every word of the question and", *RUNNING[1:]])
    assert heading in sentences(tmp_path, draw)


def test_the_lines_of_a_slide_stay_apart(tmp_path):
    lines = ["Every passage keeps a state of its own for the next", "Training takes three days on one machine of the lab", "Recall rises by four points on all of the data sets",
             "Memory use stays below the one of the old baseline"]
    assert sentences(tmp_path, lambda p: put(p, 60, 100, lines, size=11, pitch=2.2)) == lines


def test_a_raised_citation_ends_the_sentence(tmp_path):
    def draw(p):
        put(p, 60, 100, RUNNING[:3] + ["it is kept at every step and this agrees with what others found.12,13"])
        put(p, 60, 160, ["Another paragraph starts here and says what the gate is for."])
    assert sentences(tmp_path, draw)[-1] == "Another paragraph starts here and says what the gate is for."


@pytest.mark.parametrize("pitch", [1.2, 2.2])
def test_the_line_numbers_of_a_manuscript(tmp_path, pitch):
    """Numbers beside the lines are no part of the text, in the listing and where a highlight is looked for."""
    def draw(p):
        put(p, 90, 100, BODY + ["every model."] + ["Another sentence of the text follows on this line."], pitch=pitch)
        put(p, 50, 100, [str(i) for i in range(41, 48)], size=7, pitch=pitch * 10 / 7)
    assert sentences(tmp_path, draw) == [FIRST, SECOND + " every model.", "Another sentence of the text follows on this line."]
    out, missed = cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[],
                                 highlights=[{"page": 1, "text": FIRST}]))
    assert missed == [] and out[0]["text"] == FIRST and min(r[0] for r in out[0]["position"]["rects"]) > 85


LINE = "A line of the text that runs up to the edge of its column"


@pytest.mark.parametrize("cells", [
    # a table: names, epochs, layers, a value
    [[("Shared encoder, run number %d of all" % i, 60, 240), (str(5 * i), 300, 312), (str(i), 360, 366), ("50.%d" % i, 420, 440)] for i in range(1, 13)],
    [[(str(1990 + i), 60, 80), (LINE, 100, 400)] for i in range(12)],                                       # the years of a chronology
    [[("The chapter about " + "one more " * (i % 4 + 1), 60, 160 + 40 * (i % 4)), (str(i + 11), 500, 512)] for i in range(12)],   # contents
    [[(str(i // 4 + 1), 60, 66)] * (i % 4 == 0) + [(LINE, 100, 400)] for i in range(32)],                    # a numbered list of long items
])
def test_other_columns_of_numbers_stay_in_the_text(cells):
    lines = [(t, (x0, 100 + 14 * i, x1, 110 + 14 * i)) for i, row in enumerate(cells) for t, x0, x1 in row]
    assert cli.line_numbers(lines) == set()


def test_a_caption_without_a_full_stop_ends_at_its_column(tmp_path):
    caption = ["Figure 3: The recall of the network for every number of", "passages that hold the evidence for the questions of the"]
    def draw(p):
        put(p, 50, 560, RUNNING[:3] + ["it is kept."])
        put(p, 50, 640, caption)
        put(p, 310, 100, ["state of the last passage goes to the next one, and the gate", "decides how much of it is kept."])
    assert sentences(tmp_path, draw)[-2:] == [" ".join(caption), "state of the last passage goes to the next one, and the gate decides how much of it is kept."]


def test_numbers_of_a_table_are_no_line_numbers():
    text = [("A line of the text that is long enough", (90, 100 + i * 12, 400, 110 + i * 12)) for i in range(8)]
    beside = [(str(i + 1), (50, 100 + i * 12, 56, 110 + i * 12)) for i in range(8)]
    assert cli.line_numbers(text + beside) == set(range(8, 16))
    assert cli.line_numbers(text + [(str(n), b) for (_, b), n in zip(beside, (12, 7, 90, 3, 55, 21, 4, 18))]) == set()
    assert cli.line_numbers(text + [(n, (200, b[1], 206, b[3])) for n, b in beside]) == set(), "inside the text"


@pytest.mark.parametrize(("text", "n"), [
    ("Сеть хранит состояние каждого отрывка. Ворота решают, сколько истории сохранить.", 2), ("Le réseau conserve son état. Évaluer la porte coûte peu.", 2),
    ("Η μέθοδος είναι απλή εδώ. Δοκιμάσαμε τρία σύνολα δεδομένων.", 2)])
def test_a_sentence_starts_with_a_capital_of_any_script(text, n):
    assert len(cli.split_sentences(text)) == n


def test_a_running_head_is_not_the_start_of_the_text(tmp_path):
    def draw(p):
        put(p, 60, 40, ["Under review as a conference paper of a venue"])
        put(p, 60, 66, ["refitting is done for the winning candidate only", "and the others are left as they are on the disk", "until the end of the search of all the runs we do."])
    assert sentences(tmp_path, draw)[0] == "Under review as a conference paper of a venue"


def two_pages(tmp_path, first, second):
    with pymupdf.open() as doc:
        doc.new_page(), doc.new_page()
        first(doc[0])
        second(doc[1])
        doc.save(tmp_path / "p.pdf")
    return cli.sentence_rects(str(tmp_path / "p.pdf"), cli.extract_sentences(str(tmp_path / "p.pdf")))


def test_a_sentence_over_the_page_break_is_one_highlight(tmp_path, capsys):
    """As Zotero keeps a passage selected over a page break: its rectangles on the first page and those on the next one."""
    def first(p):
        put(p, 60, 640, BODY)
        put(p, 60, 760, ["1 The code is available on the web."], size=7)
        put(p, 300, 800, ["11"], size=9)
    def second(p):
        put(p, 60, 60, ["Table 2: The recall of every method."], size=8)
        put(p, 60, 120, REST)
    items = [i for i in two_pages(tmp_path, first, second) if "id" in i]
    whole = SECOND + " " + OVER
    over = next(i for i in items if i.get("parts"))
    assert over["text"] == whole and over["page"] == 1 and len(over["rects"]) == 2 and len(over["nextRects"]) == 2
    assert [i["text"] for i in items if i["page"] == 2][-1] == "The spread is small.", "not listed a second time"
    data = extract(tmp_path)
    assert data["rules"] == cli.TEXT_RULES
    number = next(s["id"] for s in data["sentences"] if s.get("parts"))
    build = lambda **lists: cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[], **lists))
    for entry in ({"id": number}, {"page": 1, "text": whole}):
        out, missed = build(highlights=[dict(entry, comment="c")])
        assert missed == [] and out[0]["text"] == whole and out[0]["pageLabel"] == "1"
        pos = out[0]["position"]
        assert pos["pageIndex"] == 0 and [pytest.approx(r) for r in pos["rects"]] == over["rects"] and [pytest.approx(r) for r in pos["nextPageRects"]] == over["nextRects"]
    out, missed = build(summaries=[{"id": number, "text": "旁注。"}])
    assert missed == [] and out[0]["position"]["pageIndex"] == 0
    out, missed = build(highlights=[{"ids": [number, number + 1]}])   # the caption stands between them
    assert out == [] and "do not stand together" in missed[0]["reason"]


def test_a_range_of_sentences_may_hold_the_one_over_the_break(tmp_path, capsys):
    two_pages(tmp_path, lambda p: put(p, 60, 640, BODY), lambda p: put(p, 60, 120, REST))
    texts = {s["id"]: s["text"] for s in extract(tmp_path)["sentences"]}
    assert len(texts) == 3
    for ids, here, there in (([1, 2], 5, 2), ([2, 3], 2, 2), ([1, 3], 5, 2)):
        out, missed = cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[],
                                     highlights=[{"ids": ids}]))
        assert missed == [] and out[0]["text"] == " ".join(texts[i] for i in range(ids[0], ids[1] + 1))
        pos = out[0]["position"]
        assert pos["pageIndex"] == 0 and [len(pos["rects"]), len(pos["nextPageRects"])] == [here, there]


@pytest.mark.parametrize(("end", "start"), [
    (BODY[-1:], ["Another paragraph starts on the next page and has", "two lines of its own."]),        # a new sentence
    (["the same split and report the mean of five runs."], ["every model has its own seed and the spread of", "them is small."]),   # the first one ended
    (BODY[-1:], ["Under review as a paper"]),
    (BODY[-1:], ["size of the hidden state"]),                                # the cell of a table
    (BODY[-1:], ["gated retrieval networks"]),                                # a running head in lower case
    (BODY[-1:], ["initialize the weights;", "for each question of the set"]),   # the lines of an algorithm
])
def test_other_page_breaks_cut_nothing(tmp_path, end, start):
    items = two_pages(tmp_path, lambda p: put(p, 60, 700, BODY[:4] + end), lambda p: put(p, 60, 100, start))
    assert not [i for i in items if i.get("parts")]


def test_the_rest_of_a_chinese_paragraph_after_the_break():
    before, pieces, rest = cli.split_at_break("第一句说完了。两部分的权重分别为一点零和", "0.3，召回率比基线高。后面还有一句。")
    assert before == ["第一句说完了。"] and pieces == ("两部分的权重分别为一点零和", "0.3，召回率比基线高。") and rest == "后面还有一句。"
    assert cli.split_at_break("The first ends here.", "The second one starts there.") is None


@pytest.mark.parametrize("head", ["计算机研究与发展 2024 年第 3 期", "第一章 绪论", "参数取值"])
def test_a_chinese_sentence_goes_on_below_the_running_head(tmp_path, head):
    def page(lines, y, head=None):
        def draw(p):
            if head:
                p.insert_text((60, 60), head, fontsize=10, fontname="china-s")
            for i, s in enumerate(lines):
                p.insert_text((60, y + 14 * i), s, fontsize=10, fontname="china-s")
        return draw
    items = [i for i in two_pages(tmp_path, page(CHINESE[:1] * 3 + CHINESE[:2], 640), page(CHINESE[2:], 100, head)) if "id" in i]
    over = [i for i in items if i.get("parts")]
    assert len(over) == 1 and over[0]["text"].endswith("两部分的权重分别为一点零和0.3，召回率比最强的基线平均高出四个百分点，说明收益来自对历史信息的筛选。")
    assert "".join(over[0]["text"].split()).count("".join(head.split())) == 0 and over[0]["nextRects"]


def test_short_pieces_at_the_break_do_not_take_a_second_sentence(tmp_path):
    first = BODY[:3] + ["found before. We train it on three data sets and", "report the mean of all of the runs of the exper-"]
    items = two_pages(tmp_path, lambda p: put(p, 60, 700, first), lambda p: put(p, 60, 100, ["iments. The spread of the runs is small, and it", "is the same for every one of the three data sets."]))
    texts = [i["text"] for i in items]
    assert texts[1:] == ["We train it on three data sets and report the mean of all of the runs of the experiments.",
                         "The spread of the runs is small, and it is the same for every one of the three data sets."]
    first = BODY[:3] + ["found before. We train it and report the mean. The", ]
    items = two_pages(tmp_path, lambda p: put(p, 60, 700, first), lambda p: put(p, 60, 100, ["gate decides at every step how much of it is kept", "for the next one. The spread is small."]))
    assert [i["text"] for i in items][1:] == ["We train it and report the mean.", "The gate decides at every step how much of it is kept for the next one.", "The spread is small."]
    assert [i["page"] for i in items] == [1, 1, 1, 2] and items[2]["parts"][0] == "The" and len(items[2]["nextRects"]) == 2


def test_a_page_wholly_inside_one_sentence(tmp_path):
    """Its caption or the footnote of the page before is not taken for the beginning of what stands on the third page."""
    middle = ["every model with its own seed on the same network", "with the same split of the data and the same number", "of steps for each of the runs and the spread between"]
    with pymupdf.open() as doc:
        for _ in range(3):
            doc.new_page()
        put(doc[0], 60, 640, BODY)
        put(doc[1], 60, 60, ["Table 2: The recall of every method."], size=8)
        put(doc[1], 60, 700, middle)
        put(doc[2], 60, 60, ["all of them is small in every one of the settings", "that we have tried. The gate decides what is kept."])
        doc.save(tmp_path / "p.pdf")
    items = [i for i in cli.sentence_rects(str(tmp_path / "p.pdf"), cli.extract_sentences(str(tmp_path / "p.pdf"))) if "id" in i]
    over = [i for i in items if i.get("parts")]
    assert len(over) == 1 and over[0]["text"] == SECOND + " " + " ".join(middle) and len(over[0]["nextRects"]) == 3
    assert "Table 2: The recall of every method." in [i["text"] for i in items]


def test_the_piece_at_the_break_is_the_one_that_is_marked(tmp_path):
    """Its words stand elsewhere on the page as well: in a caption above it, in a footnote below."""
    def first(p):
        put(p, 60, 640, BODY)
        put(p, 60, 760, ["1 We train it on three data sets with the same split and report the mean of five runs of all."], size=7)
    def second(p):
        put(p, 60, 60, ["Table 2: The recall of the model. The best is bold."], size=8)
        put(p, 60, 120, ["model.", "The gate decides at every step how much is kept."])
    over = next(i for i in two_pages(tmp_path, first, second) if i.get("parts"))
    height = 842
    assert over["parts"][1] == "model." and 100 < height - over["nextRects"][0][3] < 125
    assert all(height - r[3] < 740 for r in over["rects"]), "not the footnote"


def test_words_copied_from_the_listing_are_found_over_the_break(tmp_path, capsys):
    two_pages(tmp_path, lambda p: put(p, 60, 640, BODY), lambda p: put(p, 60, 120, REST))
    extract(tmp_path)
    whole = SECOND + " " + OVER
    build = lambda **lists: cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[1, 2], **lists))
    for text, stored in ((whole[:-1], whole[:-1]), ("We train it on three … on the same network.", whole), ("the mean of five runs of every model with its own seed", None)):
        out, missed = build(highlights=[{"page": 1, "text": text}])
        assert missed == [] and out[0]["position"]["nextPageRects"] and out[0]["text"].rstrip(".") == (stored or text).rstrip(".")
    out, missed = build(summaries=[{"page": 1, "anchor": whole, "text": "旁注。"}])
    assert missed == [] and out[0]["position"]["pageIndex"] == 0
    out, missed = build(highlights=[{"page": 1, "text": "words that are not … in the paper"}])
    assert out == [] and len(missed) == 1
    build(highlights=[{"page": 1, "text": whole, "color": "#ffd400"}])   # both pieces are in the previews
    for n in (1, 2):
        pix = pymupdf.Pixmap(str(tmp_path / f"preview_p{n}.png"))
        assert any(pix.pixel(x, y)[2] < 200 < pix.pixel(x, y)[0] for x in range(0, pix.width, 2) for y in range(0, pix.height, 2)), n


@pytest.mark.parametrize(("a", "b", "whole"), [
    ("at https://github.com/", "writer12/GATE.", "at https://github.com/writer12/GATE."), ("at https://", "doi.org/10.1000/182 (2023).", "at https://doi.org/10.1000/182 (2023)."),
    ("https://github.com/A-I/noether/blob/", "main/src/split.py.", "https://github.com/A-I/noether/blob/main/src/split.py."), ("https://github.com/writer/", "gate for all", "https://github.com/writer/gate for all"),
    ("https://github.com", "/writer/gate", "https://github.com/writer/gate"), ("https:", "//x.org/a", "https://x.org/a"), ("https://x.org/a-", "gate", "https://x.org/a-gate"),
    ("https://github.", "com/writer", "https://github.com/writer"), ("See https://x.org/", "and the page of it.", "See https://x.org/ and the page of it."),
    ("See https://x.org/a.", "The gate is there.", "See https://x.org/a. The gate is there."), ("See https://x.org/gate", "for the code.", "See https://x.org/gate for the code."),
    ("the input/", "output pair", "the input/ output pair"), ("doi:10.1000/", "s41586-021", "doi:10.1000/s41586-021")])
def test_an_address_broken_at_the_end_of_a_line(a, b, whole):
    assert cli.over_line(a, b) == whole


def test_a_sentence_with_its_address_on_a_line_of_its_own(tmp_path, capsys):
    """Set in bold or another font it was a heading, and the sentence ended before it."""
    def draw(p):
        put(p, 60, 60, BODY + ["every model. Code and models are available at"])
        put(p, 60, 120, ["https://github.com/writer12/"], font="cobo")
        put(p, 60, 132, ["gated-states."], font="cobo")
        put(p, 60, 170, ["1 Introduction"], size=14, font="hebo")
        put(p, 60, 200, BODY)
    two_pages(tmp_path, draw, lambda p: put(p, 60, 60, BODY))
    data = extract(tmp_path)
    code = next(s for s in data["sentences"] if "Code and models" in s["text"])
    assert code["text"] == "Code and models are available at https://github.com/writer12/gated-states." and [h["heading"] for h in data["headings"]] == ["1 Introduction"]
    out, missed = cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[], highlights=[{"id": code["id"]}]))
    assert missed == [] and out[0]["text"] == code["text"]


def test_the_closest_passage_ends_where_the_phrase_does(tmp_path):
    with pymupdf.open() as doc:
        put(doc.new_page(), 60, 60, ["As shown before. The width of the two states is given", "by the sum of them and half of it. Where it is small,", "the other one is not."])
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        page = cli.PageIndex(doc[0])
        for phrase in ("The width of the two states is given by the sum §§ of them and half of it.", "The width of two states is given by the sum of them and half of it."):
            words, ratio = page.closest(phrase)
            assert cli.spell(words) == "The width of the two states is given by the sum of them and half of it." and ratio > 0.95


def test_signs_that_the_page_does_not_have_as_text(tmp_path, monkeypatch, capsys):
    """The large brackets of a formula are control characters in one reading of the page and missing in the other."""
    assert cli.norm_str("\x00a + b\x01") == "a+b"
    two_pages(tmp_path, lambda p: put(p, 60, 60, ["The width is given by \u00a2 a + b \u00a3 of the two states."]), lambda p: put(p, 60, 60, ["Another page of it."]))
    lines = cli.text_lines
    def with_controls(page):
        blocks = lines(page)
        for b in blocks:
            for line in b.get("lines", []):
                for s in line["spans"]:
                    s["text"] = s["text"].replace("\u00a2", "\x00").replace("\u00a3", "\x01")
        return blocks
    monkeypatch.setattr(cli, "text_lines", with_controls)
    data = extract(tmp_path)
    assert data["sentences"][0]["text"] == "The width is given by a + b of the two states." and data["sentences"][0]["rects"]
    out, missed = cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[], highlights=[{"id": 1}]))
    assert missed == [] and out[0]["position"]["rects"] == data["sentences"][0]["rects"], "highlighted where its citation leads"


@pytest.mark.skipif(not hasattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT"), reason="an older PyMuPDF")
def test_the_signs_of_a_formula_and_not_its_code(tmp_path, capsys):
    """The axessibility package of some conference templates hides the LaTeX code of formulas behind their signs."""
    lines = ["The gate is given by", "g = s(Wx + Uh)", "for every one of the passages of the document."]
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, line in enumerate(lines):
            page.insert_text((60, 60 + 12 * i), line, fontsize=10)
        streams = page.get_contents()
        code = doc.xref_stream(streams[1])
        hidden = r"g_t = \s i gma \left [ W x_t \odot U h \right ]".encode("utf-16-be").hex()
        doc.update_stream(streams[1], f"/Span <</ActualText <FEFF{hidden}>>> BDC\n".encode() + code + b"\nEMC\n")
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        page = doc[0]
        original = page.get_text()
        assert "\\s i gma" in original, "as PyMuPDF reads it"
        assert cli.read_page(page, "text").splitlines() == lines
        assert " ".join(w[4] for w in cli.read_page(page, "words")) == " ".join(lines)
        assert not doc.is_dirty and page.get_text() == original
    data = extract(tmp_path)
    assert " ".join(s["text"] for s in data["sentences"]) == " ".join(lines) and all(s["rects"] for s in data["sentences"])
    out, missed = cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[],
                                 highlights=[{"page": 1, "text": "g = s(Wx + Uh)"}]))
    assert missed == [] and out[0]["text"] == "g = s(Wx + Uh)"


@pytest.mark.skipif(not hasattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT"), reason="an older PyMuPDF")
@pytest.mark.parametrize("pages,at,visible,code", [
    (1, 0, "a/b", r"\frac{a}{b}"),
    (1, 0, "x2", "x^2"),
    (21, 5, "f(g(t)) = a/b", r"f(g(t)) = \frac{a}{b}"),
])
def test_one_hidden_formula_on_one_page(pages, at, visible, code):
    with pymupdf.open() as doc:
        for _ in range(pages):
            doc.new_page()
        page = doc[at]
        page.insert_text((60, 60), visible)
        ref = page.get_contents()[-1]
        literal = code.replace("\\", "\\\\")
        doc.update_stream(ref, f"/Span <</ActualText ({literal})>> BDC\n".encode() + doc.xref_stream(ref) + b"\nEMC\n")
        original = doc.tobytes()
    with pymupdf.open(stream=original, filetype="pdf") as doc:
        page = doc[at]
        assert cli.read_page(page, "text").strip() == visible
        assert " ".join(w[4] for w in cli.read_page(page, "words")) == visible
        assert "".join(s["text"] for b in cli.text_lines(page) for line in b["lines"] for s in line["spans"]) == visible
        assert not doc.is_dirty


@pytest.mark.skipif(not hasattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT"), reason="an older PyMuPDF")
@pytest.mark.parametrize("formula", [False, True])
def test_reading_a_formula_keeps_the_active_pdf_layers_and_form_fields(formula):
    with pymupdf.open() as doc:
        page = doc.new_page()
        other = doc.add_ocg("Next slide", on=0)
        page.insert_text((60, 60), "First slide")
        page.insert_text((60, 95), "Next slide", oc=other)
        if formula:
            page.insert_text((60, 80), "a/b")
            ref = page.get_contents()[-1]
            doc.update_stream(ref, b"/Span <</ActualText (\\\\frac{a}{b})>> BDC\n" + doc.xref_stream(ref) + b"\nEMC\n")
        field = pymupdf.Widget()
        field.field_type, field.field_name, field.rect = pymupdf.PDF_WIDGET_TYPE_TEXT, "Answer", pymupdf.Rect(72, 175, 178, 192)
        page.add_widget(field)
        original = doc.tobytes()
    with pymupdf.open(stream=original, filetype="pdf") as doc:
        page = doc[0]
        expected = ["First slide", "a/b"] if formula else ["First slide"]
        assert cli.read_page(page, "text").splitlines() == expected
        assert " ".join(w[4] for w in cli.read_page(page, "words")) == " ".join(expected)
        assert not doc.is_dirty and [w.field_name for w in page.widgets()] == ["Answer"]


def test_visible_latex_and_ordinary_accessibility_text_are_kept(tmp_path):
    visible = r"Literal code: \alpha \beta \gamma \delta."
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 60), visible)
        page.insert_text((60, 72), "sign")
        xref = page.get_contents()[-1]
        doc.update_stream(xref, b"/Span <</ActualText (description)>> BDC\n" + doc.xref_stream(xref) + b"\nEMC\n")
        page.insert_text((60, 84), "sum")
        xref = page.get_contents()[-1]
        doc.update_stream(xref, b"/Span <</ActualText (sum as n goes from 1 to infinity of 1/n^2)>> BDC\n" + doc.xref_stream(xref) + b"\nEMC\n")
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        page = doc[0]
        assert cli.read_page(page, "text") == page.get_text()
        assert visible in cli.read_page(page, "text") and not doc.is_dirty


@pytest.mark.skipif(not hasattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT"), reason="an older PyMuPDF")
def test_legacy_mupdf_reads_the_printed_glyph_of_a_vocalized_arabic_cluster(monkeypatch):
    monkeypatch.setattr(pymupdf, "mupdf_version_tuple", (1, 26, 10), raising=False)
    with pymupdf.open() as doc:
        page = doc.new_page()
        for y, visible, alt in [(60, "A", "اُ"), (80, "box", "key")]:
            page.insert_text((60, y), visible)
            ref = page.get_contents()[-1]
            value = b"<FEFF" + alt.encode("utf-16-be").hex().encode() + b">"
            doc.update_stream(ref, b"/Span <</ActualText " + value + b">> BDC\n" + doc.xref_stream(ref) + b"\nEMC\n")
        assert [w[4] for w in cli.read_page(page, "words")] == ["A", "key"]


@pytest.mark.skipif(not hasattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT"), reason="an older PyMuPDF")
def test_a_glyph_without_a_unicode_mapping_keeps_its_accessible_spelling(monkeypatch):
    monkeypatch.setattr(pymupdf, "mupdf_version_tuple", (1, 26, 10), raising=False)
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 60), "X")
        doc.update_stream(page.get_contents()[0], b"/Span <</ActualText <FEFF0627064F>>> BDC\n"
                          b"BT /helv 11 Tf 60 720 Td <00> Tj ET\nEMC")
        assert cli.read_page(page, "text").strip() == "اُ"


def test_a_printed_actualtext_example_is_not_a_formula_property():
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 60), "icon")
        ref = page.get_contents()[0]
        doc.update_stream(ref, b"/Span <</ActualText (description)>> BDC\n" + doc.xref_stream(ref) + b"\nEMC\n"
                          + b"BT /helv 11 Tf 60 720 Td (Manual /ActualText (x^2)) Tj ET\n")
        assert "Manual /ActualText (x^2)" in cli.read_page(page, "text")


@pytest.mark.skipif(not hasattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT"), reason="an older PyMuPDF")
def test_an_ordinary_named_description_does_not_need_a_page_copy(monkeypatch):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 60), "box")
        kind, ref = doc.xref_get_key(page.xref, "Resources")
        parent, key = (int(ref.split()[0]), "Properties") if kind == "xref" else (page.xref, "Resources/Properties")
        doc.xref_set_key(parent, key, "<</label <</ActualText (key)>>>>")
        n = page.get_contents()[0]
        doc.update_stream(n, b"/Span /label BDC\n" + doc.xref_stream(n) + b"\nEMC")
        monkeypatch.setattr(pymupdf.Document, "insert_pdf", lambda *a, **k: pytest.fail("copied a page without formula code"))
        assert cli.read_page(page, "text").strip() == "key"


@pytest.mark.skipif(not hasattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT"), reason="an older PyMuPDF")
@pytest.mark.parametrize("mode", ["inline", "literal", "form", "property"])
def test_formula_code_does_not_disable_other_accessibility_text(tmp_path, mode):
    formula, hidden = "x = 1", r"\left\alpha\right\beta"
    code = r"Literal: \one \two \three \four."
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 60), formula)
        ref = page.get_contents()[-1]
        value = "<FEFF" + hidden.encode("utf-16-be").hex() + ">"
        if mode == "literal":
            value = "(" + hidden.replace("\\", "\\\\") + ")"
        prop = f"<</ActualText {value}>>"
        if mode == "property":
            kind, refnum = doc.xref_get_key(page.xref, "Resources")
            if kind == "xref":
                doc.xref_set_key(int(refnum.split()[0]), "Properties", f"<</formula {prop}>>")
            else:
                doc.xref_set_key(page.xref, "Resources/Properties", f"<</formula {prop}>>")
            prop = "/formula"
        doc.update_stream(ref, f"/Span {prop} BDC\n".encode() + doc.xref_stream(ref) + b"\nEMC\n")
        page.insert_text((60, 80), "icon")
        ref = page.get_contents()[-1]
        doc.update_stream(ref, b"/Span <</ActualText (accessible)>> BDC\n" + doc.xref_stream(ref) + b"\nEMC\n")
        page.insert_text((60, 90), "x2")
        ref = page.get_contents()[-1]
        doc.update_stream(ref, b"/Span <</ActualText (x^2)>> BDC\n" + doc.xref_stream(ref) + b"\nEMC\n")
        page.insert_text((60, 100), code)
        path = tmp_path / "formula.pdf"
        if mode == "form":
            with pymupdf.open() as outer:
                dest = outer.new_page()
                dest.show_pdf_page(dest.rect, doc, 0)
                outer.save(path)
        else:
            doc.save(path)
    original = path.read_bytes()
    with pymupdf.open(path) as doc:
        page = doc[0]
        expected = [formula, "accessible", "x2", code]
        assert cli.read_page(page, "text").splitlines() == expected
        assert " ".join(w[4] for w in cli.read_page(page, "words")) == " ".join(expected)
        assert not doc.is_dirty
    assert path.read_bytes() == original


def test_overlaps_are_seen_on_the_next_page():
    mark = lambda page, rects, after=None: {"type": "highlight", "text": f"t{page}{rects}", "comment": "译", "color": "#ffd400",
                                            "position": dict({"pageIndex": page, "rects": rects}, **({"nextPageRects": after} if after else {}))}
    over, there = mark(0, [[60, 60, 200, 72]], [[60, 700, 200, 712]]), mark(1, [[100, 700, 300, 712]])
    kinds = lambda anns, listing=None: [w["kind"] for w in cli.check_style(anns, dict(cli.DEFAULTS), listing, None)]
    assert kinds([over, there]) == ["overlap"] and kinds([over, mark(1, [[60, 600, 200, 612]])]) == []
    theirs = {"annotations": [dict(there, key="U1", tags=[])]}
    assert kinds([over], theirs) == ["user_overlap"]
    theirs = {"annotations": [dict(over, key="U1", tags=[])]}
    assert kinds([there], theirs) == ["user_overlap"]
    assert cli.page_rects({"pageIndex": "3", "rects": [[1, 2, 3, 4]]}) == {3: [[1, 2, 3, 4]]} and cli.page_rects({"rects": [[1, 2, 3, 4]]}) == {}


def test_a_new_spelling_undoes_no_change_of_the_user():
    """An annotation changed after it was written, of which no record tells what was changed (one of an earlier version)."""
    at = {"pageIndex": 0, "rects": [[60, 60, 200, 72]]}
    new = {"type": "highlight", "text": "We train the encoders on it.", "comment": "译", "color": "#ffd400", "position": at, "pageLabel": "1", "sortIndex": "00000|000000|00700"}
    old = dict(new, key="OLD", text="We train the en- coders on it.", tags=[cli.TAG], added="2026-12-01 10:00:00", modified="2026-12-02 10:00:00")
    cfg = dict(cli.DEFAULTS, cleanup=True)
    for entry, kinds in ((new, []), (dict(new, comment="另一种译法"), ["user_edit"])):
        plan = cli.rewrite_plan([entry], cfg, {"annotations": [old]}, {})
        assert plan["update"][0]["fields"]["text"] == new["text"]
        assert [w["kind"] for w in cli.check_style([entry], cfg, {"annotations": [old]}, None, plan)] == kinds


def test_the_place_over_a_break_is_the_same_however_its_numbers_are_written():
    at = lambda v: {"type": "highlight", "text": "t", "color": "#ffd400", "position": {"pageIndex": 0, "rects": [[60, 60, 200, 72]], "nextPageRects": [[v, 700, 200, 712.004]]}}
    assert cli.written_fields(at(72))["place"] == cli.written_fields(at(72.0))["place"] != cli.written_fields(at(80))["place"]
    assert cli._same_position(at(72)["position"], at(72.3)["position"]) and not cli._same_position(at(72)["position"], at(80)["position"])
    short = dict(at(72)["position"]); short.pop("nextPageRects")
    assert not cli._same_position(at(72)["position"], short)


LEFT = ["The network keeps the state of every passage", "and passes it on to the next one in the order", "of the text, so that later ones use it. We", "train it on three data sets with the same split"]
RIGHT = ["and with the same number of steps for each of", "the runs. The spread is small, and it does not", "change the order of the methods in the table."]
OVER_COLUMN = "We train it on three data sets with the same split and with the same number of steps for each of the runs."


def two_columns(p, top=(), size=10):
    """A page of two columns whose left one ends with a footnote; top: what stands above the text of the right one."""
    put(p, 60, 700, LEFT)
    put(p, 60, 770, ["1 The code is on the web page of the group."], size=7)
    y = 60
    for line, x, small in top:
        put(p, x, y, [line], size=small)
        y += 16
    put(p, 330, y + 10, RIGHT, size=size)


@pytest.mark.parametrize("top", [
    (), [("input layer", 380, 10), ("Figure 1: The layers of the network.", 330, 8)],
    [("Table 2: The recall of every method.", 330, 8), ("method recall error", 370, 10), ("baseline 0.61 0.22", 370, 10), ("proposed 0.71 0.12", 370, 10)]])
def test_a_sentence_goes_on_in_the_next_column_beyond_a_footnote_and_a_float(tmp_path, top):
    with pymupdf.open() as doc:
        doc.new_page()
        two_columns(doc[0], top)
        doc.save(tmp_path / "p.pdf")
    data = extract(tmp_path)
    texts = {s["id"]: s["text"] for s in data["sentences"]}
    over = next(s for s in data["sentences"] if s.get("parts"))
    assert over["text"] == OVER_COLUMN and over["column"] and len(over["rects"]) == 4 and "nextRects" not in over
    assert "1 The code is on the web page of the group." in texts.values() and not [x for x in texts.values() if "input" in x and "split" in x]
    build = lambda **lists: cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[], **lists))
    for entry in ({"id": over["id"]}, {"page": 1, "text": OVER_COLUMN}, {"page": 1, "text": OVER_COLUMN[:-1]}):
        out, missed = build(highlights=[entry])
        assert missed == [] and out[0]["text"].rstrip(".") == OVER_COLUMN.rstrip(".") and "nextPageRects" not in out[0]["position"]
        assert [r[1] > 80 for r in out[0]["position"]["rects"]] == [True] * 4, "not the footnote"
    out, missed = build(highlights=[{"ids": [over["id"] - 1, over["id"]]}])
    assert missed == [] and out[0]["text"] == texts[over["id"] - 1] + " " + OVER_COLUMN
    out, missed = build(summaries=[{"id": over["id"], "text": "旁注。"}])
    assert missed == []


@pytest.mark.parametrize(("text", "ends"), [
    ("The state is kept there.12 The gate decides how much. It is small.", ["The state is kept there.12", "The gate decides how much.", "It is small."]),
    ("As Zou has shown there.12,13 Moreover, the gate is open.", ["As Zou has shown there.12,13", "Moreover, the gate is open."]),
    ("The budget is the same [18].9 Moreover, the gate is open.", ["The budget is the same [18].9", "Moreover, the gate is open."]),
    ("As Zou has shown there.[12] The gate is always open.", ["As Zou has shown there.[12]", "The gate is always open."]),
    ("By Theorem III.2 (and its corollary) we have the bound. Table III.2 [12] has the numbers.", ["By Theorem III.2 (and its corollary) we have the bound.", "Table III.2 [12] has the numbers."]),
    ("The noise is drawn from i.i.d. Gaussian variables, see fig. 3 and eq. (2) of Sect. 4, etc. (see below).", None),
    ("The samples are i.i.d. We draw them once.", ["The samples are i.i.d.", "We draw them once."]), ("Das gilt z. B. für Abb. 3 und Gl. 2 im Text.", None),
    ("We use lists, tables, etc. The rest is text.", ["We use lists, tables, etc.", "The rest is text."]),
    ("1. The gate is always open. 2. The state is kept there.", ["1. The gate is always open.", "2. The state is kept there."]),
    ("The gate is always open. b) The state is kept there. c) It is small enough.", ["The gate is always open.", "b) The state is kept there.", "c) It is small enough."]),
    ("▶The gate decides how much. ▶The state is kept there.", ["▶The gate decides how much.", "▶The state is kept there."]),
    ("It was shown by Zou et al.36 Guo has used it since.", None), ("The error is 0.25 Our model is better than that.", None), ("The runs of Fig.3 The gate is open.", None),
    ("• The gate decides how much. • The state is kept there. • It is small enough.", ["• The gate decides how much.", "• The state is kept there.", "• It is small enough."]),
    ("The gate keeps the state – as before – for each.", None)])
def test_where_a_sentence_ends(text, ends):
    assert cli.split_sentences(text) == (ends or [text])


def listed(tmp_path, draw):
    with pymupdf.open() as doc:
        doc.new_page()
        draw(doc[0])
        doc.save(tmp_path / "p.pdf")
    return cli.extract_sentences(str(tmp_path / "p.pdf"))


def test_captions_in_bold_and_an_abstract_larger_than_the_text(tmp_path):
    def draw(p):
        put(p, 60, 60, ["We present a network that keeps the state of every passage and passes it on, so that", "later ones can use the evidence that was", "found before in every run."], size=11)
        put(p, 60, 140, BODY * 3)
        put(p, 60, 400, ["Figure 1: The recall of every one of the methods that", "we have tried on the three data sets."], font="hebo")
        put(p, 60, 460, BODY * 3)
    items = listed(tmp_path, draw)
    assert not [i for i in items if "heading" in i]
    texts = [i["text"] for i in items]
    assert texts[0].endswith("later ones can use the evidence that was found before in every run.")
    assert "Figure 1: The recall of every one of the methods that we have tried on the three data sets." in texts


def test_numbered_headings_in_capitals(tmp_path):
    """As IEEE, APS and ICLR set them: at the size of the text and not bold, sometimes in one block with it."""
    def draw(p):
        put(p, 60, 60, ["III. METHOD"] + BODY[:4] + ["found before and the last one."])
        put(p, 60, 200, ["4.1 RESULTS ON THE THREE", "BENCHMARK SETS"])
        put(p, 60, 240, ["The gate decides at every step how much of it is kept."])
        put(p, 60, 300, ["2 CIFAR"])
        for y, words, size, font in ((360, ("V.", "DISCUSSION"), 10, "helv"), (420, ("6", "The Router"), 13, "hebo")):   # a wide space after the number
            put(p, 60, y, [words[0]], size=size, font=font)
            put(p, 85, y, [words[1]], size=size, font=font)
        put(p, 60, 480, BODY)
    items = listed(tmp_path, draw)
    assert [i["heading"] for i in items if "heading" in i] == ["III. METHOD", "4.1 RESULTS ON THE THREE BENCHMARK SETS", "V. DISCUSSION", "6 The Router"]
    assert [i["text"] for i in items if "id" in i][0] == FIRST and "2 CIFAR" in [i.get("text") for i in items]


def test_bold_headings_beside_sizes_that_microtype_varies(tmp_path):
    """10 pt becomes 9.9 to 10.1, line by line: a bold heading of 9.9 is one all the same, and the paper is no scan."""
    def draw(p):
        put(p, 60, 60, ["2.1 Training details"], size=9.9, font="hebo")
        for i, line in enumerate(BODY * 3):
            put(p, 60, 80 + 12 * i, [line], size=[9.9, 10.1, 10, 10.1][i % 4])
        put(p, 60, 280, ["2.2 Does the gate help in practice?"], size=9.9, font="hebo")
        put(p, 60, 300, BODY, size=10.1)
        put(p, 60, 400, ["The best mean is always set in bold type here."], size=10, font="hebo")
    items = listed(tmp_path, draw)
    assert [i["heading"] for i in items if "heading" in i] == ["2.1 Training details", "2.2 Does the gate help in practice?"]
    assert "The best mean is always set in bold type here." in [i.get("text") for i in items]


WORKS = ["A. Writer and B. Other, The gate and the state of a network,", "Journal of Generated Papers 12, 34 (2019)."]


def references(page, y, first, count, size=10, font="helv"):
    for i in range(count):
        put(page, 60, y + 26 * i, [f"[{first + i}] " + WORKS[0]], size=size, font=font)
        put(page, 76, y + 26 * i + 12, [WORKS[1]], size=size)


def paper_with_references(tmp_path, *pages):
    with pymupdf.open() as doc:
        for draw in pages:
            draw(doc.new_page())
        doc.save(tmp_path / "p.pdf")
    return cli.extract_sentences(str(tmp_path / "p.pdf"))


PROOF = ["The proof goes through the steps of the network one", "after the other and bounds the error that every one", "of them adds to the state, which is small when the"]


def test_references_without_a_heading(tmp_path):
    """The journals of the APS set them behind a rule: [1], [2], [3]. A citation at the start of a line is none."""
    items = paper_with_references(tmp_path, lambda p: (put(p, 60, 60, BODY + ["[1] The gate is as in the work before, and it is"] + BODY), references(p, 400, 1, 9)))
    assert [i["marker"] for i in items if "marker" in i] == ["[references removed]"]
    assert not [i for i in items if "Journal of Generated Papers" in str(i)] and any("The gate is as in the work before" in i.get("text", "") for i in items)


def test_a_short_letter_with_a_long_supplement_has_its_references(tmp_path):
    """They start on the first page of eight; works listed in an introduction are few (below)."""
    items = paper_with_references(tmp_path, lambda p: (put(p, 60, 60, BODY), references(p, 160, 1, 12)), *[lambda p: put(p, 60, 60, BODY * 3)] * 7)
    assert [(i["page"], i["marker"]) for i in items if "marker" in i] == [(1, "[references removed]")]
    assert {i["page"] for i in items if "id" in i} == set(range(1, 9))


@pytest.mark.parametrize("inside", ["Printed Sources", "Studies included in the review", "names", "titles"])
def test_what_looks_like_a_heading_inside_the_references(tmp_path, inside):
    """Parts of the list have larger headings, and some journals set the names or the titles of the entries in bold."""
    def last(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        for i in range(12):
            y = 90 + 40 * i
            if inside == "names":
                put(p, 60, y, ["F. Rutherford and A. Writer"], font="hebo")
                put(p, 60, y + 12, ["The gate and the state of a network, 2019."])
            elif inside == "titles":
                put(p, 60, y, ["Writer, A. and Other, B. (2019)"])
                put(p, 60, y + 12, ["A survey of the gate and the state of a network"], font="hebo")
            else:
                if i in (0, 6):
                    put(p, 60, y - 4, [inside if i else "Articles"], size=12, font="hebo")
                put(p, 60, y + 12, ["Writer, A. and Other, B. (2019), The gate and the state", "of a network, Journal of Generated Papers 12."])
        put(p, 60, 600, ["A Proofs"], size=14, font="hebo")
        put(p, 60, 630, PROOF)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), last)
    after = [i for i in items if i["page"] == 2]
    assert [i.get("marker") or i.get("heading") for i in after if "id" not in i] == ["[references removed]", "A Proofs"], after
    assert not [i for i in items if "gate and the state" in str(i)]


PROSE = {"thanks": ["J.S. and K.D. conceived the study and they wrote the", "text of it. All of us have read what is said here."],
         "names": ["B. Rossi and K. Doe have read the first draft for us,", "which was much longer than this one is."],
         "biography": ["Anna Writer received the degree in physics from the", "University of Example in 1990. She is now with the", "group that made the first gate, which was in 2001, and", "her work is on the state of networks that are deep."],
         "prompt": ["[System] You are a helpful assistant that answers what", "[Question] is asked of it when it is given a passage."]}


@pytest.mark.parametrize(("kind", "head"), [("thanks", 12), ("names", 12), ("biography", 12), ("prompt", 12), ("thanks", 10), ("names", 10)])
def test_a_short_section_after_the_references_stays(tmp_path, kind, head):
    """Contributions, thanks, a biography or a prompt: a few lines that begin with names or cite years, and are text. Also six of
    them with bold headings one after the other."""
    def last(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        references(p, 90, 1, 6)
        for n, name in enumerate(("Funding", "Ethics", "Data availability", "Competing interests", "Consent", "Contributions", "Thanks")):
            put(p, 60, 270 + 75 * n, [name], size=head, font="hebo")
            put(p, 60, 288 + 75 * n, PROSE[kind])
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), last)
    text = " ".join(i.get("text", "") for i in items if i["page"] == 2)
    assert [i["marker"] for i in items if "marker" in i] == ["[references removed]"] and "Journal of Generated Papers" not in text
    assert text.count(PROSE[kind][0][:30]) == 7 and [i["heading"] for i in items if "heading" in i][-7:] == ["Funding", "Ethics", "Data availability", "Competing interests", "Consent", "Contributions", "Thanks"]


def test_the_text_after_references_in_a_smaller_size(tmp_path):
    """An appendix whose heading is in small capitals at the size of the text, which cites by year."""
    def last(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        references(p, 90, 1, 8, size=8)
        put(p, 60, 330, ["Supporting material"], font="tiro")
        put(p, 60, 350, ["Our second study has the same result (Writer, 2019).", "The gate keeps the state (Other, 2020)."])
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), last)
    text = " ".join(i.get("text", "") for i in items if i["page"] == 2)
    assert "Supporting material" in text and "The gate keeps the state (Other, 2020)." in text and "Journal" not in text


FULL = ["Ashish Vaswani, Noam Shazeer, Niki Parmar, Jakob", "Uszkoreit, Llion Jones, Aidan Gomez, Lukasz", "Kaiser, and Illia Polosukhin. Attention is all you",
        "need. In Advances in Neural Information", "Processing Systems, volume 30, 2017.", "Jacob Devlin, Ming-Wei Chang, Kenton Lee, and",
        "Kristina Toutanova. Pre-training of deep", "bidirectional transformers for language", "understanding. In Proceedings of the North",
        "American Chapter of the Association for", "Computational Linguistics, 2019."]
HANS = ["张三：《城市的形成》，北京：人民出版社，1996年，第12页。", "李四：《论乡村的秩序》，《历史研究》1998年第3期。", "王五：《制度与变迁》，上海：上海人民出版社，2004年。"]


@pytest.mark.parametrize(("heading", "entries", "font"), [("References", FULL * 3, "helv"), ("参考文献", HANS * 4, "china-s"), ("Literaturverzeichnis", FULL, "helv"),
                                                          ("Références bibliographiques", FULL, "helv"), ("References", [x for n in range(1, 9) for x in (str(n), "Lewington S, Clarke R. Blood", "pressure and mortality.", "Lancet 360, 1903 (2002).")], "helv")])
def test_lists_of_many_kinds(tmp_path, heading, entries, font):
    """Names written out in narrow columns (few lines have a year), Chinese works of the humanities, other languages' headings,
    numbers that stand on lines of their own."""
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), lambda p: (put(p, 60, 60, [heading], size=14, font="china-s" if font == "china-s" else "hebo"), put(p, 60, 90, entries, font=font)))
    assert [i["marker"] for i in items if "marker" in i] == ["[references removed]"] and not [i for i in items if i["page"] == 2 and "id" in i]


def test_a_table_among_the_references(tmp_path):
    """It is in the size of the text, and the references, in a smaller one, go on behind it."""
    def refs(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        references(p, 90, 1, 6, size=8)
        put(p, 60, 270, ["Table 2: The error and the recall of every method on the sets", "and the mean of five runs of each of them."])
        put(p, 60, 310, ["method     error     recall", "baseline   0.41      0.62", "proposed   0.38      0.71"], pitch=1.6)
        references(p, 380, 7, 8, size=8)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), refs, lambda p: (put(p, 60, 60, ["A Proofs"], size=14, font="hebo"), put(p, 60, 90, PROOF * 3)))
    assert not [i for i in items if "Journal of Generated" in str(i)] and "A Proofs" in [i.get("heading") for i in items]


def test_the_column_of_a_table_is_no_heading_of_the_references(tmp_path):
    def table(p):
        put(p, 60, 60, BODY)
        for x, cells in ((60, ["Study", "First", "Second", "Third"]), (200, ["References", "McManus et al. (2010)", "Lee et al. (2012)", "Writer et al. (2015)"])):
            for k, cell in enumerate(cells):
                put(p, x, 160 + 16 * k, [cell], font="hebo" if not k else "helv")
        put(p, 60, 260, BODY)
    items = paper_with_references(tmp_path, table, lambda p: put(p, 60, 60, BODY * 3))
    assert not [i for i in items if "marker" in i]


def test_the_main_text_of_a_thesis_with_a_list_behind_every_chapter():
    chapter = "".join(f"{n} | A sentence.\n" for n in range(1, 30)) + "[references removed]\n"
    text = cli.indexed("--- p.1 ---\n" + "".join(f"## {n} A Chapter\n" + chapter for n in (1, 2, 3)) + "## A Proofs\n99 | C.\n").split("\n")
    first, end = map(int, next(x for x in text if x.startswith("main text")).split("lines ")[1].split("-"))
    assert end - first == 1 + 30 * 3 + 2 - 1
    text = cli.indexed("--- p.1 ---\n" + chapter * 2).split("\n")   # the supplement's own list
    first, end = map(int, next(x for x in text if x.startswith("main text")).split("lines ")[1].split("-"))
    assert end - first == 29


def test_the_lists_of_a_supplement_are_no_chapters():
    page = "".join(f"{n} | S.\n" for n in range(1, 30))
    text = cli.indexed("--- p.1 ---\n## 1 Introduction\n" + page + "[references removed]\n## Methods\n" + page + "[references removed]\n## Supplementary Note\n" + page + "[references removed]\n").split("\n")
    first, end = (int(n) for n in re.search(r"main text: lines (\d+)-(\d+)", "\n".join(text)).groups())
    assert end - first == 30


def test_two_lists_of_references(tmp_path):
    """The paper's own and its supplement's, by keys of names and years."""
    entries = [line for n in range(8) for line in (f"[Ali and Jones, 200{n}] Ali, R. and Jones, K. (200{n}). The gate", "and the state of a network. Journal of Generated Papers.")]
    def refs(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        put(p, 60, 90, entries)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), refs, lambda p: (put(p, 60, 60, ["A Proofs"], size=14, font="hebo"), put(p, 60, 90, PROOF * 3)), refs)
    assert [i["page"] for i in items if "marker" in i] == [2, 4] and not [i for i in items if "Journal of Generated" in str(i)]


BEETLES = ["Batary, P., Dicks, L. V., Kleijn, D. (2015). Schemes in", "conservation. Conservation Biology, 29(4), 1006-1016.",
         "Kromp, B. (1999). Beetles in agriculture. Agriculture and", "Environment, 74, 187-228.", "Thiele, H. U. (1977). Beetles in their fields. Springer, Berlin."]


@pytest.mark.parametrize("title", ["2 Literature", "Literature", "Bibliography", "References"])
def test_a_section_on_the_literature_is_text(tmp_path, title):
    """It names works in every line; the list itself is at the end."""
    section = ["This paper speaks to three strands of the literature. The first asks how", "payments change land use (Batary et al. 2015; Kleijn and Sutherland 2003; Pe'er",
               "et al. 2014; Lastra-Bravo et al. 2015). Marshall and Moonen (2002), Thomas and", "Marshall (1999) and Woodcock et al. (2010) count species in field margins.",
               "Holland and Luff (2000), Kromp (1999), Thiele (1977) and Lovei and Sunderland", "(1996) review farming and beetles. Collins et al. (2002), Symondson, Sunderland",
               "and Greenstone (2002) and Thomas, Wratten and Sotherton (1991) study banks of", "grass. Greenslade (1964), Baars (1979) and Spence and Niemela (1994) test traps."]
    def first(p):
        put(p, 60, 60, BODY)
        put(p, 60, 60 + 14 * len(BODY) + 20, [title], size=14, font="hebo")
        put(p, 60, 60 + 14 * len(BODY) + 45, section + section[1:] * 2)
    items = paper_with_references(tmp_path, first, lambda p: put(p, 60, 60, BODY * 3), lambda p: (put(p, 60, 60, ["References"], size=14, font="hebo"), put(p, 60, 90, BEETLES * 3)))
    text = " ".join(i.get("text", "") for i in items)
    assert "three strands" in text and "test traps" in text and "Conservation Biology" not in text
    assert [i["page"] for i in items if "marker" in i] == [3]


def test_the_list_beside_a_table_of_the_other_column(tmp_path):
    """The heading of the references stands at the height of a row of a table, and so do the first entries."""
    def last(p):
        for n in range(12):
            put(p, 60, 60 + 14 * n, [f"field {n}"], size=9)
            put(p, 200, 60 + 14 * n, [f"{n}.5"], size=9)
        put(p, 320, 60, ["References"], font="hebo")
        put(p, 320, 74, [w[:48] for w in BEETLES] * 3, size=9)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), lambda p: put(p, 60, 60, BODY * 3), last)
    assert [i["page"] for i in items if "marker" in i] == [3] and not [i for i in items if "Kromp" in str(i)]


@pytest.mark.parametrize("statement", ["Data availability The counts are kept at https://example.org/data/2015.", "Acknowledgements We thank the farmers of 1999 and 2015 for their fields.",
                                       "Declaration of competing interest: the authors have none since 2015.",
                                       "Author contributions\nJ. Smith, K. Doe: first draft. L. Chen, R. Patel: collection of data."])
def test_a_statement_behind_the_references(tmp_path, statement):
    def last(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        put(p, 60, 90, BEETLES * 2, size=9)
        put(p, 60, 90 + 14 * 10 + 10, statement.split("\n"), size=9)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), lambda p: put(p, 60, 60, BODY * 3), last)
    text = " ".join(i.get("text", "") for i in items)
    assert statement[-20:] in text and "Kromp" not in text


def test_the_heading_of_a_list_at_the_foot_of_a_page(tmp_path):
    """In a thesis with a list behind every chapter; the next page starts with its running head."""
    def foot(p):
        put(p, 60, 60, BODY * 3)
        put(p, 60, 760, ["References"], font="hebo")
    def list_page(p):
        put(p, 60, 30, ["CHAPTER 1. FIELDS"])
        put(p, 60, 60, BEETLES * 3, size=9)
    items = paper_with_references(tmp_path, foot, list_page, lambda p: put(p, 60, 60, BODY * 3), lambda p: (put(p, 60, 60, ["References"], size=14, font="hebo"), put(p, 60, 90, BEETLES * 3)))
    assert not [i for i in items if "Kromp" in str(i)]


def test_a_section_that_names_works_behind_the_references(tmp_path):
    section = ["Early work on traps goes back to Greenslade (1964) and Thiele (1977). Holland and", "Luff (2000), Kromp (1999) and Collins et al. (2002) review what farming does to",
               "beetles. Margins were studied by Marshall and Moonen (2002), Thomas and Marshall", "(1999) and Woodcock et al. (2010). Banks of grass serve the same end, as Collins,",
               "Symondson, Sunderland, and Greenstone (2002) and Thomas and Wratten (1991) found.", "Baars (1979) and Spence and Niemela (1994) test traps."]
    def last(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        put(p, 60, 90, BEETLES * 3)
        put(p, 60, 90 + 14 * 15 + 12, ["Further related work"], font="hebo")
        put(p, 60, 90 + 14 * 15 + 30, section + section[1:])
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), lambda p: put(p, 60, 60, BODY * 3), last)
    text = " ".join(i.get("text", "") for i in items)
    assert "Early work on traps" in text and "test traps" in text and "Agriculture and" not in text
    assert "Further related work" in [i.get("heading") for i in items]


LANCET = ["1 Holland JM, Luff ML. The effects of agricultural practices on Carabidae in", "temperate agroecosystems. Integr Pest Manag Rev 2000; 5: 109-29.",
          "2 Thomas CF, Marshall EJ. Arthropod abundance and diversity in differently", "vegetated margins of arable fields. Agric Ecosyst Environ 1999; 72: 131-44.",
          "3 Kromp B. Carabid beetles in sustainable agriculture: a review on the control of", "pests. Agric Ecosyst Environ 1999; 74: 187-228."]


def test_a_list_whose_heading_is_the_running_head_of_its_next_page(tmp_path):
    """The entries of some journals start with a number and no dot; the word above the next page is no second list."""
    def first(p):
        put(p, 60, 60, BODY)
        put(p, 60, 400, ["References"], size=14, font="hebo")
        put(p, 60, 430, LANCET * 5)
    def second(p):
        put(p, 60, 30, ["References"])
        put(p, 60, 60, LANCET * 6)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), first, second)
    assert [i["page"] for i in items if "marker" in i] == [2] and not [i for i in items if "Kromp" in str(i) or "Pest Manag" in str(i)]


def test_a_list_of_institutions_before_the_one_of_the_supplement(tmp_path):
    works = [f"{who} (20{n}). The state of the fields and of the beetles in them. Report {n}, Brussels." for n in range(10, 14) for who in ("European Commission", "World Bank", "Statistics Norway")]
    def refs(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        put(p, 60, 90, works)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), refs, lambda p: (put(p, 60, 60, ["A Counts"], size=14, font="hebo"), put(p, 60, 90, PROOF * 3)), refs)
    assert [i["page"] for i in items if "marker" in i] == [2, 4] and not [i for i in items if "World Bank" in str(i)]


def test_the_page_number_among_the_numbers_of_the_entries(tmp_path):
    """The numbers stand in a column of their own; the page's stands between the third and the fourth."""
    def refs(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        for n in range(1, 13):
            put(p, 60, 60 + 34 * n, [str(n)])
            put(p, 90, 60 + 34 * n, ["Holland JM, Luff ML. The effects of agricultural practices.", "Integr Pest Manag Rev 2000; 5: 109-29."])
            if n == 3:
                put(p, 300, 60 + 34 * n + 26, ["1"])
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), lambda p: put(p, 60, 60, BODY * 3), refs)
    assert [i["page"] for i in items if "marker" in i] == [3] and not [i for i in items if "Pest Manag" in str(i)]


@pytest.mark.parametrize("line", ["Conflicts of Interest. N Engl J Med 2010; 362: 1-5.", "Funding. Cambridge University Press, Cambridge, 2011.", "Data Availability Statements. PLoS One 2015; 10: e01."])
def test_a_title_that_breaks_its_line_before_the_name_of_a_statement(tmp_path, line):
    works = ["1. Holland JM, Luff ML. The effects of agricultural practices.", "Integr Pest Manag Rev 2000; 5: 109-29.", "2. Drazen JM. Disclosure of Competing or of", line,
             "3. Kromp B. Beetles in sustainable agriculture. Agric Ecosyst", "Environ 1999; 74: 187-228.", "4. Thiele HU. Beetles in their environments. Springer, 1977."]
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), lambda p: put(p, 60, 60, BODY * 3),
                                  lambda p: (put(p, 60, 60, ["References"], size=14, font="hebo"), put(p, 60, 90, works)))
    assert [i["page"] for i in items if "marker" in i] == [3] and not [i for i in items if "Kromp" in str(i) or "Thiele" in str(i)]


@pytest.mark.parametrize("names", [("Beetles", "Lava", "Glass", "Speech"), ("Chapter One", "Chapter Two", "Chapter Three", "Chapter Four"), ("第一章", "第二章", "第三章", "第四章"), ("I. Beetles", "II. Lava", "III. Glass", "IV. Speech")])
def test_the_chapters_of_a_thesis_by_any_name(names):
    chapter = "".join(f"{n} | S.\n" for n in range(1, 30)) + "[references removed]\n"
    text = cli.indexed("--- p.1 ---\n" + "".join(f"## {n}\n" + chapter for n in names) + "## A Proofs\n99 | C.\n").split("\n")
    first, end = map(int, next(x for x in text if x.startswith("main text")).split("lines ")[1].split("-"))
    assert end - first == 1 + 31 * 4 - 1 - 1


def test_a_table_of_studies_among_the_references(tmp_path):
    """The head of its column of references is no second list: the entries behind it go on."""
    def last(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        put(p, 60, 90, BEETLES)
        put(p, 60, 190, ["Table 1: Studies of margins in five countries."])
        for n, cells in enumerate((("Habitat", "References"), ("wheat", "Kromp (1999), Holland and Luff (2000)"), ("grass", "Collins et al. (2002)"), ("maize", "Thiele (1977)"))):
            for x, cell in zip((60, 200), cells):
                put(p, x, 210 + 14 * n, [cell], font="hebo" if not n else "helv")
        put(p, 60, 290, ["Symondson, W. O. C. (2002). Predators in the control of", "pests. Annual Review of Entomology, 47, 561-594.",
                         "Woodcock, B. A., Redhead, J. (2010). Margins of farms.", "Biological Conservation, 143, 1500-1508."] * 3)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), lambda p: put(p, 60, 60, BODY * 3), last)
    assert [i["page"] for i in items if "marker" in i] == [3] and not [i for i in items if "Symondson" in str(i) or "Biological" in str(i)]


@pytest.mark.parametrize("line, shown", [
    ("1.1 学位论文版式、格式⋅⋅⋅⋅⋅⋅⋅⋅⋅⋅⋅⋅⋅⋅⋅⋅1", "1.1 学位论文版式、格式 … 1"),
    ("2 Method . . . . . . . . . . . . . . 12", "2 Method … 12"),
    ("3 总体设计------------------------ 5", "3 总体设计 … 5"),
    ("Preface ………… iv", "Preface … iv"),
    ("Introduction . . . . . . . .", "Introduction …"),  # page number on the next line
    ("Name: ____________", "Name: …"),
])
def test_the_leaders_of_a_table_of_contents_are_short_in_the_listing(line, shown):
    items = [{"id": 1, "page": 1, "para": 1, "text": line}, {"page": 1, "heading": line}]
    assert cli.render_sentences(items) == f"--- p.1 ---\n1 | {shown}\n## {shown}\n"
    assert items[0]["text"] == items[1]["heading"] == line


@pytest.mark.parametrize("line", ["Wait ... no.", "x(1) . . . . . . . . x(n)", "A=B |=======⇒B", "o--------o", r"\cunum{1----------2}{kg}", "======== 1"])
def test_equations_and_code_keep_their_symbols(line):
    assert cli.render_sentences([{"id": 1, "page": 1, "para": 1, "text": line}]) == f"--- p.1 ---\n1 | {line}\n"


def test_no_name_of_the_script_is_set_twice():
    """A pattern that takes the name of another one replaces it where that one is used."""
    body = ast.parse(Path(cli.__file__).read_text(encoding="utf-8")).body
    names = [x.id for n in body if isinstance(n, ast.Assign) for x in n.targets if isinstance(x, ast.Name)] + [n.name for n in body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    assert sorted(n for n in set(names) if names.count(n) > 1) == []


def test_a_missing_file_is_not_called_damaged(tmp_path):
    assert cli.unreadable(str(tmp_path / "none.pdf")) is None


def test_the_contents_above_an_introduction_that_cites_by_year(tmp_path):
    cites = ["The first gate was made by Writer (2019) and then by", "Other et al. (2021), who asked the readers of it for", "the answers. We use the split of Third (2020) here."]
    def first(p):
        put(p, 60, 60, ["Contents"], size=14, font="hebo")
        put(p, 60, 90, ["1 Introduction 1", "References 3"], font="hebo")
        put(p, 60, 116, ["References"], font="hebo")
        put(p, 60, 150, ["1 Introduction"], size=14, font="hebo")
        put(p, 60, 180, cites * 4)
    items = paper_with_references(tmp_path, first, lambda p: put(p, 60, 60, BODY * 3), lambda p: (put(p, 60, 60, ["References"], size=14, font="hebo"), references(p, 90, 1, 8)))
    assert [i["page"] for i in items if "marker" in i] == [3]
    assert len([i for i in items if i["page"] == 1 and "Third (2020)" in i.get("text", "")]) == 4


@pytest.mark.parametrize("heading", ["A Datasets", "Related work", "Results on ImageNet 2012"])
def test_an_appendix_that_cites_by_year_after_the_references(tmp_path, heading):
    cites = ["The first set was made by Writer (2019) and then by", "Other et al. (2021), who asked the readers of it for", "the answers. We use the split of Third (2020) here."]
    def last(p):
        put(p, 60, 60, ["References"], size=14, font="hebo")
        references(p, 90, 1, 8, font="hebo")
        put(p, 60, 330, [heading], size=14, font="hebo")
        put(p, 60, 360, cites * 4)
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), last)
    assert heading in [i.get("heading") for i in items] and any("We use the split of Third (2020) here." == i.get("text") for i in items)
    assert not [i for i in items if "Journal of Generated Papers" in str(i)]


def test_references_whose_first_entry_has_a_hundred_authors(tmp_path):
    names = ["Anna Writer, Bernd Other, Clara Third, Dora Fourth, Emil"] + ["Fifth, Anna Writer, Bernd Other, Clara Third, Dora Fourth,"] * 24
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3),
                                  lambda p: (put(p, 60, 60, ["References"], size=14, font="hebo"), put(p, 60, 90, names + ["The gate of a network, 2019."]), references(p, 420, 2, 8)))
    assert [i["marker"] for i in items if "marker" in i] == ["[references removed]"] and not [i for i in items if "Clara Third" in str(i)]


def test_references_on_several_slides(tmp_path):
    def slide(name, first):
        return lambda p: (put(p, 60, 60, [name], size=16, font="hebo"), references(p, 100, first, 5))
    items = paper_with_references(tmp_path, lambda p: put(p, 60, 60, BODY * 3), slide("References I", 1), slide("References II", 6), slide("References (cont.)", 11))
    assert [i["marker"] for i in items if "marker" in i] == ["[references removed]"] and not [i for i in items if "Journal of Generated Papers" in str(i) or i["page"] > 2 and "id" in i]


def test_works_listed_in_the_introduction(tmp_path):
    items = paper_with_references(tmp_path, lambda p: (put(p, 60, 60, BODY), references(p, 160, 1, 4), put(p, 60, 290, BODY)), *[lambda p: put(p, 60, 60, BODY * 3)] * 4)
    assert not [i for i in items if "marker" in i] and len([i for i in items if "Journal of Generated Papers" in str(i)]) == 4


def test_the_index_with_the_references_kept_and_more_in_the_supplement():
    works = "".join(f"{n} | [{n}] A. Writer, The gate, 2019.\n" for n in range(3, 9))
    text = cli.indexed("--- p.1 ---\n## Contents\n## References\n## 1 Method\n1 | A.\n2 | B.\n## References\n" + works + "## A Proofs\n9 | C.\n## References\n" + works).split("\n")
    first, end = map(int, next(x for x in text if x.startswith("main text")).split("lines ")[1].split("-"))
    assert text[end - 1] == "2 | B." and text[first - 1] == "--- p.1 ---"


@pytest.mark.parametrize("numerator", ["c", "4", "x"])
def test_the_numerator_of_a_fraction_is_not_a_page_number(tmp_path, numerator):
    path = tmp_path / "fraction.pdf"
    with pymupdf.open() as doc:
        p = doc.new_page()
        put(p, 70, 70, ["This paragraph leads into the following formula."])
        for x, y, word in [(100, 150, "x + y ="), (152, 143, numerator), (152, 157, "a."), (290, 750, "iv")]:
            p.insert_text((x, y), word, fontsize=11)
        doc.save(path)
    items = [s for s in cli.sentence_rects(str(path), cli.extract_sentences(str(path))) if "id" in s]
    assert items[-1]["text"] == f"x + y = {numerator} a." and items[-1]["rects"]


def test_a_line_number_to_the_left_of_code_is_not_part_of_an_equation(tmp_path):
    def draw(p):
        p.insert_text((55, 150), "4", fontsize=11)
        p.insert_text((74, 150), "code = 1", fontsize=11)
    assert sentences(tmp_path, draw) == ["code = 1"]


def test_the_pieces_of_a_formula_are_one_entry(tmp_path):
    """Its fractions, the bounds of its sum, a large bracket and its number have a block each."""
    def draw(p):
        put(p, 60, 60, ["The state is then updated by"])
        for x, y, s in ((120, 100, "h = g a +"), (180, 93, "N"), (178, 100, "X"), (180, 108, "i=1"), (200, 100, "V x"), (225, 100, "!"), (300, 100, "(1)")):
            put(p, x, y, [s])
        put(p, 60, 140, ["which keeps the cost linear in the length."])
        for i, row in enumerate(("0.41", "0.38", "0.52")):
            for k in range(3):
                put(p, 60 + 40 * k, 200 + 30 * i, [row])
    found = sentences(tmp_path, draw)
    assert found[0] == "The state is then updated by" and found[2] == "which keeps the cost linear in the length."
    assert sorted(found[1].split()) == sorted("h = g a + N X i=1 V x ! (1)".split())
    assert found[3:] == ["0.41 0.41 0.41", "0.38 0.38 0.38", "0.52 0.52 0.52"], "the rows of a table stay apart"


@pytest.mark.parametrize(("pieces", "entries"), [
    # (x, y, text), a line 12 pt high every 14 pt, with a size of its own as the fourth
    ([(100, 0, "x = a + b"), (260, 0, "(1)"), (100, 14, "y = c - d"), (260, 14, "(2)")], ["x = a + b (1)", "y = c - d (2)"]),
    ([(100, 0, "x = a"), (100, 14, "y = b")], ["x = a", "y = b"]),
    ([(100, 0, "1: w = u"), (100, 14, "2: for t"), (100, 28, "3: w = v")], ["1: w = u", "2: for t", "3: w = v"]),
    ([(100, 0, "Fold"), (100, 14, "Gate"), (100, 28, "State")], ["Fold", "Gate", "State"]),
    ([(100, 6, "h ="), (120, 0, "exp(a)"), (120, 14, "log(b) + c"), (190, 6, "max(z)"), (260, 6, "(3)")], ["h = exp(a) log(b) + c max(z) (3)"]),
    ([(100, 8, "s ="), (120, 0, "N", 7), (118, 8, "X"), (118, 20, "i = 1, n", 7), (140, 8, "x")], ["s = N X i = 1, n x"]),
    ([(100, 0, "0.41"), (140, 0, "0.38"), (100, 14, "0.52"), (140, 14, "0.47")], ["0.41 0.38", "0.52 0.47"]),
])
def test_the_pieces_of_one_formula_and_formulas_below_each_other(pieces, entries):
    paras = []
    for n, (x, y, text, *size) in enumerate(pieces):
        size = size[0] if size else 10
        row = cli.Row(n, text, size, False, (x, y, x + 0.55 * size * len(text), y + 1.2 * size), n, "CMR", size)
        paras.append([n, text, "para", row, row, {"CMR"}])
    assert [q[1] for q in cli.whole_formulas(paras)] == entries


def test_a_figure_named_at_the_start_of_a_widely_spaced_line(tmp_path):
    lines = ["The gate decides at every step how much of the state of a passage is kept, as shown in",
             "Fig. 2. The other parts of the network stay as they were in the work before this one, so",
             "that the cost of the gate is small beside that of all the layers of the network, as we see in",
             "Fig. 3. The state of a passage is read by the next one, which is told how much of it to use", "at every step."]
    assert sentences(tmp_path, lambda p: put(p, 60, 60, lines, pitch=1.9)) == [
        lines[0] + " Fig. 2.", lines[1][8:] + " " + lines[2] + " Fig. 3.", lines[3][8:] + " at every step."]


def test_references_named_in_the_contents_and_in_a_running_head(tmp_path):
    def contents(p):
        put(p, 60, 60, ["Contents"], size=14, font="hebo")
        put(p, 60, 100, ["1 Introduction . . . . . . . . . . . . . . . . 2", "2 Method . . . . . . . . . . . . . . . . . . . 3"])
        put(p, 60, 130, ["References"], font="hebo")
        put(p, 60, 150, ["A Proofs . . . . . . . . . . . . . . . . . . . 5"])
    def last(p):
        put(p, 60, 30, ["References"], size=8)
        put(p, 60, 60, BODY + ["every model."])
        put(p, 60, 160, ["References"], size=14, font="hebo")
        references(p, 190, 1, 8, font="hebo")   # their first lines are bold: no headings
    items = paper_with_references(tmp_path, contents, lambda p: put(p, 60, 60, BODY * 3), last, lambda p: put(p, 60, 60, PROOF * 6))
    marks = [k for k, i in enumerate(items) if "marker" in i]
    assert len(marks) == 1 and items[marks[0]]["page"] == 3
    assert [i["text"] for i in items if i["page"] == 3 and "id" in i][:2] == [FIRST, SECOND + " every model."]
    assert not [i for i in items if "Journal of Generated Papers" in str(i)]
    assert [i for i in items if i["page"] == 4 and "id" in i], "the appendix, whose heading is not told, is no part of the references"
    text = cli.indexed(cli.render_sentences(items)).split("\n")
    first, end = map(int, cli.re.match(r"main text: lines (\d+)-(\d+)", next(x for x in text if x.startswith("main text")))[0].split("lines ")[1].split("-"))
    assert SECOND + " every model." in "\n".join(text[first - 1:end])


def test_the_main_text_beside_a_longer_appendix_in_a_smaller_size(tmp_path):
    """The size of most of a paper's words may be the appendix's: the lines of its main text are no headings for that."""
    small = ["The proof goes through the steps of the network one after the other and bounds the error that every one of them adds",
             "to the state, which is small when the gate is closed and grows with the number of the passages that hold the evidence."]
    with pymupdf.open() as doc:
        for n in range(5):
            page = doc.new_page()
            if n == 0:
                put(page, 60, 60, ["2 The Gated Network and", "the Training of Its Parts"], size=12, font="hebo")
                put(page, 60, 110, BODY)
                put(page, 330, 110, ["every model. The gate decides at every step how", "much of it is kept. The state is small, and so is", "the cost of every step of the network on a card."])
            else:
                for i in range(12):
                    put(page, 60, 60 + 50 * i, small, size=8)
        doc.save(tmp_path / "p.pdf")
    items = cli.extract_sentences(str(tmp_path / "p.pdf"))
    assert [i["heading"] for i in items if "heading" in i] == ["2 The Gated Network and the Training of Its Parts"]
    assert [i["text"] for i in items if i["page"] == 1 and "id" in i] == [
        FIRST, SECOND + " every model.", "The gate decides at every step how much of it is kept.",
        "The state is small, and so is the cost of every step of the network on a card."]


def test_the_text_layer_of_a_scan(tmp_path):
    """Its lines, or words, have sizes of their own, a little off: they are one text all the same, and a heading is still one."""
    noise = [0, .45, -.4, .3, -.25, .5, -.45, .15, -.1, .35, -.3, .2]
    heads = ["3 The Gated Network", "4 Three Data Sets"]

    def write(page, x, y, line, k, size=10):
        for n, word in enumerate(line.split()):
            page.insert_text((x, y), word, fontsize=size + noise[(k + 5 * n) % len(noise)])
            x += pymupdf.get_text_length(word, fontsize=size) + 0.42 * size
    with pymupdf.open() as doc:
        for n in range(2):
            page = doc.new_page()
            write(page, 60, 60, heads[n], n, size=13)
            for i, line in enumerate(BODY * 3):   # widely spaced: a block for every line
                write(page, 60, 100 + 24 * i, line if i % 5 != 4 else line + " all.", 7 * i + n)
        doc.save(tmp_path / "p.pdf")
    items = cli.extract_sentences(str(tmp_path / "p.pdf"))
    assert [i["heading"] for i in items if "heading" in i] == heads
    assert [i["text"] for i in items if "id" in i] == [FIRST, SECOND + " all."] * 6


def test_a_long_abstract_in_a_smaller_size_does_not_cut_the_introduction(tmp_path):
    def first(p):
        put(p, 80, 60, ["We present a network that keeps the state of every passage and passes it on to the next.", "Later passages can use the evidence that was found before and the gate decides how much"] * 7, size=8)
        put(p, 60, 660, BODY * 2)
    items = two_pages(tmp_path, first, lambda p: put(p, 60, 60, ["every model with its own seed on the same card", "that we have. The spread is small and it does not", "change the order of the methods in the table."] + BODY))
    over = [i for i in items if i.get("parts")]
    assert len(over) == 1 and over[0]["text"] == SECOND + " every model with its own seed on the same card that we have."


def test_a_sentence_goes_on_beyond_an_algorithm(tmp_path):
    """Its title and its lines stand at the size of the text and at its left edge."""
    def second(p):
        put(p, 60, 60, ["Algorithm 1 Training of the gated network"])
        put(p, 60, 84, ["Require: the passages and the questions of a set", "for each question of the set do", "the state goes through the gate", "end for"], pitch=1.4)
        put(p, 60, 170, REST + ["It does not change the order of the methods in the"] + BODY)
    items = two_pages(tmp_path, lambda p: put(p, 60, 700, BODY), second)
    assert [i["text"] for i in items if i.get("parts")] == [SECOND + " " + OVER]


def test_a_line_behind_the_head_of_its_paragraph(tmp_path):
    """Widely spaced: the line behind a bold run-in head starts farther right than the one below it."""
    def draw(p):
        put(p, 60, 100, ["Setup."], font="hebo")
        put(p, 110, 100, ["The network keeps the state of all the"])
        put(p, 60, 124, ["passages and passes it on to the next one in the", "order of the text, so that later passages use it.", "The gate decides at every step how much of it is", "kept for the next one, and it is trained with the", "network on the three data sets that we describe."], pitch=2.4)
    texts = [i["text"] for i in listed(tmp_path, draw) if "id" in i]
    assert texts[0].endswith("The network keeps the state of all the passages and passes it on to the next one in the order of the text, so that later passages use it.")


def test_what_is_bold_or_large_and_no_heading(tmp_path):
    def draw(p):
        put(p, 60, 60, BODY * 2)
        put(p, 60, 220, ["The first of our results is that a gate is enough", "to link the passages of a long document, and the", "second one is that it costs almost nothing."], font="hebo")
        put(p, 60, 300, ["method        error"])
        put(p, 60, 314, ["baseline"]), put(p, 140, 314, ["0.412"], font="hebo")
        put(p, 60, 400, ["encoder and decoder"], size=13)
        put(p, 60, 430, ["y = W x + b"], size=13)
        put(p, 60, 480, ["Limitations"], font="hebo")
        put(p, 60, 500, BODY)
    assert [i["heading"] for i in listed(tmp_path, draw) if "heading" in i] == ["Limitations"]


def test_a_table_caption_in_capitals(tmp_path):
    lines = ["TABLE I", "THE RECALL OF EVERY ONE OF THE METHODS THAT WE", "HAVE TRIED ON THE DATA SETS."]
    def draw(p):
        put(p, 60, 60, BODY)
        for i, line in enumerate(lines):
            p.insert_text((180 - pymupdf.get_text_length(line, fontsize=7) / 2, 200 + 9 * i), line, fontsize=7)
        put(p, 60, 240, BODY)
    texts = [i["text"] for i in listed(tmp_path, draw) if "id" in i]
    assert [x for x in texts if x.startswith("TABLE")][0].endswith("DATA SETS.")


@pytest.mark.parametrize("line", ["given by", "GMP-Net as follows:"])
def test_a_sentence_stops_where_a_formula_goes_on(tmp_path, line):
    """The words after the formula are not joined with those of the page before, over the line between them."""
    def second(p):
        put(p, 60, 60, [line])
        put(p, 120, 90, ["L(x) = min f(x) + g(y)      (4)"], font="tiit")
        put(p, 60, 120, ["where x is the state of the network after the last", "passage and y the answer to the question."])
    items = two_pages(tmp_path, lambda p: put(p, 60, 700, BODY), second)
    assert not [i for i in items if "where x" in i["text"] and "We train" in i["text"]]
    items = two_pages(tmp_path, lambda p: (put(p, 60, 700, BODY), put(p, 120, 775, ["L(x) = min f(x) + g(y)      (4)"])),
                      lambda p: put(p, 60, 60, ["where x is the state of the network after the last", "passage and y the answer to the question."]))
    assert not [i for i in items if i.get("parts")]


def test_earlier_numbers_get_the_places_their_version_did_not_write(tmp_path, capsys):
    two_pages(tmp_path, lambda p: put(p, 60, 640, BODY), lambda p: put(p, 60, 120, REST))
    data = extract(tmp_path)
    old = [{"id": 1, "page": 1, "para": 1, "text": FIRST}, {"id": 2, "page": 1, "para": 1, "text": SECOND}, {"id": 3, "page": 2, "para": 2, "text": "The spread is small."}]
    (tmp_path / "s.json").write_text(json.dumps({"pdf": data["pdf"], "pdf_sha256": data["pdf_sha256"], "sentences": old, "headings": []}), encoding="utf-8")
    cli.main(["extract", "--pdf", str(tmp_path / "p.pdf"), "--sentences", str(tmp_path / "s.json"), "--out", str(tmp_path / "s.txt")])
    again = json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in again["sentences"]] == [4, 5, 6]
    assert [len(s["rects"]) for s in again["earlier"][0]] == [4, 2, 1] and again["earlier"][0][2]["rects"] == again["sentences"][2]["rects"]


@pytest.mark.parametrize(("a", "b", "whole"), [
    ("the exper-", "iments show", "the experiments show"), ("a cross-", "domain study", "a cross-domain study"), ("learning-", "based methods", "learning-based methods"), ("the short-", "and long-term one", "the short- and long-term one"),
    ("our GMP-", "Net is", "our GMP-Net is"), ("the Uni-", "Field model", "the UniField model"), ("pages 10-", "20", "pages 10-20"), ("an end-to-", "end model", "an end-to-end model"),
    ("a non-autoregres-", "sive model", "a non-autoregressive model"),
    ("a text-", "to-image model", "a text-to-image model"), ("the state-", "of-the-art", "the state-of-the-art"), ("a 12-", "layer network", "a 12-layer network"),
    ("the LLM-", "generated text", "the LLM-generated text"), ("the k-", "nearest ones", "the k-nearest ones"), ("a pre-", "to post-test gain", "a pre- to post-test gain"),
    ("el rendimien-", "to de la red", "el rendimiento de la red"), ("Vor-", "und Nachteile", "Vor- und Nachteile"), ("peut-", "être", "peut-être"),
    ("the en\u00ad", "coder", "the encoder"), ("one word -", "and more", "one word - and more"), ("the", "next", "the next")])
def test_a_word_broken_at_the_end_of_a_line(a, b, whole):
    assert cli.over_line(a, b, cli.compounds(["on a Cross-domain set of UniField"])) == whole


def test_a_highlight_has_the_words_that_lines_break(tmp_path, capsys):
    lines = ["We train every one of the en-", "coders on a large-scale set of docu-", "ments, and the cross-domain and large-", "scale runs of GMP-", "Net reach the best mean."]
    whole = "We train every one of the encoders on a large-scale set of documents, and the cross-domain and large-scale runs of GMP-Net reach the best mean."
    with pymupdf.open() as doc:
        doc.new_page()
        for i, line in enumerate(lines):
            doc[0].insert_text((60, 100 + 12 * i), line, fontsize=10)
        doc.save(tmp_path / "p.pdf")
    assert [s["text"] for s in extract(tmp_path)["sentences"]] == [whole]
    cfg = dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[])
    for entry in ({"id": 1}, {"page": 1, "text": whole}, {"page": 1, "text": " ".join(lines)}):
        out, missed = cli.build(dict(cfg, highlights=[entry]))
        assert missed == [] and out[0]["text"] == whole
    assert cli.spell([(0, 0, 1, 1, "camou\ufb02age", 0, 0, 0), (0, 0, 1, 1, "\ufb01rst", 0, 0, 1)]) == "camouflage first" and cli._listed_as("camouflage", "camou\ufb02age")
    assert cli.norm_str("cross\u2010domain en\u00adcoder") == "crossdomainencoder"
    # what the version before stored is the same annotation: found on the page again, and left out when the user deleted it
    old = dict(out[0], text=" ".join(lines))
    assert cli._listed_as(whole, old["text"]) and cli._listed_as(whole, old["text"][:80]) and not cli._listed_as(whole, "We train every one")
    assert cli.deleted_entries(out, {"OLD": cli.written_fields(old)}, {"annotations": []}) == {0: "OLD"}


def extract(tmp_path, *args):
    out = tmp_path / "sentences.json"
    assert cli.main(["extract", "--pdf", str(tmp_path / "p.pdf"), "--sentences", str(out), "--out", str(tmp_path / "sentences.txt"), *args]) in (0, None)
    return json.loads(out.read_text(encoding="utf8"))


def test_a_number_never_means_another_sentence(tmp_path, capsys):
    sentences(tmp_path, lambda p: put(p, 60, 100, BODY + ["every model."]))
    first = extract(tmp_path)
    assert [s["id"] for s in first["sentences"]] == [1, 2] and "earlier" not in first
    assert extract(tmp_path) == first, "the same sentences keep their numbers"
    # the file as a version before wrote it, with the sentences cut
    cut = [{"id": 1, "page": 1, "para": 1, "text": FIRST}, {"id": 2, "page": 1, "para": 1, "text": SECOND}, {"id": 3, "page": 1, "para": 2, "text": "every model."}]
    (tmp_path / "sentences.json").write_text(json.dumps(dict(first, sentences=cut)), encoding="utf8")
    again = extract(tmp_path)
    assert [s["id"] for s in again["sentences"]] == [4, 5] and [s["id"] for s in again["earlier"][0]] == [1, 2, 3]
    assert "\n4 | The network" in (tmp_path / "sentences.txt").read_text(encoding="utf8")
    assert extract(tmp_path) == again
    # an earlier configuration still names its sentences
    out, missed = cli.build(dict(cli.DEFAULTS, pdf=str(tmp_path / "p.pdf"), item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[],
                                 highlights=[{"id": 2, "comment": "c"}, {"id": 5, "comment": "c"}]))
    assert missed == [] and [a["text"] for a in out] == [SECOND, SECOND + " every model."]


@pytest.mark.parametrize("damage", [{"earlier": 5}, {"earlier": [[{"id": None, "text": "x"}]]}, {"sentences": [{"id": "7", "page": 1, "text": "x"}]}, {"sentences": [{"id": 7, "page": 1, "text": 3}]}])
def test_a_damaged_file_is_written_anew(tmp_path, capsys, damage):
    sentences(tmp_path, lambda p: put(p, 60, 100, BODY + ["every model."]))
    good = extract(tmp_path)
    (tmp_path / "sentences.json").write_text(json.dumps(dict(good, **damage)), encoding="utf8")
    assert [s["text"] for s in extract(tmp_path)["sentences"]] == [s["text"] for s in good["sentences"]]


def test_the_numbers_start_again_for_another_file(tmp_path, capsys):
    sentences(tmp_path, lambda p: put(p, 60, 100, BODY + ["every model."]))
    extract(tmp_path)
    sentences(tmp_path, lambda p: put(p, 60, 100, ["Another file has other sentences in it."]))
    data = extract(tmp_path)
    assert [s["id"] for s in data["sentences"]] == [1] and "earlier" not in data
