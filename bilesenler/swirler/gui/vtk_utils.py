"""numpy üçgen ağlarını VTK nesnelerine çeviren yardımcılar (GUI ve ekran dışı önizleme)."""
from __future__ import annotations

import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray

BODY_STYLE = {
    # gövde: (renk RGB 0–1, opaklık, metalik görünüm)
    "hardware": ((0.72, 0.74, 0.78), 1.0, True),
    "nozzle": ((0.85, 0.52, 0.18), 1.0, True),
    "liner": ((0.78, 0.66, 0.50), 1.0, True),
    "fluid_internal": ((0.25, 0.55, 0.95), 0.35, False),
    "fluid_cfd": ((0.25, 0.55, 0.95), 0.18, False),
}


def polydata_from_arrays(points: np.ndarray, tris: np.ndarray) -> vtk.vtkPolyData:
    pd = vtk.vtkPolyData()
    vp = vtk.vtkPoints()
    vp.SetData(numpy_to_vtk(np.ascontiguousarray(points, dtype=np.float64), deep=True))
    pd.SetPoints(vp)
    n = len(tris)
    cells = np.empty((n, 4), dtype=np.int64)
    cells[:, 0] = 3
    cells[:, 1:] = tris
    ca = vtk.vtkCellArray()
    ca.SetCells(n, numpy_to_vtkIdTypeArray(cells.ravel(), deep=True))
    pd.SetPolys(ca)
    clean = vtk.vtkCleanPolyData()
    clean.SetInputData(pd)
    clean.SetTolerance(1e-7)
    nrm = vtk.vtkPolyDataNormals()
    nrm.SetInputConnection(clean.GetOutputPort())
    nrm.SetFeatureAngle(35.0)
    nrm.SplittingOn()
    nrm.ConsistencyOff()
    nrm.AutoOrientNormalsOff()
    nrm.Update()
    out = vtk.vtkPolyData()
    out.DeepCopy(nrm.GetOutput())
    return out


def body_actors(pd: vtk.vtkPolyData, body: str, edges: bool = True):
    color, opacity, metallic = BODY_STYLE.get(body, ((0.8, 0.8, 0.8), 1.0, False))
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(pd)
    mapper.ScalarVisibilityOff()
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    prop.SetColor(*color)
    prop.SetOpacity(opacity)
    prop.SetInterpolationToPhong()
    if metallic:
        prop.SetSpecular(0.30)
        prop.SetSpecularPower(28)
        prop.SetDiffuse(0.78)
        prop.SetAmbient(0.14)
    else:
        prop.SetSpecular(0.15)
        prop.SetDiffuse(0.9)
    if opacity < 1.0:
        prop.BackfaceCullingOff()
    actors = [actor]
    if edges:
        fe = vtk.vtkFeatureEdges()
        fe.SetInputData(pd)
        fe.BoundaryEdgesOn()
        fe.FeatureEdgesOn()
        fe.SetFeatureAngle(32.0)
        fe.ManifoldEdgesOff()
        fe.NonManifoldEdgesOn()
        fe.ColoringOff()
        em = vtk.vtkPolyDataMapper()
        em.SetInputConnection(fe.GetOutputPort())
        ea = vtk.vtkActor()
        ea.SetMapper(em)
        ep = ea.GetProperty()
        ep.SetColor(0.12, 0.13, 0.16) if metallic else ep.SetColor(0.1, 0.3, 0.7)
        ep.SetLineWidth(1.2)
        ep.SetOpacity(1.0 if metallic else 0.5)
        ep.LightingOff()
        actors.append(ea)
    return actors


def setup_lights(ren: vtk.vtkRenderer) -> None:
    ren.RemoveAllLights()
    kit = vtk.vtkLightKit()
    kit.SetKeyLightIntensity(0.72)
    kit.SetKeyToFillRatio(2.2)
    kit.SetKeyToHeadRatio(2.6)
    kit.SetKeyToBackRatio(3.0)
    kit.AddLightsToRenderer(ren)


def set_view(ren: vtk.vtkRenderer, view: str = "iso") -> None:
    cam = ren.GetActiveCamera()
    cam.SetFocalPoint(0, 0, 0)
    if view == "iso":
        cam.SetPosition(-1.0, 0.9, 1.3)
        cam.SetViewUp(0, 1, 0)
    elif view == "front":  # yanma odasından (aşağı akım) bakış: −x yönüne
        cam.SetPosition(1, 0, 0)
        cam.SetViewUp(0, 1, 0)
    elif view == "back":
        cam.SetPosition(-1, 0, 0)
        cam.SetViewUp(0, 1, 0)
    elif view == "side":  # kesit düzlemine dik (z ekseni)
        cam.SetPosition(0, 0, 1)
        cam.SetViewUp(0, 1, 0)
    elif view == "top":
        cam.SetPosition(0, 1, 0)
        cam.SetViewUp(1, 0, 0)
    ren.ResetCamera()
    cam.Zoom(1.15)
    ren.ResetCameraClippingRange()


def render_offscreen(meshes: dict, path: str, size=(1200, 800), view: str = "iso",
                     background=((0.97, 0.97, 0.98), (0.80, 0.84, 0.90))) -> None:
    """meshes: {gövde_adı: (points, tris)} → PNG."""
    ren = vtk.vtkRenderer()
    ren.GradientBackgroundOn()
    ren.SetBackground(*background[1])
    ren.SetBackground2(*background[0])
    for body, (pts, tris) in meshes.items():
        if len(tris) == 0:
            continue
        for a in body_actors(polydata_from_arrays(pts, tris), body):
            ren.AddActor(a)
    setup_lights(ren)
    rw = vtk.vtkRenderWindow()
    rw.SetOffScreenRendering(1)
    rw.AddRenderer(ren)
    rw.SetSize(*size)
    rw.SetMultiSamples(8)
    set_view(ren, view)
    rw.Render()
    w2i = vtk.vtkWindowToImageFilter()
    w2i.SetInput(rw)
    w2i.Update()
    wr = vtk.vtkPNGWriter()
    wr.SetFileName(path)
    wr.SetInputConnection(w2i.GetOutputPort())
    wr.Write()
