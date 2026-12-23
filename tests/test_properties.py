"""What a PDF says about itself (`ragnaroq/properties.py`): its title, its author, its dates. The files are
written by hand here, because the programs that make PDFs do not write the damage that real ones have."""

import codecs
import io
import json
import tracemalloc
import zlib

import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from ragnaroq import Document, convert, properties, write
from ragnaroq.model import Properties
from ragnaroq.properties import VALUE_LIMIT, XMP_LIMIT, of_pdf, one_line


def a_pdf(
    info: bytes | None = None,
    xmp: bytes | None = None,
    *,
    catalogue: bytes = b"",
    packed: bytes = b"",
    more: tuple[bytes, ...] = (),
) -> bytes:
    """A PDF of one empty page. `info` is its information dictionary, `catalogue` more of its catalogue and
    `more` its objects from number 6 on, all as PDF source. `xmp` is its metadata stream as the file stores
    it, and `packed` the entries that say how."""
    metadata = b"/Metadata 5 0 R " if xmp is not None else b""
    stream = b"<< /Type /Metadata /Subtype /XML /Length %d %s >>\nstream\n%s\nendstream"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R %s%s >>" % (metadata, catalogue),
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
        info if info is not None else b"null",
        stream % (len(xmp or b""), packed, xmp or b""),
        *more,
    ]
    out, places = bytearray(b"%PDF-1.7\n"), []
    for number, body in enumerate(objects, start=1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % place for place in places)
    said = b"/Info 4 0 R " if info is not None else b""
    out += b"trailer\n<< /Size %d /Root 1 0 R %s>>\n" % (len(objects) + 1, said)
    out += b"startxref\n%d\n%%%%EOF\n" % start
    return bytes(out)


