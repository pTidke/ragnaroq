"""The release gates of spec section 7, over every document of the demo folder, the generated set and
the public set: structural checks only. Nothing here reads a questions file or ranks or scores a chunk.

Each gate is a checker that returns the problems it finds (an empty list when the property holds). A
test applies it to the actual chunks of every document, made under the plan the rules choose with the
default `Config` and no OCR engine, as `ragnaroq evaluate` reads them; another test hands the same
checker a hand-built or monkeypatched bad result and expects it to reject it.
"""

import json
import shutil
import sys
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from unittest import mock

import pytest

from ragnaroq import Config, folder
from ragnaroq.chunking import pieces as pieces_module
from ragnaroq.chunking.pieces import LONG_SENTENCE, Piece
from ragnaroq.chunking.sentences import sentences
from ragnaroq.export import chunks as chunks_module
from ragnaroq.export.chunks import to_chunks
from ragnaroq.model import Document
from ragnaroq.readers import ReaderRefused, detect, read_bytes
from ragnaroq.semantic import find
from ragnaroq.semantic.describe import describe
from ragnaroq.semantic.model import DocumentMetadata, Grounded
from ragnaroq.semantic.overrides import Override
from ragnaroq.semantic.paragraphs import Para, numbering, paragraphs
from ragnaroq.semantic.rules import choose
from ragnaroq.semantic.shape import _EXPLANATION, _PROVISO, _sentence_starts

ROOT = Path(__file__).parent.parent
FOLDERS = {
    "demo": ROOT / "references" / "demo",
    "generated": ROOT / "references" / "chunking" / "generated",
    "public": ROOT / "references" / "chunking" / "public",
}
GOLDEN = Path(__file__).parent / "golden" / "pdf-reading"
CONFIG = Config()


def _norm(text: str) -> str:
    return " ".join(text.split())


# --- the corpus: every document read and chunked once for the module ---------------------------------


@dataclass
class Subject:
    label: str
    document: Document
    meta: DocumentMetadata
    context: object  # the StrategyContext the strategy was given
    pieces: list[Piece]  # what the strategy made
    pairs: list[tuple[Piece, dict]]  # each piece that became a chunk, with its chunk
    chunks: list[dict]
    lines_of: dict  # id(piece) -> the lines the piece holds


def make_subject(label: str, document: Document, path: str, strategy: str | None = None, **limits) -> Subject:
    """Chunk a document as `to_chunks` does by default, recording the strategy's pieces and which chunk
    each one became."""
    recorded: dict = {}
    pairs: list[tuple[Piece, dict]] = []
    real_pieces, real_chunk = chunks_module.pieces, chunks_module._chunk

    def spy_pieces(context):
        made = real_pieces(context)
        recorded["context"], recorded["pieces"] = context, made
        return made

    def spy_chunk(document, path, piece, strategy, position, names):
        made = real_chunk(document, path, piece, strategy, position, names)
        if made is not None:
            recorded.setdefault("lines", {})[id(piece)] = [
                line for line, _, _ in chunks_module._lines_of(piece, position)
            ]
            pairs.append((piece, made))
        return made

    meta = describe(document, path=path)
    choice = choose(meta, CONFIG, Override("*", strategy, **limits)) if strategy else None
    with (
        mock.patch.object(chunks_module, "pieces", spy_pieces),
        mock.patch.object(chunks_module, "_chunk", spy_chunk),
    ):
        chunks = to_chunks(document, CONFIG, path=path, meta=meta, choice=choice)
    kept = {id(chunk) for chunk in chunks}
    return Subject(
        label,
        document,
        meta,
        recorded["context"],
        recorded["pieces"],
        [(piece, chunk) for piece, chunk in pairs if id(chunk) in kept],
        chunks,
        recorded.get("lines", {}),
    )


def _documents():
    for name, base in FOLDERS.items():
        for path in sorted(base.rglob("*")):
            if path.is_file() and not any(part.startswith(".") for part in path.relative_to(base).parts):
                yield name, base, path.relative_to(base).as_posix()


DOCUMENTS = [(f"{name}/{rel}", base, rel) for name, base, rel in _documents()]


