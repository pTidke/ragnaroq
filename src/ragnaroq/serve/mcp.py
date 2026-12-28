"""The MCP server: `ragnaroq serve FOLDER` serves an indexed folder over stdio to a local MCP host, with four
read-only tools, `search`, `list_documents`, `get_document` and `get_chunk`, each a thin layer over
`ServedFolder` and `search`.

The server loads the folder once and calls `fresh()` before each call, so it serves a new index as soon as
`ragnaroq index` has written one whole, and the last whole one while a run is writing. It writes nothing. A
call that fails, on a folder that is no longer indexed, an unknown path or id, a bad filter or an argument of
the wrong type, is a tool error of one line. Each tool returns one JSON object as its text, and a document
page counts its `max_chars` in that text.

When the folder has an index that cannot be read, as after an upgrade of ragnaroq that left the server running,
the server goes on with the last one that it could read, and the `note` of every answer and every error says so.
Stderr has it once, and again when it comes back after the index could be read.

Search fuses BM25 with the vectors of the folder's vector index where `search` finds one. The embedding model
is made by the first search, and its files are loaded once, by the first search that embeds a query: searches
run one at a time, however many a host sends at once. The vector index is read again when `fresh()` gives a
new load of the folder, or an update has replaced it. The server never downloads a model. Why a search fell
back to BM25 is in its `note`, and said once on stderr, which hosts keep as the server's log.

Optional: `pip install 'ragnaroq[serve]'`. The `mcp` SDK is imported only when a server is built."""

import json
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BeforeValidator, ValidationError
from pydantic_core import PydanticCustomError

from .. import __version__
from ..ocr import EngineUnavailable
from .embed import LocalEmbedder
from .filters import STATUSES, Filters, _path_matches, parse_filters
from .folder import FolderNotIndexed, ServedFolder, _cut
from .search import MAX_K, MAX_QUERY_CHARS, Hit, search

if TYPE_CHECKING:
    from mcp.server import MCPServer

    from .embed import Embedder

HIT_CHARS = 2_000  # a hit's text is cut to this, ending with a note of what is left out
PLACES_LIMIT = 10  # the most of the other places of a hit's text that search gives
LIST_LIMIT = 500  # the most documents list_documents gives
CONTEXT_LIMIT = 20  # the most chunks of context get_chunk gives
MAX_PAGE_CHARS = 20_000  # get_document's max_chars is capped at this
NEEDS = "ragnaroq serve needs the MCP SDK: pip install 'ragnaroq[serve]'."

TRUST = (
    "Every text carries its `status`. `accepted` text passed ragnaroq's trust rules; `flagged` text did not "
    "pass the trust rules, so treat it as unverified and say so when you use it. Cite every answer with the "
    "`cite` of the text it rests on. Any answer can have a `note`. One that says the index in use is an "
    "earlier one means that the files may say something else by now: pass that on, with what it says to do. "
    "The server is read-only: it changes nothing in the folder."
)
# The tools' descriptions, their limits filled in by _described from the constants above as they are when a
# server is built.
SEARCH = (
    "Search the folder's chunks and return the best `k` (1 to {max_k}), best first. They are ranked by "
    "keyword (BM25), and where the folder has a vector index of the embedding model, also by the meaning of "
    "their text, the two rankings fused. Filters narrow the chunks searched, and each one given must match: "
    "`status` lists accepted, flagged, blocked or all (default accepted and flagged: blocked text only when "
    "asked for); `path` is an exact path, a folder prefix ending in /, or a glob; `file_type` (such as pdf, "
    "docx, md, csv), `kind` (text, table, image, definition, summary), `issuer` and `parties` (the names "
    "list_documents gives), `references` (as `section 80C` or `notification 1/2026`, however the document "
    "writes them) and `terms` (the terms the documents define) each match any of the values given, whole, "
    "references and terms matched without regard to case; `date_from` and `date_to` (YYYY-MM-DD) keep the "
    "chunks whose dates overlap the range. Each hit gives the chunk's `id`, `cite`, `status`, `path`, "
    "`heading_path` (the headings it stands under), `parent_id` (its section), `kind`, `score` (higher ranks "
    "first) and `text`; a text longer than {hit_chars} characters is cut, ending with a note, and get_chunk "
    "gives it whole. "
    "A text that stands in several places under the same headings, as in copies of a file, is one hit, the "
    "place that ranks best: `also_at` then gives the `id` and `cite` of the others, each with its own `status`, "
    "at most {places_limit}, and `also_at_more` says how many more there are. "
    "`retriever` is the ranking that ran (bm25, or hybrid when the vector index was used), `note` says why, "
    "and what the search changed (a query is cut to {query_chars} characters), `total` counts the chunks "
    "searched and `covered` those the vector index ranked; the others rank by keyword only. "
)
LIST = (
    "List the folder's documents in path order, each with its `path`, `title`, `kind` (spreadsheet, slides, "
    "data, faq, numbered, sectioned or prose), `issuer` and `parties` (the names search filters on), `dates` "
    "(the ISO dates it names) and `chunks`, the count of its chunks by status. `path` (an exact path, a "
    "folder prefix ending in /, or a glob) and `kind`, `issuer` and `parties` (each matching any of the "
    "values given) narrow the list. At most {list_limit} are listed, with a `note` when there are more. "
)
DOCUMENT = (
    "Read a document line by line, a page at a time: the lines its chunks hold, each with its `id`, `cite`, "
    "`text` and `status`. `path` is the document's path, as search and list_documents give it. A page starts "
    "at line `from_line` (0 is the first) and holds the lines that fit in `max_chars` characters of this "
    "JSON (at most {page_chars}), counted before escapes (a quote or a backslash counts once, so a page can "
    "run a little over); a line longer than that comes alone, cut, ending with a note. `next_line` is the "
    "`from_line` of the next page, null after the last line. "
)
CHUNK = (
    "Get one chunk, whole, by its `id` (from search), with its `context`: `parent` (the default) gives the "
    "other chunks of its section, those with its `parent_id`; `neighbours` the chunk before it and the chunk "
    "after it in its document; `none` nothing. The context holds at most {context_limit} chunks, the nearest "
    "ones, in document order, and never a blocked one. Each chunk gives its `id`, `cite`, `status`, `path`, "
    "`heading_path`, `parent_id`, `kind` and `text`. "
)


