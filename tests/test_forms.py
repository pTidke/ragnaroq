"""The values typed into the fields of a PDF form: which are read, what they say and where they stand."""

import io
import shutil
import time
from dataclasses import replace

import pdf_cases as cases
import pytest
from conftest import FakeEngine, echo_engine

from ragnaroq import Config, convert, policy
from ragnaroq.config import Policy
from ragnaroq.export.chunks import to_chunks
from ragnaroq.export.markdown import to_markdown
from ragnaroq.model import Box, Document, Line

TRUST = replace(Config(), policy=Policy(accept_native_without_crosscheck=True))
HIDDEN, NO_VIEW = 2, 32  # flags of an annotation (PDF 32000-1, table 165)
LABEL = "The register of the harbour office"  # a page with fewer than 20 characters is taken for a scan
MULTILINE, PASSWORD, RADIO, BUTTON, COMB = 1 << 12, 1 << 13, 1 << 15, 1 << 16, 1 << 24  # flags of a field


def read(pdf: bytes, *engines, config: Config = TRUST) -> Document:
    """The document, of which each page was read, and each line has the id and the order of its place."""
    document = convert(pdf, config=config, engines=list(engines))
    for page in document.pages:
        assert page.kind != "failed", page.flags
        places = [(f"p{page.number}-l{order + 1}", order) for order in range(len(page.lines))]
        assert [(line.id, line.order) for line in page.lines] == places
    return document


def body(document: Document) -> list[str]:
    return [line.text for line in document.lines()]


def values(document: Document) -> list[Line]:
    return [line for line in document.lines() if line.source == "pdf-form"]


def typed(*fields: dict, **more) -> list[str]:
    """What is read of `fields` on a page of one label."""
    return [line.text for line in values(read(cases.with_fields(cases.labels(LABEL), fields, **more)))]


def flags(document: Document) -> dict[str, str]:
    found = [*document.flags, *(flag for page in document.pages for flag in page.flags)]
    return {flag.rule: flag.message for flag in found}


class Camera(FakeEngine):
    """An engine that keeps the pages it is given, and reads the lines it was made with."""

    def __init__(self, *lines):
        super().__init__("camera", lines)
        self.images = []

    def read(self, image, languages):
        self.images.append(image.copy())
        return super().read(image, languages)


def ink(image, box: Box, dpi: int = 200) -> bool:
    """Whether anything dark is drawn in `box`, which is in points."""
    scale = dpi / 72
    region = image.convert("L").crop([round(v * scale) for v in (box.x0, box.top, box.x1, box.bottom)])
    return region.getextrema()[0] < 128


# ---- what a value is


def test_a_value_is_a_line_at_its_field():
    first, second, box = values(read(cases.filled_form()))
    assert (first.text, first.raw, second.text, box.text) == ("Grey Heron", "Grey Heron", "11.4", "☑")
    assert (first.box.x0, first.box.x1, first.box.bottom - first.box.top) == (200, 400, 20)
    assert first.anchor.page == 1 and first.anchor.box == (200, 69.89, 400, 89.89)
    assert {line.role for line in (first, second, box)} == {"body"}


def test_a_value_needs_no_second_reading_and_the_labels_still_do():
    lines = {line.text: line for line in read(cases.filled_form(), config=Config()).lines()}
    assert lines["Grey Heron"].status == lines["☑"].status == "accepted"
    assert [flag.rule for flag in lines["Insured"].flags] == ["crosscheck.not-run"]


def test_no_engine_reads_a_value():
    """An engine that reads other words at every line has read the labels only."""
    form = cases.filled_form()
    engine = echo_engine(read(form), 200, change=lambda text: text + "s")
    document = read(form, engine)
    assert [len(line.readings) for line in document.lines()] == [1, 0, 1, 0, 1, 0]
    assert {line.status for line in values(document)} == {"accepted"}


@pytest.mark.parametrize("text", ["31* March 2025", "45 March 2025"])
def test_the_checks_of_any_text_hold_for_a_value(text):
    (line,) = values(read(cases.with_fields(cases.labels(LABEL), [cases.text_field(text)])))
    assert line.status == "flagged" and line.flags[0].rule.startswith("date.")


def test_the_checks_for_misread_characters_are_not_run_on_a_value():
    """A code that looks misread, and a lone bar, are what was typed."""
    fields = [cases.text_field("AB12O4 | 0O"), cases.text_field("80IA", y=700)]
    assert {line.status for line in values(read(cases.with_fields(cases.labels(LABEL), fields)))} == {
        "accepted"
    }


def test_judged_again_from_the_stored_document_a_value_keeps_its_verdict():
    document = read(cases.filled_form(), config=Config())
    before = document.model_dump_json()
    policy.decide(document, Config().policy)
    assert document.model_dump_json() == before


@pytest.mark.parametrize("text", ["SECTION 8", "PART B", "Annexure"])
def test_a_value_is_never_a_heading(text):
    pdf = cases.with_fields(cases.labels(LABEL, "is kept there"), [cases.text_field(text)])
    document = read(pdf)
    assert [line.role for line in values(document)] == ["body"]
    assert document.title != text


# ---- text as a PDF writes it


@pytest.mark.parametrize(
    ("stored", "text"),
    [
        ("हरिद्वार कार्यालय", "हरिद्वार कार्यालय"),
        ("Łódź, 12 zł", "Łódź, 12 zł"),
        ("𝟙 vessel 🚢", "𝟙 vessel 🚢"),
        (b"\xef\xbb\xbf" + "Größe über 5 m".encode(), "Größe über 5 m"),
        (b"\xff\xfe" + "Größe".encode("utf-16-le"), "Größe"),
        (b"Fee \xa0 12 \x85 \x8dpaid\x8e, \x95\xf3d\x9e", "Fee € 12 – “paid”, Łódž"),
        (b"\xfe\xff\x00\x1benUS\x00\x1b" + "Heron".encode("utf-16-be"), "Heron"),
        (("\ufeff\x1ben-GB\x1b" + "Heron").encode("utf-16-be"), "Heron"),
        ("e\u0301te\u0301", "été"),
    ],
    ids=[
        "hindi",
        "polish",
        "beyond-16-bits",
        "utf-8",
        "utf-16-le",
        "pdfdoc",
        "language",
        "language-2",
        "composed",
    ],
)
def test_a_value_is_decoded_as_the_file_wrote_it(stored, text):
    assert typed(cases.text_field(stored)) == [text]


@pytest.mark.parametrize("stored", [b"Gr\x7fy", b"\xfe\xff\x00G\xd8\x00\x00y", b"Grey\x01 Heron"])
def test_what_cannot_be_decoded_is_flagged(stored):
    (line,) = values(read(cases.with_fields(cases.labels(LABEL), [cases.text_field(stored)])))
    assert "\ufffd" in line.text and [flag.rule for flag in line.flags] == ["encoding.unmapped"]


def test_a_value_can_be_a_number_a_name_or_a_stream():
    from pypdf.generic import StreamObject

    long = StreamObject()
    long.set_data(b"The vessel lay at the outer quay.")
    fields = [cases.text_field(v, y=y) for v, y in ((11.5, 700), ("/Heron", 660), (long, 620))]
    assert typed(*fields) == ["11.5", "Heron", "The vessel lay at the outer quay."]


def test_each_line_of_a_value_is_a_line():
    field = cases.text_field("12 Mill Lane\r\nHarbour Town\r\rAB1 2CD\n", height=60, y=700, Ff=MULTILINE)
    document = read(cases.with_fields(cases.labels(LABEL), [field]))
    assert [line.text for line in values(document)] == ["12 Mill Lane", "Harbour Town", "AB1 2CD"]
    assert len({line.anchor.box for line in values(document)}) == 1
    assert len({line.id for line in document.lines()}) == len({line.order for line in document.lines()}) == 4


def test_the_digits_of_a_comb_are_one_value():
    assert typed(cases.text_field("109338287", Ff=COMB, MaxLen=9)) == ["109338287"]


@pytest.mark.parametrize("empty", ["", "  \r\n ", None])
def test_an_empty_field_gives_nothing(empty):
    document = read(cases.with_fields(cases.labels(LABEL), [cases.text_field(empty)]))
    assert body(document) == [LABEL] and not flags(document)


def test_a_value_of_thousands_of_characters_is_read_whole():
    text = " ".join(f"Entry {n} names the owner and the berth of vessel {n}." for n in range(400))
    document = read(cases.with_fields(cases.labels(LABEL), [cases.text_field(text, height=300, y=400)]))
    assert [line.text for line in values(document)] == [text]
    chunks = " ".join(chunk["text"] for chunk in to_chunks(document, TRUST))
    assert all(f"berth of vessel {n}." in chunks for n in range(400))


