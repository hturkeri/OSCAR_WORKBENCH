#!/usr/bin/env python3
"""Testler için sahte polyMesher (PM_MCP_POLYMESHER_PREFIX='["<python>", "<bu dosya>"]').

Kipler:
  fake_polymesher.py case.cfg
      FAKE_PM_LOG (varsayılan: bilesenler/polymesher/tests/data/run_log/kutu_varsayilan.log) satır satır stdout'a
      basılır, her satırdan sonra FAKE_PM_DELAY s (varsayılan 0) beklenir. Sonra FAKE_PM_SLEEP s (varsayılan 0)
      daha beklenir. cfg'de `output openfoam X` varsa blok_3x2x2 polyMesh'i X/constant/polyMesh'e kopyalanır ve
      X/polyMesher_kayit.json yazılır (yoksa foamCase/polyMesher_kayit.json); `output fluent Y` -> küçük Y;
      `surfaceOnly Z` -> küçük Z. Çıkış kodu FAKE_PM_RC (varsayılan 0).
  fake_polymesher.py --tessellate geometry.step out.vtk [face_identities.txt]
      BBOX / VOLUME / FACE / FACEVOL (ve kimlik dosyası verilirse MATCH) satırları basar, küçük bir out.vtk yazar.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
MESHER = REPO / "bilesenler" / "polymesher"
DEFAULT_LOG = MESHER / "tests" / "data" / "run_log" / "kutu_varsayilan.log"
BLOK = MESHER / "tests" / "data" / "openfoam1912_binary" / "blok_3x2x2"

TESS_LINES = [
    "BBOX 0 0 0 3 2 2",
    "VOLUME 1 12",
    "FACE 1 Plane 4 0 1 1 inlet",
    "FACE 2 Plane 4 3 1 1 outlet",
    "FACE 3 Plane 6 1.5 0 1 wall_bottom",
    "FACE 4 Plane 6 1.5 2 1 wall_top",
    "FACE 5 Plane 6 1.5 1 0 wall_side",
    "FACE 6 Plane 6 1.5 1 2 wall_side",
    "FACEVOL 1 1", "FACEVOL 2 1", "FACEVOL 3 1", "FACEVOL 4 1", "FACEVOL 5 1", "FACEVOL 6 1",
]
VTK_TEXT = """# vtk DataFile Version 3.0
fake cad
ASCII
DATASET POLYDATA
POINTS 3 float
0 0 0 1 0 0 0 1 0
POLYGONS 1 4
3 0 1 2
CELL_DATA 1
SCALARS faceId int 1
LOOKUP_TABLE default
1
"""


def out(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def tessellate(args: list[str]) -> int:
    if len(args) < 2:
        out("error: --tessellate needs <step> <out.vtk>")
        return 2
    step, vtk = Path(args[0]), Path(args[1])
    if not step.is_file():
        out(f"error: cannot read {step}")
        return 1
    delay = _f("FAKE_PM_DELAY", 0.0)
    for ln in TESS_LINES:
        out(ln)
        if delay:
            time.sleep(delay)
    if len(args) >= 3:
        out("MATCH 1 inlet_face")
        out("MATCH 2 outlet_face")
    vtk.parent.mkdir(parents=True, exist_ok=True)
    vtk.write_text(VTK_TEXT, encoding="utf-8")
    time.sleep(_f("FAKE_PM_SLEEP", 0.0))
    return int(os.environ.get("FAKE_PM_RC", "0") or 0)


def parse_cfg(path: Path) -> dict:
    keys: dict[str, list[str]] = {}
    outputs: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = raw.split("#", 1)[0].strip()
        if not s:
            continue
        p = s.split()
        if p[0] == "output" and len(p) >= 3:
            outputs[p[1]] = p[2]
        else:
            keys[p[0]] = p[1:]
    return {"keys": keys, "outputs": outputs}


def mesh(cfg_path: Path) -> int:
    if not cfg_path.is_file():
        out(f"error: cannot open config {cfg_path}")
        return 1
    text = cfg_path.read_text(encoding="utf-8", errors="replace")
    cfg = parse_cfg(cfg_path)
    out(f"[FAKE] polyMesher sahte: cfg={cfg_path.name}")
    for k in ("PM_DIAG", "PM_JT_DIAG"):
        if os.environ.get(k):
            out(f"[FAKE] env {k}={os.environ[k]}")
    log = Path(os.environ.get("FAKE_PM_LOG") or DEFAULT_LOG)
    delay = _f("FAKE_PM_DELAY", 0.0)
    with open(log, "rb") as fh:
        for raw in fh:
            sys.stdout.buffer.write(raw if raw.endswith(b"\n") else raw + b"\n")
            sys.stdout.flush()
            if delay:
                time.sleep(delay)
    time.sleep(_f("FAKE_PM_SLEEP", 0.0))
    rc = int(os.environ.get("FAKE_PM_RC", "0") or 0)

    foam = cfg["outputs"].get("openfoam")
    if "surfaceOnly" in cfg["keys"] and cfg["keys"]["surfaceOnly"]:
        Path(cfg["keys"]["surfaceOnly"][0]).write_text(VTK_TEXT, encoding="utf-8")
    if foam:
        dst = Path(foam) / "constant" / "polyMesh"
        if dst.exists():
            shutil.rmtree(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(BLOK, dst)
    rec_dir = Path(foam) if foam else Path("foamCase")
    rec_dir.mkdir(parents=True, exist_ok=True)
    geo = (cfg["keys"].get("geometry") or [""])[0]
    geo_sha = ""
    if geo and Path(geo).is_file():
        geo_sha = hashlib.sha256(Path(geo).read_bytes()).hexdigest()
    record = {
        "sema": "polyMesher.kayit/1",
        "girdi": {"geometri": geo, "sha256": geo_sha},
        "cfg": {"yol": str(cfg_path), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "metin": text},
        "birim": {"cad": "mm", "olcek": 0.001},
        "asamalar": [{"ad": "SURFACE", "sure_s": 0.1, "durum": "tamam", "not": ""},
                     {"ad": "WRITE", "sure_s": 0.01, "durum": "tamam", "not": ""}],
        "sonuc": "tamam" if rc == 0 else "hata",
    }
    (rec_dir / "polyMesher_kayit.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    fluent = cfg["outputs"].get("fluent")
    if fluent:
        Path(fluent).parent.mkdir(parents=True, exist_ok=True)
        Path(fluent).write_text("(0 \"fake fluent mesh\")\n", encoding="utf-8")
    return rc


def main(argv: list[str]) -> int:
    if not argv:
        out("usage: polyMesher case.cfg | --tessellate step out.vtk [ident]")
        return 2
    if argv[0] == "--tessellate":
        return tessellate(argv[1:])
    return mesh(Path(argv[0]))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
