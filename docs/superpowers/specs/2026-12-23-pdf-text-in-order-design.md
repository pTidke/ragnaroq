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

`SCHEMA_VERSION` becomes `0.7.0`. All new fields have defaults, so an older `document.json` still loads. The form of a chunk does not change, so chunks get a stamp of their own, `CHUNK_VERSION`, which stays `0.4.2` **(call)**.

| Field | Meaning |
| --- | --- |
| `Line.italic: bool = False` | The whole line is set in italic type (L6). |
| `Reading.columns: int = 1` | In how many blocks, side by side with a wide gap, this reader found the text (L1). |
| `Table.borderless: bool = False` | The table was found by its spacing, not by ruled lines (T1). |
| `Table.continues: str \| None = None` | The id of the table on an earlier page that this one goes on (T2). |
| `Source.properties: Properties \| None = None` | What the file says about itself (M2). |

A PDF line's `source` can be `pdf-form` (F1).

## What is read again

`READING_VERSIONS["pdf"]` is 3 and `CHUNKING_VERSION` 4. All four `RULE_VERSIONS` and `Policy.version` are 0.7, the one for exact text too: L5 changes the check of dates, which judges every kind of text (`31⁴ May 2020` was flagged). So every file is read again once, not only cut again **(call:** the plan reads only PDFs and files with images again**)**. A reading by 0.6.1 or older can no longer be told to be up to date, and the code that did so is gone.

Two things keep that cheap. What the names model said of a file is kept when the file is read again, and counts as long as the model would be shown the same text. And a run that goes on after one that was interrupted reads only the files that one did not come to.

## L1: columns and sidebars

New module `src/ragnaroq/layout.py`, pure functions over boxes, without pdfplumber.

**Pieces.** A page's upright characters are grouped by their baseline (within 1 point), and each group is cut where the white space between two visible characters is wider than 0.6 of the type size. Such a piece has a box, a number of words, a type size and its characters. Spaces belong to the piece before them and never make a gap narrower. This does not go through pdfplumber's lines **(call)**: they take text whose tops lie within 3 points of each other for one line, and in three columns with different line steps that chains lines of the same column together and mixes their letters.

A ruled table counts as one piece, so nothing cuts through it. So does a table without ruled lines (T1) that stands across a gutter.

The words of a justified line can stand further apart than 0.6 of the type size. Pieces side by side are one piece again when together they fill a width that at least two other lines of four words or more have, the white between them is even (within 1 point, at most 4 times the type size), and they are mostly letters. *(second round)* None of them may fill a width of its own that another line has too: those are the lines of justified columns under a wide paragraph. *(review)*

**Gutters.** A gutter is a blank upright band between pieces. It must run beside at least 3 lines on each side, and be at least 12 points wide, or at least 8 points wide where it runs beside at least 8 lines **(call:** the plan says 12; justified journals set 12 points, and a box is easily a fraction of a point wider than its column**)**. The band ends where a piece crosses it, so a title over two columns ends the gutter below it, and so does a drawn line of at least 36 points. A line that sticks out into a gutter found elsewhere on the page stays in its column.

**Text columns or not.** A gutter separates text columns when both sides are running text:

- at least 4 lines, with a median of at least 4 words. A line counts as long as its longest piece, so the cells of a table side by side are no long line;
- at least 30% of its lines end a sentence or go on in the next one. The lines of an address, of a place to sign or of a contents list do neither.

Once such a gutter is known on a page, a few lines on both sides of it are columns too, above or below a table.

When only one side is running text, the other is an aside, which is a text of its own, if

- it is set in type of at most 0.85 of the text's (a note in the margin, of any number of lines), or
- it has at least 3 lines, of which fewer than half stand on the baseline of a line of the text (a sidebar).

Two sides are also apart when the type of one is at most 0.6 of the other's: a title beside something small.

The words in a picture beside a paragraph, such as TIP, are read before it: at most 2 lines of at most 2 words, in type that differs so much, or beside the middle of a paragraph whose text runs on past them. They may stand as close as 4 points.

**Blocks that are no running text** *(second round)*, such as addresses, places to sign, lists and price tables, are divided when something shows that their lines are no rows:

