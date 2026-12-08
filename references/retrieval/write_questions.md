# How the retrieval questions were written

The questions were written by an AI agent reading each document of the corpus as the chunker cuts it, then checked by a second agent that had not written them. The five questions the check failed were dropped, and the other 155 were split at random into a tuning half and a held-out half. No retriever, BM25 or embedding, was run on any question before the split.

## The corpus

All the questions ask about `references/names/tuning/`, the 48 documents the names stage is tuned on, so that one folder holds every answer:

- `generated/`: 20 invented documents (letters, notices, licences, agreements, guidance) about invented organisations. Each is short enough to be one chunk at the default settings.
- `real/cuad-*.pdf`: 12 contracts from CUAD.
- `real/fr-2026-*.html`: 8 Federal Register notices.
- `real/irs-*.pdf`: 8 irs.gov announcements, notices and revenue procedures.

The design also allowed the chunking set's generated documents and the demo folder. They were not used, so that one folder holds every answer; the chunking generated set keeps its own questions, as the regression check for BM25. Nothing in `references/chunking/public/`, `references/names/heldout-a/` or `references/names/heldout-b/` was opened.

## Reading the documents

Each document was read the way `ragnaroq evaluate --chunking` reads it: `read_bytes(data, path, Config(), engines=[], base=folder)` (no OCR, so a PDF gives its text layer), then `to_chunks` at the default settings. The questions were written from the text of those chunks, which carry their heading context and overlap their neighbours.

So that each answer can be found:

- **The answer is a span of the document's text,** copied verbatim and compared with runs of whitespace collapsed, and at least one chunk holds it whole. Where chunks overlap, a span can be held by two of them, and either is a hit.
- **A table chunk is a Markdown grid,** so no answer runs across the cells of a row; an answer from a table is one cell.
- **The answer occurs once in the document,** with three exceptions where the document states the same fact twice in the same words and each occurrence answers the question equally (`real/fr-2026-24163.html`, `real/irs-a-25-02.pdf`, `real/irs-n-26-01.pdf`).
- **The question points at one document.** Several generated documents are alike (two licences, two memoranda of understanding, a services agreement and a maintenance agreement), so a question names the parties or the subject that tells them apart. A fact that two documents share, such as a contact or a comment deadline that two notices of one agency both give, was not asked.

## The rules for a question

1. **One fact a person would look up:** a date, a period, an amount, a place, a person, a count, or what a rule requires. The question is in plain words, as someone who has not read the document would put it.
2. **One answer span of at most 300 characters.** The answers of the 160 questions written ran from 9 to 271 characters, 95 at the median; most are a clause or one sentence.
3. **At most six questions per document.** The generated documents have two or three each (each is one chunk), the real ones two to six.
4. **No distinctive word of the answer.** The question and the answer are cut into words as BM25 cuts them (lowercase, runs of letters, digits and underscores). No word of four or more letters may be in both, with three exceptions:
   - common function words: a about above after again against all also although among an and any are around as at be because been before being below between both but by can cannot could did do does doing down during each either else ever every few for from further had has have having he her here hers him his how however if in into is it its itself just less many may might more most much must my neither no nor not now of off on once only onto or other others otherwise our ours out over own per same shall she should since so some such than that the their theirs them then there these they this those though through thus till to too toward towards under unless until up upon us very was we were what whatever when whenever where whereas wherever whether which while who whom whose why will with within without would yet you your yours;
   - names of parties: every word of the issuer and party names that `references/names/tuning.labels.jsonl` gives for the document, and, for `real/fr-2026-23088.html`, "Nasdaq" and "GEMX", the exchange whose fee change the notice publishes (the labels give a notice no parties);
   - numbers: digits are not letters, so a number the question must name (a year, a form or section number) never counts.

   Words of three letters or fewer may be shared. Pairs of different words with a common start of five letters, or one the start of the other, were read by hand, and a question was reworded where it leaned on a form of the answer's word. For example, a question "How many titles can a card holder take out at once?" over the answer "Members may borrow up to eight books at a time." keeps the rule.

