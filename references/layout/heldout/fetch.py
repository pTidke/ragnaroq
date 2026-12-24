"""Fetch the real pages of the held-out half, cut them out of their documents, and write their labels.

CLOSED: this script shows what the pages hold. Do not read it while you work on the reading rules.

Run from the repository root with:  python references/layout/heldout/fetch.py CACHE [FOLDER]

CACHE is a folder outside the repository that keeps the downloads. Eleven pages of nine works of the United
States government, which are in the public domain. The frames were set by eye on each page, drawn as an image,
and `publisher.py` checks what they hold against the publisher's own text. Two checks are added here: every
character of a page lies in exactly one frame, and the publisher's tags of the other collections are read.
"""

import sys
import zipfile
from collections.abc import Iterator
from functools import partial
from io import BytesIO
from pathlib import Path

HELDOUT = Path(__file__).resolve().parent
sys.path.insert(0, str(HELDOUT.parent))

import labels  # noqa: E402
import pdfplumber  # noqa: E402
import publisher  # noqa: E402
from lxml import etree, html  # noqa: E402
from publisher import Document, Frame, Passage  # noqa: E402

GOVINFO = "https://www.govinfo.gov"

# --- the publisher's text -----------------------------------------------------------------------------------


def _tag(element) -> str:
    return etree.QName(element).localname


def _said(element) -> str:
    return "".join(element.itertext())


def notices(first: str, last: str, issue: bytes) -> list[Passage]:
    """The documents of an issue of the Federal Register from one number to another. A page holds the end of
    one, the next, and the start of a third."""
    out, inside = [], False
    for element in publisher._xml(issue).iter("RULE", "PRORULE", "NOTICE"):
        numbers = " ".join(_said(end) for end in element.iter("FRDOC"))
        inside = inside or f"FR Doc. {first} " in numbers
        if inside:
            out += [*publisher._inside(element, publisher._office), Passage("\n")]
        if f"FR Doc. {last} " in numbers:
            return out
    raise ValueError(f"the issue has no documents {first} to {last}")


def order_of_the_president(number: str, issue: bytes) -> list[Passage]:
    """An order in the first section of an issue, below the name of the section."""

    def special(element) -> list[Passage] | None:
        if _tag(element) in ("TITLE3", "PRES", "EXECORDR"):
            return [Passage(_said(element), "either")]  # where the order stands, and its number and date
        return publisher._office(element)

    root = publisher._xml(issue)
    for part in root.iter("PRESDOCU"):
        if any(number in _said(end) for end in part.iter("FRDOC")):
            above = Passage("Presidential Documents", "either")
            if not any(_said(name).strip() == above.text for name in root.iter("UNITNAME")):
                raise ValueError("the issue has no section of that name")
            return [above, Passage("\n"), *publisher._inside(part, special)]
    raise ValueError(f"the issue has no order {number}")


def regulations(first: str, last: str, title: bytes) -> list[Passage]:
    """Parts of a title of the Code of Federal Regulations that follow each other."""

    def listed(element) -> list[Passage] | None:
        # the contents of a part: no entry is a heading, but the name of a subpart above some could be
        return [Passage(_said(element), "either")] if _tag(element) == "HD" else None

    def special(element) -> list[Passage] | None:
        name = _tag(element)
        if name == "EAR":
            return []  # the short name along the top of the pages
        if name == "RESERVED":
            return [Passage(_said(element), "heading")]  # of a subpart that has no text
        if name == "CONTENTS":
            return list(publisher._inside(element, listed))
        return publisher._office(element)

    out, inside = [], False
    for element in publisher._xml(title).iter("PART"):
        name = " ".join(_said(heading) for heading in element.findall("HD"))
        inside = inside or name.startswith(f"PART {first}—")
        if inside:
            out += [*publisher._inside(element, special), Passage("\n")]
        if name.startswith(f"PART {last}—"):
            return out
    raise ValueError(f"the title has no parts {first} to {last}")


