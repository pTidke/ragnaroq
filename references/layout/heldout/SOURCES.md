# The closed half: its pages and their sources

**CLOSED.** This file says what the pages hold and how they are laid out. Do not read it, or anything else in this folder, while you work on the reading rules. A release gate opens it once, after the rules are frozen.

Made on 2026-12-23. Until then nothing had read the pages but the scripts below: no reader of this project and no scorer.

## How it was made

```bash
python references/layout/heldout/fetch.py CACHE    # the real pages; CACHE is outside the repository
python references/layout/heldout/make.py           # the generated ones
python references/layout/look.py references/layout/heldout OUT
```

Both scripts were run twice and gave the same files (ReportLab 5.2.0, pypdf 6.21.4, pdfplumber 0.11.11). Every page was then drawn with the numbers of its lines on it and looked at by eye, and what was wrong was put right in the scripts, never in `labels.jsonl`. After the last change, all 26 pages were looked at in the state that is stored here.

The format, the order of the lines and what counts as a heading are those of [the README one folder up](../README.md).

`.ignore` keeps `rg` and `ruff` out of this folder, and `.gitattributes` keeps its files out of diffs and `git grep`.

## The generated pages

Eleven PDFs with fifteen pages, from texts invented for them: their people, firms and events do not exist. In several of them the blocks are drawn in another order than they are read, as layout programs do.

| File | Page | Layout | What it is there for |
| --- | --- | --- | --- |
| `g1.pdf` | 1 | newsletter, three columns, letter size | An article over two columns with a picture, a box of short pieces beside it, and a second article over three columns below both. |
| | 2 | three columns over two | Bold questions as short as headings. A table without lines inside a column. |
| `g2.pdf` | 1 | paper, two columns under a title | Three authors side by side, headings in small capitals and in italics, 17 points between the columns. Its words have no spaces between them in the file. |
| | 2 | two columns under a figure | A caption over both columns, an equation with its number, a table at the top of the second column, references. |
| `g3.pdf` | 1 | headings in the margin | Each heading stands at the left of its own text. |
| | 2 | two columns, a table below | A saying set larger than the headings, bullets, a ruled table with a note. |
| `g4.pdf` | 1 | leaflet in three panels, A4 on its side | 62 points between the panels, numbered steps, bold sentences at the start of paragraphs. |
| `g5.pdf` | 1 | slide, two boxes | 960 by 540 points and large letters. |
| `g6.pdf` | 1 | index, four columns | A small book, 12 points between the columns, lines of a few words, and a letter above each group. |
| `g7.pdf` | 1 | data sheet, two unequal columns | White letters on a dark band, values without lines beside the text, a ruled table over the full width, a drawing. |
| `g8.pdf` | 1 | handbook, one column | A table of contents with dots. **Must not be split.** |
| | 2 | one column | Numbered headings, a table between two paragraphs, points with letters. **Must not be split.** |
| `g9.pdf` | 1 | minutes, one column | Names beside their labels, and bold lines at the right that are no headings. **Must not be split.** |
| `g10.pdf` | 1 | form, one column, letter size | Two or three fields to a row, white headings on black bars. **Must not be split.** |
| `g11.pdf` | 1 | letter, one column | A letterhead at the right, a row of references, numbered points. **Must not be split.** |

