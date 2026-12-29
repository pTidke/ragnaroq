# Decisions by a person (D10): plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A person records in `ragnaroq-review.toml` what a flagged line really says, and that line never asks again.

**Architecture:** `decisions.py` reads the file and applies its entries to a judged `Document`; `policy.decide` calls it, so only one place sets verdicts. In a folder run the decisions for a file's content enter its judging key, and the existing action "judged" applies them from the stored `document.json`. `review.py` lists what is open, as commented-out entries.

**Tech Stack:** Python 3.12 or newer, `tomllib`, pydantic models of `model.py`. No new dependency.

**Spec:** [2026-12-29-decisions-by-a-person-design.md](../specs/2026-12-29-decisions-by-a-person-design.md)

## Global Constraints

- The ground rules of `CLAUDE.md`, and its list of closed data.
- No version is raised: `SCHEMA_VERSION`, `RULE_VERSIONS`, `READING_VERSIONS` and `CHUNKING_VERSION` stay. A folder without `ragnaroq-review.toml` gives what 0.7.5 gives, to the byte.
- Identifiers: the file `ragnaroq-review.toml`; the reading source `person`; the rules `person.read`, `person.unreadable`, `person.seen` and `person.checked:KEY`.
- `ragnaroq review` prints every entry commented out.

## Review Focus

- A decision taken out of the file again: the line must be what the rules make of it, with every flag that a reader set. (Task 1)
- The output of `ragnaroq review` appended twice, or appended to a file that has entries: it must stay TOML and accept nothing. (Task 3)
- Text with quotes, backslashes, line breaks, Hindi or a control character in `read` and `page`: it must come back as it was. (Task 3)
- With a third reader: taking out a decision must not make the run read the whole file again. (Task 2)
- An error in the file while an index exists: the run stops, and the index stays as it was. (Task 2)

---

### Task 1: Decisions, and the verdicts they give

**Files:** Create `src/ragnaroq/decisions.py`, `tests/test_decisions.py`. Modify `src/ragnaroq/policy.py`.

**Interfaces (produces):**
- `REVIEW = "ragnaroq-review.toml"`, `PERSON = "person"`, `UNREADABLE = "person.unreadable"`, `SEEN = "person.seen"`, `CHECKED = "person.checked:"`
- `Decision(read: str, page: str | bool, line: int)`, `Decisions(sha256, seen, items: dict[str, Decision], line)` with `key() -> str` (a digest that leaves the line numbers out), frozen
- `Block(path: str, sha256: str, line: int, decisions: int)` and `Reviewed(files: dict[str, Decisions], blocks: list[Block])`
- `load(text: str) -> Reviewed`, raising `DecisionError` with "line N: …"
- `settle(document, decisions) -> list[str]`: why each entry that was not applied was not
- `says(document, key) -> set[str] | None`: what `read` may be for an item, None when there is no such item
- `policy.decide(document, policy, decisions=None) -> list[str]`; `policy.review_reasons` as in the spec

- [ ] Tests for `load`: both headers, repeated blocks where the later entry wins, and each mistake with its line.
- [ ] Tests for `decide` with decisions: each cell of the spec's table, `seen`, an entry that reads otherwise, and that deciding again without them gives the document as it was, to the byte.
- [ ] See them fail, write the code, see them pass, commit.

### Task 2: In a run

**Files:** Modify `folder/files.py` (load it), `folder/keys.py` (`_judging_key(settings, fmt, sha256="")`), `folder/planner.py` (skip the file itself, a reason `DECIDED`), `folder/reading.py`, `folder/settings.py`, `folder/run.py` (load, notes). Test: `tests/test_folder_decisions.py`.

**Interfaces:** consumes Task 1. `settings["decided"]` holds `Reviewed.files`. The judging key is `RULES` or `RULES+DECISIONS`. `DECIDED = "ragnaroq-review.toml has other decisions for it"`.

- [ ] Tests: a decision is applied without reading (`count_reads`), the exit code becomes 0, `--dry-run` says so, the chunk changes and `changes.json` lists it; a fresh run gives the same; taking it out gives the first index again; a renamed file and a copy keep it; other content is noted; a mistake stops the run and leaves the index; `--state-dir`; a folder without the file gives the same bytes as before; the third reader is not asked again.
- [ ] See them fail, write the code, see them pass, commit.

### Task 3: `ragnaroq review`

**Files:** Create `src/ragnaroq/review.py`, `tests/test_review_command.py`. Modify `cli.py`, `status.py`.

**Interfaces:** `open_items(root, state_dir=None, patterns=()) -> Opened` and `as_toml(opened) -> str`. `Status.decisions: dict[str, int]` with `entries` and `seen`.

- [ ] Tests: the output parses as TOML and holds no decision; with every `#p…` line uncommented and appended, the next run leaves nothing open; appended twice it still loads; settled items are left out; odd characters come back; `--json`; a pattern that matches nothing; a folder with no index.
- [ ] See them fail, write the code, see them pass, commit.

### Task 4: Docs and the whole check

- [ ] `docs/commands.md` (the command, the file, the exit codes), `docs/output.md` (the rules `person.*`), `docs/architecture.md` (the judging key, the file), `docs/how-it-works.md`, `docs/limits.md`, `docs/roadmap.md` (the store is this file, not `review.json`), `README.md`, `CLAUDE.md`, and the review file's row D10 with the text for the changelog.
- [ ] Try it on the 54 files. The full suite, the timing tests and `ruff check .`. A review of the branch with fresh eyes. Push.
