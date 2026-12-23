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

New module `src/ragnaroq/furniture.py`, `mark(document, config) -> None`, for PDFs, before the headings are found. A line of the text that is left out is worse than a header that stays, so a line goes only when every check says so. The checks marked as calls come from 36 real documents: the Federal Register, the CFR, a public law, contracts and IRS notices.

- **Where.** The bands are the top and the bottom 12% of a page, and the outer 5% of its width, where a printer sets marks upright **(call)**. A page with no line in its top band is judged by its first line, down to 25%: a book's page printed on a larger sheet **(call)**. Only lines that belong to no table can be furniture.
- **What repeats.** A line's form is its text without case and spaces, each run of digits as one `#`. A `#` at either end is left out, because the page's number changes sides **(call)**. A line goes when its form stands at one height (within 3 points, on scans 12) on at least 3 pages, each at most two after the one before, or on at least half of the pages of a document of 2 to 5 pages and at least 2.
- **What names the chapter.** A line at the height of furniture already found needs only 2 pages. Lines at one height that begin or end with the same two words or more go too, when those words are at least half of most of them, each line is the outermost of its page, and none ends as a sentence does **(call)**.
- **What stays all the same (call).** A line with no white space between it and the text on most of its pages: the first row of a table. A line set 1.3 times larger than the text, unless 80% of the pages have the same words there: slide titles. A line with a changing number that neither counts the pages nor stands in the text: `Schedule 2`. The letterhead of the first page: a header of two lines or more, or one set larger than the text. And a number of four digits or more that stands in no other line is kept once, with its line.
- **Page numbers.** A line that holds nothing but a number of up to 4 digits or a Roman numeral, with or without dashes around it, `Page` before it and `of N` after it, with nothing further out on the page but furniture. The numbers must go up with the pages, on two pages at most two apart. A number that stands alone in a band and is the page's own needs no second page, nor does a line that shows what it is (`Page 1`) in a document of one or two pages. A year needs three pages **(call)**.
- On scanned pages the forms may differ in one letter of ten, since OCR misreads.
- `Line.excluded` becomes `furniture:header`, `furniture:footer` or `furniture:page-number`, and the document gets the flag `pdf.headers-footers` that says how many lines were left out. A document flag that does not block sends no PDF to a person.
- `Config.drop_furniture = True`, `--keep-furniture` on `convert`, `index` and `evaluate`. The setting is in the reading key of PDFs only (`_OF_PDFS`), out of `reading_sha256()`, and in the key of `evaluate`'s cache. `evaluate` does not score a line that is left out, and its words do not count as missed **(call)**.

What is lost: a header of one line whose words stand nowhere else in the document is in `document.json` only. `--keep-furniture` is the way out.

**Paragraphs over a page.** In `export.units`, for PDFs: when the last line of a page that is not left out is body text without closing punctuation, and the first such line of the next page is body text that starts in lower case, their paragraphs are one unit. It has the page of its first line. Closing punctuation is `.`, `!`, `?`, `:`, `;` and their closing quotes and brackets **(call:** a comma and a dash do not close**)**. They stay two when the second begins with the mark of a list (`b)`, `ii.`), when their type sizes differ by more than a tenth (a note at the foot of the page), when their scripts differ, and when only one of them is blocked, which would take the other out of the chunks **(call)**. A page without text is passed over; one that could not be read ends the paragraph. The Markdown writes the comments of the pages that a paragraph reaches after it.

## L3: words divided at the end of a line

One function, in `export/words.py`, used by paragraphs and by the Markdown: `joined(lines, words)` gives the lines of a paragraph that hold text, the range of each to show, and what stands before it. A line that ends in a letter or a digit and a hyphen (`-`, `‐`, `‑` or the soft hyphen), before a line that starts with a letter or a digit, is joined to it without a space. A line that begins the item of a list (`a) `, `1. `) or is in another script is not. Then the first of these that applies decides about the hyphen:

1. A soft hyphen goes, unless soft hyphens stand inside the lines too: then the font has no other **(call)**.
2. It stays before or after a digit, and between a small letter and a capital: `24-hour`, `non-Federal`, `IP-based` **(call)**.
3. It goes when the whole word stands elsewhere in the document more often than the word with its hyphen, and stays when that is the other way round. The halves at line ends are not counted.
4. It stays after a first half such as `self`, `well`, `non`, `half`, `high` or a number from `one` to `ten` **(call)**.
5. It goes in a document that divides words: one where rule 3 lets more hyphens go than stay, or, when it says nothing, where 3 lines and 4% of them end in a hyphen. In any other it stays **(call)**.

Rules 2, 4 and 5 were chosen on the publisher's own text of 8 Federal Register documents, 10 CFR parts and a public law, with the columns of their pages split first: 7,461 line-end hyphens whose word is known. Rule 2 is right for all of its 39, and rule 3 decides 6,640 of the other 7,422 (89%), all rightly. Of the 782 left, keeping every hyphen, as the plan has it, is right for 28, letting every one go for 754, keeping it when both halves stand alone as words elsewhere for 745, and rules 4 and 5 for 769. (The same files cut into documents of one page: rule 3 decides 4,401, one of them wrongly, and rules 4 and 5 are right for 2,985 of 3,021.)

None of the Federal Register documents divides a word (1 line of 100 ends in a hyphen), and the CFR divides one at the end of every fourth line: that is why the document is asked, and not the word. Lines that do not belong together show in the same count. On those pages of the CFR read across their columns, rule 3 decides one hyphen of ten. So when it decides fewer than a quarter of 10 or more, the others are left as they are, with their space **(call)**.

