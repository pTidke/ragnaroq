"""Which data an OCR engine read a file with: `document.json` says it, and with other data the files that the engine
reads are read again, as they are with another version of it."""

import errno
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image, ImageDraw
from test_describe import Says
from test_folder import count_reads, entries, file_folder, small
from test_folder_keys import ALL, PDF, PICTURES, Named, keys, moved
from test_folder_retry import as_0_6_1
from test_jobs import FOUR, ONE, Bars, bars, index, pages_with_images, state
from test_tesseract import needs_tesseract, sha, with_data

from ragnaroq import Config, convert, evaluate, folder, reference
from ragnaroq.config import RULE_VERSIONS
from ragnaroq.jobs import Slots
from ragnaroq.ocr import data_of
from ragnaroq.ocr.tesseract import TesseractCli

FAST, BEST = b"fast", b"best"
MAY_HOLD_A_PICTURE = {"scan.pdf", "with-1.html", "told.html", "plain.md"}  # of `a_mixed_folder`


class Versed(Named):
    """An engine that says of its data what `said` is, or what it does when that is a function."""

    def __init__(self, said, name="tesseract", version="5.3.4"):
        super().__init__(name, version)
        self.said = said

    def data(self, languages):
        return self.said(languages) if callable(self.said) else self.said


class VersedBars(Bars):
    """`Bars` with data."""

    def __init__(self, ask):
        super().__init__(parallel=True)
        self.ask = ask

    def data(self, languages):
        return self.ask(languages)


def raising(error):
    def ask(languages):
        raise error

    return ask


def kept(root) -> dict[str, bytes]:
    """What the runs of a folder left, but for what the last one changed."""
    return {path: data for path, data in state(root).items() if not path.endswith("changes.json")}


def ocr_in(document: dict) -> dict[str, str]:
    """What a stored document says of the engines."""
    components = document["engine"]["components"]
    return {name: said for name, said in components.items() if name.startswith("ocr:")}


def ocr_of(root, report) -> dict[str, dict[str, str]]:
    """The same of every file that a run read."""
    return {
        path: ocr_in(json.loads((file_folder(root, entry) / "document.json").read_bytes()))
        for path, entry in entries(report).items()
        if entry.status != "skipped"
    }


def a_mixed_folder(root):
    """A scan, a page with a picture, one whose picture has a description, so that OCR leaves it, and one with
    none. And a table."""
    root.mkdir()
    (root / "scan.pdf").write_bytes(bars(2))
    pages_with_images(root, 1)
    picture = Image.new("L", (300, 200), "white")
    ImageDraw.Draw(picture).rectangle((20, 10, 280, 15), fill="black")
    picture.save(root / "berth.png")
    small(root, **{"told.html": '<p>Look:</p><img src="berth.png" alt="A berth">', "plain.md": "# Note\n"})
    small(root, **{"rates.csv": "a,b\n1,2\n"})
    return root


# ---- what a document says


def test_a_pdf_says_which_data_read_it(tmp_path):
    engine = with_data(tmp_path, eng=FAST, hin=BEST)
    config = Config(languages=("eng", "hin", "fra"))
    document = convert(bars(1), config=config, engines=[engine, Bars()])
    assert ocr_in(json.loads(document.model_dump_json())) == {
        "ocr:tesseract": "5.3.4",
        "ocr:tesseract:eng": sha(FAST),
        "ocr:tesseract:hin": sha(BEST),
        "ocr:tesseract:fra": "unknown",  # it has no such data
        "ocr:bars": "1",  # and this engine says nothing of its own
    }


def test_another_file_says_it_when_ocr_read_a_picture_of_it(tmp_path):
    root = a_mixed_folder(tmp_path / "root")
    engine = with_data(tmp_path, eng=FAST)
    data = {"ocr:tesseract:eng": sha(FAST)}
    assert ocr_of(root, index(root, ONE, [engine])) == {
        "scan.pdf": {"ocr:tesseract": "5.3.4", **data},
        "with-1.html": data,
        "told.html": {},
        "plain.md": {},
        "rates.csv": {},
    }
    # The sentence of a model counts only with the numbers that OCR reads in the picture.
    described = ocr_of(root, index(root, ONE, [engine], describer=Says("A berth.")))
    assert described["told.html"] == data and described["plain.md"] == {}


@needs_tesseract
def test_the_installed_tesseract_says_it_too():
    document = convert(bars(1), engines=[TesseractCli()])
    said = ocr_in(json.loads(document.model_dump_json()))
    assert said["ocr:tesseract:eng"] == TesseractCli().data(("eng",))["eng"] and len(said) == 2


# ---- what an engine may answer


