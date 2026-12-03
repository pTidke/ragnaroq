"""`evaluate --names`: wrong values and coverage on chunks, scored against hand-written labels. Every test
uses small synthetic folders and a `FakeNamer`; the one run on the tuning set answers nothing."""

import json
from pathlib import Path

import pytest
from conftest import FakeNamer, reply

from ragnaroq import Config
from ragnaroq.cli import main
from ragnaroq.nameeval import (
    Entity,
    Label,
    NamesReport,
    RoleScore,
    load_labels,
    run_names,
    write_names,
)
from ragnaroq.ocr import EngineUnavailable

# the execution line: a document makes parties only when its parties executed it (R33 rule 1 a)
EXECUTED = "\nIN WITNESS WHEREOF the parties have signed this Agreement.\n"
CONTRACT = "Services Agreement\n\nThis Agreement is made between Acme Ltd and Beta Corp.\n" + EXECUTED
NOTICE = "Notice 7\n\nIssued by the Central Board of Direct Taxes.\n"
OTHER = "Supply Agreement\n\nThis Agreement is made between Delta Ltd and Gamma Corp.\n" + EXECUTED
UNBACKED = "Services Agreement\n\nAcme Ltd will supply the goods.\n"
PLAIN = "Just some notes about cooking.\n"

NAMES = ("Acme Ltd", "Beta Corp", "Central Board of Direct Taxes", "Delta Ltd", "Gamma Corp")


def entity(id_, *names):
    return {"id": id_, "names": list(names)}


ACME = entity("acme", "Acme Ltd")
BETA = entity("beta", "Beta Corp")
CBDT = entity("cbdt", "Central Board of Direct Taxes", "CBDT")
DELTA = entity("delta", "Delta Ltd")
GAMMA = entity("gamma", "Gamma Corp")


def say(text):
    """The reply of a model that names every known name it can see: issuers in a notice, parties
    elsewhere."""
    issuer = [n for n in NAMES[2:3] if n in text]
    return reply(issuer=issuer, parties=[n for n in NAMES if n in text and n not in issuer])


def make(tmp_path, files, labels, name="docs"):
    root = tmp_path / name
    root.mkdir()
    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            target.write_bytes(text)
        else:
            target.write_text(text, encoding="utf8")
    lines = tmp_path / f"{name}.labels.jsonl"
    lines.write_text(
        "".join(json.dumps({"path": p, "issuer": i, "parties": q}) + "\n" for p, (i, q) in labels.items()),
        encoding="utf8",
    )
    return root, lines


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture
def small(tmp_path):
    return make(
        tmp_path,
        {"contract.md": CONTRACT, "notice.md": NOTICE, "plain.md": PLAIN},
        {"contract.md": ([], [ACME, BETA]), "notice.md": ([CBDT], []), "plain.md": ([], [])},
    )


# --- the labels file -----------------------------------------------------------------------------------------


def test_the_labels_load_into_entities(tmp_path):
    path = tmp_path / "l.jsonl"
    path.write_text(
        json.dumps({"path": "a.md", "issuer": [CBDT], "parties": [ACME]})
        + "\n\n"
        + json.dumps({"path": "b.md", "issuer": [], "parties": []})
        + "\n",
        encoding="utf8",
    )
    assert load_labels(path) == [
        Label(
            "a.md",
            (Entity("cbdt", ("Central Board of Direct Taxes", "CBDT")),),
            (Entity("acme", ("Acme Ltd",)),),
        ),
        Label("b.md", (), ()),
    ]


def test_a_labels_line_missing_a_field_names_its_line(tmp_path):
    path = tmp_path / "l.jsonl"
    good = json.dumps({"path": "a.md", "issuer": [], "parties": []})
    path.write_text(good + "\n" + json.dumps({"path": "b.md", "issuer": []}) + "\n", encoding="utf8")
    with pytest.raises(ValueError, match=r"^line 2: missing field 'parties'"):
        load_labels(path)
    path.write_text(json.dumps({"issuer": [], "parties": []}) + "\n", encoding="utf8")
    with pytest.raises(ValueError, match=r"^line 1: missing field 'path'"):
        load_labels(path)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("{not json", "line 1: not valid JSON"),
        ("[1]", "line 1: expected a JSON object"),
        ('{"path": " ", "issuer": [], "parties": []}', "line 1: empty path"),
        ('{"path": "a", "issuer": "x", "parties": []}', "line 1: issuer must be a list"),
        ('{"path": "a", "issuer": ["Acme"], "parties": []}', "line 1: issuer: each entity"),
        ('{"path": "a", "issuer": [{"names": ["A"]}], "parties": []}', "line 1: issuer: missing field 'id'"),
        ('{"path": "a", "issuer": [{"id": "", "names": ["A"]}], "parties": []}', "line 1: issuer: empty id"),
        ('{"path": "a", "issuer": [{"id": "a"}], "parties": []}', "line 1: issuer: missing field 'names'"),
        ('{"path": "a", "issuer": [{"id": "a", "names": []}], "parties": []}', "line 1: issuer: no names"),
        (
            '{"path": "a", "parties": [{"id": "a", "names": ["A", 3]}], "issuer": []}',
            "line 1: parties: a name must be a string",
        ),
        (
            '{"path": "a", "parties": [{"id": "a", "names": [" .,"]}], "issuer": []}',
            "line 1: parties: a name with no letter or digit",
        ),
        (
            '{"path": "a", "parties": [{"id": "a", "names": ["A"]}, {"id": "a", "names": ["B"]}], "issuer": []}',
            "line 1: parties: id 'a' twice",
        ),
    ],
)
def test_a_malformed_labels_line_names_its_line_and_the_fault(tmp_path, line, message):
    path = tmp_path / "l.jsonl"
    path.write_text(line + "\n", encoding="utf8")
    with pytest.raises(ValueError) as caught:
        load_labels(path)
    assert str(caught.value).startswith(message)


