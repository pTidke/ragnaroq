"""Doing several pages and files at once, within limits that the whole run shares.

The pages of a PDF wait for OCR, which is a program of its own (Tesseract), so threads are enough for them. A
model in this process (EasyOCR, the third reader, the image describer) computes on every processor, so no other
OCR runs beside it. The files of a folder are read and written by processes (isolation.py), and a thread for each
waits for them. `Slots` is what the threads of one run share: whose turn it is to call an engine, and how many
drawn pages may be held. Nothing here changes what is read: `Config.jobs` is in no hash and in no key.
"""

import errno
import math
import os
import queue
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Executor, Future, wait
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .ocr import OcrEngine, OcrLine, data_of
from .threads import LOOK, Helper

MOST = 4  # jobs at once when nobody says how many: what the time limits and the memory are measured with
# A job has pipes to three processes (its file reader, its writer and a page reader), 3 each, and 8 while a
# Tesseract is started. The spare ones are for the run's own files.
FILES_A_JOB, _FILES_SPARE = 20, 20
# Over A4 scans one job takes 330 MiB in all its processes, two 730, three 950 and four 1,190.
MEMORY_A_JOB = 512 * 1024**2
_CGROUP, _OWN_GROUPS = Path("/sys/fs/cgroup"), Path("/proc/self/cgroup")
PATIENCE = 3.0  # seconds that a run waits for its threads once Ctrl-C was pressed a second time
_POLL = 0.1  # seconds between two looks at whether the run is stopping, while a thread waits for its turn


class Stopped(BaseException):
    """The run is stopping: raised in a thread at its next wait for a turn. Not an `Exception`, so nothing
    that catches a failed page or file takes it for one."""


def _groups(kind: str) -> Iterator[Path]:
    """The folders of the control groups that this process is in, by which Linux limits a container or a service:
    its own, and those around it. The older sort of them has groups of its own for each `kind` of limit. A
    container may be told where its group is outside, but sees it at the top."""
    try:
        own = os.fsdecode(_OWN_GROUPS.read_bytes()).splitlines()
    except OSError:  # another system
        own = []
    for line in (*own, "0::/", f"0:{kind}:/"):
        _, kinds, name = [*line.split(":", 2), "", ""][:3]
        if not name or (kinds and kind not in kinds.split(",")):
            continue
        top = _CGROUP / kind if kinds else _CGROUP
        group = top / name.lstrip("/")
        while group != top:
            yield group
            group = group.parent
        yield top


def _numbers(*files: Path) -> list[int]:
    """The numbers in these files, or none when one is missing or says "max": no limit."""
    try:
        return [int(word) for file in files for word in file.read_text().split()]
    except (OSError, ValueError):
        return []


def _quota() -> float | None:
    """How many processors the container or service may use at a time, or None when nothing limits it. The
    scheduler offers it every processor of the machine, and then stops it when its share is used up."""
    said = []
    for group in _groups("cpu"):
        said.append(_numbers(group / "cpu.max"))
        said.append(_numbers(group / "cpu.cfs_quota_us", group / "cpu.cfs_period_us"))
    shares = [limit / period for limit, period in filter(None, said) if limit > 0 and period > 0]
    return min(shares, default=None)


def _memory() -> int | None:
    """The bytes of memory that this process and its workers can have together: what the machine has, or what
    the container or service may use. Above that the system ends one of them. None when nothing says it."""
    said = []
    try:
        said.append(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"))
    except (AttributeError, OSError, ValueError):  # not on every platform
        pass
    for group in _groups("memory"):
        for name in ("memory.max", "memory.high", "memory.limit_in_bytes"):
            said += _numbers(group / name)
    return min((limit for limit in said if limit > 0), default=None)


def processors() -> int:
    """The processors this process may use, at least 1."""
    try:
        usable = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):  # not on every platform
        usable = os.cpu_count() or 1
    quota = _quota()
    return max(1, usable if quota is None else min(usable, math.ceil(quota)))


_CALLS = ("read", "read_line", "describe")  # of an OCR engine, a third reader and an image describer


