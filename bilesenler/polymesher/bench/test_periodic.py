"""Periodic pair set-up: detection, validation, preview, meshing through the GUI (run with xvfb-run -a python3)."""
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
import numpy as np
import vtk
from PyQt5 import QtWidgets
import polymesher_gui as g

app = QtWidgets.QApplication([])
OUT = "/tmp/p3test"
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
fails = []


def chk(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + str(extra) if not (isinstance(extra, str) and extra == "") else ""))
    if not ok:
        fails.append(name)


def pump(n=10):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.01)


def wait(w, t=600):
    t0 = time.time()
    while (w.proc is not None or w._boi_pending) and time.time() - t0 < t:
        app.processEvents()
        time.sleep(0.02)
    pump(20)


def mk():
    w = g.MainWindow()
    w.errs = []
    w._error = lambda m, *a, **k: w.errs.append(m)
    w.confirms = []
    w._confirm = lambda text, accept="": (w.confirms.append(text), w.confirm_answer)[1]
    w.confirm_answer = False
    w.backend = os.path.join(ROOT, "polyMesher")
    w.resize(1500, 920)
    w.show()
    pump()
    return w


def load(w, step, name):
    wd = os.path.join(OUT, name)
    shutil.rmtree(wd, ignore_errors=True)
    w.ed_geom.setText(step)
    w.ed_workdir.setText(wd)
    w.import_geometry()
    wait(w)
    assert w.cad is not None, w.errs


def shot(w, path):
    w.viewer.rw.Render()
    f = vtk.vtkWindowToImageFilter()
    f.SetInput(w.viewer.rw)
    f.ReadFrontBufferOff()
    f.Update()
    p = vtk.vtkPNGWriter()
    p.SetFileName(path)
    p.SetInputConnection(f.GetOutputPort())
    p.Write()


def view_dir(w, d, up=(0, 0, 1)):
    """Camera looking at the model centre from direction d (given in model axes)."""
    cam = w.viewer.ren.GetActiveCamera()
    b = w.bbox
    c = [(b[i] + b[i + 3]) / 2 for i in range(3)]
    dd = np.array(d, float) / np.linalg.norm(d)
    cam.SetFocalPoint(*c)
    cam.SetPosition(*(np.array(c) + dd * 3 * w._diag()))
    cam.SetViewUp(*up)
    w.viewer.ren.ResetCamera()
    w.viewer.render()
    pump(10)


def zone(w, name, faces):
    w.selection = list(faces)
    w.cb_zone_name.setCurrentText(name)
    w.assign_selection(name, "patch")


