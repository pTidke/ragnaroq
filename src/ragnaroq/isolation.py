"""Reading the pages of a PDF you did not choose, safely.

A crafted or broken page can make a PDF parser spin for minutes, allocate memory until
the machine stalls, or crash the process outright. So the text layer of each page is
read, and the page drawn for OCR, in a worker process that has a memory cap, and the
caller gives each page a time limit. A page that breaks a limit, or kills the worker,
fails alone with the reason; the worker is started again for the next page, and the
rest of the document comes out as usual. When the caller is gone, the worker ends too.

OCR itself runs in the calling process: the page image it reads is already bounded by
`Config.max_render_pixels`, and Tesseract runs as a separate program with its own
time limit.
"""

import errno
import gc
import io
import json
import math
import os
import pickle
import queue
import re
import select
import signal
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from . import native
from .config import Config
from .model import Flag, Page
from .ocr import EngineKilled
from .threads import LOOK, Helper

# The worker is a new interpreter running this line, never the caller's script. (The
# `spawn` start method of multiprocessing runs the caller's `__main__` again in the
# child, which fails for a script read from stdin and recurses for a script without an
# `if __name__ == "__main__":` guard.) `sys.argv[1]` carries the caller's import path,
# so the worker imports the same ragnaroq.
_BOOTSTRAP = (
    "import json, sys; sys.path[:] = json.loads(sys.argv[1]); from ragnaroq.isolation import _serve; _serve()"
)

# The same, for the worker that reads whole files (everything but PDF).
_FILES_BOOTSTRAP = (
    "import json, sys; sys.path[:] = json.loads(sys.argv[1]); "
    "from ragnaroq.isolation import _serve, _answer_files; _serve(_answer_files)"
)

# The same, for the worker that writes what was read (`Writer`).
_CALLS_BOOTSTRAP = (
    "import json, sys; sys.path[:] = json.loads(sys.argv[1]); "
    "from ragnaroq.isolation import _serve, _answer_calls; _serve(_answer_calls)"
)

# Messages both ways are pickles, each after its length as 8 bytes, big-endian.
_HEADER = struct.Struct("!Q")
_GONE = object()  # the worker's replies ended
_FULL = object()  # they ended because this process had no memory for one
# What ended a worker when it was not the file it read: the system had no process or thread left for it, or
# killed it. A crash of its own is `page.crashed` or `file.crashed`.
NOT_STARTED, KILLED = "reader.not-started", "reader.killed"
NO_ROOM = "a limit on processes, open files or memory was reached"
_NO_ROOM = frozenset({errno.EAGAIN, errno.ENOMEM, errno.EMFILE, errno.ENFILE})
_NO_MEMORY = ("allocate memory", "Insufficient memory")  # as torch and OpenCV say it, in errors of their own
# How the errors end that Python raises in place of a MemoryError: it found no memory for that one either, or none to
# load a library (newer Linux systems do not say why), or the system said so.
_FULL = (
    "without exception set",
    "without setting an exception",
    "failed to map segment from shared object",
    "Cannot allocate memory",
)
# The modules whose errors can quote a damaged PDF.
_QUOTES_PDFS = frozenset({"pypdf", "pdfplumber", "pdfminer", "builtins"})


def _words(error: BaseException) -> str:
    """What an error says, or nothing: some need for it what they did not get."""
    try:
        return str(error)
    except Exception:
        return ""


def no_room(error: BaseException) -> bool:
    """Whether an error says that the system had no process, thread, open file or memory left to give. With less
    beside it, another try may go well."""
    if isinstance(error, OSError):
        return error.errno in _NO_ROOM
    if isinstance(error, BudgetExceeded):
        return error.rule in (NOT_STARTED, KILLED)
    if isinstance(error, (MemoryError, EngineKilled)):
        return True
    said = _words(error)
    return said == "can't start new thread" or any(words in said for words in _NO_MEMORY)


def not_now(error: BaseException) -> bool:
    """Whether an error says nothing of the thing that was asked, but only of the moment: the system had no room, or
    was so busy that the answer came too late."""
    return no_room(error) or isinstance(error, TimeoutError)


