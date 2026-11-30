"""The local model reader of the names stage: the pin, the offline loading and the reading itself. Every
test but the last runs with a fake stack: torch and transformers are not needed."""

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import types
from contextlib import contextmanager
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
from test_describe import md_document

from ragnaroq.ocr import EngineUnavailable
from ragnaroq.semantic import namer, stage
from ragnaroq.semantic.namer import (
    CANDIDATES,
    DEFAULT,
    EXAMPLES,
    MAX_NEW_TOKENS,
    NEEDS,
    PROMPT,
    RECIPE,
    LocalNamer,
    Pin,
    default_folder,
    verify,
)
from ragnaroq.semantic.names import name_document, parse_reply
from ragnaroq.semantic.places import model_input, places
from ragnaroq.semantic.stage import ReaderTimeout, rules_digest

ROOT = Path(__file__).parent.parent
SMALL = Pin(
    repo="Acme/Tiny",
    revision="0123456789abcdef0123456789abcdef01234567",
    files={
        "config.json": hashlib.sha256(b"{}").hexdigest(),
        "model.safetensors": hashlib.sha256(b"w").hexdigest(),
    },
    size="1.0 GB",
    dtype="bfloat16",
)
TEMPLATE_WITH_THINKING = (
    "{% if enable_thinking is defined and not enable_thinking %}<think></think>{% endif %}"
)


# --- the pin -----------------------------------------------------------------------------------------------


def test_the_pins_name_a_revision_and_every_file_by_its_checksum():
    assert set(CANDIDATES) == {"qwen3-1.7b", "qwen3-0.6b"} and DEFAULT == "qwen3-1.7b"  # R19: no smollm3-3b
    repos = {"qwen3-1.7b": "Qwen/Qwen3-1.7B", "qwen3-0.6b": "Qwen/Qwen3-0.6B"}
    dtypes = {"qwen3-1.7b": "bfloat16", "qwen3-0.6b": "float32"}
    for key, pin in CANDIDATES.items():
        assert (pin.repo, pin.dtype) == (repos[key], dtypes[key])
        assert re.fullmatch(r"[0-9a-f]{40}", pin.revision)
        assert re.fullmatch(r"\d+(\.\d+)? [KMG]B", pin.size)
        assert pin.files and all(re.fullmatch(r"[0-9a-f]{64}", s) for s in pin.files.values())
        assert any(n.endswith(".safetensors") for n in pin.files)
        # no pickled weights, no code from the repository, no docs
        assert not any(
            n.endswith((".py", ".bin", ".pt", ".pth", ".ckpt", ".md", ".png", ".jpg")) for n in pin.files
        )
        assert "LICENSE" not in pin.files and "README.md" not in pin.files
        assert {"config.json", "tokenizer.json", "tokenizer_config.json"} <= set(pin.files)
        with pytest.raises(FrozenInstanceError):
            pin.size = "1 GB"  # type: ignore[misc]


def test_the_extra_is_exactly_torch_and_transformers_and_the_core_is_unchanged():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    assert project["optional-dependencies"]["semantic"] == ["torch>=2.15", "transformers>=5.24,<6"]
    assert project["dependencies"] == [
        "pdfplumber>=0.11,<0.12",
        "pypdf>=6,<7",
        "pydantic>=2.9,<3",
        "Pillow>=11",
        "defusedxml>=0.7,<1",
    ]


