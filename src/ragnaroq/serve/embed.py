"""Embeddings for search: the protocol an embedding model meets, so search and `evaluate --chunking` can
rank chunks by their vectors whatever model makes them, and the local embedder that meets it.

The local embedder runs a small model through Hugging Face transformers, on the CPU and offline. Optional:
`pip install 'ragnaroq[embed]'`. It is held to the rules of the names model: the files are pinned to one
revision, and their SHA-256 sums are checked before anything is loaded; no code from the model repository
is ever fetched or run (`trust_remote_code=False`, and a pin lists no `.py` file); the files are fetched
only when `download=True`. The same files and the same texts, in the same order, give the same vectors.

Nothing here imports numpy, torch, transformers or huggingface_hub until a model is used.
"""

import fnmatch
import hashlib
import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol

from ..ocr import EngineUnavailable, disable_xet
from .folder import index_command, shell_quote

if TYPE_CHECKING:
    import numpy as np


class Embedder(Protocol):
    """Turns texts into vectors. `key` names the model's identity (one per model, revision, way of pooling,
    dimensions, prefixes and token cap: whatever changes the vectors) and is safe as a folder name; `dims` is
    the length of every vector. Passages and queries are embedded apart, as a model may mark them differently.
    Every vector is float32 and L2-normalised, so a dot product of two is their cosine."""

    key: str
    dims: int

    def embed_passages(self, texts: Sequence[str]) -> "np.ndarray":
        """One row per text, in the order given: shape (len(texts), dims)."""
        ...

    def embed_query(self, text: str) -> "np.ndarray":
        """Shape (dims,)."""
        ...


@dataclass(frozen=True)
class EmbedPin:
    """One embedding model at one revision. `files` maps each file the model needs (no `.py` file, no docs) to
    its SHA-256, and `size` is the whole download as a human string. A vector is the model's last hidden
    states pooled as `pooling` says (the first token's, the mean of the text's tokens, or the last token's),
    of the text after its prefix (`query_prefix` or `passage_prefix`), cut to `max_tokens` tokens; it has
    `dims` numbers."""

    repo: str
    revision: str
    files: Mapping[str, str]
    size: str
    pooling: Literal["cls", "mean", "last"]
    query_prefix: str
    passage_prefix: str
    max_tokens: int
    dims: int


