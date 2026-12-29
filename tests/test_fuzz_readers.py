"""Damaged files: whatever the bytes, a reader gives a document that can be saved, or refuses the file as `read_bytes`
says it does. Any other error reaches a person as a traceback, or as `file.failed` with the name of a Python error.

The damage is made from a number, the seed, so every machine reads the same files. A failure names the file, the seed
and the damage; `damaged("guide.docx", 17)` gives those bytes again. To look further than the suite does, say how many
seeds to try for each file:

    RAGNAROQ_FUZZ=2000 python -m pytest -n 4 tests/test_fuzz_readers.py

What it finds gets a small test of its own beside the other tests of the reader, and is mended there."""

import hashlib
import io
import os
import random
import re
import shutil
import warnings
import zipfile
from pathlib import Path

import pytest

from ragnaroq import Config, ConversionError, Document, read_bytes
from ragnaroq.readers import ReaderRefused, csv_reader

REFERENCES = Path(__file__).parent.parent / "references"
FILES = {
    path.name: path
    for path in (
        *(REFERENCES / "demo" / name for name in ("deductions.json", "notice.xml", "rates.csv")),
        *(REFERENCES / "demo" / name for name in ("notice.html", "readme.md")),
        *(REFERENCES / "demo" / name for name in ("guide.docx", "rates.xlsx", "deck.pptx")),
        *(REFERENCES / "signs" / f"signs.{suffix}" for suffix in ("html", "md", "docx", "xlsx", "pptx")),
        REFERENCES / "chunking" / "generated" / "notice.pdf",
    )
}
OFFICE = (".docx", ".xlsx", ".pptx")
SEEDS = int(os.environ.get("RAGNAROQ_FUZZ", "200"))
# A PDF is read in this process too, so that an error is not hidden behind the worker's.
HERE = Config(isolate_pages=False)

# What a program can leave where a value was: nothing, a number out of all bounds, half of something, another kind.
VALUES = (
    *("", " ", "0", "-1", "1.5", "NaN", "abc", "true", "9" * 23, "1e999", "1e99999999999999999999"),
    *("A0", "A1:", "XFE1048577", "A1:XFD1048576", "#REF!", "rId999", "General;;;;;;", "[$-F800]dddd"),
    *(".", "..", "/", "../../x", "http://[", "%zz", "data:image/png;base64,AAAA"),
    *("<", '"', "]]>", "&#0;", "&#xD800;", "\\ud83d", "_xD800_", "\u202e", "\ufffe", "²", "٣", "a" * 5000),
)
# Where the path of a picture can lead: to a folder, out of the folder, to nothing, to another picture, nowhere.
PATHS = (
    "images",
    "images/",
    "../x.png",
    "/etc",
    "x" * 300 + ".png",
    "logo.png/x.png",
    "logo.png",
    "a\0b.png",
    "",
)
PICTURE = re.compile(r'(?<=src=")[^"]*|(?<=\]\()[^)\s]*')
ENCODINGS = ("utf-8", "utf-16", "utf-16-le", "utf-32", "gbk", "shift_jis", "cp1252", "big5", "utf-7", "cp037")
DECLARED = (
    *ENCODINGS,
    "nope",
    "",
    "hex",
    "idna",
    "undefined",
    "unicode_escape",
    "ISO-10646-UCS-4",
    "x" * 300,
)
# Where a value stands: an attribute's, a text between tags, a tag's name, a number, a word, a JSON string, a line.
PLACES = tuple(
    re.compile(place)
    for place in (
        r'="([^"]*)"',
        r">([^<>]+)<",
        r"</?([\w:]+)",
        r"(\d+)",
        r"(\w+)",
        r'("[^"\n]*")',
        r"(?m)^(.+)$",
    )
)


def some_bytes(chance: random.Random, data: bytes) -> bytes:
    """1 to 16 bytes are others."""
    changed = bytearray(data)
    for _ in range(chance.randint(1, 16) if data else 0):
        changed[chance.randrange(len(changed))] = chance.randrange(256)
    return bytes(changed)


def a_stretch(chance: random.Random, data: bytes) -> bytes:
    """The end is missing, or the start, or a stretch in the middle, or a stretch is there twice."""
    start, end = sorted((chance.randint(0, len(data)), chance.randint(0, len(data))))
    return chance.choice((data[:start], data[start:], data[:start] + data[end:], data[:end] + data[start:]))


