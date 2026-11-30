"""Places where issuers and parties are named: the lines a model (or a rule) reads for names."""

import time
from pathlib import Path

import pytest
from test_describe import lines_document, md_document

from ragnaroq.anchors import PdfAnchor
from ragnaroq.config import Config
from ragnaroq.readers import read_bytes
from ragnaroq.semantic import paragraphs
from ragnaroq.semantic import places as places_module
from ragnaroq.semantic.places import (
    ABBREVIATIONS,
    BETWEEN_PAGES,
    BETWEEN_SENTENCES,
    BETWEEN_SHARE,
    CAPS_STOPS,
    DEFINITIONS,
    ISSUED_BY_SENTENCES,
    ISSUING_CUES,
    LINKS,
    MODEL_INPUT_CHARS,
    NAME_CHARS,
    NAME_WORDS,
    OPENERS,
    OPENING_CHARS,
    OPENING_LINES,
    OPENING_STOP_WORDS,
    PARTICLES,
    QUOTES,
    SIGNATURE_CHARS,
    SIGNATURE_CUES,
    SIGNATURE_LINES,
    SOFT_OPENERS,
    STOP_WORDS,
    SUFFIXES,
    TERM_CHARS,
    Passage,
    Place,
    model_input,
    places,
    read_passages,
    role_definitions,
    spelled_out,
)
from ragnaroq.semantic.shape import shape

GENERATED = Path(__file__).parent.parent / "references" / "chunking" / "generated"


def kind(found, name):
    """The first place of that kind."""
    for place in found:
        if place.kind == name:
            return place
    raise AssertionError(f"no {name} place in {[p.kind for p in found]}")


def kinds(found):
    return [p.kind for p in found]


def texts(place):
    return [p.text for p in place.passages]


def read_md(text):
    pytest.importorskip("markdown_it")
    return read_bytes(text.encode(), "a.md", Config(), engines=[]).document


def paged(*pages):
    """A document of pages, each `(kind, text)`: the text's blank-line separated blocks are its lines."""
    document = md_document("x")
    shell = document.pages[0]
    result = []
    for number, (page_kind, text) in enumerate(pages, 1):
        page = shell.model_copy(deep=True)
        page.number, page.kind = number, page_kind
        page.lines = md_document(text).pages[0].lines
        for line in page.lines:
            line.id, line.page = f"p{number}{line.id}", number
            line.anchor = PdfAnchor(page=number, box=line.anchor.box)
        result.append(page)
    document.pages = result
    return document


def big_document():
    """Every place over its cap."""
    letterhead = [f"Letterhead line {k}" for k in range(15)]
    body = (
        "This notice is issued by Acme Limited. It is published by the Board. Prepared by Fred Jones. "
        "By order of the Council. On behalf of the Trust. "
        + "This agreement is made between Acme Ltd and Beta Corp. " * 5
        + " ".join(f'Party{k} Ltd (the "Role{k}") is a party.' for k in range(14))
    )
    tail = [f"Name: Signer {k}" for k in range(20)]
    return md_document("\n\n".join([*letterhead, body, *tail]))


# --- the opening -------------------------------------------------------------------------------------


def test_the_opening_is_the_letterhead_lines_before_the_first_long_paragraph():
    doc = md_document(
        "ACME LTD\n\n12 High Street, London\n\n# Notice of supply\n\n" + "This notice " * 20 + "applies."
    )
    assert texts(kind(places(doc), "opening")) == ["ACME LTD", "12 High Street, London", "Notice of supply"]
    assert kind(places(doc), "opening").passages[0].line_ids == ("l0",)


def test_the_opening_stops_at_a_body_paragraph_of_more_than_thirty_words():
    thirty = " ".join(["word"] * 30)
    doc = md_document(f"ACME\n\n{thirty}\n\n{thirty} more\n\nAfter")
    assert texts(kind(places(doc), "opening")) == ["ACME", thirty]


def test_the_opening_holds_twelve_lines_and_a_thousand_characters():
    doc = md_document("\n\n".join(f"Line {k}" for k in range(30)))
    assert len(kind(places(doc), "opening").passages) == OPENING_LINES == 12
    block = "x" * 400
    doc = md_document("\n\n".join([block, block, block, "short"]))
    assert texts(kind(places(doc), "opening")) == [block, block]  # the third would pass 1,000
    huge = md_document("ACME\n\n" + "y" * (OPENING_CHARS + 1) + "\n\nAfter")
    assert texts(kind(places(huge), "opening")) == ["ACME"]  # a line that alone passes the cap ends it


def test_a_table_at_the_start_of_a_document_adds_its_cell_lines_to_the_opening():
    doc = read_md("| Name | Address |\n|---|---|\n| ACME LTD | 12 High Street |\n\nShort line.\n")
    opening = kind(places(doc), "opening")
    assert texts(opening) == ["Name", "Address", "ACME LTD", "12 High Street", "Short line."]
    line = next(line for line in doc.lines() if line.text == "ACME LTD")
    cell = opening.passages[2]
    assert cell.line_ids == (line.id,) and cell.resolve(0, 4) == [(line, 0, 4)]


def test_a_decks_opening_is_its_first_slide_and_a_sheets_its_first_rows():
    long_body = " ".join(["word"] * 40)
    deck = paged(("slide", f"# Title slide\n\nSpeaker\n\n{long_body}"), ("slide", "# Second slide\n\nMore"))
    assert texts(kind(places(deck), "opening")) == ["Title slide", "Speaker", long_body]
    pptx = read_bytes(
        (GENERATED / "deck.pptx").read_bytes(), "deck.pptx", Config(), engines=[], base=GENERATED
    )
    assert texts(kind(places(pptx.document), "opening"))[0] == "Welcome to Customer Care Training"
    assert {p.line_ids[0] for p in kind(places(pptx.document), "opening").passages} <= {
        line.id for line in pptx.document.pages[0].lines
    }
    sheet = read_md("| Code | Price |\n|---|---|\n| A1 | 5 |\n| B2 | 6 |\n")
    sheet.pages[0].kind = "sheet"
    assert texts(kind(places(sheet), "opening")) == ["Code", "Price", "A1", "5", "B2", "6"]
    xlsx = read_bytes(
        (GENERATED / "rates.xlsx").read_bytes(), "rates.xlsx", Config(), engines=[], base=GENERATED
    )
    opening = kind(places(xlsx.document), "opening")
    assert len(opening.passages) == OPENING_LINES and opening.passages[0].text == "Code"


# --- issued-by and between ----------------------------------------------------------------------------


def test_an_issued_by_sentence_holds_a_cue_on_word_boundaries_in_any_case():
    doc = md_document(
        "Body para one.\n\n"
        "The rules are Issued By the Ministry of Works. Nothing here. "
        "It was unpublished by nobody. It is PREPARED BY Sam. A sentence with on behalf of Acme in it."
    )
    found = kind(places(doc), "issued-by")
    assert texts(found) == [
        "The rules are Issued By the Ministry of Works.",
        "It is PREPARED BY Sam.",
        "A sentence with on behalf of Acme in it.",
    ]


