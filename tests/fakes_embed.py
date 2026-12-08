"""Embedding helpers for tests. A fake embedder: a hashed bag of words, so no model is loaded and a text gives
the same vector on every run and every machine; it needs numpy, as a real embedder does, but this module
imports it only when the fake embeds. And the folder of a real model's files, for the tests marked `model`."""

import hashlib
import importlib.util
import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from ragnaroq.serve.embed import CANDIDATES, default_folder

if TYPE_CHECKING:
    import numpy as np


class HashingEmbedder:
    """Each word of a text (split as BM25 splits it) adds 1 to one of `dims` places, picked by the word's
    SHA-256, and the row is then L2-normalised; a text with no word stays all zeros. `passages` holds the
    texts of each `embed_passages` call and `queries` each query, so a test can say what was embedded."""

    key = "hashing-64"
    dims = 64

    def __init__(self):
        self.passages: list[list[str]] = []
        self.queries: list[str] = []

    def _vector(self, text: str) -> "np.ndarray":
        import numpy as np

        vector = np.zeros(self.dims, dtype=np.float32)
        for word in re.findall(r"\w+", text.lower()):
            vector[int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big") % self.dims] += 1
        norm = np.linalg.norm(vector)
        return vector / norm if norm else vector

    def embed_passages(self, texts: Sequence[str]) -> "np.ndarray":
        import numpy as np

        self.passages.append(list(texts))
        rows = [self._vector(text) for text in texts]
        return np.array(rows, dtype=np.float32).reshape(len(rows), self.dims)

    def embed_query(self, text: str) -> "np.ndarray":
        self.queries.append(text)
        return self._vector(text)


def model_folder(name: str) -> Path:
    """The folder holding every file of candidate `name`: `$RAGNAROQ_EMBED_MODELS/<name>`, else the Hugging
    Face cache. The test is skipped when a file is not there, or torch, transformers or numpy is not
    installed."""
    if all(importlib.util.find_spec(m) for m in ("numpy", "torch", "transformers")):
        pin = CANDIDATES[name]
        models = os.environ.get("RAGNAROQ_EMBED_MODELS")
        folder = Path(models) / name if models else default_folder(pin)
        if all((folder / f).is_file() for f in pin.files):
            return folder
    pytest.skip(f"needs the files of {name} in $RAGNAROQ_EMBED_MODELS/{name} or the cache, and the extra")
