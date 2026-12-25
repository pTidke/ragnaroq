"""What the chunking strategies cut a document into: all eight, and what every strategy adds (tables'
summaries, definitions, terms, one script to a chunk): spec sections 3 and 5."""

import time
import uuid
from pathlib import Path

import pytest

from ragnaroq import Config
from ragnaroq.anchors import PdfAnchor
from ragnaroq.chunking.pieces import Piece, StrategyContext
from ragnaroq.chunking.sentences import sentences
from ragnaroq.chunking.strategies import STRATEGY_FUNCTIONS, pieces
from ragnaroq.export.chunks import LIST_KEYS, METADATA_KEYS, NAMESPACE, to_chunks
from ragnaroq.model import Document, Engine, Line, Page, Source
from ragnaroq.readers import ReaderRefused, read_bytes
from ragnaroq.semantic.describe import describe
from ragnaroq.semantic.overrides import Override
from ragnaroq.semantic.paragraphs import numbering, paragraphs
from ragnaroq.semantic.rules import CHUNK_LIST_LIMIT, STRATEGIES, choose
from ragnaroq.semantic.shape import shape

ROOT = Path(__file__).parent.parent
DEMO = ROOT / "references" / "demo"
GENERATED = ROOT / "references" / "chunking" / "generated"


def read(folder, name):
    return read_bytes((folder / name).read_bytes(), name, Config(), engines=[], base=folder).document


def md(text, name="notes.md"):
    return read_bytes(text.encode(), name, Config(), engines=[]).document


def plan(document, strategy, max_chars=None, min_chars=None):
    return choose(describe(document), Config(), Override("*", strategy, max_chars, min_chars))


def chunks_of(document, strategy=None, summaries=False, **limits):
    """The chunks of the document. The summary of each table (Task 14) is left out unless asked for:
    the tests of the earlier tasks count the chunks of a table by kind."""
    choice = plan(document, strategy, **limits) if strategy else None
    chunks = to_chunks(document, Config(), path=document.source.filename, choice=choice)
    return chunks if summaries else [c for c in chunks if c["metadata"]["kind"] != "summary"]


def chunks_of_md(text, strategy=None, summaries=False, **limits):
    return chunks_of(md(text), strategy, summaries, **limits)


def all_chunks(folder):
    found = []
    for path in sorted(folder.iterdir()):
        if path.name.endswith(".jsonl") or path.suffix in (".png", ".toml"):
            continue
        try:
            found += to_chunks(read(folder, path.name), Config(), path=path.name)
        except ReaderRefused:
            assert path.name == "bomb.xml"
    return found


def split_sentences(text):
    return [text[a:b].strip() for a, b in sentences(text)]