# The font of the brackets around a reference has them at the places of two other characters, which is what
# the PDF gives and any reader finds.
BRACKETS = str.maketrans("[]", "ø¿")


def _law(element) -> list[Passage] | None:
    """A law, or a compilation of one, as `publisher.public_law` reads it, with its first page."""
    name, above = _tag(element), element.getparent()
    if name == "docTitle" or _tag(above) == "preface" and name in ("type", "docNumber", "congress"):
        return [Passage(f"{_said(element)} ", "either")]  # what stands above the text of a law
    if name == "footnote":
        return [Passage(" ".join(_said(part) for part in element), "note")]  # its mark, its text
    if name == "editorialNote" and any(_tag(child) == "heading" for child in above):
        return [Passage(_said(element).translate(BRACKETS), "heading")]  # inside the section's heading
    found = publisher._law(element)
    if found and name == "heading":  # the notes in the margin stand anywhere, and this one in a heading
        inside = publisher._inside(element, publisher._law)
        return [part if part.kind == "note" else part._replace(kind=found[0].kind) for part in inside]
    return found


def law(text: bytes) -> list[Passage]:
    root = publisher._xml(text)
    for paragraph in root.iterfind(".//{*}sidenote/{*}p"):
        paragraph.tail = f"{paragraph.tail or ''}\n"  # each has a line of its own
    for designator in root.iter("{*}designator"):
        if _said(designator).endswith("—"):
            designator.tail = ""  # the name of a title is printed close to the dash after its number
    for mark in root.iterfind(".//{*}ref[@class='footnoteRef']"):
        mark.text = f" {mark.text}"  # printed with a space before it
    return list(publisher._inside(root, _law))


def code(*pages: bytes) -> list[Passage]:
    """A chapter of the United States Code, from its web page."""

    def special(element) -> list[Passage] | None:
        name, kind = _tag(element), element.get("class") or ""
        if name in ("h3", "h4") and kind.endswith("-head"):
            return [Passage(_said(element), "heading", int(name[1]) - 2)]
        if kind == "footnote":
            return [Passage(_said(element), "note")]
        return None

    out = []
    for page in pages:
        root = html.fromstring(page, parser=html.HTMLParser(encoding="utf8"))
        out += list(publisher._inside(root.find("body"), special))
    return out


def papers(book: bytes) -> list[Passage]:
    """A book of the Public Papers of the Presidents, from its XML."""

    def special(element) -> list[Passage] | None:
        name = _tag(element)
        if name == "item-head":
            return [Passage(_said(element), "heading", 1)]
        if name in ("item-date", "hd1", "hd2", "hd3"):
            return [Passage(_said(element), "either")]  # a date below a title, "Dear ...", a subject
        return None

    return list(publisher._inside(publisher._xml(book), special))


def manual(archive: bytes) -> list[Passage]:
    """The United States Government Manual, from the XML in its archive. An address is given in fields, and
    printed with their names before them."""

    def value(element, path: str) -> str:
        return " ".join((element.findtext(path) or "").split())

    def address(element) -> str:
        lines = [value(element, "Address")]
        fields = (("Phone", "Phone"), ("Fax", "Fax"), ("Internet", "FooterDetails/WebAddress"))
        lines += [f"{name}, {value(element, path)}." for name, path in fields if value(element, path)]
        return " ".join(lines)

    def entity(element) -> Iterator[Passage]:
        yield Passage(value(element, "AgencyName"), "heading", 1 if _tag(element) == "Entity" else 2)
        yield Passage("\n")
        for one in element.iterfind("Addresses/Address"):
            yield Passage(address(one) + "\n")
        for paragraph in element.iterfind(".//Detail/Paragraph"):
            if not any(_tag(above) == "Childrens" for above in _between(paragraph, element)):
                yield Passage(_said(paragraph) + "\n")
        footer, web = value(element, "FooterDetails/Footer"), value(element, "FooterDetails/WebAddress")
        yield Passage(f"{footer} Internet, {web}.\n" if web else f"{footer}\n")
        for child in element.iterfind("Childrens/*"):
            yield from entity(child)

    with zipfile.ZipFile(BytesIO(archive)) as opened:
        (name,) = [name for name in opened.namelist() if name.endswith(".xml")]
        root = publisher._xml(opened.read(name))
    return [passage for element in root.iterfind("Entity") for passage in entity(element)]


