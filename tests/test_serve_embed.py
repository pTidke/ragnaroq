"""The local embedder: the pins, the checks of the model files, the loading and the embedding. Every test but
the last runs without a model: the pins and the checks need no library, the loading runs on a fake tokenizer
and model (with real torch, where it is installed), and the last, marked `model`, runs each candidate whose
files are in `$RAGNAROQ_EMBED_MODELS/<name>` or the Hugging Face cache."""

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tomllib
import types
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from ragnaroq.cli import main
from ragnaroq.ocr import EngineUnavailable
from ragnaroq.serve import embed
from ragnaroq.serve.embed import (
    CANDIDATES,
    DEFAULT,
    NEEDS,
    EmbedPin,
    LocalEmbedder,
    _pool,
    default_folder,
    verify,
)

ROOT = Path(__file__).parent.parent
SMALL = EmbedPin(
    repo="Acme/Tiny-Embed",
    revision="0123456789abcdef0123456789abcdef01234567",
    files={
        "config.json": hashlib.sha256(b"{}").hexdigest(),
        "model.safetensors": hashlib.sha256(b"w").hexdigest(),
    },
    size="1.0 GB",
    pooling="mean",
    query_prefix="query: ",
    passage_prefix="passage: ",
    max_tokens=16,
    dims=4,
)
# What each model card prescribes: repository, pooling, query prefix, passage prefix, token cap, dimensions.
# The model chosen on the tuning set, the alternative for text not in English, and the large model kept as a
# reference.
CARDS = {
    "bge-small-en-v1.5": (
        "BAAI/bge-small-en-v1.5",
        "cls",
        "Represent this sentence for searching relevant passages: ",
        "",
        512,
        384,
    ),
    "multilingual-e5-small": ("intfloat/multilingual-e5-small", "mean", "query: ", "passage: ", 512, 384),
    "qwen3-embedding-0.6b": (
        "Qwen/Qwen3-Embedding-0.6B",
        "last",
        "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:",
        "",
        512,
        1024,
    ),
}


