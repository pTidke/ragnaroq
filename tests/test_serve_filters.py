"""Filters on the chunks' metadata, and `KEY=VALUE` pairs parsed into them."""

import pytest

from ragnaroq.serve import Filters, parse_filters

KEYS = "status path file_type kind issuer parties references terms date_from date_to".split()


def meta(**changes):
    """A chunk's metadata, as chunk format 0.4.2 writes the keys a filter reads."""
    metadata = {
        "path": "notes/a.md",
        "file_type": "md",
        "kind": "text",
        "status": "accepted",
        "date_first": 0,
        "date_last": 0,
        "references": [""],
        "terms": [""],
        "issuer": [""],
        "parties": [""],
    }
    metadata.update(changes)
    return metadata


def test_default_filters_drop_blocked():
    assert Filters().matches(meta(status="accepted"))
    assert Filters().matches(meta(status="flagged"))
    assert not Filters().matches(meta(status="blocked"))
    assert Filters(status=("blocked",)).matches(meta(status="blocked"))
    assert not Filters(status=("blocked",)).matches(meta(status="accepted"))


def test_path_exact_prefix_and_glob():
    exact = Filters(path="notes/a.md")
    assert exact.matches(meta(path="notes/a.md"))
    assert not exact.matches(meta(path="notes/a.md.bak"))
    assert not Filters(path="notes").matches(meta(path="notes/a.md"))  # no slash: a path, not a prefix
    prefix = Filters(path="notes/")
    assert prefix.matches(meta(path="notes/a.md")) and prefix.matches(meta(path="notes/deep/b.md"))
    assert not prefix.matches(meta(path="notesx/a.md"))
    glob = Filters(path="*.md")
    assert glob.matches(meta(path="a.md")) and glob.matches(meta(path="notes/deep/b.md"))
    assert not glob.matches(meta(path="data.csv"))
    assert not Filters(path="*.MD").matches(meta(path="a.md"))  # case matters, as in ragnaroq.toml
    assert Filters(path="notes/?.md").matches(meta(path="notes/b.md"))
    assert Filters(path="notes/[ab].md").matches(meta(path="notes/b.md"))
    assert not Filters(path="notes/[ab].md").matches(meta(path="notes/c.md"))


def test_any_of_on_list_keys():
    acme = Filters(issuer=("Acme Ltd",))
    assert acme.matches(meta(issuer=["Beta LLP", "Acme Ltd"]))
    assert not acme.matches(meta(issuer=["Beta LLP"]))
    assert not acme.matches(meta(issuer=[""]))
    assert not Filters(issuer=("",)).matches(meta(issuer=[""]))  # [""] is no name, not a name ""
    assert Filters(parties=("Beta LLP", "Gamma")).matches(meta(parties=["Gamma"]))
    assert Filters(references=("section 10",)).matches(meta(references=["section 10"]))
    assert not Filters(terms=("rent", "lease")).matches(meta(terms=["licence"]))
    assert Filters(kind=("table", "text")).matches(meta(kind="text"))
    assert not Filters(file_type=("pdf",)).matches(meta(file_type="md"))
    both = Filters(issuer=("Acme Ltd",), kind=("table",))  # every key that is set must match
    assert not both.matches(meta(issuer=["Acme Ltd"], kind="text"))
    assert both.matches(meta(issuer=["Acme Ltd"], kind="table"))


def test_date_range_overlap_and_undated_excluded():
    dated = meta(date_first=20260101, date_last=20260331)
    assert Filters(date_from=20260301).matches(dated)
    assert not Filters(date_to=20251231).matches(dated)
    assert Filters(date_from=20251201, date_to=20260115).matches(dated)
    assert Filters(date_from=20260331, date_to=20260331).matches(dated)
    assert not Filters(date_from=20260401).matches(dated)
    undated = meta()
    assert Filters().matches(undated)
    for dates in (
        {"date_from": 19000101},
        {"date_to": 29991231},
        {"date_from": 19000101, "date_to": 29991231},
    ):
        assert not Filters(**dates).matches(undated)


def test_parse_filters_repeats_or_and_status_all():
    assert parse_filters([]) == Filters()
    parsed = parse_filters(
        [
            "issuer=Acme Ltd",
            "issuer=Beta LLP",
            "kind=table",
            "path=notes/",
            "date_from=2026-03-01",
            "date_to=20260331",
            "terms=rent",
            "terms=rent",
        ]
    )
    assert parsed == Filters(
        issuer=("Acme Ltd", "Beta LLP"),
        kind=("table",),
        path="notes/",
        date_from=20260301,
        date_to=20260331,
        terms=("rent",),
    )
    assert parse_filters(["status=blocked"]).status == ("blocked",)
    assert parse_filters(["status=flagged", "status=accepted"]).status == ("flagged", "accepted")
    every = parse_filters(["status=all"])
    assert every.status == ("accepted", "flagged", "blocked")
    assert every.matches(meta(status="blocked"))
    assert parse_filters(["status=accepted", "status=all"]).status == every.status


def test_parse_filters_unknown_key_is_an_error():
    with pytest.raises(ValueError, match="unknown filter key 'colour'") as caught:
        parse_filters(["colour=red"])
    for key in KEYS:
        assert key in str(caught.value)


def test_parse_filters_bad_pairs_are_errors():
    for pairs, message in (
        (["issuer"], "KEY=VALUE"),
        (["=Acme"], "KEY=VALUE"),
        (["issuer="], "no value"),
        (["status=open"], "unknown status 'open'"),
        (["date_from=March 2026"], "YYYY-MM-DD"),
        (["date_to=2026-02-30"], "YYYY-MM-DD"),
        (["path=a/", "path=b/"], "path takes one value"),
    ):
        with pytest.raises(ValueError, match=message) as caught:
            parse_filters(pairs)
        assert "\n" not in str(caught.value)
