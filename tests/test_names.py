"""The metadata models for issuers, parties and proposals (names)."""

import json
import typing
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_describe import lines_document, md_document

from ragnaroq.semantic.folder import FolderMetadata, NameGroup, NameUse, ProposalEntry
from ragnaroq.semantic.model import (
    METADATA_VERSION,
    Alias,
    DocumentMetadata,
    Grounded,
    Name,
    PlaceKind,
    PlaceRecord,
    Proposal,
    Role,
)
from ragnaroq.semantic.names import (
    _WINDOW,
    BACKING,
    MAX_NAME_CHARS,
    MAX_NAMES,
    MIN_NAME_CHARS,
    Reply,
    _left_edge,
    _listed,
    _runs_on,
    name_document,
    parse_reply,
)
from ragnaroq.semantic.overrides import RoleValues
from ragnaroq.semantic.places import MODEL_INPUT_CHARS, model_input, places, read_passages

SCHEMA = Path(__file__).parents[1] / "schemas" / "metadata.schema.json"
GROUNDED = dict(text="Alpha Ltd", line_ids=["p1-l1"], cite="p. 1", status="accepted")
BACKERS = [
    "issuer.letterhead",
    "issuer.issued-by",
    "issuer.signature",
    "party.between",
    "party.definition",
    "party.signature",
    "ragnaroq.toml",
]


def _document_040():
    """A metadata.json as 0.4.0 wrote it: none of the five new lists."""
    grounded = dict(value="", **GROUNDED)
    return {
        "schema_version": "0.4.0",
        "path": "a.md",
        "format": "md",
        "sha256": "0" * 64,
        "title": grounded,
        "kind": {"value": "prose", "because": ["qa_pairs = 0"]},
        "dates": [],
        "periods": [],
        "amounts": [],
        "references": [],
        "structure": {},
        "length": {"chars": 10, "parts": 1},
        "scripts": [],
        "trust": {"accepted": 1.0, "flagged": 0.0, "blocked": 0.0},
    }


def test_a_0_4_0_metadata_file_still_validates():
    document = DocumentMetadata.model_validate_json(json.dumps(_document_040()))
    assert document.issuers == []
    assert document.parties == []
    assert document.proposed == []
    assert document.aliases == []
    assert document.places == []
    assert document.schema_version == "0.4.0"
    assert METADATA_VERSION == "0.4.2"


def test_a_0_4_0_folder_metadata_still_validates():
    folder = FolderMetadata.model_validate(
        {"catalogue": [], "documents": [_document_040()], "links": [], "glossary": []}
    )
    assert folder.names == []
    assert folder.proposals == []
    assert folder.documents[0].issuers == []


def test_the_new_lists_are_not_shared_between_instances():
    a = DocumentMetadata.model_validate(_document_040())
    b = DocumentMetadata.model_validate(_document_040())
    a.issuers.append(Name(backed_by="ragnaroq.toml", **GROUNDED))
    assert b.issuers == []


def test_a_name_must_say_what_backed_it():
    with pytest.raises(ValidationError) as error:
        Name(**GROUNDED)
    assert "backed_by" in str(error.value)
    for backed_by in BACKERS:
        name = Name(backed_by=backed_by, **GROUNDED)
        assert name.backed_by == backed_by
        assert name.value == ""
        assert name.model == ""
    assert isinstance(Name(backed_by="ragnaroq.toml", **GROUNDED), Grounded)


def test_a_name_in_a_folder_group_carries_the_group_name_as_its_value():
    name = Name(value="Alpha Limited", backed_by="party.between", model="m", **GROUNDED)
    assert name.value == "Alpha Limited"
    assert name.model == "m"


def test_a_proposal_has_a_role_a_reason_and_no_unknown_role():
    proposal = Proposal(role="issuer", reason="line flagged", **GROUNDED)
    assert (proposal.role, proposal.reason, proposal.model) == ("issuer", "line flagged", "")
    for missing in ("role", "reason"):
        fields = dict(role="party", reason="r", **GROUNDED)
        del fields[missing]
        with pytest.raises(ValidationError):
            Proposal(**fields)
    with pytest.raises(ValidationError):
        Proposal(role="author", reason="r", **GROUNDED)


def test_the_role_and_place_kinds_are_the_ones_the_plan_names():
    assert typing.get_args(Role) == ("issuer", "party")
    assert typing.get_args(PlaceKind) == ("opening", "issued-by", "between", "definition", "signature")


def test_an_alias_and_a_place_record_validate_and_forbid_extras():
    alias = Alias(full="Alpha Limited", short="Alpha", line_ids=["p1-l2"], cite="p. 1")
    assert (alias.full, alias.short, alias.line_ids, alias.cite) == (
        "Alpha Limited",
        "Alpha",
        ["p1-l2"],
        "p. 1",
    )
    with pytest.raises(ValidationError):
        Alias(full="a", short="b", line_ids=[], cite="", extra=1)
    place = PlaceRecord(kind="between", line_ids=["p1-l3"])
    assert place.kind == "between"
    with pytest.raises(ValidationError):
        PlaceRecord(kind="footer", line_ids=[])


def test_a_document_holds_names_proposals_aliases_and_places():
    document = DocumentMetadata.model_validate(
        {
            **_document_040(),
            "issuers": [dict(backed_by="issuer.letterhead", **GROUNDED)],
            "parties": [dict(backed_by="party.between", **GROUNDED)],
            "proposed": [dict(role="party", reason="line flagged", **GROUNDED)],
            "aliases": [dict(full="Alpha Limited", short="Alpha", line_ids=["p1-l1"], cite="p. 1")],
            "places": [dict(kind="opening", line_ids=["p1-l1"])],
        }
    )
    again = DocumentMetadata.model_validate_json(document.model_dump_json())
    assert again == document
    assert again.issuers[0].backed_by == "issuer.letterhead"
    assert again.proposed[0].role == "party"
    # the new fields come after `files`
    keys = list(DocumentMetadata.model_fields)
    assert keys[keys.index("files") + 1 : keys.index("files") + 6] == [
        "issuers",
        "parties",
        "proposed",
        "aliases",
        "places",
    ]


def test_a_folder_holds_name_groups_and_proposal_entries():
    use = NameUse(path="a.docx", role="party", text="Gamma plc", backed_by="party.between", cite="p. 1")
    group = NameGroup(name="Gamma plc", roles=["party"], variants=["Gamma plc"], documents=[use])
    entry = ProposalEntry(
        path="contracts/a.docx",
        role="party",
        text="Gamma plc",
        group="Gamma plc",
        reason="line flagged",
        cite="p. 1",
        confirm='"contracts/a.docx" = { parties = ["Gamma plc"] }',
    )
    folder = FolderMetadata(
        catalogue=[], documents=[], links=[], glossary=[], names=[group], proposals=[entry]
    )
    assert FolderMetadata.model_validate_json(folder.model_dump_json()) == folder
    with pytest.raises(ValidationError):
        NameUse(path="a", role="author", text="t", backed_by="b", cite="c")
    with pytest.raises(ValidationError):
        NameGroup(name="n", roles=["party"], variants=[])
    with pytest.raises(ValidationError):
        ProposalEntry(path="a", role="party", text="t", group="g", reason="r", cite="c")


def test_the_schema_describes_the_new_models():
    schema = json.loads(SCHEMA.read_text())
    assert schema == DocumentMetadata.model_json_schema()
    for field in ("issuers", "parties", "proposed", "aliases", "places"):
        assert field in schema["properties"]
        assert field not in schema.get("required", [])
    for model in ("Name", "Proposal", "Alias", "PlaceRecord"):
        assert schema["$defs"][model]["additionalProperties"] is False
    assert "backed_by" in schema["$defs"]["Name"]["required"]


@pytest.mark.parametrize("bogus", ["", "totally-bogus", "issuer.letterhed", "proposed"])
def test_a_name_refuses_a_backer_that_is_not_one_of_the_seven_rules(bogus):
    with pytest.raises(ValidationError) as error:
        Name(backed_by=bogus, **GROUNDED)
    assert "backed_by" in str(error.value)


def test_the_schema_lists_the_seven_backers_for_a_name():
    schema = json.loads(SCHEMA.read_text())
    assert schema["$defs"]["Name"]["properties"]["backed_by"]["enum"] == BACKERS


# --- Task 6: grounding a reply and backing each role ----------------------------------------------------------


def doc(text, status="accepted"):
    return md_document(text, status)


def named(text, reply, **kw):
    document = text if hasattr(text, "pages") else doc(text)
    return name_document(document, places(document), reply, model="m 1", **kw)


def backed_parties(names):
    return [n.text for n in names.parties]


def proposed(names):
    return [p.text for p in names.proposed]


BETWEEN = (
    "This Agreement is made between Acme Ltd and Beta Corp, which replaces its agreement with Gamma plc."
)
# a formation sentence: a document that holds one makes parties (R28 b), if it also shows an execution block
FORMS = "This Agreement is made between Gamma plc and Delta Inc."
# an execution block, added to a contract that should make parties: a document makes parties only when its
# parties executed it (R33 rule 1 a)
EXECUTED = "\n\nIN WITNESS WHEREOF the parties have signed this Agreement."


def test_the_constants_are_the_specified_ones():
    assert (MAX_NAMES, MIN_NAME_CHARS, MAX_NAME_CHARS) == (10, 2, 200)
    assert BACKING == (
        "issuer.letterhead",
        "issuer.issued-by",
        "issuer.signature",
        "party.between",
        "party.definition",
        "party.signature",
    )


def test_a_name_must_be_quoted_and_only_whitespace_is_forgiven():  # Review Focus 5
    text = "Contract\n\nThis Agreement is made between Acme  Ltd. and O\u2019Neil Co." + EXECUTED
    names = named(
        text,
        Reply(
            ("ACME LTD", "O'Neil Co"),  # an issuer's case and quote style are not forgiven
            (
                "ACME LTD",  # case: a party is grounded on the text's spelling (R33 rule 11)
                "Acme Ltd,",  # punctuation added
                "O'Neil Co",  # quote style: the text's spelling too (R33 rule 11)
                "Acme   Ltd",  # whitespace collapsed: kept
                "O\u2019Neil Co",  # a substring of "O\u2019Neil Co.": kept
                "Acme Ltd Group",  # not in the text in any spelling
            ),
        ),
    )
    assert backed_parties(names) == ["Acme  Ltd", "O\u2019Neil Co"]
    assert names.issuers == [] and names.proposed == []
    (flag,) = names.flags
    assert (flag.rule, flag.severity) == ("names.unquoted", "review")
    assert flag.message == "3 names the model gave are not in the text it read; they were dropped."
    quiet = named(text, Reply((), ("Acme Ltd",)))
    assert quiet.flags == []


def test_a_name_is_a_whole_word_sequence_in_the_text():
    text = "Issued by Acme Corporation and Acmeco Holdings. Issued by Beta Ltd."
    names = named(text, Reply(("Acme Corp", "Acmec", "Corp", "Beta Ltd"), ()))
    assert [n.text for n in names.issuers] == ["Beta Ltd"]
    assert names.flags[0].message.startswith("2 names")  # "Corp" alone is no name shape (R17 a)
    assert [n.text for n in named(text, Reply(("Acme Corporation",), ())).issuers] == ["Acme Corporation"]


def test_a_name_split_across_two_lines_cites_both():
    lines = ["This Agreement is made between Acme", "Holdings Ltd and Beta Corp.", EXECUTED.strip()]
    document = lines_document(lines)
    names = named(document, Reply((), ("Acme Holdings Ltd",)))
    (party,) = names.parties
    assert (party.text, party.line_ids, party.backed_by) == (
        "Acme Holdings Ltd",
        ["l0", "l1"],
        "party.between",
    )
    assert party.cite and party.status == "accepted"
    flagged = lines_document(lines, ["accepted", "flagged", "accepted"])
    names = named(flagged, Reply((), ("Acme Holdings Ltd",)))
    assert names.parties == [] and names.proposed[0].reason == "line flagged"
    assert names.proposed[0].status == "flagged"


def test_the_issuer_after_an_issuing_cue_is_backed_and_the_authority_is_a_proposal():
    text = "Issued by the Central Board of Direct Taxes under the authority of the Ministry of Finance."
    names = named(text, Reply(("Central Board of Direct Taxes", "Ministry of Finance"), ()))
    assert [(n.text, n.backed_by) for n in names.issuers] == [
        ("Central Board of Direct Taxes", "issuer.issued-by")
    ]
    assert [p.text for p in names.proposed] == ["Ministry of Finance"]
    assert names.proposed[0].reason.startswith("no rule backs issuer")
    assert names.proposed[0].role == "issuer" and names.proposed[0].model == "m 1"
    assert names.issuers[0].model == "m 1"


@pytest.mark.parametrize("cue", ["Issued by", "published by", "PREPARED BY", "By order of", "On behalf of"])
def test_each_issuing_cue_backs_the_issuer(cue):
    names = named(f"Notice\n\n{cue} Acme Ltd today.", Reply(("Acme Ltd",), ()))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Acme Ltd", "issuer.issued-by")]


def test_between_parties_are_backed_and_a_trailing_relative_clause_is_not():
    names = named(BETWEEN + EXECUTED, Reply((), ("Acme Ltd", "Beta Corp", "Gamma plc")))
    assert backed_parties(names) == ["Acme Ltd", "Beta Corp"]
    assert proposed(names) == ["Gamma plc"]
    assert [n.backed_by for n in names.parties] == ["party.between"] * 2
    assert names.proposed[0].reason.startswith("no rule backs party")


@pytest.mark.parametrize("stop", [";", ", who", ", whose", ", that", " whereas", " today."])
def test_a_between_span_ends_at_each_stop(stop):
    text = f"This Agreement is made between Acme Ltd and Beta Corp{stop} Gamma plc shall sign." + EXECUTED
    assert backed_parties(named(text, Reply((), ("Acme Ltd", "Beta Corp", "Gamma plc")))) == [
        "Acme Ltd",
        "Beta Corp",
    ]


def test_bracketed_text_in_a_between_span_is_skipped():
    text = "This Agreement is made between Acme Ltd (formerly Old Co; see note) and Beta Corp today. Then Gamma plc."
    text += EXECUTED
    names = named(text, Reply((), ("Acme Ltd", "Beta Corp", "Old Co", "Gamma plc")))
    assert backed_parties(names) == ["Acme Ltd", "Beta Corp"]
    assert sorted(proposed(names)) == ["Gamma plc", "Old Co"]


def test_a_role_term_becomes_its_defined_name_when_the_reply_gives_the_name_too():
    # the formation sentence after the definition lets the document make parties (R28 b)
    text = 'Acme Ltd (the "Contractor") shall supply goods to Beta Corp.\n\n' + FORMS + EXECUTED
    names = named(text, Reply((), ("the Contractor", "Acme Ltd")))
    assert [(n.text, n.backed_by) for n in names.parties] == [("Acme Ltd", "party.definition")]
    assert names.proposed == []
    both = named(text, Reply(("Acme Ltd",), ("The Contractor",)))  # the name is given in the other list
    assert [(n.text, n.backed_by) for n in both.parties] == [("Acme Ltd", "party.definition")]


def test_a_role_term_alone_makes_the_defined_name_a_proposal():
    text = 'Acme Ltd (the "Contractor") shall supply goods to Beta Corp.'
    names = named(text, Reply((), ("the Contractor",)))
    assert names.parties == [] and names.issuers == []
    (proposal,) = names.proposed
    assert (proposal.text, proposal.role, proposal.reason) == (
        "Acme Ltd",
        "party",
        "named only by its role term",
    )
    assert proposal.line_ids == ["l0"] and proposal.status == "accepted"
    again = named(text, Reply((), ("the Contractor", "the contractor")))  # de-duplicated
    assert proposed(again) == ["Acme Ltd"]
    assert (
        proposed(named(text, Reply((), ("the Contractor",)), reject=RoleValues(parties=("Acme Ltd",)))) == []
    )


def test_a_role_term_with_no_definition_is_dropped_and_is_no_value_at_all():
    text = "The Company shall pay the Disclosing Party and The Licensee. Issued by the IRS."
    names = named(
        text,
        Reply(("the IRS",), ("the Company", "The Licensee", "the Disclosing Party", "The Receiving Parties")),
    )
    assert names.parties == [] and names.proposed == [] and names.flags == []
    assert [n.text for n in names.issuers] == ["IRS"]  # an acronym is not a role term


def test_a_bracket_term_is_a_role_term_even_when_no_name_was_scanned():
    text = 'we (the "Seller Group") shall sell. Issued by Acme Ltd.'
    names = named(text, Reply(("Acme Ltd",), ("Seller Group", "the Seller Group")))
    assert names.parties == [] and names.proposed == [] and names.flags == []


def test_a_term_with_two_different_names_is_ambiguous_and_dropped():
    text = 'Acme Ltd (the "Contractor") and Beta Corp (the "Contractor") agree. Issued by Zed Inc.'
    names = named(text, Reply((), ("the Contractor",)))
    assert names.parties == [] and names.proposed == [] and names.flags == []
    same = 'Acme Ltd (the "Contractor") agrees. Acme  Ltd (the "Contractor") signs.'
    assert proposed(named(same, Reply((), ("Contractor",)))) == ["Acme Ltd"]


def test_a_leading_lower_case_the_is_removed_and_a_capital_The_stays():
    for text, given, kept in (
        (
            "Issued by the Internal Revenue Service.",
            "the Internal Revenue Service",
            "Internal Revenue Service",
        ),
        ("Issued by The Hartford Insurance.", "The Hartford Insurance", "The Hartford Insurance"),
        ("Issued by the IRS.", "the IRS", "IRS"),
        ("Issued by the IRS.", "IRS", "IRS"),
    ):
        assert [n.text for n in named(text, Reply((given,), ())).issuers] == [kept]
    assert named("Issued by The Hartford Insurance.", Reply(("Hartford Insurance",), ())).issuers[0].text == (
        "Hartford Insurance"
    )


def test_a_person_is_a_party_but_a_signatory_is_not():
    text = (
        "This Agreement is made between Acme Ltd and John Smith.\n\n"
        "Signed for Acme Ltd\n\nBy: Jane Roe\n\nName: Jane Roe"
    )
    names = named(text, Reply((), ("Acme Ltd", "John Smith", "Jane Roe")))
    assert backed_parties(names) == ["Acme Ltd", "John Smith"]
    (proposal,) = names.proposed
    assert (proposal.text, proposal.reason) == ("Jane Roe", "signs for a party")


def test_an_issuer_on_a_flagged_line_stays_a_proposal():  # Review Focus 2
    document = doc("Acme Ltd\n\n12 High Street, London\n\nThis notice concerns your account and is long.")
    document.pages[0].lines[0].status = "flagged"
    names = named(document, Reply(("Acme Ltd",), ()))
    assert names.issuers == []
    (proposal,) = names.proposed
    assert (proposal.text, proposal.reason, proposal.status) == ("Acme Ltd", "line flagged", "flagged")
    document.pages[0].lines[0].status = "blocked"
    assert named(document, Reply(("Acme Ltd",), ())).proposed[0].reason == "line blocked"


def test_the_first_backed_occurrence_on_accepted_lines_grounds_the_value():
    document = doc("Issued by Acme Ltd here.\n\nPrepared by Acme Ltd there.")
    document.pages[0].lines[0].status = "flagged"
    (issuer,) = named(document, Reply(("Acme Ltd",), ())).issuers
    assert issuer.line_ids == ["l1"] and issuer.status == "accepted"
    document.pages[0].lines[1].status = "blocked"
    names = named(document, Reply(("Acme Ltd",), ()))
    assert names.issuers == [] and names.proposed[0].line_ids == ["l0"]
    assert names.proposed[0].reason == "line flagged"
    both = doc("Issued by Acme Ltd here.\n\nPrepared by Acme Ltd there.")
    assert named(both, Reply(("Acme Ltd",), ())).issuers[0].line_ids == ["l0"]


def test_confirm_reject_and_unconfirmed():
    document = doc(BETWEEN + "\n\nIssued by Delta Inc today.\n\nPrepared by Flag Ltd now." + EXECUTED)
    document.pages[0].lines[2].status = "flagged"
    names = named(
        document,
        Reply(("Delta Inc",), ("Acme Ltd", "Beta Corp", "Gamma plc")),
        confirm=RoleValues(
            issuer=("Flag Ltd", "Nowhere Ltd"), parties=("Gamma plc", "Missing Corp", "Acme Ltd")
        ),
        reject=RoleValues(issuer=("Delta Inc",), parties=("Beta Corp",)),
    )
    assert backed_parties(names) == ["Acme Ltd", "Gamma plc"]
    assert [(n.text, n.backed_by, n.model) for n in names.parties] == [
        ("Acme Ltd", "party.between", "m 1"),
        ("Gamma plc", "ragnaroq.toml", ""),
    ]
    assert names.issuers == [] and proposed(names) == []
    assert names.unconfirmed == [
        ("issuer", "Flag Ltd", "on a flagged line"),
        ("issuer", "Nowhere Ltd", "not quoted in a place"),
        ("party", "Missing Corp", "not quoted in a place"),
    ]
    # a confirmed value that is on an accepted line works whether or not the reply gave it
    names = named(document, Reply((), ()), confirm=RoleValues(issuer=("Delta Inc",)))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Delta Inc", "ragnaroq.toml")]


def test_a_name_in_both_roles_keeps_each_role():
    text = 'This Agreement is made between Acme Ltd (the "Seller") and Beta Corp.' + EXECUTED
    names = named(text, Reply(("Acme Ltd",), ("Acme Ltd",)))
    assert backed_parties(names) == ["Acme Ltd"]
    assert names.issuers == []
    assert [(p.role, p.text) for p in names.proposed] == [("issuer", "Acme Ltd")]


def test_a_rule_for_the_other_role_does_not_back_it():
    names = named(BETWEEN, Reply(("Acme Ltd",), ()))
    assert names.issuers == [] and proposed(names) == ["Acme Ltd"]
    assert names.proposed[0].reason.startswith("no rule backs issuer")
    names = named("Issued by Acme Ltd today.", Reply((), ("Acme Ltd",)))
    assert names.parties == [] and names.proposed[0].reason.startswith("no rule backs party")


def test_a_bare_for_does_not_back_a_party():
    text = "This Agreement is made between Acme Ltd and Beta Corp.\n\nFor the avoidance of doubt, Gamma plc is not a party.\n\nFor Delta Inc\n\nOn behalf of Eta Ltd"
    names = named(text, Reply((), ("Gamma plc", "Delta Inc", "Eta Ltd")))
    assert names.parties == [] and sorted(proposed(names)) == ["Delta Inc", "Eta Ltd", "Gamma plc"]


def test_letterhead_lines():
    def issuers(text, name="Acme Ltd"):
        return [(n.text, n.backed_by) for n in named(text, Reply((name,), ())).issuers]

    long_text = (
        "Many words follow the name here so that the rest of this line is longer than eighty characters"
    )
    body = "\n\n" + " ".join(["word"] * 40) + " end."
    assert issuers("Acme Ltd, 12 High Street, London" + body) == [("Acme Ltd", "issuer.letterhead")]
    assert issuers("From: Acme Ltd" + body) == [("Acme Ltd", "issuer.letterhead")]
    assert issuers("Dear Acme Ltd" + body + "\n\nthe end") == []
    assert issuers("To: Acme Ltd" + body) == []
    assert issuers("Acme Ltd " + long_text + body) == []
    assert issuers("Acme Ltd will pay now. It is due." + body) == []
    assert issuers("Acme Ltd will pay now." + body) == []
    assert issuers("Acme Ltd, 5 St. James Road" + body) == [("Acme Ltd", "issuer.letterhead")]


def test_an_issuer_signature_is_only_for_a_document_that_is_not_a_contract():
    body = " ".join(["word"] * 40) + " end."
    text = f"{body}\n\nSincerely\n\nAcme Ltd"
    names = named(text, Reply(("Acme Ltd",), ()))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Acme Ltd", "issuer.signature")]
    text = f"{body}\n\nSincerely\n\nFor Acme Ltd"
    assert [n.backed_by for n in named(text, Reply(("Acme Ltd",), ())).issuers] == ["issuer.signature"]
    text = f"{body}\n\nSincerely\n\nOn behalf of Acme Ltd"  # also an issuing cue, which comes first
    assert [n.backed_by for n in named(text, Reply(("Acme Ltd",), ())).issuers] == ["issuer.issued-by"]
    contract = f"{BETWEEN}\n\n{body}\n\nSincerely\n\nAcme Ltd"
    assert named(contract, Reply(("Acme Ltd",), ())).issuers == []
    defined = f'Zed Inc (the "Seller") sells. {body}\n\nSincerely\n\nAcme Ltd'
    assert named(defined, Reply(("Acme Ltd",), ())).issuers == []


def test_a_party_signature_follows_for_and_on_behalf_of_or_stands_above_by_or_name():
    head = "This Agreement is made between Acme Ltd and Beta Corp. " + " ".join(["word"] * 40) + " end."
    text = f"{head}\n\nFor and on behalf of Gamma plc\n\nDelta Inc\n\nBy: Jane Roe\n\nEta Ltd\n\nSigned\n\nTheta Ltd\n\nName: Joe"
    names = named(text, Reply((), ("Gamma plc", "Delta Inc", "Eta Ltd", "Theta Ltd")))
    assert [(n.text, n.backed_by) for n in names.parties] == [
        ("Gamma plc", "party.signature"),
        ("Delta Inc", "party.signature"),
        ("Theta Ltd", "party.signature"),
    ]
    assert proposed(names) == ["Eta Ltd"]
    plain = "Notice\n\nFor and on behalf of Gamma plc\n\nDelta Inc\n\nBy: Jane Roe"
    assert named(plain, Reply((), ("Gamma plc", "Delta Inc"))).parties == []  # not a contract


def test_a_definition_names_a_party_only_at_its_exact_range():
    text = 'Acme Ltd (the "Contractor") shall pay. Issued by Beta Corp.\n\n' + FORMS + EXECUTED  # R28(b)
    names = named(text, Reply((), ("Acme Ltd", "Acme")))
    assert [(n.text, n.backed_by) for n in names.parties] == [("Acme Ltd", "party.definition")]
    assert proposed(names) == ["Acme"] and names.proposed[0].reason.startswith("no rule backs party")


def test_a_definition_passage_read_under_another_marker_still_backs_a_party():
    text = 'Prepared by Gamma plc, Acme Ltd (the "Contractor") shall pay.\n\n' + FORMS + EXECUTED  # R28(b)
    document = doc(text)
    found = places(document)
    reads = read_passages(found)
    # each read once, under the first marker
    assert [place.kind for place, _ in reads] == ["opening", "opening", "opening"]
    assert [p.kind for p in found if p.definitions] == ["definition"]
    names = named(document, Reply((), ("Acme Ltd",)))
    assert [(n.text, n.backed_by) for n in names.parties] == [("Acme Ltd", "party.definition")]


def test_a_name_in_a_passage_the_model_did_not_read_is_unquoted():
    long = "Issued by Zeta Holdings " + "filler " * 700 + "end."
    document = doc("Acme Ltd\n\n" + long)
    assert len(long) > MODEL_INPUT_CHARS
    read = " ".join(p.text for _, p in read_passages(places(document)))
    assert "Zeta Holdings" not in read
    names = named(document, Reply(("Zeta Holdings", "Acme Ltd"), ()))
    assert [n.text for n in names.issuers] == ["Acme Ltd"]
    assert names.flags[0].message.startswith("1 names")


def test_names_too_short_too_long_or_digits_are_dropped_silently():
    text = f"Issued by A and 12345 and {'Longname ' * 30}end."
    names = named(text, Reply(("A", "12345", "12 345", "Longname " * 30), ()))
    assert names.issuers == [] and names.proposed == [] and names.flags == []


def test_values_are_de_duplicated_by_text_within_each_list():
    names = named("Issued by Acme Ltd.", Reply(("Acme Ltd", "Acme  Ltd", "the Acme Ltd"), ()))
    assert [n.text for n in names.issuers] == ["Acme Ltd"]


def test_aliases_come_from_accepted_lines_and_equal_a_name_or_proposal():
    text = (
        "Issued by the Central Board of Direct Taxes (CBDT) today.\n\n"
        "Bank of America (BOA) said it. Unrelated Widgets Ltd (UWL) too."
    )
    names = named(text, Reply(("Central Board of Direct Taxes", "CBDT", "Bank  of America"), ()))
    assert [(a.full, a.short, a.line_ids) for a in names.aliases] == [
        ("Central Board of Direct Taxes", "CBDT", ["l0"]),
        ("Bank of America", "BOA", ["l1"]),
    ]
    document = doc(text)
    document.pages[0].lines[0].status = "flagged"
    again = named(document, Reply(("Central Board of Direct Taxes",), ()))
    assert again.aliases == []


def test_places_record_each_kinds_line_ids():
    document = doc("Acme Ltd\n\nIssued by Acme Ltd here.")
    names = named(document, Reply((), ()))
    assert [(p.kind, p.line_ids) for p in names.places] == [
        (p.kind, list(dict.fromkeys(i for q in p.passages for i in q.line_ids))) for p in places(document)
    ]
    assert names.places and all(p.line_ids for p in names.places)


def test_no_reply_gives_only_confirmed_values():
    names = named("Issued by Acme Ltd.", None, confirm=RoleValues(issuer=("Acme Ltd",)))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Acme Ltd", "ragnaroq.toml")]
    assert named("Issued by Acme Ltd.", None).issuers == []


def test_an_unreadable_reply_is_none():
    assert parse_reply('{"issuer": ["A"]}') is None
    assert parse_reply('```json\n{"issuer": [], "parties": ["B"]}\n```') == Reply((), ("B",))
    assert parse_reply('  {"issuer": [], "parties": []}  ') == Reply((), ())


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not json",
        "[]",
        '{"issuer": [], "parties": [], "extra": []}',
        '{"issuer": "A", "parties": []}',
        '{"issuer": [1], "parties": []}',
        '{"issuer": [null], "parties": []}',
        '{"issuer": [], "parties": [' + ",".join(['"a"'] * 11) + "]}",
        '```json\n```json\n{"issuer": [], "parties": []}\n```\n```',
        "[" * 100000,
    ],
)
def test_parse_reply_is_strict(raw):
    assert parse_reply(raw) is None


def test_parse_reply_takes_ten_names_and_a_bare_fence():
    ten = ",".join(['"a"'] * 10)
    assert len(parse_reply('{"issuer": [' + ten + '], "parties": []}').issuer) == 10
    assert parse_reply('```\n{"issuer": [], "parties": []}\n```') == Reply((), ())


@pytest.mark.timing
def test_a_hostile_reply_and_text_run_in_linear_time():
    import time

    text = "This Agreement is made between " + "Acme Ltd and " * 300 + "Beta Corp. " + "a " * 1000
    reply = Reply(tuple("Acme Ltd" for _ in range(5)) + ("a a a a a a a",), ("Acme Ltd", "a " * 90 + "b"))
    start = time.perf_counter()
    named(text, reply)
    assert time.perf_counter() - start < 2


def test_naming_is_deterministic():
    one = named(BETWEEN, Reply(("Acme Ltd",), ("Acme Ltd", "Beta Corp", "Gamma plc")))
    two = named(BETWEEN, Reply(("Acme Ltd",), ("Acme Ltd", "Beta Corp", "Gamma plc")))
    assert one == two


# --- Task 6 fix wave 1 (R16) ----------------------------------------------------------------------------------

WHOLE = "This Agreement is made on 1 May 2020 between Acme Holdings Ltd and Beta Trading Corp, which replaces the old one."


def test_a_party_must_be_the_whole_name_between_clean_edges():  # R16(a)
    names = named(
        WHOLE + EXECUTED,
        Reply(
            (),
            ("Acme", "Acme Holdings", "Ltd", "and", "Beta Trading", "Acme Holdings Ltd", "Beta Trading Corp"),
        ),
    )
    assert backed_parties(names) == ["Acme Holdings Ltd", "Beta Trading Corp"]
    assert {n.backed_by for n in names.parties} == {"party.between"}
    assert sorted(proposed(names)) == sorted(
        ["Acme", "Acme Holdings", "Beta Trading"]
    )  # "Ltd" and "and": no shape (R17 a)


def test_an_issuer_must_be_the_whole_name():  # R16(a)
    text = "Issued by the Central Board of Direct Taxes."
    names = named(text, Reply(("Central Board", "Central Board of Direct Taxes"), ()))
    assert [n.text for n in names.issuers] == ["Central Board of Direct Taxes"]
    assert proposed(names) == ["Central Board"]


def test_a_name_that_runs_on_across_a_line_break_is_not_whole():  # R16(a); a formation sentence (R27 c)
    text = "This Agreement is made between Beta Holdings\nLimited and Gamma plc" + EXECUTED
    names = named(text, Reply((), ("Beta Holdings", "Gamma plc")))
    assert backed_parties(names) == ["Gamma plc"]
    assert proposed(names) == ["Beta Holdings"]


