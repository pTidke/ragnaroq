# Pages and files in parallel

Status: design for packages S2 and S3 of the [audit's plan of action](../plans/2026-12-10-audit-plan-of-action.md), which ship in 0.6.2. The plan decided what the packages do. This file decides how. Choices the plan left open are marked **(call)**.

## Intent

`--jobs N` (0, the default: one job for each processor and each 512 MiB of memory, up to 4) reads N pages of a PDF at once, and N files of a folder at once, and gives the bytes that one job gives.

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

- **Turns**: whoever calls an engine, the image describer or the third reader has its turn first. At most `jobs` pages or files have theirs at once, over the whole run, and they get them in the order in which they asked.
- **Alone**: a reader says with `parallel` how it may be called: `True`, several times at once (`TesseractCli`); `False`, from any thread but once at a time (`EasyOcr`, `PaddleOcrVl`, `SmolVlm`). A turn with one of the second kind is had alone: see below. One that says nothing, as an engine that a user wrote for 0.6.1, may go by the order of its calls or belong to one thread, so with it everything is read with one job **(call, after review)**. What a class says counts only for the `read` it writes itself: a subclass that writes its own says it again.
- **Images**: at most `jobs + 1` drawn pages are held at once, over the whole run. A place is taken before a page is read, and given back when the page has no image or its OCR is done.
- **Stop**: `stop()` makes every wait for a turn end, kills the worker processes that are reading, and lets no new page or file start.

A thread takes a place for an image first, and then its turn. It waits for no other thread of the run while it has its turn, so there is no deadlock.

An engine's own time limit starts with its turn. For a file that is not a PDF, the whole step that reads its images is one turn, and the time it waited is added to the file's deadline.

### A model in this process

EasyOCR, the third reader and the describer compute on every processor. At first the thread that read a page called them, one thread at a time, with Tesseract beside it. That made 0.6.2 slower than 0.6.1 for a scan that EasyOCR reads too, 163 s for four pages instead of 117 to 129, for three reasons. One is the heap that all threads shared ([below](#memory)). The others:

- OpenMP, on which these models compute, keeps threads of its own for each thread that has called it, for as long as that thread lives. Once they are more than the processors, it lets them sleep between any two steps. A page took 40 s from the thread of a page, and 25 s from the main thread.
- Beside one Tesseract the same page took 58 s.

So a model has its turn alone, and is called in a thread of that turn, which ends with it. It is loaded in a thread that ends as well, because loading computes too **(call, after a measurement)**. Where there is no memory or no thread for that, the thread that has the turn calls it itself. As turns come in the order in which they were asked for, the models of up to `jobs` pages come one after the other, and then the Tesseracts of these pages all at once. The four pages then took 86 to 110 s ([measured](../../../references/results/2026-12-faster-reading.md#with-easyocr)). With one job a model is called where 0.6.1 called it.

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

Ctrl-C reaches the main thread. It calls `stop()`, waits for the jobs to end and raises. A second Ctrl-C shortens that wait to 3 seconds, then the private folders are removed; a job that is still running cannot make one again. In a terminal Tesseract gets the same signal and ends at once; if only the main process is signalled, as by the stop button of a notebook, `stop()` kills it. Only a model that is reading in this process (EasyOCR, the third reader) is waited for, and one that is being fetched or loaded for 3 seconds. No job outlives `index()` or `convert()`.

## Memory

A worker process may use `--page-memory-mb`, so a run may use `jobs` times that. `docs/commands.md` and the help of `--jobs` say so.

The default number of jobs goes by memory as well as by processors, one for each 512 MiB **(call, after review)**: over eight A4 scans of six pages, one job takes 330 MiB in all its processes, two 730, three 950 and four 1,190. In a container of 1,000 MiB, where 0.6.1 needs 360, four jobs got the whole run killed. What counts is the least of the machine's memory and of the limits of every control group around the process. A number that the user gives is kept, except above the limits of the process itself (`ulimit -v` and `-d`), beyond which it gets nothing.

Linux ends the process that has most memory, which may be the run. So each worker, and each Tesseract, has itself ended first (`oom_score_adj`) **(call, after review)**: a run whose worker is ended does that work again, with fewer jobs.

The threads of a command share one heap **(call, after review)**. glibc gives each thread its own and keeps there most of what is freed: over eight A4 scans of six pages the main process grew to 900 MB with four jobs, and to 380 MB in one heap, in the same time. Handing large blocks back to the system at once (`M_MMAP_THRESHOLD`) took 300 MB, and a tenth more time. Only the commands set this. A program that calls the library has an allocator of its own to look after. A command that reads with a model in this process does not set it either: in one heap the threads of EasyOCR wait for each other, and a page takes a third longer **(call, after a measurement)**. The names model and the embedding model, which run when all is read, do not mind.

## When the system has no room

Four jobs need more processes, threads, open files and memory than one, so a container or a `ulimit` can be too small for them where one job runs. A run must then read what one job would read **(call, after review)**:

- A pool works with the threads it gets, down to the thread that called. A worker that started only in part is stopped, not waited for.
- A thread that finds no memory can end where no `except` is reached: before it begins, or at any call. Python then waits for it for ever. `src/ragnaroq/threads.py` has a thread that says whether it still exists, and whoever waits for one looks once a second **(call, after review)**. Its work counts as having found no room, and the place it held among the drawn pages is given back.
- An answer that comes after an error in the thread that asked is never taken for that to the next question: the process is started again.
- What failed for want of room has rules of its own: `reader.not-started`, `reader.killed` (SIGKILL, or no memory left for its answer) and `ocr.no-room`. A page with one of them is read again, alone, when the other pages of its document are done. Of the two readings the one that lacks less stays: the second can reach its time limit **(call, after review)**.
- A lack of memory is known by its words where a library has no `MemoryError` for it, as torch and OpenCV **(call, after review)**. The third reader's failures count too, with `ocr.no-room`: a page it could not have drawn again, and a line for which its model found no memory.
- If a file still has one, its result is dropped. The other jobs end, their processes go, the file is done again by itself in the main thread, and the run goes on with half as many jobs. A note says so.
- What has no room even alone is recorded with that rule, and the next run tries it once more.
- What is stored is never taken for damaged because there was no room to read or write it **(call, after review)**. Its file would be read again, OCR included, and a second try that read less would replace the first one's reading for good. The file is done again by itself, as above; when one job has no room either, the run stops and the index stays as it was. So does a run that cannot ask an engine for its version: that is part of every reading key, and without it every file would be read again. The same holds for the answers of the names model in `names.json`.
- A private folder that cannot be removed, as that takes an open file, is removed at the end of the run, which waits up to two seconds for it **(call, after review)**.
- Several runs in one program do not know of each other. Each goes on with fewer jobs when it finds no room, and with one job it raises the error, as 0.6.1 did. `docs/commands.md` says when to give them one job each.
- No more jobs are started than the limit on open files allows, at 20 files a job. A process that can open fewer than 20 more stops before it judges a file: what it cannot open would look missing, its stored output and its reader libraries too. A file or a folder that cannot be opened for want of a descriptor is opened again when the other jobs have ended, and stops a run that has one job: left out as `unreadable`, its chunks would leave the index.

## Settings

`Config.jobs` is left out of `sha256()`, of `reading_sha256()` and of every key. `jobs` must be 0 or more. `--jobs` is on `convert`, `index` and `evaluate`. `convert --jobs 1` and `index --jobs 1` start no thread and no writer.

## Tests

`tests/test_jobs.py`, new:

- `test_jobs_changes_neither_hash`, and no reading key.
- `test_pages_keep_their_order_with_four_jobs`, with an engine whose first page is the slowest.
- `test_the_document_is_the_same_for_one_job_and_four`, apart from `created_at`.
- `test_an_engine_that_is_not_parallel_is_never_called_twice_at_once`, over pages and over files.
- `test_a_parallel_engine_is_called_by_as_many_as_there_are_jobs`, and never by more, over several PDFs.
- `test_a_model_is_called_by_one_thread_which_then_ends`, `test_no_other_ocr_runs_beside_a_model`, and `test_the_models_of_a_run_are_never_called_at_once` over a folder.
- `test_turns_come_in_the_order_in_which_threads_ask`, and `test_a_model_is_loaded_by_a_thread_that_then_ends`.
- `test_no_more_images_are_held_than_jobs_and_one`.
- `test_one_failing_page_does_not_lose_the_others_with_four_jobs`.
- `test_four_jobs_write_the_same_state_as_one`: every file of `.ragnaroq`, apart from `created_at`, over the demo folder with a fake engine; again after a changed `--chunk-chars`.
- `test_progress_lines_keep_the_walk_order`.
- `test_a_worker_that_crashes_fails_one_file_only`.
- `test_a_run_killed_with_four_jobs_resumes`: a `SIGKILL` once some files are installed. The state after the next run is that of a run nobody killed, and what only had to be cut again is not read.
- `test_a_file_that_waits_for_a_turn_keeps_its_images`: the wait is longer than the file's time limit.
- `test_a_writer_that_dies_costs_nothing`, and one that raises gives 0.6.1's error.
- `test_an_interrupt_ends_the_run_and_its_jobs`, for `convert` and `index`: no thread and no process is left.
- `test_an_interrupt_does_not_wait_for_tesseract`: only this process gets the signal, and the program would run for a minute more.
- `test_one_job_starts_no_thread_and_no_writer`, and `test_without_isolation_files_are_read_one_at_a_time`.
- `test_no_more_files_are_held_than_there_are_jobs`.
- `test_what_ends_a_program_in_an_engine_ends_the_run`: a `SystemExit` raised in a page's thread leaves `index()` as itself.
- `test_a_second_interrupt_leaves_no_document_behind`, and `test_a_job_that_outlives_its_run_writes_nothing`.
- `test_the_threads_of_a_command_that_reads_share_one_heap`, and `test_the_threads_of_a_model_keep_heaps_of_their_own`.

`tests/test_engines_of_your_own.py`: what an engine sees that says nothing of `parallel`, that says `False`, and that inherits its `read`.

`tests/test_shortage.py`: runs with few threads, programs, open files and little memory give what one job gives, and none waits for ever. `tests/test_threads.py`: the same when single threads end for want of memory.

## Upgrade

Nothing is read again. An engine written by a user is called as before, page after page in the thread that called, until it says `parallel`.
