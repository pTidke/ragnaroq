"""Fetch the real pages of the tuning half, cut them out of their documents, and write their labels.

Run from the repository root with:  python references/layout/fetch_real.py CACHE [FOLDER]

CACHE is a folder outside the repository that keeps the downloads. Ten pages of five works of the United
States government, which are in the public domain. The frames below were set by eye on each page, drawn as an
image, and `publisher.py` checks what they hold against the publisher's own text. It stops at the first page
that does not follow it.
"""

import sys
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import labels  # noqa: E402
from publisher import (  # noqa: E402
    Document,
    Frame,
    federal_register,
    federal_regulations,
    label,
    public_law,
    tax_publication,
)

TUNING = Path(__file__).resolve().parent / "tuning"
GOVINFO = "https://www.govinfo.gov"
ISSUE = f"{GOVINFO}/content/pkg/FR-2026-12-23"
ISSUE_XML = f"{GOVINFO}/bulkdata/FR/2026/12/FR-2026-12-23.xml"

# The Government Publishing Office prints when a page was made, in white, along its foot and up its margin.
MARKS = (Frame(20, 760, 612, 780, "furniture"), Frame(0, 600, 30, 790, "furniture", sideways=True))

# Federal Register: three columns
A, B, C = (40, 217), (217, 393), (393, 575)


def _columns(*columns: tuple[int, int], top: float, bottom: float, role: str = "body") -> tuple[Frame, ...]:
    return tuple(Frame(x0, top, x1, bottom, role) for x0, x1 in columns)


RULE = {
    1: (
        "85183",
        (
            Frame(500, 30, 575, 46, "furniture"),
            Frame(40, 50, 392, 76),
            Frame(392, 50, 575, 102, "furniture"),
            *_columns(A, B, C, top=110, bottom=750),
            *MARKS,
        ),
    ),
    2: (
        "85184",
        (
            Frame(40, 30, 575, 46, "furniture"),
            Frame(40, 58, 575, 72),
            Frame(40, 78, 575, 116, "table"),
            *_columns(A, B, C, top=134, bottom=170),
            Frame(40, 173, 575, 187),
            Frame(40, 193, 575, 224, "table"),
            *_columns(A, B, C, top=240, bottom=750),
            *MARKS,
        ),
    ),
}
NOTICE = {
    3: (
        "85303",
        (
            Frame(100, 30, 575, 46, "furniture"),
            Frame(*A[:1], 56, A[1], 332),
            Frame(A[0], 334, A[1], 433, "table"),
            Frame(A[0], 435, A[1], 456, "note"),
            Frame(A[0], 458, A[1], 556),
            Frame(A[0], 563, A[1], 750, "note"),
            Frame(B[0], 56, B[1], 632),
            Frame(B[0], 640, B[1], 750, "note"),
            Frame(C[0], 56, C[1], 665),
            Frame(C[0], 673, C[1], 750, "note"),
            *MARKS,
        ),
    ),
}

# Code of Federal Regulations: two columns, the second page 70 with a small table in the right one
HEAD, FOOT = Frame(120, 155, 490, 170, "furniture"), Frame(290, 714, 320, 730, "furniture")
REGULATION = {
    3: (
        "70",
        (
            HEAD,
            Frame(125, 172, 306, 712),
            Frame(306, 172, 490, 612),
            Frame(306, 612, 490, 651, "table"),
            Frame(306, 651, 490, 712),
            FOOT,
            *MARKS,
        ),
    ),
    4: ("71", (HEAD, Frame(125, 172, 306, 712), Frame(306, 172, 490, 712), FOOT, *MARKS)),
}

# Statutes at Large: one column with notes in the outer margin
LAW = {
    11: (
        "19",
        (
            Frame(100, 90, 560, 107, "furniture"),
            Frame(105, 112, 434, 725),
            Frame(434, 112, 560, 725, "note"),
            *MARKS,
        ),
    ),
    12: (
        "20",
        (
            Frame(100, 90, 560, 107, "furniture"),
            Frame(100, 112, 175, 725, "note"),
            Frame(175, 112, 510, 725),
            *MARKS,
        ),
    ),
}