def test_numbered_parties_have_clean_left_edges():  # R16(a)
    text = "This Agreement is made between (1) Acme Ltd and (2) Beta Corp." + EXECUTED
    assert backed_parties(named(text, Reply((), ("Acme Ltd", "Beta Corp")))) == ["Acme Ltd", "Beta Corp"]
    for lead in ("(a)", "(iv)", "(IV)"):
        text = f"This Agreement is made between {lead} Acme Ltd and Beta Corp." + EXECUTED
        assert backed_parties(named(text, Reply((), ("Acme Ltd",)))) == ["Acme Ltd"], lead
    for lead in ("1.", "a.", "(1)", "THE (2)", "between the", "AND", "x,", "x;", "x:"):
        assert _left_edge(f"{lead} Acme Ltd", len(lead) + 1), lead
    for lead in ("of", "1", "(1", "Acme", "of the"):
        assert not _left_edge(f"{lead} Acme Ltd", len(lead) + 1), lead


def test_the_left_edge_of_a_between_party():  # R16(a)
    text = "This Agreement is made between Acme Ltd and Beta Corp, and shall be governed by the laws of England and Wales."
    names = named(text + EXECUTED, Reply((), ("Acme Ltd", "Beta Corp", "England and Wales")))
    assert backed_parties(names) == ["Acme Ltd", "Beta Corp"]
    assert proposed(names) == ["England and Wales"]
    the = "This Agreement is made between The Acme Ltd and the Beta Corp, THE Gamma plc." + EXECUTED
    assert backed_parties(named(the, Reply((), ("Beta Corp", "Gamma plc")))) == ["Beta Corp", "Gamma plc"]
    assert backed_parties(
        named(
            "This Agreement is made between: Acme Ltd, Beta Corp." + EXECUTED,
            Reply((), ("Acme Ltd", "Beta Corp")),
        )
    ) == [
        "Acme Ltd",
        "Beta Corp",
    ]


def test_a_letterhead_name_may_be_followed_by_an_address():  # R16(a)
    body = "\n\n" + " ".join(["word"] * 40) + " end."
    names = named("ACME LTD 12 High Street, London" + body, Reply(("ACME LTD",), ()))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("ACME LTD", "issuer.letterhead")]


def test_a_comma_and_a_legal_suffix_belong_to_the_name():  # R16(a)
    text = "This Agreement is made between Acme, Inc. and Beta Corp." + EXECUTED
    names = named(text, Reply((), ("Acme, Inc.", "Acme")))
    assert backed_parties(names) == ["Acme, Inc."]
    assert proposed(names) == ["Acme"]


@pytest.mark.parametrize(
    "word",
    ["Company", "Licensee", "the SELLER", "THE SELLER", "The Buyers", "Sellers", "Agent", "the Boards"],
)
def test_a_role_word_is_dropped_and_is_no_value_or_proposal(word):  # R16(b)
    text = f"Issued by the IRS. This Agreement is made between {word} and Acme Ltd."
    names = named(text, Reply((word,), (word,)))
    assert names.issuers == [] and names.parties == [] and names.proposed == [] and names.flags == []


def test_an_acronym_is_not_a_role_word():  # R16(b)
    names = named("Issued by the IRS today.", Reply(("the IRS",), ()))
    assert [n.text for n in names.issuers] == ["IRS"]


SIGNED = (
    "This Agreement is made between Acme Ltd and Beta Corp.\n\nFor and on behalf of Beta Corp\n\nBy: ____"
)


def test_for_and_on_behalf_of_in_a_contract_does_not_back_an_issuer():  # R16(c)
    names = named(SIGNED, Reply(("Beta Corp",), ("Beta Corp",)))
    assert names.issuers == []
    assert [(p.role, p.text) for p in names.proposed] == [("issuer", "Beta Corp")]
    assert [(n.text, n.backed_by) for n in names.parties] == [("Beta Corp", "party.between")]


def test_for_and_on_behalf_of_outside_a_contract_is_an_issuing_cue():  # R17(c) replaces R16(c)
    names = named("Notice\n\nFor and on behalf of Acme Ltd\n\nBy: ____", Reply(("Acme Ltd",), ()))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Acme Ltd", "issuer.issued-by")]


def test_an_on_behalf_of_signature_backs_an_issuer_only_outside_a_contract():  # R16(c)
    body = " ".join(["word"] * 40) + " end."
    plain = f"{body}\n\nSincerely\n\nSigned on behalf of the Board of Acme Trust"
    assert [n.backed_by for n in named(plain, Reply(("Board of Acme Trust",), ())).issuers] == [
        "issuer.issued-by"
    ]
    contract = f"{BETWEEN}\n\n{body}\n\nSincerely\n\nSigned on behalf of the Board of Acme Trust"
    names = named(contract, Reply(("Board of Acme Trust",), ()))
    assert names.issuers == [] and proposed(names) == ["Board of Acme Trust"]


def test_on_behalf_of_outside_a_signature_still_backs_an_issuer():  # R16(c)
    text = "On behalf of the Commissioner of Taxes, this guidance is issued."
    names = named(text, Reply(("Commissioner of Taxes",), ()))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Commissioner of Taxes", "issuer.issued-by")]
    # a cue after other words of its sentence backs nothing (R33 rule 4)
    text = "This guidance is issued on behalf of the Commissioner of Taxes."
    assert named(text, Reply(("Commissioner of Taxes",), ())).issuers == []


@pytest.mark.timing
def test_parse_reply_is_linear_on_a_long_fence():  # R16(d)
    import time

    start = time.perf_counter()
    assert parse_reply("```json\n" + "\n" * 200000 + "x") is None
    assert parse_reply("```json\n" + " \n" * 100000 + "```x") is None
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize(
    "raw",
    [
        '```JSON  \n{"issuer": [], "parties": ["B"]}\n```',
        '```\n{"issuer": [], "parties": ["B"]}  \n```  ',
        '  ```json \n\n{"issuer": [], "parties": ["B"]}\n\n```',
    ],
)
def test_parse_reply_takes_a_fence_in_any_case_with_trailing_spaces(raw):  # R16(d)
    assert parse_reply(raw) == Reply((), ("B",))


@pytest.mark.parametrize(
    "raw",
    [
        '```yaml\n{"issuer": [], "parties": []}\n```',
        '```json {"issuer": [], "parties": []}\n```',
        '```json\n{"issuer": [], "parties": []}',
        '```json{"issuer": [], "parties": []}```',
        "```\n```",
    ],
)
def test_parse_reply_refuses_a_malformed_fence(raw):  # R16(d)
    assert parse_reply(raw) is None


# --- guards that no test failed without (checked by mutation) ----------------------------------------------------


def test_a_name_must_start_at_a_word_boundary():
    # "Ltd." ends no sentence, so "today." does: the second cue starts its sentence (R33 rule 4)
    names = named("Issued by MAcme Ltd today. Prepared by Acme Ltd.", Reply(("Acme Ltd",), ()))
    assert [n.text for n in names.issuers] == ["Acme Ltd"]
    assert named("Issued by MAcme Ltd.", Reply(("Acme Ltd",), ())).flags[0].message.startswith("1 names")


def test_the_letterhead_rest_is_at_most_eighty_characters():
    body = "\n\n" + " ".join(["word"] * 40) + " end."

    def issuers(n):  # digits: a rest that ends in a lower-case word ends mid-sentence (R26 c v)
        return [x.backed_by for x in named("Acme Ltd " + "1" * n + body, Reply(("Acme Ltd",), ())).issuers]

    assert issuers(80) == ["issuer.letterhead"]
    assert issuers(81) == []


def test_a_letterhead_name_closed_by_a_lone_full_stop():
    body = "\n\n" + " ".join(["word"] * 40) + " end."
    names = named("Acme Ltd." + body, Reply(("Acme Ltd",), ()))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Acme Ltd", "issuer.letterhead")]
    assert named("Acme Ltd. Then" + body, Reply(("Acme Ltd",), ())).issuers == []


def test_for_and_on_behalf_of_with_a_colon_backs_a_party():
    text = f"{BETWEEN}\n\nFor and on behalf of: Gamma plc\n\nBy: ____"
    names = named(text, Reply((), ("Gamma plc",)))
    assert [(n.text, n.backed_by) for n in names.parties] == [("Gamma plc", "party.signature")]


def test_a_name_after_name_colon_is_a_signatory():
    text = f"{BETWEEN}\n\nFor Gamma plc\n\nName: Jane Roe"
    names = named(text, Reply((), ("Jane Roe",)))
    assert names.parties == [] and names.proposed[0].reason == "signs for a party"
    by = named(f"{BETWEEN}\n\nFor Gamma plc\n\nBy: Jane Roe", Reply((), ("Jane Roe",)))
    assert by.proposed[0].reason == "signs for a party"


def test_an_unbacked_value_is_grounded_at_its_first_accepted_occurrence():
    document = doc("Gamma plc was here.\n\nGamma plc was there.")
    document.pages[0].lines[0].status = "flagged"
    names = named(document, Reply(("Gamma plc",), ()))
    (proposal,) = names.proposed
    assert (proposal.line_ids, proposal.status) == (["l1"], "accepted")
    assert proposal.reason.startswith("no rule backs issuer")


def test_occurrences_are_taken_in_document_order():
    filler = [f"Filler paragraph number {k} of the text." for k in range(30)]
    filler[12] = 'Zed Inc (the "Seller") sells.'
    filler[20] = "This Agreement is made between Acme Ltd and Beta Corp."
    filler[30 - 1] = 'Acme Ltd (the "Buyer") buys.'
    names = named("\n\n".join(filler) + EXECUTED, Reply((), ("Acme Ltd",)))
    (party,) = names.parties
    assert (party.line_ids, party.backed_by) == (["l20"], "party.between")


def test_only_the_line_directly_above_by_or_name_backs_a_party():
    long = "x" * 1100
    text = f"{BETWEEN}\n\nDelta Inc\n\n{long}\n\nName: Joe\n\nEta Ltd\n\nBy: Jane"
    names = named(text, Reply((), ("Delta Inc", "Eta Ltd")))
    assert [(n.text, n.backed_by) for n in names.parties] == [("Eta Ltd", "party.signature")]
    assert proposed(names) == ["Delta Inc"]


def test_an_issuing_cue_starts_a_word_and_the_is_a_word():
    for text in (
        "Unissued by Acme Ltd today.",
        "Reissued by Acme Ltd today.",
        "Issued bythe Acme Ltd today.",
        "Issued by bathe Acme Ltd.",
    ):
        names = named(text, Reply(("Acme Ltd",), ()))
        assert names.issuers == [] and proposed(names) == ["Acme Ltd"], text
    assert named("Issued by the Acme Ltd today.", Reply(("Acme Ltd",), ())).issuers != []


def test_reject_compares_with_whitespace_collapsed():
    text = "Issued by Acme  Ltd today."
    assert named(text, Reply(("Acme Ltd",), ()), reject=RoleValues(issuer=("Acme Ltd",))).issuers == []
    assert named(text, Reply(("Acme Ltd",), ()), reject=RoleValues(issuer=("Acme   Ltd",))).issuers == []
    assert (
        named(
            "Issued by Acme Ltd today.", Reply(("Acme Ltd",), ()), reject=RoleValues(issuer=("Acme \n Ltd",))
        ).issuers
        == []
    )
    assert named(text, Reply(("Acme Ltd",), ())).issuers != []


def test_reject_compares_parties_and_proposals_with_whitespace_collapsed():
    text = "This Agreement is made between Acme  Ltd and Beta Corp. Prepared by Gamma  plc." + EXECUTED
    reply = Reply(("Gamma plc",), ("Acme Ltd", "Beta Corp"))
    base = named(text, reply)
    assert backed_parties(base) == ["Acme  Ltd", "Beta Corp"]
    assert base.issuers == [] and proposed(base) == ["Gamma  plc"]  # a contract's issuing cue (R26 c iv)
    names = named(text, reply, reject=RoleValues(issuer=("Gamma plc",), parties=("Acme   Ltd",)))
    assert backed_parties(names) == ["Beta Corp"]
    assert names.issuers == [] and proposed(names) == []
    spaced = named(text, Reply(("Acme Ltd",), ()), reject=RoleValues(issuer=("Acme Ltd",)))
    assert proposed(spaced) == []
    assert proposed(named(text, Reply(("Acme Ltd",), ()))) == ["Acme  Ltd"]


# --- Task 6, fix wave 2 (R17) -----------------------------------------------------------------------------------

FILL = "\n\n".join(
    f"Clause {i} sets out terms that apply here and nothing more than that." for i in range(30)
)


def issuer_pairs(names):
    return [(n.text, n.backed_by) for n in names.issuers]


def party_pairs(names):
    return [(n.text, n.backed_by) for n in names.parties]


@pytest.mark.parametrize(
    "reply",
    [
        "the",
        "and",
        "by",
        '"Seller"',
        "\u201cSeller\u201d",
        "SELLER:",
        "the,",
        "",
        "AND",
        "And",
        "BY",
        "*Acme Holdings",
    ],
)
def test_a_reply_that_is_not_name_shaped_gives_nothing(reply):  # R17(a)
    names = named(f"This Agreement is made between {reply} and Beta Corp.", Reply((reply,), (reply,)))
    assert names.issuers == [] and names.parties == [] and names.proposed == [] and names.flags == []


def test_a_name_is_cleaned_before_it_is_grounded():  # R17(a)
    text = (
        "This Agreement is made between GARRETT MOTION INC., a Delaware corporation, and Beta Corp."
        + EXECUTED
    )
    names = named(text, Reply((), ("GARRETT MOTION INC.,",)))
    assert party_pairs(names) == [("GARRETT MOTION INC.", "party.between")]
    text = "This Agreement is made between Acme Ltd and Glu Mobile Inc." + EXECUTED
    assert party_pairs(named(text, Reply((), ("and Glu Mobile Inc.",)))) == [
        ("Glu Mobile Inc.", "party.between")
    ]
    text = "This Agreement is made between the Acme Ltd and Beta Corp." + EXECUTED
    assert party_pairs(named(text, Reply((), ("the the Acme Ltd",)))) == [("Acme Ltd", "party.between")]
    text = "This Agreement is made between Acme Ltd and Beta Corp." + EXECUTED
    for quoted in ('"Acme Ltd"', "\u201cAcme Ltd\u201d", "'Acme Ltd,'", "Acme Ltd;", "Acme Ltd:"):
        assert party_pairs(named(text, Reply((), (quoted,)))) == [("Acme Ltd", "party.between")], quoted
    text = "This Agreement is made between GARRETT MOTION INC., a Delaware corporation, and Beta Corp."
    assert named(text, Reply((), ("a Delaware corporation",))).parties == []


def test_a_name_with_no_capitalised_name_word_is_no_value_and_no_proposal():  # R17(a)
    text = "This Agreement is made between Acme Ltd and Beta Corp. It is signed by a Ltd. and the Co."
    names = named(text, Reply(("Ltd.", "the Inc", "OF THE", "12 345"), ("Ltd.", "and the", "& Co.")))
    assert names.issuers == [] and names.parties == [] and names.proposed == [] and names.flags == []


@pytest.mark.parametrize(
    "name",
    ["DISCLOSING PARTY", "RECEIVING PARTY", "Party A", "First Party", "THE DEVELOPER", "Developer",
     "Publisher", "Company.", "the Parties", "Party 1", "Each Party", "An Insured", "Seller Ltd"],
)  # fmt: skip
def test_a_role_name_is_dropped_word_by_word(name):  # R17(b)
    names = named(f"This Agreement is made between {name} and Beta Corp." + EXECUTED, Reply((name,), (name,)))
    assert names.issuers == [] and names.parties == [] and names.proposed == []


@pytest.mark.parametrize(
    "name", ["Acme Developer Ltd", "Party City Holdings Inc.", "Bank of America", "Acme Seller Ltd"]
)
def test_a_name_holding_a_word_that_is_not_a_role_word_is_kept(name):  # R17(b)
    names = named(f"This Agreement is made between {name} and Beta Corp." + EXECUTED, Reply((), (name,)))
    assert party_pairs(names) == [(name, "party.between")]


def test_every_added_role_word_is_a_role_word():  # R17(b)
    added = """developer publisher insurer insured reinsurer carrier shipper consignor consignee servicer
    originator depositor underwriter obligor obligee pledgor pledgee mortgagor mortgagee sublessor sublessee
    sublicensor sublicensee producer artist author talent venturer collaborator dealer broker merchant retailer
    wholesaler importer exporter transferor transferee acquirer host payer payee debtor creditor surety
    indemnitor indemnitee executive officer adviser advisor manager counterparty""".split()
    for word in added:
        text = f"This Agreement is made between the {word.title()} and Beta Corp." + EXECUTED
        assert named(text, Reply((), (f"the {word.title()}", word.title()))).parties == [], word
    for word in "disclosing receiving first second third other contracting defaulting non-defaulting".split():
        name = f"{word.title()} Party"
        text = f"This Agreement is made between {name} and Beta Corp." + EXECUTED
        assert named(text, Reply((), (name,))).parties == [], word
    for word in "indemnifying indemnified relevant each either both".split():
        name = f"{word.title()} Party"
        text = f"This Agreement is made between {name} and Beta Corp." + EXECUTED
        assert named(text, Reply((), (name,))).parties == [], word


def test_a_role_term_with_no_definition_and_one_unlisted_word_is_dropped():  # R15(a) shape
    text = "This Agreement is made between the Vendee and the Furnishing Party." + EXECUTED
    names = named(text, Reply((), ("the Vendee", "The Vendee", "the Furnishing Party")))
    assert names.parties == [] and names.proposed == []


@pytest.mark.parametrize(
    "line",
    [
        "For & on behalf of Acme Ltd",
        "On behalf of Acme Ltd",
        "For  and on behalf of Acme Ltd",
        "For\nand on behalf of Acme Ltd",
        "FOR, AND ON BEHALF OF Acme Ltd",
    ],
)
def test_on_behalf_of_in_any_spelling_backs_no_issuer_in_a_contract(line):  # R17(c)
    text = f"This Agreement is made between Acme Ltd and Beta Corp.\n\n{line}\n\n{FILL}" + EXECUTED
    names = named(text, Reply(("Acme Ltd",), ("Acme Ltd",)))
    assert names.issuers == []
    assert [p.role for p in names.proposed] == ["issuer"]
    assert party_pairs(names) == [("Acme Ltd", "party.between")]


def test_on_behalf_of_backs_an_issuer_outside_a_contract_in_any_spelling():  # R17(c)
    text = "Signed for and on behalf of Alder Brook Foundation."
    assert issuer_pairs(named(text, Reply(("Alder Brook Foundation",), ()))) == [
        ("Alder Brook Foundation", "issuer.issued-by")
    ]
    text = "Signed on behalf of the Commissioner of Taxes."  # the cue starts its sentence (R33 rule 4)
    assert issuer_pairs(named(text, Reply(("Commissioner of Taxes",), ()))) == [
        ("Commissioner of Taxes", "issuer.issued-by")
    ]
    for line in (
        "For & on behalf of",
        "For  and on behalf of",
        "For\nand on behalf of",
        "For, and on behalf of",
    ):
        text = f"{FILL}\n\n{line} Alder Brook Foundation\n\n{FILL}"
        assert issuer_pairs(named(text, Reply(("Alder Brook Foundation",), ()))) == [
            ("Alder Brook Foundation", "issuer.issued-by")
        ], line


def test_a_party_signature_cue_is_matched_on_collapsed_text():  # R17(c)
    for line in (
        "For  and on behalf of Beta Corp",
        "FOR AND ON BEHALF OF Beta Corp",
        "For &  on behalf of Beta Corp",
    ):
        text = f"This Agreement is made between Acme Ltd and Delta Inc.\n\n{line}\n\nBy: ____"
        assert party_pairs(named(text, Reply((), ("Beta Corp",)))) == [("Beta Corp", "party.signature")], line
    text = "This Agreement is made between Acme Ltd and Delta Inc.\n\nBY: Jane Roe"
    names = named(text, Reply((), ("Jane Roe",)))
    assert names.parties == [] and names.proposed[0].reason == "signs for a party"


def test_a_sentence_rule_does_not_run_on_a_one_line_passage():  # R17(d)
    document = lines_document(
        ["This Agreement is made between Acme Ltd and Beta", "Holdings Limited.", EXECUTED.strip()]
    )
    names = named(document, Reply((), ("Beta",)))
    assert names.parties == []
    document = lines_document(["Issued by Harbour Valley", "Water Authority."])
    assert named(document, Reply(("Harbour Valley",), ())).issuers == []


def test_stacked_letterhead_lines_are_separate_parts():  # R17(d)
    document = lines_document(["INTERNAL REVENUE SERVICE", "DEPARTMENT OF THE TREASURY", "Notice 2026-1"])
    names = named(document, Reply(("INTERNAL REVENUE SERVICE",), ()))
    assert issuer_pairs(names) == [("INTERNAL REVENUE SERVICE", "issuer.letterhead")]


def test_an_issuer_is_backed_in_a_notice_only_when_it_has_no_between_place():  # R17(d), R26(c)(iv), R28(b)
    notice = "Issued by Harbour Valley Water Authority."
    names = named(notice, Reply(("Harbour Valley Water Authority",), ()))
    assert issuer_pairs(names) == [("Harbour Valley Water Authority", "issuer.issued-by")]
    # a sentence with "between ... and ..." is a between place, and a document with one passes no issuer gate:
    # its issuing cues back no issuer (R26 c iv, R28 b restores f1cfe21's test): the cost on a notice that says
    # "between"
    for line in (
        "The office is open between nine in the morning and three in the afternoon.",
        "The office lease is made between the Authority and its landlord.",
    ):
        names = named(f"{notice}\n\n{line}", Reply(("Harbour Valley Water Authority",), ()))
        assert names.issuers == [] and proposed(names) == ["Harbour Valley Water Authority"], line


# --- R17 item 5: rules that no test failed without --------------------------------------------------------------


def test_the_right_edge_of_a_letterhead_name():
    body = "Harbour Valley Water Authority\n\nNotice 2026-1"
    names = named(body, Reply(("Harbour Valley", "Harbour Valley Water Authority"), ()))
    assert issuer_pairs(names) == [("Harbour Valley Water Authority", "issuer.letterhead")]
    assert proposed(names) == ["Harbour Valley"]


def test_the_right_edge_of_a_party_signature_name():
    head = "This Agreement is made between Acme Ltd and Delta Inc."
    names = named(f"{head}\n\nFor and on behalf of Beta Corp Holdings\n\nBy: ____", Reply((), ("Beta Corp",)))
    assert names.parties == [] and proposed(names) == ["Beta Corp"]
    names = named(f"{head}\n\nFor and on behalf of Beta Corp\n\nBy: ____", Reply((), ("Beta Corp",)))
    assert party_pairs(names) == [("Beta Corp", "party.signature")]


@pytest.mark.parametrize("stop", [", that", ", whose", " whereas", ", which", ", who", ";"])
def test_a_name_after_and_behind_a_span_stop_is_not_a_party(stop):
    text = f"This Agreement is made between Acme Ltd and Beta Corp{stop} Gamma plc and Delta Inc." + EXECUTED
    names = named(text, Reply((), ("Acme Ltd", "Beta Corp", "Gamma plc", "Delta Inc.")))
    assert backed_parties(names) == ["Acme Ltd", "Beta Corp"]
    assert sorted(proposed(names)) == ["Delta Inc.", "Gamma plc"]


def test_a_word_that_only_starts_like_a_stop_does_not_end_the_span():
    text = "This Agreement is made between Acme Ltd and Beta Corp, whole Gamma plc and Delta Inc." + EXECUTED
    names = named(text, Reply((), ("Delta Inc.",)))
    assert backed_parties(names) == ["Delta Inc."]


def test_bracketed_names_and_stops_are_skipped_in_a_between_span():
    text = (
        "This Agreement is made between Acme Ltd (previously Old Co, and Gamma plc) and Beta Corp." + EXECUTED
    )
    names = named(text, Reply((), ("Acme Ltd", "Gamma plc", "Beta Corp")))
    assert backed_parties(names) == ["Acme Ltd", "Beta Corp"] and proposed(names) == ["Gamma plc"]
    text = "This Agreement is made between Acme Ltd (a company; formerly Old Co) and Beta Corp." + EXECUTED
    assert backed_parties(named(text, Reply((), ("Beta Corp",)))) == ["Beta Corp"]


def test_a_for_prefix_backs_an_issuer_signature_and_so_does_an_on_behalf_of_one_no_cue_reaches():
    body = " ".join(["word"] * 40) + " end."
    text = f"{body}\n\nSincerely\n\nFor Alder Brook Foundation"
    assert issuer_pairs(named(text, Reply(("Alder Brook Foundation",), ()))) == [
        ("Alder Brook Foundation", "issuer.signature")
    ]
    cued = "\n\n".join(
        f"Report {i} was issued by Zed {i} Inc." for i in range(3)
    )  # fills the issued-by place
    text = f"{cued}\n\n{body}\n\nSincerely\n\nOn behalf of Alder Brook Foundation"
    assert issuer_pairs(named(text, Reply(("Alder Brook Foundation",), ()))) == [
        ("Alder Brook Foundation", "issuer.signature")
    ]


def test_a_the_and_one_unlisted_word_is_a_role_shape_and_so_are_two_words_ending_in_party():
    text = "This Agreement is made between the Vendee and the Furnishing Party." + EXECUTED
    assert named(text, Reply((), ("the Vendee",))).parties == []
    assert named(text, Reply((), ("the Furnishing Party",))).parties == []
    assert named(text, Reply((), ("the Vendee", "the Furnishing Party"))).proposed == []


def test_one_alias_is_recorded_once_however_often_it_is_spelled_out():
    text = "Issued by the Central Board of Direct Taxes (CBDT).\n\nsee the Central Board of Direct Taxes (CBDT) again."
    names = named(text, Reply(("Central Board of Direct Taxes",), ()))
    assert [(a.full, a.short) for a in names.aliases] == [("Central Board of Direct Taxes", "CBDT")]


def test_a_defined_name_is_proposed_once_for_every_role_term_that_names_it():
    text = 'Acme Ltd (the "Contractor") and Acme Ltd (the "Supplier") agree.'
    assert proposed(named(text, Reply((), ("the Contractor", "the Supplier")))) == ["Acme Ltd"]
    assert proposed(named(text, Reply((), ("the Contractor", "the Contractor")))) == ["Acme Ltd"]


def test_a_cue_cut_by_the_window_is_not_a_cue():
    lead = "Notice issued by Zed Inc, then re"
    tail = "issued by"
    text = (
        lead + tail + " " * (200 - len(tail)) + "Acme Ltd."
    )  # the 200-character window begins inside "reissued"
    assert named(text, Reply(("Acme Ltd",), ())).issuers == []


def test_on_behalf_of_must_start_a_word_to_be_a_cue():
    text = "Issued by Zed Inc, hereon behalf of Acme Ltd."
    assert named(text, Reply(("Acme Ltd",), ())).issuers == []


# --- Task 6, fix wave 3 (R18) -----------------------------------------------------------------------------------


def nothing(names):
    return names.issuers == [] and names.parties == [] and names.proposed == [] and names.flags == []


@pytest.mark.parametrize(
    "quoted", ['"Acme Ltd",', '"Acme Ltd,"', "“Acme Ltd”;", "'Acme Ltd';,", ' "Acme Ltd" ,: ']
)
def test_the_cleaning_loop_strips_punctuation_and_a_matching_quote_pair_until_nothing_changes(
    quoted,
):  # R18(a)
    text = "This Agreement is made between Acme Ltd and Beta Corp." + EXECUTED
    assert party_pairs(named(text, Reply((), (quoted,)))) == [("Acme Ltd", "party.between")]


def test_a_quote_is_stripped_only_as_a_matching_pair():  # R18(a)
    text = "This Agreement is made between Acme Ltd and Beta Corp." + EXECUTED
    for lone in ('"Acme Ltd', "“Acme Ltd", "‘Acme Ltd”"):
        assert named(text, Reply((), (lone,))).parties == [], lone


def test_the_role_term_lookup_runs_on_the_cleaned_name():  # R18(a)
    text = 'This Agreement is made between Acme Ltd (the "Contractor") and Beta Corp.' + EXECUTED
    names = named(text, Reply((), ("and the Contractor",)))
    assert names.parties == [] and names.flags == []
    assert proposed(names) == ["Acme Ltd"]
    assert names.proposed[0].reason == "named only by its role term"
    assert names.proposed[0].role == "party"
    names = named(text, Reply((), ('"the Contractor",',)))
    assert proposed(names) == ["Acme Ltd"] and names.parties == []
    names = named(text, Reply((), ("and the Contractor", "Acme Ltd")))
    assert party_pairs(names) == [("Acme Ltd", "party.between")]


@pytest.mark.parametrize("name", ["北京公司", "भारत सरकार"])
def test_a_name_in_a_caseless_script_passes_the_first_letter_rule(name):  # R18(a)
    text = f"This Agreement is made between {name} and Beta Corp." + EXECUTED
    assert party_pairs(named(text, Reply((), (name,)))) == [(name, "party.between")]
    assert party_pairs(named(text, Reply((), (f'"{name}",',)))) == [(name, "party.between")]


@pytest.mark.parametrize(
    "name",
    [
        "Ltd Acme",
        "From: Acme Holdings Ltd",
        "Issued by Acme Holdings Ltd",
        "Acme Ltd, a company incorporated in England",
        "Acme Ltd and",
        "Bank of",
        "To Acme Holdings Ltd",
        "By Acme Holdings Ltd",
        "Name Acme Holdings Ltd",
        "Title Acme Holdings Ltd",
        "FOR AND ON BEHALF OF Acme Holdings Ltd",
        "On behalf of Acme Holdings Ltd",
        "Signed Acme Holdings Ltd",
        "Prepared by Acme Holdings Ltd",
        "Acme Holdings Ltd &",
        "Acme Holdings: Beta Ltd",
        "Seller delivers",
        "Acme Holdings Ltd of",
        "Acme Holdings Ltd de",
        "ACME HOLDINGS LTD BY",
        "From Acme Holdings Ltd",
        "Acme Corp delivers",
        "Acme Holdings Ltd shall",
    ],
)
def test_a_name_with_a_refused_shape_gives_nothing(name):  # R18(b)
    for text in (
        f"This Agreement is made between {name} and Beta Corp." + EXECUTED,
        f"{name}\n\nNotice 2026-1",
        f"Notice\n\nIssued by {name} today.",
    ):
        assert nothing(named(text, Reply((name,), (name,)))), (name, text)


@pytest.mark.parametrize(
    "name",
    [
        "Shenzhen LOHAS Supply Chain Management Co., Ltd.",
        "ESPACIO INFORMATION TECHNOLOGY, SA.",
        "Bank of America",
    ],
)
def test_a_real_name_ending_in_a_dotted_suffix_still_passes_the_shape_check(name):  # R18(b)
    text = f"This Agreement is made between {name} and Delta Inc." + EXECUTED
    assert party_pairs(named(text, Reply((), (name,)))) == [(name, "party.between")]


@pytest.mark.parametrize(
    "name", ["Toyota Motor Corp", "Bytes Inc", "Fromm Holdings Ltd", "Titleist Inc", "Acme plc"]
)
def test_a_cue_is_refused_only_as_a_whole_word_and_a_lower_case_suffix_ends_a_name(name):  # R18(b)
    text = f"This Agreement is made between {name} and Delta Inc." + EXECUTED
    assert party_pairs(named(text, Reply((), (name,)))) == [(name, "party.between")]


def test_a_plural_possessive_role_word_is_dropped():  # R18(d)
    for name in ("Sellers'", "Sellers\u2019"):
        text = "This Agreement is made between Sellers' and Delta Inc." + EXECUTED
        assert nothing(named(text, Reply((), (name,)))), name


# --- R18(c): the right edge

GLUED = [
    "Acme-Beta Ltd",
    "Acme/Beta Ltd",
    "Acme.com Ltd",
    "Acme_Beta Ltd",
    "Acme (UK) Ltd",
    "Acme’s Ltd",
    "Acme's Ltd",
]


@pytest.mark.parametrize("full", GLUED)
def test_a_name_is_not_backed_from_inside_a_longer_one(full):  # R18(c)
    between = named(f"This Agreement is made between {full} and Delta Inc." + EXECUTED, Reply((), ("Acme",)))
    assert between.parties == [] and proposed(between) == ["Acme"], full
    cued = named(f"Notice\n\nIssued by {full} today.", Reply(("Acme",), ()))
    assert cued.issuers == [] and proposed(cued) == ["Acme"], full
    head = named(f"{full}\n\nNotice 2026-1", Reply(("Acme",), ()))
    assert head.issuers == [] and proposed(head) == ["Acme"], full


