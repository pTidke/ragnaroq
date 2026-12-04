"""The names stage: the reader protocol, the per-file cache and the run budget."""

import hashlib
import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
from conftest import FakeNamer, reply
from test_describe import md_document

from ragnaroq.config import Config, NamesSettings
from ragnaroq.model import Document
from ragnaroq.ocr import EngineUnavailable
from ragnaroq.semantic import stage
from ragnaroq.semantic.names import parse_reply
from ragnaroq.semantic.overrides import RoleValues
from ragnaroq.semantic.places import model_input, places
from ragnaroq.semantic.stage import (
    BACKING_VERSION,
    NAMES_VERSION,
    Budget,
    Cached,
    ReaderTimeout,
    labels_key,
    names_key,
    reader_identity,
    result_key,
    rules_digest,
    run_stage,
)

# the execution line: a document makes parties only when its parties executed it (R33 rule 1 a)
EXECUTED = "\n\nIN WITNESS WHEREOF the parties have signed this Agreement."
TEXT = "Contract\n\nThis Agreement is made between Acme Ltd and Beta Corp." + EXECUTED
GOOD = reply(parties=["Acme Ltd", "Beta Corp"])
SETTINGS = NamesSettings()


def doc(text=TEXT):
    return md_document(text)


def input_sha(document):
    return hashlib.sha256(model_input(places(document)).encode("utf8")).hexdigest()


def run(document, reader, *, cached=None, budget=None, settings=SETTINGS, key="k1", **kw):
    return run_stage(document, reader, settings, key=key, cached=cached, budget=budget or Budget(None), **kw)


def rules(names):
    return [(f.rule, f.severity) for f in names.flags]


def test_a_reply_is_read_cached_and_its_names_are_grounded():
    document, reader = doc(), FakeNamer(GOOD)
    names, cached = run(document, reader)
    assert [n.text for n in names.parties] == ["Acme Ltd", "Beta Corp"]
    assert names.parties[0].model == "fake fake 1"
    assert (cached.key, cached.model, cached.reply) == ("k1", "fake fake 1", GOOD)
    assert (cached.failure, cached.limit) == (None, SETTINGS.seconds)
    assert cached.input_sha256 == input_sha(document)
    assert cached.seconds >= 0 and reader.calls == [model_input(places(document))]
    assert names.flags == []


def test_a_cached_reply_is_not_asked_again():
    document = doc()
    first = FakeNamer(GOOD)
    names, cached = run(document, first)
    second = FakeNamer("this reader must not be called")
    again, kept = run(document, second, cached=cached)
    assert second.calls == []
    assert kept == cached and kept.seconds == cached.seconds  # the stored seconds are reused
    assert [n.text for n in again.parties] == [n.text for n in names.parties]
    assert again.flags == names.flags == []


def test_a_cached_reply_comes_back_through_names_json_bytes():
    document = doc()
    _, cached = run(document, FakeNamer(GOOD))
    reader = FakeNamer("unused")
    names, _ = run(document, reader, cached=Cached.from_json(cached.to_json()))
    assert reader.calls == [] and [n.text for n in names.parties] == ["Acme Ltd", "Beta Corp"]


def test_a_different_key_asks_again():
    document = doc()
    _, cached = run(document, FakeNamer(GOOD))
    reader = FakeNamer(GOOD)
    _, fresh = run(document, reader, cached=cached, key="k2")
    assert len(reader.calls) == 1 and fresh.key == "k2"


def test_a_changed_model_input_asks_again():
    document = doc()
    _, cached = run(document, FakeNamer(GOOD))
    other = doc("Contract\n\nThis Agreement is made between Gamma Ltd and Delta Corp." + EXECUTED)
    reader = FakeNamer(reply(parties=["Gamma Ltd"]))
    names, fresh = run(other, reader, cached=cached)  # same key, other input
    assert len(reader.calls) == 1
    assert fresh.input_sha256 == input_sha(other) != cached.input_sha256
    assert [n.text for n in names.parties] == ["Gamma Ltd"]


def test_a_timeout_is_cached_and_flagged():
    def slow(places, seconds):
        raise ReaderTimeout("too slow")

    reader = FakeNamer(GOOD)
    reader.read = slow
    settings = NamesSettings(seconds=2.5)
    names, cached = run(doc(), reader, settings=settings)
    assert (cached.failure, cached.reply, cached.limit) == ("timeout", None, 2.5)
    assert names.parties == [] and names.issuers == []
    (flag,) = names.flags
    assert (flag.rule, flag.severity) == ("names.timeout", "review")
    assert flag.message == "The model took longer than 2.5 seconds; no names were taken."
    # the cached timeout is flagged on every use and never calls the reader again
    again = FakeNamer(GOOD)
    names2, kept = run(doc(), again, cached=cached, settings=settings)
    assert again.calls == [] and kept == cached
    assert [f.rule for f in names2.flags] == ["names.timeout"]


