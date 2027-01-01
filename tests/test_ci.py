"""What lets CI be quick: tests that measure time say so and run alone, the rest run on several workers, and a
merge whose files a pull request has just passed with is not tested again. And what CI measures: how much of the
code the tests run, and the known security faults of the libraries."""

import ast
import importlib.util
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
SCRIPT = TESTS.parent / ".github" / "scripts" / "already-tested.sh"
CLOCKS = {"perf_counter", "process_time", "monotonic", "time"}


def _reads_a_clock(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in CLOCKS
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "time"
    )


def _takes_a_time(function: ast.AST) -> bool:
    """Whether it works out how long something took: the clock less an earlier reading of it. A deadline
    (`time.monotonic() - 1`) and a loop that waits until a time are no measurement."""
    return any(
        isinstance(node, ast.BinOp)
        and isinstance(node.op, ast.Sub)
        and _reads_a_clock(node.left)
        and not isinstance(node.right, ast.Constant)
        for node in ast.walk(function)
    )


def untold(source: str) -> list[str]:
    """The tests of a file that measure time, themselves or by a helper of the file, without the marker."""
    functions = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef)]
    helpers = {one.name for one in functions if not one.name.startswith("test_") and _takes_a_time(one)}
    found = []
    for one in functions:
        if not one.name.startswith("test_"):
            continue
        calls = {
            node.func.id for node in ast.walk(one) if isinstance(node, ast.Call) and hasattr(node.func, "id")
        }
        marked = any(ast.unparse(decorator) == "pytest.mark.timing" for decorator in one.decorator_list)
        if (_takes_a_time(one) or calls & helpers) and not marked:
            found.append(one.name)
    return found


@pytest.mark.parametrize("path", sorted(TESTS.glob("test_*.py")), ids=lambda path: path.name)
def test_every_test_that_measures_time_is_marked(path):
    assert untold(path.read_text(encoding="utf8")) == [], "mark with @pytest.mark.timing: CI runs those alone"


def test_what_counts_as_measuring_time():
    helper = "def took():\n    start = time.perf_counter()\n    return time.perf_counter() - start\n"
    assert untold(helper + "def test_a():\n    assert took() < 1\n") == ["test_a"]
    assert untold(helper + "@pytest.mark.timing\ndef test_a():\n    assert took() < 1\n") == []
    assert untold("def test_a():\n    start = time.time()\n    assert time.time() - start < 1\n") == [
        "test_a"
    ]
    assert untold("def test_a():\n    run(deadline=time.monotonic() - 1)\n") == []


def test_ci_measures_how_much_of_the_code_the_tests_run_and_fails_below_a_limit():
    """In one job, with the newest Python, which can count what runs without slowing it. The others run the code as
    it is used. The docs name the same limit."""
    root = TESTS.parent
    workflow = (root / ".github" / "workflows" / "checks.yml").read_text(encoding="utf8")
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf8"))
    versions = re.findall(r"Python :: 3\.(\d+)", "\n".join(project["project"]["classifiers"]))
    newest = f"3.{max(map(int, versions))}"
    measured = re.findall(r'- \{ system: (.+), python: "(.+)", coverage: "--cov --cov-fail-under=(\d+)" \}', workflow)
    [(system, python, limit)] = measured
    assert (system, python) == ("ubuntu-latest", newest) and workflow.count("--cov ") == 1
    assert '- run: python -m pytest -q -n 4 --dist worksteal -m "not timing" ${{ matrix.coverage }}\n' in workflow
    assert project["tool"]["coverage"]["run"] == {"source_pkgs": ["ragnaroq"], "branch": True}
    assert "pytest-cov>=7" in project["project"]["optional-dependencies"]["test"]
    for page in ("docs/development.md", "docs/architecture.md", "CLAUDE.md"):
        assert f"{limit}%" in (root / page).read_text(encoding="utf8"), page