def unless_short(error: BaseException | None) -> None:
    """Raise what stopped a PDF library when that is no fault of the file: the system had no room left, and the next
    run tries again. When it was memory, that is always a MemoryError. The libraries can wrap one in errors of their
    own. What these say does not count, and neither does what most of Python's own say, such as a ValueError: they can
    quote the file. No library raises an ImportError or a plain RuntimeError for what is in a file."""
    while error is not None:
        if isinstance(error, (SystemError, ImportError, OSError)) and _words(error).endswith(_FULL):
            raise MemoryError from error
        known = isinstance(error, (MemoryError, OSError, ImportError)) or type(error) is RuntimeError
        quotes = not known and type(error).__module__.partition(".")[0] in _QUOTES_PDFS
        if not quotes and no_room(error):
            raise error
        wraps = type(error).__name__ == "PdfminerException"  # pdfplumber's, which does not name its cause
        error = error.__context__ if wraps else error.__cause__


def _send(stream, message) -> None:
    _send_body(stream, pickle.dumps(message, protocol=pickle.HIGHEST_PROTOCOL))


def _send_body(stream, body: bytes) -> None:
    stream.write(_HEADER.pack(len(body)))
    stream.write(body)
    stream.flush()


def _receive(stream):
    return pickle.loads(_receive_body(stream))


def _receive_body(stream) -> bytes:
    header = stream.read(_HEADER.size)
    if len(header) < _HEADER.size:
        raise EOFError
    (size,) = _HEADER.unpack(header)
    body = stream.read(size)
    if len(body) < size:
        raise EOFError
    return body


class BudgetExceeded(Exception):
    """A page broke a safety limit. `rule` names the limit for the page's flag."""

    def __init__(self, rule: str, message: str):
        super().__init__(message)
        self.rule, self.message = rule, message


@dataclass
class PageRead:
    page: Page
    image: object | None  # the page drawn for OCR (PIL image, dpi in .info), or None
    hidden: int  # characters outside the visible area


@dataclass
class Packed:
    """A file's `ReadResult` as the worker sent it. Opening it takes about as long as reading a small file did,
    so a `Writer` can be given it as it is."""

    data: bytes
    lines: int
    figures: bool  # whether the document shows any image
    images: bool  # whether the bytes of one came with it

    def load(self):
        return pickle.loads(self.data)


def say(error: Exception, where: str = "") -> str:
    """An error for a flag: its type and its message, on one line, without what cannot be shown and without
    memory addresses, which are others in every run."""
    text = re.sub(r"\b0x[0-9a-fA-F]{4,}", "0x…", " ".join(_words(error).split()))[:200]
    text = "".join(char if char.isprintable() else "\ufffd" for char in text)
    return type(error).__name__ + where + (f": {text}" if text else "")


def _drawn(page: Page, raw, dpi: int, config: Config):
    """The page drawn at `dpi`, or at the largest resolution that fits; None, and a flag that says so, when
    it is too large for that too."""
    fits = native.fitting_dpi(raw, dpi, config.max_render_pixels)
    least = min(dpi, config.min_render_dpi)
    size = f"{round(page.width / 72, 1):g} × {round(page.height / 72, 1):g} inches"
    limit = f"the limit of {config.max_render_pixels:,}"
    if fits < least:
        scanned = page.kind == "scanned"
        if scanned:
            page.kind = "failed"  # nothing was read of it
        page.flags.append(
            Flag(
                rule="render.too-large",
                severity="blocking" if scanned else "review",
                message=f"The page is {size}. Even at {least} dots an inch it has "
                f"{native.pixels(raw, least):,.0f} pixels, more than {limit}, so "
                + ("it was not read." if scanned else "OCR did not check its text."),
            )
        )
        return None
    if fits < dpi:
        page.flags.append(
            Flag(
                rule="render.reduced",
                severity="review",
                message=f"The page is {size}. It was drawn for OCR at {fits} dots an inch, not {dpi}, "
                f"to stay within {limit} pixels.",
            )
        )
    page.metrics["render_dpi"] = fits
    image = native.render(raw, fits, config.max_render_pixels)
    image.info["dpi"] = (fits, fits)
    return image