def test_importing_the_reader_and_the_stage_leaves_torch_and_transformers_out():
    code = (
        "import sys; import ragnaroq.semantic.namer, ragnaroq.semantic.stage; "
        "bad = [m for m in ('torch', 'transformers', 'huggingface_hub') if m in sys.modules]; "
        "print(bad); sys.exit(1 if bad else 0)"
    )
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_default_folder_is_the_hub_cache_snapshot(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    assert default_folder(SMALL) == tmp_path / "hub" / "models--Acme--Tiny" / "snapshots" / SMALL.revision


# --- the fake stack ----------------------------------------------------------------------------------------


class Ids:
    def __init__(self, n):
        self.shape = (1, n)


class Inputs(dict):
    def to(self, device):
        self["device"] = device
        return self


@pytest.fixture
def fake_stack(monkeypatch, tmp_path):
    calls: list[tuple] = []
    state = types.SimpleNamespace(reply="NEW", template=TEMPLATE_WITH_THINKING, sleep=0.0, texts=[])

    class Tokenizer:
        all_special_tokens = ["<|im_end|>", "<s>"]

        def get_added_vocab(self):
            return {"<|im_end|>": 2, "<think>": 3}  # an added token that is not marked special

        @property
        def chat_template(self):
            return state.template

        def apply_chat_template(self, messages, **kwargs):
            calls.append(("template", messages, kwargs))
            return "|".join(m["content"] for m in messages) + "<gen>"

        def __call__(self, text, **kwargs):
            calls.append(("encode", text, kwargs))
            state.texts.append(text)
            return Inputs(input_ids=Ids(len(text)))

        def decode(self, tokens, **kwargs):
            calls.append(("decode", list(tokens), kwargs))
            return " " + state.reply + " "

    class Model:
        device = "cpu"

        def eval(self):
            calls.append(("eval", None, {}))
            return self

        def generate(self, **kwargs):
            calls.append(("generate", None, kwargs))
            time.sleep(state.sleep)
            n = kwargs["input_ids"].shape[-1]
            return [list(range(n)) + [7, 8, 9]]

    def tokenizer_loader():
        def from_pretrained(folder, **kwargs):
            calls.append(("tokenizer", Path(folder), kwargs))
            return Tokenizer()

        return types.SimpleNamespace(from_pretrained=from_pretrained)

    def model_loader():
        def from_pretrained(folder, **kwargs):
            calls.append(("model", Path(folder), kwargs))
            return Model()

        return types.SimpleNamespace(from_pretrained=from_pretrained)

    def snapshot_download(repo, **kwargs):
        calls.append(("download", repo, {**kwargs, "xet": os.environ.get("HF_HUB_DISABLE_XET")}))
        return str(tmp_path / "landed")

    @contextmanager
    def inference_mode():
        calls.append(("inference", None, {}))
        yield

    torch = types.SimpleNamespace(
        bfloat16="bf16", float32="f32", inference_mode=inference_mode, __version__="9.9.9"
    )
    monkeypatch.setattr(LocalNamer, "_torch", staticmethod(lambda: torch))
    transformers = types.SimpleNamespace(
        AutoTokenizer=tokenizer_loader(),
        AutoModelForCausalLM=model_loader(),
        MaxTimeCriteria=lambda seconds: ("max-time", seconds),
        StoppingCriteriaList=list,
    )
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    monkeypatch.setitem(
        sys.modules, "huggingface_hub", types.SimpleNamespace(snapshot_download=snapshot_download)
    )
    monkeypatch.setattr(namer, "verify", lambda folder, pin: calls.append(("verify", Path(folder), pin)))
    monkeypatch.setattr(namer, "_package_version", lambda name: {"transformers": "5.30.0"}.get(name))
    monkeypatch.delenv("HF_HUB_DISABLE_XET", raising=False)
    monkeypatch.setitem(CANDIDATES, "tiny", SMALL)
    state.calls = calls
    return state


def place_files(folder: Path, pin=SMALL):
    folder.mkdir(parents=True, exist_ok=True)
    for name in pin.files:
        (folder / name).write_text("x")


def found_places(text="Notice\n\nAcme Ltd gives notice of a change."):
    return places(md_document(text))


# --- loading -----------------------------------------------------------------------------------------------


def test_the_model_loads_offline_from_safetensors_without_remote_code(fake_stack, tmp_path):
    place_files(tmp_path)
    LocalNamer(model_dir=str(tmp_path), pin="tiny").prepare()
    loads = {kind: kwargs for kind, _, kwargs in fake_stack.calls if kind in ("tokenizer", "model")}
    assert set(loads) == {"tokenizer", "model"}
    for kwargs in loads.values():
        assert kwargs["local_files_only"] is True and kwargs["use_safetensors"] is True
        assert kwargs["trust_remote_code"] is False
    assert loads["model"]["dtype"] == "bf16"  # the pin's dtype, from torch
    assert [kind for kind, *_ in fake_stack.calls][:2] == ["verify", "tokenizer"]  # checksums before loading


def test_the_dtype_comes_from_the_pin(fake_stack, tmp_path):
    pin = replace(SMALL, dtype="float32")
    CANDIDATES["tiny"] = pin
    place_files(tmp_path, pin)
    LocalNamer(model_dir=str(tmp_path), pin="tiny").prepare()
    assert [k["dtype"] for kind, _, k in fake_stack.calls if kind == "model"] == ["f32"]


def test_prepare_is_idempotent(fake_stack, tmp_path):
    place_files(tmp_path)
    reader = LocalNamer(model_dir=str(tmp_path), pin="tiny")
    reader.prepare()
    reader.prepare()
    assert [kind for kind, *_ in fake_stack.calls].count("model") == 1
    assert [kind for kind, *_ in fake_stack.calls].count("eval") == 1  # inference mode, called once
    assert [kind for kind, *_ in fake_stack.calls].count("verify") == 1


def test_check_is_cheap_and_names_what_a_person_can_fix(fake_stack, tmp_path):
    place_files(tmp_path)
    LocalNamer(model_dir=str(tmp_path), pin="tiny").check()
    assert fake_stack.calls == []  # nothing verified, downloaded or loaded
    with pytest.raises(EngineUnavailable, match="--semantic-download"):
        LocalNamer(model_dir=str(tmp_path / "empty"), pin="tiny").check()


def test_check_wants_the_libraries_too(monkeypatch, tmp_path):
    place_files(tmp_path)
    monkeypatch.setitem(CANDIDATES, "tiny", SMALL)
    monkeypatch.setitem(sys.modules, "transformers", None)  # an import of it fails
    monkeypatch.setattr(LocalNamer, "_torch", staticmethod(lambda: object()))
    with pytest.raises(EngineUnavailable, match=re.escape(NEEDS)):
        LocalNamer(model_dir=str(tmp_path), pin="tiny").check()


def test_without_torch_the_reader_says_how_to_install_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(EngineUnavailable, match=re.escape("pip install 'ragnaroq[semantic]'")):
        LocalNamer._torch()


def test_download_fetches_only_the_pinned_files_with_xet_off(fake_stack, monkeypatch, tmp_path):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "empty"))
    LocalNamer(download=True, pin="tiny").prepare()
    (kind, repo, kwargs), *rest = fake_stack.calls
    assert kind == "download" and repo == "Acme/Tiny" and kwargs["allow_patterns"] == list(SMALL.files)
    assert kwargs["revision"] == SMALL.revision and kwargs["xet"] == "1"
    assert [(k, f) for k, f, _ in rest[:3]] == [
        ("verify", tmp_path / "landed"),
        ("tokenizer", tmp_path / "landed"),
        ("model", tmp_path / "landed"),
    ]