def test_issued_by_and_between_keep_at_most_three_sentences_each():
    found = places(big_document())
    assert len(kind(found, "issued-by").passages) == ISSUED_BY_SENTENCES == 3
    assert len(kind(found, "between").passages) == BETWEEN_SENTENCES == 3
    assert texts(kind(found, "issued-by"))[0] == "This notice is issued by Acme Limited."


def test_between_sentences_follow_the_rule_on_word_boundaries():
    def between(sentence):
        found = places(md_document(f"Heading line.\n\n{sentence}"))
        return [p for p in found if p.kind == "between"]

    assert between("This agreement is between Acme Ltd and Beta Corp.")
    assert between("THIS AGREEMENT IS BETWEEN ACME LTD AND BETA CORP.")
    assert between("It is by and between Acme and Beta.")
    assert between("This lease is made between Acme Ltd, Beta Corp.")  # made ... between, no "and"
    assert between("The parties entered into a deal between Acme Ltd, Beta Corp.")
    assert not between("A betweenness measure and a band.")
    assert not between("Between the walls Anderson sat.")  # "and" absent: Anderson is not the word
    assert not between("The and came before between.")
    assert between("Between 5 and 6 pm.")  # a plain between ... and counts


def test_by_and_between_counts_alone_with_any_whitespace():
    def between(sentence):
        return "between" in kinds(places(md_document(f"Heading line.\n\n{sentence}")))

    assert between("This lease is by and between Acme, Beta.")  # no later "and"
    assert between("This lease is by  and\nbetween Acme, Beta.")
    assert between("This lease is BY\tAND   BETWEEN Acme, Beta.")
    assert not between("This lease is by andbetween Acme, Beta.")
    assert not between("This lease is bay and between Acme, Beta.")
    assert not between("This lease is by or between Acme, Beta.")


def test_a_between_sentence_counts_only_near_the_start():
    sentence = "This agreement is between Acme Ltd and Beta Corp."
    filler = "f" * 100
    # past the first fifth of the characters and past page 3: not counted
    late = paged(*[("native", filler)] * 3, ("native", filler), ("native", filler), ("native", sentence))
    assert "between" not in kinds(places(late))
    # page 3 counts even though it is beyond the first fifth of the characters
    third = paged(("native", filler), ("native", filler), ("native", sentence), *[("native", filler)] * 6)
    assert texts(kind(places(third), "between")) == [sentence]
    fourth = paged(
        ("native", filler),
        ("native", filler),
        ("native", filler),
        ("native", sentence),
        *[("native", filler)] * 6,
    )
    assert "between" not in kinds(places(fourth))
    # a paragraph starting in the first fifth of the characters counts even on page 4
    early = paged(
        ("native", filler),
        ("native", filler),
        ("native", filler),
        ("native", sentence),
        ("native", "z" * 5000),
    )
    assert texts(kind(places(early), "between")) == [sentence]


# --- role definitions ---------------------------------------------------------------------------------


def test_role_definitions_take_the_three_bracket_forms():
    found = role_definitions(
        'Acme Ltd (the "Contractor") and Beta Corp ("Buyer") and Gamma plc (hereinafter “the Supplier”)'
    )
    assert [(d.name, d.term) for d in found] == [
        ("Acme Ltd", "Contractor"),
        ("Beta Corp", "Buyer"),
        ("Gamma plc", "Supplier"),
    ]
    text = 'Acme Ltd (the "Contractor")'
    (d,) = role_definitions(text)
    assert text[d.start : d.end] == "Acme Ltd"
    (d,) = role_definitions("Omega Inc. (“Licensee”)")
    assert (d.name, d.term) == ("Omega Inc.", "Licensee")


def test_a_role_definition_name_starts_with_a_capital_and_stops_at_and():
    assert [d.name for d in role_definitions('made between Acme Ltd and Beta Corp ("Buyer")')] == [
        "Beta Corp"
    ]


def test_the_name_scan_follows_its_rules():
    def names(text):
        return [d.name for d in role_definitions(text)]

    assert names('the Bank of India (the "Bank")') == ["Bank of India"]  # leading "the" is dropped
    assert names('for the Reserve Bank of India & Sons Ltd ("RBI")') == ["Reserve Bank of India & Sons Ltd"]
    assert names('Acme, Beta Corp ("B")') == ["Beta Corp"]  # stops at a comma
    assert names('Acme, Inc. ("A")') == ["Acme, Inc."]  # a legal suffix keeps its comma
    assert names('Acme Ltd, ("A")') == ["Acme Ltd"]
    assert names('signed by the undersigned Acme Ltd ("A")') == ["Acme Ltd"]  # a lower-case word stops it
    assert names('(the "Contractor")') == []  # no name
    assert names('one Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve ("X")') == []  # R11: the cap
    assert names("A word (not a definition) and (the “Fox”)") == []
    assert names('Section 5. Acme Ltd ("A")') == ["Acme Ltd"]  # a sentence end stops it


def test_the_definition_place_has_one_passage_for_each_definition():
    doc = md_document(
        'Heading\n\nThis is Acme Ltd (the "Seller") and Beta Corp ("Buyer"). Third, Gamma plc ("G").'
    )
    place = kind(places(doc), "definition")
    assert [(d.name, d.term) for d in place.definitions] == [
        ("Acme Ltd", "Seller"),
        ("Beta Corp", "Buyer"),
        ("Gamma plc", "G"),
    ]
    assert len(place.passages) == 3
    assert place.passages[0].text == place.passages[1].text  # a sentence with two definitions is repeated
    for passage, d in zip(place.passages, place.definitions, strict=True):
        assert passage.text[d.start : d.end] == d.name
    assert place.text == "\n".join(texts(place))


def test_a_definition_place_keeps_ten():
    assert len(kind(places(big_document()), "definition").definitions) == DEFINITIONS == 10
    assert len(kind(places(big_document()), "definition").passages) == 10


def glossary(paras, document):
    return [(d.term, d.start, d.end) for d in shape(paras, document).definitions]


def test_role_definitions_leave_the_glossary_as_it_was():
    for name in ("contract.docx", "notice.pdf", "faq.docx", "manual.md", "manual.html", "table.json"):
        document = read_bytes(
            (GENERATED / name).read_bytes(), name, Config(), engines=[], base=GENERATED
        ).document
        paras = paragraphs(document)

        before = glossary(paras, document)
        places(document, paras)
        assert glossary(paras, document) == before
        if name == "contract.docx":
            assert [t for t, _, _ in before][:2] == ["Client", "Contractor"]


# --- spelled out ----------------------------------------------------------------------------------------


