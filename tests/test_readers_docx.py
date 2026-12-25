"""The Word reader: exact anchors for paragraphs, table cells and footnotes."""

import io
import struct
import zipfile
import zlib
from pathlib import Path

import pytest

pytest.importorskip("docx")

from ragnaroq import evaluate, readers  # noqa: E402
from ragnaroq.anchors import DocxAnchor, cite  # noqa: E402
from ragnaroq.config import Config  # noqa: E402
from ragnaroq.readers import ReaderRefused, read_bytes  # noqa: E402
from ragnaroq.semantic import find  # noqa: E402

DEMO = Path(__file__).parent.parent / "references" / "demo"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = (
    f'xmlns:w="{W}" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
    'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
    'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office"'
)
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
STYLES = (
    f'<w:styles xmlns:w="{W}">'
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/></w:style>'
    '<w:style w:type="character" w:styleId="FootnoteReference"><w:name w:val="footnote reference"/>'
    '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr></w:style>'
    '<w:style w:type="character" w:styleId="Mark"><w:name w:val="Mark"/>'
    '<w:basedOn w:val="FootnoteReference"/><w:rPr><w:b/></w:rPr></w:style>'
    '<w:style w:type="character" w:styleId="Loop"><w:name w:val="Loop"/><w:basedOn w:val="Loop"/></w:style>'
    '<w:style w:type="character" w:styleId="Base"><w:name w:val="Base"/>'
    '<w:rPr><w:vertAlign w:val="subscript"/></w:rPr></w:style>'
    '<w:style w:type="character" w:styleId="BoldBase"><w:name w:val="Bold base"/>'
    '<w:basedOn w:val="Base"/><w:rPr><w:b/></w:rPr></w:style>'
    "</w:styles>"
)


def png() -> bytes:
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + chunk(b"IEND", b"")
    )


def docx_bytes(
    body: str,
    *,
    footnotes: str | None = None,
    endnotes: str | None = None,
    header: str | None = None,
    comments: bool = False,
    media: bool = False,
    link: bool = False,
    fonts: str | None = None,
    styles: str = STYLES,
    theme: str | None = None,
):
    rels = [f'<Relationship Id="rId1" Type="{REL}/styles" Target="styles.xml"/>']
    parts = {
        "[Content_Types].xml": (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument'
            '.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument'
            '.wordprocessingml.styles+xml"/>'
            '<Override PartName="/word/footnotes.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument'
            '.wordprocessingml.footnotes+xml"/>'
            '<Override PartName="/word/endnotes.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml"/>'
            '<Override PartName="/word/header1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
            '<Override PartName="/word/comments.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument'
            '.wordprocessingml.comments+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="word/document.xml"/>'
            "</Relationships>"
        ),
        "word/styles.xml": styles,
        "word/document.xml": f"<w:document {NS}><w:body>{body}</w:body></w:document>",
    }
    if footnotes is not None:
        rels.append(f'<Relationship Id="rId2" Type="{REL}/footnotes" Target="footnotes.xml"/>')
        parts["word/footnotes.xml"] = f"<w:footnotes {NS}>{footnotes}</w:footnotes>"
    if endnotes is not None:
        rels.append(f'<Relationship Id="rId4" Type="{REL}/endnotes" Target="endnotes.xml"/>')
        parts["word/endnotes.xml"] = f"<w:endnotes {NS}>{endnotes}</w:endnotes>"
    if header is not None:
        rels.append(f'<Relationship Id="rId5" Type="{REL}/header" Target="header1.xml"/>')
        parts["word/header1.xml"] = f"<w:hdr {NS}>{header}</w:hdr>"
    if comments:
        rels.append(f'<Relationship Id="rId3" Type="{REL}/comments" Target="comments.xml"/>')
        parts["word/comments.xml"] = (
            f'<w:comments {NS}><w:comment w:id="0" w:author="A"><w:p><w:r><w:t>Note</w:t></w:r></w:p>'
            "</w:comment></w:comments>"
        )
    if fonts is not None:
        rels.append(f'<Relationship Id="rId6" Type="{REL}/fontTable" Target="fontTable.xml"/>')
        parts["word/fontTable.xml"] = f"<w:fonts {NS}>{fonts}</w:fonts>"
    if theme is not None:
        rels.append(f'<Relationship Id="rId7" Type="{REL}/theme" Target="theme/theme1.xml"/>')
        parts["word/theme/theme1.xml"] = theme
    if media:
        rels.append(f'<Relationship Id="rId9" Type="{REL}/image" Target="media/image1.png"/>')
    if link:
        rels.append(
            f'<Relationship Id="rId8" Type="{REL}/image" Target="https://example.org/x.png" '
            'TargetMode="External"/>'
        )
    parts["word/_rels/document.xml.rels"] = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(rels)
        + "</Relationships>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
        if media:
            archive.writestr("word/media/image1.png", png())
    return buffer.getvalue()


def p(text="", style=None):
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    run = f"<w:r><w:t>{text}</w:t></w:r>" if text else ""
    return f"<w:p>{ppr}{run}</w:p>"


