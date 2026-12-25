# Review at 0.7.0: cleanup, the plan so far, and what to do next

Made on 24 December 2026, on commit `80b657b` (tag `v0.7.0`, released the same day). It answers three questions: what can be cleaned up, whether the plan of action has been followed logically so far, and what to do next. The system itself is described in [docs/architecture.md](../../architecture.md).

The plan reviewed is [2026-12-10-audit-plan-of-action.md](2026-12-10-audit-plan-of-action.md). Package names such as D3 or L6 are that plan's.

## How this was made, and what was not checked

- **Read:** every module of `src/ragnaroq` (93 files, 31,999 lines) as a map of its classes and functions, and in full where the logic sits (`config.py`, `model.py`, `policy.py`, `pipeline.py`, the keys, planner and run of `folder.py`, the registry of readers, the chunking rules); every page of `docs/`; the plan; the changelog entries of 0.6.2 and 0.7.0; the result reports of the layout gate; both workflows; `pyproject.toml`. Four helper passes read line by line: the readers; the names code; the semantic, chunking and export code; and the PDF structure code (`layout.py`, `headings.py`, `furniture.py`, `forms.py`, `structure.py`, `native.py`).
- **Run on this commit:** `ruff check .` is clean. The full suite on four workers: 5,961 passed, 16 skipped, 3 expected failures, and 1 failure, `tests/test_readers_data.py::test_a_wide_file_reads_in_linear_time`, a timing test that passes when run alone. `vulture` for unused code, a scan for long functions, and small experiments on made-up files for the faults listed in Part 1.
- **Not done:** no model stage was run (no PyTorch here). Coverage and `mypy` were not measured. The suite ran on Python 3.13.18 on Linux only.
- **Closed data:** no held-out file was opened, listed or searched. Every search left out `references/retrieval/heldout.questions.jsonl` and `references/layout/heldout*/`.
- **Marks used below:** *run* means I ran it myself. *helper* means a helper pass ran it on a made-up file and I did not repeat it. *read* means it follows from reading the code and was not run.

## The short version

1. **0.7.0 was released with its gate missed, and no unseen page has scored the rules that shipped.** The goals were 98% for the order of lines and 95% for headings. The second held-out set gave 95.3% for the order, 82.7% of headings found and 81.4% of headings right; on its real pages, 64.5% of headings were found. Fifteen faults were then mended and released without a new score. The plan has no rule for what a miss means, and that is its one real gap in logic.
2. **Accepted text can be wrong in Word and HTML files, with no flag.** A non-breaking hyphen in Word is dropped: `FY 2024‑25` is read as `FY 202425`. A `<sup>` in HTML is read in place: `5,000<sup>1</sup>` becomes `5,0001`. Both lines come out `accepted` (*run*). This touches the promise that the text of these formats is exact, and it is the first thing to fix. **Both are mended since this was written, and released in 0.7.1,** and so are the same faults in PowerPoint and Excel and the symbols of Word: faults E1, E2 and E20 say what is done and what is still open, and the changelog of 0.7.1 says it to users. The project's own answer key had the fault in it: one answer of `references/chunking/public.questions.jsonl` ended in `Mexico.1`, a footnote mark run into the word.
3. **A first index that is killed loses all of its reading** (*run*). The next run takes over a finished file only when the last manifest already lists it with the same content. So "an interrupted run costs only some reading" holds for an upgrade, and not for a first run or for new and changed files.
4. **The data that the next phases need does not exist yet.** Both layout held-out sets are spent. The chunking, names and retrieval sets that gate Phases 4 and 5 are not started, and the plan wants them written by a person who does not work on the rules.
5. **The code is in good order where it matters, and heavy in four places:** `cli.main` (547 lines), `folder.py` (2,663 lines), four copies of the model-file checks, and search code that imports from the evaluation package.

## Part 1: Cleanup opportunities

Ordered by how safe each is. None of group A changes what is written, so none raises a version.

### A. Small and safe

| # | What | Where | Note |
| --- | --- | --- | --- |
| A1 | Unused functions and constants | `evaluate.write_exact` (`evaluate.py:635`), `_inside_table` (`semantic/overrides.py:184`), `_CONNECTORS` (`semantic/find.py:310`): no reference in `src/` or `tests/`. `FORMATS` (`readers/__init__.py:19`) is read by no code, yet `docs/development.md` tells a contributor to add a format's name to it | Remove the first three. Either use `FORMATS` in `detect` or take it out of the guide. **After 0.7.1:** `_inside_table` and `_CONNECTORS` are removed. `evaluate.write_exact` has a public name and `FORMATS` is in the guide: both are left for the owner |
| A2 | Functions used only by tests | `overrides.load` and `load_file` (`semantic/overrides.py:417`, `:421`) | Let the tests go through the path that a run uses, or mark them as test helpers |
| A3 | The same constants in two files | `_NOFOLLOW`, `_NONBLOCK`, `_DIRECTORY` in `folder.py:156` and `serve/index.py:56`; `_ROMAN` and `_ROMAN_VALUES` in `furniture.py:66` and `semantic/shape.py:46`; month names in `readers/numformat.py:17`, `validators/dates.py:11` and `ocr/describe.py:64` | `serve/index.py:39` already imports three private helpers from `folder.py`. A small module of public file helpers ends both |
| A4 | Stale docstrings | `__init__.py:1` says "turn any PDF into text". `pipeline.py:1` says "PDF in, anchored document out", and the module also holds `write()` for every format and `name_outputs()`. `Policy` (`config.py:17`) says its thresholds are "NOT calibrated yet", while `docs/how-it-works.md` says they are measured on synthetic scans | Wording only. **Done after 0.7.1** |
| A5 | Comments that point at documents nobody can open | About 136 references to rulings such as `(R19)` in ten files (`semantic/names.py` 91, `chunking/strategies.py` 30), and `Task 15 Step 4` in `config.py:85`. No file in `src/`, `docs/` or `tests/` defines them | Replace each with the reason itself. The four names files must wait for group D |
| A6 | Stale phrases in the user pages | `docs/output.md:108` "PDF images are not extracted in 0.3."; `docs/chunking.md:128` "planned for 0.5", where 0.5 is now the review screen; `docs/output.md:55` leaves out the page kinds `sheet`, `slide` and `body` (*helper*) | `tests/test_release.py` must stay green. **Done after 0.7.1** |
| A7 | An invisible character in source | A literal U+FEFF inside strings at `readers/__init__.py:97` and `json_reader.py:70` (*helper*) | Write it as `\ufeff`. **Done after 0.7.1** |
| A8 | The test that forbids later version names is edited by hand each release | `test_no_document_or_version_names_a_release_after_0_7_1` of `tests/test_release.py` lists `0.4.3`, `0.6.3`, `0.7.2`, `0.8.0` | Derive the list from `__version__`. **Done after 0.7.1**, from the headings of the changelog: the next patch of every line of releases and the next line. The test is now `test_no_document_or_version_names_a_release_that_is_not_out` |
| A9 | `pyproject.toml` names Python 3.12 only | The suite passes on 3.13.18 here | Add 3.13 when CI tests it (H1) |

