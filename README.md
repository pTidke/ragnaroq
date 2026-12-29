# RAGnaroq

[![PyPI](https://img.shields.io/pypi/v/ragnaroq)](https://pypi.org/project/ragnaroq/) [![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://pypi.org/project/ragnaroq/) [![Licence: Apache 2.0](https://img.shields.io/badge/licence-Apache%202.0-blue)](https://github.com/pTidke/ragnaroq/blob/main/LICENSE)

**The end of bad RAG.** RAGnaroq turns a folder of PDFs and Office, web and data files into **chunks** ready for retrieval (short passages of text, to search or to load into a vector database), with every line anchored to its place in the source and given a verdict by fixed rules before you use it.

- **Every chunk says where it came from:** a **cite** such as `guide.docx, ¶18–¶24` or `native.pdf, p. 1`, and for a PDF the box on the page.
- **Every line is checked, not trusted.** A PDF's text layer can be wrong, and an OCR engine's confidence is high on exactly the errors that matter (`31st` read as `31*`, `01st` read as `015`). So a PDF line is `accepted` only when an independent OCR reading agrees with it on every number and negation; otherwise it is `flagged` or `blocked`, and you choose what to use. That verdict is the chunk's **status**.
- **PDF text in the order a person reads it:** one column after the other, without the running headers and page numbers, and with paragraphs and tables whole where they go on over a page.
- **Ready for your vector database:** `chunks.jsonl` loads into Qdrant, Chroma, Pinecone or pgvector, and each run lists what to upsert and delete.
- **Or use it as it is:** keyword, vector and hybrid search from the shell or from Python, and a read-only server for AI assistants over MCP (the Model Context Protocol, which Claude Code, Claude Desktop and other assistants use to call tools).
- **Local:** the core uses no language model and makes no network call; the optional models run on your machine, offline, once their files are fetched.

It reads `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.html` (and `.htm`, `.xhtml`), `.md` (and `.markdown`), `.json`, `.xml` and `.csv` (and `.tsv`) files; not yet the older `.doc`, `.xls` and `.ppt`.

```
my-docs/   PDF, Word, Excel, PowerPoint, HTML, Markdown, JSON, XML, CSV
   │
   │  ragnaroq index ./my-docs
   ▼
read every file ─▶ check every line ─▶ cut into chunks, each with a cite and a status
   │                (accepted, flagged or blocked)
   ▼
my-docs/.ragnaroq/chunks.jsonl
   ├─▶ your vector database: Qdrant, Chroma, Pinecone, pgvector, …
   ├─▶ ragnaroq search: keyword, vector or hybrid, from the shell or from Python
   └─▶ ragnaroq serve: read-only, to an AI assistant over MCP
```

**Where it fits.** RAGnaroq is the step between your files and your retriever: it takes the place of a document loader and a text splitter. `chunks.jsonl` is plain JSON Lines, so it works with any framework or vector database, or you can skip those and use its own search and MCP server. It does not write answers or run as a hosted service.

**Contents:** [Quick start](#quick-start) · [What you get](#what-you-get) · [Install](#install) · [Common tasks](#common-tasks) · [Understanding the output](#understanding-the-output) · [Troubleshooting](#troubleshooting) · [Documentation](#documentation)

## Quick start

You need Python 3.12 or newer, on Linux or macOS (on Windows, use WSL; see [Install](#install)).

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install "ragnaroq[formats]"          # ragnaroq, spelt with a q; [formats] adds Word, Excel, PowerPoint, HTML and Markdown
```

**Recommended for PDFs:** install the Tesseract OCR program (`sudo apt-get install tesseract-ocr`, or `brew install tesseract` on macOS), so RAGnaroq can confirm the text of your PDFs. Without it every PDF is still read, but its lines come out `flagged`, and a scanned page gives no text.

**1. Index a folder** of your files, here `./my-docs`. It reads every file and writes what it makes into `.ragnaroq/` inside the folder. Your own files are only read, never changed.

```bash
ragnaroq index ./my-docs
```

On stderr it prints one line for each file, then what the run did; on stdout, the counts as JSON. Here it ran on a copy of the 48 sample documents in this repository's [`references/names/tuning`](https://github.com/pTidke/ragnaroq/tree/main/references/names/tuning) folder, with no OCR engine installed; to try the same, run `git clone https://github.com/pTidke/ragnaroq.git` and `cp -r ragnaroq/references/names/tuning my-docs`. The search results, the chunk and the question below come from those documents too.

```
ok       generated/circular-clinics.md
review   generated/consultancy-rao.pdf
...
48 files in 8.7 s: 48 read.
25 need review: ragnaroq status ./my-docs says why.
192 pages read were not cross-checked: no second reader read them.
{"files": {"ok": 23, "review": 25, "failed": 0, "skipped": 0}, "changes": {"added": 48, "changed": 0, "removed": 0, "moved": 0, "chunks_added": 899, "chunks_changed": 0, "chunks_removed": 0}, "out": "my-docs/.ragnaroq"}
```

`ok` means everything in the file passed the trust rules. `review` means something in it wants a person's look: here, PDFs read with no OCR engine installed to confirm their text ([what to do](#troubleshooting)). When any file needs review the command exits with code `2`. That is normal: the chunks are written and usable (in a script, treat `2` as success with warnings; [Exit codes](#understanding-the-output) tells it apart from a mistyped command).

**2. Search it.**

```bash
ragnaroq search ./my-docs "when will the water supply be interrupted" --k 2
```

```
1. generated/notice-water.docx, ¶1–¶7 [accepted]
HARBOUR VALLEY WATER AUTHORITY 14 Quayside Road, Harbour Valley Notice of Planned Water Supply Interruption This notice is issued by Harbour Valley Water Authority under the authority of the Regional Infrastructure Board. 1. The water supply to the streets east of the railway will be interrupted on…

2. generated/supply-agreement.pdf, p. 1 [flagged]
SUPPLY AGREEMENT This Agreement is made between Northgate Foods plc (hereinafter "the Supplier") and Dunmore Catering Ltd ("Buyer"), which replaces its agreement with Gamma plc. 1. Supply The Supplier will deliver fresh bread and dairy goods to the Buyer's kitchens each weekday before seven in the …
```

Each hit gives its cite (the file and the paragraphs, page or cells it came from) and its status in brackets. On stderr it also prints a line such as `auto chose bm25: no vector index of …; run: ragnaroq index my-docs --embed`: keyword search (BM25) ran, because the folder has no vector index yet. That command needs the `embed` extra and, the first time, `--embed-download`: [Vector and hybrid search](#vector-and-hybrid-search) has the steps.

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
    chunks.jsonl        every chunk of the folder, one JSON object a line: load this into a vector database
    changes.json        what this run added, changed, removed and moved, to keep a database in step
    manifest.json       every file: its status, its chunk ids, and the error if it failed
    metadata.json       what each document is and says: title, kind, dates, references, defined terms
    chunking-plan.md    how each document was cut into chunks, and why
    chunking-plan.json  the same plan, as JSON
    files/<file-id>/    one folder a file: document.json (everything, line by line), document.md, and more
    index/              for search: the keyword index, and the vector index after ragnaroq index --embed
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
| `accepted` | It passed every rule. Text from Word, Excel and the other exact formats is the file's own text; a PDF line was confirmed by an independent OCR reading, or typed into a form | Use it |
| `flagged` | Kept, but a rule wants a person to look; `rules` names it. Without an OCR engine every text-layer PDF line gets `crosscheck.not-run` (nothing to check it against); `crosscheck.disagreement` means an OCR reading differed | Use it with care, review it, or leave it out with `--filter status=accepted` |
| `blocked` | Not usable as it stands, such as a scanned page with no OCR engine to read it | Blocked lines are in no text chunk; a table or image judged blocked keeps its chunk, which search leaves out unless you give `--filter status=all`. Fix the cause (often: [install Tesseract](#install)) and index again |

**Lines and files have different statuses.** Each line, and each chunk, gets a verdict: `accepted`, `flagged` or `blocked`; a chunk takes the lowest status of its lines. Each file gets a status, on screen and in the manifest: `ok` (everything in it passed), `review` (a line, table or image is not accepted, or something was not read with certainty), `failed` (it could not be read; the manifest says why) or `skipped` (hidden, empty, over 100 MiB, a link that leads outside the folder, or of a type it does not read). `ragnaroq status ./my-docs` lists each file that is `review` or `failed`, with the reason.

**Each format is judged its own way.** Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV hold their own text, so their lines are `accepted` unless a rule flags something (hidden HTML text, a number format Excel does not know). A PDF's text layer can be wrong, so a PDF line is `accepted` only when an independent OCR reading of the page agrees with it: similar overall, and identical on every number and negation. A scanned line needs two OCR readers that agree; with Tesseract alone it is `flagged` (`ocr.single-reading`). `--trust-native` accepts the clean text-layer lines that no OCR has read, for PDFs whose text layer you trust. Where an OCR engine is installed it still checks every page, so the option saves no time; `--ocr none` leaves the check out.

[docs/output.md](https://github.com/pTidke/ragnaroq/blob/main/docs/output.md) describes every file and key, and [docs/how-it-works.md](https://github.com/pTidke/ragnaroq/blob/main/docs/how-it-works.md) every rule.

## Install

**Python 3.12 or newer.** Check with `python3 --version`. On macOS the `python3` that comes with the system is often older; install a newer one from [python.org](https://www.python.org/downloads/) or with `brew install python@3.12`.

```bash
pip install ragnaroq                     # PDFs, JSON, XML and CSV, and keyword search
pip install "ragnaroq[formats,serve]"    # also Word, Excel, PowerPoint, HTML and Markdown, and the MCP server
```

**Tesseract, for PDFs.** RAGnaroq uses the Tesseract OCR program to read scanned pages and to confirm the text layer of other PDFs. Without it, scanned pages are `blocked` and other PDF lines `flagged`. With it, every PDF page is also read by OCR to check its text layer, so indexing PDFs takes much longer, and the first run after you install it reads the files again.

```bash
sudo apt-get install tesseract-ocr       # Debian and Ubuntu; other languages: tesseract-ocr-hin and the like
brew install tesseract                   # macOS; other languages: brew install tesseract-lang
ragnaroq engines                         # lists the OCR engines found, such as: tesseract <version>; prints nothing when there is none
```

[docs/ocr.md](https://github.com/pTidke/ragnaroq/blob/main/docs/ocr.md) covers languages, EasyOCR and the third reader.

**Where it runs.** `ragnaroq index` runs on Linux and macOS only; on Windows it exits with code `1`, so use [WSL](https://learn.microsoft.com/windows/wsl/install) and install RAGnaroq inside it. `ragnaroq convert` (one file) works anywhere. The extras `embed`, `semantic`, `describe` and `vlm` need PyTorch 2.15 or newer, which installs on Linux and on Apple-silicon Macs with macOS 14 or newer, not on Intel Macs.

**What it needs.** No GPU. The core install fetches no model. The optional models run on the CPU, offline: the names model peaked at 4.50 GiB of memory on a 4-CPU machine with 15.7 GiB of RAM ([docs/names.md](https://github.com/pTidke/ragnaroq/blob/main/docs/names.md)), and a keyword search over 50,000 chunks takes about 67 MiB ([docs/serving.md](https://github.com/pTidke/ragnaroq/blob/main/docs/serving.md#the-keyword-index)).

| Extra | What it adds | Notes |
| --- | --- | --- |
| `formats` | Readers for Word, Excel, PowerPoint, HTML and Markdown | Without it those files are listed as `failed` |
| `serve` | The MCP server, `ragnaroq serve` | |
| `embed` | A local embedding model: vector and hybrid search | PyTorch; fetches 134 MB of model files once |
| `semantic` | Names: who issued each document, and its parties, as filter keys ([below](#find-who-issued-each-document-and-its-parties)) | PyTorch; about 4.1 GB of model files |
| `describe` | A model's one-sentence description of each image | PyTorch; about 1 GB of model files |
| `easyocr` | EasyOCR, a second OCR reader for scanned pages | PyTorch, through EasyOCR; English only |
| `vlm` | A vision-language model (PaddleOCR-VL) as a third reader, for the scanned lines two OCR readers disagree on | PyTorch; about 1.9 GB of model files |
| `test` | pytest, ruff and the `formats` libraries, to work on RAGnaroq itself | |

Model files are fetched only when you ask, with that extra's download flag (`--embed-download`, `--semantic-download`, `--describe-download`, `--vlm-download` or `--easyocr-download`), into the Hugging Face cache (`~/.cache/huggingface`, or where `HF_HOME` points) or into the folder you name with the matching `--…-models` flag (EasyOCR keeps its own). Those of `embed`, `semantic`, `describe` and `vlm` are pinned to one revision and checked against SHA-256 sums. After that every model runs offline. Install the CPU-only PyTorch first, or pip fetches the much larger CUDA build:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu      # add torchvision for easyocr, describe and vlm
pip install "ragnaroq[embed]"
```

## Common tasks

### Keep a folder up to date

Run `ragnaroq index ./my-docs` again whenever the folder changes, with the same options each time. Put them in a `ragnaroq.toml` at the folder's root, and every run has them ([which options it takes](https://github.com/pTidke/ragnaroq/blob/main/docs/commands.md#settings-that-stay-index)):

```toml
[index]
lang = "eng+hin"
trust-native = true
semantic = true
embed = true
exclude = ["drafts/", "*.tmp"]     # files to leave out
```

What the command line gives wins over the file. A run without `--lang` reads the files it affects again without it, a run without `--trust-native` judges the PDFs again, which takes seconds, and a run without `--semantic` takes the names off the chunks: when a setting is not what it was in the last run, the run says which one, and how many files that reads or judges again, before it reads any. Without `--embed`, new and changed chunks stay out of the vector index and rank by keyword only until the next `--embed` run. Only files whose content or settings changed are read again, and `.ragnaroq/changes.json` lists the chunks added, changed and removed. `--fresh` reads every file again.

**A folder that cannot be written to**, such as a read-only share, keeps its index elsewhere: add `--state-dir DIR` to `index`, and the same to `review`, `search`, `serve` and `status`.

[docs/commands.md](https://github.com/pTidke/ragnaroq/blob/main/docs/commands.md#ragnaroq-index) has every option.

### Search

```bash
ragnaroq search ./my-docs "penalty for late filing" --k 5
ragnaroq search ./my-docs "penalty for late filing" --filter file_type=pdf --filter date_from=2026-01-01
ragnaroq search ./my-docs "penalty for late filing" --json      # the whole result, each hit's whole text
```

A text that stands in several places, as in copies of a file, is one hit, and the line `also at:` names the others. `--all-copies` gives each as a hit.

`--filter KEY=VALUE` narrows the search by `status` (accepted and flagged by default; `status=all` adds blocked text), `path` (exact, a folder prefix ending in `/`, or a glob), `file_type`, `kind` (the chunk's kind: `text`, `table`, `image`, `definition` or `summary`), `issuer` and `parties` (filled only by the names stage, which is off by default: see [Find who issued each document](#find-who-issued-each-document-and-its-parties)), `references` and `terms` (both without regard to case), and a date range, `date_from` and `date_to` (chunks whose dates overlap it; a chunk with no date never passes). Repeat a key to match any of its values (all but `path`, `date_from` and `date_to`, which take one). [docs/serving.md](https://github.com/pTidke/ragnaroq/blob/main/docs/serving.md) has the details.

### Vector and hybrid search

Keyword search needs nothing more. For search by meaning, add a local embedding model, which keeps a vector index beside the chunks:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[embed]"
ragnaroq index ./my-docs --embed --embed-download     # the first time: fetches the model's files (134 MB)
ragnaroq index ./my-docs --embed                      # later runs embed only the texts that are new
```

`ragnaroq search` then fuses the keyword and vector rankings (hybrid) on its own; `--retriever bm25`, `vector` or `hybrid` chooses one. On test questions kept apart from tuning, hybrid put the passage that answers each question nearer the top than keyword search alone (mean reciprocal rank, where higher is better: MRR 0.513 against 0.425; [docs/measuring.md](https://github.com/pTidke/ragnaroq/blob/main/docs/measuring.md#search)). Those questions are worded unlike their answers, and on them vector alone ranked higher still (0.574): ask for `--retriever vector` when your questions rarely use the words of their answers. The default model, `bge-small-en-v1.5`, is for English; for other languages use `--embed-model multilingual-e5-small` with `index`, `search` and `serve` alike, since each model keeps its own index.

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

It should say `Connected`. Run by hand in a terminal, `ragnaroq serve` says on stderr what it serves and waits for a host on stdin (Ctrl-C ends it).

**Claude Desktop.** Add the server to `claude_desktop_config.json` (on macOS in `~/Library/Application Support/Claude/`), then restart the app:

```json
{
  "mcpServers": {
    "ragnaroq": {
      "command": "/Users/you/projects/.venv/bin/ragnaroq",
      "args": ["serve", "/Users/you/projects/my-docs"]
    }
  }
}
```

Other hosts take the same command and arguments. On Windows, index and serve the folder inside WSL. Three things to know:

- **Use full paths** for the command and the folder: a host does not start the server in your shell, so it does not see your virtual environment or your current folder.
- **Index first, and fetch models first.** The server serves the latest whole index (re-index while it runs and its next call uses the new one, with no restart), writes nothing, and never downloads a model: if the folder has a vector index, fetch the model once beforehand with `ragnaroq index ./my-docs --embed --embed-download`.
- **Model cache.** A host passes the server few of your environment variables, so if you set `HF_HOME`, `HF_HUB_CACHE` or `XDG_CACHE_HOME`, set it under `"env"` beside `"args"` too (`"env": {"HF_HOME": "/Users/you/hf"}`), or give the server a folder that holds the model's own files (config.json, model.safetensors, …): fill one with `ragnaroq index ./my-docs --embed --embed-models /Users/you/bge-small --embed-download` and add `"--embed-models", "/Users/you/bge-small"` to `args`. When the server cannot find the model it still runs, by keyword search only, and each search's `note` says why.

[docs/serving.md](https://github.com/pTidke/ragnaroq/blob/main/docs/serving.md#the-tools) describes each tool.

**Local only.** Search, the embedding model and the server run on the machine that holds the folder, and nothing is sent anywhere. Serving from another machine, over HTTP with logins, comes next ([roadmap](https://github.com/pTidke/ragnaroq/blob/main/docs/roadmap.md)).

### Load the chunks into a vector database

`.ragnaroq/chunks.jsonl` loads into Qdrant, Chroma (from 1.5.0, the first release that takes lists), Pinecone, pgvector and others as it stands: embed `embedding_text`, store `text` and `metadata` as the payload, and upsert by `id`. After each run, apply `changes.json`: upsert what was added and changed, delete what was removed, and when its `reset` is `true`, or your store [missed a run](https://github.com/pTidke/ragnaroq/blob/main/docs/vector-databases.md#seeing-that-a-run-was-missed), load every chunk and drop every id that is not in `chunks.jsonl`. With Chroma:

```python
import json
from pathlib import Path

import chromadb

out = Path("my-docs/.ragnaroq")
chunks = [json.loads(line) for line in (out / "chunks.jsonl").read_text().splitlines()]
removed = json.loads((out / "changes.json").read_text())["chunks_removed"]
vectors = embed([chunk["embedding_text"] for chunk in chunks])   # embed() is your embedding model

collection = chromadb.PersistentClient("chroma").get_or_create_collection("chunks")
if removed:
    collection.delete(ids=removed)
collection.upsert(
    ids=[c["id"] for c in chunks],
    documents=[c["text"] for c in chunks],
    embeddings=vectors,
    metadatas=[c["metadata"] for c in chunks],
)
```

It embeds and upserts every chunk, which is always safe. To embed only what changed, first keep the chunks whose `id` is in `chunks_added` or `chunks_changed`.

[docs/vector-databases.md](https://github.com/pTidke/ragnaroq/blob/main/docs/vector-databases.md) has the same for Qdrant, Pinecone and pgvector, filters on the list keys, and what to do when `changes.json` says `reset`.

### Convert one file

```bash
ragnaroq convert notification.pdf --out out/
```

It writes `document.json`, `document.md`, `chunks.jsonl` and `metadata.json` into `out/`, and works on Windows too. It takes the same reading options as `index`.

### Use it from Python

Index a folder, then search it:

```python
from ragnaroq import index, search

report = index("my-docs")                  # does what `ragnaroq index my-docs` does, with the same defaults
print(report.failed, report.needs_review)  # how many files failed, and whether something needs a person

result = search("my-docs", "when are returns due", k=5)
for hit in result.hits:
    print(hit.cite, hit.status, hit.text)
```

`index` takes other settings as a `Config`, for example `index("my-docs", Config(languages=("eng", "hin")))`, and raises `FolderError` when the folder cannot be indexed. The table `[index]` of a `ragnaroq.toml` is for the command: `index` goes by its arguments. `report.manifest.files` holds every file with its status, and why it failed or was skipped. The vectors come from the command: `ragnaroq index my-docs --embed`.

Each call given a path opens the folder again. For many searches, open the folder and load the embedding model once and pass them in:

```python
from ragnaroq import search
from ragnaroq.serve import LocalEmbedder, ServedFolder, parse_filters

folder = ServedFolder.open("my-docs")      # open the index once
embedder = LocalEmbedder()                 # vectors need ragnaroq[embed]; the model loads on the first search
result = search(folder, "when are returns due", k=5, filters=parse_filters(["file_type=pdf"]), embedder=embedder)
print(result.retriever, result.note)       # the ranking that ran, and why: hybrid where the folder has a vector index and the model's files are found
```

To read one file, of any format that RAGnaroq reads:

```python
from ragnaroq import convert, write

document = convert("notification.pdf")     # convert(..., config=Config(languages=("eng", "hin"))), with Config from ragnaroq, adds OCR languages
print(document.summary)                    # the count of lines accepted, flagged and blocked, and more
write(document, "out/")                    # the files that `ragnaroq convert` writes, with the pictures of a Word or web page
```

`convert` raises `ConversionError` for a file that cannot be read, and its message says why.

### Settle what needs a person

```bash
ragnaroq review ./my-docs
```

It lists every flagged line, table, picture and note, with the place and the reason, as entries for `ragnaroq-review.toml`, a file that you keep beside your documents. Compare an item with its page, correct the text if it is wrong, take away the `#` before the entry, add it to that file and run `ragnaroq index` again: the line is `accepted`, without reading the file again. When everything is settled the run exits `0`. [docs/commands.md](https://github.com/pTidke/ragnaroq/blob/main/docs/commands.md#ragnaroq-review) explains the file.

### Choose how files are cut: `ragnaroq.toml`

Each document is cut by one of eight strategies, chosen by rules from what it holds (numbered paragraphs, questions and answers, sections, tables, slides, records). A `ragnaroq.toml` at the folder's root can choose another for a file or a pattern:

```toml
[chunking]
"faq/*.pdf" = "question-answer"
"notes/*.md" = { strategy = "sentences", max_chars = 800, min_chars = 100 }
```

The file itself is listed as `skipped` when the folder is indexed; that is expected. `.ragnaroq/chunking-plan.md` shows the strategy each document got, and why. [docs/chunking.md](https://github.com/pTidke/ragnaroq/blob/main/docs/chunking.md) explains the rules.

### Find who issued each document, and its parties

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[semantic,formats]"
ragnaroq index ./my-docs --semantic --semantic-download
```

A small local model reads the places where a document names its issuer and parties, and strict rules back each name before it becomes a filter key (`issuer`, `parties`) on every chunk. It is off by default. Only names that stand on accepted lines reach the chunks, so a PDF's names need its lines confirmed first: [install Tesseract](#install), or add `--trust-native` if you trust its text layer. Word, Excel, PowerPoint, HTML and Markdown lines are accepted as they are. A name no rule backs is kept as a proposal, which you can confirm in `ragnaroq.toml` when it stands on an accepted line. [docs/names.md](https://github.com/pTidke/ragnaroq/blob/main/docs/names.md) explains it, with its measured results.

### Measure it on your own questions

Write a JSON Lines file of questions, each with the file's path inside the folder and a short passage of it that answers the question:

```json
{"question": "When does Revenue Procedure 2026-10 take effect?", "path": "real/irs-rp-26-10.pdf", "answer": "effective for all ruling requests received on or after"}
```

```bash
ragnaroq evaluate ./my-docs --chunking questions.jsonl --out results/
```

The report, `results/chunking.md`, says where the chunk holding each answer ranks, for the current chunker (labelled `0.4`, the release that brought it) and the older one of 0.3 (labelled `0.3`). It exits `1` when a passage is held whole by no chunk. [docs/evaluating.md](https://github.com/pTidke/ragnaroq/blob/main/docs/evaluating.md) covers this and the other measurements.

## Understanding the output

**Why a file is `review`.** Find its `file_id` in `.ragnaroq/manifest.json` and open `.ragnaroq/files/<file-id>/document.json`: the `flags` of the file, of its pages and of its lines name each rule. `document.md` beside it shows line and image flags as `<!-- flagged: … -->` comments.

**Cites.** Every line records its place in its file. A chunk's cite is its file's path, then the place of its first line and, when it runs over several, a dash and the place of its last: `guide.docx, ¶18–¶24`.

| Format | A line's place | Example |
| --- | --- | --- |
| PDF | page (and, in `anchors`, the box on it) | `p. 3` |
| Word | paragraph, table cell or footnote | `¶18`, `table 1, row 2, column 1`, `footnote 1` |
| Excel | sheet and cell | `Rates!C7` |
| PowerPoint | slide and shape, or the notes | `slide 4, Title 1`, `slide 2 notes` |
| HTML, XML | path of the element | `/html/body/table/tr[1]/td[2]` |
| Markdown | line range of a block | `lines 40–42` |
| JSON | JSON pointer | `/deductions/0/section` |
| CSV | row and column | `row 12, Amount` |

A PDF chunk names its page (`native.pdf, p. 1`), or its pages when it runs over several (`pp. 2–3`), and a sheet's chunk the range of its cells (`rates.xlsx, Rates!A1:D12`). A Markdown place is itself a range of lines, so a chunk cites the lines it runs over, from the first line of its first block to the last line of its last (`generated/guidance-filing.md, lines 1–7`), and a single line as `line 5`. [Formats and anchors](https://github.com/pTidke/ragnaroq/blob/main/docs/output.md#formats-and-anchors) has every format.

**Exit codes.** `0`: done, and nothing needs a person (for `search`: it ran, with or without hits). `1`: an error, such as a file that failed, a folder not indexed, an empty query, a `--k` outside 1 to 50, or a filter that is not valid. `2`: the output is written, and something needs a person: a line, table or image not accepted, or a flag on a file, as on a folder of PDFs with no OCR engine installed. So `convert` can exit `2` with every line accepted, when the file carries a flag such as `encoding.guessed`.

Every command also exits `2` when its command line is wrong (an unknown option, a missing argument, or a value it refuses, such as `--retriever foo` or `--k abc`). It then prints a usage message on stderr and nothing on stdout, so in a script, tell this apart from "something needs a person" by checking that stdout holds the JSON summary. [docs/commands.md](https://github.com/pTidke/ragnaroq/blob/main/docs/commands.md#exit-codes) has the codes of every command.

## Troubleshooting

**`ragnaroq index` exits `2`, and my PDFs are `review` and their chunks `flagged`.** No OCR engine is installed, so nothing could confirm the PDFs' text layers (`crosscheck.not-run`). The chunks are written and searchable. To have lines accepted, [install Tesseract](#install), check that `ragnaroq engines` lists it, and run `ragnaroq index` again: the files are read again with it, which takes a while for PDFs. Or, if you trust the text layers, add `--trust-native`.

**Scanned PDFs give no text.** A scanned page needs an OCR engine. Without one the page is blocked: the file is `review`, its manifest entry counts the page in `pages_scanned` and has no lines and no chunks, and the page carries the flag `ocr.unavailable` in its `document.json`. Install Tesseract and the language data you need, and index again.

**Word, Excel, PowerPoint, HTML or Markdown files are listed as `failed`.** The message says "Some files were not read, because a library is missing: pip install 'ragnaroq[formats]'". Install that extra and run `ragnaroq index` again; those files are read on the next run.

**On Windows, `ragnaroq index` exits `1`** with "ragnaroq index works on Linux and macOS only in this version." Install and run RAGnaroq inside [WSL](https://learn.microsoft.com/windows/wsl/install). `ragnaroq convert` works on Windows as it is.

**`pip install ragnaroq` says "No matching distribution found for ragnaroq".** Your Python is older than 3.12 (the line above it says `Requires-Python >=3.12`), which is common for the `python3` that comes with macOS and with older Linux releases. Install Python 3.12 or newer and make the virtual environment with it, for example `python3.12 -m venv .venv`.

**`pip install "ragnaroq[embed]"` fails on an Intel Mac** with "No matching distribution found for torch>=2.15". PyTorch 2.15 has no build for Intel Macs, so the `embed`, `semantic`, `describe` and `vlm` extras cannot install there. Keyword search, `serve` and everything else work without them; for vectors, use a Linux machine (or a container) or an Apple-silicon Mac.

**"Embeddings need torch, transformers and numpy: pip install 'ragnaroq[embed]'."** Install the `embed` extra, with the CPU-only PyTorch first.

**"Model files are missing from … Pass --embed-models with a folder of the model's files, or --embed-download to fetch …".** Run `ragnaroq index ./my-docs --embed --embed-download` once. After that everything runs offline.

**`ragnaroq search` is slow with vectors.** Each `ragnaroq search` command loads the embedding model again, which takes a few seconds. For many searches, use Python (`ServedFolder` and `LocalEmbedder`, as above) or the MCP server, which load it once; or add `--retriever bm25` for keyword search alone.

**"no .ragnaroq/manifest.json; run: ragnaroq index …".** The folder is not indexed yet. Run `ragnaroq index` on it first. If it was indexed with `--state-dir`, give this command the same one.

**The AI assistant does not see the server.** Use full paths for the `ragnaroq` command and the folder, install `ragnaroq[serve]` in the same environment ("ragnaroq serve needs the MCP SDK" means it is missing), and index the folder first. With Claude Code, `claude mcp list` should say `Connected`.

## Documentation

**Using it:** [commands.md](https://github.com/pTidke/ragnaroq/blob/main/docs/commands.md) (every command, its options and exit codes) · [output.md](https://github.com/pTidke/ragnaroq/blob/main/docs/output.md) (every file and chunk key) · [serving.md](https://github.com/pTidke/ragnaroq/blob/main/docs/serving.md) (search, filters, embedding models, the MCP tools) · [vector-databases.md](https://github.com/pTidke/ragnaroq/blob/main/docs/vector-databases.md) (Qdrant, Chroma, Pinecone, pgvector) · [ocr.md](https://github.com/pTidke/ragnaroq/blob/main/docs/ocr.md) (scanned pages) · [chunking.md](https://github.com/pTidke/ragnaroq/blob/main/docs/chunking.md) (the strategies and `ragnaroq.toml`) · [metadata.md](https://github.com/pTidke/ragnaroq/blob/main/docs/metadata.md) (`metadata.json`) · [names.md](https://github.com/pTidke/ragnaroq/blob/main/docs/names.md) (issuer and parties) · [upgrading.md](https://github.com/pTidke/ragnaroq/blob/main/docs/upgrading.md) (a folder indexed by an earlier version)

**How it works and how well:** [architecture.md](https://github.com/pTidke/ragnaroq/blob/main/docs/architecture.md) (the stage graphs, the definitions and the operating procedures) · [how-it-works.md](https://github.com/pTidke/ragnaroq/blob/main/docs/how-it-works.md) (how each verdict is decided) · [evaluating.md](https://github.com/pTidke/ragnaroq/blob/main/docs/evaluating.md) (how it is measured) · [measuring.md](https://github.com/pTidke/ragnaroq/blob/main/docs/measuring.md) (the measured results) · [limits.md](https://github.com/pTidke/ragnaroq/blob/main/docs/limits.md) (what it does not do yet) · [status.md](https://github.com/pTidke/ragnaroq/blob/main/docs/status.md) (the state of every part)

**The project:** [roadmap.md](https://github.com/pTidke/ragnaroq/blob/main/docs/roadmap.md) (what comes next) · [CHANGELOG.md](https://github.com/pTidke/ragnaroq/blob/main/CHANGELOG.md) (every release) · [development.md](https://github.com/pTidke/ragnaroq/blob/main/docs/development.md) (tests, layout, extending it) · [name.md](https://github.com/pTidke/ragnaroq/blob/main/docs/name.md) (the name)

## Status and limits

Version 0.7.5: indexing, chunking, metadata, keyword, vector and hybrid search and the local MCP server all work. Still to come: the review screen where a person settles flagged lines, serving from another machine, images in PDFs, charts, and the older `.doc`, `.xls` and `.ppt` files. PDF tables are cut at their pages only, not into rows. [docs/status.md](https://github.com/pTidke/ragnaroq/blob/main/docs/status.md) gives the state of every part, and [docs/limits.md](https://github.com/pTidke/ragnaroq/blob/main/docs/limits.md) every known limit.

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

## Getting help

Questions and bugs: [GitHub issues](https://github.com/pTidke/ragnaroq/issues). Include the output of `ragnaroq --version` and, for a file that failed, its entry in `.ragnaroq/manifest.json`.

## Licence

Apache License 2.0. See [LICENSE](https://github.com/pTidke/ragnaroq/blob/main/LICENSE). The sample and test documents in this repository (`references/`) include third-party documents with their own terms: CUAD contracts under CC BY 4.0, and irs.gov documents and Federal Register notices in the public domain. [NOTICE](https://github.com/pTidke/ragnaroq/blob/main/NOTICE) credits them.
