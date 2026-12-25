import re

import pytest

from ragnaroq.semantic.overrides import (
    NAME_TABLES,
    TABLES,
    Override,
    OverrideError,
    RoleValues,
    Settings,
    load,
    load_file,
    load_index,
    load_settings,
    match,
)


def test_patterns_and_strategies_load_in_file_order():
    text = '[chunking]\n"faq/*.pdf" = "question-answer"\n"notes/*.md" = { strategy = "sentences", max_chars = 800, min_chars = 100 }\n'
    assert load(text) == [
        Override("faq/*.pdf", "question-answer"),
        Override("notes/*.md", "sentences", 800, 100),
    ]


def test_an_unknown_strategy_names_its_line():
    with pytest.raises(OverrideError, match="line 3: unknown strategy 'faqs'"):
        load('[chunking]\n"a/*.md" = "sentences"\n"faq/*.pdf" = "faqs"\n')


def test_keys_and_limits_are_checked():
    for bad in (
        '{ strategy = "sentences", rows = 2 }',
        '{ strategy = "sentences", max_chars = 100 }',
        '{ strategy = "sentences", max_chars = 800, min_chars = 500 }',
        '{ strategy = "sentences", max_chars = "big" }',
        "{ max_chars = 800 }",
        "3",
    ):
        with pytest.raises(OverrideError, match="line 2"):
            load(f'[chunking]\n"x/*.md" = {bad}\n')


def test_min_chars_may_be_zero_and_half_of_max_chars():
    got = load(
        '[chunking]\n"x" = { strategy = "single", max_chars = 800, min_chars = 400 }\n"y" = { strategy = "single", min_chars = 0 }\n'
    )
    assert [o.min_chars for o in got] == [400, 0]


def test_invalid_toml_stops_with_its_line():
    with pytest.raises(OverrideError, match="line 2"):
        load('[chunking]\n"x" = = 1\n')


@pytest.mark.parametrize("text", ["", "\n\n", "# only a comment\n", "# a\n\n# b\n"])
def test_an_empty_file_or_one_of_comments_has_no_overrides(text):
    assert load(text) == []


@pytest.mark.parametrize(
    ("text", "line", "what"),
    [
        ('[chunkin]\n"a.pdf" = "sentences"\n', 1, "unknown table [chunkin]"),
        ('[chunkings]\n"a.pdf" = "sentences"\n', 1, "unknown table [chunkings]"),
        ('"a.pdf" = "sentences"\n', 1, "unknown key 'a.pdf'"),
        ("# note\n\n[other]\nx = 1\n", 3, "unknown table [other]"),
        ('[chunking]\n"a" = "single"\n[other]\nx = 1\n', 3, "unknown table [other]"),
        ('x = 1\n[chunking]\n"a" = "single"\n', 1, "unknown key 'x'"),
        ("[[tool]]\nx = 1\n", 1, "unknown table [tool]"),
        ("[tool.sub]\nx = 1\n", 1, "unknown table [tool]"),
    ],
)
def test_a_table_or_key_other_than_chunking_is_an_error_naming_its_line(text, line, what):
    with pytest.raises(OverrideError, match=f"^line {line}: {re.escape(what)}") as caught:
        load(text)
    assert "holds only the tables [index], [chunking], [names], [confirm] and [reject]" in str(caught.value)


def test_a_near_miss_of_the_table_name_says_so():
    with pytest.raises(OverrideError, match=r"did you mean \[chunking\]"):
        load('[chunkin]\n"a.pdf" = "sentences"\n')


@pytest.mark.parametrize(
    "text",
    [
        '[chunking]\nfaq.pdf = "sentences"\n',
        '[chunking]\n"a.md" = "single"\nfaq.pdf = "sentences"\n',
        '[chunking]\nfaq.pdf = { strategy = "sentences" }\n',
    ],
)
def test_an_unquoted_pattern_with_a_dot_says_it_must_be_quoted(text):
    with pytest.raises(OverrideError, match=r"must be quoted") as caught:
        load(text)
    assert caught.value.args[0].startswith("line ")