def place(folder: Path) -> Path:
    """The files of SMALL, as pinned."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.json").write_bytes(b"{}")
    (folder / "model.safetensors").write_bytes(b"w")
    return folder


@pytest.fixture
def tiny(monkeypatch):
    """SMALL as the candidate "tiny", with the libraries faked as installed: nothing is loaded."""
    monkeypatch.setitem(CANDIDATES, "tiny", SMALL)
    monkeypatch.setattr(LocalEmbedder, "_libraries", staticmethod(lambda: (object(), object(), object())))


# --- the pins ----------------------------------------------------------------------------------------------


def test_the_candidates_are_pinned_by_revision_and_checksum():
    shown = {
        name: (p.repo, p.pooling, p.query_prefix, p.passage_prefix, p.max_tokens, p.dims)
        for name, p in CANDIDATES.items()
    }
    assert shown == CARDS
    assert DEFAULT == "bge-small-en-v1.5"  # chosen on the tuning set; the large model is a reference only
    for pin in CANDIDATES.values():
        assert re.fullmatch(r"[0-9a-f]{40}", pin.revision)
        assert re.fullmatch(r"\d+(\.\d+)? [KMG]B", pin.size)
        assert pin.files and all(re.fullmatch(r"[0-9a-f]{64}", s) for s in pin.files.values())
        assert "model.safetensors" in pin.files
        # no pickled weights, no code from the repository, no docs
        assert not any(
            n.endswith((".py", ".bin", ".pt", ".pth", ".ckpt", ".h5", ".ot", ".onnx", ".md"))
            for n in pin.files
        )
        assert {"config.json", "tokenizer.json", "tokenizer_config.json"} <= set(pin.files)
    with pytest.raises(FrozenInstanceError):
        CANDIDATES[DEFAULT].dims = 1  # type: ignore[misc]


def test_the_embed_extra_is_torch_transformers_and_numpy():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    assert project["optional-dependencies"]["embed"] == ["torch>=2.15", "transformers>=5.24,<6", "numpy>=2"]
    assert not any(d.startswith(("torch", "transformers", "numpy")) for d in project["dependencies"])
    assert "ragnaroq[embed]" in NEEDS


def test_importing_the_embedder_and_the_command_line_loads_no_model_library():
    code = (
        "import sys; import ragnaroq.serve.embed, ragnaroq.cli; "
        "bad = [m for m in ('numpy', 'torch', 'transformers', 'huggingface_hub') if m in sys.modules]; "
        "print(bad); sys.exit(1 if bad else 0)"
    )
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert done.returncode == 0, done.stdout + done.stderr


def test_key_is_filesystem_safe_and_changes_with_revision(monkeypatch):
    monkeypatch.setitem(CANDIDATES, "tiny", SMALL)
    monkeypatch.setitem(CANDIDATES, "later", replace(SMALL, revision="f" * 40))
    tiny, later = LocalEmbedder(pin="tiny"), LocalEmbedder(pin="later")
    assert tiny.key == "acme-tiny-embed-0123456789ab-mean-4-27253513" and tiny.dims == 4
    assert later.key == "acme-tiny-embed-ffffffffffff-mean-4-27253513"
    keys = [LocalEmbedder(pin=name).key for name in CANDIDATES]
    assert len(set(keys)) == len(keys)
    for key in keys:
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", key), key
    assert re.fullmatch(rf".*-{CANDIDATES[DEFAULT].dims}-[0-9a-f]{{8}}", LocalEmbedder().key)
    with pytest.raises(ValueError, match="nothing-like-it"):
        LocalEmbedder(pin="nothing-like-it")


def test_key_changes_with_the_prefixes_and_the_token_cap(monkeypatch):
    # Each changes every vector: a pin edited at the same revision must not share an index with the old one.
    edits = {
        "query": replace(SMALL, query_prefix="search: "),
        "passage": replace(SMALL, passage_prefix=""),
        "swapped": replace(SMALL, query_prefix=SMALL.passage_prefix, passage_prefix=SMALL.query_prefix),
        "moved": replace(SMALL, query_prefix=SMALL.query_prefix + SMALL.passage_prefix, passage_prefix=""),
        "cap": replace(SMALL, max_tokens=512),
        "same": replace(SMALL, size="2.0 GB"),
    }
    monkeypatch.setitem(CANDIDATES, "tiny", SMALL)
    for name, pin in edits.items():
        monkeypatch.setitem(CANDIDATES, name, pin)
    keys = {name: LocalEmbedder(pin=name).key for name in ["tiny", *edits]}
    assert keys.pop("same") == keys["tiny"]  # the download size is not the vectors' identity
    assert len(set(keys.values())) == len(keys)
    assert all(key.startswith("acme-tiny-embed-0123456789ab-mean-4-") for key in keys.values())


# --- the files ---------------------------------------------------------------------------------------------


def test_verify_names_embed_download_and_size_when_files_are_missing(tiny, tmp_path):
    with pytest.raises(EngineUnavailable) as caught:
        verify(tmp_path / "none", SMALL)
    message = str(caught.value)
    assert "--embed-download" in message and "1.0 GB" in message and "Acme/Tiny-Embed" in message
    assert SMALL.revision[:12] in message and "config.json" in message and "model.safetensors" in message
    (tmp_path / "half").mkdir()
    (tmp_path / "half" / "config.json").write_bytes(b"{}")
    with pytest.raises(EngineUnavailable, match=r"\(model.safetensors\).*--embed-download.*\(1.0 GB\)"):
        verify(tmp_path / "half", SMALL)
    # a run asks at its start, before anything is loaded
    with pytest.raises(EngineUnavailable, match=r"--embed-download.*\(1.0 GB\)"):
        LocalEmbedder(model_dir=str(tmp_path / "half"), pin="tiny").check()
    LocalEmbedder(model_dir=str(place(tmp_path / "whole")), pin="tiny").check()


def test_verify_refuses_a_changed_file(tmp_path):
    place(tmp_path)
    verify(tmp_path, SMALL)  # the pinned files pass
    (tmp_path / "model.safetensors").write_bytes(b"tampered")
    with pytest.raises(
        EngineUnavailable, match=r"model.safetensors.*SHA-256 differs.*--embed-download.*1.0 GB"
    ):
        verify(tmp_path, SMALL)


def test_verify_refuses_a_py_file(tmp_path):
    place(tmp_path)
    for harmless in ("README.md", "README", "LICENSE", "LICENSE.txt", ".gitattributes", ".cache/x"):
        (tmp_path / harmless).parent.mkdir(exist_ok=True)
        (tmp_path / harmless).write_text("x")
    verify(tmp_path, SMALL)
    for extra in ("modeling_tiny.py", "train_script.py", "added_tokens.json", "sub/extra.json"):
        (tmp_path / extra).parent.mkdir(exist_ok=True)
        (tmp_path / extra).write_text("x")
        with pytest.raises(EngineUnavailable) as caught:
            verify(tmp_path, SMALL)
        message = str(caught.value)
        # a download adds no file and removes none, so the way out is a folder of the model's own
        assert re.search(rf"{re.escape(extra)}.*the pin does not list.*--embed-models", message), message
        assert "--embed-download" not in message and "1.0 GB" in message
        (tmp_path / extra).unlink()


def test_verify_passes_a_cache_that_sentence_transformers_filled(tmp_path):
    # sentence-transformers keeps its settings beside the model's files, and transformers reads none of them
    place(tmp_path)
    for kept in (
        "modules.json",
        "sentence_bert_config.json",
        "config_sentence_transformers.json",
        "1_Pooling/config.json",
    ):
        (tmp_path / kept).parent.mkdir(exist_ok=True)
        (tmp_path / kept).write_text("{}")
    verify(tmp_path, SMALL)


def test_the_files_come_from_the_folder_given_or_the_hub_cache_and_are_fetched_only_when_asked(
    tiny, monkeypatch, tmp_path
):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    cached = tmp_path / "hub" / "models--Acme--Tiny-Embed" / "snapshots" / SMALL.revision
    assert default_folder(SMALL) == cached
    fetched = []

    def snapshot_download(repo, **kwargs):
        fetched.append((repo, kwargs, os.environ.get("HF_HUB_DISABLE_XET")))
        return str(place(Path(kwargs.get("local_dir") or cached)))

    monkeypatch.setitem(
        sys.modules, "huggingface_hub", types.SimpleNamespace(snapshot_download=snapshot_download)
    )
    monkeypatch.delenv("HF_HUB_DISABLE_XET", raising=False)
    with pytest.raises(EngineUnavailable, match="--embed-download"):
        LocalEmbedder(pin="tiny").check()
    assert fetched == []  # never without the switch
    LocalEmbedder(pin="tiny", download=True).check()
    LocalEmbedder(model_dir=str(tmp_path / "mine"), download=True, pin="tiny").check()
    LocalEmbedder(model_dir=str(tmp_path / "mine"), download=True, pin="tiny").check()  # already there
    pinned = {"revision": SMALL.revision, "allow_patterns": list(SMALL.files)}
    assert fetched == [
        ("Acme/Tiny-Embed", pinned, "1"),
        ("Acme/Tiny-Embed", {**pinned, "local_dir": str(tmp_path / "mine")}, "1"),
    ]


def test_a_missing_library_names_the_extra_before_the_files(monkeypatch, tmp_path):
    monkeypatch.setitem(CANDIDATES, "tiny", SMALL)
    monkeypatch.setitem(sys.modules, "torch", None)  # an import of it fails
    with pytest.raises(EngineUnavailable, match=re.escape("pip install 'ragnaroq[embed]'")):
        LocalEmbedder(model_dir=str(tmp_path / "none"), pin="tiny").check()


# --- loading and embedding, on a fake model ----------------------------------------------------------------


@pytest.fixture
def fake_model(monkeypatch, tmp_path):
    """A fake tokenizer (one token per word, plus one) and model (hidden states counting up), with real torch
    and numpy. `calls` records the loads, the encodings and each forward pass's thread count."""
    torch = pytest.importorskip("torch")
    numpy = pytest.importorskip("numpy")
    calls: list[tuple] = []

    def tokenizer(texts, **kwargs):
        calls.append(("encode", list(texts), kwargs))
        lengths = [min(1 + len(text.split()), kwargs["max_length"]) for text in texts]
        mask = torch.tensor([[1] * n + [0] * (max(lengths) - n) for n in lengths])
        return {"input_ids": mask * 7, "attention_mask": mask}

    class Model:
        def eval(self):
            calls.append(("eval",))
            return self

        def __call__(self, input_ids, attention_mask):
            calls.append(("forward", torch.get_num_threads()))
            batch, width = input_ids.shape
            hidden = torch.arange(1, batch * width * 4 + 1, dtype=torch.float32).reshape(batch, width, 4)
            return types.SimpleNamespace(last_hidden_state=hidden)

    def loader(kind, made):
        def from_pretrained(folder, **kwargs):
            calls.append((kind, Path(folder), kwargs))
            return made

        return types.SimpleNamespace(from_pretrained=from_pretrained)

    transformers = types.SimpleNamespace(
        AutoTokenizer=loader("tokenizer", tokenizer), AutoModel=loader("model", Model())
    )
    monkeypatch.setitem(CANDIDATES, "tiny", SMALL)
    monkeypatch.setattr(LocalEmbedder, "_libraries", staticmethod(lambda: (numpy, torch, transformers)))
    monkeypatch.setattr(embed, "verify", lambda folder, pin: calls.append(("verify", Path(folder))))
    threads = torch.get_num_threads()
    torch.set_num_threads(3)
    yield types.SimpleNamespace(calls=calls, torch=torch, numpy=numpy, folder=place(tmp_path / "files"))
    torch.set_num_threads(threads)


