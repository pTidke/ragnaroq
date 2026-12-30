"""Safety limits for PDFs you did not choose. Synthetic PDFs only."""

import io
import json
import os
import re
import select
import signal
import subprocess
import sys
import time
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


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no limit of memory")
def test_a_reader_out_of_memory_fails_the_document_plainly(dense_then_plain):
    with pytest.raises(ConversionError):  # 1 MB: on macOS it is beside what the worker has from the start
        convert(dense_then_plain, engines=[], config=replace(Config(), page_memory_mb=1))


def ended_by_macos(rule: str, said: str) -> bool:
    """Whether macOS ended a reader that had no memory left, before it could say so: with Python 3.13 and 3.14 the
    allocator of macOS 26 does."""
    return sys.platform == "darwin" and rule == "reader.killed" and "was killed by SIGTRAP" in said


class OnAMac:
    """`resource` as it is on macOS, which takes no limit below the address space that a process has from the start:
    32 GB on an Intel processor and some 400 GB on one of Apple's own, nearly all of it only reserved."""

    RLIMIT_AS, RLIM_INFINITY = 5, 2**63 - 1

    def __init__(self, has: int, soft: int = RLIM_INFINITY, hard: int = RLIM_INFINITY):
        self.has, self.limits = has, (soft, hard)

    def getrlimit(self, which):
        return self.limits

    def setrlimit(self, which, limits):
        if limits[0] > limits[1] or limits[0] < self.has:
            raise ValueError("current limit exceeds maximum limit")
        if limits[1] > self.limits[1]:
            raise ValueError("not allowed to raise maximum limit")
        self.limits = limits


MB, GB = 2**20, 2**30


@pytest.mark.parametrize("has", [32 * GB + 12_345, 415 * GB])
def test_on_macos_the_memory_limit_counts_from_what_a_process_has(has, monkeypatch):
    mac = OnAMac(has)
    monkeypatch.setitem(sys.modules, "resource", mac)
    isolation._limit_memory(2048)
    soft, hard = mac.limits
    assert soft == hard and has + 2048 * MB <= soft <= has + 2049 * MB


@pytest.mark.parametrize(
    "soft, hard", [(401 * GB, 402 * GB), (401 * GB, OnAMac.RLIM_INFINITY), (401 * GB,) * 2]
)
def test_on_macos_a_lower_limit_of_the_users_own_stays(soft, hard, monkeypatch):
    mac = OnAMac(400 * GB, soft, hard)
    monkeypatch.setitem(sys.modules, "resource", mac)
    isolation._limit_memory(2048)
    assert mac.limits == (401 * GB, 401 * GB)


def test_a_system_that_takes_no_memory_limit_is_left_as_it_is(monkeypatch):
    mac = OnAMac(2**63, soft=5 * GB)
    monkeypatch.setitem(sys.modules, "resource", mac)
    isolation._limit_memory(2048)
    assert mac.limits == (5 * GB, OnAMac.RLIM_INFINITY)


def test_no_command_loads_the_library_that_reads_pdfs_before_it_reads_one():
    """It takes as long to load as the rest of ragnaroq, which a search would wait for. And the worker loads it
    after its memory limit is set."""
    code = "import sys, ragnaroq.cli, ragnaroq.isolation, ragnaroq.serve.search; print(*sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    loaded = {name.partition(".")[0] for name in done.stdout.split()}
    assert "ragnaroq" in loaded and not loaded & {"pdfplumber", "pdfminer", "pypdf", "pypdfium2"}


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


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signal")
@pytest.mark.parametrize(
    "system, page, whole",
    [("darwin", "reader.killed", "reader.killed"), ("linux", "page.crashed", "pdf.unreadable")],
)
def test_macos_ends_a_reader_that_is_out_of_memory_with_a_signal_of_its_own(
    native_pdf, monkeypatch, system, page, whole
):
    """The allocator of macOS 26 does not answer that no memory is left: it ends the process, with SIGTRAP."""
    monkeypatch.setattr(sys, "platform", system)
    ended = "lambda *a: os.kill(os.getpid(), 5)"
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SETUP + f"i.read_one = {ended}; i._serve()")
    [flag] = convert(native_pdf, engines=[]).pages[0].flags
    why = "was killed by SIGTRAP, perhaps for running out of memory or by a fault in the PDF parser"
    assert flag.rule == page and why in flag.message
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SETUP + f"i._open = {ended}; i._serve()")
    with pytest.raises(ConversionError, match=why) as raised:
        convert(native_pdf, engines=[])
    assert raised.value.rule == whole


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
6 0 obj null endobj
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
        pytest.param(damaged(b"/Catalog", b"/Catalog /Names 5"), id="names"),
        pytest.param(damaged(b"/Catalog", b"/Catalog /Names []"), id="names that are a list"),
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


