"""Fetch and split the held-out documents for the names reference sets.

Run once, from the repository root, with a scratch folder for the raw downloads and the
folder that receives the machine-readable task files:

    python references/names/fetch_heldout.py --raw SCRATCH/raw --cuad-json SCRATCH/CUAD_v1.json \
        --task-dir TASK_DIR

`--cuad-json` is where CUAD's annotations file `CUAD_v1/CUAD_v1.json` (the Hugging Face dataset
`theatticusproject/cuad`, at the commit recorded in `chosen.txt`) is saved when it is absent,
and read for the "Parties" annotations. `--task-dir` receives `t1-files.json`,
`t1-cuad-parties.json` and `t1-fr-files.json`. The script records how each file was fetched,
then splits the readable files into `heldout-a/` and `heldout-b/` next to it. Nothing here
runs the names stage.

`--fr-html` (with the same three options, after a run that left `t1-files.json`) re-fetches the
Federal Register notices already in the sets as govinfo's per-document HTML instead of PDFs,
keeping every notice in its set.

Sources (all public):
  * CUAD v1 (Contract Understanding Atticus Dataset, The Atticus Project, CC BY 4.0), full
    contract PDFs of at most 300 KB, from the Hugging Face dataset file URLs at the dataset's
    current commit, which is read from the Hub API and recorded in `chosen.txt`.
  * irs.gov: notices (n-), announcements (a-) and revenue procedures (rp-) from
    https://www.irs.gov/pub/irs-drop/ .
  * Federal Register: NOTICE documents of many agencies, listed with the federalregister.gov API
    (metadata only: agencies, page length, publication date) and downloaded one notice per file
    as govinfo's HTML, https://www.govinfo.gov/content/pkg/FR-<date>/html/<document_number>.htm,
    saved as fr-<document_number>.html (stray NUL bytes removed). A PDF page holds several notices in columns that
    ragnaroq reads interleaved; the per-document HTML holds one notice.

Outputs: the two set folders, `chosen.txt` (every source id considered, with its set or
"unused"), and the machine-readable `t1-files.json`, `t1-cuad-parties.json` and
`t1-fr-files.json` in `--task-dir`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FETCHED_ON = "2026-11-29"
CUAD_API = "https://huggingface.co/api/datasets/theatticusproject/cuad?blobs=true"
CUAD_FILE = "https://huggingface.co/datasets/theatticusproject/cuad/resolve/{rev}/{path}"
IRS_URL = "https://www.irs.gov/pub/irs-drop/{stem}.pdf"
FR_API = "https://www.federalregister.gov/api/v1/documents.json"
FR_API_DOCS = "https://www.federalregister.gov/api/v1/documents/{numbers}.json"
FR_HTML = "https://www.govinfo.gov/content/pkg/FR-{date}/html/{number}.htm"
FR_WINDOW = ("2026-10-01", "2026-11-27")
CUAD_MAX_BYTES = 300 * 1024
CUAD_PER_TYPE = 2
FR_MAX_PAGES = 3
FR_PER_AGENCY = 3
PER_SET = {"cuad": 24, "irs": 7, "fr": 16}
MIN_CHARS = 1500


def get(url: str, timeout: int = 120) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "ragnaroq-reference-fetch"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def order_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def cuad_kind(path: str) -> str:
    """The agreement type of a CUAD file: the folder just above it (not Part_I or Part_II)."""
    return path.split("/")[-2]


def name_cuad(manifest: dict, raw: Path | None = None) -> None:
    """Name every CUAD entry cuad-<agreement type>-<n>.pdf, renaming the raw file when it exists.

    A name already of that form keeps its number; the others take the next free one, in sorted
    order of their CUAD path. Running it again changes nothing.
    """
    cuad = {n: m for n, m in manifest.items() if m["kind"] == "cuad"}
    taken: set[str] = set()
    pending = []
    for name, meta in sorted(cuad.items()):
        kind = slug(cuad_kind(meta["source"]))
        if re.fullmatch(rf"cuad-{re.escape(kind)}-\d+\.pdf", name) and name not in taken:
            taken.add(name)
        else:
            pending.append((name, meta, kind))
    renamed = {}
    for name, _meta, kind in sorted(pending, key=lambda item: item[1]["source"]):
        number = 1
        while f"cuad-{kind}-{number}.pdf" in taken:
            number += 1
        new = f"cuad-{kind}-{number}.pdf"
        taken.add(new)
        renamed[name] = new
    for name, new in renamed.items():
        meta = manifest.pop(name)
        meta["agreement_type"] = slug(cuad_kind(meta["source"]))
        meta.setdefault("order", name)  # the name it was first fetched under keeps its place in the split
        manifest[new] = meta
        if raw is not None and (raw / name).exists():
            (raw / name).rename(raw / new)
    for _name, meta in cuad.items():
        meta["agreement_type"] = slug(cuad_kind(meta["source"]))


def fetch_cuad(raw: Path, cuad_json: Path, manifest: dict) -> str:
    info = json.loads(get(CUAD_API))
    rev = info["sha"]
    pdfs = [
        s
        for s in info["siblings"]
        if "/full_contract_pdf/" in s["rfilename"] and s["rfilename"].endswith(".pdf")
    ]
    by_type: dict[str, list[dict]] = {}
    for sibling in pdfs:
        if sibling["size"] <= CUAD_MAX_BYTES:
            by_type.setdefault(sibling["rfilename"].split("/")[3], []).append(sibling)
    for kind in sorted(by_type):
        for sibling in sorted(by_type[kind], key=lambda s: order_key(s["rfilename"]))[:CUAD_PER_TYPE]:
            path = sibling["rfilename"]
            name = f"tmp-{len(manifest)}.pdf"  # named by name_cuad below
            data = get(CUAD_FILE.format(rev=rev, path=urllib.parse.quote(path)))
            (raw / name).write_bytes(data)
            manifest[name] = {
                "source": path,
                "sha256": sha256(data),
                "kind": "cuad",
                "agency": "",
                "type": kind,
            }
    if not cuad_json.exists():
        cuad_json.write_bytes(get(CUAD_FILE.format(rev=rev, path="CUAD_v1/CUAD_v1.json")))
    name_cuad(manifest, raw)
    return rev


def fetch_irs(raw: Path, manifest: dict) -> None:
    for prefix in ("n", "a", "rp"):
        for year in ("26", "25", "24"):
            found = 0
            for number in range(1, 80):
                if found >= 4:
                    break
                stem = f"{prefix}-{year}-{number:02d}"
                try:
                    data = get(IRS_URL.format(stem=stem))
                except Exception:  # absent files answer 404
                    continue
                if not data.startswith(b"%PDF") or len(data) > 400 * 1024:
                    continue
                name = f"irs-{stem}.pdf"
                (raw / name).write_bytes(data)
                manifest[name] = {
                    "source": IRS_URL.format(stem=stem),
                    "sha256": sha256(data),
                    "kind": "irs",
                    "agency": "IRS",
                    "type": f"{prefix}-{year}",
                }
                found += 1


def fetch_fr_html(url: str, number: str) -> bytes | None:
    """One notice's HTML from govinfo, or None (and a line on stderr) when it is not that notice."""
    try:
        data = get(url)
    except Exception as error:
        print(f"govinfo.gov refused {number}: {error}", file=sys.stderr)
        return None
    if f"[FR Doc No: {number}]".encode() not in data:
        print(f"govinfo.gov page for {number} is not that notice", file=sys.stderr)
        return None
    # govinfo's text pages carry stray NUL bytes (around page headers and rules); the reader
    # refuses a file with NULs as "not a format RAGnaroq reads", so they are removed on saving.
    return data.replace(b"\0", b"")