def test_the_model_loads_offline_in_float32_and_embeds_in_fixed_batches(fake_model):
    torch, numpy, calls = fake_model.torch, fake_model.numpy, fake_model.calls
    embedder = LocalEmbedder(model_dir=str(fake_model.folder), pin="tiny")
    texts = [f"text {i} " + "word " * i for i in range(70)]  # from 3 to 72 tokens: the longer ones are cut
    rows = embedder.embed_passages(texts)
    assert rows.shape == (70, 4) and rows.dtype == numpy.float32
    assert numpy.allclose(numpy.linalg.norm(rows, axis=1), 1, atol=1e-6)
    assert [kind for kind, *_ in calls][:4] == ["verify", "tokenizer", "model", "eval"]  # checksums first
    for kind, folder, kwargs in (c for c in calls if c[0] in ("tokenizer", "model")):
        assert folder == fake_model.folder
        assert kwargs["trust_remote_code"] is False and kwargs["local_files_only"] is True
        assert kwargs["use_safetensors"] is True
        assert kind == "tokenizer" or kwargs["dtype"] is torch.float32
    encodes = [c for c in calls if c[0] == "encode"]
    assert [len(given) for _, given, _ in encodes] == [32, 32, 6]  # fixed batches, in input order
    assert [text for _, given, _ in encodes for text in given] == [f"passage: {t}" for t in texts]
    for _, _, kwargs in encodes:
        assert kwargs == {"padding": True, "truncation": True, "max_length": 16, "return_tensors": "pt"}
    assert {c[1] for c in calls if c[0] == "forward"} == {4}  # four threads for the call
    assert torch.get_num_threads() == 3  # and the caller's count again after it
    query = embedder.embed_query("what is due")
    assert query.shape == (4,) and query.dtype == numpy.float32
    assert calls[-2][:2] == ("encode", ["query: what is due"])
    assert [kind for kind, *_ in calls].count("model") == 1  # loaded once
    assert embedder.embed_passages([]).shape == (0, 4)