@pytest.fixture(scope="module")
def audit():
    spec = importlib.util.spec_from_file_location("audit", SCRIPT.with_name("audit.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report(*faults, **library):
    """A report of pip-audit on one library."""
    return {"dependencies": [{"name": "paper", "version": "1.0", "vulns": list(faults)} | library], "fixes": []}


def _fault(name, *fix_versions, aliases=()):
    return {"id": name, "fix_versions": list(fix_versions), "aliases": list(aliases), "description": "..."}


def test_the_audit_fails_for_a_fault_that_a_newer_version_does_not_have(audit):
    wrong, accepted = audit.judge(_report(_fault("CVE-1", "1.1", "2.0")))
    assert wrong == ["paper 1.0: CVE-1, mended in 1.1, 2.0"] and accepted == []
    assert audit.judge(_report()) == ([], [])


def test_the_audit_fails_for_a_fault_without_a_mended_version_until_someone_has_looked_at_it(audit, monkeypatch):
    monkeypatch.setattr(audit, "ACCEPTED", {})
    fault = _fault("CVE-1", aliases=["GHSA-1"])
    assert audit.judge(_report(fault)) == (["paper 1.0: CVE-1, not mended yet: see whether it reaches RAGnaroq"], [])
    for name in ("CVE-1", "GHSA-1"):  # a list of faults may give either name first
        monkeypatch.setattr(audit, "ACCEPTED", {name: "in a part that is not called"})
        assert audit.judge(_report(fault)) == ([], ["paper 1.0: CVE-1, in a part that is not called"])


def test_the_audit_fails_for_an_accepted_fault_once_there_is_a_version_without_it(audit, monkeypatch):
    monkeypatch.setattr(audit, "ACCEPTED", {"CVE-1": "in a part that is not called"})
    assert audit.judge(_report(_fault("CVE-1", "1.1"))) == (["paper 1.0: CVE-1, mended in 1.1"], [])


def test_the_audit_names_a_fault_once_that_two_lists_have(audit):
    wrong, _ = audit.judge(_report(_fault("CVE-1", "1.1"), _fault("CVE-1", "1.1"), _fault("CVE-2", "1.1")))
    assert wrong == ["paper 1.0: CVE-1, mended in 1.1", "paper 1.0: CVE-2, mended in 1.1"]


def test_the_audit_fails_for_a_library_that_was_not_looked_up(audit):
    report = {"dependencies": [{"name": "paper", "skip_reason": "not on PyPI"}], "fixes": []}
    assert audit.judge(report) == (["paper was not looked up: not on PyPI"], [])


def test_ci_audits_the_libraries_every_week_and_when_their_versions_change(audit):
    root = TESTS.parent
    workflow = (root / ".github" / "workflows" / "audit.yml").read_text(encoding="utf8")
    assert re.search(r'^  schedule:\n    - cron: "\d+ \d+ \* \* [0-6]"$', workflow, re.M)
    assert "  workflow_dispatch:\n" in workflow and "- pyproject.toml\n" in workflow
    assert "run: python .github/scripts/audit.py\n" in workflow and "permissions:\n  contents: read\n" in workflow
    whole = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf8"))
    assert whole["project"]["requires-python"] == f">={audit.PYTHON}"
    # What builds the package is in no extra but `test`, so the audit sees it there.
    assert set(whole["build-system"]["requires"]) <= set(whole["project"]["optional-dependencies"]["test"])


@pytest.fixture
def history(tmp_path):
    """A repository in which `main` merged the branch `work`, and a `git` to change it with."""
    names = {f"GIT_{who}_{what}": "a@b.c" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
    plain = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

    def git(*args):
        ran = subprocess.run(
            ["git", *args],
            cwd=tmp_path,
            env=os.environ | names | plain,
            check=True,
            capture_output=True,
            text=True,
        )
        return ran.stdout.strip()

    def commit(name):
        (tmp_path / name).write_text(name)
        git("add", name)
        git("commit", "-q", "-m", name)

    git("init", "-q", "-b", "main")
    commit("first")
    git("checkout", "-q", "-b", "work")
    commit("change")
    git("checkout", "-q", "main")
    git.commit = commit
    return git


def already_tested(folder, answer="success", fails=False) -> str:
    """What the script says in `folder`, where GitHub's answer about the last run is `answer`."""
    programs = folder / "programs"
    programs.mkdir()
    fake = programs / "gh"
    fake.write_text(f'#!/bin/sh\necho "$@" > "{programs}/asked"\necho "{answer}"\nexit {int(fails)}\n')
    fake.chmod(0o755)
    env = os.environ | {"PATH": f"{programs}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "owner/name"}
    ran = subprocess.run(["bash", SCRIPT], cwd=folder, env=env, check=True, capture_output=True, text=True)
    return ran.stdout.strip()


def test_a_merge_of_what_a_pull_request_passed_with_is_not_tested_again(history, tmp_path):
    history("merge", "-q", "--no-ff", "-m", "merge", "work")
    assert already_tested(tmp_path) == "tested=true"
    assert f"head_sha={history('rev-parse', 'work')}&" in (tmp_path / "programs" / "asked").read_text()


@pytest.mark.parametrize("answer", ["failure", "cancelled", "null", ""])
def test_a_merge_is_tested_when_the_last_run_did_not_pass(history, tmp_path, answer):
    history("merge", "-q", "--no-ff", "-m", "merge", "work")
    assert already_tested(tmp_path, answer) == "tested=false"


def test_a_merge_is_tested_when_github_gives_no_answer(history, tmp_path):
    history("merge", "-q", "--no-ff", "-m", "merge", "work")
    assert already_tested(tmp_path, fails=True) == "tested=false"


def test_a_merge_is_tested_when_main_had_moved_on(history, tmp_path):
    """The run of the pull request may have been of its branch with an older `main`."""
    history.commit("another")
    history("merge", "-q", "--no-ff", "-m", "merge", "work")
    assert already_tested(tmp_path) == "tested=false"


def test_a_merge_is_tested_when_it_holds_something_else_than_the_branch(history, tmp_path):
    history("merge", "-q", "--no-ff", "--no-commit", "work")
    history.commit("slipped in")
    assert len(history("rev-parse", "HEAD^@").split()) == 2
    assert already_tested(tmp_path) == "tested=false"


def test_a_commit_that_is_no_merge_is_tested(history, tmp_path):
    history.commit("another")
    assert already_tested(tmp_path) == "tested=false"