def test_spelled_out_acronyms_both_ways():
    text = "the Central Board of Direct Taxes (CBDT) and IRS (Internal Revenue Service)"
    found = spelled_out(text)
    assert [(f, a) for f, a, *_ in found] == [
        ("Central Board of Direct Taxes", "CBDT"),
        ("Internal Revenue Service", "IRS"),
    ]
    assert [text[s:e] for _, _, s, e in found] == [
        "Central Board of Direct Taxes",
        "Internal Revenue Service",
    ]


def test_spelled_out_takes_the_quoted_form_and_only_two_to_eight_capitals():
    assert [(f, a) for f, a, *_ in spelled_out('Inland Revenue Service (the "IRS")')] == [
        ("Inland Revenue Service", "IRS")
    ]
    assert spelled_out("Total Cost (A) and Other Cost (ABCDEFGHI) and Tax (Gst)") == []


# --- signature -------------------------------------------------------------------------------------------


def test_the_signature_is_the_last_lines_and_cue_lines():
    blocks = [f"Exhibit line {k}" for k in range(30)]
    blocks[5], blocks[4] = "By: John Smith", "For Acme Ltd"
    found = kind(places(md_document("\n\n".join(blocks))), "signature")
    # the cue line and the line above it, then the last lines to fill the 15; in document order
    assert texts(found) == ["For Acme Ltd", "By: John Smith", *[f"Exhibit line {k}" for k in range(17, 30)]]
    assert len(found.passages) == SIGNATURE_LINES == 15
    assert found.passages[1].line_ids == ("l5",)


def test_signature_cues_match_at_the_start_of_a_line_in_any_case():
    blocks = ["Intro"] + [f"Plain {k}" for k in range(25)]
    blocks[3], blocks[2] = "NAME: Jo Bloggs", "Above"
    blocks[7] = "Please sign by: Friday"  # not at the start
    blocks[9] = "Authorized Signatory"
    blocks[10] = "Signed and sealed"
    blocks[12] = "For and on behalf of Acme"
    blocks[14] = "Title: Director"
    got = texts(kind(places(md_document("\n\n".join(blocks))), "signature"))
    for cued in ("NAME: Jo Bloggs", "Above", "Authorized Signatory", "Signed and sealed"):
        assert cued in got  # cue lines (and the line above) come before the trailing lines
    for cued in ("For and on behalf of Acme", "Title: Director"):
        assert cued in got
    assert "Please sign by: Friday" not in got
    assert len(got) == SIGNATURE_LINES
    assert got[-1] == "Plain 24"  # filled from the end


def test_cue_lines_nearest_the_end_come_first_under_the_one_cap():
    blocks = [f"By: Signer {k}" if k % 4 == 0 else f"Line {k}" for k in range(40)]
    got = texts(kind(places(md_document("\n\n".join(blocks))), "signature"))
    # seven cue lines with the line above each, then the eighth cue line; none of the trailing lines
    assert len(got) == 15 and got[0] == "By: Signer 8" and got[1] == "Line 11" and "Line 35" in got
    assert "Line 7" not in got and "By: Signer 4" not in got and "Line 39" not in got
    assert got == sorted(got, key=blocks.index)  # document order
    # the cap holds in characters, too
    wide = md_document("\n\n".join(["w" * 400] * 5 + ["By: X"]))
    assert sum(len(t) for t in texts(kind(places(wide), "signature"))) <= 1000


def test_a_line_that_alone_passes_the_signature_cap_is_skipped_and_the_rest_still_read():
    blocks = [f"Line {k}" for k in range(20)] + ["x" * (SIGNATURE_CHARS + 1)]
    got = texts(kind(places(md_document("\n\n".join(blocks))), "signature"))
    assert "x" * (SIGNATURE_CHARS + 1) not in got
    assert got == [f"Line {k}" for k in range(5, 20)]


def test_a_signature_cue_is_a_whole_word():
    blocks = [f"Line {k}" for k in range(30)]
    blocks[3], blocks[2] = "Signedness of the counters", "Above one"
    blocks[8], blocks[7] = "Signed: Jo Bloggs", "Above two"
    got = texts(kind(places(md_document("\n\n".join(blocks))), "signature"))
    assert "Signed: Jo Bloggs" in got and "Above two" in got
    assert "Signedness of the counters" not in got and "Above one" not in got


def test_a_signature_laid_out_as_a_table_is_read_from_its_cells():
    doc = read_md(
        "# Contract\n\nTerms apply.\n\n| Party | Signature |\n|---|---|\n| By: Alice | Name: Bob |\n"
    )
    found = kind(places(doc), "signature")
    assert texts(found)[-4:] == ["Party", "Signature", "By: Alice", "Name: Bob"]
    cell = found.passages[-2]
    line = next(line for line in doc.lines() if line.text == "By: Alice")
    assert cell.line_ids == (line.id,) and cell.resolve(0, 2) == [(line, 0, 2)]


# --- grounding, order and status ---------------------------------------------------------------------------


def test_a_passage_spanning_lines_maps_a_range_back_to_them():
    doc = lines_document(["This is issued by Acme", "Ltd on 5 May. Next one."])
    (passage,) = kind(places(doc), "issued-by").passages
    assert passage.text == "This is issued by Acme Ltd on 5 May." and passage.line_ids == ("l0", "l1")
    lines = {line.id: line for line in doc.lines()}
    pieces = passage.resolve(0, len(passage.text))
    assert [line.id for line, _, _ in pieces] == ["l0", "l1"]
    assert "".join(lines[line.id].text[s:e] for line, s, e in pieces) == "This is issued by AcmeLtd on 5 May."
    ((line, s, e),) = passage.resolve(passage.text.index("Ltd"), passage.text.index("Ltd") + 3)
    assert (line.id, line.text[s:e]) == ("l1", "Ltd")


def test_places_come_in_document_order_one_for_each_kind():
    filler = [f"Exhibit line {k}" for k in range(20)]
    doc = md_document(
        "\n\n".join(
            [
                "ACME LTD",
                'This is Beta Corp ("Buyer"). It is issued by Acme Limited. And more words follow here to '
                "end the opening for sure because it is long enough to pass thirty words in total.",
                *filler,
                "Signed: Jo",
            ]
        )
    )
    found = places(doc)
    assert kinds(found) == ["opening", "definition", "issued-by", "signature"]
    assert len({p.kind for p in found}) == len(found)
    first = {p.kind: p.passages[0].text for p in found}
    assert (
        first["definition"].startswith("This is Beta Corp")
        and first["issued-by"] == "It is issued by Acme Limited."
    )
    assert kinds(places(md_document(""))) == []


def test_flagged_lines_stay_in_the_places():
    doc = md_document("ACME LTD\n\nSecond line", status="flagged")
    assert texts(kind(places(doc), "opening")) == ["ACME LTD", "Second line"]


def test_excluded_lines_are_in_no_place():
    doc = md_document('ACME LTD\n\nThis is issued by Acme Ltd (the "Issuer").\n\nSigned: Jo')
    for line in doc.pages[0].lines:
        line.excluded = "script:Deva"
    assert places(doc) == []
    doc = md_document('ACME LTD\n\nSecret Co (the "X")\n\nVisible')
    doc.pages[0].lines[1].excluded = "script:Deva"
    found = places(doc)
    assert all("Secret" not in p.text for p in found) and "definition" not in kinds(found)


