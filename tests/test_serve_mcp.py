"""The MCP server over stdio: four read-only tools over an indexed folder, driven by the SDK's own client
against `python -m ragnaroq serve FOLDER` in a subprocess, or against the server object in this process."""

import json
import shlex
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

import pytest
from fakes_embed import HashingEmbedder

from ragnaroq import Config, __version__, folder, search
from ragnaroq.cli import main
from ragnaroq.folder import STATE, file_id
from ragnaroq.serve import Filters, ServedFolder
from ragnaroq.serve.embed import CANDIDATES, DEFAULT, LocalEmbedder
from ragnaroq.serve.folder import CUT
from ragnaroq.serve.index import update_index
from ragnaroq.serve.mcp import CONTEXT_LIMIT, HIT_CHARS, LIST_LIMIT, build_server
from ragnaroq.serve.search import MAX_K, MAX_QUERY_CHARS

try:
    import anyio
    from mcp import Client, StdioServerParameters
except ImportError:
    Client = None

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

needs_mcp = pytest.mark.skipif(
    Client is None, reason="the MCP SDK is not installed: pip install 'ragnaroq[serve]'"
)

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ("get_chunk", "get_document", "list_documents", "search")
FILES = {
    "notes.md": (
        "# Notes\n\nThe invoice total is due on 2026-03-01.\nAcme Ltd issued it.\n\n"
        "## Terms\n\nPayment within thirty days.\n"
    ),
    "data.csv": "item,amount\npaper,12\nink,30\n",
    "lease.md": "# Lease\n\n## Rent\n\n"
    + "The rent is paid monthly in advance to the landlord by bank transfer. " * 10
    + "\n\n## Repairs\n\n"
    + "The tenant keeps the inside of the flat in good repair and tells the landlord of damage. " * 10
    + "\n",
    "long.md": "# Long\n\n" + "The archive keeps the ledger of every year in one room. " * 60 + "\n",
    "big.md": "# Big\n\n"
    + "\n\n".join(f"Entry {n} of the register names a shelf and a box." for n in range(600))
    + "\n",
    "ragnaroq.toml": '[chunking]\n"long.md" = { strategy = "single", max_chars = 4000 }\n',
}


def make(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf8")
    folder.index(root, Config(), engines=[])
    return root


def rows(root) -> list[dict]:
    lines = (root / STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    return [json.loads(line) for line in lines]


def of(root, path) -> list[dict]:
    return [row for row in rows(root) if row["metadata"]["path"] == path]


def named(text: str, value: str) -> dict:
    """An issuer or a party of a document in the folder's metadata.json: `value` is its group's name."""
    grounded = {
        "value": value,
        "text": text,
        "line_ids": ["p1-l3"],
        "cite": "lines 4–4",
        "status": "accepted",
    }
    return grounded | {"backed_by": "ragnaroq.toml"}


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    """An indexed folder, then marked as a run with the names stage and the trust rules could have left
    it: lease.md's second chunk flagged, big.md's sixth blocked, an issuer on notes.md (named twice, in
    one group) and two parties on lease.md."""
    root = make(tmp_path_factory.mktemp("serve") / "folder", FILES)
    state = root / STATE
    chunks = rows(root)
    names = {"notes.md": {"issuer": ["Acme Ltd"]}, "lease.md": {"parties": ["Lark Homes Ltd", "Dana Reed"]}}
    flagged, blocked = of(root, "lease.md")[1]["id"], of(root, "big.md")[5]["id"]
    for chunk in chunks:
        metadata = chunk["metadata"]
        metadata["status"] = {flagged: "flagged", blocked: "blocked"}.get(chunk["id"], metadata["status"])
        metadata.update(names.get(metadata["path"], {}))
    (state / "chunks.jsonl").write_text(
        "".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in chunks), encoding="utf8"
    )
    master = json.loads((state / "metadata.json").read_text(encoding="utf8"))
    for document in master["documents"]:
        if document["path"] == "notes.md":
            document["issuers"] = [named("Acme Ltd", "Acme Ltd"), named("ACME LTD", "Acme Ltd")]
        if document["path"] == "lease.md":
            document["parties"] = [named(text, text) for text in ("Lark Homes Ltd", "Dana Reed")]
    (state / "metadata.json").write_text(json.dumps(master, ensure_ascii=False), encoding="utf8")
    return root


def session(root, steps):
    """`steps(client)`, run against `python -m ragnaroq serve ROOT` over stdio with the SDK's own client."""

    async def run():
        server = StdioServerParameters(command=sys.executable, args=["-m", "ragnaroq", "serve", str(root)])
        with anyio.fail_after(120):
            async with Client(server) as client:
                return await steps(client)

    return anyio.run(run)


def calls(root, *asked):
    """Each (tool, arguments) of `asked` called in turn in one session: the results."""

    async def steps(client):
        return [await client.call_tool(tool, arguments) for tool, arguments in asked]

    return session(root, steps)


def result(called) -> dict:
    """What a tool returned: one text block holding a JSON object."""
    assert not called.is_error, called.content
    [block] = called.content
    return json.loads(block.text)


def error(called) -> str:
    """The message of a tool error: one line."""
    assert called.is_error
    [block] = called.content
    assert "\n" not in block.text
    return block.text


def served(row) -> dict:
    """A chunk as the server gives it: what traces it, and its text."""
    metadata = row["metadata"]
    keys = ("cite", "status", "path", "heading_path", "parent_id", "kind")
    return {"id": row["id"], **{key: metadata[key] for key in keys}, "text": row["text"]}


def mtimes(root):
    return {str(path.relative_to(root)): path.stat().st_mtime_ns for path in sorted(root.rglob("*"))}


@needs_mcp
def test_lists_exactly_four_tools_with_descriptions_naming_flagged_and_cite(root):
    async def steps(client):
        return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in session(root, steps)}
    assert sorted(tools) == list(TOOLS)
    for tool in tools.values():
        words = " ".join(tool.description.split())
        assert "`flagged`" in words and "did not pass the trust rules" in words and "unverified" in words
        assert "`cite`" in words
        assert "read-only" in words
        assert "`note`" in words and "the index in use is an earlier one" in words
        assert tool.annotations.read_only_hint is True  # told to the host as well as to the model
    parameters = {name: tool.input_schema["properties"] for name, tool in tools.items()}
    assert list(parameters["search"]) == [
        "query",
        "k",
        "status",
        "path",
        "file_type",
        "kind",
        "issuer",
        "parties",
        "references",
        "terms",
        "date_from",
        "date_to",
    ]
    assert parameters["search"]["k"]["default"] == 10
    assert list(parameters["list_documents"]) == ["path", "issuer", "parties", "kind"]
    assert list(parameters["get_document"]) == ["path", "from_line", "max_chars"]
    page = parameters["get_document"]
    assert (page["from_line"]["default"], page["max_chars"]["default"]) == (0, 20_000)
    assert list(parameters["get_chunk"]) == ["id", "context"]
    assert parameters["get_chunk"]["context"]["enum"] == ["parent", "neighbours", "none"]
    assert parameters["get_chunk"]["context"]["default"] == "parent"
    required = {name: tool.input_schema.get("required", []) for name, tool in tools.items()}
    assert required == {
        "get_chunk": ["id"],
        "get_document": ["path"],
        "list_documents": [],
        "search": ["query"],
    }