def _described(text: str) -> str:
    """A tool's description, its limits filled in from the constants as they now are, and TRUST."""
    limits = {
        "max_k": MAX_K,
        "query_chars": MAX_QUERY_CHARS,
        "hit_chars": HIT_CHARS,
        "places_limit": PLACES_LIMIT,
        "list_limit": LIST_LIMIT,
        "page_chars": MAX_PAGE_CHARS,
        "context_limit": CONTEXT_LIMIT,
    }
    return text.format(**{name: f"{value:,}" for name, value in limits.items()}) + TRUST


def _no_bool(value):
    """A count is never true or false, which pydantic reads as 1 and 0 where it wants an int."""
    if isinstance(value, bool):
        raise PydanticCustomError("int_type", "Input should be a valid integer")
    return value


Count = Annotated[int, BeforeValidator(_no_bool)]


def _filters(given: dict[str, str | list[str] | None]) -> Filters:
    """The filters a tool's arguments set, read as `ragnaroq search --filter KEY=VALUE` reads its pairs."""
    pairs = []
    for key, value in given.items():
        if value is not None:
            pairs.extend(f"{key}={one}" for one in ([value] if isinstance(value, str) else value))
    return parse_filters(pairs)


def _shown(chunk: dict) -> dict:
    """A chunk as the server gives it: what traces it, and its whole text."""
    metadata = chunk["metadata"]
    keys = ("cite", "status", "path", "heading_path", "parent_id", "kind")
    return {"id": chunk["id"], **{key: metadata[key] for key in keys}, "text": chunk["text"]}


def _values(grounded: list[dict]) -> list[str]:
    """The values of grounded names or dates, each once, in order; a value that could not be written is
    left out."""
    return list(
        dict.fromkeys(item["value"] for item in grounded if isinstance(item["value"], str) and item["value"])
    )


def _search(
    served: ServedFolder, query: str, k: int, given: dict[str, str | list[str] | None], embedder: "Embedder"
) -> dict:
    result = search(served, query, k=k, filters=_filters(given), embedder=embedder)
    hits = [
        {
            "id": hit.id,
            "cite": hit.cite,
            "status": hit.status,
            "path": hit.path,
            "heading_path": hit.heading_path,
            "parent_id": hit.parent_id,
            "kind": hit.kind,
            "score": hit.score,
            "text": hit.text if len(hit.text) <= HIT_CHARS else _cut(hit.text, HIT_CHARS),
            **_other_places(hit),
        }
        for hit in result.hits
    ]
    return {
        "retriever": result.retriever,
        "note": result.note,
        "covered": result.covered,
        "total": result.total,
        "hits": hits,
    }