def test_a_longer_limit_asks_a_timed_out_document_again():
    document = doc()
    timed_out = Cached("k1", "fake fake 1", input_sha(document), None, "timeout", 5.0, 5.1)
    same = FakeNamer(GOOD)
    run(document, same, cached=timed_out, settings=NamesSettings(seconds=5))
    shorter = FakeNamer(GOOD)
    run(document, shorter, cached=timed_out, settings=NamesSettings(seconds=1))
    assert same.calls == [] and shorter.calls == []
    longer = FakeNamer(GOOD)
    names, fresh = run(document, longer, cached=timed_out, settings=NamesSettings(seconds=30))
    assert len(longer.calls) == 1 and (fresh.failure, fresh.limit, fresh.reply) == (None, 30.0, GOOD)
    assert [n.text for n in names.parties] == ["Acme Ltd", "Beta Corp"] and names.flags == []


def test_a_cached_reply_is_not_asked_again_when_the_limit_grows():
    document = doc()
    _, cached = run(document, FakeNamer(GOOD))
    reader = FakeNamer(GOOD)
    run(document, reader, cached=cached, settings=NamesSettings(seconds=600))
    assert reader.calls == []


def test_a_failing_reader_is_not_cached():
    def broken(places, seconds):
        raise ValueError("the model fell over")

    reader = FakeNamer(GOOD)
    reader.read = broken
    budget = Budget(100.0)
    names, cached = run(doc(), reader, budget=budget)
    assert cached is None and names.parties == []
    (flag,) = names.flags
    assert (flag.rule, flag.severity) == ("names.failed", "review")
    assert "ValueError: the model fell over" in flag.message
    assert budget.spent >= 0


def test_a_failure_does_not_replace_a_cached_timeout():
    document = doc()
    timed_out = Cached("k1", "fake fake 1", input_sha(document), None, "timeout", 5.0, 5.1)
    reader = FakeNamer(GOOD)
    reader.read = lambda places, seconds: (_ for _ in ()).throw(OSError("disk"))
    names, cached = run(document, reader, cached=timed_out, settings=NamesSettings(seconds=30))
    assert cached == timed_out
    assert [f.rule for f in names.flags] == ["names.timeout", "names.failed"]


def test_a_spent_budget_skips_and_says_so():
    budget = Budget(1.0)
    budget.spend(1.0)
    reader = FakeNamer(GOOD)
    names, cached = run(doc(), reader, budget=budget)
    assert reader.calls == [] and cached is None and names.parties == []
    (flag,) = names.flags
    assert (flag.rule, flag.severity) == ("names.budget", "review")
    assert "budget" in flag.message.lower() and "1" in flag.message


def test_a_cached_timeout_under_a_longer_limit_with_a_spent_budget_keeps_the_entry_and_says_both():
    document = doc()
    timed_out = Cached("k1", "fake fake 1", input_sha(document), None, "timeout", 5.0, 5.1)
    reader = FakeNamer(GOOD)
    names, kept = run(
        document, reader, cached=timed_out, settings=NamesSettings(seconds=10), budget=Budget(0)
    )
    assert reader.calls == []  # the longer limit would ask again, but the budget is spent
    assert kept is timed_out  # the timeout stays cached, so a later run with budget asks again
    assert [f.rule for f in names.flags] == ["names.timeout", "names.budget"]
    assert names.flags[0].message == "The model took longer than 5 seconds; no names were taken."
    assert names.parties == [] and names.issuers == []


def test_a_spent_budget_still_uses_a_cached_reply():
    document = doc()
    _, cached = run(document, FakeNamer(GOOD))
    spent = Budget(1.0)
    spent.spend(5.0)
    reader = FakeNamer(GOOD)
    names, kept = run(document, reader, cached=cached, budget=spent)
    assert reader.calls == [] and kept == cached and names.flags == []
    assert [n.text for n in names.parties] == ["Acme Ltd", "Beta Corp"]


def test_the_budget_adds_the_seconds_of_each_call():
    budget = Budget(10.0)
    assert (budget.spent, budget.left()) == (0.0, True)
    budget.spend(4.0)
    budget.spend(5.5)
    assert (budget.spent, budget.left()) == (9.5, True)
    budget.spend(0.5)
    assert budget.left() is False
    assert Budget(None).left() is True
    unlimited = Budget(None)
    unlimited.spend(1e9)
    assert unlimited.left() is True and unlimited.spent == 1e9
    assert Budget(0).left() is False


