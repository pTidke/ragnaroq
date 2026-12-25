"""A thread that ends before it begins, or in the middle of its work, because it finds no memory. `threading`
waits for the first for ever, and a queue or a future for the second. A run must not."""

import contextlib
import queue
import subprocess
import sys
import threading
import time
from concurrent.futures import Future
from pathlib import Path

import pytest
from test_jobs import ONE, Bars, bars, children, expected, index, ours, state, texts
from test_shortage import a_mixed_folder, free_places

from ragnaroq import Config, convert, isolation, jobs, pipeline
from ragnaroq.threads import Helper


class Dying:
    """The threads that are started with one of these numbers find no memory `when` they do."""

    def __init__(self, patched, when: str, numbers):
        self.started, self.numbers, self.ended = 0, set(numbers), []
        name = {"before it begins": "_bootstrap", "before its work": "run"}[when]
        real = getattr(threading.Thread, name)

        def step(thread):
            self.started += 1
            if self.started in self.numbers:
                self.ended.append(thread.name)
                raise MemoryError
            real(thread)

        patched.setattr(threading.Thread, name, step)


@pytest.fixture
def quiet(monkeypatch):
    """What Python says on stderr of such a thread is for no test to repeat."""
    monkeypatch.setattr(sys, "unraisablehook", lambda _: None)
    monkeypatch.setattr(threading, "excepthook", lambda _: None)


def within(seconds: float, work):
    """What `work()` returns, or the error it raises. A test must not wait for ever either."""
    made = []

    def do():
        try:
            made.append((work(), None))
        except BaseException as error:
            made.append((None, error))

    thread = threading.Thread(target=do, daemon=True)
    thread.start()
    thread.join(seconds)
    assert made, "it still waits"
    result, error = made[0]
    if error is not None:
        raise error
    return result


def test_a_thread_that_ends_before_it_begins_was_not_started(monkeypatch, quiet):
    def start():
        thread = Helper(print, name="ragnaroq-test")
        with monkeypatch.context() as patched:
            Dying(patched, "before it begins", {1})
            thread.start()

    with pytest.raises(RuntimeError, match="can't start new thread"):  # as when the system gives none
        within(5, start)
    assert not ours()


@pytest.mark.timing
def test_a_thread_says_whether_it_has_ended_and_whether_its_work_is_done(quiet):
    gate, given = threading.Event(), []
    thread = Helper(lambda *args: (gate.wait(5), given.extend(args)), 1, 2, name="ragnaroq-test")
    assert thread.gone() and thread.daemon  # not started: nobody has to wait for it
    thread.start()
    assert not thread.gone() and not thread.finished
    started = time.monotonic()
    thread.wait(started + 0.2)
    assert 0.2 <= time.monotonic() - started < 2 and not thread.gone()
    gate.set()
    thread.wait()
    assert thread.gone() and thread.finished and given == [1, 2] and not ours()

    broken = Helper(lambda: 1 / 0)
    broken.start()
    broken.wait()
    assert broken.gone() and not broken.finished


@pytest.mark.parametrize("when", ["before it begins", "before its work"])
@pytest.mark.parametrize("what", ["its answers", "its words on stderr", "what it is asked"])
def test_a_worker_whose_threads_find_no_memory_is_not_waited_for(what, when, monkeypatch, quiet):
    reader = isolation.FileReader(Config())
    number = 2 + ["its answers", "its words on stderr", "what it is asked"].index(
        what
    )  # 1 is that of `within`

    def read():
        return [line.text for line in reader.read(b"# A note", "a.md").document.lines()]

    with monkeypatch.context() as patched:
        Dying(patched, when, {number})
        if what == "its words on stderr" and when == "before its work":
            assert within(10, read) == ["A note"]  # it answers without them
        else:
            with pytest.raises(isolation.BudgetExceeded) as failed:
                within(10, read)
            rule = "reader.not-started" if when == "before it begins" else "reader.killed"
            assert failed.value.rule == rule and not children()
    with reader:
        assert read() == ["A note"]