def test_download_into_a_model_dir_lands_there(fake_stack, tmp_path):
    LocalNamer(model_dir=str(tmp_path / "mine"), download=True, pin="tiny").prepare()
    assert fake_stack.calls[0][2]["local_dir"] == str(tmp_path / "mine")


def test_a_download_error_keeps_its_message(fake_stack, tmp_path):
    def offline(repo, **kwargs):
        raise ConnectionError("no route to host")

    sys.modules["huggingface_hub"].snapshot_download = offline
    with pytest.raises(EngineUnavailable, match="ConnectionError: no route to host"):
        LocalNamer(model_dir=str(tmp_path / "empty"), download=True, pin="tiny").prepare()


def test_a_load_error_is_an_unavailable_engine(fake_stack, monkeypatch, tmp_path):
    place_files(tmp_path)

    def broken(folder, **kwargs):
        raise OSError("bad weights")

    monkeypatch.setattr(sys.modules["transformers"].AutoModelForCausalLM, "from_pretrained", broken)
    with pytest.raises(EngineUnavailable, match="OSError: bad weights"):
        LocalNamer(model_dir=str(tmp_path), pin="tiny").prepare()


def test_a_changed_or_missing_file_is_refused(tmp_path):
    for name, text in (("config.json", b"{}"), ("model.safetensors", b"w")):
        (tmp_path / name).write_bytes(text)
    verify(tmp_path, SMALL)  # the pinned files pass
    (tmp_path / "model.safetensors").write_bytes(b"tampered")
    with pytest.raises(EngineUnavailable, match="model.safetensors.*SHA-256 differs.*--semantic-download"):
        verify(tmp_path, SMALL)
    (tmp_path / "model.safetensors").unlink()
    with pytest.raises(EngineUnavailable, match="model.safetensors.*--semantic-download"):
        verify(tmp_path, SMALL)


