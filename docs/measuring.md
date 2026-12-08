# Measured results

Every number in these docs comes from a run whose report is kept in [references/results/](../references/results), or from the [changelog](../CHANGELOG.md). [evaluating.md](evaluating.md) explains each method and its limits. This page gathers the results: how well each format is read, how often an accepted PDF line is wrong, how well the chunks answer questions, and how well search ranks. The names have their own numbers, in [names.md](names.md#measuring-the-names).

## Reading: the formats and PDFs

**The exact formats** are scored against answer keys written by hand. [`references/demo/`](../references/demo) holds awkward files for every format (a tracked-changes Word file, an Excel file with lakh grouping and a hidden sheet, an XML entity bomb, a CSV in cp1252 and more), each with a `<file>.expected.jsonl`: one line per anchor, with the expected text. A folder with `*.expected.jsonl` files is scored by anchor:

```bash
ragnaroq evaluate references/demo --out results/demo
```

In 0.3.0 every exact-format file scores `ok` there: every expected anchor is present with the right text, and every case the design says to flag is flagged.

**PDFs** are scored against scans of known text:

```bash
ragnaroq reference make notice.pdf --out refs/     # born-digital PDFs become scans with a known answer
ragnaroq evaluate refs/ --out results/            # how often an accepted line is wrong
```

The report counts accepted lines that are wrong, and those wrong on a number, a date or a negation. It also counts flagged lines that were right, and shows how each agreement threshold trades one against the other. [evaluating.md](evaluating.md) explains the method and its limits.

On the held-out set (five other IRS documents, 3,712 lines), without and with the third reader:

| | Without | With |
| --- | --- | --- |
| Lines sent to a person | 1,072 | 625 |
| Accepted but wrong | 12.5% | 11.3% |
| Accepted with a wrong number, date or negation | 6 | 6 |

After the gate the neighbour check was tightened, which only holds lines back: the shipped rule, re-scored on the same readings, settles 440 lines (none wrong on a number, date or negation), sends 632 to a person (41.0% fewer than 1,072; 91 of them right), accepts 350 lines wrong (11.4%, against 12.5% without the third reader) and holds back 23 at the neighbour check.

First results (0.1), on public IRS forms and publications turned into scans (clean, low-res, blurred, tilted), read by Tesseract and EasyOCR:

| Lines accepted without a person | Accepted but wrong | Accepted and wrong on a number, date or negation |
| --- | --- | --- |
| 72.3% | 6.2% | 0 |

The first run let 5 such lines through (0.15%), and a stress test of codes such as `R28C0` let half its accepted lines through wrong. A rule for codes that mix letters and digits, and reading low-resolution scans at 300 dpi, brought both to zero on those sets; the held-out set above shows the limit of that result. [references/](../references/README.md) has the full results and how to reproduce them.

**In short, for PDFs:** synthetic scans of public IRS documents and of two CBDT documents, with 0.2.2: on the IRS set 71.9% of lines accepted, none wrong on a number, date or negation; on five held-out IRS documents and on the CBDT pages, 1 accepted line each is wrong on a number, a small "(Form 1040)" and a list number both readers missed. With the third reader, 45% fewer lines go to a person on both, and none it settled was wrong on a number. The 0.3 release leaves these numbers unchanged. See [references/](../references/README.md).

## Measuring the chunks

```bash
ragnaroq evaluate references/chunking/generated --chunking references/chunking/generated.questions.jsonl --out results/chunking
```

`--chunking QUESTIONS` takes a JSON Lines file of questions, each naming the document and a short passage copied from it that answers the question:

```json
{ "question": "When do applications for stall permits open?", "path": "notice.pdf", "answer": "applications for temporary stall permits at the Riverside Market will be accepted from the 5th January, 2026" }
```

The chunks of the whole folder are ranked for each question by a built-in BM25 keyword search over `embedding_text`. A chunk is a hit when it comes from `path` and its `text` holds the passage, whitespace aside. The report (`chunking.md` and `chunking.json`) gives, for 0.4's chunks and 0.3's on the same documents, the hits in the top 1, 3 and 10, the mean reciprocal rank, the mean chunk length and the number of chunks. It exits `1` when a passage is held whole by no 0.4 chunk, or when a file could not be read (its library is missing, or it is corrupt: it is named on stderr, with the `pip install 'ragnaroq[formats]'` hint where that helps, and its questions count as missing). A folder that does not exist, and a question with an empty question, path or answer, are refused with a message. [evaluating.md](evaluating.md) has the details.

The tuning half of the reference set is ten generated documents with 61 questions; the held-out half is five public documents with 64 questions, scored once after the rules were frozen. Held-out, 0.4's MRR is 0.760 against 0.3's 0.701, and 53 questions are in the top 3 against 51; on the generated documents it is 0.830 against 0.764 and 57 against 51. Both reports are in [references/results/](../references/results), and `references/chunking/README.md` says how the set was made and what differs from the design. The PDF reading numbers above do not move: reading did not change.

## Search

Search ranks the chunks by keyword (BM25), by the vectors of a local embedding model, or by both fused (hybrid); [serving.md](serving.md) has the details.

The model runs on the CPU and offline, from files pinned to one revision and checked against their SHA-256; its files are fetched only with `--embed-download`, into `--embed-models` or the Hugging Face cache. The index never changes the chunks or `changes.json`. The default model is `bge-small-en-v1.5`, an English model; for text not in English, use `--embed-model multilingual-e5-small` with `index`, `search` and `serve` alike, since each model keeps its own index.

The default was chosen on a set of paraphrase questions, worded unlike their answers, split at random into a tuning half of 77 questions and a held-out half of 78, scored once after the choices were frozen. On those questions vector alone ranked better than hybrid (fused at k = 20) on the tuning set (0.598 against 0.524 MRR) and on the held-out set (0.574 against 0.513). On the generated set, whose questions share their answers' words, hybrid ranked best at k = 60, the constant when the models ran (0.877, against 0.862 for vector and 0.830 for BM25); hybrid at k = 20, the constant it ships with, was not scored on that set. Hybrid stays the default because it ranks above BM25 (0.513 against 0.425 on the held-out set); `--retriever vector` asks for the vectors alone. [CHANGELOG.md](../CHANGELOG.md) has every number, with the speed and the memory.

[serving.md](serving.md#measuring-search) says how search is measured. How long a search takes and how much memory it holds on 50,000 chunks is in [serving.md](serving.md#limits) and the [scale report](../references/results/2026-12-08-serve-scale.md).