# --- the model input ------------------------------------------------------------------------------------------


def passage(text, line="l0"):
    return Passage(text, (line,), lambda s, e: [])


def test_the_model_input_is_capped_and_marked():
    text = model_input(places(big_document()))
    assert len(text) <= MODEL_INPUT_CHARS and text.startswith("[opening]\n")
    assert "\n[issued-by]\n" in text or "[issued-by]\n" in text
    assert model_input(places(md_document(""))) == "" and model_input([]) == ""


def test_the_model_input_writes_each_marker_then_its_passages_one_to_a_line():
    found = [
        Place("opening", (passage("A", "l0"), passage("B", "l1"))),
        Place("signature", (passage("C", "l2"),)),
    ]
    assert model_input(found) == "[opening]\nA\nB\n[signature]\nC"


def test_a_passage_appears_once_by_its_lines_and_text_not_by_equality():
    one = Place("opening", (Passage("A", ("l0",), lambda s, e: []),))
    two = Place("issued-by", (Passage("A", ("l0",), lambda s, e: [(None, s, e)]), passage("B", "l1")))
    assert one.passages[0] != two.passages[0]  # the resolvers differ
    assert model_input([one, two]) == "[opening]\nA\n[issued-by]\nB"
    only = Place("between", (Passage("A", ("l0",), lambda s, e: []),))
    assert model_input([one, only]) == "[opening]\nA"  # a place with nothing new adds no marker
    other_lines = Place("between", (Passage("A", ("l9",), lambda s, e: []),))
    assert model_input([one, other_lines]) == "[opening]\nA\n[between]\nA"


def test_the_model_input_adds_whole_passages_only():
    full = "x" * (MODEL_INPUT_CHARS - len("[opening]\n") - 1)
    found = [
        Place("opening", (passage(full, "l0"), passage("tail", "l1"))),
        Place("signature", (passage("s", "l2"),)),
    ]
    text = model_input(found)
    assert text == "[opening]\n" + full  # "tail" would pass the cap; the marker and "s" would, too
    assert model_input([Place("opening", (passage("y" * MODEL_INPUT_CHARS),))]) == ""  # none fits: no marker
    exact = "z" * (MODEL_INPUT_CHARS - len("[opening]\n"))
    assert model_input([Place("opening", (passage(exact),))]) == "[opening]\n" + exact


# --- hostile text -------------------------------------------------------------------------------------------


def test_every_cap_holds_on_hostile_text_in_linear_time():
    blocks = [
        "L" * 200_000,  # a first line that alone passes every cap
        "between " * 25_000,  # no "and" anywhere
        "This is made between A and B. " * 10_000,
        'Acme Ltd ("Buyer") ' * 5_000,
        "W" * 200_000 + ' ("T")' * 5_000,
        "issued by " * 20_000,
        "Last line",
    ]
    doc = md_document("\n\n".join(blocks))
    start = time.perf_counter()
    found = places(doc)
    assert time.perf_counter() - start < 2
    assert len(kind(found, "between").passages) <= BETWEEN_SENTENCES
    assert len(kind(found, "issued-by").passages) <= ISSUED_BY_SENTENCES
    assert len(kind(found, "definition").definitions) <= DEFINITIONS
    assert len(kind(found, "signature").passages) <= SIGNATURE_LINES
    assert "opening" not in kinds(found)  # the first line alone passes the cap and ends it
    assert len(model_input(found)) <= MODEL_INPUT_CHARS


def test_the_name_scan_is_bounded_by_two_hundred_characters():
    start = time.perf_counter()
    found = role_definitions("Z" * 200_000 + ' ("T")' * 5_000 + ' Acme Ltd ("Buyer")' * 5_000)
    assert time.perf_counter() - start < 2
    assert {d.name for d in found} == {"Acme Ltd"} and len(found) == 5_000
    assert [d.name for d in role_definitions("Z" * 150 + ' ("T")')] == ["Z" * 150]
    assert [d.name for d in role_definitions("Z" * 150 + ' Acme ("T")')] == ["Z" * 150 + " Acme"]
    assert role_definitions("Z" * 300 + ' ("T")') == []  # a name over 200 characters is not taken
    assert role_definitions("Z" * 300 + ' Acme ("T")') == []  # nor its last words alone
    start = time.perf_counter()
    assert len(spelled_out("Zed " * 50_000 + "(ZED) " * 5_000)) <= 55_000
    assert time.perf_counter() - start < 2


def test_the_constants_and_cue_lists_are_the_specified_ones():
    assert (OPENING_LINES, OPENING_CHARS, OPENING_STOP_WORDS) == (12, 1000, 30)
    assert (ISSUED_BY_SENTENCES, BETWEEN_SENTENCES, BETWEEN_SHARE, BETWEEN_PAGES, DEFINITIONS) == (
        3, 3, 0.2, 3, 10,
    )  # fmt: skip
    assert (SIGNATURE_LINES, SIGNATURE_CHARS, MODEL_INPUT_CHARS) == (15, 1000, 4000)
    assert ISSUING_CUES == ("issued by", "published by", "prepared by", "by order of", "on behalf of")
    assert SIGNATURE_CUES == (
        "signed", "for and on behalf of", "by:", "name:", "title:", "authorised signatory", "authorized signatory",
    )  # fmt: skip
    assert LINKS == {"of", "the", "for"}
    assert PARTICLES == {
        "de", "del", "della", "der", "des", "di", "du", "da", "das", "do", "dos", "la", "le", "van", "von",
    }  # fmt: skip
    assert SUFFIXES == {
        "ltd", "limited", "inc", "incorporated", "plc", "llc", "llp", "lp", "pvt", "private", "co", "company",
        "corp", "corporation", "gmbh", "ag", "sa", "nv", "bv", "pty", "pte", "sdn", "bhd", "na", "ltda", "srl",
        "spa", "kk", "oy", "ab", "se", "sas", "sarl", "pc", "pllc", "cv",
    }  # fmt: skip
    assert ABBREVIATIONS == {
        "mfg", "mfrs", "bros", "intl", "assn", "assoc", "assocs", "ind", "inds", "dept", "univ", "natl",
        "svcs", "mgmt", "hldgs", "cos", "grp", "tech", "ins", "cap", "gen", "cia", "cie", "labs", "sys", "fin",
        "med", "prods", "st", "mt", "ft",
    }  # fmt: skip
    assert STOP_WORDS == {"and", "or", "between", "among", "amongst"}
    assert CAPS_STOPS == {
        "BY", "WITH", "TO", "FROM", "INTO", "IN", "ON", "AT", "AS", "IS", "ARE", "WAS", "MADE", "ENTERED",
        "EXECUTED", "DATED", "UNDER", "UPON", "HEREBY",
    }  # fmt: skip
    assert OPENERS == {
        "this", "that", "these", "those", "each", "every", "both", "either", "neither", "any", "all", "such",
        "said", "whereas", "when", "where", "while", "if", "unless", "once", "now", "then", "later", "after",
        "before", "following", "notwithstanding", "pursuant",
    }  # fmt: skip
    assert SOFT_OPENERS == {"by", "with", "from", "to", "upon", "under"}
    assert (NAME_WORDS, NAME_CHARS, TERM_CHARS, QUOTES) == (10, 200, 60, '"“”')


