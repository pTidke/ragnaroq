# Retrieval on the tuning set: the embedding model and the fusion

Made with, for each model NAME, one at a time:

```
ragnaroq evaluate references/names/tuning --chunking references/retrieval/tuning.questions.jsonl --out DIR \
  --retriever bm25 --retriever vector --retriever hybrid --embed-model NAME --embed-models MODELS/NAME
ragnaroq evaluate references/chunking/generated --chunking references/chunking/generated.questions.jsonl --out DIR \
  --retriever bm25 --retriever vector --retriever hybrid --embed-model NAME --embed-models MODELS/NAME
```

Commit: 30ab138734175e24c0bdd1c5e9f76dfcb80620f2
Machine: 4 CPUs, 15.7 GiB RAM, no GPU, Linux 6.18.44-fc-v1362 x86_64, Python 3.13.18, torch 2.15.0+cu132, transformers 5.24.1, numpy 2.5.5
Date: 2026-12-08 (UTC)
Sets: the tuning half of the paraphrase retrieval set (`references/retrieval/tuning.questions.jsonl`), 77 questions over the 48 documents of `references/names/tuning`, which cut to 911 chunks at the default settings; and, as a regression check, the generated chunking set (`references/chunking/generated.questions.jsonl`), 61 questions over `references/chunking/generated` (86 chunks). The held-out half was not opened.

Each model ran in a process of its own, one at a time, with nothing else running, from its pinned files and offline: float32, 4 torch threads, batches of 32 texts in the order given, each text cut at the model's token cap. Every measured number below is also in [2026-12-08-retrieval-tuning.json](2026-12-08-retrieval-tuning.json); the differences, shares and ratios in the prose are worked out from them. The scores are the same for the same commit, model files and questions; the times and the memory change from run to run.

## What the rows rank

- **bm25** ranks every chunk by its BM25 score for the question (`BM25.rank`): the chunks that hold no word of the question score 0 and follow in file order. This is the row of the regression check, whose MRR on the generated set is 0.830.
- **vector** ranks every chunk by the cosine of its `embedding_text` with the question.
- **hybrid** fuses two rankings by reciprocal rank fusion, as search does: BM25's ranking of only the chunks that hold a word of the question (`BM25.top`), and the vector ranking of every chunk.

Whether hybrid is the default compares the hybrid row with the bm25 row as defined here: the bm25 row ranks every chunk, while hybrid fuses only the chunks that hold a word of the question with the vectors.

## The rule

Written down before any retriever ran on the tuning set:

1. **Regression check.** BM25 must still score 0.830 MRR on the generated set.
2. **Default model.** Among the four small candidates (bge-small-en-v1.5, multilingual-e5-small, all-minilm-l6-v2 and arctic-embed-s), take the best tuning MRR of hybrid at k = 60, the fusion constant of the code when the models ran. qwen3-embedding-0.6b is measured only to show what a small model gives up, and cannot be chosen. Of the candidates within 0.01 MRR of the best, the default is the one that embeds 1,000 chunks fastest.
3. **Fusion constant.** Hybrid is scored at k = 20, 60 and 100 for the best two small candidates by that MRR, and for the default model when it is not one of them. The constant is the best of the three for the default model; a tie keeps 60, or else the smaller k.
4. **Hybrid by default.** Search uses hybrid when a vector index is present only if the default model's hybrid MRR at that k is above BM25's on the tuning set. The held-out set, scored once, can only turn it off.

## The choice

The rule as written chose **multilingual-e5-small**. arctic-embed-s scored the best hybrid MRR at k = 60, 0.508. bge-small-en-v1.5 (0.506) and multilingual-e5-small (0.501) were within 0.01 of it, and all-minilm-l6-v2 (0.491) was not. Of the three, multilingual-e5-small embedded 1,000 chunks fastest: 49.4 s, against 50.5 and 56.1 s.

That speed key could not tell the three apart. bge-small-en-v1.5 and arctic-embed-s run the same computation on the same tokens, yet their medians differed by 11%; and a second timing, with the three in one process, put their medians within 3.3% of each other, in the reverse order (the next section gives the numbers). So a decision recorded after the runs, before the held-out set was scored, set the speed key aside and chose by MRR at the fusion constant that ships:

- k = 20 is the best of 20, 60 and 100 for each of the three models.
- At k = 20, bge-small-en-v1.5 leads: 0.524, against 0.513 for arctic-embed-s and 0.505 for multilingual-e5-small. Its lead, 0.011, is outside the 0.01 band.
- bge-small-en-v1.5 also has the best vector MRR of the small candidates (0.598); a download of 134 MB, as for arctic-embed-s, against 493 MB for multilingual-e5-small; and the lowest peak memory of the three (1,386 MiB, against 1,395 for arctic-embed-s and 1,960 for multilingual-e5-small). Unlike arctic-embed-s, it loads without transformers printing a report of missing weights.

