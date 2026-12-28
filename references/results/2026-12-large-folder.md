# A folder of 20,000 files

Commits: bbc2342 (0.7.5), and c2a2f3d (after 0.7.5, with the change that this report decides)
Machine: 4 CPUs (Intel Xeon @ 2.30GHz), 15 GiB RAM, no GPU, Linux 6.18.44-fc-v5796 x86_64, Python 3.13.18
Date: 2026-12-28 (UTC)

The published times stopped at 200 files. This is what a folder of 20,000 costs, and what was done about it (package D7 of the plan). Every number of the tables is also in [2026-12-large-folder.json](2026-12-large-folder.json). [`references/bench/large.py`](../bench/large.py) makes the folder and times it.

## The decision

**`metadata.json` keeps its form.** The plan asked whether it should point to each document's own file and not hold its content. It should not: what cost 6.3 GiB was that a run and the server held all of it in memory at once, not that it is a large file.

- **A run** now holds of each document only what the folder's own files are made from, and writes `metadata.json` one document at a time, the same to the byte.
- **The server** reads it one document at a time for `list_documents`.
- Pointers would break every program that reads the file, which is a documented output, to save 5% of what the index takes on disk.

## The folder

Word, Excel, HTML and Markdown files in equal numbers, 100 to a folder, with no PDF, so nothing here is OCR. Each has about 21 chunks and takes 42 KB of `metadata.json`. That is a hard case for memory: the 48 documents of the names tuning set, 28 of them real, take 8.8 KB each.

## Time and memory

Each step is a process of its own, with nothing else running. The memory is that of the largest process at its peak. For 2,000 files each number is the mean of two runs, with the two versions taking turns; the others are of one run. `list_documents` and `search, served` are a server from its start to the answer to its first call.

### 200 files, 4,272 chunks

| Step | 0.7.5 (s) | 0.7.5 (MiB) | After (s) | After (MiB) |
| --- | --- | --- | --- | --- |
| `first run` | 7.58 | 123 | 7.82 | 101 |
| `nothing to do` | 0.95 | 109 | 0.65 | 69 |
| `one file edited` | 1.87 | 124 | 1.50 | 71 |
| `dry run` | 0.54 | 69 | 0.58 | 69 |
| `status` | 0.35 | 69 | 0.34 | 69 |
| `search` | 0.37 | 69 | 0.30 | 69 |
| `list_documents` | 0.96 | 169 | 0.75 | 94 |
| `search, served` | 0.63 | 88 | 0.63 | 88 |

### 2,000 files, 42,796 chunks

| Step | 0.7.5 (s) | 0.7.5 (MiB) | After (s) | After (MiB) |
| --- | --- | --- | --- | --- |
| `first run` | 59.86 | 731 | 63.66 | 252 |
| `nothing to do` | 6.53 | 687 | 4.42 | 106 |
| `one file edited` | 16.50 | 744 | 14.19 | 259 |
| `dry run` | 2.48 | 69 | 2.29 | 69 |
| `status` | 1.17 | 71 | 1.23 | 71 |
| `search` | 0.47 | 72 | 0.48 | 72 |
| `list_documents` | 3.83 | 925 | 1.55 | 107 |
| `search, served` | 0.88 | 119 | 0.89 | 120 |

### 20,000 files, 428,314 chunks

| Step | 0.7.5 (s) | 0.7.5 (MiB) | After (s) | After (MiB) |
| --- | --- | --- | --- | --- |
| `first run` | 663.62 | 6,373 | 733.45 | 662 |
| `nothing to do` | 78.23 | 6,433 | 47.25 | 609 |
| `one file edited` | 174.67 | 6,462 | 158.53 | 731 |
| `dry run` | 25.64 | 293 | 26.76 | 292 |
| `status` | 10.80 | 220 | 10.71 | 220 |
| `search` | 2.35 | 325 | 2.41 | 325 |
| `list_documents` | 37.05 | 8,476 | 11.22 | 256 |
| `search, served` | 2.99 | 441 | 3.00 | 441 |

- **Memory.** A run over 20,000 files took 6.2 to 6.3 GiB, also when it had nothing to do, and `list_documents` 8.3 GiB. They now take 0.6 to 0.7 GiB and 0.25 GiB. Memory still grows with the folder, by 25 to 30 KB a file.
- **The first run** is not shown to be faster or slower. With 20,000 files it took 663.62 s before and 733.45 s after, one run each, and making the files was slower too the second time (77 s against 53 s). So the two versions read one folder of 1,000 files in turns, four times each: 33.4 s and 106 s of processor time before, 32.6 s and 104 s after. What the change adds is that each document's metadata is read once more, to be written: 13 s of a profiled run over 20,000 files.
- **The time grows in step with the folder**, or a little faster. From 2,000 to 20,000 files, a first run takes 11 to 12 times as long, and so does a run with nothing to do.

## What a run writes

| File in `.ragnaroq/` (MB) | 200 files | 2,000 files | 20,000 files |
| --- | --- | --- | --- |
| `chunks.jsonl` | 15.1 | 150.9 | 1,510.0 |
| `metadata.json` | 8.4 | 84.2 | 842.6 |
| `index/keyword.sqlite` | 6.1 | 58.6 | 591.0 |
| `manifest.json` | 0.4 | 4.0 | 39.7 |
| `chunking-plan.json` | 0.1 | 0.8 | 8.2 |
| `chunking-plan.md` | 0.1 | 0.5 | 5.2 |
| `files/` | 127.9 | 1,278.7 | 12,788.2 |

`files/` is what is kept of each document, `document.json` first of all.

## The same output

One folder of 1,000 files read by both versions: all 6,009 files they write are the same to the byte, but for `created_at`, the time of the reading, in each `document.json`. A run of the new version over the index that 0.7.5 made of the 20,000 files, with nothing to do, left the six files of the folder that were compared as they were: `chunks.jsonl`, `metadata.json`, both plans, `manifest.json` and the keyword index.

## What is left

- **One edited file** takes 158.53 s with 20,000 files, and 47.25 s of that is what a run with nothing to do takes. Most of the rest is the keyword index, which is made again as a whole when any chunk changes: 16.7 s of 21.5 s in a profiled run over 2,000 files.
- **A run with nothing to do** reads the metadata of every document twice and writes `metadata.json` again, although nothing in it changed.

Neither needs another form of any file. Both are left for a package of their own.
