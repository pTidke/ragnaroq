# Faster than 0.6.1

Commit: adae779089abb30bec3cc86f6202e0dadae225e2 (the code of ragnaroq 0.6.2, but for how it calls a model in its own process: [With EasyOCR](#with-easyocr) is of c7e02c6d6a92f646d83cd703d43ce31ebe77544d)
Machine: 4 CPUs (Intel Xeon @ 2.10GHz), 15 GiB RAM, no GPU, Linux 6.18.44 x86_64, Python 3.12.3, Tesseract 5.3.4, pypdfium2 5.16.0, pdfplumber 0.11.11
Date: 2026-12-23 (UTC)

What 0.6.2 gains over 0.6.1, on the machine and the files of [the speed baseline](2026-12-speed-baseline.md), and that its output is the same. Tesseract is the only OCR engine, except under [With EasyOCR](#with-easyocr). The timings of the first section are also in [2026-12-faster-reading.json](2026-12-faster-reading.json).

## Reading and searching

| Command | 0.6.1, the baseline (s) | 0.6.1 on this day (s) | 0.6.2 (s) | Times as fast | 0.6.2 with `--jobs 1` (s) |
| --- | --- | --- | --- | --- | --- |
| `convert`, 60 pages with a text layer | 232.2, 220.7 | 272.2 | 58.1, 65.9 | 3.3 to 4.7 | 204.9 |
| `convert`, 20 scanned pages | 82.0, 80.1 | 105.5 | 19.8, 21.8 | 3.7 to 5.3 | 68.5 |
| `index`, 200 Word, Excel, HTML and Markdown files | 30.5, 31.4 | 41.6 | 10.9, 11.5 | 2.6 to 3.8 | 31.7 |
| `search` by keyword, 50,000 chunks | 6.00, 6.07 | 7.60 | 0.77, 0.71 | 7.8 to 10.8 |  |

Each number is one command in a process of its own with nothing else running, as in the baseline. The machine is a virtual one, and slower on some days than on others, so 0.6.1 was timed once more on the day of 0.6.2. "Times as fast" goes from the slowest run of 0.6.2 against the fastest of 0.6.1 to the fastest against the slowest.

| Command | 0.6.1 on this day: processor time (s), largest process (MiB) | 0.6.2 | `--jobs 1` |
| --- | --- | --- | --- |
| `convert`, 60 pages with a text layer | 670.1, 729 | 216.6, 730 | 204.8, 730 |
| `convert`, 20 scanned pages | 246.3, 162 | 71.3, 240 | 68.3, 163 |
| `index`, 200 Word, Excel, HTML and Markdown files | 41.5, 116 | 35.2, 117 | 31.5, 120 |
| `search` by keyword, 50,000 chunks | 7.5, 923 | 0.8, 75 |  |

The memory is that of the largest single process.

- **A PDF** gains from four pages at once, each with a Tesseract on one thread. With `--jobs 1` it is read a little faster than by 0.6.1 and for about a third of the processor time, because Tesseract's own threads mostly waited for each other.
- **Other files** gain from four files at once, each read by a process and written by another.
- **A search** gains from the keyword index: it no longer reads the chunks.

## With EasyOCR

EasyOCR computes in the process of the run, on every processor, so it reads one page at a time, with no other OCR beside it. Measured with Python 3.13.18, EasyOCR 1.7.2 and torch 2.16.0, one run after another with nothing else running. The last run of 0.6.2 is of the commit above, and the others are of the same code but for what it does when memory is short:

| Command, with Tesseract and EasyOCR | 0.6.1 (s) | 0.6.2 (s) |
| --- | --- | --- |
| `convert`, 4 scanned pages | 129.1, 123.8, 117.2 | 93.8, 110.2, 85.6 |
| `index`, 15 files: a scan of 2 pages, a PDF of 2 pages with a text layer, and 13 Word files | 82.7 | 67.7 |

The output is the same, but for the new `index/keyword.sqlite`.

At first 0.6.2 was slower here than 0.6.1: it took 162.6 s for the four pages. A third of one page, read by EasyOCR three times in a row, shows why:

| EasyOCR is loaded | and reads | Its threads have | Seconds | Times that they went to sleep |
| --- | --- | --- | --- | --- |
| in the main thread | in the main thread, as in 0.6.1 | heaps of their own | 7.3, 7.2, 6.7 and 5.8, 6.5, 6.5 | 200 |
| in the main thread | in another thread | heaps of their own | 10.8, 10.8, 11.5 | 183,000 |
| in the main thread | in another thread, as in 0.6.2 at first | one heap | 11.5, 11.3, 11.4 | 197,000 |
| in a thread that then ends | each time in a thread that then ends | one heap | 7.2, 7.4, 7.4 | 88,000 |
| in a thread that then ends | the same, as in 0.6.2 now | heaps of their own | 5.5, 5.6, 5.2 | 100 |

Beside one Tesseract a whole page took 58.3 s, and by itself 23.3 to 27.0. So 0.6.2 now calls a model that reads in this process as the last row does, and lets no other OCR run beside it.

Tesseract by itself is called as before. With this code the 20 scanned pages took 21.5 s and the 60 pages with a text layer 63.2 s, and these two, the 120 files (with one job and with four) and the 54 PDFs of [The same output](#the-same-output) came out the same to the byte as with the code before it.

For the names model and the embedding model, which run when all is read, the heaps hardly matter. In one heap they took 336 s for 48 documents and 8.8 s for 160 chunks, and with heaps of their own 320 s and 9.6 s.

## Memory

Eight scans of six A4 pages, indexed with 1 to 4 jobs. Memory that several processes share is counted once, and the most of about ten samples a second is given.

| | Main process (MiB) | All processes (MiB) | Time (s) |
| --- | --- | --- | --- |
| 0.6.1 | 182 | 457 | 86.9 |
| 0.6.2, `--jobs 1` | 133 | 364 | 67.9 |
| 0.6.2, `--jobs 2` | 265 | 748 | 30.4 |
| 0.6.2, `--jobs 3` | 323 | 938 | 22.3 |
| 0.6.2, `--jobs 4` | 378 | 1,229 | 20.1 |

So the default is one job for each processor and each 512 MiB of memory that the machine or container has, up to 4.

## A keyword search over 50,000 chunks

The folder is `search/` of `references/bench/make_corpus.py`: 50,000 chunks, `chunks.jsonl` of 131,832,040 bytes. Each search is one `ragnaroq search --retriever bm25 --k 50 --json` in a new process, with nothing else running, and the numbers are the medians of the five questions of `references/bench/run.py`.

| | Wall (s) | Peak memory (MiB) |
| --- | --- | --- |
| 0.6.1 | 8.34 | 923 |
| 0.6.2, from memory, with no keyword index | 8.47 | 925 |
| 0.6.2, with the keyword index, first run | 0.68 | 67 |
| 0.6.2, with the keyword index, second run | 0.80 | 67 |

All of them printed the same bytes for the five questions: the same hits, order and scores.

In one process, opening the folder takes 0.2 s with the keyword index. From memory it takes 3.4 s, and the first search 2.6 s more to count the words. After that a search takes 72 ms from the keyword index and 120 ms from memory (medians of 15).

Making the keyword index of these chunks takes 7.1 s and 76 MiB. The file is 40 MB.

## How a page is handed to Tesseract

0.6.1 gave Tesseract every page as a PNG in colour, whatever was on it. It now gives raw pixels: in grey when the three colours of every pixel are the same, and otherwise in colour. Whether that changes what is read was checked before the change, on every image that these files send to the engine, by comparing Tesseract's output (the words, their boxes and their confidence) byte for byte with its output for the PNG:

| Images | Without colour | Same output as grey | With colour | Same output as raw colour | Same output if made grey |
| --- | --- | --- | --- | --- | --- |
| The 24 reference scans (five IRS documents and the code table, in four profiles) | 48 | 48 | 0 | | |
| The five IRS documents themselves, every page | 5 | 5 | 140 | 140 | 0 |
| The text PDF and the scan of the speed set | 80 | 80 | 0 | | |
| The names tuning folder and the demo folder | 135 | 135 | 58 | 58 | 0 |

That is 466 images and 305,351 words. So a page is made grey only when nothing is lost. Tesseract looks for ink in each colour by itself, and every page with any colour in it reads otherwise in grey: of four such pages, with 654 to 1,434 words each, between 1 and 173 words came out otherwise.

What it gains, over 8 pages of each kind read three times, one after another, to encode the page and have it read:

| Pages | As a PNG (s) | As raw pixels (s) |
| --- | --- | --- |
| Of the text PDF, sent in grey | 3.60 | 3.18 |
| Of the scan, sent in grey | 4.64 | 3.85 |
| Of an IRS document, sent in colour | 3.85 | 4.13 |

In colour nothing is gained: when the same 8 pages were read four at a time, with the two forms taking turns, they took 3.94 s as PNG and 3.89 s as raw pixels.

## Pages too large to draw

A page is drawn with at most 16 million pixels. 0.6.1 gave up a page that would have more, its text layer included. Five test PDFs of one page each, read by both:

| Page | 0.6.1 | 0.6.2 |
| --- | --- | --- |
| A0 with a text layer | failed, 0 lines, `page.failed` | native, 9 lines, 101 dpi, `render.reduced` |
| A3 scan at 300 dpi, drawn at 200 | scanned, 6 lines, 200 dpi | scanned, 6 lines, 200 dpi |
| A3 scan at 100 dpi, so to be drawn at 300 | failed, 0 lines, `page.failed` | scanned, 6 lines, 287 dpi, `render.reduced` |
| 200 by 200 inches with a text layer | failed, 0 lines, `page.failed` | native, 6 lines, `render.too-large` |
| 200 by 200 inches, a scan | failed, 0 lines, `page.failed` | failed, 0 lines, `render.too-large` |

## The same output

0.6.2 against 0.6.1 on this machine, with the same packages. Left out of the comparison is only what each run writes anew or an upgrade renews: the time (`created_at`), the version, the hash of the settings, and the reading keys with the names keys made from them.

- **A new index of 120 files** (the demo folder, the names tuning folder, 24 files like those of the speed set, 10 more in every format, and 16 PDFs with columns, headers, stamps and turned pages): all 778 files, the 120 themselves and what the index holds, are the same to the byte. 0.6.2 writes one more, `index/keyword.sqlite`.
- **An upgrade of the index that 0.6.1 made of them**: nothing is read or cut again (108 files reused, 12 of a kind that is not read, 1.2 s), `changes.json` lists nothing, and the run after it does the same. The index is the one 0.6.1 made, with `index/keyword.sqlite` beside it.
- **With `--semantic`**, over the names tuning folder: a new index is the same to the byte, but for the seconds that each answer took (391 files, and `index/keyword.sqlite`). An upgrade asks the model about none of the 48 documents, reads nothing and lists nothing, and so does the run after it.
- **The number of jobs**: with `--jobs 1` and `--jobs 4` the 120 files gave the same 779 files, the 54 PDFs below the same 386, and the 20 generated documents of the names tuning folder, with `--semantic`, the same 140.
- **54 PDFs against 0.6.1**, the 24 reference scans and the 30 PDFs of `tests/pdf_cases.py`: 50 are the same to the byte. The other four are the pages too large to draw, as shown above. (In 7 of the 50, Tesseract had run out of its 120 seconds when 0.6.1 read them on a busy machine. Read again by 0.6.1 with nothing else running, they are the same.)
- **An upgrade of 0.6.1's index of those 54 PDFs**, where it had left something unread in 11 (the four large pages, and the 7 that Tesseract had no time for): those 11 are read and no other, `changes.json` lists only their chunks, and the run after it reads nothing.
