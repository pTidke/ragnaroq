"""ragnaroq: turn a folder of PDF, Office, HTML, Markdown, JSON, XML and CSV files into chunks for search,
with every line anchored to its place in its file and a verdict from fixed rules on whether to trust it."""

__version__ = "0.7.2"

from .config import Config, Policy  # noqa: E402
from .model import Document  # noqa: E402
from .pipeline import ConversionError, convert, write  # noqa: E402
from .readers import read_bytes  # noqa: E402
from .serve.search import search  # noqa: E402

# isort: split
# After `serve`: the two load parts of each other, and only this order loads them whole.
from .folder import FolderError, IndexReport, index  # noqa: E402

__all__ = [
    "Config",
    "ConversionError",
    "Document",
    "FolderError",
    "IndexReport",
    "Policy",
    "convert",
    "index",
    "read_bytes",
    "search",
    "write",
    "__version__",
]
