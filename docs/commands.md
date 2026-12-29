# The command line

`ragnaroq --help` lists the commands, and `ragnaroq COMMAND --help` lists every option of one. `ragnaroq --version` prints the version.

| Command | What it does |
| --- | --- |
| [`ragnaroq index FOLDER`](#ragnaroq-index) | Reads every file of a folder and writes `.ragnaroq/` inside it: the chunks, the metadata and a manifest. Run it again after the folder changes |
| [`ragnaroq status FOLDER`](#ragnaroq-status) | Says how the files of an indexed folder are, why some need a person, and what its search indexes cover |
| [`ragnaroq review FOLDER`](#ragnaroq-review) | Lists the lines, tables, pictures and notes that a person still has to look at, as text for `ragnaroq-review.toml`, where the decisions are kept |
| [`ragnaroq search FOLDER QUERY`](#ragnaroq-search) | Searches an indexed folder |
| [`ragnaroq serve FOLDER`](#ragnaroq-serve) | Serves an indexed folder to an AI assistant on the same machine, over MCP |
| [`ragnaroq convert FILE --out DIR`](#ragnaroq-convert) | Reads one file and writes `document.json`, `document.md`, `chunks.jsonl` and `metadata.json` into `DIR` |
| [`ragnaroq evaluate FOLDER --out DIR`](#ragnaroq-evaluate-and-ragnaroq-reference-make) | Measures the reading, the chunks, the names or the layout of pages against answers known beforehand |
| [`ragnaroq reference make PDF... --out DIR`](#ragnaroq-evaluate-and-ragnaroq-reference-make) | Turns born-digital PDFs into scans whose text is known, for `evaluate` |
| [`ragnaroq schema`](#ragnaroq-schema-and-ragnaroq-engines) | Prints the JSON schema of `document.json` (`--metadata`: of `metadata.json`) |
| [`ragnaroq engines`](#ragnaroq-schema-and-ragnaroq-engines) | Lists the OCR engines that can run on this machine |

## `ragnaroq index`

```bash
ragnaroq index ./my-folder
```

It reads every file it supports and writes `.ragnaroq/` inside the folder. Your files are only ever opened for reading. Run it again after the folder changes: only files whose content, reader or settings changed are read again, pages [whose pictures changed](#pages-and-their-pictures), and files of which [something was left unread](#what-was-left-unread). A change of the trust rules, or of `--trust-native` or `--same-letters`, judges the files again from the stored `document.json`, without reading them: it gives what a new reading would, in seconds. A change of `--chunk-chars`, of `ragnaroq.toml` or of the chunking rules makes the chunks again from the stored `document.json`, without reading the file again.

`ragnaroq index` works on Linux and macOS only (POSIX). On Windows it exits with code `1`. `ragnaroq convert` works anywhere.

On stderr it prints a line for each file, its status and its path, then what the run did. On stdout it prints the counts as JSON:

```
ok       generated/circular-clinics.md
review   generated/consultancy-rao.pdf
...
48 files in 8.7 s: 48 read.
25 need review: ragnaroq status ./my-folder says why.
192 pages read were not cross-checked: no second reader read them.
{"files": {"ok": 23, "review": 25, "failed": 0, "skipped": 0}, "changes": {"added": 48, "changed": 0, "removed": 0, "moved": 0, "chunks_added": 899, "chunks_changed": 0, "chunks_removed": 0}, "out": "my-folder/.ragnaroq"}
```

[output.md](output.md#the-ragnaroq-folder) says what each status means and what `.ragnaroq/` holds. Each file of the folder is in exactly one of the counts of the first line:

- **read**: it is new, or it changed, or a setting did.
- **judged again**: it was not read. Its lines got new verdicts from its stored `document.json`, and its chunks were made again.
- **cut again**: only its chunks were made again, from its stored `document.json`.
- **moved**: it was not read. Its content was at another path in the last run, and its metadata and chunks were made from the `document.json` of that path ([below](#files-that-moved-and-copies)).
- **copied**: the same, from another file of the folder that has the same content.
- **reused**: none of these, because what the last run made of it still holds. That run may be one that was killed: the files it finished are not read again.
- **skipped**, by reason, such as `hidden`, `excluded` (by [`--exclude`](#files-left-out---exclude)), `empty`, `unsupported` (a type it does not read) or `over the size limit` (100 MiB).

The last line counts the PDF pages that only one reader has read, so nothing confirmed their text. With no OCR engine installed that is every page with a text layer; a scanned page has no text then, and `ragnaroq status` lists it as `ocr.unavailable`. With one engine it is each scanned page, and each other page that the engine could not read.

- `--verbose` also says of each file what was done with it, why, and how many seconds that took.
- `--quiet` names only the files that failed, those that could not be opened, and what else went wrong. The JSON is the same with both.

### What a run would do

```bash
ragnaroq index ./my-folder --dry-run
```

It says which files the run would read, or only judge or cut again, or make from the reading of another path, and why, and changes nothing:

```
copied   deck-copy.pptx (from deck.pptx)
moved    guide-2026.docx (from guide.docx)
cut      notice.html (the chunking settings or rules changed)
read     readme.md (its content changed)
remove   rates.csv
25 files: 1 would be read, 1 would be cut again, 1 would be moved, 1 would be copied, 6 would be reused, 15 skipped (13 unsupported, 1 hidden, 1 empty), the chunks of 1 file would be removed. Nothing was written.
{"dry_run": {"read": 1, "judged": 0, "cut": 1, "moved": 1, "copied": 1, "reused": 6, "skipped": 15, "removed": 2}, "why": {"its content is at another path too": 1, "its content was at another path": 1, "the chunking settings or rules changed": 1, "its content changed": 1}}
```

In the JSON, `removed` counts the old path of a file that moved too, as `changes.json` does.

When a setting is not what it was in the last run, the first lines say which, and how many files that makes the run read, judge or cut again ([below](#settings-that-stay-index)). It reads every file and the pictures that pages show, to compare their content, but runs no OCR and fetches no model. It loads none either, except EasyOCR's where that is installed, to see whether the run could use it. When a library or the files of a model are missing, it stops with the same error as the run. What `--semantic` and `--embed` do after the files are read is not part of the plan, but it says so when a run without `--semantic` would take names off the chunks. `--verbose` lists the files that would be reused or skipped too, and `--quiet` leaves out every line but the JSON and what is wrong.

A file is read for one of these reasons:

| Reason | Meaning |
| --- | --- |
| `new` | The last run did not have it, or skipped it |
| `its content changed` | |
| `a picture that it shows was added, changed or removed` | Of a Markdown file or a web page ([below](#pages-and-their-pictures)) |
| `an option, an OCR engine or a reader changed` | An option that changes what is read from this format, the version of an engine or its [language data](ocr.md#tesseract), the version of the library that reads the format (for CSV and JSON, Python itself), or an engine that is new or gone |
| `it failed last time` | And it may not fail again: it ran out of time, the system had no room for its reader, or its library was missing |
| `something in it was left unread last time` | A page or its OCR ran out of time, or the system had no room for it ([below](#what-was-left-unread)) |
| `its stored output is missing or damaged` | Something changed or removed files in `.ragnaroq/` |
| `--fresh` | |

### Pages and their pictures

A Markdown file or a web page is read together with the pictures that it names beside it or in a folder below it, so it is read again when one of them is added, changed or removed, though the page itself is the same. A picture is compared by its content, like any file. Pictures that are on another site, or outside the page's folder, are not opened and do not count.

What the pictures were is recorded when a page is read. 0.7.3 and older did not record it, and their pages are not read again only for that: a page that they indexed is read again for its pictures only after something else, such as an edit, an option or `--fresh`, had it read once. Without that record a page that shows pictures is also read when it is [in another folder](#files-that-moved-and-copies).

### Files that moved, and copies

A file is known by its path, but it is not read again because of its path. When a file is new at its path, or changed there, and its content is stored already, the run takes that reading, OCR included, and makes the metadata and the chunks from it. What it writes is what reading the file would have given.

- **A file that moved**: the content was at another path in the last run, and is not there any more. It may be renamed, moved to another folder, or have taken the name of another file. `changes.json` names it in `moved`, with the ids that its chunks had, so a vector database can [keep their vectors](vector-databases.md#keeping-the-vectors-of-a-file-that-moved).
- **A copy**: the content is at another path of the folder too. The files with the same content are read once. Each keeps chunks of its own, and a search [gives their text once and names each place](serving.md#copies-and-repeated-text). In `manifest.json`, `duplicate_of` names the first of them in the entry of each of the others.

With `--semantic`, the names model is not asked again for a file that moved, and once for all copies.

Some files are read all the same:

- a file whose new name tells another format, such as `list.md` renamed to `list.csv`;
- a Markdown file or a web page that shows pictures, in another folder than the other file, unless it is known to find [the same pictures](#pages-and-their-pictures) there, as when both were moved;
- a web page whose title holds the path that the other file has;
- a file of which something was left unread, which is due [another try](#what-was-left-unread), and a copy of a file that failed;
- a file that was edited as well: its content is new;
- every file, with `--fresh`.

### Options

The options of `convert` (`--ocr`, `--lang`, `--dpi`, `--exclude-script`, `--keep-furniture`, `--chunk-chars`, `--trust-native`, `--same-letters`, `--page-timeout`, `--ocr-timeout`, `--page-memory-mb`, `--jobs`, `--third-reader` and the rest, and `--easyocr-models`) work the same as for [`convert`](#ragnaroq-convert). `--file-timeout` sets the time a file that is not a PDF may take, and `--max-cells` the most cells or lines read from one (200,000 by default; the rest is cut and flagged). `--fresh` reads every file again. A file is read again when an option that changes what is read from it changes; for a PDF that includes `--page-timeout` and `--page-memory-mb`. `--chunk-chars`, the longest chunk, is a whole number from 200 to 4,000 (1,200 by default), the range `max_chars` has in `ragnaroq.toml`; any other value is refused before a file is read.

The running headers, footers and page numbers of a PDF are left out of the chunks, of `document.md` and of the metadata. They stay in `document.json`, where `excluded` says what each is (`furniture:header`, `furniture:footer`, `furniture:page-number`), and its flag `pdf.headers-footers` counts them. `--keep-furniture` keeps them as text like any other. When the option changes, every PDF is read again.

`--jobs N` sets how many files, and pages of a PDF, are read at once. Unless you say otherwise it is one for each processor and each 512 MB of memory, up to 4. The result does not depend on it. Four things do:

- **Memory.** Each file or page being read may use up to `--page-memory-mb` (2,048 MB by default), so four jobs can need four times that. Few files come near it; for a folder of very large ones, lower either. That limit does not count what `ragnaroq` itself holds: the documents being read, and at most one drawn page more than there are jobs. Over A4 scans, four jobs took about 1.3 GB in all, and one job 0.4 GB. The memory that counts for the default is the machine's, or what a container or service may use of it.
- **Processes.** Four jobs are up to 17 processes with some 70 threads. Where a container or a `ulimit` allows fewer, or memory runs out, the run goes on with fewer jobs, says so, and gives the same result. Whatever `--jobs` says, no more are started than the limits of the process on open files and memory (`ulimit -n`, `-v` and `-d`) have room for, and a run that could open fewer than 20 files stops before it reads anything. A program that calls `folder.index` for many folders at the same time has one such limit for all of them: with more than about eight under the 256 open files that macOS allows, give each `Config(jobs=1)` or raise the limit.
- **Models.** EasyOCR, the third reader and the image describer compute on every processor, so they take one page, line or picture at a time, and no other OCR runs beside them. A scan that EasyOCR reads too gains less from more jobs.
- **Time limits.** They are measured by the clock. On a machine that is busy, or with more jobs than processors, a page takes longer and may reach its limit.

`--jobs 1` reads one page at a time.

More options, each with its own place:

- `--exclude GLOB` leaves files out ([below](#files-left-out---exclude)).
- `--state-dir DIR` keeps the index outside the folder ([below](#an-index-outside-the-folder---state-dir)).
- `--embed`, with `--embed-model`, `--embed-models` and `--embed-download`: keep a vector index beside the chunks, for vector and hybrid search ([serving.md](serving.md#the-vector-index)).
- `--semantic`, with `--semantic-models`, `--semantic-download`, `--semantic-seconds` and `--semantic-budget`: name each document's issuer and parties ([names.md](names.md#switching-it-on)).
- `--describe-images`, with `--describe-models` and `--describe-download`: a model's one-sentence description of each image ([output.md](output.md#images)).
- `--third-reader`, with `--vlm-models`, `--vlm-download` and `--third-reader-budget`, and `--easyocr-models` with `--easyocr-download`: more OCR readers for scanned pages ([ocr.md](ocr.md)).

A `ragnaroq.toml` at the folder's root can hold the options of every run ([below](#settings-that-stay-index)), choose the chunking of a file or a pattern ([chunking.md](chunking.md#overrides-ragnaroqtoml)) and settle names ([names.md](names.md#ragnaroqtoml-names-confirm-and-reject)).

From Python, `index("my-folder")` does the same, with the same defaults, and returns a report: `failed` counts the files that failed, and `needs_review` says whether something needs a person (the exit codes `1` and `2` of the command). It takes other settings as a `Config`, and the OCR engines as `engines` (`[]` reads text layers only). It raises `FolderError` when the folder cannot be indexed. It checks the table `[index]` and does not use it: the settings are its arguments, `Config(exclude=("drafts/",))` too. `state_dir="DIR"` is `--state-dir`. `report.changed_settings` holds the lines on settings that are not those of the last run, and `notice=print` prints each before any file is read.

### Files left out: `--exclude`

```bash
ragnaroq index ./my-folder --exclude 'drafts/' --exclude '*.tmp'
```

A file that a pattern matches is not read. It is listed as skipped, with the reason `excluded`, and its chunks, if it had any, are removed. A folder that is left out whole is one entry in the list, and is not entered. A pattern is matched against the path from the folder's root, with the rules of [`[chunking]`](chunking.md#overrides-ragnaroqtoml): case counts, and `*` crosses folders.

| Pattern | Leaves out |
| --- | --- |
| `drafts/` | Everything in the folder `drafts` at the root |
| `*/drafts/` | Everything in each folder `drafts` below another folder. Give both to leave out every `drafts` |
| `*.tmp` | Every file whose name ends in `.tmp`, in any folder |
| `reports/*.csv` | Every CSV file in `reports`, and in the folders below it |
| `notes.md` | The file `notes.md` at the root |

- Put a pattern in quotes, or the shell puts file names in its place.
- `exclude` in the table `[index]` ([below](#settings-that-stay-index)) leaves files out of every run. The command line adds to that list and takes nothing from it.
- A pattern that leaves nothing out gets a note, with what may be wrong: `drafts` for `drafts/`, or another case.
- A change of the patterns reads no other file again. A file that comes back is read as a new one.
- A symbolic link to a file that is left out is left out too. A picture that a page shows is read with that page, wherever it lies.

### An index outside the folder: `--state-dir`

```bash
ragnaroq index /mnt/share/reports --state-dir ~/indexes/reports
ragnaroq status /mnt/share/reports --state-dir ~/indexes/reports
ragnaroq search /mnt/share/reports "when are returns due" --state-dir ~/indexes/reports
ragnaroq serve /mnt/share/reports --state-dir ~/indexes/reports
```

For a folder that cannot be written to, or that should stay as it is: `DIR` takes the place of `.ragnaroq/` and holds the same files, and nothing is written in the folder. `DIR` is made when it is not there. Give it to `status`, `review`, `search` and `serve` as well: without it they look for `.ragnaroq/` in the folder.

`DIR` must be a folder of its own for each indexed folder. Its `folder.json` says which one it is the index of. A command stops, and changes nothing, when `DIR`:

- is inside the folder, where a run without `--state-dir` would read the index as documents. Do not put it in another folder that you index, for the same reason;
- is the index of another folder that is still there;
- holds files that are not of an index: a run could remove them;
- holds the index of files, and the folder is empty. A share that is not mounted is an empty folder, and the run would remove everything.

An index that is in the folder already can be moved: `mv my-folder/.ragnaroq DIR`, where `DIR` is not there yet and nothing uses the index, and the next run with `--state-dir DIR` reads nothing again. A folder that was moved, or that has another path in a container, keeps its index too.

`--state-dir` is not a key of `[index]`. A folder that cannot be written to can still hold a `ragnaroq.toml` that its owner put there; without one, give every option on the command line. What a person decided can be kept in `DIR/ragnaroq-review.toml` then ([below](#where-the-file-is)).

### Settings that stay: `[index]`

Every run needs the same options, or it does other work. The table `[index]` of the folder's `ragnaroq.toml` gives them to every run:

```toml
[index]
lang = "eng+hin"
trust-native = true
chunk-chars = 800
```

| Key | Value |
| --- | --- |
| `lang` | The OCR languages, joined by `+` |
| `dpi` | A whole number |
| `ocr` | `"auto"` or `"none"` |
| `trust-native`, `semantic`, `embed` | `true` or `false` |
| `embed-model` | The name of an embedding model, as `--embed-model` takes it |
| `chunk-chars` | A whole number from 200 to 4,000 |
| `jobs` | A whole number, 0 for one a processor |
| `exclude` | A list of patterns, as `--exclude` takes them: `["drafts/", "*.tmp"]` |

Each key is the long name of the option. What the command line gives wins, except that `--exclude` adds to `exclude`: `--lang eng` over `lang`, and `--no-trust-native`, `--no-semantic` and `--no-embed` over a `true`. The other options are for the command line only. A mistake stops the run before any file is read, with a message that names the line. `ragnaroq convert` reads no `ragnaroq.toml`.

The manifest records the settings of each run, whether they came from the file or the command line. When one is not what it was in the last run, the run says so before it reads a file, with `--quiet` too, and so does `--dry-run`:

```
--lang was eng+hin in the last run and is eng now: 6 files are read again for it.
--trust-native was on in the last run and is off now: 5 files are judged again for it.
--chunk-chars was 800 in the last run and is 1,200 now: 4 files are cut again for it.
--exclude was none in the last run and is drafts/ now: 3 files are left out for it.
```

- Every setting that changes what is written is recorded, and the OCR engines and models that ran, with their versions. `--jobs` is not, because it changes nothing.
- Each line counts by itself: a file that two settings make the run read again is in the count of both. A file that is read again is not counted as judged or cut, nor one that is judged as cut.
- A file can be read again for other reasons, such as a new version of the library that reads its format. `--dry-run` gives the reason for each file.
- `--embed` is not recorded: `ragnaroq status` shows each vector index and what it covers, and a run without `--embed` that added or changed chunks says which index it left behind.
- After a run of a version that recorded no settings, there is nothing to compare with, and no such line.

### What was left unread

On a busy machine OCR may run out of time on a page, a page may reach a limit of its own, or the system may have no process or memory left for it. The file is still indexed, with everything else in it. The run names the file and the pages on stderr, and says what can help:

```
report.pdf: OCR ran out of time on pages 2-4 and 9 (--ocr-timeout is 120 seconds). The next run tries again; a longer --ocr-timeout or fewer --jobs can help.
```

The next run reads the file once more. The new reading replaces the last one unless it has less of some page or image, so a second try on a busier machine takes nothing away. If something is left unread again, the file stays as it is until its content, a picture that it shows, a setting or the limit changes.

- `--ocr-timeout SECONDS` is the time Tesseract may take for one page or image, 120 by default. A longer one reads again only the files that reached the old one. Under a shorter one they are not tried again.
- `--page-timeout` and `--page-memory-mb` are the limits of a PDF page. A new value reads every PDF again.

## `ragnaroq convert`

```bash
ragnaroq convert notification.pdf --out out/
```

It reads one file, of any format it supports, and writes `document.json`, `document.md`, `chunks.jsonl` and `metadata.json` into `--out` ([output.md](output.md#the-files-of-a-document)), and prints a summary as JSON:

```
{"summary": {"pages": 1, "pages_failed": 0, "pages_scanned": 0, "lines": 11, "accepted": 0, "flagged": 11, "blocked": 0, "excluded": 0, "tables": 0, "figures": 0, "figures_flagged": 0, "figures_blocked": 0}, "files": {"document": "out/document.json", "markdown": "out/document.md", "chunks": "out/chunks.jsonl", "metadata": "out/metadata.json"}}
```

It works on Linux, macOS and Windows. It takes the reading options of `index` (`--ocr auto|none`, `--lang`, `--dpi`, `--exclude-script`, `--keep-furniture`, `--chunk-chars`, `--trust-native`, `--same-letters`, `--file-timeout`, `--page-timeout`, `--ocr-timeout`, `--page-memory-mb`, `--jobs`, and the model options above but `--embed`), and two of its own:

- `--strategy NAME` cuts the chunks with that strategy instead of the one the rules choose ([chunking.md](chunking.md#overrides-ragnaroqtoml)).
- `--no-isolation` reads in the same process: quicker to start, with no time or memory limit ([how-it-works.md](how-it-works.md#pdfs-you-did-not-choose)).

`convert` reads no `ragnaroq.toml`, so with `--semantic` it names the one file without `[names]`, `[confirm]` or `[reject]` ([names.md](names.md#switching-it-on)).

The same from Python:

```python
from ragnaroq import Config, convert, write

document = convert("notification.pdf", config=Config(languages=("eng",)))
print(document.summary)        # the count of lines accepted, flagged and blocked, and more
write(document, "out/")
```

`convert` takes a path, or the bytes of a file with its name (`convert(data, filename="notes.md")`), and reads every format within the limits of the command. A file that cannot be read raises `ConversionError`: its message says why, and its `rule` names the reason (`format.unknown`, `file.timeout`). A library that is not installed raises `ReaderUnavailable`, of `ragnaroq.readers`. The document holds the pictures of a file that is not a PDF until `write` saves them; `document.json` does not hold them.

## `ragnaroq status`

```bash
ragnaroq status ./my-folder
```

It says how the last run left the folder. It reads what `index` wrote, not your documents, and changes nothing:

```
my-folder: indexed 3 days ago (2026-12-22 19:46 UTC) by ragnaroq 0.6.2
files: 2 ok, 7 review, 1 failed, 13 skipped (12 unsupported, 1 empty)
chunks: 16 accepted, 4 flagged, 0 blocked
settings: --lang eng+hin --trust-native; OCR by tesseract 5.3.4
keyword index: covers every chunk
vector index of bge-small-en-v1.5: covers 17 of 20 chunks; run: ragnaroq index my-folder --embed
failed   bomb.xml: bomb.xml declares entities or a DTD, which are not read.
review   guide.docx: docx.comments 1, docx.tracked-changes 1
...
```

- **Every file that failed**, with the error, and **every file that needs a person**, with the rules that hold it back and how many of its lines, tables, images and flags each one concerns. The file's `document.json` has every flag with a message that says what is wrong, beside its line ([how it decides](how-it-works.md#how-it-decides)).
- **What a person decided** in [`ragnaroq-review.toml`](#ragnaroq-review), when it holds anything: how many entries, and how many files are marked as seen. When a file needs a person, the last line names `ragnaroq review`, which lists what to look at.
- **The settings of the last run** that are not the defaults, as options, and the OCR engines that read. A setting that only Python can set is shown by the name of its field.
- **The keyword index.** Without one that fits the chunks, search still works, but each search reads every chunk first ([serving.md](serving.md#limits)).
- **Each vector index**, with how many of the chunks have a vector. The others rank by keyword only.

`--json` prints one JSON object with the same: `folder`, `state_dir` (`null` when the index is in the folder), `indexed_at`, `ragnaroq`, `settings` (all of them, the defaults too; empty after a run of a version that recorded none), `files`, `skipped`, `chunks`, `keyword_index` (`whole`, `stale` or `missing`), `vector_indexes`, `failed` (each path with its error), `review` (each path with its rules and their counts, or with `null` when its `document.json` cannot be read), `decisions` (the number of `entries` in `ragnaroq-review.toml`, and of files marked as `seen`) and `decisions_error` (the mistake in that file, or `""`).

It cannot tell whether files changed since the last run: `ragnaroq index ./my-folder --dry-run` can.

## `ragnaroq review`

```bash
ragnaroq review ./my-folder
ragnaroq review ./my-folder "contracts/*"
```

A run that exits `2` has files that a person should look at. This command lists what to look at, and `ragnaroq-review.toml`, a file at the root of the folder, keeps what the person decided. A line that was compared with its page is then `accepted`, and never asks again. When every file is settled, `ragnaroq index` exits `0`, and a later `2` means that something new needs a look.

The command prints each open item with its place, what the rules say of it, and an entry for the file:

```toml
[["contracts/hosting.pdf"]]
sha256 = "9f2c…"
#seen = true

# p. 1: crosscheck.disagreement. ocr:tesseract reads "OX2 OEL" (differs on 0el, oel).
#p1-l23 = { read = "OX2 0EL", page = "OX2 0EL" }
```

1. Compare the item with its page. `read` is what RAGnaroq read, and `page` is what stands on the page.
2. Where it is right, take away the `#` before the entry. Where a line is wrong, correct the text after `page` first. Where it cannot be read, or is no text at all, write `page = false`: it is left out of the chunks.
3. Add the text to the end of `ragnaroq-review.toml`. What still has its `#` decides nothing, so nothing is accepted by accident, and the same text can be added twice.
4. Run `ragnaroq index ./my-folder` again, with its usual options. It judges the files with new entries again, from what it stored: no file is read again, and no OCR runs. `changes.json` lists the chunks of those files as changed. Most keep their ids; where a line is left out or much longer than it was, the text can be cut at other places, and some chunks are new.

It reads what `index` wrote and what `ragnaroq-review.toml` says now, not your documents, and writes nothing. An item that the file settles already is left out, also before the next run. Copies of a file are listed once. A pattern is matched as in [`ragnaroq.toml`](chunking.md#overrides-ragnaroqtoml), against the path from the root. Notes, such as an entry that no longer holds, are on stderr. `--json` prints one JSON object with the same: `folder`, `state_dir`, `notes`, and `files`, each with its `path`, its `sha256`, the paths of its copies (`same`) and its `items`.

### What an entry can say

| Item | Entry | `page = true` | `page = "text"` | `page = false` |
| --- | --- | --- | --- | --- |
| A line | `p1-l23` | It is right as `read` has it: `accepted` | `accepted`, with this text | It is in no chunk; `document.json` keeps it |
| A table | `p4-t1`; `read` is its size and a mark of its cells | It and all its lines are `accepted` | Not possible: a cell cannot be corrected | The table is in no chunk |
| A picture | `p2-f1`; `read` is its description | `accepted` | Not possible | The picture is in no chunk |
| A note of the file, or of a page | `"docx.comments"`, `"p3:xlsx.hidden"`; `read` is its message | It no longer asks | Not possible | Not possible |

- **`seen = true`** closes the whole file. It stops asking, and what was not compared stays `flagged` in the search. Use it for a file with hundreds of flagged lines that you accept as they are, and for a note that something was not read (`ocr.unavailable`, `md.too-deep`): no comparison can settle that, so it has no entry of its own.
- **`sha256`** says which content the entries are for. They follow a file that is renamed or moved, and hold for its copies. When the file changes, they are not applied any more, and the run says so. The path in the header is only for you to read.
- **`read`** guards the entry. It is applied only while the item still reads so. When a new version of RAGnaroq reads the line otherwise, the entry is not applied, and the run names its line in the file.
- **The header** can be repeated, so new text can always go to the end. A later entry for the same item replaces an earlier one.
- **Taking an entry out** gives back what the rules say of the item, with the next run.
- **A mistake** in the file stops the run before anything is written, with a message that names the line.

In `document.json`, a line that a person settled keeps what each reader read, and has a reading whose `source` is `person` ([output.md](output.md#what-a-person-decided)).

### Where the file is

`ragnaroq-review.toml` lies at the root of the folder, beside `ragnaroq.toml`, and not in `.ragnaroq/`, which can be removed and made again. Keep it with your files, in version control if you use it. RAGnaroq never writes it and never indexes it. For a folder that cannot be written to, put it into the folder of [`--state-dir`](#an-index-outside-the-folder---state-dir): it is read there when the indexed folder holds none. `convert` does not read it.

## `ragnaroq search`

```bash
ragnaroq search ./my-folder "when are returns due"
ragnaroq search ./my-folder "penalty for late filing" --k 5 --filter file_type=pdf --filter date_from=2026-01-01
ragnaroq search ./my-folder "penalty for late filing" --json
```

- `--k` is how many chunks to return, 1 to 50 (default 10).
- `--filter KEY=VALUE` searches only the chunks whose metadata match; repeat a key for any of its values, except `path`, `date_from` and `date_to` ([serving.md](serving.md#filters)).
- `--retriever` is `auto` (the default), `bm25`, `vector` or `hybrid`. `auto` is hybrid where the folder has a vector index of the embedding model and the model runs, else BM25; a note on stderr says which it chose and why ([serving.md](serving.md#retrievers)).
- `--all-copies` gives a text that stands in several places, as in copies of a file, as a hit for each. By default it is one hit, which names the others after `also at:` ([serving.md](serving.md#copies-and-repeated-text)).
- `--json` prints one JSON object, with each chunk's whole text. Without it, each hit is printed with its `cite` and `status` and the first 300 characters of its text, and "no hits" goes to stderr when there are none.
- `--embed-model`, `--embed-models` and `--embed-download` choose the embedding model, as for `index`.
- `--state-dir DIR` is where the index is, when `index` was given one ([above](#an-index-outside-the-folder---state-dir)). `serve` and `status` take it too.

## `ragnaroq serve`

```bash
ragnaroq serve ./my-folder
```

It serves an indexed folder, read-only, to an MCP host on the same machine over stdio. It needs `ragnaroq[serve]`. It takes `--embed-model`, `--embed-models` and `--state-dir`, and never downloads a model. [serving.md](serving.md#the-tools) has the tools, and the [README](../README.md#use-it-from-an-ai-assistant) how to add it to Claude Code or Claude Desktop.

## `ragnaroq evaluate` and `ragnaroq reference make`

```bash
ragnaroq reference make notice.pdf --out refs/     # born-digital PDFs become scans with a known answer
ragnaroq evaluate refs/ --out results/            # how often an accepted line is wrong
```

`reference make` takes `--profile` (`clean`, `low-res`, `blurred`, `tilted`; repeat for several, all by default) and `--pages` (`"1-3,7"`). `evaluate` scores a folder of references, or of files with `*.expected.jsonl` answer keys, and writes `evaluation.md` and `evaluation.json` into `--out`. Four options make it score something else:

- `--chunking QUESTIONS`: where the passage that answers each question ranks among the chunks, 0.4's against 0.3's, and with `--retriever` (repeatable: `bm25`, `vector`, `hybrid`) by each retriever ([measuring.md](measuring.md#measuring-the-chunks)).
- `--names LABELS`: the issuer and parties on the chunks against hand-written labels ([names.md](names.md#measuring-the-names)).
- `--layout SET`, in place of the folder: the order of the lines on labelled PDF pages, the headings, false tables and running headers left in the text ([evaluating.md](evaluating.md#evaluating-the-layout)).
- `--max-critical-false-accepts SHARE`: exit `3` when the share of accepted lines wrong on a number, date or negation is above it, for example `0.001`.

[evaluating.md](evaluating.md) explains every method and option.

## `ragnaroq schema` and `ragnaroq engines`

`ragnaroq schema` prints the JSON schema of `document.json`, and `ragnaroq schema --metadata` that of one document's entry of `metadata.json`; both are in `schemas/` too. `ragnaroq engines` prints each OCR engine that can run here with its version, one a line, and nothing when there is none ([ocr.md](ocr.md)).

## Exit codes

| Command | `0` | `2` | `1` | Other |
| --- | --- | --- | --- | --- |
| `convert` | Nothing needs a person: every line, table and image was accepted by rule, and the file carries no flag that needs a person | The files were written, and something needs a person | The file could not be processed | |
| `index` | Every file is `ok` | The files were written, and something needs a person (a file is `review`) | A file failed; or, with `--embed`, the model is missing or the vector index could not be made; or the folder cannot be indexed (not a folder, Windows, a mistake in `ragnaroq.toml` or `ragnaroq-review.toml`, the model files of `--semantic` missing) | |
| `index --dry-run` | It said what the run would do, whatever that is | | The folder cannot be indexed | |
| `status` | It said how the folder is, whatever that is | | The folder is not indexed, or by another version of the format | |
| `review` | It listed what is open, also when that is nothing | | The folder is not indexed, or by another version of the format; a pattern matches no indexed file; or a mistake in `ragnaroq-review.toml` | |
| `search` | The search ran, with or without hits | | The folder is not indexed; the query, `--k` or a filter is not valid; or vector or hybrid, asked for, cannot run | |
| `serve` | The host closed the connection | | The folder is not indexed, or `ragnaroq[serve]` is not installed | Ctrl-C ends it at once (130 in a shell) |
| `evaluate` | Every file with an answer key scored `ok`; with `--layout`, the set was scored, whatever the scores are | | A file with an answer key did not score `ok`; with `--chunking`, a passage held whole by no chunk or a file not read; with `--names`, a wrong value on a chunk or a labelled file not read; with `--layout`, a set that cannot be scored | `3`: more critical errors let through than `--max-critical-false-accepts` allows |

One file's failure never stops an `index` run: the other files are read and written, and the run exits `1`.

Every command also exits `2` when its command line is wrong: an unknown option, a missing argument, or a value its choices refuse, such as `--retriever foo` or `--k abc`. It then prints a usage message on stderr and nothing on stdout, where `index` and `convert` print their JSON summary when they exit `2` with their work written.
