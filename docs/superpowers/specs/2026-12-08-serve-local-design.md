# 0.6.0 Serve, local first: search, embeddings and an MCP server

Status: design. The owner chose "local first" and asked to go ahead without a question round. Every choice below not quoted from the owner or from `docs/roadmap.md` is the designer's call, marked **(call)**, and can be changed.

## Intent

The roadmap's goal is "point it at a folder; the folder becomes ready for retrieval … and served to any model through MCP, on your machine or a server you choose". 0.6.0 delivers the **local** half:
- A person indexes a folder with `ragnaroq index ./folder`, as today.
- They then connect an MCP client on the same machine (a desktop assistant, an IDE agent, any MCP host) to `ragnaroq serve ./folder`.
- The model can then search the folder, narrow by the metadata ragnaroq already writes, read a document or a passage, and cite every answer by anchor.

The same search works from Python and from the command line, for people without an MCP host.

Why local first (owner): a remote server needs a transport, logins, a store adapter and a container. None of that is useful until the local loop works and is measured.

## Goals

1. **Search with no model.** `ragnaroq search ./folder "query"` and the MCP `search` tool work on any indexed folder with the core install, using BM25 over the chunks.
2. **Optional embeddings, measured.** `ragnaroq[embed]` adds a local embedding model, run on a CPU, pinned, offline. `ragnaroq index ./folder --embed` keeps a vector index in `.ragnaroq/index/` up to date incrementally. Search then fuses BM25 and vector ranks.
   - Hybrid search becomes the default when an index exists only if it beats BM25 on a held-out question set scored once. Otherwise BM25 stays the default, embeddings ship as an opt-in, and the numbers are published either way.
3. **Filters.** Every search can be narrowed by the chunk metadata:
   - `status`;
   - path, or a path prefix or glob;
   - `file_type`, `kind`;
   - `issuer`, `parties`, `references`, `terms` (any of the given values);
   - a date range on `date_first`/`date_last`.