# ============================================================ 1) sector.step through the GUI
w = mk()
load(w, os.path.join(ROOT, "run", "sector.step"), "sector")
chk("import", len(w.faces) == 7, len(w.faces))
w.task_list.setCurrentRow(g.T_PERIODIC)
pump()
w.selection = [3]
n1 = w.per_use_selection(1)
w.selection = [4]
n2 = w.per_use_selection(2)
pump(20)
chk("zone names", (n1, n2) == ("periodic_1a", "periodic_1b"), (n1, n2))
chk("zone types", all(z["type"] == "patch" for z in w.state["zones"]))
chk("combos", (w.cb_per_a.currentText(), w.cb_per_b.currentText()) == (n1, n2))
res = w._per_res  # filled by the automatic detection after both zones were chosen
chk("auto detection ran", res is not None and res["ok"])
res = w.detect_periodic_pair()
print("sector:", {k: res[k] for k in ("kind", "origin", "axis", "angle", "n", "res_max", "rel", "tried")})
ax = np.array(res["axis"])
chk("rotational", res["kind"] == "rotational")
chk("axis x", abs(abs(ax[0]) - 1) < 1e-9 and abs(ax[1]) < 1e-9 and abs(ax[2]) < 1e-9, ax)
chk("angle 30", abs(abs(res["angle"]) - 30) < 1e-3, res["angle"])
chk("N = 12", res["n"] == 12, res["n"])
chk("origin on x axis", abs(res["origin"][1]) < 1e-6 and abs(res["origin"][2]) < 1e-6, res["origin"])
chk("N spin", w.sp_per_n.value() == 12)
# N <-> angle helper
w.sp_per_n.setValue(8)
chk("N->angle", abs(abs(w.sp_per_angle.value()) - 45) < 1e-9, w.sp_per_angle.value())
w.sp_per_angle.setValue(60)
chk("angle->N", w.sp_per_n.value() == 6, w.sp_per_n.value())
w.sp_per_angle.setValue(31.3)
chk("angle->N none", w.sp_per_n.value() == 0)
w.detect_periodic_pair()
chk("redetect restores", abs(abs(w.sp_per_angle.value()) - 30) < 1e-3 and w.sp_per_n.value() == 12)
shot(w, os.path.join(OUT, "preview_sector.png"))
view_dir(w, (0.9, -1.0, -0.3))
shot(w, os.path.join(OUT, "preview_sector_x.png"))
view_dir(w, (0.9, 0.4, 1.0))
shot(w, os.path.join(OUT, "preview_sector_top.png"))
w.viewer.view("iso")
chk("overlay actors (surface + axis)", len(w.viewer.ov_actors) == 2, len(w.viewer.ov_actors))
chk("overlay not pickable", all(not a.GetPickable() for a in w.viewer.ov_actors))
chk("highlight", set(w._per_hl) == {n1, n2})
# wrong pairings
spec = w._per_spec()
zone(w, "inlet", [2])
zone(w, "outlet", [5])
zone(w, "hubz", [1])
zone(w, "shroudz", [7])
bad = dict(spec, a="inlet", b="outlet")
ok, msgs, rel = w.validate_pair(bad)
chk("inlet/outlet with rotational guess rejected", not ok, msgs)
ok, msgs, rel = w.validate_pair(dict(spec, a="hubz", b="shroudz"))
chk("hub/shroud rejected (area)", not ok and any("alan" in m for m in msgs), msgs)  # Turkish GUI text (was "area")
ok, msgs, rel = w.validate_pair(dict(spec, a=n1, b=n1))
chk("same zone rejected", not ok)
ok, msgs, rel = w.validate_pair(dict(spec, a=n1, b="nope"))
chk("missing zone rejected", not ok)
ok, msgs, rel = w.validate_pair(dict(spec, a=n1, b="hubz"))
chk("different face counts/areas rejected", not ok, msgs)
ok, msgs, rel = w.validate_pair(dict(spec, angle=20.0))
chk("wrong angle rejected", not ok, msgs)
ok, msgs, rel = w.validate_pair(dict(spec, angle=-spec["angle"]))
chk("opposite sense accepted (backend accepts either)", ok, msgs)
# refuse / add anyway
w.confirm_answer = False
r = w.add_periodic(dict(bad))
chk("invalid pair refused", r is None and not w.state["periodics"] and len(w.confirms) == 1)
# translational: inlet -> outlet is a pure shift of 60 in x
r = w.detect_periodic_pair("inlet", "outlet")
chk("inlet->outlet is a translation", r["kind"] == "translational" and abs(r["shift"][0] - 60) < 1e-6, r["shift"])
w.confirm_answer = True
r = w.add_periodic(dict(bad))
chk("Add anyway", r is not None and len(w.state["periodics"]) == 1)
nconf = len(w.confirms)
w.confirm_answer = False
w.generate_surface()
chk("meshing blocked by an invalid pair", w.proc is None and len(w.confirms) == nconf + 1 and "Mesh anyway" not in w.errs, w.confirms[-1][:80])
w.lst_per.setCurrentRow(0)
w._remove_from("periodics", w.lst_per)
chk("pair removed, overlay gone", not w.state["periodics"] and not w.viewer.ov_actors and not w._per_hl,
    (w.state["periodics"], len(w.viewer.ov_actors), w._per_hl))