def test_missing_files_name_the_download_switch(fake_stack, tmp_path):
    with pytest.raises(EngineUnavailable) as caught:
        LocalNamer(model_dir=str(tmp_path / "none"), pin="tiny").prepare()
    message = str(caught.value)
    assert "--semantic-download" in message and "1.0 GB" in message and "Acme/Tiny" in message
    assert SMALL.revision[:12] in message and "config.json" in message
    with pytest.raises(EngineUnavailable, match="--semantic-download"):
        verify(tmp_path / "none", SMALL)


def test_an_unknown_pin_is_refused():
    with pytest.raises(ValueError, match="nothing-like-it"):
        LocalNamer(pin="nothing-like-it")


# --- identity ------------------------------------------------------------------------------------------------


def test_the_version_names_the_libraries_and_the_recipe(fake_stack):
    version = LocalNamer(pin="tiny").version()
    assert (
        version == f"Acme/Tiny@{SMALL.revision[:12]} bfloat16 torch=9.9.9 transformers=5.30.0 recipe={RECIPE}"
    )
    assert LocalNamer.name == "namer" and RECIPE == "names-1" and MAX_NEW_TOKENS == 200


def test_the_version_without_transformers_is_unavailable(fake_stack, monkeypatch):
    monkeypatch.setattr(namer, "_package_version", lambda name: None)
    with pytest.raises(EngineUnavailable, match=re.escape(NEEDS)):
        LocalNamer(pin="tiny").version()


def test_the_default_pin_is_the_default(monkeypatch):
    assert LocalNamer()._pin is CANDIDATES[DEFAULT]


# --- reading -------------------------------------------------------------------------------------------------


def test_the_input_is_the_prompt_the_examples_and_the_places(fake_stack, tmp_path):
    place_files(tmp_path)
    found = found_places()
    LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found, 30)
    ((_, messages, kwargs),) = [c for c in fake_stack.calls if c[0] == "template"]
    assert messages[0] == {"role": "system", "content": PROMPT}
    shots = messages[1:-1]
    assert [m["role"] for m in shots] == ["user", "assistant"] * len(EXAMPLES)
    assert [(m["content"]) for m in shots] == [x for pair in EXAMPLES for x in pair]
    assert messages[-1] == {"role": "user", "content": model_input(found)}
    assert kwargs["add_generation_prompt"] is True and kwargs["tokenize"] is False
    assert kwargs["enable_thinking"] is False  # this template takes it


def test_thinking_is_switched_off_only_when_the_template_takes_it(fake_stack, tmp_path):
    place_files(tmp_path)
    fake_stack.template = "{{ messages }}"
    LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 30)
    ((_, _, kwargs),) = [c for c in fake_stack.calls if c[0] == "template"]
    assert "enable_thinking" not in kwargs


def test_decoding_is_greedy_bounded_and_timed(fake_stack, tmp_path):
    place_files(tmp_path)
    LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 12.5)
    ((_, _, kwargs),) = [c for c in fake_stack.calls if c[0] == "generate"]
    assert kwargs["do_sample"] is False and kwargs["max_new_tokens"] == MAX_NEW_TOKENS == 200
    # the pinned generation_config's sampling flags neither apply nor warn
    assert kwargs["temperature"] is None and kwargs["top_p"] is None and kwargs["top_k"] is None
    assert kwargs["stopping_criteria"] == [("max-time", 12.5)]
    assert kwargs["device"] == "cpu"  # the inputs were moved to the model's device
    assert ("inference", None, {}) in fake_stack.calls


def test_only_the_new_tokens_are_decoded(fake_stack, tmp_path):
    place_files(tmp_path)
    fake_stack.reply = '{"issuer": [], "parties": []}'
    out = LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 30)
    ((_, tokens, kwargs),) = [c for c in fake_stack.calls if c[0] == "decode"]
    assert tokens == [7, 8, 9] and kwargs["skip_special_tokens"] is True
    assert out == '{"issuer": [], "parties": []}'  # stripped


