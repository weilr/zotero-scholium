"""Papers in Chinese or Japanese, written without spaces: a highlight covers its sentence and not the whole lines; and what the
matching without spaces means for papers in English: whole words first. The margins beside a column with lines that reach
into them, and a page of one column."""
import pymupdf
import pytest

from zotero_scholium import cli

LINES = ["本文提出一种新的检索方法。该方法在三个数据集", "上都优于基线。我们还发现，训练时间缩短了一半。", "最后讨论了BERT-large模型的局限。代码已经公开。"]
SENTENCES = ["本文提出一种新的检索方法。", "该方法在三个数据集上都优于基线。", "我们还发现，训练时间缩短了一半。", "最后讨论了BERT-large模型的局限。", "代码已经公开。"]


def chinese(path):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 120), LINES, fontsize=11, fontname="china-s", lineheight=1.5)
        doc.save(path)
    return str(path)


def built(pdf, tmp_path, **lists):
    cfg = dict(cli.DEFAULTS, pdf=pdf, item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[], **lists)
    return cli.build(cfg)


def test_the_sentences_of_a_chinese_paragraph(tmp_path):
    assert [i["text"] for i in cli.extract_sentences(chinese(tmp_path / "p.pdf")) if "id" in i] == SENTENCES


def test_a_smaller_caption_and_a_subscript_in_widely_spaced_chinese_text(tmp_path):
    path = tmp_path / "thesis.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        def put(x, y, text, size=12):
            page.insert_text((x, y), text, fontsize=size, fontname="china-s")

        put(180, 90, "图4-2 检索模型结构示意图", 10.5)
        put(96, 105, "这篇文章提出一种新的检索方法。它将数据转化为向量并存入一个检索")
        put(72, 125, "系统中。第二项测试在不同语言中比较了三种方法的结果，发现新方法表现")
        put(72, 145, "更好。为了进一步分析各组实验的误差，我们采用了一个新的相似度计量方")
        put(72, 165, "法。相比之前的工作，我们对模型")
        put(252, 170, "2", 8)
        put(260, 165, "的效率进行了分析，然后在文档中检")
        put(72, 185, "索。")
        put(72, 205, "为了进行最后一组对比，我们还需要重复这些实验。")
        doc.save(path)
    texts = [s["text"] for s in cli.extract_sentences(str(path)) if "id" in s]
    assert texts[:3] == ["图4-2 检索模型结构示意图", "这篇文章提出一种新的检索方法。", "它将数据转化为向量并存入一个检索系统中。"]
    assert texts[-2].endswith("的效率进行了分析，然后在文档中检索。")


def test_a_chinese_highlight_covers_its_sentence_alone(tmp_path):
    out, missed = built(chinese(tmp_path / "p.pdf"), tmp_path, highlights=[{"page": 1, "text": s} for s in SENTENCES])
    assert missed == [] and [a["text"] for a in out] == SENTENCES
    rects = [a["position"]["rects"] for a in out]
    assert [len(r) for r in rects] == [1, 2, 1, 1, 1], "the second runs over a line break"
    first, second = rects[0][0], rects[1][0]
    assert first[0] == pytest.approx(72, abs=1) and first[2] == pytest.approx(72 + 13 * 11, abs=1.5) and second[0] >= first[2] - 0.5
    assert not [w for w in cli.check_style(out, dict(cli.DEFAULTS, out_dir=str(tmp_path), comments=False)) if w["kind"] == "overlap"]
    assert len({a["sortIndex"] for a in out}) == 5


