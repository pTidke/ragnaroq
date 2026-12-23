# How 0.6.2 puts the lines of a page in order

Commit: c4c3c6f3fba17160563325231df771e51b62e330 (ragnaroq 0.6.2; PDFs are read as in the release, only the scorer and its pages are new)
Machine: 4 CPUs (Intel Xeon @ 2.30GHz), 15 GiB RAM, no GPU, Linux 6.18.44 x86_64, Python 3.12.3, pdfplumber 0.11.11
Date: 2026-12-23 (UTC)

What the work on columns, running headers and headings is measured against: the tuning half of [the layout reference set](../layout/README.md), scored with

```bash
ragnaroq evaluate --layout references/layout/tuning --out DIR
```

[Evaluating the layout](../../docs/evaluating.md#evaluating-the-layout) says what each score counts. What the numbers show:

- **Columns are read across.** The eight real pages in columns keep between 0% and 4% of their pairs of neighbouring lines. The generated pages with columns or a sidebar keep up to half: the lines that have nothing beside them.
- **One column is read right.** Three of the four generated pages with one column keep every pair. The fourth is the letter, whose two address blocks are read across. The two pages of the law keep about four pairs in five, because the notes in the margin join the lines beside them.
- **Headings.** 46 of 149 are found. Of the 103 that are missed, 90 have other text beside them and are part of a longer line. The other 13 have a line to themselves: headings in capitals, in italics or with a number at the size of the text, and the second line of two headings of the law. Of the 59 labelled lines called headings, 13 are none: five entries of a table of contents, four lines that begin with a bold label, two lines of names in bold, the first row of a table and a pull quote. The reader also calls 12 running headers and page numbers headings, and 16 lines that it joined from two or three standing side by side. The score leaves both aside, because neither is a line of the text.
- **Running headers, page numbers and printer's marks** all stay in the text.
- **No false table.** 0.6.2 sees only tables with ruled lines.

## Scores

25 pages of 14 PDFs. Each share is of lines, or of pairs of neighbouring lines, added up over the pages.

| Pages | Count | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 25 | 13.7% (263 of 1916) | 30.9% (46 of 149) | 78.0% (46 of 59) | 0 | 0.0% (0 of 50) | 0 |
| generated | 15 | 32.9% (158 of 480) | 47.8% (32 of 67) | 78.0% (32 of 41) | 0 | 0.0% (0 of 15) | 0 |
| real | 10 | 7.3% (105 of 1436) | 17.1% (14 of 82) | 77.8% (14 of 18) | 0 | 0.0% (0 of 35) | 0 |

## Pages

| File | Page | Layout | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bulletin.pdf | 1 | three columns | 0.0% (0 of 56) | 50.0% (4 of 8) | 100.0% (4 of 4) | 0 | 0.0% (0 of 1) | 0 |
| bulletin.pdf | 2 | two columns, table in one | 8.1% (3 of 37) | 16.7% (1 of 6) | 100.0% (1 of 1) | 0 | 0.0% (0 of 1) | 0 |
| circular.pdf | 1 | two columns, offset | 3.1% (1 of 32) | 0.0% (0 of 6) | none | 0 | none | 0 |
| handbook.pdf | 1 | two columns, level | 7.5% (3 of 40) | 50.0% (2 of 4) | 100.0% (2 of 2) | 0 | 0.0% (0 of 2) | 0 |
| handbook.pdf | 2 | two columns, unequal | 50.0% (18 of 36) | 50.0% (2 of 4) | 100.0% (2 of 2) | 0 | 0.0% (0 of 2) | 0 |
| handbook.pdf | 3 | two columns, table across | 31.0% (9 of 29) | 0.0% (0 of 2) | 0.0% (0 of 1) | 0 | 0.0% (0 of 2) | 0 |
| leaflet-left.pdf | 1 | sidebar left | 16.1% (5 of 31) | 57.1% (4 of 7) | 100.0% (4 of 4) | 0 | none | 0 |
| leaflet-right.pdf | 1 | sidebar right | 38.7% (12 of 31) | 57.1% (4 of 7) | 80.0% (4 of 5) | 0 | none | 0 |
| letter.pdf | 1 | one column, letter | 66.7% (16 of 24) | none | 0.0% (0 of 1) | 0 | none | 0 |
| manual.pdf | 1 | one column, contents | 100.0% (16 of 16) | 100.0% (1 of 1) | 16.7% (1 of 6) | 0 | 0.0% (0 of 2) | 0 |
| manual.pdf | 2 | one column, numbered items | 100.0% (23 of 23) | 100.0% (4 of 4) | 100.0% (4 of 4) | 0 | 0.0% (0 of 2) | 0 |
| notice.pdf | 1 | one column, labels and values | 100.0% (24 of 24) | 100.0% (3 of 3) | 100.0% (3 of 3) | 0 | none | 0 |
| paper.pdf | 1 | title over two columns | 50.0% (17 of 34) | 83.3% (5 of 6) | 83.3% (5 of 6) | 0 | 0.0% (0 of 1) | 0 |
| paper.pdf | 2 | two columns, justified | 0.0% (0 of 35) | 0.0% (0 of 5) | none | 0 | 0.0% (0 of 1) | 0 |
| paper.pdf | 3 | two columns, figure | 34.4% (11 of 32) | 50.0% (2 of 4) | 100.0% (2 of 2) | 0 | 0.0% (0 of 1) | 0 |
| cfr-2024-2-182.pdf | 1 | two columns | 1.9% (2 of 106) | 25.0% (4 of 16) | 100.0% (4 of 4) | 0 | 0.0% (0 of 4) | 0 |
| cfr-2024-2-182.pdf | 2 | two columns | 1.0% (1 of 101) | 12.5% (2 of 16) | 100.0% (2 of 2) | 0 | 0.0% (0 of 4) | 0 |
| fr-2026-26096.pdf | 1 | three columns | 0.0% (0 of 204) | 0.0% (0 of 4) | none | 0 | 0.0% (0 of 3) | 0 |
| fr-2026-26230.pdf | 1 | three columns | 0.0% (0 of 174) | 0.0% (0 of 12) | none | 0 | 0.0% (0 of 6) | 0 |
| fr-2026-26230.pdf | 2 | three columns | 3.8% (6 of 157) | 17.6% (3 of 17) | 100.0% (3 of 3) | 0 | 0.0% (0 of 3) | 0 |
| irs-p501-2025.pdf | 1 | three columns | 0.0% (0 of 195) | 25.0% (1 of 4) | 50.0% (1 of 2) | 0 | 0.0% (0 of 3) | 0 |
| irs-p501-2025.pdf | 2 | three columns | 0.5% (1 of 198) | 0.0% (0 of 2) | 0.0% (0 of 2) | 0 | 0.0% (0 of 3) | 0 |
| irs-p501-2025.pdf | 3 | three columns | 1.1% (2 of 183) | 20.0% (1 of 5) | 50.0% (1 of 2) | 0 | 0.0% (0 of 3) | 0 |
| plaw-118-5.pdf | 1 | notes in the margin | 81.0% (47 of 58) | 75.0% (3 of 4) | 100.0% (3 of 3) | 0 | 0.0% (0 of 3) | 0 |
| plaw-118-5.pdf | 2 | notes in the margin | 76.7% (46 of 60) | 0.0% (0 of 2) | none | 0 | 0.0% (0 of 3) | 0 |

## Pairs that broke

The first 5 of each page that keeps less than 98% of its pairs.

### bulletin.pdf, page 1

- "NOTICES OF WORKS" and then "Repairs to the Upper Main, and Days"
- "Repairs to the Upper Main, and Days" and then "Without Water"
- "Without Water" and then "AGENCY: Water Board of the Valley."
- "AGENCY: Water Board of the Valley." and then "ACTION: Notice."
- "ACTION: Notice." and then "SUMMARY: The board will replace"

and 51 more.

### bulletin.pdf, page 2

- "Days and Streets" and then "The table gives the day for each street. The water is off"
- "The table gives the day for each street. The water is off" and then "between the two hours shown, and may be brown for a short"
- "between the two hours shown, and may be brown for a short" and then "time after. Let the cold tap run until it is clear, and do not use"
- "time after. Let the cold tap run until it is clear, and do not use" and then "the washing machine before that."
- "the washing machine before that." and then "TABLE 1. DAYS WITHOUT WATER"

and 29 more.

### circular.pdf, page 1

- "BOOKS ON LOAN" and then "A reader may have eight books at home at one"
- "A reader may have eight books at home at one" and then "time. The loan runs for three weeks, and the"
- "time. The loan runs for three weeks, and the" and then "date is stamped inside the cover. Maps,"
- "date is stamped inside the cover. Maps," and then "newspapers and the books on the red shelf are"
- "newspapers and the books on the red shelf are" and then "read in the library only."

and 26 more.

### handbook.pdf, page 1

- "Berths" and then "The harbour has sixty berths for small boats"
- "The harbour has sixty berths for small boats" and then "and four for ships. A berth is given for one"
- "and four for ships. A berth is given for one" and then "year at a time, from the first of April. The"
- "year at a time, from the first of April. The" and then "clerk keeps a list of those who wait, and"
- "clerk keeps a list of those who wait, and" and then "offers a free berth to the first name on it."

and 32 more.

### handbook.pdf, page 2

- "Fees" and then "The fee for a berth depends on the length of"
- "The fee for a berth depends on the length of" and then "the boat and on the months it stays.¹ It is"
- "the boat and on the months it stays.¹ It is" and then "paid in four parts, on the first day of each"
- "paid in four parts, on the first day of each" and then "quarter. A bill is sent two weeks before."
- "quarter. A bill is sent two weeks before." and then "Owners who pay for the whole year at once"

and 13 more.

### handbook.pdf, page 3

- "Depth of the water" and then "The depth is measured every spring, when"
- "The depth is measured every spring, when" and then "the silt of the winter has settled. The figures"
- "the silt of the winter has settled. The figures" and then "in the table are for the lowest water of the"
- "in the table are for the lowest water of the" and then "year. The wind can take another thirty"
- "year. The wind can take another thirty" and then "centimetres away, so a careful owner leaves"

and 15 more.

### leaflet-left.pdf, page 1

- "A garden of your own" and then "Opening hours"
- "Opening hours" and then "Monday to Friday"
- "Monday to Friday" and then "8 am to 6 pm"
- "8 am to 6 pm" and then "Saturday"
- "9 am to 1 pm" and then "Closed on Sunday"

and 21 more.

### leaflet-right.pdf, page 1

- "Thirty families on the islands move house every year, and most of them" and then "have no road to do it on. The harbour lends them a flat boat and a skipper"
- "have no road to do it on. The harbour lends them a flat boat and a skipper" and then "for one day. All you need is a dry morning and some friends."
- "for one day. All you need is a dry morning and some friends." and then "Before the day"
- "Before the day" and then "Ring the office two weeks before. Say how many rooms you have, and"
- "whether there is a piano. The skipper comes to look at the way from the" and then "house to the water, and tells you how many hands you need."

and 14 more.

### letter.pdf, page 1

- "Mr Tobias Lind" and then "Lind and Daughters, Crane Hire"
- "Lind and Daughters, Crane Hire" and then "4 Foundry Road"
- "4 Foundry Road" and then "Port Elm"
- "Port Elm" and then "Harbour Office"
- "Harbour Office" and then "12 Quay Street"

and 3 more.

### paper.pdf, page 1

- "lowest cost, and the cost can be known a year before." and then "1. Introduction"
- "1. Introduction" and then "Small harbours are seldom measured. Their owners"
- "Small harbours are seldom measured. Their owners" and then "know that the water grows shallow, because boats"
- "know that the water grows shallow, because boats" and then "begin to touch the ground, but they do not know how"
- "begin to touch the ground, but they do not know how" and then "fast, or why. A harbour that is dredged too late loses its"

and 12 more.

### paper.pdf, page 2

- "2. The gauges" and then "Three gauges were fixed to the walls of the harbour in"
- "Three gauges were fixed to the walls of the harbour in" and then "March. Each one is a steel pipe, open at the foot, with a"
- "March. Each one is a steel pipe, open at the foot, with a" and then "float inside. A wire leads from the float to a drum, and"
- "float inside. A wire leads from the float to a drum, and" and then "a pen draws the height of the water on a strip of paper"
- "a pen draws the height of the water on a strip of paper" and then "that is changed once a week."

and 30 more.

### paper.pdf, page 3

- "4. What was found" and then "The ground rose in every one of the ten years. In a"
- "The ground rose in every one of the ten years. In a" and then "quiet year it rose by four centimetres, and in the year of"
- "quiet year it rose by four centimetres, and in the year of" and then "the two storms by twenty-six.¹ The inner basin filled"
- "the two storms by twenty-six.¹ The inner basin filled" and then "first. The silt was finest there, and so soft that the pole"
- "first. The silt was finest there, and so soft that the pole" and then "sank into it under its own weight."

and 16 more.

### cfr-2024-2-182.pdf, page 1

- "agency’s awards that are consistent" and then "with the guidance in this part. When"
- "with the guidance in this part. When" and then "adopted by a Federal agency, the provi-"
- "adopted by a Federal agency, the provi-" and then "sions of the guidance have regulatory"
- "sions of the guidance have regulatory" and then "effect for that agency’s awards."
- "effect for that agency’s awards." and then "(b) Must address some matters for"

and 99 more.

### cfr-2024-2-182.pdf, page 2

- "application of this part would be incon-" and then "sistent with the international obliga-"
- "sistent with the international obliga-" and then "tions of the United States or the laws"
- "tions of the United States or the laws" and then "or regulations of a foreign government."
- "or regulations of a foreign government." and then "§ 182.125 Does this part affect the Fed-"
- "§ 182.125 Does this part affect the Fed-" and then "eral contracts that I receive?"

and 95 more.

### fr-2026-26096.pdf, page 1

- "for the exporters and producers" and then "individually investigated.’’"
- "individually investigated.’’" and then "In this administrative review, we"
- "In this administrative review, we" and then "preliminarily calculated weighted-"
- "preliminarily calculated weighted-" and then "average dumping margins for the"
- "average dumping margins for the" and then "mandatory respondents, Prinx and"

and 199 more.

### fr-2026-26230.pdf, page 1

- "Rules and Regulations" and then "This section of the FEDERAL REGISTER"
- "This section of the FEDERAL REGISTER" and then "contains regulatory documents having general"
- "contains regulatory documents having general" and then "applicability and legal effect, most of which"
- "applicability and legal effect, most of which" and then "are keyed to and codified in the Code of"
- "are keyed to and codified in the Code of" and then "Federal Regulations, which is published under"

and 169 more.

### fr-2026-26230.pdf, page 2

- "10 work-hours × $85 per hour = $850 ........................................................................ $0 $850 $11,050" and then "The FAA estimates the following"
- "The FAA estimates the following" and then "costs to do any necessary on-condition"
- "costs to do any necessary on-condition" and then "action that would be required based on"
- "action that would be required based on" and then "the results of any required actions. The"
- "the results of any required actions. The" and then "FAA has no way of determining the"

and 146 more.

### irs-p501-2025.pdf, page 1

- "• Married filing jointly." and then "• Married filing separately."
- "• Married filing separately." and then "• Head of household."
- "• Head of household." and then "• Qualifying surviving spouse."
- "• Qualifying surviving spouse." and then "If more than one filing status applies to you,"
- "If more than one filing status applies to you," and then "choose the one that will give you the lowest tax."

and 190 more.

### irs-p501-2025.pdf, page 2

- "You may want to file separately if:" and then "• You believe your spouse isn’t reporting all"
- "• You believe your spouse isn’t reporting all" and then "of their income, or"
- "of their income, or" and then "• You don’t want to be responsible for any"
- "• You don’t want to be responsible for any" and then "taxes due if your spouse doesn’t have"
- "taxes due if your spouse doesn’t have" and then "enough tax withheld or doesn’t pay enough"

and 192 more.

### irs-p501-2025.pdf, page 3

- "2. Your spouse died in 2023 or 2024 and you" and then "didn’t remarry before the end of 2025."
- "didn’t remarry before the end of 2025." and then "3. You have a child or stepchild (not a foster"
- "3. You have a child or stepchild (not a foster" and then "child) whom you can claim as a dependent"
- "child) whom you can claim as a dependent" and then "or could claim as a dependent except that,"
- "or could claim as a dependent except that," and then "for 2025:"

and 176 more.

### plaw-118-5.pdf, page 1

- "IN THE SENATE." and then "(a) FISCAL YEAR 2024.—For the purpose of enforcing the"
- "(a) FISCAL YEAR 2024.—For the purpose of enforcing the" and then "Congressional Budget Act of 1974 (2 U.S.C. 621 et seq.) and"
- "years 2025 through 2033." and then "(b) COMMITTEE ALLOCATIONS, AGGREGATES, AND LEVELS.—The"
- "(b) COMMITTEE ALLOCATIONS, AGGREGATES, AND LEVELS.—The" and then "Chairman of the Committee on the Budget of the Senate shall"
- "Chairman of the Committee on the Budget of the Senate shall" and then "submit a statement for publication in the Congressional Record"

and 6 more.

### plaw-118-5.pdf, page 2

- "Time periods." and then "Applicability."
- "Applicability." and then "Deadline."
- "Deadline." and then "Congressional"
- "Congressional" and then "Record,"
- "Record," and then "publication."

and 9 more.
