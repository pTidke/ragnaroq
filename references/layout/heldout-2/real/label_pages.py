"""Cut the real pages of this set out of their documents, frame them, check them, and write their labels.

Run from this folder with:
    .venv/bin/python -I -B label_pages.py CACHE
CACHE is a new folder for the downloads, which are not kept with the set: every address is below, with the hash
of each PDF. notes.txt says how the pages were framed and what the publishers' texts could not confirm.

The frames were set by eye on the drawn page, in reading order. The lines come from the characters of the PDF
(`publisher.printed` of the open half), and the publisher's own text decides whether a page is right: joined,
its lines must follow that text word for word, or nothing is written.
"""

import hashlib
import html as entities
import re
import sys
import types
import unicodedata
import urllib.request
from collections.abc import Callable, Mapping
from io import BytesIO
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent


def letters(text: str) -> str:
    """The letters and digits of a text in one case: what two readings of a line are compared by."""
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


# publisher.py takes `letters` from the project. This set is made blind to it, so it gets the one above.
project, layouteval = types.ModuleType("ragnaroq"), types.ModuleType("ragnaroq.layouteval")
project.layouteval, layouteval.letters = layouteval, letters
sys.modules.update({"ragnaroq": project, "ragnaroq.layouteval": layouteval})
sys.path.insert(0, "references/layout")

import labels  # noqa: E402
import pdfplumber  # noqa: E402
import publisher  # noqa: E402
from lxml import etree, html  # noqa: E402
from publisher import Passage, _inside, _mark_headings, _name, _same_spaces, _Stream, _tables, _text_of  # noqa: E402

GOVINFO = "https://www.govinfo.gov/content/pkg"


class Frame(NamedTuple):
    """As `publisher.Frame`. With `apart` its words stand somewhere else in the publisher's text, and are
    looked for by themselves."""

    x0: float
    top: float
    x1: float
    bottom: float
    role: str = "body"
    sideways: bool = False
    apart: bool = False


class Document(NamedTuple):
    file: str  # a name that says nothing, because a report on the set prints it
    layout: str
    pdf: str
    sha256: str
    cite: str
    text: Callable[..., list[Passage]]
    texts: tuple[str, ...]
    pages: Mapping[int, tuple[str, tuple[Frame, ...]]]


# --- the publishers' texts ----------------------------------------------------------------------------------


def _plain(page: bytes) -> str:
    """The text of a page that the Government Publishing Office gives as typewritten lines. A compound word
    that was divided at its hyphen is joined again, and so is a web address."""
    text = entities.unescape(re.sub(r"<[^>]+>", "", page.decode("latin1" if b"\xe9" in page else "utf8")))
    text = text.replace("\r", "").replace("\0", " ")
    text = re.sub(r"(?<=[A-Za-z0-9])-\n\s*(?=[A-Za-z0-9])", "-", text)
    return re.sub(r"(https?://)\n\s*", r"\1", text)


def accountability(page: bytes) -> list[Passage]:
    """A report of the Government Accountability Office. Its headings end with a colon and have a paragraph to
    themselves, its tables are written cell by cell, and its footnotes stand at the end."""
    out: list[Passage] = []
    text = re.sub(r"\[Footnote (\d+)\]", r"\1", _plain(page))
    head, rows = "", []
    for block in re.split(r"\n\s*\n", text):
        said = " ".join(block.split())
        cells = re.findall(r"(Threat source|Description): (.+?)(?=;? Description: |$)", said)
        if len(cells) == 2:  # a row of the table that a page here goes on with
            head, rows = " ".join(name for name, _ in cells), [*rows, " ".join(cell for _, cell in cells)]
            continue
        if said.startswith("[End of table]"):
            # A page that goes on with a table prints its head again: one piece for each row it can begin at
            out += [Passage(f"{head} {' '.join(rows[n:])}", "table") for n in range(len(rows))]
            head, rows = "", []
        elif note := re.fullmatch(r"\[(\d+|[A-Z])\] (.+)", said):
            out.append(Passage(f"{note[1].lower()}{note[2]}", "note"))
        elif said.startswith("Source:"):
            out.append(Passage(said, "note"))
        elif said.endswith(":") and not re.match(r"(Table|Figure) \d", said):
            out.append(Passage(f"{said} ", "heading"))
        else:
            out.append(Passage(f"{said} "))
    return out