def test_an_unquoted_pattern_with_a_slash_says_it_must_be_quoted():
    with pytest.raises(OverrideError, match=r"^line 2: .*must be quoted"):
        load('[chunking]\nfaq/*.pdf = "sentences"\n')


def test_a_toml_error_outside_chunking_has_no_quoting_hint():
    with pytest.raises(OverrideError) as caught:
        load('x y = 1\n[chunking]\n"a" = "single"\n')
    assert "quoted" not in str(caught.value)


def test_a_missing_file_has_no_overrides(tmp_path):
    assert load_file(tmp_path / "ragnaroq.toml") == []
    (tmp_path / "ragnaroq.toml").write_text('[chunking]\n"a" = "single"\n')
    assert load_file(tmp_path / "ragnaroq.toml") == [Override("a", "single")]


def test_the_first_matching_pattern_wins():
    found = load('[chunking]\n"faq/*.pdf" = "question-answer"\n"*.pdf" = "sentences"\n')
    assert match(found, "faq/a.pdf").strategy == "question-answer"
    assert match(found, "other/a.pdf").strategy == "sentences"
    assert match(found, "a.md") is None
    assert match(found, "FAQ/a.pdf").strategy == "sentences"


def test_the_key_is_stable_json_of_the_fields():
    assert (
        Override("a", "single", 800).key()
        == '{"max_chars": 800, "min_chars": null, "pattern": "a", "strategy": "single"}'
    )


def test_min_chars_is_checked_against_the_overrides_own_max_chars():
    ok = load('[chunking]\n"x" = { strategy = "single", max_chars = 800, min_chars = 400 }\n')
    assert ok[0].min_chars == 400
    with pytest.raises(OverrideError, match="line 2: min_chars"):
        load('[chunking]\n"x" = { strategy = "single", max_chars = 800, min_chars = 401 }\n')


def test_min_chars_without_max_chars_is_checked_against_chunk_chars():
    assert load('[chunking]\n"x" = { strategy = "single", min_chars = 600 }\n')[0].min_chars == 600
    with pytest.raises(OverrideError, match="line 2: min_chars"):
        load('[chunking]\n"x" = { strategy = "single", min_chars = 601 }\n')
    with pytest.raises(OverrideError, match="line 2: min_chars"):
        load('[chunking]\n"x" = { strategy = "single", min_chars = 1500 }\n')
    assert load('[chunking]\n"x" = { strategy = "single", min_chars = 1500 }\n', chunk_chars=3000)
    with pytest.raises(OverrideError, match="line 2"):
        load('[chunking]\n"x" = { strategy = "single", min_chars = 301 }\n', chunk_chars=600)


def test_load_file_passes_chunk_chars(tmp_path):
    (tmp_path / "ragnaroq.toml").write_text('[chunking]\n"a" = { strategy = "single", min_chars = 1500 }\n')
    with pytest.raises(OverrideError, match="line 2"):
        load_file(tmp_path / "ragnaroq.toml")
    assert load_file(tmp_path / "ragnaroq.toml", chunk_chars=4000)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ('[chunking]\n"é/*.md" = "bad"\n', 2),
        ("[chunking]\n'a/*.md' = \"single\"\n'é' = \"bad\"\n", 3),
        ('# note\n\n[chunking]\n"a" = "single"\nnotes = "bad"\n', 5),
        ('[chunking]\n"a" = "single"\na.b = "bad"\n', 3),
        ('[chunking]\n"a" = "single"\n"é".b = "bad"\n', 3),
        ('[chunking]\n"a" = "single"\n[chunking."pat/*.md"]\nstrategy = "bad"\n', 3),
        ('[chunking]\n"a" = "single"\n[chunking.bare]\nstrategy = "bad"\n', 3),
        ('# other\n\n[chunking]\n"x" = "bad"\n', 4),
    ],
)
def test_the_line_of_a_bad_key_is_found_in_every_shape(text, line):
    with pytest.raises(OverrideError, match=f"^line {line}:"):
        load(text)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ('[chunking]\n"a.md" = "single"\n"b.md" = "sentences', 3),
        ('[chunking]\n"a.md" = ', 2),
        ('[chunking]\n"a.md" = "single"\n"a.md" = "single"', 3),
        ('[chunking]\n"a.md" = """open\n\n', 2),
    ],
)
def test_an_error_at_the_end_of_the_file_names_its_last_line(text, line):
    with pytest.raises(OverrideError, match=f"^line {line}:"):
        load(text)


