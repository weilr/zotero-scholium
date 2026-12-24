"""Web addresses that stand behind words of a paper ("here") and nowhere in its text: listed in the index of sentences.txt, so that
a question about the code or the data has them."""
import re

import pymupdf

from zotero_scholium import cli

CODE, DATA = "https://github.com/writer12/gate", "https://www.kaggle.com/datasets/writer/passages"


def link(page, words, uri):
    page.insert_link({"kind": pymupdf.LINK_URI, "from": page.search_for(words)[0], "uri": uri})


def paper(tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, line in enumerate(("The gate decides how much of the state of a passage is kept for the next one.", "The code is available here, and so is the data set of questions.",
                                  "The slides are on https://writer.org/slides for everyone.", "It is under a free licence. Read the first study of it as well.")):
            page.insert_text((60, 80 + 14 * i), line, fontsize=10)
        for words, uri in (("here", CODE), ("data set", DATA), ("https://writer.org/slides", "https://writer.org/slides/"), ("free licence", "https://creativecommons.org/licenses/by/4.0/"),
                           ("first study", "https://doi.org/10.1000/182"), ("code", CODE + "/")):
            link(page, words, uri)
        page = doc.new_page()
        page.insert_text((60, 60), "References", fontsize=14, fontname="hebo")
        for i in range(8):
            page.insert_text((60, 90 + 26 * i), f"[{i + 1}] A. Writer and B. Other, The gate and the state of a network,", fontsize=10)
            page.insert_text((76, 102 + 26 * i), "Journal of Generated Papers 12, 34 (2019).", fontsize=10)
        page = doc.new_page()
        page.insert_text((60, 80), "Another page behind them.", fontsize=10)
        link(page, "page", "https://elsewhere.org/page")
        doc.save(tmp_path / "p.pdf")
    return str(tmp_path / "p.pdf")


def listing(tmp_path, path):
    out = tmp_path / "out"
    cli.extract_main(["--pdf", path, "--sentences", str(out / "sentences.json"), "--out", str(out / "sentences.txt")])
    return (out / "sentences.txt").read_text(encoding="utf8")


def test_the_index_has_the_addresses_behind_words(tmp_path, capsys):
    text = listing(tmp_path, paper(tmp_path))
    line = next(x for x in text.split("\n") if x.startswith("links behind words: "))
    assert line == f"links behind words: p.1 “here,” {CODE}; p.1 “data set” {DATA}", \
        "each once; none that the text has, of a licence or a cited work, nor behind the references"
    pages = dict(re.findall(r"p\.(\d+) (\d+)", next(x for x in text.split("\n") if x.startswith("pages:"))))
    assert all(text.split("\n")[int(n) - 1].startswith(f"--- p.{p} ") for p, n in pages.items())


def test_a_paper_without_any_and_links_that_cannot_be_read(tmp_path, capsys, monkeypatch):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((60, 80), "The gate decides how much of the state is kept.")
        doc.save(tmp_path / "q.pdf")
    assert "links behind words" not in listing(tmp_path, str(tmp_path / "q.pdf"))

    def fails(page):
        raise RuntimeError("a damaged link")
    path = paper(tmp_path)
    monkeypatch.setattr(pymupdf.Page, "get_links", fails)
    text = listing(tmp_path, path)
    assert "links behind words" not in text and "The code is available here" in text