w.confirm_answer = False
# real pair
w.cb_per_a.setCurrentText(n1)
w.cb_per_b.setCurrentText(n2)
pump(20)
w.detect_periodic_pair()
spec = w.add_periodic()
chk("pair added", spec is not None and len(w.state["periodics"]) == 1)
p = w.state["periodics"][0]
chk("state fields", p["n"] == 12 and p["residual"] < 1e-6 and p["kind"] == "rotational", {k: p[k] for k in ("n", "residual")})
chk("zones not walls", g.DEFAULT_ZONE in w.wall_zone_names() and n1 not in w.wall_zone_names() and n2 not in w.wall_zone_names())
chk("layers exclude periodic", n1 not in w._layer_zones() and n2 not in w._layer_zones())
chk("list shows pair", "N = 12" in w.lst_per.item(0).text(), w.lst_per.item(0).text())
# leaving the task removes preview
w.task_list.setCurrentRow(g.T_LOCAL)
pump(20)
chk("overlay removed leaving task", not w.viewer.ov_actors and not w._per_hl)
w.task_list.setCurrentRow(g.T_PERIODIC)
pump(20)
chk("overlay back on pair", len(w.viewer.ov_actors) == 2, len(w.viewer.ov_actors))
shot(w, os.path.join(OUT, "preview_sector_pair.png"))
# deleting a zone of the pair removes the pair
import copy
saved = copy.deepcopy(w.state)
r = [i for i, z in enumerate(w.state["zones"]) if z["name"] == n2][0]
w.tbl_zones.setCurrentCell(r, 0)
w._delete_zone()
chk("delete zone removes pair", not w.state["periodics"])
w.state = saved
w._refresh_lists()
# meshing through the GUI
w.sp_min.setValue(0.8)
w.sp_max.setValue(3.0)
w.generate_surface()
wait(w)
chk("surface mesh", w.surf is not None, w.errs)
w.lbl_surf.text()
w.generate_volume()
wait(w)
log = w.console.toPlainText()
chk("volume mesh", w.mesh is not None and not w.errs, w.errs)
cfg = open(os.path.join(OUT, "sector", "mesh.cfg")).read()
chk("cfg periodic line", "periodic periodic_1a periodic_1b rotational 0 0 0 1 0 0 30" in cfg or
    "periodic periodic_1a periodic_1b rotational 0 0 0 -1 0 0 -30" in cfg, [l for l in cfg.splitlines() if l.startswith("periodic")])
bnd = open(os.path.join(OUT, "sector", "foamCase", "constant", "polyMesh", "boundary")).read()
pa = re.search(r"periodic_1a\s*\{([^}]*)\}", bnd).group(1)
pb = re.search(r"periodic_1b\s*\{([^}]*)\}", bnd).group(1)
na = int(re.search(r"nFaces\s+(\d+)", pa).group(1))
nb = int(re.search(r"nFaces\s+(\d+)", pb).group(1))
chk("cyclic patches equal face counts", "cyclic" in pa and "cyclic" in pb and na == nb and na > 0, (na, nb))
print("mesh quality:", w.lbl_quality.text().replace("\n", " | ")[:200])
chk("mesh valid (status)", w.status[g.T_VOLUME] == "done", w.status)
# colours of cyclic patches in the volume view = zone colours
cm = w._zone_color_by_name()
names = [pp[0] for pp in w.mesh.patches]
chk("cyclic patches coloured by zone", n1 in names and n2 in names and cm[n1] != cm[n2] and cm[n1] != g.COL_UNASSIGNED)
shot(w, os.path.join(OUT, "volume_sector.png"))
# project save / load
w._collect_widgets()
import json
pj = os.path.join(OUT, "proj.json")
json.dump(w.state, open(pj, "w"))
old = json.load(open(pj))
for q in old["periodics"]:
    q.pop("n", None)
    q.pop("residual", None)
json.dump(old, open(pj, "w"))
w2 = mk()
w2.load_project(pj)
wait(w2)
chk("old project loads unchanged", len(w2.state["periodics"]) == 1 and "n" not in w2.state["periodics"][0], w2.errs)
chk("old project list text", "dönel" in w2.lst_per.item(0).text())  # Turkish GUI text (was "rotational")
w2.task_list.setCurrentRow(g.T_PERIODIC)
w2.lst_per.setCurrentRow(0)
pump(30)
chk("old project pair validates", "geçerli" in w2.lbl_per_status.text() and "sorun" not in w2.lbl_per_status.text(), w2.lbl_per_status.text())
w2.close()
w.close()


# ============================================================ 2) generated geometries
import gmsh

gmsh.initialize()
gmsh.option.setNumber("General.Terminal", 0)


def export(name, build):
    gmsh.clear()
    gmsh.model.add(name)
    build(gmsh.model.occ)
    gmsh.model.occ.synchronize()
    path = os.path.join(OUT, name + ".step")
    gmsh.write(path)
    return path