@pytest.mark.parametrize(
    "said",
    [
        {"eng": ""},
        {"eng": 7},
        {"eng": None},
        {7: "seven"},
        None,
        ["eng"],
        raising(RuntimeError("it is not my day")),
        lambda: "no parameter",
    ],
    ids=[
        "not found",
        "a number",
        "none for it",
        "of a number",
        "none",
        "a list",
        "an error",
        "another method",
    ],
)
def test_an_answer_that_says_nothing_is_unknown(said):
    assert data_of(Versed(said), ("eng",)) == {"eng": "unknown"}


@pytest.mark.parametrize(
    ("said", "recorded"),
    [({"\udcff": "1"}, "1"), ({"\udcff": "\udcff"}, "?"), ({"\udcff": ""}, "unknown"), (None, "unknown")],
    ids=["its data", "a hash that is none", "not found", "none"],
)
def test_an_answer_that_is_no_text_can_still_be_written(said, recorded):
    """A language comes from the command line, which can hold bytes that are no text."""
    assert data_of(Versed(said), ("\udcff",)) == {"?": recorded}


def test_an_engine_that_has_no_such_method_is_known_by_its_version_alone():
    odd = Named()
    odd.data = {"eng": "not a method"}
    for engine in (Named(), odd):
        assert data_of(engine, ("eng",)) == {}
        assert folder._settings(Config(), [engine], None)["ocr"] == [["tesseract", "5.3.4"]]


def test_an_engine_that_is_wrapped_for_the_threads_still_says_it(tmp_path):
    engine, slots = with_data(tmp_path, eng=FAST), Slots(2)
    for wrapped in (slots.share(engine), slots.guard(engine)):
        assert data_of(wrapped, ("eng",)) == {"eng": sha(FAST)}


def test_an_engine_is_asked_when_it_may_be_called_and_one_without_data_not_at_all():
    slots, engine, versed = Slots(2), Bars(parallel=False), VersedBars(lambda languages: {"eng": "1"})
    versed.parallel = False
    with ThreadPoolExecutor(1) as thread:
        with slots.turn(engine):  # the model computes
            assert thread.submit(slots.data, engine, ("eng",)).result(5) == {}
            asked = thread.submit(slots.data, versed, ("eng",))
            with pytest.raises(TimeoutError):
                asked.result(0.3)
        assert asked.result(5) == {"eng": "1"}


# ---- the reading keys


def test_the_data_enters_the_keys_of_the_formats_that_ocr_reads():
    fast, best = Versed({"eng": "1"}), Versed({"eng": "2"})
    assert folder._settings(Config(), [fast], None)["ocr"] == [["tesseract", "5.3.4", {"eng": "1"}]]
    assert moved(keys(engines=[fast]), keys(engines=[best])) == PDF | PICTURES
    assert moved(keys(engines=[fast]), keys(engines=[Named()])) == PDF | PICTURES
    assert not moved(keys(engines=[fast]), keys(engines=[Versed({"eng": "1"})]))


def test_the_third_reader_and_the_describer_are_not_asked():
    settings = folder._settings(Config(), [], Versed({"eng": "1"}), Versed({"eng": "1"}))
    assert settings["third"] == settings["describe"] == ["tesseract", "5.3.4"]


def test_a_key_of_0_6_1_stands_only_where_no_data_is_missing_from_it():
    """0.6.1 did not record the data. It had the engines in the key of every format, also of those they never
    read a file of."""
    plain, versed = (
        keys(engines=[engine], key=folder._key_0_6_1) for engine in (Named(), Versed({"eng": "1"}))
    )
    assert {fmt for fmt in ALL if versed[fmt]} == ALL - PDF - PICTURES
    assert all(plain[fmt] == versed[fmt] for fmt in ALL - PDF - PICTURES)


def test_with_other_data_the_files_that_ocr_reads_are_read_again(tmp_path, monkeypatch):
    root = a_mixed_folder(tmp_path / "root")
    engine = with_data(tmp_path, eng=FAST)
    index(root, ONE, [engine])
    before, reads = kept(root), count_reads(monkeypatch)
    index(root, ONE, [engine])
    assert reads.paths == [] and kept(root) == before

    with_data(tmp_path, eng=BEST)
    planned = folder.plan(root, ONE, engines=[engine])
    assert {step.path for step in planned.steps if step.action == "read"} == MAY_HOLD_A_PICTURE
    said = ocr_of(root, index(root, ONE, [engine]))
    assert set(reads.paths) == MAY_HOLD_A_PICTURE
    assert said["scan.pdf"]["ocr:tesseract:eng"] == said["with-1.html"]["ocr:tesseract:eng"] == sha(BEST)


@pytest.mark.parametrize(
    "ask", [raising(RuntimeError("no")), lambda languages: {"eng": ""}], ids=["an error", "not found"]
)
def test_data_that_stays_unknown_reads_nothing_again(ask, tmp_path, monkeypatch):
    root = a_mixed_folder(tmp_path / "root")
    index(root, ONE, [VersedBars(ask)])
    before, reads = kept(root), count_reads(monkeypatch)
    index(root, ONE, [VersedBars(ask)])
    assert reads.paths == [] and kept(root) == before


