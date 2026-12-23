"""Label pages that a publisher printed, and check their lines against the publisher's own text.

The lines come from the characters of the PDF, inside frames that were set by eye on the drawn page and put in
reading order: a column, a table, the notes in a margin. No reader of this project takes part. A wrong frame
is found by the text that the publisher gives beside the PDF, as XML or as a web page: joined, the lines must
follow it word for word, or `check` stops. Letters, digits and the spaces between words count. Punctuation,
case and the hyphen at the end of a line do not, because the printed page and the publisher's text differ in
them. The headings are those that the publisher's tags name.

`Document` says what to fetch and how its pages are framed, and `label` does the rest, for any set.
"""

import hashlib
import re
import urllib.request
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from io import BytesIO
from itertools import accumulate
from pathlib import Path
from typing import NamedTuple

import labels
import pdfplumber
from lxml import etree, html
from pypdf import PdfReader, PdfWriter

from ragnaroq.layouteval import letters

RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


class Frame(NamedTuple):
    """A part of a page, in points from its top left, whose lines are read one after the other. With
    `sideways` it holds one line that runs up the page."""

    x0: float
    top: float
    x1: float
    bottom: float
    role: str = "body"
    sideways: bool = False


class Passage(NamedTuple):
    """A piece of the publisher's text, in the order it is given. Its kind is `body`, `note`, `table`,
    `heading`, or `either` for what a careful editor could call a heading or not."""

    text: str
    kind: str = "body"
    level: int = 0


class Document(NamedTuple):
    file: str  # its name in the set
    layout: str
    pdf: str  # where the publisher keeps it
    sha256: str
    cite: str  # what the pages are, with {} for the printed number of each
    text: Callable[..., list[Passage]]  # reads the publisher's text from what `texts` leads to
    texts: tuple[str, ...]
    pages: Mapping[int, tuple[str, tuple[Frame, ...]]]  # of the PDF, from 1: the printed number, the frames


# --- the printed lines --------------------------------------------------------------------------------------


def _text(chars: Iterable[dict]) -> str:
    """The characters of a line from left to right. Small figures above the others are a footnote mark, and
    are written with raised digits."""
    chars = sorted(chars, key=lambda char: char["x0"])
    size = Counter(round(char["size"], 1) for char in chars).most_common(1)[0][0]
    foot = max(char["bottom"] for char in chars if round(char["size"], 1) == size)
    out, end = "", None
    for char in chars:
        blank = not char["text"].strip()
        # a gap of an eighth of the size is a space, held by the PDF or not; `_same_spaces` tests this
        if end is not None and (blank or char["x0"] - end > size / 8) and not out.endswith(" "):
            out += " "
        if not blank:
            raised = char["size"] < 0.8 * size and char["bottom"] < foot - 0.2 * size
            out += char["text"].translate(RAISED) if raised else char["text"]
            end = char["x1"]
    return out.strip()


def _line(chars: list[dict], role: str, text: str) -> dict:
    x0, top = min(char["x0"] for char in chars), min(char["top"] for char in chars)
    x1, bottom = max(char["x1"] for char in chars), max(char["bottom"] for char in chars)
    # A proof mark above the page is not seen, and a reader cuts its box off at the edge: this one reaches it.
    return labels.line(text, (x0, top, x1, max(0, bottom)), role)


def printed(page: pdfplumber.page.Page, frame: Frame) -> list[dict]:
    """The lines of a frame from top to bottom. A character is in the frame when its centre is."""
    chars = [
        char
        for char in page.chars
        if char["upright"] != frame.sideways
        and frame.x0 <= (char["x0"] + char["x1"]) / 2 < frame.x1
        and frame.top <= (char["top"] + char["bottom"]) / 2 < frame.bottom
    ]
    ink = [char for char in chars if char["text"].strip()]
    if frame.sideways:
        upwards = "".join(char["text"] for char in sorted(chars, key=lambda char: -char["bottom"]))
        return [_line(ink, frame.role, " ".join(upwards.split()))] if ink else []
    rows: list[list[dict]] = []
    for char in sorted(ink, key=lambda char: char["bottom"]):
        # one line ends where the middle of the next character is below all of it
        if rows and (char["top"] + char["bottom"]) / 2 < max(other["bottom"] for other in rows[-1]):
            rows[-1].append(char)
        else:
            rows.append([char])
    lines = []
    for row in rows:
        top, bottom = min(char["top"] for char in row), max(char["bottom"] for char in row)
        spaces = [c for c in chars if not c["text"].strip() and top <= (c["top"] + c["bottom"]) / 2 <= bottom]
        lines.append(_line(row, frame.role, _text(row + spaces)))
    return lines


