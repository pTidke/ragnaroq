"""Chunks for a vector index, one JSON object per line (chunk format 0.4.2).

Every chunk has the same shape, so any vector database can load it as it stands: a UUID `id`, the
`text` to show, the `embedding_text` to embed, and a `metadata` object that is flat (strings,
integers, floats and booleans, never null; the six `LIST_KEYS` are non-empty lists of strings,
`[""]` when there is none) with the same keys on every chunk. A citation is in `metadata["cite"]`,
and the full anchors are in `anchors` and, as a string, in `metadata["anchors_json"]`. Index
`embedding_text`; show `text`; filter on `status`, `dates`, `date_first`/`date_last`, `periods`,
`references`, `terms`, `issuer` and `parties`.

`to_chunks` describes the document, chooses its strategy (or takes the plan it is given), and
turns the strategy's pieces into chunks.
"""

import json
import re
import uuid
from bisect import bisect_left, bisect_right

from ..anchors import PdfAnchor, cite
from ..chunking.pieces import Piece, StrategyContext
from ..chunking.strategies import pieces, strategy_of
from ..config import Config
from ..model import Document, Line
from ..semantic import find
from ..semantic.describe import describe
from ..semantic.model import Chunking, DocumentMetadata
from ..semantic.paragraphs import Para, locate, paragraphs
from ..semantic.rules import CHUNK_LIST_LIMIT, choose
from ..semantic.shape import shape
from .citing import anchor_json, chunk_anchors, citation
from .words import HYPHENS
from .words import RULE as JOINED_WORD

CHUNK_VERSION = "0.4.2"  # of the form of a chunk, which changes less often than that of document.json
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/pTidke/ragnaroq")

METADATA_KEYS = (
    "schema_version",
    "file_id",
    "path",
    "file_type",
    "file_sha256",
    "kind",
    "status",
    "rules",
    "sources",
    "cite",
    "part",
    "part_index",
    "page_first",
    "page_last",
    "heading",
    "title",
    "chars",
    "anchors_json",
    "image_path",
    "strategy",
    "parent_id",
    "parent_cite",
    "heading_path",
    "dates",
    "date_first",
    "date_last",
    "periods",
    "references",
    "terms",
    "issuer",
    "parties",
    "scripts",
    "part_of",
)
LIST_KEYS = ("dates", "periods", "references", "terms", "issuer", "parties")
NAME_KEYS = ("issuer", "parties")  # the two keys the relabel pass fills

ANCHORS_JSON_LIMIT = 20_000  # UTF-8 bytes
TRUNCATED = "chunk.anchors-truncated"
REMOTE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.\-]*:|//)")  # a URL a figure keeps, never fetched


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _limited(anchors: list[dict]) -> tuple[str, bool]:
    """The anchors as JSON text within ANCHORS_JSON_LIMIT UTF-8 bytes, dropping whole anchors from the end."""
    text = _json(anchors)
    if len(text.encode("utf8")) <= ANCHORS_JSON_LIMIT:
        return text, False
    kept, size = 0, 2
    for anchor in anchors:
        cost = len(_json(anchor).encode("utf8")) + (1 if kept else 0)
        if size + cost > ANCHORS_JSON_LIMIT:
            break
        size += cost
        kept += 1
    return _json(anchors[:kept]), True


def _part_names(document: Document) -> dict[int, str]:
    """The name of each part (sheet or slide) by its number, found once: a chunk looks its part up."""
    names: dict[int, str] = {}
    for page in document.pages:
        names.setdefault(page.number, page.name or "")
    return names


def _lines_of(piece: Piece, position: dict[int, int]) -> list[tuple[Line, int, int]]:
    """The lines a piece holds, in reading order, each with the `(from, to)` range of its text the
    piece holds (two ranges of one line become the range that covers both). The lines of its text
    parts are found by `locate`; the lines of its table groups are held whole."""
    held: dict[int, tuple[Line, int, int]] = {}

    def add(line: Line, start: int, end: int):
        if id(line) in held:
            _, low, high = held[id(line)]
            start, end = min(start, low), max(end, high)
        held[id(line)] = (line, start, end)

    for para, start, end in piece.parts:
        for line, low, high in locate(para, start, end):
            add(line, low, high)
    for unit in piece.units:
        for line in unit.lines:
            add(line, 0, len(line.text))
    return sorted(held.values(), key=lambda found: position.get(id(found[0]), len(position)))


def _partial(line: Line, start: int, end: int) -> bool:
    """True when the range leaves out some of the line's words; the hyphen of a divided word is not one."""
    text = line.text.rstrip()
    return start > len(text) - len(text.lstrip()) or (end < len(text) and text[end:] not in HYPHENS)