### B. Structure

| # | What | Where | Suggested change | Risk |
| --- | --- | --- | --- | --- |
| B1 | One function parses and runs every command | `cli.main`, 547 lines and 108 branches (`cli.py:124`) | One function that builds the parser, and one handler for each command. `_index`, `_status`, `_search` and `_serve` exist already | Low: the tests call `main([...])` |
| B2 | One file holds the state folder, the keys, the planner, the jobs and the names pass | `folder.py`, 2,663 lines; `_run` is 289 lines with nested functions (`folder.py:2360`) | A package `folder/` with `state.py`, `keys.py`, `plan.py`, `run.py` and `names.py`, and the import path `ragnaroq.folder` kept **Done after 0.7.2:** the package is `state.py`, `files.py`, `keys.py`, `reading.py`, `planner.py`, `outputs.py`, `names.py` and `run.py`, each of which imports only from those before it. Every definition was moved word for word, so `_run` is as long as it was, in `folder/run.py`. The tests reach inside with `tests/folder_parts.py` | Medium: `serve/index.py` and the tests import private names. Do it before D1, which grows this file most |
| B3 | Search at run time imports from the evaluation package | `keyword.py:29`, `serve/folder.py:30`, `serve/search.py:17` import `chunkeval/bm25.py` | Move `bm25.py` up to `ragnaroq/bm25.py` and re-export it from `chunkeval/` | Low: no output changes, `TOKENS_VERSION` stays |
| B4 | The checks of pinned model files exist four times | `default_folder` and `verify` are the same to the letter in `ocr/paddle_vl.py:51` and `ocr/describe.py:167`, and differ by a `pin` argument and the messages in `semantic/namer.py:156` and `serve/embed.py:153` | One module with `default_folder(repo, revision)` and `verify(folder, files, …)`. `namer.py` waits for group D | Low |
| B5 | The frozen baseline is not frozen | `chunkeval/baseline.py:15` imports the live `export.units`, `layout` and `grid_markdown` | Copy what it uses into the baseline, or say in its docstring that the reading order under it moves with each release | The "0.3's chunker" numbers of later releases are not on 0.3's units. Decide before the Phase 4 gate, which compares against it |
| B6 | `semantic`, `chunking` and `export` import each other in a ring (*helper*) | The reading-order layer is in `export/__init__.py`; `CHUNKING_VERSION` is in `semantic/rules.py`; heading levels are set on the document while it is described (`semantic/paragraphs.py:109`) | Move the shared layer to a module below all three | Medium; only when Phase 4 opens these files |
| B7 | Three modules are called `folder.py` | `folder.py`, `semantic/folder.py`, `serve/folder.py` | Rename the two inner ones when they are next touched | Low |
| B8 | Other long functions | `native.read_page` 161 lines (`native.py:242`), `chunking/additions._definitions` 113, `semantic/folder.folder_metadata` 111, `serve/mcp.build_server` 111, `serve/search.search` 104 | Only when next touched | |
| B9 | Very large test files | `tests/test_names.py` 5,274 lines, `test_release.py` 3,002, `test_strategies.py` 2,619, `test_folder.py` 2,261 | Split `test_release.py` into links and anchors, numbers quoted from reports, and changelog history | Low |
| B10 | Timing tests fail by chance on four workers, and one test depends on which of two files is read first | One failed here at a ratio of 10.1 against a ceiling of 9. `tests/test_folder_keys.py::test_an_upgrade_reads_and_lists_every_file_and_asks_the_model_of_none` wants the files handed on in the order of their names, and failed in 5 of 16 runs of its file on four workers at 0.7.0 (*run*). `tests/test_furniture.py::test_marking_takes_time_in_line_with_the_pages[one page]` failed once in a full run on four workers, at a ratio of 28.8 against a ceiling of 24, and passed alone five times of five (*run*). **After 0.7.1:** the first test compares the files that were read without their order, since they are read in jobs, and passed 8 times of 8 on four workers. The second could not be made to fail again, in 12 runs under load: it now measures the time that its own process worked, which leaves out what the other workers take. The marker and the CI job are still to do | A `timing` marker; CI runs the rest on four workers and the timing tests alone | Makes H6 dependable, and cuts the 60-minute job |
| B11 | `furniture.py` and `headings.py` import each other for one function each, and `forms.py:987` imports late for the same reason (*helper*) | `furniture.py:25`, `headings.py:20` | Move `runs_on` and `marked` to a module below both | Low |
| B12 | `layout.py` (1,399 lines) and `forms.py` (1,030) each hold three or four parts; the same helpers exist twice (the weighted median of type sizes in `headings.py:251` and `furniture.py:260`; box helpers in `furniture.py:153` and `forms.py:314`); `LARGER` means 1.1, 1.15 and 1.3 in three modules (*helper*) | | Only with the heading work of Part 3, which opens these files anyway | Medium: the layout rules are tied to scores |

### C. Repository

| # | What | Note |
| --- | --- | --- |
| C1 | The sdist carries `tests/` and `references/` (`MANIFEST.in`) | Plan H7. The held-out sets travel in it too. Decide what a packager needs |
| C2 | No page says which plan is current | 18 other plans and specs in `docs/superpowers/`. One `README.md` there, with the current plan first, is enough |
| C3 | Very long files of history: `CHANGELOG.md` 150 KB, `references/names/README.md` 239 KB, six pairs of `2026-11-30-names-bakeoff*` reports | Leave them. Tests pin their words |
| C4 | CI runs one system and one Python | Plan H1. macOS has code of its own (`renameatx_np`, the limit of 256 open files) that no check runs |

### D. Only inside package M5: the names code is pinned

`tests/test_names_stage.py:476-502` hashes the whole text of `semantic/places.py`, `names.py`, `namer.py` and `stage.py`, so any edit fails it, a comment included. That is ground rule 9 made mechanical. Collect these for the start of M5 and do them in one commit:

- `stage.rules_digest` and its lists are used by tests only, and the file hash already covers them.
- 91 ruling references in `names.py`; `Task 6` and `Task 15` in `places.py` and `namer.py`.
- `_ACRONYM` is defined three times (`groups.py:38`, `names.py:149`, `places.py:83`); `places.role_definitions` (`places.py:336`) is used by tests only.
- `name_document` is 174 lines with 72 branches (`names.py:1200`).
- The names model does not pin its thread count, and the embedder does (`serve/embed.py:447`) (*helper, read*).

