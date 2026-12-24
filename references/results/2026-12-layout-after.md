# How 0.7.0 puts the lines of a page in order

Commit: 03e4fa523ce2c7dd411ef4c42b2463b0854fce30 (the code of ragnaroq 0.7.0)
Machine: 4 CPUs (Intel Xeon @ 2.10GHz), 15 GiB RAM, no GPU, Linux 6.18.44 x86_64, Python 3.12.3, pdfplumber 0.11.11
Date: 2026-12-24 (UTC)

[The layout reference set](../layout/README.md), read from the text layer without OCR. The rules were tuned on its tuning half. Then they were frozen and the held-out half, whose author wrote no rule and whose pages nobody who wrote one had seen, was scored once. 0.6.2 was scored on it in the same gate, to compare. [Before the work on columns](2026-12-layout-before.md) has the scores of 0.6.2 on the tuning half, and [Evaluating the layout](../../docs/evaluating.md#evaluating-the-layout) says what each score counts.

## The held-out half

| Goal of the release | Result | |
| --- | --- | --- |
| At least 98% of the pairs of neighbouring lines in order | 83.2% (1424 of 1712) | missed |
| At least 95% of the headings found | 80.4% (111 of 138) | missed |
| At least 95% of the lines called headings right | 94.1% (111 of 118) | missed |
| No table seen on a page that has none | 0 | met |

0.7.0:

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

- **Much better than 0.6.2, and short of the goals.** On pages that the rules were not made for, about one pair of lines in six is still broken, where 0.6.2 broke three in four. One heading in five is still missed.
- **The tuning half says too much.** There 99.5% of the pairs are in order and every heading is found (below). The difference between the halves is what the rules owe to the pages they were tuned on. For a layout of your own, expect the numbers of the held-out half.
- **No line of the text was left out as a header,** and no table was seen where there is none.

Which pages broke was not looked at. The report of a run quotes them, and the half would no longer be unseen.

## The tuning half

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