NAMES = (
    '[names]\n"Central Board of Direct Taxes" = ["CBDT", "C.B.D.T."]\n'
    '[confirm]\n"circulars/c-7.pdf" = { issuer = ["CBDT"] }\n'
    '[reject]\n"contracts/acme.docx" = { parties = ["Gamma plc"] }\n'
)


def test_the_three_name_tables_load():
    s = load_settings(NAMES)
    assert TABLES == ("index", "chunking", *NAME_TABLES)
    assert NAME_TABLES == ("names", "confirm", "reject")
    assert s.names == {"Central Board of Direct Taxes": ("CBDT", "C.B.D.T.")}
    assert s.confirm["circulars/c-7.pdf"] == RoleValues(issuer=("CBDT",))
    assert s.reject["contracts/acme.docx"].parties == ("Gamma plc",)
    assert s.reject["contracts/acme.docx"].issuer == ()
    assert s.chunking == [] and s.text == NAMES


def test_settings_with_all_four_tables_and_load_still_returns_the_chunking_list():
    text = '[chunking]\n"a.md" = "single"\n' + NAMES
    assert load_settings(text).chunking == [Override("a.md", "single")]
    assert load(text) == [Override("a.md", "single")]
    assert Settings() == Settings([], {}, {}, {}, "")


def test_line_of_gives_the_line_of_an_entry_in_each_table():
    s = load_settings(NAMES)
    assert s.line_of("names", "Central Board of Direct Taxes") == 2
    assert s.line_of("confirm", "circulars/c-7.pdf") == 4
    assert s.line_of("reject", "contracts/acme.docx") == 6
    assert s.line_of("reject", "absent.pdf") == 5  # not found: the table's header, never 1


def test_any_other_table_is_still_an_error_naming_its_line():
    with pytest.raises(
        OverrideError, match=r"line 1: unknown table \[aliases\]; ragnaroq.toml holds only the tables"
    ):
        load_settings("[aliases]\nx = 1\n")
    with pytest.raises(OverrideError, match=r"did you mean \[names\]"):
        load_settings("[name]\nx = 1\n")
    with pytest.raises(OverrideError, match=r"did you mean \[confirm\]"):
        load_settings("[confirms]\nx = 1\n")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('[names]\n"A" = ["X"]\n"B" = ["X"]\n', 'line 3: "X" is listed under two names'),
        ('[names]\n"A" = ["B"]\n"B" = ["Y"]\n', 'line 3: "B" is listed under two names'),
        ('[names]\n"B" = ["Y"]\n"A" = ["B"]\n', 'line 3: "B" is listed under two names'),
        ("[names]\nA = 3\n", "line 2: expected a list of names"),
        ('[names]\nA = ["x", 4]\n', "line 2: expected a list of names"),
        (
            '[confirm]\n"a.pdf" = { issuers = ["X"] }\n',
            "line 2: unknown key 'issuers'; the keys are issuer, parties",
        ),
        ('[reject]\n"a.pdf" = { parties = "X" }\n', "line 2: parties must be a list of names"),
        ('[confirm]\n"a.pdf" = { issuer = [1] }\n', "line 2: issuer must be a list of names"),
        ('[confirm]\n"a.pdf" = "X"\n', "line 2: expected a table"),
        (
            '[confirm]\n"ok.pdf" = { issuer = ["X"] }\n\n[confirm."b.pdf"]\nparty = ["X"]\n',
            "line 4: unknown key 'party'",
        ),
    ],
)
def test_a_wrong_name_table_entry_names_its_line(text, message):
    with pytest.raises(OverrideError, match=f"^{message}"):
        load_settings(text)