def _code(element) -> list[Passage] | None:
    name, kind = _name(element), element.get("class") or ""
    if name in ("title", "span"):
        return []
    if name in ("h3", "h4") and kind in ("section-head", "note-head"):
        return [Passage(_text_of(element), "heading", int(name[1])), Passage(" ")]
    return None


def united_states_code(*pages: bytes) -> list[Passage]:
    """Sections of the United States Code that follow each other, from their web pages."""
    return [
        passage
        for page in pages
        for passage in _inside(html.fromstring(page, parser=html.HTMLParser(encoding="utf8")), _code)
    ]


def _xml(data: bytes):
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))


def _papers(element) -> list[Passage] | None:
    kind = {"item-head": "heading", "item-date": "either"}.get(_name(element))
    return [Passage(_text_of(element), kind)] if kind else None


def public_papers(book: bytes) -> list[Passage]:
    """A book of the Public Papers of the Presidents, from its XML. The date under a title is set with it."""
    return list(_inside(_xml(book), _papers))


def _manual(element) -> list[Passage] | None:
    name = _name(element)
    if name == "property":
        return [Passage(_text_of(element), "note")] if element.get("name") == "s-heading" else []
    if name == "crossHeading":
        return [Passage(_text_of(element), "heading")]
    return None


def house_manual(rule: bytes) -> list[Passage]:
    """A rule of the House Manual, from its XML. What is cut into the paragraphs is given at its head."""
    return list(_inside(_xml(rule), _manual))


HEADS = {"Daily Digest", "Senate", "Chamber Action", "Committee Meetings"}
# What begins a paragraph of the Daily Digest in bold type or in italics, as its pages print it. The text
# does not mark it. A line that such a label fills could be a heading or none.
LABEL = re.compile(
    r"Measures (?:Introduced|Passed):|Appointments:|Nominations Confirmed:|Record Votes:|Adjournment:"
    r"|(?:Messages from the House|Petitions and Memorials|Executive Reports of Committees|Additional Cosponsors"
    r"|Statements on Introduced Bills/Resolutions|Additional Statements|Authorities for Committees to Meet):"
    r"\s+Pages? [S\d-]+"
    r"|Merriam Nomination--Agreement:|Federal Electric Vehicle Fleet Battery Management:|Guidance Clarity Act:"
    r"|Controlled Substances Act:(?= Committee)|Medical Facility Projects for the Department of Veterans Affairs:"
    r"|National Spinal Cord Injury Awareness Month:|Afghanistan War Commission:(?= The Chair)"
    r"|(?:Select )?Committee on [A-Z][A-Za-z, ]+:(?= (?:Subc|C)ommittee)"
)


def daily_digest(*pages: bytes) -> list[Passage]:
    """Parts of the Daily Digest of the Congressional Record that follow each other."""
    out: list[Passage] = []
    for page in pages:
        text = _plain(page).split("www.gpo.gov]", 1)[1]
        text = re.sub(r"\[\[Page \w+\]\]", "", text)
        run: list[str] = []

        def close(run: list[str]) -> list[Passage]:
            said, at, parts = " ".join(" ".join(run).split()), 0, []
            for label in LABEL.finditer(said):
                parts += [Passage(said[at : label.start()]), Passage(label[0], "either")]
                at = label.end()
            return [*parts, Passage(f"{said[at:]} ")]

        for row in text.split("\n"):
            said = " ".join(row.split())
            alone = said in HEADS or (re.fullmatch(r"[A-Z][A-Z ,]+", said) and len(said) > 3)
            if alone or re.match(r"(Routine Proceedings, pages|[A-Z]\w+day, [A-Z]\w+ \d+, \d{4}$)", said):
                out += [*close(run), Passage(f"{said} ", "heading" if alone else "either")]
                run = []
            else:
                run.append(row)
        out += close(run)
    return out


