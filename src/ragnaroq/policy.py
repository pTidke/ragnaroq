"""The decision policy. This is the one place that decides what a person must look at.

Each line ends as:
  accepted  every rule passed; no person needed (audit a sample)
  flagged   a rule wants a person to compare it with the page
  blocked   unusable until something is fixed

Every outcome other than "accepted" carries the rule that caused it. The rules come first; what a person decided
(decisions.py) then takes the place of their verdict.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator

from . import decisions as by_a_person
from . import validators
from .config import Policy
from .crosscheck import (
    LAYOUT_MARKS,
    LEADERS,
    NEGATIONS,
    TYPOGRAPHY,
    canonical,
    compare,
    critical_tokens,
    letters,
    shares_words,
    without_marks,
)
from .decisions import CHECKED, PERSON, READ, SEEN, UNREADABLE, Decision, Decisions, Item
from .forms import EMPTY, SHOWN_OTHERWISE
from .forms import SOURCE as FORM
from .model import Document, Figure, Flag, Line, Page, Reading, Resolution, Table
from .plausible import implausible
from .structure import scripts_of

# Text read straight from a file's content: no second reader exists, and none is needed.
EXACT_SOURCES = {"docx", "xlsx", "pptx", "html", "md", "json", "xml", "csv"}
# Rules a reader of a file's content sets on a line itself; deciding again keeps them.
READER_RULES = (*(f"{source}." for source in sorted(EXACT_SOURCES)), SHOWN_OTHERWISE)
VLM = "vlm:"  # sources starting with this are third readings (a local vision model)
THIRD = "crosscheck.third-reader"
# Flags the third reader may look past: the disagreement it settles, and a lone "|",
# which its own checks refuse to keep (a settled line never carries one).
SETTLEABLE = {"crosscheck.disagreement", "glyph.lone-bar"}


def settleable(line: Line) -> bool:
    """A flagged line whose only flags are ones the third reader may settle, at least
    one of them the disagreement: a bar both readers agree on goes to a person."""
    rules = {flag.rule for flag in line.flags}
    return line.status == "flagged" and "crosscheck.disagreement" in rules and rules <= SETTLEABLE


def _flag(line: Line | Figure, rule: str, message: str, severity="review") -> None:
    line.flags.append(Flag(rule=rule, severity=severity, message=message))


def _others(line: Line) -> list[Reading]:
    """What the other readers made of a line. A third reading does not count: it settles what two readers
    disagree on, and confirms nothing. Nor does a person's: it is no second reader of the page."""
    readers = [r for r in line.readings if r.source not in (line.source, PERSON)]
    return [r for r in readers if not r.source.startswith(VLM)]


def _wrong_map(page: Page) -> bool:
    """Whether the text layer of a page does not read like words, where a line of it has no other reading."""
    native = [line for line in page.lines if line.source == "native"]
    return not all(map(_others, native)) and implausible(line.text for line in native)


def decide_line(line: Line, policy: Policy, image_backed: bool, wrong_map: bool = False) -> None:
    exact = line.source in EXACT_SOURCES
    typed = line.source == FORM  # the file holds what was typed: nothing in it was read from an image
    line.flags.extend(validators.run(line.text, ocr=not exact and not typed and line.source != "native"))
    others = _others(line)
    if line.role == "table" and not exact:
        _flag(line, "table.member", "Part of a table; table structure is never accepted by rule.")
    if others:
        for other in others:
            result = compare(line.text, other.text)
            if not result.agrees(policy.min_similarity, policy.same_letters):
                if not result.critical_equal:
                    detail = f"differs on {', '.join(result.only_first + result.only_second)}"
                elif result.similarity < policy.min_similarity:
                    detail = f"similarity {result.similarity}"
                else:
                    detail = "differs in letters"
                _flag(
                    line,
                    "crosscheck.disagreement",
                    f'{other.source} reads "{other.text}" ({detail}).',
                )
    elif exact:
        pass
    elif typed:
        if line.text == EMPTY and image_backed:
            _flag(
                line,
                "form.empty-on-scan",
                "The box is empty in the form, but it stands on a scanned page. A mark made by hand is only there.",
            )
    elif line.source == "native":
        if image_backed or not policy.accept_native_without_crosscheck:
            _flag(line, "crosscheck.not-run", "No independent reading was available to confirm it.")
        if wrong_map:
            _flag(
                line,
                "native.text-implausible",
                "The text layer of this page does not read like words: its character map is likely wrong. "
                "Read the file with an OCR engine to check it.",
            )
    elif not policy.accept_single_ocr_reading:
        _flag(line, "ocr.single-reading", "Read by one OCR engine only.")
    split = max(others, key=lambda r: r.columns, default=None)
    if split and split.columns > 1 and line.role != "table":
        _flag(
            line,
            "layout.merged-columns",
            f"{split.source} finds this line in {split.columns} columns: it may run from one into the next.",
        )
    if any(flag.severity == "blocking" for flag in line.flags):
        line.status = "blocked"
    else:
        line.status = "flagged" if line.flags else "accepted"


