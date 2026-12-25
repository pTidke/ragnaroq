"""Settings. Everything that changes the output is here and is hashed into the result."""

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field

# The version of the trust rules for each kind of text. A file's judging key holds those of its format, so after a
# release that changes a rule only the files the rule judges are judged again, from their stored documents, and none
# is read. The release raises the kinds the rule belongs to, and `Policy.version`: a check in validators.DEFAULT
# belongs to every kind, one in validators.READING to "image".
RULE_VERSIONS = {"text layer": "0.7", "image": "0.7", "third reader": "0.7", "exact": "0.7"}


@dataclass(frozen=True)
class Policy:
    """Decision rules. The thresholds are starting values, measured on synthetic scans and not yet on real paper
    (docs/measuring.md).

    Read "accepted" as "passed every rule we have", with the measured error rates as a guide.
    """

    # 0.2: codes mixing letters and digits are checked (validators/codes.py)
    # 0.3: a third reading (vlm:) settles a disputed scanned line when it matches exactly
    # 0.4: a lone "|" in text read from an image is flagged (validators/marks.py)
    # 0.5: a day holding a letter read for a digit is flagged ("Sth January", validators/dates.py)
    # 0.6: text read straight from a file (exact) is accepted by rule; figures are decided
    # 0.7: a footnote mark is no part of a number or a date (crosscheck.py, validators/dates.py); what is typed
    # into a form is accepted by rule; a line over two columns, a text layer that does not read like words and a
    # table with no ruled lines are flagged
    version: str = "0.7"
    # Two readings of a line agree when their similarity is at least this and
    # every critical token (numbers, dates, section references, negations) matches.
    min_similarity: float = 0.90
    # Accept clean native text when no OCR engine was available to cross-check it.
    accept_native_without_crosscheck: bool = False
    # Accept scanned text read by one engine only.
    accept_single_ocr_reading: bool = False
    # Two readings must also have the same letters and digits (spacing, punctuation
    # and symbols may differ). Without it, readings a letter or two apart can agree,
    # and the line is accepted with the first reader's letters.
    same_letters: bool = False
    # The third-reader rule (see policy._third_reader). A reading that did not match the
    # third reader holds the line back when it has more than this many times the letters
    # of the matched text: it saw text the others missed. And the matched text holds the
    # line back when it shares this many consecutive words with a neighbouring line:
    # it probably runs into that line.
    third_reader_letter_ratio: float = 1.15
    third_reader_neighbour_words: int = 4


@dataclass(frozen=True)
class ThirdReaderSettings:
    """How disputed scanned lines are redrawn and cropped for the third reader (third.py)."""

    dpi: int = 300
    pad_points: float = 2.0  # added left and right of the line's box, none above or below
    frame_pixels: int = 12  # white border around the crop
    # The token limit is what stops a model that repeats itself, and it is deterministic.
    # The time limit is only a safety net: it is wall-clock time, so on a slow or busy
    # machine it could change which lines get a reading.
    max_new_tokens: int = 160
    line_seconds: float = 120.0
    # Wall-clock limit for the whole stage; lines not reached are left for a person.
    # Not part of the cache key: it changes how many lines are read, not what a crop reads as.
    budget_seconds: float | None = None