def test_values_beyond_the_limit_of_a_page_are_left_out_and_counted():
    """The page's own text is not lost for it."""
    texts = ("Grey Heron", "x" * 250_000, "11.4")
    fields = [cases.text_field(text, y=700 - 40 * n) for n, text in enumerate(texts)]
    document = read(cases.with_fields(cases.labels(LABEL), fields))
    assert body(document) == [LABEL, "Grey Heron", "11.4"]
    assert "1 too long" in flags(document)["pdf.form-fields"]


# ---- boxes, buttons and lists


def test_a_box_is_ticked_by_the_look_it_has():
    look = {"/N": {"/Yes": {}, "/Off": {}}}
    boxes = [
        {"/AS": "/Yes", "/AP": look},
        {"/AS": "/Off", "/AP": look},
        {"/AS": "/Off", "/V": "/Yes", "/AP": look},  # what is shown counts, as in a viewer
        {"/V": "/Yes", "/AP": look},
        {"/V": "/Off", "/AP": look},
        {},
    ]
    fields = [
        {"/FT": "/Btn", "/F": 4, "/Rect": [200, y, 216, y + 16], **box}
        for y, box in zip(range(700, 400, -40), boxes, strict=False)
    ]
    assert typed(*fields) == ["☑", "☐", "☐", "☑", "☐", "☐"]


@pytest.mark.parametrize("shown", [True, False], ids=["with-looks", "from-the-value"])
def test_of_several_radio_buttons_the_chosen_one_is_ticked(shown):
    group = {"/FT": "/Btn", "/Ff": RADIO, "/T": "status", "/V": "/2"}
    fields = [
        {
            "/Parent": group,
            "/F": 4,
            "/Rect": [200, 740 - 40 * n, 216, 756 - 40 * n],
            "/AP": {"/N": {f"/{n}": {}}},
        }
        | ({"/AS": f"/{n}" if n == 2 else "/Off"} if shown else {})
        for n in range(1, 4)
    ]
    assert typed(*fields) == ["☐", "☑", "☐"]


@pytest.mark.parametrize("named", ["/AS", "/V"])
def test_the_state_of_a_box_can_have_a_name_that_is_not_utf_8(named):
    looks = {"/AP": {"/N": {"/STATE": {}, "/Off": {}}}}
    fields = [
        {"/FT": "/Btn", "/F": 4, "/Rect": [200, y, 212, y + 12], named: state, **looks}
        for y, state in ((750, "/STATE"), (700, "/Off"))
    ]
    pdf = cases.with_fields(cases.labels(LABEL), fields)
    for name in (b"Waehl", b"W\xc3\xa4hl", b"W\xe4hle"):
        assert [line.text for line in values(read(pdf.replace(b"/STATE", b"/" + name)))] == ["☑", "☐"], name


def test_a_choice_is_read_as_it_is_shown():
    """The value that is stored is often a code."""
    options = [["GB", "United Kingdom"], ["IN", "India"], ["PL", "Poland"]]
    fields = [
        cases.text_field("IN", y=700, FT="/Ch", Ff=1 << 17, Opt=options),
        cases.text_field("Norway", y=660, FT="/Ch", Ff=3 << 17, Opt=options),  # typed, not chosen
        cases.text_field(["PL", "GB"], y=600, height=40, FT="/Ch", Ff=1 << 21, Opt=options),
        cases.text_field("Poland", y=560, FT="/Ch", Opt=["India", "Poland"]),
    ]
    assert typed(*fields) == ["India", "Norway", "Poland", "United Kingdom", "Poland"]


def test_of_two_options_with_one_code_the_chosen_one_is_read():
    options = [["1", "Annual"], ["1", "Monthly"]]
    assert typed(cases.text_field("1", FT="/Ch", Opt=options, I=[1])) == ["Monthly"]


def test_a_button_that_only_does_something_gives_nothing():
    document = read(cases.with_fields(cases.labels(LABEL), [cases.text_field("Send", FT="/Btn", Ff=BUTTON)]))
    assert body(document) == [LABEL] and not flags(document)


# ---- fields and their parents


def test_a_value_can_stand_above_its_field_and_be_shown_twice():
    top = {"/T": "form", "/FT": "/Tx"}
    name = {"/T": "vessel", "/Parent": top, "/V": "Grey Heron"}
    fields = [{"/Parent": name, "/F": 4, "/Rect": [200, y, 400, y + 20]} for y in (752, 600)]
    document = read(cases.with_fields(cases.labels("Name of the vessel", "Length in metres"), fields))
    assert body(document) == ["Name of the vessel", "Grey Heron", "Length in metres", "Grey Heron"]


def test_a_field_named_twice_on_its_page_is_read_once():
    from pypdf import PdfReader, PdfWriter

    pdf = cases.with_fields(cases.labels(LABEL), [cases.text_field("Grey Heron")])
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    annotations = writer.pages[0]["/Annots"]
    annotations.append(annotations[0])  # the same object, not a copy of it
    out = io.BytesIO()
    writer.write(out)
    assert body(read(out.getvalue())) == [LABEL, "Grey Heron"]


def test_parents_that_form_a_ring_end():
    first, second = {"/FT": "/Tx"}, {"/V": "Grey Heron"}
    first["/Parent"], second["/Parent"] = second, first
    first["/Kids"], second["/Kids"] = [second], [first]
    document = read(
        cases.with_fields(
            cases.labels(LABEL), [{"/Parent": first, "/F": 4, "/Rect": [200, 752, 400, 772]}], tree=[first]
        )
    )
    assert body(document) == [LABEL, "Grey Heron"]


def test_a_damaged_field_costs_nothing_but_itself():
    good = cases.text_field("11.4", y=700)
    bad = [
        {},
        {"/FT": "/Tx", "/V": "no place"},
        {"/FT": "/Tx", "/V": "three", "/Rect": [1, 2, 3]},
        {"/FT": "/Tx", "/V": "words", "/Rect": ["a", "b", "c", "d"]},
        {"/FT": "/Tx", "/V": {"/Odd": 1}, "/Rect": [200, 600, 300, 620]},
        {"/FT": "/Ch", "/V": [["x"], None, 5], "/Opt": [[], 3, ["only"]], "/Rect": [200, 560, 300, 580]},
        {"/FT": "/Btn", "/AS": 7, "/AP": 3, "/Rect": [200, 520, 216, 536]},
        {"/FT": 9, "/V": "of no kind", "/Rect": [200, 480, 300, 500]},
        {"/FT": "/Tx", "/V": "x", "/F": "/Print", "/Ff": "none", "/Parent": 4, "/Rect": [200, 440, 300, 460]},
    ]
    document = read(cases.with_fields(cases.labels(LABEL), [*bad, good]))
    assert document.pages[0].kind == "native"
    assert body(document)[:2] == [LABEL, "11.4"]
    assert "damaged" in flags(document)["pdf.form-fields"]


@pytest.mark.timing
def test_an_object_that_names_itself_ends():
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, NameObject, NullObject

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(cases.labels(LABEL))))
    itself = writer._add_object(NullObject())
    writer._objects[itself.idnum - 1] = itself
    writer.pages[0][NameObject("/Annots")] = ArrayObject([itself, itself])
    out = io.BytesIO()
    writer.write(out)
    start = time.perf_counter()
    assert body(read(out.getvalue())) == [LABEL]
    assert time.perf_counter() - start < 20


# ---- what is not read


@pytest.mark.parametrize(
    ("field", "why"),
    [
        (cases.text_field("secret", F=HIDDEN), "1 not shown"),
        (cases.text_field("printed only", F=4 | NO_VIEW), "1 not shown"),
        (cases.text_field("off the page", x=2000), "1 not shown"),
        (cases.text_field("no size", width=0, height=0), "1 not shown"),
        (cases.text_field("hunter2", Ff=PASSWORD), "1 password"),
        (cases.text_field({"/Type": "/Sig", "/Name": "A. Porter"}, FT="/Sig"), "1 signature"),
    ],
    ids=["hidden", "no-view", "off-page", "no-size", "password", "signed"],
)
def test_a_value_that_was_not_read_is_counted_on_its_page(field, why):
    document = read(cases.with_fields(cases.labels(LABEL), [field, cases.text_field("11.4", y=700)]))
    assert body(document) == [LABEL, "11.4"]
    assert why in flags(document)["pdf.form-fields"]
    assert not document.flags and [flag.severity for flag in document.pages[0].flags] == ["review"]


