"""Fetch the real tuning documents for the names reference sets (no labels).

Run once, from the repository root:

    python references/names/fetch_tuning.py --cuad-json SCRATCH/CUAD_v1.json --task-dir TASK_DIR

Only sources `chosen.txt` marks "unused" (or has never seen) are taken; each one used is marked
"tuning" there. Files go to `tuning/real/` and are named as the held-out sets name theirs
(cuad-<type>-<n>.pdf, irs-<id>.pdf, fr-<number>.html), with CUAD numbers starting at 11 so that no
name is one a held-out set uses. Nothing here runs the names stage or opens a held-out set.

`--task-dir` receives `t2-real-files.json` and `t2-cuad-parties.json`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch_heldout as fh  # noqa: E402

HERE = fh.HERE
OUT = HERE / "tuning" / "real"
CUAD_REVISION = "a3c393f5d103fd0c516374e4fdff676c8176dcb1"  # the revision `chosen.txt` was made at
CUAD_FIRST_NUMBER = 11
CUAD_WANTED = 12
IRS_WANTED = 8
FR_WANTED = 8
FR_PER_AGENCY = 2


def read_chosen() -> dict[str, str]:
    return dict(line.split("\t") for line in (HERE / "chosen.txt").read_text().splitlines() if line)


def fetch_cuad(chosen: dict, found: dict) -> dict[str, dict]:
    info = json.loads(fh.get(fh.CUAD_API))
    by_type: dict[str, list[dict]] = {}
    for sibling in info["siblings"]:
        path = sibling["rfilename"]
        if "/full_contract_pdf/" not in path or not path.endswith(".pdf"):
            continue
        if sibling["size"] > fh.CUAD_MAX_BYTES or "cuad:" + path in chosen:
            continue
        by_type.setdefault(fh.cuad_kind(path), []).append(sibling)
    result = {}
    for kind in sorted(by_type, key=fh.order_key):
        if len(result) >= CUAD_WANTED:
            break
        for sibling in sorted(by_type[kind], key=lambda s: fh.order_key(s["rfilename"]))[:4]:
            path = sibling["rfilename"]
            data = fh.get(fh.CUAD_FILE.format(rev=CUAD_REVISION, path=urllib.parse.quote(path)))
            name = f"cuad-{fh.slug(kind)}-{CUAD_FIRST_NUMBER}.pdf"
            (OUT / name).write_bytes(data)
            if not fh.readable(OUT / name):
                (OUT / name).unlink()
                continue
            result[name] = {
                "source": path,
                "sha256": fh.sha256(data),
                "fetched_on": fh.FETCHED_ON,
                "kind": "cuad",
                "agency": "",
            }
            break
    return result


def fetch_irs(chosen: dict) -> dict[str, dict]:
    result = {}
    unused = sorted(k for k, v in chosen.items() if k.startswith("irs:") and v == "unused")
    for key in sorted(unused, key=fh.order_key):
        if len(result) >= IRS_WANTED:
            break
        url = key.removeprefix("irs:")
        name = "irs-" + url.rsplit("/", 1)[1]
        data = fh.get(url)
        if not data.startswith(b"%PDF"):
            continue
        (OUT / name).write_bytes(data)
        if not fh.readable(OUT / name):
            (OUT / name).unlink()
            continue
        result[name] = {
            "source": url,
            "sha256": fh.sha256(data),
            "fetched_on": fh.FETCHED_ON,
            "kind": "irs",
            "agency": "IRS",
        }
    return result


def fetch_fr(chosen: dict) -> dict[str, dict]:
    numbers = sorted(
        k.removeprefix("fr:") for k, v in chosen.items() if k.startswith("fr:") and v == "unused"
    )
    meta: dict[str, dict] = {}
    for start in range(0, len(numbers), 20):
        query = "fields[]=document_number&fields[]=publication_date&fields[]=agencies"
        url = fh.FR_API_DOCS.format(numbers=",".join(numbers[start : start + 20])) + "?" + query
        for row in json.loads(fh.get(url)).get("results", []):
            agencies = [a.get("raw_name") or a.get("name") for a in row.get("agencies", [])]
            if agencies and agencies[0]:
                meta[row["document_number"]] = {"date": row["publication_date"], "agencies": agencies}
    by_agency: dict[str, list[str]] = {}
    for number, row in meta.items():
        by_agency.setdefault(row["agencies"][0], []).append(number)
    result = {}
    per_agency: dict[str, int] = {}
    for agency in sorted(by_agency, key=fh.order_key):
        for number in sorted(by_agency[agency], key=fh.order_key):
            if len(result) >= FR_WANTED or per_agency.get(agency, 0) >= FR_PER_AGENCY:
                continue
            url = fh.FR_HTML.format(date=meta[number]["date"], number=number)
            data = fh.fetch_fr_html(url, number)
            if data is None:
                continue
            name = f"fr-{number}.html"
            (OUT / name).write_bytes(data)
            if not fh.readable(OUT / name):
                (OUT / name).unlink()
                continue
            per_agency[agency] = per_agency.get(agency, 0) + 1
            result[name] = {
                "source": url,
                "sha256": fh.sha256(data),
                "fetched_on": fh.FETCHED_ON,
                "kind": "fr",
                "agency": "; ".join(meta[number]["agencies"]),
            }
    return result


def cuad_parties(cuad_json: Path, files: dict) -> dict[str, list[str]]:
    def norm(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip(" -_")

    wanted = {
        norm(m["source"].split("/")[-1].removesuffix(".pdf")): name
        for name, m in files.items()
        if m["kind"] == "cuad"
    }
    parties = {}
    for contract in json.loads(cuad_json.read_text())["data"]:
        name = wanted.get(norm(contract["title"]))
        if name:
            parties[name] = [
                a["text"]
                for paragraph in contract["paragraphs"]
                for qa in paragraph["qas"]
                if qa["id"].endswith("__Parties")
                for a in qa["answers"]
            ]
    missing = sorted(set(wanted.values()) - set(parties))
    if missing:
        raise SystemExit(f"no CUAD title matches {missing}")
    return dict(sorted(parties.items()))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cuad-json", type=Path, required=True)
    parser.add_argument("--task-dir", type=Path, required=True)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    chosen = read_chosen()
    files: dict[str, dict] = {}
    files.update(fetch_cuad(chosen, files))
    files.update(fetch_irs(chosen))
    files.update(fetch_fr(chosen))
    files = dict(sorted(files.items()))
    args.task_dir.mkdir(parents=True, exist_ok=True)
    (args.task_dir / "t2-real-files.json").write_text(json.dumps(files, indent=1) + "\n")
    (args.task_dir / "t2-cuad-parties.json").write_text(
        json.dumps(cuad_parties(args.cuad_json, files), indent=1) + "\n"
    )
    used = {
        ("cuad:" if m["kind"] == "cuad" else "irs:" if m["kind"] == "irs" else "fr:")
        + (m["source"] if m["kind"] != "fr" else n.removeprefix("fr-").removesuffix(".html"))
        for n, m in files.items()
    }
    lines = [
        f"{key}\t{'tuning' if key in used else value}" if key in used else f"{key}\t{value}"
        for key, value in chosen.items()
    ]
    known = set(chosen)
    lines += [f"{key}\ttuning" for key in sorted(used - known)]
    (HERE / "chosen.txt").write_text("\n".join(lines) + "\n")
    kinds = {k: sum(1 for m in files.values() if m["kind"] == k) for k in ("cuad", "irs", "fr")}
    print(kinds)


if __name__ == "__main__":
    main()
