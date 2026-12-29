"""JSON, CSV and XML readers and the registry that finds them."""

import shutil
import time
from pathlib import Path

import pytest

from ragnaroq import evaluate, readers
from ragnaroq.anchors import cite
from ragnaroq.config import Config
from ragnaroq.readers import ReaderRefused, _zip, detect, read_bytes, refused_document

DEMO = Path(__file__).parent.parent / "references" / "demo"
BOMB = (DEMO / "bomb.xml").read_bytes()


def triples(doc):
    return [(line.text, cite(line.anchor), line.role) for line in doc.lines()]


def test_json_keys_are_headings_and_scalars_carry_their_key():
    doc = read_bytes(b'{"deductions": {"80C": {"limit": 150000}}}', "d.json", Config()).document
    assert triples(doc) == [
        ("deductions", "/deductions", "heading"),
        ("80C", "/deductions/80C", "heading"),
        ("limit: 150000", "/deductions/80C/limit", "body"),
    ]
    assert doc.source.format == "json" and doc.title == "deductions"
    assert all(line.status == "accepted" for line in doc.lines())


def test_json_values_render_as_json_shows_them():
    data = b'{"a": true, "b": null, "c": "x", "d": 1.50, "e": ["u", 2]}'
    doc = read_bytes(data, "v.json", Config()).document
    assert [line.text for line in doc.lines()] == ["a: true", "b: null", "c: x", "d: 1.50", "e", "u", "2"]
    assert [cite(line.anchor) for line in doc.lines()][-2:] == ["/e/0", "/e/1"]


def test_json_pointers_are_escaped():
    doc = read_bytes(b'{"a/b": {"c~d": 1}}', "e.json", Config()).document
    assert [cite(line.anchor) for line in doc.lines()] == ["/a~1b", "/a~1b/c~0d"]


def test_a_json_array_of_records_is_a_table():
    data = b'[{"section":"80C","limit":150000},{"section":"80D","limit":25000}]'
    doc = read_bytes(data, "t.json", Config()).document
    (table,) = doc.pages[0].tables
    assert (table.rows, table.columns) == (3, 2)
    assert [c.text for c in table.cells][:2] == ["section", "limit"]
    cells = {cite(line.anchor): line.text for line in doc.lines() if line.role == "table"}
    assert cells["/0/section"] == "80C" and cells["/1/limit"] == "25000"
    assert all(line.status == "accepted" for line in doc.lines())


def test_a_duplicate_json_key_keeps_the_last_and_flags_the_document():
    doc = read_bytes(b'{"limit": 1, "limit": 2}', "d.json", Config()).document
    assert [line.text for line in doc.lines()] == ["limit: 2"]
    assert "json.duplicate-key" in {f.rule for f in doc.flags}


def test_deeply_nested_json_fails_alone():
    data = ("[" * 10_000 + "]" * 10_000).encode()
    with pytest.raises(ReaderRefused, match="nested") as e:
        read_bytes(data, "deep.json", Config())
    assert e.value.rule == "json.too-deep"


def test_brackets_inside_json_strings_do_not_count_as_depth():
    doc = read_bytes(('{"k": "' + "[" * 1000 + '"}').encode(), "s.json", Config()).document
    assert len(list(doc.lines())) == 1


def test_invalid_json_is_refused():
    with pytest.raises(ReaderRefused) as e:
        read_bytes(b'{"a": ', "bad.json", Config())
    assert e.value.rule == "json.invalid"


@pytest.mark.parametrize(
    "raw, flagged",
    [
        ("Section;Amount\n80C;₹1,50,000\n".encode("utf-16"), False),
        ("Section;Amount\nCafé;€12\n".encode("cp1252"), True),
        ("﻿Section,Amount\n80C,150000\n".encode(), False),
    ],
)
def test_csv_encodings(raw, flagged):
    doc = read_bytes(raw, "r.csv", Config()).document
    assert cite(next(doc.lines()).anchor) == "row 1, Section"
    assert ("encoding.guessed" in {f.rule for f in doc.flags}) is flagged


