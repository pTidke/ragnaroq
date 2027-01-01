# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

RAGnaroq turns a folder of PDF, Office, HTML, Markdown, JSON, XML and CSV files into chunks for search. Every line keeps its place in its file and gets a verdict from fixed rules. It also searches an indexed folder and serves it over MCP. It is retrieval only: it never writes an answer.

## Closed data: do not open it

A held-out set judges a release once, after the rules are frozen. No command, script or sub-agent may open, copy, list or index these, outside a release gate that names them:

- `references/retrieval/heldout.questions.jsonl`
- The held-out OCR scans: `fw9.pdf`, `f941.pdf`, `f1040sc.pdf`, `p596.pdf` and `i1040gi.pdf`, and whatever `references/README.md` builds from them under `held-out/`. They are not in the repository. Do not download or rebuild them.
- `references/layout/heldout/` and `references/layout/heldout-2/`: the held-out pages of the layout set. They hold their own labels, scripts and sources, and all of them show the pages.
- Any held-out set added later. Name its path here and leave it out in `MANIFEST.in`, so that the source archive on PyPI does not carry it: `tests/test_sdist.py` compares the two.

The first and the third are in the repository today, and a search of the whole repository opens them. Leave them out: `rg PATTERN -g '!heldout.questions.jsonl' -g '!**/layout/heldout*/**' .` Give this list to every sub-agent you start. Running the test suite is fine: the tests that read these files only count and compare them with each other.

The audit of 10 December 2026 opened these. They are development data now, and no score on them may be called held-out:

- `references/chunking/public/` and `references/chunking/public.questions.jsonl`
- `references/names/heldout-a/`, `references/names/heldout-b/` and their `.labels.jsonl` files

## Commands

```bash
python3 -m venv .venv && . .venv/bin/activate     # Python 3.12 or newer
pip install -e ".[test,serve]" numpy              # what CI installs

ruff check .
python -m pytest                                  # the full suite, 25 to 35 minutes
python -m pytest tests/test_folder.py             # one file
python -m pytest tests/test_folder.py -k timeout  # the tests of a file that match a word
```

- Faster, as CI does it, in about 11 minutes on 4 CPUs: `python -m pytest -n 4 --dist worksteal -m "not timing"`, then `python -m pytest -m timing`.
- CI fails when the tests run less than 94% of the code, on Ubuntu with Python 3.14. `--cov` after the first of those two commands measures it. What runs only in a worker process counts as not run.
- Tests whose program or model files are missing are skipped, not failed. OCR needs Tesseract with English and Hindi data. EasyOCR runs with `RAGNAROQ_EASYOCR_MODELS=~/easyocr-models python -m pytest -k easyocr`.
- A few tests measure time and carry `@pytest.mark.timing`; `tests/test_ci.py` fails when one does not. When one fails on a busy machine, run it again alone before looking for a cause.
- After changing `model.py`, run `ragnaroq schema > schemas/document.schema.json`. After changing `semantic/model.py`, run `ragnaroq schema --metadata > schemas/metadata.schema.json`.
- `tests/test_release.py` checks the README, `CHANGELOG.md`, `docs/*.md` and the READMEs of `references/` against the code, often word for word. Run it after editing any of them.

## Architecture

Every reader makes a `Document` (`model.py`): pages of lines, tables and figures, each with an anchor. Everything after the readers works from that, never from the file.

