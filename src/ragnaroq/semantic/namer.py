"""A small local language model as the reader of the places where a document names its issuer and parties.
Optional: `pip install ragnaroq[semantic]`.

The model gets the fixed prompt, three fixed examples and the text of the places (`model_input`), and answers
with JSON. It runs through Hugging Face transformers, offline, and is held to the same rules as the image
describer (`ocr/describe.py`): the files are pinned to one revision and their SHA-256 sums are checked before
anything is loaded; no code from the model repository is ever fetched or run (`trust_remote_code=False`, and
a pin lists no `.py` file); the files are fetched only when `download=True`. Decoding is greedy, so the same
files and the same input give the same reply.

`stage.py` imports this module for the digest of the prompt, the examples and the recipe, and the core
install has no torch: nothing here imports torch, transformers or huggingface_hub until a model is used.
"""

import fnmatch
import hashlib
import importlib.metadata
import os
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..ocr import EngineUnavailable, disable_xet
from .places import Place, model_input
from .stage import ReaderTimeout


@dataclass(frozen=True)
class Pin:
    """One model at one revision: `files` maps each file the model needs (no `.py` file, no docs) to its
    SHA-256, `size` is the whole download as a human string, `dtype` the type the weights are loaded in."""

    repo: str
    revision: str
    files: Mapping[str, str]
    size: str
    dtype: Literal["bfloat16", "float32"]


# Each revision is the repository's commit on 2026-11-30. Each repository was ungated and its card's licence
# was apache-2.0 on that day, checked through the Hub API. The checksums are the Hub's `lfs.sha256` for the
# large files and the SHA-256 of the file itself for the small ones. Task 15 keeps the winner only.
# SmolLM3-3B is not a candidate: its chat template writes today's date into the prompt (R19).
CANDIDATES: dict[str, Pin] = {
    "qwen3-1.7b": Pin(
        repo="Qwen/Qwen3-1.7B",
        revision="70d244cc86ccca08cf5af4e1e306ecf908b1ad5e",
        files={
            "config.json": "1ddb5b89ebc90dcb417a45c213d818577e65976454d29385c8f6140771d95197",
            "generation_config.json": "2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2",
            "merges.txt": "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5",
            "model-00001-of-00002.safetensors": "169ad53ec313c3a34b06c0809216e4fc072cce444a5d4ff2b59690d064130ed5",
            "model-00002-of-00002.safetensors": "912becff8d60672aa8628ef08c05898d9adf17c2ad4ae3caf99b065622fdeff9",
            "model.safetensors.index.json": "0d660e94b165eb912669a5249dff44b83188c4777a07ddb9611fb78d91b0578d",
            "tokenizer.json": "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
            "tokenizer_config.json": "d5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101",
            "vocab.json": "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
        },
        size="4.1 GB",
        dtype="bfloat16",
    ),
    "qwen3-0.6b": Pin(
        repo="Qwen/Qwen3-0.6B",
        revision="c1899de289a04d12100db370d81485cdf75e47ca",
        files={
            "config.json": "660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd",
            "generation_config.json": "2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2",
            "merges.txt": "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5",
            "model.safetensors": "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b",
            "tokenizer.json": "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
            "tokenizer_config.json": "d5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101",
            "vocab.json": "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
        },
        size="1.5 GB",
        dtype="float32",
    ),
}
DEFAULT = "qwen3-1.7b"

# Names how the places are read: the prompt, the examples and greedy decoding. They are in the digest of the
# names rules (`stage.rules_digest`), so a change to any of them is a change to the pinned rules.
RECIPE = "names-1"
MAX_NEW_TOKENS = 200
NEEDS = "The names stage needs torch and transformers: pip install 'ragnaroq[semantic]'."