def a_value(chance: random.Random, data: bytes) -> bytes:
    """1 to 3 values are others, are missing, or stand there twice."""
    text = data.decode("utf-8", "replace")
    for _ in range(chance.randint(1, 3)):
        found = list(chance.choice(PLACES).finditer(text))
        if found:
            start, end = chance.choice(found).span(1)
            other = chance.choice((*VALUES, text[start:end] * 2, chance.choice(found).group(1)))
            text = text[:start] + other + text[end:]
    return text.encode("utf-8", "replace")


def a_path(chance: random.Random, data: bytes) -> bytes:
    """The picture of a page has another path; in a file that shows none, a value is another."""
    text = data.decode("utf-8", "replace")
    found = list(PICTURE.finditer(text))
    if not found:
        return a_value(chance, data)
    start, end = chance.choice(found).span()
    return (text[:start] + chance.choice(PATHS) + text[end:]).encode("utf-8", "replace")


def the_encoding(chance: random.Random, data: bytes) -> bytes:
    """The text is in another encoding, or says that it is, or both."""
    text, says = data.decode("utf-8", "replace"), chance.choice(DECLARED)
    if chance.randrange(10) < 7:
        text = re.sub(r'(charset=)"?[\w-]+', rf"\1{says}", re.sub(r"^\s*<\?xml.*?\?>", "", text))
        if text.lstrip().startswith("<"):
            text = f'<?xml version="1.0" encoding="{says}"?>{text}'
    return text.encode(chance.choice(("ascii", "utf-8", *ENCODINGS)), "replace")


def a_nest(chance: random.Random, data: bytes) -> bytes:
    """Something opens many times inside itself."""
    text, times = data.decode("utf-8", "replace"), chance.choice((40, 400, 3000))
    at = chance.randint(0, len(text))
    opened, closed = chance.choice(
        (("[", "]"), ('{"a":', "}"), ("<b>", "</b>"), ("> ", ""), ("- ", ""), ("**", "**"))
    )
    return (text[:at] + opened * times + "1" + closed * times + text[at:]).encode("utf-8")