def cut(data: bytes, numbers: Iterable[int]) -> bytes:
    """A PDF of some pages of another, numbered from 1. Links are left out, because they lead to the pages
    that are not there; what is drawn stays as it was."""
    pages, writer = PdfReader(BytesIO(data)).pages, PdfWriter()
    for number in numbers:
        page = pages[number - 1]
        for name in ("/Annots", "/B", "/StructParents", "/Tabs"):
            page.pop(name, None)
        writer.add_page(page)
    writer.metadata = None
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


# --- the publisher's text -----------------------------------------------------------------------------------

Special = Callable[..., list[Passage] | None]  # the passages of an element, or None if it is plain text


def _name(element) -> str:
    return etree.QName(element).localname


def _text_of(element) -> str:
    return "".join(element.itertext())


def _inside(element, special: Special) -> Iterator[Passage]:
    """The passages of an element's text, in the order it is written."""
    yield Passage(element.text or "")
    for child in element.iterchildren():
        if isinstance(child.tag, str):  # and not a comment
            found = special(child)
            yield from _inside(child, special) if found is None else found
        yield Passage(child.tail or "")


def _xml(data: bytes):
    data = re.sub(rb"\s+<SU>", b"<SU>", data)  # the mark of a footnote is printed close to the word before it
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))


def _office(element) -> list[Passage] | None:
    """The Government Publishing Office marks up the Federal Register and the Code of Federal Regulations
    alike."""
    name, text = _name(element), _text_of(element)
    if name in ("AGENCY", "SUBAGY", "CFR", "DEPDOC", "RIN"):
        return [Passage(text, "either")]
    if name in ("SECTNO", "SUBJECT"):
        return [Passage(text, "heading")]
    if (
        name == "P"
        and len(element) == 1
        and _name(element[0]) == "E"
        and text.strip() == _text_of(element[0])
    ):
        return [Passage(text, "either")]  # a label in italics that has a paragraph to itself
    if name == "HD":
        level, after = re.fullmatch(r"HD(\d)", element.get("SOURCE", "")), element.getnext()
        # "SUMMARY: The office ...": such a heading only begins a line, or stands alone when the line is full
        follows = after is not None and _name(after) == "P" and _text_of(after).strip()
        runs_on = text.strip().endswith(":") and follows
        return [Passage(text, "either" if runs_on else "heading", int(level[1]) if level else 0)]
    if name == "FTNT":
        return [Passage(text, "note")]
    if name == "GPOTABLE":
        title = "".join(_text_of(line) for line in element.iter("TTITLE"))
        cells = " ".join(_text_of(cell) for cell in element.iter("CHED", "ENT"))
        notes = [Passage(_text_of(note), "note") for note in element.iter("TNOTE")]
        return [Passage(title, "either"), Passage(cells, "table"), *notes]
    return None


def federal_register(number: str, issue: bytes, page: bytes) -> list[Passage]:
    """One document of an issue, from the XML of the issue. The web page of the document holds in addition
    what is printed above the first document of a section."""
    text = page.replace(b"\0", b"").decode("utf8")
    above = re.search(r"={20,}\n(.+)\n +Federal Register\n_+\n([^=]+)\n={20,}", text)
    out = [Passage(above[1], "either"), Passage(above[2])] if above else []
    for element in _xml(issue).iter("RULE", "PRORULE", "NOTICE"):
        if any(f"FR Doc. {number} " in _text_of(end) for end in element.iter("FRDOC")):
            return out + list(_inside(element, _office))
    raise ValueError(f"the issue has no document {number}")


def federal_regulations(part: str, title: bytes) -> list[Passage]:
    """One part of a title of the Code of Federal Regulations, from the XML of the volume."""
    for element in _xml(title).iter("PART"):
        if any(_text_of(heading).startswith(f"PART {part}—") for heading in element.findall("HD")):
            return list(_inside(element, _office))
    raise ValueError(f"the title has no part {part}")