@pytest.fixture(scope="module")
def corpus() -> list[Subject]:
    found = []
    for label, base, rel in DOCUMENTS:
        data = (base / rel).read_bytes()
        if detect(rel, data) is None:
            continue
        try:
            document = read_bytes(data, rel, CONFIG, engines=[], base=base).document
        except ReaderRefused:
            continue  # the XML bomb of the demo folder is refused by design
        found.append(make_subject(label, document, rel))
    return found


def read_text(tmp_path: Path, name: str, text: str) -> Document:
    (tmp_path / name).write_text(text, encoding="utf8")
    return read_bytes((tmp_path / name).read_bytes(), name, CONFIG, engines=[], base=tmp_path).document


# --- gate 1: no chunk cuts a word --------------------------------------------------------------------


def _is_boundary(text: str, at: int) -> bool:
    """True when a cut at `at` falls between words: whitespace or punctuation on either side."""
    if at <= 0 or at >= len(text):
        return True
    left, right = text[at - 1], text[at]
    return (
        left.isspace()
        or right.isspace()
        or unicodedata.category(left).startswith("P")
        or unicodedata.category(right).startswith("P")
    )


def word_cuts(pieces: list[Piece]) -> list[str]:
    """Each text part of a piece starts and ends at a word boundary of the paragraph it came from, and
    the piece's text holds it. A piece of a sentence longer than the limit (`chunk.long-sentence`) is cut
    at the last space before the limit, so it is held to this too; a table or a figure is held whole."""
    problems = []
    for piece in pieces:
        if piece.kind in ("table", "image", "summary"):
            continue
        for para, start, end in piece.parts:
            if para.kind in ("table", "image"):
                continue
            if not (0 <= start < end <= len(para.text)):
                problems.append(f"part {start}:{end} is outside its paragraph of {len(para.text)}")
            elif not _is_boundary(para.text, start) or not _is_boundary(para.text, end):
                problems.append(
                    f"a part cuts a word: {para.text[max(start - 12, 0) : end + 12]!r} at {start}:{end}"
                )
            elif _norm(para.text[start:end]) not in _norm(piece.text):
                problems.append(f"the text of the piece does not hold its part {para.text[start:end][:40]!r}")
    return problems


# --- gate 2: no chunk cuts a sentence ----------------------------------------------------------------


def sentence_cuts(pieces: list[Piece]) -> list[str]:
    """Each text part starts and ends on a boundary of `sentences()` over its paragraph. Exceptions (spec
    section 5): the pieces of a sentence longer than the limit, which carry `chunk.long-sentence`; a
    table or a figure, which is never cut by sentence (R27)."""
    problems = []
    for piece in pieces:
        if LONG_SENTENCE in piece.rules or piece.kind in ("table", "image", "summary"):
            continue
        for para, start, end in piece.parts:
            if para.kind in ("table", "image"):
                continue
            text = para.text
            ranges = sentences(text, para.breaks)
            starts = {a + len(text[a:b]) - len(text[a:b].lstrip()) for a, b in ranges}
            ends = {b - (len(text[a:b]) - len(text[a:b].rstrip())) for a, b in ranges}
            if start not in starts:
                problems.append(f"a part starts inside a sentence: {text[max(start - 20, 0) : start + 20]!r}")
            if end not in ends:
                problems.append(f"a part ends inside a sentence: {text[max(end - 20, 0) : end + 20]!r}")
    return problems


# --- gate 3: provisos and explanations stay with their paragraph -------------------------------------


def _note_starts(para: Para) -> list[int]:
    """Where the sentences of a paragraph that open a proviso or an explanation begin."""
    return [
        s
        for s in _sentence_starts(para.text)
        if _PROVISO.match(para.text, s) or _EXPLANATION.match(para.text, s)
    ]


