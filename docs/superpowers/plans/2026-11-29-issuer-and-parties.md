# 0.4.1 Issuer and Parties Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every document's issuers and parties, quoted exactly from the places they are named, read by a pinned local model and backed by rules, reach two new chunk filter keys (`issuer`, `parties`) under folder-wide grouped names. Anything not backed stays a proposal that one `ragnaroq.toml` line confirms.

**Architecture:**
- **Pure rule modules,** each testable without a model:
  - `semantic/places.py` picks the places;
  - `semantic/names.py` grounds a model reply to lines and backs roles;
  - `semantic/groups.py` groups names across a folder.
- **`semantic/stage.py`** runs a `NameReader` over the places and caches its raw reply per file in `names.json`, keyed by the file's content, reading key and the model's identity.
- **The folder run** gains two passes after its file loop:
  - a names pass, which writes names into each file's `metadata.json` from the stored `document.json`, never re-reading a file;
  - a relabel pass, which rewrites only the two keys of chunks whose values changed and feeds `changes.json`.
- **The model** is `semantic/namer.py`. It is pinned like `ocr/describe.py`, and the choice comes from a bake-off on the tuning set.

**Tech Stack:** Python 3.12+, pydantic, `re`, `unicodedata`, `tomllib`, pytest.
- **Optional extra:** `ragnaroq[semantic]`: torch and transformers, pinned as `[vlm]` is.
- **Test-time:** reportlab, python-docx, python-pptx and openpyxl, for the generated set; `huggingface_hub`, for fetching CUAD files.

**Spec:** `docs/superpowers/specs/2026-11-29-issuer-and-parties-design.md` (approved 2026-11-29). Read it before any task; "spec §N" below means its section N of "Design".

**Deviations from the spec's wording, decided here:**
1. **The names cache key** hashes the file's `sha256`, its reading key, the model's identity and `NAMES_VERSION`. The spec says "a hash of the places' text". Places are a pure function of `document.json`, which the first two values fix, and this avoids loading every carried file's `document.json` on every run. Two guards keep it honest against rule changes:
   - `names.json` also records the SHA-256 of the model input, and the stage asks again when the input differs.
   - A test pins `NAMES_VERSION` to a digest of the place rules, cues, prompt and examples, so changing any of them without bumping the version fails.
2. **A relabel is detected per file:** `FileEntry.labels` is a hash of the lists its chunks carry, instead of one manifest-wide hash. When it differs from the old manifest's value, every chunk id of that file goes into `chunks_changed`, so upgrades and interrupted runs are listed too.
3. **Labels carry an entity id** (`{"id": …, "names": […]}`) so the evaluator can detect a wrong merge across documents, which the gate requires.
4. **A name after `By:` or `Name:` in a signature block is a signatory, not a party.** This follows the spec's People rule; the spec's `party.signature` line also lists "By:".
5. **`DocumentMetadata` also records `aliases`**, the spelled-out acronyms that grouping needs, alongside `places`.
6. **A reply may be wrapped in one fenced ```json block;** it is unwrapped before strict parsing.
7. **Every format version string moves to `0.4.1`:** document, chunk, metadata and manifest.
8. **`names.*` flags** are `DocumentMetadata.flags` with severity `"review"`, as `metadata.list-limit` is. They never change a file's status.
9. **The RAM floor** ("an 8 GB laptop") is measured as peak resident memory of at most 6 GiB while naming the tuning set, each candidate in its own process.
10. **The candidates are those that load within the floor with torch alone:** Qwen3-1.7B (bfloat16), Qwen3-0.6B (float32) and SmolLM3-3B (bfloat16, kept only if its measured peak is within the floor). All three are Apache-2.0 and ungated.
    - The spec's Gemma 4 E2B and Qwen3-4B fit only quantised. Loading either needs 8 to 10 GB before any quantisation, and the one CPU route that avoids that, llama.cpp, has no wheel for this platform.
    - They are left out, and the bake-off report says so.
11. **`evaluate --names` scores under `--trust-native`** (`Policy.accept_native_without_crosscheck=True`), and the report says so. With no OCR engine to cross-check a text-layer PDF, its lines are flagged, and a name on a flagged line is a proposal. Without this, the gate would measure the missing cross-check, not the names. Labels are written from the same reading (Task 1). The README states that names from a text-layer PDF reach chunks only when its lines are accepted.
12. **`party.signature` backs a name after "For and on behalf of"** or on its own line directly above a "By:" or "Name:" line, but never a name after "By:" (deviation 4).

## Global Constraints

- **Environment:** Python 3.12 or newer. The core's `[project.dependencies]` do not change. `[semantic]` is `["torch>=2.15", "transformers>=5.24,<6"]`.
- **Offline:** no network during a run, except `--semantic-download`, which fetches only the pinned files with Xet turned off (`ocr.disable_xet()`).
- **Never re-read a file because of names.** Turning the stage on or off, changing its model or settings, or editing `[names]`, `[confirm]` or `[reject]` must not re-read a file, run OCR or re-cut chunks. Names settings stay out of the reading key and out of `Config.sha256()`: `"names"` goes in `Config._reading`'s ignored set and is left out of `sha256()`, so `document.json` never depends on it. The model stays out of `folder._settings`.
- **Chunk ids and `embedding_text` never change because of names.**
- **Chunk keys:** `issuer` and `parties` are on every chunk, as lists of strings. An empty list is `[""]`, and a list holds at most `CHUNK_LIST_LIMIT = 50` values.
- **Only accepted lines reach chunks.** A value reaches a chunk only if a rule backed its role (or `ragnaroq.toml` confirmed it) and every line it cites is `accepted`. A value from a flagged or blocked line is a proposal; a `[confirm]` of one is reported and ignored.
- **Grouping:** group names and merges come from confirmed values and `[names]` only, never from proposals.
- **`ragnaroq.toml`** accepts exactly the tables `[chunking]`, `[names]`, `[confirm]` and `[reject]`. Errors name their line. `[confirm]` and `[reject]` take exact paths. With the stage off, the three new tables are not applied and a run says so once.
- **Determinism:** same machine, same model files and same folder give byte-identical folder files. The one exception is the wall-clock `seconds` stored in each `names.json`, which is written once per key and then reused. Decoding is greedy.
- **Linear time:** every rule is linear in the text, and every regular expression is free of nested quantifiers.
- **Held-out sets:** `references/names/heldout-a/` and `heldout-b/` are written in Task 1. After Task 1, nothing in Tasks 2–15 may open, print, score or tune on them. The only exception is Task 1's own tests in `tests/test_names_refs.py`, which check files and labels but never run the stage. Set A is scored once, in Task 16; set B only if A fails.
- **Docs and licence:** the docs are written for general use and never name an application. CUAD files keep their CC BY 4.0 attribution.
- **Commits:**
  - Messages are a plain English subject, ending with exactly these two lines: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01AfdfCGQZ3XqaayqdTTQVCa`.
  - Run `ruff check .` and `ruff format --check` on changed files before each commit (line length 110).
  - Never amend, rebase or push.

## Review Focus

1. **One acronym spelled out to two different organisations in two documents** ("Internal Revenue Service (IRS)" in one, "Indian Revenue Service (IRS)" in another). The acronym joins neither full name, the two full names stay separate groups, and no chunk carries a merged name. Test in Task 8.
2. **A name on an OCR-read, flagged letterhead line** (a scanned PDF). It stays a proposal with reason `line flagged` and never reaches a chunk, even when a rule backs its role. Test in Task 6.
3. **Hostile places:** a 200,000-character first line, 10,000 "between … and …" sentences, a 200,000-character sentence of "between " repeated with no "and", or 5,000 bracketed definitions. Every cap holds: the model input is at most 4,000 characters, there are at most 3 sentences per place and at most 10 definitions. It runs in linear time, well under 2 seconds. Test in Task 5.
4. **A `[confirm]` naming a file that failed, was skipped, or is not in the folder.** The run goes on, and a note names the `ragnaroq.toml` line and the path. Nothing is confirmed. Test in Task 10.
5. **A reply whose names differ from the text only in punctuation, case or quote style** ("ACME LTD" for "Acme Ltd", curly for straight quotes, a trailing full stop added). Each is dropped as unquoted and counted in `names.unquoted`; only collapsed whitespace is forgiven. A name that is a substring of the text ("Acme Ltd" inside "Acme Ltd.") is kept. Test in Task 6.

---

## File Structure

