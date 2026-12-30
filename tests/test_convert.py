import io
import json
import os
import re
import shutil
from dataclasses import replace
from pathlib import Path

import pdf_cases as cases
import pytest
from conftest import BAD_DATE, BODY, FakeEngine, echo_engine
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ragnaroq import Config, ConversionError, Document, Policy, convert, write
from ragnaroq.cli import main
from ragnaroq.export.chunks import to_chunks
from ragnaroq.export.markdown import to_markdown
from ragnaroq.model import Resolution
from ragnaroq.ocr import OcrLine
from ragnaroq.ocr.tesseract import TesseractCli
from ragnaroq.policy import needs_review

TRUSTING = Config(policy=Policy(accept_native_without_crosscheck=True))


def by_text(document, text):
    return next(line for line in document.lines() if line.text == text)


def test_native_text_is_anchored_structured_and_held_until_something_confirms_it(native_pdf):
    document = convert(native_pdf, engines=[])
    assert [page.kind for page in document.pages] == ["native", "native"]
    assert document.source.pages == 2 and len(document.source.sha256) == 64
    assert document.title == "Notification No. 1/2026"
    for page in document.pages:
        for line in page.lines:
            assert 0 <= line.box.x0 < line.box.x1 <= page.width
            assert 0 <= line.box.top < line.box.bottom <= page.height
            assert line.source == "native" and line.raw
    # Default policy: with no second reading, nothing is accepted.
    assert document.summary["accepted"] == 0
    assert all("crosscheck.not-run" in [f.rule for f in line.flags] for line in document.lines())


def test_rules_accept_clean_lines_and_flag_only_what_needs_a_person(native_pdf):
    document = convert(native_pdf, config=TRUSTING, engines=[])
    assert by_text(document, BODY[0]).status == "accepted"
    assert by_text(document, BODY[1]).status == "accepted"
    bad = by_text(document, BAD_DATE)
    assert bad.status == "flagged" and [f.rule for f in bad.flags] == ["date.ordinal-suffix"]
    assert bad.text == BAD_DATE  # flagged, never rewritten
    table = document.pages[1].tables[0]
    assert (table.rows, table.columns, table.status) == (3, 2, "flagged")
    assert all(line.status == "flagged" for line in document.pages[1].lines if line.table_id)
    assert needs_review(document)


def test_an_agreeing_second_reading_accepts_and_one_changed_digit_flags(native_pdf):
    base = convert(native_pdf, engines=[])
    config = Config()
    agreed = convert(native_pdf, config=config, engines=[echo_engine(base, config.dpi)])
    assert by_text(agreed, BODY[0]).status == "accepted"
    assert by_text(agreed, BODY[0]).readings[0].source == "ocr:echo"
    assert by_text(agreed, BAD_DATE).status == "flagged"  # agreement does not clear a validator

    wrong = echo_engine(base, config.dpi, change=lambda text: text.replace("2026", "2028"))
    disputed = convert(native_pdf, config=config, engines=[wrong])
    line = by_text(disputed, BODY[0])
    assert line.status == "flagged" and line.text == BODY[0]
    assert [f.rule for f in line.flags] == ["crosscheck.disagreement"]
    assert "2028" in line.flags[0].message
    assert by_text(disputed, BODY[1]).status == "accepted"


def test_scanned_page_without_an_engine_is_blocked_not_silently_empty(scanned_pdf):
    document = convert(scanned_pdf, engines=[])
    page = document.pages[0]
    assert page.kind == "scanned" and not page.lines
    assert [f.rule for f in page.flags] == ["ocr.unavailable"]
    assert needs_review(document)
    assert "no text for pages: 1" in to_markdown(document)


