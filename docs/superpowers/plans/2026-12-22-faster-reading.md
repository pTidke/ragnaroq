# 0.6.2 Faster reading: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Read PDFs and folders several times faster on 4 processors, and search 50,000 chunks from a cold start in under a second, with the output 0.6.1 gives.

**Architecture:** One object, `Slots`, limits what the pages and files of a run do at once. `convert` hands each page's OCR to threads, and `index` hands each file to a thread with its own reader process and writer process, while the main thread alone writes `.ragnaroq`. A keyword index in SQLite is written by `index` and used by `search` when it matches the chunks exactly. The reading key is built for each format, so a setting of one format does not read another again.

**Tech Stack:** Python 3.12/3.13 and the core dependencies as they are. `threading`, `concurrent.futures` and `sqlite3` from the standard library.

**Spec:** [the audit's plan of action](2026-12-10-audit-plan-of-action.md), packages P0.4 to P0.6, S1 to S8 and D4, with [pages and files in parallel](../specs/2026-12-22-several-files-design.md) (S2, S3), [a reading key for each format](../specs/2026-12-22-reading-keys-design.md) (D4) and [a keyword index on disk](../specs/2026-12-22-keyword-index-design.md) (S7). Where this plan and a spec differ, the spec wins.

## Global Constraints

- **Same output.** Over the demo folder and the names tuning folder, a fresh run gives the bytes of 0.6.1, apart from `created_at`, version strings, `engine.config_sha256`, and pages that failed or whose OCR failed. `--jobs 1` and `--jobs 4` give the same bytes, apart from `created_at` and `seconds` in `names.json`.
- **An upgrade reads nothing**, apart from the files whose OCR or pages failed, each once.
- **Versions.** `READING_VERSIONS`, `CHUNKING_VERSION`, `Policy.version`, `SCHEMA_VERSION`, `METADATA_VERSION`, `MANIFEST_VERSION`, `NAMES_VERSION` and `BACKING_VERSION` all stay. The package version becomes `0.6.2` in the last task only: until then no user document may name it (`tests/test_release.py`).
- **No new dependency**, no network, no GPU. The baseline is 4 processors.
- **Do not edit the names code:** `src/ragnaroq/semantic/places.py`, `names.py`, `namer.py`, `stage.py`. A test holds their digest.
- **`chunkeval/baseline.py` is frozen.**
- **Closed data.** Never opened, copied, listed or searched: `references/retrieval/heldout.questions.jsonl`, and the scans `fw9.pdf`, `f941.pdf`, `f1040sc.pdf`, `p596.pdf`, `i1040gi.pdf` with anything built from them. Running the test suite is allowed.
- **User documents** (`README.md`, `CHANGELOG.md`, `docs/*.md`, `references/**`) carry no task or ruling numbers and no names of AI models used to write them.
- **Every task** starts from a failing test and ends with its own tests, `tests/test_release.py`, `ruff check .` and `ruff format --check src tests` green, and a commit.

## Review Focus

1. **A container with a processor quota** (`docker --cpus=1` on a machine with 16). `sched_getaffinity` says 16. The default must be 1 job, not 4 that time out. (Task 3)
2. **Ctrl-C in the middle of a long PDF or folder.** The command ends within the page being read, leaves no process behind, and the next run goes on. (Tasks 3 and 5)
3. **A run stopped between `chunks.jsonl` and `manifest.json`, or `chunks.jsonl` changed by hand.** Search must answer from the chunks the manifest lists, or say what 0.6.1 said, never from an index of other chunks. (Task 8)
4. **A folder whose path holds `?`, `#`, `%` or a space.** SQLite takes a URI, and must open that folder's file and no other. (Task 8)
5. **A file whose OCR always fails.** It is read again once or twice, then left alone, and each later run costs nothing. (Task 7)

---

### Task 1: PDFs of the cases the audit found (P0.4)

**Files:** Create `tests/pdf_cases.py`, `tests/test_pdf_layout.py`.

**Interfaces:** Produces one function a case, each returning the PDF's `bytes`, the same bytes every time: `two_columns(kind)`, `two_columns_with_table()`, `sidebar()`, `running_headers(kind)`, `hyphenated()`, `superscripts()`, `headings(kind)`, `wrong_character_map()`, `stamped_scan()`, `a0_page()`, `a3_scan(dpi)`, `huge_page(kind)`, `filled_form()`, `borderless_table()`, `table_over_two_pages(repeat_header)`, `sideways_scan()`, `upside_down_scan()`, `skewed_scan(degrees)`.

- [x] Write one test a case that asserts the behaviour the plan of action asks for, marked `xfail(strict=True, raises=AssertionError)` with the package that will fix it as the reason. Cases that already read well (`skewed_scan(3)`) are plain tests.
- [x] Run: `python -m pytest tests/test_pdf_layout.py -q`. Expected: only `xfailed` and passes, no `XPASS`, no error.
- [x] Commit.

### Task 2: One thread for each Tesseract (S1)

**Files:** Modify `src/ragnaroq/ocr/tesseract.py`, `CLAUDE.md`, `docs/development.md` where it speaks of `OMP_THREAD_LIMIT`. Test `tests/test_jobs.py` (new).

- [x] `test_tesseract_is_started_on_one_thread`: a fake `tesseract` script writes its environment to a file; assert `OMP_THREAD_LIMIT` is `1` and the rest of the caller's environment is there.
- [x] `TesseractCli.read` passes `env={**os.environ, "OMP_THREAD_LIMIT": "1"}`. The engine's identity does not change.
- [x] Check on `corpus/text.pdf` and `corpus/scan.pdf` pages: TSV byte-identical with and without the variable.
- [x] Commit.

### Task 3: Pages in parallel (S2)

**Files:** Create `src/ragnaroq/jobs.py`. Modify `config.py`, `pipeline.py`, `isolation.py`, `ocr/tesseract.py`, `cli.py`. Test `tests/test_jobs.py`.

**Interfaces, produced:**

```python
# config.py
Config.jobs: int = 0                      # out of sha256() and _reading()

# jobs.py
def count(config: Config) -> int          # config.jobs, or the usable processors up to 4; ValueError below 0
def processors() -> int                   # affinity, and the cgroup's quota rounded up; at least 1
class Stopped(BaseException)              # raised in a job when the run stops
class Slots:
    def __init__(self, jobs: int)
    jobs: int
    def share(self, engine) -> OcrEngine  # same name and version(); read() waits for its turn
    def turn(self, *things) -> ContextManager[float]   # their locks, then one OCR slot; gives the seconds waited
    def alone(self, thing) -> ContextManager[None]     # its lock only
    def image(self) -> None; def image_done(self) -> None
    def watch(self, worker) -> ContextManager[None]    # stop() kills its process
    def stop(self) -> None
    def pages(self) -> ContextManager     # .run(function, *args) -> a function giving the result; inline for one job

# pipeline.py
def convert(..., slots: Slots | None = None) -> Document
```

- [x] The tests the spec lists for pages, and `test_a_container_with_a_quota_of_one_processor_gets_one_job` (a fake `cpu.max` of `100000 100000`, and `max 100000` for none).
- [x] `--jobs N` on `convert`, `index` and `evaluate`; `test_jobs_must_not_be_negative` (exit code 2 and one line, like every other option).
- [x] Measure the `text` and `scan` files of the bench: at least 3 times as fast as 0.6.1.
- [x] Commit.

### Task 4: A reading key for each format (D4)

**Files:** Modify `folder.py`, `config.py`. Create `tests/test_folder_keys.py`, `tests/fixtures/index_0_6_1/`, `tests/fixtures/make_index_0_6_1.sh`. Update `tests/test_folder.py` where it calls `_settings` and `_hash`.

**Interfaces, produced:**

```python
# config.py
RULE_VERSIONS: dict[str, str]
# folder.py
def _settings(config, engines, third_reader, describer=None) -> dict   # what a run's keys are made from
def _body(settings: dict, fmt: str) -> dict
def _hash(settings: dict, fmt: str) -> str
def _key_0_6_1(settings: dict, fmt: str) -> str    # "" when a rule of the format has changed since
def compare(old, new, leftover=..., relabelled=..., same: dict[str, str] = {}) -> Changes   # file id -> 0.6.1's key
```

- [x] The fixture first, made by 0.6.1 from its tag's code, then the spec's tests, then the code.
- [x] Commit.

### Task 5: Files in parallel (S3)

**Files:** Modify `folder.py`, `isolation.py`, `jobs.py`. Test `tests/test_jobs.py`.

**Interfaces, produced:**

```python
# isolation.py
class Writer(_Worker):
    def cut(self, document: Document | None, out: Path, config, override, path: str) -> bool   # False: do it yourself
# folder.py
def _cut(document, out, config, override, path) -> None       # write() and mentions.json, in either process
class _Files   # .room(), .add(run, finish), .put(entry), .drain()
```

- [x] The tests the spec lists for files.
- [x] Measure the `mixed` folder of the bench: at least 2.5 times as fast.
- [x] Commit.

### Task 6: Very large pages (S5)

**Files:** Modify `native.py`, `isolation.py`, `pipeline.py`, `third.py`, `config.py`, `folder.py`, `evaluate.py`. Test `tests/test_large_pages.py` (new), `tests/test_pdf_layout.py`, `tests/test_folder_keys.py`, `tests/test_evaluate.py`.

**Interfaces, produced:** `Config.min_render_dpi: int = 100`; `native.fitting_dpi(page, dpi, max_pixels) -> int`; flags `render.reduced` (informational) and `render.too-large` (review on a page with a text layer, blocking on a scan).

- [x] `a0_page` and `a3_scan(100)` read, with `render.reduced`; `huge_page("text")` keeps its lines, not cross-checked, with `render.too-large`; `huge_page("scan")` is blocked by it, and the message holds the page's size and the limit.
- [x] `test_the_floor_changes_only_the_pdf_key`, `test_evaluate_caches_by_the_floor`, `test_a_failed_page_says_why`, `test_the_third_reader_never_reads_a_page_drawn_smaller`: its rule was measured on lines drawn at 300 dots an inch, so a page too large for that keeps its disputed lines for a person, as today, and says why.
- [x] Commit.

### Task 7: OCR that timed out is tried again (S4)

**Files:** Modify `ocr/__init__.py`, `ocr/tesseract.py`, `pipeline.py`, `folder.py`, `config.py`, `cli.py`. Test `tests/test_folder_retry.py` (new).

**Interfaces, produced:** `ocr.EngineTimeout(RuntimeError)`; `Config.ocr_timeout_seconds: float = 120.0` and `--ocr-timeout SECONDS` on `convert` and `index`; `FileEntry.retry: str = ""` (`"ocr"` or `"page"`) and `FileEntry.ocr_limit: float = 0`, both left out of the JSON when empty; page rule `ocr.timeout` (blocking).

- [x] The six tests the plan of action lists, and `test_a_file_whose_ocr_always_fails_is_left_alone`.
- [x] A file read again under the same key is in `changes.json` when the rows of its chunks differ: `test_a_retry_that_changes_a_verdict_is_listed`.
- [x] Found in review: a second try that has less of some page or image is not kept (`test_a_try_that_loses_a_page_is_not_kept`), and a run with a shorter limit makes none (`test_a_shorter_ocr_timeout_is_no_reason_to_try_again`).
- [x] Commit.

### Task 8: The keyword index (S7)

**Files:** Create `src/ragnaroq/keyword.py`, `tests/test_keyword_index.py`. Modify `chunkeval/bm25.py`, `serve/folder.py`, `serve/search.py`, `serve/mcp.py`, `folder.py`, `references/bench/make_corpus.py`.

**Interfaces, produced:**

```python
# chunkeval/bm25.py
TOKENS_VERSION = "1"
def idf(docs: int, holding: int) -> float; def norms(lengths: Sequence[int], b: float = B) -> list[float]
def weight(tf: int, idf: float, norm: float, k1: float = K1) -> float
def best(query: str, k: int, weights: Callable[[str], Iterable[tuple[int, float]]], allowed=None) -> list[tuple[int, float]]
# keyword.py
def write(chunks: IO[bytes], target: Path) -> None  # it hashes what it reads
def is_of(where: Path, chunks_sha256: str) -> bool
def open_stored(state: Path, ids: Iterable[str]) -> Stored | None
# serve/folder.py
ServedFolder.on_disk: bool
```

- [x] The tests the spec lists, `test_a_folder_name_with_uri_characters` and `test_a_run_stopped_before_the_manifest_is_searched_as_before`.
- [x] Measure the `search` folder of the bench: under 1 s and under 150 MiB.
- [x] Commit.

### Task 9: What a run did, and `status` (S8)

**Files:** Modify `folder.py`, `policy.py`, `cli.py`, `serve/folder.py`, `serve/index.py`. Create `src/ragnaroq/status.py`, `tests/test_folder_steps.py`, `tests/test_run_report.py`, `tests/test_status.py`.

**Interfaces, produced:** `Step` (`path`, `action`: "read", "cut", "reused" or "skipped", `why`, `seconds`, `unchecked_pages`); `IndexReport.steps: list[Step]` and `.seconds: float`; `index(..., each=None)`, called with the entry and the step of each file; `folder.plan(root, config, ...) -> Plan` (`steps`, `removed`, `notes`), which writes nothing and takes no lock; `policy.review_reasons(document) -> Counter[str]`; `status.look(root) -> Status`; `ragnaroq status FOLDER [--json]`; `index --quiet`, `--verbose`, `--dry-run`.

One place, `_Planner.todo`, decides what is done with a file. The run and `plan` both ask it, so a dry run cannot say something else than what the run does.

- [x] `test_folder_steps.py`: the plan equals the run in every scenario, and writes nothing.
- [x] `test_run_report.py`: `test_the_summary_adds_up`, `test_quiet_prints_only_problems`, `test_verbose_gives_seconds_a_file`, `test_a_dry_run_says_what_and_why_and_writes_nothing`, `test_a_dry_run_loads_and_fetches_no_model`.
- [x] `test_status.py`: `test_status_of_an_indexed_folder`, `test_status_says_when_the_keyword_index_is_missing_or_old`, `test_status_says_what_each_vector_index_covers`, `test_status_writes_nothing`.
- [x] Commit.

### Task 10: A cheaper image for Tesseract (S6)

- [x] Compare the TSV of a grey PGM with that of today's PNG on every page of the reference scans (`f1040`, `fw4`, `p15`, `p501`, `p505` and the code table, in their four profiles) and of the bench. Record the result in `references/results/`. Every page of both is grey, and every one is identical. The IRS documents themselves and the sample folders have pages with colour: identical as raw colour pixels (PPM), and none identical when made grey.
- [x] Only if every page is byte-identical: switch, and commit. Otherwise leave the code and say so in the results file. So a page with no colour goes as PGM, and a page with any colour as PPM (`tests/test_tesseract.py`).

### Task 11: Today's limits, and what `--trust-native` does (P0.6)

**Files:** Modify `docs/limits.md`, `README.md`, `src/ragnaroq/cli.py`, `docs/how-it-works.md`, `docs/ocr.md`.

- [x] One entry for each limit the plan of action lists for P0.6, without its package number. Each was checked against the code first; one was wrong (an XML file with a DTD is read, only one that declares entities is refused).
- [x] `--trust-native` accepts text-layer lines that no OCR has read, because no engine ran or it failed on the page. With an engine the cross-check still runs, so the option saves no time.
- [x] `test_the_limits_page_lists_only_file_types_that_are_skipped`, `test_every_page_that_explains_trust_native_says_that_an_engine_still_checks`.
- [x] Commit.

### Task 12: Each model stage once (P0.5)

- [x] Fetch and run EasyOCR, the third reader, the names model, the image describer and the embedding model on their tuning sets, with 0.6.1's code. Record seconds a page or a document, and the scores beside the published ones, in `references/results/`.
- [x] Commit.

### Task 13: The release

- [x] The release gate of the plan of action, Phase 1. Record it in `references/results/`.
- [x] `CHANGELOG.md`, `docs/upgrading.md`, `docs/commands.md`, `docs/output.md`, `docs/development.md`, `docs/status.md`, `CLAUDE.md`, and the version. Update what `tests/test_release.py` pins.
- [x] A review of the whole branch by a fresh reader, and the full suite.
- [x] Commit and push. Tagging and publishing are the owner's.