# Each revision is the repository's commit on 2026-12-08. Each repository was ungated and its card's licence
# was the one noted on that day, checked through the Hub API; each has safetensors weights, and loading reads
# no `.py` file. The checksums are the Hub's `lfs.sha256` for the large files and the SHA-256 of the file
# itself for the small ones. The pooling and the prefixes are the ones each model card prescribes for
# retrieval with short queries; the token cap is the card's, or the 512 of the small models for
# Qwen3-Embedding-0.6B, so it reads the same text. A bake-off on the tuning half of the paraphrase retrieval
# set chose bge-small-en-v1.5 of four small candidates, as references/results/2026-12-08-retrieval-tuning.md
# reports. Qwen3-Embedding-0.6B is kept, measured only to show what a small model gives up, and is never the
# default.
CANDIDATES: dict[str, EmbedPin] = {
    "bge-small-en-v1.5": EmbedPin(  # MIT
        repo="BAAI/bge-small-en-v1.5",
        revision="5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
        files={
            "config.json": "094f8e891b932f2000c92cfc663bac4c62069f5d8af5b5278c4306aef3084750",
            "model.safetensors": "3c9f31665447c8911517620762200d2245a2518d6e7208acc78cd9db317e21ad",
            "special_tokens_map.json": "b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3",
            "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
            "tokenizer_config.json": "9261e7d79b44c8195c1cada2b453e55b00aeb81e907a6664974b4d7776172ab3",
            "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
        },
        size="134 MB",
        pooling="cls",
        query_prefix="Represent this sentence for searching relevant passages: ",
        passage_prefix="",
        max_tokens=512,
        dims=384,
    ),
    # Kept as the alternative for text not in English: the one multilingual model of the four.
    "multilingual-e5-small": EmbedPin(  # MIT
        repo="intfloat/multilingual-e5-small",
        revision="614241f622f53c4eeff9890bdc4f31cfecc418b3",
        files={
            "config.json": "69137736cab8b8903a07fe8afaafdda25aac55415a12a55d1bffa9f581abf959",
            "model.safetensors": "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
            "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
            "special_tokens_map.json": "d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7",
            "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
            "tokenizer_config.json": "a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b",
        },
        size="493 MB",
        pooling="mean",
        query_prefix="query: ",
        passage_prefix="passage: ",
        max_tokens=512,
        dims=384,
    ),
    # all-minilm-l6-v2 dropped: not chosen on the tuning set (see the report).
    # arctic-embed-s dropped: not chosen on the tuning set (see the report).
    "qwen3-embedding-0.6b": EmbedPin(  # Apache-2.0; a reference only
        repo="Qwen/Qwen3-Embedding-0.6B",
        revision="97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
        files={
            "config.json": "b5bf1f51fc45be473a54718cef92448d90a1be001bf9b9a44b8c7f10a19feaa9",
            "merges.txt": "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5",
            "model.safetensors": "0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd",
            "tokenizer.json": "def76fb086971c7867b829c23a26261e38d9d74e02139253b38aeb9df8b4b50a",
            "tokenizer_config.json": "253153d0738ceb4c668d2eff957714dd2bea0b56de772a9fdccd96cbf517e6a0",
            "vocab.json": "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
        },
        size="1.2 GB",
        pooling="last",
        query_prefix="Instruct: Given a web search query, retrieve relevant passages that answer the query\n"
        "Query:",
        passage_prefix="",
        max_tokens=512,
        dims=1024,
    ),
}
# Chosen on the tuning set: of the small candidates within 0.01 of the best hybrid MRR, the one that leads the
# others by more than 0.01 at the fusion constant that ships; their speeds were too close to choose by.
DEFAULT = "bge-small-en-v1.5"

NEEDS = "Embeddings need torch, transformers and numpy: pip install 'ragnaroq[embed]'."
BATCH = 32  # texts per forward pass, in the order given
THREADS = 4  # torch threads while embedding: the same count, the same sums


