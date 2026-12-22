"""OSCAR MCP testleri: sahte OpenFOAM kurulumu ve küçük ascii polyMesh."""
from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SERVER_DIR = HERE.parent
REPO = SERVER_DIR.parent.parent
for p in (str(SERVER_DIR), str(REPO / "bilesenler" / "mihad_corrected" / "GUI")):
    if p not in sys.path:
        sys.path.insert(0, p)

FAKE_APPS = ("simpleFoam", "pimpleFoam", "buoyantSimpleFoam", "rhoSimpleFoam", "potentialFoam", "checkMesh",
             "decomposePar", "reconstructPar", "renumberMesh", "transformPoints", "setFields", "foamToVTK",
             "blockMesh", "postProcess")

HEADER = ('FoamFile\n{{\n    version     2.0;\n    format      ascii;\n    class       {cls};\n'
          '    location    "constant/polyMesh";\n    object      {obj};\n}}\n\n')


def write_box_mesh(case: Path, n: int = 3) -> None:
    """n hücreli (x yönünde) kanal: inlet (x=0), outlet (x=n), walls."""
    pm = case / "constant" / "polyMesh"
    pm.mkdir(parents=True, exist_ok=True)
    pts = [(i, j, k) for i in range(n + 1) for j in (0, 1) for k in (0, 1)]
    idx = {p: q for q, p in enumerate(pts)}
    faces, owner, neigh = [], [], []
    for c in range(n - 1):
        i = c + 1
        faces.append([idx[(i, 0, 0)], idx[(i, 1, 0)], idx[(i, 1, 1)], idx[(i, 0, 1)]])
        owner.append(c)
        neigh.append(c + 1)
    inlet = [[idx[(0, 0, 0)], idx[(0, 0, 1)], idx[(0, 1, 1)], idx[(0, 1, 0)]]]
    outlet = [[idx[(n, 0, 0)], idx[(n, 1, 0)], idx[(n, 1, 1)], idx[(n, 0, 1)]]]
    walls, wown = [], []
    for c in range(n):
        a, b = c, c + 1
        walls += [[idx[(a, 0, 0)], idx[(b, 0, 0)], idx[(b, 0, 1)], idx[(a, 0, 1)]],
                  [idx[(a, 1, 0)], idx[(a, 1, 1)], idx[(b, 1, 1)], idx[(b, 1, 0)]],
                  [idx[(a, 0, 0)], idx[(a, 1, 0)], idx[(b, 1, 0)], idx[(b, 0, 0)]],
                  [idx[(a, 0, 1)], idx[(b, 0, 1)], idx[(b, 1, 1)], idx[(a, 1, 1)]]]
        wown += [c] * 4
    start_in = len(faces)
    faces += inlet + outlet + walls
    owner += [0, n - 1] + wown

    def lst(name, cls, items, fmt):
        head = HEADER.format(cls=cls, obj=name)
        if name == "owner":
            head = head.replace("    object", f'    note        "nPoints:{len(pts)}  nCells:{n}  nFaces:{len(faces)}  '
                                              f'nInternalFaces:{n - 1}";\n    object')
        body = head + f"{len(items)}\n(\n" + "\n".join(fmt(x) for x in items) + "\n)\n"
        (pm / name).write_text(body, encoding="utf-8")
    lst("points", "vectorField", pts, lambda p: f"({p[0]} {p[1]} {p[2]})")
    lst("faces", "faceList", faces, lambda f: f"4({' '.join(map(str, f))})")
    lst("owner", "labelList", owner, str)
    lst("neighbour", "labelList", neigh, str)
    b = HEADER.format(cls="polyBoundaryMesh", obj="boundary") + "3\n(\n"
    s = start_in
    for name, typ, cnt in (("inlet", "patch", 1), ("outlet", "patch", 1), ("walls", "wall", 4 * n)):
        b += f"    {name}\n    {{\n        type {typ};\n        nFaces {cnt};\n        startFace {s};\n    }}\n"
        s += cnt
    (pm / "boundary").write_text(b + ")\n", encoding="utf-8")


@pytest.fixture()
def fake_foam(tmp_path) -> Path:
    root = tmp_path / "OpenFOAM-v2106-fake"
    (root / "etc").mkdir(parents=True)
    (root / "etc" / "bashrc").write_text("export WM_PROJECT_VERSION=v2106\n", encoding="utf-8")
    plat = root / "platforms" / "linux64GccDPInt32Opt"
    (plat / "lib").mkdir(parents=True)
    (plat / "lib" / "libOpenFOAM.so").write_bytes(b"")
    (plat / "bin").mkdir()
    src = (HERE / "fake_foam.py").read_text(encoding="utf-8")
    src = src.replace("#!/usr/bin/env python3", f"#!{sys.executable}", 1)
    for app in FAKE_APPS:
        p = plat / "bin" / app
        p.write_text(src, encoding="utf-8")
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return root


@pytest.fixture()
def cfg(tmp_path, fake_foam, monkeypatch):
    from oscar_mcp import foam
    from oscar_mcp.config import load_config
    foam._inst_cache.clear()
    work = tmp_path / "work"
    state = tmp_path / "state"
    c = load_config(["--repo", str(REPO), "--foam-root", str(fake_foam), "--work-dir", str(work),
                     "--state-dir", str(state)], env={})
    c.ensure_dirs()
    yield c
    foam._inst_cache.clear()
