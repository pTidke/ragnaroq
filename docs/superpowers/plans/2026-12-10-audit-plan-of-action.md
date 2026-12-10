# After the 0.6.1 audit: plan of action

> **For agentic workers:** this is the master plan, not a task list. Do not write code from it directly. Each package below says what it needs first: a spec (`docs/superpowers/specs/`), a task plan (`docs/superpowers/plans/`), or both. Write those with superpowers:brainstorming and superpowers:writing-plans, then implement with superpowers:subagent-driven-development or superpowers:executing-plans. Read [Ground rules](#ground-rules) and [Held-out data](#held-out-data-the-audit-opened) before anything else.

**Goal:** Fix every defect the audit of RAGnaroq 0.6.1 found and make the improvements it suggested, in an order that delivers the largest gains first and keeps every published number honest.

**Approach:** A short Phase 0, then seven phases. Each ends in a release that works on its own. Speed comes first, because it changes no output and makes every later re-read cheap. Then the text of PDFs, then how files keep their identity between runs, then chunks and metadata, then search, then more kinds of file. GPU support, project health and measurement run beside them.

**Tech stack:** Python 3.12 and newer; the readers the project already uses (pdfplumber, pypdf, pypdfium2, python-docx, openpyxl, python-pptx, lxml, markdown-it-py); Tesseract through its command line; SQLite from the standard library for the keyword index; PyTorch and transformers only inside the optional extras.

**Source:** the audit of 10 December 2026, made on commit `089c33f` (0.6.1). The audit changed nothing in the repository. Every package below repeats its own evidence, so this file can be read without the audit.

## How to read this plan

Each package has an id (`S1`, `L2`, ...) and the same fields:

- **Problem**: what a user sees today.
- **Evidence**: the measurement, with a label saying how far to trust it.
- **Change**: what to do and where, with file and line as of 0.6.1.
- **Tests**: the tests that must fail before the change and pass after it.
- **Done when**: the measurable result.
- **Upgrade**: what a user's next `ragnaroq index` does because of it.
- **Size**: S (a task plan of a few tasks), M (a short spec and a plan of 5 to 10 tasks), L (a spec, usually a reference set, and a longer plan).

Evidence labels:

| Label | Meaning |
| --- | --- |
| Ran | The auditor ran it and saw the result. |
| Saved | Output saved by one of the audit's parallel reviews, read but not run again. |
| Notes | From the metadata review's written notes; only the title and filter findings were checked again. |
| Code | Read in the source, not exercised. |

The test machine had 4 CPUs, no GPU, Tesseract 5.3.4 and Python 3.12.3.

Two words describe flags throughout:

- A **review** flag must send the line or the file to a person.
- An **informational** flag is recorded and sends nothing to review.

How each is written depends on the format (`needs_review`, `src/ragnaroq/policy.py:279`). Any file needs review when a line, table or figure is not accepted. Beyond that, a PDF needs review because of a blocking document or page flag, and any other file because of any document or page flag whose rule is not in `INFORMATIONAL` (`src/ragnaroq/policy.py:276`). A flag on a PDF's line counts only when the policy sets it, since `decide` first drops the ones a reader set (`src/ragnaroq/policy.py:232`). Each package's spec chooses the rule name and the severity to match. The rule names in this plan are proposals.

## Ground rules

These come from the repository's own rules and hold for every package.

- **The core stays offline and deterministic.** Model stages are optional extras, switched on explicitly. The core install gains no dependency without the owner's decision.
- **Verdicts come from fixed rules.** No engine's confidence decides a line. A repair is never silent: it is kept as a reading or a flag that names its rule.
- **Everything stays anchored.** A step that moves, joins or leaves out a line keeps the line and its place in `document.json`.
- **Version what changes.**
  - What a reader writes: raise that format's number in `READING_VERSIONS` (`src/ragnaroq/readers/__init__.py`).
  - How chunks are cut: raise `CHUNKING_VERSION` (`src/ragnaroq/semantic/rules.py:40`).
  - A trust rule: raise `Policy.version` (`src/ragnaroq/config.py:22`); after D4, the version of each part of the policy the rule applies to. A check in `validators.DEFAULT` (`src/ragnaroq/validators/__init__.py:13`) runs on every line the policy decides, whatever its source (`src/ragnaroq/policy.py:54`), so a change there raises the version of every part.
  - The output contract: raise `SCHEMA_VERSION` (`src/ragnaroq/model.py:13`) and regenerate both schemas.
  - What the names model reads or answers: raise `NAMES_VERSION`. How its kept reply is grounded and backed: raise `BACKING_VERSION` (`src/ragnaroq/semantic/stage.py:44-45`).
- **A new setting says which keys it enters.** Today a new field, even at its default, makes every file of every format be read again:
  - `Config._reading` (`src/ragnaroq/config.py:157`) hashes every field of `Config` that is not on its ignore list into the reading key of every format.
  - `Config.sha256()` (`src/ragnaroq/config.py:142`) hashes every field but `names` (`src/ragnaroq/config.py:144`) into `engine.config_sha256`, which each `document.json` records.
  - `_settings` (`src/ragnaroq/folder.py:643`) puts the whole policy into the key of every format.

  So each new field is placed:
  - A setting that does not change what is read (`jobs`) joins the ignore list of `_reading` and is left out of `sha256()`. So does `device`, but a model may read differently on another device, so each engine names that device in its own identity (G1).
  - A time limit (`ocr_timeout_seconds`) joins the ignore list of `_reading`, as `file_timeout_seconds` does. When a page or an image reaches it, the file's entry records the limit, and a run with a longer limit reads the file again. Today only a file that failed whole records its limit (`FileEntry.limit`, `src/ragnaroq/folder.py:129` and `:1504-1506`), and `_carry` reads it again under a longer one only while its status is `failed` (`src/ragnaroq/folder.py:832-833`). An OCR time-out leaves the file `ok` or `review`, not `failed`, so S4 adds a field and a check of its own.
  - A setting that changes how only PDFs are read (`min_render_dpi`, L2's `drop_furniture`) joins the ignore list of `_reading` and goes into the PDF part of the key, beside `pages` in `_settings` (`src/ragnaroq/folder.py:645-648`). The ignore list also takes it out of `reading_sha256()`, which keys the cache of `ragnaroq evaluate` (`src/ragnaroq/evaluate.py:397`), so the key of that cache must take it too.
  - A setting that changes only metadata or chunks (M4's fiscal-year start and day-and-month order) joins the ignore list of `_reading` and goes into the chunking key, beside `chunk_chars` (`_chunking_key`, `src/ragnaroq/folder.py:681-689`).

  D4 pins the default reading key of each format, written out as literal values. The test uses no OCR engine, third reader or describer and fixes the reader's name, because each of these holds installed versions (`src/ragnaroq/folder.py:616-620`, `:649-651`). A new field that is not placed changes these keys and fails that test. The pinned keys do not cover `sha256()`, so each field left out of it has its own test, as `jobs` has in S2.
- **Every release says what an upgrade does.** A section in `docs/upgrading.md`: what is read again, what `changes.json` lists, what to do in a vector database. And an entry in `CHANGELOG.md`.
- **Tests first.** Each package starts by turning its evidence into a failing test. The full suite and `ruff check .` stay green. The suite today: 3,832 passed, 17 skipped, 93% coverage, 15.5 minutes.
- **Tune on tuning sets only.** A held-out set is scored once, by the release gate, after the rules are frozen.
- **The names code is tied to published scores.** How `src/ragnaroq/semantic/places.py`, `names.py`, `namer.py` and `stage.py` turn a document into names changes only inside package M5, with a new held-out set. Other packages may still change the names by changing the document or the paragraphs built from it, as L3 does. G1 to G3 and H3 may edit these files too, but a run on a CPU must still give the same names under the same names key (`src/ragnaroq/semantic/stage.py:147`).
- **Hardware baseline:** 4 CPUs and no GPU. Nothing may need a GPU.

## Held-out data the audit opened

This section comes before any work because it limits what later gates can claim.

The audit ran six parallel reviews. Two of them copied held-out reference data into their scratch folders, and the auditor later ran some of their scripts without noticing what one folder was.

| Set | What was done with it | Still closed? |
| --- | --- | --- |
| `references/chunking/public/` (5 documents) | Indexed. Chunk statistics computed: token counts, tiny chunks, sentence boundaries. A few chunk texts printed. | No |
| `references/chunking/public.questions.jsonl` (64 questions) | Used as search queries to count repeated hits. Up to three of the questions were printed, with the cites of their hits. No answer was scored. | No |
| `references/names/heldout-a/`, `heldout-b/` and their label files | Indexed. Their defined terms were used as search queries. The labels were used to compute what a perfect model would score, and where the labelled issuers sit. | No |
| `references/retrieval/heldout.questions.jsonl` | Not opened. | Yes |
| The held-out OCR scans (`references/README.md`) | Not opened. | Yes |

All three opened sets had already been scored once by their own release gates, so no published number is affected. What changes is their future use: findings C3, C5, M5 and Q1 below rest partly on them, so they can no longer serve as unseen data for the fixes those findings lead to.

The numbers quoted in this plan were computed again on the tuning sets alone, except where a line says otherwise.

Package P0.1 deals with this.

## Decisions for the owner

These are yours to make. Each blocks the packages named, and each row gives my recommendation.

| # | Decision | Recommendation | Blocks |
| --- | --- | --- | --- |
| 1 | Stay retrieval only, or add answer generation and connectors to other sources? | Stay retrieval only. The README says so, and the MCP server with citations is the product; the host writes the answer. | Scope of phases 5 and 6 |
| 2 | Default for `--jobs`: all usable CPUs up to 4, or 1? | Up to 4. The output is the same as with `--jobs 1`, apart from the times it records (`created_at`, and with `--semantic` the seconds in `names.json`), as long as no run reaches a time limit; `--jobs 1` gives today's behaviour. The cost is memory: when `index` reads several files at once (S3), each is read in a worker process of its own, which may use `--page-memory-mb` (2,048 MB by default), so 4 jobs can reach about 8 GB. The limit stays one for each worker: a shared one would let `--jobs` decide which pages fail. | S2, S3 |
| 3 | When a file is moved, keep path-based chunk ids and report the move, or switch to content-based ids? | Keep path-based ids and add a `moved` list to `changes.json`. Content-based ids collide for two copies of one file. | D1 |
| 4 | Collapse identical hits in search by default? | Yes, and show the other places under `also_at`. | D2, Q1 |
| 5 | Leave running headers, footers and page numbers out of chunks by default? | Yes, with `--keep-furniture`. They stay in `document.json`. | L2 |
| 6 | A fiscal year with no stated start: keep assuming April, or give no dates unless a setting says? | A setting, with April kept as the default for one release and a note in the output. | M4 |
| 7 | May optional extras add dependencies (a reranker model, `odfpy`, `extract-msg`, `PyYAML`)? | Yes, each in its own extra, never in the core. | Q3; `.odt`, `.ods`, `.odp` in X3; `.yaml` in X4; `.msg` in X5 |
| 8 | Are source code files and archives in scope? | Source code as plain text, yes. Archives, later. | X7, X8 |
| 9 | Who writes the new held-out questions? | A person who does not work on the rules, as `references/retrieval/write_questions.md` describes. | P0.1 |
| 10 | Version numbers: 0.6.2, 0.7.0, 0.7.1, 0.8.0, 0.8.1, 0.9.0, with 0.5 kept for the review UI? | Yes. The second part of Phase 2 and the roadmap's remote half each take the next free number when they ship. | Release notes |
| 11 | With `--trust-native`, the OCR cross-check still runs whenever an OCR engine is used, so the option saves no time. Should it skip the cross-check? | No. Keep the cross-check. It flags a wrong text layer where the OCR reading differs in a word holding a digit or in a negation, or is less similar than `min_similarity` (0.90). A map that changes only a few letters of a long line, and none in such a word, passes, unless `--same-letters` is given. Correct the option's description (P0.6). | P0.6, L7 |

## Order of work

| Release | Phase | Theme | What an upgrade re-reads |
| --- | --- | --- | --- |
| 0.6.2 | 0 and 1 | Honest limits; faster reading with the same output; a reading key for each format | Nothing, except files with pages that failed, or whose OCR failed, before (S4) |
| 0.7.0 | 2, first part | PDF text in the right order | Every PDF, once. Word, Excel, PowerPoint, HTML and Markdown files are read again too (A2 and L5), with no OCR except for their images. Every file is cut again (L2, L3, T2) |
| When its reference sets are ready | 2, second part | Harder PDFs: turned scans, tables that can be accepted, Hindi, fewer wrong lines, very long files | Every PDF, once more; Word, Excel, PowerPoint, HTML and Markdown files too if A1 or I1 changes a rule for lines read from images |
| 0.7.1 | 3 | Files keep their identity; everyday use | Nothing; the manifest is upgraded in place, and every chunk is listed once in `chunks_changed` (D1, D2) |
| 0.8.0 | 4 | Chunks and metadata that fit real documents | Word, Excel, PowerPoint, HTML and Markdown files once; every file is cut again |
| 0.8.1 | 5 | Better first results | Nothing |
| 0.9.0 | 6 | More kinds of file | Nothing; new files are read |
| Any time after 0.6.2 | 7 | GPU | Nothing while EasyOCR, the describer and the third reader stay on the device they use today. One that moves reads its files again, once (G1) |
| Continuous | H, E | Project health; measurement | Nothing, except after H2. The reading key holds the installed versions of the PDF libraries and of lxml (`src/ragnaroq/folder.py:616-619`, `src/ragnaroq/readers/__init__.py:53-69`). So where a raised floor makes the upgrade install a newer pypdf, every PDF is read again once, and where it installs a newer lxml, every HTML file |

Where the roadmap's own items fit:

- **0.5, the review UI:** after 0.7.0. Phase 2 removes many flags and adds new kinds, so the UI should be built against them.
- **The remote half** (the roadmap's 0.6.x: HTTP, logins, several folders, a container): a release of its own, any time after 0.6.2. It needs S7, which stops search from building the keyword index in memory.
- **Store adapters:** after D1, which settles what a move looks like in `changes.json`.

Why this order:

1. Speed first: phases 2 and 4 each make users read files again, and Phase 1 makes that 3 to 4 times cheaper.
2. PDF text before chunks: a chunk rule tuned on text in the wrong order is tuned on the wrong thing.
3. Identity before search: de-duplication in search (Q1) builds on knowing which files are copies (D1, D2).
4. Keys before reading changes: D4 ships in 0.6.2, so that a rule that concerns only PDFs re-reads only PDFs in Phase 2.

---

## Phase 0: before any fix

### P0.1 Replace the held-out sets the audit opened

- **Problem:** see [Held-out data](#held-out-data-the-audit-opened).
- **Change:**
  1. Add a dated note to `references/chunking/README.md` and `references/names/README.md` saying what was opened, when and how.
  2. Treat the chunking public half and names sets A and B as development sets from now on.
  3. Before any Phase 4 commit, commit **chunking held-out set 2**: at least 8 public documents from sources not used before, and at least 100 questions.
  4. Before M5, commit **names held-out set C**, built as `references/names/fetch_heldout.py` builds A and B, from sources listed `unused` in `chosen.txt`.
  5. Before the Phase 5 gate, commit **retrieval held-out set 2**: at least 150 paraphrase questions over new documents. The present held-out half was scored once for 0.6, so a second score on it proves less.
- **Tests:** integrity tests for each new set, as `tests/test_names_refs.py` and `tests/test_retrieval_refs.py` do today: the files and their hashes, never the content.
- **Done when:** the notes and the three sets are committed, each set before the first commit of the work it gates.
- **Size:** M. Needs decision 9.

### P0.2 A `CLAUDE.md` that carries the rules

- **Problem:** nothing in the repository tells an agent session which data is closed. The rule lives in each plan's constraints, so a session that starts without a plan does not see it. That is how P0.1 came about.
- **Change:** a short `CLAUDE.md` at the repository root with:
  - the closed paths, and the rule that no command, script or sub-agent may open, copy, list or index them outside a named release gate;
  - the test commands from `docs/development.md`;
  - the ground rules above, in ten lines;
  - a pointer to this plan.
- **Done when:** a new session lists the closed paths when asked what it must not open.
- **Size:** S.

### P0.3 A speed baseline that can be run again

- **Problem:** the project publishes accuracy numbers and no speed numbers, so Phase 1 has nothing to be measured against.
- **Change:** `references/bench/make_corpus.py` builds a fixed corpus, and `references/bench/run.py` times it and prints a table. The corpus:
  - a 60-page text PDF and a 20-page scanned PDF;
  - 200 mixed Word, Excel, HTML and Markdown files;
  - an indexed folder of 50,000 chunks.

  The measures: PDF pages a second with the OCR cross-check; scanned pages a second; files a second on the mixed folder; wall time and peak memory of one cold `ragnaroq search`; chunks embedded a second.
- **Done when:** `references/results/2026-12-speed-baseline.md` holds the 0.6.1 numbers, and a second run on the same machine is within 10%.
- **Size:** M.

### P0.4 Test files for the PDF cases the audit used

- **Problem:** the audit's PDFs were made in a scratch folder that no longer exists.
- **Change:** `tests/pdf_cases.py`, generator functions built on reportlab (already in the `test` extra). One function per case:
  - `two_columns(aligned | offset | wide_gutter)`, `two_columns_with_table`, `sidebar`;
  - `running_headers(same | odd_even | chapter_titles)`, `hyphenated`, `superscripts`;
  - `headings(bold_sentence | pull_quote | capitals | numbered)`, `wrong_character_map`;
  - `stamped_scan`, `a0_page`, `a3_scan(dpi)`, `filled_form`;
  - `borderless_table`, `table_over_two_pages(repeat_header)`;
  - `sideways_scan`, `upside_down_scan`, `skewed_scan(degrees)`.

  `tests/test_pdf_layout.py` asserts, for each case, the behaviour it should have, marked `xfail(strict=True)`. The test fails today, as expected. The fix for a case makes its test pass, which strict mode reports as a failure until the marker is removed. So no fix goes unnoticed, and no marker outlives its fix.
- **Done when:** every case in phases 1 and 2 has its generator and its `xfail(strict=True)` test.
- **Size:** M.

### P0.5 Run each model stage once

- **Problem:** the audit ran no model stage except the default embedding model, which was fetched and worked (5 chunks embedded, hybrid search answered). EasyOCR, the third reader, the names model and the image describer were not run.
- **Change:** fetch each with its download flag (`README.md`, "Model files are fetched only when you ask") and run it on its tuning set. Record seconds per page or document on 4 CPUs beside the published accuracy.
- **Done when:** `references/results/` holds a dated file with those times, and any difference from the published scores is explained.
- **Size:** S. It is also the baseline Phase 7 needs.

### P0.6 Write today's limits down

- **Problem:** `docs/limits.md` does not mention most of what the audit found, so a user learns it the hard way.
- **Change:** add to `docs/limits.md`, each until its package ships: columns (L1), headers and footers (L2), hyphenation (L3), scans with a text stamp (L4), footnote marks (L5), headings (L6), a wrong text layer when no OCR runs (L7), tables without ruled lines (T1), tables over two pages (T2), tables that always need review (T3), form values (F1), turned scans (R1), large pages (S5), the 512-token limit (C1), HTML navigation (C3), titles (M1), files tracked by path (D1), the file types skipped (X1 to X8).

  Also correct what the documentation says `--trust-native` does. `README.md:148` and the option's help (`src/ragnaroq/cli.py:294`) say, with no condition, that it accepts clean text-layer lines with no OCR cross-check. `docs/how-it-works.md:53` limits the switch to "when you have no second reader", but its last clause has no condition. `docs/ocr.md:18` says it under "Without an OCR engine", where it holds, except that a text layer over a page-sized image is not "still checked" there: its lines are flagged `crosscheck.not-run` (`src/ragnaroq/policy.py:76`). In fact the option only sets `Policy.accept_native_without_crosscheck` (`src/ragnaroq/cli.py:563-564`), and the cross-check still runs whenever an OCR engine is used (`src/ragnaroq/pipeline.py:209`). The policy is read only for a line that has no other reading (`src/ragnaroq/policy.py:75-77`). So when an OCR engine runs (one is installed and `--ocr none` is not given, `src/ragnaroq/cli.py:519` and `:617`), every text-layer line on a page it reads gets a second reading. A line in whose box OCR found nothing gets an empty one (`src/ragnaroq/pipeline.py:179-185`) and is flagged `crosscheck.disagreement` (`src/ragnaroq/policy.py:58-72`). The option changes a verdict only on a page where the engine failed (`ocr.reader-failed`, `src/ragnaroq/pipeline.py:106-113`): its lines have no second reading, and the clean ones are accepted without a cross-check, unless the page is `native.image-backed` (`src/ragnaroq/policy.py:76`) or the line is in a table (`table.member`, `src/ragnaroq/policy.py:56-57`). The option saves no time. With no engine, or with `--ocr none`, only the validators check the text layer (`src/ragnaroq/policy.py:54`), and a wrong map that gives ordinary letters passes them (L7). See decision 11.
- **Done when:** each finding in this plan is either fixed or listed there, and the description of `--trust-native` matches the code.
- **Size:** S.

---

## Phase 1 (0.6.2): faster reading, same output

Phase 1 also takes D4 from Phase 3. D4 changes no line, chunk or verdict, and it must come before Phase 2, so that rules that concern only PDFs re-read only PDFs. It does change the reading key that each manifest entry records (`src/ragnaroq/folder.py:863`). `compare` lists a file whose key changed (`src/ragnaroq/folder.py:1012-1026`), and with `--semantic` a file's names key is made from its reading key (`src/ragnaroq/folder.py:1241`, `src/ragnaroq/semantic/stage.py:147-150`). So D4 must see that its new keys list no file in `changes.json` and send no file to the names model again. The gate checks both.

The gate for the release, on the demo folder and the names tuning folder:

- An upgrade run over a folder that 0.6.1 indexed reads only the files that S4 tries again: those with pages that failed, or whose OCR failed, before. `changes.json` lists nothing else. The run after it reads no file again because of the new keys. With `--semantic`, neither run sends a file to the names model again because of them.

  The format stamps stay `0.4.2`, the manifest's included (`MANIFEST_VERSION`, `src/ragnaroq/folder.py:82`): a last manifest with another stamp lists every chunk in `chunks_changed` (`src/ragnaroq/folder.py:1586-1590`). So each key Phase 1 adds to `FileEntry` is left out at its default: a 0.6.1 manifest loads as it is, and an entry with nothing new is written as before. The changelog and `tests/test_release.py:114` say why the stamp stays.
- A fresh run writes the same `document.json` and `chunks.jsonl` for every file as 0.6.1, with the same Python, packages and OCR engine (`engine.components` records them) and with no time limit reached, except for:
  - `created_at`, the time of the run (`src/ragnaroq/pipeline.py:275`, `src/ragnaroq/readers/_build.py:55`);
  - pages that failed before;
  - pages and images whose OCR failed or ran out of time before, which depend on the machine's load (`ocr.reader-failed`, `src/ragnaroq/pipeline.py:106-113`; `image.ocr-skipped`, `src/ragnaroq/figures.py:394-395`);
  - the version strings (`engine.version`, and the manifest's `ragnaroq`);
  - `engine.config_sha256`. `Config.sha256()` (`src/ragnaroq/config.py:142`) hashes every field but `names` and, after S2, `jobs`, so the new fields of S4 and S5 change it.

  The manifest's reading keys change with D4, and `index/keyword.sqlite` is new (S7). `engine.policy_version` keeps its value: D4's spec says how, once `Policy.version` is split (`src/ragnaroq/pipeline.py:271`, `src/ragnaroq/readers/_build.py:51`).
- The state folder is byte-for-byte the same between `--jobs 1` and `--jobs 4` on the same build, except for two clock readings: `created_at` in each `document.json` and, with `--semantic`, `seconds` in each `names.json` (`src/ragnaroq/semantic/stage.py:340-348`). It holds only when neither run reaches a time limit. The comparison pins both values first, as `tests/fixtures/make_index_0_4.sh` pins `created_at`.
- The speed baseline (P0.3) shows the gains below.

### S1 Run Tesseract on one thread

- **Problem:** Tesseract starts with its default threading. It is slower that way, uses three times the CPU, and on a busy machine it stalls.
- **Evidence (Ran):** 8 dense pages at 200 dpi, idle machine.

  | How | Wall | CPU |
  | --- | --- | --- |
  | As shipped, one page at a time | 22.0 s | 55.8 s |
  | `OMP_THREAD_LIMIT=1`, one page at a time | 18.5 to 19.0 s | 18.3 to 18.8 s |

  The output was byte-identical. With the machine loaded, one page took over 90 s as shipped and 0.7 s on one thread.
- **Change:** `src/ragnaroq/ocr/tesseract.py:60`: pass `env={**os.environ, "OMP_THREAD_LIMIT": "1"}` to `subprocess.run`. The engine's identity does not change, so no file is read again.
- **Tests:** `test_tesseract_is_started_on_one_thread`, with a fake `tesseract` program that writes its environment to a file.
- **Done when:** CPU time is within 10% of wall time, and the TSV output of the reference pages has the same SHA-256 as before.
- **Upgrade:** none.
- **Size:** S.

### S2 Read several pages at once

- **Problem:** the pages of a PDF are read one after another, and the OCR cross-check is 92 to 94% of the time (Saved: a 60-page text PDF).
- **Evidence (Ran):** the same 8 pages, four at a time on one thread each: 5.3 to 6.2 s against 22.0 s as shipped, with identical output. That is 0.66 to 0.78 s a page against 2.75 s.
- **Change:**
  - `Config.jobs: int = 0`, where 0 means the usable CPUs up to 4 (`len(os.sched_getaffinity(0))` where it exists, else `os.cpu_count()`). `--jobs N` on `convert`, `index` and `evaluate`.
  - In `convert()` (`src/ragnaroq/pipeline.py:216-256`), keep reading pages one by one from `PageReader`, and hand each page's OCR work (`_scanned`, or `_others` and `_attach`) to a thread pool of `jobs`. Pages are appended in page order.
  - Hold at most `jobs + 1` page images at a time.
  - An engine says whether it may be called from several threads: `parallel: bool` on the engine, `True` for `TesseractCli`, `False` by default. An engine without it runs under a lock (EasyOCR and every in-process model).
  - `jobs` does not change what is read, so it is left out of both hashes. It joins the ignore list of `Config._reading` (`src/ragnaroq/config.py:157`) and is left out of `Config.sha256()` (`src/ragnaroq/config.py:142`). Without the first, every file is read again on upgrade. Without the second, `engine.config_sha256`, which every `document.json` records, differs between `--jobs 1` and `--jobs 4`. The output is the same for any `jobs` while no page reaches a time limit. More jobs add load, so they can make a page reach one. S4 then tries the file again, but not for the third reader's limits: a line it did not finish within `line_seconds` stays `third-reader.unread` (`src/ragnaroq/ocr/paddle_vl.py:86-87`, `src/ragnaroq/third.py:153-155`), and lines left when `--third-reader-budget` runs out stay unread, under `third-reader.budget` (`src/ragnaroq/third.py:173-180`).
- **Tests:**
  - `test_jobs_changes_neither_hash` (`folder_reading_sha256()` is the same for `jobs` of 1 and 4, and as 0.6.1 computes it; `sha256()` is the same for both);
  - `test_pages_keep_their_order_with_four_jobs` (a fake engine that sleeps a different time for each page);
  - `test_an_engine_that_is_not_parallel_is_never_called_twice_at_once`;
  - `test_one_failing_page_does_not_lose_the_others_with_four_jobs`.
- **Done when:** `document.json` is byte-identical between `--jobs 1` and `--jobs 4`, apart from `created_at`, for every reference PDF and every P0.4 case, when no page reaches a time limit in either run, and the 60-page PDF reads at least 3 times as fast on 4 CPUs.
- **Upgrade:** none.
- **Size:** M. Needs decision 2.

### S3 Read several files at once

- **Problem:** `ragnaroq index` reads one file at a time (`src/ragnaroq/folder.py:1533`), with one worker process.
- **Change:** in `_run` (`src/ragnaroq/folder.py:1438`):
  - The walk, the hashing and the choice between reusing and reading stay on the main thread, in walk order.
  - Files that must be read go to a pool of `jobs` threads. Each has its own `_Context` and its own `FileReader` worker process.
  - Results are taken in walk order, so `done()` and `settled()` run on the main thread and the progress lines keep their order.
  - One semaphore of `jobs` slots is shared with S2, so pages times files never exceeds `jobs` Tesseract processes.
  - The describer, the third reader and the names model stay one at a time, under a lock.
  - At most `jobs + 1` files' bytes are held at once.
- **Tests:**
  - `test_four_jobs_write_the_same_state_as_one` (manifest, `chunks.jsonl`, `changes.json`, byte for byte, on the demo folder);
  - `test_progress_lines_keep_the_walk_order`;
  - `test_a_worker_that_crashes_fails_one_file_only`;
  - `test_a_run_killed_with_four_jobs_resumes` (the existing interrupted-run tests, with `jobs=4`).
- **Done when:** the state folder is the same with `--jobs 4` as with `--jobs 1` for the demo and names tuning folders, apart from the clock readings the gate names, when neither run reaches a time limit, and the mixed folder of P0.3 indexes at least 2.5 times as fast on 4 CPUs.
- **Upgrade:** none. The docs must say that memory can reach `jobs` times `--page-memory-mb`.
- **Size:** L. Needs decision 2 and its own spec: the order in which `entry.json`, the file's folder and the manifest are written must survive a kill at any point.

### S4 Try again when OCR could not read a page

- **Problem:** when OCR times out, the file is never tried again. On a page with a text layer, the cross-check's time-out leaves `ocr.reader-failed` on the page, and its lines have no second reading: they are `flagged` with `crosscheck.not-run`, except that `--trust-native` accepts the clean ones on a page that is not `native.image-backed` (`src/ragnaroq/policy.py:75-77`). On a scanned page, the first engine's time-out fails the whole page as `page.failed`, "TimeoutExpired while reading." (`src/ragnaroq/pipeline.py:254-255`). In other kinds of file, an image whose OCR failed gets `ocr.reader-failed` on its figure (`src/ragnaroq/figures.py:288-295` and `:399-400`).
- **Evidence (Ran):** on a loaded machine, 4 of 9 pages got `ocr.reader-failed`. The next `ragnaroq index` finished in 0.6 s and changed nothing.
- **Change:**
  - `FileEntry.retry: str = ""` (`src/ragnaroq/folder.py:112`), set to `"ocr"` when a page or a figure carries `ocr.reader-failed`, or a page carries `ocr.timeout` (below), and to `"page"` when a page failed for a time or memory limit (`budget.page-time`, `budget.open-time`, `budget.page-memory`). `"page"` wins when a file has both.
  - At `src/ragnaroq/pipeline.py:254-255`, a time-out of the first engine on a scanned page gets its own blocking rule, `ocr.timeout`, instead of `page.failed`, so it can be told apart from other errors.
  - `_carry` (`src/ragnaroq/folder.py:809`) returns `None` while `old.retry` is set and `old.attempts < TIMEOUT_TRIES`. After the last try the entry is kept. `attempts` counts these tries too: today only `file.timeout` sets it (`src/ragnaroq/folder.py:1507-1510`).
  - `retry` joins `names` and `labels` in `_leave_out_empty_keys` (`src/ragnaroq/folder.py:134`), so an entry with nothing to try again is written as before.
  - An entry from 0.6.1 gets one more try when its `document.json` holds a failed page flagged `page.failed`, `budget.page-time`, `budget.open-time` or `budget.page-memory`, or a page or figure flagged `ocr.reader-failed`. So S5 reaches the pages that failed before, and the audit's case is read again. The flags are read, not `counts["pages_failed"]` (`src/ragnaroq/policy.py:260`): that count also takes pages that will fail again (beyond `max_pages`, `budget.page-glyphs`, `page.crashed`), and it misses `ocr.reader-failed`, which leaves the page's kind as it was.
  - The run's notes and stderr name the file and the pages, and say what to try for each kind: for an OCR time-out, a longer `--ocr-timeout` or fewer `--jobs`; for `budget.page-time` or `budget.open-time`, a longer `--page-timeout` or fewer `--jobs`; for `budget.page-memory`, a larger `--page-memory-mb`. `--page-timeout` limits only the page worker (`src/ragnaroq/isolation.py:387-395`). Tesseract runs after it, in the main process, under its own limit (`src/ragnaroq/ocr/tesseract.py:75`).
  - The OCR time limit becomes `Config.ocr_timeout_seconds` (default 120, as `TesseractCli` has today, `src/ragnaroq/ocr/tesseract.py:44`), set by a new `--ocr-timeout` on `convert` and `index`. It is a time limit (see [Ground rules](#ground-rules)): it joins the ignore list of `Config._reading`. When a page or an image reached it, the entry records the limit in a new field, `FileEntry.ocr_limit: float = 0`. Not in `limit`: that holds the limit of a failed file (`src/ragnaroq/folder.py:129`), and this file is `ok` or `review`. `ocr_limit` joins `_leave_out_empty_keys` too. That method drops only `""` today (`src/ragnaroq/folder.py:137-139`), so it must also drop 0.
  - `_carry` gets a new check: it reads the file again when the run's `ocr_timeout_seconds` is longer than `old.ocr_limit`, whatever the status and after the last try. The check at `src/ragnaroq/folder.py:832-833` covers only failed files. An entry with no `ocr_limit` is never read again for it. A longer limit starts `attempts` again, as for `file.timeout` (`src/ragnaroq/folder.py:1507-1510`).
- **Tests:**
  - `test_a_page_whose_ocr_timed_out_is_read_again_on_the_next_run`;
  - `test_it_is_left_alone_after_two_tries`;
  - `test_a_scanned_page_whose_first_engine_timed_out_is_read_again`;
  - `test_a_longer_ocr_timeout_reads_a_review_file_again`;
  - `test_a_0_6_1_entry_with_ocr_reader_failed_gets_one_more_try`;
  - `test_the_report_names_the_file_and_its_pages`.
- **Done when:** the audit's case (4 of 9 pages timed out) heals itself on the next run of an idle machine.
- **Upgrade:** the 0.6.1 files named above, with failed pages or with pages or images whose OCR failed, are read once more.
- **Size:** M.

### S5 Large pages: lower the resolution, do not fail

- **Problem:** a page that would render to more than 16 million pixels fails whole, even when its text layer is perfect. The message is "ValueError while reading".
- **Evidence (Ran):** an A0 page (2,384 by 3,370 points) with a clean text layer gave 0 lines and `page.failed`. With `--ocr none` the same page gave 9 lines (Saved). An A3 scan at 100 dpi and a tabloid scan at 120 dpi failed too (Saved), because low-resolution scans are rendered at a higher resolution (`src/ragnaroq/isolation.py:104-105`).
- **Change:**
  - `render()` (`src/ragnaroq/native.py:11`) uses the largest resolution that fits `max_render_pixels`, and the page gets the informational flag `render.reduced` with the resolution used.
  - Below `Config.min_render_dpi` (new, 100):
    - a page with a text layer keeps its lines. They are not cross-checked, so they are decided as a line with no second reading is today (`src/ragnaroq/policy.py:75-77`): `flagged` with `crosscheck.not-run`, except that `--trust-native` accepts the clean ones on a page that is not `native.image-backed`. The page gets `render.too-large`;
    - a scanned page gets `render.too-large` as a blocking flag, with the page size and the limit in its message.
  - `min_render_dpi` decides what a page reads as: a page whose largest fitting resolution lies between two floors is read by OCR under one and gets `render.too-large` under the other. So it is a reading setting of PDFs, like `drop_furniture` (L2): it joins the ignore list of `Config._reading` and goes into the PDF part of the key, beside `pages` in `_settings` (`src/ragnaroq/folder.py:645-648`; see [Ground rules](#ground-rules)). Nothing is recorded for it. A change of the floor, either way, reads every PDF again and no other file. `evaluate` keys its reading cache by `reading_sha256()` (`src/ragnaroq/evaluate.py:397`), so it adds the floor to that key.
  - A failed page says why. Today the worker sends only the error's type name (`src/ragnaroq/isolation.py:171` and `:187`); send its message as well.
- **Tests:** `a0_page` (every line is read and the page does not fail); `a3_scan(100)` (read at the reduced resolution); a page too large even for 100 dpi (its text-layer lines are kept, and flagged without `--trust-native`); `test_the_floor_changes_only_the_pdf_key`; `test_a_failed_page_says_why`.
- **Done when:** no P0.4 case ends in `page.failed`.
- **Upgrade:** only files with failed pages change (through S4).
- **Size:** M. Later: read a too-large scan in overlapping tiles.

### S6 A cheaper image for Tesseract

- **Problem:** each page is encoded as an RGB PNG for Tesseract. The encoding alone takes 104 to 154 ms a page (Saved).
- **Evidence (Ran):** one page, one thread: 1.87 to 1.95 s as 8-bit grey PGM against 2.02 to 2.34 s as RGB PNG, with the same 746 words.
- **Change:** send grey PGM on stdin. Do it only if the TSV output, text and boxes, is identical on every reference scan. If it is not, it changes the OCR lines of PDFs and of the images in Word, Excel, PowerPoint, HTML and Markdown files (`figures.describe`, `src/ragnaroq/folder.py:727`), and no key sees it: the engine's identity is its name and `--version` (`src/ragnaroq/folder.py:622-626`, `src/ragnaroq/ocr/tesseract.py:47-53`). It then ships in 0.7.0 with A2, which reads all of those files again, and not in the second part of Phase 2, which reads the other formats again only if A1 or I1 changes a rule for lines read from images.
- **Done when:** the comparison is recorded in `references/results/`, and the change is made or dropped on that evidence.
- **Size:** S.

### S7 A keyword index on disk

- **Problem:** every `ragnaroq search` reads all of `chunks.jsonl` and builds the keyword index in memory. The server does the same at start and after each re-index.
- **Evidence (Ran):** one cold keyword search.

  | Chunks | Wall | Peak memory |
  | --- | --- | --- |
  | 911 | 0.45 s | 55 MiB |
  | 5,000 | 1.0 to 1.1 s | 131 MiB |
  | 50,000 | 10.5 to 11 s | about 970 MiB |

  A prototype that kept the same numbers in SQLite answered at 50,000 chunks in 0.3 to 0.45 s with 40 to 66 MiB, and its top 10 ids and scores matched the shipped BM25 bit for bit on 6 of 6 queries. Its file was 32 MB.
- **Change:**
  - `ragnaroq index` writes `.ragnaroq/index/keyword.sqlite` after `chunks.jsonl`: the postings of each term, the document lengths, each chunk's byte offset in `chunks.jsonl`, and the filter keys of each chunk.
  - It records the SHA-256 of `chunks.jsonl`, its own format version, a version of the tokenizer and `unicodedata.unidata_version`. A search uses it only when the SHA matches `chunks.jsonl` and the other three match the running build, and otherwise builds the index in memory as today. The format version is needed because a new filter can read a key that every chunk already has (`periods`, M3): `chunks.jsonl` does not change, so its SHA alone would let an old file be used. The other two are needed because the query is split into words at search time (`src/ragnaroq/serve/search.py:251`, `src/ragnaroq/chunkeval/bm25.py:58`) by `tokens`, whose `\w` and `lower()` follow the running Python's Unicode tables (`src/ragnaroq/chunkeval/bm25.py:10-11`). Python 3.12 and 3.13 already split some words differently (Ran, when this plan was checked). The tokenizer's version is a constant beside `tokens`, raised whenever it changes.
  - It is written like the vector index: a temporary file, fsync, rename.
  - `search` reads only the chunks it returns, by offset. Filters run as SQL on the filter keys.
  - The scores must be those of `ragnaroq.chunkeval.bm25`, which stays the one implementation of the formula.
- **Tests:**
  - `test_the_stored_index_gives_the_scores_of_bm25` (top 50 ids and scores for every tuning question, exact);
  - `test_a_stale_index_is_not_used` (a changed `chunks.jsonl`, another format version, another tokenizer version, another Unicode version);
  - `test_a_killed_write_leaves_the_last_index`;
  - `test_filters_give_the_same_hits_as_in_memory`.
- **Done when:** a cold search at 50,000 chunks takes under 1 s and under 150 MiB, with identical results.
- **Upgrade:** the first `ragnaroq index` builds the file. Nothing else changes.
- **Size:** L. Needs its own spec.

### S8 Tell the user what happened

- **Problem:** a run prints one line a file and a small JSON. Skipped files, pages that were not cross-checked and the time taken are easy to miss. There is no way to ask what a run would do.
- **Evidence (Ran):** the option list of `ragnaroq index` has no quiet, verbose or dry-run option, and there is no `status` command.
- **Change:**
  - An end-of-run summary on stderr: files read, reused, skipped by reason, failed; pages not cross-checked; seconds.
  - `--quiet` and `--verbose` (seconds per file).
  - `ragnaroq index --dry-run`: which files would be read again and which only cut again, and why: new, changed bytes, a failure tried again, a lost output, or a changed reading or chunking key. The manifest keeps only hashes of the settings (`src/ragnaroq/folder.py:119-120`, `:143-146`), so naming the setting waits for D3, which records the settings of each run.
  - `ragnaroq status FOLDER`: counts by status and by skip reason, the files that need review and why, the age of the index, whether the keyword and vector indexes are there and cover every chunk, and, once D3 records them, the settings of the last run.
- **Tests:** one per output, against the demo folder.
- **Size:** M.

### D4 A reading key for each format

This package belongs to Phase 3's theme and ships in 0.6.2: Phase 2 depends on it.

- **Problem:** each format has its own key, but almost all the settings in it are the same for every format. A setting that only PDFs use marks Word and Markdown files as changed too, and so does any new field of `Config` or `Policy`.
- **Evidence:**
  - (Ran) As in D3: `--trust-native` re-listed a Word file and a Markdown file.
  - (Ran, when this plan was checked) A field added to `Config` with a default, or to `Policy`, changed the reading key of Word, Excel, HTML and Markdown files. See [Reproducing the evidence](#reproducing-the-evidence).
- **Cause:**
  - `_settings` (`src/ragnaroq/folder.py:629`) puts the whole policy, the limits, the OCR engines and the third reader into every key.
  - `Config._reading` (`src/ragnaroq/config.py:157`) hashes every field that is not on its ignore list, and `_settings` puts that one hash into every key (`"reading"`, `src/ragnaroq/folder.py:642`). So a field that only PDFs read, such as `dpi`, changes the key of every format.
  - `_digest` already leaves out the describer and the page limits where a format does not use them (`src/ragnaroq/folder.py:658-664`).
- **Change:**
  - `_digest` keeps only what the format's reading uses. `_settings` hands it the fields of `Config._reading` in parts, not as one hash:
    - the fields only PDFs read (`dpi`, `max_pages`, `min_native_chars`, `blank_dark_fraction`, `native_crosscheck_engines`, `low_res_source_dpi`, `low_res_render_dpi`, `max_page_chars`): PDFs only, beside `pages`;
    - `languages` and `max_render_pixels`: PDFs and the formats whose images are read by OCR, which are Word, Excel, PowerPoint, HTML and Markdown (`src/ragnaroq/pipeline.py:85`, `src/ragnaroq/figures.py:144`);
    - every other field `_reading` hashes (today `max_bytes` and `exclude_scripts`): every format. A new field that is not placed lands here, so it still changes every key.
  - `Config._reading` still hashes the fields it hashes today. The evaluation cache (`src/ragnaroq/evaluate.py:397`), the names key of a single file (`src/ragnaroq/pipeline.py:391`) and the old keys below are made from it.
  - The policy is split by what each part decides, and each part goes only into the key of the formats that use it. A field that no part names goes into every key.
    - text layers, PDFs only: `accept_native_without_crosscheck` (`src/ragnaroq/policy.py:75-77`);
    - lines read from images, PDFs and the formats whose images are read by OCR, with the OCR engines (`"ocr"`, `src/ragnaroq/folder.py:649`): `accept_single_ocr_reading` (`src/ragnaroq/policy.py:78`), and `min_similarity` and `same_letters`, which decide whether any two readings agree, a text layer's included (`src/ragnaroq/policy.py:58-61`);
    - the third reader, PDFs only, as it reads only lines of scanned PDF pages (`src/ragnaroq/third.py:32`, `src/ragnaroq/pipeline.py:287-288`): its rules (`third_reader_letter_ratio`, `third_reader_neighbour_words`) and its identity (`"third"`, `src/ragnaroq/folder.py:650`);
    - text read straight from a file, the formats in `EXACT_SOURCES` (`src/ragnaroq/policy.py:31`): no field today, only its version.
  - So only PDF keys hold the third reader, and the keys of CSV, JSON and XML files, which hold no images (`NO_FIGURES`, `src/ragnaroq/folder.py:655`), lose the OCR engines too. Today every key holds both. A2 relies on this.
  - `Policy.version` is split the same way, so a new rule about text layers re-reads only PDFs. A check in `validators.DEFAULT` runs on every line (`src/ragnaroq/validators/__init__.py:13`, `:21`), so changing it raises every part. A check in `validators.READING` runs only on text read from an image, so it belongs to the image part.
  - Each `document.json` still records `Policy.version` (`engine.policy_version`, `src/ragnaroq/pipeline.py:271`, `src/ragnaroq/readers/_build.py:51`). It is raised with any part and goes into no reading key. So 0.6.2 still records "0.6", and the schema does not change.
  - The new keys alone read no file, list no file and ask the names model nothing. For each file the run also makes the key 0.6.1 would have stored for the same settings, and treats it as the new key in four places:
    - `_carry` accepts it, as it accepts 0.3's (`legacy`, `src/ragnaroq/folder.py:1555-1561`). The new key is then written into the file's `entry.json` before the manifest, as `_stamp` writes `names` (`src/ragnaroq/folder.py:1192-1197`). Otherwise `entry.json` and the manifest disagree (`src/ragnaroq/folder.py:850-862`), and the next run reads the file again unless it still accepts the old key.
    - The count of a file's time-outs treats it as equal to the new key (`attempts`, `src/ragnaroq/folder.py:1507-1510`). Otherwise a file that timed out once under 0.6.1, and times out again at the upgrade, keeps a count of 1, not 2. The run after the upgrade then reads it again, where 0.6.1 would have left it (`TIMEOUT_TRIES`, `src/ragnaroq/folder.py:92`, `:828`).
    - `compare` treats it as equal to the new key; the rest of the entry is still compared. Today a new key alone puts a file in `changed` and its chunks in `chunks_changed` (`src/ragnaroq/folder.py:1012-1036`), whether the file was carried or read again, as a file that failed with a rule in `TRANSIENT` is read again on every run (`src/ragnaroq/folder.py:827-830`).
    - The names stage accepts a `names.json` whose key was made from it. The names key holds the reading key (`src/ragnaroq/folder.py:1241`, `:1402`; `src/ragnaroq/semantic/stage.py:150`), and a cached answer counts only under the same key (`src/ragnaroq/semantic/stage.py:298`). Without this, every named file goes to the model again. It is done in `folder.py`, as only M5, G1 to G3 and H3 edit `stage.py` (see [Ground rules](#ground-rules)).
- **Tests:**
  - `test_trust_native_lists_only_pdfs`;
  - `test_each_part_enters_only_the_keys_that_use_it`: a changed field of each part, a fake OCR engine and a fake third reader change only the keys of the formats named above;
  - `test_an_upgrade_lists_no_file_as_changed`: over a folder 0.6.1 indexed, with a file that failed with a `TRANSIENT` rule and with a namer, the first run reads only what 0.6.1 would read again, `changes.json` lists nothing, and the names model is not called;
  - `test_the_run_after_an_upgrade_reads_nothing`;
  - `test_the_default_keys_are_pinned`: for each format, the body `_digest` hashes (a helper returns it), written out as literal values, not the digest. It is built from `Config()` with no OCR engine, third reader or describer, and with the reader's name fixed: the real key also holds the installed library versions and, for JSON and CSV, the Python version (`src/ragnaroq/folder.py:616-620`, `src/ragnaroq/readers/__init__.py:53-66`). A new field that reaches a format's key fails it (see [Ground rules](#ground-rules)). A field kept out of every key, as `jobs` is, needs its own test, as in S2.
- **Upgrade:** none: the new keys read no file, list no file in `changes.json` and ask the names model nothing. Each carried entry takes the new key in its `entry.json` and in the manifest.
- **Size:** M.

---

## Phase 2 (0.7.0): PDF text in the right order

Everything here changes what a PDF reads as. Start from `docs/porting-from-the-lab.md` (items 3 to 9) and `docs/superpowers/specs/2026-12-03-pdf-tables-design.md`: port what the lab already has before writing anything new.

The phase ships in two parts, so that users read their PDFs again twice and not a dozen times:

- **0.7.0:** L1 to L7, T1, T2, F1, A2, S6 if its output differs, and the PDF part of M2. They change how ordinary PDFs read. The release raises:
  - `READING_VERSIONS["pdf"]` to `"3"`, so every PDF is read again once;
  - `CHUNKING_VERSION` to `"4"`, for L3 and for the joins over a page break of L2 and T2 (paragraphs and units are built one page at a time today), so every file is cut again;
  - the text-layer part of `Policy.version`, for the new flags and F1's rule for form values, which after D4 re-reads only PDFs;
  - the part for lines read from images, for L5's rule that superscript digits are not part of a critical token: `compare` applies it to every pair of readings, figures included (`src/ragnaroq/policy.py:60`, `:211`);
  - `SCHEMA_VERSION`, for T2 and M2.

  After D4, the part for lines read from images is in the key of every format whose images are read by OCR, and so is the identity of each OCR engine a run uses (`"ocr"` in `_settings`, `src/ragnaroq/folder.py:649`). L5 raises that part, so Word, Excel, PowerPoint, HTML and Markdown files are read again too, with no OCR except for their images. A2 changes only Tesseract's identity: on its own it would read them again only where a run uses Tesseract.
- **A later release, when its reference sets are ready:** R1, T3, I1, A1 and V1. Each needs a reference set or a port from the lab first. Ship them together, under one more version rise: `READING_VERSIONS["pdf"]` to `"4"`, each part of `Policy.version` whose rules change, and `SCHEMA_VERSION` if T3 adds header paths or merged cells to the output. A1 and I1 may change rules that also decide lines read from images (`_decide_figure`, `src/ragnaroq/policy.py:202`). If they do, Word, Excel, PowerPoint, HTML and Markdown files are read again too.

The gate for 0.7.0: on the layout reference set (E5) the reading order score is at least 0.98, no single-column reference page changes its line order, and the published PDF accuracy numbers do not get worse.

### L1 Reading order: columns and sidebars

- **Problem:** a two-column page is read across both columns, line by line, and the result is `accepted`.
- **Evidence (Ran):** one of 18 lines read "The committee reviewed the annual Separately, the safety office reported that", and all 18 were `accepted`. When the two columns' lines do not align, the lines alternate between the columns; a sidebar is woven into the body the same way (Saved).
- **Cause:** `native.read_page` takes the lines of the whole page from `page.extract_text_lines` (`src/ragnaroq/native.py`). The cross-check then joins every OCR line whose centre lies in the line's box, left to right (`text_inside`, `src/ragnaroq/crosscheck.py:107`), so the merged line agrees with itself. Tesseract does separate the columns into blocks, but `parse_tsv` drops the block number (`src/ragnaroq/ocr/tesseract.py:11`).
- **Change:**
  1. A new `src/ragnaroq/layout.py` with `regions(words, tables, size) -> list[Region]`: split the page's words recursively at blank bands (the XY-cut method).
     - Across: a blank band at least 1.5 times the median line height.
     - Down: a blank band at least 12 points wide that runs beside at least 3 lines.
     - A downward split counts as text columns only if each side has at least 4 lines with a median of at least 4 words. Otherwise the block is a candidate table (T1).
     - Order: top to bottom, then left to right inside a band.
  2. `read_page` extracts lines region by region.
  3. A second opinion, so that a missed column can never be `accepted`: `OcrLine` keeps Tesseract's block number, and a text-layer line whose box holds OCR lines of two or more blocks with a gap of at least twice the line height gets `layout.merged-columns` (review).
- **Tests:**
  - the three `two_columns` cases and `sidebar` give their text in the written order;
  - `two_columns_with_table`: the table is one table, and both columns read in order (review focus 1);
  - `borderless_table` is not read column by column;
  - every existing reference PDF keeps its line order.
- **Done when:** the gate above.
- **Size:** L. Needs its own spec and the layout set (E5).

### L2 Running headers, footers and page numbers

- **Problem:** they are read as body text. They break paragraphs that run over a page and become chunks of their own.
- **Evidence (Ran):** all 41 lines of a two-page policy were `accepted`. The header was a chunk by itself, and another chunk ended "Page 2 of 3 Confidential - internal use only". On the tuning sets, 26 of 867 text chunks are fragments of this kind, such as a lone page number.
- **Change:** a new `src/ragnaroq/furniture.py`, run once all pages are read:
  - A line is furniture when it sits in the top or bottom 12% of the page and its text, with digits masked, repeats on at least 3 pages, or on half the pages of a shorter document. A lone number in those bands is a page number.
  - A line at the same height as furniture already found, whose text repeats on at least 2 pages, is furniture too. This covers a header that carries the chapter's title. Height alone is never enough: the titles of a slide deck saved as a PDF stand at one height and are all different.
  - Such a line gets `excluded = "furniture:header"`, `"furniture:footer"` or `"furniture:page-number"`. `Line.excluded` already means "kept as evidence, left out of exports" (`src/ragnaroq/model.py`), so the schema does not change.
  - The document gets one informational flag saying how many lines were left out, as `docx.headers-footers` does for Word.
  - A paragraph whose last line on one page has no closing punctuation, and whose next body line on the following page starts in lower case, is one paragraph. This join is made where paragraphs are built, not in `furniture.py`: units and paragraphs are built one page at a time today (`units`, `src/ragnaroq/export/__init__.py:111`; `Para.page`, `src/ragnaroq/semantic/paragraphs.py:71`). It is made for PDFs only, since a slide and a sheet are pages too, and from what `document.json` already holds, so the schema does not change. It goes under 0.7.0's `CHUNKING_VERSION` rise.
  - `Config.drop_furniture: bool = True`, and `--keep-furniture`. It decides what a PDF's reading holds, so it is a reading setting of PDFs, not a trust rule. It joins the ignore list of `Config._reading` and goes into the PDF part of the key, beside `pages` in `_settings` (see [Ground rules](#ground-rules)). `ragnaroq evaluate` keys its cache of readings by `reading_sha256()` (`src/ragnaroq/evaluate.py:397`), which then leaves the field out, and it scores only lines that are not excluded (`:226`). So the cache adds the field to its key.
- **Tests:**
  - `running_headers("same")`: no chunk holds "Page 2 of 3"; the paragraph over the page break is one paragraph; a title that appears once is not furniture;
  - `running_headers("odd_even")` and `running_headers("chapter_titles")`: both kinds are left out (review focus 2);
  - a slide deck saved as a PDF keeps every slide's title.
- **Size:** M. Needs decision 5.

### L3 Words hyphenated at the end of a line

- **Problem:** "infor-" and "mation" stay two words, so a keyword search for "information" does not find them and the embedding is of broken words.
- **Evidence (Ran):** a chunk read "personal infor- mation", "reconcili- ation", "docu- mentation", "well- known" and "Non- refundable", all `accepted`.
- **Change:** when paragraphs are built (`src/ragnaroq/semantic/paragraphs.py`), a line that ends with a letter and a hyphen (or a soft hyphen), followed by a line that starts in lower case, is joined to it:
  - without the hyphen when the joined word occurs elsewhere in the document;
  - with the hyphen otherwise, so "well-known" keeps it.

  Each line's own `raw` and `text` do not change, so anchors and the cross-check are untouched. The paragraph records each join.
- **Tests:** `hyphenated`: the chunk holds "information", "reconciliation", "well-known" and "Non-refundable", and a keyword search for "information" finds it.
- **Upgrade:** no file is read again for this. 0.7.0 raises `CHUNKING_VERSION` to `"4"` for it, so every file is cut again: its chunks, `metadata.json` and `mentions.json` are made again from the stored `document.json`, with the joined words (`_rechunk`, `src/ragnaroq/folder.py:888`). A re-cut clears a file's names, so the names pass runs again; the model is asked again only where its input changed (`src/ragnaroq/semantic/stage.py:298`). The names scores on the tuning sets are checked before and after.
- **Size:** M.

### L4 A scan with a thin text layer

- **Problem:** a scanned page that carries one line of real text (a download stamp, a Bates number, an e-filing header) is treated as a text page. Only that line is read, as `accepted`, and the scanned body is lost.
- **Evidence (Ran):** such a page gave 1 line, `accepted`, with the page flag `native.image-backed`. Any 20 characters of text layer are enough (`min_native_chars`, `src/ragnaroq/config.py:97`; `src/ragnaroq/native.py:176`).
- **Change:** on a page that an image covers by more than half, after the OCR reading that the cross-check already makes:
  - count the characters of the OCR lines that lie in no text-layer line's box;
  - when that count is at least 200 and at least 3 times the text layer's characters, the page is `scanned`: the OCR lines are its lines, the text-layer lines are kept as one more reading where they overlap, and the page gets `native.partial-text-layer` (review).
- **Tests:** `stamped_scan`: the body lines are there, and the stamp appears once. A born-digital page over a large background image is unchanged.
- **Size:** M.

### L5 Footnote marks stuck to numbers

- **Problem:** "2024" followed by footnote mark 4 is read as "20244".
- **Evidence:** "in 20244", "repaid in 20191", "1,2503". Flagged when OCR runs (Saved). `accepted` with `--trust-native --ocr none` (Ran).
- **Change:** `read_page` already has each character's size and position. A run of digits no larger than 0.75 of the line's median size, and raised above its baseline, is written as superscript digits ("2024⁴"), with the informational flag `text.superscript`. Superscript digits are not part of a critical token. When the OCR token equals the text-layer token with the mark appended, the two agree.
- **Tests:** `superscripts`: the line reads "2024⁴", its critical tokens hold 2024, and it is `accepted` both with OCR and with `--trust-native --ocr none`.
- **Size:** M.

### L6 Which lines are headings

- **Problem:** a bold line becomes a heading whatever it says, and a heading set in capitals at the size of the text is not one. Headings decide the title, the sections and the chunking strategy, so both mistakes travel far.
- **Evidence (Saved):** bold sentences, bold names and a pull quote were read as headings. A heading in capitals at body size stayed body text.
- **Cause:** a line of up to 120 characters is a heading when its font is at least 1.15 times the body size, or it is bold and does not end in `.`, `,`, `;` or `:`, or it starts with CHAPTER, PART, SCHEDULE, ANNEXURE, APPENDIX or SECTION (`src/ragnaroq/structure.py:62-66`).
- **Change:**
  - A bold line is a heading only when it stands alone and has at most 12 words. It stands alone when the lines before and after it are not bold, or a gap separates them from it.
  - A line in capitals of 2 to 12 words that stands alone is a heading.
  - A numbered line that stands alone ("3.2 Scope of work") is a heading, with its level taken from its number.
  - Tune the three on the layout set (E5), whose pages are labelled with their headings.
- **Tests:** the four `headings` cases; no heading is lost on the existing reference PDFs.
- **Done when:** on the held-out half of the layout set, at least 95% of the labelled headings are found, and at most 5% of the lines called headings are not headings.
- **Size:** M.

### L7 A wrong text layer when no OCR runs

- **Problem:** with no OCR reading of a page (`--ocr none`, no OCR engine installed, or an engine that failed on the page, `ocr.reader-failed`), `--trust-native` accepts its clean text-layer lines with no cross-check, unless the page is `native.image-backed` (`src/ragnaroq/policy.py:75-77`). A PDF whose fonts map characters to the wrong letters then gives accepted nonsense, and nothing says so. Where the engine failed, `ocr.reader-failed` is a page flag of severity `review`, which does not send a PDF to review (`src/ragnaroq/policy.py:293`).
- **Evidence:**
  - (Saved) A PDF with a wrong character map was flagged when the cross-check ran, and `accepted` under `--trust-native`.
  - (Code) That needs a run with no OCR reading. `--trust-native` only sets `Policy.accept_native_without_crosscheck` (`src/ragnaroq/cli.py:563-564`). The cross-check runs whenever an engine is installed and `--ocr none` is not given (`src/ragnaroq/cli.py:519`, `:617`, `src/ragnaroq/pipeline.py:209`), and the policy is read only for a line with no other reading (`src/ragnaroq/policy.py:75-77`). A line has none when no engine runs, or on a page where the engine failed (`src/ragnaroq/pipeline.py:106-113`). So the option changes nothing for a line that has an OCR reading. The saved wrong map was flagged as a disagreement. The cross-check flags a line only when the two readings differ in a word holding a digit or in a negation, or their similarity is under `min_similarity` (0.90, `src/ragnaroq/config.py:25`), or, with `--same-letters`, in any letter (`src/ragnaroq/crosscheck.py:57-70`, `:82-87`). So a map that changes a few letters of a long line, and no such word, passes it, with or without `--trust-native`, unless `--same-letters` is given.
  - (Ran) L5's case shows the same: `accepted` with `--trust-native --ocr none`.
- **Change:**
  1. Measure first which cheap signal, needing no OCR, separates `wrong_character_map` from the reference PDFs. `(cid:N)`, replacement (U+FFFD) and private-use characters are not candidates: `encoding.unmapped` already flags them on each text-layer line, `--trust-native` or not (`src/ragnaroq/validators/encoding.py:11-19`, `src/ragnaroq/policy.py:54`). Candidates:
     - fonts with neither a `ToUnicode` map nor a standard encoding. A standard font with `WinAnsiEncoding` and no `ToUnicode` reads correctly, as both fonts of `tests/fixtures/gates/notice.pdf` do. A `ToUnicode` map that is present but wrong passes this check;
     - the share of words in Latin script that hold no vowel.
  2. Run the chosen check on every PDF page whose lines have no second reading. A page that fails it gets `native.text-implausible` on each of those lines, a review flag (see [How to read this plan](#how-to-read-this-plan)). Its message says to index the file with an OCR engine. `decide_line` sets it, with the page's result passed down as `image_backed` is (`src/ragnaroq/policy.py:225`, `:76`): `decide` drops any line flag set before it, unless its rule has a reader prefix (`src/ragnaroq/policy.py:31-33`, `:232`). A signal only the reader can see, such as the fonts, is kept on the page, as `native.image-backed` is (`src/ragnaroq/native.py:178-186`). A page flag alone is not enough: one of severity `review` does not send a PDF to review (`src/ragnaroq/policy.py:293`), and a blocking one leaves the lines and their chunks `accepted` (`src/ragnaroq/export/chunks.py:171`, `:200`).
- **Tests:**
  - `wrong_character_map` with `--trust-native --ocr none` gets the flag;
  - so does `wrong_character_map` with `--trust-native` and an engine that fails on every page;
  - no reference PDF does;
  - `test_trust_native_with_an_engine_still_cross_checks`: with an engine, the wrong map is flagged by the cross-check, as today.
- **Done when:** with `--trust-native` and no OCR reading (no engine, or one that failed on every page), the wrong-map case gets `native.text-implausible`, and no reference PDF does.
- **Size:** M. Needs decision 11.

### T1 Tables without ruled lines

- **Problem:** only ruled tables are found. A table set with space alone becomes running text, and its header row becomes a heading.
- **Evidence (Saved):** a 4-column table gave "North 1,204 1,310 +8.8% South 980 1,015 +3.6% ..." as one `accepted` paragraph.
- **Change:** for each candidate block from L1, run pdfplumber's text strategy on that region. Keep the result as a table only if it has at least 3 rows and 3 columns and at least 60% of its rows have the same number of cells. It gets `table.structure-unverified`, as every PDF table does, and `table.borderless` (review).
- **Tests:** `borderless_table`: one table of 5 rows and 4 columns. The `two_columns` cases: no table.
- **Done when:** no false table on the text pages of the layout set.
- **Size:** L.

### T2 A table that runs over two pages

- **Problem:** each page's part is its own table, and a part with no repeated header takes its first data row as the header.
- **Evidence (Saved):** the summary chunk of page 2 read "columns A-036, Widget type 36, 64.00, 352".
- **Change:** join the last table of one page to the first of the next when they have the same number of columns, their column edges are within 3 points, and nothing but furniture (L2) lies between them. A repeated header row is dropped. Each row keeps its own page in its anchor. `Table` gains an optional `continues` field, so the schema version rises. Units are built one page at a time today, and the chunker finds a table's unit by its page (`src/ragnaroq/export/__init__.py:111`, `src/ragnaroq/chunking/pieces.py:135`), so both follow `continues` too, under 0.7.0's `CHUNKING_VERSION` rise.
- **Tests:** `table_over_two_pages`, with and without a repeated header: one summary chunk, "70 rows; columns Item, Description, Unit price, Stock; pp. 1–2", and the rows of page 2 carry the header's labels.
- **Size:** M.

### T3 Tables that can be accepted, and tables on scans

- **Problem:** every line of a PDF table is `flagged` by rule (`table.member`, `src/ragnaroq/policy.py:57`), and every table carries `table.structure-unverified`. So a PDF with one table always needs review, however clean it is. On a scanned page no table is found at all.
- **Evidence (Saved):** the ruled tables of the test PDFs were found, and every one was `flagged`.
- **Change:** this is item 7 of `docs/porting-from-the-lab.md`, which says that tables stay flagged until its parts exist and are measured: header paths, merged cells, units, footnotes, and tables on scanned pages. Port them. Then decide, on a reference set of tables with known cells, the rule under which a table is accepted. The starting point: every cell's text is confirmed by the second reading, and the grid is confirmed by the ruled lines or by the OCR word boxes.
- **Done when:** on the held-out tables, no accepted table has a cell in the wrong row or column, and the share of tables accepted is published.
- **Size:** L. Its own spec, which extends `docs/superpowers/specs/2026-12-03-pdf-tables-design.md`.

### F1 Values typed into PDF forms

- **Problem:** a filled-in form gives its labels and none of its values.
- **Evidence (Ran):** the lines were "Employee name:", "Employee number:", "Amount claimed (EUR):" and so on, with no value.
- **Change:** read the form fields with pypdf (already a core dependency). Each field with a value becomes a line at the field's rectangle, with `source="pdf-form"`; a checkbox becomes "☑" or "☐". The reading order of L1 then puts it after its label. A form of the XFA kind is not read, and the document gets `form.xfa` (review). Where the values are read, the document flag `pdf.form-fields`, "their values were not read" (`src/ragnaroq/pipeline.py:68-75`), goes. A `pdf-form` line needs its own trust rule: today `decide_line` treats it as OCR text, runs the OCR validators on it (`src/ragnaroq/policy.py:54`) and, with no second reading, flags it `ocr.single-reading` (`:78-79`). The spec settles the rule, and whether the OCR reading of the field's rectangle can confirm the value. The rule belongs to the text-layer part of the policy, which only PDFs use. `pdf-form` does not join `EXACT_SOURCES` (`src/ragnaroq/policy.py:31`): that rule is in the part for text read straight from a file, and raising that part would read every format in it again, CSV, JSON and XML included, which 0.7.0 does not otherwise read again.
- **Tests:** `filled_form`: each value follows its label, and the ticked box is ticked.
- **Size:** M.

### R1 Scans that are sideways, upside down or tilted

- **Problem:** such a page gives nonsense. It is flagged, never accepted, but the page is lost and the nonsense is indexed and served as flagged text.
- **Evidence (Saved):** a sideways scan and an upside-down scan gave lines such as "you Arejo1908 oy} YORI". A tilt of 3 degrees read well; 7 degrees gave 29 fragments for 8 lines.
- **Change:** this is the roadmap's scan recovery (`docs/porting-from-the-lab.md`, item 5); port it.
  - Quarter turns: Tesseract's own orientation detection where its data file is installed; otherwise read a small copy of the page in each of the four turns and keep the one with the highest mean word confidence.
  - Tilt between 0.5 and 15 degrees: straighten before reading.
  - Boxes are mapped back to the page as it is in the file, so anchors still point at the words.
  - The page records what was done (`scan.turned`, informational).
- **Tests:** `sideways_scan`, `upside_down_scan`, `skewed_scan(7)`: at least 95% of the words read, and each box lies on its word.
- **Size:** L.

### I1 Hindi and other scripts in PDFs

- **Problem:** one sample showed Hindi text-layer lines `accepted` with vowel signs before their consonants and letters missing. Hebrew and Arabic lines came out reversed; those were flagged.
- **Evidence (Saved):** one page made by a browser. It is a lead, not a measurement. Hindi also has one OCR reader today: EasyOCR's Hindi model is not wired in (item 3 of `docs/porting-from-the-lab.md`).
- **Change, in this order:**
  1. Build a Devanagari reference set of about 20 pages with known text, made by a word processor, a browser, LaTeX and a scanner.
  2. Measure how often an accepted line is wrong.
  3. Then decide the rule. Candidates: put a vowel sign that stands before its consonant back after it, with a flag; require every letter to match for Devanagari lines, since one dropped sign changes a word; add Hindi negations beside the English ones in `NEGATIONS` (`src/ragnaroq/crosscheck.py:12`).
  4. Right-to-left text: document it as a limit until a user needs it.
- **Size:** L. Measurement first; the rule gets its own spec.

### A1 Fewer wrong lines among the accepted, on scans

- **Problem:** this one is already documented (`docs/measuring.md`). On the held-out scans, 12.5% of accepted lines hold an error without the third reader and 11.3% with it, and 6 lines are wrong on a number, a date or a negation.
- **Change:**
  1. Build the set of real scans (E3). The existing held-out set has been scored and studied.
  2. Sort the wrong accepted lines by kind.
  3. Use the threshold table `ragnaroq evaluate` already prints to choose: a higher `min_similarity` for short lines, the same-letters rule for lines under a set length, or both.
  4. Where the sorted errors point to them, port the lab's validators for split dates and displaced fragments (item 6 of `docs/porting-from-the-lab.md`).
- **Done when:** on the new set, accepted lines with any error fall to 5% or less and none is wrong on a number, date or negation, with at most 10% more lines sent to a person.
- **Size:** L.

### A2 Record which Tesseract data read the page

- **Problem:** the reading key holds Tesseract's version (`src/ragnaroq/ocr/tesseract.py:47`) and not which language data is installed. Two machines with different data files can give different readings under one key (Code).
- **Change:** item 4 of `docs/porting-from-the-lab.md`: record the SHA-256 of each language data file used in `Engine.components` and in the reading key. Then compare `tessdata_fast` with `tessdata_best` on the reference scans, for accuracy and for seconds a page, and publish both.
- **Upgrade:** the identity of each OCR engine a run uses is part of the key of every format whose images are read by OCR (`"ocr"` in `_settings`, `src/ragnaroq/folder.py:649`), and D4 keeps it there. So in 0.7.0:
  - PDFs are read once, with the other PDF changes;
  - where a run uses Tesseract, Word, Excel, PowerPoint, HTML and Markdown files are read again too, with no OCR except for their images. 0.7.0 reads them again elsewhere as well, because L5 raises the part for lines read from images (see the start of Phase 2).
- **Size:** S to record, M with the comparison.

### V1 Very long documents

- **Problem:** a PDF is read all or nothing. A run stopped at page 500 of 600 reads the 500 pages again (Code), and reading stops at `max_pages`, 1,000 (`src/ragnaroq/config.py:95`).
- **Change:** item 8 of `docs/porting-from-the-lab.md`, the roadmap's "very long documents": read pages in groups and keep each group's output, so a stopped run resumes at the group it was in. Do it after S2, which already makes such a file about four times as fast.
- **Size:** L.

---

## Phase 3 (0.7.1): files keep their identity; everyday use

### D1 Reuse a reading by content, not by path

- **Problem:** a file that is renamed or moved is read again from nothing, OCR included, and every one of its chunk ids changes. The roadmap's fourth principle says files are identified by content hash.
- **Evidence (Ran):** renaming one PDF gave `added 1, removed 1, chunks_added 2, chunks_removed 2`.
- **Cause:** `file_id` is made from the path (`src/ragnaroq/folder.py:173`), and `_carry` looks up the last entry by that id alone.
- **Change:**
  - Index the last manifest by content hash and reading key as well as by id.
  - A file with no entry under its path, whose content and reading key match an entry whose path is gone, is a **move**. Its stored folder is moved to the new id and its path fields are rewritten (path, cite, parent cite, ids), as the relabel pass rewrites labels today. The file is not read.
  - `changes.json` gains `moved: [{"from": ..., "to": ..., "chunks": [[old_id, new_id], ...]}]`, so a vector database can keep each vector and change only its id and payload.
  - A file whose content matches a file still present is a **copy**. Its reading is copied, not made again, and its entry records `duplicate_of`.
- **Tests:**
  - `test_a_renamed_file_is_not_read_again` (a fake reader counts its calls);
  - `test_a_move_is_listed_with_its_chunk_id_pairs`;
  - `test_a_copy_is_read_once`;
  - `test_a_file_moved_and_edited_in_one_run_is_read_as_new`;
  - `test_two_copies_where_the_first_is_deleted_keep_one_reading`.
- **Upgrade:** the manifest version rises and is upgraded in place.
- **Size:** L. Needs decision 3.

### D2 Copies of a file in search

- **Problem:** two copies of one file are both indexed, and both come back.
- **Evidence (Ran):** the two copies of a notice were hits 1 and 2, with the same text.
- **Change:** each chunk gains the metadata key `duplicate_of` (the first copy's path, or empty). Search keeps the best-ranked of the hits with the same text and lists the others in `Hit.also_at`. `--all-copies` shows them all.
- **Upgrade:** a new metadata key, so the schema version rises. That alone lists nothing (`compare`, `src/ragnaroq/folder.py:1001`), and nothing is cut again. D2 extends the relabel pass, which today rewrites a chunk only when its `issuer` or `parties` is missing or changed (`src/ragnaroq/folder.py:1312`, `src/ragnaroq/export/chunks.py:313-323`). The extended pass sets `duplicate_of` on every chunk, empty for a first copy, and restamps it; it runs again for a file whose `duplicate_of` changes, as when the first copy is deleted. D1's manifest version rise lists every chunk once in `chunks_changed` (`src/ragnaroq/folder.py:1586-1590`).
- **Size:** M. Needs decision 4.

### D3 Remember how a folder was indexed

- **Problem:** options are not remembered. A run that leaves one out silently does different work.
- **Evidence (Ran):** indexing with `--trust-native` and then without it listed all four files as changed. The README says that a run without `--semantic` takes the names off the chunks. And `[index]` in `ragnaroq.toml` is refused: "unknown table [index]" (Notes).
- **Change:**
  - An `[index]` table in `ragnaroq.toml` (`TABLES`, `src/ragnaroq/semantic/overrides.py:15`). Its keys are the long option names: `lang`, `dpi`, `ocr`, `trust-native`, `semantic`, `embed`, `embed-model`, `chunk-chars`, `jobs`, `exclude`. The command line wins.
  - The manifest records the settings of each run. Only those that change the output are recorded: `jobs` is not, so `--jobs` alone does not change the manifest (S3's `test_four_jobs_write_the_same_state_as_one`).
  - When a run's settings differ from the last, it says so before reading: which setting, and how many files it makes it read again.
  - `index --dry-run` and `status` (S8) then name the changed setting too, and `status` shows the settings of the last run.
  - A pattern in `ragnaroq.toml` that matched no file gets a note. Six of seven such patterns were silent (Notes): a wrong case, a missing file, a pattern shadowed by an earlier one, `**/notes.md` against a file at the root, a name holding `[signed]`, and a name in another Unicode form.
  - File names are compared in one Unicode form (NFC).
- **Tests:** one for each key; `test_a_changed_setting_is_named_before_any_file_is_read`; `test_dry_run_names_the_changed_setting`; `test_status_shows_the_settings_of_the_last_run`; one for each kind of dead pattern.
- **Size:** M.

### D5 Leave files out, and keep the index elsewhere

- **Problem:** only hidden names are skipped, and the index can only live inside the folder, so a read-only folder cannot be indexed.
- **Change:**
  - `--exclude GLOB`, repeatable, and `exclude = [...]` under `[index]`. A file left out is listed as skipped, with the reason `excluded`.
  - `--state-dir DIR` on `index`, `search` and `serve`: the state lives there instead of in `FOLDER/.ragnaroq`.
- **Tests:** `test_an_excluded_file_is_skipped_and_says_why`; `test_a_read_only_folder_is_indexed_into_a_state_dir`.
- **Size:** M.

### D6 Index from Python

- **Problem:** `index()` exists (`src/ragnaroq/folder.py:1092`) but is not exported, so the README tells Python users to start a subprocess. `convert()` reads PDFs only, and the package's docstring still says it turns PDFs into text.
- **Change:** export `index`, `IndexReport` and `FolderError` from `ragnaroq`. Document them in the README, with a snippet that `tests/test_quick_start.py` runs. Make `convert()` read every supported format, or point to `read_bytes`. Fix the docstring. Add a `py.typed` marker.
- **Size:** S.

### D7 Large folders

- **Problem:** `metadata.json` holds every document's metadata in full, and a run holds it all in memory (`_write_folder_files`).
- **Evidence (Notes):** 16.3 MB at 2,040 small files, about 143 MB projected at 16,320. The folder-level step itself scales well: 0.75 s at 2,040 files.
- **Change:** measure first, on a synthetic folder of 20,000 files: run time, peak memory and the size of each state file. Then decide whether `metadata.json` should hold a pointer to each document's own file instead of its content.
- **Done when:** the numbers are in `references/results/`, with a decision.
- **Size:** M.

---

## Phase 4 (0.8.0): chunks and metadata that fit real documents

The gate uses chunking held-out set 2 and names set C (P0.1). The release raises:

- `CHUNKING_VERSION` to `"5"` (0.7.0 raised it to `"4"`);
- the metadata version;
- `SCHEMA_VERSION`, for M3's chunk keys and M6's links (0.7.0 and 0.7.1 raise it too);
- the format version of the keyword index (S7), for M3's `periods` filter;
- `BACKING_VERSION` for M5, and `NAMES_VERSION` if M5 changes what the model reads or answers (`src/ragnaroq/semantic/stage.py:44-45`);
- the reading versions of Word, Excel, PowerPoint, HTML and Markdown. M2 reads their properties; its PDF part ships in 0.7.0, so PDFs are not read a third time. M1's title is made when chunks are cut, so no reading version rises for it.

### C1 Chunks that fit the embedding model

- **Problem:** a chunk is sized in characters, at most 1,200. The default model reads 512 tokens and silently drops the rest (`truncation=True`, `src/ragnaroq/serve/embed.py:454`).
- **Evidence (Ran):** on the tuning sets, with the model's own tokenizer:

  | Chunks | Over 512 tokens |
  | --- | --- |
  | All | 31 of 997 (3.1%) |
  | Table chunks | 20 of 33 (61%) |
  | Table-row chunks | 19 of 23 (83%) |
  | Spreadsheet chunks | 17 of 19 (89%) |

  Of an over-long chunk, a median 27% of the tokens is past the limit. The cause is the text sent to the model, not the text shown: one table chunk of 362 characters had 2,920 characters of `embedding_text`.
- **Change:**
  1. Every chunk's `embedding_text` is at most 1.25 times `chunk_chars`. Today only `text` is bounded. Table and table-row chunks take fewer rows to fit.
  2. `ragnaroq index --embed` counts each text's real tokens, which costs nothing as the tokenizer is loaded, writes the count of over-long texts and their chunk ids to `index.json`, and prints one line when there are any.
- **Tests:** `test_no_embedding_text_is_longer_than_its_limit`; `test_the_index_reports_texts_longer_than_the_model_reads`.
- **Done when:** on the tuning sets at most 0.5% of all chunks and 5% of table-row chunks are over 512 tokens, and the tuning retrieval scores are not lower.
- **Size:** M.

### C2 The rules that choose a strategy

- **Problem:** a small feature can decide the strategy of a whole document.
- **Evidence (Ran, on written test documents):**
  - A 30,000-character sectioned report with one list of three numbered items is cut as numbered paragraphs. None of its 18 chunks starts with its heading; cut as sections, 10 do.
  - The text after such a list is taken as part of item 3: three chunks in a row start "3.".
  - A contract whose 12 clauses use Word's automatic numbering is cut as plain sentences, because the numbers are not in the text.
  - A blog post with three rhetorical questions is cut as an FAQ.
- **Change** (`src/ragnaroq/semantic/rules.py:16-22`):
  - Numbered: the numbered paragraphs must also hold a share of the document's characters. Add `NUMBERED_MIN_SHARE = 0.4`, as `FAQ_MIN_SHARE` does for questions.
  - A numbered item ends at the next heading, or at a paragraph that is not part of the list.
  - Word's automatic numbering: the Word reader reads each paragraph's list number and level and writes the number the reader of the document sees ("1.", "1.1", "(a)"), with the informational flag `docx.auto-number`. The same for ordered lists in Markdown and HTML, which `docs/limits.md` lists as not kept.
  - FAQ: a question counts only when it stands alone as a heading or a line of its own and its answer is at most `chunk_chars` long.
- **Tests:** one written document for each case above, in `tests/test_rules.py`.
- **Done when:** the generated tuning set scores at least as before, and held-out set 2 is scored once.
- **Size:** M.

### C3 Chunks that are not content

- **Problem:** navigation, footers and menus of a web page are read as text. A page of plain text inside a `<pre>` element is one line.
- **Evidence:**
  - The HTML reader drops only `script`, `style`, `template`, `noscript` and `head` (`src/ragnaroq/readers/html_reader.py:19`) (Code).
  - On the held-out public pages the audit saw language-menu entries as chunks of their own, several times a page (see [Held-out data](#held-out-data-the-audit-opened)).
  - Eight Federal Register notices of the tuning set are 1 to 12 lines each, the longest 2,131 to 14,446 characters (Notes).
- **Change:**
  - Read only inside `<main>` or `<article>` when the page has one. Otherwise drop `nav`, `footer`, `aside`, `form` and elements whose role is navigation, banner, contentinfo or search. The document gets an informational flag with the count.
  - Split the text of a `<pre>` element at its line feeds.
  - A chunk with fewer than two words, or of digits and punctuation only, is joined to its neighbour.
- **Tests:** a written page with a menu, a footer and a `<pre>` block; `test_no_chunk_is_a_lone_number`.
- **Size:** M.

### C4 Chunks that end in the middle of a sentence

- **Problem:** some chunks end where a line or a page ends, not where a sentence does.
- **Evidence (Ran, tuning sets):** a boundary was counted when a text chunk ends without closing punctuation and the next chunk of the file starts in lower case. That holds for 52 of 708 boundaries between PDF chunks (7.3%) and 3 of 64 between HTML chunks (4.7%), in 13 of 58 files.
- **Change:** measure again after L1, L2 and L3, which remove the main causes: columns, page breaks and hyphens. For what is left, move the cut to the nearest sentence end inside the chunk's last 200 characters. Where there is none, leave the cut.
- **Done when:** under 2% of the boundaries between PDF chunks on the tuning sets, with the tuning retrieval scores not lower.
- **Size:** S, after Phase 2.

### C5 A citation a person can read, for web pages

- **Problem:** the cite of an HTML chunk is the file and an XPath. It is exact, and on a real page nobody can read it. A Word chunk's cite reads `contract.docx, ¶3–¶9`.
- **Evidence:** on the tuning notices, which are one `<pre>` element each, a cite reads `real/fr-2026-22890.html, /html/body/pre` (Ran). On deeper pages the path grows: a median of 227 characters on a set that included the opened held-out pages (Saved).
- **Change:** keep the XPath in the chunk's anchors. Make the cite read as the Word reader's does: the file and the paragraph numbers, counted over the page's content after C3.
- **Upgrade:** the cite of every HTML chunk changes; the chunk ids do not.
- **Size:** S.

### M1 Titles

- **Problem:** the title is the first heading, whatever it says, and a chunk can carry a different title from its document.
- **Evidence (Ran, names tuning set):**
  - Six IRS PDFs are all titled "SECTION 1. PURPOSE".
  - Contracts are "Exhibit 10.2", "Table of Contents", "SCHEDULE 3".
  - Eight HTML notices have titles of 1,521 to 14,439 characters.
  - 3 or 4 of the 28 real documents have a usable title.
  - The chunk title is empty for 10 of 48 documents whose metadata has one (Notes), because there are two rules: `src/ragnaroq/semantic/describe.py:116` and `src/ragnaroq/structure.py:80`.
- **Change:** one rule, used for both. The candidates, in order:
  1. the title in the file's properties (M2), unless it is a file name or a program's default;
  2. the first heading that is not boilerplate ("Exhibit ...", "Schedule ...", "Annexure ...", "Appendix ...", "Table of Contents", "Section 1 ...", "Part ...", "Page ..."); in a PDF, prefer the largest text on page 1;
  3. the first line.

  A title is at most 200 characters, cut at a word. The metadata records which candidate was used.

  The rule replaces `_title` (`src/ragnaroq/semantic/describe.py:116`) and runs where metadata and chunks are made (`write`, `src/ragnaroq/pipeline.py:304`), from what `document.json` holds. `write` sets `document.title` to that title before it cuts the chunks. So the chunk's `title`, the title in its `embedding_text` and a table's name when nothing nearer names it all take it (`src/ragnaroq/export/chunks.py:209`, `src/ragnaroq/chunking/pieces.py:144` and `:131`), and `document.json` carries it too. `structure.title`, which runs when a file is read, does not change.
- **Tests:** a hand-written table of acceptable titles for the 28 real tuning documents.
- **Done when:** at least 22 of the 28 are acceptable, and every chunk carries its document's title.
- **Upgrade:** metadata and chunks only. 0.8.0 raises `CHUNKING_VERSION`, so a file whose reading is kept has its metadata, chunks and `document.json` written again from its stored `document.json` (`_rechunk`, `src/ragnaroq/folder.py:888`). No reading version rises for M1, and no file is read again for it.
- **Size:** M.

### M2 What the file says about itself

- **Problem:** the title, author, dates and language stored in a file are never read. A Markdown file's front matter is read as body text, so its title becomes "layout: post" (Notes).
- **Evidence (Notes):** 13 of 25 sample PDFs have a title in their properties, among them all 8 IRS PDFs ("Rev. Proc. 2025-9"). The PDF author is "Internal Revenue Service" or "IRS" on 8 of 8.
- **Change:** `Document.source.properties` with `title`, `author`, `subject`, `created`, `modified`, `language` and `producer`, read from:
  - a PDF's information dictionary and XMP;
  - `docProps/core.xml` in Word, Excel and PowerPoint files;
  - `<title>`, the author, date and description `meta` elements, the `og:` and `article:` ones, and `<html lang>`;
  - a Markdown file's YAML front matter, which is then not body text.

  They are candidates, labelled as coming from the file's properties, not facts.

  It ships in two parts. The PDF part ships in 0.7.0, with the other PDF changes, so that PDFs are read once. The other formats ship in 0.8.0.
- **Upgrade:** the schema version rises in 0.7.0, when the PDF part adds `properties`; the 0.8.0 part fills the same field and adds none. What a reader writes changes, so the reading version of each format it covers rises, and those files are read again: PDFs in 0.7.0, the others in 0.8.0.
- **Size:** M.

### M3 Document facts on every chunk

- **Problem:** what is known about a document stops at `metadata.json`. A date filter finds only the chunks that happen to mention a date.
- **Evidence:**
  - 118 of 869 chunks (14%) of the 27 dated tuning documents carry a date (Notes).
  - `--filter periods=2025-Q4` answers "unknown filter key 'periods'", though every chunk has a `periods` key (Ran).
  - `--filter kind=prose` answers "no chunk passes the filters", because `kind` means the chunk's kind (Ran).
  - The amounts found in a document reach no chunk (Notes). Leave them at document level, and say so in `docs/output.md`.
- **Change:**
  - New chunk keys: `doc_kind` and `doc_date` (the main date: the file's own date of publication, else the first dated line of page 1), with `doc_date_day` for ranges.
  - New filters: `doc_kind`, `doc_date_from`, `doc_date_to` and `periods` (`src/ragnaroq/serve/filters.py:17`).
  - A value a key cannot take is an error that names the values it can, and suggests `doc_kind` for a document kind.
- **Upgrade:** new chunk keys, so the schema version rises. They are added when chunks are cut, and 0.8.0 cuts every file again (`_rechunk`, `src/ragnaroq/folder.py:888`). On their own they are a payload-only change in a vector database. The keyword index's format version (S7) rises too, as `periods` is a key every chunk already has.
- **Size:** M.

### M4 The finders

- **Problem:** the rules that find references, periods, amounts and dates were shaped on Indian and UK documents, and give wrong values on others.
- **Evidence (Notes; each item starts by reproducing it as a test):**
  - **References.** On 8 IRS documents, 296 found, against 168 "§ N", 129 "Rev. Proc." or "Notice" numbers and 22 U.S.C. or CFR citations missed. Wrong values: "SEC 10-K" gives "section 10-K" (`find.py:265`); "Rule 19b-4" gives "rule 19b"; "Regulation (EU) 2016/679" gives "regulation (EU)"; "Sections 3 and 4" gives 3 only. "Part C" is read and "Part D" is not.
  - **Periods.** "Rev. Proc. 2023-24", "Docket No. 2025-26" and "© 2025-26" each give a period (`find.py:101`). "FY 2025-26" always means April to March (`find.py:121`).
  - **Amounts.** "$1.2B" gives 1.2; "$3 MM" gives 3; "($1,234)" loses its sign; "RS 232 port" gives 232 rupees. Four currencies are known.
  - **Dates.** 56 of 245 date mentions (23%) on US filings have no value. "December 2026", "2026/12/03" and "03-MAR-2014" are not read. "1.1.2000" inside a version number is a date.
- **Change:** a rule for each, in `src/ragnaroq/semantic/find.py`:
  - add "§", U.S.C. and CFR, numbered series and lettered exhibits;
  - make "Sec" case-sensitive, and keep hyphenated suffixes;
  - no period from "YYYY-NN" after a series word;
  - the start of the fiscal year as a setting (decision 6);
  - scales, signs and ISO currency codes for amounts;
  - a day-and-month order setting for dates.

  Both settings change only the periods and dates found when metadata and chunks are made (`src/ragnaroq/semantic/find.py:81-91` and `:121`), not what is read. They join the ignore list of `Config._reading` (`src/ragnaroq/config.py:157`) and go into the chunking key beside `chunk_chars` (`_chunking_key`, `src/ragnaroq/folder.py:681`). A test checks that a changed fiscal-year start cuts every file again and reads none.
- **Upgrade:** every file is cut again, as 0.8.0 does anyway.
- **Size:** M. Many small rules; the tuning set first.

### M5 Issuer and parties

- **Problem:** the names model costs 4.1 GB and seconds a document, and for issuers it cannot help.
- **Evidence (Notes, with the labels of the held-out sets; see [Held-out data](#held-out-data-the-audit-opened)):** a perfect model would score what the shipped one scores, 0 of 26 and 0 of 27, because the passage that names the issuer is not shown to it, or no rule backs it. The roadmap already says where issuers sit: the `AGENCY:` field, and sentences such as "the IRS published".
- **Change:**
  1. Rules first: labelled fields (`AGENCY:`, "Issued by", "From:"), the author in the file's properties (M2), and the letterhead. Each value is grounded in its line or labelled as a property.
  2. Then measure, on the tuning set, whether the model still adds anything for issuers, and keep it or retire it for that key.
  3. Parties stay with the model.
- **Done when:** names set C is scored once, with no wrong value.
- **Upgrade:** an edit of `places.py`, `names.py`, `namer.py` or `stage.py` fails `test_the_names_version_pins_the_rule_code` (`tests/test_names_stage.py:490`), and whoever updates its digest decides the two stamps (`src/ragnaroq/semantic/stage.py:44-45`). The rules-first issuers change how a name is backed, so `BACKING_VERSION` rises. If M5 changes what the model reads or answers (the places it is shown, or an issuer key taken out of the prompt in step 2), `NAMES_VERSION` rises too. With `--semantic`, every file is named again; 0.8.0 does that anyway, as it cuts every file again. The model is asked again for the files 0.8.0 reads again, since a file's names key holds its reading key (`src/ragnaroq/semantic/stage.py:147-150`), for a file whose model input changed, and for every file if `NAMES_VERSION` rises. M5 itself reads no file again.
- **Size:** L. Its spec extends `docs/superpowers/specs/2026-11-29-issuer-and-parties-design.md`. This is the only package whose edits of this code may change the names a run on a CPU gives under the same names key (see [Ground rules](#ground-rules)).

### M6 Links between documents

- **Problem:** hyperlinks are dropped, so the links between the files of a folder are empty.
- **Evidence (Notes):** `[Leave Policy](leave-policy.md)` and `<a href="../policies/travel-policy.md">` gave no link. The names tuning folder and the demo folder have no link at all. A file name with spaces is cut ("Annual Report 2025.pdf" gives "2025.pdf").
- **Change:** the Markdown and HTML readers keep each link's target with its line. A relative target that resolves to a file of the folder is a link to that document; any other is a reference. File names with spaces are read whole when they are quoted or are a link's text.
- **Upgrade:** the schema version rises; Markdown and HTML files are read again.
- **Size:** M.

---

## Phase 5 (0.8.1): better first results

The gate uses retrieval held-out set 2 (P0.1).

### Q1 No near-copies among the first results

- **Problem:** the first five hits often hold the same text more than once.
- **Evidence (Ran, tuning sets):**
  - Generated set: 14 of 61 questions (23%) have a hit in the first five whose whole text is inside another hit.
  - "What does X mean?" for the 74 defined terms: 69 of 74 (93%), because the definition chunk and the paragraph it came from both rank.
  - The first five hits came from 3 to 4 different sections on average. That range covers every set the audit ran, the opened held-out ones included.
- **Change:** in `src/ragnaroq/serve/search.py`, rank four times `k` candidates, then walk down the list and drop a hit when:
  - its text is contained in a higher hit's, or
  - it shares at least 80% of its sentences with a higher hit, or
  - two hits with its `parent_id` are already kept (a setting).

  A dropped hit's cite goes to the kept hit's `also_at` (D2).
- **Tests:** `test_a_definition_and_its_paragraph_give_one_hit`; `test_at_most_two_hits_come_from_one_section`.
- **Done when:** on the tuning sets no first-five hit is contained in another, and MRR and the top 3 count are not lower.
- **Size:** M.

### Q2 Which retriever is the default

- **Problem:** hybrid is the default, though on the held-out paraphrase questions vector search alone scored higher: 0.574 against 0.513 (`docs/measuring.md`).
- **Change:** on the tuning questions only, compare: hybrid as now; hybrid with a heavier weight on the vector ranking; vector alone, with keyword search only for a query that holds a number, a code or a quoted phrase. Choose, freeze, then score held-out set 2 once.
- **Not worth doing:** stemming and stop words. Tried on the tuning sets (Saved): MRR 0.830 to 0.890 on the 61 generated questions, and 0.442 to 0.427 on the 77 paraphrase questions. The result is mixed: a gain where questions share their answers' words, and a loss on paraphrases, which are what the gate scores.
- **Size:** M. Measurement, then a small change.

### Q3 A reranker, as an optional extra

- **Problem:** the first hit is right for 29 of 77 tuning paraphrase questions by keyword search. A model that reads the question and a chunk together usually does much better than either ranking.
- **Change:** `ragnaroq[rerank]`: a small local cross-encoder, pinned and checked like the embedding model, that orders the first 30 hits again. Choose among two or three candidates on the tuning questions, by first-hit rate and by milliseconds on 4 CPUs.
- **Done when:** it ships only if the first-hit rate rises by at least 5 points on tuning and held-out set 2 confirms it.
- **Size:** L. The 0.6.0 spec parked rerankers; this reopens it. Needs decision 7.

### Q4 The remote half

The roadmap's 0.6.x: an HTTP transport, logins, several folders behind one server, a container recipe. Unchanged by this plan, except that S7 comes first. It ships in a release of its own, not in 0.8.1 (see [Order of work](#order-of-work)).

### Q5 Tests for the server

- **Problem:** the MCP server and the embedder are the least covered modules: `serve/mcp.py` 70%, `serve/embed.py` 75% (Ran).
- **Change:** tests for a re-index while the server runs, a model that is missing, a cancelled call, a very large `get_document` page; and one test that drives the server with a real MCP client over stdio.
- **Done when:** both modules are at 90% or more.
- **Size:** M.

---

## Phase 6 (0.9.0): more kinds of file

**Evidence (Ran):** of 50 common file types in one folder, 3 were indexed and 47 skipped. Each new format follows `docs/development.md`: one module in `readers/` with `read(data, name, config)`, its name in `FORMATS` and `detect`, a generated test file, and expected answers as the demo folder has.

| Id | Files | How | Size |
| --- | --- | --- | --- |
| X1 | `.txt`, `.text`, `.log`, text files with no extension; `.rst`, `.adoc`, `.org`, `.tex` | A text reader: paragraphs at blank lines, anchors by line as in Markdown, the encoding found as the CSV reader finds it | M |
| X2 | `.png`, `.jpg`, `.tif`, `.bmp`, `.webp` | A one-page scanned document through the existing OCR and trust path; a multi-page TIFF gives pages | M |
| X3 | `.docm`, `.dotx`, `.xlsm`, `.xltx`, `.pptm`, `.ppsx`, `.potx`; later `.odt`, `.ods`, `.odp` | The same containers as the Office formats already read; macros are ignored, with a flag; the later `.odt`, `.ods`, `.odp` need `odfpy` (decision 7) | S, then M |
| X4 | `.jsonl`, `.ndjson`; `.yaml`, `.toml`, `.ini`; XML that declares a DTD | One record a line with the records strategy; the others as structured data, `.yaml` through `PyYAML` (decision 7). An XML file with a DTD or entities is refused today (Saved): decide whether one with a DTD and no entity can be read safely | M |
| X5 | `.eml`, `.mbox`; later `.msg` | The standard library's `email`: the headers give the title, date, issuer and parties; the body goes through the text or HTML reader; attachments are documents of their own; the later `.msg` needs `extract-msg` (decision 7) | L |
| X6 | `.epub`, `.ipynb` | The HTML reader for each part of the book; a notebook's Markdown, code and text outputs | M |
| X7 | Source code | As plain text, cut at top-level definitions (decision 8) | M |
| X8 | PDF images and charts; `.doc`, `.xls`, `.ppt`; archives | PDF images, charts and the old formats are the roadmap's open items (`docs/roadmap.md:117`); archives are not on the roadmap, and decision 8 leaves them for later. Each has its own spec. Today a picture of a chart inside a PDF is not read at all, and the axis labels of a drawn chart are read as body lines (Saved) | L |
| X9 | Windows | The roadmap's open item: `folder.supported()` and the descriptor-based file handling | L |

Start with X1, X2 and X3: they are the cheapest and cover the files most folders hold.

---

## Phase 7: GPU

Tesseract runs on the CPU, and it is about 93% of the time a text-layer PDF takes. So Phase 1 is the speed-up for most folders, with or without a GPU.

A GPU helps the model stages: embeddings, EasyOCR, the names model, the image describer and the third reader. Only the third reader uses one today; the others load their model on the CPU and never move it.

The 0.6.0 design records GPU use as parked by the owner (`docs/superpowers/specs/2026-12-08-serve-local-design.md`). This phase reopens it, after the more pressing work.

### G1 One device option

- **Change:** `Config.device: str = "auto"` and `--device auto|cpu|cuda|cuda:N|mps`, resolved once, and used by:
  - the embedder (`src/ragnaroq/serve/embed.py`, which sets 4 CPU threads and never moves the model);
  - EasyOCR (`gpu=False` is fixed at `src/ragnaroq/ocr/easyocr.py:53`);
  - the names model (`src/ragnaroq/semantic/namer.py`);
  - the image describer (`src/ragnaroq/ocr/describe.py`);
  - the third reader, which already picks CUDA when it is there (`src/ragnaroq/ocr/paddle_vl.py:130`).

  `device` joins the ignore list of `Config._reading` and is left out of `Config.sha256()` (see [Ground rules](#ground-rules)). It can still change what a model reads. So each engine that reads names its device in its identity, which is part of the reading key (`src/ragnaroq/folder.py:649-651`), as the third reader already does (`src/ragnaroq/ocr/paddle_vl.py:148`); the third reader takes the resolved device instead of picking CUDA itself. EasyOCR's identity is only its version (`src/ragnaroq/ocr/easyocr.py:44-45`), and the describer's names no device (`src/ragnaroq/ocr/describe.py:238`). They add the device only when it is not the CPU, so a run on the CPU keeps today's keys. A file read on another device than today's is read again, once. G2 decides whether the device class enters the index key and the names key.
- **Tests:** with fakes, as CI has no GPU: `test_device_changes_neither_hash` (`folder_reading_sha256()` and `sha256()` are the same for `cpu` and `cuda`), and `test_a_reading_on_another_device_is_keyed_apart` (the identities of EasyOCR and the describer are today's on `cpu` and differ on `cuda`). A written checklist for a machine that has one.
- **Size:** M.

### G2 Keys and repeatability

- **Problem:** `docs/serving.md` promises the same vectors, to the bit, only on the same kind of CPU. A GPU gives slightly different numbers.
- **Change:** measure first: embed the tuning chunks on a CPU and on a GPU, and compare the first ten hits of every tuning question. If they are the same for at least 99%, keep one index and record the device in `index.json`. If not, the device class becomes part of the index key and of the names key.
- **Tests:** `test_an_index_made_on_another_device_is_named` (review focus 5): a search on a device class other than the one in `index.json` either gives the same hits or says which index to rebuild.
- **Size:** S to measure, M if the key changes.

### G3 Batches that suit a GPU

- **Change:** sort texts by length and embed in batches of 128 to 256 on a GPU (32 today). Name several documents in one call. Read several pages in one EasyOCR call.
- **Size:** M.

### G4 Measure it

- **Change:** run P0.3 and P0.5 on a GPU machine and publish chunks embedded a second, scanned pages a second with EasyOCR, and documents named a second, beside the CPU numbers. No speed-up is promised before this.
- **Size:** S.

### G5 Whole pages by a model, later

The roadmap rules out a model reading whole pages because it takes minutes a page on a CPU. On a GPU that changes. Revisit the third reader as a reader of whole scanned pages once G1 to G4 are done.

---

## Project health (continuous)

| Id | Problem | Evidence | Change | Size |
| --- | --- | --- | --- | --- |
| H1 | CI runs one system and one Python version | `.github/workflows/checks.yml`: Ubuntu and 3.12 only, though macOS is supported (Code). A 441-test subset passes on 3.13 and 3.14 (Saved). | Add macOS, and Python 3.13 and 3.14; list them in the classifiers | S |
| H2 | The lowest allowed versions of three dependencies have known advisories; `pypdf<7` shuts out the current major version | `pip-audit` on the lowest versions: pypdf 6.0.0, Pillow 11.0.0, lxml 5.0.0 (Saved). With pypdf 7, 178 of 179 selected tests passed; the one failure was a timing test on a loaded machine (Saved). | Run `pip-audit` again and raise each floor to the first clean version; test and allow pypdf 7; a weekly audit job | S |
| H3 | No type checking | mypy with its defaults: 251 errors in 50 files, 99 of them `union-attr` (Saved) | mypy in CI on changed modules first; clear the rest package by package | M |
| H4 | Two readers raise errors outside their contract on damaged files | 3 of 540 damaged files: a corrupt `.pptx` raises a zlib error (`pptx_reader.py:327`); XML that declares an unknown encoding raises `LookupError` (`xml_reader.py:25`) (Ran) | Turn both into `ReaderRefused`; keep the damage test as `tests/test_fuzz_readers.py` (60 changes to each of 9 files, about 10 s) | S |
| H5 | Coverage could slip unnoticed | 93% today (Ran) | A CI gate at 90% | S |
| H6 | The suite takes 15.5 minutes | Ran | Run it in parallel with pytest-xdist, after S1 so OCR tests do not fight for CPUs | S |
| H7 | The source package is 11.9 MB | It carries `tests/` and `references/` (Saved) | Decide: keep them for reproducibility, or leave them out | S |
| H8 | Small messages | A repeated `[chunking]` key shows the TOML library's raw message; a glossary entry holds no definition text (Notes) | Fix each with its test | S |
| H9 | Starting the program is slow | `import ragnaroq` takes about 0.36 s, and `ragnaroq --version` 0.34 to 0.41 s (Saved) | Import pdfplumber and the format readers only when a command needs them; a test pins the modules that `ragnaroq --version` imports | S |

---

## Measurement (continuous)

| Id | Problem | Change | Size |
| --- | --- | --- | --- |
| E1 | The question sets hold 61 to 78 questions, and results are given without their uncertainty. At that size a difference such as 0.760 against 0.701 may be chance. | `ragnaroq evaluate` prints a 95% interval beside every score and a paired test between two systems. Grow each set past 150 questions. | M |
| E2 | The chunker is compared only with the project's own 0.3 chunker. | Add two outside baselines to `evaluate --chunking`: a plain recursive splitter at the same size, and fixed windows of 512 tokens with overlap. | M |
| E3 | PDF accuracy is measured on scans made from born-digital files. | A set of about 50 pages of real scans with text checked by a person: the roadmap's "human-verified real scans". A1 depends on it. | L |
| E4 | A hit is counted by chunk id, which says little about whether the answer is on the page. | Add "the answer's words are in the first k chunks" as a second score. | S |
| E5 | No set measures reading order, or text in Devanagari. | A layout set: 30 generated pages with known order and 20 real two-column pages checked by hand, with their headings marked, split into tuning and held-out. Score: the share of neighbouring lines that stay neighbours in order. And the Devanagari set of I1. | L |

---

## Risks

| Risk | Where | What limits it |
| --- | --- | --- |
| Running in parallel changes the output or corrupts the state | S2, S3 | Byte-for-byte comparison with `--jobs 1` in the tests, the times recorded aside, on runs that reach no time limit; the kill-and-resume tests with `jobs=4`; `--jobs 1` stays available |
| Column detection reads a table, a form or a single column in the wrong order | L1, T1 | The rule that no existing single-column reference page may change; candidate tables are routed to T1; the second-opinion flag |
| Dropping headers and footers drops real content | L2 | Lines stay in `document.json` as excluded; the flag counts them; `--keep-furniture` |
| Every user must read their PDFs again, twice, and in 0.7.0 their Word, Excel, PowerPoint, HTML and Markdown files too (A2 and L5) | Phase 2 | Two releases, 0.7.0 and the second part, each with all its version rises at once, not one re-read for each package; Phase 1 first, with D4, so a rule about text layers re-reads only PDFs; `docs/upgrading.md` |
| A new setting or rule makes every file of every format be read again | S2, S4, S5, L2, L7, A2, M4, G1, and any new rule | The ground rule on new settings; D4 first, with its pinned keys; each release's "What an upgrade re-reads" checked by an upgrade run over a folder the last release indexed |
| A move is mistaken for a copy, or the reverse | D1 | The five tests listed there |
| A gate is passed on data that has been seen | Phases 4 and 5 | P0.1 and P0.2 |
| The plan grows while it is worked | All | Each package is a release-sized piece with its own gate; nothing depends on a later phase |

## Review focus

The five inputs most likely to break this work. Each is pinned by a test in the package named.

1. **A page with two columns and a table inside one of them** (L1, T1). Expected: the table is one table, and the text of both columns reads in order.
2. **Headers that differ on odd and even pages, or that carry the chapter's title** (L2). Expected: both are left out; a heading that appears once is kept.
3. **`kill -9` in the middle of a run with `--jobs 4`** (S3). Expected: the next run finishes and, if no page reaches a time limit, writes the same state as a run that was never killed, apart from the times it records.
4. **A file moved and edited in the same run; two copies of which one is deleted** (D1). Expected: the first is read as a new file; the second keeps one reading and loses no chunk.
5. **A folder whose vector index was made on one device and is searched on another** (G2). Expected: either the same results, or a clear message that names the index to rebuild.

## What the audit did not cover

- The model stages, except the default embedding model: EasyOCR, the third reader, the names model and the image describer were not run (P0.5).
- The file readers other than PDF, and the MCP server, were the least examined: those two reviews were cut off first.
- Windows.
- A security review of the worker isolation.
- Folders past 16,000 files (D7).

## Reproducing the evidence

The audit's scratch files are gone. Each measurement can be made again in a few lines:

- **Tesseract timing (S1, S2):** render 8 pages of a dense text PDF at 200 dpi; run `tesseract stdin stdout -l eng --psm 3 --dpi 200 tsv` on each, one after another and four at a time, with and without `OMP_THREAD_LIMIT=1`; compare wall time, CPU time and the output's SHA-256.
- **Search timing (S7):** build an indexed folder of 50,000 chunks; time one `ragnaroq search FOLDER "..." --retriever bm25 --k 10` with `os.wait4`, which also gives peak memory.
- **Token counts (C1):** load the default model's `tokenizer.json` with `tokenizers.Tokenizer.from_file`, switch truncation off, and count the tokens of every chunk's `embedding_text`.
- **Damaged files (H4):** change 1 to 16 random bytes of each file of `references/demo`, 60 times, and call `ragnaroq.read_bytes`.
- **Reading keys (D4, Ground rules):**
  - Subclass `Config` as a frozen dataclass with one more field at a default. Compare its `folder_reading_sha256()`, `sha256()` and `folder._hash(folder._settings(config, [], None), fmt)` for `docx`, `xlsx`, `html` and `md` with those of `Config()`. Each differs.
  - Subclass `Policy` the same way and pass it as `Config(policy=...)`. That config's `sha256()` and its four keys differ from those of `Config()`, the keys because `_settings` puts the whole policy into each (`src/ragnaroq/folder.py:643`). Its `folder_reading_sha256()` does not differ: `_reading` leaves out the policy (`src/ragnaroq/config.py:159`).
- **The PDF cases:** P0.4.
