"""Read-only checks of v2106 spray checkpoint headers, types and end markers."""
from __future__ import annotations

import gzip
import math
import re
import zlib
from pathlib import Path
from typing import NamedTuple


class StopTarget(NamedTuple):
    case: Path
    time_name: str
    ranks: int


def _valid_time(label: str) -> bool:
    return (len(label) <= 64
            and re.fullmatch(r"[+-]?(?:[0-9]*\.)?[0-9]+(?:[eE][+-]?[0-9]+)?", label) is not None
            and math.isfinite(float(label)))


def memory_target(pause_file: Path, words: list[str]) -> StopTarget | None:
    """Retain the exact printed directory name, including scientific notation."""
    if len(words) != 4 or words[:2] != ["OSCAR_MEMORY_PAUSED", pause_file.name]:
        return None
    label, count = words[2:]
    if (not _valid_time(label) or not re.fullmatch(r"[1-9][0-9]{0,3}", count)
            or int(count) > 1024):
        return None
    return StopTarget(pause_file.parent, label, int(count))


def _check_file(path: Path, label: str) -> None:
    compressed = path.with_name(path.name + ".gz")
    if path.exists() and compressed.exists():
        raise ValueError("ambiguous plain and compressed copies")
    source = compressed if compressed.exists() else path
    if not source.is_file() or source.resolve() != source:
        raise ValueError("missing or redirected file")
    # Avoid decoding binary payloads or loading entire result fields on the UI thread.
    opener = gzip.open if source == compressed else open
    with opener(source, "rb") as stream:
        prefix = stream.read(8192).decode("latin1")
        if source == compressed:
            # Read through the gzip trailer to verify the stream's CRC and length.
            tail = prefix[-512:].encode("latin1")
            while chunk := stream.read(256 * 1024):
                tail = (tail + chunk[-512:])[-512:]
        else:
            stream.seek(max(0, source.stat().st_size - 512))
            tail = stream.read(512)
    if not re.search(rb"//\s*\*{10,}\s*//\s*\Z", tail):
        raise ValueError("incomplete OpenFOAM file, missing end marker")
    header = re.search(r"\bFoamFile\s*\{([^{}]*)\}", prefix)
    if not header:
        raise ValueError("missing FoamFile header")
    time_dict = path.name == "time"
    kind = "dictionary" if time_dict else ("volVectorField" if path.name == "U" else "volScalarField")
    location = label + ("/uniform" if time_dict else "")
    if not re.search(r"\bformat\s+(?:ascii|binary)\s*;", header[1]):
        raise ValueError("unknown field format")
    for key, value in (("object", path.name), ("class", kind), ("location", location)):
        if not re.search(rf'\b{key}\s+"?{re.escape(value)}"?\s*;', header[1]):
            raise ValueError(f"incorrect {key}, expected {value}")
    body = prefix[header.end():]
    if time_dict:
        if not re.search(rf'\bname\s+"?{re.escape(label)}"?\s*;', body):
            raise ValueError("time name does not match the pause")
    else:
        number = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
        vector = path.name == "U"
        literal = r"\(\s*" + r"\s+".join([number] * 3) + r"\s*\)" if vector else number
        element = "vector" if vector else "scalar"
        pattern = (rf"\binternalField\s+(?:uniform\s+{literal}\s*;|"
                   rf"nonuniform\s+List<{element}>\s+[1-9][0-9]*(?=[\s({{]))")
        if not re.search(pattern, body):
            raise ValueError(f"missing or invalid {element} internal field")


def check_stop(target: StopTarget | None) -> None:
    """Raise on the first missing or invalid required file, never use latestTime."""
    if target is None or not _valid_time(target.time_name) or not 1 <= target.ranks <= 1024:
        raise ValueError("missing or invalid OSCAR_MEMORY_PAUSED time or rank count")
    case = target.case.resolve()
    for rank in range(target.ranks):
        part = case if target.ranks == 1 else case / f"processor{rank}"
        for name in ("uniform/time", "ha", "U", "p", "T", "rho", "Zmean", "Zvar", "C"):
            path = part / target.time_name / name
            try:
                _check_file(path, target.time_name)
            except (OSError, EOFError, RuntimeError, ValueError, zlib.error) as exc:
                raise ValueError(f"rank {rank}, {path.relative_to(case).as_posix()}: {exc}") from exc


def check_before_close(parent, target: StopTarget | None) -> None:
    """Keep slow rank scans and compressed reads off the Qt event thread."""
    from PySide6.QtCore import QEventLoop, QThread, Qt
    from PySide6.QtWidgets import QProgressDialog

    class Reader(QThread):
        error = None

        def run(self):
            try:
                check_stop(target)
            except Exception as exc:
                self.error = str(exc)

    reader = Reader()
    loop = QEventLoop()
    reader.finished.connect(loop.quit, Qt.QueuedConnection)
    reader.start()
    if not reader.wait(75):
        dialog = QProgressDialog("Checking solver checkpoint...", None, 0, 0, parent)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setCancelButton(None)
        dialog.show()
        loop.exec()
        reader.wait()
        dialog.close()
        dialog.deleteLater()
    if reader.error is not None:
        raise ValueError(reader.error)
