"""Filters on the chunks' metadata, and `KEY=VALUE` pairs parsed into them."""

import unicodedata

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


@pytest.mark.parametrize(("stored", "wanted"), [("NFC", "NFD"), ("NFD", "NFC")])
def test_a_path_in_another_unicode_form_is_the_same_path(stored, wanted):
    def written(form, text):
        return unicodedata.normalize(form, text)

    chunk = meta(path=written(stored, "caf\u00e9s/r\u00e9sum\u00e9.md"))
    for path in ("caf\u00e9s/r\u00e9sum\u00e9.md", "caf\u00e9s/", "*r\u00e9sum\u00e9.*"):
        assert Filters(path=written(wanted, path)).matches(chunk), path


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


def test_references_and_terms_match_without_regard_to_case():
    # A chunk keeps a reference normalised (the kind word in lower case, `No.` dropped) and a term as the
    # document defines it; a filter that writes either as the document does, or in another case, finds it.
    chunk = meta(references=["section 80C", "notification 1/2026"], terms=["Eligible Taxpayer"])
    for wanted in ("section 80C", "section 80c", "SECTION 80C"):
        assert Filters(references=(wanted,)).matches(chunk), wanted
    for wanted in ("eligible taxpayer", "Eligible Taxpayer", "ELIGIBLE TAXPAYER"):
        assert Filters(terms=(wanted,)).matches(chunk), wanted
    assert not Filters(references=("section 80D",)).matches(chunk)
    assert not Filters(terms=("taxpayer",)).matches(chunk)  # a whole value, never a part of one
    # issuer and parties stay exact: list_documents shows the form they are stored in
    assert not Filters(issuer=("acme ltd",)).matches(meta(issuer=["Acme Ltd"]))


def test_parse_filters_normalises_a_reference_as_the_chunks_keep_it():
    chunk = meta(references=["section 80C", "notification 1/2026"])
    for written, kept in (
        ("Section 80C", "section 80C"),
        ("s. 80C", "section 80C"),
        ("Notification No. 1/2026", "notification 1/2026"),
        ("section 80C", "section 80C"),  # the stored form is kept as it is
        (
            "Section 80C of the Income Tax Act, 1961",
            "Section 80C of the Income Tax Act, 1961",
        ),  # two: as given
        ("Art. 5", "article 5"),
        ("Income Tax Act, 1961", "income tax act, 1961"),
        ("income tax act, 1961", "income tax act, 1961"),
    ):
        assert parse_filters([f"references={written}"]).references == (kept,), written
    assert parse_filters(["references=Section 80C"]).matches(chunk)
    assert parse_filters(["references=Notification No. 1/2026"]).matches(chunk)
    assert parse_filters(["terms=eligible taxpayer"]).terms == ("eligible taxpayer",)  # terms are as given


@pytest.mark.parametrize("key", ["status", "file_type", "kind", "issuer", "parties", "references", "terms"])
def test_a_list_field_given_one_string_is_an_error_not_a_substring_test(key):
    value = "accepted" if key == "status" else "Acme Ltd"
    with pytest.raises(ValueError) as caught:
        Filters(**{key: value})
    assert str(caught.value) == f"{key} takes a tuple of values, such as ({value!r},), not a str"
    made = Filters(**{key: [value]})  # a list is kept as a tuple
    assert getattr(made, key) == (value,) and made == Filters(**{key: (value,)})
    for wrong in ([3], (None,), 3, {"a": 1}):
        with pytest.raises(ValueError, match=f"^{key} takes a tuple of str"):
            Filters(**{key: wrong})


def test_a_str_where_a_tuple_goes_never_matches_part_of_a_value():
    # What a str would have matched before: the letters of a value, not the value.
    for key, given, stored in (
        ("issuer", "Acme Ltd", ["Acme"]),
        ("references", "section 80C of the Act", ["section 80C"]),
        ("kind", "textual", "text"),
    ):
        with pytest.raises(ValueError):
            Filters(**{key: given}).matches(meta(**{key: stored}))


def test_status_is_never_empty_and_holds_only_statuses():
    with pytest.raises(ValueError) as caught:
        Filters(status=())
    assert str(caught.value) == (
        "status needs at least one of accepted, flagged, blocked; pass STATUSES for every status"
    )
    with pytest.raises(ValueError) as caught:
        Filters(status=("all",))
    assert str(caught.value) == "unknown status 'all'; the statuses are accepted, flagged, blocked"
    with pytest.raises(ValueError, match="unknown status 'open'"):
        Filters(status=["accepted", "open"])
    assert Filters(status=["blocked"]).status == ("blocked",)


def test_path_and_dates_take_one_value_of_their_type():
    for fields, message in (
        ({"path": ["a.md"]}, "path takes one str, such as 'notes/', not a list"),
        ({"date_from": "2026-01-01"}, "date_from takes a whole number YYYYMMDD, such as 20260101, not a str"),
        ({"date_to": True}, "date_to takes a whole number YYYYMMDD, such as 20260101, not a bool"),
    ):
        with pytest.raises(ValueError) as caught:
            Filters(**fields)
        assert str(caught.value) == message
