# Faster than 0.6.1

Machine: 4 CPUs (Intel Xeon @ 2.10GHz), 15 GiB RAM, no GPU, Linux 6.18.44 x86_64, Python 3.12.3, Tesseract 5.3.4
Date: 2026-12-22 (UTC)

The speed work after 0.6.1, against [the speed baseline](2026-12-speed-baseline.md), on the same machine and the same files.

## A keyword search over 50,000 chunks

The folder is `search/` of `references/bench/make_corpus.py`: 50,000 chunks, `chunks.jsonl` of 131,832,040 bytes. Each search is one `ragnaroq search --retriever bm25 --k 50 --json` in a new process, with nothing else running, and the numbers are the medians of the five questions of `references/bench/run.py`.

| | Wall (s) | Peak memory (MiB) |
| --- | --- | --- |
| 0.6.1 | 7.10 | 923 |
| With the keyword index, first run | 0.64 | 66 |
| With the keyword index, second run | 0.60 | 66 |

All three printed the same bytes for the five questions: the same hits, order and scores.

In one process, opening the folder takes 0.16 s with the keyword index. From memory it takes 2.5 s, and the first search 3.0 s more to count the words. After that a search takes 67 ms from the keyword index and 144 ms from memory (medians of 15).

Making the keyword index of these chunks takes 5.0 s and 74 MiB. The file is 40 MB.