def test_the_stage_spends_the_measured_seconds_of_each_call(monkeypatch):
    clock = iter([100.0, 103.0, 200.0, 207.0])
    monkeypatch.setattr(stage.time, "monotonic", lambda: next(clock))
    budget = Budget(None)
    _, first = run(doc(), FakeNamer(GOOD), budget=budget)
    assert (first.seconds, budget.spent) == (3.0, 3.0)
    _, second = run(doc(), FakeNamer(GOOD), budget=budget, key="k2")
    assert (second.seconds, budget.spent) == (7.0, 10.0)


def test_a_timeout_spends_its_seconds_too(monkeypatch):
    clock = iter([0.0, 4.0])
    monkeypatch.setattr(stage.time, "monotonic", lambda: next(clock))
    reader = FakeNamer(GOOD)
    reader.read = lambda places, seconds: (_ for _ in ()).throw(ReaderTimeout())
    budget = Budget(None)
    _, cached = run(doc(), reader, budget=budget)
    assert (cached.seconds, budget.spent) == (4.0, 4.0)


def test_the_reader_is_given_the_places_and_the_limit():
    seen = []

    class Spy(FakeNamer):
        def read(self, found, seconds):
            seen.append((found, seconds))
            return super().read(found, seconds)

    document = doc()
    run(document, Spy(GOOD), settings=NamesSettings(seconds=7))
    ((found, seconds),) = seen
    assert seconds == 7 and [p.kind for p in found] == [p.kind for p in places(document)]


def test_an_unreadable_reply_is_cached_and_flagged_every_time():
    document = doc()
    names, cached = run(document, FakeNamer("not json at all"))
    assert cached.reply == "not json at all" and cached.failure is None
    assert names.parties == [] and rules(names) == [("names.unreadable", "review")]
    again = FakeNamer("unused")
    names2, kept = run(document, again, cached=cached)
    assert again.calls == [] and kept == cached and rules(names2) == [("names.unreadable", "review")]
    assert parse_reply("not json at all") is None


def test_a_document_with_no_place_is_not_sent():
    empty = Document.model_validate({**doc().model_dump(), "pages": []})
    assert places(empty) == []
    reader = FakeNamer(GOOD)
    names, cached = run(empty, reader)
    assert reader.calls == []
    assert cached == Cached("k1", "fake fake 1", hashlib.sha256(b"").hexdigest(), None, None, 31.0, 0.0)
    assert names.issuers == names.parties == names.proposed == [] and names.flags == []
    # a second run is a hit, still without a call
    again, kept = run(empty, reader, cached=cached)
    assert reader.calls == [] and kept == cached


def test_confirm_and_reject_apply_to_every_outcome():
    document = doc()
    confirm = RoleValues(parties=("Acme Ltd",))
    reader = FakeNamer("garbled")
    names, _ = run(document, reader, confirm=confirm)
    assert [n.text for n in names.parties] == ["Acme Ltd"] and names.parties[0].backed_by == "ragnaroq.toml"
    names, _ = run(document, FakeNamer(GOOD), reject=RoleValues(parties=("Beta Corp",)))
    assert [n.text for n in names.parties] == ["Acme Ltd"]


def test_the_model_is_the_reader_name_and_version():
    class NoVersion:
        name = "odd"

        def version(self):
            raise RuntimeError("no")

        def read(self, places, seconds):
            return GOOD

    assert reader_identity(FakeNamer("x")) == ["fake", "fake 1"]
    assert reader_identity(NoVersion()) == ["odd", "unknown"]
    names, cached = run(doc(), NoVersion())
    assert cached.model == "odd unknown" and names.parties[0].model == "odd unknown"


# --- keys ------------------------------------------------------------------------------------------------------