def read_one(pdf, number: int, config: Config, crosscheck: bool) -> PageRead:
    """Read page `number` of an open pdfplumber document: its text layer, and its image
    when it is scanned or will be cross-checked by OCR. Raises a MemoryError as it is, also when
    pdfplumber wraps it, and BudgetExceeded for another shortage."""
    whole = pdf.pages[number - 1]
    try:
        return _read_page(whole, number, config, crosscheck)
    except Exception as error:
        try:
            unless_short(error)
        except MemoryError:  # whose memory it was, the caller knows
            raise
        except Exception as short:
            why = f"The page could not be read: {NO_ROOM} ({say(short)})."
            raise BudgetExceeded(NOT_STARTED, why) from error
        raise
    finally:
        whole.close()  # or pdfplumber keeps all it found there, and a long PDF fills the memory


def _read_page(whole, number: int, config: Config, crosscheck: bool) -> PageRead:
    raw, hidden = native.visible(whole)
    if len(raw.chars) > config.max_page_chars:
        raise BudgetExceeded(
            "budget.page-glyphs",
            f"The page has {len(raw.chars):,} characters, more than the limit of "
            f"{config.max_page_chars:,}; it was not read.",
        )
    page = native.read_page(raw, number, config)
    image = None
    if page.kind == "scanned" or (page.kind == "native" and crosscheck):
        dpi = config.dpi
        if page.kind == "scanned" or native.may_be_stamped(page):
            found = native.source_dpi(raw)
            if found is not None:
                page.metrics["source_dpi"] = round(found, 1)
                if found < config.low_res_source_dpi:
                    dpi = max(dpi, config.low_res_render_dpi)
        image = _drawn(page, raw, dpi, config)
    return PageRead(page=page, image=image, hidden=hidden)


_STACK = 8 * 2**20  # bytes: as much as Linux and macOS let the stack of a process take, unless they are told otherwise


def _take_stack() -> None:
    """Have the stack of this worker take now all the address space that it may need, before a limit counts that.
    Linux gives a stack more as it goes deeper, and ends the process where the limit leaves nothing to give: there is
    no error to catch. Python 3.14 goes thousands of calls deep to free objects that hold one another in a row. This
    takes no memory but the page that is touched. macOS gives a stack all its space from the start."""
    if sys.platform != "linux":
        return
    with suppress(Exception):
        import ctypes
        import resource

        with open("/proc/self/maps") as maps:
            [stack] = [line.split()[0] for line in maps if line.endswith("[stack]\n")]
        low, high = (int(end, 16) for end in stack.split("-"))
        most, _ = resource.getrlimit(resource.RLIMIT_STACK)
        most = _STACK if most == resource.RLIM_INFINITY else min(most, _STACK)
        deepest = high - most + 2**16
        if deepest < low:
            with open("/dev/zero", "rb", buffering=0) as zeros:  # the system writes there: an error where it cannot
                ctypes.CDLL(None).read(zeros.fileno(), ctypes.c_void_p(deepest), ctypes.c_size_t(1))


def _limit_memory(megabytes: int) -> None:
    """Let this worker have no more address space than this. macOS refuses a limit below what a process has from the
    start: 32 GB on an Intel processor and some 400 GB on one of Apple's own, nearly all of it only reserved. There it
    may have this much beside that. A lower limit of the user's own stays."""
    if not megabytes:
        return
    _take_stack()
    limit = megabytes * 1024 * 1024
    try:
        import resource

        space, unlimited = resource.RLIMIT_AS, resource.RLIM_INFINITY
        soft, hard = resource.getrlimit(space)
        if hard == unlimited or limit <= hard:
            try:
                resource.setrlimit(space, (limit, limit))
            except ValueError:
                most = min(_lowest_limit(resource, soft, hard) + limit, soft, hard)
                resource.setrlimit(space, (most, most))
    except (ImportError, ValueError, OSError):  # not on every platform
        pass


def _lowest_limit(resource, soft: int, hard: int) -> int:
    """The lowest limit on address space that the system takes, to within 1 MB: what this process has now. Raises
    ValueError when it takes none. Each limit that it took is lifted at once, so that the search itself has room."""
    low, high = 0, min(hard, 2**47)  # no process has more than that
    resource.setrlimit(resource.RLIMIT_AS, (min(soft, high), hard))
    while high - low > 2**20:
        middle = (low + high) // 2
        try:
            resource.setrlimit(resource.RLIMIT_AS, (middle, hard))
        except ValueError:
            low = middle
        else:
            high = middle
            resource.setrlimit(resource.RLIMIT_AS, (soft, hard))
    return high


_SPARE = 60  # seconds that a worker may compute beyond its time limit