def says_parallel(reader) -> bool | None:
    """What an engine or a model reader says of being called from several threads (`parallel`): True, also
    several times at once; False, once at a time; None, when it says nothing. A class that writes its own `read`
    has to say it again, because what its parent says is of the parent's `read`."""
    for said in (getattr(reader, "__dict__", {}), *map(vars, type(reader).__mro__)):
        if "parallel" in said:
            return bool(reader.parallel)
        if any(call in said for call in _CALLS):
            return None
    return None


def _open_now() -> int:
    """How many files, pipes among them, this process has open."""
    return len(os.listdir("/dev/fd"))


def free_files() -> int | None:
    """How many more files, pipes among them, this process can open, or None when nothing says it."""
    try:
        import resource

        limit = resource.getrlimit(resource.RLIMIT_NOFILE)[0]
        return None if limit == resource.RLIM_INFINITY else max(0, limit - _open_now())
    except ImportError:  # not on every platform
        return None
    except OSError as error:
        return 0 if error.errno == errno.EMFILE else None


def _room() -> int | None:
    """How many jobs fit the limits of this process, on open files and on memory (`ulimit -n`, `-v` and `-d`), or
    None when it has none. Above them it gets nothing, however much the machine has."""
    free, room = free_files(), []
    if free is not None:
        room.append((free - _FILES_SPARE) // FILES_A_JOB)
    try:
        import resource

        for limit in (resource.RLIMIT_AS, resource.RLIMIT_DATA):
            most = resource.getrlimit(limit)[0]
            if most != resource.RLIM_INFINITY:
                room.append(most // MEMORY_A_JOB)
    except (ImportError, OSError):  # not on every platform
        pass
    return min(room, default=None)


def _fitting() -> int:
    """How many jobs at once suit the machine: one for each processor, and for each 512 MiB of memory."""
    memory = _memory()
    return min(MOST, processors(), MOST if memory is None else memory // MEMORY_A_JOB)


def count(config: Config, readers: Iterable = ()) -> int:
    """How many pages or files to read at once: `config.jobs`, or for 0 what suits the machine, up to 4, and no
    more than the limits of this process have room for. It is one when one of `readers` says nothing of threads:
    it may go by the order of its calls, or belong to one thread."""
    if config.jobs < 0:
        raise ValueError(f"jobs must be 0 (what suits the machine, up to {MOST}) or more, not {config.jobs}")
    if any(says_parallel(reader) is None for reader in readers):
        return 1
    wanted, room = config.jobs or _fitting(), _room()
    return max(1, wanted if room is None else min(wanted, room))


class _Thread(Helper):
    """A thread of a `Pool`."""

    def __init__(self, work: Callable, name: str):
        super().__init__(work, name=name)
        self.future: Future | None = None  # of the work that it does now. To note one takes no memory


class Pool(Executor):
    """Up to `jobs` threads, started when they are needed, that run what they are given.

    The pool of the standard library notes a thread once it has started it: when Ctrl-C comes in between, it
    does not wait for that thread at the end. This one notes it first, so no thread outlives `shutdown`. And it
    does not wait for the result of a thread that found no memory to go on (threads.py): `result` and `first`
    give that work a MemoryError. Only the thread that gives the work may wait for it."""

    def __init__(self, jobs: int, name: str):
        self._jobs, self._name = jobs, name
        self._work: queue.SimpleQueue = queue.SimpleQueue()
        self._given: list[Future] = []  # those that were not done when the last one was given, and that one
        self._threads: list[_Thread] = []

    def submit(self, function, /, *args, **named) -> Future:
        self._let_go()
        future: Future = Future()
        self._given = [*(given for given in self._given if not given.done()), future]
        self._work.put((future, function, args, named))
        if len(self._threads) < min(self._jobs, len(self._given)):
            thread = _Thread(self._serve, f"{self._name}-{len(self._threads) + 1}")
            self._threads.append(thread)
            try:
                thread.start()
            except (RuntimeError, MemoryError):
                # The system gives no more of them. Those that run do the work.
                if thread.gone():
                    self._threads.remove(thread)
                if not self._threads:
                    self._do_here()
        return future

    def _do_here(self) -> None:
        """Do the work that waits, as no thread will. What ends a program (Ctrl-C) is raised at once."""
        while not self._work.empty():
            item = self._work.get_nowait()
            _do(*item)
            error = item[0].exception()
            if error is not None and not isinstance(error, Exception):
                raise error

    def _serve(self) -> None:
        thread = threading.current_thread()
        while (item := self._work.get()) is not None:
            thread.future = item[0]
            _do(*item)
            thread.future = item = None  # nothing is held while the thread waits

    def first(self, futures: Iterable[Future], seconds: float = math.inf) -> set[Future]:
        """Those of `futures` that are done, once one is, or none after `seconds`."""
        until = time.monotonic() + seconds
        while True:
            left = until - time.monotonic()
            done = wait(futures, max(0.0, min(left, LOOK)), FIRST_COMPLETED).done
            if done or left <= LOOK:
                return done
            self.bury()

    def result(self, future: Future):
        """What the work returned, or the error it raised."""
        self.first([future])
        return future.result()

    def do(self, function: Callable, *args):
        """What `function(*args)` returns, done by a thread of the pool, or here when there is no memory to hand
        it on."""
        try:
            future = self.submit(function, *args)
        except MemoryError:
            return function(*args)
        return self.result(future)

    def _let_go(self) -> None:
        """Forget the threads that have ended, and give an error to the work that they did."""
        for thread in [thread for thread in self._threads if thread.gone()]:
            self._threads.remove(thread)
            _lose(thread.future)

    def bury(self) -> None:
        """The same, and give an error to the work that waits when no thread is left to do it."""
        self._let_go()
        if not self._threads:
            while not self._work.empty():
                self._work.get_nowait()
            for future in self._given:
                _lose(future)

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False, seconds: float = math.inf) -> None:
        """End the threads, and with `wait` wait for them, but not longer than `seconds`."""
        until = time.monotonic() + seconds
        while cancel_futures:
            try:
                item = self._work.get_nowait()
            except queue.Empty:
                break
            if item is not None:  # None ends a thread, and was put there by an earlier call
                item[0].cancel()
        for _ in self._threads:
            self._work.put(None)
        for thread in self._threads if wait else ():
            thread.wait(until)


def _lose(future: Future | None) -> None:
    if future is not None and not future.done():
        future.set_exception(MemoryError("a thread ended for want of memory"))


def _do(future: Future, function: Callable, args: tuple, named: dict) -> None:
    if future.set_running_or_notify_cancel():
        try:
            future.set_result(function(*args, **named))
        except BaseException as error:  # whoever waits for the result gets it
            future.set_exception(error)


def apart(function: Callable, *args):
    """What `function(*args)` returns, done by a thread that then ends. Models are loaded so: see `Slots.ask`."""
    pool = Pool(1, "ragnaroq-load")
    try:
        return pool.do(function, *args)
    finally:
        pool.shutdown(seconds=PATIENCE)  # Ctrl-C does not wait for the end of a download


class _Guarded:
    """An engine or a model reader, as it is, but for its calls: see `Slots.ask`."""

    def __init__(self, thing, slots: "Slots"):
        self._thing, self._slots = thing, slots

    def __getattr__(self, name: str):
        return getattr(self._thing, name)

    def read(self, *args) -> list[OcrLine]:
        # A generator would do its work after the call, and in another thread.
        return self._slots.ask(self._thing, lambda: list(self._thing.read(*args)))

    def read_line(self, *args):
        return self._slots.ask(self._thing, self._thing.read_line, *args)

    def describe(self, *args):
        return self._slots.ask(self._thing, self._thing.describe, *args)


class _Shared(_Guarded):
    """An OCR engine whose `read` waits for its turn."""

    def read(self, image, languages: Sequence[str]) -> list[OcrLine]:
        with self._slots.turn(self._thing):
            return super().read(image, languages)


# The run for which this thread calls an engine or a model, while it does.
_calling: ContextVar["Slots | None"] = ContextVar("calling", default=None)


@contextmanager
def ended_with_the_run(program) -> Iterator[None]:
    """While in it, `program`, which an engine started to read an image, is killed when the run stops that the
    image is read for. An interrupt that reaches only this process, as from a notebook, would leave the thread
    waiting for it."""
    slots = _calling.get()
    if slots is None:  # the engine is used by itself
        yield
        return
    with slots.watch(program):
        yield
    slots.check()  # it was killed, whatever its exit code looks like


class Slots:
    """What the pages and the files of one run share.

    A thread takes a place for an image first, and then its turn. It waits for no other thread of the run while
    it has its turn, so no two of them can wait for each other. An engine's own time limit starts with its turn."""

    def __init__(self, jobs: int):
        self._lock = threading.Lock()  # for who waits and who reads
        self._moved = threading.Condition(self._lock)
        self._allow(jobs)
        self._model: Pool | None = None  # the thread that calls the models of this turn, once there is one
        self._versions: dict[int, tuple[object, str]] = {}  # by id(); the thing itself keeps it valid
        self._data: dict[int, tuple[object, dict[str, str]]] = {}  # the same
        self._asking = threading.Lock()  # for the data: the files that a run starts with ask all at once
        self._watched: list = []
        self._guard = threading.Lock()
        self._stopping = threading.Event()
        self.cause: BaseException | None = None  # what stopped the run, when that is known

    def _allow(self, jobs: int) -> None:
        self.jobs = jobs
        self._waiting: deque[object] = deque()  # one for each thread that waits for its turn, as they came
        self._reading = 0  # how many have it; a model counts as all of them
        self._images = threading.BoundedSemaphore(jobs + 1)

    def narrow(self) -> None:
        """Go on with half as many jobs, when the system has no room for more. For a moment at which none runs."""
        self._allow(max(1, self.jobs // 2))

    # ---- turns

    @contextmanager
    def turn(self, *things) -> Iterator[float]:
        """A context in which `things` are this thread's to call. It gives the seconds the thread waited.

        As many threads have their turn at once as there are jobs. One that calls a model, or anything else that
        may not be called twice at once, has it alone: beside one Tesseract, EasyOCR takes twice as long, and a
        model whose time limit goes by the clock would do less in it. Turns come in the order in which threads
        ask for them. So none waits for ever, and the models of several pages come one after the other, and then
        the programs of these pages all at once."""
        me, started, taken = object(), time.monotonic(), 0
        alone = not all(says_parallel(thing) for thing in things)
        try:
            with self._lock:
                self._waiting.append(me)
                try:
                    while self._waiting[0] is not me or self._reading > (0 if alone else self.jobs - 1):
                        self.check()
                        self._moved.wait(_POLL)
                    self.check()  # nothing new starts, free or not
                    taken = self.jobs if alone else 1
                    self._reading += taken
                finally:
                    self._waiting.remove(me)
                    self._moved.notify_all()
            yield time.monotonic() - started
        finally:
            if taken:
                model, self._model = self._model, None
                try:
                    if model is not None:
                        model.shutdown()
                finally:
                    with self._lock:
                        self._reading -= taken
                        self._moved.notify_all()

    def ask(self, thing, function: Callable, *args):
        """What `function(*args)` returns, which is a call of `thing`, for a thread that has its turn. It is not
        made once the run is stopping.

        With several jobs a model is called by a thread of its own, which ends with the turn. So of the threads
        that live, one has called a model. OpenMP, on which they compute, keeps threads of its own for each
        thread that has called it. Once these are more than the processors, it lets them sleep between any two
        steps, and EasyOCR takes 40 seconds for a page instead of 25."""
        # A thing that says nothing of threads may belong to this one.
        if self.jobs == 1 or says_parallel(thing) is not False:
            return self._call(function, *args)
        if self._model is None:
            self._model = Pool(1, "ragnaroq-model")
        return self._model.do(self._call, function, *args)

    def _call(self, function: Callable, *args):
        """See `ended_with_the_run`."""
        self.check()
        before = _calling.set(self)
        try:
            return function(*args)
        finally:
            _calling.reset(before)

    def share(self, engine: OcrEngine) -> OcrEngine:
        """`engine`, whose `read` now waits for its turn."""
        return _Shared(engine, self)

    def guard(self, thing):
        """`thing`, for a thread that already has its turn: its next call raises `Stopped` if the run stops."""
        return _Guarded(thing, self)

    def version(self, thing) -> str:
        """What `thing.version()` says, asked once a run, and never while another thread has its turn."""
        if id(thing) not in self._versions:
            with self.turn(thing):
                self._versions[id(thing)] = (thing, thing.version())
        return self._versions[id(thing)][1]

    def data(self, engine: OcrEngine, languages: Sequence[str]) -> dict[str, str]:
        """What `data_of` says of an engine, asked in the same way."""
        if not hasattr(engine, "data"):  # nothing to ask, so nothing to wait for
            return {}
        if id(engine) not in self._data:
            with self.turn(engine), self._asking:
                if id(engine) not in self._data:
                    self._data[id(engine)] = (engine, data_of(engine, languages))
        return self._data[id(engine)][1]

    def image(self, look: Callable[[], None] = lambda: None) -> Callable[[], None]:
        """See `Pages.image`. `look` is called now and then until there is a place."""
        while not self._images.acquire(timeout=_POLL):
            self.check()
            look()
        if self._stopping.is_set():
            self._images.release()
            raise Stopped
        held = threading.Lock()  # whoever gets it is the one that gives the place back

        def done() -> None:
            if held.acquire(blocking=False):
                self._images.release()

        return done

    # ---- stopping

    def check(self) -> None:
        if self._stopping.is_set():
            raise Stopped

    @contextmanager
    def watch(self, worker) -> Iterator[None]:
        """While in it, `stop` kills the process of `worker`, so the thread waiting for it goes on: with
        `Stopped`, whatever it is told of the worker."""
        with self._guard:
            self._watched.append(worker)
        try:
            self.check()
            yield
        except Exception:
            self.check()
            raise
        finally:
            with self._guard:
                self._watched.remove(worker)

    def stop(self, cause: BaseException | None = None) -> None:
        """Let nothing new start: every wait for a turn raises `Stopped`, and the processes that are reading
        are killed, Tesseract's too. A model that is reading in this process ends by itself."""
        if self.cause is None and not isinstance(cause, Stopped):
            self.cause = cause
        self._stopping.set()
        with self._guard:
            watched = list(self._watched)
        for worker in watched:
            worker.kill()

    # ---- pages

    @contextmanager
    def pages(self, jobs: int | None = None) -> "Iterator[Pages]":
        """The pages of one document, `jobs` at once instead of the run's number. Leaving waits for those that are
        being read, drops those that have not started, and gives back every place that they held."""
        pages = Pages(self, jobs or self.jobs)
        try:
            yield pages
        except Exception:
            raise
        except BaseException as error:  # Ctrl-C: the pages that wait for a turn must not wait any more
            self.stop(error)
            raise
        finally:
            pages.end()


class Pages:
    """How the pages of one document are read at once: `image`, then `run`, for each of them in turn."""

    def __init__(self, slots: Slots, jobs: int):
        self._slots = slots
        self._pool = Pool(jobs, "ragnaroq-page") if jobs > 1 else None
        self._places: list[Callable[[], None]] = []
        # What the pool does for each page, with the page's place.
        self._work: list[tuple[Future, Callable[[], None]]] = []

    def image(self) -> Callable[[], None]:
        """Wait for a place for one drawn page. What it returns gives the place back: once, however often it is
        called."""
        done = self._slots.image(self._look)
        self._places.append(done)
        return done

    def _look(self) -> None:
        """Give back the places of the pages whose work ended without doing so, as it does when it finds no
        memory, or when its thread ends for want of it."""
        if self._pool is not None:
            self._pool.bury()
        running = []
        for future, done in self._work:
            if future.done():
                done()
            else:
                running.append((future, done))
        self._work = running

    def run(self, function: Callable, *args) -> Callable:
        """Start the work on one page, and return a function that waits for its result. With one job the page is
        done at once, in this thread."""
        if self._pool is None:
            result = function(*args)
            return lambda: result
        future = self._pool.submit(function, *args)
        self._work.append((future, self._places[-1]))
        return lambda: self._pool.result(future)

    def end(self) -> None:
        try:
            if self._pool is not None:
                self._pool.shutdown(wait=True, cancel_futures=True)
        finally:
            for done in self._places:  # nobody reads the pages that were dropped
                done()


@dataclass
class _Place:
    """One piece of work in the line, and its result once it is `ready`."""

    finish: Callable | None = None
    result: object = None
    ready: bool = False


class Line:
    """Work that up to `jobs` threads do, whose results come out in the order in which the work was given.

    The thread that has the line gives the work (`add`), and calls `room` first. It also finishes each piece,
    as soon as it can and in any order, and hands the results to `deliver`, in the order of the line. With one
    job no thread is started: `add` does it all.

    It is a context. Leaving waits for all the work. Leaving with an error, Ctrl-C too, stops the run, drops
    the work that has not started and waits for the threads. A second Ctrl-C ends that wait, but not at once:
    the processes that the threads wait for are dead, so nearly all of them end in a moment, and what they were
    writing can then be removed."""

    def __init__(self, jobs: int, slots: Slots, name: str, deliver: Callable):
        self.jobs, self._slots, self._name, self._deliver = jobs, slots, name, deliver
        self._pool = Pool(jobs, name) if jobs > 1 else None
        self._places: deque[_Place] = deque()
        self._running: dict[Future, _Place] = {}

    def room(self) -> None:
        """Finish the work that has ended, and wait until a thread is free for more."""
        while self._running:
            ended = self._pool.first(self._running, math.inf if len(self._running) >= self.jobs else 0)
            if not ended:
                return
            self._finish(ended)

    def add(self, work: Callable, finish: Callable) -> None:
        """Let a thread do `work()`. Then `finish`, called here with what it returned, gives the result. When memory
        ran out so far that the thread could not end the work, `finish` is called with a MemoryError."""
        if self._pool is None:
            return self.put(finish(work()))
        place = _Place(finish)
        self._places.append(place)
        self._running[self._pool.submit(work)] = place

    def put(self, result) -> None:
        """A result that needs no work, in its place in the line."""
        self._places.append(_Place(result=result, ready=True))
        self._hand_out()

    def narrow(self, jobs: int) -> None:
        """Wait for all the work that runs, and from then on do less than `jobs` pieces at once. For a `finish`
        that is told that the system had no room for its work: it can do it again now, with nothing beside it."""
        while self._running:
            self._finish(self._pool.first(self._running))
        if self._slots.jobs < jobs:
            return  # for the work of another file, while this one waited or before
        self._slots.narrow()
        if self._pool is not None:
            self._pool.shutdown()
            self.jobs = min(self.jobs, self._slots.jobs)
            self._pool = Pool(self.jobs, self._name) if self.jobs > 1 else None

    def _finish(self, ended) -> None:
        for future in ended:
            place = self._running.pop(future, None)
            if place is None:
                continue  # finished by `narrow`, for one before it
            try:
                made = future.result()
            except Stopped as stopped:  # by an error in another thread: that is what the caller must see
                raise self._slots.cause or stopped from None
            except MemoryError as error:
                made = error
            place.result = place.finish(made)
            place.finish, place.ready = None, True  # what the work held is let go
        self._hand_out()

    def _hand_out(self) -> None:
        while self._places and self._places[0].ready:
            self._deliver(self._places.popleft().result)

    def __enter__(self) -> "Line":
        return self

    def __exit__(self, kind, error, trace) -> None:
        try:
            while error is None and self._running:
                self._finish(self._pool.first(self._running))
        except BaseException as late:
            error = late
            raise
        finally:
            try:
                self._end(error)
            except BaseException as again:
                self._end(again, PATIENCE)
                raise

    def _end(self, error: BaseException | None, seconds: float = math.inf) -> None:
        if error is not None:
            self._slots.stop(error)
        if self._pool is not None:
            self._pool.shutdown(cancel_futures=True, seconds=seconds)
