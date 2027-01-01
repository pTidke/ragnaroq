"""Look up the known security faults of the libraries that pyproject.toml allows, all extras included: once with the
lowest versions that it allows, once with the newest. Fails for every fault but those in `ACCEPTED`, and for those
too once there is a version without them.

    pip install pip-audit uv
    python .github/scripts/audit.py

It asks PyPI about the libraries, and nothing about this project leaves the machine.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parents[2]
PYTHON = "3.12"  # the oldest that pyproject.toml allows
# Faults without a mended version, by any of their names, and why they do not reach RAGnaroq.
ACCEPTED = {
    "CVE-2026-137940": "a crash in Pillow's ImageMath, which RAGnaroq does not call",
}


def judge(report: dict) -> tuple[list[str], list[str]]:
    """What fails, and what is accepted for now, of a report of pip-audit."""
    wrong, accepted = {}, {}  # as sets that keep their order: pip-audit tells a fault once for each list that has it
    for library in report["dependencies"]:
        if "skip_reason" in library:
            wrong[f"{library['name']} was not looked up: {library['skip_reason']}"] = None
            continue
        for fault in library["vulns"]:
            what = f"{library['name']} {library['version']}: {fault['id']}"
            reasons = [ACCEPTED[name] for name in (fault["id"], *fault["aliases"]) if name in ACCEPTED]
            if fault["fix_versions"]:
                wrong[f"{what}, mended in {', '.join(fault['fix_versions'])}"] = None
            elif reasons:
                accepted[f"{what}, {reasons[0]}"] = None
            else:
                wrong[f"{what}, not mended yet: see whether it reaches RAGnaroq"] = None
    return list(wrong), list(accepted)


def audit(versions: str) -> dict:
    """The report of pip-audit on the `lowest-direct` or the `highest` versions."""
    with tempfile.TemporaryDirectory() as folder:
        pins = Path(folder) / "requirements.txt"
        chosen = ["--all-extras", "--python-version", PYTHON, "--resolution", versions]
        subprocess.run(
            ["uv", "pip", "compile", "--quiet", *chosen, str(ROOT / "pyproject.toml"), "-o", str(pins)], check=True
        )
        options = ["--no-deps", "--disable-pip", "--progress-spinner", "off", "--format", "json"]
        ran = subprocess.run(["pip-audit", *options, "-r", str(pins)], capture_output=True, text=True)
    if ran.returncode not in (0, 1):  # 1 says that it found something
        sys.exit(ran.stderr)
    try:
        return json.loads(ran.stdout)
    except ValueError:
        sys.exit(ran.stderr)


def main() -> int:
    failed = False
    for versions in ("lowest-direct", "highest"):
        report = audit(versions)
        wrong, accepted = judge(report)
        print(f"{versions}: {len(report['dependencies'])} libraries, {len(wrong)} to mend, {len(accepted)} accepted")
        for line in (*(f"  {one}" for one in wrong), *(f"  accepted: {one}" for one in accepted)):
            print(line)
        failed = failed or bool(wrong)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
