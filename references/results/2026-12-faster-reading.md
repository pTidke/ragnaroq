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

## How a page is handed to Tesseract

0.6.1 gave Tesseract every page as a PNG in colour, whatever was on it. It now gives raw pixels: in grey when the three colours of every pixel are the same, and otherwise in colour. Whether that changes what is read was checked before the change, on every image that these files send to the engine, by comparing Tesseract's output (the words, their boxes and their confidence) byte for byte with its output for the PNG:

| Images | Without colour | Same output as grey | With colour | Same output as raw colour | Same output if made grey |
| --- | --- | --- | --- | --- | --- |
| The 24 reference scans (five IRS documents and the code table, in four profiles) | 48 | 48 | 0 | | |
| The five IRS documents themselves, every page | 5 | 5 | 140 | 140 | 0 |
| The text PDF and the scan of the speed set | 80 | 80 | 0 | | |
| The names tuning folder and the demo folder | 135 | 135 | 58 | 58 | 0 |

That is 466 images and 305,351 words. So a page is made grey only when nothing is lost. Tesseract looks for ink in each colour by itself, and every page with any colour in it reads otherwise in grey: of four such pages, with 654 to 1,434 words each, between 1 and 173 words came out otherwise.