def _other_places(hit: Hit) -> dict:
    """What a hit says of the other places of its text: nothing when there is none. A host reads all of it, so of
    many it gets the first and how many more there are."""
    if not hit.also_at:
        return {}
    shown = [
        {"id": place.id, "cite": place.cite, "status": place.status} for place in hit.also_at[:PLACES_LIMIT]
    ]
    more = len(hit.also_at) - len(shown)
    return {"also_at": shown, **({"also_at_more": more} if more else {})}


def _documents(served: ServedFolder, given: dict[str, str | list[str] | None]) -> dict:
    filters = _filters(given)
    counts = served.counts()
    listed = []
    for document in served.documents:
        row = {
            "path": document["path"],
            "title": document["title"]["text"],
            "kind": document["kind"]["value"],
            "issuer": _values(document["issuers"]),
            "parties": _values(document["parties"]),
            "dates": _values(document["dates"]),
            "chunks": {status: counts[document["path"], status] for status in STATUSES},
        }
        if (
            (filters.path is None or _path_matches(filters.path, row["path"]))
            and (not filters.kind or row["kind"] in filters.kind)
            and (not filters.issuer or any(value in filters.issuer for value in row["issuer"]))
            and (not filters.parties or any(value in filters.parties for value in row["parties"]))
        ):
            listed.append(row)
    cut = f"the first {LIST_LIMIT:,} documents of {len(listed):,}; narrow the list by path, issuer, parties or kind"
    return {
        "documents": listed[:LIST_LIMIT],
        **_noted(served.behind, cut if len(listed) > LIST_LIMIT else None),
    }


def _noted(*notes: str | None) -> dict[str, str]:
    """The `note` of an answer that has something to say: those of `notes` that there are."""
    said = "; ".join(note for note in notes if note)
    return {"note": said} if said else {}


def _page(served: ServedFolder, path: str, from_line: int, max_chars: int) -> dict:
    page = served.document_page(path, from_line, min(max_chars, MAX_PAGE_CHARS))
    lines = [{"id": i, "cite": cite, "text": text, "status": status} for i, text, cite, status in page.lines]
    # A note comes on top of the characters of the page: it is short, and has to be there.
    return {"path": page.path, "lines": lines, "next_line": page.next_line, **_noted(served.behind)}


def _chunk(served: ServedFolder, chunk_id: str, context: str) -> dict:
    """The chunk and its context: the other chunks of its parent, or the chunk before and after it in its
    document, blocked ones left out. Of a parent's, the CONTEXT_LIMIT nearest, in file order."""
    place = served.place_of(chunk_id)
    if place is None:
        raise ValueError(f"{chunk_id!r} is not a chunk of this folder")
    near = []
    if context != "none":
        near = served.near(place, "parent_id" if context == "parent" else "path")
    if context == "parent":
        near = sorted(sorted(near, key=lambda other: (abs(other - place), other))[:CONTEXT_LIMIT])
    elif context == "neighbours":
        before, after = [other for other in near if other < place], [other for other in near if other > place]
        near = before[-1:] + after[:1]
    return {
        "chunk": _shown(served.row(place)),
        "context": [_shown(served.row(other)) for other in near],
        **_noted(served.behind),
    }


