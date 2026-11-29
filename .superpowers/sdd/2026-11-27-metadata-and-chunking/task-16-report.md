# Task 16 report: the folder: keys, re-chunking, 0.3 upgrade, folder files

## What was built, and where

- `src/ragnaroq/config.py`: `Config.folder_reading_sha256()` (the reading key without `chunk_chars`); `reading_sha256()` returns the same value as before (shared private `_reading`), so `evaluate`'s stored readings stay valid.
- `src/ragnaroq/semantic/folder.py` (new): `CatalogueEntry`, `Link` (`from_` with alias `from`), `GlossaryEntry`, `FolderMetadata`, `PlanEntry`, `folder_metadata`, `plan_entries`, `plan_markdown`. Links come from dict lookups (paths, base names, normalised references in titles), so time is linear.
- `src/ragnaroq/folder.py`:
  - `MANIFEST_VERSION = "0.4.0"`; 0.3.0 manifests are accepted (`READABLE_MANIFESTS`).
  - `FileEntry.chunking`, `FileEntry.strategy`.
  - `_settings` has no `"ragnaroq"` and holds `config.folder_reading_sha256()`; `_hash` adds `reading_version`; `_hash_0_3` (the 0.3 formula, with `"ragnaroq": "0.3.0"` and `reading_sha256()`); `_chunking_key`.
  - `_carry` takes `legacy` (the 0.3 key, computed only for a 0.3 entry, i.e. `chunking == ""`, whose format has reading version "1": pdf, xlsx, csv) and returns the entry with this run's reading key.
  - `_rechunk` (copy `document.json` and `images/` into a private folder, load, `structure.levels`, `write(..., override=, path=)`, `mentions.json`, `_install`), `_copy_down`, `_load_outputs`.
  - `_load_overrides`: `ragnaroq.toml` opened from the root descriptor (`O_NOFOLLOW`, regular file only, 1 MiB cap, UTF-8), `OverrideError` becomes `FolderError("ragnaroq.toml: line N: ...")`; read before `.ragnaroq` is created. `ragnaroq.toml` is skipped as "unsupported". `chunk_chars` is passed to `overrides.load` (R12).
  - Each file is made with `overrides.match(...)`, and the override's key is in its chunking key.
  - `mentions.json` in every per-file folder (failed files too).
  - `_write_folder_files`: `metadata.json`, `chunking-plan.json`, `chunking-plan.md`, written after `chunks.jsonl` and `changes.json`, before `manifest.json`.
  - `compare` also looks at `chunking`.
- `tests/test_folder.py`: new tests; `tests/fixtures/index_0_3/`: the 0.3 fixture (104 KB).

## Design decisions, with reasons

- A carried entry is re-chunked only if its chunking key differs; a 0.3 entry has `""`, so every 0.3 entry is, failed ones too (so every per-file folder gains `metadata.json` and `mentions.json`).
- Rechunk failure (any `Exception` from `_rechunk` or from reading the metadata back) means the file goes through `process` (read again). `_install` is the same copy-then-rename as the other installs, and the manifest is written last.
- A symlinked `ragnaroq.toml` is refused with a `FolderError` that says so (not ignored): ignoring it would silently chunk with other rules than the user meant. The same for a directory, a non-UTF-8 file or a bad override. `.ragnaroq` is not created in that case.
- Per-file `metadata.json` keeps `files: []`: the mentions that match a file are known only with the whole folder, so they are made at the end of each run, into the master file's documents. A `files` entry's `value` is the target path when the name matches exactly one file, else `""`.
- A mention links to every other document whose path or base name equals it (a base name held by two files links to both). A document never links to itself. Identical (from, to, text, line_ids) links are made once.
- "Numbered instrument" is: `notification|circular|order <n>/<yy>` and `<name> act, <year>`; a unit (`section 3`) or a web address never links. The title's references come from `find.references(title.text)`.
- Catalogue: `title` is the title's text (its `value` is `""` by design), `kind` its kind; `""` for failed or skipped files; `status` is the manifest status.
- `chunking-plan.md`'s table lists the strategies in use, in the order of `rules.STRATEGIES`.
- The link/glossary timing test turns the garbage collector off: with 120,000 links alive, a collection costs more than the loops (measured 0.21 s to 0.94 s without it, ratio 4.4; with it 6.5).
- `write()` is now called with `path=found.path`, and `override`, from `_make`; `_fail_output` also writes `mentions.json`.

