"""Doing several pages and files at once, within limits that the whole run shares.

The pages of a PDF wait for OCR, which is a program of its own (Tesseract) or releases the interpreter
(EasyOCR), so threads are enough for them. The files of a folder are read and written by processes
(isolation.py), and a thread for each waits for them. `Slots` is what the threads of one run share: how many
may be in OCR at once, how many drawn pages may be held, and which engines may not be called twice at once.
Nothing here changes what is read: `Config.jobs` is in no hash and in no key.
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
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .ocr import OcrEngine, OcrLine

MOST = 4  # jobs at once when nobody says how many: what the time limits and the memory are measured with
# A job has pipes to three processes (its file reader, its writer and a page reader), 3 each, and 8 while a
# Tesseract is started. The spare ones are for the run's own files.
FILES_A_JOB, _FILES_SPARE = 20, 20
_CGROUP = Path("/sys/fs/cgroup")
PATIENCE = 3.0  # seconds that a run waits for its threads once Ctrl-C was pressed a second time
_POLL = 0.1  # seconds between two looks at whether the run is stopping, while a thread waits for its turn


class Stopped(BaseException):
    """The run is stopping: raised in a thread at its next wait for a turn. Not an `Exception`, so nothing
    that catches a failed page or file takes it for one."""


def _quota() -> float | None:
    """How many processors the container may use at a time, or None when nothing limits it. The scheduler
    offers a container every processor of the machine, and then stops it when its share is used up."""
    try:
        limit, period = (_CGROUP / "cpu.max").read_text().split()
    except (OSError, ValueError):
        try:  # the older kind of control group
            limit = (_CGROUP / "cpu" / "cpu.cfs_quota_us").read_text().strip()
            period = (_CGROUP / "cpu" / "cpu.cfs_period_us").read_text().strip()
        except OSError:
            return None
    try:
        return int(limit) / int(period) if int(limit) > 0 else None
    except (ValueError, ZeroDivisionError):  # "max"
        return None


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


def _room_for_files() -> int | None:
    """How many jobs can have all their files and pipes open at once, or None when nothing says it."""
    free = free_files()
    return None if free is None else (free - _FILES_SPARE) // FILES_A_JOB


def count(config: Config, readers: Iterable = ()) -> int:
    """How many pages or files to read at once: `config.jobs`, or for 0 one a processor, up to 4, and no more
    than the limit on open files has room for. It is one when one of `readers` says nothing of threads: it may go
    by the order of its calls, or belong to one thread."""
    if config.jobs < 0:
        raise ValueError(f"jobs must be 0 (one a processor, up to {MOST}) or more, not {config.jobs}")
    if any(says_parallel(reader) is None for reader in readers):
        return 1
    wanted, room = config.jobs or min(MOST, processors()), _room_for_files()
    return wanted if room is None else max(1, min(wanted, room))


class _Thread(threading.Thread):
    """A thread that says itself when it has done its work, for `wait`."""

    def __init__(self, work: Callable, name: str):
        super().__init__(target=work, name=name, daemon=True)
        self._done = threading.Event()

    def run(self) -> None:
        try:
            super().run()
        finally:
            self._done.set()

    def wait(self, until: float) -> None:
        """Wait for its end, but not longer than `until`. `join` alone cannot do it a second time: in Python 3.12
        one that Ctrl-C interrupts takes the thread for ended. When Ctrl-C came while the thread was being
        started, it may only be about to run, or never run."""
        tries = 100
        while self.ident is None and tries:
            time.sleep(0.01)
            tries -= 1
        if tries and self._done.wait(None if until == math.inf else max(0.0, until - time.monotonic())):
            self.join()


class Pool(Executor):
    """Up to `jobs` threads, started when they are needed, that run what they are given.

    The pool of the standard library notes a thread once it has started it: when Ctrl-C comes in between, it
    does not wait for that thread at the end. This one notes it first, so no thread outlives `shutdown`."""

    def __init__(self, jobs: int, name: str):
        self._jobs, self._name = jobs, name
        self._work: queue.SimpleQueue = queue.SimpleQueue()
        self._idle = threading.Semaphore(0)
        self._threads: list[_Thread] = []

    def submit(self, function, /, *args, **named) -> Future:
        future: Future = Future()
        self._work.put((future, function, args, named))
        if not self._idle.acquire(blocking=False) and len(self._threads) < self._jobs:
            thread = _Thread(self._serve, f"{self._name}-{len(self._threads) + 1}")
            self._threads.append(thread)
            try:
                thread.start()
            except RuntimeError:  # the system gives no more of them: those that run do the work
                self._threads.remove(thread)
                if not self._threads:
                    self._do_here(future)
        return future

    def _do_here(self, future: Future) -> None:
        """Do the work that waits, as no thread will. What ends a program (Ctrl-C) is raised at once."""
        _do(*self._work.get_nowait())
        error = future.exception()
        if error is not None and not isinstance(error, Exception):
            raise error

    def _serve(self) -> None:
        while True:
            try:
                item = self._work.get_nowait()
            except queue.Empty:
                self._idle.release()
                item = self._work.get()
            if item is None:
                return
            _do(*item)
            del item  # nothing is held while the thread waits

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


def _do(future: Future, function: Callable, args: tuple, named: dict) -> None:
    if future.set_running_or_notify_cancel():
        try:
            future.set_result(function(*args, **named))
        except BaseException as error:  # whoever waits for the result gets it
            future.set_exception(error)


class _Guarded:
    """An engine or a model reader, as it is, but for a call that would start once the run is stopping."""

    def __init__(self, thing, slots: "Slots"):
        self._thing, self._slots = thing, slots

    def __getattr__(self, name: str):
        return getattr(self._thing, name)

    def read(self, *args):
        self._slots.check()
        return self._thing.read(*args)

    def read_line(self, *args):
        self._slots.check()
        return self._thing.read_line(*args)

    def describe(self, *args):
        self._slots.check()
        return self._thing.describe(*args)


class _Shared(_Guarded):
    """An OCR engine whose `read` waits for its turn."""

    def read(self, image, languages: Sequence[str]) -> list[OcrLine]:
        with self._slots.turn(self._thing):
            return list(self._thing.read(image, languages))  # a generator would do its work after the turn


class Slots:
    """What the pages and the files of one run share.

    A thread takes what it needs in one order: a place for an image, then the locks of what may not be
    called twice at once, then an OCR slot. It waits for nothing while it holds a slot, so no two threads
    can wait for each other. An engine's own time limit starts once it has its slot."""

    def __init__(self, jobs: int):
        self._allow(jobs)
        self._locks: dict[int, tuple[object, threading.Lock]] = {}  # by id(); the thing itself keeps it valid
        self._versions: dict[int, tuple[object, str]] = {}  # the same
        self._watched: list = []
        self._guard = threading.Lock()
        self._stopping = threading.Event()
        self.cause: BaseException | None = None  # what stopped the run, when that is known

    def _allow(self, jobs: int) -> None:
        self.jobs = jobs
        self._ocr = threading.BoundedSemaphore(jobs)
        self._images = threading.BoundedSemaphore(jobs + 1)

    def narrow(self) -> None:
        """Go on with half as many jobs, when the system has no room for more. For a moment at which none runs."""
        self._allow(max(1, self.jobs // 2))

    # ---- turns

    def _wait_for(self, what) -> None:
        """Take a lock or a place, unless the run stops first."""
        while not what.acquire(timeout=_POLL):
            self.check()
        if self._stopping.is_set():
            what.release()
            raise Stopped

    def _locks_of(self, things) -> list[threading.Lock]:
        """The locks of those of `things` that may not be called twice at once, always in the order in which
        the run first met them."""
        alone = {id(thing): thing for thing in things if not says_parallel(thing)}
        with self._guard:
            for key, thing in alone.items():
                self._locks.setdefault(key, (thing, threading.Lock()))
            return [lock for key, (_, lock) in self._locks.items() if key in alone]

    @contextmanager
    def _holding(self, wanted) -> Iterator[float]:
        started, held = time.monotonic(), []
        try:
            for one in wanted:
                self._wait_for(one)
                held.append(one)
            yield time.monotonic() - started
        finally:
            for one in reversed(held):
                one.release()

    def turn(self, *things):
        """A context in which `things` are this thread's to call, one OCR slot included. It gives the seconds
        the thread waited."""
        return self._holding([*self._locks_of(things), self._ocr])

    def alone(self, *things):
        """The same without an OCR slot, for a model that is no OCR engine."""
        return self._holding(self._locks_of(things))

    def share(self, engine: OcrEngine) -> OcrEngine:
        """`engine`, whose `read` now waits for its turn."""
        return _Shared(engine, self)

    def guard(self, thing):
        """`thing`, for a thread that already has its turn: its next call raises `Stopped` if the run stops."""
        return _Guarded(thing, self)

    def version(self, thing) -> str:
        """What `thing.version()` says, asked once a run, and never while another thread has its turn."""
        if id(thing) not in self._versions:
            with self.alone(thing):
                self._versions[id(thing)] = (thing, thing.version())
        return self._versions[id(thing)][1]

    def image(self) -> Callable[[], None]:
        """See `Pages.image`."""
        self._wait_for(self._images)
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
        are killed. An OCR call that is running ends by itself."""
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

    def image(self) -> Callable[[], None]:
        """Wait for a place for one drawn page. What it returns gives the place back: once, however often it is
        called."""
        done = self._slots.image()
        self._places.append(done)
        return done

    def run(self, function: Callable, *args) -> Callable:
        """Start the work on one page, and return a function that waits for its result. With one job the page is
        done at once, in this thread."""
        if self._pool is None:
            result = function(*args)
            return lambda: result
        return self._pool.submit(function, *args).result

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
            seconds = None if len(self._running) >= self.jobs else 0
            ended = wait(self._running, seconds, FIRST_COMPLETED).done
            if not ended:
                return
            self._finish(ended)

    def add(self, work: Callable, finish: Callable) -> None:
        """Let a thread do `work()`. Then `finish`, called here with what it returned, gives the result."""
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
            self._finish(wait(self._running, return_when=FIRST_COMPLETED).done)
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
                self._finish(wait(self._running, return_when=FIRST_COMPLETED).done)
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
