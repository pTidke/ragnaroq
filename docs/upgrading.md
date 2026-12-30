# Upgrading

How to move a folder indexed by an earlier version to this one, newest first. In every case you run `ragnaroq index` on the same folder; the sections say what that run reads again, which chunks it lists in `changes.json`, and what to do in your vector database. [vector-databases.md](vector-databases.md) has the lines for each store, and [CHANGELOG.md](../CHANGELOG.md) every change of each release.

## Upgrading from 0.7.6

Run `ragnaroq index` on the same folder, with the options of your last run. That run reads, judges and cuts no file again. Nothing needs deleting first, and the format stamps stay: `document.json` stays `0.7.0`, and the chunks, the metadata and the manifest `0.4.2`.

- **How long it takes.** A folder of 110 files took 0.5 seconds. `ragnaroq index FOLDER --dry-run` says beforehand what the run would read.
- **Reading libraries.** That run reads nothing as long as the libraries that read your files keep their versions. `pip install --upgrade ragnaroq` leaves them as they are, but a new environment takes the newest ones, such as pypdfium2 5.16.1 of 26 December 2026. Every PDF is then read again, once, OCR included, and its chunks are in `chunks_changed`. The dry run says so beforehand. In a folder with 27 PDFs, the chunks came out the same to the byte.
- **Another Python.** Python 3.13 and 3.14 are supported now, beside 3.12. The first run under another one reads the CSV and JSON files again, once, since Python itself reads those. It also writes the keyword index again, because each of the three knows another version of Unicode. Run the server on the Python that indexes the folder: under another of them it gives the same answers, but reads every chunk into memory first, and `ragnaroq status` says so. A new environment takes the newest libraries too, as above.
- **Files that had failed.** A file that 0.7.6 failed over with `file.failed` or `format.unknown` is not read again by itself while it stays the same, though 0.7.7 may read it now, or say what is wrong with it. `ragnaroq status` lists such files. Edit or replace them, or leave them out for one run with `--exclude` and then run without it: that reads them and no other file. `--fresh` reads every file again, OCR included.
- **On a Mac.** The memory limit now holds there. A page or a file that needs more than `--page-memory-mb`, 2,048 MB by default, fails with `budget.page-memory`, `file.memory` or `reader.killed`, where 0.7.6 read it. A file that is in the index and has not changed is not read again for this, so you can meet it later, when a large file is edited or added. If you do, raise `--page-memory-mb`: a new value reads every PDF again, once.
- **Files whose reader was killed.** One that is no PDF is now read again when you raise `--page-memory-mb`. One that 0.7.6 or an older version left so after a second try stays as it is, until it changes or is left out for one run as above.
- **Servers and searches of an older version.** 0.7.6 and 0.7.7 read each other's index, the keyword index and the vector index among it, and give the same answers. No server needs a restart.
- **What `changes.json` lists.** Nothing, unless the folder changed too.
- **Your vector database.** Go on as before.
- **Your own code.** A failed file can name other rules than it did: `pptx.invalid`, `xlsx.invalid`, `file.zip-invalid` and the new `xml.encoding`, where it was `file.failed` or `format.unknown`. A line of a JSON file can have the new flag `json.half-character`.
- **Names.** The names model is asked nothing again, and the vector index stays as it is.
- **Going back.** Run the `ragnaroq index` of 0.7.6: in that folder 0.7.6 read nothing, in 0.5 seconds, listed nothing, and wrote the same chunks. It keeps what 0.7.7 made of the files that 0.7.6 could not read.

## Upgrading from 0.7.5

As from 0.7.6 (above): that run reads, judges and cuts no file again. 0.7.6 brought these changes, too:

