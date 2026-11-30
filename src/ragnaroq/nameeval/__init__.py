"""Measure the names stage: score the issuer and parties on a folder's chunks against hand-written labels.

The gate is soundness first: a wrong value must never score right. A chunk value names a group of the
folder's master metadata; the group stands for the labelled entities whose names are among its variants, and
the value is right only when that is exactly one entity and the entity is one the labels give this document in
this role. A wrong merge (two entities in one group), a name with no label and an entity of another document
or role are all wrong.
"""

import json
import math
import re
import shutil
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from .. import folder
from ..config import Config
from ..jsonl import has_lone_surrogate, read_rows
from ..semantic.groups import key
from ..semantic.stage import Cached, NameReader, reader_identity

ROLES = ("issuer", "parties")  # the labels' and the chunks' keys; the master metadata says "party"
_MASTER_ROLE = {"issuer": "issuer", "party": "parties"}
_UNQUOTED = re.compile(r"(\d+) names the model gave")
NAMES_LIMIT = 1 << 26  # a names.json or metadata.json larger than this is not read


@dataclass(frozen=True)
class Entity:
    id: str
    names: tuple[str, ...]


@dataclass(frozen=True)
class Label:
    path: str
    issuer: tuple[Entity, ...]
    parties: tuple[Entity, ...]


def _entities(number: int, row: dict, role: str) -> tuple[Entity, ...]:
    value = row[role]
    if not isinstance(value, list):
        raise ValueError(f"line {number}: {role} must be a list")
    found: list[Entity] = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError(f"line {number}: {role}: each entity must be an object with an id and names")
        for field_name in ("id", "names"):
            if field_name not in item:
                raise ValueError(f"line {number}: {role}: missing field {field_name!r}")
        id_, names = item["id"], item["names"]
        if not isinstance(id_, str) or not id_.strip():
            raise ValueError(f"line {number}: {role}: empty id")
        if has_lone_surrogate(id_):
            raise ValueError(f"line {number}: {role}: id holds a character that is not text")
        if not isinstance(names, list) or not names:
            raise ValueError(f"line {number}: {role}: no names for id {id_!r}")
        for name in names:
            if not isinstance(name, str):
                raise ValueError(f"line {number}: {role}: a name must be a string")
            if has_lone_surrogate(name):
                raise ValueError(f"line {number}: {role}: a name holds a character that is not text")
            if not key(name).strip(" ") or not any(c.isalnum() for c in name):
                raise ValueError(f"line {number}: {role}: a name with no letter or digit")
        if any(entity.id == id_ for entity in found):
            raise ValueError(f"line {number}: {role}: id {id_!r} twice")
        found.append(Entity(id_, tuple(names)))
    return tuple(found)


def load_labels(path: Path) -> list[Label]:
    """The labels, one JSON object per line. A mistake raises `ValueError` starting `line N:`. One name `key`
    (case, punctuation and the written-out legal suffix folded) under two ids is an error naming both lines."""
    labels: list[Label] = []
    paths: dict[str, int] = {}
    owners: dict[str, tuple[str, int]] = {}  # name key -> (id, line)
    for number, row in read_rows(path):
        if not isinstance(row, dict):
            raise ValueError(f"line {number}: expected a JSON object")
        for name in ("path", *ROLES):
            if name not in row:
                raise ValueError(f"line {number}: missing field {name!r}")
        if not isinstance(row["path"], str):
            raise ValueError(f"line {number}: path must be a string")
        if not row["path"].split():
            raise ValueError(f"line {number}: empty path")
        if has_lone_surrogate(row["path"]):
            raise ValueError(f"line {number}: path holds a character that is not text")
        if row["path"] in paths:
            raise ValueError(
                f"line {number}: {row['path']!r} is already labelled on line {paths[row['path']]}"
            )
        paths[row["path"]] = number
        label = Label(row["path"], _entities(number, row, "issuer"), _entities(number, row, "parties"))
        for entity in (*label.issuer, *label.parties):
            for name in entity.names:
                owner, first = owners.setdefault(key(name), (entity.id, number))
                if owner != entity.id:
                    raise ValueError(
                        f"line {number}: the name {name!r} is under id {entity.id!r} here and under id "
                        f"{owner!r} on line {first}"
                    )
        labels.append(label)
    return labels


@dataclass
class RoleScore:
    right: int = 0  # values on chunks that name the labelled entity
    wrong: int = 0  # values on chunks that do not
    labelled: int = 0  # labelled entities
    covered: int = 0  # labelled entities some right value names
    proposals_right: int = 0
    proposals_wrong: int = 0

    @property
    def coverage(self) -> float | None:
        """The share of labelled entities that reached a chunk; None when nothing is labelled."""
        return self.covered / self.labelled if self.labelled else None