def _president(element) -> list[Passage] | None:
    kind = {"TITLE3": "either", "PRES": "either", "PROC": "either", "HD": "heading"}.get(_name(element))
    return [Passage(_text_of(element), kind)] if kind else None


def presidential(issue: bytes) -> list[Passage]:
    """A proclamation in the Federal Register, from the XML of the issue, under the title of its section."""
    for element in _xml(issue).iter("PROCLA"):
        if "2024-04876" in _text_of(element):
            return [Passage("Presidential Documents ", "either"), *_inside(element, _president)]
    raise ValueError("the issue has no such document")


def _bulletin(element) -> list[Passage] | None:
    name, kind = _name(element), element.get("class") or ""
    if name in ("script", "style", "nav"):
        return []
    if name == "div" and kind == "table":  # with its title, which is printed inside its frame
        title = "".join(_text_of(p) for p in element.findall("p"))
        return [Passage(f" {title} ", "title"), Passage(f" {title} {_text_of(element.find('div'))} ", "table")]
    if re.fullmatch(r"h[1-4]", name):
        return [Passage(_text_of(element), "heading", int(name[1]))]
    return None


def bulletin(page: bytes) -> list[Passage]:
    """An issue of the Internal Revenue Bulletin, from its web page."""
    root = html.fromstring(page, parser=html.HTMLParser(encoding="utf8"))
    return list(_inside(root.find(".//article"), _bulletin))


def committee_report(page: bytes) -> list[Passage]:
    """A report of a committee of Congress. Its headings are the lines in capitals that are centred, and a
    footnote stands between two rules after the paragraph that calls it."""
    text = re.sub(r"\\(\d+)\\", r"\1", _plain(page))
    # an address of the web that was divided after a hyphen has been joined with the others by now
    out: list[Passage] = []
    for number, part in enumerate(re.split(r"\n-{60,}\n", text)):
        if number % 2:
            out.append(Passage(re.sub(r"^(\d+)(?=[A-Z])", r"\1 ", " ".join(part.split())), "note"))
            continue
        for row in re.split(r"(\n)", part):
            if re.fullmatch(r" {8,}[A-Z][A-Z ,.]+", row) and len(row.strip()) > 8:
                out.append(Passage(row, "heading"))
            elif re.fullmatch(r" +\(\d\) \w+\.--", row):
                out.append(Passage(row, "either"))  # a label that has its line to itself
            else:
                out.append(Passage(row))
    return out


# --- the printed lines ---------------------------------------------------------------------------------------


def printed(page, frame: Frame) -> list[dict]:
    """As `publisher.printed`, which takes the raised mark that begins a footnote for a line above it: two rows
    that share a third of their height are one line."""
    if frame.sideways:
        return publisher.printed(page, frame)
    chars = [
        char
        for char in page.chars
        if char["upright"]
        and frame.x0 <= (char["x0"] + char["x1"]) / 2 < frame.x1
        and frame.top <= (char["top"] + char["bottom"]) / 2 < frame.bottom
    ]
    rows: list[list[dict]] = []
    for char in sorted((char for char in chars if char["text"].strip()), key=lambda char: char["bottom"]):
        if rows:
            top, bottom = (pick(other[edge] for other in rows[-1]) for pick, edge in ((min, "top"), (max, "bottom")))
            shared = min(bottom, char["bottom"]) - max(top, char["top"])
            if shared > min(bottom - top, char["bottom"] - char["top"]) / 3:
                rows[-1].append(char)
                continue
        rows.append([char])
    lines = []
    for row in rows:
        top, bottom = min(char["top"] for char in row), max(char["bottom"] for char in row)
        spaces = [c for c in chars if not c["text"].strip() and top <= (c["top"] + c["bottom"]) / 2 <= bottom]
        lines.append(publisher._line(row, frame.role, publisher._text(row + spaces)))
    return lines


# --- the check ----------------------------------------------------------------------------------------------