@needs_mcp
def test_search_round_trip_returns_cites(root):
    asked = {
        "rent landlord": ({"query": "rent landlord"}, Filters()),
        "path": ({"query": "invoice total", "k": 1, "path": "notes.md"}, Filters(path="notes.md")),
        "dates": (
            {"query": "invoice total", "date_from": "2026-03-01", "date_to": "2026-03-31"},
            Filters(date_from=20260301, date_to=20260331),
        ),
        "kinds": (
            {"query": "paper ink", "file_type": ["md", "csv"], "kind": ["table"]},
            Filters(file_type=("md", "csv"), kind=("table",)),
        ),
        "issuer": ({"query": "invoice total", "issuer": ["Acme Ltd"]}, Filters(issuer=("Acme Ltd",))),
        "flagged": ({"query": "landlord", "status": ["flagged"]}, Filters(status=("flagged",))),
        "all": (
            {"query": "shelf box", "k": 50, "status": ["all"]},
            Filters(status=("accepted", "flagged", "blocked")),
        ),
        "long query": ({"query": "invoice " * 300}, Filters()),
    }
    called = dict(
        zip(asked, calls(root, *(("search", arguments) for arguments, _ in asked.values())), strict=True)
    )
    for name, (arguments, filters) in asked.items():
        expected = search(root, arguments["query"], k=arguments.get("k", 10), filters=filters)
        assert all(len(hit.text) <= HIT_CHARS for hit in expected.hits)
        assert result(called[name]) == {
            "retriever": expected.retriever,
            "note": expected.note,
            "covered": expected.covered,
            "total": expected.total,
            "hits": [
                {
                    "id": hit.id,
                    "cite": hit.cite,
                    "status": hit.status,
                    "path": hit.path,
                    "heading_path": hit.heading_path,
                    "parent_id": hit.parent_id,
                    "kind": hit.kind,
                    "score": hit.score,
                    "text": hit.text,
                }
                for hit in expected.hits
            ],
        }, name
    rent, repairs = result(called["rent landlord"])["hits"]
    assert (rent["cite"], rent["status"]) == ("lease.md, lines 1–5", "accepted")
    assert (repairs["heading_path"], repairs["status"]) == ("Lease › Repairs", "flagged")
    assert result(called["rent landlord"])["retriever"] == "bm25"
    assert [hit["path"] for hit in result(called["dates"])["hits"]] == ["notes.md"]
    assert [hit["path"] for hit in result(called["issuer"])["hits"]] == ["notes.md"]
    assert [hit["kind"] for hit in result(called["kinds"])["hits"]] == ["table"]
    assert [hit["id"] for hit in result(called["flagged"])["hits"]] == [repairs["id"]]
    assert "blocked" in {hit["status"] for hit in result(called["all"])["hits"]}
    assert result(called["long query"])["note"].startswith(
        "the query was cut to its first 2,000 characters, of 2,399; auto chose bm25: "
    )

    # A text longer than HIT_CHARS is cut, and ends with a note of how much is left out.
    assert HIT_CHARS == 2_000
    [whole] = of(root, "long.md")
    assert len(whole["text"]) > HIT_CHARS
    [long] = calls(root, ("search", {"query": "archive ledger", "k": 1}))
    [hit] = result(long)["hits"]
    kept = hit["text"][: hit["text"].rindex(" [cut: ")]
    assert hit["text"] == f"{kept} {CUT.format(len(whole['text']) - len(kept))}"
    assert whole["text"].startswith(kept) and HIT_CHARS - 40 < len(hit["text"]) <= HIT_CHARS
    assert hit["id"] == whole["id"]


