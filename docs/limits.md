# Known limits

What this version does not do, or does not do well. Each part of the docs has its own list too: [how it decides](how-it-works.md#how-it-decides) (the readers and the rules), [chunking](chunking.md#known-limits), [names](names.md#limits-of-the-names) and [search and serve](serving.md#limits). [status.md](status.md) gives the state of each part.

## Pages of a PDF

The rules check that the words of a line are right, not that the lines are in the right order or belong to the text. So the lines below can be `accepted`, unless an entry says otherwise.

- **Columns.** Columns, sidebars and blocks of short lines are read one after the other ([the order of the text](how-it-works.md#the-order-of-the-text-on-a-page)), but not everywhere. On pages that no rule was made for, one pair of neighbouring lines in twenty was out of order ([the scores](evaluating.md#the-layout-reference-set)). Short lines that stand level with each other are read straight across when nothing shows that they are no rows of a table: two addresses with no label above them, two lists of words in no order, or two columns of short sentences, one to a line. So are fewer than three lines beside each other, and the cells of a table without ruled lines that hold several lines each. The lines of two such columns alternate, or stand in one line. With Tesseract, a line that runs over two columns is flagged `layout.merged-columns`.
- **Headers, footers and page numbers** are left out of the chunks when they repeat over the pages at the same place ([the rules](how-it-works.md#running-headers-and-footers)). What only they say stays once, but for a year or a short number: of `Circular No. 7 of 2026` on every page, `7` can be in `document.json` only. `--keep-furniture` keeps all these lines. A header stays in the text when it stands on one page only, at another place on each page, or with something new on most pages, such as a total that is carried over. A paragraph that runs over that page is cut in two.
- **Words divided at the end of a line** are joined in the chunks. Whether the hyphen belongs to the word is a guess where the document does not write the word elsewhere: about one in eighty of those was wrong on the public documents that we counted, such as `reexamine` for `re-examine`. A word divided in a table's cell or in a heading of two lines stays divided.
- **Footnote marks.** Only raised digits are told from the text. A raised letter or sign (`2024a`, `2024*`) stays a part of the word before it, and so does a raised digit after a space. A mark of two digits after an amount below 1,000 is taken for its cents. On a scan, OCR reads a mark as it likes, often as a plain digit: `20244`.
- **A wrong text layer.** Some PDFs give other letters than they show. The OCR cross-check flags the lines that it reads differently. With no OCR engine, a page whose letters make no words is flagged `native.text-implausible`. A few wrong letters among right ones, a page with fewer than some twenty different words, wrong digits, and digits in the place of letters are not noticed, and `--trust-native` accepts them.
- **Headings.** Which lines are headings is judged by how they look and stand ([the rules](how-it-works.md#which-lines-are-headings)), and the rules are wrong more often than those for the order. On pages that they were not made for, one heading in six was missed, on government publications one in three, and nearly one line in five that was called a heading was none ([the scores](evaluating.md#the-layout-reference-set)). The labels of a form, a list of trade marks in capitals, a figure in large type such as `11.4 million` and a line such as `Exhibit 10.1` can be taken for headings. A numbered heading that runs over two lines, in the type of the text, is missed, and so are a line in italics above a list of short lines and a heading that differs from the text by its colour only. Two or three bold words above a short line at the very end of a document are taken for the name of the person who signs it. On a scan the size and the kind of the type are not known, so only capitals and numbers make a heading there. Sections, titles and the choice of a chunking strategy depend on the headings.
- **Forms.** What was typed into the fields of a form is read, and what was not is counted by the flag `pdf.form-fields` ([the rules](how-it-works.md#how-it-decides)). A signature is not checked. Of a form of the XFA kind only the fields on its pages are read, not its XML (`form.xfa`). A field without a printed label is given without its name. A label that is printed under its field, and one of several labels in a row above several rows of fields, are not matched to their values: these follow the line before them.
- **Pictures and charts** are not read or described. The words along the axes of a drawn chart are read as lines of text.
- **Very large pages.** A page is drawn for OCR with at most 16 million pixels. One that would have under 100 dots per inch then (from about 40 by 40 inches) is not drawn, and is flagged `render.too-large`: a scan is blocked, and a text layer is not cross-checked.

## Tables in a PDF

- **A table always needs a person.** Every line in a PDF table is flagged (`table.member`), however clean it is, so a PDF with a table is always listed as `review`.
- **Tables without ruled lines** are found by their spacing, when they have at least three rows and three columns. One with two columns is read as lines of text: row by row where the cells are sentences or begin with a capital or a number, else one column after the other. So is one whose cells hold sentences, or stand under each other neither at their edges nor at their middle. Two cells with less than 0.6 of the type size between them are read as one.
- **Shaded rows.** A table without ruled lines in which every second row is shaded is not found as one table: each shaded row is a table of its own, and the rows between them are lines of text. No row is lost.
- **A table that runs over pages** is one table in the chunks when its next part has the same columns, begins the page, and repeats the header or was cut by the end of the page. It stays two when a line such as "Table 3 (continued)" stands between, or when the next part has fewer columns; then the first row of the second part is taken for a header. Two tables with the same columns, one down to the end of its page and the other at the top of the next, are taken for one.
- **Tables on scanned pages** are not found.
- PDF tables are one chunk each, not cut into rows. One that runs over pages and is longer than a chunk may be is cut at its pages, each part under the header row.
- A real PDF table that pdfplumber finds as a single column, and a blank worksheet whose rows hold one instruction sentence each, are read as text, not as tables. A numbered clause set as two cells side by side (the number, then its text) stays a table, and so does prose in a grid in a script written without spaces between words.

## Scans

- **Columns on a scan.** The lines that OCR finds are put in rows, from left to right. Where it finds the lines of two columns level with each other, they alternate.
- **A scan with some real text**, such as a download stamp or an e-filing header, is read as a scan when OCR finds much more text than the layer has. With no OCR engine, or with less than 200 characters outside the layer, only the text layer is read, and it can be accepted. The only sign is then the flag `native.image-backed` on the page in `document.json`.
- **Turned scans.** A sideways or upside-down page gives nonsense. It is flagged, never accepted, but flagged text is searched too. A tilt of a few degrees does no harm; at 7 degrees, words are lost.

## Other files

- **Web pages.** Menus, headers and footers are read as text, and can end up in the chunks. The text of a `<pre>` element is one line, however long it is, so its citation is the whole element.
- **XML** that declares entities is refused, and listed as `failed`.
- **Raised and lowered text.** In Word, PowerPoint, Excel, HTML and Markdown a raised number right after a word or a number is written in superscript digits. Whatever else is raised stays where it is: a letter or a sign (`2024a`, `2024*`), a number in brackets (`2024[1]`), and a number after a space. A lowered number is written in subscript digits where it would run into a number, right after a digit or right before one: `5₁₀` and `log₂8`. One that touches no digit stays where it is (`H2O`), and so does whatever else is lowered. A fraction right after a whole number is written with its halves as the file sets them, `2¹⁄₂`; by itself it stays plain, `1⁄2`. On a slide only what a run says of itself counts, and in a cell only the runs of its text. On the page of a PDF a lowered digit and the halves of a fraction are read in place, and so is a power right before a slash: `510`, `21⁄2`, and `106/s` for 10⁶/s. All of these lines are `accepted`.
- **Fonts with codes of their own.** In Symbol, Wingdings, Webdings and fonts like them a code draws another sign than the character that Unicode has there: the code of `m` draws `μ` in Symbol. A Word or PowerPoint file is read by the font. A font is such a one by its name, or when the file gives it the character set of symbols: Word in its table of fonts, a slide on the run.
  - **Symbol is read.** Unicode and Adobe each publish what the codes of Symbol are, and the table here is theirs, which gives a character for 160 of its codes: `5 mg` with its `m` in Symbol reads `5 μg`, and a `×` that Word takes from Symbol by its code (`w:sym`) reads `×`. These lines are `accepted`.
  - **The rest is marked.** A sign that the table gives no character for, and every sign of another such font, is written as `�`: a tick of Wingdings, typed as `ü`, reads `�`. In Symbol these are the pieces of tall brackets, and `®`, `©` and `™`, which both tables keep apart from Unicode's by their cut. The line is flagged `docx.symbol` or `pptx.symbol`, which names the font and the code, and `encoding.unmapped`, and is not accepted.
  - **Not every font is seen.** In Word the font of a run is the one that the run names, or its style, the style of its paragraph, the defaults of the file or the theme. The fonts of a table's style are not read, nor the hint that sends some characters to the font for East Asian text. On a slide only the font that a run names for itself counts: a letter that is in Symbol by its shape, the layout or the master reads as the letter. Excel and HTML are not read by the font at all: a cell in Wingdings that holds `ü` reads `ü`, and `<font face="Symbol">m</font>` reads `m`. All of these lines are `accepted`.
- **Hyphens of Word.** An optional hyphen is left out, and a hyphen that never breaks is read as a plain hyphen.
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

A PDF with a page whose `/CropBox` names an object that does not exist is refused whole (`The PDF could not be opened`), though other programs show it.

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
