"""VTK Surface LIC mapping over an existing scalar-colored surface actor."""
import numpy as np
import pyvista as pv


def lic_surface(dataset):
    surface = dataset.extract_surface() if not isinstance(dataset, pv.PolyData) else dataset.copy()
    if surface.GetNumberOfPolys() == 0:
        raise ValueError("Surface LIC needs a surface or plane, not a line or point.")
    if "U" not in surface.point_data:
        if "U" not in surface.cell_data:
            raise ValueError("Surface LIC needs the velocity field U on the selected surface.")
        surface = surface.cell_data_to_point_data(pass_cell_data=True)
    vectors = np.asarray(surface.point_data["U"])
    if vectors.shape != (surface.n_points, 3) or not np.isfinite(vectors).all():
        raise ValueError("Surface LIC requires finite three-component velocity vectors.")
    surface.set_active_vectors("U")
    return surface.triangulate().compute_normals(split_vertices=False, consistent_normals=True)


def apply_surface_lic(actor, surface, render_window):
    try:
        from vtkmodules.vtkRenderingLICOpenGL2 import vtkSurfaceLICMapper
    except ImportError as exc:
        raise ValueError("This VTK installation does not include Surface LIC.") from exc
    mapper = vtkSurfaceLICMapper()
    interface = mapper.GetLICInterface()
    render_window.Render()
    if not interface.IsSupported(render_window):
        raise ValueError("Surface LIC is not supported by the current graphics context.")
    previous = actor.GetMapper()
    mapper.SetInputData(surface)
    mapper.SetInputArrayToProcess(0, 0, 0, 0, "U")
    mapper.SetLookupTable(previous.GetLookupTable())
    mapper.SetScalarRange(previous.GetScalarRange())
    if "_contour" in surface.point_data:
        mapper.SetScalarModeToUsePointFieldData()
    else:
        mapper.SetScalarModeToUseCellFieldData()
    mapper.SetArrayAccessMode(1)
    mapper.SetColorMode(previous.GetColorMode())
    mapper.SelectColorArray("_contour")
    mapper.SetScalarVisibility(True)
    mapper.SetInterpolateScalarsBeforeMapping(False)
    interface.SetEnable(True)
    interface.SetNumberOfSteps(30)
    interface.SetStepSize(1.0)
    interface.SetLICIntensity(0.65)
    interface.SetEnhancedLIC(True)
    actor.GetProperty().SetInterpolationToPhong()
    actor.SetMapper(mapper)
    actor.GetProperty().EdgeVisibilityOff()
    return mapper