def a_part(chance: random.Random, data: bytes) -> bytes:
    """A part of an Office file is damaged, is missing, is empty, is another part or has another name. The archive is
    whole, so nothing stops the reader before it comes to the part."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = [(name, archive.read(name)) for name in archive.namelist()]
    at = chance.randrange(len(parts))
    name, body = parts[at]
    way = chance.choice(
        (some_bytes, a_stretch, a_value, a_value, a_value, the_encoding, "other", "name", "none")
    )
    if way == "none":
        del parts[at]
    elif way == "other":
        parts[at] = (name, chance.choice((b"", chance.choice(parts)[1])))
    elif way == "name":
        parts[at] = (
            chance.choice((name.upper(), "/" + name, name.replace("/", "\\"), chance.choice(parts)[0])),
            body,
        )
    else:
        parts[at] = (name, way(chance, body))
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name, body in parts:
            archive.writestr(zipfile.ZipInfo(name), body)  # not packed, and with no time of now
    return packed.getvalue()


TEXT_WAYS = (some_bytes, a_stretch, a_value, a_value, a_path, the_encoding, a_nest)
OFFICE_WAYS = (some_bytes, a_stretch, a_part, a_part, a_part, a_part)
PDF_WAYS = (some_bytes, a_stretch, a_value)


def damaged(name: str, seed: int) -> tuple[bytes, str]:
    """The file as the seed damages it, and the name of the damage."""
    chance = random.Random(f"{name} {seed}")
    ways = OFFICE_WAYS if name.endswith(OFFICE) else PDF_WAYS if name.endswith(".pdf") else TEXT_WAYS
    way = chance.choice(ways)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # two parts of one name
        return way(chance, FILES[name].read_bytes()), way.__name__


@pytest.fixture(scope="module")
def beside(tmp_path_factory) -> str:
    """The folder that a page is in: the pictures that it shows, and a folder, whose name can stand for a picture."""
    folder = tmp_path_factory.mktemp("pages")
    (folder / "images").mkdir()
    for picture in ("logo.png", "diagram.png"):
        shutil.copy(REFERENCES / "demo" / picture, folder)
    return str(folder)


def fault(data: bytes, name: str, folder: str) -> str | None:
    """What is wrong with how the file is read, or None."""
    try:
        try:
            document = read_bytes(data, name, HERE, engines=[], base=(folder, ())).document
        except ReaderRefused as refused:
            f"{refused.rule} {refused.message}".encode()  # a run writes both
            known = refused.rule.split(".")[0] in ("file", "format", name.rpartition(".")[2])
            return None if known and refused.message else f"refused by the rule {refused.rule!r}"
        except ConversionError as refused:
            return None if name.endswith(".pdf") and refused.rule else f"a ConversionError: {refused}"
        saved = Document.model_validate_json(document.model_dump_json())
        return None if saved == document else "the document is not the same once it is saved"
    except Exception as error:
        return f"{type(error).__name__}: {str(error)[:200]}"


@pytest.mark.filterwarnings("ignore")  # the libraries warn of what they find
@pytest.mark.parametrize("name", FILES)
def test_a_damaged_file_gives_a_document_or_a_refusal(name, beside):
    faults = []
    for seed in range(SEEDS):
        data, way = damaged(name, seed)
        if said := fault(data, name, beside):
            faults.append(f"damaged({name!r}, {seed}) [{way}]: {said}")
    assert not faults, "\n".join(faults)


@pytest.mark.parametrize("name", FILES)
def test_the_files_are_read_when_they_are_whole(name, beside):
    """Else every damaged one could be refused for a reason that has nothing to do with its damage."""
    assert fault(FILES[name].read_bytes(), name, beside) is None
    assert read_bytes(FILES[name].read_bytes(), name, HERE, engines=[]).document.pages[0].lines


@pytest.mark.filterwarnings("ignore")
def test_most_damage_is_not_so_heavy_that_the_file_is_refused_at_once():
    """A reader is only tried by a file that it comes to read."""
    for name in FILES:
        rules = []
        for seed in range(60):
            try:
                read_bytes(damaged(name, seed)[0], name, HERE, engines=[])
            except (ReaderRefused, ConversionError) as refused:
                rules.append(refused.rule)
        stopped = sum(rule in ("format.unknown", "file.zip-invalid", "file.zip-limits") for rule in rules)
        assert len(rules) < 55 and stopped < 30, (name, rules)


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (KeyError("x"), "KeyError"),
        (ReaderRefused("oops", "Why."), "refused by the rule 'oops'"),
        (ReaderRefused("csv.invalid", ""), "refused by the rule 'csv.invalid'"),
        (ReaderRefused("csv.invalid", "\ud800"), "UnicodeEncodeError"),
    ],
)
def test_a_reader_that_breaks_the_rule_is_found(error, said, monkeypatch, beside):
    def broken(*args, **kwargs):
        raise error

    monkeypatch.setattr(csv_reader, "read", broken)
    assert fault(b"a,b\n1,2\n", "rates.csv", beside).startswith(said)


def test_a_document_that_cannot_be_saved_is_found(monkeypatch, beside):
    read = csv_reader.read

    def half_a_character(*args):
        result = read(*args)
        result.document.pages[0].lines[0].raw = "\ud83d"  # the text is made from it
        return result

    monkeypatch.setattr(csv_reader, "read", half_a_character)
    assert "PydanticSerializationError" in fault(b"a,b\n1,2\n", "rates.csv", beside)


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_a_seed_gives_the_same_file_everywhere():
    """On each version of Python, so that a failure in CI can be made again on another machine."""
    text = b'<?xml version="1.0"?><a b="1"><c>Berth 4 is closed.</c><img src="a.png"/></a>\n'
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as packed:
        for name in ("[Content_Types].xml", "word/document.xml"):
            packed.writestr(zipfile.ZipInfo(name), text)
    made = hashlib.sha256()
    for seed in range(300):
        chance = random.Random(f"any {seed}")
        made.update(chance.choice(TEXT_WAYS)(chance, text))
        made.update(chance.choice(OFFICE_WAYS)(chance, archive.getvalue()))
    assert made.hexdigest() == "cfea82aa74501d4e3a0509011fb62af1e08941b83ef6f21b3fddc81b24cb7c56"