def _law(element) -> list[Passage] | None:
    name, above = _name(element), element.getparent()
    if name in ("page", "meta"):
        return []
    if name == "sidenote":
        return [Passage(_text_of(element), "note")]
    if name in ("num", "heading") and any(_name(child) == "heading" for child in above):
        # a title and a section have a heading of their own; below them a heading begins the text of a line
        alone = _name(above) in ("division", "title", "subtitle", "chapter", "subchapter", "part", "section")
        return [Passage(_text_of(element), "heading" if alone else "either")]
    return None


def public_law(law: bytes) -> list[Passage]:
    """A public law, from its XML."""
    return list(_inside(_xml(law), _law))


ICONS = {"taxtip.gif": "TIP", "caution.gif": "CAUTION"}  # pictures on the web page, words on the printed one


def _web(element) -> list[Passage] | None:
    name, kind = _name(element), element.get("class") or ""
    if name in ("script", "style", "nav"):
        return []
    if name == "table" or re.search("role-figure|worksheet", kind):
        return [Passage(_text_of(element), "table")]  # with its title: neither is given where it is printed
    if re.fullmatch(r"h\d", name):
        level = re.search(r"role-hd(\d)", kind)
        return [Passage(_text_of(element), "heading", int(level[1]) if level else 0)]
    if name == "p" and kind in ("inlinehd", "title"):
        # the bold label that a paragraph or an example begins with
        return [Passage(_text_of(element), "either")]
    if name == "img":
        return [Passage(f" {ICONS.get((element.get('src') or '').rsplit('/', 1)[-1], '')} ")]
    if name == "li" and _name(element.getparent()) == "ol":
        above = element.getparent()
        place = above.findall("li").index(element)
        number = chr(ord("a") + place) if above.get("type") == "a" else place + 1
        return [Passage(f"{number}. "), *_inside(element, _web)]
    return None


def tax_publication(page: bytes) -> list[Passage]:
    """A publication of the Internal Revenue Service, from its web page."""
    root = html.fromstring(page, parser=html.HTMLParser(encoding="utf8"))
    return list(_inside(root.find(".//article"), _web))


# --- the check ----------------------------------------------------------------------------------------------


class _Stream:
    """Passages as one run of letters that knows where its words and its headings are."""

    def __init__(self, passages: Iterable[Passage]):
        said, at = [], 0
        self.breaks = [0]  # the places in the letters where the text has a space
        self.headings: list[tuple[int, int, Passage]] = []
        for passage in passages:
            begin = at
            for part in re.split(r"(\s+)", passage.text):
                if part.strip():
                    said.append(letters(part))
                    at += len(said[-1])
                elif part and self.breaks[-1] != at:
                    self.breaks.append(at)
            if passage.kind in ("heading", "either") and at > begin:
                last = self.headings[-1] if self.headings else None
                if last and last[1] == begin and last[2][1:] == passage[1:]:  # its number was given by itself
                    begin = self.headings.pop()[0]
                self.headings.append((begin, at, passage))
        self.letters = "".join(said)
        self.breaks.append(at)

    def words(self, begin: int, end: int) -> int:
        """How many whole words lie between two places."""
        return max(0, bisect_right(self.breaks, end) - bisect_left(self.breaks, begin) - 1)

    def find(self, lines: Sequence[dict]) -> list[tuple[int, int]]:
        """Where each line is. Together the lines must be one run of the text, and the only one."""
        said = [letters(line["text"]) for line in lines]
        whole = "".join(said)
        begin = self.letters.find(whole)
        if begin < 0:
            good = bisect_left(range(len(whole)), True, key=lambda n: whole[: n + 1] not in self.letters)
            at = self.letters.find(whole[:good]) + good
            raise ValueError(
                f"after {whole[max(0, good - 40) : good]!r} the page goes on {whole[good : good + 40]!r} "
                f"and the publisher {self.letters[at : at + 40]!r}"
            )
        if self.letters.find(whole, begin + 1) >= 0:
            raise ValueError(f"the publisher's text holds this twice: {whole[:80]!r}")
        ends = list(accumulate((len(text) for text in said), initial=begin))
        return list(zip(ends, ends[1:], strict=False))