def test_each_issuing_and_signature_cue_is_matched():
    for cue in ISSUING_CUES:
        doc = md_document(f"Heading\n\nThis report is {cue} Acme Group today.")
        assert len(kind(places(doc), "issued-by").passages) == 1, cue
    for cue in SIGNATURE_CUES:
        lines = ["Heading"] + [f"Body line {k}" for k in range(30)]
        lines.insert(5, f"{cue} Somebody")
        doc = md_document("\n\n".join(lines))
        assert f"{cue} Somebody" in texts(kind(places(doc), "signature")), cue


def test_role_definitions_after_a_bracket_free_paragraph_are_kept():
    full = "Issued by Acme. Published by Beta. Prepared by Gamma. Made between Acme and Beta. "
    full += "Made between Cee and Dee. Made between Eee and Eff."
    doc = md_document(
        f'Heading\n\n{full}\n\nA plain paragraph with no brackets.\n\nlater Gamma Ltd (the "Supplier") agrees.'
    )
    found = kind(places(doc), "definition")
    assert [(d.name, d.term) for d in found.definitions] == [("Gamma Ltd", "Supplier")]
    text = (
        "Issued by Alpha Group. Published by Beta Group. Prepared by Gamma Group. "
        + "This is made between Xylo and Yoyo. " * 3
    )
    doc = md_document(
        text + '\n\nNo brackets here.\n\nAcme Ltd (the "Seller") and Beta Corp ("Buyer") agree.'
    )
    found = kind(places(doc), "definition")
    assert [d.term for d in found.definitions] == ["Seller", "Buyer"]


def test_abbreviations_in_a_name_do_not_cut_it():
    def names(text):
        return [d.name for d in role_definitions(text)]

    assert names('Smith Bros. ("Seller")') == ["Smith Bros."]
    assert names('Acme Mfg. Co ("A")') == ["Acme Mfg. Co"]
    assert names('U.S. Steel Corp ("X")') == ["U.S. Steel Corp"]
    assert names('Bank of America, N.A. ("B")') == ["Bank of America, N.A."]
    assert names('U.S. Bank National Association (the "Trustee")') == ["U.S. Bank National Association"]
    assert names('J.P. Morgan Chase & Co. (the "Bank")') == ["J.P. Morgan Chase & Co."]
    assert names('St. Mary Hospital (the "Hospital")') == ["St. Mary Hospital"]
    for name in ("Acme S.A.", "Acme L.L.C.", "Acme Group N.V.", "Acme Group L.P.", "Acme Group Bros."):
        assert names(f'{name} (the "Seller")') == [name]
    assert names('Bank for International Settlements ("BIS")') == ["Bank for International Settlements"]


def test_the_definition_passage_holds_the_bracket_even_after_a_dotted_suffix():
    for name in ("Acme Group Corp.", "Acme Group Pty.", "Acme Group LLC.", "Acme Group GmbH."):
        doc = md_document(f'This is a contract by {name} (the "Seller") agrees to sell.')
        found = kind(places(doc), "definition")
        assert len(found.passages) == 1
        passage, d = found.passages[0], found.definitions[0]
        assert '(the "Seller")' in passage.text, name
        assert passage.text[d.start : d.end] == d.name and d.name.endswith(name.split()[-1]), name
        assert d.term == "Seller"


_BOUNDARY_CASES = [
    ('Parties: Acme Ltd ("A")', ["Acme Ltd"]),
    ('Title: Acme Ltd ("A")', ["Acme Ltd"]),
    ('Agreement. Acme Ltd ("A")', []),  # R11: a capitalised sentence end is refused, never glued or cut
    ('Signed. Acme Ltd ("A")', []),
    ('Dated 5 May. Acme Ltd ("A")', []),
    ('Hello World! Acme Ltd ("A")', ["Acme Ltd"]),
    ('Dear Sirs; Acme Ltd ("A")', ["Acme Ltd"]),
    ('The Buyer. Beta Corp ("B")', []),
    ('Dear Sirs. Beta Corp. ("Buyer") agrees.', []),
    ('Contact Mr. Smith. Acme Ltd (the "Seller") agrees.', []),
    ('Is it Acme? Beta Corp ("B")', ["Beta Corp"]),
    ('Division Name:\nNumber of Employees:\nCompany Job Website ("C")', ["Company Job Website"]),
]


def test_the_name_scan_at_sentence_ends_labels_and_line_breaks():
    for text, names in _BOUNDARY_CASES:
        assert [d.name for d in role_definitions(text)] == names, text


def test_a_definition_name_in_places_is_clean_and_the_passage_starts_at_its_sentence():
    for text, name in (
        ('Notices apply. Acme Ltd ("Seller") shall pay.', "Acme Ltd"),
        ("Notices apply to Beta Corp.", None),
        ('Parties: Acme Ltd (the "Seller")', "Acme Ltd"),
        ('1. Definitions. Acme Ltd (the "Contractor") agrees.', None),  # a capitalised sentence end: refused
        ('Dear Sirs. Beta Corp. ("Buyer") agrees.', None),
        ('Contact Mr. Smith. Acme Ltd (the "Seller") agrees.', None),
        ('See clause 5. Acme Ltd (the "Seller") agrees.', "Acme Ltd"),
    ):
        found = [p for p in places(md_document(text)) if p.kind == "definition"]
        if name is None:
            assert not found, text
            continue
        d, passage = found[0].definitions[0], found[0].passages[0]
        assert d.name == name, text
        assert passage.text[d.start : d.end] == name
        assert ":" in text or passage.text.startswith(name) or "See clause" in text, text


def test_spelled_out_names_stop_at_a_label():
    got = [f for f, *_ in spelled_out("Division Name:\nNumber of Employees:\nCompany Job Website (CJW)")]
    assert got == ["Company Job Website"]
    got = [
        f for f, *_ in spelled_out("Authorized Source of Supply: MISSISSIPPI INDUSTRIES FOR THE BLIND (MIB)")
    ]
    assert got == ["MISSISSIPPI INDUSTRIES FOR THE BLIND"]
    got = [
        f for f, *_ in spelled_out("OMB \nReview; Comment Request; Revision: Ombudsman Matter System (OMS)")
    ]
    assert got == ["Ombudsman Matter System"]


# --- the name scan: R11's rules; under R13 its range is a proposal that Task 6 checks against a quote ------