def test_scanned_lines_need_two_agreeing_readers(scanned_pdf):
    box_a, box_b = (150, 200, 900, 260), (150, 360, 1100, 420)
    first = FakeEngine("one", [("Circular No. 7 of 2026", box_a), ("The due date is 31st July 2026.", box_b)])
    same = FakeEngine("two", [("Circular No. 7 of 2026", box_a), ("The due date is 3lst July 2026.", box_b)])
    alone = convert(scanned_pdf, engines=[first])
    assert {line.status for line in alone.lines()} == {"flagged"}
    assert alone.pages[0].lines[0].flags[0].rule == "ocr.single-reading"

    both = convert(scanned_pdf, engines=[first, same])
    title, due = both.pages[0].lines
    assert title.source == "ocr:one" and title.status == "accepted"
    assert due.status == "flagged" and due.flags[0].rule == "crosscheck.disagreement"
    assert due.text == "The due date is 31st July 2026."  # the first reader's text is never merged


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract is not installed")
def test_real_tesseract_reads_an_image_only_page(scanned_pdf):
    document = convert(scanned_pdf, engines=[TesseractCli()])
    page = document.pages[0]
    text = " ".join(line.text for line in page.lines)
    assert page.kind == "scanned" and "2026" in text and "Circular" in text
    assert all(line.source == "ocr:tesseract" and line.status == "flagged" for line in page.lines)
    assert all(0 <= line.box.x0 < line.box.x1 <= page.width for line in page.lines)
    assert document.engine.components["ocr:tesseract"]


def test_pages_are_measured_in_their_visible_area_like_every_pdf_viewer(cropped_pdf):
    document = convert(cropped_pdf, config=TRUSTING, engines=[])
    page = document.pages[0]
    # The crop box, not the whole sheet: 535 x 522 points, from its own top-left.
    assert (round(page.width, 1), round(page.height, 1)) == (535.3, 521.9)
    title = by_text(document, "MINISTRY OF FINANCE")
    assert round(title.box.top, 1) == 40.6
    body = by_text(document, "This notification shall be effective for the tax years 2026-2027.")
    assert round(body.box.x0, 1) == 32.0  # drawn at 72 on the sheet, 40 from the crop's left edge
    # Text outside the visible area is not a review line; the page says it was left out.
    assert "Hidden text below the visible page area." not in [line.text for line in page.lines]
    assert [flag.rule for flag in page.flags] == ["page.hidden-text"]
    assert "characters lie outside the visible page area" in page.flags[0].message


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract is not installed")
def test_the_ocr_cross_check_reads_the_same_area_as_the_text_layer(cropped_pdf):
    document = convert(cropped_pdf, engines=[TesseractCli()])
    assert {line.status for line in document.lines()} == {"accepted"}


def test_excluded_scripts_stay_as_evidence_and_leave_the_exports(scanned_pdf):
    engine = FakeEngine(
        "one", [("भारत का राजपत्र", (150, 200, 700, 260)), ("The Gazette of India 2026", (150, 360, 900, 420))]
    )
    config = replace(Config(exclude_scripts=("Deva",)), policy=Policy(accept_single_ocr_reading=True))
    document = convert(scanned_pdf, config=config, engines=[engine])
    hindi, english = document.pages[0].lines
    assert hindi.excluded == "script:Deva" and hindi.text == "भारत का राजपत्र"
    assert english.status == "accepted" and document.summary["excluded"] == 1
    assert "राजपत्र" not in to_markdown(document)
    assert [chunk["text"] for chunk in to_chunks(document, config)] == ["The Gazette of India 2026"]


def test_markdown_carries_structure_and_status_and_the_chunk_file_matches(native_pdf, tmp_path):
    document = convert(native_pdf, config=TRUSTING, engines=[])
    markdown = to_markdown(document)
    assert markdown.startswith("<!-- page 1 -->\n\n## Notification No. 1/2026")
    assert f"{BODY[0]} {BODY[1]}" in markdown  # lines of one paragraph are joined
    assert "<!-- flagged: date.ordinal-suffix -->" in markdown
    assert "| Individual | 1,50,000 |" in markdown and "<!-- page 2 -->" in markdown

    chunks = to_chunks(document, TRUSTING)

    files = write(document, tmp_path / "out", TRUSTING)
    assert Document.model_validate_json(files["document"].read_text()) == document
    rows = [json.loads(row) for row in files["chunks"].read_text().splitlines()]
    assert rows == chunks


def test_small_chunk_size_splits_a_paragraph_between_its_sentences(native_pdf):
    from ragnaroq.semantic.describe import describe
    from ragnaroq.semantic.overrides import Override
    from ragnaroq.semantic.rules import choose

    config = replace(TRUSTING, chunk_chars=100)
    document = convert(native_pdf, config=config, engines=[])
    choice = choose(describe(document), config, Override("*", "sentences"))  # the rules choose single
    texts = [c["text"] for c in to_chunks(document, config, choice=choice)]
    # 0.3 kept the 153-character paragraph whole; 0.4 cuts it between its sentences, never inside one
    assert BODY[0] in texts and BODY[1] in texts and BAD_DATE in texts
    assert f"{BODY[0]} {BODY[1]}" not in texts


