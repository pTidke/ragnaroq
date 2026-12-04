"""Which ruled boxes on a PDF page are read as tables. Synthetic PDFs only: the names are invented.

Contracts filed on SEC EDGAR are HTML turned into PDF, and the HTML page's background is drawn on every
PDF page as one filled box, without a border, far taller than the page. pdfplumber takes that box's edges,
and the thin filled boxes that draw each <hr>, for ruling lines, so a page of running text came back as a
one-column table and every line on it was a table member, never accepted by rule.
"""

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

from ragnaroq import convert

PROSE = (
    "The Holding Company has filed with the Commission a registration statement for the shares, and "
    "the Agent shall use its best efforts to find buyers for them on the terms set out in this Agreement. "
)


def page_background(page) -> None:
    """The HTML page's background as EDGAR's conversion draws it: filled, no border, longer than the page."""
    page.setFillColor(colors.white)
    page.rect(45, -6560, 505, 7766, stroke=0, fill=1)
    page.setFillColor(colors.black)


def rule(page, y: float) -> None:
    """An <hr>, drawn as a thin filled box across the text column."""
    page.rect(45, y, 505, 0.6, stroke=0, fill=1)


def grid(page, rows, widths, top: float) -> float:
    """Draw `rows` as a table ruled on every side of every cell; return the y of its bottom edge."""
    table = Table(rows, colWidths=widths)
    table.setStyle(
        TableStyle([("GRID", (0, 0), (-1, -1), 0.8, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP")])
    )
    _, height = table.wrapOn(page, 500, 700)
    table.drawOn(page, 50, top - height)
    return top - height


def lines_of(document):
    return [line for line in document.lines() if line.text.strip()]


def test_a_page_of_running_text_in_the_page_background_is_not_a_table(tmp_path):
    path = tmp_path / "agency.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    page_background(page)
    text, y = PROSE * 3, 780
    for i in range(30):
        page.drawString(50, y, text[i * 9 : i * 9 + 95])
        y -= 14
        if i == 14:
            rule(page, y + 4)
            y -= 10
    page.save()

    document = convert(path, engines=[])

    (read,) = document.pages
    assert read.tables == []
    assert len(lines_of(document)) == 30
    assert {line.role for line in lines_of(document)} == {"body"}
    assert not any(line.table_id for line in document.lines())
    assert not any(flag.rule == "table.member" for line in document.lines() for flag in line.flags)


def test_a_rate_table_on_a_boxed_page_keeps_its_own_lines_and_the_text_around_it_is_body(tmp_path):
    path = tmp_path / "fees.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    page_background(page)
    page.drawString(50, 790, "The fees payable under this Agreement are set out in the table below.")
    rule(page, 780)
    bottom = grid(page, [["Service", "Fee"], ["Set-up", "$9.95"], ["Monthly", "$5.95"]], [200, 100], 760)
    page.drawString(50, bottom - 30, "Fees are due within thirty days of the invoice date.")
    page.save()

    document = convert(path, engines=[])

    (table,) = document.pages[0].tables
    assert (table.rows, table.columns) == (3, 2)
    assert table.id == "p1-t1"  # the page background, found first and dropped, takes no number
    roles = {line.text: (line.role, line.table_id) for line in lines_of(document)}
    assert roles["Service Fee"] == roles["Set-up $9.95"] == roles["Monthly $5.95"] == ("table", table.id)
    assert roles["The fees payable under this Agreement are set out in the table below."] == ("body", None)
    assert roles["Fees are due within thirty days of the invoice date."] == ("body", None)


def test_a_signature_grid_is_still_a_table(tmp_path):
    path = tmp_path / "signed.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    page.drawString(50, 790, "IN WITNESS WHEREOF, the parties have signed this Agreement.")
    rows = [
        ["Harbourline Freight Ltd", "Kestrel Mobile Networks plc"],
        ["By: /s/ Ada Quayle", "By: /s/ Tomas Vrba"],
        ["Name: Ada Quayle", "Name: Tomas Vrba"],
        ["Title: Director", "Title: Chief Executive"],
    ]
    grid(page, rows, [240, 240], 770)
    page.save()

    document = convert(path, engines=[])

    (table,) = document.pages[0].tables
    assert (table.rows, table.columns) == (4, 2)
    signers = next(line for line in document.lines() if line.text.startswith("By: /s/ Ada Quayle"))
    assert (signers.role, signers.table_id) == ("table", table.id)


def test_short_entries_one_to_a_row_still_make_a_table(tmp_path):
    """A signature block ruled into cells, with one entry a row: no sentences, so it stays a table."""
    path = tmp_path / "block.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    rows = [
        ["", "WESTMERE CABLE SERVICES INC.", ""],
        ["", "Per:", ""],
        ["", "", "Name: Edward Lusk, Title: President"],
        ["", "Per:", ""],
    ]
    grid(page, rows, [40, 200, 240], 780)
    page.save()

    document = convert(path, engines=[])

    (table,) = document.pages[0].tables
    assert (table.rows, table.columns) == (4, 3)
    assert {line.role for line in lines_of(document)} == {"table"}


def test_running_text_one_cell_a_row_in_a_ruled_grid_is_not_a_table(tmp_path):
    """Prose set in a grid whose other column is empty: no row has text side by side."""
    path = tmp_path / "stacked.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    style = getSampleStyleSheet()["BodyText"]
    rows = [["", Paragraph(PROSE * 2, style)], ["", Paragraph(PROSE, style)], ["", Paragraph(PROSE, style)]]
    grid(page, rows, [60, 420], 780)
    page.save()

    document = convert(path, engines=[])

    assert document.pages[0].tables == []
    assert {line.role for line in lines_of(document)} == {"body"}


def stacked_cells(tmp_path, words: int):
    """A two-column grid with one cell of `words` words in each row, the other cell empty."""
    path = tmp_path / f"stacked-{words}.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    cell = " ".join(["fee"] * (words - 1) + ["due."])
    grid(page, [["", cell], ["", cell], ["", cell]], [60, 420], 780)
    page.save()
    return convert(path, engines=[])


def test_stacked_cells_of_11_words_stay_a_table(tmp_path):
    document = stacked_cells(tmp_path, 11)
    assert len(document.pages[0].tables) == 1
    assert {line.role for line in lines_of(document)} == {"table"}


def test_stacked_cells_of_12_words_are_running_text_not_a_table(tmp_path):
    document = stacked_cells(tmp_path, 12)
    assert document.pages[0].tables == []
    assert {line.role for line in lines_of(document)} == {"body"}


def test_a_ruled_box_of_one_column_is_not_a_table(tmp_path):
    """Short lines, so only the one-column rule makes it a box. The line of text above it gives the page
    enough of a text layer not to be taken for a scan."""
    path = tmp_path / "box.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    page.drawString(50, 790, "Read the notes in the box below.")
    grid(page, [["Short note"], ["Another"]], [300], 770)
    page.save()

    document = convert(path, engines=[])

    assert document.pages[0].tables == []
    boxed = [line for line in lines_of(document) if line.text in ("Short note", "Another")]
    assert [(line.role, line.table_id) for line in boxed] == [("body", None), ("body", None)]


def test_an_empty_ruled_grid_is_still_a_table(tmp_path):
    """A form to fill in. The line of text elsewhere on the page gives the page a text layer."""
    path = tmp_path / "form.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    page.drawString(50, 790, "Write the amounts in the boxes below.")
    grid(page, [["", ""], ["", ""]], [200, 200], 770)
    page.save()

    document = convert(path, engines=[])

    (table,) = document.pages[0].tables
    assert (table.rows, table.columns) == (2, 2)


def test_stacked_cells_of_figures_stay_a_table(tmp_path):
    """Only a word with a letter counts toward running text: 20 figures to a cell are no sentence."""
    path = tmp_path / "figures.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    cell = " ".join(str(figure) for figure in range(20))
    grid(page, [["", cell], ["", cell], ["", cell]], [60, 420], 780)
    page.save()

    document = convert(path, engines=[])

    assert len(document.pages[0].tables) == 1
    assert {line.role for line in lines_of(document)} == {"table"}


def test_a_table_summary_takes_its_id_from_the_tables_number_after_the_boxes_read_as_text(tmp_path):
    """The upgrade docs: a box read as text renumbers the tables after it on its page, so a summary's id
    (made from its table's number, not its lines) moves, and can be the id the dropped box's summary had."""
    import uuid

    from ragnaroq.config import Config
    from ragnaroq.export.chunks import NAMESPACE, to_chunks

    path = tmp_path / "fees.pdf"
    page = canvas.Canvas(str(path), pagesize=A4)
    page.drawString(50, 800, "Schedule of fees payable under this Agreement between the parties named below.")
    y = grid(page, [["Note: see clause 4"], ["Fees are in USD"]], [300], 780)  # one column: text
    y = grid(
        page,
        [["Service", "Fee"], ["Set-up", "$9.95"], ["Monthly", "$5.95"], ["Annual", "$59.00"]],
        [200, 200],
        y - 20,
    )
    page.drawString(50, y - 30, "The fees above are payable in advance on the first day of each month.")
    page.save()
    document = convert(path, engines=[])
    assert [(table.id, table.rows, table.columns) for p in document.pages for table in p.tables] == [
        ("p1-t1", 4, 2)
    ]
    chunks = to_chunks(document, Config(), include=("accepted", "flagged", "review"))
    (summary,) = [chunk for chunk in chunks if chunk["metadata"]["kind"] == "summary"]
    assert "columns Service, Fee" in summary["text"]
    file_id, sha = summary["metadata"]["file_id"], document.source.sha256
    assert summary["id"] == str(uuid.uuid5(NAMESPACE, f"{file_id}|{sha}|summary:p1-t1"))
