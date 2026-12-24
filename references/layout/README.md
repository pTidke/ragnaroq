# Layout reference set

Pages whose lines are written down in the order a person reads them. They measure how RAGnaroq puts the text of a PDF page in order, which lines it takes for headings, whether it sees tables where there are none, and whether running headers stay in the text. No label comes from a reader of this project.

| Set | What it holds | Use |
| --- | --- | --- |
| `tuning/` | 15 generated pages and 10 real ones, in 14 PDFs | The rules are tuned on it. |
| `heldout/` | 15 generated pages and 11 real ones, in 20 PDFs | **Closed.** The first gate of 0.7.0 scored it once. |
| `heldout-2/` | 15 generated pages and 11 real ones, in 21 PDFs | **Closed.** The second gate of 0.7.0 scored it once. |

## The closed sets

`references/layout/heldout/` and `references/layout/heldout-2/` are closed, as `CLAUDE.md` says of all held-out data. No command and no script may open, copy, list or index them outside a release gate that names them, and nobody who works on the rules may read them. A gate scores a set once, after the rules are frozen, and only its totals are looked at. The test of these sets, `tests/test_layout_refs.py`, takes only names, counts and hashes from them.

| Folder | Pages | PDFs | Lines | Headings | SHA-256 of its `labels.jsonl` |
| --- | --- | --- | --- | --- | --- |
| `heldout/` | 15 generated and 11 real | 20 | 1,788 | 138 | `414bca0b0d9e35f107af808403c0dacb8f06a8fc048224bce252f888b5a9fc87` |
| `heldout-2/generated/` | 15 generated | 13 | 1,268 | 115 | `c412203ebd35d4b672a61b02e7ad8ec9c75766b5d25498727aba495ee7446f7c` |
| `heldout-2/real/` | 11 real | 8 | 807 | 76 | `35f9e57e1ff9faae4d11abeb79ab7945c4d4ef35336c5dc38b5c4ee72a4778d8` |

The labels hold the SHA-256 of each PDF, so a change to a closed set changes its hash here. Whatever would tell more about the pages, such as the scripts and the sources, is inside the folders and closed with them.

- **`heldout/`** was made on 2026-12-23. The gate of 0.7.0 scored it on 2026-12-24, when the rules were frozen for the first time. They missed the goals, so more rules were made on other pages, and a new set was needed.
- **`heldout-2/`** was made on 2026-12-24 by two authors who had seen none of the rules. It was scored on the same day, when the rules were frozen again. The author of the generated pages was shown the title of the work on those rules by accident, when at least 12 of the 15 pages had been chosen, and says that it changed no page. A gate scores its two folders one after the other and adds up the counts.

Both sets were scored with 0.6.2 too, and the second with the rules of the first gate, to compare ([the scores](../results/2026-12-layout-after.md)).

Two things open them without meaning to. A search of the whole repository does, so leave the folders out: `rg PATTERN -g '!heldout.questions.jsonl' -g '!**/layout/heldout*/**' .` An `.ignore` file in each keeps `rg` and `ruff` out as well, and their files are left out of diffs, but `grep -r` reads them all. And the report of a run quotes the lines at which the order broke, so a report on a closed set shows some of what it holds.

## The format

Each set is a folder of PDFs, of one to three pages each, and a `labels.jsonl` with one line a page:

```json
{"file": "letter.pdf", "sha256": "…", "page": 1, "kind": "generated", "layout": "one column, letter", "source": "", "lines": [{"text": "Dear Mr Lind,", "box": [70.0, 204.3, 136.7, 214.6], "role": "body", "heading": false, "level": 0}]}
```

- `file` and `sha256` name the PDF, and `page` counts from 1.
- `kind` is `generated` or `real`, and `layout` says in a few words how the page is laid out.
- `source` is the address of the publisher's PDF and the page in it. A generated page has none.
- `lines` are the printed lines of the page, in the order a person reads them.

Each line has:

- `text`: what is printed. The raised mark of a footnote is written with raised digits: `cost.²`
- `box`: `x0`, `top`, `x1`, `bottom` in PDF points from the top left of the page as shown.
- `role`: `body`, `table`, `note` (at the foot of a column, under a table or in a margin) or `furniture`: a running header or footer, a page number, or a mark that the printer added.
- `heading`: `true`, `false`, or `null` where a careful editor could say either. Such a line counts neither for a reader nor against it.
- `level`: the level of the heading where the source gives one, and otherwise 0.

## Lines, order and headings