def check(frames, framed, passages) -> int:
    """As `publisher.check`, but what stands in a frame of its own in the publisher's text (`apart`) is looked
    for by itself. Gives the number of words that agree. Anything that does not is an error."""
    body = _Stream(p for p in passages if p.kind in ("body", "heading", "either"))
    notes = _Stream(p for p in passages if p.kind == "note")
    pairs = list(zip(frames, framed, strict=True))
    runs = [([line for f, lines in pairs if f.role == "body" and not f.apart for line in lines], body)]
    runs += [(lines, body) for f, lines in pairs if f.apart]
    runs += [(lines, notes) for f, lines in pairs if f.role == "note"]
    words = 0
    for lines, stream in runs:
        if not lines:
            raise ValueError("a frame without a line")
        places = stream.find(lines)
        _same_spaces(lines, places, stream)
        _mark_headings(lines, places, stream)
        words += stream.words(places[0][0], places[-1][1])
    if table := [line for f, lines in pairs if f.role == "table" for line in lines]:
        words += _tables(table, [p.text for p in passages if p.kind == "table"])
    # The title of a table is no heading for sure, and none for sure either
    titles = [letters(p.text) for p in passages if p.kind == "title"]
    for f, lines in pairs:
        if f.role == "table":
            said = ""
            for line in lines:
                said += letters(line["text"])
                if not any(title.startswith(said) for title in titles):
                    break
                line["heading"] = None
    return words


# --- the pages ----------------------------------------------------------------------------------------------

# The Government Publishing Office prints when a page was made, in white, along its foot and up its margin.
FOOT, SIDE = Frame(20, 760, 612, 780, "furniture"), Frame(0, 600, 30, 790, "furniture", sideways=True)


def _columns(edges: tuple[float, ...], top: float, bottom: float) -> tuple[Frame, ...]:
    return tuple(Frame(x0, top, x1, bottom) for x0, x1 in zip(edges, edges[1:], strict=False))


def _cut_in(top: float, bottom: float) -> tuple[Frame, ...]:
    """A note at the left that is cut into a paragraph, and the lines of the paragraph beside it."""
    return Frame(160, top, 233, bottom, "note"), Frame(233, top, 450, bottom)


REPORT_FOOT = Frame(205, 745, 580, 765, "furniture")

