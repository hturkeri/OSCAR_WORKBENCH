"""Single home for manifold/PDF plots and independent HP report plots."""
import json
from pathlib import Path
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QTabWidget,QComboBox,QLabel,QPushButton,QFileDialog
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
from equilibrium_report import plot_comparison
from gui_forms import button


class GraphicsPage(QWidget):
    def __init__(self,w):
        super().__init__();self.w=w;self.external_table=None;self.external_report=None;self.loaded_signature=None
        v=QVBoxLayout(self);self.tabs=QTabWidget();v.addWidget(self.tabs)
        tab=QWidget();tv=QVBoxLayout(tab);row=QHBoxLayout();row.addWidget(QLabel('Veri kaynağı'))
        self.source=QComboBox();self.source.addItems(['Projenin manifoldu','Projenin PDF tablosu','Başka bir tablo…']);row.addWidget(self.source,1)
        self.choose=button('Dosya seç…',self.choose_table);row.addWidget(self.choose);row.addWidget(button('Yenile',lambda:self.refresh_source(force=True)));tv.addLayout(row)
        self.table_path=QLabel();self.table_path.setWordWrap(True);tv.addWidget(self.table_path);tv.addWidget(w.table_plot,1)
        for b in w.table_plot.findChildren(QPushButton):
            if b.text() in ('NPZ tablo aç','HP denge raporu'):b.hide()
        self.tabs.addTab(tab,'Tablo grafikleri')
        hp=QWidget();hv=QVBoxLayout(hp);bar=QHBoxLayout();bar.addWidget(QLabel('Karşılaştırma kaynağı'))
        self.report_source=QComboBox();self.report_source.addItems(['Projenin laminar manifold raporu','Başka bir manifold raporu…']);bar.addWidget(self.report_source,1)
        bar.addWidget(button('Rapor seç…',self.choose_report));hv.addLayout(bar)
        self.report_path=QLabel();self.report_path.setWordWrap(True);hv.addWidget(self.report_path)
        hv.addWidget(button('Karşılaştırmayı göster',self.load_report))
        self.figure=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.figure);hv.addWidget(NavigationToolbar2QT(self.canvas,hp));hv.addWidget(self.canvas,1)
        self.tabs.addTab(hp,'HP denge karşılaştırması')
        self.status=QLabel('Tablo veya rapor seçin.');self.status.setWordWrap(True);v.addWidget(self.status)
        w.table_plot.error_handler=self.table_error
        self.source.currentIndexChanged.connect(self.refresh_source)
        self.report_source.currentIndexChanged.connect(self.load_report)
        self.tabs.currentChanged.connect(self.refresh_source)

    def table_error(self,text):self.status.setText('Tablo açılamadı: '+text)
    def choose_table(self):
        path=QFileDialog.getOpenFileName(self,'Manifold veya PDF tablosu','','Tablo (*.npz)')[0]
        if path:self.show_table(Path(path))
    def choose_report(self):
        path=QFileDialog.getOpenFileName(self,'Manifold metadata.json seç','','Manifold raporu (*.json)')[0]
        if path:self.show_hp(Path(path))
    def show_table(self,path):
        self.external_table=Path(path);self.source.blockSignals(True);self.source.setCurrentIndex(2);self.source.blockSignals(False)
        self.tabs.setCurrentIndex(0);self.refresh_source(force=True)
    def show_hp(self,path):
        self.external_report=Path(path);self.report_source.blockSignals(True);self.report_source.setCurrentIndex(1);self.report_source.blockSignals(False)
        self.tabs.setCurrentIndex(1);self.load_report()
    def refresh_source(self,*args,force=False):
        if self.tabs.currentIndex()==1:self.load_report();return
        self.choose.setEnabled(self.source.currentIndex()==2)
        m=self.w.fgm_model
        path=[Path(m.manifold.text())/'manifold.npz',Path(m.pdf_inputs['output'].text())/'table.npz',self.external_table][self.source.currentIndex()]
        self.table_path.setText(str(path) if path else 'Başka bir NPZ tablo seçin.')
        if path is None or not path.is_file():
            self.w.table_plot.clear_table();self.loaded_signature=None
            self.status.setText('Tablo bulunamadı. Önce üretin veya başka bir tablo seçin.');return
        stat=path.stat();signature=(str(path.resolve()),stat.st_mtime_ns,stat.st_size)
        if force or signature!=self.loaded_signature:
            if not self.w.table_plot.load(path):self.loaded_signature=None;return
            self.loaded_signature=signature
        self.status.setText('Tablo hazır. Alanı, eksenleri ve eğri ailesini seçin.')
        self.w.workflow_done.add(6);self.w.refresh_steps()
    def load_report(self,*args):
        path=Path(self.w.fgm_model.manifold.text())/'metadata.json' if self.report_source.currentIndex()==0 else self.external_report
        self.report_path.setText(str(path) if path else 'Bir manifold raporu seçin.')
        try:
            if path is None:raise ValueError('Manifold raporu seçin.')
            meta=json.loads(path.read_text(encoding='utf-8'))
            if not str(meta.get('schema','')).startswith('fgm-manifold-'):raise ValueError('HP karşılaştırması için PDF yerine laminar manifold raporu seçin.')
            plot_comparison(self.figure,meta.get('flames',[]));self.canvas.draw_idle();self.status.setText('HP denge karşılaştırması hazır.')
            self.w.workflow_done.add(6);self.w.refresh_steps()
        except Exception as exc:
            self.figure.clear();self.canvas.draw_idle();self.status.setText('Karşılaştırma açılamadı: '+str(exc))


def install_graphics(w):
    w.tabs.removeWidget(w.table_plot);page=GraphicsPage(w);w.graphics_page=page;w.tabs.addWidget(page);w.table_plot.show()
