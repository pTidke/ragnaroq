# Loading chunks into a vector database

`ragnaroq index ./folder` writes `.ragnaroq/chunks.jsonl`, with every chunk of the folder. `ragnaroq convert` writes one for a single file. Either file is built to load as it stands. Every line is one chunk:

```json
{"id": "6f1c…", "text": "…", "embedding_text": "…", "metadata": {…}, "anchors": […]}
```

- `id` is a UUID made from the file's path (its `file_id`), the file's content hash and the chunk's line ids (for a table's summary chunk, its table's id, as `p1-t2`: the table's number on its page), so it is stable for the same path, content and lines. Upsert by it. Two identical files at two paths have different ids; a renamed or edited file gets new ids ([its vectors can stay](#keeping-the-vectors-of-a-file-that-moved) when it was only renamed). No two chunks of a file share an id.
- `embedding_text` is what to embed. `text` is what to show. `text` is the file's own text, raw: escape it before you render it as Markdown or HTML.
- `metadata` is flat: every value is a string, integer, float or boolean, or, for six keys (`dates`, `periods`, `references`, `terms`, `issuer`, `parties`), a non-empty list of strings. There are no nulls, no nesting, and every chunk has the same keys. It loads into stores that reject nested or null metadata. In 0.3 every value was a scalar; the lists are new in 0.4 (`issuer` and `parties` in 0.4.1), so a store can filter on them.
- `anchors` is the full list of places the chunk came from. `metadata["anchors_json"]` holds the same list as a string. It is cut to 20,000 bytes if needed, by dropping whole anchors from the end, so it is always valid JSON; a cut chunk carries the rule `chunk.anchors-truncated` in `metadata["rules"]`.
- `metadata["cite"]` is a citation you can show as it is: `native.pdf, p. 1`, `rates.xlsx, Rates!A1:D12`, `guide.docx, ¶18–¶24`.
- A table chunk of a file that is not a PDF holds a group of rows that fits `chunk_chars` (1,200 characters by default), with the table's header row repeated above it, so a long CSV or sheet never makes one record too large for Pinecone's 40 KB metadata limit. Only a single row longer than `chunk_chars` is a larger chunk. Only the rows and columns that hold a cell are shown, so a stray value far across a sheet does not widen every chunk. A PDF table is one chunk, or, when it is longer than `chunk_chars` and stands on several pages, one for each of them. Each table also has a `summary` chunk. Its `embedding_text` labels each cell with its header (`Sheet › Column: value`); `text` stays the Markdown grid.
- A text chunk is one of the pieces its document's strategy cuts: never a cut word, and a sentence only when it is longer than `chunk_chars`. The metadata is well under Pinecone's limit: `anchors_json` is capped at 20,000 bytes and each list at 50 values.

| Key | Meaning |
| --- | --- |
| `schema_version`, `file_type` | Output version; `pdf`, `xlsx`, `docx` … |
| `file_id`, `path`, `file_sha256` | The file: a UUID made from its path, its path, its content hash |
| `kind` | `text`, `table`, `image`, `definition` (a defined term and its definition) or `summary` (a short description of a table) |
| `status`, `rules`, `sources` | `accepted`, `flagged` or `blocked`; the rules that fired and the readers used, comma-separated. Filter on `status` |
| `cite` | Short citation |
| `part`, `part_index` | The page, sheet or slide: its name (`p. 3` for a PDF) and its number |
| `page_first`, `page_last` | PDF page numbers; `0` for other files |
| `heading`, `title` | The heading the chunk sits under, and the document title; `""` when there is none |
| `chars` | Length of `text` |
| `anchors_json` | The anchors as JSON text |
| `image_path` | The saved image on an `image` chunk, else `""` |
| `strategy` | The chunking strategy that made the chunk (`sentences`, `numbered-paragraphs`, …) |
| `parent_id`, `parent_cite` | The chunk's parent (section, numbered paragraph, question, table, slide or record): a UUID and a citation, the same on every chunk of that parent. Match a small chunk, then fetch its siblings by `parent_id` |
| `heading_path` | The headings above the chunk, `Part II › Section 4`; `""` when there is none |
| `dates` | List of the ISO dates in the chunk, in order, each once; `[""]` when there are none. A date that cannot be written as ISO without guessing (`05/01/2026`) is not in it |
| `date_first`, `date_last` | The earliest and latest of those dates as integers, `YYYYMMDD`; `0` when there is none. Use them for range filters |
| `periods` | List of the normalised periods (`2026/2027`, `2026-04-01/2027-03-31`); `[""]` when none |
| `references` | List of the normalised references (`section 10(46)`, `notification 1/2026`: lower case, `No.` dropped); `[""]` when none |
| `terms` | List of the defined terms the chunk uses; `[""]` when none |
| `issuer` | List of the names of the document's issuing body, the same on every chunk of the document; `[""]` when none |
| `parties` | List of the names of the document's parties, the same on every chunk of the document; `[""]` when none |
| `scripts` | The chunk's script (`Latn`, `Deva`). A table, a chunk led by a heading in another script, and a last chunk that a trailing heading in another script joined, may name two: `Deva+Latn` |
| `part_of` | `2/3` when a unit was split into three pieces and this is the second, else `""` |

A chunk's list holds at most 50 values. A scalar key is `""` or `0` when it has nothing to say. `scripts` is the scripts of the whole lines the chunk touches, so it can name a script the chunk's own text lacks.

**Upgrading to 0.7.7.** The first run of 0.7.7 on a folder of 0.7.6, of 0.7.5, of 0.7.4, of 0.7.3 or of 0.7.2 reads no file again and lists nothing for it. Only a folder that 0.7.2 indexed with `--trust-native` or `--same-letters` has the files that the switch concerns in `changed`, and their chunks in `chunks_changed`, though they say what they said. On a folder of 0.7.1 or of 0.7.0 it reads the Word, HTML, Markdown, PowerPoint and Excel files again: each of them is in `changed`, and each of its chunks in `chunks_changed`, `chunks_added` or `chunks_removed`, though few of them differ. On a folder of any older release it reads every file again, so every file is in `changed` and every chunk in one of those three lists. From 0.6.2 and 0.6.1, the chunks of PDFs differ, and of other files only the few that hold a raised number, such as a footnote mark, or what else 0.7.1 and 0.7.2 read in another way. [Payload-only updates](#payload-only-updates) has the lines that find the chunks to embed again. What else changes depends on the release you come from: [0.7.6](upgrading.md#upgrading-from-076), [0.7.5](upgrading.md#upgrading-from-075), [0.7.4](upgrading.md#upgrading-from-074), [0.7.3](upgrading.md#upgrading-from-073), [0.7.2](upgrading.md#upgrading-from-072), [0.7.1](upgrading.md#upgrading-from-071), [0.7.0](upgrading.md#upgrading-from-070), [0.6.2](upgrading.md#upgrading-from-062), [0.6.1](upgrading.md#upgrading-from-061), [0.6.0](upgrading.md#upgrading-from-060-or-060post1), [0.4.2](upgrading.md#upgrading-from-042), [0.4.1](upgrading.md#upgrading-from-041), [0.4.0](upgrading.md#upgrading-from-040) or [0.3](upgrading.md#upgrading-from-03).

### Filtering on the lists

An empty list is written `[""]`, not `[]`, because Chroma refuses an empty list and every chunk keeps the same keys. So a filter that asks for a value never matches an empty list, and to keep only the chunks that have a value, leave `[""]` out. For dates, `date_first > 0` does it on every store.

The filters below pick the chunks that mention the date `2026-01-05` (swap the key for `periods`, `references`, `terms`, `issuer` or `parties`). The Chroma and Qdrant lines were run against the chunks of the generated reference folder (Chroma 1.5.9, Qdrant's in-memory client); the Pinecone and pgvector lines were not run against a live service. The `issuer` and `parties` lines take the same form as the `dates` line of the same store; Chroma's and Qdrant's were run too.

- **Pinecone**: `$in` matches a list when any of its values is in the array. `index.query(vector=v, top_k=5, filter={"dates": {"$in": ["2026-01-05"]}})`. For a range, `{"date_first": {"$gte": 20260101}, "date_last": {"$lte": 20261231}}`. Pinecone takes a list of strings only, which is why the six lists hold strings.
  - By issuer: `index.query(vector=v, top_k=5, filter={"issuer": {"$in": ["Acme Ltd"]}})`. By party: `index.query(vector=v, top_k=5, filter={"parties": {"$in": ["Acme Ltd"]}})`.
- **Chroma**: `$contains` checks a list for one value. `collection.query(query_embeddings=[v], n_results=5, where={"dates": {"$contains": "2026-01-05"}})`. Only chunks that have a date: `where={"dates": {"$not_contains": ""}}`. A range: `where={"$and": [{"date_first": {"$gte": 20260101}}, {"date_last": {"$lte": 20261231}}]}`.
  - By issuer: `collection.query(query_embeddings=[v], n_results=5, where={"issuer": {"$contains": "Acme Ltd"}})`. By party: `collection.query(query_embeddings=[v], n_results=5, where={"parties": {"$contains": "Acme Ltd"}})`.
- **Qdrant**: `MatchAny` on an array payload field matches when any of its values is in the list. `client.query_points("chunks", query=v, limit=5, query_filter=models.Filter(must=[models.FieldCondition(key="dates", match=models.MatchAny(any=["2026-01-05"]))]))`. Without the empty ones: `models.Filter(must_not=[models.FieldCondition(key="dates", match=models.MatchAny(any=[""]))])`.
  - By issuer: `client.query_points("chunks", query=v, limit=5, query_filter=models.Filter(must=[models.FieldCondition(key="issuer", match=models.MatchAny(any=["Acme Ltd"]))]))`. By party: `client.query_points("chunks", query=v, limit=5, query_filter=models.Filter(must=[models.FieldCondition(key="parties", match=models.MatchAny(any=["Acme Ltd"]))]))`.
- **pgvector**: with `metadata` as a `jsonb` column, `?|` is true when any of the strings is a value of the array. `db.execute("SELECT id, text FROM chunks WHERE metadata->'dates' ?| %s::text[] ORDER BY embedding <=> %s LIMIT 5", (["2026-01-05"], v))`. Without the empty ones: `WHERE NOT (metadata->'dates' ? '')`. An index on the key (`CREATE INDEX ON chunks USING gin ((metadata->'dates'))`) makes it quick.
  - By issuer: `db.execute("SELECT id, text FROM chunks WHERE metadata->'issuer' ?| %s::text[] ORDER BY embedding <=> %s LIMIT 5", (["Acme Ltd"], v))`. By party: `db.execute("SELECT id, text FROM chunks WHERE metadata->'parties' ?| %s::text[] ORDER BY embedding <=> %s LIMIT 5", (["Acme Ltd"], v))`.

**Chroma releases.** Chroma accepts a list as a metadata value from release 1.5.0 (9 February 2026). Chroma's own changelog announces it in its February 2026 entry, [Metadata arrays](https://www.trychroma.com/changelog/metadata-arrays) (trychroma.com/changelog/metadata-arrays), with `$contains` and `$not_contains` for arrays; that page does not name a release number, so the number comes from running it: `chromadb` 1.4.1, the release before 1.5.0, refuses a chunk's metadata (`Expected metadata value to be a str, int, float, bool, SparseVector, or None, got [...] which is a list`), and 1.5.0 takes it and answers `$contains`. Before 1.5.0, load `chunks.jsonl` into Chroma with each list joined into a string, or upgrade.

### Showing a repeated text once

`chunks.jsonl` holds the chunks of every copy of a file, so a store can give the same text several times. `ragnaroq search` [folds them](serving.md#copies-and-repeated-text). In your own store, ask for more hits than you need, make each a dict with its `id`, `text` and `metadata`, best first, and keep the best of those with the same text under the same headings:

```python
once, also_at, first = [], {}, {}  # `also_at`: by the id of a hit, where else its text stands
for hit in hits:
    kept = first.setdefault((hit["text"], hit["metadata"]["heading_path"]), hit)
    if kept is hit:
        once.append(hit)
        also_at[hit["id"]] = []
    else:
        also_at[kept["id"]].append(hit["metadata"]["cite"])
```

It knows only the places that the store returned, where `ragnaroq search` names them all.

## Keeping a database in step

A second `ragnaroq index` writes `changes.json`, which says what differs from the last run:

```json
{
  "run": 8,
  "before": "<SHA-256 of the chunks.jsonl of the last run>",
  "after": "<SHA-256 of the chunks.jsonl of this run>",
  "added": ["<file id>"],
  "changed": ["<file id>"],
  "removed": ["<file id>"],
  "chunks_added": ["<chunk id>"],
  "chunks_changed": ["<chunk id>"],
  "chunks_removed": ["<chunk id>"],
  "moved": [{"from": "<path>", "to": "<path>", "chunks": [["<old chunk id>", "<new chunk id>"]]}],
  "reset": false
}
```

- **Upsert** `chunks_added` and `chunks_changed`. A changed chunk keeps its id because its path, its file's content and its lines are the same; the file was read again (other settings, another reader version, another picture on a page), or only judged again (a new trust rule, `--trust-native` or `--same-letters`; the file is not read again, and it is listed only when its status or something in its chunks is not what it was), or only re-chunked (the file is not read again; its chunks are made again from the stored `document.json` because of another `--chunk-chars`, an override in `ragnaroq.toml` or a new chunking rule), and the chunk's text, status, rules or other metadata may differ. A chunk is also in `chunks_changed`, though its file did not change, when only its `issuer` or `parties` changed: a new file renamed a group, `[names]`, `[confirm]` or `[reject]` was edited, or the names stage was turned on or off. Its `text` and `embedding_text` are then the same, so its embedding can stay ([Payload-only updates](#payload-only-updates)). A chunk whose lines or cut changed has a new id: its old id is in `chunks_removed` and the new one in `chunks_added`. So has a table's summary chunk when a new reading finds another number of tables before its table on the page, and it can then take the id another table's summary had, which is in `chunks_changed` with a new `text` and `embedding_text`. A file whose content changed gets new ids: its old ones are in `chunks_removed` and its new ones in `chunks_added`.
- **Delete** `chunks_removed`.
- **On `reset`, drop every chunk whose id is not in `chunks.jsonl`.** `reset` is `true` when there was no usable last run to compare with (the first run, or a manifest that is missing or cannot be read), so `changes.json` cannot list what to delete.
- **After a missed run, do the same.** Each run overwrites `changes.json`, and its lists lead from the chunks of the last run (`before`) to those of this one (`after`). [Seeing that a run was missed](#seeing-that-a-run-was-missed) has the lines.
- Every chunk also carries `file_id`, so a store can delete a file's chunks by filter.

Ids are stable: the same path, file content and lines give the same ids, so loading the same run twice does not duplicate anything. The snippets below upsert every chunk, which is always safe; to send only what changed, filter `chunks` on `chunks_added` and `chunks_changed`.

To embed, use any model. The snippets below use `embed(texts)` for yours, and read a folder index at `.ragnaroq/`.

```python
import json
from pathlib import Path

index = Path(".ragnaroq")
chunks = [json.loads(line) for line in (index / "chunks.jsonl").read_text().splitlines()]
changes = json.loads((index / "changes.json").read_text())
removed = changes["chunks_removed"]  # ids that are no longer in chunks.jsonl
vectors = embed([chunk["embedding_text"] for chunk in chunks])
```

### Seeing that a run was missed

Save `after` with your store each time it has taken a run. The next time, compare it:

```python
# applied: the `after` that you saved last, or None
by_id = {chunk["id"]: chunk for chunk in chunks}
if changes["after"] == applied:  # the store holds these chunks already
    upsert, delete = [], []
elif changes["before"] == applied:  # it holds the chunks that the lists start from
    upsert = [by_id[i] for i in changes["chunks_added"] + changes["chunks_changed"]]
    delete = changes["chunks_removed"]
else:  # it missed a run, this is its first load, or there was a reset
    upsert = chunks
    delete = [i for i in stored_ids if i not in by_id]  # stored_ids: every id that your store holds
# forget the saved `after`, let the store take both, and then save changes["after"]
```

For the lines of a store below, set `chunks, removed = upsert, delete` before you embed, and skip the upsert when `chunks` is empty: Qdrant and Chroma refuse an empty one. `stored_ids` comes from the store:

```python
# Qdrant, a page at a time
stored_ids, page = [], None
while True:
    points, page = client.scroll("chunks", limit=1000, offset=page, with_payload=False)
    stored_ids += [point.id for point in points]
    if page is None:
        break
# Chroma
stored_ids = collection.get(include=[])["ids"]
# Pinecone, a serverless index
stored_ids = [i for page in index.list() for i in page]
# pgvector
stored_ids = [str(i) for (i,) in db.execute("SELECT id FROM chunks")]
```

The lines for Qdrant and Chroma were run on a folder of which the store had missed a run (Qdrant's in-memory client, Chroma 1.5.9); those for Pinecone and pgvector were not run against a live service.

- `before` and `after` are the SHA-256 of `chunks.jsonl`, so they are right also when the index was made again from nothing or restored from a copy, and when a run was killed. A run that changed nothing may be missed: its `before` and `after` are the same.
- Forget the saved `after` before you change the store. A load that fails half-way leaves the store with chunks of two runs, and the next load must then be a whole one.
- `before` is `""` when it is not known: on a `reset`, and in the first run after one of 0.7.2 or older, which did not record it. If your store is in step at that upgrade, apply the lists of that run as they are, and save its `after`.
- `run` is for people and logs: it rises by one each run, so it says how many a store has missed. Do not compare it to decide. It starts at 1 again when `changes.json` is gone, it goes back with an index that is restored from a copy, and a run that was killed after it wrote `changes.json` counts.
- A run writes `chunks.jsonl` first and `changes.json` after it. If you may read them while a run is working, check that `after` is the SHA-256 of the `chunks.jsonl` you read, and read both again if it is not.

### Keeping the vectors of a file that moved

When a file is renamed, or moved to another folder, its chunks get new ids: the old ones are in `chunks_removed`, the new ones in `chunks_added`. So the lists above are enough, and embed its text again. To spare that, take the vectors that your store holds under the old ids. `moved` pairs the ids of the chunks whose `embedding_text` stayed the same:

```python
# by new id, the old one
moved = {new: old for move in changes["moved"] for old, new in move["chunks"]}
if changes["before"] != applied:  # the store missed a run: what it holds may be of another text
    moved = {}
```

Ask the store for them before it deletes anything:

```python
held = {}  # the vectors that the store has, by old id
if moved:
    # Qdrant
    points = client.retrieve("chunks", list(moved.values()), with_payload=False, with_vectors=True)
    held = {point.id: point.vector for point in points}
    # Chroma
    found = collection.get(ids=list(moved.values()), include=["embeddings"])
    held = dict(zip(found["ids"], found["embeddings"]))
    # Pinecone, in batches when there are many
    held = {i: vector.values for i, vector in index.fetch(ids=list(moved.values())).vectors.items()}
    # pgvector
    rows = db.execute("SELECT id, embedding FROM chunks WHERE id = ANY(%s::uuid[])", (list(moved.values()),))
    held = {str(i): vector for i, vector in rows}
```

Then embed only the rest. This gives `vectors` in the order of `chunks`, as the lines for each store below expect it:

```python
kept = {new: held[old] for new, old in moved.items() if old in held}
others = [chunk for chunk in chunks if chunk["id"] not in kept]
if others:
    kept |= zip([chunk["id"] for chunk in others], embed([chunk["embedding_text"] for chunk in others]))
# all in one form: Chroma refuses lists beside the arrays that it gives back
vectors = [[float(value) for value in kept[chunk["id"]]] for chunk in chunks]
```

The lines for Qdrant and Chroma were run on a folder with a renamed file and a renamed folder (Qdrant's in-memory client, Chroma 1.5.9); those for Pinecone and pgvector were not run against a live service. `ragnaroq index --embed` needs none of this: [its own vector index](serving.md#the-vector-index) keeps the vector of every text it has.

## Qdrant

```python
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, PointIdsList, VectorParams

client = QdrantClient(":memory:")  # or QdrantClient(url=...)
if not client.collection_exists("chunks"):
    client.create_collection("chunks", vectors_config=VectorParams(size=len(vectors[0]), distance=Distance.COSINE))
if removed:
    client.delete("chunks", points_selector=PointIdsList(points=removed))
client.upsert("chunks", [
    PointStruct(id=c["id"], vector=v, payload={"text": c["text"], **c["metadata"]})
    for c, v in zip(chunks, vectors)
])
```

## Chroma

```python
import chromadb

collection = chromadb.PersistentClient("chroma").get_or_create_collection("chunks")
if removed:
    collection.delete(ids=removed)
collection.upsert(
    ids=[c["id"] for c in chunks],
    documents=[c["text"] for c in chunks],
    embeddings=vectors,
    metadatas=[c["metadata"] for c in chunks],
)
```

## Pinecone

```python
from pinecone import Pinecone

index = Pinecone(api_key="…").Index("chunks")
if removed:
    index.delete(ids=removed)
index.upsert(vectors=[
    {"id": c["id"], "values": v, "metadata": {"text": c["text"], **c["metadata"]}}
    for c, v in zip(chunks, vectors)
])
```

Pinecone limits a record's metadata to about 40 KB, including `text` if you store it there. `anchors_json` is capped at 20,000 bytes, so it leaves room; keep the rest under the limit too.

## pgvector

```python
import psycopg
from pgvector.psycopg import register_vector

with psycopg.connect("dbname=chunks") as db:
    register_vector(db)
    db.execute(
        "CREATE TABLE IF NOT EXISTS chunks (id uuid PRIMARY KEY, text text, embedding vector(%s), metadata jsonb)"
        % len(vectors[0])
    )
    if removed:
        db.execute("DELETE FROM chunks WHERE id = ANY(%s::uuid[])", (removed,))
    for c, v in zip(chunks, vectors):
        db.execute(
            "INSERT INTO chunks VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO UPDATE "
            "SET text = EXCLUDED.text, embedding = EXCLUDED.embedding, metadata = EXCLUDED.metadata",
            (c["id"], c["text"], v, json.dumps(c["metadata"])),
        )
```

Weaviate, LanceDB and Milvus take the same fields: use `id` as the object id, `embedding_text` for the vector and `metadata` as properties.

## Payload-only updates

A chunk in `chunks_changed` whose file is not in `changed` was only relabelled: its `issuer` or `parties` changed, and its `text` and `embedding_text` did not. Set its payload and keep its vector. After an edit of `[names]`, `[confirm]` or `[reject]`, or with the names stage turned on or off, it is every chunk those changes list. Embed and upsert the rest of `chunks_added` and `chunks_changed` as above.

```python
by_id = {chunk["id"]: chunk for chunk in chunks}
changed_files = set(changes["changed"])
relabelled = [i for i in changes["chunks_changed"] if by_id[i]["metadata"]["file_id"] not in changed_files]
```

On the first run of 0.7.7 on a folder of an older release, each file that is read again is in `changed`, and that line picks none of its chunks: from 0.7.6, 0.7.5, 0.7.4 and 0.7.3 there is none, and from 0.7.2 there is none either, but the files that are judged for `--trust-native` or `--same-letters` are listed in the same way; from 0.7.1 and 0.7.0 they are the Word, HTML, Markdown, PowerPoint and Excel files, and from an older release every file. Take every chunk of `chunks_changed` whose `embedding_text` is the one you embedded (`embedded` here: what your store holds, by id), then embed and upsert the rest of `chunks_changed` with `chunks_added`, and delete `chunks_removed`:

```python
# the first run of 0.7.7 on a folder of an older release only
relabelled = [i for i in changes["chunks_changed"] if by_id[i]["embedding_text"] == embedded.get(i)]
```

A store that does not keep what it embedded takes all of `changes["chunks_changed"]` as `relabelled` when it comes from 0.7.6, 0.7.5, 0.7.4, 0.7.3 or 0.7.2 and no file changed since, and embeds and upserts every chunk of it when it comes from 0.7.1 or 0.7.0: they are the chunks of the files that were read again. Coming from 0.6.2 or older, it can embed and upsert the chunks of PDF files (`file_type` `pdf`), coming from 0.6.0 or older those of Markdown files (`md`) too, and take the rest of `changes["chunks_changed"]` as `relabelled`, at the risk of an outdated vector where a file that is not a PDF holds a raised or a lowered number, text in a font such as Symbol, or Word's hyphen that never breaks, its tab to a fixed place or one of its symbols.

Qdrant replaces each point's payload:

```python
from qdrant_client.models import OverwritePayloadOperation, SetPayload

if relabelled:
    client.batch_update_points("chunks", [
        OverwritePayloadOperation(overwrite_payload=SetPayload(
            payload={"text": by_id[i]["text"], **by_id[i]["metadata"]}, points=[i]
        ))
        for i in relabelled
    ])
```

Chroma updates the metadata and leaves the embedding:

```python
if relabelled:
    collection.update(ids=relabelled, metadatas=[by_id[i]["metadata"] for i in relabelled])
```

Pinecone sets the metadata of one record at a time:

```python
for i in relabelled:
    index.update(id=i, set_metadata={"text": by_id[i]["text"], **by_id[i]["metadata"]})
```

pgvector updates the row:

```python
with psycopg.connect("dbname=chunks") as db:
    for i in relabelled:
        db.execute("UPDATE chunks SET metadata = %s WHERE id = %s", (json.dumps(by_id[i]["metadata"]), i))
```

The Qdrant and Chroma lines were run on an index upgraded from 0.4.0 (Chroma 1.5.9, Qdrant's in-memory client): the payloads gained the two keys and every vector stayed. The Pinecone and pgvector lines were not run against a live service.
