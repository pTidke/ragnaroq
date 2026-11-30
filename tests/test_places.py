"""Places where issuers and parties are named: the lines a model (or a rule) reads for names."""

import time
from pathlib import Path

import pytest
from test_describe import lines_document, md_document

from ragnaroq.anchors import PdfAnchor
from ragnaroq.config import Config
from ragnaroq.readers import read_bytes
from ragnaroq.semantic import paragraphs
from ragnaroq.semantic.places import (
    BETWEEN_PAGES,
    BETWEEN_SENTENCES,
    BETWEEN_SHARE,
    DEFINITIONS,
    ISSUED_BY_SENTENCES,
    ISSUING_CUES,
    LINKS,
    MODEL_INPUT_CHARS,
    OPENING_CHARS,
    OPENING_LINES,
    OPENING_STOP_WORDS,
    SIGNATURE_CHARS,
    SIGNATURE_CUES,
    SIGNATURE_LINES,
    SUFFIXES,
    Passage,
    Place,
    model_input,
    places,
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
    assert names('one Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve ("X")') == [
        "Three Four Five Six Seven Eight Nine Ten Eleven Twelve"
    ]  # at most ten words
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
    assert text == "[opening]\n" + full  # "tail" would pass the cap, and nothing after it is added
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
    assert LINKS == {"of", "the", "for", "&"}
    assert {"ltd", "inc", "plc", "llc", "llp", "lp", "pvt", "co", "corp", "limited", "gmbh", "ag", "sa", "nv", "bv", "pty", "na"} == SUFFIXES  # fmt: skip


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
    ('Parties: Acme Ltd ("A")', "Acme Ltd"),
    ('Title: Acme Ltd ("A")', "Acme Ltd"),
    ('Agreement. Acme Ltd ("A")', "Acme Ltd"),
    ('Signed. Acme Ltd ("A")', "Acme Ltd"),
    ('Dated 5 May. Acme Ltd ("A")', "Acme Ltd"),
    ('Hello World! Acme Ltd ("A")', "Acme Ltd"),
    ('Dear Sirs; Acme Ltd ("A")', "Acme Ltd"),
    ('The Seller. Beta Corp ("B")', "Beta Corp"),
    ('Dear Sirs. Beta Corp. ("Buyer") agrees.', "Beta Corp."),
    ('Contact Mr. Smith. Acme Ltd (the "Seller") agrees.', "Acme Ltd"),
    ('Is it Acme? Beta Corp ("B")', "Beta Corp"),
    ('Division Name:\nNumber of Employees:\nCompany Job Website ("C")', "Company Job Website"),
]


def test_a_name_never_crosses_a_sentence_end_a_label_or_a_line_break():
    for text, name in _BOUNDARY_CASES:
        assert [d.name for d in role_definitions(text)] == [name], text


def test_a_definition_name_in_places_is_clean_and_the_passage_starts_at_its_sentence():
    for text, name in (
        ('1. Definitions. Acme Ltd (the "Contractor") agrees.', "Acme Ltd"),
        ('Notices. Acme Ltd ("Seller") shall pay.', "Acme Ltd"),
        ('Dear Sirs. Beta Corp. ("Buyer") agrees.', "Beta Corp."),
        ('Contact Mr. Smith. Acme Ltd (the "Seller") agrees.', "Acme Ltd"),
        ('Parties: Acme Ltd (the "Seller")', "Acme Ltd"),
    ):
        found = kind(places(md_document(text)), "definition")
        d, passage = found.definitions[0], found.passages[0]
        assert d.name == name, text
        assert passage.text[d.start : d.end] == name
        assert ":" in text or passage.text.startswith(name), text  # a label stays in its sentence


def test_spelled_out_names_never_hold_a_label_or_a_line_break():
    got = [f for f, *_ in spelled_out("Division Name:\nNumber of Employees:\nCompany Job Website (CJW)")]
    assert got == ["Company Job Website"]
    got = [
        f for f, *_ in spelled_out("Authorized Source of Supply: MISSISSIPPI INDUSTRIES FOR THE BLIND (MIFB)")
    ]
    assert got == ["MISSISSIPPI INDUSTRIES FOR THE BLIND"]
    got = [
        f for f, *_ in spelled_out("OMB \nReview; Comment Request; Revision: Ombudsman Matter System (OMS)")
    ]
    assert got == ["Ombudsman Matter System"]