@needs_mcp
def test_get_chunk_parent_context(root):
    rent, repairs = of(root, "lease.md")
    big = of(root, "big.md")
    blocked = big[5]
    assert blocked["metadata"]["status"] == "blocked" and len(big) > CONTEXT_LIMIT + 2
    asked = {
        "parent": {"id": rent["id"]},
        "neighbours": {"id": rent["id"], "context": "neighbours"},
        "none": {"id": rent["id"], "context": "none"},
        "repairs": {"id": repairs["id"], "context": "neighbours"},
        "big first": {"id": big[0]["id"]},
        "big middle": {"id": big[13]["id"], "context": "parent"},
        "big neighbours": {"id": big[13]["id"], "context": "neighbours"},
        "next to blocked": {"id": big[4]["id"], "context": "neighbours"},
        "blocked": {"id": blocked["id"], "context": "none"},
    }
    called = dict(
        zip(asked, calls(root, *(("get_chunk", arguments) for arguments in asked.values())), strict=True)
    )
    got = {name: result(value) for name, value in called.items()}
    assert got["parent"] == {"chunk": served(rent), "context": [served(repairs)]}  # its parent's other chunks
    assert rent["metadata"]["parent_id"] == repairs["metadata"]["parent_id"]
    # No chunk of lease.md stands before it.
    assert got["neighbours"] == {"chunk": served(rent), "context": [served(repairs)]}
    assert got["none"] == {"chunk": served(rent), "context": []}
    assert got["repairs"] == {"chunk": served(repairs), "context": [served(rent)]}
    assert got["repairs"]["chunk"]["status"] == "flagged"

    # At most CONTEXT_LIMIT, the nearest to the chunk, in order, and never a blocked one.
    assert CONTEXT_LIMIT == 20
    assert got["big first"]["context"] == [served(row) for row in big[1:5] + big[6:22]]
    assert got["big middle"]["context"] == [served(row) for row in big[2:5] + big[6:13] + big[14:24]]
    assert got["big neighbours"]["context"] == [served(big[12]), served(big[14])]
    assert got["next to blocked"]["context"] == [served(big[3]), served(big[6])]
    assert got["blocked"] == {"chunk": served(blocked), "context": []}  # asked for by its id, it is given
    assert len(got["big first"]["chunk"]["text"]) == len(big[0]["text"])  # whole: get_chunk cuts nothing


@needs_mcp
def test_get_document_pages(root):
    opened = ServedFolder.open(root)

    def page(path, from_line=0, max_chars=20_000):
        found = opened.document_page(path, from_line, max_chars)
        lines = [
            {"id": i, "cite": cite, "text": text, "status": status} for i, text, cite, status in found.lines
        ]
        return {"path": found.path, "lines": lines, "next_line": found.next_line}

    async def steps(client):
        pages, at = [], 0
        while at is not None:
            asked = {"path": "lease.md", "from_line": at, "max_chars": 400}
            pages.append(await client.call_tool("get_document", asked))
            at = json.loads(pages[-1].content[0].text)["next_line"]
        whole = await client.call_tool("get_document", {"path": "lease.md"})
        big = await client.call_tool("get_document", {"path": "big.md", "max_chars": 1_000_000})
        return pages, whole, big

    pages, whole, big = session(root, steps)
    assert len(pages) > 2
    at = 0
    for called in pages:
        [block] = called.content
        assert block.text == json.dumps(page("lease.md", at, 400), ensure_ascii=False)  # the page as served
        assert len(block.text) <= 400
        at = result(called)["next_line"]
    assert result(whole) == page("lease.md") and result(whole)["next_line"] is None
    # The pages hold every line once, in order; a line longer than its page is cut on it.
    lines = [line["id"] for called in pages for line in result(called)["lines"]]
    assert lines == [line["id"] for line in result(whole)["lines"]]
    first = result(whole)["lines"][0]
    assert (first["cite"], first["status"]) == ("lease.md, line 1", "accepted")

    # max_chars is capped at 20,000: a larger page is cut there, and next_line says where to go on.
    [block] = big.content
    assert block.text == json.dumps(page("big.md", 0, 20_000), ensure_ascii=False)
    assert 19_000 < len(block.text) <= 20_000 and result(big)["next_line"] > 0


