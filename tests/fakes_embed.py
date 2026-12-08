"""A fake embedder for tests: a hashed bag of words, so no model is loaded and a text gives the same vector on
every run and every machine. It needs numpy, as a real embedder does."""

import hashlib
import re
from collections.abc import Sequence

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

    def _vector(self, text: str) -> np.ndarray:
        vector = np.zeros(self.dims, dtype=np.float32)
        for word in re.findall(r"\w+", text.lower()):
            vector[int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big") % self.dims] += 1
        norm = np.linalg.norm(vector)
        return vector / norm if norm else vector

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        self.passages.append(list(texts))
        rows = [self._vector(text) for text in texts]
        return np.array(rows, dtype=np.float32).reshape(len(rows), self.dims)

    def embed_query(self, text: str) -> np.ndarray:
        self.queries.append(text)
        return self._vector(text)