## Tests changed

- `test_index_writes_the_folder_layout`: manifest schema 0.4.0 (was 0.3.0).
- `test_every_option_that_changes_output_changes_the_settings_hash`: `chunk_chars` no longer changes the reading key (now asserted equal).
- `test_the_manifest_is_written_last_...`: the write order now holds `metadata.json`, `chunking-plan.json`, `chunking-plan.md` before `manifest.json`.

## Tests added (all in `tests/test_folder.py`)

a_run_writes_the_master_metadata_and_the_plan; changing_chunk_chars_rechunks_without_reading_again; an_override_rechunks_only_the_files_it_matches; an_override_that_sets_max_chars_...; the_run_passes_chunk_chars_to_the_overrides (R12); a_bad_ragnaroq_toml_stops_the_run_with_its_line (also CLI exit 1, non-UTF-8); a_symlinked_ragnaroq_toml_is_refused; the_chunking_key_holds_...; the_reading_key_leaves_out_...; the_0_3_formula_is_the_one_0_3_used (runs the real v0.3.0 source from `git archive`, skips if the tag is missing); a_0_3_index_keeps_its_pdf_readings (PDF not read, docx read once, every folder has metadata.json and mentions.json, second run changes nothing); a_carried_0_3_pdf_gains_heading_levels_from_its_font_sizes (20 pt is level 1, 14 pt level 2); a_rechunk_that_fails_falls_back_to_reading_the_file_again (invalid JSON, `[]`, missing file); a_rechunk_is_installed_whole_or_not_at_all; rechunk_returns_the_entry_with_its_new_chunking; links_and_glossary; a_mention_links_by_path_or_base_name_and_only_to_files_the_index_holds; a_numbered_instrument_links_only_to_a_document_whose_title_holds_it; folder_metadata_makes_links_glossary_and_catalogue_from_lookups; plan_entries_and_markdown; links_and_glossary_take_linear_time (500 vs 2,000 files, 80 mentions each, ratio at most 5); two_runs_give_identical_folder_files (two folders, a carrying run, a `fresh` run, and back after a chunk_chars change).

The 0.3 fixture was made by the real 0.3.0 `folder.index` (a git worktree of the tag, `PYTHONPATH` set to its `src`). Its manifest's settings hashes depend on the installed reader versions, so the test rewrites them with the 0.3 formula written out in the test (and the formula test checks `_hash_0_3` against the real 0.3 code).

## RED (before any implementation; 24 failed, the rest of the file passed)

Reasons seen: `ModuleNotFoundError: No module named 'ragnaroq.semantic.folder'`; `AttributeError: module 'ragnaroq.folder' has no attribute '_chunking_key'` and `'_hash_0_3'`; `'Config' object has no attribute 'folder_reading_sha256'`; `'FileEntry' object has no attribute 'chunking'` / `'strategy'`; `assert '0.3.0' == '0.4.0'`; `assert 2 == 0` (chunk_chars change read two files again); `Failed: DID NOT RAISE FolderError` (bad toml, symlinked toml, min_chars with chunk_chars 800); `FileNotFoundError: .../.ragnaroq/metadata.json` (links, determinism).