def test_a_form_whose_values_were_all_read_is_not_flagged():
    unsigned = {"/FT": "/Sig", "/F": 4, "/Rect": [200, 400, 400, 440]}
    hidden = cases.text_field("", F=HIDDEN)
    document = read(cases.with_fields(cases.filled_form(), [unsigned, hidden]))
    assert not flags(document) and not policy.needs_review(document)


def test_a_value_on_no_page_is_counted_for_the_document():
    """A program that took pages out of a form can leave their values in the file."""
    gone = {"/T": "page 2", "/FT": "/Tx", "/V": "Blue Tern", "/Kids": [{"/Rect": [0, 0, 9, 9]}]}
    empty = {"/T": "page 3", "/FT": "/Tx"}
    document = read(
        cases.with_fields(cases.labels(LABEL), [cases.text_field("Grey Heron")], tree=[gone, empty])
    )
    assert body(document) == [LABEL, "Grey Heron"]
    assert [(flag.rule, "1 " in flag.message) for flag in document.flags] == [("pdf.form-fields", True)]


def test_an_xfa_form_is_flagged():
    document = read(cases.with_fields(cases.labels(LABEL), [cases.text_field("Grey Heron")], xfa=True))
    assert body(document) == [LABEL, "Grey Heron"]
    assert [(flag.rule, flag.severity) for flag in document.flags] == [("form.xfa", "review")]


# ---- a look that says something else


SHOWN = "form.shown-otherwise"


def looks_like(value, drawn, **more) -> dict:
    return cases.text_field(value, AP={"/N": cases.look(drawn)}, **more)


@pytest.mark.parametrize(
    ("stored", "drawn"), [("0.055", "5.50%"), ("1234.5", "$1,234.50"), ("Grey Heron", "Blue Tern")]
)
def test_a_value_that_is_shown_as_another_text_is_flagged(stored, drawn):
    document = read(cases.with_fields(cases.labels(LABEL), [looks_like(stored, drawn)]))
    for _ in range(2):  # and also when the stored document is judged again
        (line,) = values(document)
        assert (line.text, line.status, [flag.rule for flag in line.flags]) == (stored, "flagged", [SHOWN])
        assert f'"{drawn}"' in line.flags[0].message and policy.needs_review(document)
        document = Document.model_validate_json(document.model_dump_json())
        policy.decide(document, TRUST.policy)


@pytest.mark.parametrize(
    ("stored", "drawn"),
    [
        ("Grey Heron", "Grey  Heron"),
        ("1234.50", "$1,234.50"),
        ("Grey\rHeron", "Grey Heron"),
        ("11.4", ""),
        ("11.4", "--"),
    ],
)
def test_a_look_that_says_the_same_or_nothing_is_not_flagged(stored, drawn):
    document = read(cases.with_fields(cases.labels(LABEL), [looks_like(stored, drawn)]))
    assert {line.status for line in values(document)} == {"accepted"}


def test_a_look_that_cannot_be_read_is_not_flagged():
    unknown = cases.look(
        "Blue Tern", font={"/Type": "/Font", "/Subtype": "/Type0", "/Encoding": "/Identity-H"}
    )
    fields = [
        cases.text_field("Grey Heron", AP={"/N": unknown}),
        cases.text_field("11.4", y=700, AP={"/N": {}}),
        cases.text_field("yes", y=650, AP="/None"),
    ]
    document = read(cases.with_fields(cases.labels(LABEL), fields))
    assert [line.status for line in values(document)] == ["accepted"] * 3


def test_a_look_that_the_viewer_draws_again_says_nothing():
    fields = [looks_like("0.055", "5.50%")]
    document = read(cases.with_fields(cases.labels(LABEL), fields, drawn_again=True))
    assert [line.status for line in values(document)] == ["accepted"]


# ---- places


def test_a_value_below_its_label_follows_it():
    fields = [
        cases.text_field("Grey Heron", x=56, y=736, height=16),
        cases.text_field("11.4", x=56, y=696, height=16),
    ]
    document = read(cases.with_fields(cases.labels("Name of the vessel", "Length in metres"), fields))
    assert body(document) == ["Name of the vessel", "Grey Heron", "Length in metres", "11.4"]


def test_a_box_before_its_label_stands_before_it():
    def tick(y: float, state: str) -> dict:
        return {"/FT": "/Btn", "/F": 4, "/AS": state, "/Rect": [40, y - 2, 50, y + 8]}

    fields = [tick(740, "/Off"), tick(720, "/Yes"), tick(700, "/Off")]
    page = cases.labels("Filing status", "Single", "Married", "Widowed", step=20)
    document = read(cases.with_fields(page, fields))
    assert body(document) == ["Filing status", "☐", "Single", "☑", "Married", "☐", "Widowed"]


def test_fields_side_by_side_are_read_from_left_to_right():
    """Their tops need not be at the same height to a point."""
    fields = [
        cases.text_field("third", x=400, y=753, width=80),
        cases.text_field("first", x=200, y=751, width=80),
        cases.text_field("second", x=300, y=752, width=80),
        cases.text_field("below", x=200, y=728, width=80),
    ]
    document = read(cases.with_fields(cases.labels(LABEL), fields))
    assert body(document) == [LABEL, "first", "second", "third", "below"]


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize(
    "margins", [(0, 0, 0, 0), (60, 60, 60, 60), (20, 90, 50, 140)], ids=["whole", "cropped", "unevenly"]
)
def test_a_value_has_its_box_where_the_page_shows_it(rotation, margins):
    import pypdfium2

    pdf = cases.typed_page(rotation, margins)
    page = read(pdf).pages[0]
    (line,) = page.lines
    drawing = pypdfium2.PdfDocument(pdf)
    drawing.init_forms()
    image = drawing[0].render(scale=200 / 72).to_pil().convert("L")
    assert image.size == pytest.approx((page.width * 200 / 72, page.height * 200 / 72), abs=2)
    x0, top, x1, bottom = (value * 72 / 200 for value in image.point(lambda v: 255 * (v < 128)).getbbox())
    assert line.box.x0 - 1 <= x0 and line.box.top - 1 <= top and x1 <= line.box.x1 + 1
    assert bottom <= line.box.bottom + 1
    size = round(line.box.x1 - line.box.x0), round(line.box.bottom - line.box.top)
    assert size == ((120, 24) if rotation % 180 == 0 else (24, 120))


def at(
    text: str, x0: float, top: float, width: float = 150, source: str = "native", height: float = 10
) -> Line:
    box = Box(x0=x0, top=top, x1=x0 + width, bottom=top + height)
    return Line(id="", page=1, order=0, box=box, raw=text, text=text, source=source)


def value(text: str, x0: float, top: float, width: float = 60, height: float = 14) -> Line:
    return at(text, x0, top, width, "pdf-form", height)


def woven(lines: list[Line], fields: list[Line]) -> list[str]:
    from ragnaroq import forms

    found = forms.woven(lines, fields, 1, [])
    assert [line.order for line in found] == list(range(len(found)))
    assert [line.id for line in found] == [f"p1-l{n}" for n in range(1, len(found) + 1)]
    return [line.text for line in found]


def two_columns() -> list[Line]:
    """The lines of two columns under a title, read one column after the other."""
    left = [at(f"left {n}", 56, 100 + 20 * n) for n in range(5)]
    right = [at(f"right {n}", 310, 95 + 20 * n) for n in range(5)]
    return [at("title", 56, 60, 400), *left, *right, at("foot", 56, 220, 400)]


@pytest.mark.parametrize(
    ("field", "before"),
    [
        (value("v", 310, 126), "right 1"),  # under a line of the right column, beside one of the left
        (value("v", 56, 111, height=8), "left 0"),
        (value("v", 480, 154), "right 3"),  # to the right of its label
        (value("v", 240, 139), "left 2"),  # nearer to the right column, but behind a label of the left
        (value("v", 56, 206), "left 4"),
        (value("v", 310, 200), "right 4"),
        (value("v", 56, 236), "foot"),
        (value("v", 56, 20), None),
    ],
)
def test_a_value_stands_in_its_own_column(field, before):
    found = woven(two_columns(), [field])
    assert (found[found.index("v") - 1] if found[0] != "v" else None) == before
    assert [text for text in found if text != "v"] == [line.text for line in two_columns()]


def test_a_value_in_a_tall_field_follows_the_words_beside_it():
    lines = [
        at("Remarks", 56, 100),
        at("(go on overleaf", 56, 114),
        at("if needed)", 56, 128),
        at("Date", 56, 190),
    ]
    assert woven(lines, [value("all is well", 220, 98, 200, 80)])[3:] == ["all is well", "Date"]