def _exact_critical(text: str):
    """Critical tokens without compatibility folding: "80¹" is not "801"."""
    return critical_tokens(LEADERS.sub(" ", text.translate(TYPOGRAPHY)), fold=False)


def _numbers(text: str):
    """The critical tokens made only of digits and number punctuation."""
    return [t for t in _exact_critical(text).elements() if re.fullmatch(r"[\d,.\-/%$()]*\d[\d,.\-/%$()]*", t)]


def _third_reader(line: Line, neighbours: list[str], policy: Policy) -> None:
    """Settle a disputed scanned line when the third reading matches one OCR reading
    exactly (layout marks, case, spacing and typography aside). The first refusal adds
    its flag and stops: a number, date or negation is never taken on trust."""
    vlm = next(r for r in line.readings if r.source.startswith(VLM))
    seen = without_marks(vlm.text)
    # NFC, as `text` would carry it, so the validators judge the text that is kept.
    candidates = [(line.source, unicodedata.normalize("NFC", line.raw))] + [
        (r.source, unicodedata.normalize("NFC", r.text))
        for r in line.readings
        if r.source != line.source and not r.source.startswith(VLM)
    ]
    head = f'{vlm.source} reads "{seen}"'

    def refuse(name: str, message: str) -> None:
        _flag(line, f"{THIRD}.{name}", f"{head}; {message}")

    wanted, wanted_critical = canonical(seen), _exact_critical(seen)
    match = next(
        (
            (src, t)
            for src, t in candidates
            if letters(t) and canonical(t) == wanted and _exact_critical(t) == wanted_critical
        ),
        None,
    )
    if match is None or not letters(seen):
        refuse("no-match", "no other reading matches it exactly.")
        return
    source, text = match
    # Each reading is checked as the reader gave it and as `text` would carry it (NFC):
    # normalising must never hide what a validator would flag.
    given = {line.source: line.raw} | {r.source: r.text for r in line.readings if r.source != line.source}
    forms = {(source, text), (source, given[source]), (vlm.source, seen)}
    forms.add((vlm.source, unicodedata.normalize("NFC", seen)))
    fired = sorted({(who, f.rule) for who, t in forms for f in validators.run(t, ocr=True)})
    if fired:
        names = ", ".join(f"{rule} on {who}" for who, rule in fired)
        refuse("validators", f'agrees with {source} on "{text}", but a validator flags it ({names}).')
        return
    size = max(len(letters(text)), len(letters(seen)))
    limit = policy.third_reader_letter_ratio * size
    own = _exact_critical(text)
    marked = LAYOUT_MARKS.search(vlm.text) is not None
    for other, other_text in candidates:
        if canonical(other_text) == wanted:
            continue
        theirs = _exact_critical(other_text)
        if len(letters(other_text)) > limit:
            why = "has more text"
        elif any(w in NEGATIONS and w not in own for w in theirs):
            why = "has a negation"
        elif marked and len(_numbers(other_text)) > len(_numbers(text)):
            why = "has a number where a mark was removed"
        else:
            continue
        refuse("omission", f'{other} reads "{other_text}", which {why} that {source} does not.')
        return
    for who, t in [(vlm.source, seen), *candidates]:
        if re.search(r"[^\W_]_[^\W_]", t):
            refuse("underscore", f"{who} has an underscore inside a word; it may be a misread character.")
            return
    if any(shares_words(text, n, policy.third_reader_neighbour_words) for n in neighbours):
        refuse("neighbour", f'"{text}" shares words with a neighbouring line; it may run into it.')
        return
    line.flags = []
    line.status = "accepted"
    line.text = unicodedata.normalize("NFC", text)
    line.resolution = Resolution(rule=THIRD, agreed=[source, vlm.source], text_from=source)


