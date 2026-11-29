"""Exercise real widget construction and table/VTK loading, save a native screenshot."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from PySide6.QtWidgets import QApplication
from native_studio import Studio
app=QApplication([]);w=Studio(ROOT/'output/native-ui-test');w.show();app.processEvents()
assert not w.flame_form.controls['minimum_temperature'].isEnabled()
w.flame_form.controls['fuel_temperature'].setText('450');w.flame_form.controls['oxidizer_temperature'].setText('350')
assert float(w.flame_form.controls['minimum_temperature'].text())==350
w.manual_min.setChecked(True);assert w.flame_form.controls['minimum_temperature'].isEnabled()
p=ROOT/'output/methanolSpray_pdf/table.npz'
if p.exists():w.table_plot.load(p)
case=Path(sys.argv[1]) if len(sys.argv)>1 else None
if case:
    w.set_case(case);w.show_results();app.processEvents()
    assert w.viewer.grid is not None and w.viewer.grid.GetNumberOfCells()>0
    w.viewer.time.setCurrentIndex(w.viewer.time.count()-1);app.processEvents()
    w.viewer.vtk.GetRenderWindow().Render()
    from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter
    from vtkmodules.vtkIOImage import vtkPNGWriter
    from vtkmodules.util.numpy_support import vtk_to_numpy
    shot=vtkWindowToImageFilter();shot.SetInput(w.viewer.vtk.GetRenderWindow());shot.ReadFrontBufferOff();shot.Update()
    pixels=vtk_to_numpy(shot.GetOutput().GetPointData().GetScalars())
    assert pixels.max()>0 and pixels.std()>1,'VTK render is blank'
    writer=vtkPNGWriter();writer.SetFileName(str(ROOT/'output/native-ui-test/VTK-result.png'));writer.SetInputConnection(shot.GetOutputPort());writer.Write()
else:w.nav.setCurrentRow(1)
app.processEvents();capture=w.grab()
if case:
    from PySide6.QtGui import QPainter,QImage
    from PySide6.QtCore import QPoint
    painter=QPainter(capture);painter.drawImage(w.viewer.vtk.mapTo(w,QPoint(0,0)),QImage(str(ROOT/'output/native-ui-test/VTK-result.png')));painter.end()
capture.save(str(ROOT/'output/native-ui-test/FGMStudio-Windows.png'))
w.close();print('NATIVE_UI_OK')