def refetch_fr_html(raw: Path, manifest: dict, files_json: Path, fr_json: Path) -> None:
    """Replace the Federal Register PDFs of both sets by the same notices' govinfo HTML.

    The notices and their sets come from `files_json` (written by an earlier run); the publication
    date of each comes from the Federal Register API (metadata only). Updates the sets' folders,
    `files_json`, `fr_json` and `chosen.txt`; a replaced PDF is removed.
    """
    result = json.loads(files_json.read_text())
    old = {n: m for n, m in result["sources"].items() if m["kind"] == "fr" and n.endswith(".pdf")}
    numbers = sorted(n.removeprefix("fr-").removesuffix(".pdf") for n in old)
    dates: dict[str, str] = {}
    for start in range(0, len(numbers), 20):
        query = "fields[]=document_number&fields[]=publication_date"
        url = FR_API_DOCS.format(numbers=",".join(numbers[start : start + 20])) + "?" + query
        for row in json.loads(get(url)).get("results", []):
            dates[row["document_number"]] = row["publication_date"]
    failed = []
    for number in numbers:
        pdf, html = f"fr-{number}.pdf", f"fr-{number}.html"
        url = FR_HTML.format(date=dates.get(number, ""), number=number)
        data = fetch_fr_html(url, number) if number in dates else None
        if data is None:
            failed.append(number)
            continue
        (raw / html).write_bytes(data)
        folder = HERE / old[pdf]["set"]
        (folder / html).write_bytes(data)
        (folder / pdf).unlink(missing_ok=True)
        meta = manifest.pop(pdf)
        meta["source"], meta["sha256"] = url, sha256(data)
        manifest[html] = meta
        result[old[pdf]["set"]].remove(pdf)
        result[old[pdf]["set"]].append(html)
        del result["sources"][pdf]
        result["sources"][html] = {
            **old[pdf],
            "source": url,
            "sha256": sha256(data),
            "fetched_on": FETCHED_ON,
        }
    if failed:
        print(f"FAILED (PDF kept): {failed}", file=sys.stderr)
    for key in ("heldout-a", "heldout-b"):
        result[key].sort()
    result["sources"] = dict(sorted(result["sources"].items()))
    files_json.write_text(json.dumps(result, indent=1) + "\n")
    fr = {
        n: {"set": m["set"], "agency": m["agency"], "source": m["source"], "sha256": m["sha256"]}
        for n, m in result["sources"].items()
        if m["kind"] == "fr" and n.endswith(".html")
    }
    fr_json.write_text(json.dumps({"files": dict(sorted(fr.items()))}, indent=1) + "\n")
    write_chosen(manifest, {n: m["set"] for n, m in result["sources"].items()})


