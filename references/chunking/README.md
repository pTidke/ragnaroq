# Chunking reference set

The set has two halves, used differently. The tuning half is generated documents that the chunking rules were tuned on; the held-out half is real public documents that the release gate scores once. The tuning half comes first, then the held-out half.

# Tuning half: generated documents

`generated/` holds ten invented documents, one for each feature a strategy depends on: `notice.pdf` (numbered paragraphs, provisos and an explanation), `contract.docx` (definitions), `faq.docx` (questions and answers), `manual.md` and `manual.html` (sections), `deck.pptx` (slides), `rates.xlsx` (a 300-row sheet), `table.json` and `records.json` (a table and records as JSON), and `essay.md` (long plain prose). `make_generated.py` builds them: run `python references/chunking/make_generated.py` and every file comes out byte for byte as committed (dates are fixed, zip entries carry a fixed date, PDFs are built with reportlab's `invariant=1`; a test makes them again and compares the bytes). A new release of reportlab, python-docx, python-pptx, openpyxl or zlib can change those bytes: if that test fails on an unchanged repository, run `make_generated.py` again and commit the new files.

`generated.questions.jsonl` holds 61 hand-written questions over them (faq 12, notice 10, deck 7, contract 6, records 5, table 5, essay 5, manual.md 4, manual.html 4, rates 3). It has the same format as the held-out file, and a test checks that each answer is a passage copied from the document as `ragnaroq convert` reads it, occurring exactly once.

```
ragnaroq evaluate references/chunking/generated --chunking references/chunking/generated.questions.jsonl --out DIR
```

exits 0 (no answer is missing from every 0.4 chunk). Its report is `../results/2026-11-27-chunking-generated.md`: 0.4 reaches MRR 0.830 and 44 of 61 questions at rank 1 against 0.3's 0.764 and 40; top 3 is 57 against 51, top 10 is 60 against 58, with 86 chunks of 614 characters on average against 117 of 429.

### Question fixes made while tuning

Four questions of the tuning half could not be answered by any chunk of 0.3 or 0.4, and the evaluator was not changed to suit them (`is_hit` stays a whitespace-normalised substring of a chunk's `text`, BM25 and the 0.3 baseline are as they were):

- Lines 42 to 44 (`rates.xlsx`) had answers such as `R017 Cedar post Grade C 2.4 metres East depot 64`, which run across the cells of a row. A table chunk's `text` is a Markdown grid (`| R017 | Cedar post Grade C | 2.4 metres | East depot | 64 |`), so no chunk holds that phrase, in 0.3 or in 0.4. Each now asks for the item code of one row, described by its other cells, and its answer is the code cell (`R017`, `R120`, `R300`), which occurs once and which the grid holds whole.
- Line 11 asked `How long is a library membership card valid and who may join?`, two things, and its answer covered one. It now asks `Who may join the library?`; the answer is unchanged.

The length rule of the answers test (at least 40 characters) now exempts a spreadsheet's answers, which are one cell.

### Thresholds

None changed. Each generated document gets the kind and the strategy the tests in `tests/test_rules.py` name (table below), so `src/ragnaroq/semantic/rules.py` is as the design set it, and 0.4's MRR and top 3 on the tuning half are above 0.3's, so there was no cause to look for.

| File | Kind | Strategy |
| --- | --- | --- |
| `notice.pdf`, `contract.docx` | numbered | numbered-paragraphs |
| `faq.docx` | faq | question-answer |
| `manual.md`, `manual.html` | sectioned | sections |
| `deck.pptx` | slides | slides |
| `rates.xlsx` | spreadsheet | table-rows |
| `table.json` | data | table-rows |
| `records.json` | data | records |
| `essay.md` | prose | sentences |

### The gate tests found one defect

`tests/test_gates.py` checks, on every document of the demo folder, the generated set, the public set and a fourth set, `tests/fixtures/gates/`, that no chunk cuts a word or a sentence, that no definition chunk is over `max_chars`, that provisos stay with their paragraph, that no question is apart from its answer, that every metadata value is grounded, that no text of a kept line is missing from every chunk, and that two runs give identical files, run in two interpreters with different hash seeds (structure only: nothing there ranks or scores a chunk). The word gate fails a cut inside any word, number or address (`1,200`, `e-mail`) and exempts only the hard cut of a word wider than the limit. The fourth set is small hand-made documents (a notice as Markdown, Word and PDF, and a FAQ) whose provisos and explanations are paragraphs of their own after numbered paragraphs, some long enough to be split; the demo, generated and public documents have almost none, so without it the proviso gate had nothing to judge. `tests/fixtures/gates/make_gates.py` builds it byte for byte. The proviso and question gates run over it at the default chunk size and at `chunk_chars` 300, and a test breaks the real chunker on purpose (each body paragraph of a numbered unit in a piece of its own; a split answer without its question) and expects the gate to fail. The gates found one defect, on a public document: a definition chunk began at the quoted term (`“dependent” means ...`) and so cut its sentence. A definition chunk is now always whole sentences: it is widened to the sentence or sentences that hold the definition (the rule of the design, section 5); when those are longer than `max_chars` they are cut into pieces of whole sentences, each marked `part_of` and listing the term, and a single sentence longer than the limit is cut by words and carries `chunk.long-sentence`.

### How the halves are used

The rules were tuned on the generated half only. The public half below was committed before any of the new strategies were written, and its questions were not read while tuning; its documents were read only by the structural gates above, which never read its questions, and the one defect they found there is the definition cut described above. The public half is scored once, by the release gate (0.4's MRR and top 3 each at least 0.3's).

### The held-out score

Scored once, at commit c942a47, after the rules were frozen; the report is `references/results/2026-11-27-chunking-public.md`.

| Chunker | Top 1 | Top 3 | Top 10 | MRR | Mean chars | Chunks |
| --- | --- | --- | --- | --- | --- | --- |
| 0.3 | 38 (59%) | 51 (80%) | 58 (91%) | 0.701 | 609 | 484 |
| 0.4 | 43 (67%) | 53 (83%) | 60 (94%) | 0.760 | 580 | 541 |

The gate passes: 0.4's MRR is 0.760 against 0.3's 0.701, and its top 3 is 53 against 51. Two questions (the 2025 standard deduction for joint returns and for heads of household, lines 24 and 25 of `public.questions.jsonl`) are hit by neither chunker, so the command exits 1. Their answers are rows of a table in `rp-24-40.pdf` written as running text (`Heads of Households (§ 1(j)(2)(B)) $22,500`), while a table chunk's text is a Markdown grid (`| Heads of Households (§ 1(j)(2)(B)) | $22,500 |`), so no chunk of 0.3 or of 0.4 can hold the passage whole, although both hold the row. This is the flaw the tuning half's sheet questions had; there it was fixed before tuning, but the held-out questions are not changed after scoring, so the two count as misses for both chunkers.

# Held-out half: public documents

> **Note of 10 December 2026: this half is a development set now.** The audit of release 0.6.1 opened it. Two of the audit's reviews had copied held-out files into their scratch folders. The five documents were indexed, statistics of their chunks were computed (token counts, tiny chunks, sentence boundaries) and a few chunk texts were printed. The 64 questions were run as search queries to count repeated hits, and up to three of them were printed with the cites of their hits. No answer was scored. The [score above](#the-held-out-score) was made before that, on 27 November 2026, so it stands. From now on rules may be tuned on this half, and no score on it may be called held-out. The next chunking gate needs a new held-out set ([plan of action](../../docs/superpowers/plans/2026-12-10-audit-plan-of-action.md#held-out-data-the-audit-opened)).

Real public documents with hand-written questions, used to judge the chunking strategies of release 0.4 with `ragnaroq evaluate FOLDER --chunking QUESTIONS`. The questions in `public.questions.jsonl` were committed before any of the new chunking strategies were written, so the chunker could not be fitted to them. The release gate scores this set once.

Each question names a document (`path`, relative to `public/`), and its `answer` is a phrase or sentence copied verbatim from the text of that document as `ragnaroq convert` reads it (PDF text layer, no OCR), occurring exactly once in it. A test checks this. One answer changed by one character on 24 December 2026: it ends at a footnote mark of `p501.html`, which is read as a superscript digit since then (`Mexico.¹`, where it was `Mexico.1`). There are 64 questions: 23 for the sectioned publication, 23 for the numbered revenue procedure and 18 for the FAQ pages.

## Documents

All were downloaded on 2026-11-27 from irs.gov. They are works of the US federal government and so in the public domain.

| File | Kind | Source | SHA-256 |
| --- | --- | --- | --- |
| `p501.html` | sectioned | https://www.irs.gov/publications/p501 (537,858 bytes) | `de148b5d6b76a0e689710f7d1e7abe303d5d4715b7a312f6a00df6ff6c341032` |
| `rp-24-40.pdf` | numbered | https://www.irs.gov/pub/irs-drop/rp-24-40.pdf | `4de9db6b6662b5c305a59100a027051628823b42fd5817ea4e383ad4c302af1f` |
| `faq-address-changes.html` | FAQ | https://www.irs.gov/faqs/irs-procedures/address-changes | `71b5b05e301cbbca51227b6c27f8bd93cb23700cabf469800377678c67aaae07` |
| `faq-refund-inquiries.html` | FAQ | https://www.irs.gov/faqs/irs-procedures/refund-inquiries | `23cb544589c9ae00a298688686ea04228bc904bb69b37bdb03c838b9358de0a8` |
| `faq-amended-returns.html` | FAQ | https://www.irs.gov/faqs/electronic-filing-e-file/amended-returns | `cb0f56879de835d8b2c11d6a4403856e7897bddbc19d81a3708bea6d3e356b68` |

The FAQ pages include irs.gov's site navigation; the questions target the FAQ content only.

## Deviations from the design

- Publication 501 is the HTML edition, not its PDF (https://www.irs.gov/pub/irs-pdf/p501.pdf). The PDF's two columns are read interleaved line by line (the reader has no multi-column reading order yet), which would measure the reader rather than the chunker.
- The design said the documents would be fetched by a `ragnaroq reference chunking` command. They are committed instead, and no fetch command exists. irs.gov's HTML pages change daily, so a download pinned by hash could not be rebuilt; committing the files keeps the set fixed.
- The US Code could not be reached from the build environment (uscode.house.gov, govinfo.gov and law.cornell.edu are blocked), so Revenue Procedure 2024-40, with numbered paragraphs such as `.15 Standard Deduction.` and `(1) In general.`, stands in for numbered subsections.
