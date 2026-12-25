"""FGM Studio 2: Windows-native authoring, execution and post-processing."""
import json
import os
import re
import sys
import uuid
from pathlib import Path
from dataclasses import asdict
from PySide6.QtCore import Qt,QStandardPaths,QTimer
from PySide6.QtGui import QIcon,QTextCursor
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,
    QLineEdit,QCheckBox,QComboBox,QSpinBox,QPushButton,QLabel,QListWidget,QStackedWidget,
    QScrollArea,QTabWidget,QPlainTextEdit,QFileDialog,QMessageBox,QSplitter,QGroupBox)
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from fgm import Config
from openfoam_case import CaseOptions
from windows_runtime import ROOT,NativeRuntime,TEMPLATES,create_case,case_solver,fluid_regions,pipeline,worker_command,write_atomic
from native_jobs import JobQueue
from native_tables import TablePlot
from native_viewer import ResultViewer

LABELS={'mechanism':'Kimyasal mekanizma','fuel':'Yakıt bileşimi (mol)','oxidizer':'Oksitleyici bileşimi (mol)',
 'fuel_temperature':'Yakıt sıcaklığı [K]','oxidizer_temperature':'Oksitleyici sıcaklığı [K]','pressure':'Basınç [Pa]',
 'z_count':'Z düğüm sayısı','z_cluster_power':'Stokiyometri çevresi sıklaştırma','flame_timeout':'Alev çözümü zaman sınırı [s]',
 'c_count':'c düğüm sayısı','width':'Alev genişliği [m]','progress':'İlerleme değişkeni tür ağırlıkları','slope':'Ağ slope kriteri',
 'curve':'Ağ curve kriteri','defect_number':'η düğüm sayısı (−1…1)','minimum_temperature':'Minimum sıcaklık [K]',
 'temperature_rise':'Maksimum sıcaklık artımı [K]','flame_type':'Alev tipi','counterflow_k':'Gerinim hızı K [1/s]','diffusion_chi_min':'En düşük skaler yitim hızı χst [1/s]','heat_loss_source':'Isı kaybı tepkimeyi yavaşlatsın',
 'max_cpu':'Kullanılacak CPU İşlemci Sayısı','solver':'Çözücü','region':'Akışkan bölgesi','pressure_tolerance':'Bağıl basınç toleransı','enforce_pressure_tolerance':'Tablo basınç toleransı aşılırsa durdur',
 'sct':'Türbülans Schmidt sayısı','variance_dissipation':'Varyans sönüm katsayısı','turbulence':'Türbülans',
 'radiation':'Gaz radyasyonu (P1)','absorption':'Absorpsiyon [1/m]','emission':'Emisyon [1/m]',
 'parcel_radiation':'İki yönlü damlacık radyasyonu','liquid':'Sıvı türü','cloud_active':'Damlacık enjeksiyonu',
 'liquid_temperature':'Sıvı sıcaklığı [K]','emissivity':'Yayma katsayısı','mass_flow':'Kütle debisi [kg/s]',
 'duration':'Enjeksiyon süresi [s]','diameter':'Damlacık çapı [m]','speed':'Enjeksiyon hızı [m/s]',
 'position':'Enjeksiyon konumu [m]','direction':'Enjeksiyon yönü','gravity':'Yerçekimi [m/s²]',
 'overwrite':'Mevcut çıktıyı değiştir','backup':'Değişmeden önce yedekle'}