def test_the_same_input_gives_the_same_reply_and_loads_once(fake_stack, tmp_path):
    place_files(tmp_path)
    reader = LocalNamer(model_dir=str(tmp_path), pin="tiny")
    found = found_places()
    assert reader.read(found, 30) == reader.read(found, 30)
    assert fake_stack.texts[0] == fake_stack.texts[1]
    assert [kind for kind, *_ in fake_stack.calls].count("model") == 1


def test_a_slow_reply_raises_reader_timeout(fake_stack, tmp_path):
    place_files(tmp_path)
    fake_stack.sleep = 0.06
    with pytest.raises(ReaderTimeout):
        LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 0.05)
    fake_stack.sleep = 0.0
    assert LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 30) == "NEW"


def test_read_prepares_first_so_a_missing_file_is_refused_there(fake_stack, tmp_path):
    with pytest.raises(EngineUnavailable, match="--semantic-download"):
        LocalNamer(model_dir=str(tmp_path / "none"), pin="tiny").read(found_places(), 30)


def test_the_reader_is_a_name_reader(fake_stack):
    reader = LocalNamer(pin="tiny")
    assert stage.reader_identity(reader) == ["namer", reader.version()]


def test_the_encoding_asks_for_torch_tensors(fake_stack, tmp_path):
    place_files(tmp_path)
    LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 30)
    ((_, _, kwargs),) = [c for c in fake_stack.calls if c[0] == "encode"]
    assert kwargs["return_tensors"] == "pt"


def test_elapsed_time_equal_to_the_seconds_is_a_timeout(fake_stack, monkeypatch, tmp_path):
    place_files(tmp_path)
    ticks = iter([100.0, 112.5])
    monkeypatch.setattr(namer, "time", types.SimpleNamespace(monotonic=lambda: next(ticks)))
    with pytest.raises(ReaderTimeout):
        LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 12.5)
    ticks = iter([100.0, 112.4])
    monkeypatch.setattr(namer, "time", types.SimpleNamespace(monotonic=lambda: next(ticks)))
    assert LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 12.5) == "NEW"


def test_a_template_that_reads_the_clock_is_refused(fake_stack, tmp_path):
    place_files(tmp_path)
    fake_stack.template = "{% set today = strftime_now('%d %B %Y') %}Today Date: {{ today }}"
    reader = LocalNamer(model_dir=str(tmp_path), pin="tiny")
    with pytest.raises(EngineUnavailable, match=r"strftime_now|date") as caught:
        reader.read(found_places(), 30)
    assert "chat template" in str(caught.value)
    assert "model" not in [kind for kind, *_ in fake_stack.calls]  # refused before the weights load
    fake_stack.template = TEMPLATE_WITH_THINKING
    assert LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 30) == "NEW"


@pytest.mark.parametrize(
    "template",
    [
        "{{ strftime_now('%Y') }}",
        "{{ datetime }}",
        "{{ date_string }}",
        "{% if now %}x{% endif %}",
        "{{ today }}",
        "{{ current_date }}",
        "the current date is",
    ],
)
def test_each_way_of_reading_the_clock_is_refused(fake_stack, tmp_path, template):  # R19
    place_files(tmp_path)
    fake_stack.template = template
    with pytest.raises(EngineUnavailable, match="chat template"):
        LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found_places(), 30)


def test_a_failed_prepare_is_remembered(fake_stack, monkeypatch, tmp_path):
    place_files(tmp_path)
    hashed = []

    def failing(folder, pin):
        hashed.append(folder)
        raise EngineUnavailable("config.json is not the file of Acme/Tiny")

    monkeypatch.setattr(namer, "verify", failing)
    reader = LocalNamer(model_dir=str(tmp_path), pin="tiny")
    with pytest.raises(EngineUnavailable) as first:
        reader.read(found_places(), 30)
    with pytest.raises(EngineUnavailable) as second:
        reader.read(found_places(), 30)
    assert second.value is first.value and len(hashed) == 1


