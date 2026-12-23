"""Measure how the text of a PDF page is put in order: the order of its lines, which of them are headings, the
tables that are none, and the running headers and page numbers that stay in the text.

A layout set is a folder of short PDFs and a `labels.jsonl` that gives, for each page, its printed lines in the
order a person reads them (references/layout/README.md). Every score is about these lines. A line that the
reader gave is the labelled line whose box holds its centre and whose letters and digits are the same, so two
columns read as one line, or half of a line, are no line of the page at all."""

import hashlib
import json
import math
import unicodedata
from collections.abc import Sequence
from dataclasses import asdict, astuple, dataclass, field, replace
from itertools import pairwise
from pathlib import Path

from .config import Config
from .jsonl import has_lone_surrogate, read_rows
from .model import Document, Line, Page
from .ocr import OcrEngine
from .pipeline import ConversionError, convert

LABELS = "labels.jsonl"
KINDS = ("generated", "real")
ROLES = ("body", "table", "note", "furniture")
LOW = 0.98  # the report shows what broke on a page that keeps a smaller share of its pairs
SHOWN = 5  # the broken pairs of a low page that the report shows; layout.json has them all


@dataclass(frozen=True)
class TrueLine:
    text: str
    # x0, top, x1, bottom, in points from the top left of the page as shown
    box: tuple[float, float, float, float]
    role: str
    heading: bool | None  # None where a careful editor could say either: it counts neither way
    level: int = 0


@dataclass(frozen=True)
class TruePage:
    file: str
    sha256: str
    page: int
    kind: str
    layout: str
    lines: tuple[TrueLine, ...]
    source: str = ""


@dataclass(frozen=True)
class Score:
    """What was counted on one page, or on several added up. A share is None where there is nothing to count."""

    pairs: int = 0  # neighbouring lines, furniture aside
    pairs_kept: int = 0  # of them, those the reader gives as neighbours in the same order
    headings: int = 0
    headings_found: int = 0
    called: int = 0  # lines the reader calls headings and the labels say are, or are not
    called_right: int = 0
    false_tables: int = 0  # tables given on pages that have none
    furniture: int = 0
    furniture_left_out: int = 0
    body_left_out: int = 0  # lines the reader left out that are no furniture

    def __add__(self, other: "Score") -> "Score":
        return Score(*(a + b for a, b in zip(astuple(self), astuple(other), strict=True)))

    @property
    def order(self) -> float | None:
        return _share(self.pairs_kept, self.pairs)

    @property
    def found(self) -> float | None:
        return _share(self.headings_found, self.headings)

    @property
    def right(self) -> float | None:
        return _share(self.called_right, self.called)

    @property
    def left_out(self) -> float | None:
        return _share(self.furniture_left_out, self.furniture)


@dataclass(frozen=True)
class PageScore:
    file: str
    page: int
    kind: str
    layout: str
    score: Score
    broken: list[tuple[str, str]] = field(default_factory=list)  # the pairs not kept, in reading order


@dataclass(frozen=True)
class LayoutReport:
    pages: list[PageScore]

    def totals(self) -> dict[str, Score]:
        """The score of all pages, and of each kind of page there is. The counts are added up, so a page with
        many lines weighs more than one with few."""
        groups = {"all": self.pages} | {kind: [p for p in self.pages if p.kind == kind] for kind in KINDS}
        return {name: sum((p.score for p in pages), Score()) for name, pages in groups.items() if pages}


def _share(count: int, total: int) -> float | None:
    return count / total if total else None


# --- the labels ---------------------------------------------------------------------------------------------


def _check(right: bool, said: str) -> None:
    if not right:
        raise ValueError(said)


def _fields(row: object, names: Sequence[str]) -> dict:
    _check(isinstance(row, dict), "expected a JSON object")
    for name in names:
        _check(name in row, f"missing field {name!r}")
    return row


def _string(row: dict, name: str) -> str:
    value = row[name]
    _check(isinstance(value, str), f"{name} must be a string")
    _check(not has_lone_surrogate(value), f"{name} holds a character that is not text")
    return value


