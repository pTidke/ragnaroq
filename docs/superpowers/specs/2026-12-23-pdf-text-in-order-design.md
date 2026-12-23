# PDF text in the right order

Status: design for the first part of Phase 2 of the [audit's plan of action](../plans/2026-12-10-audit-plan-of-action.md), release 0.7.0: packages L1 to L7, T1, T2, F1, A2, the PDF part of M2, and the layout set of E5. The plan says what is wrong today and how each package is judged. This file says how they are built. Choices the plan left open are marked **(call)**.

## Intent

The text of a PDF comes out in the order in which a person reads it, without what only the layout added: running headers, page numbers, hyphens at line ends, footnote marks stuck to numbers. What the reader cannot be sure of is flagged.

## What must not happen

- A page of one column changes: its lines, their order or their text. The reference PDFs of one column are compared with 0.6.2's output line by line.
- Two columns that are still read across are `accepted`.
- Anything leaves `document.json`. A line that is left out of the chunks is still there, with its place and the reason.
- A word, a number or a heading is repaired without a trace.
- A format other than PDF reads differently, apart from what L5 changes for text read from images.
- A page takes noticeably longer. Finding the columns of a page must cost less than drawing it.

## Order of the steps

`native.read_page` runs in the worker process, one page at a time. The other steps see the whole document, in the main process:

1. `native.read_page`: ruled tables, then `layout.regions`, then the lines of each region, footnote marks, the values of form fields.
2. `pipeline._read_image`: the OCR readings; a scan with a thin text layer becomes a scan (L4).
3. `structure.apply`: first `furniture.mark` (L2), then headings (L6), paragraphs, and `structure.join_tables` (T2). Everything that calls `structure.apply` gets all of it, `evaluate` too.
4. `policy.decide`: only this sets a verdict. It can run again on a stored document, so whatever it goes by is in the document.
5. Units, paragraphs and chunks: the joins over a page (L2, T2) and over a line (L3). They change no line.

## What the document gains

`SCHEMA_VERSION` becomes `0.7.0`. All new fields have defaults, so an older `document.json` still loads.

| Field | Meaning |
| --- | --- |
| `Reading.columns: int = 1` | In how many blocks, side by side with a wide gap, this reader found the text (L1). |
| `Table.borderless: bool = False` | The table was found by its spacing, not by ruled lines (T1). |
| `Table.continues: str \| None = None` | The id of the table on an earlier page that this one goes on (T2). |
| `Source.properties: Properties \| None = None` | What the file says about itself (M2). |

A PDF line's `source` can be `pdf-form` (F1).

## L1: columns and sidebars

New module `src/ragnaroq/layout.py`, pure functions over boxes, without pdfplumber.

**Pieces.** A page's upright characters are grouped by their baseline (within 1 point), and each group is cut where the white space between two visible characters is wider than 0.6 of the type size. Such a piece has a box, a number of words, a type size and its characters. Spaces belong to the piece before them and never make a gap narrower. This does not go through pdfplumber's lines **(call)**: they take text whose tops lie within 3 points of each other for one line, and in three columns with different line steps that chains lines of the same column together and mixes their letters.

A ruled table counts as one piece, so nothing cuts through it.

**Gutters.** A gutter is a blank upright band between pieces. It must run beside at least 3 lines on each side, and be at least 12 points wide, or at least 8 points wide where it runs beside at least 8 lines **(call:** the plan says 12; justified journals set 12 points, and a box is easily a fraction of a point wider than its column**)**. The band ends where a piece crosses it, so a title over two columns ends the gutter below it.

**Text columns or not.** A gutter separates text columns when each side has at least 4 lines, with a median of at least 4 words. When one side is smaller or narrower, it is an aside (a sidebar, notes in the margin) if the other side passes, it has at least 3 lines, and its lines do not belong to the lines beside them: fewer than half stand on the same baseline as a line of the other side, or its type is at least 15% smaller **(call)**. Everything else is left as it is today, read across: numbers in front of their items, a contents list and its page numbers, labels and their values, addresses side by side.

**Order.** What stands above the gutter, then the left side, then the right side, then what stands below; each part is cut again in the same way. An aside is read in its place from left to right as well.

**Lines.** On a page where no gutter was found, the lines are those of `page.extract_text_lines`, as today, so nothing about the page changes. Otherwise each region's characters are given to the same function by themselves.

**Paragraphs.** A line that stands higher on the page than the one before it starts a new column. It goes on with the paragraph only if the line before has no closing punctuation and it starts in lower case, as over a page break.

**A second opinion.** `OcrLine` gains `block`, Tesseract's block number, and `None` for an engine that has none. When the OCR lines in a text-layer line's box come from two or more blocks, with a gap of at least twice the line's height between them, the reading's `columns` is their number, and the policy flags the line `layout.merged-columns` (review). Lines of a table are left out of this, since they are flagged already.

## T1: tables without ruled lines

In `layout.py` as well, on what L1 did not divide. A grid is a run of at least 3 rows, at most 2.5 line steps apart, whose pieces leave the same blank bands free, so that there are at least 3 columns, and at least 60% of the rows fill the same number of them. The cells come from the bands found **(call:** the plan names pdfplumber's text strategy, which guesses its columns from single letters and cuts words; the bands are known already**)**.

It is not a table when it is a contents list (the last column holds only page numbers that never go down, beside one column of titles), or when the median cell of any column but the first holds more than 12 words (`SENTENCE_WORDS`): that is prose set in a grid.

The lines are not changed: a row stays one line, with role `table`. The table gets `borderless=True`, and the policy adds `table.borderless` (review) to `table.structure-unverified`.

## L2: running headers, footers and page numbers

New module `src/ragnaroq/furniture.py`, `mark(document, config) -> None`, for PDFs, before the headings are found.

- The bands are the top and the bottom 12% of a page. Only lines in them that belong to no table can be furniture.
- A line's form is its text without case and spaces, each run of digits as one `#`. A line whose form stands in the same band on at least 3 pages, or on at least half of the pages of a document of 2 to 5 pages and at least 2, is furniture.
- A line within 3 points of the height of furniture already found, in the same band, whose form stands on at least 2 pages, is furniture too: a header that names the chapter.
- A page number is a line in a band that holds nothing but a number of up to 4 digits or a Roman numeral, with or without dashes around it, `Page` before it and `of N` after it, with nothing further out on the page but furniture. When the document has 3 pages or more, the numbers must go up with the pages on at least 2 of them.
- On scanned pages the forms may differ in one letter of ten, since OCR misreads.
- `Line.excluded` becomes `furniture:header`, `furniture:footer` or `furniture:page-number`, and the document gets the flag `pdf.headers-footers` that says how many lines were left out. A document flag that does not block sends no PDF to a person.
- `Config.drop_furniture = True`, `--keep-furniture` on `convert`, `index` and `evaluate`. The setting is in the reading key of PDFs only (`_OF_PDFS`), out of `reading_sha256()`, and in the key of `evaluate`'s cache.

**Paragraphs over a page.** In `export.units`, for PDFs: when the last line of a page that is not left out is body text without closing punctuation, and the first such line of the next page is body text that starts in lower case, their paragraphs are one unit. It has the page of its first line. Closing punctuation is `.`, `!`, `?`, `:`, `;` and their closing quotes and brackets **(call:** a comma and a dash do not close**)**.

## L3: words divided at the end of a line

One function, in `export`, used by paragraphs and by the Markdown: `joined(lines, words)` gives the text of a paragraph's lines and the span of each. A line that ends in a letter and a hyphen (`-`, `‐` or the soft hyphen), before a line that starts with a lower-case letter, is joined to it without a space. The hyphen goes when the whole word stands elsewhere in the document, and stays when the word stands elsewhere with its hyphen. A soft hyphen always goes.

With neither, the plan keeps the hyphen. The publisher's own text of the layout set tells how often that is right, so the rule for this case is chosen by measurement, on the tuning half **(call)**.

`Para.joins` holds the offset of each join, and a chunk that holds a join without its hyphen lists the rule `chunk.joined-word`, as one with a long sentence lists `chunk.long-sentence`. No line's `raw` or `text` changes. This is for PDFs only: in other files a line is a whole paragraph.

## L4: a scan with a thin text layer

In `pipeline._read_image`, for a page flagged `native.image-backed`, once OCR has read it for the cross-check: count the letters and digits of the OCR lines whose centre lies in no line of the text layer. When there are at least 200, and at least 3 times as many as the text layer has, the page becomes `scanned`. Its lines are the OCR lines. The remaining engines read it too, as they read any scan. The text layer becomes one more reading, `native`, of the OCR lines it lies on. A line of the text layer that lies on no OCR line stays a line of its own. The page gets `native.partial-text-layer` (review).

## L5: footnote marks

In `native.read_page`, for each line: a run of digits, and the commas between them, whose type is at most 0.75 of the line's median size and whose baseline is raised by at least 0.15 of it, is written as superscript digits. It is left alone when it is followed by a slash or `⁄` (the upper half of a fraction), or when nothing stands before it on the line (the note itself). The page gets one flag, `text.superscript`, that says how many marks it has **(call:** on the page, because any flag on a line of a PDF sends it to a person**)**.

- `crosscheck.compare`: superscript digits are not part of a critical token. The other reading agrees when its token is the same, or is the same with the mark's digits after it. The similarity is the better of the two, with and without the marks.
- The finders (`semantic/find.py`) and the search's tokens (`chunkeval/bm25.py`) read a superscript digit as a space, so `2024⁴` holds the year 2024 and the word `2024`. `TOKENS_VERSION` rises: a keyword index is then made again from the chunks.

## L6: headings

In `structure.apply`. A line stands alone when the line before it and the line after it are not of its own kind (bold, capitals, numbered, italic) or a gap of more than 0.6 of a line separates them. The plan's three rules (bold, capitals, numbered), and what else the tuning half shows to be needed, are tuned there and written down in this file before the held-out half is opened. A numbered heading takes its level from its number: `structure.levels` keeps a level that is already set.

## L7: a wrong text layer that nothing checked

New module `src/ragnaroq/plausible.py`, `implausible(texts) -> bool`, from the text alone **(call)**: `policy.decide` can then judge a stored document without anything from the reader. When a page is implausible, each text-layer line that no other reader read gets `native.text-implausible` (review), and its message says to read the file with an OCR engine.

The plan's signal, the share of words without a vowel, does not separate: a random exchange of letters leaves one page in sixteen with no more such words than a real page has. Letters that stand side by side do **(call)**. A page is implausible when one of these shares is over its limit:

| Share | Real pages, highest | Program text and data, highest | Limit | Wrong maps |
|---|---|---|---|---|
| Pairs of letters that are not among the 150 most common of 34 languages, in the different words of four letters or more | 0.29 | 0.46 | 0.5 | medians 0.73 to 0.85 |
| Marks such as `!"#$%`, where two characters that are not digits stand together | 0.06 | 0.52 | 0.6 | median 0.96 for a font whose codes start at `!` |
| Accented letters, of all Latin letters | 0.31 | 0 | 0.7 | 1.0 for Cyrillic, Greek, Hebrew, Arabic or Thai read as Western letters |

A page with fewer than 60 pairs, some twenty different words, is not judged. A word with a digit in it counts only when it stands on the page more than once, as a code does not.

Measured on 938 pages of 55 open PDFs (contracts, IRS notices, forms and publications in English, Spanish and Vietnamese, laws in one to three columns), on 270 pages of program text and data, and on the Declaration of Human Rights in 310 languages with Latin letters. No real page is flagged. Seven wrong maps of the 789 pages in English and Spanish with enough words (the next letter, the third letter on, glyph numbers, letters exchanged, letters and digits exchanged, codes given by first use from `!` and from `A`) are missed on 11 of 5,523 pages, where few words are left, and 400 random exchanges on 40 of 3,200. Hindi typed in an old font that draws it from Latin letters (Kruti Dev) is caught too. Pages of protein sequences or of share symbols alone are flagged, and so is Mam, a language of Guatemala (0.504).

## F1: values typed into forms

New module `src/ragnaroq/forms.py`. In the worker, from the page's annotations as pdfplumber gives them **(call:** the plan says pypdf; the worker has the time and memory limits, and knows the page's rotation and crop box**)**.

- A text field or a choice with a value gives a line for each line of the value, at the field's rectangle, `source="pdf-form"`. A checkbox or a radio button gives `☑` or `☐`. A button that only does something, a signature, a password field, and a field that is hidden or not shown on screen give none.
- The line follows the text line that stands to its left at its height, or else the one above it, in its own column.
- A text line is divided at the fields between its words **(call)**: `Insured? ☐ Yes ☑ No`. A value after the whole line would mislead: in `a … ☑ b … ☑ c … ☐`, the box of each answer seems to belong to the next one. The parts keep the top and the bottom of the line, and none is a heading. An engine reads such a row as one line, so its reading is divided too, by the letters that the two have in common (`forms.apart`), and each part is checked against its own share.
- In a table, the value also goes between the words of its cell, since a table is shown and cut by its cells.
- It is `accepted` when the checks for any text pass: the value is what the file holds, and there is nothing to misread. It has no OCR reading, since the page is drawn without the fields that were read. The printed square of a box to tick is painted out too, since an engine reads it as a letter; one that stands on a picture stays.
- On a scan the values are put among the lines that OCR read (`forms.woven`). No engine says where the words of a line stand, so none is divided there: the values at its height follow it, and the page gets `form.inside-line` (review). An empty box on a scan is flagged `form.empty-on-scan`, since a mark made by hand is only in the picture.
- `pdf.form-fields` stays only where a value was not read. It is a flag of the page now, and counts them by reason; those on no page are counted in a flag of the document. A form of the XFA kind gets `form.xfa` (review).

Measured on eleven open IRS forms filled in with made-up values: each of the 1,211 values and marks that were read is what a viewer draws in its field, and the only other thing a viewer draws is the text of a button. On six of them, Tesseract confirms 65% of the characters of the text layer, and 52% before, when the values were drawn with the page. The values take 25 to 50 ms on a page with 70 to 105 of them.

## T2: a table over two pages

`structure.join_tables(document)`: the first table of a page continues the last table of the page before when nothing but furniture lies between them, they have the same number of columns, and their column edges are within 3 points of each other. It gets `continues`. In `export.units` the tables of such a chain are one unit: the rows of the later parts follow, without a header row that repeats the first one, and each cell and line keeps the page it is on. The chunker finds a table's unit by the id of its first part.

## M2 and A2: what the file and the engine say of themselves

`src/ragnaroq/properties.py`: title, author, subject, created, modified, language, producer, from the information dictionary, the XMP and the catalogue's `/Lang`. Dates are ISO 8601. A value is a single line of at most 1,000 characters. XMP over 1 MB, or with a document type of its own, is not read. An entry that cannot be read is left out, and never fails the file. Nothing uses them yet: they are candidates, for the titles of a later release.

`TesseractCli.data(languages)` gives the SHA-256 of each language's data file. It goes into `engine.components` as `ocr:tesseract:eng` and into the engine's identity in the reading key and in the key of `evaluate`'s cache. The comparison of `tessdata_fast` with `tessdata_best` is left out of this release **(call)**: it changes no output, and it needs files from a site this work cannot reach.

## The layout set

`references/layout/`, with its own README: a tuning half and a held-out half, each with about 15 generated pages and 10 real ones, whose order and headings come from the drawing or from the publisher's own text, never from this reader. `ragnaroq evaluate --layout` scores a half. The held-out half was made by someone who does not write the rules. It is scored once, when the rules are frozen.

The gate of 0.7.0:

- order at least 0.98 on the held-out half;
- at least 95% of its headings found, and at most 5% of the lines called headings are not;
- no false table on its text pages;
- no line changed on the reference PDFs of one column, apart from what a package names;
- the published accuracy on the IRS scans and the code table not worse.

A number that misses its goal is published as it is, and the owner decides.