def test_the_names_key_follows_the_model_and_not_the_chunk_size():
    reading = Config().folder_reading_sha256()
    base = names_key("f" * 64, reading, ["fake", "1"])
    assert (
        base
        == hashlib.sha256(
            json.dumps(
                {"file": "f" * 64, "reading": reading, "model": ["fake", "1"], "version": NAMES_VERSION},
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf8")
        ).hexdigest()
    )
    assert names_key("f" * 64, reading, ("fake", "1")) == base  # a tuple is the same identity
    assert names_key("f" * 64, reading, ["fake", "2"]) != base
    assert names_key("e" * 64, reading, ["fake", "1"]) != base
    assert names_key("f" * 64, Config(dpi=300).folder_reading_sha256(), ["fake", "1"]) != base
    other = Config(chunk_chars=300)
    assert names_key("f" * 64, other.folder_reading_sha256(), ["fake", "1"]) == base


def test_names_settings_are_not_in_the_reading_key_or_the_config_hash():
    other = Config(names=NamesSettings(seconds=5))
    assert (
        other.folder_reading_sha256() == Config().folder_reading_sha256()
        and other.sha256() == Config().sha256()
    )
    assert other.reading_sha256() == Config().reading_sha256()
    budgeted = Config(names=NamesSettings(budget_seconds=9))
    assert budgeted.sha256() == Config().sha256()
    assert Config(dpi=300).sha256() != Config().sha256()  # the hash still follows the other settings


def test_the_names_settings_defaults():
    assert NamesSettings() == NamesSettings(seconds=31.0, budget_seconds=None)
    assert Config().names == NamesSettings()
    with pytest.raises(FrozenInstanceError):
        NamesSettings().seconds = 1  # frozen


def test_the_result_key_covers_the_names_key_and_the_confirm_and_reject_values():
    base = result_key("n1", None, None)
    assert result_key("n1", RoleValues(), RoleValues()) == base  # None and empty are the same
    assert result_key("n2", None, None) != base
    assert result_key("n1", RoleValues(issuer=("A",)), None) != base
    assert result_key("n1", RoleValues(parties=("A",)), None) != result_key(
        "n1", RoleValues(issuer=("A",)), None
    )
    assert result_key("n1", None, RoleValues(parties=("A",))) != base
    assert result_key("n1", RoleValues(parties=("A",)), None) != result_key(
        "n1", None, RoleValues(parties=("A",))
    )
    assert result_key("n1", RoleValues(parties=("A", "B")), None) != result_key(
        "n1", RoleValues(parties=("B", "A")), None
    )
    assert len(base) == 64


def test_the_backing_version_changes_the_result_key_and_not_the_names_key(monkeypatch):
    # a change to the backing rules alone names every file again from its kept reply: the model is not asked
    reading = Config().folder_reading_sha256()
    names = names_key("f" * 64, reading, ["fake", "1"])
    result = result_key(names, None, None)
    monkeypatch.setattr(stage, "BACKING_VERSION", "another")
    assert names_key("f" * 64, reading, ["fake", "1"]) == names
    assert result_key(names, None, None) != result


def test_the_labels_key_covers_the_two_lists_in_order():
    base = labels_key(["A"], ["B", "C"])
    assert labels_key(["A"], ["B", "C"]) == base and len(base) == 64
    assert labels_key(["A"], ["C", "B"]) != base
    assert labels_key(["B", "C"], ["A"]) != base
    assert labels_key([], []) == labels_key([], [])
    assert labels_key(["A", "B"], []) != labels_key(["A"], ["B"])


# --- names.json ------------------------------------------------------------------------------------------------


def test_names_json_is_the_same_bytes_for_the_same_cached():
    cached = Cached("k", "m 1", "a" * 64, '{"issuer": [], "parties": []}', None, 60.0, 1.25)
    data = cached.to_json()
    assert data == Cached.from_json(data).to_json() == replace(cached).to_json()
    assert data.endswith(b"\n") and not data.endswith(b"\n\n")
    parsed = json.loads(data)
    assert list(parsed) == sorted(parsed) and set(parsed) == {
        "key", "model", "input_sha256", "reply", "failure", "limit", "seconds",
    }  # fmt: skip
    assert Cached.from_json(data) == cached


def test_names_json_keeps_non_ascii_and_none():
    cached = Cached("k", "m", "a" * 64, None, "timeout", 5.0, 5.0)
    assert Cached.from_json(cached.to_json()) == cached
    odd = replace(cached, reply="Zoë é", failure=None)
    assert Cached.from_json(odd.to_json()) == odd


GOOD_JSON = {
    "key": "k", "model": "m", "input_sha256": "a" * 64, "reply": None, "failure": None, "limit": 60, "seconds": 0,
}  # fmt: skip


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not json",
        b"\xff\xfe",
        b"[]",
        b"null",
        b'"text"',
        json.dumps({k: v for k, v in GOOD_JSON.items() if k != "seconds"}).encode(),
        json.dumps({**GOOD_JSON, "extra": 1}).encode(),
        json.dumps({**GOOD_JSON, "key": 1}).encode(),
        json.dumps({**GOOD_JSON, "model": None}).encode(),
        json.dumps({**GOOD_JSON, "input_sha256": []}).encode(),
        json.dumps({**GOOD_JSON, "reply": 3}).encode(),
        json.dumps({**GOOD_JSON, "failure": 3}).encode(),
        json.dumps({**GOOD_JSON, "failure": "crash"}).encode(),
        json.dumps({**GOOD_JSON, "limit": "60"}).encode(),
        json.dumps({**GOOD_JSON, "limit": True}).encode(),
        json.dumps({**GOOD_JSON, "seconds": None}).encode(),
        b'{"key": "k", "model": "m", "input_sha256": "a", "reply": null, "failure": null, '
        b'"limit": NaN, "seconds": 0}',
    ],
)
def test_names_json_that_is_not_exactly_this_shape_is_none(data):
    assert Cached.from_json(data) is None


