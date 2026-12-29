# Where RAGnaroq is going

Today ragnaroq reads a folder of PDFs, Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV files, and writes text a language model can read and a vector index can ingest, with every line anchored to its place in its file and a rule-based verdict on whether it can be trusted. It searches the folder, and serves it to a model on the same machine over MCP ([serving.md](serving.md)).

The goal is wider. The Norse names used below are explained in [the name](name.md). In three steps:

1. Add ragnaroq to your project.
2. Point it at a folder.
3. The folder becomes ready for retrieval: every file read, checked, described and indexed, and served to any model through MCP, on your machine or a server you choose.

The files can be of any type. 0.4 reads the common ones: PDF, Word, Excel, PowerPoint, JSON, XML, CSV, Markdown and HTML. The old binary Office formats (`.doc`, `.xls`, `.ppt`) are not read.

```
folder ─▶ readers        one per file type, all writing the same document.json
       ─▶ trust          rules ─▶ a local OCR model reads doubtful lines again ─▶ a person decides the rest
       ─▶ semantic layer metadata.json: a master file of what each document is and says, every value grounded in its source (rules in 0.4, issuer and parties by a local model in 0.4.1, the rest later)
       ─▶ chunks         a strategy per document, chosen from the metadata (chunking-plan.json)
       ─▶ index          embeddings in a local store, or pgvector, Qdrant and others
       ─▶ serve          Python API, command line, MCP server (stdio locally, HTTP on a server)
```

## Principles

These hold for every stage.

1. **Everything is anchored.** Every unit of text records exactly where it came from:
   - PDF: page and box;
   - Excel: sheet and cell;
   - PowerPoint: slide and shape;
   - Word: paragraph or table cell;
   - JSON: JSON pointer;
   - XML: XPath.

   A chunk, a metadata value and an answer can always be traced back.
2. **Nothing is changed silently.** A model's correction is a proposal, kept as another reading with its provider, model and cost. It is accepted only by rule. When it fails the rules, a person is asked.
3. **The core stays offline and deterministic.**
   - Model stages (OCR model, metadata, embeddings) are optional extras, switched on explicitly.
   - Local models from Hugging Face or Ollama are the default, so everything can run free and offline.
   - Hosted models are an option, with a budget per run. Results are cached.
4. **Incremental.** Files are identified by content hash. Changing one file re-processes that file only.
5. **Honest numbers.** For each file type, accuracy is measured on human-verified reference sets. A verdict of *accepted* means "passed the rules"; the measured error rate says how far to trust that.

## What a processed folder looks like

```
my-folder/
  ...your files, untouched...
  .ragnaroq/
    manifest.json      every file: hash, reader, status, counts, chunk ids   (0.3)
    changes.json       what changed since the last run                       (0.3)
    chunks.jsonl       every chunk of the folder                             (0.3)
    files/<id>/        document.json, document.md, chunks.jsonl, images/     (0.3)
    metadata.json      the master metadata file for the whole folder         (0.4)
    chunking-plan.json, chunking-plan.md   each document's strategy and why   (0.4)
    index/             the keyword index and the vector index                (0.6)
```

## The stages

### Readers: Runes

Each file type has a reader that writes the same `document.json` contract, with anchors suited to the type.

- **Office files:** Word, Excel and PowerPoint carry their text, so they need little OCR beyond embedded images. Done in 0.3.
- **Structured data:** in JSON and XML, the shape itself is the structure, so headings and sections come from keys and elements.

### Trust and repair: the Norns and Heimdall

The PDF rules that exist today stay first. Lines that remain doubtful get one more reader: a small document-OCR model from Hugging Face that runs locally, free and offline (`ragnaroq[vlm]`).

- **The model:** PaddleOCR-VL-1.6, shipped in 0.2.0 as an optional third reader. It has about 0.9 billion parameters, an Apache 2.0 licence and 109 languages including Hindi, and it runs on a CPU. It is still to be measured against GLM-OCR on our reference set.
- **What it sees:** only the crop of each doubtful line, so it runs on the few lines that need it, not on everything. Reading whole pages is not planned: it takes minutes a page on a CPU. A comparison with GLM-OCR comes later.
- **How its reading is used:** its reading is one more independent reading, like Tesseract's and EasyOCR's, and the existing rule decides. A line is accepted only if the validators pass and two independent readings agree on every critical token (numbers, dates, negations). The model is never trusted on its own. When it agrees with an OCR reading other than the first reader's, that reading's text can replace the first reader's, and `resolution` records it.
- **Reproducibility:** the weights are pinned to a revision and checked, and decoding is greedy, so with the same model, number format and versions the same crop gives the same reading. The per-line time limit and the optional budget are wall-clock limits, so on a slow or busy machine they can change which lines are read.
- **If it still disagrees,** the line stays flagged for a person in the review UI (0.5).

