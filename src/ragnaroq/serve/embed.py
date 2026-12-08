"""Embeddings for search: the protocol an embedding model meets, so search and `evaluate --chunking` can
rank chunks by their vectors whatever model makes them."""

from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    import numpy as np


class Embedder(Protocol):
    """Turns texts into vectors. `key` names the model's identity (one per model, revision and way of
    pooling) and is safe as a folder name; `dims` is the length of every vector. Passages and queries are
    embedded apart, as a model may mark them differently. Every vector is float32 and L2-normalised, so a
    dot product of two is their cosine."""

    key: str
    dims: int

    def embed_passages(self, texts: Sequence[str]) -> "np.ndarray":
        """One row per text, in the order given: shape (len(texts), dims)."""
        ...

    def embed_query(self, text: str) -> "np.ndarray":
        """Shape (dims,)."""
        ...
