# Loading chunks into a vector database

`ragnaroq index ./folder` writes `.ragnaroq/chunks.jsonl`, with every chunk of the folder. `ragnaroq convert` writes one for a single PDF. Either file is built to load as it stands. Every line is one chunk:

```json
{"id": "6f1c…", "text": "…", "embedding_text": "…", "metadata": {…}, "anchors": […]}
```

- `id` is a UUID made from the file's path (its `file_id`), the file's content hash and the chunk's line ids (for a table's summary chunk, its table's id, as `p1-t2`: the table's number on its page), so it is stable for the same path, content and lines. Upsert by it. Two identical files at two paths have different ids; a renamed or edited file gets new ids. No two chunks of a file share an id.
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

**Upgrading from 0.3.** The first run on a 0.3 folder changes nearly every chunk (format, keys and cuts), so `changes.json` lists almost all of them and the store needs the whole folder embedded again; [Upgrading from 0.3](upgrading.md#upgrading-from-03) says what else changes.

**Upgrading from 0.6.1.** The first run of 0.6.2 lists nothing in `changes.json`, unless a file with something left unread was read once more and now says something else: then apply it as after any run ([Upgrading from 0.6.1](upgrading.md#upgrading-from-061)).

**Upgrading from 0.6.0, 0.6.0.post1 or 0.4.2.** The first run of 0.6.2 cuts every file again and reads none but one with something left unread, as the chunking rules are version 3, so every file is in `changed` and every chunk in `chunks_changed`, under the id it had; the chunk format is unchanged. Only the chunks of Markdown files differ: in `cite` and `parent_cite`, and the summary chunk of a Markdown table, and every chunk of a Markdown file that `ragnaroq.toml` cuts with `records`, also in `text` and `embedding_text`. Update those, and the chunks of a file that was read once more, and leave the rest ([Payload-only updates](#payload-only-updates) has the lines for this upgrade; [Upgrading from 0.6.0](upgrading.md#upgrading-from-060-or-060post1) says what else changes). Since 0.6.0 ragnaroq can also keep a vector index of the chunks itself, in `.ragnaroq/index/`, for its own search and MCP server ([serving.md](serving.md)); a store of your own is loaded as before.

**Upgrading from 0.4.1.** The first run on a 0.4.1 folder reads every PDF again, as the PDF reading is version 2, and any other file with something left unread, and cuts the rest again, as the chunking rules are version 3, so every file is in `changed` and `changes.json` lists every chunk once. A definition chunk whose cut changed, and, in a PDF whose ruled boxes are now read as text, a chunk whose lines changed (every chunk, for a PDF read wholly as tables) and the summary chunk of a table whose number on its page changed, as a summary's id is made from its table's number on the page (`p1-t2`) and the tables kept are numbered without gaps, has a new id, in `chunks_removed` and `chunks_added`. Such a summary can take the id that another summary of its page had; that id is then in `chunks_changed`, with the new summary's `text` and `embedding_text`. Every other chunk is in `chunks_changed`, stamped `0.4.2`, with its id unchanged, and its `text` and `embedding_text` too unless its file is a PDF that the new reading reads otherwise, a Markdown file or one that was read once more: update its payload, and embed it again only when its `embedding_text` changed ([Payload-only updates](#payload-only-updates) has the lines for this upgrade). [Upgrading from 0.4.1](upgrading.md#upgrading-from-041) says what else changes. A 0.4.1 `chunks.jsonl` could hold two chunks with one id; after the upgrade no id is repeated.

**Upgrading from 0.4.0.** The same, and every chunk also gains the keys `issuer` and `parties`; [Upgrading from 0.4.0](upgrading.md#upgrading-from-040) says what else changes.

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

## Keeping a database in step

A second `ragnaroq index` writes `changes.json`, which says what differs from the last run:

```json
{
  "added": ["<file id>"],
  "changed": ["<file id>"],
  "removed": ["<file id>"],
  "chunks_added": ["<chunk id>"],
  "chunks_changed": ["<chunk id>"],
  "chunks_removed": ["<chunk id>"],
  "reset": false
}
```

- **Upsert** `chunks_added` and `chunks_changed`. A changed chunk keeps its id because its path, its file's content and its lines are the same; the file was read again (other settings, another reader version), or only re-chunked (the file is not read again; its chunks are made again from the stored `document.json` because of another `--chunk-chars`, an override in `ragnaroq.toml` or a new chunking rule), and the chunk's text, status, rules or other metadata may differ. A chunk is also in `chunks_changed`, though its file did not change, when only its `issuer` or `parties` changed: a new file renamed a group, `[names]`, `[confirm]` or `[reject]` was edited, or the names stage was turned on or off. Its `text` and `embedding_text` are then the same, so its embedding can stay ([Payload-only updates](#payload-only-updates)). A chunk whose lines or cut changed has a new id: its old id is in `chunks_removed` and the new one in `chunks_added`. So has a table's summary chunk when a new reading finds another number of tables before its table on the page, and it can then take the id another table's summary had, which is in `chunks_changed` with a new `text` and `embedding_text`. A file whose content changed gets new ids: its old ones are in `chunks_removed` and its new ones in `chunks_added`.
- **Delete** `chunks_removed`.
- **On `reset`, drop every chunk whose id is not in `chunks.jsonl`.** `reset` is `true` when there was no usable last run to compare with (the first run, or a manifest that is missing or cannot be read), so `changes.json` cannot list what to delete.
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

On the upgrade to 0.6.2 from 0.4.1 or 0.4.0, every file is read or cut again and so is in `changed`, and that line picks no chunk. On that upgrade a chunk in `chunks_changed` keeps its `text` and `embedding_text` (definition chunks whose cut changed get new ids), unless its file is one of three kinds. In a PDF that the new reading reads otherwise, ruled boxes that are now read as text can change the headings or the title in its chunks' `embedding_text`, and a table's summary can take the id another table's summary had. In a Markdown file, the summary of a table, and every chunk that is cut with `records`, names its lines in a new way. And in a file that was read once more for what the last run left unread, any chunk can differ. So take every chunk whose `embedding_text` is the one you embedded (`embedded` here: what your store holds, by id), then embed and upsert the rest of `chunks_changed` with `chunks_added`, and delete `chunks_removed`:

```python
# the first run of 0.6.2 on a 0.4.1 or 0.4.0 folder only
relabelled = [i for i in changes["chunks_changed"] if by_id[i]["embedding_text"] == embedded.get(i)]
```

A store that does not keep what it embedded can embed and upsert the chunks of Markdown files, and take the rest of `changes["chunks_changed"]` as `relabelled`, at the risk of a few outdated vectors: on the reference sets every chunk of a PDF that kept its id kept its `embedding_text`.

On the upgrade to 0.6.2, from 0.6.0, 0.6.0.post1 or 0.4.2, every file is cut again and so is in `changed`, and that first line picks no chunk either. Only two kinds of chunk differ: those of Markdown files, and those of a file that was read once more for what the last run left unread. Set the payload of each one whose `embedding_text` is the one you embedded, embed and upsert the others (such as the summary of a Markdown table, and the chunks of a Markdown file cut with `records`) with `chunks_added`, delete `chunks_removed`, and leave every other chunk as it is:

```python
# the first run of 0.6.2 on a 0.6.0, 0.6.0.post1 or 0.4.2 folder only
manifest = json.loads(Path(".ragnaroq/manifest.json").read_text())
again = {file["file_id"] for file in manifest["files"] if file["attempts"]}  # read once more
differ = [
    i
    for i in changes["chunks_changed"]
    if by_id[i]["metadata"]["file_type"] == "md" or by_id[i]["metadata"]["file_id"] in again
]
relabelled = [i for i in differ if by_id[i]["embedding_text"] == embedded.get(i)]
```

A store that does not keep what it embedded can embed and upsert every chunk of `differ`.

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