# (text, the names role_definitions gives): one table holds the scan's rules
_NAME_SCAN = [
    # dotted name abbreviations and suffixes: the whole name, never a fragment
    ('Acme Pte. Ltd. ("A")', ["Acme Pte. Ltd."]),
    ('Acme Sdn. Bhd. ("A")', ["Acme Sdn. Bhd."]),
    ('Acme Cia. Ltda. ("A")', ["Acme Cia. Ltda."]),
    ('Acme Tech. Inc. ("A")', ["Acme Tech. Inc."]),
    ('Acme Ins. Co ("A")', ["Acme Ins. Co"]),
    ('Acme Assocs. LLC ("A")', ["Acme Assocs. LLC"]),
    ('Acme Cap. Mgmt. LLC ("A")', ["Acme Cap. Mgmt. LLC"]),
    ('Gen. Motors Co ("A")', ["Gen. Motors Co"]),
    ('Acme S.A. de C.V. ("A")', []),  # S.A. is followed by a non-suffix: nothing, not "C.V."
    ('Smith Bros. ("S")', ["Smith Bros."]),
    ('Acme Mfg. Co ("A")', ["Acme Mfg. Co"]),
    ('U.S. Steel Corp ("X")', ["U.S. Steel Corp"]),
    ('J.P. Morgan Chase & Co. (the "Bank")', ["J.P. Morgan Chase & Co."]),
    ('Bank of America, N.A. ("B")', ["Bank of America, N.A."]),
    ('Acme Co., Ltd. ("A")', ["Acme Co., Ltd."]),
    ('Acme, Inc. ("A")', ["Acme, Inc."]),
    ('Acme, Beta Corp ("B")', ["Beta Corp"]),  # a comma word not before a suffix is a clean stop
    ('Acme Ltd, ("A")', ["Acme Ltd"]),
    # a newline is whitespace
    ('Beta Holdings\nLimited (the "Buyer")', ["Beta Holdings\nLimited"]),
    ('Acme\nCorp. ("A")', ["Acme\nCorp."]),
    # a bare or doubled legal suffix
    ('This Agreement is entered into by Acme Ltd. ("A") Inc. ("B")', ["Acme Ltd."]),
    ('Acme Ltd. Beta Ltd ("B")', []),
    ('Inc. ("A")', []),
    ('Limited ("A")', []),
    ('the company ("A")', []),
    ('Acme of ("A")', []),  # a name ending in a link
    ('Acme de ("A")', []),  # or a particle
    # labels, sentence ends and preambles are not glued
    ('Seller: Acme Ltd ("A")', ["Acme Ltd"]),
    ('Parties: Acme Ltd ("A")', ["Acme Ltd"]),
    ('The Buyer. Beta Ltd ("B")', []),
    ('Agreement. Acme Ltd ("A")', []),
    ('Dated 5 May. Acme Ltd ("A")', []),
    ('Zorg. Acme Ltd ("A")', []),  # an unlisted capitalised word ending in a full stop
    ('Acme Zorg. Ltd ("A")', []),
    ('agrees. Beta Ltd ("B")', ["Beta Ltd"]),
    ('Section 5. Acme Ltd ("A")', ["Acme Ltd"]),
    ('Hello World! Acme Ltd ("A")', ["Acme Ltd"]),
    ('Is it Acme? Beta Ltd ("B")', ["Beta Ltd"]),
    ('"Seller" Beta Ltd ("B")', ["Beta Ltd"]),
    ('(UK) Beta Ltd ("B")', ["Beta Ltd"]),
    ('Acme Ltd (UK) ("A")', []),
    ('MADE AND ENTERED INTO BY ACME LTD ("Acme")', ["ACME LTD"]),
    ('BY AND BETWEEN ACME LTD ("ACME")', ["ACME LTD"]),
    ('THIS AGREEMENT IS MADE IN LONDON ON ACME LTD ("A")', ["ACME LTD"]),
    ('Acme Ltd and Beta Ltd ("B")', ["Beta Ltd"]),
    ('Acme Ltd or Beta Ltd ("B")', ["Beta Ltd"]),
    ('Acme Ltd And Beta Ltd ("B")', ["Beta Ltd"]),
    ('between Acme Ltd and Beta Corp ("Buyer")', ["Beta Corp"]),
    ('among Beta Ltd ("B")', ["Beta Ltd"]),
    ('referred to as Acme Ltd ("A")', ["Acme Ltd"]),
    ('signed by the undersigned Acme Ltd ("A")', ["Acme Ltd"]),
    ('the co Acme Ltd ("A")', ["Acme Ltd"]),  # "co" in lower case is no suffix
    # sentence openers
    ('Each of Acme Ltd ("A")', []),
    ('All Nippon Airways Co., Ltd. ("ANA")', []),
    ('agrees. Each Acme Ltd ("A")', []),
    ('Section 5. Such Acme Ltd ("A")', []),
    ('Pursuant Acme Ltd ("A")', []),
    ('By Acme Ltd ("A")', ["Acme Ltd"]),
    ('With Acme Ltd ("A")', ["Acme Ltd"]),
    ('agrees. From Acme Ltd ("A")', ["Acme Ltd"]),
    ('agrees. To Acme Ltd ("A")', ["Acme Ltd"]),
    ('Upon Acme Ltd ("A")', ["Acme Ltd"]),
    ('Under Acme Ltd ("A")', ["Acme Ltd"]),
    ('Later Gamma Ltd ("G")', []),  # "Later" is on the opener list
    ('Agreed Gamma Ltd ("G")', ["Agreed Gamma Ltd"]),  # known limit: a capitalised word that is no opener
    # links, particles and The
    ('Banco de Chile ("Banco")', ["Banco de Chile"]),
    ('The Coca-Cola Company ("TCCC")', ["The Coca-Cola Company"]),
    ('The Bank of India (the "Bank")', ["The Bank of India"]),
    ('the Bank of India (the "Bank")', ["Bank of India"]),
    ('for the Reserve Bank of India & Sons Ltd ("RBI")', ["Reserve Bank of India & Sons Ltd"]),
    ('Bank for International Settlements ("BIS")', ["Bank for International Settlements"]),
    ('of the Acme Ltd ("A")', ["Acme Ltd"]),
    ('the company Acme Ltd ("A")', ["Acme Ltd"]),
    ('St. Mary Hospital ("H")', ["St. Mary Hospital"]),  # st, mt and ft are dotted abbreviations
    # a suffix of two letters only when written with a capital
    ('Acme co ("A")', []),
    ('Acme Co ("A")', ["Acme Co"]),
    # caps
    (
        'one Three Four Five Six Seven Eight Nine Ten Eleven Twelve ("X")',
        ["Three Four Five Six Seven Eight Nine Ten Eleven Twelve"],
    ),  # ten words with a stop before them
    ('Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve ("X")', []),  # eleven: the cap
    ("Z" * 150 + ' ("T")', ["Z" * 150]),
    ("Z" * 300 + ' ("T")', []),
    ("Z" * 150 + ' Acme ("T")', ["Z" * 150 + " Acme"]),
    ("Z" * 300 + ' Acme ("T")', []),
]