| File | Responsibility |
| --- | --- |
| `references/names/heldout-a/`, `heldout-b/`, `heldout-*.labels.jsonl` (new) | Held-out documents and hand-written labels (Task 1) |
| `references/names/make_generated.py`, `tuning/generated/`, `tuning/real/`, `tuning.labels.jsonl`, `README.md` (new) | Tuning set and its description (Tasks 1–2, 15) |
| `src/ragnaroq/semantic/overrides.py` | `ragnaroq.toml`: `Settings` with `[chunking]`, `[names]`, `[confirm]` and `[reject]` |
| `src/ragnaroq/semantic/model.py` | `Name`, `Proposal`, `Alias`, `PlaceRecord`; new `DocumentMetadata` fields |
| `src/ragnaroq/semantic/folder.py` | `NameGroup`, `NameUse` and `ProposalEntry`; `FolderMetadata.names` and `.proposals` |
| `src/ragnaroq/semantic/places.py` (new) | `Passage`, `Place`, `RoleDefinition`, `places()`, `role_definitions()`, `spelled_out()`, `model_input()` |
| `src/ragnaroq/semantic/names.py` (new) | `Reply`, `parse_reply()`, `DocumentNames`, `name_document()`: grounding, backing, confirm and reject |
| `src/ragnaroq/semantic/groups.py` (new) | `key()`, `group()`, `Groups` |
| `src/ragnaroq/semantic/stage.py` (new) | `NameReader`, `ReaderTimeout`, `NAMES_VERSION`, `names_key()`, `result_key()`, `labels_key()`, `Cached`, `Budget`, `run_stage()` |
| `src/ragnaroq/semantic/namer.py` (new) | `Pin`, the pinned model, `LocalNamer` |
| `src/ragnaroq/export/chunks.py` | Keys `issuer` and `parties`; `relabel_jsonl()` |
| `src/ragnaroq/config.py` | `NamesSettings`; `Config.names` |
| `src/ragnaroq/folder.py` | `FileEntry.names` and `.labels`; `index(namer=)`; names pass; relabel pass; notes |
| `src/ragnaroq/pipeline.py` | `name_outputs()`, used by `convert --semantic` |
| `src/ragnaroq/nameeval/__init__.py` (new) | Labels file, `run_names()`, `write_names()` |
| `src/ragnaroq/cli.py` | `--semantic*` flags; `convert --semantic`; `evaluate --names` |
| `tests/conftest.py` | `FakeNamer` stand-in and `reply()` helper |
| `tests/test_names_refs.py`, `test_places.py`, `test_names.py`, `test_groups.py`, `test_names_stage.py`, `test_folder_names.py`, `test_namer.py`, `test_semantic_cli.py`, `test_nameeval.py` (new) | Tests by task |

---

### Task 1: Held-out sets A and B, labelled before any rule exists

**Files:**
- Create:
  - `references/names/heldout-a/`, `references/names/heldout-b/` (documents);
  - `references/names/heldout-a.labels.jsonl`, `references/names/heldout-b.labels.jsonl`;
  - `references/names/README.md` (sections "Labels", "Held-out sets A and B" and "Sources");
  - `references/names/fetch_heldout.py`, which records how each file was fetched.
- Test: `tests/test_names_refs.py`

**Interfaces:**
- Produces the labels format every later task uses. Each line is one JSON object:
  `{"path": "<file name inside the set>", "issuer": [{"id": "<entity id>", "names": ["<as written>", …]}], "parties": [{"id": …, "names": […]}]}`
  - `names` lists every spelling of that entity that occurs in the document (full name, acronym, `Ltd` or `Limited`). Each is copied verbatim from the text as `ragnaroq convert` reads it.
  - An id is lowercase `[a-z0-9-]+` and means the same organisation or person across all three labels files.
  - A document with no issuer has `"issuer": []`.
  - People are parties only when the document makes them one. A person who only signs for an organisation is not labelled (spec, People).
- Produces the sources table in `references/names/README.md`: File | Set | Source URL or CUAD path | SHA-256 | fetched on. It also carries CUAD's attribution: "Contract Understanding Atticus Dataset (CUAD) v1, The Atticus Project, CC BY 4.0".

- [ ] **Step 1: Fetch the candidates** with `references/names/fetch_heldout.py`, run once and committed. It records each file's source and SHA-256.
  - **CUAD:** PDFs from the Hugging Face dataset `theatticusproject/cuad`, at the revision current when fetched, recorded in the README, from `CUAD_v1/full_contract_pdf/`. Take only contracts of at most 300 KB, of at least 12 different agreement types.
  - **irs.gov:** notices, announcements and revenue procedures as PDFs from `https://www.irs.gov/pub/irs-drop/`.
  - **federalregister.gov:** notices of at least 10 different agencies, as the HTML body. The API is `https://www.federalregister.gov/api/v1/documents.json?conditions[type][]=NOTICE`, and the body comes from each document's `body_html_url`.
- [ ] **Step 2: Split into A and B.** Each set has at least 40 documents. At least 15 of them have parties, and at least 15 have issuers from at least 8 different organisations. Record every chosen file in the sources table. Write to `references/names/chosen.txt` every source id considered, so Task 2 can take only unused ones.
- [ ] **Step 3: Label every document by hand.**
  - Read it with `ragnaroq convert FILE --out DIR --ocr none --trust-native` and read `document.md`.
  - Write one line per document as above.
  - For contracts, compare the labels with CUAD's "Parties" annotations in `CUAD_v1/CUAD_v1.json`, and resolve every difference by reading the text. CUAD's labels are a check, not the labels.
- [ ] **Step 4: Write the failing tests**

```python
SETS = ("heldout-a", "heldout-b")

@pytest.mark.parametrize("name", SETS)
def test_every_labelled_name_is_in_its_document_as_read(name):  # whitespace-collapsed substring of the document's lines, read_bytes(engines=[])
    ...

@pytest.mark.parametrize("name", SETS)
def test_each_held_out_set_has_its_sizes(name):
    labels = load(name)
    assert len(labels) >= 40
    assert sum(bool(x["parties"]) for x in labels) >= 15
    issuers = [x for x in labels if x["issuer"]]
    assert len(issuers) >= 15 and len({e["id"] for x in issuers for e in x["issuer"]}) >= 8

def test_no_file_is_in_two_sets_and_ids_mean_one_entity_across_files(): ...
def test_the_sources_table_matches_the_files_byte_for_byte(): ...   # SHA-256 column == sha256 of each file
def test_cuad_is_credited(): ...   # README names CUAD, The Atticus Project and CC BY 4.0
```

- [ ] **Step 5: Run the tests;** they pass on the committed files. `python -m pytest tests/test_names_refs.py -q`
- [ ] **Step 6: Commit:** "Held-out names sets A and B with hand-written labels, committed before any rule"

---

### Task 2: The tuning set: generated and real documents

**Files:**
- Create:
  - `references/names/make_generated.py` and `references/names/tuning/generated/`;
  - `references/names/tuning/real/`;
  - `references/names/tuning.labels.jsonl`, whose paths are relative to `references/names/tuning/`, e.g. `generated/notice.docx`.
- Modify: `references/names/README.md` (a "Tuning set" section).
- Test: `tests/test_names_refs.py`

**Interfaces:**
- Consumes: Task 1's labels format, and `chosen.txt`, so that no real tuning file is in A or B.
- Produces: `make_generated(out: Path) -> None` in `references/names/make_generated.py`, byte for byte as `references/chunking/make_generated.py` does it: `FIXED = dt.datetime(2026, 11, 29, 9, 0, 0)`, fixed zip entry dates, and reportlab `invariant=1`.

- [ ] **Step 1: Write the generated documents.** At least 16, as Word, PDF, Markdown and HTML, with invented organisations. Each spec case appears at least twice:
  - an authority named next to the issuer ("issued by … under the authority of …");
  - a non-party named in the same sentence as the between-clause ("…, which replaces its agreement with Gamma plc");
  - acronyms both with and without their spelled-out form;
  - bracketed definitions (`(the "Contractor")`, `(hereinafter "the Supplier")`, `("Licensee")`);
  - an issuer given only in the signature;
  - a document with no issuer;
  - a person as a party;
  - a person who only signs ("By: Jane Roe, Director").
- [ ] **Step 2: Add the real tuning documents:** at least 10 CUAD contracts, 5 irs.gov documents and 5 federalregister.gov notices, none listed in `chosen.txt`. Append their sources to the README table with the set column `tuning`.
- [ ] **Step 3: Label them all** as in Task 1.
- [ ] **Step 4: Write the failing tests:** `test_the_generated_tuning_set_is_made_again_byte_for_byte` (as `tests/test_chunkeval.py` does it for chunking), plus the tuning set in `test_every_labelled_name_is_in_its_document_as_read` and `test_no_file_is_in_two_sets_…`.
- [ ] **Step 5: Run the tests;** they pass. Commit: "Tuning set for names: generated cases and real contracts and notices"

---

### Task 3: `ragnaroq.toml` gains `[names]`, `[confirm]` and `[reject]`

**Files:**
- Modify: `src/ragnaroq/semantic/overrides.py`, `src/ragnaroq/folder.py` (`_load_overrides`, `index`, `_run`)
- Test: `tests/test_overrides.py`, `tests/test_folder.py` (the bad-`ragnaroq.toml` tests)

**Interfaces:**
- Produces, in `semantic.overrides`:
  - `TABLES = ("chunking", "names", "confirm", "reject")`.
  - `@dataclass(frozen=True) RoleValues(issuer: tuple[str, ...] = (), parties: tuple[str, ...] = ())`.
  - `@dataclass(frozen=True) Settings(chunking: list[Override], names: dict[str, tuple[str, ...]], confirm: dict[str, RoleValues], reject: dict[str, RoleValues], text: str = "")`, with a method `line_of(table: str, path: str) -> int`.
    - `text` is the file's TOML text.
    - `line_of` re-scans `text` with the table-parameterised line finder to give the line of a `[names]`, `[confirm]` or `[reject]` entry, for notes.
    - `Settings()` with empty tables is what a folder without `ragnaroq.toml` gets.
  - `_line_of(text, key, table="chunking")` and `_inside_table(text, line, table)` replace the chunking-only `_line_of` and `_inside_chunking`.
  - `load_settings(text: str, *, chunk_chars: int = 1200) -> Settings`. `load(text, *, chunk_chars) -> list[Override]` stays, returning `load_settings(...).chunking`.
- Produces, in `folder`: `_load_overrides(root: int, config: Config) -> Settings`. `_run` takes `chosen: Settings` and matches with `overrides.match(chosen.chunking, path)`.

