# Reference sets

Documents whose correct text is known, for measuring how often RAGnaroq is wrong. See [docs/evaluating.md](../docs/evaluating.md) for the method.

The documents and questions for judging the chunking strategies of 0.4 are in [chunking/](chunking/README.md): ten generated documents the rules were tuned on and five public documents held out.

The questions for judging search in 0.6 are in [retrieval/](retrieval/README.md): 155 questions about the 48 documents of the names tuning set, each worded unlike its answer, split into a tuning half of 77 and a held-out half of 78. The embedding model and the fusion were chosen on the tuning half ([the tuning report](results/2026-12-08-retrieval-tuning.md)), and the held-out half was then scored once ([the held-out report](results/2026-12-08-retrieval-heldout.md)). [The 50,000-chunk timing](results/2026-12-08-serve-scale.md) gives the load, search and memory of a large folder, and the size of its vector index.

The pages for judging reading order and headings are in [layout/](layout/README.md): 15 generated pages and 10 pages of US government publications, each with its printed lines in the order a person reads them. They are the tuning set. Two held-out sets of 26 pages each, `layout/heldout/` and `layout/heldout-2/`, are closed: a gate of 0.7.0 scored each once, and gives its totals only ([the scores of 0.7.0](results/2026-12-layout-after.md), and [of 0.6.2](results/2026-12-layout-before.md)).

How fast RAGnaroq reads and searches is measured with [bench/make_corpus.py](bench/make_corpus.py), which makes the files, and [bench/run.py](bench/run.py), which times them. [The speed baseline](results/2026-12-speed-baseline.md) has the numbers of 0.6.1, and [Faster than 0.6.1](results/2026-12-faster-reading.md) those of 0.6.2, with the check that its output is the same. [bench/large.py](bench/large.py) makes and times one folder of many files, and [A folder of 20,000 files](results/2026-12-large-folder.md) has what it found. [Every model stage, run once with 0.6.1](results/2026-12-model-stages.md) has the time and the scores of EasyOCR, the third reader, the names model, the image describer and the embedding model on 4 CPUs.

The reference PDFs themselves are not stored here, since they are large images. They are rebuilt from public sources with the commands below, and the same input always gives byte-identical references.

## IRS forms and publications

These are born-digital and dense with numbers, dates and form layouts. As works of the US federal government, they are in the public domain. The IRS revises them, so the checksums record the exact versions measured, and the links are to its prior-year folder, which has all five: `irs-pdf/`, where they first came from, had newer revisions of the first three by December 2026.

| File | Source | Pages used | SHA-256 |
| --- | --- | --- | --- |
| `f1040.pdf` | https://www.irs.gov/pub/irs-prior/f1040--2025.pdf | 1–2 | `3d31c226df0d189ced80e039d01cf0f8820c1019681a0f0ca6264de277b7e982` |
| `fw4.pdf` | https://www.irs.gov/pub/irs-prior/fw4--2026.pdf | 1–2 | `92444d8856ce55d9e25dca8b6d1420634fc68b11e1ab1f760916ea29ddd312b2` |
| `p15.pdf` | https://www.irs.gov/pub/irs-prior/p15--2026.pdf | 5, 30 | `b46c3622439d8521e3a0faca4cd5b5ece3451b526f65f06a5e38d5c9f804c88b` |
| `p501.pdf` | https://www.irs.gov/pub/irs-prior/p501--2025.pdf | 2, 9 | `288b62a4917f3bc3df0bade7a22c23a8ae648ba9eb5086df5b8b50e881148ff6` |
| `p505.pdf` | https://www.irs.gov/pub/irs-prior/p505--2026.pdf | 3, 20 | `c69e87caa93cdefa4493f0ec1d8478b1ff9ec1329ee18c7b9d442f2dcb79c621` |

```bash
for f in f1040--2025 fw4--2026 p15--2026 p501--2025 p505--2026; do
  curl -s "https://www.irs.gov/pub/irs-prior/$f.pdf" -o "${f%--*}.pdf"
done
sha256sum f1040.pdf fw4.pdf p15.pdf p501.pdf p505.pdf   # compare with the table
ragnaroq reference make f1040.pdf --out refs/irs
ragnaroq reference make fw4.pdf --pages 1-2 --out refs/irs
ragnaroq reference make p15.pdf --pages 5,30 --out refs/irs
ragnaroq reference make p501.pdf --pages 2,9 --out refs/irs
ragnaroq reference make p505.pdf --pages 3,20 --out refs/irs
ragnaroq evaluate refs/irs --out results/irs --easyocr-models ~/easyocr-models
```