DOCUMENTS = (
    Document(
        "real-1.pdf",
        "one column, headings in the left margin",
        f"{GOVINFO}/GAOREPORTS-GAO-07-1036/pdf/GAOREPORTS-GAO-07-1036.pdf",
        "4eb09bb41a7c671a315a9cc2f01a362c0b2f403a997e0d9e2e495595567a65f7",
        "Government Accountability Office, report GAO-07-1036, page {}",
        accountability,
        (f"{GOVINFO}/GAOREPORTS-GAO-07-1036/html/GAOREPORTS-GAO-07-1036.htm",),
        {
            17: (
                "12",
                (
                    Frame(207, 155, 580, 350),
                    Frame(30, 365, 207, 530),
                    Frame(207, 365, 580, 490),
                    Frame(30, 545, 207, 600),
                    Frame(207, 545, 580, 645),
                    Frame(207, 688, 580, 715, "note"),
                    REPORT_FOOT,
                ),
            ),
            19: (
                "14",
                (
                    Frame(30, 158, 580, 206, "table"),
                    Frame(207, 210, 580, 223, "note"),
                    Frame(207, 223, 580, 250, "note"),
                    Frame(30, 272, 207, 320),
                    Frame(207, 272, 580, 512),
                    REPORT_FOOT,
                ),
            ),
        },
    ),
    Document(
        "real-2.pdf",
        "two columns",
        f"{GOVINFO}/USCODE-2023-title17/pdf/USCODE-2023-title17-chap1-sec108.pdf",
        "3d0d4247593557139cfd73cafe4fcd41748fa3fbb41cb8485cdf4fddc7b05c9d",
        "United States Code, 2023, title 17, page {}",
        united_states_code,
        tuple(
            f"{GOVINFO}/USCODE-2023-title17/html/USCODE-2023-title17-chap1-sec{section}.htm"
            for section in (107, 108)
        ),
        {1: ("30", (Frame(85, 33, 530, 48, "furniture"), *_columns((85, 306, 530), 50, 700)))},
    ),
    Document(
        "real-3.pdf",
        "two columns under titles across",
        f"{GOVINFO}/PPP-2012-book1/pdf/PPP-2012-book1-doc-pg10.pdf",
        "57a408263eb2f5521e5e0269aebc93b7a51ba55e186c3e88d5fa0ea70a1e49ca",
        "Public Papers of the Presidents, 2012, book 1, page {}",
        public_papers,
        (f"{GOVINFO}/PPP-2012-book1/xml/PPP-2012-book1.xml",),
        {
            4: (
                "13",
                (
                    Frame(40, 55, 445, 72, "furniture"),
                    *_columns((45, 243, 445), 85, 240),
                    Frame(45, 245, 445, 280),
                    *_columns((45, 243, 445), 283, 385),
                    Frame(45, 392, 445, 425),
                    *_columns((45, 243, 445), 428, 615),
                    Frame(243, 620, 445, 645, "furniture"),
                ),
            )
        },
    ),
    Document(
        "real-4.pdf",
        "one column, notes cut into it",
        f"{GOVINFO}/HMAN-117/pdf/HMAN-117-pg345-2.pdf",
        "c0bd57f679bdcdb11ac6b2f2d163c153a9099ebb8ae66cdade120721bfa7aee5",
        "House Manual, 117th Congress, page {}",
        house_manual,
        (f"{GOVINFO}/HMAN-117/xml/HMAN-117-pg345-2.xml",),
        {
            8: (
                "352",
                (
                    Frame(160, 158, 450, 181, "furniture"),
                    Frame(160, 184, 450, 291),
                    *_cut_in(291, 321.7),
                    Frame(160, 321.7, 450, 404.3),
                    *_cut_in(404.3, 445.4),
                    Frame(160, 445.4, 450, 580),
                    *_cut_in(580, 608.5),
                    Frame(160, 608.5, 450, 655),
                    Frame(160, 656, 450, 672, "furniture"),
                    FOOT,
                ),
            )
        },
    ),
    Document(
        "real-5.pdf",
        "two columns",
        f"{GOVINFO}/CREC-2022-09-14/pdf/CREC-2022-09-14-pt1-PgD966.pdf",
        "fdfb14e53fa02e2e453c73f28bfdabb41bab2e24af81808b200f0f490e4cf605",
        "Congressional Record, volume 168, page {}",
        daily_digest,
        tuple(
            f"{GOVINFO}/CREC-2022-09-14/html/CREC-2022-09-14-pt1-Pg{number}.htm" for number in ("D966", "D967")
        ),
        {
            1: (
                "D966",
                (
                    Frame(40, 15, 575, 145),
                    *_columns((40, 306, 575), 150, 702),
                    Frame(40, 703, 575, 722, "furniture"),
                    FOOT,
                    SIDE,
                ),
            ),
            2: (
                "D967",
                (Frame(40, 15, 575, 36, "furniture"), *_columns((40, 306, 575), 40, 702), FOOT, SIDE),
            ),
        },
    ),
    Document(
        "real-6.pdf",
        "one column, labels at the left",
        f"{GOVINFO}/FR-2024-03-06/pdf/2024-04876.pdf",
        "a30fa486a47827a36d529159c65d24c1c45291da147ae64c1d38f2c7298e1dc2",
        "Federal Register, volume 89, page {}",
        presidential,
        ("https://www.govinfo.gov/bulkdata/FR/2024/03/FR-2024-03-06.xml",),
        {
            1: (
                "15949",
                (
                    Frame(500, 30, 575, 46, "furniture"),
                    Frame(40, 52, 190, 102, "furniture"),
                    Frame(190, 50, 575, 76),
                    Frame(40, 118, 190, 165),
                    Frame(190, 118, 575, 747),
                    FOOT,
                    SIDE,
                ),
            )
        },
    ),
    Document(
        "real-7.pdf",
        "three columns, and tables across",
        "https://www.irs.gov/pub/irs-irbs/irb24-10.pdf",
        "15cd3911885b511a4e52e9faa2a6daabcac061258e80105e473fa29c09217745",
        "Internal Revenue Bulletin 2024-10, page {}",
        bulletin,
        ("https://www.irs.gov/irb/2024-10_IRB",),
        {
            3: (
                "686",
                (
                    Frame(25, 45, 204, 162),
                    Frame(25, 170, 204, 196, apart=True),
                    Frame(25, 200, 204, 262),
                    *_columns((204, 384, 565), 78, 262),
                    Frame(25, 298, 565, 612, "table"),
                    Frame(25, 634, 565, 740, "table"),
                    Frame(25, 755, 565, 780, "furniture"),
                ),
            ),
            4: (
                "687",
                (
                    Frame(50, 52, 590, 124, "table"),
                    Frame(50, 146, 590, 232, "table"),
                    Frame(50, 254, 590, 311, "table"),
                    *_columns((50, 226, 410, 590), 350, 745),
                    Frame(50, 755, 590, 780, "furniture"),
                ),
            ),
        },
    ),
    Document(
        "real-8.pdf",
        "one column",
        f"{GOVINFO}/CRPT-118hrpt405/pdf/CRPT-118hrpt405.pdf",
        "c2e131b37457dc4aa1d7e28edd0c8aba9a55be2eda13a0bf2ccbd707863d7b86",
        "House Report 118-405, page {}",
        committee_report,
        (f"{GOVINFO}/CRPT-118hrpt405/html/CRPT-118hrpt405.htm",),
        {
            3: (
                "3",
                (
                    Frame(140, 118, 475, 136, "furniture"),
                    Frame(140, 140, 475, 662),
                    Frame(140, 668, 475, 698, "note"),
                    FOOT,
                    SIDE,
                ),
            )
        },
    ),
)