def fetch_fr(raw: Path, manifest: dict) -> None:
    """Short NOTICEs of many agencies: listed with the API, downloaded as HTML from www.govinfo.gov.

    The API gives metadata only (no federalregister.gov body URL is requested). Agencies are
    taken in the order of their hashed names, FR_PER_AGENCY notices each, at most FR_MAX_PAGES pages.
    """
    documents = []
    for page in range(1, 11):
        query = urllib.parse.urlencode(
            [
                ("conditions[type][]", "NOTICE"),
                ("conditions[publication_date][gte]", FR_WINDOW[0]),
                ("conditions[publication_date][lte]", FR_WINDOW[1]),
                ("per_page", "100"),
                ("page", str(page)),
                ("fields[]", "document_number"),
                ("fields[]", "agencies"),
                ("fields[]", "pdf_url"),
                ("fields[]", "page_length"),
                ("fields[]", "publication_date"),
            ]
        )
        documents += json.loads(get(f"{FR_API}?{query}")).get("results", [])
    by_agency: dict[str, list[dict]] = {}
    for document in documents:
        agencies = [a.get("raw_name") or a.get("name") for a in document.get("agencies", [])]
        pdf_url = document.get("pdf_url") or ""
        if (
            pdf_url.startswith("https://www.govinfo.gov/")
            and agencies
            and agencies[0]
            and 1 <= (document.get("page_length") or 99) <= FR_MAX_PAGES
        ):
            document["_agency"] = "; ".join(agencies)
            by_agency.setdefault(agencies[0], []).append(document)
    for agency in sorted(by_agency, key=order_key):
        kept = 0
        for document in sorted(by_agency[agency], key=lambda d: order_key(d["document_number"])):
            if kept >= FR_PER_AGENCY:
                break
            name = f"fr-{document['document_number']}.html"
            if name in manifest:
                kept += 1
                continue
            url = FR_HTML.format(date=document["publication_date"], number=document["document_number"])
            data = fetch_fr_html(url, document["document_number"])
            if data is None:
                continue
            (raw / name).write_bytes(data)
            manifest[name] = {
                "source": url,
                "sha256": sha256(data),
                "kind": "fr",
                "agency": document["_agency"],
                "first_agency": agency,
            }
            kept += 1


def readable(path: Path) -> bool:
    from ragnaroq.config import Config
    from ragnaroq.readers import read_bytes

    try:
        document = read_bytes(path.read_bytes(), path.name, Config(), engines=[]).document
    except Exception as error:
        print(f"unreadable {path.name}: {error}", file=sys.stderr)
        return False
    chars = sum(len(line.text) for line in document.lines())
    if chars < MIN_CHARS:
        print(f"too little text {path.name}: {chars}", file=sys.stderr)
        return False
    return True


def write_chosen(manifest: dict, where: dict) -> None:
    """chosen.txt: every source id considered, with its set or "unused"."""
    lines = []
    for name in sorted(manifest):
        meta = manifest[name]
        if meta["kind"] == "fr":
            ident = "fr:" + name.removeprefix("fr-").removesuffix(".pdf").removesuffix(".html")
        elif meta["kind"] == "irs":
            ident = "irs:" + meta["source"]
        else:
            ident = "cuad:" + meta["source"]
        lines.append(f"{ident}\t{where.get(name, 'unused')}")
    (HERE / "chosen.txt").write_text("\n".join(lines) + "\n")


