"""Safety limits for PDFs you did not choose. Synthetic PDFs only."""

import io
import json
import re
import signal
import subprocess
import sys
from dataclasses import replace

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from ragnaroq import Config, ConversionError, convert, folder, isolation
from ragnaroq.cli import main


@pytest.fixture(scope="module")
def dense_then_plain(tmp_path_factory):
    """Page 1 carries tens of thousands of characters; page 2 one short line."""
    path = tmp_path_factory.mktemp("pdf") / "dense.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    page.setFont("Helvetica", 3)
    for row in range(260):
        page.drawString(10, 830 - row * 3.2, "0123456789 abcdefghij " * 12)
    page.showPage()
    page.setFont("Helvetica", 12)
    page.drawString(72, 760, "This notification shall come into force on the 1st day of April, 2026.")
    page.save()
    return path


def _rules(document):
    return [[flag.rule for flag in page.flags] for page in document.pages]


def test_a_page_with_too_many_characters_is_refused_alone(dense_then_plain):
    document = convert(dense_then_plain, engines=[], config=replace(Config(), max_page_chars=20_000))
    first, second = document.pages
    assert first.kind == "failed" and _rules(document)[0] == ["budget.page-glyphs"]
    assert first.flags[0].severity == "blocking" and "20,000" in first.flags[0].message
    assert second.kind == "native" and second.lines


def test_a_page_that_takes_too_long_is_stopped_and_the_rest_is_read(dense_then_plain):
    document = convert(dense_then_plain, engines=[], config=replace(Config(), page_timeout_seconds=0.3))
    first, second = document.pages
    assert first.kind == "failed" and _rules(document)[0] == ["budget.page-time"]
    # The worker was stopped and started again: the next page is read as usual.
    assert second.kind == "native" and "1st day of April" in second.lines[0].text


@pytest.mark.skipif(sys.platform != "linux", reason="memory limits are enforced on Linux")
def test_a_reader_out_of_memory_fails_the_document_plainly(dense_then_plain):
    with pytest.raises(ConversionError):
        convert(dense_then_plain, engines=[], config=replace(Config(), page_memory_mb=40))


def test_reading_in_process_gives_the_same_result(native_pdf):
    isolated = convert(native_pdf, engines=[])
    in_process = convert(native_pdf, engines=[], config=replace(Config(), isolate_pages=False))
    assert [line.text for line in isolated.lines()] == [line.text for line in in_process.lines()]
    assert [line.box for line in isolated.lines()] == [line.box for line in in_process.lines()]


SCRIPT = """
from ragnaroq import convert
document = convert({path!r}, engines=[])
print("FIRST LINE:", list(document.lines())[0].text)
"""


@pytest.mark.parametrize("how", ["stdin", "file without a main guard"])
def test_convert_works_from_any_kind_of_script(native_pdf, tmp_path, how):
    """The worker must not run the caller's script again, as multiprocessing's spawn
    does: that fails for a script on stdin, and recurses for one with no main guard."""
    script = SCRIPT.format(path=str(native_pdf))
    if how == "stdin":
        command, stdin = [sys.executable, "-"], script
    else:
        path = tmp_path / "unguarded.py"
        path.write_text(script)
        command, stdin = [sys.executable, str(path)], None
    result = subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert "FIRST LINE:" in result.stdout


# Replacing the worker's start-up line lets a test make it misbehave in ways no PDF
# reliably does. `sys.argv[1]` carries the caller's import path.
SETUP = "import json, os, sys; sys.path[:] = json.loads(sys.argv[1]); import ragnaroq.isolation as i; "


def test_a_worker_that_cannot_start_says_why(native_pdf, monkeypatch):
    monkeypatch.setattr(isolation, "_BOOTSTRAP", "raise SystemExit('ragnaroq is not installed here')")
    with pytest.raises(ConversionError) as raised:
        convert(native_pdf, engines=[])
    message = str(raised.value)
    assert "before it could open the PDF" in message and "exited with code 1" in message
    assert "ragnaroq is not installed here" in message and "memory" not in message