Rules:
- The unknown-table error ends `ragnaroq.toml holds only the tables [chunking], [names], [confirm] and [reject]`, with the near-miss hint taken from all four names.
- `_line_of` and the quote hint are parameterised by table, so a bare dotted or slashed key in any of the four gets the hint.
- **`[names]`:** each value is a list of strings. A variant listed under two names, or a name listed as another's variant, is an error naming the line: `"CBDT" is listed under two names`.
- **`[confirm]` and `[reject]`:** each key is an exact path, so a key holding `*`, `?` or `[` is an error: `… is a pattern; [confirm] takes exact paths`. Each value is a table with only `issuer` and `parties`, lists of strings; an unknown key is an error that lists the two.
- Nothing from the three new tables enters `_chunking_key`.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_three_name_tables_load():
    s = load_settings('[names]\n"Central Board of Direct Taxes" = ["CBDT", "C.B.D.T."]\n'
                      '[confirm]\n"circulars/c-7.pdf" = { issuer = ["CBDT"] }\n'
                      '[reject]\n"contracts/acme.docx" = { parties = ["Gamma plc"] }\n')
    assert s.names == {"Central Board of Direct Taxes": ("CBDT", "C.B.D.T.")}
    assert s.confirm["circulars/c-7.pdf"] == RoleValues(issuer=("CBDT",))
    assert s.reject["contracts/acme.docx"].parties == ("Gamma plc",)

def test_any_other_table_is_still_an_error_naming_its_line():
    with pytest.raises(OverrideError, match=r"line 1: unknown table \[aliases\]; ragnaroq.toml holds only the tables"):
        load_settings("[aliases]\nx = 1\n")

@pytest.mark.parametrize("text, message", [
    ('[names]\n"A" = ["X"]\n"B" = ["X"]\n', 'line 3: "X" is listed under two names'),
    ('[confirm]\n"a/*.pdf" = { issuer = ["X"] }\n', "line 2: .* is a pattern"),
    ('[confirm]\n"a.pdf" = { issuers = ["X"] }\n', "line 2: unknown key 'issuers'; the keys are issuer, parties"),
    ('[reject]\n"a.pdf" = { parties = "X" }\n', "line 2: parties must be a list of names"),
])
def test_a_wrong_name_table_entry_names_its_line(text, message): ...

def test_the_chunking_key_ignores_the_name_tables(): ...  # folder._chunking_key unchanged by [names]/[confirm]/[reject]
```

- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass), with the existing `tests/test_overrides.py` and the `ragnaroq.toml` tests in `tests/test_folder.py`. Adjust the old assertion on `only a [chunking] table` to the new wording.
- [ ] **Step 5: Commit:** "ragnaroq.toml takes [names], [confirm] and [reject], with errors that name their line"

---

### Task 4: Metadata models for names, and the schema

**Files:**
- Modify: `src/ragnaroq/semantic/model.py`, `src/ragnaroq/semantic/folder.py` (models only), `schemas/metadata.schema.json` (regenerated)
- Test: `tests/test_names.py` (new), `tests/test_describe.py` (schema sync), `tests/test_folder.py` (`_meta` helper unchanged: every new field has a default)

**Interfaces:**
- Produces, in `semantic.model`, all on `Model` (`extra="forbid"`):
  - `Role = Literal["issuer", "party"]`.
  - `PlaceKind = Literal["opening", "issued-by", "between", "definition", "signature"]`.
  - `Name(Grounded)`, adding `backed_by: str` and `model: str = ""`:
    - `backed_by` is one of `issuer.letterhead`, `issuer.issued-by`, `issuer.signature`, `party.between`, `party.definition`, `party.signature` or `ragnaroq.toml`;
    - `value` is the folder group's name in the folder's `metadata.json`, and `""` in a file's own `metadata.json`.
  - `Proposal(Grounded)`, adding `role: Role`, `reason: str` and `model: str = ""`.
  - `Alias(Model)`: `full: str`, `short: str`, `line_ids: list[str]`, `cite: str`.
  - `PlaceRecord(Model)`: `kind: PlaceKind`, `line_ids: list[str]`.
  - `DocumentMetadata` gains these fields after `files`, all with default `[]`: `issuers: list[Name]`, `parties: list[Name]`, `proposed: list[Proposal]`, `aliases: list[Alias]`, `places: list[PlaceRecord]`.
- Produces, in `semantic.folder`:
  - `NameUse(Model)`: `path: str`, `role: Role`, `text: str`, `backed_by: str`, `cite: str`.
  - `NameGroup(Model)`: `name: str`, `roles: list[Role]`, `variants: list[str]`, `documents: list[NameUse]`.
  - `ProposalEntry(Model)`: `path: str`, `role: Role`, `text: str`, `group: str`, `reason: str`, `cite: str`, `confirm: str`. `confirm` is the exact `[confirm]` line that would confirm it, e.g. `"contracts/a.docx" = { parties = ["Gamma plc"] }`.
  - `FolderMetadata` gains `names: list[NameGroup] = []` and `proposals: list[ProposalEntry] = []`.

- [ ] **Step 1: Write the failing tests:**
  - `test_a_0_4_0_metadata_file_still_validates`: a `metadata.json` written before this task loads through `DocumentMetadata.model_validate_json`, with the five new lists empty.
  - `test_a_name_must_say_what_backed_it`.
  - `test_the_metadata_schema_file_is_in_sync`, the existing test, after regenerating.
- [ ] **Step 2–4:** Run them (they fail), implement, regenerate `schemas/metadata.schema.json` with `ragnaroq schema --metadata`, then run them again (they pass), with `tests/test_describe.py`, `tests/test_folder.py`, `tests/test_convert.py` and `tests/test_release.py -k schema`.
- [ ] **Step 5: Commit:** "Metadata models for issuers, parties and proposals"

---

### Task 5: Places: where issuers and parties are named

**Files:**
- Create: `src/ragnaroq/semantic/places.py`
- Test: `tests/test_places.py`. It uses `md_document` and `lines_document` from `test_describe`, and defines `kind(found, name) -> Place`, the first place of that kind, and `big_document()`, with every place over its cap.

**Interfaces:**
- Consumes:
  - `paragraphs(document) -> list[Para]`, `locate(para, start, end)`, `Para.spans` and `Span.line` (`semantic.paragraphs`);
  - `sentences(text, breaks) -> list[tuple[int, int]]` (`chunking.sentences`);
  - `Page.kind` (`"slide"`, `"sheet"`).
- Produces:
  - Constants:
    - `OPENING_LINES = 12`; `OPENING_CHARS = 1000`; `OPENING_STOP_WORDS = 30` (a body paragraph of more than 30 words ends the opening and is not in it).
    - `ISSUED_BY_SENTENCES = 3`; `BETWEEN_SENTENCES = 3`; `BETWEEN_SHARE = 0.2`; `BETWEEN_PAGES = 3`; `DEFINITIONS = 10`.
    - `SIGNATURE_LINES = 15`; `SIGNATURE_CHARS = 1000`; `MODEL_INPUT_CHARS = 4000`.
    - `ISSUING_CUES = ("issued by", "published by", "prepared by", "by order of", "on behalf of")`.
    - `SIGNATURE_CUES = ("signed", "for and on behalf of", "by:", "name:", "title:", "authorised signatory", "authorized signatory")`.
  - `@dataclass(frozen=True) Passage(text: str, line_ids: tuple[str, ...], resolve: Callable[[int, int], list[tuple[Line, int, int]]])`. `resolve` maps a range of `text` to lines, as `describe._Segment` does.
  - `@dataclass(frozen=True) RoleDefinition(name: str, term: str, start: int, end: int)`: the name's range in its passage.
  - `@dataclass(frozen=True) Place(kind: PlaceKind, passages: tuple[Passage, ...], definitions: tuple[RoleDefinition, ...] = ())`, with a `text` property: the passages joined by `"\n"`. In a `definition` place, `definitions[i]` belongs to `passages[i]`, one passage per definition; a sentence holding two definitions is repeated.
  - `places(document: Document, paras: list[Para] | None = None) -> list[Place]`, in document order.
  - `role_definitions(text: str) -> list[RoleDefinition]`.
  - `spelled_out(text: str) -> list[tuple[str, str, int, int]]`: `(full, acronym, start, end)` for `Full Name (ACR)`, `ACR (Full Name)` and `Full Name (the "ACR")`, where the acronym is 2 to 8 capitals.
  - `model_input(found: Sequence[Place]) -> str`.

Rules:
- **`opening` and `signature`** are one passage per line.
  - A body or heading line's passage uses its `Span` offsets in `para.text`.
  - A table's lines are reached through the table's `Line` objects, as `describe._table_lines` and `_segments` reach them: one passage per cell line, with `resolve` returning `[(line, s, e)]`.
  - Opening takes leading paragraphs until a cap would be passed: body and heading paragraphs, plus a sheet's first table rows. Images are skipped. A line that alone passes `OPENING_CHARS` ends the opening.
  - Signature takes the last lines, table cell lines included (contracts often sign in a table), plus lines that hold a `SIGNATURE_CUES` cue. One `SIGNATURE_LINES` and `SIGNATURE_CHARS` cap covers them all. Cue lines are matched case-insensitively at a line's start.
  - For a deck, the opening is the first slide's lines; for a sheet, its first rows.
- **`issued-by` and `between`** are one passage per sentence.
  - An `issued-by` sentence holds an `ISSUING_CUES` cue, matched case-insensitively on word boundaries.
  - A `between` sentence holds the word "between" followed later by the word "and", or holds "by and between", or holds "made" or "entered into" before "between".
    - It is found in one forward pass: the first `between`, then the first `and` after it, with `str.find`-style scanning. There is no regex that re-scans the sentence per candidate.
    - It counts only when its paragraph starts in the first `BETWEEN_SHARE` of the document's characters, or on page `BETWEEN_PAGES` or earlier.
- **`definition`** is the sentence holding each of the first `DEFINITIONS` role definitions.
  - The forms are `NAME (the "Term")`, `NAME (hereinafter "the Term")` and `NAME ("Term")`, with straight or curly quotes.
  - **NAME** is found by scanning words backwards from `(`, at most 10. A word is taken while it starts with a capital, or is `&`, `of`, `the` or `for`, or is a legal suffix (`Ltd.`, `Inc.`, `plc`, `LLC`). The scan stops at `and`, at a comma, or at any other lower-case word.
  - Leading `of`, `the`, `for` and `&` are then dropped, so the name starts with a capital.
  - Example: `between Acme Ltd and Beta Corp ("Buyer")` gives `Beta Corp`.
  - It must not change `shape.definitions`.
- **`spelled_out`** finds the full name by the same backward scan, so `the Central Board of Direct Taxes (CBDT)` gives `Central Board of Direct Taxes`.
- **The model input** is each place as `[<kind>]` then its passages. Places are in document order, and a passage appears only once: the first place holding it wins. Whole passages are added until the next would pass `MODEL_INPUT_CHARS`.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_opening_is_the_letterhead_lines_before_the_first_long_paragraph():
    doc = md_document("ACME LTD\n\n12 High Street, London\n\n# Notice of supply\n\n" + "This notice " * 20 + "applies.")
    assert [p.text for p in kind(places(doc), "opening").passages] == ["ACME LTD", "12 High Street, London", "Notice of supply"]

def test_a_between_sentence_counts_only_near_the_start(): ...       # first fifth or first three pages
def test_role_definitions_take_the_three_bracket_forms():
    found = role_definitions('Acme Ltd (the "Contractor") and Beta Corp ("Buyer") and Gamma plc (hereinafter “the Supplier”)')
    assert [(d.name, d.term) for d in found] == [("Acme Ltd", "Contractor"), ("Beta Corp", "Buyer"), ("Gamma plc", "Supplier")]
def test_role_definitions_leave_the_glossary_as_it_was(): ...        # shape(...).definitions unchanged on references/chunking/generated
def test_spelled_out_acronyms_both_ways():
    assert [(f, a) for f, a, *_ in spelled_out("the Central Board of Direct Taxes (CBDT) and IRS (Internal Revenue Service)")] == [
        ("Central Board of Direct Taxes", "CBDT"), ("Internal Revenue Service", "IRS")]
def test_the_signature_is_the_last_lines_and_cue_lines(): ...
def test_a_signature_laid_out_as_a_table_is_read_from_its_cells(): ...
def test_a_decks_opening_is_its_first_slide_and_a_sheets_its_first_rows(): ...
def test_a_role_definition_name_starts_with_a_capital_and_stops_at_and():
    assert [d.name for d in role_definitions('made between Acme Ltd and Beta Corp ("Buyer")')] == ["Beta Corp"]
def test_excluded_lines_are_in_no_place(): ...
def test_the_model_input_is_capped_and_marked():
    text = model_input(places(big_document()))
    assert len(text) <= MODEL_INPUT_CHARS and text.startswith("[opening]\n")
def test_every_cap_holds_on_hostile_text_in_linear_time(): ...      # Review Focus 3: 200,000-char first line, 10,000 between sentences, "between " × 25,000 with no "and", 5,000 definitions; < 2 s; ≤ 3 sentences, ≤ 10 definitions
```

- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass), with `tests/test_shape.py`.
- [ ] **Step 5: Commit:** "Places where issuers and parties are named"

