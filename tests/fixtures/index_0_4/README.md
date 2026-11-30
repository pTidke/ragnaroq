# A folder indexed by ragnaroq 0.4.0

`source/` is the folder; `state/` is its `.ragnaroq` as `ragnaroq index` 0.4.0 left it (installed from
PyPI into a temporary venv by `tests/fixtures/make_index_0_4.sh`, `engines=[]`, default `Config`), minus
the lock, `changes.json` and the combined `chunks.jsonl`. Its chunks have no `issuer` or `parties` key.
The files are synthetic (python-docx and reportlab with `invariant=1`; no private data).

A manifest's `settings` hash holds the installed reader versions, so the tests write it again for the
readers installed here before using the manifest.