- A line of one column is one line. A row of a table is one line. When the cells of a row wrap, there is one line for each height at which something is printed, across the whole table.
- What stands higher is read first. Blocks that stand side by side are read from left to right, each to its end: a sidebar at the left before the text beside it, one at the right after it, and the notes in a margin likewise. The two address blocks at the head of the letter are read one after the other as well.
- A footnote is read at the foot of its column, before the next column.
- A heading set over two lines is two lines that are both headings.
- A line that begins with a bold or italic label and goes on with the text ("**Reminders.** The first reminder is free.") is no heading. When the label fills its line, the line is `null`.
- The title of a table and the subject line of a letter are `null`. The caption of a figure is no heading. Neither is a bold sentence, a name in bold, a pull quote or an entry of a table of contents.

## The scores

`ragnaroq evaluate --layout references/layout/tuning --out DIR` reads the PDFs without OCR, in about 10 seconds, and writes `layout.md` and `layout.json`. A line that the reader gives is the labelled line whose box holds its centre and whose letters and digits are the same. All scores leave the furniture aside, except the one about it.

- **Order**: of all pairs of neighbouring lines on a page, the share that the reader gives as neighbours in the same order.
- **Headings found**: the share of the labelled headings that the reader calls headings. **Headings right**: the share of the lines it calls headings that are.
- **False tables**: the number of tables it gives on pages that have none.
- **Furniture left out**: the share of the furniture that it keeps out of the text, and the number of other lines it left out by mistake.