def test_tight_chinese_punctuation_does_not_overlap_the_next_sentence(tmp_path):
    first, second = "我们读了一篇。", "下一句都是中文。"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 120), first, fontsize=12, fontname="china-s")
        page.insert_text((72 + len(first) * 12 - 2.3, 120), second, fontsize=12, fontname="china-s")
        doc.save(tmp_path / "tight.pdf")
    out, missed = built(str(tmp_path / "tight.pdf"), tmp_path, highlights=[{"page": 1, "text": s} for s in (first, second, "一篇。下一句")])
    assert not missed and [a["text"] for a in out] == [first, second, "一篇。下一句"]
    assert out[0]["position"]["rects"][0][2] == out[1]["position"]["rects"][0][0]
    warnings = cli.check_style(out, dict(cli.DEFAULTS, out_dir=str(tmp_path), comments=False))
    assert [w["text"] for w in warnings if w["kind"] == "overlap"] == ["一篇。下一句", "一篇。下一句"]


def test_a_phrase_inside_a_chinese_sentence(tmp_path):
    out, missed = built(chinese(tmp_path / "p.pdf"), tmp_path, highlights=[{"page": 1, "text": "训练时间"}, {"page": 1, "text": "最后讨论 … 模型的局限"}])
    assert missed == [] and [a["text"] for a in out] == ["训练时间", "最后讨论了BERT-large模型的局限"]


def test_characters_without_boxes_of_their_own_share_the_runs_width():
    class Page:
        def get_text(self, *a, **k):
            return {"blocks": []}
    words = [(10.0, 0.0, 70.0, 12.0, "用AB法。", 0, 0, 0), (80.0, 0.0, 90.0, 12.0, "好", 0, 0, 1)]
    got = cli.page_words(Page(), words)
    assert [(w[4], round(w[0], 1), round(w[2], 1), w[7]) for w in got] == [("用", 10, 25, 0), ("AB", 25, 40, 1), ("法", 40, 55, 2), ("。", 55, 70, 3), ("好", 80, 90, 4)]
    assert cli.spell(got) == "用AB法。好"


def test_spaces_beside_characters():
    line = lambda text, block, i, *glued: (0, 0, 9, 9, text, block, 0, i, *glued)
    assert cli.spell([line("使", 0, 0), line("用", 0, 1, True), line("BERT", 0, 2), line("模", 0, 3), line("型", 0, 4, True)]) == "使用 BERT 模型", "as on the line"
    assert cli.spell([line("比较，", 0, 0), line("BERT", 1, 0), line("model", 2, 0)]) == "比较，BERT model"
    assert cli.joined("分别为", "0.3") == "分别为0.3" and cli.joined("the", "“first”") == "the “first”" and cli.joined("a – ", "") == "a – "


def test_words_of_other_languages_stay_as_they_are():
    words = [(0, 0, 9, 9, "The", 0, 0, 0), (10, 0, 19, 9, "method", 0, 0, 1), (20, 0, 29, 9, "방법은", 0, 0, 2)]
    assert cli.page_words(None, words) is words and cli.spell(words) == "The method 방법은"


@pytest.mark.parametrize(("text", "parts"), [
    ("他问：“这可行吗？”答案是肯定的，见下文。", ["他问：“这可行吗？”", "答案是肯定的，见下文。"]),
    ("误差为3．5倍以下。见图1。其余从略不再赘述。", ["误差为3．5倍以下。见图1。", "其余从略不再赘述。"]),
    ("本文提出一种新的方法. 该方法在数据集上优于基线.代码已经公开, 见附录.", ["本文提出一种新的方法.", "该方法在数据集上优于基线.", "代码已经公开, 见附录."]),
    ("この手法は有効である。結果を表に示す。", ["この手法は有効である。", "結果を表に示す。"]),
    ("We test it. It works well on Fig. 3 of the paper.", ["We test it.", "It works well on Fig. 3 of the paper."]),
])
def test_sentence_ends(text, parts):
    assert cli.split_sentences(text) == parts


def test_a_dash_between_characters_stays_in_the_text(tmp_path):
    line = "我们采用编码器-解码器结构——一种常见的做法。其余从略。"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 100), line, fontsize=11, fontname="china-s")
        doc.save(tmp_path / "p.pdf")
    out, _ = built(str(tmp_path / "p.pdf"), tmp_path, highlights=[{"page": 1, "text": line[:-5]}])
    assert out[0]["text"] == line[:-5]


