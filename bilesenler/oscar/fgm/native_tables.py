"""Qt table slices and equilibrium comparison using actual NPZ results."""
import json
from pathlib import Path
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QComboBox,QPushButton,QLabel,QFileDialog,QMessageBox
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
from plotting import load_table,table_slice
from equilibrium_report import plot_comparison

class TablePlot(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.axes={};self.fixed={};self.path=None;self.error_handler=None
        lay=QVBoxLayout(self);bar=QHBoxLayout();lay.addLayout(bar)
        b=QPushButton('NPZ tablo aç');b.clicked.connect(self.browse);bar.addWidget(b)
        self.field=QComboBox();self.x=QComboBox();self.family=QComboBox()
        for label,w in [('Alan',self.field),('X',self.x),('Eğri ailesi',self.family)]:bar.addWidget(QLabel(label));bar.addWidget(w)
        b=QPushButton('Çiz');b.clicked.connect(self.draw);bar.addWidget(b)
        b=QPushButton('HP denge raporu');b.clicked.connect(self.equilibrium);bar.addWidget(b)
        self.slices=QHBoxLayout();lay.addLayout(self.slices)
        self.fig=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.fig);lay.addWidget(NavigationToolbar2QT(self.canvas,self));lay.addWidget(self.canvas,1)
    def browse(self):
        p,_=QFileDialog.getOpenFileName(self,'Manifold veya PDF tablosu','','Tablo (*.npz)')
        if p:self.load(p)
    def clear_table(self):
        self.axes={};self.fixed={};self.path=None
        for combo in (self.field,self.x,self.family):combo.clear()
        while self.slices.count():
            item=self.slices.takeAt(0)
            if item.widget():item.widget().hide();item.widget().deleteLater()
        self.fig.clear();self.canvas.draw_idle()
    def load(self,path):
        try:
            self.axes,self.columns,self.values=load_table(path);self.path=Path(path)
            self.field.clear();self.field.addItems(self.columns);self.x.clear();self.x.addItems(list(self.axes));self.family.clear();self.family.addItems(['Tek eğri',*self.axes])
            while self.slices.count():
                item=self.slices.takeAt(0)
                if item.widget():item.widget().deleteLater()
            self.fixed={}
            for k,a in self.axes.items():
                box=QComboBox();box.addItems([f'{v:.7g}' for v in a]);self.fixed[k]=box;self.slices.addWidget(QLabel(k));self.slices.addWidget(box)
                if k=='eta':box.setCurrentIndex(int(abs(a).argmin()))
            self.x.setCurrentText('c');self.family.setCurrentText('eta');self.draw();return True
        except Exception as e:
            self.clear_table()
            if self.error_handler:self.error_handler(str(e))
            else:QMessageBox.warning(self,'Tablo',str(e))
            return False
    def draw(self):
        if not self.axes:return
        try:
            x=self.x.currentText();family=self.family.currentText();fixed={k:b.currentIndex() for k,b in self.fixed.items()};field=self.columns.index(self.field.currentText())
            self.fig.clear();ax=self.fig.add_subplot()
            if family!='Tek eğri' and family!=x:
                v=table_slice(self.axes,self.values,field,[x,family],fixed)
                for i,val in enumerate(self.axes[family]):ax.plot(self.axes[x],v[:,i],label=f'{family}={val:.4g}')
                ax.legend(fontsize=8,ncol=2)
            else:ax.plot(self.axes[x],table_slice(self.axes,self.values,field,[x],fixed))
            ax.set(xlabel=x,ylabel=self.field.currentText(),title=' | '.join(f'{k}={self.axes[k][i]:.5g}' for k,i in fixed.items() if k not in (x,family)))
            ax.grid(alpha=.25);self.canvas.draw_idle()
        except Exception as e:QMessageBox.warning(self,'Grafik',str(e))
    def equilibrium(self):
        if not self.path:return
        try:
            meta=json.loads((self.path.parent/'metadata.json').read_text(encoding='utf-8'))
            plot_comparison(self.fig,meta.get('flames',[]));self.canvas.draw_idle()
        except Exception as e:QMessageBox.warning(self,'HP denge',str(e))
