# Known limits

What this version does not do, or does not do well. Each part of the docs has its own list too: [how it decides](how-it-works.md#how-it-decides) (the readers and the rules), [chunking](chunking.md#known-limits), [names](names.md#limits-of-the-names) and [search and serve](serving.md#limits). [status.md](status.md) gives the state of each part.

## Pages of a PDF

The rules check that the words of a line are right, not that the lines are in the right order or belong to the text. So the lines below can be `accepted`, unless an entry says otherwise.

- **Columns and sidebars.** A page is read straight across. When the lines of two columns stand level, they come out as one line (`The harbour master keeps a register of Repairs to the quay begin in the spring.`). When they do not, the lines of the two columns alternate. A sidebar is woven into the text in the same way.
- **Headers, footers and page numbers** are read as part of the text. They can stand in the middle of a chunk, and a paragraph that runs over a page is cut in two.
- **Words divided at the end of a line** stay divided in the chunks (`infor- mation`), so a keyword search for the whole word does not find them.
- **Footnote marks** become part of the number or word before them: 2024 with footnote mark 4 is read as `20244`. The OCR cross-check flags such a line. With no OCR engine, `--trust-native` accepts it.
- **A wrong text layer.** Some PDFs give other letters than they show. The OCR cross-check flags the lines that it reads differently. With no OCR engine nothing notices, and `--trust-native` accepts them.
- **Headings.** A bold sentence, a bold name or a quotation in larger type can be taken for a heading. A heading in capitals, or a numbered one, is missed when it is set like the text around it. Sections, titles and the choice of a chunking strategy depend on the headings.
- **Forms.** The labels of a filled-in form are read, the values in its fields are not. The document is flagged `pdf.form-fields`.
- **Pictures and charts** are not read or described. The words along the axes of a drawn chart are read as lines of text.
- **Very large pages.** A page is drawn for OCR with at most 16 million pixels. One that would have under 100 dots per inch then (from about 40 by 40 inches) is not drawn, and is flagged `render.too-large`: a scan is blocked, and a text layer is not cross-checked.

## Tables in a PDF

- **A table always needs a person.** Every line in a PDF table is flagged (`table.member`), however clean it is, so a PDF with a table is always listed as `review`.
- **Tables without ruled lines** are not found. Their rows are read as lines of text.
- **A table that runs over two pages** is read as two tables. When the second page does not repeat the header, its first row is taken for one.
- **Tables on scanned pages** are not found.
- PDF tables are one chunk each, not cut into rows.
- A real PDF table that pdfplumber finds as a single column, and a blank worksheet whose rows hold one instruction sentence each, are read as text, not as tables. A numbered clause set as two cells side by side (the number, then its text) stays a table, and so does prose in a grid in a script written without spaces between words.

## Scans

- **A scan with one line of real text**, such as a download stamp or an e-filing header, is taken for a page of text. Only that line is read, and it can be accepted. The scanned text is lost, and the file can be listed as `ok`: the only sign is the flag `native.image-backed` on the page in `document.json`.
- **Turned scans.** A sideways or upside-down page gives nonsense. It is flagged, never accepted, but flagged text is searched too. A tilt of a few degrees does no harm; at 7 degrees, words are lost.

## Other files

- **Web pages.** Menus, headers and footers are read as text, and can end up in the chunks. The text of a `<pre>` element is one line, however long it is, so its citation is the whole element.
- **XML** that declares entities is refused, and listed as `failed`.
- **Pictures left unread.** When a file reaches its time limit (`--file-timeout`) before all its pictures are read, the rest are flagged `image.ocr-skipped`. Later runs do not try them again; `--fresh` reads every file again.
- Charts in Word, Excel and PowerPoint, and Excel chart sheets, are not read. Each is flagged `chart.not-read`.
- Excel cell comments are left out, flagged `xlsx.comments`, and shapes and text boxes on a sheet are flagged `xlsx.shapes-not-read`, not read.
- Remote images are not fetched.
- Word headers and footers, and PowerPoint footer, date and slide-number placeholders, are left out, with a flag on the document.
- Hidden Excel sheets, rows and columns are left out, with a flag. Hidden HTML text is read, and flagged `html.hidden`.
- Equations are read as plain symbols, and flagged. SmartArt, OLE objects and image fills are flagged, not read.
- Two shapes on one slide with the same name share an anchor.
- `ragnaroq convert` saves the pictures of a file that is not a PDF but does not OCR or describe them, as `ragnaroq index` does when engines are on.
- **With `--describe-images`, a file with many pictures gets sentences for only the first few:** as many as the model writes before the file's time limit (`--file-timeout`, 120 seconds by default), at 7 to 16 seconds each on 4 CPUs. Nothing says which were left out.

## Files it does not read

These are listed as skipped, with the reason `unsupported`:

- **Plain text:** `.txt`, `.log`, `.rst`, `.adoc`, `.org`, `.tex`, `.rtf`, and files without an extension.
- **Pictures** that are files of their own: `.png`, `.jpg`, `.tif`, `.bmp`, `.webp`, `.gif`, `.svg`.
- **Office files** of other kinds: the old `.doc`, `.xls` and `.ppt`; OpenDocument `.odt`, `.ods` and `.odp`.
- **Data and settings:** `.jsonl`, `.ndjson`, `.yaml`, `.toml`, `.ini`.
- **Mail:** `.eml`, `.mbox`, `.msg`.
- **Books and notebooks:** `.epub`, `.ipynb`.
- **Source code**, such as `.py` and `.js`, and **archives**, such as `.zip`.

Word, Excel and PowerPoint files with macros and templates (`.docm`, `.xlsm`, `.pptm`, `.dotx`, `.xltx`, `.potx`, `.ppsx`) are skipped too.

## A folder's files

- **Renamed and moved files.** A file is known by its path. When the path changes, the file is read again, OCR included, and all its chunks get new ids. `changes.json` lists the old ones as removed and the new ones as added.
- **Copies.** Each copy of a file is read, and a search can return the same text once for each.
- **Ctrl-C has to be pressed again, very rarely.** With more than one job, an interrupt that comes at the instant at which a page or a file is handed over can leave the run waiting. A second Ctrl-C ends it. The index stays as it was, as with any run that is stopped.

## Titles, chunks and metadata

- **Titles.** The title of a document is its first heading, whatever it says: `Table of Contents`, `Exhibit 10.2` and `SECTION 1. PURPOSE` are the titles of real ones. With no heading, `metadata.json` gives the whole first line, however long, and the chunks have no title.
- **Long chunks and vectors.** The default embedding model reads the first 512 tokens of a chunk. What follows is not in its vector; keyword search still finds it. In the project's own tuning documents that is 3% of the chunks, most of them from tables and spreadsheets.
- The fields that need more understanding (other entities, the topics, the document's own type and its main date) and a language model's second opinion on the plan come in a later release.
- **Names (0.4.1).** Only the few places where a document names its issuer and parties are read, and a strict rule must back each name, so many right names stay proposals and most issuers are missed. [Limits of the names](names.md#limits-of-the-names) has the rest.
- **Chunking and metadata (0.4).** Markdown and HTML ordered-list numbers are not kept, so such a document is not detected as numbered. A plain `X means …` sentence is read as a definition. A definition runs on past a full stop after an abbreviation before a figure (`Acme Inc. 2.4`), before a lower-case word, or over a semicolon, and ends at `Mr.` before a capital. A chunk's `scripts` is the scripts of the whole lines it touches. A sentence break is missed after a single capital before the full stop (`plan B. Next`) and after `etc.`, and dotted acronyms (`U.S. Government`) can give a false one. The finders do not read `5th of January 2026` or a day, month and year joined by hyphens, slashes or dots in words, and give no value to `A$` and `C$` amounts or numbers of over 30 digits. A dash range before a figure or a second currency (`Rs 5-10 lakh`, `Rs 5 - 10 lakh`, `$5-$10 million`) gives its first figure no value, and so does a dash, spaced or not, before a figure that is not a range (`Rs 500 - 2 items`, `Rs 500-2 items`), but a `to` range (`Rs 5 to 10 lakh`) reads as Rs 5, without the scale. A dot-grouped number with three digits after the dot and nothing after them is read as a decimal (`Rs 5.000` is 5), and `1.000,50` gets no value. An anchor that leaves only a little room is repeated on later pieces only above 12 characters of room. [CHANGELOG.md](../CHANGELOG.md) has each, with its cost.
- **Repeated anchors (0.4).** A question, heading or number that a split unit repeats on every piece is repeated only when the room it leaves beside the text holds that text's widest word and at least 12 characters; otherwise it is not repeated and the first piece is packed to `chunk_chars` after it. When an anchor leaves a room near the 12-character floor, each piece of the text under it holds one word or two and repeats the anchor, so the count of chunks grows with that text, without a bound: a 286-character question at `chunk_chars` 300 gives 75 chunks for an answer of 80 words, 495 for 500 words and 1,995 for 2,000 words (590,000 characters of chunk text from a 17,000-character file). Give that file a larger `max_chars` in `ragnaroq.toml`, or shorten the question or heading.

## Search and models

- **Search and serve (0.6).** The server is local only, over stdio. Keyword search splits words in Devanagari and similar scripts at their vowel signs. A folder with no keyword index, such as one last indexed by an earlier release, keeps its index in memory (337 MiB for 50,000 chunks of real text). Vector and hybrid search need `ragnaroq[embed]` and `ragnaroq index --embed`. [serving.md](serving.md#limits) has the rest.
- **The model-backed readers run in CI against fakes only.** The image describer, the third reader and the names reader are tested there with stand-ins for their models; their tests with the real models run only on a machine that holds the model files, and are skipped in CI. Tesseract and EasyOCR run for real in CI. The names model was measured on the held-out sets with the real pinned model ([Measuring the names](names.md#measuring-the-names)).
