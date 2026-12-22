# Pages and files in parallel

Status: design for packages S2 and S3 of the [audit's plan of action](../plans/2026-12-10-audit-plan-of-action.md), which ship in 0.6.2. The plan decided what the packages do. This file decides how. Choices the plan left open are marked **(call)**.

## Intent

`--jobs N` (0, the default: one job a processor, up to 4) reads N pages of a PDF at once, and N files of a folder at once, and gives the bytes that one job gives.

Targets, on the 4 processors of the [speed baseline](../../../references/results/2026-12-speed-baseline.md): the 60-page PDF at least 3 times as fast, the folder of 200 mixed files at least 2.5 times.

## What must not happen

- The output depends on `--jobs`: a line, a verdict, an order, a key or a hash.
- A file or a page that fails takes another with it.
- Waiting for a turn counts as time spent reading, so that a busy run drops an image or gives up on a file.
- A killed run leaves something the next run cannot use.
- Ctrl-C waits for a long document to end.
- `--jobs 1` behaves in any way unlike 0.6.1.

## Where the time goes

One average file of the mixed folder takes 0.6.1 about 145 ms, in two processes that take turns:

| Work | ms | Where |
| --- | --- | --- |
| reading the file, and sending the result | 47 | the worker process |
| cutting and writing its chunks and Markdown (`write`) | 75 | the main process |
| the rest: receiving, deciding, mentions, installing | 24 | the main process |

Python runs one thread at a time in a process, so threads alone would still do two thirds of this work in turn, and could not reach 1.5 times. So `write` moves to a process as well **(call)**. That alone gave 2.3 times: of the 9 s of work left in the main process, 4.2 s went into opening and packing results that only pass through it, and 2.3 s into judging again documents with no image to add. So a result stays packed on its way from the process that reads to the one that writes, unless a model has to see an image in it **(call)**. That gave 3.5 times. A PDF is different: most of its time is Tesseract, a program of its own, so threads are enough.

## What a run shares

`src/ragnaroq/jobs.py`, a new module, has one class, `Slots(jobs)`. `convert` makes one for itself, or is given the one of an `index` run.

- **OCR slots**: at most `jobs` pages or files are in OCR at once, over the whole run.
- **Images**: at most `jobs + 1` drawn pages are held at once, over the whole run. A place is taken before a page is read, and given back when the page has no image or its OCR is done.
- **One at a time**: an engine without `parallel = True` is never called twice at once; nor are the image describer and the third reader. `TesseractCli.parallel` is `True`. `EasyOcr` has none, and neither has an engine a user wrote, so both are safe without a change.
- **Stop**: `stop()` makes every wait for a turn end, kills the worker processes that are reading, and lets no new page or file start.

A thread takes these in one order: image, then the locks of its engines, then an OCR slot. Nothing is waited for while a slot is held, so there is no deadlock.

An engine's own time limit starts when it has its slot. For a file that is not a PDF, the whole step that reads its images takes its locks and one slot first, once, and the time it waited is added to the file's deadline.

## Pages

`convert` reads the pages in order from one worker process, as today, and hands each page's OCR and comparison to a pool of `jobs` threads. The pages come out in order. A page's failure stays in that page. With one job there is no pool: the same function is called where it stands.

The third reader runs after the pages, for one document at a time, and its time budget starts when its turn comes.

## Files

The main thread walks the folder, reads each file's bytes, hashes them and decides: skip, carry over, cut again or read. Only the last two are jobs.

A job runs in one of `jobs` threads and works in a private folder outside `.ragnaroq`. It has a file reader of its own, and its own writer: a process that writes the output files and says what the run has to know of them (the counts, the chunk ids, the strategy, whether a person must look). The writer gets one of three things: what the reader sent, still packed, with the images to save; the finished document, when it is a PDF's or a model read its images; or a stored `document.json`, to be cut again. It starts with the job's second file, or with its first document of more than 1,000 lines **(call)**: a run that reads one small file should not wait 0.3 s for a process. If the writer fails in any way, the job writes the files itself, so an error is the one 0.6.1 gives.

With `Config.isolate_pages` off, files are read one at a time **(call)**: PDFs are then read in the main process, by a library that takes one thread at a time. The pages of a PDF are still handed out to `jobs` threads.

The main thread does everything that touches `.ragnaroq`:

- It waits until fewer than `jobs` files are being read before it reads the next file's bytes, so at most `jobs` files are held.
- It installs each file's output as soon as its job is done, in whatever order they end. If what was cut again cannot be read back, it reads the file, there and then.
- It records entries, notes and progress lines in the order of the walk. A long file holds back the lines of those after it, not their work.

## When a run is killed

`.ragnaroq` has one writer, the main thread. What it writes, in order: each file's output is copied into `tmp/`, the old folder is removed, the new one is renamed into `files/`; then, once every file is done, the names, the labels, the folder's files, and `manifest.json` last.

A kill while a file is installed leaves its old folder, no folder or the new one. The next run judges each folder on its own, by its `entry.json` and the ids of its chunks (`_carry`): the old one as the manifest says, a missing one is read again, a new one is carried over. It never asks what else was installed. So it does not matter that the files done before a kill are no longer the first ones of the walk.

Private folders are left in the system's temporary folder, as today.

Ctrl-C reaches the main thread. It calls `stop()`, waits for the jobs to end and raises. In a terminal Tesseract gets the same signal and ends at once; if only the main process is signalled, the pages in OCR are read to their end first. No job outlives `index()` or `convert()`.

## Memory

A worker process may use `--page-memory-mb`, so a run may use `jobs` times that. `docs/commands.md` and the help of `--jobs` say so.

## Settings

`Config.jobs` is left out of `sha256()`, of `reading_sha256()` and of every key. `jobs` must be 0 or more. `--jobs` is on `convert`, `index` and `evaluate`. `convert --jobs 1` and `index --jobs 1` start no thread and no writer.

## Tests

`tests/test_jobs.py`, new:

- `test_jobs_changes_neither_hash`, and no reading key.
- `test_pages_keep_their_order_with_four_jobs`, with an engine whose first page is the slowest.
- `test_the_document_is_the_same_for_one_job_and_four`, apart from `created_at`.
- `test_an_engine_that_is_not_parallel_is_never_called_twice_at_once`, over pages and over files.
- `test_a_parallel_engine_is_called_by_as_many_as_there_are_jobs`, and never by more, over several PDFs.
- `test_no_more_images_are_held_than_jobs_and_one`.
- `test_one_failing_page_does_not_lose_the_others_with_four_jobs`.
- `test_four_jobs_write_the_same_state_as_one`: every file of `.ragnaroq`, apart from `created_at`, over the demo folder with a fake engine; again after a changed `--chunk-chars`.
- `test_progress_lines_keep_the_walk_order`.
- `test_a_worker_that_crashes_fails_one_file_only`.
- `test_a_run_killed_with_four_jobs_resumes`: a `SIGKILL` once some files are installed. The state after the next run is that of a run nobody killed, and what only had to be cut again is not read.
- `test_a_file_that_waits_for_a_turn_keeps_its_images`: the wait is longer than the file's time limit.
- `test_a_writer_that_dies_costs_nothing`, and one that raises gives 0.6.1's error.
- `test_an_interrupt_ends_the_run_and_its_jobs`, for `convert` and `index`: no thread and no process is left.
- `test_one_job_starts_no_thread_and_no_writer`, and `test_without_isolation_files_are_read_one_at_a_time`.
- `test_no_more_files_are_held_than_there_are_jobs`.
- `test_what_ends_a_program_in_an_engine_ends_the_run`: a `SystemExit` raised in a page's thread leaves `index()` as itself.

## Upgrade

Nothing is read again. An engine written by a user is now called from other threads, one call at a time. `jobs=1` calls it as before.
