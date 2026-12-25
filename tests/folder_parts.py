"""The parts of `ragnaroq.folder` seen as one module, for the tests that reach inside it.

A function of one part that another part imports is a name in both. A test that replaced it in one of them would go
on testing the real one wherever the other calls it, and pass. `patch_inside` replaces it in every part that has it.
"""

import importlib
import pkgutil

from ragnaroq import folder

PARTS = [
    importlib.import_module(f"{folder.__name__}.{found.name}")
    for found in pkgutil.iter_modules(folder.__path__)
]


class _Inside:
    """Every name of every part: `inside._install`."""

    def __getattr__(self, name: str):
        for part in PARTS:
            if name in vars(part):
                return vars(part)[name]
        raise AttributeError(f"no part of ragnaroq.folder has {name!r}")


inside = _Inside()


def patch_inside(monkeypatch, name: str, value) -> None:
    """`monkeypatch.setattr` for a name of the package, in the package and in each part that has it."""
    getattr(inside, name)  # refuses a name that none has
    for part in (folder, *PARTS):
        if name in vars(part):
            monkeypatch.setattr(part, name, value)
