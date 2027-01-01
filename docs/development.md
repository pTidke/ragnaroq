# Development

How to run the tests, keep the schemas in step with the code, and find your way around the source. [architecture.md](architecture.md) draws how the parts work together, and says which version to raise for which change.

## Tests and checks

From a clone of the repository, in a virtual environment:

```bash
git clone https://github.com/pTidke/ragnaroq.git
cd ragnaroq
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[test,serve]" numpy
python -m pytest
```

Tests of the Office, HTML and Markdown readers need the `formats` libraries, the server's tests the MCP SDK (`ragnaroq[serve]`), and the vector index's tests numpy. CI installs them with `pip install -e ".[test,serve]" numpy`; without them those tests are skipped. The tests with a real embedding model run only where its files are.

```bash
ruff check .
```

After changing `model.py`, regenerate the schema, and after changing `semantic/model.py` the metadata schema:

```bash
ragnaroq schema > schemas/document.schema.json
ragnaroq schema --metadata > schemas/metadata.schema.json
```

A few tests measure time. Some compare ratios, not seconds, so a slow machine alone seldom fails them: a large input against a small one, each timed as the fastest of three or more runs, several of them with Python's garbage collector off (two also have a ceiling of 10 or 20 seconds), and two HTML tests that compare one read with twice the time to parse a plain page plus half a second. The others have an absolute ceiling of one to ten seconds, set at several times what they take on an idle machine. A machine that is heavily loaded can still make one fail by chance: run that test again alone before looking for a cause.

These tests carry the marker `timing`, and `tests/test_ci.py` fails when one does not. CI runs them alone, on Ubuntu, and the others on four workers: on Ubuntu with Python 3.12, 3.13 and 3.14, and on macOS with 3.12 and 3.14. The same here takes about 11 minutes on 4 CPUs, a third of the time of a plain `python -m pytest`:

```bash
python -m pytest -n 4 --dist worksteal -m "not timing"
python -m pytest -m timing
```

### How much of the code the tests run

CI measures it on Ubuntu with Python 3.14, and fails below 94%, statements and branches counted together. In January 2027 it was 95.1%: 95.8% of the statements and 92.9% of the branches. This measures the same, and lists the lines that no test ran:

```bash
python -m pytest -n 4 --dist worksteal -m "not timing" --cov
```

What runs only in a worker counts as not run. A worker process is always killed when it is done, before it could save what it ran, and measuring there takes of the memory that the tests of `--page-memory-mb` fill. So `isolation.py` and `forms.py` show about 80% when more is tested: with the workers, measured once, 96.8% of the statements run. Of the rest, a fifth is in the stages that need a real model. A new module without a test can be too small to move the total, so look at its own line too.

### Known security faults of the libraries

Every Monday, and on a pull request that changes `pyproject.toml`, CI looks up the known security faults of every library that RAGnaroq may be installed with, the extras included: once with the lowest versions that `pyproject.toml` allows, once with the newest. The same here, without touching your environment:

```bash
pip install pip-audit uv
python .github/scripts/audit.py
```

When it fails, raise the lowest version to one that is mended. Where there is none yet, see whether the fault reaches RAGnaroq. If it does not, add it to `ACCEPTED` in that script, with the reason: it then passes until there is a mended version, and fails again. The reading key of a file holds the versions of the libraries that read its format. So where a higher lowest version of one of them makes an upgrade install a newer one, the files of that format are read again, once, and the release has to say so.

GitHub stops a weekly job after 60 days without a commit, and says so by email. It is started again on the page Actions, under Audit.

### Damaged files

`tests/test_fuzz_readers.py` damages a file of every format in 200 ways: other bytes, a missing end, a value that is out of all bounds, a part of a Word file in the place of another. Whatever the bytes, `read_bytes` gives a document that can be saved, or raises `ReaderRefused` with a rule and a reason (for a PDF, a `ConversionError`). The damage is made from a number, so every machine reads the same files, and a failure names the file and the number that give it again.

After a change to a reader, look further than the suite does. This reads 14,000 damaged files, in about 20 seconds on 4 CPUs:

```bash
RAGNAROQ_FUZZ=1000 python -m pytest -n 4 tests/test_fuzz_readers.py
```

Give each fault that it finds a small test of its own, beside the other tests of that reader. Where a library raises an error of its own kind on a damaged file, refuse the file; where the error is out of our own code, mend the code, and do not catch it (`_build.raised_in` tells the two apart).

## Layout

```
src/ragnaroq/
  model.py        output contract (pydantic)        config.py   settings and policy thresholds
  native.py       text layer, tables, rendering     ocr/        engine interface and adapters
  crosscheck.py   compare two readings              validators/ rule checks that raise flags
  policy.py       accepted / flagged / blocked      structure.py scripts, headings, paragraphs
  export/         markdown and chunks               pipeline.py convert() and write()
  reference.py    reference PDFs with known text    evaluate.py how often accepted is wrong
  readers/        one reader per format, and detect  folder/     ragnaroq index and .ragnaroq/
  anchors.py      where a line lives in its file     figures.py  images: saved, checked, described
  expected.py     answer keys for exact formats      isolation.py workers with time and memory limits
  semantic/       metadata.json: finders, rules      chunking/    the eight strategies and what they add
  chunkeval/      evaluate --chunking, BM25, 0.3's chunker as the baseline
  keyword.py      the keyword index: made by ragnaroq index, read by search
  jobs.py         files and pages read at the same time    status.py   what ragnaroq status says
  decisions.py    ragnaroq-review.toml, what a person decided   review.py  ragnaroq review, what is still open
  properties.py   what a PDF says about itself: title, author, dates and more
  nameeval/       evaluate --names: the issuer and parties on the chunks against hand-written labels
  layouteval.py   evaluate --layout: the order of the lines and the headings against labelled pages
  serve/          search, filters, embeddings, the vector index and the MCP server
  cli.py
schemas/                       document.schema.json and metadata.schema.json, generated; a test keeps them in sync
tests/                         unit tests, generated files of every format, small fixtures and golden files
docs/                          the user guide: commands, output, chunking, names, search, measuring and more
references/                    reference sets, results and the demo folder
```

## Extending

Adding a format means one module in `readers/` with a `read(data, name, config)` function, and its name in `FORMATS`, `EXTENSIONS` and `detect`. Adding an OCR engine means one class with `name`, `version()` and `read(image, languages)`, and with `data(languages)` where its version does not tell what data it reads with (`ocr/__init__.py`). Adding a rule means one function from text to flags, listed in `validators/__init__.py`.
