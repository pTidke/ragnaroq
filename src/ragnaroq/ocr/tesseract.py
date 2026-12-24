"""Tesseract through its command-line program. No Python binding is needed."""

import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Sequence

from PIL import ImageChops

from ..isolation import first_to_go, how_it_stopped, not_now, was_killed
from ..jobs import ended_with_the_run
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
    for (_, block, _, _), words in groups.items():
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
                block=int(block),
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


# In the first line of `tesseract --list-langs`, from version 5 on.
_FOLDER = re.compile(rb'languages in "(.+)" \(\d+\)')
_hashes: dict[tuple[str, int, int], str] = {}  # of the data files, by path, size and time of the last change
_hashing = threading.Lock()


def _sha256(path: str) -> str:
    """The SHA-256 of a file, or "" when it cannot be read. This process reads each state of it once."""
    try:
        with open(path, "rb") as file, _hashing:
            found = os.fstat(file.fileno())
            state = (path, found.st_size, found.st_mtime_ns)
            if state not in _hashes:
                _hashes[state] = hashlib.file_digest(file, "sha256").hexdigest()
            return _hashes[state]
    except (OSError, ValueError) as error:  # ValueError: a name that no file can have
        if not_now(error):
            raise
        return ""


ANSWER = 20  # seconds that it may take to say its version, or which data it has


class TesseractCli:
    name = "tesseract"
    parallel = True  # each call is a program of its own
    by_setting = False  # whether its `timeout` is the setting `ocr_timeout_seconds`, as `available` makes it

    def __init__(self, binary: str = "tesseract", psm: int = 3, timeout: float | None = 120.0):
        self.binary, self.psm, self.timeout = binary, psm, timeout

    def version(self) -> str:
        if not shutil.which(self.binary):
            raise EngineUnavailable("The tesseract program is not installed.")
        output = self._ask("--version")
        said = (output.stdout or output.stderr).decode(errors="replace")
        return said.splitlines()[0].replace("tesseract", "").strip()

    def _ask(self, what: str) -> subprocess.CompletedProcess:
        """What the program says of itself. When it is late the computer is too busy, and that is an error: another
        answer than the one it gives at another moment would be another reading key."""
        try:
            return subprocess.run([self.binary, what], capture_output=True, timeout=ANSWER, check=False)
        except subprocess.TimeoutExpired:
            raise TimeoutError(
                f"Tesseract did not answer within {ANSWER} seconds. Try again when the computer is less busy."
            ) from None

    def data(self, languages: Sequence[str]) -> dict[str, str]:
        """The SHA-256 of the file each language is read with, "" for one that cannot be found. The version does
        not tell which data is installed, and the same program reads otherwise with other data."""
        folder = self._data_folder()
        names = filter(None, "+".join(languages).split("+"))
        return {
            name: _sha256(os.path.join(folder, f"{name}.traineddata")) if folder else "" for name in names
        }

    def _data_folder(self) -> str:
        """The folder the program reads its data from, or "" when nothing says so. It names it when it lists its
        languages, with TESSDATA_PREFIX taken into account as when it reads. Tesseract 4 does not name it: it
        is the one in TESSDATA_PREFIX, or else one that the program was built with."""
        listed = b""
        try:
            listed = self._ask("--list-langs").stdout
        except OSError as error:
            if not_now(error):
                raise
        named = _FOLDER.search(listed)
        return os.fsdecode(named[1]) if named else os.environ.get("TESSDATA_PREFIX", "")

    def read(self, image, languages: Sequence[str]) -> list[OcrLine]:
        if not shutil.which(self.binary):
            raise EngineUnavailable("The tesseract program is not installed.")
        command = [self.binary, "stdin", "stdout", "-l", "+".join(languages), "--psm", str(self.psm)]
        command += ["--dpi", str(int(image.info.get("dpi", (300, 300))[0]))]
        # What the settings file `tsv` of the program says. A folder with another set of the data may not have it.
        command += ["-c", "tessedit_create_tsv=1"]
        code, tsv, said = self._run(command, _encoded(image))
        if code:
            words = said.decode(errors="replace").strip()[:300]
            how = f"failed: {words}" if words else how_it_stopped(code, "it")
            kind = EngineKilled if was_killed(code) else RuntimeError
            raise kind(f"Tesseract {how}")
        return parse_tsv(tsv.decode("utf8", errors="replace"))

    def _run(self, command: Sequence[str], data: bytes) -> tuple[int, bytes, bytes]:
        """Its exit code, stdout and stderr: `subprocess.run`, but the program also ends when the run stops."""
        # subprocess cannot wait longer than 2,147,483 seconds, so more than that is as good as no limit.
        limit = self.timeout if self.timeout is not None and self.timeout < 2_000_000 else None
        pipes = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.PIPE)
        # Its own threads wait for each other more than they work: one gives the same text as fast, and leaves
        # the other processors to other pages.
        environment = {**os.environ, "OMP_THREAD_LIMIT": "1"}
        with subprocess.Popen(command, env=environment, **pipes) as program:
            first_to_go(program.pid)
            try:
                with ended_with_the_run(program):
                    out, err = program.communicate(data, timeout=limit)
            except BaseException as error:
                program.kill()
                if not isinstance(error, subprocess.TimeoutExpired):
                    raise
                if sys.platform == "win32":
                    program.communicate()  # ends the threads that read its pipes there
                raise EngineTimeout(f"it took longer than {self.timeout:g} seconds") from error
        return program.returncode, out, err
