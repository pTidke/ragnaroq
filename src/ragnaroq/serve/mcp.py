"""The MCP server: `ragnaroq serve FOLDER` serves an indexed folder over stdio to a local MCP host, with four
read-only tools, `search`, `list_documents`, `get_document` and `get_chunk`, each a thin layer over
`ServedFolder` and `search`.

The server loads the folder once and calls `fresh()` before each call, so it serves a new index as soon as
`ragnaroq index` has written one whole, and the last whole one while a run is writing. It writes nothing. A
call that fails, on a folder that is no longer indexed, an unknown path or id, a bad filter or an argument of
the wrong type, is a tool error of one line. Each tool returns one JSON object as its text, and a document
page counts its `max_chars` in that text.

Optional: `pip install 'ragnaroq[serve]'`. The `mcp` SDK is imported only when a server is built."""

import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import ValidationError

from .. import __version__
from ..ocr import EngineUnavailable
from .filters import STATUSES, Filters, _path_matches, parse_filters
from .folder import FolderNotIndexed, ServedFolder, _cut
from .search import search

if TYPE_CHECKING:
    from mcp.server import MCPServer

    from .embed import Embedder

HIT_CHARS = 2_000  # a hit's text is cut to this, ending with a note of what is left out
LIST_LIMIT = 500  # the most documents list_documents gives
CONTEXT_LIMIT = 20  # the most chunks of context get_chunk gives
MAX_PAGE_CHARS = 20_000  # get_document's max_chars is capped at this
NEEDS = "ragnaroq serve needs the MCP SDK: pip install 'ragnaroq[serve]'."

TRUST = (
    "Every text carries its `status`. `accepted` text passed ragnaroq's trust rules; `flagged` text did not "
    "pass the trust rules, so treat it as unverified and say so when you use it. Cite every answer with the "
    "`cite` of the text it rests on. The server is read-only: it changes nothing in the folder."
)
SEARCH = (
    "Search the folder's chunks by keyword (BM25) and return the best `k` (1 to 50), best first. Filters "
    "narrow the chunks searched, and each one given must match: `status` lists accepted, flagged, blocked or "
    "all (default accepted and flagged: blocked text only when asked for); `path` is an exact path, a folder "
    "prefix ending in /, or a glob; `file_type` (such as pdf, docx, md, csv), `kind` (text, table, image, "
    "definition, summary), `issuer`, `parties`, `references` and `terms` each match any of the values given; "
    "`date_from` and `date_to` (YYYY-MM-DD) keep the chunks whose dates overlap the range. Each hit gives "
    "the chunk's `id`, `cite`, `status`, `path`, `heading_path` (the headings it stands under), `parent_id` "
    "(its section), `kind`, `score` and `text`; a text longer than 2,000 characters is cut, ending with a "
    "note, and get_chunk gives it whole. `retriever` is the ranking that ran, `note` says what the search "
    "changed (a query is cut to 2,000 characters), `total` counts the chunks searched and `covered` those a "
    "vector index covers. "
)
LIST = (
    "List the folder's documents in path order, each with its `path`, `title`, `kind` (spreadsheet, slides, "
    "data, faq, numbered, sectioned or prose), `issuer` and `parties` (the names search filters on), `dates` "
    "(the ISO dates it names) and `chunks`, the count of its chunks by status. `path` (an exact path, a "
    "folder prefix ending in /, or a glob) and `kind`, `issuer` and `parties` (each matching any of the "
    "values given) narrow the list. At most 500 are listed, with a `note` when there are more. "
)
DOCUMENT = (
    "Read a document line by line, a page at a time: the lines its chunks hold, each with its `id`, `cite`, "
    "`text` and `status`. `path` is the document's path, as search and list_documents give it. A page starts "
    "at line `from_line` (0 is the first) and holds the lines that fit in `max_chars` characters of this "
    "JSON (at most 20,000); a line longer than that comes alone, cut, ending with a note. `next_line` is the "
    "`from_line` of the next page, null after the last line. "
)
CHUNK = (
    "Get one chunk, whole, by its `id` (from search), with its `context`: `parent` (the default) gives the "
    "other chunks of its section, those with its `parent_id`; `neighbours` the chunk before it and the chunk "
    "after it in its document; `none` nothing. The context holds at most 20 chunks, the nearest ones, in "
    "document order, and never a blocked one. Each chunk gives its `id`, `cite`, `status`, `path`, "
    "`heading_path`, `parent_id`, `kind` and `text`. "
)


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


