"""Native VTK OpenFOAM result viewer; all displayed data come from the case."""
from pathlib import Path
import csv
import numpy as np
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QComboBox,QPushButton,QFileDialog,QLabel,QDoubleSpinBox,QMessageBox,QFormLayout,QCheckBox
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtkmodules.vtkIOGeometry import vtkOpenFOAMReader
from vtkmodules.vtkRenderingCore import vtkRenderer,vtkActor,vtkDataSetMapper,vtkWindowToImageFilter
from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
from vtkmodules.vtkCommonCore import vtkLookupTable
from vtkmodules.vtkCommonDataModel import vtkPlane,vtkCompositeDataSet
from vtkmodules.vtkFiltersCore import vtkAppendFilter,vtkCutter,vtkContourFilter,vtkCellDataToPointData
from vtkmodules.vtkFiltersFlowPaths import vtkStreamTracer
from vtkmodules.vtkFiltersSources import vtkLineSource
from vtkmodules.vtkIOImage import vtkPNGWriter
from vtkmodules.util.numpy_support import vtk_to_numpy
import vtkmodules.vtkRenderingOpenGL2
import vtkmodules.vtkInteractionStyle

class ResultViewer(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.reader=None;self.grid=None;self.case=None
        lay=QVBoxLayout(self);self.controls=QWidget();form=QFormLayout(self.controls);lay.addWidget(self.controls)
        self.time=QComboBox();self.field=QComboBox();self.mode=QComboBox();self.mode.addItems(['Yüzey','Kesit','Eş yüzey','Akım çizgisi'])
        self.axis=QComboBox();self.axis.addItems(['X','Y','Z']);self.level=QDoubleSpinBox();self.level.setRange(-1e12,1e12);self.level.setDecimals(6)
        for label,w in [('Zaman',self.time),('Alan',self.field),('Görünüm',self.mode),('Normal',self.axis),('Konum / eş değer',self.level)]:form.addRow(label,w)
        self.edges=QCheckBox('Ağ kenarları');self.legend=QCheckBox('Renk ölçeği');self.legend.setChecked(True)
        form.addRow(self.edges);form.addRow(self.legend)
        self.auto_range=QCheckBox('Otomatik renk aralığı');self.auto_range.setChecked(True);form.addRow(self.auto_range)
        self.range_min=QDoubleSpinBox();self.range_max=QDoubleSpinBox()
        for w in (self.range_min,self.range_max):w.setRange(-1e12,1e12);w.setDecimals(6)
        self.range_max.setValue(2500);form.addRow('Alt sınır',self.range_min);form.addRow('Üst sınır',self.range_max)
        self.auto_range.toggled.connect(lambda checked:[w.setEnabled(not checked) for w in (self.range_min,self.range_max)])
        self.range_min.setEnabled(False);self.range_max.setEnabled(False)
        bar=QHBoxLayout();form.addRow(bar)
        for label,fn in [('Uygula',self.draw),('Kamera',self.reset_camera),('PNG',self.png),('CSV',self.csv)]:
            b=QPushButton(label);b.clicked.connect(fn);bar.addWidget(b)
        self.block=QComboBox();self.block.currentIndexChanged.connect(self.select_block);form.addRow('Bölge / sınır',self.block)
        self.note=QLabel('Bir case açın; kayıtlı OpenFOAM alanları burada gösterilir.');lay.addWidget(self.note)
        self.vtk=QVTKRenderWindowInteractor(self);lay.addWidget(self.vtk,1)
        self.renderer=vtkRenderer();self.renderer.SetBackground(.94,.96,.99);self.vtk.GetRenderWindow().AddRenderer(self.renderer)
        self.vtk.Initialize();self.time.currentIndexChanged.connect(self.load_time)
    def load(self,case):
        try:
            self.case=Path(case);p=self.case/'case.foam';p.touch(exist_ok=True)
            self.reader=vtkOpenFOAMReader();self.reader.SetFileName(str(p));self.reader.SetCreateCellToPoint(1)
            self.reader.UpdateInformation();self.reader.EnableAllCellArrays();self.reader.EnableAllPatchArrays()
            if hasattr(self.reader,'EnableAllLagrangianArrays'):self.reader.EnableAllLagrangianArrays()
            ts=self.reader.GetTimeValues();times=[ts.GetValue(i) for i in range(ts.GetNumberOfTuples())] if ts else [0.]
            self.time.blockSignals(True);self.time.clear();self.time.addItems([f'{t:g}' for t in times]);self.time.blockSignals(False)
            self.load_time();self.reset_camera()
        except Exception as e:QMessageBox.warning(self,'Sonuçlar',str(e))
    def load_time(self):
        if self.reader is None or not self.time.currentText():return
        try:
            self.reader.UpdateTimeStep(float(self.time.currentText()))
            self.blocks=[]
            def visit(data,path=''):
                if data is None:return
                if data.IsA('vtkMultiBlockDataSet'):
                    for i in range(data.GetNumberOfBlocks()):
                        md=data.GetMetaData(i);name=md.Get(vtkCompositeDataSet.NAME()) if md else str(i)
                        visit(data.GetBlock(i),path+'/'+str(name))
                elif data.IsA('vtkDataSet') and data.GetNumberOfPoints():self.blocks.append((path,data))
            visit(self.reader.GetOutput());old=self.block.currentText();self.block.blockSignals(True);self.block.clear();self.block.addItems([p for p,d in self.blocks])
            index=self.block.findText(old)
            if index<0:index=next((i for i,(p,d) in enumerate(self.blocks) if 'internalMesh' in p),0)
            self.block.setCurrentIndex(index);self.block.blockSignals(False);self.select_block()
        except Exception as e:QMessageBox.warning(self,'Sonuç okuma',str(e))
    def select_block(self):
        if not getattr(self,'blocks',None):return
        try:
            data=self.blocks[self.block.currentIndex()][1]
            cp=vtkCellDataToPointData();cp.SetInputData(data);cp.PassCellDataOn();cp.Update()
            self.grid=cp.GetOutput();pd=self.grid.GetPointData();old=self.field.currentText();self.field.clear()
            self.field.addItems([pd.GetArrayName(i) for i in range(pd.GetNumberOfArrays()) if pd.GetArrayName(i)])
            self.field.setCurrentText(old if old else 'T');self.draw()
        except Exception as e:QMessageBox.warning(self,'Bölge okuma',str(e))
    def draw(self):
        if self.grid is None:return
        try:
            name=self.field.currentText();a=self.grid.GetPointData().GetArray(name)
            if a is None:raise ValueError('Seçilen alan bulunamadı; bölge/alan kapsamını kontrol edin')
            self.grid.GetPointData().SetActiveScalars(name);data=self.grid;mode=self.mode.currentText()
            if mode=='Kesit':
                normal=[0,0,0];normal[self.axis.currentIndex()]=1;origin=list(self.grid.GetCenter());origin[self.axis.currentIndex()]=self.level.value()
                plane=vtkPlane();plane.SetOrigin(origin);plane.SetNormal(normal)
                filt=vtkCutter();filt.SetCutFunction(plane);filt.SetInputData(self.grid);filt.Update();data=filt.GetOutput()
            elif mode=='Eş yüzey':
                filt=vtkContourFilter();filt.SetInputData(self.grid);filt.SetValue(0,self.level.value());filt.Update();data=filt.GetOutput()
            elif mode=='Akım çizgisi':
                if self.grid.GetPointData().GetArray('U') is None:raise ValueError('U hız alanı gerekli')
                self.grid.GetPointData().SetActiveVectors('U');b=self.grid.GetBounds();seed=vtkLineSource()
                seed.SetPoint1(b[0]+.05*(b[1]-b[0]),b[2],(b[4]+b[5])/2);seed.SetPoint2(b[0]+.05*(b[1]-b[0]),b[3],(b[4]+b[5])/2);seed.SetResolution(40)
                filt=vtkStreamTracer();filt.SetInputData(self.grid);filt.SetSourceConnection(seed.GetOutputPort());filt.SetMaximumPropagation(max(b[1]-b[0],b[3]-b[2],b[5]-b[4])*5);filt.SetIntegrationDirectionToBoth();filt.Update();data=filt.GetOutput()
            mapper=vtkDataSetMapper();mapper.SetInputData(data);mapper.SetScalarModeToUsePointFieldData();mapper.SelectColorArray(name)
            scalar_range=a.GetRange(-1) if self.auto_range.isChecked() else (self.range_min.value(),self.range_max.value())
            if scalar_range[0]>scalar_range[1]:raise ValueError('Renk aralığının alt sınırı üst sınırdan büyük olamaz')
            lut=vtkLookupTable();lut.SetHueRange(.67,0);lut.SetRange(scalar_range);lut.SetVectorModeToMagnitude();lut.Build();mapper.SetLookupTable(lut);mapper.SetScalarRange(scalar_range)
            actor=vtkActor();actor.SetMapper(mapper);actor.GetProperty().SetPointSize(4)
            actor.GetProperty().SetEdgeVisibility(self.edges.isChecked());actor.GetProperty().SetEdgeColor(.25,.32,.4)
            self.actor=actor
            self.renderer.RemoveAllViewProps();self.renderer.AddActor(actor)
            scalar=vtkScalarBarActor();scalar.SetLookupTable(lut);scalar.SetTitle(name)
            scalar.SetPosition(.84,.15);scalar.SetWidth(.13);scalar.SetHeight(.65);scalar.SetNumberOfLabels(5);scalar.SetLabelFormat('%.7g');scalar.SetUnconstrainedFontSize(True)
            for prop in (scalar.GetLabelTextProperty(),scalar.GetTitleTextProperty()):
                prop.SetColor(.15,.2,.3);prop.SetFontSize(14);prop.BoldOff();prop.ItalicOff()
            if self.legend.isChecked():self.renderer.AddActor2D(scalar)
            self.note.setText(f'{self.case.name}  |  t={self.time.currentText()}  |  {self.grid.GetNumberOfCells():,} hücre  |  {name}: {a.GetRange(-1)}')
            self.vtk.GetRenderWindow().Render()
        except Exception as e:QMessageBox.warning(self,'Görselleştirme',str(e))
    def reset_camera(self):self.renderer.ResetCamera();self.vtk.GetRenderWindow().Render()
    def png(self):
        p,_=QFileDialog.getSaveFileName(self,'Görüntü kaydet','','PNG (*.png)')
        if p:
            shot=vtkWindowToImageFilter();shot.SetInput(self.vtk.GetRenderWindow());shot.Update();writer=vtkPNGWriter();writer.SetFileName(p);writer.SetInputConnection(shot.GetOutputPort());writer.Write()
    def csv(self):
        if self.grid is None:return
        p,_=QFileDialog.getSaveFileName(self,'Nokta verileri','','CSV (*.csv)')
        if p:
            a=self.grid.GetPointData().GetArray(self.field.currentText())
            if a is None:return
            pts=vtk_to_numpy(self.grid.GetPoints().GetData());values=vtk_to_numpy(a).reshape(len(pts),-1)
            np.savetxt(p,np.c_[pts,values],delimiter=',',header='x,y,z,'+','.join(f'{a.GetName()}_{i}' for i in range(values.shape[1])),comments='')