@pytest.mark.parametrize("when", ["before it begins", "before its work"])
def test_the_writer_is_not_waited_for_either(when, monkeypatch, quiet):
    """It has no time limit."""
    writer = isolation.Writer()
    with monkeypatch.context() as patched:
        Dying(patched, when, {2})
        with pytest.raises(isolation.WriterFailed):
            within(10, lambda: writer.call(len, "abc"))
    assert not children()
    assert writer.call(len, "abc") == 3
    writer.close()


def test_the_writer_does_not_write_on_while_the_caller_does(tmp_path):
    """The caller then writes the files itself, in the same place."""
    writer = isolation.Writer()
    assert writer.call(len, "abc") == 3 and len(children()) == 1
    with pytest.raises(isolation.WriterFailed):
        writer.call(lambda: None)  # it cannot be sent
    assert not children()
    writer.close()


def heading(reader: isolation.FileReader, words: str) -> str:
    """What a reader makes of a file with nothing but that heading."""
    (line,) = reader.read(f"# {words}".encode(), "a.md").document.lines()
    return line.text


@pytest.mark.parametrize("who", ["a file reader", "a page reader", "the writer"])
def test_an_answer_that_was_not_taken_is_never_that_to_the_next_question(who, monkeypatch):
    """The thread that asked had an error, such as one of memory, before the answer came."""

    def ask(worker, name: str):
        if who == "a file reader":
            return heading(worker, name)
        if who == "a page reader":
            return worker.read(int(name), False).page.number
        return worker.call(str, name)

    pages = isolation.PageReader(bars(3), Config())
    made = {
        "a file reader": lambda: isolation.FileReader(Config()),
        "a page reader": lambda: pages,
        "the writer": isolation.Writer,
    }
    worker, real, left = made[who](), isolation._Worker._reply, [MemoryError()]

    def reply(self, seconds):
        if left:
            raise left.pop()
        return real(self, seconds)

    monkeypatch.setattr(isolation._Worker, "_reply", reply)
    with pages, contextlib.closing(worker):
        with pytest.raises((MemoryError, isolation.WriterFailed)):
            ask(worker, "1")
        assert [str(ask(worker, name)) for name in ("2", "3")] == ["2", "3"]


def test_a_question_for_which_there_is_no_memory_is_not_waited_for(monkeypatch):
    real, left, said = isolation._send, [1], []

    def send(stream, message):
        if left and threading.current_thread() is not threading.main_thread():
            left.pop()
            raise MemoryError
        return real(stream, message)

    monkeypatch.setattr(isolation, "_send", send)
    monkeypatch.setattr(threading, "excepthook", said.append)
    with isolation.FileReader(Config()) as reader:
        with pytest.raises(isolation.BudgetExceeded) as failed:
            reader.read(b"# A note", "a.md")
        assert failed.value.rule == "reader.killed" and not left and not children()
        assert not said  # no traceback on stderr
        assert heading(reader, "A note") == "A note"


@pytest.mark.parametrize("name", ["share", "watch", "pages"])
def test_no_process_stays_when_the_reading_of_a_pdf_cannot_begin(name, monkeypatch):
    def full(*args):
        raise MemoryError

    monkeypatch.setattr(jobs.Slots, name, full)
    with pytest.raises(MemoryError):
        convert(bars(2), config=ONE, engines=[Bars()])
    assert not children()


@pytest.mark.parametrize("when", ["before it begins", "before its work"])
@pytest.mark.parametrize("ending", [{2}, {2, 3}, {3}])
def test_a_pool_ends_its_work_though_threads_find_no_memory(ending, when, monkeypatch, quiet):
    pool = jobs.Pool(3, "ragnaroq-test")

    def work():
        futures = [pool.submit(lambda n=number: (time.sleep(0.05), n * 2)[1]) for number in range(9)]
        return [pool.result(future) for future in futures]

    with monkeypatch.context() as patched:
        Dying(patched, when, ending)
        assert within(20, work) == [number * 2 for number in range(9)]
    within(5, pool.shutdown)
    assert not ours()