def test_csv_sniffs_the_delimiter_and_builds_one_table():
    doc = read_bytes("Section;Amount\n80C;₹1,50,000\n".encode(), "r.csv", Config()).document
    assert [(line.text, cite(line.anchor)) for line in doc.lines()] == [
        ("Section", "row 1, Section"),
        ("Amount", "row 1, Amount"),
        ("80C", "row 2, Section"),
        ("₹1,50,000", "row 2, Amount"),
    ]
    (table,) = doc.pages[0].tables
    assert (table.rows, table.columns) == (2, 2)


def test_a_csv_cell_with_a_newline_stays_one_cell():
    doc = read_bytes(b'a,b\n"x\ny",z\nq,r\n', "n.csv", Config()).document
    texts = {cite(line.anchor): line.text for line in doc.lines()}
    assert texts["row 2, a"] == "x\ny" and texts["row 3, a"] == "q"


def test_empty_csv_cells_make_no_line():
    doc = read_bytes(b"a,b\n1,\n", "e.csv", Config()).document
    assert [line.text for line in doc.lines()] == ["a", "b", "1"]


def test_xml_elements_are_lines_at_their_paths():
    data = b'<notice id="1"><body><para>One</para><para lang="hi">Two</para></body></notice>'
    doc = read_bytes(data, "n.xml", Config()).document
    assert triples(doc) == [
        ("notice", "/notice", "heading"),
        ("id: 1", "/notice/@id", "body"),
        ("body", "/notice/body", "heading"),
        ("para: One", "/notice/body/para[1]", "body"),
        ("lang: hi", "/notice/body/para[2]/@lang", "body"),
        ("para: Two", "/notice/body/para[2]", "body"),
    ]


def test_an_xml_entity_is_refused():
    with pytest.raises(ReaderRefused) as e:
        read_bytes(BOMB, "bomb.xml", Config())
    assert e.value.rule == "xml.entities"


@pytest.mark.parametrize(
    "encoding", ["GBK", "Shift_JIS", "nope", "utf-88", "hex", "idna", "undefined", "ISO-10646-UCS-4"]
)
def test_an_xml_file_in_an_encoding_that_is_not_read_is_refused_and_says_what_to_do(encoding):
    data = f'<?xml version="1.0" encoding="{encoding}"?><notice>Berth 4 is closed.</notice>'.encode("ascii")
    with pytest.raises(ReaderRefused) as refused:
        read_bytes(data, "notice.xml", Config())
    assert refused.value.rule == "xml.encoding"
    assert "notice.xml declares an encoding that is not read" in refused.value.message
    assert "save it as UTF-8" in refused.value.message


def test_a_refused_document_carries_the_blocking_flag():
    error = ReaderRefused("xml.entities", "Entities are not read.")
    doc = refused_document("bomb.xml", BOMB, error)
    assert not list(doc.lines()) and len(doc.pages) == 1
    (flag,) = doc.flags
    assert (flag.rule, flag.severity, flag.message) == ("xml.entities", "blocking", "Entities are not read.")


def test_unknown_content_is_not_read():
    assert detect("notes.txt", b"hello") is None
    assert detect("fake.xlsx", b"PK\x03\x04junk") is None
    with pytest.raises(ReaderRefused):
        read_bytes(b"hello", "notes.txt", Config())


def test_detect_checks_content_and_extension():
    assert detect("x.bin", b"%PDF-1.7\n") == "pdf"
    assert detect("a.json", b'{"a": 1}') == "json"
    assert detect("a.json", b"not json") is None
    assert detect("a.xml", b"<?xml version='1.0'?><a/>") == "xml"
    assert detect("a.csv", b"a,b\n1,2\n") == "csv"
    assert detect("a.md", b"# Title") == "md"
    assert detect("a.html", b"<html></html>") == "html"


def test_detect_zip_formats_need_their_main_part(tmp_path):
    import zipfile

    def build(*names):
        path = tmp_path / "z.zip"
        with zipfile.ZipFile(path, "w") as z:
            for n in names:
                z.writestr(n, "<x/>")
        return path.read_bytes()

    assert detect("a.docx", build("[Content_Types].xml", "word/document.xml")) == "docx"
    assert detect("a.xlsx", build("[Content_Types].xml", "xl/workbook.xml")) == "xlsx"
    assert detect("a.pptx", build("[Content_Types].xml", "ppt/presentation.xml")) == "pptx"
    assert detect("a.docx", build("[Content_Types].xml")) is None


