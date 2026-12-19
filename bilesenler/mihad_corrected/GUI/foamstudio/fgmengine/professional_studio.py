"""Dockable native engineering workspace over the tested FGM engines."""
import json
from pathlib import Path
from PySide6.QtCore import Qt,QSettings
from PySide6.QtGui import QAction,QKeySequence
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QTabWidget,QTabBar,
    QDockWidget,QTreeWidget,QTreeWidgetItem,QStackedWidget,QLabel,QGroupBox,
    QFileDialog,QPlainTextEdit,QFormLayout,QMessageBox,QSizePolicy,QScrollArea)
from native_studio import Studio,button,scroll
from windows_runtime import write_atomic,case_solver,preflight

STYLE='''
QWidget {font-family:Segoe UI;font-size:12px;color:#243349;}
QMainWindow {background:#e9edf2;}
QDockWidget::title {background:#e6ebf1;padding:7px;font-weight:600;}
QTreeWidget,QPlainTextEdit,QListWidget {background:#fff;border:1px solid #d4dce6;}
QTreeWidget::item,QListWidget::item {padding:5px;}
QTreeWidget::item:selected,QListWidget::item:selected {background:#dcecff;color:#174e86;}
QPushButton {padding:6px 10px;border:1px solid #c6d1df;border-radius:3px;background:#f8fafc;}
QPushButton:hover {background:#e5f0ff;border-color:#4381c4;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox {background:white;padding:5px;border:1px solid #c6d1df;border-radius:2px;}
QTabWidget::pane {border:1px solid #cbd5e1;background:#fff;}
QTabBar::tab {padding:9px 16px;background:#edf1f6;border-bottom:2px solid transparent;}
QTabBar::tab:selected {background:#fff;border-bottom:2px solid #2778c7;color:#175c9e;}
QGroupBox {border:1px solid #d7dfe8;margin-top:14px;padding:12px 6px 5px;font-weight:600;}
QGroupBox::title {subcontrol-origin:margin;left:9px;}
QStatusBar {background:#edf3fa;color:#395672;}
'''

