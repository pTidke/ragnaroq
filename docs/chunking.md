# Choosing a chunking strategy from `metadata.json`

There is no single best way to cut documents into chunks. A FAQ, a legal notice, a spreadsheet and a slide deck each want something different. ragnaroq picks a strategy for each document from what `metadata.json` says about it, writes down the reason, and lets you override it.

In 0.4 the choice is made by fixed rules over the metadata, so there is always a choice that can be explained and repeated. Nothing needs a language model, and the same folder and settings give the same plan and the same chunks, byte for byte. What is left for the next release is [below](#next-release).

## What the plan looks like

Each run writes two files next to the master metadata:

- `.ragnaroq/chunking-plan.json`: for every document, in path order, the strategy, its parameters, who chose it and the reasons. Each reason names the metadata field behind it.
- `.ragnaroq/chunking-plan.md`: the same, for a person to read, with a table of how many documents took each strategy.

`ragnaroq convert` has no plan files; the plan is in the `chunking` field of the document's `metadata.json`.

```json
{
  "path": "circulars/circular-3-2026.pdf",
  "strategy": "numbered-paragraphs",
  "chosen_by": "rules",
  "parameters": {
    "max_chars": 1200,
    "min_chars": 200,
    "parent": "section",
    "keep_with_parent": ["proviso", "explanation"]
  },
  "reasons": [
    "kind = numbered (numbered_paragraphs = 14, provisos = 3)",
    "length.chars = 9120 > 1500"
  ],
  "filters": ["dates", "periods", "references"]
}
```

`chosen_by` is `rules` or `override`. `filters` names the list keys the document's chunks use: `dates`, `periods` and `references`, for those that have a value.

To override, name a strategy for a file or a pattern in `ragnaroq.toml` at the folder's root:

```toml
[chunking]
"faq/*.pdf" = "question-answer"
"notes/*.md" = { strategy = "sentences", max_chars = 800, min_chars = 100 }
```

The pattern is matched with `fnmatch` against the path from the root, and the first match wins. An override sets `strategy`, and may set `max_chars` (200 to 4,000; default `chunk_chars`) and `min_chars` (0 to half of `max_chars`; 200, or half of `max_chars` when that is less). Nothing else is settable. A mistake stops the run at the start with a message naming the line. For one file, `ragnaroq convert FILE --out DIR --strategy NAME`.

## The signals it reads

From `metadata.json`, for each document:

| Field | Example | Used for |
| --- | --- | --- |
| `format` | `docx`, `xlsx`, `json` | the kind of a spreadsheet, a slide deck or data |
| `structure.headings`, `structure.heading_depth` | 12, 3 | section-scoped chunking |
| `structure.numbered_paragraphs`, `structure.provisos`, `structure.explanations` | 14, 3, 1 | numbered-paragraph chunking |
| `structure.qa_pairs` | 25 | question-answer chunking |
| `structure.tables`, `structure.table_share`, `structure.largest_table_chars` | 4, 0.6, 5000 | table chunking, and whether a short document stays whole |
| `structure.definitions` | 18 terms | definition chunks |
| `length.chars`, `length.parts` | 1,400, 1 | single-chunk documents |
| `references` | `section 10(46)`, `Notification No. 1/2026` | never cut a citing sentence; a filter |
| `periods`, `dates` | `2026-27`, `2026-01-05` | filters on the chunk, not cut points |
| `scripts` | `Latn`, `Deva` | one script to a chunk |
| `trust` | 0.08 flagged | recorded; flagged lines are kept |

`kind` is the first step. It uses its own small vocabulary, separate from the document's own type ("circular", "invoice"), which needs a language model and is the next release.

## The rules

The kind is the first rule that matches:

| # | When | Kind |
| --- | --- | --- |
| 1 | The file is `.xlsx` or `.csv` | `spreadsheet` |
| 2 | The file is `.pptx` | `slides` |
| 3 | The file is JSON or XML | `data` |
| 4 | At least 3 question-answer pairs, holding at least 40% of the body text | `faq` |
| 5 | At least 3 numbered paragraphs, or a proviso or explanation with at least 2 numbered paragraphs | `numbered` |
| 6 | Headings 2 or more levels deep, or at least 3 headings over at least 3,000 characters | `sectioned` |
| 7 | Tables hold at least 60% of the text | `spreadsheet` |
| 8 | Otherwise | `prose` |

The strategy is the first rule that matches:

| # | When | Strategy | Why |
| --- | --- | --- | --- |
| 1 | The document is short: under 1,500 characters, and no table over `chunk_chars`. | **single**: one chunk. | Splitting a short document only loses context. |
| 2 | Kind `faq`. | **question-answer**: one chunk per question, with its answer. A long answer is split between sentences, each piece repeating the question. | People ask in the same form as the questions. Keeping each pair whole gives the best match. |
| 3 | Kind `numbered`: numbered paragraphs, with or without provisos and explanations, as in notices, circulars, Acts and contracts. | **numbered-paragraphs**: one numbered paragraph per chunk, its provisos and explanations kept with it, and its section as the parent. A long paragraph is split between sentences and every piece repeats the number. | A proviso read without its paragraph can say the opposite of what it means. The number is how people cite it. |
| 4 | Kind `sectioned`: headings two or more levels deep, or many headings in a long text. | **sections**: one section per chunk, split between paragraphs and then sentences when long. Every chunk carries its heading path. | Headings are the author's own topic boundaries. |
| 5 | Kind `spreadsheet`: a sheet, a CSV, or mostly tables. | **table-rows**: groups of rows under the header row, plus one summary chunk per table. The embedded text labels each cell with its header (`Sheet › Column: value`); `text` stays the Markdown grid. | A number without its column and row heading means nothing. |
| 6 | Kind `slides`. | **slides**: one chunk per slide, with its title, text and speaker notes. | A slide is a unit of meaning by design. |
| 7 | Kind `data` (JSON, XML), unless the whole body is one table, which is cut as `table-rows`. | **records**: one object or repeated element per chunk, labelled with its path (JSON pointer or XPath). | The records are the units. Their keys give the context. |
| 8 | None of the above: plain prose. | **sentences**: paragraphs joined up to the size limit, split between sentences, with one sentence of overlap. | The safe fallback. |

The thresholds were tuned on the generated reference documents only, then fixed ([README](../README.md#measuring-the-chunks)). A table in a document of any strategy is cut as `table-rows` cuts it. A PDF table is one chunk, with a summary chunk, because a PDF's lines are not matched to its table's cells; cutting PDF tables into rows is later work.

**Additions that apply to every strategy:**

- **Definitions.** A sentence of the form `"term" means …` (or `shall mean`, `includes`, `term: means …`), or a row of a two-column table headed Term and Definition, is also a chunk of its own (`kind` `definition`), and chunks that use a defined term list it in `terms`. A definition chunk is always whole sentences: the definition is widened to the sentences that hold it, and cut between sentences into pieces, each listing the term, when it is longer than the limit.
- **Dates and periods.** Dates and periods in a chunk become the filters `dates`, `date_first`, `date_last` and `periods`. They are never cut points.
- **References.** A sentence that cites another section or document is not split, and the references in a chunk are its `references` filter. It may be stretched past the room that is left, up to 1.5 times, before it is treated as a long sentence.
- **Scripts.** A table, PDF or not, is never cut by script: it is one piece for each group of rows (a PDF table one piece), with one summary chunk, and their `scripts` key lists every script of its cells (`Deva+Latn`). Text is cut into runs by each line's dominant script, and a line with no script, such as digits, goes with its neighbours. A heading, or a run of headings, belongs to the run that follows it, whatever script it shares with the text before it, so a heading-led chunk may name two scripts. A heading that trails the last run, because nothing follows it, joins that run, so that chunk may name two scripts too. Tables, heading-led chunks and that last chunk are the only chunks that name more than one.
- **No heading-only section is lost.** A heading with no body before the next heading of the same or a higher level, or a slide with only a title, leads the next piece (a table or a figure included), or trails the last piece when nothing follows. A document that holds nothing else keeps its heading as a chunk.
- **Doubtful lines.** Lines that were flagged stay in chunks, as in 0.3, and each chunk's `status` and `rules` say what it holds, so a store can filter on `status`. Lines that were blocked, or excluded with `--exclude-script`, are not in chunks.
- **Small-to-big.** Every chunk records a parent (the section, question, numbered paragraph, table, slide or record) in `parent_id` and `parent_cite`, so a search can match a small chunk and the answer can use its parent.

## Size limits

- **Maximum.** A chunk holds at most 1,200 characters by default (`chunk_chars`, or `max_chars` for a file with an override). The exceptions are a `single` chunk (a document under 1,500 characters is whole), a PDF table, one table row longer than the limit, and a sentence with a reference that is stretched. Three more run over by the length of their lead: a piece that holds its lead (the headings carried onto it, or the number, question or heading a split piece repeats) with its first sentence, when that sentence does not fit beside the lead; headings carried onto a table piece; and headings that trail the last piece when nothing follows them. Each is over by its own length and loses no text.
- **Splitting.** A unit above the limit is split between sentences, never inside a word. A split paragraph repeats the last sentence of the piece before it at the start of the next; a split numbered paragraph, answer or section repeats its number, question or heading instead. One sentence longer than the limit is cut at a space, and the chunk carries `chunk.long-sentence`.
- **Minimum.** A piece smaller than `min_chars` (200, or half of `max_chars` when that is less) joins its neighbour under the same parent, except a definition, a question-answer pair and a table summary, which stay whole.

## Next release

The design called for two more steps, and they are not in 0.4:

- **Fields that need understanding**, read by LangExtract on a local language model: the issuer, the parties and other entities, the topics, the document's own type and its main date. With them come filters on chunks by entity, and the entity's name in the text that is embedded.
- **A second opinion on the plan.** A small local model would read a document's metadata and the start of its text, and write its own suggestion into the plan. It could confirm the rules' choice or propose another from the known strategies, with parameters inside their limits; where it disagreed, a questions file or a person would settle it. `ragnaroq evaluate --chunking` is the referee for that.

Until then a prose document's kind is the rules' guess, and the plan is made by rules alone or by your override.

## Checking the choice

Rules give a sensible start. Questions show whether it works. `ragnaroq evaluate FOLDER --chunking QUESTIONS --out DIR` builds the chunks of every document in the folder, ranks them with a keyword search for each of your questions, and reports where the passage that answers it lands, for 0.4's chunks and for 0.3's. A questions file is JSON Lines, one `{"question", "path", "answer"}` object a line, where `answer` is a short passage copied from the document. [Evaluating](evaluating.md#evaluating-the-chunking) has the details. It never changes the plan: to change a choice, write an override.

## Where this comes from

These rules come from the ways retrieval over real documents goes wrong when every document is cut the same way: chunks cut mid-sentence, provisos separated from the paragraph they qualify, answers separated from their questions, and a number in a table separated from its column heading. They will be revised as other kinds of documents and question sets are measured.