---

### Task 6: Grounding a reply and backing each role

**Files:**
- Create: `src/ragnaroq/semantic/names.py`
- Test: `tests/test_names.py`. It defines three helpers:
  - `doc(text, status="accepted")`: `md_document` from `test_describe`;
  - `named(text, reply, **kw) -> DocumentNames`: `name_document(doc(text), places(doc(text)), reply, model="m 1", **kw)`;
  - `backed_parties(names)` and `proposed(names)`, which return the texts.

**Interfaces:**
- Consumes:
  - from Task 5: `Place`, `Passage`, `RoleDefinition`, `spelled_out`;
  - from Task 4: `Name`, `Proposal`, `Alias`, `PlaceRecord`;
  - from Task 3: `RoleValues`;
  - `describe._grounded(text, value, lines)` and `describe._lowest`.
- Produces:
  - `MAX_NAMES = 10`, `MIN_NAME_CHARS = 2`, `MAX_NAME_CHARS = 200`.
  - `BACKING = ("issuer.letterhead", "issuer.issued-by", "issuer.signature", "party.between", "party.definition", "party.signature")`.
  - `@dataclass(frozen=True) Reply(issuer: tuple[str, ...], parties: tuple[str, ...])`.
  - `parse_reply(raw: str) -> Reply | None`. It strips one surrounding ```json fence and whitespace, then strictly requires a JSON object with exactly the keys `issuer` and `parties`, each a list of at most `MAX_NAMES` strings; anything else returns `None`.
  - `@dataclass DocumentNames(issuers: list[Name], parties: list[Name], proposed: list[Proposal], aliases: list[Alias], places: list[PlaceRecord], flags: list[Flag], unconfirmed: list[tuple[Role, str, str]])`.
  - `name_document(document: Document, found: list[Place], reply: Reply | None, *, model: str, confirm: RoleValues | None = None, reject: RoleValues | None = None) -> DocumentNames`.

Rules, in order:
1. **Role terms:** a reply name equal, case-folded and with a leading "the " ignored, to a definition's term is replaced by that definition's name. Any other name that is a role term with no definition is dropped.
2. **Too short, too long or digits:** a name shorter than `MIN_NAME_CHARS`, longer than `MAX_NAME_CHARS` or made of digits only is dropped.
3. **Quoting:** every occurrence in the passages is found by the name's tokens joined with `\s+`, case-sensitive. A name with no occurrence is dropped, and `names.unquoted` counts the drops as `"{n} names the model gave are not in the text it read; they were dropped."`.
4. **Backing (spec §4):** the role is backed when some occurrence meets a rule of that role.
   - **`issuer.letterhead`:** in an `opening` passage, the occurrence starts the line or follows only `From:`. The rest of the line has no sentence end and is at most 80 characters.
   - **`issuer.issued-by`:** an issuing cue, optional `the `, then the occurrence.
   - **`issuer.signature`:** only in a document with no `between` place and no role definition. The occurrence is a whole signature line apart from punctuation, or follows `For ` or `On behalf of ` at the line's start.
   - **`party.between`:** the occurrence lies after `between` and before the earliest of: the sentence end, `;`, `, which`, `, who`, `, whose`, `, that` or ` whereas`. Bracketed text in that span is skipped.
   - **`party.definition`:** the occurrence is a `RoleDefinition.name` range.
   - **`party.signature`:** only in a document with a `between` place or a role definition. The occurrence follows `For and on behalf of` at the line's start, or is the whole line directly above a `By:` or `Name:` line. A bare `For` or `On behalf of` does not back a party.
   - **A signatory:** a name right after `By:` or `Name:` is a signatory. As a party it becomes a proposal with reason `signs for a party`.
5. **Line status:** a backed value whose status is not `accepted` becomes a proposal with reason `line flagged` or `line blocked`.
6. **Unbacked values** become proposals, with reason `no rule backs <role>: <detail>`.
7. **Duplicates:** values are de-duplicated by text within each list, keeping the first occurrence.
8. **`[reject]`** removes values with that exact text from names and proposals.
9. **`[confirm]`:** a value with that exact text becomes a `Name` with `backed_by="ragnaroq.toml"`, grounded at its first occurrence in any passage.
   - The status rule still applies: an occurrence that is not on accepted lines does not confirm.
   - Text with no occurrence, or with occurrences only on flagged or blocked lines, goes to `unconfirmed`, with the reason `not quoted in a place` or `on a flagged line`.
   - `DocumentNames.unconfirmed` is `list[tuple[Role, str, str]]`: role, text and reason.
10. **Aliases:** `aliases` holds each `spelled_out` pair, found over every heading and body paragraph, where the full name or acronym equals the text of a name or proposal.
11. **Places:** `places` records each place's kind and line ids.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_name_must_be_quoted_and_only_whitespace_is_forgiven(): ...     # Review Focus 5
def test_a_name_split_across_two_lines_cites_both(): ...
def test_the_issuer_after_an_issuing_cue_is_backed_and_the_authority_is_a_proposal():
    names = name_document(doc("Issued by the Central Board of Direct Taxes under the authority of the Ministry of Finance."),
                          ..., Reply(("Central Board of Direct Taxes", "Ministry of Finance"), ()), model="m 1")
    assert [(n.text, n.backed_by) for n in names.issuers] == [("Central Board of Direct Taxes", "issuer.issued-by")]
    assert [p.text for p in names.proposed] == ["Ministry of Finance"] and names.proposed[0].reason.startswith("no rule backs issuer")
def test_between_parties_are_backed_and_a_trailing_relative_clause_is_not():
    # "This Agreement is made between Acme Ltd and Beta Corp, which replaces its agreement with Gamma plc."
    assert backed_parties(...) == ["Acme Ltd", "Beta Corp"] and proposed(...) == ["Gamma plc"]
def test_a_role_term_becomes_its_defined_name(): ...                        # "the Contractor" -> "Acme Ltd"
def test_a_person_is_a_party_but_a_signatory_is_not(): ...                  # "between Acme Ltd and John Smith" / "By: Jane Roe"
def test_an_issuer_on_a_flagged_line_stays_a_proposal(): ...               # Review Focus 2
def test_confirm_reject_and_unconfirmed(): ...                              # a confirm on a flagged line is unconfirmed, "on a flagged line"
def test_a_name_in_both_roles_keeps_each_role(): ...                        # backed as party, proposed as issuer
def test_a_rule_for_the_other_role_does_not_back_it(): ...                  # issuer reply in a between-clause: proposal
def test_a_bare_for_does_not_back_a_party(): ...                            # "For the avoidance of doubt, Acme Ltd …"
def test_an_unreadable_reply_is_none():
    assert parse_reply('{"issuer": ["A"]}') is None and parse_reply('```json\n{"issuer": [], "parties": ["B"]}\n```') == Reply((), ("B",))
```

- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass).
- [ ] **Step 5: Commit:** "Ground the model's names in the text and back each role by rule"

---

### Task 7: Chunk keys `issuer` and `parties`, and relabelling

**Files:**
- Modify:
  - `src/ragnaroq/export/chunks.py`;
  - `README.md`: the chunk key table rows, which `tests/test_release.py` binds to `METADATA_KEYS`;
  - `docs/vector-databases.md`: rows, "four lists" becomes "six lists", and a filter example on `issuer` and one on `parties` for each of the four stores.
- Test: `tests/test_chunks.py`, `tests/test_release.py`, `tests/test_vector_stores.py`

**Interfaces:**
- Produces:
  - `METADATA_KEYS` with `"issuer", "parties"` inserted right after `"terms"`, and `LIST_KEYS = ("dates", "periods", "references", "terms", "issuer", "parties")`.
  - `_chunk` writes both as `[""]`; the relabel pass fills them.
  - `relabel_jsonl(text: str, issuer: list[str], parties: list[str]) -> tuple[str, list[str]]`. It returns the rewritten JSON Lines text and the ids of chunks whose bytes changed: either list differs, or either key was missing. The caller uses the ids only to decide whether to write; `chunks_changed` is decided in Task 11.
    - Each list goes through `_listed`.
    - A chunk that lacks the keys (one written by 0.4.0) gets the full key order of `METADATA_KEYS`, with missing keys filled as `[""]`, and is restamped with the current `SCHEMA_VERSION`.
    - Serialisation is exactly that of `to_jsonl`.

- [ ] **Step 1: Write the failing tests**

```python
def test_every_chunk_has_issuer_and_parties_as_lists(): ...   # EXPECTED_KEYS gains both after "terms"; LIST_KEYS literal updated
def test_relabel_changes_only_the_two_keys_and_lists_the_changed_ids():
    text, changed = relabel_jsonl(to_jsonl(chunks), ["Acme Ltd"], [])
    assert changed == [c["id"] for c in chunks]
    assert all(json.loads(l)["metadata"]["issuer"] == ["Acme Ltd"] for l in text.splitlines())
    assert relabel_jsonl(text, ["Acme Ltd"], [])[1] == []                 # nothing changed the second time
def test_relabel_fills_a_0_4_0_chunk_in_key_order():
    text, changed = relabel_jsonl(old_format_jsonl, [], [])     # keys missing, new lists [""]
    assert changed == old_ids and all(list(json.loads(l)["metadata"]) == list(METADATA_KEYS) for l in text.splitlines())
def test_relabel_keeps_ids_and_embedding_text(): ...
```

- [ ] **Step 2–4:** Run them (they fail), implement, update the README and vector-guide rows, then run them again (they pass), with `tests/test_strategies.py`, `tests/test_release.py` and `tests/test_gates.py`.
- [ ] **Step 5: Commit:** "Chunks carry issuer and parties; relabel rewrites only those keys"

---

### Task 8: Grouping names across a folder

**Files:**
- Create: `src/ragnaroq/semantic/groups.py`
- Test: `tests/test_groups.py`

**Interfaces:**
- Consumes:
  - `DocumentMetadata.issuers`, `.parties`, `.proposed` and `.aliases` (Task 4);
  - `Settings.names` (Task 3);
  - `NameGroup`, `NameUse` and `ProposalEntry` (Task 4).
- Produces:
  - `LEGAL_SUFFIXES: dict[str, str]`: `{"ltd": "limited", "limited": "limited", "inc": "incorporated", "incorporated": "incorporated", "co": "company", "company": "company", "corp": "corporation", "corporation": "corporation", "pvt": "private", "private": "private", "llc": "llc"}`.
  - `key(name: str) -> str`: NFKC, then case-folding, then removing `.,'’"` and hyphens, then collapsing whitespace, then mapping each word that is a `LEGAL_SUFFIXES` key to its value.
  - `@dataclass Groups(groups: list[NameGroup], proposals: list[ProposalEntry])` with `name_of(text: str) -> str` and `labels(meta: DocumentMetadata) -> tuple[list[str], list[str]]`. `labels` gives the group names of `meta.issuers` and `meta.parties`, in document order, de-duplicated.
  - `group(documents: Sequence[DocumentMetadata], aliases: Mapping[str, Sequence[str]]) -> Groups`.

Rules (spec §5):
1. **Separate unions:** confirmed values only (`issuers`, `parties`) form the groups. Proposals are grouped the same way into a separate union used only for `ProposalEntry.group`.
2. **Union by `key`.**
3. **Acronyms:** an acronym joins a full name only when some document's `aliases` pairs them. An acronym that the folder pairs with two different full-name keys joins neither (Review Focus 1).
4. **`[names]`** is applied first. Its variants join its key's group. An automatic edge that would join two `[names]` groups is skipped.
5. **The group name** is the `[names]` key if there is one. Otherwise it is the longest variant that is not an acronym (`^[A-Z]{2,8}$` once dots are removed); ties go to the variant in the most documents, then the first in sorted order.
6. **Order:** groups are sorted by name, and their `documents` by path.

- [ ] **Step 1: Write the failing tests**

```python
def test_case_punctuation_and_suffix_abbreviations_group():
    assert key("Acme Ltd.") == key("ACME LIMITED") and key("Acme Ltd") != key("Acme Inc")
def test_an_acronym_groups_only_where_the_folder_spells_it_out(): ...
def test_initials_alone_never_group(): ...                            # "IRS" and "Internal Revenue Service", no alias
def test_an_acronym_spelled_out_two_ways_joins_neither(): ...          # Review Focus 1
def test_the_alias_table_names_the_group_and_wins(): ...
def test_a_proposal_never_renames_or_merges_a_group(): ...
def test_the_group_name_is_the_longest_full_variant(): ...
```

- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass).
- [ ] **Step 5: Commit:** "Group names across a folder: spelling, suffixes, spelled-out acronyms and the alias table"

---

### Task 9: The stage: reader protocol, settings, cache and budget

**Files:**
- Create: `src/ragnaroq/semantic/stage.py`
- Modify:
  - `src/ragnaroq/config.py`: `NamesSettings`, `Config.names`, and `"names"` in `_reading`'s ignored set;
  - `tests/conftest.py`: `FakeNamer` and `reply()`.
- Test: `tests/test_names_stage.py`

**Interfaces:**
- Consumes: `places`, `model_input` (Task 5); `parse_reply`, `name_document` (Task 6); `RoleValues` (Task 3).
- Produces, in `config`: `@dataclass(frozen=True) NamesSettings(seconds: float = 60.0, budget_seconds: float | None = None)` and `Config.names: NamesSettings = NamesSettings()`. Task 15 replaces the `seconds` default with the measured value. `"names"` is in `_reading`'s ignored set and is left out of `Config.sha256()`.
- Produces, in `semantic.stage`:
  - `NAMES_VERSION = "1"`.
  - `class ReaderTimeout(RuntimeError)`.
  - `class NameReader(Protocol)`: `name: str`; `version() -> str`; `read(places: Sequence[Place], seconds: float) -> str`, which raises `ReaderTimeout` when over time.
  - `reader_identity(reader: NameReader) -> list[str]`: `[reader.name, reader.version()]`, or `[name, "unknown"]` when `version()` raises, as `folder._identity` does. It is named so as not to clash with `_run`'s local `identity`.
  - `rules_digest() -> str`: the SHA-256 of the place and backing constants and cue lists, `namer.PROMPT`, `namer.EXAMPLES` and `namer.RECIPE`.
  - `names_key(sha256: str, reading: str, identity: Sequence[str]) -> str`: the sha256 of JSON `{"file", "reading", "model", "version": NAMES_VERSION}`, sorted keys.
  - `result_key(names: str, confirm: RoleValues | None, reject: RoleValues | None) -> str`.
  - `labels_key(issuer: list[str], parties: list[str]) -> str`.
  - `@dataclass Cached(key: str, model: str, input_sha256: str, reply: str | None, failure: str | None, limit: float, seconds: float)`, with `to_json() -> bytes` and `from_json(data: bytes) -> Cached | None`. This is `names.json`. `limit` is the time limit the reply was asked under.
  - `class Budget(seconds: float | None)`, with `spent: float`, `left() -> bool` and `spend(seconds: float)`.
  - `run_stage(document: Document, reader: NameReader, settings: NamesSettings, *, key: str, cached: Cached | None, budget: Budget, confirm: RoleValues | None = None, reject: RoleValues | None = None) -> tuple[DocumentNames, Cached | None]`.
