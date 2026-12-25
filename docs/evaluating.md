# Measuring how often RAGnaroq is wrong

A verdict of *accepted* means a line passed every rule, so no person looks at it. Whether that can be trusted is a number, not a promise: of the accepted lines, how many are wrong? Two commands measure it.

```bash
ragnaroq reference make notice.pdf report.pdf --out refs/
ragnaroq evaluate refs/ --out results/
```

## Reference sets

The engine can only be scored against text whose correct answer is known. A born-digital PDF (one made on a computer, not scanned) carries its exact text, so it is its own answer key.

`ragnaroq reference make` takes such PDFs and, for each page with a usable text layer, does three things:

1. Renders the page to an image, as a scanner would, roughened by a profile.
2. Saves the images as an image-only PDF: `<name>.<profile>.pdf`. It has no text layer, so the engine has to read it like any scan.
3. Writes `<name>.<profile>.truth.json`, with every word of the original text and its box on the page. The boxes move with the page when the profile tilts it. Words printed with no visible gap between them (a label like "20b", whose space the PDF overprints) are one word in the truth file, as a reader sees them. The other way round, a visible gap of a fifth of the type size or more separates two words even when the PDF draws no space there ("2." and "Violation" placed a space apart).

| Profile | What it does to the page |
| --- | --- |
| `clean` | 200 dpi, high-quality JPEG. A good office scan. |
| `low-res` | 110 dpi. A quick, low-resolution scan. |
| `blurred` | A Gaussian blur and heavy JPEG compression. A poor copy. |
| `tilted` | Turned 0.8° on the glass. |

Profiles use no randomness: the same PDF always gives the same reference. Pages without a text layer are left out, since they have no known answer.

`--pages 2,9-10` takes a sample of a long document, so an evaluation stays quick: EasyOCR on a CPU takes tens of seconds a page.

A human-verified reference uses the same truth format: a real scan, with its text typed in or corrected by a person. This is how real paper, stamps, handwriting and show-through will be measured.

## What `evaluate` reports

`ragnaroq evaluate` runs the full engine on every reference in a folder, with whichever OCR engines are installed. It then compares every line with the truth. Each true word belongs to the line whose box contains its centre, so a line the engine split or merged differently from the original is still compared with exactly the words it covers.

Three cases need care:

- **Overlapping boxes.** On ruled forms, or where a stray mark stretches a box, a word can fall inside two lines. It then goes to the line that actually read it, and otherwise to the smallest box. A word is never blamed on a neighbour that merely overlaps it.
- **Sideways text.** Text printed sideways (`Form` running up the margin) is often stored reversed in a PDF's text layer (`mroF`). The truth file keeps such words in an `ignored` list, and lines over nothing but them are not scored.
- **Headers and footers.** A running header, a footer or a page number that is left out of the chunks is not scored, and its words do not count as missed. `--keep-furniture` scores them too.

The report goes to `evaluation.md` and `evaluation.json`. The JSON lists every accepted line that was wrong, those wrong on a critical token first.

Reading is the slow part, so each reading is kept in `<out>/cache`, keyed by the PDF's bytes, the reading settings, the readers' versions, Tesseract's language data and the reading format (`evaluate.READING_FORMAT`, `0.7.0`). The reading format changes only when a stored reading can no longer be decided again like a fresh one, not with each release. 0.7.0 reads a PDF in another order than the releases before it, so it does not use what they stored. A stored reading is decided again under the current rules and policy on every run, so changing a rule, the threshold or the scoring takes seconds. It is used as it came out: a page that a time limit, or an older release, left unread stays unread in it. `--fresh` reads everything again, but for that run only. A new `--out` folder keeps the new readings.

| Measure | What it means |
| --- | --- |
| **Accepted but wrong** | Accepted lines whose text differs from the truth. Only these are forgiven: Unicode form, case, spacing, typographic quotes and dashes, and leader dots, rules and fill underscores (`. . . . 24`, `Name ____`), which are layout, not content. |
| **Accepted with a wrong number, date or negation** | Accepted lines whose critical tokens differ from the truth. This is the number that matters most. |
| Sent to a person | Lines flagged or blocked. |
| Sent to a person although right | Flagged lines that were correct after all: the cost of being careful. |
| Character error rate | Character edits from what was read to the truth, over all lines. This measures the OCR readers, whatever the verdict. |
| True words no line covered | Text the engine never found. |
| Lines with no true text under them | Text the engine made up, such as noise read as letters. |

