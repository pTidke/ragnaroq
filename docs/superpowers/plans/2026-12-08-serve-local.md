# 0.6.0 Serve, local first: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make an indexed folder searchable from Python, the command line and a local MCP host. Search uses BM25 with no model, and optional pinned local embeddings fused by reciprocal rank fusion.

**Architecture:** A new package `src/ragnaroq/serve/`:
- `ServedFolder` reads `.ragnaroq/` without writing to it.
- `search()` runs filters, then BM25 (and the vectors, when present), then fusion. The CLI, `from ragnaroq import search` and the MCP server all call it.
- The vector index lives in `.ragnaroq/index/<model-key>/`, beside the chunks, never changing them.
- A paraphrase question set, split into tuning and held-out, chooses the embedding model and the fusion, and then scores them once.

**Tech Stack:** Python 3.12/3.13. Core: pydantic, the existing readers. `ragnaroq[embed]`: torch, transformers, numpy. `ragnaroq[serve]`: the official `mcp` Python SDK, 2.x.

**Spec:** `docs/superpowers/specs/2026-12-08-serve-local-design.md`. Read it first. Rulings are in `.superpowers/sdd/2026-12-08-serve-local/global-constraints.md`.

## Global Constraints

- **Hardware.** 4 CPUs and no GPU. Python 3.12 and 3.13. The core install gains no dependency: numpy, torch and transformers come only with `ragnaroq[embed]`, and `mcp` only with `ragnaroq[serve]`. Those imports are lazy, and a missing extra gives a message naming the extra.
- **Read-only.** Nothing in `serve/` writes outside `.ragnaroq/index/`, and the server writes nothing at all. Reading, chunking and naming are unchanged: no file read again, no chunk cut again, no chunk listed in `changes.json` because of 0.6.0 or `--embed`.
- **Do not edit the names code:** `src/ragnaroq/semantic/places.py`, `names.py`, `namer.py`, `stage.py`. Their code is digest-pinned. Helpers are copied, not refactored out.
- **Model discipline, as for the names model.**
  - Pinned by repository and revision, with the SHA-256 of every file.
  - safetensors only, `trust_remote_code=False`, `local_files_only=True`.
  - Files come from `--embed-models DIR` or the Hugging Face cache. `--embed-download` fetches the missing ones; without it, a missing file stops with exit code 1 and a message that names `--embed-download` and the size.
  - The server never downloads.
- **Atomic writes** under `.ragnaroq/index/`: write a temporary file, fsync, rename. A killed update leaves the last good index readable.
- **One BM25 implementation**, `ragnaroq.chunkeval.bm25`, with tokenisation unchanged: `re.findall(r"\w+", text.lower())`. The generated chunking set must still score MRR 0.830 for the current chunker.
- **Closed data.** Never opened, listed, evaluated or used:
  - `references/chunking/public/` and `references/chunking/public.questions.jsonl`;
  - `references/names/heldout-a/`, `references/names/heldout-b/`, `references/names/heldout-*.labels.jsonl`.

  `references/retrieval/heldout.questions.jsonl` is closed to every agent after Task 4 splits it, until Task 10 scores it once.