- Produces, in `tests/conftest.py`:
  - `class FakeNamer`: `name = "fake"`; `__init__(self, answer: str | Callable[[str], str], version: str = "fake 1")`; `calls: list[str]` (the model input of each call); `read(places, seconds)`.
  - `reply(issuer=(), parties=()) -> str`, which returns `json.dumps({"issuer": [...], "parties": [...]})`.

Rules:
- **A cache hit** never calls the reader. A hit is `cached.key == key` and `cached.input_sha256` equal to the SHA-256 of `model_input(places)`. A different input asks again.
- **No places:** a document with no place is not sent to the reader; it gets `Cached(key, model, input_sha256, reply=None, failure=None, limit, seconds=0)`.
- **Failures:**
  - A timeout is cached with `failure="timeout"` and the flag `names.timeout`: `"The model took longer than {seconds:g} seconds; no names were taken."`. A cached timeout is asked again when `settings.seconds > cached.limit`.
  - An unreadable reply is cached and flagged `names.unreadable`.
  - A reader exception is not cached; it gets `names.failed` with `Type: message`.
  - A spent budget is not cached; it gets `names.budget`.
- **Severity:** every `names.*` flag has severity `"review"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_a_cached_reply_is_not_asked_again`.
  - `test_a_timeout_is_cached_and_flagged`.
  - `test_a_failing_reader_is_not_cached`.
  - `test_a_spent_budget_skips_and_says_so`.
  - `test_a_document_with_no_place_is_not_sent`.
  - `test_the_names_key_follows_the_model_and_not_the_chunk_size`.
  - `test_names_settings_are_not_in_the_reading_key_or_the_config_hash`:
    ```python
    other = Config(names=NamesSettings(seconds=5))
    assert other.folder_reading_sha256() == Config().folder_reading_sha256() and other.sha256() == Config().sha256()
    ```
  - `test_a_changed_model_input_asks_again` and `test_a_longer_limit_asks_a_timed_out_document_again`.
  - `test_the_names_version_pins_the_rules`: `assert (NAMES_VERSION, rules_digest()) == ("1", "<digest>")`. It fails whenever a cue, cap, prompt or example changes until both values are updated; a changed rule must bump `NAMES_VERSION`.
- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass), with `tests/test_folder.py -k settings`.
- [ ] **Step 5: Commit:** "The names stage: a reader protocol, a per-file cache and a run budget"

---

### Task 10: The folder's names pass

**Files:**
- Modify: `src/ragnaroq/folder.py`
- Test: `tests/test_folder_names.py` (new).
  - It imports `run`, `small`, `entries`, `chunks_of`, `count_reads`, `master` and `changes` from `test_folder`.
  - It defines `entry_of(root, path) -> FileEntry`, read from `.ragnaroq/manifest.json`.
  - It defines `documents_with_places(root) -> int`: `places()` over each stored `document.json`.

**Interfaces:**
- Consumes: `run_stage`, `names_key`, `result_key`, `Cached`, `Budget` (Task 9); `Settings` (Task 3).
- Produces:
  - `FileEntry.names: str = ""` (the result key installed) and `FileEntry.labels: str = ""` (Task 11 uses it).
  - `index(root, config, *, engines=None, third_reader=None, describer=None, namer: NameReader | None = None, fresh=False, progress=None)`. `_run` and `_Context` carry `namer`.
  - `_rewrite_at(held: _State, file_id: str, name: str, data: bytes) -> None`. It is an atomic replace of `files/<id>/<name>`:
    - The `.part` is `tmp/<file_id>.<name>.part` in `held.tmp`, which every run clears, opened with `O_EXCL | O_NOFOLLOW` and mode `0o600`.
    - It is `fsync`ed, then moved with `os.replace(part, name, src_dir_fd=held.tmp, dst_dir_fd=<fd of _existing_dir(file_id, held.files)>)`.
    - Both directories are inside `.ragnaroq`, so the move stays on one file system.
  - `_keep_names_cache(held: _State, file_id: str, out: Path) -> None`. It copies `files/<id>/names.json` into `out` before `_install`, in `process()` and in `_rechunk`. New and re-chunked entries get `names=""` and `labels=""`.

Rules:
- **When the pass runs:** after the file loop and before `compare`, for every `ok` or `review` entry. It lives in a module-level function `_name_files(held, entries, outputs, chosen, namer, config, notes)`, not inline in `_run`.
  - The expected value is `result_key(names_key(entry.sha256, entry.settings, reader_identity(namer)), confirm, reject)`, or `""` with no namer. `confirm` and `reject` are `chosen.confirm.get(entry.path)` and `chosen.reject.get(entry.path)`.
  - The pass acts when `entry.names` differs from the expected value.
- **An `OSError` while naming one file** leaves that entry's `names` as it was and adds the note `the names of {path} could not be written ({error}); they are tried again next run`. The run goes on.
- **With a namer:**
  1. Read `files/<id>/document.json` and validate it.
  2. Read `names.json` as `cached`, if it is present.
  3. Call `run_stage` with the run's one `Budget(config.names.budget_seconds)`.
  4. Set the five fields on the loaded `DocumentMetadata`. `flags` keeps the non-`names.*` flags and adds the new ones.
  5. Rewrite `metadata.json` and `names.json` with `_rewrite_at`, and update `outputs[file_id]`.
- **With no namer:** clear the five fields and the `names.*` flags, rewrite `metadata.json`, and leave `names.json`.
- **Persisting the entry:** set `entry.names`, then rewrite `entry.json`.
- **A `[confirm]` or `[reject]` path that is not an `ok` or `review` file** adds the note `ragnaroq.toml line {n}: {path} is not a file of the folder that was read; its [confirm] is not applied.` (or `[reject]`).
- **Unconfirmed values** add the note `ragnaroq.toml line {n}: "{text}" is {reason} in {path}; it is not confirmed.`. The reason is `not quoted in a place` or `on a flagged line`.
- **With the stage off and any of the three tables non-empty,** one note: `ragnaroq.toml: [names], [confirm] and [reject] are not applied, because the names stage is off (pass --semantic).` It lists only the tables present.
- **Failure notes:** a count note for `names.timeout`, `names.failed` and `names.budget` documents: `"{n} documents could not be read by the names model."`.

- [ ] **Step 1: Write the failing tests**

```python
def test_with_the_stage_off_documents_have_no_names_and_chunks_have_empty_keys(tmp_path): ...
def test_turning_the_stage_on_reads_no_file_and_asks_the_model_once_a_document(tmp_path, monkeypatch):
    run(root); reads = count_reads(monkeypatch); namer = FakeNamer(reply(issuer=["Acme Ltd"]))
    run(root, namer=namer)
    assert reads.paths == [] and len(namer.calls) == documents_with_places(root)
    run(root, namer=namer); assert len(namer.calls) == documents_with_places(root)   # second run: cache, no call
def test_a_new_model_version_asks_again_and_reads_nothing(): ...
def test_re_chunking_keeps_the_names_cache(): ...                   # chunk_chars change: no model call
def test_fresh_reads_again_but_keeps_the_names_cache(): ...
def test_a_failed_file_has_no_names(): ...
def test_editing_confirm_re_grounds_without_asking_the_model_or_reading(): ...   # names changes, namer.calls unchanged, no reads
def test_a_confirm_for_a_missing_or_failed_file_is_a_note_naming_its_line(): ...   # Review Focus 4
def test_the_name_tables_with_the_stage_off_are_a_note(): ...
```

- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass), with the whole of `tests/test_folder.py`.
- [ ] **Step 5: Commit:** "The folder names each document from its stored reading, cached per file"

---

### Task 11: Folder groups, the relabel pass and `changes.json`

**Files:**
- Modify: `src/ragnaroq/folder.py`, `src/ragnaroq/semantic/folder.py` (`folder_metadata`)
- Test: `tests/test_folder_names.py`

**Interfaces:**
- Consumes: `group`, `Groups` (Task 8); `relabel_jsonl` (Task 7); `labels_key` (Task 9); `FileEntry.labels` (Task 10).
- Produces: `folder_metadata(entries, mentions, catalogue, groups: Groups | None = None) -> FolderMetadata`. With `groups` it sets `names=groups.groups` and `proposals=groups.proposals`, and in the master copy each `Name.value = groups.name_of(name.text)`.

Rules:
- **When it runs:** after the names pass, `groups = group(all ok/review metadata, chosen.names if namer else {})`.
- **Per entry:**
  1. Compute `issuer, parties = groups.labels(meta)` and `digest = labels_key(issuer, parties)`.
  2. If `entry.labels != digest`, read `files/<id>/chunks.jsonl`, `relabel_jsonl` it, and `_rewrite_at` it only if any id's bytes changed.
  3. Set `entry.labels = digest` and rewrite `entry.json`.
- **`relabelled`:** the set of every chunk id of every entry whose labels in the old manifest (or `""` when the file is new to it) differ from the new `entry.labels`. Every chunk of a file carries the same two lists, so a changed list changes all of them. Deciding against the old manifest, not the file's current bytes, also lists the chunks of a relabel that an interrupted run wrote but never recorded.
- **`compare`'s result:** `chunks_changed` becomes `sorted((set(kept) | relabelled) - set(chunks_added))`. The `changed` file list is untouched.
- **Order:** `_copy_chunks` runs after the relabel pass, then `_write_folder_files(…, groups)`.
- **The upgrade fixture:** `tests/fixtures/index_0_4/` holds a small folder and the `.ragnaroq/` that `ragnaroq==0.4.0` from PyPI writes for it, installed into a temporary venv. It is made with a committed script, `tests/fixtures/make_index_0_4.sh`, as `tests/fixtures/index_0_3` was made for 0.3.