@pytest.mark.parametrize("full", ['Acme Ltd (the "Seller")', "Acme Ltd.", "Acme Ltd, London", "Acme Ltd;"])
def test_a_whole_name_before_closing_punctuation_is_kept_whole(full):  # R18(c)
    between = named(
        f"This Agreement is made between {full} and Delta Inc." + EXECUTED, Reply((), ("Acme Ltd",))
    )
    assert party_pairs(between) == [("Acme Ltd", "party.between")], full
    cued = named(f"Notice\n\nIssued by {full} today.", Reply(("Acme Ltd",), ()))
    if "(" in full:  # a role definition makes the document a contract: no issuing cue backs (R26 c iv)
        assert cued.issuers == [] and proposed(cued) == ["Acme Ltd"], full
    else:
        assert issuer_pairs(cued) == [("Acme Ltd", "issuer.issued-by")], full
    if "(" not in full:  # a role definition makes the document a contract (R18 f)
        head = named(f"{full}\n\nNotice 2026-1", Reply(("Acme Ltd",), ()))
        assert issuer_pairs(head) == [("Acme Ltd", "issuer.letterhead")], full


@pytest.mark.parametrize(
    ("text", "runs"),
    [
        ("Acme Ltd", False),
        ("Acme Ltd today", False),
        ("Acme Ltd; x", False),
        ("Acme Ltd: x", False),
        ("Acme Ltd) x", False),
        ("Acme Ltd] x", False),
        ("Acme Ltd! x", False),
        ("Acme Ltd? x", False),
        ("Acme Ltd. x", False),
        ("Acme Ltd.", False),
        ('Acme Ltd" x', False),
        ("Acme Ltd\u201d x", False),
        ("Acme Ltd\u2019 x", False),
        ("Acme Ltd' x", False),
        ("Acme Ltd.com", True),
        ("Acme Ltd.5", True),
        ("Acme Ltd-Beta", True),
        ("Acme Ltd/Beta", True),
        ("Acme Ltd_Beta", True),
        ("Acme Ltd's", True),
        ("Acme Ltd\u2019s", True),
        ("Acme Ltd(UK)", True),
        ("Acme Ltd&Beta", True),
        ("Acme Ltd\u2014x", True),
        ("Acme (UK) Ltd", True),
        ("Acme (UK) is", False),
        ("Acme (UK)", False),
        ("Acme (the Seller) Ltd", False),
    ],
)
def test_the_right_edge_of_an_occurrence(text, runs):  # R18(c)
    end = 8 if text.startswith("Acme Ltd") else 4
    assert _runs_on(text, end) is runs, text


def test_a_full_stop_closes_a_name_only_when_no_letter_or_digit_follows():  # R18(c)
    text = "This Agreement is made between Acme Ltd.Beta and Delta Inc." + EXECUTED
    assert party_pairs(named(text, Reply((), ("Acme Ltd",)))) == []
    text = "This Agreement is made between Acme Ltd.5 and Delta Inc." + EXECUTED
    assert party_pairs(named(text, Reply((), ("Acme Ltd",)))) == []
    text = "This Agreement is made between Acme Ltd. and Delta Inc." + EXECUTED
    assert party_pairs(named(text, Reply((), ("Acme Ltd",)))) == [("Acme Ltd", "party.between")]


# --- R18(d): role words


@pytest.mark.parametrize(
    "name",
    [
        "Parties",
        "Both Parties",
        "Companies",
        "Agencies",
        "Subsidiaries",
        "Seller's",
        "Seller’s",
        "Seller/Buyer",
        "Landlord/Tenant",
        "Co-Owner",
        "Authorities",
        "Secretaries",
        "The Beneficiaries",
        "Licensees",
        "Seller-Buyer",
        "Sellers/Buyers",
    ],
)
def test_a_plural_possessive_or_joined_role_word_is_dropped(name):  # R18(d)
    text = f"This Agreement is made between {name} and Beta Corp." + EXECUTED
    assert nothing(named(text, Reply((name,), (name,)))), name


@pytest.mark.parametrize(
    "name", ["Acme Parties Ltd", "Party City Holdings Inc.", "Acme Agencies Ltd", "Co-Op Holdings Ltd"]
)
def test_a_name_holding_a_role_looking_word_is_not_a_role_word(name):  # R18(d)
    text = f"This Agreement is made between {name} and Beta Corp." + EXECUTED
    assert party_pairs(named(text, Reply((), (name,)))) == [(name, "party.between")]


# --- R18(e): a signatory is never a party

SIGNING = (
    "This Agreement is made between Acme Ltd and Delta Inc.\n\n"
    + FILL
    + "\n\nIN WITNESS WHEREOF the parties have signed.\n\nJane Roe\n\nName: Jane Roe\n\nTitle: Director\n\nBeta Corp"
)


def test_a_signatory_from_the_line_above_name_is_not_a_party():  # R18(e)
    names = named(SIGNING, Reply((), ("Jane Roe",)))
    assert names.parties == [] and proposed(names) == ["Jane Roe"]
    assert names.proposed[0].reason == "signs for a party"


def test_a_signatory_is_not_a_party_even_where_between_backs_the_name():  # R18(e)
    text = SIGNING.replace("between Acme Ltd and", "between Jane Roe and")
    names = named(text, Reply((), ("Jane Roe", "Delta Inc")))
    assert party_pairs(names) == [("Delta Inc", "party.between")]
    assert names.proposed[0].reason == "signs for a party"


def test_the_party_above_by_stays_backed_when_a_person_signs_below():  # R18(e)
    text = "This Agreement is made between Delta Inc and Beta Corp.\n\nACME LTD\n\nBy: ____\n\nName: Jane Roe"
    names = named(text, Reply((), ("ACME LTD", "Jane Roe")))
    assert party_pairs(names) == [("ACME LTD", "party.signature")]
    assert proposed(names) == ["Jane Roe"] and names.proposed[0].reason == "signs for a party"


# --- R18(f): a party is not the issuer of its contract by its letterhead

LETTER = (
    "MASTER SERVICES AGREEMENT\n\nAcme Ltd\n\nand\n\nBeta Corp\n\nThis Agreement is made between Acme Ltd and Beta Corp."
    + EXECUTED
)


def test_a_party_is_not_the_issuer_of_its_contract_by_its_letterhead():  # R18(f)
    names = named(LETTER, Reply(("Acme Ltd", "Beta Corp"), ("Acme Ltd", "Beta Corp")))
    assert names.issuers == []
    assert party_pairs(names) == [("Acme Ltd", "party.between"), ("Beta Corp", "party.between")]
    assert [(p.role, p.text, p.reason) for p in names.proposed] == [
        ("issuer", "Acme Ltd", "a party of this contract"),
        ("issuer", "Beta Corp", "a party of this contract"),
    ]


def test_a_quoted_or_articled_party_is_still_a_party_of_its_contract():  # R18(f)
    names = named(LETTER, Reply(("Acme Ltd",), ('"Acme Ltd"', "the Beta Corp")))
    assert names.issuers == []
    assert [(p.role, p.text, p.reason) for p in names.proposed] == [
        ("issuer", "Acme Ltd", "a party of this contract")
    ]


def test_a_role_definitions_name_is_not_an_issuer_by_its_letterhead():  # R18(f)
    text = 'Acme Ltd\n\nThis Agreement is made with Acme Ltd (the "Seller") and others.'
    names = named(text, Reply(("Acme Ltd",), ()))
    assert names.issuers == []
    assert [(p.text, p.reason) for p in names.proposed] == [("Acme Ltd", "a party of this contract")]


def test_a_letterhead_issuer_that_is_not_a_party_of_the_contract_stays_backed():  # R18(f), R28(b)
    # a between place and no formation sentence: R18(f) asks, and a document that makes parties would back no
    # letterhead at all (R28 b)
    text = "Gamma plc\n\nThe Agreement between Acme Ltd and Beta Corp is attached."
    names = named(text, Reply(("Gamma plc",), ("Acme Ltd",)))
    assert issuer_pairs(names) == [("Gamma plc", "issuer.letterhead")]


def test_a_letter_with_no_between_place_and_no_definition_backs_its_letterhead_issuer():  # R18(f)
    text = "Acme Ltd\n\nDear Sir, we write about Beta Corp and your account."
    names = named(text, Reply(("Acme Ltd",), ("Acme Ltd", "Beta Corp")))
    assert issuer_pairs(names) == [("Acme Ltd", "issuer.letterhead")]
    assert names.proposed != [] and "a party of this contract" not in [p.reason for p in names.proposed]


# --- R18(g): test gaps

CONTRACT = "This Agreement is made between Delta Inc and Gamma plc.\n\n"


def test_an_issuing_cue_must_start_a_word_after_collapsing_whitespace():  # R18(g)
    text = "Issued by Beta Ltd and reissued by Acme Ltd."
    assert named(text, Reply(("Acme Ltd",), ())).issuers == []
    # the cue starts its sentence (R33 rule 4); "prepared by" puts the sentence in the issued-by place
    text = "Issued  by Acme Ltd, prepared by Beta Ltd."
    assert issuer_pairs(named(text, Reply(("Acme Ltd",), ()))) == [("Acme Ltd", "issuer.issued-by")]
    text = "Issued\nby Acme Ltd, prepared by Beta Ltd."
    assert issuer_pairs(named(text, Reply(("Acme Ltd",), ()))) == [("Acme Ltd", "issuer.issued-by")]


@pytest.mark.parametrize("cue", ["For, and on behalf of", "For and, on behalf of"])
def test_a_party_signature_takes_for_comma_and_on_behalf_of(cue):  # R18(g)
    text = f"{CONTRACT}{cue} Beta Corp\n\nBy: ____"
    assert party_pairs(named(text, Reply((), ("Beta Corp",)))) == [("Beta Corp", "party.signature")], cue


@pytest.mark.parametrize(
    "cue", ["For and on behalf of", "For, and on behalf of", "For & on behalf of", "For\nand on behalf of"]
)
def test_the_for_and_prefix_backs_an_issuer_signature(cue):  # R18(g)
    saturated = "\n\n".join(f"Report {i} was issued by Zed {i} Inc." for i in range(3))
    body = " ".join(["word"] * 40) + " end."
    text = f"{saturated}\n\n{body}\n\nSincerely\n\n{cue} Alder Brook Foundation"
    assert issuer_pairs(named(text, Reply(("Alder Brook Foundation",), ()))) == [
        ("Alder Brook Foundation", "issuer.signature")
    ], cue


def test_a_role_word_with_a_trailing_full_stop_is_dropped_in_every_word():  # R18(g)
    for name in ("Party A.", "Party B.", "First Party."):
        text = f"This Agreement is made between {name} and Beta Corp."
        assert nothing(named(text, Reply((name,), (name,)))), name


def test_a_name_may_start_with_a_digit():  # R18(a)
    text = "This Agreement is made between 7 Eleven Inc and Beta Corp." + EXECUTED
    assert party_pairs(named(text, Reply((), ("7 Eleven Inc",)))) == [("7 Eleven Inc", "party.between")]


def test_a_name_after_by_outside_the_signature_place_does_not_make_a_signatory_party():  # R18(e), R27(c)
    # the "This" form: as a title, "By:" before "between" would be a field label (R29 a i)
    text = f"This Agreement By: Acme Ltd, made between Acme Ltd and Beta Corp.\n\n{FILL}" + EXECUTED
    assert party_pairs(named(text, Reply((), ("Acme Ltd",)))) == [("Acme Ltd", "party.between")]


@pytest.mark.parametrize(
    ("word", "listed"),
    [
        ("seller", True),
        ("sellers", True),
        ("companies", True),
        ("seller's", True),
        ("seller\u2019s", True),
        ("co-owner", True),
        ("seller/buyer", True),
        ("ltd-inc", False),  # a legal suffix is a role part only beside a role word
        ("acme-beta", False),
        ("seller-", False),
        ("-seller", False),
        ("seller-acme", False),
    ],
)
def test_a_joined_word_is_a_role_word_when_every_part_is_a_role_part(word, listed):  # R18(d)
    assert _listed(word) is listed


# --- Task 15, tuning round 1 (R25) ------------------------------------------------------------------------------

# R25(b): the document-type words, as the ruling lists them
DOCUMENT_TYPE_WORDS = """agreement contract memorandum licence license procedure notice circular letter template
    schedule exhibit annex appendix addendum amendment report deed lease announcement ruling bulletin guidance
    regulation regulations order statement form terms conditions minutes invoice""".split()


def test_the_document_type_words_are_the_specified_ones():  # R25(b)
    from ragnaroq.semantic import names as names_module

    assert names_module.DOCUMENT_WORDS == frozenset(DOCUMENT_TYPE_WORDS)


@pytest.mark.parametrize(
    "title",
    [
        "SOFTWARE DEVELOPMENT AGREEMENT",
        "WALABOT-HOME RESELLER AGREEMENT",
        "Consultancy Agreement",
        "Game Licence",
        "Memorandum",
        "Memorandum of Understanding",
        "2025 National Pool Revenue Procedure",
        "Template for a Letter of Complaint",
        "Notices of Acme Holdings",
        "Annual Reports",
        "Terms and Conditions",
    ],
)
def test_a_document_title_or_type_is_no_name(title):  # R25(b)
    # each title is backed before the rule: by its letterhead line, its issuing cue and its between span
    for text in (
        f"{title}\n\nIssued by {title} today.",
        f"{title}\n\nThis Agreement is made between {title} and Beta Corp." + EXECUTED,
    ):
        assert nothing(named(text, Reply((title,), (title,)))), (title, text)


@pytest.mark.parametrize("word", DOCUMENT_TYPE_WORDS)
def test_a_name_whose_first_or_last_word_is_a_document_word_is_dropped(word):  # R25(b)
    text = "Notice\n\nIssued by {} today."
    control = named(text.format("Acme Holdings"), Reply(("Acme Holdings",), ()))
    assert issuer_pairs(control) == [("Acme Holdings", "issuer.issued-by")]
    for name in (
        f"Acme Holdings {word.title()}",  # the last word
        f"{word.upper()} OF ACME HOLDINGS",  # the first word, in any case
        f"Acme Holdings {word.title()}s",  # with a final "s"
        f"Acme Holdings {word.title()}.",  # a trailing full stop is not part of the word
    ):
        assert nothing(named(text.format(name), Reply((name,), ()))), name


@pytest.mark.parametrize(
    "name", ["Acme Contract Logistics Ltd", "Contracting Solutions Ltd", "Orderly Foods Ltd", "Formby Ltd"]
)
def test_a_document_word_inside_a_name_or_a_longer_word_keeps_it(name):  # R25(b)
    text = f"Notice\n\nIssued by {name} today."
    assert issuer_pairs(named(text, Reply((name,), ()))) == [(name, "issuer.issued-by")]


def test_a_document_type_is_no_proposal_even_as_a_role_term():  # R25(b)
    # without the rule, "the Agreement" is a role term and its defined name a proposal
    text = 'This Licence is made between Acme Ltd and Beta Corp under the Master Agreement (the "Agreement").'
    text += EXECUTED
    assert nothing(named(text, Reply((), ("the Agreement",))))
    assert nothing(named(text, Reply((), ("the Agreement", "Master Agreement"))))
    # a role term that is no document word, replaced by a defined name that is one (R15 a), gives no value
    text = 'This Licence is made between Acme Ltd and Beta Corp under the Master Agreement (the "Framework").'
    text += EXECUTED
    names = named(text, Reply((), ("the Framework", "Master Agreement")))
    assert names.parties == [] and names.proposed == []


def test_the_rules_digest_follows_the_document_words_and_trade_markers(monkeypatch):  # R25, R26, R27
    import re

    from ragnaroq.semantic import names as names_module
    from ragnaroq.semantic.stage import rules_digest

    first = rules_digest()
    for module, attribute, value in (
        (names_module, "DOCUMENT_WORDS", names_module.DOCUMENT_WORDS | {"zzz"}),
        (names_module, "TRADE_MARKERS", names_module.TRADE_MARKERS | {"zzz"}),
        (names_module, "_NAME_CUE", re.compile(r"(?:by|name):")),
        (names_module, "LETTERHEAD_WORDS", names_module.LETTERHEAD_WORDS | {"zzz"}),
        (names_module, "_MARKER_LEFT", names_module._MARKER_LEFT + "<"),
        (names_module, "_MARKER_RIGHT", names_module._MARKER_RIGHT + ">"),
    ):
        monkeypatch.setattr(module, attribute, value)
        assert rules_digest() != first, attribute
        monkeypatch.undo()
    assert rules_digest() == first


# --- Task 15, tuning round 2 (R26) ------------------------------------------------------------------------------

BODY = " ".join(["word"] * 40) + " end."  # a long paragraph: the opening stops before it


def headed(line):
    """A document whose opening is `line`, far from its signature place."""
    return f"{line}\n\n{BODY}\n\n{FILL}"


def signed(lines):
    """A contract whose signature place ends with `lines`, one line each."""
    return CONTRACT + FILL + "\n\n" + "\n\n".join(lines)


# R26(c)(i): two signature blocks side by side. The tuning set's two-column signature pages, as their text
# layers read them: real/cuad-distributor-11.pdf (twice) and real/cuad-outsourcing-11.pdf.
DISTRIBUTOR = (
    "PRODUTOS DESCANSOURCE LATIN AMERICA, INC.",
    "By: By: /s/ Marcelo Hirsch",
    "Name: Vanderlei Ferreira Name: Marcelo Hirsch",
    "Title: Director Title: Managing Director",
)
XPLORE = (
    "XPLORE TECHNOLOGIES CORPORATION OF AMERICA",
    "By: /s/ Alex Castaneda By: /s/ Victor Perez",
    "Name: Alex Castaneda Name: Victor Perez",
)
OUTSOURCING = (
    "SLICON SMELTERS PTY LTD ESPACIO INFORMATION TECHNOLOGY, S.A.",
    "Name: Dr B.E.N. Ollivier Name: Carlos Lafitte Pradal",
    "Title: Managing Director Title: Director General",
)


@pytest.mark.parametrize("lines", [DISTRIBUTOR, XPLORE, OUTSOURCING])
def test_the_line_above_two_signature_blocks_side_by_side_backs_no_party(lines):  # R26(c)(i), R27(a)
    # the first and third are glued lines ("...DESCANSOURCE...", "...PTY LTD ESPACIO..."), wrong values; the
    # second a right one, the rule's cost. With R26(c)(iii) gone, this rule alone closes the third (R27 a).
    names = named(signed(lines), Reply((), (lines[0],)))
    assert names.parties == [] and proposed(names) == [lines[0]]
    assert names.proposed[0].reason.startswith("no rule backs party")


@pytest.mark.parametrize(
    "cue",
    [
        "By: ____ By: ____",
        "Name: Jane Roe Name: John Doe",
        "BY:  /s/ Jane Roe   by: /s/ John Doe",  # any case, whitespace collapsed
        "By: /s/ Jane Roe Name: Jane Roe",  # two cues of either kind
        "Name: Jane Roe By: ____ By: ____",
    ],
)
def test_a_cue_line_holding_two_by_or_name_cues_is_two_blocks_side_by_side(cue):  # R26(c)(i)
    # party.signature backs nothing from the line above: neither the whole line nor "For and on behalf of"
    for above in ("Acme Holdings", "For and on behalf of Acme Holdings"):
        names = named(signed([above, cue]), Reply((), ("Acme Holdings",)))
        assert names.parties == [] and proposed(names) == ["Acme Holdings"], (above, cue)


@pytest.mark.parametrize(
    "cue", ["By: ____", "Name: Jane Roe", "By: /s/ Jane Roe, Surname: Roe", "By: ____ Nearby: the Office"]
)
def test_a_cue_line_with_one_by_or_name_cue_backs_the_line_above(cue):  # R26(c)(i)
    # "Surname:" and "Nearby:" are no cues: a cue starts a word
    for above in ("Acme Holdings", "For and on behalf of Acme Holdings"):
        names = named(signed([above, cue]), Reply((), ("Acme Holdings",)))
        assert party_pairs(names) == [("Acme Holdings", "party.signature")], (above, cue)


def test_side_by_side_blocks_only_stop_party_signature():  # R26(c)(i)
    text = signed(["Delta Inc", "By: ____ By: ____"])
    assert party_pairs(named(text, Reply((), ("Delta Inc",)))) == [("Delta Inc", "party.between")]


# R26(c)(ii): trade-name and former-name markers. real/cuad-development-11.pdf's between clause, as its text layer
# reads it: "OBA" stands for "d/b/a", and the label lists the trade name without it.
DEVELOPMENT = [
    "THIS SOFTWARE DEVELOPMENT AGREEMENT (Agreement ) is made December 3rd, 2018 (the Effective Date) by and "
    "between DOT COM LLC,",
    "OBA Seattle Software Developers, a Delaware limited liability company (Developer ), and (Client) Pelican "
    "Delivers Inc. for the performance of",
    "software design services and software development as detailed herein (Developer and Client are "
    "individually referred to herein as a Party, and",
    "collectively as the Parties).",
]
TRADE_NAME_MARKERS = "dba d/b/a d.b.a. oba fka f/k/a aka a/k/a t/a".split()


def test_the_trade_name_markers_are_the_specified_ones():  # R26(c)(ii); R28(c) adds more (see round 4)
    from ragnaroq.semantic import names as names_module

    assert frozenset(TRADE_NAME_MARKERS) < names_module.TRADE_MARKERS


def test_a_reply_name_that_starts_with_oba_is_dropped():  # R26(c)(ii)
    reply = Reply((), ("DOT COM LLC", "OBA Seattle Software Developers"))
    names = named(lines_document([*DEVELOPMENT, EXECUTED.strip()]), reply)
    assert party_pairs(names) == [("DOT COM LLC", "party.between")] and names.proposed == []


@pytest.mark.parametrize(
    "marker", [m.upper() for m in TRADE_NAME_MARKERS] + ["Dba", "D.B.A", "Oba", "Fka", "Aka", "T/a"]
)
def test_each_trade_name_marker_drops_a_name_it_starts(marker):  # R26(c)(ii)
    name = f"{marker} Beta Shops"
    for text, reply in (
        (f"This Agreement is made between Acme Ltd, {name}, and Gamma plc." + EXECUTED, Reply((), (name,))),
        (f"Notice\n\nIssued by {name} today.", Reply((name,), ())),
    ):
        assert nothing(named(text, reply)), (marker, text)


def test_a_lower_case_marker_is_cleaned_off_like_any_leading_lower_case_word():  # R26(c)(ii), R17(a)
    # the cleaned name is "Beta Shops", which the marker's left edge does not let a rule back
    text = "This Agreement is made between Acme Ltd, dba Beta Shops, and Gamma plc." + EXECUTED
    names = named(text, Reply((), ("dba Beta Shops",)))
    assert names.parties == [] and proposed(names) == ["Beta Shops"]


@pytest.mark.parametrize("name", ["Dbase Systems Ltd", "Akamai Holdings", "Obama Foundation"])
def test_a_marker_inside_a_longer_word_keeps_the_name(name):  # R26(c)(ii); a later marker drops it (R27 b)
    text = f"Notice\n\nIssued by {name} today."
    assert issuer_pairs(named(text, Reply((name,), ()))) == [(name, "issuer.issued-by")]


# R26(c)(iv): an issuing cue backs an issuer only outside a contract. real/cuad-outsourcing-11.pdf: its
# between sentence and the sentence "issued by" names a party in.
OUTSOURCING_BETWEEN = (
    "This Outsourcing Agreement (hereinafter “Agreement”) is effective as from the 1st day of January, "
    "2009, by and between:"
)
OUTSOURCING_ISSUED = "The invoices will be issued by EIT at the start of each term."


def test_issued_by_in_a_real_contract_backs_no_issuer():  # R26(c)(iv)
    text = f"{OUTSOURCING_BETWEEN}\n\n{FILL}\n\n{OUTSOURCING_ISSUED}"
    names = named(text, Reply(("EIT",), ()))
    assert names.issuers == [] and proposed(names) == ["EIT"]
    assert names.proposed[0].reason == 'no rule backs issuer: the name follows "will be issued by"'


@pytest.mark.parametrize("cue", ["Issued by", "published by", "PREPARED BY", "By order of", "On behalf of"])
def test_no_issuing_cue_backs_an_issuer_in_a_contract(cue):  # R26(c)(iv)
    sentence = f"{cue} Gamma Bank plc today."
    assert issuer_pairs(named(f"Notice\n\n{sentence}", Reply(("Gamma Bank plc",), ()))) == [
        ("Gamma Bank plc", "issuer.issued-by")
    ]
    for contract in (
        f"This Agreement is made between Acme Ltd and Beta Corp.\n\n{sentence}",  # a between place
        f'Supply terms\n\nAcme Ltd (the "Seller") sells.\n\n{sentence}',  # a role definition
    ):
        names = named(contract, Reply(("Gamma Bank plc",), ()))
        assert names.issuers == [] and proposed(names) == ["Gamma Bank plc"], contract


# R26(c)(v): a letterhead line that ends mid-sentence. real/irs-a-24-05.pdf's opening lines, one paragraph each
# as its text layer reads them.
ANNOUNCEMENT = (
    "Part II - Treaties and Tax Legislation",
    "Subpart A – Tax Conventions and Other Related Items",
    "Announcement 2024-5",
    "The Government of the United States provided a diplomatic notification, dated",
    "July 8, 2022, to the Government of the Republic of Hungary of its termination of the",
)


def test_the_first_line_of_a_real_sentence_is_no_letterhead():  # R26(c)(v)
    name = "The Government of the United States"
    names = named("\n\n".join(ANNOUNCEMENT), Reply((name,), ()))
    assert names.issuers == [] and proposed(names) == [name]


@pytest.mark.parametrize(
    "line",
    [
        "Acme Ltd will pay the sum of",  # a lower-case last word
        "ACME LTD has written to its customers and",
        "Acme Ltd sends this notice to all über",
    ],
)
def test_a_letterhead_line_that_ends_mid_sentence_backs_no_issuer(line):  # R26(c)(v), R27(d)
    # R27(d) supersedes R26(c)(v): a line that ends in "," is a letterhead again (see R27's tests below)
    name = line.split(",")[0].split(" will")[0].split(" has")[0].split(" sends")[0]
    names = named(headed(line), Reply((name,), ()))
    assert names.issuers == [] and proposed(names) == [name], line


@pytest.mark.parametrize(
    "line, name",
    [
        ("Acme Holdings limited", "Acme Holdings limited"),  # a lower-case legal suffix ends it
        ("Acme Ltd, 12 High Street, London", "Acme Ltd"),
        ("Acme Ltd, 0123 456 789", "Acme Ltd"),  # the last word is not all letters
        ("Acme Ltd www.acme.com", "Acme Ltd"),
        ("Acme Ltd e-mail", "Acme Ltd"),
    ],
)
def test_a_letterhead_line_that_ends_in_a_name_an_address_or_a_contact_is_kept(line, name):  # R26(c)(v)
    assert issuer_pairs(named(headed(line), Reply((name,), ()))) == [(name, "issuer.letterhead")]


# --- Task 15, tuning round 3 (R27) ------------------------------------------------------------------------------

# R27(a): R26(c)(iii) is removed. The names are those of round 2's skeptic's test contracts (a Delaware limited
# partnership, a German GmbH & Co. KG, a New York trust company) and a branch of a bank.
LEGAL_FORMS = [
    "Riverside Energy Partners Limited Partnership",
    "RIVERSIDE ENERGY PARTNERS LIMITED PARTNERSHIP",
    "Kessler Maschinenbau GmbH & Co. KG",
    "Deutsche Bank Trust Company Americas",
    "Credit Suisse AG, Cayman Islands Branch",
]


@pytest.mark.parametrize("name", LEGAL_FORMS)
def test_a_legal_suffix_followed_by_a_capitalised_word_is_one_name(name):  # R27(a)
    # R26(c)(iii) took each for two names run together and dropped it, as no value and no proposal
    text = f"This Agreement is made between {name}, a limited partnership, and Gamma plc." + EXECUTED
    assert party_pairs(named(text, Reply((), (name,)))) == [(name, "party.between")]
    # a letterhead backs only a name that ends in a legal suffix or an organisation word (R33 rule 2): "KG",
    # "Americas" and "Branch" do not
    letterhead = [(name, "issuer.letterhead")] if name.casefold().endswith("partnership") else []
    assert issuer_pairs(named(headed(name), Reply((name,), ()))) == letterhead
    assert party_pairs(named(signed([name, "By: ____"]), Reply((), (name,)))) == [(name, "party.signature")]


# R27(b): a trade-name or former-name marker anywhere in a cleaned reply name. Round 2's skeptic's reseller
# agreement: its between sentence and its signature line.
RESELLER = [
    "RESELLER AGREEMENT",
    'This Reseller Agreement (the "Agreement") is made and entered into as of January 15, 2020, by and between '
    'Summit Outdoor Holdings, Inc. d/b/a TrailPeak Gear ("Reseller") and Glacier Optics Corp. ("Manufacturer").',
    FILL,
    "SUMMIT OUTDOOR HOLDINGS, INC. d/b/a TRAILPEAK GEAR",
    "By: /s/ Rachel Kim",
    "GLACIER OPTICS CORP.",
    "By: /s/ Owen Hart",
]


def test_a_reply_name_holding_a_trade_name_marker_is_dropped():  # R27(b)
    glued = "Summit Outdoor Holdings, Inc. d/b/a TrailPeak Gear"
    names = named("\n\n".join(RESELLER), Reply((), (glued, "Glacier Optics Corp.")))
    assert party_pairs(names) == [("Glacier Optics Corp.", "party.between")] and names.proposed == []
    signature = "SUMMIT OUTDOOR HOLDINGS, INC. d/b/a TRAILPEAK GEAR"
    names = named("\n\n".join(RESELLER), Reply((), (signature, "GLACIER OPTICS CORP.")))
    assert party_pairs(names) == [("GLACIER OPTICS CORP.", "party.signature")] and names.proposed == []
    # the name before the marker is a whole name: the marker is a clean stop
    names = named("\n\n".join(RESELLER), Reply((), ("Summit Outdoor Holdings, Inc.",)))
    assert party_pairs(names) == [("Summit Outdoor Holdings, Inc.", "party.between")]


@pytest.mark.parametrize(
    "marker",
    TRADE_NAME_MARKERS + [m.upper() for m in TRADE_NAME_MARKERS] + ["D.B.A", "Aka", "T/a", "(dba", "(F/K/A"],
)
def test_a_trade_name_marker_anywhere_in_a_name_drops_it(marker):  # R27(b)
    close = ")" if marker.startswith("(") else ""
    for name in (f"Acme Holdings {marker} Beta Shops{close} Ltd", f"Acme Holdings {marker}{close}"):
        if close and name.endswith(")"):
            continue  # a name ending in ")" is no name shape (R17 a)
        for text, reply in (
            (f"This Agreement is made between {name}, and Gamma plc." + EXECUTED, Reply((), (name,))),
            (f"Notice\n\nIssued by {name} today.", Reply((name,), ())),
            (headed(name), Reply((name,), ())),
        ):
            assert nothing(named(text, reply)), (name, text)


@pytest.mark.parametrize(
    "name", ["Acme Dbase Holdings", "Oban Akamai Ltd", "Beta Shops Fkasoft", "Data/Tax Ltd"]
)
def test_a_marker_inside_a_longer_word_of_a_name_keeps_it(name):  # R27(b)
    text = f"Notice\n\nIssued by {name} today."
    assert issuer_pairs(named(text, Reply((name,), ()))) == [(name, "issuer.issued-by")]