def test_command_line_exit_codes_and_files(native_pdf, tmp_path, capsys):
    out = tmp_path / "cli"
    assert main(["convert", str(native_pdf), "--out", str(out), "--ocr", "none", "--trust-native"]) == 2
    assert {p.name for p in out.iterdir()} == {
        "document.json",
        "document.md",
        "chunks.jsonl",
        "metadata.json",
    }
    assert json.loads(capsys.readouterr().out)["summary"]["flagged"] >= 1
    not_pdf = tmp_path / "note.txt"
    not_pdf.write_text("hello")
    assert main(["convert", str(not_pdf), "--out", str(out)]) == 1
    with pytest.raises(ConversionError):
        convert(b"not a pdf")


def test_published_schema_matches_the_models():
    schema = Path(__file__).parents[1] / "schemas" / "document.schema.json"
    assert json.loads(schema.read_text()) == Document.model_json_schema()


class BrokenEngine(FakeEngine):
    def read(self, image, languages):
        raise RuntimeError("model crashed")


def test_a_confirming_reader_that_fails_costs_the_page_its_confirmation_not_its_lines(scanned_pdf):
    box_a, box_b = (150, 200, 900, 260), (150, 360, 1100, 420)
    first = FakeEngine("one", [("Circular No. 7 of 2026", box_a), ("The due date is 31st July 2026.", box_b)])
    document = convert(scanned_pdf, engines=[first, BrokenEngine("two", [])])
    page = document.pages[0]
    assert page.kind == "scanned" and len(page.lines) == 2
    assert [f.rule for f in page.flags] == ["ocr.reader-failed"]
    assert "ocr:two" in page.flags[0].message
    # Without its confirmation each line is a single reading again.
    assert {line.flags[0].rule for line in page.lines} == {"ocr.single-reading"}


def test_text_pages_are_cross_checked_by_the_first_engine_only(native_pdf):
    base = convert(native_pdf, engines=[])
    config = Config()
    seen = []

    class Counting(FakeEngine):
        def read(self, image, languages):
            seen.append(self.name)
            return super().read(image, languages)

    agree = echo_engine(base, config.dpi)
    first, second = Counting("one", agree.lines), Counting("two", agree.lines)
    document = convert(native_pdf, config=config, engines=[first, second])
    assert set(seen) == {"one"}, "the second reader is for scanned pages"
    assert by_text(document, BODY[0]).status == "accepted"
    assert [r.source for r in by_text(document, BODY[0]).readings] == ["ocr:one"]
    everyone = convert(
        native_pdf, config=replace(config, native_crosscheck_engines=2), engines=[first, second]
    )
    assert [r.source for r in by_text(everyone, BODY[0]).readings] == ["ocr:one", "ocr:two"]


def test_an_engine_whose_models_are_missing_is_left_out_up_front(monkeypatch):
    from ragnaroq import ocr
    from ragnaroq.ocr import EngineUnavailable
    from ragnaroq.ocr.easyocr import EasyOcr
    from ragnaroq.ocr.tesseract import TesseractCli

    def missing(self, languages):
        raise EngineUnavailable("no models")

    monkeypatch.setattr(TesseractCli, "version", lambda self: "5")
    monkeypatch.setattr(EasyOcr, "version", lambda self: "1.7")
    monkeypatch.setattr(EasyOcr, "prepare", missing)
    assert [e.name for e in ocr.available()] == ["tesseract"]
    monkeypatch.setattr(EasyOcr, "prepare", lambda self, languages: None)
    assert [e.name for e in ocr.available()] == ["tesseract", "easyocr"]