def _put_together(piece: Piece) -> bool:
    """Whether the piece holds a word that a line's end divides, without its hyphen."""
    return any(
        para.text[para.joins[k] - 1] not in HYPHENS
        for para, start, end in piece.parts
        for k in range(bisect_right(para.joins, start), bisect_left(para.joins, end))
    )


def _found(finder, text: str) -> list[str]:
    """The normalised values the finder finds in the text, in order and without repeats."""
    return list(dict.fromkeys(m.value for m in finder(text) if isinstance(m.value, str) and m.value))


def _listed(values: list[str]) -> list[str]:
    return values[:CHUNK_LIST_LIMIT] or [""]


def _day(iso: str) -> int:
    return int(iso.replace("-", ""))


def _chunk(
    document: Document,
    path: str,
    piece: Piece,
    strategy: str,
    position: dict[int, int],
    names: dict[int, str],
) -> dict | None:
    """A piece as a chunk, or None when it holds no line and no figure (nothing to cite)."""
    figure = next((unit.figure for unit in piece.units if unit.figure), None)
    located = _lines_of(piece, position)
    if not located and not figure:
        return None
    lines = [line for line, _, _ in located]
    context = [line for unit in piece.units for line in unit.context]
    chars = {line.id: (start, end) for line, start, end in located if _partial(line, start, end)}
    text = piece.text
    if figure:
        anchors = [
            {"page": figure.anchor.page, "box": list(figure.anchor.box), "line_ids": []}
            if isinstance(figure.anchor, PdfAnchor)
            else {"from": anchor_json(figure.anchor), "to": anchor_json(figure.anchor)}
        ]
        cited, numbers = cite(figure.anchor), [figure.page]
    else:
        anchors, cited = chunk_anchors(lines, chars), citation(lines)
        numbers = sorted({line.page for line in lines})
    states = {line.status for line in lines} | {unit.status for unit in piece.units}
    flags = [flag for line in [*lines, *context] for flag in line.flags]
    rules = {flag.rule for flag in flags} | {rule for unit in piece.units for rule in unit.rules}
    rules |= set(piece.rules)
    if _put_together(piece):
        rules.add(JOINED_WORD)
    anchors_json, cut = _limited(anchors)
    if cut:
        rules.add(TRUNCATED)
    pdf = document.source.format == "pdf"
    sources = {line.source for line in lines} | set(figure.ocr_sources if figure else [])
    scripts = sorted({script for line in [*lines, *context] for script in line.scripts})
    file_id = str(uuid.uuid5(NAMESPACE, path))
    if figure:
        what = figure.id
    elif piece.what_key is not None:
        what = piece.what_prefix + piece.what_key
    else:
        what = piece.what_prefix + ",".join(
            f"{line.id}:{chars[line.id][0]}-{chars[line.id][1]}" if line.id in chars else line.id
            for line in lines
        )
    dates = _found(find.dates, text)
    heading = piece.heading_path[-1] if piece.heading_path else ""
    metadata = {
        "schema_version": CHUNK_VERSION,
        "file_id": file_id,
        "path": path,
        "file_type": document.source.format,
        "file_sha256": document.source.sha256,
        "kind": piece.kind,
        "status": "blocked" if "blocked" in states else "flagged" if "flagged" in states else "accepted",
        "rules": ",".join(sorted(rules)),
        "sources": ",".join(sorted(sources)),
        "cite": f"{path}, {cited}" if cited else path,
        "part": (f"p. {numbers[0]}" if pdf else names.get(numbers[0], "")) if numbers else "",
        "part_index": numbers[0] if numbers else 0,
        "page_first": numbers[0] if pdf and numbers else 0,
        "page_last": numbers[-1] if pdf and numbers else 0,
        "heading": heading,
        "title": document.title or "",
        "chars": len(text),
        "anchors_json": anchors_json,
        "image_path": figure.path if figure and not REMOTE.match(figure.path) else "",  # a saved file only
        "strategy": strategy,
        "parent_id": str(uuid.uuid5(NAMESPACE, f"{file_id}|parent|{piece.parent}")),
        "parent_cite": f"{path}, {piece.parent_cite}" if piece.parent_cite else path,
        "heading_path": " › ".join(piece.heading_path),
        "dates": _listed(dates),
        "date_first": _day(min(dates)) if dates else 0,  # ISO dates sort as the days they name
        "date_last": _day(max(dates)) if dates else 0,
        "periods": _listed(_found(find.periods, text)),
        "references": _listed(_found(find.references, text)),
        "terms": _listed(list(dict.fromkeys(piece.terms))),
        "issuer": [""],  # filled by the relabel pass, from the folder's groups
        "parties": [""],
        "scripts": "+".join(scripts),
        "part_of": f"{piece.part_of[0]}/{piece.part_of[1]}" if piece.part_of else "",
    }
    assert tuple(metadata) == METADATA_KEYS
    return {
        "id": str(uuid.uuid5(NAMESPACE, f"{file_id}|{document.source.sha256}|{what}")),
        "text": text,
        "embedding_text": piece.embedding_text,
        "metadata": metadata,
        "anchors": anchors,
    }


