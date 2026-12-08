# Retrieval reference set

Paraphrase questions for measuring how well a search finds the chunk that answers a question when the question does not use the answer's words. Word-matching search such as BM25 is weakest there, so this set is where a vector or hybrid retriever has to earn its place.

The questions ask about the 48 documents of the names tuning set, `references/names/tuning/`. The documents are not copied here; [names/README.md](../names/README.md) says where each came from.

## Files

| File | What it holds |
| --- | --- |
| `tuning.questions.jsonl` | The tuning half: retriever choices (the default model, the fusion constant, whether hybrid is the default) are made on it and on nothing else. |
| `heldout.questions.jsonl` | The held-out half. It is closed: nothing opens, prints or scores it until the choices are frozen and written down, and then it is scored once and its numbers are published as they come, in `references/results/`. |
| `split.json` | The seed of the split and the number of questions of each kind in each half. |
| [write_questions.md](write_questions.md) | How the questions were written and checked, and how they were split. |

`tests/test_retrieval_refs.py` checks both files: every answer is held whole by a chunk of its document, no answer is over 300 characters, no document has more than six questions, the halves share no question, and the halves are the split that the recorded seed gives. On the held-out file it only counts: no assertion or message shows a held-out question or answer.

## Format

One JSON object per line, the format of the chunking questions (`references/chunking/`):

```json
{"question": "<as a person would ask it>", "path": "<file inside references/names/tuning>", "answer": "<a span of that file's text>"}
```

- `path` is relative to `references/names/tuning/`, for example `generated/notice-water.docx` or `real/fr-2026-22890.html`.
- `answer` is a span copied from the document's text as `ragnaroq evaluate --chunking` reads it (no OCR: the PDF text layer), compared with runs of whitespace collapsed. It is at most 300 characters, and at least one chunk of the document, cut at the default settings, holds it whole.
- A chunk is a hit when it is of that file and holds the whole answer; the scores are MRR and top 1, 3 and 10, as for the chunking sets.

## The questions

160 questions were written, at most six per document, before any retriever was run on them. Each asks for one fact a person would look up, and none uses a word of four or more letters from its answer, apart from common function words, the names of the parties and numbers. A second check, by an agent that had not written them, dropped five whose fact the same document states again in a chunk that does not hold the answer, which leaves 155. [write_questions.md](write_questions.md) gives the rules and the check in full.

| Kind | Documents | Questions | Tuning | Held-out |
| --- | --- | --- | --- | --- |
| Generated (`generated/`) | 20 | 42 | 21 | 21 |
| CUAD contracts (`real/cuad-*.pdf`) | 12 | 56 | 28 | 28 |
| Federal Register notices (`real/fr-2026-*.html`) | 8 | 31 | 15 | 16 |
| irs.gov documents (`real/irs-*.pdf`) | 8 | 26 | 13 | 13 |
| All | 48 | 155 | 77 | 78 |

## Running it

```
ragnaroq evaluate references/names/tuning --chunking references/retrieval/tuning.questions.jsonl --out DIR
```

writes `DIR/chunking.md` and `DIR/chunking.json` with the scores and each question's rank. Run it on the tuning file only. The held-out file was run once, by the same command, when it was scored: [the held-out report](../results/2026-12-08-retrieval-heldout.md) has its numbers.
