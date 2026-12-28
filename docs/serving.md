# Search and the MCP server

Once `ragnaroq index` has made a folder ready, the folder can be searched from the command line and from Python, and served to a language model through MCP (Bifröst, in [the name](name.md)). Every text a search or the server returns carries its `cite`, its `status` and its ids, so an answer can always be traced to the lines it rests on. Everything here runs on the machine that holds the folder, and nothing is sent anywhere.

```bash
pip install ragnaroq                       # keyword search
pip install "ragnaroq[formats]"            # Word, Excel, PowerPoint, HTML and Markdown files
pip install torch --index-url https://download.pytorch.org/whl/cpu   # CPU-only PyTorch first, or pip fetches the CUDA build
pip install "ragnaroq[embed]"              # a local embedding model: vector and hybrid search
pip install "ragnaroq[serve]"              # the MCP server

ragnaroq index ./my-folder --embed --embed-download   # the first time: the chunks, then their vectors (fetches the model, 134 MB)
ragnaroq index ./my-folder --embed                    # later runs embed only the texts that are new
ragnaroq search ./my-folder "when are returns due"
ragnaroq serve ./my-folder                            # for an MCP host on this machine, over stdio
```

## Search

```bash
ragnaroq search ./my-folder "deadline for the annual return" --k 5 --filter file_type=pdf --filter status=all
```

