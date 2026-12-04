# A ruled box is a PDF table only when it sets text in columns

Status: written on 2026-12-03, together with the change and its tests. Shipped in 0.4.2.

## Why

The PDF reader used to take every region that pdfplumber's `find_tables()` finds, with its default settings, as a table. That had three effects:

- A line whose middle falls inside such a region gets `role` `table`. The policy then flags it `table.member`, so it is never accepted by rule.
- Any table makes the document need review.
- The table's lines are chunked as one table chunk.

On contracts filed with the SEC (the CUAD set), whole pages of prose came back as one table. The owner measured 111 CUAD contracts at the 0.4.1 development commit:

- 19 had more than 90% of their lines in tables, and 22 more than half.
- 33 of the 346 labelled parties of a names development set could not be backed, because they sit on those lines.

## What the found tables show

The data: all 471 CUAD contracts outside the names held-out sets, read at 7007500 as `ragnaroq convert --ocr none --trust-native` reads them.

- **How many lines were table lines.** 49,532 of 299,223 non-empty lines (16.6%) were table lines. 57 contracts had more than 90% of their lines in tables, 73 more than half, and 163 had any.
- **What pdfplumber found.** It found 2,920 tables in those 163 contracts.
  - 1,813 of them have one column, and they hold nearly all the table lines.
  - 1,704 of those 1,813 run off the page.
- **The page background.** Contracts filed on EDGAR are HTML turned into PDF.
  - The conversion draws the HTML page's background on every PDF page as one filled box, without a border, far taller than the page. On one page it runs from 363 points above the top to 7,404 points below it.
  - Each `<hr>` is drawn as a thin filled box.
  - pdfplumber's default `lines` strategy takes the edges of every rectangle, stroked or not. So the page becomes a one-column table of two or three rows that covers every line on it.
  - That table's box runs off the page, so 1,706 pages were also flagged `geometry.out-of-bounds`.
- **Other one-column boxes (109, on the page).** These are a frame round a paragraph, a footnote box, a press release in a frame, and a services list that pdfplumber had already merged into one column. A box of one column sets nothing side by side.
- **Prose set in a grid.** This is an HTML layout table: a narrow empty column (an indent) beside a wide column that holds one paragraph per row. No row has text in two cells. The cells are running text of 18 words or more.
- **Real tables.** These have text side by side in at least one row:
  - store lists, price and fee schedules, a severity matrix, a responsibilities matrix;
  - an index of defined terms, a certificate register, milestone payments;
  - signature grids.

  A few have one short entry per row instead, such as a signature block ruled into cells (company name, `Per:`, `Name: ..., Title: ...`). The longest such cell has 11 words.

## Design

1. **`native.is_table(matrix)`** decides, from the text pdfplumber extracts for a region, whether the region is a table:
   - It has fewer than two columns: not a table.
   - Any row has text in two or more cells: a table.
   - Otherwise it is a table unless at least half of its text, counted in characters, sits in cells of running text.
     - A cell of running text has 12 words or more (`SENTENCE_WORDS`).
     - A word is a whitespace-separated token that holds a letter.
     - A region with no text at all (a form to fill in) stays a table.
2. **`read_page`** keeps only the regions that `is_table` accepts.
   - A line inside a dropped region keeps `role` `body` and no `table_id`.
   - It then goes through the policy like any other line: it is accepted when the OCR cross-check agrees, or under `--trust-native`.
   - Kept tables are numbered `p<n>-t1`, `p<n>-t2` and so on, without gaps.
   - The `geometry.out-of-bounds` flag that came only from the background box's edges goes too.
3. **Versions.** The PDF reading version, `READING_VERSIONS["pdf"]`, is part of each file's reading key. It goes from 1 to 2.
   - `ragnaroq index` therefore reads every PDF of a 0.4.1 or 0.4.0 index again, once.
   - A 0.3 index's PDFs are read again instead of being carried forward.
   - The schema is unchanged: `document.json` keeps its shape and only holds fewer tables.
   - 0.4.2's release notes and the README's upgrade sections say this.

## Measured

The same 471 contracts, read before (7007500) and after the change. The full per-document results are in `references/results/2026-12-03-pdf-tables.md` and `.json`.