[Evaluating the layout](../../docs/evaluating.md#evaluating-the-layout) has the details. [Before the work on columns](../results/2026-12-layout-before.md) gives the scores of the tuning set with 0.6.2, and [after it](../results/2026-12-layout-after.md) those of all three sets with 0.7.0.

## The generated pages

`python references/layout/make_generated.py` draws them with ReportLab (5.2.0 here) from texts invented for them, each page by a function of its own. The function that draws a line also writes down its label (`drawing.py`), so nothing has to be read back. There is no clock and no chance in it, and the PDFs are not compressed, so every run gives the same bytes. A test makes them again and compares.

| File | Page | Layout | What it is there for |
| --- | --- | --- | --- |
| `handbook.pdf` | 1 | two columns, level | The lines of both columns stand at the same heights. A bold sentence is no heading. |
| | 2 | two columns, unequal | One column is much longer. Footnotes under the first, a run-in label, a name in bold. |
| | 3 | two columns, table across | A table without lines over both columns, with text above and below it. |
| `paper.pdf` | 1 | title over two columns | Title, authors and abstract over the full width. Numbered headings. |
| | 2 | two columns, justified | Justified text with 12 points between the columns. Headings numbered at the size of the text. |
| | 3 | two columns, figure | A drawing with a caption in one column, a footnote under each, and references with hanging indents. |
| `bulletin.pdf` | 1 | three columns | 14 points between the columns. Headings in capitals, bold and italics, and run-in labels. |
| | 2 | two columns, table in one | A ruled table inside a column. Numbered items. |
| `circular.pdf` | 1 | two columns, offset | The lines of the columns stand at different heights. Headings in capitals at the size of the text. |
| `leaflet-left.pdf` | 1 | sidebar left | Short lines beside the text. |
| `leaflet-right.pdf` | 1 | sidebar right | Short lines in a grey box beside the text. A pull quote. |
| `manual.pdf` | 1 | one column, contents | A table of contents with the page numbers at the right margin. |
| | 2 | one column, numbered items | Items with a wide gap after the number, and hanging indents. |
| `letter.pdf` | 1 | one column, letter | Two address blocks side by side above a letter. |
| `notice.pdf` | 1 | one column, labels and values | Labels with their values beside them, and a table without lines between paragraphs. |

The pages of `manual.pdf`, `letter.pdf` and `notice.pdf` have one column. A reader that splits their text into two gets them wrong.

## The real pages

Ten pages of five works of the United States government, which are in the public domain. `python references/layout/fetch_real.py CACHE` fetches them, cuts the pages out with pypdf and writes their labels. `CACHE` is a folder outside the repository that keeps the downloads.

1. Each page was drawn as an image, and frames were set on it by eye, in reading order: a column, a table, the notes in a margin (`fetch_real.py`).
2. The lines of a frame are taken from the characters of the PDF (`publisher.py`). No reader of this project takes part.
3. The lines are compared with the publisher's own text: the XML of the Federal Register, of the Code of Federal Regulations and of the law, and the web page of the tax publication. Joined, the lines of a page must follow it word for word, or nothing is written.
4. The headings are those that the publisher's tags name. An agency's name, a docket number or a label such as `SUMMARY:` that fills its line is `null`.
5. Each page was drawn again with the numbers of its lines on it, and looked at once more (`look.py`).

All 9,183 words of the ten pages agree, running headers and the printer's marks aside, which the publisher's text does not hold.

| File | Page | From | Lines | Words that agree |
| --- | --- | --- | --- | --- |
| `fr-2026-26230.pdf` | 1 | Federal Register, volume 91, page 85183: a rule, three columns | 181 | 899 |
| | 2 | page 85184: two tables across the columns | 161 | 819 |
| `fr-2026-26096.pdf` | 1 | page 85303: a notice, three columns with footnotes, and a table inside one | 208 | 1,142 |
| `cfr-2024-2-182.pdf` | 1 | Code of Federal Regulations, 2024, title 2, volume 1, page 70: two columns, and a table inside one | 111 | 573 |
| | 2 | page 71: two columns | 106 | 545 |
| `plaw-118-5.pdf` | 1 | Public Law 118-5, 137 Stat. 19: one column with notes in the right margin | 62 | 477 |
| | 2 | 137 Stat. 20: notes in the left margin | 64 | 500 |
| `irs-p501-2025.pdf` | 1 | Internal Revenue Service, Publication 501 for 2025, page 6: three columns | 199 | 1,388 |
| | 2 | page 7 | 202 | 1,514 |
| | 3 | page 11 | 187 | 1,326 |

### What may differ, and what the text cannot confirm

- **Punctuation, case and the hyphen at the end of a line** are not compared. The printed page has other quotation marks and dashes, sets some words in small capitals and divides words. Letters, digits and the spaces between words must agree.
- **Notes** stand in the publisher's text where they are called for, and on the page at the foot of a column or in the margin. The notes of each frame are compared by themselves. Their place in the order follows the rules above.
- **Tables** are given cell by cell. Their letters are compared as a whole, so a missing or a wrong letter is found. The order of the rows and the spaces between the words are not compared, and were checked by eye.
- **Numbers of lists** ("1.", "a.") are no text on the web page of Publication 501. They are counted from its lists. The words TIP and CAUTION are pictures there.
- **Furniture** is in no text of the publisher's and was set by eye. The Government Publishing Office prints a line about the production along the foot and a mark up the left margin of its pages, in white, so that nobody sees them. The pages of the IRS have two such lines above their upper edge.

### Sources

Fetched on 2026-12-23. `fetch_real.py` stops when a PDF is not the one that was framed. The IRS shows its newest edition at the address of the web page, so the check of `irs-p501-2025.pdf` can be repeated only until the next one comes.

| File | Source | SHA-256 of the source |
| --- | --- | --- |
| `fr-2026-26230.pdf` | https://www.govinfo.gov/content/pkg/FR-2026-12-23/pdf/2026-26230.pdf | `c504142a6a3f4e5653b20834f53afd2165a49b711e8a1fb8abae35567ec90502` |
| `fr-2026-26096.pdf` | https://www.govinfo.gov/content/pkg/FR-2026-12-23/pdf/2026-26096.pdf | `4edf71f4661252485521e6b694e998156fa4a76a0bd7b12590d30ffca8e53dba` |
| `cfr-2024-2-182.pdf` | https://www.govinfo.gov/content/pkg/CFR-2024-title2-vol1/pdf/CFR-2024-title2-vol1-part182.pdf | `35beb2f291451df727bcdf0503ca71b43e59dd9a7c908264ff00b05541fafae8` |
| `plaw-118-5.pdf` | https://www.govinfo.gov/content/pkg/PLAW-118publ5/pdf/PLAW-118publ5.pdf | `10744eeb112c588510e6420b9c8b6aad93204c9f6acf15a77bc67d328adcd55e` |
| `irs-p501-2025.pdf` | https://www.irs.gov/pub/irs-prior/p501--2025.pdf | `288b62a4917f3bc3df0bade7a22c23a8ae648ba9eb5086df5b8b50e881148ff6` |

## Making more pages

The tools take any folder, and the held-out sets were made with them:

- `drawing.drawn` gives a PDF and its labels from functions that draw pages, and `publisher.label` does so from a `publisher.Document`. `labels.save(folder, "generated", rows)` and `labels.save(folder, "real", rows)` write them.
- `python references/layout/look.py SET OUT` draws every page with its boxes and numbers. Look at each before you accept its labels.

What to watch for:

- A script that draws or frames closed pages shows what they hold. Keep it inside their folder, so that it is closed with them.
- Look for text that is not seen: white marks along the margins, and lines outside the page. They must be labelled as furniture, or a reader that leaves them out seems to leave out text.
- A word inside a picture, such as TIP, joins the line beside it. Give it a frame of its own.
- A bullet in ReportLab's standard fonts is read back from the PDF as `(cid:127)`. Use a dash.
- `publisher.py` reads the headings of the sections, titles and labels that these ten pages have. For another kind of page, compare the headings it marks with the page.