def _neighbours(ordered: list[Line], i: int) -> list[Line]:
    """The lines a line's box may have run into: on its page, the nearest line above and
    the nearest below that overlap it horizontally. The lines just before and after it in
    reading order are kept too, as before, so this check only ever adds refusals."""
    box = ordered[i].box
    found = ordered[max(i - 1, 0) : i] + ordered[i + 1 : i + 2]
    if box is None:
        return found
    column = [
        n for j, n in enumerate(ordered) if j != i and n.box and n.box.x0 < box.x1 and box.x0 < n.box.x1
    ]
    above = [n for n in column if n.box.bottom <= box.top + 1]
    below = [n for n in column if n.box.top >= box.bottom - 1]
    if above:
        found.append(min(above, key=lambda n: box.top - n.box.bottom))
    if below:
        found.append(min(below, key=lambda n: n.box.top - box.bottom))
    return found


def _decide_lines(
    lines: list[Line], scanned: bool, image_backed: bool, policy: Policy, wrong_map: bool = False
) -> None:
    ordered = sorted(lines, key=lambda line: line.order)
    for i, line in enumerate(ordered):
        if line.excluded:
            line.status = "accepted"
            continue
        decide_line(line, policy, image_backed or scanned, wrong_map)
        if scanned and any(r.source.startswith(VLM) for r in line.readings) and settleable(line):
            near = _neighbours(ordered, i)
            _third_reader(line, [unicodedata.normalize("NFC", n.raw) for n in near], policy)


_FIGURE_RULES = {"image.no-description", "image.ocr-unverified"}


def _decide_figure(figure: Figure, policy: Policy) -> None:
    """A figure is accepted when its description is the file's own (caption or alt text) or
    every line OCR read from it is accepted. `model_description` is never consulted."""
    for line in figure.ocr_lines:
        line.text = unicodedata.normalize("NFC", line.raw)
        line.resolution = None
        line.flags = []
    # The two verdicts below are this function's own, and one is a person's; any other flag was set by the reader.
    figure.flags = [flag for flag in figure.flags if flag.rule not in (*_FIGURE_RULES, UNREADABLE)]
    _decide_lines(figure.ocr_lines, True, False, policy)
    if figure.description_source == "ocr" and figure.description:
        # A figure past the document's line cap keeps its description and has no lines: unsettled.
        if not figure.ocr_lines or any(line.status != "accepted" for line in figure.ocr_lines):
            _flag(figure, "image.ocr-unverified", "Text read from the image is not settled; compare it.")
    elif figure.description_source not in {"caption", "alt"} or not figure.description:
        _flag(figure, "image.no-description", "The image has no description from the file.")
    figure.status = "flagged" if figure.flags else "accepted"


def _without_a_person(document: Document) -> None:
    """Take out what an earlier decision by a person has left, but for the flags of its tables and pictures, which
    are cleared with the others."""
    document.flags = [flag for flag in document.flags if not flag.rule.startswith(f"{PERSON}.")]
    for line in document.lines():
        if line.excluded == UNREADABLE:
            line.excluded = None
        if any(reading.source == PERSON for reading in line.readings):
            line.readings = [reading for reading in line.readings if reading.source != PERSON]
            line.scripts = scripts_of(unicodedata.normalize("NFC", line.raw))


def _of_readers(flags: list[Flag]) -> list[Flag]:
    """The flags of a line that its reader set: no rule could make them again."""
    return [flag for flag in flags if flag.rule.startswith(READER_RULES)]