# R27(c): a formation sentence. Round 2's skeptic's letter, whose between sentence names the parties of a
# policy the letter is not, and its notice, whose between sentence gives dates.
BROKER_LETTER = [
    "Granite Peak Insurance Brokers Ltd",
    "Suite 4, 9 Castle Street, Edinburgh EH2 3AH",
    "Dear Mr Doyle,",
    "Your policy with Northern Shield Insurance plc renews on 1 May 2026. The premium agreed between Northern "
    "Shield Insurance plc and Doyle Joinery for the coming year is £1,240.",
    "Please sign and return the enclosed form by 24 April 2026.",
    "Yours sincerely,",
    "For and on behalf of Granite Peak Insurance Brokers Ltd",
    "Fiona Grant",
]
CAR_PARK = [
    "PUBLIC NOTICE",
    "Issued by Ashworth District Council under section 35 of the Road Traffic Regulation Act 1984.",
    "The car park will be closed between 6 January and 28 February 2027 for resurfacing.",
    "Dated 2 December 2026",
]
# R28(a) supersedes R27(c)'s definition: the formation cues made, entered into, executed, dated and "by and
# between" are gone, a memorandum alone is no contract word, and a title is a formation sentence's start too.
FORMATION = [
    "This Agreement is made between Acme Ltd and Beta Corp.",  # "This" first and a contract word
    "THIS DEED OF LEASE IS MADE BETWEEN Acme Ltd and Beta Corp.",
    "This Agreement is between Acme Ltd and Beta Corp.",
    "this agreement is between Acme Ltd and Beta Corp.",
    "“This Licence” is between Acme Ltd and Beta Corp.",  # after a quote
    "1. This Contract is between Acme Ltd and Beta Corp.",  # a numbered list item
    '(a) "This Lease" is between Acme Ltd and Beta Corp.',  # after an enumerator and a quote
    "This deal, with its Schedules, is between Acme Ltd and Beta Corp.",  # a plural document word
    "Supply Agreement dated 1 May 2020 between Acme Ltd and Beta Corp.",  # a title (R28 a ii)
    "Agreement between Acme Ltd and Beta Corp.",  # a title of one document word
]
NOT_FORMATION = [
    "The premium agreed between Acme Ltd and Beta Corp is due.",
    "Fees are shared between Acme Ltd and Beta Corp.",
    "This is between Acme Ltd and Beta Corp.",  # "This" with no document word before "between"
    "This fee is set between Acme Ltd and Beta Corp under the Agreement.",  # the document word after "between"
    "Thistle agreement is between Acme Ltd and Beta Corp.",  # "This" is a whole word; a lower-case title word
    "Fees between Acme Ltd and Beta Corp were made public.",
    "Fees remade and redated between Acme Ltd and Beta Corp.",
    "The parties entered into it on 1 May 2020 between Acme Ltd and Beta Corp.",  # R27's cues are gone
    "The parties executed it on 1 May 2020 between Acme Ltd and Beta Corp.",
    "Supply terms dated 1 May 2020 between Acme Ltd and Beta Corp.",
    "Supply terms by and between Acme Ltd and Beta Corp.",
    '(a) "This Memorandum" is between Acme Ltd and Beta Corp.',  # a memorandum alone is no contract word
    "The office is open between nine and three, by and large.",
]


@pytest.mark.parametrize("sentence", FORMATION)
def test_a_formation_sentence_backs_its_parties(sentence):  # R27(c), R28(a)
    names = named(f"{sentence}\n\n{FILL}" + EXECUTED, Reply((), ("Acme Ltd", "Beta Corp")))
    assert party_pairs(names) == [("Acme Ltd", "party.between"), ("Beta Corp", "party.between")]


@pytest.mark.parametrize("sentence", NOT_FORMATION[:-1])
def test_a_between_sentence_that_forms_no_contract_backs_no_party(sentence):  # R27(c), R28(a)
    document = doc(f"{sentence}\n\n{FILL}" + EXECUTED)
    found = places(document)
    assert [p.kind for p in found if p.kind == "between"] == ["between"]  # the between place is unchanged
    names = name_document(document, found, Reply((), ("Acme Ltd", "Beta Corp")), model="m 1")
    assert names.parties == [] and proposed(names) == ["Acme Ltd", "Beta Corp"]


def test_a_letter_naming_the_parties_of_another_agreement_has_no_parties():  # R27(c)
    document = doc("\n\n".join(BROKER_LETTER))
    found = places(document)
    assert "[between]\nThe premium agreed between" in model_input(found)  # the model still reads it
    names = name_document(
        document,
        found,
        Reply(("Granite Peak Insurance Brokers Ltd",), ("Northern Shield Insurance plc", "Doyle Joinery")),
        model="m 1",
    )
    assert names.parties == [] and proposed(names) == ["Northern Shield Insurance plc", "Doyle Joinery"]
    assert issuer_pairs(names) == [("Granite Peak Insurance Brokers Ltd", "issuer.letterhead")]


@pytest.mark.parametrize("sentence", NOT_FORMATION)
def test_a_document_with_a_between_place_and_no_formation_sentence(sentence):  # R27(c), R28(b)
    body = " ".join(["word"] * 40) + " end."
    # it makes no parties: party.signature backs nothing
    text = f"{sentence}\n\n{body}\n\nFor and on behalf of Gamma Bank plc\n\nDelta Inc\n\nBy: ____"
    assert named(text, Reply((), ("Gamma Bank plc", "Delta Inc"))).parties == []
    # its between place closes the issuer gate: no issuing cue and no signature line backs an issuer
    names = named(f"Notice\n\nIssued by Gamma Bank plc today. {sentence}", Reply(("Gamma Bank plc",), ()))
    assert names.issuers == [] and proposed(names) == ["Gamma Bank plc"]
    names = named(f"{sentence}\n\n{body}\n\nSincerely\n\nGamma Bank plc", Reply(("Gamma Bank plc",), ()))
    assert names.issuers == []
    # its letterhead backs an issuer, unless the reply gives the name as a party too (R18 f)
    names = named(f"Acme Ltd\n\n{body}\n\n{sentence}", Reply(("Acme Ltd",), ()))
    assert issuer_pairs(names) == [("Acme Ltd", "issuer.letterhead")]
    names = named(f"Acme Ltd\n\n{body}\n\n{sentence}", Reply(("Acme Ltd",), ("Acme Ltd",)))
    assert names.issuers == [] and names.proposed[0].reason == "a party of this contract"


@pytest.mark.parametrize("sentence", FORMATION[:1] + ['Acme Ltd (the "Seller") sells. The fee is due.'])
def test_a_formation_sentence_or_a_role_definition_closes_the_issuer_gate(sentence):  # R27(c), R28(b)
    body = " ".join(["word"] * 40) + " end."
    names = named(f"Notice\n\nIssued by Gamma Bank plc today. {sentence}", Reply(("Gamma Bank plc",), ()))
    assert names.issuers == [] and proposed(names) == ["Gamma Bank plc"]
    names = named(f"{sentence}\n\n{body}\n\nSincerely\n\nGamma Bank plc", Reply(("Gamma Bank plc",), ()))
    assert names.issuers == []
    text = f"{sentence}\n\n{body}\n\nFor and on behalf of Gamma Bank plc\n\nDelta Inc\n\nBy: ____"
    pairs = party_pairs(named(text, Reply((), ("Gamma Bank plc", "Delta Inc"))))
    # only a formation sentence makes parties (R28 b)
    backed = [("Gamma Bank plc", "party.signature"), ("Delta Inc", "party.signature")]
    assert pairs == (backed if sentence in FORMATION else [])
    names = named(f"Gamma Bank plc\n\n{body}\n\n{sentence}", Reply(("Gamma Bank plc",), ("Gamma Bank plc",)))
    assert names.issuers == [] and names.proposed[0].reason == "a party of this contract"


def test_a_notice_whose_between_sentence_gives_dates_backs_no_issuer_by_its_cue():  # R27(c), R28(b)
    # R27(c) backed it; R28(b) restores f1cfe21's issuer gate: a between place closes it
    names = named("\n\n".join(CAR_PARK), Reply(("Ashworth District Council",), ()))
    assert names.issuers == [] and proposed(names) == ["Ashworth District Council"]


# R27(d): the rest of a letterhead line holds no lower-case word but links and contact words. Round 2's skeptic's
# irs.gov announcement and notice: the first physical line of a sentence that names two bodies, its last word
# capitalised.
TREASURY_ANNOUNCEMENT = (
    "Part IV - Items of General Interest",
    "Announcement 2026-9",
    "The Department of the Treasury and the Internal Revenue Service announce that Canada",
    "and the United States signed a competent authority arrangement on 12 March 2026. The",
    "arrangement applies to pension distributions made after December 31, 2025.",
)
TREASURY_NOTICE = (
    "Part III - Administrative, Procedural, and Miscellaneous",
    "Notice 2026-40",
    "The Internal Revenue Service and the Department of the Treasury intend to issue Notice",
    "2026-41 on the clean fuel production credit under section 45Z of the Internal Revenue",
    "Code. This notice describes the rules that the regulations will contain.",
)


@pytest.mark.parametrize(
    "lines, name",
    [
        (TREASURY_ANNOUNCEMENT, "The Department of the Treasury and the Internal Revenue Service"),
        (TREASURY_NOTICE, "The Internal Revenue Service and the Department of the Treasury"),
    ],
)
def test_the_first_line_of_a_sentence_ending_in_a_capitalised_word_is_no_letterhead(lines, name):  # R27(d)
    names = named("\n\n".join(lines), Reply((name,), ()))
    assert names.issuers == [] and proposed(names) == [name]


@pytest.mark.parametrize(
    "line",
    [
        "Acme Ltd, registered in England",
        "Acme Ltd is the issuer of this Notice",
        "ACME LTD announces its Annual Results",
        "Acme Ltd (formerly Beta Ltd)",  # a word inside brackets is a word
        "Acme Ltd, a company limited by guarantee",
        "Acme Ltd tel 0113 496 0000 or Fax",  # "or" is not one of the links
    ],
)
def test_a_lower_case_word_anywhere_in_the_rest_of_the_line_refuses_a_letterhead(line):  # R27(d)
    name = " ".join(line.split()[:2]).rstrip(",")
    names = named(headed(line), Reply((name,), ()))
    assert names.issuers == [] and proposed(names) == [name], line


@pytest.mark.parametrize(
    "line",
    [
        "Acme Ltd,",  # R26(c)(v) refused a line that ends in ","
        "Acme Ltd, 12 High Street,",
        "Acme Ltd, Unit 4 of the Old Mill, in Leeds",  # the links of, the, for, and, at, in, on and "&"
        "Acme Ltd at 12 High Street and on Market Square",
        "Acme Ltd, for the Acme Group & Partners",
        "Acme Ltd tel 0113 496 0000 fax 0113 496 0001",  # the contact words
        "Acme Ltd email info@acme.example phone 0113 496 0000 mobile 07700 900000",
        "Acme Ltd web www.acme.example",
        "Acme Ltd, www: acme.example",
        "Acme Ltd e-mail: info@acme.example",  # a word that is not all letters
    ],
)
def test_links_contact_words_and_words_not_all_letters_keep_a_letterhead(line):  # R27(d)
    assert issuer_pairs(named(headed(line), Reply(("Acme Ltd",), ()))) == [("Acme Ltd", "issuer.letterhead")]


def test_a_letterhead_line_that_ends_in_a_comma_is_a_letterhead():  # R27(d), superseding R26(c)(v)
    # round 2's skeptic's letter: its letterhead lines end in ",", and it is too short for its signature place
    # to reach them
    body = [f"Item {i}: the sections in batch {i} are cut to the lengths in your drawing." for i in range(20)]
    lines = ["Fenwick and Marsh Ltd,", "Unit 7, Riverside Park,", "Leeds LS1 4AB", "Dear Mr Hale,", *body]
    names = named(
        "\n\n".join([*lines, "Yours sincerely,", "Joanne Marsh"]), Reply(("Fenwick and Marsh Ltd",), ())
    )
    assert issuer_pairs(names) == [("Fenwick and Marsh Ltd", "issuer.letterhead")]


def test_the_letterhead_words_are_the_specified_ones():  # R27(d), R28(d); R27(c)'s cues are gone (R28 a)
    from ragnaroq.semantic import names as names_module

    assert not hasattr(names_module, "FORMATION_CUES")
    assert names_module.LETTERHEAD_WORDS == frozenset(
        "of the for and at in on tel fax email phone mobile web www".split()
    )
    assert names_module.LETTERHEAD_LINKS == frozenset("of the for and at in on".split())


def test_a_sentence_that_is_no_between_sentence_is_no_formation_sentence():  # R27(c), R28(a)
    # "This", a contract word and "between", but no "and" after it, no "by and between" and no made form
    # the issuer is backed by the sentence that starts with the cue, as the issuer gate is open (R33 rule 4)
    text = "Notice\n\nThis Agreement is issued by Gamma Bank plc, effective between 1 May. Issued by Gamma Bank plc."
    names = named(text, Reply(("Gamma Bank plc",), ()))
    assert issuer_pairs(names) == [("Gamma Bank plc", "issuer.issued-by")]


def test_a_formation_sentence_the_between_place_has_no_room_for_still_makes_a_contract():  # R27(c)
    # the between place holds three sentences; the fourth, a formation sentence, is read as an issued-by one
    dates = "\n\n".join(f"Office {i} is open between nine and three." for i in range(3))
    text = (
        f"{dates}\n\nThis Agreement is made between Acme Ltd and Beta Corp, and is issued by Gamma Bank plc."
        + EXECUTED
    )
    document = doc(text)
    found = places(document)
    assert [len(p.passages) for p in found if p.kind == "between"] == [3]
    names = name_document(document, found, Reply(("Gamma Bank plc",), ("Acme Ltd", "Beta Corp")), model="m")
    assert names.issuers == [] and proposed(names) == ["Gamma Bank plc"]
    assert party_pairs(names) == [("Acme Ltd", "party.between"), ("Beta Corp", "party.between")]


# --- Task 15, tuning round 4 (R28) ------------------------------------------------------------------------------

CONTRACT_WORDS = """agreement contract licence license lease deed amendment addendum schedule exhibit annex appendix
    terms conditions statement""".split()


def is_formation(sentence):
    """The sentence, alone in an executed document, makes its two parties parties (party.between backs them)."""
    names = named(f"{sentence}\n\n{FILL}{EXECUTED}", Reply((), ("Acme Ltd", "Beta Corp")))
    pairs = party_pairs(names)
    assert pairs in ([], [("Acme Ltd", "party.between"), ("Beta Corp", "party.between")]), (sentence, pairs)
    return pairs != []


def test_the_contract_words_are_the_specified_ones():  # R28(a)
    from ragnaroq.semantic import names as names_module

    assert names_module.CONTRACT_WORDS == frozenset(CONTRACT_WORDS)
    assert names_module.CONTRACT_WORDS < names_module.DOCUMENT_WORDS


# R28(a)(i): "This" first, and the first document word after it a contract word before the last "between"
@pytest.mark.parametrize("word", CONTRACT_WORDS)
def test_this_and_a_contract_word_make_a_formation_sentence(word):  # R28(a)(i)
    assert is_formation(f"This {word.title()} is made between Acme Ltd and Beta Corp.")
    assert is_formation(f"THIS SUPPLY {word.upper()} IS ENTERED INTO BETWEEN Acme Ltd and Beta Corp.")
    assert is_formation(f"this {word} is between Acme Ltd and Beta Corp.")


@pytest.mark.parametrize("word", sorted(set(DOCUMENT_TYPE_WORDS) - set(CONTRACT_WORDS)))
def test_a_first_document_word_that_is_no_contract_word_makes_no_formation_sentence(word):  # R28(a)
    # the first document word decides: a contract word after it does not count
    assert not is_formation(f"This {word} concerns the Supply Agreement between Acme Ltd and Beta Corp.")
    assert not is_formation(f"{word.title()} of the Supply Agreement between Acme Ltd and Beta Corp.")


@pytest.mark.parametrize(
    "sentence",
    [
        "This Memorandum of Understanding is made between Acme Ltd and Beta Corp.",
        "This Memorandum of Agreement is made between Acme Ltd and Beta Corp.",
        "MEMORANDUM OF UNDERSTANDING between Acme Ltd and Beta Corp.",
        "This Letter Agreement is made between Acme Ltd and Beta Corp.",
        "LETTER AGREEMENT between Acme Ltd and Beta Corp.",
    ],
)
def test_a_memorandum_of_understanding_or_agreement_and_a_letter_agreement_are_contract_words(sentence):
    assert is_formation(sentence)  # R28(a)


@pytest.mark.parametrize(
    "sentence",
    [
        # round 3's skeptic's memo
        "This memorandum summarises the Supply Agreement dated 1 May 2020 between Acme Ltd and Beta Corp, which "
        "our subsidiary took over in June.",
        "This Memorandum of Law sets out the dispute between Acme Ltd and Beta Corp.",
        "This memorandum sets out the terms of agreement between Acme Ltd and Beta Corp.",  # not directly after
        "This letter confirms the agreement between Acme Ltd and Beta Corp.",
        "This Letter of Intent records the talks between Acme Ltd and Beta Corp.",
        "This letter records our agreement between Acme Ltd and Beta Corp.",  # not directly after
    ],
)
def test_a_memorandum_or_a_letter_otherwise_is_no_contract_word(sentence):  # R28(a)
    assert not is_formation(sentence)


def test_this_must_be_the_first_word():  # R28(a)(i), R28(f): the start anchor of "This"
    assert not is_formation("Fees under this Agreement are shared between Acme Ltd and Beta Corp.")
    assert not is_formation("Fees payable under this agreement are shared between Acme Ltd and Beta Corp.")
    assert not is_formation("Thistle agreement is between Acme Ltd and Beta Corp.")  # "This" is a whole word


def test_the_first_document_word_must_stand_before_the_last_between():  # R28(a)
    # after the first "between" but before the last
    assert is_formation(
        "This, as agreed between the parties, is the Supply Agreement between Acme Ltd and Beta Corp."
    )
    # after the last
    assert not is_formation("This fee is set between Acme Ltd and Beta Corp under the Agreement.")


@pytest.mark.parametrize(
    "sentence",
    [
        "Supply Agreement dated 1 May 2020 between Acme Ltd and Beta Corp.",
        "AGREEMENT made as of 1 May 2020 between Acme Ltd and Beta Corp.",
        "Right to Use Agreement between Acme Ltd and Beta Corp.",  # the links to, and, for, the; no "of" (R33 rule 6)
        "Purchase and Sale Agreement between Acme Ltd and Beta Corp.",
        "Option for Purchase Agreement between Acme Ltd and Beta Corp.",
        "Sale & Purchase Agreement between Acme Ltd and Beta Corp.",  # "&" has no letter: it is skipped
        "2026 Supply Agreement between Acme Ltd and Beta Corp.",  # a digit
        "Agreement between Acme Ltd and Beta Corp.",  # the document word first
        "These Terms and Conditions are made between Acme Ltd and Beta Corp.",
    ],
)
def test_a_title_and_a_contract_word_make_a_formation_sentence(sentence):  # R28(a)(ii)
    assert is_formation(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "The Supply Agreement between Acme Ltd and Beta Corp is amended.",  # an article first
        "A Supply Agreement between Acme Ltd and Beta Corp is attached.",
        "An Agreement between Acme Ltd and Beta Corp is attached.",
        "THE SUPPLY AGREEMENT BETWEEN Acme Ltd and Beta Corp IS AMENDED.",  # in any case
        "Fees agreed under the Agreement between Acme Ltd and Beta Corp are due.",  # a lower-case word
        "Any agreement between Acme Ltd and Beta Corp must be in writing.",  # the document word in lower case
        "Supply terms between Acme Ltd and Beta Corp.",
        "Reference is hereby made to that certain Supply Agreement between Acme Ltd and Beta Corp.",
        "The parties entered into it on 1 May 2020 between Acme Ltd and Beta Corp.",  # R27's cues are no more
        "The parties executed it on 1 May 2020 between Acme Ltd and Beta Corp.",
        "Goods made between Acme Ltd and Beta Corp are covered.",
        "Fees were set by and between Acme Ltd and Beta Corp.",
        "Supply terms dated 1 May 2020 between Acme Ltd and Beta Corp.",
    ],
)
def test_a_sentence_with_no_title_and_no_this_makes_no_formation_sentence(sentence):  # R28(a)(ii)
    assert not is_formation(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "1. This Contract is between Acme Ltd and Beta Corp.",
        "1. this agreement is between Acme Ltd and Beta Corp.",  # the enumerator is skipped, not a title word
        "(a) This Lease is between Acme Ltd and Beta Corp.",
        '(a) "This Lease" is between Acme Ltd and Beta Corp.',  # an enumerator and an opening quote
        "“This Licence” is between Acme Ltd and Beta Corp.",
        "(iv) Supply Agreement between Acme Ltd and Beta Corp.",
        "This deal, with its Schedules, is between Acme Ltd and Beta Corp.",  # a final "s"
    ],
)
def test_an_enumerator_opening_quotes_and_a_plural_are_allowed(sentence):  # R28(a)
    assert is_formation(sentence)


# R28(a): round 3's skeptic's documents, each a between sentence that describes an agreement between others. The
# replies are qwen3-1.7b's, recorded with the stage's model input; at 91afee0 party.between backed each.
SKEPTIC_NOT_FORMATION = [
    (
        [
            "DEPARTMENT OF JUSTICE",
            "Notice of Lodging of Proposed Settlement Agreement Under the Comprehensive Environmental Response, "
            "Compensation, and Liability Act",
            "Notice is hereby given that on October 28, 2026, the Department of Justice lodged a proposed "
            "Settlement Agreement, dated October 27, 2026, between the United States and Riverbend Chemical "
            "Corporation with the United States Bankruptcy Court for the District of Delaware.",
            "The Settlement Agreement resolves the claims of the United States against Riverbend Chemical "
            "Corporation for response costs at the Mill Creek Superfund Site.",
            "Susan M. Akers,",
        ],
        ("United States", "Riverbend Chemical Corporation"),
    ),
    (
        [
            "DEPARTMENT OF ENERGY",
            "Federal Energy Regulatory Commission",
            "Ridgeline Pipeline, LLC; Notice of Filing",
            "Take notice that on October 30, 2026, Ridgeline Pipeline, LLC submitted an executed Firm "
            "Transportation Service Agreement between Ridgeline Pipeline, LLC and Calloway Energy Marketing, Inc. "
            "for filing as a non-conforming agreement.",
            "Debbie-Anne A. Reese,",
        ],
        ("Ridgeline Pipeline, LLC", "Calloway Energy Marketing, Inc."),
    ),
    (
        [
            "DEPARTMENT OF JUSTICE",
            "Notice of Lodging of Proposed Consent Decree Under the Clean Air Act",
            "The proposed Consent Decree, entered into between the United States and Delta Metals Corp., requires "
            "the company to install pollution controls at its Toledo smelter.",
            "Jeffrey Sands,",
        ],
        ("United States", "Delta Metals Corp."),
    ),
    (
        [
            "Part III - Administrative, Procedural, and Miscellaneous",
            "Rev. Proc. 2026-31",
            "SECTION 1. PURPOSE",
            "This revenue procedure provides the form of closing agreement entered into between the Internal "
            "Revenue Service and a sponsor of a pre-approved plan.",
            "SECTION 2. EFFECTIVE DATE",
        ],
        ("Internal Revenue Service",),
    ),
    (
        [
            "MEMORANDUM",
            "To: Board of Directors",
            "From: Group Legal, Halden Group plc",
            "This memorandum summarises the Supply Agreement dated 1 May 2020 between Acme Components Ltd and "
            "Beta Logistics GmbH, which our subsidiary took over in June.",
            "We recommend that the Board approves the renewal at its November meeting.",
        ],
        ("Acme Components Ltd", "Beta Logistics GmbH"),
    ),
    (
        [
            "MEMORANDUM",
            "TO: Executive Committee",
            "FROM: Treasury Department, Lakeside Holdings Inc.",
            "We have reviewed the credit agreement made between Lakeside Holdings Inc. and First Harbor Bank, N.A. "
            "on June 1, 2023.",
            "We recommend extending the facility by two years.",
        ],
        ("First Harbor Bank, N.A.",),
    ),
    (
        [
            "Harrow & Finch Solicitors LLP",
            "Dear Ms Patel,",
            "We act for Mill Lane Estates Limited, the landlord under the lease made between Mill Lane Estates "
            "Limited and Patel Foods Ltd dated 1 May 2019.",
            "Yours sincerely,",
        ],
        ("Mill Lane Estates Limited", "Patel Foods Ltd"),
    ),
]


@pytest.mark.parametrize("lines, parties", SKEPTIC_NOT_FORMATION)
def test_a_notice_memo_or_letter_about_an_agreement_between_others_makes_no_parties(lines, parties):  # R28(a)
    names = named("\n\n".join(lines), Reply((), parties))
    assert names.parties == [] and proposed(names) == list(parties)


# R28(b): two contract tests. The party test: a formation sentence in a between or issued-by place.
FR_DEFINED = [
    "SECURITIES AND EXCHANGE COMMISSION",
    "[Release No. IC-35512; File No. 812-15601]",
    'Acme Advisers LLC (the "Adviser") and Beta Fund Trust (the "Trust") filed an application for an order '
    "under section 6(c) of the Act.",
    "For the Commission, by the Division of Investment Management, under delegated authority.",
    "For and on behalf of Acme Advisers LLC",
    "By: ____",
]


def test_a_role_definition_alone_makes_no_parties():  # R28(b)
    # a Federal Register notice defines short names: party.definition and party.signature back nothing
    names = named("\n\n".join(FR_DEFINED), Reply((), ("Acme Advisers LLC", "Beta Fund Trust")))
    assert names.parties == [] and proposed(names) == ["Acme Advisers LLC", "Beta Fund Trust"]
    # with a formation sentence, both back again
    text = "\n\n".join(["This Agreement is made between Gamma plc and Delta Inc.", *FR_DEFINED])
    names = named(text, Reply((), ("Acme Advisers LLC", "Beta Fund Trust")))
    assert party_pairs(names) == [
        ("Acme Advisers LLC", "party.definition"),
        ("Beta Fund Trust", "party.definition"),
    ]


def test_party_signature_backs_only_in_a_document_with_a_formation_sentence():  # R28(b)
    tail = "\n\nFor and on behalf of Gamma Bank plc\n\nDelta Inc\n\nBy: ____"
    body = " ".join(["word"] * 40) + " end."
    for head in (
        'Acme Ltd (the "Seller") sells. The fee is due.',  # a role definition
        "The office is open between nine and three.",  # a between place
    ):
        names = named(f"{head}\n\n{body}{tail}", Reply((), ("Gamma Bank plc", "Delta Inc")))
        assert names.parties == [], head
    names = named(f"{FORMATION[0]}\n\n{body}{tail}", Reply((), ("Gamma Bank plc", "Delta Inc")))
    assert party_pairs(names) == [("Gamma Bank plc", "party.signature"), ("Delta Inc", "party.signature")]


def test_a_formation_sentence_read_only_as_a_definition_makes_no_parties():  # R28(b)
    # the between place holds three sentences; the fourth, a formation sentence, is read only as a definition
    dates = "\n\n".join(f"Office {i} is open between nine and three." for i in range(3))
    text = (
        f'{dates}\n\nThis Agreement is made between Acme Ltd ("Seller") and Beta Corp ("Buyer").' + EXECUTED
    )
    document = doc(text)
    found = places(document)
    assert [len(p.passages) for p in found if p.kind == "between"] == [3]
    assert not any("This Agreement" in p.text for p in found if p.kind in ("between", "issued-by"))
    names = name_document(document, found, Reply((), ("Acme Ltd", "Beta Corp")), model="m")
    assert names.parties == [] and proposed(names) == ["Acme Ltd", "Beta Corp"]


def test_party_between_backs_only_in_the_formation_sentence_a_between_or_issued_by_place_holds():  # R28(b)
    # the document makes parties by its first sentence; a later formation sentence, which the full between place
    # does not hold, is read only as a definition: only the definition's own name is backed there
    dates = "\n\n".join(f"Office {i} is open between nine and three." for i in range(2))
    text = f'{FORMS}\n\n{dates}\n\nThis Lease is made between Acme Ltd ("Landlord") and Beta Corp.' + EXECUTED
    names = named(text, Reply((), ("Acme Ltd", "Beta Corp")))
    assert party_pairs(names) == [("Acme Ltd", "party.definition")] and proposed(names) == ["Beta Corp"]


def test_a_formation_sentence_only_an_issued_by_place_holds_closes_the_issuer_gate():  # R28(b)
    # page 6 is past the first fifth and past page 3: no between place, no role definition
    from test_places import paged

    # the issuing cue starts its own sentence (R33 rule 4); the formation sentence holds a cue too
    sentence = "This Agreement is made between Acme Ltd and Beta Corp on behalf of their members. Issued by Gamma Bank plc."
    document = paged(*[("native", "f" * 100)] * 5, ("native", sentence + EXECUTED))
    found = places(document)
    assert sorted(p.kind for p in found) == ["issued-by", "opening", "signature"]
    names = name_document(document, found, Reply(("Gamma Bank plc",), ("Acme Ltd", "Beta Corp")), model="m")
    assert names.issuers == [] and proposed(names) == ["Gamma Bank plc"]
    assert party_pairs(names) == [("Acme Ltd", "party.between"), ("Beta Corp", "party.between")]
    other = sentence.replace("This Agreement is made", "Fees are shared")  # no formation sentence
    document = paged(*[("native", "f" * 100)] * 5, ("native", other))
    names = name_document(document, places(document), Reply(("Gamma Bank plc",), ()), model="m")
    assert issuer_pairs(names) == [("Gamma Bank plc", "issuer.issued-by")]


# R28(b): the issuer gate: no between place, no role definition and no formation sentence
@pytest.mark.parametrize(
    "sentence",
    [
        "The office is open between nine and three.",  # a between place (f1cfe21's test restored)
        'Acme Ltd (the "Seller") sells. The fee is due.',  # a role definition
        FORMATION[0],  # a formation sentence
    ],
)
def test_an_issuing_cue_and_issuer_signature_back_only_outside_the_issuer_gate(sentence):  # R28(b)
    body = " ".join(["word"] * 40) + " end."
    names = named(f"Notice\n\nIssued by Gamma Bank plc today. {sentence}", Reply(("Gamma Bank plc",), ()))
    assert names.issuers == [] and proposed(names) == ["Gamma Bank plc"], sentence
    names = named(f"{sentence}\n\n{body}\n\nSincerely\n\nGamma Bank plc", Reply(("Gamma Bank plc",), ()))
    assert names.issuers == [], sentence
    # without the sentence both back
    names = named("Notice\n\nIssued by Gamma Bank plc today.", Reply(("Gamma Bank plc",), ()))
    assert issuer_pairs(names) == [("Gamma Bank plc", "issuer.issued-by")]
    names = named(f"Notice\n\n{body}\n\nSincerely\n\nGamma Bank plc", Reply(("Gamma Bank plc",), ()))
    assert issuer_pairs(names) == [("Gamma Bank plc", "issuer.signature")]


# round 3's skeptic's amendments and variation: a between sentence that is no formation sentence, and replies that
# give a party as the issuer (qwen3-0.6b for the first two, qwen3-1.7b for the third)
AMEND_CLAUSES = "\n\n".join(
    f"{i}. Section {i} of the Agreement is amended as set out in Schedule {i} to this Amendment."
    for i in range(12)
)
AMENDMENT_UK = [
    "AMENDMENT AGREEMENT",
    "Amendment to the distribution agreement between Kestrel Tools plc and Hollis Brothers Limited",
    AMEND_CLAUSES,
    "Signed for and on behalf of Kestrel Tools plc",
    "Director",
    "Signed for and on behalf of Hollis Brothers Limited",
    "Director",
]
VARIATION = [
    "DEED OF VARIATION",
    "Variation of the distribution agreement between Kestrel Tools plc and Hollis Brothers Limited of 2 March "
    "2019.",
    AMEND_CLAUSES,
    "Executed as a deed by Kestrel Tools plc acting by a director in the presence of a witness:",
    "Signed for and on behalf of Kestrel Tools plc",
    "Director",
    "Signed for and on behalf of Hollis Brothers Limited",
    "Director",
]
AMENDMENT_CAPS = [
    "Exhibit 10.4",
    "AMENDMENT NO. 2 TO LICENSE AGREEMENT",
    "The License Agreement between ACME SOFTWARE INC. and BETA RETAIL LLC, effective May 1, 2018, is hereby "
    "amended as follows:",
    AMEND_CLAUSES,
    "IN WITNESS WHEREOF, the parties have signed this Amendment No. 2 on June 30, 2021.",
    "ACME SOFTWARE INC.",
    "By: /s/ Laura Chen",
    "Name: Laura Chen",
    "BETA RETAIL LLC",
    "By: /s/ Mark Ortiz",
    "Name: Mark Ortiz",
]


@pytest.mark.parametrize(
    "lines, issuers",
    [
        (VARIATION, ("Kestrel Tools plc", "Hollis Brothers Limited")),
        (AMENDMENT_CAPS, ("ACME SOFTWARE INC.", "BETA RETAIL LLC")),
    ],
)
def test_an_amendment_whose_between_sentence_forms_nothing_has_no_issuer(lines, issuers):  # R28(b)
    names = named("\n\n".join(lines), Reply(issuers, ()))
    assert names.issuers == [] and proposed(names) == list(issuers)


def test_an_amendment_whose_title_is_a_formation_sentence_has_parties_and_no_issuer():  # R28(a), R28(b)
    parties = ("Kestrel Tools plc", "Hollis Brothers Limited")
    names = named("\n\n".join(AMENDMENT_UK), Reply(parties, parties))
    assert names.issuers == []
    assert party_pairs(names) == [(p, "party.between") for p in parties]