# A tax publication: three columns, with a word in a picture beside a paragraph. The marks for the proofs stand
# above the page, where nobody sees them.
PROOF, LINE = Frame(0, -100, 612, 0, "furniture"), Frame(30, 750, 612, 770, "furniture")
ONE, TWO, THREE = (30, 216), (216, 396), (396, 612)


def _beside(column: tuple[int, int], edge: float, top: float, bottom: float) -> tuple[Frame, ...]:
    """A column with a picture at its left between two heights: above it, the picture, beside it, below it."""
    x0, x1 = column
    return (
        Frame(x0, 30, x1, top),
        Frame(x0, top, edge, bottom),
        Frame(edge, top, x1, bottom),
        Frame(x0, bottom, x1, 746),
    )


PUBLICATION = {
    6: ("6", (PROOF, *_columns(ONE, TWO, top=30, bottom=746), *_beside(THREE, 431, 328, 359), LINE)),
    7: ("7", (PROOF, *_columns(ONE, TWO, top=30, bottom=746), *_beside(THREE, 431, 146, 177), LINE)),
    11: (
        "11",
        (
            PROOF,
            *_columns(ONE, top=30, bottom=746),
            *_beside(TWO, 251, 147, 178),
            *_columns(THREE, top=30, bottom=746),
            LINE,
        ),
    ),
}

DOCUMENTS = (
    Document(
        "fr-2026-26230.pdf",
        "three columns",
        f"{ISSUE}/pdf/2026-26230.pdf",
        "c504142a6a3f4e5653b20834f53afd2165a49b711e8a1fb8abae35567ec90502",
        "Federal Register, volume 91, page {}",
        partial(federal_register, "2026-26230"),
        (ISSUE_XML, f"{ISSUE}/html/2026-26230.htm"),
        RULE,
    ),
    Document(
        "fr-2026-26096.pdf",
        "three columns",
        f"{ISSUE}/pdf/2026-26096.pdf",
        "4edf71f4661252485521e6b694e998156fa4a76a0bd7b12590d30ffca8e53dba",
        "Federal Register, volume 91, page {}",
        partial(federal_register, "2026-26096"),
        (ISSUE_XML, f"{ISSUE}/html/2026-26096.htm"),
        NOTICE,
    ),
    Document(
        "cfr-2024-2-182.pdf",
        "two columns",
        f"{GOVINFO}/content/pkg/CFR-2024-title2-vol1/pdf/CFR-2024-title2-vol1-part182.pdf",
        "35beb2f291451df727bcdf0503ca71b43e59dd9a7c908264ff00b05541fafae8",
        "Code of Federal Regulations, 2024, title 2, volume 1, page {}",
        partial(federal_regulations, "182"),
        (f"{GOVINFO}/bulkdata/CFR/2024/title-2/CFR-2024-title2-vol1.xml",),
        REGULATION,
    ),
    Document(
        "plaw-118-5.pdf",
        "notes in the margin",
        f"{GOVINFO}/content/pkg/PLAW-118publ5/pdf/PLAW-118publ5.pdf",
        "10744eeb112c588510e6420b9c8b6aad93204c9f6acf15a77bc67d328adcd55e",
        "Public Law 118-5, 137 Stat. {}",
        public_law,
        (f"{GOVINFO}/content/pkg/PLAW-118publ5/uslm/PLAW-118publ5.xml",),
        LAW,
    ),
    Document(
        "irs-p501-2025.pdf",
        "three columns",
        "https://www.irs.gov/pub/irs-prior/p501--2025.pdf",
        "288b62a4917f3bc3df0bade7a22c23a8ae648ba9eb5086df5b8b50e881148ff6",
        "Internal Revenue Service, Publication 501 for 2025, page {}",
        tax_publication,
        ("https://www.irs.gov/publications/p501",),
        PUBLICATION,
    ),
)


def main(cache: str, folder: str = str(TUNING)) -> None:
    rows = [row for document in DOCUMENTS for row in label(document, Path(folder), Path(cache))]
    labels.save(Path(folder), "real", rows)


if __name__ == "__main__":
    main(*sys.argv[1:])
