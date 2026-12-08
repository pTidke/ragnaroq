# RAGnaroq

[![PyPI](https://img.shields.io/pypi/v/ragnaroq)](https://pypi.org/project/ragnaroq/) [![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://pypi.org/project/ragnaroq/) [![Licence: Apache 2.0](https://img.shields.io/badge/licence-Apache%202.0-blue)](https://github.com/pTidke/ragnaroq/blob/main/LICENSE)

**The end of bad RAG.** Point it at your files and get text a language model can trust: every line anchored to its place in the source, and judged before it is used.

RAGnaroq reads PDFs, Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV files. It turns a folder of them into **chunks** (short passages of text, ready to search or to load into a vector database), each with a **cite** that says where it came from and a **status** that says whether it passed the trust rules. It can search the folder for you, or serve it to an AI assistant on your machine over MCP. It all runs on your machine: the core uses no language model and makes no network call.

## Quick start

You need Python 3.12 or newer, on Linux or macOS (on Windows, use WSL; see [Install](#install)).

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install "ragnaroq[formats]"          # with a Q; [formats] adds Word, Excel, PowerPoint, HTML and Markdown
```

**1. Index a folder** of your files, here `./my-docs`. It reads every file and writes what it makes into `.ragnaroq/` inside the folder. Your own files are only read, never changed.

```bash
ragnaroq index ./my-docs
```

It prints one line for each file, then a summary:

```
ok       generated/circular-clinics.md
review   generated/consultancy-rao.pdf
...
{"files": {"ok": 23, "review": 25, "failed": 0, "skipped": 0}, "changes": {"added": 48, "changed": 0, "removed": 0, "chunks_added": 911, "chunks_changed": 0, "chunks_removed": 0}, "out": "my-docs/.ragnaroq"}
```

`ok` means everything in the file passed the trust rules. `review` means something in it wants a person's look: here, PDFs read with no OCR engine installed to confirm their text ([what to do](#troubleshooting)). When any file needs review the command exits with code `2`. That is normal: the chunks are written and usable.

**2. Search it.**

```bash
ragnaroq search ./my-docs "when will the water supply be interrupted" --k 2
```

```
auto chose bm25: no vector index of baai-bge-small-en-v1-5-5c38ec7c405e-cls-384-258db32f; run: ragnaroq index my-docs --embed
1. generated/notice-water.docx, ¶1–¶7 [accepted]
HARBOUR VALLEY WATER AUTHORITY 14 Quayside Road, Harbour Valley Notice of Planned Water Supply Interruption This notice is issued by Harbour Valley Water Authority under the authority of the Regional Infrastructure Board. 1. The water supply to the streets east of the railway will be interrupted on…

2. generated/supply-agreement.pdf, p. 1 [flagged]
SUPPLY AGREEMENT This Agreement is made between Northgate Foods plc (hereinafter "the Supplier") and Dunmore Catering Ltd ("Buyer"), which replaces its agreement with Gamma plc. 1. Supply The Supplier will deliver fresh bread and dairy goods to the Buyer's kitchens each weekday before seven in the …
```

Each hit gives its cite (the file and the paragraphs, page or cells it came from) and its status in brackets. The first line, on stderr, says the search ran by keyword (BM25) because the folder has no vector index yet; [Vector and hybrid search](#vector-and-hybrid-search) adds one.

**3. Optional: let an AI assistant use it.** With Claude Code:

```bash
pip install "ragnaroq[serve]"
claude mcp add ragnaroq -- "$PWD/.venv/bin/ragnaroq" serve "$PWD/my-docs"
```

Start `claude` in the same folder and ask about your documents. It searches them through RAGnaroq and can quote each answer's cite. [Use it from an AI assistant](#use-it-from-an-ai-assistant) covers Claude Desktop and other hosts.

## What you get

```
my-docs/
  ...your files, untouched...
  .ragnaroq/
    chunks.jsonl      every chunk of the folder, one JSON object a line: load this into a vector database
    changes.json      what this run added, changed and removed, to keep a database in step
    manifest.json     every file: its status, its chunk ids, and the error if it failed
    metadata.json     what each document is and says: title, kind, dates, references, defined terms
    chunking-plan.md  how each document was cut into chunks, and why
    files/<file-id>/  one folder a file: document.json (everything, line by line), document.md, and more
```

One chunk, trimmed to its main keys (a chunk has 33 metadata keys in all; this PDF line is `flagged` because no OCR engine was installed):

```json
{
  "id": "c17497cd-61c6-5d06-a913-7f4612f1c6d9",
  "text": "This revenue procedure is effective for all ruling requests received on or after\n\nJanuary 20, 2026.",
  "embedding_text": "SECTION 1. PURPOSE > SECTION 5. EFFECTIVE DATE\nThis revenue procedure is effective for all ruling requests received on or after\n\nJanuary 20, 2026.",
  "metadata": {
    "path": "real/irs-rp-26-10.pdf",
    "file_type": "pdf",
    "cite": "real/irs-rp-26-10.pdf, p. 23",
    "status": "flagged",
    "rules": "crosscheck.not-run",
    "heading_path": "SECTION 5. EFFECTIVE DATE",
    "parent_id": "dcc7d45b-e24e-5bb5-825b-26c6d8aebd48",
    "strategy": "numbered-paragraphs",
    "dates": ["2026-01-20"],
    "date_first": 20260120,
    "issuer": [""]
  },
  "anchors": [{"page": 23, "box": [72.0, 351.18, 516.4, 390.78], "line_ids": ["p23-l11", "p23-l12"]}]
}
```

| Key | What it is for |
| --- | --- |
| `text` | What to show: the file's own text, raw. Escape it before you show it as Markdown or HTML |
| `embedding_text` | What to embed: the document's title and the headings above the chunk, then its text |
| `id` | A stable id: the same path, content and lines give the same id. Upsert by it |
| `metadata.cite` | Where the text came from, ready to quote: the path, then the page, paragraphs, cells or lines |
| `metadata.status`, `metadata.rules` | The verdict (below), and the rules that fired |
| `metadata.parent_id` | The chunk's section, numbered paragraph, table or slide: search with a small chunk, answer with its parent |
| `metadata.dates`, `references`, `terms`, `issuer`, … | Filter keys. A list key with nothing in it holds `[""]`, because some databases refuse an empty list |
| `anchors` | The exact place: for a PDF the page, the box in PDF points and the line ids |

Every line gets one of three verdicts, by fixed rules, never by an engine's confidence:

| Status | What it means | What to do |
| --- | --- | --- |
| `accepted` | It passed every rule. Text from Word, Excel and the other exact formats is the file's own text; a PDF line was confirmed by an independent OCR reading | Use it |
| `flagged` | Kept, but a rule wants a person to look; `rules` names it. The most common is `crosscheck.not-run`: a PDF line no OCR reading could confirm | Use it with care, review it, or leave it out with `--filter status=accepted` |
| `blocked` | Not usable as it stands, such as a scanned page with no OCR engine to read it | Blocked lines are in no chunk. Fix the cause (often: [install Tesseract](#install)) and index again |

A chunk takes the lowest status of its lines. [docs/output.md](https://github.com/pTidke/ragnaroq/blob/main/docs/output.md) describes every file and key, and [docs/how-it-works.md](https://github.com/pTidke/ragnaroq/blob/main/docs/how-it-works.md) every rule.

## Install

**Python 3.12 or newer.** Check with `python3 --version`. On macOS the `python3` that comes with the system is often older; install a newer one from [python.org](https://www.python.org/downloads/) or with `brew install python@3.12`.

```bash
pip install ragnaroq                     # PDFs, JSON, XML and CSV, and keyword search
pip install "ragnaroq[formats,serve]"    # also Word, Excel, PowerPoint, HTML and Markdown, and the MCP server
```

**Where it runs.** `ragnaroq index` runs on Linux and macOS only; on Windows it exits with code `1`, so use [WSL](https://learn.microsoft.com/windows/wsl/install) and install RAGnaroq inside it. `ragnaroq convert` (one file) works anywhere. The extras that use PyTorch (`embed`, `semantic`, `describe`, `vlm`) need PyTorch 2.15 or newer, which installs on Linux and on Apple-silicon Macs with macOS 14 or newer, not on Intel Macs.

| Extra | What it adds | Notes |
| --- | --- | --- |
| `formats` | Readers for Word, Excel, PowerPoint, HTML and Markdown | Without it those files are listed as `failed` |
| `serve` | The MCP server, `ragnaroq serve` | |
| `embed` | A local embedding model: vector and hybrid search | PyTorch; fetches 134 MB of model files once |
| `semantic` | The names stage: who issued each document, and its parties | PyTorch; about 4.1 GB of model files |
| `describe` | A model's one-sentence description of each image | PyTorch; about 1 GB of model files |
| `easyocr` | EasyOCR, a second reader for scanned pages | English only |
| `vlm` | A third reader for the scanned lines two readers dispute | PyTorch; about 1.9 GB of model files |
| `test` | pytest, ruff and the `formats` libraries, to work on RAGnaroq itself | |

Model files are fetched only when you ask, with a `--...-download` flag; those of `embed`, `semantic`, `describe` and `vlm` are pinned to one revision and checked against SHA-256 sums. After that every model runs offline. Install the CPU-only PyTorch first, or pip fetches the much larger CUDA build:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu      # add torchvision for easyocr, describe and vlm
pip install "ragnaroq[embed]"
```

**Tesseract, for PDFs.** RAGnaroq uses the Tesseract OCR program to read scanned pages and to confirm the text layer of other PDFs. Without it, scanned pages are `blocked` and other PDF lines `flagged`.

```bash
sudo apt-get install tesseract-ocr       # Debian and Ubuntu; other languages: tesseract-ocr-hin and the like
brew install tesseract                   # macOS; other languages: brew install tesseract-lang
ragnaroq engines                         # lists the OCR engines found, such as: tesseract <version>
```

[docs/ocr.md](https://github.com/pTidke/ragnaroq/blob/main/docs/ocr.md) covers languages, EasyOCR and the third reader.

## Common tasks

### Keep a folder up to date

Run `ragnaroq index ./my-docs` again whenever the folder changes. Only files whose content or settings changed are read again, and `.ragnaroq/changes.json` lists the chunks added, changed and removed. `--fresh` reads every file again. [docs/commands.md](https://github.com/pTidke/ragnaroq/blob/main/docs/commands.md#ragnaroq-index) has every option.

### Search

```bash
ragnaroq search ./my-docs "penalty for late filing" --k 5
ragnaroq search ./my-docs "penalty for late filing" --filter file_type=pdf --filter date_from=2026-01-01
ragnaroq search ./my-docs "penalty for late filing" --json      # the whole result, each hit's whole text
```

`--filter KEY=VALUE` narrows the search by `status` (accepted and flagged by default; `status=all` adds blocked text), `path` (exact, a folder prefix ending in `/`, or a glob), `file_type`, `kind`, `issuer`, `parties`, `references`, `terms`, and a date range, `date_from` and `date_to`. Repeat a key for any of its values. [docs/serving.md](https://github.com/pTidke/ragnaroq/blob/main/docs/serving.md) has the details.

### Vector and hybrid search

Keyword search needs nothing more. For search by meaning, add a local embedding model, which keeps a vector index beside the chunks:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[embed]"
ragnaroq index ./my-docs --embed --embed-download     # the first time: fetches the model's files (134 MB)
ragnaroq index ./my-docs --embed                      # later runs embed only the texts that are new
```

`ragnaroq search` then fuses the keyword and vector rankings (hybrid) on its own; `--retriever bm25`, `vector` or `hybrid` chooses one. On a held-out set of questions, hybrid ranked the answer higher than keyword search alone (MRR 0.513 against 0.425; [docs/measuring.md](https://github.com/pTidke/ragnaroq/blob/main/docs/measuring.md#search)). The default model, `bge-small-en-v1.5`, is for English; for other languages use `--embed-model multilingual-e5-small` with `index`, `search` and `serve` alike, since each model keeps its own index.

### Use it from an AI assistant

`ragnaroq serve` serves an indexed folder, read-only, to an MCP host on the same machine. It gives the assistant four tools: `search`, `list_documents`, `get_document` and `get_chunk`.

```bash
pip install "ragnaroq[serve]"
```

**Claude Code.** Run this in the folder that holds `.venv`; it adds the server for that folder:

```bash
claude mcp add ragnaroq -- "$PWD/.venv/bin/ragnaroq" serve "$PWD/my-docs"
claude mcp list                          # check that it is there
```

**Claude Desktop.** Add the server to `claude_desktop_config.json` (on macOS in `~/Library/Application Support/Claude/`), then restart the app:

```json
{
  "mcpServers": {
    "ragnaroq": {
      "command": "/Users/you/projects/.venv/bin/ragnaroq",
      "args": ["serve", "/Users/you/my-docs"]
    }
  }
}
```

Other hosts take the same command and arguments. Use full paths for both: a host does not start the server in your shell, so it does not see your virtual environment or your current folder. The server serves the latest whole index, writes nothing, and never downloads a model: after `--embed`, fetch the model once with `ragnaroq index --embed --embed-download`. A host passes the server few of your environment variables, so if you set `HF_HOME`, `HF_HUB_CACHE` or `XDG_CACHE_HOME`, set it under `"env"` beside `"args"` too, or add `"--embed-models", "/path/to/models"` to `args`. [docs/serving.md](https://github.com/pTidke/ragnaroq/blob/main/docs/serving.md#the-tools) describes each tool.

**Local only.** Search, the embedding model and the server run on the machine that holds the folder, and nothing is sent anywhere. Serving from another machine, over HTTP with logins, comes next ([roadmap](https://github.com/pTidke/ragnaroq/blob/main/docs/roadmap.md)).

### Load the chunks into a vector database

`.ragnaroq/chunks.jsonl` loads into Qdrant, Chroma, Pinecone, pgvector and others as it stands: embed `embedding_text`, store `text` and `metadata` as the payload, and upsert by `id`. After each run, apply `changes.json`: upsert what was added and changed, delete what was removed. [docs/vector-databases.md](https://github.com/pTidke/ragnaroq/blob/main/docs/vector-databases.md) has the code for each.

### Convert one file

```bash
ragnaroq convert notification.pdf --out out/
```

It writes `document.json`, `document.md`, `chunks.jsonl` and `metadata.json` into `out/`, and works on Windows too. It takes the same reading options as `index`.

### Use it from Python

```python
from ragnaroq import search

result = search("my-docs", "when are returns due", k=5)
for hit in result.hits:
    print(hit.cite, hit.status, hit.text)
```

Given a path, a search loads the folder again. For many searches, load the folder and the embedding model once and pass them in:

```python
from ragnaroq import search
from ragnaroq.serve import LocalEmbedder, ServedFolder, parse_filters

folder = ServedFolder.open("my-docs")      # load the index once
embedder = LocalEmbedder()                 # vectors need ragnaroq[embed]; the model loads on the first search
result = search(folder, "when are returns due", k=5, filters=parse_filters(["file_type=pdf"]), embedder=embedder)
print(result.retriever)                    # the ranking that ran: hybrid where the folder has a vector index
```

To read one file:

```python
from ragnaroq import Config, convert, write

document = convert("notification.pdf", config=Config(languages=("eng",)))
print(document.summary)                    # the count of lines accepted, flagged and blocked, and more
write(document, "out/")
```

### Choose how files are cut: `ragnaroq.toml`

Each document is cut by one of eight strategies, chosen by rules from what it holds (numbered paragraphs, questions and answers, sections, tables, slides, records). A `ragnaroq.toml` at the folder's root can choose another for a file or a pattern:

```toml
[chunking]
"faq/*.pdf" = "question-answer"
"notes/*.md" = { strategy = "sentences", max_chars = 800, min_chars = 100 }
```

`.ragnaroq/chunking-plan.md` shows the strategy each document got, and why. [docs/chunking.md](https://github.com/pTidke/ragnaroq/blob/main/docs/chunking.md) explains the rules.

### Find who issued each document, and its parties

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[semantic,formats]"
ragnaroq index ./my-docs --semantic --semantic-download
```

A small local model reads the places where a document names its issuer and parties, and strict rules back each name before it becomes a filter key (`issuer`, `parties`) on every chunk. It is off by default. A name no rule backs is kept as a proposal, which you can confirm in `ragnaroq.toml` when it stands on an accepted line. [docs/names.md](https://github.com/pTidke/ragnaroq/blob/main/docs/names.md) explains it, with its measured results.

### Measure it on your own questions

Write a JSON Lines file of questions, each with the file and a short passage of it that answers the question:

```json
{"question": "When does Revenue Procedure 2026-10 take effect?", "path": "real/irs-rp-26-10.pdf", "answer": "effective for all ruling requests received on or after"}
```

```bash
ragnaroq evaluate ./my-docs --chunking questions.jsonl --out results/
```

The report, `results/chunking.md`, says where the chunk holding each answer ranks. [docs/evaluating.md](https://github.com/pTidke/ragnaroq/blob/main/docs/evaluating.md) covers this and the other measurements.

## Understanding the output

**Each format is judged its own way.** Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV hold their own text, so their lines are `accepted` unless a rule flags something (hidden HTML text, a number format Excel does not know). A PDF's text layer can be wrong, so a PDF line is `accepted` only when an independent OCR reading of the page agrees with it: similar overall, and identical on every number and negation. A scanned line needs two OCR readers that agree; with Tesseract alone it is `flagged` (`ocr.single-reading`). If you trust your PDFs' text layers, `--trust-native` accepts their clean lines without a cross-check.

**A file's status** in the manifest is `ok`, `review` (a line, table or image is not accepted, or something was not read with certainty), `failed` (it could not be read; the manifest says why) or `skipped` (hidden, empty, over 100 MiB, a link that leads outside the folder, or of a type it does not read).

**Exit codes.** [docs/commands.md](https://github.com/pTidke/ragnaroq/blob/main/docs/commands.md#exit-codes) has them for every command.

| Command | `0` | `2` | `1` |
| --- | --- | --- | --- |
| `index` | Every file is `ok` | Written; something needs a person | A file failed, the folder cannot be indexed, or `--embed` could not run |
| `convert` | Every line accepted | Written; something needs a person | The file could not be processed |
| `search` | It ran, with or without hits | | The folder is not indexed; the query, a filter or the retriever is not valid; or vector or hybrid, asked for, cannot run |

**Cites.** A chunk's cite is its file's path, then the place of its first part and, when it runs over several, a dash and the place of its last:

| Format | A part | A chunk's cite |
| --- | --- | --- |
| PDF | page | `generated/consultancy-rao.pdf, p. 1` |
| Word | paragraph, table cell or footnote | `generated/notice-water.docx, ¶1–¶7` |
| Excel | sheet and cell range | `rates-nocache.xlsx, Rates!A1:B2` |
| PowerPoint | slide and shape | `deck.pptx, slide 1, Title 1–slide 4, Table 2, row 2, column 2` |
| HTML | path of the element | `generated/circular-schools.html, /html/body/h1–/html/body/p[4]` |
| Markdown | line range | `generated/guidance-filing.md, lines 1–1–lines 7–7` |
| JSON | JSON pointer | `deductions.json, /taxpayer–/deductions/2/note` |
| XML | path of the element | `notice.xml, /notice–/notice/signatory` |
| CSV | row and column | `rates.csv, row 1, name–row 3, note` |

## Troubleshooting

**`ragnaroq index` exits `2`, and my PDFs are `review` and their chunks `flagged`.** No OCR engine is installed, so nothing could confirm the PDFs' text layers (`crosscheck.not-run`). The chunks are written and searchable. To have lines accepted, [install Tesseract](#install), check that `ragnaroq engines` lists it, and run `ragnaroq index` again: the files are read again with it. Or, if you trust the text layers, add `--trust-native`.

**Scanned PDFs give no text.** A scanned page needs an OCR engine. Without one it is `blocked` (`ocr.unavailable`) and its text is in no chunk. Install Tesseract and the language data you need, and index again.

**Word, Excel, PowerPoint, HTML or Markdown files are listed as `failed`.** The message says "Some files were not read, because a library is missing: pip install 'ragnaroq[formats]'". Install that extra and run `ragnaroq index` again; those files are read on the next run.

**On Windows, `ragnaroq index` exits `1`** with "ragnaroq index works on Linux and macOS only in this version." Install and run RAGnaroq inside [WSL](https://learn.microsoft.com/windows/wsl/install). `ragnaroq convert` works on Windows as it is.

**`pip install ragnaroq` says "No matching distribution found for ragnaroq".** Your Python is older than 3.12, which is common for the `python3` that comes with macOS. Install Python 3.12 or newer and make the virtual environment with it.

**`pip install "ragnaroq[embed]"` fails on an Intel Mac** with "No matching distribution found for torch>=2.15". PyTorch 2.15 has no build for Intel Macs, so the `embed`, `semantic`, `describe` and `vlm` extras cannot install there. Keyword search, `serve` and everything else work without them; for vectors, use a Linux machine (or a container) or an Apple-silicon Mac.

**"Embeddings need torch, transformers and numpy: pip install 'ragnaroq[embed]'."** Install the `embed` extra, with the CPU-only PyTorch first.

**"Model files are missing from … Pass --embed-models with a folder of the model's files, or --embed-download to fetch …".** Run `ragnaroq index ./my-docs --embed --embed-download` once. After that everything runs offline.

**`ragnaroq search` is slow with vectors.** Each `ragnaroq search` command loads the embedding model again, which takes a few seconds. For many searches, use Python (`ServedFolder` and `LocalEmbedder`, as above) or the MCP server, which load it once; or add `--retriever bm25` for keyword search alone.

**"no .ragnaroq/manifest.json; run: ragnaroq index …".** The folder is not indexed yet. Run `ragnaroq index` on it first.

**The AI assistant does not see the server.** Use full paths for the `ragnaroq` command and the folder, install `ragnaroq[serve]` in the same environment ("ragnaroq serve needs the MCP SDK" means it is missing), and index the folder first.

## Documentation

| Page | What it holds |
| --- | --- |
| [commands.md](https://github.com/pTidke/ragnaroq/blob/main/docs/commands.md) | Every command, its options and its exit codes |
| [output.md](https://github.com/pTidke/ragnaroq/blob/main/docs/output.md) | What it writes: `.ragnaroq/`, the formats and their anchors, `document.json`, `document.md`, every chunk key, images |
| [how-it-works.md](https://github.com/pTidke/ragnaroq/blob/main/docs/how-it-works.md) | How a PDF is read, how each verdict is decided, and the limits that keep hostile files safe |
| [ocr.md](https://github.com/pTidke/ragnaroq/blob/main/docs/ocr.md) | Scanned pages: Tesseract, languages, EasyOCR and the third reader |
| [chunking.md](https://github.com/pTidke/ragnaroq/blob/main/docs/chunking.md) | The eight chunking strategies, the rules that choose them, and `ragnaroq.toml` overrides |
| [metadata.md](https://github.com/pTidke/ragnaroq/blob/main/docs/metadata.md) | `metadata.json`: what each document is and says, every value grounded in its lines |
| [names.md](https://github.com/pTidke/ragnaroq/blob/main/docs/names.md) | The issuer and parties: how they are found, `[names]`, `[confirm]` and `[reject]`, measured results and limits |
| [serving.md](https://github.com/pTidke/ragnaroq/blob/main/docs/serving.md) | Search, retrievers, embedding models, filters, the MCP tools and the vector index |
| [vector-databases.md](https://github.com/pTidke/ragnaroq/blob/main/docs/vector-databases.md) | Loading and syncing Qdrant, Chroma, Pinecone and pgvector |
| [evaluating.md](https://github.com/pTidke/ragnaroq/blob/main/docs/evaluating.md) | How reading, chunks, names and search are measured |
| [measuring.md](https://github.com/pTidke/ragnaroq/blob/main/docs/measuring.md) | The measured results |
| [upgrading.md](https://github.com/pTidke/ragnaroq/blob/main/docs/upgrading.md) | Moving a folder indexed by an earlier version |
| [status.md](https://github.com/pTidke/ragnaroq/blob/main/docs/status.md) | The state of every part |
| [limits.md](https://github.com/pTidke/ragnaroq/blob/main/docs/limits.md) | Everything it does not do yet |
| [roadmap.md](https://github.com/pTidke/ragnaroq/blob/main/docs/roadmap.md) | Where it is going, and in what order |
| [name.md](https://github.com/pTidke/ragnaroq/blob/main/docs/name.md) | Why RAG 'n' AROQ, and the Norse names of its parts |
| [development.md](https://github.com/pTidke/ragnaroq/blob/main/docs/development.md) | Tests, schemas, the source layout and how to extend it |
| [porting-from-the-lab.md](https://github.com/pTidke/ragnaroq/blob/main/docs/porting-from-the-lab.md) | What moves across from the extraction lab it grew out of |
| [CHANGELOG.md](https://github.com/pTidke/ragnaroq/blob/main/CHANGELOG.md) | Every change of every release, with its numbers |

## Status and limits

Version 0.6.0: small, tested, end to end, and measured. Indexing, chunking, metadata, keyword, vector and hybrid search and the local MCP server all work. Still to come: the review screen where a person settles flagged lines, serving from another machine, images in PDFs, charts, and the older `.doc`, `.xls` and `.ppt` files. PDF tables are one chunk each, not cut into rows. [docs/status.md](https://github.com/pTidke/ragnaroq/blob/main/docs/status.md) gives the state of every part, and [docs/limits.md](https://github.com/pTidke/ragnaroq/blob/main/docs/limits.md) every known limit.

## The name

In Old Norse, *ragna rök* is "the fate of the gods", and *rök* means fate, or judgement: passing judgement on every line is what this tool is for. So, **RAG 'n' AROQ**, like rock 'n' roll: RAG, and the four jobs that make it trustworthy, Assess, Read, OCR and Questions. [docs/name.md](https://github.com/pTidke/ragnaroq/blob/main/docs/name.md) tells the rest.

## Development

```bash
git clone https://github.com/pTidke/ragnaroq.git
cd ragnaroq
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[test,serve]" numpy
python -m pytest
ruff check .
```

Tests of the Office, HTML and Markdown readers need the `formats` libraries, the server's tests the MCP SDK (`ragnaroq[serve]`), and the vector index's tests numpy. CI installs them with `pip install -e ".[test,serve]" numpy`; without them those tests are skipped. [docs/development.md](https://github.com/pTidke/ragnaroq/blob/main/docs/development.md) has the rest.

## Licence

Apache License 2.0. See [LICENSE](https://github.com/pTidke/ragnaroq/blob/main/LICENSE). The reference sets hold third-party documents with their own terms: CUAD contracts under CC BY 4.0, and irs.gov documents and Federal Register notices in the public domain. [NOTICE](https://github.com/pTidke/ragnaroq/blob/main/NOTICE) credits them.