def test_a_letterhead_backs_no_issuer_in_a_document_that_makes_parties():  # R28(b)
    # round 3's skeptic's contract on a party's letterhead: qwen3-0.6b gave the letterhead name as the issuer only
    lines = [
        "ORBIT LABS INC.",
        "1200 Harbor Way, Seattle, WA 98101",
        "SUPPLY AGREEMENT",
        'This Supply Agreement (the "Agreement") is made as of March 1, 2021 by and between Orbit Labs Inc., a '
        'Delaware corporation ("Orbit"), and Nimbus Devices LLC, a Texas limited liability company ("Nimbus").',
    ]
    names = named("\n\n".join(lines) + EXECUTED, Reply(("ORBIT LABS INC.",), ("Nimbus Devices LLC",)))
    assert names.issuers == [] and proposed(names) == ["ORBIT LABS INC."]
    assert names.proposed[0].reason == "no rule backs issuer: the name stands at the start of its passage"
    assert party_pairs(names) == [("Nimbus Devices LLC", "party.between")]
    # a document with a between place but no formation sentence keeps its letterhead, for a name shaped as an
    # organisation's (R33 rule 2)
    names = named(
        "ACME HOLDINGS LTD\n\nThe office is open between nine and three.", Reply(("ACME HOLDINGS LTD",), ())
    )
    assert issuer_pairs(names) == [("ACME HOLDINGS LTD", "issuer.letterhead")]
    names = named(
        "ACME HOLDINGS\n\nThe office is open between nine and three.", Reply(("ACME HOLDINGS",), ())
    )
    assert names.issuers == [] and proposed(names) == ["ACME HOLDINGS"]


def test_a_party_on_the_letterhead_of_a_document_with_a_between_place_is_no_issuer():  # R18(f), R33 rule 1 b
    # round 3's skeptic's short amendment: its signature lines are in the opening, and qwen3-1.7b gave each party as
    # an issuer too; the between sentence forms nothing, but the document has a between place. Its title and its
    # execution block make parties (R33 rule 1 b, which reverses R28 b's outcome for this shape)
    lines = [
        "Exhibit 10.4",
        "AMENDMENT NO. 2 TO LICENSE AGREEMENT",
        "The License Agreement between Acme Software Inc. and Beta Retail LLC, effective May 1, 2018, is hereby "
        "amended as follows:",
        "1. Section 4.2 of the License Agreement is deleted and replaced with: Licensee shall pay a royalty of five "
        "percent of net sales.",
        "2. All other terms of the License Agreement remain in full force and effect.",
        "IN WITNESS WHEREOF, the parties have signed this Amendment No. 2 on June 30, 2021.",
        "ACME SOFTWARE INC.",
        "By: /s/ Laura Chen",
        "BETA RETAIL LLC",
        "By: /s/ Mark Ortiz",
    ]
    reply = ("ACME SOFTWARE INC.", "BETA RETAIL LLC")
    names = named("\n\n".join(lines), Reply(reply, reply))
    assert names.issuers == [] and party_pairs(names) == [(name, "party.signature") for name in reply]
    assert [(p.role, p.text, p.reason) for p in names.proposed if p.role == "issuer"] == [
        ("issuer", name, "a party of this contract") for name in reply
    ]


# R28(c): trade and former names
NEW_TRADE_MARKERS = "n/k/a nka a.k.a. f.k.a. n.k.a. o.b.a. formerly".split()
TRADE_PHRASES = ["known as", "doing business as", "trading as", "operating as"]


def test_the_trade_markers_and_phrases_are_the_specified_ones():  # R28(c)
    from ragnaroq.semantic import names as names_module

    assert names_module.TRADE_MARKERS == frozenset(TRADE_NAME_MARKERS + NEW_TRADE_MARKERS)
    assert names_module.TRADE_PHRASES == tuple(TRADE_PHRASES)


def marked_out(name):
    """`name` is backed by nothing: as a party of a contract, an issuer after a cue and a letterhead."""
    for text, reply in (
        (f"This Agreement is made between {name}, and Gamma plc.", Reply((), (name,))),
        (f"Notice\n\nIssued by {name} today.", Reply((name,), ())),
        (headed(name), Reply((name,), ())),
    ):
        if not nothing(named(text, reply)):
            return False
    return True


@pytest.mark.parametrize("marker", NEW_TRADE_MARKERS + [m.upper() for m in NEW_TRADE_MARKERS] + ["Formerly"])
def test_each_new_trade_or_former_name_marker_drops_a_name(marker):  # R28(c)
    assert marked_out(f"Harbor Point Capital LLC {marker} Harbor Point Partners LLC")


@pytest.mark.parametrize(
    "phrase",
    TRADE_PHRASES
    + [p.upper() for p in TRADE_PHRASES]
    + ["also known as", "Trading As", "doing  business as"],
)
def test_a_name_holding_a_trade_name_phrase_is_dropped(phrase):  # R28(c)
    assert marked_out(f"Hollis Brothers Limited {phrase} Hollis Hardware")


@pytest.mark.parametrize(
    "name",
    ["Well Known Assets Ltd", "Trading Ashford Ltd", "Operating Associates Ltd", "Doing Business Ascot Ltd"],
)
def test_a_trade_name_phrase_must_be_whole_words(name):  # R28(c)
    text = f"Notice\n\nIssued by {name} today."
    assert issuer_pairs(named(text, Reply((name,), ()))) == [(name, "issuer.issued-by")]


# round 3's skeptic's contracts, whose replies glued a party's two names (qwen3-0.6b and qwen3-1.7b)
NKA = (
    "This Services Agreement is entered into by and between Harbor Point Capital LLC n/k/a Harbor Point Partners LLC "
    '("Client") and Ledgerline Advisors Inc. ("Advisor").'
)
NKA2 = (
    "THIS CONSULTING AGREEMENT is made and entered into as of July 1, 2019, by and between Pinnacle Bancorp, Inc. "
    'n/k/a Pinnacle Financial Group, Inc., a Georgia corporation (the "Company"), and Alder Advisory LLC '
    '("Consultant").'
)


@pytest.mark.parametrize(
    "sentence, glued, other",
    [
        (NKA, "Harbor Point Capital LLC n/k/a Harbor Point Partners LLC", "Ledgerline Advisors Inc."),
        (NKA2, "Pinnacle Bancorp, Inc. n/k/a Pinnacle Financial Group, Inc.", "Alder Advisory LLC"),
    ],
)
def test_a_reply_that_glues_a_party_and_its_new_name_is_dropped(sentence, glued, other):  # R28(c)
    names = named(f"{sentence}\n\n{FILL}" + EXECUTED, Reply((), (glued, other)))
    assert backed_parties(names) == [other] and glued not in proposed(names)


# R28(f): the marker's left and right characters, each on its own
@pytest.mark.parametrize("left", list("([{\"'“‘"))
def test_a_marker_after_an_opening_bracket_or_quote_is_a_marker(left):  # R28(f)
    from ragnaroq.semantic.names import _trade_marked

    assert _trade_marked(f"Acme Holdings {left}dba Beta Shops")
    assert not _trade_marked(f"Acme Holdings {left}dbase Beta Shops")


@pytest.mark.parametrize("right", list(")]}\"'”’,;:."))
def test_a_marker_before_a_closing_bracket_quote_or_stop_is_a_marker(right):  # R28(f)
    from ragnaroq.semantic.names import _trade_marked

    assert _trade_marked(f"Acme Holdings dba{right} Beta Shops")
    assert not _trade_marked(f"Acme Holdings dbas{right} Beta Shops")


@pytest.mark.parametrize(
    "name",
    [
        'Acme Holdings "dba Beta Shops" Ltd',
        "Acme Holdings [fka Beta Shops] Ltd",
        "Acme Holdings {aka Beta Shops} Ltd",
        "Acme Holdings (Beta Shops dba) Ltd",
        "Acme Holdings fka, Beta Shops Ltd",
        "Acme Holdings aka; Beta Shops Ltd",
    ],
)
def test_a_name_with_a_bracketed_or_quoted_marker_is_dropped(name):  # R28(f)
    text = f"Notice\n\nIssued by {name} today."
    assert nothing(named(text, Reply((name,), ())))


# R28(f): _bare_word strips both ends
def test_a_bare_word_strips_what_is_not_a_letter_or_digit_at_either_end():  # R28(f)
    from ragnaroq.semantic.names import _bare_word

    assert _bare_word("(formerly") == "formerly"
    assert _bare_word("liquidation)") == "liquidation"
    assert _bare_word("“This") == "This"
    assert _bare_word("e-mail:") == "e-mail"
    assert _bare_word("&") == ""


@pytest.mark.parametrize(
    "line", ["Acme Ltd (in liquidation)", "Acme Ltd, Leeds, registered:", "Acme Ltd [members]"]
)
def test_a_lower_case_word_with_a_closing_mark_refuses_a_letterhead(line):  # R27(d), R28(f)
    names = named(headed(line), Reply(("Acme Ltd",), ()))
    assert names.issuers == [] and proposed(names) == ["Acme Ltd"], line


# R28(d): a letterhead line whose rest ends in a link runs on into the next line
@pytest.mark.parametrize(
    "line, name",
    [
        ("Government of Canada and the", "Government of Canada"),
        ("Acme Ltd, Unit 4 of", "Acme Ltd"),
        ("Acme Ltd, for", "Acme Ltd"),
        ("Acme Ltd and", "Acme Ltd"),
        ("Acme Ltd, 12 High Street at", "Acme Ltd"),
        ("Acme Ltd, Leeds in", "Acme Ltd"),
        ("Acme Ltd on", "Acme Ltd"),
        ("Acme Ltd, Smith &", "Acme Ltd"),
        ("ACME LTD AND THE", "ACME LTD"),  # in any case
        ("Acme Ltd, of,", "Acme Ltd"),  # a closing mark is no word
    ],
)
def test_a_letterhead_line_whose_rest_ends_in_a_link_backs_no_issuer(line, name):  # R28(d)
    lines = [line, "Government of the United States" if name.startswith("Government") else "Beta Corp"]
    names = named("\n\n".join([*lines, BODY, FILL]), Reply((name,), ()))
    assert names.issuers == [] and proposed(names) == [name], line


def test_a_link_inside_the_rest_of_a_letterhead_line_keeps_it():  # R28(d)
    for line in (
        "Acme Ltd, Unit 4 of the Old Mill, in Leeds",
        "Acme Ltd at 12 High Street and on Market Square",
    ):
        assert issuer_pairs(named(headed(line), Reply(("Acme Ltd",), ()))) == [
            ("Acme Ltd", "issuer.letterhead")
        ]


# R28(e): a staggered two-column signature. Round 2's skeptic's distribution agreement and round 3's.
@pytest.mark.parametrize(
    "lines, glued",
    [
        (
            [
                "AURORA FOODS GROUP CASCADIA TRADING PARTNERS",
                "By: /s/ Anne Lund",
                "By: /s/ Mark Holt",
                "Name: Anne Lund Name: Mark Holt",
            ],
            "AURORA FOODS GROUP CASCADIA TRADING PARTNERS",
        ),
        (
            [
                "ORBIT LABS INC. NIMBUS DEVICES LLC",
                "By: /s/ Ana Lima",
                "By: /s/ Raj Patel",
                "Name: Ana Lima Name: Raj Patel",
            ],
            "ORBIT LABS INC. NIMBUS DEVICES LLC",
        ),
        (["ACME HOLDINGS BETA CORP", "Name: Jane Roe", "Name: John Doe"], "ACME HOLDINGS BETA CORP"),
        (["ACME HOLDINGS BETA CORP", "BY: ____", "by:  ____"], "ACME HOLDINGS BETA CORP"),  # any case
    ],
)
def test_the_line_above_a_staggered_two_column_signature_backs_no_party(lines, glued):  # R28(e)
    for above in (glued, f"For and on behalf of {glued}"):
        names = named(signed([above, *lines[1:]]), Reply((), (glued,)))
        assert names.parties == [] and proposed(names) == [glued], above


@pytest.mark.parametrize(
    "lines",
    [
        ["Acme Holdings", "By: ____", "Name: Jane Roe", "Title: Director"],  # a block: By: then Name:
        ["Acme Holdings", "Name: Jane Roe", "By: ____"],
        [
            "Acme Holdings",
            "By: ____",
            "Name: Jane Roe",
            "Beta Corp",
            "By: ____",
            "Name: John Doe",
        ],  # two blocks
    ],
)
def test_a_cue_line_followed_by_another_cue_or_a_block_backs_the_line_above(lines):  # R28(e)
    names = named(signed(lines), Reply((), ("Acme Holdings",)))
    assert party_pairs(names) == [("Acme Holdings", "party.signature")], lines


def test_the_rules_digest_follows_round_four_constants(monkeypatch):  # R28
    from ragnaroq.semantic import names as names_module
    from ragnaroq.semantic.stage import rules_digest

    first = rules_digest()
    for attribute, value in (
        ("CONTRACT_WORDS", names_module.CONTRACT_WORDS | {"zzz"}),
        ("TITLE_LINKS", names_module.TITLE_LINKS | {"zzz"}),
        ("TRADE_PHRASES", (*names_module.TRADE_PHRASES, "zzz")),
        ("LETTERHEAD_LINKS", names_module.LETTERHEAD_LINKS | {"zzz"}),
    ):
        monkeypatch.setattr(names_module, attribute, value)
        assert rules_digest() != first, attribute
        monkeypatch.undo()
    assert rules_digest() == first


# --- Task 15, tuning round 5 (R29) ------------------------------------------------------------------------------

# R29(a)(iii): a title's first word is none of these function and part-reference words
FUNCTION_WORDS = """about above according after against along also although among and around as at because before
    besides between beyond but by concerning despite during except following for from further however if in
    including into like moreover nor notwithstanding of on once or per pursuant regarding since so subject than
    then though through throughout to toward towards under unless until upon via when where whereas whether while
    with within without yet chapter article section subsection part subpart paragraph subparagraph clause
    item""".split()


def backs_no_party(sentence, parties):
    """The sentence, alone in an executed document, backs none of `parties` (the real model's reply): each is a
    proposal."""
    names = named(f"{sentence}\n\n{FILL}{EXECUTED}", Reply((), parties))
    return names.parties == [] and proposed(names) == list(parties)


# R29(a)(i): a field label. Round 4's skeptics' Federal Register notices, read as govinfo HTML, with the parties
# qwen3-1.7b gave (party.between backed each at bf15862): FERC combined notices' descriptions in the shapes of real
# notices 2025-19265, 2024-09690 and others, an SSA matching notice, an FMC synopsis and an NRC biweekly notice.
FIELD_LABELS = [
    (
        "Description: Sec. 205(d) Rate Filing: 2025-09-29 EIM Entity Agreement Between CAISO and Power Watch to be "
        "effective 11/29/2025.",
        ("CAISO", "Power Watch"),
    ),
    (
        "Description: 205(d) Rate Filing: Lease Agreement between Atrisco Solar and Atrisco Solar SF to be effective "
        "5/1/2024.",
        ("Atrisco Solar", "Atrisco Solar SF"),
    ),
    (
        "Description: § 205(d) Rate Filing: Amended and Restated Interconnection Agreement between Georgia Power "
        "Company and Oglethorpe Power Corporation to be effective 1/1/2027.",
        ("Georgia Power Company", "Oglethorpe Power Corporation"),
    ),
    (
        "Description: Sec. 4(d) Rate Filing: Negotiated Rate Agreement between Columbia Gulf Transmission, LLC and "
        "Spotlight Energy, LLC to be effective 11/1/2025.",
        ("Columbia Gulf Transmission, LLC", "Spotlight Energy, LLC"),
    ),
    (
        "Description: Tariff Amendment: Notice of Cancellation of Network Integration Transmission Service "
        "Agreement between Tucson Electric Power Company and Mohave Electric Cooperative, Inc. to be effective "
        "9/30/2025.",
        ("Tucson Electric Power Company", "Mohave Electric Cooperative, Inc."),
    ),
    (
        "PURPOSE(S): Computer Matching Agreement between SSA and OPM, SSA Match #1307, sets forth the terms, "
        "conditions, and safeguards under which OPM will disclose civil service benefit and payment data to SSA.",
        ("SSA", "OPM"),
    ),
    (
        "Synopsis: The Amendment revises the space charter arrangement between Matson Navigation Company, Inc. and "
        "Pasha Hawaii Holdings LLC to add a weekly call at Kahului.",
        ("Matson Navigation Company, Inc.", "Pasha Hawaii Holdings LLC"),
    ),
    (
        "Brief Description of Amendments: The amendments would revise the operating licenses to reflect the "
        "revised Nuclear Operating Agreement between Southern Nuclear Operating Company, Inc. and Georgia Power "
        "Company.",
        ("Southern Nuclear Operating Company, Inc.", "Georgia Power Company"),
    ),
]


@pytest.mark.parametrize("sentence, parties", FIELD_LABELS)
def test_a_field_label_before_the_last_between_makes_no_formation_sentence(sentence, parties):  # R29(a)(i)
    assert backs_no_party(sentence, parties)


@pytest.mark.parametrize(
    "sentence",
    [
        "Agreement No.: 201425-001 Slot Exchange Agreement between Acme Ltd and Beta Corp.",
        "Title of Collection: Cooperative Agreement between Acme Ltd and Beta Corp.",
        "SUPPLEMENTARY INFORMATION: Supply Agreement between Acme Ltd and Beta Corp.",
        "Supply Agreement No.: 42 between Acme Ltd and Beta Corp.",  # after the document word, before "between"
        "Supply Agreement between the parties, Ref: 7, between Acme Ltd and Beta Corp.",  # before the last one
        "“Filing:” Supply Agreement between Acme Ltd and Beta Corp.",  # closing quotes are stripped
        '"Filing:" Supply Agreement between Acme Ltd and Beta Corp.',
        "``Filing:'' Supply Agreement between Acme Ltd and Beta Corp.",  # govinfo's quotes
        "‘Filing:’ Supply Agreement between Acme Ltd and Beta Corp.",  # single quotes
        "(a) Filing: Supply Agreement between Acme Ltd and Beta Corp.",  # after an enumerator
        "Filing : Supply Agreement between Acme Ltd and Beta Corp.",  # a colon alone is a token too
    ],
)
def test_a_token_ending_in_a_colon_before_the_last_between_is_a_field_label(sentence):  # R29(a)(i)
    assert not is_formation(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Supply Agreement between Acme Ltd and Beta Corp re: prices.",  # after the last "between"
        "Supply Agreement of 10:30 between Acme Ltd and Beta Corp.",  # a colon inside a token
        "Supply Agreement (Filing:)x between Acme Ltd and Beta Corp.",  # a colon that does not end its token
    ],
)
def test_a_colon_after_the_last_between_or_inside_a_token_keeps_the_title(sentence):  # R29(a)(i)
    assert is_formation(sentence)


# R29(a)(ii): a clause break before the first document word. Round 4's coverage skeptic's CUAD-style guaranty
# (qwen3-1.7b gave the borrower, a party of another agreement) and its CBP notice under the USMCA.
@pytest.mark.parametrize(
    "sentence, parties",
    [
        (
            "WHEREAS, the Loan Agreement between Pacific Western Bank and Summit Ridge Operating LLC provides for "
            "term loans in an aggregate principal amount of $25,000,000;",
            ("Summit Ridge Operating LLC",),
        ),
        (
            "On July 1, 2020, the Agreement between the United States of America, the United Mexican States, and "
            "Canada (USMCA) entered into force.",
            ("United States of America", "United Mexican States"),
        ),
    ],
)
def test_a_recital_or_a_dated_clause_about_another_agreement_makes_no_parties(sentence, parties):  # R29(a)
    assert backs_no_party(sentence, parties)


@pytest.mark.parametrize(
    "sentence",
    [
        "NOW, THEREFORE, the Supply Agreement between Acme Ltd and Beta Corp is amended as follows.",
        "Effective July 1, 2020, the Supply Agreement between Acme Ltd and Beta Corp is amended.",
        "Effective Immediately; the Supply Agreement between Acme Ltd and Beta Corp ends.",  # a semicolon
        "Recitals A, B and C, Supply Agreement between Acme Ltd and Beta Corp.",
    ],
)
def test_a_clause_break_before_the_first_document_word_makes_no_title(sentence):  # R29(a)(ii)
    assert not is_formation(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Supply Agreement, dated May 1, 2020, between Acme Ltd and Beta Corp.",  # the document word's own token
        "Supply Agreement dated May 1, 2020 between Acme Ltd and Beta Corp.",  # after the document word
        "INTELLECTUAL PROPERTY AGREEMENT, dated as of May 1, 2020, by and between Acme Ltd and Beta Corp.",
        "Supply \u201cServices,\u201d Agreement between Acme Ltd and Beta Corp.",  # (ii) strips no closing quote
    ],
)
def test_a_comma_on_or_after_the_first_document_word_keeps_the_title(sentence):  # R29(a)(ii)
    assert is_formation(sentence)


def test_the_function_words_are_the_specified_ones():  # R29(a)(iii)
    from ragnaroq.semantic import names as names_module

    assert names_module.FUNCTION_WORDS == frozenset(FUNCTION_WORDS)


@pytest.mark.parametrize("word", FUNCTION_WORDS)
def test_a_title_cannot_start_with_a_function_or_part_reference_word(word):  # R29(a)(iii)
    assert not is_formation(f"{word.title()} the Supply Agreement between Acme Ltd and Beta Corp.")


@pytest.mark.parametrize(
    "sentence, parties",
    [
        # prepositions: round 4's precision skeptic's DOJ and SEC notices (qwen3-1.7b's parties)
        (
            "Under the Settlement Agreement between the United States, on behalf of the Environmental Protection "
            "Agency (``EPA''), and Gulf Coast Refining Holdings, LLC and its affiliated debtors, EPA will receive an "
            "allowed general unsecured claim of $4,500,000 for response costs incurred at the Bayou Verde Superfund "
            "Site in Harris County, Texas.",
            ("United States",),
        ),
        (
            "Pursuant to the Regulatory Services Agreement between MIAX Sapphire, LLC and the Financial Industry "
            "Regulatory Authority, Inc. (``FINRA''), FINRA performs certain cross-market surveillance and "
            "investigative services for the Exchange.",
            ("FINRA",),
        ),
        # a recital word: the guaranty's recital without its comma
        (
            "WHEREAS the Loan Agreement between Pacific Western Bank and Summit Ridge Operating LLC provides for "
            "term loans in an aggregate principal amount of $25,000,000;",
            ("Summit Ridge Operating LLC",),
        ),
        # a part-reference word: round 4's coverage skeptic's CBP notice under the USMCA
        (
            "Chapter 4 of the Agreement between the United States of America, the United Mexican States, and "
            "Canada sets out the rules of origin that a vehicle must meet to qualify for preferential tariff "
            "treatment.",
            ("United States of America", "United Mexican States", "Canada"),
        ),
    ],
)
def test_a_preposition_a_recital_word_or_a_part_reference_first_makes_no_parties(
    sentence, parties
):  # R29(a)(iii)
    assert backs_no_party(sentence, parties)


@pytest.mark.parametrize(
    "sentence",
    [
        "UNDER THE SUPPLY AGREEMENT BETWEEN Acme Ltd and Beta Corp, fees are due.",  # case-folded
        "(a) Under the Supply Agreement between Acme Ltd and Beta Corp, fees are due.",  # after an enumerator
        "Section 4.2 of the Supply Agreement between Acme Ltd and Beta Corp is deleted.",
        "Subject to the Supply Agreement between Acme Ltd and Beta Corp, fees are due.",
    ],
)
def test_a_function_word_first_in_any_case_and_after_an_enumerator_makes_no_title(sentence):  # R29(a)(iii)
    assert not is_formation(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "This Agreement (Ref.: 42) is made between Acme Ltd and Beta Corp.",  # a colon
        "This, the Supply Agreement, is made between Acme Ltd and Beta Corp.",  # a comma before the document word
        "This Agreement, dated as of May 1, 2020: by and between Acme Ltd and Beta Corp.",
    ],
)
def test_the_this_form_is_unchanged(sentence):  # R29(a): the three requirements are the title form's only
    assert is_formation(sentence)


# R29(a): one notion of the formation sentence serves the party test, party.between and the issuer gate. A FERC
# combined notice laid out one paragraph per line: its description is no formation sentence, so the notice makes
# no parties, and its letterhead backs the issuer again (R28 b: a document that makes parties has no letterhead).
FERC_NOTICE = [
    "DEPARTMENT OF ENERGY",
    "Federal Energy Regulatory Commission",
    "Combined Notice of Filings #1",
    "Take notice that the Commission received the following electric rate filings:",
    "Docket Numbers: ER27-212-000.",
    "Applicants: Georgia Power Company.",
    FIELD_LABELS[2][0],
    "Filed Date: 11/2/26.",
    "Comment Date: 5 p.m. ET 11/23/26.",
    FILL,
]


def test_a_notice_whose_title_sentence_is_a_field_makes_no_parties_and_keeps_its_letterhead():  # R29(a), R28(b)
    reply = Reply(("Federal Energy Regulatory Commission",), FIELD_LABELS[2][1])
    names = named("\n\n".join(FERC_NOTICE), reply)
    assert names.parties == [] and proposed(names) == list(FIELD_LABELS[2][1])
    assert issuer_pairs(names) == [("Federal Energy Regulatory Commission", "issuer.letterhead")]


# R29(b): the six survivors of round 4's coverage skeptic's mutations
@pytest.mark.parametrize(
    "sentence",
    [
        "(a)the Supply Agreement between Acme Ltd and Beta Corp.",  # it starts like "(a)" but is no enumerator
        "(iv)The Supply Agreement between Acme Ltd and Beta Corp.",  # ... like "(iv)"
    ],
)
def test_an_enumerator_is_a_whole_token(sentence):  # R28(a), R29(b): the enumerator's fullmatch
    assert not is_formation(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "This Letter of Agreement is made between Acme Ltd and Beta Corp.",  # "letter" only directly before
        "LETTER OF AGREEMENT between Acme Ltd and Beta Corp.",
        "This Memorandum Agreement is made between Acme Ltd and Beta Corp.",  # "memorandum" only before "of ..."
        "MEMORANDUM AGREEMENT between Acme Ltd and Beta Corp.",
    ],
)
def test_a_letter_of_agreement_and_a_memorandum_agreement_are_no_contract_words(sentence):  # R28(a), R29(b)
    assert not is_formation(sentence)


def test_the_party_test_counts_a_formation_sentence_the_model_did_not_read():  # R28(b), R29(b)
    # the formation sentence is longer than the model's input: model_input skips it, but the between place holds it
    long = "This Agreement is made between Acme Ltd and Beta Corp " + " ".join(["word"] * 900) + "."
    text = f'{long}\n\nGamma Bank plc (the "Agent") holds the deposit.\n\n{FILL}' + EXECUTED
    document = doc(text)
    found = places(document)
    assert [p.passages[0].text for p in found if p.kind == "between"] == [long]
    assert long not in [passage.text for _, passage in read_passages(found)]
    names = name_document(document, found, Reply((), ("Gamma Bank plc",)), model="m")
    assert party_pairs(names) == [("Gamma Bank plc", "party.definition")]


def test_a_formation_sentence_that_is_not_its_places_first_passage_makes_parties():  # R28(b), R29(b)
    # as in the tuning set's real/cuad-ip-11.pdf, a between sentence that forms nothing comes first
    text = f"The office is open between nine and three.\n\n{FORMATION[0]}\n\n{FILL}" + EXECUTED
    document = doc(text)
    assert [len(p.passages) for p in places(document) if p.kind == "between"] == [2]
    names = named(document, Reply((), ("Acme Ltd", "Beta Corp")))
    assert party_pairs(names) == [("Acme Ltd", "party.between"), ("Beta Corp", "party.between")]


def test_the_staggered_cue_collapses_leading_whitespace_on_the_line_after_the_cue_line():  # R28(e), R29(b)
    glued = "ACME HOLDINGS BETA CORP"
    names = named(
        signed([glued, "By: ____", "  By: ____", "Name: Jane Roe Name: John Doe"]), Reply((), (glued,))
    )
    assert names.parties == [] and proposed(names) == [glued]


# R30(d): the seven behaviour-changing survivors of round 5's coverage skeptic's mutations, each pinned where the
# current rules draw the line (the rules are frozen: these tests change nothing they test)
@pytest.mark.parametrize(
    "sentence",
    [
        "Accordingly, the Supply Agreement between Acme Ltd and Beta Corp is amended.",  # the first token's comma
        "(a) Accordingly, the Supply Agreement between Acme Ltd and Beta Corp is amended.",  # after an enumerator
    ],
)
def test_a_comma_on_the_first_token_is_a_clause_break(sentence):  # R29(a)(ii), R30(d)
    assert not is_formation(sentence)


def test_a_comma_on_the_token_just_before_the_document_word_makes_no_title():  # R29(a)(ii), R30(d)
    # a semicolon there ends the sentence (places splits at ";"), so only the comma reaches the title test
    assert not is_formation("Execution Copy, Agreement between Acme Ltd and Beta Corp.")


@pytest.mark.parametrize(
    "sentence",
    [
        "“Under the Supply Agreement between Acme Ltd and Beta Corp, fees are due.",
        "``Under the Supply Agreement between Acme Ltd and Beta Corp, fees are due.''",  # govinfo's quotes
        '"Pursuant to the Supply Agreement between Acme Ltd and Beta Corp, fees are due."',
    ],
)
def test_a_function_word_after_an_opening_quote_makes_no_title(sentence):  # R29(a)(iii), R30(d)
    assert not is_formation(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Supply Agreement between: Acme Ltd and Beta Corp.",  # a colon on the last "between" token itself
        "SUPPLY AGREEMENT BETWEEN: Acme Ltd and Beta Corp.",
        "Supply Agreement (No.:) between Acme Ltd and Beta Corp.",  # ")" after the colon: the token ends in ")"
        "Supply Agreement [Ref:] between Acme Ltd and Beta Corp.",  # ... in "]"
    ],
)
def test_a_colon_on_the_between_token_or_before_a_bracket_keeps_the_title(sentence):  # R29(a)(i), R30(d)
    assert is_formation(sentence)


def test_the_staggered_cue_collapses_leading_whitespace_on_the_cue_line_itself():  # R28(e), R30(d)
    # places() strips each signature line, so an indented cue line reaches _same_cue only from a direct call
    from ragnaroq.semantic.names import _same_cue

    assert _same_cue("  By: ____", "By: ____")
    assert _same_cue("\tBY:  ____", "by: ____")
    assert not _same_cue("  By: ____", "Name: Jane Roe")


def test_the_rules_digest_follows_the_function_words(monkeypatch):  # R29
    from ragnaroq.semantic import names as names_module
    from ragnaroq.semantic.stage import rules_digest

    first = rules_digest()
    monkeypatch.setattr(names_module, "FUNCTION_WORDS", names_module.FUNCTION_WORDS | {"zzz"})
    assert rules_digest() != first


# --- Ruling R33: the party test, the issuer side, new party backers and their guards --------------------------

PREAMBLE = "This Agreement is made between Acme Ltd and Beta Corp."
BOTH = [("Acme Ltd", "party.between"), ("Beta Corp", "party.between")]


def parties_of(text, *parties):
    return party_pairs(named(text, Reply((), parties)))


def issuers_of(text, *issuers):
    return issuer_pairs(named(text, Reply(issuers, ())))


def test_the_r33_constants_are_the_specified_ones():  # R33 rules 1, 2, 5, 9 and 15
    from ragnaroq.semantic import names as names_module

    assert names_module.ORGANISATION_WORDS == frozenset(
        """administration agency association authority bank board bureau centre center college commission
        committee council department division federation foundation fund group hospital institute institution
        ministry office organisation organization partnership service services society trust union
        university""".split()
    )
    assert names_module._MARKS == ("(seal)", "(signature)", "(corporate seal)", "(common seal)")
    assert names_module.LIST_WORDS == ("among", "amongst")
    assert names_module.LIST_LINKS == frozenset({"between", "and", "among", "amongst"})
    assert names_module.FORMATION_LINKS == frozenset({"to", "and", "for", "the"})
    assert names_module.DESCRIPTOR_CHARS == 250
    assert names_module._JOINING_MARKS == frozenset({"&", "-", "–", "—"})


