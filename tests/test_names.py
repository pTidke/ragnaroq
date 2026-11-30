"""The metadata models for issuers, parties and proposals (names)."""

import json
import typing
from pathlib import Path

import pytest
from pydantic import ValidationError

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