### E. Faults found while reading

These are not cleanup. They are listed here so that none is lost; each wants an issue and a failing test.

| # | Fault | Where | Checked |
| --- | --- | --- | --- |
| E1 | A non-breaking hyphen (`w:noBreakHyphen`) and a symbol (`w:sym`) in Word are dropped: `FY 2024‑25 rate` is read as `FY 202425 rate`, accepted, no flag. **The hyphen is mended in 0.7.1**, and with it a tab to a fixed place (`w:ptab`), which ran `Total 2024` and `5,000` into `Total 20245,000`. **`w:sym` is mended too:** it is read where its code is a character of Unicode, and a symbol of a font with codes of its own is written as `�` and flagged `docx.symbol`, so `5 × 6` with the sign from the font Symbol reads `5 � 6` and is not accepted. Since fault E22 was mended the font Symbol is read by a table, and that line reads `5 × 6` | `readers/docx_reader.py` | *run* |
| E2 | `<sup>` in HTML is read in place: `5,000<sup>1</sup>` is `5,0001` and `10<sup>6</sup>` is `106`, accepted, no flag. A superscript run in Word fuses in the same way. PDFs got this right in 0.7.0; `docs/limits.md` does not list it for the others. **Mended in 0.7.1 for HTML, Word, Markdown, PowerPoint and Excel** (`footnotes.written`); what is still open is fault E20 | `readers/html_reader.py`, `docx_reader.py`, `md_reader.py` | *run* |
| E3 | An `<img src>` or `![](…)` that names a folder makes the whole HTML or Markdown file fail with `IsADirectoryError`. **Mended after 0.7.1 and released in 0.7.2:** the picture is flagged `image.not-found` and the file is read. It failed only where the place of the file is given as a folder and the names below it, as a run over a folder gives it | `readers/_images.py:194` | *run* |
| E4 | A first index that is killed reads every file again; so does a later run for the new and changed files it had finished. **Mended after 0.7.1 and released in 0.7.2:** the planner asks for the stored output also when the manifest does not list the file with these bytes, and takes it over when it is whole, of the same bytes and keys, with nothing left unread. Not with `--fresh`, and not beside a manifest that cannot be read. In the tests, `changes.json`, `chunks.jsonl` and `metadata.json` are those of a run without the kill, byte for byte, also when the kill came while the files were named. Over 1,140 random orders of edits, runs and kills the stored state never differed; in about one in ten, `changes.json` listed more chunks as changed or removed than the run without the kill, never fewer, and as often with the mend switched off. Left open: a file whose name tells another format than its content is read again; a `document.json` that a power cut emptied is taken over, since only its presence is checked; after a killed first run with `--semantic`, `--dry-run` without it does not say that the names would go; and removing `manifest.json` alone no longer reads every file again | `folder.py:1408-1413`: `previous is None` and a changed hash return before `_stored` is asked | *run* |
| E5 | A glossary table with an empty row gives wrong definitions: the term `Beta` got Alpha's text | `semantic/describe.py:110` against `export/__init__.py:61-70` | *helper* |
| E6 | `--exclude-script` does not reach table cells: the cell stays in the chunk text, in `document.md` and in `scripts` | `export/__init__.py:127-149` | *helper* |
| E7 | A first heading that is excluded is still every chunk's `title`, and starts every `embedding_text` | `structure.py:200-210`, `export/chunks.py:224` | *helper* |
| E8 | `MemoryError` in the Word and Excel readers becomes `docx.invalid` or `xlsx.invalid`, not `file.memory`, so a raised limit does not read the file again. **Mended after 0.7.1 and released in 0.7.2:** both readers let it through. libxml2 says that it found no memory as a syntax error with the code 2, which was `docx.invalid`, `pptx.invalid` or `html.invalid`: the Word, PowerPoint and HTML readers now raise a `MemoryError` for it, also for the font table and the theme of a Word file. A Word file of 60,000 paragraphs under 100 to 150 MB says `file.memory`, and 2,048 MB then reads it. Left open: a workbook under such a limit can end as `file.crashed` when its worker dies, and a higher limit does not read that again (`_allows_more` in `folder.py` knows `file.timeout` and `file.memory` only) | `docx_reader.py:453`, `xlsx_reader.py:278` catch `Exception` | *read* |
| E9 | Two quadratic loops: joining small pieces (14 s for 16,000 paragraphs), and the header names of a CSV (31 s for 80,000 columns). **Mended after 0.7.1 and released in 0.7.2:** the text pieces are counted as they are kept, and a column's name is looked up in a set. What is written is the same | `chunking/pieces.py:562`, `readers/csv_reader.py:63-68` | *helper* |
| E10 | The text of a data-table formula in Excel holds a memory address, different on each run | `readers/xlsx_reader.py:21-33` | *helper* |
| E11 | An XML file that declares GBK or Shift_JIS raises outside the reader's contract (plan H4 is still open, and no fuzz test exists) | `readers/xml_reader.py:24-30` | *helper* |
| E12 | In the names code: "by and among A, B and C" backs no party, because the places select "between" sentences only | `semantic/places.py:612` against `semantic/names.py:180` | *read* |
| E13 | In the names code: offsets taken from `text.lower()` are used on `text`; `[confirm]` wins over `[reject]` without a word; the budget does not count the loading of the model; empty input still asks the model | `names.py:729-735`, `:1323-1347`, `stage.py:300`, `:322-334` | *helper* |
| E14 | Four statements of `docs/chunking.md` and `docs/output.md` differ from the code: a slide with only a title, a table under `single`, a definition from a table row that is never cut (3,426 characters at a limit of 1,200), an example citation that cannot be made | `docs/chunking.md:91-103`, `docs/output.md:100`, `docs/metadata.md:12` | *helper* |