@needs_mcp
def test_unknown_id_is_a_tool_error_not_a_crash(tmp_path):
    root = make(tmp_path / "folder", {name: FILES[name] for name in ("notes.md", "data.csv")})
    stored = root / STATE / "files" / file_id("notes.md") / "document.json"

    async def steps(client):
        before = [
            await client.call_tool(tool, arguments)
            for tool, arguments in (
                ("get_chunk", {"id": "no-such-chunk"}),
                ("get_document", {"path": "missing.md"}),
                ("get_document", {"path": "notes.md", "max_chars": 0}),
                ("search", {"query": "invoice", "date_from": "March"}),
                ("search", {"query": "invoice", "status": ["colour"]}),
                ("search", {"query": "?!"}),
                ("search", {"query": "invoice", "k": 51}),
                ("search", {"query": "invoice", "issuer": [" "]}),
                # Arguments of the wrong type, which the SDK rejects before a tool runs.
                ("search", {"query": "invoice", "status": "flagged"}),
                ("search", {"query": "invoice", "path": ["a", "b"]}),
                ("get_chunk", {"id": "no-such-chunk", "context": "bogus"}),
                ("search", {"query": "invoice", "k": "many", "status": "flagged"}),
                ("search", {"query": "invoice", "k": 2.5}),
                ("search", {"query": "invoice", "k": True}),
                ("get_document", {"path": "notes.md", "from_line": True}),
                ("get_document", {"path": "notes.md", "max_chars": True}),
            )
        ]
        stored.unlink()  # as when the index is half rewritten
        after = await client.call_tool("get_document", {"path": "notes.md"})
        alive = await client.call_tool("search", {"query": "invoice total"})
        return before, after, alive

    before, after, alive = session(root, steps)
    assert [error(called) for called in before] == [
        "Error executing tool get_chunk: 'no-such-chunk' is not a chunk of this folder",
        "Error executing tool get_document: 'missing.md' is not a document of this folder",
        "Error executing tool get_document: from_line must be 0 or more and max_chars 1 or more, not 0, 0",
        "Error executing tool search: date_from='March' is not a date: use YYYY-MM-DD",
        "Error executing tool search: unknown status 'colour'; the statuses are accepted, flagged, blocked "
        "and all",
        "Error executing tool search: the query has no words",
        "Error executing tool search: k must be from 1 to 50, not 51",
        "Error executing tool search: filter 'issuer= ' has no value",
        "Error executing tool search: status: Input should be a valid list",
        "Error executing tool search: path: Input should be a valid string",
        "Error executing tool get_chunk: context: Input should be 'parent', 'neighbours' or 'none'",
        "Error executing tool search: k: Input should be a valid integer, unable to parse string as an "
        "integer; status: Input should be a valid list",
        "Error executing tool search: k: Input should be a valid integer, got a number with a fractional "
        "part",
        "Error executing tool search: k: Input should be a valid integer",  # not 1
        "Error executing tool get_document: from_line: Input should be a valid integer",  # not 1
        "Error executing tool get_document: max_chars: Input should be a valid integer",  # not 1
    ]
    assert error(after).startswith("Error executing tool get_document: ")
    assert error(after).endswith(f"run: ragnaroq index {root}")
    assert [hit["path"] for hit in result(alive)["hits"]] == ["notes.md"]


@needs_mcp
def test_a_crash_stays_a_crash_when_pydantic_raised_it(root):
    """Only arguments that fail validation are told to the model, field by field; a crash, even one that
    pydantic raised, still shows the model only the tool's name."""
    server = build_server(root)

    @server.tool(structured_output=True)
    def broken() -> int:  # its result fails the output conversion, with a pydantic ValidationError
        return "not a number"

    async def run():
        async with Client(server) as client:  # the server object, in this process
            return await client.call_tool("broken", {})

    assert error(anyio.run(run)) == "Error executing tool broken"


@needs_mcp
def test_reloads_after_reindex(tmp_path):
    root = make(tmp_path / "folder", {"notes.md": FILES["notes.md"]})

    async def steps(client):
        before = await client.call_tool("search", {"query": "zebra"})
        (root / "zoo.md").write_text("# Zoo\n\nThe zebra lives by the gate.\n", encoding="utf8")
        folder.index(root, Config(), engines=[])
        after = await client.call_tool("search", {"query": "zebra"})
        listed = await client.call_tool("list_documents", {})
        [hit] = result(after)["hits"]
        chunk = await client.call_tool("get_chunk", {"id": hit["id"], "context": "none"})
        page = await client.call_tool("get_document", {"path": "zoo.md"})
        return before, after, listed, chunk, page

    before, after, listed, chunk, page = session(root, steps)
    assert result(before)["hits"] == []
    [hit] = result(after)["hits"]
    assert (hit["path"], hit["cite"]) == ("zoo.md", "zoo.md, lines 1–3")
    assert [document["path"] for document in result(listed)["documents"]] == ["notes.md", "zoo.md"]
    assert result(chunk)["chunk"] == served(of(root, "zoo.md")[0])
    assert [line["text"] for line in result(page)["lines"]] == ["Zoo", "The zebra lives by the gate."]


