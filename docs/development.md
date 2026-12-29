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

These tests carry the marker `timing`, and `tests/test_ci.py` fails when one does not. CI runs them alone and the others on four workers. The same here takes about 11 minutes on 4 CPUs, a third of the time of a plain `python -m pytest`:

```bash
python -m pytest -n 4 --dist worksteal -m "not timing"
python -m pytest -m timing
```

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
