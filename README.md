# RAGnaroq

**The end of bad RAG.** Point it at your files and get text a language model can trust: every line anchored to its place in the source, and judged before it is used.

It reads PDFs, Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV, turns a folder of them into chunks any vector database can load, and searches the folder or serves it to a model on your machine over MCP. Serving from another machine comes next ([roadmap](docs/roadmap.md)).

```bash
pip install "ragnaroq[formats]"          # with a Q
ragnaroq index ./my-folder               # a folder: writes ./my-folder/.ragnaroq/
ragnaroq search ./my-folder "when are returns due"
ragnaroq convert notification.pdf --out out/    # one PDF
```

## RAG 'n' AROQ

In Old Norse, *ragna rök* is "the fate of the gods", and *rök* means fate, or judgement. Passing judgement on every line is what this tool is for. So: **RAG 'n' AROQ**, like rock 'n' roll. RAG, and the four jobs that make it trustworthy. That is why the name ends in Q: it is Ragnarök, spelt the way the fourth job reads.

| | Job | Norse name | Why the name fits |
| --- | --- | --- | --- |
| **A** | **Assess**: every line gets a verdict, *accepted*, *flagged* or *blocked*, by rules. | **The Norns** | Three Norns weave every fate at the roots of Yggdrasil. Three verdicts. |
| **R** | **Read**: the text layer, Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV. | **Runes** | Odin hung nine nights on the world tree to learn to read the runes. |
| **O** | **OCR**: read what is only an image, with independent readers checking each other. | **Heimdall** | The watchman of the gods sees a hundred leagues, by night as well as by day. |
| **Q** | **Questions**: ask your folder and get answers that cite their lines. | **The Völva** | In the *Völuspá*, Odin questions a seeress, and her answer foretells Ragnarök itself. |

And around them:

| Name | Part | Why |
| --- | --- | --- |
| **Mímir** | `metadata.json`, the master file of what every document is and says | The keeper of the well of wisdom. Odin gave an eye for one drink. |
| **Huginn** | A local language model's second opinion (metadata, chunking plan) | Odin's raven of *thought*. |
| **Muninn** | The search index | Odin's raven of *memory*. |
| **Forseti** | The review screen, where a person settles what the readers disagree on | The god who settles every dispute. |
| **Bifröst** | The MCP server: the bridge from your folder to any model, local or on your server | The rainbow bridge between the worlds. |
| **Yggdrasil** | The `.ragnaroq/` folder that ties a processed folder together (0.3) | The world tree that connects the nine worlds. |

Norse names are for the big parts; the plumbing has plain names (`ragnaroq.ocr`, `ragnaroq.policy`). Wherever a Norse name appears, its plain meaning appears with it.

## How it reads a PDF

It is an extraction engine, not only OCR. Character recognition is one stage, used when a page has no usable text layer and as an independent check when it does.

```
PDF ─▶ preflight ─▶ text layer + geometry ─▶ OCR (scan, or cross-check)
    ─▶ rule validators ─▶ decision policy ─▶ structure
    ─▶ document.json   everything, with boxes, readings and flags
       document.md     for a language model to read
       metadata.json   what the document is and says, every value grounded
       chunks.jsonl    for a vector index, with citations
```

The core uses no language model and makes no network call. Model stages, such as the names stage of 0.4.1 and the embeddings of 0.6.0, are optional and local by default.

## Status

Version 0.6.0: small, tested, end to end, and measured. It was called `pdfanchor` until version 0.0.4. It grew out of a private extraction lab built for Indian tax documents, which still holds far more experience than this code does. `docs/porting-from-the-lab.md` lists what moves across and in what order.

The goal is wider than PDFs: point ragnaroq at a folder of any files and get a checked, described and indexed knowledge layer, served to any model through MCP. [docs/roadmap.md](docs/roadmap.md) sets out the stages, the principles and the milestones. [docs/chunking.md](docs/chunking.md) explains how the chunking strategy for each document is chosen from its metadata. 0.4 does that by rule. 0.4.1 adds the issuer and the parties, read by a small local model and backed by rules; the other fields that need a model, and a model's second opinion on the plan, come later. 0.6.0 searches the folder and serves it over MCP on your machine ([docs/serving.md](docs/serving.md)); the review UI, 0.5 on the roadmap, is still to come.