def proviso_cuts(context, pieces: list[Piece]) -> list[str]:
    """A proviso or an explanation sits in the same piece as the start of its numbered paragraph. When it
    does not, the paragraph (with what follows it) was split, and its piece says so (`part_of`) and
    carries the paragraph's number at its start."""
    numbered = {id(p) for p in context.shape.numbered}
    problems = []
    head: Para | None = None
    for para in context.paras:
        if para.kind == "heading":
            head = None
            continue
        if id(para) in numbered:
            head = para
        if para.kind != "body" or head is None:
            continue
        token = numbering(head.text)
        for at in _note_starts(para):
            if para is head and at <= len(numbering(para.text) or "") + 1:
                continue  # the paragraph's own opening
            holders = [pc for pc in pieces if any(p is para and s <= at < e for p, s, e in pc.parts)]
            if not holders:
                problems.append(f"the note at {para.text[at : at + 30]!r} is in no piece")
            for holder in holders:
                with_start = any(p is head and s == 0 for p, s, _ in holder.parts)
                numbered_piece = (
                    holder.part_of is not None and token and holder.text.lstrip().startswith(token)
                )
                if not (with_start or numbered_piece):
                    problems.append(
                        f"the note {para.text[at : at + 30]!r} is apart from the start of paragraph {token}"
                        " and its piece does not carry the number"
                    )
    return problems


# --- gate 4: no question is apart from its answer ----------------------------------------------------


def question_cuts(context, pieces: list[Piece]) -> list[str]:
    """In a question-answer plan, every piece that holds part of an answer holds the question too (the
    first piece with the start of the answer, a later piece of a split answer by repeating the question)."""
    if context.choice.strategy != "question-answer":
        return []
    problems = []
    for question, answers in context.shape.qa:
        wanted = _norm(question.text)
        for answer in answers:
            holders = [pc for pc in pieces if any(p is answer for p, _, _ in pc.parts)]
            if not holders:
                problems.append(f"the answer to {wanted!r} is in no piece")
            for holder in holders:
                if wanted not in _norm(holder.text):
                    problems.append(f"a piece holds part of the answer to {wanted!r} without the question")
    return problems


# --- gate 5: every metadata value names lines that exist and hold its text ---------------------------


def _line_texts(document: Document) -> dict[str, str]:
    return {line.id: line.text for line in document.lines()}


def grounded_values(document: Document, meta: DocumentMetadata) -> list[str]:
    """The document-level values (title, dates, periods, amounts, references, definitions): each names
    lines of the document, and the words it quotes are in the text of those lines."""
    texts = _line_texts(document)
    values: list[tuple[str, Grounded]] = [("title", meta.title)]
    for name in ("dates", "periods", "amounts", "references", "files"):
        values += [(name, g) for g in getattr(meta, name)]
    values += [("definitions", g) for g in meta.structure.definitions]
    problems = []
    for name, g in values:
        if not g.line_ids:
            problems.append(f"{name} {g.text!r} names no line")
            continue
        missing = [i for i in g.line_ids if i not in texts]
        if missing:
            problems.append(f"{name} {g.text!r} names lines that do not exist: {missing}")
            continue
        held = _norm(" ".join(texts[i] for i in g.line_ids))
        if _norm(g.text) not in held:
            problems.append(f"{name} {g.text!r} is not in the text of its lines")
    return problems


def grounded_chunks(subject: Subject) -> list[str]:
    """The values of each chunk's list keys (dates, periods, references, terms), `date_first` and `date_last`:
    each is found in the text of the lines the chunk holds, of the header lines of its table that it repeats,
    or of the headings of its heading path (a table's summary is written from its caption); the lines and
    the headings exist."""
    texts = _line_texts(subject.document)
    headings = {_norm(p.text) for p in subject.context.paras if p.kind == "heading"}
    finders = {"dates": find.dates, "periods": find.periods, "references": find.references}
    problems = []
    for piece, chunk in subject.pairs:
        lines = subject.lines_of[id(piece)]
        meta = chunk["metadata"]
        if any(line.id not in texts for line in lines):
            problems.append("a chunk names a line that does not exist")
        for heading in piece.heading_path:
            if _norm(heading) not in headings:
                problems.append(f"the heading path names a heading that does not exist: {heading!r}")
        held = [*lines, *(line for unit in piece.units for line in unit.context)]
        pool = [line.text for line in held] + [" ".join(line.text.strip() for line in held)]
        pool += list(piece.heading_path)
        for key, finder in finders.items():
            for value in meta[key]:
                if value and not any(m.value == value for text in pool for m in finder(text)):
                    problems.append(f"{key} value {value!r} is in no line of its chunk")
        for term in meta["terms"]:
            if term and not any(term.lower() in text.lower() for text in pool):
                problems.append(f"term {term!r} is in no line of its chunk")
        days = [int(v.replace("-", "")) for v in meta["dates"] if v]
        if (meta["date_first"], meta["date_last"]) != ((min(days), max(days)) if days else (0, 0)):
            problems.append("date_first and date_last are not the earliest and latest of the dates")
        if meta["kind"] != "image" and not lines and chunk["text"].strip():
            problems.append("a chunk holds text but no line")
    return problems


