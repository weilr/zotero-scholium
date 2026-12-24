"""How long a summary at the top of the first page may be: told in the index of sentences.txt before it is written, by the same
rules that place it."""
import re

import pymupdf
import pytest

from zotero_scholium import cli


def paper(tmp_path, title_at, logo=False, rotated=False):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, title_at), "A Paper on the Gate and the State", fontsize=18)
        for i in range(30):
            page.insert_text((60, title_at + 40 + 14 * i), "The gate decides at every step how much of the state of a passage is kept for the next one, as", fontsize=10)
        if logo:
            page.draw_rect((60, 20, 540, title_at - 16), fill=(0.2, 0.4, 0.6))
        if rotated:
            page.set_rotation(90)
        doc.new_page().insert_text((60, 80), "The second page has a sentence of its own.")
        doc.save(tmp_path / "p.pdf")
    return str(tmp_path / "p.pdf")


def listing(tmp_path, path):
    out = tmp_path / "out"
    cli.extract_main(["--pdf", path, "--sentences", str(out / "sentences.json"), "--out", str(out / "sentences.txt")])
    return (out / "sentences.txt").read_text(encoding="utf8")


def room(text):
    m = re.search(r"^top of p\.1: room for a summary of about (\d+) Chinese characters at 9 pt, (\d+) at 8 pt", text, re.M)
    return (int(m[1]), int(m[2])) if m else None


def placed(tmp_path, path, n, size=9):
    out, missed = cli.build(dict(cli.DEFAULTS, pdf=path, item_key="I", attachment_key="A", out_dir=str(tmp_path), preview_pages=[],
                                 summaries=[{"page": 1, "place": "top", "text": "字" * n, "font_size": size}]))
    assert missed == []
    return out[0]["type"], out[0]["position"].get("fontSize")


@pytest.mark.parametrize("title_at", [90, 130, 190])
def test_a_summary_of_that_length_fits(tmp_path, capsys, title_at):
    path = paper(tmp_path, title_at)
    at9, at8 = room(listing(tmp_path, path))
    assert 0 < at9 < at8 and placed(tmp_path, path, at9) == ("text", 9)
    assert at8 == 590 or placed(tmp_path, path, at8 + 40)[0] == "note", "a longer one becomes a sticky note; no more than 600 are looked at"


def test_more_room_above_a_lower_title(tmp_path, capsys):
    high, low = (room(listing(tmp_path, paper(tmp_path, y))) for y in (90, 190))
    assert low[0] > 2 * high[0]


def test_no_room_beside_a_banner_and_none_told_of_a_rotated_page(tmp_path, capsys):
    text = listing(tmp_path, paper(tmp_path, 90, logo=True))
    assert "top of p.1: no room for a summary on the page: it becomes a sticky note\n" in text
    assert "top of p.1" not in listing(tmp_path, paper(tmp_path, 130, rotated=True))


def test_the_text_is_written_without_the_hint(tmp_path, capsys, monkeypatch):
    def fails(doc):
        raise ValueError("a page that cannot be laid out")
    monkeypatch.setattr(cli, "top_room", fails)
    text = listing(tmp_path, paper(tmp_path, 130))
    assert "top of p.1" not in text and "The gate decides at every step" in text


def test_the_line_numbers_of_the_index_count_it(tmp_path, capsys):
    lines = listing(tmp_path, paper(tmp_path, 130)).split("\n")
    pages = dict(re.findall(r"p\.(\d+) (\d+)", next(x for x in lines if x.startswith("pages:"))))
    assert all(lines[int(n) - 1].startswith(f"--- p.{p} ") for p, n in pages.items())
