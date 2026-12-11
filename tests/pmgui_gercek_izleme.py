"""Gerçek polymesher_gui.MainWindow (PyQt5 + vtk, offscreen) ile ayrık koşu / canlı izleme denetimi
(CANLI_IZLEME_PLAN §4, §9 B6). bilesenler/polymesher/tests/test_job_watch.py alt süreçte çalıştırır; vtk yoksa atlanır.
Kullanım: python -I pmgui_gercek_izleme.py <dizin>. Başarıda son satır "TAMAM"; hata AssertionError ile çıkar."""
import json
import os
import sys
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_API"] = "pyqt5"
os.environ.pop("DETJOB_WATCH", None)
REPO = Path(__file__).resolve().parents[1]
PM = REPO / "bilesenler" / "polymesher"
sys.path.insert(0, str(PM))

BACKEND = r'''#!PY
# sahte polyMesher arka ucu (surfaceLoad surfaceSave destekli): --tessellate ve cfg koşusu; SAHTE_GECIKME aşama başına bekleme
import os, re, sys, time, pathlib
a = sys.argv[1:]
HDR = ('FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       %s;\n'
       '    note        "nPoints:8  nCells:1  nFaces:6  nInternalFaces:0";\n    location    "constant/polyMesh";\n'
       '    object      %s;\n}\n\n')
PTS = [(0,0,0),(1,0,0),(1,1,0),(0,1,0),(0,0,1),(1,0,1),(1,1,1),(0,1,1)]
QUADS = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(2,3,7,6),(1,2,6,5),(0,4,7,3)]
def say(s):
    sys.stdout.write(s + "\n"); sys.stdout.flush()
if a and a[0] == "--tessellate":
    tris, face = [], []
    for i, q in enumerate(QUADS):
        tris += [(q[0],q[1],q[2]),(q[0],q[2],q[3])]; face += [i+1, i+1]
    with open(a[2], "w") as f:
        f.write("# vtk DataFile Version 3.0\ncad\nASCII\nDATASET POLYDATA\n")
        f.write("POINTS 8 float\n" + "\n".join("%g %g %g" % p for p in PTS) + "\n")
        f.write("POLYGONS %d %d\n" % (len(tris), 4 * len(tris)) + "\n".join("3 %d %d %d" % t for t in tris) + "\n")
        f.write("CELL_DATA %d\nSCALARS face int 1\nLOOKUP_TABLE default\n" % len(tris) + "\n".join(map(str, face)) + "\n")
    say("BBOX 0 0 0 1 1 1"); say("VOLUME 1 1.0")
    for i, n in enumerate(["Inlet", "Outlet", "Wall", "Wall", "Wall", "Wall"]):
        say("FACE %d Plane 1.0 0.5 0.5 0.5 %s" % (i + 1, n)); say("FACEVOL %d 1" % (i + 1))
    say("RESULT: geometry imported, 6 faces, 1 solids")
    sys.exit(0)
cfg = pathlib.Path(a[0]).read_text()
out = re.search(r"^output openfoam (\S+)", cfg, re.M).group(1)
gec = float(os.environ.get("SAHTE_GECIKME", "0.05"))
for i in range(1, 7):
    say("[%d] asama %d" % (i, i)); time.sleep(gec)
d = pathlib.Path(out) / "constant" / "polyMesh"; d.mkdir(parents=True, exist_ok=True)
(d / "points").write_text(HDR % ("vectorField", "points") + "8\n(\n" + "\n".join("(%g %g %g)" % p for p in PTS) + "\n)\n")
(d / "faces").write_text(HDR % ("faceList", "faces") + "6\n(\n" + "\n".join("4(%d %d %d %d)" % q for q in QUADS) + "\n)\n")
(d / "owner").write_text(HDR % ("labelList", "owner") + "6\n(\n0\n0\n0\n0\n0\n0\n)\n")
(d / "neighbour").write_text(HDR % ("labelList", "neighbour") + "0\n(\n)\n")
(d / "boundary").write_text(HDR % ("polyBoundaryMesh", "boundary")
                           + "1\n(\n    walls\n    {\n        type wall;\n        nFaces 6;\n        startFace 0;\n    }\n)\n")
say("[7] final mesh"); say("points 8 faces 6 (internal 0) cells 1"); say("wrote OpenFOAM mesh " + out)
say("RESULT: mesh valid, all quality limits met")
'''