| | Chosen | Why |
| --- | --- | --- |
| Default model | **bge-small-en-v1.5** | Of the three within 0.01 at k = 60, the best hybrid MRR at k = 20: 0.524, more than 0.01 above arctic-embed-s (0.513) and multilingual-e5-small (0.505). |
| Fusion constant (`RRF_K`) | **20** | bge-small-en-v1.5's hybrid MRR was 0.524 at k = 20, 0.506 at k = 60, 0.504 at k = 100. |
| Hybrid by default (`HYBRID_DEFAULT`) | **True** | Its hybrid MRR at k = 20, 0.524, is above BM25's, 0.442. |

Three models stay available: bge-small-en-v1.5, the default; multilingual-e5-small, the one multilingual model of the four, as the alternative for text not in English; and qwen3-embedding-0.6b, as a reference only. all-minilm-l6-v2 and arctic-embed-s were dropped.

The regression check passes: BM25 scores 0.830 MRR on the generated set.

## How firm the choice is

- **The rule's speed key could not choose.** The three models within 0.01 MRR took 51.07 s, 45.00 s and 46.03 s (medians, in the order bge-small-en-v1.5, multilingual-e5-small and arctic-embed-s) to embed the 911 chunks, each timed in a process of its own. bge-small-en-v1.5 and arctic-embed-s run the same network on the same tokens (137,899 tokens, 311,377 with the padding of each batch), yet their medians differ by 11%; bge-small-en-v1.5 was the first model timed. A second timing, made after the rule had chosen and not used by it, loaded the three in one process and embedded the chunks with each in turn, three rounds: the medians were 52.90 s for multilingual-e5-small, 52.14 s for arctic-embed-s and 51.22 s for bge-small-en-v1.5, within 3.3% of each other and in the reverse order, and single runs ranged from 47.07 to 59.87 s. multilingual-e5-small's batches do hold fewer padded tokens (301,855 against 311,377), so it computes a little less, but the three embed at one speed within the noise.
- **The default was chosen after the numbers were seen.** The rule was written before any retriever ran. The decision that set its speed key aside was recorded after the runs, and it chose by the number that put bge-small-en-v1.5 ahead, hybrid MRR at k = 20. The held-out set, scored once with the default model after this choice, is the check the decision did not see.
- **The lead is small.** On 77 questions, one answer moving from first place to second changes MRR by 0.0065, and one moving from first place to far down the ranking changes it by almost 0.013. bge-small-en-v1.5's lead at k = 20, 0.011, is less than the second: one question could close it. At k = 20 all three put the answer first for 32 questions; the lead comes from the places after the first (in the top 3: 44 for bge-small-en-v1.5, 41 for arctic-embed-s and 40 for multilingual-e5-small). At k = 60, the constant the rule compared them at, arctic-embed-s was ahead (0.508 against 0.506).
- **The default is an English model.** The tuning set's questions and answers are all in English, so it measures no other language. For documents in other languages, multilingual-e5-small, the one multilingual model of the four, is kept as the alternative; no set here measures either model on them.
- **Vector alone ranks better than hybrid on this set, for every model** (bge-small-en-v1.5: 0.598 against 0.506; multilingual-e5-small: 0.532 against 0.501; all-minilm-l6-v2: 0.564 against 0.491; arctic-embed-s: 0.582 against 0.508; qwen3-embedding-0.6b: 0.591 against 0.514, hybrid at k = 60). At k = 20, bge-small-en-v1.5's hybrid, 0.524, is still below its vector, 0.598. These questions avoid the words of their answers, so BM25's ranking of the chunks that hold a word of the question often leaves the answer out, and fusing it in pulls the answer down. A smaller k gives each ranking's first places more weight, which is why 20 did best of the three. The default is chosen between hybrid and BM25 only; vector stays a retriever to ask for.

## The tuning set (77 questions, 911 chunks)

Hybrid at k = 60, the constant when the models ran; the fusion constant section gives the other k.

| Model | Retriever | Top 1 | Top 3 | Top 10 | MRR |
| --- | --- | --- | --- | --- | --- |
| (none) | bm25 | 29 (38%) | 36 (47%) | 44 (57%) | 0.442 |
| bge-small-en-v1.5 | vector | 37 (48%) | 51 (66%) | 63 (82%) | 0.598 |
| bge-small-en-v1.5 | hybrid | 31 (40%) | 43 (56%) | 54 (70%) | 0.506 |
| multilingual-e5-small | vector | 34 (44%) | 41 (53%) | 55 (71%) | 0.532 |
| multilingual-e5-small | hybrid | 32 (42%) | 40 (52%) | 49 (64%) | 0.501 |
| all-minilm-l6-v2 | vector | 37 (48%) | 43 (56%) | 61 (79%) | 0.564 |
| all-minilm-l6-v2 | hybrid | 31 (40%) | 38 (49%) | 56 (73%) | 0.491 |
| arctic-embed-s | vector | 37 (48%) | 47 (61%) | 64 (83%) | 0.582 |
| arctic-embed-s | hybrid | 32 (42%) | 41 (53%) | 53 (69%) | 0.508 |
| qwen3-embedding-0.6b | vector | 36 (47%) | 52 (68%) | 65 (84%) | 0.591 |
| qwen3-embedding-0.6b | hybrid | 32 (42%) | 42 (55%) | 56 (73%) | 0.514 |