def test_a_tall_mark_does_not_part_a_value_from_its_line():
    """A brace over two lines is read before the second of them, and its middle is lower than theirs."""
    lines = [
        at("c Resident", 43, 171),
        at("}", 213, 178, 6, height=28),
        at("d Dependent", 43, 183, 400),
        at("e", 43, 205),
    ]
    assert woven(lines, [value("☑", 52, 182, 8, 8)]) == ["c Resident", "}", "d Dependent", "☑", "e"]


@pytest.mark.timing
@pytest.mark.parametrize("kind", ["one column", "a column for each line", "lines at one height"])
def test_a_page_of_very_many_lines_and_values_takes_no_time(kind):
    count = 6000
    tops = {
        "one column": [2.0 * n for n in range(count)],
        "a column for each line": [12.0 * (count - n) for n in range(count)],
    }
    heights = tops.get(kind, [100.0] * count)
    lines = [at(str(n), 56 + n % 7, top) for n, top in enumerate(heights)]
    fields = [value("v", 300, 2.0 * n, height=400) for n in range(count)]
    start = time.perf_counter()
    assert len(woven(lines, fields)) == 2 * count
    assert time.perf_counter() - start < 5


# ---- a field between the words of a line

QUESTIONS = [
    (56, 760, "Is the vessel insured?"),
    (190, 760, "Yes"),
    (240, 760, "No"),
    (56, 720, "Length in metres"),
    (240, 720, "Fee in kroner"),
]


def tick(x: float, y: float, state: str) -> dict:
    return {"/FT": "/Btn", "/F": 4, "/AS": state, "/Rect": [x, y - 2, x + 10, y + 8]}


def entry(text: str, x: float, y: float, width: float = 60) -> dict:
    return cases.text_field(text, x=x, y=y - 4, width=width, height=16)


ANSWERS = [tick(175, 760, "/Off"), tick(225, 760, "/Yes"), entry("11.4", 150, 720), entry("1,250", 320, 720)]


def test_a_line_is_divided_at_the_fields_between_its_words():
    """One that is not would leave it open which of the answers is ticked."""
    document = read(cases.with_fields(cases.words_at(*QUESTIONS), ANSWERS))
    assert body(document) == [
        *("Is the vessel insured?", "☐", "Yes", "☑", "No"),
        *("Length in metres", "11.4", "Fee in kroner", "1,250"),
    ]
    assert not flags(document)
    (chunk,) = to_chunks(document, TRUST)
    assert "Is the vessel insured? ☐ Yes ☑ No" in chunk["text"]
    assert "Length in metres 11.4 Fee in kroner 1,250" in chunk["text"]


def test_the_parts_of_a_line_lose_nothing_of_it():
    page = cases.words_at(*QUESTIONS)
    whole = read(page).pages[0].lines[0]
    document = read(cases.with_fields(page, ANSWERS[:2]))
    parts = [line for line in document.lines() if line.source == "native"][:3]
    assert " ".join(part.raw for part in parts) == whole.raw == "Is the vessel insured? Yes No"
    assert {(part.box.top, part.box.bottom) for part in parts} == {(whole.box.top, whole.box.bottom)}
    assert [round(part.box.x0) for part in parts] == [56, 190, 240]
    assert (parts[0].box.x0, parts[-1].box.x1) == (whole.box.x0, whole.box.x1)
    for part in parts:
        assert part.anchor.box == tuple(
            round(v, 2) for v in (part.box.x0, part.box.top, part.box.x1, part.box.bottom)
        )
        assert (part.font_size, part.bold, part.role) == (whole.font_size, whole.bold, "body")
    assert [line.id for line in document.lines()] == [f"p1-l{n}" for n in range(1, 7)]


@pytest.mark.parametrize("up", [-6, -3, 0, 2, 3])
@pytest.mark.parametrize("size", [8, 10, 12])
def test_a_box_that_stands_higher_or_lower_than_its_words_is_beside_them(up, size):
    def box(x: float, y: float, state: str) -> dict:
        return tick(x, y, state) | {"/Rect": [x, y, x + size, y + size]}

    rows = [(700, "Insured?"), (670, "Smoker?")]
    words = [word for y, text in rows for word in ((72, y, text), (130, y, "Yes"), (190, y, "No"))]
    fields = [box(x, y + up, state) for y, _ in rows for x, state in ((152, "/Yes"), (208, "/Off"))]
    document = read(cases.with_fields(cases.words_at((72, 760, LABEL), *words), fields))
    rows = [[f"{text} Yes", "☑", "No", "☐"] for _, text in rows]
    assert body(document) == [LABEL, *rows[0], *rows[1]]


def test_a_value_in_a_row_that_reaches_into_the_next_line_stays_with_its_own():
    lines = [at("Last name", 90, 100, 60), at("If more", 40, 117, 30), at("than four", 40, 127, 30)]
    assert woven(lines, [value("Heron", 90, 111, height=10.2)])[:2] == ["Last name", "Heron"]


NAMES = (72, 700, "First name"), (222, 700, "Middle name"), (372, 700, "Last name")


def under(*texts: str, y: float = 680) -> list[dict]:
    return [cases.text_field(text, x, y, 140, 16) for x, text in zip((72, 222, 372), texts, strict=True)]


@pytest.mark.parametrize(
    ("typed_in", "lines"),
    [
        (("Anna", "Maria", "Schmidt"), "First name|Anna|Middle name|Maria|Last name|Schmidt"),
        (("Anna", "", "Schmidt"), "First name|Anna|Middle name Last name|Schmidt"),
        (("", "Maria", ""), "First name Middle name|Maria|Last name"),
        (("", "", "Schmidt"), "First name Middle name Last name|Schmidt"),
    ],
)
def test_a_value_under_a_row_of_labels_follows_its_own(typed_in, lines):
    page = cases.words_at((72, 740, LABEL), *NAMES, (72, 640, "Please send it back in time."))
    document = read(cases.with_fields(page, under(*typed_in)))
    assert body(document) == [LABEL, *lines.split("|"), "Please send it back in time."]
    parts = [line for line in document.lines() if "name" in line.text]
    assert all(line.anchor.box[0] == round(line.box.x0, 2) for line in parts)


def test_values_that_have_not_one_label_each_follow_the_line():
    running = (72, 700, "The keeper of the harbour writes the names of all the owners here")
    two_rows = [*under("Anna", "", "Schmidt"), *under("Ben", "", "Porter", y=660)]
    wide = [cases.text_field("Anna Schmidt", 72, 680, 400, 16)]
    far = under("Anna", "", "Schmidt", y=600)
    for words, fields in (
        ([running], under("Anna", "", "Schmidt")),
        (NAMES, two_rows),
        (NAMES, wide),
        (NAMES, far),
    ):
        read_lines = body(read(cases.with_fields(cases.words_at(*words), fields)))
        assert read_lines[0] == " ".join(text for _, _, text in words)
    # The box is beside its own label, in the next line.
    choice = tick(76, 684, "/Yes"), tick(226, 684, "/Off")
    page = cases.words_at(*NAMES, (90, 684, "Single"), (240, 684, "Married"))
    assert body(read(cases.with_fields(page, choice)))[-4:] == ["☑", "Single", "☐", "Married"]


def test_labels_that_are_lines_of_their_own_have_their_values_too():
    """As OCR reads them, and when a page is put together again."""
    lines = [at("First name", 72, 100, 50), at("Middle name", 222, 101, 60), at("Last name", 372, 100, 50)]
    fields = [value("Anna", 72, 113), value("Schmidt", 372, 113)]
    assert woven(lines, fields) == ["First name", "Anna", "Middle name", "Last name", "Schmidt"]


def test_a_reading_of_a_row_of_labels_is_divided_as_the_row_is():
    engine = Camera(("First name Middle name Last name", scale(72, 132, 420, 144)))
    document = read(cases.with_fields(cases.words_at(*NAMES), under("Anna", "", "Schmidt")), engine)
    assert row_of(document) == [
        ("First name", "First name", "accepted"),
        ("Middle name Last name", "Middle name Last name", "accepted"),
    ]


def test_a_hint_that_is_printed_in_a_field_stands_before_its_value():
    words = [
        (56, 760, "Date of the survey"),
        (166, 760, "MM"),
        (196, 760, "DD"),
        (226, 760, "YYYY of this report"),
    ]
    fields = [entry("05", 160, 760, 24), entry("31", 190, 760, 24), entry("2026", 220, 760, 32)]
    document = read(cases.with_fields(cases.words_at(*words), fields))
    assert body(document) == ["Date of the survey MM", "05", "DD", "31", "YYYY", "2026", "of this report"]