PROMPT = (
    "You read the opening, the signature block and the key sentences of a document. Each part of the text is "
    "marked with its place in square brackets, such as [opening] or [between]. Find two things.\n"
    "issuer: the organisations the document says issued or published it: the letterhead, the body that says "
    "'issued by' or 'published by', or the organisation a letter is sent from. A contract or agreement "
    "usually has no issuer.\n"
    "parties: the parties a contract or agreement is made between, as in 'This Agreement is made between X "
    "and Y'. A document that is not a contract or agreement has no parties.\n"
    "The document's title or type, such as 'Services Agreement', 'Memorandum', 'Revenue Procedure' or "
    "'Notice of ...', is never an issuer or a party.\n"
    "Answer with JSON of exactly this shape and nothing else: "
    '{"issuer": [...], "parties": [...]}. '
    "Each entry is one name copied exactly as written in one passage of the text: the same letters, spelling "
    "and punctuation. Never run two names together. "
    "Do not use role words such as 'the Seller', 'the Company' or 'the Buyer', and do not add descriptors, "
    "addresses or titles. Do not list a person who only signs for an organisation. "
    "Name each organisation once. If the text names no issuer or no party, give an empty list. "
    "Never invent a name that is not in the text."
)

# Three short examples, each the model input as `model_input` writes it and the exact reply: a notice, a
# contract and a letter. The organisations are invented. Each name stands in the text as written, where a rule
# of names.py would back it (tests/test_namer.py checks this).
EXAMPLES: tuple[tuple[str, str], ...] = (
    (
        "[opening]\n"
        "Northwind Utilities Ltd\n"
        "Notice of Tariff Change\n"
        "Northwind Utilities Ltd gives notice that the standard water tariff changes on 1 April. "
        "Customers do not need to act.",
        '{"issuer": ["Northwind Utilities Ltd"], "parties": []}',
    ),
    (
        "[opening]\n"
        "Freight Services Agreement\n"
        'This Agreement is made between Harbor Lane Foods Ltd ("the Buyer") and Quillon Freight Ltd '
        '("the Carrier"). The Carrier will deliver the goods to the Buyer.\n'
        "Signed for Harbor Lane Foods Ltd\n"
        "By: Dana Whitfield\n"
        "Signed for Quillon Freight Ltd\n"
        "By: Sam Rowe\n"
        "[between]\n"
        'This Agreement is made between Harbor Lane Foods Ltd ("the Buyer") and Quillon Freight Ltd '
        '("the Carrier").',
        '{"issuer": [], "parties": ["Harbor Lane Foods Ltd", "Quillon Freight Ltd"]}',
    ),
    (
        "[opening]\n"
        "Brightwater Savings Bank\n"
        "12 Quay Street, Fairhaven\n"
        "Dear Mr Okafor,\n"
        "Your account statement is enclosed.\n"
        "Yours sincerely\n"
        "Priya Nair\n"
        "Brightwater Savings Bank",
        '{"issuer": ["Brightwater Savings Bank"], "parties": []}',
    ),
)


def _defused(text: str, tokenizer) -> str:
    """`text` with each special or added token string of the tokenizer (Qwen3's <think> and <tool_call> are
    added tokens not marked special) broken by a zero-width space after its first character, so that a
    document cannot write a control token into the prompt."""
    added = getattr(tokenizer, "get_added_vocab", None)
    tokens = set(getattr(tokenizer, "all_special_tokens", None) or ()) | set(
        added() if callable(added) else ()
    )
    for token in sorted({str(t) for t in tokens if t}):
        if len(token) > 1 and token in text:
            text = text.replace(token, token[0] + "\u200b" + token[1:])
    return text


def _messages(text: str) -> list[dict[str, str]]:
    """The conversation: the prompt, each example as a user turn and its reply, then the places."""
    messages = [{"role": "system", "content": PROMPT}]
    for given, answer in EXAMPLES:
        messages += [{"role": "user", "content": given}, {"role": "assistant", "content": answer}]
    return [*messages, {"role": "user", "content": text}]


# ------------------------------------------------------------------------------------------- the reader


def default_folder(pin: Pin) -> Path:
    """Where huggingface_hub keeps the pinned revision: `HF_HUB_CACHE`, else `HUGGINGFACE_HUB_CACHE`, else
    `$HF_HOME/hub`, with `HF_HOME` defaulting to `$XDG_CACHE_HOME/huggingface` and that to
    `~/.cache/huggingface`."""
    hub = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if not hub:
        cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
        hub = os.path.join(os.environ.get("HF_HOME") or os.path.join(cache, "huggingface"), "hub")
    root = Path(os.path.expandvars(os.path.expanduser(hub)))
    return root / f"models--{pin.repo.replace('/', '--')}" / "snapshots" / pin.revision