@pytest.mark.parametrize("table", ["confirm", "reject"])
@pytest.mark.parametrize(
    "path", ["a/*.pdf", "a?.pdf", "a[1].pdf", "contracts/Supply [signed].pdf", "scans/[!x]*?.pdf"]
)
def test_a_key_holding_a_pattern_character_is_the_literal_path_it_is(table, path):
    # keys are looked up exactly, so '*', '?' and '[' are only characters of a file's name
    text = f'[{table}]\n"other.pdf" = {{ parties = ["Y"] }}\n"{path}" = {{ issuer = ["X"] }}\n'
    settings = load_settings(text)
    assert getattr(settings, table) == {
        "other.pdf": RoleValues(parties=("Y",)),
        path: RoleValues(issuer=("X",)),
    }
    assert settings.line_of(table, path) == 3


def test_a_name_listed_under_itself_is_not_a_conflict():
    assert load_settings('[names]\n"A" = ["A", "B"]\n').names == {"A": ("A", "B")}


FOLDED = "once case, punctuation and the short form of a legal suffix are set aside"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        # two variants that grouping folds to one key, under two names: one would take the other's documents
        (
            '[names]\n"Internal Revenue Service" = ["IRS"]\n"Inland Revenue" = ["I.R.S."]\n',
            f'line 3: "I.R.S." is "IRS" of line 2 {FOLDED}',
        ),
        # two table names with one key
        (
            '[names]\n"Acme Ltd" = []\n"ACME LIMITED" = []\n',
            f'line 3: "ACME LIMITED" is "Acme Ltd" of line 2 {FOLDED}',
        ),
        (
            '[names]\n"Acme Ltd" = ["Acme"]\n\n"Beta" = ["B"]\n"ACME LIMITED" = ["A.C.M.E."]\n',
            f'line 5: "ACME LIMITED" is "Acme Ltd" of line 2 {FOLDED}',
        ),
        # a table name whose key is another entry's variant's key, in either order
        (
            '[names]\n"Revenue Board" = ["Acme Inc."]\n"ACME INCORPORATED" = ["Acme"]\n',
            f'line 3: "ACME INCORPORATED" is "Acme Inc." of line 2 {FOLDED}',
        ),
        (
            '[names]\n"ACME INCORPORATED" = ["Acme"]\n"Revenue Board" = ["Acme Inc."]\n',
            f'line 3: "Acme Inc." is "ACME INCORPORATED" of line 2 {FOLDED}',
        ),
        # the line of each entry is found however its key is written
        (
            "# names\n[names]\n'Internal Revenue Service' = ['IRS']\nInland = ['I.R.S.']\n",
            f'line 4: "I.R.S." is "IRS" of line 3 {FOLDED}',
        ),
    ],
)
def test_two_entries_that_fold_to_one_name_are_an_error_naming_both_lines(text, message):
    with pytest.raises(OverrideError, match=f"^{re.escape(message)}"):
        load_settings(text)


def test_a_name_and_its_own_variants_may_fold_to_one_key():
    text = '[names]\n"Internal Revenue Service" = ["IRS", "I.R.S.", "irs"]\n"Acme Ltd" = ["ACME LIMITED", "Acme"]\n'
    assert load_settings(text).names == {
        "Internal Revenue Service": ("IRS", "I.R.S.", "irs"),
        "Acme Ltd": ("ACME LIMITED", "Acme"),
    }


def test_spellings_that_fold_to_nothing_reach_no_group_and_are_no_clash():
    # grouping drops a name whose key is empty, so two such variants under two names merge nothing
    assert load_settings('[names]\n"A" = ["..."]\n"B" = ["-"]\n').names == {"A": ("...",), "B": ("-",)}