def test_the_label_beside_a_box_is_not_a_heading():
    """As one it would begin the next chunk, and leave its box behind in the one before."""
    page = cases.words_at((80, 700, "Corrected"), (56, 660, LABEL), font="Helvetica-Bold")
    assert [line.role for line in read(page).lines()] == ["heading", "heading"]
    document = read(cases.with_fields(page, [tick(64, 700, "/Yes")]))
    assert [(line.text, line.role) for line in document.lines()][:2] == [("☑", "body"), ("Corrected", "body")]
    assert "☑ Corrected" in " ".join(to_chunks(document, TRUST)[0]["text"].split())


def test_a_brace_over_two_lines_does_not_move_a_box_from_its_label():
    """It makes the first line reach down to the second, and so its middle is not that of its words."""
    words = [
        (56, 706, "Check only"),
        (130, 706, "Head of household"),
        (56, 690, "one box."),
        (130, 690, "Widow"),
    ]
    fields = [tick(118, 706, "/Yes"), tick(118, 690, "/Off")]
    page = cases.with_fields(cases.words_at(*words, brace=(230, 694)), fields)
    texts = [line.text for line in read(page).lines()]
    assert " ".join(texts) == "Check only ☑ Head of household } one box. ☐ Widow"


def test_the_parts_of_a_line_are_not_headings():
    page = cases.words_at(*QUESTIONS, font="Helvetica-Bold")
    assert {line.role for line in read(page).lines()} == {"heading"}
    parts = read(cases.with_fields(page, ANSWERS[:2])).pages[0].lines[:5]
    assert [part.text for part in parts] == ["Is the vessel insured?", "☐", "Yes", "☑", "No"]
    assert {part.role for part in parts} == {"body"}


def test_a_line_is_divided_between_its_letters_as_they_are_written():
    """A character that is a ligature stands for several letters, and a letter with an accent can be two."""
    from ragnaroq import forms

    def found(text: str, chars: list[tuple[float, float]]) -> dict:
        return {"text": text, "chars": [{"x0": x0, "x1": x1} for x0, x1 in chars]}

    first = [(56, 62), (56, 62), (62, 68), (68, 74)]  # "fi" is one character
    second = [(100, 106), (106, 112), (106, 112), (112, 118)]
    lines, field = [at("file cafe\u0301", 56, 100, 62)], value("v", 80, 98, 15)
    letters = found("file cafe\u0301", [*first, *second, (118, 118)])
    parts = forms.woven(lines, [field], 1, [], [forms.Found(forms.words(letters, 0), lines[0].box, [])])
    assert [part.text for part in parts] == ["file", "v", "caf\u00e9"]
    assert (parts[0].box.x1, parts[2].box.x0) == (74, 100)
    # Not divided where it is unknown where the letters stand.
    unlike, said, lines = found("file cafe\u0301", first), [], [at("file cafe\u0301", 56, 100, 62)]
    parts = forms.woven(lines, [field], 1, said, [forms.Found(forms.words(unlike, 0), lines[0].box, [])])
    assert [part.text for part in parts] == ["file cafe\u0301", "v"] and said[0].rule == "form.inside-line"


def test_values_between_the_words_of_a_scanned_line_follow_it_together():
    """OCR does not say where the words of a line stand, so the line cannot be divided."""
    from ragnaroq import forms

    said = []
    lines = [at("Single Married Widowed", 56, 100, 200), at("Name of the vessel", 56, 140)]
    fields = [
        value("☐", 44, 99, 10),
        value("☐", 200, 99, 10),
        value("☑", 100, 99, 10),
        value("Heron", 220, 138),
    ]
    found = forms.woven(lines, fields, 1, said)
    assert [line.text for line in found][1:] == ["☐", "☑", "☐", "Name of the vessel", "Heron"]
    assert "2 form values" in said[0].message and said[0].rule == "form.inside-line"


def test_a_value_beside_its_own_scanned_label_stays_there():
    """The next line has a field between its words, and stands at the same height."""
    lines = [at("Name", 56, 100, 40), at("Address     Post code", 250, 100, 250)]
    fields = [value("Heron", 110, 98), value("Quay 7", 310, 98), value("0150", 510, 98)]
    assert woven(lines, fields) == ["Name", "Heron", "Address     Post code", "Quay 7", "0150"]


def test_lines_of_two_columns_are_not_parts_of_one():
    """A value that stands far below the first says nothing of the line at its height in the next column."""
    from ragnaroq import forms

    below = [at("Name", 56, 100, 40), value("Heron", 56, 142), at("Address", 310, 100, 60)]
    beside = [at("Name", 56, 100, 40), value("Heron", 110, 98), at("Address", 310, 100, 60)]
    assert forms.parts(below) == [] and [[p.text for p in row] for row in forms.parts(beside)] == [
        ["Name", "Address"]
    ]


def test_values_find_their_places_between_the_parts_again():
    """A page whose other lines are read by OCR is put together once more."""
    from ragnaroq import forms

    page = read(cases.with_fields(cases.words_at(*QUESTIONS), ANSWERS)).pages[0]
    kept = [line for line in page.lines if line.source == "native"]
    said = []
    again = forms.woven(kept, [line for line in page.lines if line.source == "pdf-form"], 1, said)
    assert [line.text for line in again] == [line.text for line in page.lines] and not said


def row_of(document: Document) -> list[tuple[str, str, str]]:
    return [
        (line.text, line.readings[0].text, line.status)
        for line in document.lines()
        if line.source == "native"
    ]


def test_a_reading_of_a_divided_line_is_divided_as_the_line_is():
    """An engine reads the row as one line. Each part is checked against its own words."""
    row = "Length in metres Fee in 8 kroner"
    engine = Camera(
        ("Is the vessel insured? Yes No", scale(56, 72, 252, 84)), (row, scale(56, 112, 302, 124))
    )
    document = read(cases.with_fields(cases.words_at(*QUESTIONS), ANSWERS), engine)
    assert row_of(document) == [
        ("Is the vessel insured?", "Is the vessel insured?", "accepted"),
        ("Yes", "Yes", "accepted"),
        ("No", "No", "accepted"),
        ("Length in metres", "Length in metres", "accepted"),
        ("Fee in kroner", "Fee in 8 kroner", "flagged"),
    ]
    assert not any(line.readings for line in values(document))


def test_a_reading_in_parts_goes_to_the_parts():
    engine = Camera(
        ("No", scale(240, 72, 252, 84)),
        ("Is the vessel insured?", scale(56, 72, 155, 84)),
        ("Yes [", scale(190, 72, 215, 84)),
    )
    document = read(cases.with_fields(cases.words_at(*QUESTIONS[:3]), ANSWERS[:2]), engine)
    assert [read for _, read, _ in row_of(document)] == ["Is the vessel insured?", "Yes [", "No"]


@pytest.mark.timing
def test_a_very_long_reading_is_not_divided():
    """To divide it would take too long. Its parts are then not confirmed, so they go to a person."""
    engine = Camera(("Is the vessel insured? " + "a b " * 50_000, scale(56, 72, 252, 84)))
    start = time.perf_counter()
    document = read(cases.with_fields(cases.words_at(*QUESTIONS[:3]), ANSWERS[:2]), engine)
    assert {status for _, _, status in row_of(document)} == {"flagged"}
    assert time.perf_counter() - start < 60


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_ocr_confirms_the_parts_of_a_line_with_printed_boxes():
    from ragnaroq.ocr.tesseract import TesseractCli

    page = cases.words_at(*QUESTIONS, outlines=[(175, 758, 10), (225, 758, 10)])
    document = read(cases.with_fields(page, ANSWERS), TesseractCli())
    assert {(line.text, line.status) for line in document.lines()} == {
        *((text, "accepted") for _, _, text in QUESTIONS),
        *((text, "accepted") for text in ("☐", "☑", "11.4", "1,250")),
    }


# ---- tables


ROWS = [["Vessel", "Length", "Fee"], ["Grey Heron", "", "1,250"], ["Blue Tern", "8.2 m", ""]]


def in_cell(text: str, column: int, row: int, shift: float = 0) -> dict:
    return cases.text_field(text, 60 + 110 * column + shift, 742 - 20 * row, 100 - shift, 16)


def cells(document: Document) -> dict[tuple[int, int], str]:
    (table,) = document.pages[0].tables
    return {(cell.row, cell.column): cell.text for cell in table.cells if cell.text}