It prints each hit as its rank, `cite` and `status`, then the first 300 characters of its text, whitespace collapsed, and a line `also at:` when the same text [stands in other places too](#copies-and-repeated-text): up to three of them, and how many more there are. A note, when there is one, goes to stderr: why `auto` chose the retriever it ran, how many chunks the vectors ranked, or that the query was cut. `--json` prints the whole result instead, each hit with its whole text. A folder that is not indexed, a bad filter, a query with no word and a query that is not UTF-8 text (a byte your terminal could not decode) exit `1` with one line on stderr.

- `--k`: how many hits, 1 to 50 (10 by default).
- `--filter KEY=VALUE`: see [Filters](#filters). Repeat a key for any of its values, except `path`, `date_from` and `date_to`, which take one.
- `--retriever`: `auto` (the default), `bm25`, `vector` or `hybrid`; see [Retrievers](#retrievers).
- `--all-copies`: each place of a repeated text as a hit of its own; see [Copies and repeated text](#copies-and-repeated-text).
- `--state-dir DIR`: where the index is, when `ragnaroq index` was given one ([Commands](commands.md#an-index-outside-the-folder---state-dir)). `ragnaroq serve` takes it too. The folder itself need not be there then: a search and the server read the index only.
- `--embed-model`, `--embed-models DIR`, `--embed-download`: which embedding model's vector index to search, and where its files are; see [Embedding models](#embedding-models).

From Python:

```python
from ragnaroq import search
from ragnaroq.serve import LocalEmbedder, ServedFolder, parse_filters

folder = ServedFolder.open("my-folder")    # load once, search many times
embedder = LocalEmbedder()                 # the default model; LocalEmbedder(pin="multilingual-e5-small") for another
result = search(
    folder, "deadline for the annual return", k=5, filters=parse_filters(["file_type=pdf"]), embedder=embedder
)
for hit in result.hits:
    print(hit.cite, hit.status, hit.text)
print(result.retriever, result.note)
folder = folder.fresh()                    # before a later search: picks up a newer index, if there is one
```

A hit has the chunk's `id`, `text` (whole), `cite`, `status`, `path`, `heading_path`, `parent_id` and `kind`, its `score`, and `ranks`, its place in each ranking (`{"bm25": 3, "vector": 1}`, `None` where it has none). Its `also_at` lists [the other places of its text](#copies-and-repeated-text). The result also gives `retriever`, the one that ran, `note`, `total`, the chunks searched (those the filters let through), and `covered`, those of them the vectors ranked. A query is whitespace-collapsed and cut to its first 2,000 characters, with a note. Keep the folder and the embedder for many searches: opening the folder checks its [keyword index](#the-keyword-index), or reads every chunk where there is none, and the embedder, a `LocalEmbedder` (see [Embedding models](#embedding-models)), loads its model on the first search that embeds a query, so a new one loads it again. A search given no `embedder=` uses the default model, and keeps it for the next search while it works. A kept folder serves the index it loaded: `folder = folder.fresh()` before a search picks up a newer one; it loads again only when `manifest.json` has changed, or something was written into the files that the folder holds open, and the new load succeeds. Otherwise it keeps the last load. When that is because the folder has no index that can be read any more, such as one that a later version of ragnaroq wrote, `folder.behind` says why, and so does the `note` of every search until there is one again; else it is `None`. For an index outside its folder, use `ServedFolder.open("my-folder", state_dir="DIR")` or `search("my-folder", ..., state_dir="DIR")`. A kept folder can be used from several threads, and by processes that are forked after it was opened.

### Copies and repeated text

A folder often holds the same text more than once: a report saved in two places, or the menu of every page of a web site. A search gives such a text once, so that `k` hits are `k` different texts:

```
1. archive/notice.md, lines 1–16 [accepted]
Notice Fee The harbour fee rises to 40 dollars in May of this year. …
also at: notice.md, lines 1–16 [accepted]; sent/notice-final.md, lines 1–16 [accepted]
```

- **What counts as the same:** the same text under the same headings, whichever files it is in. The same words under other headings stay hits of their own, since "Yes, with a lamp" can answer two questions. So do texts that differ in a single character.
- **Which place is the hit:** the one that ranks best, and among equals the first in the folder. Its score and its `ranks` are those it has among all the chunks.
- **What the others are:** `also_at` has the `id`, `cite`, `status` and `path` of every other place, in the folder's order, whether it ranks or not. Look at the `status` of each: a scan of a page can be flagged where the original is accepted.
- **Filters come first.** Only the chunks that they let through are searched, folded and named. By default a blocked place is not named.
- **`--all-copies`**, or `all_copies=True` in Python, gives each place as a hit of its own, as 0.7.4 and older did, with nothing in `also_at`.

The summary chunk of a table begins with the path of its file, so that of a copy says something else and is a hit too.

## Retrievers

- **`bm25`** ranks the chunks that hold a word of the query by BM25 (k1 1.2, b 0.75) over their `embedding_text`, as `evaluate --chunking` does. It needs nothing but the core install. A word is a lower-cased run of letters and digits; there is no stemming.
- **`vector`** ranks the chunks by the cosine of their vectors with the query's. It needs `ragnaroq[embed]` and a vector index of the model.
- **`hybrid`** fuses the two rankings by reciprocal rank fusion at k = 20: each chunk scores 1 / (20 + its rank) in each ranking that holds it. A chunk the vector index does not cover yet ranks by BM25 only, and the note says how many the vectors ranked.
- **`auto`**, the default, runs hybrid where the folder has a vector index of the model and the model runs, and BM25 otherwise, with a note that says why.

A vector is used for a chunk only while its row in the index was made from the chunk's `embedding_text` as it now is, so a search never mixes new chunks with the vectors of old ones. After `ragnaroq index` without `--embed`, the chunks whose text changed rank by BM25 only in a hybrid search, and are left out of a vector search, until the next `--embed`. `ragnaroq index` says so on stderr when it leaves a vector index behind, and a search's note gives the command that brings it up to date.

## Embedding models

`ragnaroq index ./my-folder --embed` keeps a vector index of the folder's chunks in `.ragnaroq/index/`. The model runs on the CPU, offline, from files pinned to one revision and checked against their SHA-256 before they are loaded; no code from the model's repository is run.

| Model | `--embed-model` | Download | Use |
| --- | --- | --- | --- |
| BAAI/bge-small-en-v1.5 | `bge-small-en-v1.5` | 134 MB | The default, for English |
| intfloat/multilingual-e5-small | `multilingual-e5-small` | 493 MB | Text not in English |
| Qwen/Qwen3-Embedding-0.6B | `qwen3-embedding-0.6b` | 1.2 GB | A reference: what a larger model gives |

The default is `bge-small-en-v1.5`, an English model. For text not in English, choose `--embed-model multilingual-e5-small`, the one multilingual model of the candidates, and pass the same `--embed-model` to `index`, `search` and `serve`: each model keeps an index of its own, and a search looks for the index of its model. No set of text not in English has been measured. From Python the model is `LocalEmbedder(pin=...)` of `ragnaroq.serve`, with the same names as `--embed-model`; its files come from `model_dir=` or the Hugging Face cache, and `download=True` fetches the missing ones. Pass it as `embedder=` to every search, and keep it: a new one loads its model again.

The files come from `--embed-models DIR` or the Hugging Face cache. `--embed-download` fetches the missing ones, on `index`, `search` and `evaluate`. Without it, a missing file stops `index --embed` before any file is read, with a message that names the flag; a search with `auto` runs BM25 instead, with a note that names it. The server never downloads a model: its note gives the `ragnaroq index` command that fetches the files once.

The default was chosen on the tuning half of a paraphrase question set ([the tuning report](../references/results/2026-12-08-retrieval-tuning.md)) and the choices were checked once on the held-out half ([the held-out report](../references/results/2026-12-08-retrieval-heldout.md)). On those questions, worded unlike their answers, vector alone ranked better than hybrid (fused at k = 20) on the tuning set (0.598 against 0.524 MRR) and on the held-out set (0.574 against 0.513). On the generated set, whose questions share their answers' words, hybrid ranked best at k = 60, the constant when the models ran (0.877, against 0.862 for vector and 0.830 for BM25); hybrid at k = 20, the constant it ships with, was not scored on that set. Hybrid stays the default because it ranks above BM25 (0.513 against 0.425 on the held-out set); ask for `--retriever vector` when your questions rarely use the words of their answers.

## Filters

Every search can be narrowed by the chunks' metadata. Each key given must match; a key given more than once matches any of its values (except `path`, `date_from` and `date_to`, which take one).

| Key | Matches |
| --- | --- |
| `status` | `accepted`, `flagged` or `blocked`; `status=all` for every status. By default accepted and flagged: blocked text only when asked for |
| `path` | An exact path, a folder prefix ending in `/` (`notices/`), or a glob (`*.pdf`, where `*` crosses folders). One value |
| `file_type` | The file's type: `pdf`, `docx`, `xlsx`, `pptx`, `html`, `md`, `json`, `xml`, `csv` |
| `kind` | The chunk's kind: `text`, `table`, `image`, `definition`, `summary` |
| `issuer`, `parties` | Any of the names given, as the folder groups them ([Names](names.md)) |
| `references`, `terms` | Any of the references or defined terms given, whole, without regard to case. A reference may be given as a document writes it (`Section 80C`, `Notification No. 1/2026`): it is matched in the form the chunks keep (`section 80C`, `notification 1/2026`) |
| `date_from`, `date_to` | YYYY-MM-DD. The chunks whose dates (`date_first` to `date_last`) overlap the range; a chunk that names no date never passes. One value each |

On the command line they are `--filter KEY=VALUE`; in Python, `parse_filters(["KEY=VALUE", ...])` or `Filters(...)`; for the server, arguments of the `search` tool. The filters pick the chunks searched before any ranking, so `k` hits are the best of those. When no chunk passes them, a search gives no hits and its note says so.

## The tools

`ragnaroq serve ./my-folder` runs an MCP server over stdio for a host on the same machine. It opens the folder once and checks `manifest.json` before each call, so it serves a new index as soon as `ragnaroq index` has written one whole, and the last whole one while a run is writing. It writes nothing, and every tool is marked read-only. A call that fails (a folder no longer indexed, an unknown path or id, a bad filter, an argument of the wrong type) is a tool error of one line. Each tool returns one JSON object as its text.

A host starts it as a command and its arguments:

```json
{"command": "ragnaroq", "args": ["serve", "/path/to/folder"]}
```

Add `--embed-model` and `--embed-models DIR` to the arguments when the folder's index is of another model, or its files are not in the Hugging Face cache.

A host starts the server with few of your environment variables (an MCP host may pass little more than `HOME` and `PATH`). So if your Hugging Face cache is not in `~/.cache/huggingface`, because you set `HF_HOME`, `HF_HUB_CACHE` or `XDG_CACHE_HOME`, pass `--embed-models DIR`, or set that variable under `env` in the host's settings for the server. A `ragnaroq` installed in a virtual environment needs its full path as `command`.

```json
{"command": "ragnaroq", "args": ["serve", "/path/to/folder"], "env": {"HF_HOME": "/path/to/hf"}}
```

When the model's files are missing, `search` runs BM25 and its note gives the `ragnaroq index` command that fetches them. Each reason `search` runs BM25 for is also written once on stderr, where a host keeps the server's log.

When the folder has no index that the server can read any more, it goes on with the last one that it could read, and says so: in the `note` of every answer of every tool, in its errors, and on stderr, once each time it happens. The usual cause is an upgrade: a later version of ragnaroq wrote the index, and the server that is running is still the older one. The note then names both versions; upgrade ragnaroq where the server runs, and restart it. While it lasts, `search`, `list_documents` and `get_chunk` answer from the earlier index, but `get_document` reads the document as it is stored now, so its text can be newer. While a run is writing, nothing is said: the server keeps the index it has until the run ends. A run that was stopped between its last files looks the same, until the next one has run.

Started from a terminal, the server says on stderr what it serves and waits for a host; Ctrl-C stops it at once.

### `search`

Searches the chunks and returns the best `k` (1 to 50, 10 by default), best first, with `auto`: hybrid where the folder has a vector index of the model and the model runs, else BM25. Its arguments are `query`, `k`, and the filters `status`, `path`, `file_type`, `kind`, `issuer`, `parties`, `references`, `terms`, `date_from` and `date_to`, the lists as JSON lists. A query is cut to 2,000 characters, with a note.

It returns `retriever` (the ranking that ran), `note`, `total` (the chunks searched), `covered` (those the vectors ranked) and `hits`. Each hit gives the chunk's `id`, `cite`, `status`, `path`, `heading_path` (the headings it stands under), `parent_id` (its section), `kind`, `score` (higher ranks first) and `text`. A text longer than 2,000 characters is cut, ending with a note of what is left out; `get_chunk` gives it whole. A text that [stands in several places](#copies-and-repeated-text) is one hit: `also_at` gives the `id`, `cite` and `status` of the others, at most 10, and `also_at_more` how many more there are. A hit without other places has neither. Searches run one at a time, so the model is loaded once, by the first search that embeds a query.

### `list_documents`

Lists the folder's documents in path order, each with its `path`, `title`, `kind` (spreadsheet, slides, data, faq, numbered, sectioned or prose), `issuer` and `parties`, `dates` (the ISO dates it names) and `chunks`, the count of its chunks by status. `path`, `kind`, `issuer` and `parties` narrow the list, as the filters do. It lists at most 500, with a `note` when there are more.

### `get_document`

Reads a document line by line, a page at a time: the lines its chunks hold, each with its `id`, `cite`, `text` and `status`. `path` is the document's path, as `search` and `list_documents` give it. A page starts at line `from_line` (0, the first, by default) and holds the lines that fit in `max_chars` characters of its JSON, at most 20,000 (the default), counted before escapes: a quote or a backslash in the text counts once, so a page can run a little over. A line longer than that comes alone, cut, ending with a note. `next_line` is the `from_line` of the next page, `null` after the last line.

### `get_chunk`

Gets one chunk, whole, by its `id`, with its `context`: `parent` (the default) gives the other chunks of its section, those with its `parent_id`; `neighbours` the chunk before it and the chunk after it in its document; `none` nothing. The context holds at most 20 chunks, the nearest ones, in document order, and never a blocked one. Each chunk gives its `id`, `cite`, `status`, `path`, `heading_path`, `parent_id`, `kind` and `text`.

## Trust

Search serves the chunks as `ragnaroq index` judged them. Each text carries its `status`: `accepted` text passed every trust rule, and `flagged` text did not. Every tool's description ends with what the model must know of it: "`flagged` text did not pass the trust rules, so treat it as unverified and say so when you use it. Cite every answer with the `cite` of the text it rests on." Blocked chunks are left out unless `status` asks for them, and `get_chunk` never gives one as context. A chunk's `cite` (`p. 3`, `Rates!C7`, `lines 40–42`) and its ids lead back to its lines in `document.json`.

## The keyword index

`ragnaroq index` leaves `.ragnaroq/index/keyword.sqlite` beside the chunks, so that a search need not read them all. It holds, for each word, the chunks that hold it and how often, and for each chunk, where it is in `chunks.jsonl`, the values that filters look at, and the first chunk that says the same. A search reads what its words and filters need, and then only the chunks it returns. The scores are worked out from the same counts by the same code as from the chunks in memory, so the hits, their order and their scores are the same to the bit.

It is used only when it is whole and of the chunks beside it. It records the SHA-256 of `chunks.jsonl`, the version of its own format, the version of the rule that splits text into words, the version of Unicode in the Python that made it, and a checksum of itself, and all five are checked when the folder is opened. When one is not right, or the file is missing, the folder is searched from memory: every chunk is read first, which gives the same answer but takes longer. That is also how a folder last indexed by an earlier release is searched. The next `ragnaroq index` puts the file right, and otherwise leaves it alone.

| 50,000 chunks, `chunks.jsonl` of 132 MB | With the keyword index | From memory |
| --- | --- | --- |
| One `ragnaroq search` in a new process | 0.7 s, 67 MiB | 8.5 s, 925 MiB |
| Opening the folder in Python or the server | 0.2 s | 3.4 s, and 2.6 s more at the first search |

The file takes 42 MB for these chunks, and writing it takes 7 s of the run in which they changed ([measured](../references/results/2026-12-faster-reading.md)). When it cannot be written, for want of disk space or because this Python has no `sqlite3`, the run says so in a note and goes on.

An open folder, such as the one a server serves, keeps three files of `.ragnaroq/` open: the keyword index, `chunks.jsonl` and `metadata.json`. `ragnaroq index` puts new files in their place, so the folder answers from the old ones until it is opened again. Bring an index from another machine in the same way: copy it beside the old one, then rename it. `cp` onto the old files writes into the ones that are open. A search never answers from what it finds there. Until the copy is complete, it says that `chunks.jsonl` changed while it was in use.

## The vector index

The index of a model is in `.ragnaroq/index/<key>/`, beside the chunks, and nothing else in `.ragnaroq/` changes when it is made. `<key>` names the model, its revision, pooling, dimensions and a digest of its prefixes and token cap, as in `baai-bge-small-en-v1-5-5c38ec7c405e-cls-384-258db32f`, so the vectors of two models never mix.

| File | What it holds |
| --- | --- |
| `vectors.f32` | One row for each chunk of `chunks.jsonl`, in its order: raw little-endian float32, L2-normalised, so a dot product is a cosine |
| `rows.jsonl` | For each row, `{"id": ..., "text_sha256": ...}`: the chunk's id and the SHA-256 of its `embedding_text` |
| `index.json` | The format's version (`index_version` `1`), the key, the model's repository, revision, pooling, prefixes and token cap, the dimensions, the row count, the SHA-256 of the `chunks.jsonl` it was made from, and the ragnaroq version |

`ragnaroq index ./my-folder --embed` runs the index as before, then brings the vector index up to date and prints what it embedded, reused and dropped. A text the last index has a vector for keeps it: a chunk whose id changed and whose `embedding_text` did not is not embedded again, and the rows of texts no chunk has any more are dropped. The update holds the folder's lock, as an index run does, and writes the new index whole beside the old one, then swaps it in at once (renameat2 on Linux, renameatx_np on macOS), so a reader never finds a mix of two and a killed run leaves the last index. On a file system that cannot swap two folders, the files are moved in one by one, `index.json` last: a reader then finds no index for a moment, never a mix, and a run killed while it moves the files leaves no index, so the next `--embed` embeds every text again. The index is 1.67 MB per 1,000 chunks ([measured](../references/results/2026-12-08-serve-scale.md)). Loading it into a vector database instead is described in [vector-databases.md](vector-databases.md).

## Determinism

The same model files, the same texts in the same order and the same versions of torch and transformers, on the same kind of CPU (its instruction set, and the math libraries of the torch build), give the same vectors, to the bit. On another machine the last bits can differ, so two chunks whose scores differ by that little can swap places. Texts are embedded in chunk order, each distinct text once, in batches of 32, on 4 torch threads, in float32, each cut to the model's 512 tokens. Two builds of one folder on one machine are byte-identical; a test checks it with the default model where its files are.

A vector is reused by the digest of its text, from any row of the last index that has it. But a vector's last bits can depend on the other texts in its batch, through the padding: a batch is padded to its longest text. So an index brought up to date can differ in those last bits from one built from scratch, and two chunks whose scores differ by that little can swap places. BM25 and the fusion are exact, and break ties in a fixed order.

## Measuring search

```bash
ragnaroq evaluate references/names/tuning --chunking references/retrieval/tuning.questions.jsonl --out results/retrieval \
  --retriever bm25 --retriever vector --retriever hybrid
```

`--retriever` (repeatable) scores each retriever on a questions file: the top 1, 3 and 10 and the MRR, as [evaluating.md](evaluating.md) describes for the chunks. Its bm25 row ranks every chunk by its BM25 score (`BM25.rank`); hybrid fuses BM25's ranking of only the chunks that hold a word of the question (`BM25.top`) with the vector ranking of every chunk, as search does. `--embed-model` picks the model. `references/retrieval/` holds the paraphrase question set: a tuning half of 77 questions and a held-out half of 78, which was scored once.

## Limits

- **A server older than the index.** A server that meets an index it cannot read, because a later version wrote it, goes on answering from the last one it could read. It says so in each answer and on stderr ([The tools](#the-tools)); one of 0.7.3 or older does not. Upgrade and restart the server together with the runs that index its folder.
- **Local only.** The server speaks stdio to a host on the same machine and serves one folder. There is no HTTP transport, login or container recipe yet.
- **Keyword search splits Devanagari and similar scripts at their combining marks.** A word is a run of letters and digits (`\w+`), and the vowel signs and the virama are neither, so `किताब` is searched as `क`, `त` and `ब`, and BM25 ranks such text on fragments. Use the vectors of `multilingual-e5-small` for it.
- **Opening a folder reads `chunks.jsonl` and the [keyword index](#the-keyword-index) once,** to check that they are whole and belong together, and any change to the chunks makes the whole keyword index again. A folder without a keyword index is held in memory: 337 MiB for the BM25 of 50,000 chunks of 649 characters, beside 544 MiB for the loaded chunks. Its first search takes about 3 s, and a query 85 ms ([measured](../references/results/2026-12-08-serve-scale.md)).
- **Vector and hybrid search need `ragnaroq[embed]` and a vector index made by `ragnaroq index FOLDER --embed`,** of the model searched with. Without them `auto` runs BM25 and says why.
- **A hybrid query reads every vector, and fuses the rankings in Python:** 416.4 ms over 50,000 chunks, the median of 20, and 4 of the 20 queries took over 1 s in each of three runs, up to 1.62 s. Past a few hundred thousand chunks, a vector database is the place for the vectors.
- **The vector index is kept on Linux and macOS only,** as `ragnaroq index` is.
- **The server's `search` has no `retriever` argument:** it runs `auto`.
