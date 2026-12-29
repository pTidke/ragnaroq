"""Readers for files that hold their text exactly (everything but PDF), and the registry
that finds the right one by looking at the content as well as the name.

Only the readers for JSON, CSV and XML live in the core install. The others import their
library when they run, never when this module loads."""

import importlib
import importlib.metadata
import io
import platform
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from ..config import Config
from ..model import Document, Flag, Page
from . import _build

FORMATS = ("pdf", "docx", "xlsx", "pptx", "html", "md", "json", "xml", "csv")


class ReaderUnavailable(RuntimeError):
    """The library a reader needs is not installed."""


class ReaderRefused(Exception):
    """The reader will not read this file; `rule` says why, in a stable identifier."""

    def __init__(self, rule: str, message: str):
        super().__init__(message)
        self.rule = rule
        self.message = message


@dataclass
class ReadResult:
    document: Document
    images: dict[str, bytes] = field(default_factory=dict)  # keyed by figure id
    pictures: dict[str, str] = field(default_factory=dict)  # beside a page: `_images.Images.states`
    cache: dict = field(default_factory=dict, repr=False, compare=False)  # what the figure stage learns

    def __getstate__(self):
        # The cache is keyed by the identity of byte strings, which a copy does not keep.
        return {**self.__dict__, "cache": {}}