def test_a_value_in_a_table_stands_in_its_cell():
    document = read(cases.table_form(ROWS, [in_cell("11.4 m", 1, 1), in_cell("940", 2, 2)]))
    assert cells(document)[1, 1] == "11.4 m" and cells(document)[2, 2] == "940"
    first, second = values(document)
    assert first.role == second.role == "table" and first.table_id == document.pages[0].tables[0].id
    assert [flag.rule for flag in first.flags] == ["table.member"]
    chunk = to_chunks(document, TRUST)[0]
    assert (
        "| Grey Heron | 11.4 m | 1,250 |" in chunk["text"] and "| Blue Tern | 8.2 m | 940 |" in chunk["text"]
    )
    assert "pdf-form" in chunk["metadata"]["sources"]


def test_a_value_follows_the_words_of_its_cell():
    document = read(
        cases.table_form(
            [["Vessel and owner", "Fee in euros"], ["Name:", ""]], [in_cell("Grey Heron", 0, 1, shift=40)]
        )
    )
    assert cells(document)[1, 0].split() == ["Name:", "Grey", "Heron"]


def test_values_stand_between_the_words_of_their_cell():
    rows = [["Question", "Answer"], ["Is it insured?", "      Yes            No"]]
    boxes = [{**tick(174, 727, "/Off")}, {**tick(219, 727, "/Yes")}]
    document = read(cases.table_form(rows, boxes))
    assert cells(document)[1, 1] == "☐ Yes ☑ No"
    assert "| Is it insured? | ☐ Yes ☑ No |" in to_chunks(document, TRUST)[0]["text"]


def test_a_value_of_several_lines_keeps_them_in_its_cell():
    rows = [["Remarks", "Fee in euros"], ["Seen:", ""]]
    field = in_cell("the hull\nthe mast", 0, 1, shift=40) | {"/Ff": MULTILINE}
    assert cells(read(cases.table_form(rows, [field])))[1, 0] == "Seen: the hull\nthe mast"


def test_a_value_in_a_cell_that_spans_others_stands_in_it():
    rows = [["Vessel", "Length", "Fee"], ["", "", "1,250"], ["Blue Tern", "8.2 m", "940"]]
    document = read(cases.table_form(rows, [in_cell("Grey Heron", 1, 1)], spans=[((0, 1), (1, 1))]))
    assert cells(document)[1, 0] == "Grey Heron" and (1, 1) not in cells(document)


def test_a_value_where_a_table_has_no_cell_stands_in_its_row_and_column():
    """Where a line of the grid is missing, pdfplumber finds no cell."""
    from ragnaroq import forms
    from ragnaroq.model import Cell, Table

    def box(row: int, column: int) -> Box:
        return Box(x0=100 * column, top=20 * row, x1=100 * (column + 1), bottom=20 * (row + 1))

    found = [
        Cell(
            row=row,
            column=column,
            text=f"{row}{column}",
            box=None if (row, column) == (1, 1) else box(row, column),
        )
        for row in range(3)
        for column in range(3)
    ]
    found[4].text = None
    table = Table(id="p1-t1", page=1, box=Box(x0=0, top=0, x1=300, bottom=60), rows=3, columns=3, cells=found)
    line = value("typed", 110, 23)
    forms.into_cells([(line, [])], [table], forms._Characters([], (0, 0)))
    assert [cell.text for cell in table.cells] == ["00", "01", "02", "10", "typed", "12", "20", "21", "22"]
    assert (line.role, line.table_id) == ("table", "p1-t1")


def ruled(x0: float, y0: float, x1: float, y1: float, columns: list[float], rows: list[float]) -> list[tuple]:
    """The lines of a grid, with its inner lines at `columns` and `rows`."""
    across = [(x0, y, x1, y) for y in (y0, *rows, y1)]
    return [*across, *((x, y0, x, y1) for x in (x0, *columns, x1))]


def test_the_words_beside_a_value_are_in_its_table_where_a_border_is_missing():
    """pdfplumber finds no cell there, and a table is shown by its cells."""
    words = [(62, 746, "Question"), (182, 746, "Answer"), (62, 726, "Is it insured?"), (202, 726, "Yes")]
    rules = [
        *((56, 760, 300, 760), (56, 740, 300, 740), (56, 720, 176, 720)),
        *((56, 720, 56, 760), (176, 720, 176, 760), (300, 740, 300, 760)),
    ]
    document = read(cases.with_fields(cases.words_at(*words, rules=rules), [tick(186, 726, "/Yes")]))
    assert cells(document) == {
        (0, 0): "Question",
        (0, 1): "Answer",
        (1, 0): "Is it insured?",
        (1, 1): "☑ Yes",
    }


def test_words_beyond_the_last_cell_of_a_row_stay_with_the_values_there():
    words = [
        (62, 746, "Vessel"),
        (182, 746, "Kind"),
        (62, 726, "Heron"),
        (202, 726, "Sail"),
        (262, 726, "Steam"),
    ]
    rules = [
        *((56, 760, 300, 760), (56, 740, 300, 740), (56, 720, 236, 720)),
        *((56, 720, 56, 760), (176, 720, 176, 760), (236, 720, 236, 740), (300, 740, 300, 760)),
    ]
    boxes = [tick(186, 726, "/Off"), tick(246, 726, "/Yes")]
    found = cells(read(cases.with_fields(cases.words_at(*words, rules=rules), boxes)))
    assert " ".join(found[row] for row in sorted(found)) == "Vessel Kind Heron ☐ Sail ☑ Steam"


def test_words_in_no_cell_are_not_cut_where_a_column_of_another_row_begins():
    """The lower row has a border only at its left. A label there begins in one column and ends in the next, and
    the box of the last one stands before the column that its label is in."""
    words = [(62, 746, "Vessel"), (142, 746, "Kind"), (212, 746, "Built"), (62, 726, "Heron")]
    words += [(162, 726, "Sailing vessels"), (272, 726, "Steam")]
    rules = [
        *((56, 760, 320, 760), (56, 740, 320, 740), (56, 720, 136, 720)),
        *((56, 720, 56, 760), (136, 720, 136, 760), (264, 740, 264, 760), (320, 740, 320, 760)),
        (206, 740, 206, 760),
    ]
    boxes = [tick(146, 726, "/Off"), tick(256, 726, "/Yes")]
    found = cells(read(cases.with_fields(cases.words_at(*words, rules=rules), boxes)))
    assert {place: text for place, text in found.items() if place[0] == 1} == {
        (1, 0): "Heron",
        (1, 1): "☐ Sailing vessels",
        (1, 3): "☑ Steam",
    }


def test_labels_side_by_side_in_a_gap_are_not_read_across():
    """As one text they would say "Full-time ☑ Disabled student and in care"."""
    words = [(62, 746, "Name"), (142, 746, "Studies"), (232, 746, "Health"), (62, 726, "A. Heron")]
    words += [
        (162, 726, "Full-time"),
        (162, 714, "student"),
        (252, 726, "Disabled"),
        (252, 714, "and in care"),
    ]
    rules = [
        *((56, 760, 320, 760), (56, 740, 320, 740), (56, 706, 136, 706)),
        *((56, 706, 56, 760), (136, 706, 136, 760), (226, 740, 226, 760), (320, 740, 320, 760)),
    ]
    boxes = [tick(146, 726, "/Off"), tick(236, 726, "/Yes")]
    found = cells(read(cases.with_fields(cases.words_at(*words, rules=rules), boxes)))
    assert (found[1, 1], found[1, 2]) == ("☐ Full-time\nstudent", "☑ Disabled\nand in care")


def test_words_far_apart_in_one_text_go_to_their_own_cells():
    """Spaces lead from the first to the last, as in a page that was written with a typewriter."""
    row = "Is it insured?" + 30 * " " + "Yes"
    words = [(62, 746, "Question"), (182, 746, "Answer"), (62, 726, row)]
    rules = [
        *((56, 760, 300, 760), (56, 740, 300, 740), (56, 720, 176, 720)),
        *((56, 720, 56, 760), (176, 720, 176, 760), (300, 740, 300, 760)),
    ]
    found = cells(read(cases.with_fields(cases.words_at(*words, rules=rules), [tick(188, 726, "/Yes")])))
    assert (found[1, 0], found[1, 1]) == ("Is it insured?", "☑ Yes")


def test_a_mark_stays_beside_its_label_in_a_cell_that_holds_smaller_ones():
    """pdfplumber gives the words of the small cell to the large one too."""
    words = [(62, 746, "Kind of vessel"), (82, 726, "Sail"), (142, 726, "Steam"), (246, 726, "1i")]
    words += [(62, 706, "Where it was built")]
    words += [(312, 746, "1a"), (312, 726, "1b"), (312, 706, "1c")]
    rules = [*ruled(56, 700, 300, 760, [], []), *ruled(240, 720, 300, 740, [], [])]
    rules += ruled(300, 700, 340, 760, [], [740, 720])
    boxes = [tick(66, 726, "/Off"), tick(126, 726, "/Yes")]
    found = cells(read(cases.with_fields(cases.words_at(*words, rules=rules), boxes)))
    assert found[0, 0] == "Kind of vessel\n☐ Sail ☑ Steam 1i\nWhere it was built"