def test_a_path_labelled_twice_is_refused(tmp_path):
    path = tmp_path / "l.jsonl"
    row = json.dumps({"path": "a.md", "issuer": [], "parties": []})
    path.write_text(row + "\n" + row + "\n", encoding="utf8")
    with pytest.raises(ValueError, match=r"line 2: .*a\.md.*line 1"):
        load_labels(path)


def test_a_name_under_two_ids_is_refused(tmp_path):
    path = tmp_path / "l.jsonl"
    first = {"path": "a.md", "issuer": [], "parties": [entity("acme", "Acme Ltd")]}
    # the same key in another spelling, under another id, in another document and role
    second = {"path": "b.md", "issuer": [entity("acme-corp", "ACME LTD.")], "parties": []}
    path.write_text(json.dumps(first) + "\n" + json.dumps(second) + "\n", encoding="utf8")
    with pytest.raises(ValueError) as caught:
        load_labels(path)
    text = str(caught.value)
    assert text.startswith("line 2:") and "line 1" in text and "'acme'" in text and "'acme-corp'" in text


def test_one_id_with_the_same_name_in_two_documents_is_fine(tmp_path):
    path = tmp_path / "l.jsonl"
    rows = [
        {"path": "a.md", "issuer": [], "parties": [entity("acme", "Acme Ltd", "ACME")]},
        {"path": "b.md", "issuer": [entity("acme", "Acme Ltd")], "parties": []},
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
    assert len(load_labels(path)) == 2


def test_the_tuning_labels_load():
    labels = load_labels(Path(__file__).parent.parent / "references" / "names" / "tuning.labels.jsonl")
    assert (
        len(labels) == 48 and any(label.issuer for label in labels) and any(label.parties for label in labels)
    )


# --- the scores ----------------------------------------------------------------------------------------------


def test_coverage_and_right_values_on_a_small_folder(small):
    root, labels = small
    before = snapshot(root)
    namer = FakeNamer(say)
    report = run_names(root, labels, Config(), namer)
    assert isinstance(report, NamesReport)
    assert report.issuer == RoleScore(right=1, wrong=0, labelled=1, covered=1)
    assert report.parties == RoleScore(right=2, wrong=0, labelled=2, covered=2)
    assert report.issuer.coverage == 1.0 and report.parties.coverage == 1.0
    assert report.wrong == [] and report.missed == [] and report.unread == {}
    assert report.unquoted == 0 and report.model == "fake fake 1"
    assert len(report.seconds) == 3 and all(s >= 0 for s in report.seconds)  # one per document asked
    assert len(namer.calls) == 3
    assert snapshot(root) == before and not (root / ".ragnaroq").exists()  # the folder is never written


def test_a_value_the_model_missed_is_not_covered_and_is_listed(small):
    root, labels = small
    only_acme = FakeNamer(lambda text: reply(parties=["Acme Ltd"]))
    report = run_names(root, labels, Config(), only_acme)
    assert report.parties == RoleScore(right=1, wrong=0, labelled=2, covered=1)
    assert report.issuer == RoleScore(right=0, wrong=0, labelled=1, covered=0)
    assert report.parties.coverage == 0.5 and report.issuer.coverage == 0.0
    assert report.missed == [
        {"path": "contract.md", "role": "parties", "id": "beta", "names": ["Beta Corp"]},
        {
            "path": "notice.md",
            "role": "issuer",
            "id": "cbdt",
            "names": ["Central Board of Direct Taxes", "CBDT"],
        },
    ]


def test_coverage_is_none_when_nothing_is_labelled():
    assert RoleScore().coverage is None
    assert RoleScore(labelled=4, covered=1).coverage == 0.25


def test_a_value_with_no_label_is_wrong(small):
    root, labels = small

    def extra(text):
        return reply(parties=[n for n in ("Acme Ltd", "Beta Corp", "Gamma Corp") if n in text])

    root_two, labels_two = make(
        root.parent,
        {"contract.md": CONTRACT.replace("Beta Corp", "Beta Corp and Gamma Corp")},
        {"contract.md": ([], [ACME, BETA])},
        name="two",
    )
    report = run_names(root_two, labels_two, Config(), FakeNamer(extra))
    assert report.parties.right == 2 and report.parties.wrong == 1 and report.parties.covered == 2
    assert [(w["path"], w["role"], w["value"]) for w in report.wrong] == [
        ("contract.md", "parties", "Gamma Corp")
    ]
    assert report.wrong[0]["reason"] == "the name is under no label id"


def test_an_unlabelled_folder_file_counts_as_labelled_with_no_entities(tmp_path):
    root, labels = make(
        tmp_path, {"contract.md": CONTRACT, "extra.md": CONTRACT}, {"contract.md": ([], [ACME, BETA])}
    )
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert report.parties.right == 2 and report.parties.wrong == 2 and report.parties.labelled == 2
    assert {(w["path"], w["value"]) for w in report.wrong} == {
        ("extra.md", "Acme Ltd"),
        ("extra.md", "Beta Corp"),
    }
    assert all("no entity" in w["reason"] for w in report.wrong)


def test_an_entity_of_another_document_or_role_is_wrong(tmp_path):
    """Delta Ltd is labelled in other.md only, and Beta Corp is an issuer in the labels of one.md: on contract.md
    a value naming either is wrong, though its id is a labelled one."""
    root, labels = make(
        tmp_path,
        {"contract.md": CONTRACT, "other.md": OTHER},
        {"contract.md": ([], [ACME]), "other.md": ([BETA], [DELTA, GAMMA])},
    )

    def mixed(text):
        return reply(parties=[n for n in ("Acme Ltd", "Beta Corp", "Delta Ltd", "Gamma Corp") if n in text])

    report = run_names(root, labels, Config(), FakeNamer(mixed))
    wrong = {(w["path"], w["role"], w["value"]) for w in report.wrong}
    assert wrong == {("contract.md", "parties", "Beta Corp")}
    assert report.parties.right == 3  # Acme on contract.md, Delta and Gamma on other.md
    assert report.issuer == RoleScore(right=0, wrong=0, labelled=1, covered=0)
    assert report.parties.labelled == 3


def test_a_value_of_the_wrong_role_is_wrong(tmp_path):
    root, labels = make(tmp_path, {"notice.md": NOTICE}, {"notice.md": ([], [CBDT])})
    report = run_names(root, labels, Config(), FakeNamer(say))  # the model gives CBDT as the issuer
    assert report.issuer == RoleScore(right=0, wrong=1, labelled=0, covered=0)
    assert report.parties.covered == 0 and report.parties.labelled == 1
    assert [(w["role"], w["value"]) for w in report.wrong] == [("issuer", "Central Board of Direct Taxes")]


def test_a_wrong_merge_counts_as_wrong(tmp_path):
    """Two labelled entities forced into one group by a `[names]` table in the copied folder."""
    root, labels = make(
        tmp_path,
        {
            "contract.md": CONTRACT,
            "ragnaroq.toml": '[names]\n"Acme Beta Group" = ["Acme Ltd", "Beta Corp"]\n',
        },
        {"contract.md": ([], [ACME, BETA])},
    )
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert report.parties == RoleScore(right=0, wrong=1, labelled=2, covered=0)
    (wrong,) = report.wrong
    assert wrong["value"] == "Acme Beta Group" and "acme" in wrong["reason"] and "beta" in wrong["reason"]
    assert wrong["ids"] == ["acme", "beta"]
    assert [m["id"] for m in report.missed] == ["acme", "beta"]


def test_a_merge_of_spellings_of_one_entity_is_right(tmp_path):
    """[names] joining two spellings that the labels give to one id is no wrong merge."""
    spelled = entity("acme", "Acme Ltd", "Acme Limited Company")
    root, labels = make(
        tmp_path,
        {"contract.md": CONTRACT, "ragnaroq.toml": '[names]\n"Acme Limited Company" = ["Acme Ltd"]\n'},
        {"contract.md": ([], [spelled, BETA])},
    )
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert report.parties == RoleScore(right=2, wrong=0, labelled=2, covered=2)


def test_a_group_that_stands_for_one_entity_in_two_documents_is_right_in_both(tmp_path):
    root, labels = make(
        tmp_path,
        {
            "a.md": CONTRACT,
            "b.md": "Resale Agreement\n\nThis Agreement is made between Acme Ltd and Delta Ltd.\n" + EXECUTED,
        },
        {"a.md": ([], [ACME, BETA]), "b.md": ([], [ACME, DELTA])},
    )
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert report.parties == RoleScore(right=4, wrong=0, labelled=4, covered=4)


def test_proposals_are_scored_but_never_count_toward_the_gate(tmp_path):
    """A name no rule backs is a proposal: a right one and a wrong one, and neither is a value on a chunk."""
    root, labels = make(
        tmp_path,
        {
            "unbacked.md": UNBACKED,
            "other.md": "Supply Notes\n\nDelta Ltd will supply the goods.\n",
        },
        {"unbacked.md": ([], [ACME]), "other.md": ([], [GAMMA])},
    )
    report = run_names(root, labels, Config(), FakeNamer(lambda t: reply(parties=["Acme Ltd", "Delta Ltd"])))
    assert report.parties == RoleScore(
        right=0, wrong=0, labelled=2, covered=0, proposals_right=1, proposals_wrong=1
    )
    assert report.wrong == []


def test_the_names_the_model_gave_that_are_not_in_the_text_are_counted(small):
    root, labels = small
    seen = lambda t: [n for n in ("Acme Ltd", "Beta Corp") if n in t]  # noqa: E731
    report = run_names(root, labels, Config(), FakeNamer(lambda t: reply(parties=[*seen(t), "Ghost Inc"])))
    assert report.unquoted == 3  # one in each of the three documents the model read
    assert report.wrong == []


def test_the_seconds_are_the_read_times_of_the_documents_the_model_was_asked(small):
    root, labels = small
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert len(report.seconds) == 3  # every document has a place the model was asked about
    shown = report.seconds_summary()
    assert shown["maximum"] == max(report.seconds) and shown["median"] >= min(report.seconds)
    assert shown["p95"] <= shown["maximum"]


def keep_state(monkeypatch) -> dict[str, dict]:
    """Spy on the private copy's index: for each file, its stored `names.json` and `metadata.json`, read
    before the copy is removed."""
    from ragnaroq import nameeval
    from ragnaroq.semantic.stage import Cached

    stored: dict[str, dict] = {}
    real = nameeval.folder.index

    def spy(target, config, **kwargs):
        report = real(target, config, **kwargs)
        for entry in report.manifest.files:
            where = Path(target) / nameeval.folder.STATE / "files" / entry.file_id
            stored[entry.path] = {
                "cached": Cached.from_json((where / "names.json").read_bytes()),
                "metadata": json.loads((where / "metadata.json").read_text(encoding="utf8")),
            }
        return report

    monkeypatch.setattr(nameeval.folder, "index", spy)
    return stored


def test_a_document_the_model_timed_out_on_keeps_its_seconds(small, monkeypatch, tmp_path):
    from ragnaroq.semantic.stage import ReaderTimeout

    root, labels = small
    stored = keep_state(monkeypatch)

    def answer(text):
        if "Central Board of Direct Taxes" in text:
            raise ReaderTimeout("too slow")  # the reader's timeout, which the stage handles
        return say(text)

    namer = FakeNamer(answer)
    report = run_names(root, labels, Config(), namer)
    assert len(namer.calls) == 3
    timed_out = stored["notice.md"]["cached"]
    assert timed_out.failure == "timeout" and timed_out.reply is None
    assert [f["rule"] for f in stored["notice.md"]["metadata"]["flags"]] == ["names.timeout"]
    # one entry for each document asked, the timed-out one too, in path order
    assert report.seconds == [stored[path]["cached"].seconds for path in sorted(stored)]
    assert len(report.seconds) == 3 and timed_out.seconds in report.seconds
    files = write_names(report, tmp_path / "out")
    assert "Seconds per document asked (3)" in files["markdown"].read_text(encoding="utf8")
    assert len(json.loads(files["json"].read_text(encoding="utf8"))["seconds"]) == 3


def test_unquoted_counts_names_not_documents_and_reads_the_message_the_stage_wrote(small, monkeypatch):
    from ragnaroq import nameeval

    root, labels = small
    stored = keep_state(monkeypatch)

    def answer(text):
        if "Beta Corp" in text:  # the contract: two names that are not in its text
            return reply(parties=["Acme Ltd", "Beta Corp", "Ghost Inc", "Phantom Ltd"])
        return say(text)

    report = run_names(root, labels, Config(), FakeNamer(answer))
    assert report.unquoted == 2  # two names, in one document
    assert report.wrong == []
    (message,) = [
        f["message"] for f in stored["contract.md"]["metadata"]["flags"] if f["rule"] == "names.unquoted"
    ]
    found = nameeval._UNQUOTED.match(message)
    assert found is not None and found.group(1) == "2", message
    others = [f for path in ("notice.md", "plain.md") for f in stored[path]["metadata"]["flags"]]
    assert not any(f["rule"] == "names.unquoted" for f in others)


def test_seconds_summary_of_a_known_list():
    report = NamesReport(RoleScore(), RoleScore(), 0, [float(n) for n in range(1, 21)], "m", [], [], {})
    assert report.seconds_summary() == {"median": 10.5, "p95": 19.0, "maximum": 20.0}
    report.seconds = []
    assert report.seconds_summary() is None
    report.seconds = [3.0]
    assert report.seconds_summary() == {"median": 3.0, "p95": 3.0, "maximum": 3.0}


# --- files that were not read --------------------------------------------------------------------------------


def test_a_labelled_path_that_is_not_in_the_folder_or_not_read_is_unread(tmp_path):
    root, labels = make(
        tmp_path,
        {"contract.md": CONTRACT, "broken.pdf": b"%PDF-1.4 this is not a pdf"},
        {
            "contract.md": ([], [ACME, BETA]),
            "gone.md": ([], [GAMMA]),
            "broken.pdf": ([ACME], []),
        },
    )
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert set(report.unread) == {"gone.md", "broken.pdf"}
    assert report.unread["gone.md"] == "not in the folder"
    assert report.unread["broken.pdf"]
    # what could not be read is labelled and not covered
    assert report.parties.labelled == 3 and report.parties.covered == 2
    assert {m["path"] for m in report.missed} == {"gone.md", "broken.pdf"}
    assert report.wrong == []


def test_a_skipped_labelled_file_is_unread(tmp_path):
    root, labels = make(tmp_path, {"data.bin": b"\x00\x01\x02" * 50}, {"data.bin": ([], [ACME])})
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert list(report.unread) == ["data.bin"]


def test_run_names_indexes_a_private_copy_trusting_native_lines(small, monkeypatch):
    from ragnaroq import nameeval

    root, labels = small
    seen = {}
    real = nameeval.folder.index

    def spy(target, config, **kwargs):
        seen.update(target=Path(target), config=config, kwargs=kwargs, files=snapshot(Path(target)))
        return real(target, config, **kwargs)

    monkeypatch.setattr(nameeval.folder, "index", spy)
    config = Config()
    namer = FakeNamer(say)
    run_names(root, labels, config, namer)
    assert seen["target"] != root and not seen["target"].exists()  # a temporary copy, removed afterwards
    assert seen["config"].policy.accept_native_without_crosscheck is True
    assert config.policy.accept_native_without_crosscheck is False
    assert seen["kwargs"]["engines"] == [] and seen["kwargs"]["namer"] is namer
    assert seen["files"] == snapshot(root)


def test_a_stale_state_in_the_given_folder_is_not_reused(small):
    root, labels = small
    from ragnaroq import folder

    folder.index(root, Config(), engines=[], namer=FakeNamer(lambda t: reply(parties=["Gamma Corp"])))
    before = snapshot(root)
    namer = FakeNamer(say)
    report = run_names(root, labels, Config(), namer)
    assert len(namer.calls) == 3 and report.wrong == []  # the model was asked again, from scratch
    assert snapshot(root) == before


def test_the_tuning_set_runs_with_a_model_that_names_nothing(tmp_path):
    base = Path(__file__).parent.parent / "references" / "names"
    report = run_names(base / "tuning", base / "tuning.labels.jsonl", Config(), FakeNamer(reply()))
    labels = load_labels(base / "tuning.labels.jsonl")
    assert report.issuer.labelled == sum(len(label.issuer) for label in labels)
    assert report.parties.labelled == sum(len(label.parties) for label in labels)
    assert report.wrong == [] and report.issuer.covered == 0 and report.parties.covered == 0


# --- the report files ----------------------------------------------------------------------------------------


def wrong_report(small):
    """Beta Corp is on contract.md's chunks, but the labels give that document only Acme Ltd."""
    root, labels = small
    rows = [json.loads(line) for line in labels.read_text(encoding="utf8").splitlines()]
    rows[0]["parties"] = [ACME]
    labels.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
    return run_names(
        root,
        labels,
        Config(),
        FakeNamer(lambda t: reply(parties=["Acme Ltd", "Beta Corp"] if "Acme" in t else [])),
    )


def test_write_names_writes_json_and_a_plain_report(small, tmp_path):
    report = wrong_report(small)
    files = write_names(report, tmp_path / "out")
    assert set(files) == {"json", "markdown"}
    assert files["json"].name == "names.json" and files["markdown"].name == "names.md"
    data = json.loads(files["json"].read_text(encoding="utf8"))
    assert data["model"] == "fake fake 1" and data["trust_native"] is True
    assert data["issuer"] == {
        "right": 0, "wrong": 0, "labelled": 1, "covered": 0, "coverage": 0.0,
        "proposals_right": 0, "proposals_wrong": 0,
    }  # fmt: skip
    assert (
        data["parties"]["right"] == 1 and data["parties"]["wrong"] == 1 and data["parties"]["coverage"] == 1.0
    )
    assert data["wrong"][0]["value"] == "Beta Corp" and data["missed"][0]["id"] == "cbdt"
    assert data["seconds"] == report.seconds and data["seconds_summary"]["maximum"] == max(report.seconds)
    assert data["unquoted"] == 0 and data["unread"] == {}
    text = files["markdown"].read_text(encoding="utf8")
    assert "scored with --trust-native" in text and "fake fake 1" in text
    assert "commit" in text.lower()
    for word in ("Issuer", "Parties", "right", "wrong", "labelled", "covered", "coverage", "proposals"):
        assert word in text
    assert "Wrong values" in text and "Beta Corp" in text and "Missed" in text


def test_the_report_files_are_the_same_for_the_same_run(small, tmp_path):
    first = write_names(wrong_report(small), tmp_path / "one")
    second = write_names(wrong_report(small), tmp_path / "two")

    def without_seconds(path):
        data = json.loads(path.read_text(encoding="utf8"))
        data.pop("seconds"), data.pop("seconds_summary")
        return data

    assert without_seconds(first["json"]) == without_seconds(second["json"])
    text = first["markdown"].read_text(encoding="utf8")
    assert [line for line in text.splitlines() if "second" not in line.lower()] == [
        line
        for line in second["markdown"].read_text(encoding="utf8").splitlines()
        if "second" not in line.lower()
    ]


def test_write_names_lists_unread_files(tmp_path):
    report = NamesReport(RoleScore(), RoleScore(), 3, [], "m 1", [], [], {"gone.md": "not in the folder"})
    files = write_names(report, tmp_path)
    text = files["markdown"].read_text(encoding="utf8")
    assert "gone.md" in text and "not in the folder" in text and "Not read" in text
    assert "coverage" in text
    assert json.loads(files["json"].read_text(encoding="utf8"))["issuer"]["coverage"] is None


# --- the command ---------------------------------------------------------------------------------------------


class Stand:
    """What `LocalNamer` is patched to (ruling R4)."""

    def __init__(self, answer=say, check_error=None):
        self.namer = FakeNamer(answer)
        self.check_error, self.made, self.checked = check_error, [], 0

    def __call__(self, model_dir=None, download=False, **kwargs):
        self.made.append({"model_dir": model_dir, "download": download, **kwargs})
        stand = self

        def check():
            stand.checked += 1
            if stand.check_error is not None:
                raise stand.check_error

        self.namer.check = check
        return self.namer


@pytest.fixture
def stand(monkeypatch):
    made = Stand()
    monkeypatch.setattr("ragnaroq.semantic.namer.LocalNamer", made)
    return made


def test_the_evaluate_command_writes_the_names_report_and_exits_1_on_a_wrong_value(
    stand, small, tmp_path, capsys
):
    root, labels = small
    labels.write_text(
        json.dumps({"path": "contract.md", "issuer": [], "parties": [ACME]}) + "\n", encoding="utf8"
    )  # Beta Corp is on the chunks and not labelled for the document
    out = tmp_path / "out"
    code = main(["evaluate", str(root), "--names", str(labels), "--out", str(out)])
    assert code == 1
    assert (out / "names.json").is_file() and (out / "names.md").is_file()
    shown = json.loads(capsys.readouterr().out)
    assert shown["parties"]["wrong"] == 1 and shown["files"]["json"] == str(out / "names.json")
    assert json.loads((out / "names.json").read_text(encoding="utf8"))["wrong"][0]["value"] == "Beta Corp"
    assert stand.checked == 1 and len(stand.made) == 1


def test_the_evaluate_command_exits_0_when_nothing_is_wrong_and_every_file_was_read(stand, small, tmp_path):
    root, labels = small
    assert main(["evaluate", str(root), "--names", str(labels), "--out", str(tmp_path / "o")]) == 0


def test_the_evaluate_command_exits_1_for_a_labelled_file_that_was_not_read(stand, tmp_path, capsys):
    root, labels = make(
        tmp_path, {"contract.md": CONTRACT}, {"contract.md": ([], [ACME]), "gone.md": ([], [BETA])}
    )
    code = main(["evaluate", str(root), "--names", str(labels), "--out", str(tmp_path / "o")])
    assert code == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["unread"] == ["gone.md"]
    assert "gone.md was not read: not in the folder" in captured.err


def test_the_evaluate_command_passes_the_model_switches_and_limits(stand, small, tmp_path):
    root, labels = small
    code = main(
        [
            "evaluate",
            str(root),
            "--names",
            str(labels),
            "--out",
            str(tmp_path / "o"),
            "--semantic-models",
            "/models",
            "--semantic-download",
            "--semantic-seconds",
            "30",
            "--semantic-budget",
            "0",
        ]  # fmt: skip
    )
    assert stand.made == [{"model_dir": "/models", "download": True}]
    assert code == 0  # a spent budget names nothing: the labelled values are not covered, none is wrong
    data = json.loads((tmp_path / "o" / "names.json").read_text(encoding="utf8"))
    assert data["wrong"] == [] and data["parties"]["covered"] == 0 and stand.namer.calls == []


def test_semantic_is_not_ignored_when_names_is_given(stand, small, tmp_path, capsys):
    root, labels = small
    main(["evaluate", str(root), "--names", str(labels), "--out", str(tmp_path / "o"), "--semantic"])
    assert "has no effect" not in capsys.readouterr().err
    assert len(stand.made) == 1


def test_missing_model_files_stop_the_evaluation_with_exit_1(monkeypatch, small, tmp_path, capsys):
    root, labels = small
    broken = Stand(
        check_error=EngineUnavailable("The names model files are missing; pass --semantic-download.")
    )
    monkeypatch.setattr("ragnaroq.semantic.namer.LocalNamer", broken)
    code = main(["evaluate", str(root), "--names", str(labels), "--out", str(tmp_path / "o")])
    assert code == 1
    assert "--semantic-download" in json.loads(capsys.readouterr().err)["error"]
    assert broken.namer.calls == [] and not (tmp_path / "o" / "names.json").exists()


def test_a_bad_labels_file_stops_the_evaluation_with_its_line(stand, small, tmp_path, capsys):
    root, labels = small
    labels.write_text('{"path": "a.md", "issuer": []}\n', encoding="utf8")
    code = main(["evaluate", str(root), "--names", str(labels), "--out", str(tmp_path / "o")])
    assert code == 1
    assert "line 1: missing field 'parties'" in json.loads(capsys.readouterr().err)["error"]
    assert stand.namer.calls == []


def test_a_missing_labels_file_or_folder_exits_1(stand, small, tmp_path, capsys):
    root, labels = small
    assert (
        main(["evaluate", str(root), "--names", str(tmp_path / "none.jsonl"), "--out", str(tmp_path / "o")])
        == 1
    )
    assert (
        main(["evaluate", str(tmp_path / "nope"), "--names", str(labels), "--out", str(tmp_path / "o")]) == 1
    )
    assert "error" in json.loads(capsys.readouterr().err.splitlines()[-1])


def test_names_is_dispatched_before_chunking(stand, small, tmp_path):
    root, labels = small
    code = main(
        [
            "evaluate",
            str(root),
            "--names",
            str(labels),
            "--chunking",
            str(tmp_path / "q.jsonl"),
            "--out",
            str(tmp_path / "o"),
        ]
    )
    assert (
        code == 0
        and (tmp_path / "o" / "names.md").is_file()
        and not (tmp_path / "o" / "chunking.json").exists()
    )


def test_the_names_switch_is_in_the_help_of_evaluate_and_the_docstring_has_the_exit_code(capsys):
    with pytest.raises(SystemExit):
        main(["evaluate", "--help"])
    assert "--names" in capsys.readouterr().out
    import ragnaroq.cli as cli

    assert "--names" in cli.__doc__


# --- fix round 1 (R24): the value's own spelling, load errors, and tests for rules that had none ---------------


def test_a_value_whose_own_spelling_no_label_lists_is_wrong(tmp_path):
    """[names] "Zeta Inc" = ["Acme Ltd"]: the group stands for acme alone, but "Zeta Inc" is no spelling the
    labels list for acme (R24)."""
    root, labels = make(
        tmp_path,
        {"contract.md": CONTRACT, "ragnaroq.toml": '[names]\n"Zeta Inc" = ["Acme Ltd"]\n'},
        {"contract.md": ([], [ACME, BETA])},
    )
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert report.parties == RoleScore(right=1, wrong=1, labelled=2, covered=1)
    (wrong,) = report.wrong
    assert wrong["value"] == "Zeta Inc" and wrong["ids"] == ["acme"] and "spelling" in wrong["reason"]
    assert [m["id"] for m in report.missed] == ["acme"]


def test_a_value_spelled_as_another_entitys_label_is_wrong(tmp_path):
    """[names] "Beta Corp" = ["Acme Ltd"]: the group holds only acme's spelling, but its name is the label
    of beta (on another file), so the value is no spelling of acme (R24: key(V) must be a label key of e)."""
    root, labels = make(
        tmp_path,
        {
            "c.md": "Services Agreement\n\nThis Agreement is made between Acme Ltd and Delta Ltd.\n"
            + EXECUTED,
            "ragnaroq.toml": '[names]\n"Beta Corp" = ["Acme Ltd"]\n',
        },
        {"c.md": ([], [ACME, DELTA]), "x.md": ([], [BETA])},
    )
    report = run_names(root, labels, Config(), FakeNamer(lambda t: reply(parties=["Acme Ltd", "Delta Ltd"])))
    assert {w["value"] for w in report.wrong} == {"Beta Corp"}
    assert report.parties.right == 1 and report.parties.wrong == 1


HOLDINGS = "Resale Agreement\n\nThis Agreement is made between Acme Holdings Ltd and Delta Ltd.\n" + EXECUTED


def _acme_and_holdings(tmp_path, group):
    """Acme Ltd and Acme Holdings Ltd (backed in two documents) joined by a [names] table into one group
    named `group`; the labels list only "Acme Ltd" for acme."""
    others = [n for n in ("Acme Ltd", "Beta Corp", "Acme Holdings Ltd", "Delta Ltd")]
    root, labels = make(
        tmp_path,
        {
            "contract.md": CONTRACT,
            "other.md": HOLDINGS,
            "ragnaroq.toml": f'[names]\n"{group}" = ["Acme Ltd", "Acme Holdings Ltd"]\n',
        },
        {"contract.md": ([], [ACME, BETA]), "other.md": ([], [ACME, DELTA])},
    )
    return run_names(
        root, labels, Config(), FakeNamer(lambda t: reply(parties=[n for n in others if n in t]))
    )


def test_a_group_named_by_an_unlabelled_longer_variant_is_wrong(tmp_path):
    report = _acme_and_holdings(tmp_path, "Acme Holdings Ltd")
    assert {(w["path"], w["value"]) for w in report.wrong} == {
        ("contract.md", "Acme Holdings Ltd"),
        ("other.md", "Acme Holdings Ltd"),
    }
    assert all(w["ids"] == ["acme"] and "spelling" in w["reason"] for w in report.wrong)
    assert report.parties.right == 2 and report.parties.covered == 2  # Beta Corp and Delta Ltd


def test_a_labelled_value_whose_group_also_holds_an_unlabelled_variant_is_right(tmp_path):
    report = _acme_and_holdings(tmp_path, "Acme Ltd")
    assert report.wrong == []
    assert report.parties == RoleScore(right=4, wrong=0, labelled=4, covered=4)


def test_a_proposal_is_scored_by_the_same_rule(tmp_path):
    """The group named "Zeta Inc" stands for acme alone, but no label lists that spelling: the proposal that
    would carry it is wrong, as the value on contract.md is."""
    root, labels = make(
        tmp_path,
        {
            "contract.md": CONTRACT,
            "unbacked.md": UNBACKED,
            "ragnaroq.toml": '[names]\n"Zeta Inc" = ["Acme Ltd"]\n',
        },
        {"contract.md": ([], [ACME, BETA]), "unbacked.md": ([], [ACME])},
    )
    report = run_names(root, labels, Config(), FakeNamer(say))
    assert (report.parties.proposals_right, report.parties.proposals_wrong) == (0, 1)


# load errors never come without a line number


def labels_bytes(tmp_path, data: bytes):
    path = tmp_path / "l.jsonl"
    path.write_bytes(data)
    return path


GOOD = json.dumps({"path": "first.md", "issuer": [], "parties": []}).encode()


def test_a_line_that_is_not_utf8_names_its_line(tmp_path):
    path = labels_bytes(tmp_path, GOOD + b"\n" + b'{"path": "b\xff.md"}\n')
    with pytest.raises(ValueError, match=r"^line 2: not UTF-8"):
        load_labels(path)


def test_lines_are_split_on_newline_only(tmp_path):
    """U+2028 and U+0085 are valid inside a JSON string and are no line breaks here."""
    odd = json.dumps({"path": "a b\x85c.md", "issuer": [], "parties": []}, ensure_ascii=False)
    path = labels_bytes(tmp_path, odd.encode() + b"\n" + b"{oops\n")
    with pytest.raises(ValueError, match=r"^line 2: not valid JSON"):
        load_labels(path)
    path.write_bytes(odd.encode() + b"\n")
    assert load_labels(path)[0].path == "a b\x85c.md"


def test_a_deeply_nested_line_names_its_line(tmp_path):
    path = labels_bytes(tmp_path, GOOD + b"\n" + b"[" * 200000 + b"\n")
    with pytest.raises(ValueError, match=r"^line 2: nested too deeply"):
        load_labels(path)


def test_a_huge_number_names_its_line(tmp_path):
    path = labels_bytes(tmp_path, GOOD + b"\n" + b'{"path": ' + b"9" * 6000 + b"}\n")
    with pytest.raises(ValueError, match=r"^line 2: "):
        load_labels(path)


@pytest.mark.parametrize("where", ["path", "id", "name"])
def test_a_lone_surrogate_is_refused_naming_its_line(tmp_path, where):
    row = {"path": "a.md", "issuer": [], "parties": [entity("acme", "Acme Ltd")]}
    text = json.dumps(row)
    bad = {"path": "a.md", "id": "acme", "name": "Acme Ltd"}[where]
    path = labels_bytes(
        tmp_path, (GOOD + b"\n" + text.replace(f'"{bad}"', '"' + bad[:2] + "\\ud800" + '"').encode() + b"\n")
    )
    # the same file with a second row: the first is fine, the second names its line
    with pytest.raises(ValueError, match=r"^line 2: "):
        load_labels(path)


def test_a_labels_file_that_is_not_utf8_gives_an_error_line_and_no_traceback(stand, small, tmp_path, capsys):
    root, labels = small
    labels.write_bytes(GOOD + b"\n" + b"\xff\xfe\n")
    code = main(["evaluate", str(root), "--names", str(labels), "--out", str(tmp_path / "o")])
    assert code == 1
    assert "line 2: not UTF-8" in json.loads(capsys.readouterr().err)["error"]
    assert stand.namer.calls == []


def test_write_names_never_raises_on_a_label_name(tmp_path):
    """What load_labels lets through can be written: names with quotes, newlines and non-ASCII letters."""
    odd = entity("odd", 'Zoë "Quoted"   Ltd\\')
    path = tmp_path / "l.jsonl"
    path.write_text(json.dumps({"path": "é.md", "issuer": [], "parties": [odd]}) + "\n", encoding="utf8")
    (label,) = load_labels(path)
    report = NamesReport(
        RoleScore(),
        RoleScore(labelled=1),
        0,
        [],
        "m 1",
        [],
        [{"path": label.path, "role": "parties", "id": "odd", "names": list(label.parties[0].names)}],
        {label.path: "not in the folder"},
    )
    files = write_names(report, tmp_path / "out")
    assert json.loads(files["json"].read_text(encoding="utf8"))["missed"][0]["names"] == list(
        label.parties[0].names
    )


# the rules that had no test that fails without them


def test_an_unread_labelled_file_alone_makes_exit_1(stand, tmp_path, capsys):
    """Every value the fake names is labelled for contract.md, so the unread file is the only cause."""
    root, labels = make(
        tmp_path,
        {"contract.md": CONTRACT},
        {"contract.md": ([], [ACME, BETA]), "gone.md": ([], [GAMMA])},
    )
    code = main(["evaluate", str(root), "--names", str(labels), "--out", str(tmp_path / "o")])
    shown = json.loads(capsys.readouterr().out)
    assert shown["parties"]["wrong"] == 0 and shown["issuer"]["wrong"] == 0
    assert shown["unread"] == ["gone.md"] and code == 1


def test_the_given_folders_state_is_not_copied(tmp_path, monkeypatch):
    """A state made with the trusted config run_names uses would be reused if it were copied, and the model
    would not be asked."""
    from dataclasses import replace

    from ragnaroq import folder

    root, labels = make(tmp_path, {"contract.md": CONTRACT}, {"contract.md": ([], [ACME, BETA])})
    config = Config()
    trusted = replace(config, policy=replace(config.policy, accept_native_without_crosscheck=True))
    folder.index(root, trusted, engines=[], namer=FakeNamer(say))
    assert (root / ".ragnaroq").is_dir()
    namer = FakeNamer(say)
    report = run_names(root, labels, config, namer)
    assert len(namer.calls) == 1 and len(report.seconds) == 1


def test_a_proposal_listed_twice_is_scored_once(tmp_path):
    """The master metadata lists a (path, role, text) once per run; if a file lists it twice it counts once.
    Scored from a hand-made state, since the names stage never writes the same proposal twice."""
    from ragnaroq.nameeval import _score

    proposal = {
        "path": "unbacked.md",
        "role": "party",
        "text": "Acme Ltd",
        "group": "Acme Ltd",
        "reason": "r",
        "cite": "lines 3-3",
        "confirm": "c",
    }
    (tmp_path / "chunks.jsonl").write_text("", encoding="utf8")
    (tmp_path / "metadata.json").write_text(
        json.dumps({"names": [], "proposals": [proposal, dict(proposal, cite="lines 5-5")]}), encoding="utf8"
    )
    labels = [Label("unbacked.md", (), (Entity("acme", ("Acme Ltd",)),))]
    scores, wrong, _, _ = _score(tmp_path, labels, [])
    assert (scores["parties"].proposals_right, scores["parties"].proposals_wrong) == (1, 0) and wrong == []


def test_a_symlink_in_the_folder_is_copied_as_a_link_not_followed_out_of_it(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text(CONTRACT, encoding="utf8")
    root, labels = make(tmp_path, {"plain.md": PLAIN}, {"plain.md": ([], [])})
    (root / "link.md").symlink_to(outside / "secret.md")
    namer = FakeNamer(say)
    report = run_names(root, labels, Config(), namer)
    assert report.parties.right == 0 and report.parties.wrong == 0
    assert not any("Acme Ltd" in call for call in map(str, namer.calls))