- *Twins*: both sides begin level with a label that stands alone and ends in a colon (`Bill to:`, `Ship to:`), or at least two level lines of the two sides begin with the same number, bullet or first word, or hold a telephone number or a mail address each. A date that a row gives twice is no such number. *(review)*
- *A list that goes on*: the numbers or the alphabet of at least 5 entries run on from the foot of the left side to the head of the right one.
- *Tables with the same columns* on both sides: they stand as far apart, hold numbers written in the same way (`0.0`, but not `0`), and have the same words over them, if any. *(review)*
- *No rows*: fewer than half of the lines of the shorter side stand level with one of the other, neither by a small constant step of the feet or the tops (a value set a little lower than its label) nor because the cells of a row are centred on each other.
- One side begins in much larger type, and the lines under that are no rows with those of the other. *(review)*

Rows of labels and values at the head or the foot of such blocks, with more white between than usual, are no part of them: the terms of a contract over two places to sign, or the number and the date of an invoice under its addresses. They are lines whose labels end in a colon and whose values have no label of their own, or at least 3 whose labels have at most 5 words and no digit, with no twins, list or table among them. A list or a table that goes on from the left side to the right has no such rows. *(review)*

Two level blocks with nothing of this are read across **(call)**. The first draft divided them below 80% level lines, and took the values of real contracts from their labels.

A gutter that would cut the numbers of a list from its items is none.

**Headings in the margin** *(second round)* are regions of their own, read before the text beside them: at least two on a page, at one place, larger, bold or in capitals where the text is not, of at most 5 words, each level with the first line of a text of 3 lines or more on average, that does not go on from it, and with nothing else in that margin. A number of an item, a label with a colon and a term that its definition goes on from are none.

Everything else is read across, as before: numbers in front of their items, a contents list and its page numbers, labels and their values.

**Pairs.** Two sides of running text are still read across when their lines are rows of two cells, such as a fault and its remedy, or a question and its answer:

- *of one line each*: at least 80% of the lines of each side stand level with one of the other, and at least 90% of them end a sentence or stand above one that begins something new;
- *of several lines*: the same wide white divides both sides into at least 3 groups that begin level, 90% of the groups are units in the same sense, and the groups of the two sides are not all of the same length. Paragraphs of one length stand level in two columns of text as well. Each row is then read whole, its left cell first.

Two lists whose items each have a mark or a number are columns.

**Labels.** Small type beside the text is a set of labels, and read across with it, when it is at least 2 single lines with white between them, and more than half of them stand level with a line that begins something (labels on the left) or ends something (on the right). A note in the margin stands anywhere.

**Order.** What stands above the gutter, then the left side, then the right side, then what stands below; each part is cut again in the same way. An aside is read in its place from left to right as well. In the second round came three exceptions: lines of the right side that end above the start of the left one are read first, such as a date at the top right; a line at the foot of the page that both sides end level with is read last; and a heading at the foot of the left side goes with what follows below the gutter. Beside running text it does so only when no text stands under it: else the right side goes on from there *(review)*.

**Lines.** On a page where no gutter was found, the lines are those of `page.extract_text_lines`, as today, so nothing about the page changes. Otherwise each region's characters are given to the same function by themselves.

**Work.** A page made to have very many bands would take minutes. The search counts its steps, and a page that needs more than a million is read across.

**Paragraphs.** A line that stands higher on the page than the one before it starts a new column. It goes on with the paragraph only if the line before has no closing punctuation and it starts in lower case, as over a page break.

**A second opinion.** `OcrLine` gains `block`, Tesseract's block number, and `None` for an engine that has none. When the OCR lines in a text-layer line's box come from two or more blocks, with a gap of at least twice the line's height between them, the reading's `columns` is their number, and the policy flags the line `layout.merged-columns` (review). A part of one word is no column: Tesseract gives the number of an item a block of its own **(call)**. Lines of a table are left out of this, since they are flagged already.

Not solved: level blocks of short lines with nothing that shows that they are no rows, such as two addresses without a label, and tables without ruled lines whose cells hold several lines each. They are read across. The lines of a scan are read across as well, row by row, as OCR gives them.

## T1: tables without ruled lines

