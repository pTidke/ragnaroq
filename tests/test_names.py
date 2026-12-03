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
    assert METADATA_VERSION == "0.4.0"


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
            (),
            (
                "ACME LTD",  # case
                "Acme Ltd,",  # punctuation added
                "O'Neil Co",  # quote style
                "Acme   Ltd",  # whitespace collapsed: kept
                "O\u2019Neil Co",  # a substring of "O\u2019Neil Co.": kept
            ),
        ),
    )
    assert backed_parties(names) == ["Acme  Ltd", "O\u2019Neil Co"]
    assert names.proposed == []
    (flag,) = names.flags
    assert (flag.rule, flag.severity) == ("names.unquoted", "review")
    assert flag.message == "2 names the model gave are not in the text it read; they were dropped."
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
    text = "This guidance is issued on behalf of the Commissioner of Taxes."
    names = named(text, Reply(("Commissioner of Taxes",), ()))
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Commissioner of Taxes", "issuer.issued-by")]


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
    names = named("Issued by MAcme Ltd. Prepared by Acme Ltd.", Reply(("Acme Ltd",), ()))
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
    text = "This guidance is issued on behalf of the Commissioner of Taxes."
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
    text = "Prepared by Beta Ltd, issued  by Acme Ltd."
    assert issuer_pairs(named(text, Reply(("Acme Ltd",), ()))) == [("Acme Ltd", "issuer.issued-by")]
    text = "Prepared by Beta Ltd, issued\nby Acme Ltd."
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
    assert issuer_pairs(named(headed(name), Reply((name,), ()))) == [(name, "issuer.letterhead")]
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
        "Heads of Terms between Acme Ltd and Beta Corp.",  # the links of, to, and, for, the
        "Right to Use Agreement between Acme Ltd and Beta Corp.",
        "Purchase and Sale Agreement between Acme Ltd and Beta Corp.",
        "Option for Purchase Agreement between Acme Ltd and Beta Corp.",
        "Sale of the Business Agreement between Acme Ltd and Beta Corp.",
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

    sentence = "This Agreement is made between Acme Ltd and Beta Corp, and is issued by Gamma Bank plc."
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
    # a document with a between place but no formation sentence keeps its letterhead
    names = named(
        "ACME HOLDINGS\n\nThe office is open between nine and three.", Reply(("ACME HOLDINGS",), ())
    )
    assert issuer_pairs(names) == [("ACME HOLDINGS", "issuer.letterhead")]


def test_a_party_on_the_letterhead_of_a_document_with_a_between_place_is_no_issuer():  # R18(f) under R28(b)
    # round 3's skeptic's short amendment: its signature lines are in the opening, and qwen3-1.7b gave each party as
    # an issuer too; the between sentence forms nothing, but the document has a between place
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
    assert names.issuers == [] and names.parties == []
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