def _fetch_hint(pin: Pin) -> str:
    return f"Pass --semantic-download to fetch {pin.repo} at revision {pin.revision[:12]} ({pin.size})."


_HARMLESS = ("README*", "LICENSE*", "*.md", ".gitattributes")


def _unpinned(folder: Path, pin: Pin) -> list[str]:
    """The visible files in `folder` that the pin does not list, other than docs: an extra chat template,
    added-tokens file or index file would change what is loaded."""
    found = []
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if (
            relative.name.startswith(".")
            and relative.name != ".gitattributes"
            or any(part.startswith(".") for part in relative.parts[:-1])
        ):
            continue
        if not path.is_file() or relative.as_posix() in pin.files:
            continue
        if any(fnmatch.fnmatchcase(relative.name, pattern) for pattern in _HARMLESS):
            continue
        found.append(relative.as_posix())
    return found


def verify(folder: Path, pin: Pin) -> None:
    """Raise EngineUnavailable naming the files that are missing, or the first file whose SHA-256 differs
    from the pin. Both messages name `--semantic-download` and the download size."""
    missing = [name for name in pin.files if not (folder / name).is_file()]
    if missing:
        raise EngineUnavailable(
            f"Model files are missing from {folder} ({', '.join(missing)}). {_fetch_hint(pin)}"
        )
    extra = _unpinned(folder, pin)
    if extra:
        raise EngineUnavailable(
            f"{folder} holds {', '.join(extra)}, which the pin does not list, and a model is loaded from the "
            f"pinned files only. Remove them or use another folder. {_fetch_hint(pin)}"
        )
    for name, expected in pin.files.items():
        digest = hashlib.sha256()
        try:
            with (folder / name).open("rb") as handle:
                while block := handle.read(1 << 20):
                    digest.update(block)
        except OSError as error:
            raise EngineUnavailable(
                f"{name} in {folder} could not be read ({type(error).__name__}: {error}). {_fetch_hint(pin)}"
            ) from error
        if digest.hexdigest() != expected:
            raise EngineUnavailable(
                f"{name} in {folder} is not the file of {pin.repo}@{pin.revision[:12]} (its SHA-256 differs). "
                f"Remove it and fetch the model again. {_fetch_hint(pin)}"
            )


_CLOCK = re.compile(r"strftime_now|datetime|date_string|\bnow\b|\btoday\b|current[_ ]date", re.IGNORECASE)


def _refuse_clock(tokenizer) -> None:
    """A chat template that reads the date makes the prompt change with the clock: the same files and the
    same input would no longer give the same bytes (R19)."""
    template = str(getattr(tokenizer, "chat_template", None) or "")
    found = _CLOCK.search(template)
    if found:
        raise EngineUnavailable(
            f"The chat template of this model reads the date ({found.group(0)!r}), so its prompt would change "
            "from day to day and the names would not be repeatable."
        )


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