class DataForm(QWidget):
    def __init__(self,instance,hidden=(),parent=None):
        super().__init__(parent);self.original=asdict(instance);self.controls={};form=QFormLayout(self);self.form=form;self.rows={}
        from windows_runtime import SOLVERS
        choices={'flame_type':['free','counterflow-premixed','strained-premixed','diffusion'],'solver':SOLVERS,'turbulence':['laminar','kEpsilon','fgmEWTKEpsilon']}
        for k,v in self.original.items():
            if k in hidden:continue
            if isinstance(v,bool):w=QCheckBox();w.setChecked(v)
            elif k in choices:w=QComboBox();w.addItems(choices[k]);w.setCurrentText(str(v))
            elif isinstance(v,int):w=QSpinBox();w.setRange(1,os.cpu_count() or 1) if k=='max_cpu' else w.setRange(1,100000);w.setValue(v)
            else:w=QLineEdit(str(v))
            self.controls[k]=w
            if k=='mechanism':
                row=QWidget();h=QHBoxLayout(row);h.setContentsMargins(0,0,0,0);h.addWidget(w);b=QPushButton('Seç…');b.clicked.connect(self.mechanism);h.addWidget(b);form.addRow(LABELS[k],row)
            else:form.addRow(LABELS.get(k,k),w)
            self.rows[k]=form.rowCount()-1
    def show_fields(self,fields=None):
        for key,row in self.rows.items():self.form.setRowVisible(row,fields is None or key in fields)
    def mechanism(self):
        p,_=QFileDialog.getOpenFileName(self,'Mekanizma seç','','Cantera (*.yaml *.yml)')
        if p:self.controls['mechanism'].setText(p)
    def values(self):
        out=self.original.copy()
        for k,w in self.controls.items():
            v=self.original[k]
            if isinstance(w,QCheckBox):out[k]=w.isChecked()
            elif isinstance(w,QSpinBox):out[k]=w.value()
            elif isinstance(w,QComboBox):out[k]=w.currentText()
            else:out[k]=float(w.text()) if isinstance(v,float) else w.text().strip()
        return out
    def set_values(self,values):
        for k,v in values.items():
            if k not in self.controls:continue
            w=self.controls[k]
            if isinstance(w,QCheckBox):w.setChecked(v)
            elif isinstance(w,QSpinBox):w.setValue(v)
            elif isinstance(w,QComboBox):w.setCurrentText(str(v))
            else:w.setText(str(v))

def button(text,fn):
    b=QPushButton(text);b.clicked.connect(fn);return b
def scroll(widget):
    s=QScrollArea();s.setWidgetResizable(True);s.setWidget(widget);return s