def test_the_rules_digest_follows_the_r33_constants(monkeypatch):  # R33
    import re

    from ragnaroq.semantic import names as names_module
    from ragnaroq.semantic.stage import _NAMES_RULES, rules_digest

    new = """ORGANISATION_WORDS FORMATION_LINKS _ISSUING_START _EXECUTION _MARKS LIST_WORDS LIST_LINKS _PARTY_LABEL
    _ROLE_BRACKET _HEREINAFTER DESCRIPTOR_CHARS _REP_BEFORE _JOINT _REP_AFTER _JOINING_MARKS _FOLD_MARKS
    _FOLD_TABLE""".split()
    at = _NAMES_RULES.index(new[0])
    assert list(_NAMES_RULES[at : at + len(new)]) == new
    first = rules_digest()
    for attribute in new:
        value = getattr(names_module, attribute)
        if isinstance(value, re.Pattern):
            changed = re.compile(value.pattern + "|zzz", value.flags)
        elif isinstance(value, frozenset):
            changed = value | {"zzz"}
        elif isinstance(value, tuple):
            changed = (*value, "zzz")
        elif isinstance(value, int):
            changed = value + 1
        else:  # a dict: _FOLD_MARKS, _FOLD_TABLE
            changed = {**value, 0: "zzz"}
        monkeypatch.setattr(names_module, attribute, changed)
        assert rules_digest() != first, attribute
        monkeypatch.undo()
    assert rules_digest() == first


def test_the_rules_digest_follows_the_definition_guard_constants(monkeypatch):
    import re

    from ragnaroq.semantic import names as names_module
    from ragnaroq.semantic.stage import _NAMES_RULES, rules_digest

    new = ["INSTRUMENT_WORDS", "_PURSUANT", "_CLAUSE_END", "_HEREBY"]
    assert set(new) <= set(_NAMES_RULES)
    first = rules_digest()
    for attribute in new:
        value = getattr(names_module, attribute)
        if isinstance(value, re.Pattern):
            changed = re.compile(value.pattern + "|zzz", value.flags)
        else:
            changed = value | {"zzz"}
        monkeypatch.setattr(names_module, attribute, changed)
        assert rules_digest() != first, attribute
        monkeypatch.undo()
    assert rules_digest() == first


# R33 rule 1 (a): a document makes parties only when its parties executed it


def test_a_contract_its_parties_did_not_execute_makes_no_parties():  # R33 rule 1 a
    names = named(PREAMBLE, Reply((), ("Acme Ltd", "Beta Corp")))
    assert names.parties == [] and proposed(names) == ["Acme Ltd", "Beta Corp"]
    assert parties_of(PREAMBLE + EXECUTED, "Acme Ltd", "Beta Corp") == BOTH


@pytest.mark.parametrize(
    "line",
    [
        "By: Jane Roe",
        "BY: Jane Roe",
        "By : Jane Roe",
        "  By: Jane Roe",  # stripped first
        "By /s/ Jane Roe",
        "/s/ Jane Roe",
        "\\s\\ Jane Roe",
        "Name: Jane Roe",
        "NAME : Jane Roe",
        "Its: President",
        "ITS: President",
        "Per: Jane Roe",
        "PER: Jane Roe",
        "Signature: ____",
        "SIGNATURE: ____",
        "Signed by Jane Roe",
        "Signed for Acme Ltd",
        "SIGNED BY Jane Roe",
        "SIGNED FOR Acme Ltd",
        "Authorized Signatory: Jane Roe",
        "Authorised signatory: Jane Roe",
        "AUTHORIZED SIGNATORY:",
        "Legal Representative: Jane Roe",
        "LEGAL REPRESENTATIVE :",
        "IN WITNESS WHEREOF the parties sign.",
        "In witness thereof, signed.",
        "in witness hereof",
        "Accepted and agreed:",
        "Agreed and Accepted",
        "Agreed to and accepted",
        "ACKNOWLEDGED & AGREED",
        "Confirmed and accepted by",
        "Accepted as of the date above.",
        "Acme Ltd (Seal)",
        "Beta Corp (SIGNATURE)",
        "Witness (Corporate Seal)",
        "Gamma plc (common seal)",
    ],
)
def test_an_execution_cue_at_a_line_start_or_a_seal_mark_at_its_end_lets_a_contract_make_parties(line):
    # R33 rule 1 a
    assert parties_of(f"{PREAMBLE}\n\n{line}", "Acme Ltd", "Beta Corp") == BOTH


@pytest.mark.parametrize(
    "line",
    [
        "by: Jane Roe",  # a signature cue starts with a capital: a PDF line wrapped mid-sentence is prose
        "name: Office of the Regional Counsel",
        "its: President",
        "per: Jane Roe",
        "signature: ____",
        "signed by the Regional Administrator on 1 May 2026.",
        "signed for Acme Ltd",
        "authorized signatory: Jane Roe",
        "legal representative: Jane Roe",
        "Prepared By: Office of the Regional Counsel",  # a cue after other words of the line
        "Acme Ltd By: Jane Roe",
        "Comments were Signed by the Clerk.",
        "Bye: Jane Roe",
        "Byline: Jane Roe",
        "Name Jane Roe",
        "s/ Jane Roe",
        "Signed",
        "Signed: Jane Roe",
        "Signed the register.",
        "Signedby Jane Roe",
        "Signed and delivered by Jane Roe",
        "The parties have signed by hand.",  # not at the line start
        "Signatory: Jane Roe",
        "Authorized Signatory Jane Roe",
        "Witness: Jane Roe",
        "Title: Director",
        "Date: 1 May 2020",
        "In witness of the change",
        "Accepted.",
        "Agreed and",
        "Accepted and agreeable terms",  # "agreeable" is no acceptance word
        "Agreed and acceptedness of terms follows.",  # the second acceptance word is a whole word
        "Signed forms are kept on file.",  # so is "for" after "Signed" ...
        "SIGNED BYLAWS ARE FILED.",  # ... and "BY"
        "(Seal) Acme Ltd",  # a seal mark ends the line
        "The seal (seal) is here.",
    ],
)
def test_a_line_that_only_looks_like_an_execution_block_lets_no_contract_make_parties(line):  # R33 rule 1 a
    names = named(f"{PREAMBLE}\n\n{line}", Reply((), ("Acme Ltd", "Beta Corp")))
    assert names.parties == [] and proposed(names) == ["Acme Ltd", "Beta Corp"]


@pytest.mark.parametrize(
    "line",
    [
        "Prepared By: Office of the Regional Counsel",
        "signed by the Regional Administrator on 1 May 2026.",
        "name: Office of the Regional Counsel",
    ],
)
def test_a_notice_about_an_agreement_with_a_cue_inside_a_line_or_in_lower_case_makes_no_parties(line):
    # R33 rule 1 a: the sentence is a formation sentence ("This ... Agreement between"), so only the missing
    # execution block keeps the notice from making parties
    text = (
        "Notice of Proposed Settlement\n\nThis Settlement Agreement between Riverton County and Lakeside Water "
        f"District resolves the claims described below.\n\nComments are due by 1 June 2026.\n\n{line}"
    )
    parties = ("Riverton County", "Lakeside Water District")
    names = named(text, Reply((), parties))
    assert names.parties == [] and proposed(names) == list(parties)


def test_an_excluded_execution_line_lets_no_contract_make_parties():  # R33 rule 1 a
    document = doc(PREAMBLE + EXECUTED)
    document.pages[0].lines[1].excluded = "a running header"
    assert named(document, Reply((), ("Acme Ltd", "Beta Corp"))).parties == []


# R33 rule 1 (b): the naming signal is a formation sentence, or a contract title on an opening line

DEFINED = 'Acme Ltd (the "Supplier") shall supply Beta Corp (the "Buyer").'


@pytest.mark.parametrize(
    "title",
    [
        "SERVICES AGREEMENT",
        "Exhibit 10.65",  # the first word a contract word
        "Contract of Employment",
        "EXHIBIT 10.3 - LOAN AGREEMENTS",  # a word of no letter is skipped; a final "s"
        "Agreement for the Supply of Goods",
    ],
)
def test_a_contract_title_on_an_opening_line_is_a_naming_signal(title):  # R33 rule 1 b
    text = f"{title}\n\n{DEFINED}{EXECUTED}"
    assert parties_of(text, "Acme Ltd", "Beta Corp") == [
        ("Acme Ltd", "party.definition"),
        ("Beta Corp", "party.definition"),
    ]


@pytest.mark.parametrize(
    "title",
    [
        "Notice of Road Closure",  # its document word is no contract word
        "Boat Licences for the Coming Season",
        "Please check the agreement against your bank statements.",  # a lower-case word
        "Supply Agreement Holders Meeting",  # the contract word is neither first nor last
    ],
)
def test_a_line_that_is_no_contract_title_is_no_naming_signal(title):  # R33 rule 1 b
    names = named(f"{title}\n\n{DEFINED}{EXECUTED}", Reply((), ("Acme Ltd", "Beta Corp")))
    assert names.parties == [] and proposed(names) == ["Acme Ltd", "Beta Corp"]


def test_a_contract_title_after_the_opening_is_no_naming_signal():  # R33 rule 1 b
    text = f"Some words before the title here.\n\n{BODY}\n\nSERVICES AGREEMENT\n\n{DEFINED}{EXECUTED}"
    assert named(text, Reply((), ("Acme Ltd", "Beta Corp"))).parties == []


# R33 rule 2: a name backed by its line alone looks like an organisation's


@pytest.mark.parametrize(
    "name",
    ["Acme Ltd", "Kestrel Credit Union", "Pennine Borough Council", "Revenue Department", "Harbour Bank"],
)
def test_a_letterhead_or_signature_issuer_ends_in_a_legal_suffix_or_an_organisation_word(name):  # R33 rule 2
    assert issuers_of(f"{name}\n\nNotice 2026-3\n\nThis notice gives the rates.", name) == [
        (name, "issuer.letterhead")
    ]
    assert issuers_of(f"{BODY}\n\nSincerely\n\n{name}", name) == [(name, "issuer.signature")]
    assert issuers_of(f"{BODY}\n\nSincerely\n\nFor {name}", name) == [(name, "issuer.signature")]


@pytest.mark.parametrize(
    "word",
    """administration agency association authority bank board bureau centre center college commission committee
    council department division federation foundation fund group hospital institute institution ministry office
    organisation organization partnership service services society trust union university""".split(),
)
def test_each_organisation_word_ends_an_issuer_backed_by_its_line(word):  # R33 rule 2
    # the list is written out: a word dropped from ORGANISATION_WORDS must fail here, not only in the constants test
    name = f"Pennine {word.title()}"
    assert issuers_of(f"{name}\n\nNotice 2026-3\n\nThis notice gives the rates.", name) == [
        (name, "issuer.letterhead")
    ]
    assert issuers_of(f"{BODY}\n\nSincerely\n\n{name}", name) == [(name, "issuer.signature")]


def test_the_last_word_of_an_organisation_is_compared_without_its_punctuation():  # R33 rule 2
    name = "KESTREL CREDIT UNION."
    assert issuers_of(f"{name}\n\nNotice to members\n\nThe annual meeting is on 4 May 2026.", name) == [
        (name, "issuer.letterhead")
    ]


@pytest.mark.parametrize(
    "name", ["2026 Mileage Allowance Rates", "ACME HOLDINGS", "Jane Smith", "Department of the Treasury"]
)
def test_a_letterhead_or_signature_issuer_that_looks_like_no_organisation_is_a_proposal(name):  # R33 rule 2
    for text in (
        f"{name}\n\nNotice 2026-3\n\nThis notice gives the rates.",
        f"{BODY}\n\nSincerely\n\n{name}",
        f"{BODY}\n\nSincerely\n\nFor {name}",
    ):
        names = named(text, Reply((name,), ()))
        assert names.issuers == [] and proposed(names) == [name], text


# R33 rule 3: a contract title closes the letterhead and the issuer gate

UNSIGNED_EXHIBIT = [
    "EXHIBIT 10.2",
    "ACME HOLDINGS LIMITED",
    "FORM OF SUPPLY AGREEMENT",
    "The Supplier shall deliver the goods listed in the schedule.",
    "The Buyer shall pay within thirty days.",
]


def test_a_contract_title_closes_the_letterhead_even_of_an_unsigned_contract():  # R33 rule 3
    name = "ACME HOLDINGS LIMITED"
    names = named("\n\n".join(UNSIGNED_EXHIBIT), Reply((name,), ()))
    assert names.issuers == [] and proposed(names) == [name]
    # with no title the letterhead backs it
    lines = ["Notice 10.2", name, "GOODS AND PRICES", *UNSIGNED_EXHIBIT[3:]]
    assert issuers_of("\n\n".join(lines), name) == [(name, "issuer.letterhead")]


def test_a_contract_title_closes_the_issuer_gate():  # R33 rule 3
    names = named("SERVICES AGREEMENT\n\nIssued by Acme Ltd.", Reply(("Acme Ltd",), ()))
    assert names.issuers == [] and proposed(names) == ["Acme Ltd"]
    assert issuers_of(f"SERVICES AGREEMENT\n\n{BODY}\n\nSincerely\n\nAcme Ltd", "Acme Ltd") == []
    # with no title both back
    assert issuers_of("SERVICES\n\nIssued by Acme Ltd.", "Acme Ltd") == [("Acme Ltd", "issuer.issued-by")]
    assert issuers_of(f"SERVICES\n\n{BODY}\n\nSincerely\n\nAcme Ltd", "Acme Ltd") == [
        ("Acme Ltd", "issuer.signature")
    ]


# R33 rule 4: an issuing cue backs only when it starts its sentence


@pytest.mark.parametrize(
    "sentence",
    [
        "Issued by the Pennine Water Authority under its powers.",
        "Published by Pennine Water Authority.",
        "Prepared by Pennine Water Authority.",
        "By order of the Pennine Water Authority.",
        "On behalf of Pennine Water Authority.",
        "For and on behalf of Pennine Water Authority.",
        "For, & on behalf of Pennine Water Authority.",
        "For and, on behalf of Pennine Water Authority.",  # a comma after "and" too
        "Signed for, and, on behalf of Pennine Water Authority.",
        "Signed on behalf of the Pennine Water Authority.",
        "Signed for and on behalf of Pennine Water Authority",
        "The rates change. Issued by the Pennine Water Authority.",  # its own sentence
    ],
)
def test_an_issuing_cue_that_starts_its_sentence_backs_the_issuer(sentence):  # R33 rule 4
    name = "Pennine Water Authority"
    assert issuers_of(f"Water Notice\n\n{sentence}", name) == [(name, "issuer.issued-by")]


@pytest.mark.parametrize(
    "sentence",
    [
        "This notice is issued by the Pennine Water Authority.",
        "This notice updates guidance issued by the Pennine Water Authority in 2024.",
        "The shares are issued by the Pennine Water Authority.",
        "Rates prepared by Pennine Water Authority apply.",
        "Signed and issued by Pennine Water Authority.",
        "Fees are shared and are paid on behalf of Pennine Water Authority.",
    ],
)
def test_an_issuing_cue_after_other_words_of_its_sentence_backs_no_issuer(sentence):  # R33 rule 4
    name = "Pennine Water Authority"
    names = named(f"Water Notice\n\n{sentence}", Reply((name,), ()))
    assert names.issuers == [] and proposed(names) == [name]


def test_the_text_before_an_issuer_is_compared_whitespace_collapsed_however_long_its_whitespace():  # R33 rule 4
    from ragnaroq.semantic.names import _issued_by

    for gap in (" ", "\n", " " * 250):
        assert _issued_by(f"Issued by{gap}the Pennine Water Authority.", len(f"Issued by{gap}the "))
    assert not _issued_by("Issued by_Pennine Water Authority.", len("Issued by_"))
    assert not _issued_by("Pennine Water Authority.", 0)


# R33 rule 5: "among" and "amongst" open a list like "between"


def test_among_and_amongst_are_left_edges_of_a_listed_name():  # R33 rule 5
    assert _left_edge("made by and among Acme Ltd", len("made by and among "))
    assert _left_edge("made by and AMONGST the Acme Ltd", len("made by and AMONGST the "))
    assert not _left_edge("made by and amongs Acme Ltd", len("made by and amongs "))
    # a role definition at such an edge backs its name (R33 rule 9)
    text = 'LICENSE AGREEMENT\n\nThis Agreement is made by and among Acme Ltd, a Delaware corporation ("Licensor"), '
    text += "and Beta Corp." + EXECUTED
    assert parties_of(text, "Acme Ltd") == [("Acme Ltd", "party.definition")]


@pytest.mark.parametrize("word", ["among", "amongst", "AMONG"])
def test_a_sentence_with_no_between_forms_a_contract_through_among(word):  # R33 rule 5
    # an issued-by place holds it: a between place takes only between sentences
    sentence = f"This Agreement is made by and {word} Acme Ltd and Beta Corp on behalf of the Fund."
    assert parties_of(sentence + EXECUTED, "Acme Ltd", "Beta Corp") == BOTH


def test_a_sentence_that_holds_between_forms_no_contract_through_among():  # R33 rule 5
    # "between them" makes no between sentence (no "and" after it), and a sentence that holds "between" is no
    # formation sentence through "among"
    sentence = "This Agreement among Acme Ltd and Beta Corp, issued on behalf of the Fund, shares costs between them."
    names = named(sentence + EXECUTED, Reply((), ("Acme Ltd", "Beta Corp")))
    assert names.parties == [] and proposed(names) == ["Acme Ltd", "Beta Corp"]
    assert parties_of(sentence.replace(" between them", "") + EXECUTED, "Acme Ltd", "Beta Corp") == BOTH


# R33 rule 6: a formation sentence's title holds no "of" before its first document word


@pytest.mark.parametrize(
    "sentence",
    [
        "Approval of the Water Supply Amendment Between Acme Ltd and Beta Corp.",
        "Heads of Terms between Acme Ltd and Beta Corp.",
        "Sale of the Business Agreement between Acme Ltd and Beta Corp.",
    ],
)
def test_a_title_with_of_before_its_first_document_word_makes_no_formation_sentence(sentence):  # R33 rule 6
    assert not is_formation(sentence)


def test_of_after_the_first_document_word_keeps_the_title():  # R33 rule 6
    assert is_formation("Agreement for the Sale of Goods between Acme Ltd and Beta Corp.")
    assert is_formation("Right to Use and Supply Agreement between Acme Ltd and Beta Corp.")


@pytest.mark.parametrize(
    "title",
    [
        "Supply to the Crown Agreement",
        "Right to Use Agreement",
        "Supply and Services Agreement",
        "Supply for Schools Agreement",
    ],
)
def test_a_formation_title_may_hold_each_lower_case_link_but_of(title):  # R33 rule 6
    sentence = f"{title} between Acme Ltd and Beta Corp."
    assert is_formation(sentence)
    assert parties_of(sentence + EXECUTED, "Acme Ltd", "Beta Corp") == BOTH


# R33 rule 7: a cover block backs party.between

COVER = [
    "SERVICE AGREEMENT",
    "BETWEEN",
    "Acme Holdings Limited",
    "AND",
    "Beta Foods plc",
    "It is agreed as follows.",
]
COVER_PARTIES = ("Acme Holdings Limited", "Beta Foods plc")


@pytest.mark.parametrize(
    "lines",
    [
        COVER,
        ["SERVICE AGREEMENT", "Acme Holdings Limited", "and", "Beta Foods plc", "It is agreed as follows."],
        [
            "SERVICE AGREEMENT",
            "AMONG:",
            "Acme Holdings Limited",
            "AMONGST",
            "Beta Foods plc",
            "It is agreed.",
        ],
        ["SERVICE AGREEMENT", "between", "Acme Holdings Limited", "And:", "Beta Foods plc", "It is agreed."],
        # "BETWEEN:" alone backs the first name: no "and" line follows it
        [
            "SERVICE AGREEMENT",
            "BETWEEN:",
            "Acme Holdings Limited",
            "of 1 High Street, London",
            "AND:",
            "Beta Foods plc",
            "It is agreed.",
        ],
        # an "and" line in any case, a colon allowed, is all that backs the first name
        ["SERVICE AGREEMENT", "Acme Holdings Limited", "AND", "Beta Foods plc", "It is agreed."],
        ["SERVICE AGREEMENT", "Acme Holdings Limited", "AND:", "Beta Foods plc", "It is agreed."],
    ],
)
def test_a_name_on_the_line_after_a_link_line_or_before_an_and_line_is_a_party(lines):  # R33 rule 7
    text = "\n\n".join(lines) + EXECUTED
    assert parties_of(text, *COVER_PARTIES) == [(name, "party.between") for name in COVER_PARTIES]


def test_a_cover_block_name_is_the_whole_line_and_holds_no_capitalised_stop():  # R33 rule 7
    # a stop word is compared without a comma on it
    for trust in ("THE TRUST ADVISORS TO THE SELLER", "THE TRUST ADVISORS TO, THE SELLER"):
        lines = [*COVER[:2], trust, *COVER[3:]]
        names = named("\n\n".join(lines) + EXECUTED, Reply((), (trust, "Beta Foods plc")))
        assert party_pairs(names) == [("Beta Foods plc", "party.between")] and proposed(names) == [trust]
    lines = [*COVER[:2], "Acme Holdings Limited, a company", *COVER[3:]]
    names = named("\n\n".join(lines) + EXECUTED, Reply((), COVER_PARTIES))
    assert party_pairs(names) == [("Beta Foods plc", "party.between")]
    assert proposed(names) == ["Acme Holdings Limited"]


@pytest.mark.parametrize(
    "lines, parties",
    [
        # a link line is one word: a line that only starts with a link word links nothing
        (["SERVICE AGREEMENT", "And copied to", "Acme Registrars Limited", "It is agreed as follows."], ()),
        (
            [
                "SERVICE AGREEMENT",
                "BETWEEN:",
                "Beta Foods plc",
                "AND WHEREAS",
                "Acme Registrars Limited",
                "It is agreed.",
            ],
            ("Beta Foods plc",),
        ),
        # ... and so is an "and" line: a line that only starts with "and" is none
        (
            [
                "SERVICE AGREEMENT",
                "Acme Registrars Limited",
                "and its Affiliates listed in Schedule 1",
                "It is agreed as follows.",
            ],
            (),
        ),
        # the line after a name must be an "and" line: "BETWEEN" there opens the list of the parties
        (
            [
                "SHAREHOLDERS' AGREEMENT",
                "relating to",
                "Acme Registrars Limited",
                "BETWEEN",
                "Beta Foods plc",
                "AND",
                "Gamma Trading Ltd",
                "It is agreed.",
            ],
            ("Beta Foods plc", "Gamma Trading Ltd"),
        ),
    ],
)
def test_a_cover_block_needs_a_one_word_link_line_before_the_name_or_an_and_line_after_it(lines, parties):
    # R33 rule 7
    names = named("\n\n".join(lines) + EXECUTED, Reply((), ("Acme Registrars Limited", *parties)))
    assert party_pairs(names) == [(name, "party.between") for name in parties]
    assert proposed(names) == ["Acme Registrars Limited"]


def test_a_lower_case_stop_word_keeps_a_cover_block_or_labelled_name():  # R33 rules 7 and 8
    # only a capitalised stop word ("TO", "ON", "BY") runs two phrases together
    name = "Made to Measure Ltd"
    lines = ["SERVICE AGREEMENT", "BETWEEN", name, "AND", "Beta Foods plc", "It is agreed."]
    assert parties_of("\n\n".join(lines) + EXECUTED, name) == [(name, "party.between")]
    lines = ["Cooperation Agreement", f"Party A: {name}", "Party B: Beta Foods plc"]
    assert parties_of("\n\n".join(lines) + EXECUTED, name) == [(name, "party.between")]


def test_a_cover_block_backs_only_in_a_document_that_makes_parties():  # R33 rules 1 and 7
    names = named("\n\n".join(COVER), Reply((), COVER_PARTIES))
    assert names.parties == [] and proposed(names) == list(COVER_PARTIES)


# R33 rule 8: a party label backs party.between

LABELS = [
    "Cooperation Agreement",
    "Party A: Shanghai Alpha Technology Co., Ltd.",
    "PARTY B : Beijing Beta Trading Co., Ltd.",
    "Party 1：Gamma Ltd",
]
LABELLED = ("Shanghai Alpha Technology Co., Ltd.", "Beijing Beta Trading Co., Ltd.", "Gamma Ltd")


def test_a_name_after_a_party_label_on_an_opening_line_is_a_party():  # R33 rule 8
    text = "\n\n".join(LABELS) + EXECUTED
    assert parties_of(text, *LABELLED) == [(name, "party.between") for name in LABELLED]


def test_a_party_label_is_no_naming_signal():  # R33 rule 8
    text = "\n\n".join(["Memo", *LABELS[1:]]) + EXECUTED
    names = named(text, Reply((), LABELLED))
    assert names.parties == [] and proposed(names) == list(LABELLED)


@pytest.mark.parametrize(
    "lines",
    [
        # the label must start the line
        [
            "Cooperation Agreement",
            "Contact person of Party A: Zhang Wei",
            "Party B: Beijing Beta Trading Co., Ltd.",
        ],
        # ... and the line must be one of the opening
        [
            "Cooperation Agreement",
            "Party B: Beijing Beta Trading Co., Ltd.",
            BODY,
            FILL,
            "IN WITNESS WHEREOF the parties have signed this Agreement.",
            "Party A: Zhang Wei",
            "By: ____________",
        ],
    ],
)
def test_a_party_label_backs_a_name_only_at_the_start_of_an_opening_line(lines):  # R33 rule 8
    names = named("\n\n".join(lines) + EXECUTED, Reply((), ("Zhang Wei", "Beijing Beta Trading Co., Ltd.")))
    assert party_pairs(names) == [("Beijing Beta Trading Co., Ltd.", "party.between")]
    assert proposed(names) == ["Zhang Wei"]


@pytest.mark.parametrize(
    "line, name",
    [
        # all the text before the name is the label: a name after a second label on the line is none
        ("Party A: Shanghai Alpha Technology Co., Ltd. Contact: Zhang Wei", "Zhang Wei"),
        # the label is one letter or digit
        ("Party Address: Gamma Tower Ltd", "Gamma Tower Ltd"),
        ("Party One: Gamma Tower Ltd", "Gamma Tower Ltd"),
        # ... and a colon: a sentence that starts "Party B" is no label
        ("Party B Gamma Logistics Ltd shall carry the goods.", "Gamma Logistics Ltd"),
    ],
)
def test_a_party_label_is_one_letter_or_digit_and_a_colon_and_all_the_text_before_the_name(line, name):
    # R33 rule 8
    lines = ["Cooperation Agreement", "Party B: Beijing Beta Trading Co., Ltd.", line]
    names = named("\n\n".join(lines) + EXECUTED, Reply((), ("Beijing Beta Trading Co., Ltd.", name)))
    assert party_pairs(names) == [("Beijing Beta Trading Co., Ltd.", "party.between")]
    assert proposed(names) == [name]


def test_a_labelled_name_is_whole_and_holds_no_capitalised_stop():  # R33 rule 8
    lines = ["Cooperation Agreement", "Party A: ACME TO BETA LTD", "Party B: Acme Ltd Shanghai Branch Office"]
    names = named("\n\n".join(lines) + EXECUTED, Reply((), ("ACME TO BETA LTD", "Acme Ltd")))
    assert names.parties == [] and proposed(names) == ["ACME TO BETA LTD", "Acme Ltd"]


# R33 rule 9: a descriptor definition backs party.definition


@pytest.mark.parametrize(
    "line, parties",
    [
        (
            'Acme Ltd, a Delaware corporation ("Licensor"), and Beta Corp, a company registered in England (the '
            '"Licensee"), agree as follows.',
            ("Acme Ltd", "Beta Corp"),
        ),
        ("This licence is granted by Acme Ltd hereinafter called the Licensor.", ("Acme Ltd",)),
        ("This licence is granted by the Acme Ltd, hereinafter the Licensor.", ("Acme Ltd",)),
        # "by" in any case
        ("THIS LICENCE IS GRANTED BY Acme Ltd hereinafter called the Licensor.", ("Acme Ltd",)),
        # a descriptor may end at "hereinafter"
        (
            "This licence is granted by Acme Ltd, a company registered in England, hereinafter the Licensor.",
            ("Acme Ltd",),
        ),
        ("Acme Ltd (hereinafter referred to as Party A) and Beta Corp agree.", ("Acme Ltd",)),
        ('Acme Ltd, an English company (hereinafter "Licensor") agrees.', ("Acme Ltd",)),
        ('(1) Acme Ltd, a company ("Licensor") agrees.', ("Acme Ltd",)),
    ],
)
def test_a_name_at_an_entry_edge_followed_by_its_own_role_definition_is_a_party(line, parties):  # R33 rule 9
    text = f"LICENSE AGREEMENT\n\n{line}{EXECUTED}"
    assert parties_of(text, *parties) == [(name, "party.definition") for name in parties]


@pytest.mark.parametrize(
    "line",
    [
        'Acme Ltd, a company; registered ("Licensor") agrees.',  # a ";" in the descriptor
        'Acme Ltd, a company. It is registered ("Licensor") agrees.',  # a sentence end
        "Acme Ltd, a " + "very " * 50 + 'large company ("Licensor") agrees.',  # longer than DESCRIPTOR_CHARS
        'Acme Ltd, the company ("Licensor") agrees.',  # no "a" or "an"
        'The goods of Acme Ltd, a company ("Licensor") are sold.',  # no entry edge
        'Acme Ltd, a company (formerly Acme plc) ("Licensor") agrees.',  # a bracket that holds no role term
        # "hereinafter" is a whole word, alone and in a bracket
        "This licence is granted by Acme Ltd hereinafterwards called the Licensor.",
        "Acme Ltd, a company (hereinafterwards Licensor) agrees.",
    ],
)
def test_a_descriptor_definition_needs_its_whole_shape(line):  # R33 rule 9
    names = named(f"LICENSE AGREEMENT\n\n{line}{EXECUTED}", Reply((), ("Acme Ltd",)))
    assert names.parties == [] and proposed(names) == ["Acme Ltd"]


@pytest.mark.parametrize(
    "bracket",
    [
        '("Licensor")',
        "(“Licensor”)",  # a curly double quote, as many CUAD PDFs write a definition
        "('Licensor')",
        "(‘Licensor’)",
        '(the "Licensor")',
        '(The "Licensor")',  # any case
        '(THE "Licensor")',
        '( "Licensor")',  # a space after the bracket
        '(hereinafter "Licensor")',
        '(HEREINAFTER "Licensor")',
        "(hereinafter referred to as the Licensor)",
    ],
)
def test_a_role_bracket_holds_a_quote_in_any_spelling_or_hereinafter_in_any_case(bracket):  # R33 rule 9
    text = f"LICENSE AGREEMENT\n\nAcme Ltd, a company {bracket} agrees.{EXECUTED}"
    assert parties_of(text, "Acme Ltd") == [("Acme Ltd", "party.definition")]


# a descriptor of a UK company, cut to the length a case needs (no ";" and no sentence end in it)
REGISTERED = (
    "a company incorporated and registered in England and Wales with company number 01234567 whose registered "
    "office is at Unit 4, Riverside Business Park, Long Lane, Kingston upon Thames, Surrey, KT1 2AB, United "
    "Kingdom, and its successors and permitted assigns "
) * 2


@pytest.mark.parametrize("size, backed", [(240, True), (250, True), (251, False)])
def test_a_descriptor_is_at_most_250_characters_and_its_role_bracket_still_fits_after_it(size, backed):
    # R33 rule 9: the descriptor is everything between ", " and the bracket; the text after the name is read 40
    # characters past the longest descriptor, so the bracket and its quote still fit after a 250-character one
    descriptor = REGISTERED[: size - 1] + " "
    assert len(descriptor) == size and ";" not in descriptor and "." not in descriptor
    text = f'LICENSE AGREEMENT\n\nAcme Ltd, {descriptor}(the "Licensor") agrees.{EXECUTED}'
    names = named(text, Reply((), ("Acme Ltd",)))
    assert party_pairs(names) == ([("Acme Ltd", "party.definition")] if backed else [])


# R33 rule 10: side-by-side signature blocks back party.signature

SIDE_BY_SIDE = [
    "SERVICES AGREEMENT",
    "The parties agree as follows.",
    "ACME LTD BETA CORP",
    "By: /s/ Ann Lee By: /s/ Bo Wu",
    "Name: Ann Lee Name: Bo Wu",
]


def test_the_line_above_two_side_by_side_blocks_backs_a_party_the_reply_names_with_the_other():  # R33 rule 10
    names = named("\n\n".join(SIDE_BY_SIDE), Reply((), ("ACME LTD", "BETA CORP")))
    # "ACME LTD" runs on into "BETA CORP", so it is not whole
    assert party_pairs(names) == [("BETA CORP", "party.signature")] and proposed(names) == ["ACME LTD"]