| E15 | Three inputs make the PDF structure code raise: a heading such as `ARTICLEIV FEES` or `SECTIONII` (`TypeError`, so the file is not cut); a page of a large label, a small label, two values and two drawn lines (`ValueError`, so the page is `page.failed`); and a rare `KeyError` on margin headings. **All three are mended after 0.7.1 and released in 0.7.2.** The second is a side of two blocks that holds a drawn line alone, once the rows of labels and values are taken out: it had one group of no lines. Its test is of that helper, since the page of the review could not be made again in 800,000 tries. The third is a heading of two lines in the margin whose lines start a hair apart, on a page with two such margins: one line was in two regions. `READING_VERSIONS["pdf"]` is not raised for them, as step 1.5 says | `structure.py:291` with `headings.py:56`; `layout.py:639`; `layout.py:1106` | *helper*; the first agrees with the code as read |
| E16 | The pass over the whole PDF (furniture, headings, structure) runs in the main process with no time limit, and holds two quadratic loops: 32,000 distinct looks of margin text took 208 s in `headings.mark`, and 4,000 numbers in a header line 11.6 s in `furniture.mark`. One hostile PDF can hold a run for minutes, against "a file fails alone". **The loops are mended after 0.7.1 and released in 0.7.2; the pass still has no time limit.** Looks are found by size and place, not by asking each for each (32,000 looks: 208 s before, 2 s now). The numbers of a header line are looked up, the line is no longer read from its start for each number, and only the page numbers that stand in the words asked for are looked for, which was a third loop (32,000 numbers: 1 to 4 s, where 4,000 took 26 to 93 s). Each was compared with the code before it on random pages and lines, 12,000 pages and over a million lines, and gave the same lines. One loop is left: a header whose thousands of numbers all count the pages is searched once for each of them where its whole line is asked for. And where a line has both a page number and a longer number that starts with it, as "3" and "3-4", which of the two is taken out first follows the order of a set of strings, which differs from run to run: no file in the tests shows it, and it is not mended here, since any fixed order changes what some file says | `headings.py:605`, `:634`; `furniture.py:341`, `:655` | *helper* |
| E17 | Finding tables without rules is outside the work budget of a page: a page of 199,065 characters took 59 s there against 1.2 s for the order of its lines, so it reaches the 60 s limit and fails where it could be read straight across | `layout.py:1149`, `:1182` | *helper* |
| E18 | Heading levels are worked out while a document is described, and stored in `document.json`. A change to the level rules that raises only `CHUNKING_VERSION` does not reach stored documents | `structure.py:240`, `semantic/paragraphs.py:109` | *helper*, two passes agree |
| E19 | Japanese text is given three script names (`Cjk`, `Hira`, `Kata`) and full-width Latin a fourth (`Full`), so lines of one paragraph count as different scripts | `structure.py:53` | *helper* |
| E20 | What E2 leaves: a lowered digit is read in place (`5` in base `10` reads `510`), and 2½ set with a raised 1 and a lowered 2 reads `21⁄2`, both accepted. **PowerPoint and Excel are mended in 0.7.1:** a raised number on a slide or in a cell no longer runs into the number before it. On a slide only what a run says of itself counts, not the default of its paragraph. **The rest is mended after 0.7.1 for the files that say what is lowered, and released in 0.7.2:** in Word, PowerPoint, Excel, HTML and Markdown a lowered number right after a digit or right before one is written in subscript digits (`5₁₀`, `log₂8`), and one that touches no digit stays (`H2O`). A fraction right after a whole number keeps its halves raised and lowered (`2¹⁄₂`), and by itself stays plain (`1⁄2`). A raised number right after a digit is written raised before a slash too, so `10⁶/s` no longer reads `106/s`. `READING_VERSIONS` of `docx`, `html`, `md` and `pptx` are 4 and of `xlsx` 3. The page of a PDF is as it was (fault E24) | `footnotes.py`, the five readers | *run* |
| E21 | The finder of periods does not know the Unicode hyphen that never breaks (U+2011): `FY 2024‑25` typed with it gives no period, while `-` and `–` give `2024-04-01/2025-03-31`. **Held for the release that cuts again:** the periods of a text are a part of each chunk and of `metadata.json`, so mending the finder raises `CHUNKING_VERSION`, as E5, E6 and E7 do. Its test is in `tests/test_find.py`, as an expected failure; the mend is U+2011 in the class of hyphens of `_SPAN` | `semantic/find.py` | *run* |
| E22 | A letter that is typed as text and then set in a symbol font is read as the letter: an `m` in the font Symbol shows as `μ` and reads `m`, so `5 μg` reads `5 mg`, accepted, in Word and in PowerPoint. A symbol that Word takes by its code (`w:sym`) is seen and flagged since E1; this one is not seen. To see it, a reader must know the font of each run, which a style, the defaults of the file or its theme may give. To read either right, a table from the codes of Symbol to Unicode is needed, checked against a published one. **Mended after 0.7.1 and released in 0.7.2.** `symbols.py` holds the table of Symbol as Unicode and Adobe publish it, and a test compares it with the copies that pypdf, reportlab and pdfminer carry. It gives a character for 160 codes. Where the two differ it takes the plain blank, the Greek `μ` and the slash of a fraction. Word finds the font of a run from the run, its style, the style of its paragraph, the defaults of the file and the theme; a slide from the run alone. `5 μg` and `5 × 6` read right and are accepted. A sign that the table does not give, and every sign of another such font, is written as `�` and flagged `docx.symbol` or `pptx.symbol`. `READING_VERSIONS` of `docx` and `pptx` are 4, so those files are read again. What is left is E23 | `symbols.py`, `readers/docx_reader.py`, `readers/pptx_reader.py` | *run* |
| E23 | What E22 leaves. A review of the mend found more, and these are mended with it: a run on a slide that names a font only for its symbols (`a:sym`), as PowerPoint keeps its own arrow, was read as the letter `à`; a Word style without an id made every style with no base take its font; a blank that never breaks in Symbol read `€`; a run that a hint or `w:rtl` sends to a third font was read by the table. Still open from that review: a `w:sym` that names no font, in a run that is in Symbol, reads the letter (as in 0.7.1); and the keyword search takes `5₁₀` for one word, so `5` does not find it, which is for the release that cuts again, with E21: `apart` and `blanked` then learn the subscript digits as they know the superscript ones. The rest of what E22 leaves: Excel and HTML are not read by the font: a cell in Wingdings that holds `ü`, which shows as a tick, reads `ü`, and `<font face="Symbol">m</font>` reads `m`, both accepted. On a slide a font that comes from the shape, the layout, the master or the theme is not seen, and in Word neither the font of a table's style nor a `w:rtl` or `w:cs` that a style switches on. In Symbol `®`, `©` and `™` are flagged and not read: both published tables give them codes of private use, to keep their cut apart, and reading them as `®`, `©` and `™` would be a rule of our own for six codes | `readers/xlsx_reader.py`, `readers/html_reader.py`, `readers/pptx_reader.py`, `symbols.py` | *run* |
| E24 | On the page of a PDF a raised digit right before a slash is taken for the upper half of a fraction and left as it is, so a power runs into its number: `10⁶/s` reads `106/s`, accepted. A whole number runs into a fraction after it in the same way (`21⁄2` for 2½), and a lowered number into the number before it (`510` for 5 in base 10). The readers of files no longer do this (fault E20) | `footnotes.py` (`marked`) | *run* |