def test_a_pdf_that_is_damaged_only_in_its_form_is_read_and_flagged():
    document = convert(damaged(b"/Catalog", b"/Catalog /AcroForm << /Fields [5 0 R] >>"), engines=[])
    assert [page.kind for page in document.pages] == ["blank"]
    [flag] = document.flags
    assert flag.rule == "pdf.form-fields" and "in a damaged form" in flag.message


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


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no limit of memory")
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
    rule, said = raised.value.rule, str(raised.value)  # by either rule the next run tries it again
    if not ended_by_macos(rule, said):
        assert rule == "budget.open-memory"
        assert said == "Opening the PDF needed more than 256 MB; it was stopped."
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
            convert(data, engines=[], config=config, filename="notice.pdf")
        assert str(raised.value) == why


# ---- catalog entries that hold nothing


def with_entry(entry: str) -> bytes:
    """The sound PDF with one more entry in its catalog. Its object 5 refers to itself, its object 6 is null, and it
    has no object 9."""
    return damaged(b"/Pages 2 0 R", b"/Pages 2 0 R " + entry.encode())


@pytest.fixture(scope="module")
def pages_without():
    return convert(SOUND, engines=[]).pages


@pytest.mark.parametrize("nothing", ["null", "6 0 R", "9 0 R", "<< >>"])
@pytest.mark.parametrize(
    "entry",
    [
        "/Names {}",
        "/OpenAction {}",
        "/AA {}",
        "/Names << /JavaScript {} >>",
        "/Names << /EmbeddedFiles {} >>",
    ],
)
def test_a_catalog_entry_that_holds_nothing_is_as_good_as_left_out(entry, nothing, pages_without):
    """The standard says so of null, and of a reference to no object (ISO 32000-1, 7.3.9 and 7.3.10)."""
    document = convert(with_entry(entry.format(nothing)), engines=[])
    assert document.pages == pages_without
    assert document.flags == []


@pytest.mark.parametrize(
    "entry, rule",
    [
        ("/OpenAction 5 0 R", "pdf.active-content"),
        ("/AA 5 0 R", "pdf.active-content"),
        ("/Names << /JavaScript 5 0 R >>", "pdf.active-content"),
        ("/Names << /EmbeddedFiles 5 0 R >>", "pdf.embedded-files"),
    ],
)
def test_an_action_or_attachment_that_cannot_be_read_is_flagged_and_the_pdf_is_read(entry, rule):
    """Whether its object holds null cannot be told: pypdf raises on object 5."""
    document = convert(with_entry(entry), engines=[])
    assert [flag.rule for flag in document.flags] == [rule]
    assert [page.kind for page in document.pages] == ["blank"]


# ---- workers whose run is gone

# Nothing is wrong with this PDF but object 5, which refers to itself: pdfminer follows the reference for ever, while
# it opens the file. (As the /Encrypt entry it does the same, but over that one pypdf stumbles before a worker starts.)
ENDLESS = b"""%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >> endobj
5 0 obj 5 0 R endobj
trailer << /Root 1 0 R /Info 5 0 R >>
startxref
0
%%EOF
"""

# A worker that says which process it is once it is at its work.
SAYS = (
    SETUP
    + """
import time
def says(work):
    def told(*given):
        print("at work:", os.getpid(), file=sys.stderr, flush=True)
        return work(*given)
    return told
"""
)

RUN = """
import time
from dataclasses import replace
from ragnaroq import Config, convert, isolation
patient = replace(Config(), page_timeout_seconds=120, file_timeout_seconds=120)
isolation.{name} = {worker!r}
{work}
"""