def test_a_value_in_a_printed_box_stands_between_the_words_around_it():
    """The box is an empty cell inside the cell with the words, for pdfplumber."""
    words = [(62, 746, "Kind of vessel"), (182, 726, "Tonnage"), (62, 706, "Where it was built")]
    words += [(312, 746, "1a"), (312, 726, "1b"), (312, 706, "1c")]
    rules = [*ruled(56, 700, 300, 760, [], []), *ruled(240, 720, 300, 740, [], [])]
    rules += ruled(300, 700, 340, 760, [], [740, 720])
    found = cells(read(cases.with_fields(cases.words_at(*words, rules=rules), [entry("417", 244, 726, 50)])))
    assert found[0, 0] == "Kind of vessel\nTonnage 417\nWhere it was built"
    assert "417" not in [text for place, text in found.items() if place != (0, 0)]


def test_words_that_run_on_over_the_border_of_their_cell_stay_whole():
    """No cell begins behind that border, and the end of the words was in none."""
    words = [(62, 746, "Vessel"), (182, 746, "Kind"), (242, 746, "Built"), (62, 726, "Heron")]
    words += [(200, 726, "Steam-driven vessel")]
    rules = [
        *((56, 760, 320, 760), (56, 740, 320, 740), (56, 720, 236, 720)),
        *((56, 720, 56, 760), (176, 720, 176, 760), (236, 720, 236, 760), (320, 740, 320, 760)),
    ]
    found = cells(read(cases.with_fields(cases.words_at(*words, rules=rules), [tick(186, 726, "/Yes")])))
    assert {place: text for place, text in found.items() if place[0] == 1} == {
        (1, 0): "Heron",
        (1, 1): "☑ Steam-driven vessel",
    }


def test_a_box_whose_label_runs_out_of_the_table_stands_beside_it_in_the_text():
    """The label is text, since its middle is outside the table, and its box is in none of the cells."""
    words = [(62, 746, "Name"), (182, 746, "Relationship"), (62, 726, "A. Heron"), (200, 726, "Parent")]
    words += [(286, 726, "Court-appointed guardian")]
    rules = [
        *((56, 760, 300, 760), (56, 740, 300, 740), (56, 720, 176, 720)),
        *((56, 720, 56, 760), (176, 720, 176, 760), (300, 740, 300, 760)),
    ]
    boxes = [tick(186, 726, "/Off"), tick(272, 726, "/Yes")]
    document = read(cases.with_fields(cases.words_at(*words, rules=rules), boxes))
    assert cells(document)[1, 1] == "☐ Parent"
    assert [(line.text, line.role) for line in document.lines()][-3:] == [
        ("Parent", "table"),
        ("☑", "body"),
        ("Court-appointed guardian", "body"),
    ]


def test_the_words_of_a_table_line_are_all_in_its_cells():
    """A label in the margin is part of the line beside it, and the table's with it. It was in no cell."""
    words = [
        (16, 726, "Refund"),
        (62, 746, "Amount"),
        (182, 746, "Kind"),
        (62, 726, "417 barrels of herring"),
        (202, 726, "Savings"),
    ]
    rules = ruled(56, 720, 300, 760, [176], [740])
    document = read(cases.with_fields(cases.words_at(*words, rules=rules), [tick(186, 726, "/Yes")]))
    assert {line.role for line in document.lines()} == {"table"}
    assert cells(document)[1, 0] == "Refund 417 barrels of herring" and cells(document)[1, 1] == "☑ Savings"


def test_a_line_beside_a_table_is_not_shown_twice():
    """Its end stands in a gap of the table, but the line is text."""
    words = [(62, 746, "Name"), (182, 746, "Age"), (62, 726, "A. Heron"), (202, 726, "Of age")]
    words += [(286, 710, "Those who are not of age are named by their guardian")]
    rules = [
        *((56, 760, 300, 760), (56, 740, 300, 740), (56, 720, 176, 720), (56, 700, 176, 700)),
        *((56, 700, 56, 760), (176, 700, 176, 760), (300, 740, 300, 760)),
    ]
    document = read(cases.with_fields(cases.words_at(*words, rules=rules), [tick(186, 726, "/Yes")]))
    text = " ".join(
        chunk["text"] for chunk in to_chunks(document, TRUST) if chunk["metadata"]["kind"] == "text"
    )
    assert cells(document)[1, 1] == "☑ Of age"
    assert "Those who are" in text and (2, 1) not in cells(document)


def test_blank_characters_in_no_cell_change_nothing():
    words = [(62, 746, "Vessel"), (182, 746, "Kind"), (62, 726, "Heron"), (202, 726, " "), (62, 706, LABEL)]
    rules = [
        *((56, 760, 300, 760), (56, 740, 300, 740), (56, 720, 176, 720)),
        *((56, 720, 56, 760), (176, 720, 176, 760), (300, 740, 300, 760)),
    ]
    page = cases.with_fields(cases.words_at(*words, rules=rules), [entry("II", 100, 726)])
    document = read(page)
    assert document.pages[0].kind == "native"
    assert cells(document) == {(0, 0): "Vessel", (0, 1): "Kind", (1, 0): "Heron II"}


def test_a_box_outside_a_table_stands_beside_its_label_in_it():
    """The border runs between the two. The box after it belongs to the words that are nearer to it."""
    words = [
        (62, 746, "Kind"),
        (182, 746, "Number"),
        (62, 726, "Corporation"),
        (182, 726, "41759"),
        (16, 706, "Here"),
    ]
    rules = ruled(58, 700, 300, 760, [176], [740, 720])
    boxes = [tick(46, 726, "/Yes"), tick(38, 706, "/Off")]
    document = read(cases.with_fields(cases.words_at(*words, rules=rules), boxes))
    assert cells(document)[1, 0] == "☑ Corporation"
    assert [(line.text, line.role) for line in values(document)] == [("☑", "table"), ("☐", "body")]


def test_a_box_between_the_words_of_a_line_stays_there_beside_a_table():
    """The end of the line stands in the box of a table, but the line does not."""
    words = [(56, 706, "Was the company founded in this country?"), (430, 706, "Yes"), (480, 706, "No")]
    grid = [(336, 746, "Number"), (436, 746, "Members"), (336, 726, "17"), (436, 726, "240")]
    page = cases.words_at(*words, *grid, rules=ruled(330, 700, 520, 760, [425], [740, 720]))
    document = read(cases.with_fields(page, [tick(415, 706, "/Off"), tick(465, 706, "/Yes")]))
    assert "Was the company founded in this country? ☐ Yes ☑ No" in to_chunks(document, TRUST)[0]["text"]


def test_a_number_in_printed_boxes_follows_its_label():
    """One ruled row without a word is no table, but the boxes for the digits of a field."""
    words = [(56, 760, "The number of the vessel"), (300, 760, "and of its owner"), (56, 720, LABEL)]
    rules = [rule for x in (190, 400) for rule in ruled(x, 756, x + 60, 772, [x + 15, x + 30, x + 45], [])]
    fields = [entry("0417", 190, 760), entry("2296", 400, 760)]
    document = read(cases.with_fields(cases.words_at(*words, rules=rules), fields))
    assert {line.role for line in document.lines()} == {"body"}
    chunks = [chunk["text"] for chunk in to_chunks(document, TRUST)]
    assert "The number of the vessel 0417 and of its owner 2296" in chunks[0] and len(chunks) == 1


def test_the_words_of_a_divided_line_that_stand_outside_the_table_are_text():
    """The middle of the line stands in the table, so all of it was the table's, and these words in no chunk."""
    words = [(62, 746, "Date of birth"), (182, 746, "Country"), (62, 726, "3 May"), (182, 726, "Norway")]
    outside = [(330, 746, "Male"), (330, 726, "Female")]
    page = cases.words_at(*words, *outside, rules=ruled(56, 720, 300, 760, [176], [740]))
    document = read(cases.with_fields(page, [tick(316, 746, "/Off"), tick(316, 726, "/Yes")]))
    assert [(line.text, line.role) for line in document.lines()][-2:] == [("☑", "body"), ("Female", "body")]
    text = " ".join(to_chunks(document, TRUST)[0]["text"].split())
    assert "| 3 May | Norway |" in text and "☐ Male" in text and "☑ Female" in text