E1 and E2 matter most: they were the only ones found where a wrong number is `accepted`, and both are mended in 0.7.1. E22, found while mending them, is of their kind: a wrong unit was `accepted`. It is mended in Word and PowerPoint and waits for a release, and E23 is what it leaves: the same fault in Excel and HTML. E15 and E16 come next, because they break "a file fails alone". E12 and E13 are in pinned files and belong to M5.

## Part 2: The plan so far, and whether it is logically right

### Where each package stands

| Phase | Packages | State | Evidence |
| --- | --- | --- | --- |
| 0 | P0.2 `CLAUDE.md`, P0.3 speed baseline, P0.4 PDF cases, P0.5 model stages report, P0.6 limits page | Done | `references/bench/`, `references/results/2026-12-speed-baseline.md`, `tests/pdf_cases.py`, `docs/limits.md` |
| 0 | P0.1 new held-out sets | The notes in the READMEs are done. No new set exists | A listing of `references/` shows no second chunking set, no names set C, no second retrieval set |
| 1 (0.6.2) | S1 to S8, D4 | Done and released | The 0.6.2 entry of the changelog; `references/results/2026-12-faster-reading.md` |
| 2, first part (0.7.0) | L1 to L7, T1, T2, F1, A2, S6, the PDF part of M2 | Done and released, with the gate missed | `references/results/2026-12-layout-after.md`. Only two `later("R1")` marks are left in `tests/test_pdf_layout.py` |
| 2, second part | R1, T3, I1, A1, V1 | Not started. Each waits for a reference set | No Devanagari set, no real scans (E3), no tables set |
| 3 | D6 | Done after 0.7.2 | `tests/test_python_api.py` |
| 3 | D1, D2, D3, D5, D7 | D3 and D5 done, after 0.7.2; the others not started | |
| 4 to 7 | C, M, Q, X, G | Not started | |
| Health | H1, H2, H3, H5, H7 | Not started. H4 is half done: the PowerPoint and XML readers raise `ReaderRefused`, and there is no fuzz test. H6 is documented and not in CI. H8 and H9 were not checked | `.github/workflows/checks.yml`, `pyproject.toml` |
| Measurement | E5 layout set | Done, and both of its held-out halves are spent | `references/layout/` |
| Measurement | E1, E2, E3, E4 | Not started | |

### What is sound

1. **The order of the phases.** Speed and keys came first, so that the re-read which 0.7.0 forces was affordable and bounded. Reading comes before chunking, and chunking before retrieval, because each later score stands on the earlier output and every change of reading changes chunk ids. That order is right and should be kept.
2. **Per-format keys before the reading changed (D4 in 0.6.2).** Without it, every later option would have read every file again.
3. **Tests first, with strict expected failures.** The open PDF cases were written down before the work, and a case that starts to pass fails the suite until its mark is taken off. Only the two marks of R1 remain, which shows that the 0.7.0 packages closed what they claimed.
4. **Honest publication.** The miss is stated in the README, the roadmap, `how-it-works.md` and `evaluating.md`, with the commit, and the two slips with the closed data are written down. Few projects do this.
5. **The version discipline held under pressure.** The date check is in `validators.DEFAULT`, which judges every kind of text, so all four parts of `RULE_VERSIONS` were raised. That follows ground rule 4 exactly, though it cost more than the plan foresaw (point 6 below).
6. **The earlier precedent was the right one.** For the names in 0.4.x, held-out set A failed, the rules were mended on development data, and a new set B judged them once and passed. 0.7.0 followed the same pattern as far as the second gate, and then left it.

### Where the logic does not hold

**1. The gate did not gate.** The plan says of 0.7.0: "on the layout reference set (E5) the reading order score is at least 0.98", and L6 asks that "at least 95% of the labelled headings are found". The measured numbers:

| | Goal | First gate, set 1 | Second gate, set 2 | Set 2, real pages only |
| --- | --- | --- | --- | --- |
| Order of the lines | 98% | 83.2% | 95.3% | 92.9% |
| Headings found | 95% | 80.4% | 82.7% | 64.5% |
| Headings right | 95% | 94.1% | 81.4% | |
| False tables | 0 | 0 | 0 | |

The release went out on the second miss. To be fair to that choice: 0.6.2 scores 22.5%, 41.9% and 51.0% on the same set, so 0.7.0 is far better than what it replaced, and saying so beside the miss is defensible. But the plan gives no rule for it. A gate whose miss changes nothing is a measurement. The plan needs one sentence that says what a miss means, written before the next gate is run.

**2. The rules that shipped were never scored on pages they had not seen.** After the second gate a review found 15 faults, mended in two commits, and one more commit changed how rows of blocks are found. "The set was not scored again, because a held-out set judges once" is the right reading of the rule. The effect is that the published numbers describe commit `24c178b`, which is not the release. The check that was made, one page of 794 reading otherwise, covers the order of lines; it says little about headings.

**3. The numbers show overfitting, and the method has no defence against it.** The second round of rules was made on 27 open pages. On those pages the order rose from 76.3% to 99.9% and headings found from 77.0% to 97.0%. On the held-out set the same rules moved from 90.9% to 95.3% and from 80.6% to 82.7%. The tuning set stands at 99.5%, 100% and 100%. A set at 100% can no longer tell a rule that generalises from one that fits its pages. The loop has only two kinds of data: a tuning set that is saturated, and a held-out set that may be used once. So each gate is close to a coin toss, and each miss spends a set. What is missing is a third kind: a validation set that may be scored as often as wanted and is never read page by page while rules are made.

**4. Closed data inside the working tree depends on everyone's care.** Both layout sets were nearly opened: scripts copied the first set into three scratch folders, a text search then went through those copies, and the author of the generated pages was shown the title of the second round of work. Every search, script and assistant must remember two exclusions, for ever. The held-out OCR scans are safer for one reason: they are not in the repository. The layout and retrieval sets should be kept the same way.

**5. The furniture score cannot judge furniture.** A running header is found when it repeats on three pages, or on half the pages of a document of two to five. The layout pages are excerpts of one to three pages. So "furniture left out" is 7.0% on the held-out set (3 of 43) and 44% on the tuning set, and neither number says anything. Yet the rule is on by default and takes lines out of the chunks. The design leans the safe way (a line stays when anything speaks for it), and "body lines left out" is 0 on these sets, but these sets cannot exercise the rule. It is released unmeasured.

