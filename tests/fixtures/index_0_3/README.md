# A folder indexed by ragnaroq 0.3.0

`source/` is the folder; `state/` is its `.ragnaroq` as `ragnaroq index` 0.3.0 left it (git tag
`v0.3.0`, `engines=[]`, default `Config`), minus the lock, `changes.json` and the combined
`chunks.jsonl`. `circular.pdf` has two heading sizes (20 and 14 points); `broken.pdf` is not a PDF
and failed. Their `document.json` is schema 0.3.0, with no `Line.level`.

A manifest's `settings` hash holds the installed reader versions, so the tests recompute it with the
0.3 formula before using the manifest. Made with `references/chunking/make_generated.py`-style
reportlab `invariant=1` and python-docx; no private data.