def test_an_index_of_0_6_1_is_read_again_only_where_the_data_is_missing(tmp_path, monkeypatch):
    for part in RULE_VERSIONS:  # as if nothing else had changed since
        monkeypatch.setitem(RULE_VERSIONS, part, "0.6")
    root = a_mixed_folder(tmp_path / "root")
    as_0_6_1(root, index(root, ONE, [Bars()]), engines=[Bars()])
    reads = count_reads(monkeypatch)
    index(root, ONE, [Bars()])
    assert reads.paths == []
    index(root, ONE, [VersedBars(lambda languages: {"eng": "1"})])
    assert set(reads.paths) == MAY_HOLD_A_PICTURE


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["one job", "four jobs"])
def test_a_run_asks_once_for_its_keys_and_once_for_its_documents(config, tmp_path):
    root = tmp_path / "root"
    pages_with_images(root, 3)
    for name in "abc":
        (root / f"{name}.pdf").write_bytes(bars(3))
    index(root, config, [with_data(tmp_path, eng=FAST)])
    asked = (tmp_path / "asked").read_text().split()
    assert asked.count("stdin") == 9 + 3 and asked.count("--list-langs") == 2


# ---- no room


def test_a_run_that_has_no_room_to_ask_reads_nothing(tmp_path):
    """Taken for unknown, every file would be read again, and once more by the next run."""
    root = a_mixed_folder(tmp_path / "root")
    index(root, ONE, [VersedBars(lambda languages: {"eng": "1"})])
    before = state(root)
    engine = VersedBars(raising(OSError(errno.EMFILE, "Too many open files")))
    for run in (index, lambda *given: folder.plan(given[0], given[1], engines=given[2])):
        with pytest.raises(OSError, match="Too many open files"):
            run(root, ONE, [engine])
    assert state(root) == before


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["one job", "four jobs"])
def test_a_file_that_found_no_room_to_ask_is_not_lost(config, tmp_path):
    asked = []

    def ask(languages):
        asked.append(languages)  # first by the run, for the reading keys
        if len(asked) == 2:
            raise OSError(errno.EAGAIN, "Resource temporarily unavailable")
        return {"eng": "1"}

    whole, root = a_mixed_folder(tmp_path / "whole"), a_mixed_folder(tmp_path / "root")
    index(whole, ONE, [VersedBars(lambda languages: {"eng": "1"})])
    failed = index(root, config, [VersedBars(ask)]).failed
    assert failed == (config is ONE)
    index(root, ONE, [VersedBars(ask)])
    assert state(root).keys() == state(whole).keys()
    documents = [
        {path: data for path, data in state(one).items() if path.endswith("document.json")}
        for one in (root, whole)
    ]
    assert documents[0] == documents[1]


def test_a_document_finds_out_before_it_is_read_that_there_is_no_room_to_ask():
    engine = VersedBars(raising(MemoryError()))
    with pytest.raises(MemoryError):
        convert(bars(2), config=ONE, engines=[engine])
    assert not engine.calls


# ---- evaluate


@pytest.fixture
def references(native_pdf, tmp_path):
    made = tmp_path / "references"
    made.mkdir()
    reference.make(native_pdf, "clean", made)
    return made


def test_a_stored_reading_of_a_reference_is_that_of_its_data(references, tmp_path):
    cache = tmp_path / "cache"

    def score(**files):
        return evaluate.run(references, engines=[with_data(tmp_path, **files)], cache=cache)

    first = score(eng=FAST)
    assert first.engines == {"ocr:tesseract": "5.3.4", "ocr:tesseract:eng": sha(FAST)}
    score(eng=FAST)
    assert len(list(cache.iterdir())) == 1
    second = score(eng=BEST)
    assert len(list(cache.iterdir())) == 2 and second.engines["ocr:tesseract:eng"] == sha(BEST)


def test_the_report_names_the_data_by_the_start_of_its_hash(references, tmp_path):
    engines = [with_data(tmp_path, eng=FAST), Bars()]
    report = evaluate.run(references, engines=engines, config=Config(languages=("eng", "fra")))
    said = f"Engines: tesseract 5.3.4 (eng {sha(FAST)[:12]}, fra unknown), bars 1. "
    assert said in evaluate.to_markdown(report)


def test_a_language_that_is_no_text_is_scored_like_one_that_tesseract_has_not(references, tmp_path):
    config = Config(languages=("eng", "\udcff"))
    report = evaluate.run(
        references, engines=[with_data(tmp_path, eng=FAST)], config=config, cache=tmp_path / "cache"
    )
    assert "? unknown" in evaluate.to_markdown(report)
