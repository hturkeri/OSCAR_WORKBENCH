"""3D interactor whose zoom keeps the point under the mouse cursor in place.

The VTK trackball style zooms about the window centre. Here the wheel zooms about the cursor and a right-button
drag zooms about the point where the button was pressed (same behaviour as the polyMesher view).

The right button is handled here and not passed to VTK: with observers on it, the trackball style missed the release
and kept zooming with every later mouse move.
"""
from __future__ import annotations

import numpy as np
from pyvistaqt import QtInteractor
from PySide6.QtCore import Qt, QTimer, Signal

ZOOM_STEP = 1.15        # magnification per wheel notch (120 units of angleDelta)
DRAG_RATE = 10.0        # right drag: 1.1 ** DRAG_RATE from the window centre to its edge (VTK trackball rate)
CLICK_PX = 4            # a right press/release closer than this is a probe click, not a zoom


def scale_about(camera, point, factor: float):
    """Magnify the view by ``factor`` keeping world ``point`` at its screen position."""
    p = np.asarray(point, dtype=float)
    pos, fp = np.array(camera.GetPosition()), np.array(camera.GetFocalPoint())
    if camera.GetParallelProjection():
        d = fp - pos
        d /= np.linalg.norm(d)
        r = p - fp
        shift = (r - np.dot(r, d) * d) * (1.0 - 1.0 / factor)    # lateral only: the camera keeps its distance
        camera.SetFocalPoint(*(fp + shift))
        camera.SetPosition(*(pos + shift))
        camera.SetParallelScale(camera.GetParallelScale() / factor)
    else:
        camera.SetFocalPoint(*(p + (fp - p) / factor))
        camera.SetPosition(*(p + (pos - p) / factor))


def set_focus_depth(camera, point):
    """Move the rotation centre along the view axis to the depth of ``point`` (the image does not change)."""
    pos, fp = np.array(camera.GetPosition()), np.array(camera.GetFocalPoint())
    d = fp - pos
    n = np.linalg.norm(d)
    if n <= 0:
        return
    d /= n
    depth = float(np.dot(np.asarray(point, dtype=float) - pos, d))
    if depth > 1e-9 * n:
        camera.SetFocalPoint(*(pos + depth * d))


class CursorZoomInteractor(QtInteractor):
    right_clicked = Signal(object)      # display position (x, y) of a right click without a drag

    _zoom_pending = False       # camera changed, frame not drawn yet (the depth buffer is out of date)
    _anchor = None              # ((x, y), world point, on geometry) of the last wheel zoom
    _drag = None                # right drag: [press x, press y, last y, world point, on geometry, zooming]

    # ------------------------------------------------------------------ coordinates
    def _event_display(self, ev) -> tuple[float, float]:
        """Qt event position -> VTK display coordinates (origin bottom left, device pixels)."""
        q = ev.position()
        w, h = self.render_window.GetSize()
        return q.x() * w / max(self.width(), 1), h - 1 - q.y() * h / max(self.height(), 1)

    def _to_world(self, x, y, z) -> np.ndarray:
        ren = self.renderer
        ren.SetDisplayPoint(x, y, z)
        ren.DisplayToWorld()
        w = np.array(ren.GetWorldPoint())
        return w[:3] / w[3] if w[3] else w[:3]

    def world_at(self, x, y) -> tuple[np.ndarray, bool]:
        """World point under a display position: the drawn geometry if there is any, else the focal plane."""
        ren = self.renderer
        z = ren.GetZ(int(round(x)), int(round(y)))
        if 0.0 < z < 1.0:
            p = self._to_world(x, y, z)
            # the axes triad writes its own depths: accept only points that lie on the model
            b = np.array(ren.ComputeVisiblePropBounds()).reshape(3, 2)
            tol = 1e-3 * np.linalg.norm(b[:, 1] - b[:, 0])
            if np.all(p >= b[:, 0] - tol) and np.all(p <= b[:, 1] + tol):
                return p, True
        ren.SetWorldPoint(*ren.GetActiveCamera().GetFocalPoint(), 1.0)
        ren.WorldToDisplay()
        return self._to_world(x, y, ren.GetDisplayPoint()[2]), False

    # ------------------------------------------------------------------ zoom
    def _zoom_about(self, point, on_geometry, factor):
        cam = self.renderer.GetActiveCamera()
        scale_about(cam, point, factor)
        if on_geometry:
            set_focus_depth(cam, point)
        self.renderer.ResetCameraClippingRange()
        if not self._zoom_pending:          # several events in one event-loop pass give one frame
            self._zoom_pending = True
            QTimer.singleShot(0, self, self._draw_zoom)

    def _draw_zoom(self):
        if self._zoom_pending:
            self._zoom_pending = False
            self.render()

    def zoom_at(self, x, y, factor):
        """Zoom by ``factor`` (> 1 = in) about display position (x, y); that point stays under the cursor."""
        if not (self._zoom_pending and self._anchor and self._anchor[0] == (x, y)):
            self._draw_zoom()
            self._anchor = ((x, y), *self.world_at(x, y))
        self._zoom_about(self._anchor[1], self._anchor[2], factor)

    # ------------------------------------------------------------------ events
    def wheelEvent(self, ev):
        d = ev.angleDelta().y() or ev.angleDelta().x()
        if d:
            self.zoom_at(*self._event_display(ev), ZOOM_STEP ** (d / 120.0))
        ev.accept()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.RightButton:
            self._draw_zoom()
            x, y = self._event_display(ev)
            self._drag = [x, y, y, *self.world_at(x, y), False]
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._drag is None or not ev.buttons() & Qt.RightButton:
            super().mouseMoveEvent(ev)
            return
        x, y = self._event_display(ev)
        x0, y0, last, point, on_geometry, zooming = self._drag
        if not zooming and abs(x - x0) + abs(y - y0) <= CLICK_PX:
            return
        self._drag[2], self._drag[5] = y, True
        if y != last:
            half = max(self.render_window.GetSize()[1] / 2.0, 1.0)
            self._zoom_about(point, on_geometry, 1.1 ** (DRAG_RATE * (y - last) / half))

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.RightButton:
            drag, self._drag = self._drag, None
            if drag is not None and not drag[5]:
                self.right_clicked.emit((int(round(drag[0])), int(round(drag[1]))))
            ev.accept()
            return
        super().mouseReleaseEvent(ev)
