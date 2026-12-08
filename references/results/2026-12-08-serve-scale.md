# Serving 50,000 chunks: load, search and memory

Commit: c56d32d4955054d0832ea4ab87d52c2de3d4c166
Machine: 4 CPUs (Intel Xeon @ 2.10GHz), 15.7 GiB RAM, no GPU, Linux 6.18.44-fc-v1362 x86_64, Python 3.13.18, torch 2.15.0+cu132, transformers 5.24.1, numpy 2.5.5
Date: 2026-12-08 (UTC)
Model: bge-small-en-v1.5, the default, from its pinned files, offline.

How long a folder of 50,000 chunks takes to load and to search, how much memory it holds, and how large its vector index is. Every measured number below is also in [2026-12-08-serve-scale.json](2026-12-08-serve-scale.json), with each run's times; the differences, shares and ratios in the prose are worked out from them. The times and the memory change from run to run.

## The folders

Two indexed folders of 50,000 chunks were made by copying the chunk rows of a real index, each copy with new ids. Each `.ragnaroq/` is whole: its `manifest.json` lists the new ids of each file's rows, so a load takes them as an index run wrote them.

- **Demo copies**: the 20 chunks of `references/demo`, 2,500 times. Their `embedding_text` is short, 114 characters on average, so this folder is the light case. `chunks.jsonl` is 71,742,500 bytes.
- **Tuning copies**: the 911 chunks of `references/names/tuning` (read with no OCR, at the default settings), 55 times, the last copy cut short at 50,000. Their `embedding_text` is 648.9 characters on average, as in real documents. `chunks.jsonl` is 131,840,070 bytes. The folder also has the vector index of bge-small-en-v1.5: the tuning folder's index was copied in and brought up to date, and every one of the 50,000 chunks kept the vector of its text (908 distinct texts), in 3.36 s.

## Load and search

| Folder | Retriever | Load (s) | First search (s) | Query, median (ms) | Query, slowest (ms) | Queries over 1 s | Resident after the load (MiB) | Resident after the first search (MiB) | Peak resident memory (MiB) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| demo copies | bm25 | 1.51 | 0.95 | 48.1 | 95.8 | 0 | 436 | 529 | 531 |
| tuning copies | bm25 | 2.02 | 3.01 | 85.1 | 144.9 | 0 | 581 | 918 | 924 |
| tuning copies | hybrid | 2.47 | 9.79 | 416.4 | 1,622.4 | 4 | | 1,794 | 1,835 |

Each row is the median of three runs, but for the slowest query and the queries over 1 s, which are those of the worst run. Each run is in a fresh Python process, one at a time, with nothing else running. A run loads the folder with `ServedFolder.open`, makes a first search, then makes 20 searches, the first 20 questions of `references/chunking/generated.questions.jsonl` at k = 10, through `ragnaroq.serve.search` with the retriever of the row.

- **Load**: `ServedFolder.open`, which reads `manifest.json`, `chunks.jsonl` and `metadata.json`.
- **First search**: the first search after the load. It builds the BM25 over the 50,000 chunks; a hybrid search also reads the vector index and loads the model.
- **Query, median**: the median of the 20 searches after the first.
- **Query, slowest**: the slowest of those searches, 60 in the three runs.
- **Queries over 1 s**: how many of a run's 20 searches took over 1 s, in the run where most did.
- **Resident memory**: the process's resident set (`VmRSS`) after the load and after the first search, and its peak (`ru_maxrss`). After the imports, before the load, it was 37 MiB. The hybrid runs did not record it after the load. The BM25 adds 93 MiB to the demo copies and 337 MiB to the tuning copies. The hybrid peak also holds torch, the model and the 50,000 vectors.

Both retrievers stay within the targets for a folder of this size, a load under 15 s and a median query under 1 s. The targets are on the median of the 20 queries, not on each one: for hybrid, 4 of the 20 queries took over 1 s in each of three runs, up to 1.62 s, while the slowest BM25 query took 144.9 ms. A hybrid query, 416.4 ms in the median, takes about five times a BM25 query: much of it is Python work over all 50,000 chunks, ranking the vectors' cosines and fusing the two rankings.

## The vector index

| Chunks | `vectors.f32` (bytes) | `rows.jsonl` (bytes) | `index.json` (bytes) | Total (bytes) | MB per 1,000 chunks |
| --- | --- | --- | --- | --- | --- |
| 911 | 1,399,296 | 118,430 | 469 | 1,518,195 | 1.67 |
| 50,000 | 76,800,000 | 6,500,000 | 471 | 83,300,471 | 1.67 |

The 911 chunks are the tuning folder, indexed with `ragnaroq index --embed`. A row of the index holds 384 float32 numbers (1,536 bytes) and a line of `rows.jsonl` with the chunk's id and the SHA-256 of its text (130 bytes), so the index grows by 1.67 MB of 10^6 bytes per 1,000 chunks.