def test_a_failed_load_is_an_unavailable_engine_and_is_remembered(fake_model, monkeypatch):
    tried = []

    def broken(folder, pin):
        tried.append(folder)
        raise EngineUnavailable("model.safetensors is not the file")

    monkeypatch.setattr(embed, "verify", broken)
    embedder = LocalEmbedder(model_dir=str(fake_model.folder), pin="tiny")
    for _ in range(2):
        with pytest.raises(EngineUnavailable, match="is not the file"):
            embedder.embed_query("x")
    assert len(tried) == 1  # not hashed again
    monkeypatch.setattr(embed, "verify", lambda folder, pin: None)

    def unloadable(folder, **kwargs):
        raise OSError("bad weights")

    broken_library = types.SimpleNamespace(AutoTokenizer=types.SimpleNamespace(from_pretrained=unloadable))
    libraries = (fake_model.numpy, fake_model.torch, broken_library)
    monkeypatch.setattr(LocalEmbedder, "_libraries", staticmethod(lambda: libraries))
    with pytest.raises(EngineUnavailable, match="OSError: bad weights"):
        LocalEmbedder(model_dir=str(fake_model.folder), pin="tiny").embed_passages(["x"])


def test_pooling_follows_the_pin():
    torch = pytest.importorskip("torch")
    hidden = torch.tensor([[[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], [[7.0, 8.0], [9.0, 10.0], [11.0, 12.0]]])
    right = torch.tensor([[1, 1, 0], [1, 1, 1]])  # padding after the text
    left = torch.tensor([[0, 1, 1], [1, 1, 1]])  # padding before it
    assert _pool(hidden, right, "cls").tolist() == [[1.0, 2.0], [7.0, 8.0]]
    assert _pool(hidden, right, "mean").tolist() == [[2.0, 3.0], [9.0, 10.0]]
    assert _pool(hidden, right, "last").tolist() == [[3.0, 4.0], [11.0, 12.0]]
    assert _pool(hidden, left, "last").tolist() == [[5.0, 6.0], [11.0, 12.0]]


# --- the command line --------------------------------------------------------------------------------------


def test_the_embed_switches_are_on_index_search_and_evaluate_and_serve_never_downloads(capsys, tmp_path):
    for command in ("index", "search", "serve", "evaluate"):
        with pytest.raises(SystemExit) as stopped:
            main([command, "--help"])
        assert stopped.value.code == 0
        text = capsys.readouterr().out
        assert "--embed-models" in text, command
        assert ("--embed-download" in text) == (command != "serve"), command
    with pytest.raises(SystemExit) as stopped:
        main(["serve", str(tmp_path), "--embed-download"])
    assert stopped.value.code == 2
    assert "unrecognized arguments: --embed-download" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["evaluate", "--help"])
    text = capsys.readouterr().out
    assert "--embed-model " in text and DEFAULT in text