def packet(inside: str = "", attributes: str = "", before: str = "") -> bytes:
    """An XMP packet whose one description holds `inside`. `before` stands in front of its first element."""
    return f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>{before}
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:pdf="http://ns.adobe.com/pdf/1.3/" {attributes}>
{inside}</rdf:Description></rdf:RDF></x:xmpmeta>
<?xpacket end="w"?>""".encode()


def says(pdf: bytes) -> dict[str, str]:
    """The values that the PDF gives, without the names it gives none for."""
    found = of_pdf(PdfReader(io.BytesIO(pdf)))
    return found.model_dump(exclude_none=True) if found is not None else {}


def titled(stored: bytes) -> str | None:
    """How a title of these bytes reads."""
    return says(a_pdf(b"<< /Title <%s> >>" % stored.hex().encode())).get("title")


def test_document_json_holds_what_the_pdf_says_about_itself():
    out = io.BytesIO()
    page = canvas.Canvas(out, invariant=1, lang="en-GB")
    page.setTitle("Rules for the use of the harbour")
    page.setAuthor("The Harbour Council")
    page.setSubject("Berths and fees")
    page.setProducer("Quay 3.1")
    page.drawString(72, 700, "Every vessel must be entered in the register.")
    page.save()

    document = convert(out.getvalue(), engines=[])

    assert document.source.properties == Properties(
        title="Rules for the use of the harbour",
        author="The Harbour Council",
        subject="Berths and fees",
        created="2000-01-01T00:00:00+00:00",
        modified="2000-01-01T00:00:00+00:00",
        language="en-GB",
        producer="Quay 3.1",
    )
    assert document.title != "Rules for the use of the harbour"  # a claim of the file, which nothing uses yet


def test_a_pdf_that_says_nothing_has_no_properties():
    assert convert(a_pdf(), engines=[]).source.properties is None
    assert convert(a_pdf(b"<< /Title () /Trapped /False >>"), engines=[]).source.properties is None


def test_the_xmp_is_read_where_there_is_no_information_dictionary():
    xmp = packet(
        '<dc:title><rdf:Alt><rdf:li xml:lang="x-default">Harbour rules</rdf:li></rdf:Alt></dc:title>'
        "<dc:creator><rdf:Seq><rdf:li>A. Mariner</rdf:li><rdf:li>B. Pilot</rdf:li></rdf:Seq></dc:creator>"
        '<dc:description><rdf:Alt><rdf:li xml:lang="x-default">Berths</rdf:li></rdf:Alt></dc:description>'
        "<dc:language><rdf:Bag><rdf:li>en</rdf:li><rdf:li>hi</rdf:li></rdf:Bag></dc:language>"
        "<xmp:CreateDate>2024-01-31T12:00:00+05:30</xmp:CreateDate>"
        "<xmp:ModifyDate>2024-02-01</xmp:ModifyDate>"
        "<pdf:Producer>Quay 3.1</pdf:Producer>"
    )
    assert says(a_pdf(xmp=xmp)) == {
        "title": "Harbour rules",
        "author": "A. Mariner; B. Pilot",
        "subject": "Berths",
        "created": "2024-01-31T12:00:00+05:30",
        "modified": "2024-02-01",
        "language": "en; hi",
        "producer": "Quay 3.1",
    }


def test_xmp_may_write_a_value_as_an_attribute_or_without_a_list():
    attributes = 'pdf:Producer="Quay&#10;3.1" xmp:CreateDate="2024-01-31"'
    plain = packet("<dc:title>Harbour rules</dc:title>", attributes)
    assert says(a_pdf(xmp=plain)) == {
        "title": "Harbour rules",
        "producer": "Quay 3.1",
        "created": "2024-01-31",
    }


def test_xmp_tells_of_the_document_and_of_what_was_put_into_it():
    """A program that places a picture may keep what the picture said of itself."""
    inside = (
        "<xmp:Ingredients><rdf:Bag><rdf:li><rdf:Description><dc:title>A gull</dc:title></rdf:Description>"
        "</rdf:li></rdf:Bag></xmp:Ingredients>"
    )
    assert says(a_pdf(xmp=packet(inside))) == {}
    # RDF need not stand in the element `xmpmeta`.
    alone = packet(inside + "<dc:title>Harbour rules</dc:title>").replace(b"</x:xmpmeta>", b"")
    alone = alone.replace(b'<x:xmpmeta xmlns:x="adobe:ns:meta/">', b"")
    assert says(a_pdf(xmp=alone)) == {"title": "Harbour rules"}


def test_the_default_language_of_a_title_comes_first():
    def title(*alternatives: tuple[str, str]) -> str | None:
        items = "".join(f'<rdf:li xml:lang="{lang}">{text}</rdf:li>' for lang, text in alternatives)
        return says(a_pdf(xmp=packet(f"<dc:title><rdf:Alt>{items}</rdf:Alt></dc:title>"))).get("title")

    assert title(("fr", "Règles du port"), ("x-default", "Harbour rules")) == "Harbour rules"
    assert title(("fr", "Règles du port"), ("en", "Harbour rules")) == "Règles du port"
    assert title(("x-default", " "), ("en", "Harbour rules")) == "Harbour rules"


def test_the_information_dictionary_wins_unless_it_says_nothing():
    xmp = packet(
        "<dc:title>From the XMP</dc:title><dc:creator>A. Mariner</dc:creator>"
        "<xmp:CreateDate>2024-01-31</xmp:CreateDate><dc:language>fr</dc:language>"
    )
    info = b"<< /Title (Microsoft Word - draft.doc) /Author ( ) /CreationDate (yesterday) >>"
    assert says(a_pdf(info, xmp, catalogue=b"/Lang (en-US)")) == {
        "title": "Microsoft Word - draft.doc",  # as the file gives it: whether it is a title is for its user
        "author": "A. Mariner",
        "created": "2024-01-31",
        "language": "en-US",
    }


@pytest.mark.parametrize(
    ("given", "read"),
    [
        ("D:20240131120000+05'30'", "2024-01-31T12:00:00+05:30"),
        ("D:20240131120000+05'30", "2024-01-31T12:00:00+05:30"),  # as PDF 2.0 writes it
        ("D:20240131120000-0800", "2024-01-31T12:00:00-08:00"),
        ("D:20240131120000-08:00", "2024-01-31T12:00:00-08:00"),
        ("D:20240131120000-08'", "2024-01-31T12:00:00-08:00"),
        ("D:20240131120000-00'00'", "2024-01-31T12:00:00+00:00"),
        ("D:20240131120000Z", "2024-01-31T12:00:00Z"),
        ("D:20240131120000Z00'00'", "2024-01-31T12:00:00Z"),
        ("D:20240131120000", "2024-01-31T12:00:00"),  # no zone, and none is made up
        ("D:202401311200", "2024-01-31T12:00"),
        ("D:20240131", "2024-01-31"),
        ("D:202401", "2024-01"),
        ("D:2024", "2024"),
        ("20240131120000", "2024-01-31T12:00:00"),
        ("2024-01-31T12:00:00.25+05:30", "2024-01-31T12:00:00.25+05:30"),
        ("2024-01-31 12:00", "2024-01-31T12:00"),
        ("D:20240230120000Z", None),
        ("D:20241301", None),
        ("D:20240131250000", None),
        ("D:20240131120060", None),
        ("D:20240131120000+25'00'", None),
        ("D:20240131120000+05'75'", None),
        ("D:00000000000000", None),
        ("D:2024013112000", None),
        ("D:191000131120000", None),  # how some programs of 2000 wrote that year
        ("D:20240131120000Z and more", None),
        ("31/01/2024", None),
        ("D:", None),
        ("D:२०२४", None),
    ],
)
def test_dates_are_iso_8601_or_left_out(given, read):
    stored = codecs.BOM_UTF16_BE + given.encode("utf-16-be")
    assert says(a_pdf(b"<< /CreationDate <%s> >>" % stored.hex().encode())).get("created") == read
    assert says(a_pdf(xmp=packet(f"<xmp:ModifyDate>{given}</xmp:ModifyDate>"))).get("modified") == read


@pytest.mark.parametrize(
    ("stored", "read"),
    [
        (b"R\xe8gles \x84 5\xa0", "Règles — 5€"),  # the encoding that PDF has of its own
        (codecs.BOM_UTF16_BE + "बंदरगाह के नियम".encode("utf-16-be"), "बंदरगाह के नियम"),
        (codecs.BOM_UTF16_LE + "Règles".encode("utf-16-le"), "Règles"),
        (codecs.BOM_UTF8 + "Règles".encode(), "Règles"),
        ("Règles".encode(), "Règles"),  # these three without the mark that says so
        ("Rules".encode("utf-16-be"), "Rules"),
        ("Rules".encode("utf-16-le"), "Rules"),
        ("Re\u0300gles".encode(), "Règles"),
        (b"Rules\r\n\tof the\x07 harbour\x00\x00", "Rules of the harbour"),
        (
            codecs.BOM_UTF16_BE + "Rules\u2028of\x9cthe\ufeff harbour".encode("utf-16-be"),
            "Rules of the harbour",
        ),
        (codecs.BOM_UTF16_BE + b"\x00A\xd8\x00\x00B", "A\ufffdB"),  # half of a pair
        (codecs.BOM_UTF16_BE + b"\x00A\x00", "A"),  # cut inside a character
        (codecs.BOM_UTF8 + "Le pré".encode()[:-1], "Le pr\ufffd"),
        # An escape says in which language the text after it is (ISO 32000-1, 7.9.2.2)
        (codecs.BOM_UTF16_BE + b"\0\x1ben\0\x1b" + "Rules".encode("utf-16-be"), "Rules"),
        (codecs.BOM_UTF8 + "Rules\x1bfrFR\x1bRègles".encode(), "Rules Règles"),
        (b"", None),
        (b" \t ", None),
        (b"\x00\x00\x00", None),
        (codecs.BOM_UTF16_BE, None),
    ],
)
def test_a_value_is_one_clean_line(stored, read):
    assert titled(stored) == read


def test_a_value_holds_nothing_that_json_cannot():
    assert one_line("a\ud800b\udfff") == "a\ufffdb\ufffd"


def test_a_long_value_is_cut():
    assert titled(b"x" * VALUE_LIMIT) == "x" * VALUE_LIMIT
    assert titled(b"x" * (VALUE_LIMIT + 1)) == "x" * (VALUE_LIMIT - 1) + "…"
    authors = "".join(f"<rdf:li>Author {n}</rdf:li>" for n in range(1000))
    found = says(a_pdf(xmp=packet(f"<dc:creator><rdf:Seq>{authors}</rdf:Seq></dc:creator>")))["author"]
    assert found.startswith("Author 0; Author 1; ") and found.endswith("…") and len(found) <= VALUE_LIMIT


def test_a_hostile_file_still_gives_a_document_that_can_be_read_back(tmp_path):
    title = codecs.BOM_UTF16_BE + b"\xd8\x00\x00\x00\x00\x1b\xff\xff\xdc\x00\x00\x0a" * 400
    pdf = a_pdf(b"<< /Title <%s> /Author (a\\000\\377\\033b) >>" % title.hex().encode())
    document = convert(pdf, engines=[])
    held = write(document, tmp_path)["document"].read_bytes().decode("utf8")
    assert Document.model_validate_json(held) == document
    said = json.loads(held)["source"]["properties"]
    assert said["title"].startswith("\ufffd") and len(said["title"].splitlines()) == 1


@pytest.mark.parametrize(
    "info", [b"(Harbour rules)", b"[(Title) (Harbour rules)]", b"7", b"null", b"4 0 R", b"99 0 R"]
)
def test_an_information_dictionary_that_is_none_is_left_out(info):
    xmp = packet("<dc:title>From the XMP</dc:title>")
    assert says(a_pdf(info, xmp)) == {"title": "From the XMP"}


def test_an_entry_that_cannot_be_read_costs_no_other():
    info = (
        b"<< /Title 7 /Author [(A. Mariner)] /Subject 99 0 R /CreationDate 6 0 R /ModDate 7 0 R"
        b" /Producer 8 0 R >>"
    )
    more = (b"6 0 R", b"<< /Broken (", b"(Quay 3.1)")
    assert says(a_pdf(info, more=more, catalogue=b"/Lang /en")) == {"producer": "Quay 3.1"}


@pytest.mark.parametrize("step", ["_decoded", "_parsed"])
def test_no_memory_is_not_taken_for_a_file_that_says_nothing(step, monkeypatch):
    """The file is then read again, once there is room."""

    def full(data):
        raise MemoryError

    monkeypatch.setattr(properties, step, full)
    with pytest.raises(MemoryError):
        says(a_pdf(b"<< /Title (Harbour rules) >>", packet()))


def test_xmp_is_read_as_it_stands_or_packed_the_usual_way():
    xmp = packet("<dc:title>Harbour rules</dc:title>")
    for packed in (b"/Filter /FlateDecode", b"/Filter [/FlateDecode]"):
        assert says(a_pdf(xmp=zlib.compress(xmp), packed=packed)) == {"title": "Harbour rules"}
    assert says(a_pdf(xmp=xmp, packed=b"/Filter []")) == {"title": "Harbour rules"}
    # Packed in another way, or damaged
    assert says(a_pdf(b"<< /Author (B) >>", xmp.hex().encode(), packed=b"/Filter /ASCIIHexDecode")) == {
        "author": "B"
    }
    assert says(a_pdf(b"<< /Author (B) >>", b"not packed", packed=b"/Filter /FlateDecode")) == {"author": "B"}


def test_xmp_over_the_limit_is_neither_read_nor_unpacked():
    def padded(size: int) -> bytes:
        xmp = packet("<dc:title>Harbour rules</dc:title>")
        return xmp + b" " * (size - len(xmp))

    assert says(a_pdf(xmp=padded(XMP_LIMIT))) == {"title": "Harbour rules"}
    assert says(a_pdf(xmp=padded(XMP_LIMIT + 1))) == {}
    assert says(a_pdf(xmp=zlib.compress(padded(XMP_LIMIT)), packed=b"/Filter /FlateDecode")) != {}

    reader = PdfReader(
        io.BytesIO(a_pdf(xmp=zlib.compress(padded(50 * XMP_LIMIT)), packed=b"/Filter /FlateDecode"))
    )
    tracemalloc.start()
    try:
        assert of_pdf(reader) is None
        assert tracemalloc.get_traced_memory()[1] < 5 * XMP_LIMIT
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize(
    "bomb",
    [
        '<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>',
        '<!DOCTYPE x SYSTEM "file:///etc/hostname">',
        "<!DOCTYPE x>",
    ],
)
def test_xmp_with_a_document_type_of_its_own_is_not_read(bomb):
    xmp = packet("<dc:title>Harbour rules</dc:title>", before=bomb)
    assert says(a_pdf(b"<< /Author (B) >>", xmp)) == {"author": "B"}


def test_xmp_with_a_namespace_too_long_to_repeat_is_not_read():
    """The parser writes the whole name of the namespace in front of each element's: 100,000 elements in one
    of 500,000 characters would take a minute."""
    inside = '<dc:title>Harbour rules</dc:title><a xmlns="{}"><b/></a>'
    assert says(a_pdf(xmp=packet(inside.format("urn:" + "n" * 100)))) == {"title": "Harbour rules"}
    assert says(a_pdf(xmp=packet(inside.format("urn:" + "n" * 5000)))) == {}


@pytest.mark.parametrize("length", [150, 900])
def test_many_names_in_a_long_namespace_take_little_memory(length):
    """The parser keeps every name it has seen, twice, with the namespace in front. So a PDF of a few KB could
    take hundreds of MB."""
    names = "".join(f"<n{n}/>" for n in range(10_000))
    data = a_pdf(xmp=packet(f'<a xmlns="{"u" * length}">{names}</a>'))
    reader = PdfReader(io.BytesIO(data))
    tracemalloc.start()
    try:
        of_pdf(reader)
        assert tracemalloc.get_traced_memory()[1] < 150 * len(data)
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize("xmp", [b"", b"\x00\x01", b"<x:xmpmeta", b"<rdf/>", b"<" * 1000, b"[7]"])
def test_xmp_that_is_no_xmp_is_left_out(xmp):
    assert says(a_pdf(b"<< /Author (B) >>", xmp)) == {"author": "B"}


def test_only_document_json_holds_the_properties(native_pdf, tmp_path):
    """They are candidates for a later release: nothing that a search reads depends on them yet."""
    document = convert(native_pdf, engines=[])
    assert document.source.properties is not None
    with_them = write(document, tmp_path / "with")
    document.source.properties = None
    without = write(document, tmp_path / "without")
    assert [name for name in without if with_them[name].read_bytes() != without[name].read_bytes()] == [
        "document"
    ]
