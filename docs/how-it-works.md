# How it works

This page is for when you want to know why a line was accepted, flagged or blocked, and what keeps a hostile file from harming a run. For what the files it writes hold, see [output.md](output.md); for installing the OCR readers, see [ocr.md](ocr.md).

## How it reads a PDF

It is an extraction engine, not only OCR. Character recognition is one stage, used when a page has no usable text layer and as an independent check when it does.

```
PDF ─▶ preflight ─▶ text layer + geometry ─▶ OCR (scan, or cross-check)
    ─▶ rule validators ─▶ decision policy ─▶ structure
    ─▶ document.json   everything, with boxes, readings and flags
       document.md     for a language model to read
       metadata.json   what the document is and says, every value grounded
       chunks.jsonl    for a vector index, with citations
```

The core uses no language model and makes no network call. Model stages, such as the names stage of 0.4.1 and the embeddings of 0.6.0, are optional and local by default.

Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV files carry their own text, so their lines need no OCR: each line is the file's own text, anchored to its place in the file, and accepted unless a rule flags it ([Formats and anchors](output.md#formats-and-anchors)). Only the pictures inside them are read by OCR ([Images](output.md#images)).

## How it decides

Rules, in `policy.py`. Nothing is decided by engine confidence, because confidence is high on exactly the errors that matter (`31st` read as `31*`, `01st` read as `015`).

- A text-layer line is **accepted** when no validator objects and an independent OCR reading of the rendered page agrees with it: similar overall, and identical on every critical token (anything containing a digit, and negations).
- A scanned line is **accepted** when two engines agree by the same test.
- A value typed into a field of a PDF form is a line of its own (`pdf-form`), and a box to tick is `☑` or `☐`. It is **accepted** when no validator objects: it is what the file holds, and the page is drawn for OCR without it. It follows its label, and a line of text is divided at the fields between its words, so that each mark stands beside its answer: `Insured? ☐ Yes ☑ No`. In a table, the value stands in its cell. A page says how many of its values were not read, and why (`pdf.form-fields`): they are in a hidden field, a password, a signature or a damaged field, or the page has more than 200,000 characters of them. Of a form of the XFA kind, only the fields on its pages are read, not its XML (`form.xfa`).
- On a scan, OCR does not say where the words of a line stand. The values at the height of such a line follow it, and the page says so (`form.inside-line`). An empty box on a scan is flagged (`form.empty-on-scan`): a mark made by hand is only in the picture.
- Two engines can agree on the same mistake. In text read from an image, a code that mixes letters and digits is therefore flagged when it holds a letter readers take for a digit: `R28C0` read as `R28CO`, `PAN AABTS1181R`. So is a bracket the line never pairs, as in `4a)` read for `4(a)`. Measured: this cut the critical errors let through from 5 to 3 on the IRS set, and from 30 to 0 on the code table.
- A scanned page whose image holds under 150 dots per inch is read at 300 instead of 200. On low-resolution scans this removed the critical errors no text rule can see, such as `113208` read for `11320B`.
- A page is drawn with at most 16 million pixels. A larger one (A3 at 300 dots per inch, A0 at 200) is drawn at the highest resolution that fits, and says so (`render.reduced`). Under 100 dots per inch small print is lost, so a page that is too large even for that is not drawn (`render.too-large`). It keeps its text layer, which no OCR has then checked; a scan is **blocked**.
- In text read from an image, a "|" standing alone is flagged (`glyph.lone-bar`): it is a printed "1", "I" or "l" both readers mistook, or a box or table border read as text. On the reference sets it was never the right text.
- Anything else is **flagged** with the rule that caused it. PDF tables are always flagged; a table of any other file follows its cells.
- A ruled region of a PDF page is a table only when it sets text in columns. A region of one column is a box, not a table: contracts filed on SEC EDGAR draw the page's background as one, so a page of running text used to come back as a table and none of its lines could be accepted by rule. A region where no row has text in two cells, and at least half of the text is in cells of 12 words or more, is prose set in a grid, and its lines are read as text too. A grid with text side by side, one whose entries stand one to a row but are short (a signature block), and one that is empty (a form to fill in) stay tables. Measured on 471 CUAD contracts: table lines fell from 16.6% of all lines to 1.7%, and no contract kept more than half its lines in tables ([results](../references/results/2026-12-03-pdf-tables.md)).
- A page with ink and no way to read it is **blocked**. It is never silently empty.
- Text is never invented or edited. A flag says what looks wrong. A line the third reader settles carries the text of the OCR reader it agreed with, exactly as that reader read it.

- **Third reader (optional, `--third-reader`).** A scanned line the two engines disagree on is read again, as a crop, by a local model. The line is accepted only if the model's reading exactly matches one of the two engines' readings and four checks pass:
  - neither matching reading trips a validator;
  - no other reading saw something the agreeing pair missed: clearly more letters (small print both missed), a negation, or a number where the model wrote a layout mark such as a checkbox or `|`;
  - no reading has an underscore inside a word or number, which an underline can hide;
  - the line does not repeat four words of the line above or below it in the same column, or of the line before or after it in reading order, which happens when its box covers two printed lines.

  Otherwise the line stays flagged for a person, with the model's reading and the check that held it back. The line keeps the agreeing engine's text, and `resolution` records which readings agreed. On a held-out set it cut lines sent to a person by 41.7% and settled 447 lines, none wrong on a number, date or negation. After the gate the neighbour check was tightened, which only holds lines back: the shipped rule, re-scored on the same readings, settles 440 lines (none wrong on a number, date or negation), sends 632 to a person (41.0% fewer than 1,072; 91 of them right), accepts 350 lines wrong (11.4%, against 12.5% without the third reader) and holds back 23 at the neighbour check. It costs about 2.5 seconds a disputed line on a CPU with native bfloat16; float32 CPUs are about 2.5 times slower.