def runs(process: int) -> bool:
    """Whether a process still runs. One that has ended is a zombie (Z) until whoever took it over looks at it."""
    ask = ["ps", "-o", "stat=", "-p", str(process)]
    state = subprocess.run(ask, capture_output=True, text=True).stdout
    return bool(state) and not state.startswith("Z")


def outlives_its_run(name: str, worker: str, work: str, seconds: float) -> bool:
    """Whether a worker still runs so long after its run, which is killed when the worker is well into its work."""
    program = RUN.format(name=name, worker=SAYS + worker, work=work)
    with subprocess.Popen([sys.executable, "-c", program], stderr=subprocess.PIPE, text=True) as run:
        said = next(line for line in run.stderr if line.startswith("at work:"))
        time.sleep(0.5)
        run.kill()
    process = int(said.split()[-1])
    try:
        until = time.monotonic() + seconds
        while runs(process) and time.monotonic() < until:
            time.sleep(0.05)
        return runs(process)
    finally:
        if runs(process):
            os.kill(process, signal.SIGKILL)


@pytest.mark.skipif(not hasattr(select, "poll"), reason="a worker notices it with poll")
@pytest.mark.parametrize(
    "name, worker, work",
    [
        (
            "_BOOTSTRAP",
            "import pdfplumber; pdfplumber.open = says(pdfplumber.open); i._serve()",
            f"convert({ENDLESS!r}, engines=[], config=patient)",
        ),
        (
            "_FILES_BOOTSTRAP",
            "i._read_file = says(lambda *a: time.sleep(600)); i._serve(i._answer_files)",
            "isolation.FileReader(patient).read(b'# Order', 'order.md')",
        ),
        (
            "_CALLS_BOOTSTRAP",
            "time.sleep = says(time.sleep); i._serve(i._answer_calls)",
            "isolation.Writer().call(time.sleep, 600)",
        ),
    ],
    ids=["a page", "a file", "the writer"],
)
def test_a_worker_ends_with_a_run_that_is_killed_in_the_middle_of_its_work(name, worker, work):
    """It is the run that keeps the time limits, and a worker in an endless loop does not look whether it is gone."""
    assert not outlives_its_run(name, worker, work, seconds=5)


has_a_timer = pytest.mark.skipif(not hasattr(signal, "setitimer"), reason="the system has no such timer")


@has_a_timer
@pytest.mark.parametrize(
    "name, worker, work",
    [
        (
            "_BOOTSTRAP",
            "import pdfplumber; pdfplumber.open = says(ages); i._serve()",
            f"convert({ENDLESS!r}, engines=[], config=patient)",
        ),
        (
            "_FILES_BOOTSTRAP",
            "i._read_file = says(ages); i._serve(i._answer_files)",
            "isolation.FileReader(patient).read(b'# Order', 'order.md')",
        ),
    ],
    ids=["a page", "a file"],
)
def test_a_worker_in_one_long_step_ends_after_its_time_limit_when_its_run_is_gone(name, worker, work):
    """A regular expression keeps Python's lock until it is done, so no thread of the worker can end it before."""
    ages = "import re; i._SPARE = -118; ages = lambda *_: re.match('(a+)+$', 'a' * 60 + 'b'); "
    assert not outlives_its_run(name, ages + worker, work, seconds=30)


def alone(worker: str, *requests) -> subprocess.CompletedProcess:
    """What becomes of a worker that is asked all this at once, and whose stdin is closed then."""
    asked = io.BytesIO()
    for request in requests:
        isolation._send(asked, request)
    command = [sys.executable, "-c", worker, json.dumps(sys.path)]
    return subprocess.run(command, input=asked.getvalue(), capture_output=True, timeout=60)


def test_a_worker_whose_stdin_is_closed_first_answers_what_it_was_asked():
    ended = alone(isolation._CALLS_BOOTSTRAP, (time.sleep, (0.5,)), (divmod, (7, 2)))
    answers = io.BytesIO(ended.stdout)
    assert [isolation._receive(answers) for _ in range(2)] == [("ok", None), ("ok", (3, 1))]
    assert (ended.returncode, ended.stderr) == (0, b"")


# This uses 0.6 s of what a worker may compute, and waits as long. Where that is one second, one of these takes longer
# by the clock, and two of them compute for longer.
WORKS = """
import signal, time
i._SPARE = 0
def left():
    return signal.getitimer(signal.ITIMER_PROF)[0]
def works(*_):
    until = left() - 0.6
    while left() > until:
        pass
    time.sleep(0.6)
    return "refused", ("a rule", "a message")
"""