def _settle(document: Document, decisions: Decisions) -> list[str]:
    """Apply what a person decided to a document that the rules have judged. Returns what to say of each entry that
    does not hold for it: that is not applied."""
    items, said = by_a_person.items(document), []
    members: dict[str, list[Line]] = {}  # each table's lines
    for line in document.lines():
        if line.table_id:
            members.setdefault(line.table_id, []).append(line)
    for key, one in decisions.items.items():
        item = items.get(key)
        if why := unfit(item, one, items):
            said.append(f"line {one.line}: {key} was not applied: {why}")
        elif isinstance(item, Line):
            _read_by_a_person(item, one)
        else:
            if isinstance(item, Table | Figure):
                _checked(item, members.get(item.id, []), right=bool(one.page))
            document.flags.append(
                Flag(rule=f"{CHECKED}{key}", severity="review", message="A person compared it with the file.")
            )
    if decisions.seen:
        message = "A person has seen this file: it needs nobody, and what was not checked stays flagged."
        document.flags.append(Flag(rule=SEEN, severity="review", message=message))
    return said


def unfit(item: Item | None, one: Decision, items: dict[str, Item]) -> str:
    """Why an entry does not hold for an item of a document, which has these `items`; "" when it does."""
    if item is None:
        return "the file has no such item now."
    read = by_a_person.plain(one.read)
    if isinstance(item, Line):
        if item.table_id in items:
            return f"it is in the table {item.table_id}, which is decided on as a whole."
        if item.excluded and item.excluded != UNREADABLE:
            return f"it is left out already ({item.excluded})."
        fits = read in by_a_person.readings(item).values()
    else:
        fits = read == by_a_person.read_as(item)
    if not fits:
        return f"it reads {_quoted(by_a_person.read_as(item))} now, and not {_quoted(read)}."
    if isinstance(item, list) and any(flag.severity == "blocking" for flag in item):
        return "it says that something was not read. If that is all right, write seen = true for the file."
    return ""


def _quoted(text: str) -> str:
    return f'"{text if len(text) <= 80 else text[:79] + "…"}"'


def _read_by_a_person(line: Line, one: Decision) -> None:
    if one.page is False:
        line.excluded, line.status, line.flags = UNREADABLE, "accepted", _of_readers(line.flags)
        return
    text = unicodedata.normalize("NFC", one.read if one.page is True else one.page)
    agreed = [who for who, read in by_a_person.readings(line).items() if read == by_a_person.plain(text)]
    line.readings.append(Reading(source=PERSON, text=text))
    line.text, line.scripts = text, scripts_of(text)
    line.resolution = Resolution(rule=READ, agreed=[*agreed, PERSON], text_from=PERSON)
    line.status, line.flags = "accepted", _of_readers(line.flags)


def _checked(item: Table | Figure, lines: list[Line], right: bool) -> None:
    """A table with its lines, or a picture, that a person found right, or not to be used."""
    gone = Flag(rule=UNREADABLE, severity="blocking", message="A person found it not to be usable.")
    for one in (item, *lines):
        if isinstance(one, Line):
            one.flags = _of_readers(one.flags)
        elif isinstance(one, Figure):
            one.flags = [flag for flag in one.flags if flag.rule not in _FIGURE_RULES]
        else:
            one.flags = []  # all of them are the rules' own
        one.status = "accepted" if right else "blocked"
        if not right:
            one.flags.append(gone.model_copy())