def slug(text: str) -> str:
    """`text` in lower case, with each run of other characters than a-z and 0-9 written as one hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# ---------------------------------------------------------------------------------------------- the files


def default_folder(pin: EmbedPin) -> Path:
    """Where huggingface_hub keeps the pinned revision: `HF_HUB_CACHE`, else `HUGGINGFACE_HUB_CACHE`, else
    `$HF_HOME/hub`, with `HF_HOME` defaulting to `$XDG_CACHE_HOME/huggingface` and that to
    `~/.cache/huggingface`."""
    hub = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if not hub:
        cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
        hub = os.path.join(os.environ.get("HF_HOME") or os.path.join(cache, "huggingface"), "hub")
    root = Path(os.path.expandvars(os.path.expanduser(hub)))
    return root / f"models--{pin.repo.replace('/', '--')}" / "snapshots" / pin.revision


def _fetch_hint(pin: EmbedPin, fetch: str | None = None) -> str:
    """How to get the pinned files: a folder of them, or `--embed-download`; for a server's embedder, which
    never downloads, `fetch`, the `ragnaroq index` command that fetches them."""
    if fetch:
        return (
            f"Pass --embed-models with a folder of the model's files, or fetch them once with: {fetch} "
            f"({pin.size}); the server never downloads."
        )
    return (
        f"Pass --embed-models with a folder of the model's files, or --embed-download to fetch {pin.repo} at "
        f"revision {pin.revision[:12]} ({pin.size})."
    )


# Docs, and the settings sentence-transformers keeps beside a model, which transformers never reads; each
# pattern is matched against a file's name and its path in the folder.
_HARMLESS = (
    "README*",
    "LICENSE*",
    "*.md",
    ".gitattributes",
    "modules.json",
    "sentence_bert_config.json",
    "config_sentence_transformers.json",
    "1_Pooling/*",
)


def _unpinned(folder: Path, pin: EmbedPin) -> list[str]:
    """The visible files in `folder` that the pin does not list, other than docs and the settings of
    sentence-transformers: a `.py` file, an added-tokens file or another tokenizer file would change what is
    loaded."""
    found = []
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if (
            relative.name.startswith(".")
            and relative.name != ".gitattributes"
            or any(part.startswith(".") for part in relative.parts[:-1])
        ):
            continue
        shown = relative.as_posix()
        if not path.is_file() or shown in pin.files:
            continue
        if any(fnmatch.fnmatchcase(relative.name, p) or fnmatch.fnmatchcase(shown, p) for p in _HARMLESS):
            continue
        found.append(shown)
    return found


def _unlisted(folder: Path, pin: EmbedPin, extra: list[str]) -> EngineUnavailable:
    return EngineUnavailable(
        f"{folder} holds {', '.join(extra)}, which the pin does not list, and a model is loaded from the "
        f"pinned files only. Remove them, or pass --embed-models with a folder of its own for {pin.repo} "
        f"at revision {pin.revision[:12]} ({pin.size})."
    )


def verify(folder: Path, pin: EmbedPin, fetch: str | None = None) -> None:
    """Raise EngineUnavailable naming the files that are missing, the files the pin does not list, or the
    first file whose SHA-256 differs from the pin. Each message names the download size, and the missing and
    changed files name `--embed-download` (for a server's embedder, `fetch`, the `ragnaroq index` command
    that fetches them, as a server never downloads); files the pin does not list call for a folder of the
    model's own (`--embed-models`) instead, as a download adds no file and removes none."""
    missing = [name for name in pin.files if not (folder / name).is_file()]
    if missing:
        raise EngineUnavailable(
            f"Model files are missing from {folder} ({', '.join(missing)}). {_fetch_hint(pin, fetch)}"
        )
    extra = _unpinned(folder, pin)
    if extra:
        raise _unlisted(folder, pin, extra)
    for name, expected in pin.files.items():
        digest = hashlib.sha256()
        try:
            with (folder / name).open("rb") as handle:
                while block := handle.read(1 << 20):
                    digest.update(block)
        except OSError as error:
            raise EngineUnavailable(
                f"{name} in {folder} could not be read ({type(error).__name__}: {error}). "
                f"{_fetch_hint(pin, fetch)}"
            ) from error
        if digest.hexdigest() != expected:
            raise EngineUnavailable(
                f"{name} in {folder} is not the file of {pin.repo}@{pin.revision[:12]} (its SHA-256 differs). "
                f"Remove it and fetch the model again. {_fetch_hint(pin, fetch)}"
            )


def candidate_keys() -> dict[str, str]:
    """The key of each candidate's vector index, with the candidate's name (as `--embed-model` takes it).
    Making the keys loads no model."""
    return {LocalEmbedder(pin=name).key: name for name in CANDIDATES}


def embed_flags(embedder: "Embedder") -> list[str]:
    """The switches that give `ragnaroq index --embed` the model and the files of `embedder`: `--embed-model`
    for a candidate other than the default, `--embed-models` when its files come from a folder given; none
    for the default model from the cache, or for an embedder that is not a candidate."""
    flags = []
    name = getattr(embedder, "name", DEFAULT)
    if name in CANDIDATES and name != DEFAULT:
        flags += ["--embed-model", name]
    model_dir = getattr(embedder, "model_dir", None)
    if model_dir:
        flags += ["--embed-models", shell_quote(model_dir)]
    return flags