def test_an_exact_duplicate_keeps_its_message():
    with pytest.raises(OverrideError, match='^line 3: "X" is listed under two names$'):
        load_settings('[names]\n"A" = ["X"]\n"B" = ["X"]\n')


def repeated(line: int, path: str, first: int, table: str = "confirm") -> str:
    """The message for a path that `[table]` holds twice."""
    message = (
        f"line {line}: {path} is already in [{table}], at line {first}; a file takes one entry, with all its "
        f"names, as {path} = {{ issuer = [...], parties = [...] }}"
    )
    if table == "confirm":
        message += ' (the folder\'s .ragnaroq/metadata.json gives that entry for each file, under "confirm")'
    return message


@pytest.mark.parametrize(
    ("text", "message"),
    [
        # two proposal lines of one file pasted together: the same role, or an issuer and a party
        (
            '[confirm]\n"a.docx" = { parties = ["X"] }\n"a.docx" = { parties = ["Y"] }\n',
            repeated(3, '"a.docx"', 2),
        ),
        (
            '[confirm]\n"a.docx" = { issuer = ["X"] }\n"a.docx" = { parties = ["Y"] }\n',
            repeated(3, '"a.docx"', 2),
        ),
        # [reject] too, with other lines between; it has no folder entry to point to
        (
            '[reject]\n"a.docx" = { parties = ["X"] }\n\n# again\n"b.md" = { parties = ["Z"] }\n'
            '"a.docx" = { parties = ["Y"] }\n',
            repeated(6, '"a.docx"', 2, "reject"),
        ),
        # the key written in two ways is still one path
        (
            "[confirm]\n'a.docx' = { parties = ['X'] }\n\"a.docx\" = { parties = ['Y'] }\n",
            repeated(3, '"a.docx"', 2),
        ),
        # a value over several lines: the repeat is named at its key's line, not where TOML stopped
        (
            '[confirm]\n"a.docx" = { parties = ["X"] }\n"a.docx" = { parties = [\n  "Y",\n] }\n',
            repeated(3, '"a.docx"', 2),
        ),
        # a [confirm."path"] table and an entry, in either order
        (
            '[confirm."a.docx"]\nparties = ["X"]\n\n[confirm]\n"a.docx" = { parties = ["Y"] }\n',
            repeated(5, '"a.docx"', 1),
        ),
        (
            '[confirm]\n"a.docx" = { parties = ["X"] }\n\n[confirm."a.docx"]\nparties = ["Y"]\n',
            repeated(4, '"a.docx"', 2),
        ),
        # dotted keys may build one entry over two lines; an entry after them repeats the path
        ('[confirm]\n"a.docx".parties = ["X"]\n"a.docx" = { issuer = ["Y"] }\n', repeated(3, '"a.docx"', 2)),
        (
            '[confirm]\n"a.docx".parties = ["X"]\n"a.docx".issuer = ["Y"]\n'
            '"b.md" = { parties = ["X"] }\n"b.md" = { parties = ["Y"] }\n',
            repeated(5, '"b.md"', 4),
        ),
        # the same path in [reject] is no repeat of it in [confirm]
        (
            '[chunking]\n"*.md" = "single"\n[reject]\n"a.docx" = { parties = ["X"] }\n[confirm]\n'
            '"a.docx" = { parties = ["X"] }\n"a.docx" = { parties = ["Y"] }\n',
            repeated(7, '"a.docx"', 6),
        ),
        # a [confirm."path"] table and a dotted key under [confirm] after it
        (
            '[confirm."a.docx"]\nparties = ["X"]\n[confirm]\n"a.docx".issuer = ["Y"]\n',
            repeated(4, '"a.docx"', 1),
        ),
        # an entry, then a dotted key that adds to it
        ('[confirm]\n"a.docx" = { parties = ["X"] }\n"a.docx".issuer = ["Y"]\n', repeated(3, '"a.docx"', 2)),
        # a bare dotted key whose second part is a role: a file named "notes"
        ('[confirm]\nnotes.parties = ["X"]\nnotes.parties = ["Y"]\n', repeated(3, '"notes"', 2)),
        # lines are counted as TOML counts them: a NEL, LS or PS in an earlier key is no line break
        (
            '[confirm]\n"a\u0085b.md" = { parties = ["X"] }\n"c\u2028d.md" = { parties = ["X"] }\n'
            '"e.md" = { parties = ["X"] }\n"e.md" = { parties = ["Y"] }\n',
            repeated(5, '"e.md"', 4),
        ),
        # the path is shown quoted, as it would be written
        (
            '[confirm]\n"x/\\"odd\\" [1].md" = { parties = ["X"] }\n"x/\\"odd\\" [1].md" = { parties = ["Y"] }\n',
            repeated(3, '"x/\\"odd\\" [1].md"', 2),
        ),
    ],
)
def test_a_path_repeated_in_confirm_or_reject_names_both_lines_and_says_to_merge(text, message):
    with pytest.raises(OverrideError) as caught:
        load_settings(text)
    assert str(caught.value) == message


