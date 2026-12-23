"""OCR engines sit behind one small interface so they can be compared and swapped.

An engine reads an image and returns lines with pixel boxes. It never sees another
engine's output or any expected text.

Pages and files can be read at once, in threads, when every engine says how it may be called
then, with an attribute `parallel`:

- `True`: from any thread, and several times at once. Its calls share nothing.
- `False`: from any thread and in any order, but once at a time. No other OCR runs beside it, because a
  model in this process computes on every processor.

An engine that says nothing is called page after page, in their order, in the thread that
called `convert` or `index`, so everything is read one after another. What a parent class says
is about the `read` of that class: one that writes its own says it again. The same holds for a
third reader (`LineReader`) and an image describer.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


class EngineUnavailable(RuntimeError):
    """The engine's program or package is not installed."""


class EngineTimeout(RuntimeError):
    """The engine was stopped at its time limit. Another try, or a longer limit, may read the image."""


class EngineKilled(RuntimeError):
    """The system stopped the engine, as it does when memory runs out. Another try may read the image."""


@dataclass(frozen=True)
class OcrLine:
    text: str
    box: tuple[float, float, float, float]  # x0, top, x1, bottom in image pixels
    confidence: float | None = None  # an engine signal, never a reason to accept
    block: int | None = None  # the block of text it stands in, by the engine's own count, if it names them


@runtime_checkable
class OcrEngine(Protocol):
    name: str

    def version(self) -> str: ...

    def read(self, image, languages: Sequence[str]) -> list[OcrLine]: ...


def available(
    languages: Sequence[str] = ("eng",),
    *,
    easyocr_models: str | None = None,
    easyocr_download: bool = False,
    timeout: float = 120.0,
) -> list[OcrEngine]:
    """Engines that can run on this machine, most established first. The first is the
    one whose lines are kept; the others only confirm or dispute them.

    An engine that needs model files is loaded here, so one whose models are missing
    is left out now instead of failing on every page. `timeout` is the seconds Tesseract
    may take for one image; EasyOCR runs in this process and cannot be stopped."""
    from .easyocr import EasyOcr
    from .tesseract import TesseractCli

    tesseract = TesseractCli(timeout=timeout)
    tesseract.by_setting = True
    found: list[OcrEngine] = []
    for engine in (tesseract, EasyOcr(easyocr_models, easyocr_download)):
        try:
            engine.version()
            prepare = getattr(engine, "prepare", None)
            if prepare:
                prepare(languages)
        except EngineUnavailable:
            continue
        found.append(engine)
    return found


def disable_xet() -> None:
    """Make huggingface_hub download over plain HTTPS: Xet transfers hang behind a proxy. The
    library reads `HF_HUB_DISABLE_XET` once, when it is first imported (and transformers imports
    it), so the variable alone is too late: its constant is set as well, right before a download."""
    import os

    os.environ["HF_HUB_DISABLE_XET"] = "1"
    try:
        from huggingface_hub import constants

        constants.HF_HUB_DISABLE_XET = True
    except ImportError:
        pass


class LineUnreadable(RuntimeError):
    """A line reader gave up on one crop. The message says why and is shown to a reviewer."""


@runtime_checkable
class LineReader(Protocol):
    """Reads one cropped line image as text, for the third-reader stage."""

    name: str

    def version(self) -> str:
        """Identifies the model and its settings. Must work without loading the model."""
        ...

    def prepare(self) -> None:
        """Load the model. Idempotent; called before the first read that needs it."""
        ...

    def read_line(self, image, max_new_tokens: int, seconds: float) -> str:
        """The text of the line in `image`, or raise LineUnreadable."""
        ...
