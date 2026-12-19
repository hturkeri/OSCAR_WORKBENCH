"""Standalone FGM/PDF authoring application. No solver or VTK workspace."""
import json,os,sys,uuid
from pathlib import Path
from dataclasses import asdict
from PySide6.QtCore import Qt,QStandardPaths,QTimer,QUrl
from PySide6.QtGui import QTextCursor,QIcon,QPixmap,QPainter,QPen,QColor,QDesktopServices
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,
    QLabel,QListWidget,QStackedWidget,QTabWidget,QFormLayout,QLineEdit,QSpinBox,QCheckBox,
    QComboBox,QFileDialog,QMessageBox,QPlainTextEdit,QSplitter,QTableWidget,QTableWidgetItem,QHeaderView,QPushButton)
from gui_forms import DataForm,button,scroll
from fgm import Config
from openfoam_case import CaseOptions,validate_options
from native_jobs import JobQueue
from native_tables import TablePlot
from fgm_workflow import FGMWorkflow
from project_yaml import NewProjectDialog,YamlDialog,safe_name
from windows_runtime import worker_command,write_atomic
from output_files import inspect_output
from generator_navigation import install_navigation,sync_navigation,navigate_relative

class WorkerEnvironment:
    def environment(self):return os.environ.copy()

STYLE='''
QWidget {font-family:Segoe UI;font-size:12px;color:#24364a;}
QMainWindow {background:#f3f6fa;}
QListWidget {background:#e9eff6;border:0;padding:8px;}
QListWidget::item {padding:15px 8px;margin-bottom:4px;}
QListWidget::item:selected {background:#d4e6fa;color:#165c9f;border-left:3px solid #2275be;}
QPushButton {padding:8px 12px;border:1px solid #bfcddd;border-radius:4px;background:#fff;}
QPushButton:hover {background:#e7f2ff;}
QLineEdit,QComboBox,QSpinBox {padding:6px;border:1px solid #c5d2df;border-radius:3px;background:#fff;}
QTableWidget,QPlainTextEdit {background:white;border:1px solid #ccd7e2;}
QTabBar::tab {padding:9px 13px;} QTabBar::tab:selected {background:#dceafb;}
QScrollArea {border:0;background:#fff;}
'''

