"""Çok bölgeli (CHT) ağ, gerçek polyMesher ile: çıktı düzeni, ortak duvarın bire bir oluşu, hatalar ve bölge paneli.

PM_BIN: OCCT'li polyMesher ikilisi (yoksa testler atlanır). Pencere testi ayrıca DISPLAY ister (3B görünüm).
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pmyerel import denetim, polymesh  # noqa: E402

PM = os.environ.get("PM_BIN") or ""
DATA = ROOT / "tests/data/cht"
pytestmark = pytest.mark.skipif(not os.path.isfile(PM), reason="PM_BIN (polyMesher) gerekir")

HEAD = "scale 0.001\nmesher mimesh\noutput openfoam vaka\n"
PIPE = HEAD + """geometry boru.step
minSize 0.4
maxSize 1
region gaz fluid volumes 1
region metal solid volumes 2 thicknessCells 2
layers n 3 growth 1.2 transition 0.272 patches gaz_to_metal
"""
THREE = HEAD + """geometry uc_kati.step
minSize 0.4
maxSize 1.2
region gaz fluid volumes 1
region m1 solid volumes 2
region m2 solid volumes 3
layers n 3 growth 1.2 transition 0.272 patches gaz_to_m1 gaz_to_m2
"""
# delikli gömlek: bir delik gömleğin dikişinde, kenarları Boolean sonrası karışık sırada gelir
HOLED = PIPE.replace("boru.step", "delikli_gomlek.step").replace("maxSize 1\n", "maxSize 1.2\n")


def run(folder, cfg, code=0):
    for step in DATA.glob("*.step"):
        shutil.copy(step, folder)
    (folder / "case.cfg").write_text(cfg, encoding="utf-8")
    out = subprocess.run([PM, "case.cfg"], cwd=folder, capture_output=True, text=True, errors="replace")
    assert out.returncode == code, (out.stdout + out.stderr)[-3000:]
    return out.stdout + out.stderr


def wall(case, region, patch):
    """Yamanın yüz köşe kümeleri ve toplam alan vektörü."""
    mesh = polymesh.oku(case / "constant" / region / "polyMesh")
    p = mesh.yama(patch)
    assert p.tip == "mappedWall"
    area, _, _ = denetim.yuz_geometrisi(mesh)
    faces = {frozenset(map(tuple, np.round(mesh.noktalar[mesh.yuz_nokta[a:b]], 12)))
             for a, b in zip(mesh.yuz_bas[p.bas:p.bas + p.n], mesh.yuz_bas[p.bas + 1:p.bas + p.n + 1])}
    return faces, area[p.bas:p.bas + p.n].sum(0), p


@pytest.mark.parametrize("cfg, solids", [(PIPE, ["metal"]), (THREE, ["m1", "m2"]), (HOLED, ["metal"])],
                         ids=["boru", "uc_kati", "delikli_gomlek"])
def test_shared_wall_is_the_same_on_both_sides(tmp_path, cfg, solids):
    log = run(tmp_path, cfg)
    assert "RESULT: mesh valid" in log
    case = tmp_path / "vaka"
    summary = json.loads((case / "constant/cht_ag.json").read_text(encoding="utf-8"))
    assert summary["conformal"] and [r["name"] for r in summary["regions"]] == ["gaz"] + solids
    for solid in solids:
        a, sa, pa = wall(case, "gaz", "gaz_to_" + solid)
        b, sb, pb = wall(case, solid, solid + "_to_gaz")
        assert a == b and len(a) == pa.n == pb.n
        np.testing.assert_allclose(sa, -sb, atol=1e-15)
        assert pa.ek["sampleRegion"] == solid and pb.ek["samplePatch"] == "gaz_to_" + solid
    across = summary["solidThickness"]
    assert {(a["region"], a["neighbourRegion"]) for a in across} >= {(solid, "gaz") for solid in solids}
    assert {a["region"] for a in across} == set(solids) and log.count(": ortanca kalinlik ") == len(across)
    text = (case / "constant/regionProperties").read_text()
    assert "(gaz)" in text and "(%s)" % " ".join(solids) in text
    assert not (case / "constant/polyMesh").exists()


def cells_across_pipe(case):
    """Boru metalinde (eksen boyunca düz boru) ortak duvar yüzlerinden dışarı yarıçap yönünde geçilen hücreler, bağımsız yol:
    ışın üstünde sık noktalar, her nokta düzlem denetimiyle hücresine atanır."""
    mesh = polymesh.oku(case / "constant/metal/polyMesh")
    area, centre, _ = denetim.yuz_geometrisi(mesh)
    own, nei = np.asarray(mesh.sahip), np.asarray(mesh.komsu)
    faces = [[] for _ in range(own.max() + 1)]
    for f, c in enumerate(own):
        faces[c].append((f, 1))
    for f, c in enumerate(nei):
        faces[c].append((f, -1))
    wall_patch = mesh.yama("metal_to_gaz")
    counts, weights = [], []
    for f0 in range(wall_patch.bas, wall_patch.bas + wall_patch.n, max(1, wall_patch.n // 60)):
        d = -area[f0] / np.linalg.norm(area[f0])
        cell, seen = own[f0], [own[f0]]
        for t in np.linspace(0, 20e-3, 8001)[1:]:
            x = centre[f0] + t * d
            out = [(np.dot(s * area[f], x - centre[f]) / np.linalg.norm(area[f]), f) for f, s in faces[cell]]
            far, f = max(out)
            if far > 1e-12:
                if f >= len(nei):
                    break
                cell = nei[f] if own[f] == cell else own[f]
                seen.append(cell)
        counts.append(len(seen))
        weights.append(np.linalg.norm(area[f0]))
    return np.array(counts), np.array(weights)


def test_cells_across_the_metal_are_measured(tmp_path):
    log = run(tmp_path, PIPE.replace("thicknessCells 2", "thicknessCells 3"))
    (a,) = json.loads((tmp_path / "vaka/constant/cht_ag.json").read_text(encoding="utf-8"))["solidThickness"]
    assert a["region"] == "metal" and a["patch"] == "metal_to_gaz" and a["cellsWanted"] == 3
    assert a["measuredShare"] > 0.95 and a["cellsP10"] <= a["cellsMedian"]
    counts, weights = cells_across_pipe(tmp_path / "vaka")
    assert abs(np.median(counts) - a["cellsMedian"]) <= 1
    assert abs(weights[counts >= 3].sum() / weights.sum() - a["reachedShare"]) < 0.15
    assert ("UYARI: bolge metal, duvar" in log) == (a["reachedShare"] < 0.9)


def test_warning_when_the_metal_gets_too_few_cells(tmp_path):
    log = run(tmp_path, PIPE.replace("thicknessCells 2", "thicknessCells 30"))
    (a,) = json.loads((tmp_path / "vaka/constant/cht_ag.json").read_text(encoding="utf-8"))["solidThickness"]
    assert a["reachedShare"] < 0.9 and "UYARI: bolge metal, duvar metal_to_gaz: thicknessCells 30" in log


def test_region_check_lists_walls_without_mesh(tmp_path):
    log = run(tmp_path, THREE + "regionCheck on\n")
    walls = [row.split() for row in log.splitlines() if row.startswith("CHTWALL")]
    assert sorted((w[1], w[3]) for w in walls) == [("gaz", "m1"), ("gaz", "m2"), ("m1", "m2")]
    assert not (tmp_path / "vaka/constant").exists()


@pytest.mark.parametrize("old, new, message", [
    ("region m2 solid volumes 3\n", "", "belong to no region"),
    ("m1 solid", "m1 fluid", "touch each other"),
    ("mesher mimesh", "mesher gmsh", "needs 'mesher mimesh'"),
], ids=["sahipsiz_kati", "degen_akiskanlar", "gmsh"])
def test_clear_errors(tmp_path, old, new, message):
    assert message in run(tmp_path, THREE.replace(old, new), code=1)


def test_single_region_run_retires_cht_files(tmp_path):
    run(tmp_path, THREE)
    run(tmp_path, HEAD + "geometry boru.step\nminSize 0.5\nmaxSize 1.5\n")
    constant = tmp_path / "vaka/constant"
    assert (constant / "polyMesh/points").is_file()
    assert not (constant / "cht_ag.json").exists() and (constant / "cht_ag.json.onceki").is_file()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="3B görünüm için DISPLAY gerekir")
def test_region_panel_makes_and_hides_regions(tmp_path):
    """Pencere ayrı süreçte koşar: VTK çıkışta aynı süreçteki diğer testleri etkilemesin."""
    shutil.copy(DATA / "uc_kati.step", tmp_path)
    script = tmp_path / "pencere.py"
    script.write_text(WINDOW, encoding="utf-8")
    env = dict(os.environ, POLYMESHER=PM, POLYMESHER_DETACH="0",
               POLYMESHER_SETTINGS_DIR=tempfile.mkdtemp(dir=tmp_path))
    start = time.time()
    out = subprocess.run([sys.executable, str(script), str(ROOT), str(tmp_path)], env=env,
                         capture_output=True, text=True, errors="replace", timeout=300)
    row = [r for r in out.stdout.splitlines() if r.startswith("SONUC ")]
    assert row, "%.0f s\n%s" % (time.time() - start, (out.stdout + out.stderr)[-3000:])
    result = json.loads(row[-1][6:])
    assert result["errors"] == [] and result["walls"] == 3
    first = result["first"]
    assert "3 katının 3 tanesi" in first["hint"] and not first["on"] and first["task"] == 0
    assert first["types"] == ["fluid", "solid", "solid"] and "emin değilim" in first["note"]
    assert len(first["refused"]) == 1 and "Öneriyi Onayla" in first["refused"][0] and not first["mesh"] and not first["pending"]
    assert not first.get("busy") and not first["left"] and first["kept"] and "akışkan" in first["why"]
    assert {"gaz", "m1", "m2", "regionProperties"} <= set(result["files"])
    assert 0 < result["visible"] < result["cells"]


WINDOW = '''
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from PyQt5 import QtCore, QtWidgets
import polymesher_gui as g
app = QtWidgets.QApplication([])
g.ensure_theme(app)
w = g.MainWindow()
w.show()
errors = []
w._error = errors.append


def wait():
    end = time.time() + 120
    while w.busy() and time.time() < end:
        app.processEvents()
        time.sleep(.02)
    for _ in range(10):
        app.processEvents()


folder = sys.argv[2]
w.ed_geom.setText(os.path.join(folder, "uc_kati.step"))
w.ed_workdir.setText(folder)
w.import_geometry()
wait()
panel = w.regions_panel
first = dict(hint=w._regions_hint(), on=w.regions_on(), task=w.task_list.currentRow())
w.sp_min.setValue(.5)
w.sp_max.setValue(1.5)
panel.setChecked(True)
first["types"] = [x["type"] for x in w.state["regions"]["list"]]
first["note"] = panel.note.text()
for row, name in enumerate(("gaz", "m1", "m2")):
    panel.table.item(row, 1).setText(name)
w.generate_volume()  # refused: the proposal is not accepted yet
wait()
first["refused"], first["mesh"] = list(errors), w.mesh is not None
errors.clear()
end = time.time() + 30
while not panel.walls.count() and time.time() < end:  # found without a button, while the window stays free
    first["busy"] = first.get("busy", False) or w.busy()
    app.processEvents()
    time.sleep(.02)
walls = panel.walls.count()
if len(sys.argv) > 3:
    w.resize(1500, 1500)
    wait()
    w.grab().save(sys.argv[3])
first["left"] = os.path.isdir(os.path.join(folder, ".pm_stage_duvar"))
names = [panel.walls.item(k).text() for k in range(panel.walls.count())]
panel.table.cellWidget(1, 3).setValue(.9)  # a size does not change the walls: shown again at once
first["kept"] = [panel.walls.item(k).text() for k in range(panel.walls.count())] == names
for row in range(3):
    panel.table.cellWidget(row, 2).setCurrentIndex(1)  # no fluid left: said in words, not in a message box
end = time.time() + 10
while "bulunamad" not in panel.lbl.text() and time.time() < end:
    app.processEvents()
first["why"] = panel.lbl.text()
panel.table.cellWidget(0, 2).setCurrentIndex(0)
panel.btn_ok.click()
first["pending"] = "pending" in w.state["regions"]
w.generate_volume()
wait()
cells = w.mesh.n_cells if w.mesh else 0
panel.table.item(0, 0).setCheckState(QtCore.Qt.Unchecked)
wait()
print("SONUC " + json.dumps(dict(first=first, errors=errors, walls=walls, cells=cells, visible=w.mesh.n_cells if w.mesh else 0,
                                 files=os.listdir(os.path.join(folder, "foamCase", "constant")))), flush=True)
os._exit(0)
'''
