from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import vtk
from vtk.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtk.util import numpy_support as nps
from PyQt5 import QtCore, QtWidgets
import pm_gate

def validate(window,case,generated=False):
    dialog=QtWidgets.QProgressDialog("OpenFOAM ağ kalitesini denetliyor…",None,0,0,window)
    dialog.setWindowTitle("checkMesh")
    dialog.setWindowModality(QtCore.Qt.ApplicationModal)
    dialog.setWindowFlag(QtCore.Qt.WindowCloseButtonHint,False)
    dialog.show()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            verify=pm_gate.validator(getattr(window,'backend',pm_gate.BACKEND),generated)
            task=pool.submit(verify,case,Path(window.workdir())/"mesh_checks")
            while not task.done():
                QtWidgets.QApplication.processEvents()
                QtCore.QThread.msleep(40)
            report=task.result()
    except Exception as exc:
        report=dict(status="ERROR",sets={},path="",reasons=[str(exc)])
    finally:
        dialog.close()
        dialog.deleteLater()
    message=pm_gate.summary(report)
    window.log(message)
    window.lbl_quality.setText(message+"\n"+window.lbl_quality.text())
    return report

def faces(mesh,kind,ids):
    ids=np.asarray(ids,dtype=np.int64)
    if kind=="cellSet":
        mask=np.zeros(mesh.n_cells,bool)
        mask[ids]=True
        selected=mask[mesh.owner]
        selected[:mesh.n_int]^=mask[mesh.neigh]
        return np.flatnonzero(selected)
    if kind=="pointSet":
        return np.flatnonzero(np.logical_or.reduceat(np.isin(mesh.conn,ids),mesh.cstart))
    return ids

def actor(mesh,idx):
    points=vtk.vtkPoints()
    points.SetData(nps.numpy_to_vtk(np.ascontiguousarray(mesh.pts),deep=True))
    data=vtk.vtkPolyData()
    data.SetPoints(points)
    cells=vtk.vtkCellArray()
    off,conn=mesh.poly_arrays(idx)
    cells.SetData(*[nps.numpy_to_vtkIdTypeArray(a.astype(np.int64,copy=False),deep=True) for a in (off,conn)])
    data.SetPolys(cells)
    mapper=vtk.vtkPolyDataMapper()
    mapper.SetInputData(data)
    obj=vtk.vtkActor()
    obj.SetMapper(mapper)
    return obj

def show(window):
    mesh=window.mesh
    r=getattr(mesh,"gate_report",None)
    if not r or not r["sets"]:
        return QtWidgets.QMessageBox.information(window,"checkMesh","Bu ağ için hata kümesi yok.")
    d=QtWidgets.QDialog(window)
    d.setWindowTitle("checkMesh | Hatalı hücre ve yüzler")
    d.resize(930,700)
    layout=QtWidgets.QVBoxLayout(d)
    box=QtWidgets.QComboBox()
    for key,item in r["sets"].items():
        box.addItem(f"{key}   ·   {item['count']}   ({item['kind']})",item)
    layout.addWidget(box)
    view=QVTKRenderWindowInteractor(d)
    layout.addWidget(view)
    ren=vtk.vtkRenderer()
    ren.SetBackground(.10,.14,.20)
    view.GetRenderWindow().AddRenderer(ren)
    shell=actor(mesh,np.arange(mesh.n_int,mesh.n_faces))
    shell.GetProperty().SetOpacity(.13)
    ren.AddActor(shell)
    ren.ResetCamera()
    def update(*args):
        try:
            item=box.currentData()
            kind,ids=pm_gate.read_set(Path(r["path"]).parent/item["file"])
            highlight=actor(mesh,faces(mesh,kind,ids))
            highlight.GetProperty().SetColor(1,.18,.06)
            highlight.GetProperty().EdgeVisibilityOn()
            ren.RemoveAllViewProps()
            ren.AddActor(shell)
            ren.AddActor(highlight)
            view.GetRenderWindow().Render()
        except Exception as exc:
            QtWidgets.QMessageBox.warning(d,"checkMesh",str(exc))
    box.currentIndexChanged.connect(update)
    d.show()
    view.Initialize()
    update()
    d.exec_()
    view.Finalize()
    d.deleteLater()
