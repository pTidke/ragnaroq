"""`ragnaroq.folder` is a package of parts, and one import path for whoever uses it."""

import ast
from pathlib import Path

import pytest
from folder_parts import PARTS, inside, patch_inside

from ragnaroq import folder

# Each part may import from those before it, so there is no ring.
ORDER = ["state", "files", "decided", "keys", "settings", "reading", "planner", "outputs", "names", "run"]


def imported(part) -> set[str]:
    """The parts that a part imports from."""
    tree = ast.parse(Path(part.__file__).read_text(encoding="utf8"))
    found = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.level == 1]
    return {node.module or name.name for node in found for name in node.names}


def defined(part) -> set[str]:
    """The functions, classes and constants that a part makes."""
    found = set()
    for node in ast.parse(Path(part.__file__).read_text(encoding="utf8")).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            found.add(node.name)
        elif isinstance(node, ast.Assign):
            found |= {name.id for one in node.targets for name in ast.walk(one) if isinstance(name, ast.Name)}
    return found


def test_the_parts_import_from_one_another_in_one_direction():
    assert sorted(part.__name__.rpartition(".")[2] for part in PARTS) == sorted(ORDER)
    for part in PARTS:
        name = part.__name__.rpartition(".")[2]
        assert imported(part) <= set(ORDER[: ORDER.index(name)]), name


def test_no_two_parts_give_a_name_to_different_things():
    """`inside` takes a name from the first part that has it."""
    makes = [(name, part.__name__) for part in PARTS for name in defined(part)]
    assert len({name for name, _ in makes}) == len(makes)
    for part in PARTS:
        for name, value in vars(part).items():
            if not name.startswith("__"):
                assert getattr(inside, name) is value, (part.__name__, name)


def test_the_package_gives_what_the_module_gave_to_the_rest_of_the_program():
    assert folder.__all__ == [
        "Changes",
        "FileEntry",
        "FolderError",
        "IndexReport",
        "Manifest",
        "Move",
        "Plan",
        "Step",
        "compare",
        "file_id",
        "index",
        "plan",
    ]
    used = (
        "MANIFEST_VERSION",
        "READABLE_MANIFESTS",
        "STATE",
        "RETRY",
        "UNSUPPORTED",
        "supported",
        "options",
        "Setting",
        "options_line",
    )
    reasons = ("NEW", "CHANGED", "PICTURES", "OTHER_SETTINGS", "FRESH", "LOST", "FAILED", "PARTLY", "RECUT")
    reasons += ("MOVED", "COPIED")
    for name in (*folder.__all__, *used, *reasons):
        assert getattr(folder, name) is getattr(inside, name), name


def test_the_package_has_no_private_name_that_a_test_could_replace_in_vain():
    """A part does not look its functions up in the package: replaced there, the real one would still run."""
    assert [name for name in vars(folder) if name.startswith("_") and not name.startswith("__")] == []


def test_a_name_that_is_replaced_is_replaced_in_every_part_that_has_it(monkeypatch):
    has = [part for part in PARTS if "_existing_dir" in vars(part)]
    assert len(has) > 1
    real, other = inside._existing_dir, object()
    with monkeypatch.context() as patched:
        patch_inside(patched, "_existing_dir", other)
        assert all(part._existing_dir is other for part in has)
    assert all(part._existing_dir is real for part in has)
    with pytest.raises(AttributeError):
        patch_inside(monkeypatch, "_no_such_function", other)