@pytest.mark.parametrize("windows", [False, True], ids=["here", "on Windows"])
def test_a_worker_that_dies_on_a_page_fails_that_page_and_says_how(dense_then_plain, monkeypatch, windows):
    if windows:
        monkeypatch.delattr(signal, "SIGKILL")  # it has no such signal
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SETUP + "i.read_one = lambda *a: os._exit(3); i._serve()")
    document = convert(dense_then_plain, engines=[])
    assert _rules(document) == [["page.crashed"], ["page.crashed"]]  # started again for page 2
    assert "exited with code 3 while reading this page" in document.pages[0].flags[0].message


def test_a_library_printing_in_the_worker_does_not_garble_the_pages(native_pdf, monkeypatch):
    monkeypatch.setattr(
        isolation,
        "_BOOTSTRAP",
        SETUP + "real = i.read_one; i.read_one = lambda *a: (print('chatty'), real(*a))[1]; i._serve()",
    )
    chatty = convert(native_pdf, engines=[])
    quiet = convert(native_pdf, engines=[], config=replace(Config(), isolate_pages=False))
    assert [line.text for line in chatty.lines()] == [line.text for line in quiet.lines()]


# ---- damaged PDFs, on which pypdf raises more than its own errors

# Its /Encrypt entry names an object that is nothing but a reference to itself.
DAMAGED = b"""%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >> endobj
5 0 obj 5 0 R endobj
trailer << /Root 1 0 R /Encrypt 5 0 R >>
startxref
0
%%EOF
"""
SOUND = DAMAGED.replace(b" /Encrypt 5 0 R", b"")


def damaged(part: bytes, by: bytes) -> bytes:
    assert SOUND.count(part) == 1
    return SOUND.replace(part, by)


OF_NO_VERSION = b"/Encrypt << /Filter /Standard /V /Cannot#20allocate#20memory >>"


def test_without_its_damage_the_same_pdf_is_read():
    assert [page.kind for page in convert(SOUND, engines=[]).pages] == ["blank"]


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(DAMAGED, id="encryption"),
        pytest.param(damaged(b"/Root 1 0 R", b"/Size 6"), id="trailer"),
        pytest.param(damaged(b"/Catalog", b"/Catalog /AcroForm << /Fields [5 0 R] >>"), id="form"),
        pytest.param(damaged(b"/Catalog", b"/Catalog /Names 5"), id="names"),
        # pypdf quotes it, and an error with these words can also say that the system had no memory
        pytest.param(damaged(b"<< /Type /Pages", b"Cannot allocate memory"), id="words"),
        # so do errors of other kinds: a ValueError, and a NotImplementedError
        pytest.param(damaged(b"startxref\n0", b"startxref\nCannot allocate memory"), id="words for a number"),
        pytest.param(damaged(b"/Root 1 0 R", b"/Root 1 0 R " + OF_NO_VERSION), id="words for a version"),
    ],
)
def test_a_damaged_pdf_could_not_be_parsed_whatever_pypdf_raises(data):
    with pytest.raises(ConversionError) as raised:
        convert(data, engines=[])
    assert str(raised.value) == "The PDF could not be parsed."


def test_a_damaged_pdf_is_one_line_for_convert_and_a_failed_file_for_index(tmp_path, capsys):
    path = tmp_path / "damaged.pdf"
    path.write_bytes(DAMAGED)
    assert main(["convert", str(path), "--out", str(tmp_path / "out"), "--ocr", "none"]) == 1
    assert json.loads(capsys.readouterr().err) == {"error": "The PDF could not be parsed."}
    [entry] = folder.index(tmp_path, Config(), engines=[]).manifest.files
    assert (entry.status, entry.rule) == ("failed", "pdf.unreadable")
    assert entry.error == "The PDF could not be parsed."


# ---- damaged PDFs that pypdf accepts, and on which pdfplumber raises more than its own errors

BOX = b"/MediaBox [0 0 200 200]"
CROPPED = damaged(BOX, BOX + b" /CropBox [0]")  # pdfplumber takes four numbers from every box
# Nothing refers to it, and only pdfminer looks into it.
FILTERED = b"""7 0 obj << /Type /ObjStm /N 1 /First 4 /Length 8 /Filter /Cannot#20allocate#20memory >> stream
8 0 null
endstream endobj
"""
IN_BOTH_MODES = pytest.mark.parametrize("isolated", [True, False], ids=["isolated", "in this process"])