class LocalNamer:
    name = "namer"

    def __init__(self, model_dir: str | None = None, download: bool = False, pin: str = DEFAULT):
        if pin not in CANDIDATES:
            raise ValueError(f"Unknown names model {pin!r}; the models are {', '.join(sorted(CANDIDATES))}.")
        self.model_dir, self.download = model_dir, download
        self._pin = CANDIDATES[pin]
        self._loaded: tuple | None = None  # tokenizer, model, torch
        self._found: Path | None = None  # where check() found the files
        self._version: str | None = None
        self._failed: EngineUnavailable | None = None

    def _folder(self) -> Path:
        return Path(self.model_dir) if self.model_dir else default_folder(self._pin)

    @staticmethod
    def _torch():
        try:
            import torch
        except ImportError as error:
            raise EngineUnavailable(NEEDS) from error
        return torch

    def version(self) -> str:
        """The model, its revision, its type, the library versions and the recipe. It is part of what the
        names cache remembers, so an upgrade of any of them reads again. Worked out once, without loading
        the model."""
        if self._version is None:
            torch = self._torch()
            build = getattr(torch, "__version__", None) or _package_version("torch") or "unknown"
            transformers = _package_version("transformers")
            if transformers is None:
                raise EngineUnavailable(NEEDS)
            pin = self._pin
            self._version = (
                f"{pin.repo}@{pin.revision[:12]} {pin.dtype} torch={build} transformers={transformers} "
                f"recipe={RECIPE}"
            )
        return self._version

    def _missing(self, folder: Path) -> list[str]:
        """The files not in `folder`; without `download`, any missing file is an error."""
        missing = [name for name in self._pin.files if not (folder / name).is_file()]
        if missing and not self.download:
            raise EngineUnavailable(
                f"Model files are missing from {folder} ({', '.join(missing)}). {_fetch_hint(self._pin)}"
            )
        return missing

    def _locate(self) -> Path:
        """The folder holding the files: `model_dir` or the cache, after a download when it is asked for and
        files are missing. Nothing is checked or loaded."""
        folder = self._folder()
        if not self._missing(folder):
            return folder
        disable_xet()  # Xet transfers hang behind a proxy
        pin = self._pin
        try:
            from huggingface_hub import snapshot_download

            # Only the pinned files; checked and loaded where they landed, whatever the cache settings.
            return Path(
                snapshot_download(
                    pin.repo,
                    revision=pin.revision,
                    allow_patterns=list(pin.files),
                    **({"local_dir": self.model_dir} if self.model_dir else {}),
                )
            )
        except Exception as error:
            raise EngineUnavailable(
                f"Could not download {pin.repo}@{pin.revision[:12]} ({type(error).__name__}: {error})."
            ) from error

    def check(self) -> None:
        """What a run asks for at its start: the files are there (fetched first, with `download=True`) and
        the libraries are installed. Their checksums and the loading wait for the first read."""
        self._missing(self._folder())  # the files first: that is what a person can fix
        self._torch()
        try:
            import transformers  # noqa: F401
        except ImportError as error:
            raise EngineUnavailable(NEEDS) from error
        self._found = self._locate()

    def prepare(self) -> None:
        if self._loaded:
            return
        if self._failed:
            raise self._failed  # not hashed and loaded again
        self._missing(self._folder())
        torch = self._torch()
        try:
            import transformers
        except ImportError as error:
            raise EngineUnavailable(NEEDS) from error
        folder = self._found or self._locate()
        try:
            verify(folder, self._pin)
            # Only the checked files: nothing fetched, no code run, no pickled weights.
            offline = {"trust_remote_code": False, "local_files_only": True, "use_safetensors": True}
            try:
                tokenizer = transformers.AutoTokenizer.from_pretrained(folder, **offline)
                _refuse_clock(tokenizer)
                model = transformers.AutoModelForCausalLM.from_pretrained(
                    folder, dtype=getattr(torch, self._pin.dtype), **offline
                )
            except EngineUnavailable:
                raise
            except Exception as error:
                raise EngineUnavailable(
                    f"The names model could not be loaded ({type(error).__name__}: {error})."
                ) from error
        except EngineUnavailable as error:
            self._failed = error
            raise
        self._loaded = (tokenizer, model.eval(), torch)

    def read(self, places: Sequence[Place], seconds: float) -> str:
        """The model's reply to the places, as text: only the new tokens, decoded. Raises `ReaderTimeout`
        when the reply was not done within `seconds`."""
        self.prepare()
        assert self._loaded
        tokenizer, model, torch = self._loaded
        from transformers import MaxTimeCriteria, StoppingCriteriaList

        # The thinking mode is switched off where the template has one (Qwen3, SmolLM3).
        extra = {"enable_thinking": False} if "enable_thinking" in str(tokenizer.chat_template or "") else {}
        prompt = tokenizer.apply_chat_template(
            _messages(_defused(model_input(places), tokenizer)),
            add_generation_prompt=True,
            tokenize=False,
            **extra,
        )
        started = time.monotonic()
        inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
        with torch.inference_mode():
            out = model.generate(
                **inputs,
                do_sample=False,
                temperature=None,  # the pinned generation_config's sampling flags neither apply nor warn
                top_p=None,
                top_k=None,
                max_new_tokens=MAX_NEW_TOKENS,
                stopping_criteria=StoppingCriteriaList([MaxTimeCriteria(seconds)]),
            )
        if time.monotonic() - started >= seconds:
            raise ReaderTimeout(f"The names model was not done within {seconds:g} seconds.")
        new = out[0][inputs["input_ids"].shape[-1] :]
        return tokenizer.decode(new, skip_special_tokens=True).strip()