@pytest.mark.parametrize(
    "text",
    [
        '[names]\n"A" = ["B"]\n"A" = ["C"]\n',  # another table keeps the TOML message
        '[confirm]\n"a" = { parties = ["X"] }\n[confirm]\n"b" = { parties = ["X"] }\n',  # a table, not a path
        '[confirm]\n"a" = { parties = ["X"], parties = ["Y"] }\n',  # a role twice inside one entry
        '[confirm]\n"a".parties = ["X"]\n"a".issuer = ["Y" \n',  # a syntax error after a legal dotted pair
    ],
)
def test_an_error_that_repeats_no_path_keeps_the_toml_message(text):
    with pytest.raises(OverrideError) as caught:
        load_settings(text)
    assert re.match(r"line \d+: ", str(caught.value)) and "already in" not in str(caught.value)


def test_dotted_keys_that_build_one_entry_over_two_lines_still_load():
    loaded = load_settings('[confirm]\n"a.docx".parties = ["X"]\n"a.docx".issuer = ["Y"]\n').confirm
    assert loaded == {"a.docx": RoleValues(issuer=("Y",), parties=("X",))}


@pytest.mark.parametrize(
    ("text", "line", "hint"),
    [
        ('[names]\nA.B = ["x"]\n', 2, 'must be quoted, as "Central Board of Direct Taxes"'),
        ('[confirm]\nfaq.pdf = { issuer = ["X"] }\n', 2, 'must be quoted, as "circulars/c-7.pdf"'),
        ('[reject]\ndocs/a.pdf = { issuer = ["X"] }\n', 2, 'must be quoted, as "contracts/acme.docx"'),
        ('[confirm]\nfaq.pdf = { issuer = ["X"] }\n', 2, "must be quoted"),
        ('[chunking]\nfaq.pdf = "sentences"\n', 2, 'must be quoted, as "faq.pdf" = "sentences"'),
        # a bare dotted path written twice is no repeat of the path "notes": the path must be quoted
        ('[confirm]\nnotes.md = { parties = ["X"] }\nnotes.md = { issuer = ["Y"] }\n', 3, "must be quoted"),
        ('[reject]\nnotes.md.parties = ["X"]\nnotes.md.parties = ["Y"]\n', 3, "must be quoted"),
    ],
)
def test_a_bare_dotted_or_slashed_key_in_any_table_gets_the_quote_hint(text, line, hint):
    with pytest.raises(OverrideError, match=f"^line {line}: .*{re.escape(hint)}"):
        load_settings(text)


def test_a_toml_error_in_a_name_table_gets_the_hint_and_one_outside_gets_none():
    with pytest.raises(OverrideError, match=r"^line 2: .*must be quoted"):
        load_settings('[names]\ndocs/x = ["y"]\n')
    with pytest.raises(OverrideError) as caught:
        load_settings('x y = 1\n[names]\n"a" = ["b"]\n')
    assert "quoted" not in str(caught.value)