def main(root: Path) -> None:
    from PyQt5 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    import polymesher_gui as g
    from pmgui import detjob, job_watch

    root.mkdir(parents=True, exist_ok=True)
    be = root / "polyMesher"
    be.write_text(BACKEND.replace("#!PY", "#!" + sys.executable))
    be.chmod(0o755)
    geo = root / "kutu.step"
    geo.write_text("ISO-10303-21;\nDATA;\n/* kutu */\nENDSEC;\nEND-ISO-10303-21;\n")
    proj = root / "proje.json"
    errors = []

    def pump(cond, t=30.0):
        t0 = time.time()
        while not cond() and time.time() - t0 < t:
            app.processEvents()
            time.sleep(0.02)
        for _ in range(5):
            app.processEvents()
        return cond()

    def new_win():
        w = g.MainWindow()
        w._error = lambda text, *a, **k: errors.append(text)
        w.backend = str(be)
        w._close_without_asking = True
        return w

    def opened():
        w = new_win()
        w.load_project(str(proj))
        assert pump(lambda: bool(w.faces) and (w.proc is None or w._job.get("job_id"))), "içe aktarma bitmedi"
        return w

    # 1) kendi işi: başlat -> kapat (iş sürer) -> yeniden aç -> geçmiş + canlı -> on_done bir kez
    w = new_win()
    w.ed_geom.setText(str(geo))
    w.import_geometry()
    assert pump(lambda: w.proc is None and bool(w.faces)), errors
    wd = Path(w.workdir())
    w.project_file = str(proj)
    w._save_project()
    os.environ["SAHTE_GECIKME"] = "0.5"
    w.generate_volume()
    assert isinstance(w.proc, job_watch.DetachedProc), (w.proc, errors)
    assert pump(lambda: "[2]" in w._out, 20), w._out
    job_id = w._job["job_id"]
    w.close()
    job = detjob.find_active(str(wd))
    assert job is not None and job.job_id == job_id and job.active(), job
    assert (wd / ".pm_stage" / "mesh.cfg").is_file()
    w2 = opened()  # the import uses a side stage: the running job's stage stays
    assert pump(lambda: w2._job is not None and w2._job.get("job_id") == job_id, 10), "kendi işine bağlanılmadı"
    assert w2._watch_info["own"] and w2.watch_strip.isHidden()
    assert w2.busy()
    assert pump(lambda: w2.proc is None, 30), "iş bitmedi"
    assert w2.status[g.T_VOLUME] == "done", (w2.status, errors)
    assert w2.mesh is not None
    assert w2._out.count("[1] asama 1") == 1 and "RESULT: mesh valid" in w2._out, w2._out
    assert detjob.get(job.job_dir).collected
    assert not (wd / ".pm_stage").exists() and not (wd / ".pm_stage_import").exists()
    assert (wd / w2.state["volume"]["foamCase"] / "constant" / "polyMesh" / "faces").is_file()
    w2._save_project()
    w2.close()

    # 2) program kapalıyken biten kendi işi: açılışta on_done bir kez; ayar değişmişse "güncel değil"
    w = opened()
    assert pump(lambda: w.proc is None, 5) and w._job is None, "toplanmış iş yeniden alındı"
    os.environ["SAHTE_GECIKME"] = "0.02"
    w.generate_volume()
    job = detjob.get(w.proc.job.job_dir)
    w.close()
    assert detjob.wait(job, timeout=30).state == "done"
    data = json.loads(proj.read_text())
    data["sizing"]["growth"] = round(float(data["sizing"]["growth"]) + 0.05, 6)  # settings differ from the job's
    proj.write_text(json.dumps(data, indent=2))
    w = opened()
    assert pump(lambda: detjob.get(job.job_dir).collected and w.proc is None, 15), "kapalıyken biten iş alınmadı"
    assert w._fingerprint("volume") != job.meta["fingerprint"]
    assert w.status[g.T_VOLUME] == "stale", (w.status, errors)
    assert w._results["volume"]["fingerprint"] == job.meta["fingerprint"]
    w.close()
    w = opened()
    pump(lambda: False, 2.0)
    assert w._watch_info is None, w._watch_info  # collected: not taken over again
    w.close()

    # 3) dış iş (MCP): salt izleme; bitince ağ yalnız gösterilir, durumlar değişmez
    ext = root / "dis"
    ext.mkdir()
    (ext / "mesh.cfg").write_text("output openfoam foamCase\n")
    os.environ["SAHTE_GECIKME"] = "0.3"
    xjob = detjob.start_chain(str(ext), job_watch.build_steps(str(be), ["mesh.cfg"], str(ext), str(ext / "log.txt")),
                              tool="polymesher", title="MCP ağ işi", owner={"app": "polymesher_mcp"})
    os.environ["DETJOB_WATCH"] = xjob.job_dir
    w = new_win()
    assert pump(lambda: w._job is not None, 10), "dış işe bağlanılmadı"
    assert not w._watch_info["own"] and w.busy()
    assert not w.watch_strip.isHidden() and w.lbl_watch.text().startswith("İzleniyor"), w.lbl_watch.text()
    before = list(w.status)
    assert pump(lambda: w.proc is None, 30)
    assert w.mesh is not None and w.status == before, w.status
    assert w.watch_strip.isHidden()
    assert not detjob.get(xjob.job_dir).collected
    w.close()

    # 4) "İzlemeyi bırak": iş sürer, iptal isteği yazılmaz; onaylı durdurma -> cancel(force=True)
    os.environ["SAHTE_GECIKME"] = "2"
    xjob = detjob.start_chain(str(ext), job_watch.build_steps(str(be), ["mesh.cfg"], str(ext), str(ext / "log.txt")),
                              tool="polymesher", title="MCP ağ işi 2", owner={"app": "polymesher_mcp"})
    os.environ["DETJOB_WATCH"] = xjob.job_dir
    w = new_win()
    assert pump(lambda: w._job is not None, 10)
    w._release_watch()
    assert w.proc is None and w._watch_info is None and w.watch_strip.isHidden()
    assert detjob.get(xjob.job_dir).active() and not (Path(xjob.job_dir) / "cancel.request").exists()
    w.close()
    w = new_win()
    w._job_scanner._seen.clear()
    assert pump(lambda: w._job is not None, 10)
    w._confirm_stop_watched = lambda: False
    w.cancel_job()
    assert not (Path(xjob.job_dir) / "cancel.request").exists()
    w._confirm_stop_watched = lambda: True
    w.cancel_job()
    assert detjob.read_json(Path(xjob.job_dir) / "cancel.request")["force"] is True
    assert pump(lambda: w.proc is None, 20)
    assert detjob.get(xjob.job_dir).state == "cancelled"
    w.close()
    os.environ.pop("DETJOB_WATCH", None)
    print("TAMAM")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