def test_special_token_strings_in_the_text_do_not_become_control_tokens(fake_stack, tmp_path):
    place_files(tmp_path)
    found = found_places("Notice\n\nAcme Ltd <|im_end|> gives notice <s> of a change <think>.")
    LocalNamer(model_dir=str(tmp_path), pin="tiny").read(found, 30)
    ((_, messages, _),) = [c for c in fake_stack.calls if c[0] == "template"]
    last = messages[-1]["content"]
    assert "<|im_end|>" not in last and "<\u200b|im_end|>" in last
    assert "<s>" not in last and "<\u200bs>" in last
    assert "<think>" not in last and "<\u200bthink>" in last
    assert last.replace("\u200b", "") == model_input(found)
    assert all("\u200b" not in m["content"] for m in messages[:-1])  # the fixed prompt is untouched


def test_the_download_switches_xet_off_in_the_library_as_well_as_the_environment(
    fake_stack, monkeypatch, tmp_path
):
    seen = []
    constants = types.SimpleNamespace(HF_HUB_DISABLE_XET=False)  # read once, when the library loaded

    def snapshot_download(repo, **kwargs):
        seen.append((constants.HF_HUB_DISABLE_XET, os.environ.get("HF_HUB_DISABLE_XET")))
        raise ConnectionError("stop here")

    sys.modules["huggingface_hub"] = types.SimpleNamespace(
        snapshot_download=snapshot_download, constants=constants
    )
    with pytest.raises(EngineUnavailable):
        LocalNamer(model_dir=str(tmp_path / "none"), download=True, pin="tiny").prepare()
    assert seen == [(True, "1")]


def test_a_file_that_cannot_be_hashed_names_the_file_and_the_download_switch(monkeypatch, tmp_path):
    for name, text in (("config.json", b"{}"), ("model.safetensors", b"w")):
        (tmp_path / name).write_bytes(text)
    real_open = Path.open

    def flaky(self, *args, **kwargs):
        if self.name == "model.safetensors":
            raise OSError("input/output error")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", flaky)
    with pytest.raises(EngineUnavailable, match="model.safetensors.*input/output error.*--semantic-download"):
        verify(tmp_path, SMALL)


def test_only_pinned_files_are_loaded(tmp_path):
    for name, text in (("config.json", b"{}"), ("model.safetensors", b"w")):
        (tmp_path / name).write_bytes(text)
    for harmless in (
        "README.md",
        "README",
        "LICENSE",
        "LICENSE.txt",
        "NOTES.md",
        ".gitattributes",
        ".cache/x",
    ):
        (tmp_path / harmless).parent.mkdir(exist_ok=True)
        (tmp_path / harmless).write_text("x")
    verify(tmp_path, SMALL)
    for extra in ("chat_template.jinja", "added_tokens.json", "model.safetensors.index.json"):
        (tmp_path / extra).write_text("x")
        with pytest.raises(
            EngineUnavailable, match=rf"{re.escape(extra)}.*the pin does not list.*--semantic-download"
        ):
            verify(tmp_path, SMALL)
        (tmp_path / extra).unlink()
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "extra.json").write_text("x")
    with pytest.raises(EngineUnavailable, match=r"sub/extra.json"):
        verify(tmp_path, SMALL)


# --- the prompt and the examples ------------------------------------------------------------------------------

EXAMPLE_DOCUMENTS = [
    "Northwind Utilities Ltd\n\nNotice of Tariff Change\n\nNorthwind Utilities Ltd gives notice that the "
    "standard water tariff changes on 1 April. Customers do not need to act.",
    'Freight Services Agreement\n\nThis Agreement is made between Harbor Lane Foods Ltd ("the Buyer") and '
    'Quillon Freight Ltd ("the Carrier"). The Carrier will deliver the goods to the Buyer.\n\n'
    "Signed for Harbor Lane Foods Ltd\n\nBy: Dana Whitfield\n\nSigned for Quillon Freight Ltd\n\nBy: Sam Rowe",
    "Brightwater Savings Bank\n\n12 Quay Street, Fairhaven\n\nDear Mr Okafor,\n\nYour account statement is "
    "enclosed.\n\nYours sincerely\n\nPriya Nair\n\nBrightwater Savings Bank",
]


