# A reading key for each format

Status: design for package D4 of the [audit's plan of action](../plans/2026-12-10-audit-plan-of-action.md), which ships in 0.6.2. The plan decided what the package does. This file decides how. Choices the plan left open are marked **(call)**.

## Intent

A file is read again when its reading key changes. Today nearly every setting is in the key of every format, so a setting that only PDFs use marks Word files as changed, and a setting that only Excel uses sends every PDF through OCR again. After D4 a key holds what the reading of that format uses, and nothing else.

0.7.0 depends on this. It changes rules that concern only PDFs, and must read only PDFs again.

## What must not happen

- An upgrade from 0.6.1 reads a file again, lists a file or a chunk in `changes.json`, or sends a file to the names model, because its key is written another way.
- A new setting that nobody placed is left out of every key, so a change of it goes unseen.
- `ragnaroq evaluate` reads its references again because of D4.

## What each key holds

`_body(settings, fmt)` in `src/ragnaroq/folder.py` returns the object whose JSON is hashed, so that a test can compare it with literal values. Each row below is one entry of that object.

| Entry | Holds | Formats |
| --- | --- | --- |
| `format`, `reader`, `reading_version` | as today | all |
| `every` | each field of `Config` and `Policy` that no other row names: today `max_bytes` and `exclude_scripts` | all |
| `pdf` | `dpi`, `max_pages`, `min_native_chars`, `blank_dark_fraction`, `native_crosscheck_engines`, `low_res_source_dpi`, `low_res_render_dpi`, `max_page_chars`, `page_timeout_seconds`, `page_memory_mb`; the policy's `accept_native_without_crosscheck`; the version of the rules for text layers | pdf |
| `files` | `max_depth`, `max_cells`, `max_unzipped_bytes`, `max_zip_entries`, `max_image_bytes`, `max_figure_ocr_lines`; the version of the rules for exact text | all but pdf |
| `images` | `languages`, `max_render_pixels` | pdf, docx, xlsx, pptx, html, md |
| `ocr` | the OCR engines' identities; the policy's `min_similarity`, `same_letters`, `accept_single_ocr_reading`; the version of the rules for text read from images. `null` with no engine | the same as `images` |
| `third` | the third reader's identity; the policy's `third_reader_letter_ratio`, `third_reader_neighbour_words`; the version of its rules. `null` with no third reader | pdf |
| `describe` | the image describer's identity, or `null` | docx, xlsx, pptx, html, md |

- **(call)** The limits in `files` leave the PDF key. The plan does not name them, but no code that reads a PDF uses one (`Config._reading` says so already), and `--max-cells` would otherwise still send every PDF through OCR.
- **(call)** `ocr` and `third` are `null` when there is no engine or no third reader. Their rules then decide nothing, so a later change to them should read nothing again.
- In no reading key, as today: `chunk_chars` (it is in the chunking key), `file_timeout_seconds`, `isolate_pages`, `names`, the settings in `third_reader`. The new fields of this release that join them: `jobs` and `ocr_timeout_seconds`. `min_render_dpi`, also new, goes into `pdf`.

The versions of the rules are a constant in `src/ragnaroq/config.py`, not fields of `Policy`, so no hash of a policy moves:

```python
RULE_VERSIONS = {"text layer": "0.6", "image": "0.6", "third reader": "0.6", "exact": "0.6"}
```

A release that changes a rule raises the versions of the parts the rule belongs to, and `Policy.version` with any of them. A check in `validators.DEFAULT` runs on every line, so it belongs to every part. A check in `validators.READING` belongs to `image`. `Policy.version` is recorded in each `document.json` as `engine.policy_version` and enters no reading key. In 0.6.2 it stays `0.6`.

`Config._reading`, and so `reading_sha256()` and `folder_reading_sha256()`, still hash exactly the fields they hash in 0.6.1: the three new fields join its ignore list. The cache of `evaluate` and the names key of `convert --semantic` rest on them.

## The keys 0.6.1 stored

`_key_0_6_1(...)` makes the key 0.6.1 made of this run's settings for a format. It is written out with 0.6.1's own field names and its policy version, so later releases cannot change it by accident. It returns `""`, which matches nothing, for a format one of whose rule versions is no longer `0.6`: such a reading is out of date, whatever its key.

In each run the 0.6.1 key counts as the new key in four places:

1. **Carrying a file over.** `_carry` takes the set of keys it accepts (the new one, 0.6.1's, and 0.3's as today). A file carried under an old key gets the new key in its `entry.json` before the manifest is written. If that write fails, the run goes on: the old key is still accepted next time.
2. **Counting time-outs.** `attempts` goes on counting when the last run's entry has the 0.6.1 key.
3. **`compare`.** It gets the 0.6.1 key of each file, and treats it as equal to the new one. Everything else in the entry is still compared.
4. **Names.** When an entry's `names` is the stamp 0.6.1's key gives with today's reader and tables, the entry gets the new stamp and nothing else happens: `metadata.json` was made from the same answer. When a `names.json` has to be used again and its key was made from the 0.6.1 key, it counts under the new key. The upgrade writes it under the new key too, before the entry: left under the old one, the answer would count only until an option changed that the old key held and the new one does not. Both are done in `folder.py`; `semantic/stage.py` does not change.

A 0.3 entry is recognised as before: `_hash_0_3` is built on the 0.6.1 form.

## When a run is killed

The writes of an upgrade, in order: `entry.json` of each carried file (its new key, then its new names stamp), the folder's files, and `manifest.json` last. A kill leaves some `entry.json` files with the new key and the manifest with the old one. `_carry` already accepts an `entry.json` that a killed run wrote, when its key is one of the accepted keys and its chunk ids are those in its folder. So the next run carries every file, and `compare`, which reads the old manifest, lists nothing.

## Tests

In `tests/test_folder_keys.py`, a new file (**(call)**: `tests/test_folder.py` has 2,400 lines):

- `test_the_default_keys_are_pinned`: `_body` for each of the nine formats, as literal values, for `Config()` with no engine, third reader or describer, and the reader's name fixed.
- `test_each_part_enters_only_the_keys_that_use_it`: one changed field of each row, a fake engine, a fake third reader and a fake describer change the keys of the row's formats and no other.
- `test_an_unplaced_field_enters_every_key`: a subclass of `Config` and one of `Policy` with one more field each.
- The tables of that test name every field of `Config` and `Policy`, and a test fails when one is missing, so a new setting is placed when it is added: `jobs` and `ocr_timeout_seconds` in no key, `min_render_dpi` in the PDF key only.
- `test_the_0_6_1_key_is_the_one_0_6_1_made`: the stored keys of a folder that 0.6.1 indexed, and the keys 0.6.1 gave every format under four settings. 0.6.1 itself wrote both (`tests/fixtures/make_index_0_6_1.sh`), so the test needs no old source.
- `test_a_raised_rule_version_ends_the_0_6_1_key_of_its_formats_only`.
- `test_trust_native_lists_only_pdfs`.
- `test_an_upgrade_lists_no_file_as_changed`: over the 0.6.1 fixture with a namer and a file that failed with a rule in `TRANSIENT`. Only that file is read, `changes.json` is empty, the model is not asked.
- `test_the_run_after_an_upgrade_reads_nothing`, and rewrites no `entry.json`.
- `test_an_upgrade_killed_before_the_manifest_goes_on`.
- `test_a_time_out_counted_by_0_6_1_goes_on_counting`.

## Upgrade

Nothing is read again, listed or named again. The first run writes each file's `entry.json` once.