# --- gate 6: two runs give the same files ------------------------------------------------------------

PLAN_FILES = ("metadata.json", "chunking-plan.json", "chunking-plan.md", "chunks.jsonl")


def differing_files(first: Path, second: Path) -> list[str]:
    return [
        name
        for name in PLAN_FILES
        if (first / folder.STATE / name).read_bytes() != (second / folder.STATE / name).read_bytes()
    ]


def index_copy(source: Path, target: Path) -> Path:
    shutil.copytree(source, target)
    folder.index(target, CONFIG, engines=[])
    return target


# =======================================================================================================
# The gates on every document
# =======================================================================================================


def test_the_corpus_holds_the_documents_of_all_three_sets(corpus):
    labels = {s.label for s in corpus}
    for expected in (
        "demo/guide.docx",
        "generated/notice.pdf",
        "generated/rates.xlsx",
        "public/p501.html",
        "public/rp-24-40.pdf",
    ):
        assert expected in labels
    assert {s.label.split("/")[0] for s in corpus} == {"demo", "generated", "public"}
    for s in corpus:
        assert s.chunks and len(s.pairs) == len(s.chunks), s.label
        assert [chunk for _, chunk in s.pairs] == s.chunks, s.label


def test_no_chunk_cuts_a_word(corpus):
    for s in corpus:
        assert word_cuts(s.pieces) == [], s.label


def test_no_chunk_cuts_a_sentence(corpus):
    for s in corpus:
        assert sentence_cuts(s.pieces) == [], s.label


def oversize_definitions(context, pieces: list[Piece]) -> list[str]:
    """Definition pieces cut from a paragraph that are longer than max_chars (only a cut long sentence or
    a reference stretch may be; a definition is neither)."""
    return [
        piece.text[:60]
        for piece in pieces
        if piece.kind == "definition" and piece.parts and len(piece.text) > context.max_chars
    ]


def test_no_definition_chunk_is_over_max_chars(corpus):
    for s in corpus:
        assert oversize_definitions(s.context, s.pieces) == [], s.label


def test_the_size_gate_rejects_a_definition_over_max_chars(tmp_path):
    long = (
        "A sentence that goes on. "
        + "and so on with more words here, " * 60
        + "the term “stall holder” means a person."
    )
    document = read_text(tmp_path, "r.md", f"# R\n\n{long}\n")
    subject = make_subject("long", document, "r.md")
    assert oversize_definitions(subject.context, subject.pieces) == []
    wide = replace(subject.pieces[0], kind="definition", text="x" * (subject.context.max_chars + 1))
    assert oversize_definitions(subject.context, [wide]) == ["x" * 60]


def test_provisos_stay_with_their_paragraph(corpus):
    for s in corpus:
        assert proviso_cuts(s.context, s.pieces) == [], s.label


def test_no_question_is_apart_from_its_answer(corpus):
    for s in corpus:
        assert question_cuts(s.context, s.pieces) == [], s.label


def test_every_metadata_value_is_grounded(corpus):
    for s in corpus:
        assert grounded_values(s.document, s.meta) == [], s.label
        assert grounded_chunks(s) == [], s.label


@pytest.mark.skipif(sys.platform == "win32", reason="ragnaroq index works on Linux and macOS only")
@pytest.mark.parametrize("name", list(FOLDERS))
def test_two_runs_are_identical(name, tmp_path):
    first = index_copy(FOLDERS[name], tmp_path / "one" / name)
    second = index_copy(FOLDERS[name], tmp_path / "two" / name)
    assert differing_files(first, second) == []
    assert (first / folder.STATE / "chunks.jsonl").stat().st_size > 0


# =======================================================================================================
# The gates have power: each checker rejects what it is meant to reject
# =======================================================================================================