def _between(element, above) -> Iterator:
    """What holds an element, up to `above`."""
    while (element := element.getparent()) is not above:
        yield element


def tax_publication(page: bytes) -> list[Passage]:
    """As `publisher.tax_publication`, but the title of a table is a line of its own."""

    def special(element) -> list[Passage] | None:
        if _tag(element) == "h3" and element.get("class") == "title worksheet":
            return [Passage(_said(element), "either")]
        return publisher._web(element)

    root = html.fromstring(page, parser=html.HTMLParser(encoding="utf8"))
    for simple in root.iterfind(".//table[@class='simplelist']"):
        simple.tag = "div"  # a list that the web page sets as a table
    return list(publisher._inside(root.find(".//article"), special))


# --- the pages ----------------------------------------------------------------------------------------------

# the lines that the Government Publishing Office prints in white, along the foot and up the margin
MARKS = (Frame(20, 760, 612, 780, "furniture"), Frame(0, 600, 30, 790, "furniture", sideways=True))


def _columns(*edges: float, top: float, bottom: float) -> tuple[Frame, ...]:
    """Columns side by side, from one edge to the next."""
    return tuple(Frame(x0, top, x1, bottom) for x0, x1 in zip(edges, edges[1:], strict=False))


NOTICES = {
    1: (
        "57327",
        (
            Frame(100, 30, 575, 46, "furniture"),
            *_columns(40, 217, 393, 575, top=56, bottom=463),
            Frame(40, 463, 575, 520, "table"),
            *_columns(40, 217, 393, 575, top=535, bottom=750),
            *MARKS,
        ),
    )
}
ORDER = {
    1: (
        "57239",
        (
            Frame(500, 30, 575, 46, "furniture"),
            Frame(40, 55, 200, 102, "furniture"),
            Frame(200, 50, 575, 76),
            Frame(40, 118, 200, 160),
            Frame(200, 118, 575, 750),
            *MARKS,
        ),
    )
}
REGULATION = {
    1: (
        "253",
        (
            Frame(120, 155, 490, 170, "furniture"),
            *_columns(125, 306, 490, top=172, bottom=712),
            Frame(290, 714, 320, 730, "furniture"),
            *MARKS,
        ),
    )
}
ACT = {
    2: (
        "1482",
        (
            Frame(100, 90, 560, 107, "furniture"),
            Frame(100, 112, 178, 725, "note"),
            Frame(178, 112, 510, 725),
            *MARKS,
        ),
    ),
    3: (
        "1483",
        (
            Frame(100, 90, 560, 107, "furniture"),
            Frame(105, 112, 434, 725),
            Frame(434, 112, 560, 725, "note"),
            *MARKS,
        ),
    ),
}
CHAPTER = {
    4: (
        "1639",
        (Frame(80, 30, 530, 50, "furniture"), *_columns(90, 306, 530, top=52, bottom=700), *MARKS),
    )
}
PAPERS = {
    388: (
        "374",
        (
            Frame(40, 55, 300, 75, "furniture"),
            Frame(40, 85, 440, 115),
            *_columns(40, 234, 440, top=118, bottom=245),
            Frame(40, 255, 440, 288),
            *_columns(40, 234, 440, top=292, bottom=462),
            Frame(40, 470, 440, 532),
            *_columns(40, 234, 440, top=535, bottom=626),
            Frame(40, 632, 100, 655, "furniture"),
        ),
    )
}
MANUAL = {
    80: (
        "70",
        (
            Frame(30, 35, 250, 48, "furniture"),
            Frame(30, 52, 400, 130),
            *_columns(30, 205, 400, top=134, bottom=220),
            Frame(30, 220, 400, 240),
            Frame(30, 255, 400, 298),
            *_columns(30, 205, 400, top=302, bottom=507),
            Frame(30, 507, 400, 540),
            Frame(0, 660, 423, 680, "furniture"),  # a line of the typesetter's, below the page
        ),
    )
}
COMPILATION = {
    2: (
        "2",
        (
            Frame(60, 95, 470, 112, "furniture"),
            Frame(140, 125, 470, 140, "furniture"),
            Frame(140, 145, 470, 672),
            Frame(140, 676, 470, 689, "note"),
            Frame(60, 689, 520, 702, "furniture"),
            *MARKS,
        ),
    )
}
PROOF, LINE = Frame(0, -100, 612, 0, "furniture"), Frame(30, 750, 612, 770, "furniture")
PUBLICATION = {
    3: ("3", (PROOF, *_columns(30, 306, 612, top=30, bottom=746), LINE)),
    17: (
        "17",
        (
            PROOF,
            Frame(30, 40, 612, 58),
            Frame(30, 60, 612, 214, "table"),
            *_columns(30, 306, 612, top=220, bottom=746),
            LINE,
        ),
    ),
}