4. **An MCP server over stdio.** `ragnaroq serve ./folder` (`ragnaroq[serve]`, the official `mcp` Python SDK) is read-only and has four tools:
   - `search`;
   - `list_documents`;
   - `get_document`;
   - `get_chunk` (a chunk with its parent's other chunks or its neighbours).

   Every text it returns carries its `cite`, `status` and chunk or line ids, so an answer can always be traced.
5. **Trust is visible.** Flagged chunks are served and marked; the tool descriptions tell the model that flagged text is unverified. Blocked chunks are left out unless a filter asks for them **(call)**.
6. **Honest numbers.** The release reports:
   - retrieval quality for BM25, vector and hybrid on a tuning set and a held-out set;
   - embedding speed (seconds per 1,000 chunks on the 4-CPU build machine);
   - query latency;
   - index size;
   - peak memory.

## Non-goals (0.6.0)

- Anything remote: an HTTP transport, logins, several folders behind one server, a container recipe. Next, as 0.6.x.
- Store adapters (pgvector, Qdrant, Chroma, Pinecone). The loading recipes in `docs/vector-databases.md` stay as they are.
- GPU use (parked by the owner), hosted embedding providers and rerankers. The embedder interface should make a provider addable later, but none ships.
- The review UI (0.5), which stays on the roadmap.
- Any change to how files are read, chunked or named.

## Anti-goals: a failure even if it works

- **A file is read again, a chunk is cut again, or a chunk is listed in `changes.json`** because of the upgrade from 0.4.2 or because of `--embed`. The index sits beside the chunks and never changes them.
- **Search returns text with no way to trace it** (no `cite`, no ids).
- **The server writes to the folder,** or runs the indexer by itself.
- **Embedding text is sent anywhere,** or a model is downloaded without an explicit flag.
- **An unchanged chunk is embedded again,** for example after its id changed on an upgrade.
- **Retrieval numbers come from a set the choices were tuned on,** reported as if held out.

## Constraints

- **Hardware.** 4 CPUs and no GPU. Python 3.12 and 3.13. The core install stays light: `numpy` and `torch` come only with `ragnaroq[embed]`, the `mcp` SDK only with `ragnaroq[serve]`.
- **Model discipline, as for the names model (`semantic/namer.py`).**
  - Pinned by repository and revision, with the SHA-256 of every file.
  - safetensors only, no remote code, loaded offline.
  - Files come from `--embed-models DIR` or the Hugging Face cache. `--embed-download` fetches the missing ones; without it, a missing file stops the run with exit code 1 and a message that names the flag.
- **Atomic writes.** Everything under `.ragnaroq/index/` is written with the atomic write-and-rename pattern `.ragnaroq/` already uses. A killed run leaves the last good index readable.
- **Closed data.** Never opened, listed, evaluated or used:
  - `references/chunking/public/` and `references/chunking/public.questions.jsonl`;
  - `references/names/heldout-a/`, `references/names/heldout-b/`, `references/names/heldout-*.labels.jsonl`.
- **User docs** name no application and carry no ruling or task numbers. No AI-assistant model identifiers anywhere.

## Approaches considered

### Store

| Option | For | Against |
|---|---|---|
| **Exact search over a float32 matrix in `.ragnaroq/index/`, with `numpy` (chosen, call)** | Exact, deterministic, no new dependency beyond `torch`'s `numpy`, trivial to make incremental and atomic | Linear in the chunk count. A folder of 100,000 chunks at 384 dimensions is about 150 MB and a query is a few milliseconds, which is fine locally |
| sqlite-vec or LanceDB | Approximate indexes for very large folders | A native dependency and a second storage format; approximation makes results depend on build order |
| An approximate graph (hnswlib, faiss) | Fast at millions of chunks | Not deterministic across builds; heavy native wheels |

A folder past a few hundred thousand chunks is a remote-store case, served by the later adapters.

### Search

| Option | For | Against |
|---|---|---|
| **BM25 always, plus vectors when present, fused by reciprocal rank fusion (k = 60) (chosen, call)** | Works with no model; vectors help with paraphrase; RRF needs no score calibration | Two rankings to keep in step |
| Vectors only | Simpler | Nothing works without the extra; known to miss exact terms such as section numbers, which BM25 finds |
| BM25 only | No model at all | Misses paraphrase |

The fusion constant and whether hybrid is the default are decided on the tuning set and confirmed once on the held-out set.

### Embedding model

A bake-off on the tuning set. Candidates **(call)**:
- `BAAI/bge-small-en-v1.5` (MIT);
- `intfloat/multilingual-e5-small` (MIT, covers Hindi, which the PDF readers serve);
- `sentence-transformers/all-MiniLM-L6-v2` (Apache-2.0);
- `Snowflake/snowflake-arctic-embed-s` (Apache-2.0).

A larger model such as Qwen3-Embedding-0.6B is measured too, only to show what a small model gives up.

The builder confirms each candidate's licence, that it loads from safetensors with plain `transformers` and no remote code, and the pooling its model card prescribes (CLS or mean, query and passage prefixes).

The default is picked by tuning-set MRR, then by CPU embedding speed. Each choice is written down with its numbers before the held-out set is scored.

### Server library

The official `mcp` Python SDK (2.x, the latest at design time) over stdio **(call)**. A hand-written JSON-RPC loop was rejected: the protocol moves and the SDK tracks it.

## Design

### Shape

```
ragnaroq/serve/            new package
  folder.py      ServedFolder: loads manifest, chunks.jsonl, metadata.json; reloads when manifest.json changes
  filters.py     the filter model and its application to chunk metadata
  bm25.py        BM25 over the chunks (reuses or replaces chunkeval/bm25.py; one implementation only)
  embed.py       Embedder protocol; LocalEmbedder (transformers, pinned); text prefixes per model
  index.py       the vector index on disk: build, update, load, query
  search.py      search(): filters -> BM25 -> vectors -> RRF -> results with cite, status, ids
  mcp.py         the stdio server: four tools over ServedFolder (imports mcp lazily)
```

The builder can reshape these modules. What matters is the boundaries:
- `search` is a plain function the CLI, Python and MCP all call;
- `mcp.py` is a thin layer;
- nothing in `serve/` writes outside `.ragnaroq/index/`.

### The vector index

- **Location.** `.ragnaroq/index/<model-key>/`, where `<model-key>` is derived from the model's identity (repository, revision, pooling, prefixes, dimensions). A second model gets its own folder, so switching models never mixes vectors.
- **Contents:**
  - `vectors.f32`: float32, L2-normalised, one row per chunk;
  - `rows.jsonl`: per row, the chunk id and the SHA-256 of its `embedding_text`;
  - `index.json`: the model identity, dimensions, row count, the `chunks.jsonl` digest it was built from, and the ragnaroq version.
- **Incremental.** A vector is keyed by (model key, SHA-256 of `embedding_text`). A chunk whose `embedding_text` is unchanged keeps its vector even when its id changed, and only new texts are embedded.
  - Rows of chunks no longer in `chunks.jsonl` are dropped.
  - A finished update writes the whole folder again atomically: a new file, then a rename.
- **`ragnaroq index ./folder --embed`** runs the normal index first, then updates the vector index. It prints and records the count embedded, the count reused and the seconds taken.
  - `--embed` on a folder that is already up to date embeds nothing.
  - A folder indexed without `--embed` simply has no vector index.
- **Determinism.** The same chunks and the same model give the same vectors. Texts are embedded in a fixed order and fixed batches, and thread count is pinned for the build. The builder tests byte equality across two builds and states the conditions in the docs.

### Search

`search(folder, query, k=10, filters=None, retriever="auto")` returns ranked results:
- the chunk's `id`, `text`, `cite`, `status`, `path`, `heading_path`, `parent_id`, `kind` and `score`;
- `ranks` (its BM25 and vector ranks).

How a search runs:
- **Filters first.** BM25 and the vector scan run only over the chunks that pass them.
- **`retriever="auto"`** means hybrid when a current vector index for the default model exists, and the embed extra can load the model. Otherwise it means BM25. The result says which retriever ran and why.
- **A stale index** is one where some chunks have no vector. Those chunks still rank by BM25, and the result notes how many chunks the vector index covers.
- **Defaults.** Status filter `accepted` and `flagged` **(call)**; `k` capped at 50.

### MCP server

`ragnaroq serve ./folder` runs over stdio. It loads the folder once, rechecks `manifest.json` before each call, and reloads when it changed. It never writes. The query model is loaded once, on the first search that needs it.

The tools, with names and parameter shapes for the builder to settle under the SDK's conventions:
- **`search(query, k?, status?, path?, file_type?, kind?, issuer?, parties?, references?, terms?, date_from?, date_to?)`.** Returns the results above, with text cut to a set length.
- **`list_documents(path?, issuer?, parties?, kind?)`.** Returns the folder catalogue from `metadata.json`: path, title, kind, issuer, parties, dates, and counts of chunks by status.
- **`get_document(path, from_line?, max_chars?)`.** Returns the document's text with its line ids and citations, paged.
- **`get_chunk(id, context="parent"|"neighbours"|"none")`.** Returns a chunk and its context.

Tool descriptions are written for a model:
- what each field means;
- that `flagged` text did not pass the trust rules;
- that answers should quote `cite`.

Output sizes are capped so a tool result stays within what MCP hosts accept.

The README gains a section on connecting a local MCP host, with a generic config snippet (a command and its arguments) that names no product.

### Command line and Python

- `ragnaroq search ./folder "query" [--k N] [--filter KEY=VALUE …] [--retriever bm25|hybrid|vector] [--json]`.
- `ragnaroq index ./folder --embed [--embed-models DIR] [--embed-download]`.
- `ragnaroq serve ./folder`.
- `from ragnaroq import search` (and the folder object, if the builder needs one).

### Measurement

- **Evaluate retrievers.** `ragnaroq evaluate --chunking` gains `--retriever bm25|vector|hybrid`. Its scoring stays as today: a question names a file and an exact answer span, a chunk is a hit when it is of that file and holds the whole span, and the scores are MRR and top-1/3/10.
- **A paraphrase question set.** An agent writes it from documents in `references/` that are not closed: the names tuning set's real CUAD, Federal Register and irs.gov documents, and the chunking demo and generated files.
  - Each question is written so that it does not reuse the distinctive words of its answer lines, the case where BM25 is weakest.
  - Each question records its file and an exact answer span from it, in the format the chunking questions already use.
  - The questions are written and split at random into **tuning** (about 80) and **held-out** (about 80) before any retriever is run on them. The held-out file is not opened again until it is scored.
- **The existing generated set** stays as a regression check: BM25's 0.830 MRR must not drop.
- **What gets chosen, on tuning only:** the default model, the RRF constant and whether hybrid is the default.
  - The choices are frozen and written down.
  - Then the held-out set is scored once, and its numbers are published as they come, in `references/results/`.

### Upgrade and versions

- The package becomes 0.6.0. 0.5 stays the review UI on the roadmap; the roadmap table says 0.6 came first.
- `document.json`, the chunk format and the metadata format do not change in 0.6.0, so their version stamps stay where they are **(call)**. Upgrading a 0.4.2 index reads no file, cuts no chunk and lists no chunk.
  - If the tests tie every stamp to the package version, the builder separates them and documents the rule.
- The manifest gains nothing needed for the index: the index has its own `index.json`.

## Left to the builder

- Module layout inside `serve/`, the exact tool and parameter names, and the result field names, within the boundaries above.
- Batch size, token cap per text, and thread settings for embedding. Record them with the measurements.
- Whether `chunkeval/bm25.py` moves into `serve/` or is shared. There must be one BM25 implementation, and its tokenisation must stay identical, so the generated-set numbers do not move.
- How `get_document` pages, and the output caps.
- Tests:
  - a fake embedder for unit tests;
  - the real model only in a marked, skippable test;
  - an MCP round trip through the SDK's own client over stdio.