- [ ] **Step 1: Write the failing tests**

```python
def test_files_share_a_group_name_on_their_chunks(): ...      # "Central Board of Direct Taxes (CBDT)" in a, "CBDT" in b
def test_a_new_file_that_spells_out_an_acronym_relabels_another_file(tmp_path):
    ...; assert set(changes(root)["chunks_changed"]) == set(entry_of(root, "b.md").chunk_ids)
    assert changes(root)["changed"] == []
def test_editing_names_relabels_without_reading_or_asking(tmp_path, monkeypatch): ...
@pytest.mark.parametrize("stage", ["off", "on"])
def test_upgrading_a_0_4_0_index_lists_every_chunk_and_reads_nothing(stage, tmp_path, monkeypatch): ...  # tests/fixtures/index_0_4
def test_an_interrupted_relabel_is_listed_by_the_next_run(tmp_path, monkeypatch):
    ...  # hook _rewrite_at to raise after the first file's chunks.jsonl; next run: changes.json lists that file's chunk ids
def test_the_master_file_lists_names_and_proposals(): ...
def test_two_runs_with_the_stage_on_write_identical_folder_files(): ...
def test_a_proposal_never_reaches_a_chunk(): ...
```

- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass), with `tests/test_folder.py` and `tests/test_chunks.py`.
- [ ] **Step 5: Commit:** "Group names across the folder and relabel only the chunks whose names changed"

---

### Task 12: The local model reader and `ragnaroq[semantic]`

**Files:**
- Create: `src/ragnaroq/semantic/namer.py`
- Modify: `pyproject.toml` (extra `semantic = ["torch>=2.15", "transformers>=5.24,<6"]`)
- Test: `tests/test_namer.py`

**Interfaces:**
- Consumes: `NameReader`, `ReaderTimeout` (Task 9); `model_input` (Task 5); `ocr.EngineUnavailable` and `ocr.disable_xet`.
- Produces:
  - `@dataclass(frozen=True) Pin(repo: str, revision: str, files: Mapping[str, str], size: str, dtype: Literal["bfloat16", "float32"])`.
  - `CANDIDATES: dict[str, Pin]`, with the keys `"qwen3-1.7b"` (`Qwen/Qwen3-1.7B`, bfloat16), `"qwen3-0.6b"` (`Qwen/Qwen3-0.6B`, float32) and `"smollm3-3b"` (`HuggingFaceTB/SmolLM3-3B`, bfloat16).
    - Each revision is the repository's current commit when this task runs.
    - `files` lists every file the model needs except `.py` and docs, each with its SHA-256: from the Hub API's `lfs.sha256`, or computed for small files.
    - The pin step checks through the Hub API that each repository is ungated, and that its card's licence is `apache-2.0` or `mit`; a candidate that fails is dropped.
  - `DEFAULT = "qwen3-1.7b"`; Task 15 sets the winner and deletes the other pins.
  - `RECIPE = "names-1"`, `MAX_NEW_TOKENS = 200`, `NEEDS = "The names stage needs torch and transformers: pip install 'ragnaroq[semantic]'."`, plus `PROMPT` and `EXAMPLES`. `EXAMPLES` holds three general examples (a notice, a contract, a letter) with invented organisations.
  - `default_folder(pin: Pin) -> Path` and `verify(folder: Path, pin: Pin) -> None`, as in `ocr/describe.py`.
  - `class LocalNamer`: `name = "namer"`; `__init__(self, model_dir: str | None = None, download: bool = False, pin: str = DEFAULT)`.
    - `version()` returns `f"{repo}@{revision[:12]} {pin.dtype} torch=… transformers=… recipe={RECIPE}"`.
    - `@staticmethod _torch()` imports torch or raises `EngineUnavailable(NEEDS)`. It is the seam the tests' `fake_stack` patches, as `SmolVlm._torch` is.
    - `check()` does cheap checks only: are the files present, and are torch and transformers importable.
    - `prepare()` verifies the files, then loads them with `AutoTokenizer` and `AutoModelForCausalLM` in `pin.dtype`, passing `trust_remote_code=False`, `local_files_only=True` and `use_safetensors=True`. It is idempotent.
    - `read(places, seconds)` calls `prepare()` first, so a run with no places loads nothing. It builds the chat template with `enable_thinking=False` when the template accepts it, and generates greedily with `MaxTimeCriteria(seconds)`. It raises `ReaderTimeout` when the elapsed time reaches `seconds`.
  - The missing-files error names `--semantic-download` and the download size.

- [ ] **Step 1: Write the failing tests,** using `tests/test_describe.py`'s `fake_stack` pattern:
  - `test_the_model_loads_offline_from_safetensors_without_remote_code`.
  - `test_download_fetches_only_the_pinned_files_with_xet_off`.
  - `test_a_changed_or_missing_file_is_refused`.
  - `test_missing_files_name_the_download_switch`.
  - `test_the_version_names_the_libraries_and_the_recipe`.
  - `test_a_slow_reply_raises_reader_timeout`.
  - `test_the_real_model_reads_a_letterhead`, which is skipped unless `RAGNAROQ_NAMES_MODELS` is set and torch and transformers are installed.
- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass).
- [ ] **Step 5: Commit:** "A pinned local model reads the places: ragnaroq[semantic]"

---

### Task 13: CLI flags and `convert --semantic`

**Files:**
- Modify: `src/ragnaroq/cli.py`, `src/ragnaroq/pipeline.py`
- Test: `tests/test_semantic_cli.py`

**Interfaces:**
- Consumes:
  - `LocalNamer` (Task 12), `index(namer=)` (Task 10) and `NamesSettings` (Task 9);
  - `run_stage`, `group` and `relabel_jsonl`.
- Produces:
  - **Flags** in the `(run, check, idx)` loop: `--semantic`, `--semantic-models DIR`, `--semantic-download`, `--semantic-seconds SECONDS` and `--semantic-budget SECONDS`. The two times go into `replace(config, names=NamesSettings(...))`.
  - **Building the namer:** when `--semantic` is given (`index`, `convert`) or `--names` is (`evaluate`), the CLI builds `LocalNamer(model_dir=args.semantic_models, download=args.semantic_download)` and calls `.check()`. On `EngineUnavailable` or `OSError` it prints `{"error": …}` to stderr and exits 1.
  - **`name_outputs(out: Path, document: Document, namer: NameReader, config: Config) -> None`** in `pipeline`:
    - It runs `run_stage` with the cache in `out/names.json`, the key `names_key(document.source.sha256, config.reading_sha256(), reader_identity(namer))`, and no confirm or reject.
    - It updates `out/metadata.json`.
    - It groups the one document with `group([meta], {})`.
    - It relabels `out/chunks.jsonl`.
  - **`convert --semantic`** calls `name_outputs` after `write`.

- [ ] **Step 1: Write the failing tests:**
  - `test_index_with_missing_model_files_names_the_download_switch`: exit 1, and stderr has `--semantic-download`.
  - `test_the_time_limits_reach_the_config`.
  - `test_convert_semantic_writes_names_and_labels_its_chunks`: with `cli.LocalNamer` monkeypatched to a `FakeNamer` factory.
  - `test_convert_semantic_twice_asks_the_model_once`.
- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass), with `tests/test_convert.py` and `tests/test_describe.py -k switches`.
- [ ] **Step 5: Commit:** "--semantic for index and convert, with a time limit and a run budget"

---

### Task 14: `evaluate --names`

**Files:**
- Create: `src/ragnaroq/nameeval/__init__.py`
- Modify: `src/ragnaroq/cli.py` (`evaluate --names LABELS`, dispatched before `--chunking`; module docstring exit codes)
- Test: `tests/test_nameeval.py`

**Interfaces:**
- Consumes: `folder.index(namer=)`; `groups.key`; Task 1's labels format.
- Produces:
  - `@dataclass(frozen=True) Entity(id: str, names: tuple[str, ...])` and `@dataclass(frozen=True) Label(path: str, issuer: tuple[Entity, ...], parties: tuple[Entity, ...])`.
  - `load_labels(path: Path) -> list[Label]`. It raises `ValueError` with `line N: …`, as `chunkeval.load_questions` does. One name `key` under two ids is an error naming both lines.
  - `@dataclass RoleScore(right: int = 0, wrong: int = 0, labelled: int = 0, covered: int = 0, proposals_right: int = 0, proposals_wrong: int = 0)`, with a `coverage` property.
  - `@dataclass NamesReport(issuer: RoleScore, parties: RoleScore, unquoted: int, seconds: list[float], model: str, wrong: list[dict], missed: list[dict], unread: dict[str, str])`.
  - `run_names(folder: Path, labels: Path, config: Config, namer: NameReader) -> NamesReport`.
    - It copies the folder to a private temporary directory.
    - It runs `folder.index(copy, trusted, engines=[], namer=namer)`, where `trusted = replace(config, policy=replace(config.policy, accept_native_without_crosscheck=True))` (deviation 11). The report's header says `scored with --trust-native`.
    - It scores from `.ragnaroq/chunks.jsonl` and `.ragnaroq/metadata.json`.
  - `write_names(report: NamesReport, out: Path) -> dict[str, Path]`, which writes `names.json` and `names.md`.