| | Before | After |
| --- | --- | --- |
| Table lines | 49,532 (16.6%) | 4,969 (1.7%) |
| Contracts over 90% / over 50% / over 20% / any | 57 / 73 / 78 / 163 | 0 / 0 / 3 / 93 |
| Lines accepted (with `--trust-native`) | 248,758 | 293,253 |
| Contracts that need review | 186 | 131 |
| Pages flagged `geometry.out-of-bounds` | 1,706 | 0 |
| Tables | 2,909 | 1,068 |
| Table chunks / all chunks | 2,204 / 42,875 | 896 / 48,701 |

- **No contract's share went up.** 55 contracts went from review to ok, and none went the other way.
- **The five contracts first measured** went from 100%, 98.5%, 97.8%, 96.5% and 96.2% to 0%.
- **Real tables are kept.**
  - Twelve CUAD contracts were chosen for their real tables. Every table in them with text side by side is kept, and so is the signature block of one short entry per row.
  - What goes in those twelve is one-column boxes:
    - the frame round two signature grids (the grids stay);
    - the page-background boxes of a licence agreement's prose pages;
    - one page of a store list that pdfplumber found only as a one-column box, so its lines are now body.
  - The 3 contracts still over 20% all hold real tables: a store list on several pages, a severity matrix with a responsibilities matrix, and a schedule of reseller prices.
  - The contract with the most tables left (429) is a collaboration agreement whose plot schedules and seed register are ruled one row at a time.
- **On five irs.gov forms and publications:**
  - Form W-4 is unchanged. Form 1040 keeps its table lines (66.9%), but its 17 tables become 12, as five boxes go that took none of its table lines with them.
  - Publication 15 loses 3 of its 500 table lines, Publication 501 goes from 9.8% to 6.3%, and Publication 505 from 19.9% to 9.2%.
  - What goes is one-column boxes (notes, "Caution" boxes, schedules that pdfplumber had merged into one column) and two blank worksheets. See the known limits.
- **Party names.** CUAD's "Parties" answers, with role words removed, give 1,815 names in 463 contracts. Of these, 1,549 occur on a line. Before the change, 110 of them, in 50 contracts, occurred only on table lines, so no rule could back them. After it, none do. Names on at least one table line go from 258 to 50. The owner's names development set was not available here and should be measured again.
- **The names tuning set.** Of its PDFs, only `real/cuad-supply-11.pdf` changes, from 72% table lines to none. No labelled entity of the set sat only on table lines before.
- **Chunking.** `ragnaroq evaluate --chunking` on the generated half (`references/chunking/generated`) is unchanged and matches `2026-11-27-chunking-generated.md`: 0.4 MRR 0.830, and top 1, 3 and 10 of 44, 57 and 60 out of 61. Its one PDF has no ruled box. The held-out public half was not run.

## Approaches considered

- **Chosen: decide from the extracted cells.** A table sets text side by side, and prose does not. This catches all three false shapes:
  - the background box (one column);
  - other one-column boxes;
  - prose set in a grid.

  It needs nothing about how the PDF was made.
- **Tune `find_tables` settings, or ignore rectangles that are filled without a border or that run off the page.** Rejected:
  - It removes the background box, but not the 109 one-column boxes on the page or the prose in a grid.
  - A filled rectangle is also how a real table shades a cell or a header row, so ignoring them could split real tables.
- **Drop a table whose box covers most of the text area.** Rejected: a full page of a store list or a price schedule covers the page too. The content, not the size, tells prose from a table.
- **Carry stored readings forward instead of reading PDFs again.** A stored `document.json` holds every table's cells, so `is_table` could be applied to it and the lines of a dropped table made body again, with no read.
  - Not done: those lines would then need the policy (its cross-check and validators) run again on stored readings. That is a new path, and reading again already covers it.
  - It would save the upgrade's re-read, which is the OCR cross-check of every text-layer page when engines are installed. It can be added before the release if that cost matters.

## Known limits

- **A numbered clause set as two cells side by side** (the number in one, its text in the other) is still a table: by this rule, text side by side is what a table is.
- **A blank worksheet whose rows are instruction sentences, one per row,** is read as text now. Two such worksheets are in IRS Publications 501 and 505, and their lines are body.
- **Text in a script that writes no spaces between words** (Chinese, Japanese) has no 12-word cells. Prose in a grid in such a script stays a table.
- **A real one-column ruled list** (a list of names in a box) is read as text. So is a real table that pdfplumber finds only as one column.
- **The change only removes tables.** A table that pdfplumber does not find is still not found.
