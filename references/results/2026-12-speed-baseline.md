# How fast 0.6.1 is

Commit: 18aca432f558de3430b24c5965dde72a3b4cbd50 (ragnaroq 0.6.1)
Machine: 4 CPUs (Intel Xeon @ 2.10GHz), 15 GiB RAM, no GPU, Linux 6.18.44 x86_64, Python 3.12.3, Tesseract 5.3.4, pypdfium2 5.16.0, pdfplumber 0.11.11
Date: 2026-12-22 (UTC)

What the speed work after 0.6.1 is measured against. Every number is also in [2026-12-speed-baseline.json](2026-12-speed-baseline.json). `references/bench/` makes the files and times them.

| Measure | Count | Run 1, wall (s) | Run 2, wall (s) | Rate (a second) | Processor time (s) | Peak memory (MiB) |
| --- | --- | --- | --- | --- | --- | --- |
| text | 60 pages | 232.25 | 220.70 | 0.26 | 544.0 | 728 |
| scan | 20 pages | 81.99 | 80.11 | 0.24 | 182.7 | 161 |
| mixed | 200 files | 30.53 | 31.35 | 6.55 | 30.7 | 116 |
| search | 1 search | 6.00 | 6.07 | 0.17 | 6.0 | 923 |

The rate, the processor time and the memory are those of the first run. The two runs are within 5% of each other.

- **text**: `ragnaroq convert` on a 60-page PDF of dense A4 pages with a text layer. Tesseract reads every page as well, as the cross-check.
- **scan**: `ragnaroq convert` on 20 such pages with no text layer, drawn at 200 dots an inch.
- **mixed**: `ragnaroq index` on 50 Word, 50 Excel, 50 HTML and 50 Markdown files with no pictures.
- **search**: one `ragnaroq search` by keyword in a new process, over 50,000 chunks: the median of five questions.

Each measure is one command, timed from its start to its end in a process of its own with nothing else running. The processor time counts the command and every program it started. The peak memory is that of the largest single process.

## What the time goes on

- **PDF pages wait for Tesseract**, which reads one page at a time. It starts one thread a processor and most of their time is lost to waiting on each other: 544 s of processor time for 232 s of reading. On 8 dense pages, `OMP_THREAD_LIMIT=1` gave the same bytes in 51.5 s instead of 53.3 s, and in 12.9 s with four pages at once.
- **Other files are read one after another**, each on one processor. Of the time an average file of the mixed folder takes, about a third goes on reading it in the worker process, half on cutting and writing its chunks, and the rest on handing it over and checking it.
- **A search** spends nearly all its time parsing `chunks.jsonl` and building the word counts of 50,000 chunks before it can answer.

## Run it again

```bash
python references/bench/make_corpus.py /tmp/bench
python references/bench/run.py /tmp/bench --json /tmp/bench.json
```

Making the files takes about a minute, and timing 0.6.1 about six. To time another version, put its `src` folder on `PYTHONPATH`.
