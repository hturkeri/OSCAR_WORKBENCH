"""Interpolation of picked scalar fields and bounded solver telemetry."""
from collections import deque
import math
import re
import numpy as np


def sample(data, index, key, position):
    import vtk
    if not 0 <= index < data.n_cells:
        raise ValueError("Hücre dizini geçersiz.")
    if key in data.cell_data:
        return float(data.cell_data[key][index])
    cell = data.GetCell(index)
    n = cell.GetNumberOfPoints()
    weights = [0.] * n
    distance = vtk.reference(0.)
    status = cell.EvaluatePosition(position, [0.]*3, vtk.reference(0), [0.]*3, distance, weights)
    if status < 0 or (status == 0 and distance.get() > 1e-12 * max(cell.GetLength2(),1e-24)):
        raise ValueError("Seçilen nokta hücrenin dışında.")
    values = data.point_data[key][[cell.GetPointId(i) for i in range(n)]]
    return float(np.dot(values, weights))


def probe(view, pos):
    import vtk
    picker = vtk.vtkCellPicker()
    picker.SetTolerance(0.0005)
    if not picker.Pick(*pos[:2], 0, view.plotter.renderer):
        return
    actor = picker.GetActor()
    if actor is None:
        return
    point = picker.GetPickPosition()
    msg = "Konum  " + ", ".join(f"{v:.6g}" for v in point)
    for candidate in view.plotter.renderer.actors.values():
        if candidate is actor or (hasattr(candidate, "GetAddressAsString") and
                candidate.GetAddressAsString("vtkObject") == actor.GetAddressAsString("vtkObject")):
            found = view._actor_info.get(id(candidate))
            if found:
                name,data,key,label = found
                msg += f"   •   {name}   •   Hücre {picker.GetCellId()}"
                if key:
                    try:
                        value = sample(data,picker.GetCellId(),key,picker.GetMapperPosition())
                        msg += f"   •   {label} = {value:.7g}"
                    except (ValueError,TypeError,KeyError,RuntimeError,IndexError) as exc:
                        msg += f"   •   Değer okunamadı ({exc})"
            break
    view.message.emit(msg)


class Telemetry:
    RES = re.compile(r"Solving for ([^,]+),\s*Initial residual\s*=\s*([^,\s]+)", re.I)
    TIME = re.compile(r"^\s*Time\s*=\s*(\S+)")
    FAULT = re.compile(r"FOAM FATAL|floating point exception|SIGFPE|\bnan\b|\binf\b|temperature.*(clip|limit|bound)|bounding (k|epsilon|omega)\b", re.I)

    def __init__(self):
        self.time = "—"
        self.last = {}
        self.alerts = deque(maxlen=12)

    def feed(self, line):
        if m := self.TIME.search(line):
            self.time = m[1]
        if self.FAULT.search(line) and "floating point exception trapping" not in line.lower():
            self.alerts.append(f"{self.time}   {line.strip()[:155]}")
        if m := self.RES.search(line):
            try:
                value = float(m[2])
            except ValueError:
                return
            if math.isfinite(value):
                self.last[m[1]] = value

    def snapshot(self):
        return dict(time=self.time, initial_residuals=self.last.copy(), alerts=list(self.alerts))
