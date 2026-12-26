"""Figures and tables found by their captions (find_figures): the caption with the drawing or image beside it (a figure)
or the rows and rules under it (a table), in its own column; a sentence that mentions a figure is no caption; a box round
a caption is not content, and a caption may stand beside its figure. The labels a configuration may give (figure_label),
the index line extract writes, and the figures in sentences.json. PDFs are made here with PyMuPDF."""
import json

import pymupdf
import pytest

from zotero_scholium import cli

BODY = "The method is trained on every benchmark and evaluated on the held out split."


def save(doc, tmp_path, name="f.pdf"):
    path = tmp_path / name
    doc.save(path)
    return str(path)


def contains(outer, inner, tol=0.5):
    return outer[0] <= inner[0] + tol and outer[1] <= inner[1] + tol and outer[2] >= inner[2] - tol and outer[3] >= inner[3] - tol


@pytest.fixture
def figure_pdf(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()   # 612 x 792
    page.insert_text((72, 70), BODY, fontsize=10)
    page.draw_rect(pymupdf.Rect(150, 100, 450, 250), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
    page.insert_text((150, 270), "Figure 1: Results on all benchmarks.", fontsize=9)
    page.insert_text((72, 330), "As Figure 1 shows, " + BODY, fontsize=10)
    page.insert_text((72, 350), "Figure 1 shows the pipeline we use in every experiment.", fontsize=10)
    return save(doc, tmp_path)


def test_a_figure_is_its_caption_and_the_drawing_above_it(figure_pdf):
    found = cli.find_figures(pymupdf.open(figure_pdf))
    assert [(f["kind"], f["number"], f["page"]) for f in found] == [("figure", "1", 1)], "a sentence that mentions it is no caption"
    r = found[0]["rect"]
    assert contains(r, [150, 100, 450, 250]) and r[3] >= 270 - 1, r     # the drawing and the caption's line
    assert r[1] > 75 and r[3] < 320, r                                   # not the body text above or below


def test_a_table_is_its_caption_and_the_rows_and_rules_under_it(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((100, 100), "Table 2. Accuracy on the test set.", fontsize=9)
    for y in (110, 125, 185):
        page.draw_line(pymupdf.Point(100, y), pymupdf.Point(500, y), color=(0, 0, 0), width=0.6)
    page.insert_text((110, 121), "Method      Accuracy", fontsize=8)
    for i, y in enumerate((140, 155, 170, 181)):
        page.insert_text((110, y), f"Model {i}      {80 + i}.0", fontsize=8)
    page.insert_text((72, 230), BODY, fontsize=10)
    found = cli.find_figures(pymupdf.open(save(doc, tmp_path)))
    assert [(f["kind"], f["number"]) for f in found] == [("table", "2")]
    r = found[0]["rect"]
    assert r[1] <= 92 and r[3] >= 185 and r[3] < 215, r                  # caption to the bottom rule, not the next paragraph
    assert r[0] <= 100 and r[2] >= 500


def test_a_figure_in_the_right_column_stays_there(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for y in range(80, 400, 14):
        page.insert_text((50, y), "Left column text that runs down", fontsize=9)
    page.draw_rect(pymupdf.Rect(330, 100, 560, 240), color=(0, 0, 0), fill=(0.7, 0.7, 0.9))
    page.insert_text((330, 258), "Figure 2: The right column's figure.", fontsize=9)
    found = cli.find_figures(pymupdf.open(save(doc, tmp_path)))
    assert [(f["kind"], f["number"]) for f in found] == [("figure", "2")]
    r = found[0]["rect"]
    assert r[0] >= 320 and contains(r, [330, 100, 560, 240]), r


def framed_caption(page, x0, y0, x1, text):
    """A caption in a box of its own across its column (x0 to x1), as AIP's journals set one: a frame 2 pt round its text
    and rules on the frame's top and bottom."""
    page.insert_text((x0 + 2, y0 + 10), text, fontsize=8)
    t = page.search_for(text)[0]
    page.draw_rect(pymupdf.Rect(x0 - 2, t.y0 - 2, x1 + 2, t.y1 + 2), color=(0.6, 0.6, 0.6), width=0.5)
    for y in (t.y0 - 2, t.y1 + 2):
        page.draw_line(pymupdf.Point(x0 - 2, y), pymupdf.Point(x1 + 2, y), color=(0, 0, 0), width=0.6)


def test_a_box_round_a_caption_is_not_its_figure(tmp_path):
    doc = pymupdf.open()
    for n in (1, 2, 3):   # every caption boxed: its box's lower rule does not make the figures' side the one below
        page = doc.new_page()
        page.draw_rect(pymupdf.Rect(110, 100, 500, 400), color=(0, 0, 0), fill=(0.8, 0.8, 0.9))
        framed_caption(page, 55, 420, 557, f"FIG. {n}. The overall architecture.")
        page.insert_text((60, 760), "Phys. Fluids 37, 015222 (2025)", fontsize=7)
    found = cli.find_figures(pymupdf.open(save(doc, tmp_path)))
    assert [(f["number"], f["page"]) for f in found] == [("1", 1), ("2", 2), ("3", 3)]
    for f in found:
        r = f["rect"]
        assert contains(r, [110, 100, 500, 400]) and r[3] <= 450, r   # the figure above and the box, not the page's foot


def test_a_caption_beside_its_figure(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(53, 460, 400, 700), color=(0, 0, 0), fill=(0.8, 0.9, 0.8))
    framed_caption(page, 435, 572, 557, "FIG. 2. Spatial decomposition.")
    found = cli.find_figures(pymupdf.open(save(doc, tmp_path)))
    assert [(f["kind"], f["number"]) for f in found] == [("figure", "2")]
    assert contains(found[0]["rect"], [53, 460, 400, 700]) and found[0]["rect"][2] > 500, found[0]["rect"]   # and the caption


def test_a_picture_reaching_into_its_caption_is_its_figure_not_the_other_column(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(40, 100, 290, 600), color=(0, 0, 0), width=0.8)     # an algorithm's box in the left column
    page.draw_rect(pymupdf.Rect(330, 100, 560, 250), color=(0, 0, 0), fill=(0.7, 0.8, 0.7))
    page.insert_text((330, 252), "Figure 4. A photo that reaches into its caption.", fontsize=9)
    found = cli.find_figures(pymupdf.open(save(doc, tmp_path)))
    assert [(f["kind"], f["number"]) for f in found] == [("figure", "4")]
    r = found[0]["rect"]
    assert contains(r, [330, 100, 560, 250]) and r[0] > 300, r


def test_a_figure_stops_at_the_caption_of_the_figure_above(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(100, 100, 500, 250), color=(0, 0, 0), fill=(0.8, 0.8, 0.9))
    page.insert_text((100, 260), "Figure 1: The first.", fontsize=8)
    page.draw_rect(pymupdf.Rect(100, 268, 500, 450), color=(0, 0, 0), fill=(0.9, 0.8, 0.8))
    page.insert_text((100, 462), "Figure 2: The second.", fontsize=8)
    found = {f["number"]: f["rect"] for f in cli.find_figures(pymupdf.open(save(doc, tmp_path)))}
    assert contains(found["2"], [100, 268, 500, 450]) and found["2"][1] > 255, found["2"]   # not Figure 1 above its caption
    assert contains(found["1"], [100, 100, 500, 250]) and found["1"][3] < 268, found["1"]


def test_a_caption_ends_before_a_larger_line_in_its_block():
    line = lambda y, size, text: {"bbox": [100, y, 400, y + size], "spans": [{"size": size, "text": text}]}
    lines = [line(300, 9, "Figure 2. The workflow"), line(311, 9, "of the system."), line(330, 11, "4.1 Database construction"),
             line(345, 10, "The main text goes on here.")]
    assert cli._caption_rect([100, 300, 400, 355], lines) == [100, 300, 400, 320]
    assert cli._caption_rect([100, 300, 400, 320], lines[:2]) == [100, 300, 400, 320], "a caption alone stays as it is"
    # the label on a line of its own, set smaller than the caption's text; a line without text first
    label = [line(300, 8, "Fig. 3."), line(310, 10, "The choice of the radius."), line(322, 10, "It grows with r.")]
    assert cli._caption_rect([100, 300, 400, 332], label) == [100, 300, 400, 332]
    blank = [line(296, 12, " "), line(300, 10, "Figure 15. Human-machine interaction."), line(330, 12, "5 Conclusions")]
    assert cli._caption_rect([100, 296, 400, 342], blank) == [100, 300, 400, 310]
    # a heading as large as the caption, after an empty line; empty lines round the caption alone
    heading = [line(296, 10, " "), line(300, 10, "Figure 7. Linear probing."), line(311, 10, "on the test set."), line(322, 10, " "),
               line(333, 10, "3.2.2 Periodic locality")]
    assert cli._caption_rect([100, 296, 400, 343], heading) == [100, 300, 400, 321]
    alone = [line(296, 10, " "), line(300, 10, "Figure 9. A batch."), line(311, 10, "It applies."), line(322, 10, " ")]
    assert cli._caption_rect([100, 296, 400, 332], alone) == [100, 296, 400, 332]
    # a table's cells, set smaller, in the caption's block
    table = [line(46, 10, "Table 3"), line(55, 10, "Ten categories of failures."), line(86, 6.4, "# Category Origin"),
             line(97, 6.4, "1 Syntax tool")]
    assert cli._caption_rect([100, 46, 400, 104], table) == [100, 46, 400, 65]
    # a label set larger than the caption's text, and an index set smaller within a line
    bold = [{"bbox": [100, 300, 400, 310], "spans": [{"size": 10, "text": "Figure 7:"}, {"size": 9, "text": "Sampled trajectories of the"}]},
            {"bbox": [100, 311, 400, 320], "spans": [{"size": 9, "text": "observation x"}, {"size": 6, "text": "t"}, {"size": 9, "text": " over time."}]}]
    assert cli._caption_rect([100, 300, 400, 320], bold) == [100, 300, 400, 320]
    fraction = [line(281, 10, "Figure 5: Runtime of neural solvers"), line(292, 10, "for predicting up to T ="), line(312, 7, "1"),
                line(314, 10, "32. Solver x implies x by x."), line(336, 10, "spectral solver.")]
    assert cli._caption_rect([100, 281, 400, 346], fraction) == [100, 281, 400, 346]
    formula = [line(372, 10.9, "Figure D2: Histogram of point-wise error weighted by"),
               {"bbox": [100, 383, 140, 398], "spans": [{"size": 10.9, "text": "g = "}, {"size": 8, "text": "∂CD"}]},
               line(398, 10.9, "the drag coefficient.")]
    assert cli._caption_rect([100, 372, 400, 408], formula) == [100, 372, 400, 408]
    smallcaps = [line(100, 10, "Figure 9: The velocity magnitude contours compared to the ground"),
                 {"bbox": [100, 111, 300, 121], "spans": [{"size": 10, "text": "truth at C"}, {"size": 8, "text": "YLINDER"},
                                                         {"size": 10, "text": "F"}, {"size": 8, "text": "LOW"}]}]
    assert cli._caption_rect([100, 100, 400, 121], smallcaps) == [100, 100, 400, 121]
    pieces = [line(100, 10, "Figure 2: Scatterplot with = 1: left:"),
              {"bbox": [100, 111, 300, 121], "spans": [{"size": 10, "text": "(β"}, {"size": 7, "text": "kl"}, {"size": 10, "text": " = 1, β"},
                                                      {"size": 7, "text": "cls"}, {"size": 10, "text": " = 100, 18.81%)"}]},
              line(122, 10, "middle and right: fully unsupervised.")]
    assert cli._caption_rect([100, 100, 400, 132], pieces) == [100, 100, 400, 132]


def test_a_group_of_drawings_across_another_caption_is_not_one_figure(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for y0, y1 in ((60, 200), (230, 400)):   # one drawing's parts across Figure 4's caption: a single group
        page.draw_rect(pymupdf.Rect(100, y0, 500, y1), color=(0, 0, 0), fill=(0.85, 0.85, 0.85))
    page.draw_line(pymupdf.Point(300, 190), pymupdf.Point(300, 240), color=(0, 0, 0), width=1)
    page.insert_text((100, 214), "Figure 4: The first one.", fontsize=8)
    page.insert_text((100, 414), "Figure 5: The second one.", fontsize=8)
    found = {f["number"]: f["rect"] for f in cli.find_figures(pymupdf.open(save(doc, tmp_path)))}
    assert "5" not in found or found["5"][1] > 205, found   # not both figures and Figure 4's caption


def test_a_figure_whose_drawings_touch_the_caption_above_keeps_them(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(100, 60, 500, 140), color=(0, 0, 0), fill=(0.8, 0.8, 0.9))
    page.insert_text((100, 152), "Figure 5: The first, whose caption the next drawing reaches into.", fontsize=8)
    page.draw_rect(pymupdf.Rect(120, 150, 480, 260), color=(0, 0, 0), width=0.6)        # its frame starts in caption 5
    page.draw_rect(pymupdf.Rect(130, 170, 470, 250), color=(0, 0, 0), fill=(0.9, 0.8, 0.8))
    page.insert_text((100, 272), "Figure 6: The second.", fontsize=8)
    found = {f["number"]: f["rect"] for f in cli.find_figures(pymupdf.open(save(doc, tmp_path)))}
    assert contains(found["6"], [120, 150, 480, 260]), found["6"]


def test_extract_writes_the_figures_where_zotero_puts_them(figure_pdf, tmp_path):
    out = tmp_path / "s.json"
    assert cli.extract_main(["--pdf", figure_pdf, "--sentences", str(out), "--out", str(tmp_path / "s.txt")]) == 0
    figures = json.loads(out.read_text(encoding="utf8"))["figures"]
    assert [(f["kind"], f["number"], f["page"]) for f in figures] == [("figure", "1", 1)]
    doc = pymupdf.open(figure_pdf)
    found, h = cli.find_figures(doc)[0]["rect"], doc[0].rect.height   # from the top-left corner; Zotero's y runs up
    assert figures[0]["rect"] == [round(found[0], 2), round(h - found[3], 2), round(found[2], 2), round(h - found[1], 2)]


@pytest.mark.parametrize("x,y", [(0, 0), (40, 35)])
def test_scaled_pdf_positions_and_existing_annotations(tmp_path, x, y):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((100, 105), BODY, fontsize=10)
    page.draw_rect(pymupdf.Rect(150, 150, 450, 230), fill=(0.8, 0.8, 0.8))
    page.insert_text((150, 250), "Figure 1: Results.", fontsize=9)
    if x:
        page.set_cropbox(pymupdf.Rect(x, y, 540, 730))
    doc.xref_set_key(page.xref, "UserUnit", "2")
    pdf = save(doc, tmp_path)
    cache = tmp_path / "sentences.json"
    cli.extract_main(["--pdf", pdf, "--sentences", str(cache)])
    data = json.loads(cache.read_text(encoding="utf8"))
    with pymupdf.open(pdf) as doc:
        page = doc[0]
        expected = list(page.search_for(BODY)[0] * ~page.transformation_matrix)
    assert data["sentences"][0]["rects"][0] == pytest.approx(expected, abs=0.01)
    figure = data["figures"][0]["rect"]
    assert figure[0] == 149 and figure[2:] == [451, 651]  # 2 pt of padding = 1 PDF unit
    cfg = dict(cli.DEFAULTS, pdf=pdf, out_dir=str(tmp_path), preview_pages=[], highlights=[{"id": 1}],
               regions=[{"figure": "Figure 1"}],
               summaries=[{"page": 1, "rect": [100, 700, 300, 800], "kind": "text", "font_size": 10, "text": "Summary"},
                          {"page": 1, "anchor": BODY, "kind": "note", "text": "Note"}])
    box = [x + 50, 400 - y, x + 150, 450 - y]
    out, missed = cli.build(cfg, obstacles={0: [box]})
    assert not missed
    highlight, image, summary, note = out
    assert highlight["position"]["rects"] == data["sentences"][0]["rects"]
    assert image["position"]["rects"] == [figure]
    assert summary["position"]["rects"] == [box] and summary["position"]["fontSize"] == 5
    assert "overlaps" in summary["layout_warning"]
    x0, y0, x1, y1 = note["position"]["rects"][0]
    assert x1 - x0 == pytest.approx(cli.NOTE_ICON) and y1 - y0 == pytest.approx(cli.NOTE_ICON)


def test_the_same_label_on_two_pages_is_found_twice(tmp_path):
    doc = pymupdf.open()
    for _ in range(2):
        page = doc.new_page()
        page.draw_rect(pymupdf.Rect(150, 100, 450, 250), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
        page.insert_text((150, 270), "Figure 3: Again.", fontsize=9)
    found = cli.find_figures(pymupdf.open(save(doc, tmp_path)))
    assert [(f["number"], f["page"]) for f in found] == [("3", 1), ("3", 2)]


def test_labels():
    for s in ("Figure 3", "Fig. 3", "fig 3", "FIG. 3", "图 3", "图3"):
        assert cli.figure_label(s) == ("figure", "3"), s
    assert cli.figure_label("Table S1") == ("table", "S1") and cli.figure_label("表 2") == ("table", "2")
    assert cli.figure_label("补充图1") == ("figure", "S1")
    assert cli.figure_label("補充材料表 2") == ("table", "S2")
    assert cli.figure_label("扩展数据图3") == ("figure", "E3")
    assert cli.figure_label("Table A.2") == ("table", "A.2") and cli.figure_label("Figure 3: x") is None
    assert cli.figure_label("Section 3") is None
    for sentence in ("Fig. 6 (middle) shows the behaviors.", "Figure 1 shows the pipeline.", "As Figure 2 shows, it works.",
                     "Figure 2.4 shows the results.", "Table 12.34 shows the results."):
        assert not cli.CAPTION_RE.match(sentence), sentence
    for label, number in (("Table A.2", "A.2"), ("Figure 2.4", "2.4"), ("Table II", "II")):
        assert cli.CAPTION_RE.match(label + ". Overview.").group(2) == cli.figure_label(label)[1] == number
    for caption in ("Figure 1: Results.", "Fig. 3. Overview", "Table 2 | Accuracy", "Table 4 Accuracy of", "图 3：结果"):
        assert cli.CAPTION_RE.match(caption), caption


def test_extract_lists_them_in_its_index(figure_pdf, tmp_path):
    out = tmp_path / "s.txt"
    assert cli.extract_main(["--pdf", figure_pdf, "--sentences", str(tmp_path / "s.json"), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf8")
    assert "\nfigures: p.1 Figure 1\n" in text
    pages = [l for l in text.splitlines() if l.startswith("pages: ")][0]
    first = int(pages.split()[-1])                  # the line the index says page 1 starts at
    assert text.splitlines()[first - 1].startswith("--- p.1")


def ruled_table(page, x, y, width):
    page.insert_text((x, y), "Table 1: The error and the recall of every method.", fontsize=10)
    for dy in (8, 22, 64):
        page.draw_line((x + 60, y + dy), (x + 60 + width, y + dy))
    for i, row in enumerate(("method      error   recall", "baseline    0.4     0.6", "proposed    0.2     0.8", "no gate     0.3     0.7")):
        page.insert_text((x + 64, y + 19 + 14 * i), row, fontsize=10)


@pytest.mark.parametrize("below", ["figure", "text"])
def test_a_table_ends_before_the_figure_or_the_footnote_below_it(tmp_path, below):
    """The rules of a drawing further down, and the short one above a footnote, are not the table's."""
    with pymupdf.open() as doc:
        page = doc.new_page()
        ruled_table(page, 60, 80, 160)
        if below == "figure":
            for i, label in enumerate(("input", "encoder", "output")):   # the box in the middle stands under the table
                page.draw_rect((40 + 90 * i, 200, 100 + 90 * i, 220))
                page.insert_text((44 + 90 * i, 214), label, fontsize=10)
            page.insert_text((60, 240), "Figure 1: The layers of the network.", fontsize=10)
        else:   # widely spaced: a block for every line
            for i in range(14):
                page.insert_text((60, 180 + 24 * i), "The gate decides at every step how much of the state of a passage is kept for the next one", fontsize=10)
            page.draw_line((60, 530), (180, 530))
            page.insert_text((60, 545), "1 The code is on the web page.", fontsize=8)
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        table = next(f for f in cli.find_figures(doc) if f["kind"] == "table")
    assert 140 < table["rect"][3] < 160


def test_a_long_caption_with_a_block_for_every_line(tmp_path):
    """Widely spaced, or centred: the table is below its last line, farther from the first one than a caption's rows are."""
    lines = ["Table 4: The error and the recall of every method on the three data", "sets, with the mean of five runs of each of them and the spread of",
             "these runs in brackets, for the models that were trained on the same", "split of the questions."]
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, line in enumerate(lines):
            page.insert_text((60, 80 + 18 * i), line, fontsize=9)
        for y in (150, 164, 206):
            page.draw_line((120, y), (320, y))
        for i, row in enumerate(("method      error   recall", "baseline    0.4     0.6", "proposed    0.2     0.8", "no gate     0.3     0.7")):
            page.insert_text((124, 161 + 14 * i), row, fontsize=10)
        page.insert_text((60, 240), "The gate decides at every step how much of the state of a passage is kept for the next.", fontsize=10)
        page.draw_line((120, 520), (200, 520))
        page.insert_text((60, 535), "1 The code is on the web page.", fontsize=8)
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        found = cli.find_figures(doc)
    assert [(f["kind"], f["number"]) for f in found] == [("table", "4")]
    assert found[0]["rect"][1] < 75 and 205 < found[0]["rect"][3] < 215


@pytest.mark.parametrize("header", ["two levels", "long cells"])
def test_a_table_keeps_the_rows_below_its_header(tmp_path, header):
    """The rule below the first of two header rows is shorter than the last one; a row of several words is no line of text."""
    names = ("Fourier neural operator", "Graph network simulator", "Shared encoder with gate", "Transformer without gate", "Mean of the last two runs")
    with pymupdf.open() as doc:
        page = doc.new_page()
        put = lambda x, y, s: page.insert_text((x, y), s, fontsize=10)
        put(60, 80, "Table 1: The error and the recall of every method.")
        rules = [(200, 100, 420)] if header == "two levels" else []
        if header == "two levels":
            put(280, 97, "Test error")
        put(60, 112, "Method"), put(220, 112, "small"), put(360, 112, "large")
        for i, name in enumerate(names):
            put(60, 128 + 14 * i, name), put(220, 128 + 14 * i, "falls a little" if header == "long cells" else "0.41"), put(360, 128 + 14 * i, "much lower than before" if header == "long cells" else "0.38")
        for x0, y, x1 in rules + [(60, 116, 470), (60, 190, 470)]:
            page.draw_line((x0, y), (x1, y))
        for i in range(3 if header == "two levels" else 12):
            put(60, 230 + 12 * i, "The gate decides at every step how much of the state of a passage is kept for the next one here")
        page.draw_line((60, 280 if header == "two levels" else 520), (160, 280 if header == "two levels" else 520))   # a footnote's
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        found = cli.find_figures(doc)
    assert [(f["kind"], f["number"]) for f in found] == [("table", "1")] and 188 < found[0]["rect"][3] < 200


@pytest.mark.parametrize(("caption", "below", "taken"), [
    ("Figure 1: The layers of the network", "The gate decides at every step how much of the state of a passage is kept", False),
    ("Figure 1: The layers of the network and the gate between them, which decides how", "Much of the state is kept for the next passage", True),
    ("Figure 1", "The layers of the network and the gate between them", True)])
def test_a_paragraph_below_a_caption_without_a_full_stop(caption, below, taken):
    block = lambda y, s: [60, y, 60 + 5 * len(s), y + 12, s + "\n"]
    cap, b = block(100, caption), block(114, below)
    assert (cli._whole_caption(cap[:4], cap, [cap, b], [], [cap])[3] == 126) == taken


def test_a_label_that_wide_spaces_cut_in_a_narrow_column():
    assert cli.re.fullmatch(cli.FIG_WORD, "Table") and cli.CAPTION_RE.match("Table 4: On")
