"""Serving an indexed folder: a read-only view of what `ragnaroq index` wrote, filters on the chunks'
metadata, and the local embedding model whose vectors search ranks by."""

from .embed import LocalEmbedder
from .filters import Filters, parse_filters
from .folder import DocumentPage, FolderNotIndexed, ServedFolder

__all__ = ["DocumentPage", "Filters", "FolderNotIndexed", "LocalEmbedder", "ServedFolder", "parse_filters"]
