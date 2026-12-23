"""What a file says about itself: its title, its author, its dates. These are claims of whoever, or whatever
program, made the file. Nothing here judges them, and one that cannot be read is left out: it never costs the
file."""

import codecs
import re
import unicodedata
import zlib
from collections.abc import Iterator
from datetime import datetime
from xml.etree.ElementTree import TreeBuilder

# Not where it is needed: while it is imported, `xml.etree` is taken apart for a moment, and the threads that
# read files at once must not see that.
from defusedxml.ElementTree import DefusedXMLParser

from .model import Properties

VALUE_LIMIT = 1000  # characters of a value
XMP_LIMIT = 1_000_000  # bytes of XMP, unpacked
_NAMESPACE_LIMIT = 1000  # characters of a namespace's name, which the parser repeats for every element in it

# White space, control characters, and the escapes with which a string of a PDF says which language follows
# (ISO 32000-1, 7.9.2.2).
_GAPS = re.compile(r"(?:\x1b[^\x1b]{1,4}\x1b|[\s\x00-\x1f\x7f-\x9f\ufeff])+")
_LONE = re.compile("[\ud800-\udfff]")
# "D:20240131120000+05'30'" of a PDF and "2024-01-31T12:00:00+05:30" of XMP: all after the year may be missing.
_DATE = re.compile(
    r"(?:D:)? ?(\d{4})(?:-?(\d\d)(?:-?(\d\d)(?:[ T]?(\d\d)(?::?(\d\d)(?::?(\d\d)(\.\d+)?)?)?"
    r" ?(?:(Z)(?:00'?00)?|([+-])([01]\d|2[0-3])[':]?([0-5]\d)?)?'?)?)?)?",
    re.ASCII,
)
# PDFDocEncoding where it is not Latin-1 (ISO 32000-1, table D.2).
_PDF_DOC = dict(
    zip(
        (*range(0x18, 0x20), *range(0x80, 0x9F), 0xA0),
        "˘ˇˆ˙˝˛˚˜•†‡…—–ƒ⁄‹›−‰„“”‘’‚™ﬁﬂŁŒŠŸŽıłœšž€",
        strict=True,
    )
)

_INFORMATION = {
    "title": "/Title",
    "author": "/Author",
    "subject": "/Subject",
    "created": "/CreationDate",
    "modified": "/ModDate",
    "producer": "/Producer",
}
_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
_XMP = {
    "{http://purl.org/dc/elements/1.1/}title": "title",
    "{http://purl.org/dc/elements/1.1/}creator": "author",
    "{http://purl.org/dc/elements/1.1/}description": "subject",
    "{http://ns.adobe.com/xap/1.0/}CreateDate": "created",
    "{http://ns.adobe.com/xap/1.0/}ModifyDate": "modified",
    "{http://purl.org/dc/elements/1.1/}language": "language",
    "{http://ns.adobe.com/pdf/1.3/}Producer": "producer",
}


def of_pdf(reader) -> Properties | None:
    """What a PDF opened with pypdf says about itself, or None when it says nothing. The information
    dictionary and the catalogue's language come first; the XMP fills in what they do not give."""
    info, root = _entry(reader.trailer, "/Info"), _entry(reader.trailer, "/Root")
    said = [(name, _string(info, key)) for name, key in _INFORMATION.items()]
    said += [("language", _string(root, "/Lang")), *_of_xmp(root)]
    found: dict[str, str] = {}
    for name, value in said:
        if value and name in ("created", "modified"):
            value = _date(value)
        if value:
            found.setdefault(name, value)
    return Properties(**found) if found else None


def one_line(text: str) -> str | None:
    """`text` as one line that JSON can hold and UTF-8 can write: a run of white space and control characters
    is one space, a lone surrogate is U+FFFD, and what is over `VALUE_LIMIT` is cut. None when nothing is
    left."""
    text = _LONE.sub("\ufffd", text[: 10 * VALUE_LIMIT])
    text = unicodedata.normalize("NFC", _GAPS.sub(" ", text).strip())
    return (text if len(text) <= VALUE_LIMIT else text[: VALUE_LIMIT - 1] + "…") or None