def test_an_indent_of_wide_spaces_does_not_move_the_boxes(tmp_path):
    first, second = "使用Bidirectional-Transformer-illi-models模型。", "该方法有效。"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 100), "\u3000\u3000" + first + second, fontsize=11, fontname="china-s")
        doc.save(tmp_path / "p.pdf")
    out, _ = built(str(tmp_path / "p.pdf"), tmp_path, highlights=[{"page": 1, "text": first}])
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        end = next(c["bbox"][2] for b in doc[0].get_text("rawdict")["blocks"] for l in b["lines"] for s in l["spans"] for c in s["chars"] if c["c"] == "。")
    x0, _, x1, _ = out[0]["position"]["rects"][0]
    assert out[0]["text"] == first and x0 == pytest.approx(94, abs=1) and x1 == pytest.approx(end, abs=2)


def test_an_occurrence_counted_inside_of_words_still_counts(tmp_path):
    pdf = page(tmp_path, "SGDM is one of them.", "SGDR is another.", "SGD is the last.")
    out, missed = built(pdf, tmp_path, highlights=[{"page": 1, "text": "SGD", "occurrence": 3}, {"page": 1, "text": "SGD"}])
    assert missed == [] and [a["text"] for a in out] == ["SGD", "SGD"]


def page(tmp_path, *lines, x=72, size=10, leading=30):
    with pymupdf.open() as doc:
        p = doc.new_page()
        for i, line in enumerate(lines):
            p.insert_text((x, 120 + i * leading), line, fontsize=size)
        doc.save(tmp_path / "p.pdf")
    return str(tmp_path / "p.pdf")


def test_whole_words_come_first(tmp_path):
    pdf = page(tmp_path, "We compare AdamW with other estimates of the rate.", "The rest of the runs use Adam.", "A subword such as embed stands in embedding only here.")
    out, missed = built(pdf, tmp_path, highlights=[{"page": 1, "text": "Adam"}, {"page": 1, "text": "The rest"}, {"page": 1, "text": "beddin"}])
    assert missed == [] and [a["text"] for a in out] == ["Adam.", "The rest", "embedding"]
    assert not any(a.get("occurrences") for a in out)


def test_a_sentence_over_a_column_break_leaves_the_footnote_out(tmp_path):
    with pymupdf.open() as doc:
        doc.new_page()
        p = doc[0]
        p.insert_text((50, 640), ["We assume that the additive noise of every", "single step is"], fontsize=10)
        p.insert_text((50, 700), ["1 The code and all of the data sets", "are available online."], fontsize=8)
        p.insert_text((310, 100), ["independent of the model input. The next", "sentence follows."], fontsize=10)
        doc.save(tmp_path / "p.pdf")
    out, missed = built(str(tmp_path / "p.pdf"), tmp_path, highlights=[{"page": 1, "text": "We assume that the additive … of the model input."}])
    assert missed == [] and out[0]["text"] == "We assume that the additive noise of every single step is independent of the model input."
    assert len(out[0]["position"]["rects"]) == 3


def test_a_span_over_blocks_of_one_size_is_kept_whole(tmp_path):
    out, _ = built(page(tmp_path, "The first paragraph ends here.", "A second one stands between.", "The third is the last of them.", leading=60), tmp_path,
                   highlights=[{"page": 1, "text": "The first paragraph … the last of them."}])
    assert "A second one stands between." in out[0]["text"]


def test_a_part_of_words_found_twice_is_reported(tmp_path):
    out, _ = built(page(tmp_path, "AdamW is used first.", "AdamX is used later."), tmp_path, highlights=[{"page": 1, "text": "Adam"}])
    assert out[0]["text"] == "AdamW" and out[0]["occurrences"] == 2