## The code-table stress test

This is a synthetic table of codes such as `R28C0` beside amounts such as `28,000`. Codes that mix letters and digits are where readers confuse O with 0, and B with 8, and can agree on the same mistake.

```bash
python references/make_code_table.py code-table.pdf
ragnaroq reference make code-table.pdf --pages 1-2 --out refs/codes
ragnaroq evaluate refs/codes --out results/codes --easyocr-models ~/easyocr-models
```

## Held-out set (0.2.0)

These pages were never used to tune the third-reader rule. With the rule frozen, the documents were read once, as the release gate for 0.2.0. The readings were scored twice: the first scoring failed the gate, and the second followed a correction to the answer key (see [the first run](#the-first-run-kept-on-record)). All five are public-domain IRS documents, downloaded on 24 November 2026.

| File | Source | Pages used | SHA-256 |
| --- | --- | --- | --- |
| `fw9.pdf` | https://www.irs.gov/pub/irs-pdf/fw9.pdf | 1–2 | `2d420cbb4123dcf1fb82595b2359cfbb5d81f00b9df9d359fcc7af361d093f53` |
| `f941.pdf` | https://www.irs.gov/pub/irs-pdf/f941.pdf | 1–2 | `38a3d8cf7a455101d52543c8c48e66202bc25c189ead878627e35c797c88e2ad` |
| `f1040sc.pdf` | https://www.irs.gov/pub/irs-pdf/f1040sc.pdf | 1–2 | `cc44e7d1150e54d991835814c1191f60a32617730ca9e50e6f532b51293a86b4` |
| `p596.pdf` | https://www.irs.gov/pub/irs-pdf/p596.pdf | 2–4 | `29e8c6695912318253743210fcd68aaa10ad874c76edcab4aa7dc4b23ff51dbf` |
| `i1040gi.pdf` | https://www.irs.gov/pub/irs-pdf/i1040gi.pdf | 10–12 | `482e9c487c608f1bbeaceef35bc3c0933e8b35443cfff447e4279d590468364a` |

That makes 20 references (5 documents, 4 profiles each), with 3,712 lines and 36,468 true words.

```bash
for f in fw9 f941 f1040sc p596 i1040gi; do curl -sO "https://www.irs.gov/pub/irs-pdf/$f.pdf"; done
sha256sum fw9.pdf f941.pdf f1040sc.pdf p596.pdf i1040gi.pdf   # compare with the table
ragnaroq reference make fw9.pdf f941.pdf f1040sc.pdf --pages 1-2 --out held-out/refs
ragnaroq reference make p596.pdf --pages 2-4 --out held-out/refs
ragnaroq reference make i1040gi.pdf --pages 10-12 --out held-out/refs
ragnaroq evaluate held-out/refs --out held-out/without --easyocr-models ~/easyocr-models
mkdir -p held-out/with && cp -r held-out/without/cache held-out/with/cache
ragnaroq evaluate held-out/refs --out held-out/with --easyocr-models ~/easyocr-models --third-reader
```

The second run starts from the first run's stored readings, so both runs decide the same base readings. Measured with Tesseract 5.3.4, EasyOCR 1.7.2 and PaddleOCR-VL-1.6 (PaddlePaddle/PaddleOCR-VL-1.6 at revision `132c45f52c0a`, bfloat16, CPU, 4 cores).

| Measure | Without third reader | With third reader |
| --- | --- | --- |
| Lines sent to a person | 1,072 | 625 (41.7% fewer) |
| Sent to a person although right | 467 | 84 |
| Accepted by rule | 2,640 | 3,087 |
| Accepted but wrong | 330 (12.5%) | 350 (11.3%) |
| Accepted with a wrong number, date or negation | 6 | 6 |

The third reader settled 447 lines. 20 of them were not exactly the answer key: all spacing, punctuation, or a line box that also covers a neighbouring field's words. None was wrong on a number, date or negation. It held back the lines where its reading failed a check: no match 491, validators 0, omission 47, underscore 10, neighbour 16. It read 1,024 crops in about 43 minutes, about 2.5 seconds a line, on a CPU with native bfloat16 (float32 CPUs are about 2.5 times slower).

The accepted-but-wrong count rose from 330 to 350 because more lines were accepted (2,640 to 3,087); the rate fell from 12.5% to 11.3%.

After the gate the neighbour check was tightened, which only holds lines back: the shipped rule, re-scored on the same readings, settles 440 lines (none wrong on a number, date or negation), sends 632 to a person (41.0% fewer than 1,072; 91 of them right), accepts 350 lines wrong (11.4%, against 12.5% without the third reader) and holds back 23 at the neighbour check.

### The first run, kept on record

The first run used the 0.1 answer key. It reported 6 lines settled by the third reader as wrong on a critical token (with the third reader: 27 accepted critical, 362 accepted wrong; without: 21 and 336). All 6 were Schedule C line labels printed "20b", "16b" and "16c" with no visible gap. The PDF stores an overprinted space, so the answer key said "20 b", while every reader read what is printed.

The owner chose to fix the answer key (words printed with no visible gap are one word, commit `fb2dddc`) and score again. The scans were byte-identical, only Schedule C's four truth files changed, and nothing was read again. No rule or threshold was changed after seeing the held-out set.

### Known limitation found on this set

The 6 accepted lines wrong on a number in both runs come from the two-reader rule that existed in 0.1, not from the third reader. In 5 of them, Tesseract and EasyOCR both read a "1" as "|" ("January |", "page |") and agree, so the line is accepted before the third reader is consulted. In the sixth, the Schedule C title, both readers missed the small "(Form 1040)". The 0.1 result of none on the IRS set does not hold on these documents. Fixed in 0.2.1: a lone "|" in text read from an image is flagged (`glyph.lone-bar`). Re-scored on the same readings, accepted lines wrong on a number fall from 6 to 1 with and without the third reader; 54 more lines go to a person, all of them already wrong, and no right line does.

### Next steps before relying on this result

Both were done in 0.2.2; see [the CBDT set](#cbdt-set-022) and [the re-score](#every-set-under-one-answer-key-022).

### From the spike

Before the build, the same rule was simulated on stored readings of the 0.1 reference sets. On the IRS set, lines sent to a person fell from 1,242 to about 650 (48% fewer), and on the code table from 322 to 178 (45% fewer), with no line settled wrong on a number, date or negation. Code-table lines took 8.7 seconds each on average, IRS lines 3.5 seconds.

## CBDT set (0.2.2)

Indian tax documents from the Central Board of Direct Taxes. They were downloaded by hand from incometaxindia.gov.in on 26 November 2026; the site refuses automated downloads. Only pages with their own text layer can be an answer key, so two of the five files sent were usable:

| File | Pages used | SHA-256 |
| --- | --- | --- |
| `circular-7-2026.pdf` (Circular No. 7/2026, extension of timelines for audit reports and ITRs) | 1 | `62e34ef5e8c82fcd12342cfd0aa28ed723aa90a141620117dff7017962ab2cda` |
| `notification-1-2026.pdf` (Notification No. 1/2026, Gazette of India, with a Hindi header) | 1 | `b8d9aee99cdd76ebce21687899863eb51688b1452c3a8e5933d60b962af6a318` |

Circulars 2/2024, 2/2026 and 6/2026 are scanned pages with the publisher's OCR laid invisibly over them ("Government of lndia"), and Circular 4/2026 is a plain scan. None has a known answer. They are kept for a later set whose answer key a person types.

```bash
ragnaroq reference make circular-7-2026.pdf notification-1-2026.pdf --out refs/cbdt
ragnaroq evaluate refs/cbdt --out results/cbdt --exclude-script Deva --easyocr-models ~/easyocr-models
ragnaroq evaluate refs/cbdt --out results/cbdt-third --exclude-script Deva --easyocr-models ~/easyocr-models --third-reader
```

`--exclude-script Deva` leaves the Hindi-only lines out; the notification's Hindi text layer is itself broken ("रािपत्र" for "राजपत्र"). The results, with the 0.2.2 rules and answer key (4 profiles, 379 lines):

| | Two readers | With the third reader |
| --- | --- | --- |
| Lines sent to a person | 134 | 74 (45% fewer) |
| Sent to a person although right | 94 | 36 |
| Accepted but wrong | 5 (2.0% of accepted) | 5 (1.6%) |
| Accepted with a wrong number, date or negation | 1 | 1 |

The third reader settled 60 lines, none of them wrong. The one accepted error on a number is a list number both readers dropped ("9. JCIT" read as "ICIT"); no text rule can see a number that is not there.

What this set found, and what 0.2.2 changed:

- **The answer key joined words a visible gap separates.** The notification places "2." and "Violation" a space apart without a space character, and the answer key said "2.Violation" while every reader read "2. Violation". It made 8 of the first run's 10 "wrong number" lines, including all 3 the third reader settled. Words now split at a gap of a fifth of the type size.
- **"Sth January".** Both readers read the date "5th January" as "Sth January" and agreed. A day holding a letter readers take for a digit is now flagged (`date.confusable-day`, policy 0.5). On all four sets it flags no line that was right.
- **Scans with a hidden text layer** are no longer taken as an answer key.

## Every set under one answer key (0.2.2)

The answer key changed twice since 0.1: words printed with no visible gap are one word (0.2.0), and a visible gap separates words without a space character (0.2.2). Every set was made again; the scans are byte-identical, and only the truth files of Form 1040, Publication 501 and the notification changed. Scored again on the stored readings with the 0.2.2 rules (low-resolution scans read at 300 dpi):

| Set | Accepted | Accepted but wrong | Wrong number, date or negation | Sent to a person |
| --- | --- | --- | --- | --- |
| IRS (0.1 set) | 71.9% | 5.2% of accepted | 0 | 1,255 |
| Code table | 7.5% | 0 | 0 | 322 |
| Held-out IRS, two readers | 69.7% | 10.7% | 1 | 1,126 |
| Held-out IRS, with the third reader | 81.5% | 9.8% | 1 | 686 |
| CBDT, two readers | 64.6% | 2.0% | 1 | 134 |
| CBDT, with the third reader | 80.5% | 1.6% | 1 | 74 |

The two remaining errors are both misses the two readers share, before the third reader is consulted: the small "(Form 1040)" in a title, and a dropped list number. The third reader settled 500 lines across the two sets it ran on, none wrong on a number, date or negation.

## Checked again for 0.3.0

0.3.0 changed the output format (schema 0.3.0) and added readers for other files, and left the PDF engine as it was. To check, the four PDF sets were scored again from their stored readings under the 0.3.0 code, with no OCR and no third-reader run. The answer keys and scans are the 0.2.2 ones. Nothing moved:

| Set | Accepted | Accepted but wrong | Wrong number, date or negation | Sent to a person | 0.2.2 |
| --- | --- | --- | --- | --- | --- |
| IRS (0.1 set) | 71.9% | 5.2% of accepted | 0 | 1,255 | same |
| Code table | 7.5% | 0 | 0 | 322 | same |
| Held-out IRS, two readers | 69.7% | 10.7% | 1 | 1,126 | same |
| Held-out IRS, with the third reader | 81.5% | 9.8% | 1 | 686 | same |
| CBDT, two readers | 64.6% | 2.0% | 1 | 134 | same |
| CBDT, with the third reader | 80.5% | 1.6% | 1 | 74 | same |

The IRS and code-table readings are the stored ones, with the low-resolution scans read at 300 dpi. The held-out and CBDT readings of the third reader are the stored ones: no crop was read again. The stored readings are used as they were made: a reading's key holds the reading format (`0.2.0`), not the schema version, so 0.2 readings keep their keys under 0.3.0. As a check, the CBDT set was scored with `ragnaroq evaluate` from an unmodified copy of its 0.2.2 cache, with OCR made to fail if called: all 8 readings were found, none was read again, and the result is the 0.2.2 row (64.6%, 2.0%, 1, 134).

## The demo folder (0.3.0)

[`demo/`](demo) holds awkward files for the exact formats: Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV, each with a hand-written `<file>.expected.jsonl`. `references/make_demo_folder.py` records how they were made. The files are committed, because Office files embed timestamps and cannot be made again byte for byte.

```bash
ragnaroq evaluate references/demo --out results/demo
```

Every exact-format file scores `ok`: every expected anchor is present with the right text, and each case that must be flagged is flagged. The cases are listed in [docs/evaluating.md](../docs/evaluating.md#exact-formats-the-demo-folder). To see an index of the folder, run `ragnaroq index` on a copy. It exits `1`, because `bomb.xml`, an XML entity bomb, is refused on purpose (`xml.entities`).

## The signs folder

[`signs/`](signs) holds five small files, for the formats that can set a number above or below the line: Word, PowerPoint, Excel, HTML and Markdown, each with a hand-written `<file>.expected.jsonl`. They hold what 0.7.1 and the work after it read otherwise than before:

- a raised number after a number (`5,000¹`) and a power (`10⁶`);
- a lowered number beside a digit (`log₂8`), and a fraction with its halves raised and lowered (`2¹⁄₂`);
- in the Word file, Word's hyphen that never breaks (`FY 2024-25`) and a `×` that Word takes from the font Symbol by its code;
- in the Word file and on the slide, a `£` that is set in Symbol, which the page shows as `≤`, and a tick of Wingdings. The key of the tick has no text: its line must carry `docx.symbol` or `pptx.symbol`, because the reader does not know that font.

`references/make_signs_folder.py` records how they were made, and fixes every date in them. They are beside the demo folder and not in it, because tests count the files of the demo folder and compare them with what earlier versions read.

```bash
ragnaroq evaluate references/signs --out results/signs
```

Every file scores `ok`. Under the code of 0.7.0 none of the five does, and none under 0.7.1 either, which reads the raised numbers and the hyphen but not the rest.

## Results

Each run below used Tesseract 5.3.4 and EasyOCR 1.7.2 (English) on a CPU, with the default policy (agreement threshold 0.90), on the four profiles: clean, low-res, blurred and tilted.

| Run | Lines | Accepted | Accepted but wrong | Wrong number, date or negation | Sent to a person | Sent although right |
| --- | --- | --- | --- | --- | --- | --- |
| [IRS, 23 November 2026](results/2026-11-23-irs.md) | 4,476 | 72.5% | 6.7% of accepted | **0.15%** of accepted (5 lines) | 27.5% | 57.7% of flagged |
| [Code table, 23 November 2026](results/2026-11-23-code-table.md) | 348 | 16.1% | 53.6% of accepted | **53.6%** of accepted (30 lines) | 83.9% | 57.5% of flagged |
| [IRS, with the code rule and low-res reading](results/2026-11-23-irs-code-rule-low-res.md) | 4,468 | 72.3% | 6.2% of accepted | **0** | 27.7% | 58.0% of flagged |
| [Code table, with the code rule and low-res reading](results/2026-11-23-code-table-code-rule-low-res.md) | 348 | 7.5% | 0 | **0** | 92.5% | 57.1% of flagged |
| [IRS, strict mode (`--same-letters`)](results/2026-11-23-irs-same-letters.md) | 4,468 | 62.8% | 3.5% of accepted | **0** | 37.2% | 62.7% of flagged |

### What the runs show

**The first runs** (policy 0.1) found that every critical error let through was one kind: both readers made the same letter–digit mistake inside a code. Examples are `11320B` read as `113208`, `R28C0` as `R28CO`, and `(b)` as `(6)`. All five on the IRS set came from the low-resolution profile. The agreement threshold cannot catch these, because the readers agree exactly.

**Two changes then brought critical errors to zero on both sets:**

- **The code rule (policy 0.2).** In text read from an image, a code that mixes letters and digits is flagged when it holds a letter readers take for a digit, or a bracket the line never pairs. On the IRS set it costs 10 more lines sent to a person; the code table now goes almost entirely to a person, as a page of `R28C0`-style codes should.
- **Reading low-resolution scans at 300 dpi.** A scanned page whose image holds under 150 dots per inch is read at 300 instead of 200. On the 110-dpi references this removed the three errors no text rule can see (`113208`, `102200`, `(6)`) and a quarter of all accepted mistakes. It costs about 1.7 times the reading time, for those pages only.

**What is left:**

- **Accepted lines with other mistakes, 6.2% of accepted.** About half are harmless symbols, such as checkbox drawings read as `[_]`. The other half are letter slips, such as `Hf you` for *If you*. A letter slip gets through when the readers differ by a letter or two, because the line is accepted with the first reader's text.

  **Strict mode (`--same-letters`)** requires the readers to have the same letters and digits, not only to be similar. It cuts the letter slips let through from 90 to 8. But in most lines where the readers differ by a letter, the first reader was right and the second slipped. So strict mode sends 324 correct lines to a person to catch 82 slips, and the accepted share falls from 72.3% to 62.8%. It is an option for word-perfect needs, such as legal text and citations, not the default. Since 0.2.0, the third reader looks only at lines the two readers disagree on, so a letter slip both readers share, or one within the agreement threshold, is still accepted.
- **Lines sent to a person although right, 58% of flagged.** That is the price of caution; the next experiments should lower it.

The runs in this table were measured with the 0.1 answer key, before words printed with no visible gap were joined into one word (0.2.0). These runs were not scored again. The held-out set above uses the new answer key.

These are synthetic scans of born-digital pages: a best case for real paper. See [the limits](../docs/evaluating.md#limits-of-synthetic-references).