def pdf_document(texts, name="a.pdf"):
    """One PDF page, one paragraph per text, each paragraph one line."""
    lines = [
        Line(
            id=f"l{i}",
            page=1,
            order=i,
            raw=text,
            text=text,
            source="native",
            paragraph=i,
            status="accepted",
            scripts=["Latn"],
            anchor=PdfAnchor(page=1, box=(0, 10 * i, 100, 10 * i + 9)),
        )
        for i, text in enumerate(texts)
    ]
    return Document(
        source=Source(sha256="0", bytes=1, filename=name, pages=1, format="pdf"),
        engine=Engine(name="t", version="0", policy_version="0.6", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=[Page(number=1, kind="native", lines=lines)],
    )


# --- the registry --------------------------------------------------------------------------------------


def test_an_unknown_strategy_is_refused():
    document = md("Some text.")
    choice = plan(document, "single").model_copy(update={"strategy": "paragraphs"})
    with pytest.raises(ValueError, match="paragraphs"):
        to_chunks(document, Config(), choice=choice)


def test_pieces_reads_its_limits_from_the_plan():
    document = read(GENERATED, "essay.md")
    paras = paragraphs(document)
    meta = describe(document)
    choice = plan(document, "sentences", max_chars=400, min_chars=100)
    context = StrategyContext(document, paras, shape(paras, document), meta, choice, Config())
    assert (context.max_chars, context.min_chars) == (400, 100)
    made = pieces(context)
    assert made and all(isinstance(piece, Piece) for piece in made)
    assert all(len(piece.text) <= 400 for piece in made)
    assert {piece.parent for piece in made} == {"document"}


# --- single -------------------------------------------------------------------------------------------

SMALL = "# Rates\n\nInterest applies to late payments.\n\n| Section | Rate |\n|---|---|\n| 80C | 5% |\n\nPay on time."


def test_single_is_the_whole_document_tables_included_in_one_chunk():
    document = md(SMALL)
    assert describe(document).length.chars < 1500 and plan(document, "single").strategy == "single"
    chunk, summary = to_chunks(document, Config())  # the rules choose single for a short document
    assert summary["metadata"]["kind"] == "summary"  # the table in it has its summary (fix round 1, 10)
    meta = chunk["metadata"]
    assert meta["strategy"] == "single" and meta["kind"] == "text" and meta["part_of"] == ""
    assert chunk["text"] == (
        "Rates\n\nInterest applies to late payments.\n\n| Section | Rate |\n| --- | --- |\n| 80C | 5% |"
        "\n\nPay on time."
    )
    assert meta["cite"] == meta["parent_cite"] == "notes.md, lines 1–9"
    assert meta["parent_id"] == str(uuid.uuid5(NAMESPACE, f"{meta['file_id']}|parent|document"))
    assert meta["heading_path"] == "" and meta["heading"] == ""


def test_single_of_a_lone_table_is_a_table_chunk():
    document = read_bytes(b"Section,Amount\n80C,150000\n", "r.csv", Config()).document
    chunk, summary = to_chunks(document, Config())
    assert summary["metadata"]["kind"] == "summary"
    assert chunk["metadata"]["kind"] == "table" and chunk["metadata"]["strategy"] == "single"
    assert chunk["text"] == "| Section | Amount |\n| --- | --- |\n| 80C | 150000 |"


# --- sentences ----------------------------------------------------------------------------------------


def test_paragraphs_join_up_to_max_chars_and_a_heading_starts_a_new_chunk():
    text = (
        "# A\n\n## B\n\n"
        + "\n\n".join(f"Paragraph {i} " + "word " * 40 for i in range(6))
        + "\n\n# C\n\nLast."
    )
    chunks = chunks_of_md(text, "sentences", max_chars=500, min_chars=0)
    assert all(c["metadata"]["chars"] <= 500 for c in chunks)
    assert [c["text"].count("Paragraph") for c in chunks[:-1]] == [2, 2, 2]
    assert all(c["text"].count("\n\n") == 1 for c in chunks[:-1])
    assert [(c["metadata"]["heading"], c["metadata"]["heading_path"]) for c in chunks] == [
        ("B", "A › B"),
        ("B", "A › B"),
        ("B", "A › B"),
        ("C", "C"),
    ]
    assert chunks[-1]["text"] == "Last." and chunks[-1]["embedding_text"] == "A > C\nLast."
    assert {c["metadata"]["parent_id"] for c in chunks} == {chunks[0]["metadata"]["parent_id"]}
    assert all(c["metadata"]["strategy"] == "sentences" and c["metadata"]["part_of"] == "" for c in chunks)


def assert_split_with_one_repeated(pieces_of_one_paragraph, paragraph, max_chars):
    """Each piece holds whole sentences of the paragraph, in order, at most max_chars; the next piece
    starts with the last sentence of the one before (unless that and its own first would not fit)."""
    whole = split_sentences(paragraph)
    m = len(pieces_of_one_paragraph)
    assert m > 1
    covered = []
    for n, chunk in enumerate(pieces_of_one_paragraph, 1):
        assert chunk["metadata"]["part_of"] == f"{n}/{m}"
        assert chunk["metadata"]["chars"] == len(chunk["text"]) <= max_chars
        own = split_sentences(chunk["text"])
        start = whole.index(own[0])
        assert whole[start : start + len(own)] == own, "a piece holds whole sentences, in order"
        covered.append((start, start + len(own)))
    repeated = 0
    for (_, b), (c, _) in zip(covered, covered[1:], strict=False):
        if c == b - 1:
            repeated += 1
        else:
            assert c == b and len(whole[b - 1]) + 1 + len(whole[c]) > max_chars
    assert repeated and covered[0][0] == 0 and covered[-1][1] == len(whole)


def test_a_long_paragraph_is_split_between_sentences_with_one_repeated():
    essay = read(GENERATED, "essay.md")
    paras = [p.text for p in paragraphs(essay) if p.kind == "body"]
    chunks = chunks_of(essay, "sentences", max_chars=400, min_chars=0)
    assert all(c["metadata"]["chars"] <= 400 for c in chunks)
    split = 0
    for paragraph in paras:
        held = [c for c in chunks if c["metadata"]["part_of"] and c["text"] in paragraph]
        if len(paragraph) > 400:
            assert_split_with_one_repeated(held, paragraph, 400)
            split += 1
    assert split >= 5

    notice = read(GENERATED, "notice.pdf")
    long = next(p.text for p in paragraphs(notice) if len(p.text) > 1200)
    held = [c for c in chunks_of(notice, "sentences") if c["metadata"]["part_of"]]
    assert_split_with_one_repeated(held, long, 1200)
    assert all(c["text"] in long for c in held)


def test_a_sentence_holding_a_reference_is_not_split_up_to_half_over():
    body = "The rule applies to every pitch holder in the market and to " + "each of their assistants " * 14
    plain = chunks_of(pdf_document([body + "this year."]), "sentences", max_chars=300)
    cited = chunks_of(pdf_document([body + "under section 10(46)."]), "sentences", max_chars=300)
    assert len(plain) == 2 and all("chunk.long-sentence" in c["metadata"]["rules"] for c in plain)
    (chunk,) = cited
    assert 300 < chunk["metadata"]["chars"] <= 450 and "chunk.long-sentence" not in chunk["metadata"]["rules"]
    assert chunk["metadata"]["references"] == ["section 10(46)"]


def test_a_word_longer_than_max_chars_is_cut_and_flagged():
    chunks = chunks_of(pdf_document(["x" * 700]), "sentences", max_chars=300)
    assert [c["metadata"]["chars"] for c in chunks] == [300, 300, 100]
    assert all(c["metadata"]["rules"] == "chunk.long-sentence" for c in chunks)
    assert [c["metadata"]["part_of"] for c in chunks] == ["1/3", "2/3", "3/3"]


def test_a_piece_under_min_chars_joins_its_neighbour_under_the_same_parent():
    chunks = chunks_of_md("Short line.\n\n" + "A long sentence about rates. " * 30)
    assert len(chunks) == 1 or all(c["metadata"]["chars"] >= 200 for c in chunks[:-1])

    # the last piece of a split paragraph is small; it joins the paragraph after it when the two fit
    first = "The first sentence of the long paragraph is here. " * 8 + "A tail sentence ends it."
    after = "The next paragraph says one more thing about the fees for the market."
    split = chunks_of_md(first + "\n\n" + after, "sentences", max_chars=400, min_chars=200)
    assert [c["metadata"]["part_of"] for c in split] == ["1/2", "2/2"]
    assert split[-1]["text"].endswith("A tail sentence ends it.\n\n" + after)
    assert all(c["metadata"]["chars"] <= 400 for c in split)
    alone = chunks_of_md(first + "\n\n" + after, "sentences", max_chars=400, min_chars=0)
    assert [c["text"] for c in alone][-1] == after and len(alone) == 3

    # a small piece stays when no neighbour under the same heading fits it
    stays = chunks_of_md("# A\n\nTiny.\n\n# B\n\n" + "Word " * 60, "sentences", max_chars=300)
    assert [c["text"] for c in stays][0] == "Tiny."


def assert_sizes(chunks, max_chars=1200, min_chars=200):
    """No chunk over max_chars; none under min_chars but the document's last."""
    sizes = [c["metadata"]["chars"] for c in chunks]
    assert all(size <= max_chars for size in sizes), sizes
    assert all(size >= min_chars for size in sizes[:-1]), sizes


def assert_whole_sentences(chunks, text):
    """Every piece is made of the text's sentences, whole: no word or sentence is cut."""
    whole = [s for paragraph in text.split("\n\n") for s in split_sentences(paragraph)]
    for chunk in chunks:
        for paragraph in chunk["text"].split("\n\n"):
            assert all(s in whole for s in split_sentences(paragraph)), paragraph


def rate_sentences(count):
    return " ".join(
        f"Stall {i} pays the rate set for the pitches in row {i} of the market." for i in range(count)
    )


def test_a_short_piece_before_a_split_paragraph_joins_its_first_piece():
    """R17 (a): the short paragraph takes the room the first piece of the next one leaves."""
    text = "Short line.\n\n" + "A long sentence about rates. " * 60
    chunks = chunks_of_md(text, "sentences")
    assert_sizes(chunks)
    assert_whole_sentences(chunks, text)
    assert chunks[0]["text"].startswith("Short line.\n\nA long sentence about rates. A long")
    assert [c["metadata"]["part_of"] for c in chunks] == ["1/2", "2/2"]
    assert split_sentences(chunks[1]["text"])[0] == split_sentences(chunks[0]["text"].split("\n\n")[1])[-1]

    # a paragraph that would fill a chunk alone is split too, when no piece is left small
    fills = rate_sentences(17) + " The last rule is the same for every row of the whole market."
    assert len("Short line.\n\n" + fills) > 1200 >= len(fills)
    text = "Short line.\n\n" + fills
    chunks = chunks_of_md(text, "sentences")
    assert len(chunks) == 2 and chunks[0]["text"].startswith("Short line.\n\nStall 0 ")
    assert_sizes(chunks)
    assert_whole_sentences(chunks, text)


def test_the_last_piece_of_a_split_paragraph_takes_sentences_from_the_one_before():
    """R17 (b): the boundary moves back by whole sentences; the overlap follows it."""
    paragraph = rate_sentences(18)
    greedy = chunks_of_md(paragraph, "sentences", min_chars=0)
    assert [c["metadata"]["chars"] < 200 for c in greedy] == [False, True]  # what packing alone gives
    chunks = chunks_of_md(paragraph, "sentences")
    assert_sizes(chunks)
    assert_split_with_one_repeated(chunks, paragraph, 1200)
    assert all(c["metadata"]["chars"] >= 200 for c in chunks)


def test_a_small_piece_stays_when_no_rebalancing_fits_it():
    """R17 (c): a tiny paragraph between two one-sentence paragraphs that each fill a chunk."""
    filling = "The " + "long " * 238 + "end."
    assert len(filling) == 1198  # with "Tiny." it would be 1,205
    text = f"{filling}\n\nTiny.\n\n{filling}"
    chunks = chunks_of_md(text, "sentences")
    assert [c["text"] for c in chunks] == [filling, "Tiny.", filling]
    assert all(c["metadata"]["chars"] <= 1200 for c in chunks)
    assert all("chunk.long-sentence" not in c["metadata"]["rules"] for c in chunks)


def test_tables_and_images_are_their_own_chunks_in_sentences():
    text = "Before the table. " * 5 + "\n\n| Section | Rate |\n|---|---|\n| 80C | 5% |\n\n" + "After it. " * 5
    chunks = chunks_of_md(text, "sentences", min_chars=0)
    assert [c["metadata"]["kind"] for c in chunks] == ["text", "table", "text"]
    assert chunks[1]["text"] == "| Section | Rate |\n| --- | --- |\n| 80C | 5% |"
    assert len({c["metadata"]["parent_id"] for c in chunks}) == 1


# --- every document -------------------------------------------------------------------------------------


def test_every_reference_document_gives_valid_pieces_under_its_plan():
    for chunk in all_chunks(DEMO) + all_chunks(GENERATED):
        meta = chunk["metadata"]
        assert meta["strategy"] in STRATEGY_FUNCTIONS
        uuid.UUID(meta["parent_id"])
        assert meta["parent_cite"].startswith(meta["path"])
        assert meta["part_of"] == "" or meta["part_of"].count("/") == 1
        assert list(meta) == list(METADATA_KEYS)
        assert all(len(meta[key]) <= CHUNK_LIST_LIMIT for key in LIST_KEYS)


def test_a_heading_left_out_by_include_is_not_in_the_heading_path():
    document = md("# Kept\n\n## Blocked\n\n" + "Body text under both headings. " * 10)
    blocked = next(line for line in document.lines() if line.text == "Blocked")
    blocked.status = "blocked"
    (chunk,) = to_chunks(document, Config(), choice=plan(document, "sentences"))
    assert (chunk["metadata"]["heading"], chunk["metadata"]["heading_path"]) == ("Kept", "Kept")
    assert "Blocked" not in chunk["embedding_text"]


# --- numbered-paragraphs, sections and question-answer: what every chunk keeps ---------------------------

THREE = ("numbered-paragraphs", "sections", "question-answer")
STRUCTURED = ("notice.pdf", "faq.docx", "manual.md", "manual.html", "contract.docx")


def test_numbered_paragraphs_sections_and_question_answer_are_registered():
    assert set(THREE) <= set(STRATEGY_FUNCTIONS)
    for name, strategy in [
        ("notice.pdf", "numbered-paragraphs"),
        ("contract.docx", "numbered-paragraphs"),
        ("faq.docx", "question-answer"),
        ("manual.md", "sections"),
        ("manual.html", "sections"),
    ]:
        chunks = chunks_of(read(GENERATED, name))  # the rules choose the strategy
        assert {c["metadata"]["strategy"] for c in chunks} == {strategy}, name


def at_sentence_bounds(block, paras):
    """True when `block` is a run of whole sentences of one paragraph (or a whole paragraph)."""
    for para in paras:
        ranges = sentences(para.text, para.breaks)
        starts = {start for start, _ in ranges} | {0}
        ends = {start + len(para.text[start:stop].rstrip()) for start, stop in ranges} | {len(para.text)}
        at = para.text.find(block)
        while at >= 0:
            if at in starts and at + len(block) in ends:
                return True
            at = para.text.find(block, at + 1)
    return False


def assert_clean(chunks, document, max_chars):
    """No chunk over max_chars, but a long sentence's parts and a sentence that holds a reference (up
    to half over); and no word or sentence cut: each block of a text chunk is whole sentences of one
    paragraph, after the number a piece of a split paragraph repeats."""
    paras = paragraphs(document)
    for chunk in chunks:
        meta = chunk["metadata"]
        long = "chunk.long-sentence" in meta["rules"]
        assert meta["chars"] == len(chunk["text"])
        assert (
            meta["chars"] <= max_chars
            or long
            or (meta["chars"] <= max_chars * 1.5 and meta["references"] != [""])
        ), (meta["chars"], chunk["text"][:80])
        if meta["kind"] != "text" or long:
            continue
        for i, block in enumerate(chunk["text"].split("\n\n")):
            token = numbering(block) if i == 0 else None
            assert at_sentence_bounds(block, paras) or (
                token and at_sentence_bounds(block[len(token) :].lstrip(), paras)
            ), block[:80]


@pytest.mark.parametrize("max_chars", [1200, 400])
@pytest.mark.parametrize("strategy", THREE)
def test_the_three_strategies_cut_no_word_or_sentence_and_keep_to_max_chars(strategy, max_chars):
    for name in STRUCTURED:
        document = read(GENERATED, name)
        chunks = chunks_of(document, strategy, max_chars=max_chars)
        assert chunks, name
        assert_clean(chunks, document, max_chars)
        assert all(c["metadata"]["strategy"] == strategy for c in chunks)
        paras = paragraphs(document)
        anchors = {p.text for p in paras if p.kind == "heading"} | {
            q.text for q, _ in shape(paras, document).qa
        }
        for chunk in chunks:
            blocks = chunk["text"].split("\n\n")
            assert not set(blocks) <= anchors, chunk["text"]  # a heading or a question is never a chunk alone
            if strategy == "sections" and blocks[0] in anchors:
                assert chunk["metadata"]["heading_path"], chunk["text"][:80]
            part_of = chunk["metadata"]["part_of"]
            if part_of:
                n, m = map(int, part_of.split("/"))
                assert 1 <= n <= m and m > 1


# --- numbered-paragraphs ----------------------------------------------------------------------------------


def test_a_proviso_and_an_explanation_are_in_their_paragraphs_chunk():
    notice = read(GENERATED, "notice.pdf")
    found = shape(paragraphs(notice), notice)
    notes = found.provisos + found.explanations
    assert len(found.provisos) == 2 and len(found.explanations) == 1
    chunks = chunks_of(notice)
    for note in notes:
        (holder,) = [c for c in chunks if note.text in c["text"]]  # a paragraph under max_chars stays whole
        assert holder["text"].startswith(numbering(note.text) or "")
    assert [numbering(c["text"]) for c in chunks] == ["1.", "2.", "3.", "4.", "5.", "5.", "6.", "7.", "8."]

    # a proviso and an explanation in paragraphs of their own stay with the numbered paragraph above them
    texts = [
        "1. Every stall holder must keep the pitch clean during the whole of the market day.",
        "Provided that a stall holder who sells only flowers may leave the pitch until the evening.",
        "Explanation.—A pitch is the space marked out for one stall on the market square.",
        "2. The market officer may inspect any stall at any time while the market is open.",
        "3. A permit that is withdrawn may not be applied for again in the same trading period.",
    ]
    document = pdf_document(texts)
    chunks = chunks_of(document, "numbered-paragraphs", min_chars=0)
    assert [c["text"] for c in chunks] == ["\n\n".join(texts[:3]), texts[3], texts[4]]
    split = chunks_of(document, "numbered-paragraphs", max_chars=200, min_chars=0)
    held = [c for c in split if "Provided that" in c["text"] or "Explanation" in c["text"]]
    assert held and all(c["text"].startswith("1. ") for c in held)
    assert all(c["metadata"]["part_of"] for c in held)
    assert_clean(split, document, 200)


def test_every_piece_of_a_split_numbered_paragraph_starts_with_its_number():
    notice = read(GENERATED, "notice.pdf")
    long = next(p for p in paragraphs(notice) if len(p.text) > 2000)
    for max_chars in (1200, 400):
        pieces_of_5 = [
            c
            for c in chunks_of(notice, "numbered-paragraphs", max_chars=max_chars)
            if c["text"].startswith("5. ")
        ]
        m = len(pieces_of_5)
        assert m > 1
        assert [c["metadata"]["part_of"] for c in pieces_of_5] == [f"{n}/{m}" for n in range(1, m + 1)]
        assert pieces_of_5[0]["text"] == long.text[: len(pieces_of_5[0]["text"])]
        for chunk in pieces_of_5[1:]:
            body = chunk["text"][len("5. ") :]
            assert body in long.text and not long.text.startswith(body)
            assert chunk["metadata"]["chars"] <= max_chars
        assert_clean(pieces_of_5, notice, max_chars)

    # any number form: (a) and its pieces
    first = "(a) " + rate_sentences(12)
    document = pdf_document(
        [first, "(b) The second item is short but it is long enough to stand alone here."]
    )
    chunks = chunks_of(document, "numbered-paragraphs", max_chars=400, min_chars=0)
    pieces_of_a = [c for c in chunks if c["metadata"]["part_of"]]
    assert len(pieces_of_a) > 2 and all(c["text"].startswith("(a) ") for c in pieces_of_a)
    assert chunks[-1]["text"].startswith("(b) ") and not chunks[-1]["metadata"]["part_of"]
    assert all(c["metadata"]["chars"] <= 400 for c in chunks)


def test_numbered_paragraphs_have_their_section_as_parent_and_short_ones_join_the_next():
    contract = read(GENERATED, "contract.docx")
    chunks = chunks_of(contract)
    by_section = {}
    for chunk in chunks:
        by_section.setdefault(chunk["metadata"]["heading_path"], []).append(chunk)
    services = by_section["Cleaning Services Agreement › 2. The Services"]
    (both,) = services  # 2.1 and 2.2 are each under min_chars: they join, in their section only
    assert both["text"].startswith("2.1 ") and "\n\n2.2 " in both["text"]
    assert not any("2.2 " in c["text"] and "3.1 " in c["text"] for c in chunks)
    parents = [c["metadata"]["parent_id"] for c in chunks]
    assert len(set(parents)) == len(by_section) == 5  # one parent per section
    assert all(len({c["metadata"]["parent_id"] for c in group}) == 1 for group in by_section.values())
    assert all(c["metadata"]["parent_cite"].startswith("contract.docx, ") for c in chunks)

    # the text before a section's first numbered paragraph is packed as `sentences` packs it
    definitions = "Cleaning Services Agreement › 1. Definitions"
    for max_chars in (1200, 400):
        texts = {
            strategy: [
                c["text"]
                for c in chunks_of(contract, strategy, max_chars=max_chars)
                if c["metadata"]["heading_path"] == definitions
            ]
            for strategy in ("numbered-paragraphs", "sentences")
        }
        assert texts["numbered-paragraphs"] == texts["sentences"] and texts["sentences"]

    # the text before the first numbered paragraph is packed like sentences, under the same parent
    notice = read(GENERATED, "notice.pdf")
    texts = [
        "The Council gives this notice under its market powers.",
        *[p.text for p in paragraphs(notice)][1:],
    ]
    chunks = chunks_of(pdf_document(texts), "numbered-paragraphs")
    assert chunks[0]["text"].startswith(texts[0] + "\n\n1. ")  # a short preamble joins the next one
    assert len({c["metadata"]["parent_id"] for c in chunks}) == 1


def test_a_numbered_paragraphs_parent_is_its_section():
    notice = read(GENERATED, "notice.pdf")
    chunks = chunks_of(notice)
    heading = next(line for line in notice.lines() if line.text == "Notice of Temporary Market Stall Permits")
    file_id = chunks[0]["metadata"]["file_id"]
    assert {c["metadata"]["parent_id"] for c in chunks} == {
        str(uuid.uuid5(NAMESPACE, f"{file_id}|parent|section:{heading.id}"))
    }
    assert {c["metadata"]["heading_path"] for c in chunks} == {"Notice of Temporary Market Stall Permits"}
    pages = sorted({line.page for line in notice.lines()})
    assert {c["metadata"]["parent_cite"] for c in chunks} == {
        f"notice.pdf, p. {pages[0]}" if len(pages) == 1 else f"notice.pdf, pp. {pages[0]}–{pages[-1]}"
    }


# --- question-answer ----------------------------------------------------------------------------------------


def test_a_question_is_never_apart_from_its_answer():
    faq = read(GENERATED, "faq.docx")
    questions = [q.text for q, _ in shape(paragraphs(faq), faq).qa]
    assert len(questions) == 12
    for max_chars in (1200, 400):
        chunks = chunks_of(faq, "question-answer", max_chars=max_chars)
        for chunk in chunks:
            assert chunk["text"].startswith("Q.")
            (question,) = [q for q in questions if q in chunk["text"]]  # a pair never joins another pair
            assert chunk["text"].startswith(
                question + "\n\nA. " if not chunk["metadata"]["part_of"] else question
            )
            assert chunk["text"].split("\n\n")[1]  # and never stands without its answer
        assert len({c["metadata"]["parent_id"] for c in chunks}) == 12
        assert_clean(chunks, faq, max_chars)

    # a long answer is split between sentences, each piece repeating the question
    renew = [c for c in chunks_of(faq) if c["text"].startswith("Q. Can I renew my loans?\n\n")]
    assert [c["metadata"]["part_of"] for c in renew] == ["1/2", "2/2"]
    assert renew[0]["text"].startswith("Q. Can I renew my loans?\n\nA. Most items can be renewed")
    assert len({c["metadata"]["parent_id"] for c in renew}) == 1


def test_small_pairs_stay_apart_and_text_outside_pairs_is_packed_like_sentences():
    intro = "The library answers the questions it is asked most often below. " * 4
    text = (
        intro
        + "\n\nQ. Is it free?\n\nA. Yes.\n\nQ. Is it open on Sunday?\n\nA. No.\n\nQ. Can I park?\n\nA. Yes, at the back."
    )
    document = md(text)
    chunks = chunks_of(document, "question-answer")
    assert [c["text"] for c in chunks] == [
        intro.strip(),
        "Q. Is it free?\n\nA. Yes.",
        "Q. Is it open on Sunday?\n\nA. No.",
        "Q. Can I park?\n\nA. Yes, at the back.",
    ]
    parents = [c["metadata"]["parent_id"] for c in chunks]
    file_id = chunks[0]["metadata"]["file_id"]
    assert parents[0] == str(uuid.uuid5(NAMESPACE, f"{file_id}|parent|document"))
    assert len(set(parents)) == 4


# --- sections -----------------------------------------------------------------------------------------------


def test_sections_carry_their_heading_path():
    for name in ("manual.md", "manual.html"):
        manual = read(GENERATED, name)
        headings = {p.text: p.heading_path for p in paragraphs(manual) if p.kind == "heading"}
        whole = chunks_of(manual)  # each part of the manual fits in one chunk
        assert [(c["metadata"]["heading_path"], c["text"].split("\n\n")[0]) for c in whole] == [
            ("Installing Pennant", "Installing Pennant"),
            ("Making backups", "Making backups"),
            ("Getting files back", "Getting files back"),
        ]
        assert "\n\nFirst start\n\n" not in whole[0]["text"] and whole[0]["text"].endswith("\n\nFirst start")
        wide = chunks_of(
            manual, "sections", max_chars=4000
        )  # the document is not a section: still one per part
        assert [c["metadata"]["heading_path"] for c in wide] == [c["metadata"]["heading_path"] for c in whole]
        small = chunks_of(manual, "sections", max_chars=400)
        for chunk in small:
            lead = []  # the headings it starts with: those with nothing under them, then its own
            for block in chunk["text"].split("\n\n"):
                if block not in headings:
                    break
                lead.append(block)
            path = tuple(chunk["metadata"]["heading_path"].split(" › "))
            assert lead and headings[lead[-1]][: len(path)] == path  # it reads on its own
        schedule = next(c for c in small if c["text"].startswith("Setting a schedule\n\n"))
        assert schedule["metadata"]["heading_path"] == "Making backups › Setting a schedule"
        assert schedule["metadata"]["heading"] == "Setting a schedule"
        assert schedule["embedding_text"].startswith(f"{manual.title} > Setting a schedule\n")
        assert [c["text"] for c in chunks_of(read(GENERATED, "manual.md"), "sections", max_chars=400)] == [
            c["text"] for c in small
        ]


def test_a_long_section_is_split_between_paragraphs_then_sentences_each_piece_under_its_heading():
    body = "\n\n".join(rate_sentences(4) for _ in range(5)) + "\n\n" + rate_sentences(30)
    text = (
        "# Rates\n\n"
        + body
        + "\n\n# Fees\n\nThe fees are set each year by the council and published in spring."
    )
    chunks = chunks_of_md(text, "sections")
    rates = [c for c in chunks if c["metadata"]["heading_path"] == "Rates"]
    m = len(rates)
    assert m > 2 and all(c["text"].startswith("Rates\n\nStall ") for c in rates)
    assert [c["metadata"]["part_of"] for c in rates] == [f"{n}/{m}" for n in range(1, m + 1)]
    assert len({c["metadata"]["parent_id"] for c in rates}) == 1
    assert_clean(chunks, md(text), 1200)
    assert chunks[-1]["text"] == "Fees\n\nThe fees are set each year by the council and published in spring."


def test_a_heading_with_nothing_under_it_joins_the_next_section():
    """Review Focus 4: a run of headings, and a section under min_chars, join the next section under
    the same parent; the heading stays in the heading path."""
    fourth = "The fourth section says what a stall holder must do before the market opens. " * 4
    fifth = rate_sentences(14)
    text = f"# Part II\n\n## Section 4\n\n{fourth}\n\n## Section 5\n\n{fifth}"
    chunks = chunks_of_md(text, "sections")
    assert [c["metadata"]["heading_path"] for c in chunks] == ["Part II › Section 4", "Part II › Section 5"]
    assert chunks[0]["text"] == f"Part II\n\nSection 4\n\n{fourth.strip()}"
    assert all(c["metadata"]["chars"] >= 200 for c in chunks)

    # the heading still leads into the next section when that one is split
    long = chunks_of_md(f"# Part II\n\n## Section 4\n\n{rate_sentences(30)}", "sections")
    assert long[0]["text"].startswith("Part II\n\nSection 4\n\nStall 0 ")
    assert all(c["text"].startswith(("Part II\n\nSection 4\n\n", "Section 4\n\n")) for c in long)
    assert {c["metadata"]["heading_path"] for c in long} == {"Part II › Section 4"}
    assert len(long) > 1 and all(c["metadata"]["chars"] <= 1200 for c in long)

    # a short section joins the next one under the same parent
    joined = chunks_of_md(
        f"# A\n\n## A1\n\nShort.\n\n## A2\n\n{fourth}\n\n## A3\n\n{fifth}\n\n# B\n\n{fourth}", "sections"
    )
    assert joined[0]["text"].startswith("A\n\nA1\n\nShort.\n\nA2\n\nThe fourth section")
    assert joined[0]["metadata"]["heading_path"] == "A › A1"
    assert all(c["metadata"]["chars"] >= 200 for c in joined)

    # a title with nothing under it, before the chapters at its level, leads into the first of them,
    # even one that fits a chunk alone but not with the title (R17 a: it is split to make room)
    chapter = rate_sentences(16) + " Every stall in the market pays its rate on the first day of each month"
    chapter += " and keeps the receipt it is given at the desk."
    assert len(f"Chapter 1\n\n{chapter}") <= 1200 < len(f"Handbook\n\nChapter 1\n\n{chapter}")
    titled = chunks_of_md(f"# Handbook\n\n# Chapter 1\n\n{chapter}\n\n# Chapter 2\n\n{fourth}", "sections")
    assert titled[0]["text"].startswith("Handbook\n\nChapter 1\n\nStall 0 ")
    assert [c["metadata"]["heading_path"] for c in titled] == ["Chapter 1", "Chapter 1", "Chapter 2"]
    assert all(200 <= c["metadata"]["chars"] <= 1200 for c in titled)

    # manual.md's "First start" has nothing under it and no section after it in its part: it leads the
    # next piece, whatever its parent (R22), and is no tiny chunk
    manual = read(GENERATED, "manual.md")
    small = chunks_of(manual, "sections", max_chars=400)
    (holder,) = [c for c in small if "First start" in c["text"]]
    assert holder["text"].startswith("First start\n\nMaking backups\n\n")
    assert holder["metadata"]["heading_path"] == "Making backups"
    unjoined = chunks_of(manual, "sections", max_chars=300, min_chars=0)  # even with no joining
    assert [c["text"] for c in unjoined if "First start" in c["text"]] != ["First start"]

    # an empty last subsection after a split one leads the next piece, not the split one's last piece,
    # which keeps its parent and its part_of
    text = f"# Part 1\n\n{fourth}\n\n## Rates\n\n{rate_sentences(25)}\n\n## Empty\n\n# Part 2\n\n{fourth}"
    chunks = chunks_of_md(text, "sections")
    rates = [c for c in chunks if c["metadata"]["heading_path"] == "Part 1 › Rates"]
    assert [c["metadata"]["part_of"] for c in rates] == ["1/2", "2/2"]
    assert (
        not rates[-1]["text"].endswith("\n\nEmpty") and len({c["metadata"]["parent_id"] for c in rates}) == 1
    )
    assert chunks[-1]["text"].startswith("Empty\n\nPart 2\n\n")
    assert chunks[-1]["metadata"]["heading_path"] == "Part 2"
    assert all(c["metadata"]["chars"] >= 200 for c in chunks)


def test_a_joined_section_keeps_the_heading_path_of_the_heading_it_starts_with():
    body = "The second chapter says what a stall holder must do before the market opens. " * 4
    # an empty heading at the end goes at the end of the section before it, which keeps its path
    end = chunks_of_md(
        f"# Chapter 1\n\n{rate_sentences(30)}\n\n# Chapter 2\n\n{body}\n\n# Appendix", "sections"
    )
    assert end[-1]["text"].startswith("Chapter 2\n\n") and end[-1]["text"].endswith("\n\nAppendix")
    assert (end[-1]["metadata"]["heading_path"], end[-1]["metadata"]["heading"]) == ("Chapter 2", "Chapter 2")
    # text before the first heading never joins a section: a heading starts a new chunk, as in sentences
    first = chunks_of_md(
        f"Read this first.\n\n# Chapter 1\n\n{body}\n\n# Chapter 2\n\n{rate_sentences(20)}", "sections"
    )
    assert first[0]["text"] == "Read this first." and first[0]["metadata"]["heading_path"] == ""
    assert (
        first[1]["text"].startswith("Chapter 1\n\n") and first[1]["metadata"]["heading_path"] == "Chapter 1"
    )
    # a short top-level section joins the next one, and keeps its own heading path
    short = chunks_of_md(
        f"# Chapter 1\n\n{rate_sentences(30)}\n\n# Chapter 2\n\nShort.\n\n# Chapter 3\n\n{body}", "sections"
    )
    assert short[-1]["text"].startswith("Chapter 2\n\nShort.\n\nChapter 3\n\n")
    assert (short[-1]["metadata"]["heading_path"], short[-1]["metadata"]["heading"]) == (
        "Chapter 2",
        "Chapter 2",
    )


def test_a_heading_or_a_question_is_never_a_chunk_alone_before_a_table():
    body = "The second chapter says what a stall holder must do before the market opens. " * 4
    readme = read(DEMO, "readme.md")
    headings = {p.text for p in paragraphs(readme) if p.kind == "heading"}
    for max_chars in (1200, 600, 400):
        chunks = chunks_of(readme, "sections", max_chars=max_chars)
        assert not [c for c in chunks if c["text"] in headings]
        filing = [
            c for c in chunks if c["metadata"]["heading"] == "Filing" and c["metadata"]["kind"] == "text"
        ]
        assert filing and filing[0]["text"].startswith("Filing\n\n")

    # a section that holds only a table: its heading is the table chunk's first line, and is cited
    document = md(
        f"# Intro\n\n{body}\n\n# Schedule 2\n\n| Item | Fee |\n|---|---|\n| Stall | 22 |\n\n# Notes\n\n{body}"
    )
    chunks = chunks_of(document, "sections")
    (table,) = [c for c in chunks if c["metadata"]["kind"] == "table"]
    assert table["text"] == "Schedule 2\n\n| Item | Fee |\n| --- | --- |\n| Stall | 22 |"
    heading = next(line for line in document.lines() if line.text == "Schedule 2")
    assert table["metadata"]["cite"].startswith(f"notes.md, lines {heading.anchor.lines[0]}")
    assert table["metadata"]["heading_path"] == "Schedule 2"

    # a question before the table that answers it leads the text after the table
    text = f"Q. What are the fees?\n\n| Item | Fee |\n|---|---|\n| Stall | 22 |\n\nA. {body}\n\nQ. Is it open?\n\nA. Yes."
    chunks = chunks_of_md(text, "question-answer")
    assert [c["metadata"]["kind"] for c in chunks] == ["table", "text", "text"]
    assert chunks[1]["text"].startswith("Q. What are the fees?\n\nA. The second chapter")
    assert chunks[0]["metadata"]["parent_id"] == chunks[1]["metadata"]["parent_id"]


LONG_QUESTION = (
    "Q. Can a stall holder who has held a permit for more than two trading periods ask for a pitch"
    " nearer to the east gate when one falls free during the year, and who decides between two such holders?"
)


def test_a_long_question_is_repeated_on_every_piece_when_a_sentence_fits_beside_it():
    assert 150 <= len(LONG_QUESTION) <= 250
    text = f"{LONG_QUESTION}\n\nA. " + rate_sentences(9)
    for max_chars in (300, 400):
        document = md(text)
        chunks = chunks_of(document, "question-answer", max_chars=max_chars, min_chars=100)
        assert len(chunks) > 2 and all(c["text"].startswith(LONG_QUESTION + "\n\n") for c in chunks)
        assert chunks[0]["text"].startswith(LONG_QUESTION + "\n\nA. Stall 0 ")
        assert all(c["metadata"]["chars"] <= max_chars for c in chunks)
        assert_clean(chunks, document, max_chars)


def test_a_question_that_leaves_no_room_for_a_sentence_still_leads_its_answer():
    # one sentence of the answer fits in max_chars but not beside the question: the question is not
    # repeated (that sentence would be cut), but it leads the first piece, cut to the room it leaves
    wide = "Every holder of a pitch on the square " + "and its lanes " * 13 + "pays the same rate."
    assert 300 - len(LONG_QUESTION) - 2 < len(wide) <= 300
    text = f"{LONG_QUESTION}\n\nA. Yes. The officer decides. {wide} " + rate_sentences(3)
    document = md(text)
    chunks = chunks_of(document, "question-answer", max_chars=300, min_chars=100)
    assert chunks[0]["text"].startswith(LONG_QUESTION + "\n\nA. Yes. The officer decides.")
    assert not [c for c in chunks if c["text"] == LONG_QUESTION]
    assert any(wide in c["text"] for c in chunks)  # whole
    assert all(c["metadata"]["chars"] <= 300 for c in chunks)
    assert_clean(chunks, document, 300)

    # when not even the answer's first sentence fits beside it, the first piece holds both and runs
    # over max_chars, rather than leave the question alone
    first = "A. The market officer decides, after hearing both of the holders at the next market day."
    text = f"{LONG_QUESTION}\n\n{first} " + rate_sentences(4)
    chunks = chunks_of_md(text, "question-answer", max_chars=250, min_chars=100)
    assert chunks[0]["text"] == f"{LONG_QUESTION}\n\n{first}"
    assert all(c["metadata"]["chars"] <= 250 for c in chunks[1:])


def test_a_number_is_not_repeated_when_its_room_would_cut_a_sentence():
    wide = "The " + "long " * 58 + "end."
    assert len(wide) == 298
    document = pdf_document(
        [f"(a) Short first. {wide} Short last one here.", "(b) The second item stands alone here."]
    )
    chunks = chunks_of(document, "numbered-paragraphs", max_chars=300, min_chars=0)
    assert any(c["text"].endswith(wide) or wide in c["text"] for c in chunks)
    assert all("chunk.long-sentence" not in c["metadata"]["rules"] for c in chunks)
    assert_clean(chunks, document, 300)


# --- fix round 2: the anchor per piece; no answerless or heading-only chunks --------------------------------

WIDE_ANSWER = (
    "Alpha one two. Beta " + "word " * 22 + "end. Gamma three four."
)  # 152 characters; "Beta ..." is 119


def question_of(words):
    return "Q. " + " ".join(["why"] * words) + "?"


def assert_anchor_per_piece(chunks, anchor, max_chars, wide_start):
    """Every piece starts with the anchor, but those that are a sentence too wide to sit beside it."""
    bare = [c for c in chunks if not c["text"].startswith(anchor + "\n\n")]
    assert bare, "the repro has a sentence too wide to sit beside the anchor"
    for chunk in bare:
        assert chunk["text"].startswith(wide_start), chunk["text"][:60]
        assert len(anchor) + 2 + len(chunk["text"]) > max_chars  # the anchor could not fit there
    for chunk in chunks:
        assert chunk["metadata"]["chars"] <= max_chars, chunk["text"][:60]
    return bare


@pytest.mark.parametrize("words", [49, 61])  # questions of 199 and 247 characters
def test_the_question_is_repeated_on_every_piece_it_fits_beside_though_one_sentence_is_too_wide(words):
    question = question_of(words)
    assert 190 <= len(question) <= 250
    document = md(f"{question}\n\n{WIDE_ANSWER}\n\n{WIDE_ANSWER}\n\n{WIDE_ANSWER}\n")
    chunks = chunks_of(document, "question-answer", max_chars=300, min_chars=0)
    bare = assert_anchor_per_piece(chunks, question, 300, "Beta word")
    assert len(bare) == 3 and len(chunks) > 6
    assert chunks[0]["text"].startswith(question + "\n\nAlpha one two.")
    assert_clean(chunks, document, 300)


def test_a_heading_is_repeated_on_every_piece_it_fits_beside_though_one_sentence_is_too_wide():
    heading = "Heading " + "word " * 43 + "end"
    assert 220 <= len(heading) <= 230
    document = md(f"# {heading}\n\n{WIDE_ANSWER}\n\n{WIDE_ANSWER}\n\n{WIDE_ANSWER}\n")
    chunks = chunks_of(document, "sections", max_chars=300, min_chars=0)
    bare = assert_anchor_per_piece(chunks, heading, 300, "Beta word")
    assert len(bare) == 3 and len(chunks) > 6
    assert_clean(chunks, document, 300)


def test_a_number_is_repeated_on_every_piece_it_fits_beside_though_one_sentence_is_too_wide():
    wide = "The " + "long " * 58 + "end."
    assert len(wide) == 298
    document = pdf_document(
        [
            f"(a) Short first. {wide} Short last one here. Then one more. And yet one more.",
            "(b) The second item.",
        ]
    )
    chunks = chunks_of(document, "numbered-paragraphs", max_chars=300, min_chars=0)
    unit = [c for c in chunks if "(b)" not in c["text"]]
    assert [c["text"] for c in unit if wide in c["text"]] == [wide]  # whole, alone, without the number
    assert all(c["text"].startswith("(a)") for c in unit if wide not in c["text"])
    assert len(unit) == 3
    assert all("chunk.long-sentence" not in c["metadata"]["rules"] for c in chunks)
    assert_clean(chunks, document, 300)


PAIRS = "\n\nQ. Second thing?\n\nA. Yes it is so.\n\nQ. Third one?\n\nA. No it is not so.\n"


def test_a_question_followed_only_by_a_table_or_a_figure_leads_that_piece():
    chunks = chunks_of_md(
        "Q. What are the fees?\n\n| a | b |\n|---|---|\n| 1 | 2 |" + PAIRS, "question-answer"
    )
    assert [c["metadata"]["kind"] for c in chunks] == ["table", "text", "text"]
    assert chunks[0]["text"] == "Q. What are the fees?\n\n| a | b |\n| --- | --- |\n| 1 | 2 |"
    assert chunks[1]["text"] == "Q. Second thing?\n\nA. Yes it is so."

    chunks = chunks_of_md(
        "Q. What are the fees?\n\n![diagram of the flow](logo.png)" + PAIRS, "question-answer"
    )
    assert [c["metadata"]["kind"] for c in chunks] == ["image", "text", "text"]
    assert chunks[0]["text"] == "Q. What are the fees?\n\ndiagram of the flow"
    assert not [c for c in chunks if c["text"] == "Q. What are the fees?"]

    # a question followed directly by another question is a short piece of its own
    chunks = chunks_of_md("Q. What is it?\n\nQ. Second thing?\n\nA. Yes it is so.\n", "question-answer")
    assert [c["text"] for c in chunks] == ["Q. What is it?", "Q. Second thing?\n\nA. Yes it is so."]


def test_a_question_before_a_wide_table_leads_its_first_group():
    rows = "\n".join(f"| item {i} | " + "x" * 40 + " |" for i in range(12))
    text = f"Q. What are the fees?\n\n| a | b |\n|---|---|\n{rows}\n\nQ. Next?\n\nA. Yes it is so.\n"
    chunks = chunks_of_md(text, "question-answer", max_chars=300, min_chars=100)
    assert chunks[0]["metadata"]["kind"] == "table" and chunks[0]["text"].startswith(
        "Q. What are the fees?\n\n| a"
    )
    assert [c["metadata"]["kind"] for c in chunks] == ["table"] * 3 + ["text"]
    assert not [c for c in chunks if c["text"] == "Q. What are the fees?"]
    assert all(c["metadata"]["chars"] <= 300 for c in chunks)
    assert chunks[0]["metadata"]["parent_id"] == chunks[1]["metadata"]["parent_id"]


SENTENCES_OF_40 = " ".join(f"Sentence number {i} is here and has some text." for i in range(12))


def headings_alone(chunks, document):
    headings = {p.text for p in paragraphs(document) if p.kind == "heading"}
    return [c["text"] for c in chunks if set(c["text"].split("\n\n")) <= headings]


def test_a_heading_with_nothing_under_it_leads_the_next_piece_whatever_its_parent():
    # after a figure, in another parent scope than what follows
    document = md(
        f"# A\n\nOne.\n\n![diagram of the flow](logo.png)\n\n## Notes\n\n# C\n\n{SENTENCES_OF_40}\n"
    )
    chunks = chunks_of(document, "sections", max_chars=300, min_chars=0)
    assert not headings_alone(chunks, document)
    assert [c["metadata"]["kind"] for c in chunks[:2]] == ["text", "image"]
    assert chunks[2]["text"].startswith("Notes\n\nC\n\nSentence number 0 ")
    assert all(c["text"].startswith("C\n\nSentence") for c in chunks[3:])
    assert all(c["metadata"]["chars"] <= 300 for c in chunks)
    assert_clean(chunks, document, 300)

    # after a table; the next section is short
    document = md("# A\n\nText one.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n## B\n\n# C\n\nMore text.\n")
    chunks = chunks_of(document, "sections", max_chars=1200, min_chars=0)
    assert [c["text"] for c in chunks] == [
        "A\n\nText one.",
        "| a | b |\n| --- | --- |\n| 1 | 2 |",
        "B\n\nC\n\nMore text.",
    ]
    assert chunks[2]["metadata"]["heading_path"] == "C"


def test_a_heading_with_nothing_under_it_leads_a_table_or_a_figure_and_may_overrun_it():
    text = (
        "# A\n\nText one.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n## B\n\n"
        "# C\n\n| c | d |\n|---|---|\n| 3 | 4 |\n\n## E\n\n# D\n\n![a flow](logo.png)\n"
    )
    document = md(text)
    chunks = chunks_of(document, "sections", max_chars=1200, min_chars=0)
    assert not headings_alone(chunks, document)
    assert [c["metadata"]["kind"] for c in chunks] == ["text", "table", "table", "image"]
    assert chunks[2]["text"] == "B\n\nC\n\n| c | d |\n| --- | --- |\n| 3 | 4 |"
    assert chunks[3]["text"] == "E\n\nD\n\na flow"
    # the heading is cited with the piece, and may take it past max_chars by its own length
    chunks = chunks_of(document, "sections", max_chars=200, min_chars=0)
    assert [c["metadata"]["kind"] for c in chunks] == ["text", "table", "table", "image"]
    assert chunks[2]["text"].startswith("B\n\nC\n\n| c | d |")


def test_a_heading_at_the_end_trails_the_piece_before_it():
    chunks = chunks_of_md("Read this first.\n\n# Appendix\n", "sections", max_chars=200, min_chars=0)
    assert [c["text"] for c in chunks] == ["Read this first.\n\nAppendix"]

    # a table's or a figure's piece takes it as its last line, over max_chars if need be
    chunks = chunks_of_md(
        "# A\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n## Last\n", "sections", max_chars=200, min_chars=0
    )
    assert [c["metadata"]["kind"] for c in chunks] == ["table"]
    assert chunks[0]["text"] == "A\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n\nLast"

    # a text piece that is full: the heading is added to it all the same, over max_chars (R23)
    full = "First sentence of it here. " + "Another one of them. " * 3 + "Last one of the text."
    document = md(f"# A\n\n{full}\n\n## Last\n")
    chunks = chunks_of(document, "sections", max_chars=len(full) + 4, min_chars=0)
    assert [c["text"] for c in chunks] == [f"A\n\n{full}\n\nLast"]
    assert chunks[0]["metadata"]["part_of"] == ""
    assert not headings_alone(chunks, document)

    # nothing else in the document: the headings are the one chunk
    assert [c["text"] for c in chunks_of_md("# A\n\n## B\n", "sections")] == ["A\n\nB"]


def test_headings_with_only_headings_under_them_and_a_heading_wider_than_max_chars_are_never_alone():
    # a heading and its empty subsection, at the end after a table: both trail it
    document = md("Word.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n# Pays\n\n## Beta\n")
    chunks = chunks_of(document, "sections", max_chars=300, min_chars=0)
    assert [c["metadata"]["kind"] for c in chunks] == ["text", "table"]
    assert chunks[1]["text"].endswith("| 1 | 2 |\n\nPays\n\nBeta")

    # two headings that leave no room for a sentence beside them lead the first piece, over max_chars,
    # with one sentence (R25): the others are in the next piece, under the anchor
    long = " ".join(["word"] * 40)
    sentence = "Stall pays the rate. " * 3
    document = md(f"# H1 {long}\n\n## H2 {long}\n\n{sentence}\n")
    chunks = chunks_of(document, "sections", max_chars=300, min_chars=0)
    assert [c["text"] for c in chunks] == [
        f"H1 {long}\n\nH2 {long}\n\nStall pays the rate.",
        f"H2 {long}\n\nStall pays the rate. Stall pays the rate.",
    ]


# --- fix round 3: trailing headings stay on the last piece; per-piece room; linear question parents --------


def paragraph_of(size, tag="P"):
    """A body paragraph of exactly `size` characters: one sentence of words."""
    text = f"{tag} " + " ".join(["word"] * 100)
    return text[: size - 1].rstrip() + "."


def test_trailing_headings_that_do_not_fit_stay_on_the_last_piece_over_max_chars():
    body = " ".join(["word"] * 56) + "."  # 280 characters
    # after a heading's text piece (R23): no new piece, no piece over max_chars but the last
    document = md(f"# A\n\n{body}\n\n## Sub\n\n# Z hd hd hd hd hd hd hd\n")
    chunks = chunks_of(document, "sections", max_chars=300, min_chars=0)
    assert [c["text"] for c in chunks] == [f"A\n\n{body}\n\nSub\n\nZ hd hd hd hd hd hd hd"]
    assert not headings_alone(chunks, document)

    chunks = chunks_of_md(
        f"# A\n\n{body}\n\n# Z hd hd hd hd hd hd hd\n", "sections", max_chars=300, min_chars=0
    )
    assert [c["text"] for c in chunks] == [f"A\n\n{body}\n\nZ hd hd hd hd hd hd hd"]

    # a last piece that is one sentence: its heading is added to it, it is not repeated in a new piece
    s = "The taxpayer shall file the annual return with the revenue office on or before the due date "
    s += "and ".join(["pay "] * 12) + "in full."
    chunks = chunks_of_md(s + "\n\n# Appendix\n", "sections", max_chars=195, min_chars=0)
    assert [c["text"] for c in chunks] == [s + "\n\nAppendix"]
    assert chunks[0]["metadata"]["part_of"] == ""


def test_trailing_headings_after_a_piece_that_ends_with_a_heading_are_not_a_heading_only_piece():
    text = (
        "# H7 hd\n\n"
        + "\n\n".join(paragraph_of(90, tag) for tag in "XYZ")
        + "\n\n## H8 hd\n\n# H7 hd hd hd hd hd\n"
    )
    document = md(text)
    chunks = chunks_of(document, "sections", max_chars=300, min_chars=0)
    assert len(chunks) == 1
    assert chunks[0]["text"].endswith("\n\nH8 hd\n\nH7 hd hd hd hd hd")
    assert not headings_alone(chunks, document)
    assert chunks[0]["text"].count("H8 hd") == 1


SENTENCES_OF_205 = " ".join(f"Sentence {i} " + "word " * 38 + "end." for i in range(1, 6))
PART_II = (
    "# Part II Obligations of the taxpayer under the act\n\n## Chapter 3 Filing of returns and payment\n\n"
    "### 3.1 Returns\n\n"
)


def test_the_room_on_a_later_piece_counts_only_the_anchor_repeated_on_it():
    document = md(PART_II + SENTENCES_OF_205)
    chunks = chunks_of(document, "sections", max_chars=300, min_chars=0)
    assert len(chunks) == 5
    # the first piece has all the headings in front of its sentence (too wide to sit beside them)
    assert chunks[0]["text"].startswith(
        "Part II Obligations of the taxpayer under the act\n\nChapter 3 Filing"
    )
    # every later piece repeats the anchor alone: it fits beside each 205-character sentence
    for n, chunk in enumerate(chunks[1:], 2):
        assert chunk["text"].startswith(f"3.1 Returns\n\nSentence {n} "), chunk["text"][:40]
        assert chunk["metadata"]["chars"] <= 300
    assert_clean(chunks[1:], document, 300)

    # sentences that fit beside the carried headings give a first piece within max_chars, and the
    # later pieces take more than it does: their room is the anchor's alone
    many = " ".join(f"Sentence {i} " + "word " * 14 + "end." for i in range(1, 11))  # 90 characters each
    chunks = chunks_of_md(PART_II + many, "sections", max_chars=300, min_chars=0)
    assert all(c["metadata"]["chars"] <= 300 for c in chunks)
    assert all(c["text"].startswith("3.1 Returns\n\n") for c in chunks[1:])
    counts = [c["text"].count("Sentence ") for c in chunks]
    assert counts[0] == 2 and all(count == 3 for count in counts[1:-1])


def test_a_first_sentence_too_wide_beside_the_carried_headings_overruns_by_that_sentence_only():
    carried = (
        "#### H435 payer refund audit income\n\n### H327 penalty refund notice return period relief\n\n"
        "#### H977 period notice\n\n"
    )
    first = "Aa " + " ".join(["tax"] * 27) + "."
    second = "Bb " + " ".join(["tax"] * 4) + "."
    third = "Cc " + " ".join(["tax"] * 4) + "."
    document = md(carried + " ".join([first, second, third]))
    chunks = chunks_of(document, "sections", max_chars=200, min_chars=0)
    heads = "H435 payer refund audit income\n\nH327 penalty refund notice return period relief\n\nH977 period notice"
    # the first piece is the carried headings and the first sentence, and nothing else
    assert chunks[0]["text"] == heads + "\n\n" + first
    assert len(chunks) >= 2
    for chunk in chunks[1:]:
        assert chunk["metadata"]["chars"] <= 200
        assert chunk["text"].startswith("H977 period notice\n\n")
    rest = " ".join(c["text"] for c in chunks[1:])
    assert second in rest and third in rest and first not in rest
    assert_clean(chunks[1:], document, 200)

    # five 205-character sentences under three carried headings, max 300: the same shape
    chunks = chunks_of(md(PART_II + SENTENCES_OF_205), "sections", max_chars=300, min_chars=0)
    assert chunks[0]["text"].count("Sentence ") == 1
    assert chunks[0]["text"].endswith("end.") and chunks[0]["text"].count("end.") == 1
    for chunk in chunks[1:]:
        assert chunk["metadata"]["chars"] <= 300
        assert chunk["text"].startswith("3.1 Returns\n\nSentence ")
        assert chunk["text"].count("Sentence ") == 1


def _tax(n):
    return " ".join(["tax"] * n)


def _sentence(name, n):
    return f"{name} {_tax(n)}."


def assert_first_piece_is_the_lead_and_one_sentence(text, strategy, max_chars, min_chars, lead, first, rest):
    """The first chunk is exactly `lead` and `first`; every later chunk is at most `max_chars` and starts
    with the anchor (the last block of `lead`) where that fits; each of `rest` is in the later chunks
    once, whole, and `first` is in the first chunk only."""
    document = md(text)
    chunks = chunks_of(document, strategy, max_chars=max_chars, min_chars=min_chars)
    assert chunks[0]["text"] == lead + first, chunks[0]["text"]
    anchor = lead.rstrip().split("\n\n")[-1]
    for chunk in chunks[1:]:
        if "section" not in first:  # a sentence that holds a reference may run half over (assert_clean)
            assert chunk["metadata"]["chars"] <= max_chars, chunk["text"]
        if len(anchor) + 2 + max(map(len, rest)) <= max_chars:
            assert chunk["text"].startswith(anchor + "\n\n"), chunk["text"]
    later = "\n".join(chunk["text"] for chunk in chunks[1:])
    assert first not in later
    for sentence in rest:  # a piece starts with the last sentence of the one before (`cuts`): twice at most
        assert 1 <= later.count(sentence) <= 2, sentence
        assert all(chunk["text"].count(sentence) <= 1 for chunk in chunks), sentence
    assert_clean(chunks[1:], document, max_chars)
    return chunks


FOUR = [_sentence(name, 8) for name in ("Aa", "Bb", "Cc", "Dd")]


def test_a_first_piece_that_cannot_hold_its_first_sentence_beside_long_carried_headings_is_the_lead_and_it():
    # the issue's repro: two carried headings as long as the later room, then a short anchor
    h1, h2 = "H1 " + _tax(40), "H2 " + _tax(40)
    text = f"# {h1}\n\n## {h2}\n\n### H3 tax tax tax\n\n" + " ".join(FOUR) + "\n"
    lead = f"{h1}\n\n{h2}\n\nH3 tax tax tax\n\n"
    assert_first_piece_is_the_lead_and_one_sentence(text, "sections", 200, 0, lead, FOUR[0], FOUR[1:])


@pytest.mark.parametrize("count", [2, 3, 4, 5])
@pytest.mark.parametrize("size", [30, 45])
@pytest.mark.parametrize("cited", [False, True])
def test_two_to_five_long_carried_headings_leave_the_first_piece_the_lead_and_one_sentence(
    count, size, cited
):
    # with `cited`, each sentence holds a reference: a first sentence of that kind takes no second one
    sentences_ = [s.replace(" tax.", " section 80C.") for s in FOUR] if cited else FOUR
    heads = [f"H{i} " + _tax(size) for i in range(1, count + 1)]
    text = "".join(f"{'#' * i} {h}\n\n" for i, h in enumerate(heads, 1)) + " ".join(sentences_) + "\n"
    lead = "".join(f"{h}\n\n" for h in heads)
    assert_first_piece_is_the_lead_and_one_sentence(
        text, "sections", 200, 0, lead, sentences_[0], sentences_[1:]
    )


@pytest.mark.parametrize("variant", ["issue", "spaced-heading"])
def test_a_protected_reference_first_sentence_does_not_take_a_second_sentence_in_the_first_piece(variant):
    first = "Aa " + "tax " * 40 + " section 80C."
    second = "Bb " + "tax " * 17 + " section 143(1)."
    head = "# H1 tax\n\n## H2 " + "tax " * 20 + "\n\n### H3 tax tax\n\n"
    if variant != "issue":
        head = "# H1 tax tax tax tax tax\n\n## H2 " + _tax(22) + "\n\n### H3 tax tax\n\n"
        first, second = "Aa " + _tax(41) + " section 80C.", "Bb " + _tax(17) + " section 143(1)."
    chunks = chunks_of(md(head + first + " " + second), "sections", max_chars=200, min_chars=0)
    assert len(chunks) == 2
    assert chunks[0]["text"].startswith("H1 tax")
    assert chunks[0]["text"].endswith("section 80C.")
    assert "Bb" not in chunks[0]["text"]
    assert chunks[1]["text"].startswith("H3 tax tax\n\nBb ")
    assert chunks[1]["text"].endswith("section 143(1).")
    assert chunks[1]["metadata"]["chars"] <= 200


@pytest.mark.parametrize("least", [100, 200])
def test_short_paragraphs_do_not_join_ahead_of_the_first_sentence_beside_long_carried_headings(least):
    h1, h2 = "H1 " + _tax(40), "H2 " + _tax(40)
    short = "Sh tax tax."
    text = f"# {h1}\n\n## {h2}\n\n### H3 tax tax tax\n\n{short}\n\n" + " ".join(FOUR) + "\n"
    lead = f"{h1}\n\n{h2}\n\nH3 tax tax tax\n\n"
    assert_first_piece_is_the_lead_and_one_sentence(text, "sections", 200, least, lead, short, FOUR)


@pytest.mark.parametrize("least", [100, 200])
def test_two_short_paragraphs_ahead_of_a_long_one_under_long_headings_keep_the_first_piece_to_one(least):
    h1, h2 = "H1 " + _tax(45), "H2 " + _tax(45)
    text = f"# {h1}\n\n## {h2}\n\nSh tax.\n\nSi tax.\n\n" + " ".join(FOUR) + "\n"
    chunks = chunks_of(md(text), "sections", max_chars=200, min_chars=least)
    assert chunks[0]["text"] == f"{h1}\n\n{h2}\n\nSh tax."
    for chunk in chunks[1:]:
        assert chunk["metadata"]["chars"] <= 200
    body = "\n".join(chunk["text"] for chunk in chunks[1:])
    for sentence in ["Si tax.", *FOUR]:
        assert 1 <= body.count(sentence) <= 2


def test_a_long_question_leads_the_first_piece_with_one_sentence_of_its_answer():
    question = "Q. " + _tax(30) + "?"  # 100 characters: a later piece has 98 beside it
    answer = [_sentence(name, 24) for name in ("Aa", "Bb", "Cc")]  # 103 characters each
    document = md(question + "\n\n" + " ".join(answer) + "\n")
    chunks = chunks_of(document, "question-answer", max_chars=200, min_chars=0)
    assert chunks[0]["text"] == question + "\n\n" + answer[0]
    for chunk in chunks[1:]:
        assert chunk["metadata"]["chars"] <= 200
    body = "\n".join(chunk["text"] for chunk in chunks[1:])
    assert body.count("Bb ") == 1 and body.count("Cc ") == 1 and "Aa " not in body
    assert_clean(chunks[1:], document, 200)


def test_a_numbered_paragraph_after_long_headings_loses_no_sentence():
    h1, h2 = "H1 " + _tax(45), "H2 " + _tax(45)
    text = f"# {h1}\n\n## {h2}\n\n1. " + " ".join(FOUR) + "\n\n2. " + _tax(5) + ".\n"
    document = md(text)
    chunks = chunks_of(document, "numbered-paragraphs", max_chars=200, min_chars=0)
    joined = "\n".join(chunk["text"] for chunk in chunks)
    for sentence in FOUR:
        assert joined.count(sentence) >= 1
    assert_clean(chunks, document, 200)


@pytest.mark.timing
def test_a_unit_of_question_then_table_pairs_is_chunked_in_linear_time(monkeypatch):
    import time

    from ragnaroq.model import Document

    def faq(n):
        return md(
            "".join(
                "Q. " + ("why " * 46).strip() + f" {i}?\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
                for i in range(n)
            )
        )

    scanned = []
    lines = Document.lines

    def counting(self):
        for line in lines(self):
            scanned.append(1)
            yield line

    monkeypatch.setattr(Document, "lines", counting)
    work = {}
    for n in (1000, 4000):
        document = faq(n)
        scanned.clear()
        start = time.perf_counter()
        chunks_of(document, "question-answer", max_chars=300, min_chars=100)
        work[n] = len(scanned), time.perf_counter() - start
    # the lines read grow with the document, not with its square
    assert work[4000][0] <= 5 * work[1000][0], work
    # and the time grows with the document: 4 times the pairs take 4 to 5 times as long (quadratic: 16)
    monkeypatch.undo()
    small, _ = timed(lambda: faq(500), "question-answer", best=3, max_chars=300, min_chars=100)
    big, _ = timed(lambda: faq(2000), "question-answer", best=3, max_chars=300, min_chars=100)
    assert big / small < 9, (small, big)


# --- Task 14: table-rows, slides, records, and what every strategy adds --------------------------------

from ragnaroq.anchors import PptxAnchor, XlsxAnchor  # noqa: E402
from ragnaroq.model import Cell, Table  # noqa: E402

PY_SOURCES = ROOT / "src" / "ragnaroq"


def default_chunks(name):
    document = read(GENERATED, name)
    return to_chunks(document, Config(), path=name), document


def of_kind(chunks, kind):
    return [c for c in chunks if c["metadata"]["kind"] == kind]


def file_id(path):
    return str(uuid.uuid5(NAMESPACE, path))


def chunk_id(path, document, what):
    return str(uuid.uuid5(NAMESPACE, f"{file_id(path)}|{document.source.sha256}|{what}"))


def test_every_strategy_is_registered_and_an_unknown_name_is_refused():
    assert set(STRATEGY_FUNCTIONS) == set(STRATEGIES)  # R4: no fallback to sentences any more
    document = read(GENERATED, "essay.md")
    for name in STRATEGIES:
        (first, *_) = chunks_of(document, name)
        assert first["metadata"]["strategy"] == name
    from ragnaroq.chunking.strategies import strategy_of

    with pytest.raises(ValueError, match="paragraphs"):
        strategy_of("paragraphs")


def test_table_chunks_keep_the_grid_text_and_embed_labelled_cells():
    chunks, document = default_chunks("rates.xlsx")
    tables = of_kind(chunks, "table")
    assert len(tables) > 10 and {c["metadata"]["strategy"] for c in chunks} == {"table-rows"}
    header = "| Code | Product | Length | Depot | Price per piece |\n| --- | --- | --- | --- | --- |\n"
    for chunk in tables:
        assert chunk["text"].startswith(header)  # the text stays the Markdown grid
        assert len(chunk["text"]) <= 1200
        assert "Rates › Code: R" in chunk["embedding_text"]
        assert "Rates › Price per piece: " in chunk["embedding_text"]
        assert "| --- |" not in chunk["embedding_text"]
    first = tables[0]
    assert (
        "Rates › Code: R001; Rates › Product: Spruce plank Grade A; Rates › Length: 2.4 metres"
        in (first["embedding_text"])
    )
    # every row once, labelled: 300 data rows
    labelled = sum(c["embedding_text"].count("Rates › Code: R") for c in tables)
    assert labelled == 300
    assert len({c["metadata"]["parent_id"] for c in tables}) == 1  # the table is the parent


def test_every_table_has_one_summary_chunk():
    chunks, document = default_chunks("rates.xlsx")
    (summary,) = of_kind(chunks, "summary")
    assert summary["text"] == (
        "Rates: 300 rows; columns Code, Product, Length, Depot, Price per piece; range Rates!A1:E301"
    )
    meta = summary["metadata"]
    assert meta["cite"] == "rates.xlsx, Rates!A1:E301" and meta["strategy"] == "table-rows"
    assert meta["parent_id"] == of_kind(chunks, "table")[0]["metadata"]["parent_id"]
    assert summary["id"] == chunk_id("rates.xlsx", document, "summary:p1-t1")  # R14
    # a summary is no neighbour of anything: the rows around it keep their own text
    assert all("columns Code" not in c["text"] for c in of_kind(chunks, "table"))
    # in any strategy, a table has a summary: caption is the nearest heading outside a sheet
    text = "# Rates\n\n| a | b |\n|---|---|\n" + "".join(f"| {'x' * 40} | {i} |\n" for i in range(60))
    sections = chunks_of_md(text + "\n# Other\n\nSome words here.", "sections", summaries=True)
    (summary,) = of_kind(sections, "summary")
    assert summary["text"].startswith("Rates: 60 rows; columns a, b; range ")
    assert len(of_kind(sections, "table")) > 1
    assert all(len(c["text"]) <= 1200 for c in of_kind(sections, "table"))
    assert of_kind(chunks_of_md(text, "sentences", summaries=True), "summary")
    # a table chunk's embedding labels its cells with the caption in every strategy
    assert "Rates › a: " + "x" * 40 in of_kind(sections, "table")[0]["embedding_text"]


def pdf_table_document(rows=40):
    lines, cells = [], []
    for r in range(rows + 1):
        for c in range(3):
            text = ("Head" if r == 0 else f"cell {r} {c} " + "word " * 12).strip() + (
                f" {c}" if r == 0 else ""
            )
            n = len(lines)
            lines.append(
                Line(
                    id=f"l{n}",
                    page=1,
                    order=n,
                    raw=text,
                    text=text,
                    source="native",
                    paragraph=n,
                    status="accepted",
                    scripts=["Latn"],
                    role="table",
                    table_id="t1",
                    anchor=PdfAnchor(page=1, box=(10 * c, 10 * r, 10 * c + 9, 10 * r + 9)),
                )
            )
            cells.append(Cell(row=r, column=c, text=text))
    table = Table(id="t1", page=1, rows=rows + 1, columns=3, cells=cells, status="accepted")
    return Document(
        source=Source(sha256="0", bytes=1, filename="t.pdf", pages=1, format="pdf"),
        engine=Engine(name="t", version="0", policy_version="0.6", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=[Page(number=1, kind="native", lines=lines, tables=[table])],
    )


def test_a_pdf_table_stays_one_chunk():
    document = pdf_table_document()
    chunks = chunks_of(document, "table-rows", summaries=True)
    (table,) = of_kind(chunks, "table")
    assert len(table["text"]) > 1200 and table["text"].count("\n") == 41  # the whole grid, one chunk
    (summary,) = of_kind(chunks, "summary")
    assert summary["text"].startswith("t.pdf: 40 rows; columns Head 0, Head 1, Head 2; range ")
    assert summary["metadata"]["parent_id"] == table["metadata"]["parent_id"]
    assert summary["id"] != table["id"]


def test_one_chunk_per_slide_with_its_notes():
    chunks, document = default_chunks("deck.pptx")
    assert {c["metadata"]["strategy"] for c in chunks} == {"slides"}
    assert len(chunks) == 11
    first, second = chunks[0], chunks[1]
    assert first["text"].startswith("Welcome to Customer Care Training")
    assert "Today we learn how to help every caller well." in first["text"]
    assert "Greet the room and explain that the session lasts ninety" in first["text"]  # the notes
    assert "Listen before you answer" in second["text"] and "Greet the room" not in second["text"]
    parents = [c["metadata"]["parent_id"] for c in chunks]
    assert len(set(parents)) == 11  # the slide is the parent
    assert first["metadata"]["parent_cite"].startswith("deck.pptx, slide 1")
    assert first["metadata"]["cite"] == "deck.pptx, slide 1, Title 1–slide 1 notes"
    assert [c["metadata"]["part_index"] for c in chunks] == list(range(1, 12))


def pptx_document(slides):
    """`slides`: per slide, a title and the paragraphs of its text (the last may be notes)."""
    pages, n = [], 0
    for number, (title, body, notes) in enumerate(slides, 1):
        lines = []
        for k, (text, role, shape_name, is_notes) in enumerate(
            [(title, "heading", "Title 1", False)]
            + [(t, "body", "Content", False) for t in body]
            + [(t, "body", "Notes", True) for t in notes]
        ):
            n += 1
            lines.append(
                Line(
                    id=f"p{number}-l{k + 1}",
                    page=number,
                    order=n,
                    raw=text,
                    text=text,
                    source="native",
                    paragraph=n,
                    status="accepted",
                    scripts=["Latn"],
                    role=role,
                    level=1 if role == "heading" else 0,
                    anchor=PptxAnchor(slide=number, shape=shape_name, paragraph=k, notes=is_notes),
                )
            )
        pages.append(Page(number=number, kind="slide", name=title, lines=lines))
    return Document(
        source=Source(sha256="0", bytes=1, filename="d.pptx", pages=len(pages), format="pptx"),
        engine=Engine(name="t", version="0", policy_version="0.6", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=pages,
    )


def test_a_long_slide_is_split_between_paragraphs_each_piece_repeating_the_title():
    para = lambda tag: f"{tag} " + "word " * 120 + "end."  # noqa: E731
    document = pptx_document(
        [("Overview", [para("A"), para("B"), para("C")], [para("N")]), ("Short", ["tiny"], [])]
    )
    chunks = chunks_of(document, "slides", max_chars=1000)
    slide_one = [c for c in chunks if c["metadata"]["part_index"] == 1]
    assert len(slide_one) >= 3 and all(len(c["text"]) <= 1000 for c in slide_one)
    assert slide_one[0]["text"].startswith("Overview\n\nA ")
    assert all(c["text"].startswith("Overview\n\n") for c in slide_one)  # the title is the anchor (R19)
    assert [c["metadata"]["part_of"] for c in slide_one] == [
        f"{n}/{len(slide_one)}" for n in range(1, len(slide_one) + 1)
    ]
    assert len({c["metadata"]["parent_id"] for c in slide_one}) == 1
    (last,) = [c for c in chunks if c["metadata"]["part_index"] == 2]
    assert (
        last["text"] == "Short\n\ntiny"
        and last["metadata"]["parent_id"] != slide_one[0]["metadata"]["parent_id"]
    )
    assert "N word" in "".join(c["text"] for c in slide_one)  # the notes are kept


def test_records_are_labelled_with_their_path_and_small_ones_join():
    chunks, document = default_chunks("records.json")
    assert {c["metadata"]["strategy"] for c in chunks} == {"records"}
    labels = [c["text"].split("\n")[0] for c in chunks]
    assert set(labels) == {"/equipment", "/operators"}  # the two values of the top-level object
    assert labels.count("/operators") == 1 and labels.count("/equipment") >= 3
    assert all(len(c["text"]) <= 1200 for c in chunks)
    # the record parent is the document for a whole record; the pieces of a cut record share the record
    equipment = [c for c in chunks if c["text"].startswith("/equipment")]
    assert len({c["metadata"]["parent_id"] for c in equipment}) == 1
    assert [c["metadata"]["part_of"] for c in equipment] == [
        f"{n}/{len(equipment)}" for n in range(1, len(equipment) + 1)
    ]
    # small records join their neighbours under the same parent
    data = (
        b'{"alpha": {"name": "A", "note": "n"}, "beta": {"name": "B", "note": "m"}, "gamma": {"name": "C"}}'
    )
    small = read_bytes(data, "s.json", Config(), engines=[]).document
    (joined,) = chunks_of(small, "records")
    assert (
        joined["text"].count("/alpha") == joined["text"].count("/beta") == joined["text"].count("/gamma") == 1
    )
    xml = b"<root><item><name>A</name></item><item><name>B</name></item><item><name>C</name></item></root>"
    document = read_bytes(xml, "i.xml", Config(), engines=[]).document
    (joined,) = chunks_of(document, "records")
    assert "/root/item[1]\n" in joined["text"] and "/root/item[3]\n" in joined["text"]
    apart = chunks_of(document, "records", min_chars=0)
    assert [c["text"].split("\n")[0] for c in apart] == ["/root/item[1]", "/root/item[2]", "/root/item[3]"]


def test_a_record_longer_than_max_chars_is_cut_between_its_lines_each_piece_labelled():
    document = read(GENERATED, "records.json")
    original = {p.text for p in paragraphs(document)}
    for limit in (1200, 400, 200):
        chunks = chunks_of(document, "records", max_chars=limit, min_chars=0)
        assert all(len(c["text"]) <= limit for c in chunks), limit
        for chunk in chunks:
            label, *body = chunk["text"].split("\n")
            assert label in ("/equipment", "/operators") and body
            assert all(line in original for line in body), (limit, body)  # between lines, never inside
        seen = {line for c in chunks for line in c["text"].split("\n")[1:]}
        assert {p for p in original if ": " in p} <= seen  # every line of every record, once cut
    # a line wider than the room is cut between sentences, every piece labelled
    long_line = " ".join(f"Sentence number {i} says something plain." for i in range(30))
    wide = read_bytes(
        f'{{"a": {{"x": "{long_line}", "y": "short"}}}}'.encode(), "w.json", Config(), engines=[]
    ).document
    chunks = chunks_of(wide, "records", max_chars=300, min_chars=0)
    assert len(chunks) >= 4 and all(len(c["text"]) <= 300 and c["text"].startswith("/a\n") for c in chunks)
    assert "short" in chunks[-1]["text"]


def test_each_definition_is_its_own_chunk_and_others_list_the_terms_they_use():
    chunks, document = default_chunks("contract.docx")
    path = "contract.docx"
    meta = describe(document, path=path)
    definitions = of_kind(chunks, "definition")
    assert [c["metadata"]["terms"] for c in definitions] == [[d.term] for d in meta.structure.definitions]
    assert len(definitions) == 6
    client = definitions[0]
    assert (
        client["text"] == '"Client" means Harbour Dental Practice, the business that receives the Services.'
    )
    assert client["id"] == chunk_id(path, document, "definition:p1-l4")  # R14
    assert client["metadata"]["cite"] == "contract.docx, ¶4"
    # the text it defines stays in its ordinary chunk too
    ordinary = [c for c in chunks if c["metadata"]["kind"] == "text"]
    assert any(client["text"] in c["text"] for c in ordinary)
    # a chunk that uses defined terms lists them (whole words, any case), never empty, at most 50
    payment = next(c for c in ordinary if "pay the Fee" in c["text"])
    assert payment["metadata"]["terms"] == ["Client", "Fee", "Contractor"]  # in order of use
    assert "Services" not in payment["metadata"]["terms"]
    assert all(c["metadata"]["terms"] for c in chunks)
    assert len({c["id"] for c in chunks}) == len(chunks)
    # every definition chunk comes right after the chunk that holds its sentence
    order = [c["id"] for c in chunks]
    assert order.index(client["id"]) > min(
        i for i, c in enumerate(chunks) if client["text"] in c["text"] and c is not client
    )


def test_terms_are_whole_words_in_any_case_and_at_most_fifty():
    text = (
        '"Fee" means the sum due.\n\n"Net Amount" means the fee less tax.\n\n'
        "# One\n\nThe fee is due. FEE again.\n\n# Two\n\nThe feeder is not a term.\n\n"
        "# Three\n\nThe NET   amount is small.\n\n# Four\n\nThe net is not a term."
    )
    chunks = chunks_of_md(text, "sections", max_chars=300, min_chars=0)
    by_text = {c["text"]: c["metadata"]["terms"] for c in chunks if c["metadata"]["kind"] == "text"}
    pick = lambda needle: next(t for text, t in by_text.items() if needle in text)  # noqa: E731
    assert pick("FEE again") == ["Fee"]  # any case
    assert pick("feeder") == [""]  # a whole word only, and an empty list is [""]
    assert pick("amount is small") == ["Net Amount"]  # two words, any case and spacing
    assert pick("net is not") == [""]
    many = "".join(f'"Term{i:02d}" means thing {i}.\n\n' for i in range(60))
    many += "# Uses\n\nUses " + " ".join(f"term{i:02d}" for i in range(60)) + "."
    chunks = chunks_of_md(many, "sections", max_chars=4000, min_chars=0)
    user = next(c for c in chunks if c["metadata"]["kind"] == "text" and "Uses term00" in c["text"])
    assert len(user["metadata"]["terms"]) == 50 and user["metadata"]["terms"][0] == "Term00"


def scripted_document(items, name="s.pdf", paragraph=None):
    """`paragraph`: one paragraph id for every line (a PDF paragraph of many printed lines); else one each."""
    lines = [
        Line(
            id=f"l{i}",
            page=1,
            order=i,
            raw=text,
            text=text,
            source="native",
            paragraph=i if paragraph is None else paragraph,
            status="accepted",
            scripts=scripts,
            anchor=PdfAnchor(page=1, box=(0, 10 * i, 100, 10 * i + 9)),
        )
        for i, (text, scripts) in enumerate(items)
    ]
    return Document(
        source=Source(sha256="0", bytes=1, filename=name, pages=1, format="pdf"),
        engine=Engine(name="t", version="0", policy_version="0.6", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=[Page(number=1, kind="native", lines=lines)],
    )


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_no_chunk_mixes_scripts(strategy):
    latin, hindi = "The assessee files a return.", "करदाता विवरणी दाखिल करता है।"
    items = [(latin, ["Latn"]), (hindi, ["Deva"]), ("2024", []), ("Another English line here.", ["Latn"])]
    document = scripted_document(items)
    chunks = chunks_of(document, strategy)
    assert [c["metadata"]["scripts"] for c in chunks] == ["Latn", "Deva", "Latn"]
    for chunk in chunks:
        assert chunk["metadata"]["scripts"] in ("Latn", "Deva"), (strategy, chunk["text"])
    assert len({c["metadata"]["parent_id"] for c in chunks}) == 1  # the same parent
    text = "\n".join(c["text"] for c in chunks)
    assert all(part in text for part in (latin, hindi, "Another English line here."))


def test_a_line_with_no_script_does_not_break_a_piece():
    items = [("Total", ["Latn"]), ("2024", []), ("12,50,000", []), ("amount", ["Latn"])]
    chunks = chunks_of(scripted_document(items), "sentences")
    assert len(chunks) == 1 and chunks[0]["metadata"]["scripts"] == "Latn"
    assert chunks[0]["text"] == "Total\n\n2024\n\n12,50,000\n\namount"
    # a line of two scripts is one line: it cannot be cut, and its chunk names both
    (one,) = chunks_of(scripted_document([("Hello नमस्ते", ["Deva", "Latn"])]), "sentences")
    assert one["metadata"]["scripts"] == "Deva+Latn"
    # numbers lead the first script that follows them
    chunks = chunks_of(
        scripted_document([("2024", []), ("नमस्ते", ["Deva"]), ("Hello", ["Latn"])]), "sentences"
    )
    assert [c["metadata"]["scripts"] for c in chunks] == ["Deva", "Latn"] and chunks[0][
        "text"
    ] == "2024\n\nनमस्ते"


# --- carried items C1 to C5 --------------------------------------------------------------------------------


@pytest.mark.timing
def test_locate_uses_the_span_offsets_and_agrees_with_a_scan():
    import random
    import time

    from ragnaroq.semantic.paragraphs import Para, Span, locate

    lines = [
        Line(id=f"l{i}", page=1, order=i, raw="x", text=f"  word{i}  ", source="native", paragraph=0)
        for i in range(50_000)
    ]
    spans, offset, parts = [], 0, []
    for line in lines:
        stripped = line.text.strip()
        spans.append(Span(line, 2, 2 + len(stripped), offset))
        parts.append(stripped)
        offset += len(stripped) + 1
    para = Para("body", 1, " ".join(parts), spans)

    def scan(start, end):
        found = []
        for span in para.spans:
            top = span.offset + (span.end - span.start)
            low, high = max(start, span.offset), min(end, top)
            if low < high:
                found.append((span.line, span.start + low - span.offset, span.start + high - span.offset))
        return found

    rng = random.Random(7)
    size = len(para.text)
    for _ in range(300):
        a = rng.randrange(0, size + 5)
        b = a + rng.choice([0, 1, 3, 12, 200, 5000])
        assert locate(para, a, b) == scan(a, b)
    assert locate(para, 10, 5) == [] and locate(para, size, size + 9) == []
    started = time.perf_counter()
    for k in range(3000):
        locate(para, k * 100, k * 100 + 1200)
    assert time.perf_counter() - started < 1.0  # each call read every one of the 50,000 spans before


@pytest.mark.timing
def test_chunking_a_paragraph_of_many_lines_finds_each_pieces_lines_in_linear_time():
    import time

    def run(n):
        items = [(f"Word number {i} sits here and is plain.", ["Latn"]) for i in range(n)]
        document = scripted_document(items)
        for line in document.pages[0].lines:
            line.paragraph = 1  # one paragraph of n printed lines
        best = None
        for _ in range(3):
            start = time.perf_counter()
            made = chunks_of(document, "sentences")
            took = time.perf_counter() - start
            best = took if best is None else min(best, took)
        return best, made

    small, _ = run(4_000)
    big, made = run(16_000)
    assert len(made) > 400
    assert big / small < 8, (small, big)


def test_the_helpers_pieces_needs_live_in_the_chunking_package_and_the_import_cycle_is_gone():
    import subprocess
    import sys

    from ragnaroq.chunking import tables
    from ragnaroq.export import chunks as exported

    assert callable(tables.table_groups) and callable(tables.figure_embedding)
    assert not hasattr(exported, "_table_groups") and not hasattr(exported, "_figure_embedding")
    source = (PY_SOURCES / "export" / "chunks.py").read_text()
    assert not [
        line
        for line in source.splitlines()
        if line.startswith((" ", "\t")) and "chunking" in line and "import" in line
    ]
    pieces_source = (PY_SOURCES / "chunking" / "pieces.py").read_text()
    assert "_table_groups" not in pieces_source and "_figure_embedding" not in pieces_source
    for module in ("ragnaroq.chunking.pieces", "ragnaroq.export.chunks", "ragnaroq.chunking.strategies"):
        done = subprocess.run(
            [sys.executable, "-I", "-c", f"import {module}"], capture_output=True, text=True
        )
        assert done.returncode == 0, (module, done.stderr[-400:])
    # the frozen 0.3 baseline keeps its own copies (R1)
    from ragnaroq.chunkeval import baseline

    assert baseline._table_groups is not tables.table_groups


def test_a_piece_names_its_own_id_prefix_and_chunk_does_not_special_case_kinds():
    from dataclasses import fields

    assert {"what_prefix", "what_key"} <= {f.name for f in fields(Piece)}
    source = (PY_SOURCES / "export" / "chunks.py").read_text()
    assert '"definition"' not in source and '"summary"' not in source
    chunks, document = default_chunks("rates.xlsx")
    (summary,) = of_kind(chunks, "summary")
    assert summary["id"] == chunk_id("rates.xlsx", document, "summary:p1-t1")
    chunks, document = default_chunks("contract.docx")
    ids = {c["id"] for c in of_kind(chunks, "definition")}
    assert ids == {chunk_id("contract.docx", document, f"definition:p1-l{n}") for n in range(4, 10)}


# --- linear time ---------------------------------------------------------------------------------------------


def timed(make, strategy=None, best=1, **limits):
    """The seconds `to_chunks` takes for the document `make()` builds, its plan and metadata made first
    (they are not under test). The collector is off while it runs: on a heap that grows with the
    document, Python's generational collector costs more than linear time that is no fault of the code."""
    import gc
    import time

    document = make()
    choice = plan(document, strategy, **limits) if strategy else None
    meta = describe(document)
    gc.collect()
    gc.disable()
    try:
        took = []
        for _ in range(best):  # the fastest of several runs: a short run is easily disturbed
            start = time.perf_counter()
            made = to_chunks(document, Config(), path="d", choice=choice, meta=meta)
            took.append(time.perf_counter() - start)
        return min(took), made
    finally:
        gc.enable()


@pytest.mark.timing
def test_a_sheet_of_20000_rows_is_cut_in_linear_time():
    def sheet(rows):
        lines, cells = [], []
        for r in range(rows + 1):
            for c in range(3):
                text = f"H{c}" if r == 0 else f"v{r}-{c} text"
                ref = f"{'ABC'[c]}{r + 1}"
                lines.append(
                    Line(
                        id=f"c{len(lines)}",
                        page=1,
                        order=len(lines),
                        raw=text,
                        text=text,
                        source="native",
                        paragraph=len(lines),
                        status="accepted",
                        scripts=["Latn"],
                        role="table",
                        table_id="t1",
                        anchor=XlsxAnchor(sheet="Rates", cell=ref),
                    )
                )
                cells.append(Cell(row=r, column=c, text=text, anchor=XlsxAnchor(sheet="Rates", cell=ref)))
        table = Table(id="t1", page=1, rows=rows + 1, columns=3, cells=cells, status="accepted")
        return Document(
            source=Source(sha256="0", bytes=1, filename="r.xlsx", pages=1, format="xlsx"),
            engine=Engine(name="t", version="0", policy_version="0.6", config_sha256="0", components={}),
            created_at="2026-01-01T00:00:00Z",
            pages=[Page(number=1, kind="sheet", name="Rates", lines=lines, tables=[table])],
        )

    small, made = timed(lambda: sheet(5_000), "table-rows", best=3)
    big, made = timed(lambda: sheet(20_000), "table-rows", best=3)
    assert (
        len(of_kind(made, "summary")) == 1
        and sum(c["text"].count("\n") - 1 for c in of_kind(made, "table")) == 20_000
    )
    assert big / small < 8, (small, big)  # linear measures 4-5.6, quadratic 16


@pytest.mark.timing
def test_a_deck_of_2000_slides_is_chunked_in_linear_time():
    def deck(n):
        return pptx_document(
            [
                (f"Slide {i}", [f"First point of {i}.", f"Second point of {i}."], [f"Say hello {i}."])
                for i in range(n)
            ]
        )

    small, made = timed(lambda: deck(500), "slides", best=5)
    big, made = timed(lambda: deck(2_000), "slides", best=5)
    assert len(made) == 2_000
    assert big / small < 8, (small, big)  # linear measures 4-5.6, quadratic 16


@pytest.mark.timing
def test_1000_definitions_against_2000_pieces_is_fast_and_linear():
    def terms_doc(definitions, pieces):
        text = "".join(f'"Zed{i:04d}" means item number {i}.\n\n' for i in range(definitions))
        for k in range(pieces):
            text += (
                f"Paragraph {k} uses zed{k % definitions:04d} and zed{(k * 7) % definitions:04d} in "
                + "plain words " * 14
                + "\n\n"
            )
        return md(text)

    # The fastest of several runs of each size, and a bound of 8: linear code gives 3.5 to 5.2 (a lone
    # run of the small size was once disturbed to 6.6), quadratic code about 16.
    small, made = timed(lambda: terms_doc(250, 500), "sections", best=5, max_chars=300, min_chars=0)
    big, made = timed(lambda: terms_doc(1000, 2000), "sections", best=3, max_chars=300, min_chars=0)
    users = [c for c in made if c["metadata"]["kind"] == "text" and c["text"].startswith("Paragraph 1999 ")]
    assert users and users[0]["metadata"]["terms"] == ["Zed0999", "Zed0993"]
    assert len(of_kind(made, "definition")) == 1000
    assert big < 20 and big / small < 8, (small, big)


def test_part_of_counts_the_pieces_again_after_a_script_split():
    latin = ["Alpha " + "word " * 40 + f"end {n}." for n in range(3)]
    hindi = ["नमस्ते " * 30 + f"{n}।" for n in range(2)]
    items = [("Section", ["Latn"])] + [(t, ["Latn"]) for t in latin] + [(t, ["Deva"]) for t in hindi]
    document = scripted_document(items)
    chunks = chunks_of(document, "sentences", max_chars=300, min_chars=0)
    assert {c["metadata"]["scripts"] for c in chunks} == {"Latn", "Deva"}
    by_parent = {}
    for chunk in chunks:
        by_parent.setdefault(chunk["metadata"]["parent_id"], []).append(chunk["metadata"]["part_of"])
    for parts in by_parent.values():
        counted = [p for p in parts if p]
        assert counted == [f"{n}/{len(counted)}" for n in range(1, len(counted) + 1)] or not counted
    # a unit that was one piece and is cut by script is counted n/m too, under one parent
    one = chunks_of(scripted_document([("Hello there.", ["Latn"]), ("नमस्ते", ["Deva"])]), "single")
    assert [c["metadata"]["part_of"] for c in one] == ["1/2", "2/2"]


def test_a_slide_with_a_table_has_the_title_on_its_first_table_chunk_and_the_others_start_with_the_header():
    import io

    pptx = pytest.importorskip("pptx")
    from pptx.util import Inches

    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Rates"
    table = slide.shapes.add_table(30, 2, Inches(0.5), Inches(1.5), Inches(8), Inches(4)).table
    for r in range(30):
        table.cell(r, 0).text = "Item" if r == 0 else f"item {r} " + "x" * 30
        table.cell(r, 1).text = "Fee" if r == 0 else str(r)
    buffer = io.BytesIO()
    deck.save(buffer)
    document = read_bytes(buffer.getvalue(), "t.pptx", Config(), engines=[]).document
    chunks = chunks_of(document, "slides", summaries=True)
    tables = of_kind(chunks, "table")
    assert len(tables) > 1
    # the title leads the first table piece (R22), the others start with the header row
    assert tables[0]["text"].startswith("Rates\n\n| Item | Fee |\n")
    assert all(c["text"].startswith("| Item | Fee |\n") for c in tables[1:])
    assert of_kind(chunks, "text") == []
    (summary,) = of_kind(chunks, "summary")
    assert summary["text"].startswith("Rates: 29 rows; columns Item, Fee; range ")
    assert len({c["metadata"]["parent_id"] for c in chunks}) == 1  # the slide is the parent of all


# --- Task 14, fix round 1 -----------------------------------------------------------------------------------

import json  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402

from ragnaroq.structure import scripts_of  # noqa: E402

HINDI = [
    "अधिकारी लिखित आदेश द्वारा समय बढ़ा सकता है।",
    "यह नियम सभी व्यक्तियों पर लागू होता है",
    "कर कुल राशि का दस प्रतिशत देय होगा।",
]
ENGLISH = [
    "The applicant shall file the return before the due date.",
    "The fee is due within thirty days of the order.",
]


def one_paragraph(texts, name="s.pdf"):
    return scripted_document([(t, scripts_of(t)) for t in texts], name, paragraph=1)


def assert_no_repeated_chunks(chunks, lines=True):
    """No id twice, and no chunk that holds only lines (ranges) the chunk before it holds (`lines`)."""
    ids = [c["id"] for c in chunks]
    assert len(set(ids)) == len(ids), "duplicate chunk ids"
    if not lines:
        return
    held = [{json.dumps(a, sort_keys=True) for a in c["anchors"]} for c in chunks]
    for n in range(1, len(chunks)):
        assert not held[n] <= held[n - 1], f"chunk {n} only repeats the one before it: {chunks[n]['text']!r}"


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_the_overlap_sentence_is_not_cut_out_again_as_its_own_chunk_fix1_1(strategy):
    items = [
        ("The assessee shall file the return before the due date mentioned here.", ["Latn"]),
        ("The officer may extend the date for good cause shown in writing here.", ["Latn"]),
        ("Another English line follows with some words in it.", ["Latn"]),
        ("करदाता विवरणी दाखिल करता है।", ["Deva"]),
        ("The fee is due within thirty days of the order being made here.", ["Latn"]),
    ]
    chunks = chunks_of(scripted_document(items, paragraph=1), strategy, max_chars=200, min_chars=0)
    assert_no_repeated_chunks(chunks)
    assert [c["metadata"]["scripts"] for c in chunks] == ["Latn", "Deva", "Latn"]
    assert [c["metadata"]["part_of"] for c in chunks] == ["1/3", "2/3", "3/3"]
    assert sum("करदाता" in c["text"] for c in chunks) == 1
    assert sum("Another English line" in c["text"] for c in chunks) == 1


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_a_paragraph_of_mixed_lines_gives_unique_ids_and_no_overlap_chunk_in_every_strategy_fix1_4(strategy):
    h, ln = HINDI[0], ENGLISH[0]
    document = one_paragraph([h, ln, HINDI[1], HINDI[2], ln])
    chunks = chunks_of(document, strategy, max_chars=200, min_chars=0)
    assert_no_repeated_chunks(chunks)
    assert all("+" not in c["metadata"]["scripts"] for c in chunks)
    assert all(len(c["text"]) >= 20 for c in chunks)  # no tiny chunk that repeats an end


@pytest.mark.parametrize("max_chars", [200, 300, 1200])
def test_random_bilingual_paragraphs_never_repeat_a_chunk_fix1_4(max_chars):
    for seed in range(40):
        rng = random.Random(seed)
        lines = [rng.choice([*HINDI, *ENGLISH]) for _ in range(40)]
        chunks = chunks_of(one_paragraph(lines), "sentences", max_chars=max(max_chars, 200), min_chars=0)
        assert_no_repeated_chunks(chunks)
        assert all("+" not in c["metadata"]["scripts"] for c in chunks), seed


def test_a_table_with_two_scripts_is_one_chunk_in_every_strategy_fix1_2():
    # changed in fix round 2: a table is never cut by script, so its header stays with its cells
    text = (
        "# Notice\n\nSome English words here.\n\nसमिति ने बैठक की।\n\n"
        "| Name | नाम |\n| --- | --- |\n| Ram | राम |\n| Sita | सीता |\n"
    )
    for strategy in sorted(STRATEGIES):
        chunks = chunks_of_md(text, strategy, summaries=True)
        assert_no_repeated_chunks(chunks, lines=False)
        for kind in ("table", "summary"):
            found = [c["metadata"]["scripts"] for c in chunks if c["metadata"]["kind"] == kind]
            assert found in (["Deva+Latn"], []), (strategy, kind, found)
        tables = of_kind(chunks, "table")
        assert len(of_kind(chunks, "summary")) == 1
        if tables:
            assert tables[0]["text"].endswith(
                "| Name | नाम |\n| --- | --- |\n| Ram | राम |\n| Sita | सीता |"
            ), strategy


def test_a_bilingual_table_keeps_its_header_names_in_the_embedding_text_fix1_2():
    text = "| Name | नाम |\n| --- | --- |\n| Ram | राम |\n| Sita | सीता |\n\nMore text after the table here."
    chunks = chunks_of_md(text, "table-rows")
    (table,) = of_kind(chunks, "table")
    assert "राम" in table["text"] and "Ram" in table["text"]
    assert "› नाम: राम" in table["embedding_text"] and "› Name: Ram" in table["embedding_text"]


def test_a_definition_over_two_scripts_is_cut_by_script_fix1_2():
    # a sentence over two printed lines of two scripts, and a Term | Definition row of two scripts
    document = one_paragraph(
        [
            '"Assessee" means a person who pays the tax due',
            "करदाता वह व्यक्ति है जो कर देता है।",
        ]
    )
    chunks = chunks_of(document, "sentences", summaries=True)
    assert all("+" not in c["metadata"]["scripts"] for c in chunks)
    definitions = [c for c in chunks if c["metadata"]["kind"] == "definition"]
    assert [c["metadata"]["scripts"] for c in definitions] == ["Latn", "Deva"]
    assert all(c["metadata"]["terms"] == ["Assessee"] for c in definitions)
    assert_no_repeated_chunks(chunks, lines=False)
    table = "| Term | Definition |\n| --- | --- |\n| Assessee | करदाता वह व्यक्ति है |\n| Fee | the sum due |\n"
    chunks = chunks_of_md("# Terms\n\n" + table, "table-rows", summaries=True)
    # (the table and its summary are whole, naming both scripts; the definitions are cut)
    assert all("+" not in c["metadata"]["scripts"] for c in of_kind(chunks, "definition"))
    definitions = [c for c in chunks if c["metadata"]["kind"] == "definition"]
    assert [c["metadata"]["scripts"] for c in definitions] == ["Latn", "Deva", "Latn"]
    assert [c["metadata"]["terms"] for c in definitions] == [["Assessee"], ["Assessee"], ["Fee"]]
    assert_no_repeated_chunks(chunks, lines=False)


def test_hindi_with_a_few_english_words_is_not_cut_mid_sentence_fix1_6():
    hi = [
        "सरकार ने किसान को अनुदान देने का निर्णय लिया है और यह राशि",
        "बैंक खाते में सीधे जमा की जाएगी। आवेदन के लिए Aadhaar number",
        "देना होगा तथा भूमि के दस्तावेज भी जमा करने होंगे। यदि कोई",
        "आवेदक PAN card नहीं दे पाता है तो उसे पहले इसे बनवाना होगा।",
    ]
    chunks = chunks_of(one_paragraph(hi), "sentences")
    assert len(chunks) == 1 and "यह राशि बैंक खाते में सीधे जमा की जाएगी।" in chunks[0]["text"]
    chunks = chunks_of(one_paragraph(hi), "sentences", max_chars=200, min_chars=0)
    joined_text = " ".join(c["text"] for c in chunks)
    assert "यह राशि बैंक खाते में सीधे जमा की जाएगी।" in " ".join(joined_text.split())
    # a Hindi title over a body line with one English word is one chunk, not three
    both = chunks_of(
        one_paragraph(["विभाग की सूचना", "आवेदन के लिए Aadhaar number चाहिए।", "समय सीमा बढ़ाई गई।"])
    )
    assert len(both) == 1


def test_whole_word_matching_reads_devanagari_marks_as_part_of_the_word_fix1_7():
    from ragnaroq.chunking.additions import Terms

    assert Terms(["आय"]).used("आयोग ने निर्णय लिया") == []
    assert Terms(["आय"]).used("कुल आय पर कर।") == ["आय"]
    assert Terms(["किसान"]).used("कुसून") == []
    assert Terms(["किसान"]).used("किसान को अनुदान") == ["किसान"]
    assert Terms(["आयोग"]).used("आयोग, आय") == ["आयोग"]


def test_a_cut_merged_record_piece_labels_each_line_with_its_own_record_fix1_5():
    d = {
        f"rec{i}": {"नाम": f"राम T{i}", "city": f"Delhi T{i}", "पता": f"नई दिल्ली T{i}", "phone": f"1{i}345"}
        for i in range(3)
    }
    document = read_bytes(json.dumps(d, ensure_ascii=False).encode(), "h.json", Config(), engines=[]).document
    chunks = chunks_of(document, "records")
    assert_no_repeated_chunks(chunks)
    for chunk in chunks:
        label = None
        for line in chunk["text"].split("\n"):
            if line.startswith("/rec"):
                label = line[4:]
            for found in re.findall(r"(?<![/\w])rec(\d)\b|\bT(\d)\b|\b1(\d)345\b", line):
                assert label is not None and label in found, (found, label, chunk["text"])
        assert chunk["text"].startswith("/rec"), chunk["text"]
    # each record's pieces are counted alone: not 1/13 to 13/13 across three records
    counts = {}
    for chunk in chunks:
        record = chunk["text"][4]
        counts.setdefault(record, []).append(chunk["metadata"]["part_of"])
    for record, parts in counts.items():
        assert parts == [f"{n}/{len(parts)}" for n in range(1, len(parts) + 1)], (record, parts)


def title_and_table_deck():
    import io

    pptx = pytest.importorskip("pptx")
    from pptx.util import Inches

    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Rates"
    table = slide.shapes.add_table(3, 2, Inches(0.5), Inches(1.5), Inches(8), Inches(2)).table
    for r in range(3):
        table.cell(r, 0).text = "Item" if r == 0 else f"item {r}"
        table.cell(r, 1).text = "Fee" if r == 0 else str(r)
    buffer = io.BytesIO()
    deck.save(buffer)
    return read_bytes(buffer.getvalue(), "t.pptx", Config(), engines=[]).document


def test_a_slide_of_a_title_and_a_table_has_no_chunk_for_the_title_alone_fix1_8():
    chunks = chunks_of(title_and_table_deck(), "slides", summaries=True)
    assert [c["metadata"]["kind"] for c in chunks] == ["table", "summary"]
    assert chunks[0]["text"] == "Rates\n\n| Item | Fee |\n| --- | --- |\n| item 1 | 1 |\n| item 2 | 2 |"
    assert "Rates" in chunks[0]["embedding_text"] and "Rates › Fee: 1" in chunks[0]["embedding_text"]


@pytest.mark.parametrize("name", ["table.json", "rates.xlsx"])
def test_single_gives_each_table_a_summary_chunk_fix1_10(name):
    document = read(GENERATED, name)
    chunks = chunks_of(document, "single", summaries=True)
    kinds = [c["metadata"]["kind"] for c in chunks]
    assert kinds.count("summary") == 1 and kinds[0] in ("table", "text")
    assert chunks[-1]["metadata"]["kind"] == "summary"
    assert chunks[-1]["metadata"]["parent_id"] == chunks[0]["metadata"]["parent_id"]


# --- fix round 2 ---------------------------------------------------------------------------------------------


def tables_and_summaries(chunks):
    return of_kind(chunks, "table"), of_kind(chunks, "summary")


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_a_bilingual_table_with_a_numeric_column_is_one_table_chunk_fix2_1(strategy):
    text = "# T\n\n| Name | नाम | Amount |\n| --- | --- | --- |\n| Ram | राम | 100 |\n| Sita | सीता | 200 |\n"
    chunks = chunks_of_md(text, strategy, summaries=True)
    tables, summaries = tables_and_summaries(chunks)
    (table,) = tables or [c for c in chunks if c["metadata"]["kind"] == "text"]  # `single`: one whole chunk
    assert table["metadata"]["scripts"] == "Deva+Latn"
    assert table["text"].endswith(
        "| Name | नाम | Amount |\n| --- | --- | --- |\n| Ram | राम | 100 |\n| Sita | सीता | 200 |"
    )
    (summary,) = summaries
    assert "columns Name, नाम, Amount" in summary["text"] and "column 3" not in summary["text"]


def test_headers_in_one_script_over_data_in_another_stay_one_chunk_fix2_2():
    text = (
        "# T\n\n| Name | City | Amount |\n| --- | --- | --- |\n| राम | दिल्ली | 100 |\n| सीता | मुंबई | 200 |\n"
    )
    tables, summaries = tables_and_summaries(chunks_of_md(text, "table-rows", summaries=True))
    (table,) = tables
    assert "| Name | City | Amount |" in table["text"] and "| सीता | मुंबई | 200 |" in table["text"]
    (summary,) = summaries
    assert "columns Name, City, Amount" in summary["text"]
    text = "# T\n\n| A | B | C |\n| --- | --- | --- |\n| Ram | Delhi | 1 |\n| Sita | मुंबई | 200 |\n| Gita | Pune | 3 |\n"
    tables, _ = tables_and_summaries(chunks_of_md(text, "table-rows", summaries=True))
    (table,) = tables
    assert "| Sita | मुंबई | 200 |" in table["text"]


def test_a_heading_of_another_script_leads_its_section_instead_of_standing_alone_fix2_3():
    text = "# Notice\n\nसमिति ने बैठक की।\n\n## Rules\n\nयह नियम सभी पर लागू होता है।\n"
    chunks = chunks_of_md(text, "sections")
    assert [c["text"] for c in chunks] == [
        "Notice\n\nसमिति ने बैठक की।",
        "Rules\n\nयह नियम सभी पर लागू होता है।",
    ]
    assert {c["metadata"]["scripts"] for c in chunks} == {"Deva+Latn"}
    # a heading with a body of its own script and a script change after it still cuts there
    text = "# Notice\n\nThe committee met.\n\nसमिति ने बैठक की।\n"
    assert [c["metadata"]["scripts"] for c in chunks_of_md(text, "sections")] == ["Latn", "Deva"]


def test_a_hindi_slide_title_over_an_english_body_is_not_a_chunk_alone_fix2_3():
    pptx = pytest.importorskip("pptx")
    import io

    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "वार्षिक योजना"
    slide.placeholders[1].text = "The plan covers the whole year and every office of the department."
    buffer = io.BytesIO()
    deck.save(buffer)
    document = read_bytes(buffer.getvalue(), "t.pptx", Config(), engines=[]).document
    chunks = chunks_of(document, "slides")
    assert len(chunks) == 1 and chunks[0]["text"].startswith("वार्षिक योजना")


@pytest.mark.parametrize("strategy", ["table-rows", "sentences", "sections", "records"])
@pytest.mark.parametrize("max_chars", [200, 1200])
def test_no_cell_of_a_bilingual_table_is_lost_fix2_6(strategy, max_chars):
    for header, row in (("ID,नाम", "{i},Alpha{i}"), ("Item,दर", "{i},{j}")):
        csv = header + "\n" + "\n".join(row.format(i=i, j=i * 3) for i in range(400)) + "\n"
        document = read_bytes(csv.encode(), "a.csv", Config(), engines=[]).document
        choice = choose(describe(document), Config(), Override("*", strategy, max_chars, None))
        chunks = to_chunks(document, Config(), path="a.csv", choice=choice)
        body = " ".join(c["text"] for c in of_kind(chunks, "table"))
        found = {m.group(1) for m in re.finditer(r"^\| (\d+) \|", body, re.M)}
        assert {str(i) for i in range(400)} <= found, (strategy, max_chars, header)


def test_a_numeric_table_with_a_bilingual_header_is_one_table_chunk_fix2_7():
    csv = "Year,वर्ष\n2024,2024\n2025,2025\n"
    document = read_bytes(csv.encode(), "rates.csv", Config(), engines=[]).document
    tables, summaries = tables_and_summaries(chunks_of(document, "table-rows", summaries=True))
    (table,) = tables
    assert table["text"] == "| Year | वर्ष |\n| --- | --- |\n| 2024 | 2024 |\n| 2025 | 2025 |"
    assert len(summaries) == 1
    csv = "Item,दर\n" + "\n".join(f"{i},{i}" for i in range(1, 61)) + "\n"
    document = read_bytes(csv.encode(), "rates.csv", Config(), engines=[]).document
    tables, summaries = tables_and_summaries(chunks_of(document, "table-rows", summaries=True))
    assert all("| Item | दर |" in t["text"] for t in tables) and len(summaries) == 1


@pytest.mark.parametrize("strategy", ["table-rows", "sentences"])
def test_a_pdf_table_in_two_scripts_is_one_chunk_with_one_summary_fix2_8(strategy):
    from ragnaroq.structure import scripts_of

    document = pdf_table_document()
    page = document.pages[0]
    header = ["Name", "दर", "No"]
    for line, cell in zip(page.lines, page.tables[0].cells, strict=True):
        text = (
            header[cell.column]
            if cell.row == 0
            else [f"Item {cell.row}", f"आय {cell.row}", str(cell.row)][cell.column]
        )
        line.text = line.raw = cell.text = text
        line.scripts = scripts_of(text)
    tables, summaries = tables_and_summaries(chunks_of(document, strategy, summaries=True))
    assert len(tables) == 1 and len(summaries) == 1
    assert summaries[0]["text"].startswith("t.pdf: 40 rows; columns Name, दर, No; range ")


# --- fix round 3 ---------------------------------------------------------------------------------------------

LIMITS = [(None, None), (300, 100), (200, 0)]


def rows_markdown(count=40, head="| name | value |"):
    rows = "\n".join(f"| item{i:02d} | value{i:02d} |" for i in range(count))
    return f"{head}\n|---|---|\n{rows}\n"


def all_text(chunks):
    return "\n".join(c["text"] for c in chunks)


def test_a_table_group_is_not_taken_for_the_overlap_sentence_fix3_c():
    text = "# Rates\n\nIntro line of the rates section.\n\n" + rows_markdown() + "\n# परिभाषाएँ\n"
    chunks = chunks_of_md(text, "sections", max_chars=300)
    joined = all_text(chunks)
    for i in range(40):
        assert f"item{i:02d}" in joined and f"value{i:02d}" in joined
    assert "परिभाषाएँ" in joined and all(c["text"] != "परिभाषाएँ" for c in chunks)


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
@pytest.mark.parametrize("max_chars,min_chars", LIMITS)
def test_every_cell_of_every_table_is_in_a_chunk_with_headings_of_another_script_around_fix3_c(
    strategy, max_chars, min_chars
):
    text = (
        "# परिभाषाएँ\n\nयह नियम सभी पर लागू होता है।\n\n# Rates\n\nIntro line of the rates section.\n\n"
        + rows_markdown(40, "| name | value |")
        + "\n## Other\n\nBetween the tables there is a line.\n\n"
        + rows_markdown(30, "| kind | count |").replace("item", "thing").replace("value", "count")
        + "\n# परिभाषाएँ\n"
    )
    chunks = chunks_of_md(text, strategy, max_chars=max_chars, min_chars=min_chars)
    joined = all_text(chunks)
    for i in range(40):
        assert f"item{i:02d}" in joined and f"value{i:02d}" in joined, (strategy, i)
    for i in range(30):
        assert f"thing{i:02d}" in joined and f"count{i:02d}" in joined, (strategy, i)


def test_a_docx_table_is_kept_whole_before_a_trailing_heading_in_another_script_fix3_c(tmp_path):
    docx = pytest.importorskip("docx")
    import io

    d = docx.Document()
    d.add_heading("Amounts", 1)
    d.add_paragraph("Yearly amounts follow.")
    table = d.add_table(rows=51, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Year", "Amount"
    for i in range(1, 51):
        table.cell(i, 0).text, table.cell(i, 1).text = f"Year {i + 20}", f"Amount {i + 49}"
    d.add_heading("परिभाषाएँ", 1)
    buffer = io.BytesIO()
    d.save(buffer)
    document = read_bytes(buffer.getvalue(), "d50.docx", Config(), engines=[]).document
    for max_chars in (200, 300):
        joined = all_text(chunks_of(document, "sections", max_chars=max_chars))
        for i in range(1, 51):
            assert f"Year {i + 20}" in joined and f"Amount {i + 49}" in joined, (max_chars, i)


SMALL_TABLES = (
    "# Rates\n\nIntro text.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nBetween the tables.\n\n"
    "| c | d |\n|---|---|\n| 3 | 4 |\n\nAnd the third.\n\n| e | f |\n|---|---|\n| 5 | 6 |\n"
)


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
@pytest.mark.parametrize("count", [2, 3])
def test_every_table_has_its_own_summary_in_every_strategy_fix3_b(strategy, count):
    text = SMALL_TABLES if count == 3 else SMALL_TABLES.split("\n\nAnd the third.")[0] + "\n"
    chunks = chunks_of_md(text, strategy, summaries=True)
    summaries = [c["text"] for c in of_kind(chunks, "summary")]
    assert len(summaries) == count, (strategy, summaries)
    for names in ("columns a, b", "columns c, d", "columns e, f")[:count]:
        assert any(names in s for s in summaries), (strategy, names)


def test_a_pptx_slide_with_two_tables_has_two_summaries_fix3_b():
    pptx = pytest.importorskip("pptx")
    import io

    from pptx.util import Inches

    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Two tables"
    for n, top in enumerate((1.5, 4)):
        shape = slide.shapes.add_table(2, 2, Inches(1), Inches(top), Inches(4), Inches(1))
        for r in range(2):
            for c in range(2):
                shape.table.cell(r, c).text = f"t{n}r{r}c{c}"
    buffer = io.BytesIO()
    deck.save(buffer)
    document = read_bytes(buffer.getvalue(), "t.pptx", Config(), engines=[]).document
    for strategy in ("single", "slides", "sections"):
        chunks = chunks_of(document, strategy, summaries=True)
        assert len(of_kind(chunks, "summary")) == 2, strategy


HEADINGS_ALTERNATING = (
    "# समिति\n\nThe committee met on Monday.\n\n## Rules\n\nयह नियम सभी पर लागू होता है।\n\n"
    "## Next\n\nAnd English again here.\n"
)


def test_a_heading_leads_its_own_body_in_another_script_than_the_text_before_it_fix3_a():
    chunks = chunks_of_md(HEADINGS_ALTERNATING, "sections")
    assert [c["text"] for c in chunks] == [
        "समिति\n\nThe committee met on Monday.",
        "Rules\n\nयह नियम सभी पर लागू होता है।",
        "Next\n\nAnd English again here.",
    ]


def test_headings_never_end_a_chunk_ahead_of_their_body_fix3_a():
    chunks = chunks_of_md(HEADINGS_ALTERNATING, "sections")
    assert not any(c["text"].rstrip().endswith("Rules") for c in chunks)
    text = "# A\n\nplain English words here.\n\n## B\n\n### C\n\nहिंदी का पाठ यहाँ है।\n"
    chunks = chunks_of_md(text, "sections")
    assert not any(c["text"].rstrip().endswith(("B", "C")) for c in chunks)
    assert any(c["text"].startswith("B\n\nC") or "B\n\nC\n\nहिंदी" in c["text"] for c in chunks)


BARE = (
    "# Alpha\n\nIntro words here for the document. More intro words here to make it long enough.\n\n"
    "# Empty Title\n\n# Beta\n\nBeta text goes here and is long enough to be a chunk of its own, yes.\n"
)


def heading_missing(chunks, headings):
    seen = all_text(chunks) + "\n" + "\n".join(c["metadata"]["heading_path"] for c in chunks)
    return [h for h in headings if h not in seen]


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_a_heading_with_no_body_is_in_a_chunk_in_every_strategy_fix3_d(strategy):
    chunks = chunks_of_md(BARE, strategy)
    assert not heading_missing(chunks, ["Alpha", "Empty Title", "Beta"]), strategy
    # nothing follows: the heading trails the last chunk
    chunks = chunks_of_md(BARE + "\n# Last Title\n", strategy)
    assert not heading_missing(chunks, ["Empty Title", "Last Title"]), strategy
    # nothing but headings
    chunks = chunks_of_md("# One\n\n# Two\n", strategy)
    assert not heading_missing(chunks, ["One", "Two"]), strategy


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_a_bare_heading_before_a_table_or_a_question_leads_it_fix3_d(strategy):
    text = (
        "# Alpha\n\nSome body text.\n\n# Empty\n\n# Rates\n\n"
        + rows_markdown(6)
        + "\n# Q\n\nWhat is this?\n\nAn answer here.\n"
    )
    chunks = chunks_of_md(text, strategy)
    assert not heading_missing(chunks, ["Alpha", "Empty", "Rates", "Q"]), strategy


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
@pytest.mark.parametrize("folder", [GENERATED, DEMO])
def test_every_heading_of_the_reference_files_is_in_a_chunk_in_every_strategy_fix3_d(folder, strategy):
    for path in sorted(folder.iterdir()):
        if path.suffix not in (".md", ".html", ".docx", ".pptx", ".xlsx", ".json", ".csv", ".xml") or (
            path.name == "bomb.xml"
        ):
            continue
        document = read(folder, path.name)
        headings = [
            line.text.strip()
            for line in document.lines()
            if line.role == "heading" and line.text.strip() and not line.excluded
        ]
        chunks = to_chunks(
            document,
            Config(),
            path=path.name,
            choice=choose(describe(document), Config(), Override("*", strategy, None, None)),
        )
        assert not heading_missing(chunks, headings), (path.name, strategy, heading_missing(chunks, headings))


def test_the_summary_of_one_row_says_row_fix3_cleanup():
    chunks = chunks_of_md("# T\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", "sentences", summaries=True)
    (summary,) = of_kind(chunks, "summary")
    assert ": 1 row;" in summary["text"]


@pytest.mark.timing
def test_single_over_many_tables_runs_in_linear_time_fix3_e():
    def make(count):
        return lambda: md(
            "\n\n".join(
                f"## Sec {i}\n\n| a | b |\n|---|---|\n| {i} | x{i} |\n\n# परिभाषाएँ {i}" for i in range(count)
            )
        )

    small, _ = timed(make(800), "single", best=3, max_chars=300)
    large, made = timed(make(3200), "single", best=3, max_chars=300)
    assert large < small * 6.5, (small, large)  # quadratic time gives about 14
    assert len(of_kind(made, "summary")) == 3200


def test_a_table_with_a_caption_is_labelled_and_summarised_by_it_fix3_f():
    html = (
        "<html><body><h1>Top</h1><h2>Tier</h2>"
        "<table><caption>Fees by tier</caption><tr><th>Tier</th><th>Fee</th></tr>"
        "<tr><td>Gold</td><td>10</td></tr></table>"
        "<table><caption>Fees by region</caption><tr><th>Region</th><th>Fee</th></tr>"
        "<tr><td>North</td><td>12</td></tr></table>"
        "<table><tr><th>Plain</th><th>Fee</th></tr><tr><td>X</td><td>1</td></tr></table>"
        "</body></html>"
    )
    document = read_bytes(html.encode(), "fees.html", Config(), engines=[]).document
    for strategy in ("table-rows", "sentences", "single"):
        chunks = chunks_of(document, strategy, summaries=True)
        summaries = [c["text"] for c in of_kind(chunks, "summary")]
        assert any(s.startswith("Fees by tier: 1 row;") for s in summaries), (strategy, summaries)
        assert any(s.startswith("Fees by region: 1 row;") for s in summaries), (strategy, summaries)
        assert any(s.startswith("Tier: 1 row;") for s in summaries), (strategy, summaries)
    chunks = chunks_of(document, "table-rows", summaries=True)
    tables = [c for c in chunks if c["metadata"]["kind"] == "table"]
    assert any("Fees by tier › Fee: 10" in c["embedding_text"] for c in tables)
    assert any("Fees by region › Fee: 12" in c["embedding_text"] for c in tables)


def test_a_definition_chunk_is_the_whole_sentence_that_defines_gate_fix():
    # Task 17 gate: a definition chunk started at the quoted term ("“parent” means ...") and so cut its
    # sentence; it is now the sentence or sentences that hold the definition, from first word to last.
    text = (
        "An adopted child is always treated as your own child. The term “adopted child” includes a child "
        "who was lawfully placed with you for legal adoption. It also covers a foster child.\n\n"
        "For purposes of these rules, the term “parent” means a biological or adoptive parent of a person. "
        "The term “dependent” means someone you support."
    )
    chunks = chunks_of_md(text, "sentences", min_chars=0)
    definitions = sorted(c["text"] for c in of_kind(chunks, "definition"))
    assert definitions == [
        "For purposes of these rules, the term “parent” means a biological or adoptive parent of a person.",
        "The term “adopted child” includes a child who was lawfully placed with you for legal adoption.",
        "The term “dependent” means someone you support.",
    ]
    assert len({c["id"] for c in chunks}) == len(chunks)
    # two terms defined in one sentence make one chunk that lists both
    both = chunks_of_md(
        'The terms "Fee" means the sum due and "Tax" means the levy. Other text follows.', "sentences"
    )
    only = of_kind(both, "definition")
    assert len(only) == 1 and only[0]["metadata"]["terms"] == ["Fee", "Tax"]


def test_a_definition_in_a_long_sentence_is_cut_by_words_fix_round_1_r32():
    # Task 17 fix round 1, changed by R32 in round 3: a definition is always the whole sentence that holds
    # it; a sentence over max_chars is cut by words into pieces that carry chunk.long-sentence, none over
    # max_chars, and together they are the sentence (no fallback keeps the term's own range).
    long = (
        "The Council, having regard to the many representations received, "
        + "and having considered each of them in turn with great care, " * 30
        + "resolves that the term “stall holder” means a person who holds a permit under these rules, "
        "and that every such person shall comply."
    )
    assert len(long) > 1200
    chunks = to_chunks(md(f"# Rules\n\nShort intro sentence here.\n\n{long}\n"), Config(), path="r.md")
    definitions = of_kind(chunks, "definition")
    assert len(definitions) > 1 and all(len(c["text"]) <= 1200 for c in definitions)
    assert definitions[0]["text"].startswith("The Council, having regard")
    assert all("chunk.long-sentence" in c["metadata"]["rules"] for c in definitions)
    assert " ".join(c["text"] for c in definitions).split() == long.split()
    assert all(c["metadata"]["terms"] == ["stall holder"] for c in definitions)
    # a sentence that fits is still widened to its first word
    short = to_chunks(
        md("# R\n\nThe term “stall holder” means a person with a permit. More text.\n"), Config(), path="r.md"
    )
    assert of_kind(short, "definition")[0]["text"] == "The term “stall holder” means a person with a permit."


# The shape of references/names/tuning/real/cuad-sponsorship-11.pdf, written small: numbered definitions in one
# paragraph, the first one long. Until 0.4.2 a sentence end before a clause number ("developed. 2.2") was not one
# to the definition finder, so each definition's text ran on to the paragraph's end.
RIGHTS_ITEMS = (
    "(i) copyright and related rights in original works of authorship and all rights to use and exploit them",
    "(ii) rights in trade marks, service marks, trade names, logos, trade dress and other commercial names",
    "(iii) trade secret rights, including all rights in confidential information and know-how, however held",
    "(iv) patent rights, rights in patentable inventions and processes, utility models and designs",
    "(v) rights in databases, compilations and data collections, and in the selection and arrangement of them",
    "(vi) moral rights, rights of attribution and integrity, and rights to object to any distortion of a work",
    "(vii) rights in domain names, social media handles and similar identifiers registered in any country",
    "(viii) any other intellectual property rights of every kind and nature throughout the world, whether "
    "arising by operation of law, by contract, by licence or otherwise, in any form now known or later developed",
)
SPONSORSHIP_SHAPE = (
    "# Agreement\n\nThe parties agree as follows. When used in this Agreement, the following terms have the "
    "following meanings: 2.1 “Rights” means rights protecting or governing intellectual property, including: "
    + "; ".join(RIGHTS_ITEMS)
    + ". 2.2 “Marks” means the trade marks set out in Schedule 1, with any artwork, slogan and design of the"
    " Sponsor. 2.3 “Venue Marks” means the trade marks of the Venue set out in Schedule 2, including its name"
    " and logos.\n"
)


def test_a_long_definition_is_not_cut_into_the_next_definitions_chunk_cuad_sponsorship_shape():
    # Until CHUNKING_VERSION 2, "Rights" (2.1 to the paragraph's end, over max_chars) was cut in two, and its
    # second piece was exactly "Marks" (2.2 to the end): two chunks, one id. Each definition chunk now stops
    # before the sentence in which the paragraph's next definition begins, and the
    # finder ends each definition with its own sentence, before the next clause number (both 0.4.2).
    document = md(SPONSORSHIP_SHAPE)
    finder = {d.term: d.text for d in describe(document).structure.definitions}
    assert finder["Rights"].endswith("in any form now known or later developed.")
    assert finder["Marks"] == (
        "“Marks” means the trade marks set out in Schedule 1, with any artwork, slogan and design of the Sponsor."
    )
    chunks = to_chunks(document, Config(), path="notes.md")
    assert len({c["id"] for c in chunks}) == len(chunks)
    definitions = {c["metadata"]["terms"][0]: c for c in of_kind(chunks, "definition")}
    assert all(len(c["metadata"]["terms"]) == 1 for c in definitions.values())
    assert definitions["Rights"]["text"].startswith("When used in this Agreement, the following terms")
    assert definitions["Rights"]["text"].endswith("in any form now known or later developed.")
    assert definitions["Marks"]["text"] == (
        "2.2 “Marks” means the trade marks set out in Schedule 1, with any artwork, slogan and design of the"
        " Sponsor."
    )
    assert definitions["Venue Marks"]["text"] == (
        "2.3 “Venue Marks” means the trade marks of the Venue set out in Schedule 2, including its name and logos."
    )
    assert all(c["metadata"]["part_of"] == "" for c in definitions.values())
    # where "Rights" alone is over max_chars, its pieces stop before 2.2 as well
    small = to_chunks(document, Config(chunk_chars=600), path="notes.md")
    assert len({c["id"] for c in small}) == len(small)
    rights = [c for c in of_kind(small, "definition") if c["metadata"]["terms"] == ["Rights"]]
    assert len(rights) > 1 and rights[-1]["text"].endswith("later developed.")
    assert not any("“Marks” means" in c["text"] for c in rights)


def test_definitions_that_begin_in_one_sentence_are_one_set_of_pieces():
    # Two terms defined in one sentence make one chunk (Task 17); the same holds when the finder ends them in
    # different places. Here it ends "Fee" at "Rs." and runs "Levy" on over the semicolon before "3.1", so
    # "Levy" was over max_chars and cut, and its first piece was exactly "Fee": two chunks, one id. Definitions
    # that begin in one sentence are now cut together, from that sentence to the furthest end, and each piece
    # lists them all.
    text = (
        "# Rules\n\nThese rules apply to every stall in the market and to every person who holds a permit. "
        "In these rules “Fee” means the sum of Rs. Five hundred for each week and “Levy” means the charge on "
        "each stall; 3.1 the holder pays the levy within thirty days of each written demand from the council, "
        "at its office. More rules follow in the next part.\n"
    )
    finder = {d.term: d.text for d in describe(md(text)).structure.definitions}
    assert finder == {
        "Fee": "“Fee” means the sum of Rs.",
        "Levy": "“Levy” means the charge on each stall; 3.1 the holder pays the levy within thirty days of each "
        "written demand from the council, at its office.",
    }
    chunks = chunks_of_md(text, "sentences", max_chars=200, min_chars=0)
    assert len({c["id"] for c in chunks}) == len(chunks)
    definitions = of_kind(chunks, "definition")
    assert [c["metadata"]["terms"] for c in definitions] == [["Fee", "Levy"], ["Fee", "Levy"]]
    assert [c["metadata"]["part_of"] for c in definitions] == ["1/2", "2/2"]
    assert definitions[0]["text"].startswith("In these rules “Fee” means")
    assert definitions[1]["text"].startswith("3.1 the holder pays the levy")


@pytest.mark.timing
def test_many_definitions_in_one_paragraph_cost_linear_time_fix_round_1():
    # Task 17 fix round 1: sentences() was run again over the paragraph for every definition.
    import time

    def took(k):
        text = "# T\n\n" + " ".join(f"“term{i}” means item number {i} of the set." for i in range(k)) + "\n"
        document = md(text)
        runs = []
        for _ in range(3):  # the fastest of three runs: a short run is easily disturbed
            start = time.perf_counter()
            chunks = to_chunks(document, Config(), path="t.md")
            runs.append(time.perf_counter() - start)
            assert len(of_kind(chunks, "definition")) == k
        return min(runs)

    small, large = took(250), took(1000)
    assert large < 8 * max(small, 0.02)  # linear is about 4x; the quadratic work was about 16x


def test_a_definition_over_max_chars_is_cut_at_whole_sentences_fix_round_2():
    # Task 17 fix round 2: a definition whose own range is longer than max_chars (short clauses, so no
    # one long sentence) was one oversize chunk that began mid-sentence and carried no rule.
    clauses = "; ".join(
        f"({i}) a payment of {i} hundred pounds made to the holder of a permit under rule {i}"
        for i in range(1, 30)
    )
    text = f"In these rules the term “income” means the total of: {clauses}.\n\nAnother sentence."
    assert len(text) > 2000
    chunks = to_chunks(md(f"# Rules\n\n{text}\n"), Config(), path="r.md")
    definitions = of_kind(chunks, "definition")
    assert definitions and all(len(c["text"]) <= 1200 for c in definitions)
    assert definitions[0]["text"].startswith("In these rules the term “income”")
    assert all(c["text"][-1] in ".;" for c in definitions)


def test_an_anchor_is_repeated_only_where_its_room_holds_the_widest_word_of_the_text_r34():
    # a 255-character question leaves 43 characters beside it at 300; a 60-character word does not
    # fit there, so the question is not repeated (the word would be cut), and no later piece starts with it
    question = "Q. " + ("Why does the office need this " * 12)[:250].rstrip() + "?"
    assert 300 - len(question) - 2 < 60
    word = "x" * 60
    answer = "A. " + " ".join(f"{word}{i}" if i % 5 == 0 else f"word{i}" for i in range(60)) + "."
    chunks = chunks_of_md(f"{question}\n\n{answer}\n", "question-answer", max_chars=300, min_chars=100)
    assert chunks[0]["text"].startswith(question)
    assert not any(c["text"].startswith(question) for c in chunks[1:])
    assert all(c["metadata"]["chars"] <= 300 + len(question) for c in chunks[:1])
    assert all(c["metadata"]["chars"] <= 300 for c in chunks[1:])
    joined = " ".join(c["text"] for c in chunks)
    assert all(token in joined.split() for token in answer.split())  # no word cut

    # a room under 12 characters repeats nothing, whatever the words
    short = "Q. " + ("Why does the office need this " * 12)[:287].rstrip() + "?"
    assert 300 - len(short) - 2 < 12
    chunks = chunks_of_md(
        f"{short}\n\nA. " + " ".join(["word"] * 80) + ".\n", "question-answer", max_chars=300, min_chars=100
    )
    assert len(chunks) < 8
    assert not any(c["text"].startswith(short) for c in chunks[1:])


@pytest.mark.timing
def test_joining_small_pieces_takes_time_in_line_with_the_pieces():
    """Fault E9: the text pieces that are kept were counted again for every piece, so 16,000 paragraphs took a
    quarter of a minute. Eight times the pieces take 8 times as long."""
    from ragnaroq.chunking.pieces import join_small

    document = md("\n\n".join(f"Rule {n} of the harbour says who may berth. " * 6 for n in range(16_000)))
    context = StrategyContext(document, [], None, None, plan(document, "sentences"), Config())
    paras = paragraphs(document)

    def seconds(count: int) -> float:
        made = [
            Piece("text", [(para, 0, len(para.text))], para.text, para.text, "", "", ())
            for para in paras[:count]
        ]
        times = []
        for _ in range(3):
            start = time.process_time()
            assert len(join_small(context, list(made))) == count
            times.append(time.process_time() - start)
        return min(times)

    assert len(paras) == 16_000
    assert seconds(16_000) < 24 * max(seconds(2_000), 0.01)
