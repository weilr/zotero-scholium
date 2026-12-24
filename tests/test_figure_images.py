"""`scholium figures`: the figures and tables extract found, written as images to look at."""
import json

import pymupdf
import pytest

from zotero_scholium import cli


def chart(page, x, y, colour):
    page.draw_rect(pymupdf.Rect(x, y, x + 200, y + 120), color=(0, 0, 0))
    page.draw_line((x + 5, y + 110), (x + 195, y + 10), color=colour, width=3)


@pytest.fixture
def paper(tmp_path):
    pdf = tmp_path / "paper.pdf"
    with pymupdf.open() as doc:
        for n, colour in ((1, (1, 0, 0)), (2, (0, 0, 1))):
            page = doc.new_page()
            page.insert_text((72, 80), f"Page {n} says that the error falls with more data in every run we made.")
            chart(page, 100, 200, colour)
            page.insert_text((100, 340), f"Figure {n}: The error over the data.")
        page = doc.new_page()   # an appendix's Figure 1 again
        page.insert_text((72, 80), "The appendix repeats the first figure for another seed of the same run.")
        chart(page, 100, 200, (0, 1, 0))
        page.insert_text((100, 340), "Figure 1: Another seed.")
        doc.save(pdf)
    cli.main(["extract", "--pdf", str(pdf), "--sentences", str(tmp_path / "s.json"), "--out", str(tmp_path / "s.txt")])
    return tmp_path, pdf


def figures(paper, capsys, *more):
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        cli.main(["figures", "--pdf", str(paper[1]), "--sentences", str(paper[0] / "s.json"), "--out", str(paper[0] / "figures"), *more])
    out = capsys.readouterr().out
    return e.value.code, json.loads(out)["figures"] if out else None


def colours(path):
    pix = pymupdf.Pixmap(str(path))
    return {pix.pixel(x, y)[:3] for x in range(0, pix.width, 7) for y in range(0, pix.height, 7)}, (pix.width, pix.height)


def test_every_figure_is_an_image_of_its_own(paper, capsys):
    code, done = figures(paper, capsys)
    assert not code and [(d["label"], d["page"], d["file"].replace("\\", "/").split("/")[-1]) for d in done] == [
        ("Figure 1", 1, "figure-1.png"), ("Figure 2", 2, "figure-2.png"), ("Figure 1", 3, "figure-1-p3.png")]
    for name, colour in (("figure-1.png", (255, 0, 0)), ("figure-2.png", (0, 0, 255)), ("figure-1-p3.png", (0, 255, 0))):
        seen, size = colours(paper[0] / "figures" / name)
        assert colour in seen and max(size) >= 700, "the drawing of that page, large enough to read"
    assert not list((paper[0] / "figures").glob("*.tmp"))


def test_only_the_named_ones(paper, capsys):
    code, done = figures(paper, capsys, "--only", "figure  2")
    assert not code and [d["label"] for d in done] == ["Figure 2"]
    assert sorted(p.name for p in (paper[0] / "figures").iterdir()) == ["figure-2.png", "pdf.sha256"]


def test_an_image_is_written_once_for_a_pdf(paper, capsys):
    figures(paper, capsys)
    image = paper[0] / "figures" / "figure-1.png"
    image.write_bytes(b"kept")
    figures(paper, capsys)
    assert image.read_bytes() == b"kept", "there already"
    (paper[0] / "figures" / "pdf.sha256").write_text("another", encoding="utf8")
    (paper[0] / "figures" / "mine.png").write_bytes(b"not the tool's")
    figures(paper, capsys)
    assert image.read_bytes() != b"kept" and (paper[0] / "figures" / "mine.png").read_bytes() == b"not the tool's"


def test_images_of_other_places_are_drawn_again(paper, capsys):
    data = json.loads((paper[0] / "s.json").read_text(encoding="utf8"))
    earlier = dict(data, figures=[f for f in data["figures"] if f["page"] != 1])   # an extract that missed the first figure
    (paper[0] / "s.json").write_text(json.dumps(earlier), encoding="utf8")
    figures(paper, capsys)
    image = paper[0] / "figures" / "figure-1.png"
    assert (0, 255, 0) in colours(image)[0], "the appendix's, the only Figure 1 there was"
    (paper[0] / "s.json").write_text(json.dumps(data), encoding="utf8")
    figures(paper, capsys)
    assert (255, 0, 0) in colours(image)[0] and (0, 255, 0) not in colours(image)[0]


