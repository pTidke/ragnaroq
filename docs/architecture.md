# Architecture and operating procedures

This page is for the person who runs RAGnaroq in production and for the person who changes its code. It has four parts:

- [The system](#the-system): the parts, the processes and what is stored where.
- [The graphs](#the-graphs): each chain of stages, with what starts it, what goes in and out, and what happens when a stage fails.
- [Definitions](#definitions): the data and the settings, each with what it means and what a change of it costs.
- [Operating procedures](#operating-procedures): what to type, in which order, and what to do with each outcome.

It describes version 0.7.7. The other pages hold the detail of each part, and this page links to them. Where this page and the code differ, the code is right: say so in an issue.

**A word on "DAG".** RAGnaroq has no scheduler and no workflow engine: no Airflow, Dagster or Prefect file is in the repository, and none is needed. One command, `ragnaroq index`, walks a fixed graph of stages inside one run, and your own cron, CI or scheduler starts that command. So "the graphs" below are the stage graphs that the code implements, drawn as they run. Each one is directed and has no cycle, with one stated exception: a file with something left unread is read once more by the next run.

## The system

### What it is

RAGnaroq turns a folder of PDF, Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV files into chunks for search. Every line keeps its place in its file (an anchor), and fixed rules give every line a verdict: `accepted`, `flagged` or `blocked`. It searches the result by keyword, by vector or by both, and serves it to an assistant over MCP. It never writes an answer: it only finds and cites.

### Principles

These decide every design choice below. The plan of action in `docs/superpowers/plans/` states them in full.

| Principle | What it means when you run it |
| --- | --- |
| Offline and deterministic core | The same files, options, versions and OCR data give the same output, on any number of jobs. The core makes no network call |
| Models are optional and explicit | Each model stage has its own extra to install and its own switch, and fetches files only with its own `--…-download` option |
| Rules give the verdicts | No engine's confidence decides anything. A repair is kept as a reading or as a flag that names its rule |
| Nothing loses its place | A line that is moved, joined or left out of the chunks stays in `document.json` with its anchor |
| Versions are keys | What changes the output is hashed into a key. A changed key reads, judges or cuts again only the files it concerns |
| One file never stops a run | A page or a file that fails, fails alone, with a rule that says why |
| 4 CPUs, no GPU | Every stage, the model stages included, must run on that |

### Component map

```
                               your folder (opened for reading only)
                                          │
        ┌─────────────────────────────────┼──────────────────────────────────────┐
        │ READ                            ▼                                      │
        │   readers/__init__.py  detect the format: content first, then the name │
        │        │                                                               │
        │        ├── PDF ──▶ pipeline.convert                                    │
        │        │             isolation.PageReader   worker process with limits │
        │        │             native.py + layout.py  text layer, order, tables  │
        │        │             forms.py, footnotes.py, properties.py             │
        │        │             ocr/                   Tesseract, EasyOCR         │
        │        │             structure.py           furniture, headings,       │
        │        │                                    paragraphs, title          │
        │        │                                                               │
        │        └── other ─▶ isolation.FileReader    worker process with limits │
        │                      readers/<format>_reader.py   exact text + anchors │
        │                      readers/_build.py      finish, figures, OCR of    │
        │                                             the pictures inside        │
        └─────────────────────────────────┬──────────────────────────────────────┘
                                          ▼
                               Document (model.py)
                                          │
        ┌─────────────────────────────────┼──────────────────────────────────────┐
        │ JUDGE                           ▼                                      │
        │   validators/   crosscheck.py   policy.decide   third.py (optional)    │
        └─────────────────────────────────┬──────────────────────────────────────┘
                                          ▼
        ┌─────────────────────────────────┼──────────────────────────────────────┐
        │ CUT                             ▼                                      │
        │   semantic/describe.py → semantic/rules.py → chunking/ → export/       │
        └─────────────────────────────────┬──────────────────────────────────────┘
                                          ▼
        ┌─────────────────────────────────┼──────────────────────────────────────┐
        │ INDEX        folder/: plan, run jobs, install, compare, write          │
        │              keyword.py: index/keyword.sqlite                          │
        │              semantic/stage.py (optional): issuer and parties          │
        └─────────────────────────────────┬──────────────────────────────────────┘
                                          ▼
                              FOLDER/.ragnaroq/, or --state-dir  (the only place written)
                                          │
              ┌───────────────────────────┼───────────────────────────┐
              ▼                           ▼                           ▼
      serve/search.py              serve/mcp.py                 status.py
      ragnaroq search              ragnaroq serve               ragnaroq status
      serve/index.py + embed.py    (stdio, read-only)
      (the vector index)

   MEASURE (beside all of it): evaluate.py, reference.py, chunkeval/, nameeval/, layouteval.py
```

### Processes and threads

`ragnaroq index` is one main process that plans, judges and writes, with helpers that it starts and stops itself. Nothing stays behind when it ends.

| What | How many | Why it is a process or a thread |
| --- | --- | --- |
| Main process | 1 | Plans the run, holds the folder's lock, and is the only writer of `.ragnaroq/` |
| Job threads | Up to `--jobs` (at most 4 by default) | One waits for each file being read |
| `FileReader` worker process | One a job | Reads files that are not PDFs under a time limit and a memory cap. It is replaced after 200 files, or when a file kills it |
| `PageReader` worker process | One for each PDF being read | Reads each page's text layer and draws the page, under the page limits |
| Tesseract | One program a page or image | It has its own time limit, `--ocr-timeout`, and runs with one thread |
| `Writer` process | One a job | Describes, cuts and writes a document, so that several are written at once. If it fails, the main process does the work itself |
| Model in the main process | At most one at a time | EasyOCR, the third reader and the image describer compute on every processor, so no other OCR runs beside one. The names model runs after the files are read |

Four jobs are up to 17 processes with some 70 threads. The number of jobs changes nothing that is written: `Config.jobs` is in no key and in no hash.

`ragnaroq serve` is one process that reads `.ragnaroq/` and answers over stdio. `ragnaroq search`, `ragnaroq status` and `ragnaroq review` are short single processes.

### What is stored where

| Place | Holds | Written by |
| --- | --- | --- |
| Your folder | Your files, and at its root an optional `ragnaroq.toml` and an optional `ragnaroq-review.toml` with [what a person decided](#what-a-person-decided) | You. RAGnaroq only reads them |
| `FOLDER/.ragnaroq/` | Everything RAGnaroq makes of the folder ([layout](#the-ragnaroq-folder)) | `ragnaroq index` |
| `DIR`, with `--state-dir DIR` | The same, in place of `FOLDER/.ragnaroq/`, for a folder that cannot be written to ([Commands](commands.md#an-index-outside-the-folder---state-dir)). Nothing is written in the folder then. Where this document says `.ragnaroq/`, it is `DIR` | `ragnaroq index --state-dir DIR` |
| `FOLDER/.ragnaroq/index/<key>/` | The vector index of one embedding model | `ragnaroq index --embed` |
| `TMPDIR` | A private `ragnaroq-*` folder for the file being worked on, removed when it is done | `ragnaroq index` |
| The Hugging Face cache, or a folder you name | The files of each optional model, pinned by revision and SHA-256 | Only an explicit `--…-download` option |

Folders in `.ragnaroq/` have mode `0700` and files `0600`.

## The graphs

Each graph names its trigger, its nodes in order, its inputs and outputs, and how it fails. The module that holds each node is in brackets.

### Graph A: the index run

**Trigger:** `ragnaroq index FOLDER [options]`, or `ragnaroq.folder.index()` from Python. **Input:** the folder, the options, the last `manifest.json`. **Output:** `.ragnaroq/`, a line for each file on stderr, the counts as JSON on stdout, an [exit code](#exit-codes).

```
ragnaroq index FOLDER [options]
     │
     ▼
 A1  check       POSIX? room for 20 open files? is FOLDER a folder?      ── no ───▶ exit 1, nothing written
 A2  settings    ragnaroq.toml: [index] [chunking] [names] [confirm]     ── wrong ▶ exit 1, nothing written
                 [reject]; ragnaroq-review.toml
 A3  lock        .ragnaroq/lock                                          ── held ─▶ exit 1
                 with --state-dir: is DIR new, or the index of this folder? ── no ▶ exit 1, nothing changed
 A4  engines     which OCR engines, third reader, describer and names model can run
 A5  manifest    load the last manifest.json (an older format is upgraded in place)
 A5b changed     say which settings are not those of the last manifest
 A6  plan        every file: skipped | read | judged | cut | moved | copied | reused
                 (--dry-run stops here)
 A7  jobs        up to --jobs files at once
                   read   ─▶ Graph B or C ─▶ Graph D ─▶ Graph E ─▶ a private temp folder
                   judged ─▶ the stored document.json ─▶ Graph D ─▶ Graph E
                   cut    ─▶ the stored document.json ─▶ Graph E
                   moved, copied, when the others are done
                          ─▶ the document.json stored for another path ─▶ as judged or cut
                   reused ─▶ nothing
                 the main thread installs each result as .ragnaroq/files/<file-id>/
 A8  names       with --semantic: Graph F, over the stored document.json files
 A9  compare     group the names, relabel the chunks, compare with the last manifest
 A10 write       chunks.jsonl and index/keyword.sqlite ─▶ changes.json ─▶ metadata.json,
                 chunking-plan.json, chunking-plan.md ─▶ manifest.json, last
 A11 sweep       remove the folders of files that are gone, and tmp/
 A12 embed       with --embed: Graph G
     │
     ▼
 exit 0 (every file ok) | 2 (written, something needs a person) | 1 (a file failed, or the run could not start)
```

**The plan (A6)** is one planner for a run and for `--dry-run` (`_Planner` in `folder/planner.py`). It asks these questions of each file, in this order, and the first that applies decides:

| Question | Action | Reason shown |
| --- | --- | --- |
| Hidden, left out by `--exclude`, empty, of a type it does not read, or over 100 MiB? | skipped | by reason: `hidden`, `excluded`, `empty`, `unsupported`, `over the size limit` |
| Not in the last manifest? | read | `new` |
| Did it fail last time without a content hash? | read | `it failed last time` |
| Content hash differs? | read | `its content changed` |
| [Reading key](#the-three-keys) differs? | read | `an option, an OCR engine or a reader changed` |
| `--fresh`? | read | `--fresh` |
| Stored output missing or damaged? | read | `its stored output is missing or damaged` |
| Of a page: is a [picture beside it](#the-pictures-of-a-page) not what it was when the page was read? | read | `a picture that it shows was added, changed or removed` |
| Failed for a passing reason, or [something was left unread](#when-something-was-left-unread)? | read | `it failed last time`, or `something in it was left unread last time` |
| [Judging key](#the-three-keys) differs, of a file that did not fail? | judged | `the trust rules or their settings changed` |
| [Chunking key](#the-three-keys) differs? | cut | `the chunking settings or rules changed` |
| None of these | reused | |

**Moves and copies.** A file that this table would have read is made from the reading of another path when its bytes are stored there, under the same reading key:

| The same bytes were or are | Action | Reason shown |
| --- | --- | --- |
| In the last manifest at a path that does not have them any more | moved | `its content was at another path` |
| At another path of the folder | copied | `its content is at another path too` |

The run puts the new path in the stored `document.json`, judges it again when the judging key differs, and makes the metadata and the chunks. Of several copies that are new, the first of the walk is read. The others wait until the walk is over and everything else is done, because only then is it known what is where; before its turn each is opened once more, and is read when its content is another one by then. When several files with the same bytes have moved, the first old path goes with the first new one, in the order of the walk.

The file is read after all, for the reason in the first table, when its reading could not be that of the other path. This is so with `--fresh`; when something was left unread and is due another try; when its name tells another format; when it is a Markdown file or a web page that may name pictures, in another folder, and its [record](#the-pictures-of-a-page) does not say that it finds the same ones there; when the page at the other path is read in this run, because its own pictures changed; when it is a web page whose title holds the other path, since the title and the default name of its page cannot be told apart then; when the other file failed; and when the stored output is missing or damaged.

A file that is judged is cut too, so it is in one count only. Two things make a run read a file that the plan would only judge or cut: its stored document cannot be used, or the new rules leave a line of a scan to the third reader, which reads only what two readers disagree on and so has not seen it.

**Failure handling.**

- A file that fails, fails alone: its entry gets `status: failed`, an `error` and a `rule`, the other files are read and written, and the run exits `1`.
- When the system has no process or memory left for a job, the run goes on with fewer jobs, says so, and gives the same result.
- Each file is made whole in a private temp folder and then moved into place by the main thread. `manifest.json` is written last. So a run that is killed leaves the last manifest and whole file folders, never half of one. The next run takes over the files that it finished ([interrupted runs](#backup-recovery-and-interrupted-runs)).
- A second run on the same folder stops at once with "Another ragnaroq index is already running on this folder; wait for it to finish."

### Graph B: reading a PDF

**Trigger:** node A7 for a PDF, or `ragnaroq convert FILE.pdf`. **Code:** `pipeline.convert`. **Input:** the bytes, `Config`, the engines. **Output:** a `Document`, not yet judged.

```
bytes of a PDF
   │
   ▼
 B1 preflight [pipeline._preflight, properties.py, forms.py]
      page count, page sizes, the file's own title, author and dates
      document flags: pdf.active-content, pdf.embedded-files, form.xfa
      too large, not a PDF, encrypted, cannot be parsed ───────────────▶ the file fails
   ▼
 B2 open the worker [isolation.PageReader]
      cannot open within the limits ───────────────────────────────────▶ the file fails
                                                   (budget.open-time, budget.open-memory: tried once more)
   ▼
 B3 each page, up to --jobs at once
      in the worker, under --page-timeout, --page-memory-mb and 200,000 characters:
        text layer and geometry [native.py]: lines, ruled tables, values typed into a form
        the order of the lines [layout.py]: columns, sidebars, blocks side by side, tables without rules
        raised digits [footnotes.py]
        the kind of the page: native | scanned | blank
        the drawing of the page: at --dpi, or at 300 for a scan under 150 dpi, at most 16 million pixels
      in the calling process [pipeline._read_image, ocr/]:
        scanned ─▶ the first engine gives the lines, each other engine adds a reading
        native  ─▶ the first engine checks the text layer: a reading is added to each line
                   much text outside the layer ─▶ the page becomes scanned (native.partial-text-layer)
      a page that breaks a limit fails alone, with the flag of the limit
   ▼
 B4 once more, one at a time: the pages that found no process or memory beside the others
   ▼
 B5 structure [structure.apply]
      furniture.mark: running headers, footers, page numbers ─▶ Line.excluded
      headings.mark:  which lines are headings, and their levels
      paragraphs, scripts, --exclude-script
      tables that go on over the end of a page, the title
   ▼
 Document  ─▶ Graph D
```

**Where each node runs.** Only B3's reading of the text layer and the drawing run in the worker, under the page limits. B1 and B5 run in the calling process and have no time limit of their own, and OCR has its own (`--ocr-timeout`). A PDF holds no `Figure`: the pictures inside PDFs are not taken out yet.

**What decides the kind of a page.** A page with at least `min_native_chars` (20) characters of text layer is `native`. A page with ink and no usable text layer is `scanned`. A page with neither is `blank`. A page that could not be read is `failed`, and carries a blocking flag.

**Failure handling.**

| What happened | Flag | What the next run does |
| --- | --- | --- |
| A page ran out of time | `budget.page-time` | Reads the file once more |
| A page used too much memory | `budget.page-memory` | Reads the file once more |
| A page has over 200,000 characters | `budget.page-glyphs` | Nothing: the limit is a setting |
| The parser broke on a page | `page.crashed`, `page.failed` | Nothing, until the file or a setting changes |
| The system killed the worker, or had no room for it | `reader.killed`, `reader.not-started` | Reads the file once more |
| A page beyond `max_pages` (1,000) | `budget.page-limit` | Nothing |
| OCR ran out of time, found no room, or failed | `ocr.timeout`, `ocr.no-room`, `ocr.reader-failed` | Reads the file once more |
| A scanned page and no OCR engine | `ocr.unavailable` (blocking) | Reads it when an engine is installed, because the key changes |
| A scanned page on which OCR found no line | `ocr.no-text` (blocking) | Nothing |
| The page is too large to draw at 100 dpi | `render.too-large` | Nothing |

[How it reads a PDF](how-it-works.md#how-it-reads-a-pdf) has every rule of the order, the headings and the running headers, and [PDFs you did not choose](how-it-works.md#pdfs-you-did-not-choose) the limits.

### Graph C: reading any other file

**Trigger:** node A7 for a file that is not a PDF, or `ragnaroq convert FILE`. **Code:** `readers.read_bytes`, in a worker process (`isolation.read_file`); from Python, `pipeline.convert` gives it the file. **Output:** a `Document` whose text is exact.

```
bytes and name
   │
   ▼
 C1 detect [readers.detect]
      %PDF- ─▶ Graph B
      a zip with [Content_Types].xml and a main part ─▶ docx | xlsx | pptx
      else the first bytes and the extension ─▶ json | xml | html | md | csv
      none ─▶ refused: format.unknown        over 100 MiB ─▶ refused: file.too-large
   ▼
 C2 guard, before any library opens the file
      zip: unpacked size (500 MiB) and entry count (10,000)      XML: entities or a DTD are refused
   ▼
 C3 read in the worker [isolation.FileReader ─▶ readers/<format>_reader.read]
      under --file-timeout (120 s) and --page-memory-mb
      every line is the file's own text, with its anchor
      Word, PowerPoint, Excel, HTML, Markdown: a raised number right after a word
      or a number is written in superscript digits, as in Graph B, and a lowered
      number beside a digit in subscript digits [footnotes.written]
      Word, PowerPoint: text in a font with codes of its own is read by the table of
      Symbol [symbols.py], or written as U+FFFD and flagged docx.symbol, pptx.symbol
      over --max-cells lines or cells: read up to the limit and flagged, never refused
   ▼
 C4 finish [readers/_build.finish, figures.py]
      save the pictures, describe each from its caption or alt text, read each by OCR
      (and by the image describer, with --describe-images)
   ▼
 Document  ─▶ Graph D
```

**Failure handling.** A file that cannot be read gets a `Document` with no page and one document flag that says why (`readers.refused_document`), and its entry is `failed`. The rules are `<format>.invalid`, `file.zip-invalid`, `file.zip-limits`, `xml.entities`, `xml.encoding`, `json.too-deep`, `xml.too-deep`, `file.timeout`, `file.memory`, `file.crashed`, and `reader.unavailable` when the library of the `formats` extra is missing. A file that ran out of time is tried once more by the next run, and one whose library was missing is tried by every run until the library is there.

[Files you did not choose](how-it-works.md#files-you-did-not-choose) has every guard.

### Graph D: judging

**Trigger:** the end of Graph B or C, and again whenever a stored document is judged under new rules. **Code:** `policy.decide`, the only place that sets a verdict. **Input:** a `Document` and a `Policy`. **Output:** the same document with a `status` and `flags` on every line, table and figure, and its `summary`.

```
Document
   │
   ▼
 D1 clear: each line's text := NFC of its raw text; old verdicts and flags go,
           except the flags that a reader of exact text set itself
   ▼
 D2 each table of a PDF: flagged, table.structure-unverified (and table.borderless)
    a table of any other file follows its lines
   ▼
 D3 each line, in reading order [policy.decide_line]
      excluded (furniture, or a script you excluded) ─▶ accepted, and never in a chunk
      validators.run: encoding and dates on every line; codes and lone bars on text read from an image
      member of a PDF table ─▶ flagged, table.member
      has another reader's reading?
         yes ─▶ crosscheck.compare with each: similar enough, and equal on every critical token?
                  no ─▶ flagged, crosscheck.disagreement
         no, exact text ─▶ nothing to check
         no, a form value ─▶ an empty box on a scan is flagged, form.empty-on-scan
         no, text layer ─▶ flagged, crosscheck.not-run          (unless --trust-native)
                           and native.text-implausible when the page does not read like words
         no, one OCR reading ─▶ flagged, ocr.single-reading     (unless Policy.accept_single_ocr_reading)
      an engine found the line in two columns ─▶ flagged, layout.merged-columns
      any blocking flag ─▶ blocked;  any flag ─▶ flagged;  none ─▶ accepted
   ▼
 D4 third reader, optional [third.read_disputed, policy._third_reader]
      a scanned line flagged only for a disagreement is read again as a crop;
      it is accepted only when the model's reading equals one engine's reading exactly
      and four checks pass; then D1 to D3 run again
   ▼
 D5 each figure: accepted when its description is the file's own, or every line read from it is accepted
   ▼
 D5b a person's decisions [policy._settle]: an entry of ragnaroq-review.toml that still fits its item
      settles it, whatever the rules say
   ▼
 D6 summary: pages, lines, accepted, flagged, blocked, excluded, tables, figures
```

**Critical tokens** are anything with a digit, and negations. Two readings that differ on one never agree, however alike they are.

**The file's status** follows from this (`policy.needs_review`): `ok` when nothing needs a person, `review` when a line, table or figure is not accepted or a flag says that something was not read. [How it decides](how-it-works.md#how-it-decides) has every rule with its measured effect.

### What a person decided

`ragnaroq-review.toml` holds what a person found on the page, by the SHA-256 of the file's content and the id of the item ([Commands](commands.md#ragnaroq-review)). `decisions.py` reads it, `folder/decided.py` finds it for a folder, and only `policy.decide` applies it, after the rules:

- **It adds, and never overwrites.** A line keeps `raw` and the readings of every engine. It gains a reading whose source is `person` and a `resolution` with the rule `person.read`, and a line that cannot be read is `excluded` as `person.unreadable`. A table, a picture or a note that a person closed is named by a flag of the document, `person.checked:p4-t1`, and a file that was marked as seen has the flag `person.seen`.
- **It is taken back as easily.** `decide` clears it first, as it clears every verdict, so the document without the entry is the one that the rules give, to the byte.
- **It never applies to something else.** The entry holds what was read. When none of the item's readings is that text now, the entry is not applied, and the run names its line in the file.
- **`review_reasons` leaves it out.** What a person settled does not count for the status of the file.

### Graph E: describing, cutting and exporting

**Trigger:** after Graph D for a file that was read or judged again, or node A7 `cut` for a stored `document.json`. **Code:** `pipeline.write` for one file, the `_write_…` functions of `folder/reading.py` in a run. **Input:** a judged `Document`, `chunk_chars`, the file's override. **Output:** `document.json`, `document.md`, `chunks.jsonl`, `metadata.json`, `mentions.json` and `images/`.

```
judged Document
   │
   ▼
 E1 describe [semantic/describe.py, shape.py, find.py]
      title, kind signals, dates, periods, amounts, references, terms, structure: every value with its lines
   ▼
 E2 choose [semantic/rules.py]
      kind:     spreadsheet | slides | data | faq | numbered | sectioned | prose
      strategy: single | question-answer | numbered-paragraphs | sections | table-rows | slides | records | sentences
      an override of ragnaroq.toml, or --strategy, wins and says so in the plan
   ▼
 E3 cut [chunking/strategies.py, pieces.py, sentences.py, tables.py, additions.py]
      units of the strategy ─▶ pieces of at most max_chars ─▶ definition and summary chunks added
   ▼
 E4 export [export/chunks.py, citing.py, markdown.py]
      each chunk: id, text, embedding_text, anchors, 33 flat metadata keys
      document.md for a language model to read
```

**How the kind is chosen** (`kind_of`): `.xlsx` and `.csv` are `spreadsheet`, `.pptx` is `slides`, `.json` and `.xml` are `data`. Else at least three question-and-answer pairs that make up 40% of the text are `faq`; at least three numbered paragraphs (or two with provisos or explanations) are `numbered`; headings two levels deep, or three headings over 3,000 characters, are `sectioned`; 60% of the text in tables is `spreadsheet`; anything else is `prose`.

**How the strategy follows:** a document under 1,500 characters whose largest table fits one chunk is `single`. Else `faq` gives `question-answer`, `numbered` gives `numbered-paragraphs`, `sectioned` gives `sections`, `spreadsheet` gives `table-rows`, `slides` gives `slides`, `data` gives `table-rows` when one table holds 95% of it and `records` otherwise, and `prose` gives `sentences`. [chunking.md](chunking.md#chunking-strategies) says what each keeps together.

**Failure handling.** Nothing here reads the file, so nothing here can leave text unread. A chunk that had to break a rule says so in its `rules`: `chunk.long-sentence`, `chunk.joined-word`, `chunk.anchors-truncated`.

### Graph F: the names pass

**Trigger:** node A8, only with `--semantic`. **Code:** `_name_files` in `folder/names.py`, `semantic/stage.py`, `semantic/places.py`, `namer.py`, `names.py`, `groups.py`. **Input:** each stored `document.json`, `[names]`, `[confirm]` and `[reject]`. **Output:** `issuer` and `parties` on the chunks, names and proposals in `metadata.json`, the model's answers in each file's `names.json`.

```
each file that is ok or review, from its stored document.json (never from the original)
   │
   ▼
 F1 places [semantic/places.py]     where a document names its issuer and parties: letterhead,
                                    "issued by", signature, "between … and …", definitions
   ▼
 F2 answer                          names.json holds one for this file's names key? ─▶ use it
                                    else ask the model, within --semantic-seconds a document
   ▼
 F3 back [semantic/names.py]        a name counts only when a rule backs it on an accepted line;
                                    else it is a proposal, which never reaches a chunk
                                    [confirm] and [reject] settle proposals by exact path
   ▼
 F4 group [semantic/groups.py]      spellings of one name are joined: case and punctuation, legal suffix,
                                    spelled-out acronym, your [names] table
   ▼
 F5 relabel                         issuer and parties are set on the chunks, without cutting again
```

The names key of a file is its content, its reading, the model and `NAMES_VERSION`. So the model is asked again only when one of them changes, and an edit of `[confirm]` or `[reject]` only backs the stored answer again.

**Failure handling.** The flags `names.timeout`, `names.failed`, `names.unreadable`, `names.budget` and `names.unquoted` only inform: they hold no file back. A file that the pass did not finish is taken up by the next run. A run without `--semantic` on a folder that has names takes them off the chunks, and `--dry-run` warns of that. [names.md](names.md) has the rules and the measured scores.

### Graph G: the search indexes

**The keyword index** is made by every index run, at node A10, beside the chunks.

```
chunks.jsonl ─▶ tokens of each embedding_text [chunkeval/bm25.py] ─▶ index/keyword.sqlite [keyword.py]
             which chunks say the same
                                                                     stamped with the SHA-256 of chunks.jsonl,
                                                                     the format, the tokens version, the
                                                                     Unicode version and a checksum
```

A search uses it only when every stamp fits. Otherwise it reads every chunk into memory and gives the same answer to the bit, more slowly: 8.5 seconds and 925 MiB against 0.7 seconds and 67 MiB over 50,000 chunks.

**The vector index** is made only by `ragnaroq index FOLDER --embed`, at node A12, after the manifest is written.

```
chunks.jsonl ─▶ which embedding_text has no vector yet? [serve/index.py]
             ─▶ embed those, in batches of 32, on the CPU [serve/embed.py]
             ─▶ write the new index whole, beside the old one
             ─▶ swap it in at once: .ragnaroq/index/<key>/{vectors.f32, rows.jsonl, index.json}
```

The key names the model, so two models never mix. An update embeds only new texts: a chunk whose id changed and whose `embedding_text` did not keeps its vector. It holds the folder's lock.

**Failure handling.** With `--embed`, a model whose files are missing, or an index that could not be made, makes the run exit `1`; the chunks and the manifest are already written and stay. A run killed during the swap leaves either the old index or none, never a mix. [serving.md](serving.md#the-vector-index) has the models and their sizes.

### Graph H: search and serve

**Trigger:** `ragnaroq search FOLDER QUERY`, the Python `search()`, or a tool call to `ragnaroq serve FOLDER`. **Input:** `.ragnaroq/` only. **Output:** chunks with their citations. Nothing is written.

```
query, k, filters, retriever
   │
   ▼
 H1 check        manifest.json there? ── no ─▶ "no .ragnaroq/manifest.json; run: ragnaroq index …", exit 1
                 the query is cut to 2,000 characters; k is 1 to 50
   ▼
 H2 filters      status (accepted and flagged unless you say otherwise), path, file_type, kind, issuer,
                 parties, references, terms, date_from, date_to                     [serve/filters.py]
   ▼
 H3 retriever    auto ─▶ hybrid where the folder has a vector index of the model and the model runs, else bm25
                 bm25   ─▶ keyword.sqlite, or every chunk from memory               [keyword.py, serve/folder.py]
                 vector ─▶ embed the query, compare with vectors.f32                [serve/index.py, embed.py]
                 hybrid ─▶ both, joined by reciprocal rank fusion with k = 20       [serve/fusion.py]
   ▼
 H4 fold         of the chunks with the same text and headings only the best stays
                 a hit, until there are k                                           [serve/search.py]
   ▼
 H5 result       each hit: id, text, cite, status, path, heading_path, kind, score, [serve/search.py]
                 its place in each retriever's ranking, and also_at, the other places
```

The server offers four tools: `search`, `list_documents`, `get_document` and `get_chunk` ([the tools](serving.md#the-tools)). Before each call it looks at `manifest.json`, so it serves a new run without a restart. It never downloads a model and never returns a blocked chunk from `get_chunk`.

**Failure handling.** `vector` or `hybrid`, asked for by name, exits `1` when it cannot run. `auto` falls back to BM25 and says on stderr which it chose and why.

### Graph I: measuring and the release gate

**Trigger:** `ragnaroq evaluate`, by hand or in a release. Nothing here changes an indexed folder.

```
 what is measured     command                                                    answer key
 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
 reading of scans     ragnaroq reference make X.pdf --out refs/                  the PDF's own text layer
                      ragnaroq evaluate refs/ --out results/
 exact formats        ragnaroq evaluate references/demo --out results/demo       *.expected.jsonl beside each file
 chunks               ragnaroq evaluate FOLDER --chunking QUESTIONS --out DIR    {"question", "path", "answer"}
 retrievers           … --chunking QUESTIONS --retriever bm25 --retriever vector --retriever hybrid
 names                ragnaroq evaluate FOLDER --names LABELS --out DIR          hand-written labels
 layout of PDF pages  ragnaroq evaluate --layout SET --out DIR                   labelled pages
```

The release gate is a rule of procedure, not a command:

```
 I1 tune       change the rules, scoring only the tuning sets
 I2 freeze     commit; from here no rule changes
 I3 gate       score the held-out set once, with the frozen commit
 I4 publish    the report goes into references/results/ with the commit it was made on, pass or miss
 I5 after      a rule changed after the gate is not scored on that set again: the set judged once
```

A held-out set that has been opened, by a person, a script or a search, is development data from then on, and no score on it may be called held-out. [evaluating.md](evaluating.md) explains every method, and [measuring.md](measuring.md) has the published numbers.

### Graph J: checks and release

**Trigger:** a pull request, a push to `main`, a published GitHub release, or Monday morning. **Code:** `.github/workflows/checks.yml`, `release.yml` and `audit.yml`.

```
 pull request, or push to main                         a GitHub release is published
        │                                                        │
        ▼                                                        ▼
 job test  (Ubuntu, Python 3.12, 3.13 and 3.14;        the tag equals "v" + the version of pyproject.toml?
            macOS, Python 3.12 and 3.14)                 ── no ─▶ stop
   install Tesseract with English and Hindi                     ▼
   pip install -e ".[test,serve]" numpy                 the same install, ruff and tests as jobs test and timing,
   ruff check .                                         on Ubuntu with Python 3.12
   every test but the timing ones, on 4 workers                 │
   (Ubuntu, 3.14: and fails below 94% coverage)                 ▼
 job timing  (Ubuntu, Python 3.12)                      python -m build, twine check dist/*
   the tests that measure time, one after another               │
 job easyocr  (Ubuntu, Python 3.12)                             │
   CPU PyTorch, EasyOCR, its English models                     ▼
   python -m pytest -q -k easyocr                       publish to PyPI by trusted publishing
   ragnaroq engines                                     (environment "pypi"; no token is stored)
```

On a push to `main`, a first job, `already`, asks whether the commit is the merge of a pull request whose last run passed on the same files (`.github/scripts/already-tested.sh`). If so, the three jobs are skipped. A direct push, a squash, or a merge of a branch that did not hold all of `main` is tested in full.

Every Monday, and on a pull request that changes `pyproject.toml`, the workflow `audit.yml` looks up the known security faults of the libraries, in the lowest and the newest versions that `pyproject.toml` allows ([Development](development.md#known-security-faults-of-the-libraries)).

## Definitions

### The document model

`model.py` is the contract between the readers and everything after them. `ragnaroq schema` prints it as a JSON schema, and `schemas/document.schema.json` holds the same; a test keeps the two in step.

| Object | Fields that matter | Meaning |
| --- | --- | --- |
| `Document` | `schema_version`, `source`, `engine`, `created_at`, `title`, `pages`, `flags`, `summary` | One file as read and judged |
| `Source` | `sha256`, `bytes`, `filename`, `pages`, `format`, `properties` | The file itself, and what it says about itself |
| `Engine` | `name`, `version`, `policy_version`, `config_sha256`, `components` | What read it: every library, engine and data file with its version |
| `Page` | `number`, `width`, `height`, `rotation`, `kind`, `name`, `lines`, `tables`, `figures`, `flags`, `metrics` | A page, sheet, slide or body. `kind` is `native`, `scanned`, `blank`, `failed`, `sheet`, `slide` or `body` |
| `Line` | `id`, `page`, `order`, `box`, `anchor`, `raw`, `text`, `source`, `readings`, `role`, `level`, `paragraph`, `table_id`, `status`, `flags`, `resolution`, `excluded` | One line of text. `raw` is exactly what the reader returned, and `text` its NFC form |
| `Reading` | `source`, `text`, `confidence`, `columns` | What another reader made of the same line |
| `Resolution` | `rule`, `agreed`, `text_from` | Which readings agreed when the third reader settled a line |
| `Table` | `id`, `page`, `rows`, `columns`, `cells`, `borderless`, `continues`, `status`, `flags` | A table and its cells |
| `Figure` | `id`, `anchor`, `path`, `description`, `description_source`, `model_description`, `ocr_lines`, `status`, `flags` | An image, what describes it and what OCR read in it |
| `Flag` | `rule`, `severity`, `message` | Why something is not accepted. `severity` is `review` or `blocking` |

`Line.source` is `native` for a PDF's text layer, `ocr:<engine>` for a reading of a picture, `pdf-form` for a value typed into a form, and the format's name (`docx`, `xlsx`, `pptx`, `html`, `md`, `json`, `xml`, `csv`) for exact text. A reading's `source` can also be `person`. `Line.excluded` says why a line is in no chunk: `furniture:header`, `furniture:footer`, `furniture:page-number`, `script:<names>`, or `person.unreadable` when a person could not read it.

### Anchors

An anchor is where a line stands in its file, in the form its format has ([Formats and anchors](output.md#formats-and-anchors)).

| Format | Anchor | Citation |
| --- | --- | --- |
| PDF | page and box, in PDF points | `p. 3` |
| Word | paragraph, table cell or footnote | `¶18` |
| Excel | sheet and cell, or a range for a merged cell | `Rates!C7` |
| PowerPoint | slide, shape, notes | `slide 4, Title 1` |
| HTML | path of the element | `/html/body/table/tr[1]/td[2]` |
| Markdown | line range | `lines 40–42` |
| JSON | JSON pointer | `/deductions/0/section` |
| XML | path of the element | `/notice/section[2]/para[1]` |
| CSV | row and column | `row 12, Amount` |

### Statuses

| Of | Value | Meaning | Reaches search? |
| --- | --- | --- | --- |
| A line, table, figure or chunk | `accepted` | It passed every rule | Yes |
| | `flagged` | A rule says a person should compare it with the source | Yes, unless you filter on `status` |
| | `blocked` | It may not be used: something was not read | Only with `status=all` or `status=blocked` |
| A file | `ok` | Nothing in it needs a person | |
| | `review` | It was written, and something in it needs a person | |
| | `failed` | It could not be processed; its entry has the `error` and the `rule` | |
| | `skipped` | It was not tried; its entry says why | |

Read `accepted` as "passed every rule", with the measured error rates as a guide: the rules are measured on reference sets, not on your paper.

### Flags by family

A flag's `rule` is `family.name`. The family says which stage raised it and so where to look.

| Family | Raised by | Examples |
| --- | --- | --- |
| `crosscheck.` | Graph D, comparing readings | `crosscheck.disagreement`, `crosscheck.not-run`, `crosscheck.third-reader.no-match` |
| `ocr.` | Graph B and C, the engines | `ocr.unavailable`, `ocr.no-text`, `ocr.single-reading`, `ocr.timeout`, `ocr.no-room`, `ocr.reader-failed` |
| `native.` | Graph B and D, the text layer | `native.image-backed`, `native.partial-text-layer`, `native.text-implausible` |
| `date.`, `code.`, `glyph.`, `encoding.` | `validators/` | `date.day-out-of-range`, `code.confusable`, `glyph.lone-bar`, `encoding.mismatch` |
| `table.`, `layout.`, `text.` | Graph B and D, structure | `table.structure-unverified`, `table.borderless`, `table.member`, `layout.merged-columns`, `text.superscript` |
| `form.` | `forms.py` | `form.shown-otherwise`, `form.empty-on-scan`, `form.inside-line`, `form.xfa` |
| `pdf.` | Preflight and structure | `pdf.active-content`, `pdf.embedded-files`, `pdf.form-fields`, `pdf.headers-footers`, `pdf.page-count-mismatch` |
| `budget.`, `page.`, `reader.`, `render.` | `isolation.py`, the limits | `budget.page-time`, `budget.page-memory`, `page.crashed`, `reader.killed`, `render.reduced` |
| `file.`, `format.` | `readers/`, the whole file | `file.timeout`, `file.too-large`, `file.zip-limits`, `format.unknown` |
| `docx.`, `xlsx.`, `pptx.`, `html.`, `md.`, `json.`, `xml.`, `csv.` | The reader of that format | `docx.tracked-changes`, `docx.symbol`, `pptx.symbol`, `xlsx.hidden`, `html.hidden`, `csv.line-limit` |
| `image.`, `chart.` | `figures.py` | `image.no-description`, `image.ocr-unverified`, `image.remote-not-fetched`, `chart.not-read` |
| `chunk.` | Graph E | `chunk.long-sentence`, `chunk.joined-word`, `chunk.anchors-truncated` |
| `names.` | Graph F | `names.timeout`, `names.budget`, `names.unquoted` |
| `third-reader.` | Graph D, the optional model | `third-reader.budget`, `third-reader.unread` |
| `person.` | Graph D, [`ragnaroq-review.toml`](#what-a-person-decided) | `person.unreadable`, `person.seen`, `person.checked:p4-t1` |

Each flag's `message` says in a sentence what is wrong. `ragnaroq status FOLDER` counts the rules that hold each file back, and `ragnaroq review FOLDER` lists each item with its messages.

### Settings

Everything that changes the output is a field of `Config` or of `Policy` (`config.py`). The command line sets them; a Python caller passes them. For `ragnaroq index` the table `[index]` of the folder's `ragnaroq.toml` gives the options that the command line leaves out, and patterns of `--exclude` beside those of the command line ([Commands](commands.md#settings-that-stay-index)). The manifest records those of the last run (`folder/settings.py`), by the name of the option or, for a field without one, by the name of the field.

| Field | Default | Option | What it does |
| --- | --- | --- | --- |
| `languages` | `("eng",)` | `--lang eng+hin` | The languages OCR reads |
| `dpi` | 200 | `--dpi` | The resolution a page is drawn at for OCR |
| `low_res_source_dpi`, `low_res_render_dpi` | 150, 300 | | A scan under the first is drawn at the second |
| `max_render_pixels`, `min_render_dpi` | 16,000,000, 100 | | The largest drawing, and the lowest resolution it may be reduced to |
| `max_bytes` | 100 MiB | | A larger file is skipped or refused |
| `max_pages` | 1,000 | | Pages beyond it are not read |
| `min_native_chars` | 20 | | The least text layer that makes a page `native` |
| `native_crosscheck_engines` | 1 | | How many engines check a page with a text layer |
| `exclude_scripts` | none | `--exclude-script Deva` | Lines only in these scripts stay in `document.json` and leave the chunks |
| `exclude` | none | `--exclude 'drafts/'` (`index` only) | The files that these patterns match are not read |
| `drop_furniture` | on | `--keep-furniture` turns it off | Headers, footers and page numbers of PDFs leave the chunks |
| `chunk_chars` | 1,200 | `--chunk-chars` (200 to 4,000) | The longest chunk |
| `isolate_pages` | on | `--no-isolation` (`convert` only) | Reading in a worker with limits |
| `page_timeout_seconds` | 60 | `--page-timeout` | The time one PDF page may take |
| `page_memory_mb` | 2,048 | `--page-memory-mb` | The memory one page or file may use |
| `max_page_chars` | 200,000 | | The most characters read from one PDF page |
| `file_timeout_seconds` | 120 | `--file-timeout` | The time one file that is not a PDF may take |
| `ocr_timeout_seconds` | 120 | `--ocr-timeout` | The time Tesseract may take for one page or image |
| `max_depth`, `max_cells` | 200, 200,000 | `--max-cells` | Nesting of JSON and XML; cells or lines read from one file |
| `max_unzipped_bytes`, `max_zip_entries` | 500 MiB, 10,000 | | Limits of Word, Excel and PowerPoint files |
| `max_image_bytes`, `max_figure_ocr_lines` | 20 MiB, 20,000 | | Limits of the pictures inside a file |
| `jobs` | 0, which means what suits the machine, up to 4 | `--jobs N` | Files and pages read at once |
| `Policy.min_similarity` | 0.90 | `--min-similarity` (`evaluate` only) | How alike two readings must be |
| `Policy.same_letters` | off | `--same-letters` | Two readings must also have the same letters and digits |
| `Policy.accept_native_without_crosscheck` | off | `--trust-native` | Accept a clean text-layer line that no OCR has read |
| `Policy.accept_single_ocr_reading` | off | | Accept scanned text read by one engine |
| `Policy.third_reader_letter_ratio`, `third_reader_neighbour_words` | 1.15, 4 | | The checks of the third reader |
| `ThirdReaderSettings` | `dpi` 300, `line_seconds` 120 | `--third-reader-budget` | How disputed lines are cropped and read |
| `NamesSettings.seconds`, `budget_seconds` | 31, none | `--semantic-seconds`, `--semantic-budget` | The time of the names model |

**Keep the options of a folder the same from run to run.** A changed option that is part of a reading key reads the files of its formats again. One of the trust rules, such as `--trust-native`, only judges them again. Put the command line in one script under version control, and use that script for the run and for `--dry-run`.

### The three keys

Each file has three keys in its manifest entry. They are what makes a run incremental.

| Key | Entry field | Made of | When it changes |
| --- | --- | --- | --- |
| Reading key | `settings` | The format; the library that reads it, with its version; `READING_VERSIONS[format]`; the settings that change what is read from that format; for a format with pictures, each OCR engine with its version and language data; for a PDF, the third reader | The file is read again, OCR included |
| Judging key | `judging` | `RULE_VERSIONS` for the kinds of text that the format may hold, and the settings of those rules; after a `+`, what `ragnaroq-review.toml` decides on this content | The file is judged again from its stored `document.json`, and cut. Nothing is read |
| Chunking key | `chunking` | `chunk_chars`, the file's override, `CHUNKING_VERSION` | The file is cut again from its stored `document.json`. Nothing is read |

A document that is judged again is what a fresh reading would give, but for `created_at`: `policy.decide` clears every earlier verdict and works from the stored readings.

The reading of a Markdown file or a web page depends on one thing more, which is in no key: [the pictures beside it](#the-pictures-of-a-page).

Which setting of `Config` enters a reading key is decided by the lists above `_settings` in `folder/keys.py`:

| List | Settings | In the reading key of |
| --- | --- | --- |
| `_OF_PDFS` | `dpi`, `max_pages`, `min_native_chars`, `blank_dark_fraction`, `native_crosscheck_engines`, `low_res_source_dpi`, `low_res_render_dpi`, `min_render_dpi`, `drop_furniture`, `max_page_chars`, `page_timeout_seconds`, `page_memory_mb` | PDFs |
| `_OF_OTHER_FILES` | `max_depth`, `max_cells`, `max_unzipped_bytes`, `max_zip_entries`, `max_image_bytes`, `max_figure_ocr_lines` | Every format but PDF |
| `_OF_IMAGES` | `languages`, `max_render_pixels` | Every format that can hold pictures: all but CSV, JSON and XML |
| `_IN_NO_KEY` | `chunk_chars`, `file_timeout_seconds`, `ocr_timeout_seconds`, `exclude`, `isolate_pages`, `jobs`, `names`, `policy`, `third_reader` | No reading key |
| None of them | Any other field, and any field added later | Every format: every file is read again when it changes |

The settings of the trust rules are the fields of `Policy`, and `_JUDGES` there says which kind of text each belongs to:

| Kind | Settings | In the judging key of |
| --- | --- | --- |
| `text layer` | `accept_native_without_crosscheck` | PDFs |
| `image` | `min_similarity`, `same_letters`, `accept_single_ocr_reading` | Every format that can hold pictures, when an engine runs |
| `third reader` | `third_reader_letter_ratio`, `third_reader_neighbour_words` | PDFs, with `--third-reader` |
| `exact` | | Every format but PDF |
| None of them | Any field of `Policy` added later | Every format: every file is judged again when it changes |

The last row of each table is a trap for the person who adds a setting: a new field of `Config` that is in none of the lists makes every file be read again, even at its default, and a new field of `Policy` makes every file be judged again.

Up to 0.7.2 the reading key held the rules too. Their versions of 0.7 and their defaults stay in it for good (`_FIRST_RULES`), so the keys of an index of 0.7.2 still hold. An entry whose judging key is that of these rules, and on which a person decided nothing, has no `judging`, as in 0.7.2. An index that 0.7.2 made with `--trust-native` or `--same-letters`, and that a run with the same switch upgrades, is judged once and not read. Without the switch those files are read again, once.

### Versions

A version constant is raised by the change that it describes, in the same commit. This table says where each lives and what raising it does to an indexed folder.

| Constant | Where | Value in 0.7.7 | Raising it |
| --- | --- | --- | --- |
| `__version__`, and `version` of `pyproject.toml` | `__init__.py` | `0.7.7` | Names the release. It is stamped in `document.json` and in the manifest, and is in no key |
| `SCHEMA_VERSION` | `model.py` | `0.7.0` | The format of `document.json`. A stored older document still loads, and is restamped |
| `READING_VERSIONS` | `readers/__init__.py` | docx, html, md, pptx `4`; pdf, xlsx `3`; json, xml `2`; csv `1` | Every file of that format is read again, once |
| `RULE_VERSIONS` | `config.py` | `text layer`, `image`, `third reader`, `exact`: all `0.7` | Every file whose judging key holds that kind is judged again from its stored `document.json`, and none is read: `text layer` is in the key of PDFs, `exact` of every other format, `image` of every format with pictures when an engine runs, `third reader` of PDFs with the third reader |
| `Policy.version` | `config.py` | `0.7` | The stamp of the trust rules in `document.json` (`engine.policy_version`). Raise it together with `RULE_VERSIONS` |
| `CHUNKING_VERSION` | `semantic/rules.py` | `4` | Every file is cut again from its stored `document.json` |
| `CHUNK_VERSION` | `export/chunks.py` | `0.4.2` | The stamp of the form of a chunk (`schema_version` in its metadata). It is in no key: raise `CHUNKING_VERSION` with it when the cut changes too |
| `METADATA_VERSION` | `semantic/model.py` | `0.4.2` | The stamp of the form of `metadata.json`. It is in no key either |
| `MANIFEST_VERSION`, `READABLE_MANIFESTS` | `folder/state.py` | `0.4.2`; reads `0.3.0` to `0.4.2` | The form of the manifest. An older one in the list is upgraded in place; one that is not in the list stops the run |
| `NAMES_VERSION` | `semantic/stage.py` | `1` | The names model is asked again about every file |
| `BACKING_VERSION` | `semantic/stage.py` | `2` | Every name is backed again from the stored answer. The model is not asked |
| `FORMAT` of the keyword index | `keyword.py` | `2` | The keyword index is made again by the next run |
| `TOKENS_VERSION` | `chunkeval/bm25.py` | `2` | The same: the words of a text are cut in another way |
| `INDEX_VERSION` of the vector index | `serve/index.py` | `1` | The vector index is made again by the next `--embed` |

A check in `validators.DEFAULT` judges every kind of text, so a change to it raises all four parts of `RULE_VERSIONS`, and every file of every format is judged again. A check in `validators.READING` judges only text read from an image, so it raises `image` alone.

### The pictures of a page

A Markdown file or a web page names pictures that are files of their own, and they are read with it: saved, and read by OCR where an engine runs. They can change while the page's bytes stay the same, so its entry records what they were.

- **The record.** The reader notes each picture as it loads it (`Images.states` in `readers/_images.py`): the path from the page's folder, and the SHA-256 of the bytes that it read or the rule that says why it read none, such as `image.not-found`. For a picture that was too large, or that had no room beside the others of its page (`max_image_bytes`, `max_unzipped_bytes`), it notes the size. So the record is of what was read, also when a picture changes while the run works. It is `files/<file-id>/pictures.json`, and its SHA-256 is `pictures` in the page's entry: the manifest, which every search loads, holds one digest however many pictures there are.
- **The comparison.** The planner looks at the same paths again, by the same rules (`Pictures` in `folder/files.py`), so a picture that is still missing, or still too large, is no change. Each picture is opened once in a run, however many pages show it. Nothing is parsed: the page's bytes are the same, so it names the same pictures.
- **What is not in it.** A picture on another site, one in the page itself (`data:`), and one whose path leads above the page's folder: what comes of them depends on the page's bytes alone. A page that names no other picture has no record, and its entry has no key `pictures`.
- **A page without a record that shows pictures** was read by 0.7.3 or older. Nothing tells what its pictures were, so it is reused, and gets its record when something else has it read. A page that failed has no record either.
- **A page that moved, or is a copy**, takes the reading of another path when the pictures of that record are in its own folder too, and the record with it. Without a record it has to be in the same folder.
- **After a change** the page is read as a new one would be: the earlier reading is not kept for what the new one has less of, and its tries are counted from the start ([When something was left unread](#when-something-was-left-unread)). `changes.json` lists the page only when its status or its chunks say something else.

### The `.ragnaroq/` folder

```
FOLDER/.ragnaroq/
  manifest.json            every file: its hash, its keys, its status, its chunk ids. Written last
  changes.json             what the last run added, changed, removed and moved
  chunks.jsonl             every chunk of the folder, one a line
  metadata.json            the folder: a catalogue, a glossary, links between documents, names, proposals
  chunking-plan.json       the kind and the strategy of every file, with the reason
  chunking-plan.md         the same, to read
  lock                     held by a run, and by an update of the vector index
  folder.json              with --state-dir only: the path of the folder that this is the index of
  files/<file-id>/
    document.json          the full record: every line, box, reading and flag
    document.md            for a language model to read
    chunks.jsonl           the chunks of this file
    metadata.json          what the document is and says, every value with its lines
    mentions.json          what the finders found, for the folder's links
    entry.json             the file's manifest entry, as installed
    images/                the pictures saved from the file
    pictures.json          of a page that names pictures beside it: what each was when the page was read
    names.json             the names model's answers, kept from run to run
  index/
    keyword.sqlite         the keyword index
    <key>/                 one vector index for each embedding model
      vectors.f32  rows.jsonl  index.json
  tmp/                     only during a run
```

`<file-id>` is a UUID made from the file's path, so it is the same on every machine and in every run. [The `.ragnaroq/` folder](output.md#the-ragnaroq-folder) describes every file.

### The manifest entry

`manifest.json` holds its format, the version of RAGnaroq that wrote it, `settings` (those of the run, see [Settings](#settings)), `chunks_sha256` (the SHA-256 of the `chunks.jsonl` that belongs to it) and one `FileEntry` for each file.

| Field | Meaning |
| --- | --- |
| `path`, `file_id` | The path from the folder's root, and the UUID made from it |
| `sha256`, `bytes` | The content the entry was made from |
| `format`, `reader` | What it was read as, and by which library and version |
| `settings` | The reading key |
| `judging` | The judging key. Left out under the trust rules of 0.7 with their defaults, when nobody decided on the file |
| `chunking`, `strategy` | The chunking key, and the strategy that cut it |
| `pictures` | The SHA-256 of the page's `pictures.json` ([The pictures of a page](#the-pictures-of-a-page)). Left out for a file that names no picture beside it |
| `status` | `ok`, `review`, `failed` or `skipped` |
| `counts` | The document's summary (its pages, and its lines by verdict) and the number of its chunks |
| `chunk_ids` | The ids of its chunks, in order |
| `error`, `rule` | For a failed file: the message, and the rule that names the cause |
| `skipped` | For a skipped file: why |
| `attempts`, `limit`, `retry`, `ocr_limit` | What was left unread, how often it was tried, and under which limits ([below](#when-something-was-left-unread)) |
| `names`, `labels` | What the names on its chunks were made from |
| `duplicate_of` | Of a file with the same bytes and format as another: the path of the first of them. The first keeps its place as long as it is there. Left out for that one and for every file without a copy, and not in `entry.json` |

### `changes.json`

What the last run did to the chunks, for a vector database or any other store that follows the folder.

| Field | Meaning |
| --- | --- |
| `run` | The number of the run: one more than the last. For people and logs |
| `before`, `after` | The SHA-256 of `chunks.jsonl` as the last run left it, which the lists start from, and as this run left it. `before` is `""` when it is not known: on a `reset`, and in the first run after one of 0.7.2 or older |
| `added`, `changed`, `removed` | Ids of files |
| `chunks_added` | Ids that are new: embed and insert them |
| `chunks_changed` | Ids that were there before, of the files in `changed`, and of chunks whose names differ: update them, and embed again only when `embedding_text` differs |
| `chunks_removed` | Ids that are gone: delete them |
| `moved` | The files whose content was at another path in the last run and is not there any more: `from`, `to`, and `chunks`, a pair of the old id and the new one for each chunk whose `text`, `embedding_text` and `anchors` stayed the same. These ids are in the lists above as well, so a store may leave `moved` aside; one that uses it [keeps the vectors](vector-databases.md#keeping-the-vectors-of-a-file-that-moved). A chunk that names its file in `embedding_text`, such as a table with no title, has no pair |
| `reset` | `true` when there was no usable last run to compare with. Then drop every chunk whose id is not in `chunks.jsonl` |

Each run overwrites `changes.json`. A store that missed a run cannot catch up from the next one, but it can see that it missed one: `before` is then not the `after` that it took last. See [the procedure](#keeping-a-vector-database-in-step).

`before` comes from the last manifest, so it is right after a killed run too, which may have left other chunks in place. The number is kept in `changes.json` alone: a run that changes nothing leaves `manifest.json` as it was, to the byte, and a killed run that had written its lists has used up its number.

### The chunk record

One JSON object a line of `chunks.jsonl`.

| Key | Meaning |
| --- | --- |
| `id` | A UUID made from the path, the content hash and the ids of its lines. It is stable while those are |
| `text` | What to show and cite |
| `embedding_text` | What to embed and to search by keyword: `text` with the heading path and the like before it |
| `anchors` | Where each of its lines stands in the file |
| `metadata` | 33 flat keys, for filters and payloads |

The metadata keys are `schema_version`, `file_id`, `path`, `file_type`, `file_sha256`, `kind`, `status`, `rules`, `sources`, `cite`, `part`, `part_index`, `page_first`, `page_last`, `heading`, `title`, `chars`, `anchors_json`, `image_path`, `strategy`, `parent_id`, `parent_cite`, `heading_path`, `dates`, `date_first`, `date_last`, `periods`, `references`, `terms`, `scripts`, `part_of`, `issuer` and `parties`. A list holds `[""]` when it is empty, so that a store which cannot hold an empty list still loads it, and at most 50 values. `kind` is `text`, `table`, `image`, `definition` or `summary`. [output.md](output.md#the-files-of-a-document) explains each key.

### Exit codes

| Code | Meaning | What to do |
| --- | --- | --- |
| `0` | Everything was accepted by rule; for `index`, every file is `ok` | Nothing |
| `2` | The files were written, and something needs a person. Also: the command line was wrong, and then nothing is on stdout | `ragnaroq review FOLDER`; for a usage error, read stderr |
| `1` | A file could not be processed, or the run could not start, or `--embed` could not make its index | Read stderr; `ragnaroq status FOLDER` lists each failed file with its error |
| `3` | `evaluate` only: more critical errors were let through than `--max-critical-false-accepts` allows | Treat as a failed gate |
| `130` | `serve` only: Ctrl-C | Nothing |

[Exit codes](commands.md#exit-codes) has the table for each command.

### Glossary

| Word | Meaning |
| --- | --- |
| Anchor | Where a line stands in its file |
| Critical token | Anything with a digit, or a negation. Two readings must be equal on every one |
| Cross-check | Comparing the text layer, or one engine's reading, with another reader's |
| Exact text | Text that a file holds itself, as every format but PDF does. It needs no second reader |
| Furniture | Running headers, footers and page numbers of a PDF |
| Held-out set | Labelled data that nobody and nothing opens until a release is judged on it, once |
| Native | Of a PDF page: it has a text layer. Of a line: it comes from that layer |
| Proposal | A name that the text gives and no rule backs. It is listed for a person and reaches no chunk |
| Reading | What one reader made of one line |
| Scan | A PDF page that is a picture, with no usable text layer |
| Third reader | An optional local model that reads a disputed scanned line again as a crop |
| Tuning set | Labelled data that the rules may be made on |

## Operating procedures

Each procedure says when to use it, what to type, and what each outcome means. `FOLDER` stands for the folder you index.

### Install and verify a host

Use it once for each machine or container image.

1. Check the platform. `ragnaroq index` needs Linux or macOS. Python must be 3.12 or newer. Plan for 4 CPUs, and 2 GB of memory for each job you allow.
2. Install into an environment of its own:

   ```bash
   python3 -m venv .venv && . .venv/bin/activate
   pip install "ragnaroq[formats,serve]"
   ```

   Without `formats`, Word, Excel, PowerPoint, HTML and Markdown files are listed as `failed`, with a message that names the extra.
3. Install Tesseract with the languages of your documents:

   ```bash
   sudo apt-get install -y tesseract-ocr tesseract-ocr-hin     # Debian and Ubuntu
   brew install tesseract tesseract-lang                       # macOS
   ```

4. Verify:

   ```bash
   ragnaroq --version
   ragnaroq engines
   ```

   `ragnaroq engines` prints one line for each OCR engine that can run, and nothing when there is none. With none, every text-layer line of a PDF is flagged `crosscheck.not-run` and every scan is blocked with `ocr.unavailable`, so a folder that holds a PDF exits `2` on every run.
5. Pin what you installed (`pip freeze`), and record the version of Tesseract. The versions of the reading libraries, of the engines and of their language data are part of the reading keys: a host with other versions reads the files of that format again.

### First index of a folder

1. See what the run would do. It reads every file to compare its content, runs no OCR and writes nothing:

   ```bash
   ragnaroq index FOLDER --dry-run
   ```

2. Check the count of `skipped` files and their reasons. A type that is `unsupported` will never be in the search. Leave out what should not be, with `--exclude` or `exclude` in the `[index]` table of `ragnaroq.toml` ([Commands](commands.md#files-left-out---exclude)). For a folder that cannot be written to, add `--state-dir DIR` to this and every later command.
3. Run it, with the options you mean to keep:

   ```bash
   ragnaroq index FOLDER
   ```

4. Read the outcome by its exit code ([the routine run](#the-routine-run) has the table).
5. Look at the state:

   ```bash
   ragnaroq status FOLDER
   ```

6. Try a search that you know the answer to:

   ```bash
   ragnaroq search FOLDER "words of a passage you know"
   ```

How long it takes: on 4 CPUs, a 60-page PDF with a text layer took about a minute, a 20-page scan about 20 seconds, and 200 Office, HTML and Markdown files about 12 seconds ([measuring.md](measuring.md)).

### The routine run

Use it after the folder changes: from cron, from a CI job, or by hand. Only one run can work on a folder at a time, and a second one stops with exit `1`.

```bash
ragnaroq index FOLDER --quiet > last-run.json 2> last-run.err
echo $?
```

| Exit | State of `.ragnaroq/` | Do |
| --- | --- | --- |
| `0` | New and whole; every file `ok` | Apply `changes.json` to your stores |
| `2` with JSON on stdout | New and whole; some files `review` | Apply `changes.json`. Then `ragnaroq review FOLDER` for the list a person should look at |
| `2` with nothing on stdout | Untouched | The command line was wrong: read stderr and fix the script |
| `1` with JSON on stdout | New and whole, for every file but those that failed | Apply `changes.json`. Then `ragnaroq status FOLDER` for each failed file and its error |
| `1` with nothing on stdout | As the last good run left it | The run did not start, or was stopped: read stderr. Typical causes are a mistake in `ragnaroq.toml` or `ragnaroq-review.toml`, another run on the folder, missing model files, or too few open files |

`--quiet` names only what went wrong on stderr. The JSON on stdout is the same with every option:

```
{"files": {"ok": 23, "review": 25, "failed": 0, "skipped": 0},
 "changes": {"added": 48, "changed": 0, "removed": 0, "moved": 0, "chunks_added": 899, "chunks_changed": 0, "chunks_removed": 0},
 "out": "my-folder/.ragnaroq"}
```

A file that is `review` is still searched: its flagged chunks are found, each marked with its status, and only blocked chunks are held back. So exit `2` is a normal state for a folder with scans or tables that nobody has looked at. Decide once whether your alerts treat it as a warning or as nothing, or [settle what is open](#settling-what-is-open): then `2` means that something is new.

### Change control with `--dry-run`

Use it before any change that could read files again: a new option, a new version of RAGnaroq, of Tesseract or of a reading library, a new language data file, an edit of `ragnaroq.toml`.

1. Make the change on the host.
2. Run the planned command with `--dry-run` added, and with the same options otherwise. Its first lines name each setting that is not what it was in the last run:

   ```bash
   ragnaroq index FOLDER --dry-run
   ```

3. Read the last two lines. The first counts what would be read, judged again, cut again, moved, copied, reused, skipped and removed. The JSON `why` counts each reason.
4. Judge the cost. `read` costs reading time, with OCR for PDFs. `judged`, `cut`, `moved` and `copied` cost seconds. Each can list chunks in `changes.json` that your vector database must then take: of a file that is judged, only when its status or something in its chunks is not what it was.
5. If the count is not what you expected, find the reason before you run: `an option, an OCR engine or a reader changed` on every file of one format means that the reading key of that format changed.

`--dry-run` exits `0` whatever it finds, and `1` when the folder cannot be indexed. It does not plan what `--semantic` and `--embed` do after the files are read.

### Settling what is open

1. List it: `ragnaroq review FOLDER`, or only some files with a pattern.
2. Compare each item with its page, and add the entries that you checked to `FOLDER/ragnaroq-review.toml`. [Commands](commands.md#ragnaroq-review) says how an entry is written, and how a whole file is closed with `seen = true`.
3. Run the routine command. It judges the files with new entries again and reads none. Apply `changes.json`: the chunks of each file that was settled are in `chunks_changed`, and where a line was left out, some are in `chunks_added` and `chunks_removed`.
4. Put `ragnaroq-review.toml` under version control or into your backup. It is the one thing about a folder that cannot be made again.

### Triage with `status`

Use it after a run that exits `1` or `2`, and for a daily look.

```bash
ragnaroq status FOLDER
ragnaroq status FOLDER --json
```

It reads only what `index` wrote. It cannot tell whether your files changed since the last run: `--dry-run` can.

| It says | Meaning | Do |
| --- | --- | --- |
| `failed  NAME: message` | The file is in no chunk | By rule: `reader.unavailable` → install the extra that the message names. `file.timeout`, `file.memory` → raise `--file-timeout` or `--page-memory-mb`. `<format>.invalid`, `file.zip-invalid`, `xml.entities`, `xml.encoding`, `file.zip-limits` → the file itself; repair or replace it |
| `review  NAME: crosscheck.not-run N` | No second reader read N lines | Install Tesseract; or, for PDFs that you trust, `--trust-native` |
| `review  NAME: crosscheck.disagreement N` | The readers differ on N lines | A person compares them with the page; `--third-reader` settles part of them on scans |
| `review  NAME: table.structure-unverified N` | A PDF table: never accepted by rule | A person checks the table; this is the rule's design, not a fault |
| `review  NAME: ocr.unavailable N` | N scanned pages and no engine | Install Tesseract |
| `review  NAME: budget.page-time N`, `ocr.timeout N` | Something was left unread | [The next section](#when-something-was-left-unread) |
| `keyword index: stale` or `missing` | Search works, more slowly | Run `ragnaroq index FOLDER` |
| `vector index of MODEL: covers X of Y chunks` | The other chunks rank by keyword only | Run `ragnaroq index FOLDER --embed` |

To see the flags of one file, open its `document.json` in `.ragnaroq/files/<file-id>/`; the manifest gives the `file_id` of each path. Every flag stands beside its line, with a message.

### When something was left unread

On a busy machine a page or its OCR can run out of time, or the system can have no process or memory left for it. The file is still indexed with everything else in it, and the run names the file and the pages on stderr.

1. Do nothing at first: the next run reads the file once more. The new reading replaces the old one unless it has less of some page or image.
2. If it is left unread again, the file stays as it is until its content, a picture that it shows, a setting or the limit changes. Then act on the cause:

   | Flag | Option that helps |
   | --- | --- |
   | `ocr.timeout` | A longer `--ocr-timeout`. It reads again only the files that reached the old one |
   | `ocr.no-room`, `reader.not-started`, `reader.killed` | Fewer `--jobs`, or more memory for the host. On macOS `reader.killed` can also mean that the file reached `--page-memory-mb` |
   | `budget.page-time` | A longer `--page-timeout`. It reads every PDF again |
   | `budget.page-memory` | A larger `--page-memory-mb`. It reads every PDF again |

3. Before a change that reads every PDF again, run [`--dry-run`](#change-control-with---dry-run) and plan the time.

### Turning on more readers

Each is optional, local and off by default. Each needs its extra, and CPU-only PyTorch first, or `pip` fetches the CUDA build. [ocr.md](ocr.md) has the detail.

| Reader | Install | Switch | Cost on 4 CPUs | Effect on the keys |
| --- | --- | --- | --- | --- |
| EasyOCR, a second OCR engine | `ragnaroq[easyocr]` | `--easyocr-models DIR`, first time with `--easyocr-download` | 24 to 30 seconds a scanned page | Files with pictures are read again |
| Third reader | `ragnaroq[vlm]` | `--third-reader`, first time with `--vlm-download` (about 1.9 GB) | About 2.5 seconds a disputed line | PDFs are read again |
| Image describer | `ragnaroq[describe]` | `--describe-images`, first time with `--describe-download` (about 1 GB) | 7 to 16 seconds an image | Files with pictures, other than PDFs, are read again |

Procedure for each: install, run once by hand with the download option, run `--dry-run` to see what it reads again, then add the switch to the script of the routine run. A switch that is left out of a later run changes the key back, and reads the files again.

### Turning on vector and hybrid search

1. Install: CPU-only PyTorch, then `pip install "ragnaroq[embed]"`.
2. Fetch the model and embed every chunk, once:

   ```bash
   ragnaroq index FOLDER --embed --embed-download
   ```

   The default model is `bge-small-en-v1.5` (134 MB). `--embed-model` chooses `multilingual-e5-small` or `qwen3-embedding-0.6b`.
3. Add `--embed` to the script of the routine run. Later runs embed only the texts that are new.
4. Verify: `ragnaroq status FOLDER` says how many chunks the vector index covers, and `ragnaroq search FOLDER QUERY` says on stderr which retriever `auto` chose.

The index takes 1.67 MB for each 1,000 chunks. It changes nothing outside `.ragnaroq/index/`.

### Turning on the names

1. Install: CPU-only PyTorch, then `pip install "ragnaroq[semantic,formats]"`.
2. Fetch the model (about 4.1 GB) and name the folder, once:

   ```bash
   ragnaroq index FOLDER --semantic --semantic-download
   ```

   It needs about 4.5 GiB of memory, and took a median of 5.3 seconds a document. The names pass runs before the manifest is written. A run that is killed during it costs no reading: the next run takes over the files as they were read, and names those that the killed run did not come to.
3. Add `--semantic` to the script of the routine run. Leave it out once, and that run takes the names off the chunks.
4. Open `.ragnaroq/metadata.json` and read `proposals`: names that the text gives and no rule backs. For each one that is right, copy its `confirm` line into `[confirm]` of `ragnaroq.toml`; for a wrong name that a rule did back, add it to `[reject]`. The next run backs the stored answers again and does not ask the model.
5. Settle spellings in `[names]`: `"Internal Revenue Service" = ["IRS", "I.R.S."]`.

Read the measured scores before you filter on names in production ([names.md](names.md#measuring-the-names)): on one held-out set the rules let wrong parties through.

### Serving to an assistant

1. Install `ragnaroq[serve]` in the same environment as the indexer, and index the folder.
2. Give the MCP host the full paths:

   ```
   {"command": "/full/path/to/ragnaroq", "args": ["serve", "/full/path/to/FOLDER"]}
   ```

   For vector search add `"env": {"HF_HOME": "/path/of/the/model/cache"}` where the host starts it with another environment. The server never downloads a model.
3. Verify from the host: call `list_documents`, then `search`.

Operating rules:

- The server is local and read-only, over stdio. It is not a network service.
- It sees a new run without a restart.
- Upgrade it together with the runs that index its folder: a server of an older version cannot read documents that a newer one wrote. It then goes on with the index it had, and says so in the `note` of each answer and on stderr.
- To bring an index from another machine, copy it beside the old one and rename it. Never `cp` onto the files that a server has open.

### Keeping a vector database in step

Use it after every run that exits `0`, `2`, or `1` with JSON on stdout. [vector-databases.md](vector-databases.md#keeping-a-database-in-step) has the lines for each store.

1. Read `.ragnaroq/changes.json` before the next run starts: each run overwrites it.
2. Compare it with the `after` that you saved with the store the last time:
   - `after` is the same: the store holds these chunks already. Stop here.
   - `before` is the same: the store missed nothing. Embed and upsert `chunks_added`; delete `chunks_removed`; for `chunks_changed`, update the payload, and embed again only where `embedding_text` is not the one you embedded ([Payload-only updates](vector-databases.md#payload-only-updates)). For the chunks in `moved` you can [take the vectors that the store holds](vector-databases.md#keeping-the-vectors-of-a-file-that-moved).
   - Neither: a run was missed, or `reset` is `true`, or this is the first load. Load every chunk of `chunks.jsonl`, and delete from the store every id that is not in it.
3. Forget the saved `after` before you change the store, and save the new one when the store has taken everything. After a load that failed half-way there is then none, and the next load is a whole one.

[Seeing that a run was missed](vector-databases.md#seeing-that-a-run-was-missed) has this as a few lines of Python.

Use `id` as the key in the store, `embedding_text` as what you embed, and `text` and `cite` as what you show.

### Upgrade and roll back

1. Read the section of [upgrading.md](upgrading.md) for the version you come from. It says what the first run reads again and what `changes.json` then lists.
2. Upgrade a copy or a staging host first, and run [`--dry-run`](#change-control-with---dry-run) there for the count.
3. Stop nothing: until the run ends, search and the server use the chunks they had. If the run is killed, the next one goes on with the files that it did not come to.
4. Run the routine command. From 0.6.2 it reads every file again, once, and takes as long as the first index did.
5. Apply `changes.json` to your stores, and add `--embed` where the folder has a vector index.
6. Upgrade the server in the same change, and restart it. A server that is running and cannot read the new index goes on with the one it had. It says so in each answer and on stderr, but one of 0.7.3 or older does not.

To roll back, install the older version and run its `ragnaroq index`: it reads every file again as well, unless its section of upgrading.md has a shorter way. The "Going back" line of each section says what the older version can and cannot read meanwhile.

### Backup, recovery and interrupted runs

`.ragnaroq/` is made from your files, so it can always be made again. What that costs is time: the reading with OCR, the names model's answers (`names.json`) and the vectors.

| Event | State | Do |
| --- | --- | --- |
| A run was killed (Ctrl-C, out of memory, a restart) | The last manifest, and whole file folders for what was done | Run again, and see below for what it reads. A killed run can leave `ragnaroq-*` folders in `TMPDIR`: remove them |
| Files or folders were renamed inside the folder | Their output is stored under the old paths | Run again: they are `moved`, not read, and `changes.json` pairs their old and new chunk ids |
| `.ragnaroq/` was deleted | Nothing | Run again: everything is read, and `reset` is `true` |
| A file in `.ragnaroq/files/` was changed or removed | That file's output is damaged | Run again: the planner reads that file again (`its stored output is missing or damaged`) |
| `manifest.json` cannot be read | No usable last run | Run again: `reset` is `true` |
| The keyword index is stale or missing | Search works from memory | Run again |
| The folder moved to another path or host | File ids hold, because they are made from the path inside the folder | Run `--dry-run`: with the same versions everything is reused |
| The share that holds the folder was not mounted, with `--state-dir` | Untouched: a run on an empty folder stops when its index holds files | Mount it and run again |

To back up, copy `.ragnaroq/` while no run is working on the folder, and `ragnaroq-review.toml`, which cannot be made again. To restore, put it back and run: files whose content and keys still fit are reused.

**What a killed run costs.** The files that it was reading when it was killed, and little more. The next run takes over each file that the killed run finished: its output is whole in `.ragnaroq/files/`, and says which content and which settings it was made from. So:

| The killed run was | The next run |
| --- | --- |
| An upgrade, or a run after an option changed | Goes on with the files that the killed run did not come to |
| A run after files were added or changed | The same: the new and changed files that the killed run finished are not read again |
| The first index of the folder | The same, though there is no manifest yet |

It reports these files as `reused`, and `changes.json` lists them against the last manifest, or all as added when there is none. After a kill it can list more chunks as changed or removed than a run without the kill would. A file is read again all the same when its content, a picture that it shows or a setting changed after the kill, when something in it was left unread, with `--fresh`, beside a manifest that cannot be read, and when its name tells another format than its content, such as a workbook named `.docx`.

A `manifest.json` that was removed by hand, with `.ragnaroq/files/` left in place, is the last row of the table: the files are taken over, and only `--fresh` reads them all again.

Start long runs so that a closed terminal does not end them (`nohup`, a service or the scheduler), on a host with memory to spare.

### Sizing and watching

**Memory.** Each job may use up to `--page-memory-mb` (2,048 MB), so four jobs can reach about 8 GB in the worst case. Over A4 scans, four jobs took about 1.3 GB in all. On a host with less than 2 GB the default is fewer jobs, one for each 512 MB. In a container, the memory that counts is the container's.

**Large folders.** What `ragnaroq` itself holds grows with the folder: a run over 20,000 small Office, HTML and Markdown files took 0.6 to 0.7 GiB, and its index 15.8 GB on disk. The first run took 12 minutes, a run with nothing to do 47 seconds, and one with a single edited file 159 seconds, most of it for the keyword index, which is made again as a whole ([measured](../references/results/2026-12-large-folder.md)). A run holds only a short form of each document's metadata, and writes the folder's `metadata.json` one document at a time.

**Processes and files.** Four jobs are up to 17 processes. A run that could open fewer than 20 files stops before it reads anything: raise `ulimit -n`.

**Time limits are clock time.** On a host that is busy, or with more jobs than processors, a page takes longer and can reach its limit. Then it is read once more by the next run.

**Search.** A keyword search over 50,000 chunks takes under a second with the keyword index. The server holds the index in memory, and loads the embedding model once.

**What to watch.**

| Signal | Where | Alert when |
| --- | --- | --- |
| Exit code of the run | The scheduler | `1`, or `2` with nothing on stdout |
| `files.failed` | The run's JSON, or `status --json` | Above 0 |
| `files.review` | The same | It rises without new files of a kind that always needs review |
| Pages not cross-checked | The run's last line on stderr | Above 0 on a host that should have Tesseract |
| `keyword_index` | `status --json` | Not `whole` |
| `vector_indexes` | `status --json` | It covers fewer chunks than there are |
| `indexed_at` | `status --json` | Older than your schedule allows |
| Run time | The run's summary line | It grows without more files: look for files read again, with `--verbose` |

### Measuring your own documents

Use it before you trust the verdicts on a new kind of document.

1. For scans: take born-digital PDFs of the same kind, make scans of them whose text is known, and score:

   ```bash
   ragnaroq reference make notice.pdf --out refs/
   ragnaroq evaluate refs/ --out results/
   ```

   Read `results/evaluation.md`: how many accepted lines are wrong, and how many of those on a number, a date or a negation.
2. For chunks and retrievers: write questions with the passage that answers each, and score:

   ```bash
   ragnaroq evaluate FOLDER --chunking questions.jsonl --retriever bm25 --retriever hybrid --out results/
   ```

3. To hold a line in CI, add `--max-critical-false-accepts 0.001`: the command exits `3` above it.

### The release procedure

For maintainers. Ground rule: a release says what an upgrade does, and its scores come from data that the rules were not made on.

1. Freeze the rules. From here only documents change.
2. Run the gate of the release: score the held-out set that the release names, once, on the frozen commit. Write the report into `references/results/`, with the commit, whether the goals were met or missed.
3. If a goal was missed, the choices are to publish the miss beside the number, or to go back to tuning. Going back spends the held-out set: the next gate needs a new one.
4. Raise the versions that the changes call for ([Versions](#versions)), and regenerate the schemas if a model changed.
5. Write the entry of `CHANGELOG.md` and the section of `docs/upgrading.md`: what is read again, what `changes.json` lists, what to do in a vector database, and how to go back.
6. Run `ruff check .` and the full suite. `tests/test_release.py` compares the README, the changelog and these pages with the code, often word for word.
7. Set the version in `pyproject.toml` and in `__init__.py`, merge to `main`, and publish a GitHub release whose tag is `v` and the version. The workflow tests, builds and publishes to PyPI.

**Closed data.** A held-out set judges a release once. Until then no command, script, search or assistant may open, copy, list or index it. The sets that are closed today are named in `CLAUDE.md` at the root of the repository; a search over the whole repository must leave them out:

```bash
rg PATTERN -g '!heldout.questions.jsonl' -g '!**/layout/heldout*/**' .
```

Running the test suite is fine: the tests that read these files only count them and compare them with each other. A set that was opened is development data from then on, and its `README` says so.

### Changing the code

For the person who changes a rule, a reader or a setting.

1. Start from a failing test.
2. Decide what the change does to a folder that is already indexed, and raise the version that says so:

   | You change | Raise | An indexed folder then |
   | --- | --- | --- |
   | How a format is read | `READING_VERSIONS[format]` | Reads the files of that format again |
   | A trust rule | `RULE_VERSIONS` for the kinds it judges, and `Policy.version` | Judges those files again, without reading |
   | How documents are described or cut | `CHUNKING_VERSION` | Cuts every file again, without reading |
   | The form of `document.json` | `SCHEMA_VERSION`, and `ragnaroq schema > schemas/document.schema.json` | Loads older documents and restamps them |
   | The form of `metadata.json` | `METADATA_VERSION`, and `ragnaroq schema --metadata > schemas/metadata.schema.json` | |
   | What the names model is asked | `NAMES_VERSION` | Asks the model again |
   | Which names count | `BACKING_VERSION` | Backs the stored answers again |

3. For a new `Config` or `Policy` field, put it in one of the lists above `_settings` in `folder/keys.py` ([The three keys](#the-three-keys)). A field of `Config` in none of them reads every file again, even at its default, and one of `Policy` judges every file again. If an option sets it, name the option in `_OPTIONS` of `folder/settings.py`, so that a run that changes it says so by that name.
4. Keep the rule about output: nothing that is written may depend on the number of jobs.
5. Do not change `chunkeval/baseline.py`: it is the chunker of 0.3, frozen for comparison. The code that finds names (`semantic/places.py`, `names.py`, `namer.py`, `stage.py`) is tied to published scores and changes only with a new held-out set.
6. Tune on tuning sets only.
7. Say in `CHANGELOG.md` and `docs/upgrading.md` what an upgrade does.
8. Run `ruff check .` and the suite: `python -m pytest`, or the two commands of CI, which take about 11 minutes on 4 CPUs: `python -m pytest -n 4 --dist worksteal -m "not timing"` and `python -m pytest -m timing`. Run `python -m pytest tests/test_release.py` after any edit of the README, the changelog or a page of `docs/`.

[development.md](development.md) has the layout of the source and how to add a format, an engine or a rule.

## Troubleshooting

| Symptom | Cause | Action |
| --- | --- | --- |
| Every run exits `2`, and every PDF is `review` with `crosscheck.not-run` | No OCR engine on the host | Install Tesseract; check with `ragnaroq engines` |
| Scanned PDFs are `review` with `ocr.unavailable` | The same | The same |
| Word, Excel, PowerPoint, HTML or Markdown files are `failed` | The `formats` extra is missing | `pip install "ragnaroq[formats]"`; the next run reads them |
| A run reads every file again and nothing changed in the folder | An option differs from the last run, or a library, an engine or its language data has another version | `--dry-run` names the reason; keep one script, and pin the environment |
| "Another ragnaroq index is already running on this folder" | Two runs on one folder | Wait; give scheduled runs more time between them |
| "Nothing can be written in FOLDER" | The folder is read-only for this user | Keep the index elsewhere: `--state-dir DIR` |
| `search`, `status` or `serve` says "no .ragnaroq/manifest.json", and the folder was indexed | It was indexed with `--state-dir` | Give the command the same `--state-dir` |
| "This process can open only N more files" | The limit on open files is low | `ulimit -n 1024` or more |
| The run says it goes on with fewer jobs | The system had no process or memory for more | Nothing: the result is the same. Lower `--jobs` to make it quiet |
| The same pages are left unread on every other run | The host is too busy for the time limits | Fewer `--jobs`, or a longer `--ocr-timeout` |
| `ragnaroq search` is slow with vectors | Each command loads the embedding model again | Use the server or the Python API, which load it once |
| `ragnaroq status` exits `1` after a downgrade | The folder was indexed by a newer format | Run `ragnaroq index` with the version you now have |
| The names are gone from the chunks | A run without `--semantic` | Add `--semantic` again, or `semantic = true` in `[index]` for every run; the stored answers are used, and the model is not asked |
| The assistant does not see the server | Relative paths, or `ragnaroq[serve]` in another environment | Full paths in the host's settings; install the extra beside the indexer |
| A vector database holds chunks that the folder no longer has | A `changes.json` was missed | Load every chunk of `chunks.jsonl` and delete every other id. Then compare `before` with the `after` you saved, each time ([the procedure](#keeping-a-vector-database-in-step)) |