In `layout.py` as well, on what L1 did not divide. A grid is a run of at least 3 rows, at most 2.5 line steps apart, whose pieces leave the same blank bands free, so that there are at least 3 columns, and at least 60% of the rows fill the same number of them. The cells come from the bands found **(call:** the plan names pdfplumber's text strategy, which guesses its columns from single letters and cuts words; the bands are known already**)**.

- *A row* stands on one baseline, within 0.2 of the type size. Small characters raised above it or hanging below it belong to it (`CO₂`), and so does a part of the line that stands a little higher or lower, when the two share more than 0.4 of their height and do not stand above each other. When more than 40% of the rows are such, they are the lines of columns with different line steps, and no table.
- *A label over several columns* has no say in where the columns are. A caption or a heading over two columns is a line above the table. Inside it, up to 2 rows one after the other may have such a label (a total, the name of a part): they belong to the table when the row after them stands in the columns of those before.
- *Rows with one cell* at either end are text around the table, and the columns are worked out again without them.
- *The sign of a currency* is one with the number after it, however far away.
- *A ruled table* between two rows ends the table. Rows that are shaded in turn are therefore not one table: each shaded row is a ruled table of its own, as in 0.6.2, and the others are lines of text.

It is not a table when

- it is a contents list: the last column holds only page numbers that never go down;
- the median cell of any column but the first holds more than 12 words, or that of every column at least 4: prose set in a grid;
- the cells of a column after the first do not stand under each other: fewer than 60% start, end or are centred within 1.5 points;
- a column holds mostly labels that end in a colon: a form, or places to sign;
- all columns hold 2 words or more and start and end alike: an index, or names;
- the type of one column is at most 0.6 of another's.

The lines are not changed: a row stays one line, with role `table`. A line that stands in the box of the table, but not wholly in its cells, stays a line of text, since only the cells of a table are written. The table gets `borderless=True`, and the policy adds `table.borderless` (review) to `table.structure-unverified`.

## L2: running headers, footers and page numbers

New module `src/ragnaroq/furniture.py`, `mark(document, config)`, for PDFs, before the headings are found. A line of the text that is left out is worse than a header that stays, so a line goes only when every check says so. The checks marked as calls come from 36 real documents: the Federal Register, the CFR, a public law, contracts and IRS notices.

- **Where.** The bands are the top and the bottom 12% of a page, and the outer 5% of its width, where a printer sets marks upright **(call)**. A page with no line in its top band is judged by its first line, down to 25%: a book's page printed on a larger sheet **(call)**. Only lines that belong to no table can be furniture.
- **What repeats.** A line's form is its text without case and spaces, each run of digits as one `#`. A `#` at either end is left out, because the page's number changes sides **(call)**. A line goes when its form stands at one height (within 3 points, on scans 12) on at least 3 pages, each at most two after the one before, or on at least half of the pages of a document of 2 to 5 pages and at least 2.
- **What names the chapter.** A line at the height of furniture already found needs only 2 pages. Lines at one height that begin or end with the same two words or more go too, when those words are at least half of most of them, each line is the outermost of its page, and none ends as a sentence does **(call)**.
- **What may change in it (call).** Numbers, and the words after or before the shared ones, are what changes in such lines. A line goes only when what changes in it is
  - the number of the page, shown as one: after a word for page, in a footer with zeros before it, as a printer or a stamp counts (`Frm 00082`, `ABC-000123`), or at an end of the line and set apart from the words by a sign of its own (`|`, a dash, a bullet) or by wide white space, which is when the line takes more than 1.5 times the room of its words. It counts with the pages, and is no year and no part of a date;
  - or what a heading of the text says too: a line that stays and says just that, with or without a label before it (`Chapter 2: Berths`), or one that begins with the number of the section (`200.307 Berths`);
  - or what the line of the page before said already; for a footer, that of the page after.

  Any other line has news. When more than half of the lines have, they are no header, and all stay as text, in which a heading can be found: `Schedule 2`, `Amount due: 1,204`, the titles of two price lists. Otherwise the first line that says a thing stays, as plain text.
- **What stays all the same (call).** What somebody typed into a form (F1). A line with no white space between it and the text on most of its pages: the first row of a table. A line set 1.3 times larger than the text, unless 80% of the pages have the same words there: slide titles. The letterhead of the first page: a header of two lines or more, or one set larger than the text.
- **What only a header says stays once (call).** That is, first, a text that does not run through the document, from its first page to its last one under 80% of the pages, and that no heading says: the name of a chapter, or of the person whom the page is about. (A line on every second page counts for two.) And, second, a word of three letters or more, a code that mixes letters and digits (`SOP-12`), or a number of four digits or more that is no year, which no other line has. The first line of a header stays, and the last of a footer, but not one that stands where a sentence or a table goes on over the end of the page, if there is another. A line that OCR misread and a printer's mark in the margin are not judged by their words. The line that stays is plain text: the headings and the title are found without it.
- **Page numbers.** A line that holds nothing but a number of up to 4 digits or a Roman numeral, with or without dashes around it, `Page` before it and `of N` after it, with nothing further out on the page but furniture. The numbers must go up with the pages, on two pages at most two apart. A number that stands alone in a band and is the page's own needs no second page. In a document of one or two pages, nor does one with a sign beside it (`- 2 -`), or any after a word for page; `1/2` counts only where 2 is the last page. A number set larger than the text is a heading. A year needs three pages **(call)**.
- On scanned pages a line that differs in one letter of ten or less is a misread header, when the pages before and after it have that header at its height **(call)**. Its numbers are judged like any other's, but for a digit inside a word.
- `Line.excluded` becomes `furniture:header`, `furniture:footer` or `furniture:page-number`, and the document gets the flag `pdf.headers-footers` that says how many lines were left out. A document flag that does not block sends no PDF to a person.
- `Config.drop_furniture = True`, `--keep-furniture` on `convert`, `index` and `evaluate`. The setting is in the reading key of PDFs only (`_OF_PDFS`), out of `reading_sha256()`, and in the key of `evaluate`'s cache. `evaluate` does not score a line that is left out, and its words do not count as missed **(call)**.

What is lost: a short number or a year that only a header has, when its words stand elsewhere, is in `document.json` only. `--keep-furniture` is the way out.

**Paragraphs over a page.** In `export.units`, for PDFs: when the last line of a page that is not left out is body text without closing punctuation, and the first such line of the next page is body text that starts in lower case, their paragraphs are one unit. It has the page of its first line. Closing punctuation is `.`, `!`, `?`, `:`, `;` and their closing quotes and brackets **(call:** a comma and a dash do not close**)**. They stay two when the second begins with the mark of a list (`b)`, `ii.`), when their type sizes differ by more than a tenth (a note at the foot of the page), when their scripts differ, and when only one of them is blocked, which would take the other out of the chunks **(call)**. A page without text is passed over; one that could not be read ends the paragraph. The Markdown writes the comments of the pages that a paragraph reaches after it.

## L3: words divided at the end of a line

One function, in `export/words.py`, used by paragraphs and by the Markdown: `joined(lines, words)` gives the lines of a paragraph that hold text, the range of each to show, and what stands before it. A line that ends in a letter or a digit and a hyphen (`-`, `‐`, `‑` or the soft hyphen), before a line that starts with a letter or a digit, is joined to it without a space. A line that begins the item of a list (`a) `, `1. `) or is in another script is not. Then the first of these that applies decides about the hyphen:

1. A soft hyphen goes, unless soft hyphens stand inside the lines too: then the font has no other **(call)**.
2. It stays before or after a digit, and between a small letter and a capital: `24-hour`, `non-Federal`, `IP-based` **(call)**.
3. It goes when the whole word stands elsewhere in the document more often than the word with its hyphen, and stays when that is the other way round. The halves at line ends are not counted.
4. It stays after a first half such as `self`, `well`, `non`, `half`, `high` or a number from `one` to `ten` **(call)**.
5. It goes in a document that divides words: one where rule 3 lets more hyphens go than stay, or, when it says nothing, where 3 lines and 4% of them end in a hyphen. In any other it stays **(call)**.

And three that came from the review of the code **(call)**, all of them only where rule 3 says nothing:

- Before a word that joins a part of a word to a later one, the hyphen stays and a space follows: `and`, `or`, `nor`, `to`, `und`, `oder`, `bis`, or a single small letter (`medium- and long-term`, `pre- y posguerra`). The French `et` is no such word here, as it ends others (`budg-et`).
- The hyphen stays in a web or a mail address.
- It stays when both halves have at most five letters together (`AB-CD`). None of the divided words below is that short.

Rules 2, 4 and 5 were chosen on the publisher's own text of 8 Federal Register documents, 10 CFR parts and a public law, with the columns of their pages split first: 7,461 line-end hyphens whose word is known. Rule 2 is right for all of its 39, and rule 3 decides 6,640 of the other 7,422 (89%), all rightly. Of the 782 left, keeping every hyphen, as the plan has it, is right for 28, letting every one go for 754, keeping it when both halves stand alone as words elsewhere for 745, and the rules above for 772. (The same files cut into documents of one page: rule 3 decides 4,401, one of them wrongly, and the others are right for 2,988 of 3,021.)

None of the Federal Register documents divides a word (1 line of 100 ends in a hyphen), and the CFR divides one at the end of every fourth line: that is why the document is asked, and not the word. Lines that do not belong together show in the same count. On those pages of the CFR read across their columns, rule 3 decides one hyphen of ten. So when it decides fewer than a quarter of 10 or more, the others are left as they are, with their space **(call)**.

`Para.joins` holds the offset of each join, and a chunk that holds a join without its hyphen lists the rule `chunk.joined-word`, as one with a long sentence lists `chunk.long-sentence`. A line that lacks only its hyphen counts as whole in the chunk's anchors and id. No line's `raw` or `text` changes. This is for PDFs only: in other files a line is a whole paragraph. Words divided inside the cells of a table, and in a heading of two lines, are not joined.

## L4: a scan with a thin text layer

In `pipeline._checked`, for a page flagged `native.image-backed`, once the first engine has read it for the cross-check: count the characters of the OCR lines whose centre lies in no line of the text layer. A line of the layer that is more than twice as high as the OCR line does not count: a watermark in large or turned type covers whole lines of the scan. When there are at least 200, and at least 3 times as many as the text layer has, the page becomes `scanned`, and the remaining engines read it too, as they read any scan.

The lines of the text layer stay as they are, with their source, and are checked by OCR. The other OCR lines are added, and all are put in rows and numbered again **(call:** the plan makes the text layer a reading of the OCR lines; but where it has text, that text is exact, and OCR of a stamp is often wrong**)**. The page gets `native.partial-text-layer` (review).

A page whose text layer has fewer than 200 characters over an image of its own size is drawn at the resolution of a scan, since its image may be the text that is kept.

## L5: footnote marks

New module `src/ragnaroq/footnotes.py`. In `native.read_page`, a digit is written as a superscript digit when it is raised against the last character before it that stands on the line, with no space between them: its type is at most 0.75 of that character's size, and its foot at least 0.2 of that size higher. On every open PDF, each small digit right after a larger character was a mark, with its foot 0.4 of the size higher or more.

So the number in front of a note stays as it is. So do the upper half of a fraction (before a slash), and a number with letters, such as the power "2n". The cells of a table are put together again from the changed characters. The page gets one flag, `text.superscript`, that says how many marks it has **(call:** on the page, because any flag on a line of a PDF sends it to a person**)**.

- `crosscheck.compare`: a mark is not part of a critical token. The other engine may leave it out, read its digits after the number or after a space, or read 1 to 3 other signs for it. It is the same whichever text is given first.
- The finders (`semantic/find.py`) and the checks of dates read a superscript digit as a space, so `2024⁴` holds the year 2024. A quote keeps the mark. Two raised digits right after a price below 1,000 are its cents, though, and are read: `$5⁹⁹` is 5.99. After a larger amount they are a mark, since a contract has footnotes and no such prices. `$10⁶` is no amount.
- In the search's tokens (`chunkeval/bm25.py`), raised digits after a digit are a word of their own, since they may be cents or a power: `2024⁴` is found as `2024` and as `4`. After a letter they are left out. `TOKENS_VERSION` rises: a keyword index is then made again from the chunks.

## L6: headings

New module `src/ragnaroq/headings.py`, called by `structure.apply`. The plan has three rules: a bold line that stands alone, capitals that stand alone, a numbered line that stands alone. These were tuned on the tuning half of the layout set, and on 80 open contracts and notices without labels, where each heading won or lost was read.

**Blocks.** Lines that look alike (type size, bold, italic, capitals) and go on from one to the next are one block, judged as a whole. The next line goes on when it is centred like the first, starts in lower case, had no room at the end of the line above, or when that line ends in a comma or a word such as "of". Whether there was room, the lines nearby show, and the next line itself. It never does after `.`, `!`, `?` or `:`, across a gap, or when it has a number of its own. A gap is white wider than the usual white between two lines of a sentence by 0.3 of a line. In the text's own type every line is a block.

**What makes a heading.** One of these, in a block of at most 30 words whose lines have at most 120 characters:

- *larger type*, from 1.15 of the text's. It ends in a full stop only with at most 12 words;
- *bold*, when less than half of the text is bold. Where tables hold more than half of a document's text, its running text shows how the text looks, or, without any, all of its lines do;
- *a named part*: CHAPTER, PART, SCHEDULE, ANNEXURE, APPENDIX or SECTION in capitals, or `SEC.` and a number, after a gap, a finished sentence or a short line;
- *capitals*, with a word of at least 4 letters (5 when it stands alone), in type of at least 0.9 of the text's;
- *italic*, with at most 12 words, above text in plain type or a numbered heading;
- *a number* (`3.`, `3.2`, `.02`, or `6` above `6.1`), with at most 12 words and no full stop at the end.

The last three must stand alone: after a gap, a heading or a finished sentence, and not above a text that goes on from them in lower case. Without a gap below, the line must end so early that the next word would have had room.

**What is none**, whatever it looks like: a line of a table or a form; text in brackets or in quotes; dates, signatures, and labels to fill in; a word beside a paragraph, such as TIP; what is typed into a form, and the label in the text's own type right above it. And these:

- *Words from a sentence*: large words that a sentence goes on past, or with which a sentence of the page starts. The text right below a heading may begin with its words, but not below words in italics, which are a quote set large. A line that begins with a bullet or another mark goes on with no sentence.
- *A contents list*, with or without page numbers. Page numbers never go down and end at one place; the cents of `4.50` are none. `Article 1`, `Article 2` are counted, and no entries.
- *A list of the parts*: three or more headings with no text between them that the same word or a bare number begins. `PART I`, `CHAPTER 1` and `SECTION 1` above each other are three headings.
- *The name of a person*, two or three words with capitals, bold or in capitals: right below a line that ends in a comma, a line to sign on or "write to:", unless running text follows, as below "Dear Sir,". With a short line for the office below it, also in the last 6 lines of the text or before an annex, or, for several people, under a large title. Elsewhere a short bold line above a short line is a heading (`Security Deposit` above `Two months of rent`).

A line that ends in a comma, a semicolon or a dash is none, nor is one that ends in a colon, unless it is in capitals, or bold with a number.

The title of a contents list is a heading, once: where it runs on over its pages it is a header (L2).

**Work.** A page of 20,000 short lines must not take minutes. A line looks at most 100 lines ahead or back for what it goes on to, and at most 50 marks of quotation are paired, so the time grows with the length of the text.

**Joined.** A part and its name (`ARTICLE 1` above `FEES`) and the pieces of a title around "and", "between" or "to the" are one heading.

**Levels.** Without a number, a heading takes the rank of its type size; sizes at most half a point apart are one. With a number, or as a named part, it takes its level from its depth, below the level of the type size that most of the first ones have:

- An annex, schedule, exhibit, appendix or attachment is at the top. On the first page, with no part before it, it is the label of the whole document (`Exhibit 10.1` above a contract), and pushes nothing down.
- Of the other kinds (part, chapter, article, section, a bare number), the one that the document has fewer of stands above, or, with as many, the one that comes first. A heading is one deeper for each such kind that came before it in the text or in its annex, and never less deep than its own number: `1.1` is below `1.`.
- Bare numbers stand above the named parts only where they hold some, since one article may have a list of its own. A number without a full stop counts only when the next or the last number is there too.

`Line.bold` now says that every word of the line is bold; in 0.6.2, that more than half of its letters are. `Line.italic` is new.

**The second round** added:

- *Headings in the margin* (L1) may stand beside a text: at least two at one place that say different things and are no mark such as TIP, NOTE or WARNING, in seven languages. On a scan, without a type size, nothing tells them from the labels of a form, so there are none.
- *The size of a page's own text*: a page with at least 10 lines of running text is measured by their size when it is larger than the document's and at most a tenth of the page's letters is smaller. Questions in larger type over their answers are no text of their own.
- *Small capitals* count in the size of the large letters that their words begin with. One raised letter at the start of a line is no sign of them.
- *Who wrote it*: a line such as "By Alex Marsh" under a heading, names in larger type under a title that is larger still, and a line in italics that closes a text, with no white above it and some below, are no headings. The names carry the marks of notes, `Alex Marsh¹, Kim Heron²`: without them two pairs of words may be a heading, "Risk Management and Internal Control". A line with "By" is a heading after all where it stands below a text, or where a heading that names nobody has its look and the title above it is not far larger.

The limits on the last four came with the review after the second gate.

## L7: a wrong text layer that nothing checked

New module `src/ragnaroq/plausible.py`, `implausible(texts) -> bool`, from the text alone **(call)**: `policy.decide` can then judge a stored document without anything from the reader. When a page is implausible, each text-layer line that no other reader read gets `native.text-implausible` (review), and its message says to read the file with an OCR engine.

The plan's signal, the share of words without a vowel, does not separate: a random exchange of letters leaves one page in sixteen with no more such words than a real page has. Letters that stand side by side do **(call)**. A page is implausible when one of these shares is over its limit:

| Share | Real pages, highest | Program text and data, highest | Limit | Wrong maps |
|---|---|---|---|---|
| Pairs of letters that are not among the 150 most common of 34 languages, in the different words of four letters or more | 0.28 | 0.46 | 0.5 | medians 0.73 to 0.85 |
| Marks such as `!"#$%`, where two characters that are not digits stand together | 0.06 | 0.52 | 0.6 | median 0.96 for a font whose codes start at `!` |
| Accented letters, of all Latin letters | 0.31 | 0 | 0.7 | 1.0 for Cyrillic, Greek, Hebrew, Arabic or Thai read as Western letters |

A page with fewer than 60 pairs, some twenty different words, is not judged. What `-`, `/` or `.` joins is one word, and one with a digit in it counts only when it stands on the page more than once, as a code does not. Words in capitals do not count on a page with more small letters than capitals: they are codes and abbreviations there. A mark beside a bracket may belong to a figure, such as `(2.5)%`, and does not count.

A map can also turn every letter into one character: `???? ??`. A page is implausible too when, of at least 20 words of two characters or more, more than half are one character that repeats. Leaders, rules and digits are no words here.

Measured on 938 pages of 55 open PDFs (contracts, IRS notices, forms and publications in English, Spanish and Vietnamese, laws in one to three columns), on 270 pages of program text and data, and on the Declaration of Human Rights in 310 languages with Latin letters. No real page is flagged. Seven wrong maps of the 789 pages in English and Spanish with enough words (the next letter, the third letter on, glyph numbers, letters exchanged, letters and digits exchanged, codes given by first use from `!` and from `A`) are missed on 12 of 5,523 pages, where few words are left, and 400 random exchanges on 47 of 3,200. Hindi typed in an old font that draws it from Latin letters (Kruti Dev) is caught too. Pages of protein sequences or of share symbols alone are flagged, and so is Mam, a language of Guatemala (0.505). A map that writes digits for letters is not seen.

## F1: values typed into forms

New module `src/ragnaroq/forms.py`. In the worker, from the page's annotations as pdfplumber gives them **(call:** the plan says pypdf; the worker has the time and memory limits, and knows the page's rotation and crop box**)**.