| Area | State |
| --- | --- |
| Output contract and JSON schema | Working, versioned `0.4.2`; a 0.1 to 0.4.1 `document.json` still loads |
| `ragnaroq index`: a folder made ready for retrieval, with incremental runs | Working (0.3), on Linux and macOS only |
| `metadata.json` for each document and for a folder: title, kind, dates, periods, amounts, references, structure, a catalogue, links between documents and a glossary, every value grounded in its lines | Working (0.4), made by rules. Entities, topics and the document's own type, which need a language model, are not there yet |
| Issuer and parties: a small local model reads the places where a document names them, rules back each name, and the names are two filter keys on every chunk | Working (0.4.1), optional, off by default (`--semantic`, `ragnaroq[semantic]`). Measured on a held-out set: no wrong value on a chunk, 57.5% of the parties covered, no issuer. See [Names](#names-issuer-and-parties) |
| Eight chunking strategies, one chosen for each document by fixed rules, with the choice and its reasons written to `chunking-plan.json` and `chunking-plan.md` | Working (0.4); measured, see [Measuring the chunks](#measuring-the-chunks) |
| `ragnaroq.toml`: a strategy, `max_chars` and `min_chars` for a file or a pattern; `[names]`, `[confirm]` and `[reject]` for the names | Working (0.4; the names tables in 0.4.1) |
| `ragnaroq evaluate --chunking`: where the passage that answers a question ranks among the chunks, 0.4's against 0.3's | Working (0.4) |
| `ragnaroq evaluate --names`: the issuer and parties on the chunks against hand-written labels | Working (0.4.1), on Linux and macOS only |
| `ragnaroq search` and `from ragnaroq import search`: keyword search (BM25) over an indexed folder, with filters on the chunk metadata, every hit with its `cite` and `status` | Working (0.6), with the core install. See [Search and serve](#search-and-serve) |
| A vector index beside the chunks (`ragnaroq index --embed`), kept up to date incrementally by a pinned local embedding model, and hybrid search | Working (0.6), optional (`ragnaroq[embed]`), vector index on Linux and macOS only. Measured on a held-out question set: hybrid MRR 0.513 against BM25's 0.425 |
| `ragnaroq serve`: a read-only MCP server over stdio, with `search`, `list_documents`, `get_document` and `get_chunk` | Working (0.6), optional (`ragnaroq[serve]`), local only: no HTTP transport yet |
| Readers for Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV, each line anchored to its place in the file | Working (0.3); the demo folder scores 100% on every exact format. Not read: charts, `.doc`, `.xls`, `.ppt` |
| Images in those files: saved, described from the file's own caption or alt text or from OCR | Working (0.3); PDF images are not extracted yet |
| A model's one-sentence description of an image | Working, optional, off by default (`--describe-images`, `ragnaroq[describe]`) |
| Chunks that load into Qdrant, Chroma, Pinecone, pgvector and others, and `changes.json` to keep a database in sync | Working (0.3; filter keys for dates, periods, references and defined terms in 0.4, for the issuer and the parties in 0.4.1); see [docs/vector-databases.md](docs/vector-databases.md) |
| Text-layer reading with line and table-cell boxes | Working |
| Scanned pages through Tesseract (command-line program) | Working, tested with the real program |
| Cross-check of the text layer against an OCR reading | Working |
| Validators: unmapped characters, malformed dates, codes where a letter can pass for a digit | Working |
| Decision policy: accepted / flagged / blocked, with rule ids | Working; measured on synthetic scans, not yet on real paper |
| Markdown and chunk exporters | Working |
| EasyOCR as a second reader on scanned pages | Working, tested with the real models in CI; English only |
| Process isolation and resource limits per page | Working: a worker process per document, with a time, memory and character limit per page |
| Low-resolution scans read at a higher resolution | Working: under 150 dpi, read at 300 |
| A third reader for lines the two readers dispute | Working, optional (`--third-reader`, `ragnaroq[vlm]`); scanned lines only; about 2.5 seconds a disputed line on a CPU with native bfloat16; float32 CPUs are about 2.5 times slower |
| Pinned, hash-checked OCR weights | Partly: the third reader's files are pinned to a revision and checked by SHA-256; EasyOCR checks its own MD5 sums and is not pinned yet |
| Scan recovery, rotation, show-through | Not ported |
| Table structure for scans; merged cells and header paths | Not ported |
| Large documents in page groups | Not built |
| Accuracy measured on reference pages (PDF) | Synthetic scans of public IRS documents and of two CBDT documents, with 0.2.2: on the IRS set 71.9% of lines accepted, none wrong on a number, date or negation; on five held-out IRS documents and on the CBDT pages, 1 accepted line each is wrong on a number, a small "(Form 1040)" and a list number both readers missed. With the third reader, 45% fewer lines go to a person on both, and none it settled was wrong on a number. The 0.3 release leaves these numbers unchanged. See [references/](references/README.md) |

## Install and run

Python 3.12 or newer. For scanned pages, install the Tesseract program and the language data you need (`eng`, `hin`, …).

```bash
pip install ragnaroq
```

JSON, CSV and XML files are read by the core install. Word, Excel, PowerPoint, HTML and Markdown need the `formats` extra. Without it, those files are listed as failed, with the command that fixes it:

```bash
pip install "ragnaroq[formats]"
```

```bash
ragnaroq convert notification.pdf --out out/
```

```bash
ragnaroq convert gazette.pdf --out out/ --lang eng+hin --exclude-script Deva
```

A second reader for scanned pages, so lines that both readers agree on need no person:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[easyocr]"
ragnaroq convert scan.pdf --out out/ --easyocr-models ~/easyocr-models --easyocr-download
```

The models are fetched once into `--easyocr-models`; leave out `--easyocr-download` afterwards to stay offline. If they are missing, EasyOCR is left out at the start and Tesseract reads alone. EasyOCR confirms scanned pages only: a page with a text layer is cross-checked by the first engine (`Config.native_crosscheck_engines`). A confirming reader that fails on a page flags the page (`ocr.reader-failed`) and the first reader's lines stand.

A third reader for the scanned lines the two readers still dispute, PaddleOCR-VL-1.6 through Hugging Face transformers (an optional extra; about 1.9 GB of model files, checked against pinned SHA-256 sums):

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[vlm]"
ragnaroq convert scan.pdf --out out/ --third-reader --vlm-download
```

The files are fetched once, into `--vlm-models` or the Hugging Face cache when it is not given; leave out `--vlm-download` afterwards to stay offline.

Exit code `0` means every line was accepted by rule, `2` means the files were written and something needs a person, `1` means the file could not be processed.

```python
from ragnaroq import Config, convert, write

document = convert("notification.pdf", config=Config(languages=("eng",)))
print(document.summary)        # {'lines': 120, 'accepted': 112, 'flagged': 8, ...}
write(document, "out/")
```

### PDFs you did not choose

A crafted or broken PDF can make a parser spin for minutes, use memory until the machine stalls, or crash. Each page's text layer is therefore read, and the page drawn for OCR, in a worker process with limits:

- **Time:** `--page-timeout`, 60 seconds by default.
- **Memory:** `--page-memory-mb`, 2,048 MB by default.
- **Characters:** 200,000 per page (`Config.max_page_chars`).

A page that breaks a limit fails alone, flagged with the limit (`budget.page-time`, `budget.page-memory`, `budget.page-glyphs`, `page.crashed`), and the rest of the document is read. A PDF that cannot even be opened within the limits fails as a whole. `--no-isolation` reads in the same process: quicker to start, with no time or memory limit.

## Index a folder

```bash
ragnaroq index ./my-folder
```

It reads every file it supports and writes `.ragnaroq/` inside the folder. Your files are only ever opened for reading. Run it again after the folder changes: only files whose content, reader or settings changed are read again. A change of `--chunk-chars`, of `ragnaroq.toml` or of the chunking rules makes the chunks again from the stored `document.json`, without reading the file again.

`ragnaroq index` works on Linux and macOS only (POSIX). On Windows it exits with code `1`. `ragnaroq convert` works anywhere.

The options of `convert` (`--ocr`, `--lang`, `--dpi`, `--exclude-script`, `--chunk-chars`, `--trust-native`, `--same-letters`, `--page-timeout`, `--page-memory-mb`, `--third-reader` and the rest, and `--easyocr-models`) work the same as there. `--file-timeout` sets the time a file that is not a PDF may take, and `--max-cells` the most cells or lines read from one (200,000 by default; the rest is cut and flagged). `--fresh` reads every file again. A file is read again when an option that changes its output changes; for a PDF that includes `--page-timeout` and `--page-memory-mb`. `--chunk-chars`, the longest chunk, is a whole number from 200 to 4,000 (1,200 by default), the range `max_chars` has in `ragnaroq.toml`; any other value is refused before a file is read.

### Formats and anchors

Every line records where it came from, in a form suited to its file.

| Format | Files | Anchor | Citation |
| --- | --- | --- | --- |
| PDF | `.pdf` | page and box | `p. 3` |
| Word | `.docx` | paragraph, table cell, or footnote | `¶18`, `table 1, row 2, column 1`, `footnote 1` |
| Excel | `.xlsx` | sheet and cell, or range for a merged cell | `Rates!C7`, `Rates!B2:D2` |
| PowerPoint | `.pptx` | slide, shape, and notes | `slide 4, Title 1`, `slide 2 notes` |
| HTML | `.html`, `.htm`, `.xhtml` | path of the element | `/html/body/table/tr[1]/td[2]` |
| Markdown | `.md`, `.markdown` | line range | `lines 40–42` |
| JSON | `.json` | JSON pointer | `/deductions/0/section` |
| XML | `.xml` | path of the element | `/notice/section[2]/para[1]` |
| CSV | `.csv`, `.tsv` | row and column | `row 12, Amount` |

The format is found from the file's content first, then its name. A file that says it is a `.docx` and is not fails alone, with the reason in the manifest.

Text from these files is exact: it is the file's own text, not a reading of a picture. It is accepted unless a rule flags it. Only text read from an image goes through the two-reader rules. Excel shows a cell as Excel does (`5%`, not `0.05`; `₹1,50,000` with lakh grouping; a time rounded to the second, or to the fraction of a second the format shows, before it is shown) and keeps the stored value and any formula in the line's `value`. A number format it does not know gives the stored value, flagged `xlsx.format-unknown`.

### What it writes

```
my-folder/
  ...your files, untouched...
  .ragnaroq/
    manifest.json     every file: path, sha256, reader, status, counts, strategy, chunk ids, error
    changes.json      this run against the last: files and chunk ids added, changed, removed
    chunks.jsonl      every chunk of the folder, ready for a vector database
    metadata.json     the folder's master file: catalogue, documents, links, glossary, names, proposals, confirm
    chunking-plan.json, chunking-plan.md   each document's strategy and the reasons for it
    lock              stops two runs at once
    files/<file-id>/  document.json, document.md, chunks.jsonl, metadata.json, mentions.json, entry.json, images/,
                      and names.json with --semantic
    index/<key>/      with --embed: the vector index of one embedding model (vectors.f32, rows.jsonl, index.json)
```

A file's id is a UUID made from its path, so an edited file keeps its place. The status of a file is `ok`, `review`, `failed` or `skipped`. A file needs `review` when a line, table or image is not accepted, or when a flag on the file or one of its parts says something was not read or not read with certainty (`chart.not-read`, `md.too-deep`, `json.duplicate-key`, `encoding.guessed`, a line limit and the rest). Three flags only inform and do not count: `image.tiny-skipped`, `docx.headers-footers` and `pptx.footers`. A PDF counts as before: any table, and only blocking flags on the file or a page. Skipped files are listed with the reason: hidden files and folders, symbolic links that lead outside the folder, empty files, files over 100 MiB, and files of a type it does not read (`unsupported`). A symbolic link to a file inside the folder is read.

The exit code is `1` when any file failed, else `2` when anything needs a person, else `0`. One file's failure never stops a run.

`.ragnaroq/` is private: its folders are made `0700` and its files `0600`. A run that is killed may leave one private `ragnaroq-*` folder in `TMPDIR`; it holds nothing the next run needs.

`changes.json` and `chunks.jsonl` are what keep a vector database in step with the folder; `changes.json` also lists the chunks of a file that was cut again. [docs/vector-databases.md](docs/vector-databases.md) shows how to load and sync Qdrant, Chroma, Pinecone and pgvector.

### Upgrading from 0.4.2

Run `ragnaroq index` on the same folder, or just search or serve it: 0.6.0 uses a 0.4.2 index as it is. No file is read again, no chunk is cut again, and the first run's `changes.json` lists no file and no chunk. The manifest stays `0.4.2`; only its `ragnaroq` field, the version that wrote it, becomes `0.6.0`. The formats did not change, and a format's stamp changes only when its format does.

- **Your vector database.** There is nothing to do: no chunk, id, payload or `embedding_text` changed.
- **Search.** `ragnaroq search` and `ragnaroq serve` work on the index as it is, by keyword. For vector and hybrid search, run `ragnaroq index ./my-folder --embed` once ([Search and serve](#search-and-serve)); it embeds every chunk the first time and only new texts after, and changes nothing outside `.ragnaroq/index/`.

### Upgrading from 0.4.1

Run `ragnaroq index` on the same folder. The index is upgraded in place (the manifest becomes `0.4.2`); nothing needs deleting first.

- **Reading.** Every PDF is read again, once, because what counts as a PDF table changed: the PDF reading is version 2 ([How it decides](#how-it-decides)). With OCR engines installed, that run cross-checks every text-layer PDF page again, so it takes longer. No other file is read again. The chunking rules are version 2, so every other file is cut again from its stored `document.json`, and every file is in `changed` of the first run's `changes.json`.
- **Names.** With `--semantic`, the names model is asked again for each PDF, once, even when the places it reads are the same text, because a file's names key holds how the file was read. Every other file keeps the answer in its `names.json`, and the model is not asked for it: its names are made again from that answer, with no file read, because the rules that back a name changed (`BACKING_VERSION` is `2`). A name of the two shapes that 0.4.2's guards refuse ([CHANGELOG.md](CHANGELOG.md)) becomes a proposal. A run without `--semantic` asks nothing, and the first later run with it asks for the PDFs and names every other file again from its kept answer.
- **Chunks.** Every chunk is stamped `0.4.2` and listed once. A definition chunk whose cut changed (a long definition that ran into the next one, or a definition that ran on past its own sentence; [CHANGELOG.md](CHANGELOG.md)) has a new id, and so has, in a PDF whose ruled boxes are now read as text, a chunk whose lines changed (every chunk, for a PDF read wholly as tables) and the summary chunk of a table whose number on its page changed, as a summary's id is made from its table's number on the page (`p1-t2`) and the tables kept are numbered without gaps: the old id is in `chunks_removed` and the new chunk in `chunks_added`. Such a summary can take the id that another summary of its page had; that id is then in `chunks_changed`, with the new summary's `text` and `embedding_text`. Every other chunk keeps its id and is in `chunks_changed`. Of the 71 documents of the reference sets that are not held out, three have such definitions, with 14 ids removed and 13 added, and one PDF is read otherwise, with its 22 ids removed and 14 added. If that run is interrupted, the next run reads the PDFs again and lists every chunk again: the manifest stays `0.4.1` until a run ends.
- **Metadata.** Every document's `metadata.json`, and the folder's, is made again and stamped `0.4.2`. A definition that ran on past its own sentence, as in a paragraph of numbered definitions, is shorter: its `text` and `line_ids`, and the `line_ids` of its entry in the folder's `glossary`, hold its own sentence. A PDF whose ruled boxes are now read as text has fewer tables, and its `kind`, strategy, `length` and `structure` values can change with them. The folder's file gains `confirm` ([What the stage writes](#what-the-stage-writes)). No other value changes.
- **Your vector database.** Set the payload of each chunk in `chunks_changed` and keep its vector, embed and upsert `chunks_added`, and delete `chunks_removed`. A chunk in `chunks_changed` keeps its `text` and `embedding_text`, unless its file is a PDF that the new reading reads otherwise, so on this upgrade only the new chunks, and the chunks of such a PDF whose `embedding_text` changed, need embedding: budget for a metadata update of the whole folder and the embedding of a few chunks. The payload-only filter of [Payload-only updates](docs/vector-databases.md#payload-only-updates), a chunk whose file is not in `changed`, picks none here, because every file is in `changed`; that section gives the lines to use on this upgrade instead.
- **Settings.** A 0.4.1 `ragnaroq.toml` loads as before. A path that `[confirm]` or `[reject]` holds twice still stops the run, now with a message that names both lines when the path is written under its `[confirm]` or `[reject]` header or in a `[confirm."path"]` table; written another way, it keeps TOML's message.

### Upgrading from 0.4.0

Run `ragnaroq index` on the same folder. The index is upgraded in place (the manifest becomes `0.4.2`); nothing needs deleting first.

- **Reading.** Every PDF is read again, once, and no other file, as in the upgrade from 0.4.1. Every other file is cut again from its stored `document.json`, so every file is in `changed` of the first run's `changes.json`.
- **Chunks.** Every chunk gains the two keys `issuer` and `parties` and is stamped `0.4.2`, so the first run lists every chunk of the folder once. A definition chunk whose cut changed, and, in a PDF whose ruled boxes are now read as text, a chunk whose lines changed and the summary chunk of a table whose number on its page changed, has a new id, in `chunks_removed` and `chunks_added`, as from 0.4.1, and such a summary can take the id another summary of its page had, which is then in `chunks_changed`; every other chunk keeps its id and is in `chunks_changed`. If that run is interrupted, the next run reads the PDFs again and lists every chunk again: the manifest stays `0.4.0` until a run ends. Without `--semantic` both keys hold `[""]`.
- **Metadata.** Every document's `metadata.json`, its entry in the folder's `documents` and the folder's `metadata.json` are stamped `0.4.2`, and change as on the upgrade from 0.4.1.
- **Your vector database.** Apply that `changes.json` as from 0.4.1: set the payload of each chunk in `chunks_changed` and keep its vector ([Payload-only updates](docs/vector-databases.md#payload-only-updates) shows how for each store), except for a chunk of a PDF read otherwise whose `embedding_text` changed, which you embed again; embed `chunks_added` and delete `chunks_removed`. Every chunk's payload is updated, and only the new chunks, and the chunks of a PDF read otherwise whose `embedding_text` changed, need embedding: budget for a metadata update of the whole folder, not for embedding it. A store that cannot hold list values needs the filters of the two new keys planned before the load (see [docs/vector-databases.md](docs/vector-databases.md)).
- **Names.** Add `--semantic` to that run or a later one ([Names](#names-issuer-and-parties)). The model then reads each document's places once; from then on a run lists only the chunks whose `issuer` or `parties` change.
- **Settings.** A 0.4.0 `ragnaroq.toml` loads as before. It may now also hold `[names]`, `[confirm]` and `[reject]`.

### Upgrading from 0.3

Run `ragnaroq index` on the same folder. The index is upgraded in place (the manifest becomes `0.4.2`); nothing needs deleting first.

- **Reading.** xlsx and csv files are not read again; their chunks are made again from the stored `document.json`. Every other file is read once more: Word, PowerPoint, HTML, Markdown, JSON and XML because their readers now record heading levels, and PDF because what counts as a PDF table changed ([How it decides](#how-it-decides)). With OCR engines installed, that run cross-checks every text-layer PDF page again and reads again each picture in those other files that has no alt text or caption, so it takes longer; nothing else costs time.
- **Chunks.** Every chunk changes: the format is `0.4.2` (14 new metadata keys, `issuer` and `parties` among them), and the new strategies cut documents in other places, so most ids change too. The first run's `changes.json` lists nearly every chunk of the folder in `chunks_added`, `chunks_changed` or `chunks_removed`.
- **Your vector database.** Apply that `changes.json` as [docs/vector-databases.md](docs/vector-databases.md#keeping-a-database-in-step) says (upsert what was added and changed, delete what was removed), and expect to embed the whole folder again: budget for the embedding of every chunk, not for the few that a normal run changes. A store that cannot hold list values needs the filters of the new list keys planned before the load (see that guide).
- **Settings.** `--chunk-chars` must be a whole number from 200 to 4,000, as `max_chars` is: a 0.3 command that passed a value outside that range now stops with a message. A `ragnaroq.toml` is new in 0.4; one that holds any table other than `[chunking]`, `[names]`, `[confirm]` and `[reject]` is refused.

### Files you did not choose

A hostile file must not hang or crash a run, or run anything.

- Each file is read in an isolated worker process, with a time limit (`--file-timeout`, 120 seconds by default) and a memory limit (`--page-memory-mb`, 2,048 MB by default). A PDF's pages also keep their own limits (see above).
- A file that breaks a limit fails alone, flagged with the limit. It is read again when you raise that limit.
- Word, Excel and PowerPoint files are zip files. Their size when unpacked (500 MiB) and entry count (10,000) are checked before any library opens them.
- XML is read with defusedxml. A file that declares entities or a DTD is refused (`xml.entities`).
- A file with more cells or lines than `--max-cells` (200,000) is read up to the limit and flagged (`xlsx.cell-limit`, `csv.line-limit`, `json.line-limit`, `xml.line-limit`, `docx.line-limit` and the rest), never refused for its size. JSON or XML nested deeper than 200 levels is refused (`json.too-deep`, `xml.too-deep`).
- HTML scripts, styles and templates are not run or read. Nothing reaches the network: a remote image is kept with its URL and flagged `image.remote-not-fetched`.
- Image paths cannot leave the file's folder.
- `ragnaroq index` never writes into your folder outside `.ragnaroq/`. While it works it uses a private folder in `TMPDIR` for each file in turn, and removes it.

### Images

Every image in a Word, PowerPoint, Excel, HTML or Markdown file is saved to `files/<file-id>/images/`: in its own format when a browser can show it (PNG, JPEG, GIF, WebP, SVG), as PNG when Pillow can open it and a browser cannot (BMP, TIFF, ICO, PPM), and otherwise as it came, with its own extension (`.emf`, `.wmf`, `.eps`, `.pdf`, else `.bin`) and the flag `image.not-viewable`. An SVG is never OCR-read. Images smaller than 32 by 32 pixels (bullets, spacers) are not saved; a flag counts them. Word pictures are read whether the file stores them as DrawingML or as older VML, and an embedded object (an OLE object such as a sheet in a document) keeps its preview picture as a figure while the object itself is flagged `docx.object-not-read`. Each picture in a Word group or drawing canvas is a figure of its own, described by its own alt text or, without one, the group's. A SmartArt graphic is flagged `docx.smartart` (`pptx.smartart` in PowerPoint), and a chart `chart.not-read`, wherever it sits, so a group holding a chart keeps its pictures. A linked picture in Word or PowerPoint, or one whose image is not in the file, is kept as a figure with no file, flagged `image.linked-not-fetched`; nothing is fetched. Pillow opens only PNG, JPEG, GIF, WebP, BMP, TIFF, ICO and PPM files, so Ghostscript never runs.

Each image has a description, from the file's caption or alt text when there is one, otherwise from the text OCR finds in it. An alt text that only says a picture is there ("Picture", "Image 3", "Figure 2", "Untitled") or is a file name or path ("chart.png") is not a description: openpyxl writes "Picture" on every image and python-pptx the file's name, so such an image is read by OCR instead. Text read from an image goes through the same two-reader rules as a scanned page, so with one reader the text is flagged (`ocr.single-reading`), not accepted. An image with neither is kept and flagged `image.no-description`. In `document.md` it appears where it sits, and it is its own chunk (`kind` `image`), so a search for "bar chart of collections" can find it.

PDF images are not extracted in 0.3.

**A model's description (optional).** With the extra `ragnaroq[describe]`, `--describe-images` asks a small local model, SmolVLM-500M-Instruct (Apache-2.0), for one sentence about each image:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[describe]"
ragnaroq index ./my-folder --describe-images --describe-download
```

It is off by default. The files (about 1 GB) are pinned to one revision, checked against SHA-256 sums, and fetched only with `--describe-download`, into `--describe-models` or the Hugging Face cache. No code from the model's repository is run. On 4 CPUs a description takes about 7 seconds an image.

The sentence is a label, marked "(model)" in the chunk's `embedding_text` and in `document.md`. It never changes a status and is never in `text`. It is kept only if it is a whole sentence of three or more words, and every number, currency, percent, date, negation, month and scale word (lakh, crore, million) in it also appears in the image's OCR text. A claim about structure ("a table with 31 rows") is not checked.

### Known limits

- PDF tables are one chunk each, not cut into rows. The fields that need more understanding (other entities, the topics, the document's own type and its main date) and a language model's second opinion on the plan come in a later release.
- **Names (0.4.1).** Only the few places where a document names its issuer and parties are read, and a strict rule must back each name, so many right names stay proposals and most issuers are missed. [Limits of the names](#limits-of-the-names) has the rest.
- A real PDF table that pdfplumber finds as a single column, and a blank worksheet whose rows hold one instruction sentence each, are read as text, not as tables. A numbered clause set as two cells side by side (the number, then its text) stays a table, and so does prose in a grid in a script written without spaces between words.
- Charts in Word, Excel and PowerPoint, and Excel chart sheets, are not read. Each is flagged `chart.not-read`.
- Excel cell comments are left out, flagged `xlsx.comments`, and shapes and text boxes on a sheet are flagged `xlsx.shapes-not-read`, not read.
- `.doc`, `.xls` and `.ppt` are not read, and neither are OpenDocument files.
- Remote images are not fetched.
- Word headers and footers, and PowerPoint footer, date and slide-number placeholders, are left out, with a flag on the document.
- Hidden Excel sheets, rows and columns are left out, with a flag. Hidden HTML text is read, and flagged `html.hidden`.
- Equations are read as plain symbols, and flagged. SmartArt, OLE objects and image fills are flagged, not read.
- Two shapes on one slide with the same name share an anchor.
- **Chunking and metadata (0.4).** Markdown and HTML ordered-list numbers are not kept, so such a document is not detected as numbered. A plain `X means …` sentence is read as a definition. A definition runs on past a full stop after an abbreviation before a figure (`Acme Inc. 2.4`), before a lower-case word, or over a semicolon, and ends at `Mr.` before a capital. A chunk's `scripts` is the scripts of the whole lines it touches. A sentence break is missed after a single capital before the full stop (`plan B. Next`) and after `etc.`, and dotted acronyms (`U.S. Government`) can give a false one. The finders do not read `5th of January 2026` or a day, month and year joined by hyphens, slashes or dots in words, and give no value to `A$` and `C$` amounts or numbers of over 30 digits. A dash range before a figure or a second currency (`Rs 5-10 lakh`, `Rs 5 - 10 lakh`, `$5-$10 million`) gives its first figure no value, and so does a dash, spaced or not, before a figure that is not a range (`Rs 500 - 2 items`, `Rs 500-2 items`), but a `to` range (`Rs 5 to 10 lakh`) reads as Rs 5, without the scale. A dot-grouped number with three digits after the dot and nothing after them is read as a decimal (`Rs 5.000` is 5), and `1.000,50` gets no value. An anchor that leaves only a little room is repeated on later pieces only above 12 characters of room. [CHANGELOG.md](CHANGELOG.md) has each, with its cost.
- `ragnaroq convert` saves the pictures of a file that is not a PDF but does not OCR or describe them, as `ragnaroq index` does when engines are on.
- **Search and serve (0.6).** The server is local only, over stdio. Keyword search splits words in Devanagari and similar scripts at their vowel signs, and keeps its index in memory (337 MiB for 50,000 chunks of real text). Vector and hybrid search need `ragnaroq[embed]` and `ragnaroq index --embed`. [docs/serving.md](docs/serving.md#limits) has the rest.
- **The model-backed readers run in CI against fakes only.** The image describer, the third reader and the names reader are tested there with stand-ins for their models; their tests with the real models run only on a machine that holds the model files, and are skipped in CI. Tesseract and EasyOCR run for real in CI. The names model was measured on the held-out sets with the real pinned model ([Measuring the names](#measuring-the-names)).

## Search and serve

An indexed folder can be searched from the command line and from Python, and served to a model through MCP. Every hit carries its `cite`, its `status` and its ids, so an answer can be traced to its lines. [docs/serving.md](docs/serving.md) has every option, the tools' fields, the filters and the limits.

**Search, with the core install.** Keyword search (BM25) over the chunks' `embedding_text`:

```bash
ragnaroq search ./my-folder "when are returns due"
ragnaroq search ./my-folder "penalty for late filing" --k 5 --filter file_type=pdf --filter date_from=2026-01-01
ragnaroq search ./my-folder "penalty for late filing" --json      # the whole result, each hit's whole text
```

```python
from ragnaroq import search

result = search("my-folder", "when are returns due", k=5)
for hit in result.hits:
    print(hit.cite, hit.status, hit.text)
```

Given a path, a search loads the folder again. For many searches, keep a loaded folder and an embedding model, `ServedFolder.open(...)` and `LocalEmbedder()` of `ragnaroq.serve`, and pass them to each one ([docs/serving.md](docs/serving.md#search) shows how).

`--filter KEY=VALUE` narrows the chunks searched by `status` (accepted and flagged by default; `status=all` adds blocked text), `path` (exact, a folder prefix ending in `/`, or a glob), `file_type`, `kind`, `issuer`, `parties`, `references`, `terms`, and a date range, `date_from` and `date_to`.

**Embeddings, optional.** A local embedding model keeps a vector index of the chunks beside them, in `.ragnaroq/index/`, and search then fuses the keyword ranking with the vectors' (hybrid):

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[embed]"
ragnaroq index ./my-folder --embed --embed-download     # the first time: fetches the model's files (134 MB)
ragnaroq index ./my-folder --embed                      # later runs embed only the texts that are new
```

The model runs on the CPU and offline, from files pinned to one revision and checked against their SHA-256; its files are fetched only with `--embed-download`, into `--embed-models` or the Hugging Face cache. The index never changes the chunks or `changes.json`. The default model is `bge-small-en-v1.5`, an English model; for text not in English, use `--embed-model multilingual-e5-small` with `index`, `search` and `serve` alike, since each model keeps its own index.

The default was chosen on a set of paraphrase questions, worded unlike their answers, split at random into a tuning half of 77 questions and a held-out half of 78, scored once after the choices were frozen. On those questions vector alone ranked better than hybrid (fused at k = 20) on the tuning set (0.598 against 0.524 MRR) and on the held-out set (0.574 against 0.513). On the generated set, whose questions share their answers' words, hybrid ranked best at k = 60, the constant when the models ran (0.877, against 0.862 for vector and 0.830 for BM25); hybrid at k = 20, the constant it ships with, was not scored on that set. Hybrid stays the default because it ranks above BM25 (0.513 against 0.425 on the held-out set); `--retriever vector` asks for the vectors alone. [CHANGELOG.md](CHANGELOG.md) has every number, with the speed and the memory.

**An MCP server, optional.** `ragnaroq serve` serves the folder, read-only, over stdio to an MCP host on the same machine: a desktop assistant, an editor's agent or any other host. It has four tools: `search` (with the same filters), `list_documents`, `get_document` (a document line by line, a page at a time) and `get_chunk` (a chunk with its section or its neighbours). Their descriptions tell the model that flagged text did not pass the trust rules and that every answer cites its `cite`.

```bash
pip install "ragnaroq[serve]"
ragnaroq serve ./my-folder
```

A host starts the server as a command and its arguments, under a name of your choice in its MCP settings:

```json
{"command": "ragnaroq", "args": ["serve", "/path/to/folder"]}
```

The server serves the latest index that `ragnaroq index` has written whole, writes nothing, and never downloads a model: with `--embed`, fetch the model's files once with `ragnaroq index --embed --embed-download`, or pass `--embed-models DIR` among the arguments. A host starts the server with few of your environment variables, so if your Hugging Face cache is not in `~/.cache/huggingface` (you set `HF_HOME`, `HF_HUB_CACHE` or `XDG_CACHE_HOME`), pass `--embed-models DIR`, or set that variable under `env` in the host's settings for the server.

**Local only.** Search, the embedding model and the server run on the machine that holds the folder, and nothing is sent anywhere. Serving from another machine, over HTTP with logins, comes next.

## What comes out

**`document.json`** is the full record. For each page: its kind (`native`, `scanned`, `blank`, `failed`), and every line with its box in PDF points, the exact text the reader returned (`raw`), the NFC-normalised `text`, where it came from (`native` or `ocr:<engine>`), every other engine's reading of the same place, its `status`, and the `flags` that explain any status other than `accepted`. Tables keep every cell with its box; an empty reading is `null`, never a guessed blank.

**`document.md`** is Markdown in reading order. Headings become `##`, the lines of a paragraph are joined, tables become Markdown tables. Page breaks and review flags are HTML comments (`<!-- page 3 -->`, `<!-- flagged: date.ordinal-suffix -->`), so a model sees them without mistaking them for content. Slides, sheets and bodies are marked the same way (`<!-- slide 4 -->`, `<!-- sheet Rates -->`).

`document.md` is for viewing, not a sanitiser. Text from the file has `\ [ ] < > &` escaped, so an image, a link, raw HTML or a comment ending in the file's text cannot break out. Block structure from the file's text can still render (a line starting with `#` is a heading, `-` a list), and a bare URL becomes a link in a viewer that links bare URLs (GitHub-flavoured Markdown). For a PDF this is the one change in 0.3: `document.md` now escapes those characters. `document.json`, the chunks and the evaluation are unchanged.

A chunk's `text` is the file's own text, raw, not escaped. Escape it before you show it as Markdown or HTML.

**`chunks.jsonl`** has one JSON object per line, built to load into any vector database as it stands ([docs/vector-databases.md](docs/vector-databases.md)):

| Field | Use |
| --- | --- |
| `id` | A UUID made from the file's path, its content hash and the chunk's line ids (for a table's summary chunk, its table's id, as `p1-t2`): stable for the same path, content and lines. Upsert by it |
| `embedding_text` | What to embed: the title and heading, then the text |
| `text` | What to show |
| `anchors` | Where it came from: for a PDF a page, bounding box and line ids per page; for a spreadsheet table its cell range; otherwise `from` and `to` anchors per part. `metadata.anchors_json` holds the same as a string, capped at 20,000 bytes |
| `metadata` | No nulls, the same keys on every chunk, 33 of them: `schema_version`, `file_id`, `path`, `file_type`, `file_sha256`, `kind`, `status`, `rules`, `sources`, `cite`, `part`, `part_index`, `page_first`, `page_last`, `heading`, `title`, `chars`, `anchors_json`, `image_path`, and, new in 0.4, `strategy`, `parent_id`, `parent_cite`, `heading_path`, `dates`, `date_first`, `date_last`, `periods`, `references`, `terms`, `scripts`, `part_of`, and, new in 0.4.1, `issuer` and `parties`, which stand after `terms`. Every value is a string, integer, float or boolean, except `dates`, `periods`, `references`, `terms`, `issuer` and `parties`, which are lists of strings |
| `metadata.cite` | A citation on every chunk: `native.pdf, p. 1`, `rates.xlsx, Rates!A1:D12`, `guide.docx, ¶18–¶24` |
| `metadata.status`, `metadata.rules` | `accepted`, `flagged` or `blocked`, and the rules that fired (comma-separated). Filter on this |
| `metadata.sources` | `native`, `ocr:tesseract`, … (comma-separated) |

The new keys, in 0.4:

| Key | Holds |
| --- | --- |
| `strategy` | The strategy that cut the chunk |
| `parent_id`, `parent_cite` | The chunk's parent (its section, numbered paragraph, question, table, slide or record) as a UUID and a citation; every chunk of one parent has the same. Search with a small chunk, answer with its parent |
| `heading_path` | The headings above the chunk, `Part II › Section 4` |
| `dates`, `periods`, `references`, `terms` | Lists of strings: the ISO dates, the periods, the references (`section 10(46)`) and the defined terms in the chunk, in order, each once, at most 50 values. A chunk with none holds `[""]`, because Chroma refuses an empty list and every chunk keeps the same keys |
| `date_first`, `date_last` | The earliest and the latest date of the chunk as integers, `YYYYMMDD`, `0` when there is none, for range filters |
| `scripts` | The scripts of the whole lines the chunk is cut from (`Latn`, `Deva`), usually one. A table's, and a heading-led chunk's, may name two: `Deva+Latn`; so may a chunk cut from a line that holds two scripts |
| `part_of` | `2/3` when a unit was split into three pieces and this is the second, else `""` |

The new keys, in 0.4.1:

| Key | Holds |
| --- | --- |
| `issuer`, `parties` | Lists of strings: the names of the issuing body and of the parties of the document the chunk is from, the same on every chunk of it (at most 50 values each). A chunk with none holds `[""]`, and so does every chunk when the names stage is off ([Names](#names-issuer-and-parties)) |

A figure is its own chunk, with `kind` `image`, its description as the text and its saved file in `image_path` (relative to the file's folder in `.ragnaroq/files/`).

What a chunk holds depends on the document's strategy ([Chunking strategies](#chunking-strategies)). A chunk never cuts a word, and cuts a sentence only when one sentence is longer than `chunk_chars`; it may run across a page break. A table is always its own chunk, and has a summary chunk besides (`kind` `summary`). A defined term is a chunk of its own too (`kind` `definition`), made of whole sentences. A PDF table is one chunk. A table of any other file is cut into groups of rows that fit `chunk_chars` (1,200 characters by default), each with the table's header row (its first row) above it, so every chunk reads on its own and stays small enough for a store's metadata limit. A row longer than that is a chunk of its own. A table shows only the rows and columns that hold a cell, so an empty row or column inside a sheet, or one value far from the rest (`XFD1048576`), never widens a chunk or `document.md`; the citation still names the exact cells. Each group has its own id, anchors and citation: for a sheet, the range its rows cover (`rates.xlsx, Rates!A32:C60`).

## Metadata: `metadata.json`

Every document gets a description made by rules, in `files/<file-id>/metadata.json` (`metadata.json` beside `document.json` for `ragnaroq convert`). A folder also gets a master file, `.ragnaroq/metadata.json`. `ragnaroq schema --metadata` prints the schema of one document's entry (also in `schemas/metadata.schema.json`): a per-file `metadata.json`, and each element of the `documents` list of the folder's file. The folder's file as a whole has no schema of its own. A file that failed has no `metadata.json` in its folder (a stale one from an earlier run is removed), and the entry in `files/<file-id>/` always has an empty `files` list: the names a document names are found at the end of the run, and are in the folder's file only.

Every value is grounded: it says where it came from.

```json
{ "value": "2026-01-05", "text": "5th January, 2026", "line_ids": ["p1-l7"], "cite": "p. 1, ¶2", "status": "accepted" }
```

`text` is the words as they stand in the line. `value` is the normalised form, or `""` when it cannot be normalised without guessing (`05/01/2026` is a day first in some places and a month first in others). `status` is the lowest status of the lines the value came from, so you can use only what passed the rules. Lines left out with `--exclude-script` give no values.

A document's entry holds:

| Field | What it holds |
| --- | --- |
| `path`, `format`, `sha256` | The file |
| `title` | The first heading, else the first line, else the file name |
| `kind` | One of seven (below), with `because`: the counts that decided it |
| `dates`, `periods` | Dates (`5th January, 2026`, `2026-01-05`, `05/01/2026`) and year spans or parts of years (`2026-27`, `FY 2025-26`, `Q3 2026`) |
| `amounts` | Amounts with a currency symbol or code, and percentages; `lakh`, `crore`, `million` and `billion` are understood |
| `references` | `section 10(46)`, `Article 21`, `Schedule II`, `Notification No. 1/2026`, web addresses |
| `files` | Names of other files of the folder that the document names (folder runs only) |
| `structure` | Counts: headings and their depth, numbered paragraphs, provisos, explanations, question-answer pairs, definitions (each with its term), tables, the share of the text in tables, figures, slides, records |
| `length`, `scripts`, `trust` | Characters and parts; the scripts and their shares; the shares of lines accepted, flagged and blocked |
| `chunking` | The strategy, its parameters, who chose it and why |

A list field holds at most 1,000 values. Past that it is cut and the entry carries the flag `metadata.list-limit`, naming the field. Every pattern is linear in the text, so a hostile file cannot stall a run.

The folder's file has seven parts: a `catalogue` (every file, with its title, kind and status; a file that failed or was skipped has no entry of its own), the `documents`, the `links` between them (a file that names another file by its name or path, and a reference to a numbered instrument such as `Notification No. 1/2026` to the document whose title holds the same reference), a `glossary` of every defined term, sorted by term, then path, and the `names`, `proposals` and `confirm` of the names stage (empty when it is off). It is made again at the end of every run from the files' entries, which is cheap.

The issuer and the parties are read by an optional local model in 0.4.1 ([Names](#names-issuer-and-parties)). With it on, a document's entry also holds `issuers`, `parties`, `proposed`, `aliases` and `places`, and the folder's file fills `names`, `proposals` and `confirm`. What needs more understanding, such as other entities, the topics and the document's own type ("circular", "invoice"), comes in a later release.

## Names: issuer and parties

New in 0.4.1, optional and off by default. A small local language model reads the few places where a document names who issued it and who its parties are, and rules check every name it gives. A vector database can then be filtered by them: only the notices of one authority, only the contracts with one company.

Two keys on every chunk hold them:

| Key | Holds |
| --- | --- |
| `issuer` | The names of the bodies the document says issued it: its letterhead, an "Issued by" sentence, the signature of a notice or a letter |
| `parties` | The names of the parties a signed contract or agreement is made between, people included when the document makes them parties |

Both are lists of strings, the same on every chunk of a document, and each value is the name of its group in the folder ([Grouping names](#grouping-names)). A list holds at most 50 values, and a chunk with none holds `[""]`, as the other list keys do. Only names that a rule backed or that you confirmed are there, and only from accepted lines. The stage never changes a chunk's `text`, `embedding_text` or id, so a change of names needs no new embeddings: a store updates the payload. [docs/vector-databases.md](docs/vector-databases.md) shows the filters.

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[semantic,formats]"
ragnaroq index ./my-folder --semantic --semantic-download
```

The `formats` extra reads Word, Excel, PowerPoint, HTML and Markdown files; leave it out if the folder holds only PDFs and the formats of the core install.

The rules are strict on purpose: a wrong name on a chunk would be a wrong filter, so they let a right name go before they let a wrong one through. On the held-out documents they were scored on, no value on a chunk was wrong, 57.5% of the labelled parties reached the chunks and no issuer did ([Measuring the names](#measuring-the-names)). A name the model found that no rule backs is kept as a proposal, and an entry in `[confirm]` of `ragnaroq.toml` confirms it when the name stands on an accepted line.

### How names are found

**Places.** Rules pick the places where a document names its issuer and parties, from the stored `document.json`. Excluded lines are left out. Each place is a run of whole lines or sentences:

| Place | What it is | Caps |
| --- | --- | --- |
| `opening` | The first lines: letterhead, title block, "From:", "To:" and reference lines, up to the first body paragraph of more than 30 words; a table among them adds its cells. For a deck, the first slide; for a sheet, the rows of its first table | 12 lines, 1,000 characters |
| `issued-by` | A sentence with "issued by", "published by", "prepared by", "by order of" or "on behalf of" | 3 sentences |
| `between` | A sentence with "between … and …", "by and between" or "made / entered into … between", on the first three pages or in the first fifth of the document | 3 sentences |
| `definition` | A bracketed role definition: `Acme Ltd (the "Contractor")`, `Acme Ltd (hereinafter "the Supplier")`, `Acme Ltd ("Licensee")` | 10 |
| `signature` | The last lines, and each line that starts with "Signed", "For and on behalf of", "By:", "Name:", "Title:" or "Authorised signatory", with the line above it | 15 lines, 1,000 characters |

The lines each place took are recorded in the document's `places`, so a reviewer can see what was read.

**A pinned local model reads them.** The places go to the model in document order, each under a marker that names its kind (`[opening]`, `[between]`), at most 4,000 characters a document. A passage that is in two places goes once. A passage that would pass the limit is left out, and a later, shorter one still goes in. A document with no place gets no model call. A document whose places hold no passage that fits is still sent, with an empty input, so no name the model gives can be grounded; that takes every line over 1,000 characters (so there is no opening and no signature) and every issued-by, between or definition sentence over about 4,000. The model has a fixed prompt and three fixed examples (a notice, a contract and a letter, about invented organisations). It answers with JSON of exactly the shape `{"issuer": [...], "parties": [...]}`, which may stand in one fenced `json` block. Anything else, or more than 10 names in a list, gives no names and the flag `names.unreadable`. Decoding is greedy, with at most 200 new tokens, so on one machine the same files and the same input give the same reply.

**Exact quotes.** A name counts only where it stands as the model wrote it, in a passage the model read: the same letters, case and punctuation, with only runs of whitespace forgiven, and not inside a longer word ("Acme" inside "Acmeco" does not count). A party is also found in the text's own spelling when that differs from the reply's only in letter case, or in how a quote mark or apostrophe is written ("ACME LTD" for "Acme Ltd", "O’Neil" for "O'Neil"). The reply's own spelling is tried first, and the value is written as the text spells it. An issuer must match exactly. A name the text does not hold is dropped, and the flag `names.unquoted` counts the drops.

Before that search a name is cleaned: surrounding quotes, a trailing `,`, `:` or `;`, and leading lower-case words such as "the" are removed. A lower-case word that holds a capital or a digit ("eBay", "i3") is a name word and stays. The name must then look like a name. If it does not, it is dropped, with no value and no proposal (unless the model gave only the role term of a definition that names it: then the defined name is a proposal, `named only by its role term`). It is dropped when it:

- is a role word or a run of them ("the Seller", "Party A", "Disclosing Party", "Director");
- starts or ends with a document word, as a document's title or type does ("Services Agreement", "Revenue Procedure");
- holds a trade-name or former-name marker ("dba", "d/b/a", "fka", "formerly", "trading as", "known as");
- holds a word of punctuation alone, other than "&" or a dash ("Acme Ltd / Beta Inc.", "Section 2 --- Prices", "[●]");
- starts with a cue, in any case: the word "From", "To", "By", "Name", "Title" or "Signed", or "Issued by", "Published by", "Prepared by", "On behalf of" or "For and on behalf of". So real names such as "From You Flowers, LLC", "Title Resources Guaranty Company" and "To Go Brands Inc." are dropped too;
- starts with a legal suffix, or holds ":";
- has a description after a comma ("Acme Ltd, a company incorporated in England");
- ends in "of", "the", "for", "and", "&" or a particle such as "de" or "van";
- is shorter than 2 characters or longer than 200.

`[confirm]` can still put such a name on a file's chunks when it stands on an accepted line in a place the stage read: a confirmed value must be quoted, but its shape is not tested.

A role term the document defines ("the Contractor" in `Acme Ltd (the "Contractor")`) becomes the defined name only when the model also gives that name itself. Otherwise the defined name is a proposal (`named only by its role term`). A role term defined with two names, or with none, is dropped.

**Which documents have parties.** A document makes parties only when its parties executed it. It needs both of these:

- **An execution block:** a line that starts with one of these:
  - "By:", "Name:", "Its:", "Per:" or "Signature:", or the same word in capitals, with any space before the colon ("NAME :");
  - "By /s/" or "BY /s/", "/s/", or "\s\";
  - "Signed" or "SIGNED", then "by" or "for" in lower case or in capitals ("Signed by", "SIGNED FOR", "Signed BY");
  - "Authorised", "Authorized" or "Legal", or the same word in capitals, then "Signatory" or "Representative" with or without its capital or in capitals, then a colon, with any space before it ("Authorised signatory:", "LEGAL REPRESENTATIVE :").

  Or a line that starts, in any case, with "In witness whereof", "In witness thereof" or "In witness hereof"; with an acceptance, two of "accepted", "agreed", "acknowledged" and "confirmed" joined by "and" or "&", with "to" allowed after the first ("Accepted and agreed", "Agreed to and accepted", "Acknowledged & confirmed"); or with "Accepted as of". Or a line that ends in "(Seal)", "(Signature)", "(Corporate Seal)" or "(Common Seal)", in any case.
- **A naming signal:** a formation sentence in a between or issued-by place, or a contract title on a line of the opening.

A formation sentence forms the document. It holds "between". A sentence with "among" or "amongst" and no "between" counts only when it also holds an issuing cue such as "on behalf of", because the between place takes only sentences with "between" and the issued-by place only sentences with a cue. So most "by and among" preambles form nothing. A formation sentence starts with "This", or with a title: every word up to its first document word starts with a capital letter or a digit (to, and, for, the and "&" aside), and its first word is not "The", "A", "An" or a word such as "Under", "Whereas" or "Section". Either way, its first document word stands before that "between" and is a contract word. These form the document: "This Agreement is made between …", "THIS SOFTWARE DEVELOPMENT AGREEMENT … by and between …", "Supply Agreement dated … between …". A sentence about an agreement between others forms nothing: "The proposed Consent Decree, entered into between …", "Under the Settlement Agreement between …", "Approval of the … Compact Amendment Between …" (a title with "of" before its document word), "Description: … Agreement between …" (a field label).

A contract title is a line of the opening whose words all start with a capital or a digit (of, to, and, for and the aside), and whose first or last word is a contract word: "AGENCY AGREEMENT", "Exhibit 10.65", "Contract of Employment". The contract words are agreement, contract, licence, license, lease, deed, amendment, addendum, schedule, exhibit, annex, appendix, terms, conditions and statement, with "memorandum" only in "memorandum of understanding" or "memorandum of agreement", and "letter" only in "letter agreement".

So an unsigned contract makes no parties, and nor does a notice or a guidance document with no execution line. A role definition or a "Party A:" label alone is no naming signal, because notices define short names too.

**One role for each document.** No rule backs an issuer in a document that makes parties, and no rule backs a party in one that does not. The rules that back an issuer from a sentence or a signature work only in a document with no between place, no role definition, no formation sentence and no contract title: the issuer gate. The letterhead rule works only in a document with no formation sentence and no contract title. So a contract has an issuer only through `[confirm]`.

**A backing rule for each role.** The model says which role a name has. A rule must then back that same role at one of the name's occurrences, and its name is recorded in `backed_by`:

| Rule | Backs a name that stands |
| --- | --- |
| `issuer.letterhead` | At the start of a line of the opening, or after "From:" alone. The rest of the line is at most a short address or contact part: no sentence, no lower-case word but links and contact words (tel, fax, email), and no "of", "and", "the" or "&" at its end. The name ends like an organisation's: in a legal suffix, or in a word such as authority, bank, board, council, department, office, service, trust or university. In a document with a between place or a role definition, a name the reply also gives as a party, or that a role definition names, is not backed (`a party of this contract`) |
| `issuer.issued-by` | In a document that passes the issuer gate, right after an issuing cue that starts its sentence: "Issued by", "Published by", "Prepared by", "By order of" or "On behalf of" (also "For and on behalf of", and any of them after "Signed"), with one "the" allowed. "This notice is issued by X" backs nothing |
| `issuer.signature` | In the signature of a document that passes the issuer gate, on a line of its own or after "For" or "On behalf of", ending like an organisation's name |
| `party.between` | In a formation sentence, after its "between", "among" or "amongst" and before the clause ends (at ";", at a comma followed by "which", "who", "whose" or "that", at "whereas", in any case, or at the sentence's end, outside brackets), as one of the things it joins: right after that word or "and" (one "the" skipped), after a comma, semicolon or colon, or after an enumerator such as "(1)". Also a name that is a whole line of the opening directly after a "BETWEEN" or "AND" line, or directly before an "and" line (a cover block), and a whole name after "Party A:" or "PARTY 1 :" at the start of a line of the opening (a party label). A cover block's or party label's name holds no capitalised "TO", "ON" or "BY" |
| `party.definition` | As the exact name of a bracketed role definition (`Acme Ltd (the "Supplier")`), or as a whole name followed by its own role definition, with at most a short descriptor that starts with "a" or "an" between them ('Beta Corp, a Delaware corporation ("Beta")'), standing after "between", "and", "by", a comma, a semicolon, a colon or an enumerator. Never in a recital (a passage that starts with "Whereas"), and never right after "of", or "of" and "the", "a" or "an" ('a wholly owned subsidiary of Gamma plc ("Gamma")'). Never when the bracket's term names a document: its last word is a contract word or one of indenture, plan, note, certificate and prospectus ('Lehman Brothers Inc. (the "Original Remarketing Agreement")'). And never for the last of a list of names right after "to" whose plural term is followed by "pursuant to" and the title of another document ("the Underwriting Agreement", "an Old Deed"), unless the clause says "hereby" ('sold to X and Y (the "Underwriters") pursuant to the Underwriting Agreement'). The list is read only in the 200 characters before the name, so a longer one is not refused |
| `party.signature` | In the signature: after "For and on behalf of", or alone on the line directly above a "By:" or "Name:" line. A line above two signature blocks side by side backs a name only when the line is exactly two of the reply's party names, or one of them twice |

Every rule but a definition's exact range needs the whole name, not the start of a longer one: "Acme" is not backed by "Acme Ltd", "Acme-Beta Ltd" or "Acme (UK) Ltd". A name is never moved from the role the model gave it to the other.

**People.** A person can be a party when the document makes them one, such as an employee in an employment contract. A person who signs for an organisation is not: a name after "By:" or "Name:" in a signature is a proposal (`signs for a party`). Nor is a person who acts for a party. No party rule backs a name after "represented by", "by its", "through its", "acting through", "in the person of", "legal representative" or "authorised representative" in its part of the clause. Nor does one back a name followed by ", acting on behalf of", ", acting for", or a title and "of" or "for" ("Mr. R. Kumar, Managing Director of Kumar Textiles Ltd"). The titles are director, president, chairman, chairwoman, chairperson, secretary, treasurer, CEO, CFO, COO and "chief … officer".

**Proposals.** A name the text gives whose role no rule backs stays in the document's `metadata.json` as a proposal, with its role and a plain reason: `no rule backs issuer: the name follows "under the authority of"`, `signs for a party`, `a party of this contract` or `named only by its role term`. A proposal never reaches a chunk. The folder lists every proposal for review, and an entry in `[confirm]` confirms one when the name stands on an accepted line ([`[confirm]`](#ragnaroqtoml-names-confirm-and-reject)).

**Only accepted lines.** A value reaches a chunk only when every line it cites is `accepted`. A name on a flagged or blocked line is a proposal (`line flagged`, `line blocked`), because a misread name would be a wrong filter value. So names from a text-layer PDF reach chunks only when its lines are accepted: cross-checked by OCR, or under `--trust-native`. A line of a PDF that the reader takes for a table is never accepted, even under `--trust-native`, so a name that stands only on such lines never reaches a chunk. `[confirm]` cannot give a name that stands only on flagged or blocked lines either.

[references/names/README.md](references/names/README.md) records each rule, why it was made and what it costs, round by round.

### Switching it on

`--semantic` turns the stage on for `ragnaroq index` and `ragnaroq convert`. Four more flags go with it:

- `--semantic-models DIR`: the folder that holds the model's files. Without it, the Hugging Face cache.
- `--semantic-download`: fetch the missing files, into `--semantic-models` or the cache. Without it nothing is fetched, and a run whose files are missing stops with exit code `1` and a message that names this flag.
- `--semantic-seconds SECONDS`: the time one document may take the model (default 31). A document over it gets no names and the flag `names.timeout`; a later run asks again only under a longer limit.
- `--semantic-budget SECONDS`: the time the model may spend in one run. Documents it does not reach are flagged `names.budget`, and a later run names them.

The extra `ragnaroq[semantic]` holds PyTorch and transformers, in the same ranges as `ragnaroq[vlm]`; the core install does not change. The model is Qwen3-1.7B (`Qwen/Qwen3-1.7B`, Apache-2.0), loaded in bfloat16: about 4.1 GB of files. Its files are pinned to one revision and checked against SHA-256 sums before anything is loaded; they are safetensors only, and no code from the model's repository is run. It runs offline on a CPU, and only `--semantic-download` uses the network.

On the build machine (4 CPUs, 15.7 GiB of RAM, no GPU) it peaked at 4.50 GiB of resident memory in the bake-off that chose it. A document asked took a median of 5.30 seconds on the tuning set (95th percentile 10.42, maximum 19.29), and 7.01 seconds on held-out set B (95th percentile 11.78, maximum 12.01). The default limit of 31 seconds is three times the 95th percentile measured when the model was chosen (10.33 seconds), rounded up. The one-time load of the model is not counted in a document's seconds. A model that will not load fails the document (`names.failed`), and a later run asks again.

Turning the stage on or off, or changing its model or its settings, never reads a file again, runs OCR or cuts chunks again: the stage reads only the stored `document.json`, and a change of names only relabels chunks. The `names.*` flags (`names.unquoted`, `names.unreadable`, `names.timeout`, `names.failed`, `names.budget`) only inform; they never change a file's status. An index run says on stderr how many documents the model could not read (timed out, failed, or not reached within the budget). A failed or skipped document is asked again on the next run, and a timed-out one only under a longer limit.

`ragnaroq convert FILE --out DIR --semantic` names one file and labels its chunks in `DIR`. It reads no `ragnaroq.toml`, so `[names]`, `[confirm]` and `[reject]` do not apply to it.

### `ragnaroq.toml`: `[names]`, `[confirm]` and `[reject]`

Three tables join `[chunking]` ([Overrides](#overrides-ragnaroqtoml)):

```toml
[names]
"Internal Revenue Service" = ["IRS", "I.R.S."]

[confirm]
"notices/notice-2026-07.pdf" = { issuer = ["IRS"] }
"contracts/acme.docx" = { parties = ["Acme Ltd", "Beta Corp"] }

[reject]
"contracts/acme.docx" = { parties = ["Gamma plc"] }
```

- **`[names]`** gives a group's name and its variants. It is applied before the acronym rule, which never joins two of its groups. Its spellings are compared as grouping compares them, with case, punctuation and the short form of a legal suffix set aside (Ltd and Limited fold together, Ltd and Inc do not; [Grouping names](#grouping-names)), so it can join groups but cannot split names that fold together. Two entries whose spellings fold together, such as `"Acme Ltd"` and `"ACME Limited"`, are an error that names both lines, and a variant listed under two names is an error that names its line; a name and its own variants may fold together.
- **`[confirm]`** puts names on one file's chunks, with `backed_by` `ragnaroq.toml`. It takes the file's exact path from the folder's root, not a pattern: a path that holds brackets, `*` or `?` is written as it is (`"scans/Supply [signed].pdf"`). A value must still be quoted: the text of a proposal, or of a name in a place the stage read for that file, on an accepted line. A value that is not, or that stands only on flagged or blocked lines, is reported with its line and ignored. Each entry of the folder's `proposals` gives the line to paste for its one name (`confirm`).
  - **One entry for each file.** To confirm several names of one file, put them in one entry, as `"contracts/acme.docx"` above, with `issuer = [...]` beside `parties = [...]` when it needs both. The folder's `confirm` gives that entry for each file with a proposal: one line with every name proposed for it, each once. It holds every proposal, so take out any name you do not want confirmed before you paste it. When the file already has an entry, add the new names to that entry instead. The same path twice under the `[confirm]` or `[reject]` header, or in a `[confirm."path"]` table, stops the run with a message that names both lines and says to merge them; written another way (a quoted `["confirm"]` header, or `confirm."path"` keys before any header), it stops the run with TOML's message and its line.
  - **The line keeps the model's role.** A party the model gave only as the issuer is proposed as an issuer, so its line says `issuer`. To put it on the chunks as a party, write it under `parties`.
- **`[reject]`** takes names off one file, backed or proposed, by its exact path, written as it is, as for `[confirm]`. Write each name as the document writes it: the `text` of the value or proposal in the file's `metadata.json`, not the group name on its chunks. Case counts; only runs of whitespace are forgiven. A name that matches nothing is ignored without a note.

A mistake stops the run before any file is read, with a message that names the line, as for `[chunking]`; any other table is still an error. A `[confirm]` or `[reject]` key that names no file of the run (one that is not in the folder, or that failed or was skipped) is reported with its line and not applied; when the key holds `*`, `?` or `[`, the note adds that a key is an exact path, not a pattern. Editing the three tables relabels chunks: it never calls the model, reads a file again or cuts chunks again. With the stage off they are not applied, and a run says so once.

### What the stage writes

- **`files/<file-id>/names.json`**: the model's raw reply, with the model, the SHA-256 of what it read, the time limit and the seconds it took. It is keyed by the file's content, how the file was read, the model and the version of what the model reads (`NAMES_VERSION`), so a run with the same key never asks the model again. The rules that back a name have their own version (`BACKING_VERSION`): when it changes, every file is named again from the answer kept here, without the model. A run with the stage off keeps it, so turning the stage back on costs nothing. A timeout is kept with its limit; a failure, and a document the budget did not reach, are not kept and are asked again on the next run. `convert --semantic` writes it into `--out`.
- **A document's `metadata.json`** gains `issuers` and `parties` (each value grounded as every value is, with `backed_by` and the model that found it), `proposed` (each with its role and reason), `aliases` (the acronyms the document spells out beside one of these names, on accepted lines) and `places` (the lines of each place read). A name's `value` there is `""`, and its `text` is the name as written.
- **The folder's `.ragnaroq/metadata.json`** gains `names`, every group once, with its name, its roles, its variants and its documents (for each, the text as written, `backed_by` and the citation), `proposals`, every proposal, with its file, role, text, group, reason, citation and its line for `[confirm]` (`confirm`), and `confirm`, one entry for each file with a proposal, with its path and its whole `[confirm]` entry (`confirm`), which holds every name proposed for the file. A line confirms a name only when it stands on an accepted line, so it does not work for a `line flagged` or `line blocked` proposal whose name stands on no accepted line. In its `documents`, each issuer and party has as its `value` the name of its group, the value its chunks carry.

### Grouping names

At the end of every index run the confirmed names of the whole folder are grouped. Two names are one group when:

1. **They differ only in case and punctuation:** they are the same after Unicode NFKC, case-folding, removing `.,'’"` and hyphens, and collapsing whitespace.
2. **They differ only in a legal suffix and its abbreviation:** Ltd and Limited, Inc and Incorporated, Co and Company, Corp and Corporation, Pvt and Private, LLC and L.L.C. A different suffix never groups: Ltd is never Inc.
3. **A document of the folder spells out an acronym** of 2 to 8 capitals beside a full name, as `Full Name (ACR)`, `ACR (Full Name)` or `Full Name (the "ACR")`, and the acronym's letters are the initials of the full name's words. The pair only joins two names that are already confirmed values of the folder; it never adds a name. An acronym spelled out to two different names joins neither. Initials alone never group, because they would merge different organisations.
4. **`[names]` says so.** It is applied first. It can join groups, but it cannot split names that rules 1 and 2 make one.

A group's name is its `[names]` key if it has one. Otherwise it is the longest variant that is not an acronym; ties go to the variant in the most documents, then to the first in sorted order. Groups and their names are made from confirmed values and `[names]` only: a proposal can never rename a group or merge two. Because grouping is folder-wide, a new file can rename a group; the run then rewrites the two keys of the chunks concerned, without cutting them again, and lists the chunks whose `issuer` or `parties` changed in `chunks_changed`. `convert --semantic` groups the one document's own names.

### Measuring the names

`ragnaroq evaluate FOLDER --names LABELS --out DIR` names a copy of the folder and scores the values on its chunks against hand-written labels: a value is wrong when it is not a labelled name of that document and role, and a wrong merge is wrong. [docs/evaluating.md](docs/evaluating.md#evaluating-the-names) has the details.

The release gate, on a held-out set of public contracts, irs.gov documents and Federal Register notices scored once: no wrong value on a chunk, for issuer and parties alike, and at least half the labelled parties covered. Issuer coverage is reported, with no floor.

| Set | Issuer: right / wrong / labelled | Parties: right / wrong / labelled | Seconds a document asked: median, 95th percentile, maximum |
| --- | --- | --- | --- |
| Held-out set A, scored once, at the rules of tuning round 5 | 0 / 0 / 26 (0%) | 14 / 2 / 40 (35%) | 6.65, 10.25, 14.61 (31 documents) |
| Held-out set B, scored once, at the final rules of 0.4.1 | 0 / 0 / 27 (0%) | 23 / 0 / 40 (57.5%) | 7.01, 11.78, 12.01 (33 documents) |
| Tuning set, at the final rules of 0.4.1 | 7 / 0 / 23 (30.4%) | 30 / 0 / 45 (66.7%) | 5.30, 10.42, 19.29 (46 documents) |
| Tuning set, at the rules of 0.4.2 | 7 / 0 / 23 (30.4%) | 30 / 0 / 45 (66.7%) | 4.05, 8.40, 14.12 (46 documents) |

Set A was scored before the one-time load of the model was taken out of the clock, so the seconds of the first document asked there include the load; set B and the tuning set were scored after that change.

Set A failed the gate. The rules were then fixed on other documents (the tuning set and a development set of real documents from outside every reference set), frozen again, and set B, kept unread for this case, was scored once: it passes. 0.4.2 reads a page of PDF prose as text, not as a one-column table, and adds two guards on role definitions; the held-out sets were not scored again. On the development set it covers 51.4% of the labelled parties with no wrong value, against 43.4% at 0.4.1. The reports are in [references/results/](references/results), and the [changelog](CHANGELOG.md) gives every number.

### Limits of the names

- **Only the places are read.** A name given only elsewhere is missed. Issuer coverage is low for this reason: many issuers are named only where the rules do not look, such as the `AGENCY:` field of a Federal Register notice or the subject of "the IRS published".
- **Parties need a signed and named contract.** An unsigned contract, a draft or a form makes no parties. Neither does a signed one with no formation sentence and no contract title, such as "made by X and Y" under no title, or a guaranty. A "by and among" preamble with no issuing cue forms nothing either: under a contract title its names are backed only by their own role definitions, a cover block, a party label or a signature block, and with no title the contract makes no parties.
- **Many right names stay proposals.** A name on a flagged line, a name the rules cannot place in a clause they accept, and a party the model gives only as the issuer are not backed. `[confirm]` gives a name the rules cannot place, or a party given only as the issuer (written under `parties`). It cannot give a name that stands only on flagged or blocked lines: that name reaches the chunks only once its line is accepted, by an OCR cross-check or under `--trust-native`, and a line of a PDF read as a table is never accepted.
- **A few rare shapes can still put a wrong value on a chunk.** They include a letterhead taken as the issuer of a letter agreement or a guaranty that has no title line, a signed notice that quotes or reprints an agreement, a person with a title the rules do not list ("General Manager of"), a role definition of a company that is not a party (an insurer, a guarantor) or that bought in an earlier deal and stands alone ('sold the shares to Gamma plc (the "Purchaser") pursuant to the Share Purchase Agreement'), and two columns read as one line.
- **English only is measured.** Other languages are best-effort.
- **An interrupted first run reads every file again.** A first index run of a folder, with no manifest yet, that is interrupted during the names pass reads every file again on the next run, as an interrupted first run always has.
- **The cache holds on one machine.** The cache, and the same output for the same input, hold on one machine: another machine, or another version of PyTorch or transformers, may give another reply, and an upgrade of either asks the model again.
- **The time limit and the budget are wall-clock limits,** so on a slow or busy machine they can change which documents get names.
- [CHANGELOG.md](CHANGELOG.md) lists every limit of 0.4.2, with its cost.

## Chunking strategies

Each document is cut by the strategy its metadata calls for. First its `kind`, by the first rule that matches:

| # | When | Kind |
| --- | --- | --- |
| 1 | The file is `.xlsx` or `.csv` | `spreadsheet` |
| 2 | The file is `.pptx` | `slides` |
| 3 | The file is JSON or XML | `data` |
| 4 | At least 3 question-answer pairs, holding at least 40% of the body text | `faq` |
| 5 | At least 3 numbered paragraphs, or a proviso or an explanation with at least 2 numbered paragraphs | `numbered` |
| 6 | Headings 2 or more levels deep, or at least 3 headings over at least 3,000 characters | `sectioned` |
| 7 | Tables hold at least 60% of the text | `spreadsheet` |
| 8 | Otherwise | `prose` |

Then its strategy, by the first rule that matches:

| # | When | Strategy | What it makes |
| --- | --- | --- | --- |
| 1 | Under 1,500 characters in all, and no table over `chunk_chars` | `single` | The whole document as one chunk |
| 2 | Kind `faq` | `question-answer` | One chunk for each question with its answer. A long answer is split between sentences, each piece repeating the question |
| 3 | Kind `numbered` | `numbered-paragraphs` | One chunk for each numbered paragraph, with its provisos and explanations, and its section as parent. A short one joins the next in the same section; a long one is split between sentences, every piece repeating the number |
| 4 | Kind `sectioned` | `sections` | One chunk for each section (a heading and what follows until a heading of the same or a higher level), split between paragraphs, then sentences, when long. Every chunk carries its heading path |
| 5 | Kind `spreadsheet` | `table-rows` | Groups of rows under the header row, plus a summary chunk for each table |
| 6 | Kind `slides` | `slides` | One chunk for each slide: its title, text and speaker notes |
| 7 | Kind `data`, unless the whole body is a single table holding at least 95% of the text (then `table-rows`) | `records` | One chunk for each record (each element of the top-level JSON array or each value of the top-level JSON object, or each child of the XML root that repeats one name), labelled with its path |
| 8 | Otherwise | `sentences` | Paragraphs joined up to the size limit, split between sentences, with one sentence of overlap |

The thresholds were tuned on the generated documents only, then fixed. The plan records the values that applied and the reasons, each naming a metadata field, in `chunking-plan.json` and `chunking-plan.md`.

What every strategy does:

- **Size.** A chunk holds at most `chunk_chars` characters (1,200 by default; `--chunk-chars`), except a `single` chunk (a document under 1,500 characters is one chunk whole), a PDF table (one chunk), a single table row longer than the limit, and a sentence that holds a reference, which is not split and may be stretched up to 1.5 times the room that is left (a longer one is cut as a long sentence). Three more can run over by the length of their lead: a piece that holds its lead (the headings carried onto it, or the number, question or heading a split piece repeats) with its first sentence, when that sentence does not fit beside the lead; headings carried onto a table piece; and headings that trail the last piece when nothing follows them. Each is over by its own length and loses no text. A piece under `min_chars` (200, or half of `max_chars` when that is less) joins its neighbour under the same parent.
- **No cut word, no cut sentence.** A sentence longer than the limit is the one exception: it is cut at the last whitespace before the limit (a space, a no-break space, a tab or an ideographic space), and the chunk carries `chunk.long-sentence`; a word wider than the limit is cut inside, with the same flag. The lines of a PDF paragraph are joined before sentences are found, because a printed line's end is not a sentence end.
- **Parents.** Every chunk records the parent it belongs to (`parent_id`, `parent_cite`) so a search can match a small chunk and an answer can use the whole.
- **Tables** in a document of any strategy are cut as `table-rows` cuts them: groups of rows, each cell labelled with its header in `embedding_text` (`Sheet › Column: value`), and a summary chunk of each table (its sheet or caption, its columns, its rows and range). A PDF table is one chunk, with a summary chunk, because a PDF's lines are not matched to its cells.
- **Definitions.** A sentence of the form `"term" means …` (also `shall mean`, `includes`, and a two-column table headed Term and Definition) is also a chunk of its own, always whole sentences, and chunks that use the term list it in `terms`. A definition's chunk stops before the sentence in which the paragraph's next definition begins, so no two chunks share an id; definitions that begin in one sentence share one chunk, or one set of pieces, and each piece lists all their terms. A definition ends at the end of its own sentence: a full stop before a capital, a quote, a bracket or a clause number (`developed. 2.4`) ends it, unless it follows an abbreviation before a figure (`No. 3`), and a semicolon does not. A plain `Term means …` sentence with no quotes counts too, so `Silence means consent.` gives the term `Silence`.
- **Scripts.** A table, PDF or not, is never cut by script: its chunks and its summary chunk list every script of its cells, so a table in Hindi and English has `scripts` `Deva+Latn`. Text is cut into runs by each line's dominant script (a line with no script, such as digits, goes with its neighbours), and a heading belongs to the run that follows it, so a heading-led chunk may name two scripts. A heading that trails the last run, because nothing follows it, joins that run, so that chunk may name two as well. Tables, heading-led chunks and that last chunk name more than one script by design; so can a chunk cut from a single line that holds two scripts, because a line is one run. A chunk's `scripts` is the union of the scripts of the whole lines it touches, not of its own characters, so an English paragraph with one Hindi word is `Deva+Latn` on every piece of it, and a repeated anchor (a question, a heading, a number) in another script is not counted.
- **Sentence ends.** A sentence ends at `.`, `?`, `!` or `;` followed by a space and a capital letter, a digit, an opening bracket or quote, or a letter that has no case (Hindi, Tamil, Hebrew, Thai) (a lower-case letter does not end it); at the danda `।` and `॥`; and at `。` `！` `？` `｡` `؟` `۔`, which need no space after them, with any closing quote or bracket that follows (`」` `』` `）`). An abbreviation (`No.`, `Rs.`, `e.g.`, `Mr.`) and a single letter before the full stop do not end one, so `plan B. Next` is one sentence, `etc.` never ends one, and dotted acronyms (`U.S. Government`) can give a false break. Nothing is lost or cut by either.
- **Anchors.** A question, heading or number that a split unit repeats on every piece is repeated only when the room it leaves beside the text holds that text's widest word and at least 12 characters; otherwise it is not repeated and the first piece is packed to `chunk_chars` after it. When an anchor leaves a room near the 12-character floor, each piece of the text under it holds one word or two and repeats the anchor, so the count of chunks grows with that text, without a bound: a 286-character question at `chunk_chars` 300 gives 75 chunks for an answer of 80 words, 495 for 500 words and 1,995 for 2,000 words (590,000 characters of chunk text from a 17,000-character file). Give that file a larger `max_chars` in `ragnaroq.toml`, or shorten the question or heading.
- **No heading-only section is lost.** A heading with nothing under it before the next heading of the same or a higher level, or a slide with only a title, is not dropped: it leads the next piece, or trails the last one when nothing follows.
- **Doubtful lines.** Flagged lines stay in chunks, as in 0.3, and each chunk's `status` and `rules` say so. Blocked and excluded lines are not in chunks.

## Overrides: `ragnaroq.toml`

A `ragnaroq.toml` at the folder's root can name a strategy for a file or a pattern. The pattern is matched with `fnmatch` against the path from the root, and the first match, in the order of the file, wins.

```toml
[chunking]
"faq/*.pdf" = "question-answer"
"notes/*.md" = { strategy = "sentences", max_chars = 800, min_chars = 100 }
```

An override sets `strategy` (one of the eight names), and may set `max_chars` (200 to 4,000; default `--chunk-chars`) and `min_chars` (0 to half of `max_chars`; default 200, or half of `max_chars` when that is less). Nothing else can be set: what each strategy keeps together is fixed, and shown in the plan. A mistake (an unknown strategy, an unknown key, a number outside its limits, invalid TOML, or any table or top-level key other than `[chunking]` and the three names tables, `[names]`, `[confirm]` and `[reject]` (see [Names](#ragnaroqtoml-names-confirm-and-reject)), such as a misspelt `[chunkin]`) stops the run before any file is read, with a message that names the line; an unquoted pattern with a dot or a slash is told to be quoted. The file may therefore not hold another tool's settings. An empty file, or one of comments, has no overrides. Changing an override makes the chunks of the files it matches again, from their stored `document.json`, and no others.

For one file, `ragnaroq convert notes.md --out out/ --strategy sentences` does the same without a file; the plan's reason then reads `override: --strategy NAME`.

## How it decides

Rules, in `policy.py`. Nothing is decided by engine confidence, because confidence is high on exactly the errors that matter (`31st` read as `31*`, `01st` read as `015`).

- A text-layer line is **accepted** when no validator objects and an independent OCR reading of the rendered page agrees with it: similar overall, and identical on every critical token (anything containing a digit, and negations).
- A scanned line is **accepted** when two engines agree by the same test.
- Two engines can agree on the same mistake. In text read from an image, a code that mixes letters and digits is therefore flagged when it holds a letter readers take for a digit: `R28C0` read as `R28CO`, `PAN AABTS1181R`. So is a bracket the line never pairs, as in `4a)` read for `4(a)`. Measured: this cut the critical errors let through from 5 to 3 on the IRS set, and from 30 to 0 on the code table.
- A scanned page whose image holds under 150 dots per inch is read at 300 instead of 200. On low-resolution scans this removed the critical errors no text rule can see, such as `113208` read for `11320B`.
- In text read from an image, a "|" standing alone is flagged (`glyph.lone-bar`): it is a printed "1", "I" or "l" both readers mistook, or a box or table border read as text. On the reference sets it was never the right text.
- Anything else is **flagged** with the rule that caused it. PDF tables are always flagged; a table of any other file follows its cells.
- A ruled region of a PDF page is a table only when it sets text in columns. A region of one column is a box, not a table: contracts filed on SEC EDGAR draw the page's background as one, so a page of running text used to come back as a table and none of its lines could be accepted by rule. A region where no row has text in two cells, and at least half of the text is in cells of 12 words or more, is prose set in a grid, and its lines are read as text too. A grid with text side by side, one whose entries stand one to a row but are short (a signature block), and one that is empty (a form to fill in) stay tables. Measured on 471 CUAD contracts: table lines fell from 16.6% of all lines to 1.7%, and no contract kept more than half its lines in tables ([results](references/results/2026-12-03-pdf-tables.md)).
- A page with ink and no way to read it is **blocked**. It is never silently empty.
- Text is never invented or edited. A flag says what looks wrong. A line the third reader settles carries the text of the OCR reader it agreed with, exactly as that reader read it.

- **Third reader (optional, `--third-reader`).** A scanned line the two engines disagree on is read again, as a crop, by a local model. The line is accepted only if the model's reading exactly matches one of the two engines' readings and four checks pass:
  - neither matching reading trips a validator;
  - no other reading saw something the agreeing pair missed: clearly more letters (small print both missed), a negation, or a number where the model wrote a layout mark such as a checkbox or `|`;
  - no reading has an underscore inside a word or number, which an underline can hide;
  - the line does not repeat four words of the line above or below it in the same column, or of the line before or after it in reading order, which happens when its box covers two printed lines.

  Otherwise the line stays flagged for a person, with the model's reading and the check that held it back. The line keeps the agreeing engine's text, and `resolution` records which readings agreed. On a held-out set it cut lines sent to a person by 41.7% and settled 447 lines, none wrong on a number, date or negation. After the gate the neighbour check was tightened, which only holds lines back: the shipped rule, re-scored on the same readings, settles 440 lines (none wrong on a number, date or negation), sends 632 to a person (41.0% fewer than 1,072; 91 of them right), accepts 350 lines wrong (11.4%, against 12.5% without the third reader) and holds back 23 at the neighbour check. It costs about 2.5 seconds a disputed line on a CPU with native bfloat16; float32 CPUs are about 2.5 times slower.
- **Known limits.**
  - A number both readers leave out (a list number, small print) is not seen: two readers agree on the line without it, and no text rule can see a number that is not there.
  - The third reader only sees lines the two readers disagree on, and never overrules two readers that agree. A "|" both readers agree on (most often a printed "1" both misread) therefore always goes to a person, even though the model could likely read it. Letting the model settle that one ambiguous character is a possible next step, to be measured first.
  - A digit that one reader saw and the other two missed is outvoted.
  - Where EasyOCR read nothing, Tesseract and the model settle the line between them.
  - Negations such as "cannot", and contractions such as "don't", are not recognised as negations (this predates 0.2.0).
  - Superscript digits are folded into plain digits in the two-reader comparison, so "80¹" agrees with "801" there (this predates 0.2.0).
  - Pages over 16 million pixels at 300 dpi (A3 and larger; A4, Letter and Legal fit) are not read by the third reader; their disputed lines stay with a person.
  - The per-line time limit and the budget are wall-clock limits, so on a slow or busy machine they can change which lines are read.

Two switches loosen this when you have no second reader: `Policy.accept_native_without_crosscheck` and `Policy.accept_single_ocr_reading`. Both are off by default.

One switch tightens it: `Policy.same_letters` (`--same-letters`) makes two readings agree only if they have the same letters and digits, not only if they are similar. It catches letter slips such as `Hf you` for *If you*, at a measured cost: on the IRS set, 82 slips caught for 324 correct lines sent to a person.

The thresholds are starting values, now measured on synthetic scans ([references/](references/README.md)) but not yet on real paper. Read "accepted" as "passed every rule", with the measured error rates as a guide.

## Layout

```
src/ragnaroq/
  model.py        output contract (pydantic)        config.py   settings and policy thresholds
  native.py       text layer, tables, rendering     ocr/        engine interface and adapters
  crosscheck.py   compare two readings              validators/ rule checks that raise flags
  policy.py       accepted / flagged / blocked      structure.py scripts, headings, paragraphs
  export/         markdown and chunks               pipeline.py convert() and write()
  reference.py    reference PDFs with known text    evaluate.py how often accepted is wrong
  readers/        one reader per format, and detect  folder.py   ragnaroq index and .ragnaroq/
  anchors.py      where a line lives in its file     figures.py  images: saved, checked, described
  expected.py     answer keys for exact formats      isolation.py workers with time and memory limits
  semantic/       metadata.json: finders, rules      chunking/    the eight strategies and what they add
  chunkeval/      evaluate --chunking, BM25, 0.3's chunker as the baseline
  nameeval/       evaluate --names: the issuer and parties on the chunks against hand-written labels
  serve/          search, filters, embeddings, the vector index and the MCP server
  cli.py
schemas/                       document.schema.json and metadata.schema.json, generated; a test keeps them in sync
tests/                         unit tests, generated files of every format, small fixtures and golden files
docs/                          chunking, evaluating, serving, vector databases, roadmap
references/                    reference sets, results and the demo folder
```

Adding a format means one module in `readers/` with a `read(data, name, config)` function, and its name in `FORMATS` and `detect`. Adding an OCR engine means one class with `name`, `version()` and `read(image, languages)`. Adding a rule means one function from text to flags, listed in `validators/__init__.py`.

## Measuring it

**The exact formats** are scored against answer keys written by hand. [`references/demo/`](references/demo) holds awkward files for every format (a tracked-changes Word file, an Excel file with lakh grouping and a hidden sheet, an XML entity bomb, a CSV in cp1252 and more), each with a `<file>.expected.jsonl`: one line per anchor, with the expected text. A folder with `*.expected.jsonl` files is scored by anchor:

```bash
ragnaroq evaluate references/demo --out results/demo
```

In 0.3.0 every exact-format file scores `ok` there: every expected anchor is present with the right text, and every case the design says to flag is flagged.

**PDFs** are scored against scans of known text:

```bash
ragnaroq reference make notice.pdf --out refs/     # born-digital PDFs become scans with a known answer
ragnaroq evaluate refs/ --out results/            # how often an accepted line is wrong
```

The report counts accepted lines that are wrong, and those wrong on a number, a date or a negation. It also counts flagged lines that were right, and shows how each agreement threshold trades one against the other. [docs/evaluating.md](docs/evaluating.md) explains the method and its limits.

On the held-out set (five other IRS documents, 3,712 lines), without and with the third reader:

| | Without | With |
| --- | --- | --- |
| Lines sent to a person | 1,072 | 625 |
| Accepted but wrong | 12.5% | 11.3% |
| Accepted with a wrong number, date or negation | 6 | 6 |

After the gate the neighbour check was tightened, which only holds lines back: the shipped rule, re-scored on the same readings, settles 440 lines (none wrong on a number, date or negation), sends 632 to a person (41.0% fewer than 1,072; 91 of them right), accepts 350 lines wrong (11.4%, against 12.5% without the third reader) and holds back 23 at the neighbour check.

First results (0.1), on public IRS forms and publications turned into scans (clean, low-res, blurred, tilted), read by Tesseract and EasyOCR:

| Lines accepted without a person | Accepted but wrong | Accepted and wrong on a number, date or negation |
| --- | --- | --- |
| 72.3% | 6.2% | 0 |

The first run let 5 such lines through (0.15%), and a stress test of codes such as `R28C0` let half its accepted lines through wrong. A rule for codes that mix letters and digits, and reading low-resolution scans at 300 dpi, brought both to zero on those sets; the held-out set above shows the limit of that result. [references/](references/README.md) has the full results and how to reproduce them.

## Measuring the chunks

```bash
ragnaroq evaluate references/chunking/generated --chunking references/chunking/generated.questions.jsonl --out results/chunking
```

`--chunking QUESTIONS` takes a JSON Lines file of questions, each naming the document and a short passage copied from it that answers the question:

```json
{ "question": "When do applications for stall permits open?", "path": "notice.pdf", "answer": "applications for temporary stall permits at the Riverside Market will be accepted from the 5th January, 2026" }
```

The chunks of the whole folder are ranked for each question by a built-in BM25 keyword search over `embedding_text`. A chunk is a hit when it comes from `path` and its `text` holds the passage, whitespace aside. The report (`chunking.md` and `chunking.json`) gives, for 0.4's chunks and 0.3's on the same documents, the hits in the top 1, 3 and 10, the mean reciprocal rank, the mean chunk length and the number of chunks. It exits `1` when a passage is held whole by no 0.4 chunk, or when a file could not be read (its library is missing, or it is corrupt: it is named on stderr, with the `pip install 'ragnaroq[formats]'` hint where that helps, and its questions count as missing). A folder that does not exist, and a question with an empty question, path or answer, are refused with a message. [docs/evaluating.md](docs/evaluating.md) has the details.

The tuning half of the reference set is ten generated documents with 61 questions; the held-out half is five public documents with 64 questions, scored once after the rules were frozen. Held-out, 0.4's MRR is 0.760 against 0.3's 0.701, and 53 questions are in the top 3 against 51; on the generated documents it is 0.830 against 0.764 and 57 against 51. Both reports are in [references/results/](references/results), and `references/chunking/README.md` says how the set was made and what differs from the design. The PDF reading numbers above do not move: reading did not change.

## Development

```bash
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

## Licence

Apache License 2.0. See [LICENSE](LICENSE). The reference sets hold third-party documents with their own terms: CUAD contracts under CC BY 4.0, and irs.gov documents and Federal Register notices in the public domain. [NOTICE](NOTICE) credits them.