ISSUE = f"{GOVINFO}/content/pkg/FR-2009-11-05"
ISSUE_XML = f"{GOVINFO}/bulkdata/FR/2009/11/FR-2009-11-05.xml"

DOCUMENTS = (
    Document(
        "r1.pdf",
        "three columns, table across",
        f"{ISSUE}/pdf/E9-26671.pdf",
        "2ac09a041fc9467543fdc2337edcbfacc454522ad0e65663405b933421268ab5",
        "Federal Register, volume 74, page {}",
        partial(notices, "E9-26664", "E9-26671"),
        (ISSUE_XML,),
        NOTICES,
    ),
    Document(
        "r2.pdf",
        "one column, names at the left",
        f"{ISSUE}/pdf/E9-26834.pdf",
        "4e2dad014af1f414032db4265d377c008ae917989d4ed888afdd8fa74aaf5f20",
        "Federal Register, volume 74, page {}",
        partial(order_of_the_president, "E9-26834"),
        (ISSUE_XML,),
        ORDER,
    ),
    Document(
        "r3.pdf",
        "two columns, contents in one",
        f"{GOVINFO}/content/pkg/CFR-2013-title36-vol1/pdf/CFR-2013-title36-vol1-part14.pdf",
        "c883233b787958f4a1dd028f7d0e48493137a3461ff0f389206fb7abfdecdd1e",
        "Code of Federal Regulations, 2013, title 36, volume 1, page {}",
        partial(regulations, "13", "14"),
        (f"{GOVINFO}/bulkdata/CFR/2013/title-36/CFR-2013-title36-vol1.xml",),
        REGULATION,
    ),
    Document(
        "r4.pdf",
        "one column, notes in the margin",
        f"{GOVINFO}/content/pkg/PLAW-114publ289/pdf/PLAW-114publ289.pdf",
        "5777cd585f558f7c6ecd44072634448de7b44c6df7a6a3240728c02c9afb1851",
        "Public Law 114-289, 130 Stat. {}",
        law,
        (f"{GOVINFO}/content/pkg/PLAW-114publ289/uslm/PLAW-114publ289.xml",),
        ACT,
    ),
    Document(
        "r5.pdf",
        "two columns",
        f"{GOVINFO}/content/pkg/USCODE-2018-title7/pdf/USCODE-2018-title7-chap77.pdf",
        "6c8b0a6b50d847b8eb3c6b832d35dfda9d69e8f325ca4fcba2a43b9b14de349d",
        "United States Code, 2018, title 7, page {}",
        code,
        (f"{GOVINFO}/content/pkg/USCODE-2018-title7/html/USCODE-2018-title7-chap77.htm",),
        CHAPTER,
    ),
    Document(
        "r6.pdf",
        "two columns, titles across",
        f"{GOVINFO}/content/pkg/PPP-2010-book1/pdf/PPP-2010-book1.pdf",
        "f3d0e7c499134bef2268ab995930177e7224123cacfbf23d0411544d262ee31f",
        "Public Papers of the Presidents, 2010, book 1, page {}",
        papers,
        (f"{GOVINFO}/bulkdata/PPP/2010/PPP-2010-book1.xml",),
        PAPERS,
    ),
    Document(
        "r7.pdf",
        "two columns, titles across",
        f"{GOVINFO}/content/pkg/GOVMAN-2011-10-05/pdf/GOVMAN-2011-10-05.pdf",
        "05fe4340023287cdf2379f0642f704a9b6cc3056484ad396d7ae677d2987d68a",
        "United States Government Manual, 2011, page {}",
        manual,
        (f"{GOVINFO}/bulkdata/GOVMAN/2011/GOVMAN-2011-10-05.zip",),
        MANUAL,
    ),
    Document(
        "r8.pdf",
        "one column",
        f"{GOVINFO}/content/pkg/COMPS-10218/pdf/COMPS-10218.pdf",
        "2b765439e6b3c621828ef67bcbf614923f9bf34fe5272010fb4adab52f693a84",
        "Compilation of the Fair and Equitable Tobacco Reform Act of 2004, page {}",
        law,
        (f"{GOVINFO}/content/pkg/COMPS-10218/uslm/COMPS-10218.xml",),
        COMPILATION,
    ),
    Document(
        "r9.pdf",
        "two columns",
        "https://www.irs.gov/pub/irs-prior/p523--2025.pdf",
        "f11fca89408fa329fdbfec9b9bd0aa22f411f30704e805088076d89a754f736b",
        "Internal Revenue Service, Publication 523 for 2025, page {}",
        tax_publication,
        ("https://www.irs.gov/publications/p523",),
        PUBLICATION,
    ),
)