@contextmanager
def _limited(seconds: float) -> Iterator[None]:
    """For one page or file: have the system end this worker once it has computed for this long, and `_SPARE` more.
    The run, which goes by the clock, stops it before that. This is for a worker whose run is gone while a single
    long step, such as a regular expression, keeps Python's lock: `_end_with_the_run` cannot act before the step is
    done. Only computing counts, so a worker that was paused with its run comes to no harm."""
    with suppress(Exception):  # Windows has no such timer
        signal.setitimer(signal.ITIMER_PROF, seconds + _SPARE)
    try:
        yield
    finally:
        with suppress(Exception):
            signal.setitimer(signal.ITIMER_PROF, 0)


def first_to_go(process: int | str = "self") -> None:
    """Have the system end this process before the one it works for, when memory runs out. Linux ends the process
    that has most of it, and this counts as having all of it. A run whose worker is ended does that piece of work
    again, with less beside it; if the run itself is ended, all is lost."""
    try:
        file = os.open(f"/proc/{process}/oom_score_adj", os.O_WRONLY)
        try:
            os.write(file, b"1000")
        finally:
            os.close(file)
    except OSError:  # another system, or the process has ended
        pass


def _serve(answer=None) -> None:
    """The worker: reads requests on stdin and answers on stdout until stdin closes."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl-C is for the caller, who then stops us
    first_to_go()
    requests, replies = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    if sys.platform == "win32":
        import msvcrt

        for stream in (requests, replies):
            msvcrt.setmode(stream.fileno(), os.O_BINARY)
    # Whatever a library prints goes to stderr, so it cannot garble the replies.
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    os.dup2(2, 1)
    _watch_the_run(replies)
    try:
        (answer or _answer)(requests, replies)
    except (EOFError, BrokenPipeError):  # the caller has gone
        pass


def _watch_the_run(replies) -> None:
    """Have this worker end by itself as soon as its run is gone, also in the middle of a page. It is the run that
    keeps the time limits, and a worker in an endless loop looks at neither pipe.

    A thread waits for that. (Linux can end a process with the one that started it, PR_SET_PDEATHSIG, but goes by the
    thread that did, and a run starts workers from threads that end before it.) The memory limit counts address
    space, and a thread takes 72 MB of it unasked: this one leaves them to the reading, with a small stack and no
    heap of its own. On Windows, and where this fails, as when the system has no thread left to give, the worker
    reads without."""
    if not hasattr(select, "poll"):  # Windows
        return
    with suppress(Exception):  # only glibc gives a thread a heap
        import ctypes

        ctypes.CDLL(None).mallopt(-8, 1)  # M_ARENA_MAX, as `_one_heap` in cli.py
    with suppress(Exception):
        usual = threading.stack_size(256 * 1024)
        try:
            Helper(_end_with_the_run, replies).start()
        finally:
            threading.stack_size(usual)


def _end_with_the_run(replies) -> None:
    """A thread of the worker: wait until nobody is left who could read the answers, and end the process. That the
    requests have ended is no reason to: those that came are still answered."""
    watch = select.poll()
    watch.register(replies, select.POLLHUP)  # macOS has to be asked; Linux says POLLERR, asked or not
    if any(said & (select.POLLHUP | select.POLLERR) for _, said in watch.poll()):
        os._exit(0)


def _open(data: bytes) -> tuple:
    """A PDF, opened by pdfplumber, and how many pages it has. pdfplumber looks at the pages only when they are
    asked for, so a damaged file can fail there too. Raises BudgetExceeded for one, and a shortage as it is."""
    try:
        import pdfplumber

        pdf = pdfplumber.open(io.BytesIO(data))
        return pdf, len(pdf.pages)
    except Exception as error:
        unless_short(error)
        raise BudgetExceeded("pdf.open-failed", f"The PDF could not be opened ({say(error)}).") from error


def _answer(requests, replies) -> None:
    data, config = _receive(requests)
    _limit_memory(config.page_memory_mb)
    pdf = None
    much = f"Opening the PDF needed more than {config.page_memory_mb:,} MB; it was stopped."
    full = ("budget", ("budget.open-memory", much))  # made while there is memory for it
    try:
        with _limited(config.page_timeout_seconds):
            pdf, pages = _open(data)
        reply = ("ready", pages)
    except BudgetExceeded as error:
        reply = ("budget", (error.rule, error.message))
    except MemoryError:
        reply = full
    except Exception as error:
        reply = ("budget", (NOT_STARTED, f"The PDF could not be opened: {NO_ROOM} ({say(error)})."))
    if pdf is None:
        gc.collect()  # what was read can still fill the memory: a PDF and its pages hold each other
        _send(replies, reply)
        return
    much = f"Reading the page needed more than {config.page_memory_mb:,} MB; it was stopped."
    full = ("budget", ("budget.page-memory", much))
    with pdf:
        _send(replies, reply)
        while (request := _receive(requests)) is not None:
            number, crosscheck = request
            try:
                with _limited(config.page_timeout_seconds):
                    reply = ("ok", read_one(pdf, number, config, crosscheck))
            except BudgetExceeded as error:
                reply = ("budget", (error.rule, error.message))
            except MemoryError:
                reply = full
            except Exception as error:
                reply = ("error", say(error, " while reading"))
            if reply is full:
                gc.collect()  # what the page left behind can still fill the memory
            try:
                _send(replies, reply)
            except MemoryError:  # the answer takes room as well, most of it for the page that was drawn
                _send(replies, full)


def _read_file(data: bytes, name: str, config: Config, base) -> tuple:
    from .readers import ReaderRefused, ReaderUnavailable, read_bytes

    try:
        return ("ok", read_bytes(data, name, config, base=base))
    except ReaderRefused as error:
        return ("refused", (error.rule, error.message))
    except ReaderUnavailable as error:
        return ("unavailable", str(error))
    except MemoryError:
        return ("budget", _memory(config))
    except Exception as error:
        return ("error", type(error).__name__)


def _memory(config: Config) -> tuple[str, str]:
    return (
        "file.memory",
        f"Reading the file needed more than {config.page_memory_mb:,} MB; it was stopped.",
    )


def _answer_files(requests, replies) -> None:
    """Reads whole files, one request after another, until stdin closes."""
    config = _receive(requests)
    _limit_memory(config.page_memory_mb)
    _send(replies, ("ready", None))
    while True:
        try:
            request = _receive(requests)
        except MemoryError:  # the request itself does not fit: say so, with no traceback in front
            _send(replies, ("budget", _memory(config)))
            return
        if request is None:
            break
        data, name, base = request
        with _limited(config.file_timeout_seconds):
            reply = _read_file(data, name, config, base)
        del data, request
        try:
            _send_result(replies, reply[1]) if reply[0] == "ok" else _send(replies, reply)
        except (EOFError, BrokenPipeError):
            raise
        except MemoryError:
            _send(replies, ("budget", _memory(config)))
        except Exception as error:  # a result that cannot be sent (pickled)
            _send(replies, ("error", type(error).__name__))


def _send_result(stream, result) -> None:
    """Send a `ReadResult`, and before it what `Packed` says of it."""
    body = pickle.dumps(result, protocol=pickle.HIGHEST_PROTOCOL)  # first: it can fail
    pages = result.document.pages
    about = sum(len(page.lines) for page in pages), any(page.figures for page in pages), bool(result.images)
    _send(stream, ("packed", about))
    _send_body(stream, body)


def _answer_calls(requests, replies) -> None:
    """Calls the functions it is sent, one after another, until stdin closes."""
    while True:
        try:
            request = _receive(requests)
            if request is None:
                break
            function, args = request
            reply = ("ok", function(*args))
        except (EOFError, BrokenPipeError):
            raise
        except Exception as error:
            reply = ("error", type(error).__name__)
        request = function = args = None
        try:
            _send(replies, reply)
        except (EOFError, BrokenPipeError):
            raise
        except Exception as error:  # a result that cannot be sent (pickled)
            _send(replies, ("error", type(error).__name__))


def _collect(stream, replies: queue.Queue) -> None:
    """In the caller, a thread per worker: every reply goes to `replies`, then _GONE or _FULL."""
    end = _GONE
    try:
        while True:
            reply = _receive(stream)
            if reply[0] == "packed":  # the result comes next, and is not opened here
                reply = ("ok", Packed(_receive_body(stream), *reply[1]))
            replies.put(reply)
    except MemoryError:
        end = _FULL
    except Exception:  # EOFError when the worker exits; anything else ends it as well
        pass
    replies.put(end)


def _relay(stream, last: deque) -> None:
    """Pass on what the worker writes to stderr, keeping its last lines for an error."""
    for raw in iter(stream.readline, b""):
        line = raw.decode("utf-8", "replace")
        if line.strip():
            last.append(line.strip())
        try:
            sys.stderr.write(line)
        except Exception:  # no stderr (pythonw), or one that was closed
            pass


def _feed(stream, message, replies: queue.Queue) -> None:
    try:
        _send(stream, message)
    except OSError:  # the worker died before reading; _collect reports it
        pass
    except MemoryError:
        replies.put(_FULL)


def how_it_stopped(code: int | None, fault: str) -> str:
    """How a program ended that gave this exit code (None: it did not end) and no reason. `fault` is what may
    have broken in it."""
    if code is None:
        how = "stopped answering"
    elif code < 0:
        try:
            name = signal.Signals(-code).name
        except ValueError:
            name = f"signal {-code}"
        how = f"was killed by {name}, perhaps for running out of memory or by a fault in {fault}"
    else:
        how = f"exited with code {code}"
    return how


def was_killed(code: int | None) -> bool:
    """Whether a program that gave this exit code was killed (SIGKILL), as the system does when memory runs out.
    macOS has a second way: from macOS 26 its allocator can end a program that gets no more memory, with SIGTRAP. A
    fault in a library can end one so as well. Windows has no such signals, and no such exit codes."""
    names = ("SIGKILL", "SIGTRAP") if sys.platform == "darwin" else ("SIGKILL",)
    return code in [-getattr(signal, name) for name in names if hasattr(signal, name)]


class _Worker:
    """A worker process and the plumbing to talk to it: replies on a queue, its stderr kept
    for an error message, and the ways it can stop."""

    _process = None
    _killed = False
    _asked = False  # whether an answer is still to come
    _helpers: Sequence[Helper] = ()  # the threads that carry what it is asked and what it says
    _crash_rule = "page.crashed"
    _who = "The reader"  # how a crash message names what stopped
    _fault = "the PDF parser"

    def _spawn(self, bootstrap: str, rule: str, what: str) -> None:
        if not sys.executable:
            raise BudgetExceeded(
                rule,
                f"No Python interpreter was found to {what} in. Read them in this process "
                "instead, with isolation off.",
            )
        path = [os.fspath(entry) for entry in sys.path if isinstance(entry, (str, os.PathLike))]
        # The caller's -O, -X and -W options, passed on as multiprocessing does.
        flags = getattr(subprocess, "_args_from_interpreter_flags", list)()
        with self._whole():
            self._process = subprocess.Popen(
                [sys.executable, *flags, "-c", bootstrap, json.dumps(path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if self._killed:  # while it was being started
                self._process.kill()
            self._replies: queue.Queue = queue.Queue()
            self._last: deque = deque(maxlen=5)
            self._asked, self._helpers = False, []
            self._helper(_collect, self._process.stdout, self._replies)
            self._relay = self._helper(_relay, self._process.stderr, self._last)

    def _ready(self) -> bool:
        """Whether the process runs, and has answered whatever it was asked. When an error came in between, its
        answer would be taken for that to the next question."""
        return self._process is not None and self._process.poll() is None and not self._asked

    def _send(self, message) -> None:
        # In a thread, so the time limit holds even if the worker never reads it.
        self._asked = True
        with self._whole():
            del self._helpers[2:]  # that of the last message
            self._helper(_feed, self._process.stdin, message, self._replies)

    @contextmanager
    def _whole(self) -> Iterator[None]:
        """What is started in it, or nothing: a process without its threads is stopped, because it would be
        waited for in vain."""
        try:
            yield
        except (OSError, RuntimeError, MemoryError) as error:  # no process, thread or memory was left
            self._stop()
            why = f": {NO_ROOM}" if no_room(error) else ""
            raise BudgetExceeded(NOT_STARTED, f"{self._who} could not be started{why} ({error}).") from None

    def _helper(self, work: Callable, *args) -> Helper:
        thread = Helper(work, *args)
        thread.start()
        self._helpers.append(thread)
        return thread

    def _reply(self, seconds: float | None):
        """The next that comes from the process, or None after `seconds` (None waits as long as it takes). _FULL when
        one of the threads between it and this one found no memory to go on."""
        until = math.inf if seconds is None else time.monotonic() + seconds
        while True:
            left = until - time.monotonic()
            try:
                return self._replies.get(timeout=max(0.0, min(left, LOOK)))
            except queue.Empty:
                if left <= LOOK:
                    return None
            if any(helper.lost() for helper in self._helpers):
                return _FULL

    def _wait(self, seconds: float | None, late: tuple[str, str], when: str):
        """The worker's next reply. Raises BudgetExceeded, with `late` after `seconds` (None waits
        as long as it takes), or with page.crashed or `KILLED`, saying how and `when`, if the worker stopped."""
        reply = self._reply(seconds)
        if reply is None:
            self._stop()
            raise BudgetExceeded(*late)
        if reply is _FULL:
            self._stop()
            full = "no memory was left to take its answer"
            raise BudgetExceeded(KILLED, f"{self._who} was stopped {when}: {full}.")
        if reply is not _GONE:
            self._asked = False
            return reply
        process = self._process
        try:
            code = process.wait(5)
        except subprocess.TimeoutExpired:
            code = None
        # `_limited` ended it before this process did, which was held up: it ran out of time all the same.
        if hasattr(signal, "SIGPROF") and code == -signal.SIGPROF:
            self._stop()
            raise BudgetExceeded(*late)
        self._relay.wait(time.monotonic() + 2)  # its last words, if it wrote any
        message = f"{self._who} {how_it_stopped(code, self._fault)} {when}."
        if self._last:
            message += f" It last wrote: {self._last[-1][:300]}"
        self._stop()
        raise BudgetExceeded(KILLED if was_killed(code) else self._crash_rule, message)

    def kill(self) -> None:
        """End the worker's process for good, from any thread. What waits for it then fails at once."""
        self._killed = True
        process = self._process
        if process is not None and process.poll() is None:
            process.kill()

    def _stop(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        if process.poll() is None:
            process.kill()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            pass
        for stream in (process.stdin, process.stdout, process.stderr):
            try:
                stream.close()
            except OSError:
                pass


class PageReader(_Worker):
    """Reads the pages of one PDF, one at a time, within the configured limits.

    With `Config.isolate_pages` off, pages are read in this process: faster to start,
    with the glyph limit but no time or memory limit."""

    def __init__(self, data: bytes, config: Config):
        self.data, self.config = data, config
        self.page_count: int | None = None
        self._pdf = self._process = None
        if not config.isolate_pages:
            self._pdf, self.page_count = _open(data)
        else:
            # Started now, so a PDF that cannot be opened within the limits fails as
            # a whole, before any page is attempted.
            try:
                self._start()
            except BaseException:  # Ctrl-C too: nobody has the reader yet, to close it
                self._stop()
                raise

    def _start(self) -> None:
        self._spawn(_BOOTSTRAP, "pdf.open-failed", "read the pages")
        self._send((self.data, self.config))
        kind, payload = self._wait(
            self.config.page_timeout_seconds + 30,
            ("budget.open-time", "The PDF could not be opened within the time limit."),
            "before it could open the PDF",
        )
        if kind != "ready":
            self._stop()
            raise BudgetExceeded(*payload)
        self.page_count = payload

    def read(self, number: int, crosscheck: bool) -> PageRead:
        """Read one page, or raise BudgetExceeded (with the rule to flag) or RuntimeError."""
        if self._pdf is not None:
            try:
                return read_one(self._pdf, number, self.config, crosscheck)
            except BudgetExceeded:
                raise
            except MemoryError:  # of this process, which other pages use too
                raise BudgetExceeded(KILLED, "No memory was left to read this page.") from None
            except Exception as error:
                raise RuntimeError(say(error, " while reading")) from error
        if not self._ready():
            self._stop()
            self._start()
        self._asked = True
        try:
            _send(self._process.stdin, (number, crosscheck))
        except OSError:  # it died since the last page; _wait says how
            pass
        kind, payload = self._wait(
            self.config.page_timeout_seconds,
            (
                "budget.page-time",
                f"Reading the page took longer than {self.config.page_timeout_seconds:g} seconds; "
                "it was stopped.",
            ),
            "while reading this page",
        )
        if kind == "ok":
            return payload
        if kind == "budget":
            if payload[0] == "budget.page-memory":
                self._stop()  # its memory may stay full, and the next page would find none either
            raise BudgetExceeded(*payload)
        raise RuntimeError(payload)

    def close(self) -> None:
        if self._pdf is not None:
            self._pdf.close()
            self._pdf = None
        self._stop()  # the worker holds nothing that needs a goodbye

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class FileReader(_Worker):
    """Reads whole files (everything but PDF) in a worker process, one at a time, with the
    memory cap and a time limit for each file. The worker is started when first needed and
    kept for the next file; a file that breaks a limit or kills it fails alone, and the
    next file gets a new worker. With `Config.isolate_pages` off, files are read in this
    process: no time or memory limit. With `packed`, a file read by the worker is returned as the
    worker sent it."""

    RECYCLE = 200  # files read by one worker before a new one takes over

    def __init__(self, config: Config, packed: bool = False):
        self.config, self._packed = config, packed
        self._served = 0

    def _start(self) -> None:
        self._spawn(_FILES_BOOTSTRAP, "file.crashed", "read the file")
        self._send(self.config)
        kind, _ = self._wait(
            30.0,
            ("file.timeout", "The file reader did not start within 30 seconds."),
            "before it could start",
        )
        if kind != "ready":  # pragma: no cover - the worker only ever says ready
            self._stop()
            raise BudgetExceeded("file.crashed", "The file reader did not start.")
        self._served = 0

    def read(self, data: bytes, name: str, base: Path | None = None):
        """The file's `ReadResult`, or `Packed`. Raises `ReaderRefused`, `ReaderUnavailable`, or
        `BudgetExceeded` with the rule file.timeout, file.memory or file.crashed."""
        from .readers import ReaderRefused, ReaderUnavailable, read_bytes

        config = self.config
        if not config.isolate_pages:
            return read_bytes(data, name, config, base=base)
        self._crash_rule = "file.crashed"
        kind = Path(name).suffix.lower().lstrip(".")
        self._who = f"The reader for {kind} files" if kind else "The file reader"
        self._fault = "a library it uses"
        if not self._ready() or self._served >= self.RECYCLE:
            self._stop()
            self._start()
        self._served += 1
        self._send((data, name, base))
        kind, payload = self._wait(
            config.file_timeout_seconds,
            (
                "file.timeout",
                f"Reading the file took longer than {config.file_timeout_seconds:g} seconds; it was stopped.",
            ),
            "while reading this file",
        )
        if kind == "ok":
            return payload if self._packed else payload.load()
        if kind == "refused":
            raise ReaderRefused(*payload)
        if kind == "unavailable":
            raise ReaderUnavailable(payload)
        if kind == "budget":
            self._stop()
            raise BudgetExceeded(*payload)
        self._stop()
        raise BudgetExceeded("file.failed", f"{payload} while reading the file.")

    def close(self) -> None:
        self._stop()

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class Writer(_Worker):
    """A process that cuts and writes documents, one at a time, so that several can be written at once: that
    work is all Python's, which runs one thread at a time in a process.

    It runs this package's own code on a document that was read already, so it has no time limit and no memory
    cap, like the caller. It is only a faster way to the same files: `call` raises `WriterFailed` when anything
    goes wrong, and the caller then does the work itself."""

    _who, _crash_rule = "The writer", "writer.crashed"

    def call(self, function: Callable, *args):
        """What `function(*args)` returns, called in the process. The function is one of a module, and its
        arguments can be pickled."""
        try:
            if not self._ready():
                self._stop()
                self._spawn(_CALLS_BOOTSTRAP, self._crash_rule, "write the files")
            self._asked = True
            try:
                _send(self._process.stdin, (function, args))
            except OSError:  # it has died: _wait says so
                pass
            kind, payload = self._wait(None, ("", ""), "while writing the files")
        except Exception as error:  # it did not start, it died, or something cannot be sent
            self._stop()  # it must not write while the caller does
            raise WriterFailed(str(error) or type(error).__name__) from None
        if kind != "ok":
            raise WriterFailed(payload)
        return payload

    def close(self) -> None:
        self._stop()


class WriterFailed(Exception):
    """The writer did not do what it was asked to."""


def read_file(data: bytes, name: str, config: Config, *, base: Path | None, reader: FileReader | None = None):
    """Read one whole file in the worker, within `config.file_timeout_seconds` and
    `config.page_memory_mb`. Many files can share one worker: pass its `reader`."""
    if reader is not None:
        return reader.read(data, name, base)
    with FileReader(config) as one:
        return one.read(data, name, base)
