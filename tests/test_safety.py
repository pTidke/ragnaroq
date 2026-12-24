"""Safety limits for PDFs you did not choose. Synthetic PDFs only."""

import io
import json
import os
import select
import signal
import subprocess
import sys
import time
from dataclasses import replace

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from ragnaroq import Config, ConversionError, convert, isolation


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


@pytest.mark.skipif(sys.platform != "linux", reason="memory limits are enforced on Linux")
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