def each_in_one_frame(document: Document, folder: Path) -> None:
    """Stop when a character of a page is in no frame, or in two."""
    with pdfplumber.open(folder / document.file) as pdf:
        for page, (_, frames) in zip(pdf.pages, document.pages.values(), strict=True):
            for char in page.chars:
                x, y = (char["x0"] + char["x1"]) / 2, (char["top"] + char["bottom"]) / 2
                held = [
                    f
                    for f in frames
                    if f.x0 <= x < f.x1 and f.top <= y < f.bottom and f.sideways != char["upright"]
                ]
                if char["text"].strip() and len(held) != 1:
                    where = f"{document.file}, page {page.page_number}, {x:.0f} {y:.0f}"
                    raise ValueError(f"{where}: {char['text']!r} is in {len(held)} frames")


def reach_the_page(rows: list[dict], folder: Path) -> None:
    """A line below the page is not seen, and a reader cuts its box off at the edge: this one reaches it, as
    `publisher.py` has it for a line above the page."""
    for row in rows:
        with pdfplumber.open(folder / row["file"]) as pdf:
            height = float(pdf.pages[row["page"] - 1].height)
        for line in row["lines"]:
            line["box"][1] = min(line["box"][1], height)


def main(cache: str, folder: str = str(HELDOUT)) -> None:
    rows = []
    for document in DOCUMENTS:
        rows += publisher.label(document, Path(folder), Path(cache))
        each_in_one_frame(document, Path(folder))
    reach_the_page(rows, Path(folder))
    labels.save(Path(folder), "real", rows)


if __name__ == "__main__":
    main(*sys.argv[1:])