def planar_faces(w):
    return {t: f for t, f in w.faces.items() if f["type"].lower().startswith("plane")}


def sector_solid(occ, x0=0, x1=60, r0=20, r1=40, ang=30):
    rect = occ.addRectangle(x0, r0, 0, x1 - x0, r1 - r0)
    out = occ.revolve([(2, rect)], 0, 0, 0, 1, 0, 0, np.radians(ang))
    return [t for d, t in out if d == 3][0]


def line_dist(p, o, u):
    d = np.asarray(p) - np.asarray(o)
    return float(np.linalg.norm(d - (d @ u) * u))


results = {}

# (a) translational box
step = export("box", lambda occ: occ.addBox(0, 0, 0, 10, 6, 4))
w = mk()
load(w, step, "box")
fx = [t for t, f in w.faces.items() if abs(f["com"][0]) < 1e-6 and f["type"].lower().startswith("plane")]
fy = [t for t, f in w.faces.items() if abs(f["com"][0] - 10) < 1e-6 and f["type"].lower().startswith("plane")]
w.task_list.setCurrentRow(g.T_PERIODIC)
w.selection = fx
w.per_use_selection(1)
w.selection = fy
w.per_use_selection(2)
pump(20)
r = w._per_res
print("box:", {k: r[k] for k in ("kind", "shift", "res_max", "rel")})
chk("box translational", r["kind"] == "translational" and np.allclose(r["shift"], [10, 0, 0], atol=1e-6) and r["rel"] < 1e-6, r["shift"])
# the opposite pair of faces: 6 x 4 faces differ -> y faces are 10x4 -> translation (0, 6, 0)
fy0 = [t for t, f in w.faces.items() if abs(f["com"][1]) < 1e-6 and f["type"].lower().startswith("plane")]
fy1 = [t for t, f in w.faces.items() if abs(f["com"][1] - 6) < 1e-6 and f["type"].lower().startswith("plane")]
zone(w, "ya", fy0)
zone(w, "yb", fy1)
r = w.detect_periodic_pair("ya", "yb")
chk("box y shift", r["kind"] == "translational" and np.allclose(r["shift"], [0, 6, 0], atol=1e-6), r["shift"])
ok, msgs, _ = w.validate_pair({"a": "ya", "b": "yb", "kind": "translational", "shift": [0, 5, 0], "origin": [0] * 3, "axis": [0, 0, 1], "angle": 0})
chk("box wrong shift rejected", not ok, msgs)
ok, msgs, _ = w.validate_pair({"a": "periodic_1a", "b": "yb", "kind": "translational", "shift": [10, 0, 0], "origin": [0] * 3, "axis": [0, 0, 1], "angle": 0})
chk("box different areas rejected", not ok, msgs)
results["box"] = r
w.close()

# (b) sector rotated about a general axis and translated
ang_r, ax_r, c_r, tr = 37.0, np.array([0.3, -0.5, 0.8]), np.array([5.0, -3.0, 2.0]), np.array([7.0, 11.0, -4.0])


def build_b(occ):
    s = sector_solid(occ)
    occ.rotate([(3, s)], c_r[0], c_r[1], c_r[2], ax_r[0], ax_r[1], ax_r[2], np.radians(ang_r))
    occ.translate([(3, s)], *tr)