```
FAILED tests/test_folder.py::test_index_writes_the_folder_layout - AssertionE...
FAILED tests/test_folder.py::test_every_option_that_changes_output_changes_the_settings_hash
FAILED tests/test_folder.py::test_a_run_writes_the_master_metadata_and_the_plan
FAILED tests/test_folder.py::test_changing_chunk_chars_rechunks_without_reading_again
FAILED tests/test_folder.py::test_an_override_rechunks_only_the_files_it_matches
FAILED tests/test_folder.py::test_an_override_that_sets_max_chars_changes_only_its_files_chunks
FAILED tests/test_folder.py::test_the_run_passes_chunk_chars_to_the_overrides
FAILED tests/test_folder.py::test_a_bad_ragnaroq_toml_stops_the_run_with_its_line
FAILED tests/test_folder.py::test_a_symlinked_ragnaroq_toml_is_refused - Fail...
FAILED tests/test_folder.py::test_the_chunking_key_holds_chunk_chars_the_override_and_the_version
FAILED tests/test_folder.py::test_the_reading_key_leaves_out_chunk_chars_and_the_version_and_holds_the_reading_version
FAILED tests/test_folder.py::test_the_0_3_formula_is_the_one_0_3_used - Attri...
FAILED tests/test_folder.py::test_a_0_3_index_keeps_its_pdf_readings - Attrib...
FAILED tests/test_folder.py::test_a_carried_0_3_pdf_gains_heading_levels_from_its_font_sizes
FAILED tests/test_folder.py::test_a_rechunk_that_fails_falls_back_to_reading_the_file_again
FAILED tests/test_folder.py::test_a_rechunk_is_installed_whole_or_not_at_all
FAILED tests/test_folder.py::test_rechunk_returns_the_entry_with_its_new_chunking
FAILED tests/test_folder.py::test_links_and_glossary - FileNotFoundError: [Er...
FAILED tests/test_folder.py::test_a_mention_links_by_path_or_base_name_and_only_to_files_the_index_holds
FAILED tests/test_folder.py::test_a_numbered_instrument_links_only_to_a_document_whose_title_holds_it
FAILED tests/test_folder.py::test_folder_metadata_makes_links_glossary_and_catalogue_from_lookups
FAILED tests/test_folder.py::test_plan_entries_and_markdown - ModuleNotFoundE...
FAILED tests/test_folder.py::test_links_and_glossary_take_linear_time - Modul...
FAILED tests/test_folder.py::test_two_runs_give_identical_folder_files - File...
```

## GREEN

`tests/test_folder.py` alone: `92 passed, 1 skipped in 100s` (the skip is an existing one). Full suite, once, after the last edit of the code:

```
user	3m23.949s
```

(`1304 passed, 9 skipped in 260.47s (0:04:20)`; the skips need Tesseract or other things absent here.) After that run only `ruff format` ran over the touched files (no change to behaviour). `ruff check .`: `All checks passed!`. `ruff format --check src/ragnaroq/folder.py src/ragnaroq/config.py src/ragnaroq/semantic/folder.py tests/test_folder.py`: `4 files already formatted`.

## Known limits

- A symlinked `ragnaroq.toml` is refused, not followed, even when it points inside the folder (the walk resolves such links for documents; settings are stricter).
- Per-file `metadata.json` never has `files`; only the master file's documents do.
- A base name held by several files makes a link to each; there is no tie-break by directory.
- Mentions match case-sensitively and only a name written as the file's path from the root or its base name (`./x.md` or a path relative to the mentioning file is not matched).
- Instrument links need the title's own text to hold the reference; a title that names an Act without its year is not matched. Acts count as numbered instruments (spec lists them).
- `chunking-plan.md` lists only strategies in use in its table.
- A failed file that is carried and whose chunk size changes is rewritten too (its folder is rebuilt from its refused document); this costs little but is not needed.
- The rechunk fallback catches any `Exception`; an out-of-disk failure also in the read-again path still fails that file the way `_make` always did, but `_fail_output`'s own `write` (unchanged) is not guarded.
- `_load_outputs` parses every file's `metadata.json` each run (the master file needs them): memory grows with the folder's metadata (lists are capped at 1,000 per field).
- The 0.3 fixture's manifest hashes are rewritten at test time; a future change of the 0.3 formula constants is guarded only by the git-tag test, which skips without the tag.
- Not done here (Task 18): CHANGELOG, README, docs, `schemas/` for the master file, `__version__`.

