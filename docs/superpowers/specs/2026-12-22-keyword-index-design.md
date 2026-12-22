# A keyword index on disk

Status: design for package S7 of the [audit's plan of action](../plans/2026-12-10-audit-plan-of-action.md), which ships in 0.6.2. The plan decided what the package does. This file decides how. Choices the plan left open are marked **(call)**.

## Intent

Every `ragnaroq search` parses all of `chunks.jsonl` and builds BM25 in memory before it answers. At 50,000 chunks that is about 6 to 11 s and 920 to 970 MiB for one question, and the server pays it again after each re-index. After S7, `ragnaroq index` leaves the counts BM25 needs in one SQLite file, and a search reads only the parts its question touches.

Target: one cold `ragnaroq search` at 50,000 chunks in under 1 s and under 150 MiB, with the ids, order, scores and `total` it gives today.

## What must not happen

- A search answers from an index that is not of the chunks in the folder.
- A score, an order or a filter differs from the in-memory search, in any bit.
- A folder that has no keyword index, or a damaged one, cannot be searched.
- An index run fails because the keyword index could not be written.
- The core install gains a dependency. `sqlite3` is in Python's standard library. Where a Python lacks it, search works as today.

## The file

`.ragnaroq/index/keyword.sqlite`, made by `src/ragnaroq/keyword.py`, a new module that both `folder.py` and `serve/` use.

| Table | Holds |
| --- | --- |
| `about` | `format` (this file's own version, `"1"`), `tokens` (`TOKENS_VERSION`, a new constant beside `tokens` in `chunkeval/bm25.py`), `unicode` (`unicodedata.unidata_version`), `chunks_sha256` (of `chunks.jsonl`), `ids_sha256` (of the chunk ids in order), and `lengths` (the word count of each chunk, 4 bytes each, little-endian) |
| `term` | for each word: the chunks that hold it and how often, as two rows of 4-byte numbers |
| `chunk` | for each chunk: its place in the file from 0, its `id`, the byte offset and size of its row in `chunks.jsonl`, the SHA-256 of its `embedding_text`, and `path`, `file_type`, `status`, `kind`, `parent_id`, `date_first`, `date_last` |
| `label` | one row for each value of `issuer`, `parties`, `references` and `terms` of a chunk; the last two casefolded, as `Filters` compares them |

At 50,000 chunks the file is 40 MB, a third of the size of `chunks.jsonl` **(call)**: plain 4-byte numbers are read in one step and need no decoder of their own.

## Writing it

`_run` puts the index in place after `chunks.jsonl` and before the folder's other files, so `manifest.json` is still the last file written. It makes the index earlier, while the new `chunks.jsonl` is still a part file: from when the new chunks are in place until the manifest is, the folder cannot be opened, and making the index of many chunks takes seconds.

- `chunks.jsonl` is hashed as it is written. When `about` already names that hash and this build's three versions, nothing is done. So a run that changed nothing costs one hash.
- Otherwise the whole index is made again **(call)**: an update in place would save about 5 s at 50,000 chunks and would need a second way to be right. The rows are read back from the file just written, one at a time, and hashed as they are read, so the index can only name the chunks it was made from.
- The database is built in a private temporary folder, then copied through the folder's descriptors into `tmp/`, synced, and renamed into `index/`. The counts are written in parts of 4 million, so that a very large folder does not need all of them in memory. A killed write leaves the last file.
- If anything fails (no space, no `sqlite3`), the run goes on, and a note says that searches will build the index in memory.

`index --embed` does not touch it. `ragnaroq index` removes nothing else from `index/`.

## Using it

`ServedFolder.open` reads `manifest.json` as today. Then it asks `keyword.open_stored(...)`, which gives a stored index only when all of these hold, and otherwise `None`:

1. `keyword.sqlite` opens read-only, it holds the tables this build writes and no others, and its `format`, `tokens` and `unicode` are this build's;
2. the SHA-256 of the open `chunks.jsonl` is `chunks_sha256`;
3. the manifest's chunk ids, in order, hash to `ids_sha256`.

With `None` the folder is loaded as in 0.6.1, with the same errors.

Both files are held open for as long as the `ServedFolder` lives. An index run replaces files by renaming, so an open folder keeps the two files it checked, whatever is written meanwhile. Something else may write into `chunks.jsonl` in place. Its size and time are therefore looked at before each row is read, and its hash when all are, and a folder whose chunks were changed in place says so instead of serving them. `fresh()` works as today.

`search`, the MCP server and `update_index` see one class. `ServedFolder` gets six methods that search and the server use, each with two bodies, one over SQL and one over the rows in memory:

| Method | Gives |
| --- | --- |
| `allowed(filters) -> list[int]` | the places of the chunks the filters let through, in order |
| `top(query, k, allowed) -> list[tuple[int, float]]` | what `BM25.top` gives |
| `row(place) -> dict` | the chunk, read by its offset and parsed |
| `place_of(chunk_id) -> int \| None` | its place |
| `near(place, key) -> list[int]` | the other chunks with the same `parent_id` or `path` that are not blocked, in order |
| `counts() -> Counter` | how many chunks each (path, status) has |

`ids` and `text_sha`, the lists that vectors are matched by, come from the `chunk` table too.

`chunks`, `by_id`, `documents` and `bm25` stay. The first use of `chunks` reads every row from the open file, and from then on the folder answers from memory, as in 0.6.1. `documents` is read when it is first asked for, from a `metadata.json` that was opened with the rest **(call)**: a search does not need it, and on a folder of many files it is large.

If SQLite reports an error while a stored index is in use, the folder reads the rows and answers from memory, and stays there.

## The scores

`chunkeval/bm25.py` stays the one place with the formula. Its parts become functions that both callers use: `idf`, `norms`, `weight`, and `best`, which adds the weights of the query's words in the query's order and picks the top `k`. The stored index gives `best` the same numbers in the same order, so the sums are the same to the bit.

## Filters

`Filters` keeps `matches`. The SQL is made in `keyword.py` from the filter's fields:

- `status`, `file_type`, `kind`: `IN`.
- `path`: the distinct paths are matched in Python by the function `matches` uses, then `IN`.
- `issuer`, `parties`, `references`, `terms`: a chunk that has one of the values in `label`.
- dates: as `matches` compares them; 0 means that a chunk names no date.

A test runs each filter, and pairs of them, both ways over the generated files, with names and statuses added, and compares the lists.

## Safety

The database is opened with `mode=ro` and `immutable=1`, so SQLite writes no journal beside it. `trusted_schema` is off, and only fixed statements with bound values are run. The file is private (0600), like the rest of `.ragnaroq`.

## Tests

`tests/test_keyword_index.py`:

- `test_the_stored_index_gives_the_scores_of_bm25`: the top 50 ids and scores for each question of `references/retrieval/tuning.questions.jsonl` over the names tuning folder, exactly equal.
- `test_filters_give_the_same_hits_as_in_memory`.
- `test_a_stale_index_is_not_used`: a changed `chunks.jsonl`, another format, another tokenizer version, another Unicode version, and a manifest that lists other chunks.
- `test_a_killed_write_leaves_the_last_index`, and the next run writes it.
- `test_a_damaged_index_falls_back_to_memory`: a cut file, a file of zeros, and damage that shows only while a query runs.
- `test_a_run_goes_on_without_the_index`: a write that fails, and a Python with no `sqlite3`.
- `test_a_run_that_changes_nothing_leaves_the_file_alone`: the same inode and time.
- `test_an_open_folder_keeps_its_chunks_through_a_new_index_run`.
- `test_the_server_answers_the_same_from_disk_and_from_memory`: each tool's JSON, over both.
- `test_search_reads_only_the_chunks_it_returns`: `chunks` is never built.

The tests of `test_serve_search.py`, `test_serve_folder.py`, `test_serve_index.py` and `test_serve_mcp.py` run as they are, apart from the one that expects a damaged `metadata.json` to stop `open`, the one that expects a search to build BM25, the one that writes into `chunks.jsonl` in place, and those that expect nothing in `index/` but vector indexes.

## Upgrade

The first `ragnaroq index` writes the file. Until then a search works as before. Nothing else changes.