@IN_BOTH_MODES
@pytest.mark.parametrize(
    "data",
    [
        pytest.param(CROPPED, id="crop box"),
        pytest.param(damaged(BOX, BOX + b" /Rotate /A"), id="rotation"),
        pytest.param(damaged(BOX, b"/MediaBox << >>"), id="dictionary"),
        pytest.param(damaged(b"[3 0 R]", b"[3 0 R null]"), id="page tree"),
        # it quotes these words too, and so does pdfminer
        pytest.param(damaged(BOX, b"/MediaBox [0 0 200 (Cannot allocate memory)]"), id="words"),
        pytest.param(damaged(b"trailer", FILTERED + b"trailer"), id="words of a filter"),
    ],
)
def test_a_damaged_pdf_could_not_be_opened_whatever_pdfplumber_raises(data, isolated):
    with pytest.raises(ConversionError, match=r"^The PDF could not be opened \(.+\)\.$") as raised:
        convert(data, engines=[], config=replace(Config(), isolate_pages=isolated))
    assert raised.value.rule == "pdf.unreadable"


def test_a_shortage_that_the_caller_is_handling_is_not_one_of_the_pdf():
    """Python adds to an error the one that is being handled when it is raised."""
    config = replace(Config(), isolate_pages=False)
    with pytest.raises(ConversionError, match="^The PDF could not be opened") as raised:
        try:
            raise MemoryError
        except MemoryError:
            convert(damaged(BOX, b"/MediaBox [0 0 200 (A)]"), engines=[], config=config)
    assert raised.value.rule == "pdf.unreadable"


@IN_BOTH_MODES
def test_a_pdf_that_cannot_be_opened_is_one_line_for_convert_and_a_failed_file_for_index(
    isolated, tmp_path, capsys
):
    path, why = tmp_path / "damaged.pdf", "The PDF could not be opened (IndexError: list index out of range)."
    path.write_bytes(CROPPED)
    options = ["--out", str(tmp_path / "out"), "--ocr", "none", *([] if isolated else ["--no-isolation"])]
    assert main(["convert", str(path), *options]) == 1
    said = capsys.readouterr().err  # the libraries may warn of the file there too
    assert "Traceback" not in said
    assert re.findall(r"\{.*\}", said) == [json.dumps({"error": why})]
    config = replace(Config(), isolate_pages=isolated)
    [entry] = folder.index(tmp_path, config, engines=[]).manifest.files
    assert (entry.status, entry.rule, entry.error) == ("failed", "pdf.unreadable", why)


@pytest.mark.skipif(sys.platform != "linux", reason="memory limits are enforced on Linux")
def test_a_pdf_that_takes_too_much_memory_to_open_is_not_called_damaged(capsys):
    """Its crop box holds a list of a thousand lists ten thousand times. pypdf does not look into it, and pdfplumber
    writes it out, which takes a gigabyte."""
    lists = b"".join(b"%d 0 obj [%s] endobj\n" % (n, b"%d 0 R " % (n + 1) * 10) for n in range(6, 10))
    lists += b"10 0 obj [%s] endobj\n" % (b"[]" * 1000)
    data = damaged(BOX, BOX + b" /CropBox 6 0 R").replace(b"trailer", lists + b"trailer")
    config = replace(Config(), page_memory_mb=256)
    assert [page.kind for page in convert(SOUND, engines=[], config=config).pages] == ["blank"]
    with pytest.raises(ConversionError) as raised:
        convert(data, engines=[], config=config)
    assert raised.value.rule == "budget.open-memory"  # so the next run tries it again
    assert str(raised.value) == "Opening the PDF needed more than 256 MB; it was stopped."
    assert "Traceback" not in capsys.readouterr().err


def test_a_pdf_that_is_refused_before_it_is_parsed_says_why():
    locked = io.BytesIO()
    canvas.Canvas(locked, encrypt="secret").save()
    for data, config, why in (
        (DAMAGED, replace(Config(), max_bytes=100), "The file is larger than the byte budget."),
        (b"A note.", Config(), "The file is not a PDF."),
        (locked.getvalue(), Config(), "The PDF is encrypted."),
    ):
        with pytest.raises(ConversionError) as raised:
            convert(data, engines=[], config=config)
        assert str(raised.value) == why