def _whole(value: object, least: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= least


def _is_box(value: object) -> bool:
    if not isinstance(value, list) or len(value) != 4:
        return False
    if not all(isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in value):
        return False
    return value[0] < value[2] and value[1] < value[3]


def _true_line(row: object) -> TrueLine:
    row = _fields(row, ("text", "box", "role", "heading"))
    heading, level = row["heading"], row.get("level", 0)
    _check(_is_box(row["box"]), "box must be four numbers: x0, top, x1, bottom")
    _check(row["role"] in ROLES, "role must be body, table, note or furniture")
    _check(heading is None or isinstance(heading, bool), "heading must be true, false or null")
    _check(_whole(level, 0), "level must be a whole number, 0 or more")
    _check(not (row["role"] == "furniture" and heading), "furniture is no heading")
    return TrueLine(_string(row, "text"), tuple(row["box"]), row["role"], heading, level)


def _true_page(row: object) -> TruePage:
    row = _fields(row, ("file", "sha256", "page", "kind", "layout", "lines"))
    file, source = _string(row, "file"), _string({"source": ""} | row, "source")
    _check(Path(file).name == file != "", "file must be a name, with no folder")
    _check(_whole(row["page"], 1), "page must be a whole number, 1 or more")
    _check(row["kind"] in KINDS, "kind must be generated or real")
    _check(row["kind"] != "real" or bool(source.strip()), "a real page names its source")
    _check(isinstance(row["lines"], list), "lines must be a list")
    lines = []
    for number, line in enumerate(row["lines"], start=1):
        _check(isinstance(line, dict), "each of the lines must be an object")
        try:
            lines.append(_true_line(line))
        except ValueError as error:
            raise ValueError(f"text line {number}: {error}") from None
    return TruePage(
        file=file,
        sha256=_string(row, "sha256"),
        page=row["page"],
        kind=row["kind"],
        layout=_string(row, "layout"),
        lines=tuple(lines),
        source=source,
    )


def load_truth(folder: Path) -> list[TruePage]:
    """The labelled pages of a set, in the order of its `labels.jsonl`. A mistake raises `ValueError` starting
    `line N:`."""
    pages: list[TruePage] = []
    seen: dict[tuple[str, int], int] = {}
    hashes: dict[str, tuple[str, int]] = {}
    for number, row in read_rows(Path(folder) / LABELS):
        try:
            page = _true_page(row)
            first = seen.setdefault((page.file, page.page), number)
            _check(first == number, f"{page.file}, page {page.page} is already labelled on line {first}")
            sha256, first = hashes.setdefault(page.file, (page.sha256, number))
            _check(sha256 == page.sha256, f"{page.file} has another sha256 on line {first}")
        except ValueError as error:
            raise ValueError(f"line {number}: {error}") from None
        pages.append(page)
    _check(bool(pages), f"{LABELS} holds no page")
    return pages


# --- the score of a page ------------------------------------------------------------------------------------


def letters(text: str) -> str:
    """The letters and digits of a text, which are what two readings of one line must share. Ligatures and
    raised digits count as the letters and digits they stand for."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(char for char in folded if unicodedata.category(char)[0] in "LMN")


def _off_centre(line: Line, true: TrueLine) -> float | None:
    """How far the centre of a line is from that of the labelled box that holds it, or None when it is outside."""
    if line.box is None:
        return None
    x, y = (line.box.x0 + line.box.x1) / 2, (line.box.top + line.box.bottom) / 2
    x0, top, x1, bottom = true.box
    if not (x0 <= x <= x1 and top <= y <= bottom):
        return None
    return math.hypot(x - (x0 + x1) / 2, y - (top + bottom) / 2)


def match(line: Line, truth: Sequence[TrueLine]) -> int | None:
    """Which line of `truth` the reader's `line` is, or None when it is none of them. Where two boxes hold its
    centre and both lines say the same, it is the nearer one."""
    near = {at: off for at, true in enumerate(truth) if (off := _off_centre(line, true)) is not None}
    said = letters(line.text)
    return min((at for at in near if letters(truth[at].text) == said), key=near.get, default=None)


def _left_out(true: TrueLine, lines: Sequence[Line]) -> bool:
    """Whether the reader left a piece of furniture out: it gave something in its place, all of it excluded.
    The place alone decides, because a mark set sideways in the margin is read in pieces, and backwards."""
    there = [line for line in lines if _off_centre(line, true) is not None]
    return bool(there) and all(line.excluded for line in there)


def score_page(page: Page, truth: TruePage) -> PageScore:
    """Score one page of a document against its labelled lines."""
    furniture = [true for true in truth.lines if true.role == "furniture"]
    given: list[int | None] = []  # what the reader gives, line by line: a place in the truth, or none
    headings: set[int] = set()
    called: list[bool] = []
    for line in page.lines:
        at = None if line.excluded else match(line, truth.lines)
        if line.excluded or (at is not None and truth.lines[at].role == "furniture"):
            continue
        given.append(at)
        if at is not None and line.role == "heading":
            headings.add(at)
            called.append(truth.lines[at].heading)
    called = [heading for heading in called if heading is not None]
    order = [at for at, true in enumerate(truth.lines) if true.role != "furniture"]
    wanted, kept = list(pairwise(order)), set(pairwise(given))
    broken = [(truth.lines[a].text, truth.lines[b].text) for a, b in wanted if (a, b) not in kept]
    excluded = [line for line in page.lines if line.excluded]
    score = Score(
        pairs=len(wanted),
        pairs_kept=len(wanted) - len(broken),
        headings=sum(true.heading is True for true in truth.lines),
        headings_found=sum(truth.lines[at].heading is True for at in headings),
        called=len(called),
        called_right=sum(called),
        false_tables=0 if any(true.role == "table" for true in truth.lines) else len(page.tables),
        furniture=len(furniture),
        furniture_left_out=sum(_left_out(true, page.lines) for true in furniture),
        body_left_out=sum(all(_off_centre(line, true) is None for true in furniture) for line in excluded),
    )
    return PageScore(truth.file, truth.page, truth.kind, truth.layout, score, broken)


# --- a set --------------------------------------------------------------------------------------------------


def _converted(folder: Path, truth: TruePage, config: Config, engines: Sequence[OcrEngine]) -> Document:
    data = (folder / truth.file).read_bytes()
    if hashlib.sha256(data).hexdigest() != truth.sha256:
        raise ValueError(f"{truth.file} is not the file that was labelled: its SHA-256 differs.")
    try:
        return convert(data, config=config, engines=list(engines), filename=truth.file)
    except ConversionError as error:
        raise ValueError(f"{truth.file}: {error}") from error


def run_layout(folder: Path, config: Config, engines: Sequence[OcrEngine] = ()) -> LayoutReport:
    """Convert each PDF of a layout set once and score its labelled pages. Without `engines` the text layer is
    all that is read; its clean lines are then accepted, though no verdict counts in these scores."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f"{folder} is not a folder.")
    trusted = replace(config, policy=replace(config.policy, accept_native_without_crosscheck=True))
    documents: dict[str, Document] = {}
    pages = []
    for truth in load_truth(folder):
        if truth.file not in documents:
            documents[truth.file] = _converted(folder, truth, trusted, engines)
        read = documents[truth.file].pages
        if truth.page > len(read):
            raise ValueError(f"{truth.file} has no page {truth.page}.")
        pages.append(score_page(read[truth.page - 1], truth))
    return LayoutReport(pages)


# --- the report ---------------------------------------------------------------------------------------------


def as_data(score: Score) -> dict:
    """The shares of a score, then its counts."""
    return {
        "order": score.order,
        "headings_found_share": score.found,
        "headings_right_share": score.right,
        "furniture_left_out_share": score.left_out,
        **asdict(score),
    }


_COLUMNS = (
    "Order",
    "Headings found",
    "Headings right",
    "False tables",
    "Furniture left out",
    "Body lines left out",
)


def _row(first: Sequence[object], score: Score) -> str:
    def of(count: int, total: int) -> str:
        return f"{count / total:.1%} ({count} of {total})" if total else "none"

    cells = (
        *first,
        of(score.pairs_kept, score.pairs),
        of(score.headings_found, score.headings),
        of(score.called_right, score.called),
        score.false_tables,
        of(score.furniture_left_out, score.furniture),
        score.body_left_out,
    )
    return f"| {' | '.join(str(cell).replace('|', '¦') for cell in cells)} |"


def _header(*first: str) -> list[str]:
    columns = (*first, *_COLUMNS)
    return [f"| {' | '.join(columns)} |", f"|{' --- |' * len(columns)}"]


def _markdown(report: LayoutReport) -> str:
    files = {page.file for page in report.pages}
    out = [
        "# Layout evaluation",
        "",
        f"{len(report.pages)} pages of {len(files)} PDFs. Each share is of lines, or of pairs of neighbouring "
        "lines, added up over the pages.",
        "",
        *_header("Pages", "Count"),
    ]
    for name, score in report.totals().items():
        count = len(report.pages) if name == "all" else sum(page.kind == name for page in report.pages)
        out.append(_row((name, count), score))
    out += ["", "## Pages", "", *_header("File", "Page", "Layout")]
    out += [_row((page.file, page.page, page.layout), page.score) for page in report.pages]
    out += ["", "## Pairs that broke", ""]
    out += [f"The first {SHOWN} of each page that keeps less than {LOW:.0%} of its pairs.", ""]
    for page in report.pages:
        if page.score.order is None or page.score.order >= LOW:
            continue
        out += [f"### {page.file}, page {page.page}", ""]
        out += [f'- "{first}" and then "{second}"' for first, second in page.broken[:SHOWN]]
        if len(page.broken) > SHOWN:
            out += ["", f"and {len(page.broken) - SHOWN} more."]
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def write_layout(report: LayoutReport, out: Path) -> dict[str, Path]:
    """`layout.json`, with every count and every pair that broke, and `layout.md`, for a person."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = {
        "totals": {name: as_data(score) for name, score in report.totals().items()},
        "pages": [
            {"file": page.file, "page": page.page, "kind": page.kind, "layout": page.layout}
            | as_data(page.score)
            | {"broken": page.broken}
            for page in report.pages
        ],
    }
    files = {"json": out / "layout.json", "markdown": out / "layout.md"}
    files["json"].write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    files["markdown"].write_text(_markdown(report), encoding="utf8")
    return files
