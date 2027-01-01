# Status

Version 0.7.7: small, tested, end to end, and measured. It was called `pdfanchor` until version 0.0.4. It grew out of a private extraction lab built for Indian tax documents, which still holds far more experience than this code does. [porting-from-the-lab.md](porting-from-the-lab.md) lists what moves across and in what order.

The goal is wider than PDFs: point ragnaroq at a folder of any files and get a checked, described and indexed knowledge layer, served to any model through MCP. [roadmap.md](roadmap.md) sets out the stages, the principles and the milestones. [chunking.md](chunking.md) explains how the chunking strategy for each document is chosen from its metadata. 0.4 does that by rule. 0.4.1 adds the issuer and the parties, read by a small local model and backed by rules; the other fields that need a model, and a model's second opinion on the plan, come later. 0.6.0 searches the folder and serves it over MCP on your machine ([serving.md](serving.md)); the review UI, 0.5 on the roadmap, is still to come.

| Area | State |
| --- | --- |
| Output contract and JSON schema | Working, versioned `0.7.0`; a 0.1 to 0.6.2 `document.json` still loads. The chunks and the metadata are versioned `0.4.2` |
| `ragnaroq index`: a folder made ready for retrieval, with incremental runs | Working (0.3), on Linux and macOS only. Several files, and pages of a PDF, are read at once (0.6.2) |
| What a run did and would do: a summary, `--dry-run`, and `ragnaroq status` for the state of a folder and why its files need review | Working (0.6.2), see [Commands](commands.md#ragnaroq-status) |
| `ragnaroq review` and `ragnaroq-review.toml`: what a person decided on a flagged line, table, picture or note is kept beside the files, and closes it | Working (0.7.6), see [Commands](commands.md#ragnaroq-review). The screen for it is planned ([roadmap.md](roadmap.md#review-ui-forseti)) |
| Files that were renamed or moved, and copies: not read again, with `moved` in `changes.json` for a vector database | Working (0.7.4), see [Commands](commands.md#files-that-moved-and-copies) |
| Pages that are read again when a picture that they show changed | Working (0.7.4), see [Commands](commands.md#pages-and-their-pictures) |
| Files left out of the index (`--exclude`), and an index outside its folder, for one that cannot be written to (`--state-dir`) | Working (0.7.3), see [Commands](commands.md#files-left-out---exclude) |
| `metadata.json` for each document and for a folder: title, kind, dates, periods, amounts, references, structure, a catalogue, links between documents and a glossary, every value grounded in its lines | Working (0.4), made by rules. Entities, topics and the document's own type, which need a language model, are not there yet |
| Issuer and parties: a small local model reads the places where a document names them, rules back each name, and the names are two filter keys on every chunk | Working (0.4.1), optional, off by default (`--semantic`, `ragnaroq[semantic]`). Measured on a held-out set: no wrong value on a chunk, 57.5% of the parties covered, no issuer. See [Names](names.md) |
| Eight chunking strategies, one chosen for each document by fixed rules, with the choice and its reasons written to `chunking-plan.json` and `chunking-plan.md` | Working (0.4); measured, see [Measuring the chunks](measuring.md#measuring-the-chunks) |
| `ragnaroq.toml`: the options of every run in `[index]`; a strategy, `max_chars` and `min_chars` for a file or a pattern; `[names]`, `[confirm]` and `[reject]` for the names | Working (0.4; the names tables in 0.4.1; `[index]` in 0.7.3), see [Commands](commands.md#settings-that-stay-index) |
| `ragnaroq evaluate --chunking`: where the passage that answers a question ranks among the chunks, 0.4's against 0.3's | Working (0.4) |
| `ragnaroq evaluate --names`: the issuer and parties on the chunks against hand-written labels | Working (0.4.1), on Linux and macOS only |
| `ragnaroq search` and `from ragnaroq import search`: keyword search (BM25) over an indexed folder, with filters on the chunk metadata, every hit with its `cite` and `status` | Working (0.6), with the core install, from a keyword index on disk (0.6.2). A text that stands in several places is one hit, which names the others (0.7.5). See [Search and serve](serving.md) |
| A vector index beside the chunks (`ragnaroq index --embed`), kept up to date incrementally by a pinned local embedding model, and hybrid search | Working (0.6), optional (`ragnaroq[embed]`), vector index on Linux and macOS only. Measured on a held-out question set: hybrid MRR 0.513 against BM25's 0.425 |
| `ragnaroq serve`: a read-only MCP server over stdio, with `search`, `list_documents`, `get_document` and `get_chunk` | Working (0.6), optional (`ragnaroq[serve]`), local only: no HTTP transport yet |
| Readers for Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV, each line anchored to its place in the file | Working (0.3); the demo folder scores 100% on every exact format. Not read: charts, `.doc`, `.xls`, `.ppt` |
| Images in those files: saved, described from the file's own caption or alt text or from OCR | Working (0.3); PDF images are not extracted yet |
| A model's one-sentence description of an image | Working, optional, off by default (`--describe-images`, `ragnaroq[describe]`) |
| Chunks that load into Qdrant, Chroma, Pinecone, pgvector and others, and `changes.json` to keep a database in sync | Working (0.3; filter keys for dates, periods, references and defined terms in 0.4, for the issuer and the parties in 0.4.1); see [vector-databases.md](vector-databases.md) |
| Text-layer reading with line and table-cell boxes | Working |
| The text of a PDF page in the order it is read: columns, sidebars and blocks side by side, footnote marks | Working (0.7); on [held-out pages](evaluating.md#the-layout-reference-set), 95% of the neighbouring lines are in order, against 22% in 0.6.2 |
| Headings of a PDF by how they look and stand | Working (0.7), with more mistakes than the order: on the same pages, 83% are found and 81% of the lines called headings are one |
| Running headers, footers and page numbers left out of the chunks, divided words joined, paragraphs and tables that run over a page joined | Working (0.7), for PDFs; `--keep-furniture` keeps the headers |
| Tables without ruled lines | Working (0.7), from three rows and three columns on; not on scans |
| Values typed into PDF forms | Working (0.7); not the XML of an XFA form |
| Scanned pages through Tesseract (command-line program) | Working, tested with the real program |
| Cross-check of the text layer against an OCR reading | Working |
| Validators: unmapped characters, malformed dates, codes where a letter can pass for a digit, a text layer that does not read like words | Working |
| Decision policy: accepted / flagged / blocked, with rule ids | Working; measured on synthetic scans, not yet on real paper |
| Markdown and chunk exporters | Working |
| EasyOCR as a second reader on scanned pages | Working, tested with the real models in CI; English only |
| Process isolation and resource limits per page | Working: a worker process per document, with a time, memory and character limit per page. What a time limit left unread is tried once more by the next run (0.6.2). The memory limit holds on Linux, and on macOS since 0.7.7 |
| Low-resolution scans read at a higher resolution | Working: under 150 dpi, read at 300 |
| A third reader for lines the two readers dispute | Working, optional (`--third-reader`, `ragnaroq[vlm]`); scanned lines only; about 2.5 seconds a disputed line on a CPU with native bfloat16; float32 CPUs are about 2.5 times slower |
| Pinned, hash-checked OCR weights | Partly: the third reader's files are pinned to a revision and checked by SHA-256; EasyOCR checks its own MD5 sums and is not pinned yet |
| Scan recovery, rotation, show-through | Not ported |
| Table structure for scans; merged cells and header paths | Not ported |
| Large documents in page groups | Not built |
| Accuracy measured on reference pages (PDF) | Synthetic scans of public IRS documents and of two CBDT documents, with 0.2.2: on the IRS set 71.9% of lines accepted, none wrong on a number, date or negation; on five held-out IRS documents and on the CBDT pages, 1 accepted line each is wrong on a number, a small "(Form 1040)" and a list number both readers missed. With the third reader, 45% fewer lines go to a person on both, and none it settled was wrong on a number. The 0.3 release leaves these numbers unchanged. See [references/](../references/README.md) |

**The README on PyPI.** PyPI shows each version with the README it was uploaded with. The page of 0.6.0 has that release's long reference README, whose relative links do not resolve on PyPI; 0.6.0.post1, the same code, and the versions after it carry the current guide. The guide is always [on GitHub](https://github.com/pTidke/ragnaroq#readme).