@pytest.mark.parametrize("size", [1, 3])
def test_the_work_of_a_thread_that_finds_no_memory_has_an_error(size, monkeypatch, quiet):
    """Where no `except` is reached, as in the call of what would have reached one."""
    pool, real, calls = jobs.Pool(size, "ragnaroq-test"), jobs._do, []

    def do(*item):
        calls.append(1)
        if len(calls) == 2:
            raise MemoryError
        real(*item)

    def result(future):
        try:
            return pool.result(future)
        except MemoryError:
            return "no memory"

    def work():
        return [result(future) for future in [pool.submit(abs, number) for number in range(5)]]

    monkeypatch.setattr(jobs, "_do", do)
    made = within(20, work)
    assert made.count("no memory") >= 1 and set(made) <= {0, 1, 2, 3, 4, "no memory"}
    assert within(5, lambda: pool.result(pool.submit(abs, -7))) == 7
    within(5, pool.shutdown)
    assert not ours()


class Tiring:
    """A queue over which the first `tired` threads that have nothing to do find no memory, and end."""

    tired, kind = 1, queue.SimpleQueue

    def __init__(self):
        real = self.kind()
        self.put, self.empty, self.get_nowait, self._get = real.put, real.empty, real.get_nowait, real.get

    def get(self):
        with contextlib.suppress(queue.Empty):
            return self.get_nowait()
        if type(self).tired:
            type(self).tired -= 1
            raise MemoryError
        return self._get()


def waits_until(true, seconds: float = 5) -> None:
    until = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < until
        time.sleep(0.01)


@pytest.mark.parametrize("seen", [True, False])
def test_a_pool_does_not_count_on_a_thread_that_ended_with_nothing_to_do(seen, monkeypatch, quiet):
    """The thread had said that it was free for more work. `seen`: a look at the threads found it gone already."""
    monkeypatch.setattr(Tiring, "tired", 1)
    with monkeypatch.context() as patched:
        patched.setattr(queue, "SimpleQueue", Tiring)
        pool = jobs.Pool(2, "ragnaroq-test")
    assert within(5, lambda: pool.result(pool.submit(abs, -1))) == 1
    waits_until(lambda: not ours())
    if seen:
        pool.bury()
    assert within(5, lambda: [pool.result(pool.submit(abs, -number)) for number in (2, 3)]) == [2, 3]
    within(5, pool.shutdown)
    assert not ours()


def test_a_pool_does_itself_what_a_thread_left_when_the_system_gives_no_other(monkeypatch, quiet):
    pool, real, begun = jobs.Pool(2, "ragnaroq-test"), threading.Thread.start, []

    def start(thread):
        if begun:
            raise RuntimeError("can't start new thread")
        begun.append(thread)
        real(thread)

    def work():
        with monkeypatch.context() as patched:
            patched.setattr(threading.Thread, "start", start)
            Dying(patched, "before its work", {1})
            first = pool.submit(abs, -1)
            waits_until(lambda: not ours())
            return [pool.result(future) for future in (first, pool.submit(abs, -2))]

    assert within(10, work) == [1, 2]


def test_a_page_is_read_though_the_thread_that_was_free_for_it_ended(monkeypatch, quiet):
    """While the page waited for a place, which another file of the run held."""
    monkeypatch.setattr(Tiring, "tired", 1)
    monkeypatch.setattr(queue, "SimpleQueue", Tiring)
    slots = jobs.Slots(2)
    held = [slots.image(), slots.image()]  # two of the three places

    def other_file(number):
        if number == 1:  # it takes the place of this page, too
            taker.start()
            time.sleep(0.25)  # not a multiple of `_POLL`, at which the next page asks for a place again

    def take():
        slots._images.acquire()
        time.sleep(1)
        slots._images.release()
        for done in held[:2]:
            done()

    taker = threading.Thread(target=take, daemon=True)
    engine = Bars(other_file, parallel=True)
    document = within(30, lambda: convert(bars(2), config=Config(jobs=2), engines=[engine], slots=slots))
    taker.join(10)
    assert texts(document) == expected(2) and free_places(slots) == 3 and not ours()


@pytest.mark.parametrize("ending", [{2}, {2, 3}, {1, 2, 5}], ids=str)
@pytest.mark.parametrize("config", [Config(jobs=2), Config(jobs=4)], ids=["two jobs", "four"])
def test_a_long_document_is_whole_though_threads_end_over_its_pages(config, ending, monkeypatch, quiet):
    """A page is drawn once one before it has given its place back, which the thread that ended does not do."""
    real, calls, slots = jobs._do, [], jobs.Slots(config.jobs)

    def do(*item):
        calls.append(1)
        if len(calls) in ending:
            raise MemoryError
        real(*item)

    monkeypatch.setattr(jobs, "_do", do)
    engine = Bars(parallel=True)
    document = within(30, lambda: convert(bars(12), config=config, engines=[engine], slots=slots))
    assert texts(document) == expected(12) and not [flag for page in document.pages for flag in page.flags]
    assert free_places(slots) == config.jobs + 1 and not ours()


