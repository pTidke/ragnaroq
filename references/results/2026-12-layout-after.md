# How 0.7.0 puts the lines of a page in order

Commits: 03e4fa523ce2c7dd411ef4c42b2463b0854fce30 (the first gate) and 24c178b7af7b324eeef7c59819890ee67090cf27 (the second gate)
Machine: 4 CPUs (Intel Xeon @ 2.10GHz), 15 GiB RAM, no GPU, Linux 6.18.44 x86_64, Python 3.12.3, pdfplumber 0.11.11
Date: 2026-12-24 (UTC)

[The layout reference set](../layout/README.md), read from the text layer without OCR. [Before the work on columns](2026-12-layout-before.md) has the scores of 0.6.2 on the tuning set, and [Evaluating the layout](../../docs/evaluating.md#evaluating-the-layout) says what each score counts.

The release had two gates, each with a held-out set of its own that was scored once, after the rules were frozen:

1. **The first gate** scored the rules that were made on the tuning set. They missed the goals.
2. **The second gate** scored the rules of 0.7.0, but for what was mended after it. More rules had been made by then, on 27 other open pages that are not in the repository.

Nobody who wrote a rule has seen a page of either set. Nobody has looked at which pages broke either: the report of a run quotes them, and a set that has been looked at is no longer held out.

Two slips with the files, neither of which showed a page. Scripts that copy the repository for a test run had copied the first set into three scratch folders. And after both gates a text search for other results went through these copies, and through the folder in which the second set was made, until it was stopped. It printed only the results it was looking for.

| Goal of the release | First gate | Second gate | |
| --- | --- | --- | --- |
| At least 98% of the pairs of neighbouring lines in order | 83.2% (1424 of 1712) | 95.3% (1911 of 2006) | missed |
| At least 95% of the headings found | 80.4% (111 of 138) | 82.7% (158 of 191) | missed |
| At least 95% of the lines called headings right | 94.1% (111 of 118) | 81.4% (158 of 194) | missed |
| No table seen on a page that has none | 0 | 0 | met |

**Mended after the second gate.** A review of the new rules, on pages drawn for it, found 15 faults in them. Rows of labels and values were torn apart above two places to sign, "Risk Management and Internal Control" under a larger heading was taken for its authors, and one arrangement of headings in the margin lost the page. 0.7.0 has them mended (commits 5f50689 and 7ba936a), each with a test. The set was not scored again, because a held-out set judges once: the numbers here are those of the rules before that. On the tuning set and on the 27 open pages every score stayed the same, and of the 794 pages of 80 open PDFs one is read otherwise.

The two sets hold different pages, so the two columns do not compare the rules. The second set was therefore scored with the rules of the first gate too, and with 0.6.2.

## The second held-out set

The rules of the second gate:

| Pages | Count | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 26 | 95.3% (1911 of 2006) | 82.7% (158 of 191) | 81.4% (158 of 194) | 0 | 7.0% (3 of 43) | 0 |
| generated | 15 | 96.8% (1196 of 1236) | 94.8% (109 of 115) | 80.7% (109 of 135) | 0 | 0.0% (0 of 17) | 0 |
| real | 11 | 92.9% (715 of 770) | 64.5% (49 of 76) | 83.1% (49 of 59) | 0 | 11.5% (3 of 26) | 0 |

The rules of the first gate on the same pages:

| Pages | Count | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 26 | 90.9% (1823 of 2006) | 80.6% (154 of 191) | 80.6% (154 of 191) | 0 | 7.0% (3 of 43) | 0 |
| generated | 15 | 90.1% (1114 of 1236) | 94.8% (109 of 115) | 79.6% (109 of 137) | 0 | 0.0% (0 of 17) | 0 |
| real | 11 | 92.1% (709 of 770) | 59.2% (45 of 76) | 83.3% (45 of 54) | 0 | 11.5% (3 of 26) | 0 |

0.6.2 on the same pages:

| Pages | Count | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 26 | 22.5% (451 of 2006) | 41.9% (80 of 191) | 51.0% (80 of 157) | 0 | 0.0% (0 of 43) | 0 |
| generated | 15 | 18.6% (230 of 1236) | 38.3% (44 of 115) | 51.2% (44 of 86) | 0 | 0.0% (0 of 17) | 0 |
| real | 11 | 28.7% (221 of 770) | 47.4% (36 of 76) | 50.7% (36 of 71) | 0 | 0.0% (0 of 26) | 0 |

- **The order is close to its goal.** On pages that no rule was made for, about one pair of neighbouring lines in twenty is broken. 0.6.2 broke more than three in four.
- **The headings are not.** One heading in six is missed, and nearly one line in five that is called a heading is none. On the real pages a third of the headings is missed.
- **What the rules of the second round brought** is much less here than where they were made. On these pages the order rose from 90.9% to 95.3%, the headings found from 80.6% to 82.7% and the headings right from 80.6% to 81.4%. On the 27 open pages they rose from 76.3% to 99.9%, from 77.0% to 97.0% and from 91.2% to 98.2%. For a layout of your own, expect the numbers of this set.
- **No line of the text was left out as a header,** and no table was seen where there is none.
- **One thing may have touched the generated pages.** Their author was shown the title of the work on the second round of rules by accident, when at least 12 of the 15 pages had been chosen. By their account it changed no page.

## The first held-out set

The rules of the first gate:

| Pages | Count | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 26 | 83.2% (1424 of 1712) | 80.4% (111 of 138) | 94.1% (111 of 118) | 0 | 18.0% (9 of 50) | 0 |
| generated | 15 | 76.5% (610 of 797) | 73.7% (56 of 76) | 91.8% (56 of 61) | 0 | 23.5% (4 of 17) | 0 |
| real | 11 | 89.0% (814 of 915) | 88.7% (55 of 62) | 96.5% (55 of 57) | 0 | 15.2% (5 of 33) | 0 |

0.6.2 on the same pages:

| Pages | Count | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 26 | 23.5% (402 of 1712) | 43.5% (60 of 138) | 70.6% (60 of 85) | 0 | 0.0% (0 of 50) | 0 |
| generated | 15 | 25.2% (201 of 797) | 44.7% (34 of 76) | 61.8% (34 of 55) | 0 | 0.0% (0 of 17) | 0 |
| real | 11 | 22.0% (201 of 915) | 41.9% (26 of 62) | 86.7% (26 of 30) | 0 | 0.0% (0 of 33) | 0 |

The final rules were not scored on this set: it has judged once.

## The tuning set

| Pages | Count | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 25 | 99.5% (1906 of 1916) | 100.0% (149 of 149) | 100.0% (149 of 149) | 0 | 44.0% (22 of 50) | 0 |
| generated | 15 | 98.3% (472 of 480) | 100.0% (67 of 67) | 100.0% (67 of 67) | 0 | 60.0% (9 of 15) | 0 |
| real | 10 | 99.9% (1434 of 1436) | 100.0% (82 of 82) | 100.0% (82 of 82) | 0 | 37.1% (13 of 35) | 0 |

| File | Page | Layout | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bulletin.pdf | 1 | three columns | 100.0% (56 of 56) | 100.0% (8 of 8) | 100.0% (8 of 8) | 0 | 0.0% (0 of 1) | 0 |
| bulletin.pdf | 2 | two columns, table in one | 100.0% (37 of 37) | 100.0% (6 of 6) | 100.0% (6 of 6) | 0 | 100.0% (1 of 1) | 0 |
| circular.pdf | 1 | two columns, offset | 100.0% (32 of 32) | 100.0% (6 of 6) | 100.0% (6 of 6) | 0 | none | 0 |
| handbook.pdf | 1 | two columns, level | 100.0% (40 of 40) | 100.0% (4 of 4) | 100.0% (4 of 4) | 0 | 50.0% (1 of 2) | 0 |
| handbook.pdf | 2 | two columns, unequal | 100.0% (36 of 36) | 100.0% (4 of 4) | 100.0% (4 of 4) | 0 | 100.0% (2 of 2) | 0 |
| handbook.pdf | 3 | two columns, table across | 100.0% (29 of 29) | 100.0% (2 of 2) | 100.0% (2 of 2) | 0 | 100.0% (2 of 2) | 0 |
| leaflet-left.pdf | 1 | sidebar left | 100.0% (31 of 31) | 100.0% (7 of 7) | 100.0% (7 of 7) | 0 | none | 0 |
| leaflet-right.pdf | 1 | sidebar right | 100.0% (31 of 31) | 100.0% (7 of 7) | 100.0% (7 of 7) | 0 | none | 0 |
| letter.pdf | 1 | one column, letter | 66.7% (16 of 24) | none | none | 0 | none | 0 |
| manual.pdf | 1 | one column, contents | 100.0% (16 of 16) | 100.0% (1 of 1) | 100.0% (1 of 1) | 0 | 0.0% (0 of 2) | 0 |
| manual.pdf | 2 | one column, numbered items | 100.0% (23 of 23) | 100.0% (4 of 4) | 100.0% (4 of 4) | 0 | 50.0% (1 of 2) | 0 |
| notice.pdf | 1 | one column, labels and values | 100.0% (24 of 24) | 100.0% (3 of 3) | 100.0% (3 of 3) | 0 | none | 0 |
| paper.pdf | 1 | title over two columns | 100.0% (34 of 34) | 100.0% (6 of 6) | 100.0% (6 of 6) | 0 | 100.0% (1 of 1) | 0 |
| paper.pdf | 2 | two columns, justified | 100.0% (35 of 35) | 100.0% (5 of 5) | 100.0% (5 of 5) | 0 | 0.0% (0 of 1) | 0 |
| paper.pdf | 3 | two columns, figure | 100.0% (32 of 32) | 100.0% (4 of 4) | 100.0% (4 of 4) | 0 | 100.0% (1 of 1) | 0 |
| cfr-2024-2-182.pdf | 1 | two columns | 99.1% (105 of 106) | 100.0% (16 of 16) | 100.0% (16 of 16) | 0 | 75.0% (3 of 4) | 0 |
| cfr-2024-2-182.pdf | 2 | two columns | 100.0% (101 of 101) | 100.0% (16 of 16) | 100.0% (16 of 16) | 0 | 50.0% (2 of 4) | 0 |
| fr-2026-26096.pdf | 1 | three columns | 100.0% (204 of 204) | 100.0% (4 of 4) | 100.0% (4 of 4) | 0 | 0.0% (0 of 3) | 0 |
| fr-2026-26230.pdf | 1 | three columns | 100.0% (174 of 174) | 100.0% (12 of 12) | 100.0% (12 of 12) | 0 | 33.3% (2 of 6) | 0 |
| fr-2026-26230.pdf | 2 | three columns | 100.0% (157 of 157) | 100.0% (17 of 17) | 100.0% (17 of 17) | 0 | 33.3% (1 of 3) | 0 |
| irs-p501-2025.pdf | 1 | three columns | 100.0% (195 of 195) | 100.0% (4 of 4) | 100.0% (4 of 4) | 0 | 33.3% (1 of 3) | 0 |
| irs-p501-2025.pdf | 2 | three columns | 100.0% (198 of 198) | 100.0% (2 of 2) | 100.0% (2 of 2) | 0 | 33.3% (1 of 3) | 0 |
| irs-p501-2025.pdf | 3 | three columns | 99.5% (182 of 183) | 100.0% (5 of 5) | 100.0% (5 of 5) | 0 | 0.0% (0 of 3) | 0 |
| plaw-118-5.pdf | 1 | notes in the margin | 100.0% (58 of 58) | 100.0% (4 of 4) | 100.0% (4 of 4) | 0 | 66.7% (2 of 3) | 0 |
| plaw-118-5.pdf | 2 | notes in the margin | 100.0% (60 of 60) | 100.0% (2 of 2) | 100.0% (2 of 2) | 0 | 33.3% (1 of 3) | 0 |

- **Order.** Of the ten pairs that broke, eight are in one letter, whose two address blocks stand side by side: such short blocks are read across ([Limits](../../docs/limits.md)).
- **Headers, footers and page numbers.** 28 of 50 count as kept. Nine of these are out of the text too: they were read in parts, such as a title and its number, and the score matches whole lines only. The other 19 stay on purpose. A header must come back on other pages before it is taken for one, these excerpts have one to three pages, and what only a header says stays once.