@dataclass
class NamesReport:
    issuer: RoleScore
    parties: RoleScore
    unquoted: int  # names the model gave that are not in the text it read
    seconds: list[float]  # the model's read time of each document it was asked about, in path order
    model: str
    wrong: list[dict]
    missed: list[dict]
    unread: dict[str, str] = field(default_factory=dict)  # labelled path -> why it was not read

    def seconds_summary(self) -> dict[str, float] | None:
        """Median, 95th percentile (nearest rank) and maximum of `seconds`; None when the model read nothing."""
        if not self.seconds:
            return None
        ordered = sorted(self.seconds)
        middle = len(ordered) // 2
        median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
        return {
            "median": median,
            "p95": ordered[max(math.ceil(0.95 * len(ordered)) - 1, 0)],
            "maximum": ordered[-1],
        }


def _read_json(path: Path):
    """A small JSON file of the run's own, or None."""
    try:
        if path.stat().st_size > NAMES_LIMIT:
            return None
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return None


def _chunk_values(state: Path) -> dict[tuple[str, str], set[str]]:
    """(path, role) -> the distinct non-empty values on any of the document's chunks."""
    found: dict[tuple[str, str], set[str]] = {}
    for line in (state / "chunks.jsonl").read_text(encoding="utf8").splitlines():
        if not line.strip():
            continue
        meta = json.loads(line).get("metadata", {})
        for role in ROLES:
            for value in meta.get(role) or []:
                if isinstance(value, str) and value:
                    found.setdefault((meta["path"], role), set()).add(value)
    return found


def _score(state: Path, labels: list[Label], entries) -> tuple[dict, list, list, dict]:
    owners: dict[str, str] = {}  # every label name's key -> its entity id
    entities: dict[str, dict[str, dict[str, Entity]]] = {}  # path -> role -> id -> entity
    for label in labels:
        for role in ROLES:
            mine = entities.setdefault(label.path, {}).setdefault(role, {})
            for entity in getattr(label, role):
                mine[entity.id] = entity
                for name in entity.names:
                    owners[key(name)] = entity.id

    master = json.loads((state / "metadata.json").read_text(encoding="utf8"))
    variants: dict[str, set[str]] = {}  # group name -> the ids of its variants that are labelled
    for group in master.get("names", []):
        ids = variants.setdefault(group["name"], set())
        ids.update(owners[key(v)] for v in group["variants"] if key(v) in owners)

    def judge(path: str, role: str, value: str, ids: set[str]) -> str | None:
        """None when `value`, standing for the labelled `ids`, is right for this document and role, else why
        not (R24): the ids are exactly one, the entity is the document's in this role, and the value's own
        spelling is one the labels list for that entity."""
        mine = entities.get(path, {}).get(role, {})
        if not ids:
            return "the name is under no label id"
        if len(ids) > 1:
            return f"the group merges ids {', '.join(sorted(ids))}"
        (only,) = ids
        if not mine:
            return "the document has no entity in this role in the labels"
        if only not in mine:
            return f"id {only!r} is not an entity of this document in this role"
        if owners.get(key(value)) != only:
            return f"the spelling is not one the labels list for id {only!r}"
        return None

    scores = {role: RoleScore() for role in ROLES}
    wrong: list[dict] = []
    right: dict[tuple[str, str], set[str]] = {}
    for (path, role), values in sorted(_chunk_values(state).items()):
        for value in sorted(values):
            ids = variants.get(value, set())
            why = judge(path, role, value, ids)
            if why is None:
                scores[role].right += 1
                right.setdefault((path, role), set()).update(ids)
            else:
                scores[role].wrong += 1
                wrong.append({"path": path, "role": role, "value": value, "reason": why, "ids": sorted(ids)})

    seen: set[tuple[str, str, str]] = set()
    for item in master.get("proposals", []):
        role = _MASTER_ROLE.get(item["role"])
        if role is None or (item["path"], role, item["text"]) in seen:
            continue
        seen.add((item["path"], role, item["text"]))
        if item["group"] in variants:
            spelled, ids = item["group"], variants[item["group"]]
        else:
            spelled, ids = (
                item["text"],
                ({owners[key(item["text"])]} if key(item["text"]) in owners else set()),
            )
        if judge(item["path"], role, spelled, ids) is None:
            scores[role].proposals_right += 1
        else:
            scores[role].proposals_wrong += 1

    unread: dict[str, str] = {}
    present = {entry.path: entry for entry in entries}
    missed: list[dict] = []
    for label in labels:
        entry = present.get(label.path)
        if entry is None:
            unread[label.path] = "not in the folder"
        elif entry.status in ("failed", "skipped"):
            unread[label.path] = (entry.error or entry.skipped or entry.rule or entry.status).strip()
        for role in ROLES:
            for entity in getattr(label, role):
                scores[role].labelled += 1
                if entity.id in right.get((label.path, role), ()):
                    scores[role].covered += 1
                else:
                    missed.append(
                        {"path": label.path, "role": role, "id": entity.id, "names": list(entity.names)}
                    )
    missed.sort(key=lambda m: (m["path"], m["role"], m["id"]))
    return scores, wrong, missed, unread


