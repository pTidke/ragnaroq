# Changelog

## 0.7.7 — 31 December 2026

For a folder with damaged files, and for a Mac. A file that no reader can open now says what is wrong with it, where a run gave the name of a Python error, and some that failed are read. On macOS the memory limit of a page or a file now holds, where nothing held a reader before. What is read, judged and cut from a sound file is the same as in 0.7.6. The first run on a folder of 0.7.6 reads no file again and lists nothing. That goes for the files that had failed, too: Changed says how to have them read.

### Added

- **Python 3.13 and 3.14** are supported beside 3.12. Every change is now tested on Linux with all three, and on macOS with Python 3.12 and 3.14.
- **A test that damages files.** `tests/test_fuzz_readers.py` damages 14 files of all nine formats in 200 ways each, always the same ones. Whatever the bytes are, a reader has to give a document or refuse the file with a rule.

### Changed

- **On a Mac, `--page-memory-mb` now holds.** macOS refused the limit that RAGnaroq asked for, and no message said so, so a crafted file could take all the memory of the machine. A page or a file that needs more than the limit, 2,048 MB by default, now fails there with `budget.page-memory`, `file.memory` or `reader.killed`, as it does on Linux. Raise the limit for a file that needs more ([docs/how-it-works.md](docs/how-it-works.md#pdfs-you-did-not-choose)).
- **The package version is 0.7.7, and the format stamps stay:** `document.json` `0.7.0`, and the chunks, the metadata and the manifest `0.4.2`. No version of the reading, of the trust rules, of the chunking or of the keyword index is raised, so the first run of 0.7.7 on a folder of 0.7.6 reads, judges and cuts no file again, and lists nothing. A file that 0.7.6 failed over is therefore read again only when it changes, or when you leave it out for one run with `--exclude`, or with `--fresh` ([docs/upgrading.md](docs/upgrading.md#upgrading-from-076)).

### Fixed

Each of the first five gave `file.failed` with the name of a Python error in a run.

- **A PowerPoint file with damaged parts** is refused with `pptx.invalid`, and an **Excel file whose cells name a number format that it does not hold** with `xlsx.invalid`.
- **A Word, Excel or PowerPoint file whose archive asks for a newer version of the zip format** is refused with `file.zip-invalid`. `ragnaroq convert` ended with a traceback on it.
- **XML in an encoding that is not read,** such as GBK, or that nobody knows, is refused with `xml.encoding`, and the message says to save the file as UTF-8.
- **Half of an emoji in a JSON file,** which a program leaves when it cuts a text there, no longer fails the file. It is written as `�`, and its line is flagged `json.half-character`.
- **A JSON number with a huge exponent,** such as `1e99999999999999999999`, is written as it stands in the file.
- **A Word, Excel or PowerPoint file that is cut short** is called damaged or cut short. It was called "not a format RAGnaroq reads".
- **A file that is no PDF and whose reader the system killed** (`reader.killed`) is no longer lost: raising `--page-memory-mb` reads it again, as it already did for a PDF.
- **On Linux, a page or file that used up its memory could be called a crash** (`page.crashed`, `file.crashed`), and Python 3.14 made that likely. A reader whose memory is full can still need more stack, and Linux ends a process that cannot have it. The worker now takes the 8 MB of address space for its stack before the limit is set, so the reason given is the limit: `budget.page-memory` or `file.memory`.
- **On macOS, a PDF whose reader the system ended for want of memory** is `reader.killed` and tried once more. It was `pdf.unreadable`, which is never tried again.

### Measured

- **An upgrade.** The folder of 110 files of the measurement of 0.7.4, indexed by 0.7.6 with Tesseract. The first run of 0.7.7 reused all 108 files that are read, in 0.5 seconds on 4 CPUs, listed nothing, and left the 1,791 chunks, the metadata and the keyword index the same to the byte. So it did in that folder with copies of 17 of its files. A vector index made by 0.7.6 was reused whole.
- **The same readings.** With all of them read again with `--fresh`, OCR included, they came out the same to the byte. So they did in a new environment, with pypdfium2 5.16.1 in place of 5.16.0, where the 27 PDFs of the folder were read again.
- **Another Python.** From Python 3.12 to 3.14, with the same libraries, the run read the one CSV and the one JSON file of that folder again and wrote the keyword index anew. The chunks and the answers of a search were the same.
- **Going back.** On the index that 0.7.7 had written, 0.7.6 read nothing, in 0.5 seconds, listed nothing, and wrote the same chunks.
- **Files that had failed.** A folder of 12 files, seven of them damaged, one for each fault of the readers above. 0.7.6 failed over all seven. The first run of 0.7.7 reused the seven as they were, and with `--fresh` read two of them and named the damage of the other five. Leaving the seven out for one run did the same, and read no other file.
- **Damaged files.** 35,000 damaged files of all nine formats gave a document or a refusal with a rule, each of them, and so did 5,959 damaged PDFs in a trial of their own.
- **macOS.** The whole test suite passed on macOS 26, on one of Apple's own processors, with Python 3.12, 3.13 and 3.14.

### Known limits

The limits of the reading are those of 0.7.6 but for what is fixed above ([docs/limits.md](docs/limits.md)). Those of what is new:

- **A file that had failed stays failed** until it changes, is left out for one run, or is read with `--fresh`.
- **Under Python 3.13 and 3.14, macOS 26 can end a reader at the limit before it says why.** The file is then `reader.killed`, not `file.memory` or `budget.page-memory`.
- **Macs with an Intel processor are not in the checks of each change.** The suite ran there once, without Tesseract, and the one test that failed was wrong itself. It was corrected and not run there again.
- **On Windows nothing limits the memory** of `ragnaroq convert`.
- **XML in GBK or Shift_JIS is refused, not read.**
- **A very long heading makes a very large index.** Every chunk repeats the headings above it, so the index grows with the square of its length: a JSON file with one key of 40,000 characters makes 125 MB. The fuzz test found it, and a later release will change it.

## 0.7.6 — 29 December 2026

For a folder with scans or PDF tables, where every run ended with exit code `2` and nothing could change that. What a person found on the page is now kept in a file beside the documents, and an item that is settled there never asks again. And for a large folder: a run over 20,000 files takes about a tenth of the memory. What is read and cut is the same as in 0.7.5, and so is every verdict until a person decides otherwise. The first run on a folder of 0.7.5 reads no file again and lists nothing.

### Added

- **`ragnaroq review FOLDER`** lists every line, table, picture and note that a person still has to look at, with its place, what the rules say of it, and an entry for the file below. Each stands behind a `#`, so nothing is accepted by accident. A pattern after the folder lists only the files that match, and `--json` gives the same for a program ([docs/commands.md](docs/commands.md#ragnaroq-review)).
- **`ragnaroq-review.toml`,** a file that you keep beside your documents, holds what the person decided: that an item is right as it was read, what stands on the page in its place, or that it cannot be read. `seen = true` closes a whole file, and leaves what was not compared `flagged` in the search. The next run judges the files with new entries again from what it stored, without reading them and without OCR. When every item is settled, the run exits `0`.
- **No decision reaches another text.** They are kept by the SHA-256 of the file's content and the id of the item, and an entry is applied only while the item still reads as it did. So they follow a file that is renamed, hold for its copies, and end when the file changes. The run names each entry that it did not apply. Taking an entry out gives back what the rules say.
- **The record of it.** In `document.json` a line that a person settled has a reading whose `source` is `person`, and every other reading stays. Flags name the tables, pictures and notes that a person closed ([docs/output.md](docs/output.md#what-a-person-decided)).
- **`ragnaroq status` counts the decisions,** and names `ragnaroq review` when a file needs a person. Its `--json` has the new keys `decisions` and `decisions_error`.

### Changed

- **A run no longer holds the metadata of every document in memory,** only what the folder's own files are made from. It writes `metadata.json` one document at a time, the same to the byte. The numbers are under Measured.
- **The server's `list_documents` reads `metadata.json` one document at a time,** and gives the same answer.
- **The package version is 0.7.6, and the format stamps stay:** `document.json` `0.7.0`, and the chunks, the metadata and the manifest `0.4.2`. No version of the reading, of the trust rules, of the chunking or of the keyword index is raised, so the first run of 0.7.6 on a folder of 0.7.5 reads, judges and cuts no file again, and lists nothing ([docs/upgrading.md](docs/upgrading.md#upgrading-from-075)).

### Measured

- **An upgrade.** The folder of 110 files of the measurement of 0.7.4, indexed by 0.7.5 with Tesseract. The first run of 0.7.6 reused all 108 files that are read, in 0.5 seconds on 4 CPUs, listed nothing, and left the 1,791 chunks, the metadata and the keyword index the same to the byte. So it did in that folder with copies of 17 of its files. A vector index made by 0.7.5 was reused whole.
- **Going back.** On the index that 0.7.6 had written, 0.7.5 read nothing, in 0.6 seconds, listed nothing, and wrote the same chunks.
- **Decisions.** In that folder 45 of the 108 files need a person, with 522 items. With every entry taken as `ragnaroq review` prints it, the next run judged the 45 files in 1.7 seconds, read none and left nothing to look at: 1,791 chunks `accepted`, where 1,546 were, with the same ids and the same text to embed. With the file taken away, the run after it gave the first chunks and metadata again, to the byte. This shows that the entries work, not how long a person takes to compare 522 items.
- **A folder of 20,000 files,** with 428,314 chunks: a run took 0.6 to 0.7 GiB of memory, where 0.7.5 took 6.2 to 6.3, and with nothing to do it took 47 seconds, where it took 78. The server's `list_documents` took 0.25 GiB, where it took 8.3, and a first run is neither faster nor slower ([references/results/2026-12-large-folder.md](references/results/2026-12-large-folder.md)).

### Known limits

The limits of the reading are those of 0.7.5 ([docs/limits.md](docs/limits.md)). Those of what is new:

- **There is no screen for it yet.** You compare each item with its page yourself. The review screen of the roadmap will write the same file.
- **A wrong cell of a table cannot be corrected.** `page = false` leaves the whole table out of the chunks.
- **A later version can number its lines otherwise.** An entry whose line then reads otherwise is named and not applied, and the item is listed again. A file marked as seen stays so while its content is the same, also when a later version finds more in it.
- **`chunks_changed` lists every chunk of a file that was judged again,** also those that say the same: 1,218 in the folder above, of which 245 differed. None needed a new embedding.
- **0.7.5 and older do not know the file,** and keep part of what it did. [docs/upgrading.md](docs/upgrading.md#upgrading-from-075) says how to go back.
- **One edited file still makes the whole keyword index again.** In the folder of 20,000 files that run takes 159 seconds.

## 0.7.5 — 28 December 2026

For a folder that holds the same text more than once: a report saved in three places, or the menu of every page of a web site. A search gives such a text once and names the other places, so ten hits are ten different texts. What is read, judged and cut is the same as in 0.7.4, and the first run on a folder of 0.7.4 reads no file again and lists nothing. Restart every server when you upgrade: 0.7.4 and 0.7.5 answer from each other's index, but slowly.

### Added

- **The other places of a text.** Each hit has `also_at`: the `id`, `cite`, `status` and `path` of every other place of its text that the filters let through, whether it ranks or not. `ragnaroq search` names three of them after `also at:` and counts the rest ([docs/serving.md](docs/serving.md#copies-and-repeated-text)).
- **`--all-copies`,** and `all_copies=True` in Python, give each place as a hit of its own, as 0.7.4 did.
- **Lines that do the same for your own store.** A vector database holds every copy. [docs/vector-databases.md](docs/vector-databases.md#showing-a-repeated-text-once) has a few lines that keep the best of the hits with the same text; the tests run them.

### Changed

- **A search gives a repeated text once.** Of the chunks with the same text under the same headings, whichever files they are in, the one that ranks best is the hit, and the search goes on until it has `k` different texts. The same words under other headings stay hits of their own, since they can answer another question. The score and the ranks of a hit are what they were.
- **The server's `search` does so too.** It gives at most 10 places, each with its `id`, `cite` and `status`, and `also_at_more` says how many more there are. A hit without other places has neither key.
- **The keyword index has another format, `2`:** it holds which chunks say the same. The first run writes it again, once. Until then each search reads every chunk, with the same answer, and `ragnaroq status` says that the index is of another version.
- **The package version is 0.7.5, and the format stamps stay:** `document.json` `0.7.0`, and the chunks, the metadata and the manifest `0.4.2`. No version of the reading, of the trust rules or of the chunking is raised, so the first run of 0.7.5 on a folder of 0.7.4 reads, judges and cuts no file again, and lists nothing ([docs/upgrading.md](docs/upgrading.md#upgrading-from-074)).

### Fixed

- **The source archive on PyPI held the held-out data:** the pages and the questions that are kept to judge a release once, which nobody who works on the rules should see before. It leaves them out now, and a test fails when a held-out set is added and not left out. The wheel, which `pip install` takes, never held them. The archives of 0.7.4 and older hold it still, and so does the public repository.
- **The tests in the source archive pass where it is unpacked.** 11 of them read `.github/`, which it did not carry.

### Measured

- **An upgrade.** The folder of 110 files of the measurement of 0.7.4, indexed by 0.7.4 with Tesseract. The first run of 0.7.5 reused all 108 files that are read, in 0.8 seconds on 4 CPUs, 0.25 of them for the keyword index, listed nothing, and left the 1,791 chunks and the metadata the same to the byte. So it did in that folder with copies of 17 of its files. A vector index made by 0.7.4 was reused whole.
- **Going back.** On the index that 0.7.5 had written, 0.7.4 read nothing, in 0.8 seconds, listed nothing, and wrote the same chunks.
- **A folder with every document in it twice.** The 77 questions of the retrieval tuning set were asked by keyword, with ten hits each, of its 48 documents and a copy of each. 0.7.4 gave 385 different texts in 770 hits, and 0.7.5 gave 770. The answer was among the ten hits for 40 of the questions with 0.7.4 and for 44 with 0.7.5, and among the first three for 32 and for 37. Without the copies both find it for 44 and for 37, so the copies no longer cost an answer.
- **Speed.** Over 50,000 chunks a keyword search took 48 ms where 0.7.4 took 44, the median of 30, a whole `ragnaroq search` 0.46 seconds and 88 MiB where it took 0.44 seconds and 83 MiB, and the keyword index 42.5 MB where it took 40.0.
- **Against a search that looks at every chunk.** Over 25 made-up folders and 450 searches, by keyword, by vector and hybrid, with filters and without, both gave the same hits and the same other places, from the keyword index and from memory.

### Known limits

The limits of the reading are those of 0.7.4 ([docs/limits.md](docs/limits.md)). Those of what is new:

- **Texts that differ in a single character are two hits,** such as those of an older version of a file, or of a scan of it.
- **The summary of a copied table is a hit of its own,** because it begins with the path of its file.
- **A vector database that you fill from `chunks.jsonl` holds every copy,** and gives each until you fold its hits.

## 0.7.4 — 28 December 2026

For a folder whose files move. A file that was renamed or moved, or that is a copy of another, is not read again and need not be embedded again. A page is read again when a picture that it shows changed, and a server that cannot read the folder's new index says so. What a reading gives is the same as in 0.7.3, but for a picture whose bytes cannot be read, and the first run on a folder of 0.7.3 reads no file again. Restart every server when you upgrade: one of 0.7.3 or older does not say when it is behind.

### Added

- **Files that move, and copies.** A file whose content was at another path in the last run, or is at another path of the folder too, is not read again, OCR included: its metadata and its chunks are made from the reading that is stored there, and are what a new reading would give. A run and `--dry-run` count these files as `moved` and `copied` and name the other path, and the JSON of both has the new counts. With `--semantic`, the names model is asked once for all copies, and not again for a file that moved. A few files are read all the same, such as a page that does not find the same pictures in its new folder ([docs/commands.md](docs/commands.md#files-that-moved-and-copies)).
- **The vectors of a file that moved can be kept.** The ids of its chunks change with its path. `changes.json` has the new key `moved`: the old path, the new one, and the old and the new id of each chunk that says the same. The other lists are as they were, so a store that leaves `moved` aside is still right. [docs/vector-databases.md](docs/vector-databases.md#keeping-the-vectors-of-a-file-that-moved) has the lines that keep the vectors in Qdrant, Chroma, Pinecone and pgvector.
- **Copies are named.** `manifest.json` has the new key `duplicate_of` in the entry of a copy: the path of the first file with the same content.
- **The pictures of a page are recorded.** `pictures.json` beside the output of a Markdown file or a web page says what each picture beside it was when the page was read: the SHA-256 of its content, or the rule that says why it was not read. `manifest.json` has the new key `pictures` in the entry of such a page, the SHA-256 of that file ([docs/output.md](docs/output.md)).

### Changed

- **0.7.3 cannot read the index of a folder that holds copies, or a page that shows pictures** and that 0.7.4 has read: it refuses the keys `duplicate_of` and `pictures`, as every version refuses a key that it does not know. Its `search` and `status` stop with an error, and so does its server when it is started. An index without these two keys it reads as before. 0.7.2 and older can read neither ([docs/upgrading.md](docs/upgrading.md#upgrading-from-073)).
- **The package version is 0.7.4, and the format stamps stay:** `document.json` `0.7.0`, and the chunks, the metadata and the manifest `0.4.2`. No version of the reading, of the trust rules or of the chunking is raised, so the first run of 0.7.4 on a folder of 0.7.3 reads, judges and cuts no file again, and lists nothing.

### Fixed

- **A page is read again when a picture that it shows changed.** A Markdown file or a web page was read again only when its own content changed, so one that was indexed before its picture was there kept the flag `image.not-found` after the picture came. A run and `--dry-run` now give the reason `a picture that it shows was added, changed or removed`. Pages that 0.7.3 or older read come under this only once they were read again (see the known limits, and [docs/commands.md](docs/commands.md#pages-and-their-pictures)).
- **A picture beside a page whose bytes cannot be read,** as on a disk that fails, made the whole page `failed`. The page is read, and the picture is flagged `image.unreadable`.
- **A server that cannot read the new index of its folder** goes on with the last one that it could read, and says so now. It did so in silence, and after an upgrade of the runs alone it answered for good with the text from before an edit. The reason, and what to do, are in the `note` of the answers of all four tools, in their errors and on stderr. In Python, `ServedFolder.behind` has the reason. Nothing is said while a run is writing. A server of 0.7.3 or older that is running stays silent: restart it ([docs/serving.md](docs/serving.md#the-tools)).
- **An index that a later version wrote is named as one.** `search`, `status` and `serve` give both versions and say to upgrade. They said to run `ragnaroq index`, which in the older version reads every file again.

### Measured

- **An upgrade.** The folder of 110 files of the measurement of 0.7.3, indexed by 0.7.3 with Tesseract. The first run of 0.7.4 reused all 108 files that it had read, in 0.3 seconds on 4 CPUs, listed nothing, and left the 1,791 chunks and the metadata the same to the byte. The other 2 files are pictures, which both skip.
- **A folder that was renamed.** Every file of that folder moved into another one: 0.7.4 took 2.2 seconds. It took 105 files as moved and read 3, two pages with pictures and an XML file that cannot be read. 0.7.3 read all 108, in 73 seconds. The two indexes are the same to the byte, but for the times and versions of the two runs and for `changes.json`. Its `moved` paired 1,790 of the 1,791 chunks, and the vector index embedded one text; the text of the chunk that is left names its file. When that folder was moved once more, 0.7.4 read 1 file and took the other 107 as moved: it had recorded the pictures of the two pages, and found them in the new folder.
- **The pictures of a page.** One picture that was changed in that folder had 1 page read again, in 0.3 seconds. A run opens each picture once: with nothing to do, over 1,000 pages that show 5,001 pictures (493 MB, held in memory by the system), it took 1.5 seconds where 0.7.3 took 0.8. From a disk, add the time to read the pictures once.
- **Copies.** The same folder with copies of 17 of its files, indexed by 0.7.3: the first run of 0.7.4 reused all 123 files that are read, named 14 as copies (the other 3 are two pictures and the file that cannot be read) and listed nothing.
- **Going back.** On the index that 0.7.4 had written, 0.7.3 read nothing, in 0.2 seconds. On that of the folder with copies it read all 123 files again, in 73 seconds. With `manifest.json` removed first it reused them all, in 0.2 seconds, and wrote the same chunks. On the index of the folder that was renamed, in which 0.7.4 had read two pages with pictures, `status` of 0.7.3 stops with an error, and its run would read all 108 files. With `manifest.json` removed first it read those 2 pages and reused the other 106 files, in 0.3 seconds, and wrote the same chunks.
- **Random histories.** Over 747 random histories of small folders, in which files were renamed, copied, swapped, edited and removed and runs were killed, each run left what an index made from nothing holds. So it was over 638 more, of pages and their pictures, once pages were read again for these.

### Known limits

The limits of the reading are those of 0.7.3 ([docs/limits.md](docs/limits.md)). Those of what is new:

- **A search can give the same text once for each copy.** Each copy keeps chunks of its own, with its own path.
- **A file that was moved and edited in the same run is read** as a new one: its content is new.
- **A page that 0.7.3 or older read is not read again for its pictures,** until something else, such as an edit, an option or `--fresh`, had it read once: nothing tells what they were. Nor is a page that failed.

## 0.7.3 — 25 December 2026

For a folder that is indexed again and again. Its settings can stay in a file, files can be left out, the index can lie outside the folder, a change of the trust rules no longer reads a file again, and a vector database can see that it missed a run. From Python, `index` indexes a folder and `convert` reads every format. What is read, judged and cut is the same as in 0.7.2, and the first run on a folder of 0.7.2 reads no file again. 0.7.2 and older cannot read an index that 0.7.3 has written, so upgrade a server together with the runs that index its folder.

### Added

- **Settings that stay.** The table `[index]` of the folder's `ragnaroq.toml` gives options to every run: `lang`, `dpi`, `ocr`, `trust-native`, `semantic`, `embed`, `embed-model`, `chunk-chars`, `jobs` and `exclude`. Until now one that was left out of a command read a format again, or took the names off the chunks. The command line wins, and `--no-trust-native`, `--no-semantic` and `--no-embed` switch one off. A mistake stops the run before any file is read, with a message that names the line ([docs/commands.md](docs/commands.md#settings-that-stay-index)).
- **A run says which setting is not what it was.** The manifest records the settings of each run. Where one differs from the last run, a line gives both values and how many files are read, judged or cut again for it. It comes before any file is read, with `--quiet` too, and in `--dry-run`. In Python the lines are in `report.changed_settings`. `ragnaroq status` shows the settings of the last run.
- **Files left out.** `--exclude GLOB`, and `exclude` in `[index]`, leave files out of the index. Each is listed as skipped, with the reason `excluded`, and a folder that is left out whole is not entered. The command line adds to the list of the table and takes nothing from it. A change of the patterns reads no other file again ([docs/commands.md](docs/commands.md#files-left-out---exclude)).
- **An index outside its folder.** `--state-dir DIR` on `index`, `status`, `search` and `serve`, and `state_dir=` in Python, put the index in a folder of your choice, so that a folder that cannot be written to can be indexed. `folder.json` there says which folder it is the index of. A command stops, and changes nothing, when that place is inside the folder, is the index of another folder or holds other files, and when the folder is empty while its index is not, as when a share is not mounted ([docs/commands.md](docs/commands.md#an-index-outside-the-folder---state-dir)).
- **Indexing from Python.** `from ragnaroq import index` does what the command does, with the same defaults, and gives an `IndexReport`; it raises `FolderError` when the folder cannot be indexed. The package carries `py.typed`, so type checkers use its hints.
- **A vector database can see that it missed a run.** Each run overwrites `changes.json`, so a store that missed one could not know. `changes.json` has three new keys, `run`, `before` and `after`: the number of the run, and the SHA-256 of `chunks.jsonl` before and after it. `manifest.json` has `chunks_sha256`. [docs/vector-databases.md](docs/vector-databases.md#seeing-that-a-run-was-missed) has the lines that a store follows, which the tests run. It compares the checksums and not the number, because a number starts again when the index is made from nothing, and goes back when it is restored from a copy.

### Changed

- **A change of the trust rules judges a file again and does not read it.** The rules and their settings have a key of their own, beside that of the reading. When it changes, the file gets new verdicts from its stored `document.json` and is cut again, which gives what a new reading would. A run says `judged again`, `--dry-run` says `judged`, and its JSON has the count `judged`. `changes.json` lists such a file only when its status or its chunks say something else. `--trust-native` and `--same-letters` are such settings, so switching one on or off no longer reads the files. With a third reader a scan is read all the same when the new rules leave it a line that this reader has not seen.
- **`convert()` reads every format.** In Python, `convert()` read PDFs only, and raised `ConversionError` for every other file. It now reads what the command reads, in a worker process with the same limits, and `write()` saves the pictures of the file. Bytes that are of no format it can tell raise a `ConversionError` that asks for `filename`.
- **`--exclude` is an option of its own.** Until now `--exclude` was accepted as short for `--exclude-script`. A script that used it so must write `--exclude-script` out: `ragnaroq index` takes the value for a pattern of files.
- **What a run says.** A pattern in `ragnaroq.toml` that matches no file gets a note with its line, with `--quiet` too. A run without `--embed` that added or changed chunks names the vector index that it left behind. A folder that cannot be written to is refused with a message that names `--state-dir`. The JSON of `ragnaroq status` has the new keys `settings` and `state_dir`.
- **0.7.2 and older cannot read an index that 0.7.3 has written.** `manifest.json` has the new keys `settings` and `chunks_sha256`, and `judging` in the entry of a file that was not judged by the default rules, and an older version refuses a key that it does not know. Its `search` and `status` stop with an error, and so does its server when it is started, until its own `ragnaroq index` has run, which reads every file again. A server of 0.7.2 that is running goes on answering from the chunks that it had ([docs/upgrading.md](docs/upgrading.md#upgrading-from-072)).
- **The package version is 0.7.3, and the format stamps stay:** `document.json` `0.7.0`, and the chunks, the metadata and the manifest `0.4.2`. No version of the reading, of the trust rules or of the chunking is raised, so the first run of 0.7.3 on a folder of 0.7.2 reads no file again. One that 0.7.2 indexed with `--trust-native` or `--same-letters` has the files that the switch concerns judged once.

### Fixed

- **A name with an accent did not match its own pattern** where the two were typed in two ways of Unicode, as `é` is on macOS and elsewhere. Paths are compared in the form NFC, in `ragnaroq.toml` and in the filter `path` of a search.

### Measured

- **An upgrade.** The folder of 110 files of the measurement of 0.7.2, indexed by 0.7.2 with Tesseract. The first run of 0.7.3 reused all 108 files that it had read, in 0.3 seconds on 4 CPUs, listed nothing, and left the 1,791 chunks and the metadata the same to the byte. The other 2 files are pictures, which both skip.
- **An upgrade with a switch.** The same folder, indexed by 0.7.2 with `--trust-native`: the first run of 0.7.3 with the switch judged the 25 PDFs again and reused the other 83 files, in 1.3 seconds. It listed the 25 files and their 814 chunks, none of which differed.
- **A setting of the trust rules.** Switching `--trust-native` on over an index without it judged the 25 PDFs in 1.3 seconds. 0.7.2 read those 25 PDFs again for the same switch, in 79 seconds. Without OCR, where the switch decides the verdict of every page, 18 files went from `review` to `ok`, and the chunks and the metadata were those of a new reading, to the byte.
- **Going back.** On the index that 0.7.3 had written, 0.7.2 read all 108 files again, in 77 seconds. With `manifest.json` removed first it reused all 108, in 0.2 seconds, and wrote the same chunks.
- **A store that misses runs.** Over 100 random histories of a folder, with runs that were missed or killed and indexes that were restored or made again, a store that compared the numbers of the runs ended with wrong chunks in 18, and one that compared the checksums in none.

### Known limits

What is read is the same as in 0.7.2, and so are the limits of the reading ([docs/limits.md](docs/limits.md)). Those of what is new, and one that this upgrade showed:

- **`[index]` is for the command.** `index()` in Python checks the table and goes by its arguments, and `ragnaroq convert` reads no `ragnaroq.toml`.
- **`--state-dir` is given on every command.** It is no key of `[index]`: `status`, `search` and `serve` need it as well.
- **A running server that meets an index it cannot read** keeps the last index that it could read, and does not say so. That is so in 0.7.3 too, for an index that a later version writes: restart the server when you upgrade.

## 0.7.2 — 25 December 2026

Fixes for text of Word, PowerPoint, Excel, HTML and Markdown files that 0.7.1 still read wrongly and accepted, for files that could not be read, and for a run that is killed. A letter set in the font Symbol read as the letter, so `5 μg` read `5 mg`, and a lowered number ran into the number beside it (`log28`), with no flag on the line. The first run of 0.7.2 reads the files of those five formats again, once, and reuses every other file, PDFs included. No format changes.

### Changed

- **Text that Word or PowerPoint sets in the font Symbol is read as the sign that it shows:** `5 mg` with its `m` in Symbol reads `5 μg`, and a `×` that Word takes from Symbol by its code (`w:sym`) reads `×` and is accepted, where 0.7.1 gave `�` and a flag. The table is the one that Unicode and Adobe publish. It gives a character for 160 of the font's codes, and a test compares it with the copies that pypdf, reportlab and pdfminer carry. [docs/limits.md](docs/limits.md#other-files) says which fonts of a file are seen.
- **A sign of another font with codes of its own is marked, also where it is typed as text.** A tick of Wingdings, typed as `ü`, reads `�`: 0.7.1 read it as the letter, and accepted it. So do the signs of Symbol that the table gives no character for, which are the pieces of tall brackets, and `®`, `©` and `™`, and a sign where the file does not settle which font shows it. The line is flagged `docx.symbol` or the new `pptx.symbol`, which names the font and the code, and `encoding.unmapped`, and is not accepted.
- **A lowered number and a fraction, in Word, PowerPoint, Excel, HTML and Markdown,** are written as the file sets them. A lowered number right after a digit or right before one is written in subscript digits: `5₁₀` and `log₂8`, not `510` and `log28`. One that touches no digit stays where it is (`H2O`). A fraction right after a whole number keeps its halves raised and lowered: `2¹⁄₂`, not `21⁄2`. A raised number right after a digit is written raised before a slash too: `10⁶/s`, where 0.7.1 gave `106/s`. No flag is set: the file says which text is lowered.
- **Word, HTML, Markdown, PowerPoint and Excel files are read again once.** Their reading versions rise (`READING_VERSIONS`: `docx`, `html`, `md` and `pptx` from 3 to 4, and `xlsx` from 2 to 3), so the first run of 0.7.2 on a folder of 0.7.1 or of 0.7.0 reads them again, without OCR but for the pictures in them, and reuses every PDF, CSV, JSON and XML file. `ragnaroq index FOLDER --dry-run` says so beforehand. Each file that is read again is in `changed` of `changes.json`, and each of its chunks in `chunks_changed` ([docs/upgrading.md](docs/upgrading.md#upgrading-from-071)).
- **Files that need a person now, and files that no longer do.** A Word or PowerPoint file with text typed in Wingdings, or in another font with codes of its own that is not Symbol, goes from `ok` to `review`, so `ragnaroq index` can exit `2` on a folder where it exited `0`. A Word file whose only such symbols are of Symbol, and that the table reads, goes from `review` to `ok`.
- **A run that was killed keeps the files that it had finished.** The next run takes them over, also in a first index of the folder and for new and changed files, and reports them as `reused`: 0.7.1 read them again. A file is read again all the same when its content or a setting changed after the kill, when something in it was left unread, and with `--fresh`. A `manifest.json` that is removed by hand, with `.ragnaroq/files/` left in place, no longer makes every file be read again: `--fresh` does ([docs/architecture.md](docs/architecture.md)).
- **The package version is 0.7.2, and no format changes:** `document.json` stays `0.7.0`, and the chunks, the metadata and the manifest `0.4.2`. Only the manifest's `ragnaroq` field, the version that wrote it, becomes `0.7.2`.

### Fixed

- **A picture link that names a folder,** in an HTML or a Markdown file, made the whole file `failed`. The file is read, and the picture is flagged `image.not-found`.
- **A Word, Excel, PowerPoint or HTML file that there was no memory for** was called broken (`docx.invalid`, `xlsx.invalid`, `pptx.invalid` or `html.invalid`), so a run with a higher `--page-memory-mb` did not read it again. It says `file.memory` now, and the higher limit reads it.
- **Three kinds of PDF page raised an error where the structure of the file is found:** a heading whose name runs into its number (`ARTICLEIV FEES`), so that its file was not cut; a side of a page that holds a drawn line alone, so that the page was `page.failed`; and a heading of two lines in a margin, whose lines start a hair apart. They are read. The version of the PDF reading stays `3`, so that no folder reads every PDF again for them: a PDF that one of them stopped is read again only with `--fresh`.
- **Seven loops took the square of what they were given,** where small pieces are joined, where the columns of a CSV file are named, and where headings in a margin and page numbers in a header are found: one file made for it could hold a run for minutes. The finder of headings took 208 seconds over 32,000 lines made for it, and takes 2. What is written is the same.

### Measured

- **An upgrade.** A folder of 110 files that 0.7.1 had indexed (the 105 files of the measurement of 0.7.1, and the five of `references/signs`): the first run of 0.7.2 read its 79 Word, HTML, Markdown, PowerPoint and Excel files again and reused the 25 PDFs and the 4 CSV, JSON and XML files, in 3 seconds on 4 CPUs. `changes.json` listed the 79 files and their 972 chunks, none added and none removed. Six chunks differed, one in each of the five files of `references/signs` and one in a Word file with a `×` of Symbol, and the other 966 were the same to the byte. One Word file went from `review` to `ok`, and one deck from `ok` to `review`. No other file changed its verdict, and the run after it reads nothing and lists nothing.
- **Answer keys.** [`references/signs`](references/signs) holds five files, one of each of the five formats, with answer keys written by hand for these readings. `ragnaroq evaluate references/signs` scores all five `ok`, and none of them under the code of 0.7.0 or of 0.7.1.
- **The time of a reader.** A Word file of 20,000 paragraphs and a deck of 500 slides take the time that they took in 0.7.1, within what two runs differ by: 0.90 to 1.24 seconds against 0.89 to 1.47, and 0.40 seconds against 0.39 to 0.54.
- **A file that there was no memory for.** A Word file of 60,000 paragraphs under a limit of 100 to 150 MB says `file.memory`, and a run with 2,048 MB then reads it.

### Known limits

What is still read wrongly in these files, and accepted ([docs/limits.md](docs/limits.md#other-files)), and what else is left:

- **Excel and HTML are not read by the font:** a cell in Wingdings that holds `ü` reads `ü`, and `<font face="Symbol">m</font>` reads `m`.
- **On a slide only the font that a run names for itself counts:** a letter that is in Symbol by its shape, the layout or the master reads as the letter. In Word the fonts of a table's style are not read.
- **`®`, `©` and `™` of Symbol** are flagged and not read.
- **The page of a PDF** still reads a lowered digit, the halves of a fraction and a power before a slash in place: `510`, `21⁄2`, and `106/s`.
- **The hyphen that never breaks, typed as a character** (U+2011) and not as Word's `w:noBreakHyphen`, is kept as it is, and the finder of periods does not know it, as in 0.7.1.
- **The pass over a whole PDF** that finds its headers and footers, its headings and its structure has no time limit, and one slow loop is left in it, for a header whose thousands of numbers all count the pages.
- **After a kill,** a file whose name tells another format than its content, such as a workbook named `.docx`, is read again.
- **A workbook under a very low memory limit** can end as `file.crashed` when its reader dies, and a higher limit does not read it again: `--fresh` does.

## 0.7.1 — 25 December 2026

Fixes for text of Word, PowerPoint, Excel, HTML and Markdown files that 0.7.0 read wrongly and accepted. A raised number, such as a footnote mark, ran into the number before it (`5,0001`), and Word's hyphen that never breaks was left out (`FY 202425`), with no flag on the line. The first run of 0.7.1 reads the files of those five formats again, once, and reuses every other file, PDFs included. No format changes.

### Changed

- **A raised number in Word, PowerPoint, Excel, HTML and Markdown,** right after a word or a number, is written in superscript digits, as in a PDF since 0.7.0: `5,000¹` and `10⁶`, not `5,0001` and `106`. Dates, amounts, references and a keyword search take it as they take a raised digit of a PDF, so a price written as `$5<sup>99</sup>` is 5.99 and no longer 599. No flag is set: the file says which text is raised, and nothing is guessed. Other raised text stays as the file has it, such as the letters of `2024a` and `21st`, a number in brackets and a number after a blank.
- **Word, HTML, Markdown, PowerPoint and Excel files are read again once.** Their reading versions rise (`READING_VERSIONS`: `docx`, `html`, `md` and `pptx` from 2 to 3, and `xlsx` from 1 to 2), so the first run of 0.7.1 on a folder of 0.7.0 reads them again, without OCR but for the pictures in them, and reuses every PDF, CSV, JSON and XML file. `ragnaroq index FOLDER --dry-run` says so beforehand. Each file that is read again is in `changed` of `changes.json`, and its chunks are in `chunks_changed`, though few of them differ. [docs/upgrading.md](docs/upgrading.md#upgrading-from-070) says what to do in a vector database.
- **A Word file with a symbol of a symbol font goes from `ok` to `review`:** the line with the symbol is no longer accepted (see Fixed), so `ragnaroq index` can exit `2` on a folder where it exited `0`.
- **Excel is loaded with the formatting of its texts,** which says what is raised. Each such text is checked against the text as it was always read, so only raised digits can differ. Reading a sheet takes about as long as it did (see Measured).
- **The package version is 0.7.1, and no format changes:** `document.json` stays `0.7.0`, and the chunks, the metadata and the manifest `0.4.2`. Only the manifest's `ragnaroq` field, the version that wrote it, becomes `0.7.1`.

### Fixed

- **Word's hyphen that never breaks** (`w:noBreakHyphen`) was left out, so `FY 2024‑25 rate` read `FY 202425 rate`, accepted. It is read as a plain hyphen, `FY 2024-25 rate`, which every finder of dates, periods and references knows.
- **Word's tab to a fixed place** (`w:ptab`) was left out too, and ran the words on its two sides together: `Total 2024` and `5,000` read `Total 20245,000`. It parts them as a tab does, `Total 2024 5,000`.
- **A symbol that Word takes from a font by its code** (`w:sym`) was left out as well, so `5×6 boxes` read `56 boxes`, accepted. It is read where its code is a character of Unicode. A symbol of a font with codes of its own, such as Symbol or Wingdings, is written as `�`, and its line carries the new flag `docx.symbol`, which names the font and the code, and `encoding.unmapped`, and is not accepted.
- **An answer of the public chunking set** ended in a footnote mark that had run into the word, `Mexico.1`. It ends in `Mexico.¹` now, as the page has it ([references/chunking/README.md](references/chunking/README.md)).

### Measured

- **An upgrade.** A folder of 105 files that 0.7.0 had indexed (the demo folder, the names tuning folder, 40 files like those of the speed set, and five made with a raised number, the hyphen and symbols in them): the first run of 0.7.1 read its 74 Word, HTML, Markdown, PowerPoint and Excel files again and reused the 25 PDFs and the 4 CSV, JSON and XML files, in 3 seconds on 4 CPUs. `changes.json` listed the 74 files and their 966 chunks, none added and none removed. Five chunks differed, one in each of the five files made for it, and the other 961 were the same to the byte. The index is the one that a new run of 0.7.1 gives, to the byte but for `changes.json` and the time (`created_at`) in each `document.json`, and the run after it reads nothing and lists nothing.
- **The time of a sheet.** Sheets of 25,000 and of 100,000 cells, with plain text and with formatted text in every cell, took between 0.90 and 1.13 times what 0.7.0 took for them (1 to 11 seconds, each the best of three readings). When the change was made, a sheet with formatted text in every cell had taken up to a fifth longer.

### Known limits

What is still read wrongly in these files, and accepted ([docs/limits.md](docs/limits.md#other-files)):

- **A letter in a symbol font.** A letter that is typed as text and then set in a font such as Symbol is read as the letter, in Word and in PowerPoint: an `m` in Symbol shows as `μ` and reads `m`, so `5 μg` reads `5 mg`. Only a symbol that Word takes by its code (`w:sym`) is seen.
- **No table from the codes of Symbol or Wingdings to Unicode is here,** so a `w:sym` of such a font is flagged and not read.
- **Lowered digits and fractions.** A lowered digit is read in place (`H2O`), and so are the halves of a fraction: 2½ set with a raised 1 and a lowered 2 reads `21⁄2`.
- **The hyphen that never breaks, typed as a character** (U+2011) and not as Word's `w:noBreakHyphen`, is kept as it is, and the finder of periods does not know it: `FY 2024‑25` typed so gives no period.

## 0.7.0 — 24 December 2026

The text of a PDF now comes out nearly always in the order in which a person reads it, and without what only the layout added. Columns, sidebars and blocks that stand side by side are read one after the other. Running headers, footers and page numbers, hyphens at the ends of lines and the marks of footnotes no longer stand in the middle of a chunk's text. Tables are found without ruled lines and over several pages, headings by how they look and where they stand, and what was typed into a form is read. The first run of 0.7.0 on a folder of any older release reads every file again, once, and most chunks of PDFs change (`docs/upgrading.md`).

### Added

- **Columns and sidebars.** A page is divided at its blank upright bands where running text stands on both sides, and each part is read by itself: 0.6.2 read straight across, and accepted the mixed lines. A note in the margin or a sidebar is a text of its own, and a heading in the margin is read before its text. Blocks of short lines, such as addresses, places to sign, lists and price tables, are read one after the other when something shows that their lines are no rows. A contents list, a label and its value, the number of an item, and a table of two columns such as a fault and its remedy are still read across. Where Tesseract finds the parts of a line in blocks side by side, the line is flagged `layout.merged-columns`.
- **Tables without ruled lines,** from three rows and three columns on, found by the white space between their columns. They say so (`borderless` in `document.json`, the rule `table.borderless`) and are flagged like every PDF table.
- **Tables over several pages** are one table in the chunks, with one header row and one summary, when the next part repeats the header or the end of the page cut the rows. `document.json` keeps the parts, and `continues` names the first.
- **Values typed into PDF forms.** The value of each field is a line of its own (`source` `pdf-form`) after its label, and in a table in its cell; a box to tick is `☑` or `☐`, beside its answer. Signatures, passwords and hidden fields are not read. `pdf.form-fields` now counts, on each page, only the values that were not read, and new rules mark what a person should look at: `form.xfa`, `form.inside-line`, `form.empty-on-scan`, and `form.shown-otherwise` where the page shows another text than the field holds.
- **`--keep-furniture`** for `index`, `convert` and `evaluate` (`Config.drop_furniture`) keeps running headers, footers and page numbers in the text.
- **A wrong text layer that nothing checked.** With no OCR engine, or with `--trust-native`, a page whose letters make no words, as from a font with a wrong character map, is flagged `native.text-implausible`. It goes by which letters stand side by side in the words of 34 languages, by marks inside words, by accents, and by words that are one character repeated, so it needs no dictionary.
- **What a PDF says about itself:** title, author, subject, dates, language and producer, in `source.properties` of `document.json`. Nothing uses them yet.
- **Which data Tesseract read with.** `engine.components` holds the hash of each language file, and so does the reading key: other data, such as `tessdata_best`, reads the files again.
- **`ragnaroq evaluate --layout SET`** scores the order of the lines, the headings, false tables and left-out headers against labelled pages, with a set of 77 pages in `references/layout/`, 52 of them held out ([docs/evaluating.md](docs/evaluating.md#evaluating-the-layout)).

### Changed

- **Running headers, footers and page numbers of PDFs are left out** of the chunks, `document.md` and the metadata. They stay in `document.json`, with the reason in `excluded`, and the document says how many there are (`pdf.headers-footers`). A line of the text that is left out is worse than a header that stays, so what might be the first row of a table, a title or a sentence is kept, and so is a line that says something new. What only a header or a footer says stays once.
- **A word divided at the end of a line is whole** in the chunks and in `document.md`, with the rule `chunk.joined-word` where its hyphen went. How the document writes the word elsewhere decides about the hyphen.
- **A paragraph that goes on over the end of a page is one paragraph,** and its chunk cites both pages.
- **Headings.** 0.6.2 took larger or bold type for a heading. Now a line must also stand like one: lines that go on from each other are one heading; a sentence in bold, a label, a quotation in large type, a date, a signature, the line that names the author and the entries of a contents list are none; and capitals, italic type or a number in front make a heading when the line stands alone. The names of sections, the title and the choice of a chunking strategy follow from it. `Line.bold` now means that every word is bold, and `Line.italic` is new.
- **Footnote marks.** A small raised digit after a word or a number is written as a superscript digit, `2024⁴` instead of `20244`. The page says how many it has (`text.superscript`), and dates, references, the two-reader comparison and a keyword search take it for no part of the number. Two raised digits after a price below 1,000 are its cents: `$5⁹⁹` is 5.99, and was 599.
- **A scan with a little real text,** such as a stamp or an e-filing header, was read by that text alone. When OCR finds much more, the page is now read as a scan, and says so (`native.partial-text-layer`).
- **Every file is read again once.** The versions of the PDF reading (3), of the chunking rules (4) and of all four trust rules (0.7) rise. The check of dates changed for text of every format, so files that are not PDFs are read again too, without OCR but for their pictures.
- **The stamps.** `document.json` is versioned `0.7.0`; an older one still loads. The chunks, the metadata and the manifest keep their form and their stamp, `0.4.2`.
- **The names model is asked less.** When a file is read again, because of a new release or another option, its answer is kept, and the model is asked only if it would now read other text.
- **An interrupted run goes on where it stopped,** also when it is the first after an upgrade or with another option. 0.6.2 read again every file whose key had changed.
- **`ragnaroq evaluate`** no longer uses the readings that an older release stored, and does not score a line that is left out as a header.

### Fixed

- **The last pages of a long PDF could be lost.** What was found on a page stayed in memory until the whole PDF was read, some 10 MB for a page full of text. After some 190 such pages the process that reads them had filled its `--page-memory-mb` (2,048 MB by default), and every page after that failed, in the next run too: as `page.failed`, which says that the page is broken, or as `budget.page-memory`. The memory of a page is now given back once it is read, and a PDF of 260 pages that lost its last 74 is read whole.
- **Dates with a footnote mark.** `31⁴ May 2020` was flagged as a date with a wrong ending (`date.ordinal-suffix`), and `2 May 2520⁴` was not flagged at all.
- **A search for `2024`** did not find `2024⁴`, in any format, because the mark was a part of the word.
- **A page that is both turned and cropped,** with uneven margins, was cut at the wrong edges: text that it shows was left out.
- **A run that was killed** (by hand, or by the system when memory ran out) could leave a worker process running for good. A damaged PDF, such as one with an object that refers to itself, can put a worker in an endless loop, and only the run's time limit ended it. A worker now ends with its run, also in the middle of a page. In a single long step, such as a search through a very long line, it may go on computing for up to a minute past its time limit. On Windows nothing changes.
- **Files with a long run of spaces.** The date rules tried every way to split a run of white space after a short number (`Item 1`), a misread day (`lst`) or a month, which takes the square of the run's length: 10,000 spaces took 8 seconds, and some 40,000 made the file fail at the default `--file-timeout` of 120 seconds. The time is now in proportion to the length of the line, and the rules find the same dates.
- **A long paragraph full of amounts.** To find the amounts of money in a text, the rest of the text was copied for each of them, which takes the square of its length: a paragraph of 1.6 million characters with 60,000 amounts took 8 seconds, and now takes less than one. The amounts found are the same.
- **A damaged PDF that ended in a traceback.** On a damaged file pypdf can raise more than its own errors, for example when the `/Encrypt` entry names an object that only refers to itself. `ragnaroq convert` then ended in a traceback, `convert()` raised an `AttributeError`, and `index` said `AttributeError while reading the file.` Such a PDF now fails as any other that cannot be parsed: `convert()` raises a `ConversionError`, the command says `The PDF could not be parsed.` in one line, and an index lists the file as failed with that message. A PDF that is damaged only in its form is read, and flagged (`pdf.form-fields`).
- **A PDF that ran out of memory while pypdf opened it** was called damaged, and was not tried again, where pypdf wraps the `MemoryError` in an error of its own, as its newer versions do. It now fails by the rule `reader.killed`, as other files that run out of memory do, and the next run reads it once more.
- **A damaged PDF that pypdf reads and pdfplumber cannot open** ended in a traceback too, for example one whose crop box has a single number. By default it was the traceback of the process that reads the pages, and a line that said only how that process had ended; with `--no-isolation` it was the command's own, and `convert()` raised pdfplumber's error. Both modes now say in one line what is wrong with the file, as in `The PDF could not be opened (IndexError: list index out of range).`: `convert()` raises it as a `ConversionError`, and an index lists the file as failed with that message.
- **A PDF that ran out of memory while pdfplumber opened it** was called damaged as well, also when it had reached `--page-memory-mb`, and was not tried again. It now fails by a rule of its own, `budget.open-memory`, or by `reader.not-started` where the system had no process or open file left; with `--no-isolation` it fails by `reader.killed`, as other files that run out of memory do. The next run reads it again.
- **A page that ran out of memory while it was read or drawn** was often called broken (`page.failed`), because the libraries say so in errors of their own, or it ended the process that read it (`page.crashed`). It was then not tried again, and the page after it could fail as well, as the memory stayed full. Such a page is now flagged `budget.page-memory`, or `reader.not-started` where the system had no process or open file left; with `--no-isolation` it is flagged `reader.killed`. The next run tries it again, and a new process reads the pages after it.
- **`ragnaroq reference make` on a damaged PDF** ended in a traceback. It now says in one line that the file could not be parsed, or which page could not be read and why. `--pages` makes a reference without that page.
- **A PDF whose `/Names` is `null`,** or names an object that does not exist, was refused whole, though other programs open it. The PDF standard takes such an entry for one that is not there (ISO 32000-1, 7.3.9 and 7.3.10), and so does RAGnaroq now. Nor does it flag a document any more for an `/OpenAction`, `/AA` or `/JavaScript` (`pdf.active-content`), or an `/EmbeddedFiles` (`pdf.embedded-files`), that is `null` or names no object. A `/Names` of a wrong type, such as a number, is damage, and that PDF is still refused.

### Measured

On 26 labelled pages that nobody who wrote a rule had seen, read from the text layer and scored once (`references/results/2026-12-layout-after.md`):

| | Goal | 0.6.2 | 0.7.0 |
| --- | --- | --- | --- |
| Pairs of neighbouring lines in order | 98% | 22.5% | 95.3% |
| Headings found | 95% | 41.9% | 82.7% |
| Lines called headings that are headings | 95% | 51.0% | 81.4% |
| Tables seen on pages that have none | 0 | 0 | 0 |

- **Three goals are missed,** that of the order by a little, those of the headings by much. It was the second try: on another 26 pages the first rules had put 83.2% in order, so more were made. A review of these found 15 faults. They are mended, and the pages were not scored again.
- **Real documents.** Of the 794 pages of 80 public PDFs, nearly all of them contracts, 721 have the lines that 0.6.2 read. 52 differ only in how footnote marks are written, and 21 hold the same letters in other lines or in another order, nearly all of them at places to sign and at addresses. 1,102 lines are left out of the text: 528 page numbers, 415 footers and 159 headers.
- **Verdicts.** On the two public sets of scans, the IRS forms and the code table, every line that is still scored has the verdict it had, and no accepted line is wrong on a number, date or negation. 26 page numbers, headers and footers are no longer scored.
- **Names.** On the 48 documents of the tuning set, `--semantic` gives 7 of 23 issuers and 29 of 45 parties, none wrong. 0.6.2 gave 7 and 30: the model now reads two contracts without their footers and with one place to sign after the other, and answers a little otherwise.
- **Time.** `convert` takes as long as 0.6.2's: 57 to 60 s for a PDF of 60 pages with a text layer (0.6.2: 62 to 63 s), and 18 to 24 s for a scan of 20 pages (17 to 20 s).
- **An upgrade.** On a folder of 120 files, an upgrade of 0.6.2's index gives the index that a new run gives, to the byte but for `changes.json` and the time (`created_at`) in each `document.json`, and the run after it lists nothing. `--jobs 1` gives what `--jobs 4` gives.

Search finds as much by keyword as in 0.6.2, and a little less by vector. These are the answers among the first 1, 3 and 10 chunks, of the 77 questions in the tuning half of the paraphrase set (`references/retrieval/`), which are worded unlike their answers:

| | 0.6.2 | 0.7.0 | 0.7.0 with `--keep-furniture` |
| --- | --- | --- | --- |
| Keyword | 29, 36, 44 | 29, 37, 44 | 29, 37, 44 |
| Vector | 37, 51, 63 | 33, 52, 61 | 32, 53, 62 |
| Hybrid | 32, 44, 60 | 31, 44, 58 | 32, 45, 59 |

By vector 16 answers rose and 18 fell. Five lost the first place, four of them in contracts whose footer names a company: 0.6.2 had the footer in the chunk, or took it for the title of the contract. The 61 questions about generated documents find what they found.

## 0.6.2 — 23 December 2026

The speed release: the same output, read several times faster. `ragnaroq index` and `ragnaroq convert` read up to four pages or files at once, and a keyword search reads an index on disk instead of every chunk. A page with a text layer no longer fails for being too large to draw, and a page or an OCR that ran out of time is tried again by the next run. A run now ends with a summary of what it did; `--dry-run` says what a run would do, and `ragnaroq status` how the last one left a folder. No format, chunking rule or trust rule changed: with the same options, OCR engines and libraries, the first run of 0.6.2 on a 0.6.1 index reads again only the files with a page, or the OCR of a page or an image, that failed before, and lists nothing else in `changes.json`.

### Added

- **`--jobs N`** for `convert`, `index` and `evaluate` (`Config.jobs`): how many pages of a PDF, and files of a folder, are read at once. The default is one for each processor the process may use and each 512 MB of memory the machine or container has, up to 4. The output does not depend on it, as long as nothing reaches a time limit, so it is in no key and no hash. Each page or file being read may use up to `--page-memory-mb`; `--jobs 1` reads one page at a time, as 0.6.1 did. EasyOCR, the third reader and the image describer compute on every processor, so they still take one page, line or picture at a time, and no other OCR runs beside them. Where the system has no room for so many processes, or for the memory they need, the run goes on with fewer and says so; under a small limit on open files or on the memory of a process it starts fewer. An OCR engine, third reader or describer of your own is called as before, one page after another, until its class says that it can do more: `parallel = True`, as Tesseract's now does, for several calls at once, or `parallel = False` for calls from any thread, one at a time.
- **What a run did.** `ragnaroq index` ends with a few lines on stderr: how many files it read, cut again, reused and skipped, by reason, and in how many seconds; how many failed or need review; and how many PDF pages no second reader has read. The line of a file that failed ends with its error. `--verbose` also says of each file what was done with it, why, and how long that took, and `--quiet` names only the files that failed. The JSON line on stdout is as it was.
- **`ragnaroq index FOLDER --dry-run`** says which files a run would read, or only cut again, and why. It writes nothing, runs no OCR and fetches no model; it loads EasyOCR's where that is installed, to see whether the run could use it.
- **`ragnaroq status FOLDER`** says how the last run left a folder: its files and its chunks by status, every file that failed or needs review with the reason, when it was indexed and by which version, and what the keyword index and each vector index cover. `--json` prints the same as one object.
- **The keyword index.** `ragnaroq index` writes `.ragnaroq/index/keyword.sqlite`, and `ragnaroq search` and `ragnaroq serve` read from it what the words and filters of a search need, where 0.6.1 read every chunk and counted every word first. The hits, their order and their scores are the same to the bit. It is used only for the `chunks.jsonl` it was made from, and only when its checksum is right; where it is missing, out of date or damaged, the folder is searched from memory, as before.
- **`--ocr-timeout SECONDS`** for `convert` and `index` (`Config.ocr_timeout_seconds`): the time Tesseract may take for one page or image, 120 by default, as before. It is in no key: a longer one reads again only the files that reached the old one.

### Changed

- **What was left unread is tried again.** A PDF page that reached its time or memory limit, or whose OCR ran out of time or failed, stayed unread until the file or a setting changed, and so did an image of another file. The next run now reads such a file once more, then leaves it as it is until its content, a setting or the limit changes. So it does with a PDF that took too long to open, and with what the system killed or had no process, open file or memory for: that has rules of its own (`reader.killed`, `reader.not-started`, `ocr.no-room`) and is no longer called a crash. A try that has less of some page or image than the last one is not kept, and a run with a shorter limit makes none. The run names the pages and the option that can help. A file's entry in `manifest.json` records it in `attempts`, as for a file that ran out of time, and in two keys that are there only when they say something, `retry` and `ocr_limit`.
- **Each format has a reading key of its own.** A file's reading key held every setting, so an option that concerns only PDFs had every file of the folder read again. It now holds only what the reading of its format uses: the version of the reader, the settings that can change its output, the versions of the trust rules for that kind of file (`RULE_VERSIONS`), and, where the format can hold pictures, the OCR engines. A 0.6.1 key that still holds is replaced without reading the file.
- **`changes.json` also lists a file that was read again under the same key** and whose chunks now say something else, as when a page that ran out of time could be read.
- **Tesseract runs on one thread,** whatever `OMP_THREAD_LIMIT` says. Its threads wait for each other more than they work: with one, the text of a page is the same to the byte and as soon there, and the other processors are free for other pages. It gets the page as raw pixels instead of a PNG, in grey when the page has no colour, which gives the same text to the byte (`references/results/2026-12-faster-reading.md`).
- **The package version is 0.6.2, and the format stamps stay `0.4.2`,** the manifest's included, because documents, chunks and metadata have the same form. Only a manifest entry gains two keys, and only where something was left unread: every other entry is written as 0.6.1 wrote it. A manifest with another stamp would have listed every chunk of the folder in `chunks_changed` once, for nothing. 0.6.1 cannot read a manifest that holds one of the two keys (docs/upgrading.md, "Going back").
- **docs/limits.md lists the limits that an audit of 0.6.1 found:** columns read straight across, headers and footers in the text, tables without ruled lines, turned and stamped scans, forms, titles, renamed files and the rest, each with what happens today.
- **`--trust-native` is described as what it does.** It accepts only a clean text-layer line that no OCR has read. The README, the help and two pages said that it leaves out the cross-check; an engine that is installed still checks every page, so the option saves no time. `--ocr none` leaves the check out.

### Fixed

- **Very large pages.** A page of more than 16 million pixels at the resolution in use (A3 at 300 dots per inch, A0 at 200) failed whole, even with a perfect text layer. It is now drawn at the highest resolution that fits and flagged `render.reduced`. Where even 100 dots per inch is too much, it is not drawn: a page with a text layer keeps it, flagged `render.too-large` and confirmed by no OCR, and a scan still counts as a failed page, by that rule.
- **Why a page failed.** The message of `page.failed` gave only the type of the error (`ValueError while reading`); it now says what went wrong. A scanned page that OCR did not read has rules of its own: `ocr.timeout` when it ran out of time, and `ocr.reader-failed`, as on a page with a text layer, when Tesseract failed for another reason.
- **A folder that cannot be opened** was named by the last part of its path (`secret` for `a/b/secret`), so two of one name could not be told apart. It is now named by its whole path.
- **Ctrl-C** while the process that reads a file was starting left that process running.
- **A process that can hardly open any more files** took its reader libraries, and what it had stored, for missing. It read every file again, failed on each, and took their chunks out of the index. A file or folder that it could not open for the same reason was skipped as `unreadable`, with the same end. Such a run now stops with an error and leaves the index as it was.
- **A limit on memory** (`ulimit -v`) under 1 GB stopped the second run of any folder, because reading the manifest set aside that much.
- **No process, thread or memory left.** A run could then wait for ever, and an image that it had no memory to open was called broken. The run now goes on with fewer jobs. What even one job has no room for, the third reader included, is flagged `ocr.no-room`, or fails, and is tried again by the next run. Where Linux ends a process because memory ran out, it now ends a reader or Tesseract before the run itself.
- **A stdout or stderr that nobody reads.** A reader that stops early, as `head` does, changed the exit code of a command to 120 or ended it in a traceback; where it was the one of stderr, `search` printed no hits and `--embed` stopped. No command minds now. Without a stderr (`2>&-`), its lines no longer go to stdout.
- **A damaged `metadata.json`** no longer stops a keyword search that has a keyword index to read.

### Measured

On 4 CPUs without a GPU, with Tesseract as the only OCR engine, each command in a process of its own with nothing else running (`references/results/2026-12-faster-reading.md`). The range is over every run of both versions:

| Command | 0.6.1 (s) | 0.6.2 (s) | Times as fast |
| --- | --- | --- | --- |
| `convert`, a PDF of 60 pages with a text layer | 221 to 272 | 58 to 66 | 3.3 to 4.7 |
| `convert`, a scan of 20 pages | 80 to 106 | 20 to 22 | 3.7 to 5.3 |
| `index`, 200 Word, Excel, HTML and Markdown files | 31 to 42 | 11 to 12 | 2.6 to 3.8 |
| `search` by keyword, 50,000 chunks | 6.0 to 7.6 | 0.7 to 0.8 | 7.8 to 10.8 |

- **With EasyOCR as well,** a scan of 4 pages takes 86 to 110 s, where 0.6.1 took 117 to 129: only Tesseract gains from several pages at once.
- **Memory.** A keyword search over the 50,000 chunks takes 75 MiB, where 0.6.1 took 923. Reading takes more: over eight scans of six A4 pages, 1,229 MiB in all processes with four jobs, 748 with two and 364 with one, where 0.6.1 took 457.
- **The same output.** A new index of 120 files is the same to the byte as 0.6.1's, but for the new `index/keyword.sqlite`. An upgrade of 0.6.1's own index of them reads nothing again and lists nothing in `changes.json`, and so does the run after it. `--jobs 1` gives what `--jobs 4` gives. Of 54 more PDFs, 50 are the same, and the other four are the ones with a page that was too large for 0.6.1.
- **The optional models** (EasyOCR, the third reader, the names model, the image describer and the embedding model) were each run once with 0.6.1's code, with newer packages, to see how long they take on 4 CPUs (`references/results/2026-12-model-stages.md`): on their tuning sets, and the describer, which has none, on 12 drawn pictures, without a score. Every score published for these sets came out the same. The third reader now has scores on the two public ones: it settled 583 of the 1,255 lines of the IRS scans that went to a person, 4 of them wrong and none on a number, date or negation, and 160 of the 322 of the code table, all rightly.

## 0.6.1 — 10 December 2026

Four fixes. A Markdown chunk cites the lines it runs over as one range, `lines 1–7`, where 0.6.0 gave `lines 1–1–lines 7–7`; a query that is not UTF-8 text is an error in one line instead of a traceback; search from Python keeps its embedding model when a folder has no vector index; and a release is tested as CI tests a change. The chunking rules are version 3, so the first run of 0.6.1 on a 0.6.0 index cuts every file again from its stored `document.json` and reads none again. `changes.json` lists every chunk under the id it had, but only the chunks of Markdown files differ.

### Fixed

- **Markdown cites.** A chunk of a Markdown file cites the lines it runs over as one range, from the first line of its first block to the last line of its last (`notes.md, lines 1–7`), and a single line as `line 5`, as a PDF chunk cites `p. 1` or `pp. 2–3`. 0.6.0 joined the ranges of its first and last blocks (`lines 1–1–lines 7–7`) and gave one line as `lines 5–5`. The same holds for a chunk's `parent_cite`, the cites in a Markdown file's `metadata.json`, the cite of each line that the MCP server's `get_document` returns, the summary chunk of a Markdown table, whose text names the table's range of lines, and the label that starts each chunk of a Markdown file cut with `records`. The frozen 0.3 chunker that `evaluate --chunking` compares with cites as it did.
- **A query that is not UTF-8 text.** Python keeps a byte of a command line that is not UTF-8 (a Latin-1 `é` in a UTF-8 terminal) as a lone surrogate, which the embedding model's tokenizer refused with a `TypeError` and a traceback, from vector and hybrid search and from `auto` where a vector index was there; keyword search split the word around it. Every retriever now refuses such a query, in one line, before a model sees it ("the query is not UTF-8 text: character 2 is an undecodable byte"), and `ragnaroq search` exits `1`.
- **The kept embedding model.** `search()` from Python, given no `embedder`, keeps the default model for the next search, but dropped it when a folder had no vector index, though the model had not run; the next search of a folder with one loaded the model again. Only a model that fails is dropped now.
- **The release workflow** installed only `.[test]`, so the server's tests, the vector index's and the real OCR test were skipped before an upload. Its build job now runs every command of the CI test job: Tesseract with its English and Hindi data, `pip install -e ".[test,serve]" numpy`, `ruff check .` and `python -m pytest -q`, and a test keeps the two in step.

### Changed

- **`CHUNKING_VERSION` is `3`.** It is part of every file's chunking key, so the first run of 0.6.1 on a 0.6.0, 0.6.0.post1 or 0.4.2 index cuts every file again from its stored `document.json`, reads none again, and makes its `metadata.json` and the plan again. Every file is in `changed` and every chunk in `chunks_changed`, under the id it had; none is added or removed. Only the chunks of Markdown files differ, most of them only in `cite` and `parent_cite`: on the 48 sample documents of the README's Quick start, 5 of the 911 chunks listed, in a run of 3 seconds. The summary chunk of a Markdown table, and the chunks of a Markdown file cut with `records`, change their `text` and `embedding_text` too, and want embedding again. docs/upgrading.md and the payload-only lines of docs/vector-databases.md say what to do in a vector database.
- **The package version is 0.6.1, and the format stamps stay `0.4.2`:** no format changed. Only the manifest's `ragnaroq` field, the version that wrote it, becomes `0.6.1`.
- **A test runs the README's Quick start as it is written,** on a copy of the 48 sample documents with no OCR engine installed, and checks the summary, the lines and the search results the README shows.

## 0.6.0.post1 — 8 December 2026

The page on PyPI, and nothing else: the code is that of 0.6.0, file for file. PyPI shows each version with the README it was uploaded with, so the new guide reaches it only with a new version.

### Changed

- **The README is a guide for a first-time user:** what RAGnaroq does, a quick start, the common tasks, how to read the output and what to do when something goes wrong. The reference it held moved into `docs/`, and its links are absolute, so they work on PyPI as well as on GitHub.
- **The package's metadata:** the summary follows the README's opening; the links add the documentation, the issues and this changelog to the repository and the roadmap; and the package has keywords and classifiers.
- **A 0.6.0 index is used as it is:** no file is read again, no chunk is cut again and no text is embedded again. Only the manifest's `ragnaroq` field, the version that wrote it, becomes `0.6.0.post1`.

## 0.6.0 — 8 December 2026

Search, embeddings and a local MCP server. `ragnaroq search` finds the chunks of an indexed folder by keyword with the core install; `ragnaroq index --embed` keeps a vector index of them beside the chunks, made by a pinned local model on a CPU; and `ragnaroq serve` serves the folder, read-only, to an MCP host on the same machine. Every text a search or the server returns carries its `cite`, its `status` and its ids, so an answer can be traced to its lines. Where a folder has a vector index, search fuses the keyword ranking with the vectors' (hybrid), which ranked above keyword search alone on a held-out question set scored once. Reading, chunking and the formats are unchanged: the first run of 0.6.0 on a 0.4.2 index reads no file and lists no chunk in `changes.json`. Serving from another machine comes next, as 0.6.x; the review UI, 0.5, is still to come.

### Added

- **`ragnaroq search FOLDER QUERY`** ranks the chunks of an indexed folder and prints each hit as its rank, `cite` and `status`, and the first 300 characters of its text; `--json` prints the whole result, each hit with its whole text, `id`, `path`, `heading_path`, `parent_id`, `kind`, `score` and its rank in each ranking. `--k` takes 1 to 50 hits (10 by default). A query longer than 2,000 characters is cut, with a note. From Python, `from ragnaroq import search`; `ragnaroq.serve.ServedFolder` loads a folder once for many searches, and `ragnaroq.serve.LocalEmbedder` keeps an embedding model loaded for them.
- **Filters**, as `--filter KEY=VALUE`, repeated for any of a key's values, and as the server's search arguments: `status` (accepted, flagged, blocked or all; accepted and flagged by default, so blocked text only when asked for), `path` (an exact path, a folder prefix ending in `/`, or a glob), `file_type`, `kind`, `issuer`, `parties`, `references` and `terms` (each matching any of the values given, whole; references and terms without regard to case), and `date_from` and `date_to` (YYYY-MM-DD), which keep the chunks whose dates overlap the range. A search ranks only the chunks the filters let through.
- **Keyword search (BM25) with the core install,** over each chunk's `embedding_text`, the one BM25 that `evaluate --chunking` uses. A search ranks the chunks that hold a word of the query.
- **`ragnaroq index FOLDER --embed`** runs the index as before, then brings the vector index in `.ragnaroq/index/<key>/` up to date: `vectors.f32`, `rows.jsonl` and `index.json`, one row for each chunk. Only the texts the last index has no vector for are embedded, so a chunk whose id changed and whose `embedding_text` did not keeps its vector, and a folder already up to date embeds nothing. It prints what it embedded, reused and dropped, and the seconds. The index is written whole beside the old one and swapped in at once, so a reader never finds a mix of two, and a killed run leaves the last index (where the file system cannot swap two folders, a run killed while it moves the files leaves none, and the next run embeds every text again). It never changes the chunks, the manifest or `changes.json`.
- **Embedding models, pinned and offline** (`ragnaroq[embed]`: torch, transformers and numpy). The default is `bge-small-en-v1.5` (English, 134 MB); `--embed-model multilingual-e5-small` (493 MB) is the choice for text not in English, and `qwen3-embedding-0.6b` is kept as a reference. Each is pinned to a revision, every file is checked against its SHA-256 before it is loaded, no code from the model's repository is run, and the files come from `--embed-models DIR` or the Hugging Face cache; `--embed-download` fetches the missing ones, and without it a missing file stops the run with a message that names the flag. Each model keeps a vector index of its own, so the vectors of two models never mix. `--embed-model` is on `index`, `search`, `serve` and `evaluate`.
- **Hybrid search.** Where the folder has a vector index of the model, search ranks the chunks by keyword and by the cosine of their vectors with the query's, and fuses the two rankings by reciprocal rank fusion at k = 20. `--retriever` chooses: `auto` (the default: hybrid where the index is there and the model runs, otherwise BM25, with a note that says why), `bm25`, `vector` or `hybrid`. A chunk the index does not cover yet ranks by keyword only, and the result says how many the vectors ranked.
- **`ragnaroq serve FOLDER`** (`ragnaroq[serve]`, the `mcp` SDK) serves an indexed folder over stdio to an MCP host on the same machine, with four read-only tools: `search` (with the filters above), `list_documents` (each document's path, title, kind, issuer, parties, dates and chunk counts by status), `get_document` (a document line by line, a page at a time, each line with its id, `cite` and `status`) and `get_chunk` (a chunk whole, with the other chunks of its section or its neighbours). The tools' descriptions tell the model that flagged text did not pass the trust rules and that an answer cites the `cite` of its text. The server writes nothing, serves a new index as soon as `ragnaroq index` has written one whole, loads the model once, on the first search that needs it, and never downloads one: where the model's files are missing, a search runs BM25 and its note, also written once on stderr, gives the `ragnaroq index` command that fetches them.
- **`ragnaroq evaluate FOLDER --chunking QUESTIONS`** takes `--retriever bm25`, `--retriever vector` and `--retriever hybrid` (repeatable), with `--embed-model`, and reports each retriever's top 1, 3 and 10 and MRR.
- **A paraphrase retrieval set** in `references/retrieval/`: 155 questions about the 48 documents of the names tuning set, each worded unlike its answer, the case where keyword search is weakest, split at random into a tuning half and a held-out half before any retriever ran on them.
- **Two extras:** `ragnaroq[serve]` (`mcp>=2.3,<3`) and `ragnaroq[embed]`. The core install imports neither.

### Changed

- **The package version is 0.6.0, and the format stamps stay `0.4.2`: the `document.json` schema, the chunk format, the metadata format and the manifest.** A format's stamp changes only when the format does. None changed in 0.6.0, so a 0.4.2 index is used as it is: the first run of 0.6.0 reads no file, cuts no chunk and lists no file and no chunk in `changes.json`. Only the manifest's `ragnaroq` field, the version that wrote it, becomes `0.6.0`, and a document read again records 0.6.0 as its engine's version. The vector index has its own stamp, `index_version` `1`. README has an "Upgrading from 0.4.2" section (now in docs/upgrading.md).
- **BM25 ranks the documents that hold a word of the query, through a list of the documents each word is in** (`BM25.top`), with the same scores to the bit; `evaluate --chunking` ranks every chunk as before (`BM25.rank`), and the generated set's numbers do not move.
- **CI installs `.[test,serve]` and numpy,** so the server's tests, its round trip over stdio among them, and the vector index's tests with a stand-in model run there. The tests with a real embedding model run only where its files are.

### Measured

Retrieval was measured on the paraphrase retrieval set (`references/retrieval/`), whose questions are about the 911 chunks of the 48 documents of the names tuning set, split at random into a tuning half of 77 questions and a held-out half of 78. The embedding model, the fusion constant and whether hybrid is the default were chosen on the tuning half alone and written down in `references/results/2026-12-08-retrieval-tuning.md`; then the held-out half was scored once, with bge-small-en-v1.5 and k = 20 (`references/results/2026-12-08-retrieval-heldout.md`). The generated chunking set (61 questions, 86 chunks) is the regression check. Each row counts the questions whose answer ranked in the top 1, 3 and 10, with the MRR:

| Retriever | Set | Top 1 | Top 3 | Top 10 | MRR |
| --- | --- | --- | --- | --- | --- |
| bm25 | held-out | 24 (31%) | 40 (51%) | 47 (60%) | 0.425 |
| bm25 | tuning | 29 (38%) | 36 (47%) | 44 (57%) | 0.442 |
| vector | held-out | 36 (46%) | 47 (60%) | 61 (78%) | 0.574 |
| vector | tuning | 37 (48%) | 51 (66%) | 63 (82%) | 0.598 |
| hybrid | held-out | 29 (37%) | 46 (59%) | 63 (81%) | 0.513 |
| hybrid | tuning | 32 (42%) | 44 (57%) | 60 (78%) | 0.524 |
| bm25 | generated | 44 (72%) | 57 (93%) | 60 (98%) | 0.830 |
| vector | generated | 48 (79%) | 55 (90%) | 60 (98%) | 0.862 |
| hybrid | generated | 48 (79%) | 58 (95%) | 60 (98%) | 0.877 |

- **What the rows rank.** As in the reports, the bm25 row ranks every chunk by its BM25 score for the question (`BM25.rank`), and hybrid fuses BM25's ranking of only the chunks that hold a word of the question (`BM25.top`) with the vector ranking of every chunk. The generated set's rows are those of the tuning report, where hybrid fused at k = 60, the constant of the code when the models ran; hybrid at k = 20 was not scored on that set.
- **Hybrid against BM25.** Hybrid's held-out MRR, 0.513, is above BM25's, 0.425. Hybrid leads BM25 by 0.089 MRR on the held-out set, against 0.082 on the tuning set, so it stays the default where a folder has a vector index.
- **Vector alone still ranks better than hybrid** by MRR (0.574 against 0.513), as on the tuning set (0.598 against 0.524), while hybrid puts the most answers in the top 10 (63 of 78). These questions avoid the words of their answers, so BM25's ranking often leaves the answer out, and fusing it in pulls the answer down. On the generated set, whose questions share their answers' words, hybrid ranked best, at k = 60. Vector stays a retriever to ask for (`--retriever vector`).
- **BM25 on the generated set** is where it was in 0.4.2: 44 (72%) in the top 1, MRR 0.830.
- **Embedding, on 4 CPUs** (float32, batches of 32, 4 torch threads; `references/results/2026-12-08-retrieval-tuning.md`): bge-small-en-v1.5 embeds 1,000 chunks in 56.1 s, the median of three runs over the 911 chunks of the tuning folder; a hybrid query over the 911 chunks takes 13.9 ms (the median of 50; 11.6 ms of it embedding the query); the model loads in 2.0 s; its files are 134 MB; and the process that embedded the chunks peaked at 1,386 MiB resident.
- **The vector index takes 1.67 MB per 1,000 chunks: 1,518,195 bytes for the 911 chunks of the tuning folder and 83,300,471 for 50,000** (`references/results/2026-12-08-serve-scale.md`), 384 float32 numbers and a line of `rows.jsonl` for each chunk.
- **50,000 chunks.** Two folders of 50,000 chunks, copies with new ids of the chunk rows of the demo folder (114 characters of `embedding_text` on average) and of the tuning folder (649), were loaded and searched, each in a fresh process, the median of three runs (`references/results/2026-12-08-serve-scale.md`). The first search builds the BM25, and a hybrid one also reads the vectors and loads the model; the query time is the median of 20 searches after it, and the slowest query the slowest of the 60 searches of the three runs:
  - Demo copies, bm25: load 1.51 s, first search 0.95 s, query 48.1 ms, slowest query 95.8 ms, peak resident memory 531 MiB.
  - Tuning copies, bm25: load 2.02 s, first search 3.01 s, query 85.1 ms, slowest query 144.9 ms, peak resident memory 924 MiB.
  - Tuning copies, hybrid: load 2.47 s, first search 9.79 s, query 416.4 ms, slowest query 1,622.4 ms, peak resident memory 1,835 MiB.

  The BM25 adds 93 MiB to the demo copies and 337 MiB to the tuning copies. Every row is within the targets, a load under 15 s and a median query under 1 s. The targets are on the median of the 20 queries, not on each one: for hybrid, 4 of the 20 queries took over 1 s in each of three runs, up to 1.62 s.

### Known limits

- **Local only.** The server speaks stdio to a host on the same machine and serves one folder. There is no HTTP transport, no login and no container recipe; they come next, as 0.6.x.
- **Keyword search splits words at the combining marks of Devanagari and similar scripts.** A word is a run of letters and digits (`\w+`), and vowel signs and the virama are neither, so `किताब` is searched as `क`, `त` and `ब`, and BM25 ranks Hindi text on such fragments. The vectors are not affected; `--embed-model multilingual-e5-small` is the model for such text, though no set of text not in English was measured.
- **The BM25 is held in memory,** built by the first search of each load: 337 MiB for 50,000 chunks of 649 characters, on top of the 544 MiB the loaded chunks take, and it grows with the folder.
- **The vector and hybrid retrievers need `ragnaroq[embed]` and a vector index made by `ragnaroq index FOLDER --embed`,** of the model searched with: `search` and `serve` look for the index of `--embed-model` (the default model when it is not given). Without them `auto` runs BM25 and says why, and `--retriever vector` or `hybrid` stops with a message.
- **A hybrid query reads every vector and fuses in Python:** 416.4 ms over 50,000 chunks, the median of 20, much of it Python work over every chunk, and 4 of the 20 queries took over 1 s in each of three runs, up to 1.62 s. The search is exact, and its time grows with the folder.
- **On questions worded unlike their answers, vector alone ranks better than hybrid,** on both halves of the paraphrase set. Hybrid is the default because it ranks above BM25 there. On the generated set it ranked best at k = 60, the constant when the models ran; at k = 20, the constant it ships with, it was not scored on that set.
- **The default model is English.** multilingual-e5-small ranked a little lower on the English tuning set (hybrid MRR 0.505 at k = 20, against 0.524) and is a 493 MB download.
- **The vector index is kept on Linux and macOS only,** as `ragnaroq index` is.
- **A vector's last bits can depend on the other texts in its batch,** through the padding, and on the kind of CPU (its instruction set, and the math libraries of the torch build), so an index brought up to date, or built on another machine, may differ in those bits from one built from scratch; the ranking of two chunks whose scores are that close can differ too.
- **The held-out set is small:** 78 questions over one folder of 48 documents. One answer moving from first place to far down the ranking changes its MRR by almost 0.013.

## 0.4.2 — 4 December 2026

No two chunks of a document share an id, a definition ends at the end of its own sentence, the folder's `metadata.json` gives one `[confirm]` entry for each file, and a ruled box on a PDF page is a table only when it sets text in columns. More contract lines are read as text, so more parties reach the chunks, and two narrow guards keep two shapes of role definition that this exposed from putting a wrong party on them. The PDF reading and the chunking rules are both version 2, so the first run of 0.4.2 on a 0.4.1 index reads every PDF again, once, and cuts every file again; no other file is read again. With `--semantic`, that run asks the names model again for every PDF and names every other file again from the answer it keeps, without the model. Only a definition chunk whose cut changed gets a new id, and, in a PDF whose ruled boxes are now read as text, a chunk whose lines changed and the summary of a table whose number on its page changed, which can take the id another table's summary had.

### Fixed

- **No two chunks of a document share an id** (a known limit of 0.4.0 and 0.4.1). In a paragraph of numbered definitions (`... later developed. 2.4 “Newegg Marks” means ...`) the definition finder ran each definition on to the paragraph's end, so a long one was cut into pieces, and its last piece could be the next definition's chunk exactly: the same lines and so the same id, with only `terms` and `part_of` differing. A definition chunk now stops before the sentence in which the paragraph's next definition begins, as the chunker reads sentences. Definitions that begin in one sentence are one chunk, or one set of pieces, from that sentence to the furthest of their ends, and each piece lists all their terms; before, two terms defined in one sentence made one chunk only when the finder ended both in one place, and otherwise could also share an id. In `cuad-sponsorship-11.pdf` of the names tuning set, "Intellectual Property Rights" is now one chunk, 2.3 alone, not two pieces from 2.3 to 2.5.
- **A definition's text stops at the end of its own sentence.** The definition finder ended a sentence only at a full stop followed by a space and a capital, a quote or a bracket. It now also ends one at a full stop followed by a space and a figure, a clause number (`developed. 2.4`, `homes. 1.2.`), unless the stop follows an abbreviation or an initial (`No. 3`, `Rs. 500`, `sec. 80`, `Jan. 5`, `Inc. 700 Main Street`), as the chunker's sentences do; and a full stop may be followed by a closing quote or bracket (`“without limitation.” 2.3`). A semicolon still does not end a definition, though it ends a chunker's sentence, so `(i) …; (ii) …` stays one definition. A definition's `text` and `line_ids` in a document's `metadata.json`, and the `line_ids` of its entry in the folder's `glossary`, now hold its own sentence and no more, and so does its chunk. In `cuad-sponsorship-11.pdf`, "Commercial Rights" (2.1) no longer holds 2.2 and "Venue" no longer ends with the "3." of the next clause. 2.2, `“Including,” “Includes” and similar words means “including but not limited to”`, is still not read as a definition, by choice: it says how to read a common word and defines no term of the document, and as a term "Including" would be listed in the `terms` of nearly every chunk, since `terms` matches whole words in any case.
- **Finding definitions is linear in a paragraph's length.** Each definition's end was searched for from its start, so a paragraph of many definitions and no sentence end cost the square of its length (20,000 such definitions took 10 seconds). A paragraph's sentence ends are now found once.
- **A file with two proposals is confirmed with one entry** (a known limit of 0.4.1). Each proposal's line for `[confirm]` is a whole entry keyed by its file's path, so pasting the lines of a file with two proposals (both parties of a contract, or an issuer and a party) repeated the path, and the run stopped with TOML's "Cannot overwrite a value". The folder's `.ragnaroq/metadata.json` gains `confirm`: one entry for each file with a proposal, with its `path` and its whole `[confirm]` entry (`confirm`), which holds every name proposed for the file, each once; for a file with one proposal it is that proposal's line. A path that `[confirm]` or `[reject]` holds twice now stops the run with a message that names both lines and says to merge them, when it is written under a `[confirm]` or `[reject]` header or in a `[confirm."path"]` table (an inline table, dotted keys, a value over several lines). Other ways of writing it (a quoted table name such as `["confirm"]`, or `confirm."path"` keys before any table header), and other TOML errors, keep TOML's message, with its line. A path with a dot that is not quoted (`notes.md = ...`) and is written twice gets the hint to quote it. The groups, proposals, group names and chunk labels are unchanged, and so is `NAMES_VERSION`: this fix changes no reply, backing or proposal.
- **A page of prose in a PDF is no longer read as a table.** pdfplumber reads the page background that SEC EDGAR's conversion from HTML to PDF draws on every page (a filled box taller than the page), and each rule, as ruling lines, so a page of contract prose came back as a one-column table: every line on it was flagged `table.member`, none could be accepted by rule, and the document could be cut as a spreadsheet. A ruled region is now a table only when it sets text in columns. One of one column is a box, not a table, and so is one where no row holds text in two cells and at least half of the text is in cells of 12 words or more (prose set in a grid): their lines are read as text. A grid with text side by side, a signature block or a form whose entries stand one to a row but are short, and an empty grid stay tables. Kept tables are numbered without gaps (`p1-t1`, `p1-t2`). `cuad-supply-11.pdf` of the names tuning set had 95 of its 132 lines in seven one-column tables and was described as a `spreadsheet` and cut `table-rows`; it now has no table, is `prose` and is cut `sentences`.
- **A role definition whose term names a document backs no party.** With its prose now read as text, a remarketing agreement of the development set says "an agreement dated December 18, 2001 between the Company and Lehman Brothers Inc. (the “Original Remarketing Agreement”)": the bracket defines an earlier agreement made with Lehman Brothers, not a role Lehman Brothers holds in this one, but `party.definition` backed it as a party, a wrong value. A role definition, of either kind (the exact name before its bracket, or a name, a short "a …" descriptor and the bracket), no longer backs a name when the first bracket after the name holds a quoted term whose last word, a final "s" allowed, is a contract word (agreement, contract, licence, license, lease, deed, amendment, addendum, schedule, exhibit, annex, appendix, terms, conditions, statement) or one of indenture, plan, note, certificate and prospectus. A document word that only qualifies a role ("Contract Manufacturer") does not count, nor does a document word that is no contract word ('notice to HOC (the "Rights Notice")', where HOC is a party), nor a bracket after "hereinafter". The guard only takes the backing of `party.definition` away: the name becomes a proposal, as any unbacked name does, unless a between span, a cover block, a party label or a signature block backs it.
- **The buyers in an earlier deal back no party.** The same agreement opens: "Reinsurance Group of America, Incorporated … (the “Company”), and RGA Capital Trust I … (the “Trust”), issued and sold to Lehman Brothers Inc. and Banc of America Securities LLC (the “Underwriters”) pursuant to the Underwriting Agreement, dated December 12, 2001". The underwriters bought in that earlier deal and are no parties of this agreement, but `party.definition` backed Banc of America Securities LLC, a wrong value. A role definition no longer backs a name when all of these hold: the bracket is followed directly, a comma allowed, by "pursuant to", then "the", "a" or "an" and a word that starts with a capital or a figure; the bracket's term ends in a plural in "s" ("Underwriters", "Initial Purchasers"); the name is the last of a list of at least two names right after "to", joined by "and" or by a comma, with that "to" in the 200 characters before the name; and the clause before that "to", back to the last semicolon or sentence end however far back, holds no "hereby". A single name after "to" is never refused, so a statement of work, an assignment, a grant, a warrant or a pledge made "pursuant to" an earlier agreement keeps its party. A preamble's names follow "between", "among" or "by", so "This Agreement, dated as of March 1, 2020, is made between Acme Inc. (the “Seller”) and Beta LLC (the “Buyer”)" and an amendment made "pursuant to" an earlier agreement between its own parties are not touched. As with the guard above, a refused name becomes a proposal unless another rule backs it.

### Changed

- **`CHUNKING_VERSION` is `2`.** It is part of every file's chunking key, so the first run of 0.4.2 on an index cuts every file again from its stored `document.json`, and makes its `metadata.json` and the plan again.
- **The PDF reading is version 2** (`READING_VERSIONS["pdf"]`). It is part of every PDF's reading key, so the first run of 0.4.2 on an index reads every PDF again, once, whether or not its ruled boxes change. With OCR engines installed, that run cross-checks every text-layer PDF page again, so it takes longer. No other format is read again.
- **Format versions are `0.4.2`:** the `document.json` schema, the chunk format, the metadata format and the manifest. A document and a chunk gain nothing, and the folder's `metadata.json` gains `confirm`. A 0.1 to 0.4.1 `document.json` still loads and is restamped `0.4.2`. A 0.4.1 or 0.4.0 index is upgraded in place. README has an "Upgrading from 0.4.1" section (now in docs/upgrading.md).
- **The upgrade's `changes.json` lists every chunk once, and every file is in `changed`.** A definition chunk whose cut changed has a new id, and so has, in a PDF whose ruled boxes are now read as text, a chunk whose lines changed (every chunk, for a PDF read wholly as tables) and the summary chunk of a table whose number on its page changed, as a summary's id is made from its table's number on the page (`p1-t2`) and the tables kept are numbered without gaps: the old one is in `chunks_removed` and the new one in `chunks_added`. Such a summary can take the id that another summary of its page had, of a box now read as text or of a table that moved too; that id is then in `chunks_changed`, with the new summary's `text` and `embedding_text`. Every other chunk keeps its id and is in `chunks_changed`, stamped `0.4.2` (a definition that is now one piece also has `part_of` `""`). A chunk in `chunks_changed` keeps its `text` and `embedding_text` too, unless its file is a PDF that the new reading reads otherwise. A store deletes `chunks_removed`, embeds `chunks_added`, and sets the payload of `chunks_changed` and keeps its vectors, except for a chunk of such a PDF whose `embedding_text` changed, which it embeds again; `docs/vector-databases.md` gives the line for this upgrade.
- **On the upgrade, the names model is asked again for every PDF,** when the names stage is on. A file's names key holds its reading key, which changes for every PDF, so the answer kept in its `names.json` is not used, even when the places the model reads are the same text. Every other file keeps its answer (the same key and the same input), so the model is not asked for it, and its names are made again from that answer under the 0.4.2 rules, since the backing rules changed (below). A run without `--semantic` asks nothing; the first later run with it asks for the PDFs and names the other files again from their kept answers.
- **The rules that back a name have a stamp of their own, `BACKING_VERSION`, now `2`.** It is part of what a file's names were made from (its result key), and not of the key of `names.json`, which holds `NAMES_VERSION`, still `1`, with the file's content, its reading and the model. So a change to how a kept answer is grounded and backed, such as the two guards above, names every file again from its kept answer, with no model call and no file read, while a change to what the model reads or answers bumps `NAMES_VERSION` and asks the model again. On the upgrade from 0.4.1, every ok or review file is named again: a PDF by asking the model, every other file from its kept answer.
- **`docs/vector-databases.md` no longer keeps one chunk for each id** before loading. On a 0.4.1 index that line is still needed.
- **After the upgrade every document's `metadata.json` is stamped `0.4.2`,** since every file is cut again; the 0.4.1 limit that an upgraded document kept the stamp `0.4.0` ends here.
- **The abbreviations and the opening and closing marks of a sentence end** are in one place, `chunking/marks.py`, for the chunker's sentences and the definition finder. The chunker cuts sentences as before.

### Measured

- **What moved.** Every document of the reference sets but the held-out ones (the demo folder, the generated chunking set, the gates fixtures and the names tuning set, 71 documents) was read, described and cut by 0.4.1 and by 0.4.2, with the default settings and no OCR. Every line of every document keeps its id, text and status. 67 documents give the same metadata and the same chunks (ids, `text` and `embedding_text`). Four of the names tuning set change:
  - In `cuad-sponsorship-11.pdf` 6 of 8 definitions are shorter. 0.4.1 made 59 chunks under 58 ids, and 0.4.2 makes 57 under 57: seven definition chunks under six ids go and five come. "Intellectual Property Rights" keeps its id, `text` and `embedding_text`, and its `part_of` goes from `1/2` to `""`.
  - In `cuad-reseller-11.pdf` 7 of 9 definitions lose the number of the next clause (`1.2.`), and so do their 7 chunks, which get new ids.
  - In `cuad-ip-11.pdf` "Patents" loses a `2`: 1 definition of 21 and 1 chunk.
  - `cuad-supply-11.pdf` is read otherwise: its seven tables are text. Every line keeps its id and text, and its 22 chunks (7 table chunks, 7 table summaries and 8 text chunks) are now 14 text chunks, all with new ids.

  No other value of `metadata.json` changes, and every other chunk keeps its id, `text` and `embedding_text`. `tests/golden/chunks-0.4.1.json` records what 0.4.1 read, described and cut from these documents, and `tests/test_chunking_v2.py` holds 0.4.2 to it.
- **The upgrade.** A folder of six files (`cuad-sponsorship-11.pdf`, `cuad-ip-11.pdf`, `cuad-reseller-11.pdf` and `cuad-supply-11.pdf` of the names tuning set, `contract.docx` and `essay.md` of the generated set) indexed by 0.4.1 and then by 0.4.2, with no OCR and the names stage off, reads the four PDFs again and neither other file. It lists 6 files in `changed`, 27 chunks in `chunks_added` and 36 in `chunks_removed` (the definition chunks that moved and every chunk of `cuad-supply-11.pdf`), and 208 in `chunks_changed`. All 208 keep their `text` and `embedding_text`; their metadata differs in `schema_version`, and one in `part_of`. Three of the PDFs read again give the same `document.json` but for its stamps (`schema_version`, the engine's `version` and `created_at`), and `cuad-supply-11.pdf` loses its seven tables. In `metadata.json`, 14 definitions have a shorter `text` and new `line_ids`, and so do the `line_ids` of their 14 `glossary` entries.
- **PDF tables.** 471 CUAD contracts from outside the held-out sets and five irs.gov PDFs were read with no OCR before and after the change (`references/results/2026-12-03-pdf-tables.md`). On the contracts, table lines fell from 49,532 of 299,223 (16.6%) to 4,969 (1.7%), contracts with more than half their lines in tables from 73 to 0, tables from 2,909 to 1,068 and contracts that need review from 186 to 131: 55 went from review to ok and none the other way. Every table with text side by side in twelve contracts chosen for their real tables is kept. Of CUAD's party names that occur on a line, 110 in 50 contracts stood only on table lines, where no rule could back them; none do now. Form W-4 is unchanged; Form 1040 keeps its table lines (66.9%) but its 17 tables become 12, as five boxes go that took none of its table lines with them; and three IRS publications lose one-column boxes and two blank worksheets.
- **Retrieval.** The generated chunking set scores as before (`references/results/2026-11-27-chunking-generated.md`): for the 0.4 chunker 44 (72%) in the top 1, 57 (93%) in the top 3, 60 (98%) in the top 10, MRR 0.830, 86 chunks, and `evaluate --chunking` writes the same `chunking.md` and `chunking.json` as 0.4.1, byte for byte. The held-out public set was not scored again.
- **Names.** The tuning set and the development set of the 0.4.1 entry were named again by 0.4.2, with the pinned model and the limit of 31 seconds. 0.4.2 reads the one-column PDF tables of 0.4.1 as text, so more lines of contract prose are accepted and a rule can back the names on them. The tuning set was scored by `evaluate --names`, which asks the model for every document. On the development set every PDF was read again, the model was asked again only for a document whose input changed, and every other document's kept answer went through the 0.4.2 rules. Each count is right / wrong / labelled, with the coverage.
  - The tuning set (commit bcf54bf; `references/results/2026-12-04-names-tuning.md`): issuer 7 / 0 / 23 (30.4%), proposals 1 right and 24 wrong; parties 30 / 0 / 45 (66.7%), proposals 2 right and 9 wrong; 5 names dropped as not in the text; seconds, for 46 documents: median 4.05, 95th percentile 8.40, maximum 14.12. All as at 0.4.1 but one party proposal: `cuad-supply-11.pdf`, now read as text, gets a new answer that no longer proposes a party it proposed before. The seconds are wall-clock time and vary from run to run; 45 of the 46 documents asked read the same input as at 0.4.1, where the median was 5.30 seconds (95th percentile 10.42, maximum 19.29).
  - The whole development set, 0.4.2: parties 244 / 0 / 475 (51.4%), issuer 1 / 0 / 1,172 (0.1%). At 0.4.1: parties 206 / 0 / 475 (43.4%), issuer 1 / 0 / 1,172 (0.1%). On its fitting half, each party gained stands in a contract that 0.4.1 read mostly as PDF table lines, and no party is lost.
  - Wrong values: none on either set. Before the guards, the 0.4.2 reading gave the whole development set parties 244 / 2 / 475: the two wrong values of the remarketing agreement under Fixed, 'Lehman Brothers Inc.' and 'Banc of America Securities LLC'. Its own parties, Reinsurance Group of America, RGA Capital Trust I and Barclays, are still missed: the model's new answer gives only those two names. The guards remove both wrong values, add none and cost no right value, on the tuning set and on the development set, and they change no model input. A guard was to be adopted only if it removed the wrong value it was made for and added none, and the two together could cost at most 2 right values over the tuning set and the development set. They were made on the tuning set and the fitting half; the checking half was only scored.
  - The held-out sets were not scored again.

### Known limits

- **A definition still runs on where the finder reads no sentence end:** after an abbreviation before a figure (`... from Acme Inc. 2.4 “Marks” means`, where an address, `Newegg Inc. 17560 Rowland Street`, is why the stop is not an end), before a lower-case word, or over a semicolon (`... the logos; 2.4 “Marks” means`). Its chunk still stops before the sentence in which the paragraph's next definition begins, as the chunker reads sentences.
- **A full stop after an abbreviation before a capital still ends a definition,** as before: `“Landlord” means Mr. John Smith.` is `“Landlord” means Mr.`. Only a stop before a figure is checked for an abbreviation.
- **A plain `Term means …` after a clause number inside a paragraph is not found** (`... the sum. 2.4 Tax means a levy.`). A quoted term is: `2.4 “Tax” means a levy.`.
- **Definitions that begin in one sentence share every piece,** each piece listing all their terms, even a piece that holds the run-on of one of them alone.
- **A file's `confirm` entry holds every proposal of the file, and nothing else.** Take out any name you do not want confirmed before you paste it. A name an entry in `ragnaroq.toml` already confirms is no longer a proposal, so it is not in the folder's entry: a file that already has an entry takes the new names into that entry, because pasting the folder's entry beside it repeats the path and stops the run, with a message that names both lines.
- **What counts as a PDF table.** A real one-column ruled list, a real table that pdfplumber finds only as one column, and a blank worksheet whose rows hold one instruction sentence each are read as text, not as tables. A numbered clause set as two cells side by side (the number, then its text) stays a table, and so does prose in a grid in a script written without spaces between words (Chinese, Japanese). The change only drops tables: a table that pdfplumber does not find is still not found.
- **The upgrade reads every PDF again,** even one whose ruled boxes are read as before: with OCR engines installed it cross-checks every text-layer page again, and with the names stage on it asks the model again for each PDF. Carrying a stored reading over with the new rule would save that; it is not done.
- **An interrupted upgrade reads the PDFs again.** Until a run ends the manifest keeps each PDF's old reading key, so a PDF read again before the stop is read once more by the next run, which also lists every chunk again.
- **A role definition that names a document is caught only in the shape above.** These still back the name as a party when the model's answer gives it as one: a term in single quotes ("Gamma plc (the 'Original Agreement')"), a bracket that goes on after the term ('(the "Original Agreement", as amended)'), a term given by "hereinafter" with no bracket ('Gamma plc, hereinafter the "Original Agreement"') and a document word outside the two lists ('(the "Original Policy")'). The other way, a party whose own role term ends in one of the words loses its definition: 'Gamma Health Plan (the "Plan")' stays a proposal unless another rule backs it.
- **The buyers in an earlier deal are caught only as a list in that shape.** These are still backed as parties when the answer gives them: a single buyer ('sold the shares to Gamma plc (the "Purchaser") pursuant to the Share Purchase Agreement'), by choice, since a document made under an earlier agreement names its own party in the same words; a list defined by a term that is no plural in "s" ('(the "Underwriter")'); "pursuant to that certain …"; a descriptor between the last name and its bracket ('… and Gamma plc, a Delaware corporation (the "Underwriters") pursuant to the …') or after an earlier name of the list ('to Delta Inc, a Delaware corporation, and Gamma plc (the "Underwriters") pursuant to the …'); a role given by "hereinafter" with no bracket ('hereinafter the "Underwriters", pursuant to the …'); a deal under another document in other words ('under the Underwriting Agreement'); and a list whose "to" stands more than 200 characters before its last name, as only those 200 characters are read for the list. In a paragraph set all in capitals every word starts with a capital, so a descriptor there does not end the list: 'TO DELTA INC, A DELAWARE CORPORATION, AND GAMMA PLC (THE "UNDERWRITERS") PURSUANT TO THE …' is caught.
- **A list that a document itself names in that shape loses its last name.** Unless the clause before "to" holds "hereby", 'This Warrant is issued to Delta Inc and Gamma plc (the "Holders") pursuant to the Purchase Agreement' leaves Gamma plc a proposal unless another rule backs it. A single name that holds "and" counts as a list: 'sold to Blue Cross and Blue Shield Association (the "Plans") pursuant to the …' loses it the same way.
- **`BACKING_VERSION` is bumped by hand.** A test fails on any edit of `places.py`, `names.py`, `namer.py` or `stage.py`, or of a constant of the places and backing rules, so whoever edits them pins them again beside both stamps and decides whether to bump one. It does not cover the modules those files use: `describe.py` and `paragraphs.py`, which `names.py` and `places.py` use to ground and back names and to find places, and `chunking/sentences.py` with `chunking/marks.py`, which `places.py` uses to cut the sentences the model reads. An edit there that changes what a rule backs or what the model reads gives no such reminder, and an index would keep names made under the old rules.
- From 0.4.1: every other limit of the 0.4.1 entry below still holds, but two that this release fixes: two chunks can no longer share an id, and a file's names are pasted under `[confirm]` as one entry. A third is narrower: a page of prose is no longer read as a one-column PDF table, so a rule can back the names on it, though a name on a line still read as a table is still never backed.

## 0.4.1 — 3 December 2026

Issuer and parties, read by a local model and backed by rules. An optional stage reads the few places where a document names who issued it and who its parties are, with a small pinned model on a CPU. Rules check every name the model gives. Only names that a rule backs, on accepted lines, reach two new filter keys on every chunk. Nothing is read again: a 0.4.0 index is upgraded in place, and no chunk needs a new embedding. Reading, chunking and the PDF numbers are unchanged.

### Added

- **Two chunk keys, `issuer` and `parties`.** Every chunk has both. They are lists of strings, the same on every chunk of a document: the names of the bodies that issued it and of the parties it is made between, each under the name of its group in the folder. A list holds at most 50 values, and an empty one is `[""]`, as for the other list keys. Without the stage both are `[""]`.
- **The names stage, `--semantic`,** for `ragnaroq index` and `ragnaroq convert`. It is off by default. It reads the stored `document.json`, never the original file, and never runs OCR or cuts chunks again.
  - **Places.** Rules pick up to five kinds of place, each a run of whole lines or sentences: `opening` (12 lines, 1,000 characters), `issued-by` sentences (3), `between` sentences on the first three pages or in the first fifth (3), bracketed role definitions such as `Acme Ltd (the "Contractor")` (10, a new rule) and `signature` (15 lines, 1,000 characters). The lines each place took are recorded.
  - **The model.** It reads the places in document order, each under a marker, at most 4,000 characters a document; a document with no place gets no call. It has a fixed prompt and three fixed examples about invented organisations, and answers with JSON of exactly the shape `{"issuer": [...], "parties": [...]}`, which may stand in one fenced `json` block. Anything else, or more than 10 names in a list, gives no names and the flag `names.unreadable`. Decoding is greedy, with at most 200 new tokens.
  - **Exact quotes.** A name counts only where it stands as written, case and punctuation included, in a passage the model read; only runs of whitespace are forgiven. A party is also found in the text's own spelling when that differs only in letter case or in how a quote mark or apostrophe is written; an issuer is not. A reply name is first cleaned, and must look like a name: a role word, a document's title or type, a name with a trade-name marker or a word of punctuation alone ("Acme Ltd / Beta Inc."), a cue at its start and a description after a comma are dropped. A role term ("the Contractor") becomes its defined name only when the model also gives that name; otherwise the defined name is a proposal.
  - **The party test.** A document makes parties only when its parties executed it: it shows an execution block (a line that starts with a cue such as "By:", "Name:", "/s/", "IN WITNESS WHEREOF" or "Accepted and agreed", or ends in a mark such as "(Seal)"), and a formation sentence ("This Agreement is made between …", "SUPPLY AGREEMENT dated … by and between …") or a contract title on an opening line ("AGENCY AGREEMENT", "Exhibit 10.65") names them. A sentence about an agreement between others forms nothing ("Under the Settlement Agreement between …", "Approval of the … Compact Amendment Between …"). A notice, a guidance document and an unsigned contract make no parties. One document has one role by rule: no rule backs an issuer in a document that makes parties, or a party in one that does not.
  - **A backing rule for each role.** The rule that backed a value is in its `backed_by`.
    - `issuer.letterhead`: a name at the start of an opening line, or after "From:", with at most a short address or contact part after it. The name ends like an organisation's name. The rule works only in a document with no formation sentence and no contract title.
    - `issuer.issued-by`: a name right after "Issued by", "Published by", "Prepared by", "By order of" or "On behalf of" at the start of its sentence.
    - `issuer.signature`: a name that ends like an organisation's, on a line of its own in the signature, or after "For" or "On behalf of".
    - The last two work only in a document with no between place, no role definition, no formation sentence and no contract title.
    - `party.between`: one of the things a formation sentence joins after "between", "among" or "amongst"; a whole line of a cover block; or a name after "Party A:".
    - `party.definition`: a role definition's name, or a whole name followed by its own role definition after a short "a …" descriptor. Not in a recital, and not right after "of".
    - `party.signature`: a name after "For and on behalf of", or alone on the line above "By:" or "Name:".
  - **People.** A person who signs for a party (a name after "By:" or "Name:" in a signature) is a proposal, never a party. No party rule backs a person who acts for a party either: a name after "represented by", "by its" or a like cue in its part of the clause, or one followed by ", acting on behalf of" or a listed title and "of" ("Mr. R. Kumar, Managing Director of Kumar Textiles Ltd"). A person the document makes a party, such as an employee, can still be one.
  - **Proposals.** A name the text gives whose role no rule backs, or that stands on a flagged or blocked line, is a proposal with a plain reason (`no rule backs issuer: the name follows "under the authority of"`, `signs for a party`, `a party of this contract`, `named only by its role term`, `line flagged`). It never reaches a chunk.
  - **Flags.** `names.unquoted`, `names.unreadable`, `names.timeout`, `names.failed` and `names.budget` say what happened. They only inform and never change a file's status.
  - **Four more flags.** `--semantic-models DIR` and `--semantic-download` find and fetch the model's files, `--semantic-seconds` limits one document (default 31 seconds) and `--semantic-budget` limits the whole run. The one-time load of the model is not counted in a document's seconds.
- **`ragnaroq[semantic]`,** an extra with PyTorch and transformers in the ranges of `ragnaroq[vlm]`. The core install does not change. The model is Qwen3-1.7B (`Qwen/Qwen3-1.7B` at revision `70d244cc86cc`, Apache-2.0, loaded in bfloat16, recipe `names-1`), about 4.1 GB of files, pinned to one revision and checked against SHA-256 sums before loading; safetensors only, no code from its repository run, offline once fetched. Only `--semantic-download` uses the network.
- **`names.json`,** in each file's folder (beside `document.json` for `convert`): the model's raw reply, the model, the SHA-256 of what it read, the time limit and the seconds it took. It is keyed by the file's content, its reading, the model and `NAMES_VERSION`, so the same key never asks the model again. Turning the stage off keeps it. A timeout is kept with its limit and asked again only under a longer one; a failure and a document the budget skipped are asked again on the next run.
- **Names in `metadata.json`.** A document's entry gains `issuers`, `parties` (each grounded, with `backed_by` and the model), `proposed` (with role and reason), `aliases` (acronyms the document spells out beside its names) and `places`. The folder's file gains `names` (every group once, with its name, roles, variants and documents) and `proposals` (every proposal, with its group, reason, citation and a line to paste under `[confirm]` for it). The line works only when the name stands on an accepted line, so not for a `line flagged` or `line blocked` proposal whose name stands on no accepted line. A name's `value` is `""` in the document's own `metadata.json`; in the folder's `documents` it is the name of its group, the value its chunks carry.
- **Grouping across the folder.** Names that differ only in case and punctuation, or in a legal suffix and its abbreviation (Ltd and Limited, Inc and Incorporated, Co and Company, Corp and Corporation, Pvt and Private), are one group. So are an acronym and a full name that a document of the folder spells out together, when the acronym's letters are the full name's initials and both are already confirmed values. A group's name is its `[names]` key, else its longest variant that is not an acronym. Groups and their names come from confirmed values and `[names]` only; a proposal never renames or merges one.
- **Three `ragnaroq.toml` tables.** `[names]` gives a group's name and its variants, and is applied first. Its spellings are compared as grouping compares them, with case, punctuation and the short form of a legal suffix set aside (Ltd and Limited fold together, Ltd and Inc do not), so it can join groups but cannot split names that fold together; two entries whose spellings fold together are an error that names both lines. `[confirm]` puts a quoted name on one file's chunks (`backed_by` `ragnaroq.toml`); a value with no quote on an accepted line is reported with its line and ignored. A file takes one entry, with all its names. `[reject]` takes a name off one file, written as the document writes it. Both take exact paths, not patterns: a path that holds brackets, `*` or `?` is written as it is, and a key that names no file of the run is reported with its line and not applied. A mistake names its line, and editing a table only relabels chunks. With the stage off the three tables are not applied, and a run says so once.
- **`ragnaroq evaluate --names`** (`ragnaroq evaluate FOLDER --names LABELS --out DIR`) names a private copy of the folder and scores the values on its chunks against hand-written labels, one JSON line a document, each entity with an id and every spelling. A value is right only in a spelling the labels list for an entity of that document and role; a wrong merge is wrong; proposals are scored apart and never count towards the values on chunks or coverage. It reports right and wrong values, coverage, proposals, names dropped as unquoted and the model's seconds (median, 95th percentile and maximum), in `names.md` and `names.json`, scored with `--trust-native`. It exits 1 when any value on a chunk is wrong or a labelled file was not read.
- **Reference sets for names,** in `references/names/`: a tuning set of 20 generated documents and 28 real ones (CUAD contracts, irs.gov documents and Federal Register notices), and two held-out sets, A and B, labelled by hand before any rule existed. CUAD files keep their CC BY 4.0 attribution. `references/names/README.md` records how the labels were written, every tuning round and every known limit, and the reports are in `references/results/`.

### Changed

- **Format versions are `0.4.1`:** the `document.json` schema, the chunk format, the metadata format and the manifest. `document.json` itself gains nothing; a 0.1 to 0.4.0 one still loads and is restamped `0.4.1`. A 0.4.0 index is upgraded in place: no file is read again, no OCR runs and no chunk is cut again. README has an "Upgrading from 0.4.0" section (now in docs/upgrading.md).
- **Chunks have 33 metadata keys,** two more than in 0.4.0: `issuer` and `parties`, after `terms`. A chunk's id, `text` and `embedding_text` never change because of names, so a store updates the payload and embeds nothing again. `docs/vector-databases.md` shows a payload-only update for each store.
- **`changes.json` lists relabelled chunks.** A chunk whose `issuer` or `parties` changed is in `chunks_changed`, though its file did not change: after a new file renames a group, an edit of `[names]`, `[confirm]` or `[reject]`, or the stage turned on or off. Only those two keys are rewritten. The upgrade from 0.4.0 lists every chunk once, because every chunk gains the two keys. If that run is interrupted, the next run lists every chunk again, since the manifest stays `0.4.0` until a run ends.
- **`ragnaroq.toml` holds four tables:** `[chunking]`, `[names]`, `[confirm]` and `[reject]`. Any other table or top-level key is still an error that names its line.

### Measured

**The gate.** Zero wrong values on chunks, for issuer and parties alike, and at least half the labelled parties covered, on a held-out set scored once with the frozen code. Issuer coverage is reported, with no floor. The design asked for half of each. The gate was set on 30 November 2026, after the tuning set showed that most issuers are named only where these rules do not look, such as a Federal Register notice's `AGENCY:` field or the subject of "the IRS published". The model was chosen on the tuning set alone, among the candidates with a peak of at most 6 GiB of resident memory, zero wrong values and at least half the parties: the highest parties coverage, then the higher issuer coverage, then the lower median seconds.

Each count below is right / wrong / labelled, with the coverage. Seconds are for each document the model was asked, on the build machine.

- **Held-out set A failed.** Scored once at the rules frozen after tuning round 5 (commit 33bc869; `references/results/2026-11-30-names-heldout-a.md`):
  - issuer 0 / 0 / 26 (0%), proposals 1 right and 27 wrong;
  - parties 14 / 2 / 40 (35%), proposals 17 right and 2 wrong;
  - 8 names the model gave were not in the text it read, and were dropped;
  - seconds, for 31 documents: median 6.65, 95th percentile 10.25, maximum 14.61. Set A was scored before the one-time load of the model was taken out of the clock, so the seconds of the first document asked include the load.

  Two wrong parties and 35% coverage fail the gate. The two wrong values were people named in a party clause as directors of the companies that are the parties. The model was not the main limit: it gave 17 of the 26 missed parties right, and no rule backed them, so they stayed proposals. The party test refused real preambles (15 of the 26 missed): "by and among", a preamble glued after other text, a letter agreement, and parties in a list or a cover block. Smaller causes lost 9: a quote that differs from the text in an apostrophe or a space, flagged lines, a role word or both sides given as issuers, and a trade-name marker. No issuer was backed: 11 notices had no place to read, their agency standing only in the `AGENCY:` field, and on the irs.gov documents the model gave the prompt's example issuer, which the text does not hold, so it was dropped.
- **Why set B was needed.** A fix tuned on set A would make A's score an estimate of nothing. Set B was drawn from the same sources and labelled before any rule existed, and kept unread for this one case. The causes were fixed without tuning on set A's text: on the tuning set and on the fitting half of a development set of real documents from outside every reference set (tuning round 6). The rules were frozen, checked once on the development set's other half, and set B was scored once.
- **Held-out set B passed.** Scored once at the rules frozen after round 6 and its one guard (commit 4f6ffe6; `references/results/2026-12-03-names-heldout-b.md`):
  - issuer 0 / 0 / 27 (0%), proposals 2 right and 24 wrong;
  - parties 23 / 0 / 40 (57.5%), proposals 10 right and 4 wrong;
  - 7 names dropped as not in the text;
  - seconds, for 33 documents: median 7.01, 95th percentile 11.78, maximum 12.01.

  No wrong value and 57.5% of the parties: the gate passes.
- **The tuning set, at the same rules** (commit 3010de7; `references/results/2026-12-03-names-tuning.md`; `2026-11-30-names-tuning.md` is the tuning set at the rules of round 5, kept as history):
  - issuer 7 / 0 / 23 (30.4%), proposals 1 right and 24 wrong;
  - parties 30 / 0 / 45 (66.7%), proposals 3 right and 9 wrong;
  - 5 names dropped as not in the text;
  - seconds, for 46 documents: median 5.30, 95th percentile 10.42, maximum 19.29.
- **Set A under the final rules,** re-backed from the model's kept replies without asking it again: parties 22 / 0 / 40 (55%), issuer 0 / 0 / 26. This only checks that the fix holds on the documents that showed the causes. It is not an independent estimate, since set A's diagnosis shaped the fix.
- **The development set:** 1,202 real documents from outside every reference set (160 CUAD contracts, 921 Federal Register notices and 121 irs.gov documents), labelled by people who designed no rule, and split, before the fix was designed, into a fitting half (787 documents) and a checking half (415). The model read each document once; every score below replays its kept replies through the rules.
  - Fitting half, at the rules of round 5: parties 45 / 27 / 346 (13.0%), issuer 1 / 18 / 755 (0.1%).
  - Fitting half, at the final rules: parties 138 / 0 / 346 (39.9%), issuer 1 / 0 / 755 (0.1%).
  - Checking half, scored once at the frozen rules: parties 68 / 1 / 129 (52.7%), issuer 0 / 0 / 417. Its one wrong party, a group named in a person's descriptor ('as a member of the Y Group (the "Y Designee")'), led to one narrow guard: a role definition backs no name right after "of", or "of" and an article. After the guard: parties 68 / 0 / 129 (52.7%), issuer 0 / 0 / 417, and the fitting half and the tuning set score as before. The checking half is no longer an untouched estimate, since its one wrong value shaped the guard.
  - The whole development set, after the guard: parties 206 / 0 / 475 (43.4%), issuer 1 / 0 / 1,172.

  The documents and their labels are kept outside this repository; `references/names/README.md` gives their sources.
- **The model.** Qwen3-1.7B (`Qwen/Qwen3-1.7B` at revision `70d244cc86cc`, bfloat16, recipe `names-1`), chosen over Qwen3-0.6B by the bake-off on the tuning set: at the rules of round 5 both had zero wrong values, and Qwen3-1.7B covered more (issuer 30.4% against 21.7%, parties 57.8% against 46.7%). On the build machine (4 CPUs, 15.7 GiB of RAM, no GPU) its peak resident memory was 4.50 GiB in that bake-off (4.50 to 4.78 GiB over the six bake-off runs). The per-document limit of 31 seconds is three times its 95th percentile there (10.33 seconds), rounded up.

### Known limits

The rules prefer losing a right name to letting a wrong one through. `references/names/README.md`, "Known limits", has each limit with its examples and, where it was measured, its rate. "The fitting half" is the fitting half of the development set above: 111 real CUAD contracts, 600 Federal Register notices and 76 irs.gov documents. A name the model gives that the text holds, in a name's shape, but that no rule backs or that stands on a flagged or blocked line, stays a proposal in `metadata.json`. Other lost names leave no proposal, such as a name the model does not give, or gives in a spelling the text does not hold or in a shape the rules drop. `[confirm]` can give any of them when it stands on an accepted line in a place the stage read.

Names that are missed:

- **Names given only outside the places are missed.** The stage reads the opening, the issued-by sentences, the between sentences, the role definitions and the signature, and nothing else.
- **Issuers named only where no rule reads:** a Federal Register notice's `AGENCY:` field, or the subject of a sentence ("the IRS published"). On the fitting half, the model's reply held no usable issuer for 716 of the 754 issuers missed. Issuer coverage has no floor for this reason.
- **An unsigned contract makes no parties:** a draft, a form or an exhibit filed unsigned. Every real contract of the fitting half and of the tuning set is signed.
- **A signed contract that nothing names makes no parties.** It needs a formation sentence or a contract title on an opening line. An untitled preamble that says "made by X and Y", or "among" with no issuing cue, the UK form "PARTIES (1) … (2) …" under no title line, and a guaranty (its title is no contract word) make none.
- **A preamble that forms nothing** backs its names only through their own role definitions, a cover block, a party label or a signature block. This happens when the contract makes parties through its title line alone, when the preamble is glued after a legend or a subtitle, split in two sentences or cut across passages, or when the title test refuses it. The test refuses a title that starts with "The" or a word such as "Section", has "of" before its document word, has a field label before "between", or has a comma, a semicolon or a lower-case word before its document word. A sentence with "among" and no "between" forms nothing unless it holds an issuing cue, so "This Agreement is made by and among Acme Ltd, Beta Corp and Gamma plc" backs none of them, and a party with no definition of its own stays a proposal. On 400 real CUAD contracts at the rules of round 5, the field-label, comma and first-word refusals removed 7 of 339 formation sentences, left 3 contracts with no parties and lost 2 right parties.
- **A sentence that names the parties without forming the document** ("Reference is hereby made to that certain … Agreement … between …"), and a letter whose only sentence naming both sides is its "Re:" line.
- **A party defined right after "of"** ('in favour of Delta Bank plc (the "Lender")', 'on behalf of the Acme Growth Fund (the "Fund")'), whose definition backs nothing, by the guard above. No name the model gave on the fitting half or the tuning set is lost this way, but two labelled parties there would be if the model gave them in their definition's spelling.
- **Names the rules cannot place.** On the fitting half, 32 right names in the reply have no backing rule: names at the head of a letter, address or signature-heading line, or after other words. So is a name wrapped at a line break just before a dotted legal suffix ("HMM Co.,\nLtd."), a line above two signature blocks side by side that is not exactly two of the reply's names, a definition with a long or odd descriptor ("organized under the laws of …", or a bracket inside it), and a cover block or party label in another layout ("Party One:", a name with its address on the same line).
- **A name on a flagged line.** No flagged line backs a value. Native text the reader takes for a table, mostly page-border boxes around prose, holds 33 right party names of the fitting half. An exception for such lines gained up to 33 parties there and put 8 wrong values on invented documents with tables, so it was not adopted. Names from a text-layer PDF reach chunks only when its lines are accepted: cross-checked by OCR, or under `--trust-native`. Lines read as a PDF table are never accepted, even under `--trust-native`, so neither a rule nor `[confirm]` can give these names.
- **A party the model gives only as the issuer** (14 on the fitting half), since the reply's issuer is not tried as a party. Its line for `[confirm]` says `issuer`; write the name under `parties` to confirm it as a party.
- **An issuer in a document with a between sentence, a role definition, a formation sentence or a contract title.** No issuing cue and no signature line backs it there, so "Issued by Ashworth District Council." is lost in a notice that also says "closed between 6 January and 28 February". A contract has an issuer only through `[confirm]`, even one a party issued on its own letterhead.
- **An issuing cue after other words of its sentence** ("This notice is issued by X", "guidance issued by the Department of the Treasury") backs nothing. On the fitting half that shape stands in 15 documents and backed no right issuer.
- **A letterhead or signature issuer that does not end like an organisation's name** stays a proposal ("ACME HOLDINGS", "HM Revenue & Customs", "Department of the Treasury", "Kessler Maschinenbau GmbH & Co. KG"). The list of organisation words is English. A letterhead line that goes on in lower-case prose or ends in "of", "and", "the" or "&" backs nothing either.
- **Real names of shapes the rules drop:** a name that starts or ends with a document word ("Agreement", "Notice"), holds a trade-name marker ("Acme Ltd d/b/a Acme Foods", "Formerly Yours Bakery"; 4 right parties of the fitting half), starts with an all lower-case word ("bebe stores, inc."), holds a mark other than "&" or a dash ("Smith + Jones LLP"), or is made only of role words. So is a name whose first word is a cue ("From", "To", "By", "Name", "Title" or "Signed") or that starts with an issuing cue ("Issued by", "On behalf of" and the like): "From You Flowers, LLC", "Title Resources Guaranty Company" and "To Go Brands Inc." are dropped before the text is searched, with no value, no proposal and no count in `names.unquoted`, unless the model gives only the role term a definition gives such a name: then the defined name is still a proposal (`named only by its role term`). `[confirm]` can still give such a name when it stands on an accepted line in a place the stage read.
- **An issuer quoted in another letter case or quote mark** than the text is dropped; only a party is found in the text's own spelling.

Wrong values that can still reach chunks:

- **A letterhead as the issuer of a document that names no parties.** A company name alone on an opening line is backed as the issuer when the reply gives it so, in a document with neither a formation sentence nor a contract title: a "Re:" letter agreement or amendment with no title line, a bank's consent, a signed guaranty. An invented guaranty put its guarantor on every chunk as the issuer, and lost its lender, a party. None of the 111 real CUAD contracts of the fitting half has such a shape.
- **A signed notice or guidance document that holds or reprints an agreement.** With an execution line and a formation sentence or a contract title, its quoted agreement makes parties: a notice signed "By: Clerk of the Board" that holds "This Settlement Agreement between Riverton County … and Lakeside Water District …", a revenue procedure that prints a model closing agreement over a blank "By:" line, guidance with a sample agreement's names. No Federal Register notice or irs.gov document of the fitting half has an execution line.
- **A definition that describes another agreement** ("“Agency Agreement” means that certain … by and between X and Y"), when the reply gives those names as parties. About 16 of 400 real CUAD contracts hold one; the model named only each contract's own parties on 14 of them, with no wrong value.
- **A person with a title the rules do not list** ("Wang Lei, General Manager of Delta Trading Co., Ltd.", "Jane Roe, Managing Member of Delta LLC", "John Smith (Director)") is backed as a party when the reply gives the person as one.
- **A role definition of a company that is not a party:** an insurer, an agent or a firm of solicitors defined in the contract, a guarantor outside the party clause, or a company tied to a party in other words than "of" ('whose parent company is Gamma plc ("Gamma")'). Only invented documents show these.
- **Two columns read as one line.** A between span can run on into the next column, and back its first words when the reply gives them.
- **A first line that sets two bodies side by side** ("Department of the Treasury Internal Revenue Service") is backed whole as one issuer. The model gave it on an invented notice; none of the 76 irs.gov documents of the fitting half opens this way.
- **Letterhead shapes seen with the smaller candidate model only:** a department and its company in one "From:" field ("Group Legal, Halden Group plc"), or a letter's addressee ("Cascade Labs LLC"), is backed as the issuer when a reply gives it.
- **Shapes left from before tuning.** Each of these is backed when the reply gives it:
  - two names that a reply runs together with clean edges ("Acme Ltd and Beta Corp"), backed whole;
  - a name mentioned inside a between span that is not one of the things it joins;
  - place words of an address in a between span ("England" in "between Acme Ltd, of London, England, and Beta Corp");
  - the rest of a name that starts with "The" ("Hartford" of "The Hartford");
  - the first line of a letterhead or signature name that wraps onto a second line;
  - a heading given as the issuer that ends in an organisation word ("Taxpayer Services");
  - a role definition's name as the scan cut or glued it ("Agreed Gamma Ltd").

Confirming, rejecting and loading:

- **`[confirm]` cannot give a name that stands only on flagged or blocked lines.** A value needs an occurrence on an accepted line in a place the stage read. So the line that the folder's `proposals` gives for a `line flagged` or `line blocked` proposal is refused, with a note, unless the name also stands on an accepted line.
- **Each proposal's line for `[confirm]` is a whole entry for its file.** Two of them for one file repeat its path, a TOML error that stops the run before any file is read. Merge the names into one entry: `"contracts/acme.docx" = { parties = ["Acme Ltd", "Beta Corp"] }`.
- **`[reject]` matches a name only as the document writes it:** the `text` of the value or proposal in `metadata.json`, case included, with only runs of whitespace forgiven. The group name on the chunks can be spelt otherwise (another document's longer variant, a `[names]` key, a legal suffix written out). A name that matches nothing is ignored without a note, unlike a `[confirm]` value.
- **A name's `value` in a document's own `metadata.json` is always `""`.** The name of its group, the value its chunks carry, is its `value` in the folder's `documents` and is in the folder's `names`.
- **Two chunks can share an id,** as in 0.4.0. A long definition cut in pieces whose last piece holds exactly the next definition's sentence gets that definition's id. The two chunks hold the same `text` and `embedding_text`; only their `terms` and `part_of` differ. One document of the names tuning set has such a pair, and `changes.json` lists its id once. A store that refuses a repeated id in one batch, such as Chroma, needs one chunk for each id: `docs/vector-databases.md` loads them that way.

The model and the run:

- **Gemma 4 E2B and Qwen3-4B were not compared.** They fit 8 GB of RAM only when quantised, and loading either with PyTorch alone needs 8 to 10 GB before it can be quantised; llama.cpp, the one CPU route around that, had no wheel for the build platform. SmolLM3-3B was left out because its chat template writes today's date into the prompt, so its answers would not repeat.
- **The model's choice, and its RAM and time on the build machine.** Qwen3-1.7B was chosen on the tuning set. On 4 CPUs, 15.7 GiB of RAM and no GPU it peaked at 4.50 GiB of resident memory, so an 8 GB laptop holds it with little room to spare, and a document took a median of 5.30 seconds (95th percentile 10.42, maximum 19.29) on the tuning set. A slower machine takes longer.
- **English only is measured.** Other languages are best-effort.
- **The cache is per machine.** `names.json` is keyed by the model's identity, which includes the PyTorch and transformers versions, and the same output for the same input holds on one machine with the same model files. Another machine may give another reply.
- **The time limit and the budget are wall-clock limits,** so on a slow or busy machine they can change which documents get names.
- **A document whose places hold no passage that fits the model's input is still sent.** The model is asked with an empty input, so no name it gives can be grounded, and the call takes its seconds. It takes every line over 1,000 characters, so there is no opening and no signature, and every issued-by, between or definition sentence over about 4,000.
- **An upgraded document keeps its metadata stamp.** After the upgrade of a 0.4.0 index, each document's own `metadata.json`, and its entry in the folder's `documents`, still says `0.4.0` until its file is read or cut into chunks again, even when the stage has added its names. The folder's `metadata.json`, the manifest and every chunk say `0.4.1`.
- **An interrupted first index run reads every file again.** A first run interrupted during the names pass reads every file again on the next run, as an interrupted first run did before: the manifest is written at the end. A later run, or the upgrade of a 0.4.0 index, does not.
- **`evaluate --names` is POSIX-only,** because it runs `index`. `ragnaroq index` stays POSIX-only; `ragnaroq convert` works anywhere.
- **`convert --semantic` reads no `ragnaroq.toml`,** so `[names]`, `[confirm]` and `[reject]` apply to `index` only, and its grouping is the one document's own.
- **The document's own type, its topics, its main date, other entities and the model's second opinion on the chunking plan** are not in 0.4.1. They come later.
- From 0.4.0: the limits of reading, metadata and chunking in the 0.4.0 entry below still hold.

## 0.4.0 — 29 November 2026

Metadata and chunking strategies, by rule. Every document is described in `metadata.json`, and that description chooses how the document is cut into chunks. No language model is involved: the rules are plain Python, offline and deterministic. The PDF engine and its numbers are unchanged.

### Added

- **`metadata.json`.** One for each document and one for a folder. A document's entry holds its title, `kind`, `dates`, `periods`, `amounts`, `references`, `files` (other files of the folder it names), `structure` (counts of headings, numbered paragraphs, provisos, explanations, question-answer pairs, definitions, tables, figures, slides and records), `length`, `scripts`, `trust` and the chunking choice. Every value is grounded: it carries the words as they stand in the line (`text`), a normalised `value`, the `line_ids` and citation it came from, and the lowest `status` of those lines. A value that cannot be normalised without guessing has `value` `""` (`05/01/2026` is one). Lines that are excluded never give a value. A list field holds at most 1,000 values; past that it is cut and the entry carries the flag `metadata.list-limit` naming the field.
  - **The folder's file**, `.ragnaroq/metadata.json`, holds a `catalogue` (every file with its title, kind and status), the `documents` (each entry), `links` (from a file to the file it names, and from a reference to a numbered instrument to the document whose title holds the same reference) and a `glossary` (every defined term, sorted by term, then path). Each file's own entry is also in `files/<file-id>/metadata.json`, with an empty `files` list (the names a document names are found at the end of the run, so they are in the folder's file only); a file that failed has no `metadata.json` of its own, and a stale one is removed. `ragnaroq convert` writes `metadata.json` beside `document.json`.
  - **`mentions.json`**, in each file's folder, lists the file names a document names. The folder's links are made from them at the end of every run, so a file that did not change is not read again for them.
  - `ragnaroq schema --metadata` prints the schema of one document's entry (`schemas/metadata.schema.json`): a per-file `metadata.json`, and each element of the folder file's `documents`. The folder's file as a whole has no schema.
- **Seven kinds and eight strategies, chosen by fixed rules.** A document's `kind` is `spreadsheet`, `slides`, `data`, `faq`, `numbered`, `sectioned` or `prose`. Its strategy is `single` (under 1,500 characters), `question-answer` (a `faq`), `numbered-paragraphs` (a `numbered` document), `sections` (a `sectioned` one), `table-rows` (a `spreadsheet`), `slides`, `records` (`data`) or `sentences` (the rest). A table in a document of any strategy is cut as `table-rows` cuts it. The rules and their thresholds are in `docs/chunking.md`.
- **`chunking-plan.json` and `chunking-plan.md`**, in `.ragnaroq/`: for every document, its strategy, its parameters, whether the rules or an override chose it, and the reasons, each naming the metadata value behind it. `convert` puts the plan in the document's `metadata.json`.
- **`ragnaroq.toml` overrides.** A file at the folder's root may name a strategy for a file or a pattern (`fnmatch` on the path from the root; the first match wins), and may set `max_chars` (200 to 4,000; default `chunk_chars`) and `min_chars` (0 to half of `max_chars`; default 200, or half of `max_chars` when that is less). Nothing else can be set. An unknown strategy or key, a value outside its limits, or any table or top-level key other than `[chunking]` (a misspelt `[chunkin]` is caught, with a hint) stops the run before any file is read, with a message that names the line; an unquoted pattern with a dot or a slash is told to be quoted. An empty file, or one of comments, has no overrides. Changing an override re-chunks the files it matches and no others.
- **`ragnaroq convert --strategy NAME`** cuts one file with the named strategy; the plan's reason reads `override: --strategy NAME`.
- **`ragnaroq evaluate --chunking`** (`ragnaroq evaluate FOLDER --chunking QUESTIONS --out DIR`) ranks the chunks of the folder with a built-in BM25 keyword search (k1 1.2, b 0.75) for each question of a JSON Lines file, and reports where the passage that answers it lands, for 0.4's chunks and for 0.3's on the same documents (0.3's chunker is kept inside the evaluation as the baseline): hits in the top 1, 3 and 10, the mean reciprocal rank, the mean chunk length and the number of chunks. It exits 1 when an answer is held whole by no 0.4 chunk, or when a file could not be read: a missing reader library or a corrupt file is named on stderr (with the `pip install 'ragnaroq[formats]'` hint where that helps), its questions count as missing, the printed JSON and `chunking.json` have an `unread` list and `chunking.md` a "Files not read" section. A folder that does not exist prints `{"error": "<path> is not a folder."}` and exits 1 without scoring, and a question with an empty question, path or answer is refused naming its line. The reference sets are in `references/chunking/`: ten generated documents with 61 questions (the set the rules were tuned on) and five public documents with 64 questions (held out).
- **New chunk keys.** Every chunk has 12 more metadata keys, the same on every chunk: `strategy`, `parent_id`, `parent_cite`, `heading_path`, `dates`, `date_first`, `date_last`, `periods`, `references`, `terms`, `scripts` and `part_of`. `dates`, `periods`, `references` and `terms` are lists of strings, the one change to the rule that every metadata value is a scalar, so a store can filter on them. A list holds at most 50 values, and an empty one is `[""]`, because Chroma refuses an empty list. Two new chunk kinds: `definition` (a defined term and its definition, whole sentences) and `summary` (a short description of a table: its sheet or caption, columns, rows and range). Every chunk has a parent (a section, numbered paragraph, question, table, slide or record) for small-to-big retrieval.
- **Chunks that do not cut a word or a sentence.** A paragraph is split between sentences, with the last sentence of the piece before repeated at the start of the next; a split numbered paragraph, answer or section repeats its number, question or heading instead. A sentence that holds a reference is not split. A piece under `min_chars` joins its neighbour. A heading with nothing under it is never a chunk alone, unless the document holds nothing else. A single sentence longer than the limit is cut at the last whitespace of any kind (a space, a no-break space, a tab, an ideographic space) and flagged `chunk.long-sentence`. A chunk that holds part of a line records `from_char` and `to_char` in its anchors.
- **The chunk text of a table labels each cell** with its header in `embedding_text` (`Sheet › Column: value`), while `text` stays the Markdown grid.

### Changed

- **Schema, chunk format, metadata format and manifest are `0.4.0`.** `document.json` gains `Line.level`, the heading level (1 the highest, 0 for a line that is not a heading). The readers of Word, HTML, Markdown, PowerPoint, JSON and XML set it. For a PDF it is worked out when the document is chunked, from the `font_size` of the lines marked as headings, so a PDF read by 0.3 gains levels without being read again. A 0.1 to 0.3 `document.json` still loads and is restamped `0.4.0`.
- **`CHUNKING_VERSION` is `1`.** A file's metadata, plan entry and chunks are a function of its `document.json`, `chunk_chars`, the override that applies to it and `CHUNKING_VERSION`; that is its chunking key in the manifest. Same folder and settings give byte-identical `metadata.json`, plan files and chunks.
- **The reading key no longer holds the package version or `chunk_chars`.** In 0.3 both did, so an upgrade, or a change of chunk size, read every file again, OCR included. Now it holds a reading version for each format, raised only when that format's reading changes. A change of `chunk_chars` or of an override re-chunks a file from its stored `document.json` without reading again.
- **Upgrading a 0.3 index reads no PDF, xlsx or csv again** when the settings are the same. The other formats are read again once, because their readers now set `Line.level`; they need no OCR unless they hold pictures with no alt text or caption, which are read by OCR again when engines are installed. Every chunk changes (new format, new keys, new strategies), so the first run's `changes.json` lists nearly every chunk and a vector store must embed the whole folder again; README has an "Upgrading from 0.3" section (now in docs/upgrading.md).
- **`changes.json`** also lists re-chunked chunks: a chunk that keeps its id in a file whose chunking changed is in `chunks_changed`; one whose cut changed has a new id, so the old id is in `chunks_removed` and the new one in `chunks_added`.
- **Chunks are cut by strategy.** A paragraph is no longer left whole however long it is, and a document's `kind` and `strategy` are in each chunk's metadata. A PDF table is still one chunk.
- **`ragnaroq.toml` errors name their line**, for a TOML syntax error as well as for a wrong key or value, and any table or top-level key other than `[chunking]` is an error: a file that also holds another tool's settings is refused.
- **`--chunk-chars` must be a whole number from 200 to 4,000**, the range of `max_chars` in `ragnaroq.toml`, and is refused before any file is read. A 0.3 command that passes a value outside it must change it. The library refuses `max_chars` and `chunk_chars` below 1.
- **Sentence ends** now include the Chinese, Japanese, Arabic and Urdu full stops and question marks (`。！？｡؟۔`), which need no space after them, also after a closing quote or bracket (`」』）`), and a `.` followed by a space and a letter without case (Hindi, Tamil, Hebrew, Thai) ends a sentence; a lower-case follower still does not. A sentence longer than the limit is cut at the last whitespace of any kind, not only an ordinary space, so a word is no longer cut at a no-break space, a tab or an ideographic space.
- **`convert --out PATH`** where `PATH` is an existing file prints the error JSON and exits 1, not a traceback. The message for a file of an unsupported format lists every accepted extension (`pdf`, `docx`, `xlsx`, `pptx`, `html`, `htm`, `xhtml`, `md`, `markdown`, `json`, `xml`, `csv`, `tsv`).
- **The sdist carries the tests**, their data (`tests/golden`, `tests/fixtures`), `docs/`, `references/`, `schemas/` and `CHANGELOG.md` (`MANIFEST.in`, about 1.3 MB), and its tests run from the unpacked archive. The test job and the release build job of CI time out at 30 minutes.
- **A table, PDF or not, is never cut by script.** Its chunks, and its summary chunk, list every script of its cells (`scripts` is `Deva+Latn` for a table in Hindi and English). Text is cut into runs by each line's dominant script, and a heading belongs to the run that follows it, so a heading-led chunk may name two scripts. A heading that trails the last run, because nothing follows it, joins that run, and that chunk may name two as well. A chunk cut from a line that holds two scripts names both, because a line is one run (see Known limits).
- **No strategy loses a heading-only section** (a heading with nothing under it before the next heading of the same or a higher level, a slide with only a title). It leads the next piece, or trails the last one when nothing follows.
- **Doubtful lines stay in chunks, as in 0.3**; blocked and excluded lines do not. Each chunk's `status` and `rules` say what it holds.

### Fixed

- **Amounts.** A word that ends in `rs` or another currency word no longer starts an amount: `years 5` and `users 100` are not rupees. The scale words `thousand`, `lakh`, `crore`, `million`, `billion` and `trillion`, the suffixes `k`, `m`, `mn`, `bn` and `cr`, and `lakh crore` are valued (`$3 M/yr` is 3,000,000, `$5 bn-plus` is 5,000,000,000). A letter scale set apart from the figure is not a scale before `&` or `_` and a letter or figure (`USD 20 M&A` is 20), a single `K` or `M` is not one before a hyphen and a figure or a capital (`$50 K-12` is 50, `$5 M-Pesa` is 5), and `mn`, `bn` and `cr` are not before a hyphen and a figure; `$10 M-led` keeps its scale, and so does `$50 K-pop`, which reads as 50,000. A currency word after a figure that already has one starts the next amount: `Rs 5 cr. Rs 6 cr.` is two amounts. A number of over 30 digits is not read as an amount or a percentage, so one odd file no longer stops an index run (the entry could not be read back).
- **References.** Dotted and hyphenated numbers stay whole: `section 3.2`, `section 80-IA`, `80IA(1)` and `Circular No. 3/2026-27` are one reference each, not their first digit. The `references` of chunks of documents with such references change.
- **Dates and periods.** A month, a day and a year with nothing between them (`May 15000`) is not a date. Only `H1` and `H2` are half-years (`H3`, `H4` are not periods). A calendar year (`2026`) has the value `2026-01-01/2026-12-31`; the `periods` values of chunks change.
- **No cut word beside a long anchor.** A question, heading or number is repeated on a later piece only when the room it leaves holds the widest word of the text and at least 12 characters; before, a long question or heading with a few characters of room was repeated on every piece and cut words in the answer under it, making hundreds of chunks from a few hundred bytes.
- **A failed file has no `metadata.json`**, and a stale one from an earlier run is removed when a file goes from `ok` to `failed`. The file worker no longer prints a traceback before the error JSON when a file is too big for `--page-memory-mb`.
- **Tests.** The tests that compare a large input with a small one take the fastest of three or more runs of each, with bounds that a linear implementation stays well under on a loaded machine. The word gate fails a cut inside any word, number or address (`1,200`, `e-mail`, `12.5`), a gate fails when any text of a document is in no chunk, and the two-runs gate runs in two interpreters with different hash seeds. The PDF reading golden compares numbers to two decimals.

### Measured

Questions were written by hand; a question counts as answered when a chunk of the right file holds the passage that answers it, whitespace aside. The same test is used for 0.3's chunks and 0.4's.

On the 61 questions of the generated documents, the set the rules were tuned on (`references/results/2026-11-27-chunking-generated.md`):

| Chunker | Top 1 | Top 3 | Top 10 | MRR | Mean chars | Chunks |
| --- | --- | --- | --- | --- | --- | --- |
| 0.3 | 40 (66%) | 51 (84%) | 58 (95%) | 0.764 | 429 | 117 |
| 0.4 | 44 (72%) | 57 (93%) | 60 (98%) | 0.830 | 614 | 86 |

On the 64 questions of the held-out public documents, scored once, after the rules were frozen (`references/results/2026-11-27-chunking-public.md`):

| Chunker | Top 1 | Top 3 | Top 10 | MRR | Mean chars | Chunks |
| --- | --- | --- | --- | --- | --- | --- |
| 0.3 | 38 (59%) | 51 (80%) | 58 (91%) | 0.701 | 609 | 484 |
| 0.4 | 43 (67%) | 53 (83%) | 60 (94%) | 0.760 | 580 | 541 |

The gate was that, on the held-out documents, 0.4's mean reciprocal rank and top-3 hits are at least 0.3's. It holds: MRR 0.760 against 0.701, and 53 questions in the top 3 against 51. The held-out score was taken once, and the questions were committed before the strategies were written. The PDF reading numbers do not move, because reading did not change.

### Known limits

- **PDF tables are one piece, not cut into rows.** A PDF's lines are not matched to its table's cells, so a PDF table is one chunk (with a summary chunk) however long it is. Tables of other files are cut into groups of rows.
- **No LangExtract fields and no second opinion yet.** Issuer, parties, entities, topics and the document's own type need a language model, and so does the model's second opinion on the plan. Both are the next release. `metadata.json` holds what rules can find and ground.
- **The held-out documents are committed, not fetched**, so no command downloads them. Two things differ from the design: Publication 501 (`p501`) is the HTML edition (the PDF's two columns are read interleaved), and Revenue Procedure 2024-40 stands in for a section of the US Code, which could not be reached. See `references/chunking/README.md`.
- **Two held-out questions are answered by neither chunker.** Their answers are table rows written as running text in a PDF (`Heads of Households (§ 1(j)(2)(B)) $22,500`), while a table chunk's text is a Markdown grid, so no chunk holds the passage whole. Both chunkers hold the row. `evaluate --chunking` exits 1 on that set for this reason.
- **Two windows in packing.** An anchor (a number, question or heading) is repeated on a later piece only when the room it leaves beside the text holds that text's widest word and at least 12 characters; otherwise it is not repeated, the first piece is packed to `max_chars` after it, and later pieces lack the anchor. A sentence that holds a reference may be stretched up to 1.5 times the room that is left, and may take the sentences after it up to that stretch. No text is lost or cut in either.
- **An anchor with little room makes small pieces.** When an anchor leaves a room near the 12-character floor, each piece of the text under it holds one word or two and repeats the anchor, so the count of chunks grows with the text under the anchor, without a bound. A 286-character question at `max_chars` 300 (room 12) gives 75 chunks for an answer of 80 words, 495 for 500 words and 1,995 for 2,000 words, which is 590,000 characters of chunk text from a 17,000-character file; a 285-character heading under `sections` gives 40, 250 and 1,500. A long answer or section under a very long question or heading gives hundreds or thousands of chunks. Give that file a larger `max_chars` in `ragnaroq.toml`, or shorten the heading or question.
- **A split numbered paragraph or answer may leave out its repeated number or question** on a piece whose first sentence fits alone but not beside it.
- **Some chunks run over `max_chars` by their lead.** A piece that holds its lead (carried headings, or the number, question or heading a split piece repeats) with its first sentence, when that sentence does not fit beside it; headings carried onto a table piece; and headings that trail the last piece when nothing follows them. Each is over by its own length and no text is lost.
- **`single` may exceed `max_chars`.** It takes a document under 1,500 characters whole, so with `max_chars` of 1,200 a document of 1,300 characters is one chunk.
- **A chunk's `scripts` is the scripts of the whole lines it touches.** It is the union over the whole lines the chunk is cut from, not of the chunk's own characters, so an English paragraph with one Hindi word is `Deva+Latn` on every piece of it, and a repeated anchor in another script (a question or heading) is not counted. A line holding three scripts gives a chunk that names three.
- **Sentence ends.** A single capital letter before the full stop is read as an initial (`plan B. Next` is one sentence), `etc.` never ends a sentence, and dotted acronyms (`U.S. Government`) can give a false break. Nothing is lost or cut.
- **Markdown table summaries** cite a single-line range as `lines 5–5–lines 8–8` (as in 0.3).
- **Ordered-list numbers of Markdown and HTML are not kept**: the readers drop the `1.` of a Markdown list and the number of an HTML `<ol>`, so such a document is not detected as `numbered`, and its clauses are chunked as prose or sections without their numbers, which a citation needs. A `(1)` or `1.` typed in the text is kept. Planned for 0.5, because a reader change would alter chunk text.
- **A plain `X means …` sentence is read as a definition** (`Silence means consent.` gives the term `Silence`), so it becomes a `definition` chunk and a glossary entry.
- **The finders have gaps.** `5th of January 2026` is not a date; a date written with a hyphen, slash or dot between day, month and year in words (`5-May-2026`) is not read; an Act name after a capitalised sentence-initial word takes that word (`Under Income-tax Act, 1961`); an `A$` or `C$` amount and a number of over 30 digits get no value. A range written with a hyphen or en dash, spaced or not, before a figure or a second currency (`Rs 5-10 lakh`, `Rs 5 - 10 lakh`, `$5-$10 million`, `Rs 5 - Rs 10 lakh`) gives its first figure no value; the second keeps its own (`$10 million` is 10,000,000). A range written with `to` is not guarded: `Rs 5 to 10 lakh` reads as Rs 5, without the scale. A dash that does not start a range does not change the value (`$5-off` is $5), and a dash, spaced or not, before a figure that is not a range (`Rs 500 - 2 items`, `Rs 500-2 items`) gives no value. A dot-grouped number is read as a decimal when exactly three digits follow the dot and nothing follows them (`Rs 5.000` reads as 5, `Rs 1.234` as 1.234); with more groups or a comma after it (`1.000.000`, `1.000,50`) it gets no value.
- **`ragnaroq convert` saves the pictures of a file that is not a PDF but does not OCR or describe them**, as `ragnaroq index` does when engines are on.
- **Only the HTML reader records table captions**, so only an HTML table's summary names its caption.
- **`ragnaroq index` stays POSIX-only** (Linux and macOS); it does not run on Windows. `ragnaroq convert` works anywhere.
- From 0.3: charts, PDF images, and the old `.doc`, `.xls` and `.ppt` are not read; see the 0.3.0 entry below.

## 0.3.0 — 27 November 2026

Folders and formats. `ragnaroq index ./folder` reads a folder of mixed files and writes `.ragnaroq/`, ready for a vector database. The PDF engine and its numbers are unchanged.

### Added

- **`ragnaroq index`.** It reads every supported file and writes `.ragnaroq/` inside the folder: `manifest.json`, `changes.json`, `chunks.jsonl` for the whole folder, and for each file `document.json`, `document.md`, `chunks.jsonl` and `images/`. The originals are never changed. A second run reads only files whose content, reader or settings changed, and deletes the output of removed files. Exit code `1` when any file failed, `2` when anything needs a person, else `0`. One file's failure never stops a run.
  - **Status per file:** `ok`, `review`, `failed` or `skipped`. A file is `review` when a line, table or image is not accepted, or a flag on the file or a part says something was not read or not read with certainty; `image.tiny-skipped`, `docx.headers-footers` and `pptx.footers` only inform. A table whose cells are all accepted needs no person. PDFs count as before.
  - **POSIX only in 0.3** (Linux and macOS). On Windows it exits `1`.
  - **Skipped, and listed with the reason:** hidden files and folders, symbolic links that lead outside the folder, empty files, files over 100 MiB, and files of a type it does not read.
  - **Private:** `.ragnaroq/` folders are `0700` and files `0600`. A run that is killed may leave one private `ragnaroq-*` folder in `TMPDIR`.
  - **Options:** the options of `convert` (`--ocr`, `--lang`, `--dpi`, `--exclude-script`, `--chunk-chars`, `--trust-native`, `--same-letters`, `--page-timeout`, `--page-memory-mb`, `--third-reader` and its model options, `--easyocr-models`), `--fresh`, `--file-timeout`, and `--max-cells` (the most cells or lines read from a file that is not a PDF, 200,000 by default). Every option that changes a file's output makes it be read again.
- **Readers for Word, Excel, PowerPoint, HTML, Markdown, JSON, XML and CSV.** Each writes the same `document.json`, with a location suited to its file: paragraph or table cell, sheet and cell, slide and shape, element path, line range, JSON pointer, XML path, row and column. Every anchor has a short citation (`Rates!C7`, `¶18`, `slide 4, Title 1`, `lines 40–42`). Detection is by content first. JSON, CSV and XML are in the core install; the others need the new extra `ragnaroq[formats]`.
  - Excel shows cells as Excel does (`5%`, `₹1,50,000`, a time rounded to the second or to the fraction shown, so `0:59:59.9999` is `1:00:00`), and keeps the stored value, formula and format in `Line.value`. Hidden sheets, rows and columns are left out, with a flag. A formula with no stored value is flagged `xlsx.no-cached-value`; a number format it does not know is flagged `xlsx.format-unknown`. Cell comments are left out, flagged `xlsx.comments`. Shapes and text boxes on a sheet are flagged `xlsx.shapes-not-read`, and a chart sheet `chart.not-read`. A picture's alt text is its description.
  - Word tracked changes are read as accepted, flagged `docx.tracked-changes`. Comments are left out, flagged `docx.comments`. Footnotes, endnotes and PowerPoint speaker notes are kept, each at its own anchor. A table nested in a Word cell is read into that cell, so its text is in the table's chunk and in `document.md`.
  - CSV is read as UTF-16 with a byte-order mark, else UTF-8, else Windows-1252 (flagged `encoding.guessed`). A duplicate JSON key is flagged `json.duplicate-key`; the last wins.
- **Images.** Every image in those files is saved under `images/`, in its own format when a browser can show it, and appears in `document.md` where it sits and as a chunk of its own (`kind` `image`). Its description comes from the file's caption or alt text, otherwise from the text OCR finds in it, read by the same two-reader rules as a scanned page. An alt text that only says a picture is there ("Picture", which openpyxl writes on every image, "Image 3", "Figure 2") or is a file name or path ("chart.png", which python-pptx writes) is not a description, so the image is read by OCR; in Word, PowerPoint and Excel the picture's title is used when its alt text is generic. Images under 32 by 32 pixels are not saved, and a flag counts them. An image with no description is flagged `image.no-description`. Word VML pictures and the preview of an embedded object are figures too (the object is flagged `docx.object-not-read`), and a linked picture in Word or PowerPoint is a figure with no file, flagged `image.linked-not-fetched`. Each picture in a Word group or drawing canvas is a figure of its own, with its own alt text or, without one, the group's; Word SmartArt is flagged `docx.smartart`, and a chart inside a group is flagged without losing the group's pictures.
- **Model-written descriptions, optional.** The new extra `ragnaroq[describe]` with `--describe-images`, `--describe-models` and `--describe-download` asks SmolVLM-500M-Instruct (Apache-2.0, a pinned revision, checksummed, no remote code) for one sentence per image. It is off by default. The download is about 1 GB, and a description takes about 7 seconds an image on 4 CPUs. The sentence is a label marked "(model)", never in `text`, and never changes a status. It is kept only if it is a whole sentence of three or more words and every number, currency, percent, date, negation, month and scale word in it appears in the image's OCR text. Claims about structure ("a table with 31 rows") are not checked.
- **`changes.json`**, for keeping a vector database in step: `chunks_added`, `chunks_changed`, `chunks_removed`, and `reset`. A store upserts added and changed, and deletes removed. On `reset` (no usable last run), it drops every chunk not in `chunks.jsonl`. [docs/vector-databases.md](docs/vector-databases.md) shows Qdrant, Chroma, Pinecone and pgvector.
- **A demo folder**, `references/demo/`, of awkward files with hand-written answer keys, and a scoring mode in `ragnaroq evaluate` for them: a folder with `*.expected.jsonl` files is scored by anchor. Every exact-format file scores `ok`.
- **Safety for files you did not choose.**
  - Each file is read in an isolated worker, with a time limit (`--file-timeout`, 120 seconds by default) and a memory limit (`--page-memory-mb`, 2,048 MB). A failed file is read again when its limit is raised.
  - Zip-based files are checked for unpacked size and entry count before anything opens them.
  - XML is read with defusedxml, so a file with entities or a DTD is refused (`xml.entities`).
  - Cutting a table into chunks takes time and memory in step with its cells, not the area it spans. A 5 KB sheet with a long `A1` and one value in `XFD1048576` took two minutes to cut, and one note in `XFD1` above 2,000 values made 2,000 chunks of 190 KB each; both now take milliseconds.
  - A file over the cell limit (`--max-cells`, 200,000) is read up to it and flagged (`csv.line-limit`, `json.line-limit`, `xml.line-limit`, `xlsx.cell-limit`, …). JSON or XML nested more than 200 levels deep is refused.
  - Image paths cannot leave the file's folder, and Pillow opens only PNG, JPEG, GIF, WebP, BMP, TIFF, ICO and PPM, so Ghostscript never runs.
  - Nothing reaches the network. A remote image is kept with its URL and flagged `image.remote-not-fetched`.

### Changed

- **Schema 0.3.0.** Every line has an `anchor` (new, one type per file kind). `Page.kind` gains `sheet`, `slide` and `body`, and `Page.name` is new. `Line.box` and the page size are optional outside PDF. `Line.source` names the format. `Figure` is new: an image's id, anchor, saved path, size, description and where the description came from. A 0.1 or 0.2 `document.json` still loads, and is restamped `0.3.0`.
- **Chunks have a new shape** that loads into any vector database: a UUID `id`, `text`, `embedding_text`, `anchors` and flat `metadata` (no nulls, no nesting, the same 19 keys on every chunk, `anchors_json` capped at 20,000 bytes). Tables and images are chunks of their own. A table of a file that is not a PDF is cut into groups of rows that fit `chunk_chars`, each with the header row above it and its own id, anchors and citation; a row longer than that is a chunk alone. A table's Markdown, in chunks and in `document.md`, shows only the rows and columns that hold a cell: an empty row or column inside a sheet is left out, and the header row stays. A PDF table is one chunk, as before. `metadata.cite` is a short citation. The ids are made from the file's path, its content hash and the chunk's line ids, so they are stable for the same path, content and lines.
- **Policy 0.6.** Text from a file's own content (any source other than `native` and `ocr:*`) is accepted unless a validator flags it, because it was not read from a picture. Cells of Word, Excel, HTML, CSV and JSON tables are accepted the same way. Text read from an image follows the scanned-page rules. A model's sentence is never accepted: it is a label.
- **`document.md` escapes `\ [ ] < > &`** in text from the file, so file text cannot make an image, link, raw HTML or a comment. This is the one change to PDF output. `document.json`, chunks and evaluation are unchanged. `document.md` is for viewing, not a sanitiser: block structure (`#` headings, lists) can still render, and bare URLs become links where a viewer links them. A chunk's `text` is the file's own text, raw: escape it before you render it.

### Measured

The PDF numbers did not move. The four sets were scored again from their stored readings under the 0.3.0 code, with nothing read again, and match the 0.2.2 table: IRS 0 wrong on a number, date or negation and 1,255 lines to a person; code table 0 and 322; held-out IRS with the third reader 1 and 686 (1,126 with two readers); CBDT with the third reader 1 and 74 (134 with two readers). See [references/](references/README.md#checked-again-for-030). `evaluate`'s cache keys hold the reading format (`0.2.0`), not the schema version, so readings stored by 0.2 are still found. On the demo folder, every exact-format file scores `ok`.

### Known limits

- Charts in Word, Excel and PowerPoint, and Excel chart sheets, are not read. Each is flagged `chart.not-read`.
- Excel cell comments, shapes and text boxes are not read, and flagged.
- PDF embedded images are not extracted in 0.3.
- `.doc`, `.xls` and `.ppt` are not read.
- Remote images are not fetched: they are kept with their URL and flagged.
- Word headers and footers, and PowerPoint footer, date and slide-number placeholders, are left out, with a flag on the document.
- Hidden HTML text is read and flagged `html.hidden`.
- Equations are read as plain symbols and flagged. SmartArt, OLE objects and image fills are flagged, not read.
- Hidden Excel sheets, rows and columns are left out, with a flag.
- Two shapes on one slide with the same name share an anchor.
- `ragnaroq index` does not run on Windows.
- From 0.2: a number both readers leave out is not seen.

## 0.2.2 — 26 November 2026

Measured on Indian tax documents for the first time: two CBDT documents, Circular 7/2026 and Notification 1/2026. See [references/](references/README.md#cbdt-set-022).

### Fixed

- **"Sth January" is no longer accepted.** Both readers read "5th January" as "Sth January" and agreed, losing the date. A day holding a letter readers take for a digit ("Sth", "lst", "3Oth") before a month name is now flagged (`date.confusable-day`, policy 0.5). On all four reference sets it flags no line that was right.
- **The answer key splits words at a visible gap.** Some PDFs place the next word a space apart without drawing a space ("2." then "Violation"); the answer key joined them, and scored correct readings as wrong. A gap of a fifth of the type size now separates words. 20 of 21,909 words change across the four sets.
- **Scans with a hidden text layer are not an answer key.** Many published circulars are scanned pages with the publisher's OCR laid invisibly over them ("Government of lndia"). `reference make` now leaves such pages out.

### Measured

Every set made again under one answer key (the scans are byte-identical) and scored with the 0.2.2 rules:

| Set | Wrong number, date or negation accepted | Lines sent to a person |
| --- | --- | --- |
| IRS (0.1 set) | 0 | 1,255 |
| Code table | 0 | 322 |
| Held-out IRS, with the third reader | 1 | 686 (1,126 with two readers) |
| CBDT, with the third reader | 1 | 74 (134 with two readers) |

The third reader settled 60 CBDT lines and 440 held-out lines, none wrong on a number, date or negation. The two remaining errors are numbers both readers left out.

### Known limits

- A number both readers leave out (a list number, small print in a title) is not seen.

## 0.2.1 — 26 November 2026

### Fixed

- **A "1" read as "|" is no longer accepted.** In text read from an image, a "|" standing alone (with a space or the line's edge on both sides) is now flagged for a person (`glyph.lone-bar`, policy 0.4). It is a printed "1", "I" or "l" that both readers mistook ("January |", "| declare that"), or a box or table border read as text. Two readers often make the same mistake, so their agreement did not catch it. The text layer is not affected: a "|" there is real text.
- The third reader can still settle such a line when the two readers disagree on it ("page |" against "page 1"). Its existing checks refuse any agreed reading that keeps a lone "|", and a "|" both readers agree on goes to a person.

### Known limits

- The third reader only sees lines the two readers disagree on, and never overrules two readers that agree. A "|" both readers agree on (most often a printed "1" both misread) therefore always goes to a person, even though the model could likely read it. Letting the model settle that one ambiguous character is a possible next step, to be measured first.

### Measured

On the stored readings, with nothing read again:

| Set | Accepted with a wrong number, date or negation | Lines sent to a person | Right lines newly sent to a person |
| --- | --- | --- | --- |
| Held-out, two readers | 6 → 1 | 1,072 → 1,126 | 0 |
| Held-out, with the third reader | 6 → 1 | 632 → 686 | 0 |
| IRS (0.1 set) | 0 → 0 | 1,237 → 1,255 | 0 |
| Code table | 0 → 0 | unchanged | 0 |

Every line newly sent to a person was already wrong. On the reference sets, a lone "|" never matched the answer key. The accepted-but-wrong rate on the held-out set falls from 12.5% to 10.7% with two readers, and from 11.4% to 9.8% with the third reader. The one remaining accepted error is the Schedule C title, where both readers missed the small "(Form 1040)". The held-out set had been used once for the 0.2.0 gate; this check only adds refusals, so it cannot make that result worse.

## 0.2.0 — 24 November 2026

A third reader for the scanned lines the two OCR readers still dispute.

### Added

- **A third reader.** A local model, PaddleOCR-VL-1.6, reads the crop of each scanned line that Tesseract and EasyOCR disagree on. A fixed rule then settles the line, or keeps it for a person. The line is accepted only when:
  - the model's reading matches one of the two OCR readings exactly (in the form `evaluate` scores with);
  - the validators pass;
  - no reading saw something the pair that agree missed: clearly more letters, a negation, or a number where the model wrote a layout mark such as a checkbox or `|` (omission);
  - no reading has an underscore inside a word or number (underscore);
  - the agreeing text does not share four words with the line above or below it in the same column, or the line before or after it in reading order (neighbour).

  A line that fails any check stays flagged, with `crosscheck.third-reader` and the check that held it back. Text is still never repaired: a settled line carries the agreeing OCR reader's text, and `resolution` records which readings agreed.
- **How to switch it on.** It is off by default. Install the extra, `pip install "ragnaroq[vlm]"` (install CPU-only `torch` and `torchvision` first; about 1.9 GB of model files, checked against pinned SHA-256 sums). Then add `--third-reader` to `ragnaroq convert` or `ragnaroq evaluate`.
  - `--vlm-models DIR` says where the model files live.
  - `--vlm-download` lets missing files be fetched. Without it a missing model stops the run at the start.
  - `--third-reader-budget SECONDS` limits the time it may spend on each document; lines not read stay flagged.
- **Its cost in time.** About 2.5 seconds for each disputed line on a 4-core CPU with native bfloat16 and no GPU (3.5 seconds on the 0.1 IRS set, 8.7 on the code table), and nothing for lines the two readers agree on; float32 CPUs are about 2.5 times slower. Each line is limited to 160 new tokens, which stops a model that repeats itself, and to 120 seconds, a safety net only. Readings are cached, so `evaluate` decides them again in seconds.
- **Third reader section in the evaluation report:** lines settled, how many were wrong, how many wrong on a number, date or negation, and how many each check held back.

### Changed

- **Policy 0.3**, with the third-reader rule.
- **Schema 0.2.0.** `Line.resolution` is new: the rule, the readings that agreed, and the reading whose text the line carries. `text` is the NFC-normalised `raw`, unless `resolution` names another reading. A stored 0.1.0 `document.json` still loads, and is restamped `0.2.0`.
- The comparison used to score and to match readings now lives in `crosscheck.py`, so the policy and `evaluate` use the same one.

### Fixed

- **The answer key joined words printed with no visible gap.** A label such as "20b" has its space overprinted in some PDFs, so the answer key said "20 b" while every reader read what is printed. Such words are now one word in the truth file (`reference make`). This affects scoring only, not reading.

### Measured

On a held-out set of 5 IRS documents the rule had never seen (20 references, 3,712 lines), read by Tesseract 5.3.4, EasyOCR 1.7.2 and PaddleOCR-VL-1.6, without and with the third reader:

| Measure | Without third reader | With third reader |
| --- | --- | --- |
| Lines sent to a person | 1,072 | 625 (41.7% fewer) |
| Sent to a person although right | 467 | 84 |
| Accepted by rule | 2,640 | 3,087 |
| Accepted but wrong | 330 (12.5%) | 350 (11.3%) |
| Accepted with a wrong number, date or negation | 6 | 6 |

- The third reader settled 447 lines. 20 were not exactly the answer key (spacing, punctuation, or a line box that also covers a neighbouring field's words). None was wrong on a number, date or negation.
- After the gate the neighbour check was tightened, which only holds lines back: the shipped rule, re-scored on the same readings, settles 440 lines (none wrong on a number, date or negation), sends 632 to a person (41.0% fewer than 1,072; 91 of them right), accepts 350 lines wrong (11.4%, against 12.5% without the third reader) and holds back 23 at the neighbour check.
- The first run used the 0.1 answer key and reported 6 settled lines wrong on a critical token. All were Schedule C labels printed "20b", "16b" and "16c" with no visible gap. The owner chose to fix the answer key and score again; the scans were byte-identical and nothing was read again. No rule or threshold was changed after seeing the held-out set.
- On the 0.1 IRS and code-table sets, before the build, the same rule was simulated on stored readings: lines sent to a person fell from 1,242 to about 650 (48% fewer) and from 322 to 178 (45% fewer), with no line settled wrong on a number, date or negation. The 0.1 numbers above were measured with the 0.1 answer key.

Sources, checksums and commands: [references/](references/README.md).

### Known limits

- **A "1" read as "|".** The 6 accepted lines wrong on a number, in both held-out runs, come from the two-reader rule, not the third reader. In 5, Tesseract and EasyOCR both read a "1" as "|" ("January |", "page |") and agree, so the line is accepted before the third reader is consulted. In the sixth, both missed the small "(Form 1040)" in the Schedule C title. The 0.1 result of none on the IRS set does not hold on these documents. Fixed in 0.2.1.
- The third reader covers scanned lines only, and only lines disputed by two readers. Text-layer pages and machines without EasyOCR are unchanged.
- A digit that one reader saw and the other two missed is outvoted.
- Where EasyOCR read nothing, Tesseract and the model settle the line between them.
- Negations such as "cannot", and contractions such as "don't", are not recognised as negations (this predates 0.2.0).
- Superscript digits are folded into plain digits in the two-reader comparison, so "80¹" agrees with "801" there (this predates 0.2.0).
- Pages over 16 million pixels at 300 dpi (A3 and larger; A4, Letter and Legal fit) are not read by the third reader; their disputed lines stay with a person.
- The per-line time limit and the budget are wall-clock limits, so on a slow or busy machine they can change which lines are read.
- The set is synthetic scans of IRS documents, a best case, as in 0.1.

## 0.1.1 — 23 November 2026

### Fixed

- **`convert()` failed from a script on stdin or a script with no main guard.** The page worker was started by multiprocessing's `spawn` method, which runs the caller's main script again in the worker. A script read from stdin (`python - < script.py`) has no file to run again, so the worker died. A script without `if __name__ == "__main__":` started a second conversion inside the worker, which Python refuses. Either way `convert()` raised `ConversionError`, wrongly blaming memory. The worker is now a new Python interpreter that imports ragnaroq and nothing of the caller's, so it no longer matters how the calling code is run. It is as fast as before.
- **A worker that stops now says how.** It reports its exit code or signal, and the last line it wrote, such as an import error. It suggests memory only when the worker was killed by a signal.
- Anything a library prints inside the worker goes to stderr and can no longer garble the pages sent back.

## 0.1.0 — 23 November 2026

Trustworthy PDFs: a measured number behind *accepted*, and limits for PDFs you did not choose.

### Added

- **Measuring.**
  - `ragnaroq reference make` turns born-digital PDFs into scan-like, image-only PDFs, each with a truth file of every word and its box. There are four profiles (`clean`, `low-res`, `blurred`, `tilted`) and `--pages`. The output is byte-identical for the same input.
  - `ragnaroq evaluate` reports:
    - accepted lines that are wrong, and those wrong on a number, a date or a negation;
    - right lines sent to a person;
    - character error rate, missed and invented lines;
    - a threshold sweep.

    It caches readings, re-decides them under the current rules, and `--max-critical-false-accepts` exits with code 3 for CI. See [docs/evaluating.md](docs/evaluating.md).
- **The first measurement**, on public-domain IRS forms and publications and a code-table stress test. [references/](references/README.md) holds the sources and checksums, the commands to rebuild them, and the results.
- **The code rule (policy 0.2).** In text read from an image, a code that mixes letters and digits is flagged when it holds a letter readers take for a digit (`R28CO`, `11320B`), or when it has a bracket the line never pairs (`4a)` read for `4(a)`).
- **Low-resolution scans** under 150 dpi are read at 300 instead of 200.
- **Strict mode**, `--same-letters`: two readings agree only with the same letters and digits. This is an option, not the default; see the measured trade-off in [references/](references/README.md).
- **Safety limits per page.** Pages are read in a worker process with a time limit (`--page-timeout`, 60 s), a memory limit (`--page-memory-mb`, 2,048 MB) and a character limit (200,000). A page that breaks one fails alone, flagged with the limit. `--no-isolation` reads in-process.

### Measured

These are synthetic scans of IRS documents, read by Tesseract 5.3.4 and EasyOCR 1.7.2:

| Measure | Value |
| --- | --- |
| Lines accepted without a person | 72.3% |
| Accepted with any mistake | 6.2% |
| Accepted with a wrong number, date or negation | none (5 before the code rule and low-resolution reading) |

### Known limits

- Synthetic scans are a best case: no real paper, stamps or handwriting yet.
- When readers differ by a letter, the first reader's letters are kept (`Hf you` for *If you*). Strict mode catches this at a cost; a third reader is the planned fix.
- 58% of the lines sent to a person are right.
- Tables are always flagged.
- Hindi has one reader.

## 0.0.4 — 23 November 2026

- Renamed from `pdfanchor` to `ragnaroq`: the package, the import path, the command and the engine name.
- PyPI release workflow (trusted publishing).

## 0.0.3

- EasyOCR as a second reader on scanned pages.

## 0.0.2

- Pages measured in their visible area (crop box), as PDF viewers show them.

## 0.0.1

- First working skeleton: text layer with boxes, Tesseract, cross-check, rule validators, decision policy, Markdown and chunk exports.