def test_a_name_table_that_is_not_a_table_names_its_line():
    with pytest.raises(OverrideError, match=r"^line 1: \[names\] must be a table"):
        load_settings("names = 1\n")
    with pytest.raises(OverrideError, match=r"^line 2: \[reject\] must be a table"):
        load_settings('# x\n[[reject]]\n"a.pdf" = 1\n')


@pytest.mark.timing
def test_line_of_answers_from_one_index_so_thousands_of_lookups_are_fast():
    import time

    lines = ['[confirm]\n"a.md" = { issuer = ["X"] }\n']
    lines += [f'"gone/{n}.pdf" = {{ issuer = ["X"] }}\n' for n in range(5000)]
    text = "".join(lines)
    s = load_settings(text)
    began = time.monotonic()
    found = [s.line_of("confirm", f"folder/{n}.pdf") for n in range(5000)]  # none of them is in the file
    assert time.monotonic() - began < 0.5
    assert found == [1] * 5000  # not found: the table's header
    assert [s.line_of("confirm", f"gone/{n}.pdf") for n in (0, 77, 4999)] == [3, 80, 5002]
    assert s.line_of("confirm", "a.md") == 2


@pytest.mark.parametrize(
    "text",
    [
        '[confirm]\n"a" = { issuer = ["X"] }\n\'é\' = { parties = ["Y"] }\n"é".b = 1\n',
        '# note\n\n[confirm]\n"a" = { issuer = ["X"] }\n[reject]\n"a" = { parties = ["Y"] }\n',
        '[confirm]\n"a" = { issuer = ["X"] }\n[confirm."pat/x.md"]\nissuer = ["X"]\n[confirm.bare]\nissuer = ["X"]\n',
        '[reject]\n"b" = { parties = ["Y"] }\n[confirm]\n"b" = { issuer = ["X"] }\n"b" = { issuer = ["Z"] }\n',
    ],
)
def test_the_index_gives_the_line_the_scan_gives(text):
    from ragnaroq.semantic.overrides import _line_of

    s = Settings(text=text)
    for table in ("confirm", "reject", "names"):
        for key in ("a", "é", "b", "pat/x.md", "bare", "absent"):
            assert s.line_of(table, key) == _line_of(text, key, table), (table, key)


@pytest.mark.parametrize("table", ["reject", "confirm"])
def test_a_table_header_the_index_does_not_take_ends_the_current_table(table):
    from ragnaroq.semantic.overrides import _line_of

    text = f'[{table}]\n[{table}.\'a.md\']\n"b.md" = ["X"]'  # line 3 is under [table.'a.md'], not [table]
    s = Settings(text=text)
    assert s.line_of(table, "b.md") == _line_of(text, "b.md", table) == 1
    assert s.line_of(table, "a.md") == _line_of(text, "a.md", table) == 2


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"])
@pytest.mark.parametrize(
    "before",
    [
        '"x{0}y{0}z" = 1\n',  # an earlier quoted key
        "# a note{0}over{0}three parts\n",  # an earlier comment
    ],
)
def test_a_nel_ls_or_ps_earlier_in_the_file_keeps_the_quote_hint_and_its_line(separator, before):
    # TOML breaks lines only at a line feed: the error and its table are on the lines TOML names
    text = before.format(separator) + '[confirm]\ndocs/a.pdf = { issuer = ["X"] }\n'
    with pytest.raises(OverrideError, match=r'^line 3: .*must be quoted, as "circulars/c-7.pdf"'):
        load_settings(text)
    # a bare dotted path set twice, its shown line the one TOML stopped on
    text = (
        before.format(separator)
        + '[confirm]\nother.md = { issuer = ["X"] }\nnotes.md = { parties = ["X"] }\n'
    )
    text += 'notes.md = { issuer = ["Y"] }\n'
    with pytest.raises(OverrideError, match=r"^line 5: .*must be quoted"):
        load_settings(text)


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"])
def test_a_nel_ls_or_ps_in_an_earlier_key_moves_no_line_an_entry_error_names(separator):
    text = f'[confirm]\n"a{separator}b.md" = {{ parties = ["X"] }}\nfaq.pdf = {{ issuer = ["X"] }}\n'
    with pytest.raises(OverrideError, match=r"^line 3: unknown key 'pdf'.*must be quoted"):
        load_settings(text)
    text = f'[confirm]\n"a{separator}b.md" = {{ parties = ["X"] }}\n"c.md" = {{ parties = ["X"] }}\n'
    s = load_settings(text)
    assert s.line_of("confirm", "c.md") == 3
    assert s.line_of("confirm", "a\u0085b.md".replace("\u0085", separator)) == 2
    with pytest.raises(OverrideError, match=r"^line 2: unknown table \[other\]"):
        load_settings(f"# a{separator}b\n[other]\nx = 1\n")