def by_a_later_version(root) -> None:
    """Make the folder's index one that this version cannot read, as a later one could write it."""
    path = root / STATE / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf8"))
    path.write_text(json.dumps(manifest | {"ragnaroq": "99.0.0", "a_new_key": 1}), encoding="utf8")


@needs_mcp
def test_a_server_that_cannot_read_the_new_index_says_so_in_every_answer(tmp_path, monkeypatch, capsys):
    """Its host asks on, and would take what an earlier index holds for what the files say now."""
    monkeypatch.setattr("ragnaroq.serve.mcp.LIST_LIMIT", 1)
    root = make(tmp_path / "folder", {"data.csv": FILES["data.csv"], "notes.md": FILES["notes.md"]})
    chunk = of(root, "notes.md")[0]["id"]
    asked = (
        ("search", {"query": "invoice"}),
        ("list_documents", {}),
        ("list_documents", {"path": "notes.md"}),
        ("get_document", {"path": "notes.md"}),
        ("get_chunk", {"id": chunk}),
    )

    async def run():
        async with Client(build_server(root)) as client:

            async def ask():
                return [result(await client.call_tool(tool, arguments)) for tool, arguments in asked]

            async def refused():
                return error(await client.call_tool("get_document", {"path": "new.md"}))

            whole, told = await ask(), [capsys.readouterr().err]
            by_a_later_version(root)
            behind, wrong = await ask(), [await refused()]
            stored = root / STATE / "files" / file_id("notes.md") / "document.json"
            stored.write_text('{"a_new_format": 1}', encoding="utf8")
            wrong.append(error(await client.call_tool("get_document", {"path": "notes.md"})))
            told.append(capsys.readouterr().err)
            folder.index(root, Config(), engines=[])
            again = await ask()
            wrong.append(await refused())
            told.append(capsys.readouterr().err)
            by_a_later_version(root)
            await ask()
            told.append(capsys.readouterr().err)
            return whole, behind, again, wrong, told

    whole, behind, again, wrong, told = anyio.run(run)
    note = (
        "the index in use is an earlier one, as the folder has none now that can be read: "
        f"{root}: {STATE}/manifest.json was written by ragnaroq 99.0.0, which {__version__} cannot read; "
        "upgrade ragnaroq, and restart a server that is running"
    )
    assert again == whole
    bm25, cut = whole[0]["note"], whole[1]["note"]
    assert bm25.startswith("auto chose bm25: ") and cut.startswith("the first 1 documents of 2")
    assert [one.get("note") for one in whole[2:]] == [None, None, None]
    assert [one["note"] for one in behind] == [f"{note}; {bm25}", f"{note}; {cut}", note, note, note]
    for before, after in zip(whole, behind, strict=True):  # else they are the answers of the last whole index
        assert {**after, "note": ""} == {**before, "note": ""}
    unknown = "Error executing tool get_document: 'new.md' is not a document of this folder"
    # What this version cannot read of the new index has the same cause, and the same way out of it.
    assert wrong == [f"{unknown}; {note}", f"Error executing tool get_document: {note}", unknown]
    # On stderr once, and once more when it happens again; the reason for BM25 stays the one it was.
    assert told == [f"ragnaroq serve: {bm25}\n", f"ragnaroq serve: {note}\n", "", f"ragnaroq serve: {note}\n"]