ESSAY = (
    "# Notes on a market\n\n"
    "The market opens at dawn and the first stalls are set up by six. Traders arrive in vans and unload "
    "their goods onto trestle tables. The council inspects the pitches every morning before ten.\n\n"
    "Prices are chalked on small boards. Customers who pay by card are charged a small fee, and cash is "
    "preferred by most of the older traders.\n"
)


LONG = "# Notes on a market\n\n" + " ".join(
    f"Trader number {i} arrives at dawn and sets up a stall near the old fountain. " for i in range(40)
)


def _paras(tmp_path, text=ESSAY) -> list[Para]:
    return [p for p in paragraphs(read_text(tmp_path, "essay.md", text)) if p.kind == "body"]


def _piece(parts, text=None, **kwargs) -> Piece:
    return Piece(
        kind=kwargs.pop("kind", "text"),
        parts=parts,
        text=text if text is not None else " ".join(p.text[s:e] for p, s, e in parts),
        embedding_text="",
        parent="document",
        parent_cite="",
        heading_path=(),
        **kwargs,
    )


def test_the_word_gate_rejects_a_part_that_starts_or_ends_inside_a_word(tmp_path):
    para = _paras(tmp_path)[0]
    assert word_cuts([_piece([(para, 0, len(para.text))])]) == []
    inside = para.text.index("market") + 3
    assert word_cuts([_piece([(para, inside, len(para.text))])])  # starts in "market"
    assert word_cuts([_piece([(para, 0, inside)])])  # ends in "market"
    assert word_cuts([_piece([(para, 0, len(para.text) + 5)])])  # outside the paragraph
    assert word_cuts([_piece([(para, 0, 20)], text="something else")])  # its text does not hold the part


def test_the_word_and_sentence_gates_reject_a_chunker_that_cuts_by_character_count(tmp_path):
    document = read_text(tmp_path, "essay.md", LONG)

    def by_count(para, max_chars, **_):
        return [(a, min(a + 100, len(para.text)), False) for a in range(0, len(para.text), 100)]

    with mock.patch.object(pieces_module, "cuts", by_count):
        subject = make_subject("synthetic", document, "essay.md", "sentences")
    assert word_cuts(subject.pieces)
    assert sentence_cuts(subject.pieces)
    real = make_subject("synthetic", document, "essay.md", "sentences", max_chars=300)
    assert len(real.pieces) > 3 and word_cuts(real.pieces) == [] and sentence_cuts(real.pieces) == []


def test_the_sentence_gate_rejects_a_part_cut_between_words(tmp_path):
    para = _paras(tmp_path)[0]
    first, second = sentences(para.text, para.breaks)[:2]
    both = second[1] - (
        len(para.text[second[0] : second[1]]) - len(para.text[second[0] : second[1]].rstrip())
    )
    assert sentence_cuts([_piece([(para, first[0], both)])]) == []  # two whole sentences
    middle = para.text.index(" ", second[0] + 15)
    assert middle < second[1]
    assert word_cuts([_piece([(para, 0, middle)])]) == []  # on a word
    assert sentence_cuts([_piece([(para, 0, middle)])])  # but inside the second sentence
    assert sentence_cuts([_piece([(para, middle + 1, len(para.text))])])  # starts inside it
    # the exception: a piece of a sentence longer than the limit may be cut at a word
    assert sentence_cuts([_piece([(para, 0, middle)], rules=[LONG_SENTENCE])]) == []


def test_the_sentence_gate_rejects_a_chunker_that_cuts_on_words(tmp_path):
    document = read_text(tmp_path, "essay.md", LONG)

    def on_words(para, max_chars, **_):
        found, start, text = [], 0, para.text
        while start < len(text):
            end = min(start + 100, len(text))
            if end < len(text):
                end = text.rfind(" ", start, end)
            found.append((start, end, False))
            start = end + 1
        return found

    with mock.patch.object(pieces_module, "cuts", on_words):
        subject = make_subject("synthetic", document, "essay.md", "sentences")
    assert word_cuts(subject.pieces) == []  # every cut is on a word, so only the sentence gate sees it
    assert sentence_cuts(subject.pieces)