## The check of the rules

A small script read every document as above and checked each question: that a chunk of its document holds the answer, how often the answer occurs in the document's text, the answer's length, repeated questions, the shared words, and the near pairs of rule 4. It runs no retriever. Its result on the 160 questions:

| Check | Questions |
| --- | --- |
| Answer in no chunk of its document | 0 |
| Answer over 300 characters | 0 |
| Question repeated | 0 |
| Shares a word of four or more letters with its answer | 0 |
| Answer occurs twice in its document (the three above, each occurrence an answer) | 3 |
| Documents with more than six questions | 0 |

Run again on the 155 questions kept after the independent check (below), it finds the same: nothing fails, and the three answers that occur twice are still the only finding. The 155 per document:

- Generated (42): two each, except `notice-roadworks.pdf` and `notice-water.docx`, three each.
- CUAD (56): `agency-agreements` 3, `co-branding` 5, `development` 5, `distributor` 5, `hosting` 5, `ip` 5, `license-agreements` 4, `maintenance` 3, `outsourcing` 5, `reseller` 5, `sponsorship` 5, `supply` 6 (each `real/cuad-<type>-11.pdf`).
- Federal Register (31): `22890` 4, `22900` 4, `22972` 3, `23088` 4, `23203` 5, `23325` 3, `24115` 4, `24163` 4 (each `real/fr-2026-<number>.html`).
- irs.gov (26): `a-24-05` 2, `a-25-02` 3, `n-26-01` 5, `rp-25-06` 2, `rp-25-08` 4, `rp-25-09` 3, `rp-26-09` 2, `rp-26-10` 5 (each `real/irs-<number>.pdf`).

## The independent check

A second agent, which had not written the questions, read every question against its document: that the span answers it, that no other place in the corpus answers it differently, and that it does not copy the answer's words. It read each document as above, scripted the mechanical checks again, and looked up the answer's numbers, dates, amounts and runs of three words elsewhere in the document's text. It ran no retriever.

Of the 160 questions, 155 passed and 5 failed. All five failed for the same reason: the document states the same fact again, in other words, in a passage that sits in a chunk that does not hold the answer, so a retriever that ranks that chunk first would be scored a miss although it found the answer. Two were on `real/fr-2026-23088.html`, whose fee filing repeats the new rate and the cost ceiling throughout; one on `real/fr-2026-23325.html`, where the form's burden estimate repeats the yearly count; and two on `real/irs-rp-25-06.pdf`, whose worked examples restate a deadline and an extension. No question failed the span, length, lexical or naturalness checks.

**Fixed: 0. Dropped: 5.** A replacement would not have had the independent check, so the five were dropped rather than rewritten, and 155 questions remain.

## The split

The questions, pooled with the kind each takes from its path (generated, CUAD, Federal Register, irs.gov), were split once, with Python's `random.Random(seed)`:

- for each kind in the order generated, CUAD, Federal Register, irs.gov, the kind's questions are sorted by path, then question, then answer, and shuffled with the one generator;
- the first half of each kind, rounded down, goes to `tuning.questions.jsonl`, the rest to `heldout.questions.jsonl`.

`split.json` records the seed and the counts of each kind in each half, and `tests/test_retrieval_refs.py` makes the split again from both files and the seed and checks it gives the same halves.

The seed, 972723513, was drawn once with Python's `secrets.randbelow(2**32)` and used as drawn; the split was made once. Each file keeps the order in which the questions were written.

| Kind | Questions | Tuning | Held-out |
| --- | --- | --- | --- |
| Generated | 42 | 21 | 21 |
| CUAD | 56 | 28 | 28 |
| Federal Register | 31 | 15 | 16 |
| irs.gov | 26 | 13 | 13 |
| All | 155 | 77 | 78 |

Where a kind has an odd number of questions, the extra one is in the held-out half.

From the split on, `heldout.questions.jsonl` is closed until it is scored once.