**6. A rule version lives inside a reading key.** The plan said that 0.7.0 must not raise the `exact` part, because that "would read every format in it again, CSV, JSON and XML included, which 0.7.0 does not otherwise read again". The date check changed, so all four parts rose and every file of every format was read again, PDFs with their OCR. The code can already judge a stored document again: `policy.decide` clears old verdicts for exactly that. The planner cannot use it, because it knows two actions only, `read` and `cut`. A third action, `judge`, from the stored `document.json` and its stored readings, would make a change of a rule cost seconds where it now costs the whole OCR of a folder. This is the largest gap in the design of the keys, and it will bite at every release that changes a validator. **Closed after 0.7.2 by D8** (section 3 of Part 3).

**7. The guarantee about interrupted runs is narrower than it is stated.** `CLAUDE.md` says "an interrupted run costs only some reading", and `docs/upgrading.md` that the next run "goes on with the files that it did not come to". Both are true of an upgrade. A first index of a large folder that is killed at its last file starts again from nothing (fault E4), and that is the run on which the most reading is at stake. The names pass makes it likelier: it loads a model of 4.5 GiB in the main process before the manifest is written, so running out of memory there loses a whole first run.

**8. The pace left no time to look.** 0.6.2 took 77 commits on 22 and 23 December; 0.7.0 took about 105 on 23 and 24 December, with two gates, a review that found 15 faults, and the release. Faults found right after a gate, in rules written the day before, suggest the rules went in faster than they could be reviewed. The plan has no step between the freeze and the release in which the frozen build is run over a larger body of documents and a person looks at a sample.

**9. Data with long lead time was not started.** The plan asks for the second chunking set "before any Phase 4 commit", names set C before M5 and the second retrieval set before the Phase 5 gate, each written by a person who does not work on the rules. Phase 3 needs none of them, so nothing is late yet. It will be if they are not started now.

**10. The sets are too small to decide their own goals.** 158 of 191 headings is 82.7%, give or take about 5 points at 95% confidence, and more than that because headings cluster by page. A set of this size cannot tell 95% from 91%. Plan E1 (intervals, and larger sets) should come before the next gate, not after.

### Verdict

The plan is logically right in its order, its ground rules and its tests, and Phases 0 and 1 were carried out as written. The first part of Phase 2 was carried out in code and went wrong in procedure: the gate was allowed to miss, the shipped rules are unscored, and the tuning data is saturated. None of this is a reason to change the order of the phases. It is a reason to mend the gate procedure before anything is built on the headings, because Phase 4 builds on them directly: the kind `sectioned` is chosen from the depth of the headings, and the heading path is the start of every `embedding_text`.

## Part 3: What to do next

In order. Groups 0 and 1 come before any new feature; groups 2 and 4 can run beside each other; group 3 is the planned Phase 3 with three additions.

### 0. Decisions for the owner

Each of these blocks work below, and none can be settled by code.

| # | Decision | Suggestion |
| --- | --- | --- |
| O1 | What a missed gate means | Add to ground rule 8: before a gate is run, the plan names one of three outcomes for a miss: hold the release; release with the new behaviour off by default; or release with the miss stated, which needs a written reason from the owner in the report. And: the commit that is released is the commit that was scored |
| O2 | Where closed data lives | Outside the working tree: a private repository or an encrypted archive that only the gate script opens. Then no search can open it by accident |
| O3 | Whether headings at 64.5% on real pages are good enough to build Phase 4 on | No. Do group 2 first |
| O4 | Who writes the outside sets (plan decision 9) | Name the person now; the sets take weeks, and they block Phases 4 and 5 |
| O5 | Whether E1 and E2 justify a point release | Yes: a wrong number that is accepted is the one fault this tool exists to prevent |

### 1. A point release that mends what is wrong today

Small, and each starts from a failing test.

| # | Work | Files | Version to raise | Done when |
| --- | --- | --- | --- | --- |
| 1.1 | Word: keep `w:noBreakHyphen` as a hyphen and read `w:sym`; Word, PowerPoint, Excel, HTML and Markdown: write a raised digit as a superscript, as the PDF reader does since 0.7.0 (faults E1, E2) | `readers/docx_reader.py`, `readers/pptx_reader.py`, `readers/xlsx_reader.py`, `readers/html_reader.py`, `readers/md_reader.py`, shared code in `footnotes.py` | `READING_VERSIONS` of `docx`, `html`, `md` and `pptx` to 3 and of `xlsx` to 2 (Markdown reads its HTML blocks with the HTML reader): those files are read again, without OCR but for their pictures | **Released in 0.7.1:** `FY 2024-25` and `5,000¹` read right, a symbol of a symbol font is marked and flagged, and the tests of the five readers say so. An answer key in `references/demo` is not written yet. What is left is in faults E20 and E22 |
| 1.2 | An image link that names a folder is flagged, and the file is read (fault E3) | `readers/_images.py:194` | `html` and `md`, with 1.1 | The file is `ok` or `review`, not `failed` |
| 1.3 | A killed run keeps its finished files (fault E4): ask `_stored` also when the manifest has no entry for the file, or one with another hash. It already checks the path, the id, the content, the key and the chunk ids | `folder.py` planner; care for `leftover` in `compare` and for `RETRY` of the names | None: nothing that is written changes | A test kills a first run after N files; the next run reads the rest only, and `changes.json` is the same as that of one whole run |
| 1.4 | `MemoryError` keeps its own rule in the Word and Excel readers (fault E8) | `docx_reader.py:453`, `xlsx_reader.py:278` | None | A file that ran out of memory is read again under a higher limit |
| 1.5 | The quadratic loops (faults E9, E16) and the three crashes of E15 | `chunking/pieces.py:562`, `readers/csv_reader.py:63`, `headings.py:605`, `furniture.py:341`, `structure.py:291`, `layout.py:639` | None where the output is the same. A page that failed and now reads is new text: raise `READING_VERSIONS["pdf"]` with group 2, not here | A timing test by ratio for each loop, and a test for each crash |
| 1.6 | Group A of Part 1, and B3, B4, B10 | | None | `ruff` and the suite green |
| 1.7 | State the limit on interrupted runs truthfully until 1.3 lands | `CLAUDE.md`, `docs/upgrading.md` | | Done in `docs/architecture.md` already |

**Step 1.1 is released as 0.7.1,** dated 25 December 2026, by itself: the other steps of this group are not in it. What it changed, what an upgrade does and what is still read wrongly are in `CHANGELOG.md` and in `docs/upgrading.md`, under "Upgrading from 0.7.0". Steps 1.2 to 1.5, and part of 1.6, are released in 0.7.2, which says the same of them, under "Upgrading from 0.7.1".

**What 0.7.2 says.** Faults E22, E20, E3, E4, E8, E9, E15 and E16 were mended after 0.7.1 and are released in 0.7.2, dated 25 December 2026. `CHANGELOG.md` and `docs/upgrading.md`, under "Upgrading from 0.7.1", say what follows, and the release tests hold them to the code:

- **What is read again.** `READING_VERSIONS` of `docx`, `html`, `md` and `pptx` rose from 3 to 4 and of `xlsx` from 2 to 3. The first run reads the Word, HTML, Markdown, PowerPoint and Excel files again, once, without OCR but for their pictures, and reuses every PDF, CSV, JSON and XML file. Each file that is read again is in `changed` of `changes.json`, and each of its chunks in `chunks_changed`. No format changes.
- **What reads otherwise.** Text that Word or PowerPoint sets in the font Symbol is read as the sign that it shows: `5 mg` with its `m` in Symbol reads `5 μg`, and a `×` that Word takes from Symbol by its code reads `×` and is accepted, where 0.7.1 gave `�` and a flag. A lowered number beside a digit is written in subscript digits (`5₁₀`, `log₂8`), a fraction after a whole number keeps its halves (`2¹⁄₂`), and a raised number right after a digit is written raised before a slash too (`10⁶/s`).
- **Files that now need a person, and files that no longer do.** A Word or PowerPoint file with text in Wingdings or another font with codes of its own goes from `ok` to `review`: the sign was read as a letter, and is now `�` on a line flagged `docx.symbol` or the new `pptx.symbol`. A Word file whose only such symbols are of the font Symbol, and that the table reads, goes from `review` to `ok`.
- **Known limits.** Faults E23 and E24: Excel and HTML are not read by the font, on a slide only the font that a run names for itself counts, `®`, `©` and `™` of Symbol are flagged and not read, and the page of a PDF still reads a lowered digit, the halves of a fraction and a power before a slash in place.
- **Files that failed and now read.** An HTML or Markdown file with a picture link that names a folder was `failed` and is read, with the picture flagged `image.not-found` (fault E3): these files are read again by the raised versions. A Word, Excel, PowerPoint or HTML file that ran out of memory says `file.memory` and not `docx.invalid`, `xlsx.invalid`, `pptx.invalid` or `html.invalid` (fault E8), so a run with a higher `--page-memory-mb` reads it. Three kinds of PDF page no longer stop their file or fail (fault E15). `READING_VERSIONS["pdf"]` is not raised for them, so a PDF that was stopped by one is read again only by `--fresh`, or when group 2 raises the version.
- **A killed run.** The next run takes over the files that a killed run finished, also in a first index and for new and changed files (fault E4): it reports them as `reused`. No format changes, and no file is read again by this. A `manifest.json` that is removed by hand, with `.ragnaroq/files/` left in place, no longer makes every file be read again: `--fresh` does.
- **Answer keys.** `references/signs/` holds five files with hand-written answer keys for these readings, made by `references/make_signs_folder.py`: `ragnaroq evaluate references/signs` scores all five `ok`, and none of them under the code of 0.7.0 or of 0.7.1. They are not in `references/demo/`, because tests count the files of that folder and compare them with what 0.4.1 read.
- **Measured.** The reader of a Word file of 20,000 paragraphs and of a deck of 500 slides takes the time that it took in 0.7.1, within what two runs differ by (0.90 to 1.24 s against 0.89 to 1.47 s, and 0.40 s against 0.39 to 0.54 s). An upgrade was measured for the release: a folder of 110 files that 0.7.1 had indexed, the 105 of the measurement of 0.7.1 and the five of `references/signs`. The first run of 0.7.2 read its 79 Word, HTML, Markdown, PowerPoint and Excel files again and reused the other 29, in 3 seconds on 4 CPUs; `changes.json` listed 972 chunks, none added or removed, and 6 differed; one Word file went from `review` to `ok` and one deck from `ok` to `review`; the run after it read nothing; and the code of 0.7.1 would read the 79 files again. Two files that had failed under 0.7.1 over a picture link that names a folder were read by the first run of 0.7.2.

Faults E5, E6 and E7 change chunks, so they raise `CHUNKING_VERSION` and belong with the next release that cuts again. Hold them for it, each with its test, so that a folder is cut again once and not three times.

### 2. Close the layout work properly

The aim is one more gate that means something, and headings that Phase 4 can stand on.

1. **Study the spent sets.** Both layout held-out sets are development data now and may be opened. Sort the 33 headings that were missed and the 36 lines wrongly called headings on set 2 by cause. Say so in `references/layout/README.md` first, as was done for the names sets.
2. **Look for a source of headings that is not a guess.** Many PDFs carry an outline (bookmarks) or structure tags that name their headings. The code reads neither today: a search of `src/` finds no use of the outline or of `StructTreeRoot`. Where a file has one, it is the file's own statement, like its title in `properties.py`, and it costs nothing at run time. Measure on the open PDFs how many have one before deciding.
3. **Make three new sets, with the outside writer, kept outside the tree** (O2, O4):
   - a validation set of real pages, 40 or more, from kinds of documents that are in no existing set. It may be scored at will; nobody reads its pages while making rules;
   - held-out set 3, sized so that the goal can be decided (plan E1): for a goal of 95% of headings, several hundred headings, not 191;
   - a furniture set of whole documents, ten or more of 10 to 40 pages, with their headers, footers and page numbers labelled, so that "furniture left out" and "body lines left out" are measured where the rule can act.
4. **Report every score with its interval** (plan E1), in `layouteval.py` and in the report.
5. **Tune against the validation set, freeze, and run the gate once**, under the rule of O1. Release the commit that was scored.
6. **Batch the re-read.** Every change here raises `READING_VERSIONS["pdf"]`, and each raise makes every user read every PDF again with OCR. Ship the heading fixes together with whatever of the second part of Phase 2 is ready (R1 needs only its port), in one release.

### 3. Phase 3, the folder that changes, with three additions

The plan's order is right. Keep it. B2 (splitting `folder.py`), which had to come first because every package here grows that file, is done.