step = export("sector_gen", build_b)
w = mk()
load(w, step, "sector_gen")
pl = planar_faces(w)
sides = [t for t, f in pl.items() if abs(f["area"] - 1200) < 1e-3]
chk("(b) two side faces found", len(sides) == 2, sides)
w.task_list.setCurrentRow(g.T_PERIODIC)
w.selection = [sides[0]]
w.per_use_selection(1)
w.selection = [sides[1]]
w.per_use_selection(2)
pump(20)
r = w._per_res
print("(b) general-axis sector:", {k: r[k] for k in ("kind", "origin", "axis", "angle", "n", "res_max", "rel", "tried")})
# expected axis: x axis rotated by (ang_r, ax_r, c_r) then translated
Rr = g.rodrigues(ax_r, np.radians(ang_r))
u_exp = Rr @ np.array([1.0, 0, 0])
o_exp = Rr @ (np.zeros(3) - c_r) + c_r + tr
u = np.array(r["axis"])
chk("(b) axis direction", abs(abs(u @ u_exp) - 1) < 1e-6, abs(u @ u_exp))
chk("(b) axis position", line_dist(r["origin"], o_exp, u_exp) < 1e-5, line_dist(r["origin"], o_exp, u_exp))
chk("(b) pivot closest to origin", abs(np.dot(r["origin"], u)) < 1e-6)
chk("(b) angle 30 / N 12", abs(abs(r["angle"]) - 30) < 1e-3 and r["n"] == 12, (r["angle"], r["n"]))
chk("(b) residual", r["ok"] and r["rel"] < 1e-6, r["rel"])
# same without the plane construction: axes / principal-moment path
A, B = w._side(w.cb_per_a.currentText()), w._side(w.cb_per_b.currentText())
A.planes, B.planes = [], []
r2 = g.detect_periodic(A, B)
print("(b) without planes:", {k: r2[k] for k in ("kind", "origin", "axis", "angle", "n", "res_max", "rel", "tried")})
u2 = np.array(r2["axis"])
chk("(b) no-plane path finds it", r2["ok"] and abs(abs(u2 @ u_exp) - 1) < 1e-4 and abs(abs(r2["angle"]) - 30) < 0.01 and
    line_dist(r2["origin"], o_exp, u_exp) < 1e-2, (r2["ok"], r2["angle"], r2["rel"]))
shot(w, os.path.join(OUT, "preview_general.png"))
view_dir(w, tuple(Rr @ np.array([0.9, -1.0, -0.3])) )
shot(w, os.path.join(OUT, "preview_general_x.png"))
w.close()


# (c) kinked sides: sector + bump on side A - rotated bump cut from side B (3-5 planar faces per side)
def build_c(occ):
    s = sector_solid(occ)
    bump = occ.addBox(20, 26, -3, 20, 8, 3)
    cut = occ.addBox(20, 26, -3, 20, 8, 3)
    occ.rotate([(3, cut)], 0, 0, 0, 1, 0, 0, np.radians(30))
    f = occ.fuse([(3, s)], [(3, bump)])[0]
    occ.cut(f, [(3, cut)])


step = export("sector_kink", build_c)
w = mk()
load(w, step, "sector_kink")
pl = planar_faces(w)
print("(c) faces:", {t: (round(f["area"], 2), [round(x, 2) for x in f["com"]]) for t, f in w.faces.items()})
# side A: planar faces on z=0 (com z == 0 and normal z) or the bump faces (z<0); classify by the sign of the angle
def theta_of(f):
    return np.degrees(np.arctan2(f["com"][2], f["com"][1]))
sideA = [t for t, f in pl.items() if theta_of(f) < 15 and 1 < f["area"] < 1199.9 or abs(f["area"] - 1200) < 1e-3 and theta_of(f) < 15]
sideB = [t for t, f in pl.items() if t not in sideA and theta_of(f) > 15 and f["area"] < 1201 and f["area"] > 1]
# remove the inlet/outlet planes (at x=0 / x=60: area 314) which are not sides
sideA = [t for t in sideA if abs(pl[t]["com"][0] - 0) > 1e-6 and abs(pl[t]["com"][0] - 60) > 1e-6 or pl[t]["area"] < 300]
print("(c) side A", sideA, "side B", sideB)
w.task_list.setCurrentRow(g.T_PERIODIC)
w.selection = sideA
w.per_use_selection(1)
w.selection = sideB
w.per_use_selection(2)
pump(20)
r = w._per_res
print("(c) kinked:", {k: r[k] for k in ("kind", "origin", "axis", "angle", "n", "res_max", "rel", "tried")}, len(sideA), len(sideB))
chk("(c) kinked sides detected", r["ok"] and abs(abs(r["angle"]) - 30) < 1e-3 and r["n"] == 12 and abs(abs(r["axis"][0]) - 1) < 1e-9
    and abs(r["origin"][1]) < 1e-6 and abs(r["origin"][2]) < 1e-6, r)