class GeneratorWindow(QMainWindow):
    def __init__(self,data_root=None):
        super().__init__();self.setWindowTitle('FGM PDF Generator 4.3.0');self.resize(1380,940);self.setStyleSheet(STYLE)
        self.data_root=Path(data_root or QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation));self.data_root.mkdir(parents=True,exist_ok=True)
        self.project_path=None;self.project_name='';self.yaml_state={};self._report_path=None
        self.workflow_done=set()
        self.queue=JobQueue(self.data_root/'jobs',WorkerEnvironment(),self)
        self.backend=QWidget(self);self.backend.hide()
        self.flame_form=DataForm(Config(),parent=self.backend)
        self.case_form=DataForm(CaseOptions(),hidden=('platform',),parent=self.backend)
        self.manual_min=QCheckBox(self.backend);self.overwrite=QCheckBox(self.backend);self.pdf_overwrite=QCheckBox(self.backend)
        self.manifold=QLineEdit(str(self.data_root/'manifold'),self.backend);self.pdf_source=QLineEdit(self.manifold.text(),self.backend)
        self.pdf_output=QLineEdit(str(self.data_root/'pdf'),self.backend)
        self.means=QSpinBox(self.backend);self.means.setRange(3,10000);self.means.setValue(32)
        self.pdf_grid_mode=QComboBox(self.backend);self.pdf_grid_mode.addItem('Tam düğüm sayısı','exact');self.pdf_grid_mode.addItem('Temel sayı + alev/ek düğümler','augmented')
        self.pdf_cpu=QSpinBox(self.backend);self.pdf_cpu.setRange(1,os.cpu_count() or 1);self.pdf_cpu.setValue(10)
        self.segs=QLineEdit('0,0.01,0.025,0.05,0.1,0.2,0.35,0.5,0.75,1',self.backend);self.extras=QLineEdit(self.backend)
        self.fgm_model=FGMWorkflow(self);self.fgm_model.hide();self.fgm_model.guard=self.guard
        central=QWidget();layout=QVBoxLayout(central);self.setCentralWidget(central)
        top=QHBoxLayout();brand=QLabel('FGM PDF Generator');brand.setStyleSheet('font-size:22px;font-weight:600;color:#17568d;');top.addWidget(brand);top.addStretch()
        self.project_actions=[]
        for title,fn in [('Proje oluştur',self.new_project),('Proje aç',self.open_project),('Kaydet',self.save_project)]:
            b=button(title,lambda checked=False,f=fn:self.guard(f));top.addWidget(b);self.project_actions.append(b)
        layout.addLayout(top);self.project_label=QLabel('Başlamak için bir proje oluşturun veya açın.');self.project_label.setWordWrap(True);layout.addWidget(self.project_label)
        self.split=QSplitter(Qt.Vertical);layout.addWidget(self.split,1)
        main=QWidget();row=QHBoxLayout(main);row.setContentsMargins(0,0,0,0);self.split.addWidget(main)
        self.steps=QListWidget();self.steps.setFixedWidth(225);self.steps.addItems(['1  Proje','2  Mekanizma','3  Akımlar ve C','4  Laminar manifold','5  PDF tablosu','6  OpenFOAM dosyaları','7  Tablo grafikleri']);row.addWidget(self.steps)
        body=QWidget();v=QVBoxLayout(body);row.addWidget(body,1)
        self.title=QLabel();self.title.setStyleSheet('font-size:20px;font-weight:600;padding:8px 0;');v.addWidget(self.title)
        self.tabs=QStackedWidget();v.addWidget(self.tabs,1)
        project=QWidget();pv=QVBoxLayout(project)
        helptext=QLabel('FGM tablosunu adım adım hazırlayın\n\n1. Projenizi oluşturun; çıktılar proje klasöründe tutulur.\n2. YAML seçin veya CHEMKIN + thermo + transport dosyalarını içe aktarın.\n3. Yakıt/oksitleyici akımlarını ve ilerleme değişkenini tanımlayın.\n4. Laminar manifold üretin veya mevcut manifoldu içe aktarın.\n5. Favre PDF tablosunu hesaplayın ve grafiklerle inceleyin.\n6. Hedef solver için constant dosyalarını dışa aktarın.');helptext.setWordWrap(True);helptext.setStyleSheet('font-size:15px;');pv.addWidget(helptext)
        self.project_summary=QLabel();self.project_summary.setWordWrap(True);pv.addWidget(self.project_summary);pv.addStretch();self.tabs.addWidget(project)
        # Recompose dedicated task pages; the old CFD application is never constructed.
        source_pages=[self.fgm_model.tabs.widget(i) for i in range(6)]
        for page in source_pages:self.fgm_model.tabs.removeTab(self.fgm_model.tabs.indexOf(page))
        self.tabs.addWidget(source_pages[0]);self.tabs.addWidget(source_pages[1])
        laminar=QTabWidget();laminar.addTab(source_pages[3],'Üretim');laminar.addTab(source_pages[2],'Çözüm kontrolleri');laminar.addTab(source_pages[5],'Model bilgileri');self.tabs.addWidget(laminar)
        self.tabs.addWidget(source_pages[4]);self.build_export();self.table_plot=TablePlot();self.tabs.addWidget(self.table_plot)
        self.fgm_model.tabs=self.tabs  # Imported manifold routes to step 5 (index 4).
        self.tabs.currentChanged.connect(lambda index:self.steps.setCurrentRow(index))
        self.steps.currentRowChanged.connect(self.select_step)
        self.notice=QLabel('Hazır.');self.notice.setWordWrap(True);v.addWidget(self.notice)
        self.fgm_model.status=self.notice
        footer=QHBoxLayout();self.back_button=button('Geri',lambda:navigate_relative(self,-1));footer.addWidget(self.back_button)
        footer.addStretch()
        self.next_button=button('İleri',lambda:navigate_relative(self,1));footer.addWidget(self.next_button);v.addLayout(footer)
        logs=QWidget();lv=QVBoxLayout(logs);bar=QHBoxLayout();self.job_status=QLabel('Üretim günlüğü');bar.addWidget(self.job_status,1)
        bar.addWidget(button('İşi iptal et',lambda:self.guard(self.queue.cancel)));lv.addLayout(bar)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(10000);lv.addWidget(self.log);self.split.addWidget(logs);self.split.setSizes([650,130])
        self.queue.output.connect(self.append_log);self.queue.changed.connect(self.job_changed);self.queue.finished.connect(self.completed)
        self.busy_buttons=[b for b in self.findChildren(QPushButton) if b.text() in ('Flamelet hesapla','PDF tablo hesapla','Doğrula ve dosya planını göster','OpenFOAM dosyalarını yaz')]
        from generator_atelier import install_atelier
        install_atelier(self, central, top, main, body, logs, footer, laminar, source_pages)
        from generator_mechanism import install_mechanism
        install_mechanism(self)
        from generator_export_ui import install_export_tabs
        from generator_graphics import install_graphics
        install_export_tabs(self);install_graphics(self)
        from generator_boundary_ui import install_boundary_editor
        install_boundary_editor(self)
        install_navigation(self)
        from generator_project_page import install_project_page
        install_project_page(self)
        from generator_project_info import install_project_info
        install_project_info(self)
        from generator_variance import install_variance_count
        install_variance_count(self)
        self.steps.setCurrentRow(0);self.steps.setEnabled(True)
        # Replacing page zero can leave the stack on page one without a row-change signal.
        self.select_step(0)
    def guard(self,fn):
        try:return fn()
        except Exception as exc:self.notice.setText('İşlem tamamlanamadı: '+str(exc));self.notice.show();self.append_log('\nHATA: '+str(exc)+'\n')
    def select_step(self,index):
        if index<0:return
        if index>0 and not self.project_path:
            self.steps.setCurrentRow(0);self.notice.setText('Devam etmek için proje oluşturun veya proje açın.');return
        if self.tabs.currentIndex()==2 and index!=2:
            try:self.fgm_model.config_values();self.workflow_done.add(2)
            except Exception:self.workflow_done.discard(2)
        if index==2 and self.project_path and hasattr(self,'mechanism_page') and not self.mechanism_page.ensure():
            self.steps.setCurrentRow(1);return
        self.tabs.setCurrentIndex(index);self.title.setText(self.steps.item(index).text())
        self.next_button.setVisible(index!=1)
        if hasattr(self,'atelier'):self.atelier.refresh()
        if index==6 and hasattr(self,'graphics_page'):self.graphics_page.refresh_source()
        self.refresh_steps()

    def refresh_steps(self):
        ready=bool(self.project_path)
        for b in self.project_actions[:2]:b.setVisible(self.steps.currentRow()==0)
        self.project_actions[2].setEnabled(ready)
        for i in range(1,7):
            item=self.steps.item(i)
            item.setFlags(item.flags() | Qt.ItemIsEnabled if ready else item.flags() & ~Qt.ItemIsEnabled)
        done=set(self.workflow_done) if ready else set()
        if ready:
            done.add(0)
            if hasattr(self,'mechanism_page') and self.mechanism_page.selected and self.fgm_model.gas is not None:done.add(1)
            if (Path(self.fgm_model.manifold.text())/'manifold.npz').is_file():done.add(3)
            if (Path(self.fgm_model.pdf_inputs['output'].text())/'table.npz').is_file():done.add(4)
        job=self.queue.current
        running={'Laminar manifold':3,'Favre PDF tablosu':4,'OpenFOAM thermo dosyaları':5,'Dosya planı':5}.get(job['title']) if job and job['state']=='Çalışıyor' else None
        for i,name in enumerate(['Proje','Mekanizma','Akımlar ve C','Manifold','PDF tablosu','OpenFOAM','Grafikler']):
            mark='▶ ' if i==running else ('✓ ' if i in done else '')
            item=self.steps.item(i);item.setText(f'{i+1:02d}  {name}');item.setData(Qt.UserRole,mark.strip())
            icon=QIcon()
            if mark:
                pix=QPixmap(16,16);pix.fill(Qt.transparent);p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(QColor('#d89632' if i==running else '#31b995'),2.4))
                if i==running:
                    p.drawLine(4,3,12,8);p.drawLine(12,8,4,13);p.drawLine(4,13,4,3)
                else:p.drawLine(2,8,6,12);p.drawLine(6,12,14,3)
                p.end();icon=QIcon(pix)
            item.setIcon(icon)
            self.steps.item(i).setToolTip('Hesaplanıyor' if i==running else ('Tamamlandı / çıktı mevcut' if i in done else 'Henüz tamamlanmadı'))
        sync_navigation(self)
    def update_tmin(self):
        if not self.manual_min.isChecked():self.flame_form.controls['minimum_temperature'].setText(str(min(float(self.flame_form.controls[k].text()) for k in ('fuel_temperature','oxidizer_temperature'))))
    def append_log(self,text):
        self.log.moveCursor(QTextCursor.End);self.log.insertPlainText(text)
        if hasattr(self,'atelier'):self.atelier.update_progress(text)
    def job_changed(self):
        job=self.queue.current;self.job_status.setText(job['title']+' — '+job['state'] if job else 'Üretim günlüğü • Hazır')
        busy=bool(job or self.queue.pending)
        for b in self.busy_buttons:b.setEnabled(not busy)
        if hasattr(self,'atelier'):self.atelier.job_changed(busy)
        self.refresh_steps()
    def require_project(self):
        if not self.project_path:raise ValueError('Önce bir proje oluşturun veya açın.')
    def idle(self):
        if self.queue.current or self.queue.pending:raise ValueError('Devam eden üretim tamamlanmalı veya iptal edilmeli.')
    def request(self,data):
        path=self.data_root/('request-'+uuid.uuid4().hex+'.json');write_atomic(path,json.dumps(data,ensure_ascii=False,indent=2));return path
    def submit(self,title,mode,args,report=None):
        self.idle();self._report_path=report;self.log.clear()
        self.atelier.start_progress(title)
        self.queue.submit(title,[worker_command(mode,args)],self.project_path.parent)
        self.notice.setText(title+' başladı.')
    def prepare_output(self,kind):
        edit,check=(self.manifold,self.overwrite) if kind=='manifold' else (self.pdf_output,self.pdf_overwrite)
        while True:
            if not edit.text().strip():raise ValueError('Çıktı klasörü boş olamaz.')
            path=Path(edit.text()).resolve()
            if kind=='pdf' and path==Path(self.pdf_source.text()).resolve():raise ValueError('Manifold ve PDF klasörleri ayrı olmalı.')
            if not inspect_output(path,kind) or check.isChecked():break
            dialog=QMessageBox(self);dialog.setWindowTitle('Önceki sonuçlar var');dialog.setText(str(path)+'\nBu klasördeki üretim sonuçları zaten var.')
            replace=dialog.addButton('Üzerine yaz',QMessageBox.AcceptRole);choose=dialog.addButton('Başka klasör',QMessageBox.ActionRole);cancel=dialog.addButton('İptal',QMessageBox.RejectRole);dialog.setDefaultButton(cancel);dialog.exec()
            if dialog.clickedButton()==replace:check.setChecked(True)
            elif dialog.clickedButton()==choose:
                target=QFileDialog.getExistingDirectory(self,'Çıktı klasörü',str(path.parent))
                if not target:return False
                if kind=='manifold' and Path(self.pdf_source.text()).resolve()==path:self.pdf_source.setText(target)
                edit.setText(target)
            else:return False
        if kind=='manifold':self.fgm_model.manifold.setText(edit.text());self.fgm_model.overwrite.setChecked(check.isChecked());self.fgm_model.pdf_inputs['source'].setText(self.pdf_source.text())
        else:self.fgm_model.pdf_inputs['output'].setText(edit.text());self.fgm_model.pdf_overwrite.setChecked(check.isChecked())
        self.save_project_to(self.project_path);return True
    def run_flame(self):
        self.require_project();self.idle()
        if not self.mechanism_page.ensure():raise ValueError('Önce Mekanizma adımında geçerli bir mekanizma seçin.')
        if not self.prepare_output('manifold'):return
        data=self.flame_form.values()
        if not self.manual_min.isChecked():data['minimum_temperature']=0.
        Config(**data).validate();args=['--config',self.request(data),'--output',self.manifold.text()]
        if self.overwrite.isChecked():args+=['--overwrite']
        self.submit('Laminar manifold','fgm.py',args)
    def run_pdf(self):
        self.require_project();self.idle()
        if not self.prepare_output('pdf'):return
        args=[self.pdf_source.text(),'--output',self.pdf_output.text(),'--mean-count',str(self.means.value()),'--segregations',self.segs.text(),'--max-cpu',str(self.pdf_cpu.value())]
        args+=['--mean-grid-mode',self.pdf_grid_mode.currentData()]
        if self.extras.text().strip():args+=['--extra-means',self.extras.text()]
        if self.pdf_overwrite.isChecked():args+=['--overwrite']
        self.submit('Favre PDF tablosu','pdf_table.py',args)
    def completed(self,ok):
        if ok and self.queue.current and self.queue.current['title']=='OpenFOAM thermo dosyaları':
            self.workflow_done.add(5)
            if self.project_path:self.save_project_to(self.project_path)
        self.atelier.finish_progress(ok)
        detail=next((line.strip() for line in reversed(self.log.toPlainText().splitlines()) if line.strip()),'')
        self.notice.setText('Üretim tamamlandı.' if ok else ('Üretim iptal edildi.' if self.queue.cancelled else 'İş tamamlanamadı: '+detail[-500:]))
        if ok and self._report_path and Path(self._report_path).exists():
            report=json.loads(Path(self._report_path).read_text(encoding='utf-8'))
            self.export_report.setPlainText('Dosyalar:\n'+'\n'.join(report['files'])+'\n\nGerekli kütüphaneler:\n'+'\n'.join(report['libraries'])+'\n\nCase entegrasyonu:\n'+'\n'.join(report['required_actions']))
            if report.get('input_contract',{}).get('generated_inputs_verified'):
                self.export_report.appendPlainText('\nFGM / thermo girdi kontrolü: gerekli dosyalar ve thermo tablo alanları doğrulandı.\nCase tarafından sağlanacak girdiler:\n'+'\n'.join(report['input_contract']['external_case_inputs']))
            if report.get('carrier_conservation'):
                self.export_report.appendPlainText('\nSayısal korunum kontrolü:\n'+json.dumps(report['carrier_conservation'],ensure_ascii=False,indent=2))
            if hasattr(self,'export_main_tabs'):self.export_main_tabs.setCurrentWidget(self.export_report)
            if not report.get('dry_run',True) and report.get('destination'):
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(report['destination'])):
                    self.notice.setText('Dosyalar yazıldı; klasör otomatik açılamadı: '+report['destination'])
        elif ok and self.queue.current and self.queue.current['title']=='Favre PDF tablosu':
            self.export_source.setText(self.pdf_output.text());self.guard(self.read_pdf_settings)
            self.save_project_to(self.project_path)
        self.refresh_summary()
    def build_export(self):
        page=QWidget();v=QVBoxLayout(page);self.tabs.addWidget(page)
        info=QLabel('Seçilen solver için constant, 0 ve system dosyaları hazırlanır. Mesh ve sınır şartları sekmesinde boundary okuyarak sıcaklıktan otomatik ha kullanabilirsiniz. Mevcut alanları değiştirmek için üzerine yazmayı seçin; system dosyaları korunur.');info.setWordWrap(True);v.addWidget(info)
        f=QFormLayout();self.export_source=QLineEdit();self.export_destination=QLineEdit();self.platform=QComboBox();self.platform.addItems(['linux','windows'])
        for label,edit in [('PDF kaynak klasörü',self.export_source),('Hedef case / dışa aktarma klasörü',self.export_destination)]:
            row=QHBoxLayout();row.addWidget(edit);row.addWidget(button('Seç…',lambda checked=False,e=edit:self.choose_dir(e)));f.addRow(label,row)
        f.addRow('Hedef platform',self.platform);v.addLayout(f)
        self.auto_liquid=QCheckBox('Sıvı türünü PDF tablosundaki yakıttan otomatik al');self.auto_liquid.setChecked(True);v.addWidget(self.auto_liquid)
        v.addWidget(button('PDF bilgilerini ve sıvı türünü oku',lambda:self.guard(self.read_pdf_settings)))
        self.export_source.editingFinished.connect(lambda:self.guard(self.read_pdf_settings) if self.export_source.text().strip() else None)
        export_tabs=QTabWidget();v.addWidget(export_tabs,1);export_tabs.addTab(scroll(self.case_form),'Solver ve akışkan')
        solid=QWidget();sv=QVBoxLayout(solid);self.keep_solids=QCheckBox('CHT katı thermo dosyaları hedef case içinde mevcut; koru');sv.addWidget(self.keep_solids)
        self.solids=QTableWidget(0,6);self.solids.setHorizontalHeaderLabels(['Bölge','ρ [kg/m³]','Cp [J/kg/K]','k [W/m/K]','Hf [J/kg]','Mol ağırlığı']);self.solids.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);sv.addWidget(self.solids)
        r=QHBoxLayout();r.addWidget(button('Katı bölge ekle',self.add_solid));r.addWidget(button('Seçileni kaldır',lambda:self.solids.removeRow(self.solids.currentRow())));sv.addLayout(r)
        sv.addWidget(QLabel('Katı model: sabit izotropik iletkenlik, sabit yoğunluk ve Cp. Malzeme değerlerini siz girin.'));export_tabs.addTab(solid,'CHT katı bölgeleri')
        self.export_report=QPlainTextEdit();self.export_report.setReadOnly(True);export_tabs.addTab(self.export_report,'Dosya planı / rapor')
        row=QHBoxLayout();row.addWidget(button('Doğrula ve dosya planını göster',lambda:self.guard(lambda:self.export_files(True))))
        row.addWidget(button('OpenFOAM dosyalarını yaz',lambda:self.guard(lambda:self.export_files(False))));v.addLayout(row)
        self.case_form.controls['solver'].currentTextChanged.connect(self.export_visibility);self.export_visibility()
    def choose_dir(self,edit):
        folder=QFileDialog.getExistingDirectory(self,'Klasör seç',edit.text())
        if folder:
            edit.setText(folder)
            if edit is self.export_source:self.guard(self.read_pdf_settings)
    def add_solid(self):
        row=self.solids.rowCount();self.solids.insertRow(row)
        for col,value in enumerate(['wall' if row==0 else f'solid{row+1}','','','','0','1']):self.solids.setItem(row,col,QTableWidgetItem(value))
    def export_visibility(self):
        solver=self.case_form.controls['solver'].currentText();cht=solver.startswith('cht');spray='Spray' in solver or solver=='sprayFGMFoam'
        hidden=set()
        if not cht:hidden.add('region')
        if not spray:hidden.update(('liquid','cloud_active','liquid_temperature','emissivity','mass_flow','duration','diameter','speed','position','direction','parcel_radiation'))
        if hasattr(self,'export_field_rows'):
            for key,(form,widget) in self.export_field_rows.items():form.setRowVisible(widget,key not in hidden)
            if (self.export_subtabs.currentIndex()==3 and not spray) or (self.export_subtabs.currentIndex()==4 and not cht):self.export_subtabs.setCurrentIndex(0)
            self.export_subtabs.setTabEnabled(3,spray);self.export_subtabs.setTabEnabled(4,cht)
            if not self.export_subtabs.isTabEnabled(self.export_subtabs.currentIndex()):self.export_subtabs.setCurrentIndex(0)
        else:self.case_form.show_fields(set(self.case_form.controls)-hidden)
        self.solids.setEnabled(cht);self.keep_solids.setEnabled(cht)
        if not cht:self.case_form.controls['region'].setText('')
        elif not self.case_form.controls['region'].text():self.case_form.controls['region'].setText('gas')
        if not spray:self.case_form.controls['cloud_active'].setChecked(False);self.case_form.controls['parcel_radiation'].setChecked(False)
        if solver=='reactingFGMFoam':self.case_form.controls['radiation'].setChecked(False)
        self.case_form.controls['radiation'].setEnabled(solver!='reactingFGMFoam')
    def read_pdf_settings(self):
        source=Path(self.export_source.text());meta=json.loads((source/'metadata.json').read_text(encoding='utf-8'))
        if meta.get('schema')!='fgm-pdf-3':raise ValueError('Tamamlanmış fgm-pdf-3 tablosu seçin.')
        cfg=meta['source_metadata']['config'];self.case_form.set_values({'pressure':cfg['pressure'],'mechanism':cfg['mechanism']});self.notice.setText('PDF basıncı ve mekanizması okundu.')
        from liquid_names import table_liquid_name
        if self.auto_liquid.isChecked():
            liquid=table_liquid_name(cfg);self.case_form.controls['liquid'].setText(liquid)
            self.notice.setText('PDF basıncı, mekanizması ve sıvı türü okundu: '+liquid if liquid else 'Yakıt birden fazla tür içeriyor. Otomatik sıvı seçimini kapatıp sıvı türünü elle girin.')
    def export_files(self,dry_run=False):
        self.require_project();self.idle()
        if not self.export_source.text().strip() or not self.export_destination.text().strip():raise ValueError('Kaynak PDF ve hedef klasörü seçin.')
        if self.auto_liquid.isChecked():
            from liquid_names import table_liquid_name
            metadata=json.loads((Path(self.export_source.text())/'metadata.json').read_text(encoding='utf-8'))
            liquid=table_liquid_name(metadata['source_metadata']['config'])
            solver=self.case_form.controls['solver'].currentText()
            if not liquid and ('Spray' in solver or solver=='sprayFGMFoam'):raise ValueError('Birden fazla yakıt türü var; otomatik sıvı seçimini kapatıp sıvı türünü elle girin.')
            if liquid:self.case_form.controls['liquid'].setText(liquid)
        options=self.case_form.values();options['platform']=self.platform.currentText();cht,_=validate_options(CaseOptions(**options));solids=[]
        if cht and not self.keep_solids.isChecked():
            for row in range(self.solids.rowCount()):solids.append({key:self.solids.item(row,col).text().strip() for col,key in enumerate(('region','rho','Cp','kappa','Hf','molWeight'))})
            if not solids:raise ValueError('CHT için katı malzeme verilerini girin veya mevcut katı dosyalarını korumayı seçin.')
        elif cht:
            constant=Path(self.export_destination.text())/'constant'
            existing=[p for p in constant.glob('*/thermophysicalProperties') if p.parent.name!=options['region'] and 'heSolidThermo' in p.read_text(encoding='utf-8')]
            if not existing:raise ValueError('Hedef klasörde mevcut heSolidThermo katı bölge dosyası bulunamadı. Katı malzeme verilerini girin.')
        report=self.data_root/('export-report-'+uuid.uuid4().hex+'.json')
        request=self.request(dict(source=self.export_source.text(),destination=self.export_destination.text(),options=options,solids=solids,dry_run=dry_run,report=str(report),write_case_files=True,boundary_setup=self.boundary_editor.request()))
        self.save_project_to(self.project_path);self.submit('Dosya planı' if dry_run else 'OpenFOAM thermo dosyaları','generator-export',[request],report)
    def project_data(self):
        return dict(schema='fgm-generator-1',project_name=self.project_name,flame=self.flame_form.values(),manual_min=self.manual_min.isChecked(),yaml=self.yaml_state,
            ui=dict(counterflow_override=self.atelier.edit_k.isChecked(),mechanism_selected=self.mechanism_page.selected or self.fgm_model.gas is not None,workflow_done=sorted(self.workflow_done)),
            paths=dict(manifold=self.manifold.text(),pdf_source=self.pdf_source.text(),pdf_output=self.pdf_output.text()),
            pdf=dict(means=self.means.value(),segregations=self.segs.text(),extras=self.extras.text(),cpu=self.pdf_cpu.value(),mean_grid_mode=self.pdf_grid_mode.currentData()),
            export=dict(boundary=self.boundary_editor.state(),source=self.export_source.text(),destination=self.export_destination.text(),platform=self.platform.currentText(),options=self.case_form.values(),keep_solids=self.keep_solids.isChecked(),auto_liquid=self.auto_liquid.isChecked(),
                solids=[[self.solids.item(r,c).text() for c in range(6)] for r in range(self.solids.rowCount())]))
    def save_project_to(self,path):
        write_atomic(Path(path),json.dumps(self.project_data(),ensure_ascii=False,indent=2));self.project_path=Path(path);self.refresh_summary()
    def save_project(self):self.require_project();self.fgm_model.apply();self.save_project_to(self.project_path);self.notice.setText('Proje kaydedildi.')
    def create_project_at(self,name,parent):
        self.idle();name=safe_name(name);folder=Path(parent).resolve()/name;folder.mkdir()
        self.workflow_done=set()
        self.project_name=name;self.project_path=folder/(name+'.fgmproj');self.yaml_state={};self.flame_form.set_values(asdict(Config()));self.manual_min.setChecked(False)
        self.overwrite.setChecked(False);self.pdf_overwrite.setChecked(False);self.means.setValue(32);self.pdf_grid_mode.setCurrentIndex(0);self.pdf_cpu.setValue(10);self.segs.setText('0,0.01,0.025,0.05,0.1,0.2,0.35,0.5,0.75,1');self.extras.clear()
        self.manifold.setText(str(folder/'manifold'));self.pdf_source.setText(self.manifold.text());self.pdf_output.setText(str(folder/'pdf'))
        self.export_source.setText(self.pdf_output.text());self.export_destination.setText(str(folder/'openfoam'))
        self.case_form.set_values(asdict(CaseOptions()));self.solids.setRowCount(0);self.keep_solids.setChecked(False);self.platform.setCurrentText('linux')
        self.auto_liquid.setChecked(True)
        self.boundary_editor.restore({})
        self.atelier.restore_k(False);self.fgm_model.reload();self.mechanism_page.reset(False);self.save_project_to(self.project_path);self.atelier.restore_k(False);self.steps.setCurrentRow(1);return folder
    def new_project(self):
        dialog=NewProjectDialog(self,self.project_path.parent if self.project_path else Path.home())
        if dialog.exec():self.create_project_at(dialog.name.text(),dialog.folder.text())
    def open_project(self):
        path=QFileDialog.getOpenFileName(self,'FGM projesi aç','','FGM projesi (*.fgmproj)')[0]
        if path:self.load_project_from(path)
    def load_project_from(self,path):
        self.idle();data=json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('schema') not in (1,'fgm-generator-1'):raise ValueError('Desteklenmeyen proje biçimi.')
        self.workflow_done=set(data.get('ui',{}).get('workflow_done',[])) & {2,5,6}
        self.project_path=Path(path);self.project_name=data.get('project_name',Path(path).stem);self.yaml_state=data.get('yaml',{})
        self.flame_form.set_values(data['flame']);self.manual_min.setChecked(data.get('manual_min',False));self.update_tmin()
        for key in ('manifold','pdf_source','pdf_output'):getattr(self,key).setText(data['paths'][key])
        pdf=data['pdf'];self.means.setValue(pdf['means']);self.pdf_cpu.setValue(pdf['cpu']);self.segs.setText(pdf['segregations']);self.extras.setText(pdf['extras'])
        self.pdf_grid_mode.setCurrentIndex(self.pdf_grid_mode.findData(pdf.get('mean_grid_mode','augmented')))
        export=data.get('export',{});self.export_source.setText(export.get('source',self.pdf_output.text()));self.export_destination.setText(export.get('destination',str(self.project_path.parent/'openfoam')))
        self.case_form.set_values(export.get('options',data.get('case_options',asdict(CaseOptions()))));self.platform.setCurrentText(export.get('platform','linux'))
        self.solids.setRowCount(0)
        for values in export.get('solids',[]):
            self.add_solid();r=self.solids.rowCount()-1
            for c,value in enumerate(values):self.solids.item(r,c).setText(value)
        self.keep_solids.setChecked(export.get('keep_solids',False));self.fgm_model.reload()
        self.boundary_editor.restore(export.get('boundary',{}))
        self.atelier.restore_k(data.get('ui',{}).get('counterflow_override',float(data['flame'].get('counterflow_k',500))!=500))
        self.refresh_summary();self.steps.setCurrentRow(1)
        self.auto_liquid.setChecked(export.get('auto_liquid',True))
        self.mechanism_page.reset(data.get('ui',{}).get('mechanism_selected',True))
        self.refresh_steps()
    def refresh_summary(self):
        if not self.project_path:return
        self.project_label.setText(self.project_name+'  •  '+str(self.project_path.parent));self.setWindowTitle('FGM PDF Generator 4.3.0 — '+self.project_name)
        self.project_summary.setText('Manifold: '+self.manifold.text()+'\nPDF: '+self.pdf_output.text()+'\nOpenFOAM: '+self.export_destination.text())
        if hasattr(self,'atelier'):self.atelier.refresh()
        self.refresh_steps()
    def open_yaml(self):
        self.require_project();dialog=YamlDialog(self,self.project_path.parent,self.yaml_state,self.use_yaml);dialog.exec();self.save_project_to(self.project_path)
    def use_yaml(self,path):
        self.mechanism_page.accept_path(path)
    def closeEvent(self,event):
        if self.queue.current or self.queue.pending:QMessageBox.information(self,'Üretim devam ediyor','Önce üretimi tamamlayın veya işi iptal edin.');event.ignore()
        else:event.accept()