- **User docs** (README.md, CHANGELOG.md, docs/*.md, references/**/README.md, references/results/*.md) name no application and carry no ruling or task numbers. No AI-assistant model identifiers anywhere in code, docs or commits.
- **Commits** end with exactly:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01AfdfCGQZ3XqaayqdTTQVCa
  ```
- **Tests** run with `<venv>/bin/python -m pytest -q -p no:cacheprovider`. The venvs: `$SP/venv` (3.13), `$SP/venv312`, `$SP/venv-sem` (torch, transformers), where `SP=/tmp/claude-0/-home-user/9e881ae3-4a5a-5909-8d77-71e560986da3/scratchpad`. Lint with `$SP/venv/bin/ruff check . && ruff format --check src tests`.

## Review Focus

1. **A folder that is not indexed,** or whose manifest is from 0.3, 0.4.0 or 0.4.1 and not yet upgraded. `search`, `serve` and every tool say "run ragnaroq index" in one line. No traceback. (Task 1)
2. **`ragnaroq index` rewriting `.ragnaroq/` while the server runs.** The server keeps its last complete load. It reloads only when `manifest.json` changed and the new load succeeds, and it never serves a mix of old chunks and new vectors: a vector is used only when its row's text digest equals the chunk's `embedding_text` digest. (Tasks 1, 9)
3. **Awkward queries:** an empty or whitespace-only query, punctuation only, a 10,000-character query, or Devanagari text. The first two are a clear error. The last two rank, and the long one is cut to 2,000 characters with a note. (Task 2)
4. **A large folder.** At 50,000 chunks, a BM25 query takes under 1 s and loading takes under 15 s on the build machine. Measured, not unit-tested; recorded in the release numbers. (Tasks 2, 11)
5. **Missing model files on a hybrid search or in `serve`.** The search falls back to BM25, with a note naming `--embed-models`/`--embed-download`. The server never fetches. `index --embed` without the files stops with exit code 1 before anything is written. (Tasks 6, 8, 9)

---

### Task 1: Filters and the served folder

**Files:**
- Create: `src/ragnaroq/serve/__init__.py`, `src/ragnaroq/serve/folder.py`, `src/ragnaroq/serve/filters.py`
- Test: `tests/test_serve_folder.py`, `tests/test_serve_filters.py`

**Interfaces:**
- Produces:
  - `class FolderNotIndexed(Exception)`. Its message is one line ending "run: ragnaroq index <folder>".
  - `class ServedFolder` with:
    - `@classmethod open(cls, root: Path | str) -> ServedFolder`;
    - `root: Path`, `chunks: list[dict]` (the rows of `chunks.jsonl`, in file order), `by_id: dict[str, int]`, `documents: list[dict]` (the folder `metadata.json` catalogue), `stamp: str` (the SHA-256 of `manifest.json`'s bytes);
    - `fresh(self) -> ServedFolder`: self when the manifest is unchanged or the new load fails, else a new load;
    - `document_page(self, path: str, from_line: int = 0, max_chars: int = 20_000) -> DocumentPage`. `max_chars` bounds the page as served in JSON: each line's id, text, cite and status with their keys and punctuation, and the page's path and `next_line`. A line longer than the page comes alone, its text cut to fit and ended by a note of what is left out, and the next page starts after it.
  - `@dataclass DocumentPage(path: str, lines: list[tuple[str, str, str, str]], next_line: int | None)`, where each line is (line id, text, cite, status), and status is the line's own `accepted` or `flagged`.
  - `@dataclass(frozen=True) Filters` with:
    - `status: tuple[str, ...] = ("accepted", "flagged")`;
    - `path: str | None = None`: an exact path, a prefix ending in `/`, or a glob holding `*`, `?` or `[`;
    - `file_type`, `kind`, `issuer`, `parties`, `references`, `terms`: each `tuple[str, ...] = ()`, meaning any of the values;
    - `date_from: int | None = None`, `date_to: int | None = None` (YYYYMMDD);
    - `matches(self, metadata: dict) -> bool`.
  - `parse_filters(pairs: Sequence[str]) -> Filters`. It takes `KEY=VALUE` pairs; a repeated key ORs its values, and `status=all` means every status.

- [ ] **Step 1:** Write the failing tests.
  - Index a small folder with the existing `folder.index` (as `tests/test_folder.py` does): one `.md` and one `.csv`. Then test:
    - `test_open_reads_chunks_documents_and_stamp`: `len(f.chunks)` equals the lines of `chunks.jsonl`; `f.by_id[c["id"]]` round-trips; `f.documents` paths equal the indexed paths.
    - `test_open_an_unindexed_folder_says_run_index`: `pytest.raises(FolderNotIndexed, match="run: ragnaroq index")`.
    - `test_open_an_old_manifest_says_run_index`: write `schema_version` `"0.4.1"` into `manifest.json`. Same assertion.
    - `test_fresh_keeps_the_last_load_while_files_are_half_written`: truncate `chunks.jsonl` and change `manifest.json`; `f.fresh() is f`.
    - `test_fresh_reloads_after_a_new_index`: add a file and index again; `f.fresh().stamp != f.stamp`.
    - `test_open_writes_nothing`: snapshot the mtimes of every file under `.ragnaroq/`; they are unchanged after `open` and `fresh`.
    - `test_document_page_pages_by_chars_with_line_ids_and_cites` (with each line's status).
  - Filters:
    - `test_default_filters_drop_blocked`;
    - `test_path_exact_prefix_and_glob`;
    - `test_any_of_on_list_keys` (`issuer=("Acme Ltd",)` matches a chunk whose `issuer` list holds it);
    - `test_date_range_overlap_and_undated_excluded` (date_first 20260101, date_last 20260331: matches `date_from=20260301`, not `date_to=20251231`; a chunk with date_first 0 never matches a date filter);
    - `test_parse_filters_repeats_or_and_status_all`;
    - `test_parse_filters_unknown_key_is_an_error`, whose message lists the keys.
- [ ] **Step 2:** Run `pytest tests/test_serve_folder.py tests/test_serve_filters.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement `serve/folder.py` and `serve/filters.py`.
  - Read files with the existing `jsonl.read_rows` and pydantic models where they exist.
  - A manifest whose `schema_version` is not `folder.MANIFEST_VERSION` raises `FolderNotIndexed`.
  - `document_page` reads the file's stored `document.json` (`.ragnaroq/files/<file_id>/`) and builds each line's cite as the chunks do.
- [ ] **Step 4:** Run the same tests. Expected: PASS. Then run `ruff check` on the new files.
- [ ] **Step 5:** Commit: "Serve: a read-only view of an indexed folder, and chunk filters".

### Task 2: BM25 search, `ragnaroq search` and `from ragnaroq import search`

**Files:**
- Create: `src/ragnaroq/serve/search.py`
- Modify: `src/ragnaroq/chunkeval/bm25.py`, `src/ragnaroq/cli.py`, `src/ragnaroq/__init__.py`
- Test: `tests/test_serve_search.py`, `tests/test_chunkeval_bm25.py`

**Interfaces:**
- Consumes: `ServedFolder`, `Filters`, `parse_filters` (Task 1).
- Produces:
  - `BM25.top(self, query: str, k: int, allowed: Sequence[int] | None = None) -> list[tuple[int, float]]`. Scores are identical to `score`; ties break by lower index; only positive scores are returned. It uses an inverted index built in `__init__`. `rank` is unchanged.
  - `@dataclass Hit(id: str, text: str, cite: str, status: str, path: str, heading_path: str, parent_id: str, kind: str, score: float, ranks: dict[str, int | None])`.
  - `@dataclass SearchResult(hits: list[Hit], retriever: str, note: str, covered: int, total: int)`.
  - `search(folder: ServedFolder | Path | str, query: str, k: int = 10, filters: Filters | None = None, retriever: str = "auto", embedder: "Embedder | None" = None) -> SearchResult`. (`Embedder` is imported under `TYPE_CHECKING` from `serve/embed.py`, which Task 5 creates; until then the annotation stays a string.) `retriever` is one of `auto`, `bm25`, `vector`, `hybrid`; until Task 9, everything but `bm25` and `auto` raises `ValueError` naming `ragnaroq[embed]`.
  - `MAX_K = 50`, `MAX_QUERY_CHARS = 2_000`.
  - A `ServedFolder` keeps its `BM25` (built lazily on the first search) so the server does not rebuild it per call.

- [ ] **Step 1:** Write the failing tests.
  - `test_top_equals_rank_order_and_scores` (random texts; `top(q, n)` equals `rank` restricted to positive scores).
  - `test_top_respects_allowed`.
  - `test_generated_set_still_scores_0_830`: run `chunkeval.run_chunking` on `references/chunking/generated` with `references/chunking/generated.questions.jsonl`; `round(scores["0.4"].mrr, 3) == 0.830`.
  - `test_search_returns_cites_status_and_ids`.
  - `test_search_applies_filters_before_ranking`.
  - `test_empty_or_punctuation_query_is_an_error`.
  - `test_long_query_is_cut_with_a_note`.
  - `test_devanagari_query_ranks`.
  - `test_k_above_50_is_an_error`.
  - `test_cli_search_json`: `main(["search", str(root), "invoice total", "--json"])` prints a JSON object with `hits`, `retriever == "bm25"`.
  - `test_cli_search_filter_and_k`.
  - `test_cli_search_unindexed_folder_exits_1_with_one_line`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement them.
  - `BM25` gains postings (term → list of (index, tf)) built once.
  - `search` validates the query (whitespace-collapsed; empty, or no `\w` token, is `ValueError("the query has no words")`) and `k` (1..50).
  - It applies the filters to pick the allowed indices, ranks with `top`, and fills the `Hit` fields from chunk metadata.
  - Text output: the full chunk text. Hit text is capped only in the MCP layer (Task 3).
  - CLI: `ragnaroq search FOLDER QUERY [--k N] [--filter KEY=VALUE ...] [--retriever auto|bm25|vector|hybrid] [--json] [--embed-models DIR]`. Plain output: one block per hit, `rank. cite [status]`, then the text cut to 300 characters.
  - Export `search` from `ragnaroq/__init__.py`. Keep `__all__` sorted as it is.
- [ ] **Step 4:** Run the tests. Expected: PASS. Then run the full `tests/test_chunkeval*.py` and `tests/test_release.py`.
- [ ] **Step 5:** Commit: "Serve: BM25 search with filters, from Python and the command line".

### Task 3: The MCP server over stdio

**Files:**
- Create: `src/ragnaroq/serve/mcp.py`
- Modify: `src/ragnaroq/cli.py`, `pyproject.toml` (extra `serve = ["mcp>=2.3,<3"]`)
- Test: `tests/test_serve_mcp.py`

**Interfaces:**
- Consumes: `ServedFolder.open/fresh/document_page`, `search`, `Filters`.
- Produces:
  - `build_server(root: Path, embedder_factory: Callable[[], Embedder | None] | None = None) -> <SDK server object>`;
  - `run_stdio(root: Path, embedder_factory=None) -> None`;
  - the CLI `ragnaroq serve FOLDER [--embed-models DIR]`.
- The tools:

| Tool | Parameters | Returns |
|---|---|---|
| `search` | `query: str`, `k: int = 10`, `status: list[str] \| None`, `path: str \| None`, `file_type`, `kind`, `issuer`, `parties`, `references`, `terms`: `list[str] \| None`, `date_from: str \| None`, `date_to: str \| None` (ISO `YYYY-MM-DD`) | `{retriever, note, covered, total, hits: [{id, cite, status, path, heading_path, parent_id, kind, score, text}]}`, each `text` cut to `HIT_CHARS = 2_000` with a note when cut |
| `list_documents` | `path`, `issuer`, `parties`, `kind`: optional | `{documents: [{path, title, kind, issuer, parties, dates, chunks: {accepted, flagged, blocked}}]}`, at most `LIST_LIMIT = 500`, with a note when cut |
| `get_document` | `path: str`, `from_line: int = 0`, `max_chars: int = 20_000` (cap 20,000) | `{path, lines: [{id, cite, text, status}], next_line}` |
| `get_chunk` | `id: str`, `context: "parent" \| "neighbours" \| "none" = "parent"` | `{chunk, context: [...]}`, at most `CONTEXT_LIMIT = 20` chunks |

- Every tool description says three things, in plain words:
  - `flagged` text did not pass the trust rules, so treat it as unverified;
  - cite answers with `cite`;
  - the server is read-only.
- Each call goes through `fresh()`. A `FolderNotIndexed`, an unknown path or id, or a bad filter is a tool error whose message is one line, not a crash.

- [ ] **Step 1:** Write the failing tests, using the SDK's own client and stdio transport against a subprocess `python -m ragnaroq serve <root>` on an indexed temporary folder. Skip with a reason when `mcp` is not installed.
  - `test_lists_exactly_four_tools_with_descriptions_naming_flagged_and_cite`.
  - `test_search_round_trip_returns_cites`.
  - `test_get_chunk_parent_context`.
  - `test_get_document_pages`.
  - `test_unknown_id_is_a_tool_error_not_a_crash`.
  - `test_reloads_after_reindex`: index again with a new file; the next `search` finds it.
  - `test_serve_unindexed_folder_exits_1_with_one_line`.
  - `test_server_writes_nothing` (mtimes under the folder are unchanged after a session).
- [ ] **Step 2:** Run the tests in `$SP/venv` after `pip install 'mcp>=2.3,<3'`. Expected: FAIL.
- [ ] **Step 3:** Implement `serve/mcp.py`. Read the SDK's own docs in its installed package for the current server API (FastMCP or its 2.x successor) and use its stdio transport.
- [ ] **Step 4:** Run the tests. Expected: PASS. Also confirm `python -c "import ragnaroq"` works without `mcp` installed (in `$SP/venv312`).
- [ ] **Step 5:** Commit: "Serve: an MCP server over stdio with search, documents and chunks".

### Task 4: The paraphrase question sets

**Files:**
- Create:
  - `references/retrieval/README.md`;
  - `references/retrieval/write_questions.md` (how they were written);
  - `references/retrieval/tuning.questions.jsonl`, `references/retrieval/heldout.questions.jsonl`;
  - `references/retrieval/split.json` (the seed and the counts).
- Test: `tests/test_retrieval_refs.py`

**Interfaces:**
- Produces: two question files in the existing chunking-question format, `{"question", "path", "answer"}`.
  - `path` is relative to the corpus `references/names/tuning`.
  - `answer` is an exact span of the document's text (whitespace-normalised) that some chunk of the current chunker holds whole.

- [ ] **Step 1:** Write the failing test.
  - `test_every_answer_is_in_a_chunk_of_the_corpus` uses `chunkeval.load_questions` and `is_hit` on `to_chunks` of each document. It applies to both files, but the test only counts held-out hits and never prints a held-out question.
  - `test_the_split_is_disjoint_and_seeded`: the sizes are in `split.json`, and the two files share no question.
- [ ] **Step 2:** Write 160 questions over the 48 corpus documents, at most 6 per document.
  - Each asks for one fact a person would look up.
  - Each is answered by one span of at most 300 characters.
  - Each avoids the span's distinctive words: no word of four or more letters from the answer except common function words, names of parties, and numbers the question must name.
  - Record each question's source document. Run no retriever on the questions before the split.
- [ ] **Step 3:** Have a second agent check every question against its document: answerable, unambiguous in the corpus, not lexically copying the answer. Fix or drop the failures, and write the count dropped in `write_questions.md`.
- [ ] **Step 4:** Split at random with a fixed seed into `tuning` (80) and `heldout` (80), stratified by source kind (generated, CUAD, Federal Register, irs.gov), and record the seed in `split.json`. From here, `heldout.questions.jsonl` is closed until Task 10.
- [ ] **Step 5:** Run `pytest tests/test_retrieval_refs.py`. Expected: PASS.
- [ ] **Step 6:** Commit: "References: a paraphrase retrieval set, tuning and held-out".

### Task 5: Retrievers in `evaluate --chunking`, and the fusion

**Files:**
- Create: `src/ragnaroq/serve/embed.py` (the protocol only in this task), `src/ragnaroq/serve/fusion.py`
- Modify: `src/ragnaroq/chunkeval/__init__.py`, `src/ragnaroq/cli.py`
- Test: `tests/test_chunkeval_retrievers.py`, `tests/fakes_embed.py`

**Interfaces:**
- Produces:
  - `class Embedder(Protocol)`:
    - `key: str` (filesystem-safe, unique per model identity);
    - `dims: int`;
    - `embed_passages(self, texts: Sequence[str]) -> "np.ndarray"` (float32, shape (n, dims), rows L2-normalised);
    - `embed_query(self, text: str) -> "np.ndarray"` (shape (dims,)).
  - `rrf(rankings: Sequence[Sequence[int]], k: int = RRF_K) -> list[int]`. A missing item contributes 0; ties break by the first ranking's order, then by index. `RRF_K = 60` until Task 7.
  - `run_chunking(folder, questions, config, retrievers: Sequence[str] = ("bm25",), embedder: Embedder | None = None) -> ChunkingReport`. With the default it behaves exactly as today.
  - With `retrievers`, the report's `scores` gains keys `"0.4/vector"` and `"0.4/hybrid"`, scored on the current chunker's chunks only.
  - CLI: `ragnaroq evaluate FOLDER --out OUT --chunking QUESTIONS --retriever bm25|vector|hybrid` (repeatable) `[--embed-models DIR] [--embed-model NAME]`.
  - Tests use `HashingEmbedder` (in `tests/fakes_embed.py`): a deterministic hashed bag of words, 64 dims.

- [ ] **Step 1:** Write the failing tests.
  - `test_rrf_merges_and_breaks_ties_deterministically`, with hand-computed expected orders.
  - `test_default_report_is_unchanged`: run on the generated set with the default arguments; the JSON equals the report made at `HEAD~` (compare `scores` and `missing`).
  - `test_vector_and_hybrid_scores_appear_with_a_fake_embedder`.
  - `test_vector_retriever_without_an_embedder_is_an_error_naming_ragnaroq_embed`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement them.
  - Vector ranking embeds the chunks' `embedding_text` in file order and sorts by the cosine score (a dot product of normalised rows), with ties broken by index.
  - Hybrid is `rrf([bm25_rank, vector_rank])`.
  - Import numpy lazily.
- [ ] **Step 4:** Run the tests. Expected: PASS. Then run `tests/test_chunkeval*.py`.
- [ ] **Step 5:** Commit: "Evaluate: score BM25, vector and hybrid retrieval on a question set".

### Task 6: The local embedder, pinned

**Files:**
- Modify: `src/ragnaroq/serve/embed.py`, `pyproject.toml` (extra `embed = ["torch>=2.15", "transformers>=5.24,<6", "numpy>=2"]`), `src/ragnaroq/cli.py`
- Test: `tests/test_serve_embed.py`

**Interfaces:**
- Consumes: `Embedder` (Task 5).
- Produces:
  - `@dataclass(frozen=True) EmbedPin(repo: str, revision: str, files: Mapping[str, str], size: str, pooling: Literal["cls", "mean", "last"], query_prefix: str, passage_prefix: str, max_tokens: int, dims: int)`;
  - `CANDIDATES: dict[str, EmbedPin]`, `DEFAULT: str`;
  - `class LocalEmbedder(Embedder)` with `__init__(self, model_dir: str | None = None, download: bool = False, pin: str = DEFAULT)`, `check(self) -> None`, and the `Embedder` methods;
  - `verify(folder: Path, pin: EmbedPin) -> None`, with messages that name `--embed-download` and the size.
  - The `key` is `f"{slug(repo)}-{revision[:12]}-{pooling}-{dims}"`.
- The candidates. For each, confirm:
  - the repository is ungated and its licence is as listed, through the Hub API, on the day pinned;
  - safetensors weights exist;
  - no `.py` file is needed;
  - the pooling and prefixes are as on its model card.

| Name | Repository | Licence |
|---|---|---|
| `bge-small-en-v1.5` | `BAAI/bge-small-en-v1.5` | MIT |
| `multilingual-e5-small` | `intfloat/multilingual-e5-small` | MIT |
| `all-minilm-l6-v2` | `sentence-transformers/all-MiniLM-L6-v2` | Apache-2.0 |
| `arctic-embed-s` | `Snowflake/snowflake-arctic-embed-s` | Apache-2.0 |
| `qwen3-embedding-0.6b` | `Qwen/Qwen3-Embedding-0.6B` | Apache-2.0; reference only, not a default candidate |

  A candidate that fails any check is dropped, with the reason in a comment.

- [ ] **Step 1:** Write the failing tests.
  - `test_verify_names_embed_download_and_size_when_files_are_missing`.
  - `test_verify_refuses_a_changed_file`.
  - `test_verify_refuses_a_py_file`, mirroring `semantic/namer.py`'s `_unpinned`.
  - `test_key_is_filesystem_safe_and_changes_with_revision`.
  - `test_a_real_model_embeds_deterministically`: marked `@pytest.mark.model`, skipped when the files are absent. Two calls on the same 20 texts give byte-equal arrays. Rows have norm 1 ± 1e-5. The query and passage prefixes are applied.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement `LocalEmbedder`.
  - Load the tokenizer and `AutoModel` with `trust_remote_code=False`, `local_files_only=True`, `use_safetensors=True`, in float32.
  - Set `torch.set_num_threads(4)` for the call and restore it after.
  - Truncate at `max_tokens`, embed in fixed batches of 32 in input order, pool as the pin says, and L2-normalise.
  - Copy (do not import) the folder, `_unpinned` and `verify` logic from `semantic/namer.py`, worded for `--embed-download`.
  - Add `--embed-models` and `--embed-download` to `index`, `search`, `serve` and `evaluate`.
- [ ] **Step 4:** Fetch every candidate into `$SP/embed-models/<name>` with `--embed-download`, then run all tests, including `-m model`. Expected: PASS.
- [ ] **Step 5:** Commit: "Embeddings: a pinned local embedder with candidate models".

### Task 7: Bake-off on the tuning set, then freeze

**Files:**
- Create: `references/results/2026-12-08-retrieval-tuning.md` (and `.json`)
- Modify: `src/ragnaroq/serve/embed.py` (`DEFAULT`; keep only the chosen pin and the reference pin), `src/ragnaroq/serve/fusion.py` (`RRF_K`), `src/ragnaroq/serve/search.py` (`HYBRID_DEFAULT: bool`)
- Test: `tests/test_release.py` (the numbers, added in Task 11)

**Interfaces:**
- Produces: `DEFAULT`, `RRF_K`, and `HYBRID_DEFAULT` (whether `auto` means hybrid when an index exists). Task 10 may only set `HYBRID_DEFAULT` to False, never True.

- [ ] **Step 1:** For each candidate, run `ragnaroq evaluate references/names/tuning --chunking references/retrieval/tuning.questions.jsonl --retriever bm25 --retriever vector --retriever hybrid --embed-model NAME`. Then run the same three retrievers on `references/chunking/generated.questions.jsonl` as a regression check. Run one model at a time, with nothing else running.
- [ ] **Step 2:** For the best two models, try `RRF_K` in {20, 60, 100} on tuning.
- [ ] **Step 3:** Measure for each model, on the 4-CPU machine:
  - seconds to embed 1,000 chunks of the corpus;
  - query latency (median of 50 queries);
  - model size and peak memory.
- [ ] **Step 4:** Choose:
  - `DEFAULT` = the best tuning MRR (hybrid) among the small candidates, and within 0.01 MRR, the fastest;
  - `RRF_K` = the best of the three;
  - `HYBRID_DEFAULT = True` only if hybrid MRR beats BM25 MRR on tuning.

  Write the report with every number, the choice and the rule.
- [ ] **Step 5:** Commit: "Retrieval: choose the embedding model and the fusion on the tuning set".

### Task 8: The vector index on disk, and `ragnaroq index --embed`

**Files:**
- Create: `src/ragnaroq/serve/index.py`
- Modify: `src/ragnaroq/cli.py`
- Test: `tests/test_serve_index.py`

**Interfaces:**
- Consumes: `Embedder`, `LocalEmbedder`, `ServedFolder`.
- Produces:
  - `INDEX_VERSION = "1"`;
  - `@dataclass IndexUpdate(key: str, embedded: int, reused: int, dropped: int, seconds: float)`;
  - `update_index(root: Path, embedder: Embedder, progress: Callable[[str], None] | None = None) -> IndexUpdate`;
  - `@dataclass VectorIndex(key: str, ids: list[str], text_sha: list[str], vectors: "np.ndarray")` with `row_of: dict[str, int]`;
  - `load_index(root: Path, key: str) -> VectorIndex | None`. It returns None when the index is missing or its version or key differs, and is never partial.
- Files under `.ragnaroq/index/<key>/`:
  - `vectors.f32` (raw little-endian float32, rows × dims);
  - `rows.jsonl` (`{"id", "text_sha256"}` per row, same order);
  - `index.json` (`{"index_version", "key", "repo", "revision", "pooling", "dims", "rows", "chunks_sha256", "ragnaroq"}`).
- The whole directory is written as a sibling temporary directory and swapped in by `os.replace` of the directory, with a fallback to per-file replace inside it. The swap must be atomic on Linux and macOS.

- [ ] **Step 1:** Write the failing tests (`HashingEmbedder`).
  - `test_first_update_embeds_every_chunk`.
  - `test_second_update_embeds_nothing`.
  - `test_a_chunk_whose_id_changed_but_text_did_not_is_reused`.
  - `test_removed_chunks_are_dropped`.
  - `test_two_builds_are_byte_identical`.
  - `test_a_killed_update_leaves_the_last_index`: monkeypatch the swap to raise; `load_index` gives the old one.
  - `test_index_embed_lists_no_chunk_in_changes_json`: compare `changes.json` before and after `--embed`.
  - `test_cli_index_embed_without_model_files_exits_1_before_writing`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement them.
  - Map each chunk to the SHA-256 of its `embedding_text`.
  - Reuse the old rows whose digest matches; embed the rest in chunk order.
  - `ragnaroq index FOLDER --embed` runs the normal index, then `update_index`, and prints `embedded N, reused M, dropped D in S s`.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: "Embeddings: an incremental vector index beside the chunks".

### Task 9: Hybrid search in Python, the command line and the server

**Files:**
- Modify: `src/ragnaroq/serve/search.py`, `src/ragnaroq/serve/mcp.py`, `src/ragnaroq/cli.py`
- Test: `tests/test_serve_search.py`, `tests/test_serve_mcp.py`

**Interfaces:**
- Consumes: `load_index`, `rrf`, `RRF_K`, `HYBRID_DEFAULT`, `LocalEmbedder`.
- Produces: `search(..., retriever="auto")` resolves as follows:
  - `hybrid` when `HYBRID_DEFAULT`, an index for the embedder's key exists, and the embedder loads;
  - otherwise `bm25`.

  `SearchResult.note` says why, in one line. `covered` is the chunks whose row digest matches their `embedding_text` digest; the rest rank by BM25 only. Explicit `vector` or `hybrid` without an index or model is a `ValueError` naming `ragnaroq index --embed` or `--embed-models`/`--embed-download`.

- [ ] **Step 1:** Write the failing tests (`HashingEmbedder`).
  - `test_auto_is_bm25_without_an_index_with_a_note`.
  - `test_auto_is_hybrid_with_an_index`, with `HYBRID_DEFAULT` monkeypatched True.
  - `test_a_stale_row_is_not_used_and_coverage_says_so`.
  - `test_filters_apply_to_the_vector_scan`.
  - `test_missing_model_files_fall_back_to_bm25_with_a_note`.
  - In the server: `test_search_reports_retriever_and_coverage`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement them.
  - Filtered rows → dot products against the query vector → the vector rank over covered chunks.
  - `rrf` with the BM25 rank.
  - The server loads the embedder once, on the first search that needs it, and reloads the index when `fresh()` returns a new folder.
- [ ] **Step 4:** Run the tests. Expected: PASS. Then run the full suite on 3.13.
- [ ] **Step 5:** Commit: "Serve: hybrid search when a vector index is present".

### Task 10: Score the held-out set once

**Files:**
- Create: `references/results/2026-12-08-retrieval-heldout.md` (and `.json`)
- Modify, only if the rule says so: `src/ragnaroq/serve/search.py` (`HYBRID_DEFAULT = False`)

- [ ] **Step 1:** At the frozen commit (record it), run `ragnaroq evaluate references/names/tuning --chunking references/retrieval/heldout.questions.jsonl --retriever bm25 --retriever vector --retriever hybrid` with the default model. This is the only time it runs.
- [ ] **Step 2:** Apply the rule: if hybrid MRR ≤ BM25 MRR on held-out, set `HYBRID_DEFAULT = False` and say so in the report. Publish the numbers as they came.
- [ ] **Step 3:** Commit: "Retrieval: the held-out set, scored once".

### Task 11: Release 0.6.0

**Files:**
- Modify:
  - `pyproject.toml`, `src/ragnaroq/__init__.py` (version `0.6.0`);
  - the tests that tie format stamps to the package version;
  - README.md, CHANGELOG.md, `docs/roadmap.md`;
  - new `docs/serving.md`;
  - `references/README.md`, `tests/test_release.py`.

**Interfaces:**
- `SCHEMA_VERSION`, `MANIFEST_VERSION` and the chunk and metadata format versions stay `0.4.2`, because the formats did not change.
- Separate any test that asserts they equal `__version__`, and state the rule in the CHANGELOG: a format's stamp changes only when the format does.

- [ ] **Step 1:** Write the failing release tests.
  - The version is 0.6.0 everywhere the package version appears.
  - The format stamps are unchanged.
  - Every number in the CHANGELOG 0.6.0 entry equals its report file:
    - tuning and held-out MRR and top-1/3/10 for BM25, vector and hybrid;
    - the generated-set regression numbers;
    - seconds per 1,000 chunks, query latency and index size.
  - `docs/serving.md` names the four tools exactly as `serve/mcp.py` registers them.
  - The README's MCP host snippet runs `ragnaroq serve`.
  - `test_upgrade_from_0_4_2_reads_and_lists_nothing`: index with the 0.4.2 stamps, then with 0.6.0; `changes.json` lists no chunk and no file is read.
- [ ] **Step 2:** Write the docs.
  - **README:** "Search and serve": `ragnaroq search`, `ragnaroq index --embed`, `ragnaroq serve`, a generic MCP host config (`{"command": "ragnaroq", "args": ["serve", "/path/to/folder"]}`), the extras, and what is local only.
  - **`docs/serving.md`:** the tools and their fields, filters, trust, the index files, determinism, and limits.
  - **CHANGELOG 0.6.0:** Added, Measured (both sets, speed, latency, size, memory, the 50,000-chunk timing from Review Focus 4), and Known limits.
  - **Roadmap:** 0.6 ✓ local, with remote next; 0.5 still to come.
- [ ] **Step 3:** Verify:
  - the full suite on 3.13 and 3.12;
  - ruff;
  - `ragnaroq evaluate references/demo`;
  - a build from `git archive HEAD`, then `twine check --strict` on both files;
  - a fresh venv: `pip install dist/*.whl` (core), then `ragnaroq search` on an indexed demo folder works with no extra installed.
  - Review Focus 4: a synthetic folder of 50,000 chunks (copies of the demo's chunk rows with new ids, written as an indexed `.ragnaroq/`): time `ServedFolder.open` and the median of 20 BM25 queries; record both in the CHANGELOG. Targets: load under 15 s, query under 1 s.
- [ ] **Step 4:** Commit: "Release 0.6.0: search, embeddings and a local MCP server".