@pytest.mark.parametrize("to_say_so", [True, False])
def test_a_page_whose_work_found_no_memory_to_begin_gives_its_place_back(to_say_so, monkeypatch, quiet):
    """Not even for the call of what gives it back, nor, without `to_say_so`, for telling anyone of its end."""
    real, calls, slots = pipeline._read_image, [], jobs.Slots(2)
    tell, told = Future._invoke_callbacks, []

    def read(*args):
        calls.append(1)
        if len(calls) <= 3:
            time.sleep(0.1)  # until the page's work is noted
            raise MemoryError
        return real(*args)

    def end(future):
        if not to_say_so and len(told) < 3 and threading.current_thread().name.startswith("ragnaroq-page"):
            told.append(1)
            raise MemoryError
        tell(future)

    monkeypatch.setattr(pipeline, "_read_image", read)
    monkeypatch.setattr(Future, "_invoke_callbacks", end)
    engine = Bars(parallel=True)
    document = within(30, lambda: convert(bars(9), config=Config(jobs=2), engines=[engine], slots=slots))
    assert texts(document) == expected(9) and free_places(slots) == 3


@pytest.mark.parametrize(
    ("number_of_jobs", "calls", "lost"),
    [(1, {3}, 1), (1, {1, 2, 3}, 3), (2, {3, 6}, 1), (2, set(range(8)), 2)],
)
def test_a_page_whose_work_finds_no_memory_even_by_itself_costs_no_other_page(
    number_of_jobs, calls, lost, monkeypatch
):
    """With one job, or when it is read once more after the others."""
    real, made = pipeline._read_image, []

    def read(*args):
        made.append(1)
        if len(made) in calls:
            raise MemoryError
        return real(*args)

    monkeypatch.setattr(pipeline, "_read_image", read)
    slots, config, engines = jobs.Slots(number_of_jobs), Config(jobs=number_of_jobs), [Bars(parallel=True)]
    document = within(30, lambda: convert(bars(5), config=config, engines=engines, slots=slots))
    failed = [page.flags for page in document.pages if page.kind == "failed"]
    assert (len(failed), len(texts(document)), free_places(slots)) == (lost, 5 - lost, number_of_jobs + 1)
    said = {(flag.rule, flag.message) for flags in failed for flag in flags}
    assert said == {("reader.killed", "No memory was left to read this page.")}


RUN = """
import sys, threading
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from test_jobs import FOUR, ONE, index
from test_threads import Dying
from ragnaroq import jobs


class Patched:
    setattr = staticmethod(setattr)


root, when, numbers = Path(sys.argv[2]), sys.argv[3], [int(number) for number in sys.argv[4].split()]
if when == "in its work":
    real, calls = jobs._do, []

    def do(*item):
        calls.append(1)
        if len(calls) in numbers:
            raise MemoryError
        real(*item)

    jobs._do = do
else:
    Dying(Patched, when, numbers)
print(index(root, FOUR).failed)
"""


@pytest.fixture(scope="module")
def whole(tmp_path_factory) -> dict[str, bytes]:
    """What a run with one job makes of the folder."""
    root = a_mixed_folder(tmp_path_factory.mktemp("whole") / "root")
    assert index(root, ONE).failed == 0
    return state(root)


@pytest.mark.parametrize("when", ["before it begins", "before its work", "in its work"])
@pytest.mark.parametrize("numbers", ["1", "3 9", "14"])
def test_a_run_reads_everything_though_threads_find_no_memory(when, numbers, whole, tmp_path):
    root = a_mixed_folder(tmp_path / "root")
    command = [sys.executable, "-c", RUN, Path(__file__).parent, root, when, numbers]
    ran = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout) == (0, "0\n"), ran.stderr
    assert "MemoryError" in ran.stderr and state(root) == whole