## Fix round 1

Three findings; 1 and 3 are the same defect (3 is the verdict that follows from 1).

### 1 and 3. An interrupted re-chunk costs a re-read of every file it had already re-chunked

- Cause: `_rechunk` installs a file's folder (new `chunks.jsonl`, new `entry.json`) before the manifest is written. On the next run `_carry` compared the folder's chunk ids with the old manifest's `chunk_ids` and the `entry.json` settings with the old settings, so an installed file matched neither and went through `process` (a read; for a PDF the full OCR read, and for a 0.3 upgrade a PDF read that must not happen).
- Change (`src/ragnaroq/folder.py`, `_carry`): the folder is also accepted when its `entry.json` agrees with its own chunks (same path, bytes, file id and status; its settings are one of the accepted reading keys; its `chunk_ids` equal the ids in its `chunks.jsonl`). The entry carried is then the folder's own, with this run's reading key, and the run loop re-chunks it again if its chunking key differs from this run's (so a second change of `chunk_chars` after an interruption also reads nothing).
- Tests: `test_an_interrupted_rechunk_costs_no_reading_on_the_next_run` (index at 1200, run at 600 interrupted after the second file is installed, next run reads 0 files, chunks match the manifest, `tmp/` gone) and `test_an_interrupted_0_3_upgrade_reads_no_pdf_on_the_next_run` (0.3 fixture, interrupted after `circular.pdf`; next run reads neither PDF).
- RED: first test `reads.paths == ['essay.md', 'manual.md']` vs `[]`; second `'circular.pdf' not in ['broken.pdf', 'circular.pdf', 'memo.docx']` failed. GREEN: both pass. The reviewer's h_int2.py now prints `interrupted; reads []` and `next run reads []`.
- Reviewer's finding 3 verdict (interrupted run leaves a consistent index the next run completes) is met by the same change.

### 2. Links quadratic in a base name held by many files

- Cause: a mention equal to a base name linked to every file with that base name, with no cap (`DOC_LIST_LIMIT` applied to `files` only).
- Change (`src/ragnaroq/semantic/folder.py`): a mention links to at most `LINK_TARGET_LIMIT = 5` targets, chosen nearest first (longest shared directory prefix with the mentioning file, then path; `heapq.nsmallest`). A document with a capped mention gets a `metadata.link-limit` review flag (in the master file only), once. A name held by two to five files still links to all of them; `value` is `""` whenever more than one file matches.
- Test: `test_a_name_held_by_many_files_makes_a_bounded_number_of_links` (40 packages each with README.md mentioning README.md: at most 5 links per source, at most 200 links, all 40 documents flagged).
- RED: `max(per_source.values()) = 39`, not at most 5. GREEN: passes. Reviewer's h_quad.py: N=250 metadata.json 0.8 MB (was 11.6), carried run 0.2 s (was 0.6); N=1000 3.1 MB (was 180.6), carried run 1.5 s (was 9.9).

### Full suite and lint (after the last edit)

```
1307 passed, 9 skipped in 256.53s (0:04:16)
ruff check .  -> All checks passed!
ruff format --check src/ragnaroq/folder.py src/ragnaroq/semantic/folder.py tests/test_folder.py -> 3 files already formatted
```

### Known limits (this round)

- A carried run is still slightly super-linear for a name held by very many files: choosing the nearest 5 scans every holder of the name for each mention (about 1.5 s for 1,000 READMEs against 0.2 s for 250). The output is linear.
- When a name is capped, which 5 files are linked depends on directory nearness; others get no link, only the flag.
- `_carry` now trusts a folder's `entry.json` when it agrees with its own `chunks.jsonl` and bytes, even if it differs from the old manifest; a folder altered by hand in that consistent way is carried.
- All limits listed above for Task 16 that this round did not touch still stand, except "A base name held by several files makes a link to each; there is no tie-break by directory", which is now the cap of 5 nearest.