def _case_id(case):
    text = repr(case[0])
    return text if len(text) <= 60 else text[:57] + "..."


@pytest.mark.parametrize(("text", "expected"), _NAME_SCAN, ids=[_case_id(c) for c in _NAME_SCAN])
def test_the_name_scan(text, expected):
    """The scan proposes a range (Task 6 checks it against the model's quote): these are its rules."""
    assert [d.name for d in role_definitions(text)] == expected
    for d in role_definitions(text):
        assert text[d.start : d.end] == d.name


_SPELLED = [
    ("Beta Holdings\nLimited (BHL)", [("Beta Holdings\nLimited", "BHL")]),
    ("BHL (Beta Holdings\nLimited)", [("Beta Holdings\nLimited", "BHL")]),
    ("BHL (Beta Holdings Limited)", [("Beta Holdings Limited", "BHL")]),
    ("BHL (Beta)", []),  # a full name has at least two words
    ("AB (Alpha-Beta)", []),  # one word, though its hyphen gives the initials
    ("AB (Alpha Beta)", [("Alpha Beta", "AB")]),
    ("Acme Pte. Ltd. (APL)", [("Acme Pte. Ltd.", "APL")]),
    ("Seller: Acme Capital Ltd (ACL)", [("Acme Capital Ltd", "ACL")]),
    ("Each of Acme Capital Ltd (ACL)", []),
    ("Agreement. Acme Capital Ltd (ACL)", []),
    ("the Bank for International Settlements (BIS)", [("Bank for International Settlements", "BIS")]),
    ('Beta Holdings\nLimited (the "BHL")', [("Beta Holdings\nLimited", "BHL")]),
    ("IRS (Internal Revenue Service)", [("Internal Revenue Service", "IRS")]),
    ("IRS (Each of Acme)", []),
    ("IRS (Internal Revenue. Service)", []),
    ("IRS (Internal and Revenue)", []),
    ("IRS (see Internal Revenue Service)", []),  # the scan must reach the start of the bracket text
    # R13(b): the acronym must be the initials of the full name's words
    ("the Central Board of Direct Taxes (CBDT)", [("Central Board of Direct Taxes", "CBDT")]),
    ("Bank of America (BOA)", [("Bank of America", "BOA")]),
    ('Acme Holdings Ltd (the "AHL")', [("Acme Holdings Ltd", "AHL")]),
    ("Internal Revenue Service (IRS)", [("Internal Revenue Service", "IRS")]),
    ("Securities and Exchange Commission (SEC)", []),  # the scan's fragment "Exchange Commission" fails
    ("Acme Holdings Ltd (AH)", [("Acme Holdings Ltd", "AH")]),  # without the legal suffix
    ("Acme Holdings Ltd (ACME)", []),
    ("Acme Holdings Ltd (AHX)", []),
    ("Coca-Cola Bottling Co (CCB)", [("Coca-Cola Bottling Co", "CCB")]),  # hyphen splits words
    ("Coca-Cola Bottling Co (CBC)", []),
    ("ACME (Acme Holdings Ltd)", []),
    ("AHL (Acme Holdings Ltd)", [("Acme Holdings Ltd", "AHL")]),
    # R14: a clean stop ends the full name, and the pair is kept when the initials fit
    (
        "the Ministry of Finance and the Central Board of Direct Taxes (CBDT)",
        [("Central Board of Direct Taxes", "CBDT")],
    ),
    ("Notice 2024-15. Internal Revenue Service (IRS)", [("Internal Revenue Service", "IRS")]),
    ("the Treasury or the Internal Revenue Service (IRS)", [("Internal Revenue Service", "IRS")]),
    ("Dated 5 March 2024, Acme Holdings Ltd (AH)", [("Acme Holdings Ltd", "AH")]),
]


def test_spelled_out_pairs_follow_the_same_rules():
    for text, expected in _SPELLED:
        assert [(f, a) for f, a, *_ in spelled_out(text)] == expected, text
        for full, _, start, end in spelled_out(text):
            assert text[start:end] == full, text


def test_a_between_sentence_keeps_a_name_that_a_dotted_abbreviation_would_split():
    sentence = "This agreement is made between Acme Pte. Ltd. and Beta Sdn. Bhd. in Singapore."
    assert texts(kind(places(md_document(f"Heading\n\n{sentence}")), "between")) == [sentence]


def test_a_definition_passage_joins_a_dotted_name_to_its_bracket():
    for text, name in (
        ('This is BETA CORP. ("Beta") of London.', "BETA CORP."),
        ('Signed by Acme Pte. Ltd. (the "Seller") today.', "Acme Pte. Ltd."),
    ):
        found = kind(places(md_document(text)), "definition")
        (passage,) = found.passages
        assert passage.text == text and found.definitions[0].name == name
        d = found.definitions[0]
        assert passage.text[d.start : d.end] == name


def test_a_definition_name_is_scanned_over_its_paragraph_not_its_sentence():
    text = 'The notice is about Acme Pte. Ltd. (the "Seller") and nothing else. Zorg. Beta Ltd ("B") agrees.'
    found = kind(places(md_document(text)), "definition")
    assert [d.name for d in found.definitions] == ["Acme Pte. Ltd."]


@pytest.mark.parametrize("cue", ISSUING_CUES)
def test_each_issuing_cue_makes_an_issued_by_sentence(cue):
    doc = md_document(f"Heading\n\nThis report is {cue} Acme Group today.")
    assert len(kind(places(doc), "issued-by").passages) == 1


@pytest.mark.parametrize("cue", SIGNATURE_CUES)
def test_each_signature_cue_pulls_its_line_into_the_signature(cue):
    lines = ["Heading"] + [f"Body line {k}" for k in range(30)]
    lines.insert(5, f"{cue} Somebody")
    got = texts(kind(places(md_document("\n\n".join(lines))), "signature"))
    assert f"{cue} Somebody" in got and "Body line 3" in got  # the line above comes with it


def test_the_between_share_boundary():
    sentence = "This agreement is made between Acme Ltd and Beta Corp."

    def build(total):
        fill = [65, 66, 66]  # three filler paragraphs: 197 characters and three separators
        start = sum(fill) + 3
        rest = total - start - (len(sentence) + 1) - 1
        pages = [("native", "f" * n) for n in fill] + [("native", sentence), ("native", "g" * rest)]
        return paged(*pages)

    # the sentence's paragraph starts after 200 characters, on page 4
    assert texts(kind(places(build(1000)), "between")) == [sentence]  # 200 <= 0.2 * 1000
    assert "between" not in kinds(places(build(999)))  # 200 > 0.2 * 999


def test_a_deck_whose_first_slide_is_only_a_picture_has_no_opening():
    deck = paged(("slide", "x"), ("slide", "# Second slide\n\nMore"))
    deck.pages[0].lines = []
    assert "opening" not in kinds(places(deck))
    deck = paged(("slide", "# First\n\nLine"), ("slide", "# Second slide\n\nMore"))
    assert texts(kind(places(deck), "opening")) == ["First", "Line"]