Scoring:
- **Which entities a group stands for:** map every label name's `key` to its entity id, across the labels file.
- **A chunk value V for document D and role R** names a group G (from the master's `names`). Let `ids(G)` be the entity ids of G's variants that appear in the labels.
- **Right and wrong:** V is right if and only if `ids(G) == {e}` for one id `e`, and `e` is among D's labels for R. Anything else is wrong: no id, two or more ids (a wrong merge), or an entity of another document.
- **Coverage:** a labelled entity of D and R is covered when some chunk value of D and R is right for it.
- **Proposals** are scored the same way into `proposals_right` and `proposals_wrong`.
- **Exit codes:** exit 1 when any value is wrong or a labelled file was not read; otherwise 0.

- [ ] **Step 1: Write the failing tests:**
  - `test_a_labels_line_missing_a_field_names_its_line`.
  - `test_a_name_under_two_ids_is_refused`.
  - `test_a_wrong_merge_counts_as_wrong`: two labelled entities forced into one group by a `[names]` table in the copied folder.
  - `test_coverage_and_right_values_on_a_small_folder`, with `FakeNamer`.
  - `test_the_evaluate_command_writes_the_names_report_and_exits_1_on_a_wrong_value`.
- [ ] **Step 2–4:** Run them (they fail), implement, then run them again (they pass).
- [ ] **Step 5: Commit:** "evaluate --names: wrong values and coverage on chunks against hand-written labels"

---

### Task 15: Bake-off and tuning on the tuning set, then freeze

**Files:**
- Modify:
  - `src/ragnaroq/semantic/namer.py`: `DEFAULT`, keeping only the winner's pin, and `PROMPT` and `EXAMPLES` if tuned;
  - `src/ragnaroq/semantic/places.py` and `names.py`: cue lists only, and only within the spec's caps;
  - `src/ragnaroq/config.py`: the `NamesSettings.seconds` default;
  - `references/names/README.md` (a "Tuning" section).
- Create:
  - `references/names/bakeoff.py`;
  - `references/results/<date>-names-bakeoff.md`;
  - `references/results/<date>-names-tuning.md`.

The held-out sets are not touched in this task.

- [ ] **Step 1: Install** the extra with `pip install -e ".[semantic,test]"` (PyTorch from PyPI). Download each candidate with `HF_HUB_DISABLE_XET=1`.
- [ ] **Step 2: Run `references/names/bakeoff.py`.** For each `CANDIDATES` pin, in its own subprocess so that peak memory is the candidate's own, it runs `nameeval.run_names(references/names/tuning, tuning.labels.jsonl, replace(Config(), names=NamesSettings(seconds=600)), LocalNamer(pin=…))`. The 600-second limit is so that no candidate's times are cut short. It records the following, written to `references/results/<date>-names-bakeoff.md`:
  - right and wrong values and coverage, for issuer and for parties;
  - median, 95th-percentile and maximum seconds per document;
  - the subprocess's peak resident memory, from `resource.getrusage(RUSAGE_SELF).ru_maxrss`;
  - why Gemma 4 E2B and Qwen3-4B were not run (deviation 10).
- [ ] **Step 3: Choose:**
  1. Among candidates with peak resident memory of at most 6 GiB and zero wrong values, take the highest `min(issuer coverage, parties coverage)`; ties go to the lower median seconds.
  2. If no candidate has zero wrong values, tune: change cue lists, prompt and examples, record each change and its reason in the README, and run Step 2 again.
  3. If after tuning no candidate reaches zero wrong values with coverage of at least half for both roles, stop and report to the owner with the numbers. (Done on 2026-11-30. The owner then set the gate to zero wrong values for both roles and coverage of at least half for parties, with issuer coverage reported and no floor. The choice in 1 now takes the highest parties coverage, then the higher issuer coverage, then the lower median seconds.)
- [ ] **Step 4: Pin and set the limit.** Pin the winner as `DEFAULT`, delete the other pins, and set `NamesSettings.seconds` to `max(30, ceil(3 × p95 seconds per document))` of the winner.
- [ ] **Step 5: Freeze.** Run `ragnaroq evaluate references/names/tuning --names references/names/tuning.labels.jsonl --out /tmp/names-tuning`, and copy the report to `references/results/<date>-names-tuning.md`.
- [ ] **Step 6:** Run `python -m pytest -q`. Commit: "Names model chosen on the tuning set and the rules frozen"

---

### Task 16: Score held-out set A once (set B only if A fails)

The controller runs this task itself, not a subagent, at the frozen commit of Task 15.

- [ ] **Step 1: Score A.** Run `ragnaroq evaluate references/names/heldout-a --names references/names/heldout-a.labels.jsonl --out /tmp/names-a`, and copy the report to `references/results/<date>-names-heldout-a.md`, with the commit it ran at.
- [ ] **Step 2: Check the gate:** zero wrong values on chunks, and coverage of at least 0.5 for parties (issuer coverage is reported, with no floor: the owner's decision of 2026-11-30). If it passes, commit: "Names scored once on held-out set A: the gate passes". Then go to Task 17.
- [ ] **Step 3: If A fails,**
  1. Record A's result and cause in `references/names/README.md`.
  2. Fix the cause on the tuning set only (Task 15's rules), freeze again, and score B once the same way.
  3. If B passes, commit both reports and go to Task 17.
  4. If B also fails, stop and report both results to the owner. Do not change labels or sets to pass.

---

### Task 17: Release 0.4.1

**Files:**
- Modify:
  - `pyproject.toml` and `src/ragnaroq/__init__.py` (`0.4.1`);
  - `src/ragnaroq/model.py`: `SCHEMA_VERSION = "0.4.1"`, the `Document.schema_version` Literal gains `"0.4.1"`, and its description;
  - `src/ragnaroq/semantic/model.py` (`METADATA_VERSION`), and `src/ragnaroq/folder.py`: `MANIFEST_VERSION = "0.4.1"` and `READABLE_MANIFESTS = ("0.3.0", "0.4.0", MANIFEST_VERSION)`, so a 0.4.0 index is upgraded, not discarded;
  - `schemas/*.json` (regenerated);
  - `CHANGELOG.md`, `README.md`, `docs/vector-databases.md`, `docs/chunking.md`, `docs/roadmap.md`, `docs/evaluating.md`.
- Test: `tests/test_release.py`, plus the version literals in `tests/test_levels.py`, `tests/test_convert.py` and `tests/test_folder.py`

- [ ] **Step 1: Write the failing release tests,** in `tests/test_release.py`:
  - the version is `0.4.1` everywhere it is pinned;
  - the CHANGELOG opens with `## 0.4.1 — <date>`, with `### Added`, `Changed`, `Measured` and `Known limits`, and keeps the 0.4.0 entry;
  - **Added** names `issuer`, `parties`, `[names]`, `[confirm]`, `[reject]`, `--semantic`, `ragnaroq[semantic]`, `evaluate --names` and `names.json`;
  - **Measured** copies every number of the held-out and tuning reports;
  - the README has a "Names: issuer and parties" section, built from constants: `MODEL_INPUT_CHARS` written as `4,000`, `CHUNK_LIST_LIMIT`, and the three tables;
  - the README has "### Upgrading from 0.4.0": every PDF is read again once, because the PDF reading version is 2 (what counts as a PDF table, `docs/superpowers/specs/2026-12-03-pdf-tables-design.md`), so with OCR engines installed every text-layer page is cross-checked again; no other file is read again; every chunk is listed in `chunks_changed`, and its id and embedded text are unchanged, except the chunks of a PDF that held a ruled box that is no longer a table, whose ids and text change (they are in `chunks_added` and `chunks_removed` and need embedding);
  - **Changed** says a ruled box on a PDF page is a table only when it sets text in columns, and that the PDF reading version is 2; **Measured** copies the numbers of `references/results/2026-12-03-pdf-tables.md`; **Known limits** adds its known limits;
  - the roadmap's 0.4.x row says issuer and parties are done, and that type, topics, main date and the second opinion come later;
  - `docs/evaluating.md` describes `evaluate --names`.
- [ ] **Step 2: Bump the versions and regenerate the schemas,** then update the 0.4.0 literals in the tests named above. Extend Task 11's upgrade test on `tests/fixtures/index_0_4`. It asserts no file but the PDF is read again (`test_upgrading_a_0_4_0_index_reads_its_pdf_again_and_carries_every_other_file` in `tests/test_folder.py` already pins that), every chunk is in `chunks_changed`, and chunks, manifest and folder metadata are stamped `0.4.1`.
- [ ] **Step 3: Write the docs** per spec §10. Known limits include:
  - names given only outside the places are missed;
  - names from a text-layer PDF reach chunks only when its lines are accepted: cross-checked by OCR, or under `--trust-native`;
  - Gemma 4 E2B and Qwen3-4B were not compared, because they need quantisation to fit 8 GB;
  - English only is measured;
  - the model's choice and its RAM and time on the build machine;
  - the cache is per machine;
  - `evaluate --names` is POSIX-only.
- [ ] **Step 4: Verify:**
  - `ruff check .`;
  - `python -m pytest -q` on Python 3.12 and 3.13;
  - `ragnaroq evaluate references/demo --out /tmp/demo`, where every exact file is `ok`;
  - `python -m build` and `twine check dist/*`.
- [ ] **Step 5: Commit:** "Release 0.4.1: issuer and parties, read by a local model and backed by rules". Tagging, the release and the upload wait for the owner.
