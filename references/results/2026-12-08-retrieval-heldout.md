# Retrieval on the held-out set, scored once

Made with, once:

```
ragnaroq evaluate references/names/tuning --chunking references/retrieval/heldout.questions.jsonl --out DIR \
  --retriever bm25 --retriever vector --retriever hybrid --embed-models MODELS/bge-small-en-v1.5
```

Commit: 2ef300738bae759aafeb1870bf7024c9bc55dc9e
Machine: 4 CPUs, 15.7 GiB RAM, no GPU, Linux 6.18.44-fc-v1362 x86_64, Python 3.13.18, torch 2.15.0+cu132, transformers 5.24.1, numpy 2.5.5
Date: 2026-12-08 (UTC)
Model: bge-small-en-v1.5, the default, pinned at `BAAI/bge-small-en-v1.5` revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`; run from its pinned files, each checked against its SHA-256, and offline: float32, 4 torch threads, batches of 32 texts in the order given.
Fusion constant: k = 20 (`RRF_K`).
Set: the held-out half of the paraphrase retrieval set (`references/retrieval/heldout.questions.jsonl`), 78 questions over the 48 documents of `references/names/tuning`, which cut to 911 chunks at the default settings. Every document was read, and every answer is held whole by a chunk.

The model, the fusion constant and the rule below were frozen and written down in [the tuning report](2026-12-08-retrieval-tuning.md) before this run, at the commit above. The held-out set had not been scored before. It was scored once, and the numbers below are as that run gave them; only these totals were taken from its output, not its rank for each question. Every measured number is also in [2026-12-08-retrieval-heldout.json](2026-12-08-retrieval-heldout.json); the differences, shares and ratios in the prose are worked out from them. The scores are the same for the same commit, model files and questions.

## What the rows rank

- **bm25** ranks every chunk by its BM25 score for the question (`BM25.rank`): the chunks that hold no word of the question score 0 and follow in file order.
- **vector** ranks every chunk by the cosine of its `embedding_text` with the question.
- **hybrid** fuses two rankings by reciprocal rank fusion at k = 20, as search does: BM25's ranking of only the chunks that hold a word of the question (`BM25.top`), and the vector ranking of every chunk.

The rule compares the hybrid row with the bm25 row as defined here: the bm25 row ranks every chunk, while hybrid fuses only the chunks that hold a word of the question with the vectors.

## The rule

Hybrid became the default on the tuning set, where its MRR (0.524 at k = 20) was above BM25's (0.442). The held-out set can turn it off, never on: if hybrid's held-out MRR is at or below the bm25 row's, `HYBRID_DEFAULT` becomes False and search uses BM25 unless it is asked for hybrid; if it is above, hybrid stays the default.

## The outcome

| | Outcome | Why |
| --- | --- | --- |
| Hybrid by default (`HYBRID_DEFAULT`) | **True** | Hybrid's held-out MRR, 0.513, is above BM25's, 0.425. |

Hybrid stays the default when a vector index is present. No code was changed.

## The numbers

The held-out set (78 questions) beside the tuning set (77 questions), over the same 911 chunks, with the same model and k = 20. The tuning rows are those of the tuning report: hybrid at k = 20 is in its fusion constant section.

| Retriever | Set | Top 1 | Top 3 | Top 10 | MRR |
| --- | --- | --- | --- | --- | --- |
| bm25 | held-out | 24 (31%) | 40 (51%) | 47 (60%) | 0.425 |
| bm25 | tuning | 29 (38%) | 36 (47%) | 44 (57%) | 0.442 |
| vector | held-out | 36 (46%) | 47 (60%) | 61 (78%) | 0.574 |
| vector | tuning | 37 (48%) | 51 (66%) | 63 (82%) | 0.598 |
| hybrid | held-out | 29 (37%) | 46 (59%) | 63 (81%) | 0.513 |
| hybrid | tuning | 32 (42%) | 44 (57%) | 60 (78%) | 0.524 |

- **Hybrid leads BM25 by about as much as on the tuning set**: by 0.089 MRR on the held-out set, against 0.082 on the tuning set. On 78 questions, one answer moving from first place to far down the ranking changes MRR by almost 0.013, so the lead is worth about seven such moves.
- **Each retriever's MRR is a little lower on the held-out set** than on the tuning set: bm25's by 0.018, vector's by 0.023 and hybrid's by 0.011.
- **Vector alone still ranks better than hybrid** by MRR (0.574 against 0.513), as on the tuning set (0.598 against 0.524), while hybrid puts the most answers in the top 10 (63 of 78). The rule chooses between hybrid and BM25 only; vector stays a retriever to ask for.
