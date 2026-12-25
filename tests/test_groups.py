"""Grouping names across a folder (spec section 5)."""

import itertools
import random

import pytest

from ragnaroq.semantic.groups import LEGAL_SUFFIXES, Groups, group, key
from ragnaroq.semantic.model import Alias, DocumentMetadata, Name, Proposal
from ragnaroq.semantic.overrides import RoleValues, load_settings

_BASE = {
    "format": "md",
    "sha256": "0" * 64,
    "title": {"value": "", "text": "t", "line_ids": ["l1"], "cite": "p. 1", "status": "accepted"},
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


def _name(text, backed_by="party.between"):
    return Name(text=text, line_ids=["l1"], cite="p. 1", status="accepted", backed_by=backed_by)


def doc(path, issuers=(), parties=(), proposed=(), aliases=()):
    """A document holding confirmed issuers and parties, proposals as (role, text) and aliases as (full, short)."""
    return DocumentMetadata.model_validate(
        {
            **_BASE,
            "path": path,
            "issuers": [_name(t, "issuer.letterhead") for t in issuers],
            "parties": [_name(t) for t in parties],
            "proposed": [
                Proposal(
                    text=t, line_ids=["l9"], cite="p. 9", status="flagged", role=r, reason="line flagged"
                )
                for r, t in proposed
            ],
            "aliases": [Alias(full=f, short=s, line_ids=["l2"], cite="p. 2") for f, s in aliases],
        }
    )


def spelled(base, i):
    """`base` with the case of its letters and a dot after some of them set by the bits of `i`: the same
    key for every `i`, a different text for each (up to 2 ** 14 for seven letters)."""
    out, bit = [], 0
    for char in base:
        if char.isalpha():
            out.append(char.upper() if i >> bit & 1 else char.lower())
            out.append("." if i >> (bit + 7) & 1 else "")
            bit += 1
        else:
            out.append(char)
    return "".join(out)


def by_name(groups: Groups):
    return {g.name: g for g in groups.groups}


def test_case_punctuation_and_suffix_abbreviations_group():
    assert key("Acme Ltd.") == key("ACME LIMITED") and key("Acme Ltd") != key("Acme Inc")
    assert key("Acme L.L.C.") == key("ACME LLC")
    assert key("Acme Co., Ltd.") == key("acme company limited")
    assert key("O’Brien-Smith Pvt. Ltd") == key("OBrienSmith Private Limited")
    assert key("Acme\n  Corp") == key("ACME CORPORATION")
    assert key("Ａcme Ltd") == key("Acme Ltd")  # NFKC folds full-width letters
    assert key("Acme Ltd") != key("Acme Inc") != key("Acme Corp")
    assert set(LEGAL_SUFFIXES.values()) == {
        "limited", "incorporated", "company", "corporation", "private", "llc",
    }  # fmt: skip
    # A suffix inside a word is not a suffix.
    assert key("Incline Corporate") == "incline corporate"

    groups = group(
        [
            doc("a.md", parties=["Acme Ltd."]),
            doc("b.md", parties=["ACME LIMITED"]),
            doc("c.md", parties=["Acme Inc"]),
        ],
        {},
    )
    assert sorted(g.name for g in groups.groups) == ["ACME LIMITED", "Acme Inc"]
    ltd = by_name(groups)["ACME LIMITED"]
    assert ltd.variants == ["ACME LIMITED", "Acme Ltd."]
    assert [u.path for u in ltd.documents] == ["a.md", "b.md"]


def test_an_acronym_groups_only_where_the_folder_spells_it_out():
    docs = [
        doc("a.md", parties=["Internal Revenue Service"]),
        doc("b.md", parties=["IRS"], aliases=[("Internal Revenue Service", "IRS")]),
    ]
    groups = group(docs, {})
    assert [g.name for g in groups.groups] == ["Internal Revenue Service"]
    assert groups.groups[0].variants == ["IRS", "Internal Revenue Service"]
    assert groups.name_of("IRS") == "Internal Revenue Service"
    # The pair is a folder-wide fact: another document that only says IRS joins it.
    docs.append(doc("c.md", issuers=["I.R.S."]))
    assert [g.name for g in group(docs, {}).groups] == ["Internal Revenue Service"]
    # The spelling of the full name in the pair need only match by key.
    docs[1] = doc("b.md", parties=["IRS"], aliases=[("INTERNAL REVENUE SERVICE", "IRS")])
    assert [g.name for g in group(docs, {}).groups] == ["Internal Revenue Service"]


def test_initials_alone_never_group():
    docs = [doc("a.md", parties=["Internal Revenue Service"]), doc("b.md", parties=["IRS"])]
    groups = group(docs, {})
    assert [g.name for g in groups.groups] == ["IRS", "Internal Revenue Service"]
    assert groups.name_of("IRS") == "IRS"
    # An alias in a document that holds neither value changes nothing for another pair of names.
    docs.append(doc("c.md", aliases=[("Foreign Tax Office", "FTO")], parties=["Gamma plc"]))
    assert [g.name for g in group(docs, {}).groups] == ["Gamma plc", "IRS", "Internal Revenue Service"]
    # The folder spelling the pair out in any document is what groups them.
    docs.append(doc("d.md", aliases=[("Internal Revenue Service", "IRS")]))
    assert [g.name for g in group(docs, {}).groups] == ["Gamma plc", "Internal Revenue Service"]


def test_an_acronym_spelled_out_two_ways_joins_neither():
    docs = [
        doc("a.md", parties=["Securities and Exchange Commission"]),
        doc("b.md", parties=["Sports Equipment Corporation"]),
        doc("c.md", parties=["SEC"], aliases=[("Securities and Exchange Commission", "SEC")]),
        doc("d.md", parties=["SEC"], aliases=[("Sports Equipment Corporation", "SEC")]),
    ]
    groups = group(docs, {})
    assert [g.name for g in groups.groups] == [
        "SEC",
        "Securities and Exchange Commission",
        "Sports Equipment Corporation",
    ]
    assert all(len(g.variants) == 1 for g in groups.groups)
    # Same with either order of the documents.
    assert [g.name for g in group(docs[::-1], {}).groups] == [g.name for g in groups.groups]
    # The ambiguity counts even when only one of the two full names is a confirmed value.
    again = group([docs[0], docs[2], doc("e.md", aliases=[("Sports Equipment Corporation", "SEC")])], {})
    assert [g.name for g in again.groups] == ["SEC", "Securities and Exchange Commission"]
    # The same full name spelled two ways is one key, so it is not ambiguous.
    one = group(
        [
            doc("a.md", parties=["Securities and Exchange Commission"]),
            doc("c.md", parties=["SEC"], aliases=[("Securities and Exchange Commission", "SEC")]),
            doc("d.md", aliases=[("SECURITIES AND EXCHANGE COMMISSION", "S.E.C.")]),
        ],
        {},
    )
    assert [g.name for g in one.groups] == ["Securities and Exchange Commission"]


def test_an_alias_never_adds_a_variant_or_makes_a_group():
    # R13(e): only "IRS" is a confirmed value; no document confirms "Internal Revenue Service".
    docs = [doc("a.md", parties=["IRS"], aliases=[("Internal Revenue Service", "IRS")])]
    groups = group(docs, {})
    assert len(groups.groups) == 1
    only = groups.groups[0]
    assert only.name == "IRS" and only.variants == ["IRS"]
    assert groups.name_of("Internal Revenue Service") == "Internal Revenue Service"
    # Neither value confirmed: no group at all.
    assert group([doc("a.md", aliases=[("Internal Revenue Service", "IRS")])], {}).groups == []
    # Only the full name confirmed: no group for the acronym.
    full = group(
        [doc("a.md", parties=["Internal Revenue Service"], aliases=[("Internal Revenue Service", "IRS")])], {}
    )
    assert [g.variants for g in full.groups] == [["Internal Revenue Service"]]
    # A short form that is not an acronym is not an edge.
    words = group(
        [
            doc("a.md", parties=["Acme Ltd", "the Company"]),
            doc("b.md", aliases=[("Acme Ltd", "the Company")]),
        ],
        {},
    )
    assert len(words.groups) == 2


def test_the_alias_table_names_the_group_and_wins():
    docs = [
        doc("a.md", parties=["Central Board of Direct Taxes"]),
        doc("b.md", parties=["CBDT", "Revenue Board"]),
        doc("c.md", parties=["Revenue Board of India"]),
    ]
    table = {"CBDT Delhi": ["CBDT", "Central Board of Direct Taxes"]}
    groups = group(docs, table)
    named = by_name(groups)
    assert sorted(named) == ["CBDT Delhi", "Revenue Board", "Revenue Board of India"]
    assert named["CBDT Delhi"].variants == ["CBDT", "Central Board of Direct Taxes"]
    assert groups.name_of("CBDT") == "CBDT Delhi"
    # The key itself is a variant when a document confirms it, and the longest variant does not win.
    table = {"Board": ["Revenue Board", "Revenue Board of India"]}
    groups = group(docs, table)
    assert by_name(groups)["Board"].variants == ["Revenue Board", "Revenue Board of India"]
    # An entry that no confirmed value reaches makes no group.
    assert group(docs, {"Nobody Inc": ["Nobody", "NI"]}).groups == group(docs, {}).groups
    # [names] wins over an ambiguous acronym: the table joins what the rules refused.
    ambiguous = [
        doc("a.md", parties=["SEC", "Securities and Exchange Commission"]),
        doc(
            "b.md", aliases=[("Securities and Exchange Commission", "SEC"), ("Sports Equipment Corp", "SEC")]
        ),
    ]
    assert len(group(ambiguous, {}).groups) == 2
    assert [g.name for g in group(ambiguous, {"SEC": ["Securities and Exchange Commission"]}).groups] == [
        "SEC"
    ]


def test_an_automatic_edge_never_joins_two_names_groups():
    docs = [
        doc("a.md", parties=["Internal Revenue Service", "IRS"]),
        doc("b.md", aliases=[("Internal Revenue Service", "IRS")]),
    ]
    table = {"Service": ["Internal Revenue Service"], "Revenue": ["IRS"]}
    groups = group(docs, table)
    assert sorted(g.name for g in groups.groups) == ["Revenue", "Service"]
    # With only one [names] group the alias edge joins as usual.
    assert [g.name for g in group(docs, {"Service": ["Internal Revenue Service"]}).groups] == ["Service"]
    # Two [names] entries naming the same spelling: the first (sorted) key keeps it.
    clash = group(docs, {"B": ["IRS"], "A": ["IRS"]})
    assert "A" in by_name(clash)


def test_a_proposal_never_renames_or_merges_a_group():
    docs = [
        doc(
            "a.md", parties=["Acme Ltd"], proposed=[("party", "ACME LIMITED INTERNATIONAL"), ("party", "AL")]
        ),
        doc("b.md", parties=["Beta Corp"], proposed=[("issuer", "Beta Corporation"), ("party", "Gamma plc")]),
        doc("c.md", aliases=[("Acme Ltd", "AL")], proposed=[("issuer", "AL")]),
    ]
    groups = group(docs, {})
    named = by_name(groups)
    assert sorted(named) == ["Acme Ltd", "Beta Corp"]
    assert named["Acme Ltd"].variants == ["Acme Ltd"]
    assert named["Beta Corp"].variants == ["Beta Corp"]
    assert [u.path for g in groups.groups for u in g.documents] == ["a.md", "b.md"]
    where = {(p.path, p.text): p.group for p in groups.proposals}
    # Same key as a confirmed value, an alias edge to a confirmed group: that group's name.
    assert where[("b.md", "Beta Corporation")] == "Beta Corp"
    assert where[("a.md", "AL")] == "Acme Ltd"
    assert where[("c.md", "AL")] == "Acme Ltd"
    # Nothing confirmed: its own proposal-only group, named by rule 5.
    assert where[("b.md", "Gamma plc")] == "Gamma plc"
    # "ACME LIMITED INTERNATIONAL" is a different key from "Acme Ltd".
    assert where[("a.md", "ACME LIMITED INTERNATIONAL")] == "ACME LIMITED INTERNATIONAL"
    # A proposal that the alias table reaches takes the table's key; two proposals share a proposal-only group.
    docs.append(doc("d.md", proposed=[("party", "Gamma Plc"), ("party", "Gamma Public")]))
    more = group(docs, {"Gamma Group": ["Gamma plc", "Gamma Public"]})
    assert {p.group for p in more.proposals if p.text.startswith("Gamma")} == {"Gamma Group"}
    assert "Gamma Group" not in by_name(more)
    # A proposal-only group with a short and a long spelling by alias gets the long one.
    docs2 = [
        doc("a.md", proposed=[("party", "Internal Revenue Service"), ("party", "IRS")]),
        doc("b.md", aliases=[("Internal Revenue Service", "IRS")]),
    ]
    both = group(docs2, {})
    assert both.groups == []
    assert {p.group for p in both.proposals} == {"Internal Revenue Service"}


def test_a_proposal_reaching_two_confirmed_groups_still_merges_nothing():
    docs = [
        doc("a.md", parties=["IRS", "SEC"]),
        doc(
            "b.md",
            proposed=[("party", "Federal Agency")],
            aliases=[("Federal Agency", "IRS"), ("Federal Agency", "SEC")],
        ),
    ]
    groups = group(docs, {})
    assert [g.name for g in groups.groups] == ["IRS", "SEC"]
    # Named for the smallest group name it reaches, in either order of the documents.
    assert groups.proposals[0].group == "IRS"
    assert group(docs[::-1], {}).proposals[0].group == "IRS"


def test_a_proposal_whose_own_key_is_confirmed_takes_that_group_not_the_smallest_reached():
    docs = [
        doc("a.md", parties=["IRS", "SEC"]),
        doc(
            "b.md",
            proposed=[("party", "Federal Agency"), ("party", "SEC")],
            aliases=[("Federal Agency", "IRS"), ("Federal Agency", "SEC")],
        ),
    ]
    groups = group(docs, {})
    assert [g.name for g in groups.groups] == ["IRS", "SEC"]
    where = {p.text: p.group for p in groups.proposals}
    assert where == {"SEC": "SEC", "Federal Agency": "IRS"}


def test_a_proposal_entry_carries_the_confirm_line():
    docs = [doc("x/a.md", proposed=[("issuer", 'Acme "Ltd"'), ("party", "Beta Corp")])]
    entries = {p.text: p for p in group(docs, {}).proposals}
    assert entries['Acme "Ltd"'].confirm == '"x/a.md" = { issuer = ["Acme \\"Ltd\\""] }'
    assert entries["Beta Corp"].confirm == '"x/a.md" = { parties = ["Beta Corp"] }'
    assert entries["Beta Corp"].reason == "line flagged" and entries["Beta Corp"].cite == "p. 9"
    assert entries["Beta Corp"].role == "party" and entries["Beta Corp"].path == "x/a.md"


def test_each_file_with_a_proposal_has_one_confirm_entry_holding_all_of_them():
    docs = [
        doc(
            "x/a.md",
            proposed=[
                ("party", "Beta Corp"),
                ("issuer", 'Acme "Ltd"'),
                ("party", "Acme Ltd"),
                ("party", "Beta Corp"),
            ],
        ),
        doc("x/b.md", proposed=[("party", "Gamma plc")]),
        doc("x/c.md", parties=["Delta Ltd"]),  # no proposal, no entry
    ]
    got = group(docs, {})
    # one entry per file, in path order; each name once, issuers before parties, each list sorted
    assert [(entry.path, entry.confirm) for entry in got.confirm] == [
        ("x/a.md", '"x/a.md" = { issuer = ["Acme \\"Ltd\\""], parties = ["Acme Ltd", "Beta Corp"] }'),
        ("x/b.md", '"x/b.md" = { parties = ["Gamma plc"] }'),
    ]
    # a file with one proposal: its entry is that proposal's own line
    (only,) = [p for p in got.proposals if p.path == "x/b.md"]
    assert got.confirm[1].confirm == only.confirm
    # pasted together, the entries load, one for each file, holding every proposed name
    loaded = load_settings("[confirm]\n" + "\n".join(entry.confirm for entry in got.confirm) + "\n").confirm
    assert loaded == {
        "x/a.md": RoleValues(issuer=('Acme "Ltd"',), parties=("Acme Ltd", "Beta Corp")),
        "x/b.md": RoleValues(parties=("Gamma plc",)),
    }
    assert group([doc("x/c.md", parties=["Delta Ltd"])], {}).confirm == []


def test_the_group_name_is_the_longest_full_variant():
    def named(*documents, table=None):
        return group(list(documents), table or {}).groups[0].name

    # Longest wins over a more frequent shorter one.
    assert (
        named(
            doc("a.md", parties=["Acme Ltd"]),
            doc("b.md", parties=["Acme Ltd"]),
            doc("c.md", parties=["Acme Limited"]),
        )
        == "Acme Limited"
    )
    # A tie in length goes to the variant in the most documents, then to sorted order.
    assert (
        named(
            doc("a.md", parties=["ACME LTD"]),
            doc("b.md", parties=["Acme Ltd"]),
            doc("c.md", parties=["Acme Ltd"]),
        )
        == "Acme Ltd"
    )
    assert named(doc("a.md", parties=["Acme Ltd"]), doc("b.md", parties=["ACME LTD"])) == "ACME LTD"
    # A document counts once for a variant however often it uses it.
    assert (
        named(
            doc("a.md", parties=["ACME LTD", "ACME LTD"], issuers=["ACME LTD"]),
            doc("b.md", parties=["Acme Ltd"]),
            doc("c.md", parties=["Acme Ltd"]),
        )
        == "Acme Ltd"
    )
    # An acronym is never the name while a full variant exists, however long; acronym-only groups use it.
    both = doc(
        "a.md", parties=["Internal Revenue Service", "IRS"], aliases=[("Internal Revenue Service", "IRS")]
    )
    assert named(both) == "Internal Revenue Service"
    assert named(doc("a.md", parties=["I.R.S."])) == "I.R.S."
    assert (
        named(doc("a.md", parties=["IRS", "I.R.S.", "I.R.S."]), doc("b.md", parties=["I.R.S."])) == "I.R.S."
    )
    # A short non-acronym variant still loses to a longer one; the [names] key beats both.
    assert (
        named(doc("a.md", parties=["Acme", "Acme Limited"])) == "Acme"
    )  # different keys: two groups, sorted
    assert named(doc("a.md", parties=["Acme Ltd", "ACME LIMITED"]), table={"Acme": ["Acme Ltd"]}) == "Acme"


def test_groups_roles_documents_and_labels():
    docs = [
        doc("b.md", issuers=["Acme Ltd"], parties=["Beta Corp", "ACME LIMITED", "Beta Corporation"]),
        doc("a.md", parties=["Acme Limited"]),
    ]
    groups = group(docs, {})
    acme = by_name(groups)["ACME LIMITED"]
    assert acme.roles == ["issuer", "party"]
    assert [(u.path, u.role, u.text) for u in acme.documents] == [
        ("a.md", "party", "Acme Limited"),
        ("b.md", "issuer", "Acme Ltd"),
        ("b.md", "party", "ACME LIMITED"),
    ]
    use = acme.documents[1]
    assert use.backed_by == "issuer.letterhead" and use.cite == "p. 1"
    assert [g.name for g in groups.groups] == sorted(g.name for g in groups.groups)
    assert groups.labels(docs[0]) == (["ACME LIMITED"], ["Beta Corporation", "ACME LIMITED"])
    assert groups.labels(doc("z.md", parties=["Unknown Co"])) == ([], ["Unknown Co"])
    assert groups.name_of("  acme   LTD. ") == "ACME LIMITED"
    assert groups.name_of("Nothing") == "Nothing"


def test_the_result_does_not_depend_on_the_order_of_documents_or_values():
    docs = [
        doc(
            "a.md",
            parties=["Acme Ltd", "ACME", "AL"],
            aliases=[("Acme Ltd", "AL")],
            proposed=[("party", "Zed Inc"), ("party", "Yew plc"), ("issuer", "Zed Inc")],
        ),
        doc(
            "b.md",
            issuers=["Acme Limited", "Beta Corp"],
            parties=["SEC"],
            aliases=[("Securities Commission", "SEC")],
        ),
        doc(
            "c.md", parties=["Securities Commission", "BETA CORPORATION", "SEC"], proposed=[("issuer", "AL")]
        ),
        doc("d.md", parties=["Sports Council", "SEC"], aliases=[("Sports Council", "SEC")]),
        doc(
            "e.md",
            issuers=["I.R.S.", "Internal Revenue Service"],
            aliases=[("Internal Revenue Service", "IRS")],
        ),
    ]
    table = {"Beta": ["Beta Corp"], "Acme Group": ["ACME"]}
    want = group(docs, table)
    assert want.groups and want.proposals
    rng = random.Random(7)
    for _ in range(25):
        shuffled = [d.model_copy(deep=True) for d in docs]
        rng.shuffle(shuffled)
        for d in shuffled:
            for attr in ("issuers", "parties", "proposed", "aliases"):
                rng.shuffle(getattr(d, attr))
        items = list(table.items())
        rng.shuffle(items)
        got = group(shuffled, {k: rng.sample(v, len(v)) for k, v in items})
        assert got.groups == want.groups and got.proposals == want.proposals
        assert got.confirm == want.confirm
    for perm in itertools.permutations(docs[:4]):
        assert group([*perm, docs[4]], table).groups == want.groups


def test_an_acronym_is_never_the_name_while_a_full_variant_exists():
    # "BANKCORP" is the longer text, but an acronym of 2 to 8 capitals: "Bank Co" names the group.
    both = group([doc("a.md", parties=["BANKCORP", "Bank Co"], aliases=[("Bank Co", "BANKCORP")])], {})
    assert [(g.name, g.variants) for g in both.groups] == [("Bank Co", ["BANKCORP", "Bank Co"])]
    # "I.R.S." is longer than "Irs" and has the same key, but is an acronym once its dots are removed.
    dotted = group([doc("a.md", parties=["Irs", "I.R.S."])], {})
    assert [(g.name, g.variants) for g in dotted.groups] == [("Irs", ["I.R.S.", "Irs"])]


def test_alias_edges_are_applied_in_sorted_order_whatever_the_document_order():
    docs = [
        doc("a.md", parties=["AAA", "BBB", "Shared Corp"]),
        doc("b.md", aliases=[("Shared Corp", "AAA")]),
        doc("c.md", aliases=[("Shared Corp", "BBB")]),
    ]
    table = {"X": ["AAA"], "Y": ["BBB"]}
    want = [("X", ["AAA", "Shared Corp"]), ("Y", ["BBB"])]
    for order in itertools.permutations(docs):
        got = group(list(order), table)
        assert [(g.name, g.variants) for g in got.groups] == want


def test_whitespace_in_a_variant_or_a_name_is_collapsed():
    groups = group([doc("a.md", parties=["Acme  Ltd", "Acme\nLtd", " Acme Ltd "])], {})
    assert [(g.name, g.variants) for g in groups.groups] == [("Acme Ltd", ["Acme Ltd"])]
    proposal = group([doc("a.md", proposed=[("party", "Beta\t Corp"), ("party", "Beta   Corp")])], {})
    assert {p.group for p in proposal.proposals} == {"Beta Corp"}


def test_a_value_whose_key_is_empty_is_ignored():
    docs = [
        doc("a.md", parties=[".,", "Acme Ltd"], issuers=["-"], proposed=[("party", "--"), ("issuer", "'")]),
        doc("b.md", parties=["IRS"], aliases=[("..", "IRS"), ("Internal Revenue Service", "..")]),
    ]
    groups = group(docs, {})
    assert [g.name for g in groups.groups] == ["Acme Ltd", "IRS"]
    assert groups.proposals == []
    assert groups.labels(docs[0]) == (["-"], [".,", "Acme Ltd"])


def test_the_confirm_line_always_loads():
    odd = [
        "Acme\x7fLtd",
        "Acme\x00\x1f\x08Ltd",
        'Acme "\\Ltd\\"',
        "Acme\ud800Ltd",
        "Acme Ltdé\U0001f600",
        "Acme\tLtd\n",
    ]
    # a path is written as it is: '[', '?' and '*' are characters of a file's name, not a pattern
    paths = ['x/"odd"\\\x7f.md', "contracts/Supply [signed].pdf", "scans/page?.pdf", "drafts/*final*.docx"]
    proposed = [("issuer", t) for t in odd] + [("party", t) for t in odd]
    docs = [doc(path, proposed=proposed) for path in paths]
    entries = group(docs, {}).proposals
    assert len(entries) == 2 * len(odd) * len(paths)
    assert {entry.path for entry in entries} == set(paths)
    for entry in entries:
        loaded = load_settings(f"[confirm]\n{entry.confirm}\n").confirm
        assert list(loaded) == [entry.path]
        values = loaded[entry.path].issuer if entry.role == "issuer" else loaded[entry.path].parties
        assert values == (entry.text.replace("\ud800", "�"),)
    # each file's merged entry loads too, with every odd name under each role
    merged = group(docs, {}).confirm
    assert [entry.path for entry in merged] == sorted(paths)
    for entry in merged:
        loaded = load_settings(f"[confirm]\n{entry.confirm}\n").confirm
        want = tuple(sorted(text.replace("\ud800", "�") for text in odd))
        assert list(loaded) == [entry.path]
        assert tuple(sorted(loaded[entry.path].issuer)) == tuple(sorted(loaded[entry.path].parties)) == want

@pytest.mark.timing

def test_many_proposals_with_one_key_are_named_once_per_component():
    import time

    docs = [doc(f"d{i}.md", proposed=[("party", spelled("Acme Ltd", i + 16))]) for i in range(8000)]
    start = time.perf_counter()
    got = group(docs, {})
    elapsed = time.perf_counter() - start
    assert len(got.proposals) == 8000 and len({p.group for p in got.proposals}) == 1
    assert elapsed < 1.0

@pytest.mark.timing

def test_grouping_is_near_linear():
    import time

    def run(n):
        docs = [
            doc(
                f"d{i}.md",
                parties=[f"Company {i % 500} Ltd", f"COMPANY {i % 500} LIMITED"],
                aliases=[(f"Company {i % 500} Ltd", f"C{i % 500 % 26}{chr(65 + i % 26)}")],
                proposed=[("party", spelled(f"Prop{i % 5} Ltd", i // 5))],
            )
            for i in range(n)
        ]
        start = time.perf_counter()
        group(docs, {})
        return time.perf_counter() - start

    run(200)
    small, large = run(1000), run(8000)
    assert large < max(small, 0.05) * 8 * 4


def test_nothing_changes_for_an_empty_folder():
    groups = group([], {})
    assert groups.groups == [] and groups.proposals == []
    assert groups.name_of("x") == "x"
    assert groups.labels(doc("a.md")) == ([], [])