def main():
    app=QApplication(sys.argv);app.setOrganizationName('FGM Studio');app.setApplicationName('FGM PDF Generator')
    window=GeneratorWindow();window.show()
    if '--ui-test' in sys.argv:
        dest=Path(sys.argv[sys.argv.index('--ui-test')+1]);dest.mkdir(parents=True,exist_ok=True)
        def check():
            try:
                assert window.tabs.count()==7 and not hasattr(window,'viewer')
                assert window.tabs.currentWidget() is window.project_home
                assert all(b.isVisible() for b in window.project_actions[:2])
                import tempfile
                window._test_project=tempfile.TemporaryDirectory(dir=dest)
                window.create_project_at('UI test',window._test_project.name)
                defaults=window.flame_form.values()
                assert (defaults['z_count'],defaults['c_count'],defaults['defect_number'])==(32,101,11)
                assert defaults['progress']=='CO:1,CO2:1'
                assert window.means.value()==32 and window.pdf_grid_mode.currentData()=='exact'
                assert len(window.segs.text().split(','))==10
                window.mechanism_page.accept_path('gri30.yaml')
                for i in range(7):window.steps.setCurrentRow(i);app.processEvents();assert window.tabs.currentIndex()==i
                window.steps.setCurrentRow(0);window.grab().save(str(dest/'generator.png'))
                from generator_case_check import check_case_editor
                write_atomic(dest/'case-editor-result.json',json.dumps(check_case_editor(window,dest,app)))
                write_atomic(dest/'ui-result.json',json.dumps({'passed':True,'steps':7,'solver_workspace':False,'flamelet_dimensions':[32,101,11],'pdf_dimensions':[32,10,101,11],'progress':defaults['progress'],'pdf_mean_grid':'exact'}));app.exit(0)
            except Exception as exc:write_atomic(dest/'ui-result.json',json.dumps({'passed':False,'error':str(exc)}));app.exit(1)
        QTimer.singleShot(1000,check)
    return app.exec()
