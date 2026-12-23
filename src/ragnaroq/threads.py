"""A thread that is not waited for in vain.

Where memory is short, a thread can end where no `except` is reached: before it begins, when it finds none for its
first step, or at any call after that. `threading` waits for the first for ever, and a queue or a future for the
second. So whoever waits for a thread of this package looks now and then (`LOOK`) whether there still is one.
"""

import math
import threading
import time
import weakref
from collections.abc import Callable

LOOK = 1.0  # seconds between two looks at whether a thread that is waited for has ended
_BEGIN = 0.1  # the same, for one that has just been started


class _Begun(threading.Event):
    """What `Thread.start` waits for: that the new thread says it runs."""

    life: Callable[[], object] | None = None  # a weak reference to what only the new thread holds

    def over(self) -> bool:
        return self.life is None or self.life() is None

    def wait(self, timeout: float | None = None) -> bool:
        if timeout is not None:
            return super().wait(timeout)
        while not super().wait(_BEGIN):
            if self.over() and not self.is_set():
                raise RuntimeError("can't start new thread")  # as Python says when the system gives none
        return True


class Helper(threading.Thread):
    """A thread that does `work(*args)`, and ends with the program (a daemon)."""

    def __init__(self, work: Callable, *args, name: str | None = None):
        super().__init__(target=work, args=args, name=name, daemon=True)
        self._started = _Begun()  # `Thread` has another
        self.finished = False  # whether the work came to its end

    @property
    def _bootstrap(self) -> Callable:
        """What `Thread.start` has the new thread call. That thread lets go of it when it ends, however it does,
        and nothing else holds it."""
        first = super()._bootstrap
        self._started.life = weakref.ref(first)
        return first

    def start(self) -> None:
        try:
            super().start()
        except RuntimeError:
            getattr(threading, "_limbo", {}).pop(self, None)  # where `Thread` keeps those that have not begun
            raise

    def run(self) -> None:
        super().run()
        self.finished = True

    def gone(self) -> bool:
        """Whether nobody has to wait for it: it has ended, or was not started."""
        return self._started.over()

    def lost(self) -> bool:
        """Whether it ended before its work was done."""
        return self.gone() and not self.finished

    def wait(self, until: float = math.inf) -> None:
        """Wait for its end, but not longer than `until` (`time.monotonic`). `join` cannot do it: in Python 3.12 one
        that Ctrl-C interrupts takes the thread for ended."""
        pause = 0.0
        while not self.gone() and time.monotonic() < until:
            time.sleep(pause)
            pause = min(0.05, 2 * pause + 0.0001)