def _quiet_progress(transformers) -> "Callable[[], None]":
    """Turn transformers' progress bars off, so loading a model draws no "Loading weights" bar among the
    notes on stderr; give back what turns them on again if they were on."""
    logging = getattr(getattr(transformers, "utils", None), "logging", None)
    if logging is None or not hasattr(logging, "disable_progress_bar"):
        return lambda: None
    shown = logging.is_progress_bar_enabled()
    logging.disable_progress_bar()
    return logging.enable_progress_bar if shown else (lambda: None)


# ------------------------------------------------------------------------------------------ the embedder


def _pool(hidden, mask, pooling: str):
    """One row per text from the last hidden states (batch, tokens, dims): the first token's state, the mean
    of the states the attention mask keeps, or the state of the last token it keeps, whichever side the
    padding is on."""
    if pooling == "cls":
        return hidden[:, 0]
    if pooling == "mean":
        kept = mask.unsqueeze(-1).bool()
        return hidden.masked_fill(~kept, 0.0).sum(dim=1) / kept.sum(dim=1).clamp(min=1)
    import torch

    last = (mask * torch.arange(1, mask.shape[1] + 1)).argmax(dim=1)
    return hidden[torch.arange(hidden.shape[0]), last]


class LocalEmbedder(Embedder):
    """A pinned model of CANDIDATES, chosen by its name (`pin`, as `--embed-model` takes it), run locally. The
    files come from `model_dir`, else the Hugging Face cache; with `download`, the missing ones are fetched
    there first. The model is loaded on the first text to embed.

    `serving` is the folder a server serves with this embedder. A server never downloads, so the message
    for missing or changed files then gives the `ragnaroq index` command that fetches them for that folder,
    not `--embed-download` alone. `state_dir` is where that folder's index is, when that is not in it."""

    def __init__(
        self,
        model_dir: str | None = None,
        download: bool = False,
        pin: str = DEFAULT,
        serving: str | os.PathLike | None = None,
        state_dir: str | os.PathLike | None = None,
    ):
        if pin not in CANDIDATES:
            raise ValueError(
                f"Unknown embedding model {pin!r}; the models are {', '.join(sorted(CANDIDATES))}."
            )
        self.model_dir, self.download, self.serving = model_dir, download, serving
        self.state_dir = state_dir
        self.name = pin
        self._pin = p = CANDIDATES[pin]
        # The prefixes and the token cap change the vectors too: a short digest of them ends the key.
        shaping = json.dumps([p.query_prefix, p.passage_prefix, p.max_tokens]).encode()
        digest = hashlib.sha256(shaping).hexdigest()[:8]
        self.key = f"{slug(p.repo)}-{p.revision[:12]}-{p.pooling}-{p.dims}-{digest}"
        self.dims = p.dims
        self._loaded: tuple | None = None  # numpy, torch, tokenizer, model
        self._found: Path | None = None  # where check() found the files
        self._verified: Path | None = None  # where check() checked them
        self._failed: EngineUnavailable | None = None

    @property
    def pinned(self) -> EmbedPin:
        """The model's pin: a vector index of its vectors records it."""
        return self._pin

    @staticmethod
    def _libraries():
        try:
            import numpy
            import torch
            import transformers
        except ImportError as error:
            raise EngineUnavailable(NEEDS) from error
        return numpy, torch, transformers

    def _folder(self) -> Path:
        return Path(self.model_dir) if self.model_dir else default_folder(self._pin)

    def _fetch(self) -> str | None:
        """For a server's embedder, the `ragnaroq index` command that fetches the files for its folder."""
        if self.serving is None:
            return None
        flags = ("--embed", *embed_flags(self), "--embed-download")
        return index_command(self.serving, *flags, state_dir=self.state_dir)

    def _locate(self) -> Path:
        """The folder holding the files: `model_dir` or the cache, after a download when it is asked for and
        files are missing; without `download`, a missing file is an error. Only the missing files are
        fetched, so a file already there is never replaced (the check names one that differs), and nothing
        is fetched into a `model_dir` that holds files the pin does not list: it is another model's folder,
        or the user's. Nothing is checked or loaded."""
        folder = self._folder()
        pin = self._pin
        missing = [name for name in pin.files if not (folder / name).is_file()]
        if not missing:
            return folder
        if not self.download:
            raise EngineUnavailable(
                f"Model files are missing from {folder} ({', '.join(missing)}). {_fetch_hint(pin, self._fetch())}"
            )
        if self.model_dir:
            extra = _unpinned(folder, pin)  # a folder not there yet holds none
            if extra:
                raise _unlisted(folder, pin, extra)
        disable_xet()  # Xet transfers hang behind a proxy
        try:
            from huggingface_hub import snapshot_download

            # Only the pinned files that are missing; checked and loaded where they landed, whatever the cache
            # settings.
            return Path(
                snapshot_download(
                    pin.repo,
                    revision=pin.revision,
                    allow_patterns=missing,
                    **({"local_dir": self.model_dir} if self.model_dir else {}),
                )
            )
        except Exception as error:
            raise EngineUnavailable(
                f"Could not download {pin.repo}@{pin.revision[:12]} ({type(error).__name__}: {error})."
            ) from error

    def check(self) -> None:
        """What a run asks for at its start, so it learns before any file is read whether it can embed: the
        libraries are installed (the files are of no use without them), and the files are there, fetched
        first with `download=True`, and are the pinned ones (`verify`, which the load then does not do
        again). The loading waits for the first text to embed."""
        self._libraries()
        self._found = self._locate()
        try:
            verify(self._found, self._pin, self._fetch())
        except EngineUnavailable as error:
            self._failed = error
            raise
        self._verified = self._found

    def _load(self) -> tuple:
        if self._loaded:
            return self._loaded
        if self._failed:
            raise self._failed  # not hashed and loaded again
        numpy, torch, transformers = self._libraries()
        folder = self._found or self._locate()
        try:
            if folder != self._verified:
                verify(folder, self._pin, self._fetch())
            # Only the checked files: nothing fetched, no code run, no pickled weights.
            offline = {"trust_remote_code": False, "local_files_only": True, "use_safetensors": True}
            shown_again = _quiet_progress(transformers)
            try:
                tokenizer = transformers.AutoTokenizer.from_pretrained(folder, **offline)
                model = transformers.AutoModel.from_pretrained(folder, dtype=torch.float32, **offline)
            except Exception as error:
                raise EngineUnavailable(
                    f"The embedding model could not be loaded ({type(error).__name__}: {error})."
                ) from error
            finally:
                shown_again()
        except EngineUnavailable as error:
            self._failed = error
            raise
        self._loaded = (numpy, torch, tokenizer, model.eval())
        return self._loaded

    def _embed(self, texts: list[str]) -> "np.ndarray":
        """One unit row per text: in batches of BATCH in the order given, each text cut to the pin's token
        cap, on THREADS torch threads (the caller's count is restored after)."""
        numpy, torch, tokenizer, model = self._load()
        rows = []
        threads = torch.get_num_threads()
        torch.set_num_threads(THREADS)
        try:
            with torch.inference_mode():
                for start in range(0, len(texts), BATCH):
                    batch = tokenizer(
                        texts[start : start + BATCH],
                        padding=True,
                        truncation=True,
                        max_length=self._pin.max_tokens,
                        return_tensors="pt",
                    )
                    hidden = model(**batch).last_hidden_state
                    pooled = _pool(hidden, batch["attention_mask"], self._pin.pooling)
                    rows.append(torch.nn.functional.normalize(pooled, p=2, dim=1).numpy())
        finally:
            torch.set_num_threads(threads)
        if not rows:
            return numpy.zeros((0, self.dims), dtype=numpy.float32)
        return numpy.concatenate(rows).astype(numpy.float32, copy=False)

    def embed_passages(self, texts: Sequence[str]) -> "np.ndarray":
        return self._embed([self._pin.passage_prefix + text for text in texts])

    def embed_query(self, text: str) -> "np.ndarray":
        return self._embed([self._pin.query_prefix + text])[0]