- A text field or a choice with a value gives a line for each line of the value, at the field's rectangle, `source="pdf-form"`. A checkbox or a radio button gives `☑` or `☐`. A button that only does something, a signature, a password field, and a field that is hidden or not shown on screen give none.
- The line follows the text line that stands to its left at its height, or else the one above it, in its own column. Two stand at one height when they share half of the height of the lower one; for a box to tick, 0.4 is enough, since it often stands a little higher than its words.
- Where one row of values stands right under a row of labels, each value follows its own label **(call)**: `Last name`, then `Finch`, then `Your social security number`. Two line heights of white divide the labels. Each value must stand under exactly one of them, and there must be no second row of values. Labels printed under their fields are not matched.
- A text line is divided at the fields between its words **(call)**: `Insured? ☐ Yes ☑ No`. A value after the whole line would mislead: in `a … ☑ b … ☑ c … ☐`, the box of each answer seems to belong to the next one. The parts keep the top and the bottom of the line, and none is a heading. An engine reads such a row as one line, so its reading is divided too, by the letters that the two have in common (`forms.apart`), and each part is checked against its own share.
- In a table, the value also goes between the words of its cell, since a table is shown and cut by its cells.
- It is `accepted` when the checks for any text pass: the value is what the file holds, and there is nothing to misread. It has no OCR reading, since the page is drawn without the fields that were read. The printed square of a box to tick is painted out too, since an engine reads it as a letter; one that stands on a picture stays.
- A form can hold a look for a field, drawn by the program that filled it in, and it can differ from the value. When the look of a text field shows letters or digits that are not those of the value, the line gets `form.shown-otherwise` (review), which quotes what the page shows. A look that is missing or empty, or that the form asks the viewer to draw again, says nothing.
- On a scan the values are put among the lines that OCR read (`forms.woven`). No engine says where the words of a line stand, so none is divided there: the values at its height follow it, and the page gets `form.inside-line` (review). An empty box on a scan is flagged `form.empty-on-scan`, since a mark made by hand is only in the picture.
- A password is never read: its field is taken off the page before OCR sees it, on a scan as well.
- What a cropped or turned page shows is worked out in one place (`forms.on_sheet`), for its text, its fields and its drawing alike. A crop box without a size, or beside the sheet, hides nothing.
- `pdf.form-fields` stays only where a value was not read. It is a flag of the page now, and counts them by reason; those on no page are counted in a flag of the document. A form of the XFA kind gets `form.xfa` (review).