- **How long it takes.** A folder of 110 files took 0.5 seconds.
- **Files that need a person.** You can now settle what a run leaves for a person, in `ragnaroq-review.toml` ([`ragnaroq review`](commands.md#ragnaroq-review)). Until you write that file, every verdict is the one that you had, and the run exits as it did.
- **Servers and searches of an older version.** 0.7.5 and 0.7.6 read each other's index, the keyword index and the vector index among it. A server of 0.7.5 goes on with the right answers, also in a folder with decisions. Restart it to have `list_documents` take less memory: 0.25 GiB in a folder of 20,000 files, where it took 8.3. Do not let 0.7.5 index a folder with decisions in turn with 0.7.6, since 0.7.5 judges its files again without them.
- **What `changes.json` lists.** A run that finds new entries in `ragnaroq-review.toml` lists their files in `changed`, and each chunk of those files in `chunks_changed`, or in `chunks_added` or `chunks_removed` where a decision moved the cut.
- **Your vector database.** Go on as before. After a decision, some of the chunks that are listed have another `status`, and others are what they were. Embed again only those whose `embedding_text` differs ([Payload-only updates](vector-databases.md#payload-only-updates)).
- **Your own code.** Where a person decided, a reading in `document.json` can have the `source` `person`, a line can be `excluded` as `person.unreadable`, and flags can begin with `person.` ([What a person decided](output.md#what-a-person-decided)). The JSON of `ragnaroq status` has the new keys `decisions` and `decisions_error`.
- **Going back.** Run the `ragnaroq index` of 0.7.5: in that folder 0.7.5 read nothing, in 0.6 seconds, listed nothing, and wrote the same chunks. In a folder with decisions, take `ragnaroq-review.toml` away and run the `ragnaroq index` of 0.7.6 once more first, which took 1.8 seconds, or give 0.7.5 `--fresh`, which reads every file again, OCR included. With either, 0.7.5 gave the chunks that it had given at first, to the byte. With neither, it judges those files again but goes on leaving out the lines that a person left out, and does not say so.

## Upgrading from 0.7.4

As from 0.7.5 (above): that run reads, judges and cuts no file again. 0.7.5 brought these changes, too:

- **How long it takes.** A folder of 110 files took 0.8 seconds. The keyword index is written again, once, which takes 5 to 7 seconds for 50,000 chunks.
- **What a search gives.** A text that stands in several places under the same headings, as in copies of a file, is one hit, and names the others ([Copies and repeated text](serving.md#copies-and-repeated-text)). So `k` hits are `k` different texts, and hits that a copy kept out come in. Where a script counts on a hit for each copy, give `--all-copies`, or `all_copies=True` in Python. The server's `search` has no such argument.
- **Servers and searches of an older version.** Restart every server with the new version, together with the runs that index its folder. 0.7.4 and 0.7.5 read each other's index, and each gives the answers that it gives on its own, but neither uses the other's keyword index: it reads every chunk into memory instead. Over 50,000 chunks a search then took 5 seconds and 940 MiB, where it took half a second and under 90 MiB. Do not let both index the same folder in turn, since each writes the keyword index anew.
- **Your vector database.** Go on as before. It holds the chunks of every copy, as it did: [Showing a repeated text once](vector-databases.md#showing-a-repeated-text-once) has the lines that fold its hits.
- **Your own code.** A hit has the new field `also_at`, in Python and in the JSON of `ragnaroq search`. The answer of the server's `search` has `also_at` and `also_at_more` in the hits that need them. `total` counts the chunks searched, every copy among them, as before.
- **Going back.** Run the `ragnaroq index` of 0.7.4: in that folder 0.7.4 read nothing, in 0.8 seconds, listed nothing, and wrote the same chunks. Until it has run, its searches read every chunk.

## Upgrading from 0.7.3

As from 0.7.4 (above): that run reads, judges and cuts no file again. 0.7.4 brought these changes, too:

- **Servers and searches of an older version.** Restart every server with the new version, together with the runs that index its folder. 0.7.3 cannot read the manifest of a folder that holds copies, two files with the same content, or a page that shows pictures and that 0.7.4 has read: its `ragnaroq search`, `ragnaroq status` and `ragnaroq serve` stop with an error. A server of 0.7.3 or older that is running does not stop there: it goes on answering from the chunks that it had, and does not say so. A folder with neither 0.7.3 reads as before, so a server that was not restarted seems to work, until the first copy is in its folder or the first such page is read. From 0.7.4 on, a server that cannot read the new index says so in every answer ([The tools](serving.md#the-tools)).
- **Pages that show pictures.** A Markdown file or a web page is now read again when a picture that it shows changes ([Pages and their pictures](commands.md#pages-and-their-pictures)). 0.7.3 did not record what the pictures were, so this run does not see that one changed before it, and a page comes under the new rule only once something has it read again, such as an edit. To have all of them recorded at once, use `--fresh`, which reads every file again, OCR included.
- **What `changes.json` lists.** Nothing, unless the folder changed too. A file that was renamed or moved since the last run of 0.7.3 is taken as moved by this run, and not read ([Files that moved, and copies](commands.md#files-that-moved-and-copies)).
- **Your vector database.** Go on as before: a file that moved has its old chunks in `chunks_removed` and its new ones in `chunks_added`, so a store that leaves `moved` aside is still right. To embed none of them again, take the vectors that the store holds under the old ids ([Keeping the vectors of a file that moved](vector-databases.md#keeping-the-vectors-of-a-file-that-moved)).
- **Your own code.** `changes.json` has the new key `moved`, and `manifest.json` has `duplicate_of` in the entry of a copy and `pictures` in that of a page that shows pictures, whose folder in `.ragnaroq/files/` then holds a `pictures.json`. The JSON of a run has the new count `moved` in `changes`, and that of `--dry-run` the counts `moved` and `copied`; a file that moved is no longer counted in `read`.
- **Going back.** Run the `ragnaroq index` of 0.7.3. A folder without copies, in which no page that shows pictures was read since, goes back as it is: in that folder 0.7.3 read nothing, in 0.2 seconds. In any other folder it reads every file again and lists every chunk in `chunks_added`, with `reset` `true`. In that folder with copies it took 73 seconds. Remove `.ragnaroq/manifest.json` before that run, and 0.7.3 takes over what is stored in `.ragnaroq/files/`: it read nothing there, in 0.2 seconds, and lists every chunk as added all the same. Pages whose pictures were recorded it reads again even so: in the folder of 110 files, after it was renamed, it read 2 pages and reused the other 106 files, in 0.3 seconds.

## Upgrading from 0.7.2

As from 0.7.3 (above): that run reads no file again. Upgrade a server, and every other program that reads the index, together with the runs that index its folder: 0.7.2 and older cannot read the manifest that 0.7.3 and later write, with copies in the folder or without. 0.7.3 brought these changes, too:

- **A folder that was indexed with `--trust-native` or `--same-letters`.** The files that the switch concerns are judged again, once, from their stored `document.json`, and not read: the PDFs with `--trust-native`, and with `--same-letters` every file that can hold a picture, which is all but CSV, JSON and XML. With `--trust-native` the 25 PDFs of the folder of 110 files took 1.3 seconds. Give the same switch to this run, or put it in the table `[index]` ([Settings that stay](commands.md#settings-that-stay-index)). Without the switch those files are read again, PDFs with their OCR. After this run, switching either on or off only judges them.
- **What `changes.json` lists.** Nothing, unless the folder changed too. With one of the two switches, each file that is judged is in `changed`, and each of its chunks in `chunks_changed`, though they say what they said: none of the 814 chunks that were listed differed. The file has the new keys `run`, `before` and `after`, and `moved` since 0.7.4. Its `before` is `""` in this run, because 0.7.2 recorded none.
- **Your vector database.** If it is in step with the last run of 0.7.2, apply the lists of this run as they are, and save its `after`. From the next run on, the store can see whether it missed one ([Seeing that a run was missed](vector-databases.md#seeing-that-a-run-was-missed)). No chunk that is listed only because its file was judged needs a new embedding: its `embedding_text` is the one you embedded.
- **Servers and searches of an older version.** 0.7.2 and older stop with an error at the manifest of 0.7.3 or later, in `ragnaroq search`, in `ragnaroq status` and when `ragnaroq serve` starts. A server of theirs that is running does not stop: it goes on answering from the chunks that it had, and does not say so. Restart it with the new version.
- **Commands and scripts.** `--exclude` was accepted as short for `--exclude-script`. `ragnaroq index` now takes it for a pattern of files to leave out ([Files left out](commands.md#files-left-out---exclude)), so write `--exclude-script` out.
- **Your own code.** `convert()` raised `ConversionError` for a file that is not a PDF, and now reads it. `index`, `IndexReport` and `FolderError` can be imported from `ragnaroq`. The JSON of `--dry-run` has the new count `judged`, that of `ragnaroq status` the new keys `settings` and `state_dir`, and `manifest.json` the new keys `settings` and `chunks_sha256`.
- **Going back.** Take the table `[index]` out of `ragnaroq.toml` first, which it refuses, and move an index that is outside its folder back into it, as `.ragnaroq` ([An index outside the folder](commands.md#an-index-outside-the-folder---state-dir)). Then run the `ragnaroq index` of 0.7.2: until it has run, its search, its `ragnaroq status` and its server stop with an error. It reads every file again and lists every chunk in `chunks_added`, with `reset` `true`. In that folder it took 77 seconds. Remove `.ragnaroq/manifest.json` before that run, and 0.7.2 takes over what is stored in `.ragnaroq/files/`: in that folder it read nothing, in 0.2 seconds. The files that were judged with `--trust-native` or `--same-letters` it reads all the same, and `changes.json` lists every chunk as added in either case.

## Upgrading from 0.7.1

As from 0.7.2 (above), but that run reads the Word, HTML, Markdown, PowerPoint and Excel files again, once, and reuses every other file: 0.7.2 reads text in the font Symbol, the signs of other fonts with codes of their own, and lowered numbers and fractions in another way ([CHANGELOG.md](../CHANGELOG.md)). 0.7.2 brought these changes, too:

- **How long it takes.** Seconds, or minutes for a large folder: those files are read without OCR, but for the pictures in them. A folder of 110 files, 79 of them of those formats, took 3 seconds. `ragnaroq index FOLDER --dry-run` says beforehand which files the run would read. Until the run ends, search and the server use the chunks they had. If it is interrupted, the next run goes on with the files that it did not come to.
- **What `changes.json` lists.** Each file that is read again is in `changed`, and each of its chunks in `chunks_changed`, or in `chunks_added` or `chunks_removed` where the cut moved. Few of them differ: those with text in the font Symbol (`5 μg`, where 0.7.1 gave `5 mg`), with a sign of Wingdings or of another font with codes of its own, with a lowered number beside a digit (`log₂8`, where 0.7.1 gave `log28`), with a fraction right after a whole number, or with a raised number before a slash. In that folder 972 chunks were listed, none was added or removed, and 6 differed.
- **Your vector database.** Embed and upsert `chunks_added`, delete `chunks_removed`, and embed again only those of `chunks_changed` whose `embedding_text` is not the one you embedded ([Payload-only updates](vector-databases.md#payload-only-updates) has the lines).
- **Files that now need a person, and files that no longer do.** A Word or PowerPoint file with text typed in Wingdings, or in another font with codes of its own that is not Symbol, goes from `ok` to `review`: the sign was read as a letter, and is now written as `�` on a line that is flagged `docx.symbol` or `pptx.symbol` ([Limits](limits.md#other-files)). So a run can exit `2` on a folder where the last one exited `0`. A Word file whose only such symbols are of Symbol, and that the table reads, goes from `review` to `ok`.
- **Files that had failed.** An HTML or Markdown file that failed over a picture link that names a folder is read by this run, and so is a Word, Excel, PowerPoint or HTML file that was called invalid when there was no memory for it. A PDF that failed over one of the three kinds of page that 0.7.2 reads is read again only with `--fresh`: the version of the PDF reading is not raised for them, so that no folder reads every PDF again.
- **A killed run.** The next run takes over the files that a killed run finished, also in a first index of the folder and for new and changed files, and reports them as `reused` ([Architecture](architecture.md)). A `manifest.json` that is removed by hand, with `.ragnaroq/files/` left in place, no longer makes every file be read again: `--fresh` does.
- **Names.** With `--semantic`, the names model is asked again only about a file whose text it would now read otherwise. Every other file keeps the answer that the model gave.
- **Search.** The run writes the keyword index again. Where the folder has a vector index, add `--embed`: only the texts that changed are embedded again.
- **Going back.** 0.7.1 reads every file again, once, and lists every chunk as added, also when the manifest is removed first. Until it has, its search, its `ragnaroq status` and its server stop with an error, as those of 0.7.2 do.

## Upgrading from 0.7.0

As from 0.7.1 (above): the same files are read again, once, and nothing else is. 0.7.1 brought these changes, too:

- **What else differs in the chunks.** Those with a raised number right after a word or a number (`5,000¹`, where 0.7.0 gave `5,0001`), with Word's hyphen that never breaks (`FY 2024-25`, where 0.7.0 gave `FY 202425`), with its tab to a fixed place or with one of its symbols. A folder of 105 files that 0.7.1 upgraded listed the 966 chunks of its 74 files of those formats: none was added or removed, and 5 differed.
- **Files that now need a person.** A Word file with a symbol that Word takes by its code from Wingdings, or from another font with codes of its own that is not Symbol, goes from `ok` to `review`: 0.7.0 left the symbol out, and it is now written as `�` on a line that is flagged `docx.symbol` ([Limits](limits.md#other-files)). A symbol of Symbol is read, and its line is accepted.
- **Excel.** Reading a sheet takes about as long as it did. Where every cell of it holds formatted text, up to a fifth longer was measured.
- **Going back.** 0.7.0 reads every file again, once, and lists every chunk as added, as 0.7.1 does.

## Upgrading from 0.6.2

As from 0.7.0 (above), but that run reads every file again, once: 0.7.0 reads PDFs in another way, and the check of dates, which judges the text of every format, changed too. The chunks, the metadata and the manifest keep their format, `0.4.2`; `document.json` becomes `0.7.0`. 0.7.0 brought these changes, too:

- **How long it takes.** As long as the first index of the folder did: PDFs are read with their OCR cross-check, other files without OCR, but for their pictures.
- **What `changes.json` lists.** Every file is in `changed`, and every chunk in one of three lists: under `chunks_changed` when its id is there before and after, else in `chunks_added` or `chunks_removed`. The chunks of files other than PDFs are the same as before, unless they hold a raised digit such as a footnote mark, or what 0.7.1 and 0.7.2 read in another way (above). Of PDFs, most chunks change, and many have a new id. A folder of 108 files that 0.7.0 upgraded had 695 chunks of other files, all the same to the byte, and 854 of PDFs: 161 were the same, 327 changed under the id they had, and 355 new ones took the place of 366.
- **Headers, footers and page numbers** of PDFs are no longer in the chunks. If you search for what they say, keep them with `--keep-furniture` ([Options](commands.md#options)).
- **Names.** With `--semantic`, the names model is asked again only about a file whose text it would now read otherwise, as in many PDFs. Every other file keeps the answer that the model gave.
- **Search.** The run writes the keyword index again. Where the folder has a vector index, add `--embed`: only the texts that changed are embedded again.
- **Your own code.** In `document.json`, a line's `excluded` can now say `furniture:header`, `furniture:footer` or `furniture:page-number`, its `source` can be `pdf-form`, and several fields are new ([The files of a document](output.md#the-files-of-a-document)). A document of an older release still loads.
- **`ragnaroq evaluate`** reads every PDF again, too: it no longer uses the readings that an older release left in its cache.
- **Going back.** 0.6.2 reads every file again, once, and lists every chunk as added. Until it has, its search, its `ragnaroq status` and its server stop with an error at the manifest. So upgrade a server together with the runs that index its folder.

## Upgrading from 0.6.1

As from 0.6.2 (above): every file is read again, once. 0.6.2 brought these changes, too:

- **What was left unread is tried again.** A file with a page that failed, or whose OCR ran out of time, is [read once more](commands.md#what-was-left-unread) by the run after the one that left it.
- **Options.** An option reads again only the files of the formats it concerns. 0.6.1 read every file again.
- **Search.** `ragnaroq index` writes the keyword index, `.ragnaroq/index/keyword.sqlite` ([Search and serve](serving.md#the-keyword-index)). A server keeps the files that it answers from open, so do not `cp` an index from another machine onto the one that it serves: copy it beside the old one, then rename it ([why](serving.md#the-keyword-index)).
- **Memory.** Up to four pages or files are read at once, and each may use up to `--page-memory-mb`: over A4 scans, 1.3 GB in all where 0.6.1 took 0.5 GB. A machine or container with less than 2 GB reads fewer at once, one for each 512 MB. `--jobs 1` reads one at a time, as 0.6.1 did ([Options](commands.md#options)).
- **An OCR engine, third reader or describer of your own,** in Python, is called as before: page after page, in the thread that called. With such a one everything is read with one job. Its class gains the speed when it says `parallel`: `True` when it can be called several times at once, `False` when it can be called from any thread, but only once at a time, and then no other OCR runs beside it.
- **Going back.** 0.6.1 reads every file again as well, from nothing, with `reset` `true` and every chunk in `chunks_added`. Its search and server stop with an error until it has.

## Upgrading from 0.6.0 or 0.6.0.post1

As from 0.6.1 (above), and the chunks of Markdown files change, too: a Markdown chunk cites the lines it runs over as one range, `lines 1–7`, and a single line as `line 5`, where 0.6.0 gave `lines 1–1–lines 7–7` and `lines 5–5`. Most of them differ only in `cite` and `parent_cite`. The summary chunk of a Markdown table names the table's range of lines in its text, so its `text` and `embedding_text` change as well, as do those of a Markdown file that `ragnaroq.toml` cuts with `records`, whose chunks start with a cite. The cites in a Markdown file's `metadata.json` change the same way.

## Upgrading from 0.4.2

As from 0.6.0 (above). `ragnaroq search` and `ragnaroq serve` are new since then. They search by keyword at once; for vector and hybrid search, run `ragnaroq index ./my-folder --embed` once ([Search and serve](serving.md)). It embeds every chunk the first time and only new texts after, and changes nothing outside `.ragnaroq/index/`.

## Upgrading from 0.4.1

As from 0.4.2 (above): every file is read again, once, and the index is upgraded in place (the manifest becomes `0.4.2`). These changes of 0.4.2 come with it:

- **Chunks.** Every chunk is stamped `0.4.2`. A long definition that ran into the next one, or one that ran on past its own sentence, is cut in another place ([CHANGELOG.md](../CHANGELOG.md)), so its chunk has a new id: the old one is in `chunks_removed` and the new one in `chunks_added`. A 0.4.1 `chunks.jsonl` could hold two chunks with one id; after the upgrade no id is repeated.
- **Metadata.** A definition that ran on past its own sentence, as in a paragraph of numbered definitions, is shorter: its `text` and `line_ids`, and the `line_ids` of its entry in the folder's `glossary`, hold its own sentence. The folder's file gains `confirm` ([What the stage writes](names.md#what-the-stage-writes)).
- **Names.** With `--semantic`, every name is made again from the model's answer, because the rules that back a name changed (`BACKING_VERSION` is `2`). A name of the two shapes that 0.4.2's guards refuse ([CHANGELOG.md](../CHANGELOG.md)) becomes a proposal.
- **Settings.** A 0.4.1 `ragnaroq.toml` loads as before. A path that `[confirm]` or `[reject]` holds twice still stops the run, now with a message that names both lines when the path is written under its `[confirm]` or `[reject]` header or in a `[confirm."path"]` table; written another way, it keeps TOML's message.

## Upgrading from 0.4.0

As from 0.4.1 (above): every file is read again, once, and the index is upgraded in place (the manifest becomes `0.4.2`).

- **Chunks.** Every chunk gains the two keys `issuer` and `parties`, which hold `[""]` without `--semantic`, so every payload in your vector database changes. A store that cannot hold list values needs the filters of the two new keys planned before the load (see [vector-databases.md](vector-databases.md)).
- **Names.** Add `--semantic` to that run or a later one ([Names](names.md)). The model then reads each document's places once; from then on a run lists only the chunks whose `issuer` or `parties` change.
- **Settings.** A 0.4.0 `ragnaroq.toml` loads as before. It may now also hold `[names]`, `[confirm]` and `[reject]`.

## Upgrading from 0.3

Run `ragnaroq index` on the same folder: every file is read again, once, and the index is upgraded in place (the manifest becomes `0.4.2`). Nothing needs deleting first.

- **Chunks.** Every chunk changes: the format is `0.4.2` (14 new metadata keys, `issuer` and `parties` among them), and the new strategies cut documents in other places, so most ids change too. The first run's `changes.json` lists nearly every chunk of the folder in `chunks_added`, `chunks_changed` or `chunks_removed`.
- **Your vector database.** Apply that `changes.json` as [vector-databases.md](vector-databases.md#keeping-a-database-in-step) says (upsert what was added and changed, delete what was removed), and expect to embed the whole folder again. A store that cannot hold list values needs the filters of the new list keys planned before the load (see that guide).
- **Settings.** `--chunk-chars` must be a whole number from 200 to 4,000, as `max_chars` is: a 0.3 command that passed a value outside that range now stops with a message. A `ragnaroq.toml` is new in 0.4; one that holds any table other than `[index]`, `[chunking]`, `[names]`, `[confirm]` and `[reject]` is refused.
