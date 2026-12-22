"""Doing several pages and files at once, within limits that the whole run shares.

The pages of a PDF wait for OCR, which is a program of its own (Tesseract) or releases the interpreter
(EasyOCR), so threads are enough for them. The files of a folder are read and written by processes
(isolation.py), and a thread for each waits for them. `Slots` is what the threads of one run share: how many
may be in OCR at once, how many drawn pages may be held, and which engines may not be called twice at once.
Nothing here changes what is read: `Config.jobs` is in no hash and in no key.
"""

import math
import os
import queue
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Executor, Future, wait
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .ocr import OcrEngine, OcrLine

MOST = 4  # jobs at once when nobody says how many: what the time limits and the memory are measured with
_CGROUP = Path("/sys/fs/cgroup")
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


def count(config: Config) -> int:
    """How many pages or files to read at once: `config.jobs`, or for 0 one a processor, up to 4."""
    if config.jobs < 0:
        raise ValueError(f"jobs must be 0 (one a processor, up to {MOST}) or more, not {config.jobs}")
    return config.jobs or min(MOST, processors())


class Pool(Executor):
    """Up to `jobs` threads, started when they are needed, that run what they are given.

    The pool of the standard library notes a thread once it has started it: when Ctrl-C comes in between, it
    does not wait for that thread at the end. This one notes it first, so no thread outlives `shutdown`."""

    def __init__(self, jobs: int, name: str):
        self._jobs, self._name = jobs, name
        self._work: queue.SimpleQueue = queue.SimpleQueue()
        self._idle = threading.Semaphore(0)
        self._threads: list[threading.Thread] = []

    def submit(self, function, /, *args, **named) -> Future:
        future: Future = Future()
        self._work.put((future, function, args, named))
        if not self._idle.acquire(blocking=False) and len(self._threads) < self._jobs:
            name = f"{self._name}-{len(self._threads) + 1}"
            thread = threading.Thread(target=self._serve, name=name, daemon=True)
            self._threads.append(thread)
            thread.start()
        return future

    def _serve(self) -> None:
        while True:
            try:
                item = self._work.get_nowait()
            except queue.Empty:
                self._idle.release()
                item = self._work.get()
            if item is None:
                return
            future, function, args, named = item
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(function(*args, **named))
                except BaseException as error:  # whoever waits for the result gets it
                    future.set_exception(error)
            del item, future, function, args, named  # nothing is held while the thread waits

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        while cancel_futures:
            try:
                self._work.get_nowait()[0].cancel()
            except queue.Empty:
                break
        for _ in self._threads:
            self._work.put(None)
        for thread in self._threads if wait else ():
            _join(thread)


def _join(thread: threading.Thread) -> None:
    """Wait for `thread` to end. When Ctrl-C came while it was being started, it may only be about to run."""
    for _ in range(100):
        try:
            return thread.join()
        except RuntimeError:  # it has not started: soon, or never
            time.sleep(0.01)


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
            return self._thing.read(image, languages)


class Slots:
    """What the pages and the files of one run share.

    A thread takes what it needs in one order: a place for an image, then the locks of what may not be
    called twice at once, then an OCR slot. It waits for nothing while it holds a slot, so no two threads
    can wait for each other. An engine's own time limit starts once it has its slot."""

    def __init__(self, jobs: int):
        self.jobs = jobs
        self._ocr = threading.BoundedSemaphore(jobs)
        self._images = threading.BoundedSemaphore(jobs + 1)
        self._locks: dict[int, tuple[object, threading.Lock]] = {}  # by id(); the thing itself keeps it valid
        self._watched: list = []
        self._guard = threading.Lock()
        self._stopping = threading.Event()
        self.cause: BaseException | None = None  # what stopped the run, when that is known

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
        alone = {id(thing): thing for thing in things if not getattr(thing, "parallel", False)}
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

    def image(self) -> None:
        """Wait for a place for one drawn page. Give it back with `image_done`."""
        self._wait_for(self._images)

    def image_done(self) -> None:
        self._images.release()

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
    def pages(self) -> Iterator[Callable[..., Callable]]:
        """Gives `run(function, *args)`, which starts the work of one page and returns a function that waits
        for its result. With one job the page is done at once, in this thread. Leaving waits for the pages
        that are running, and drops those that have not started."""
        if self.jobs == 1:

            def here(function, *args):
                result = function(*args)
                return lambda: result

            yield here
            return
        pool = Pool(self.jobs, "ragnaroq-page")
        try:
            yield lambda function, *args: pool.submit(function, *args).result
        except Exception:
            raise
        except BaseException as error:  # Ctrl-C: the pages that wait for a turn must not wait any more
            self.stop(error)
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)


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
    the work that has not started and waits for the threads."""

    def __init__(self, jobs: int, slots: Slots, name: str, deliver: Callable):
        self.jobs, self._slots, self._deliver = jobs, slots, deliver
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

    def _finish(self, ended) -> None:
        for future in ended:
            place = self._running.pop(future)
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
            if error is not None:
                self._slots.stop(error)
            if self._pool is not None:
                self._pool.shutdown(wait=True, cancel_futures=True)
