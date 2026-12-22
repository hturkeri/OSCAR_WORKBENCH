"""3D graphics window: mesh display, contours, vectors, pathlines, probing."""
from __future__ import annotations

import math
import copy
import os
import re
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtCore import Qt, Signal, QThread, QSize
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QToolBar, QToolButton, QMenu,
                               QLabel, QApplication)

from ..core.mesh_preview import read_ascii_boundary
from ..core.live_fields import LIVE_ALL
from ..core.postfields import PostContext, compute, quantity
from .icons import icon

pv.global_theme.allow_empty_mesh = True

ZONE_COLORS = {
    "wall": "#c9c9c9", "velocity-inlet": "#3f7fd0", "mass-flow-inlet": "#3f7fd0",
    "pressure-inlet": "#5aa0e6", "pressure-outlet": "#d24b3e", "symmetry": "#e59ac6",
    "cyclic": "#8fbc5a", "wedge": "#8fbc5a", "interior": "#d8cf4a", "constraint": "#aaaaaa",
    "plane": "#f0b050", "line": "#d05050",
}
HIGHLIGHT = "#ff2bd6"
CMAPS = ["jet", "turbo", "rainbow", "viridis", "coolwarm", "plasma", "gray", "bwr"]


def _darker(hex_color: str, f: float = 0.45) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * f), int(g * f), int(b * f))


# ---------------------------------------------------------------------- #
# Data loading (runs in a worker thread)
# ---------------------------------------------------------------------- #
class CaseData:
    def __init__(self, case_dir: Path):
        self.case_dir = Path(case_dir)
        self.internal: pv.UnstructuredGrid | None = None
        self.patches: dict[str, pv.PolyData] = {}
        self.times: list[float] = []
        self.time: float | None = None
        self.fields: set[str] = set()
        self.is_2d = False
        self.decomposed = False
        self.mesh_only = False
        self.clouds: dict[str, pv.PolyData] = {}

    def foam_file(self) -> Path:
        f = self.case_dir / f"{self.case_dir.name}.foam"
        if not f.exists():
            f.touch()
        return f

    def read(self, time: float | None = None, mesh_only: bool = False, surface_only: bool = False):
        self.mesh_only = mesh_only or surface_only
        processors = sorted(
            p for p in self.case_dir.iterdir()
            if p.is_dir() and re.fullmatch(r"processor\d+", p.name)
        )
        self.decomposed = bool(processors)
        if surface_only and not self.decomposed:
            times = {}
            for folder in self.case_dir.iterdir():
                if folder.is_dir():
                    try:
                        value = float(folder.name)
                    except ValueError:
                        continue
                    if math.isfinite(value):
                        times[value] = folder
            if not any((folder / "polyMesh").exists() for folder in times.values()):
                try:
                    patches = read_ascii_boundary(self.case_dir)
                except (OSError, ValueError, OverflowError):
                    pass  # Binary, compressed or nonstandard layouts use VTK.
                else:
                    self.internal = None
                    self.fields = set()
                    self.clouds = {}
                    self.patches = patches
                    self.times = sorted(times)
                    self.time = (min(times, key=lambda value: abs(value - time))
                                 if time is not None and times else max(times, default=None))
                    return self
        if self.decomposed:
            reader = pv.POpenFOAMReader(str(self.foam_file()))
            reader.case_type = "decomposed"
        else:
            reader = pv.OpenFOAMReader(str(self.foam_file()))
        reader.skip_zero_time = False
        reader.cell_to_point_creation = not self.mesh_only
        try:
            reader.decompose_polyhedra = True
        except AttributeError:      # removed in VTK >= 9.3 (polyhedra supported natively)
            pass
        try:
            reader.enable_all_patch_arrays()
        except Exception:  # noqa: BLE001
            pass
        times = list(reader.time_values)
        if self.decomposed:
            # Only expose times present on every rank, not processor0 alone.
            common = None
            for processor in processors:
                available = set()
                for directory in processor.iterdir():
                    if directory.is_dir():
                        try:
                            value = float(directory.name)
                            if math.isfinite(value):
                                available.add(value)
                        except ValueError:
                            pass
                common = available if common is None else common & available
            times = [t for t in times if t in common]
            if not times:
                raise ValueError("No common written time exists in the processor folders yet.")
        self.times = times
        if times:
            t = times[-1] if time is None else min(times, key=lambda x: abs(x - time))
            reader.set_active_time_value(t)
            self.time = t
        else:
            self.time = None
        if surface_only:
            reader.reader.SetPatchArrayStatus("internalMesh", 0)
        if self.mesh_only:
            reader.disable_all_cell_arrays()
            reader.disable_all_point_arrays()
            reader.reader.DisableAllLagrangianArrays()
            for part in reader.patch_array_names:
                if part.startswith("lagrangian/"):
                    reader.reader.SetPatchArrayStatus(part, 0)
        else:
            reader.reader.EnableAllLagrangianArrays()
        mb = reader.read()
        self.internal = mb["internalMesh"] if "internalMesh" in mb.keys() else None
        self.clouds = {}
        def collect_clouds(block, prefix=""):
            if isinstance(block, pv.MultiBlock):
                for name in block.keys():
                    collect_clouds(block[name], f"{prefix}/{name}" if prefix else name)
            elif block is not None and block.n_points:
                self.clouds[prefix] = block
        if "lagrangian" in mb.keys():
            collect_clouds(mb["lagrangian"])
        self.patches = {}
        if "boundary" in mb.keys() and mb["boundary"] is not None:
            b = mb["boundary"]
            for name in b.keys():
                # Parallel coupling patches are not physical display surfaces.
                if re.fullmatch(r"procBoundary\d+to\d+(?:_.*)?", name):
                    continue
                ds = b[name]
                if ds is None or ds.n_cells == 0:
                    continue
                self.patches[name] = ds.extract_surface() if not isinstance(ds, pv.PolyData) else ds
        names = set()
        if self.internal is not None:
            names |= set(self.internal.cell_data.keys())
        for ds in self.patches.values():
            names |= set(ds.cell_data.keys())
        self.fields = names
        return self

    # -------------------------------------------------------------- #
    def bounds(self):
        if self.internal is not None:
            return self.internal.bounds
        bounds = [patch.bounds for patch in self.patches.values() if patch.n_points]
        if not bounds:
            return None
        return tuple((min if i % 2 == 0 else max)(b[i] for b in bounds) for i in range(6))

    def length_scale(self) -> float:
        b = self.bounds()
        if not b:
            return 1.0
        return max(math.dist((b[0], b[2], b[4]), (b[1], b[3], b[5])), 1e-12)

    def patch_areas(self) -> dict[str, float]:
        out = {}
        for n, ds in self.patches.items():
            try:
                out[n] = float(ds.compute_cell_sizes(length=False, volume=False)
                               .cell_data["Area"].sum())
            except Exception:  # noqa: BLE001
                pass
        return out