NOTICE = (
    "# Notice\n\n"
    "(1) A stall holder must display the permit at the front of the stall at all times during trading hours "
    "and must show it to an inspector on request. A permit that is not displayed is treated as not held. "
    "The council may withdraw a permit that has been misused after a hearing of the holder.\n\n"
    "Provided that a holder who has lost the permit may trade for one day on showing the receipt.\n\n"
    "Explanation. A receipt is the slip given when the fee is paid at the council office.\n\n"
    "(2) Fees are due on the first day of each month, and a late fee is charged after the tenth day.\n"
)


def _notice(tmp_path, **limits):
    return make_subject(
        "synthetic", read_text(tmp_path, "notice.md", NOTICE), "notice.md", "numbered-paragraphs", **limits
    )


def test_the_proviso_gate_accepts_a_proviso_with_its_paragraph_and_rejects_one_apart(tmp_path):
    whole = _notice(tmp_path)
    context = whole.context
    assert context.shape.provisos and context.shape.explanations
    assert proviso_cuts(context, whole.pieces) == []
    one = next(p for p in context.paras if p.text.startswith("(1) "))
    proviso = next(p for p in context.paras if p.text.startswith("Provided"))
    explanation = next(p for p in context.paras if p.text.startswith("Explanation"))
    start = _piece([(one, 0, len(one.text))])
    note = _piece([(explanation, 0, len(explanation.text))], text="(1) " + explanation.text, part_of=(3, 3))

    def with_proviso(**kwargs):
        return [
            start,
            _piece([(proviso, 0, len(proviso.text))], text=kwargs.pop("text", proviso.text), **kwargs),
            note,
        ]

    assert proviso_cuts(context, with_proviso())  # apart, and nothing says why
    assert proviso_cuts(
        context, with_proviso(part_of=(2, 3))
    )  # split, but the piece does not carry the number
    assert (
        proviso_cuts(context, with_proviso(part_of=(2, 3), text="(1) " + proviso.text)) == []
    )  # split, numbered
    assert proviso_cuts(context, [start, note])  # the proviso is in no piece at all
    together = _piece(
        [(one, 0, len(one.text)), (proviso, 0, len(proviso.text)), (explanation, 0, len(explanation.text))]
    )
    assert proviso_cuts(context, [together]) == []  # with the start of its paragraph: nothing to carry


def test_the_proviso_gate_holds_when_the_unit_is_split_and_rejects_a_piece_that_forgot_the_number(tmp_path):
    subject = _notice(tmp_path, max_chars=200, min_chars=0)
    context = subject.context
    assert len([pc for pc in subject.pieces if pc.part_of]) >= 3, (
        "the first paragraph and its notes are split"
    )
    assert word_cuts(subject.pieces) == [] and sentence_cuts(subject.pieces) == []
    assert proviso_cuts(context, subject.pieces) == []
    holders = [pc for pc in subject.pieces if "Provided that" in pc.text or "Explanation." in pc.text]
    assert holders and all(pc.text.startswith("(1) ") or pc.text.startswith("2. ") for pc in holders)
    forgot = [
        replace(pc, text=pc.text.removeprefix("(1) ")) if pc in holders and pc.text.startswith("(1) ") else pc
        for pc in subject.pieces
    ]
    assert proviso_cuts(context, forgot)  # the number taken off the pieces that hold the notes


FAQ = (
    "# Library questions\n\n"
    "Q. How do I join the library?\n\n"
    "A. " + "Bring any document that shows your name and address to the front desk. " * 6 + "\n\n"
    "Q. How many items can I borrow?\n\n"
    "A. Up to twenty items at a time.\n\n"
    "Q. How long can I keep what I borrow?\n\n"
    "A. Three weeks for books, one week for films.\n"
)


def test_the_question_gate_accepts_split_answers_that_repeat_the_question_and_rejects_others(tmp_path):
    document = read_text(tmp_path, "faq.md", FAQ)
    subject = make_subject("synthetic", document, "faq.md", "question-answer", max_chars=300, min_chars=0)
    context = subject.context
    assert context.choice.strategy == "question-answer" and len(context.shape.qa) == 3
    assert len([pc for pc in subject.pieces if pc.part_of]) >= 2, "a long answer is split"
    assert question_cuts(context, subject.pieces) == []
    question = context.shape.qa[0][0].text
    without = [replace(pc, text=pc.text.replace(question, "")) if pc.part_of else pc for pc in subject.pieces]
    assert question_cuts(context, without)  # a split answer's pieces that forgot the question
    answer = context.shape.qa[1][1][0]
    assert question_cuts(context, [_piece([(answer, 0, len(answer.text))], text=answer.text)])  # no question
    assert question_cuts(context, [])  # the answers are in no piece
    other = make_subject("synthetic", document, "faq.md", "sentences")
    assert question_cuts(other.context, other.pieces) == []  # only a question-answer plan is held to it