def _questions(tmp_path: Path) -> tuple[Path, Path]:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nReturns are due by the end of July.\n", encoding="utf8")
    questions = tmp_path / "q.jsonl"
    row = {"question": "deadline", "path": "a.md", "answer": "Returns are due by the end of July"}
    questions.write_text(json.dumps(row) + "\n", encoding="utf8")
    return docs, questions


def test_evaluate_ranks_by_vectors_with_the_model_chosen_and_stops_when_its_files_are_missing(
    tiny, monkeypatch, tmp_path, capsys
):
    from ragnaroq import chunkeval

    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    docs, questions = _questions(tmp_path)
    read = []
    monkeypatch.setattr(chunkeval, "read_bytes", lambda data, name, *args, **kwargs: read.append(name))
    out = tmp_path / "out"
    argv = ["evaluate", str(docs), "--chunking", str(questions), "--out", str(out), "--embed-model", "tiny"]
    assert main([*argv, "--retriever", "hybrid", "--embed-models", str(tmp_path / "none")]) == 1
    captured = capsys.readouterr()
    error = json.loads(captured.err)["error"]
    assert captured.out == "" and "--embed-download" in error and "1.0 GB" in error
    assert not out.exists() and read == []  # said before a file is read or written

    seen = []

    def scored(folder, asked, config, retrievers, embedder):
        seen.append((tuple(retrievers), embedder))
        raise ValueError("stop here")

    monkeypatch.setattr(chunkeval, "run_chunking", scored)
    files = str(place(tmp_path / "files"))
    assert main([*argv, "--retriever", "vector", "--embed-models", files]) == 1
    assert main([*argv, "--retriever", "hybrid", "--embed-models", files, "--embed-download"]) == 1
    assert main([*argv, "--embed-models", files]) == 1  # bm25 alone needs no model
    assert [(retrievers, type(e).__name__) for retrievers, e in seen] == [
        (("vector",), "LocalEmbedder"),
        (("hybrid",), "LocalEmbedder"),
        (("bm25",), "NoneType"),
    ]
    first, second = seen[0][1], seen[1][1]
    assert first.key == LocalEmbedder(pin="tiny").key and first.model_dir == files
    assert (first.download, second.download) == (False, True)