`Para.joins` holds the offset of each join, and a chunk that holds a join without its hyphen lists the rule `chunk.joined-word`, as one with a long sentence lists `chunk.long-sentence`. A line that lacks only its hyphen counts as whole in the chunk's anchors and id. No line's `raw` or `text` changes. This is for PDFs only: in other files a line is a whole paragraph. Words divided inside the cells of a table, and in a heading of two lines, are not joined.

## L4: a scan with a thin text layer

In `pipeline._read_image`, for a page flagged `native.image-backed`, once OCR has read it for the cross-check: count the letters and digits of the OCR lines whose centre lies in no line of the text layer. When there are at least 200, and at least 3 times as many as the text layer has, the page becomes `scanned`. Its lines are the OCR lines. The remaining engines read it too, as they read any scan. The text layer becomes one more reading, `native`, of the OCR lines it lies on. A line of the text layer that lies on no OCR line stays a line of its own. The page gets `native.partial-text-layer` (review).

## L5: footnote marks

In `native.read_page`, for each line: a run of digits, and the commas between them, whose type is at most 0.75 of the line's median size and whose baseline is raised by at least 0.15 of it, is written as superscript digits. It is left alone when it is followed by a slash or `⁄` (the upper half of a fraction), or when nothing stands before it on the line (the note itself). The page gets one flag, `text.superscript`, that says how many marks it has **(call:** on the page, because any flag on a line of a PDF sends it to a person**)**.

- `crosscheck.compare`: superscript digits are not part of a critical token. The other reading agrees when its token is the same, or is the same with the mark's digits after it. The similarity is the better of the two, with and without the marks.
- The finders (`semantic/find.py`) and the search's tokens (`chunkeval/bm25.py`) read a superscript digit as a space, so `2024⁴` holds the year 2024 and the word `2024`. `TOKENS_VERSION` rises: a keyword index is then made again from the chunks.

## L6: headings

In `structure.apply`. A line stands alone when the line before it and the line after it are not of its own kind (bold, capitals, numbered, italic) or a gap of more than 0.6 of a line separates them. The plan's three rules (bold, capitals, numbered), and what else the tuning half shows to be needed, are tuned there and written down in this file before the held-out half is opened. A numbered heading takes its level from its number: `structure.levels` keeps a level that is already set.

## L7: a wrong text layer that nothing checked

New module `src/ragnaroq/plausible.py`, `implausible(texts) -> bool`, from the text alone **(call)**: `policy.decide` can then judge a stored document without anything from the reader. The signal is the share of words in Latin letters, of 3 letters or more, that hold no vowel, on pages with enough of them. The limits are set where they separate the wrong maps (letters shifted, letters exchanged, the glyph numbers of a font without a map) from every page of the open reference PDFs, with room on both sides. When the page is implausible, each text-layer line that no other reader read gets `native.text-implausible` (review), and its message says to index the file with an OCR engine.

## F1: values typed into forms

New module `src/ragnaroq/forms.py`. In the worker, from the page's annotations as pdfplumber gives them **(call:** the plan says pypdf; the worker has the time and memory limits, and knows the page's rotation and crop box**)**.

- A text field or a choice with a value gives one line at the field's rectangle, `source="pdf-form"`. A checkbox or a radio button gives `☑` or `☐`. A button that only does something, a signature, a password field, and a field that is hidden or not shown on screen give none.
- The line follows the text line that stands to its left at its height, or else the one above it, in its own region.
- It is `accepted` when the checks for any text pass: the value is what the file holds, and there is nothing to misread. It has no OCR reading, since the page is drawn without its fields.
- `pdf.form-fields` stays only when a field with a value was not read. A form of the XFA kind gets `form.xfa` (review).

## T2: a table over two pages

`structure.join_tables(document)`, the last step of `structure.apply`: the first thing on a page is a table, the last thing on the page before is one too, nothing but furniture lies between them, they have the same number of columns, and their column edges are within 3 points of each other. In a table without ruled lines (T1) a cell is as wide as its words, so there the words of each column must mostly begin, mostly end or mostly be centred within 3 points of where they do in the other; for the first column, whose rows may be set in, the same left edge is enough too **(call)**.

Word makes every table as wide as the text, so two tables with a page break between them often look like that. So one of these must hold as well **(call)**:

- The later table's first row says the same as the earlier one's: its header stands there again.
- The page cut the rows. The later table's first row, measured to where its next row begins, had no room between the earlier table and the end of its page, and it stands where text begins, at most 36 points lower. Both places come from the pages of that size: text begins at the median of where it begins on them, and a page ends as far down as a quarter of them reach, but not above three quarters of its height. The median would be the wrong measure of the end: most pages of a paper are not full when each of its parts begins on a new page.

Then the later table names the earlier one in `continues`. In `export.units` the tables of such a chain are one unit: the rows of the later parts follow, without a header row that repeats the first one, and each cell and line keeps the page it is on. A part with a blocked line stays a table of its own, because it would take the rows of every page out of the chunks **(call)**. The chunker finds a table's unit by the id of its first part. It makes one summary of a chain. When the chain is longer than `max_chars` it is cut at its pages, each page's rows under the header row, so that no chunk grows with the table **(call)**.

The 36 real documents hold three such tables, all in `rp-24-40.pdf`, none with its header on the second page. All three are joined, and nothing else is. Tables of 30 to 60 rows that reportlab and LibreOffice broke over 3 to 15 pages are joined too, whether or not the header is repeated. So are tables of 50 to 70 rows without ruled lines, read with T1, with numbers at the right, in the middle or at the left of their columns.

Not joined: a table with a line such as "Table 3 (continued)" above its next part; one whose next page holds only rows with fewer columns; and one that is cut within a row where no rule is drawn at the cut, as Chrome does it, because the text of that row then stands outside the table on both pages. Taken for one: two tables that have the same columns, one down to the end of its page and the other at the top of the next, with nothing between them.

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