# ---------------------------------------------------------------- [index]


def test_the_index_table_holds_options_of_the_command():
    text = '[index]\nlang = "eng+hin"\ntrust-native = true\nembed = false\n[chunking]\n"a.md" = "single"\n'
    assert load_settings(text).index == {"lang": "eng+hin", "trust-native": True, "embed": False}
    assert load_index(text) == load_settings(text).index
    assert load_index("") == load_settings("").index == {}


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ("lang = 3", 'lang must be languages joined by +, such as "eng+hin"'),
        ('lang = "eng+"', 'lang must be languages joined by +, such as "eng+hin"'),
        ('dpi = "300"', "dpi must be a whole number"),
        ("dpi = 0", "dpi must be 1 or more"),
        ('ocr = "tesseract"', 'ocr must be "auto" or "none"'),
        ("ocr = false", 'ocr must be "auto" or "none"'),
        ('trust-native = "yes"', "trust-native must be true or false"),
        ("semantic = 1", "semantic must be true or false"),
        ("embed = []", "embed must be true or false"),
        ('embed-model = "gpt"', "embed-model must be one of "),
        ("chunk-chars = 100", "chunk-chars = 100 is outside 200 to 4000"),
        ("chunk-chars = 800.0", "chunk-chars must be a whole number"),
        ("jobs = -1", "jobs must be 0 or more"),
        ("jobs = true", "jobs must be a whole number"),
        (
            "trust_native = true",
            "unknown key 'trust_native' (did you mean trust-native?); the keys are lang, ",
        ),
        ('exclude = ["a"]', "unknown key 'exclude'; the keys are lang, dpi, ocr, trust-native, semantic, "),
        ("fresh = true", "unknown key 'fresh'; the keys are "),
    ],
)
def test_a_mistake_in_the_index_table_names_its_line(entry, message):
    text = f'[chunking]\n"a.md" = "single"\n\n[index]\n# a comment\n{entry}\n'
    for load_it in (load_settings, load_index):
        with pytest.raises(OverrideError, match=f"^line 6: {re.escape(message)}"):
            load_it(text)


def test_an_index_that_is_no_table_and_toml_that_is_not_valid_name_their_line():
    with pytest.raises(OverrideError, match=r"^line 2: \[index\] must be a table"):
        load_index("# x\nindex = 1\n")
    for load_it in (load_settings, load_index):
        with pytest.raises(OverrideError, match=r"^line 2: "):
            load_it("[index]\nlang = eng+hin\n")


def test_two_ways_to_write_one_path_are_an_error():
    """The two are one name (NFC), so the second entry would be left out without a word."""
    text = '[confirm]\n"caf\u00e9.md" = { issuer = ["X"] }\n"cafe\u0301.md" = { parties = ["Y"] }\n'
    with pytest.raises(OverrideError, match=r"^line 3: .* is already in \[confirm\], at line 2"):
        load_settings(text)