# --- a real model ------------------------------------------------------------------------------------------

TEXTS = [
    "The tenant pays the rent on the first day of each month.",
    "Rent is due monthly, in advance, on the first.",
    "The landlord repairs the roof and the outside walls.",
    "Either party may end this agreement with three months' notice.",
    "Returns for the year are due by the end of July.",
    "A late return is charged a penalty of 100 pounds.",
    "The fund invests in government bonds and cash.",
    "Interest is paid twice a year, in June and December.",
    "Gravity is the force that pulls two bodies towards each other.",
    "The capital of France is Paris.",
    "Water boils at 100 degrees Celsius at sea level.",
    "Section 4(2) applies only to goods imported after 1 April 2026.",
    "कर की दर पाँच प्रतिशत है।",
    "Table 3: rates by band, 0%, 20% and 40%.",
    "Signed for and on behalf of Northwind Utilities Ltd.",
    "",
    "   ",
    "Q: When is the meeting? A: On Tuesday at ten.",
    "The quick brown fox jumps over the lazy dog.",
    " ".join(["This long passage repeats to pass the token cap."] * 120),
]


def _model_folder(name: str) -> Path | None:
    """The folder holding every file of candidate `name`: `$RAGNAROQ_EMBED_MODELS/<name>`, else the Hugging
    Face cache. None when a file is not there, or torch, transformers or numpy is not installed."""
    if not all(importlib.util.find_spec(m) for m in ("numpy", "torch", "transformers")):
        return None
    pin = CANDIDATES[name]
    root = os.environ.get("RAGNAROQ_EMBED_MODELS")
    folder = Path(root) / name if root else default_folder(pin)
    return folder if all((folder / f).is_file() for f in pin.files) else None


@pytest.mark.model
@pytest.mark.parametrize("name", sorted(CANDIDATES))
def test_a_real_model_embeds_deterministically(name, monkeypatch):
    folder = _model_folder(name)
    if folder is None:
        pytest.skip(f"needs the files of {name} in $RAGNAROQ_EMBED_MODELS/{name} or the cache, and the extra")
    import numpy as np
    import torch

    pin = CANDIDATES[name]
    embedder = LocalEmbedder(model_dir=str(folder), pin=name)
    threads = torch.get_num_threads()
    first, second = embedder.embed_passages(TEXTS), embedder.embed_passages(TEXTS)
    assert first.shape == (20, pin.dims) and first.dtype == np.float32
    assert first.tobytes() == second.tobytes()  # byte-equal
    assert np.all(np.abs(np.linalg.norm(first, axis=1) - 1) <= 1e-5)
    assert torch.get_num_threads() == threads
    query = embedder.embed_query("When must the rent be paid?")
    assert query.shape == (pin.dims,) and abs(float(np.linalg.norm(query)) - 1) <= 1e-5
    assert int(np.argmax(first[:4] @ query)) in (0, 1)  # the rent, not the roof or the notice
    del embedder
    monkeypatch.setitem(CANDIDATES, "bare", replace(pin, query_prefix="", passage_prefix=""))
    bare = LocalEmbedder(model_dir=str(folder), pin="bare")
    # A passage prefix (multilingual-e5-small's) changes the vectors: each text embedded as a passage differs
    # from the same text embedded by the pin with no prefixes.
    if pin.passage_prefix:
        unmarked = bare.embed_passages(TEXTS)
        assert all(a.tobytes() != b.tobytes() for a, b in zip(first, unmarked, strict=True))
    # The same model with no prefixes, given the texts with them, gives the same bytes: they are applied.
    assert bare.embed_passages([pin.passage_prefix + t for t in TEXTS]).tobytes() == first.tobytes()
    asked = bare.embed_passages([pin.query_prefix + "When must the rent be paid?"])[0]
    assert asked.tobytes() == query.tobytes()
    if pin.query_prefix:
        assert bare.embed_query("When must the rent be paid?").tobytes() != query.tobytes()