@has_a_timer
@pytest.mark.parametrize(
    "worker, first, then, answer",
    [
        (
            "import pdfplumber; i.read_one = works; i._serve()",
            lambda pdf, config: (pdf, config),
            (1, False),
            ["ok", "ok"],
        ),
        (
            "i._read_file = works; i._serve(i._answer_files)",
            lambda _, config: config,
            (b"", "a.md", None),
            ["refused", "refused"],
        ),
    ],
    ids=["pages", "files"],
)
def test_a_workers_own_limit_begins_anew_with_each_page_and_file(worker, first, then, answer, native_pdf):
    """That limit is for a worker whose run is gone. A long document must not reach it, nor a run that is paused."""
    config = replace(Config(), page_timeout_seconds=1, file_timeout_seconds=1)
    ended = alone(SETUP + WORKS + worker, first(native_pdf.read_bytes(), config), then, then)
    answers = io.BytesIO(ended.stdout)
    assert [isolation._receive(answers)[0] for _ in range(3)] == ["ready", *answer]
    assert ended.returncode == 0


@has_a_timer
def test_a_workers_own_limit_ends_with_the_page_or_file():
    with isolation._limited(100):
        assert signal.getitimer(signal.ITIMER_PROF)[0] > 100
    assert signal.getitimer(signal.ITIMER_PROF) == (0, 0)


@has_a_timer
def test_a_worker_that_its_own_limit_ended_ran_out_of_time(monkeypatch):
    """The run stops it before, unless something held up the run alone, such as SIGSTOP."""
    endless = (
        SETUP + "i._SPARE = -119.5; i._read_file = lambda *_: any(iter(int, 1)); i._serve(i._answer_files)"
    )
    monkeypatch.setattr(isolation, "_FILES_BOOTSTRAP", endless)
    config = replace(Config(), file_timeout_seconds=120)
    with isolation.FileReader(config) as reader, pytest.raises(isolation.BudgetExceeded) as stopped:
        reader.read(b"# Order", "order.md")
    assert stopped.value.rule == "file.timeout"


@pytest.mark.skipif(sys.platform != "linux", reason="it reads /proc, and only glibc gives a thread a heap")
def test_a_worker_keeps_its_memory_limit_for_what_it_reads():
    """The limit counts address space, of which a thread takes 72 MB unasked: 8 for its stack and, with glibc, 64 for
    a heap of its own. The one that watches the run does with less, and it alone."""
    said = "open('/proc/self/statm').read().split()[0], threading.stack_size()"
    serve = f"import threading, time; i._serve(lambda *_: (time.sleep(0.2), print({said}, file=sys.stderr)))"
    (watching, stack), (not_watching, _) = (
        map(int, alone(SETUP + before + serve).stderr.split())
        for before in ("", "import select; del select.poll; ")
    )
    assert (watching - not_watching) * os.sysconf("SC_PAGE_SIZE") < 4 * 2**20
    assert stack == 0  # as the system has it


def failing(name: str, error: str) -> str:
    """Lines for a worker in which this function fails the first time."""
    return f"""
import ctypes, threading
usual = {name}
def fails(*_):
    {name} = usual
    raise {error}
{name} = fails
"""


@pytest.mark.parametrize(
    "without",
    [
        failing("threading.Thread.start", 'RuntimeError("can\'t start new thread")'),
        failing("threading.stack_size", 'ValueError("size not valid")'),
        failing("ctypes.CDLL.__getattr__", "MemoryError"),
        "import select, signal; del select.poll, signal.setitimer; ",
    ],
    ids=["no thread is left", "no such stack", "no memory is left", "on Windows"],
)
def test_a_worker_that_cannot_watch_its_run_reads_as_ever(without, native_pdf, monkeypatch, capsys):
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SETUP + without + "i._serve()")
    document = convert(native_pdf, engines=[])
    in_process = convert(native_pdf, engines=[], config=replace(Config(), isolate_pages=False))
    assert [line.text for line in document.lines()] == [line.text for line in in_process.lines()]
    assert capsys.readouterr().err == ""