class LoadThread(QThread):
    loaded = Signal(object, str)        # CaseData or None, error message

    def __init__(self, case_dir: Path, time: float | None, mesh_only: bool, parent=None, surface_only: bool = False, live_snapshot=None):
        super().__init__(parent)
        self.case_dir, self.time, self.mesh_only = case_dir, time, mesh_only
        self.surface_only = surface_only
        self.live_snapshot = live_snapshot

    def run(self):
        try:
            if self.live_snapshot is not None:
                from ..core.live_snapshot import read_snapshot
                token, ranks = self.live_snapshot
                d = read_snapshot(self.case_dir, token, ranks, self.time)
            else:
                d = CaseData(self.case_dir).read(self.time, self.mesh_only, self.surface_only)
            self.loaded.emit(d, "")
        except Exception as exc:  # noqa: BLE001
            self.loaded.emit(None, str(exc))


# ---------------------------------------------------------------------- #
# Graphics window
# ---------------------------------------------------------------------- #
class GraphicsView(QWidget):
    message = Signal(str)
    data_loaded = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.toolbar = QToolBar()
        self.toolbar.setObjectName("GraphicsToolbar")
        self.toolbar.setOrientation(Qt.Vertical)
        self.toolbar.setIconSize(QSize(20, 20))
        h.addWidget(self.toolbar)
        self.plotter = QtInteractor(self)
        h.addWidget(self.plotter.interactor, 1)
        self.data: CaseData | None = None
        self.ctx = PostContext()
        self.zone_types: dict[str, str] = {}
        self.user_surfaces: dict = {}
        self.highlighted: set[str] = set()
        self.actors: dict[str, tuple] = {}     # actor -> (surface name, dataset, scalars key)
        self._actor_info: dict[int, tuple] = {}
        self.current = ("mesh", {})
        self.particle_options = {"enabled": False}
        self.background = "gradient"
        self._thread: LoadThread | None = None
        self._pending_loads = 0                 # started, not yet drawn
        self._press_pos = None
        self._build_toolbar()
        self._setup_scene()
        self.plotter.iren.add_observer("RightButtonPressEvent", self._rb_press)
        self.plotter.iren.add_observer("RightButtonReleaseEvent", self._rb_release)

    # -------------------------------------------------------------- #
    def _build_toolbar(self):
        tb = self.toolbar

        def act(name, tip, fn):
            a = tb.addAction(icon(name), tip)
            a.triggered.connect(lambda *_: fn())
            return a

        act("fit", "Fit to window", self.fit)
        act("iso", "Isometric view", lambda: self.view("iso"))
        views = QMenu(self)
        for key, label in (("+x", "Front (+X)"), ("-x", "Back (-X)"), ("+y", "Top (+Y)"),
                           ("-y", "Bottom (-Y)"), ("+z", "Right (+Z)"), ("-z", "Left (-Z)")):
            views.addAction(label, lambda k=key: self.view(k))
        b = QToolButton()
        b.setIcon(icon("axes"))
        b.setToolTip("Standard views")
        b.setMenu(views)
        b.setPopupMode(QToolButton.InstantPopup)
        tb.addWidget(b)
        for key, label in (("+x", "X"), ("+y", "Y"), ("+z", "Z")):
            a = tb.addAction(label)
            a.setToolTip(f"View along {label} axis")
            a.triggered.connect(lambda *_, k=key: self.view(k))
        tb.addSeparator()
        act("edges", "Toggle mesh edges", self.toggle_edges)
        act("picture", "Save picture...", self._save_picture_dialog)
        bg = QMenu(self)
        for key, label in (("gradient", "Gradient (default)"), ("white", "White"),
                           ("black", "Black")):
            bg.addAction(label, lambda k=key: self.set_background(k))
        b2 = QToolButton()
        b2.setIcon(icon("light"))
        b2.setToolTip("Background")
        b2.setMenu(bg)
        b2.setPopupMode(QToolButton.InstantPopup)
        tb.addWidget(b2)
        tb.addSeparator()
        info = tb.addAction(icon("probe"), "Probe: right-click on the model")
        info.triggered.connect(lambda: self.message.emit(
            "Mouse: left = rotate, middle / Shift+left = pan, right-drag / wheel = zoom, "
            "right-click = probe value"))

    def _setup_scene(self):
        self.set_background(self.background, render=False)
        self.plotter.add_axes(interactive=False, line_width=2, labels_off=False,
                              color="black")
        self.plotter.enable_trackball_style()
        self.plotter.enable_parallel_projection()      # Fluent default: orthographic
        self._placeholder()

    def set_background(self, kind: str, render: bool = True):
        self.background = kind
        if kind == "gradient":
            self.plotter.set_background("#ffffff", top="#a9bcd6")
        elif kind == "black":
            self.plotter.set_background("black")
        else:
            self.plotter.set_background("white")
        if render:
            self.plotter.render()

    @property
    def text_color(self):
        return "white" if self.background == "black" else "black"

    def _placeholder(self):
        self.plotter.add_text("No mesh loaded\n\nFile > Import > Mesh   or   Domain > Generate Box Mesh",
                              position="upper_left", font_size=10, color="#555555",
                              name="placeholder")

    # -------------------------------------------------------------- #
    # loading
    # -------------------------------------------------------------- #
    def load(self, case_dir: Path, time: float | None = None, mesh_only: bool = False,
             then=None, on_error=None, surface_only: bool = False, live_snapshot=None):
        if self._thread is not None and self._thread.isRunning():
            self._thread.wait()
        self.message.emit("Receiving solver results from memory ..." if live_snapshot else "Reading case data for graphics ...")
        QApplication.setOverrideCursor(Qt.BusyCursor)
        th = LoadThread(Path(case_dir), time, mesh_only, self, surface_only, live_snapshot)

        def done(data, err):
            try:
                finished(data, err)
            finally:
                self._pending_loads -= 1

        def finished(data, err):
            QApplication.restoreOverrideCursor()
            if data is None:
                self.message.emit(f"Error reading case for graphics: {err}")
                if on_error:
                    on_error()
                return
            self.data = data
            source = "solver shared memory" if live_snapshot else ("processor folders (decomposed)" if data.decomposed else "serial/reconstructed case")
            self.message.emit(f"Loaded time {data.time} from {source}.")
            data.is_2d = any(t == "empty" for t in self.zone_types.values())
            self.data_loaded.emit(data)
            if then:
                then()
            else:
                self.redraw()

        th.loaded.connect(done)
        self._thread = th
        self._pending_loads += 1
        th.start()

    @property
    def loading(self) -> bool:
        """True from load() until its data has been drawn (or has failed)."""
        return self._pending_loads > 0

    def wait(self):
        if self._thread is not None:
            self._thread.wait()
            QApplication.processEvents()

    # -------------------------------------------------------------- #
    def surface_names(self, include_interior: bool = True) -> list[str]:
        names = []
        if self.data is None:
            return names
        if include_interior and self.data.internal is not None and self.is_2d():
            names.append("interior")
        for n in self.data.patches:
            if self.zone_types.get(n) == "empty":
                continue
            names.append(n)
        if self.data.internal is not None:
            names.extend(self.user_surfaces)
        return names

    def is_2d(self) -> bool:
        return any(t == "empty" for t in self.zone_types.values())

    def get_surface(self, name: str) -> pv.DataSet | None:
        d = self.data
        if d is None:
            return None
        if name in d.patches:
            return d.patches[name]
        if d.internal is None:
            return None
        if name == "interior":
            b = d.internal.bounds
            return d.internal.slice(normal="z", origin=(0.5 * (b[0] + b[1]), 0.5 * (b[2] + b[3]),
                                                         0.5 * (b[4] + b[5])))
        s = self.user_surfaces.get(name)
        if s is None:
            return None
        if s.kind == "plane":
            return d.internal.slice(normal=tuple(s.normal), origin=tuple(s.point))
        if s.kind == "line":
            return d.internal.sample_over_line(tuple(s.point), tuple(s.point2),
                                               resolution=max(2, int(s.resolution)))
        if s.kind == "point":
            return d.internal.probe(pv.PolyData(np.array([s.point], dtype=float)))
        return None

    def surface_kind(self, name: str) -> str:
        if name == "interior":
            return "interior"
        if name in self.user_surfaces:
            return self.user_surfaces[name].kind
        return self.zone_types.get(name, "wall")

    # -------------------------------------------------------------- #
    # drawing
    # -------------------------------------------------------------- #
    def _reset_scene(self):
        cam = None
        if self.plotter.renderer.actors:
            cam = self.plotter.camera_position
        self.plotter.clear_actors()
        for title in list(self.plotter.scalar_bars.keys()):
            self.plotter.remove_scalar_bar(title)
        self._actor_info.clear()
        return cam

    def _finish(self, cam, title: str):
        self._draw_particles()
        if title:
            self.plotter.add_text(title, position="lower_right", font_size=9,
                                  color=self.text_color, name="title")
        if self.data is not None and self.data.time is not None:
            self.plotter.add_text(f"Time / iteration: {self.data.time:g}", position="upper_right",
                                  font_size=8, color=self.text_color, name="timetext")
        if cam is None or self._fresh:
            self._fresh = False
            if self.is_2d():
                self.plotter.view_xy()
            else:
                self._iso()
            self.fit(render=False)
        else:
            self.plotter.camera_position = cam
        self.plotter.render()

    _fresh = True

    def reset_view_on_next_draw(self):
        self._fresh = True

    def clear_case(self):
        self.wait()
        self.data = None
        self.current = ("mesh", {})
        self.highlighted.clear()
        self._reset_scene()
        self._placeholder()
        self.reset_view_on_next_draw()
        self.plotter.render()

    def redraw(self):
        kind, params = self.current
        if kind == "particles":
            self.show_particles()
        elif kind == "mesh":
            self.show_mesh(**params)
        elif kind == "contour":
            self.show_contours(**params)
        elif kind == "vector":
            self.show_vectors(**params)
        elif kind == "ignition":
            self.show_ignition(**params)
        elif kind == "injections":
            self.show_injections(**params)
        elif kind == "pathline":
            self.show_pathlines(**params)
        elif kind == "live" and self._live_frame is not None:
            self._live_items = {}
            self.show_live(self._live_frame, **params)

    # -------------------------------------------------------------- #
    # Live field: values straight from the running solver's memory (core/live_fields.py).
    # Geometry is built once per generation; later frames only overwrite the scalar arrays.
    # -------------------------------------------------------------- #
    _live_frame = None
    _live_items: dict = {}
    _live_droplets = None                       # spray parcel positions (N x 3) over the live contours
    _live_offsets = (np.zeros(3),)              # tile offsets of the live surfaces (all-fields view)
    _live_drop_actors = 0

    def set_live_droplets(self, pts):
        self._live_droplets = None if pts is None else np.asarray(pts, dtype=float).reshape(-1, 3)
        if self.live_active:
            self._draw_live_droplets()
            self.plotter.render()

    def _draw_live_droplets(self):
        for i in range(self._live_drop_actors):
            self.plotter.remove_actor(f"live:drops:{i}", render=False)
        self._live_drop_actors = 0
        pts = self._live_droplets
        if pts is None or not len(pts):
            return
        for i, off in enumerate(self._live_offsets):
            self.plotter.add_points(pts + off, color="#111111", point_size=3, render_points_as_spheres=True,
                                    name=f"live:drops:{i}", pickable=False, reset_camera=False)
            self._live_drop_actors = i + 1

    @property
    def live_active(self) -> bool:
        return self.current[0] == "live"

    def show_live(self, frame, key: str = "", cmap: str = "jet", levels: int = 20,
                  auto_range: bool = True, vmin: float = 0.0, vmax: float = 1.0,
                  node_values: bool = True, draw_mesh: bool = False, banded: bool = False):
        """Draw / refresh contours of a LiveFrame. Returns False when nothing can be shown.

        key "*" draws every published field side by side (one tile and colour bar per field)."""
        from ..core import live_fields
        if key == LIVE_ALL:
            return self._show_live_all(frame, cmap=cmap, levels=levels, node_values=node_values,
                                       draw_mesh=draw_mesh, banded=banded)
        keys = live_fields.display_keys(frame)
        if not key or key not in dict(keys):
            key = keys[0][0] if keys else ""
        params = dict(key=key, cmap=cmap, levels=levels, auto_range=auto_range, vmin=vmin, vmax=vmax,
                      node_values=node_values, draw_mesh=draw_mesh, banded=banded)
        rebuild = (frame.geometry_changed or self.current != ("live", params) or not self._live_items
                   or set(self._live_items) != {n for n, s in frame.surfaces.items() if s.n_faces})
        self._live_frame = frame
        values = {}
        for name, surf in frame.surfaces.items():
            arr = live_fields.display_values(surf, key) if key and surf.n_faces else None
            if arr is not None:
                values[name] = arr
        if not values:
            if not self.live_active:
                return False
            self.plotter.add_text(f"Live: iteration {frame.time_index} (no data on the selected surfaces)",
                                  position="upper_right", font_size=8, color=self.text_color, name="timetext")
            self.plotter.render()
            return False
        if auto_range:
            lo = min(float(np.nanmin(a)) for a in values.values())
            hi = max(float(np.nanmax(a)) for a in values.values())
        else:
            lo, hi = vmin, vmax
        if not hi > lo:
            hi = lo + max(abs(lo) * 1e-6, 1e-12)
        label = dict(keys).get(key, key)
        if rebuild:
            first_time = not self.live_active
            cam = self._reset_scene()
            self.current = ("live", params)
            self._live_items = {}
            self._live_offsets = (np.zeros(3),)
            self._live_drop_actors = 0
            n_colors = max(2, int(levels)) if banded else 256
            first = True
            for name, arr in values.items():
                cells = live_fields.to_polydata(frame.surfaces[name])
                cells.cell_data["_live"] = arr
                ds = cells.cell_data_to_point_data() if node_values else cells
                actor = self.plotter.add_mesh(
                    ds, scalars="_live", cmap=cmap, clim=(lo, hi), n_colors=n_colors,
                    show_edges=draw_mesh, edge_color="#404040", line_width=0.4, show_scalar_bar=first,
                    interpolate_before_map=True, scalar_bar_args=self._scalar_bar_args(label, min(levels + 1, 11)),
                    preference="point" if node_values else "cell", name=f"live:{name}")
                self._register(actor, name, ds, "_live", label)
                self._live_items[name] = (cells, ds, actor)
                first = False
            self.plotter.add_text(f"Live contours of {label}", position="lower_right", font_size=9,
                                  color=self.text_color, name="title")
            self._draw_live_droplets()
            if cam is None or first_time or self._fresh:
                self._fresh = False
                b = self.plotter.renderer.ComputeVisiblePropBounds()
                span = [b[1] - b[0], b[3] - b[2], b[5] - b[4]]
                flat = min(range(3), key=lambda i: span[i])
                if span[flat] <= 1e-9 * max(max(span), 1e-30):
                    (self.plotter.view_yz, self.plotter.view_xz, self.plotter.view_xy)[flat]()
                else:
                    self._iso()
                self.fit(render=False)
            else:
                self.plotter.camera_position = cam
        else:
            for name, arr in values.items():
                cells, ds, actor = self._live_items[name]
                cells.cell_data["_live"] = arr
                if node_values:
                    ds.point_data["_live"] = cells.cell_data_to_point_data().point_data["_live"]
                actor.mapper.scalar_range = (lo, hi)
        self.plotter.add_text(f"Live: iteration {frame.time_index}", position="upper_right",
                              font_size=8, color=self.text_color, name="timetext")
        self.plotter.render()
        return True

    def _show_live_all(self, frame, cmap: str = "jet", levels: int = 20, node_values: bool = True,
                       draw_mesh: bool = False, banded: bool = False):
        """Every published field of the live surface at once: copies of the surface laid out next
        to each other, each coloured by its own field with its own range and colour bar."""
        from ..core import live_fields
        labels = dict(live_fields.display_keys(frame))
        keys = [k for k in labels if ":" not in k]
        surfaces = {n: s for n, s in frame.surfaces.items() if s.n_faces}
        params = dict(key=LIVE_ALL, cmap=cmap, levels=levels, node_values=node_values,
                      draw_mesh=draw_mesh, banded=banded)
        values = {(k, n): live_fields.display_values(s, k) for k in keys for n, s in surfaces.items()}
        values = {kn: a for kn, a in values.items() if a is not None}
        keys = [k for k in keys if any(kn[0] == k for kn in values)]
        if not keys:
            if not self.live_active:
                return False
            self.plotter.add_text(f"Live: iteration {frame.time_index} (no data on the selected surfaces)",
                                  position="upper_right", font_size=8, color=self.text_color, name="timetext")
            self.plotter.render()
            return False
        ranges = {}
        for k in keys:
            arrs = [a for kn, a in values.items() if kn[0] == k]
            lo = min(float(np.nanmin(a)) for a in arrs)
            hi = max(float(np.nanmax(a)) for a in arrs)
            ranges[k] = (lo, hi if hi > lo else lo + max(abs(lo) * 1e-6, 1e-12))
        rebuild = (frame.geometry_changed or self.current != ("live", params)
                   or set(self._live_items) != set(values))
        self._live_frame = frame
        if rebuild:
            first_time = not self.live_active
            cam = self._reset_scene()
            self.current = ("live", params)
            self._live_items = {}
            pts = np.concatenate([np.asarray(s.points, dtype=float) for s in surfaces.values()])
            lo_b, hi_b = pts.min(axis=0), pts.max(axis=0)
            span = hi_b - lo_b
            flat = int(np.argmin(span))
            planar = span[flat] <= 1e-6 * max(float(span.max()), 1e-30)
            # tiles side by side across the surface (planar: along its shorter in-plane direction)
            axis = min((i for i in range(3) if i != flat), key=lambda i: span[i]) if planar else flat
            step = 1.2 * (span[axis] if span[axis] > 0 else float(span.max()) or 1.0)
            n_colors = max(2, int(levels)) if banded else 256
            n = len(keys)
            h = 0.86 / n
            offsets = []
            self._live_drop_actors = 0
            for i, k in enumerate(keys):
                off = np.zeros(3)
                off[axis] = -i * step                     # first field on top / at the front
                offsets.append(off.copy())
                lo, hi = ranges[k]
                first = True
                for name in surfaces:
                    arr = values.get((k, name))
                    if arr is None:
                        continue
                    cells = live_fields.to_polydata(frame.surfaces[name])
                    cells.points = np.asarray(cells.points) + off
                    cells.cell_data["_live"] = arr
                    ds = cells.cell_data_to_point_data() if node_values else cells
                    bar = dict(title=labels.get(k, k), vertical=True, position_x=0.012,
                               position_y=0.07 + (n - 1 - i) * h, width=0.045, height=h * 0.78,
                               n_labels=5, fmt="%.3e", color=self.text_color, title_font_size=12,
                               label_font_size=10, shadow=False, font_family="arial")
                    actor = self.plotter.add_mesh(
                        ds, scalars="_live", cmap=cmap, clim=(lo, hi), n_colors=n_colors,
                        show_edges=draw_mesh, edge_color="#404040", line_width=0.4, show_scalar_bar=first,
                        interpolate_before_map=True, scalar_bar_args=bar,
                        preference="point" if node_values else "cell", name=f"live:{k}:{name}")
                    self._register(actor, name, ds, "_live", labels.get(k, k))
                    self._live_items[(k, name)] = (cells, ds, actor)
                    first = False
                anchor = lo_b + off
                anchor[axis] += span[axis]
                self.plotter.add_point_labels([anchor], [labels.get(k, k)], name=f"livelabel:{k}",
                                              font_size=13, text_color=self.text_color, shape=None,
                                              show_points=False, always_visible=True)
            self.plotter.add_text("Live contours: " + ", ".join(labels.get(k, k) for k in keys),
                                  position="lower_right", font_size=9, color=self.text_color, name="title")
            self._live_offsets = tuple(offsets) or (np.zeros(3),)
            self._draw_live_droplets()
            if cam is None or first_time or self._fresh:
                self._fresh = False
                if planar:
                    (self.plotter.view_yz, self.plotter.view_xz, self.plotter.view_xy)[flat]()
                else:
                    self._iso()
                self.fit(render=False)
            else:
                self.plotter.camera_position = cam
        else:
            for (k, name), arr in values.items():
                cells, ds, actor = self._live_items[(k, name)]
                cells.cell_data["_live"] = arr
                if node_values:
                    ds.point_data["_live"] = cells.cell_data_to_point_data().point_data["_live"]
                actor.mapper.scalar_range = ranges[k]
        self.plotter.add_text(f"Live: iteration {frame.time_index}", position="upper_right",
                              font_size=8, color=self.text_color, name="timetext")
        self.plotter.render()
        return True

    def set_particles(self, options):
        self.particle_options = dict(options)
        if options.get("overlay", True):
            self.redraw()
        else:
            self.show_particles()

    def show_particles(self):
        self.current = ("particles", {})
        cam = self._reset_scene()
        if self.data is not None:
            for name, patch in self.data.patches.items():
                self.plotter.add_mesh(patch, color="#aab4bf", opacity=0.12,
                                      name=f"particle-context-{name}", pickable=False)
        self._finish(cam, "Lagrangian parcels (one point represents a parcel)")

    def _draw_particles(self):
        opts = self.particle_options
        if not opts.get("enabled") or self.data is None:
            return
        from .particle_display import particle_points
        count = 0
        for name, cloud in self.data.clouds.items():
            if opts.get("cloud", "All clouds") not in ("All clouds", name):
                continue
            points, label = particle_points(cloud, opts.get("color", "Solid color"),
                                             opts.get("stride", 1))
            if not points.n_points:
                continue
            args = dict(style="points", point_size=opts.get("size", 6),
                        render_points_as_spheres=True, name=f"particles-{name}", pickable=False)
            if label:
                args.update(scalars="_particle_color", cmap="plasma",
                            scalar_bar_args={"title": "Particles\n" + label, "title_font_size": 10,
                                             "label_font_size": 9, "fmt": "%.4g",
                                             "vertical": True, "position_x": 0.86,
                                             "position_y": 0.15, "height": 0.65, "width": 0.08})
            else:
                args.update(color="#ffdf00")
            self.plotter.add_mesh(points, **args)
            count += points.n_points
        self.plotter.add_text(f"Displayed parcels: {count}", position="lower_left",
                              font_size=9, color=self.text_color, name="particle-count")

    def show_ignition(self, ignition):
        from .ignition_display import ignition_surface
        surface = ignition_surface(ignition)
        self.current = ("ignition", {"ignition": copy.deepcopy(ignition)})
        cam = self._reset_scene()
        if self.data is not None:
            for name, patch in self.data.patches.items():
                self.plotter.add_mesh(patch, color="#aab4bf", opacity=0.12,
                                      name=f"ignition-context-{name}", pickable=False)
        self.plotter.add_mesh(surface, color="#ff5722", opacity=0.55,
                              name="ignition-region", pickable=False)
        self._finish(cam, f"Ignition region: {ignition.shape} (coordinates in m)")
        self.plotter.reset_camera()
        self.plotter.render()

    def show_injections(self, injections):
        from ..core.injection_display import injection_vectors
        prepared = [(j, injection_vectors(j)) for j in injections]
        self.current = ("injections", {"injections": copy.deepcopy(injections)})
        cam = self._reset_scene()
        length = max(self.data.length_scale() * 0.12, 1e-9) if self.data else 0.1
        if self.data is not None:
            for name, patch in self.data.patches.items():
                self.plotter.add_mesh(patch, color="#aab4bf", opacity=0.15,
                                      name=f"injection-context-{name}", pickable=False)
        points, labels = [], []
        for index, (inj, (position, axis, rings)) in enumerate(prepared):
            self.plotter.add_mesh(pv.Arrow(start=position, direction=axis, scale=length, tip_radius=0.045, shaft_radius=0.012),
                                  color="#ffc107", name=f"injection-{index}-axis", pickable=False)
            for ring, vectors in rings.items():
                cloud = pv.PolyData(np.repeat(position[None, :], len(vectors), axis=0))
                cloud["direction"] = vectors
                arrows = cloud.glyph(orient="direction", scale=False, factor=length,
                                     geom=pv.Arrow(tip_radius=0.025, shaft_radius=0.006, tip_length=0.18))
                self.plotter.add_mesh(arrows, color="#ef5350" if ring == "outer" else "#00acc1",
                                      name=f"injection-{index}-{ring}", pickable=False)
            points.append(position)
            labels.append(f"{inj.name} | inner {inj.inner_angle:g} / outer {inj.outer_angle:g} deg")
        if points:
            self.plotter.add_point_labels(np.asarray(points), labels, point_color="#ff5722",
                point_size=10, font_size=12, always_visible=True, name="injection-labels")
        self._finish(cam, "Injection geometry: yellow axis / red outer cone / cyan inner cone (half angles)")
        self.plotter.reset_camera()
        self.plotter.render()

    def _edge_2d(self, ds):
        """Mid-plane trace of a boundary patch of a 2D (one cell thick) mesh."""
        try:
            b = self.data.bounds()
            zc = 0.5 * (b[4] + b[5])
            cut = ds.slice(normal="z", origin=(0.0, 0.0, zc))
            return cut if cut.n_points else None
        except Exception:  # noqa: BLE001
            return None

    def _register(self, actor, name, ds, scalars=None, label=""):
        self._actor_info[id(actor)] = (name, ds, scalars, label)

    def show_mesh(self, surfaces: list[str] | None = None, edges: bool = True,
                  faces: bool = True, title: str = "Mesh"):
        self.current = ("mesh", dict(surfaces=surfaces, edges=edges, faces=faces, title=title))
        cam = self._reset_scene()
        if self.data is None:
            self._placeholder()
            self.plotter.render()
            return
        names = surfaces if surfaces is not None else self.surface_names(include_interior=True)
        two_d = self.is_2d()
        for n in names:
            ds = self.get_surface(n)
            if ds is None or ds.n_cells == 0:
                continue
            kind = self.surface_kind(n)
            col = ZONE_COLORS.get(kind, "#c9c9c9")
            if n in self.highlighted:
                col = HIGHLIGHT
            if two_d and n != "interior" and n in self.data.patches:
                edge = self._edge_2d(ds)
                if edge is not None:
                    w = 5 if n in self.highlighted else 3
                    a = self.plotter.add_mesh(edge, color=col if kind != "wall" or
                                              n in self.highlighted else "#202020",
                                              line_width=w, name=f"s:{n}",
                                              render_lines_as_tubes=False)
                    self._register(a, n, ds)
                continue
            if kind == "line":
                a = self.plotter.add_mesh(ds, color=col, line_width=3, name=f"s:{n}")
            else:
                a = self.plotter.add_mesh(
                    ds, color=col, show_edges=edges,
                    edge_color=_darker(col, 0.6 if n in self.highlighted else 0.35),
                    line_width=0.6, style="surface" if faces else "wireframe",
                    opacity=1.0 if faces else 1.0, name=f"s:{n}", smooth_shading=False,
                    pickable=True)
            self._register(a, n, ds)
        self._finish(cam, title)

    def _surface_values(self, key: str, names, node_values: bool):
        out = []
        for n in names:
            ds = self.get_surface(n)
            if ds is None or ds.n_cells == 0 and ds.n_points == 0:
                continue
            arr, is_point = compute(ds, key, self.ctx, point_data=node_values)
            out.append((n, ds, arr, is_point))
        return out

    def global_range(self, key: str, node_values: bool = False):
        """Range of the quantity over all cells of the domain (MSH 'Global Range').
        Wall-only quantities (y+, wall heat flux) use the boundary values."""
        d = self.data
        vals = []
        if d.internal is not None:
            arr, _ = compute(d.internal, key, self.ctx, point_data=node_values)
            if arr is not None and arr.size and np.nanmax(np.abs(arr)) > 0:
                vals += [np.nanmin(arr), np.nanmax(arr)]
        if not vals:
            for n, ds in d.patches.items():
                if self.zone_types.get(n) == "empty":
                    continue
                arr, _ = compute(ds, key, self.ctx, point_data=False)
                if arr is not None and arr.size:
                    vals += [np.nanmin(arr), np.nanmax(arr)]
        if not vals:
            return 0.0, 1.0
        return float(min(vals)), float(max(vals))

    def _scalar_bar_args(self, title: str, n_labels: int = 11, fmt_s: str = "%.3e"):
        self.plotter.add_text(title, position=(12, self.plotter.window_size[1] - 26),
                              font_size=9, color=self.text_color, name="cbar_title")
        return dict(title="", vertical=True, position_x=0.012, position_y=0.22,
                    width=0.05, height=0.70, n_labels=n_labels, fmt=fmt_s,
                    color=self.text_color, title_font_size=1, label_font_size=11,
                    shadow=False, font_family="arial")

    def show_contours(self, key: str, surfaces: list[str], levels: int = 20,
                      filled: bool = True, node_values: bool = True, auto_range: bool = True,
                      vmin: float = 0.0, vmax: float = 1.0, cmap: str = "jet",
                      global_range: bool = True, draw_mesh: bool = False, banded: bool = True,
                      surface_lic: bool = False):
        self.current = ("contour", dict(key=key, surfaces=surfaces, levels=levels, filled=filled,
                                        node_values=node_values, auto_range=auto_range,
                                        vmin=vmin, vmax=vmax, cmap=cmap,
                                        global_range=global_range, draw_mesh=draw_mesh,
                                        banded=banded, surface_lic=surface_lic))
        cam = self._reset_scene()
        if self.data is None:
            self._placeholder()
            return
        q = quantity(key)
        label = f"{q[2]} [{q[3]}]" if q and q[3] else (q[2] if q else key)
        vals = [v for v in self._surface_values(key, surfaces, node_values) if v[2] is not None]
        if not vals:
            self.message.emit(f"Contours: '{label}' is not available on the selected surfaces.")
            self._finish(cam, "")
            return
        if auto_range:
            if global_range:
                lo, hi = self.global_range(key, node_values)
            else:
                lo = min(float(np.nanmin(a)) for _, _, a, _ in vals)
                hi = max(float(np.nanmax(a)) for _, _, a, _ in vals)
        else:
            lo, hi = vmin, vmax
        if hi <= lo:
            hi = lo + max(abs(lo) * 1e-6, 1e-12)
        n_colors = max(2, int(levels)) if banded else 256
        first = True
        for n, ds, arr, is_point in vals:
            ds = ds.copy(deep=False)
            arr_name = "_contour"
            if is_point:
                ds.point_data[arr_name] = arr
            else:
                ds.cell_data[arr_name] = arr
            lic_ready = False
            if surface_lic and filled:
                from .surface_lic import lic_surface
                try:
                    ds = lic_surface(ds)
                    lic_ready = True
                except ValueError as exc:
                    self.message.emit(f"Surface LIC ({n}): {exc} Showing regular contours.")
            if self.surface_kind(n) == "line":
                a = self.plotter.add_mesh(ds, scalars=arr_name, cmap=cmap, clim=(lo, hi),
                                          line_width=4, n_colors=n_colors,
                                          show_scalar_bar=first,
                                          scalar_bar_args=self._scalar_bar_args(label))
            elif filled:
                a = self.plotter.add_mesh(ds, scalars=arr_name, cmap=cmap, clim=(lo, hi),
                                          n_colors=n_colors, show_edges=draw_mesh,
                                          edge_color="#404040", line_width=0.4,
                                          show_scalar_bar=first, interpolate_before_map=True,
                                          scalar_bar_args=self._scalar_bar_args(
                                              label, min(levels + 1, 11)),
                                          preference="point" if is_point else "cell")
            else:
                if not is_point:
                    ds = ds.cell_data_to_point_data()
                try:
                    iso = ds.contour(isosurfaces=np.linspace(lo, hi, max(2, levels)),
                                     scalars=arr_name)
                except Exception:  # noqa: BLE001
                    iso = None
                self.plotter.add_mesh(ds, color="white", opacity=0.15, name=f"bg:{n}")
                if iso is not None and iso.n_points:
                    a = self.plotter.add_mesh(iso, scalars=arr_name, cmap=cmap, clim=(lo, hi),
                                              line_width=2, n_colors=n_colors,
                                              show_scalar_bar=first,
                                              scalar_bar_args=self._scalar_bar_args(label))
                else:
                    a = None
            if a is not None:
                if lic_ready:
                    from .surface_lic import apply_surface_lic
                    try:
                        apply_surface_lic(a, ds, self.plotter.render_window)
                    except ValueError as exc:
                        self.message.emit(f"Surface LIC ({n}): {exc} Showing regular contours.")
                self._register(a, n, ds, arr_name, label)
            first = False
        # Contours contain only the selected surfaces, without domain outlines.
        self._finish(cam, f"Contours of {label}")

    def _outline(self):
        """Faint feature edges of all walls to give context (like MSH)."""
        for n, ds in self.data.patches.items():
            if self.zone_types.get(n) == "empty":
                continue
            try:
                fe = ds.extract_feature_edges(boundary_edges=True, feature_edges=True,
                                              manifold_edges=False, feature_angle=40)
                if fe.n_points:
                    self.plotter.add_mesh(fe, color="#6a6a6a", line_width=1, pickable=False)
            except Exception:  # noqa: BLE001
                pass

    def show_vectors(self, surfaces: list[str], scale: float = 1.0, skip: int = 0,
                     color_key: str = "velocity-magnitude", cmap: str = "jet",
                     levels: int = 20, auto_range: bool = True, vmin=0.0, vmax=1.0):
        self.current = ("vector", dict(surfaces=surfaces, scale=scale, skip=skip,
                                       color_key=color_key, cmap=cmap, levels=levels,
                                       auto_range=auto_range, vmin=vmin, vmax=vmax))
        cam = self._reset_scene()
        if self.data is None:
            return
        q = quantity(color_key)
        label = f"{q[2]} [{q[3]}]" if q and q[3] else (q[2] if q else color_key)
        L = self.data.length_scale()
        pts_all = []
        for n in surfaces:
            ds = self.get_surface(n)
            if ds is None or ds.n_cells == 0:
                continue
            if self.surface_kind(n) == "line":
                pts = ds
            else:
                pts = ds.cell_centers()
                for k in ds.cell_data.keys():
                    pts.point_data[k] = ds.cell_data[k]
            if "U" not in pts.point_data:
                continue
            if skip > 0:
                pts = pts.extract_points(np.arange(0, pts.n_points, skip + 1),
                                         adjacent_cells=False, include_cells=False)
            pts_all.append((n, pts))
        if not pts_all:
            self.message.emit("Vectors: no velocity data on the selected surfaces.")
            self._finish(cam, "")
            return
        umax = max(float(np.nanmax(np.linalg.norm(p.point_data["U"], axis=1)))
                   for _, p in pts_all) or 1.0
        # arrow length of the fastest vector ~ 2 x typical spacing of the vector origins
        hs = []
        for n in surfaces:
            ds = self.get_surface(n)
            if ds is None or ds.n_cells == 0 or self.surface_kind(n) == "line":
                continue
            try:
                area = float(ds.compute_cell_sizes(length=False, volume=False)
                             .cell_data["Area"].sum())
                hs.append(math.sqrt(max(area, 1e-300) / ds.n_cells))
            except Exception:  # noqa: BLE001
                pass
        h = (min(hs) if hs else 0.02 * L) * (skip + 1) ** 0.5
        factor = 2.0 * h / umax * scale
        vals = []
        for n, p in pts_all:
            arr, _ = compute(p, color_key, self.ctx, point_data=True)
            if arr is None:
                arr = np.linalg.norm(p.point_data["U"], axis=1)
            vals.append(arr)
        if auto_range:
            lo = min(float(np.nanmin(a)) for a in vals)
            hi = max(float(np.nanmax(a)) for a in vals)
        else:
            lo, hi = vmin, vmax
        if hi <= lo:
            hi = lo + 1e-12
        first = True
        for (n, p), arr in zip(pts_all, vals):
            p = p.copy()
            p.point_data["_c"] = arr
            p.set_active_vectors("U")
            gl = p.glyph(orient="U", scale="U", factor=factor,
                         geom=pv.Arrow(tip_length=0.3, tip_radius=0.12, shaft_radius=0.035))
            a = self.plotter.add_mesh(gl, scalars="_c", cmap=cmap, clim=(lo, hi),
                                      n_colors=max(2, levels), show_scalar_bar=first,
                                      scalar_bar_args=self._scalar_bar_args(label))
            self._register(a, n, gl, "_c", label)
            first = False
        self._outline_context(surfaces)
        self._finish(cam, f"Velocity Vectors Colored By {label}")

    def _outline_context(self, surfaces):
        if self.data is None:
            return
        if self.is_2d():
            ds = self.get_surface("interior")
            if ds is not None:
                fe = ds.extract_feature_edges(boundary_edges=True, feature_edges=False,
                                              manifold_edges=False)
                self.plotter.add_mesh(fe, color="#555555", line_width=1, pickable=False)
        else:
            self._outline()

    def show_pathlines(self, release: list[str], n_points: int = 150,
                       color_key: str = "velocity-magnitude", cmap: str = "jet",
                       max_steps: int = 2000, line_width: float = 2.0, levels: int = 20):
        self.current = ("pathline", dict(release=release, n_points=n_points,
                                         color_key=color_key, cmap=cmap, max_steps=max_steps,
                                         line_width=line_width, levels=levels))
        cam = self._reset_scene()
        d = self.data
        if d is None or d.internal is None or "U" not in d.internal.point_data:
            self.message.emit("Pathlines need a velocity field (initialize or calculate first).")
            return
        seeds = []
        for n in release:
            ds = self.get_surface(n)
            if ds is None or ds.n_cells == 0:
                continue
            c = ds.cell_centers().points
            seeds.append(c)
        if not seeds:
            self.message.emit("Pathlines: select at least one release surface.")
            return
        pts = np.vstack(seeds)
        if len(pts) > n_points:
            idx = np.linspace(0, len(pts) - 1, n_points).astype(int)
            pts = pts[idx]
        # move the seeds slightly inside the domain
        centre = np.array(d.internal.center)
        pts = pts + 1e-3 * (centre - pts)
        src = pv.PolyData(pts)
        L = d.length_scale()
        try:
            sl = d.internal.streamlines_from_source(
                src, vectors="U", integration_direction="forward", max_steps=max_steps,
                initial_step_length=0.2, step_unit="cl", max_length=20 * L,
                surface_streamlines=False)
        except Exception as exc:  # noqa: BLE001
            self.message.emit(f"Pathlines failed: {exc}")
            return
        q = quantity(color_key)
        label = f"{q[2]} [{q[3]}]" if q and q[3] else (q[2] if q else color_key)
        if sl.n_points == 0:
            self.message.emit("Pathlines: no lines could be traced from the release surfaces.")
        else:
            arr, _ = compute(sl, color_key, self.ctx, point_data=True)
            if arr is None:
                arr = np.linalg.norm(sl.point_data["U"], axis=1)
            sl.point_data["_c"] = arr
            a = self.plotter.add_mesh(sl, scalars="_c", cmap=cmap, line_width=line_width,
                                      n_colors=max(2, levels),
                                      scalar_bar_args=self._scalar_bar_args(label))
            self._register(a, "pathlines", sl, "_c", label)
        self._outline_context(release)
        self._finish(cam, f"Pathlines Colored by {label}")

    # -------------------------------------------------------------- #
    def highlight(self, names: set[str]):
        self.highlighted = set(names)
        if self.current[0] == "mesh":
            self.redraw()

    def toggle_edges(self):
        if self.current[0] == "mesh":
            p = dict(self.current[1])
            p["edges"] = not p.get("edges", True)
            self.show_mesh(**p)
        elif self.current[0] == "contour":
            p = dict(self.current[1])
            p["draw_mesh"] = not p.get("draw_mesh", False)
            self.show_contours(**p)

    def view(self, key: str):
        p = self.plotter
        {"iso": self._iso, "+x": p.view_yz, "-x": lambda: p.view_yz(negative=True),
         "+y": p.view_xz, "-y": lambda: p.view_xz(negative=True), "+z": p.view_xy,
         "-z": lambda: p.view_xy(negative=True)}[key]()
        self.fit()

    def _iso(self):
        """Isometric view with +Y up (MSH convention)."""
        p = self.plotter
        b = p.renderer.ComputeVisiblePropBounds()
        if b[0] > b[1]:
            p.view_isometric()
            return
        c = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
        d = max(b[1] - b[0], b[3] - b[2], b[5] - b[4], 1e-9) * 3
        p.camera_position = [tuple(c + d * np.array([1.0, 0.8, 1.2])), tuple(c), (0, 1, 0)]

    def fit(self, render: bool = True):
        """Tight fit of the visible geometry (parallel projection)."""
        p = self.plotter
        p.reset_camera()
        try:
            b = p.renderer.ComputeVisiblePropBounds()
            if b[0] > b[1]:
                return
            cam = p.camera
            vup = np.asarray(cam.up, dtype=float)
            vdir = np.asarray(cam.direction, dtype=float)
            right = np.cross(vdir, vup)
            right /= max(np.linalg.norm(right), 1e-30)
            vup = np.cross(right, vdir)
            corners = np.array([[x, y, z] for x in b[:2] for y in b[2:4] for z in b[4:]])
            c = corners.mean(axis=0)
            h = np.ptp(corners @ vup)
            w = np.ptp(corners @ right)
            width, height = p.window_size
            aspect = max(width, 1) / max(height, 1)
            # keep ~13 % of the width free on the left for the colour map
            frac = 0.85
            scale = 0.5 * max(h / 0.9, w / (aspect * frac)) * 1.04
            if scale > 0:
                cam.parallel_scale = scale
                fp = np.asarray(cam.focal_point)
                shift = c - fp
                shift -= vdir * (shift @ vdir)
                # move the geometry to the right of the colour map
                shift -= right * (0.5 * (1 - frac) * 2 * scale * aspect)
                cam.focal_point = tuple(fp + shift)
                cam.position = tuple(np.asarray(cam.position) + shift)
        except Exception:  # noqa: BLE001
            pass
        if render:
            p.render()

    def save_picture(self, path: str, scale: int = 2):
        self.plotter.screenshot(path, scale=scale)

    def _save_picture_dialog(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Save Picture", "picture.png",
                                              "PNG (*.png);;JPEG (*.jpg)")
        if path:
            self.save_picture(path)
            self.message.emit(f"Picture saved: {path}")

    # -------------------------------------------------------------- #
    # probing (right click)
    # -------------------------------------------------------------- #
    def _rb_press(self, obj, ev):
        self._press_pos = self.plotter.iren.get_event_position()

    def _rb_release(self, obj, ev):
        if self._press_pos is None:
            return
        pos = self.plotter.iren.get_event_position()
        moved = abs(pos[0] - self._press_pos[0]) + abs(pos[1] - self._press_pos[1])
        self._press_pos = None
        if moved > 4:
            return
        self.probe(pos)

    def probe(self, pos):
        import vtk
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.0005)
        if not picker.Pick(pos[0], pos[1], 0, self.plotter.renderer):
            return
        actor = picker.GetActor()
        if actor is None:
            return
        info = None
        for a in self.plotter.renderer.actors.values():
            if a is actor or getattr(a, "GetAddressAsString", None) and \
                    a.GetAddressAsString("vtkObject") == actor.GetAddressAsString("vtkObject"):
                info = self._actor_info.get(id(a))
                break
        xyz = picker.GetPickPosition()
        msg = f"Probe at ({xyz[0]:.5g}, {xyz[1]:.5g}, {xyz[2]:.5g})"
        if info:
            name, ds, scalars, label = info
            msg += f"  zone: {name}"
            cid = picker.GetCellId()
            if scalars and cid >= 0:
                try:
                    if scalars in ds.cell_data:
                        val = ds.cell_data[scalars][cid]
                    else:
                        cell = ds.get_cell(cid)
                        ids = cell.point_ids
                        val = float(np.mean(ds.point_data[scalars][ids]))
                    msg += f"   {label} = {float(val):.6g}"
                except Exception:  # noqa: BLE001
                    pass
        self.message.emit(msg)