def test_a_run_whose_folder_another_took_over_stops(paper, capsys, monkeypatch):
    real, seen = cli.os.replace, []

    def replaced(a, b):   # after the first image another run's mark is there
        real(a, b)
        if str(b).endswith(".png") and not seen:
            seen.append(b)
            (paper[0] / "figures" / "pdf.sha256").write_text("another", encoding="utf8")
    monkeypatch.setattr(cli.os, "replace", replaced)
    code, _ = figures(paper, capsys)
    assert "changed meanwhile" in str(code)
    assert sorted(f.name for f in (paper[0] / "figures").glob("*")) == ["figure-1.png", "pdf.sha256"]


def test_the_sentences_of_another_pdf(paper, capsys):
    data = json.loads((paper[0] / "s.json").read_text(encoding="utf8"))
    (paper[0] / "s.json").write_text(json.dumps(dict(data, pdf_sha256="0")), encoding="utf8")
    code, done = figures(paper, capsys)
    assert "run extract again" in str(code) and done is None


def test_the_files_of_labels():
    names = lambda figs: [f["file"] for f in cli.figure_files(figs)]
    at = {"rect": [0, 0, 1, 1]}
    assert names([{"kind": "table", "number": "II", "page": 1, **at}, {"kind": "figure", "number": "A.3", "page": 9, **at},
                  {"kind": "figure", "number": "A.3", "page": 9, **at}, {"kind": "figure", "number": "4", "page": 2}]) == ["table-ii.png", "figure-a.3.png", "figure-a.3-p9.png"]
    assert names(None) == []


def test_the_labels_round_a_figure_are_part_of_its_image():
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i in range(6):   # the main text beside and above it, in long lines
            page.insert_text((60, 60 + 14 * i), "The error falls with more data in every one of the runs that we made for it.", fontsize=9)
            page.insert_text((345, 215 + 14 * i), "Another column's paragraph runs on next to the figure here.", fontsize=9)
        chart(page, 100, 200, (1, 0, 0))
        page.insert_text((84, 210), "0.5", fontsize=8)
        page.insert_text((84, 318), "0.0", fontsize=8)
        page.insert_text((70, 290), "validation error", fontsize=8, rotate=90)
        page.insert_text((292, 332), "10k", fontsize=8)
        page.insert_text((170, 196), "Seed 1", fontsize=8)
        clip = pymupdf.Rect(98, 198, 302, 345)
        out = cli.with_labels(page, clip)
        assert out.x0 <= 63 and out.y0 <= 190, "the axis's title beyond its numbers, and the title above"
        assert 304 < out.x1 < 345 and out.y0 > 140, "the last number, not the other column nor the paragraph above"
        assert cli.with_labels(page, pymupdf.Rect(100, 600, 200, 700)) == pymupdf.Rect(97, 597, 203, 703)


def test_an_image_has_no_heading_and_no_text_beside_the_figure(tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.draw_rect((320, 100, 480, 200))
        page.insert_text((330, 215), "epochs", fontsize=9)
        page.insert_text((320, 230), "Figure 1: The error of every", fontsize=9)
        page.insert_text((320, 248), "method on the three data sets.", fontsize=9)
        page.insert_text((320, 270), "3 Method", fontsize=13)
        page.insert_text((150, 110), "\n".join(["The gate decides at every step how", "much of the state of a passage is", "kept for the next one, and it is", "trained with the whole network on"]), fontsize=10)
        doc.save(tmp_path / "p.pdf")
    with pymupdf.open(tmp_path / "p.pdf") as doc:
        clip = pymupdf.Rect(318, 98, 482, 251)
        out = cli.with_labels(doc[0], clip)
        assert out == clip + (-3, -3, 3, 3), "neither the heading below the caption nor the narrow lines beside the drawing"
