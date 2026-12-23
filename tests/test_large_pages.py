"""Pages with more pixels than `Config.max_render_pixels`: drawn smaller, down to `min_render_dpi`, and never a
reason to lose the text a page carries. How they read with Tesseract is in test_pdf_layout.py."""

import io
from dataclasses import replace
from types import SimpleNamespace

import pdf_cases as cases
import pytest
from conftest import FakeEngine, FakeLineReader

from ragnaroq import Config, Policy, convert, isolation, native
from ragnaroq.policy import needs_review

A3 = (841.89, 1190.55)
LIMIT = Config().max_render_pixels


def sheet(width, height):
    return SimpleNamespace(width=width, height=height)


def pixels(page, dpi):
    return page.width * dpi / 72 * page.height * dpi / 72


def rules(page) -> dict[str, str]:
    return {flag.rule: flag.severity for flag in page.flags}


class Blind(FakeEngine):
    """An engine that reads nothing, and counts the pages it was shown and how they were drawn."""

    def __init__(self):
        super().__init__("blind", [])
        self.drawn = []

    def read(self, image, languages):
        self.drawn.append((image.info["dpi"][0], image.width * image.height))
        return []


# ---- the resolution


@pytest.mark.parametrize(
    ("size", "dpi"),
    [
        ((595.28, 841.89), 200),  # A4
        ((612, 1008), 300),  # Legal
        (A3, 200),
        (A3, 300),
        ((792, 1224), 300),  # tabloid
        ((2383.94, 3370.39), 200),  # A0
        ((14_400, 14_400), 300),
        ((14_400, 3), 300),
        ((14_400, 14_400), 72),
    ],
)
def test_the_largest_resolution_that_fits_is_used(size, dpi):
    page = sheet(*size)
    found = native.fitting_dpi(page, dpi, LIMIT)
    assert isinstance(found, int) and pixels(page, found) <= LIMIT
    assert found == dpi or (found < dpi and pixels(page, found + 1) > LIMIT)


def test_a_page_that_fits_exactly_is_not_drawn_smaller():
    page = sheet(720, 720)
    assert native.fitting_dpi(page, 400, 4000 * 4000) == 400
    assert native.fitting_dpi(page, 400, 4000 * 4000 - 1) == 399


def test_a_page_of_any_size_has_an_answer():
    assert native.fitting_dpi(sheet(1e6, 1e6), 200, LIMIT) == 0
    assert native.fitting_dpi(sheet(1e200, 1e200), 200, LIMIT) == 0


# ---- a page with a text layer


def test_a_page_drawn_smaller_says_at_what_resolution():
    engine = Blind()
    page = convert(cases.a0_page(), engines=[engine]).pages[0]
    ((dpi, size),) = engine.drawn
    assert dpi == page.metrics["render_dpi"] == 101 and size <= LIMIT * 1.001
    (flag,) = page.flags
    assert (flag.rule, flag.severity) == ("render.reduced", "review")
    assert "101 dots an inch" in flag.message and "200" in flag.message
    assert "33.1 × 46.8 inches" in flag.message and "16,000,000" in flag.message


def test_the_text_of_a_page_too_large_to_draw_is_judged_as_text_nothing_confirms():
    engine = Blind()
    for trusted, status in ((False, "flagged"), (True, "accepted")):
        config = Config(policy=Policy(accept_native_without_crosscheck=trusted))
        document = convert(cases.huge_page("text"), config=config, engines=[engine])
        (page,) = document.pages
        assert page.kind == "native" and rules(page) == {"render.too-large": "review"}
        assert "render_dpi" not in page.metrics and engine.drawn == []
        assert [line.text for line in page.lines] == [*cases.LEFT]
        assert {line.status for line in page.lines} == {status}
        assert [[flag.rule for flag in line.flags] for line in page.lines] == (
            [[] if trusted else ["crosscheck.not-run"]] * len(cases.LEFT)
        )
        assert needs_review(document) is not trusted


def test_a_page_that_no_engine_reads_is_not_too_large():
    """The same as before for `--ocr none`: nothing had to be drawn."""
    for pdf in (cases.a0_page(), cases.huge_page("text")):
        (page,) = convert(pdf, engines=[]).pages
        assert page.kind == "native" and page.flags == []