def _mark_headings(lines: Sequence[dict], places: Sequence[tuple[int, int]], stream: _Stream) -> None:
    """A line that lies in one of the publisher's headings is a heading. One that only begins with a heading
    is none."""
    for begin, end, passage in stream.headings:
        for line, (first, last) in zip(lines, places, strict=True):
            if begin <= first < last <= end:
                sure = passage.kind == "heading"
                line.update(heading=True if sure else None, level=passage.level if sure else 0)
            elif first < end < last and passage.kind == "heading":
                raise ValueError(f"the heading {passage.text!r} ends within the line {line['text']!r}")


def _same_spaces(lines: Sequence[dict], places: Sequence[tuple[int, int]], stream: _Stream) -> None:
    """The words of a line are those of the publisher's text. Its first and last may be parts of words."""
    for line, (begin, end) in zip(lines, places, strict=True):
        ends = set(accumulate((len(letters(word)) for word in line["text"].split()), initial=begin))
        inside = stream.breaks[bisect_right(stream.breaks, begin) : bisect_left(stream.breaks, end)]
        if ends - {begin, end} != set(inside):
            raise ValueError(f"the publisher sets other spaces in {line['text']!r}")


def _tables(lines: Sequence[dict], tables: Sequence[str]) -> int:
    """The number of words of the tables on a page. A table is printed row by row and its cells wrap, so its
    letters are compared as a heap: they must be those of one table, or of some that follow each other."""
    said = Counter("".join(letters(line["text"]) for line in lines))
    for first in range(len(tables)):
        for last in range(first + 1, len(tables) + 1):
            text = " ".join(tables[first:last])
            if Counter(letters(text)) == said:
                return sum(1 for word in text.split() if letters(word))
    raise ValueError(f"no table of the publisher's has the letters of {[line['text'] for line in lines]}")


def check(framed: Sequence[Sequence[dict]], passages: Sequence[Passage]) -> int:
    """Compare the lines of a page, frame by frame, with the publisher's text, and mark the headings. Gives
    the number of words that agree, which are all of them but the furniture's: anything else is an error.

    The body text of the page must be one run of the publisher's, and so must the notes of each frame; the
    publisher gives notes and tables where they are called for, not where they are printed."""
    body = _Stream(p for p in passages if p.kind in ("body", "heading", "either"))
    notes = _Stream(p for p in passages if p.kind == "note")
    runs = [([line for lines in framed for line in lines if line["role"] == "body"], body)]
    runs += [([line for line in lines if line["role"] == "note"], notes) for lines in framed]
    words = 0
    for lines, stream in runs:
        if not lines:
            continue
        places = stream.find(lines)
        _same_spaces(lines, places, stream)
        _mark_headings(lines, places, stream)
        words += stream.words(places[0][0], places[-1][1])
    if table := [line for lines in framed for line in lines if line["role"] == "table"]:
        words += _tables(table, [p.text for p in passages if p.kind == "table"])
    return words


# --- a set --------------------------------------------------------------------------------------------------


def fetch(url: str, cache: Path) -> bytes:
    """What a public address holds, kept in `cache` under its last name so that it is asked for once."""
    path = cache / url.rsplit("/", 1)[-1]
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (reference set builder)"})
        with urllib.request.urlopen(request, timeout=120) as answer:
            path.write_bytes(answer.read())
    return path.read_bytes()


def label(document: Document, folder: Path, cache: Path) -> list[dict]:
    """Cut the pages of a document into the folder, check them, and give their labels."""
    whole = fetch(document.pdf, cache)
    if hashlib.sha256(whole).hexdigest() != document.sha256:
        raise ValueError(f"{document.pdf} is not the file whose pages were framed")
    data = cut(whole, document.pages)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / document.file).write_bytes(data)
    passages = document.text(*(fetch(url, cache) for url in document.texts))
    rows = []
    with pdfplumber.open(BytesIO(data)) as pdf:
        for page, (number, (at, frames)) in zip(pdf.pages, document.pages.items(), strict=True):
            framed = [printed(page, frame) for frame in frames]
            try:
                words = check(framed, passages)
            except ValueError as error:
                raise ValueError(f"{document.file}, page {page.page_number}: {error}") from error
            source = f"{document.pdf}, page {number} ({document.cite.format(at)})"
            lines = [line for lines in framed for line in lines]
            rows.append(
                labels.page(document.file, data, page.page_number, "real", document.layout, source, lines)
            )
            print(f"{document.file}, page {page.page_number}: {len(lines)} lines, {words} words agree")
    return rows