def _search(served: ServedFolder, query: str, k: int, given: dict[str, str | list[str] | None]) -> dict:
    result = search(served, query, k=k, filters=_filters(given))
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


def _documents(served: ServedFolder, given: dict[str, str | list[str] | None]) -> dict:
    filters = _filters(given)
    counts = Counter((chunk["metadata"]["path"], chunk["metadata"]["status"]) for chunk in served.chunks)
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
    shown: dict = {"documents": listed[:LIST_LIMIT]}
    if len(listed) > LIST_LIMIT:
        shown["note"] = (
            f"the first {LIST_LIMIT:,} documents of {len(listed):,}; narrow the list by path, issuer, "
            "parties or kind"
        )
    return shown


def _page(served: ServedFolder, path: str, from_line: int, max_chars: int) -> dict:
    page = served.document_page(path, from_line, min(max_chars, MAX_PAGE_CHARS))
    lines = [{"id": i, "cite": cite, "text": text, "status": status} for i, text, cite, status in page.lines]
    return {"path": page.path, "lines": lines, "next_line": page.next_line}


def _chunk(served: ServedFolder, chunk_id: str, context: str) -> dict:
    """The chunk and its context: the other chunks of its parent, or the chunk before and after it in its
    document, blocked ones left out. Of a parent's, the CONTEXT_LIMIT nearest, in file order."""
    place = served.by_id.get(chunk_id)
    if place is None:
        raise ValueError(f"{chunk_id!r} is not a chunk of this folder")
    near = []
    if context != "none":
        key = "parent_id" if context == "parent" else "path"
        wanted = served.chunks[place]["metadata"][key]
        near = [
            other
            for other, chunk in enumerate(served.chunks)
            if other != place
            and chunk["metadata"][key] == wanted
            and chunk["metadata"]["status"] != "blocked"
        ]
    if context == "parent":
        near = sorted(sorted(near, key=lambda other: (abs(other - place), other))[:CONTEXT_LIMIT])
    elif context == "neighbours":
        before, after = [other for other in near if other < place], [other for other in near if other > place]
        near = before[-1:] + after[:1]
    return {
        "chunk": _shown(served.chunks[place]),
        "context": [_shown(served.chunks[other]) for other in near],
    }


def build_server(root: Path, embedder_factory: "Callable[[], Embedder | None] | None" = None) -> "MCPServer":
    """The MCP server of the indexed folder at `root`, with its four tools, not yet running. A folder that is
    not indexed raises FolderNotIndexed, and a missing `mcp` SDK EngineUnavailable, each in one line.

    `embedder_factory` makes the embedder of a query for vector search. Search is BM25 only so far, so no
    call needs it yet, and it is not called."""
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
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

    served = ServedFolder.open(root)
    server = Server("ragnaroq", version=__version__)

    def answer(make: Callable[..., dict], *arguments) -> str:
        """`make` run on the folder as it now is, as JSON text; a failure is a tool error of one line."""
        nonlocal served
        served = served.fresh()
        try:
            return json.dumps(make(served, *arguments), ensure_ascii=False)
        except (FolderNotIndexed, ValueError) as error:
            raise ToolError(str(error)) from None

    @server.tool(description=SEARCH + TRUST, structured_output=False)
    def search(
        query: str,
        k: int = 10,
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
        return answer(_search, query, k, given)

    @server.tool(description=LIST + TRUST, structured_output=False)
    def list_documents(
        path: str | None = None,
        issuer: list[str] | None = None,
        parties: list[str] | None = None,
        kind: list[str] | None = None,
    ) -> str:
        return answer(_documents, {"path": path, "issuer": issuer, "parties": parties, "kind": kind})

    @server.tool(description=DOCUMENT + TRUST, structured_output=False)
    def get_document(path: str, from_line: int = 0, max_chars: int = MAX_PAGE_CHARS) -> str:
        return answer(_page, path, from_line, max_chars)

    @server.tool(description=CHUNK + TRUST, structured_output=False)
    def get_chunk(id: str, context: Literal["parent", "neighbours", "none"] = "parent") -> str:
        return answer(_chunk, id, context)

    return server


def run_stdio(root: Path, embedder_factory: "Callable[[], Embedder | None] | None" = None) -> None:
    """Serve the indexed folder at `root` over stdin and stdout until the host closes them."""
    build_server(root, embedder_factory).run("stdio")