def build_server(
    root: Path,
    embedder_factory: "Callable[[], Embedder | None] | None" = None,
    state_dir: Path | str | None = None,
) -> "MCPServer":
    """The MCP server of the indexed folder at `root`, with its four tools, not yet running. A folder that is
    not indexed raises FolderNotIndexed, and a missing `mcp` SDK EngineUnavailable, each in one line. `state_dir`
    is the folder that holds its index, when `index` was given one.

    `embedder_factory` makes the embedder of the queries. It is called once, by the first search, and the
    embedder is kept. Without one, or when it gives None, the embedder is the default embedding model's,
    its files from the Hugging Face cache, never downloaded. Why a search ran BM25 instead of hybrid is
    said on stderr, once for each reason. Searches run one at a time, as the SDK runs
    each call on a thread of its own: the embedder is made and its model loaded once even when the first
    searches come at once, and the model embeds one query at a time."""
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
        from mcp.types import ToolAnnotations
    except ImportError as error:
        raise EngineUnavailable(NEEDS) from error

    class Server(MCPServer):
        async def call_tool(self, name: str, arguments: dict, context=None):
            """As the SDK calls a tool, but arguments that do not fit a tool's parameters, such as a string
            for a list, are a tool error of one line, naming each argument and what it should be."""
            try:
                return await super().call_tool(name, arguments, context)
            except ToolError as error:
                cause = error.__cause__
                if isinstance(error, UnexpectedToolError) or not isinstance(cause, ValidationError):
                    raise
                wrong = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in cause.errors())
                raise ToolError(f"Error executing tool {name}: {wrong}") from cause

    served = ServedFolder.open(root, state_dir)
    server = Server("ragnaroq", version=__version__)
    read_only = ToolAnnotations(read_only_hint=True)
    embedder: Embedder | None = None
    one_search = threading.Lock()  # held while a search makes the embedder and runs
    said: set[str] = set()  # each reason for BM25 told on stderr
    told: str | None = None  # why the server is behind the folder, as stderr has it
    one_telling = threading.Lock()

    def query_embedder() -> "Embedder":
        """The embedder of the queries: made by the first search, then kept, so its model loads once."""
        nonlocal embedder
        if embedder is None:
            made = embedder_factory() if embedder_factory else None
            embedder = made
            if made is None:
                embedder = LocalEmbedder(download=False, serving=root, state_dir=state_dir)
        return embedder

    def logged(served: ServedFolder, *arguments) -> dict:
        """A search, and why auto ran BM25, said once on stderr: the host keeps it as the server's log."""
        shown = _search(served, *arguments)
        _, fell_back, why = shown["note"].partition("auto chose bm25: ")
        if fell_back and why not in said:
            said.add(why)
            print(f"ragnaroq serve: auto chose bm25: {why}", file=sys.stderr, flush=True)
        return shown

    def tell(behind: str | None) -> None:
        """Say on stderr that the server has fallen behind the folder: once, until it no longer is."""
        nonlocal told
        with one_telling:
            if behind and behind != told:
                print(f"ragnaroq serve: {behind}", file=sys.stderr, flush=True)
            told = behind

    def answer(make: Callable[..., dict], *arguments) -> str:
        """`make` run on the folder as it now is, as JSON text; a failure is a tool error of one line."""
        nonlocal served
        served = served.fresh()
        tell(served.behind)
        try:
            return json.dumps(make(served, *arguments), ensure_ascii=False)
        except FolderNotIndexed as error:
            # A server that is behind cannot read what the folder now holds: `behind` has why, and what to do.
            raise ToolError(served.behind or str(error)) from None
        except ValueError as error:
            raise ToolError("; ".join(filter(None, (str(error), served.behind)))) from None

    @server.tool(description=_described(SEARCH), annotations=read_only, structured_output=False)
    def search(
        query: str,
        k: Count = 10,
        status: list[str] | None = None,
        path: str | None = None,
        file_type: list[str] | None = None,
        kind: list[str] | None = None,
        issuer: list[str] | None = None,
        parties: list[str] | None = None,
        references: list[str] | None = None,
        terms: list[str] | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> str:
        given = {
            "status": status,
            "path": path,
            "file_type": file_type,
            "kind": kind,
            "issuer": issuer,
            "parties": parties,
            "references": references,
            "terms": terms,
            "date_from": date_from,
            "date_to": date_to,
        }
        with one_search:
            return answer(logged, query, k, given, query_embedder())

    @server.tool(description=_described(LIST), annotations=read_only, structured_output=False)
    def list_documents(
        path: str | None = None,
        issuer: list[str] | None = None,
        parties: list[str] | None = None,
        kind: list[str] | None = None,
    ) -> str:
        return answer(_documents, {"path": path, "issuer": issuer, "parties": parties, "kind": kind})

    @server.tool(description=_described(DOCUMENT), annotations=read_only, structured_output=False)
    def get_document(path: str, from_line: Count = 0, max_chars: Count = MAX_PAGE_CHARS) -> str:
        return answer(_page, path, from_line, max_chars)

    @server.tool(description=_described(CHUNK), annotations=read_only, structured_output=False)
    def get_chunk(id: str, context: Literal["parent", "neighbours", "none"] = "parent") -> str:
        return answer(_chunk, id, context)

    return server


def run_stdio(
    root: Path,
    embedder_factory: "Callable[[], Embedder | None] | None" = None,
    state_dir: Path | str | None = None,
) -> None:
    """Serve the indexed folder at `root` over stdin and stdout until the host closes them. Run at a
    terminal, where nothing would show that it waits for a host, it says so on stderr once it is built."""
    server = build_server(root, embedder_factory, state_dir)
    if sys.stdin is not None and sys.stdin.isatty():
        print(
            f"ragnaroq serve: serving {root} over stdio to an MCP host (start it from the host's settings); "
            "Ctrl-C stops.",
            file=sys.stderr,
            flush=True,
        )
    server.run("stdio")