class Studio(QMainWindow):
    def __init__(self,data_root=None):
        super().__init__();self.setWindowTitle('FGM Studio — Windows');self.resize(1500,940)
        self.setWindowIcon(QIcon(str(ROOT/'fgm.ico') if (ROOT/'fgm.ico').exists() else str(ROOT/'packaging/fgm.ico')))
        self.data_root=Path(data_root or QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation));self.data_root.mkdir(parents=True,exist_ok=True)
        self.runtime=NativeRuntime();self.case=None;self.editor_path=None;self.editor_original=None;self.residuals={};self.residual_buffer=''
        self.queue=JobQueue(self.data_root/'jobs',self.runtime,self)
        central=QWidget();self.setCentralWidget(central);layout=QHBoxLayout(central)
        self.nav=QListWidget();self.nav.setFixedWidth(205);self.nav.addItems(['FGM tabloları','Case hazırlama','İşler ve loglar','Sonuçlar']);layout.addWidget(self.nav)
        right=QVBoxLayout();layout.addLayout(right,1);top=QHBoxLayout();self.project=QLabel('FGM STUDIO  /  Windows yerel çalışma');top.addWidget(self.project,1)
        top.addWidget(button('Case aç',self.open_case));top.addWidget(button('Çalışma zamanı',self.runtime_check));right.addLayout(top)
        self.stack=QStackedWidget();right.addWidget(self.stack,1)
        self.build_tables();self.build_cases();self.build_jobs();self.viewer=ResultViewer();self.stack.addWidget(self.viewer)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex);self.nav.setCurrentRow(0)
        self.queue.output.connect(self.log_output);self.queue.changed.connect(self.refresh_jobs)
        self.queue.finished.connect(lambda ok:self.statusBar().showMessage('İş tamamlandı' if ok else 'İş tamamlanamadı; logu inceleyin'))
        self.refresh_jobs();self.statusBar().showMessage('Yerel Windows EXE / DLL • WSL gerektirmez')
        self.setStyleSheet('QMainWindow,QWidget{font-family:Segoe UI;font-size:12px;} QMainWindow{background:#f2f5fa;} QListWidget{background:#15263f;color:white;border:0;border-radius:8px;padding:10px;} QListWidget::item{padding:18px 8px;} QListWidget::item:selected{background:#2563eb;border-radius:6px;} QPushButton{padding:7px 12px;background:#e6edf7;border:1px solid #cbd5e1;border-radius:5px;} QPushButton:hover{background:#d5e4ff;} QLineEdit,QComboBox,QSpinBox{padding:5px;border:1px solid #cbd5e1;border-radius:4px;background:white;} QTabWidget::pane{border:1px solid #d7dfeb;} QGroupBox{margin-top:12px;padding-top:12px;}')
    def guard(self,fn):
        try:return fn()
        except Exception as e:QMessageBox.warning(self,'FGM Studio',str(e))
    def path_row(self,lay,label,default='',file=False):
        row=QHBoxLayout();edit=QLineEdit(str(default));row.addWidget(QLabel(label));row.addWidget(edit,1)
        def choose():
            p=QFileDialog.getOpenFileName(self,label)[0] if file else QFileDialog.getExistingDirectory(self,label)
            if p:edit.setText(p)
        row.addWidget(button('Gözat…',choose));lay.addLayout(row);return edit
    def build_tables(self):
        tabs=QTabWidget();self.stack.addWidget(tabs);page=QWidget();lay=QVBoxLayout(page)
        self.flame_form=DataForm(Config());lay.addWidget(scroll(self.flame_form),1)
        self.manual_min=QCheckBox('Minimum sıcaklığı elle belirle');lay.addWidget(self.manual_min)
        self.manual_min.toggled.connect(self.update_tmin)
        for k in ('fuel_temperature','oxidizer_temperature'):self.flame_form.controls[k].textChanged.connect(self.update_tmin)
        self.update_tmin();self.manifold=self.path_row(lay,'Manifold çıktısı',self.data_root/'manifold')
        self.overwrite=QCheckBox('Mevcut üretim çıktısını başarıdan sonra değiştir');lay.addWidget(self.overwrite)
        row=QHBoxLayout();row.addWidget(button('Ayar yükle',self.load_config));row.addWidget(button('Laminar FGM üret',lambda:self.guard(self.run_flame)));lay.addLayout(row);tabs.addTab(page,'Laminar alev')
        pdf=QWidget();p=QVBoxLayout(pdf);self.pdf_source=self.path_row(p,'Manifold klasörü',self.data_root/'manifold');self.pdf_output=self.path_row(p,'PDF çıktısı',self.data_root/'pdf')
        form=QFormLayout();self.means=QSpinBox();self.means.setRange(3,10000);self.means.setValue(51)
        self.segs=QLineEdit('0,0.01,0.05,0.1,0.25,0.5,0.9,1');self.extras=QLineEdit();self.pdf_cpu=QSpinBox();self.pdf_cpu.setRange(1,os.cpu_count() or 1);self.pdf_cpu.setValue(10)
        for label,w in [('Ortalama Z sayısı',self.means),('Normalize varyans düğümleri',self.segs),('Ek Zmean düğümleri',self.extras),('Kullanılacak CPU İşlemci Sayısı',self.pdf_cpu)]:form.addRow(label,w)
        p.addLayout(form);self.pdf_overwrite=QCheckBox('Mevcut PDF çıktısını değiştir');p.addWidget(self.pdf_overwrite)
        p.addWidget(QLabel('Favre beta(Z) × delta(c) × delta(η) • η ∈ [−1, 1]'));p.addWidget(button('PDF üret',lambda:self.guard(self.run_pdf)));p.addStretch();tabs.addTab(pdf,'PDF tablosu')
        self.table_plot=TablePlot();tabs.addTab(self.table_plot,'Grafikler ve denge')
    def update_tmin(self):
        w=self.flame_form.controls['minimum_temperature'];w.setEnabled(self.manual_min.isChecked())
        if not self.manual_min.isChecked():
            try:w.setText(str(min(float(self.flame_form.controls[k].text()) for k in ('fuel_temperature','oxidizer_temperature'))))
            except ValueError:pass
    def load_config(self):
        p,_=QFileDialog.getOpenFileName(self,'FGM ayarları','','JSON (*.json)')
        if p:
            def load():
                cfg=Config.from_dict(json.loads(Path(p).read_text(encoding='utf-8')));self.flame_form.set_values(asdict(cfg));self.manual_min.setChecked(cfg.minimum_temperature!=0);self.update_tmin()
            self.guard(load)
    def request_file(self,values):
        p=self.data_root/('request-'+uuid.uuid4().hex+'.json');write_atomic(p,json.dumps(values,ensure_ascii=False,indent=2));return p
    def run_flame(self):
        v=self.flame_form.values()
        if not self.manual_min.isChecked():v['minimum_temperature']=0.
        Config(**v).validate()
        if not self.prepare_output('manifold'):return False
        p=self.request_file(v);args=['--config',p,'--output',self.manifold.text()]
        if self.overwrite.isChecked():args+=['--overwrite']
        self.queue.submit('Laminar FGM',[worker_command('fgm.py',args)],self.data_root);self.nav.setCurrentRow(2)
        return True
    def run_pdf(self):
        if not self.prepare_output('pdf'):return False
        args=[self.pdf_source.text(),'--output',self.pdf_output.text(),'--mean-count',str(self.means.value()),'--segregations',self.segs.text(),'--max-cpu',str(self.pdf_cpu.value())]
        if self.extras.text().strip():args+=['--extra-means',self.extras.text()]
        if self.pdf_overwrite.isChecked():args+=['--overwrite']
        self.queue.submit('Favre PDF',[worker_command('pdf_table.py',args)],self.data_root);self.nav.setCurrentRow(2)
        return True
    def output_collision_choice(self,path):
        dialog=QMessageBox(self);dialog.setWindowTitle('Çıktı zaten var')
        dialog.setText('Bu klasörde önceki üretim sonuçları var:\n'+str(path))
        dialog.setInformativeText('Üzerine yazmayı seçerseniz önceki sonuçlar yeni hesaplama başarıyla tamamlanana kadar korunur.')
        replace=dialog.addButton('Üzerine yaz',QMessageBox.AcceptRole)
        choose=dialog.addButton('Başka klasör seç',QMessageBox.ActionRole)
        cancel=dialog.addButton('İptal',QMessageBox.RejectRole);dialog.setDefaultButton(cancel)
        dialog.exec()
        return 'overwrite' if dialog.clickedButton()==replace else ('choose' if dialog.clickedButton()==choose else 'cancel')
    def prepare_output(self,kind):
        from output_files import inspect_output
        edit,overwrite=(self.manifold,self.overwrite) if kind=='manifold' else (self.pdf_output,self.pdf_overwrite)
        while True:
            if not edit.text().strip():raise ValueError('Çıktı klasörü seçin.')
            path=Path(edit.text()).resolve()
            if kind=='pdf' and path==Path(self.pdf_source.text()).resolve():raise ValueError('Manifold ve PDF için ayrı çıktı klasörleri seçin.')
            conflicts=inspect_output(path,kind)
            if not conflicts or overwrite.isChecked():break
            choice=self.output_collision_choice(path)
            if choice=='cancel':return False
            if choice=='overwrite':overwrite.setChecked(True)
            else:
                chosen=QFileDialog.getExistingDirectory(self,'Yeni çıktı klasörü seçin',str(path.parent))
                if not chosen:return False
                old=edit.text();edit.setText(chosen)
                if kind=='manifold' and Path(self.pdf_source.text()).resolve()==Path(old).resolve():self.pdf_source.setText(chosen)
        model=getattr(self,'fgm_model',None)
        if model:
            if kind=='manifold':
                model.manifold.setText(edit.text());model.overwrite.setChecked(overwrite.isChecked());model.pdf_inputs['source'].setText(self.pdf_source.text())
            else:model.pdf_inputs['output'].setText(edit.text());model.pdf_overwrite.setChecked(overwrite.isChecked())
        if getattr(self,'project_path',None):self.save_project_to(self.project_path)
        return True
    def build_cases(self):
        tabs=QTabWidget();self.stack.addWidget(tabs);page=QWidget();lay=QVBoxLayout(page)
        row=QHBoxLayout();self.template=QComboBox();self.template.addItems(TEMPLATES);row.addWidget(self.template,1);row.addWidget(button('Şablondan yeni case',lambda:self.guard(self.new_case)));lay.addLayout(row)
        lay.addWidget(QLabel('Şablonlar başlangıç alanlarını, ağı, tabloları ve çözücü ayarlarını içerir.'))
        self.case_source=self.path_row(lay,'Yeni PDF tablo klasörü',self.data_root/'pdf')
        self.case_form=DataForm(CaseOptions(platform='windows'),hidden=('platform',));lay.addWidget(scroll(self.case_form),1)
        lay.addWidget(button('Tablo ve constant dosyalarını hazırla',lambda:self.guard(self.export_case)));tabs.addTab(page,'Case ve modeller')
        edit=QWidget();e=QVBoxLayout(edit);bar=QHBoxLayout();self.files=QComboBox();bar.addWidget(self.files,1);bar.addWidget(button('Dosya aç',lambda:self.guard(self.load_editor)));bar.addWidget(button('Yedekle ve kaydet',lambda:self.guard(self.save_editor)));e.addLayout(bar)
        e.addWidget(QLabel('Sınır koşulları: 0/ • Ağ ve çözüm ayarları: system/ • Fiziksel modeller: constant/'))
        self.editor=QPlainTextEdit();e.addWidget(self.editor,1);tabs.addTab(edit,'Sınır koşulları ve sözlükler')
    def new_case(self):
        parent=QFileDialog.getExistingDirectory(self,'Yeni case için boş bir klasör seçin')
        if parent:self.set_case(create_case(TEMPLATES[self.template.currentText()],parent))
    def open_case(self):
        p=QFileDialog.getExistingDirectory(self,'OpenFOAM case klasörü')
        if p:self.guard(lambda:self.set_case(p))
    def set_case(self,p):
        solver=case_solver(p);self.case=Path(p).resolve();self.project.setText(f'FGM STUDIO  /  {self.case.name}  /  {solver}')
        self.editor_path=None;self.editor_original=None;self.editor.clear()
        self.case_form.set_values({'solver':solver,'region':fluid_regions(self.case)[0]})
        self.files.clear()
        for part in ('0','system','constant'):
            for f in sorted((self.case/part).rglob('*')):
                if f.is_file() and f.stat().st_size<2_000_000 and 'polyMesh' not in f.parts and f.suffix not in ('.npz','.png','.csv'):
                    self.files.addItem(f.relative_to(self.case).as_posix())
        self.statusBar().showMessage(str(self.case))
        control=(self.case/'system/controlDict').read_text(encoding='utf-8')
        for key,widget in self.run_controls.items():
            match=re.search(r'\b'+key+r'\s+([^;]+);',control)
            if match:widget.setText(match[1].strip())
        self.mesh.setChecked(not any((self.case/'constant'/r/'polyMesh').exists() for r in __import__('windows_runtime').all_regions(self.case)))
    def export_case(self):
        if not self.case:raise ValueError('Önce bir case açın veya oluşturun')
        options=self.case_form.values()
        if options['solver']!=case_solver(self.case):raise ValueError('Seçilen çözücü case ile aynı olmalı; farklı çözücü için yeni şablon oluşturun')
        request=self.request_file(dict(operation='export',source=self.case_source.text(),case=str(self.case),options=options))
        self.queue.submit('FGM constant dosyaları',[worker_command('studio',[request])],self.case);self.nav.setCurrentRow(2)
    def load_editor(self):
        if not self.case:return
        self.editor_path=self.case/self.files.currentText();self.editor_original=self.editor_path.read_text(encoding='utf-8');self.editor.setPlainText(self.editor_original)
    def save_editor(self):
        if not self.editor_path:raise ValueError('Önce dosyayı açın')
        if any(j and Path(j['cwd']).resolve()==self.case for j in [self.queue.current,*self.queue.pending]):raise ValueError('Çalışan veya sıradaki case dosyasını değiştirmeden önce işi durdurun')
        if self.editor_path.read_text(encoding='utf-8')!=self.editor_original:raise ValueError('Dosya dışarıdan değişti; yeniden açın')
        backup=self.case/'fgm-backups'/uuid.uuid4().hex/self.editor_path.relative_to(self.case);backup.parent.mkdir(parents=True,exist_ok=True);write_atomic(backup,self.editor_original)
        write_atomic(self.editor_path,self.editor.toPlainText());self.editor_original=self.editor.toPlainText();self.statusBar().showMessage('Yedeklendi ve kaydedildi')
    def build_jobs(self):
        page=QWidget();lay=QVBoxLayout(page);self.stack.addWidget(page);bar=QHBoxLayout()
        self.cpus=QSpinBox();self.cpus.setRange(1,os.cpu_count() or 1);bar.addWidget(QLabel('CPU'));bar.addWidget(self.cpus)
        self.mesh=QCheckBox('Önce blockMesh');self.mesh.setChecked(True);bar.addWidget(self.mesh);self.restart=QCheckBox('Son zamandan devam');bar.addWidget(self.restart)
        bar.addWidget(button('Case çalıştır',lambda:self.guard(self.run_case)));bar.addWidget(button('Yaz ve dur',lambda:self.guard(self.queue.stop_after_write)));bar.addWidget(button('İşi iptal et',lambda:self.guard(self.queue.cancel)));lay.addLayout(bar)
        settings=QHBoxLayout();self.run_controls={}
        for key,label,default in [('endTime','Bitiş zamanı / iterasyon','1'),('deltaT','Zaman adımı','1e-6'),('writeInterval','Yazma aralığı','1')]:
            w=QLineEdit(default);self.run_controls[key]=w;settings.addWidget(QLabel(label));settings.addWidget(w)
        lay.addLayout(settings)
        row=QHBoxLayout();row.addWidget(button('Sonuçları aç',self.show_results));row.addWidget(button('Seçili işin logunu aç',self.show_log));row.addWidget(button('Bekleyen işleri iptal et',self.queue.clear_pending));lay.addLayout(row)
        self.job_list=QListWidget();self.job_list.setMaximumHeight(140);lay.addWidget(self.job_list)
        split=QSplitter(Qt.Vertical);self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(15000);split.addWidget(self.log)
        self.resfig=Figure(layout='constrained');self.rescanvas=FigureCanvasQTAgg(self.resfig);split.addWidget(self.rescanvas);lay.addWidget(split,1)
        self.plot_timer=QTimer(self);self.plot_timer.setInterval(1500);self.plot_timer.timeout.connect(self.draw_residuals);self.plot_timer.start()
    def run_case(self):
        if not self.case:raise ValueError('Önce case açın')
        if any(j and j['cwd']==str(self.case) for j in [self.queue.current,*self.queue.pending]):raise ValueError('Aynı case zaten çalışıyor veya sırada')
        import math
        values={k:float(w.text()) for k,w in self.run_controls.items()}
        if any(not math.isfinite(v) or v<=0 for v in values.values()):raise ValueError('Çözüm süreleri sonlu ve pozitif olmalı')
        for key,value in values.items():self.runtime.dictionary(self.case,'system/controlDict',key,f'{value:g}')
        self.runtime.check();commands=pipeline(self.runtime,self.case,self.cpus.value(),self.mesh.isChecked(),self.restart.isChecked())
        self.residuals={};self.queue.submit(case_solver(self.case),commands,self.case)
    def refresh_jobs(self):
        if not hasattr(self,'job_list'):return
        self.job_list.clear()
        for j in reversed(self.queue.history):self.job_list.addItem(f"{j['state']}  •  {j['title']}  •  {j['step']}/{len(j['commands'])}")
    def show_log(self):
        i=self.job_list.currentRow()
        if i>=0:
            j=list(reversed(self.queue.history))[i];p=Path(j['log'])
            if p.exists():self.log.setPlainText(p.read_text(encoding='utf-8')[-2_000_000:])
    def log_output(self,text):
        self.log.moveCursor(QTextCursor.End);self.log.insertPlainText(text);self.log.moveCursor(QTextCursor.End)
        self.residual_buffer+=text;lines=self.residual_buffer.split('\n');self.residual_buffer=lines.pop()
        for line in lines:
            m=re.search(r'Solving for (\w+), Initial residual = ([\deE+.-]+)',line)
            if m:
                try:self.residuals.setdefault(m[1],[]).append(float(m[2]))
                except ValueError:pass
    def draw_residuals(self):
        if not self.residuals:return
        self.resfig.clear();ax=self.resfig.add_subplot()
        for k,v in self.residuals.items():ax.semilogy(range(1,len(v)+1),[max(x,1e-20) for x in v],label=k)
        ax.set(xlabel='Denklem çözümü sayısı',ylabel='Başlangıç artığı');ax.legend(ncol=5,fontsize=8);ax.grid(alpha=.2);self.rescanvas.draw_idle()
    def show_results(self):
        if self.case:
            self.nav.setCurrentRow(3);QApplication.processEvents();self.viewer.load(self.case)
    def runtime_check(self):
        self.guard(lambda:QMessageBox.information(self,'Yerel çalışma zamanı','Windows ikilileri mevcut:\n'+'\n'.join(self.runtime.check())))
    def closeEvent(self,event):
        if self.queue.current or self.queue.pending:
            QMessageBox.information(self,'İş devam ediyor','Kapatmadan önce çalışan işi durdurun; sıradaki işleri tamamlayın.');event.ignore()
        else:self.viewer.vtk.Finalize();event.accept()