def test_the_line_above_two_side_by_side_blocks_needs_exactly_two_reply_names():  # R33 rule 10
    names = named("\n\n".join(SIDE_BY_SIDE), Reply((), ("BETA CORP",)))
    assert names.parties == [] and proposed(names) == ["BETA CORP"]
    three = [*SIDE_BY_SIDE[:2], "ACME LTD GAMMA PLC BETA CORP", *SIDE_BY_SIDE[3:]]
    names = named("\n\n".join(three), Reply((), ("ACME LTD", "GAMMA PLC", "BETA CORP")))
    assert names.parties == []
    # a whole name with another reply name before it and more text after it is one of three
    three = [*SIDE_BY_SIDE[:2], "ACME LTD BETA CORP; GAMMA PLC", *SIDE_BY_SIDE[3:]]
    names = named("\n\n".join(three), Reply((), ("ACME LTD", "BETA CORP", "GAMMA PLC")))
    assert names.parties == []


def test_the_other_name_on_the_line_above_two_side_by_side_blocks_may_stand_after_this_one():  # R33 rule 10
    # "eBay" is no word the name scan takes, so "ACME LTD" is whole; the reply's other name stands after it
    line = [*SIDE_BY_SIDE[:2], "ACME LTD eBay Inc.", *SIDE_BY_SIDE[3:]]
    assert parties_of("\n\n".join(line), "ACME LTD", "eBay Inc.") == [
        ("ACME LTD", "party.signature"),
        ("eBay Inc.", "party.signature"),
    ]


@pytest.mark.parametrize("other", ['"ACME LTD"', "ACME LTD,", "the ACME LTD"])
def test_the_other_name_on_the_line_above_two_side_by_side_blocks_is_compared_cleaned(other):  # R33 rule 10
    names = named("\n\n".join(SIDE_BY_SIDE), Reply((), (other, "BETA CORP")))
    assert party_pairs(names) == [("BETA CORP", "party.signature")]


# R33 rule 11: a party is grounded on the text's own spelling


def test_a_party_is_grounded_on_the_texts_spelling_in_any_case_or_quote_mark():  # R33 rule 11
    text = "This Agreement is made between Acme Ltd and O’Neil Co." + EXECUTED
    names = named(text, Reply((), ("ACME LTD", "O'Neil Co")))
    assert party_pairs(names) == [("Acme Ltd", "party.between"), ("O’Neil Co", "party.between")]
    assert names.flags == []


@pytest.mark.parametrize(
    "spelling, reply",
    [
        ("O’Neil Co", "O'Neil Co"),
        ("O‘Neil Co", "O'Neil Co"),
        ("OʼNeil Co", "O'Neil Co"),
        ("O`Neil Co", "O'Neil Co"),
        ("O'Neil Co", "O’Neil Co"),
        ("Acme “Blue” Ltd", 'Acme "Blue" Ltd'),
        ("Acme ”Blue” Ltd", 'Acme "Blue" Ltd'),
        ('Acme "Blue" Ltd', "Acme “Blue” Ltd"),
    ],
)
def test_each_way_of_writing_a_quote_mark_or_apostrophe_grounds_a_party(spelling, reply):  # R33 rule 11
    text = f"This Agreement is made between {spelling} and Beta Corp." + EXECUTED
    assert parties_of(text, reply) == [(spelling, "party.between")]


def test_a_proposal_cites_the_replys_own_spelling_when_the_text_has_it():  # R33 rule 11
    # no execution block, so no rule backs the name; the text writes it in capitals first
    names = named(f"ACME LTD\n\n{PREAMBLE}", Reply((), ("Acme Ltd",)))
    assert names.parties == []
    assert [(p.text, p.line_ids) for p in names.proposed] == [("Acme Ltd", ["l1"])]


def test_a_spelling_found_in_any_case_counts_only_when_it_is_a_name():  # R33 rule 11
    text = "This Agreement is made between Beta Corp and Gamma plc. The work of acme ltd is done." + EXECUTED
    names = named(text, Reply((), ("ACME LTD",)))
    assert names.parties == [] and names.proposed == []
    assert names.flags[0].rule == "names.unquoted"


def test_the_replys_own_spelling_comes_first_and_a_spelling_is_entered_once():  # R33 rule 11
    text = f"{PREAMBLE}\n\nACME LTD\n\nBy: /s/ Ann Lee"
    assert parties_of(text, "ACME LTD") == [("ACME LTD", "party.signature")]
    assert parties_of(PREAMBLE + EXECUTED, "ACME LTD", "Acme Ltd") == [("Acme Ltd", "party.between")]
    # the reply's own spelling, backed on a flagged line, stays a proposal: the text's other spelling is not tried
    document = doc(text)
    document.pages[0].lines[1].status = "flagged"
    names = named(document, Reply((), ("ACME LTD",)))
    assert names.parties == []
    assert [(p.text, p.reason) for p in names.proposed] == [("ACME LTD", "line flagged")]


def test_an_issuer_is_not_grounded_in_another_case():  # R33 rule 11
    names = named("Notice\n\nIssued by Acme Ltd.", Reply(("ACME LTD",), ()))
    assert names.issuers == [] and names.proposed == []


@pytest.mark.parametrize(
    "letterhead, party",
    [("ACME LTD", "Acme Ltd"), ("O’NEIL HOLDINGS LTD", "O'Neil Holdings Ltd"), ("O'Neil Ltd", "O’Neil Ltd")],
)
def test_a_party_of_the_contract_in_another_case_is_not_its_issuer_by_its_letterhead(letterhead, party):
    # R33 rule 11, R18 f: names are compared in any letter case and quote-mark spelling
    names = named(
        f'{letterhead}\n\n{party} (the "Supplier") shall supply the goods.', Reply((letterhead,), ())
    )
    assert names.issuers == []
    assert [(p.role, p.text, p.reason) for p in names.proposed] == [
        ("issuer", letterhead, "a party of this contract")
    ]


def test_the_signatory_test_tries_the_replys_own_spelling_first():  # R33 rule 11, R18 e
    signed = "\n\nACME LTD\n\nBy: /s/ Ann Lee\n\nBy: JOHN SMITH"
    # the text holds the reply's spelling, which signs nothing: the caps spelling that signs is not asked
    text = "This Agreement is made between Acme Ltd and John Smith." + EXECUTED + signed
    assert parties_of(text, "John Smith") == [("John Smith", "party.between")]
    # the text holds only the caps spelling, which signs for a party: it is a signatory, never a party
    text = "SERVICES AGREEMENT\n\nThis Agreement is made between ACME LTD and JOHN SMITH." + EXECUTED + signed
    names = named(text, Reply((), ("John Smith",)))
    assert names.parties == []
    assert [(p.text, p.reason) for p in names.proposed] == [("JOHN SMITH", "signs for a party")]


# R33 rule 12: a person who acts for a party is no party


@pytest.mark.parametrize(
    "sentence, person, party",
    [
        (
            "between Acme Ltd, represented by its director, John Smith, and Beta Corp.",
            "John Smith",
            "Beta Corp",
        ),
        # each cue before the person, who stands at a list edge (after ","), so party.between would back them
        ("between Acme Ltd, acting through the agent, Jane Roe, and Beta Corp.", "Jane Roe", "Beta Corp"),
        ("between Acme SA, in the person of its manager, Jane Roe, and Beta Corp.", "Jane Roe", "Beta Corp"),
        ("between Acme Ltd, through its director, Jane Roe, and Beta Corp.", "Jane Roe", "Beta Corp"),
        ("between Acme LP, by its general partner, Gamma LLC, and Beta Corp.", "Gamma LLC", "Beta Corp"),
        ("between Acme Ltd, its legal representative, Jane Roe, and Beta Corp.", "Jane Roe", "Beta Corp"),
        (
            "between Acme Ltd, its authorised representative, Jane Roe, and Beta Corp.",
            "Jane Roe",
            "Beta Corp",
        ),
        (
            "between Acme Ltd, its authorized representative, Jane Roe, and Beta Corp.",
            "Jane Roe",
            "Beta Corp",
        ),
        # ... and each shape after them: up to two words between an article and the title
        (
            "between Jane Roe, the senior managing director of Acme Ltd, and Beta Corp.",
            "Jane Roe",
            "Beta Corp",
        ),
        (
            "between Raj Kumar, Managing Director of Kumar Textiles Ltd, and Beta Corp.",
            "Raj Kumar",
            "Beta Corp",
        ),
        ("between Jane Roe, chief executive officer of Acme Ltd, and Beta Corp.", "Jane Roe", "Beta Corp"),
        ("between Jane Roe, the President for Acme Ltd, and Beta Corp.", "Jane Roe", "Beta Corp"),
        (
            "between Peter Grant, acting on behalf of Grant Media LLC, and Beta Corp.",
            "Peter Grant",
            "Beta Corp",
        ),
        ("between Gamma plc, for and on behalf of Grant Media LLC, and Beta Corp.", "Gamma plc", "Beta Corp"),
        ("between Gamma plc, acting for Grant Media LLC, and Beta Corp.", "Gamma plc", "Beta Corp"),
    ],
)
def test_a_person_who_acts_for_a_party_is_no_party(sentence, person, party):  # R33 rule 12
    text = f"This Agreement is made {sentence}{EXECUTED}"
    names = named(text, Reply((), (person, party)))
    assert party_pairs(names) == [(party, "party.between")] and proposed(names) == [person]


@pytest.mark.parametrize(
    "title",
    [
        "Director",
        "President",
        "Chairman",
        "Chairwoman",
        "Chairperson",
        "Secretary",
        "Treasurer",
        "CEO",
        "CFO",
        "COO",
        "Chief Operating Officer",
    ],
)
def test_each_title_after_a_person_makes_them_no_party(title):  # R33 rule 12
    text = f"This Agreement is made between Jane Roe, {title} of Acme Ltd, and Beta Corp.{EXECUTED}"
    names = named(text, Reply((), ("Jane Roe", "Beta Corp")))
    assert party_pairs(names) == [("Beta Corp", "party.between")] and proposed(names) == ["Jane Roe"]


def test_a_title_more_than_two_words_after_an_article_makes_no_representative():  # R33 rule 12
    text = "This Agreement is made between Acme Ltd, a company whose sales director for Europe signs below, and Beta "
    assert parties_of(text + "Corp." + EXECUTED, "Acme Ltd", "Beta Corp") == BOTH


@pytest.mark.parametrize(
    "word, backer",
    [("between", "party.between"), ("among", "party.definition"), ("amongst", "party.definition")],
)
def test_a_representative_cue_before_the_list_word_is_out_of_reach(word, backer):  # R33 rule 12
    text = (
        f"LICENSE AGREEMENT\n\nThis Agreement, executed by its parties on 1 May 2020, is made {word} Acme Ltd, a "
        f'Delaware corporation ("Licensor"), and Beta Corp.{EXECUTED}'
    )
    assert parties_of(text, "Acme Ltd") == [("Acme Ltd", backer)]


def test_a_representative_cue_before_a_semicolon_does_not_reach_the_next_name():  # R33 rule 12
    text = "LICENSE AGREEMENT\n\nAcme Ltd, acting by its agent; Beta Corp, a Delaware corporation, hereinafter the "
    assert parties_of(text + "Licensee" + EXECUTED, "Beta Corp") == [("Beta Corp", "party.definition")]


def test_a_representative_cue_reaches_back_to_the_last_list_joint_however_far():  # R33 rule 12
    from ragnaroq.semantic.names import _representative

    office = (
        "the officer named for the purpose in the register of officers kept at its registered office in London under "
        "the articles of association adopted at the general meeting of its members held in the year two thousand twenty"
    )
    assert len(office) > 200
    text = f"This Agreement is made between Acme Ltd, represented by {office}, John Smith, and Beta Corp.{EXECUTED}"
    names = named(text, Reply((), ("Acme Ltd", "John Smith", "Beta Corp")))
    assert party_pairs(names) == [("Acme Ltd", "party.between"), ("Beta Corp", "party.between")]
    assert proposed(names) == ["John Smith"]
    # no window cuts a word short into a cue: "Abby its" holds no "by its"
    text = "Gift of Ms. Abby its " + "w" * 192 + " Acme Ltd"
    assert not _representative(text, text.index("Acme"), len(text))


def test_a_representative_cue_reaches_back_only_to_the_last_list_joint():  # R33 rule 12
    text = (
        "This Agreement is made between Acme Ltd, represented by its director, John Smith, and Beta GmbH, "
        'represented by Anna Weber (the "Distributor").' + EXECUTED
    )
    names = named(text, Reply((), ("Acme Ltd", "John Smith", "Beta GmbH", "Anna Weber")))
    assert party_pairs(names) == [("Acme Ltd", "party.between"), ("Beta GmbH", "party.between")]
    assert proposed(names) == ["John Smith", "Anna Weber"]


# R33 rule 13, widened by R34: a name directly after "of", or "of" and one article, is tied to another body and
# is no party


@pytest.mark.parametrize(
    "sentence",
    [
        'This Agreement is made between Acme Ltd and Beta Inc, a wholly owned subsidiary of Gamma plc ("Gamma").',
        'This Agreement is made between Acme Ltd and Beta Inc. The sole shareholder of Gamma plc ("Gamma") agrees.',
        'This Agreement is made between Acme Ltd and Beta Inc. The Licensee of Gamma plc ("Gamma") agrees.',
        # a bracket before the word before "of"
        'This Agreement is made between Acme Ltd and Beta Inc (Subsidiary of Gamma plc ("Gamma")).',
    ],
)
def test_a_company_defined_after_a_relation_word_and_of_is_no_party(sentence):  # R33 rule 13
    names = named(sentence + EXECUTED, Reply((), ("Gamma plc",)))
    assert names.parties == [] and proposed(names) == ["Gamma plc"]


@pytest.mark.parametrize(
    "sentence, name",
    [
        # a person's descriptor that names a group: the definition's name scan stops at "member of the" and
        # takes the group
        (
            'This Agreement is made between Acme Ltd ("Acme") and Mr. Paul Grant, in his individual capacity and as '
            'a member of the Kestrel Group (the "Kestrel Designee").',
            "Kestrel Group",
        ),
        (
            "This Agreement is made between Acme Ltd and Beta Inc, a wholly owned subsidiary of the Gamma Holdings "
            'plc ("Gamma").',
            "Gamma Holdings plc",
        ),
        (
            'This Agreement is made between Beta Inc and Delta Ltd, a shareholder of the Acme Ltd ("Acme").',
            "Acme Ltd",
        ),
        # the three ties the corrective round of R33 left open as a known limit
        (
            'This Agreement is made between Acme Ltd ("Supplier") and Beta Inc, a subsidiary of the Delta Ltd '
            '("Delta").',
            "Delta Ltd",
        ),
        (
            "This Agreement is made between Acme Ltd and Beta Inc, a wholly owned subsidiary of the Gamma Group plc "
            '("Gamma").',
            "Gamma Group plc",
        ),
        (
            "This Agreement is made between Acme Ltd and Beta Inc. Beta Inc is an affiliate of the Gamma Holdings Inc. "
            '("Gamma").',
            "Gamma Holdings Inc.",
        ),
        # a word before "of" that is no relation word
        (
            'This Agreement is made between Acme Ltd and Beta Inc. The goods of Gamma plc ("Gamma") are sold.',
            "Gamma plc",
        ),
        (
            'This Agreement is made between Acme Ltd and Beta Inc. The goods of the Gamma plc ("Gamma") are sold.',
            "Gamma plc",
        ),
        # "of a" and "of an"
        (
            'This Agreement is made between Acme Ltd and Beta Inc, a branch of a Delta Bank plc ("Delta").',
            "Delta Bank plc",
        ),
        (
            'This Agreement is made between Acme Ltd and Beta Inc, a unit of an Omega Group plc ("Omega").',
            "Omega Group plc",
        ),
    ],
)
def test_a_role_definition_directly_after_of_or_of_and_an_article_backs_no_party(sentence, name):  # R34
    names = named(sentence + EXECUTED, Reply((), (name,)))
    assert names.parties == [] and proposed(names) == [name]


@pytest.mark.parametrize("article", ["", "the ", "The ", "THE ", "a ", "A ", "an ", "An ", "AN "])
@pytest.mark.parametrize("of", ["of", "Of", "OF"])
def test_the_tie_reads_of_and_its_article_in_any_case(of, article):  # R34
    from ragnaroq.semantic.names import _related

    # the definition's name scan takes a capitalised "Of", "The" or "A" into the name, so only this test reaches
    # these spellings
    text = f"the goods {of} {article}Gamma plc"
    assert _related(text, text.index("Gamma"))


@pytest.mark.parametrize(
    "text",
    [
        "the goods thereof Gamma plc",  # "of" as a whole word
        "the goods offered Gamma plc",
        "the goods of the the Gamma plc",  # one article only
        "the goods of its Gamma plc",  # an article, not another word
        "the goods sold to the Gamma plc",  # an article after another word
        "the Gamma plc",  # an article alone
        "of Delta and Gamma plc",  # "of" before other words ahead of the name
        "Gamma plc",
        # the words are compared with any punctuation attached: "of:", "of," and "(a)" are not "of" or "a"
        "the goods of: Gamma plc",
        "the goods of, Gamma plc",
        "the goods of (a) Gamma plc",
    ],
)
def test_a_name_not_directly_after_of_and_one_article_is_no_tie(text):  # R34
    from ragnaroq.semantic.names import _related

    assert not _related(text, text.index("Gamma"))


@pytest.mark.parametrize(
    "text, name",
    [
        # "of" inside the defined name
        (
            'LICENSE AGREEMENT\n\nBank of America, N.A. (the "Bank") lends the fee to Acme Ltd.',
            "Bank of America, N.A.",
        ),
        (
            'LICENSE AGREEMENT\n\nThe fee is lent to Acme Ltd by the Government of Canada (the "Government").',
            "Government of Canada",
        ),
        # one article, after another word than "of"
        ('LICENSE AGREEMENT\n\nAcme Ltd sells the goods to the Beta Trust (the "Trust").', "Beta Trust"),
        # one article alone before the name
        ('LICENSE AGREEMENT\n\nthe Beta Trust (the "Trust") buys the goods from Acme Ltd.', "Beta Trust"),
        # a definition after "between", in a sentence that forms nothing
        (
            'LICENSE AGREEMENT\n\nThe fee is shared between Acme Ltd ("Supplier") and Beta Inc ("Buyer").',
            "Acme Ltd",
        ),
    ],
)
def test_a_role_definition_not_directly_after_of_still_backs_a_party(text, name):  # R34
    assert parties_of(text + EXECUTED, name) == [(name, "party.definition")]


@pytest.mark.parametrize(
    "sentence",
    [
        # a colon or a comma on "of": the name does not directly follow the word "of"
        'This licence is granted for the benefit of: Gamma plc (the "Licensee").',
        'This licence is held in trust for, and on behalf of, Gamma plc (the "Licensee").',
        # an enumerator "(a)" is not the article "a"
        'This licence is granted for the benefit of (a) Gamma plc (the "Licensee") and (b) Delta Ltd.',
    ],
)
def test_a_role_definition_after_of_or_an_article_with_punctuation_attached_still_backs_a_party(
    sentence,
):  # R34
    text = f"LICENSE AGREEMENT\n\n{sentence}{EXECUTED}"
    assert parties_of(text, "Gamma plc") == [("Gamma plc", "party.definition")]


def test_a_descriptor_definition_after_of_backs_no_party():  # R33 rule 9 and R34
    # rule 9's entry edge refuses a name after "of" on its own; the tie refuses it too
    text = 'This Agreement is made between Acme Ltd and Beta Inc, a unit of Gamma plc, a Delaware corporation ("Gamma").'
    names = named(text + EXECUTED, Reply((), ("Gamma plc",)))
    assert names.parties == [] and proposed(names) == ["Gamma plc"]


# R33 rule 14: a recital defines no party

RECITAL = (
    'This Agreement is made between Acme Corp. ("Servicer") and Beta Bank N.A. ("Owner").\n\nWHEREAS, Gamma '
    'Holdings Inc., a Delaware corporation ("Parent"), owns all the shares of the Servicer; and WHEREAS, the '
    'Federal Deposit Insurance Corporation ("FDIC") regulates the Owner.'
)


@pytest.mark.parametrize("word", ["WHEREAS", "Whereas", "whereas"])
def test_a_role_definition_in_a_recital_backs_no_party(word):  # R33 rule 14: "whereas" in any case
    parties = ("Gamma Holdings Inc.", "Federal Deposit Insurance Corporation")
    names = named(RECITAL.replace("WHEREAS", word) + EXECUTED, Reply((), parties))
    assert names.parties == [] and proposed(names) == list(parties)
    # the same definition outside a recital backs it
    text = RECITAL.replace("WHEREAS, the", "Under it the").replace("WHEREAS, ", "") + EXECUTED
    assert parties_of(text, *parties) == [(name, "party.definition") for name in parties]


def test_a_passage_is_a_recital_only_when_whereas_is_its_first_word():  # R33 rule 14
    text = 'LICENSE AGREEMENT\n\nAcme Ltd ("Licensor") grants Beta Inc ("Licensee") a licence, whereas the fee is due '
    assert parties_of(text + "later." + EXECUTED, "Acme Ltd", "Beta Inc") == [
        ("Acme Ltd", "party.definition"),
        ("Beta Inc", "party.definition"),
    ]


# a role definition whose term names a document defines that document, not a party role


def paragraphs_document(*paragraphs):
    """One line for each string, the lines of each list one PDF paragraph."""
    texts = [text for paragraph in paragraphs for text in paragraph]
    document = md_document("\n\n".join(texts))
    numbers = [number for number, paragraph in enumerate(paragraphs) for _ in paragraph]
    for line, number in zip(document.pages[0].lines, numbers, strict=True):
        line.paragraph = number
    return document


# the lines of a real remarketing agreement as its PDF sets them: the bracket after "Lehman Brothers Inc."
# names the earlier agreement it made with the company, while Barclays, a party, is defined two lines on
REMARKETING = [
    "The remarketing (the “Remarketing”) of the Preferred Securities is provided for in the Trust "
    "Agreement and in an agreement dated December 18,",
    "2001 between the Company and Lehman Brothers Inc. (the “Original Remarketing Agreement”), and if "
    "the Debentures have been distributed to",
    "the holders of the Preferred Securities in exchange for such Preferred Securities, pursuant to the "
    "Trust Agreement and the Indenture. From the date",
    "hereof, Barclays Capital Inc. (“Barclays”) hereby agrees to be bound by the Original Remarketing "
    "Agreement as amended hereby.",
]
REMARKETING_TITLE = ["AMENDED AND RESTATED REMARKETING AGREEMENT"]


def test_a_definition_whose_term_names_a_document_backs_no_party():
    document = paragraphs_document(REMARKETING_TITLE, REMARKETING, [EXECUTED.strip()])
    names = named(document, Reply((), ("Lehman Brothers Inc.", "Barclays Capital Inc.")))
    assert party_pairs(names) == [("Barclays Capital Inc.", "party.definition")]
    assert proposed(names) == ["Lehman Brothers Inc."]


@pytest.mark.parametrize(
    "term",
    [
        "Supply Agreement",
        "SUPPLY AGREEMENT",
        "the Supply Agreements",
        "Master Lease",
        "Escrow Contract",
        "Amendment",
        "Agreement.",
        "Trust Indenture",
        "Promissory Notes",
        "Stock Option Plan",
        "Global Certificate",
        "Prospectus",
    ],
)
def test_a_term_whose_last_word_is_a_document_word_backs_no_party(term):
    text = (
        "LICENSE AGREEMENT\n\nAcme Ltd licenses the marks under an agreement between it and Gamma plc "
        f'(the "{term}").'
    )
    names = named(text + EXECUTED, Reply((), ("Gamma plc",)))
    assert names.parties == [] and proposed(names) == ["Gamma plc"]
    # "hereinafter" opens the same definition
    text = text.replace('(the "', '(hereinafter "the ')
    names = named(text + EXECUTED, Reply((), ("Gamma plc",)))
    assert names.parties == [] and proposed(names) == ["Gamma plc"]


@pytest.mark.parametrize(
    "bracket",
    [
        '(the "Seller")',
        '(the "Company")',
        '("Licensee")',
        '(hereinafter "the Buyer")',
        # a document word that only qualifies the role
        '(the "Contract Manufacturer")',
        '(the "Lease Guarantor")',
        '(the "Agreement Parties")',
        # a document word that is no contract word: a real contract defines a notice it sends a party
        '(the "Rights Notice")',
    ],
)
def test_a_term_that_names_a_role_still_backs_a_party(bracket):
    text = f"LICENSE AGREEMENT\n\nAcme Ltd licenses the marks to Gamma plc {bracket}."
    assert parties_of(text + EXECUTED, "Gamma plc") == [("Gamma plc", "party.definition")]


def test_a_document_bracket_after_a_hereinafter_definition_does_not_count():
    # "hereinafter" defines the role; the bracket after it defines another document
    text = (
        "LICENSE AGREEMENT\n\nGamma plc, hereinafter the Licensee, holds the marks under a licence (the "
        '"Head Licence").'
    )
    assert parties_of(text + EXECUTED, "Gamma plc") == [("Gamma plc", "party.definition")]


# a role definition after "to" whose bracket is followed by "pursuant to" another document defines the parties
# of an earlier deal, not this document's

# the opening of the same agreement: the company and the trust are its parties; the underwriters bought from
# them under the earlier underwriting agreement
UNDERWRITING = [
    "Reinsurance Group of America, Incorporated, a Missouri corporation (the “Company”), and RGA "
    "Capital Trust I, a Delaware statutory business",
    "trust (the “Trust”), issued and sold to Lehman Brothers Inc. and Banc of America Securities LLC "
    "(the “Underwriters”) pursuant to the",
    "Underwriting Agreement, dated December 12, 2001 (the “Underwriting Agreement”), 4,500,000 Trust "
    "Preferred Income Equity Redeemable",
    "Securities.",
]


def test_a_definition_of_the_buyers_in_an_earlier_deal_backs_no_party():
    # the terms of the agreement stand between the opening and the execution block, as in the real one
    terms = [[f"{k}. The Remarketing Agent agrees to the terms of Section {k}."] for k in range(1, 21)]
    document = paragraphs_document(REMARKETING_TITLE, UNDERWRITING, *terms, [EXECUTED.strip()])
    company, trust = "Reinsurance Group of America, Incorporated", "RGA Capital Trust I"
    names = named(document, Reply((), (company, trust, "Banc of America Securities LLC")))
    assert party_pairs(names) == [(company, "party.definition"), (trust, "party.definition")]
    assert proposed(names) == ["Banc of America Securities LLC"]


@pytest.mark.parametrize(
    "sentence",
    [
        'Acme Ltd sold the shares to Delta Inc and Gamma plc (the "Purchasers"), pursuant to a Sale Deed.',
        'Acme Ltd sold the shares to Delta Inc, Omega LLC and Gamma plc (the "Purchasers") pursuant to an '
        "Old Deed.",
        'Acme Ltd sold the shares to Delta Inc, Gamma plc (the "Initial Purchasers") pursuant to the Old Deed.',
        'Acme Ltd sold the shares to the Delta Inc and the Gamma plc (the "Purchasers") PURSUANT TO THE Purchase '
        "Agreement.",
        # a capitalised "to" and "and" end and join the list as the lower-case words do
        'Acme Ltd sold the shares To Delta Inc AND Gamma plc (the "Purchasers") pursuant to the Old Deed.',
        'Acme Ltd sold the shares TO Delta Inc And Gamma plc (the "Purchasers") pursuant to the Old Deed.',
        # a "hereby" in an earlier sentence is not in the clause
        'Acme Ltd hereby agrees. Acme Ltd sold the shares to Delta Inc and Gamma plc (the "Purchasers") '
        "pursuant to the Old Deed.",
    ],
)
def test_a_list_after_to_defined_before_pursuant_to_another_document_backs_no_party(sentence):
    names = named(f"LICENSE AGREEMENT\n\n{sentence}{EXECUTED}", Reply((), ("Gamma plc",)))
    assert names.parties == [] and proposed(names) == ["Gamma plc"]


@pytest.mark.parametrize(
    "sentence, parties",
    [
        # ordinary preambles
        (
            'This Agreement, dated as of March 1, 2020, is made between Acme Inc. (the "Seller") and Beta '
            'LLC (the "Buyer").',
            ("Acme Inc.", "Beta LLC"),
        ),
        (
            'This Amendment, dated as of March 1, 2020, is made between Acme Inc. (the "Seller") and Beta '
            'LLC (the "Buyer") pursuant to the Supply Agreement dated January 1, 2019 between them.',
            ("Acme Inc.", "Beta LLC"),
        ),
        (
            'Pursuant to the Supply Agreement, Acme Inc. (the "Seller") and Beta LLC (the "Buyer") amend it '
            "as follows.",
            ("Acme Inc.", "Beta LLC"),
        ),
        # "to" before the name, but no other document after it: two real contracts define a party so
        (
            'The Company shall provide notice to Gamma plc (the "Rights Notice") no less than ten days '
            "before.",
            ("Gamma plc",),
        ),
        (
            'The services are provided by Acme LLC ("Contractor") to Beta Power Generation ("Company") as '
            "follows.",
            ("Acme LLC", "Beta Power Generation"),
        ),
        # "pursuant to" this document, or to the terms of a document
        ('Acme Ltd sells the goods to Gamma plc (the "Buyer") pursuant to this Agreement.', ("Gamma plc",)),
        ('Acme Ltd sells the goods to Gamma plc (the "Buyer") pursuant to the terms below.', ("Gamma plc",)),
        # "pursuant to" further on, not directly after the bracket
        (
            'Acme Ltd sells the goods to Gamma plc (the "Buyer") at the price set pursuant to the Price '
            "List.",
            ("Gamma plc",),
        ),
        # a single name after "to": a document made under an earlier one names its own party so
        (
            'Acme Ltd sold the shares to Gamma plc (the "Purchaser") pursuant to the Share Purchase Agreement.',
            ("Gamma plc",),
        ),
        (
            'Acme Ltd (the "Assignor") hereby assigns to Gamma plc (the "Assignee") pursuant to the Asset '
            "Purchase Agreement dated 1 March 2020 all of its rights in the Marks.",
            ("Acme Ltd", "Gamma plc"),
        ),
        (
            'This Statement of Work is issued by Acme Ltd (the "Supplier") to Gamma plc (the "Customer") '
            "pursuant to the Master Services Agreement dated 1 January 2020 between Acme Ltd and Gamma plc.",
            ("Acme Ltd", "Gamma plc"),
        ),
        (
            'The Company hereby grants to Jane Doe (the "Optionee") pursuant to the 2015 Stock Incentive Plan '
            "an option.",
            ("Jane Doe",),
        ),
        (
            'This Warrant is issued to Acme Capital LLC (the "Holder") pursuant to the Securities Purchase '
            "Agreement.",
            ("Acme Capital LLC",),
        ),
        (
            'Acme Ltd hereby pledges to Beta Bank plc (the "Secured Party") pursuant to the Credit Agreement '
            "the shares.",
            ("Beta Bank plc",),
        ),
        # a list after "to" whose term is no plural: the parties of this document
        (
            'Acme Ltd sold the shares to Delta Inc and Gamma plc (the "Purchaser Group") pursuant to the Old '
            "Deed.",
            ("Gamma plc",),
        ),
        # a single name after "to" whose own text holds a comma before a company suffix
        (
            'Acme Ltd sold the shares to Gamma Group of America, Incorporated (the "Purchasers") pursuant to '
            "the Old Deed.",
            ("Gamma Group of America, Incorporated",),
        ),
        # a list after "to" and a plural term, but "pursuant to" a word with no capital: no other document
        (
            'Acme Ltd sold the shares to Delta Inc and Gamma plc (the "Purchasers") pursuant to the terms below.',
            ("Gamma plc",),
        ),
        # a list after "to" made by this document ("hereby"): its own parties
        (
            'Acme Ltd hereby assigns to Delta Inc and Gamma plc (the "Assignees") pursuant to the Asset '
            "Purchase Agreement all of its rights.",
            ("Gamma plc",),
        ),
        # ... however far back in the clause "hereby" stands
        (
            'Acme Corporation (the "Assignor") hereby irrevocably and unconditionally sells, assigns, transfers, '
            "conveys, grants, sets over and delivers, without recourse, representation or warranty of any kind, "
            "express or implied, to Alpha Capital Partners LLC and Beta Investment Holdings LP (the "
            '"Assignees") pursuant to the Asset Purchase Agreement all of its rights.',
            ("Acme Corporation", "Beta Investment Holdings LP"),
        ),
        (
            "Acme Ltd hereby sells, assigns, transfers and conveys, free and clear of all liens, charges, "
            "security interests, options, claims and encumbrances of any kind whatsoever, all of its right, "
            'title and interest in the shares to Delta Inc and Gamma plc (the "Purchasers") pursuant to the '
            "Share Purchase Agreement.",
            ("Gamma plc",),
        ),
    ],
)
def test_a_definition_that_is_no_earlier_deal_still_backs_its_party(sentence, parties):
    text = f"LICENSE AGREEMENT\n\n{sentence}{EXECUTED}"
    pairs = parties_of(text, *parties)
    assert [name for name, _ in pairs] == list(parties)