def picture(alt=None, title=None, rid="rId9"):
    attrs = (f' descr="{alt}"' if alt else "") + (f' title="{title}"' if title else "")
    return (
        '<w:p><w:r><w:drawing><wp:inline><wp:extent cx="952500" cy="476250"/>'
        f'<wp:docPr id="1" name="Picture 1"{attrs}/>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic><pic:blipFill><a:blip r:embed="{rid}"/></pic:blipFill></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )


def read_docx(data: bytes, name="t.docx", config=None):
    return read_bytes(data, name, config or Config())


def anchors(result):
    return [(line.anchor, line.text) for line in result.document.lines()]


def flags(result):
    return {flag.rule for flag in result.document.flags}


def test_the_demo_document_scores_by_anchor():
    report = evaluate.run_exact(DEMO, readers.read_bytes)
    scored = {f.name: f for f in report.files}
    assert scored["guide.docx"].error is None
    assert scored["guide.docx"].score.ok, scored["guide.docx"].score


def test_headings_come_from_heading_styles():
    result = read_docx(docx_bytes(p("Guide", "Title") + p("Rates", "Heading1") + p("Body text.")))
    roles = [(line.text, line.role) for line in result.document.lines()]
    assert roles == [("Guide", "heading"), ("Rates", "heading"), ("Body text.", "body")]
    assert result.document.title == "Guide"


def test_paragraph_numbers_count_every_body_paragraph():
    table = f"<w:tbl><w:tr><w:tc>{p('in a cell')}</w:tc></w:tr></w:tbl>"
    result = read_docx(docx_bytes(p("one") + p() + p("three") + table + p("after")))
    assert anchors(result) == [
        (DocxAnchor(paragraph=1), "one"),
        (DocxAnchor(paragraph=3), "three"),
        (DocxAnchor(table=1, cell=(1, 1)), "in a cell"),
        (DocxAnchor(paragraph=4), "after"),
    ]


def test_table_cells_are_numbered_by_row_and_column_and_tables_in_order():
    def row(*cells):
        return "<w:tr>" + "".join(f"<w:tc>{p(c)}</w:tc>" for c in cells) + "</w:tr>"

    body = f"<w:tbl>{row('a', 'b')}</w:tbl>{p('between')}<w:tbl>{row('c')}{row('d', 'e')}</w:tbl>"
    result = read_docx(docx_bytes(body))
    assert [(a.table, a.cell, t) for a, t in anchors(result) if a.table] == [
        (1, (1, 1), "a"),
        (1, (1, 2), "b"),
        (2, (1, 1), "c"),
        (2, (2, 1), "d"),
        (2, (2, 2), "e"),
    ]
    assert len(result.document.pages[0].tables) == 2


def test_tracked_changes_read_as_accepted_and_are_flagged():
    body = (
        '<w:p><w:r><w:t xml:space="preserve">Due on </w:t></w:r>'
        '<w:ins w:id="1" w:author="A"><w:r><w:t>31 July</w:t></w:r></w:ins>'
        '<w:del w:id="2" w:author="A"><w:r><w:delText>30 June</w:delText></w:r></w:del></w:p>'
    )
    result = read_docx(docx_bytes(body))
    assert anchors(result) == [(DocxAnchor(paragraph=1), "Due on 31 July")]
    assert "docx.tracked-changes" in flags(result)


def test_comments_are_left_out_and_flagged():
    body = (
        '<w:p><w:commentRangeStart w:id="0"/><w:r><w:t>Rate is 5%.</w:t></w:r>'
        '<w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r></w:p>'
    )
    result = read_docx(docx_bytes(body, comments=True))
    assert [text for _, text in anchors(result)] == ["Rate is 5%."]
    assert "docx.comments" in flags(result)
    assert "docx.tracked-changes" not in flags(result)


def test_a_footnote_is_its_own_line():
    notes = (
        '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
        '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p>'
        "</w:footnote>"
        '<w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t>Second.</w:t></w:r></w:p>'
        "</w:footnote>"
        '<w:footnote w:id="5"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t>First.</w:t></w:r></w:p></w:footnote>'
    )
    body = (
        '<w:p><w:r><w:t>A</w:t></w:r><w:r><w:footnoteReference w:id="5"/></w:r></w:p>'
        '<w:p><w:r><w:t>B</w:t></w:r><w:r><w:footnoteReference w:id="2"/></w:r></w:p>'
    )
    result = read_docx(docx_bytes(body, footnotes=notes))
    assert anchors(result)[2:] == [
        (DocxAnchor(note="footnote 1"), "First."),
        (DocxAnchor(note="footnote 2"), "Second."),
    ]


def test_a_picture_becomes_a_figure_with_its_alt_text_and_caption():
    body = p("Intro") + picture(alt="A bar chart") + p("Figure 1: Collections", "Caption")
    result = read_docx(docx_bytes(body, media=True))
    (figure,) = result.document.pages[0].figures
    assert figure.anchor == DocxAnchor(paragraph=2)
    assert figure.description == "Figure 1: Collections"
    assert figure.description_source == "caption"
    assert result.images[figure.id] == png()
    assert (figure.width, figure.height) == (100, 50)


def test_alt_text_title_and_none_describe_a_picture_without_a_caption():
    cases = [
        (picture(alt="Alt words", title="Title words"), "Alt words", "alt"),
        (picture(title="Title words"), "Title words", "alt"),
        (picture(), "", "none"),
    ]
    for body, description, source in cases:
        result = read_docx(docx_bytes(p("x") + body + p("Plain follow-up."), media=True))
        (figure,) = result.document.pages[0].figures
        assert (figure.description, figure.description_source) == (description, source)


def test_a_chart_object_is_flagged_not_read():
    chart = (
        '<w:p><w:r><w:drawing><wp:inline><wp:docPr id="2" name="Chart 1"/>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
        '<c:chart r:id="rId7"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
    )
    result = read_docx(docx_bytes(p("Before") + chart))
    page = result.document.pages[0]
    assert [f.rule for f in page.flags] == ["chart.not-read"]
    assert page.figures == []


def test_a_broken_file_is_refused_as_invalid():
    good = docx_bytes(p("x"))
    for data in (good[: len(good) // 2], docx_bytes(p("x")).replace(b"<w:body>", b"<w:bod")):
        with pytest.raises(ReaderRefused) as refused:
            from ragnaroq.readers import docx_reader

            docx_reader.read(data, "t.docx", Config())
        assert refused.value.rule == "docx.invalid"


def test_the_zip_limits_apply_before_the_library_opens_the_file():
    from dataclasses import replace

    with pytest.raises(ReaderRefused) as refused:
        read_docx(docx_bytes(p("x")), config=replace(Config(), max_zip_entries=2))
    assert refused.value.rule == "file.zip-limits"


# --- R16: structures that must not lose or repeat text -------------------------------------------

MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def sdt(inner):
    return f"<w:sdt><w:sdtPr/><w:sdtContent>{inner}</w:sdtContent></w:sdt>"


def tc(inner):
    return f"<w:tc>{inner}</w:tc>"


def tr(*cells):
    return "<w:tr>" + "".join(cells) + "</w:tr>"


def tbl(*rows):
    return "<w:tbl>" + "".join(rows) + "</w:tbl>"


def lines(result):
    return [(cite(a), t) for a, t in anchors(result)]


def test_content_controls_and_custom_xml_are_unwrapped_at_every_level():
    body = (
        p("one")
        + f"<w:customXml>{p('two')}{sdt(p('three'))}</w:customXml>"
        + tbl(sdt(tr(tc(p("a")), sdt(tc(p("b"))))))
        + p("four")
    )
    notes = f'<w:footnote w:id="1">{sdt(p("In a note."))}</w:footnote>'
    body += '<w:p><w:r><w:footnoteReference w:id="1"/></w:r></w:p>'
    result = read_docx(docx_bytes(body, footnotes=notes))
    assert lines(result) == [
        ("¶1", "one"),
        ("¶2", "two"),
        ("¶3", "three"),
        ("table 1, row 1, column 1", "a"),
        ("table 1, row 1, column 2", "b"),
        ("¶4", "four"),
        ("footnote 1", "In a note."),
    ]


def test_a_nested_table_is_read_into_the_outer_cell():
    inner = tbl(tr(tc(p("x")), tc(p("y"))), tr(tc(p("z"))))
    body = tbl(tr(tc(p("outer") + inner + p("tail")), tc(p("b")))) + tbl(tr(tc(p("second"))))
    result = read_docx(docx_bytes(body))
    assert lines(result) == [
        ("table 1, row 1, column 1", "outer\ntail"),
        ("table 1, row 1, column 1", "x"),
        ("table 1, row 1, column 1", "y"),
        ("table 1, row 1, column 1", "z"),
        ("table 1, row 1, column 2", "b"),
        ("table 2, row 1, column 1", "second"),
    ]


def test_tables_in_a_footnote_are_lines_of_that_note():
    notes = f'<w:footnote w:id="1">{p("Intro.")}{tbl(tr(tc(p("c1")), tc(p("c2"))))}</w:footnote>'
    body = '<w:p><w:r><w:t>A</w:t></w:r><w:r><w:footnoteReference w:id="1"/></w:r></w:p>'
    result = read_docx(docx_bytes(body, footnotes=notes))
    assert lines(result)[1:] == [("footnote 1", "Intro."), ("footnote 1", "c1"), ("footnote 1", "c2")]


def test_endnotes_are_read_like_footnotes_with_their_own_numbering():
    foot = (
        '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
        f'<w:footnote w:id="1">{p("Foot.")}</w:footnote>'
    )
    end = (
        '<w:endnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:endnote>'
        '<w:endnote w:type="continuationSeparator" w:id="0"><w:p/></w:endnote>'
        f'<w:endnote w:id="3">{p("Second end.")}</w:endnote>'
        f'<w:endnote w:id="2">{p("First end.")}</w:endnote>'
    )
    body = (
        '<w:p><w:r><w:t>A</w:t></w:r><w:r><w:endnoteReference w:id="2"/></w:r>'
        '<w:r><w:footnoteReference w:id="1"/></w:r></w:p>'
        '<w:p><w:r><w:endnoteReference w:id="3"/></w:r></w:p>'
    )
    result = read_docx(docx_bytes(body, footnotes=foot, endnotes=end))
    assert lines(result)[1:] == [
        ("footnote 1", "Foot."),
        ("endnote 1", "First end."),
        ("endnote 2", "Second end."),
    ]


def test_headers_and_footers_are_left_out_and_flagged():
    result = read_docx(docx_bytes(p("Body."), header=p("Page header")))
    assert [t for _, t in anchors(result)] == ["Body."]
    assert "docx.headers-footers" in flags(result)
    assert "docx.headers-footers" not in flags(read_docx(docx_bytes(p("Body."), header=p())))
    assert "docx.headers-footers" not in flags(read_docx(docx_bytes(p("Body."))))


def test_tracked_moves_read_the_destination_once_and_are_flagged():
    body = (
        '<w:p><w:r><w:t xml:space="preserve">Start </w:t></w:r>'
        '<w:moveFrom w:id="1" w:author="A"><w:r><w:t>moved</w:t></w:r></w:moveFrom>'
        '<w:moveTo w:id="2" w:author="A"><w:r><w:t>kept</w:t></w:r></w:moveTo></w:p>'
    )
    result = read_docx(docx_bytes(body))
    assert lines(result) == [("¶1", "Start kept")]
    assert "docx.tracked-changes" in flags(result)


def test_a_tracked_change_only_in_a_note_is_flagged():
    notes = (
        '<w:footnote w:id="1"><w:p><w:ins w:id="5" w:author="A"><w:r><w:t>New.</w:t></w:r></w:ins></w:p>'
        "</w:footnote>"
    )
    body = '<w:p><w:r><w:footnoteReference w:id="1"/></w:r></w:p>'
    result = read_docx(docx_bytes(body, footnotes=notes))
    assert lines(result) == [("footnote 1", "New.")]
    assert "docx.tracked-changes" in flags(result)


def textbox(*paragraphs):
    return f"<w:txbxContent>{''.join(paragraphs)}</w:txbxContent>"


def test_a_text_box_is_separate_lines_after_its_host_paragraph():
    host = (
        "<w:p><w:r><w:t>host</w:t></w:r><w:r><w:drawing><wp:anchor><a:graphic><a:graphicData>"
        f"<wps:wsp><wps:txbx>{textbox(p('boxed one'), p('boxed two'))}</wps:txbx></wps:wsp>"
        "</a:graphicData></a:graphic></wp:anchor></w:drawing></w:r></w:p>"
    )
    result = read_docx(docx_bytes(host + p("next")))
    assert lines(result) == [("¶1", "host"), ("¶1", "boxed one"), ("¶1", "boxed two"), ("¶2", "next")]


def test_alternate_content_reads_the_choice_and_skips_the_fallback():
    box = textbox(p("boxed"))
    host = (
        f'<w:p xmlns:mc="{MC}"><w:r><w:t>host</w:t></w:r><w:r><mc:AlternateContent>'
        f"<mc:Choice><w:drawing>{box}</w:drawing></mc:Choice>"
        f"<mc:Fallback><w:pict>{box}</w:pict><w:t>fallback text</w:t></mc:Fallback>"
        "</mc:AlternateContent></w:r></w:p>"
    )
    result = read_docx(docx_bytes(host))
    assert lines(result) == [("¶1", "host"), ("¶1", "boxed")]


def math(*symbols):
    return "<m:oMath>" + "".join(f"<m:r><m:t>{s}</m:t></m:r>" for s in symbols) + "</m:oMath>"


def test_an_equation_is_read_in_place_and_its_line_is_flagged():
    message = (
        "An equation is read as its plain symbols; fractions, powers and layout are lost; "
        "compare with the page."
    )
    lead = '<w:r><w:t xml:space="preserve">Tax = </w:t></w:r>'
    body = f"<w:p>{lead}{math('x', '+', 'y')}</w:p><w:p>{math('E', '=', 'mc')}</w:p>" + p("Plain.")
    result = read_docx(docx_bytes(body))
    first, second, plain = result.document.lines()
    assert (first.text, second.text) == ("Tax = x + y", "E = mc")
    assert [(f.rule, f.message) for f in first.flags] == [("docx.equation", message)]
    assert [f.rule for f in second.flags] == ["docx.equation"]
    assert first.status == "flagged" and plain.flags == []


def test_an_equation_under_a_fallback_is_not_read_twice():
    body = (
        f'<w:p><w:r><w:t>Real </w:t></w:r><mc:AlternateContent><mc:Choice Requires="x">{math("a")}'
        f"</mc:Choice><mc:Fallback>{math('copy')}</mc:Fallback></mc:AlternateContent></w:p>"
    )
    result = read_docx(docx_bytes(body))
    assert [line.text for line in result.document.lines()] == ["Real a"]


# --- final review C3: a nested table's text reaches the outer cell --------------------------------


def test_an_outer_cell_holds_the_text_of_every_line_anchored_to_it():
    from ragnaroq.export.chunks import to_chunks
    from ragnaroq.export.markdown import to_markdown

    inner = tbl(tr(tc(p("Individual 1,50,000")), tc(p("HUF 1,50,000"))))
    cell = tc(p("Limits by person:") + inner + p("Subject to section 80CCE."))
    result = read_docx(docx_bytes(tbl(tr(tc(p("80C")), cell))))
    (table,) = result.document.pages[0].tables
    texts = {(c.row, c.column): c.text for c in table.cells}
    assert texts == {
        (0, 0): "80C",
        (0, 1): "Limits by person:\nSubject to section 80CCE.\nIndividual 1,50,000\nHUF 1,50,000",
    }
    chunk_text = " ".join(c["text"] for c in to_chunks(result.document, Config()))
    assert "Individual 1,50,000" in chunk_text and "HUF 1,50,000" in chunk_text
    assert "HUF 1,50,000" in to_markdown(result.document)


def test_a_cell_holding_only_a_nested_table_gets_a_cell():
    inner = tbl(tr(tc(p("Individual 1,50,000")), tc(p("HUF 1,50,000"))))
    result = read_docx(docx_bytes(tbl(tr(tc(p("Section")), tc(p("Limit"))), tr(tc(p("80C")), tc(inner)))))
    (table,) = result.document.pages[0].tables
    texts = {(c.row, c.column): c.text for c in table.cells}
    assert texts[(1, 1)] == "Individual 1,50,000\nHUF 1,50,000"
    (cell,) = [c for c in table.cells if (c.row, c.column) == (1, 1)]
    assert cell.anchor == DocxAnchor(table=1, cell=(2, 2))
    assert all(line.anchor == cell.anchor for line in result.document.lines() if "1,50,000" in line.text)


# --- final review C4: every Word picture is a figure, or flagged ------------------------------------


def vml(rid="rId9", alt="VML chart of refunds"):
    return (
        f'<w:p><w:r><w:pict><v:shape id="s1" style="width:90pt;height:60pt" alt="{alt}">'
        f'<v:imagedata r:id="{rid}" o:title="refunds"/></v:shape></w:pict></w:r></w:p>'
    )


def ole(rid="rId9"):
    return (
        '<w:p><w:r><w:object><v:shape id="s2" style="width:90pt;height:60pt">'
        f'<v:imagedata r:id="{rid}" o:title=""/></v:shape>'
        f'<o:OLEObject Type="Embed" ProgID="Excel.Sheet.12" ShapeID="s2" r:id="{rid}"/>'
        "</w:object></w:r></w:p>"
    )


def linked_picture(attribute='r:link="rId8"', alt="A linked chart"):
    return picture(alt=alt).replace('r:embed="rId9"', attribute)


def figure_flags(figure):
    return {flag.rule for flag in figure.flags}


def test_a_vml_picture_is_a_figure():
    result = read_docx(docx_bytes(p("Before") + vml() + p("After"), media=True))
    (figure,) = result.document.pages[0].figures
    assert figure.anchor == DocxAnchor(paragraph=2)
    assert (figure.description, figure.description_source) == ("VML chart of refunds", "alt")
    assert result.images[figure.id] == png()
    assert (figure.width, figure.height) == (120, 80)


def test_an_embedded_object_keeps_its_preview_as_a_figure_and_is_flagged():
    result = read_docx(docx_bytes(p("Before") + ole(), media=True))
    page = result.document.pages[0]
    (figure,) = page.figures
    assert result.images[figure.id] == png() and figure.anchor == DocxAnchor(paragraph=2)
    assert [f.rule for f in page.flags] == ["docx.object-not-read"]


def test_a_linked_or_missing_picture_is_a_figure_without_bytes_flagged_not_fetched():
    for body in (linked_picture(), linked_picture('r:embed="rId77"'), vml("rId77")):
        result = read_docx(docx_bytes(p("x") + body, media=True, link=True))
        (figure,) = result.document.pages[0].figures
        assert figure.id not in result.images and figure.path == ""
        assert figure_flags(figure) == {"image.linked-not-fetched"}
        assert figure.status == "flagged"  # its alt text does not make up for the missing image


def test_four_pictures_in_four_figures_out():
    body = p("Before") + picture(alt="DrawingML") + vml() + ole() + linked_picture() + p("After")
    result = read_docx(docx_bytes(body, media=True, link=True))
    page = result.document.pages[0]
    assert [f.anchor.paragraph for f in page.figures] == [2, 3, 4, 5]
    assert [figure_flags(f) for f in page.figures][3] == {"image.linked-not-fetched"}
    assert [f.rule for f in page.flags] == ["docx.object-not-read"]


def test_a_vml_copy_in_a_fallback_is_not_a_second_figure():
    choice = picture(alt="Choice").removeprefix("<w:p><w:r>").removesuffix("</w:r></w:p>")
    fallback = vml().removeprefix("<w:p><w:r>").removesuffix("</w:r></w:p>")
    body = (
        "<w:p><w:r><mc:AlternateContent>"
        f'<mc:Choice Requires="wps">{choice}</mc:Choice><mc:Fallback>{fallback}</mc:Fallback>'
        "</mc:AlternateContent></w:r></w:p>"
    )
    result = read_docx(docx_bytes(body, media=True))
    (figure,) = result.document.pages[0].figures
    assert figure.description == "Choice"


def test_a_picture_in_a_footnote_is_read_from_the_notes_part():
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId9" Type="{REL}/image" Target="media/image1.png"/></Relationships>'
    )
    note = f'<w:footnote w:id="1">{p("See the picture.")}{picture(alt="Note")}</w:footnote>'
    data = docx_bytes(p("Body"), footnotes=note)  # rId9 names the picture in the notes part only
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(buffer, "w") as target:
        for item in source.infolist():
            target.writestr(item, source.read(item.filename))
        target.writestr("word/_rels/footnotes.xml.rels", rels)
        target.writestr("word/media/image1.png", png())
    result = read_docx(buffer.getvalue())
    (figure,) = result.document.pages[0].figures
    assert figure.anchor == DocxAnchor(note="footnote 1") and result.images[figure.id] == png()


# --- final review: SmartArt and grouped pictures lost content without a flag ---------------------

WPG = "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"


def _pic(number, alt=None, rid="rId9"):
    attrs = f' descr="{alt}"' if alt else ""
    return (
        f'<pic:pic><pic:nvPicPr><pic:cNvPr id="{number}" name="Picture {number}"{attrs}/><pic:cNvPicPr/>'
        f'</pic:nvPicPr><pic:blipFill><a:blip r:embed="{rid}"/></pic:blipFill><pic:spPr><a:xfrm>'
        '<a:off x="0" y="0"/><a:ext cx="952500" cy="476250"/></a:xfrm></pic:spPr></pic:pic>'
    )


def _drawing(uri, inner, alt=None):
    attrs = f' descr="{alt}"' if alt else ""
    return (
        '<w:p><w:r><w:drawing><wp:inline><wp:extent cx="2857500" cy="476250"/>'
        f'<wp:docPr id="3" name="Group 3"{attrs}/><a:graphic><a:graphicData uri="{uri}">'
        f"{inner}</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )


def _group(*children, alt=None):
    inner = f'<wpg:wgp xmlns:wpg="{WPG}"><wpg:cNvGrpSpPr/><wpg:grpSpPr/>{"".join(children)}</wpg:wgp>'
    return _drawing(WPG, inner, alt)


def test_each_picture_in_a_group_is_a_figure_with_its_own_alt_text():
    body = p("Our partners") + _group(_pic(4, "Bank A logo"), _pic(5, "Bank B logo"), _pic(6, "Bank C logo"))
    result = read_docx(docx_bytes(body, media=True))
    found = result.document.pages[0].figures
    assert [(f.description, f.description_source) for f in found] == [
        ("Bank A logo", "alt"),
        ("Bank B logo", "alt"),
        ("Bank C logo", "alt"),
    ]
    assert [f.anchor for f in found] == [DocxAnchor(paragraph=2)] * 3
    assert all(result.images[f.id] == png() for f in found)
    assert result.document.pages[0].flags == []


def test_a_picture_in_a_group_without_alt_text_takes_the_groups():
    body = p("Partners") + _group(_pic(4), _pic(5, "Image 5"), _pic(6, "Bank C logo"), alt="Partner banks")
    found = read_docx(docx_bytes(body, media=True)).document.pages[0].figures
    assert [f.description for f in found] == ["Partner banks", "Partner banks", "Bank C logo"]


def test_a_group_holding_a_chart_keeps_its_pictures_and_flags_the_chart():
    chart = (
        '<wpg:graphicFrame><wpg:cNvPr id="7" name="Chart 7"/><wpg:cNvFrPr/><wpg:xfrm/><a:graphic>'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:chart r:id="rId7"/>'
        "</a:graphicData></a:graphic></wpg:graphicFrame>"
    )
    result = read_docx(docx_bytes(p("Figures") + _group(_pic(4, "Bank A logo"), chart), media=True))
    page = result.document.pages[0]
    assert [f.description for f in page.figures] == ["Bank A logo"]
    assert [f.rule for f in page.flags] == ["chart.not-read"]


def test_smartart_is_flagged_not_read():
    smartart = _drawing(
        DGM, f'<dgm:relIds xmlns:dgm="{DGM}" r:dm="rId20" r:lo="rId21" r:qs="rId22" r:cs="rId23"/>'
    )
    result = read_docx(docx_bytes(p("The process") + smartart))
    page = result.document.pages[0]
    assert [(f.rule, f.message) for f in page.flags] == [
        ("docx.smartart", "A SmartArt graphic at ¶2 is not read; its text is not in the text.")
    ]
    assert page.figures == []


def test_a_picture_in_a_text_box_inside_a_shape_is_one_figure():
    shape = (
        f'<wps:wsp><wps:cNvPr id="8" name="Text Box 8"/><wps:spPr/><wps:txbx>{textbox(picture(alt="Seal"))}'
        "</wps:txbx></wps:wsp>"
    )
    body = p("Stamped") + _drawing("http://schemas.microsoft.com/office/word/2010/wordprocessingShape", shape)
    found = read_docx(docx_bytes(body, media=True)).document.pages[0].figures
    assert [f.description for f in found] == ["Seal"]


# --- what a run holds besides its text ---------------------------------------------------------------


def run(text, properties=""):
    return f'<w:r>{properties}<w:t xml:space="preserve">{text}</w:t></w:r>'


RAISED = '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'
LOWERED = '<w:rPr><w:vertAlign w:val="subscript"/></w:rPr>'


def test_a_hyphen_that_never_breaks_is_read_as_one():
    body = (
        "<w:p><w:r><w:t>FY 2024</w:t><w:noBreakHyphen/><w:t>25 rate</w:t></w:r></w:p>"
        # an optional hyphen shows only where a line breaks at it
        "<w:p><w:r><w:t>co</w:t><w:softHyphen/><w:t>operate</w:t></w:r></w:p>"
    )
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == ["FY 2024-25 rate", "cooperate"]
    # the plain hyphen, so that what finds a period in a text finds this one
    assert [found.value for found in find.periods("FY 2024-25 rate")] == ["2024-04-01/2025-03-31"]
    assert {line.status for line in result.document.lines()} == {"accepted"}


def test_a_tab_to_a_fixed_place_parts_the_words_as_a_tab_does():
    tab = '<w:ptab w:relativeTo="margin" w:alignment="right" w:leader="none"/>'
    body = f"<w:p><w:r><w:t>Total 2024</w:t>{tab}<w:t>5,000</w:t></w:r></w:p>"
    assert [text for _, text in anchors(read_docx(docx_bytes(body)))] == ["Total 2024 5,000"]


def test_a_raised_number_is_not_run_into_the_number_before_it():
    paragraph = (
        run("Pays 5,000") + run("1", RAISED) + run(" rupees on 100 m") + run("2", RAISED)
        + run(" in the 21") + run("st", RAISED) + run(" year, or 10") + run("6", RAISED) + run(" paise.")
    )  # fmt: skip
    cell = tc("<w:p>" + run("80") + run("3", RAISED) + "</w:p>")
    note = (
        '<w:footnote w:id="1"><w:p>'
        + run("See 2024")
        + run("1,", RAISED)
        + run("2", RAISED)
        + "</w:p></w:footnote>"
    )
    result = read_docx(docx_bytes(f"<w:p>{paragraph}</w:p>" + tbl(tr(cell)), footnotes=note))
    assert lines(result) == [
        ("\u00b61", "Pays 5,000\u00b9 rupees on 100 m\u00b2 in the 21st year, or 10\u2076 paise."),
        ("table 1, row 1, column 1", "80\u00b3"),
        ("footnote 1", "See 2024\u00b9,\u00b2"),
    ]
    assert result.document.pages[0].tables[0].cells[0].text == "80\u00b3"
    assert {line.status for line in result.document.lines()} == {"accepted"}
    assert all(line.raw == line.text and not line.flags for line in result.document.lines())


def test_a_character_style_can_say_that_a_number_is_raised():
    def styled(text, style, more=""):
        return run(text, f'<w:rPr><w:rStyle w:val="{style}"/>{more}</w:rPr>')

    body = (
        "<w:p>" + run("Income") + styled("3", "FootnoteReference") + run(" and tax") + styled("4", "Mark") + "</w:p>"
        # the run's own setting goes before its style, and a style that is based on itself says nothing
        "<w:p>" + run("Form 16") + styled("1", "Mark", '<w:vertAlign w:val="baseline"/>') + "</w:p>"
        "<w:p>" + run("Form 26") + styled("2", "Loop") + run("3", '<w:rPr><w:vertAlign w:val="subscript"/></w:rPr>')
        + "</w:p>"
    )  # fmt: skip
    assert [text for _, text in anchors(read_docx(docx_bytes(body)))] == [
        "Income\u00b3 and tax\u2074",
        "Form 161",
        "Form 262\u2083",
    ]


def test_a_lowered_number_and_a_fraction_are_not_run_into_the_number_beside_them():
    paragraph = (
        run("Add 2") + run("1", RAISED) + run("\u2044") + run("2", LOWERED) + run(" cups to 5") + run("10", LOWERED)
        + run(" of H") + run("2", LOWERED) + run("O, log") + run("2", LOWERED) + run("8 times, or ")
        + run("1", RAISED) + run("\u2044") + run("2", LOWERED) + run(".")
    )  # fmt: skip
    cell = tc("<w:p>" + run("1010") + run("2", LOWERED) + "</w:p>")
    result = read_docx(docx_bytes(f"<w:p>{paragraph}</w:p>" + tbl(tr(cell))))
    assert lines(result) == [
        ("\u00b61", "Add 2\u00b9\u2044\u2082 cups to 5\u2081\u2080 of H2O, log\u20828 times, or 1\u20442."),
        ("table 1, row 1, column 1", "1010\u2082"),
    ]
    assert {line.status for line in result.document.lines()} == {"accepted"}
    assert all(line.raw == line.text and not line.flags for line in result.document.lines())


def test_a_character_style_can_say_that_a_number_is_lowered():
    def styled(text, style, more=""):
        return run(text, f'<w:rPr><w:rStyle w:val="{style}"/>{more}</w:rPr>')

    body = (
        "<w:p>" + run("Base 5") + styled("10", "Base") + run(" and 7") + styled("8", "BoldBase")
        # the run's own setting goes before its style
        + run(", not 7") + styled("8", "Base", '<w:vertAlign w:val="baseline"/>')
        + run(" but 7") + styled("8", "Base", '<w:vertAlign w:val="superscript"/>') + "</w:p>"
    )  # fmt: skip
    assert [text for _, text in anchors(read_docx(docx_bytes(body)))] == [
        "Base 5\u2081\u2080 and 7\u2088, not 78 but 7\u2078"
    ]


# --- symbols -----------------------------------------------------------------------------------------


def sym(font, char, properties=""):
    return f'<w:r>{properties}<w:sym w:font="{font}" w:char="{char}"/></w:r>'


def line_rules(result):
    return [[flag.rule for flag in line.flags] for line in result.document.lines()]


def test_a_symbol_of_a_symbol_font_is_marked_where_it_stands_and_flagged():
    body = (
        "<w:p>" + run("Paid ") + sym("Wingdings", "F0FC") + run(" in 2024") + "</w:p>"
        "<w:p>" + run("No symbol in 2024") + "</w:p>"
    )
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == ["Paid \ufffd in 2024", "No symbol in 2024"]
    # the reader says which symbol it is, and the rule for a character that is none sees the mark too
    assert line_rules(result) == [["docx.symbol", "encoding.unmapped"], []]
    first, second = result.document.lines()
    assert "Wingdings F0FC" in first.flags[0].message and first.flags[0].severity == "review"
    assert (first.status, second.status) == ("flagged", "accepted")
    assert first.raw == first.text


def test_a_symbol_whose_code_is_a_character_of_unicode_is_read_as_it():
    body = (
        "<w:p>" + run("5 ") + sym("Cambria Math", "2264") + run(" 6 and 7 ") + sym("Times New Roman", "00d7")
        + run(" 8") + sym("Arial", "00B2", RAISED) + "</w:p>"
    )  # fmt: skip
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == ["5 \u2264 6 and 7 \u00d7 8\u00b2"]
    assert line_rules(result) == [[]]
    assert {line.status for line in result.document.lines()} == {"accepted"}


def test_no_code_is_a_character_in_a_font_that_has_codes_of_its_own():
    fonts = (
        '<w:font w:name="Sorts"><w:charset w:val="02"/></w:font>'
        '<w:font w:name="Arial"><w:charset w:val="00"/></w:font><w:font/>'
    )
    body = (
        "<w:p>" + run("7 ") + sym("Webdings", "00B4") + run(" 8") + "</w:p>"  # a well-known name
        "<w:p>" + run("Done ") + sym("sorts", "0034") + "</w:p>"  # the file's table of fonts says so
        "<w:p>" + run("Done ") + sym("Arial", "0034") + "</w:p>"
        "<w:p>" + run("Done ") + sym("WINGDINGS 2", "2713") + "</w:p>"
    )
    result = read_docx(docx_bytes(body, fonts=fonts))
    assert [text for _, text in anchors(result)] == ["7 \ufffd 8", "Done \ufffd", "Done 4", "Done \ufffd"]
    assert [rules[:1] for rules in line_rules(result)] == [
        ["docx.symbol"],
        ["docx.symbol"],
        [],
        ["docx.symbol"],
    ]
    # without a table of fonts, a font is known by its name alone
    assert [text for _, text in anchors(read_docx(docx_bytes(body)))][1] == "Done 4"


@pytest.mark.parametrize(
    "char",
    [
        "E000",
        "F8FF",
        "F0041",
        "D800",
        "0007",
        "009F",
        "FFFE",
        "1FFFF",
        "FDD0",
        "110000",
        "F" * 20,
        "-41",
        "x",
        "",
        None,
    ],
)
def test_a_code_that_is_no_character_of_unicode_is_marked(char):
    symbol = sym("Arial", char) if char is not None else '<w:r><w:sym w:font="Arial"/></w:r>'
    result = read_docx(docx_bytes("<w:p>" + run("Tick ") + symbol + run(" here") + "</w:p>"))
    assert [text for _, text in anchors(result)] == ["Tick \ufffd here"]
    assert line_rules(result) == [["docx.symbol", "encoding.unmapped"]]


def test_a_code_that_has_no_character_yet_is_read_as_it_is_given():
    """Which codes have a character grows with Unicode, and so with Python: the reading may not."""
    body = "<w:p>" + run("Tick ") + sym("Arial", "0378") + sym("Arial", "E01F0") + run(" here") + "</w:p>"
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == ["Tick \u0378\U000e01f0 here"]
    assert line_rules(result) == [[]]


def test_a_symbol_is_flagged_on_the_line_that_holds_it_wherever_that_is():
    wingdings = sym("Wingdings", "F0FC")
    cell = tc("<w:p>" + run("Paid") + "</w:p><w:p>" + wingdings + "</w:p>")
    note = (
        '<w:footnote w:id="1"><w:p>' + run("See ") + wingdings + sym("Symbol", "F0E6") + "</w:p></w:footnote>"
    )
    deleted = '<w:del w:id="1" w:author="A">' + wingdings + "</w:del>"
    body = tbl(tr(cell, tc(p("2024")))) + "<w:p>" + run("Struck out") + deleted + "</w:p>"
    result = read_docx(docx_bytes(body, footnotes=note))
    assert lines(result) == [
        ("table 1, row 1, column 1", "Paid\n\ufffd"),
        ("table 1, row 1, column 2", "2024"),
        ("\u00b61", "Struck out"),
        ("footnote 1", "See \ufffd\ufffd"),
    ]
    assert [rules[:1] for rules in line_rules(result)] == [["docx.symbol"], [], [], ["docx.symbol"]]
    message = list(result.document.lines())[3].flags[0].message
    assert "Wingdings F0FC" in message and "Symbol F0E6" in message
    assert result.document.pages[0].tables[0].cells[0].text == "Paid\n\ufffd"


def test_many_symbols_of_one_line_are_one_flag_of_a_fixed_length():
    body = "<w:p>" + "".join(sym("Wingdings " + "x" * 300, f"F0{n:02X}") for n in range(40, 240)) + "</w:p>"
    (line,) = read_docx(docx_bytes(body)).document.lines()
    assert line.text == "\ufffd" * 200
    assert [flag.rule for flag in line.flags] == ["docx.symbol", "encoding.unmapped"]
    assert len(line.flags[0].message) < 500 and "200" in line.flags[0].message


# --- the font Symbol, and text that is set in a font with codes of its own ----------------------------


def font(name, more=""):
    return f'<w:rPr><w:rFonts w:ascii="{name}" w:hAnsi="{name}"/>{more}</w:rPr>'


def test_a_symbol_of_the_font_symbol_is_read_by_its_table():
    body = (
        "<w:p>" + run("5 ") + sym("Symbol", "F0B4") + run(" 6 boxes of 5 ") + sym("symbol", "006D")
        + run("g") + "</w:p>"
    )  # fmt: skip
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == ["5 \u00d7 6 boxes of 5 \u03bcg"]
    assert line_rules(result) == [[]]
    assert {line.status for line in result.document.lines()} == {"accepted"}


def test_a_letter_set_in_the_font_symbol_is_read_as_the_sign_that_it_shows():
    body = (
        "<w:p>" + run("5 ") + run("m", font("Symbol")) + run("g in 2 ") + run("\u00b4", font("Symbol"))
        + run(" 3 doses") + "</w:p>"
        # as Word keeps what is typed in such a font: the code with F000 on it
        "<w:p>" + run("At 20 ") + run("\uf0b0", font("Symbol")) + run("C, ") + run("\uf0b1", font("SYMBOL"))
        + run("2") + "</w:p>"
    )  # fmt: skip
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == [
        "5 \u03bcg in 2 \u00d7 3 doses",
        "At 20 \u00b0C, \u00b12",
    ]
    assert line_rules(result) == [[], []]
    assert {line.status for line in result.document.lines()} == {"accepted"}
    assert all(line.raw == line.text for line in result.document.lines())


def test_a_sign_that_no_table_reads_is_marked_and_flagged():
    body = (
        "<w:p>" + run("Paid ") + run("\u00fc", font("Wingdings")) + "</w:p>"  # a tick in Wingdings
        # two pieces of a tall bracket, one typed and one taken by its code
        "<w:p>" + run("Wide ") + run("\u00e6", font("Symbol")) + run(" x ") + sym("Symbol", "F0F6") + "</w:p>"
        "<w:p>" + run("Plain \u00fc") + "</w:p>"
    )
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == ["Paid \ufffd", "Wide \ufffd x \ufffd", "Plain \u00fc"]
    assert line_rules(result) == [["docx.symbol", "encoding.unmapped"]] * 2 + [[]]
    first, second, third = result.document.lines()
    assert "1 symbol(s)" in first.flags[0].message and "(Wingdings 00FC)" in first.flags[0].message
    assert "(Symbol 00E6, Symbol F0F6)" in second.flags[0].message
    assert [line.status for line in (first, second, third)] == ["flagged", "flagged", "accepted"]


def test_what_such_a_font_has_no_code_for_is_read_as_it_is():
    """A blank and a digit of Symbol are themselves, and a character beyond its codes comes from another font."""
    body = (
        "<w:p>" + run("5 \u03b1\u2011\u20ac 7", font("Symbol")) + run(" \u2713", font("Wingdings")) + "</w:p>"
    )
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == ["5 \u03b1\u2011\u20ac 7 \u2713"]
    assert line_rules(result) == [[]]


FONT_STYLES = (
    f'<w:styles xmlns:w="{W}">'
    "<w:docDefaults><w:rPrDefault><w:rPr>"
    '<w:rFonts w:asciiTheme="minorHAnsi" w:hAnsiTheme="minorHAnsi"/></w:rPr></w:rPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Greek"><w:name w:val="Greek"/><w:basedOn w:val="Normal"/>'
    '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="GreekNote"><w:name w:val="Greek note"/>'
    '<w:basedOn w:val="Greek"/><w:rPr><w:i/></w:rPr></w:style>'
    '<w:style w:type="character" w:styleId="Sign"><w:name w:val="Sign"/>'
    '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/></w:rPr></w:style>'
    '<w:style w:type="character" w:styleId="Plain"><w:name w:val="Plain"/>'
    '<w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial"/></w:rPr></w:style>'
    '<w:style w:type="character" w:styleId="Loop"><w:name w:val="Loop"/><w:basedOn w:val="Loop"/></w:style>'
    '<w:style w:type="character" w:styleId="There"><w:name w:val="There"/><w:basedOn w:val="Back"/></w:style>'
    '<w:style w:type="character" w:styleId="Back"><w:name w:val="Back"/><w:basedOn w:val="There"/></w:style>'
    "</w:styles>"
)
THEME_FONT = '<w:rPr><w:rFonts w:asciiTheme="minorHAnsi" w:hAnsiTheme="minorHAnsi"/></w:rPr>'


def theme(minor, major="Arial"):
    return (
        '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="T"><a:themeElements>'
        f'<a:fontScheme name="F"><a:majorFont><a:latin typeface="{major}"/></a:majorFont>'
        f'<a:minorFont><a:latin typeface="{minor}"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>'
    )


def styled(text, style):
    return run(text, f'<w:rPr><w:rStyle w:val="{style}"/></w:rPr>')


def of_style(style, *runs):
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{"".join(runs)}</w:p>'


def test_the_font_of_a_run_can_come_from_a_style():
    body = (
        "<w:p>" + run("5 ") + styled("m", "Sign") + run("g") + "</w:p>"  # the style of the run
        + of_style("Greek", run("abg"))  # the style of the paragraph
        + of_style("GreekNote", run("abg"))  # the style that it is based on
        # what is nearer to the run goes first: its own setting, then its style, then the paragraph's
        + of_style("Greek", run("d "), styled("m", "Plain"), run(" "), run("m", font("Arial")))
        + of_style("Greek", run("d", THEME_FONT))  # the font of the theme, which the run names
        # a style that is based on itself says nothing, nor do two that are based on each other, nor one that
        # the file has not
        + "<w:p>" + styled("m", "Loop") + styled("m", "There") + styled("m", "Back") + styled("m", "None") + "</w:p>"
        + of_style("None", run("m"))
    )  # fmt: skip
    result = read_docx(docx_bytes(body, styles=FONT_STYLES, theme=theme("Calibri")))
    assert [text for _, text in anchors(result)] == [
        "5 \u03bcg",
        "\u03b1\u03b2\u03b3",
        "\u03b1\u03b2\u03b3",
        "\u03b4 m m",
        "d",
        "mmmm",
        "m",
    ]
    assert line_rules(result) == [[]] * 7


def test_the_font_of_a_run_can_come_from_the_defaults_of_the_file_and_its_theme():
    body = "<w:p>" + run("abg") + run(", 5 ") + run("m", font("Arial")) + "</w:p>"
    # the defaults name the font of the theme, and the theme says which that is
    by_theme = read_docx(docx_bytes(body, styles=FONT_STYLES, theme=theme("Symbol")))
    assert [text for _, text in anchors(by_theme)] == ["\u03b1\u03b2\u03b3, 5 m"]
    # the defaults name the font themselves
    named = FONT_STYLES.replace('w:asciiTheme="minorHAnsi" w:hAnsiTheme="minorHAnsi"', 'w:ascii="Symbol"', 1)
    by_name = read_docx(docx_bytes(body, styles=named))
    assert [text for _, text in anchors(by_name)] == ["\u03b1\u03b2\u03b3, 5 m"]
    # a theme that cannot be read, or that names no font, says nothing
    for broken in ("<a:theme", theme("Symbol").replace("minorFont", "otherFont")):
        result = read_docx(docx_bytes(body, styles=FONT_STYLES, theme=broken))
        assert [text for _, text in anchors(result)] == ["abg, 5 m"]


def test_a_run_can_take_its_plain_letters_from_one_font_and_the_others_from_a_second():
    body = (
        "<w:p>" + run("m\u00b4m", '<w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Symbol"/></w:rPr>')
        + run(" m\u00b4m", '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Arial"/></w:rPr>') + "</w:p>"
    )  # fmt: skip
    assert [text for _, text in anchors(read_docx(docx_bytes(body)))] == ["m\u00d7m \u03bc\u00b4\u03bc"]


def test_text_in_a_font_that_the_file_says_has_codes_of_its_own_is_marked():
    fonts = '<w:font w:name="Sorts"><w:charset w:val="02"/></w:font>'
    cell = tc("<w:p>" + run("Done") + "</w:p><w:p>" + run("4", font("Sorts")) + "</w:p>")
    result = read_docx(docx_bytes(tbl(tr(cell)), fonts=fonts))
    assert lines(result) == [("table 1, row 1, column 1", "Done\n\ufffd")]
    assert line_rules(result) == [["docx.symbol", "encoding.unmapped"]]
    assert "(Sorts 0034)" in next(result.document.lines()).flags[0].message
    # without the table of fonts the name is one like any other
    assert lines(read_docx(docx_bytes(tbl(tr(cell))))) == [("table 1, row 1, column 1", "Done\n4")]


# ---------------------------------------------------------------- what a review of the fonts found


def test_a_style_without_an_id_is_the_style_of_no_text():
    """A style may have no id. Nothing can name it then: it is not what a style with no base is based on, and
    not the style of a paragraph that names none."""
    styles = (
        f'<w:styles xmlns:w="{W}">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="character"><w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/>'
        '<w:vertAlign w:val="subscript"/></w:rPr></w:style>'
        '<w:style w:type="character" w:styleId="Strong"><w:name w:val="Strong"/><w:rPr><w:b/></w:rPr></w:style>'
        "</w:styles>"
    )
    body = (
        "<w:p>"
        + run("Take 5 mg of Form 16")
        + run("5", '<w:rPr><w:rStyle w:val="Strong"/></w:rPr>')
        + "</w:p>"
    )
    result = read_docx(docx_bytes(body, styles=styles))
    assert [text for _, text in anchors(result)] == ["Take 5 mg of Form 165"]
    assert line_rules(result) == [[]]


def test_a_paragraph_that_names_no_style_has_the_default_style_of_paragraphs():
    """Its fonts go before the defaults of the file, for a paragraph with no style and for one whose style the
    file has not."""
    arial = '<w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial"/></w:rPr>'
    styles = (
        f'<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault>{arial}</w:rPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:styleId="Plain"><w:name w:val="Plain"/>' + arial + "</w:style>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Body"><w:name w:val="Body"/>'
        '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/></w:rPr></w:style>'
        "</w:styles>"
    )
    body = p("abg") + p("abg", style="Plain") + p("abg", style="Gone")
    result = read_docx(docx_bytes(body, styles=styles))
    assert [text for _, text in anchors(result)] == ["\u03b1\u03b2\u03b3", "abg", "\u03b1\u03b2\u03b3"]


def test_a_run_that_is_sent_to_a_third_font_is_not_read_by_the_table():
    """A hint and the mark of a run from right to left send characters to the font for East Asian text or to
    the one for complex scripts. Which font shows a letter is not known then, so it is marked and not read."""
    fonts = '<w:rFonts w:ascii="Symbol" w:hAnsi="Symbol" w:eastAsia="MS Mincho" w:cs="Arial"'
    hinted = fonts + ' w:hint="eastAsia"/>'
    body = (
        "<w:p>" + run("2 \u00d7 3 m", f"<w:rPr>{hinted}</w:rPr>") + "</w:p>"  # the hint moves no ASCII letter
        "<w:p>" + run("5 ") + run("m", f"<w:rPr>{fonts}/><w:rtl/></w:rPr>") + run("g") + "</w:p>"
        "<w:p>" + run("5 ") + run("m", f"<w:rPr>{fonts}/><w:cs/></w:rPr>") + run("g") + "</w:p>"
        # switched off, and a hint that names no other font: as any run in Symbol
        "<w:p>" + run("5 ") + run("m", f'<w:rPr>{fonts}/><w:rtl w:val="0"/><w:cs w:val="false"/></w:rPr>')
        + run("g \u00b4 ") + run("\u00b4", f'<w:rPr>{fonts} w:hint="default"/></w:rPr>') + "</w:p>"
    )  # fmt: skip
    result = read_docx(docx_bytes(body))
    assert [text for _, text in anchors(result)] == [
        "2 \ufffd 3 \u03bc",
        "5 \ufffdg",
        "5 \ufffdg",
        "5 \u03bcg \u00b4 \u00d7",
    ]
    marked = ["docx.symbol", "encoding.unmapped"]
    assert line_rules(result) == [marked, marked, marked, []]
    assert "(Symbol 00D7)" in result.document.pages[0].lines[0].flags[0].message


def test_a_blank_that_never_breaks_in_the_font_symbol_is_a_blank():
    result = read_docx(docx_bytes("<w:p>" + run("a\u00a0b\u00adg", font("Symbol")) + "</w:p>"))
    (text,) = [text for _, text in anchors(result)]
    assert (
        "\u20ac" not in text
        and "\u2191" not in text
        and text.startswith("\u03b1")
        and text.endswith("\u03b3")
    )
    assert line_rules(result) == [[]]


def test_a_word_file_that_there_is_no_memory_for_is_not_called_broken(monkeypatch):
    """Fault E8: `docx.invalid` is the fault of the file, and a higher limit does not read it again. No memory is
    the fault of the moment, and the run says `file.memory`."""
    import docx

    data = docx_bytes(p("One"))

    def hungry(*args, **kwargs):
        raise MemoryError

    monkeypatch.setattr(docx, "Document", hungry)
    with pytest.raises(MemoryError):
        read_docx(data)


def no_memory_in_the_parser():
    """What lxml raises when libxml2 itself finds no memory: a syntax error with the code for it, as a Word file
    of 60,000 paragraphs gave under a limit of 110 MB."""
    from lxml import etree

    return etree.XMLSyntaxError("unknown error", etree.ErrorTypes.ERR_NO_MEMORY, 0, 0)


def test_no_memory_that_the_parser_calls_a_syntax_error_is_not_the_fault_of_a_word_file(monkeypatch):
    import docx

    data = docx_bytes(p("One"))

    def hungry(*args, **kwargs):
        raise no_memory_in_the_parser()

    monkeypatch.setattr(docx, "Document", hungry)
    with pytest.raises(MemoryError):
        read_docx(data)


@pytest.mark.parametrize("part", ["fonts", "theme"])
def test_no_memory_for_the_fonts_or_the_theme_of_a_word_file_does_not_read_it_without_them(monkeypatch, part):
    """A table of fonts that is broken names no font. One that there was no memory for is not broken: with a
    higher limit the same file would be read with its fonts."""
    from lxml import etree

    fonts = '<w:font w:name="Odd"><w:charset w:val="02"/></w:font>'
    data = docx_bytes(p("One"), fonts=fonts, theme=theme("Calibri"))
    assert read_docx(data).document.lines()
    real, tag = etree.fromstring, {"fonts": b"<w:fonts", "theme": b"<a:theme"}[part]

    def hungry(text, *args, **kwargs):
        if tag in bytes(text):
            raise no_memory_in_the_parser()
        return real(text, *args, **kwargs)

    monkeypatch.setattr(etree, "fromstring", hungry)
    with pytest.raises(MemoryError):
        read_docx(data)
