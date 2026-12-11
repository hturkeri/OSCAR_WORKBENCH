"""Gerçek polymesher_gui.MainWindow (PyQt5 + vtk, offscreen) ile benimseme denetimi — test_edit_adopt alt süreçte
çalıştırır (PySide6 ile aynı süreçte iki Qt bağlaması olmasın). Kullanım: python pmgui_gercek_benimseme.py <dizin> <kip>
kip: valid | invalid | stale. Sonuç: son satırda JSON."""
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_API"] = "pyqt5"
REPO = Path(__file__).resolve().parents[1]
PM = REPO / "bilesenler" / "polymesher"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(PM))

BACKEND = r'''#!PY
# surfaceLoad surfaceSave destekli sahte MiHAD Mesher arka ucu
import json, sys, os, pathlib, re, hashlib
a = sys.argv[1:]
HDR = ('FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       %s;\n'
       '    note        "nPoints:8  nCells:1  nFaces:6  nInternalFaces:0";\n    location    "constant/polyMesh";\n'
       '    object      %s;\n}\n\n')
PTS = [(0,0,0),(1,0,0),(1,1,0),(0,1,0),(0,0,1),(1,0,1),(1,1,1),(0,1,1)]
QUADS = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(2,3,7,6),(1,2,6,5),(0,4,7,3)]
if a and a[0] == "--tessellate":
    tris, face = [], []
    for i, q in enumerate(QUADS):
        tris += [(q[0],q[1],q[2]),(q[0],q[2],q[3])]; face += [i+1, i+1]
    with open(a[2], "w") as f:
        f.write("# vtk DataFile Version 3.0\ncad\nASCII\nDATASET POLYDATA\n")
        f.write("POINTS 8 float\n" + "\n".join("%g %g %g" % p for p in PTS) + "\n")
        f.write("POLYGONS %d %d\n" % (len(tris), 4 * len(tris)) + "\n".join("3 %d %d %d" % t for t in tris) + "\n")
        f.write("CELL_DATA %d\nSCALARS face int 1\nLOOKUP_TABLE default\n" % len(tris) + "\n".join(map(str, face)) + "\n")
    print("BBOX 0 0 0 1 1 1"); print("VOLUME 1 1.0")
    for i, n in enumerate(["Inlet", "Outlet", "Wall", "Wall", "Wall", "Wall"]):
        print("FACE %d Plane 1.0 0.5 0.5 0.5 %s" % (i + 1, n)); print("FACEVOL %d 1" % (i + 1))
    print("RESULT: geometry imported, 6 faces, 1 solids")
    sys.exit(0)
if a and a[0] == "--list":
    sys.exit(0)
cfg = pathlib.Path(a[0]).read_text()
out = re.search(r"^output openfoam (\S+)", cfg, re.M).group(1)
geo = re.search(r"^geometry (\S+)", cfg, re.M).group(1)
d = pathlib.Path(out) / "constant" / "polyMesh"; d.mkdir(parents=True, exist_ok=True)
(d / "points").write_text(HDR % ("vectorField", "points") + "8\n(\n" + "\n".join("(%g %g %g)" % p for p in PTS) + "\n)\n")
(d / "faces").write_text(HDR % ("faceList", "faces") + "6\n(\n" + "\n".join("4(%d %d %d %d)" % q for q in QUADS) + "\n)\n")
(d / "owner").write_text(HDR % ("labelList", "owner") + "6\n(\n0\n0\n0\n0\n0\n0\n)\n")
(d / "neighbour").write_text(HDR % ("labelList", "neighbour") + "0\n(\n)\n")
(d / "boundary").write_text(HDR % ("polyBoundaryMesh", "boundary")
                           + "1\n(\n    walls\n    {\n        type wall;\n        nFaces 6;\n        startFace 0;\n    }\n)\n")
valid = os.environ.get("SAHTE_KIP", "valid") != "invalid"
sha = hashlib.sha256(open(geo, "rb").read()).hexdigest()
(pathlib.Path(out) / "polyMesher_kayit.json").write_text(json.dumps({"sema": "polyMesher.kayit/1", "girdi": {
    "geometri": geo, "sha256": sha}, "sonuc": "tamam" if valid else "basarisiz:CHECK"}))
print("[7] final mesh"); print("points 8 faces 6 (internal 0) cells 1"); print("wrote OpenFOAM mesh " + out)
print("RESULT: mesh valid, all quality limits met" if valid else "RESULT: MESH INVALID (1.0s)")
sys.exit(0 if valid else 1)
'''