# ---- the page as it is drawn, and scans


def test_the_page_is_drawn_without_the_values_that_were_read():
    """pdfplumber draws the fields of a form with the page. An engine would read them beside their labels, which
    the text layer does not have, and each such label would go to a person."""
    camera = Camera()
    signature = {"/FT": "/Sig", "/F": 4, "/Rect": [200, 600, 400, 640]}
    document = read(cases.with_fields(cases.filled_form(), [signature]), camera)
    (image,) = camera.images
    assert [ink(image, line.box) for line in document.lines()] == [True, False] * 3


def with_password(page) -> None:
    page.acroForm.textfield(
        name="secret", value="hunter2", x=200, y=700, width=200, height=20, fieldFlags="password"
    )


def test_a_field_that_was_not_read_is_drawn_as_before_but_no_password():
    """The file can hold a look for a password that shows it in clear text."""
    from reportlab.pdfgen import canvas

    for secret_alone in (True, False):
        out = io.BytesIO()
        page = canvas.Canvas(out, invariant=1)
        page.drawString(56, 760, "Name of the vessel")
        if not secret_alone:
            page.acroForm.textfield(name="vessel", value="Grey Heron", x=200, y=752, width=200, height=20)
        with_password(page)
        page.save()
        look = cases.look("Signed by A. Porter")
        signed = {
            "/FT": "/Sig",
            "/T": "signed",
            "/V": {},
            "/F": 4,
            "/Rect": [200, 600, 400, 620],
            "/AP": {"/N": look},
        }
        camera, top = Camera(), page._pagesize[1]
        document = read(cases.with_fields(out.getvalue(), [signed]), camera)
        (image,) = camera.images
        assert not ink(image, Box(x0=200, top=top - 772, x1=400, bottom=top - 752))
        assert not ink(image, Box(x0=198, top=top - 722, x1=402, bottom=top - 698))
        assert ink(image, Box(x0=200, top=top - 620, x1=400, bottom=top - 600))
        assert "1 password, 1 signature" in flags(document)["pdf.form-fields"]


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_a_password_on_a_scan_is_not_read():
    from reportlab.lib.pagesizes import A4

    from ragnaroq.ocr.tesseract import TesseractCli

    scan = cases.scan_image(("Name of the vessel", "Length in metres", "Secret word"), font_size=20)

    def draw(page):
        page.drawImage(cases._reader(scan), 0, 0, *A4)
        with_password(page)

    document = read(cases._made(draw), TesseractCli())
    assert "Secret word" in body(document) and "hunter" not in document.model_dump_json()


def test_the_printed_outline_of_a_box_is_left_out_for_ocr():
    """An engine reads it as a letter or a bracket, beside the words it belongs to."""
    camera, square = Camera(), Box(x0=170, top=842 - 713, x1=190, bottom=842 - 693)
    page = cases.words_at((56, 760, LABEL), outlines=[(175, 698, 10)])
    read(page, camera)
    read(cases.with_fields(page, [tick(175, 700, "/Off")]), camera)
    assert [ink(image, square) for image in camera.images] == [True, False]


def test_a_box_that_lies_over_its_label_does_not_hide_it_from_ocr():
    """Some programs make the whole row a box to tick, so that a click anywhere in it counts."""
    camera = Camera()
    wide = {"/FT": "/Btn", "/F": 4, "/AS": "/Yes", "/Rect": [50, 690, 300, 716]}
    page = cases.words_at((56, 760, LABEL), (70, 700, "The vessel is insured"))
    document = read(cases.with_fields(page, [wide]), camera)
    assert all(ink(camera.images[0], line.box) for line in document.lines() if line.source == "native")


def test_a_box_that_stands_on_a_picture_is_drawn():
    """The mark of a pen can be in it: a form that was filled in by hand, scanned, and made a form again."""
    camera = Camera()
    page = cases.scanned_form(marked=True)
    document = read(page, camera)
    box = values(document)[-1]
    assert box.text == "☐" and ink(camera.images[0], box.box)
    assert [flag.rule for flag in box.flags] == ["form.empty-on-scan"] and policy.needs_review(document)


def test_an_empty_box_is_accepted_where_nothing_can_be_drawn_in_it():
    document = read(cases.with_fields(cases.labels(LABEL), [tick(175, 700, "/Off")]))
    assert [(line.text, line.status) for line in values(document)] == [("☐", "accepted")]


def test_a_page_with_no_value_is_drawn_as_pdfplumber_draws_it(native_pdf):
    import pdfplumber

    camera = Camera()
    read(native_pdf.read_bytes(), camera)
    with pdfplumber.open(native_pdf) as pdf:
        drawn = pdf.pages[0].to_image(resolution=200, antialias=True).original.convert("RGB")
    assert camera.images[0].tobytes() == drawn.tobytes()


def scale(*box: float) -> tuple[float, ...]:
    return tuple(v * 200 / 72 for v in box)


def test_a_scanned_form_keeps_its_values_beside_the_labels_that_ocr_reads():
    engine = Camera(
        ("Name of the vessel", scale(72, 80, 240, 100)),
        ("Length in metres", scale(72, 112, 240, 132)),
        ("Insured", scale(72, 144, 150, 164)),
    )
    document = read(cases.scanned_form(), engine)
    page = document.pages[0]
    assert page.kind == "scanned"
    assert body(document) == ["Name of the vessel", "Grey Heron", "Length in metres", "11.4", "Insured", "☑"]
    assert [line.id for line in page.lines] == [f"p1-l{n}" for n in range(1, 7)]
    assert {line.status for line in values(document)} == {"accepted"}
    assert not any(ink(engine.images[0], line.box) for line in values(document))


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_a_scanned_form_is_read_with_nothing_twice():
    from ragnaroq.ocr.tesseract import TesseractCli

    document = read(cases.scanned_form(), TesseractCli())
    assert body(document) == ["Name of the vessel", "Grey Heron", "Length in metres", "11.4", "Insured", "☑"]


def test_a_scanned_form_with_no_engine_keeps_its_values_and_says_what_was_not_read():
    document = read(cases.scanned_form())
    assert body(document) == ["Grey Heron", "11.4", "☑"]
    assert "ocr.unavailable" in flags(document) and policy.needs_review(document)
    assert "no text for pages: 1" in to_markdown(document)


def test_ocr_that_reads_nothing_on_a_scanned_form_is_still_reported():
    document = read(cases.scanned_form(), Camera())
    assert body(document) == ["Grey Heron", "11.4", "☑"]
    assert "ocr.no-text" in flags(document) and "no text for pages: 1" in to_markdown(document)


def test_values_do_not_make_a_scan_a_page_of_text():
    """The page has a picture, and more typed characters than a page of text needs."""
    long = cases.text_field("The owner lives at the outer quay, beside the crane.", y=600)
    document = read(cases.with_fields(cases.scanned_form(), [long]))
    assert document.pages[0].kind == "scanned"
    assert document.pages[0].metrics["native_characters"] == 0


def test_values_on_an_empty_page_are_read():
    document = read(cases.typed_page())
    assert body(document) == ["Grey Heron"] and document.pages[0].kind == "native"


def test_a_page_of_values_alone_is_not_unchecked():
    assert policy.unchecked_pages(read(cases.typed_page())) == 0
    assert policy.unchecked_pages(read(cases.filled_form())) == 1


# ---- everything after the reader


def test_the_chunks_and_what_is_found_in_them_hold_the_values():
    fields = [cases.text_field("12 March 2026"), cases.text_field("EUR 1,250.00", y=712)]
    pdf = cases.with_fields(cases.labels("Agreement dated", "Total amount due"), fields)
    document = read(pdf)
    chunks = to_chunks(document, TRUST)
    text = " ".join(chunk["text"] for chunk in chunks)
    assert "Agreement dated 12 March 2026" in text and "Total amount due EUR 1,250.00" in text
    from ragnaroq.semantic.describe import describe

    meta = describe(document)
    assert "2026-03-12" in meta.model_dump_json() and "1250" in meta.model_dump_json().replace(",", "")


def test_the_height_of_the_fields_does_not_move_the_paragraphs_of_the_text():
    """Four lines of text at 16 points, and a column of fields three times as high as a line."""
    texts = ("The register is open", "to the public on", "the first day of", "every month.")
    plain = cases.labels(*texts, step=20)
    fields = [cases.text_field(f"value {n}", x=400, y=500 - 40 * n, height=36) for n in range(8)]
    alone = [line.paragraph for line in read(plain).lines()]
    assert [line.paragraph for line in read(cases.with_fields(plain, fields)).lines()][:4] == alone