def decide(document: Document, policy: Policy, decisions: Decisions | None = None) -> list[str]:
    """Decide every line and table. Only this decides, so any earlier verdict is
    cleared first: a stored reading can be decided again under new rules. What a person decided comes last, and
    wins; the list says which of it was not applied, and why."""
    _without_a_person(document)
    for page in document.pages:
        image_backed = any(flag.rule == "native.image-backed" for flag in page.flags)
        for table in page.tables:
            table.flags = []
        members: dict[str, list[Line]] = {}  # each table's lines, found once per page
        for line in page.lines:
            line.text = unicodedata.normalize("NFC", line.raw)
            line.resolution = None
            line.flags = _of_readers(line.flags)
            if line.table_id:
                members.setdefault(line.table_id, []).append(line)
        for table in page.tables:
            held = members.get(table.id, [])
            if held and all(line.source in EXACT_SOURCES for line in held):
                continue  # its status follows its lines, below
            table.flags.append(
                Flag(
                    rule="table.structure-unverified",
                    severity="review",
                    message="Check headers, merged cells, units and footnotes against the page.",
                )
            )
            if table.borderless:
                table.flags.append(
                    Flag(
                        rule="table.borderless",
                        severity="review",
                        message="The table has no ruled lines: its rows and columns were found by the space "
                        "between them.",
                    )
                )
            table.status = "flagged"
        _decide_lines(page.lines, page.kind == "scanned", image_backed, policy, _wrong_map(page))
        for table in page.tables:
            if not table.flags:
                states = {line.status for line in members.get(table.id, [])}
                table.status = (
                    "blocked" if "blocked" in states else "flagged" if "flagged" in states else "accepted"
                )
        for figure in page.figures:
            _decide_figure(figure, policy)
    said = _settle(document, decisions) if decisions else []
    figures = [figure for page in document.pages for figure in page.figures]
    counted = [line for line in document.lines() if not line.excluded]
    document.summary = {
        "pages": len(document.pages),
        "pages_failed": sum(page.kind == "failed" for page in document.pages),
        "pages_scanned": sum(page.kind == "scanned" for page in document.pages),
        "lines": len(counted),
        "accepted": sum(line.status == "accepted" for line in counted),
        "flagged": sum(line.status == "flagged" for line in counted),
        "blocked": sum(line.status == "blocked" for line in counted),
        "excluded": sum(1 for line in document.lines() if line.excluded),
        "tables": sum(len(page.tables) for page in document.pages),
        "figures": len(figures),
        "figures_flagged": sum(f.status == "flagged" for f in figures),
        "figures_blocked": sum(f.status == "blocked" for f in figures),
    }
    return said


# Document and page flags of a file that is not a PDF that only inform: nothing was misread or
# left unread that a reader of the text would miss (spacers, repeated headers and footers).
INFORMATIONAL = {"image.tiny-skipped", "docx.headers-footers", "pptx.footers"}


def review_reasons(document: Document) -> Counter[str]:
    """Why a person must look at the document: by rule, how many of its lines, tables and figures are not
    accepted for it, and how many of its flags say that something was not read, or not with certainty.

    For a PDF only blocking document and page flags count, as before. For any other file every
    document and page flag counts except the INFORMATIONAL ones. What a person decided on counts no more, and
    nothing does in a file that a person has seen."""
    decided = {flag.rule for flag in document.flags if flag.rule.startswith(f"{PERSON}.")}
    if SEEN in decided:
        return Counter()
    found, bare = Counter(), Counter()
    for item in open_items(document):
        found.update({flag.rule for flag in item.flags})
        bare[item.status] += not item.flags  # a table that is not accepted because of its lines
    for key, flags in open_notes(document).items():
        found[key.rpartition(":")[2]] += len(flags)
    return found or +bare


def open_items(document: Document) -> Iterator[Line | Table | Figure]:
    """The lines, tables and pictures that a person still has to look at, in their order."""
    for page in document.pages:
        lines = (line for line in page.lines if not line.excluded)
        for item in (*lines, *page.tables, *page.figures):
            if item.status != "accepted" and all(flag.rule != UNREADABLE for flag in item.flags):
                yield item


def open_notes(document: Document) -> dict[str, list[Flag]]:
    """The flags of the file and of its pages that still ask for a person, by the key of the note that they are."""
    pdf = document.source.format == "pdf"
    decided = {flag.rule for flag in document.flags}
    found: dict[str, list[Flag]] = {}
    pages = ((f"p{page.number}:", page.flags) for page in document.pages)
    for before, flags in (("", document.flags), *pages):
        for flag in flags:
            asks = flag.severity == "blocking" if pdf else flag.rule not in INFORMATIONAL
            key = before + flag.rule
            if asks and not flag.rule.startswith(f"{PERSON}.") and f"{CHECKED}{key}" not in decided:
                found.setdefault(key, []).append(flag)
    return found


def needs_review(document: Document) -> bool:
    """Whether a person must look at the document (see `review_reasons`)."""
    return bool(review_reasons(document))


def unchecked_pages(document: Document) -> int:
    """How many pages of a PDF hold text of which no second reader read a line. The text of any other file is
    exact, and so are the values typed into a form."""
    if document.source.format != "pdf":
        return 0
    texts = [[line for line in page.lines if line.source != FORM] for page in document.pages]
    return sum(bool(lines) and not any(map(_others, lines)) for lines in texts)