def test_the_grounding_gate_rejects_values_without_lines_or_with_other_words(tmp_path):
    document = read_text(tmp_path, "notice.md", NOTICE + "\nThe fee is due by 31 March 2026.\n")
    meta = describe(document, path="notice.md")
    assert meta.dates and grounded_values(document, meta) == []
    ids = [line.id for line in document.lines()]
    good = meta.dates[0]
    for bad in (
        good.model_copy(update={"line_ids": []}),
        good.model_copy(update={"line_ids": ["no-such-line"]}),
        good.model_copy(update={"text": "5 May 1999"}),
        good.model_copy(update={"line_ids": [ids[0]]}),
    ):
        altered = meta.model_copy(update={"dates": [bad]})
        assert grounded_values(document, altered), bad


def test_the_grounding_gate_rejects_a_chunk_value_that_no_line_holds(tmp_path):
    document = read_text(tmp_path, "notice.md", NOTICE + "\nThe fee is due by 31 March 2026.\n")
    subject = make_subject("synthetic", document, "notice.md")
    assert any(v for _, c in subject.pairs for v in c["metadata"]["dates"])
    assert grounded_chunks(subject) == []
    piece, chunk = subject.pairs[0]
    bad_values = (
        {"dates": ["2001-01-01"]},
        {"periods": ["FY1999"]},
        {"references": ["act 7 of 1901"]},
        {"terms": ["Zebra"]},
        {"date_first": 20010101},
    )
    for change in bad_values:
        altered = {**chunk, "metadata": {**chunk["metadata"], **change}}
        again = replace(subject, pairs=[(piece, altered)])
        assert grounded_chunks(again), change
    no_line = replace(subject, lines_of={id(piece): []})
    assert grounded_chunks(no_line)  # a text chunk that holds no line
    moved = replace(piece, heading_path=("No such heading",))
    other = replace(subject, pairs=[(moved, chunk)], lines_of={id(moved): subject.lines_of[id(piece)]})
    assert grounded_chunks(other)  # a heading path naming a heading the document does not have


@pytest.mark.skipif(sys.platform == "win32", reason="ragnaroq index works on Linux and macOS only")
def test_the_two_runs_gate_rejects_a_changed_file(tmp_path):
    source = tmp_path / "docs"
    source.mkdir()
    (source / "essay.md").write_text(ESSAY, encoding="utf8")
    first = index_copy(source, tmp_path / "one")
    second = index_copy(source, tmp_path / "two")
    assert differing_files(first, second) == []
    for name in PLAN_FILES:
        path = second / folder.STATE / name
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        assert differing_files(first, second) == [name]
        path.write_bytes(original)
    assert differing_files(first, second) == []


# =======================================================================================================
# The PDF reading numbers do not move
# =======================================================================================================

PDFS = [("generated", "notice.pdf")]  # the demo folder holds no PDF


def reading_of(document: Document) -> dict:
    """The document as `document.json` holds it, without the two fields that change by run or machine:
    when it was made, and the engine block (package version, library versions, the settings' hash)."""
    data = json.loads(document.model_dump_json())
    for key in ("created_at", "engine"):
        data.pop(key)
    return data


@pytest.mark.parametrize(("folder_name", "name"), PDFS)
def test_the_reading_of_a_pdf_is_the_one_made_at_121ee9f(folder_name, name):
    base = FOLDERS[folder_name]
    document = read_bytes((base / name).read_bytes(), name, CONFIG, engines=[], base=base).document
    expected = json.loads((GOLDEN / f"{name}.json").read_text(encoding="utf8"))
    assert reading_of(document) == expected


def test_the_demo_folder_holds_no_pdf():
    assert not [p for p in FOLDERS["demo"].rglob("*") if p.suffix.lower() == ".pdf"]