def rules(item) -> set[str]:
    return {flag.rule for flag in item.flags}


def cut_short(data: bytes) -> bytes:
    return data[: len(data) * 2 // 3]


def newer(data: bytes) -> bytes:
    """The archive, as if the version 25.5 of the format were needed for its first part: Python reads up to 6.3."""
    at = data.index(b"PK\x01\x02") + 6
    return data[:at] + b"\xff" + data[at + 1 :]


def misnamed(data: bytes) -> bytes:
    """The archive, with a name in it that says it is UTF-8 and is not."""
    at = data.index(b"PK\x01\x02")
    return data[: at + 9] + bytes([data[at + 9] | 0x08]) + data[at + 10 : at + 46] + b"\xff" + data[at + 47 :]


@pytest.mark.parametrize("name", ["guide.docx", "rates.xlsx", "deck.pptx"])
@pytest.mark.parametrize("damage", [cut_short, newer, misnamed])
def test_an_office_file_whose_archive_cannot_be_opened_is_called_damaged(name, damage):
    """It was "not a format RAGnaroq reads", or an error of the module that opens archives."""
    data = damage((DEMO / name).read_bytes())
    assert detect(name, data) is None
    with pytest.raises(ReaderRefused) as refused:
        read_bytes(data, name, Config())
    assert refused.value.rule == "file.zip-invalid"
    assert refused.value.message.startswith(f"{name} is damaged or cut short")
    assert refused_document(name, data, refused.value).source.format == name.rpartition(".")[2]
    with pytest.raises(ReaderRefused, match="not a format RAGnaroq reads"):
        read_bytes(data, "archive.zip", Config())
    with pytest.raises(ReaderRefused, match="is not a readable zip archive"):
        _zip.check(data, Config())


def test_reader_versions_names_the_core_readers():
    assert {"json", "csv", "xml"} <= set(readers.READER_VERSIONS)
    assert readers.READER_VERSIONS["xml"]


def test_read_bytes_is_exported():
    import ragnaroq

    assert ragnaroq.read_bytes is read_bytes


def read_or_refuse(data, name, config):
    try:
        return read_bytes(data, name, config)
    except ReaderRefused as error:
        return refused_document(name, data, error)


def test_the_four_demo_files_score_ok():
    report = evaluate.run_exact(DEMO, read_or_refuse)
    by_name = {f.name: f for f in report.files}
    for name in ("deductions.json", "notice.xml", "bomb.xml", "rates.csv"):
        assert by_name[name].ok, (name, by_name[name].error, by_name[name].score)


def test_run_exact_scores_a_refusal_as_that_document():
    report = evaluate.run_exact(DEMO, readers.read_bytes)
    assert {f.name: f.ok for f in report.files}["bomb.xml"]


def test_evaluate_run_scores_a_folder_of_answer_keys(tmp_path):
    for name in ("deductions.json", "bomb.xml"):
        shutil.copy(DEMO / name, tmp_path / name)
        shutil.copy(DEMO / (name + ".expected.jsonl"), tmp_path / (name + ".expected.jsonl"))
    report = evaluate.run(tmp_path, config=Config(), engines=[])
    assert report.exact is not None and report.exact.ok
    markdown = evaluate.to_markdown(report)
    assert "## Exact formats" in markdown and "deductions.json" in markdown
    assert evaluate.write(report, tmp_path / "out")["markdown"].read_text().count("## Exact formats") == 1


def _timed(data, name):
    """The fastest of three reads, with the garbage collector off: its cost grows with everything alive, not with the reader."""
    import gc
    import time

    gc.collect()
    gc.disable()
    try:
        took = []
        for _ in range(3):
            start = time.perf_counter()
            read_bytes(data, name, Config())
            took.append(time.perf_counter() - start)
    finally:
        gc.enable()
    return min(took)


@pytest.mark.timing
def test_a_wide_file_reads_in_linear_time():
    shapes = {
        "w.xml": lambda n: ("<r>" + "<a>x</a>" * n + "</r>").encode(),
        "w.csv": lambda n: ("a,b\n" + "1,2\n" * n).encode(),
        "w.json": lambda n: ("[" + ",".join('{"k": 1}' for _ in range(n)) + "]").encode(),
        "f.json": lambda n: ('{"k": [' + ",".join(["1"] * n) + "]}").encode(),
    }
    for name, make in shapes.items():
        small, big = _timed(make(5_000), name), _timed(make(20_000), name)
        # 4 times the data takes 4 to 5 times as long; quadratic code takes 16 times. The ceiling is
        # generous (idle: 0.2-1 s).
        assert big < 10 and big / max(small, 0.01) < 9, (name, small, big)


@pytest.mark.timing
def test_a_crafted_unterminated_string_does_not_stall_the_depth_check():
    import time

    data = b'{"a":"' + b'\\"' * 200_000
    start = time.perf_counter()
    with pytest.raises(ReaderRefused) as e:
        read_bytes(data, "evil.json", Config())
    assert time.perf_counter() - start < 1
    assert e.value.rule == "json.invalid"


def test_a_huge_json_integer_is_refused_cleanly():
    with pytest.raises(ReaderRefused) as e:
        read_bytes(b'{"a": ' + b"9" * 5000 + b"}", "big.json", Config())
    assert e.value.rule == "json.invalid"


@pytest.mark.parametrize("written", ["1e99999999999999999999", "-2.50E-99999999999999999999"])
def test_a_json_number_with_an_exponent_that_no_number_holds_is_read_as_it_is_written(written):
    data = f'{{"mass": {written}, "rows": [{{"m": {written}}}], "limit": 1.50}}'.encode()
    document = read_bytes(data, "big.json", Config()).document
    assert [line.text for line in document.pages[0].lines] == [
        f"mass: {written}",
        "rows",
        "m",
        written,
        "limit: 1.50",
    ]
    assert document.pages[0].tables[0].cells[1].text == written


def test_half_a_character_in_json_is_marked_and_its_line_flagged():
    """A program that cuts a text between the two halves of an emoji writes one half. It is no character, and
    nothing can be saved of it: the whole file failed."""
    data = rb"""{"note": "Berth 4 is closed \ud83d", "\ude00": {"open": "Berth 5 \ud83d\ude00"},
        "rows": [{"id": 1, "\udc00": "a"}, {"id": 2, "\udc00": "b \ud800"}]}"""
    document = read_bytes(data, "export.json", Config()).document
    lines = document.pages[0].lines
    marked = [(line.text, cite(line.anchor)) for line in lines if "json.half-character" in rules(line)]
    assert marked == [
        ("note: Berth 4 is closed \ufffd", "/note"),
        ("\ufffd", "/\ufffd"),
        ("\ufffd", "/rows/0/\ufffd"),
        ("b \ufffd", "/rows/1/\ufffd"),
    ]
    assert [line.text for line in lines if line.status == "accepted"] == [
        "open: Berth 5 \U0001f600",
        "rows",
        "id",
        "1",
        "a",
        "2",
    ]
    assert [cell.text for cell in document.pages[0].tables[0].cells] == [
        "id",
        "\ufffd",
        "1",
        "a",
        "2",
        "b \ufffd",
    ]
    assert type(document).model_validate_json(document.model_dump_json()) == document


def test_a_truncated_utf16_csv_is_refused_cleanly():
    data = "a,b\n1,2\n".encode("utf-16") + b"\x00"
    with pytest.raises(ReaderRefused) as e:
        read_bytes(data, "odd.csv", Config())
    assert e.value.rule == "csv.invalid"


def test_a_missing_format_library_says_how_to_install_it(monkeypatch):
    import importlib
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("[Content_Types].xml", "<x/>")
        z.writestr("xl/workbook.xml", "<x/>")

    def missing(name, *args):
        raise ModuleNotFoundError("No module named 'openpyxl'", name="openpyxl")

    monkeypatch.setattr(importlib, "import_module", missing)
    with pytest.raises(readers.ReaderUnavailable) as e:
        read_bytes(buffer.getvalue(), "a.xlsx", Config())
    assert "pip install 'ragnaroq[formats]'" in str(e.value)


def test_format_reader_limits_do_not_change_the_pdf_reading_key():
    from dataclasses import replace

    assert (
        Config().reading_sha256()
        == replace(
            Config(), max_cells=5, max_depth=3, max_unzipped_bytes=1, max_zip_entries=1
        ).reading_sha256()
    )


def test_json_depth_scan_handles_escapes_and_brackets_in_strings():
    data = rb'{"a": "x\\", "b": "[[[\"[", "c": [1]}'
    doc = read_bytes(data, "esc.json", Config(max_depth=2)).document
    assert [line.text for line in doc.lines()] == ["a: x\\", 'b: [[["[', "c", "1"]


# --- final review I5: JSON, XML and CSV cut at max_cells and say so, as the other readers do ---------


def _cut(doc, rule):
    flags = [f for f in doc.pages[0].flags if f.rule == rule]
    assert len(flags) == 1 and flags[0].severity == "review", doc.pages[0].flags
    return flags[0]


def test_a_json_file_over_the_cell_limit_is_cut_and_flagged():
    records = b",".join(b'{"a": %d, "b": %d}' % (i, i) for i in range(50))
    data = b'{"title": "Rates", "rows": [' + records + b"]}"
    doc = read_bytes(data, "big.json", Config(max_cells=20)).document
    assert len(list(doc.lines())) == 20
    assert "20" in _cut(doc, "json.line-limit").message
    (table,) = doc.pages[0].tables
    assert {c.text for c in table.cells} == {line.text for line in doc.lines() if line.table_id}
    assert table.rows == 1 + max(c.row for c in table.cells)


def test_a_json_file_at_the_cell_limit_is_not_flagged():
    doc = read_bytes(b'{"a": 1, "b": 2, "c": []}', "x.json", Config(max_cells=3)).document
    assert len(list(doc.lines())) == 3 and doc.pages[0].flags == []


def test_an_xml_file_over_the_cell_limit_is_cut_and_flagged():
    data = b"<rates>" + b"".join(b"<rate>%d</rate>" % i for i in range(50)) + b"</rates>"
    doc = read_bytes(data, "big.xml", Config(max_cells=10)).document
    assert len(list(doc.lines())) == 10
    _cut(doc, "xml.line-limit")


def test_a_csv_file_over_the_cell_limit_is_cut_at_a_row_and_flagged():
    rows = ["Section,Amount,Note"] + [f"80C-{i},{i},note {i}" for i in range(70_000)]
    doc = read_bytes("\n".join(rows).encode(), "big.csv", Config()).document
    (table,) = doc.pages[0].tables
    assert table.rows * table.columns <= Config().max_cells and table.rows == Config().max_cells // 3
    assert len(list(doc.lines())) == table.rows * 3
    _cut(doc, "csv.line-limit")
    from ragnaroq.policy import needs_review

    assert needs_review(doc)


def test_a_csv_row_wider_than_the_cell_limit_is_cut_too():
    doc = read_bytes(("," * 50 + "\nx\n").encode(), "wide.csv", Config(max_cells=10)).document
    (table,) = doc.pages[0].tables
    assert table.rows * table.columns <= 10
    _cut(doc, "csv.line-limit")


def test_json_too_deep_is_still_a_refusal():
    with pytest.raises(ReaderRefused) as refused:
        read_bytes(b"[" * 300 + b"]" * 300, "deep.json", Config())
    assert refused.value.rule == "json.too-deep"


@pytest.mark.timing
@pytest.mark.parametrize("name", ["a", "{}"])
def test_the_names_of_many_columns_take_time_in_line_with_their_number(name):
    """Fault E9: each name was looked for in the list of those before it, so 80,000 columns took half a minute.
    Eight times the columns take 8 times as long, all with one name or each with its own."""

    def seconds(columns: int) -> float:
        data = ",".join(name.format(n) for n in range(columns)).encode()
        times = []
        for _ in range(3):
            start = time.process_time()
            read_bytes(data, "wide.csv", Config())
            times.append(time.process_time() - start)
        return min(times)

    assert seconds(40_000) < 24 * max(seconds(5_000), 0.01)


def test_columns_of_one_name_are_told_apart_by_their_place():
    doc = read_bytes(b"a,a,a (3),a\n1,2,3,4\n", "same.csv", Config()).document
    assert [cite(line.anchor) for line in doc.lines()][4:] == [
        "row 2, a",
        "row 2, a (2)",
        "row 2, a (3)",
        "row 2, a (4)",
    ]