def split(manifest: dict, raw: Path, cuad_json: Path, out_json: Path, parties_json: Path) -> dict:
    good = {name: meta for name, meta in manifest.items() if readable(raw / name)}
    sets: dict[str, list[str]] = {"heldout-a": [], "heldout-b": []}
    for kind in ("cuad", "irs", "fr"):
        names = [n for n, m in good.items() if m["kind"] == kind]

        # Group by type (CUAD) or first agency (FR) so both sets get every group where possible,
        # then deal the groups round-robin and alternate inside a group.
        def group(n: str) -> str:
            m = good[n]
            return m.get("type") or m.get("first_agency") or m["agency"]

        groups: dict[str, list[str]] = {}
        for name in sorted(names, key=lambda n: order_key(good[n].get("order", n))):
            groups.setdefault(group(name), []).append(name)
        taken: dict[str, int] = {"heldout-a": 0, "heldout-b": 0}
        turn = 0
        for depth in range(max((len(v) for v in groups.values()), default=0)):
            for key in sorted(groups):
                if depth >= len(groups[key]):
                    continue
                set_name = ("heldout-a", "heldout-b")[(turn + depth) % 2]
                if taken[set_name] < PER_SET[kind]:
                    sets[set_name].append(groups[key][depth])
                    taken[set_name] += 1
                turn += 1
    for set_name, files in sets.items():
        folder = HERE / set_name
        folder.mkdir(exist_ok=True)
        for name in files:
            (folder / name).write_bytes((raw / name).read_bytes())
    where = {name: set_name for set_name, files in sets.items() for name in files}
    sources = {}
    for name, meta in good.items():
        if name in where:
            sources[name] = {
                "set": where[name],
                "source": meta["source"],
                "sha256": meta["sha256"],
                "fetched_on": FETCHED_ON,
                "kind": meta["kind"],
                "agency": meta["agency"],
            }
    result = {k: sorted(v) for k, v in sets.items()}
    result["sources"] = dict(sorted(sources.items()))
    out_json.write_text(json.dumps(result, indent=1) + "\n")
    # CUAD "Parties" annotations, for the labellers to check against.
    parties = {}
    cuad = json.loads(cuad_json.read_text())["data"]

    def norm(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip(" -_")

    wanted = {
        norm(meta["source"].split("/")[-1].removesuffix(".pdf")): name
        for name, meta in manifest.items()
        if meta["kind"] == "cuad" and name in where
    }
    for contract in cuad:
        name = wanted.get(norm(contract["title"]))
        if name:  # a file name may differ from CUAD's title by trailing punctuation
            texts = []
            for paragraph in contract["paragraphs"]:
                for qa in paragraph["qas"]:
                    if qa["id"].endswith("__Parties"):
                        texts += [a["text"] for a in qa["answers"]]
            parties[name] = texts
    missing = sorted(set(wanted.values()) - set(parties))
    if missing:
        raise SystemExit(f"no CUAD title matches {missing}")
    parties_json.write_text(json.dumps(dict(sorted(parties.items())), indent=1) + "\n")
    write_chosen(manifest, where)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--cuad-json", type=Path, required=True)
    parser.add_argument(
        "--task-dir", type=Path, required=True, help="folder for t1-files.json and t1-cuad-parties.json"
    )
    parser.add_argument("--skip-fetch", action="store_true")
    parser.add_argument(
        "--fr-html",
        action="store_true",
        help="re-fetch the Federal Register notices already in the sets as govinfo HTML, same sets",
    )
    parser.add_argument(
        "--fr-only", action="store_true", help="keep the manifest and fetch only the Federal Register notices"
    )
    args = parser.parse_args()
    args.raw.mkdir(parents=True, exist_ok=True)
    manifest_path = args.raw / "manifest.json"
    if args.fr_html:
        manifest = json.loads(manifest_path.read_text())
        refetch_fr_html(
            args.raw, manifest, args.task_dir / "t1-files.json", args.task_dir / "t1-fr-files.json"
        )
        manifest_path.write_text(json.dumps(manifest, indent=1))
        return
    if args.skip_fetch or args.fr_only:
        manifest = json.loads(manifest_path.read_text())
        if args.fr_only:
            fetch_fr(args.raw, manifest)
        name_cuad(manifest, args.raw)
        manifest_path.write_text(json.dumps(manifest, indent=1))
    else:
        manifest = {}
        rev = fetch_cuad(args.raw, args.cuad_json, manifest)
        fetch_irs(args.raw, manifest)
        fetch_fr(args.raw, manifest)
        manifest_path.write_text(json.dumps(manifest, indent=1))
        (args.raw / "cuad-revision.txt").write_text(rev + "\n")
        print(f"CUAD revision {rev}")
    result = split(
        manifest,
        args.raw,
        args.cuad_json,
        args.task_dir / "t1-files.json",
        args.task_dir / "t1-cuad-parties.json",
    )
    print({k: len(v) for k, v in result.items()})


if __name__ == "__main__":
    main()