def _kept(paras: list[Para], include: tuple[str, ...], pdf: bool) -> list[Para]:
    """The paragraphs of a status in `include` (a table of a file that is not a PDF is kept: its
    groups of rows are decided alone), with each heading path made again from the headings kept."""
    kept = [p for p in paras if p.status in include or (p.kind == "table" and p.table and not pdf)]
    stack: list[tuple[int, str]] = []
    for para in kept:
        if para.kind == "heading":
            while stack and stack[-1][0] >= para.level:
                stack.pop()
            stack.append((para.level, para.text))
        para.heading_path = tuple(text for _, text in stack)
    return kept


def to_chunks(
    document: Document,
    config: Config,
    include: tuple[str, ...] = ("accepted", "flagged"),
    *,
    path: str | None = None,
    choice: Chunking | None = None,
    meta: DocumentMetadata | None = None,
) -> list[dict]:
    """The document's chunks, cut by the strategy of `choice`; without one, by the plan in `meta`,
    else by the rules over `meta` (described here when not given). Lines of a status not in
    `include` are left out with the paragraph or group of rows that holds them."""
    if config.chunk_chars < 1:
        raise ValueError(f"chunk_chars must be at least 1, not {config.chunk_chars}")
    path = path or document.source.filename
    if choice is None:
        meta = meta or describe(document, path=path)
        choice = meta.chunking or choose(meta, config)
    elif meta is None:
        meta = describe(document, path=path)
    strategy = strategy_of(choice.strategy)
    paras = paragraphs(document)
    found = shape(paras, document)
    kept = _kept(paras, include, document.source.format == "pdf")
    context = StrategyContext(document, kept, found, meta, choice, config, include)
    position = {id(line): i for i, line in enumerate(document.lines())}
    names = _part_names(document)
    chunks = [_chunk(document, path, piece, strategy, position, names) for piece in pieces(context)]
    return [chunk for chunk in chunks if chunk and chunk["metadata"]["status"] in include]


def to_jsonl(chunks: list[dict]) -> str:
    return "".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in chunks)


def relabel_jsonl(text: str, issuer: list[str], parties: list[str]) -> tuple[str, list[str]]:
    """`text` (chunks as JSON Lines) with every chunk's `issuer` and `parties` set to the given names
    (each through `_listed`), and the ids of the chunks whose bytes changed: a list differs, or a key
    was missing. Nothing else in a chunk changes. A chunk that lacks a key (one written by 0.4.0) gets
    the key order of METADATA_KEYS with the missing keys filled and is stamped with CHUNK_VERSION.
    Every line stays, in order, and is written as `to_jsonl` writes it. A line that is not a chunk
    object raises ValueError naming its number."""
    lists = {"issuer": _listed(list(issuer)), "parties": _listed(list(parties))}
    out: list[str] = []
    changed: list[str] = []
    # split on "\n" only: str.splitlines also cuts at U+2028, U+0085 and others that JSON text may hold
    rows = text.split("\n")
    if rows[-1] == "":
        rows.pop()
    for number, row in enumerate(rows, 1):
        try:
            chunk = json.loads(row)
        except ValueError as error:
            raise ValueError(f"line {number}: not JSON ({error})") from None
        if not (
            isinstance(chunk, dict)
            and isinstance(chunk.get("id"), str)
            and isinstance(chunk.get("metadata"), dict)
        ):
            raise ValueError(f"line {number}: not a chunk object (it needs an id and a metadata object)")
        meta = chunk["metadata"]
        if any(key not in meta for key in NAME_KEYS):
            missing = [key for key in METADATA_KEYS if key not in meta and key not in NAME_KEYS]
            if missing:
                raise ValueError(f"line {number}: the chunk lacks the metadata keys {missing}")
            meta = {key: lists[key] if key in NAME_KEYS else meta[key] for key in METADATA_KEYS}
            meta["schema_version"] = CHUNK_VERSION
            chunk["metadata"] = meta
            changed.append(chunk["id"])
        elif any(meta[key] != lists[key] for key in NAME_KEYS):
            meta.update(lists)
            changed.append(chunk["id"])
        out.append(json.dumps(chunk, ensure_ascii=False) + "\n")
    return "".join(out), changed