def main():
    app=QApplication(sys.argv);app.setOrganizationName('FGM Studio');app.setApplicationName('FGM Studio')
    from professional_studio import RibbonStudio
    window=RibbonStudio();window.show()
    if '--ui-test' in sys.argv:
        index=sys.argv.index('--ui-test');dest=Path(sys.argv[index+1]);dest.mkdir(parents=True,exist_ok=True)
        def check():
            try:
                window.runtime.check();window.flame_form.controls['fuel_temperature'].setText('420')
                window.flame_form.controls['oxidizer_temperature'].setText('360')
                assert float(window.flame_form.controls['minimum_temperature'].text())==360
                from ribbon_check import check_workspace
                checks=check_workspace(window,dest)
                if '--case' in sys.argv:
                    window.set_case(sys.argv[sys.argv.index('--case')+1]);window.show_results()
                    window.viewer.time.setCurrentIndex(window.viewer.time.count()-1)
                    assert window.viewer.grid.GetNumberOfCells()>0
                    from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter
                    from vtkmodules.vtkIOImage import vtkPNGWriter
                    from vtkmodules.util.numpy_support import vtk_to_numpy
                    window.viewer.vtk.GetRenderWindow().Render()
                    shot=vtkWindowToImageFilter();shot.SetInput(window.viewer.vtk.GetRenderWindow());shot.ReadFrontBufferOff();shot.Update()
                    assert vtk_to_numpy(shot.GetOutput().GetPointData().GetScalars()).std()>1
                    writer=vtkPNGWriter();writer.SetFileName(str(dest/'frozen-vtk.png'));writer.SetInputConnection(shot.GetOutputPort());writer.Write()
                capture=window.grab()
                if '--case' in sys.argv:
                    from PySide6.QtGui import QPainter,QImage
                    from PySide6.QtCore import QPoint
                    painter=QPainter(capture);painter.drawImage(window.viewer.vtk.mapTo(window,QPoint(0,0)),QImage(str(dest/'frozen-vtk.png')));painter.end()
                capture.save(str(dest/'frozen-ui.png'));write_atomic(dest/'ui-result.json',json.dumps({'passed':True,'checks':checks}))
                app.exit(0)
            except Exception as exc:
                write_atomic(dest/'ui-result.json',json.dumps({'passed':False,'error':str(exc)}));app.exit(1)
        QTimer.singleShot(1500,check)
    return app.exec()