@needs_mcp
def test_serve_unindexed_folder_exits_1_with_one_line(tmp_path):
    def serve(folder_path):
        return subprocess.run(
            [sys.executable, "-m", "ragnaroq", "serve", str(folder_path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
        )

    (tmp_path / "notes.md").write_text(FILES["notes.md"], encoding="utf8")
    old = make(tmp_path / "old", {"notes.md": FILES["notes.md"]})
    manifest = json.loads((old / STATE / "manifest.json").read_text(encoding="utf8"))
    (old / STATE / "manifest.json").write_text(
        json.dumps(manifest | {"schema_version": "0.4.1"}), encoding="utf8"
    )
    for unindexed in (tmp_path, old):
        done = serve(unindexed)
        assert (done.returncode, done.stdout) == (1, "")
        [line] = done.stderr.splitlines()
        assert json.loads(line)["error"].endswith(f"run: ragnaroq index {unindexed}")


@needs_mcp
def test_server_writes_nothing(tmp_path):
    root = make(tmp_path / "folder", {name: FILES[name] for name in ("notes.md", "data.csv", "lease.md")})
    before = mtimes(root)
    [rent, _] = of(root, "lease.md")
    called = calls(
        root,
        ("search", {"query": "rent landlord"}),
        ("list_documents", {}),
        ("get_document", {"path": "lease.md"}),
        ("get_chunk", {"id": rent["id"], "context": "neighbours"}),
        ("get_chunk", {"id": "no-such-chunk"}),
    )
    assert [c.is_error for c in called] == [False, False, False, False, True]
    assert mtimes(root) == before


@needs_mcp
def test_list_documents_with_chunk_counts_and_filters(root):
    asked = {
        "all": {},
        "path": {"path": "notes.md"},
        "glob": {"path": "*.csv"},
        "kind": {"kind": ["sectioned"]},
        "issuer": {"issuer": ["Acme Ltd"]},
        "parties": {"parties": ["Dana Reed", "Nobody"]},
        "none": {"issuer": ["Nobody"]},
    }
    called = dict(
        zip(asked, calls(root, *(("list_documents", arguments) for arguments in asked.values())), strict=True)
    )
    listed = {name: result(value) for name, value in called.items()}
    master = ServedFolder.open(root).documents
    documents = listed["all"]["documents"]
    assert listed["all"].keys() == {"documents"}  # nothing was cut, so there is no note
    in_order = [document["path"] for document in documents]
    assert (
        in_order == [d["path"] for d in master] == ["big.md", "data.csv", "lease.md", "long.md", "notes.md"]
    )
    by_path = {document["path"]: document for document in documents}
    assert by_path["notes.md"] == {
        "path": "notes.md",
        "title": "Notes",
        "kind": "sectioned",
        "issuer": ["Acme Ltd"],  # two names of one group: its value, once
        "parties": [],
        "dates": ["2026-03-01"],
        "chunks": {"accepted": 1, "flagged": 0, "blocked": 0},
    }
    assert by_path["lease.md"]["parties"] == ["Lark Homes Ltd", "Dana Reed"]
    assert by_path["lease.md"]["chunks"] == {"accepted": 1, "flagged": 1, "blocked": 0}
    big = len(of(root, "big.md"))
    assert by_path["big.md"]["chunks"] == {"accepted": big - 1, "flagged": 0, "blocked": 1}
    for document in master:
        row = by_path[document["path"]]
        assert (row["title"], row["kind"]) == (document["title"]["text"], document["kind"]["value"])
    assert by_path["data.csv"]["dates"] == [] and by_path["data.csv"]["chunks"]["accepted"] == 2

    def paths(name):
        return [document["path"] for document in listed[name]["documents"]]

    assert paths("path") == ["notes.md"]
    assert paths("glob") == ["data.csv"]
    assert paths("kind") == [d["path"] for d in master if d["kind"]["value"] == "sectioned"]
    assert "notes.md" in paths("kind") and "data.csv" not in paths("kind")
    assert paths("issuer") == ["notes.md"]
    assert paths("parties") == ["lease.md"]
    assert paths("none") == []


@needs_mcp
def test_list_documents_says_when_it_cuts_the_list(root, monkeypatch):
    assert LIST_LIMIT == 500
    monkeypatch.setattr("ragnaroq.serve.mcp.LIST_LIMIT", 2)

    async def run():
        async with Client(build_server(root)) as client:  # the server object, in this process
            return await client.call_tool("list_documents", {})

    listed = result(anyio.run(run))
    assert [document["path"] for document in listed["documents"]] == ["big.md", "data.csv"]
    assert listed["note"] == "the first 2 documents of 5; narrow the list by path, issuer, parties or kind"


@needs_mcp
def test_tool_descriptions_name_the_limits_in_force(root, monkeypatch):
    limits = {"HIT_CHARS": 1_234, "LIST_LIMIT": 56, "CONTEXT_LIMIT": 7, "MAX_PAGE_CHARS": 8_900}
    for name, value in limits.items():
        monkeypatch.setattr(f"ragnaroq.serve.mcp.{name}", value)

    async def run():
        async with Client(build_server(root)) as client:  # the server object, in this process
            return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in anyio.run(run)}
    words = {name: " ".join(tool.description.split()) for name, tool in tools.items()}
    assert f"the best `k` (1 to {MAX_K})" in words["search"]
    assert "a text longer than 1,234 characters is cut" in words["search"]
    assert f"a query is cut to {MAX_QUERY_CHARS:,} characters" in words["search"]
    assert "At most 56 are listed" in words["list_documents"]
    assert "JSON (at most 8,900)" in words["get_document"]
    assert tools["get_document"].input_schema["properties"]["max_chars"]["default"] == 8_900
    assert "The context holds at most 7 chunks" in words["get_chunk"]
    # what a reference filter is matched against, and how a page counts its characters
    assert (
        "`references` (as `section 80C` or `notification 1/2026`, however the document writes them)"
        in (words["search"])
    )
    assert "matched without regard to case" in words["search"]
    assert (
        "counted before escapes (a quote or a backslash counts once, so a page can run a little over)"
        in (words["get_document"])
    )
    for text in words.values():  # the numbers of the limits as they were are gone
        assert "2,000 characters is cut" not in text and "500" not in text and "20,000" not in text


@needs_mcp
def test_search_reports_retriever_and_coverage(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    root = make(tmp_path / "folder", {name: FILES[name] for name in ("notes.md", "data.csv", "lease.md")})
    update_index(root, HashingEmbedder())
    made = []

    def embedder():
        made.append(HashingEmbedder())
        return made[-1]

    def expected(query) -> dict:
        found = search(root, query, embedder=HashingEmbedder())
        hits = [{"id": hit.id, "score": hit.score} for hit in found.hits]
        return {"retriever": found.retriever, "note": found.note, "covered": found.covered, "hits": hits}

    def shown(called) -> dict:
        given = result(called)
        hits = [{"id": hit["id"], "score": hit["score"]} for hit in given["hits"]]
        return {key: given[key] for key in ("retriever", "note", "covered")} | {"hits": hits}

    async def steps(client):
        asked = [await client.call_tool("list_documents", {})]
        before = len(made)  # no embedder until a search needs one
        asked.append(await client.call_tool("search", {"query": "rent landlord"}))
        wanted = [expected("rent landlord")]
        (root / "zoo.md").write_text("# Zoo\n\nThe zebra lives by the gate.\n", encoding="utf8")
        folder.index(root, Config(), engines=[])  # a new chunk, with no vector yet
        asked.append(await client.call_tool("search", {"query": "zebra"}))
        wanted.append(expected("zebra"))
        update_index(root, HashingEmbedder())  # manifest.json is unchanged: only the vector index is new
        asked.append(await client.call_tool("search", {"query": "zebra"}))
        wanted.append(expected("zebra"))
        return before, asked, wanted

    async def run():
        async with Client(build_server(root, embedder_factory=embedder)) as client:
            return await steps(client)

    before, (listed, *asked), wanted = anyio.run(run)
    first, stale, fresh = asked
    assert not listed.is_error and before == 0
    assert len(made) == 1 and made[0].queries == ["rent landlord", "zebra", "zebra"]  # made once
    assert [shown(called) for called in asked] == wanted
    count = len(of(root, "notes.md") + of(root, "data.csv") + of(root, "lease.md"))
    coverage = [(result(c)["retriever"], result(c)["covered"], result(c)["total"]) for c in asked]
    assert coverage == [
        ("hybrid", count, count),
        ("hybrid", count, count + 1),
        ("hybrid", count + 1, count + 1),
    ]
    assert result(first)["note"] == (
        f"auto chose hybrid: the vector index of hashing-64 covers {count} of the {count} chunks searched"
    )
    assert result(stale)["note"].endswith(
        f"; the rest rank by BM25 only; run: ragnaroq index {root} --embed to cover them"
    )
    assert result(stale)["hits"][0]["path"] == "zoo.md"


class SlowLoading(HashingEmbedder):
    """A HashingEmbedder whose model loads on its first query, as LocalEmbedder's does, with no lock of its
    own. A load is slow: it waits up to half a second for `expected` queries to come in, and counts itself."""

    def __init__(self, expected: int):
        super().__init__()
        self.loads = 0
        self._loaded = False
        self._expected = expected
        self._arrived = 0
        self._arriving = threading.Condition()

    def embed_query(self, text: str):
        if not self._loaded:
            with self._arriving:
                self._arrived += 1
                self._arriving.notify_all()
                self._arriving.wait_for(lambda: self._arrived >= self._expected, timeout=0.5)
            self.loads += 1
            self._loaded = True
        return super().embed_query(text)


@needs_mcp
def test_first_searches_at_once_make_the_embedder_and_load_it_once(tmp_path, monkeypatch):
    """A host may send searches at once, and the SDK runs each on a thread of its own."""
    pytest.importorskip("numpy")
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    root = make(tmp_path / "folder", {name: FILES[name] for name in ("notes.md", "lease.md")})
    update_index(root, HashingEmbedder())
    queries = ("invoice", "rent", "repair")
    made = []

    def embedder():
        made.append(SlowLoading(len(queries)))
        return made[-1]

    async def run():
        found = {}
        async with Client(build_server(root, embedder_factory=embedder)) as client:

            async def one(query):
                found[query] = await client.call_tool("search", {"query": query})

            async with anyio.create_task_group() as group:
                for query in queries:
                    group.start_soon(one, query)
        return found

    found = anyio.run(run)
    assert [result(found[query])["retriever"] for query in queries] == ["hybrid"] * len(queries)
    assert len(made) == 1 and made[0].loads == 1
    assert sorted(made[0].queries) == list(queries)


def test_importing_the_main_module_runs_no_command():
    def run(*argv):
        return subprocess.run(
            [sys.executable, *argv], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120
        )

    done = run("-c", "import ragnaroq.__main__")
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    done = run("-m", "ragnaroq", "--version")
    assert (done.returncode, done.stdout.strip()) == (0, __import__("ragnaroq").__version__)


def test_serve_gives_the_server_the_model_files_and_never_downloads(root, monkeypatch):
    served = []

    def run_stdio(where, embedder_factory=None, state_dir=None):
        served.append((where, embedder_factory))

    monkeypatch.setattr("ragnaroq.serve.mcp.run_stdio", run_stdio)
    assert main(["serve", str(root), "--embed-models", "models"]) == 0
    assert main(["serve", str(root)]) == 0
    assert main(["serve", str(root), "--embed-model", "multilingual-e5-small"]) == 0
    assert [where for where, _ in served] == [root, root, root]
    made = [factory() for _, factory in served]
    assert all(isinstance(embedder, LocalEmbedder) for embedder in made)
    assert all(str(embedder.serving) == str(root) for embedder in made)  # its messages name index, not serve
    assert [(embedder.model_dir, embedder.download, embedder.pinned) for embedder in made] == [
        ("models", False, CANDIDATES[DEFAULT]),
        (None, False, CANDIDATES[DEFAULT]),
        (None, False, CANDIDATES["multilingual-e5-small"]),
    ]


@needs_mcp
def test_missing_model_files_tell_the_host_how_to_fetch_them_with_index_and_go_to_stderr_once(
    tmp_path, monkeypatch, capsys
):
    pytest.importorskip("numpy")
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "empty"))
    monkeypatch.setattr(LocalEmbedder, "_libraries", staticmethod(lambda: (object(), object(), object())))
    default = LocalEmbedder()

    class AsTheDefaultModel(HashingEmbedder):
        key, dims = default.key, default.dims

    root = make(tmp_path / "My Docs", {"notes.md": FILES["notes.md"]})
    update_index(root, AsTheDefaultModel())

    async def run():
        async with Client(build_server(root)) as client:  # the default embedder, which never downloads
            return [await client.call_tool("search", {"query": query}) for query in ("invoice", "total")]

    first, second = anyio.run(run)
    note = result(first)["note"]
    assert result(first)["retriever"] == "bm25" and note.startswith(
        "auto chose bm25: Model files are missing"
    )
    assert note.endswith(
        f"or fetch them once with: ragnaroq index {shlex.quote(str(root))} --embed --embed-download "
        f"({CANDIDATES[DEFAULT].size}); the server never downloads."
    )
    assert "or --embed-download" not in note  # serve takes no --embed-download
    assert result(second)["note"] == note
    # The host keeps the server's stderr as its log: the reason is said there, once.
    assert capsys.readouterr().err == f"ragnaroq serve: {note}\n"