@pytest.mark.skipif(
    not (shutil.which("tesseract") and os.environ.get("RAGNAROQ_EASYOCR_MODELS")),
    reason="needs tesseract, easyocr and RAGNAROQ_EASYOCR_MODELS",
)
def test_real_tesseract_and_easyocr_agree_on_a_clean_scan(scanned_pdf):
    from ragnaroq.ocr.easyocr import EasyOcr

    second = EasyOcr(os.environ["RAGNAROQ_EASYOCR_MODELS"], download=True)
    second.prepare(("eng",))
    document = convert(scanned_pdf, engines=[TesseractCli(), second])
    page = document.pages[0]
    assert not page.flags, page.flags
    for line in page.lines:
        assert [r.source for r in line.readings] == ["ocr:tesseract", "ocr:easyocr"]
        assert line.readings[1].text, f"EasyOCR found nothing at {line.text!r}"
    # A clean, large print scan: both readers agree, so the lines need no person.
    assert {line.status for line in page.lines} == {"accepted"}, [
        (line.text, line.readings[1].text, [f.message for f in line.flags]) for line in page.lines
    ]
    assert document.engine.components["ocr:easyocr"]


def _scan_at(path, dots_per_inch):
    """An image-only A4 page scanned at `dots_per_inch`, with one line of text."""
    width, height = round(A4[0] / 72 * dots_per_inch), round(A4[1] / 72 * dots_per_inch)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=dots_per_inch // 4)
    for row in range(6):  # enough ink that the page is not taken for blank
        draw.text(
            (width // 8, height // 8 + row * dots_per_inch // 2),
            "Circular No. 7 of 2026",
            fill="black",
            font=font,
        )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    page = canvas.Canvas(str(path), pagesize=A4)
    page.drawImage(ImageReader(io.BytesIO(buffer.getvalue())), 0, 0, width=A4[0], height=A4[1])
    page.save()
    return path


class SizeRecorder:
    """A reader that reports one line at a fixed place in points, whatever the image size."""

    name = "recorder"

    def __init__(self):
        self.sizes = []

    def version(self):
        return "test"

    def read(self, image, languages):
        self.sizes.append(image.size)
        dpi = image.info["dpi"][0]
        return [
            OcrLine(
                "Circular No. 7 of 2026", (72 * dpi / 72, 72 * dpi / 72, 300 * dpi / 72, 90 * dpi / 72), 90.0
            )
        ]


def test_a_low_resolution_scan_is_read_at_a_higher_resolution(tmp_path):
    low, normal = _scan_at(tmp_path / "low.pdf", 100), _scan_at(tmp_path / "normal.pdf", 200)
    for path, source, rendered in ((low, 100, 300), (normal, 200, 200)):
        reader = SizeRecorder()
        page = convert(path, engines=[reader]).pages[0]
        assert abs(page.metrics["source_dpi"] - source) < 1
        assert page.metrics["render_dpi"] == rendered
        assert abs(reader.sizes[0][0] - A4[0] / 72 * rendered) < 2
        # Boxes are in points whatever the reading resolution.
        box = page.lines[0].box
        assert (round(box.x0), round(box.top), round(box.x1), round(box.bottom)) == (72, 72, 300, 90)


def test_a_resolution_records_which_readings_agreed(native_pdf):
    document = convert(native_pdf, engines=[])
    line = next(document.lines())
    line.resolution = Resolution(
        rule="crosscheck.third-reader", agreed=["ocr:two", "vlm:x"], text_from="ocr:two"
    )
    again = Document.model_validate_json(document.model_dump_json())
    assert again.schema_version == "0.7.0"
    assert next(again.lines()).resolution.text_from == "ocr:two"


def test_a_0_1_0_document_still_loads(native_pdf):
    stored = json.loads(convert(native_pdf, engines=[]).model_dump_json())
    stored["schema_version"] = "0.1.0"
    for page in stored["pages"]:
        for line in page["lines"]:
            del line["resolution"]  # 0.1.0 had no such field
    loaded = Document.model_validate(stored)
    assert loaded.schema_version == "0.7.0"
    assert json.loads(loaded.model_dump_json())["schema_version"] == "0.7.0"


def test_a_0_2_0_document_loads_with_pdf_anchors(native_pdf):
    from ragnaroq.anchors import PdfAnchor

    stored = json.loads(convert(native_pdf, engines=[]).model_dump_json())
    stored["schema_version"] = "0.2.0"
    for page in stored["pages"]:
        for line in page["lines"]:
            del line["anchor"]
    loaded = Document.model_validate(stored)
    assert loaded.schema_version == "0.7.0"
    lines = list(loaded.lines())
    assert lines
    for line in lines:
        box = line.box
        assert line.anchor == PdfAnchor(page=line.page, box=(box.x0, box.top, box.x1, box.bottom))


def test_converted_pdf_lines_carry_rounded_pdf_anchors(native_pdf):
    for line in convert(native_pdf, engines=[]).lines():
        assert line.anchor.type == "pdf" and line.anchor.page == line.page
        assert line.anchor.box == tuple(round(v, 2) for v in line.anchor.box)


def test_a_missing_model_stops_the_command_before_reading(scanned_pdf, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("ragnaroq.pipeline.PageReader", None)  # any read would fail loudly
    code = main(
        [
            "convert",
            str(scanned_pdf),
            "--out",
            str(tmp_path / "out"),
            "--third-reader",
            "--vlm-models",
            str(tmp_path / "none"),
        ]
    )
    assert code == 1 and "--vlm-download" in json.loads(capsys.readouterr().err)["error"]


def test_a_model_folder_that_cannot_be_read_is_a_plain_error(scanned_pdf, tmp_path, capsys, monkeypatch):
    def unreadable(self):
        raise PermissionError(13, "Permission denied", str(tmp_path / "models"))

    monkeypatch.setattr("ragnaroq.ocr.paddle_vl.PaddleOcrVl.prepare", unreadable)
    code = main(["convert", str(scanned_pdf), "--out", str(tmp_path / "out"), "--third-reader"])
    assert code == 1 and "Permission denied" in json.loads(capsys.readouterr().err)["error"]


# ---- metadata.json beside document.json, and --strategy

GENERATED = Path(__file__).parents[1] / "references" / "chunking" / "generated"
NOTICE = GENERATED / "notice.pdf"
GENERATED_FILES = [
    "contract.docx", "deck.pptx", "essay.md", "faq.docx", "manual.html", "rates.xlsx", "records.json",
    "table.json",
]  # fmt: skip


STRATEGY_NAMES = [
    "single", "question-answer", "numbered-paragraphs", "sections", "table-rows", "slides", "records",
    "sentences",
]  # fmt: skip


def run_convert(path, out, *extra):
    code = main(["convert", str(path), "--out", str(out), "--ocr", "none", "--trust-native", *extra])
    return code


def test_convert_writes_metadata_with_its_chunking_choice(tmp_path):
    from ragnaroq.semantic.model import DocumentMetadata

    out = tmp_path / "out"
    assert run_convert(NOTICE, out) in (0, 2)
    assert {p.name for p in out.iterdir()} == {
        "document.json",
        "document.md",
        "chunks.jsonl",
        "metadata.json",
    }
    text = (out / "metadata.json").read_text(encoding="utf8")
    meta = DocumentMetadata.model_validate_json(text)
    assert meta.chunking is not None and meta.chunking.chosen_by == "rules"
    assert text == meta.model_dump_json(indent=2)
    chunks = [json.loads(row) for row in (out / "chunks.jsonl").read_text(encoding="utf8").splitlines()]
    assert {c["metadata"]["strategy"] for c in chunks} == {meta.chunking.strategy}


def test_strategy_overrides_the_rules(tmp_path):
    from ragnaroq.semantic.model import DocumentMetadata

    out = tmp_path / "out"
    assert run_convert(NOTICE, out, "--strategy", "sentences") in (0, 2)
    meta = DocumentMetadata.model_validate_json((out / "metadata.json").read_text(encoding="utf8"))
    assert meta.chunking.chosen_by == "override" and meta.chunking.strategy == "sentences"
    chunks = [json.loads(row) for row in (out / "chunks.jsonl").read_text(encoding="utf8").splitlines()]
    assert chunks and {c["metadata"]["strategy"] for c in chunks} == {"sentences"}


def test_the_plan_reason_of_strategy_names_the_option_not_a_pattern(tmp_path):
    from ragnaroq.semantic.model import DocumentMetadata

    out = tmp_path / "out"
    assert run_convert(NOTICE, out, "--strategy", "sentences") in (0, 2)
    meta = DocumentMetadata.model_validate_json((out / "metadata.json").read_text(encoding="utf8"))
    assert meta.chunking.reasons == ["override: --strategy sentences"]


@pytest.mark.parametrize("name", STRATEGY_NAMES)
def test_strategy_accepts_each_of_the_eight_names(name, tmp_path):
    out = tmp_path / "out"
    assert run_convert(NOTICE, out, "--strategy", name) in (0, 2)
    assert {p.name for p in out.iterdir()} == {
        "document.json",
        "document.md",
        "chunks.jsonl",
        "metadata.json",
    }


def test_strategy_rejects_an_unknown_name_and_help_names_the_four_files(tmp_path, capsys):
    with pytest.raises(SystemExit) as stop:
        run_convert(NOTICE, tmp_path / "out", "--strategy", "magic")
    assert stop.value.code == 2
    error = capsys.readouterr().err
    assert "invalid choice: 'magic'" in error and "--strategy" in error
    assert not (tmp_path / "out").exists()
    with pytest.raises(SystemExit):
        main(["--help"])
    shown = " ".join(capsys.readouterr().out.split())
    assert "metadata.json" in shown and "three files" not in shown


@pytest.mark.parametrize("command", ["convert", "index", "status", "search", "serve", "evaluate"])
def test_the_help_of_a_command_names_no_option_that_it_does_not_take(command, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "1000")
    with pytest.raises(SystemExit):
        main([command, "--help"])
    options = capsys.readouterr().out.split("\noptions:\n")[1]
    taken = re.findall(r"--[a-z-]+", " ".join(re.findall(r"^  (-.*?)(?:  |$)", options, re.M)))
    options = options.replace("(ragnaroq index FOLDER --embed)", "")  # of another command, as that says
    assert set(re.findall(r"--[a-z]+[a-z-]*", options)) <= set(taken)


def test_headers_and_footers_can_be_kept_in_the_chunks(tmp_path):
    """Whatever is left out of the chunks stays in document.json, and one option keeps it in both."""
    (tmp_path / "rules.pdf").write_bytes(cases.running_headers())
    texts = {}
    for name, options in (("left out", []), ("kept", ["--keep-furniture"])):
        assert run_convert(tmp_path / "rules.pdf", tmp_path / name, *options) in (0, 2)
        chunks = (tmp_path / name / "chunks.jsonl").read_text(encoding="utf8")
        document = json.loads((tmp_path / name / "document.json").read_text(encoding="utf8"))
        texts[name] = {line["text"] for page in document["pages"] for line in page["lines"]}
        left = [line for page in document["pages"] for line in page["lines"] if line["excluded"]]
        assert bool(left) is (name == "left out")
        assert ("Harbour Rules 2026" in chunks) is (name == "kept")
    assert texts["left out"] == texts["kept"]


def test_the_same_file_twice_gives_byte_identical_outputs(tmp_path):
    for name in ("a", "b"):
        assert run_convert(NOTICE, tmp_path / name) in (0, 2)
    for name in ("metadata.json", "chunks.jsonl"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_metadata_json_validates_against_the_published_schema(tmp_path):
    out = tmp_path / "out"
    run_convert(NOTICE, out)
    schema = Path(__file__).parents[1] / "schemas" / "metadata.schema.json"
    from ragnaroq.semantic.model import DocumentMetadata

    assert json.loads(schema.read_text()) == DocumentMetadata.model_json_schema()
    document = json.loads((out / "metadata.json").read_text(encoding="utf8"))
    assert set(document) <= set(DocumentMetadata.model_json_schema()["properties"])
    DocumentMetadata.model_validate(document)


def test_write_cuts_the_chunks_by_the_choice_it_records(tmp_path):
    from ragnaroq.semantic.model import DocumentMetadata
    from ragnaroq.semantic.overrides import Override

    document = convert(NOTICE, engines=[])
    files = write(document, tmp_path / "o", Config(), override=Override("*", "sentences", max_chars=300))
    meta = DocumentMetadata.model_validate_json(files["metadata"].read_text(encoding="utf8"))
    assert set(files) == {"document", "markdown", "chunks", "metadata"}
    assert meta.chunking.chosen_by == "override" and meta.chunking.parameters["max_chars"] == 300
    rows = [json.loads(r) for r in files["chunks"].read_text(encoding="utf8").splitlines()]
    assert {r["metadata"]["strategy"] for r in rows} == {"sentences"}


def test_write_names_the_chunks_by_the_path_it_is_given(tmp_path):
    document = convert(NOTICE, engines=[])
    files = write(document, tmp_path / "x", path="sub/notice.pdf")
    rows = [json.loads(r) for r in files["chunks"].read_text(encoding="utf8").splitlines()]
    assert {r["metadata"]["path"] for r in rows} == {"sub/notice.pdf"}
    assert json.loads(files["metadata"].read_text())["path"] == "sub/notice.pdf"


@pytest.mark.parametrize("name", GENERATED_FILES)
def test_convert_writes_metadata_for_every_format(name, tmp_path):
    from ragnaroq.semantic.model import DocumentMetadata

    out = tmp_path / "out"
    assert run_convert(GENERATED / name, out) in (0, 2)
    meta = DocumentMetadata.model_validate_json((out / "metadata.json").read_text(encoding="utf8"))
    document = Document.model_validate_json((out / "document.json").read_text(encoding="utf8"))
    assert document.source.filename == name and meta.chunking is not None
    rows = [json.loads(r) for r in (out / "chunks.jsonl").read_text(encoding="utf8").splitlines()]
    assert rows and {r["metadata"]["strategy"] for r in rows} == {meta.chunking.strategy}


def test_convert_still_refuses_what_it_cannot_read(tmp_path):
    odd = tmp_path / "odd.bin"
    odd.write_bytes(b"\x00\x01\x02 not a format")
    assert main(["convert", str(odd), "--out", str(tmp_path / "out")]) == 1


def test_a_corrupt_office_file_gets_the_readers_refusal_not_a_pdf_error(tmp_path, capsys):
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"PK\x03\x04junk")
    assert main(["convert", str(bad), "--out", str(tmp_path / "out")]) == 1
    error = json.loads(capsys.readouterr().err)["error"]
    assert "not a PDF" not in error and "bad.docx" in error


def test_convert_to_an_existing_file_says_so_and_exits_1(tmp_path, capsys):
    taken = tmp_path / "taken"
    taken.write_text("hi", encoding="utf8")
    assert run_convert(GENERATED / "essay.md", taken) == 1
    error = json.loads(capsys.readouterr().err)["error"]
    assert "taken" in error and taken.read_text(encoding="utf8") == "hi"


@pytest.mark.parametrize(
    "value", ["0", "-5", "199", "4001", "abc", "300.5", " 300", "1_000", "٣٠٠", "+300", "300.0", "300 ", ""]
)
def test_chunk_chars_outside_200_to_4000_is_refused_before_a_file_is_read(value, tmp_path, capsys):
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as stop:
        run_convert(GENERATED / "essay.md", out, "--chunk-chars", value)
    assert stop.value.code == 2
    error = capsys.readouterr().err
    assert "--chunk-chars" in error and "200" in error and "4000" in error
    assert "must be a whole number from 200 to 4000" in error
    assert not out.exists()
    with pytest.raises(SystemExit):
        main(["index", str(tmp_path), "--chunk-chars", value])
    assert not (tmp_path / ".ragnaroq").exists()


@pytest.mark.parametrize("value", ["200", "4000"])
def test_chunk_chars_takes_the_ends_of_its_range(value, tmp_path):
    from ragnaroq.cli import _chunk_chars

    assert _chunk_chars(value) == int(value)
    assert run_convert(GENERATED / "essay.md", tmp_path / "o", "--chunk-chars", value) == 0
    chunks = [json.loads(line) for line in (tmp_path / "o" / "chunks.jsonl").read_text().splitlines()]
    assert chunks and max(len(chunk["text"]) for chunk in chunks) <= int(value)


def test_the_library_refuses_a_chunk_size_below_one(native_pdf):
    for size in (0, -5):
        with pytest.raises(ValueError, match="chunk_chars"):
            to_chunks(convert(native_pdf, config=TRUSTING, engines=[]), replace(TRUSTING, chunk_chars=size))


def test_a_file_of_no_supported_format_names_every_extension_it_reads(tmp_path, capsys):
    odd = tmp_path / "notes.txt"
    odd.write_text("plain words", encoding="utf8")
    assert main(["convert", str(odd), "--out", str(tmp_path / "out")]) == 1
    error = json.loads(capsys.readouterr().err)["error"]
    for extension in (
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
    ):
        assert f"{extension}" in error.replace(",", " ").replace(".", " ").split()


def test_a_file_of_no_supported_format_names_the_formats(tmp_path, capsys):
    odd = tmp_path / "notes.txt"
    odd.write_text("plain words", encoding="utf8")
    assert main(["convert", str(odd), "--out", str(tmp_path / "out")]) == 1
    error = json.loads(capsys.readouterr().err)["error"]
    assert "pdf" in error and "docx" in error and "csv" in error


def test_a_non_pdf_file_is_read_in_the_worker_within_the_file_timeout(tmp_path, capsys):
    big = tmp_path / "big.json"  # a small file can be read before this process looks at the clock again
    big.write_text(json.dumps([{"id": i, "note": "word " * 20} for i in range(40_000)]), encoding="utf8")
    code = main(["convert", str(big), "--out", str(tmp_path / "o"), "--file-timeout", "0.05"])
    assert code == 1
    error = json.loads(capsys.readouterr().err)["error"]
    assert "took longer than" in error and "stopped" in error
    assert not (tmp_path / "o").exists()


def test_a_non_pdf_file_stopped_for_memory_is_an_error(tmp_path, capsys):
    # The limit caps the worker's address space, which is already over 1 MB when it starts: a small
    # file may or may not be read from memory the worker already holds (it was, without bytecode
    # caches). A file of several MB cannot fit whatever the heap holds, so the outcome is fixed.
    big = tmp_path / "big.json"
    big.write_text(json.dumps([{"id": i, "note": "word " * 20} for i in range(40_000)]), encoding="utf8")
    assert big.stat().st_size > 4_000_000
    code = main(["convert", str(big), "--out", str(tmp_path / "o"), "--page-memory-mb", "1"])
    assert code == 1
    # the worker's own traceback may come first on stderr; the CLI's answer is its last line
    assert "error" in json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert not (tmp_path / "o" / "chunks.jsonl").exists()


def test_a_file_worker_that_runs_out_of_memory_receiving_a_request_answers_without_a_traceback(monkeypatch):
    from ragnaroq import isolation

    sent = []
    steps = iter([Config(), MemoryError])

    def receive(stream):
        step = next(steps)
        if step is MemoryError:
            raise MemoryError
        return step

    monkeypatch.setattr(isolation, "_receive", receive)
    monkeypatch.setattr(isolation, "_limit_memory", lambda mb: None)
    monkeypatch.setattr(isolation, "_send", lambda stream, message: sent.append(message))
    isolation._answer_files(None, None)  # returns, with no exception for the worker to print
    assert sent[0] == ("ready", None)
    assert sent[1][0] == "budget" and sent[1][1][0] == "file.memory"


def test_no_isolation_reads_a_non_pdf_file_in_this_process(tmp_path):
    out = tmp_path / "o"
    assert run_convert(GENERATED / "records.json", out, "--no-isolation", "--file-timeout", "0.001") in (0, 2)
    assert (out / "metadata.json").exists()


def test_the_ocr_engines_are_not_built_for_a_file_that_is_not_a_pdf(tmp_path, monkeypatch):
    import ragnaroq.cli as cli

    def forbidden(*args, **kwargs):
        raise AssertionError("engines were built")

    monkeypatch.setattr(cli, "available", forbidden)
    code = main(["convert", str(GENERATED / "essay.md"), "--out", str(tmp_path / "o"), "--trust-native"])
    assert code in (0, 2)


def test_min_chars_default_is_at_most_half_of_a_small_max_chars(tmp_path):
    from ragnaroq.semantic.model import DocumentMetadata

    out = tmp_path / "o"
    assert run_convert(NOTICE, out, "--chunk-chars", "200", "--strategy", "sentences") in (0, 2)
    meta = DocumentMetadata.model_validate_json((out / "metadata.json").read_text(encoding="utf8"))
    assert meta.chunking.parameters["max_chars"] == 200 and meta.chunking.parameters["min_chars"] == 100
    out = tmp_path / "p"
    run_convert(NOTICE, out, "--chunk-chars", "400", "--strategy", "sentences")
    meta = DocumentMetadata.model_validate_json((out / "metadata.json").read_text(encoding="utf8"))
    assert meta.chunking.parameters["min_chars"] == 200