def _installed(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def _versions() -> dict[str, str]:
    python = f"python {platform.python_version()}"
    found = {"json": python, "csv": python, "xml": f"defusedxml {_installed('defusedxml')}"}
    for name, distribution in (
        ("docx", "python-docx"),
        ("xlsx", "openpyxl"),
        ("pptx", "python-pptx"),
        ("html", "lxml"),
        ("md", "markdown-it-py"),
    ):
        version = _installed(distribution)
        if version:
            found[name] = f"{distribution} {version}"
    return found


READER_VERSIONS: dict[str, str] = _versions()

# What each reader writes, as a number raised when a release changes it (0.4: heading levels; pdf 2: a
# ruled box with no text side by side in columns, or with running text one cell a row, is not a table;
# pdf 3: 0.7.0's order of lines, headings, tables, headers and footers, footnote marks and form values;
# docx, html and md 3: a raised number is written in superscript digits, and Word's hyphen that never breaks,
# its tab to a fixed place and its symbols are read; pptx 3 and xlsx 2: a raised number, in the same way;
# docx, html, md and pptx 4, and xlsx 3: a lowered number beside a digit is written in subscript digits, and a
# fraction after a whole number with its halves raised and lowered; docx and pptx 4 also: text in a font with
# codes of its own is read as the sign that it shows, by the table of the font Symbol, or marked and flagged).
READING_VERSIONS: dict[str, str] = {
    "pdf": "3",
    "xlsx": "3",
    "csv": "1",
    "docx": "4",
    "html": "4",
    "md": "4",
    "pptx": "4",
    "json": "2",
    "xml": "2",
}

# Every extension a reader takes, as the message about formats lists them (`detect` looks at the content first).
EXTENSIONS = (
    "pdf",
    "docx",
    "xlsx",
    "pptx",
    "html",
    "htm",
    "xhtml",
    "md",
    "markdown",
    "json",
    "xml",
    "csv",
    "tsv",
)

# What Python raises when it opens a damaged archive: one that is cut short, one that says it needs a newer version of
# the format, and one with a name that is not in the encoding that it says.
ZIP_ERRORS = (zipfile.BadZipFile, NotImplementedError, ValueError)
_MAIN_PARTS = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml", "pptx": "ppt/presentation.xml"}
_BOMS = {b"\xef\xbb\xbf": "utf-8", b"\xff\xfe": "utf-16", b"\xfe\xff": "utf-16"}


def _head(data: bytes) -> str:
    """The start of a text file as text, for looking at; "" when it is not text."""
    sample = data[:4096]
    if b"\x00" in sample and not sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        return ""
    for bom, encoding in _BOMS.items():
        if sample.startswith(bom):
            return sample.decode(encoding, errors="ignore").lstrip("\ufeff").lstrip()
    return sample.decode("utf-8", errors="ignore").lstrip()


def _blank(data: bytes) -> bool:
    """Nothing but ASCII whitespace, after at most one byte-order mark."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return not data.decode("utf-16").strip(" \t\r\n\x0b\x0c")
        except UnicodeDecodeError:
            return False
    return not data.removeprefix(b"\xef\xbb\xbf").strip(b" \t\r\n\x0b\x0c")


def _members(data: bytes) -> set[str] | None:
    """The names in an archive, or None when it cannot be opened."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return set(archive.namelist())
    except ZIP_ERRORS:
        return None


def detect(name: str, data: bytes) -> str | None:
    """One of `FORMATS`, or None. Content decides first; the extension picks among text formats."""
    if data[:1024].lstrip().startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        names = _members(data)
        if names is None or "[Content_Types].xml" not in names:
            return None
        suffix = Path(name).suffix.lower().lstrip(".")
        found = [fmt for fmt, part in _MAIN_PARTS.items() if part in names]
        return suffix if suffix in found else (found[0] if len(found) == 1 else None)
    head = _head(data)
    if not head:
        # A file with nothing in it is an empty document, if its name says what it would be.
        blank = _blank(data)
        suffix = Path(name).suffix.lower()
        if blank and suffix in (".html", ".htm", ".xhtml"):
            return "html"
        return "md" if blank and suffix in (".md", ".markdown") else None
    suffix = Path(name).suffix.lower()
    if suffix == ".json":
        return "json" if head[0] in "{[" else None
    if suffix == ".xml":
        return "xml" if head[0] == "<" else None
    if suffix in (".html", ".htm", ".xhtml"):
        return "html" if head[0] == "<" else None
    if head[:15].lower().startswith(("<!doctype html", "<html")):
        return "html"
    if suffix in (".md", ".markdown"):
        return "md"
    if suffix in (".csv", ".tsv"):
        return "csv"
    return None


def read_as_pdf(name: str, data: bytes) -> bool:
    """Whether the file goes to the reader of PDFs, and not to one of `read_bytes`. A file whose content is of no
    format goes to the reader that its name asks for, which says what is wrong with it. Raises `ReaderRefused`
    when the name asks for none."""
    fmt = detect(name, data)
    if fmt is None:
        fmt = Path(name).suffix.lower().lstrip(".")
        if fmt not in EXTENSIONS:
            raise ReaderRefused(
                "format.unknown", f"{name} is not a format RAGnaroq reads: {', '.join(EXTENSIONS)}."
            )
    return fmt == "pdf"


def _module(fmt: str):
    try:
        return importlib.import_module(f"{__name__}.{fmt}_reader")
    except ModuleNotFoundError as error:
        if error.name == f"{__name__}.{fmt}_reader":
            raise ReaderUnavailable(f"There is no reader for {fmt} yet.") from error
        hint = "pip install 'ragnaroq[formats]'"
        raise ReaderUnavailable(f"The {fmt} reader needs {error.name}: {hint}") from error


def read_bytes(
    data: bytes,
    name: str,
    config: Config,
    *,
    engines=None,
    third_reader=None,
    base: Path | None = None,
) -> ReadResult:
    """Read one file, one that is not a PDF in this process and with no limit of time or memory (`convert` reads it
    in a worker, within the limits). Raises `ReaderRefused` for a file that must not or cannot be read, and
    `ReaderUnavailable` when the format's library is missing; for a PDF, what `convert` raises. Any other error is a
    fault of this package (`tests/test_fuzz_readers.py`), or a `MemoryError`."""
    fmt = detect(name, data)
    if fmt is None:
        suffix = Path(name).suffix.lower().lstrip(".")
        if suffix in _MAIN_PARTS and data.startswith(b"PK\x03\x04") and _members(data) is None:
            raise ReaderRefused(
                "file.zip-invalid",
                f"{name} is damaged or cut short: a .{suffix} file is a zip archive, and this one cannot be opened.",
            )
        raise ReaderRefused("format.unknown", f"{name} is not a format RAGnaroq reads.")
    if len(data) > config.max_bytes:
        raise ReaderRefused("file.too-large", f"{name} is larger than {config.max_bytes} bytes.")
    if fmt == "pdf":
        from ..pipeline import convert

        document = convert(data, config=config, engines=engines, filename=name, third_reader=third_reader)
        return ReadResult(document)
    reader = _module(fmt)
    extra = {"base": base} if fmt in ("html", "md") else {}
    result = reader.read(data, name, config, **extra)
    _build.finish(result.document, config)
    return result


def refused_document(name: str, data: bytes, error: ReaderRefused) -> Document:
    """What a refused file becomes: one body page, no lines, and a blocking flag saying why."""
    fmt = detect(name, data) or Path(name).suffix.lower().lstrip(".") or "unknown"
    document = _build.start(data, name, fmt, Config(), {})
    document.flags.append(Flag(rule=error.rule, severity="blocking", message=error.message))
    return document


__all__ = [
    "EXTENSIONS",
    "READER_VERSIONS",
    "READING_VERSIONS",
    "Page",
    "ReadResult",
    "ReaderRefused",
    "ReaderUnavailable",
    "detect",
    "read_as_pdf",
    "read_bytes",
    "refused_document",
]