@needs_mcp
@pytest.mark.parametrize("stdin", ["terminal", "pipe"])
def test_ctrl_c_stops_the_server_at_once_with_no_traceback(tmp_path, stdin):
    import os
    import pty
    import select
    import signal

    root = make(tmp_path / "folder", {"notes.md": FILES["notes.md"]})
    command = [sys.executable, "-m", "ragnaroq", "serve", str(root)]
    if stdin == "terminal":  # as a person who tries it at a prompt: a line says what it is
        leader, follower = pty.openpty()
        server = subprocess.Popen(command, stdin=follower, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        os.close(follower)
        ready, _, _ = select.select([server.stderr], [], [], 120)
        assert ready, "the server said nothing"
        said = server.stderr.readline().decode()
        assert said == (
            f"ragnaroq serve: serving {root} over stdio to an MCP host (start it from the host's settings); "
            "Ctrl-C stops.\n"
        )
    else:  # as a host runs it: up once it answers
        leader = None
        server = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        hello = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "0"},
            },
        }
        server.stdin.write((json.dumps(hello) + "\n").encode())
        server.stdin.flush()
        ready, _, _ = select.select([server.stdout], [], [], 120)
        assert ready and json.loads(server.stdout.readline())["id"] == 1
    try:
        server.send_signal(signal.SIGINT)
        server.wait(timeout=10)
        errors = server.stderr.read().decode()
    finally:
        server.kill()
        if leader is not None:
            os.close(leader)
        for stream in (server.stdin, server.stdout, server.stderr):
            if stream:
                stream.close()
    assert server.returncode in (-signal.SIGINT, 130)
    assert "Traceback" not in errors and "KeyboardInterrupt" not in errors, errors


def test_serve_without_the_extra_says_pip_install_ragnaroq_serve(root):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    assert project["optional-dependencies"]["serve"] == ["mcp>=2.3,<3"]
    code = (
        "import sys; import ragnaroq, ragnaroq.cli, ragnaroq.serve.mcp; "
        "assert 'mcp' not in sys.modules, 'imported mcp'; "
        "sys.modules['mcp'] = None; raise SystemExit(ragnaroq.cli.main())"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, "serve", str(root)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert (done.returncode, done.stdout) == (1, ""), done.stderr
    [line] = done.stderr.splitlines()
    assert "pip install 'ragnaroq[serve]'" in json.loads(line)["error"]