def test_a_word_cut_by_the_start_of_the_list_walk_is_no_to():
    # "into" stands so that the walk's 200 characters start inside it: its "to" is no "to" before the list
    lister = (
        "Alpha Capital LLC, Beta Holdings LLC, Delta Ventures LP, Epsilon Fund LP, Zeta Partners LLC, Eta "
        "Capital Inc, Iota Investments LLC, Kappa Partners LP, Lambda Equity Fund LP, Theta Partners LLC and "
    )
    sentence = (
        f'The Company has entered into {lister}Gamma plc (the "Purchasers") pursuant to the Share Purchase '
        "Agreement."
    )
    start = sentence.index("Gamma plc")
    assert sentence[start - _WINDOW - 2 : start - _WINDOW + 3] == "into "
    text = f"LICENSE AGREEMENT\n\n{sentence}{EXECUTED}"
    assert parties_of(text, "Gamma plc") == [("Gamma plc", "party.definition")]
    # the same list after a whole "to" in the window is still refused
    names = named(text.replace("has entered into", "has sold the shares to"), Reply((), ("Gamma plc",)))
    assert names.parties == [] and proposed(names) == ["Gamma plc"]


def test_a_guarded_definition_leaves_the_other_backing_of_its_name():
    # the two guards take only party.definition: a signature block still backs the same names
    text = (
        'LICENSE AGREEMENT\n\nAcme Ltd sold the shares to Delta Inc and Gamma plc (the "Purchasers") pursuant '
        'to the Old Deed, and a licence stands between it and Eta Ltd (the "Head Licence").'
        f"{EXECUTED}\n\nFor and on behalf of Gamma plc\n\nBy: ____\n\nFor and on behalf of Eta Ltd\n\nBy: ____"
    )
    assert parties_of(text, "Gamma plc", "Eta Ltd") == [
        ("Gamma plc", "party.signature"),
        ("Eta Ltd", "party.signature"),
    ]


def test_a_document_term_after_a_descriptor_backs_no_party():
    # the descriptor branch of a role definition: 'X, a New York corporation ("Licensor")'
    text = (
        "LICENSE AGREEMENT\n\nAcme Ltd licenses the marks under an agreement between it and Gamma plc, a New "
        'York corporation (the "Original Agreement").'
    )
    names = named(text + EXECUTED, Reply((), ("Gamma plc",)))
    assert names.parties == [] and proposed(names) == ["Gamma plc"]
    text = text.replace("Original Agreement", "Licensor")
    assert parties_of(text + EXECUTED, "Gamma plc") == [("Gamma plc", "party.definition")]


# R33 rule 15: a reply name that holds a bare punctuation word is no name


@pytest.mark.parametrize(
    "name", ["Bosch Sports, LLC / Delta Gear, Inc.", "Section 2 --- Prices Ltd", "Acme [●] Ltd"]
)
def test_a_reply_name_holding_a_word_of_no_letter_or_digit_is_no_value_and_no_proposal(name):  # R33 rule 15
    text = f"This Agreement is made between Acme Media, LLC and {name} of Las Vegas." + EXECUTED
    names = named(text, Reply((), ("Acme Media, LLC", name)))
    assert party_pairs(names) == [("Acme Media, LLC", "party.between")] and names.proposed == []


@pytest.mark.parametrize(
    "name",
    [
        "Procter & Gamble Ltd",
        "Alumni - Northern Chapter Inc",
        "Acme – Beta Ltd",
        "Alumni — Northern Chapter Inc",
    ],
)
def test_a_joining_mark_keeps_a_name(name):  # R33 rule 15
    text = f"This Agreement is made between {name} and Beta Corp." + EXECUTED
    assert parties_of(text, name) == [(name, "party.between")]


# R33 rule 16: a lower-case word that holds a capital or a digit is a name word


@pytest.mark.parametrize("name", ["i3 Verticals, LLC", "iPAYMENT, INC.", "Acme eBay", "eBay Holdings Ltd"])
def test_a_mixed_word_starts_or_ends_a_name(name):  # R33 rule 16
    text = f'This Agreement is made between {name} ("Merchant") and Beta Corp ("Beta").' + EXECUTED
    assert parties_of(text, name, "Beta Corp") == [(name, "party.between"), ("Beta Corp", "party.between")]


def test_a_mixed_word_is_not_dropped_from_the_front_of_a_name_or_a_role_head():  # R33 rule 16
    from ragnaroq.semantic import names as names_module

    assert names_module._lead("iPAYMENT, INC.") == "iPAYMENT, INC."
    assert names_module._lead("and the iPAYMENT Seller") == "iPAYMENT Seller"
    assert names_module._role_head("the eBay Seller") == "the eBay Seller"
    assert names_module._role_head("and the Seller") == "the Seller"
    assert names_module._mixed("i3") and names_module._mixed("eBay") and not names_module._mixed("ebay")
    assert not names_module._mixed("Ebay") and not names_module._mixed("")


# --- R33: invented documents of every kind (the prototype's probes) --------------------------------------------

PAGE = "<<PAGE>>"


def probe_document(text):
    """Lines split by a blank line; a block `PAGE` starts a new page."""
    pages, number, k = {}, 1, 0
    for block in text.split("\n\n"):
        if block == PAGE:
            number += 1
            continue
        (line,) = doc(block).pages[0].lines
        line.id, line.page, line.order, line.paragraph = f"l{k}", number, k, k
        line.anchor = line.anchor.model_copy(update={"page": number, "box": (0, 10 * k, 100, 10 * k + 9)})
        pages.setdefault(number, []).append(line)
        k += 1
    document = doc("x")
    shell = document.pages[0]
    document.pages = [
        shell.model_copy(update={"number": n, "lines": lines}) for n, lines in sorted(pages.items())
    ]
    document.source.pages = number
    return document


def fr_document(body):
    """A per-document Federal Register page as govinfo serves it: one <pre> block."""
    from ragnaroq.config import Config
    from ragnaroq.readers import read_bytes

    data = f"<html><head><title>FR Doc</title></head><body><pre>\n{body}\n</pre></body></html>".encode()
    document = read_bytes(data, "fr.html", Config()).document
    for line in document.lines():
        line.status = "accepted"
    return document


PROBE_SIGNED = "IN WITNESS WHEREOF the parties have signed this Agreement.\n\n"
REP_DIRECTOR_OF = (
    "SERVICES AGREEMENT\n\nThis Agreement is made between John Smith, director of Acme Trading Ltd (hereinafter referred "
    'to as "Client"), and Beta Services LLC (hereinafter referred to as "Provider").'
)
REP_A_DIRECTOR = (
    'LOAN AGREEMENT\n\nThis Agreement is made between Maria Garcia, a director of Sunrise Foods Ltd (the "Borrower"), '
    'and Harbour Bank plc (the "Lender").\n\n' + PROBE_SIGNED
)
# (name, document text, builder, [(issuers, parties) replies], [(backed issuers, backed parties) per reply])
PROBES = [
    (
        "rep-director-of",
        REP_DIRECTOR_OF
        + "\n\nThe Provider shall deliver the services.\n\n"
        + PROBE_SIGNED
        + "ACME TRADING LTD\n\nBy: John Smith\n\nBETA SERVICES LLC\n\nBy: Mary Jones",
        [((), ("John Smith", "Acme Trading Ltd", "Beta Services LLC", "Mary Jones"))],
        [([], [("ACME TRADING LTD", "party.signature"), ("Beta Services LLC", "party.between")])],
    ),
    (
        "rep-a-director",
        REP_A_DIRECTOR + "SUNRISE FOODS LTD\n\nBy: Maria Garcia\n\nHARBOUR BANK PLC\n\nBy: Tom Reed",
        [((), ("Maria Garcia", "Sunrise Foods Ltd", "Harbour Bank plc"))],
        [([], [("SUNRISE FOODS LTD", "party.signature"), ("Harbour Bank plc", "party.between")])],
    ),
    (
        "rep-represented-by",
        "DISTRIBUTION AGREEMENT\n\nThis Agreement is made between Acme Ltd, represented by its director, John Smith, "
        'and Beta GmbH, represented by Anna Weber (the "Distributor").\n\n'
        + PROBE_SIGNED
        + "For and on behalf of Acme Ltd\n\nBy: John Smith\n\nFor and on behalf of Beta GmbH\n\nBy: Anna Weber",
        [((), ("Acme Ltd", "John Smith", "Beta GmbH", "Anna Weber"))],
        [([], [("Acme Ltd", "party.between"), ("Beta GmbH", "party.between")])],
    ),
    (
        "rep-acting-on-behalf",
        "CONSULTING AGREEMENT\n\nThis Agreement is made between Peter Grant, acting on behalf of Grant Media LLC, and "
        'Orbit Labs Inc. (the "Company").\n\n' + PROBE_SIGNED + "By: /s/ Peter Grant\n\nBy: /s/ Ann Lee",
        [((), ("Peter Grant", "Grant Media LLC", "Orbit Labs Inc."))],
        [([], [("Orbit Labs Inc.", "party.between")])],
    ),
    (
        "rep-director-of-unsigned",
        REP_DIRECTOR_OF
        + "\n\n"
        + PROBE_SIGNED
        + "ACME TRADING LTD\n\nBy: ____________\n\nBETA SERVICES LLC\n\nBy: ____________",
        [((), ("John Smith", "Acme Trading Ltd", "Beta Services LLC"))],
        [([], [("ACME TRADING LTD", "party.signature"), ("Beta Services LLC", "party.between")])],
    ),
    (
        "rep-a-director-unsigned",
        REP_A_DIRECTOR + "SUNRISE FOODS LTD\n\nBy: ____________\n\nHARBOUR BANK PLC\n\nBy: ____________",
        [((), ("Maria Garcia", "Sunrise Foods Ltd", "Harbour Bank plc"))],
        [([], [("SUNRISE FOODS LTD", "party.signature"), ("Harbour Bank plc", "party.between")])],
    ),
    (
        "rep-represented-by-unsigned",
        "DISTRIBUTION AGREEMENT\n\nThis Agreement is made between Acme Ltd, represented by its director, John Smith, "
        'and Beta GmbH (the "Distributor").\n\n' + PROBE_SIGNED + "By: ____________\n\nBy: ____________",
        [((), ("Acme Ltd", "John Smith", "Beta GmbH"))],
        [([], [("Acme Ltd", "party.between"), ("Beta GmbH", "party.between")])],
    ),
    (
        "related-subsidiary",
        'SUPPLY AGREEMENT\n\nThis Agreement is made between Acme Ltd ("Acme") and Beta Inc, a wholly owned subsidiary '
        'of Gamma Holdings plc ("Gamma"), ("Beta").\n\n' + PROBE_SIGNED + "By: /s/ A\n\nBy: /s/ B",
        [((), ("Acme Ltd", "Beta Inc", "Gamma Holdings plc"))],
        [([], [("Acme Ltd", "party.between"), ("Beta Inc", "party.between")])],
    ),
    (
        "recital-parent",
        "GAMMA HOLDINGS INC.\n\n100 Main Street\n\nSERVICING AGREEMENT\n\nThis Agreement is made between Acme Corp. "
        '("Servicer") and Beta Bank N.A. ("Owner").\n\nWHEREAS, Gamma Holdings Inc., a Delaware corporation '
        '("Parent"), owns all the shares of the Servicer; and WHEREAS, the Federal Deposit Insurance Corporation '
        '("FDIC") regulates the Owner.\n\n'
        + PROBE_SIGNED
        + "ACME CORP.\n\nBy: /s/ A\n\nBETA BANK N.A.\n\nBy: /s/ B",
        [
            (("Gamma Holdings Inc.",), ("Acme Corp.", "Beta Bank N.A.")),
            (("Gamma Holdings Inc.",), ("Acme Corp.", "Beta Bank N.A.", "Gamma Holdings Inc.")),
            ((), ("Acme Corp.", "Beta Bank N.A.", "Federal Deposit Insurance Corporation")),
        ],
        [([], [("Acme Corp.", "party.between"), ("Beta Bank N.A.", "party.between")])] * 3,
    ),
    (
        "company-header",
        "RISE LEARNING GROUP INC.\n\nHuman Resources\n\nEMPLOYMENT AGREEMENT\n\nThis Agreement is made between Rise "
        'Learning Group Inc. (the "Company") and Karen White (the "Employee").\n\n'
        + PROBE_SIGNED
        + "RISE LEARNING GROUP INC.\n\nBy: Tom Gray\n\nKaren White",
        [
            (
                ("Rise Learning Group Inc.",),
                ("Rise Learning Group Inc.", "Karen White", "Human Resources", "Tom Gray"),
            )
        ],
        [([], [("Rise Learning Group Inc.", "party.between"), ("Karen White", "party.between")])],
    ),
    (
        "cn-party-labels",
        "Cooperation Agreement\n\nParty A: Shanghai Alpha Technology Co., Ltd.\n\nLegal Representative: Zhang Wei\n\n"
        "Address: 88 Century Avenue, Shanghai\n\nParty B: Beijing Beta Trading Co., Ltd.\n\nLegal Representative: Li "
        "Na\n\nAddress: 1 Chang'an Avenue, Beijing\n\nThe parties agree as follows.\n\nParty A (Seal)\n\nParty B (Seal)",
        [
            (
                (),
                (
                    "Shanghai Alpha Technology Co., Ltd.",
                    "Zhang Wei",
                    "Beijing Beta Trading Co., Ltd.",
                    "Li Na",
                    "88 Century Avenue",
                ),
            )
        ],
        [
            (
                [],
                [
                    ("Shanghai Alpha Technology Co., Ltd.", "party.between"),
                    ("Beijing Beta Trading Co., Ltd.", "party.between"),
                ],
            )
        ],
    ),
    (
        "mixed-case-first-word",
        'MERCHANT AGREEMENT\n\nThis Agreement is made between i3 Verticals, LLC ("i3") and Beta Corp ("Beta").\n\n'
        + PROBE_SIGNED
        + "By: /s/ A\n\nBy: /s/ B",
        [((), ("i3 Verticals, LLC", "Beta Corp"))],
        [([], [("i3 Verticals, LLC", "party.between"), ("Beta Corp", "party.between")])],
    ),
    (
        "slash-joined",
        "SPONSORSHIP AGREEMENT\n\nThis Agreement is made between Acme Media, LLC and Bosch Sports, LLC / Delta Gear, "
        "Inc. located in Las Vegas.\n\n" + PROBE_SIGNED + "By: /s/ A\n\nBy: /s/ B",
        [((), ("Acme Media, LLC", "Bosch Sports, LLC / Delta Gear, Inc."))],
        [([], [("Acme Media, LLC", "party.between")])],
    ),
    (
        "cover-block",
        "SERVICE AGREEMENT\n\nBETWEEN\n\nAcme Holdings Limited\n\nAND\n\nBeta Foods plc\n\nIt is agreed as follows."
        "\n\n" + PROBE_SIGNED + "By: /s/ A\n\nBy: /s/ B",
        [(("Acme Holdings Limited",), ("Acme Holdings Limited", "Beta Foods plc"))],
        [([], [("Acme Holdings Limited", "party.between"), ("Beta Foods plc", "party.between")])],
    ),
    (
        "side-by-side",
        'This Agreement is made between Acme Ltd ("Acme") and Beta Corp ("Beta").\n\nACME LTD BETA CORP\n\n'
        "By: /s/ Ann Lee By: /s/ Bo Wu\n\nName: Ann Lee Name: Bo Wu",
        [((), ("ACME LTD", "BETA CORP"))],
        [([], [("Acme Ltd", "party.between"), ("BETA CORP", "party.signature")])],
    ),
    (
        "unsigned-exhibit-letterhead",
        "EXHIBIT 10.2\n\nACME HOLDINGS LIMITED\n\nFORM OF SUPPLY AGREEMENT\n\nThe Supplier shall deliver the goods "
        "listed in the schedule.\n\nThe Buyer shall pay within thirty days.",
        [(("ACME HOLDINGS LIMITED",), ("ACME HOLDINGS LIMITED",))],
        [([], [])],
    ),
    (
        "letter-agreement-letterhead",
        'KESTREL SAVINGS BANK\n\nAGENCY AGREEMENT\n\nLadies and Gentlemen:\n\nKestrel Savings Bank (the "Bank") '
        'confirms its agreement with Orbit Securities LLC (the "Agent") as follows.\n\nAccepted and agreed as of the '
        "date first written above.\n\nORBIT SECURITIES LLC\n\nBy: /s/ A",
        [(("KESTREL SAVINGS BANK",), ("Orbit Securities LLC",)), (("Kestrel Savings Bank",), ())],
        [([], [("Orbit Securities LLC", "party.definition")]), ([], [])],
    ),
    (
        "pdf-notice-approval-title-signed",
        "DEPARTMENT OF THE INTERIOR\n\nBureau of Indian Affairs\n\nApproval of Tribal-State Class III Gaming Compact "
        "Amendment Between the Example Tribe and the State of Examplia\n\nAGENCY: Bureau of Indian Affairs, Interior."
        "\n\nACTION: Notice.\n\nSUMMARY: This notice announces the approval of the amendment.\n\nName: Jane Official"
        "\n\nTitle: Assistant Secretary",
        [(("Bureau of Indian Affairs",), ("Example Tribe", "State of Examplia"))],
        [([], [])],
    ),
    (
        "notice-issued-by-mid-sentence",
        "Notice 2026-14\n\nThis notice updates guidance issued by the Department of the Treasury in 2024.\n\nThe rates "
        "below apply from 1 January.",
        [(("Department of the Treasury",), ())],
        [([], [])],
    ),
    (
        "notice-title-as-issuer",
        "2026 Mileage Allowance Rates\n\nNotice 2026-3\n\nThis notice gives the rates.",
        [(("2026 Mileage Allowance Rates",), ())],
        [([], [])],
    ),
    (
        "irs-treasury-letterhead",
        "Department of the Treasury\n\nInternal Revenue Service\n\nNotice 2026-7\n\nThis notice provides guidance on "
        "the credit.",
        [(("Department of the Treasury", "Internal Revenue Service"), ())],
        [([("Internal Revenue Service", "issuer.letterhead")], [])],
    ),
    (
        "ato-ruling",
        "Australian Taxation Office\n\nClass Ruling CR 2025/14\n\nThis ruling sets out the Commissioner's opinion.\n\n"
        "Commissioner of Taxation",
        [(("Australian Taxation Office",), ()), (("Commissioner of Taxation",), ())],
        [([("Australian Taxation Office", "issuer.letterhead")], []), ([], [])],
    ),
    (
        "issued-by-sentence-start",
        "Water Notice\n\nIssued by the Pennine Water Authority under its powers.",
        [(("Pennine Water Authority",), ())],
        [([("Pennine Water Authority", "issuer.issued-by")], [])],
    ),
]
FR_PROBES = [
    (
        "fr-mou",
        "DEPARTMENT OF THE INTERIOR Bureau of Land Management Memorandum of Understanding AGENCY: Bureau of Land "
        "Management, Interior. SUMMARY: This Memorandum of Understanding between the Bureau of Land Management and "
        "the Nevada Department of Wildlife sets out how they share data.",
        [(("Bureau of Land Management",), ("Bureau of Land Management", "Nevada Department of Wildlife"))],
        [([], [])],
    ),
    (
        "fr-fmc-parties-field",
        "FEDERAL MARITIME COMMISSION Notice of Agreements Filed Agreement No.: 012345. Agreement Name: Alpha/Beta Slot "
        "Exchange Agreement. Parties: Ocean Alpha Lines Co., Ltd. and Sea Beta Container Line Limited. Synopsis: The "
        "Agreement between Ocean Alpha Lines Co., Ltd. and Sea Beta Container Line Limited authorizes the parties to "
        "exchange slots.",
        [
            (
                ("Federal Maritime Commission",),
                ("Ocean Alpha Lines Co., Ltd.", "Sea Beta Container Line Limited"),
            )
        ],
        [([], [])],
    ),
]


def probe_cases():
    for name, text, replies, expected in PROBES:
        for k, (reply, backed) in enumerate(zip(replies, expected, strict=True)):
            yield pytest.param(probe_document, text, reply, backed, id=f"{name}#{k}")
    for name, text, replies, expected in FR_PROBES:
        for k, (reply, backed) in enumerate(zip(replies, expected, strict=True)):
            yield pytest.param(fr_document, text, reply, backed, id=f"{name}#{k}")


@pytest.mark.parametrize("make, text, reply, backed", list(probe_cases()))
def test_an_invented_document_backs_only_its_right_values(make, text, reply, backed):  # R33
    names = named(make(text), Reply(*reply))
    assert (issuer_pairs(names), party_pairs(names)) == backed


def test_a_one_line_notice_reprinting_an_agreement_preamble_makes_no_parties():  # R33 rule 1 a
    # a govinfo notice is one line: no line starts with an execution cue, so the reprinted preamble, a formation
    # sentence, makes none
    from ragnaroq.semantic.names import _Context

    document = fr_document(
        "DEPARTMENT OF AGRICULTURE Forest Service Notice of Agreement AGENCY: Forest Service, USDA. ACTION: Notice. "
        "SUMMARY: The Forest Service publishes the agreement below. This Agreement is made and entered into by and "
        "between the County of Lake, the Town of Clearwater and the Lake Road District, for road maintenance. Dated: "
        "March 3, 2025. Jane Doe, Acting Associate Chief."
    )
    assert len(list(document.lines())) == 1
    context = _Context(document, places(document))
    assert context.formed and not context.parties  # only the execution block is missing
    parties = ("County of Lake", "Town of Clearwater", "Lake Road District")
    names = named(document, Reply(("Forest Service",), parties))
    assert names.parties == []
    assert sorted((p.role, p.text) for p in names.proposed) == sorted(
        [("issuer", "Forest Service"), *(("party", party) for party in parties)]
    )


# The six wrong values the R33 rules still give on invented documents: each test pins today's behaviour


def test_a_general_manager_of_a_party_is_backed_as_a_party_is_a_known_limit():  # R33 rule 12
    # rule 12's titles hold no "General Manager"
    text = (
        "PURCHASE CONTRACT\n\nThis Contract is made between Wang Lei, General Manager of Delta Trading Co., Ltd., and "
        'Orbit Foods Inc. (the "Seller").\n\n' + PROBE_SIGNED + "By: ____________\n\nBy: ____________"
    )
    names = named(
        probe_document(text), Reply((), ("Wang Lei", "Delta Trading Co., Ltd.", "Orbit Foods Inc."))
    )
    assert party_pairs(names) == [("Wang Lei", "party.between"), ("Orbit Foods Inc.", "party.between")]


@pytest.mark.parametrize("party", ["Riverton County", "Lakeside Water District"])
def test_a_signed_pdf_notice_holding_a_this_agreement_sentence_makes_parties_is_a_known_limit(party):
    # R33 rule 1: the sentence passes R28 a's "This" form and the "By:" line is an execution block
    text = (
        "Riverton County Water Board\n\nNotice of Proposed Settlement\n\nThis Settlement Agreement between Riverton "
        'County (the "County") and Lakeside Water District (the "District") resolves the dispute.\n\nComments are '
        "invited until 1 June.\n\nBy: Clerk of the Board"
    )
    reply = Reply(("Riverton County Water Board",), ("Riverton County", "Lakeside Water District"))
    names = named(probe_document(text), reply)
    assert (party, "party.between") in party_pairs(names) and names.issuers == []


def test_a_signed_notice_under_a_title_shaped_heading_backs_a_defined_party_is_a_known_limit():  # R33 rule 1 b
    text = (
        "Tribal-State Gaming Compact Amendment\n\nThe amendment between the Example Tribe and the State of Examplia "
        '(the "Compact") takes effect on publication.\n\nBy: /s/ A. Official'
    )
    names = named(probe_document(text), Reply((), ("Example Tribe", "State of Examplia")))
    assert party_pairs(names) == [("State of Examplia", "party.definition")]


def test_a_one_line_treasury_and_irs_letterhead_is_backed_whole_is_a_known_limit():  # R33 rule 2
    # the line ends in "Service", an organisation word; the real model gave the merged line as the issuer of an
    # invented irs.gov notice whose header sets both bodies on one line (none of 76 dev-fit irs.gov documents does)
    name = "Department of the Treasury Internal Revenue Service"
    text = f"{name}\n\nNotice 2026-8\n\nThis notice provides guidance."
    assert issuer_pairs(named(probe_document(text), Reply((name,), ()))) == [(name, "issuer.letterhead")]
    text = (
        f"{name}\n\nPart III - Administrative, Procedural, and Miscellaneous\n\n2027 Standard Mileage Rates\n\n"
        "Notice 2026-61\n\nSECTION 1. PURPOSE\n\nThis notice provides the 2027 optional standard mileage rates."
    )
    assert issuer_pairs(named(probe_document(text), Reply((name,), ()))) == [(name, "issuer.letterhead")]
    # the other order, as a private letter ruling writes it, ends in "Treasury", which is no organisation word
    name = "Internal Revenue Service Department of the Treasury"
    names = named(
        probe_document(f"{name}\n\nPLR-112233-25\n\nThis letter responds to your request."),
        Reply((name,), ()),
    )
    assert names.issuers == [] and proposed(names) == [name]


def test_an_executed_guaranty_made_by_its_guarantor_backs_its_letterhead_as_the_issuer_is_a_known_limit():
    # R33 rules 1 and 3: "GUARANTY" is no contract word and "made ... by X ... in favor of Y" is no formation
    # sentence, so the executed guaranty has no naming signal: it makes no parties and its letterhead stays open.
    # The real model gave exactly this reply on an invented CUAD-style guaranty (none of 111 dev-fit CUAD
    # contracts has the shape)
    text = (
        "GAMMA INDUSTRIAL HOLDINGS, INC.\n\nGUARANTY\n\n"
        'THIS GUARANTY (this "Guaranty") is made as of September 30, 2019 by GAMMA INDUSTRIAL HOLDINGS, INC., a '
        'Delaware corporation ("Guarantor"), in favor of DELTA COMMERCIAL BANK, N.A., a national banking '
        'association ("Lender").\n\nWHEREAS, Lender has agreed to make loans to Gamma Fabrication LLC, a wholly '
        'owned subsidiary of Guarantor ("Borrower"), pursuant to the Loan Agreement dated as of the date hereof '
        "between Borrower and Lender; and\n\nNOW, THEREFORE, Guarantor hereby agrees as follows:\n\n1. Guaranty. "
        "Guarantor unconditionally guarantees to Lender the punctual payment when due of all Obligations of "
        "Borrower under the Loan Agreement.\n\nIN WITNESS WHEREOF, Guarantor has executed this Guaranty as of the "
        "date first written above.\n\nGAMMA INDUSTRIAL HOLDINGS, INC.\n\nBy: /s/ Paul Kowalski\n\nAccepted and "
        "agreed:\n\nDELTA COMMERCIAL BANK, N.A.\n\nBy: /s/ Joan Fischer"
    )
    names = named(
        probe_document(text), Reply(("GAMMA INDUSTRIAL HOLDINGS, INC.",), ("DELTA COMMERCIAL BANK, N.A.",))
    )
    assert issuer_pairs(names) == [("GAMMA INDUSTRIAL HOLDINGS, INC.", "issuer.letterhead")]
    assert names.parties == [] and proposed(names) == ["DELTA COMMERCIAL BANK, N.A."]


@pytest.mark.parametrize(
    "sentence, name",
    [
        # the tie needs "of", or "of" and one article, directly before the name (R34 closes "of the"); no rule
        # refuses a tie to a party in other words ahead of a role definition
        (
            'This Agreement is made between Acme Ltd and Beta Inc, whose parent company is Gamma plc ("Gamma").',
            "Gamma plc",
        ),
        (
            "This Agreement is made between Acme Ltd and Beta Inc, and is guaranteed by Gamma plc, a company registered "
            'in England (the "Guarantor").',
            "Gamma plc",
        ),
    ],
)
def test_a_company_tied_to_a_party_in_other_words_than_of_is_a_party_is_a_known_limit(
    sentence, name
):  # R33 rules 9 and 13, R34: invented documents only; no dev-fit contract gave such a value
    names = named(sentence + EXECUTED, Reply((), (name,)))
    assert party_pairs(names) == [(name, "party.definition")]


@pytest.mark.parametrize(
    "sentence, name",
    [
        # shapes of real contracts: a party spelt once more, in another spelling, after "upon request of" (one
        # dev-fit contract); the issuer of the shares an agreement sells (one tuning contract); a trust that a
        # servicer acts for (one dev-fit contract, whose series number "2006-6" stops the definition's name scan,
        # so its definition backs the trust under neither the frozen rules nor the tie)
        (
            'Acme Inc. will, upon request of Gamma Incentive Services, LLC ("Gamma"), pay Gamma the amount due.',
            "Gamma Incentive Services, LLC",
        ),
        (
            'This Agreement concerns the sale of common shares (the "Securities") of Gamma Pharmaceuticals Inc. (the '
            '"Corporation").',
            "Gamma Pharmaceuticals Inc.",
        ),
        (
            "Delta Bank, N.A., not individually, but solely as Master Servicer on behalf of Gamma Mortgage Securities "
            'Trust ("Counterparty"), confirms these terms.',
            "Gamma Mortgage Securities Trust",
        ),
        # invented shapes: a lender after "in favour of", a principal after "on behalf of" or "for the account of"
        ('This Guaranty is given by Gamma plc in favour of Delta Bank plc (the "Lender").', "Delta Bank plc"),
        (
            'Acme Ltd signs this Agreement on behalf of the Government of Canada (the "Government").',
            "Government of Canada",
        ),
        (
            'Omega Series Trust signs this Agreement on behalf of the Acme Growth Fund (the "Fund").',
            "Acme Growth Fund",
        ),
        (
            'Beta Capital LLC, as agent for and on behalf of Beta Opportunity Fund LP (the "Seller"), sells the goods.',
            "Beta Opportunity Fund LP",
        ),
        (
            'The Board of Regents ("Board") signs on behalf of The University of Examplia Cancer Center ("UECC").',
            "The University of Examplia Cancer Center",
        ),
        (
            'Delta Securities LLC buys the goods for the account of Gamma Partners LP (the "Client").',
            "Gamma Partners LP",
        ),
        # ... after "a division of", "owner trustee of the", "executrix of the" or "each of"
        (
            'Charles Webb & Company, a division of Gamma Securities Inc. (the "Agent"), sells the shares.',
            "Gamma Securities Inc.",
        ),
        (
            "Omega Trust Company, not in its individual capacity but solely as owner trustee of the Gamma Auto Owner "
            'Trust (the "Issuer"), signs this Agreement.',
            "Gamma Auto Owner Trust",
        ),
        (
            'Jane Smith, as executrix of the Estate of John Smith (the "Seller"), sells the goods.',
            "Estate of John Smith",
        ),
        (
            'This Agreement is entered into by and among each of Acme Inc. ("Acme"), Beta LLC ("Beta") and Gamma plc '
            '("Gamma").',
            "Acme Inc.",
        ),
    ],
)
def test_a_party_defined_directly_after_of_stays_a_proposal_is_a_known_limit(sentence, name):  # R34
    # the cost of the tie: each name is backed by its definition under the frozen rules. No name the model gave
    # on dev-fit or the tuning set is lost this way; the first two shapes would lose a labelled party there if
    # the model gave it in its definition's spelling
    names = named(f"LICENSE AGREEMENT\n\n{sentence}{EXECUTED}", Reply((), (name,)))
    assert names.parties == [] and proposed(names) == [name]


def test_a_model_closing_agreement_inside_guidance_makes_the_commissioner_a_party_is_a_known_limit():  # R33 rule 1
    text = (
        "Rev. Proc. 2026-12\n\nSECTION 1. PURPOSE\n\nThis revenue procedure provides the form of closing agreement."
        f"\n\n{PAGE}\n\nSECTION 2. PROCEDURE\n\nA taxpayer files the form.\n\n{PAGE}\n\nAPPENDIX\n\nCLOSING AGREEMENT "
        "ON FINAL DETERMINATION\n\nThis Closing Agreement is made and entered into by and between [Name of Taxpayer] "
        '("Taxpayer") and the Commissioner of Internal Revenue.\n\nBy: ____________ Date: ______'
    )
    document = probe_document(text)
    assert [page.number for page in document.pages] == [1, 2, 3]
    names = named(document, Reply(("Internal Revenue Service",), ("Commissioner of Internal Revenue",)))
    assert names.issuers == []
    assert party_pairs(names) == [("Commissioner of Internal Revenue", "party.between")]
    # without the commissioner in the reply, nothing is backed
    names = named(document, Reply(("Internal Revenue Service",), ()))
    assert names.issuers == [] and names.parties == []
