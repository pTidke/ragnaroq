# What it writes

`ragnaroq index` writes everything it makes into one folder, `.ragnaroq/`, inside the folder it reads, or into the folder that [`--state-dir`](commands.md#an-index-outside-the-folder---state-dir) names. `ragnaroq convert` writes the same files for one document into the folder `--out` names. This page says what each file holds, how a line records where it came from, and what happens to pictures.

## The `.ragnaroq/` folder

```
my-folder/
  ...your files, untouched...
  .ragnaroq/
    manifest.json     the settings of the run, and every file: path, sha256, reader, status, counts, strategy,
                      chunk ids, error, duplicate_of (of a copy: the first file with the same content)
    changes.json      this run against the last: files and chunk ids added, changed, removed, and files moved
    chunks.jsonl      every chunk of the folder, ready for a vector database
    metadata.json     the folder's master file: catalogue, documents, links, glossary, names, proposals, confirm
    chunking-plan.json, chunking-plan.md   each document's strategy and the reasons for it
    lock              stops two runs at once
    folder.json       with --state-dir only: the path of the folder that this is the index of
    files/<file-id>/  document.json, document.md, chunks.jsonl, metadata.json, mentions.json, entry.json, images/,
                      names.json with --semantic, and pictures.json for a page that names pictures beside it
    index/keyword.sqlite  the keyword index of chunks.jsonl, which ragnaroq search and ragnaroq serve read
    index/<key>/      with --embed: the vector index of one embedding model (vectors.f32, rows.jsonl, index.json)
```

A file's id is a UUID made from its path, so an edited file keeps its place. The status of a file is `ok`, `review`, `failed` or `skipped`. A file needs `review` when a line, table or image is not accepted, or when a flag on the file or one of its parts says something was not read or not read with certainty (`chart.not-read`, `md.too-deep`, `json.duplicate-key`, `encoding.guessed`, a line limit and the rest). Three flags only inform and do not count: `image.tiny-skipped`, `docx.headers-footers` and `pptx.footers`. A PDF counts as before: any table, and only blocking flags on the file or a page. Skipped files are listed with the reason: hidden files and folders, those that [`--exclude`](commands.md#files-left-out---exclude) leaves out, symbolic links that lead outside the folder, empty files, files over 100 MiB, and files of a type it does not read (`unsupported`). A symbolic link to a file inside the folder is read. [`ragnaroq status`](commands.md#ragnaroq-status) counts all this for a folder, and lists each file that needs review or that failed, with the reason. [`ragnaroq review`](commands.md#ragnaroq-review) lists what to look at, and what a person settled does not count any more.

The exit code is `1` when any file failed, else `2` when anything needs a person, else `0`. One file's failure never stops a run.

When a limit or OCR left something of a file unread, the next run [tries again](commands.md#what-was-left-unread), and the file's entry in `manifest.json` says so: `retry` is `page` when a page reached its time or memory limit or the system had no room for its reader, and `ocr` when OCR did not read a page or an image; `ocr_limit` is the OCR time limit, in seconds, that was not enough; and `attempts` is how many times in a row the file has been read under the same limits, the last try included. The count stays when a try has read everything. It is `0` for a file that was read whole the first time, and for one that had failed at a time or memory limit and was read whole once the limit was raised.

A Markdown file or a web page is [read again when a picture that it shows changes](commands.md#pages-and-their-pictures). Its `pictures.json` says what each picture beside it was when the page was read, by its path from the page's folder: the SHA-256 of its content, or the rule that says why it was not read. `pictures` in the page's entry is the SHA-256 of that file. An entry without the key is of a file that names no such picture, or of a page that 0.7.3 or older read.

`.ragnaroq/` is private: its folders are made `0700` and its files `0600`. So is a folder that `--state-dir` makes; one that was there before keeps its mode. A run that is killed may leave private `ragnaroq-*` folders in `TMPDIR`, one for each file it was working on; they hold nothing the next run needs.

`changes.json` and `chunks.jsonl` are what keep a vector database in step with the folder; `changes.json` also lists the chunks of a file that was cut again, or that was read or judged again and now says something else. Its `before` and `after` say which chunks its lists start from and lead to, so a store can see that it [missed a run](vector-databases.md#seeing-that-a-run-was-missed), and its `moved` pairs the old and new chunk ids of a [file that moved](commands.md#files-that-moved-and-copies). [vector-databases.md](vector-databases.md) shows how to load and sync Qdrant, Chroma, Pinecone and pgvector. `index/keyword.sqlite` is described in [serving.md](serving.md#the-keyword-index), the vector index in `index/<key>/` [below it](serving.md#the-vector-index), and `metadata.json` in [metadata.md](metadata.md).

## Formats and anchors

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

## The files of a document

**`document.json`** is the full record. For each page: its kind (`native`, `scanned`, `blank` or `failed` for a page of a PDF; `sheet`, `slide` or `body` for a sheet of a workbook, a slide, and the one page of any other file), and every line with its box in PDF points, the exact text the reader returned (`raw`), the NFC-normalised `text`, where it came from (`native`, `ocr:<engine>`, or `pdf-form` for a value typed into a PDF form), every other engine's reading of the same place, its `status`, and the `flags` that explain any status other than `accepted`. Tables keep every cell with its box; an empty reading is `null`, never a guessed blank. A table of a PDF that goes on from the page before names the table there in `continues`. A line that is left out of the other files is here too, and `excluded` says why: `script:Deva` for `--exclude-script Deva`, and `furniture:header`, `furniture:footer` or `furniture:page-number` for what a PDF prints on page after page ([Options](commands.md#options)). A line that [a person](#what-a-person-decided) could not read has `person.unreadable`.

`source.properties` holds what a PDF says about itself: `title`, `author`, `subject`, `created`, `modified`, `language` and `producer`, from its information dictionary, its XMP and the language it is marked with. They are claims of the file, often left by a template or a program (`untitled`, `Microsoft Word - draft.doc`), so nothing else is made from them: the title of the chunks is found in the text. Dates are ISO 8601, with a time zone only where the file gives one. A value that is missing or cannot be read is `null`, and so is `properties` when the file says nothing, and for every other format.

`engine` says what read the document: the version of RAGnaroq and of its rules, and in `components` those of Python, the libraries and, for a PDF, the OCR engines. The version of Tesseract does not tell which language data is installed, and it reads otherwise with other data. So `ocr:tesseract:eng` holds the SHA-256 of the file it read English with, and so on for each language of `--lang`, or `unknown` when that file was not found. Another kind of file has these hashes too when OCR read a picture in it.

**`document.md`** is Markdown in reading order. Headings become `##`, the lines of a paragraph are joined (a word that a PDF divides at the end of a line is whole again), and tables become Markdown tables. A paragraph or a table of a PDF that goes on over a page stands whole on the page it begins on, before the comment of the next page. Page breaks and review flags are HTML comments (`<!-- page 3 -->`, `<!-- flagged: date.ordinal-suffix -->`), so a model sees them without mistaking them for content. Slides, sheets and bodies are marked the same way (`<!-- slide 4 -->`, `<!-- sheet Rates -->`).

`document.md` is for viewing, not a sanitiser. Text from the file has `\ [ ] < > &` escaped, so an image, a link, raw HTML or a comment ending in the file's text cannot break out. Block structure from the file's text can still render (a line starting with `#` is a heading, `-` a list), and a bare URL becomes a link in a viewer that links bare URLs (GitHub-flavoured Markdown). For a PDF this is the one change in 0.3: `document.md` now escapes those characters. `document.json`, the chunks and the evaluation are unchanged.

A chunk's `text` is the file's own text, raw, not escaped. Escape it before you show it as Markdown or HTML.

**`chunks.jsonl`** has one JSON object per line, built to load into any vector database as it stands ([vector-databases.md](vector-databases.md)):

| Field | Use |
| --- | --- |
| `id` | A UUID made from the file's path, its content hash and the chunk's line ids (for a table's summary chunk, its table's id, as `p1-t2`): stable for the same path, content and lines. Upsert by it |
| `embedding_text` | What to embed: the title and heading, then the text |
| `text` | What to show |
| `anchors` | Where it came from: for a PDF a page, bounding box and line ids per page; for a spreadsheet table its cell range; otherwise `from` and `to` anchors per part. `metadata.anchors_json` holds the same as a string, capped at 20,000 bytes |
| `metadata` | No nulls, the same keys on every chunk, 33 of them: `schema_version`, `file_id`, `path`, `file_type`, `file_sha256`, `kind`, `status`, `rules`, `sources`, `cite`, `part`, `part_index`, `page_first`, `page_last`, `heading`, `title`, `chars`, `anchors_json`, `image_path`, and, new in 0.4, `strategy`, `parent_id`, `parent_cite`, `heading_path`, `dates`, `date_first`, `date_last`, `periods`, `references`, `terms`, `scripts`, `part_of`, and, new in 0.4.1, `issuer` and `parties`, which stand after `terms`. Every value is a string, integer, float or boolean, except `dates`, `periods`, `references`, `terms`, `issuer` and `parties`, which are lists of strings |
| `metadata.cite` | A citation on every chunk: `native.pdf, p. 1`, `rates.xlsx, Rates!A1:D12`, `guide.docx, ¶18–¶24` |
| `metadata.status`, `metadata.rules` | `accepted`, `flagged` or `blocked`, and the rules that fired (comma-separated). Filter on this |
| `metadata.sources` | `native`, `ocr:tesseract`, `pdf-form`, … (comma-separated) |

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
| `issuer`, `parties` | Lists of strings: the names of the issuing body and of the parties of the document the chunk is from, the same on every chunk of it (at most 50 values each). A chunk with none holds `[""]`, and so does every chunk when the names stage is off ([Names](names.md)) |

A figure is its own chunk, with `kind` `image`, its description as the text and its saved file in `image_path` (relative to the file's folder in `.ragnaroq/files/`).

What a chunk holds depends on the document's strategy ([Chunking strategies](chunking.md#chunking-strategies)). A chunk never cuts a word, and cuts a sentence only when one sentence is longer than `chunk_chars`; it may run across a page break. A table is always its own chunk, and has a summary chunk besides (`kind` `summary`). A defined term is a chunk of its own too (`kind` `definition`), made of whole sentences. A PDF table is one chunk, or one for each page that it stands on, under its header row, when it is longer than `chunk_chars`. A table of any other file is cut into groups of rows that fit `chunk_chars` (1,200 characters by default), each with the table's header row (its first row) above it, so every chunk reads on its own and stays small enough for a store's metadata limit. A row longer than that is a chunk of its own. A table shows only the rows and columns that hold a cell, so an empty row or column inside a sheet, or one value far from the rest (`XFD1048576`), never widens a chunk or `document.md`; the citation still names the exact cells. Each group has its own id, anchors and citation: for a sheet, the range its rows cover (`rates.xlsx, Rates!A32:C60`).

## What a person decided

Decisions in [`ragnaroq-review.toml`](commands.md#ragnaroq-review) are in `document.json` beside what was read, and nothing that was read is lost:

- **A line** has one more reading, whose `source` is `person`, and a `resolution` with the `rule` `person.read`. Its `text` is what stands on the page, and `raw` stays what the reader returned. A line that could not be read is `excluded` as `person.unreadable`.
- **A table or a picture** that could not be read is `blocked`, with the flag `person.unreadable`, and so are the lines of the table.
- **The flags of the document** name each table, picture and note that a person closed (`person.checked:p4-t1`). `person.seen` says that the whole file was marked as seen. These flags only inform.

A chunk shows it in its `status` and its text. Only `ragnaroq index` applies the decisions, not `convert`.

## Images

Every image in a Word, PowerPoint, Excel, HTML or Markdown file is saved to `files/<file-id>/images/`: in its own format when a browser can show it (PNG, JPEG, GIF, WebP, SVG), as PNG when Pillow can open it and a browser cannot (BMP, TIFF, ICO, PPM), and otherwise as it came, with its own extension (`.emf`, `.wmf`, `.eps`, `.pdf`, else `.bin`) and the flag `image.not-viewable`. An SVG is never OCR-read. Images smaller than 32 by 32 pixels (bullets, spacers) are not saved; a flag counts them. Word pictures are read whether the file stores them as DrawingML or as older VML, and an embedded object (an OLE object such as a sheet in a document) keeps its preview picture as a figure while the object itself is flagged `docx.object-not-read`. Each picture in a Word group or drawing canvas is a figure of its own, described by its own alt text or, without one, the group's. A SmartArt graphic is flagged `docx.smartart` (`pptx.smartart` in PowerPoint), and a chart `chart.not-read`, wherever it sits, so a group holding a chart keeps its pictures. A linked picture in Word or PowerPoint, or one whose image is not in the file, is kept as a figure with no file, flagged `image.linked-not-fetched`; nothing is fetched. Pillow opens only PNG, JPEG, GIF, WebP, BMP, TIFF, ICO and PPM files, so Ghostscript never runs.

Each image has a description, from the file's caption or alt text when there is one, otherwise from the text OCR finds in it. An alt text that only says a picture is there ("Picture", "Image 3", "Figure 2", "Untitled") or is a file name or path ("chart.png") is not a description: openpyxl writes "Picture" on every image and python-pptx the file's name, so such an image is read by OCR instead. Text read from an image goes through the same two-reader rules as a scanned page, so with one reader the text is flagged (`ocr.single-reading`), not accepted. An image with neither is kept and flagged `image.no-description`. In `document.md` it appears where it sits, and it is its own chunk (`kind` `image`), so a search for "bar chart of collections" can find it.

The images of a PDF are not extracted yet.

`ragnaroq convert` saves the pictures of a file that is not a PDF but does not OCR or describe them, as `ragnaroq index` does when engines are on.

**A model's description (optional).** With the extra `ragnaroq[describe]`, `--describe-images` asks a small local model, SmolVLM-500M-Instruct (Apache-2.0), for one sentence about each image:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install "ragnaroq[describe]"
ragnaroq index ./my-folder --describe-images --describe-download
```

It is off by default. The files (about 1 GB) are pinned to one revision, checked against SHA-256 sums, and fetched only with `--describe-download`, into `--describe-models` or the Hugging Face cache. No code from the model's repository is run. On 4 CPUs a description takes 7 to 16 seconds an image. A file's images are described only until the file's time limit is reached (`--file-timeout`, 120 seconds by default): the ones left then get no sentence, and nothing says so.

The sentence is a label, marked "(model)" in the chunk's `embedding_text` and in `document.md`. It never changes a status and is never in `text`. It is kept only if it is a whole sentence of three or more words, and every number, currency, percent, date, negation, month and scale word (lakh, crore, million) in it also appears in the image's OCR text. A claim about structure ("a table with 31 rows") is not checked.