def test_a_long_definition_sentence_does_not_hide_a_short_signature():
    long_sentence = 'Acme Ltd (the "Seller") ' + "word " * 1000 + "end."
    filler = "\n\n".join(f"Exhibit line {k}" for k in range(20))
    doc = md_document(f"Heading\n\n{long_sentence}\n\n{filler}\n\nSigned: Jo")
    found = places(doc)
    assert kinds(found) == ["opening", "definition", "signature"]  # the signature comes after the definition
    assert max(len(p.text) for p in kind(found, "definition").passages) > MODEL_INPUT_CHARS
    text = model_input(found)
    assert len(text) <= MODEL_INPUT_CHARS and "Signed: Jo" in text and "word word" not in text


def test_made_or_entered_into_anywhere_before_a_later_between_counts():
    def between(sentence):
        return "between" in kinds(places(md_document(f"Heading line.\n\n{sentence}")))

    # no "and" after the first between; "made" or "entered into" sits between it and the later one
    assert between("Between Acme, Beta; this lease is made by Gamma between Delta.")
    assert between("Between Acme, Beta; it was entered into by Gamma between Delta.")
    assert not between("Made by Acme Ltd.")
    assert not between("Between Acme Ltd, Beta Corp.")


def test_every_bracket_after_an_unlisted_dotted_word_is_refused_in_linear_time():
    text = 'Acme Ltd Zorg. ("T") ' * 5_000 + 'Zorg. Acme Ltd ("T") ' * 5_000
    start = time.perf_counter()
    assert role_definitions(text) == []
    assert spelled_out(text) == []
    assert time.perf_counter() - start < 2
    doc = md_document("Heading\n\n" + text)
    start = time.perf_counter()
    assert "definition" not in kinds(places(doc))
    assert time.perf_counter() - start < 2


def test_a_passage_that_does_not_fit_is_skipped_and_later_ones_are_added():
    found = [
        Place("opening", (passage("y" * MODEL_INPUT_CHARS, "l0"), passage("short", "l1"))),
        Place("signature", (passage("s", "l2"),)),
    ]
    assert model_input(found) == "[opening]\nshort\n[signature]\ns"


def test_read_passages_chooses_what_model_input_writes():
    one = Place("opening", (passage("A", "l0"), passage("B", "l1")))
    two = Place("issued-by", (passage("A", "l0"), passage("C", "l2")))
    chosen = read_passages([one, two])
    assert [(place.kind, p.text) for place, p in chosen] == [
        ("opening", "A"),
        ("opening", "B"),
        ("issued-by", "C"),
    ]
    assert chosen[0][0] is one and chosen[2][0] is two
    big = Place(
        "between",
        (passage("x" * (MODEL_INPUT_CHARS - 60), "l3"), passage("y" * 100, "l4"), passage("z", "l5")),
    )
    kept = [p.text for _, p in read_passages([one, big])]
    assert "y" * 100 not in kept and "z" in kept  # a passage that does not fit is skipped, a later one may
    assert read_passages([]) == []
    for found in ([one, two], [one, big], [two, one, big]):
        written = model_input(found)
        assert all(p.text in written for _, p in read_passages(found))
        assert len(written) <= MODEL_INPUT_CHARS


# --- Task 15, tuning round 1: the AGENCY: field (R25 c) ----------------------------------------------------------

AGENCY = "AGENCY: Commodity Futures Trading Commission."


def issued(text):
    found = [p for p in places(md_document(text)) if p.kind == "issued-by"]
    return texts(found[0]) if found else []


def test_the_field_cues_are_the_specified_ones():  # R25(c)
    assert places_module.FIELD_CUES == ("agency:",)
    assert ISSUING_CUES == ("issued by", "published by", "prepared by", "by order of", "on behalf of")


def test_an_agency_field_at_the_start_of_a_line_makes_an_issued_by_sentence_in_a_notice():  # R25(c)
    assert issued(f"Notice of a meeting\n\n{AGENCY}\n\nACTION: Notice.") == [AGENCY]
    assert issued("Notice of a meeting\n\nagency: Acme Board.") == ["agency: Acme Board."]  # any case
    # a field after a newline inside one line, as a <pre> block reads, indented or not
    block = "COMMODITY FUTURES TRADING COMMISSION\nNotice of Intent To Extend Collection 3038-0015\n"
    assert issued(f"{block}{AGENCY}\nACTION: Notice.") == [block + AGENCY]
    indented = "The program is assessed each quarter.\n    Agency: Institute of Museum and Library Services."
    assert issued(f"Notice\n\n{indented}") == ["Agency: Institute of Museum and Library Services."]


@pytest.mark.parametrize(
    "line",
    [
        "Cooperating Agency: Bureau of Land Management.",
        "Partner agency: Northfield Water Board.",
        "The lead agency: Northfield Water Board.",
        "Notice. AGENCY: Northfield Water Board.",
    ],
)
def test_an_agency_field_after_another_word_on_its_line_is_no_cue(line):  # R25(c)
    # the line-start field in the same notice is taken, the other is not
    assert issued(f"Notice\n\n{line}\n\n{AGENCY}") == [AGENCY]


def test_an_agency_field_makes_no_issued_by_sentence_in_a_contract():  # R25(c)
    lines = "Agency: Gamma Bank plc.\n\nThe goods are delivered monthly."
    assert issued(f"Supply terms\n\n{lines}") == ["Agency: Gamma Bank plc."]
    assert issued(f"Supply terms\n\nThis Agreement is made between Acme Ltd and Beta Corp.\n\n{lines}") == []
    assert issued(f'Supply terms\n\nAcme Ltd (the "Seller") sells.\n\n{lines}') == []


def test_agency_fields_share_the_issued_by_cap_only_outside_a_contract():  # R25(c)
    fields = "\n\n".join(f"Agency: Board {k}." for k in range(3))
    cued = "\n\n".join(f"This note is issued by Office {k}." for k in range(3))
    notice = issued(f"Notice\n\n{fields}\n\n{cued}")
    assert notice == [f"Agency: Board {k}." for k in range(3)] and len(notice) == ISSUED_BY_SENTENCES
    contract = issued(f"This Agreement is made between Acme Ltd and Beta Corp.\n\n{fields}\n\n{cued}")
    assert contract == [f"This note is issued by Office {k}." for k in range(3)]


def test_agency_fields_are_found_in_linear_time():  # R25(c)
    blocks = ["Notice", "agency: " * 40_000, ":" * 200_000, "\n".join(["  AGENCY: x"] * 40_000), "End."]
    start = time.perf_counter()
    found = places(md_document("\n\n".join(blocks)))
    assert time.perf_counter() - start < 2
    assert len(kind(found, "issued-by").passages) <= ISSUED_BY_SENTENCES