## Fix round 2

Findings 1, 2, 3, 5, 6, 8 are two defects (links not bounded in work, instrument links uncapped); 4 and 7 are one defect.

### 1 and 6. Instrument links uncapped (D*(D-1) links)
- Cause: a numbered-instrument reference linked to every document whose title held the same reference, with no cap and no flag. `_title_references` also did `path not in list` per title (quadratic for one shared title).
- Change (`src/ragnaroq/semantic/folder.py`): instrument references use the same bounded lookup as names (at most `LINK_TARGET_LIMIT` nearest targets, `metadata.link-limit` flag when more match; the flag message now says "names or references"). `_title_references` collects values in a set per document.
- Test: `test_instrument_links_for_many_documents_with_one_title_are_bounded` (60 documents titled alike, each citing the instrument: at most 5 links per source, all flagged). RED: links per source 59. GREEN: passes.
- Reviewer's q2.py 1000 ref: 10,000 links, metadata.json 4.4 MB (was 1,998,000 links, 381.5 MB), carried run 0.7 s (was 17.5 s).

### 2 and 5. Cap bounded the output, not the work
- Cause: for each mention, the whole holder set was copied and `_nearness` was evaluated on each holder (N*N calls).
- Change: `_Holders` (new, same file) keeps a name's (or reference's) paths sorted and indexed under each directory prefix. `nearest(source, 5)` walks from the source's directory up to the root, taking paths in order and skipping those already seen at a deeper level, and stops at 5: work per mention is about 5 times the path depth. A name with 5 or fewer other holders is sorted directly. The output (which 5, their order) is unchanged.
- Tests: `test_nearest_links_do_not_scan_every_holder_of_a_name` (1,500 READMEs: `_nearness` calls at most 10 per file; RED 2,248,500 calls) and `test_the_nearest_five_are_the_same_as_sorting_every_holder` (random layout against sorting every holder; RED ImportError before `_Holders` existed, GREEN passes).
- q2.py 2000 readme: carried run 1.3 s (was 4.6 s), metadata.json 6.2 MB (10,000 links, linear in files).

### 4 and 7. A folder an interrupted run installed was kept when settings went back
- Cause: `_carry` took the old entry whenever the chunk ids and reading key matched, without comparing `stored.chunking` with `old.chunking`. When ids were equal but the chunking key differed (the interrupted run's), the old entry (this run's key) was carried over output built with the other parameters.
- Change (`src/ragnaroq/folder.py`, `_carry`): the first branch also needs `stored.chunking == old.chunking`; otherwise the stored branch applies, the entry keeps the folder's chunking key, and the run loop re-chunks it (no read).
- Test: `test_a_stale_interrupted_folder_is_not_kept_when_the_settings_go_back` (deck.pptx at 1200, run at 500 interrupted after install, run at 1200: 0 reads, metadata.json, chunking-plan.json and chunks.jsonl byte-equal to the first run; all entries carry the 1200 key). RED: `metadata.json` differed. GREEN: passes.

### Finding 8 (time linear for 500 vs 2,000 files)
Both super-linear cases are fixed as above; ordinary files were already linear.

### Full suite and lint (after the last edit)
```
1311 passed, 9 skipped in 294.25s (0:04:54)
ruff check .  -> All checks passed!
ruff format --check src/ragnaroq/folder.py src/ragnaroq/semantic/folder.py tests/test_folder.py -> 3 files already formatted
```

### Known limits (this round)
- Which 5 targets a capped name or instrument gets depends on directory nearness; the rest get only the flag.
- `_load_outputs` and the master file still read and write every document each run; a carried run at 2,000 files costs about 1.3 s, linear.
- The index under each directory prefix costs memory proportional to holders times path depth, built only for a name held by more than 6 files.
- Limits of earlier rounds not touched here still stand; the "scans every holder" limit of round 1 is removed.
