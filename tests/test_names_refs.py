"""Checks on the hand-labelled held-out names sets in references/names/.

They read the files and the labels. They never run the names stage.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from ragnaroq.config import Config
from ragnaroq.readers import read_bytes

NAMES = Path(__file__).resolve().parent.parent / "references" / "names"
SETS = ("heldout-a", "heldout-b")
ID = re.compile(r"[a-z0-9-]+")


def load(name):
    rows = []
    for line in (NAMES / f"{name}.labels.jsonl").read_text(encoding="utf-8").splitlines():
        rows.append(json.loads(line))
    return rows


def collapse(text):
    return " ".join(text.split())


def sources_table():
    """The README's sources table as {(set, file): (source, sha256, fetched_on)}."""
    rows = {}
    for line in (NAMES / "README.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[1] in SETS:
            rows[(cells[1], cells[0])] = tuple(cells[2:])
    return rows


@pytest.mark.parametrize("name", SETS)
def test_every_labelled_name_is_in_its_document_as_read(name):
    for entry in load(name):
        data = (NAMES / name / entry["path"]).read_bytes()
        document = read_bytes(data, entry["path"], Config(), engines=[]).document
        text = collapse(" ".join(line.text for line in document.lines()))
        for role in ("issuer", "parties"):
            for entity in entry[role]:
                assert entity["names"], (entry["path"], entity["id"])
                for written in entity["names"]:
                    assert collapse(written) in text, (entry["path"], role, entity["id"], written)


@pytest.mark.parametrize("name", SETS)
def test_each_label_line_is_well_formed_and_the_set_is_complete(name):
    labels = load(name)
    paths = [x["path"] for x in labels]
    assert paths == sorted(paths) and len(set(paths)) == len(paths)
    assert paths == sorted(p.name for p in (NAMES / name).glob("*.pdf"))
    for entry in labels:
        assert set(entry) == {"path", "issuer", "parties"}
        for role in ("issuer", "parties"):
            ids = [e["id"] for e in entry[role]]
            assert len(set(ids)) == len(ids)
            for entity in entry[role]:
                assert set(entity) == {"id", "names"}
                assert ID.fullmatch(entity["id"])
                assert len(set(entity["names"])) == len(entity["names"])


@pytest.mark.parametrize("name", SETS)
def test_each_held_out_set_has_its_sizes(name):
    labels = load(name)
    assert len(labels) >= 40
    assert sum(bool(x["parties"]) for x in labels) >= 15
    issuers = [x for x in labels if x["issuer"]]
    assert len(issuers) >= 15 and len({e["id"] for x in issuers for e in x["issuer"]}) >= 8


def test_no_file_is_in_two_sets_and_ids_mean_one_entity_across_files():
    a, b = load("heldout-a"), load("heldout-b")
    paths_a, paths_b = {x["path"] for x in a}, {x["path"] for x in b}
    assert not paths_a & paths_b
    hashes = {}
    for name in SETS:
        for path in (NAMES / name).glob("*.pdf"):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            assert digest not in hashes, (path.name, hashes.get(digest))
            hashes[digest] = path.name
    # One id, one entity: a spelling (longer than four characters, case folded) never belongs to
    # two different ids anywhere in the two files.
    names_of, id_of = {}, {}
    for entry in a + b:
        for role in ("issuer", "parties"):
            for entity in entry[role]:
                names_of.setdefault(entity["id"], set()).update(entity["names"])
    for entity_id, names in names_of.items():
        folded = {collapse(n).casefold() for n in names}
        for name in folded:
            if len(name) > 4:
                assert id_of.setdefault(name, entity_id) == entity_id, (name, entity_id, id_of[name])
    # The ids used in both sets are listed, so a change to them is deliberate.
    ids_a = {e["id"] for x in a for r in ("issuer", "parties") for e in x[r]}
    ids_b = {e["id"] for x in b for r in ("issuer", "parties") for e in x[r]}
    shared = ids_a & ids_b
    assert {
        "bank-of-america-na",
        "cardlytics-inc",
        "department-of-the-treasury",
        "internal-revenue-service",
        "premier-nutrition-corporation",
        "stremicks-heritage-foods-llc",
    } == shared


def test_the_sources_table_matches_the_files_byte_for_byte():
    table = sources_table()
    on_disk = {}
    for name in SETS:
        for path in (NAMES / name).glob("*.pdf"):
            on_disk[(name, path.name)] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert set(table) == set(on_disk)
    for key, digest in on_disk.items():
        source, recorded, fetched = table[key]
        assert recorded == digest, key
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", fetched)
        assert source.startswith(
            (
                "CUAD CUAD_v1/full_contract_pdf/",
                "https://www.irs.gov/pub/irs-drop/",
                "https://www.govinfo.gov/content/pkg/FR-",
            )
        ), key


def test_cuad_is_credited():
    readme = (NAMES / "README.md").read_text(encoding="utf-8")
    assert "Contract Understanding Atticus Dataset (CUAD) v1" in readme
    assert "The Atticus Project" in readme
    assert "CC BY 4.0" in readme
    assert re.search(r"revision `[0-9a-f]{40}`", readme)
    assert "public domain" in readme and "www.govinfo.gov" in readme
    for section in ("## Labels", "## Held-out sets A and B", "## Sources"):
        assert section in readme