def _finite(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


@dataclass(frozen=True)
class NamesSettings:
    """How the names stage (semantic/stage.py) is run. It never changes what is read or how a file is cut,
    so it is left out of the reading key and of `Config.sha256()`: a file is not read again because of it."""

    # The time one document may take the model. A timeout is cached with the limit it was asked under, and
    # asked again when a later run allows more. Three times the 95th percentile of the chosen model's time per
    # document on the names tuning set (10.33 s), rounded up, and at least 30 (Task 15 Step 4).
    seconds: float = 31.0
    # Wall-clock limit for the whole stage in one run; documents not reached are skipped and flagged.
    budget_seconds: float | None = None

    def __post_init__(self):
        if not _finite(self.seconds) or self.seconds <= 0:
            raise ValueError(f"names.seconds must be a finite number greater than 0, not {self.seconds!r}")
        if self.budget_seconds is not None and (not _finite(self.budget_seconds) or self.budget_seconds < 0):
            raise ValueError(
                f"names.budget_seconds must be None or a finite number of at least 0, not {self.budget_seconds!r}"
            )


@dataclass(frozen=True)
class Config:
    dpi: int = 200
    languages: tuple[str, ...] = ("eng",)
    max_bytes: int = 100 * 1024**2
    max_pages: int = 1000
    max_render_pixels: int = 16_000_000
    min_native_chars: int = 20
    blank_dark_fraction: float = 0.0005
    # Lines made only of these scripts stay in document.json as evidence but are left
    # out of Markdown and chunks, and never need review. Example: ("Deva",).
    exclude_scripts: tuple[str, ...] = ()
    # The running headers, footers and page numbers of a PDF (see furniture.py) stay in document.json
    # and are left out of Markdown and chunks. Off, they are text like any other.
    drop_furniture: bool = True
    chunk_chars: int = 1200
    # How many OCR engines cross-check a page that has a text layer. One independent
    # reading is enough to confirm text the PDF already carries; the further engines
    # are for scanned pages, where every word comes from OCR, and running them on
    # every text page would multiply the time for little gain.
    native_crosscheck_engines: int = 1
    # A scanned page whose image holds fewer dots per inch than this is read at
    # `low_res_render_dpi` instead of `dpi`. Measured: on 110-dpi scans, reading at
    # 300 instead of 200 removed every critical error the rules let through (3 to 0)
    # and a quarter of all accepted mistakes, for about 1.7 times the reading time.
    low_res_source_dpi: int = 150
    low_res_render_dpi: int = 300
    # A page with more than `max_render_pixels` at its resolution is drawn at the largest that fits
    # (`render.reduced`), but not under this one: small print is lost there. A page too large even for that
    # is not drawn (`render.too-large`). It keeps its text layer, which nothing then checks.
    min_render_dpi: int = 100
    # Safety limits for PDFs you did not choose (see isolation.py). Each page's text
    # layer is read, and the page drawn, in a worker process that is stopped after
    # `page_timeout_seconds` and may use at most `page_memory_mb`; a page with more
    # than `max_page_chars` characters is not read. A page that breaks a limit fails
    # alone, flagged with the limit. `isolate_pages` off reads pages in this process:
    # quicker to start, with no time or memory limit.
    isolate_pages: bool = True
    page_timeout_seconds: float = 60.0
    page_memory_mb: int = 2048
    # The time one file that is not a PDF may take to read (the worker is stopped after it).
    file_timeout_seconds: float = 120.0
    # The time Tesseract may take for one page or image, counted from when it starts. What it did not
    # read is tried once more by the next run, and again under a longer limit (FileEntry.ocr_limit).
    ocr_timeout_seconds: float = 120.0
    max_page_chars: int = 200_000
    # Limits for structured files (JSON, CSV, XML): nesting depth, and cells or lines read.
    max_depth: int = 200
    max_cells: int = 200_000
    # Limits for zip-based files (Excel, Word, PowerPoint): what the archive may unpack to,
    # and how many entries it may hold.
    max_unzipped_bytes: int = 500 * 1024**2
    max_zip_entries: int = 10_000
    # Largest image a reader will take from a file's folder or a data: URI.
    max_image_bytes: int = 20 * 1024**2
    # Most OCR lines copied onto the figures of one document; past it a figure keeps its
    # description and loses its lines (each figure holds its own copy of an image's lines).
    max_figure_ocr_lines: int = 20_000
    # The files of a folder that `ragnaroq index` leaves out: patterns as `[chunking]` in `ragnaroq.toml` takes
    # them, matched against the path from the folder's root, or a folder's path with a "/" at its end. It decides
    # which files are read, not how, so it is in no hash and in no key.
    exclude: tuple[str, ...] = ()
    # How many pages of a PDF, and files of a folder, are read at once: 0 is what suits the machine, up to 4
    # (see jobs.py). It changes nothing that is written, so it is in no hash and in no key.
    jobs: int = 0
    policy: Policy = field(default_factory=Policy)
    third_reader: ThirdReaderSettings = field(default_factory=ThirdReaderSettings)
    names: NamesSettings = field(default_factory=NamesSettings)

    def __post_init__(self):
        # A single string would be taken letter by letter, and its "*" would leave every file out.
        if isinstance(self.exclude, str) or not all(isinstance(one, str) and one for one in self.exclude):
            raise ValueError(f'exclude must be patterns, such as ("drafts/", "*.tmp"), not {self.exclude!r}')

    def sha256(self) -> str:
        # The names stage reads document.json and never changes it, so its settings are not part of it, and
        # neither is how much is read at once, nor which files of a folder are not read.
        ignored = ("names", "jobs", "exclude")
        settings = {key: value for key, value in asdict(self).items() if key not in ignored}
        return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()

    def reading_sha256(self) -> str:
        """The settings that change what is read, leaving out the decision policy: a
        reading can be decided again under another policy without reading it again."""
        return self._reading()

    def folder_reading_sha256(self) -> str:
        """`reading_sha256()` without `chunk_chars`, which a folder keeps in its chunking key: a
        file's reading is not made again when only the chunk size changes."""
        return self._reading(also_ignored={"chunk_chars"})

    def _reading(self, also_ignored: frozenset[str] | set[str] = frozenset()) -> str:
        # The safety limits decide whether a page is read, not how: left out too. And so does the lowest
        # resolution, which is placed in the key of a PDF in a folder, and in that of `evaluate`'s cache. So is
        # whether headers and footers are left out.
        ignored = {"policy", "third_reader", "isolate_pages", "page_timeout_seconds", "page_memory_mb"}
        ignored |= {"min_render_dpi", "drop_furniture"}
        ignored |= {"file_timeout_seconds", "ocr_timeout_seconds"}
        # The limits for JSON, CSV, XML and zip-based files do not change how a PDF is read.
        ignored |= {"max_depth", "max_cells", "max_unzipped_bytes", "max_zip_entries", "max_image_bytes"}
        ignored |= {"max_figure_ocr_lines"}
        # Names are taken from document.json afterwards; they never decide how a file is read. Nor does how
        # much is read at once, or which other files are left out.
        ignored |= {"names", "jobs", "exclude"}
        ignored |= set(also_ignored)
        settings = {key: value for key, value in asdict(self).items() if key not in ignored}
        return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