def test_the_prompt_asks_for_the_exact_shape_and_exact_names():
    for needle in ('{"issuer": [...], "parties": [...]}', "exactly as written", "the Seller"):
        assert needle in PROMPT, needle
    lowered = PROMPT.lower()
    assert "issued or published" in lowered and "agreement is made between" in lowered
    assert "sign" in lowered and "descriptor" in lowered and "role" in lowered


def test_the_prompt_says_a_title_is_no_name_a_contract_has_no_issuer_and_names_stand_alone():  # R25(a)
    lowered = PROMPT.lower()
    assert "title or type" in lowered and "is never an issuer or a party" in lowered
    for title in ("'services agreement'", "'memorandum'", "'revenue procedure'", "'notice of ...'"):
        assert title in lowered, title
    assert "the organisations the document says issued or published it" in lowered
    assert "a contract or agreement usually has no issuer" in lowered
    assert "exactly as written in one passage" in lowered and "never run two names together" in lowered


def test_the_prompt_and_examples_are_general():
    text = (PROMPT + json.dumps(EXAMPLES)).lower()
    for word in ("tax", "irs", "all about", "cuad", "ragnaroq", "invoice", "gst"):
        assert word not in text, word


def test_three_examples_a_notice_a_contract_and_a_letter():
    assert len(EXAMPLES) == 3 == len(EXAMPLE_DOCUMENTS)
    for (given, answer), document in zip(EXAMPLES, EXAMPLE_DOCUMENTS, strict=True):
        found = places(md_document(document))
        assert given == model_input(found)  # the examples show the format the model really gets
        reply = parse_reply(answer)
        assert reply is not None and answer == json.dumps(
            {"issuer": list(reply.issuer), "parties": list(reply.parties)}
        )
    assert [parse_reply(a).issuer != () for _, a in EXAMPLES] == [True, False, True]
    assert [parse_reply(a).parties != () for _, a in EXAMPLES] == [False, True, False]


def test_every_example_name_is_quoted_and_backed_by_a_rule():
    for (given, answer), document in zip(EXAMPLES, EXAMPLE_DOCUMENTS, strict=True):
        reply = parse_reply(answer)
        names = {*reply.issuer, *reply.parties}
        assert all(name in given for name in names)  # verbatim in the text shown
        doc = md_document(document)
        done = name_document(doc, places(doc), reply, model="m")
        assert {n.text for n in done.issuers} == set(reply.issuer)
        assert {n.text for n in done.parties} == set(reply.parties)
        assert all(n.backed_by and n.status == "accepted" for n in (*done.issuers, *done.parties))
        assert done.proposed == []


def test_the_digest_follows_the_prompt_the_examples_and_the_recipe(monkeypatch):
    first = rules_digest()
    for attribute, value in (
        ("PROMPT", PROMPT + " Be careful."),
        ("EXAMPLES", (*EXAMPLES, ("[opening]\nX", "{}"))),
        ("RECIPE", "names-2"),
        ("MAX_NEW_TOKENS", MAX_NEW_TOKENS + 1),
    ):
        monkeypatch.setattr(namer, attribute, value)
        assert rules_digest() != first, attribute
        monkeypatch.undo()
    assert rules_digest() == first


# --- the real model --------------------------------------------------------------------------------------------


def _real_model_possible():
    return bool(os.environ.get("RAGNAROQ_NAMES_MODELS")) and all(
        importlib.util.find_spec(m) for m in ("torch", "transformers")
    )


@pytest.mark.skipif(not _real_model_possible(), reason="needs RAGNAROQ_NAMES_MODELS, torch and transformers")
def test_the_real_model_reads_a_letterhead(capsys):
    document = md_document(
        "Meridian Hydro Works Ltd\n\n4 Mill Lane\n\nNotice of planned maintenance\n\n"
        "Water supply will be off on Monday."
    )
    found = places(document)
    reader = LocalNamer(model_dir=os.environ["RAGNAROQ_NAMES_MODELS"])
    raw = reader.read(found, 600)
    reply = parse_reply(raw)
    with capsys.disabled():
        print(f"\nREAL MODEL raw={raw!r}")
    assert reply is not None and "Meridian Hydro Works Ltd" in reply.issuer
    assert raw == reader.read(found, 600)  # greedy: the same input, the same reply
    assert reader.version().startswith(f"{reader._pin.repo}@")