A hosted model (Gemini, OpenAI and others) can be switched in instead for people without the compute. It is optional, with a budget per run and the cost of every call recorded.

### The semantic layer, `metadata.json`: Mímir

A master file describing every document in the folder. In 0.4 it is made by rules, with no model: title, kind, dates, periods, amounts, references, the files a document names, structure counts, scripts and trust. 0.4.1 adds the issuer and the parties (`ragnaroq[semantic]`): a small model from Hugging Face, pinned and run offline on a CPU, reads the few places where a document names them, and a rule must back each name's role before it reaches a chunk. The fields that need more understanding come later. Google's [LangExtract](https://github.com/google/langextract) may come back for the fields that need a whole document, with a local model by default (free and offline), or Gemini or OpenAI if you choose.

- **Fields:** in 0.4, what a rule can find and ground; in 0.4.1, the issuer and the parties. Later: other entities, topics, the document's own type and its main date, and domains can add their own.
- **Grounding:** every value, from a rule or from a model, names the lines it came from, their citation and their status. A metadata value is therefore as checkable as a line. A model's value must be an exact quote, and it reaches a chunk only when a rule backs it or a person confirms it.
- **Folder level:** a catalogue of documents, links between documents that cite each other, and a glossary. Done in 0.4. In 0.4.1 the folder also groups the names of issuers and parties, and lists the names no rule backed for a person to review.

### Chunking strategies: Mímir, with Huginn's second opinion

Chunking is chosen per document from `metadata.json`: fixed rules first, then a second opinion from a local language model. The result is written to `chunking-plan.json` and `chunking-plan.md` with the reasons for each choice. Where the two disagree, a questions file or a person settles it. 0.4 has the rules, the plan files, the overrides and the questions-file check; the second opinion comes later.

- **Strategies (0.4):** single, question-answer, numbered paragraphs, sections, table rows, slides, records, and sentences as the fallback.
- **Additions for every strategy (0.4):** definitions, date, period and reference filters, small-to-big parents, chunks cut by script (a script run to a chunk, with exceptions: see Scripts in [chunking.md](chunking.md)). Filters on the issuer and the parties came in 0.4.1; filters on other entities come later, with the entities.
- **Checking (0.4):** `ragnaroq evaluate --chunking` tests the chunks against a questions file, 0.4's against 0.3's.

[chunking.md](chunking.md) has the signals, the rules, what comes later and the size limits.

### Index and serve: Muninn, Bifröst and the Völva

- **Search (0.6.0):** keyword search (BM25) with the core install, filters on the chunk metadata, and hybrid search where the folder has a vector index, from the command line, Python and the server. Every hit carries its citation and status.
- **Embeddings (0.6.0):** a small local model, pinned and run offline on a CPU (`ragnaroq[embed]`), chosen on a tuning question set and checked once on a held-out one. A hosted provider can be added behind the same interface later.
- **Store:** a local vector index beside the chunks, `.ragnaroq/index/`, exact and kept up to date incrementally (0.6.0). Adapters for pgvector, Qdrant and others come later; [vector-databases.md](vector-databases.md) shows how to load the chunks into them today.
- **MCP server:** tools to search, list documents, fetch a document or a passage, and cite by anchor. Over stdio on your machine in 0.6.0; over HTTP on a server, with logins and a container recipe, next.

### Review UI: Forseti

A lightweight local web app, `ragnaroq review ./folder`, shows each flagged line beside the crop of the original. The user accepts it, fixes it or marks it unreadable.

The command and the store are done: `ragnaroq review` lists what is open as text, and the decisions are kept in `ragnaroq-review.toml` beside the files, not in `.ragnaroq/`, which can be made again ([Commands](commands.md#ragnaroq-review)). They become readings by a person. The app will write the same file. They also grow the reference set used to measure accuracy.

## Milestones

| Version | Theme | What it delivers |
| --- | --- | --- |
| **0.1** ✓ | Trustworthy PDFs | Done in 0.1.0: reference sets with a known answer and `ragnaroq evaluate` (false-accept rate, overall and on critical tokens); a first measurement on public IRS documents; the code rule and low-resolution reading that brought critical errors to zero on it; per-page time, memory and character limits; on PyPI. Moved on: human-verified real scans, and pinned OCR model versions. |
| **0.2** ✓ | Third reader | Done in 0.2.0, and in 0.2.1 a lone "|" in OCR text is flagged: a local OCR model (PaddleOCR-VL-1.6) reads the crop of each scanned line the two OCR readers dispute, and a fixed rule settles it or keeps it for a person; measured on a held-out set (41.7% fewer lines sent to a person, none settled wrong on a number, date or negation). Open: a "1" read as "|" by both readers. |
| **0.3** ✓ | Folders and formats | Done in 0.3.0: `ragnaroq index ./folder` writing `.ragnaroq/`, with incremental runs, on Linux and macOS; readers for Word, Excel, PowerPoint, JSON, XML, CSV, Markdown and HTML, each line anchored to its place in its file (schema 0.3.0, policy 0.6); images saved and described, with an optional model sentence kept as a label; chunks and `changes.json` that load into Qdrant, Chroma, Pinecone and pgvector; a demo folder of awkward files that scores 100% on every exact format. The PDF numbers did not move. Open: charts, PDF images, the old `.doc`, `.xls` and `.ppt`, and Windows. |
| **0.4** ✓ | Metadata and chunking, by rule | Done in 0.4.0, by rule and with no model: `metadata.json` for each document and for a folder (title, kind, dates, periods, amounts, references, structure, a catalogue, links and a glossary, every value grounded in its lines); eight chunking strategies, chosen for each document by fixed rules and written to `chunking-plan.json` and `chunking-plan.md`; `ragnaroq.toml` overrides; chunks that never cut a word, and a sentence only when one sentence is longer than the limit (then it is cut at whitespace and flagged `chunk.long-sentence`), with parents and list filters (`dates`, `periods`, `references`, `terms`); `ragnaroq evaluate --chunking`. Measured on 64 held-out questions: MRR 0.760 against 0.3's 0.701, top 3 53 against 51. Open: PDF tables are not cut into rows. |
| 0.4.x | Semantic layer, with a model | Issuer and parties done in 0.4.1: a pinned local model reads the places where a document names them, a rule backs each name's role, and the names reach two filter keys on every chunk (`issuer`, `parties`) with no new embeddings; `[names]`, `[confirm]` and `[reject]` in `ragnaroq.toml`; `ragnaroq evaluate --names`. Held-out set A, scored once, failed the gate (2 wrong parties, 35% of the parties), so the party rules were fixed on a development set of real documents and held-out set B was scored once: no wrong value, parties 23 of 40 (57.5%), issuer 0 of 27. Issuer coverage is low, because many issuers are named only where the rules do not look, such as the Federal Register's `AGENCY:` field or the subject of "the IRS published". Later: the document's own type, its topics, its main date and other entities, and a local model's second opinion on the chunking plan, settled by a questions file or a person. |
| 0.5 | Review UI | The local review UI, where a person settles the flagged lines; hosted models optional. Still to come. |
| **0.6** ✓ | Serve, local first | Done in 0.6.0, on your machine: `ragnaroq search` with filters, from the command line and Python; an optional local embedding model (bge-small-en-v1.5) and a vector index beside the chunks, kept up to date incrementally; hybrid search; and `ragnaroq serve`, a read-only MCP server over stdio with four tools. Measured on a held-out question set scored once: hybrid MRR 0.513 against BM25's 0.425. 0.6 came before 0.5. Next, as 0.6.x: the remote half, an HTTP transport, logins, several folders behind one server and a container recipe; then store adapters. |
| **0.6.2** ✓ | Faster, with the same output | Done in 0.6.2: up to four pages or files read at once, more than three times as fast on a 60-page PDF with 4 CPUs; a keyword search over 50,000 chunks in under 1 s instead of 6 to 8; larger pages (A3 at 300 dots per inch, A0); a second try for what a time limit left unread; a summary of each run, `--dry-run` and `ragnaroq status`. |
| **0.7.0** ✓ | PDFs in the order they are read | Done in 0.7.0: columns and sidebars one after the other; running headers, footers and page numbers out of the chunks; divided words, paragraphs and tables joined over lines and pages; tables without ruled lines; headings by how they look; the values typed into forms. Measured on 77 [labelled pages](evaluating.md#evaluating-the-layout), 52 of them held out: far better than 0.6.2, and short of its goals for the order and the headings. |
| Later | Harder PDFs | Scan recovery, turned scans, tables on scans, tables that can be accepted, very long documents, more languages (see `porting-from-the-lab.md`). |

## Open questions

- **Defaults** for the local OCR model and the metadata model, chosen by measured accuracy and speed on a CPU, as the embedding model was in 0.6.0 (`bge-small-en-v1.5`, with `multilingual-e5-small` for text not in English). The aim is that the whole pipeline runs free and offline, with hosted models as an option.