## The generated set, the regression check (61 questions, 86 chunks)

Hybrid at k = 60.

| Model | Retriever | Top 1 | Top 3 | Top 10 | MRR |
| --- | --- | --- | --- | --- | --- |
| (none) | bm25 | 44 (72%) | 57 (93%) | 60 (98%) | 0.830 |
| bge-small-en-v1.5 | vector | 48 (79%) | 55 (90%) | 60 (98%) | 0.862 |
| bge-small-en-v1.5 | hybrid | 48 (79%) | 58 (95%) | 60 (98%) | 0.877 |
| multilingual-e5-small | vector | 46 (75%) | 56 (92%) | 61 (100%) | 0.845 |
| multilingual-e5-small | hybrid | 49 (80%) | 59 (97%) | 60 (98%) | 0.886 |
| all-minilm-l6-v2 | vector | 46 (75%) | 54 (89%) | 60 (98%) | 0.836 |
| all-minilm-l6-v2 | hybrid | 49 (80%) | 59 (97%) | 59 (97%) | 0.885 |
| arctic-embed-s | vector | 44 (72%) | 55 (90%) | 61 (100%) | 0.823 |
| arctic-embed-s | hybrid | 47 (77%) | 59 (97%) | 60 (98%) | 0.870 |
| qwen3-embedding-0.6b | vector | 49 (80%) | 61 (100%) | 61 (100%) | 0.893 |
| qwen3-embedding-0.6b | hybrid | 49 (80%) | 59 (97%) | 60 (98%) | 0.891 |

## The fusion constant

Hybrid on the tuning set at k = 20, 60 and 100. The rows at k = 60 are the ones above.

| Model | k | Top 1 | Top 3 | Top 10 | MRR |
| --- | --- | --- | --- | --- | --- |
| arctic-embed-s | 20 | 32 (42%) | 41 (53%) | 59 (77%) | 0.513 |
| arctic-embed-s | 60 | 32 (42%) | 41 (53%) | 53 (69%) | 0.508 |
| arctic-embed-s | 100 | 32 (42%) | 41 (53%) | 53 (69%) | 0.505 |
| bge-small-en-v1.5 | 20 | 32 (42%) | 44 (57%) | 60 (78%) | 0.524 |
| bge-small-en-v1.5 | 60 | 31 (40%) | 43 (56%) | 54 (70%) | 0.506 |
| bge-small-en-v1.5 | 100 | 31 (40%) | 43 (56%) | 54 (70%) | 0.504 |
| multilingual-e5-small | 20 | 32 (42%) | 40 (52%) | 53 (69%) | 0.505 |
| multilingual-e5-small | 60 | 32 (42%) | 40 (52%) | 49 (64%) | 0.501 |
| multilingual-e5-small | 100 | 32 (42%) | 40 (52%) | 50 (65%) | 0.500 |

## Speed, size and memory

| Model | Seconds per 1,000 chunks | Seconds for the chunks, each run | Query latency, median (ms) | Embedding the query, median (ms) | Load (s) | Size (MB) | Peak resident memory (MiB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| bge-small-en-v1.5 | 56.1 | 51.07, 51.64, 50.54 | 13.9 | 11.6 | 2.0 | 134 | 1,386 |
| multilingual-e5-small | 49.4 | 45.12, 42.71, 45.00 | 12.9 | 10.5 | 4.3 | 493 | 1,960 |
| all-minilm-l6-v2 | 17.7 | 17.23, 16.16, 15.91 | 7.2 | 5.0 | 1.8 | 92 | 1,086 |
| arctic-embed-s | 50.5 | 46.03, 44.90, 46.03 | 14.4 | 12.0 | 1.8 | 134 | 1,395 |
| qwen3-embedding-0.6b | 1,055.7 | 961.74 | 333.0 | 327.3 | 3.5 | 1,207 | 7,597 |

Each model was measured in a process of its own, one at a time, with nothing else running, after the scores. That process read no document: the chunks' `embedding_text` and the first 50 tuning questions were written to a file first.

- **Seconds per 1,000 chunks**: the median of three runs, each embedding all 911 chunks in one call after the model was loaded and warmed up, times 1,000 / 911. qwen3-embedding-0.6b had one run: it is not part of the rule, and a run takes about 16 minutes.
- **Query latency**: the median of 50 hybrid queries (the first 50 tuning questions) over the 911 chunks: embedding the query, its dot products with the 911 vectors, BM25's ranking, and the fusion at k = 60 (the constant does not change the work). The next column is the embedding alone; the JSON also has the fastest and slowest query.
- **Load**: checking the SHA-256 of the pinned files, then loading them.
- **Size**: the pinned files on disk, in MB of 10^6 bytes.
- **Peak resident memory**: the measuring process's `ru_maxrss`: Python, numpy, torch and transformers (544 to 545 MiB after the imports, before a model was loaded), the model, and the 911 vectors.