def fetch(url: str, cache: Path) -> bytes:
    """What a public address holds, kept in `cache` under its last name so that it is asked for once."""
    path = cache / url.rsplit("/", 1)[-1]
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=120) as answer:
            path.write_bytes(answer.read())
    return path.read_bytes()


def label(document: Document, cache: Path) -> list[dict]:
    whole = fetch(document.pdf, cache)
    if hashlib.sha256(whole).hexdigest() != document.sha256:
        raise ValueError(f"{document.pdf} is not the file whose pages were framed")
    data = publisher.cut(whole, document.pages)
    passages = document.text(*(fetch(url, cache) for url in document.texts))
    rows = []
    with pdfplumber.open(BytesIO(data)) as pdf:
        for page, (number, (at, frames)) in zip(pdf.pages, document.pages.items(), strict=True):
            framed = [printed(page, frame) for frame in frames]
            try:
                words = check(frames, framed, passages)
            except ValueError as error:
                raise ValueError(f"{document.file}, page {page.page_number}: {error}") from error
            for line in (line for lines in framed for line in lines):
                if re.fullmatch(r"Pages? [SH]\d[\dSH–]*", line["text"]):  # it follows its label, on a line of its own
                    line["heading"] = False
            if document.text is house_manual:  # the publisher calls these notes the headings of sections
                for frame, lines in zip(frames, framed, strict=True):
                    for line in lines:
                        line["heading"] = None if frame.role == "note" else line["heading"]
            source = f"{document.pdf}, page {number} ({document.cite.format(at)})"
            lines = [line for lines in framed for line in lines]
            rows.append(labels.page(document.file, data, page.page_number, "real", document.layout, source, lines))
            print(f"{document.file}, page {page.page_number}: {len(lines)} lines, {words} words agree")
    (HERE / document.file).write_bytes(data)
    return rows


def main(cache: str, *files: str) -> None:
    rows, bad = [], 0
    for document in DOCUMENTS:
        if files and document.file not in files:
            continue
        try:
            rows += label(document, Path(cache))
        except ValueError as error:
            bad += 1
            print("NOT RIGHT:", error)
    if not bad and not files:
        labels.save(HERE, "real", rows)
        print("written:", len(rows), "pages")


if __name__ == "__main__":
    main(*sys.argv[1:])