def test_the_floor_decides_whether_a_page_is_drawn():
    for floor, rule in ((101, "render.reduced"), (102, "render.too-large")):
        (page,) = convert(cases.a0_page(), config=Config(min_render_dpi=floor), engines=[Blind()]).pages
        assert set(rules(page)) == {rule}
    # It is a floor for pages that must be drawn smaller, not for what `--dpi` asks for.
    engine = Blind()
    (page,) = convert(cases.a0_page(), config=Config(dpi=80), engines=[engine]).pages
    assert page.flags == [] and engine.drawn[0][0] == 80
    (page,) = convert(cases.huge_page("text"), config=Config(dpi=80), engines=[engine]).pages
    assert "Even at 80 dots an inch" in page.flags[0].message


# ---- a scan


def test_a_scan_too_large_to_draw_is_a_page_that_failed():
    """As any other scan of which nothing was read. Its kind is what `pages_failed` counts."""
    for side in (14_400, 1_000_000):  # the second has too many pixels even at one dot an inch
        document = convert(cases.huge_page("scan", side), engines=[Blind()])
        (page,) = document.pages
        assert page.kind == "failed" and page.lines == []
        assert rules(page) == {"render.too-large": "blocking"} and needs_review(document)
        assert (document.summary["pages_failed"], document.summary["pages_scanned"]) == (1, 0)


def test_a_blank_page_of_any_size_is_blank():
    (page,) = convert(cases.huge_page("blank"), engines=[Blind()]).pages
    assert page.kind == "blank" and page.flags == []


# ---- the third reader


def test_the_third_reader_never_reads_a_page_drawn_smaller():
    """Its rule was measured on lines drawn at 300 dots an inch: a page that is too large for that keeps its
    disputed lines for a person, and says why."""
    box = (300, 300, 1500, 360)
    engines = [FakeEngine("one", [("The due date is 31st July 2026.", box)])]
    engines += [FakeEngine("two", [("The due date is 31st July 2028.", box)])]
    reader = FakeLineReader(["The due date is 31st July 2026."])
    document = convert(cases.a3_scan(200), engines=engines, third_reader=reader)
    (page,) = document.pages
    assert reader.crops == [] and [line.status for line in page.lines] == ["flagged"]
    (flag,) = page.flags
    assert flag.rule == "third-reader.unread"
    assert "could not be redrawn" in flag.message and "at 300 dots an inch" in flag.message


# ---- a page that fails says why


def broken(*args, **kwargs):
    raise ValueError("no font at 0x7f3a5c0021d0\n in  resources\x1b[31m " + "x" * 500)


WHY = "ValueError while reading: no font at 0x… in resources�[31m xxx"


def test_a_failed_page_says_why(monkeypatch):
    monkeypatch.setattr(native, "read_page", broken)
    pdf = cases.a0_page()
    (page,) = convert(pdf, config=Config(isolate_pages=False), engines=[]).pages
    (flag,) = page.flags
    assert page.kind == "failed" and flag.rule == "page.failed"
    assert flag.message.startswith(WHY) and len(flag.message) < 260
    # What the worker answers, which is a process of its own, where nothing here is patched.
    requests, replies = io.BytesIO(), io.BytesIO()
    for message in ((pdf, replace(Config(), page_memory_mb=0)), (1, False), None):
        isolation._send(requests, message)
    requests.seek(0)
    isolation._answer(requests, replies)
    replies.seek(0)
    assert isolation._receive(replies) == ("ready", 1)
    assert isolation._receive(replies) == ("error", flag.message)


def test_a_page_that_failed_by_an_error_without_words_names_it(monkeypatch):
    def read(*_):
        raise KeyError

    monkeypatch.setattr(isolation.PageReader, "read", read)
    (page,) = convert(cases.a0_page(), engines=[]).pages
    assert [flag.message for flag in page.flags] == ["KeyError while reading"]


def test_a_page_an_engine_fails_on_says_why():
    class Broken(FakeEngine):
        def read(self, image, languages):
            raise RuntimeError("Tesseract failed: no data for eng")

    (page,) = convert(cases.a3_scan(200), engines=[Broken("one", [])]).pages
    assert page.kind == "failed"
    assert page.flags[0].message == (
        "ocr:one could not read this page (RuntimeError: Tesseract failed: no data for eng)."
    )


def test_a_pdf_that_does_not_open_says_why(monkeypatch):
    setup = "import json, sys; sys.path[:] = json.loads(sys.argv[1]); import ragnaroq.isolation as i, pdfplumber; "
    broken = "pdfplumber.open = lambda *a: [][1]; i._serve()"
    monkeypatch.setattr(isolation, "_BOOTSTRAP", setup + broken)
    with pytest.raises(Exception, match=r"could not be opened \(IndexError: list index out of range\)"):
        convert(cases.a0_page(), engines=[])
