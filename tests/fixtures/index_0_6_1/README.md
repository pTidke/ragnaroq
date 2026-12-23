# A folder indexed by ragnaroq 0.6.1

`source/` is the folder; `state/` is its `.ragnaroq` as `ragnaroq index` 0.6.1 left it (run from its tag by
`tests/fixtures/make_index_0_6_1.sh`, `engines=[]`, default `Config`, with the fake names reader of the tests),
minus the lock, `changes.json` and the combined `chunks.jsonl`. `late.xlsx` failed with `reader.unavailable`,
as it does on a computer without the Excel reader.

`keys.json` holds the reading key 0.6.1 makes for each format under four settings, and the names and versions
of the readers it made them with, which are part of a key.

The files are synthetic (python-docx, openpyxl and reportlab; no private data). The script pins every package
it installs and rewrites the fields that 0.6.1 stamps with the clock, so running it twice gives the same bytes.
