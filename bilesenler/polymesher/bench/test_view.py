"""Zoom-at-cursor, box zoom, picking and fast-mode tests with real rendering (xvfb-run)."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
import numpy as np
import vtk
import polymesher_gui as g

case = sys.argv[1] if len(sys.argv) > 1 else "d130"
app = QtWidgets.QApplication([])
w = g.MainWindow()
w.errs = []
w._error = lambda m, *a, **k: w.errs.append(m)
w.resize(1500, 920)
w.show()
fails = []


def chk(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + extra if extra else ""))
    if not ok:
        fails.append(name)


def pump(n=6):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.005)


pump(10)
B = os.path.dirname(os.path.abspath(__file__))
for line in open(os.path.join(B, "d130", "tlog.txt")):
    p = line.split()
    if line.startswith("FACE "):
        w.faces[int(p[1])] = {"type": p[2], "area": float(p[3]), "com": [0, 0, 0], "label": ""}
w.cad = w._read_vtk(os.path.join(B, "d130", "cad.vtk"))
w.surf = w._read_vtk(os.path.join(B, case, "surface.vtk"))
w._refresh_lists()
w.display_mode.setCurrentIndex(1)
w._redraw(reset=True)
pump()
v = w.viewer
vw = v.vtkw
ren = v.ren
cam = ren.GetActiveCamera()
renders = []
v.rw.AddObserver("EndEvent", lambda *_: renders.append(time.perf_counter()))


def wheel_at(qx, qy, delta):
    pos = QtCore.QPointF(qx, qy)
    ev = QtGui.QWheelEvent(pos, vw.mapToGlobal(pos.toPoint()), QtCore.QPoint(0, 0), QtCore.QPoint(0, delta),
                           Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QtWidgets.QApplication.sendEvent(vw, ev)
    pump()


def mouse(kind, qx, qy, button, buttons, mods=Qt.NoModifier):
    t = {"press": QtCore.QEvent.MouseButtonPress, "move": QtCore.QEvent.MouseMove,
         "release": QtCore.QEvent.MouseButtonRelease}[kind]
    ev = QtGui.QMouseEvent(t, QtCore.QPointF(qx, qy), button, buttons, mods)
    QtWidgets.QApplication.sendEvent(vw, ev)
    pump(2)


def drag(p0, p1, button, mods=Qt.NoModifier, steps=6):
    mouse("press", p0[0], p0[1], button, button, mods)
    for k in range(1, steps + 1):
        mouse("move", p0[0] + (p1[0] - p0[0]) * k / steps, p0[1] + (p1[1] - p0[1]) * k / steps, Qt.NoButton, button, mods)
    mouse("release", p1[0], p1[1], button, Qt.NoButton, mods)
    pump()


def cam_state():
    return (np.array(cam.GetPosition()), np.array(cam.GetFocalPoint()), cam.GetParallelScale())


def save_cam():
    return cam_state()


def restore(st):
    cam.SetPosition(*st[0])
    cam.SetFocalPoint(*st[1])
    cam.SetParallelScale(st[2])
    ren.ResetCameraClippingRange()
    v.render_now()


W, H = v.rw.GetSize()
print("window", W, H, "widget", vw.width(), vw.height(), "pixel ratio", vw._getPixelRatio())


# ---------------------------------------------------------------- zoom at cursor
def zoom_test(label, parallel):
    cam.SetParallelProjection(parallel)
    v.view("iso")
    pump()
    base = save_cam()
    qpts = [(vw.width() * fx, vw.height() * fy) for fx, fy in
            ((0.5, 0.5), (0.3, 0.45), (0.06, 0.06), (0.94, 0.06), (0.06, 0.94), (0.94, 0.94), (0.62, 0.58))]
    for qx, qy in qpts:
        restore(base)
        d = v._display(qx, qy)
        p, on = v.world_at(*d)
        errs = []
        for delta in (120, 120, 240, 40, -120, -360, 17):
            wheel_at(qx, qy, delta)
            s = v._to_display(p)
            errs.append(float(np.hypot(s[0] - d[0], s[1] - d[1])))
        dist0 = np.linalg.norm(base[0] - base[1])
        chk(f"{label} zoom at ({qx:.0f},{qy:.0f}) {'geometry' if on else 'background'}: point stays under cursor",
            max(errs) < 1.5, f"max err {max(errs):.3f} px")
    # magnification per notch
    restore(base)
    d = v._display(vw.width() * 0.5, vw.height() * 0.5)
    p, _ = v.world_at(*d)
    q = p + np.cross(np.array(cam.GetViewUp()), np.array(cam.GetDirectionOfProjection())) * 1.0  # 1 unit lateral
    s0 = np.linalg.norm(v._to_display(q)[:2] - v._to_display(p)[:2])
    wheel_at(vw.width() * 0.5, vw.height() * 0.5, 120)
    s1 = np.linalg.norm(v._to_display(q)[:2] - v._to_display(p)[:2])
    chk(f"{label} one notch magnifies by {g.ZOOM_STEP}", abs(s1 / s0 - g.ZOOM_STEP) < 0.02, f"{s1 / s0:.4f}")
    # rotation centre after zoom on geometry = view axis at the depth of the zoomed point
    restore(base)
    d = v._display(vw.width() * 0.3, vw.height() * 0.45)
    p, on = v.world_at(*d)
    wheel_at(vw.width() * 0.3, vw.height() * 0.45, 120)
    pos, fp = np.array(cam.GetPosition()), np.array(cam.GetFocalPoint())
    dirn = (fp - pos) / np.linalg.norm(fp - pos)
    chk(f"{label} focal point at the depth of the zoomed point", (not on) or abs(np.dot(p - pos, dirn) - np.linalg.norm(fp - pos)) < 1e-6 * np.linalg.norm(fp - pos) + 1e-9)
    cam.SetParallelProjection(False)


zoom_test("perspective", False)
zoom_test("parallel", True)
v.view("iso")
pump()

# render count for a wheel burst (coalesced) and a click
n0 = len(renders)
for k in range(5):
    pos = QtCore.QPointF(vw.width() * 0.5, vw.height() * 0.5)
    ev = QtGui.QWheelEvent(pos, vw.mapToGlobal(pos.toPoint()), QtCore.QPoint(0, 0), QtCore.QPoint(0, 120),
                           Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QtWidgets.QApplication.sendEvent(vw, ev)  # 5 events in one event-loop pass
pump()
time.sleep(0.35)
pump()
print("renders for 5 queued wheel notches (+ restore):", len(renders) - n0)
chk("wheel burst coalesced", len(renders) - n0 <= 3)

# ---------------------------------------------------------------- box zoom
v.view("iso")
pump()
base = save_cam()


def box_check(label, q0, q1, zoom_in, how):
    restore(base)
    d0, d1 = np.array(v._display(*q0)), np.array(v._display(*q1))
    cb = (d0 + d1) / 2
    # the depth the zoom uses: geometry under the box centre (else samples / focal plane)
    h = v.hit(*cb)
    z = v._to_display(h[0] if h is not None else cam.GetFocalPoint())[2]
    bw, bh = abs(d1[0] - d0[0]), abs(d1[1] - d0[1])
    r = max(bw / W, bh / H)
    if zoom_in:
        corners = [v._to_world(d0[0], d0[1], z), v._to_world(d1[0], d1[1], z), v._to_world(cb[0], cb[1], z)]
    else:
        corners = [v._to_world(0, 0, z), v._to_world(W, H, z), v._to_world(W / 2, H / 2, z)]
    how(q0, q1)
    a, b, c = [v._to_display(p)[:2] for p in corners]
    if zoom_in:
        ok_c = np.hypot(*(c - np.array([W / 2, H / 2]))) < 1.5
        span = max(abs(b[0] - a[0]) / W, abs(b[1] - a[1]) / H)
        chk(f"{label}: box centre -> view centre", ok_c, f"{c} vs {(W / 2, H / 2)}")
        chk(f"{label}: box fills the view (limiting side)", abs(span - 1) < 0.01, f"span {span:.4f}")
    else:
        ok_c = np.hypot(*(c - cb)) < 1.5
        chk(f"{label}: old view centre -> box centre", ok_c, f"{c} vs {cb}")
        span = np.abs(b - a) / np.array([W, H])
        chk(f"{label}: old view shrinks by the box ratio {r:.3f}", np.allclose(span, r, atol=0.01), f"span {span}")


def ctrl_right(q0, q1):
    drag(q0, q1, Qt.RightButton, Qt.ControlModifier)


def toolbar_left(q0, q1):
    w.act_box.trigger()
    pump()
    assert v.box_mode
    drag(q0, q1, Qt.LeftButton)


def key_left(q0, q1):
    QTest.keyClick(vw, Qt.Key_Z)
    pump()
    assert v.box_mode
    drag(q0, q1, Qt.LeftButton)


ww, hh = vw.width(), vw.height()
box_check("Ctrl+Right L->R zoom in", (ww * 0.35, hh * 0.40), (ww * 0.55, hh * 0.52), True, ctrl_right)
box_check("Ctrl+Right L->R tall box", (ww * 0.45, hh * 0.20), (ww * 0.50, hh * 0.70), True, ctrl_right)
box_check("Ctrl+Right off-centre corner box", (ww * 0.05, hh * 0.05), (ww * 0.25, hh * 0.20), True, ctrl_right)
box_check("Ctrl+Right R->L zoom out", (ww * 0.60, hh * 0.40), (ww * 0.40, hh * 0.55), False, ctrl_right)
box_check("Toolbar box L->R zoom in", (ww * 0.40, hh * 0.40), (ww * 0.60, hh * 0.55), True, toolbar_left)
chk("box mode is one-shot (toolbar unchecked again)", not v.box_mode and not w.act_box.isChecked())
box_check("Key Z box R->L zoom out", (ww * 0.70, hh * 0.30), (ww * 0.45, hh * 0.50), False, key_left)
chk("key Z mode one-shot", not v.box_mode)

# tiny drag does nothing
restore(base)
s0 = cam_state()
drag((ww * 0.5, hh * 0.5), (ww * 0.5 + 3, hh * 0.5 + 2), Qt.RightButton, Qt.ControlModifier)
s1 = cam_state()
chk("tiny box drag does nothing", np.allclose(s0[0], s1[0]) and np.allclose(s0[1], s1[1]))

# Esc cancels a box drag in progress and the mode
QTest.keyClick(vw, Qt.Key_Z)
pump()
mouse("press", ww * 0.3, hh * 0.3, Qt.LeftButton, Qt.LeftButton)
mouse("move", ww * 0.5, hh * 0.5, Qt.NoButton, Qt.LeftButton)
vis_during = v.rubber.isVisible()
QTest.keyClick(vw, Qt.Key_Escape)
pump()
mouse("release", ww * 0.5, hh * 0.5, Qt.LeftButton, Qt.NoButton)
pump()
s2 = cam_state()
chk("rubber band visible while dragging", vis_during)
chk("Esc cancels box zoom (camera unchanged, mode off, band hidden)",
    np.allclose(s0[0], s2[0]) and not v.box_mode and not v.rubber.isVisible() and not w.act_box.isChecked())

# ---------------------------------------------------------------- picking after box mode, Ctrl multi-select, rotate
restore(base)
w.selection = []
w._redraw()
pump()
got = []
v.facePicked.connect(lambda t, c: got.append((t, c)))
n0 = len(renders)
QTest.mouseClick(vw, Qt.LeftButton, Qt.NoModifier, QtCore.QPoint(int(ww * 0.5), int(hh * 0.5)))
pump()
nr = len(renders) - n0
chk("click picks a face", len(got) == 1 and w.selection == [got[0][0]], f"{got} sel {w.selection}")
chk("click costs one render", nr == 1, f"{nr} renders")
# a different face: search a point whose tag differs
other = None
for fx in np.linspace(0.2, 0.8, 13):
    for fy in np.linspace(0.2, 0.8, 13):
        h = v.hit(*v._display(ww * fx, hh * fy))
        if h is not None and v.cell_face[h[1]] != got[0][0]:
            other = (ww * fx, hh * fy, int(v.cell_face[h[1]]))
            break
    if other:
        break
QTest.mouseClick(vw, Qt.LeftButton, Qt.ControlModifier, QtCore.QPoint(int(other[0]), int(other[1])))
pump()
chk("Ctrl+click adds to the selection", sorted(w.selection) == sorted([got[0][0], other[2]]), f"{w.selection}")
QTest.mouseClick(vw, Qt.LeftButton, Qt.ControlModifier, QtCore.QPoint(int(other[0]), int(other[1])))
pump()
chk("Ctrl+click again removes it", w.selection == [got[0][0]], f"{w.selection}")
# rendered colour of the selected face is the selection colour
w.chk_edges.setChecked(False)  # dense mesh lines would darken the sampled pixel
pump()
img = vtk.vtkWindowToImageFilter()
img.SetInput(v.rw)
img.ReadFrontBufferOff()
v.render_now()
img.Update()
arr = vtk.util.numpy_support.vtk_to_numpy(img.GetOutput().GetPointData().GetScalars()).reshape(H, W, -1)
dx, dy = v._display(ww * 0.5, hh * 0.5)
px = arr[int(dy), int(dx), :3]
chk("selected face drawn yellow-ish", px[0] > px[2] + 60 and px[1] > px[2] + 30, f"pixel {px}")
w.chk_edges.setChecked(True)
pump()
# left drag rotates, does not pick
s0 = cam_state()
n_got = len(got)
drag((ww * 0.5, hh * 0.5), (ww * 0.6, hh * 0.55), Qt.LeftButton)
s1 = cam_state()
chk("left drag rotates and does not pick", not np.allclose(s0[0], s1[0]) and len(got) == n_got)
# shift+left pans, middle pans, right dolly still work
for btn, mods, name in ((Qt.MiddleButton, Qt.NoModifier, "middle pan"), (Qt.RightButton, Qt.NoModifier, "right dolly"),
                        (Qt.LeftButton, Qt.ShiftModifier, "shift+left pan")):
    s0 = cam_state()
    drag((ww * 0.5, hh * 0.5), (ww * 0.55, hh * 0.6), btn, mods)
    s1 = cam_state()
    chk(f"{name} moves the camera", not (np.allclose(s0[0], s1[0]) and np.allclose(s0[1], s1[1])))
chk("no pick from drags", len(got) == n_got)
# F fits
cam.Zoom(5)
QTest.keyClick(vw, Qt.Key_F)
pump()
b = [0] * 6
v.actor.GetBounds(b) if False else None
corners = [v._to_display((x, y, z))[:2] for x in v.actor.GetBounds()[0:2] for y in v.actor.GetBounds()[2:4]
           for z in v.actor.GetBounds()[4:6]]
inside = all(-1 <= c[0] <= W + 1 and -1 <= c[1] <= H + 1 for c in corners)
chk("F fits the model into the view", inside)

# ---------------------------------------------------------------- fast mode while the camera moves
v.full_ms = 1000.0  # pretend a slow full frame
cells = v.pd.GetNumberOfCells()
v.style.InvokeEvent("StartInteractionEvent")
fast_on = v.fast and v.actor.GetMapper() is v.lod_mapper
lod_cells = v.lod_mapper.GetInput().GetNumberOfCells() if v._lod else 0
cam.Azimuth(20)
v.render_now()
shot = os.path.join(B, "shots", f"new_{case}_lod_frame.png")
wi = vtk.vtkWindowToImageFilter()
wi.SetInput(v.rw)
wi.ReadFrontBufferOff()
wi.Update()
pw = vtk.vtkPNGWriter()
pw.SetFileName(shot)
pw.SetInputConnection(wi.GetOutputPort())
pw.Write()
n0 = len(renders)
v.style.InvokeEvent("EndInteractionEvent")
pump()
chk("fast mode uses the coarse model", (cells < g.FAST_MIN_CELLS) or (fast_on and 0 < lod_cells < cells),
    f"{cells} -> {lod_cells}")
chk("full model and edges back after the interaction", v.actor.GetMapper() is v.mapper and
    v.actor.GetProperty().GetEdgeVisibility() == (1 if v.edges else 0) and not v.fast)
print("renders after EndInteraction (no style render in this synthetic test):", len(renders) - n0)
# real drag: renders during and after
v.full_ms = 1000.0
n0 = len(renders)
drag((ww * 0.5, hh * 0.5), (ww * 0.7, hh * 0.5), Qt.LeftButton, steps=10)
pump()
print("renders for a 10-step rotate drag:", len(renders) - n0)
chk("rotate drag: one full frame at the end (no double render)", len(renders) - n0 <= 11)
chk("full model after drag", v.actor.GetMapper() is v.mapper and not v.fast)
# wheel: fast mode then full after the timer
v.full_ms = 1000.0
wheel_at(ww * 0.5, hh * 0.5, 120)
mid = v.fast
time.sleep(0.4)
pump()
chk("wheel: fast during, full after 250 ms", (cells < g.FAST_MIN_CELLS or mid) and not v.fast and v.actor.GetMapper() is v.mapper)
# selection colours reach the coarse model too
v.full_ms = 1000.0
w._picked(int(v.cell_face[0]), False)
v.style.InvokeEvent("StartInteractionEvent")
if v._lod:
    ids, col, _ = v._lod
    chk("LOD colours follow the selection", np.array_equal(col, v._colors[ids]))
v.style.InvokeEvent("EndInteractionEvent")
pump()
print("errs", w.errs)
print("FAILED:" if fails else "ALL PASSED", fails)