- **Known limits.**
  - A number both readers leave out (a list number, small print) is not seen: two readers agree on the line without it, and no text rule can see a number that is not there.
  - The third reader only sees lines the two readers disagree on, and never overrules two readers that agree. A "|" both readers agree on (most often a printed "1" both misread) therefore always goes to a person, even though the model could likely read it. Letting the model settle that one ambiguous character is a possible next step, to be measured first.
  - A digit that one reader saw and the other two missed is outvoted.
  - Where EasyOCR read nothing, Tesseract and the model settle the line between them.
  - Negations such as "cannot", and contractions such as "don't", are not recognised as negations (this predates 0.2.0).
  - Superscript digits are folded into plain digits in the two-reader comparison, so "80¹" agrees with "801" there (this predates 0.2.0).
  - Pages over 16 million pixels at 300 dpi (A3 and larger; A4, Letter and Legal fit) are not read by the third reader, whose rule was measured at that resolution; their disputed lines stay with a person.
  - The per-line time limit and the budget are wall-clock limits, so on a slow or busy machine they can change which lines are read.

Two switches loosen this when you have no second reader: `Policy.accept_native_without_crosscheck` and `Policy.accept_single_ocr_reading`. Both are off by default. On the command line, `--trust-native` sets the first. It changes the verdict only of a text-layer line that no OCR has read, because no engine ran or because the engine failed on the page: when no validator objects, the line is accepted. The one check left for the text layer itself is whether the page reads like words. When more than half of the letter pairs in its words are ones that languages seldom use, or when marks or accented letters stand where plain letters should, its lines are flagged `native.text-implausible`: the file's character map is likely wrong. An engine that runs still checks every page, and a line that it reads differently is flagged with the switch as without it.

One switch tightens it: `Policy.same_letters` (`--same-letters`) makes two readings agree only if they have the same letters and digits, not only if they are similar. It catches letter slips such as `Hf you` for *If you*, at a measured cost: on the IRS set, 82 slips caught for 324 correct lines sent to a person.

The thresholds are starting values, now measured on synthetic scans ([references/](../references/README.md)) but not yet on real paper. Read "accepted" as "passed every rule", with the measured error rates as a guide ([measuring.md](measuring.md)).

## PDFs you did not choose

A crafted or broken PDF can make a parser spin for minutes, use memory until the machine stalls, or crash. Each page's text layer is therefore read, and the page drawn for OCR, in a worker process with limits:

- **Time:** `--page-timeout`, 60 seconds by default.
- **Memory:** `--page-memory-mb`, 2,048 MB by default, for each of the `--jobs` pages or files read at once.
- **Characters:** 200,000 per page (`Config.max_page_chars`).

A page fails alone, and the rest of the document is read. One that breaks a limit is flagged with the limit (`budget.page-time`, `budget.page-memory`, `budget.page-glyphs`), one on which the parser itself breaks with `page.crashed`, and one whose reader the system killed, or had no room for, with `reader.killed` or `reader.not-started`. Tesseract has its own limit, `--ocr-timeout`, 120 seconds a page or image by default. A page that ran out of time or memory, or for which the system had no room, is [tried once more](commands.md#what-was-left-unread) by the next `ragnaroq index`. A PDF that cannot even be opened within the limits fails as a whole. `--no-isolation` reads in the same process: quicker to start, with no time or memory limit.

## Files you did not choose

A hostile file must not hang or crash a run, or run anything.

- Each file is read in an isolated worker process, with a time limit (`--file-timeout`, 120 seconds by default) and a memory limit (`--page-memory-mb`, 2,048 MB by default). A PDF's pages also keep their own limits ([PDFs you did not choose](#pdfs-you-did-not-choose)).
- A file that breaks a limit fails alone, flagged with the limit. It is read again when you raise that limit, and one that ran out of time is also tried once more by the next run that allows as much.
- Word, Excel and PowerPoint files are zip files. Their size when unpacked (500 MiB) and entry count (10,000) are checked before any library opens them.
- XML is read with defusedxml. A file that declares entities or a DTD is refused (`xml.entities`).
- A file with more cells or lines than `--max-cells` (200,000) is read up to the limit and flagged (`xlsx.cell-limit`, `csv.line-limit`, `json.line-limit`, `xml.line-limit`, `docx.line-limit` and the rest), never refused for its size. JSON or XML nested deeper than 200 levels is refused (`json.too-deep`, `xml.too-deep`).
- HTML scripts, styles and templates are not run or read. Nothing reaches the network: a remote image is kept with its URL and flagged `image.remote-not-fetched`.
- Image paths cannot leave the file's folder.
- `ragnaroq index` never writes into your folder outside `.ragnaroq/`. While it works on a file it uses a private folder in `TMPDIR`, and removes it.