def main(root: Path, mode: str) -> dict:
    from workbench.core.registry import CellType
    from workbench.engines import base
    from workbench.engines import mesh_polymesher as mp
    os.environ["SAHTE_KIP"] = mode
    shutil.rmtree(root, ignore_errors=True)
    up = root / "up"
    up.mkdir(parents=True)
    (up / "geometry.step").write_text("ISO-10303-21;\nDATA;\n/* kutu */\nENDSEC;\nEND-ISO-10303-21;\n")
    mesher = root / "mesherdir"
    mesher.mkdir()
    os.symlink(PM / "pmgui", mesher / "pmgui")
    (mesher / "polymesher_gui.py").write_text("# yer tutucu: arayüz bu süreçte açılır\n")
    be = mesher / "polyMesher"
    be.write_text(BACKEND.replace("#!PY", "#!" + sys.executable))
    be.chmod(0o755)
    geo = SimpleNamespace(uid="A1", type=CellType.GEOMETRY, state="uptodate", outputs={"step": str(up / "geometry.step")})
    cell = SimpleNamespace(uid="A2", type=CellType.MESH, state="update", settings={}, outputs={})
    ctx = base.EngineContext(project=None, cell=cell, workdir=root / "mesh", inputs=[geo], params={}, log=lambda s: None,
                             cancel=threading.Event(),
                             settings=SimpleNamespace(mesher_dir=str(mesher), mesher_python=sys.executable))
    eng = mp.PolyMesherEngine()
    mp.launch_gui = lambda *a, **k: None          # arayüz bu süreçte açılır
    from PyQt5 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    import polymesher_gui as g

    def pump(cond, t=30.0):
        t0 = time.time()
        while not cond() and time.time() - t0 < t:
            app.processEvents()
            time.sleep(0.02)
        for _ in range(10):
            app.processEvents()

    def session(action):
        eng.edit(ctx)
        win = g.MainWindow()
        win._error = lambda *a, **k: None
        win.backend = str(be)
        win.load_project(str(eng.project_path(ctx)))
        pump(lambda: win.proc is None and bool(win.faces))
        loaded = list(win.status)
        action(win)
        pump(lambda: win.proc is None)
        if mode == "stale" and action is not none:
            sp = [w for w in win.findChildren(QtWidgets.QDoubleSpinBox) if w in win._len_spins][1]
            sp.setValue(sp.value() * 0.5 + 0.01)
            pump(lambda: True, 0.2)
        win._save_project()
        new = eng.collect_edit(ctx)
        out = eng.edit_outcome(ctx, new)
        win.close()
        return loaded, new, out

    def none(win):
        return None

    res = {}
    _l, new, out = session(lambda w: w.generate_volume())
    res["first"] = {"adopt": bool(out and out.adopt), "message": out.message if out else None}
    if out and out.adopt:
        cell.settings.update({k: v for k, v in new.items() if k != "param_values"})
        cell.outputs, cell.state = dict(out.outputs, edit_result_key=out.key), "uptodate"
        loaded, new2, out2 = session(none)
        res["reopen"] = {"gui_volume_status": loaded[6], "changed": bool(new2 and eng.edit_settings_changed(ctx, new2)),
                         "adopt": bool(out2 and out2.adopt), "same_key": bool(out2 and out2.key == out.key)}
    return res


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1]), sys.argv[2])))
