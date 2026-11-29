"""PyQt5 içine gömülü VTK 3B görüntüleyici."""
from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
import vtk
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QFrame, QVBoxLayout
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor

from .vtk_utils import body_actors, polydata_from_arrays, set_view, setup_lights


class Viewer3D(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.vtk_widget = QVTKRenderWindowInteractor(self)
        lay.addWidget(self.vtk_widget)
        self.ren = vtk.vtkRenderer()
        self.ren.GradientBackgroundOn()
        self.ren.SetBackground(0.80, 0.84, 0.90)
        self.ren.SetBackground2(0.97, 0.97, 0.98)
        rw = self.vtk_widget.GetRenderWindow()
        rw.AddRenderer(self.ren)
        try:
            rw.SetMultiSamples(4)
        except Exception:
            pass
        self.iren = rw.GetInteractor()
        self.iren.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera())
        setup_lights(self.ren)

        axes = vtk.vtkAxesActor()
        axes.SetTotalLength(1, 1, 1)
        for cap, txt in ((axes.GetXAxisCaptionActor2D(), "x (akış)"), (axes.GetYAxisCaptionActor2D(), "y"),
                         (axes.GetZAxisCaptionActor2D(), "z")):
            cap.GetCaptionTextProperty().SetColor(0.1, 0.1, 0.15)
            cap.GetCaptionTextProperty().ShadowOff()
        axes.SetXAxisLabelText("x")
        self.axes_widget = vtk.vtkOrientationMarkerWidget()
        self.axes_widget.SetOrientationMarker(axes)
        self.axes_widget.SetInteractor(self.iren)
        self.axes_widget.SetViewport(0.0, 0.0, 0.16, 0.22)
        self.axes_widget.SetEnabled(1)
        self.axes_widget.InteractiveOff()

        self._actors: Dict[str, list] = {}
        self._visible: Dict[str, bool] = {}
        self._edges = True
        self._first = True
        self.iren.Initialize()

    # ------------------------------------------------------------------------------
    def set_meshes(self, meshes: Dict[str, Tuple[np.ndarray, np.ndarray]], reset_camera: bool = False) -> None:
        for acts in self._actors.values():
            for a in acts:
                self.ren.RemoveActor(a)
        self._actors.clear()
        for body, (pts, tris) in meshes.items():
            if pts is None or len(tris) == 0:
                continue
            acts = body_actors(polydata_from_arrays(pts, tris), body, edges=True)
            vis = self._visible.get(body, body in ("hardware", "nozzle"))
            for i, a in enumerate(acts):
                a.SetVisibility(vis and (i == 0 or self._edges))
                self.ren.AddActor(a)
            self._actors[body] = acts
            self._visible.setdefault(body, vis)
        if self._first or reset_camera:
            set_view(self.ren, "iso")
            self._first = False
        self.ren.ResetCameraClippingRange()
        self.vtk_widget.GetRenderWindow().Render()

    def set_body_visible(self, body: str, visible: bool) -> None:
        self._visible[body] = visible
        for i, a in enumerate(self._actors.get(body, [])):
            a.SetVisibility(visible and (i == 0 or self._edges))
        self.vtk_widget.GetRenderWindow().Render()

    def set_edges(self, on: bool) -> None:
        self._edges = on
        for body, acts in self._actors.items():
            for a in acts[1:]:
                a.SetVisibility(on and self._visible.get(body, False))
        self.vtk_widget.GetRenderWindow().Render()

    def view(self, name: str) -> None:
        set_view(self.ren, name)
        self.vtk_widget.GetRenderWindow().Render()

    def fit(self) -> None:
        self.ren.ResetCamera()
        self.vtk_widget.GetRenderWindow().Render()

    def screenshot(self, path: str, scale: int = 2) -> None:
        rw = self.vtk_widget.GetRenderWindow()
        rw.Render()
        w2i = vtk.vtkWindowToImageFilter()
        w2i.SetInput(rw)
        try:
            w2i.SetScale(scale)
        except Exception:
            pass
        w2i.ReadFrontBufferOff()
        w2i.Update()
        wr = vtk.vtkPNGWriter()
        wr.SetFileName(path)
        wr.SetInputConnection(w2i.GetOutputPort())
        wr.Write()

    def closeEvent(self, ev):  # pragma: no cover
        try:
            self.vtk_widget.Finalize()
        except Exception:
            pass
        super().closeEvent(ev)

    def keyPressEvent(self, ev):  # pragma: no cover
        if ev.key() == Qt.Key_F:
            self.fit()
        super().keyPressEvent(ev)