def _date(text: str) -> str | None:
    """A date as ISO 8601, with only the parts that the file gives: a time without a zone stays without one.
    None for what is no date, or a day that never was."""
    match = _DATE.fullmatch(text)
    if match is None:
        return None
    year, month, day, hour, minute, second, fraction, utc, sign, hours, minutes = match.groups()
    whole = (year, month or 1, day or 1, hour or 0, minute or 0, second or 0)
    try:
        datetime(*map(int, whole))
    except ValueError:
        return None
    date = "-".join(filter(None, (year, month, day)))
    if hour is None:
        return date
    zone = utc or (f"{sign}{hours}:{minutes or '00'}" if sign else "")
    if zone == "-00:00":  # which ISO 8601 does not have
        zone = "+00:00"
    return date + "T" + ":".join(filter(None, (hour, minute, second))) + (fraction or "") + zone


# --- the information dictionary and the catalogue -------------------------------------------------------------


def _entry(holder, key: str):
    """An entry of a dictionary of the file, or None when there is none that can be read."""
    try:
        return holder[key]
    except MemoryError:  # not the file's fault: it is read again when there is room
        raise
    except Exception:
        return None


def _string(holder, key: str) -> str | None:
    """A string of a dictionary of the file as one line, or None when there is none that can be read."""
    try:
        return one_line(_decoded(holder[key].original_bytes))  # which only strings have
    except MemoryError:
        raise
    except Exception:
        return None


def _decoded(raw: bytes) -> str:
    """A string of a PDF: UTF-16 or UTF-8, with the mark that says so or, as many programs write them,
    without it, and else in the encoding that PDF has of its own."""
    even = raw[: len(raw) & ~1]  # some are cut inside a character
    if raw.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE)):
        return even.decode("utf-16", "replace")
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8", "replace")
    if raw[:1] == b"\0" or raw[1:2] == b"\0":
        return even.decode("utf-16-be" if raw[:1] == b"\0" else "utf-16-le", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1").translate(_PDF_DOC)


# --- XMP ------------------------------------------------------------------------------------------------------


def _of_xmp(root) -> list[tuple[str, str | None]]:
    """Each value of the catalogue's XMP packet with the name of its property, in the packet's order."""
    try:
        return list(_values(_parsed(_unpacked(root["/Metadata"]))))
    except MemoryError:
        raise
    except Exception:  # none, damaged, or over a limit
        return []


def _unpacked(stream) -> bytes:
    """The bytes of a metadata stream, never more than one over the limit: pypdf would unpack 75 MB of it.
    Only a stream that is not packed, or packed with Flate alone, can be stopped like this."""
    data, filters = stream._data, stream["/Filter"] if "/Filter" in stream else []
    if filters in ("/FlateDecode", ["/FlateDecode"]):
        data = zlib.decompressobj().decompress(data, XMP_LIMIT + 1)
    elif filters:
        raise ValueError(f"XMP packed with {filters}")
    if len(data) > XMP_LIMIT:
        raise ValueError("XMP over the limit")
    return data


class _Tree(TreeBuilder):
    """The elements of a packet, but not those of one that names a namespace at a length no namespace has."""

    def start_ns(self, prefix: str, uri: str) -> None:
        if len(uri) > _NAMESPACE_LIMIT:
            raise ValueError("a namespace over the limit")


def _parsed(data: bytes):
    """The root element of XMP. One with a document type of its own is refused: XMP has none, and in one a
    few bytes can stand for a great many."""
    parser = DefusedXMLParser(target=_Tree(), forbid_dtd=True)
    parser.feed(data)
    return parser.close()


def _values(root) -> Iterator[tuple[str, str | None]]:
    """What the descriptions of the document itself say, which stand directly in the RDF: those further down
    are of files that were put into it."""
    for rdf in root.iter(_RDF + "RDF"):
        for about in rdf.findall(_RDF + "Description"):
            for key, value in about.items():
                if key in _XMP:
                    yield _XMP[key], one_line(value)
            for child in about:
                if child.tag in _XMP:
                    yield _XMP[child.tag], _value(child, joined=_XMP[child.tag] in ("author", "language"))


def _value(element, joined: bool) -> str | None:
    """The text of a property: of its list, all items `joined` or the first, where the one for every language
    counts as the first."""
    items = element.findall(f"*/{_RDF}li") or [element]
    items.sort(key=lambda item: item.get("{http://www.w3.org/XML/1998/namespace}lang") != "x-default")
    lines = filter(None, (one_line(item.text or "") for item in items))
    return one_line("; ".join(lines)) if joined else next(lines, None)