def _model_times(state: Path, entries) -> tuple[list[float], int]:
    """The read seconds of the documents the model was asked, and the total of names it gave that the text
    did not hold (`names.unquoted`)."""
    seconds: list[float] = []
    unquoted = 0
    for entry in sorted(entries, key=lambda e: e.path):
        where = state / "files" / entry.file_id
        try:
            cached = (
                Cached.from_json((where / "names.json").read_bytes())
                if (where / "names.json").is_file()
                else None
            )
        except OSError:
            cached = None
        if cached is not None and (cached.reply is not None or cached.failure == "timeout"):
            seconds.append(cached.seconds)
        meta = _read_json(where / "metadata.json")
        for flag in (meta or {}).get("flags", []):
            if isinstance(flag, dict) and flag.get("rule") == "names.unquoted":
                found = _UNQUOTED.match(str(flag.get("message", "")))
                unquoted += int(found.group(1)) if found else 1
    return seconds, unquoted


def run_names(folder_path: Path, labels: Path, config: Config, namer: NameReader) -> NamesReport:
    """Index a private copy of the folder with `namer` (scored under `--trust-native`, plan deviation 11) and
    score the chunks it wrote against the labels. The given folder is never written."""
    root = Path(folder_path)
    if not root.is_dir():
        raise ValueError(f"{root} is not a folder.")
    wanted = load_labels(labels)
    trusted = replace(config, policy=replace(config.policy, accept_native_without_crosscheck=True))
    with tempfile.TemporaryDirectory(prefix="ragnaroq-names-") as scratch:
        copy = Path(scratch) / "folder"
        # a stale `.ragnaroq` is left out, so every document is read and named in this run
        shutil.copytree(root, copy, symlinks=True, ignore=shutil.ignore_patterns(folder.STATE))
        report = folder.index(copy, trusted, engines=[], namer=namer)
        state = copy / folder.STATE
        entries = report.manifest.files
        scores, wrong, missed, unread = _score(state, wanted, entries)
        seconds, unquoted = _model_times(state, entries)
    return NamesReport(
        issuer=scores["issuer"],
        parties=scores["parties"],
        unquoted=unquoted,
        seconds=seconds,
        model=" ".join(reader_identity(namer)),
        wrong=wrong,
        missed=missed,
        unread=unread,
    )


def _share(score: RoleScore) -> str:
    return "none labelled" if score.coverage is None else f"{score.coverage:.0%}"


def write_names(report: NamesReport, out: Path) -> dict[str, Path]:
    """`names.json` (machine-readable; the same for the same run apart from `seconds`) and `names.md`."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    def role(score: RoleScore) -> dict:
        return {
            "right": score.right,
            "wrong": score.wrong,
            "labelled": score.labelled,
            "covered": score.covered,
            "coverage": score.coverage,
            "proposals_right": score.proposals_right,
            "proposals_wrong": score.proposals_wrong,
        }

    data = {
        "model": report.model,
        "trust_native": True,
        "issuer": role(report.issuer),
        "parties": role(report.parties),
        "unquoted": report.unquoted,
        "seconds": report.seconds,
        "seconds_summary": report.seconds_summary(),
        "wrong": report.wrong,
        "missed": report.missed,
        "unread": report.unread,
    }
    lines = [
        "# Names evaluation",
        "",
        f"Model: {report.model}",
        "These results were scored with --trust-native: lines a text layer gives are accepted without an OCR cross-check.",
        "Commit: not known here (the evaluator does not read the checkout).",
        "",
    ]
    for title, score in (("Issuer", report.issuer), ("Parties", report.parties)):
        lines += [
            f"## {title}",
            "",
            f"- right: {score.right}",
            f"- wrong: {score.wrong}",
            f"- labelled: {score.labelled}",
            f"- covered: {score.covered}",
            f"- coverage: {_share(score)}",
            f"- proposals right: {score.proposals_right}",
            f"- proposals wrong: {score.proposals_wrong}",
            "",
        ]
    lines += [f"Names the model gave that the text does not hold (dropped): {report.unquoted}", ""]
    summary = report.seconds_summary()
    if summary:
        lines += [
            f"Seconds per document asked ({len(report.seconds)}): median {summary['median']:.2f}, "
            f"95th percentile {summary['p95']:.2f}, maximum {summary['maximum']:.2f}",
            "",
        ]
    lines += ["## Wrong values", ""]
    lines += [f"- {w['path']} ({w['role']}): {w['value']!r}: {w['reason']}" for w in report.wrong] or [
        "None."
    ]
    lines += ["", "## Missed", ""]
    lines += [f"- {m['path']} ({m['role']}): {m['id']}: {', '.join(m['names'])}" for m in report.missed] or [
        "None."
    ]
    if report.unread:
        lines += ["", "## Not read", ""]
        lines += [f"- {path}: {why}" for path, why in report.unread.items()]
    json_path, md_path = out / "names.json", out / "names.md"
    json_path.write_text(
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf8"
    )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf8")
    return {"json": json_path, "markdown": md_path}