The fonts are the standard ones of PDF, Bitstream Vera (in ReportLab), and Carlito and Caladea (in Debian's `fonts-crosextra-carlito` and `fonts-crosextra-caladea`). The PDFs hold the letters of the last three that they use. The licences of all three allow that: Vera's own licence, and the SIL Open Font License 1.1 for the other two.

## The real pages

Eleven pages of nine works of the United States government, which are in the public domain, chosen from kinds of publication and years that the tuning half does not have. All 6,170 words agree with the publisher's own text; running headers and the printer's marks, which that text does not have, were set by eye.

| File | Page | From | Lines | Words that agree |
| --- | --- | --- | --- | --- |
| `r1.pdf` | 1 | Federal Register, volume 74, page 57327: notices, three columns with a table across the middle | 161 | 782 |
| `r2.pdf` | 1 | Federal Register, volume 74, page 57239: an executive order, one column with names at its left | 49 | 419 |
| `r3.pdf` | 1 | Code of Federal Regulations, 2013, title 36, volume 1, page 253: two columns, and a table of contents in the second | 111 | 499 |
| `r4.pdf` | 1 | Public Law 114-289, 130 Stat. 1482: one column, notes in the left margin, a table of contents | 54 | 279 |
| | 2 | 130 Stat. 1483: notes in the right margin | 57 | 347 |
| `r5.pdf` | 1 | United States Code, 2018, title 7, page 1639: two columns | 136 | 1,008 |
| `r6.pdf` | 1 | Public Papers of the Presidents, 2010, book 1, page 374: three titles over the full width, each above two columns | 72 | 404 |
| `r7.pdf` | 1 | United States Government Manual, 2011, page 70: two titles over the full width, each above two columns | 69 | 430 |
| `r8.pdf` | 1 | Compilation of the Fair and Equitable Tobacco Reform Act of 2004, page 2: one column. **Must not be split.** | 51 | 351 |
| `r9.pdf` | 1 | Internal Revenue Service, Publication 523 for 2025, page 3: two columns | 103 | 812 |
| | 2 | page 17: a table over the full width above two columns | 96 | 839 |

### Sources

Fetched on 2026-12-23. `fetch.py` stops when a PDF is not the one that was framed.

| File | PDF | SHA-256 of the PDF |
| --- | --- | --- |
| `r1.pdf` | https://www.govinfo.gov/content/pkg/FR-2009-11-05/pdf/E9-26671.pdf | `2ac09a041fc9467543fdc2337edcbfacc454522ad0e65663405b933421268ab5` |
| `r2.pdf` | https://www.govinfo.gov/content/pkg/FR-2009-11-05/pdf/E9-26834.pdf | `4e2dad014af1f414032db4265d377c008ae917989d4ed888afdd8fa74aaf5f20` |
| `r3.pdf` | https://www.govinfo.gov/content/pkg/CFR-2013-title36-vol1/pdf/CFR-2013-title36-vol1-part14.pdf | `c883233b787958f4a1dd028f7d0e48493137a3461ff0f389206fb7abfdecdd1e` |
| `r4.pdf` | https://www.govinfo.gov/content/pkg/PLAW-114publ289/pdf/PLAW-114publ289.pdf | `5777cd585f558f7c6ecd44072634448de7b44c6df7a6a3240728c02c9afb1851` |
| `r5.pdf` | https://www.govinfo.gov/content/pkg/USCODE-2018-title7/pdf/USCODE-2018-title7-chap77.pdf | `6c8b0a6b50d847b8eb3c6b832d35dfda9d69e8f325ca4fcba2a43b9b14de349d` |
| `r6.pdf` | https://www.govinfo.gov/content/pkg/PPP-2010-book1/pdf/PPP-2010-book1.pdf | `f3d0e7c499134bef2268ab995930177e7224123cacfbf23d0411544d262ee31f` |
| `r7.pdf` | https://www.govinfo.gov/content/pkg/GOVMAN-2011-10-05/pdf/GOVMAN-2011-10-05.pdf | `05fe4340023287cdf2379f0642f704a9b6cc3056484ad396d7ae677d2987d68a` |
| `r8.pdf` | https://www.govinfo.gov/content/pkg/COMPS-10218/pdf/COMPS-10218.pdf | `2b765439e6b3c621828ef67bcbf614923f9bf34fe5272010fb4adab52f693a84` |
| `r9.pdf` | https://www.irs.gov/pub/irs-prior/p523--2025.pdf | `f11fca89408fa329fdbfec9b9bd0aa22f411f30704e805088076d89a754f736b` |

| File | The publisher's own text | SHA-256 of the text |
| --- | --- | --- |
| `r1.pdf`, `r2.pdf` | https://www.govinfo.gov/bulkdata/FR/2009/11/FR-2009-11-05.xml | `3630be5217f1dca37d2e70e400894276a09d213a88566af8c829a310a6a39663` |
| `r3.pdf` | https://www.govinfo.gov/bulkdata/CFR/2013/title-36/CFR-2013-title36-vol1.xml | `c71dbb5e016231ab7d6402b3cb57a45f7da87faa1f5868a6e17dea2db8dfdbb9` |
| `r4.pdf` | https://www.govinfo.gov/content/pkg/PLAW-114publ289/uslm/PLAW-114publ289.xml | `ccc83f99c697f005704260b1742b2d5a0576384c94fd63fbd7e7fea10112664b` |
| `r5.pdf` | https://www.govinfo.gov/content/pkg/USCODE-2018-title7/html/USCODE-2018-title7-chap77.htm | `09cf0cb0fdae9c8a147ebb11cfcc82cb58666499cb1de2dd0359f5493e9d872f` |
| `r6.pdf` | https://www.govinfo.gov/bulkdata/PPP/2010/PPP-2010-book1.xml | `85bf2553dbf8b482b35cdf369cabe751e848699ac86d94974bc52a57a3725985` |
| `r7.pdf` | https://www.govinfo.gov/bulkdata/GOVMAN/2011/GOVMAN-2011-10-05.zip | `187f1a9f9a1037722fa994232a47d97c960c7e5ff661105c2ec05125473f4f30` |
| `r8.pdf` | https://www.govinfo.gov/content/pkg/COMPS-10218/uslm/COMPS-10218.xml | `cb5f1fb717b9d8a2017d5372478efce9ebf8c59da560ee3791b7f8e7daca74d9` |
| `r9.pdf` | https://www.irs.gov/publications/p523 | `df4251102b630a26c86e70ede677ff9dd83c624957036b788930e456f7531c18` |

The IRS shows its newest edition at the address of its web page, so the check of `r9.pdf` can be repeated only until the next one comes.

## What had to be decided

- **Dates under a title and the opening of a letter** (`r6.pdf`) are `null`: the publisher tags the dates apart from the titles, and an editor could keep them with the title or not.
- **What stands above the text of a law or an order** (its number, the Congress, "An Act", "The President") is `null`.
- **Names of subparts inside a table of contents** (`r3.pdf`) are `null`, because they are set like headings above a few entries each. The titles in the table of contents of `r4.pdf` are entries like the others and no headings.
- **A subpart that is only named, because it is reserved** (`r3.pdf`), is a heading.
- **Notes inside the text of the United States Code** ("AMENDMENTS") are headings, as its web page tags them.
- **Bold questions** (`g1.pdf`), **the letters above the groups of an index** (`g6.pdf`), a line under the name of a product (`g7.pdf`) and the name of a firm or a society at the head of its page (`g9.pdf`, `g11.pdf`) are `null`.
- **A footer in several pieces at one height is one line**, as a row is.
- **The brackets around a reference** in `r8.pdf` are "ø" and "¿" in the text of the PDF, whose font draws them as brackets. The labels have what is in the file, because every reader finds that.
- **A line that the typesetter left below the page** (`r7.pdf`) and the two lines above the pages of `r9.pdf` cannot be seen. They are furniture, and their boxes reach the edge of the page.