| Order | Package | What | Why it matters in production |
| --- | --- | --- | --- |
| 1 | D6 | Export `index`, `IndexReport` and `FolderError`; correct the package docstring; `py.typed`; `convert()` for every format | Done after 0.7.2. For the changelog: `convert()` read PDFs only and raised `ConversionError` for every other file; it now reads every format, in a worker with the limits of the command, and `write()` saves the pictures. Bytes with no name that are of no format get another message, which asks for `filename`. Nothing that is written changes, and no version was raised |
| 2 | D3 | An `[index]` table in `ragnaroq.toml`; the settings recorded in the manifest; the run names the setting that changed | Done after 0.7.2. Every option had to be repeated on every command line, and one forgotten switch read a format again or took the names off the chunks. For the changelog: `[index]` with its nine keys (`exclude`, the tenth, came with D5), and `--no-trust-native`, `--no-semantic` and `--no-embed`; the line on each changed setting, in a run, in `--dry-run` and as `changed_settings` from Python; the settings in `ragnaroq status`; the note on a pattern that matches no file, which a run gives with `--quiet` too; paths compared in NFC, in `ragnaroq.toml` and in the filter `path` of a search. No version was raised, and no file is read or cut again. **Going back:** the manifest gains the key `settings`, and 0.7.2 and older refuse a manifest with a key that they do not know. Their search, status and server stop with an error on a folder that this version indexed, until their own `ragnaroq index` has run, which reads every file again and lists every chunk as added. They also refuse a `ragnaroq.toml` that holds `[index]`. So upgrade a server together with the runs that index its folder |
| 3 | D5 | `--exclude GLOB`, `--state-dir DIR` | Done after 0.7.2. A folder that is read-only or on a share could not be indexed. For the changelog: `--exclude` and `exclude` in `[index]`, with the reason `excluded`; `--state-dir` on `index`, `status`, `search` and `serve`, and `state_dir=` in Python; the new `folder.json` in such a place; the key `state_dir` in the JSON of `ragnaroq status`; the message that names `--state-dir` when a folder cannot be written to. No version was raised, and no file is read or cut again. **One choice differs from the plan:** `--exclude` adds to the list in `[index]` and does not replace it, so that a pattern typed once does not bring back the files that the list leaves out. **One thing that could break a script:** `--exclude` was accepted as short for `--exclude-script` until now; `index` reads it as the new option. **Going back:** 0.7.2 has no `--state-dir`, and refuses a `ragnaroq.toml` with `[index]` |
| 4 | D1 | Reuse a reading by content: moves and copies; `moved` in `changes.json` | A renamed file is a removal and an addition today: read again and embedded again |
| 5 | D2 | Copies in search | |
| 6 | D7 | Measure a folder of 20,000 files | The published indexing times stop at 200 files |
| New | D8 | A third action for the planner, `judge`: when only a rule version changed, load the stored `document.json`, run `policy.decide`, write, cut. It needs the rule versions out of the reading key and into a judging key of their own | Done after 0.7.2. A change of a validator now costs seconds, not the OCR of the folder (point 6 of Part 2). For the changelog: a file whose trust rules changed is judged again from its stored `document.json`, and gives what a fresh reading would; a run says `judged again`, `--dry-run` says `judged` and its JSON has the new count `judged`; `changes.json` lists such a file only when its status or its chunks say something else. **It goes further than the plan:** the settings of the rules (all fields of `Policy`) are in the judging key too, so `--trust-native` and `--same-letters` judge again where they read again until now, and a new rule may bring a setting of its own without a reading. **With the third reader** a scan is read all the same when the new rules leave it a line that it has not seen. **Upgrade:** no version was raised. The reading keys do not move, so an index of 0.7.2 is reused whole; one made with `--trust-native` or `--same-letters` has those files judged once, not read, and listed in `changed`, as long as the first run has the same switch, and read again without it. **Going back:** an entry gains the key `judging` when its rules are not those of 0.7 with their defaults, which 0.7.2 refuses as it does the key `settings` of D3 |
| New | D9 | A way for a store to see that it missed a run: a number in `changes.json` that rises by one each run, with the number it follows | Each run overwrites `changes.json`. A vector database that misses one cannot know, and must then be reset |
| New | D10 | A way to record a person's verdict on a flagged line, in a file as `[confirm]` does for names, keyed by the content and the line | Exit `2` is the normal state of any folder with scans or PDF tables, and nothing can ever close a flag. The review screen of 0.5 needs this store anyway; the file can come first |

### 4. Data and measurement, beside the rest

Started now, because each takes weeks of a person's time and blocks a phase.

| Set | Blocks | Plan |
| --- | --- | --- |
| Chunking held-out set 2: 8 or more new public documents, 100 or more questions | Any Phase 4 commit | P0.1 |
| Names held-out set C | M5, and with it every cleanup of group D and faults E12 and E13 | P0.1 |
| Retrieval held-out set 2: 150 or more paraphrased questions | The Phase 5 gate | P0.1 |
| About 50 pages of real scans, checked by a person | A1: fewer wrong accepted lines on scans | E3 |
| A Devanagari set; a tables set | I1; T3 | E5 |

**Raise the priority of A1.** On the held-out OCR scans, 12.5% of the accepted lines are wrong (11.3% with the third reader), and 6 lines on a number, a date or a negation. That is on synthetic scans; real paper is unmeasured. For a tool whose promise is the verdict, this is the weakest published number, and it rests on a set that does not exist yet. Plan E3 should start with the outside sets, not after Phase 3.

### 5. Health, in small pieces beside the rest

| Order | Package | What |
| --- | --- | --- |
| 1 | H6, with B10 | Four workers in CI, timing tests alone: the 60-minute job becomes about 15 |
| 2 | H1 | macOS and Python 3.13 in CI. The suite passes on 3.13 on Linux here |
| 3 | H4 | A seeded fuzz test of every reader: whatever the bytes, a reader returns a document or raises `ReaderRefused` or `ReaderUnavailable`. It would have caught E3, E8 and E11 |
| 4 | H5 | Measure coverage first; set the gate after |
| 5 | H2 | `pip-audit`; allow pypdf 7 |
| 6 | H3 | `mypy`, starting with `model.py`, `config.py` and the keys of `folder.py` |
| 7 | H7 | What the sdist carries |

### 6. Later phases

No change to their order. Two conditions before Phase 4 (0.8.0) opens: the chunking set 2 and names set C exist, and group 2 has passed its gate or the owner has decided in writing to build on the headings as they are. Phase 4 should also take faults E5, E6, E7 and E14 with it, since it cuts every folder again anyway.

### In one list

1. Decide O1 to O5.
2. Name the outside writer and start the five sets of group 4.
3. Point releases: faults E1 and E2 are released in 0.7.1, and faults E22, E20, E3, E4, E8, E9, E15 and E16 in 0.7.2, with part of the cleanup of group A. Left of group A and B: A2, A3, A5, A9, B3 and B4. E21 waits with E5, E6 and E7 for the release that cuts again.
4. `folder.py` is split and CI runs on four workers, both after 0.7.2. Left: macOS and 3.13 in CI, and the fuzz test.
5. Layout: study the spent sets, try the outline, build the validation, held-out and furniture sets, report intervals.
6. Phase 3: D6, D3, D5 and D8 are done after 0.7.2. Then D9, D1, D2, D7, D10.
7. Layout gate 3, under the new rule, in one release with what is ready of the second part of Phase 2.
8. Phase 4, when its sets exist.
