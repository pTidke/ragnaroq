"""Tesseract through its command-line program. No Python binding is needed."""

import io
import os
import shutil
import signal
import subprocess
from collections.abc import Sequence

from PIL import ImageChops

from ..isolation import how_it_stopped
from . import EngineKilled, EngineTimeout, EngineUnavailable, OcrLine


def parse_tsv(tsv: str) -> list[OcrLine]:
    """Group Tesseract's word rows (level 5) into lines, keeping reading order."""
    groups: dict[tuple[str, ...], list[tuple[str, float, float, float, float, float]]] = {}
    rows = tsv.splitlines()
    for row in rows[1:]:
        cells = row.split("\t")
        if len(cells) < 12 or cells[0] != "5" or not cells[11].strip():
            continue
        left, top, width, height = (float(v) for v in cells[6:10])
        groups.setdefault(tuple(cells[1:5]), []).append(
            (cells[11], left, top, left + width, top + height, float(cells[10]))
        )
    lines = []
    for words in groups.values():
        scores = [w[5] for w in words if w[5] >= 0]
        lines.append(
            OcrLine(
                text=" ".join(w[0] for w in words),
                box=(
                    min(w[1] for w in words),
                    min(w[2] for w in words),
                    max(w[3] for w in words),
                    max(w[4] for w in words),
                ),
                confidence=round(sum(scores) / len(scores), 1) if scores else None,
            )
        )
    return lines


def _encoded(image) -> bytes:
    """The image as Tesseract gets it: raw pixels, which take far less time to write than a PNG and give the same
    text. One that is drawn in colour but has none is sent as grey, a third of the size. Any other keeps its
    colours: Tesseract looks for ink in each of them by itself, so it would read something else in the grey."""
    form = "PPM" if image.mode in ("L", "RGB") else "PNG"
    if image.mode == "RGB":
        red, green, blue = image.split()
        if not (ImageChops.difference(red, green).getbbox() or ImageChops.difference(green, blue).getbbox()):
            image = red
    buffer = io.BytesIO()
    image.save(buffer, format=form)
    return buffer.getvalue()


class TesseractCli:
    name = "tesseract"
    parallel = True  # each call is a program of its own

    def __init__(self, binary: str = "tesseract", psm: int = 3, timeout: float = 120.0):
        self.binary, self.psm, self.timeout = binary, psm, timeout

    def version(self) -> str:
        if not shutil.which(self.binary):
            raise EngineUnavailable("The tesseract program is not installed.")
        output = subprocess.run(
            [self.binary, "--version"], capture_output=True, text=True, timeout=20, check=False
        )
        return (output.stdout or output.stderr).splitlines()[0].replace("tesseract", "").strip()

    def read(self, image, languages: Sequence[str]) -> list[OcrLine]:
        if not shutil.which(self.binary):
            raise EngineUnavailable("The tesseract program is not installed.")
        command = [self.binary, "stdin", "stdout", "-l", "+".join(languages), "--psm", str(self.psm)]
        command += ["--dpi", str(int(image.info.get("dpi", (300, 300))[0])), "tsv"]
        # subprocess cannot wait longer than 2,147,483 seconds, so more than that is as good as no limit.
        limit = self.timeout if self.timeout < 2_000_000 else None
        try:
            result = subprocess.run(
                command,
                input=_encoded(image),
                capture_output=True,
                timeout=limit,
                # Its own threads wait for each other more than they work: one gives the same text as fast,
                # and leaves the other processors to other pages.
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise EngineTimeout(f"it took longer than {self.timeout:g} seconds") from error
        if result.returncode:
            said = result.stderr.decode(errors="replace").strip()[:300]
            how = f"failed: {said}" if said else how_it_stopped(result.returncode, "it")
            kind = EngineKilled if result.returncode == -signal.SIGKILL else RuntimeError
            raise kind(f"Tesseract {how}")
        return parse_tsv(result.stdout.decode("utf8", errors="replace"))
