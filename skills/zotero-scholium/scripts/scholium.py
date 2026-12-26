# -*- coding: utf-8 -*-
# /// script
# requires-python = ">=3.9"
# dependencies = ["pymupdf"]
# ///
"""
zotero-scholium: write reading results, produced by a person or by a language model, back into
Zotero as native annotations.

For one PDF attachment the tool creates (the PDF file itself is never modified):
  * highlight annotations on selected sentences, each carrying a comment (for example a translation),
    in configurable colours; the default scheme distinguishes "core" from "other"
  * text annotations placed in the page margins beside the paragraphs they refer to
    (short summaries; wrapped automatically and editable in Zotero)
  * optionally a child note (HTML) under the parent item

Backends (--backend auto takes the plugin from 0.1.9, else the local API on Zotero 10, else an older plugin):
  plugin  the bundled Scholium plugin (Zotero 7 and later): a run's annotations in one transaction
  api     official local API of Zotero 10 and later (no plugin; one confirmation dialog on first use)
  js      a "Run JavaScript" file for manual execution in Zotero (last resort)

Requires: PyMuPDF (pip install pymupdf); `uv run scholium.py …` brings Python and PyMuPDF itself
Usage:   scholium --config config.json [--apply] [--list] [--backend auto|api|plugin|js]
          scholium status ITEM_KEY | --query WORDS [--group ID]
          scholium extract --pdf paper.pdf [--sentences sentences.json] [--out sentences.txt]
          scholium figures --config paper.json --sentences sentences.json --out DIR [--only "Figure 2"]
          scholium samples [KEY ...] [--query WORDS] [--group ID]
          scholium profile [--from-library | --path]
"""
import argparse
import bisect
import copy
import difflib, glob, hashlib, itertools, json, os, sys, re, time, datetime, collections, unicodedata
import html as htmllib
import urllib.request, urllib.error, urllib.parse
from decimal import Decimal
try:
    import pymupdf
except ImportError:   # PyMuPDF before 1.24 is imported as fitz
    try:
        import fitz as pymupdf
    except ImportError:
        pymupdf = None

PYMUPDF_MISSING = "PyMuPDF is not installed; run the script with uv run, or run: pip install -U pymupdf"
# extract's error and exit code for a PDF without a text layer (scanned_pages)
NO_TEXT_LAYER = "the PDF has no text layer (a scanned document); run OCR first (e.g. ocrmypdf, or Acrobat's Recognize Text), then annotate again"
NO_TEXT_EXIT = 3
UNREADABLE = {"password": "the PDF cannot be opened: it needs a password; save a copy without it and replace the attachment",
              "damaged": "the PDF cannot be opened: the file is damaged or no PDF (a web page saved instead of it); download it again"}
UNREADABLE_EXIT = 4

__version__ = "0.2.4"

TAG = "zotero-scholium"     # tag applied to every annotation and note created by this tool
LEGACY_TAGS = {"zotero-marginalia", "zotero-paper-annotate"}   # tags written by earlier versions; still recognised as belonging to this tool
OWN_TAGS = {TAG} | LEGACY_TAGS
APP_NAME = "zotero-scholium"
ZOTERO_PORT = 23119   # Zotero's local server; SCHOLIUM_ZOTERO_PORT names another (the plugin passes its own Zotero's)


def zotero_base(env=None):
    """Zotero's local server: http://127.0.0.1:<SCHOLIUM_ZOTERO_PORT> when that is set, else port ZOTERO_PORT. A value
    that is not a port number (1-65535) stops the script. A request's Host header is taken from it."""
    value = str((os.environ if env is None else env).get("SCHOLIUM_ZOTERO_PORT", "")).strip()
    if not value:
        return f"http://127.0.0.1:{ZOTERO_PORT}"
    if not (re.fullmatch(r"[0-9]{1,5}", value) and 1 <= int(value) <= 65535):
        sys.exit(f'SCHOLIUM_ZOTERO_PORT is "{value}", not a port number from 1 to 65535; set it to Zotero\'s port or unset it')
    return f"http://127.0.0.1:{int(value)}"


BASE = zotero_base()
USER_LIBRARY = "/api/users/0"   # the local API's My Library; a group library is /api/groups/<group id>
NOT_IN_MY_LIBRARY = ("the item was not found in My Library: check the key with status --query; for an item in a group "
                     "library, give its group (status and samples --group ID, group_id in the configuration)")
LOCAL_API_OFF = ("Zotero's local API is turned off: turn on Settings → Advanced → Allow other applications on this computer "
                 "to communicate with Zotero")


def library_path(group_id=None):
    """The local API's path of a library: a group's by its id, else My Library."""
    return f"/api/groups/{int(group_id)}" if group_id else USER_LIBRARY


def not_found(lib=USER_LIBRARY):
    """The error of an item the local API does not have in this library."""
    if lib == USER_LIBRARY:
        return NOT_IN_MY_LIBRARY
    group = lib.rsplit("/", 1)[-1]
    return f"the item was not found in group {group}: check the key with status --query --group {group}, and the group's id"


DEFAULTS = {
    "levels": {},               # named colour levels, e.g. {"claim": "#ff6666", "method": "#ffd400"}; referenced by "level" in highlights
    "core_color": "#ff6666",    # legacy two-level scheme: highlights carrying "core": true/false
    "other_color": "#ffd400",
    "text_color": "#1a73e8",
    "font_size": 8,
    "margin_side": "auto",      # margin used for summaries: "auto" (paragraph's side / wider margin), "left", "right"
    "summary_kind": "text",     # "text": visible margin text; "note": sticky notes (only when the user has that habit)
    "preview_pages": [],        # pages rendered as preview PNGs
    "note_title": None,
    "note_title_prefix": None,
    "note_html": None,
    "note_replace": False,      # True: after the new note is written, the tool's earlier notes under the item (restricted to
                                # titles starting with note_title_prefix when one is given) go to the trash; untagged notes stay.
                                # By default existing notes are preserved and a new note receives a versioned title.
    "cleanup": False,           # True: a complete redo; the tool's earlier annotations on the attachment are deleted once the new
                                # ones are written. False: keep every existing annotation (the tool's own included); only add
    "cleanup_external": False,  # plugin backend only: additionally delete annotations Zotero imported from the PDF file
    "band_min_font_size": 8,    # a top or bottom band without room at its font size is set smaller, down to this size;
                                # without room even then it becomes a sticky note
    "core_range": None,         # [low, high]: expected number of highlights in core_color; outside it an advisory style warning
    "comments": True,           # False: highlights without comments are meant so (no `no_translation` warning)
    "banned_phrases": [],       # strings that must not occur in comments, margin texts or the note (reported as style warnings)
    "sentences": None,          # sentences.json written by `extract --sentences` (default: <out_dir>/sentences.json)
}

# ---------------------------------------------------------------------------
# Text matching and layout (the PDF is only read)
# ---------------------------------------------------------------------------
LIG = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "’": "'", "‘": "'", "“": '"', "”": '"'}
LIGATURES = str.maketrans({c: s for c, s in LIG.items() if s.isalpha()})
HYPHENS = str.maketrans({"\u2010": "-", "\u2011": "-", "\u00ad": None})   # its other forms; a soft one shows only where a line breaks
TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")     # the reader accepts <b> <i> <sub> <sup> in comments
MATH_RE = re.compile(r"\$\$[^$]*\$\$|\$[^$\n]+\$|\\\([^()]*\\\)|\\[a-zA-Z]+")
# text annotations on the page show tags literally: <sub>/<sup> become Unicode scripts where every character has one
SUB_CHARS = dict(zip("0123456789+-−=()aehijklmnoprstuvxβγρφχ", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓᵦᵧᵨᵩᵪ"))
SUP_CHARS = dict(zip("0123456789+-−=()abcdefghijklmnoprstuvwxyzβγδθφχ", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻᵝᵞᵟᶿᵠᵡ"))
SCRIPT_RE = re.compile(r"<(sub|sup)\b[^<>]*>(.*?)</\1\s*>", re.S | re.I)
FORMAT_TAG_RE = re.compile(r"</?(?:b|i|u|em|strong|span|br)\b[^<>]*>", re.I)   # not "p<q and q>r"
SCRIPT_TAG_RE = re.compile(r"</?su[bp]\b[^<>]*>", re.I)
SCRIPTS_RE = re.compile(r"</su[bp]>\s*<su[bp]>", re.I)                       # one script after another: <sub>i=1</sub><sup>N</sup>
SCRIPT_PAIR_RE = re.compile(r"(?<![A-Za-z])([A-Za-z]{1,3})<su[bp]>([A-Za-z0-9]+)</su[bp]>", re.I)   # a letter and its script


def page_text(s):
    """Margin text as the page shows it: <sub>/<sup> in Unicode (d<sub>k</sub> -> dₖ, x<sup>2</sup> -> x²), or
    with _ and ^ when a character has no script form (π<sub>ref</sub> -> π_ref); primes and stars stay as they are;
    other formatting tags are dropped. A <sub> or <sup> without its closing tag stays, and check_style reports it."""
    def script(m):
        kind = m.group(1).lower()
        table, mark = (SUB_CHARS, "_") if kind == "sub" else (SUP_CHARS, "^")
        inner = FORMAT_TAG_RE.sub("", m.group(2))
        if inner and all(c in table for c in inner):
            return "".join(table[c] for c in inner)
        if kind == "sup" and inner and all(c in "*∗′'" for c in inner):
            return inner
        return mark + inner if len(inner) <= 1 or inner.isalnum() else f"{mark}({inner})"
    return FORMAT_TAG_RE.sub("", SCRIPT_RE.sub(script, s))


SPAN_SEP = re.compile(r"\s*(?:…|\.\.\.)\s*")  # separates the start and end anchors of a highlight span


CONTROL_RE = re.compile(r"[\x00-\x08\x0e-\x1f\x7f-\x9f]")   # large brackets of a formula, from fonts that do not say what they are


def norm_str(s):
    """Normalise for matching: lower-case, expand ligatures, drop whitespace and hyphen/dash characters."""
    out = []
    for c in s.lower():
        for cc in LIG.get(c, c):
            if cc.isspace() or cc in "-–—\u00ad\u2010\u2011" or cc < " ":
                continue
            out.append(cc)
    return "".join(out)


# The axessibility package can give a formula's LaTeX source as ActualText instead of its printed signs.
ACTUAL_TEXT_RE = re.compile(rb"/ActualText\s*(<[\da-fA-F\s]*>|\()")
PDF_PARENS = re.compile(rb"\\.|[()]", re.S)


def _legacy_actual_text():
    return getattr(pymupdf, "mupdf_version_tuple", ())[:2] == (1, 26)


def _printed_clusters(page):
    """MuPDF 1.26 can abort on a vocalized Arabic glyph. Newer builds can drop letters at the page edge.
    Use the printed glyphs only when the font maps them to Unicode."""
    if not hasattr(page, "_scholium_clusters"):
        flags = (pymupdf.TEXTFLAGS_TEXT | pymupdf.TEXT_IGNORE_ACTUALTEXT) & ~pymupdf.TEXT_USE_CID_FOR_UNKNOWN_UNICODE
        shown = page.get_text("text", flags=flags)
        letters = re.compile(r"[\u0620-\u064a\u066e-\u06d3]")
        page._scholium_clusters = "\ufffd" not in shown and (
            _legacy_actual_text() or len(letters.findall(shown)) > len(letters.findall(page.get_text("text"))))
    return page._scholium_clusters


def _prefer_print(page, text):
    """Keep ordinary accessibility text, including descriptions and paths."""
    if re.fullmatch(r"[\u0620-\u064a\u066e-\u06d3][\u064b-\u065f\u0670]+", text):
        return _printed_clusters(page)
    return re.search(r"\\[A-Za-z]|\w(?:\^\s*[\w{]|_\{)", text) and not re.search(r"\b[A-Za-z]:\\", text) and not _is_prose(text)


def _hide_replacement(match, page):
    # A manual can print "/ActualText (x^2)" as ordinary text outside a PDF dictionary.
    if match.string.rfind(b"<<", 0, match.start()) <= match.string.rfind(b">>", 0, match.start()):
        return match[0]
    if match[1].startswith(b"<"):
        raw = b"".join(match[1][1:-1].split())
        raw = bytes.fromhex((raw + b"0" * (len(raw) % 2)).decode())
    else:
        # Literal strings may contain balanced parentheses, e.g. f(g(t)) before the first command.
        depth = 1
        for token in PDF_PARENS.finditer(match.string, match.end()):
            if token[0] == b"(":
                depth += 1
            elif token[0] == b")":
                depth -= 1
            if not depth:
                break
        else:
            return match[0]
        raw = match.string[match.end():token.start()]
        raw = re.sub(rb"\\([0-7]{1,3}|.)", lambda m: bytes([int(m[1], 8) % 256]) if m[1][:1] in b"01234567" else m[1], raw)
    text = raw.decode("utf-16" if raw.startswith((b"\xfe\xff", b"\xff\xfe")) else "latin1", "replace")
    return match[0].replace(b"/ActualText", b"/HiddenText", 1) if _prefer_print(page, text) else match[0]


def _named_code(page, xref, data):
    """Named properties usually describe a layer or a symbol and can be read as they are."""
    if b"BDC" not in data:
        return False
    for name in set(re.findall(rb"/([^/\s<>()\[\]%]+)\s+BDC\b", data)):
        kind, text = page.parent.xref_get_key(xref, "Resources/Properties/" + name.decode("latin1") + "/ActualText")
        if kind == "string" and _prefer_print(page, text):
            return True
    return False


def _masked_text(data, page):
    return ACTUAL_TEXT_RE.sub(lambda m: _hide_replacement(m, page), data) if b"/ActualText" in data else data


def _form_has_code(page, xref):
    data = page.parent.xref_stream(xref) or b""
    return _masked_text(data, page) != data or _named_code(page, xref, data)


def _visible_text(page, option, flags):
    """Use native extraction on a page with formula substitutions alone. MuPDF 1.26 can append the code even
    with IGNORE_ACTUALTEXT. On those versions and on mixed pages, mask the code in a temporary copy only."""
    doc, props = page.parent, "Resources/Properties"
    # Inspect just this page. A single formula can be on a page a document sample never sees.
    data = page.read_contents()
    forms = page.get_xobjects() if b"Do" in data else []
    masked = _masked_text(data, page)
    if masked == data and not _named_code(page, page.xref, data) and not any(_form_has_code(page, x) for x, *_ in forms):
        return page.get_text(option, flags=flags)
    if not forms and b"/ActualText" not in masked and doc.xref_get_key(page.xref, props)[0] == "null" and not _legacy_actual_text():
        if not hasattr(doc, "_scholium_native"):
            shown = page.get_text("text", flags=pymupdf.TEXTFLAGS_TEXT | pymupdf.TEXT_IGNORE_ACTUALTEXT)
            doc._scholium_native = shown.count("\\") < page.get_text("text").count("\\")
        if doc._scholium_native:
            return page.get_text(option, flags=flags | pymupdf.TEXT_IGNORE_ACTUALTEXT)
    # A single-page import drops layer visibility and can change the source document's form fields.
    whole = doc.is_form_pdf or doc.xref_get_key(doc.pdf_catalog(), "OCProperties")[0] != "null"
    with (pymupdf.open(stream=doc.tobytes(), filetype="pdf") if whole else pymupdf.open()) as copy:
        if not whole:
            copy.insert_pdf(doc, from_page=page.number, to_page=page.number, links=False, annots=False)
        p = copy[page.number if whole else 0]
        forms = [x[0] for x in p.get_xobjects()]
        for xref in p.get_contents() + forms:
            data = copy.xref_stream(xref) or b""
            masked = _masked_text(data, page)
            if masked != data:
                copy.update_stream(xref, masked)
        # A named property can point to an indirect dictionary. Inspect dictionaries without decoding image streams.
        if any(copy.xref_get_key(xref, props)[0] != "null" for xref in [p.xref] + forms):
            for xref in range(1, copy.xref_length()):
                data = copy.xref_object(xref, compressed=True)
                if "/ActualText" in data:
                    masked = _masked_text(data.encode(), page).decode()
                    if masked != data:
                        copy.update_object(xref, masked)
        return p.get_text(option, flags=flags)


def read_page(page, option, images=True):
    """page.get_text(option), of the signs that the page shows."""
    flags = getattr(pymupdf, "TEXTFLAGS_" + option.upper(), None)
    if flags is None:
        return page.get_text(option)
    if option in ("dict", "rawdict") and not images:
        flags &= ~pymupdf.TEXT_PRESERVE_IMAGES
    if getattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT", 0) and getattr(getattr(page, "parent", None), "is_pdf", False):
        return _visible_text(page, option, flags)
    return page.get_text(option, flags=flags)


def text_lines(page):
    """The page's text blocks and lines as PyMuPDF's "dict" gives them, without the pixel data of its images
    (decoding every image took seconds on a page of figures; only the lines are read)."""
    return read_page(page, "dict", images=False).get("blocks", [])


def image_info(page):
    """The image boxes without interpreting text substitutions on affected versions."""
    if _legacy_actual_text() and hasattr(pymupdf, "TEXT_IGNORE_ACTUALTEXT"):
        return page.get_textpage(flags=pymupdf.TEXT_PRESERVE_IMAGES | pymupdf.TEXT_IGNORE_ACTUALTEXT).extractIMGINFO()
    return page.get_image_info()


# Chinese and Japanese are written without spaces: characters, and the punctuation set with them
HAN = "\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff"
HAN_RE = re.compile(f"[{HAN}]")
WIDE_RE = re.compile(f"[{HAN}\u3000-\u303f\uff01-\uff65“”‘’…—·]")
WIDE_PIECE_RE = re.compile(f"[{HAN}\u3000-\u303f\uff01-\uff65“”‘’…—·]|[^{HAN}\u3000-\u303f\uff01-\uff65“”‘’…—·]+")


def page_words(page, words):
    """The page's words (PyMuPDF's: runs without spaces), those of Chinese or Japanese in their characters, since there a
    run is a whole line: x0, y0, x1, y1, text, block, line, number in the line, and for each piece of a run but its first
    a ninth value, True: nothing stands between it and the piece before it (spell)."""
    if not any(len(w[4]) > 1 and HAN_RE.search(w[4]) for w in words):
        return words
    chars = {}
    for block in read_page(page, "rawdict", images=False).get("blocks", []):
        for n, line in enumerate(block.get("lines", [])):
            chars[(block.get("number"), n)] = [(c["c"], c["bbox"]) for s in line.get("spans", []) for c in s.get("chars", [])]
    out, at, number = [], collections.Counter(), collections.Counter()
    for w in words:
        key = (w[5], w[6])
        pieces = WIDE_PIECE_RE.findall(w[4]) if HAN_RE.search(w[4]) else [w[4]]
        line, first = chars.get(key) or [], at[key]
        while first < len(line) and line[first][0] != w[4][:1]:   # the spaces between two runs
            first += 1
        known = "".join(c for c, _ in line[first:first + len(w[4])]) == w[4]
        if known:
            at[key] = first + len(w[4])
        # without the characters' own boxes: by their number, a wide one twice a narrow one
        size = lambda s: sum(2 if WIDE_RE.match(c) else 1 for c in s)
        done, whole = 0, size(w[4]) or 1
        for i, piece in enumerate(pieces):
            if len(pieces) == 1:
                x0, x1 = w[0], w[2]
            elif known:
                boxes = [b for _, b in line[first + done:first + done + len(piece)]]
                x0, x1 = min(b[0] for b in boxes), max(b[2] for b in boxes)
                # Tight typesetting puts the next character in the blank right half of a full-width stop.
                if piece in "。．！？" and i + 1 < len(pieces):
                    following = line[first + done + 1][1][0]
                    if (x0 + x1) / 2 <= following < x1:
                        x1 = following
            else:
                x0 = w[0] + (w[2] - w[0]) * size(w[4][:done]) / whole
                x1 = w[0] + (w[2] - w[0]) * size(w[4][:done + len(piece)]) / whole
            done += len(piece)
            out.append((x0, w[1], x1, w[3], piece, w[5], w[6], number[key], *((True,) if i else ())))
            number[key] += 1
    return out


def joined(a, b, same_line=False):
    """Two pieces of text one after the other, over a line break or with a space between them on one line: with a space, but
    for none between two Chinese or Japanese characters, nor at a line break beside one."""
    if not a or not b:
        return a + b
    wide = [bool(WIDE_RE.match(c)) for c in (a[-1], b[0])]
    han = HAN_RE.match(a[-1]) or HAN_RE.match(b[0]) or re.match("[\u3000-\u303f\uff01-\uff65]", a[-1])
    return a + ("" if han and (all(wide) or (any(wide) and not same_line)) else " ") + b


# after a hyphen that stays: short- and long-term, pre- to post-test (but rendimien- to, end- to-end)
SUSPENDED_RE = re.compile(r"(?:and|or|und|oder|bis|et|ou|y|o|e)(?![\w-])|(?:to|nor)(?=\s+(?:\w+\s+)?\w+-)")
# after a hyphen that stays: data-driven, peut-être, text-to-image
HYPHEN_TAIL_RE = re.compile(r"(?:based|driven|agnostic|dimensional|level|scale|être)\b|(?:to|of|the|in|and|by|on|up|off|out|à)-\w")
COMPOUND_RE = re.compile(r"(?<![\w-])\w+(?:-\w+)+")
CAMEL_RE = re.compile(r"\b[A-Z]?[a-z]+[A-Z]\w*")


def compounds(texts):
    """The words written with a hyphen inside a line, and those with a capital letter inside (UniField)."""
    return {w.lower() for text in texts for w in COMPOUND_RE.findall(text) + CAMEL_RE.findall(text)}


ADDRESS_RE = re.compile(r"(?:https?:|www\.|\bdoi\.org/|\b10\.\d{4,}/)\S*$", re.I)   # a web address that a text ends with
AFTER_ADDRESS = frozenset("and or for with in on at to of the by as from a an under where last accessed retrieved visited see using while but which is are was were".split())


def address_goes_on(a, b):
    """Whether a web address at the end of a line goes on in the next one: behind a / and the like, before one, or at a full stop
    with more of a path behind it. None is broken at another place by a sign that tells it."""
    if not b or not ADDRESS_RE.search(a[-200:]):
        return False
    word = b.split()[0]
    if word[0] in "/?=&#%_~" or (a[-1] == ":" and word.startswith("//")):
        return True
    if not re.match(r"[\w%~]", word) or word.lower().strip(".,;:)]") in AFTER_ADDRESS:
        return False
    if a[-1] in "/_=&?%#~-":
        return True
    return a[-1] == "." and bool(re.match(r"(?:com|org|net|edu|gov|io|ai|html?|pdf|git|py)\b|[a-z\d][\w.-]*/", word))


def over_line(a, b, kept=(), ahead=None):
    """Two pieces of a text, the second one the next line's or page's: a word broken at the end of the first is one word again.
    A hyphen of its own stays: before a capital letter or a digit and after one (GMP-Net, 12-layer), after a single letter
    (k-nearest), in a word of `kept` (compounds), in learning-based and end-to-end. ahead: more of the second text, where
    `b` is its first word."""
    if a.endswith("\u00ad"):
        return a[:-1] + b
    if address_goes_on(a, b):
        return a + b
    end = re.search(r"(?<![\w-])\w+(?:-\w+)*(?=-$)", a[-80:])
    first, second = end or re.search(r"\w+(?=-$)", a[-80:]), re.match(r"\w+(?:-\w+)*", b)
    if not first or not second:
        return joined(a, b)
    if f"{first[0]}-{second[0]}".lower() in kept:
        return a + b
    if not b[0].islower() and f"{first[0]}{second[0]}".lower() in kept:
        return a[:-1] + b
    if SUSPENDED_RE.match(ahead or b):
        return joined(a, b)
    if (not b[0].islower() or not first[0][-1].islower() or re.search(r"(?:^|-)\w$", first[0]) or HYPHEN_TAIL_RE.match(b)
            or re.search(r"-(?:to|of|the|in|and|by|on|a|up|off|out)$", first[0])):
        return a + b
    return a[:-1] + b


def dehyphenated(text, kept=()):
    return re.sub(r"(?<![\w-])([\w-]*[A-Za-z]-)\s+([a-z][\w-]*)(?=(.{0,40}))", lambda m: over_line(m[1], m[2], kept, m[2] + m[3]), text)


def spell(ws, kept=()):
    """The text of words of a page (page_words), its ligatures as letters."""
    out, last = "", None
    for i, w in enumerate(ws):
        line, word = (w[5], w[6]), CONTROL_RE.sub("", w[4]).rstrip("\u00ad").translate(HYPHENS) + "\u00ad" * w[4].endswith("\u00ad")
        if len(w) > 8 and out:
            out += word
        elif last == line:
            out = joined(out, word, True)
        else:
            out = over_line(out, word, kept, " ".join([word] + [x[4] for x in ws[i + 1:i + 3]]))
        last = line
    return out.translate(LIGATURES).rstrip("\u00ad")


PAST, FEW = 6.0, 5   # a line this far over the column's edge is in the way of a note beside it, unless more lines are
REACH = 18.0   # how far into a margin a line of the column has to reach to be in the way there (points)


class PageIndex:
    """Word-level index of one page together with an approximate model of its column geometry."""

    def __init__(self, page, doc_bounds=None):
        self.page = page
        self._blocks = None
        self._label = None
        self.W, self.H = page.rect.width, page.rect.height
        runs = read_page(page, "words")  # x0, y0, x1, y1, word, block, line, wordno
        if sum(w[4].isdigit() for w in runs) >= 5:   # without the numbers a manuscript has beside its lines
            lines = {}
            for w in runs:
                text, box = lines.get((w[5], w[6]), ("", w[:4]))
                lines[(w[5], w[6])] = (text + " " + w[4] if text else w[4], (min(box[0], w[0]), min(box[1], w[1]), max(box[2], w[2]), max(box[3], w[3])))
            keys = list(lines)
            beside = {keys[i] for i in line_numbers(list(lines.values()))}
            runs = [w for w in runs if (w[5], w[6]) not in beside]
        self.words = page_words(page, runs)
        text, wmap, starts = [], [], {}
        for i, w in enumerate(self.words):
            n = norm_str(w[4]); starts[tuple(w[5:8])] = len(wmap); text.append(n); wmap.extend([i] * len(n))
        self.text, self.wmap, self.starts = "".join(text), wmap, starts
        body = [w for w in runs if len(w[4]) > 1 and w[1] > 40 and w[3] < self.H - 30]  # header and footer excluded
        xs0 = sorted(w[0] for w in body) or [50.0]
        xs1 = sorted(w[2] for w in body) or [self.W - 50.0]
        self.body_x0 = xs0[len(xs0) // 50]            # robust minimum (2nd percentile)
        self.body_x1 = xs1[-max(1, len(xs1) // 50)]   # robust maximum (98th percentile)
        if doc_bounds:
            # a page with few full-width lines (indented abstract, figure beside the text) underestimates its own
            # column width; the document-level extents keep margin boxes out of the text column
            self.body_x0 = min(self.body_x0, doc_bounds[0])
            self.body_x1 = max(self.body_x1, doc_bounds[1])
        mid = self.W / 2
        crossing = sum(1 for w in body if w[0] < mid - 6 and w[2] > mid + 6)
        self.two_col = crossing < max(3, len(body) * 0.02)
        if self.two_col:   # few words happen to stand over the middle, but most are in lines that run across it: one column
            lines = {}
            for w in body:
                x0, x1, n = lines.get((w[5], w[6]), (w[0], w[2], 0))
                lines[(w[5], w[6])] = (min(x0, w[0]), max(x1, w[2]), n + 1)
            across = sum(n for x0, x1, n in lines.values() if x0 < mid - 36 and x1 > mid + 36)
            if across > len(body) / 2:   # unless lines stand side by side in two columns (under a listing of the full width)
                tops = collections.defaultdict(list)
                for w in body:
                    x0, x1, _ = lines[(w[5], w[6])]
                    side = "left" if x1 < mid + 6 else "right" if x0 > mid - 6 else None
                    if side:
                        tops[side].append(w[1])
                beside = {round(a) for a in set(tops["left"]) if any(abs(a - b) <= 6 for b in set(tops["right"]))}
                self.two_col = len(beside) >= 4

    def label(self):
        """The page's label in the PDF ("iv", "12"), which Zotero shows as an annotation's page; its 1-based number when
        the PDF gives the page no label."""
        if self._label is None:
            try:
                self._label = self.page.get_label()
            except Exception:
                self._label = ""
            self._label = self._label or str(self.page.number + 1)
        return self._label

    def offset(self, w):
        """Offset of a word's first character in the page's text, in the order the matcher reads it: the middle field of
        an annotation's sortIndex, at most six digits."""
        return min(self.starts.get(tuple(w[5:8]), 0), 999999)

    def offset_near(self, rect):
        """The offset of the word closest to a rectangle in PDF space (y upward), the earliest of equally close ones; 0 on
        a page without words. Zotero's reader sorts a box it draws by the character closest to it."""
        x0, y0, x1, y1 = rect[0], self.H - rect[3], rect[2], self.H - rect[1]

        def dist(w):
            dx, dy = max(0.0, w[0] - x1, x0 - w[2]), max(0.0, w[1] - y1, y0 - w[3])
            return dx * dx + dy * dy
        best = min(self.words, key=dist, default=None)
        return self.offset(best) if best else 0

    def passage(self, pos, length):
        """The words from the one with the character at `pos` of the page's text to the last one of `length` characters, with
        those between that the text leaves out (a dash that stands alone)."""
        return self.words[self.wmap[pos]:self.wmap[pos + length - 1] + 1]

    def places(self, phrase, whole=True):
        """Where the normalised phrase stands in the page's text: as whole words, or without such a place wherever it is
        found (the text is read without spaces: "Adam" is in "AdamW", "the rest" in "other estimates")."""
        key, found, start = norm_str(phrase), [], 0
        while key:
            pos = self.text.find(key, start)
            if pos < 0:
                break
            found.append(pos); start = pos + len(key)
        # between two words, or beside the punctuation of one ("Adam," and "(Adam" hold the word Adam)
        edge = lambda i: i in (0, len(self.wmap)) or self.wmap[i - 1] != self.wmap[i] or not (self.text[i - 1].isalnum() and self.text[i].isalnum())
        return (whole and [i for i in found if edge(i) and edge(i + len(key))]) or found

    def match(self, phrase, occurrence=1):
        """Words of the `occurrence`-th appearance (1-based) of the phrase on the page."""
        key, places = norm_str(phrase), self.places(phrase)
        if len(places) < occurrence:   # counted with those inside of words
            places = self.places(phrase, whole=False)
        if len(places) < max(1, occurrence):
            return None
        return self.passage(places[max(1, occurrence) - 1], len(key))

    def count(self, phrase):
        """Occurrences of the normalised phrase on the page; more than one means the match is ambiguous."""
        return len(self.places(phrase))

    def match_range(self, start, end, max_span=1200, occurrence=None):
        """Words from an occurrence of `start` to the following occurrence of `end`, both inclusive.
        Returns (words, reason); on failure words is None and reason says why."""
        a, b = norm_str(start), norm_str(end)
        if min(len(s) + len(HAN_RE.findall(s)) for s in (a, b)) < 8:   # a Chinese character counts two letters
            return None, "each side of the ellipsis needs a few words"
        spans, i = [], self.text.find(a)
        while i >= 0:
            j = self.text.find(b, i + len(a))
            if j >= 0 and j + len(b) - i <= max_span:
                spans.append((i, j + len(b)))
            i = self.text.find(a, i + 1)
        distinct = sorted(set(spans))
        if not distinct:
            return None, "start or end phrase not found on the page (or the span is longer than ~200 words)"
        if occurrence:
            if len(distinct) < occurrence:
                return None, f"occurrence {occurrence} requested but only {len(distinct)} span(s) found on the page"
            s0, s1 = distinct[occurrence - 1]
        elif len(distinct) > 1:
            return None, f'{len(distinct)} possible spans on the page; make the anchors more specific or set "occurrence"'
        else:
            s0, s1 = distinct[0]
        return self.without_insets(self.passage(s0, s1 - s0)), None

    @staticmethod
    def without_insets(ws):
        """The words of a span without the blocks between its first and its last one that are set smaller: a footnote or a
        caption at the foot of a column, which the page's text has between the two parts of a sentence."""
        heights = collections.defaultdict(list)
        for w in ws:
            heights[w[5]].append(w[3] - w[1])
        size = {b: sorted(h)[len(h) // 2] for b, h in heights.items()}
        first, last = ws[0][5], ws[-1][5]
        body = min(size[first], size[last])
        return [w for w in ws if w[5] in (first, last) or size[w[5]] > body * 0.93]

    def closest(self, phrase):
        """Best fuzzy window on this page for a phrase that did not match exactly: (words, similarity)."""
        key = norm_str(phrase)
        if not key or not self.text:
            return None, 0.0
        sm = difflib.SequenceMatcher(None, self.text, key, autojunk=False)
        m = sm.find_longest_match(0, len(self.text), 0, len(key))
        if not m.size:
            return None, 0.0
        start = max(0, m.a - m.b)
        like = lambda a, b: difflib.SequenceMatcher(None, self.text[a:b], key, autojunk=False)
        end = start + len(key)
        ratio = like(start, end).ratio()
        # from the first to the last piece the two have in common: a window as long as the phrase ends a word too late where the
        # page lacks a sign of it, and too early where it has one more
        low = max(0, start - 12)
        same = [b for b in like(low, end + 24).get_matching_blocks() if b.size >= 3]
        if same:
            a, b = low + same[0].a, low + same[-1].a + same[-1].size
            better = like(a, b).ratio()
            if better >= ratio:
                start, end, ratio = a, b, better
        idxs = sorted(set(self.wmap[start:end]))
        if not idxs:
            return None, 0.0
        return [self.words[i] for i in idxs], ratio

    @staticmethod
    def line_rects(ws):
        lines = {}
        for w in ws:
            k = (w[5], w[6]); r = pymupdf.Rect(w[0], w[1], w[2], w[3])
            lines[k] = lines[k] | r if k in lines else r
        return [lines[k] for k in sorted(lines)]

    def position_rects(self, ws):
        """Rectangles (PDF space, y upward) of the lines the words lie on, as a Zotero position has them."""
        return [[round(r.x0, 2), round(self.H - r.y1, 2), round(r.x1, 2), round(self.H - r.y0, 2)] for r in self.line_rects(ws)]

    def blocks(self):
        if self._blocks is None:
            self._blocks = text_lines(self.page)
        return self._blocks

    def text_line_rects(self):
        """Rectangles (PDF space, y upward) of the page's horizontal text lines. Lines written in another
        direction (vertical preprint stamps in the margin) are dropped."""
        rects = []
        for block in self.blocks():
            for line in block.get("lines", []):
                dx, dy = line.get("dir", (1, 0))
                if abs(dx - 1) > 0.01 or abs(dy) > 0.01:
                    continue
                x0, y0, x1, y1 = line["bbox"]
                if x1 - x0 <= 0 or y1 - y0 <= 0 or not "".join(s.get("text", "") for s in line.get("spans", [])).strip():
                    continue
                rects.append([x0, self.H - y1, x1, self.H - y0])
        return rects

    def margin_text_rects(self):
        """Rectangles (PDF space, y upward) of the text lines in any direction that lie in a margin beside the
        text column: a vertical preprint stamp, line numbers, marginal headings, and the part of a line that reaches there.
        A few lines that pass the column's edge by less than REACH (an address, a formula) count too; many are a ragged column."""
        rects, left, right = [], [], []
        for block in self.blocks():
            for line in block.get("lines", []):
                x0, y0, x1, y1 = line["bbox"]
                if x1 - x0 <= 0 or y1 - y0 <= 0 or not "".join(s.get("text", "") for s in line.get("spans", [])).strip():
                    continue
                if x1 <= self.body_x0 + 1 or x0 >= self.body_x1 - 1:
                    rects.append([x0, self.H - y1, x1, self.H - y0])
                    continue
                dx, dy = line.get("dir", (1, 0))
                if abs(dx - 1) > 0.01 or abs(dy) > 0.01:   # a watermark across the page
                    continue
                if x0 < self.body_x0 - PAST or x1 > self.body_x1 + PAST:   # without the spaces at its ends
                    ws = [w for w in self.words if x0 - 1 <= w[0] and w[2] <= x1 + 1 and y0 <= (w[1] + w[3]) / 2 <= y1]
                    if ws:
                        x0, x1 = min(w[0] for w in ws), max(w[2] for w in ws)
                # a line of the column that reaches well into a margin (overfull, a hanging number): the part that does. The
                # longest lines of a ragged column pass its edges, which leave out the outermost words, by a few points
                if x0 < self.body_x0 - PAST:
                    (rects if x0 < self.body_x0 - REACH else left).append([x0, self.H - y1, self.body_x0, self.H - y0])
                if x1 > self.body_x1 + PAST:
                    (rects if x1 > self.body_x1 + REACH else right).append([self.body_x1, self.H - y1, x1, self.H - y0])
        return rects + (left if len(left) <= FEW else []) + (right if len(right) <= FEW else [])

    def margin_box(self, para_rect, side="auto"):
        """(x0, x1) of the margin box beside a paragraph. `auto`: its own side in two-column layouts, otherwise the
        wider margin; `left` and `right` force the side."""
        left_w = self.body_x0 - 8
        right_w = self.W - self.body_x1 - 8
        if side == "left":
            use_left = True
        elif side == "right":
            use_left = False
        else:
            use_left = (para_rect.x0 < self.W / 2) if self.two_col else (left_w >= right_w)
        if use_left:
            return 4.0, max(4.0 + MIN_BOX_WIDTH, self.body_x0 - 4)
        return min(self.W - 4 - MIN_BOX_WIDTH, self.body_x1 + 4), self.W - 4


def column_bounds(doc, sample=60):
    """Document-level extents (x0, x1) of the text columns: the 10th/90th percentiles, over up to `sample`
    pages, of each page's own robust extents. None when no page has enough text."""
    xs0, xs1 = [], []
    n = len(doc)
    for i in range(0, n, max(1, (n + sample - 1) // sample)):
        page = doc[i]
        H = page.rect.height
        body = [w for w in read_page(page, "words") if len(w[4]) > 1 and w[1] > 40 and w[3] < H - 30]
        if len(body) < 50:
            continue
        a = sorted(w[0] for w in body); b = sorted(w[2] for w in body)
        xs0.append(a[len(a) // 50]); xs1.append(b[-max(1, len(b) // 50)])
    if not xs0:
        return None
    xs0.sort(); xs1.sort()
    return xs0[len(xs0) // 10], xs1[max(0, len(xs1) - 1 - len(xs1) // 10)]


def page_figure_rects(page, min_size=8.0, drawings=None):
    """Rectangles (PDF user space, y upward) of the images and vector drawings on a page. Figures that reach into
    the margins must not be covered by margin notes. Tiny drawings (rules, underlines) and page-sized frames
    are ignored. `drawings`: the page's get_drawings(), when the caller has read them already."""
    W, H = page.rect.width, page.rect.height
    rects = []
    try:
        rects.extend(pymupdf.Rect(info["bbox"]) for info in image_info(page))
    except Exception:
        pass
    try:
        # A gap wider than the clustering tolerance on either axis cannot be crossed
        # by a cluster's growing rectangle. Split there before the quadratic native
        # clustering, keeping tiny paths together until their whole group is known.
        groups = [page.get_drawings() if drawings is None else drawings]
        for start, end in ((0, 2), (1, 3)):
            separated = []
            for group in groups:
                part, edge = [], float("-inf")
                for drawing in sorted(group, key=lambda d: d["rect"][start]):
                    r = drawing["rect"]
                    if part and r[start] > edge + 3:
                        separated.append(part)
                        part = []
                    part.append(drawing)
                    edge = max(edge, r[end])
                if part:
                    separated.append(part)
            groups = separated
        vectors = []
        for group in groups:
            if any(max(d["rect"][end] for d in group) - min(d["rect"][start] for d in group) < min_size
                   for start, end in ((0, 2), (1, 3))):
                continue
            vectors.extend(page.cluster_drawings(drawings=group))
        rects.extend(sorted(vectors, key=lambda r: (r.y1, r.x0)))
    except Exception:
        try:
            rects.extend(pymupdf.Rect(d["rect"]) for d in (page.get_drawings() if drawings is None else drawings))
        except Exception:
            pass
    out = []
    for r in rects:
        r = pymupdf.Rect(r) & page.rect
        if r.is_empty or r.width < min_size or r.height < min_size or (r.width > 0.95 * W and r.height > 0.95 * H):
            continue
        out.append([float(r.x0), float(H - r.y1), float(r.x1), float(H - r.y0)])
    return out


# a figure's or table's caption: the label at the start of a text block, then a colon, a full stop or a capitalised word
# ("Figure 3: …", "Fig. 3. …", "Table 2 | …", "图 3：…", "Abb. 3: …", "Tableau 1 – …"); "Figure 3 shows …" or "图 3 所示 …" in a
# sentence is none. "Supplementary Fig. 4" and "Extended Data Fig. 2" are S4 and E2: papers with them have a Figure 4 as well
FIG_MORE = r"(?i:(?:extended\s+data|suppl(?:ementary|emental|\.)?)\s+|(?:[补補]充(?:材料)?|扩展数据|擴展數據)\s*)?"
FIG_WORD = r"((?i:fig(?:ure|ura)?s?\.?|abb(?:ildung)?\.?|tab(?:le|elle|leau|la|ela)?\.?|рис(?:унок)?\.?|табл(?:ица)?\.?)|[图圖図表표]|그림)"
FIG_TABLE_RE = re.compile(r"tab|табл|[表표]", re.I)
# Do not backtrack from "Figure 2.4 shows ..." to the apparent caption "Figure 2.".
FIG_NUM = r"([A-Z]?\d+(?:[.\-–]\d+)?|[A-Z]\.\d+|[IVX]{1,6}(?![A-Za-z]))(?![.\-–]?\d)"
FIG_PROSE = r"(?!\s*(?:所[示展]|给出|給出|列出|展示|显示|顯示|表明|说明了|說明了|描述了|比较了|比較了|对比了|對比了|汇总了|匯總了|总结了|總結了|反映[了出]|描绘了|描繪了|绘制了|繪製了|可以|可知|则|則|(?:分别|分別|进一步|進一步)(?:为|為|是|给出|給出|显示|顯示|展示|表示|对应|對應|列出|描述|说明|說明|比较|比較|表明)|(?:[左右上下][侧側图圖半边邊方]|中间|中間)(?:部分)?(?:为|為|是|给出|給出|显示|顯示|展示|表示|所示)|可见|可見|中(?![国國文心间間])|是|为|為|的|[和与與及]\s*(?:[图圖表]|\d)|は|に|の|を|が|と|から|에|은|는|을|의|과|와))"
CAPTION_RE = re.compile(r"^\s*" + FIG_MORE + FIG_WORD + r"\s*" + FIG_NUM + FIG_PROSE
                        + r"\s*(?:[:.|：．]|[–—]\s|\((?i:colou?r online|online colou?r)|\s+[A-ZÀ-ÞА-Я一-鿿぀-ヿ가-힣]|(?:(?<=[.\-–]\d)|(?<=[.\-–]\d\d))(?=[一-鿿])|$)")
FIG_LABEL_RE = re.compile(r"^\s*" + FIG_MORE + FIG_WORD + r"\s*" + FIG_NUM + r"\s*$")


def figure_label(s):
    """("figure" or "table", number) of a label as a configuration gives it: Figure 3, Fig. 3, fig 3, 图 3, Table S1,
    表 2, Table A.2; None for anything else."""
    m = FIG_LABEL_RE.match(str(s or ""))
    if not m:
        return None
    return named_figure(m)


def named_figure(m):
    """("figure" or "table", number) of a match of CAPTION_RE or FIG_LABEL_RE."""
    num, more = m.group(2).replace("–", "-").upper(), m.group(0).lstrip()[0].lower()
    if num[0].isdigit() and not m.group(0).lstrip().startswith(m.group(1)):
        num = ("E" if more in ("e", "扩", "擴") else "S") + num
    return ("table" if FIG_TABLE_RE.match(m.group(1)) else "figure"), num


def _x_overlap(a, b):
    """How much of the narrower of two rectangles' widths they share."""
    return (min(a[2], b[2]) - max(a[0], b[0])) / max(1e-6, min(a[2] - a[0], b[2] - b[0]))


def _union(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _page_rules(page, drawings=None):
    """Horizontal rules on a page (top-left origin): drawn lines, and rectangles at most 2 pt high, 40 pt wide or more.
    `drawings`: the page's get_drawings(), when the caller has read them already."""
    out = []
    try:
        drawings = page.get_drawings() if drawings is None else drawings
    except Exception:
        return out
    for d in drawings:
        for item in d.get("items") or []:
            if item[0] == "l":
                p, q = item[1], item[2]
                if abs(p.y - q.y) < 1.5 and abs(p.x - q.x) >= 40:
                    out.append([min(p.x, q.x), min(p.y, q.y) - 0.5, max(p.x, q.x), max(p.y, q.y) + 0.5])
            elif item[0] == "re":
                r = item[1]
                if r.height <= 2 and r.width >= 40:
                    out.append([r.x0, r.y0, r.x1, r.y1])
    return out


def _figure_body(c, figs, up, overlap=3, others=()):
    """The drawings and images next to a caption `c` on one side (above it when `up`): the nearest group in its column
    (at most 60 pt away, parts at most 20 pt apart), which may reach `overlap` pt into the caption's lines; never past
    another caption (`others`), which belongs to the next figure, nor with a part that reaches past one. (region, gap) or
    None."""
    col = [f for f in figs if _x_overlap(f, c) > 0.3]
    cand = (sorted((f for f in col if f[3] <= c[1] + overlap and f[1] < c[1]), key=lambda f: -f[3]) if up
            else sorted((f for f in col if f[1] >= c[3] - overlap and f[3] > c[3]), key=lambda f: f[1]))
    gap = (c[1] - cand[0][3] if up else cand[0][1] - c[3]) if cand else None
    if gap is None or gap > 60:
        return None

    def crossed(f, near):
        """Another caption between the part `f` and `near` (the caption, or the region so far), or one the part reaches
        past (its far edge beyond that caption's): the part is the next figure's."""
        for o in others:
            if _x_overlap(o, f) <= 0.3:
                continue
            if (o[1] >= f[3] - 1 and o[3] <= near[1] + 1) if up else (o[1] >= near[3] - 1 and o[3] <= f[1] + 1):
                return True
            if (f[1] < o[1] - 1 < f[3]) if up else (f[1] < o[3] + 1 < f[3]):
                return True
        return False

    if crossed(cand[0], c):
        return None
    region = list(cand[0])
    for f in cand[1:]:
        if (region[1] - f[3] if up else f[1] - region[3]) > 20 or crossed(f, region):
            break
        region = _union(region, f)
    return region, gap


def _caption_rect(c, lines):
    """A caption block's own lines (`lines`: the block's lines as get_text("dict") gives them): from its first line with
    text (with the next one when that holds only the label, as "Fig. 3." set smaller) up to a line without text or one
    set larger or smaller than that text: a heading, the main text, or a table's cells that the PDF put in the same
    block. The caption's size is that of most letters of its first line, not a larger label's ("Figure 7:"); a line ends
    it when most of its characters are of another size and fewer than a third of its letters, at least four, are of
    the caption's: small capitals, code, indices or a formula's piece set as a line of its own do not."""
    def letters(line):   # size -> letters of that size
        counts = collections.Counter()
        for s in line["spans"]:
            counts[round(s["size"], 1)] += sum(ch.isalpha() for ch in s["text"])
        return counts

    def size(line):
        counts = letters(line)
        return counts.most_common(1)[0][0] if counts else 0

    def other(line, at):   # a line set at another size than `at`: most of its characters, and all but a third of its letters
        counts, chars = letters(line), collections.Counter()
        for s in line["spans"]:
            chars[round(s["size"], 1)] += len(s["text"].strip())
        total = sum(counts.values())
        return (total >= 4 and sum(n for s, n in counts.items() if abs(s - at) <= 0.6) * 3 < total
                and abs(chars.most_common(1)[0][0] - at) > 0.6)

    def text(line):
        return "".join(s["text"] for s in line["spans"]).strip()
    filled = [k for k, line in enumerate(lines) if text(line)]
    if not filled:
        return c
    base = filled[1] if len(filled) > 1 and re.fullmatch(FIG_WORD + r"\s*" + FIG_NUM + r"\s*[:.|：．]?", text(lines[filled[0]])) else filled[0]
    keep = [lines[k] for k in filled if k <= base]
    for line in lines[base + 1:]:
        if not text(line) or other(line, size(lines[base])):
            break
        keep.append(line)
    if len(keep) == len(filled):
        return c
    boxes = [line["bbox"] for line in keep]
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _whole_caption(rect, cap, blocks, rules, captions):
    """A caption's rectangle with the blocks below it that go on with its words: a long caption has one for every line where the
    text is widely spaced, and several where it is centred. They follow at most a line's height on, before any rule."""
    rect, text, last = list(rect), cap[4], cap
    if cap[3] - rect[3] > 2:   # it ends inside its own block
        return rect
    high = min((cap[3] - cap[1]) / max(1, len(cap[4].strip().split("\n"))), 14)
    for b in sorted((b for b in blocks if b[1] >= rect[3] - 1), key=lambda b: b[1]):
        if b[1] - rect[3] > high or any(b is c for c in captions) or _x_overlap(b, rect) < 0.8 or any(rect[3] - 1 <= r[1] <= b[1] + 1 and _x_overlap(r, rect) > 0.3 for r in rules):
            break
        line = " ".join(b[4].split())
        one = (b[3] - b[1]) / max(1, len(b[4].strip().split("\n")))
        above = [" ".join(l.split()) for l in last[4].strip().split("\n")]
        a_sign = (last[2] - last[0]) / max(1, max(map(len, above)))
        if (line[:1].isupper() and not FIG_LABEL_RE.match(text)   # its first word had room above: a paragraph of its own
                and (len(above[-1]) + len(line.split()[0]) + 3) * a_sign < max(b[2] - b[0], rect[2] - rect[0])):
            break
        if abs(one - high) > 0.15 * high or not (_is_prose(line, 2) or (line.isupper() and text.isupper()) or not LineFlow.unfinished(line)) or not (
                LineFlow.unfinished(" ".join(text.split())) or b[2] - b[0] >= 0.9 * (rect[2] - rect[0])):
            break
        rect, text, last = _union(rect, b), b[4], b
    return rect


def _caption_frame(c, rules, figs):
    """The box drawn round a caption `c` and the rules on its edges: a drawing across the caption whose edges lie within
    4 pt above and below its text, with the rules across it in that band; else none (rules alone above and below a
    caption, as a table's, are no box)."""
    def across(s):
        return s[0] <= c[0] + 3 and s[2] >= c[2] - 3 and s[1] >= c[1] - 4 and s[3] <= c[3] + 4
    boxes = [f for f in figs if across(f) and f[1] <= c[1] + 1 and f[3] >= c[3] - 1]
    return boxes + [r for r in rules if across(r)] if boxes else []


def _figure_beside(c, figs):
    """The drawings and images of a figure whose caption `c` is set to its left or right: the nearest outside the
    caption's column that shares its height, at most 60 pt across. (region, gap) or None."""
    best = None
    for f in figs:
        if f[1] >= c[3] or f[3] <= c[1] or _x_overlap(f, c) > 0.3:
            continue
        gap = c[0] - f[2] if f[2] <= c[0] + 3 else f[0] - c[2] if f[0] >= c[2] - 3 else None
        if gap is not None and gap <= 60 and (best is None or gap < best[1]):
            best = (list(f), gap)
    return best


def _column_width(c, blocks):
    """The width of the column a caption sits in: its widest text block that shares the caption's place across."""
    return max([b[2] - b[0] for b in blocks if _x_overlap(b, c) > 0.3] + [c[2] - c[0]])


def _is_paragraph(b, width, left):
    """A block of the main text: three lines or more across most of its column, from the column's left edge (a figure's
    or table's own text is set in from it)."""
    return (abs(b[0] - left) <= 3 and b[2] - b[0] >= 0.9 * width
            and len([l for l in b[4].split("\n") if l.strip()]) >= 3)


def _table_body(c, rules, blocks, captions, up):
    """The content between rules next to a caption `c` on one side (a table's rows, or a figure set as text between rules):
    the first rule at most 40 pt away; each next one at most 120 pt on, or farther when only the content's own text lies
    between; never past another caption or a paragraph of the main text; with the text between them. (region, gap) or
    None without rules."""
    col = [r for r in rules if _x_overlap(r, c) > 0.3]
    width = _column_width(c, blocks)
    left = min([b[0] for b in blocks if _x_overlap(b, c) > 0.3] + [c[0]])
    cand = (sorted((r for r in col if r[3] <= c[1] + 1), key=lambda r: -r[3]) if up
            else sorted((r for r in col if r[1] >= c[3] - 1), key=lambda r: r[1]))
    gap = (c[1] - cand[0][3] if up else cand[0][1] - c[3]) if cand else None
    if gap is None or gap > 40:
        return None
    group = [cand[0]]
    high = (c[3] - c[1]) / max(1, len([l for l in c[4].split("\n") if l.strip()])) if len(c) > 4 else 12

    def cells(b):   # several pieces on one line of print
        return len([l for l in b[4].split("\n") if l.strip()]) > round((b[3] - b[1]) / max(8, min(high, 16)))

    def across(r):   # from the first to the last rule at the height of one
        line = [s for s in cand if abs(s[1] - r[1]) <= 3]
        return min(s[0] for s in line), max(s[2] for s in line)
    x0, x1 = across(cand[0])   # of the widest so far: below a header of two levels the first rule is a short one
    for r in cand[1:]:
        step = group[-1][1] - r[3] if up else r[1] - group[-1][3]
        # a table's rules lie under each other or side by side; one that stands elsewhere is of the figure that follows
        a0, a1 = across(r)
        if step > 3 and not (a0 >= x0 - 6 and a1 <= x1 + 6) and not (step <= 25 and a0 <= x0 + 6 and a1 >= x1 - 6):
            break
        shorter = abs(a0 - x0) > 6 or abs(a1 - x1) > 6
        if step > 120 and shorter:   # that far away it is a footnote's
            break
        lo, hi = (r[3], group[-1][1]) if up else (group[-1][3], r[1])
        between = [b for b in blocks if lo - 1 <= b[1] and b[3] <= hi + 1 and _x_overlap(b, c) > 0.3]
        # widely spaced text has a block for every line: the rule after three of them is a footnote's
        prose = [b for b in between if _is_prose(b[4], 5) and not cells(b)]
        text = any(_is_paragraph(b, width, left) for b in between) or sum(b[2] - b[0] >= 0.8 * width for b in prose) >= 3
        # a footnote's, below a line of text that starts where it does
        if not up and step > 40 and a1 - a0 < 0.5 * (x1 - x0) and any(b[2] - b[0] >= 0.8 * (x1 - x0) and abs(a0 - b[0]) <= 6 for b in prose):
            break
        if any(lo <= o[1] <= hi and _x_overlap(o, c) > 0.3 for o in captions) or (step > 120 and (step > 500 or text)):
            break
        group.append(r)
        x0, x1 = min(x0, a0), max(x1, a1)
    region = group[0]
    for r in group[1:]:
        region = _union(region, r)
    top, bottom = (region[1] - 1, c[1]) if up else (c[3], region[3] + 1)
    for b in blocks:
        if top - 1 <= b[1] and b[3] <= bottom + 1 and _x_overlap(b, region) > 0.3:
            region = _union(region, b)
    return region, gap


def _text_table(cap, blocks, captions, up):
    """A table (or a figure) set as text without rules next to its caption on one side: the text block at most 12 pt away
    in its column whose lines are short, as a table's cells are, or narrower than the column's text, with the next such
    blocks at most 6 pt on. (region, gap) or None."""
    width = _column_width(cap, blocks)

    def tabular(b):
        lines = [l for l in b[4].split("\n") if l.strip()]
        return len(lines) >= 2 and (sum(len(l) for l in lines) / len(lines) <= 30 or b[2] - b[0] <= 0.85 * width)

    side = sorted((b for b in blocks if b is not cap and not any(b is o for o in captions) and _x_overlap(b, cap) > 0.3
                   and (b[3] <= cap[1] + 1 if up else b[1] >= cap[3] - 1)),
                  key=lambda b: cap[1] - b[3] if up else b[1] - cap[3])
    gap = (cap[1] - side[0][3] if up else side[0][1] - cap[3]) if side else None
    if gap is None or gap > 12 or not tabular(side[0]):
        return None
    region = list(side[0][:4])
    for b in side[1:]:
        if (region[1] - b[3] if up else b[1] - region[3]) > 6 or not tabular(b):
            break
        region = _union(region, b)
    return region, gap


def find_figures(doc):
    """The figures and tables of a document found by their captions: [{"kind": "figure" | "table", "number", "page"
    (1-based), "rect": [x0, y0, x1, y1] in points from the page's top-left corner}], the caption and the content beside
    it, with 2 pt around, in page order. A table's content is its rules and rows, else its text, else a drawing; a
    figure's is its drawings or images, else its rules or text. A document puts its captions on one side of their
    figures (and of its tables): the side most captions of the kind have their content nearer on is taken first, the
    other one when a caption has nothing there; for a figure then drawings or images that reach into the caption's lines,
    else those beside it in another column (a caption set to the figure's left or right). A box drawn round a caption is
    not content, a figure's drawings stop at another caption, and a caption ends before a line set larger than its first
    (a heading or the main text in the same block). A label may repeat (an appendix's Figure 3): each place is listed."""
    found = []
    for pno, page in enumerate(doc):
        if page.rotation % 360:
            continue
        W, H = page.rect.width, page.rect.height
        try:
            blocks = [list(b[:4]) + [b[4]] for b in read_page(page, "blocks") if b[6] == 0 and b[4].strip()]
        except Exception:
            continue
        def label(b):   # in a narrow column wide spaces cut the first line: "Table", "4:", "The", …
            lines = b[4].strip().split("\n")
            return CAPTION_RE.match(lines[0]) or (re.fullmatch(FIG_WORD, lines[0].strip()) and CAPTION_RE.match(" ".join(x.strip() for x in lines[:3])))
        caps = [(b, m) for b in blocks for m in [label(b)] if m]
        if not caps:
            continue
        try:   # read once for both: a page's drawings take most of the time extract spends
            drawings = page.get_drawings()
        except Exception:
            drawings = None
        figs = [[r[0], H - r[3], r[2], H - r[1]] for r in page_figure_rects(page, drawings=drawings)]
        rules = _page_rules(page, drawings)
        captions = [b for b, _ in caps]
        try:
            texts = [d for d in text_lines(page) if d.get("type") == 0]
        except Exception:
            texts = []
        rects = [_caption_rect(b[:4], next((d.get("lines") or [] for d in texts if all(abs(d["bbox"][i] - b[i]) < 0.6 for i in range(4))), []))
                 for b in captions]
        rects = [_whole_caption(r, b, blocks, rules, captions) for r, b in zip(rects, captions)]
        # a box drawn round a caption is the caption's, not a figure's or a table's
        frames = [s for r in rects for s in _caption_frame(r, rules, figs)]
        c_rules = [r for r in rules if not any(r is s for s in frames)]
        c_figs = [f for f in figs if not any(f is s for s in frames)]
        for (b, m), c in zip(caps, rects):
            kind, num = named_figure(m)
            others = [r for r in rects if r is not c]
            sides = {}
            for up in (True, False):
                tries = ((lambda: _table_body(c, c_rules, blocks, captions, up), lambda: _text_table(b, blocks, captions, up),
                          lambda: _figure_body(c, c_figs, up, others=others)) if kind == "table" else
                         (lambda: _figure_body(c, c_figs, up, others=others), lambda: _table_body(c, c_rules, blocks, captions, up),
                          lambda: _text_table(b, blocks, captions, up)))
                sides[up] = next((r for r in (t() for t in tries) if r is not None), None)
            # for a figure with nothing on either side: drawings reaching into its caption's lines, else beside it
            near = (_figure_body(c, c_figs, True, 12, others) or _figure_body(c, c_figs, False, 12, others) or _figure_beside(c, c_figs)
                    if kind == "figure" and not any(sides.values()) else None)
            found.append({"kind": kind, "number": num, "page": pno + 1,
                          "caption": c, "sides": sides, "size": (W, H), "near": near})
    # the side this document puts its content on, for each kind: where most captions have it nearer (else the usual side)
    prefer = {}
    for kind, usual in (("figure", True), ("table", False)):
        votes = [min((s for s in (True, False) if f["sides"][s]), key=lambda s: f["sides"][s][1])
                 for f in found if f["kind"] == kind and (f["sides"][True] or f["sides"][False])]
        ups = sum(votes)
        prefer[kind] = usual if ups * 2 == len(votes) else ups * 2 > len(votes)
    out = []
    for f in found:
        side = f["sides"][prefer[f["kind"]]] or f["sides"][not prefer[f["kind"]]] or f["near"]
        if side is None:
            continue
        (W, H), r = f["size"], _union(f["caption"], side[0])
        r = [max(0.0, r[0] - 2), max(0.0, r[1] - 2), min(W, r[2] + 2), min(H, r[3] + 2)]
        out.append({"kind": f["kind"], "number": f["number"], "page": f["page"], "rect": [round(float(v), 1) for v in r]})
    return out


def figure_names(figures, pages=None):
    """The index's list of a document's figures and tables: "p.3 Figure 1, p.6 Table 2" (only the given pages)."""
    return ", ".join(f"p.{f['page']} {'Table' if f['kind'] == 'table' else 'Figure'} {f['number']}"
                     for f in figures if not pages or f["page"] in pages)


def figure_positions(doc, figures):
    """find_figures' figures and tables as sentences.json lists them: {"kind", "number", "page", "rect"}, the rect in PDF
    user space as Zotero stores positions; none on a rotated page."""
    out = []
    for f in figures:
        page = doc[f["page"] - 1]
        item = {"kind": f["kind"], "number": f["number"], "page": f["page"]}
        if not page.rotation % 360:
            x0, y0, x1, y1 = f["rect"]
            h = page.rect.height
            rect = [round(x0, 2), round(h - y1, 2), round(x1, 2), round(h - y0, 2)]
            item["rect"] = transform_rect(rect, user_space_matrix(page))
        out.append(item)
    return out


def user_space_matrix(page):
    """From layout points (y up from the visible page's bottom) to PDF user space, including crop offset and UserUnit."""
    if page.rotation % 360:
        return pymupdf.Identity
    return pymupdf.Matrix(1, 0, 0, -1, 0, page.rect.height) * ~page.transformation_matrix


def transform_rect(r, matrix):
    return r if matrix == pymupdf.Identity else [round(v, 2) for v in pymupdf.Rect(r) * matrix]


def cw(c):  # estimated glyph width in em
    o = ord(c)
    if o < 128:
        return 0.3 if c.isspace() else 0.55
    return 1.0


def wrap(text, width_pt, fs):
    lines, cur, w = [], "", 0.0
    for c in text:
        cwid = cw(c) * fs
        if w + cwid > width_pt and cur:
            lines.append(cur); cur, w = "", 0.0
        cur += c; w += cwid
    if cur:
        lines.append(cur)
    return lines


PLACES = ("margin", "top", "bottom")
SIDES = ("auto", "left", "right")
KINDS = ("text", "note")
BAND_MARGIN = 6.0        # distance between a top/bottom band and the page edge (pt)
NOTE_ICON = 22.0         # side of a sticky-note icon in the Zotero reader (PDF user units)
MIN_BOX_WIDTH = 30.0     # narrowest usable text box (pt)
ROTATED_PAGE = "the page is rotated; annotations on rotated pages are not supported yet: leave out the entries on this page"
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
# Zotero's eight annotation colours, by the names a configuration may use for them
ZOTERO_COLORS = {"red": "#ff6666", "orange": "#f19837", "yellow": "#ffd400", "green": "#5fb236",
                 "blue": "#2ea8e5", "purple": "#a28ae5", "magenta": "#e56eee", "gray": "#aaaaaa"}


def zotero_color(v):
    """A colour as Zotero takes it: one of its eight by name (any case), or #rrggbb; in lower case."""
    v = str(v).strip().lower()
    return ZOTERO_COLORS.get(v, v)


def is_color(v):
    """Whether a configuration's colour is #rrggbb or one of Zotero's colour names."""
    return isinstance(v, str) and bool(HEX_COLOR_RE.match(zotero_color(v)))


def clean_tags(v):
    """The tags of an annotation: stripped, without repeats, in order; None unless a list of non-empty strings."""
    if not isinstance(v, list) or not all(isinstance(t, str) and t.strip() for t in v):
        return None
    out = []
    for t in (t.strip() for t in v):
        if t not in out:
            out.append(t)
    return out


def _item_tags(cfg, item):
    """The tags an annotation gets besides the tool's own: the configuration's, then the item's, without repeats."""
    return clean_tags(list(cfg.get("tags") or []) + list((item or {}).get("tags") or [])) or []


def normalize_config(cfg):
    """Colour names in the configuration as #rrggbb (levels, the default colours and every item's); returns cfg."""
    if isinstance(cfg.get("levels"), dict):
        cfg["levels"] = {k: zotero_color(v) if is_color(v) else v for k, v in cfg["levels"].items()}
    for k in ("core_color", "other_color", "text_color"):
        if is_color(cfg.get(k)):
            cfg[k] = zotero_color(cfg[k])
    for k in ("highlights", "summaries", "regions"):
        for item in cfg.get(k) or []:
            if isinstance(item, dict) and is_color(item.get("color")):
                item["color"] = zotero_color(item["color"])
    return cfg


def normalise_summary(item, cfg, page_sizes):
    """Resolve the defaults of one `summaries[]` entry and validate it.

    Returns a dict with page (0-based), text, place, side, kind, color, font_size, rect (top-left origin, or None)
    and anchor (or None). Raises ValueError with a reason suitable for the `missed` report.
    """
    if not isinstance(item, dict):
        raise ValueError("a summary must be an object")
    try:
        page = int(item["page"]) - 1
    except (KeyError, TypeError, ValueError):
        raise ValueError("a summary needs a 1-based page number") from None
    if page < 0 or page >= len(page_sizes):
        raise ValueError(f"page {page + 1} is outside the document ({len(page_sizes)} pages)")
    text = str(item.get("text") or "").strip()
    if not text:
        raise ValueError("a summary needs text")
    place = item.get("place", "margin")
    if place not in PLACES:
        raise ValueError(f"place must be one of {', '.join(PLACES)}")
    side = item.get("side", cfg.get("margin_side", "auto"))
    if side not in SIDES:
        raise ValueError(f"side must be one of {', '.join(SIDES)}")
    kind = item.get("kind", cfg.get("summary_kind", "text"))
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    color = zotero_color(item.get("color") or cfg.get("text_color") or DEFAULTS["text_color"])
    if not HEX_COLOR_RE.match(color):
        raise ValueError("color must be a #rrggbb value or one of " + ", ".join(ZOTERO_COLORS))
    color = color.lower()   # in lower case, the only form Zotero takes
    try:
        font_size = float(item.get("font_size", cfg.get("font_size", DEFAULTS["font_size"])))
    except (TypeError, ValueError):
        raise ValueError("font_size must be a number") from None
    if not 4 <= font_size <= 36:
        raise ValueError("font_size must lie between 4 and 36")
    try:
        min_font_size = float(cfg.get("band_min_font_size", DEFAULTS["band_min_font_size"]))
    except (TypeError, ValueError):
        raise ValueError("band_min_font_size must be a number") from None
    if not 4 <= min_font_size <= 36:
        raise ValueError("band_min_font_size must lie between 4 and 36")
    rect = item.get("rect")
    if rect is not None:
        if not isinstance(rect, (list, tuple)) or len(rect) != 4:
            raise ValueError("rect must be [x0, y0, x1, y1] in points from the top-left corner")
        try:
            rect = [float(v) for v in rect]
        except (TypeError, ValueError):
            raise ValueError("rect must contain four numbers") from None
        x0, y0, x1, y1 = rect
        W, H, *unit = page_sizes[page]
        if x0 < 0 or y0 < 0 or x1 > W or y1 > H or x0 >= x1 or y0 >= y1:
            raise ValueError("rect lies outside the page or is empty")
        if x1 - x0 < MIN_BOX_WIDTH:
            raise ValueError(f"rect is narrower than {MIN_BOX_WIDTH:.0f} pt")
        if kind == "text" and y1 - y0 < font_size * 1.5 + 6:
            raise ValueError("rect is shorter than one line of text")
        icon = NOTE_ICON * (unit[0] if unit else 1)
        if kind == "note" and (y0 + icon > H or x0 + icon > W):
            raise ValueError("rect leaves no room for the sticky-note icon")
    anchor = str(item.get("anchor") or "").strip() or None
    if rect is None and (place == "margin" or kind == "note") and not anchor:
        raise ValueError("anchor is required for margin placement and for sticky notes")
    if kind == "text":
        text = page_text(text)
    return {"page": page, "text": text, "place": place, "side": side, "kind": kind, "color": color,
            "font_size": font_size, "min_font_size": min_font_size, "rect": rect, "anchor": anchor,
            "occurrence": int(item.get("occurrence") or 0) or None, "tags": _item_tags(cfg, item),
            "placed": any(item.get(k) is not None for k in ("rect", "font_size", "place", "side"))}


OBSTACLE_TYPES = ("text", "note", "image", "ink")


def existing_obstacles(listing, keep_own=False):
    """Rectangles (PDF user space, keyed by page index) occupied by annotations that do not belong to this tool.

    Highlights and underlines lie inside the text columns and are ignored. Text boxes, sticky notes, image
    areas and ink paths may occupy the margins and must not be covered by new margin notes. Annotations
    carrying one of the tool's tags are skipped because a run replaces them, unless `keep_own` is set
    (cleanup disabled): then they stay in Zotero and must be avoided like any other annotation.
    """
    obstacles = {}
    for a in (listing or {}).get("annotations", []):
        if (not keep_own and set(a.get("tags") or []) & OWN_TAGS) or a.get("type") not in OBSTACLE_TYPES:
            continue
        pos = parse_position(a.get("position"))
        page = pos.get("pageIndex")
        rects = position_rects(pos)
        paths = pos.get("paths")
        for path in paths if isinstance(paths, list) else []:
            try:
                xs, ys = [float(v) for v in path[0::2]], [float(v) for v in path[1::2]]
            except (TypeError, ValueError):
                continue
            if xs and ys:
                rects.append([min(xs), min(ys), max(xs), max(ys)])
        if page is None or not rects:
            continue
        obstacles.setdefault(int(page), []).extend(rects)
    return obstacles


def place_blocks(blocks, occupied, floor, ceiling, gap=3.0):
    """Assign a final y_top (PDF space, y upward) to every block so that no block overlaps another block, an
    occupied interval, the footer (below `floor`) or the header (above `ceiling`).

    Blocks are processed from the top of the page downward. A block that collides with something is moved
    below it; if that would push it into the footer it is moved upward instead. When neither direction has
    room the block keeps its requested position and is marked with `layout_warning`; so is a block taller than
    the room between `floor` and `ceiling`, which is placed at the ceiling.
    """
    occ = sorted(occupied)

    def hits(y_top, h):
        return [iv for iv in occ if y_top - h < iv[1] + gap and y_top > iv[0] - gap]

    for b in sorted(blocks, key=lambda b: -b["y_top"]):
        h = b["h"]
        if h > ceiling - floor:
            b["y_top"] = ceiling
            b["layout_warning"] = "the box is taller than the page leaves room for; shorten the text"
            occ.append((ceiling - h, ceiling))
            occ.sort()
            continue
        desired = min(max(b["y_top"], floor + h), ceiling)  # a paragraph near the page bottom must not push the box into the footer
        cand, ok = desired, False
        for _ in range(64):
            hit = hits(cand, h)
            if not hit:
                ok = cand - h >= floor
                break
            cand = min(iv[0] for iv in hit) - gap
            if cand - h < floor:
                break
        if not ok:
            cand = desired
            for _ in range(64):
                hit = hits(cand, h)
                if not hit:
                    ok = cand <= ceiling
                    break
                cand = max(iv[1] for iv in hit) + gap + h
                if cand > ceiling:
                    break
        if not ok:
            cand = desired
            b["layout_warning"] = ("no gap tall enough for this box anywhere in this margin of the page; set side to the other "
                                   "margin, anchor it on another page, or drop it")
        b["y_top"] = cand
        occ.append((cand - h, cand))
        occ.sort()
    return blocks


def _box_height(sp, width):
    if sp["kind"] == "note":
        return width  # a square icon
    text = TAG_RE.sub("", sp["text"])   # <sub>/<sup> tags take no width in the reader
    return len(wrap(text, width - 3, sp["font_size"])) * sp["font_size"] * 1.5 + 6


def _intersects(rect, rects):
    return any(rect[0] < o[2] and rect[2] > o[0] and rect[1] < o[3] and rect[3] > o[1] for o in rects)


def _summary_annotation(pi, sp, rect, warning=None):
    p = pi.page.number
    top = int(round(pi.H - rect[3]))
    # sorted by the start of its anchor in the page's text, else by the word closest to the box
    offset = sp["offset"] if sp.get("offset") is not None else pi.offset_near(rect)
    ann = {"type": sp["kind"], "color": sp["color"], "comment": sp["text"], "pageLabel": pi.label(),
           "sortIndex": f"{p:05d}|{offset:06d}|{top:05d}",
           "position": {"pageIndex": p, "rects": [[round(v, 2) for v in rect]]}}
    if sp.get("tags"):
        ann["tags"] = list(sp["tags"])
    if sp["kind"] == "text":
        ann["position"]["fontSize"] = sp["font_size"]
        ann["position"]["rotation"] = 0
    if warning:
        ann["layout_warning"] = warning
    if sp.get("occurrences"):
        ann["occurrences"] = sp["occurrences"]
    if sp.get("fitted_from"):
        ann["fitted"] = {"from": sp["fitted_from"], "to": sp["font_size"]}
    if sp.get("as_note"):
        ann["as_note"] = True
    if sp.get("entry"):
        ann["entry"] = sp["entry"]
    if sp.get("placed"):   # where it stands is the entry's own word, not only the layout's (users_stay)
        ann["placed"] = True
    return ann


EDGE_MARGIN = 2.0      # distance between a band in the strip above the first line and the page edge (pt)


def top_strip(pi, occupied, text_lines, x0, x1):
    """The widest free piece of the strip between the page edge and the first text line within x0..x1, beside a logo
    or another figure there: (x0, x1, y_top, y_bottom) in PDF space, or None when nothing useful is free."""
    tops = [r[3] for r in text_lines if r[0] < x1 and r[2] > x0]
    y_top, y_bottom = pi.H - EDGE_MARGIN, (max(tops) if tops else 0.7 * pi.H) + 2.0
    if y_top - y_bottom < 10:
        return None
    blocked = sorted((max(r[0], x0), min(r[2], x1)) for r in occupied
                     if r[1] < y_top and r[3] > y_bottom and r[0] < x1 and r[2] > x0)
    free, at = [], x0
    for a, b in blocked:
        if a - 3 > at:
            free.append((at, a - 3))
        at = max(at, b + 3)
    if x1 > at:
        free.append((at, x1))
    best = max(free, key=lambda f: f[1] - f[0], default=None)
    return (best[0], best[1], y_top, y_bottom) if best and best[1] - best[0] >= 60 else None


def smaller_sizes(sp):
    """Font sizes below the band's own, in steps of 0.5 pt, down to its min_font_size."""
    floor = sp.get("min_font_size", DEFAULTS["band_min_font_size"])
    sizes, f = [], sp["font_size"] - 0.5
    while f > floor:
        sizes.append(f)
        f -= 0.5
    return sizes + ([floor] if floor < sp["font_size"] else [])


def layout_page_summaries(pi, specs, page_obstacles, missed):
    """Lay out one page's summaries and return their annotations.

    Order: explicit rectangles (never moved; overlaps and overflow are reported), then top/bottom bands across the text
    column, then margin boxes and sticky notes beside their anchors. Every placed box joins the obstacle set of the
    following groups. Bands avoid the page's text lines; a band without room even at its smallest font size becomes
    a sticky note beside the column's first text line (top) or its last above the footer (bottom). Margin boxes lie
    outside the text column by construction and avoid the text in the margins; one without room takes the other margin
    of a one-column page, or else becomes a sticky note beside its paragraph.
    """
    p = pi.page.number
    anns, occupied = [], list(page_obstacles)
    icon = NOTE_ICON * pi.page.transformation_matrix.a
    text_lines = pi.text_line_rects()
    # 1. explicit rectangles (top-left origin in the configuration, PDF space here)
    for sp in [s for s in specs if s["rect"]]:
        x0, y0, x1, y1 = sp["rect"]
        rect = [x0, pi.H - y1, x1, pi.H - y0]
        if sp["kind"] == "note":
            rect = [x0, pi.H - y0 - icon, x0 + icon, pi.H - y0]
        warn = "explicit rectangle overlaps a text line, figure or annotation" if _intersects(rect, occupied + text_lines) else None
        if sp["kind"] == "text":
            # Explicit line breaks add lines; count the box padding only once.
            height = sum(_box_height(dict(sp, text=line or " "), x1 - x0) - 6
                         for line in sp["text"].splitlines()) + 6
            if height > y1 - y0 + 1e-6:
                warn = ((warn + "; ") if warn else "") + "text does not fit the explicit rectangle; enlarge it or shorten the text"
        anns.append(_summary_annotation(pi, sp, rect, warn)); occupied.append(rect)
    # 2. bands across the text column
    bx0, bx1 = pi.body_x0, pi.body_x1
    band_notes = []
    for sp in [s for s in specs if not s["rect"] and s["kind"] == "text" and s["place"] in ("top", "bottom")]:
        occ = [(r[1], r[3]) for r in occupied + text_lines if r[0] < bx1 and r[2] > bx0]
        # the footer (page number, running line) is any text line inside the column within 8 % of the page bottom;
        # a bottom band goes between the text and the footer, or, when that gap is too small, beneath the footer
        footer = [r for r in text_lines if r[0] < bx1 and r[2] > bx0 and r[3] < 0.08 * pi.H]
        footer_top = max((r[3] for r in footer), default=0.0)

        def place(h, top=sp["place"] == "top"):
            if top:
                blk = {"y_top": pi.H - BAND_MARGIN, "h": h}
                place_blocks([blk], occ, floor=0.7 * pi.H, ceiling=pi.H - BAND_MARGIN)
                return blk
            blk = {"y_top": max(BAND_MARGIN, footer_top + 3.0) + h, "h": h}
            place_blocks([blk], occ + ([(0.0, footer_top)] if footer else []), floor=BAND_MARGIN, ceiling=0.3 * pi.H)
            if blk.get("layout_warning") and footer:
                below = {"y_top": BAND_MARGIN + h, "h": h}
                place_blocks([below], occ, floor=BAND_MARGIN, ceiling=min(r[1] for r in footer) - 3.0)
                if not below.get("layout_warning"):
                    blk = below
            return blk

        # a top band without room across the column goes into the strip above the first line, beside a logo there
        strip = top_strip(pi, occupied, text_lines, bx0, bx1) if sp["place"] == "top" else None

        def in_strip(v):
            return bool(strip) and _box_height(v, strip[1] - strip[0]) <= strip[2] - strip[3]

        def fits(v):
            return in_strip(v) or not place(_box_height(v, bx1 - bx0)).get("layout_warning")

        if not fits(sp):   # without room at its own font size the band is set smaller, down to min_font_size
            smaller = next((f for f in smaller_sizes(sp) if fits(dict(sp, font_size=f))), None)
            if smaller is None:   # no room even then: a sticky note beside the column's first line, or its last above the footer
                top = sp["place"] == "top"
                lines = [r for r in text_lines if r[0] < bx1 and r[2] > bx0 and r not in footer]
                edge = [bx0, pi.H if top else 0.0, bx1, pi.H if top else 0.0]   # a column without text: the page edge
                ln = (max(lines, key=lambda r: r[3]) if top else min(lines, key=lambda r: r[1])) if lines else edge
                band_notes.append(dict(sp, kind="note", as_note=True,
                                       line=pymupdf.Rect(ln[0], pi.H - ln[3], ln[2], pi.H - ln[1])))
                continue
            sp = dict(sp, font_size=smaller, fitted_from=sp["font_size"])
        h = _box_height(sp, bx1 - bx0)
        blk = place(h)
        rect = [bx0, blk["y_top"] - h, bx1, blk["y_top"]]
        if blk.get("layout_warning"):   # no room across the column, but in the strip above the first line
            hs = _box_height(sp, strip[1] - strip[0])
            rect = [strip[0], strip[2] - hs, strip[1], strip[2]]
        anns.append(_summary_annotation(pi, sp, rect)); occupied.append(rect)
    # 3. margin boxes and sticky notes beside their anchors (a sticky note ignores `place`), and the bands turned
    # into sticky notes beside their lines; text in the margins is occupied space, and in a one-column layout a box
    # takes the other margin when the text in its own would move it much farther from its paragraph. A margin box without room takes the other margin of a
    # one-column page (side auto), and without room there either becomes a sticky note beside its paragraph.
    margin_text = pi.margin_text_rects()
    entries = []                                      # (summary, the first line of its anchor)
    for sp in [s for s in specs if not s["rect"] and (s["kind"] == "note" or s["place"] == "margin")] + band_notes:
        r = sp.get("line")
        if r is None:
            occ = sp.get("occurrence")
            ws = pi.match(sp["anchor"], occ or 1)
            if not ws:
                entry = {"kind": "summary", "page": p + 1, "anchor": sp["anchor"]}
                if occ:
                    n = pi.count(sp["anchor"])
                    if n:
                        entry["reason"] = f"occurrence {occ} requested but the anchor occurs {n} time(s) on the page"
                missed.append(entry); continue
            n = max(pi.count(sp["anchor"]), pi.count(spell(ws)))
            if n > 1 and not occ:                     # the box sits beside the first occurrence
                sp["occurrences"] = n
            sp["offset"] = pi.offset(ws[0])
            r = pi.line_rects(ws)[0]
        entries.append((sp, r))

    def away(x0, x1, y_top, sp):
        """How far from its paragraph the text in a margin moves a box; as good as endless without room for it."""
        blk = {"y_top": y_top, "h": _box_height(sp, x1 - x0)}
        place_blocks([blk], [(r[1], r[3]) for r in margin_text if r[0] < x1 and r[2] > x0], floor=28.0, ceiling=pi.H - 20.0)
        return 1e6 if blk.get("layout_warning") else abs(blk["y_top"] - y_top)

    def lay(ways):
        """Each entry laid out as `ways` says ("own" margin, the "other" one, or a "note"): [(entry index, summary,
        rect, warning)] in the order they are placed. Only a box of side auto on a one-column page has another margin."""
        groups = {}
        for i, ((sp, r), way) in enumerate(zip(entries, ways)):
            if way == "note":
                sp = dict(sp, kind="note", as_note=True)
            mx0, mx1 = pi.margin_box(r, sp["side"])
            y_top = pi.H - r.y0 + 1
            if sp["side"] == "auto" and not pi.two_col and sp["kind"] != "note":
                ox0, ox1 = pi.margin_box(r, "right" if mx0 < pi.W / 2 else "left")
                if away(mx0, mx1, y_top, sp) > away(ox0, ox1, y_top, sp) + 40:
                    mx0, mx1, ox0, ox1 = ox0, ox1, mx0, mx1
                if way == "other":
                    mx0, mx1 = ox0, ox1
            if sp["kind"] == "note":  # the icon hugs the text column
                if mx0 < pi.W / 2:
                    mx1 = max(4.0 + icon, pi.body_x0 - 4)
                    mx0 = mx1 - icon
                else:
                    mx0 = min(pi.W - 4 - icon, pi.body_x1 + 4)
                    mx1 = mx0 + icon
            groups.setdefault((mx0, mx1), []).append(({"y_top": y_top, "h": _box_height(sp, mx1 - mx0)}, sp, i))
        placed, taken = [], list(occupied)
        for (mx0, mx1), items in groups.items():
            occ = [(r[1], r[3]) for r in taken + margin_text if r[0] < mx1 and r[2] > mx0]
            place_blocks([b for b, _, _ in items], occ, floor=28.0, ceiling=pi.H - 20.0)
            # a margin narrower than the narrowest box: the box reaches into the text column
            narrow = mx0 < pi.body_x1 - 1 and mx1 > pi.body_x0 + 1
            for b, sp, i in items:
                rect = [mx0, b["y_top"] - b["h"], mx1, b["y_top"]]
                warn = b.get("layout_warning") or (f"the margin beside this paragraph is narrower than {MIN_BOX_WIDTH:.0f} pt and the "
                                                   "box covers the text; use place: top or bottom, or drop the note" if narrow else None)
                placed.append((i, sp, rect, warn)); taken.append(rect)
        return placed

    # the highest margin box without room goes elsewhere, one at a time, until every box has room or is a sticky note
    ways = ["own"] * len(entries)
    while True:
        placed = lay(ways)
        stuck = [(rect[3], i) for i, sp, rect, warn in placed if warn and sp["kind"] == "text"]
        if not stuck:
            break
        i = max(stuck)[1]
        ways[i] = "other" if ways[i] == "own" else "note"
    for _, sp, rect, warn in placed:
        anns.append(_summary_annotation(pi, sp, rect, warn)); occupied.append(rect)
    return anns


def build(cfg, obstacles=None):
    """Convert the configuration into annotation objects with PDF-space coordinates and render preview PNGs.

    `obstacles` maps a page index to rectangles already occupied by other annotations (see
    existing_obstacles); margin boxes are laid out around them and around the page's figures.
    """
    normalize_config(cfg)
    doc = pymupdf.open(cfg["pdf"])
    # the column extents only matter for margin notes; without them only the highlighted pages are read
    bounds = column_bounds(doc) if cfg.get("summaries") else None
    idx = {}
    def page_index(p):
        if p not in idx:
            idx[p] = PageIndex(doc[p], bounds)
        return idx[p]

    fs = float(cfg["font_size"])
    out, missed = [], []
    sentences = words = None

    def text_of(pi, ws):
        """The words of a highlight as the paper has them: one broken at the end of a line whole, with the hyphens the paper
        writes elsewhere."""
        nonlocal words
        if words is None:
            words = compounds(r["text"] for r in listed().values())
        return spell(ws, words | compounds(w[4] for w in pi.words))

    def listed():
        """The sentences of the listing by id, or {} without one that is the PDF's."""
        nonlocal sentences
        if sentences is None:
            try:
                sentences = _load_sentences(cfg)
            except (KeyError, ValueError, TypeError, OSError):
                return {}
        return sentences

    def resolve(item, kind):
        """Fill page, text/anchor and occurrence of an entry that names sentence ids; None (and a missed entry) on failure."""
        nonlocal sentences
        if "id" not in item and "ids" not in item:
            return item
        try:
            if sentences is None:
                sentences = _load_sentences(cfg)
            ids = [int(item["id"])] if "id" in item else list(range(int(item["ids"][0]), int(item["ids"][1]) + 1))
            recs = [sentences[i] for i in ids if i in sentences]
            if len(recs) != len(ids) or not ids:
                raise KeyError("unknown sentence id " + ", ".join(str(i) for i in ids if i not in sentences))
            first, broken = recs[0]["page"], [r for r in recs if r.get("parts")]
            if len(broken) > 1:
                raise ValueError(f"sentences {broken[0]['id']} and {broken[1]['id']} both run over a break; highlight the sentences one by one")
            broken = broken[0] if broken else None
            column = bool(broken and broken.get("column"))
            if {r["page"] for r in recs} - {first, first + (broken is not None and not column)}:
                raise KeyError("ids span more than one page")
            if broken:   # over the page break. A highlight has the words of both pages, a note stands beside the first ones
                at = recs.index(broken)
                parts = [" ".join([r["text"] for r in recs[:at]] + broken["parts"][:1]), " ".join(broken["parts"][1:] + [r["text"] for r in recs[at + 1:]])]
                here = page_index(first - 1)
                if not over_break(here, here if column else page_index(first), parts, broken.get("lines")):
                    raise ValueError(f"the words of {ids[0]}–{ids[-1]} do not stand together on page{f' {first}' if column else f's {first} and {first + 1}'}; "
                                     "highlight the sentences one by one")
                return dict(item, page=first, text=" ".join(r["text"] for r in recs), parts=parts, lines=broken.get("lines"), column=column) if kind == "highlight" else \
                    dict(item, page=first, **before_break(here, parts, broken.get("lines")))
            text = " ".join(r["text"] for r in recs)
            matches = page_index(recs[0]["page"] - 1).count(text)
            if not matches:   # spelled a little otherwise on the page (a sign that is missing there): where its citation leads
                near, ratio = page_index(first - 1).closest(text) if len(recs) == 1 else (None, 0.0)
                if near and ratio >= SENTENCE_SIMILARITY and page_index(first - 1).count(spell(near)) == 1:
                    return dict(item, **{"page": first, "text" if kind == "highlight" else "anchor": spell(near)})
                raise ValueError(_unmatched_ids(page_index(recs[0]["page"] - 1), ids, recs))
            if not item.get("occurrence") and matches > 1 and (len(recs) != 1 or matches != recs[0]["same_text_count"]):
                raise ValueError(f"ambiguous sentence id: {matches} passages match; set occurrence explicitly after checking the page")
            if len(recs) > 1:   # the matched span must start and end where the first and the last sentence stand
                pg = page_index(recs[0]["page"] - 1)

                def own(rec):
                    return pg.match(rec["text"], rec["occurrence"]) if pg.count(rec["text"]) == rec["same_text_count"] else None
                start, end = own(recs[0]), own(recs[-1])
                at = pg.match(text, int(item.get("occurrence") or 1))
                if not start or not end or not at or start[0] != at[0] or end[-1] != at[-1]:
                    raise ValueError(f"sentences {ids[0]}–{ids[-1]} do not run from sentence {ids[0]} to sentence {ids[-1]} at their own "
                                     "places on the page (text between them was left out of the extraction, or the text repeats); "
                                     "highlight them one by one or use page and text")
        except (KeyError, ValueError, TypeError, FileNotFoundError) as e:
            missed.append({"kind": kind, "id": item.get("id", item.get("ids")), "reason": str(e).strip("'")})
            return None
        fields = {"page": recs[0]["page"], "text" if kind == "highlight" else "anchor": text}
        if len(recs) == 1 and not item.get("occurrence"):
            fields["occurrence"] = recs[0]["occurrence"]
        return dict(item, **fields)

    def before_break(page, parts, lines):
        """The anchor of a note to a sentence over the page break: its words on the first page."""
        places, at = page.places(parts[0]), beside_break(page, parts[0], (lines or [None])[0])
        return {"anchor": parts[0], "occurrence": places.index(at) + 1 if at in places else 1}

    def listed_parts(page, text):
        """The pieces (parts, lines, column) of the words an entry gives instead of an id, when they are of a sentence over a
        break and stand on both sides of it: the sentence, a part of it, or its first and last words."""
        ends = [norm_str(s) for s in SPAN_SEP.split(text) if norm_str(s)]
        for r in listed().values() if len(ends) in (1, 2) else ():
            if not r.get("parts") or r["page"] != page:
                continue
            half, whole = len(norm_str(r["parts"][0])), "".join(norm_str(s) for s in r["parts"])
            start = whole.find(ends[0])
            end = whole.find(ends[-1], start + (len(ends[0]) if len(ends) == 2 else 0)) + len(ends[-1])
            if 0 <= start < half < end and end - start >= sum(map(len, ends)):
                return [cut_after(r["parts"][0], start)[1].strip(), cut_after(r["parts"][1], end - half)[0].strip()], r.get("lines"), bool(r.get("column"))
        return None, None, False

    for h in cfg.get("highlights", []):
        h = resolve(h, "highlight")
        if h is None:
            continue
        p = int(h["page"]) - 1
        if not 0 <= p < len(doc):
            missed.append({"kind": "highlight", "page": p + 1, "text": str(h.get("text", ""))[:60],
                           "reason": f"page {p + 1} is outside the document ({len(doc)} pages)"})
            continue
        if doc[p].rotation % 360:
            missed.append({"kind": "highlight", "page": p + 1, "text": h["text"][:60], "reason": ROTATED_PAGE})
            continue
        pi = page_index(p)
        occ = int(h.get("occurrence") or 0) or None   # 1-based; None: the first occurrence, ambiguity is reported
        ws, reason, snapped, both, next_ws = pi.match(h["text"], occ or 1), None, None, None, None
        if not ws:
            parts, lines, column = (h["parts"], h["lines"], h["column"]) if h.get("parts") else listed_parts(p + 1, h["text"])
            if parts and (column or (p + 1 < len(doc) and not doc[p + 1].rotation % 360)):
                both = over_break(pi, pi if column else page_index(p + 1), parts, lines)
            if both:
                ws, next_ws = (both[0] + both[1], None) if column else both
        if not ws:
            parts = [s for s in SPAN_SEP.split(h["text"]) if s]
            if len(parts) == 2:                      # "first words … last words" selects the span between the anchors
                ws, reason = pi.match_range(parts[0], parts[1], occurrence=occ)
            elif len(parts) > 2:
                reason = "more than one ellipsis in the phrase"
            if not ws and not reason and occ:
                n = pi.count(h["text"])
                if n:
                    reason = f"occurrence {occ} requested but the phrase occurs {n} time(s) on the page"
        if not ws:
            entry = {"kind": "highlight", "page": p + 1, "text": h["text"][:60]}
            if reason:
                entry["reason"] = reason
            best_ws, best_r, best_p = None, 0.0, p
            for q in (p, p - 1, p + 1):
                if 0 <= q < len(doc):
                    cand, r2 = page_index(q).closest(h["text"])
                    if cand and r2 > best_r:
                        best_ws, best_r, best_p = cand, r2, q
            if best_ws:
                entry["similarity"] = round(best_r, 2)
                entry["closest"] = spell(best_ws)[:300]
                if best_p != p:
                    entry["hint"] = f"the closest passage is on page {best_p + 1}"
                elif cfg.get("snap") and not occ and best_r >= 0.95:
                    ws, snapped = best_ws, round(best_r, 2)
            if not ws:
                missed.append(entry); continue
        rects = pi.position_rects(ws)
        top = max(0, int(round(pi.H - rects[0][3])))
        # colour precedence: explicit "color", then named "level" (resolved through cfg["levels"]), then legacy core/other;
        # written in lower case, the only form Zotero takes
        color = zotero_color(h.get("color") or cfg.get("levels", {}).get(h.get("level", ""), None) or
                             (cfg["core_color"] if h.get("core") else cfg["other_color"]))
        ann = {"type": h.get("type", "highlight") if h.get("type") in ("highlight", "underline") else "highlight",
               "color": color, "text": text_of(pi, ws), "comment": h.get("comment", ""), "pageLabel": pi.label(),
               "sortIndex": f"{p:05d}|{pi.offset(ws[0]):06d}|{top:05d}", "position": {"pageIndex": p, "rects": rects}}
        if next_ws:   # as Zotero keeps a passage selected over a page break
            ann["position"]["nextPageRects"] = page_index(p + 1).position_rects(next_ws)
            ann["text"] = over_line(ann["text"], text_of(page_index(p + 1), next_ws), words)
        printed = " ".join(w[4] for w in ws)   # as versions before stored it
        if not next_ws and printed != ann["text"]:
            ann["printed"] = printed
        if _item_tags(cfg, h):
            ann["tags"] = _item_tags(cfg, h)
        if snapped:
            ann["snapped"] = snapped
        n = 0 if both else max(pi.count(ann["text"]), pi.count(h["text"]))
        if n > 1:
            ann["repeated"] = True                # which of them it is, only its place says (is_repeated)
        if n > 1 and not occ:                     # the first occurrence was highlighted without being asked for
            ann["occurrences"] = n
        out.append(ann)
    # regions: image annotations framing a figure or table found by its label, or a rectangle given on a page; what
    # they cover is occupied space for the margin notes of their page
    figures, region_rects = None, {}
    for r in cfg.get("regions") or []:
        if not isinstance(r, dict):
            continue
        entry = dict({k: r[k] for k in ("figure", "table", "page", "rect") if k in r}, kind="region")
        label = None
        if "rect" in r:
            p = int(r["page"]) - 1
            if not 0 <= p < len(doc):
                missed.append(dict(entry, reason=f"the PDF has no page {p + 1}"))
                continue
            x0, y0, x1, y1 = (float(v) for v in r["rect"])
            if x0 < 0 or y0 < 0 or x1 > doc[p].rect.width or y1 > doc[p].rect.height:
                missed.append(dict(entry, reason="rect reaches outside the page"))
                continue
        else:
            want = figure_label(r.get("figure") or r.get("table"))
            label = f"{'Table' if want[0] == 'table' else 'Figure'} {want[1]}"
            if figures is None:
                figures = find_figures(doc)
            hits = [f for f in figures if (f["kind"], f["number"]) == want and (not r.get("page") or f["page"] == int(r["page"]))]
            pages = sorted({f["page"] for f in hits})
            if len(hits) != 1:
                missed.append(dict(entry, reason=(f"{label} not found" + (f" on page {r['page']}" if r.get("page") else "") if not hits
                                                  else f"{label} found on pages {', '.join(map(str, pages))}: give page" if len(pages) > 1
                                                  else f"{label} found more than once on page {pages[0]}: give page and rect")))
                continue
            p = hits[0]["page"] - 1
            x0, y0, x1, y1 = hits[0]["rect"]
        if doc[p].rotation % 360:
            missed.append(dict(entry, reason=ROTATED_PAGE))
            continue
        pi = page_index(p)
        rect = [round(x0, 2), round(pi.H - y1, 2), round(x1, 2), round(pi.H - y0, 2)]
        ann = {"type": "image", "color": zotero_color(r.get("color") or cfg["other_color"]), "comment": r.get("comment", ""),
               "pageLabel": pi.label(), "sortIndex": f"{p:05d}|{pi.offset_near(rect):06d}|{int(round(pi.H - rect[3])):05d}",
               "position": {"pageIndex": p, "rects": [rect]}}
        if label:
            ann["label"] = label
        if _item_tags(cfg, r):
            ann["tags"] = _item_tags(cfg, r)
        out.append(ann)
        region_rects.setdefault(p, []).append(rect)
    page_sizes = [(pg.rect.width, pg.rect.height, pg.transformation_matrix.a) for pg in doc] if cfg.get("summaries") else []
    specs, entries = [], collections.Counter()
    for s in cfg.get("summaries", []):
        s = resolve(s, "summary") if isinstance(s, dict) else s
        if s is None:
            continue
        try:
            sp = normalise_summary(s, cfg, page_sizes)
            # which entry of the configuration it is, whatever its words and its place: the sentence it belongs to (written_as)
            which = _fingerprint("summary", sp["page"], sp["place"], " ".join((sp["anchor"] or "").split())[:120], sp["occurrence"])
            entries[which] += 1
            sp["entry"] = which if entries[which] == 1 else f"{which}#{entries[which]}"
            if sp["anchor"] and not doc[sp["page"]].rotation % 360 and not page_index(sp["page"]).places(sp["anchor"]):
                parts, lines, _ = listed_parts(sp["page"] + 1, sp["anchor"])
                sp.update(before_break(page_index(sp["page"]), parts, lines) if parts else {})
            specs.append(sp)
        except ValueError as e:
            item = s if isinstance(s, dict) else {}
            missed.append({"kind": "summary", "page": item.get("page"), "anchor": item.get("anchor"), "reason": str(e)})
    by_page = {}
    for sp in specs:
        by_page.setdefault(sp["page"], []).append(sp)
    for p, page_specs in by_page.items():
        if doc[p].rotation % 360:
            missed.extend({"kind": "summary", "page": p + 1, "anchor": sp["anchor"], "reason": ROTATED_PAGE} for sp in page_specs)
            continue
        pi = page_index(p)
        # existing annotations (in PDF user space) and figures are occupied space for every summary on the page
        to_layout = ~user_space_matrix(doc[p])
        page_obstacles = ([transform_rect(r, to_layout) for r in (obstacles or {}).get(p, [])] + page_figure_rects(doc[p])
                          + region_rects.get(p, []))
        out.extend(layout_page_summaries(pi, page_specs, page_obstacles, missed))
    for a in out:   # soft hyphens and zero-width spaces copied from the PDF into a comment are left out
        if a.get("comment"):
            a["comment"] = INVISIBLE_RE.sub("", a["comment"])
    os.makedirs(cfg["out_dir"], exist_ok=True)
    for pg in cfg["preview_pages"]:
        p = int(pg) - 1
        if p < 0 or p >= len(doc):
            continue
        page = doc[p]; H = page.rect.height
        shape = page.new_shape()
        for a in out:
            rects = page_rects(a["position"]).get(p)
            if not rects:
                continue
            rgb = tuple(int(a["color"][i:i + 2], 16) / 255 for i in (1, 3, 5))
            if a["type"] == "highlight":
                for x0, y0, x1, y1 in rects:
                    shape.draw_rect(pymupdf.Rect(x0, H - y1, x1, H - y0))
                shape.finish(color=None, fill=rgb, fill_opacity=0.45)
            elif a["type"] == "underline":
                for x0, y0, x1, y1 in rects:
                    shape.draw_line(pymupdf.Point(x0, H - y0 + 1), pymupdf.Point(x1, H - y0 + 1))
                shape.finish(color=rgb, width=1.2)
            elif a["type"] == "note":
                x0, y0, x1, y1 = rects[0]
                shape.draw_rect(pymupdf.Rect(x0, H - y1, x1, H - y0)); shape.finish(color=rgb, fill=rgb, fill_opacity=0.6)
            else:
                x0, y0, x1, y1 = rects[0]
                afs = float(a["position"].get("fontSize", fs)); aline_h = afs * 1.5
                fr = pymupdf.Rect(x0, H - y1, x1, H - y0)
                shape.draw_rect(fr); shape.finish(color=(0.8, 0.8, 0.9), width=0.3)
                for i, ln in enumerate(wrap(a["comment"], (x1 - x0) - 3, afs)):
                    shape.insert_text(pymupdf.Point(fr.x0 + 1.5, fr.y0 + (i + 1) * aline_h), ln,
                                      fontsize=afs, fontname="china-s", color=rgb)
        shape.commit()
        page.get_pixmap(dpi=90).save(os.path.join(cfg["out_dir"], f"preview_p{p + 1}.png"))
    transforms = {}
    for a in out:   # Zotero stores positions in PDF user space
        pos = a["position"]
        p = pos["pageIndex"]
        if p not in transforms:
            transforms[p] = user_space_matrix(doc[p])
        matrix = transforms[p]
        pos["rects"] = [transform_rect(r, matrix) for r in pos["rects"]]
        if pos.get("nextPageRects"):
            pos["nextPageRects"] = [transform_rect(r, user_space_matrix(doc[p + 1])) for r in pos["nextPageRects"]]
        if "fontSize" in pos and matrix.a != 1:
            pos["fontSize"] *= matrix.a
    doc.close()  # the document is never saved; the PDF file remains unchanged
    return out, missed


CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
FUNCTION_WORDS = set("a an the of to and or in on at by for with from as is are was were be been has have had it its that this "
                     "which than into via per".split())
KANA_RE = re.compile(r"[\u3040-\u30ff]")
CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
# a number's words for thousand, million and billion in a comment in German, French, Spanish, Portuguese or Russian,
# which _local_numbers reads as the English ones
LOCAL_SCALES = (("billion", r"mil\s+millones|mil\s+milh(?:ões|oes)|mrd\.?|milliard(?:en|e|s)?|bilh(?:ões|ão|oes|ao)|млрд\.?|миллиард(?:ов|а)?"),
                ("million", r"mio\.?|million(?:en|s)?|millones|millón|milh(?:ões|ão|oes|ao)|млн\.?|миллион(?:ов|а)?"),
                ("thousand", r"tsd\.?|tausend|mille|mil|тыс\.?|тысяч[аи]?"))
LOCAL_NUMBER_RE = re.compile(r"(?<![^\W\d_])(\d(?:[\d.,\u00a0\u202f\u2009]| (?=\d{3}(?!\d)))*\d|\d)(?:\s*("
                             + "|".join(f"(?:{p})" for _, p in LOCAL_SCALES)
                             + r")(?![^\W\d_]))?", re.I)
INVISIBLE_RE = re.compile("[\u00ad\u200b]")   # soft hyphen, zero-width space
SCRIPT_CHARS_RE = re.compile("[\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207a\u207b\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089\u208a\u208b]+")   # superscript and subscript digits and signs
MAGNITUDES = {"K": "thousand", "M": "million", "B": "billion"}
# the Chinese magnitudes, as Traditional Chinese and Japanese write them as well (萬, 億), and the Korean ones
CJK_SCALES = {"千": 3, "万": 4, "萬": 4, "亿": 8, "億": 8, "百万": 6, "百萬": 6, "千万": 7, "千萬": 7, "十亿": 9, "十億": 9,
              "百亿": 10, "百億": 10, "千亿": 11, "千億": 11, "万亿": 12, "萬億": 12,
              "천": 3, "만": 4, "백만": 6, "천만": 7, "억": 8, "십억": 9, "백억": 10, "천억": 11, "조": 12}
NUMBER_SCALES = dict(CJK_SCALES, k=3, thousand=3, million=6, billion=9, trillion=12)
SCALE_WORD = "thousand|million|billion|trillion"
CJK_SCALE = "|".join(sorted(CJK_SCALES, key=len, reverse=True))
CJK_PART = rf"(\d+(?:\.\d+)?)\s*({CJK_SCALE})"
CJK_COMPOUND_RE = re.compile(rf"(?<![\d.]){CJK_PART}(?:\s*{CJK_PART})+")


def _compounds(s):
    """A number written in parts of falling magnitude as one number, their sum: 3억 5천만 and 3億5000万 are 350000000,
    1万2千 is 12000."""
    def join(m):
        parts = re.findall(CJK_PART, m[0])
        exps = [CJK_SCALES[u] for _, u in parts]
        if any(a <= b for a, b in zip(exps, exps[1:])):
            return m[0]
        total = sum(Decimal(v).scaleb(e) for (v, _), e in zip(parts, exps))
        return format(total.normalize(), "f")
    return CJK_COMPOUND_RE.sub(join, s)
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(?P<value>[+−-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
    r"(?:[eE][+-]?\d+)?)"
    rf"(?:\s*(?P<scale>{CJK_SCALE}|(?:[kK]|{SCALE_WORD})(?![A-Za-z])))?"
    r"(?:\s*(?P<percent>[%％]))?"
    r"(?:\s*-?\s*(?P<unit>[kmgt]i?b|[numμ]?s|[kmg]?hz|毫秒|微秒|纳秒|秒)(?![A-Za-z]))?"
    r"(?![A-Za-z0-9_]|\.\d|,\d)"
)


def _local_numbers(s, written):
    """Numbers written as German, French, Spanish, Portuguese or Russian write them, as English writes them: a period or a
    thin space before three digits groups them, a single comma is the decimal one (1.500.000 and 1,5 Mio. -> 1500000 and
    1.5 million). `written` receives each changed one as written."""
    def local(m):
        number = re.sub(r"[.\u00a0\u202f\u2009 ](?=\d{3}(?!\d))", "", m[1])
        number = number.replace(",", ".") if number.count(",") == 1 else number.replace(",", "")
        word = next((w for w, p in LOCAL_SCALES if m[2] and re.fullmatch(p, m[2], flags=re.I)), None)
        new = number + (" " + word if word else "")
        if new != m[0]:
            written.setdefault(new, m[0])
        return new
    # a plain space before three digits groups them too, as French writes a number by hand (14 000)
    return LOCAL_NUMBER_RE.sub(local, s)


def _term_words(s):
    """The words of a comment in a Latin-script language that are terms, lower-cased: acronyms (DPO), CamelCase (PbRL), and
    words with digits or Greek letters (y1, πSFT); its other words are its language's own."""
    return {w.lower() for w in re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", s))
            if (len(w) >= 2 and w.isupper()) or re.search(r"[a-zß-ÿ][A-ZÀ-Þ]", w) or re.search(r"[\d\u0370-\u03ff]", w)}


def _tokens(s, origin=None, local=False, letters=False):
    """Latin words (3+ characters) and numbers, lower-cased; hyphenation across lines is joined first,
    and both the joined form and its two halves count as terms. `origin`, when given, receives each number's
    text as written (1.75E+11 -> "1750 亿"). `local`: numbers read as a comment in German, French, Spanish, Portuguese or
    Russian writes them (_local_numbers); `letters`: words of any letters (ermöglicht), not only Latin ones without
    accents."""
    written = {}   # what a number read another way was written as, for `origin`
    if local:
        s = _local_numbers(s, written)
    # compatibility forms: mathematical italic letters (𝑜𝑢𝑡) and superscript digits (10⁻⁶) become plain characters
    # (a full-width comma stays a separator: "2.1%，3" is not one number)
    s = unicodedata.normalize("NFKC", "".join(LIG.get(c, c) for c in s).replace("，", "， "))
    # PDF text carries soft hyphens and zero-width spaces ("MP-­1") and Unicode hyphens; the comment has plain ones
    s = re.sub("[‐‑‒]", "-", INVISIBLE_RE.sub("", s))
    s = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", s)                 # 20th -> 20
    s = re.sub(r"(\d)\s?[x×](?![A-Za-z0-9])", r"\1 ", s)            # 2-3x -> 2-3 (a factor, "2–3 倍")
    # a magnitude as a capital suffix is the number with its word, read before the case is lowered: 6B is 6 billion (60 亿),
    # 1.5M is 1.5 million (150 万); not inside a name (Llama-7B). `written` keeps each one as written, for `origin`
    def magnitude(m):
        words = f"{m[1]} {MAGNITUDES[m[2]]}"
        written.setdefault(words, m[0])
        return words
    s = re.sub(r"(?<![A-Za-z0-9_.\-])(\d+(?:\.\d+)?)([KMB])(?![A-Za-z0-9])", magnitude, s)
    toks = set()
    for m in re.finditer(r"([^\W\d_]+)-\s+([^\W\d_]{2,})" if letters else r"([A-Za-z]+)-\s+([A-Za-z]{2,})", s):
        toks.update(part.lower() for part in m.groups() if len(part) >= 3)
    s = re.sub(r"(\d)-\s+([^\W\d_])", r"\1 \2", s)   # a number the line end broke off its word: 152- layer, 152 层
    s = re.sub(r"(\w)-\s+(\w)", r"\1\2", s).lower()
    # Keep version-bearing names intact even when their numeric parts are decimals.
    toks.update(t for t in re.findall(r"(?<![^\W_])[^\W\d_][^\W_]*(?:[-_.][^\W_]+)+" if letters else r"(?<![a-z0-9])[a-z][a-z0-9]*(?:[-_.][a-z0-9]+)+", s)
                if any(c.isdigit() for c in t))
    def number_token(match):
        # Decimal tuple scaling is exact, including values beyond the default precision.
        number = Decimal(match["value"].replace(",", "").replace("−", "-"))
        sign, digits, exponent = number.as_tuple()
        # the Chinese magnitudes, as Traditional Chinese and Japanese write them as well (萬, 億), and the Korean ones
        exponent += NUMBER_SCALES.get(match["scale"], 0)
        digits = list(digits)
        while digits and digits[-1] == 0:
            digits.pop()
            exponent += 1
        value = str(Decimal((sign, digits, exponent))) if digits else "0"
        # Keep units on their quantities; spaces must not hide a unit change.
        unit = {"毫秒": "ms", "微秒": "us", "纳秒": "ns", "秒": "s", "μs": "us"}.get(match["unit"], match["unit"])
        token = value + ("%" if match["percent"] else "") + (" " + unit if unit else "")
        toks.add(token)
        if origin is not None:
            text = match[0].strip()
            words = max((w for w in written if text.startswith(w)), key=len, default=None)
            origin.setdefault(token, written[words] + text[len(words):] if words else text)
        return " "
    s = NUMBER_RE.sub(number_token, s)
    for t in re.findall(r"[^\W_]+(?:\.[0-9]+)?" if letters else r"[a-z0-9]+(?:\.[0-9]+)?", s):
        if len(t) >= 3 or any(c.isdigit() for c in t):
            toks.add(t)
    return toks


def _stem(w):
    """A word without its plural ending: queries -> query, boxes -> box, kernels -> kernel."""
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("sses", "shes", "ches", "xes", "zes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _covered(tok, text_tokens, text_words=(), acronyms=(), prefix=True):
    """Numbers and digit-bearing names require exact matches; words allow inflections, and an abbreviation (one of
    `acronyms`) is covered by the words it abbreviates (FNO: Fourier neural operator). `prefix`: a three-letter word may
    abbreviate a longer word of the text (dim: dimension; not a name in capitals, SAM for sampling)."""
    if any(c.isdigit() for c in tok):   # or a name the text has words joined to: ResNet-50 of ResNet-50-based, GPT-3.5 of GPT-3.5-turbo
        return tok in text_tokens or (any(c.isalpha() for c in tok)
                                      and any(u.startswith(tok + "-") and u[len(tok):].replace("-", "").isalpha() for u in text_tokens))
    if tok in text_tokens or tok + "s" in text_tokens or tok + "es" in text_tokens or tok.rstrip("s") in text_tokens:
        return True
    if any(_stem(tok) == _stem(u) for u in text_tokens):
        return True
    if len(tok) >= 7 and tok.endswith("ing") and tok[:-3] + "e" in text_tokens:   # finetuning: finetune
        return True
    if any(len(tok) >= 4 and (u.startswith(tok) or tok.startswith(u)) and min(len(u), len(tok)) >= 4 for u in text_tokens):
        return True
    # a three-letter abbreviation of a word of the text (dim: dimension), or a word the extraction joined to the number of
    # a footnote (API3)
    if len(tok) == 3 and any(u.startswith(tok) and ((prefix and len(u) >= 6) or u[3:].isdigit()) for u in text_tokens):
        return True
    if tok not in acronyms:
        return False
    letters = acronyms[tok] if isinstance(acronyms, dict) else tok[:-1] if tok.endswith("s") and len(tok) > 3 else tok
    initials = "".join(w[0] for w in text_words).lower()
    if letters in initials:
        return True
    # one word more among the words it abbreviates (ReLU: rectified linear hidden units), for three letters or more
    n = len(letters)
    for i in range(len(initials) - n):
        window = initials[i:i + n + 1]
        rest = iter(window)
        if n >= 3 and window[0] == letters[0] and window[-1] == letters[-1] and all(c in rest for c in letters):
            return True
    return False


NUMBER_WORDS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                        "seventeen eighteen nineteen twenty".split(), range(21)),
                    thirty=30, forty=40, fifty=50, sixty=60, seventy=70, eighty=80, ninety=90)
NUMBER_WORD_RE = re.compile(r"\b(" + "|".join(NUMBER_WORDS) + r")(?:e?s)?\b", re.I)   # threes, sixes: the digit
# numbers written out in several words: two hundred and fifty, a hundred, twenty-one (_spelled_numbers reads the others)
_ONES = "one|two|three|four|five|six|seven|eight|nine"
_SMALL = rf"(?:(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:{_ONES}))?|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|{_ONES})"
SPELLED_RE = re.compile(rf"\b(?:(?P<hundreds>an?|{_SMALL})[- ]hundred(?:(?:[- ]and)?[- ](?P<rest>{_SMALL}))?|(?P<small>(?:twen|thir|for|fif|six|seven|eigh|nine)ty[- ](?:{_ONES})))\b", re.I)
ORDINALS = dict(zip("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth "
                    "seventeenth eighteenth nineteenth twentieth".split(), range(1, 21)), thirtieth=30, fortieth=40, fiftieth=50, hundredth=100, thousandth=1000)
ORDINAL_RE = re.compile(rf"\b(?:(?P<tens>twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[- ])?(?P<ordinal>{'|'.join(ORDINALS)})\b", re.I)
_COUNT = rf"(?P<count>an?|\d+|{_SMALL})"
SHARE_RE = re.compile(rf"\b(?:(?P<whole>\d+|{_SMALL})[- ]and[- ])?(?:{_COUNT}[- ])?(?P<part>hal(?:f|ves|ved|ving)|quarters?|(?:{'|'.join(o for o in ORDINALS if o not in ('first', 'second'))})s?)\b", re.I)
OUT_OF_RE = re.compile(rf"\b{_COUNT}\s+(?:in|out\s+of)\s+(?:every\s+)?(?P<of>\d+|{_SMALL})\b", re.I)
TIMES_RE = re.compile(rf"\b(?:(?P<n>\d+|{_SMALL})[- ]?fold|(?P<word>twice|doubl(?:e[ds]?|ing)|two-?fold|thrice|tripl(?:e[ds]?|ing)|quadrupl(?:e[ds]?|ing)))\b", re.I)
MANY_RE = re.compile(rf"\b{_COUNT}\s+(?P<what>dozen|orders?\s+of\s+magnitude)\b", re.I)


def _word_value(word):
    """The number a word or two stand for: a, seven, forty-two, 12."""
    if word.isdigit():
        return int(word)
    return 1 if word.lower() in ("a", "an") else sum(NUMBER_WORDS[w] for w in re.split(r"[- ]", word.lower()))


def _shares(count, of):
    """A share as a translation may write it: 2/3, 0.67, 67%, 66.7%."""
    if not of:
        return []
    value = Decimal(count) / Decimal(of)
    digits = lambda v: format(v.normalize(), "f")
    return ([f"{count} / {of}"] + [digits(round(value, n)) for n in (1, 2, 3, 4) if round(value, n)]
            + [digits(round(value * 100, n)) + "%" for n in (0, 1, 2) if round(value * 100, n)])


def _powers(text):
    """The numbers of a sentence as powers and without them: 1e-4 as 10-4, 1.2 × 10^6 (whose text may be 1.2 × 106) as
    1200000, 64 × 64 × 64 as 643 (64³)."""
    out = []
    for m in re.finditer(r"(?<![\w.])\d+(?:\.\d+)?[eE]([+−-]?)0*(\d{1,2})(?!\w)", text):
        out += [f"10{'-' if m[1] in ('-', '−') else ''}{m[2]}", f"10 {m[2]}"]
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)\s*[×x·]\s*10\s?\^?\s?([−-]?)(\d{1,2})(?![\d.,]*\d)", text):
        out.append(format(Decimal(m[1]).scaleb(-int(m[3]) if m[2] else int(m[3])), "f"))
    for m in re.finditer(r"(?<![\w.])(\d+)((?:\s*[×x]\s*\1(?![\d.]))+)", text):
        out.append(m[1] + str(1 + len(re.findall(r"[×x]", m[2]))))
    return out


def _spelled_numbers(text):
    """What the numbers written out in a sentence may be as digits in its translation: shares (two thirds, a quarter, half, one
    in five), ordinals (the fifth), factors (twice, tenfold, an order of magnitude) and dozens."""
    out = []
    for m in SHARE_RE.finditer(text):
        part = m["part"].lower()
        of = 2 if part.startswith("hal") else 4 if part.startswith("quarter") else ORDINALS[part[:-1] if part.endswith("s") else part]
        if not m["count"] and part != "quarter" and not part.startswith("hal"):   # the tenth: an ordinal
            continue
        count = _word_value(m["count"]) if m["count"] else 1
        out += _shares(count, of)
        if m["whole"]:
            out.append(format((_word_value(m["whole"]) + Decimal(count) / Decimal(of)).normalize(), "f")[:6])
        scale = re.match(rf"\s+(?:of\s+)?an?\s+({SCALE_WORD})\b", text[m.end():], re.I)   # half a million
        if scale:
            out.append(f"{Decimal(count) / Decimal(of)} {scale[1]}")
    for m in OUT_OF_RE.finditer(text):
        count, of = _word_value(m["count"]), _word_value(m["of"])
        if 0 < count < of:
            out += _shares(count, of)
    for m in ORDINAL_RE.finditer(text):
        out.append(str((NUMBER_WORDS[m["tens"].lower()] if m["tens"] else 0) + ORDINALS[m["ordinal"].lower()]))
    for m in TIMES_RE.finditer(text):
        word = (m["word"] or "").lower()
        out.append(str(_word_value(m["n"]) if m["n"] else 2 if word.startswith(("tw", "do")) else 3 if word.startswith("t") else 4))
    for m in MANY_RE.finditer(text):
        count = _word_value(m["count"])
        out += [str(12 * count)] if m["what"].lower() == "dozen" else ["10", str(10 ** min(count, 12))]
    if re.search(r"\ba\s+dozen\b", text, re.I):
        out.append("12")
    return list(dict.fromkeys(out))


SECOND_UNITS = {"": "s", "milli": "ms", "micro": "us", "nano": "ns"}
SECONDS_RE = re.compile(r"(\d[KMB]?)(?:\s*-\s*|\s+)(milli|micro|nano)?sec(?:ond)?s?\b(?![- ](?:order|stage|derivative))", re.I)
SHARED_UNIT_RE = re.compile(r"(?<![A-Za-z0-9_.,])(\d+(?:\.\d+)?[KMB]?)\s*(?:to|and|or|[-–−])\s*(\d+(?:\.\d+)?[KMB]?)\s*([nmuμ]?s)(?![A-Za-z0-9])")
SHARED_PERCENT_RE = re.compile(r"(?<![\w.,])((?:\d+(?:\.\d+)?,\s+)*\d+(?:\.\d+)?,?\s*(?:to|and|or|versus|vs\.?|[-–−])\s*)(\d+(?:\.\d+)?\s*%)", re.I)
GLUED_NAME_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z]+\d+(?=(?:[a-z]{3}|[A-Z]{3}))|[A-Z]{2,}(?=(?:hour|day|year|second|minute|memor|node|core)|\d{3}))((?:[a-z]{3,}|[A-Z]{3,}s?|\d{3,}))(?![A-Za-z0-9])")
FACTOR_RE = re.compile(r"\d\s?[x×](?![A-Za-z0-9])|\b(?:times|fold)\b", re.I)
POINTS_RE = re.compile(r"(\d)\s*(?:个|個)?(?:百分点|百分點|ポイント|퍼센트\s?포인트)")   # percentage points
FRACTION_RE = re.compile(r"(?<=\d)\s*(?=[千万萬亿億]+分之|[천만억]+분의)")                  # before 千分之一, 천분의 일
KO_WORD_RE = re.compile(r"(?<=\d)\s*[만조](?![천만억조])")                                   # 3만 (only 3), 3조각
# a digit's German noun, the digit itself: 3er, die 10er, Test-3er (the test 3s)
DIGIT_NOUN_RE = re.compile(r"(?:(?<=[A-Za-zÄÖÜäöüß])-)?(?<![\d.,])(\d+)er[ns]?(?![A-Za-zÄÖÜäöüß])")
# two numbers sharing their magnitude: 15.3/19.6 billion, 153/196 亿
SHARED_SCALE_RE = re.compile(rf"(?<![\d.])(\d+(?:\.\d+)?)\s*[/和及至、]\s*(\d+(?:\.\d+)?)\s*({SCALE_WORD}|{CJK_SCALE})(?![A-Za-z])", re.I)
MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MONTH_NUMBER_RE = re.compile(r"(?<![\d.])0?(\d{1,2})(?:\s*[月월]|[./](?=(?:19|20)\d\d))")   # 9 月, 9월, 9/2021, 09.2021
MONTH_RE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December|"
                      r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?(?![A-Za-z])")


def _text_variants(text, comment=""):
    """The highlighted PDF text read another way: as extraction loses it (a space after a thousands separator
    "2, 448", "R-squared" for R², "Figure.2"), and as a translation may give it (numbers written as words,
    "unit variance" as 方差为 1, "11.60 thousand" as 11.60 with 千 elsewhere)."""
    alt = re.sub(r"(\d), (?=\d{3}(?!\d))", r"\1,", text)
    alt = re.sub(r"([A-Za-z0-9])[- ]?squared\b", r"\g<1>2", alt)
    alt = re.sub(r"([A-Za-z0-9])[- ]?cubed\b", r"\g<1>3", alt)
    alt = re.sub(r"([A-Za-z]{2,})\.(?=\d)", r"\1. ", alt)
    alt = SPELLED_RE.sub(lambda m: str(_word_value(m["small"]) if m["small"] else 100 * _word_value(m["hundreds"]) + (_word_value(m["rest"]) if m["rest"] else 0)), alt)
    # a number word, its plural as well (the threes), but not "the ones" or "tens of": no number
    alt = NUMBER_WORD_RE.sub(lambda m: m[0] if m[0].lower() in ("ones", "tens") else str(NUMBER_WORDS[m[1].lower()]), alt)
    # the plural of a digit after a preposition or an article (errors on 3s), which a seconds reading would hide; 5s
    # after a verb stays five seconds
    alt = re.sub(r"\b(on|of|the|for|all|with|and|as|to|in)\s+(\d)'?s\b", r"\1 \2", alt, flags=re.I)
    alt = re.sub(r"(\d)\s*[x×]\s*(?=\d)", r"\1 × ", alt)   # a size written with the letter x: 256x256, 3x3
    # a number the extraction joined to its word, losing the hyphen (152layer: 152 层), and arg max as one word
    alt = re.sub(r"(?<![A-Za-z0-9_.\-])(\d+(?:\.\d+)?)(?=[a-z]{3,})", r"\1 ", alt)
    alt = re.sub(r"\barg\s*(max|min)(?![A-Za-z])", r"arg\1", alt)
    alt = re.sub(r"(\d)\s*per\s?cent\b", r"\1%", alt, flags=re.I)
    # seconds written out, as their sign (136.9 seconds, the 64K-second budget: 136.9 s, 64K s), and the unit two numbers
    # share, with each (from 5.6 to 64 s, 1K–8K s)
    # (more: these readings are added to the text, whose own numbers stay)
    seconds = SECONDS_RE.sub(lambda m: f"{m[1]} {SECOND_UNITS[(m[2] or '').lower()]}", alt)
    more = ([seconds] if seconds != alt else []) + _spelled_numbers(text) + _powers(text)
    more += [f"{m[1]} {m[3]}" for m in SHARED_UNIT_RE.finditer(seconds)]
    # a name joined to the word or the number after it, whose space or hyphen the text lost: A100hours, GPUhours, V100GPU, RTX4090
    more += [f"{a} {b}" for a, b in GLUED_NAME_RE.findall(text)]
    # the percent sign a list shares, with each of its numbers (82.7, 82.9 and 80.3 percent)
    more += [n + "%" for m in SHARED_PERCENT_RE.finditer(alt) for n in re.findall(r"\d+(?:\.\d+)?", m[1])]
    # a range whose dash the extraction set as a minus sign (k = 1 −8): two whole numbers, the second one larger
    more += [m[2] for m in re.finditer(r"(?<![\d.,])(\d+)\s+[−-](\d+)(?![\d.,]*\d)", alt) if int(m[1]) < int(m[2])]
    # the citations after a sentence that ends in a number (no more than 30.15,16): a list of rising numbers, not 1.5-2
    more += [m[1] for m in re.finditer(r"(?<![\d.,])(\d+)\.(\d{1,3}(?:,\d{1,3})+)(?=\s|$)", alt)
             if (c := [int(n) for n in m[2].split(",")]) == sorted(set(c))]
    # a plus-minus sign that some fonts' text has as a 6 (60.05 for ±0.05), where the comment has the sign; with one digit
    # it is as likely another number (65%)
    more += [n + p for n, p in dict.fromkeys(re.findall(r"±\s*(\d+(?:\.\d+)?)\s*(%?)", comment))
             if len(n) > 1 and re.search(rf"(?<![\d.,])6{re.escape(n)}\s*{p}(?![\d]|[.,]\d)", alt)]
    alt = re.sub(r"\bunit(?=[- ](?:scale|variance|norm|length|vector|sphere|ball|cube|interval|circle|square|magnitude)s?\b)", "1", alt,
                 flags=re.I)
    # Only a matching unit declared separately (以千 A100-hours 计, 单位：百万) allows a bare number.
    units = {CJK_SCALES[u] for u in re.findall(rf"(?:以|[单單]位\s*[为為:：]?)\s*({CJK_SCALE})", comment)}
    if units:
        alt = re.sub(rf"(?<=\d)\s*({SCALE_WORD})\b",
                     lambda m: "" if NUMBER_SCALES[m[1].lower()] in units else m[0], alt, flags=re.I)
    # a month of a date by its number, as a comment's month reads (September 2021: 2021 年 9 月, m9; not May Chen, nor
    # another 9 of the comment), and the year of such a date that the extraction joined to the number of a footnote
    # after it (September 202110: 2021, not 10)
    alt = re.sub(MONTH_RE.pattern + r"(\s+)((?:19|20)\d\d)(\d{1,2})(?!\d|[.,]\d)", r"\1\2\3\4 \3", alt)
    alt = re.sub(MONTH_RE.pattern + r"(?=\s+(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?(?:19|20)\d\d)",
                 lambda m: f"{m[0]} m{MONTHS[m[1].lower()[:3]]}", alt)
    # a model's name and its size, joined by a hyphen or a space, is one name either way: Llama-7B, Llama 7B
    sized = re.findall(r"(?<![A-Za-z0-9_.\-])([A-Za-z][A-Za-z0-9.]*)[- ](\d+(?:\.\d+)?[KMB])(?![A-Za-z0-9])", text)
    # a name and its version: GPT 3.5, GPT-3.5. "The 6 billion" must not add "The-6" and an unscaled 6.
    versions = re.findall(rf"(?<![A-Za-z0-9_.\-])([A-Z][A-Za-z]*) (\d+(?:\.\d+)?)(?![\d%A-Za-z]|\.\d|\s+(?i:{SCALE_WORD})\b)", text)
    # and two numbers sharing their magnitude, each with it: 15.3/19.6 billion is 15.3 billion and 19.6 billion
    return (alt + "".join(f" ; {r} ;" for r in more) + "".join(f" {name}-{size} {name} {size}" for name, size in sized)
            + "".join(f" {name}-{number}" for name, number in versions)
            + "".join(f" {a} {scale} , {b} {scale}" for a, b, scale in SHARED_SCALE_RE.findall(text)))


def page_number(a):
    """An annotation's page as the configuration numbers pages (1-based, as text); its pageLabel, the PDF's own label for
    the page, is used only when it has no page index."""
    page = parse_position(a.get("position")).get("pageIndex")
    return str(page + 1) if isinstance(page, int) else a.get("pageLabel")


ENGLISH_WORDS = set("the of and to in is are that with for on we our this by from as be which".split())
LOCAL_WORDS = set(("der die das und mit von ist sind wir ein eine dem den des auf für nicht zu "     # de
                   "le la les des et est sont nous une un pour dans du sur avec de il elle qui "   # fr
                   "el los las del y es son nosotros para con por una un en "                      # es
                   "o os da do das dos e é são nós para com uma um em").split())                   # pt


def _number_convention(text, default="english"):
    """How a text writes its numbers: "local" (a decimal comma, a period that groups) for German, French, Spanish or
    Portuguese, "english" for English, by their common words; `default` when they do not tell."""
    words = [w.lower() for w in re.findall(r"[^\W\d_]+", text)]
    english, local = sum(w in ENGLISH_WORDS for w in words), sum(w in LOCAL_WORDS for w in words)
    return "local" if local > english else "english" if english > local else default


def check_translations(annotations):
    """Heuristic fidelity check: a highlight comment must translate the highlighted span only.

    Two signals are reported as warnings (never as errors): numbers or Latin terms that occur in the
    comment but not in the highlighted text (content added from outside the span), and a CJK-characters-
    per-English-word ratio far outside the usual range (a comment much longer or shorter than the span
    it translates). The caller decides how to act on them.

    A comment in Chinese, Japanese or Korean counts every Latin word; so does one in Cyrillic, whose numbers are also read
    with its decimal comma and its words for thousand, million and billion. One in a Latin-script language (German,
    French, Spanish, Portuguese, or English for a paper in another language) counts only its numbers, read both ways,
    and its terms (_term_words): its other words are its language's own.

    PDF text loses superscripts and subscripts (10⁻³ is extracted as 10−3, L² as L2, CM² as "CM 2"), so a
    comment's <sub>/<sup> is read both joined to its base and set apart, and the closer reading counts. Words the
    comment keeps in the original (names, citations, terms) need no translation and do not count towards the
    length a translation should have.
    """
    warnings = []
    for a in annotations:
        if a.get("type") not in ("highlight", "underline") or not a.get("comment"):
            continue
        text, comment = a["text"], a["comment"]
        base = MATH_RE.sub(" ", comment)    # mathematics is display, not content
        # superscript and subscript characters (T², x₁) as <sup>/<sub>: set apart here, joined to their base below
        plain = SCRIPT_CHARS_RE.sub(lambda m: " " + unicodedata.normalize("NFKC", m[0]), TAG_RE.sub(" ", base))
        joined = TAG_RE.sub(" ", SCRIPT_TAG_RE.sub("", base))
        script = ("cjk" if CJK_RE.search(plain) else
                  "cyrillic" if len(CYRILLIC_RE.findall(plain)) > len(re.findall(r"[A-Za-z]", plain)) else "latin")
        latin = script == "latin"
        alt = _text_variants(text, plain)
        text_tokens = _tokens(text) | _tokens(alt)
        # each side's numbers read as its language writes them (1,5 and 1.500 in German, 1.5 and 1,500 in English), and both
        # read the English way, which a comment may keep: never the sentence read another way than its own, which would
        # take an English 1,500 for 1.5
        sides = [(False, text_tokens)]
        if script != "cjk":
            english = text_tokens.union(*(_tokens(t, letters=latin) for t in (text, alt)))
            local = set().union(*(_tokens(t, local=True, letters=latin) for t in (text, alt)))
            own = script == "cyrillic" or _number_convention(plain, "local") == "local"   # a comment in Latin letters: rarely English
            sides = [(own, local if _number_convention(text) == "local" else english), (False, english)]
        terms = _term_words(plain + " " + joined) if latin else None
        text_words = re.findall(r"[A-Za-z]+", unicodedata.normalize("NFKC", text))
        # an abbreviation and the initials it stands for: FNO, LLMs (llm), and of one in mixed case with three capitals or
        # more its capitals (ReLU: rlu); a name with two (ImageNet, PyTorch) is a name, which two words' initials match too often
        acronyms = {m.lower(): (m[:-1] if m.endswith("s") and len(m) > 3 else m).lower()
                    for m in re.findall(r"(?<![A-Za-z])[A-Z]{2,6}s?(?![A-Za-z])", plain)}
        acronyms.update({m.lower(): "".join(c for c in m if c.isupper()).lower()
                         for m in re.findall(r"(?<![A-Za-z])[A-Za-z]*[A-Z][a-z]*[A-Z][A-Za-z]*(?![A-Za-z])", plain)
                         if m.lower() not in acronyms and len(m) <= 8 and sum(c.isupper() for c in m) >= 3})
        # a compound the extraction joined, losing its hyphen (CrowSPairs): the comment's CrowS-Pairs is that word
        glued = lambda p: re.sub(r"(?<!{0})({0}{{2,}})-({0}{{2,}})(?!{0})".format(r"[^\W\d_぀-ヿ㐀-鿿가-힯]"),
                                 lambda m: m[1] + m[2] if (m[1] + m[2]).lower() in text_tokens else m[0], p)
        # a base and its script that the extraction set apart (V 2 for V²), beside others it joined (P0)
        for word, script in SCRIPT_PAIR_RE.findall(base):
            script = unicodedata.normalize("NFKC", script)
            if re.search(rf"(?<![A-Za-z]){re.escape(word)}\s+{re.escape(script)}(?![A-Za-z0-9])", text):
                sides = [(way, known | {(word + script).lower()}) for way, known in sides]
        readings = [glued(joined), glued(plain)]
        if SCRIPTS_RE.search(base):   # a sum's lower and upper limit: two scripts, not one word (i=1 and N)
            readings.append(glued(TAG_RE.sub(" ", SCRIPT_TAG_RE.sub("", SCRIPTS_RE.sub(" ", base)))))
        if POINTS_RE.search(plain):   # "about 2% shy": "约 2 个百分点"
            readings += [POINTS_RE.sub(r"\1%", p) for p in readings]
        if DIGIT_NOUN_RE.search(plain):   # Test-3er: the test 3s
            readings += [DIGIT_NOUN_RE.sub(r" \1", p) for p in readings]
        if SHARED_SCALE_RE.search(plain):   # 153/196 亿: 153 亿 and 196 亿
            readings += [SHARED_SCALE_RE.sub(lambda m: f"{m[1]} {m[3]} , {m[2]} {m[3]}", p) for p in readings]
        if FRACTION_RE.search(plain):   # GPT-4 千分之一: 4 and a thousandth; 5万分之一 is 50,000's in the other reading
            readings += [FRACTION_RE.sub(" | ", p) for p in readings]
        if KO_WORD_RE.search(plain):   # 만 and 조 after a number are also words: 레이어 3만 (only layer 3), 3조각 (3 pieces)
            readings += [KO_WORD_RE.sub(" ", p) for p in readings]
        if CJK_COMPOUND_RE.search(plain):   # 3억 5천만: 350 million
            readings += [_compounds(p) for p in readings]
        if MONTH_RE.search(text) and MONTH_NUMBER_RE.search(plain):   # the month of a date: 9 月 for September (_text_variants)
            readings += [MONTH_NUMBER_RE.sub(r" m\1 ", p) for p in readings]
        # a three-letter word the comment writes in lower case may abbreviate a word of the text (dim: dimension)
        capitals = {w.lower() for w in re.findall(r"[A-Za-z]+", plain) if not w.islower()}
        if FACTOR_RE.search(text):   # "8x fewer samples": "1/8 的样本"
            readings += [re.sub(r"(?<![\d.])1\s*/\s*(?=\d)", "", p) for p in (joined, plain)]
        found = []
        for p in readings:   # each reported as the comment writes it
            for local, sentence in sides:   # a tie quotes the number with its own word
                origin = {}
                found.append(sorted({origin.get(t, t) for t in _tokens(p, origin, local=local, letters=latin)
                                     if not _covered(t, sentence, text_words, acronyms, prefix=t not in capitals)
                                     and (terms is None or t in terms or any(c.isdigit() for c in t))}))
        extra = min(found, key=len)
        words = len(text_words)
        kept = {_stem(w.lower()) for p in (plain, joined) for w in re.findall(r"[A-Za-z]+", unicodedata.normalize("NFKC", p))}
        initials = "".join(w[0] for w in text_words).lower()
        abbreviated = set()   # the words an abbreviation in the comment stands for
        for letters in acronyms.values():
            at = initials.find(letters)
            if at >= 0:
                abbreviated.update(range(at, at + len(letters)))
        # the words a translation has to carry: not the ones the comment keeps or abbreviates, nor articles, prepositions and
        # the like, which Chinese, Japanese and Korean mostly do without
        translated = sum(1 for i, w in enumerate(text_words)
                         if i not in abbreviated and _stem(w.lower()) not in kept and w.lower() not in FUNCTION_WORDS)
        cjk = len(CJK_RE.findall(plain))
        reasons = []
        if extra:
            reasons.append("terms or numbers not present in the highlighted text: " + ", ".join(extra))
        # Japanese, with its kana, takes more characters for the same words than Chinese
        if cjk and words >= 6 and cjk / words > (4.0 if KANA_RE.search(plain) else 2.8):
            reasons.append(f"comment is long for the span ({cjk / words:.1f} characters per word); it may translate more than what is highlighted")
        elif cjk and translated >= 6 and cjk / translated <= 1.0:
            reasons.append(f"comment is short for the span ({cjk / translated:.1f} characters per translated word); it may omit part of the sentence")
        if reasons:
            warnings.append({"page": page_number(a), "text": text[:80], "comment": comment[:80], "reasons": reasons})
    return warnings


STYLE_SYMBOL_RE = re.compile(r"[→←↑↓⇒①-⑳【】]")            # arrows, circled numbers, bracket tags
LABEL_RE = re.compile(r"^[^：:，,。.]{1,12}(?:(?<!\d)(?<!\d\s)[：:]|[：:](?!\s?\d))\s*\S")   # "label: content" (not 3:1, 3：1, 3 : 1)
# a tag as markup writes it: <em>, </span>, <br/>, <span class="x">; not the comparisons in "x<y，则 f(x)>f(y)"
MARKUP_TAG_RE = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)(?:\s+[a-zA-Z][\w:-]*\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'<>]+))*\s*/?>")
LISTED_NUMBER_RE = re.compile(r"\[#\d+(?:\s*[-–—,，、]\s*#?\d+)*\]|第\s*\d+(?:\s*[-–—~、,，和与與至到及]\s*(?:第\s*)?\d+)*\s*(?:个\s*句子|句|文(?![献獻章脉脈本件字档檔]))"
                              r"|句子\s*\d+(?!\d|\s*[个個条條%])|문장\s*\d+(?!\d)|\bSatz\s+\d+(?!\d)"
                              r"|\b[Ss]entences?\s+(?:no\.\s*)?#?\d+(?!\d)(?:\s*(?:,|and|to|–|-)\s*\d+(?!\d))*(?!\s*(?:of|in|tokens|words|characters|samples|examples|pairs|or)\b)")
COUNTED_IN = ("摘要", "引言", "结论", "結論", "正文", "附录", "附錄", "讨论", "討論", "图注", "圖注", "表注", "部分", "段", "段落", "节", "節", "页", "頁",
              "章", "的", "の")   # 摘要第 2 句: one the reader finds by counting
MATH_FORMAT_RE = re.compile(r"\^|_\{|(?:\b10|\de)−\d")        # ^, _{ or a bare minus exponent instead of <sup>/<sub>
MATH_NODE_RE = re.compile(r'<(?:span|pre) class="math">(.*?)</(?:span|pre)>', re.S)
READER_TAGS = {"b", "i", "sub", "sup"}                        # the only tags the reader renders in comments


def _label_colon(comment):
    """A margin note in "label: content" form: at most six characters or words before its first colon (方法：…, 与 GPT-3
    的区别：…, Key idea: …), each Chinese, Japanese or Korean character and each other word or number counting one; a
    clause before a colon (这一点与直觉相反：…) is a sentence."""
    if not LABEL_RE.match(comment):
        return False
    head = re.split(r"[：:]", comment, maxsplit=1)[0]
    return len(CJK_RE.findall(head)) + len(re.findall(r"[^\W_]+", CJK_RE.sub(" ", head))) <= 6


def _covers(rect, rects, tol=2.0):
    """True when `rect` covers part of one of `rects` on the same line: more than `tol` points across and more than half
    the lower box's height down. Boxes of adjacent lines overlap by a few points where the line pitch is smaller than the
    font's box; that is no overlap of two highlights."""
    return any(min(rect[2], o[2]) - max(rect[0], o[0]) > tol
               and min(rect[3], o[3]) - max(rect[1], o[1]) > max(tol, min(rect[3] - rect[1], o[3] - o[1]) / 2) for o in rects)


def _existing_rects(listing, keep_own=False):
    """(key, rects) of the annotations already in Zotero that a run leaves in place, keyed by page index."""
    rects = {}
    for a in (listing or {}).get("annotations", []):
        if not keep_own and set(a.get("tags") or []) & OWN_TAGS:
            continue
        for page, rs in page_rects(parse_position(a.get("position"))).items():
            rects.setdefault(page, []).append((a.get("key"), rs))
    return rects


def _brief(s):
    """The first 80 characters with whitespace collapsed: what a listing keeps of a text or comment."""
    return " ".join((s or "").split())[:80].strip()


def _own_texts(listing):
    """{(page index, is a highlight or underline): [(text or comment as listed, key)]} of the tool's annotations."""
    out = {}
    for a in (listing or {}).get("annotations", []):
        if not set(a.get("tags") or []) & OWN_TAGS:
            continue
        page = parse_position(a.get("position")).get("pageIndex")
        mark = a.get("type") in ("highlight", "underline")
        body = _brief(a.get("text") if mark else a.get("comment"))
        if page is not None and body:
            out.setdefault((int(page), mark), []).append((body, a.get("key")))
    return out


def _changed_by_user(a):
    """Whether a listed annotation was changed after it was created: written by the tool, its two dates are equal, and
    opening the PDF in the reader leaves them so; a change in Zotero moves the later one."""
    def when(s):
        try:
            return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T")).replace(tzinfo=None)
        except ValueError:
            return None
    added, modified = when(a.get("added")), when(a.get("modified"))
    return bool(added and modified and (modified - added).total_seconds() > 5)


def _reproduces(new, old):
    """Whether a new annotation repeats a listed one: the same page, type and colour, the same text and comment, the same
    page label and the same place (where the tool's annotations are deleted and written again, only such a one keeps
    what the user changed)."""
    same = lambda x, y: " ".join((x or "").split()) == " ".join((y or "").split())
    pos = parse_position(old.get("position"))
    return (new["position"]["pageIndex"] == pos.get("pageIndex") and new["type"] == old.get("type")
            and (new.get("color") or "").lower() == (old.get("color") or "").lower() and same(new.get("comment"), old.get("comment"))
            and (new["type"] not in ("highlight", "underline") or same(new.get("text"), old.get("text")))
            and (not old.get("pageLabel") or not new.get("pageLabel") or new["pageLabel"] == old["pageLabel"])
            and (not position_rects(pos) or _same_position(new["position"], pos) or _same_position(_stored_position(new), pos)))


def _listed_as(text, listed):
    """Whether a listing's cut text is `text`: listings keep about 80 characters (the plugin counts UTF-16 units and
    may split a character at the cut), so a long listed text matches when the text begins with it."""
    full = " ".join((text or "").split())
    if full == listed:
        return True
    cut = max(len(listed), len(listed.encode("utf-16-le", "surrogatepass")) // 2) >= 76
    full, listed = (s.translate(LIGATURES).translate(HYPHENS).replace("- ", "").replace("-", "") for s in (full, listed))   # versions before kept the words lines break and ligatures
    return full == listed or (cut and full.startswith(listed[:-1]))


def _text_defects(s, page=False):
    """(kind, reason) pairs for display defects in a comment or margin text; `page`: text shown on the page, where
    page_text has already written scripts without a Unicode form with ^."""
    found = []
    if MATH_RE.search(s):
        found.append(("latex", "raw LaTeX; write mathematics with Unicode symbols and <sub>/<sup>"))
    if MATH_FORMAT_RE.search(s.replace("^", "") if page else s):
        found.append(("math_format", "exponent or subscript written with ^, _{ or a bare minus; use <sup>/<sub>"))
    tags = [m.group(1).lower() for m in MARKUP_TAG_RE.finditer(s)]
    bad = sorted(set(tags) - READER_TAGS)
    if bad:
        found.append(("tag", "tags the reader does not render: " + ", ".join(bad)))
    if page:   # page_text has turned every complete <sub>/<sup> into text
        if SCRIPT_TAG_RE.search(s):
            found.append(("tag", "<sub> or <sup> without its closing tag; close it or write the script in Unicode"))
    else:
        unbalanced = [t for t in READER_TAGS if s.count(f"<{t}>") != s.count(f"</{t}>")]
        if unbalanced:
            found.append(("tag", "unclosed tag: " + ", ".join(sorted(unbalanced))))
    if "\n" in s:
        found.append(("line_break", "hard line break"))
    return found


def _listed_number(text):
    """How a note names a sentence by its number in the list, which its reader does not have, or None."""
    for m in LISTED_NUMBER_RE.finditer(text):
        few = max(map(int, re.findall(r"\d+", m[0]))) < 4   # "the first three sentences": hardly the list's, which starts with the title
        if m[0][0] == "[" or not (few or (m[0][0] == "第" and text[:m.start()].rstrip().endswith(COUNTED_IN))):
            return m[0]
    return None


def _letters(text):
    """The letters most of a text is written in: "kana", "hangul", "han", "cyrillic" or "latin", and how much there is of
    it. A word of Latin letters weighs about as much as a character; Japanese is written with Chinese characters as well."""
    text = TAG_RE.sub(" ", MATH_RE.sub(" ", text or ""))
    n = {"kana": len(KANA_RE.findall(text)), "hangul": len(re.findall(r"[\uac00-\ud7af]", text)), "han": len(re.findall(r"[\u3400-\u9fff]", text)),
         "cyrillic": len(CYRILLIC_RE.findall(text)), "latin": len(re.findall(r"[A-Za-z]", text)) / 4}
    total = sum(n.values())
    return ("kana" if n["kana"] > 0.1 * total else max(n, key=n.get)), total


def _script(text):
    """A text's letters (_letters), or for Latin ones "english" or "local" by the commonest words (_number_convention); None
    for a short text, or when these do not tell."""
    letters, total = _letters(text)
    if total < 20:
        return None
    return _number_convention(TAG_RE.sub(" ", text), None) if letters == "latin" else letters


def _untranslated(marks, annotations, note_html):
    """The highlights without a comment where a translation is expected: most of those in the same letters have one (a Chinese
    paper's own sentences need none beside its translated English abstract), or none has and the
    margin notes and the reading note are written in another language than the highlighted text, as far as _script tells."""
    bare = [a for a in marks if not (a.get("comment") or "").strip()]
    if len(bare) < len(marks):
        letters = _letters(" ".join(a.get("text") or "" for a in marks if a not in bare))[0]
        alike = [a for a in marks if _letters(a.get("text"))[0] == letters]
        bare = [a for a in alike if a in bare]
        return bare if 2 * len(bare) <= len(alike) else []
    own = _script(" ".join([a.get("comment") or "" for a in annotations if a["type"] in ("text", "note")] + [note_html or ""]))
    paper = _script(" ".join(a.get("text") or "" for a in marks))
    return bare if own and paper and own != paper else []


def check_style(annotations, cfg, listing=None, note_html=None, plan=None):
    """Mechanical style checks on the generated annotations and the note; each finding is a warning.

    Checked: display defects in comments and margin texts (raw LaTeX, ^/_ exponents, tags the reader does not
    render, hard line breaks), label-colon margin notes and arrows or circled numbers in them, notes that name a sentence by its
    number in the list (`sentence_number`), `banned_phrases`, highlights
    that duplicate or intersect each other, highlights that overlap annotations already in Zotero (the tool's
    own earlier ones excepted unless `cleanup` is false), text the tool already wrote on the same page when `cleanup` is
    false (`duplicate_existing`), the tool's annotations that the user changed in Zotero and a rewrite with `cleanup` would
    delete, or change in what the user changed (`user_edit`; `plan`: the rewrite in place, else they are deleted and
    written again), highlights without the translation the others or the notes' language call for (`no_translation`,
    unless `comments` is false), the number of core-coloured highlights against `core_range` (advisory: it does not
    block --apply; reported above it and under half of its lower end, less in a paper of under eight pages), a reading note without its <h1> title (`note_title`) or that cites a sentence there is not (`note_citation`), and mathematics in the note (a double
    backslash inside a math node, LaTeX outside one).
    """
    warnings = []
    existing = _existing_rects(listing, keep_own=not cfg.get("cleanup", False))
    banned = [b for b in (cfg.get("banned_phrases") or []) if b]
    marks = [a for a in annotations if a["type"] in ("highlight", "underline")]
    # what the tool wrote earlier and a run without cleanup keeps: the same text again on the same page is a duplicate
    earlier = _own_texts({"annotations": cfg["_others"]}) if cfg.get("_others") else {} if cfg.get("cleanup", False) else _own_texts(listing)

    def warn(kind, a, reason):
        label = a.get("text") if a["type"] in ("highlight", "underline") else a.get("comment", "")
        warnings.append({"kind": kind, "page": page_number(a), "text": (label or "")[:60], "reason": reason})

    for a in annotations:
        is_mark = a["type"] in ("highlight", "underline")
        comment = a.get("comment", "")
        same = next((key for body, key in earlier.get((a["position"]["pageIndex"], is_mark), [])
                     if _listed_as(a.get("text") if is_mark else comment, body)), None)
        if same:
            warn("duplicate_existing", a, f"the tool already wrote this on the page ({same}); drop it, or set cleanup: true for "
                                          "a complete redo")
        for kind, reason in _text_defects(comment, page=a["type"] == "text"):
            warn(kind, a, reason)
        if a["type"] in ("text", "note") and _label_colon(comment):   # a framed figure's comment may read as its caption
            warn("label", a, "label-colon form; write a sentence")
        if not is_mark and STYLE_SYMBOL_RE.search(comment):
            warn("symbol", a, "arrows, circled numbers or bracket tags; write a sentence")
        named = None if is_mark else _listed_number(TAG_RE.sub("", comment))
        if named:
            warn("sentence_number", a, f"names a sentence by its number in the list ({named}), which the reader does not have; say what it states")
        hits = [b for b in banned if b in TAG_RE.sub("", comment)]
        if hits:
            warn("banned_phrase", a, "contains: " + ", ".join(hits))
        if is_mark and not same:
            key = next((key for page, rects in page_rects(a["position"]).items() for key, rs in existing.get(page, []) if any(_covers(r, rs) for r in rects)), None)
            if key:
                warn("user_overlap", a, f"overlaps an existing annotation ({key})")
    for i, a in enumerate(marks):
        for b in marks[i + 1:]:
            if abs(a["position"]["pageIndex"] - b["position"]["pageIndex"]) > 1:
                continue
            if a["position"] == b["position"]:
                warn("duplicate", b, "the same span is highlighted twice")
            elif share_place(a["position"], b["position"]):
                warn("overlap", b, "intersects another highlight: " + a["text"][:40])
    last = _last_write(cfg)
    if cfg.get("cleanup", False):   # a rewrite would undo what the user changed in the tool's annotations since they were written
        stays = {u["key"]: u["fields"] for u in plan["update"]} if plan else {}
        stays.update({k["key"]: {} for k in plan["keep"]} if plan else {})
        for old in (listing or {}).get("annotations", []):
            changes = _user_changes(old, last) if set(old.get("tags") or []) & OWN_TAGS else {}
            if not changes:
                continue
            if plan is None:   # deleted and written again: only a new one that repeats it keeps the change, never the user's tags
                if "tags" not in changes and any(_reproduces(a, old) for a in annotations):
                    continue
                warnings.append(_user_edit(old, changes, "undo"))
            elif old.get("key") not in stays:
                warnings.append(_user_edit(old, changes, "delete"))
            elif old["key"] in plan["reworded"]:
                warnings.append(_user_edit(old, changes, "reword"))
            else:   # changed in place in the configuration's fields: the user's tags and page label stay
                fields = {f: v for f, v in stays[old["key"]].items() if f != "text" or not _listed_as(v, " ".join((old.get("text") or "").split()))}
                clash = {w: c for w, c in changes.items() if any(f in fields for f in CLASHES.get(w, ())) or (w == "other" and fields)}
                if clash:
                    warnings.append(_user_edit(old, clash, "undo"))
    # the reading note this folder wrote, which note_replace would replace, changed by the user since
    if note_html and cfg.get("note_replace"):
        for n in _edited_notes(listing, last):
            if note_body(n["html"]) != note_body(note_html):
                warnings.append({"kind": "user_edit", "page": None, "text": "reading note", "keys": [n["key"]],
                                 "reason": f"the user changed the tool's reading note ({n['key']}) in Zotero after the tool wrote it, and "
                                           "note_replace would replace it (their version would go to Zotero's trash): keep their changes "
                                           f"in note_html, or {USER_EDIT_ASK}"})
    bare = _untranslated(marks, annotations, note_html) if cfg.get("comments", True) else []
    if bare:
        warnings.append({"kind": "no_translation", "page": page_number(bare[0]), "text": (bare[0].get("text") or "")[:60],
                         "reason": f"{len(bare)} of {len(marks)} highlights have no comment, the translation of their sentence: add it to each; "
                                   "only when the user wants highlights without translations, set comments: false"})
    if cfg.get("core_range"):
        lo, hi = cfg["core_range"]
        core = cfg["core_color"].lower()
        n = sum(1 for a in marks if a["color"].lower() == core)
        try:
            with pymupdf.open(cfg["pdf"]) as doc:
                pages = min(len(doc), 8)   # the range is of a whole paper: fewer in one of a few pages
        except Exception:   # no PDF at hand
            pages = 8
        # which sentences are core is told by what they say, and none is made core for the count: only far too few are worth a word
        least = -(-lo * pages // 16)
        if not least <= n <= hi:
            warnings.append({"kind": "core_count", "page": None, "text": None,
                             "reason": f"{n} highlights in the core colour {core}; core_range is {lo}-{hi}"})
    # the note starts with its <h1>, after whitespace, comments and Zotero's <div data-schema-version> wrapper
    lead = note_html.lstrip("﻿") if note_html else ""
    while True:
        rest = re.sub(r"^(?:\s+|<!--.*?-->|<div\b[^>]*\bdata-schema-version\b[^>]*>)", "", lead, count=1, flags=re.S | re.I)
        if rest == lead:
            break
        lead = rest
    if note_html is not None and not lead:
        warnings.append({"kind": "note_title", "page": None, "text": "reading note",
                         "reason": "the reading note is empty: write it, or leave note_html out"})
    elif note_html and not re.match(r"<h1[\s>]", lead, flags=re.I):
        title = cfg.get("note_title_prefix")
        start = f"<h1>{title}</h1>" if title else "<h1> and the paper's title"
        warnings.append({"kind": "note_title", "page": None, "text": "reading note",
                         "reason": f"no <h1> title: start the note with {start}, as examples/reading_note.template.html does"})
    if note_html:
        def nwarn(reason):
            warnings.append({"kind": "note_math", "page": None, "text": "reading note", "reason": reason})
        for m in MATH_NODE_RE.findall(note_html):
            if "\\\\" in m:
                nwarn("double backslash inside a math node: " + m.strip()[:40])
            elif "$" not in m:
                nwarn("math node without $ delimiters: " + m.strip()[:40])
        rest = MATH_NODE_RE.sub(" ", note_html)
        if re.search(r"\$\$|\$[^$\n]+\$", rest):
            nwarn("LaTeX outside a math node is displayed as source")
        rest = re.sub(r"<(code|pre)\b.*?</\1>", " ", rest, flags=re.S | re.I)
        lost = NOTE_CITE_RE.search(rest)   # reading_note made links of the others
        if lost:
            warnings.append({"kind": "note_citation", "page": None, "text": "reading note",
                             "reason": f"{lost[0]} names a sentence that sentences.txt does not have; give the number of the sentence it comes from, or none"})
            rest = NOTE_CITE_RE.sub(" ", rest)
        named = _listed_number(TAG_RE.sub(" ", rest))
        if named:
            warnings.append({"kind": "sentence_number", "page": None, "text": "reading note",
                             "reason": f"names a sentence by its number in the list ({named}), which the reader does not have; say what it states"})
        hits = [b for b in banned if b in TAG_RE.sub(" ", rest)]
        if hits:
            warnings.append({"kind": "banned_phrase", "page": None, "text": "reading note", "reason": "contains: " + ", ".join(hits)})
    return warnings


def check_cleanup(annotations, cfg, listing, config_path):
    """With cleanup: true, the tool's annotations the cleanup would delete that this configuration does not account for:
    neither created (or replaced) by the configuration file's last write, which out_dir/applied_keys.json records with
    the file's path (own_record), nor held again by the new set (on the same page a highlight or underline with the same text, a
    margin or sticky note with the same comment, or one of the same kind over it). Written by another configuration, they
    would be lost: one `cleanup_other` finding names them, and --accept cleanup_other lets a complete redo the user asked
    for through."""
    if not cfg.get("cleanup", False) or not listing:
        return []
    record = own_record(_last_write(cfg), config_path)
    mine = recorded_keys(record) | set(record.get("replacedKeys") or []) | set(record.get("deleted") or {})   # restored since
    strangers = others_wrote(_last_write(cfg), config_path)

    def held(old):
        pos = parse_position(old.get("position"))
        mark = old.get("type") in ("highlight", "underline")
        body = _brief(old.get("text") if mark else old.get("comment"))
        return any((a["type"] in ("highlight", "underline")) == mark
                   and ((a["position"]["pageIndex"] == pos.get("pageIndex") and body and not (mark and is_repeated(a))
                         and _listed_as(a.get("text") if mark else a.get("comment"), body))
                        or ((mark or old.get("key") not in strangers) and share_place(a["position"], pos)))
                   for a in annotations)
    other = [a for a in listing.get("annotations", []) if set(a.get("tags") or []) & OWN_TAGS and a.get("key") not in mine and not held(a)]
    if not other:
        return []
    pages = sorted({page_number(a) for a in other if page_number(a)}, key=lambda p: (len(p), p))
    keys = [a.get("key") for a in other]
    return [{"kind": "cleanup_other", "page": None, "text": f"{len(other)} annotations", "keys": keys,
             "reason": f"cleanup: true would delete {len(other)} of the tool's annotations that this configuration did not write "
                       f"(page {', '.join(pages[:12])}; {', '.join(keys[:8])}{', …' if len(keys) > 8 else ''}): to keep them, add them "
                       "to this configuration (--list --full shows them), or do not rewrite with cleanup and let an advisory warning "
                       f"stay; or {CLEANUP_OTHER_ASK}"}]


def _last_write(cfg):
    """What the output folder's last write left (applied_keys.json); {} without one. A run that has read what is in Zotero
    holds it as settled() leaves it (cfg["_record"])."""
    if cfg.get("_record") is not None:
        return cfg["_record"]
    try:
        record = json.loads(read_text(os.path.join(cfg["out_dir"], "applied_keys.json")))
    except (OSError, ValueError, KeyError):
        return {}
    return record if isinstance(record, dict) else {}


def _same_file(a, b):
    return isinstance(a, str) and isinstance(b, str) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


# what a record keeps of one configuration: the keys its last write left and replaced, those it was to change or delete and
# could not (pendingKeys), whether it was a first part (preview), and the fields of those the user deleted since
ACCOUNT_KEYS = ("createdKeys", "updatedKeys", "keptKeys", "pendingKeys")
OTHER_RECORDS = 40   # the other configurations a record keeps, the latest ones


def own_record(last, config_path):
    """What the output folder's record (_last_write) keeps of this configuration's last write: the record itself, or its entry
    under `others` when another configuration (a chat's) wrote after it; {} when it wrote nothing."""
    if _same_file(last.get("config"), config_path):
        return last
    others = last.get("others")
    for path, kept in (others.items() if isinstance(others, dict) else ()):
        if isinstance(kept, dict) and _same_file(path, config_path):
            return dict({k: last[k] for k in ("printVersion", "written", "notes") if k in last}, config=path, **kept)
    return {}


def other_records(last, config_path, own, removed=()):
    """The record's `others` once this configuration writes: what each other configuration's last write left, without the keys
    this write deletes, and with the fields of those the user deleted meanwhile, which the record's own list drops. `own`:
    the keys of the tool's annotations there are (None: not read)."""
    kept = last.get("others") if isinstance(last.get("others"), dict) else {}
    kept = {p: r for p, r in kept.items() if isinstance(r, dict) and not _same_file(p, config_path)}
    if isinstance(last.get("config"), str) and not _same_file(last["config"], config_path):
        kept.pop(last["config"], None)
        kept[last["config"]] = {k: last[k] for k in (*ACCOUNT_KEYS, "replacedKeys", "preview", "deleted") if last.get(k)}
    out, gone = {}, set(removed)
    for path, r in list(kept.items())[-OTHER_RECORDS:]:
        r = dict(r, **{k: [x for x in r[k] if x not in gone] for k in ACCOUNT_KEYS if r.get(k)})
        deleted = user_deleted(r, own, _written(last)) if own is not None else {}
        out[path] = dict(r, deleted=deleted) if deleted else r
    return out


def user_deleted(record, own, prints):
    """The fields of the annotations a configuration's write left that are no longer among the tool's (`own`): the user
    deleted them. `prints`: the fields the record keeps of its keys (_written)."""
    deleted = {k: g for k, g in (record.get("deleted") or {}).items() if k not in own}   # but for one that is there again
    deleted.update({k: prints[k] for k in recorded_keys(record) - own if k in prints})
    return deleted


def intended(out, plan, listing, last, channel, note_html=None):
    """What a write is about to do, kept in the record before it starts (`intent`): the fields of the annotations it creates,
    those of the ones it changes as the changes leave them, each with its position, and the keys it deletes. A write that is
    killed (■) leaves it there for settled()."""
    old = {o["key"]: o for o in (listing or {}).get("annotations", [])}
    tags = lambda a: [t for t in a.get("tags") or [] if t not in OWN_TAGS]
    update = {}
    for u in (plan or {}).get("update", []):
        if u["key"] in old:
            after = _expected(old[u["key"]], u["fields"], channel)
            update[u["key"]] = dict(_tools_own(_with_tags(written_fields(after, _label_of(u["key"], u["fields"], last)), _tags_after(_tool_tags(u["key"], last), u["fields"])), u["key"], plan, last),
                                    position={} if "place" in plan["theirs"].get(u["key"], []) else parse_position(after.get("position")),   # {}: the user's place is not the tool's
                                    **({"entry": out[u["index"]]["entry"]} if out[u["index"]].get("entry") else {}))
    entry = lambda a: {"entry": a["entry"]} if a.get("entry") else {}
    intent = {"create": [dict(_with_tags(written_fields(out[i]), tags(out[i])), position=out[i]["position"], **entry(out[i])) for i in (plan["create"] if plan else range(len(out)))],
              "update": update, "remove": list(plan["remove"]) if plan else [], "channel": channel}
    if note_html:
        intent["note"] = {"text": _fingerprint(note_body(note_html)), "before": [n["key"] for n in (listing or {}).get("notes", [])]}
        if plan and plan.get("note"):
            intent["note"].update(update=plan["note"]["update"], html=_submitted_html(note_html))
    return intent


def _as_written(f, a=None):
    """Use the submitted fields. Only accept Zotero's coordinate rounding at the submitted position."""
    fields = {k: v for k, v in f.items() if k != "position"}
    if a and f.get("position"):
        pos, now = f["position"], parse_position(a.get("position"))
        if _same_position(pos, now) or _same_position(_stored_position(f), now):
            fields["place"] = written_fields(a)["place"]
    return fields


def settled(last, listing):
    """The record of a write that never finished (`intent`), completed by what is in Zotero: the annotations it created and
    changed are the tool's own work, and those it deleted were not deleted by the user. The fields are those the write gave
    them: what the user changed in them since is the user's."""
    intent = last.get("intent")
    if not isinstance(intent, dict) or not listing:
        return last
    before, made, changed = _written(last), [], []
    planned = list(intent.get("create") or [])
    wanted = list(planned)
    prints, there = dict(before), {a["key"] for a in listing.get("annotations", [])}

    for a in listing.get("annotations", []):
        if not set(a.get("tags") or []) & OWN_TAGS:
            continue
        k, now = a["key"], written_fields(a)
        then = (intent.get("update") or {}).get(k)
        if then:
            then, was = _as_written(then, a), before.get(k) or {}
            new = [f for f in ("comment", "color", "text", "place") if then.get(f) != was.get(f)]
            if any(now.get(f) == then.get(f) for f in new):   # it was carried out
                prints[k] = then
                changed.append(k)
        elif k not in prints:
            same = [w for w in wanted if all(now.get(f) == w.get(f) for f in ("type", "text"))]
            w = next((w for w in same if _as_written(w, a)["place"] == now["place"] and w.get("comment") == now["comment"]),
                     next((w for w in same if w.get("comment") == now["comment"]),
                          next((w for w in same if _as_written(w, a)["place"] == now["place"]), None)))   # its comment is the user's since
            if w is not None:
                wanted.remove(w)
                prints[k] = _as_written(w, a)
                made.append(k)
    removed = {k for k in intent.get("remove") or [] if k not in there}
    record = {k: v for k, v in last.items() if k != "intent"}
    note = intent.get("note")
    if note:
        # For a new note without an acknowledgement, keep only the submitted text's fingerprint. An update
        # has a known key: only trust the HTML if it matches the submission, including the title and markup.
        new = {n["key"]: {"text": note["text"]} for n in listing.get("notes", [])
               if n["key"] not in note["before"] and set(n.get("tags") or []) & OWN_TAGS}
        if new:
            record["notes"] = {**new, **(record.get("notes") or {})}
        if note.get("update"):
            key = note["update"]
            html = next((n.get("html") for n in listing.get("notes", []) if n["key"] == key and set(n.get("tags") or []) & OWN_TAGS), None)
            if isinstance(html, str) and _matches_note(html, note.get("html")):
                record["notes"] = {**(record.get("notes") or {}), key: note_prints(html)}
    # those of a batch that Zotero took and that are not there: the user deleted them since (the plugin writes all in one,
    # the local API fifty at a time)
    size = 50 if intent.get("channel") == "api" else len(planned) or 1
    left = {id(w) for w in wanted}
    took = {i // size for i, w in enumerate(planned) if id(w) not in left}
    lost = {f"stopped-{i}": {k: v for k, v in w.items() if k != "position"} for i, w in enumerate(planned) if id(w) in left and i // size in took}
    if lost:
        record["deleted"] = dict(record.get("deleted") or {}, **lost)
    if made or changed or removed:
        for name in ACCOUNT_KEYS:
            if record.get(name):
                record[name] = [k for k in record[name] if k not in removed]
        record.update(printVersion=PRINT_VERSION, written={k: v for k, v in prints.items() if k not in removed},
                      createdKeys=(record.get("createdKeys") or []) + made,
                      updatedKeys=(record.get("updatedKeys") or []) + [k for k in changed if k not in recorded_keys(record)])
    return record


def _fingerprint(*parts):
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False).encode("utf8")).hexdigest()[:16]


PRINT_VERSION = 3   # the form of a record's `written` (written_fields); a record of another form is not compared


def _at_plugin_limit(s):
    """Earlier plugins listed at most 2000 UTF-16 units per field."""
    return 1000 <= len(s) <= 2000 and len(s.encode("utf-16-le", "surrogatepass")) == 4000


def _annotation_print(s):
    # At either earlier limit a full value can equal a longer field's old prefix. Distinguish new, complete reads.
    return _fingerprint(s, "full") if len(s) == 2000 or _at_plugin_limit(s) else _fingerprint(s)


def written_fields(a, label=None):
    """What a record keeps of one of the tool's annotations, to tell later what the user changed in it: its type, colour
    and page label, and fingerprints of its comment, its text and its place (page, rectangles, font size and rotation), as
    a listing gives them. `label`: the page label the tool wrote, where the listing's may be one the user set."""
    pos = parse_position(a.get("position"))
    rest = {k: (round(v, 2) if isinstance(v, (int, float)) else v) for k, v in pos.items() if k not in ("rects", "nextPageRects", "pageIndex")}
    if position_rects(pos, "nextPageRects"):
        rest["nextPageRects"] = [[round(v, 1) for v in r] for r in position_rects(pos, "nextPageRects")]
    return {"type": a.get("type"), "color": (a.get("color") or "").lower(), "pageLabel": a.get("pageLabel") if label is None else label,
            "comment": _annotation_print(a.get("comment") or ""), "text": _annotation_print(a.get("text") or ""),
            "place": _fingerprint(pos.get("pageIndex"), [[round(v, 1) for v in r] for r in position_rects(pos)], sorted(rest.items()))}


def _written(last):
    """The record's index by key, shared for lookups. Copy it before making changes."""
    entries = last.get("written") if last and last.get("printVersion") == PRINT_VERSION else None
    return entries if isinstance(entries, dict) else {}


def _written_entry(last, key):
    entry = _written(last).get(key)
    return entry if isinstance(entry, dict) else None


def _tool_label(key, last):
    """The page label the tool wrote on an annotation, as the output folder's last record keeps it; None without one."""
    return (_written_entry(last, key) or {}).get("pageLabel")


def _tool_tags(key, last):
    """The tags besides its own that the tool wrote on an annotation, as the output folder's last record keeps them."""
    return list((_written_entry(last, key) or {}).get("tags") or [])


def _tags_after(had, fields):
    """The tool's tags once a change in place is made (its "tags": what to add and remove)."""
    t = fields.get("tags") if isinstance(fields.get("tags"), dict) else None
    if not t:
        return list(had)
    return [x for x in had if x not in t.get("remove", [])] + [x for x in t.get("add", []) if x not in had]


def _with_tags(prints, tags):
    """A record's entry with the tool's tags besides its own."""
    return dict(prints, tags=list(tags))


def _user_changes(old, last):
    """What the user changed in a listed annotation of the tool since the tool wrote it, as {what: (then, now)}: the fields
    of written_fields that differ from the output folder's last record of it, and "tags" for tags of the user's (any but
    the tool's, which writes no other); {} for none. Without a record of it (none, one of another form, or one written
    elsewhere) its dates say whether it changed, not how: "other" stands for that."""
    then = _written_entry(last, old.get("key"))
    if then is not None:
        changes = {f: (then.get(f), v) for f, v in written_fields(old).items() if then.get(f) != v}
    else:
        changes = {"other": (None, None)} if _changed_by_user(old) else {}
    tool = set((then or {}).get("tags") or [])
    now = set(old.get("tags") or [])
    tags = sorted(now - OWN_TAGS - tool)
    if tags:
        changes["tags"] = ([], tags)
    gone = sorted(tool - now)
    if gone:
        changes["tags_removed"] = (gone, [])
    return changes


# the fields of a rewrite in place (rewrite_plan) that would undo each change of the user's; the user's tags, and a page
# label they set, a rewrite never changes
CLASHES = {"comment": ("comment",), "color": ("color",), "text": ("text",), "place": ("position", "sortIndex"),
           "tags_removed": ("tags",)}


USER_EDIT_ASK = ("stop and ask the user; pass --accept user_edit only after a later message of theirs confirms deleting or overwriting "
                 "their change")
CLEANUP_OTHER_ASK = ("stop and ask the user; pass --accept cleanup_other only after a later message of theirs confirms deleting them, "
                     "or for a complete redo the user confirmed")


def _changes_text(changes):
    """What the user changed, in words: "added the tag “important” and changed the page label 1 → ii"."""
    said = []
    for what in ("tags", "tags_removed", "pageLabel", "comment", "color", "text", "place", "type", "other"):
        if what not in changes:
            continue
        then, now = changes[what]
        if what == "tags":
            said.append(f"added the tag{'s' if len(now) > 1 else ''} " + ", ".join(f"“{t}”" for t in now))
        elif what == "tags_removed":
            said.append(f"removed the tag{'s' if len(then) > 1 else ''} " + ", ".join(f"“{t}”" for t in then))
        elif what in ("pageLabel", "color", "type"):
            said.append(f"changed {({'pageLabel': 'the page label', 'color': 'the colour', 'type': 'its type'})[what]} {then} → {now}")
        else:
            said.append({"comment": "changed the comment", "text": "changed the text", "place": "moved or resized it",
                         "other": "changed it"}[what])
    return " and ".join(said) if len(said) < 3 else ", ".join(said[:-1]) + " and " + said[-1]


def _user_edit(old, changes, effect):
    """The user_edit finding of one of the tool's annotations: what the user changed, and what the rewrite would do to it
    ("delete", "reword" the note they marked, or "undo" the changes given)."""
    comment = " ".join((old.get("comment") or "").split())
    if effect == "delete":
        outcome = f"the rewrite would delete it: keep it in the configuration, or {USER_EDIT_ASK}"
    elif effect == "reword":
        outcome = f"the rewrite would give it other words: keep “{comment[:300]}” in the configuration, or {USER_EDIT_ASK}"
    else:
        keep = [{"comment": f"its comment “{comment[:300]}”", "color": f"its colour {old.get('color')}", "text": "its text",
                 "place": "its place"}[w] for w in ("comment", "color", "text", "place") if w in changes]
        keep = " and ".join(keep) or f"its comment “{comment[:300]}” and colour {old.get('color')}"
        outcome = f"the rewrite would undo that: keep {keep} in the configuration, or {USER_EDIT_ASK}"
    return {"kind": "user_edit", "page": page_number(old), "text": _brief(old.get("text") or comment)[:60], "keys": [old.get("key")],
            "reason": f"since the tool wrote this annotation ({old.get('key')}), the user {_changes_text(changes)} in Zotero, and {outcome}"}


USERS_STAYS = "it stays as they left it, nothing to correct; only when they ask for the tool's version back, pass --restore with its key"


def users_kept(plan, listing, last):
    """The report's line on each annotation a rewrite leaves as the user changed it (plan["theirs"])."""
    theirs = (plan or {}).get("theirs") or {}
    return [{"page": page_number(o), "text": _brief(o.get("text") or o.get("comment"))[:60], "keys": [o["key"]],
             "reason": f"the user {_changes_text({w: c for w, c in _user_changes(o, last).items() if w in theirs[o['key']]})} in Zotero, and the "
                       f"configuration did not: {USERS_STAYS}"} for o in (listing or {}).get("annotations", []) if o["key"] in theirs]


def note_stays(html, listing, last):
    """The reading note under the item that this folder wrote with the very words of `html`; None when there is none."""
    words = _fingerprint(note_body(html))
    return next((n for n in (listing or {}).get("notes", []) if (_noted(last, n.get("key")) or {}).get("text") == words), None)


def changed_note(n, last):
    """Whether the user changed a listed note since this folder wrote it: its words, its markup, a picture, its title."""
    noted, html = _noted(last, n.get("key")) or {}, n.get("html")
    return isinstance(html, str) and (_fingerprint(html) != noted["html"] if noted.get("html") else _fingerprint(note_body(html)) != noted.get("text"))


def _submitted_html(html):
    return _fingerprint(html.strip().replace("\r\n", "\n"))


def _sent_note(cfg, html):
    """Keep the actual title selected just before writing, also for recovery after an interruption."""
    sent = cfg.get("_sent", {})
    sent["html"] = html
    if "pending" in sent:
        path, record = sent["pending"]
        note = record["intent"].get("note") or {}
        if note.get("update") and note["html"] != _submitted_html(html):
            note["html"] = _submitted_html(html)
            cfg["_apply_lock"].record(path, record)


def _matches_note(html, submitted):
    """Accept Zotero's schema wrapper, but no edits to the HTML inside it."""
    if _submitted_html(html) == submitted:
        return True
    wrapper = re.fullmatch(r"""<div\s+data-schema-version=["']\d+["']\s*>(.*)</div>""", html.strip(), re.I | re.S)
    return bool(wrapper and _submitted_html(wrapper[1]) == submitted)


def note_prints(html):
    """A stored note's fingerprints: of its HTML as Zotero keeps it (any change: markup, an image, its title) and of its
    text (note_body)."""
    return {"html": _fingerprint(html), "text": _fingerprint(note_body(html))}


def _noted(last, key):
    """What the output folder's last write kept of a note: {html?, text}; an older record kept the text's alone."""
    v = ((last or {}).get("notes") or {}).get(key)
    return v if isinstance(v, dict) else {"text": v} if isinstance(v, str) else None


def _edited_notes(listing, last):
    """The tool's notes of the listing that the output folder's last write wrote, whose text the user changed since."""
    return [n for n in (listing or {}).get("notes", []) if _noted(last, n.get("key")) and isinstance(n.get("html"), str)
            and _fingerprint(note_body(n["html"])) != _noted(last, n["key"]).get("text")]


MARK_TYPES = ("highlight", "underline")


def _stored_position(a):
    """A new annotation's position as the plugin and the JavaScript file store it: a sticky note's as its icon."""
    pos = dict(a["position"])
    if a["type"] == "note" and pos.get("rects"):
        pos.pop("fontSize", None)
        pos.pop("rotation", None)
        r = pos["rects"][0]
        pos["rects"] = [[r[0], r[3] - 22, r[0] + 22, r[3]]]
    return pos


def _same_position(new, old, tol=0.5):
    """The same page, rectangles within `tol` points, and the same other values (font size, rotation)."""
    rest = lambda pos: {k: (round(v, 2) if isinstance(v, (int, float)) else v) for k, v in pos.items() if k not in ("rects", "nextPageRects", "pageIndex")}
    near = lambda a, b: len(a) == len(b) and all(abs(x - y) <= tol for ra, rb in zip(a, b) for x, y in zip(ra, rb))
    return (new.get("pageIndex") == old.get("pageIndex") and rest(new) == rest(old)
            and all(near(position_rects(new, k), position_rects(old, k)) for k in ("rects", "nextPageRects")))


def recorded_keys(record):
    return set().union(*(record.get(k) or [] for k in ACCOUNT_KEYS))


def own_keys(listing):
    return {a["key"] for a in (listing or {}).get("annotations", []) if set(a.get("tags") or []) & OWN_TAGS}


def shown_scope(listing, record):
    """What a set shown part by part has to do with the annotations there are: the keys its earlier showings wrote (`mine`)
    and still are there, the tool's other ones (`others`: a chat's, another configuration's), which it neither changes nor
    deletes, and the fields of those of its own that the user deleted meanwhile (`gone`), which do not come back. `record`:
    the configuration's (own_record), once a first part of it was shown."""
    record = record if record.get("preview") else {}
    own, recorded = own_keys(listing), recorded_keys(record) | set(record.get("deleted") or {})
    return {"mine": recorded & own, "others": own - recorded, "gone": user_deleted(record, own, _written(record))}


def written_again(cfg, listing, last, before):
    """What a configuration without cleanup holds again of the annotations it wrote itself: it was edited and run once more, so
    that these are changed in place, and what others wrote (`others`) is left alone as the user's is. None when it holds none of
    them (new entries only) or they cannot be changed in place."""
    own = own_keys(listing)
    mine = own & recorded_keys(before)
    if not mine or (listing.get("backend") == "plugin" and not listing.get("canUpdate")):
        return None
    trial = dict(copy.deepcopy({k: v for k, v in cfg.items() if not k.startswith("_")}), cleanup=True, preview_pages=[], note_html=None)
    seen = as_theirs(listing, own - mine)
    plan = rewrite_plan(build(trial, existing_obstacles(seen))[0], trial, seen, last)
    held = {x["key"] for x in plan["update"] + plan["keep"]}
    return {"mine": held, "others": own - mine, "gone": (rewrite_scope(listing, before) or {}).get("gone", {})} if held else None


def others_wrote(last, config_path):
    """The keys that the record gives to other configurations than this one."""
    others = last.get("others") if isinstance(last.get("others"), dict) else {}
    mine = recorded_keys(own_record(last, config_path))
    return set().union(*(recorded_keys(r) for r in [last, *others.values()] if isinstance(r, dict))) - mine


def was_cleared(record, own):
    """Whether none of the annotations a configuration's last write left is there any more: the set was deleted as a whole."""
    return bool(recorded_keys(record)) and not recorded_keys(record) & own


def rewrite_scope(listing, record):
    """What a rewrite with cleanup leaves out: the annotations of the configuration's last write that the user deleted since.
    None when none of them is left: they were cleared for the set to be written anew."""
    own = own_keys(listing)
    gone = {} if was_cleared(record, own) else user_deleted(record, own, _written(record))
    return {"mine": set(), "others": set(), "gone": gone} if gone else None


def is_repeated(a):
    """Whether only its place tells an entry from others of the page: a framed area, which has no text, and a mark on words
    that the page has more than once."""
    return a["type"] == "image" or (a["type"] in MARK_TYPES and bool(a.get("repeated") or not a.get("text")))


def deleted_entries(out, gone, listing):
    """The entries that are annotations the user deleted, as {index: key}: of the same type, text (a note's comment) and page.
    Each deleted one stands for one entry, the one at its place when there are several (is_repeated: only that one), and an
    entry that one of the tool's annotations there holds is not deleted."""
    def said(f):
        return f.get("type"), f.get("text" if f.get("type") in MARK_TYPES else "comment"), str(f.get("pageLabel") or "")
    there, lost = collections.defaultdict(list), collections.defaultdict(list)
    for a in (listing or {}).get("annotations", []):
        if set(a.get("tags") or []) & OWN_TAGS or a.get("theirs"):
            f = written_fields(a)
            there[said(f)].append(f["place"])
    for k, g in gone.items():
        lost[said(g)].append((k, g.get("place")))
    new = collections.defaultdict(list)
    for i, a in enumerate(out):
        f = written_fields(dict(a, position=_stored_position(a)))
        if said(f) not in lost and a.get("printed"):
            f["text"] = _annotation_print(a["printed"])
        if said(f) in lost:
            new[said(f)].append((i, f["place"]))
    left = {}
    for what, entries in new.items():
        held = list(there[what])
        for e in list(entries):   # those that are there, at their place first
            if e[1] in held:
                held.remove(e[1])
                entries.remove(e)
        keys = lost[what]
        for e in list(entries):
            k = next((k for k in keys if k[1] == e[1]), None)
            if k:
                left[e[0]] = k[0]
                keys.remove(k)
                entries.remove(e)
        entries = [e for e in entries if not is_repeated(out[e[0]])][len(held):]   # as many as are there at another place
        for (i, _), (k, _) in zip(entries, keys):
            left[i] = k
    return left


def as_theirs(listing, keys):
    """The listing with the tool's annotations of these keys as if they were the user's: to be left alone."""
    return dict(listing, annotations=[dict(a, theirs=True, tags=[t for t in a.get("tags") or [] if t not in OWN_TAGS]) if a["key"] in keys else a
                                      for a in listing.get("annotations", [])])


USER_DELETED = "the user deleted it after it was shown: left out as they want, nothing to correct or to report"
USER_DELETED_SINCE = ("the user deleted it in Zotero since it was written: left out as they want, nothing to correct; when they ask for it "
                      "back, take the others left out so out of the configuration and pass --accept user_deleted")
USER_KEPT = "the user took the tool's tag off it: it is theirs now, and stays as it is"


def leave_out(out, scope, view, preview, why_deleted=USER_DELETED):
    """The entries without those whose annotation the user deleted while the set was being written, and for a preview also
    without those over an annotation that is not its own, or with a note's words another one has: (entries, left out)."""
    there = _existing_rects(view) if preview else {}
    words = {(parse_position(a.get("position")).get("pageIndex"), _brief(a.get("comment"))) for a in view.get("annotations", [])
             if a["key"] in scope["others"]} if preview else set()
    keep, left = [], []
    gone, present = deleted_entries(out, scope["gone"], view), {a["key"] for a in view.get("annotations", [])}
    for i, a in enumerate(out):
        mark, page = a["type"] in MARK_TYPES, a["position"]["pageIndex"]
        why = None
        if i in gone:
            why = USER_KEPT if gone[i] in present else why_deleted
        elif mark and any(_covers(r, theirs) for q, rs in page_rects(a["position"]).items() for _, theirs in there.get(q, []) for r in rs):
            why = "over an annotation that is there"
        elif not mark and (page, _brief(a.get("comment"))) in words:
            why = "written there already"
        if why:
            left.append({"page": page_number(a), "text": ((a.get("text") if mark else a.get("comment")) or "")[:60], "reason": why})
        else:
            keep.append(a)
    return keep, left


def users_stay(a, o, fields, last):
    """What a rewrite leaves as the user changed it in one of the tool's annotations (`o`, as listed): the changes of theirs
    where the entry `a` says what the tool wrote last, so that only they have changed it. Their fields are taken out of
    `fields`, those the rewrite sets. [what they changed, as _user_changes names it]"""
    base, stay = _written_entry(last, o.get("key")), []
    if base is None:
        return stay
    changes, new = _user_changes(o, last), written_fields(dict(a, position=_stored_position(a)))
    # the same sentence, or a margin note whose words fit where they put it, laid out and not placed by the entry: its place is
    # not what the entry changes
    same = (new["text"] == base.get("text") if a["type"] in MARK_TYPES
            else a["type"] != "image" and not a.get("placed") and len(a.get("comment") or "") <= len(o.get("comment") or ""))
    for what in ("comment", "color", "text", "place"):
        if what in changes and CLASHES[what][0] in fields and (new[what] == base.get(what) or (what == "place" and same)):
            for f in CLASHES[what]:
                fields.pop(f, None)
            stay.append(what)
    if "tags_removed" in changes and "tags" in fields:
        add = [x for x in fields["tags"]["add"] if x not in changes["tags_removed"][0]]
        if add != fields["tags"]["add"]:
            fields["tags"] = dict(fields["tags"], add=add)
            stay.append("tags_removed")
        if not add and not fields["tags"]["remove"]:
            fields.pop("tags")
    return stay


def rewrite_plan(out, cfg, listing, last=None, note_html=None, restore=(), keep_all=False, strangers=()):
    """How a cleanup run rewrites the tool's annotations in place. Each new annotation is paired with at most one of the
    tool's annotations of the listing that it holds again: the same type and page, and (in this order of preference) the
    same text (a highlight or underline) or comment (a margin or sticky note) at the same place, the same place, the same
    text or comment, or rectangles over the old ones (_covers). A pair with nothing changed is kept as it is; one with changes is
    updated in the changed fields only (comment, colour, text, position with its sort index, and the page label unless
    the user set one; never the tags, whose other ones are the user's). The new
    annotations without a pair are created, the tool's annotations without one deleted, and with cleanup_external the
    external ones too. With note_replace, the tool's reading note this folder wrote and the user has not changed since is
    updated in place (note.update). What the user changed and the configuration did not stays theirs (users_stay), but
    for the keys of `restore`. `keep_all`: nothing is deleted (a configuration run again without cleanup), and a margin note whose
    entry is as it was is not moved because others came. One that another configuration wrote (`strangers`) is held again by its
    words only, not by its place. {"create": [indices of out], "update": [{key, index, fields}], "keep": [{key, index}],
    "remove": [keys], "note": {update: key} or None, "theirs": {key: [what the user changed and stays]}, "still": [keys of notes not moved], "reworded": [keys of
    notes that get other words under a tag or a colour of the user's], "left_in": [keys
    the configuration does not hold and `keep_all` keeps]}."""
    plan = {"create": list(range(len(out))), "update": [], "keep": [], "remove": [], "note": None, "theirs": {}, "still": [], "reworded": [], "left_in": []}
    anns = (listing or {}).get("annotations", [])
    if cfg.get("cleanup", False):
        free = [o for o in anns if set(o.get("tags") or []) & OWN_TAGS]
        page = lambda o: parse_position(o.get("position")).get("pageIndex")
        norm = lambda s: " ".join((s or "").split())
        body = lambda x: norm(x.get("text") if x.get("type") in MARK_TYPES else x.get("comment"))
        place = lambda a, o: (_same_position(a["position"], parse_position(o.get("position")))
                              or _same_position(_stored_position(a), parse_position(o.get("position"))))
        # one on the next line is another one, though the boxes of the two lines overlap by a few points
        over = lambda a, o: any(_covers(r, position_rects(parse_position(o.get("position"))))
                                for pos in (a["position"], _stored_position(a)) for r in position_rects(pos))
        # one the user changed (a tag, a colour) is the same only while its words are much the same: their change is about them
        alike = lambda a, o: (not _user_changes(o, last) or not body(o)
                              or difflib.SequenceMatcher(None, body(a), body(o), autojunk=False).ratio() >= 0.5)
        prints = [written_fields(dict(a, position=_stored_position(a))) for a in out]

        def written_as(what):   # the entry is the one the tool wrote as this annotation, whatever the user made of it since
            def test(a, o):
                base = _written_entry(last, o["key"])
                if base is None or base.get("type") != a["type"] or o["key"] in strangers:
                    return False
                if what == "entry":
                    return bool(a.get("entry")) and a["entry"] == base.get("entry")
                new, words = prints[next(i for i, x in enumerate(out) if x is a)], "text" if a["type"] in MARK_TYPES else "comment"
                if what == "place":
                    return new["place"] == base.get("place")
                return new[words] == base.get(words) and bool(body(a)) and not is_repeated(a)
            return test
        tests = [lambda a, o: bool(body(a)) and body(a) == body(o) and place(a, o), written_as("entry"), written_as("place"), written_as("words"),
                 lambda a, o: o["key"] not in strangers and place(a, o),
                 lambda a, o: bool(body(a)) and body(a) == body(o) and (not is_repeated(a) or over(a, o)), lambda a, o: o["key"] not in strangers and over(a, o) and alike(a, o)]
        paired = {}
        for test in tests:
            for i, a in enumerate(out):
                if i in paired:
                    continue
                o = next((o for o in free if o.get("type") == a["type"] and page(o) == a["position"]["pageIndex"] and test(a, o)), None)
                if o is not None:
                    paired[i] = o
                    free.remove(o)
        plan["create"] = [i for i in range(len(out)) if i not in paired]
        for i, o in sorted(paired.items()):
            a, fields = out[i], {}
            if (a.get("comment") or "") != (o.get("comment") or ""):
                fields["comment"] = a.get("comment", "")
            if (a.get("color") or "").lower() != (o.get("color") or "").lower():
                fields["color"] = a["color"]
            if a["type"] in MARK_TYPES and (a.get("text") or "") != (o.get("text") or ""):
                fields["text"] = a.get("text", "")
            if not place(a, o):
                fields.update(position=a["position"], sortIndex=a["sortIndex"])
            # the configuration has no page labels: one the user set stays, as their tags do (no field sets those)
            if a.get("pageLabel") and a["pageLabel"] != o.get("pageLabel") and "pageLabel" not in _user_changes(o, last):
                fields["pageLabel"] = a["pageLabel"]
            # the tool's own tags as the configuration now has them (its record says which it wrote); the user's stay
            had, want, now = set(_tool_tags(o["key"], last)), set(a.get("tags") or []), set(o.get("tags") or [])
            add, remove = sorted(want - now), sorted((had - want) & now)
            if add or remove:
                fields["tags"] = {"add": add, "remove": remove}
            theirs = [] if o["key"] in restore else users_stay(a, o, fields, last)
            if theirs:
                plan["theirs"][o["key"]] = theirs
            base = _written_entry(last, o["key"])
            if "comment" in fields and a["type"] not in MARK_TYPES and {"tags", "color"} & set(_user_changes(o, last)) and not alike(a, o):
                plan["reworded"].append(o["key"])   # their tag or colour is about the words it had
            if (keep_all and "position" in fields and a["type"] in ("text", "note") and not a.get("placed") and base
                    and prints[i]["comment"] == base.get("comment") and written_fields(o)["place"] == base.get("place")):
                fields = {k: v for k, v in fields.items() if k not in ("position", "sortIndex")}
                plan["still"].append(o["key"])
            (plan["update"].append({"key": o["key"], "index": i, "fields": fields}) if fields
             else plan["keep"].append({"key": o["key"], "index": i}))
        plan["remove"] = [o["key"] for o in free]
        if keep_all:
            plan["left_in"], plan["remove"] = plan["remove"], []
        elif cfg.get("cleanup_external"):
            plan["remove"] += [o["key"] for o in anns if o.get("isExternal") and not set(o.get("tags") or []) & OWN_TAGS]
        # what the listing said of each one it changes or removes: a write refuses the plan when one changed since
        named = {u["key"] for u in plan["update"]} | set(plan["remove"])
        # Two edits can have the same timestamp. Keep only the fields of the tool's entries at risk in this write.
        fields = ("type", "text", "comment", "color", "pageLabel", "sortIndex", "position", "tags")
        plan["seen"] = {}
        for o in anns:
            if o["key"] not in named:
                continue
            seen = plan["seen"][o["key"]] = {"version": o.get("version"), "modified": o.get("modified")}
            if set(o.get("tags") or []) & OWN_TAGS:
                seen["state"] = {f: o[f] for f in fields if f in o}
    # the note in place only while it is as the tool stored it: an image, markup or a title of the user's (its text the
    # same) sends it to the trash instead, where it can be restored
    if note_html and cfg.get("note_replace") and cfg.get("item_key"):
        only = cfg.get("note_title_prefix") or ""
        for n in (listing or {}).get("notes", []):
            noted = _noted(last, n.get("key"))
            if (noted and noted.get("html") and isinstance(n.get("html"), str) and _fingerprint(n["html"]) == noted["html"]
                    and set(n.get("tags") or []) & OWN_TAGS and (n.get("title") or "").startswith(only)):
                plan["note"] = {"update": n["key"], "expect": n["html"]}
                break
    return plan


def over_moved(out, plan, listing):
    """A layout warning on each margin note a rewrite writes anew or moves over one that stays where it is: where the user put it, or
    of the configuration run again without cleanup."""
    stay = {k for k, w in plan["theirs"].items() if "place" in w} | set(plan["still"]) | set(plan["left_in"])
    put = [o for o in (listing or {}).get("annotations", []) if o["key"] in stay and o["type"] in OBSTACLE_TYPES]
    moves = set(plan["create"]) | {u["index"] for u in plan["update"] if "position" in u["fields"]}
    for i in moves:
        a = out[i]
        if a["type"] not in ("text", "note") or a.get("layout_warning"):
            continue
        for o in put:
            pos = parse_position(o.get("position"))
            if pos.get("pageIndex") == a["position"]["pageIndex"] and any(
                    min(r[2], q[2]) - max(r[0], q[0]) > 2 and min(r[3], q[3]) - max(r[1], q[1]) > 2 for r in position_rects(a["position"]) for q in position_rects(pos)):
                a["layout_warning"] = f"over the margin note {o['key']}, which stays where it is: give this one a rect or another sentence, or shorten it"


def rewrite_counts(plan):
    return {"created": len(plan["create"]), "updated": len(plan["update"]), "kept": len(plan["keep"]), "removed": len(plan["remove"])}


def named_changes(plan, out, listing, most=12):
    """What a small rewrite adds, changes and deletes, each by its page and first words, so that who asked for it can compare it
    with what they meant; {} for a large one, whose counts say enough."""
    if not 0 < len(plan["create"]) + len(plan["update"]) + len(plan["remove"]) <= most:
        return {}
    there = {o["key"]: o for o in (listing or {}).get("annotations", [])}

    def name(a):
        note = "" if a["type"] in MARK_TYPES else "margin note " if a["type"] in ("text", "note") else "frame "
        return f"p.{page_number(a)} {note}“{_brief((a.get('text') if a['type'] in MARK_TYPES else '') or a.get('comment'))[:60]}”"
    fields = lambda u: ", ".join(sorted({"sortIndex": "position"}.get(f, f) for f in u["fields"]) if len(u["fields"]) == 1 else sorted(set(u["fields"]) - {"sortIndex"}))
    named = {"added": [name(out[i]) for i in plan["create"]], "changed": [f"{name(out[u['index']])}: {fields(u)}" for u in plan["update"]],
             "deleted": [name(there[k]) for k in plan["remove"] if k in there]}
    return {k: v for k, v in named.items() if v}


def changed_by_user(listing, last=None):
    """The tool's annotations of a listing that the user changed since the tool wrote them (_user_changes), with what they
    changed: a request may name one by a tag of the user's."""
    out = []
    for a in (listing or {}).get("annotations", []):
        changes = _user_changes(a, last) if set(a.get("tags") or []) & OWN_TAGS else {}
        if changes:
            out.append({"key": a["key"], "type": a["type"], "page": page_number(a), "text": _brief(a.get("text") or a.get("comment"))[:60],
                        "changes": _changes_text(changes)})
    return out


def compact_listing(listing, last=None):
    """Counts and the other annotations of a listing; the tool's own annotations are counted only, but for those the user
    changed (changed_by_user, against the output folder's last record `last`)."""
    anns = listing.get("annotations", [])
    own = [a for a in anns if set(a.get("tags") or []) & OWN_TAGS]
    others = [a for a in anns if not (set(a.get("tags") or []) & OWN_TAGS)]
    changed = changed_by_user(listing, last)
    return dict({"ok": True, "backend": listing.get("backend"), "attachmentKey": listing.get("attachmentKey"),
                 "annotations": len(anns), "own": len(own), "others": len(others),
                 "by_type": dict(collections.Counter(a["type"] for a in anns)),
                 "by_color": dict(collections.Counter(a.get("color") or "" for a in anns))},
                **({"changed_by_user": changed} if changed else {}),
                others_detail=[{"key": a["key"], "type": a["type"], "color": a.get("color"), "page": a.get("pageLabel"),
                                "text": (a.get("text") or a.get("comment") or "")[:60]} for a in others],
                notes=[{k: v for k, v in n.items() if k != "html"} for n in listing.get("notes", [])])


# the plugin's agent runs: --accept (or --allow-warnings) lets user_edit and cleanup_other through only for the keys the
# user confirmed in a message after the run that held them back, and a run notes the keys it held back for the plugin
PLUGIN_RUN = "SCHOLIUM_PLUGIN_RUN"   # "1" in the processes of the plugin's agent
CONFIRMED = "SCHOLIUM_CONFIRMED"     # "user_edit:K1,K2;cleanup_other:K3"
HELD_BACK = "SCHOLIUM_HELD_BACK"     # the file of the keys held back: {"user_edit": [...], "cleanup_other": [...]}
CONFIRM_KINDS = ("user_edit", "cleanup_other")
CONFIRMS = {"user_edit": "confirms deleting or overwriting their change", "cleanup_other": "confirms deleting those annotations"}


def _held_keys(warnings):
    """The keys the user_edit and cleanup_other findings name, by kind."""
    held = {}
    for w in warnings:
        if w["kind"] in CONFIRM_KINDS:
            keys = held.setdefault(w["kind"], [])
            keys += [k for k in w.get("keys") or [] if k and k not in keys]
    return held


def _unconfirmed(warnings, accepted, allow_warnings):
    """In a run of the plugin's agent, the keys of the user_edit and cleanup_other findings that --accept or --allow-warnings
    would let through though the user has not confirmed them: {kind: [keys]}."""
    if os.environ.get(PLUGIN_RUN) != "1":
        return {}
    confirmed = {}
    for part in os.environ.get(CONFIRMED, "").split(";"):
        kind, _, keys = part.partition(":")
        confirmed.setdefault(kind.strip(), set()).update(k.strip() for k in keys.split(",") if k.strip())
    out = {}
    for kind, keys in _held_keys(warnings).items():
        left = [k for k in keys if k not in confirmed.get(kind, set())]
        if left and (kind in accepted or allow_warnings):
            out[kind] = left
    return out


def refusal(kind, keys):
    return (f"{kind} is let through only once the user has confirmed it ({', '.join(keys)}): stop and ask the user; a later "
            f"message of theirs that {CONFIRMS[kind]} lets --accept {kind} through")


def _note_held(warnings, applied):
    """In a run of the plugin's agent, the keys of the user_edit and cleanup_other findings a run did not write, added to the
    plugin's file: the user's next message may confirm them."""
    path = os.environ.get(HELD_BACK)
    held = _held_keys(warnings) if path and applied is not True else {}
    if not held:
        return
    try:
        before = json.loads(read_text(path))
    except (OSError, ValueError):
        before = {}
    before = before if isinstance(before, dict) else {}
    for kind, keys in held.items():
        kept = [k for k in before.get(kind) or [] if isinstance(k, str)]
        before[kind] = kept + [k for k in keys if k not in kept]
    try:
        with open(path, "w", encoding="utf8") as f:
            json.dump(before, f)
    except OSError:
        pass


def version_note(html, prefix, existing_titles):
    """Existing notes are never deleted: if a note with this title prefix exists, the new note receives a versioned title."""
    same = [t for t in existing_titles if t and prefix and t.startswith(prefix)]
    if not same:
        return html, prefix
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html, flags=re.S | re.I)
    base = re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else prefix
    base = re.sub(r"\s*\(v\d+, \d{4}-\d{2}-\d{2}\)\s*$", "", base)
    new_title = f"{base} (v{len(same) + 1}, {datetime.date.today().isoformat()})"
    html = html[:m.start(1)] + new_title + html[m.end(1):] if m else f"<h1>{new_title}</h1>\n" + html
    return html, new_title


def note_title_from_html(html):
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html or "", flags=re.S | re.I)
    src = m.group(1) if m else re.sub(r"<br\s*/?>", "\n", html or "")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", src)).strip()[:200]


def note_body(html):
    """A note's text without its title (which carries the version) and without markup; Zotero wraps a saved
    note in <div data-schema-version="…">, which changes nothing here."""
    text = re.sub(r"<[^>]+>", " ", re.sub(r"<h1[^>]*>.*?</h1>", " ", html or "", count=1, flags=re.S | re.I))
    return re.sub(r"\s+", " ", htmllib.unescape(text)).strip()


def read_text(path):
    """A text file written by the agent; a byte-order mark (PowerShell 5 writes one) is dropped."""
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


PATH_NAMES = ('"pdf"', '"out_dir"', '"sentences"', '"note_html"', '"data_dir"')


def mended_json(text):
    """A JSON text an agent edited by hand without the slips that leave no doubt of what is meant: a comma behind the last
    entry of a list, two for one or none between two entries, and a backslash that is no escape (\\midrule)."""
    parts = re.split(r'("(?:[^"\\]|\\.)*(?:"|$))', text, flags=re.S)   # what is no string, a string, what is none ...
    for i, s in enumerate(parts):
        if i % 2 and i > 2 and parts[i - 1].strip() == ":" and parts[i - 2] in PATH_NAMES and re.match(r'"(?:[A-Za-z]:\\[^\\"]|\\\\[^\\"])', s):   # single backslashes
            parts[i] = re.sub(r"\\+", lambda m: "\\" * (4 if m.start() == 1 else 2), s)
            continue
        if i % 2:
            parts[i] = re.sub(r'\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4})|\\', lambda m: m[0] if len(m[0]) > 1 else "\\\\", s)
            continue
        s = re.sub(r",(\s*,)+", ",", s)
        s = re.sub(r",(\s*[}\]])", r"\1", s)
        s = re.sub(r"([}\]])(\s*)(?=[{\[])", r"\1,\2", s)
        if 0 < i < len(parts) - 1 and re.fullmatch(r"\s+|.*[}\]]\s*", s, flags=re.S):   # the next entry's name, or a string of a list
            s = re.sub(r"\s*$", lambda m: "," + m[0], s, count=1)
        parts[i] = s
    return "".join(parts)


def _once_each(pairs):
    """An object of a text; a name it has twice is of two entries that ran together, of which one would be lost."""
    twice = [k for k, n in collections.Counter(k for k, _ in pairs).items() if n > 1]
    if twice:
        raise ValueError(f"{twice[0]!r} is there twice in one entry, perhaps two that ran together (the one with {dict(pairs)!r:.120})")
    return dict(pairs)


def agents_json(path):
    """A JSON file the agent wrote (a configuration, a part of one), read through its slips (mended_json). ValueError with
    the line where it cannot be read."""
    text = read_text(path)
    try:
        return json.loads(text, object_pairs_hook=_once_each)
    except ValueError as e:
        try:
            return json.loads(mended_json(text), strict=False, object_pairs_hook=_once_each)
        except ValueError:
            line = getattr(e, "lineno", 0)
            near = [f"{n}: {s.strip()[:160]}" for n, s in enumerate(text.splitlines(), 1) if line - 1 <= n <= line]
            raise ValueError(f"{os.path.basename(path)} is no valid JSON: {e}; " + " / ".join(near)) from None


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------
PAGE_NUM_RE = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,7})$", re.I)
# headings as norm_str gives them: "7 References", "VII. REFERENCES", "Literature Cited" -> "7references", "vii.references", …
REFERENCES_RE = re.compile(r"(?:\d+(?:\.\d+)*|[ivxl]+)?\.?(?:supplementary|supporting|additional|methods|online|main)?(?:references(?:andnotes)?|bibliography|literature(?:cited)?|workscited|referencesandrecommendedreading"
                           r"|literatur(?:verzeichnis|hinweise|undquellen)?|quellen(?:undliteratur|verzeichnis)|bibliographie|références(?:bibliographiques)?|referencias(?:bibliográficas)?|bibliografía"
                           r"|riferimenti(?:bibliografici)?|bibliografia|referências(?:bibliográficas)?|список(?:использованной)?литературы|литература|(?:主要)?参考文献|引用文献|文献|參考文獻|참고문헌|인용문헌)[.:：]?"
                           r"(?:\(?(?:[ivx]{1,4}|\d{1,2}|cont(?:inued|\.|['’]d)?)\)?|[（(]?[续續][）)]?)?")   # on slides: References II, References (cont.)
CHECKLIST_RE = re.compile(r"(?:[a-z]|\d+)?\.?(?:neurips|icml|iclr|aaai|ijcai|acl|emnlp|naacl|cvpr|iccv|eccv|ml)?"
                          r"(?:paper|reproducibility|responsiblenlp(?:research)?)?checklist:?")
APPENDIX_RE = re.compile(r"(?:[a-z]|\d+)?\.?(?:technical)?(?:appendix|appendices|supplementa(?:ry|l))")
ROTATED_MARK = " (rotated: not annotatable)"   # in the page marker of a rotated page


# a line of text; place: its place among the page's lines; font and main: the font and the size most of it is set in
Row = collections.namedtuple("Row", "block text size bold box place font main")
UNFINISHED_RE = re.compile(r"[^.!?:;。！？：；．…][\"'”’)\]」』）】]*$")
SENTENCE_ENDED_RE = re.compile(r"[.!?:。！？：．][\"'”’)\]」』）】]*$")
CITED_RE = re.compile(r"[\[(]\d{1,3}(?:\s?[,–-]\s?\d{1,3})*[\])]")
# a numbered heading in (small) capitals, as IEEE, APS and ICLR set them at the size of the text: III. METHOD, 4.1 RESULTS ON
# BENCHMARK PDES. One word alone has to be a usual one or a long one: 2 CIFAR is the row of a table
CAPITAL_HEADING_RE = re.compile(r"(?:[IVX]{1,5}\.|(?:\d{1,2}|[A-Z])(?:\.\d{1,2})*\.?)\s+(?:[A-Z]{2,}[^a-z\d=]*[\s-][^a-z\d=]*[A-Z]{3,}[^a-z\d=]*|[A-Z][A-Z ]{7,}"
                                r"|METHODS?|MODELS?|THEORY|RESULTS|DATA|SETUP|SUMMARY|TRAINING|ANALYSIS)"
                                r"|APPENDIX(?:\s+[A-Z])?(?:\s*[:.]\s[^a-z]*)?|ACKNOWLEDGE?MENTS?|ABSTRACT|REFERENCES")
FLOAT_RE = re.compile(r"(?:Algorithm|Listing|Algorithmus|Algorithme|算法|アルゴリズム)\s*\d")   # set at the size of the text, and its lines too
FOOTNOTE_RE = re.compile(r"(?:\d{1,2}|[*†‡§¶])\s?[\"“(]?[A-Z]")   # one set at the size of the text, as in a small appendix
REFERENCE_RE = re.compile(r"(?<![\d.])(?:1[6-9]|20)\d\d(?![\d])|《|出版社|(?-i:\[\d{1,3}\]\s*[A-ZÀ-Þ\"“])|^\s*\[?1[\].]|\barXiv\b|\bdoi\b|\bpp?\.\s?\d|\bvol\.|\bet al\b|\bIn Proc|https?:", re.I)
MATH_FONT_RE = re.compile(r"CMEX|CMSY|CMMI|MSBM|MSAM|EUFM|Math|Symbol|Extension", re.I)
NUMBERED_RE = re.compile(r"(?:\d{1,2}(?:\.\d{1,2})*|[A-Z](?:\.\d{1,2})*|[IVX]{1,5})\.?")   # the number of a heading
FORMULA_RE = re.compile(r"[=≤≥≈∑∏∫∂√∈∝]|\(\d{1,3}[a-z]?\)\s*$")
# how an entry of the references starts ("[3] A", "[ABC+20]", "Smith, J.", "12. Smith JK,", "J. K. Smith,"), and what only an entry has
ENTRY_RE = re.compile(r"(?!(?:However|Later|Moreover|Furthermore|Finally|Thus|Hence|Recently|Here|First|Second|Third|Then|Also|Since|While|Although|In|For|From|With|By|As|On|At|To)\b)(?:\[(?:\d{1,3}|@?[A-Z][\w+@-]{1,14})\]\s*(?:[\"“A-ZÀ-Þ一-鿿]|$)|(?:\d{1,3}\.\s+)?(?:[A-ZÀ-Þ][\w'’-]+(?:\s[A-ZÀ-Þ][\w'’-]+)?(?:,\s+(?:[A-ZÀ-Þ]\.|[A-ZÀ-Þ][a-zß-ÿ]+[,.]?\s)|\s[A-Z]{1,3}[,.])"
                      r"|(?:[A-ZÀ-Þ]\.[\s-]?)+[A-ZÀ-Þ][^\s,]+(?:,| and\b| &|\.$)))")
ENTRY_SIGN_RE = re.compile(r"\bpp?\.\s?\d|\bdoi\b|\bIn: |https?:|\bvol\.\s?\d", re.I)
# works named as only running text names them: Kromp (1999) and, (Batary et al. 2015, (Kleijn and Sutherland 2003, 2015; Collins 2002);
# an entry has Kromp, B. (1999). or European Commission (2019). and a title behind it
NAMED_WORK_RE = re.compile(r"(?:\b[A-ZÀ-Þ][\w'’-]*[a-zß-ÿ]|et al\.) \((?:1[6-9]|20)\d\d[a-z]?(?:, (?:1[6-9]|20)\d\d[a-z]?)*\),? (?=[a-zß-ÿ])"
                           r"|\([^()]{0,60}(?:et al\.|\b(?:and|und|et|y|&) [A-ZÀ-Þ][\w'’-]+),? (?:1[6-9]|20)\d\d|\b(?:1[6-9]|20)\d\d[a-z]?; [A-ZÀ-Þ][^();]{2,50} (?:1[6-9]|20)\d\d[a-z]?[;)]")
# what stands behind the references by its name, on a line of its own or before its text
STATEMENT_RE = re.compile(r"(?-i:(?![a-z]))(?:(?:data|code|materials?)(?:,? (?:and|&) (?:code|data|materials?))* availability(?: statement)?|availability of (?:data|code|materials)[\w ,]*|acknowledge?ments?|funding(?: statement| information)?"
                          r"|(?:author|authors['’]|author['’]s) contributions?|credit author\w*[\w ]*|(?:competing|conflicting) (?:financial )?interests?|declaration of (?:competing |conflicting |financial )*interests?|conflicts? of interests?|ethic(?:s|al) (?:statement|approval)[\w ]*"
                          r"|publisher['’]s note|additional information|supplementary (?:information|materials?|data)|supporting information)(?:\s*(?:[.:：—–]|$)|\s+(?-i:[A-Z]))"
                          r"|(?:附\s?录|致\s?谢|作者简介|作者贡献|利益冲突|基金项目|付録|謝辞|부록|감사의 글)\s*[A-Z一二三四五]?(?:\s|[：:]|$)", re.I)
INITIAL_RE = re.compile(r"(?:[A-Z]\.[\s-]?)+[A-Z][\w'’-]+(?:,| and\b| &)")   # F. Rutherford and: no heading's letter
RAISED_CITATION_RE = re.compile(r"(?:[^\W\d_]|[)\]])[\"'”’)\]]*[.!?][\"'”’]?\s?\d{1,3}(?:\s?[,–-]\s?\d{1,3})*$")   # "as shown there.12,13": the sentence ended
EQUATION_NUMBER_RE = re.compile(r"\((?:[A-Z]{1,2}\.?)?\d{1,3}(?:\.\d{1,3})*[a-z]?[′']?\)")
FUNCTIONS = {"exp", "log", "sin", "cos", "tan", "tanh", "max", "min", "lim", "sup", "inf", "arg", "argmax", "argmin", "det", "diag", "softmax", "var", "cov", "rank", "span", "sign", "mod"}
LIST_ITEM_RE = re.compile(r"[•◦▪●○■□‣∙\uf020-\uf0ff]|[·*–—-]\s|[(（]?(?:\d{1,2}|[ivx]{1,4}|[a-z])(?:[.)]\s|[）、])")
NAMES_NEXT_RE = re.compile(r"(?:\b(?:in|see|and|of|from|by|to|with|the|or|on|as|per|than|also|both|cf\.|e\.g\.,?)|[(,;])$", re.I)   # a figure's name goes on
SECTION_NUMBER_RE = re.compile(r"(?:\d{1,2}|[A-Z])(?:\.\d{1,2})*\.?\s+[A-Z]")


# words that sentences are made with and entries of a list of references hardly have, and articles, which titles have too: of
# 6,400 stretches of 60 words of such lists 1 % had more than 10 % of them (an article counts half), of running text 85 %
TELLING = frozenset("""is are was were we our us this these those has have had be been can could may might will would it they their them not but
    which that also then there when where because however thus each such he she his her him who if does do did so its all must should i you your
    ist sind war waren wird werden wurde wurden nicht wir sich auch hat haben kann können dass diese dieser dieses
    est sont nous cette ces qui que été pas ont peut elle es son se fue esta este estos han puede nos são não foi isso pode
    è sono che questo questa non più può это что не мы был была были является может его их""".split())


ARTICLES = frozenset("the der die das den dem le la les el los las il gli".split())


def _reads_as_text(text, share=0.1):
    """Whether some lines read as running text, by the words that only sentences have; in Chinese and Japanese by their full
    stops, which entries of a list of references do not have."""
    han = len(HAN_RE.findall(text))
    words = re.findall(r"[^\W\d_]+", HAN_RE.sub(" ", text).lower())
    if han > 2 * len(words):
        return text.count("。") * 90 >= han
    hangul = len(re.findall("[가-힣]", text))
    if hangul * 2 > len(re.findall(r"[^\W\d_]", text)):   # a statement in Korean ends in 다
        return text.count("다.") * 50 >= hangul
    return len(words) >= 6 and sum(w in TELLING for w in words) + sum(w in ARTICLES for w in words) / 2 >= share * len(words)


def _is_prose(text, n=3):
    """Whether a piece of a line is running text: at least half of its words are written out, `n` of them, or it is
    Chinese or Japanese."""
    words = [w.strip("()[]\"'“”‘’«»„,.;:").replace("-", "").replace("–", "") for w in text.split()]
    full = sum(len(w) > 1 and w.isalpha() and w[1:].islower() for w in words)
    return (full >= n and full * 2 >= len(words)) or len(HAN_RE.findall(text)) >= 2 * n


def _starts_lower(text):
    """Whether a line starts with a word in lower case, of two letters or more, or with an article of one."""
    word = re.match(r"[(\[\"'“‘«„]*([^\W\d_]{2,}|[aeoyàè](?=\s+[^\W\d_]{2,}))", text)
    return bool(word) and word[1].islower()


def line_numbers(lines):
    """Which of a page's lines, as (text, box), are the numbers a manuscript has beside its lines: five or more under each
    other close to the text's edge, each one or five more than the one above, and beside lines of running text that fill
    their column. The number columns of a table, the years of a chronology and the pages of a contents list stand beside
    lines of any length, or beside other cells, and those of a list beside some lines only."""
    text = [(t, b) for t, b in lines if len(t) > 25]
    if len(text) < 8:
        return set()
    left, right = sorted(b[0] for _, b in text)[len(text) // 10], sorted(b[2] for _, b in text)[-1 - len(text) // 10]
    level = lambda a, b: min(a[3], b[3]) - max(a[1], b[1]) > 0.4 * min(a[3] - a[1], b[3] - b[1])
    found = set()
    for edge in (0, 2):
        columns = collections.defaultdict(list)
        for i, (t, b) in enumerate(lines):
            if t.isdigit() and len(t) <= 4 and (left - 90 < b[2] <= left + 1 or right - 1 <= b[0] < right + 90):
                columns[round(b[edge] / 3)].append((b[1], int(t), i))
        for at in list(columns):
            column = sorted(columns[at] + columns.get(at + 1, []))
            steps = [b[1] - a[1] for a, b in zip(column, column[1:])]
            step = 1 if steps.count(1) >= steps.count(5) else 5
            if len(column) < 5 or steps.count(step) < 0.8 * len(steps):
                continue
            heights = sorted({round(b[1]) for _, b in text if column[0][0] - 3 <= b[1] <= column[-1][0] + 3})
            printed = sum(1 for a, b in zip([-9.0] + heights, heights) if b - a > 3)
            if len(column) * step < 0.6 * printed:   # the numbers of a list, not of every line
                continue
            if all(1800 <= n <= 2100 for _, n, _ in column):   # years
                continue
            beside = [[(t, b) for k, (t, b) in enumerate(lines) if k != i and level(b, lines[i][1])] for _, _, i in column]
            rows = [r for r in beside if any(len(t) > 25 for t, _ in r)]
            full = [r for r in rows if max(b[2] for _, b in r) >= right - 0.15 * (right - left)]
            cells = [r for r in rows if sum(len(t) <= 12 for t, _ in r) >= 2]
            if len(rows) >= 0.6 * len(column) and len(full) >= 0.6 * len(rows) and len(cells) <= 0.2 * len(rows):
                found.update(i for _, _, i in column)
    return found


class LineFlow:
    """Which lines of a page go on with the sentence of the line before them though PyMuPDF puts them into another block: the
    rest of a line behind a formula's indices, the next line of text set with wide spacing (a manuscript, a thesis; more
    than one and a half times the font size starts a block), and the top of the next column."""

    def __init__(self, rows, sizes, height, spread=0.04):
        self.sizes = sizes     # those the page's running text is set in: a long abstract beside the main text
        self.spread = spread   # how far the sizes of one text may lie apart
        self.height, self.first = height, rows[0].place if rows else 0
        long = [r for r in rows if any(abs(r.size - s) <= 1 for s in sizes) and r.box[2] - r.box[0] >= 18 * r.size]
        self.ends, self.starts = sorted(r.box[2] for r in long), sorted(r.box[0] for r in long)
        # the pitch of widely spaced text, and whether its lines go on with each other: most that follow an unfinished one
        # start with a small letter, as the lines of slides, lists and tables do not
        pairs = [(a, b, b.box[3] - a.box[3]) for a, b in zip(rows, rows[1:]) if b.place == a.place + 1 and self.alike(a, b, ()) and self.under(a, b)]
        wide = [(a, b, d) for a, b, d in pairs if 1.4 * a.size < d <= 3.3 * a.size]
        pitches = collections.Counter(round(d) for _, _, d in wide)
        best = max(pitches, key=lambda d: sum(pitches[d + k] for k in (-1, 0, 1)), default=None)
        self.pitch = best if best is not None and sum(pitches[best + k] for k in (-1, 0, 1)) >= 3 else None
        after = [b for a, b, d in wide if self.pitch and abs(d - self.pitch) <= 1.5 and self.unfinished(a.text)]
        small = sum(not re.match(r"[(\[\"'“‘]*[A-ZÀ-ÞА-Я]", b.text) for b in after)
        self.prose = bool(after) and small * 5 >= len(after) * 3

    def alike(self, a, b, fonts):
        """Whether two lines are set alike: the same size, and the font of the line before or another one of its paragraph."""
        return (abs(a.main - b.main) <= self.spread * max(a.main, b.main)
                and (a.font == b.font or b.font in fonts or bool(HAN_RE.search(a.text) and HAN_RE.search(b.text))))   # its digits and Latin words have another font

    @staticmethod
    def under(a, b):
        """The upper one may start farther right: behind the head of its paragraph, which is a line of its own."""
        return b.box[3] > a.box[3] and -4 * a.size <= a.box[0] - b.box[0] <= 20 * a.size

    @staticmethod
    def unfinished(text):
        end = text[-160:]
        return bool((UNFINISHED_RE.search(end) and not RAISED_CITATION_RE.search(end)) or ABBREV_RE.search(end.rstrip("\"'”’)]")))

    def full(self, row):
        """Whether the line runs up to the right edge of a column (within a long word of where three lines of text end)."""
        x, size = row.box[2], row.size
        at = lambda v: bisect.bisect_left(self.ends, v)
        near = lambda e: at(e + 1.5 * size + 0.01) - at(e - 1.5 * size) >= 3
        return any(near(e) for e in dict.fromkeys(self.ends[at(x - 2 * size):at(x + 6 * size + 0.01)]))

    def is_text(self, para):
        """Whether a paragraph (of paged_paragraphs) is of the page's running text, not a footnote or a caption."""
        return para[2] == "para" and any(abs(para[4].main - s) <= self.spread * s for s in self.sizes) and not CAPTION_RE.match(para[1])

    def flush(self, row):
        """How many long lines start where the line does: at the left edge of a column. A label or a cell stands elsewhere."""
        return bisect.bisect_right(self.starts, row.box[0] + 1) - bisect.bisect_left(self.starts, row.box[0] - 1)

    def goes_on(self, before, row, text, lines, fonts):
        """before: the line above, the last one of a paragraph of `lines` lines whose text is `text`, set in `fonts`."""
        if row.place != before.place + 1:   # something stands between them, as it does in the text a phrase is looked for in
            return False
        a, b = before.box, row.box
        high = min(a[3] - a[1], b[3] - b[1])
        if min(a[3], b[3]) - max(a[1], b[1]) > 0.3 * high:   # the same line of print
            return -1.6 * before.size <= b[0] - a[2] < 0.8 * before.size
        named = bool(CAPTION_RE.match(row.text))   # "shown in" / "Fig. 2.": no caption
        if named and not (NAMES_NEXT_RE.search(text) and self.under(before, row) and not CAPTION_RE.match(text)):
            return False
        if not self.alike(before, row, fonts) or LIST_ITEM_RE.match(row.text) or not self.unfinished(text):
            return False
        lower, chinese = named or _starts_lower(row.text) or bool(CITED_RE.match(row.text)), bool(HAN_RE.search(text[-8:]))
        caption = bool(CAPTION_RE.match(text))   # its lines are close; the text goes on elsewhere, below it or in the next column
        if caption and not re.search("[a-z]{2}", text + row.text):   # TABLE I IN CAPITALS, its lines centred
            return self.full(before) and 0 < b[3] - a[3] <= 1.6 * max(before.size, row.size) and abs(a[0] + a[2] - b[0] - b[2]) <= 6
        if caption and chinese and HAN_RE.search(row.text):
            lower = True
        if not lower and (CAPTION_RE.match(text) or (lines == 1 and SECTION_NUMBER_RE.match(text))):
            return False
        if not self.full(before) or not _is_prose(" ".join(before.text.split()[-8:])):
            return False
        words = row.text.split()[:8]
        if caption and not (self.under(before, row) and b[3] - a[3] <= max(1.5 * before.size, (self.pitch or 0) + 1.5)):
            return False
        if self.under(before, row):
            # A subscript lowers the bottom of its line. The tops still show the usual pitch.
            wide = self.pitch is not None and (abs(b[3] - a[3] - self.pitch) <= 1.5 or
                                               (chinese and HAN_RE.match(row.text) and abs(b[1] - a[1] - self.pitch) <= 1.5))
            close = _starts_lower(row.text) and b[3] - a[3] <= 1.5 * before.size
            if lines == 1 and before.place == self.first and not wide and not caption and not close:   # a running head
                return False
            if wide and (chinese or ((lower or self.prose) and _is_prose(" ".join(words), 1))):
                return True
            return ((lower or (chinese and bool(HAN_RE.match(row.text)))) and b[3] - a[3] <= 2.4 * before.size
                    and (_is_prose(" ".join(words), 1 if SENTENCE_ENDED_RE.search(row.text) else min(3, len(words))) or bool(CITED_RE.match(row.text))))
        return self.next_column(before, row) and self.resumes(self, before, row, chinese)

    @staticmethod
    def next_column(a, b):
        return b.box[1] < a.box[1] and b.box[0] > a.box[0] + 8 * a.size

    def resumes(self, flow, before, row, chinese):
        """Whether a line at the top of a column or page goes on with the text broken off in the line before (of `flow`), as
        far as the line itself tells: words in lower case, or Chinese, from the left edge of the text up to the right one or to
        the end of the sentence. The labels of a figure, the cells of a table and a running head stand elsewhere or are shorter."""
        words, ended = row.text.split()[:8], bool(SENTENCE_ENDED_RE.search(row.text) or RAISED_CITATION_RE.search(row.text))
        if LIST_ITEM_RE.match(row.text) or not (_starts_lower(row.text) or (chinese and (ended or HAN_RE.search(row.text))) or (ended and CITED_RE.match(row.text))):
            return False
        return ended or (_is_prose(" ".join(words), min(3, len(words))) and (self.full(row) or flow.full(row)) and bool(self.flush(row) or flow.flush(row)))


def extract_paragraphs(pdf_path, pages=None, keep_references=False):
    """The paragraphs of paged_paragraphs."""
    return paged_paragraphs(pdf_path, pages, keep_references)[0]


def cut_after(text, n):
    """A text's shortest beginning with `n` of its characters as norm_str counts them, and the rest."""
    for i, c in enumerate(text):
        if n <= 0:
            return text[:i], text[i:]
        n -= len(norm_str(c))
    return text, ""


def split_at_break(a, b, kept=()):
    """The text of a page's last paragraph and of the one it goes on with on the next page: (its sentences before the one the
    break cuts, that one's two pieces, the rest of the second paragraph); None when no sentence runs over the break."""
    length, start = len(norm_str(a)), 0
    before = []
    for sentence in split_sentences(over_line(a, b, kept)):
        end = start + len(norm_str(sentence))
        if start < length < end:
            first, (second, rest) = cut_after(a, start)[1], cut_after(b, end - length)
            return before, (first.strip(), second.strip()), rest.strip()
        if end > length:
            break
        before.append(sentence)
        start = end
    return None


PASSED_OVER = 14   # how many paragraphs may stand between the two pieces of a sentence: footnotes, floats and their labels


def runs_over(flow, paras, i, after, others, start):
    """Where the text of a page's paragraph `i` goes on, in the middle of a sentence, beyond what stands between: footnotes,
    captions and other words set smaller or in another font, a head, the labels of a figure, the cells of a table. (The place
    among the paragraphs `others` from `start` on, the boxes of the line before the break and of the one after it), or None.
    flow, after: the LineFlow of either page; the same one for the next column of the page."""
    if not flow.is_text(paras[i]):
        return None
    _, text, _, _, end, fonts = paras[i]
    body = lambda q: (q[2] == "para" and abs(q[4].main - end.main) <= flow.spread * end.main and not CAPTION_RE.match(q[1])
                      and not FLOAT_RE.match(q[1]))
    if not flow.unfinished(text) or not flow.full(end) or not _is_prose(" ".join(end.text.split()[-8:])):
        return None
    chinese = bool(HAN_RE.search(text[-8:]))
    for j, q in enumerate(others[start:start + PASSED_OVER], start):
        first = q[3]
        if q[2] == "marker":
            return None
        if not body(q) or (after is flow and FOOTNOTE_RE.match(q[1])):
            continue
        same = first.font == end.font or first.font in fonts or (chinese and (HAN_RE.search(first.text) or SENTENCE_ENDED_RE.search(first.text)))
        if same and (after is not flow or flow.next_column(end, first)) and after.resumes(flow, end, first, chinese):
            return j, end.box, first.box
        if FORMULA_RE.search(q[1]) and not _is_prose(q[1]):   # the text stops at a formula
            return None
        # another line at the left edge in the font of the text: the text that stands here. Not a running head: one line at the
        # top of the page, with a gap below
        head = (after is not flow and j <= 1 and first is q[4] and not _starts_lower(q[1]) and not SENTENCE_ENDED_RE.search(q[1])
                and j + 1 < len(others) and others[j + 1][3] and others[j + 1][3].box[1] - first.box[3] > 0.9 * first.size)
        algorithm = any(FLOAT_RE.match(x[1]) for x in others[max(start, j - 12):j])
        if same and not head and not algorithm and max(after.flush(first), flow.flush(first)) > 2:
            return None
    return None


def _is_piece(q):
    """Whether a paragraph (of paged_paragraphs) is a piece of a formula or a cell of a table: hardly a word in it."""
    if q[2] != "para" or len(q[1]) >= 60:
        return False
    if re.fullmatch(EQUATION_NUMBER_RE.pattern + r"|\([a-z]{1,3}\)|[^\w\[]{1,3}", q[1]):   # its number, a large bracket or a full stop
        return True
    words = [w for w in re.findall(r"[^\W\d_]{3,}", q[1]) if w not in FUNCTIONS]
    return (len(words) < 2 and len(HAN_RE.findall(q[1])) < 4 and not CAPTION_RE.match(q[1]) and not CITED_RE.match(q[1])
            and not SENTENCE_ENDED_RE.search(q[1]) and not LIST_ITEM_RE.match(q[1]) and not re.match(r"\d{1,3}:\s", q[1]))   # nor a step of an algorithm


def whole_formulas(paras):
    """The paragraphs with the pieces of a formula that stand together as one (its fractions, the bounds of its sums and its
    number have a block each), and so the cells of a table that stand on one line. Formulas below each other stay apart."""
    out, run = [], None   # run: the box of the pieces that the last paragraph is made of, and their largest size
    related = lambda s: bool(re.search(r"[=≤≥≈<>←→∈∼≡]", s))
    worded = lambda s: any(w not in FUNCTIONS for w in re.findall(r"[^\W\d_]{3,}", s))
    for q in paras:
        if not _is_piece(q):
            out.append(q)
            run = None
            continue
        b, size = q[3].box if q[3] is q[4] else tuple(f(x, y) for f, x, y in zip((min, min, max, max), q[3].box, q[4].box)), q[4].size
        if run and len(out[-1][1]) + len(q[1]) < 200:
            a, large = run
            text = out[-1][1]
            high = min(a[3], b[3]) - max(a[1], b[1])
            beside = high > 0.5 * min(a[3] - a[1], b[3] - b[1])
            if beside:
                fits = True
            elif not re.search(r"[^\W\d_]|[=+∑∫∏√]", text + q[1]) or re.search(r"(?:^|\s)" + EQUATION_NUMBER_RE.pattern + "$", text):
                fits = False   # rows of numbers; the formula above has its number
            else:   # over or under it, close by: no second formula, nor a second word
                small = size < 0.85 * large
                fits = high > -0.5 * size and not (related(text) and related(q[1]) and not small) and not (worded(text) and worded(q[1]))
            # its number stands at the edge of the column
            if fits and max(a[0], b[0]) - min(a[2], b[2]) < (30 if beside and EQUATION_NUMBER_RE.fullmatch(q[1]) else 6) * size:
                last = out[-1]
                run = tuple(f(x, y) for f, x, y in zip((min, min, max, max), a, b)), max(large, size)
                out[-1] = [last[0], text + " " + q[1], "para", last[3]._replace(box=run[0]), q[4]._replace(box=run[0]), last[5] | q[5]]
                continue
        out.append(q)
        run = b, size
    return out


def paged_paragraphs(pdf_path, pages=None, keep_references=False):
    """([(page number, [(kind, text), ...], rotated), ...] with kind "heading", "para" or "marker".

    Lines are de-hyphenated and ligatures expanded with the same rules the matcher uses, so a phrase
    copied from this output matches. Running headers and footers (lines recurring on most pages) and
    standalone page numbers are dropped; the bibliography between the References heading and the next
    heading (judged by font size and weight) is replaced by a marker line unless keep_references is set,
    and so is a paper checklist after the bibliography, from its heading to the next appendix heading or the end.

    Second, the paragraphs that go on beyond a page break or, over a footnote or a float, in the next column: {(page number,
    place): (page number, place, box of the line before, box of the line after)}; third, the paper's words with a hyphen
    (compounds)."""
    doc = pymupdf.open(pdf_path)
    sel = list(range(len(doc))) if not pages else [p - 1 for p in pages if 1 <= p <= len(doc)]
    page_rows, weighted, mean = [], [], {}
    for p in sel:
        rows, place, found = [], 0, []
        for bi, block in enumerate(text_lines(doc[p])):
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                txt = re.sub(r"\s+", " ", CONTROL_RE.sub("", "".join(s.get("text", "") for s in spans))).strip()
                if txt:
                    found.append((bi, line, spans, txt))
        beside = line_numbers([(txt, line.get("bbox") or (0.0, 0.0, 0.0, 0.0)) for _, line, _, txt in found])
        for n, (bi, line, spans, txt) in enumerate(found):
            if n not in beside:   # as PageIndex reads the page
                place += 1
                dx, dy = line.get("dir", (1, 0))
                if abs(dx - 1) > 0.01 or abs(dy) > 0.01:
                    continue                      # vertical text, e.g. an arXiv stamp in the margin
                # without the large signs of a formula in the line
                written = [s for s in spans if re.search(r"[^\W\d_]", s.get("text", "")) and not MATH_FONT_RE.search(s.get("font", ""))] or spans
                size = max((s.get("size", 0.0) for s in written), default=0.0)
                bold = bool(written) and all(s.get("flags", 0) & 16 for s in written)
                font = collections.Counter()
                for s in spans:
                    font[(s.get("font", ""), s.get("size", 0.0))] += len(s.get("text", "").strip())
                mean[(p, place)] = sum(size * n for (_, size), n in font.items()) / max(1, sum(font.values()))
                rows.append(Row(bi, txt, size, bold, line.get("bbox") or (0.0, 0.0, 0.0, 0.0), place, *font.most_common(1)[0][0]))
                weighted.append((size, len(txt)))
        page_rows.append(rows)
    weighted.sort()
    total, acc, body_size = sum(w for _, w in weighted), 0, 10.0
    for size, w in weighted:                      # length-weighted median font size = the body text
        acc += w
        if acc >= total / 2:
            body_size = size; break

    def one_line(a, b):
        return bool(a) and min(a.box[3], b.box[3]) - max(a.box[1], b.box[1]) > 0.7 * min(a.box[3] - a.box[1], b.box[3] - b.box[1])

    # the sizes running text is set in: of the paper (the main text, a long appendix), and of a page (an abstract)
    def text_sizes(rows):
        sizes, count = collections.Counter(), collections.Counter()
        for r in rows:
            if _is_prose(r.text, 4):
                sizes[round(r.main, 1)] += len(r.text)
                count[round(r.main, 1)] += 1
        one, lines = collections.Counter(), collections.Counter()
        for s, n in sizes.most_common():   # microtype varies a size by a hundredth: they count as the commonest of them
            near = next((q for q in one if abs(q - s) <= 0.02 * q), s)
            one[near] += n
            lines[near] += count[s]
        return one, lines, sizes
    of_paper, _, exact = text_sizes([r for rows in page_rows for r in rows])
    # the text layer of a scan gives every line, or word, a size of its own, a little off: many sizes round the commonest one
    common = max(of_paper, key=of_paper.get, default=body_size)
    round_it = {s: n for s, n in exact.items() if abs(s - common) <= 0.07 * common}
    scan = sum(n >= 0.03 * sum(round_it.values()) for n in round_it.values()) >= 6
    spread, larger = (0.08, 0.13 * body_size) if scan else (0.04, 0.8)
    if scan:
        page_rows = [[r._replace(size=mean[(p, r.place)], main=mean[(p, r.place)]) for r in rows] for p, rows in zip(sel, page_rows)]
    of_paper = {s for s, n in of_paper.items() if n >= 0.15 * sum(of_paper.values())} or {body_size}

    def heading(rows, i, top, text):
        """Whether a line of a page is (a part of) a heading: set larger than all running text (`top`) or in bold, as its whole
        run of lines set alike is; not a paragraph, a formula, a number of a table or the label of a figure."""
        row = rows[i]
        big = row.size >= top + larger
        if re.match(r"\(?(?:https?://|www\.)\S+$", row.text):   # an address on a line of its own
            return False
        if not big and not (row.bold and row.size >= (1 - spread) * text):
            return False
        def goes_on(r, s):   # in one block, or (widely spaced text) in the next one with the sentence
            return (r.bold == s.bold and abs(r.size - s.size) < 0.2
                    and (r.block == s.block or (_starts_lower(s.text) and LineFlow.unfinished(r.text) and 0 < s.box[3] - r.box[3] < 3 * r.size)))
        a = b = i
        while a and goes_on(rows[a - 1], rows[a]):
            a -= 1
        while b + 1 < len(rows) and goes_on(rows[b], rows[b + 1]):
            b += 1
        run = rows[a:b + 1]
        words, n = " ".join(r.text for r in run), len({round(r.box[3]) for r in run})
        if NUMBERED_RE.fullmatch(row.text) and i + 1 < len(rows) and one_line(row, rows[i + 1]) and not NUMBERED_RE.fullmatch(rows[i + 1].text):
            return b > i or heading(rows, i + 1, top, text)   # its number, with a space behind it
        if len(row.text) >= 90 or n > 4 or not (re.search(r"[^\W\d_]{3,}|[가-힣]{2}", words) or len(HAN_RE.findall(words)) >= 2):
            return False
        numbered = bool(re.match(NUMBERED_RE.pattern + r"\s", words))
        if _starts_lower(words) or (FORMULA_RE.search(words) and not numbered):
            return False
        if not SENTENCE_ENDED_RE.search(words):
            return True
        return n <= 2 and (big or words.endswith("?") or numbered or not _is_prose(words, 5))

    by_page = dict(zip(sel, page_rows))

    def numbered(text):
        return bool(re.match(NUMBERED_RE.pattern + r"(?:\s+(?![a-z])|$)", text)) and not INITIAL_RE.match(text) and not re.fullmatch(r"[A-Z]\.|\d{1,3}\.", text)

    def after(p, rows, i, n=16):
        """The next lines from one on, here and on the next page, up to a heading: a line larger than most, or a numbered one in bold."""
        lines = (rows[i:] + by_page.get(p + 1, []))[:n]
        common = collections.Counter()   # the size most of their letters have, not the numbers beside a program
        for r in lines:
            common[round(r.size, 1)] += len(r.text)
        end = next((k for k, r in enumerate(lines) if k and (r.size >= common.most_common(1)[0][0] + larger or (r.bold and numbered(r.text) and not ENTRY_RE.match(r.text)))), len(lines))
        return lines[:end]

    def signs(lines):
        return sum(bool(REFERENCE_RE.search(r.text)) for r in lines)

    def prose(lines, share=0.1):
        """Whether lines are running text and no references, which have a year and the like in most of theirs. A few words may be
        a title: "Attention is all you need"."""
        text, many = " ".join(r.text for r in lines), signs(lines) / max(1, len(lines))
        if len(HAN_RE.findall(text)) >= 60:
            return many < 0.3 and _reads_as_text(text)
        return len(text.split()) >= 25 and _reads_as_text(text, 0.2 if many >= 0.6 else share)

    def contents(lines):
        """Whether lines are a table of contents: with dots, or page numbers, which do not count 1, 2, 3 as the entries of a list."""
        alone = [int(r.text) for r in lines if re.fullmatch(r"\d{1,3}", r.text)]
        dots = sum(bool(re.search(r"(?:[.·]\s?){5,}", r.text)) for r in lines)
        run = {}
        for n in alone:
            run[n] = max(run.get(n, 0), run.get(n - 1, 0) + 1)
        listed = max(run.values(), default=0) >= max(2, 0.7 * len(alone)) and (min(alone) < 3 or signs(lines) * 6 >= len(lines))   # not the lines of a program
        return dots + (0 if listed else len(alone)) >= max(3, len(lines) / 5)

    def cites(p, rows, i):
        """Whether references follow a line: a year, a number in brackets and the like in the next lines, here or on the next
        page, and not the words of running text, which may cite as often."""
        lines = after(p, rows, i)
        return not lines or (signs(lines) * 6 >= len(lines) and not contents(lines) and not prose(lines) and not names_works(lines))

    def names_works(lines):
        """Whether lines are text that names a work in every few lines, as a section on the literature does."""
        return len(NAMED_WORK_RE.findall(" ".join(r.text for r in lines))) >= max(2 if len(lines) > 5 else 1, len(lines) / 5) and not re.match(r"\[|\(?1\b", lines[0].text)

    def lists(p, rows, i, top, text):
        """Whether a line with the word is the heading of the references. One set as a heading is, unless a table of contents or
        running text follows; another one when references follow. Not the head of a table's column."""
        beside = [rows[k] for k in (i - 1, i + 1) if 0 <= k < len(rows) and one_line(rows[i], rows[k])]
        if any(not NUMBERED_RE.fullmatch(r.text) for r in beside):
            return False
        for r in beside:   # nor an entry of a table of contents: its page stands behind it, with those of the others above or below
            if r.box[0] >= rows[i].box[2] and any(q is not r and NUMBERED_RE.fullmatch(q.text) and abs(q.box[2] - r.box[2]) < r.size for q in rows[max(0, i - 8):i + 9]):
                return False
        def cell(r):   # a table read column by column: something short stands beside it, not the next word of the line
            return len(r.text) <= 40 and any(len(q.text) <= 25 and q is not r and one_line(r, q) and max(q.box[0] - r.box[2], r.box[0] - q.box[2]) > 1.5 * r.size for q in rows)
        if rows[i].size < top + larger and cell(rows[i]) and sum(map(cell, rows[i + 1:i + 4])) >= 2:
            return False
        lines = after(p, rows, i, 17)[1:]
        # the entry of a table of contents above the introduction, or a section on the literature, has the real one after it
        later = any(REFERENCES_RE.fullmatch(norm_str(r.text)) and cites(q, page, k + 1) for q, page in by_page.items() if q >= p for k, r in enumerate(page) if (q, k) > (p, i))
        if lines and cites(p, rows, i + 1):
            return True
        if not heading(rows, i, top, text) or contents(lines) or re.match(r"\d+\.\d", rows[i].text):   # 4.4 Bibliography may tell how to make one
            return False
        if not lines:   # the heading of its first part below it
            below = after(p, rows, i + 1, 17)[1:]
            return ((not later or i + 1 == len(rows)) and signs(below) * 6 >= len(below) and not contents(below) and not _reads_as_text(" ".join(r.text for r in below)))
        if re.search("notes|reading", norm_str(rows[i].text)) and signs(after(p, rows, i, 40)):   # References and Notes
            return True
        if names_works(lines):
            return False
        return not (later and not signs(lines)) and not prose(lines, 0.1 if later else 0.2 if signs(lines) * 6 >= len(lines) else 0.14)

    def entry(p, rows, i, top):
        """Whether a line among the references that looks like a heading is of them: an entry's number, names or title in bold, or
        the heading of a part of them. Not when running text follows, or neither text nor references (a table, a list): what
        follows the references is kept in doubt."""
        row = rows[i]
        if re.match(r"\[\d", row.text) or ENTRY_SIGN_RE.search(row.text):
            return True
        lines = after(p, rows, i, 17)[1:]
        large = numbered(row.text) or row.size >= top + larger
        least = 2 if numbered(row.text) else 1   # a table may have years too, and text may cite in every line
        if not large and (not lines or ENTRY_RE.match(row.text) or re.fullmatch(r"\d{1,3}\.", row.text)):   # the title of the last one, names, a number
            return not prose(lines)
        if not signs(lines) or signs(lines) * 6 < len(lines) or prose(lines) or names_works(lines):
            return False
        if len(lines) >= 6 and _reads_as_text(" ".join(r.text for r in lines)):   # text that cites in every sentence
            least = 3
        return sum(bool(ENTRY_RE.match(r.text)) for r in lines) >= least

    def resumes(p, rows, i):
        """Whether the references go on behind a figure or a table that stands among them, here or behind a page or two of them."""
        rest = []
        for q in (p, p + 1, p + 2, p + 3):
            page = by_page.get(q, [])
            start = i + 1 if q == p else 0
            other = next((k for k in range(start, len(page)) if REFERENCES_RE.fullmatch(norm_str(page[k].text)) and not any(
                0 <= n < len(page) and one_line(page[k], page[n]) and not NUMBERED_RE.fullmatch(page[n].text) for n in (k - 1, k + 1))), None)
            rest += page[start:other]
            if other is not None:   # another list; the head of a table's column is none
                break
        rest = [r for r in rest if not refs_size or abs(r.main - refs_size) < larger]
        return any(sum(bool(ENTRY_RE.match(r.text)) for r in rest[k:k + 12]) >= 2 and signs(rest[k:k + 12]) >= 3 and not prose(rest[k:k + 12]) for k in range(0, len(rest), 6))

    def unheaded(p, rows, i):
        """Whether a list of references without a heading starts here, as in the journals of the APS: [1], [2] and [3] one after
        the other."""
        if not re.match(r"\[1\]\s*[^\W\d_a-z]", rows[i].text) or not cites(p, rows, i):
            return False
        starts = [int(m[1]) for r in rows[i:] + by_page.get(p + 1, []) for m in [re.match(r"\[(\d{1,3})\]", r.text)] if m]
        count = next((k for k, n in enumerate(starts) if n != k + 1), len(starts))
        return count >= (3 if p + i / len(rows) >= 0.25 * len(doc) else 10)   # the introduction may list a few works

    def prose_follows(p, rows, i):
        """Whether running text starts here, behind the references: an appendix or a biography whose heading is not told. It is
        in the size of the text where the references are smaller, or a dozen lines, or fewer below a line in capitals."""
        row, lines = rows[i], after(p, rows, i, 12)
        said = STATEMENT_RE.match(row.text)   # by its look or its words: a title may break its line there, "Conflicts of Interest. N Engl J Med"
        if said and (row.bold or said[0].rstrip()[-1] in ":：—–" or (said.end() == len(row.text) and row.text[-1] != ".") or re.match("[一-鿿가-힣]", row.text) or _reads_as_text(" ".join([row.text[said.end() - 1:]] + [r.text for r in lines[1:4]]))):
            return True
        above = rows[i - 1].text if i else ""
        if REFERENCE_RE.search(row.text) or ENTRY_RE.match(row.text) or (above and not re.search(r"[.)\]\d/。]\s*$", above) and (REFERENCE_RE.search(above) or not _is_prose(above, 4))):
            return False   # an entry, or the rest of one
        size = refs_size and refs_size + larger
        if (size and row.main >= size and sum(r.main >= size for r in rows[i:i + 5]) >= min(4, len(rows) - i)) or CAPTION_RE.match(row.text):   # back at the size of the text
            return sum(bool(ENTRY_RE.match(r.text)) for r in rows[i:i + 5]) < 2 and not resumes(p, rows, i)
        if row.text.isupper() and len(row.text.split()) <= 6 and re.search(r"[^\W\d_]{5}", row.text) and not re.search(r"[\d,.]", row.text):   # ACKNOWLEDGMENT
            return _reads_as_text(" ".join(r.text for r in after(p, rows, i + 1, 6)))
        written = [r for r in lines if _is_prose(r.text, 4) and (len(re.findall(r"(?<![^\s(])[a-zß-ÿа-я]{2,}", r.text)) >= 3 or HAN_RE.search(r.text))]   # no names
        if resumes(p, rows, i):
            return False
        if not signs(lines) and len(lines) >= 3 and len(written) * 2 >= len(lines) and (len(lines) >= 8 or p == sel[-1]):   # a few statements, the last lines of the paper
            return prose(lines) or len(written) >= 9
        return len(lines) == 12 and len(written) >= 9 and (not signs(lines) or prose(lines))

    counts = collections.Counter()
    for rows in page_rows:
        for t in {norm_str(r.text) for r in rows[:3] + rows[-3:]}:
            counts[t] += 1
    # a head may stand on every second page only
    recurring = {t for t, n in counts.items() if t and len(page_rows) >= 3 and (n > len(page_rows) / 2 or (n >= 3 and n >= 0.4 * len(page_rows)))}
    kept = compounds(r.text for rows in page_rows for r in rows)
    out, in_refs, in_checklist, after_refs = [], False, False, False
    refs_size = None   # the size most of the references are set in
    over, page_before = {}, None
    for p, rows in zip(sel, page_rows):
        sizes, count, _ = text_sizes(rows)
        text = max(sizes, key=sizes.get, default=body_size)   # most of the page's text
        top = of_paper | {s for s, n in sizes.items() if n >= 0.25 * sum(sizes.values()) and count[s] >= 5}
        texts = {s for s in sizes if count[s] >= 3 and any(abs(s - q) <= spread * q for q in of_paper)} | (top - of_paper) | {text}
        top = max(top)
        size = doc[p].rect
        slide = size.width > size.height
        paras, flow, last, lines, fonts = [], LineFlow(rows, texts, size.height, spread), None, 0, set()
        # blocks of nothing but lone numbers or numerals: line numbers beside the text, axis ticks, a page number
        numeric = {r.block for r in rows} - {r.block for r in rows if not PAGE_NUM_RE.match(r.text)}
        for i, row in enumerate(rows):
            blk, t = row[:2]
            n = norm_str(t)
            edge = i < 3 or i >= len(rows) - 3
            # page numbers and running lines are among a page's first or last rows; inside a block of text a lone
            # number or letter is part of the text (a variable of a formula set on its own line)
            if PAGE_NUM_RE.match(t) and (edge or blk in numeric):
                # Even among the last three rows, a numerator like "c" or "4" can be part of the adjacent equation.
                if blk in numeric or not any(r.block == blk and FORMULA_RE.search(r.text)
                                            and -0.5 * row.main <= row.box[0] - r.box[2] <= 4 * row.main
                                            and min(row.box[3], r.box[3]) > max(row.box[1], r.box[1])
                                            for r in rows[max(0, i - 2):i]):
                    continue
                edge = False
            # not the heading below a running head with its words, nor the title that several slides have, nor that of a list behind every chapter
            if edge and n in recurring and not (row.size >= top + larger and heading(rows, i, top, text)
                                                and (slide or REFERENCES_RE.fullmatch(n) or any(norm_str(r.text) == n for r in rows[:i]))):
                continue
            if in_checklist:
                if not (heading(rows, i, top, text) and APPENDIX_RE.match(n)):
                    continue
                in_checklist = False              # the checklist ends at the appendix
            # not in a table of contents, nor as the running head above their real heading
            named = bool(REFERENCES_RE.fullmatch(n))
            above_it = named and not in_refs and not heading(rows, i, top, text) and any(REFERENCES_RE.fullmatch(norm_str(r.text)) for r in rows[i + 1:])
            if above_it:
                continue
            is_refs = named and (in_refs or lists(p, rows, i, top, text))
            bare = not after_refs and not is_refs and not keep_references and unheaded(p, rows, i)
            is_refs = is_refs or bare
            after_refs = after_refs or is_refs
            if not keep_references:
                if not in_refs and is_refs:
                    in_refs = True
                    refs_size = collections.Counter(round(r.main, 1) for r in after(p, rows, i + 1)[:4]).most_common(1)   # a table may follow
                    refs_size = refs_size[0][0] if refs_size else None
                    paras.append([None, "[references removed]", "marker", None, None, None])
                    continue
                if in_refs:
                    if not is_refs and (n.startswith(("appendix", "supplementary")) or CHECKLIST_RE.fullmatch(n) or (heading(rows, i, top, text) and not entry(p, rows, i, top))
                                        or prose_follows(p, rows, i)):
                        in_refs = False           # the bibliography ends at the next heading, or where running text begins
                    else:
                        continue
            # a paper checklist follows the bibliography; before it, a section may be called "Checklist"
            if after_refs and heading(rows, i, top, text) and CHECKLIST_RE.fullmatch(n):
                in_checklist = True
                paras.append([None, "[checklist removed]", "marker", None, None, None])
                continue
            t = "".join(LIG.get(c, c) for c in t.rstrip("\u00ad").translate(HYPHENS)) + "\u00ad" * t.endswith("\u00ad")
            above = paras[-1] if paras and paras[-1][0] == blk else None
            # A small centred caption and the first line of the text below it can share a PDF block.
            if (above and last and row.main >= last.main + larger and row.box[0] < last.box[0] - row.main
                    and not one_line(last, row) and CAPTION_RE.match(above[1]) and len(HAN_RE.findall(t)) >= 8):
                above = None
            # some journals set captions in bold, and the abstract larger than the text: its last line is no heading
            goes_on = above and above[2] == "para" and (CAPTION_RE.match(above[1]) or flow.alike(above[4], row, fonts))
            kind = "heading" if heading(rows, i, top, text) and not CAPTION_RE.match(t) and not goes_on else "para"
            capitals = False
            if kind == "para" and len(t) < 90 and not (above and above[2] == "para" and flow.unfinished(above[1])):
                if CAPITAL_HEADING_RE.fullmatch(t) or (above and above[2] == "heading" and CAPITAL_HEADING_RE.fullmatch("1 " + t)):   # its second line
                    kind, capitals = "heading", True
            if paras and kind == "para" and paras[-1][2] == "para" and (above or (last and flow.goes_on(last, row, paras[-1][1], lines, fonts))):
                prev = paras[-1][1]
                paras[-1][:2] = [blk, over_line(prev, t, kept)]
                if one_line(last, row):   # the rest of a line that a wide space cuts
                    a, b = last.box, row.box
                    row = row._replace(text=joined(last.text, t, True), box=(min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])))
                    if lines == 1:
                        paras[-1][3] = row
                        if CAPITAL_HEADING_RE.fullmatch(paras[-1][1]):
                            paras[-1][2] = "heading"
                else:
                    lines += 1
                paras[-1][4] = row
                fonts.add(row.font)
            elif above and above[2] == kind == "heading" and one_line(last, row):   # its number and its words
                above[1] = joined(above[1], t, True)
            elif (above and above[2] == kind == "heading" and last and (capitals or abs(last.size - row.size) < 0.2) and last.bold == row.bold
                  and not re.match(NUMBERED_RE.pattern + r"(?:\s+[^\W\d_]|$)", t)):   # its next line
                above[1] = over_line(above[1], t, kept)
            else:
                lines, fonts = 1, {row.font}
                paras.append([blk, t, kind, row, row, fonts])   # with its first and its last line
            last = row
        rotated = bool(doc[p].rotation % 360)
        paras = whole_formulas(paras)
        out.append((p + 1, [(q[2], dehyphenated(q[1], kept)) for q in paras], rotated))
        if not rotated:
            for i in range(len(paras) - 1):
                at = runs_over(flow, paras, i, flow, paras, i + 1)
                if at:
                    over[(p + 1, i)] = (p + 1, *at)
            if page_before and page_before[0] == p - 1:   # the last paragraph of the text there is
                flow_before, paras_before = page_before[1:]
                for i in range(len(paras_before) - 1, max(-1, len(paras_before) - PASSED_OVER), -1):
                    if paras_before[i][2] == "marker" or (p, i) in over or (FORMULA_RE.search(paras_before[i][1]) and not _is_prose(paras_before[i][1])):
                        break
                    at = runs_over(flow_before, paras_before, i, flow, paras, 0)
                    if at:
                        over[(p, i)] = (p + 1, *at)
                    if at or (flow_before.is_text(paras_before[i]) and not FOOTNOTE_RE.match(paras_before[i][1]) and flow_before.flush(paras_before[i][3]) and _is_prose(paras_before[i][1])):
                        break
        page_before = None if rotated else (p, flow, paras)
    return out, over, kept


def extract_text(pdf_path, pages=None, keep_references=False):
    """The paper's text with page markers, one paragraph per line (see extract_paragraphs)."""
    return "\n\n".join(f"--- p.{p}{ROTATED_MARK if rotated else ''} ---\n" + "\n".join(t for _, t in paras)
                       for p, paras, rotated in extract_paragraphs(pdf_path, pages, keep_references)) + "\n"


ABBREV_RE = re.compile(r"(?:\b(?:e\.g|i\.e|et al|cf|vs|viz|resp|approx|ca|Fig|Figs|Eq|Eqs|Eqn|Eqns|Sec|Secs|Sect|Sects|Tab|Ref|Refs|No|Nos|Dr|Prof|Mr|Ms|Mrs|St|Vol|pp|Ch|Def|Thm"
                       r"|Lem|Prop|Cor|Alg|App|Abb|Gl|Kap|Bd|Nr|vgl|bzw|sog|z)|\b[A-Z])\.$")
# others are one only before a number or a bracket (fig. 3, eq. (2), etc. (see), or not before a word that starts a sentence (i.i.d. Gaussian)
ABBREV_NUMBER_RE = re.compile(r"\b(?:figs?|eqs?|eqns?|secs?|sects?|refs?|tabs?|thm|ch|etc|éq)\.$")
ABBREV_DOTTED_RE = re.compile(r"\b(?:[a-z]\.)+[a-z]\.$")
STARTER_RE = re.compile(r"(?:The|This|These|That|Those|There|We|Our|It|Its|In|On|For|From|To|As|At|By|If|When|While|Since|Here|Then|Thus|Hence|However|Moreover|Note|Let|A|An|All|Each|Both|Such)\b")
ITEM_RE = re.compile(r"\(?(?:\d{1,2}|[a-z]|[ivx]{1,4})[.)]")   # the number of a list's point
# the capital letters of any script that has them: Latin with accents, Greek, Cyrillic
CAPITALS = "".join(chr(c) for a, b in ((0x41, 0x5B), (0xC0, 0x250), (0x370, 0x530), (0x1E00, 0x1F00)) for c in range(a, b) if chr(c).isupper())
BULLETS = "•◦▪●○■□‣∙▶►▸–"
RAISED = r"(?:\d{1,3}(?:\s?[,–-]\s?\d{1,3})*|\[\d{1,3}(?:\s?[,–-]\s?\d{1,3})*\])"   # the mark of a footnote or a citation behind the full stop: "as shown there.12,13"
SENT_END_RE = re.compile(rf"(?:(?<=[^\W\d_]{{2}})(?<![IVX])|(?<=[)\]]))[.!?][\"'”’)\]]*{RAISED}(?=\s+[{CAPITALS}(\[\"“‘«„{BULLETS}])|"
                         rf"[.!?][\"'”’»“)\]]*(?=\s+(?:[{CAPITALS}0-9(\[\"“‘«„]|[{BULLETS[:-1]}]|–\s|(?:[a-z]|[ivx]{{1,4}})\)\s+[{CAPITALS}]))|"
                         r"(?:[。！？｡]|．(?!\d))[\"'”’」』）】)\]]*"
                         rf"|(?<=[{HAN}])[.!?][\"'”’)\]]*(?=\s*[{HAN}])")   # Chinese needs no space after it, and may use half-width ones
MIN_SENTENCE_WORDS = 3   # shorter fragments ("Proof.", "Theorem 2.") merge with their predecessor


def split_sentences(text):
    """The sentences of one paragraph.

    A full stop after an abbreviation, an initial or inside a number does not end a sentence, and a
    fragment of fewer than MIN_SENTENCE_WORDS words is merged with its predecessor."""
    text = " ".join(text.split())
    parts, start = [], 0
    for m in SENT_END_RE.finditer(text):
        head, rest = text[start:m.end()], text[m.end():].lstrip()
        end = re.sub(rf"(?<=[.!?\"'”’)\]]){RAISED}$", "", head).rstrip("\"'”’)]")[-40:]
        if (ABBREV_RE.search(end) or (ABBREV_NUMBER_RE.search(end) and re.match(r"[\d(\[]", rest))
                or (ABBREV_DOTTED_RE.search(end) and not STARTER_RE.match(rest))):
            continue
        parts.append(head.strip()); start = m.end()
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    merged = []
    words = lambda s: len(s.split()) + len(HAN_RE.findall(s)) // 2
    for i, part in enumerate(parts[:-1]):   # "2." is of the point that follows
        if ITEM_RE.fullmatch(part):
            parts[i:i + 2] = ["", joined(part, parts[i + 1])]
    for part in filter(None, parts):
        if merged and (words(part) < MIN_SENTENCE_WORDS or words(merged[-1]) < MIN_SENTENCE_WORDS):
            merged[-1] = joined(merged[-1], part)
        else:
            merged.append(part)
    return merged


TEXT_RULES = 3   # raised when the sentences of a paper are told in another way: the plugin then has its earlier texts made anew


def extract_sentences(pdf_path, pages=None, keep_references=False):
    """Numbered sentences plus headings and markers, in reading order.

    A sentence is {"id", "page", "para", "text"} with ids counted from 1 across the document; a heading is
    {"page", "para", "heading"}; a marker is {"page", "para", "marker"}. Items of a rotated page carry "rotated". A sentence that
    goes on over the page break, or in the next column beyond a footnote or a float ("column"), is one, listed where it starts,
    with its two pieces as "parts" and the boxes of the line before the break and of the one after it as "lines"."""
    items, sid, para = [], 0, 0
    paged, over, kept = paged_paragraphs(pdf_path, pages, keep_references)
    texts, left = {p: paras for p, paras, _ in paged}, {}   # left: what a paragraph has besides the end of the sentence before the break
    for p, paras, rotated in paged:
        start = len(items)
        for i, (kind, text) in enumerate(paras):
            para += 1
            if kind == "heading":
                items.append({"page": p, "para": para, "heading": text})
            elif kind == "marker":
                items.append({"page": p, "para": para, "marker": text})
            else:
                text, cut = left.pop((p, i), text), None
                if text and (p, i) in over:
                    on, after, *lines = over[(p, i)]
                    cut = split_at_break(text, left.get((on, after), texts[on][after][1]), kept)
                for sent in cut[0] if cut else split_sentences(text):
                    sid += 1
                    items.append({"id": sid, "page": p, "para": para, "text": sent})
                if cut:
                    sid += 1
                    left[(on, after)] = cut[2]
                    items.append({"id": sid, "page": p, "para": para, "text": over_line(*cut[1], kept), "parts": list(cut[1]),
                                  "lines": [[round(v, 1) for v in box] for box in lines], **({"column": True} if on == p else {})})
        if rotated:   # nothing is written on a rotated page; its page marker says so
            for it in items[start:]:
                it["rotated"] = True
    return items


SENTENCE_SIMILARITY = 0.9   # the least similarity of a passage taken for a sentence not found as extracted


def beside_break(page, piece, line=None, last=True):
    """The place on a page (PageIndex) of a sentence's piece before a page break (`last`) or after it: of several the one whose
    last (first) word stands on `line`, the box of that line, else the last (first) of them. None when it is not there."""
    size, first = len(norm_str(piece)), None
    for places in (page.places(piece), page.places(piece, whole=False)) if size else ():
        for at in places[::-1] if last else places:
            first = at if first is None else first
            x0, y0, x1, y1 = page.passage(at, size)[-1 if last else 0][:4]
            if line and line[0] - 2 <= (x0 + x1) / 2 <= line[2] + 2 and line[1] - 2 <= (y0 + y1) / 2 <= line[3] + 2:
                return at
    return first


def over_break(page, after, parts, lines=None):
    """The words of a sentence cut by a page break: (those on its page, those on the next), or None. page, after: PageIndex;
    parts, lines: as in extract_sentences."""
    lines = lines or [None, None]
    end, start = beside_break(page, parts[0], lines[0]), beside_break(after, parts[1], lines[1], last=False)
    if end is None or start is None:
        return None
    return page.passage(end, len(norm_str(parts[0]))), after.passage(start, len(norm_str(parts[1])))


def sentence_rects(pdf_path, items):
    """Give each sentence its position as Zotero stores it, "rects" in PDF user space, found as its highlight would be:
    when the page has a sentence's text as often as the extracted sentences of the page have it, the n-th of them is its
    n-th occurrence; when the page has it more or fewer times, it is ambiguous and gets none. One that goes on over the page
    break has the rectangles of its second piece, on the next page, as "nextRects". A sentence whose text the
    page does not have takes the closest passage when it is alike enough. Sentences on a rotated page get none."""
    doc = pymupdf.open(pdf_path)
    try:
        counts = collections.Counter((it["page"], norm_str(it["text"])) for it in items if "id" in it)
        seen, pages = collections.Counter(), {}
        for it in items:
            if "id" not in it:
                continue
            key = (it["page"], norm_str(it["text"]))
            seen[key] += 1
            if it.get("rotated"):
                continue
            p = it["page"] - 1
            if p not in pages:
                pages[p] = (PageIndex(doc[p]), user_space_matrix(doc[p]))
            pi, matrix = pages[p]
            if it.get("column"):
                both = over_break(pi, pi, it["parts"], it.get("lines"))
                if both:
                    it["rects"] = [transform_rect(r, matrix) for r in pi.position_rects(both[0] + both[1])]
                continue
            if it.get("parts"):
                if p + 1 not in pages:
                    pages[p + 1] = (PageIndex(doc[p + 1]), user_space_matrix(doc[p + 1]))
                after, matrix_after = pages[p + 1]
                both = over_break(pi, after, it["parts"], it.get("lines"))
                if both:
                    it["rects"] = [transform_rect(r, matrix) for r in pi.position_rects(both[0])]
                    it["nextRects"] = [transform_rect(r, matrix_after) for r in after.position_rects(both[1])]
                continue
            n = pi.count(it["text"])
            ws = pi.match(it["text"], seen[key]) if n == counts[key] else None
            if not n:
                ws, ratio = pi.closest(it["text"])
                if ratio < SENTENCE_SIMILARITY or (ws and pi.count(spell(ws)) != 1):   # nor a twin of it
                    ws = None
            if ws:
                it["rects"] = [transform_rect(r, matrix) for r in pi.position_rects(ws)]
    finally:
        doc.close()
    return items


EARLIER_NUMBERS = 3   # how many earlier numberings of a paper's sentences its file keeps


def keep_numbers(items, path, pdf_hash):
    """The ids of a paper extracted again: as they were while its sentences are the same; else (another version of the tool,
    the references kept) from the highest id used so far on, so that a number an earlier answer or configuration names
    never means another sentence. Returns the earlier numberings for the file (`earlier`), the latest first."""
    try:
        had = json.loads(read_text(path))
    except (OSError, ValueError):
        return []
    if not isinstance(had, dict) or had.get("pdf_sha256") != pdf_hash:
        return []
    earlier = had.get("earlier") if isinstance(had.get("earlier"), list) else []
    lists = [g for g in [had.get("sentences"), *earlier] if isinstance(g, list) and g
             and all(isinstance(s, dict) and type(s.get("id")) is int and isinstance(s.get("text"), str) for s in g)]
    said = lambda g: [(s.get("page"), norm_str(s.get("text") or "")) for s in g]
    new = [it for it in items if "id" in it]
    same = next((g for g in lists if said(g) == said(new)), None)
    top = max((int(s["id"]) for g in lists for s in g), default=0)
    for i, it in enumerate(new):
        it["id"] = int(same[i]["id"]) if same else top + it["id"]
    return [[{k: s[k] for k in ("id", "page", "text", "rects", "parts", "lines", "column", "nextRects") if k in s} for s in g] for g in lists if g is not same][:EARLIER_NUMBERS]


# Shorten contents leaders in the listing only. The page number may start the next sentence.
LEADERS_RE = re.compile(r" ?(?:([.·⋅․‧•_-])(?: ?\1){6,}|[–—…]{4,}) ?")
LEADER_PAGE_RE = re.compile(r"(?:\d+|[ivxlcdm]+)(?=\s|$|[,，])", re.I)


def short_leader(m):
    if not m.start():
        return m[0]
    if m.end() == len(m.string):
        return " …"
    return " … " if LEADER_PAGE_RE.match(m.string, m.end()) else m[0]


def render_sentences(items):
    """The listing an agent reads: page markers, `## heading` lines, `id | sentence` lines, blank lines between paragraphs."""
    out, page, para = [], None, None
    for it in items:
        if it["page"] != page:
            if out:
                out.append("")
            out.append(f"--- p.{it['page']}{ROTATED_MARK if it.get('rotated') else ''} ---"); page, para = it["page"], None
        elif "id" in it and para is not None and it["para"] != para:
            out.append("")                        # a blank line between two sentence paragraphs
        para = it["para"] if "id" in it else None
        if "heading" in it:
            out.append("## " + LEADERS_RE.sub(short_leader, it["heading"]))
        elif "marker" in it:
            out.append(it["marker"])
        else:
            out.append(f"{it['id']} | {LEADERS_RE.sub(short_leader, it['text'])}")
    return "\n".join(out) + "\n"


PAGE_MARK_RE = re.compile(r"--- p\.(\d+)\b")


SENTENCE_LINE_RE = re.compile(r"\d+ \| ")


def top_room(doc):
    """How long a summary at the top of the first page may be, for the index: it is written before it is laid out, and one that is
    too long is set small or becomes a sticky note. In Chinese characters, at 9 and at 8 pt; "" for a rotated page."""
    if not len(doc) or doc[0].rotation % 360:
        return ""
    pi = PageIndex(doc[0])
    if not pi.words:   # a cover that is a picture
        return ""
    code = doc[0].read_contents()   # tens of thousands of lines on the page take seconds to go through
    for xref, name, invoker, _box in doc[0].get_xobjects():
        if invoker or re.search(rb"/%s\s+Do\b" % re.escape(name.encode()), code):
            code += doc.xref_stream(xref) or b""
    if len(re.findall(rb"\s(?:l|c|v|y|re)\s", code)) > 20_000:
        return ""
    figures = page_figure_rects(doc[0])
    sizes = [(doc[0].rect.width, doc[0].rect.height, doc[0].transformation_matrix.a)]

    def fits(n, size):
        spec = normalise_summary({"page": 1, "place": "top", "text": "字" * n, "font_size": size}, dict(DEFAULTS, band_min_font_size=size), sizes)
        placed = layout_page_summaries(pi, [spec], list(figures), [])[0]
        return placed["type"] == "text" and not placed.get("layout_warning")

    def most(size):
        low, high = 0, 600
        while high - low > 5:
            mid = (low + high) // 2
            low, high = (mid, high) if fits(mid, size) else (low, mid)
        return low // 10 * 10
    at9, at8 = most(9), most(8)
    if at8 < 20:
        return "no room for a summary on the page: it becomes a sticky note"
    return f"room for a summary of about {at9} Chinese characters at 9 pt, {at8} at 8 pt (1.7 times as many letters)"


# links of a paper that are no code, data or project page: of its references, its licence, its authors
OTHER_LINKS_RE = re.compile(r"doi\.org|orcid\.org|creativecommons|crossmark|crossref|mailto:|arxiv\.org/(?:abs|pdf|licen)|semanticscholar|scholar\.google|pubmed|ncbi\.nlm|jstor\.org"
                            r"|openreview\.net|aclanthology|proceedings\.|papers\.n(?:eur)?ips|jmlr\.org|dl\.acm|ieeexplore|sciencedirect|springer|wiley\.com|worldcat|books\.google", re.I)


def hidden_links(doc, last=None):
    """The web addresses that stand behind words of the paper ("here", "[Code]") and nowhere in its text, up to the page the
    references begin on (`last`), for the index: 'p.1 “here” https://…; …'."""
    out, seen = [], set()
    for page in list(doc)[:last]:
        links = [l for l in page.get_links() if re.match(r"https?://", l.get("uri") or "", re.I) and not OTHER_LINKS_RE.search(l["uri"])]
        words = read_page(page, "words") if links else []
        text = norm_str(" ".join(w[4] for w in words))
        for link in links:
            address = link["uri"].strip()
            key = re.sub(r"^https?://(?:www\.)?|[/#]+$", "", address.lower())
            if key in seen or len(address) > 200 or re.search(r"\s", address) or norm_str(key) in text:
                continue
            seen.add(key)
            box = link["from"]
            label = " ".join(w[4] for w in words if box.x0 - 1 <= (w[0] + w[2]) / 2 <= box.x1 + 1 and box.y0 - 1 <= (w[1] + w[3]) / 2 <= box.y1 + 1)[:40]
            out.append(f"p.{page.number + 1} " + (f"“{label}” " if label else "") + address)
    return "; ".join(out[:8])


def indexed(listing, figures="", top="", links=""):
    """The listing as the file extract writes: first an index of the file's line numbers, where each page starts and,
    when they are found, where the main text ends, the references start, the text after them starts and an appendix
    after them starts, so that a part can be read by its lines. The text after the references starts at the first line
    after the removed bibliography that is neither a page marker nor a marker line, or with the references kept at the
    first heading after theirs; it is listed when sentences follow and it does not start where the appendix does. The
    appendix is a heading that starts with Appendix, Appendices or Supplementary after the references. `figures`: the
    figures and tables found by their captions (figure_names), listed after the pages, and then `top` (top_room) and `links` (hidden_links)."""
    lines = listing.rstrip("\n").split("\n")
    pages, refs, after, appendix, page = [], None, None, None, None
    # where the references were taken out, else their heading
    removed = [i for i, line in enumerate(lines) if line == "[references removed]"]
    # with a list behind every chapter the main text ends at the last one; the methods or a supplement may have a list of their own
    heads = [next((line for line in lines[i + 1:] if line.startswith("## ")), "") for i in removed[:-1]]
    chapters = (len(removed) >= 3 and all(b - a >= 20 for a, b in zip(removed, removed[1:-1]))
                and not any(re.search(r"suppl|method|append|extended data|additional|availability|annex|anhang|附录|附錄|補足|付録|부록|^## [A-Z]\d?\.?(?:\s|$)", h, re.I) for h in heads))
    start = (removed[-1] if chapters else removed[0]) if removed else None
    if start is None:
        named = [i for i, line in enumerate(lines) if line.startswith("## ") and REFERENCES_RE.fullmatch(norm_str(line[3:]))]
        below = lambda i: list(itertools.takewhile(lambda line: not line.startswith("## "), lines[i + 1:i + 17]))
        cited = lambda i: sum(bool(REFERENCE_RE.search(line)) for line in below(i)) >= 4 and not _reads_as_text(" ".join(below(i)), 0.2)   # not in a table of contents; a supplement may have its own
        start = next((i for i in named if cited(i)), named[-1] if named else None)
    sentences_after = False
    for i, line in enumerate(lines):
        m = PAGE_MARK_RE.match(line)
        if m:
            page = int(m.group(1))
            pages.append((page, i))
        elif refs is None and i == start:
            refs = (i, page)
        elif refs is not None:
            kept = lines[refs[0]].startswith("## ")
            if after is None and (line.startswith("## ") if kept else line.strip() and not line.startswith("[")):
                after = (i, page)
            sentences_after = sentences_after or (after is not None and bool(SENTENCE_LINE_RE.match(line)))
            if appendix is None and line.startswith("## ") and APPENDIX_RE.match(norm_str(line[3:])):
                appendix = (i, page)
    if not pages:
        return listing
    if not sentences_after or (appendix and after[0] == appendix[0]):
        after = None
    head = 3 + (2 if refs else 0) + (1 if after else 0) + (1 if appendix else 0) + (1 if figures else 0) + (1 if top else 0) + (1 if links else 0)   # and the blank line
    at = lambda i: i + 1 + head
    index = ["Index (line numbers of this file)"]
    if refs:
        index += [f"main text: lines {at(pages[0][1])}-{at(refs[0]) - 1}", f"references: line {at(refs[0])} (p.{refs[1]})"]
    if after:
        index.append(f"after the references: from line {at(after[0])} (p.{after[1]})")
    if appendix:
        index.append(f"appendix: from line {at(appendix[0])} (p.{appendix[1]})")
    index += ["pages: " + ", ".join(f"p.{p} {at(i)}" for p, i in pages)] + ([f"figures: {figures}"] if figures else []) + ([f"top of p.1: {top}"] if top else []) + ([f"links behind words: {links}"] if links else []) + [""]
    return "\n".join(index + lines) + "\n"


def _load_sentences(cfg):
    """Load a cache for this exact PDF, counting complete sentences separately from substring matches."""
    path = cfg.get("sentences") or os.path.join(cfg["out_dir"], "sentences.json")
    if not os.path.exists(path):
        raise FileNotFoundError(f"sentences file not found: {path} (run `scholium extract --sentences`)")
    data = json.load(open(path, encoding="utf8"))
    if not data.get("pdf_sha256") or data["pdf_sha256"] != _sha256(cfg["pdf"]):
        raise ValueError("sentence cache has no matching PDF fingerprint; re-run `scholium extract --sentences`")
    counts = collections.Counter((it["page"], norm_str(it["text"])) for it in data.get("sentences", []) if "id" in it)
    heads = [(h.get("para", 0), h.get("heading", "")) for h in data.get("headings", [])]
    seen, table, para = collections.Counter(), {}, 0
    for it in data.get("sentences", []):
        if "id" not in it:
            continue
        key = (it["page"], norm_str(it["text"]))
        seen[key] += 1
        # the heading between this sentence and the one before it, if any
        between = [h for p, h in heads if para < p < it.get("para", 0)]
        para = it.get("para", 0)
        table[int(it["id"])] = dict(it, occurrence=seen[key], same_text_count=counts[key], heading_before=between[-1] if between else None)
    for numbering in data.get("earlier") if isinstance(data.get("earlier"), list) else []:   # a configuration or a conversation from before the paper was extracted again
        counts, seen = collections.Counter((it["page"], norm_str(it["text"])) for it in numbering), collections.Counter()
        for it in numbering:
            key = (it["page"], norm_str(it["text"]))
            seen[key] += 1
            table.setdefault(int(it["id"]), dict(it, occurrence=seen[key], same_text_count=counts[key], heading_before=None))
    return table


NOTE_CITE_RE = re.compile(r"\[#\d{1,6}(?:\s*[,，、;；–-]\s*#?\d{1,6})*\](?:\s?[–—-]?\s?\[#\d{1,6}(?:\s*[,，、;；–-]\s*#?\d{1,6})*\])*"
                          r"|\[[^\[\]<>#]{0,30}#\d{1,6}\b[^\[\]<>]{0,60}\]")   # also with other words in the brackets: [#1 和 #3], [#1, 表 2]


def reading_note(cfg):
    """The HTML of the reading note. The numbers of sentences in it ([#12]) become links to their pages in Zotero's reader,
    [p.3], as in the conversations the plugin saves as notes; one that is in no list stays (check_style reports it)."""
    html = read_text(cfg["note_html"])
    if not NOTE_CITE_RE.search(html) or not cfg.get("attachment_key"):
        return html
    try:
        table = _load_sentences(cfg)
    except (OSError, ValueError):
        return html
    address = f"zotero://open-pdf/{'groups/%d' % int(cfg['group_id']) if cfg.get('group_id') else 'library'}/items/{cfg['attachment_key']}?page="

    def linked(m):
        worded = re.search(r"[^\W\d_]", m[0])
        ids = [int(n) for n in re.findall(r"#(\d+)" if worded else r"\d+", m[0])]
        if any(i not in table for i in ids):
            return m[0]
        if worded:
            return re.sub(r"#(\d+)", lambda n: f'<a href="{address}{table[int(n[1])]["page"]}">p.{table[int(n[1])]["page"]}</a>', m[0])
        return "[" + ", ".join(f'<a href="{address}{p}">p.{p}</a>' for p in dict.fromkeys(table[i]["page"] for i in ids)) + "]"
    # not in a formula, code, a link or a tag
    kept = r'(<(?:span|pre) class="math">.*?</(?:span|pre)>|<(?:code|pre|a)\b.*?</(?:code|pre|a)>|<[^>]*>)'
    return "".join(part if k % 2 else NOTE_CITE_RE.sub(linked, part) for k, part in enumerate(re.split(kept, html, flags=re.S | re.I)))


def _unmatched_ids(pg, ids, recs):
    """Why the text of sentence ids is not found on their page, and what to do instead."""
    if len(recs) > 1:
        for a, b in zip(recs, recs[1:]):
            if pg.count(a["text"]) and pg.count(b["text"]) and not pg.count(a["text"] + " " + b["text"]):
                what = f"the heading “{b['heading_before']}”" if b.get("heading_before") else "other text (a heading, caption or footnote)"
                return (f"sentences {ids[0]}–{ids[-1]} are not one passage: {what} stands between sentence {a['id']} and sentence "
                        f"{b['id']}; split the range there")
        return f"the text of sentences {ids[0]}–{ids[-1]} is not found on the page as one passage; highlight them one by one or use page and text"
    return f"the text of sentence {ids[0]} is not found on the page as extracted; use page and text"


SCAN_TEXT_CHARS = 10   # a page with at most this many characters of text under an image over half of it is a scanned page


def scanned_pages(pdf_path, pages=None):
    """(pages, scanned) for the selected 1-based pages, or the whole PDF: an image over at least half of the
    page with at most SCAN_TEXT_CHARS characters of text."""
    doc = pymupdf.open(pdf_path)
    try:
        selected = list(range(len(doc))) if not pages else [p - 1 for p in pages if 1 <= p <= len(doc)]
        scanned = 0
        for p in selected:
            page = doc[p]
            if len("".join(read_page(page, "text").split())) > SCAN_TEXT_CHARS:
                continue
            area = abs(page.rect) or 1
            covered = max((abs(pymupdf.Rect(i["bbox"]) & page.rect) for i in image_info(page)), default=0)
            if covered >= area / 2:
                scanned += 1
        return len(selected), scanned
    finally:
        doc.close()


def unreadable(pdf_path):
    """Why a PDF cannot be read ("password" or "damaged"), or None, also for a file that is not there."""
    if not os.path.isfile(pdf_path):
        return None
    try:   # MuPDF's own messages about a damaged file say nothing to the user
        shown = pymupdf.TOOLS.mupdf_display_errors()
        pymupdf.TOOLS.mupdf_display_errors(False)
    except Exception:   # a PyMuPDF without this switch
        shown = None
    try:
        with pymupdf.open(pdf_path) as doc:
            if doc.needs_pass:
                return "password"
            return None if doc.is_pdf and len(doc) else "damaged"
    except Exception:   # PyMuPDF's own classes, which differ between its versions
        return "damaged"
    finally:
        if shown is not None:
            pymupdf.TOOLS.mupdf_display_errors(shown)


def no_text_layer(pages, scanned):
    """Stop extract on a PDF without a text layer: the error as JSON, exit code NO_TEXT_EXIT."""
    print(json.dumps({"error": NO_TEXT_LAYER, "pages": pages, "scanned_pages": scanned}, ensure_ascii=False, indent=1))
    sys.exit(NO_TEXT_EXIT)


def _replace_file(path, write, check=None):
    """Writes a file through a temporary one beside it, moved in place, so that a reader at the same time (another run of
    the paper) reads the old file or the new one, whole. `write` gets the open temporary file."""
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf8") as f:
            write(f)
        for attempt in range(51):   # on Windows a reader that has the file open refuses the move for a moment
            if check:
                check()
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 50:
                    raise
                time.sleep(0.1)
    finally:   # nothing of a write that failed is left beside the file
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def extract_main(argv):
    ap = argparse.ArgumentParser(prog="scholium extract",
                                 description="Print the PDF's text with page markers, de-hyphenated, without running headers, footers, page numbers, "
                                             "the bibliography and a paper checklist.")
    ap.add_argument("--pdf", help="path of the PDF (default: the \"pdf\" key of --config)")
    ap.add_argument("--config", help="JSON configuration file to take the pdf path from")
    ap.add_argument("--out", help="write to this file instead of standard output; with --sentences the file starts with an "
                                  "index of its line numbers (pages, main text, references, appendix)")
    ap.add_argument("--pages", help="page or page range, e.g. 3 or 1-8 (default: all pages)")
    ap.add_argument("--keep-references", action="store_true", help="keep the bibliography")
    ap.add_argument("--sentences", metavar="JSON", help="write numbered sentences with their positions to this JSON file and print the numbered listing instead of plain text")
    args = ap.parse_args(argv)
    if pymupdf is None:
        sys.exit(PYMUPDF_MISSING)
    pdf = args.pdf or (agents_json(args.config).get("pdf") if args.config else None)
    if not pdf:
        sys.exit("extract: give --pdf or --config")
    pages = None
    if args.pages:
        m = re.match(r"^(\d+)(?:-(\d+))?$", args.pages)
        if not m:
            sys.exit("extract: --pages takes N or N-M")
        pages = list(range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1))
    why = unreadable(pdf)
    if why:
        print(json.dumps({"error": UNREADABLE[why], "unreadable": why}, ensure_ascii=False, indent=1))
        sys.exit(UNREADABLE_EXIT)
    # most pages scanned: no text to annotate until OCR has added it; a PDF with no text at all stops after its extraction
    total, scanned = scanned_pages(pdf, pages)
    if scanned * 2 > total:
        no_text_layer(total, scanned)
    found = None   # the figures and tables, for sentences.json and the index
    if args.sentences:
        pdf_hash = _sha256(pdf)
        # ids count over the whole document
        items = sentence_rects(pdf, extract_sentences(pdf, keep_references=args.keep_references))
        n = sum(1 for it in items if "id" in it)
        earlier = keep_numbers(items, args.sentences, pdf_hash)
        turned = {it["page"] for it in items if it.get("rotated")}
        for numbering in earlier:   # versions before 0.2.1 wrote no places: a citation of an answer from then gets one
            if not any("rects" in s for s in numbering):
                sentence_rects(pdf, [s for s in numbering if type(s.get("page")) is int and 1 <= s["page"] <= total and s["page"] not in turned])
        if not any("id" in it or "heading" in it for it in items):
            no_text_layer(total, scanned)
        with pymupdf.open(pdf) as fdoc:
            found = find_figures(fdoc)
            figures = figure_positions(fdoc, found)
            try:
                top = top_room(fdoc) if args.out and not pages else ""
            except Exception:   # only a hint: the text is what is asked for
                top = ""
            try:
                links = hidden_links(fdoc, next((it["page"] for it in items if it.get("marker") == "[references removed]"), None)) if args.out and not pages else ""
            except Exception:
                links = ""
        if _sha256(pdf) != pdf_hash:
            sys.exit("extract: PDF changed during extraction; run again")
        text = render_sentences([it for it in items if not pages or it["page"] in pages])
        summary = f"{n} sentences -> {args.sentences}; "
    else:
        text = extract_text(pdf, pages=pages, keep_references=args.keep_references)
        if not pages and not re.sub(r"--- p\.\d+.*? ---|\s", "", text):
            no_text_layer(total, scanned)
        summary = ""
    notice = (f"Warning: scanned image content on {scanned} of {total} selected pages was not extracted. "
              "Run OCR to include it.\n\n") if scanned else ""
    text = notice + text
    if args.sentences and args.out:
        text = indexed(text, figure_names(found, pages), top, links)
    if args.sentences:
        data = {"pdf": pdf, "pdf_sha256": pdf_hash, "rules": TEXT_RULES, "sentences": [it for it in items if "id" in it],
                "headings": [it for it in items if "id" not in it], "figures": figures}
        if earlier:
            data["earlier"] = earlier
        if args.out and not pages:   # only a full text paired with this index can be reused for a question
            data["text_sha256"] = hashlib.sha256(text.replace("\n", os.linesep).encode("utf8")).hexdigest()
        os.makedirs(os.path.dirname(os.path.abspath(args.sentences)), exist_ok=True)
        _replace_file(args.sentences, lambda f: json.dump(data, f, ensure_ascii=False, indent=0))
    summary += f"{text.count(chr(10))} lines, {len(text)} characters"
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        _replace_file(args.out, lambda f: f.write(text))
        print(f"{args.out}: {summary}")
        if notice:
            print(notice.rstrip())
    else:
        print(text)
    return 0


def figure_files(figures):
    """The image file of each of sentences.json's figures and tables that has a place: figure-2.png, table-1.png; a label that
    repeats (an appendix's Figure 3) has its page too, figure-3-p14.png. The plugin names them the same way (figureList)."""
    out, seen = [], set()
    for f in figures or []:
        if not f.get("rect"):
            continue
        name = re.sub(r"[^A-Za-z0-9.]+", "-", f"{f['kind']}-{f['number']}").strip("-.").lower()
        if name in seen:
            name += f"-p{f['page']}"
        if name in seen:
            continue
        seen.add(name)
        out.append(dict(f, file=name + ".png"))
    return out


def with_labels(page, clip):
    """A figure's place on its page (points from the top-left corner) with the labels round it, which are text and no drawing:
    the numbers and titles of its axes, up to 30 pt away beside it and 16 pt above or below. A line of a paragraph is none, nor
    is a long one, and none stands beyond the caption: a heading may."""
    labels, top, bottom = [], 16, 16
    wide = lambda s: len(s) + len(CJK_RE.findall(s))   # a Chinese character is as wide as two letters
    for block in text_lines(page):
        lines = [(pymupdf.Rect(line["bbox"]), "".join(s["text"] for s in line["spans"]).strip(), line.get("dir", (1, 0)))
                 for line in block.get("lines", [])]
        if lines and CAPTION_RE.match(lines[0][1]) and lines[0][0].intersects(clip):
            top, bottom = (0, bottom) if lines[0][0].y0 <= clip[1] + 6 else (top, 0)   # it is at the top or at the bottom
        if (any(wide(text) > 45 and abs(d[0]) > 0.9 for _, text, d in lines)   # the main text
                or sum(_is_prose(text, 3) and abs(d[0]) > 0.9 for _, text, d in lines) >= 3):   # also in the narrow lines beside a figure
            continue
        labels += [r for r, text, d in lines if text and (wide(text) <= 45 or abs(d[0]) < 0.1)]
    out = pymupdf.Rect(clip)
    for _ in range(2):   # an axis's numbers, then its title beyond them
        for r in labels:
            beside = r.y0 < out.y1 and r.y1 > out.y0 and r.x0 < out.x1 + 30 and r.x1 > out.x0 - 30
            along = r.x0 < out.x1 and r.x1 > out.x0 and r.y0 < out.y1 + bottom and r.y1 > out.y0 - top
            if (beside or along) and r not in out:
                out |= r
    return (out + (-3, -3, 3, 3)) & page.rect


FIGURES_DRAWN = 2   # how figures_main draws: images of another way are drawn again


def figures_main(argv):
    """`scholium figures` writes the figures and tables that `extract --sentences` found as images, each with its caption, to
    look at: figure-2.png, table-1.png. --only "Figure 2" (repeatable) writes just those. An image that is there already
    and belongs to this PDF and these places is left as it is. Prints their labels, pages and files."""
    ap = argparse.ArgumentParser(prog="scholium figures", description=figures_main.__doc__)
    ap.add_argument("--pdf", help="path of the PDF (default: the \"pdf\" key of --config)")
    ap.add_argument("--config", help="JSON configuration file to take the pdf path from")
    ap.add_argument("--sentences", metavar="JSON", required=True, help="the JSON file `extract --sentences` wrote for this PDF")
    ap.add_argument("--out", required=True, help="folder for the images")
    ap.add_argument("--only", action="append", default=[], metavar="LABEL", help='a figure or table to write, as "Figure 2" or "table 1" (repeatable)')
    args = ap.parse_args(argv)
    if pymupdf is None:
        sys.exit(PYMUPDF_MISSING)
    pdf = args.pdf or (agents_json(args.config).get("pdf") if args.config else None)
    if not pdf:
        sys.exit("figures: give --pdf or --config")
    try:
        data = json.loads(read_text(args.sentences))
    except (OSError, ValueError) as e:
        sys.exit(f"figures: {args.sentences}: {e}")
    sha = _sha256(pdf)
    if data.get("pdf_sha256") != sha:
        sys.exit("figures: the sentences are another PDF's; run extract again")
    label = lambda s: " ".join(str(s).lower().split())
    wanted = {label(s) for s in args.only}
    listed = [f for f in figure_files(data.get("figures")) if not wanted or label(f"{f['kind']} {f['number']}") in wanted]
    os.makedirs(args.out, exist_ok=True)
    # what the images were drawn from: the PDF, the places of its figures and the way; those of another are drawn again
    places = json.dumps([[f.get(k) for k in ("kind", "number", "page", "rect")] for f in data.get("figures") or []])
    mark = f"{sha} {hashlib.sha256(places.encode('utf8')).hexdigest()[:16]} {FIGURES_DRAWN}"
    stamp = os.path.join(args.out, "pdf.sha256")

    def drawn_from():
        try:
            return read_text(stamp).strip()
        except OSError:
            return ""
    fresh = drawn_from() == mark
    if not fresh:
        for name in os.listdir(args.out):
            if re.fullmatch(r"(?:figure|table)-[a-z0-9.\-]+\.png", name):
                os.remove(os.path.join(args.out, name))
        with open(stamp, "w", encoding="utf8") as f:
            f.write(mark)
    done = []
    with pymupdf.open(pdf) as doc:
        for f in listed:
            path = os.path.join(args.out, f["file"])
            if not os.path.exists(path):
                page = doc[f["page"] - 1]
                clip = (pymupdf.Rect(f["rect"]) * page.transformation_matrix).normalize() & page.rect
                if clip.is_empty:
                    continue
                clip = with_labels(page, clip)
                zoom = min(4.0, max(1.5, 1500 / max(clip.width, clip.height)))   # legible labels, no more than an agent takes in
                tmp = f"{path}.{os.getpid()}.tmp"
                with open(tmp, "wb") as out:
                    out.write(page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, annots=False).tobytes("png"))
                if drawn_from() != mark:   # a run for another PDF or other places began meanwhile: the folder is its
                    os.remove(tmp)
                    sys.exit("figures: the paper changed meanwhile")
                os.replace(tmp, path)
            done.append({"label": f"{f['kind'].capitalize()} {f['number']}", "page": f["page"], "file": path})
    print(json.dumps({"figures": done}, ensure_ascii=False, indent=1))
    return 0


GET_ATTEMPTS = 3


def local_opener():
    """An opener that goes straight to Zotero on this computer, also when the environment names a proxy (http_proxy
    without no_proxy)."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(method, path, body=None, headers=None, timeout=60):
    """One HTTP call against the local API.

    A busy Zotero can leave a request hanging until the socket times out, which
    surfaces as status 0. GET is safe to repeat, so a read is retried a few times
    before giving up; every other method is returned to the caller as-is, because
    a POST that timed out may still have been committed. A refused connection
    (nothing listens: Zotero is closed or its server is off) is reported at once.
    """
    data = json.dumps(body, ensure_ascii=False).encode("utf8") if body is not None else None
    attempts = GET_ATTEMPTS if method.upper() == "GET" else 1
    for attempt in range(attempts):
        req = urllib.request.Request(BASE + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with local_opener().open(req, timeout=timeout) as r:
                return r.status, dict(r.headers), r.read().decode("utf8", "ignore")
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode("utf8", "ignore")
        except Exception as e:
            if attempt == attempts - 1 or isinstance(getattr(e, "reason", e), ConnectionRefusedError):
                return 0, {}, str(e)
            time.sleep(5 * (attempt + 1))
    return 0, {}, "unreachable"


def zotero_version():
    """(Zotero's version, the local API's server ID); (None, None) when Zotero does not answer, and (version, None) when
    its local API is turned off (HTTP 403)."""
    s, h, _ = http("GET", "/api/", timeout=8)
    if s == 0:
        return None, None
    if s == 403:
        return h.get("X-Zotero-Version", ""), None
    return h.get("X-Zotero-Version", ""), h.get("Zotero-Server-ID", "")


def zotero_down():
    """The error of a request that Zotero did not answer."""
    return f"Zotero does not answer on {BASE.split('//')[-1]}; start Zotero, then run again"


def _read_failure(status, text, lib=USER_LIBRARY):
    """Why a read of the local API failed: a 404 is an item outside the library read, a 403 the local API turned off."""
    return not_found(lib) if status == 404 else LOCAL_API_OFF if status == 403 else text[:200]


# ---------------------------------------------------------------------------
# Backend 1: official local API (Zotero 10+)
# ---------------------------------------------------------------------------
class AlreadyGone(Exception):
    """A removal asked for again whose items are gone: the first request was carried out, only its answer was lost."""


class LocalApi:
    def __init__(self, server_id, lib=USER_LIBRARY):
        self.server_id = server_id
        self.lock = None
        self.lib = lib   # the library's path: My Library, or a group's (library_path)
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
        self.key_file = os.path.join(base, "zotero-scholium", "local-api-keys.json")
        self.keys = {}
        if os.path.exists(self.key_file):
            try:
                self.keys = json.load(open(self.key_file, encoding="utf8"))
            except Exception:
                self.keys = {}
        self.key = self.keys.get(server_id)

    def _save_key(self):
        os.makedirs(os.path.dirname(self.key_file), exist_ok=True)
        self.keys[self.server_id] = self.key
        json.dump(self.keys, open(self.key_file, "w", encoding="utf8"))

    def authorize(self):
        print(f"[zotero] Authorisation required: choose \"Allow\" or \"Always Allow\" in the Zotero dialog for \"{APP_NAME}\".",
              file=sys.stderr, flush=True)
        s, h, t = http("POST", "/api/local/authorize", {"appName": APP_NAME}, {"Zotero-Server-ID": self.server_id}, timeout=300)
        if s != 200:
            raise RuntimeError(f"authorization failed (HTTP {s}): {t[:200]}; run again and choose Allow in Zotero's dialog")
        d = json.loads(t)
        self.key = d["key"]
        if d.get("remember"):
            self._save_key()
        return self.key

    WRITE_TIMEOUT = 600
    WRITE_ATTEMPTS = 4

    def write(self, method, path, body=None, extra=None, check=None):
        """Write request with automatic (re)authorization on 401 and retries.

        Zotero serialises every write behind one library-wide version counter, so a
        batch that lands while another write is in flight comes back as 412 with a
        stale If-Unmodified-Since-Version; retrying with a fresh version fixes it.
        A busy Zotero can also take minutes to commit a 50-item batch, hence the long
        timeout. Timeouts (status 0) and server errors (500/503) are only retried
        for idempotent methods: a POST may already have committed, so retrying it
        could duplicate annotations.
        """
        s = h = t = None
        auth_retried = False
        idempotent = method.upper() != "POST"
        for attempt in range(self.WRITE_ATTEMPTS):
            if not self.key:
                self.authorize()
            hdr = {"Zotero-Server-ID": self.server_id, "Zotero-API-Key": self.key}
            hdr.update(extra or {})
            if attempt and "If-Unmodified-Since-Version" in hdr:
                hdr["If-Unmodified-Since-Version"] = self.library_version()
            if check:
                check()   # after reading the library version, including on every retry
            if self.lock:
                self.lock.check()
            s, h, t = http(method, path, body, hdr, timeout=self.WRITE_TIMEOUT)
            if self.lock and 200 <= s < 300:
                self.lock.wrote = True
            if s == 401 and not auth_retried:
                auth_retried = True
                self.key = None
                self.keys.pop(self.server_id, None)
                continue
            retryable = s == 412 or (idempotent and s in (0, 500, 503))
            if retryable and attempt < self.WRITE_ATTEMPTS - 1:
                time.sleep(5 * (attempt + 1))
                continue
            return s, h, t
        return s, h, t

    def library_version(self):
        s, h, _ = http("GET", self.lib + "/items?limit=1")
        if s != 200 or not h.get("Last-Modified-Version"):
            raise RuntimeError(f"failed to read the library version (HTTP {s})")
        return h["Last-Modified-Version"]

    def children(self, key, item_type=None):
        q = f"?itemType={item_type}" if item_type else ""
        s, h, t = http("GET", f"{self.lib}/items/{key}/children{q}")
        if s != 200:
            raise RuntimeError(f"failed to read children (HTTP {s}): {_read_failure(s, t, self.lib)}")
        return json.loads(t)

    def item(self, key):
        s, h, t = http("GET", f"{self.lib}/items/{key}")
        if s != 200:
            raise RuntimeError(f"failed to read item {key} (HTTP {s}): {_read_failure(s, t, self.lib)}")
        return json.loads(t)

    def create(self, items, acknowledged=None):
        """Keys created and failures, in batches of 50. A batch that fails ends the run; the keys of the batches
        before it are kept, and its failure names the items from that batch on, which may or may not exist."""
        created, failed = [], []
        for i in range(0, len(items), 50):
            try:   # a 401 whose new authorisation fails raises
                s, h, t = self.write("POST", self.lib + "/items", items[i:i + 50])
                reason = None if s == 200 else f"create failed (HTTP {s}): {t[:300]}"
                d = json.loads(t) if s == 200 else {}
            except Exception as e:
                reason = f"create failed: {e}"
            if reason:
                failed.append({"message": reason, "items": f"{i + 1}-{len(items)} of {len(items)}"})
                break
            for index, row in d.get("successful", {}).items():
                created.append(row["key"])
                if acknowledged is not None:
                    acknowledged[row["key"]] = (i + int(index), row.get("version", (row.get("data") or {}).get("version")))
            failed += list(d.get("failed", {}).values())
        return created, failed

    def delete(self, keys, check=None):
        for i in range(0, len(keys), 50):
            batch = keys[i:i + 50]
            try:
                s, h, t = self.write("DELETE", self.lib + "/items?itemKey=" + ",".join(batch),
                                     None, {"If-Unmodified-Since-Version": self.library_version()},
                                     check=(lambda: check(batch)) if check else None)
            except AlreadyGone:
                continue
            if s not in (204, 200):
                raise RuntimeError(f"delete failed (HTTP {s}): {t[:300]}")
        return len(keys)

    def update(self, changes):
        """Changes to existing items, each {key, version, fields…}: (the keys the local API took, its failures). The
        version guards each item: one that changed since it was read is not written. A batch that fails as a whole ends
        the run; whether it was taken, the read-back says."""
        done, failed = [], []
        for i in range(0, len(changes), 50):
            s, h, t = self.write("POST", self.lib + "/items", changes[i:i + 50])
            if s != 200:
                return done, failed + [{"message": f"update failed (HTTP {s}): {t[:300]}", "items": f"{i + 1}-{len(changes)} of {len(changes)}"}]
            d = json.loads(t)
            done += [v if isinstance(v, str) else (v or {}).get("key") for v in list((d.get("successful") or {}).values()) + list((d.get("unchanged") or {}).values())]
            failed += list((d.get("failed") or {}).values())
        return [k for k in done if k], failed

    def trash(self, rows):
        """Move items to Zotero's trash (recoverable there); `rows` are their API rows, whose versions guard the write."""
        for i in range(0, len(rows), 50):
            body = [{"key": r["key"], "version": r["data"].get("version", r.get("version", 0)), "deleted": True} for r in rows[i:i + 50]]
            s, h, t = self.write("POST", self.lib + "/items", body)
            failed = (json.loads(t).get("failed") or {}) if s == 200 else None
            if s != 200 or failed:
                raise RuntimeError(f"moving notes to the trash failed (HTTP {s}): {(json.dumps(failed) if failed else t)[:300]}")
        return len(rows)


def parse_position(value):
    """annotationPosition arrives as a JSON string from the local API and as an object from the plugin."""
    try:
        pos = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return {}
    return pos if isinstance(pos, dict) else {}


def page_rects(pos):
    """The rectangles of a parsed position by page index: a highlight over a page break has some on the next page too."""
    try:
        page = int(pos.get("pageIndex"))
    except (TypeError, ValueError):
        return {}
    return {p: rs for p, rs in ((page, position_rects(pos)), (page + 1, position_rects(pos, "nextPageRects"))) if rs}


def share_place(a, b):
    """Whether two parsed positions cover the same words somewhere (_covers), on either page."""
    a, b = page_rects(a), page_rects(b)
    return any(_covers(r, b.get(p, [])) for p, rs in a.items() for r in rs)


def position_rects(pos, name="rects"):
    """The rectangles of a parsed position, each as four floats; an entry that is not four numbers is left out."""
    out = []
    rects = pos.get(name)
    for r in rects if isinstance(rects, list) else []:
        try:
            if len(r) == 4:
                out.append([float(v) for v in r])
        except (TypeError, ValueError):
            pass
    return out


def _api_annotation(r):
    # the tool's own annotations whole, with the dates that show whether the user changed them after they were written
    d = r["data"]
    tags = [t["tag"] for t in d.get("tags", [])]
    cut = None if set(tags) & OWN_TAGS else 80
    return {"key": r["key"], "type": d["annotationType"], "color": d.get("annotationColor"), "author": d.get("annotationAuthorName", ""),
            "tags": tags, "pageLabel": d.get("annotationPageLabel"), "text": (d.get("annotationText") or "")[:cut],
            "comment": (d.get("annotationComment") or "")[:cut], "added": d.get("dateAdded"), "modified": d.get("dateModified"),
            "position": parse_position(d.get("annotationPosition")), "sortIndex": d.get("annotationSortIndex"),
            "version": d.get("version", r.get("version"))}


def api_list(cfg, api):
    anns = [_api_annotation(r) for r in api.children(cfg["attachment_key"], "annotation")]
    notes = []
    if cfg.get("item_key"):
        for c in api.children(cfg["item_key"]):
            if c["data"]["itemType"] == "note":
                tags = [t["tag"] for t in c["data"].get("tags", [])]
                notes.append(dict({"key": c["key"], "title": note_title_from_html(c["data"].get("note", "")), "tags": tags},
                                  **({"html": c["data"].get("note", "")} if set(tags) & OWN_TAGS else {})))
    return {"ok": True, "backend": "api", "attachmentKey": cfg["attachment_key"], "annotations": anns, "notes": notes}


API_FIELDS = {"comment": "annotationComment", "color": "annotationColor", "text": "annotationText", "position": "annotationPosition",
              "pageLabel": "annotationPageLabel", "sortIndex": "annotationSortIndex"}


def api_items(cfg, out):
    """The local API's item JSON of the annotations to create: the tool's tag first, then the annotation's own tags."""
    items = []
    for a in out:
        it = {"itemType": "annotation", "parentItem": cfg["attachment_key"], "annotationType": a["type"],
              "annotationComment": a.get("comment", ""), "annotationColor": a["color"],
              "annotationPageLabel": a["pageLabel"], "annotationSortIndex": a["sortIndex"],
              "annotationPosition": json.dumps(a["position"]),
              "tags": [{"tag": TAG}] + [{"tag": t} for t in a.get("tags") or [] if t not in OWN_TAGS]}
        if a["type"] in ("highlight", "underline"):
            it["annotationText"] = a.get("text", "")
        items.append(it)
    return items


def api_apply(cfg, out, api, plan=None):
    # An item_key that is not the attachment's parent is refused before anything is written, as the plugin refuses it.
    item_key, att_key = cfg.get("item_key"), cfg["attachment_key"]
    sent = cfg.get("_sent", {})
    lock = cfg.get("_apply_lock")
    if isinstance(api, LocalApi):
        api.lock = lock
    if item_key and item_key != att_key and api.item(att_key)["data"].get("parentItem") != item_key:
        raise RuntimeError(f"item {item_key} is not the parent of attachment {att_key}; set item_key to the attachment's parent key from status")
    # Capture old owned keys before creating anything; matching text is not ownership.
    rows = api.children(cfg["attachment_key"], "annotation") if cfg.get("cleanup", False) else []
    version = {r["key"]: r["data"].get("version", r.get("version", 0)) for r in rows}
    expected = (plan or {}).get("seen") or {}

    def changed(row):
        # A local edit may be visible before the item's version or modification time changes.
        state = expected.get(row["key"], {}).get("state")
        if not state:
            return False
        now = _api_annotation(row)
        return any(set(now[f]) != set(value) if f == "tags" else now.get(f) != value for f, value in state.items())

    to_delete, kept = [], 0
    for r in rows:
        tags = {t["tag"] for t in r["data"].get("tags", [])}
        if tags & OWN_TAGS:
            if changed(r):
                raise RuntimeError(f"the tool's annotations on the attachment changed since they were read ({r['key']}); run again")
            to_delete.append(r["key"])
        else:
            kept += 1
    result = {"ok": False, "backend": "api", "removed": 0, "kept": kept,
              "noteCreated": False, "notesTrashed": 0, "created": {},
              "createdKeys": [], "noteKeys": [], "failed": []}
    changes = []
    if plan is not None:   # a rewrite in place: the tool's annotations as the plan read them, else nothing is written
        planned = [u["key"] for u in plan["update"]] + [k["key"] for k in plan["keep"]] + plan["remove"]
        if cfg.get("cleanup", False) and sorted(planned) != sorted(to_delete):
            raise RuntimeError("the tool's annotations on the attachment changed since they were read; run again")
        # each one it changes or removes as the listing saw it: one changed since (while the run read the PDF) is not
        # overwritten or deleted
        for k, seen in expected.items():
            if seen.get("version") is not None and k in version and version[k] != seen["version"]:
                raise RuntimeError(f"the tool's annotations on the attachment changed since they were read ({k}); run again")
            if seen.get("version") is not None:
                version[k] = seen["version"]
        listed_tags = {r["key"]: [t["tag"] for t in r["data"].get("tags", [])] for r in rows}

        def api_change(u):
            change = {"key": u["key"], "version": version[u["key"]]}
            for f, v in u["fields"].items():
                if f == "tags":
                    keep = [t for t in listed_tags.get(u["key"], []) if t not in v.get("remove", [])]
                    change["tags"] = [{"tag": t} for t in keep + [t for t in v.get("add", []) if t not in keep]]
                else:
                    change[API_FIELDS[f]] = json.dumps(v) if f == "position" else v
            return change
        changes = [api_change(u) for u in plan["update"]]
        to_delete = list(plan["remove"])
        result.update(updatedKeys=[], keptKeys=[k["key"] for k in plan["keep"]])
        out = [out[i] for i in plan["create"]]
    victims, note, update_note = [], None, None
    # (1) Child note: the local API has no transaction, so it is written after every annotation was accepted (3); old
    #     notes stay until then, and with note_replace the tool's earlier notes then go to the trash. A tool note with
    #     the same text is not written again.
    if cfg.get("note_html") and cfg.get("item_key"):
        html = reading_note(cfg)
        prefix = cfg.get("note_title_prefix") or cfg.get("note_title") or ""
        existing = [c for c in api.children(cfg["item_key"]) if c["data"]["itemType"] == "note"]
        same = next((c for c in existing if _own(c) and note_body(c["data"].get("note", "")) == note_body(html)), None)
        # the tool's note this folder wrote, which the plan rewrites in place
        target = next((c for c in existing if _own(c) and plan and plan.get("note") and c["key"] == plan["note"]["update"]
                       and c["data"].get("note", "") == plan["note"].get("expect")), None)
        if cfg.get("note_replace"):
            only = cfg.get("note_title_prefix") or ""
            victims = [c for c in existing if _own(c) and c is not same and c is not target
                       and note_title_from_html(c["data"].get("note", "")).startswith(only)]
        if same:
            result["noteSkipped"] = f"the tool's note {same['key']} has the same text"
            if target is not None and target is not same:
                victims.append(target)
        else:
            titles = [note_title_from_html(c["data"].get("note", "")) for c in existing if c not in victims and c is not target]
            html, _ = version_note(html, prefix, titles)
            _sent_note(cfg, html)
            if target is not None:
                update_note = {"key": target["key"], "version": target["data"].get("version", target.get("version", 0)), "note": html}
            else:
                note = {"itemType": "note", "parentItem": cfg["item_key"], "note": html, "tags": [{"tag": TAG}]}
    # (2) annotations
    items = api_items(cfg, out)
    if lock:
        lock.check()
    # The local API names each successful input by its index in the batch, even on partial success.
    acknowledged = {}
    if isinstance(api, LocalApi):
        created_keys, failed = api.create(items, acknowledged)
    else:
        created_keys, failed = api.create(items)
        if len(created_keys) == len(items):
            acknowledged = {key: (i, None) for i, key in enumerate(created_keys)}
    sent["indices"] = {k: i for k, (i, _) in acknowledged.items()}
    if lock:
        lock.check(created_keys)
    result["createdKeys"] = created_keys
    if failed or len(set(created_keys)) != len(items):
        result["failed"] = failed or [{"message": "annotation creation returned fewer unique keys than requested"}]
        result["created"] = {"created_keys": len(created_keys), "failed": result["failed"]}
        return result
    counts = {}
    for a in out:
        counts[a["type"]] = counts.get(a["type"], 0) + 1
    result["created"] = counts   # the annotations created; a rewrite in place counts its updates in updatedKeys
    # (3) the note; when it is not written, the new annotations are removed again, so that a failed write leaves nothing
    if note:
        keys, failed = api.create([note])
        if lock:
            lock.check(keys)
        result["noteKeys"] = keys
        result["noteCreated"] = not failed and len(keys) == 1
        if not result["noteCreated"]:
            result["failed"] = failed or [{"message": "note creation returned no unique item key"}]

            def check_rollback(batch):
                # A user may have edited an annotation or taken off the tool's tag while the note was being written.
                rows = api_list({"attachment_key": att_key}, api)["annotations"]
                current = {a["key"]: a for a in rows}
                for key in batch:
                    i, version = acknowledged[key]
                    a, expected = current.get(key), out[i]
                    fields = {f: expected[f] for f in API_FIELDS if f in expected}
                    if (not a or (version is not None and a.get("version") != version) or a["type"] != expected["type"]
                            or set(a["tags"]) != {t["tag"] for t in items[i]["tags"]} or not _matches_update(a, fields, "api")):
                        raise RuntimeError(f"annotation {key} changed before rollback")

            rolled_back = 0
            try:
                if keys:
                    raise RuntimeError("the note creation returned unexpected keys")
                for i in range(0, len(created_keys), 50):
                    batch = created_keys[i:i + 50]
                    if isinstance(api, LocalApi):
                        api.delete(batch, check=check_rollback)
                    else:
                        check_rollback(batch)
                        api.delete(batch)
                    rolled_back += len(batch)
                result.update(createdKeys=[], noteKeys=[], created={}, undone="the new annotations were removed again, since the note was not written")
            except Exception as e:
                if rolled_back:
                    result["createdKeys"] = created_keys[rolled_back:]
                    result["created"] = dict(collections.Counter(out[acknowledged[k][0]]["type"] for k in result["createdKeys"]))
                result["undoError"] = f"the new annotations stay, since removing them failed: {e}; run --list before running again"
            return result
    # (4) the changes in place: the reading note and the annotations that changed; each version guards its item
    if update_note or changes:
        taken = None
        updates = ([update_note] if update_note else []) + changes
        try:
            answer = api.update(updates)
            taken, failed = answer if isinstance(answer, tuple) else (None, answer)
        except Exception as e:
            failed = [{"message": str(e)}]
        if failed:
            result["updateError"] = "; ".join(str(f.get("message", f)) for f in failed)[:600]
        # the changes made: those the answer took, else all but those that failed by their key (none when a failure names
        # no key); the read-back has the last word (_record_prints)
        if taken is None:
            missed = {f.get("key") if isinstance(f, dict) else None for f in failed}
            taken = [] if None in missed else [c["key"] for c in updates if c["key"] not in missed]
        taken = set(taken)
        result["updatedKeys"] = [c["key"] for c in changes if c["key"] in taken]
        if update_note and update_note["key"] in taken:
            result.update(noteKeys=[update_note["key"]], noteUpdated=True)
        if failed:   # what is left of the earlier set stays; a run again takes it from there
            result["ok"] = True
            return result
    asked = set()   # the batches a request was sent for

    def check_removal(batch):
        # The earlier read predates the creates and updates, which can take minutes. Check each batch once more
        # under the DELETE's library version, so a concurrent edit either shows up here or causes a 412.
        current = {r["key"]: r for r in api.children(att_key, "annotation") if _own(r)}
        if tuple(batch) in asked and not any(key in current for key in batch):
            raise AlreadyGone
        for key in batch:
            row = current.get(key)
            if not row or row["data"].get("version", row.get("version", 0)) != version[key] or changed(row):
                raise RuntimeError(f"annotation {key} changed before deletion; run again")
        if lock:
            lock.check()
        asked.add(tuple(batch))

    # Do not remove earlier work if either creation call failed.
    try:   # the new items are written; a failure here leaves earlier ones in place
        for i in range(0, len(to_delete), 50):
            batch = to_delete[i:i + 50]
            if isinstance(api, LocalApi):
                result["removed"] += api.delete(batch, check=check_removal)
            else:
                check_removal(batch)
                result["removed"] += api.delete(batch)
            if lock:
                lock.check(result["removed"])
        if lock and victims:
            lock.check(result.get("updatedKeys") or result.get("noteUpdated"))
        result["notesTrashed"] = api.trash(victims) if victims else 0
    except Exception as e:
        result["removeError"] = str(e)
    result["ok"] = True
    return result


# ---------------------------------------------------------------------------
# Backend 2: Scholium plugin (Zotero 7 and later)
# ---------------------------------------------------------------------------
def zotero_prefs_data_dir(profile_roots=None):
    """Data directory recorded in Zotero's prefs.js (`extensions.zotero.dataDir`), or None."""
    if profile_roots is None:
        profile_roots = []
        if os.environ.get("APPDATA"):
            profile_roots.append(os.path.join(os.environ["APPDATA"], "Zotero", "Zotero", "Profiles"))
        profile_roots.append(os.path.expanduser("~/Library/Application Support/Zotero/Profiles"))
        profile_roots.append(os.path.expanduser("~/.zotero/zotero"))
    for root in profile_roots:
        for prefs in sorted(glob.glob(os.path.join(root, "*", "prefs.js"))):
            try:
                text = open(prefs, encoding="utf8", errors="ignore").read()
            except OSError:
                continue
            m = re.search(r'user_pref\("extensions\.zotero\.dataDir",\s*"((?:[^"\\]|\\.)*)"\)', text)
            if m:
                try:
                    return json.loads('"' + m.group(1) + '"')  # prefs.js uses JavaScript string escapes
                except ValueError:
                    continue
    return None


def _data_dir_candidates(cfg):
    """Possible Zotero data directories, most specific first: the configuration, the ZOTERO_DATA_DIR
    environment variable, the PDF path (…/storage/<KEY>/file.pdf), Zotero's prefs.js, and the default."""
    c = []
    if cfg and cfg.get("data_dir"):
        c.append(cfg["data_dir"])
    if os.environ.get("ZOTERO_DATA_DIR"):
        c.append(os.environ["ZOTERO_DATA_DIR"])
    if cfg and cfg.get("pdf"):
        p = os.path.abspath(cfg["pdf"]).replace("\\", "/")
        if "/storage/" in p:
            c.append(p.split("/storage/")[0])
    prefs = zotero_prefs_data_dir()
    if prefs:
        c.append(prefs)
    c.append(os.path.join(os.path.expanduser("~"), "Zotero"))
    return c


def zotero_data_dir(cfg=None):
    """The Zotero data directory: the first candidate that contains zotero.sqlite, else the first that exists,
    else the default location."""
    cands = _data_dir_candidates(cfg)
    for d in cands:
        if os.path.isfile(os.path.join(d, "zotero.sqlite")):
            return d
    for d in cands:
        if os.path.isdir(d):
            return d
    return cands[-1]


def profile_dir(cfg=None):
    """Directory of profile.json and profile.md: <Zotero data dir>/scholium/, Scholium's folder. The profile
    describes the annotation habits of one library, so it is kept next to that library rather than in the user
    configuration directory."""
    return os.path.join(zotero_data_dir(cfg), "scholium")


def old_profile_dir(cfg=None):
    """Location used before Scholium's folder: <Zotero data dir>/zotero-scholium/."""
    return os.path.join(zotero_data_dir(cfg), "zotero-scholium")


def profile_md_path(cfg=None):
    """The profile the tool follows: profile.md in Scholium's folder, or in the earlier folder while only that one has it."""
    new = os.path.join(profile_dir(cfg), "profile.md")
    old = os.path.join(old_profile_dir(cfg), "profile.md")
    return old if not os.path.exists(new) and os.path.exists(old) else new


def move_old_profile(cfg=None):
    """profile.md and profile.json of the earlier folder moved into Scholium's folder, where it has neither; the earlier
    folder goes once it is empty. The paths moved."""
    old, new, moved = old_profile_dir(cfg), profile_dir(cfg), []
    for name in ("profile.md", "profile.json"):
        src, dst = os.path.join(old, name), os.path.join(new, name)
        if os.path.exists(src) and not os.path.exists(dst):
            os.makedirs(new, exist_ok=True)
            os.replace(src, dst)
            moved.append(src)
    try:
        os.rmdir(old)
    except OSError:
        pass
    return moved


def legacy_profile_dir():
    """Location used by versions before 0.1.0: the user configuration directory."""
    return os.path.join(os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config"), "zotero-scholium")


PLUGIN_PATHS = ("/scholium", "/scholium-bridge")   # the endpoints' base paths; Scholium Bridge 0.1.9 has only the second
TOKEN_FILES = ("scholium.token", "scholium-bridge.token")   # Scholium Bridge 0.1.9 keeps its token in the second
PLUGIN_NOT_INSTALLED = "Scholium plugin is not installed (HTTP 404)"
PLUGIN_MY_LIBRARY_ONLY = ("the Scholium plugin installed reads and writes My Library only; update it to annotate a paper of a "
                          "group library")


def plugin_library(cfg):
    """The library of a request to the plugin: a group by its id (groupID), another library by its id (libraryID); My
    Library without either. A plugin before 0.2.2 ignores them and looks in My Library."""
    if (cfg or {}).get("group_id"):
        return {"groupID": int(cfg["group_id"])}
    if (cfg or {}).get("library_id"):
        return {"libraryID": int(cfg["library_id"])}
    return {}


def plugin_connect(cfg):
    """(token, the attachment's listing, the endpoints' base path) once the plugin answers; (None, reason, None)
    otherwise. The connection check is the list request itself, so the listing comes with it ({"ok": False, "error": ...}
    when it failed). Scholium Bridge 0.1.9's endpoints are asked when Scholium's are not found."""
    token = None
    for d in _data_dir_candidates(cfg):
        found = [p for p in (os.path.join(d, name) for name in TOKEN_FILES) if os.path.exists(p)]
        if found:
            token = open(found[0], encoding="utf8").read().strip()
            break
    for base in PLUGIN_PATHS:
        s, h, t = http("POST", base + "/list", dict({"attachmentKey": cfg.get("attachment_key", ""), "noteHtml": True}, **plugin_library(cfg)),
                       {"X-Annotate-Token": token or ""}, timeout=15)
        if s != 404:
            break
    if s == 0:
        return None, "Zotero is not running or its local server is disabled (" + t[:80] + "); start Zotero, then run again", None
    if s == 404:
        return None, PLUGIN_NOT_INSTALLED, None
    if s == 401:
        return None, "token mismatch or token file not found (scholium.token in the Zotero data directory; set data_dir in the config)", None
    if not token:
        return None, ("token file not found (looked in: %s); set data_dir in the config to Zotero's data directory"
                      % ", ".join(_data_dir_candidates(cfg))), None
    res = json.loads(t) if s == 200 else {}
    if not res.get("ok"):
        return token, {"ok": False, "error": "list failed (HTTP %s): %s" % (s, t[:200])}, base
    if plugin_library(cfg) and "libraryID" not in res:   # a plugin before 0.2.2 reads and writes My Library only
        return token, {"ok": False, "error": PLUGIN_MY_LIBRARY_ONLY}, base
    res["backend"] = "plugin"
    return token, res, base


def plugin_list(cfg):
    token, res, _ = plugin_connect(cfg)
    if not token:
        return None, res
    # An older plugin's prefix cannot verify a rewrite.
    if res.get("ok") and not res.get("fullText"):
        for a in res.get("annotations", []):
            if set(a.get("tags") or []) & OWN_TAGS and any(_at_plugin_limit(a.get(f) or "") for f in ("text", "comment")):
                return None, "the plugin may have shortened a long annotation; update Scholium or use --backend api"
    return (res, None) if res["ok"] else (None, res["error"])


def plugin_apply(cfg, out, plan=None):
    token, lst, base = plugin_connect(cfg)
    if not token:
        return None, lst
    if not lst.get("ok"):   # nothing is written where the attachment could not be read
        return None, lst.get("error")
    if "_plugin_token" in cfg and (token != cfg["_plugin_token"] or (plan is not None and not lst.get("canUpdate"))):
        return None, "the plugin changed since the attachment was read; run again"
    if not lst.get("canUpdate"):
        plan = None
    target = plan["note"]["update"] if plan and plan.get("note") else None
    expect = plan["note"].get("expect") if target else None
    html = reading_note(cfg) if cfg.get("note_html") else None
    prefix = cfg.get("note_title_prefix") or cfg.get("note_title") or ""
    only = cfg.get("note_title_prefix") or ""
    replace = bool(cfg.get("note_replace", False))
    if html:   # the notes the run leaves in place decide the version in the new note's title
        stay = [n["title"] for n in lst.get("notes", [])
                if n.get("key") != target and not (replace and set(n.get("tags") or []) & OWN_TAGS and (n["title"] or "").startswith(only))]
        html, prefix = version_note(html, prefix, stay)
        _sent_note(cfg, html)
    # trashOwn and trashTitlePrefix are new keys: an older plugin ignores them and trashes nothing
    payload = {"itemKey": cfg["item_key"], "attachmentKey": cfg["attachment_key"],
               "cleanup": bool(cfg.get("cleanup", False)), "cleanupExternal": bool(cfg.get("cleanup_external")), "tag": TAG, "legacyTags": sorted(LEGACY_TAGS), "annotations": out,
               "note": dict({"html": html, "titlePrefix": prefix, "trashOwn": replace, "trashTitlePrefix": only},
                            **({"updateKey": target, "expectHtml": expect} if target else {})) if html else None,
               **plugin_library(cfg)}
    if plan is not None:
        payload.update(rewrite=True, annotations=[out[i] for i in plan["create"]], keep=[k["key"] for k in plan["keep"]],
                       updates=[dict({"key": u["key"]}, **u["fields"]) for u in plan["update"]], remove=list(plan["remove"]),
                       expect={k: s["modified"] for k, s in (plan.get("seen") or {}).items() if s.get("modified")},
                       expectState={k: s["state"] for k, s in (plan.get("seen") or {}).items() if s.get("state")})
    if cfg.get("_apply_lock"):
        cfg["_apply_lock"].check()
    s, h, t = http("POST", base + "/apply", payload, {"X-Annotate-Token": token}, timeout=LocalApi.WRITE_TIMEOUT)
    res = json.loads(t) if s == 200 else {}
    if not res.get("ok"):
        return None, "apply failed (HTTP %s): %s" % (s, t[:200])
    res["backend"] = "plugin"
    if html and replace and "notesTrashed" not in res:
        res["noteReplace"] = "not done: plugins before 0.1.9 leave earlier notes in place; install Scholium"
    return res, None


# ---------------------------------------------------------------------------
# Backend 3: "Run JavaScript" file (manual execution)
# ---------------------------------------------------------------------------
def render_js(cfg, out, plan=None):
    html = reading_note(cfg) if cfg.get("note_html") else None
    # a rewrite in place (rewrite_plan): the annotations to create, and those to change, keep and remove by their keys
    rewrite = None
    if plan is not None:
        rewrite = {"updates": [dict({"key": u["key"]}, **u["fields"]) for u in plan["update"]], "keep": [k["key"] for k in plan["keep"]],
                   "remove": list(plan["remove"]), "noteUpdate": plan["note"]["update"] if plan.get("note") else None,
                   "noteExpect": plan["note"].get("expect") if plan.get("note") else None,
                   "expect": {k: s["modified"] for k, s in (plan.get("seen") or {}).items() if s.get("modified")},
                   "expectState": {k: s["state"] for k, s in (plan.get("seen") or {}).items() if s.get("state")}}
        out = [out[i] for i in plan["create"]]
    title_prefix = cfg.get("note_title_prefix") or cfg.get("note_title") or ""
    replace = bool(html and cfg.get("note_replace"))
    note_step = ("create a child note unless a note of this tool has the same text; " +
                 ("then move the tool's other notes" + (" whose title starts with the prefix" if cfg.get("note_title_prefix") else "") +
                  " to the trash (step 2)" if replace else "a note with the same title gets a versioned title; no note is deleted")
                 if html else "(no child note in this run)")
    n_h = sum(1 for a in out if a["type"] in ("highlight", "underline")); n_t = len(out) - n_h
    return f"""// Usage: in Zotero, open Tools -> Developer -> Run JavaScript, enable "Run as async function",
// paste the entire content of this file, and click Run.
// Effect (all changes are made in the Zotero database; the PDF file is not modified):
//   (0) {(f"rewrite the tool's annotations in place: change {len(rewrite['updates'])}, keep {len(rewrite['keep'])} as they are and delete {len(rewrite['remove'])} (step 2), stopping when they are not the ones read;" if cfg.get('cleanup', False) else "keep every existing annotation (cleanup disabled);") if rewrite else ('delete annotations carrying a current or legacy tool tag on the attachment, once the new ones are saved (step 2);' if cfg.get('cleanup', False) else 'keep every existing annotation (cleanup disabled);')}
//   (1) {note_step};
//   (2) create {n_h} highlight/underline annotations and {n_t} margin text annotations; a failure leaves the old ones.
var ITEM_KEY = {json.dumps(cfg['item_key'])}, ATT_KEY = {json.dumps(cfg['attachment_key'])}, TAG = {json.dumps(TAG)};
var OWN_TAGS = {json.dumps(sorted(OWN_TAGS))};
var CLEANUP = {json.dumps(bool(cfg.get('cleanup', False)))};
var CLEANUP_EXTERNAL = {json.dumps(bool(cfg.get('cleanup_external', False)))};
var NOTE_HTML = {json.dumps(html, ensure_ascii=False)};
var NOTE_TITLE_PREFIX = {json.dumps(title_prefix, ensure_ascii=False)};
var NOTE_REPLACE = {json.dumps(replace)}, TRASH_TITLE_PREFIX = {json.dumps(cfg.get('note_title_prefix') or '', ensure_ascii=False)};
var ANNOTATIONS = {json.dumps(out, ensure_ascii=False)};
var REWRITE = {json.dumps(rewrite, ensure_ascii=False)};

var GROUP_ID = {json.dumps(cfg.get('group_id'))}, LIBRARY_ID = {json.dumps(cfg.get('library_id'))};
var libraryID = GROUP_ID ? Zotero.Groups.getLibraryIDFromGroupID(GROUP_ID) : LIBRARY_ID || Zotero.Libraries.userLibraryID;
if (!libraryID) throw new Error("group not found in this Zotero: " + GROUP_ID);
var parent = Zotero.Items.getByLibraryAndKey(libraryID, ITEM_KEY);
var att = Zotero.Items.getByLibraryAndKey(libraryID, ATT_KEY);
if (!parent) throw new Error("item not found: " + ITEM_KEY);
if (!att) throw new Error("attachment not found: " + ATT_KEY);
if (ITEM_KEY !== ATT_KEY && att.parentID !== parent.id) throw new Error("item " + ITEM_KEY + " is not the parent of attachment " + ATT_KEY + "; set item_key to the attachment's parent key from status");

var old = [], kept = 0, changes = [];
var ownAnn = a => a.getTags().some(t => OWN_TAGS.includes(t.tag));
if (REWRITE) {{
  // the tool's annotations as they were read: those to change, keep and delete, and no other of the tool's
  let byKey = new Map(att.getAnnotations().map(a => [a.key, a]));
  let all = REWRITE.updates.map(u => u.key).concat(REWRITE.keep, REWRITE.remove), named = new Set(all);
  if (named.size !== all.length) throw new Error("an annotation is named twice in the rewrite; run the tool again");
  let stranger = k => new Error("annotation " + k + " is not one of the tool's on this attachment; run the tool again");
  for (let k of REWRITE.updates.map(u => u.key).concat(REWRITE.keep)) if (!byKey.has(k) || !ownAnn(byKey.get(k))) throw stranger(k);
  for (let k of REWRITE.remove) if (!byKey.has(k) || !(ownAnn(byKey.get(k)) || (CLEANUP_EXTERNAL && byKey.get(k).annotationIsExternal))) throw stranger(k);
  // each one it changes or removes as the tool read it: the file may run long after it was written
  let day = s => String(s || "").replace("T", " ").replace(/Z$/, "").replace(/\\.\\d+$/, "").trim();
  for (let [k, d] of Object.entries(REWRITE.expect || {{}})) if (byKey.has(k) && day(byKey.get(k).dateModified) !== day(d)) throw new Error("the tool's annotations on the attachment changed since they were read (" + k + "); run the tool again");
  for (let [k, seen] of Object.entries(REWRITE.expectState || {{}})) {{
    let a = byKey.get(k);
    let now = {{ type: a.annotationType, text: a.annotationText || "", comment: a.annotationComment || "", color: a.annotationColor,
                pageLabel: a.annotationPageLabel, sortIndex: a.annotationSortIndex, position: JSON.parse(a.annotationPosition || "{{}}"),
                tags: a.getTags().map(t => t.tag) }};
    let value = (row, f) => JSON.stringify(f === "tags" ? row.tags.slice().sort() : row[f] ?? null);
    if (Object.keys(seen).some(f => value(now, f) !== value(seen, f))) throw new Error("the tool's annotations on the attachment changed since they were read (" + k + "); run the tool again");
  }}
  if (CLEANUP) for (let a of byKey.values()) if (ownAnn(a) && !named.has(a.key)) throw new Error("the tool's annotations on the attachment changed since they were read; run the tool again");
  old = REWRITE.remove.map(k => byKey.get(k));
  changes = REWRITE.updates.map(u => [byKey.get(u.key), u]);
  for (let a of byKey.values()) if (!ownAnn(a)) kept++;
}} else {{
  for (let a of (CLEANUP ? att.getAnnotations() : [])) {{
    if (ownAnn(a)) {{ old.push(a); }} else {{ kept++; }}
  }}
}}

var noteCreated = false, noteUpdated = false, noteSame = null, trash = [], noteSave = null, noteInPlace = false;
if (NOTE_HTML) {{
  let body = h => String(h || "").replace(/<h1[^>]*>[\\s\\S]*?<\\/h1>/i, " ").replace(/<[^>]+>/g, " ").replace(/&nbsp;/g, " ")
    .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/\\s+/g, " ").trim();
  let notes = Zotero.Items.get(parent.getNotes());
  let own = n => n.getTags().some(t => OWN_TAGS.includes(t.tag));
  noteSame = notes.find(n => own(n) && body(n.getNote()) === body(NOTE_HTML)) || null;
  // the tool's note the folder wrote, rewritten in place while it is as it was read; else it goes to the trash
  let target = REWRITE && REWRITE.noteUpdate ? notes.find(n => own(n) && n.key === REWRITE.noteUpdate && n.getNote() === REWRITE.noteExpect) || null : null;
  if (NOTE_REPLACE) trash = notes.filter(n => own(n) && n !== noteSame && n !== target && (n.getNoteTitle() || "").startsWith(TRASH_TITLE_PREFIX)).map(n => n.id);
  if (noteSame && target && target !== noteSame) trash.push(target.id);
  let existing = notes.filter(n => !trash.includes(n.id) && n !== target).map(n => n.getNoteTitle());
  let same = existing.filter(t => t && NOTE_TITLE_PREFIX && t.startsWith(NOTE_TITLE_PREFIX));
  let html = NOTE_HTML;
  if (same.length) {{
    let d = new Date(), ds = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    html = html.replace(/<h1([^>]*)>([\\s\\S]*?)<\\/h1>/i, (m, attrs, t) => "<h1" + attrs + ">" + t.replace(/\\s*\\(v\\d+, \\d{{4}}-\\d{{2}}-\\d{{2}}\\)\\s*$/, "") + " (v" + (same.length + 1) + ", " + ds + ")</h1>");
  }}
  // saved with the annotations, in their transaction
  if (!noteSame && target) {{
    target.setNote(html);
    noteSave = target;
    noteInPlace = true;
  }} else if (!noteSame) {{
    let note = new Zotero.Item("note");
    note.libraryID = libraryID;
    note.parentID = parent.id;
    note.setNote(html);
    note.setTags([{{tag: TAG}}]);
    noteSave = note;
  }}
}}

var created = {{highlight: 0, underline: 0, text: 0, note: 0, image: 0}};
await Zotero.DB.executeTransaction(async function () {{
  for (let a of ANNOTATIONS) {{
    let ann = new Zotero.Item("annotation");
    ann.libraryID = libraryID;
    ann.parentID = att.id;
    let type = a.type;
    try {{ ann.annotationType = type; }}
    catch (e) {{ type = "note"; ann.annotationType = type; }}  // Zotero without text annotations: fall back to a sticky note
    if (type === "highlight" || type === "underline") ann.annotationText = a.text;
    ann.annotationComment = a.comment;
    ann.annotationColor = a.color;
    ann.annotationPageLabel = a.pageLabel;
    ann.annotationSortIndex = a.sortIndex;
    let pos = Object.assign({{}}, a.position);
    if (type === "note") {{ delete pos.fontSize; delete pos.rotation; let r = pos.rects[0]; pos.rects = [[r[0], r[3] - 22, r[0] + 22, r[3]]]; }}
    ann.annotationPosition = JSON.stringify(pos);
    ann.setTags([{{tag: TAG}}].concat((a.tags || []).map(t => ({{tag: t}}))));
    await ann.save();
    created[type]++;
  }}
  // the changes in place: only the fields that changed
  for (let [ann, u] of changes) {{
    if ("comment" in u) ann.annotationComment = u.comment;
    if ("color" in u) ann.annotationColor = u.color;
    if ("text" in u && (ann.annotationType === "highlight" || ann.annotationType === "underline")) ann.annotationText = u.text;
    if ("pageLabel" in u) ann.annotationPageLabel = u.pageLabel;
    if ("sortIndex" in u) ann.annotationSortIndex = u.sortIndex;
    if (u.tags) {{
      for (let t of (u.tags.remove || [])) if (t !== TAG) ann.removeTag(t);
      for (let t of (u.tags.add || [])) if (t !== TAG) ann.addTag(t);
    }}
    if ("position" in u) {{
      let pos = Object.assign({{}}, u.position);
      if (ann.annotationType === "note") {{ delete pos.fontSize; delete pos.rotation; let r = pos.rects[0]; pos.rects = [[r[0], r[3] - 22, r[0] + 22, r[3]]]; }}
      ann.annotationPosition = JSON.stringify(pos);
    }}
    await ann.save();
  }}
  for (let a of old) await a.erase();
  if (noteSave) {{ await noteSave.save(); if (noteInPlace) noteUpdated = true; else noteCreated = true; }}
}});
if (trash.length) await Zotero.Items.trashTx(trash);
return "removed " + old.length + " old annotations (kept " + kept + " of yours)" + (REWRITE ? "; changed " + changes.length + ", left " + REWRITE.keep.length + " as they were" : "") +
  "; note: " + (NOTE_HTML ? (noteCreated ? "created" : noteUpdated ? "rewritten in place" : noteSame ? "the same text exists already" : "not created") : "none") +
  (trash.length ? "; " + trash.length + " earlier notes of the tool moved to the trash" : "") +
  "; created " + created.highlight + " highlights, " + (created.underline ? created.underline + " underlines, " : "") + created.text + " margin texts" + (created.note ? ", " + created.note + " sticky notes" : "") + (created.image ? ", " + created.image + " framed areas" : "") + ".";
"""


# ---------------------------------------------------------------------------
# Profile: derive the user's annotation habits from their own library (read-only)
# ---------------------------------------------------------------------------
def _cjk_ratio(s):
    return sum(1 for c in s if "一" <= c <= "鿿") / max(1, len(s))


def _median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0


def layout_habits(own):
    """Placement habits of the user's text and sticky-note annotations, from their positions.

    The local API reports no page sizes, so the top region is taken as y1 >= 670 pt (the top 15 % of a Letter page
    and the top 20 % of an A4 page) and the page centre as x = 300 pt. A page-top note is a text annotation in that
    region at least 250 pt wide. Annotations at least 250 pt wide are bands spanning the text column rather than
    margin notes, so they do not vote on the preferred margin side.
    """
    texts, sides, sizes, top = 0, [], [], 0
    for d in own:
        kind = d.get("annotationType")
        if kind not in ("text", "note"):
            continue
        pos = parse_position(d.get("annotationPosition"))
        rects = position_rects(pos)
        if not rects:
            continue
        x0, y0, x1, y1 = rects[0]
        if x1 - x0 < 250:
            sides.append("left" if (x0 + x1) / 2 < 300 else "right")
        if kind == "text":
            texts += 1
            try:
                if pos.get("fontSize"):
                    sizes.append(float(pos["fontSize"]))
            except (TypeError, ValueError):
                pass
            if y1 >= 670 and x1 - x0 >= 250:
                top += 1
    left = sides.count("left") / max(1, len(sides))
    side = "mixed" if len(sides) < 3 or 0.25 < left < 0.75 else ("left" if left >= 0.75 else "right")
    return {"page_top_notes": round(top / max(1, texts), 2), "margin_side": side,
            "text_font_size_median": _median(sizes) if sizes else None}


def profile_from_library(exclude_author=""):
    """Read every annotation and child note made by the user (excluding those created by this tool) and summarise the habits."""
    s, h, t = http("GET", "/api/users/0/items?itemType=annotation&limit=100000", timeout=180)
    if s != 200:
        raise RuntimeError(f"cannot read annotations (HTTP {s}): {_read_failure(s, t)}" if s else zotero_down())
    rows = json.loads(t)
    own = []
    for r in rows:
        d = r["data"]
        tags = {x["tag"] for x in d.get("tags", [])}
        if (tags & OWN_TAGS) or (exclude_author and d.get("annotationAuthorName") == exclude_author):
            continue
        own.append(d)
    n = len(own)
    by_type = collections.Counter(d["annotationType"] for d in own)
    by_color = collections.Counter(d.get("annotationColor") for d in own)
    comments = [(d.get("annotationComment") or "") for d in own]
    with_c = [c for c in comments if c.strip()]
    label_colon = sum(1 for c in with_c if re.match(r"^[^：:\n]{1,10}[：:]", c))
    listy = sum(1 for c in with_c if re.search(r"(^|\n)\s*(\d+[.、)]|[-•*])\s", c))
    multiline = sum(1 for c in with_c if "\n" in c)
    colors = []
    for col, cnt in by_color.most_common():
        if cnt / max(1, n) < 0.03 and len(colors) >= 2:
            break
        xs = [d for d in own if d.get("annotationColor") == col]
        cs = [(d.get("annotationComment") or "").strip() for d in xs]
        cs = [c for c in cs if c]
        colors.append({"color": col, "share": round(cnt / max(1, n), 3), "count": cnt,
                       "types": dict(collections.Counter(d["annotationType"] for d in xs)),
                       "comment_rate": round(len(cs) / max(1, len(xs)), 2),
                       "comment_len_median": _median([len(c) for c in cs]),
                       "sample_comments": [re.sub(r"\s*\n\s*", " / ", c)[:80] for c in cs[:4]],
                       "sample_texts": [(d.get("annotationText") or "")[:80] for d in xs if d.get("annotationText")][:3]})
    per_att = collections.Counter(d["parentItem"] for d in own)
    # child notes, excluding those created by this tool and the "Comment:" stubs Zotero imports from PDF files
    s2, h2, t2 = http("GET", "/api/users/0/items?itemType=note&limit=100000", timeout=180)
    notes = []
    if s2 == 200:
        for r in json.loads(t2):
            d = r["data"]
            if not d.get("parentItem") or ({x["tag"] for x in d.get("tags", [])} & OWN_TAGS):
                continue
            txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", d.get("note", ""))).strip()
            if txt.startswith("Comment:") and len(txt) < 120:
                continue
            notes.append(txt)
    long_notes = [x for x in notes if len(x) >= 300]
    lang = "zh" if with_c and _median([_cjk_ratio(c) for c in with_c]) > 0.3 else "en"
    prof = {
        "source": "library",
        "annotations_analysed": n,
        "language": lang,
        "types": {k: round(v / max(1, n), 3) for k, v in by_type.items()},
        "uses_underline": by_type.get("underline", 0) / max(1, n) > 0.05,
        "uses_margin_text": by_type.get("text", 0) / max(1, n) > 0.05,
        "uses_sticky_notes": by_type.get("note", 0) / max(1, n) > 0.05,
        "comment_rate": round(len(with_c) / max(1, n), 2),
        "comment_len_median": _median([len(c) for c in with_c]),
        "comment_style": {"label_colon_rate": round(label_colon / max(1, len(with_c)), 2),
                          "list_rate": round(listy / max(1, len(with_c)), 2),
                          "multiline_rate": round(multiline / max(1, len(with_c)), 2)},
        "colors": colors,
        "annotations_per_paper_median": _median(list(per_att.values())),
        "annotated_papers": len(per_att),
        "child_notes": {"count": len(notes), "long_notes": len(long_notes), "len_median": _median([len(x) for x in notes])},
        "levels": {("level%d" % (i + 1)): c["color"] for i, c in enumerate(colors[:3])},
        "layout": layout_habits(own),
    }
    return prof


def profile_markdown(p):
    """Render the statistics as a Markdown draft for the assistant to interpret and the user to correct."""
    L = []
    L.append("# Annotation profile (draft derived from the Zotero library)")
    L.append(f"\nBased on {p['annotations_analysed']} annotations on {p['annotated_papers']} papers, "
             f"{p['annotations_per_paper_median']} per annotated paper (median). Correct any statement that does not apply.\n")
    L.append(f"- Language of comments: **{p['language']}**")
    kinds = ", ".join(f"{k} {int(v*100)}%" for k, v in sorted(p["types"].items(), key=lambda x: -x[1]))
    L.append(f"- Annotation kinds used: {kinds}")
    L.append(f"- Margin text annotations: {'yes' if p['uses_margin_text'] else 'rarely'}; underline: "
             f"{'yes' if p['uses_underline'] else 'rarely'}; sticky notes: {'yes' if p['uses_sticky_notes'] else 'rarely'}")
    L.append(f"- Comments on {int(p['comment_rate']*100)}% of annotations, median {p['comment_len_median']} characters; "
             f"label-colon style {int(p['comment_style']['label_colon_rate']*100)}%, lists {int(p['comment_style']['list_rate']*100)}%, "
             f"multi-line {int(p['comment_style']['multiline_rate']*100)}%")
    L.append("- Colours:")
    for c in p["colors"]:
        ex = "; ".join(c["sample_comments"][:2]) or "—"
        L.append(f"  - `{c['color']}` {int(c['share']*100)}% ({', '.join(f'{k} {v}' for k, v in c['types'].items())}); "
                 f"comments on {int(c['comment_rate']*100)}%, e.g. {ex}")
    cn = p["child_notes"]
    L.append(f"- Child notes: {cn['count']} ({cn['long_notes']} longer than 300 characters); reading notes: "
             f"{'yes' if cn['long_notes'] >= 3 else 'not a habit'}")
    lay = p.get("layout")
    if lay:
        size = f"{lay['text_font_size_median']} pt" if lay.get("text_font_size_median") else "unknown"
        L.append(f"- Placement: page-top notes on {int(lay['page_top_notes'] * 100)}% of text annotations; margin side: {lay['margin_side']}; "
                 f"text font size (median): {size}")
    L.append("\n## Interpretation (to be completed by the assistant from the statistics and confirmed by the user)\n")
    L.append("- colour meanings: " + ", ".join(f"`{c['color']}` = ___" for c in p["colors"]))
    L.append("- highlight comments contain: ___ (translation / why it matters / a question / nothing)")
    L.append("- colour levels to use for new annotations: " + ", ".join(f"{k} = `{v}` = ___" for k, v in p["levels"].items()))
    L.append(f"- margin text: {'yes' if p['uses_margin_text'] else 'no'}; voice: ___")
    L.append("- page-top summary: ___ (yes / no; a text annotation across the top of page 1)")
    L.append("- margin side: ___ (auto / left / right)")
    L.append("- sticky notes instead of margin text: ___ (yes / no)")
    L.append(f"- reading note: {'yes' if cn['long_notes'] >= 3 else 'no'}; structure: ___")
    L.append("- tone: ___ (first person or impersonal; whether doubts are recorded; terse labels or full sentences)")
    return "\n".join(L) + "\n"


USER_RULES_MARK = "## User's rules (always win)"
USER_RULES_TEMPLATE = f"""{USER_RULES_MARK}

Rules recorded in this section take precedence over the learned statistics above. Re-running
`profile --from-library` regenerates the sections above and leaves this section unchanged.

- (none yet; add rules here, e.g. "comments are translations", "two colours only: red = core, yellow = other",
  "a three-sentence summary at the top of page 1 of every paper", "margin notes on the right, 9 pt")
"""


INTERPRETATION_MARK = "## Interpretation"


def merge_profile_md(learned_md, existing_md):
    """Replace only the statistics section; preserve the edited interpretation and the user's rules."""
    if existing_md and USER_RULES_MARK in existing_md:
        keep_from = existing_md.index(INTERPRETATION_MARK) if INTERPRETATION_MARK in existing_md else existing_md.index(USER_RULES_MARK)
        stats_only = learned_md[:learned_md.index(INTERPRETATION_MARK)] if INTERPRETATION_MARK in learned_md else learned_md
        return stats_only.rstrip() + "\n\n" + existing_md[keep_from:].rstrip() + "\n"
    return learned_md.rstrip() + "\n\n" + USER_RULES_TEMPLATE


def profile_main(argv):
    ap = argparse.ArgumentParser(prog="scholium profile", description="Derive an annotation profile from the user's own Zotero annotations (read-only).")
    ap.add_argument("--from-library", action="store_true", help="analyse the library of the running Zotero instance")
    ap.add_argument("--exclude-author", default="", help="annotationAuthorName whose annotations are excluded from the analysis (e.g. the name of an automated tool)")
    ap.add_argument("--path", action="store_true", help="print the path of profile.md and exit (no library access)")
    ap.add_argument("--json", action="store_true", help="with --path: print the data directory, the path and whether the file exists as JSON")
    ap.add_argument("--data-dir", default=None, help="Zotero data directory (default: ZOTERO_DATA_DIR, Zotero's prefs.js, or ~/Zotero)")
    ap.add_argument("--out", default=None, help="directory for profile.json and profile.md (default: <Zotero data dir>/scholium/)")
    a = ap.parse_args(argv)
    cfg = {"data_dir": a.data_dir} if a.data_dir else None
    out = a.out or profile_dir(cfg)
    legacy_md = os.path.join(legacy_profile_dir(), "profile.md")
    old_md = os.path.join(old_profile_dir(cfg), "profile.md")
    if a.path:
        md_path = os.path.join(out, "profile.md") if a.out else profile_md_path(cfg)
        if a.json:
            print(json.dumps({"data_dir": zotero_data_dir(cfg), "profile_md": md_path, "exists": os.path.exists(md_path),
                              "old_profile_md": old_md if os.path.exists(old_md) else None,
                              "legacy_profile_md": legacy_md if os.path.exists(legacy_md) else None}, ensure_ascii=False, indent=1))
        else:
            print(md_path)
            if not os.path.exists(md_path):
                print("(the file does not exist yet; run `scholium profile --from-library`)", file=sys.stderr)
        return
    if not a.from_library:
        ap.error("use --from-library to derive the profile, or --path to print its location")
    try:
        prof = profile_from_library(a.exclude_author)
    except RuntimeError as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False, indent=1))
        return 1
    migrated = None
    if not a.out:   # the earlier folder's profile moves into Scholium's folder first
        moved = move_old_profile(cfg)
        migrated = moved[0] if moved else None
    md_path = os.path.join(out, "profile.md")
    os.makedirs(out, exist_ok=True)
    json.dump(prof, open(os.path.join(out, "profile.json"), "w", encoding="utf8"), ensure_ascii=False, indent=1)
    if os.path.exists(md_path):
        existing = open(md_path, encoding="utf8").read()
    elif os.path.exists(legacy_md):
        existing = open(legacy_md, encoding="utf8").read()   # keep the interpretation and the user's rules
        migrated = legacy_md
    else:
        existing = ""
    open(md_path, "w", encoding="utf8").write(merge_profile_md(profile_markdown(prof), existing))
    report = {"written": [os.path.join(out, "profile.json"), md_path], "summary": {
        k: prof[k] for k in ("annotations_analysed", "language", "types", "comment_rate", "comment_len_median", "comment_style", "levels", "child_notes", "layout")}}
    if migrated:
        report["migrated_from"] = migrated
    print(json.dumps(report, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------------------
def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


PLUGIN_FIRST = (0, 1, 9)   # from this plugin version on, `auto` writes through the plugin: one transaction, keys returned
MY_LIBRARY_ID = 1   # Zotero's id of My Library (its libraryID)
API_LIBRARIES = "the local API reaches My Library and groups only"


def _version(text):
    return tuple(int(x) for x in re.findall(r"\d+", str(text or ""))[:3])


def pick_backend(requested, cfg):
    """Return (name, handle, reason). `auto` takes the Scholium plugin when it is recent enough, else the
    local API on Zotero 10 when it is turned on, else an older plugin. When `auto` falls back to the JavaScript
    file, the reason names why each write channel was unavailable. A library that is neither My Library nor a group
    (library_id without group_id) has no path in the local API."""
    plugin = plugin_connect(cfg) if requested in ("auto", "plugin") else None
    if requested == "auto" and plugin[0] and isinstance(plugin[1], dict) and _version(plugin[1].get("version")) >= PLUGIN_FIRST:
        return "plugin", plugin[0], f"Scholium plugin {plugin[1]['version']}"
    other_library = (cfg or {}).get("library_id") not in (None, MY_LIBRARY_ID) and not (cfg or {}).get("group_id")
    ver, sid = zotero_version() if requested in ("auto", "api") and not other_library else (None, None)
    why_not = []
    if requested in ("auto", "api"):
        if other_library:
            why_not.append(API_LIBRARIES)
        elif ver is None:
            why_not.append("Zotero is not running or its local server is disabled")
        elif sid is None:
            why_not.append(LOCAL_API_OFF)
        else:
            major = (_version(ver) or (0,))[0]
            if major >= 10 and sid:
                return "api", LocalApi(sid, library_path((cfg or {}).get("group_id"))), f"Zotero {ver}: official local API write support"
            # Zotero 7 to 9 answer with their version and no server ID: their local API only reads
            why_not.append(f"Zotero {ver or '(version unknown)'}: the local API is read-only before Zotero 10; install the Scholium plugin")
        if requested == "api":
            return None, None, why_not[-1]
    if requested in ("auto", "plugin"):
        token, info, _ = plugin
        if token:
            return "plugin", token, "Scholium plugin"
        if requested == "plugin":
            return None, None, info
        if not any(str(info).startswith(w) for w in why_not):
            why_not.append(str(info))
    if requested in ("auto", "js"):
        return "js", None, ("no write channel available (" + "; ".join(why_not) + "); generated a Run-JavaScript file instead"
                            if requested == "auto" else "Run-JavaScript file requested")
    return None, None, "no backend available"


def backend_choice(value):
    """--backend: `bridge` is taken as `plugin`."""
    return "plugin" if value == "bridge" else value


def _get(path, lib=USER_LIBRARY):
    """A read of the local API (Zotero 7 and later) in a library (library_path), as JSON."""
    s, _, t = http("GET", lib + path)
    if s in (403, 404):
        raise RuntimeError(f"GET {path}: HTTP {s}: {_read_failure(s, t, lib)}")
    if s != 200:
        raise RuntimeError(f"GET {path}: HTTP {s}: {t[:160]}" if s else zotero_down())
    return json.loads(t)


def _own(row):
    return bool({t["tag"] for t in row["data"].get("tags", [])} & OWN_TAGS)


def _plain(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def _paper(key, lib=USER_LIBRARY):
    """The regular item and its PDF attachment rows, from an item key or a PDF attachment key."""
    row = _get(f"/items/{urllib.parse.quote(key)}", lib)
    if row["data"]["itemType"] == "attachment":
        parent = row["data"].get("parentItem")
        if not parent:
            return None, [row], []
        item = _get(f"/items/{parent}", lib)
    else:
        item = row
    kids = _get(f"/items/{item['key']}/children", lib)
    pdfs = [k for k in kids if k["data"]["itemType"] == "attachment" and k["data"].get("contentType") == "application/pdf"]
    return item, pdfs, [k for k in kids if k["data"]["itemType"] == "note"]


VENUE_FIELDS = ("publicationTitle", "proceedingsTitle", "conferenceName", "bookTitle", "university", "repository", "publisher")


def citation(item):
    """The item's key, title and what a citation line needs: authors (the first twelve), date, venue, DOI and URL."""
    d = item["data"]
    people = [c.get("name") or " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x)
              for c in d.get("creators", []) if c.get("creatorType", "author") == "author"]
    out = {"key": item["key"], "title": d.get("title", "")[:200], "year": (d.get("date") or "")[:4],
           "authors": people[:12] + ([f"… {len(people) - 12} more"] if len(people) > 12 else []),
           "date": d.get("date", ""), "venue": next((d[f] for f in VENUE_FIELDS if d.get(f)), ""),
           "doi": d.get("DOI", ""), "url": d.get("url", "")}
    return {k: v for k, v in out.items() if v or k in ("key", "title")}


def pdf_annotations(key, lib=USER_LIBRARY, seen=None):
    """The annotations on a PDF, as rows of the local API. Zotero 7 to 9 list none under an attachment (their searches
    give an annotation's PDF in its place): when a PDF shows none and Zotero says it is older than 10, the Scholium
    plugin's listing gives them in the same shape; None when it cannot, with the plugin's error in seen["plugin_error"].
    `seen` keeps Zotero's version between PDFs."""
    anns = _get(f"/items/{key}/children?itemType=annotation", lib)
    if anns:
        return anns
    seen = {} if seen is None else seen
    if "version" not in seen:
        seen["version"] = zotero_version()[0] or ""
    major = _version(seen["version"])
    if not major or major[0] >= 10:
        return anns
    group = re.match(r"/api/groups/(\d+)", lib)
    listing, seen["plugin_error"] = plugin_list(dict({"attachment_key": key}, **({"group_id": int(group.group(1))} if group else {})))
    if not listing:
        return None
    return [{"key": a.get("key"), "data": {"itemType": "annotation", "parentItem": key, "annotationType": a.get("type"),
                                           "annotationColor": a.get("color"), "annotationText": a.get("text", ""),
                                           "annotationComment": a.get("comment", ""), "annotationPageLabel": a.get("pageLabel"),
                                           "tags": [{"tag": t} for t in a.get("tags") or []], "dateModified": a.get("modified", "")}}
            for a in listing.get("annotations", [])]


def paper_status(key, lib=USER_LIBRARY):
    """What a paper already has: each PDF with its file and the annotations on it (the tool's own counted by type and
    colour, the user's counted), and the notes under the item (title, length, whether the tool wrote them)."""
    item, pdfs, notes = _paper(key, lib)
    data_dir = zotero_data_dir()
    out, seen = [], {}
    for p in pdfs:
        d = p["data"]
        path = os.path.join(data_dir, "storage", p["key"], d["filename"]) if d.get("filename") else (d.get("path") or "")
        anns = pdf_annotations(p["key"], lib, seen)
        if anns is None:     # Zotero 7 to 9 without the plugin, or with one that cannot list this PDF
            why = seen.get("plugin_error")
            out.append({"key": p["key"], "file": path, "exists": bool(path) and os.path.exists(path), "own": None, "others": None,
                        "own_by_type": {}, "own_by_color": {},
                        "annotations_error": f"Zotero {seen['version']}'s local API lists no annotations; " +
                                             ("install the Scholium plugin" if why in (None, PLUGIN_NOT_INSTALLED) else why)})
            continue
        own = [a for a in anns if _own(a)]
        out.append({"key": p["key"], "file": path, "exists": bool(path) and os.path.exists(path),
                    "own": len(own), "others": len(anns) - len(own),
                    "own_by_type": dict(collections.Counter(a["data"]["annotationType"] for a in own)),
                    "own_by_color": dict(collections.Counter(a["data"].get("annotationColor") for a in own))})
    return {"item": citation(item) if item else None,
            "pdfs": out,
            "notes": [{"key": n["key"], "title": note_title_from_html(n["data"].get("note", ""))[:100], "own": _own(n),
                       "characters": len(_plain(n["data"].get("note", ""))), "modified": n["data"].get("dateModified", "")[:10]}
                      for n in notes],
            "profile": profile_md_path()}


def status_main(argv):
    """`scholium status KEY` prints what a paper already has, before a configuration is written: its PDF attachments
    with their files, the annotations on each, and the notes under the item. `scholium status --query WORDS` lists
    the matching items. --group ID reads a group library instead of My Library."""
    ap = argparse.ArgumentParser(prog="scholium status", description=status_main.__doc__)
    ap.add_argument("key", nargs="?", help="item key or PDF attachment key")
    ap.add_argument("--query", help="title words: list the matching items")
    ap.add_argument("--group", type=int, metavar="ID", help="the group library's id (paper.json's group_id); default: My Library")
    a = ap.parse_args(argv)
    lib = library_path(a.group)
    if not a.key and not a.query:
        ap.error("give a key or --query")
    try:
        if a.query:
            rows = _get(f"/items/top?q={urllib.parse.quote(a.query)}&limit=10", lib)
            out = {"matches": [{"key": r["key"], "title": r["data"].get("title", "")[:150], "year": (r["data"].get("date") or "")[:4],
                                "type": r["data"]["itemType"]} for r in rows]}
        else:
            out = paper_status(a.key, lib)
    except RuntimeError as e:
        out = {"error": str(e)}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 1 if "error" in out else 0


def paper_samples(item, pdfs, notes, per_kind, lib=USER_LIBRARY):
    """A few of the tool's annotations on one paper and the start of its reading note, evenly spread over the paper."""
    anns, seen = [], {}
    for p in pdfs:
        anns += [a for a in pdf_annotations(p["key"], lib, seen) or [] if _own(a)]
    anns.sort(key=lambda a: a["data"].get("annotationSortIndex", ""))

    def spread(rows):     # first, last and evenly between
        if len(rows) <= per_kind or per_kind < 2:
            return rows[:per_kind]
        return [rows[round(i * (len(rows) - 1) / (per_kind - 1))] for i in range(per_kind)]
    highlights = [a for a in anns if a["data"]["annotationType"] in ("highlight", "underline") and a["data"].get("annotationComment")]
    texts = [a for a in anns if a["data"]["annotationType"] in ("text", "note")]
    note = max((n for n in notes if _own(n)), key=lambda n: n["data"].get("dateModified", ""), default=None)
    return {"item": item["key"] if item else None, "title": (item or {}).get("data", {}).get("title", "")[:120],
            "highlights": [{"page": a["data"].get("annotationPageLabel"), "color": a["data"].get("annotationColor"),
                            "text": (a["data"].get("annotationText") or "")[:160], "comment": a["data"]["annotationComment"][:240]}
                           for a in spread(highlights)],
            "margin_and_page_texts": [{"page": a["data"].get("annotationPageLabel"), "text": (a["data"].get("annotationComment") or "")[:240]}
                                      for a in spread(texts)],
            "note_start": _plain(note["data"].get("note", ""))[:700] if note else None}


def samples_main(argv):
    """`scholium samples` prints short examples of the tool's earlier annotations in this library, as a reference
    for their style: for each paper a few highlights with their comments, margin and page texts, and the start of the
    reading note. Without keys it takes the papers annotated most recently. --group ID reads a group library."""
    ap = argparse.ArgumentParser(prog="scholium samples", description=samples_main.__doc__)
    ap.add_argument("keys", nargs="*", help="item or PDF attachment keys")
    ap.add_argument("--query", help="title words of the papers to take")
    ap.add_argument("--exclude", action="append", default=[], help="an item or attachment key to leave out (the paper being annotated)")
    ap.add_argument("--papers", type=int, default=2, help="how many papers (default 2)")
    ap.add_argument("--per-kind", type=int, default=4, help="examples of each kind per paper (default 4)")
    ap.add_argument("--group", type=int, metavar="ID", help="the group library's id (paper.json's group_id); default: My Library")
    a = ap.parse_args(argv)
    lib = library_path(a.group)
    try:
        keys = list(a.keys)
        if a.query:
            keys += [r["key"] for r in _get(f"/items/top?q={urllib.parse.quote(a.query)}&limit=10", lib)]
        if not keys:     # the attachments of the most recently changed annotations of the tool, a page at a time
            for start in range(0, 2000, 100):
                rows = _get(f"/items?itemType=annotation&tag={TAG}&sort=dateModified&direction=desc&limit=100&start={start}", lib)
                keys = list(dict.fromkeys(keys + [r["data"]["parentItem"] for r in rows if r["data"].get("parentItem")]))
                if len(rows) < 100 or len(set(keys) - set(a.exclude)) > a.papers:
                    break
        out, seen = [], set(a.exclude)
        for key in keys:
            if len(out) >= a.papers:
                break
            item, pdfs, notes = _paper(key, lib)
            ident = {item["key"] if item else None} | {p["key"] for p in pdfs}
            if ident & seen:
                continue
            seen |= ident
            sample = paper_samples(item, pdfs, notes, a.per_kind, lib)
            if sample["highlights"] or sample["margin_and_page_texts"] or sample["note_start"]:
                out.append(sample)
        result = {"papers": out}
    except RuntimeError as e:
        result = {"error": str(e)}
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 1 if "error" in result else 0


ADVISORY_STYLE = {"core_count"}   # style warnings that inform without blocking --apply
PART_KEYS = ("highlights", "summaries", "regions")   # what a file of `parts` holds
CONFIG_KEYS = set(DEFAULTS) | {"pdf", "item_key", "attachment_key", "out_dir", *PART_KEYS, "data_dir", "snap", "tags",
                               "group_id", "library_id", "parts", "preview_of"}
HIGHLIGHT_KEYS = {"id", "ids", "page", "text", "occurrence", "core", "level", "color", "comment", "type", "tags"}
SUMMARY_KEYS = {"id", "page", "anchor", "text", "place", "side", "kind", "color", "font_size", "rect", "occurrence", "tags"}
REGION_KEYS = {"figure", "table", "page", "rect", "comment", "color", "tags"}


def paper_library(cfg):
    """For a configuration that names no library, the library of the plugin's paper.json in its output directory when
    that is for the same attachment (group_id, library_id); none otherwise."""
    if cfg.get("group_id") or cfg.get("library_id"):
        return {}
    try:
        paper = json.loads(read_text(os.path.join(cfg["out_dir"], "paper.json")))
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    if not isinstance(paper, dict) or not cfg.get("attachment_key") or paper.get("attachment_key") != cfg["attachment_key"]:
        return {}
    return {k: v for k, v in paper.items() if k in ("group_id", "library_id") and isinstance(v, int) and not isinstance(v, bool) and v >= 1}


def _empty(v):
    """An empty list or mapping, a zero, null or empty text; true and false are values."""
    return not isinstance(v, bool) and (v is None or v == 0 or v in ([], {}, ""))


def brief_report(report):
    """The report as printed without --verbose: without empty lists and zero counts, the generated JavaScript's path (the
    fallback names it), the PDF's hashes while it is unchanged, the numbers of the annotations read from Zotero, and after
    a write that succeeded the channel's reason, the verification and the result's empty fields and keys file."""
    applied = report.get("applied") is True
    out = {}
    for k, v in report.items():
        if k == "js" or (k == "pdf_sha256" and v.get("unchanged")) or (k == "existing_annotations" and isinstance(v, dict)):
            continue
        if applied and k in ("backend_reason", "verification"):
            continue
        if applied and k == "result" and isinstance(v, dict):
            v = {rk: rv for rk, rv in v.items() if rk not in ("ok", "backend", "keys") and not _empty(rv) and rv is not False}
        if k == "cleanup_removes" and v is None:   # the tool's earlier annotations could not be read
            out[k] = v
        elif not _empty(v):
            out[k] = v
    return out


def _expected(old, fields, channel):
    """The listing's entry of an annotation once a change in place has been made: the plugin and the JavaScript file store a
    sticky note's position as its icon."""
    e = dict(old)
    for f in ("comment", "text", "pageLabel", "sortIndex"):
        if f in fields:
            e[f] = fields[f]
    if "color" in fields:
        e["color"] = fields["color"].lower()
    if "position" in fields:
        e["position"] = _stored_position({"type": old.get("type"), "position": fields["position"]}) if channel != "api" else fields["position"]
    return e


def _matches_update(a, fields, channel):
    """Whether the read-back has every change requested, including the tag delta and the stored position."""
    tags = set(a.get("tags") or [])
    if not tags & OWN_TAGS:
        return False
    expected = _expected(a, fields, channel)
    for field, value in fields.items():
        if field == "sortIndex" and field not in a:   # an earlier plugin's listing does not give it
            continue
        if field == "tags":
            if not tags.issuperset(value.get("add", [])) or tags.intersection(value.get("remove", [])):
                return False
        elif field == "position":
            if not _same_position(expected[field], parse_position(a.get(field))):
                return False
        elif field == "color":
            if (a.get(field) or "").lower() != expected[field]:
                return False
        elif (a.get(field) or "") != value:
            return False
    return True


def _label_of(key, fields, last):
    """The page label a record keeps of an annotation a write changed or kept: the one it set, else the one the tool wrote
    earlier (the listing's when there is no record of it), so that a label the user set stays theirs."""
    return None if "pageLabel" in fields else _tool_label(key, last)


def _tools_own(prints, key, plan, last):
    """A record's entry of an annotation in which changes of the user's stay (plan["theirs"]): in those fields what the tool
    wrote, so that the next rewrite tells them as theirs too."""
    base = _written_entry(last, key) or {}
    return dict(prints, **{w: base[w] for w in ((plan or {}).get("theirs") or {}).get(key, []) if w in base})


def _plan_prints(written, last, plan, listing, channel):
    """The fields a record holds until the read-back gives them (written_fields): the earlier record's, those of the
    annotations kept as the plan saw them, and those of the changed ones as the changes leave them."""
    old = {o["key"]: o for o in (listing or {}).get("annotations", [])}
    prints = dict(_written(last))
    for k in (plan or {}).get("remove", []):
        prints.pop(k, None)
    for k in written["keptKeys"]:
        if k in old:
            prints[k] = _tools_own(_with_tags(written_fields(old[k], _tool_label(k, last)), _tool_tags(k, last)), k, plan, last)
    for u in (plan or {}).get("update", []):
        if u["key"] in old and u["key"] in written["updatedKeys"]:
            prints[u["key"]] = _tools_own(_with_tags(written_fields(_expected(old[u["key"]], u["fields"], channel), _label_of(u["key"], u["fields"], last)),
                                                     _tags_after(_tool_tags(u["key"], last), u["fields"])), u["key"], plan, last)
    written["written"] = prints
    written["notes"] = dict((last or {}).get("notes") or {})


def _created_fields(intent, res, sent):
    """Associate confirmed keys with submitted entries, independent of the listing's order."""
    keys, new = res.get("createdKeys") or [], intent["create"]
    if "indices" in sent:
        return {k: new[i] for k, i in sent["indices"].items() if 0 <= i < len(new)}
    # The plugin saves new entries in request order, then copies group annotations it could not edit in place.
    updated = set(res.get("updatedKeys") or [])
    entries = new + [f for k, f in intent["update"].items() if k not in updated]
    return dict(zip(keys, entries)) if len(keys) == len(entries) else {}


def _record_prints(written, lst, last, note_html, submitted, plan=None, listing=None, channel="api"):
    """The fields of what a write left (written_fields), into its record, from the read-back: each of the tool's
    annotations it created as submitted, never a later edit; each it was to change, once the read-back has the change (these are its updatedKeys,
    whatever the write's answer said), or as it was when the change did not land; each it kept, as the plan saw it (a
    change the user made meanwhile then shows as theirs); and what an earlier record kept of those it did not touch (an
    add-only write), whatever the user changed in them since. Of one it changed or kept, the page label the tool wrote
    stays (_label_of). Its reading note's HTML and text."""
    old = {o["key"]: o for o in (listing or {}).get("annotations", [])}
    fields = {u["key"]: u["fields"] for u in (plan or {}).get("update", []) if u["key"] in old}
    expect = {k: _expected(old[k], f, channel) for k, f in fields.items()}
    created, kept = set(written["createdKeys"]), set(written["keptKeys"])
    before = _written(last)
    # An annotation may already have been deleted or lost its tool tag. Keep its planned fingerprint
    # so the next cleanup can leave it out, just as if it had disappeared after the read-back.
    prints, done = {k: v for k, v in written["written"].items() if k in created or k in kept or k in fields}, []
    for a in lst.get("annotations", []):
        if not set(a.get("tags") or []) & OWN_TAGS:
            continue
        k = a["key"]
        if k in created:
            prints[k] = _as_written(submitted.get(k, {}), a)
        elif k in expect:
            if _matches_update(a, fields[k], channel):
                # Record the stored coordinate rounding, but keep concurrent changes to unrelated fields the user's.
                if "position" in fields[k]:
                    expect[k]["position"] = a["position"]
                prints[k] = _tools_own(_with_tags(written_fields(expect[k], _label_of(k, fields[k], last)), _tags_after(_tool_tags(k, last), fields[k])), k, plan, last)
                done.append(k)
            elif k in before:
                prints[k] = before[k]
            else:
                prints[k] = _tools_own(_with_tags(written_fields(old[k], _tool_label(k, last)), _tool_tags(k, last)), k, plan, last)
        elif k in kept and k in old:
            prints[k] = _tools_own(_with_tags(written_fields(old[k], _tool_label(k, last)), _tool_tags(k, last)), k, plan, last)
        elif k in before:
            prints[k] = before[k]
    written["written"] = prints
    if plan is not None and "updatedKeys" in written:
        written["updatedKeys"] = done
    stored = {n["key"]: n.get("html") for n in lst.get("notes", [])}
    notes = {k: v for k, v in ((last or {}).get("notes") or {}).items() if k in stored}
    for k in written.get("noteKeys") or []:   # as read back: a listing without the notes' text keeps their text's alone
        if note_html is not None and isinstance(stored.get(k), str):
            same = _matches_note(stored[k], _submitted_html(note_html))
            notes[k] = note_prints(stored[k] if same else note_html)
        elif note_html is not None:
            notes[k] = {"text": _fingerprint(note_body(note_html))}
    written["notes"] = notes


def _entry_marks(written, out, plan):
    """The configuration entry of each kept or changed annotation. New ones already have it from the submitted entry."""
    prints = written["written"]
    which = {x["key"]: out[x["index"]] for x in (plan["keep"] + plan["update"] if plan else []) if x["index"] is not None}
    for k, a in which.items():
        if a.get("entry") and isinstance(prints.get(k), dict):
            prints[k] = dict(prints[k], entry=a["entry"])


def _not_updated(plan, out, res, listed, channel="api"):
    """The keys acknowledged by the write whose requested changes do not appear on read-back."""
    if not plan or not res.get("updatedKeys"):
        return []
    done = set(res["updatedKeys"])
    wrong = []
    for u in plan["update"]:
        a = listed.get(u["key"])
        if u["key"] not in done or a is None:
            continue
        if not _matches_update(a, u["fields"], channel):
            wrong.append(u["key"])
    return wrong


PAPER_KEYS = ("pdf", "item_key", "attachment_key", "out_dir")


def of_paper(raw, config_path):
    """The configuration with the paper's keys it leaves out, from the paper.json beside it."""
    if not isinstance(raw, dict) or all(raw.get(k) is not None for k in PAPER_KEYS):
        return raw
    try:
        paper = json.loads(read_text(os.path.join(os.path.dirname(os.path.abspath(config_path)), "paper.json")))
    except (OSError, ValueError):
        return raw
    if not isinstance(paper, dict) or any(raw.get(k) not in (None, paper.get(k)) for k in (*PAPER_KEYS, "library_id", "group_id")):   # another paper's
        return raw
    return dict({k: paper[k] for k in PAPER_KEYS if paper.get(k) is not None}, **{k: v for k, v in raw.items() if v is not None or k not in PAPER_KEYS})


def with_parts(raw, config_path):
    """The configuration with what its `parts` hold added to its own lists, in their order: files beside it, each an object
    of highlights, summaries and regions; and what is wrong with them."""
    names = raw.get("parts") if isinstance(raw, dict) else None
    if names is None:
        return raw, []
    if not isinstance(names, list) or not all(isinstance(n, str) and n and not re.search(r"[\\/:]", n) for n in names):
        return raw, ["parts must be a list of names of files beside the configuration"]
    raw, problems = dict(raw), []
    for name in names:
        try:
            part = agents_json(os.path.join(os.path.dirname(os.path.abspath(config_path)), name))
        except (OSError, ValueError) as e:
            problems.append(f"parts: {name}: {e}")
            continue
        wrong = [k for k in part if k not in PART_KEYS or not isinstance(part[k], list)] if isinstance(part, dict) else ["it"]
        if wrong:
            problems.append(f"parts: {name}: only lists of {', '.join(PART_KEYS)} belong in a part, not {', '.join(map(str, wrong))}")
            continue
        for k in part:
            raw[k] = list(raw.get(k) or []) + part[k]
    return raw, problems


def unnamed_parts(raw, config_path):
    """The files beside a configuration that are its parts by their name (config-1.json of config.json) and that it does not
    name: a set written without them would lose their entries, those already shown included."""
    folder, name = os.path.split(os.path.abspath(config_path))
    stem = re.escape(os.path.splitext(name)[0])
    named = set(raw.get("parts") or []) if isinstance(raw, dict) else set()
    try:
        return sorted(n for n in os.listdir(folder) if re.fullmatch(stem + r"-\d+\.json", n) and n not in named)
    except OSError:
        return []


def config_problems(raw):
    """Mistakes a run would otherwise pass over in silence or end on with a traceback: unknown keys (a misspelt
    "cleanup" keeps its default), an unknown level, a colour that is not #rrggbb, a switch that is not true or false, a
    font size that is not a number, a highlight without a sentence id or a page with text, ids out of order, a highlight
    type other than highlight or underline, and missing required keys. null for an optional key stands for its default."""
    if not isinstance(raw, dict):
        return ["the configuration must be a JSON object"]
    problems = []

    def unknown(keys, allowed, where):
        for k in keys:
            if k not in allowed:
                near = difflib.get_close_matches(k, sorted(allowed), n=1)
                problems.append(f"unknown key {k!r}{where}" + (f" (did you mean {near[0]!r}?)" if near else ""))
    if "author" in raw:
        problems.append("the 'author' key is not supported: remove it")
    unknown([k for k in raw if k != "author"], CONFIG_KEYS, "")
    for k in PAPER_KEYS:
        if not raw.get(k):
            problems.append(f"missing required key: {k}")
    for k in ("font_size", "band_min_font_size"):
        v = raw.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 4 <= v <= 36):
            problems.append(f"{k} must be a number between 4 and 36")
    for k in ("cleanup", "cleanup_external", "note_replace", "snap", "comments"):
        if raw.get(k) is not None and not isinstance(raw[k], bool):
            problems.append(f"{k} must be true or false")

    def whole(v, low=1):
        return isinstance(v, int) and not isinstance(v, bool) and v >= low

    if raw.get("preview_of") is not None and not isinstance(raw["preview_of"], str):
        problems.append("preview_of must be the path of a configuration")
    for k in ("group_id", "library_id"):
        if raw.get(k) is not None and not whole(raw[k]):
            problems.append(f"{k} must be a number from 1 (as paper.json gives it)")

    def colour(v):
        return is_color(v)

    def colour_problem(at, v):
        near = difflib.get_close_matches(str(v).strip().lower(), list(ZOTERO_COLORS), 1)
        return (f"{at} must be #rrggbb or one of {', '.join(ZOTERO_COLORS)}" + (f" (did you mean {near[0]}?)" if near else ""))

    def tags_problems(at, v):
        tags = clean_tags(v)
        if tags is None:
            return [f"{at}: tags must be a list of non-empty texts"]
        return [f"{at}: tags must not include {t} (the tool writes it)" for t in tags if t in OWN_TAGS]

    if "tags" in raw and raw["tags"] is not None:
        problems.extend(tags_problems("tags", raw["tags"]))

    levels = raw.get("levels") or {}
    if not isinstance(levels, dict):
        problems.append("levels must map names to #rrggbb colours")
        levels = {}
    for name, v in levels.items():
        if not colour(v):
            problems.append(colour_problem(f"levels: {name!r}", v))
    for k in ("core_color", "other_color", "text_color"):
        if raw.get(k) is not None and not colour(raw[k]):
            problems.append(colour_problem(k, raw[k]))
    for i, h in enumerate(raw.get("highlights") or []):
        if not isinstance(h, dict):
            problems.append(f"highlights[{i}] must be an object")
            continue
        at = f"highlights[{i}]"
        unknown(h, HIGHLIGHT_KEYS, f" in {at}")
        if "id" in h and not whole(h["id"]):
            problems.append(f"{at}: id must be a sentence number")
        elif "ids" in h and not (isinstance(h["ids"], list) and len(h["ids"]) == 2 and all(whole(v) for v in h["ids"])
                                 and h["ids"][0] <= h["ids"][1]):
            problems.append(f"{at}: ids must be [first, last], two sentence numbers in order")
        elif "id" not in h and "ids" not in h:
            if not whole(h.get("page")):
                problems.append(f"{at}: give id, ids, or a 1-based page with text")
            if not (isinstance(h.get("text"), str) and h["text"].strip()):
                problems.append(f"{at}: give id, ids, or text with its page")
        if "occurrence" in h and h["occurrence"] is not None and not whole(h["occurrence"]):
            problems.append(f"{at}: occurrence must be a number from 1")
        if "comment" in h and not isinstance(h["comment"], str):
            problems.append(f"{at}: comment must be text")
        if h.get("core") is not None and not isinstance(h["core"], bool):
            problems.append(f"{at}: core must be true or false")
        if "color" in h and not colour(h["color"]):
            problems.append(colour_problem(f"{at}: color", h["color"]))
        if "level" in h and h["level"] not in levels:
            problems.append(f"{at}: unknown level {h['level']!r} (levels: {', '.join(levels) or 'none defined'})")
        if h.get("type", "highlight") not in ("highlight", "underline"):
            problems.append(f"{at}: type must be highlight or underline")
        if "tags" in h:
            problems.extend(tags_problems(at, h["tags"]))
    for i, s in enumerate(raw.get("summaries") or []):
        if isinstance(s, dict):
            unknown(s, SUMMARY_KEYS, f" in summaries[{i}]")
            if "color" in s and not colour(s["color"]):
                problems.append(colour_problem(f"summaries[{i}]: color", s["color"]))
            if "tags" in s:
                problems.extend(tags_problems(f"summaries[{i}]", s["tags"]))
    for i, r in enumerate(raw.get("regions") or []):
        at = f"regions[{i}]"
        if not isinstance(r, dict):
            problems.append(f"{at} must be an object")
            continue
        unknown(r, REGION_KEYS, f" in {at}")
        ways = [k for k in ("figure", "table", "rect") if k in r]
        if len(ways) != 1:
            problems.append(f"{at}: give one of figure, table, or page with rect")
        elif "rect" in r:
            if not whole(r.get("page")):
                problems.append(f"{at}: rect needs its 1-based page")
            rect = r["rect"]
            if not (isinstance(rect, list) and len(rect) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in rect)
                    and rect[0] < rect[2] and rect[1] < rect[3]):
                problems.append(f"{at}: rect must be [x0, y0, x1, y1] in points from the page's top-left corner, x0 < x1 and y0 < y1")
        else:
            k = ways[0]
            label = figure_label(r[k]) if isinstance(r[k], str) else None
            if label is None or label[0] != k:
                problems.append(f"{at}: {k} must be a {k}'s label, such as {'Figure 3' if k == 'figure' else 'Table 2'}")
            if r.get("page") is not None and not whole(r["page"]):
                problems.append(f"{at}: page must be a number from 1")
        if "comment" in r and not isinstance(r["comment"], str):
            problems.append(f"{at}: comment must be text")
        if "color" in r and not colour(r["color"]):
            problems.append(colour_problem(f"{at}: color", r["color"]))
        if "tags" in r:
            problems.extend(tags_problems(at, r["tags"]))
    note = raw.get("note_html")
    if note is not None and not (isinstance(note, str) and "<" not in note and os.path.isfile(note)):
        problems.append("note_html must be the path of an existing HTML file, not the HTML itself")
    return problems


class ApplyLock:
    """One --apply at a time per output folder: runs of a paper at once (the plugin's chat and annotation) read the
    attachment, write it and record what they wrote in turn, so that neither record loses the other's. The write that
    holds the lock touches it every BEAT seconds; a lock untouched for STALE seconds was left by a write that died (■, a
    timeout) and is taken over, by one waiter at a time (the takeover marker beside it)."""
    WAIT = 120.0
    STALE = 15.0
    OLD_STALE = 600.0   # a lock an earlier version wrote (its process id alone), which it does not touch while it writes
    BEAT = 5.0

    def __init__(self):
        self.path = None
        self.token = None
        self.beating = self.beater = None
        self.wrote = False

    def take(self, out_dir, wait=None):
        path = os.path.join(out_dir, ".apply.lock")
        os.makedirs(out_dir, exist_ok=True)
        end = time.monotonic() + (self.WAIT if wait is None else wait)
        denied = None
        while True:
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                token = f"{os.getpid()} {os.urandom(8).hex()}"
                os.write(fd, token.encode())
                os.close(fd)
                self.path, self.token = path, token
                self.beat()
                return True
            except FileExistsError:
                self.take_over(path)
                denied = None
            except PermissionError as e:   # a lock being deleted, for a moment on Windows; a folder that refuses it for good
                denied = denied or time.monotonic()
                if time.monotonic() - denied > 2:
                    sys.exit(f"cannot write the lock {path}: {e}")
            if time.monotonic() >= end:
                sys.exit(f"another write to this paper is still going on ({path}); run --apply again in a moment")
            time.sleep(0.2)

    def stale(self, path, limit=None):
        """Whether the file was not touched for STALE seconds, or OLD_STALE for a lock an earlier version wrote."""
        try:
            age = time.time() - os.path.getmtime(path)
            if limit is None:
                with open(path, encoding="utf8") as f:
                    limit = self.OLD_STALE if re.fullmatch(r"\d+", f.read().strip()) else self.STALE
        except OSError:
            return False
        return age > limit

    def take_over(self, path):
        """Removes a lock nobody touches any more; only the waiter that makes the takeover marker does, and only once it
        has looked again, so that a lock another waiter took over a moment ago stays."""
        if not self.stale(path):
            return
        marker = path + ".takeover"
        try:
            fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if self.stale(marker, self.STALE):   # a waiter that died while taking over
                try:
                    os.remove(marker)
                except OSError:
                    pass
            return
        except OSError:
            return
        os.close(fd)
        try:
            if self.stale(path):
                os.remove(path)
        except OSError:
            pass
        finally:
            try:
                os.remove(marker)
            except OSError:
                pass

    def holds(self):
        """Whether the lock is still this write's: one that stalled past STALE may have had it taken over."""
        try:
            with open(self.path, encoding="utf8") as f:
                return f.read() == self.token
        except (OSError, TypeError):
            return False

    def check(self, wrote=False):
        """Stop without touching the next holder's files, even inside a batch retry."""
        if wrote:
            self.wrote = True
        if not self.holds():
            print(json.dumps({"applied": "partial" if self.wrote else False,
                              "apply_error": "lost the write lock; inspect --list before retrying"}))
            sys.exit(2)

    def record(self, path, data):
        _replace_file(path, lambda f: json.dump(data, f, indent=1), check=self.check)

    def beat(self):
        """Touches the lock every BEAT seconds while this write holds it."""
        import threading
        stop = self.beating = threading.Event()
        path = self.path

        def touch():
            while not stop.wait(self.BEAT):
                if not self.holds():
                    return
                try:
                    os.utime(path)
                except OSError:
                    pass
        self.beater = threading.Thread(target=touch, daemon=True)
        self.beater.start()

    def release(self):
        if self.beating:   # its last touch done first: Windows refuses to remove a file open for it
            self.beating.set()
            self.beating = None
            self.beater.join(2)
            self.beater = None
        if self.path:
            if self.holds():   # never the lock of the write that took it over
                for _ in range(20):   # a waiter reading the lock holds it open for a moment (Windows refuses the removal)
                    try:
                        os.remove(self.path)
                        break
                    except PermissionError:
                        time.sleep(0.05)
                    except OSError:
                        break
            self.path = self.token = None


def main(argv=None):
    lock = ApplyLock()
    try:
        return _main(argv, lock)
    finally:
        lock.release()


def _main(argv, lock):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "profile":
        return profile_main(argv[1:])
    if argv and argv[0] == "extract":
        return extract_main(argv[1:])
    if argv and argv[0] == "status":
        sys.exit(status_main(argv[1:]))
    if argv and argv[0] == "samples":
        sys.exit(samples_main(argv[1:]))
    if argv and argv[0] == "figures":
        sys.exit(figures_main(argv[1:]))
    ap = argparse.ArgumentParser(prog="scholium", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="path of the JSON configuration file (see references/configuration.md in the skill)")
    ap.add_argument("--apply", action="store_true", help="write the annotations into Zotero using the backend selected by --backend")
    ap.add_argument("--list", action="store_true", help="list the attachment's current annotations and notes without writing")
    ap.add_argument("--full", action="store_true", help="with --list: print every annotation with text, comment and position")
    ap.add_argument("--backend", default="auto", choices=["auto", "api", "plugin", "js"], type=backend_choice)
    ap.add_argument("--allow-missed", action="store_true", help="apply even if some phrases could not be located in the PDF")
    ap.add_argument("--allow-warnings", action="store_true", help="apply even if style or layout warnings are reported")
    ap.add_argument("--accept", default="", metavar="KIND[,KIND]",
                    help="apply despite style warnings of these kinds (e.g. user_overlap) and, with \"layout\", despite layout warnings")
    ap.add_argument("--restore", default="", metavar="KEY[,KEY]",
                    help="give up what the user changed in these annotations or notes (users_kept) for the configuration's version, when "
                         "they ask for it; reported as user_edit first")
    ap.add_argument("--ignore-existing", action="store_true",
                    help="do not read the attachment's existing annotations before laying out margin notes (they may then be "
                         "overlapped); --apply refuses it when cleaning up annotations or replacing a note")
    ap.add_argument("--verbose", action="store_true",
                    help="print the full report: also empty fields, the PDF's hashes, the generated file and the write's details")
    ap.add_argument("--version", action="version", version=f"scholium {__version__}")
    args = ap.parse_args(argv)
    try:
        raw = agents_json(args.config)
    except (OSError, ValueError) as e:
        sys.exit(f"config error: {e}")
    raw, problems = with_parts(of_paper(raw, args.config), args.config)
    problems += config_problems(raw)
    if args.apply and isinstance(raw, dict) and not raw.get("preview_of"):
        problems += [f"{n} is beside the configuration but not in its parts: name it there, or delete the file when its entries are not wanted"
                     for n in unnamed_parts(raw, args.config)]
    if problems:
        sys.exit("config error: " + "; ".join(problems))
    # a preview is the first part of another configuration's set: what it writes is recorded as that one's
    config_path = os.path.abspath(raw.get("preview_of") or args.config)
    cfg = dict(DEFAULTS); cfg.update({k: v for k, v in raw.items() if v is not None})   # null keeps the default
    normalize_config(cfg)
    cfg.update(paper_library(cfg))
    shown = bool(own_record(_last_write(cfg), config_path).get("preview"))   # its first parts are in Zotero already
    if args.apply and not any(cfg.get(k) for k in (*PART_KEYS, "note_html", *(() if shown else ("cleanup", "cleanup_external")))):
        # the plugin's paper.json given in place of the agent's own: a write of nothing would read as a success
        sys.exit(f"config error: {os.path.basename(args.config)} holds nothing to write (no {', '.join(PART_KEYS)} and no note_html): "
                 "write a configuration of your own with them and give that one to --apply")
    if pymupdf is None and not args.list:
        sys.exit(PYMUPDF_MISSING)

    if args.list:
        name, handle, why = pick_backend(args.backend if args.backend != "js" else "auto", cfg)
        try:
            if name == "api":
                res, err = api_list(cfg, handle), None
            elif name == "plugin":
                res, err = plugin_list(cfg)
            else:
                res, err = None, why
        except Exception as e:
            res, err = None, str(e)
        if res:   # with the tool's annotations the user changed, which a request may name by a tag of theirs
            last = settled(_last_write(cfg), res)
            if args.full:
                changed = changed_by_user(res, last)
                if changed:
                    res = dict(res, changed_by_user=changed)
            else:
                res = compact_listing(res, last)
        print(json.dumps(res if res else {"error": err}, ensure_ascii=False, indent=1))
        sys.exit(0 if res else 1)

    if args.apply:   # from the read of what is on the attachment to the record of what the write left
        lock.take(cfg["out_dir"])

    def connection(name, handle):
        return name, getattr(handle, "server_id", None) if name == "api" else handle

    # a preview, and the write of the whole set after previews: of the tool's annotations only those the previews wrote are
    # kept, changed or deleted (shown_scope). A preview that got the lock after the whole set was written comes too late
    last = _last_write(cfg)
    before = own_record(last, config_path)
    accepted = {k.strip() for k in args.accept.split(",") if k.strip()}
    preview = bool(cfg.get("preview_of"))
    going = bool(before.get("preview"))
    too_late = lambda: preview and not before.get("preview") and bool(recorded_keys(before) or before.get("replacedKeys") or before.get("noteKeys"))
    if too_late() and not before.get("intent"):
        print(json.dumps({"applied": False, "apply_error": "the whole set was written meanwhile", "superseded": True}))
        sys.exit(1)
    scoped, scope, left_out = preview or (going and not cfg.get("cleanup")), None, []
    again, left_in = None, []   # a configuration edited and run again without cleanup (written_again); of what it wrote, what it no longer holds
    if scoped:
        cfg["cleanup"] = True
    replacing = cfg.get("cleanup") or (cfg.get("note_replace") and cfg.get("note_html"))
    obstacles, existing_info, listing, unread, own = {}, "not consulted (--ignore-existing)", None, None, None
    if not args.ignore_existing:
        name, handle, why = pick_backend(args.backend if args.backend != "js" else "auto", cfg)
        source = connection(name, handle)
        try:
            if name == "api":
                listing = api_list(cfg, handle)
            elif name == "plugin":
                listing, err = plugin_list(cfg)
                why = err or why
        except Exception as e:
            listing, why = None, str(e)
        own = own_keys(listing) if listing else None
        if listing:
            stopped = "intent" in last
            last = cfg["_record"] = settled(last, listing)
            if stopped and args.apply:   # what is there now is what the write left, whatever becomes of this run
                lock.record(os.path.join(cfg["out_dir"], "applied_keys.json"), last)
            before = own_record(last, config_path)
            if too_late():   # the write of the whole set was stopped, after Zotero had taken it
                print(json.dumps({"applied": False, "apply_error": "the whole set was written meanwhile", "superseded": True}))
                sys.exit(1)
        if listing and scoped:
            scope = shown_scope(listing, before)
            listing = as_theirs(listing, scope["others"])
        elif listing and cfg.get("cleanup") and "user_deleted" not in accepted:
            scope = rewrite_scope(listing, before)
        elif listing and not cfg.get("cleanup") and "duplicate_existing" not in accepted:
            again = written_again(cfg, listing, last, before)
            left_in = sorted(own & recorded_keys(before))   # still its own, whatever it holds now
            if again:
                scope = dict(again, gone={}) if "user_deleted" in accepted else again
                cfg["_others"] = [a for a in listing["annotations"] if a["key"] in scope["others"]]
                listing = as_theirs(listing, scope["others"])
                cfg.update(cleanup=True, cleanup_external=False)
        if listing:
            obstacles = existing_obstacles(as_theirs(listing, own - again["mine"]) if again else listing, keep_own=not cfg.get("cleanup", False))
            existing_info = {"annotations_in_zotero": len(listing["annotations"]),
                             "avoided_rects": sum(len(v) for v in obstacles.values())}
        else:
            existing_info = f"unavailable ({why}); existing annotations were not taken into account"
            if name in ("api", "plugin") or replacing:
                unread = why or "no listing available"
    pdf_before = _sha256(cfg["pdf"])
    out, missed = build(cfg, obstacles)
    if scope:
        out, left_out = leave_out(out, scope, listing, preview, USER_DELETED if scoped else USER_DELETED_SINCE)
    if args.apply:
        lock.check()
    json.dump([{k: v for k, v in a.items() if k not in ("entry", "placed")} for a in out],
              open(os.path.join(cfg["out_dir"], "annotations.json"), "w", encoding="utf8"), ensure_ascii=False, indent=1)
    by_type = collections.Counter(a["type"] for a in out)
    note_html = reading_note(cfg) if cfg.get("note_html") else None
    restore = {k.strip() for k in args.restore.split(",") if k.strip()}
    stays = note_stays(note_html, listing, last) if note_html else None
    if stays and stays["key"] not in restore and changed_note(stays, last):   # neither over the user's changes nor beside them
        note_html = cfg["note_html"] = None
        cfg["note_replace"] = False
    else:
        stays = None
    own_now = [a for a in (listing or {}).get("annotations", []) if set(a.get("tags") or []) & OWN_TAGS]
    # a cleanup, or a reading note replaced, rewrites in place what it holds again (rewrite_plan)
    rewritable = bool(listing) and (listing.get("backend") != "plugin" or listing.get("canUpdate") or args.backend == "js")
    plan = rewrite_plan(out, cfg, listing, last, note_html, restore, bool(again), others_wrote(last, config_path)) if rewritable and (cfg.get("cleanup") or cfg.get("note_replace")) else None
    if plan:
        over_moved(out, plan, listing)
        left_in = plan["left_in"] if again else left_in
    others = (sorted(scope["others"]) if scope else []) + (plan["left_in"] if plan else [])
    counts = rewrite_counts(plan) if plan else None
    if plan:   # named, since a write refuses a plan that passes over one of the tool's
        plan["keep"] += [{"key": k, "index": None} for k in others]
    js_path = None
    if (listing or not replacing) and not (scoped and plan is None):   # a manual fallback must not remove items that were never checked
        js_path = os.path.join(cfg["out_dir"], "create_annotations.js")
        open(js_path, "w", encoding="utf8").write(render_js(cfg, out, plan))
    report = {"highlights": by_type.get("highlight", 0), "underlines": by_type.get("underline", 0),
              "margin_texts": by_type.get("text", 0), "sticky_notes": by_type.get("note", 0), "regions": by_type.get("image", 0),
              "colors": dict(collections.Counter(a["color"] for a in out if a["type"] in ("highlight", "underline"))),
              "cleanup_removes": ((len(plan["remove"]) if plan else len(own_now)) if listing else None) if cfg.get("cleanup") else 0,
              "missed": missed, "translation_warnings": check_translations(out),
              "style_warnings": check_style(out, cfg, listing, note_html, plan) + check_cleanup(out, cfg, listing, config_path),
              "snapped": [{"page": page_number(a), "text": a["text"][:60], "similarity": a["snapped"]} for a in out if a.get("snapped")],
              "ambiguous_matches": [{"page": page_number(a), "text": (a.get("text") or a.get("comment", ""))[:60], "occurrences": a["occurrences"], "used": 1} for a in out if a.get("occurrences")],
              "layout_warnings": [{"page": page_number(a), "text": a["comment"][:60], "reason": a["layout_warning"]} for a in out if a.get("layout_warning")],
              "fitted": [{"page": page_number(a), "text": a["comment"][:60], "font_size": f"{a['fitted']['from']:g} -> {a['fitted']['to']:g}"}
                         for a in out if a.get("fitted")],
              "as_notes": [{"page": page_number(a), "text": a["comment"][:60]} for a in out if a.get("as_note")],
              "existing_annotations": existing_info, "js": js_path}
    if plan and cfg.get("cleanup"):
        report["rewrite"] = counts
    report["changes"] = named_changes(plan or {"create": list(range(len(out))), "update": [], "remove": []}, out, listing)
    if again:
        report["in_place"] = ("cleanup is not set: what this configuration wrote before is changed in place, new entries are added, nothing is deleted"
                              + (f"; {len(left_in)} it no longer holds stay{'s' if len(left_in) == 1 else ''} ({', '.join(left_in[:8])}{', …' if len(left_in) > 8 else ''}): "
                                 "set cleanup: true to delete" if left_in else ""))
    if left_out:
        report["left_out"] = left_out
    kept = users_kept(plan, listing, last) + ([{"page": None, "text": "reading note", "keys": [stays["key"]],
                                                "reason": "the user changed the reading note in Zotero, and note_html is as it was: " + USERS_STAYS}]
                                              if stays else [])
    if kept:
        report["users_kept"] = kept
    previews = [os.path.join(cfg["out_dir"], f"preview_p{p}.png") for p in cfg["preview_pages"]]
    previews = [path for path in previews if os.path.exists(path)]   # pages outside the document are not rendered
    if previews:
        report["previews"] = previews

    if args.apply:
        blocking = [w for w in report["style_warnings"] if w["kind"] not in accepted | ADVISORY_STYLE]
        blockers = []
        if missed and not args.allow_missed:
            blockers.append("some entries could not be located (missed); correct them or leave them out, then apply again")
        if blocking and not args.allow_warnings:
            blockers.append("style warnings are reported (" + ", ".join(sorted({w["kind"] for w in blocking})) +
                            "); correct them, or accept a deliberate exception with --accept KIND")
        for kind, keys in _unconfirmed(report["style_warnings"], accepted, args.allow_warnings).items():
            blockers.append(refusal(kind, keys))
        if report["layout_warnings"] and not args.allow_warnings and "layout" not in accepted:
            blockers.append("layout warnings are reported; move, shorten or drop those notes, or pass --accept layout")
        if args.ignore_existing and replacing:
            option = "cleanup" if cfg.get("cleanup") else "note_replace"
            blockers.append(f"--ignore-existing cannot be combined with {option}: true; run without --ignore-existing")
        if scoped and listing and plan is None:
            blockers.append("the annotations shown before cannot be changed in place here")
        if unread == PLUGIN_MY_LIBRARY_ONLY:   # the plugin cannot write to this library either
            blockers.append(unread)
        elif unread:
            if name == "js":
                report.update(backend=name, backend_reason=why)
            blockers.append(f"the annotations already on the attachment could not be read ({unread}); run again when Zotero "
                            "answers" + ("" if replacing else ", or pass --ignore-existing"))
        if blockers:
            report["applied"] = False
            report["apply_error"] = "; ".join(blockers)
        else:
            name, handle, why = pick_backend(args.backend, cfg)
            report["backend"] = name; report["backend_reason"] = why
            res, err = None, why
            keys_path = os.path.join(cfg["out_dir"], "applied_keys.json")
            others_kept = other_records(last, config_path, own)
            # the record as it is, this configuration's part of it first: what a write that fails half-way adds to
            base = dict(before or {k: last[k] for k in ("printVersion", "written", "notes") if k in last}, config=config_path,
                        **({"preview": True} if preview else {}))
            base.pop("others", None)
            if others_kept:
                base["others"] = others_kept
            begun = False
            sent = {}
            try:
                lock.check()
                if name in ("api", "plugin") and not args.ignore_existing and source != connection(name, handle):
                    raise RuntimeError("the Zotero connection changed since the attachment was read; run again")
                if name in ("api", "plugin"):
                    intent = intended(out, plan, listing, last, name, note_html)
                    if listing:
                        sent["pending"] = (keys_path, dict(base, intent=intent))
                        lock.record(*sent["pending"])
                        begun = True
                if name == "api":
                    res = api_apply(dict(cfg, _apply_lock=lock, _sent=sent), out, handle, plan)
                elif name == "plugin":
                    res, err = plugin_apply(dict(cfg, _apply_lock=lock, _plugin_token=handle, _sent=sent), out, plan)
            except Exception as e:
                res, err = None, str(e)
            lock.check(res and any(res.get(k) for k in ("createdKeys", "updatedKeys", "noteKeys", "removed", "notesTrashed")))
            report["applied"] = False
            written = None   # the keys the write left, for the record of applied_keys.json
            if res is not None:
                report["result"] = res
                submitted = _created_fields(intent, res, sent)
                note_html = sent.get("html", note_html)
                created, updated, unchanged = res.get("createdKeys", []), res.get("updatedKeys", []), [k for k in res.get("keptKeys", []) if k not in others]
                new_prints = {k: _as_written(submitted.get(k, {})) for k in created}
                # the record: the keys of what the write left, with the configuration that wrote them, what its cleanup
                # replaced (check_cleanup) and the fingerprints of what it left (user_edit), as the plan saw them until the
                # read-back gives them. A write that wrote nothing leaves the record as it was
                tried = plan is not None and bool(plan["update"]) and "updatedKeys" in res   # changes the answer may not confirm
                if res.get("ok") and (created or updated or unchanged or res.get("noteKeys") or res.get("removed") or tried):
                    planned = [u["key"] for u in plan["update"]] + plan["remove"] if plan else []
                    if name == "api" and plan and (res.get("removeError") or res.get("updateError")):
                        plan = dict(plan, remove=plan["remove"][:res["removed"]])   # only the batches that landed
                    replaced = list(plan["remove"]) if plan and "updatedKeys" in res else [a["key"] for a in own_now] if cfg.get("cleanup") else []
                    # those it was to change or delete and did not: still this configuration's, for the run that tries again
                    left = [k for k in planned if k not in {*updated, *replaced}] + left_in
                    gone = user_deleted(before, own, _written(before)) if own is not None else before.get("deleted") or {}
                    if own is not None and not scoped and was_cleared(before, own):
                        gone = {}
                    again = set(deleted_entries(out, gone, listing).values())   # written again, as they asked
                    gone = {k: g for k, g in gone.items() if k not in replaced and k not in again}
                    written = {"config": config_path, "printVersion": PRINT_VERSION,
                               "createdKeys": created, "updatedKeys": updated, "keptKeys": unchanged,
                               "replacedKeys": replaced, "noteKeys": res.get("noteKeys", []), **({"pendingKeys": left} if left else {}),
                               **({"preview": True} if preview and scope else {}), **({"deleted": gone} if gone else {})}
                    others_kept = other_records(last, config_path, own, replaced)
                    if others_kept:
                        written["others"] = others_kept
                    _plan_prints(written, last, plan, listing, name)
                    written["written"].update(new_prints)
                    if note_html:
                        written["notes"].update({k: note_prints(note_html) for k in written["noteKeys"]})
                    _entry_marks(written, out, plan)
                    lock.record(keys_path, written)
                elif created:   # part of a failed write: the keys it created, the rest of the record as it was
                    lock.record(keys_path, dict(base, createdKeys=before.get("createdKeys", []) + created,
                                                printVersion=PRINT_VERSION, written={**_written(base), **new_prints}))
                elif begun and not re.search(r"HTTP 0\b|timed out", json.dumps(res.get("failed") or "")):   # it wrote nothing; without an answer, who knows (settled)
                    if last:
                        lock.record(keys_path, last)
                    else:
                        lock.check()
                        os.remove(keys_path)
                if created or updated or unchanged or res.get("noteKeys"):   # the report keeps counts
                    report["result"] = dict({k: v for k, v in res.items() if k not in ("createdKeys", "noteKeys", "updatedKeys", "keptKeys")},
                                            keys=keys_path)
                if cfg.get("cleanup") and res.get("ok"):
                    report["rewrite"] = {"created": len(created), "updated": len(updated), "kept": len(unchanged), "removed": res.get("removed", 0)}
            if res and res.get("ok"):
                try:
                    lst = api_list(cfg, handle) if name == "api" else plugin_list(cfg)[0]
                    if not lst:
                        raise RuntimeError("read-back unavailable")
                    report["now_in_zotero"] = {"annotations": len(lst["annotations"]), "notes": [n["title"][:70] for n in lst["notes"]]}
                    if written is not None:
                        _record_prints(written, lst, last, note_html, submitted, plan, listing, name)
                        _entry_marks(written, out, plan)
                        there = {a["key"] for a in lst["annotations"]}
                        left = [k for k in planned + left_in if (k in there or k in written["written"]) and k not in written["updatedKeys"]]
                        written.pop("pendingKeys", None)
                        if left:
                            written["pendingKeys"] = left
                        lock.record(keys_path, written)
                        if "rewrite" in report:   # the changes in place as read back
                            report["rewrite"]["updated"] = len(written["updatedKeys"])
                    if "createdKeys" in res:   # the local API and plugins from 0.1.9 on return the new keys
                        listed = {a["key"]: a for a in lst["annotations"]}
                        note_keys = {n["key"] for n in lst["notes"]}
                        verification = {"missing_annotations": sorted((set(res["createdKeys"]) | set(res.get("updatedKeys", [])) |
                                                                       set(res.get("keptKeys", []))) - set(listed)),
                                        "missing_notes": sorted(set(res.get("noteKeys", [])) - note_keys),
                                        "not_updated": _not_updated(plan, out, res, listed, name)}
                        report["verification"] = verification
                        if any(verification.values()):
                            raise RuntimeError("new or changed items are missing from read-back" if not verification["not_updated"]
                                               else "changed items read back unchanged")
                    report["applied"] = True
                except Exception as e:
                    report["apply_error"] = f"write returned success, but verification failed: {e}; inspect --list before retrying"
                if res.get("updateError"):   # the new items are written; the changes in place, and the removals, are not all made
                    report["applied"] = "partial" if report["applied"] else False
                    change = (f"the new items were written, but changing the earlier ones failed: {res['updateError']}; "
                              "run --list to see what is stored before running again")
                    report["apply_error"] = report["apply_error"] + "; " + change if "apply_error" in report else change
                if res.get("removeError"):   # the new items are written; earlier ones are still there
                    report["applied"] = "partial" if report["applied"] else False
                    removal = (f"the new items were written, but removing the earlier ones failed: {res['removeError']}; "
                               "run --list to see what is stored before running again")
                    report["apply_error"] = report["apply_error"] + "; " + removal if "apply_error" in report else removal
            else:
                report["apply_error"] = (res.get("error") or "some items could not be created; inspect result.failed and --list before retrying") if res else err
                if name == "js":
                    report["fallback"] = "execute the generated file in Zotero: Tools -> Developer -> Run JavaScript (Run as async function): " + js_path
    pdf_after = _sha256(cfg["pdf"])
    report["pdf_sha256"] = {"before": pdf_before, "after": pdf_after, "unchanged": pdf_before == pdf_after}
    _note_held(report["style_warnings"], report.get("applied"))
    if args.apply and report.get("applied") is not True:   # none or not all of them were made
        report.pop("changes", None)
    for key in ("applied", "apply_error", "fallback"):   # the outcome comes last, where the end of the output shows it
        if key in report:
            report[key] = report.pop(key)
    print(json.dumps(report if args.verbose else brief_report(report), ensure_ascii=False, indent=1))
    # a write whose misses were allowed with --allow-missed succeeded
    if (missed and not (args.apply and args.allow_missed)) or (args.apply and report.get("applied") is not True):
        sys.exit(2)


if __name__ == "__main__":
    sys.exit(main())