def test_a_margin_note_leaves_a_hanging_number_uncovered(tmp_path):
    body = "The method improves the result on every benchmark and keeps its cost at the level of the baseline here."
    with pymupdf.open() as doc:
        p = doc.new_page()
        for i in range(30):
            p.insert_text((150, 100 + i * 14), body, fontsize=7.5)
        p.insert_text((112, 100 + 30 * 14), "3.2.1  Estimating the noise of the first step", fontsize=10)
        p.insert_text((150, 100 + 32 * 14), "Another paragraph starts under the heading of this section and goes on for a line or so.", fontsize=7.5)
        doc.save(tmp_path / "p.pdf")
    out, missed = built(str(tmp_path / "p.pdf"), tmp_path, summaries=[{"page": 1, "anchor": "Estimating the noise", "text": "估计第一步的噪声。", "side": "left"}])
    assert missed == []
    box = out[0]["position"]["rects"][0]
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        H = doc[0].rect.height
        assert not [w[4] for w in doc[0].get_text("words") if w[0] < box[2] and w[2] > box[0] and H - w[3] < box[3] - 1 and H - w[1] > box[1] + 1]


def test_a_watermark_leaves_the_margins_free(tmp_path):
    """Text across the page and the spaces at a line's end have a box that reaches into the margins, and nothing there."""
    def pdf(name, more):
        with pymupdf.open() as doc:
            doc.new_page()
            p = doc[0]
            for i in range(40):
                p.insert_text((160, 90 + i * 14), f"Line {i} of the only column says what the method does with it.", fontsize=9)
            more(p)
            doc.save(tmp_path / name)
        with pymupdf.open(tmp_path / name) as doc:
            return cli.PageIndex(doc[0]).margin_text_rects()
    assert pdf("a.pdf", lambda p: None) == []
    assert pdf("b.pdf", lambda p: p.insert_text((60, 700), "ACCEPTED MANUSCRIPT", fontsize=50, morph=(pymupdf.Point(60, 700), pymupdf.Matrix(50)))) == []
    assert pdf("c.pdf", lambda p: p.insert_text((160, 700), "A line that ends in spaces." + " " * 90, fontsize=9)) == []


def test_two_columns_under_a_listing_of_the_full_width(tmp_path):
    with pymupdf.open() as doc:
        doc.new_page()
        p = doc[0]
        for i in range(34):
            p.insert_text((50, 80 + i * 13), "for each passage in the list of the document do: update the state with the gate and keep the result", fontsize=9.5)
        for i in range(12):
            for at in (50, 310):
                p.insert_text((at, 560 + i * 13), "The words of this line fill one column", fontsize=9.5)
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        assert not doc[0].get_text("words")[0][0] > 60 and cli.PageIndex(doc[0]).two_col == cli_old_rule(doc[0])


def cli_old_rule(page):
    """By the words over the middle alone."""
    body = [w for w in page.get_text("words") if len(w[4]) > 1 and w[1] > 40 and w[3] < page.rect.height - 30]
    mid = page.rect.width / 2
    return sum(1 for w in body if w[0] < mid - 6 and w[2] > mid + 6) < max(3, len(body) * 0.02)


def test_one_column_whose_lines_break_at_the_middle(tmp_path):
    """Few words stand over the middle of the page by chance; the lines run across it all the same."""
    with pymupdf.open() as doc:
        doc.new_page(), doc.new_page()
        one, two = doc[0], doc[1]
        left, right = "The words of every line of it end right before ", "the middle and go on right after it here"
        x = one.rect.width / 2 - pymupdf.get_text_length(left, fontsize=9.5) + 1.3   # the middle falls between two words
        for i in range(30):
            one.insert_text((x, 100 + i * 14), left + right, fontsize=9.5)
            for at in (50, 310):
                two.insert_text((at, 100 + i * 14), "The words of this line fill one column", fontsize=9.5)
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        assert (cli.PageIndex(doc[0]).two_col, cli.PageIndex(doc[1]).two_col) == (False, True)