- **Read.** `readers/` finds the format from the content first, then the name. Files other than PDFs hold exact text. A PDF goes through `pipeline.convert`: a worker process with time and memory limits (`isolation.py`) reads each page's text layer (`native.py`) and draws the page, and the engines in `ocr/` read the drawing. On a scan the first engine's lines are kept and the others check them. On a page with a text layer every engine only checks. `jobs.py` holds what the threads that read pages and files at once share; nothing that is written may depend on their number.
- **Judge.** Only `policy.decide` sets a verdict (`accepted`, `flagged`, `blocked`), from the compared readings (`crosscheck.py`), the `validators/` and fixed rules. It clears old verdicts first, so a stored document can be judged again. What a person decided comes last: the entries of `ragnaroq-review.toml` (`decisions.py`), by the SHA-256 of the content and the id of the item, each applied only while the item still reads as the entry says. `review.py` lists what is open.
- **Cut.** `semantic/` describes the document and picks its strategy (`semantic/rules.py`), `chunking/` cuts it, and `export/` writes the chunks and the Markdown.
- **Index.** `folder/` runs this over a folder and keeps the results in its `.ragnaroq/`. Each file has three keys. The reading key holds what the reading of its format uses: when it changes, the file is read again, OCR included. The judging key holds the trust rules and their settings, and what `ragnaroq-review.toml` decides on the file: when it changes, the file is judged again from its stored `document.json`. When only the chunking key changes, it is cut again from that. A file with something left unread, such as OCR that ran out of time, is read once more (`FileEntry.retry`). A Markdown file or a web page is also read again when a picture beside it is not what it was (`FileEntry.pictures`). A file whose bytes were at another path in the last run, or are at another one now, is not read: once the walk is over it is made from the `document.json` stored there. One planner decides all this, for a run and for `--dry-run`. Files are read in jobs, but only the main thread writes `.ragnaroq/`, and `manifest.json` last, so an interrupted run costs only some reading.
- **Names.** With `--semantic`, a last pass asks a small local model for each document's issuer and parties, and rules decide which of its answers count. It works from the stored `document.json`.
- **Search and serve.** `serve/` reads what `index` wrote, and writes only the vector index, in `.ragnaroq/index/`. A keyword search reads `index/keyword.sqlite` (`keyword.py`), which `index` writes beside the chunks. Without one that fits `chunks.jsonl` it reads every chunk, and must give the same answer to the bit. `status.py` says how a run left a folder.
- **Measure.** `evaluate.py` counts accepted lines that are wrong, `chunkeval/` scores retrieval and `nameeval/` scores names. `chunkeval/baseline.py` is 0.3's chunker, frozen for comparison: do not change it.

## Ground rules

The plan of action, `docs/superpowers/plans/2026-12-10-audit-plan-of-action.md`, has these in full, the order of the releases, and the evidence behind each package. Read its "Ground rules", and the package you are working on, before you change code. Specs are in `docs/superpowers/specs/`, task plans in `docs/superpowers/plans/`.

1. The core is offline and deterministic. Model stages are optional extras, switched on explicitly. The core install gains no dependency without the owner's decision.
2. Fixed rules give the verdicts, never an engine's confidence. No repair is silent: keep it as a reading, or as a flag that names its rule.
3. Nothing loses its place. A step that moves, joins or leaves out a line keeps the line and its anchor in `document.json`.
4. Raise the version of what you change: `READING_VERSIONS` for a reader, `CHUNKING_VERSION` for the cut, `RULE_VERSIONS` and `Policy.version` for a trust rule, `SCHEMA_VERSION` for the output format, `NAMES_VERSION` or `BACKING_VERSION` for the names.
5. Decide which key a new setting enters, in the lists above `_settings` in `folder/keys.py`. A new `Config` field that is in none of them makes every file be read again, even at its default, and a new `Policy` field makes every file be judged again. If an option sets it, name the option in `_OPTIONS` in `folder/settings.py`.
6. Every release says what an upgrade does, in `docs/upgrading.md` and `CHANGELOG.md`.
7. Start from a failing test. The full suite and `ruff check .` stay green.
8. Tune on tuning sets only. The release gate scores a held-out set once, after the rules are frozen.
9. The names code is tied to published scores. How `semantic/places.py`, `names.py`, `namer.py` and `stage.py` find names changes only in the plan's package M5, with a new held-out set.
10. Nothing may need a GPU. The baseline is 4 CPUs.