def test_names_json_of_the_right_shape_reads_back_with_float_numbers():
    cached = Cached.from_json(json.dumps(GOOD_JSON).encode())
    assert cached == Cached("k", "m", "a" * 64, None, None, 60.0, 0.0)
    assert isinstance(cached.limit, float) and isinstance(cached.seconds, float)


def test_an_unreadable_names_json_is_asked_again_by_the_caller():
    assert Cached.from_json(b"{") is None  # the caller then passes cached=None and the reader is asked
    reader = FakeNamer(GOOD)
    run(doc(), reader, cached=Cached.from_json(b"{"))
    assert len(reader.calls) == 1


# --- the pinned rules ------------------------------------------------------------------------------------------


def test_the_names_version_pins_the_rules():
    # A changed cue, cap or word list changes the digest and fails this test until the values are updated
    # here. Bump NAMES_VERSION when the change can change what the model reads or answers (a place constant,
    # the reader's prompt, examples, recipe or token cap): every file then asks the model again. Bump
    # BACKING_VERSION when it changes only how a kept reply is grounded and backed (a constant of `names.py`):
    # every file is then named again from its kept reply, and the model is not asked. 0.4.2 bumped
    # BACKING_VERSION for INSTRUMENT_WORDS, `_PURSUANT`, `_CLAUSE_END` and `_HEREBY`. The digest covers the
    # reader prompt, examples and recipe (Task 12).
    assert (NAMES_VERSION, BACKING_VERSION, rules_digest()) == (
        "1",
        "2",
        "57f61b83fdf7047e6ee7e40dffb5f5a89641dd8bab2df3fcceac1ddfd6392efd",
    )


# The source files that hold the code of the places, the grounding and backing rules, the reader and the stage.
RULE_CODE = ("places.py", "names.py", "namer.py", "stage.py")


def rule_code_digest() -> str:
    """The SHA-256 of the text of the RULE_CODE files, each read as text, so line endings do not count."""
    folder = Path(stage.__file__).parent
    digest = hashlib.sha256()
    for name in RULE_CODE:
        digest.update(
            name.encode("utf8") + b"\0" + (folder / name).read_text(encoding="utf8").encode("utf8") + b"\0"
        )
    return digest.hexdigest()


def test_the_names_version_pins_the_rule_code():
    # `rules_digest` covers the constants, cue lists and prompt, not the code of the rules, and a run names a
    # file again only when its result key changes: through NAMES_VERSION (in the names key, which keys
    # `names.json`) or BACKING_VERSION. This pins the code of these files: any edit fails it, and the digest is
    # updated here either way. An edit to `places.py` or `namer.py` that can change what the model reads or
    # answers bumps NAMES_VERSION (every file asks the model again); an edit to `names.py` that can change what
    # a rule backs or proposes from a kept reply bumps BACKING_VERSION (every file is named again from its kept
    # reply, without the model). 0.4.2 bumped BACKING_VERSION for the two definition guards of `names.py`.
    assert (NAMES_VERSION, BACKING_VERSION, rule_code_digest()) == (
        "1",
        "2",
        "47342ea957eda4934ae2c68d02f55b474f15e7d3dab07bc46a234c0ac59efccf",
    )


def test_the_rule_code_digest_follows_an_edit(tmp_path, monkeypatch):
    first = rule_code_digest()
    for name in RULE_CODE:
        (tmp_path / name).write_bytes(
            (Path(stage.__file__).parent / name).read_text(encoding="utf8").encode()
        )
    monkeypatch.setattr(stage, "__file__", str(tmp_path / "stage.py"))
    assert rule_code_digest() == first
    for name in RULE_CODE:
        original = (tmp_path / name).read_bytes()
        (tmp_path / name).write_bytes(original.replace(b"\n", b"\r\n"))  # line endings do not count
        assert rule_code_digest() == first, name
        (tmp_path / name).write_bytes(original + b"# an edit\n")
        assert rule_code_digest() != first, name
        (tmp_path / name).write_bytes(original)