A, B = w._side(w.cb_per_a.currentText()), w._side(w.cb_per_b.currentText())
A.planes, B.planes = [], []
r2 = g.detect_periodic(A, B)
print("(c) kinked without planes:", {k: r2[k] for k in ("kind", "origin", "axis", "angle", "n", "res_max", "rel", "tried")})
chk("(c) no-plane path", r2["ok"] and abs(abs(r2["angle"]) - 30) < 0.01 and abs(abs(r2["axis"][0]) - 1) < 1e-4, r2["rel"])
ok, msgs, _ = w.validate_pair(dict(w._per_spec(), angle=25.0))
chk("(c) wrong angle rejected", not ok, msgs)
# faces missing on one side -> rejected
zone(w, "short", sideB[:-1])
ok, msgs, _ = w.validate_pair(dict(w._per_spec(), b="short"))
chk("(c) different face count rejected", not ok and any("CAD yüzü sayıları" in m for m in msgs), msgs)
view_dir(w, (0.9, -1.0, -0.3))
shot(w, os.path.join(OUT, "preview_kink.png"))
zone(w, "periodic_1b", sideB)  # faces back to side 2 (the 'short' zone empties and disappears)
# the pair meshes through the GUI
w.cb_per_b.setCurrentText("periodic_1b")
pump(20)
w.detect_periodic_pair()
chk("(c) pair added", w.add_periodic() is not None, w.errs)
w.sp_min.setValue(0.8)
w.sp_max.setValue(3.0)
w.generate_surface()
wait(w)
chk("(c) surface mesh with periodic kinked sides", w.surf is not None and not w.errs, w.errs)
w.close()
# (d) curved faces on the sides: cylindrical bump on side A, rotated copy cut out of side B
def build_d(occ):
    s = sector_solid(occ)
    bump = occ.addCylinder(30, 30, 0, 0, 0, -3, 4)
    cut = occ.addCylinder(30, 30, 0, 0, 0, -3, 4)
    occ.rotate([(3, cut)], 0, 0, 0, 1, 0, 0, np.radians(30))
    f = occ.fuse([(3, s)], [(3, bump)])[0]
    occ.cut(f, [(3, cut)])


step = export("sector_curved", build_d)
w = mk()
load(w, step, "sector_curved")
th = lambda f: np.degrees(np.arctan2(f["com"][2], f["com"][1]))
inlet_outlet = [t for t, f in w.faces.items() if abs(f["com"][0]) < 1e-6 or abs(f["com"][0] - 60) < 1e-6]
cand = [t for t, f in w.faces.items() if t not in inlet_outlet and (f["area"] < 1300) and
        not (abs(f["com"][1]) > 0 and False)]
print("(d) faces:", {t: (f["type"], round(f["area"], 2), [round(x, 2) for x in f["com"]]) for t, f in w.faces.items()})
sideA = [t for t, f in w.faces.items() if f["com"][2] < 0.01 and t not in inlet_outlet and f["area"] < 1300 and f["com"][1] < 36 and f["com"][1] > 21]
sideB = [t for t, f in w.faces.items() if t not in sideA and t not in inlet_outlet and th(f) > 14 and th(f) < 31 and f["area"] < 1300 and 22 < np.hypot(f["com"][1], f["com"][2]) < 36]
print("(d) side A", sideA, "side B", sideB)
w.task_list.setCurrentRow(g.T_PERIODIC)
w.selection = sideA
w.per_use_selection(1)
w.selection = sideB
w.per_use_selection(2)
pump(20)
r = w._per_res
print("(d) curved:", {k: r[k] for k in ("kind", "origin", "axis", "angle", "n", "res_max", "rel", "tried")})
chk("(d) curved sides detected", r["ok"] and abs(abs(r["angle"]) - 30) < 1e-3 and r["n"] == 12 and abs(abs(r["axis"][0]) - 1) < 1e-9 and
    abs(r["origin"][1]) < 1e-5 and abs(r["origin"][2]) < 1e-5, r["rel"])
A, B = w._side(w.cb_per_a.currentText()), w._side(w.cb_per_b.currentText())
A.planes, B.planes = [], []
r2 = g.detect_periodic(A, B)
print("(d) curved without planes:", {k: r2[k] for k in ("kind", "origin", "axis", "angle", "n", "res_max", "rel", "tried")})
chk("(d) no-plane path", r2["ok"] and abs(abs(r2["angle"]) - 30) < 0.01 and abs(abs(r2["axis"][0]) - 1) < 1e-4, r2["rel"])
w.close()
gmsh.finalize()

print("\nFAILED:" if fails else "\nALL PASSED", fails)
sys.exit(1 if fails else 0)