Measured on eleven open IRS forms filled in with made-up values: each of the 1,211 values and marks that were read is what a viewer draws in its field, and the only other thing a viewer draws is the text of a button. On six of them, Tesseract confirms 65% of the characters of the text layer, and 52% before, when the values were drawn with the page. The values take 25 to 50 ms on a page with 70 to 105 of them.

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

`references/layout/`, with its own README: a tuning half of 25 pages and a held-out half of 26, generated and real, whose order and headings come from the drawing or from the publisher's own text, never from this reader. `ragnaroq evaluate --layout` scores a half. The held-out half was made by someone who does not write the rules. It is scored once, when the rules are frozen.

The gate that 0.7.0 was planned with:

- order at least 0.98 on the held-out half;
- at least 95% of its headings found, and at most 5% of the lines called headings are not;
- no false table on its text pages;
- no line changed on the reference PDFs of one column, apart from what a package names;
- the published accuracy on the IRS scans and the code table not worse.

A number that misses its goal is published as it is, and the owner decides.

**What came of it** ([the scores](../../../references/results/2026-12-layout-after.md)). The first gate, on 24 December 2026, scored the held-out half once: 83.2% of the pairs in order, 80.4% of the headings found, 94.1% right, no false table. The rules had been made for running text in columns, and pages have much else side by side. So a second round of rules was made on 27 open pages drawn for it, while two authors who had seen no rule made a second held-out set, `references/layout/heldout-2/` **(call)**. The second gate scored that set once with the frozen rules: 95.3% in order, 82.7% of the headings found, 81.4% right, no false table. The rules of the first gate reach 90.9%, 80.6% and 80.6% on the same pages, and 0.6.2 reaches 22.5%, 41.9% and 51.0%. So the goals for the order and for the headings are missed, and the headings need more work than the order. A review of the second round, on pages drawn for it, then found 15 faults, marked *(review)* above. They were mended before the release, each with a failing test first, and the set was not scored again **(call)**. That work should begin with real publications, where a third of the headings was missed, and needs a third held-out set.