def test_the_rules_digest_is_stable_and_follows_a_constant(monkeypatch):
    first = rules_digest()
    assert first == rules_digest() and len(first) == 64
    from ragnaroq.semantic import names
    from ragnaroq.semantic import places as places_module

    monkeypatch.setattr(places_module, "OPENING_LINES", places_module.OPENING_LINES + 1)
    assert rules_digest() != first
    monkeypatch.undo()
    monkeypatch.setattr(names, "ROLE_WORDS", names.ROLE_WORDS | {"zzz"})
    assert rules_digest() != first
    monkeypatch.undo()
    monkeypatch.setattr(places_module, "ISSUING_CUES", (*places_module.ISSUING_CUES, "zzz"))
    assert rules_digest() != first
    monkeypatch.undo()
    assert rules_digest() == first


def test_the_rules_digest_does_not_depend_on_the_hash_seed():
    import os
    import subprocess
    import sys

    code = "from ragnaroq.semantic.stage import rules_digest; print(rules_digest())"
    out = set()
    for seed in ("0", "1", "12345"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out.add(
            subprocess.run(
                [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
            ).stdout
        )
    assert len(out) == 1 and out.pop().strip() == rules_digest()


# --- fix round 1 -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("field", ["limit", "seconds"])
@pytest.mark.parametrize("number", ["1" + "0" * 400, "-1" + "0" * 400])
def test_names_json_with_an_integer_too_large_for_a_float_is_none(field, number):
    text = json.dumps({**GOOD_JSON, field: 0}).replace(f'"{field}": 0', f'"{field}": {number}')
    assert f'"{field}": {number}' in text
    assert Cached.from_json(text.encode()) is None


def test_names_json_bytes_are_stable_on_a_read_back_with_integer_seconds():
    document = doc()
    settings = NamesSettings(seconds=5)
    entries = [
        run(document, FakeNamer(GOOD), settings=settings)[1],
        run(document, FakeNamer("not json"), settings=settings)[1],
        run(Document.model_validate({**doc().model_dump(), "pages": []}), FakeNamer(GOOD), settings=settings)[
            1
        ],
    ]
    slow = FakeNamer(GOOD)
    slow.read = lambda places, seconds: (_ for _ in ()).throw(ReaderTimeout())
    entries.append(run(document, slow, settings=settings)[1])
    for entry in entries:
        assert isinstance(entry.limit, float) and isinstance(entry.seconds, float)
        assert Cached.from_json(entry.to_json()).to_json() == entry.to_json()


def test_a_document_with_no_place_keeps_its_cached_bytes_when_the_limit_changes():
    empty = Document.model_validate({**doc().model_dump(), "pages": []})
    _, first = run(empty, FakeNamer(GOOD), settings=NamesSettings(seconds=60))
    _, second = run(empty, FakeNamer(GOOD), settings=NamesSettings(seconds=30), cached=first)
    assert second.to_json() == first.to_json()
    # a different key is a new entry, as before
    _, third = run(empty, FakeNamer(GOOD), settings=NamesSettings(seconds=30), cached=first, key="k2")
    assert third.key == "k2" and third.limit == 30.0


def test_a_reader_exception_still_charges_the_budget(monkeypatch):
    clock = iter([10.0, 14.5])
    monkeypatch.setattr(stage.time, "monotonic", lambda: next(clock))
    reader = FakeNamer(GOOD)
    reader.read = lambda places, seconds: (_ for _ in ()).throw(ValueError("fell over"))
    budget = Budget(None)
    names, cached = run(doc(), reader, budget=budget)
    assert cached is None and [f.rule for f in names.flags] == ["names.failed"]
    assert budget.spent == 4.5


def test_a_cached_timeout_quotes_the_limit_it_was_asked_under():
    document = doc()
    timed_out = Cached("k1", "fake fake 1", input_sha(document), None, "timeout", 5.0, 5.1)
    reader = FakeNamer(GOOD)
    names, kept = run(document, reader, cached=timed_out, settings=NamesSettings(seconds=1))
    assert reader.calls == [] and kept == timed_out
    (flag,) = names.flags
    assert "longer than 5 seconds" in flag.message


@pytest.mark.parametrize("bad", [None, b'{"issuer": [], "parties": []}', 3, ["x"]])
def test_a_reply_that_is_not_a_string_is_a_reader_failure(bad):
    reader = FakeNamer(bad)
    budget = Budget(None)
    names, cached = run(doc(), reader, budget=budget)
    assert cached is None and names.parties == []
    (flag,) = names.flags
    assert (flag.rule, flag.severity) == ("names.failed", "review")
    assert "TypeError: " in flag.message


def test_a_lone_surrogate_in_a_reply_is_replaced_before_it_is_parsed_or_cached():
    document = doc()
    raw = json.dumps({"issuer": [], "parties": ["Acme Ltd", "Beta Co\ud800rp"]}, ensure_ascii=False)
    assert "\ud800" in raw
    names, cached = run(document, FakeNamer(raw))
    assert cached.reply == raw.replace("\ud800", "�")
    assert [n.text for n in names.parties] == ["Acme Ltd"]  # "Beta Co\ufffdrp" has no backing in the text
    assert Cached.from_json(cached.to_json()) == cached  # to_json does not raise
    again, _ = run(document, FakeNamer("unused"), cached=Cached.from_json(cached.to_json()))
    assert [n.text for n in again.parties] == [n.text for n in names.parties]


def test_a_reader_identity_with_a_lone_surrogate_still_writes_names_json():
    _, cached = run(doc(), FakeNamer(GOOD, version="v\udc80"))
    assert "\udc80" not in cached.model and Cached.from_json(cached.to_json()) == cached


@pytest.mark.parametrize("field", ["key", "model", "input_sha256", "reply"])
def test_names_json_with_a_lone_surrogate_is_none(field):
    text = json.dumps({**GOOD_JSON, "reply": "x", field: "a\ud800b"})  # ensure_ascii writes the escape
    assert "\\ud800" in text
    assert Cached.from_json(text.encode("ascii")) is None


def test_a_version_that_raises_or_is_not_a_string_is_unknown():
    class Raises(FakeNamer):
        def version(self):
            raise RuntimeError("no")

    class Number(FakeNamer):
        def version(self):
            return 3

    assert reader_identity(Raises(GOOD)) == ["fake", "unknown"]
    assert reader_identity(Number(GOOD)) == ["fake", "unknown"]
    _, cached = run(doc(), Number(GOOD))
    assert cached.model == "fake unknown"


@pytest.mark.parametrize(
    ("kwargs", "field"),
    [
        ({"seconds": 0}, "seconds"),
        ({"seconds": -1.0}, "seconds"),
        ({"seconds": float("nan")}, "seconds"),
        ({"seconds": float("inf")}, "seconds"),
        ({"seconds": 10**400}, "seconds"),
        ({"seconds": "5"}, "seconds"),
        ({"seconds": None}, "seconds"),
        ({"budget_seconds": -1}, "budget_seconds"),
        ({"budget_seconds": float("nan")}, "budget_seconds"),
        ({"budget_seconds": float("inf")}, "budget_seconds"),
        ({"budget_seconds": "5"}, "budget_seconds"),
    ],
)
def test_names_settings_reject_bad_numbers(kwargs, field):
    with pytest.raises(ValueError, match=field):
        NamesSettings(**kwargs)


def test_names_settings_accept_the_edges():
    assert NamesSettings(seconds=0.001, budget_seconds=0).budget_seconds == 0
    assert NamesSettings(seconds=5, budget_seconds=None).seconds == 5


def test_the_key_encodings_are_pinned():
    assert (
        names_key("a" * 64, "r1", ["fake", "1"])
        == "7b5f6ce2b703de08e6098c21cd8e52770aa09f9ee32fca6f7ecc064456cba19f"
    )
    assert (
        result_key("n1", RoleValues(issuer=("A",)), RoleValues(parties=("B", "C")))
        == "2fd4fedde7d01b2235244a08f7ab1b616f9530d62e9bb534262f133a3a6478cf"
    )
    assert labels_key(["A"], ["B", "C"]) == "84841b44f27a3206826b3e9bb4f68c271632c3159ec095f23e1dba69910600ed"


def test_a_reader_whose_name_is_odd_is_named_and_its_entry_still_writes():
    for odd, shown in ((None, "?"), (5, "?"), ("fa\ud800ke", "fa\ufffdke")):
        namer = FakeNamer(GOOD)
        namer.name = odd
        assert reader_identity(namer)[0] == shown
        names, entry = run_stage(doc(), namer, NamesSettings(), key="k", cached=None, budget=Budget(None))
        assert entry is not None and entry.model.startswith(shown) and entry.to_json()
        assert [n.text for n in names.parties] == ["Acme Ltd", "Beta Corp"]


def test_a_failure_message_with_a_lone_surrogate_is_cleaned():
    def broken(_):
        raise ValueError("bad\ud800")

    names, _ = run_stage(doc(), FakeNamer(broken), NamesSettings(), key="k", cached=None, budget=Budget(None))
    message = [f.message for f in names.flags if f.rule == "names.failed"][0]
    assert "\ud800" not in message and "\ufffd" in message and message.encode("utf-8")


def test_a_cached_reply_from_another_model_is_asked_again():
    first = FakeNamer(GOOD, version="fake 1")
    _, entry = run_stage(doc(), first, NamesSettings(), key="k", cached=None, budget=Budget(None))
    second = FakeNamer(reply(parties=["Gamma plc"]), version="fake 2")
    names, again = run_stage(doc(), second, NamesSettings(), key="k", cached=entry, budget=Budget(None))
    assert len(second.calls) == 1 and again is not None and again.model.endswith("fake 2")


@pytest.mark.parametrize("kwargs", [{"seconds": True}, {"budget_seconds": False}])
def test_names_settings_reject_a_bool(kwargs):
    with pytest.raises(ValueError):
        NamesSettings(**kwargs)


class Preparing(FakeNamer):
    """A reader like `LocalNamer`: `prepare` loads the model once, which takes `load` seconds on the fake
    `clock`, and `read` prepares first (a no-op once loaded), then takes `each` seconds."""

    def __init__(self, answer, clock, load, each):
        super().__init__(answer)
        self.clock, self.load, self.each = clock, load, each
        self.loads = 0

    def prepare(self):
        if not self.loads:
            self.clock[0] += self.load
            self.loads += 1

    def read(self, places, seconds):
        self.prepare()
        self.clock[0] += self.each
        return super().read(places, seconds)


def test_the_one_time_model_load_is_no_part_of_a_documents_seconds(monkeypatch):  # R33 f
    clock = [1000.0]
    monkeypatch.setattr(stage.time, "monotonic", lambda: clock[0])
    reader = Preparing(GOOD, clock, load=60.0, each=2.0)
    budget = Budget(None)
    _, first = run(doc(), reader, budget=budget)
    _, second = run(doc(), reader, budget=budget, key="k2")
    # the first read is slow only because it loads the model: the stage prepares the reader before its clock
    # starts, so neither the recorded seconds nor the budget count the load
    assert (first.seconds, second.seconds, budget.spent) == (2.0, 2.0, 4.0)
    assert reader.loads == 1 and clock[0] == 1064.0


def test_the_model_is_loaded_only_for_a_document_that_asks_it(monkeypatch):  # R33 f
    clock = [0.0]
    monkeypatch.setattr(stage.time, "monotonic", lambda: clock[0])
    _, cached = run(doc(), FakeNamer(GOOD))
    reader = Preparing(GOOD, clock, load=60.0, each=2.0)
    run(doc(), reader, cached=cached)  # a cached reply
    run(doc(), reader, budget=Budget(0), key="k2")  # a spent budget
    empty = Document.model_validate({**doc().model_dump(), "pages": []})
    run(empty, reader, key="k3")  # nothing to read
    assert reader.loads == 0 and reader.calls == [] and clock[0] == 0.0


@pytest.mark.parametrize(
    "error, message",
    [
        (
            EngineUnavailable("The names model could not be loaded."),
            "EngineUnavailable: The names model could not",
        ),
        (ReaderTimeout("the load took too long"), "ReaderTimeout: the load took too long"),
    ],
    ids=["unavailable", "timeout"],
)
def test_a_model_that_will_not_load_fails_the_document_like_a_failing_read(monkeypatch, error, message):
    # R33 f: whatever the load raises, the document is flagged and not cached (a load that runs out of time is
    # no timeout of the document's read), and the seconds the attempt took are spent, as a failing read's are
    clock = [0.0]
    monkeypatch.setattr(stage.time, "monotonic", lambda: clock[0])
    reader = FakeNamer(GOOD)

    def broken():
        clock[0] += 60.0
        raise error

    reader.prepare = broken
    budget = Budget(None)
    names, cached = run(doc(), reader, budget=budget)
    assert cached is None and reader.calls == [] and budget.spent == 60.0
    assert [f.rule for f in names.flags] == ["names.failed"]
    assert message in names.flags[0].message


def test_a_model_that_will_not_load_does_not_replace_a_cached_timeout():  # R33 f
    # a timed-out document asked again under a longer limit keeps its timeout, and says so, when the model then
    # fails to load, as it does when the read itself fails
    document = doc()
    timed_out = Cached("k1", "fake fake 1", input_sha(document), None, "timeout", 5.0, 5.1)
    reader = FakeNamer(GOOD)

    def broken():
        raise EngineUnavailable("The names model could not be loaded.")

    reader.prepare = broken
    names, cached = run(document, reader, cached=timed_out, settings=NamesSettings(seconds=30))
    assert cached == timed_out and reader.calls == []
    assert [f.rule for f in names.flags] == ["names.timeout", "names.failed"]