class RibbonStudio(Studio):
    def __init__(self,data_root=None):
        super().__init__(data_root)
        self.settings=QSettings(str(self.data_root/'workspace-v3.ini'),QSettings.IniFormat)
        self.project_path=None;self._job_log=None;self.project_name='';self.yaml_state={}
        self.setWindowTitle('FGM Studio 3.0 — Şeritli çalışma alanı')
        self.setStyleSheet(STYLE)
        old=self.takeCentralWidget();self._legacy=old;old.hide()
        self.nav.currentRowChanged.disconnect()
        tables=self.stack.widget(0);cases=self.stack.widget(1);jobs=self.stack.widget(2)
        self.properties=QStackedWidget()
        self.property_pages={}
        def prop(key,widget):
            self.property_pages[key]=widget;self.properties.addWidget(widget)
        prop('flame',tables.widget(0));prop('pdf',tables.widget(0))
        # Reparenting removes pages from their former tab widget.
        prop('case',cases.widget(0))
        editor=cases.widget(0)
        self.inspector_title=QLabel('Özellikler');self.inspector_title.setWordWrap(True)
        self.inspector_title.setStyleSheet('font-weight:600;padding:8px;color:#175c9e')
        inspector=QWidget();iv=QVBoxLayout(inspector);iv.setContentsMargins(5,5,5,5)
        iv.addWidget(self.inspector_title);iv.addWidget(self.properties,1)
        self.tree=QTreeWidget();self.tree.setHeaderHidden(True);self.tree.setMinimumWidth(190)
        self.tree.itemClicked.connect(self.select_node)
        self.tree_dock=self.dock('model','Simülasyon ağacı',self.tree,Qt.LeftDockWidgetArea)
        self.property_dock=self.dock('properties','Görev / özellikler',inspector,Qt.LeftDockWidgetArea)
        self.splitDockWidget(self.tree_dock,self.property_dock,Qt.Horizontal)
        self.monitors=QTabWidget()
        self.monitors.addTab(self.rescanvas,'Yakınsama');self.monitors.addTab(self.log,'Canlı log')
        jobpage=QWidget();jl=QVBoxLayout(jobpage);jl.addWidget(self.job_list)
        self.job_list.setMaximumHeight(16777215)
        row=QHBoxLayout();row.addWidget(button('Seçili log',self.show_log));row.addWidget(button('Bekleyenleri iptal et',self.queue.clear_pending));jl.addLayout(row)
        self.monitors.addTab(jobpage,'İş kuyruğu')
        self.history_log=QPlainTextEdit();self.history_log.setReadOnly(True);self.monitors.addTab(self.history_log,'Geçmiş log')
        self.diagnostics=QPlainTextEdit();self.diagnostics.setReadOnly(True);self.monitors.addTab(self.diagnostics,'Kontroller')
        self.monitor_dock=self.dock('monitors','Çözüm izleme',self.monitors,Qt.BottomDockWidgetArea)
        solve=QWidget();sl=QVBoxLayout(solve);sf=QFormLayout();sf.addRow('CPU',self.cpus)
        for key,w in self.run_controls.items():sf.addRow({'endTime':'Bitiş zamanı / iterasyon','deltaT':'Zaman adımı','writeInterval':'Yazma aralığı'}[key],w)
        sl.addLayout(sf);sl.addWidget(self.mesh);sl.addWidget(self.restart)
        sl.addWidget(button('Çözümü başlat',lambda:self.guard(self.run_case)));sl.addStretch();prop('solve',solve)
        self.tabs=QTabWidget();self.tabs.setDocumentMode(True)
        self.tabs.setMinimumWidth(350);self.tabs.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
        self.overview=QPlainTextEdit();self.overview.setReadOnly(True)
        self.tabs.addTab(self.overview,'Model özeti');self.tabs.addTab(self.viewer,'Sahne 1')
        self.tabs.addTab(self.table_plot,'FGM grafikleri');self.tabs.addTab(editor,'Sözlük düzenleyici')
        from fgm_workflow import FGMWorkflow
        self.fgm_model=FGMWorkflow(self);self.tabs.addTab(self.fgm_model,'FGM modeli')
        self.editor_page=editor
        prop('scene',scroll(self.viewer.controls))
        self.tabs.currentChanged.connect(self.scene_selected)
        center=QWidget();cv=QVBoxLayout(center);cv.setContentsMargins(0,0,0,0);cv.setSpacing(0)
        self.workflow=QTabBar();self.workflow.addTab('Model hazırlama');self.workflow.addTab('FGM tabloları');self.workflow.addTab('Çözüm');self.workflow.addTab('Sonuçlar')
        cv.addWidget(self.workflow);self.ribbon=QStackedWidget()
        ribbon_scroll=QScrollArea();ribbon_scroll.setWidgetResizable(True);ribbon_scroll.setWidget(self.ribbon)
        ribbon_scroll.setFixedHeight(106);ribbon_scroll.setFrameShape(QScrollArea.NoFrame)
        cv.addWidget(ribbon_scroll);cv.addWidget(self.tabs,1)
        self.setCentralWidget(center)
        self.build_ribbon();self.workflow.currentChanged.connect(self.change_workspace)
        self.nav.currentRowChanged.connect(lambda i:self.workflow.setCurrentIndex({0:1,1:0,2:2,3:3}[i]))
        self.build_menu();self.rebuild_tree();self.change_workspace(0)
        self.queue.changed.connect(self.job_changed)
        self.queue.finished.connect(lambda ok:self.rebuild_tree())
        self.resize(1540,960);self.default_state=self.saveState()
        if self.settings.contains('geometry'):self.restoreGeometry(self.settings.value('geometry'))
        if self.settings.contains('docks'):self.restoreState(self.settings.value('docks'))
        self.resizeDocks([self.tree_dock,self.property_dock],[235,390],Qt.Horizontal)
        self.resizeDocks([self.monitor_dock],[220],Qt.Vertical)
        self.project.setParent(self);self.project.hide()

    def dock(self,name,title,widget,area):
        d=QDockWidget(title,self);d.setObjectName(name);d.setWidget(widget);self.addDockWidget(area,d);return d

    def build_menu(self):
        for title,entries in [('Dosya',[('Proje oluştur…',self.new_project,'Ctrl+N'),('Proje aç…',self.open_project,'Ctrl+O'),('Proje kaydet',self.save_project,'Ctrl+S'),('Case aç…',self.open_case,None)]),
                              ('YAML',[('YAML oluştur…',self.open_yaml,None)]),
                              ('FGM',[('FGM modelini düzenle…',lambda:self.open_fgm(0),None)]),
                              ('Görünüm',[]),('Araçlar',[('Yerel çalışma zamanı',self.runtime_check,None),('Case kontrolü',self.check_case,None)])]:
            menu=self.menuBar().addMenu(title)
            for label,fn,key in entries:
                a=QAction(label,self);a.triggered.connect(lambda checked=False,f=fn:self.guard(f))
                if key:a.setShortcut(QKeySequence(key))
                menu.addAction(a)
            if title=='Görünüm':
                for dock in (self.tree_dock,self.property_dock,self.monitor_dock):menu.addAction(dock.toggleViewAction())
                menu.addAction('Varsayılan yerleşim',lambda:self.restoreState(self.default_state))

    def build_ribbon(self):
        common=('Proje',[('Proje oluştur',self.new_project),('Case aç',self.open_case),('Proje kaydet',self.save_project)])
        groups=[
            [common,('Model',[('Yeni case',lambda:self.inspect('case','Yeni case')),('Fizik / modeller',lambda:self.select_key('physics')),('Sözlükler',lambda:self.tabs.setCurrentWidget(self.editor_page))]),('Doğrulama',[('Case kontrolü',self.check_case),('Windows çalışma zamanı',self.runtime_check)])],
            [common,('FGM modeli',[('Kimya',lambda:self.open_fgm(0)),('Sınır koşulları',lambda:self.open_fgm(1)),('Flamelet',lambda:self.open_fgm(3)),('PDF tablo',lambda:self.open_fgm(4))]),('Analiz',[('Tablo grafikleri',lambda:self.tabs.setCurrentWidget(self.table_plot)),('Denge karşılaştırması',self.table_plot.equilibrium)])],
            [common,('Çalıştır',[('Başlat',self.run_case),('Yaz ve dur',self.queue.stop_after_write),('İptal et',self.queue.cancel)]),('İzleme',[('Canlı log',lambda:self.show_monitor(1)),('İş kuyruğu',lambda:self.show_monitor(2)),('Sonuçları yükle',self.show_results)])],
            [common,('Sahne',[('Sonuçları yükle',self.show_results),('Yüzey',lambda:self.scene_mode('Yüzey')),('Kesit',lambda:self.scene_mode('Kesit')),('Akım çizgisi',lambda:self.scene_mode('Akım çizgisi'))]),('Dışa aktar',[('PNG',self.viewer.png),('Nokta CSV',self.viewer.csv),('FGM grafikleri',lambda:self.tabs.setCurrentWidget(self.table_plot))])]
        ]
        for groupset in groups:
            page=QWidget();row=QHBoxLayout(page);row.setContentsMargins(6,0,6,5)
            for title,commands in groupset:
                group=QGroupBox(title);h=QHBoxLayout(group)
                for label,fn in commands:h.addWidget(button(label,lambda checked=False,f=fn:self.guard(f)))
                row.addWidget(group)
            row.addStretch();self.ribbon.addWidget(page)

    def change_workspace(self,index):
        self.ribbon.setCurrentIndex(index)
        if index==0:self.inspect('case','Case ve fiziksel modeller');self.tabs.setCurrentWidget(self.overview)
        elif index==1:self.inspect('flame','Laminar alev');self.tabs.setCurrentWidget(self.fgm_model);self.focus_fgm()
        elif index==2:self.inspect('solve','Çözüm ayarları');self.show_monitor(0)
        else:self.inspect('scene','Sahne özellikleri');self.tabs.setCurrentWidget(self.viewer)

    def inspect(self,key,title,fields=None):
        self.properties.setCurrentWidget(self.property_pages[key]);self.inspector_title.setText(title);self.property_dock.show()
        if key=='case':self.case_form.show_fields(fields)
        if key=='flame':self.flame_form.show_fields(fields)

    def show_monitor(self,index):self.monitor_dock.show();self.monitors.setCurrentIndex(index)
    def scene_selected(self,index):
        if self.tabs.widget(index) is self.viewer:self.inspect('scene','Sahne özellikleri')
        elif self.tabs.widget(index) is self.fgm_model:self.focus_fgm()
    def focus_fgm(self):
        self.property_dock.hide()
        if not self.queue.current and not self.queue.pending:self.monitor_dock.hide()
        self.resizeDocks([self.tree_dock],[235],Qt.Horizontal)
        self.resizeDocks([self.monitor_dock],[130],Qt.Vertical)
    def open_fgm(self,index=0):
        self.workflow.setCurrentIndex(1);self.tabs.setCurrentWidget(self.fgm_model)
        self.fgm_model.tabs.setCurrentIndex(index);self.focus_fgm()
    def scene_mode(self,mode):
        self.tabs.setCurrentWidget(self.viewer);self.viewer.mode.setCurrentText(mode);self.viewer.draw()

    def rebuild_tree(self):
        self.tree.clear();self.nodes={}
        def node(parent,title,key):
            x=QTreeWidgetItem(parent,[title]);x.setData(0,Qt.UserRole,key);self.nodes[key]=x;return x
        root=node(self.tree,self.case.name if self.case else (self.project_name or 'Yeni simülasyon'),'model')
        node(root,'Case ve ağ sözlükleri','dictionary')
        physics=node(root,'Fizik ve modeller','physics')
        node(physics,'FGM / termofizik','thermo');node(physics,'Türbülans','turbulence');node(physics,'Gaz radyasyonu','radiation');node(physics,'Damlacıklar','spray')
        bounds=node(root,'Alanlar ve sınır koşulları','boundaries')
        if self.case:
            for i in range(self.files.count()):
                name=self.files.itemText(i)
                if name.startswith('0/'):node(bounds,name,'file:'+name)
        fgm=node(root,'FGM tabloları','fgm');node(fgm,'Laminar manifold','flame');node(fgm,'Favre PDF','pdf');node(fgm,'Grafikler / entalpi / denge','plots')
        for index,title in enumerate(('Kimya / mekanizma','Sınır koşulları / türler','Kontrol','Flamelet hesaplama','PDF tablo hesaplama','Termofizik özellikleri')):node(fgm,title,'fgm:'+str(index))
        solution=node(root,'Çözüm','solve');node(solution,'İş kuyruğu','queue');node(solution,'Ön kontroller','checks')
        node(root,'Sonuç sahnesi','scene');self.tree.expandToDepth(1)
        self.overview.setPlainText(('Proje: '+self.project_name+'\nKlasör: '+str(self.project_path.parent)+'\n\n' if self.project_path else '')+('Case: '+str(self.case)+'\nÇözücü: '+case_solver(self.case)+'\n\n' if self.case else 'Henüz bir case açılmadı.\n\n')+
            '1. Model hazırlama: şablon seçin veya mevcut case açın.\n2. FGM tabloları: laminar manifold ve PDF üretin.\n3. Model özellikleri: PDF tablosunu constant dosyalarına aktarın.\n4. Çözüm: CPU ve zaman ayarlarıyla yerel işi başlatın.\n5. Sonuçlar: kayıtlı alanları, kesitleri ve FGM grafiklerini inceleyin.\n\nTüm sahneler ve grafikler açılan dosyaların gerçek verilerini gösterir.\nYerel Windows EXE / DLL • WSL gerektirmez.')

    def select_key(self,key):
        item=self.nodes[key];self.tree.setCurrentItem(item);self.select_node(item,0)
    def select_node(self,item,column):
        key=item.data(0,Qt.UserRole)
        fields={'thermo':('solver','region','mechanism','pressure','pressure_tolerance','enforce_pressure_tolerance','overwrite','backup'),
                'turbulence':('turbulence','sct','variance_dissipation','overwrite','backup'),
                'radiation':('radiation','absorption','emission','overwrite','backup'),
                'spray':('liquid','cloud_active','parcel_radiation','liquid_temperature','emissivity','mass_flow','duration','diameter','speed','position','direction','gravity','overwrite','backup')}
        if key in fields:self.inspect('case',item.text(0),fields[key])
        elif key in ('model','physics'):self.inspect('case',item.text(0));self.tabs.setCurrentWidget(self.overview)
        elif key.startswith('fgm:'):self.open_fgm(int(key.split(':')[1]))
        elif key in ('fgm','flame'):self.inspect('flame','Laminar manifold');self.open_fgm(0 if key=='fgm' else 3)
        elif key=='pdf':self.open_fgm(4);self.properties.setCurrentWidget(self.property_pages['pdf'])
        elif key=='plots':self.tabs.setCurrentWidget(self.table_plot)
        elif key=='solve':self.inspect('solve','Çözüm ayarları')
        elif key=='queue':self.show_monitor(2)
        elif key=='checks':self.guard(self.check_case)
        elif key=='scene':self.tabs.setCurrentWidget(self.viewer);self.inspect('scene','Sahne özellikleri')
        else:
            self.tabs.setCurrentWidget(self.editor_page)
            if key.startswith('file:'):self.files.setCurrentText(key[5:]);self.guard(self.load_editor)

    def set_case(self,path):
        super().set_case(path)
        if hasattr(self,'tree'):
            self.rebuild_tree();self.setWindowTitle(f'FGM Studio 3.0 — {self.case.name}')

    def run_flame(self):
        if super().run_flame():self.workflow.setCurrentIndex(2);self.show_monitor(1)
    def run_pdf(self):
        if super().run_pdf():self.workflow.setCurrentIndex(2);self.show_monitor(1)
    def export_case(self):
        super().export_case();self.workflow.setCurrentIndex(2);self.show_monitor(1)
    def run_case(self):
        super().run_case();self.workflow.setCurrentIndex(2);self.show_monitor(0)
    def show_results(self):
        self.workflow.setCurrentIndex(3)
        super().show_results()

    def check_case(self):
        if not self.case:raise ValueError('Önce bir case açın')
        try:
            preflight(self.case);self.runtime.check();message='Ön kontroller başarılı.\nCase başlangıç alanları ve Windows çalışma zamanı mevcut.\nAğ kalitesi, çalıştırma sırasında checkMesh ile denetlenir.'
        except Exception as exc:message='Ön kontrol tamamlanamadı:\n'+str(exc)
        self.diagnostics.setPlainText(message);self.show_monitor(4)

    def job_changed(self):
        current=self.queue.current
        if current and current['log']!=self._job_log:
            self._job_log=current['log'];self.log.clear();self.residuals={};self.residual_buffer='';self.resfig.clear();self.rescanvas.draw_idle()
        self.statusBar().showMessage((current['title']+' — '+current['state']) if current else 'Hazır • Yerel Windows • WSL gerektirmez')

    def show_log(self):
        i=self.job_list.currentRow()
        if i>=0:
            path=Path(list(reversed(self.queue.history))[i]['log'])
            self.history_log.setPlainText(path.read_text(encoding='utf-8')[-2_000_000:] if path.exists() else 'Log henüz oluşmadı.')
            self.show_monitor(3)

    def project_data(self):
        return {'schema':1,'project_name':self.project_name,'yaml':self.yaml_state,'case':str(self.case) if self.case else None,'flame':self.flame_form.values(),
                'manual_min':self.manual_min.isChecked(),'case_options':self.case_form.values(),
                'paths':{k:getattr(self,k).text() for k in ('manifold','pdf_source','pdf_output','case_source')},
                'pdf':{'means':self.means.value(),'segregations':self.segs.text(),'extras':self.extras.text(),'cpu':self.pdf_cpu.value()},
                'run':{k:w.text() for k,w in self.run_controls.items()},'cpus':self.cpus.value()}

    def save_project_to(self,path):
        write_atomic(Path(path),json.dumps(self.project_data(),ensure_ascii=False,indent=2));self.project_path=Path(path)
        self.statusBar().showMessage('Proje kaydedildi: '+str(path))
    def save_project(self):
        path=self.project_path or QFileDialog.getSaveFileName(self,'Proje kaydet','','FGM projesi (*.fgmproj)')[0]
        if path:self.save_project_to(path)
    def load_project_from(self,path):
        data=json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('schema')!=1:raise ValueError('Desteklenmeyen proje biçimi')
        if data.get('case'):self.set_case(data['case'])
        else:
            self.case=None;self.editor_path=None;self.editor_original=None
            self.files.clear();self.editor.clear();self.rebuild_tree()
            self.setWindowTitle('FGM Studio 3.0 — Şeritli çalışma alanı')
        self.flame_form.set_values(data['flame']);self.manual_min.setChecked(data['manual_min']);self.update_tmin()
        self.case_form.set_values(data['case_options'])
        for key,value in data['paths'].items():
            if key in ('manifold','pdf_source','pdf_output','case_source'):getattr(self,key).setText(value)
        pdf=data['pdf'];self.means.setValue(pdf['means']);self.segs.setText(pdf['segregations']);self.extras.setText(pdf['extras']);self.pdf_cpu.setValue(pdf['cpu'])
        for key,value in data['run'].items():
            if key in self.run_controls:self.run_controls[key].setText(value)
        self.cpus.setValue(data['cpus']);self.project_path=Path(path)
        self.project_name=data.get('project_name',Path(path).stem);self.yaml_state=data.get('yaml',{})
        self.setWindowTitle('FGM Studio 3.0 — '+self.project_name);self.rebuild_tree()
        self.fgm_model.reload()

    def create_project_at(self,name,parent):
        from project_yaml import safe_name
        name=safe_name(name);parent=Path(parent).resolve()
        if not parent.is_dir():raise ValueError('Var olan bir üst klasör seçin.')
        if self.queue.current or self.queue.pending:raise ValueError('Yeni proje oluşturmadan önce çalışan ve sıradaki işleri tamamlayın.')
        self.project_data()  # Validate editable values before creating the directory.
        folder=parent/name;folder.mkdir()  # Never overwrite an existing project.
        self.case=None;self.editor_path=None;self.editor_original=None;self.editor.clear();self.files.clear()
        self.project_name=name;self.yaml_state={};self.project_path=folder/(name+'.fgmproj')
        for key,sub in [('manifold','manifold'),('pdf_source','manifold'),('pdf_output','pdf'),('case_source','pdf')]:getattr(self,key).setText(str(folder/sub))
        self.save_project_to(self.project_path);self.rebuild_tree();self.workflow.setCurrentIndex(0)
        self.fgm_model.reload()
        self.setWindowTitle('FGM Studio 3.0 — '+name);return folder
    def new_project(self):
        from project_yaml import NewProjectDialog
        dialog=NewProjectDialog(self,self.project_path.parent if self.project_path else Path.home())
        if dialog.exec():self.create_project_at(dialog.name.text(),dialog.folder.text())
    def open_yaml(self):
        if not self.project_path:raise ValueError('Önce Dosya → Proje oluştur veya Proje aç ile bir proje seçin.')
        from project_yaml import YamlDialog
        dialog=YamlDialog(self,self.project_path.parent,self.yaml_state,self.use_yaml)
        dialog.exec();self.save_project_to(self.project_path)
    def use_yaml(self,path):
        self.flame_form.controls['mechanism'].setText(path);self.case_form.controls['mechanism'].setText(path)
        self.fgm_model.form.controls['mechanism'].setText(path)
        self.save_project_to(self.project_path);self.statusBar().showMessage('Doğrulanmış YAML mekanizması projeye bağlandı: '+path)
    def open_project(self):
        path=QFileDialog.getOpenFileName(self,'Proje aç','','FGM projesi (*.fgmproj)')[0]
        if path:self.load_project_from(path)
    def closeEvent(self,event):
        if not self.queue.current and not self.queue.pending:
            self.settings.setValue('geometry',self.saveGeometry());self.settings.setValue('docks',self.saveState())
        super().closeEvent(event)