The **threshold table** re-decides every line at agreement thresholds from 0.80 to 1.00, with every other rule kept as it is. It shows the trade between mistakes let through and work sent to a person. The policy's thresholds are set from this table, not guessed. It shows the two-reader rule only: a line the third reader settled is compared with the other readings by its first reader's reading. Whether it counts as right is still judged on the text it carries after the correction.

`--max-critical-false-accepts 0.001` makes the command exit with code 3 when the critical false-accept rate is above that share. That lets a CI job fail when a change makes the engine less safe.

## The third reader

```bash
ragnaroq evaluate refs/ --out results/ --easyocr-models ~/easyocr-models --third-reader
```

`--third-reader` adds a local model (PaddleOCR-VL-1.6, from `ragnaroq[vlm]`) that reads the crop of each scanned line Tesseract and EasyOCR disagree on. A fixed rule then settles the line or keeps it for a person; see [How it decides](how-it-works.md#how-it-decides). The model is chosen with `--vlm-models DIR` and fetched only with `--vlm-download`. `--third-reader-budget SECONDS` limits the time it may spend on each document. That budget, like the limit of 120 seconds on each line, is wall-clock time, so on a slow or busy machine it can change which lines are read.

It changes `evaluate` in three ways:

- It reads only the disputed lines' crops, about 2.5 seconds a line on a 4-core CPU with native bfloat16 in the held-out run; float32 CPUs are about 2.5 times slower. Each reading is kept in `<out>/cache/third`, keyed by the crop and the model's settings, so a run decides stored readings again in seconds. Every page with disputed lines is still drawn again, to work out each crop's key, but only crops not in the cache are read by the model.
- To compare with and without the third reader on the same base readings, run without it first, then copy the `cache` folder into a new output folder and run again with `--third-reader`. The commands are in [references/](../references/README.md#held-out-set-020).
- The report gains a **Third reader** section:

| Measure | What it means |
| --- | --- |
| Settled by the third reader | Lines the rule accepted after the model's reading agreed with one of the two OCR readings. |
| Of which wrong | Settled lines whose text differs from the truth. |
| Of which wrong on a number, date or negation | Settled lines whose critical tokens differ from the truth. The release gate requires 0. |
| Held back: no match, validators, omission, underscore, neighbour | Disputed lines the model read but the rule kept for a person, by the check that held them back. |

The release gate for 0.2.0 was: no settled line wrong on a number, date or negation, and an accepted-but-wrong rate no higher than without the third reader. It was applied to a held-out set the rule was never tuned on, with the rule frozen and the documents read once. The first scoring, under the 0.1 answer key, failed the gate: 6 settled lines were wrong on a critical token. All 6 were Schedule C line labels that the answer key split ("20 b" for the printed "20b"). The answer key was corrected (commit `fb2dddc`) and the same readings were scored again; see [the first run](../references/README.md#the-first-run-kept-on-record). The result below is from the second scoring. On that set 447 lines were settled, none wrong on a number, date or negation, and the rate fell from 12.5% to 11.3% of accepted lines. After the gate the neighbour check was tightened, which only holds lines back: the shipped rule, re-scored on the same readings, settles 440 lines (none wrong on a number, date or negation), sends 632 to a person (41.0% fewer than 1,072; 91 of them right), accepts 350 lines wrong (11.4%, against 12.5% without the third reader) and holds back 23 at the neighbour check. See [references/](../references/README.md#held-out-set-020) for the sources, checksums and every number.

The same set found 6 accepted lines wrong on a number with and without the third reader. They come from the two-reader rule: both OCR readers read a "1" as "|" and agree. Since 0.2.1 a lone "|" in text read from an image is flagged, and 1 remains (a title where both readers missed the small "(Form 1040)").

## Exact formats: the demo folder

Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV files hold their text exactly, so there is nothing to misread and no need for a scan. They are scored a different way: against an answer key written by hand.

[`references/demo/`](../references/demo) holds one file for each format, made on purpose to hold awkward cases (`references/make_demo_folder.py` records how). Beside each file is `<file>.expected.jsonl`, one JSON object per line:

- a line: its `anchor` and its `text`, and a `flag` if the line must carry that rule;
- a figure: its anchor, `description` and `description_source`;
- a `document_flag` that the document must carry. A file the reader must refuse, such as an XML entity bomb, has only this.

```bash
ragnaroq evaluate references/demo --out results/demo
```

A folder with `*.expected.jsonl` files is scored in this mode. Each expected line is matched to the line at the same anchor, and its text is compared after Unicode NFC normalisation and nothing else: no trimming, no case folding. The report has a row for each file:

| Column | What it means |
| --- | --- |
| Right | Expected lines found at their anchor with the right text, and flags and figures as expected |
| Wrong | Found, with different text or description |
| Missing | An expected anchor with no line |
| Flags missing | A flag the answer key requires that is not there |
| Extra | Lines at anchors the key does not list. Reported, but they do not fail the file |

A file is `ok` when nothing is wrong, missing or unflagged. The command prints the counts (`"exact": {"files": 10, "ok": 10, "failed": []}`) and exits with code `1` when any file is not `ok`, so a CI job can fail on it. The bar for 0.3.0 is `ok` on every exact-format file in the demo folder, and it holds. The PDF scoring above is unchanged: a folder with `*.truth.json` files is scored as before.

[`references/signs/`](../references/signs) holds five more files with answer keys, for what the demo folder has none of: numbers set above and below the line, Word's hyphen that never breaks, and text in fonts with codes of their own. Its tick of Wingdings has a key with no text, only the flag that the line must carry. The demo folder itself is left as it was made.

```bash
ragnaroq evaluate references/signs --out results/signs
```

## Evaluating the chunking

The chunks have a number too: where the passage that answers a question lands when the chunks are searched. `ragnaroq evaluate --chunking` measures it.

```bash
ragnaroq evaluate FOLDER --chunking QUESTIONS --out results/chunking
```

`QUESTIONS` is a JSON Lines file, one question a line, naming the document (`path`, relative to the folder) and a short passage copied from it, a phrase or one sentence, that answers the question:

```json
{ "question": "When do applications for stall permits open?", "path": "notice.pdf", "answer": "applications for temporary stall permits at the Riverside Market will be accepted from the 5th January, 2026" }
```

The command reads every supported file in the folder (hidden files and folders are left out; a PDF is read from its text layer, with no OCR), and makes the chunks twice: with 0.4's strategies and with 0.3's chunker, which is kept inside the evaluation as the baseline and is not an option. Then, for each question:

- **Search.** The chunks of the whole folder are ranked by BM25 (k1 1.2, b 0.75) over `embedding_text`. Words are lower-cased runs of letters and digits; there is no stemming and no stop-word list. Equal scores keep the chunks' order.
- **The hit rule.** A chunk is a hit when it comes from the question's `path` and its `text` holds the answer passage, with runs of whitespace counted as one space. The same test is used for both chunkers, so a chunk that holds a whole long paragraph and a piece that holds only the right sentence are judged alike. The rank of the first hit is the question's rank.

The report, `chunking.md` and `chunking.json` in `--out`, has one row for each chunker: hits in the top 1, 3 and 10, the mean reciprocal rank (MRR; a question with no hit counts 0), the mean length of a chunk's `text`, and the number of chunks. It lists each question with its rank under both chunkers. The command prints the same scores as JSON and exits `1` when a passage is held whole by no 0.4 chunk, because such a question cannot be answered whatever the search. It also exits `1`, without scoring, with `{"error": "<path> is not a folder."}` when `FOLDER` is missing or not a folder, and refuses a question line whose question, path or answer is empty, naming the line. A file whose reader is missing or that is corrupt is named on stderr (with the `pip install 'ragnaroq[formats]'` hint where that helps), its questions count as missing, the printed JSON and `chunking.json` have an `unread` list, `chunking.md` has a "Files not read" section, and the exit code is `1`.

Write the questions before the chunking is tuned, and keep the passages short enough to occur once in the document. A passage that runs across table cells cannot be a hit: a table chunk's `text` is a Markdown grid (`| R017 | Cedar post |`), so the cells of a row are never in one run of words.

### The two halves of the reference set

`references/chunking/` holds two sets, used differently:

- **The tuning half**: ten generated documents (a notice, a FAQ, a manual in two formats, a contract, a deck, a sheet, two JSON files and an essay) with 61 questions. The thresholds of the rules were tuned on this half only.
- **The held-out half**: five public documents from irs.gov, which are in the public domain, with 64 questions, written and committed before any strategy existed. It is scored once, after the rules are frozen, and its questions are not changed afterwards. The release gate: 0.4's MRR and top-3 hits are each at least 0.3's.

Both reports are in `references/results/`. Held out, 0.4's MRR is 0.760 against 0.3's 0.701, and 53 questions are in the top 3 against 51. The documents are committed, not fetched, and `references/chunking/README.md` lists what differs from the design. Two held-out questions are hit by neither chunker, because their answers are rows of a table written as running text.

## Evaluating the names

The issuer and parties on the chunks ([Names](names.md)) have numbers too: how many values on chunks are wrong, and how many of the labelled names reach the chunks. `ragnaroq evaluate --names` measures them.

```bash
ragnaroq evaluate FOLDER --names LABELS --out results/names
```

It runs the names model as `--semantic` does. `--semantic-models` and `--semantic-download` find and fetch its files, and `--semantic-seconds` and `--semantic-budget` set its limits. `--semantic` itself does nothing with `evaluate`.

### The labels

`LABELS` is a JSON Lines file with one line a document: its `path` (relative to the folder), its `issuer` and its `parties`. Each role is a list of entities. An entity has an `id` and `names`, every spelling of it that the document holds, copied as written:

```json
{"path": "contracts/supply.pdf", "issuer": [], "parties": [{"id": "acme-ltd", "names": ["Acme Ltd", "ACME LTD", "Acme"]}, {"id": "beta-corp", "names": ["Beta Corp", "Beta Corporation"]}]}
{"path": "notices/water.docx", "issuer": [{"id": "harbour-valley-water", "names": ["Harbour Valley Water Authority", "HVWA"]}], "parties": []}
```

An empty list says the document has none in that role. A line with a mistake (not JSON, a missing field, an empty id, an entity with no names, a path labelled twice) is refused, naming its line. So is one name under two ids, naming both lines. Names are compared after case, punctuation and the written-out legal suffix are folded, as the folder's grouping folds them, so two entities can never share a spelling.

List every spelling the document holds: the full name, a short form, an acronym, an ALL CAPS form, with and without "Inc.". A spelling the labels leave out scores as wrong when it reaches a chunk, because a value is right only in a listed spelling.

### What it does

The folder is copied to a private temporary folder, without any `.ragnaroq/` it holds, so every document is read and named in this run. The copy is indexed with the names model and with no OCR engine; the folder itself is never written. The values are then scored from the copy's `chunks.jsonl` and `metadata.json`. Like `ragnaroq index`, it runs on Linux and macOS only.

### Right, wrong and coverage

Each value on a chunk is the name of a group of the folder. The group stands for the labelled entities whose names are among its variants. A value of a document in a role is right only when all three hold:

- its group stands for exactly one labelled entity;
- that entity is labelled for this document in this role;
- the value's own spelling is one the labels list for that entity.

Anything else is wrong: a name no label holds, a group that merges two labelled entities (a wrong merge), an entity of another document or of the other role, or a spelling the labels do not list. Each document's distinct values are scored once a role, however many chunks carry them.

**Coverage** is the share of labelled entities that some right value on the document's chunks names, for issuer and for parties separately.

**Proposals** are scored the same way, as right or wrong proposals. They are reported apart and never count: a proposal is not on a chunk, so it adds no right or wrong value and no coverage.

### Why it scores with `--trust-native`

The run accepts clean text-layer lines without an OCR cross-check, as `--trust-native` does, and the report says so. No OCR engine runs, so without this every line of a text-layer PDF would be flagged, and a name on a flagged line is a proposal: the score would measure the missing cross-check, not the names. The labels are written from the same reading. In your own runs, names from a text-layer PDF reach chunks only when its lines are accepted: cross-checked by OCR, or under `--trust-native`. Since no OCR runs here, a scanned page is blocked and gives no names, so a names reference set holds text-layer PDFs and files of the exact formats.

### The report

`names.md` and `names.json` go to `--out`, and the command prints the scores as JSON. They give:

- the model's identity, and that the run was scored with `--trust-native`;
- for issuer and for parties: values right and wrong, entities labelled and covered, the coverage, and proposals right and wrong;
- the names the model gave that the text it read does not hold, dropped as unquoted;
- the model's seconds for each document it was asked, with the median, the 95th percentile and the maximum (the one-time load of the model is not counted);
- every wrong value with the reason, every missed entity with its names, and every labelled file that was not read, with why.

`names.json` is the same for the same run apart from the seconds.

The exit code is `1` when any value on a chunk is wrong, or when a labelled file was not read (it is not in the folder, failed or was skipped; each is named on stderr). It is also `1`, with nothing scored, when the labels have a mistake, the folder does not exist or the model's files are missing (the message names `--semantic-download`). Otherwise it is `0`.

### The names reference sets

`references/names/` holds three sets, each labelled by hand:

- **The tuning set:** 20 generated documents about invented organisations and 28 real ones (CUAD contracts, irs.gov documents and Federal Register notices). The cues, the prompt, the examples and the model were chosen on it.
- **Held-out sets A and B:** public contracts from CUAD, irs.gov documents and Federal Register notices, none of them in the tuning set, labelled and committed before any rule existed. Set A is scored once, with the code frozen. Set B is kept unread for the one case where A fails the gate. The causes are then fixed without tuning on set A's text, the code is frozen again, and B is scored once.

The tuning set holds Word, HTML and Markdown files as well as PDFs, so install `ragnaroq[semantic,formats]` before you score it: without the `formats` extra those files fail, and a labelled file that is not read makes the run exit `1`.

The gate: zero wrong values on chunks, for issuer and parties alike, and coverage of at least half the labelled parties, on a held-out set scored once with the frozen code. Issuer coverage is reported, with no floor, because most issuers are named only where the rules do not look, such as the Federal Register's `AGENCY:` field or the subject of "the IRS published". The gate was set on 30 November 2026.

Each count is right / wrong / labelled, with the coverage. Seconds are the median, the 95th percentile and the maximum for each document the model was asked, on the build machine (4 CPUs, 15.7 GiB of RAM, no GPU); the one-time load of the model is not counted, except on set A. Set A was scored before the load was taken out of the clock, so the seconds of the first document asked there include the one-time load.

| Run | Issuer | Parties | Dropped as unquoted | Seconds | Report |
| --- | --- | --- | --- | --- | --- |
| Held-out set A, scored once, at the rules frozen after tuning round 5 (the first document's seconds include the model load) | 0 / 0 / 26 (0%) | 14 / 2 / 40 (35%) | 8 | 6.65, 10.25, 14.61 (31 documents) | `references/results/2026-11-30-names-heldout-a.md` |
| Held-out set B, scored once, at the final rules of 0.4.1 | 0 / 0 / 27 (0%) | 23 / 0 / 40 (57.5%) | 7 | 7.01, 11.78, 12.01 (33 documents) | `references/results/2026-12-03-names-heldout-b.md` |
| The tuning set, at the final rules of 0.4.1 | 7 / 0 / 23 (30.4%) | 30 / 0 / 45 (66.7%) | 5 | 5.30, 10.42, 19.29 (46 documents) | `references/results/2026-12-03-names-tuning.md` |
| The tuning set, at the rules of 0.4.2 | 7 / 0 / 23 (30.4%) | 30 / 0 / 45 (66.7%) | 5 | 4.05, 8.40, 14.12 (46 documents) | `references/results/2026-12-04-names-tuning.md` |

Proposals are apart: on set A, 1 right and 27 wrong for issuer and 17 right and 2 wrong for parties; on set B, 2 right and 24 wrong for issuer and 10 right and 4 wrong for parties; on the tuning set, 1 right and 24 wrong for issuer and 3 right and 9 wrong for parties at 0.4.1, and 1 right and 24 wrong for issuer and 2 right and 9 wrong for parties at 0.4.2.

Set A failed the gate: two wrong parties, and 35% of the parties. The wrong values were two people named in a party clause as directors of the companies that are the parties. The model was not the main limit: it gave 17 of the 26 missed parties right, and the party test refused real preambles, so no rule backed them. The causes were fixed without tuning on set A's text, on the tuning set and on half of a development set of 1,202 real documents from outside every reference set, and checked once on its other half. Set B, scored once at those frozen rules, passes: no wrong value, and 57.5% of the parties. Set A, re-backed under the final rules from the model's kept replies, gives parties 22 / 0 / 40 (55%) and issuer 0 / 0 / 26; it is no longer an independent estimate, since its diagnosis shaped the fix. `references/results/2026-11-30-names-tuning.md` is the tuning set at the rules set A was scored at, kept as history; it too was scored before the load was taken out of the clock, so its first document asked includes the one-time load. The CHANGELOG's 0.4.1 entry has the development set's numbers, and its 0.4.2 entry has them under 0.4.2's reading of PDFs and its two guards on role definitions; the held-out sets were not scored again for 0.4.2.

`references/names/README.md` says how the labels were written and how each set was made.

## Evaluating the layout

A PDF says where each piece of text stands on the page, not which line is read after which. `ragnaroq evaluate --layout` measures how well the lines of a page are put in order, which of them are taken for headings, whether tables are seen where there are none, and whether running headers and page numbers stay in the text.

```bash
ragnaroq evaluate --layout references/layout/tuning --out results/layout
```

The set takes the place of `FOLDER`, and `--names` and `--chunking` cannot be given with it.

### The labelled pages

A layout set is a folder of short PDFs and a `labels.jsonl` with one line a page. It names the PDF, its SHA-256 and the page, and gives the printed lines in the order a person reads them:

```json
{"file": "leaflet.pdf", "sha256": "c0ffee", "page": 1, "kind": "generated", "layout": "two columns", "lines": [{"text": "Opening hours", "box": [56, 70, 128, 82], "role": "body", "heading": true, "level": 1}, {"text": "Monday to Friday, 9 to 5", "box": [56, 86, 190, 98], "role": "body", "heading": false}, {"text": "The office is on the first floor.", "box": [310, 70, 480, 82], "role": "body", "heading": false}, {"text": "7", "box": [295, 800, 301, 812], "role": "furniture", "heading": false}]}
```

A line has its text, its box in points from the top left of the page, and a role: `body`, `table`, `note` or `furniture`, which is a running header or footer, a page number or a printer's mark. `heading` is `null` where a careful editor could say either; such a line counts for nothing. A line of the file with a mistake (not JSON, a missing field, a box that is none, a page labelled twice) is refused, naming the line. So is a PDF that is not the one that was labelled. [The README of the reference set](../references/layout/README.md#the-format) has every field and the rules for the order.

### How the layout is scored

Each PDF is converted once from its text layer, with no OCR. A line that the reader gives is the labelled line whose box holds its centre and whose letters and digits are the same; spaces, punctuation and case are left aside. A line that matches none, such as two columns read as one line or half of a line, belongs nowhere.

| Score | What it counts |
| --- | --- |
| Order | Of all pairs of neighbouring labelled lines, the share that the reader gives as neighbours in the same order. A line that belongs nowhere breaks the pair it stands between. Furniture, and a line that the reader left out, are passed over and break none. |
| Headings found | The share of the labelled headings that the reader calls headings. |
| Headings right | Of the lines the reader calls headings and the labels say are or are not, the share that are. |
| False tables | The tables given on pages that have none. |
| Furniture left out | The share of the furniture that the reader keeps out of the text (`excluded` in `document.json`). |
| Body lines left out | The other lines it left out by mistake. |

The counts are added up over the pages before a share is taken, so a page with many lines weighs more than one with few.

### What the layout report says

`layout.md` and `layout.json` go to `--out`, and the command prints the totals as JSON. The report gives the scores of all pages together, of the generated and of the real ones, and of each page, and the first five pairs that broke on each page that keeps less than 98% of them. `layout.json` has every pair that broke. The same set and the same version give the same files.

The exit code is `0` when the set was scored, whatever the scores are: the command judges nothing. It is `1`, with nothing scored, when the folder or its labels are missing, the labels have a mistake, or a PDF is missing, changed or cannot be read.

### The layout reference set

`references/layout/tuning/` holds 25 labelled pages: 15 generated ones, whose labels come from the drawing, and 10 from the Federal Register, the Code of Federal Regulations, a public law and a tax publication, checked word for word against the publisher's own text. Two held-out sets of 26 pages each, `references/layout/heldout/` and `references/layout/heldout-2/`, are closed ([README](../references/layout/README.md#the-closed-sets)).

The first gate of 0.7.0 scored the first held-out set once. The rules missed the goals, more rules were made on other pages, and the second gate scored the second set once. 0.6.2 was scored beside them, and the rules of the first gate also on the second set. A review then found 15 faults in the rules, on pages of its own. 0.7.0 has them mended, and the set was not scored again:

| | Order | Headings found | Headings right | False tables | Furniture left out | Body lines left out |
| --- | --- | --- | --- | --- | --- | --- |
| Second held-out set, the rules of the second gate | 95.3% (1911 of 2006) | 82.7% (158 of 191) | 81.4% (158 of 194) | 0 | 7.0% (3 of 43) | 0 |
| Second held-out set, the rules of the first gate | 90.9% (1823 of 2006) | 80.6% (154 of 191) | 80.6% (154 of 191) | 0 | 7.0% (3 of 43) | 0 |
| Second held-out set, 0.6.2 | 22.5% (451 of 2006) | 41.9% (80 of 191) | 51.0% (80 of 157) | 0 | 0.0% (0 of 43) | 0 |
| First held-out set, the rules of the first gate | 83.2% (1424 of 1712) | 80.4% (111 of 138) | 94.1% (111 of 118) | 0 | 18.0% (9 of 50) | 0 |
| First held-out set, 0.6.2 | 23.5% (402 of 1712) | 43.5% (60 of 138) | 70.6% (60 of 85) | 0 | 0.0% (0 of 50) | 0 |
| Tuning set, 0.7.0 | 99.5% (1906 of 1916) | 100.0% (149 of 149) | 100.0% (149 of 149) | 0 | 44.0% (22 of 50) | 0 |
| Tuning set, 0.6.2 | 13.7% (263 of 1916) | 30.9% (46 of 149) | 78.0% (46 of 59) | 0 | 0.0% (0 of 50) | 0 |

The goals were 98% in order, and 95% for the headings found and for the headings right. The rules of 0.7.0 missed all three on the second held-out set, the order by a little and the headings by much, though they do far better than 0.6.2. The tuning set says too much, because the rules were made on it: for a layout of your own, expect the numbers of the second held-out set. The reports: [0.7.0](../references/results/2026-12-layout-after.md), and [0.6.2 on the tuning set](../references/results/2026-12-layout-before.md).

## Timing tests

A few tests of the suite measure time, to catch code that has become slower than linear. Some compare ratios, not seconds: the time for a large input over the time for a small one, each input timed as the fastest of three or more runs and several with Python's garbage collector off, with a bound well above what linear code measures and well below quadratic. Two HTML tests compare one read with twice the time to parse a plain page plus half a second. The others have an absolute ceiling of one to ten seconds, set at several times what the test takes on an idle machine. A slow machine alone seldom fails the ratio tests (two of them also have a ceiling of 10 or 20 seconds), and a machine that is heavily loaded while they run can still make one fail by chance; run that test again by itself before looking for a cause.

## Limits of synthetic references

A page rendered from a born-digital PDF is cleaner than real paper in several ways:

- it has no show-through, stamps, signatures or handwriting;
- its fonts are the ones the document was typeset in;
- it is not folded or curled.

The numbers from these references are a best case for scans. A set of real, human-verified scans is the next step.

Some born-digital PDFs have broken text layers: wrong character maps, or Hindi in legacy fonts. For those, the "truth" is wrong, and the engine looks worse than it is. `reference make` keeps only pages the engine itself classifies as having a usable text layer. It also leaves out a page that is a scanned image with a text layer over it, as many published circulars are: that layer is someone else's OCR ("Government of lndia"), not the page's own text. Check a reference's truth file before trusting a surprising result.
