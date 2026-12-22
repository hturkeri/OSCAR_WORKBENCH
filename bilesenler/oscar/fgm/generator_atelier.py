"""Graphite/petrol shell for the standalone generator; reuses production modules."""
from pathlib import Path
import re
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QLabel,QVBoxLayout,QHBoxLayout,QFormLayout,
    QCheckBox,QPushButton,QTabWidget,QSizePolicy,QProgressBar)
from gui_forms import LABELS,scroll,button
from generator_typography import STYLE as TYPOGRAPHY_STYLE

STYLE = '''
QWidget {font-family:"Segoe UI";font-size:14px;color:#172d30;}
QMainWindow,QWidget#atelierRoot {background:#faf9f6;}
QWidget#atelierRail {background:#202d30;border-radius:8px;}
QWidget#atelierRail QLabel {color:#eff5f1;background:transparent;}
QLabel#atelierBrand {font-size:27px;font-weight:600;padding:12px 8px;}
QLabel#railProject {font-size:14px;font-weight:500;padding:16px 8px;}
QLabel#railCaption {font-size:11px;color:#c3d2cc;letter-spacing:1px;padding:6px 8px;}
QListWidget {background:#202d30;border:0;padding:4px;color:#eff5f1;outline:0;}
QListWidget::item {padding:15px 10px;margin:3px 0;border-radius:5px;color:#eff5f1;}
QListWidget::item:selected {background:#d1e8df;color:#173c3c;font-weight:600;}
QListWidget::item:hover:!selected {background:#354b4c;}
QLabel#atelierTitle {font-size:27px;font-weight:600;padding:8px 0;color:#172d30;}
QLabel#atelierCrumb {font-size:12px;color:#435a5c;padding:8px 0;}
QLabel#atelierNotice {font-size:13px;color:#354e50;padding:8px 0;}
QLabel#sectionTitle {font-size:15px;font-weight:600;padding:12px 0 6px;}
QPushButton {padding:9px 14px;border:1px solid #b2c0bb;border-radius:5px;background:#fff;color:#172d30;font-weight:500;}
QPushButton:hover {background:#e5efea;border-color:#598e89;}
QPushButton:pressed {background:#cfe4dc;}
QPushButton[primary="true"] {background:#075b64;color:white;border-color:#075b64;}
QPushButton[primary="true"]:hover {background:#064c54;}
QPushButton:disabled {color:#667975;background:#edf0ec;border-color:#c6d0cb;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox {padding:8px 10px;border:1px solid #b2c0bb;border-radius:5px;background:#fff;color:#172d30;min-height:19px;selection-background-color:#d1e8df;selection-color:#173c3c;}
QLineEdit:focus,QComboBox:focus,QSpinBox:focus {border:2px solid #08636c;}
QLineEdit:disabled,QSpinBox:disabled {color:#435a5c;background:#eef2ed;}
QComboBox QAbstractItemView {background:white;color:#172d30;selection-background-color:#d1e8df;selection-color:#173c3c;}
QCheckBox {spacing:8px;padding:5px 0;}
QCheckBox::indicator {width:16px;height:16px;}
QTabWidget::pane {border:0;border-top:1px solid #cad3cf;background:#faf9f6;}
QTabBar::tab {background:transparent;color:#435a5c;padding:12px 14px;border-bottom:3px solid transparent;}
QTabBar::tab:selected {color:#075b64;border-bottom:3px solid #075b64;font-weight:600;}
QTabBar::tab:hover {background:#eef2ed;}
QScrollArea {border:0;background:#faf9f6;}
QScrollArea>QWidget>QWidget {background:#faf9f6;}
QTableWidget,QPlainTextEdit {background:#fff;alternate-background-color:#f1f5f1;border:1px solid #cad3cf;gridline-color:#dde4df;selection-background-color:#d1e8df;selection-color:#173c3c;}
QHeaderView::section {background:#eef2ed;color:#172d30;padding:9px;border:0;border-bottom:1px solid #cad3cf;font-weight:500;}
QGroupBox {border:1px solid #cad3cf;border-radius:5px;margin-top:18px;padding-top:12px;font-weight:500;}
QGroupBox::title {subcontrol-origin:margin;left:10px;padding:0 5px;}
QSplitter::handle {background:#cad3cf;height:2px;}
QToolTip {color:#172d30;background:#fff;border:1px solid #b2c0bb;padding:6px;}
'''

STYLE += TYPOGRAPHY_STYLE

def heading(text):
    label=QLabel(text);label.setObjectName('sectionTitle');return label

class Atelier:
    def __init__(self,w):self.w=w

    def move_field(self,name,layout):
        model=self.w.fgm_model;widget=model.form.controls[name]
        taken=model.field_layouts[name].takeRow(widget)
        if taken.labelItem and taken.labelItem.widget():
            taken.labelItem.widget().hide();taken.labelItem.widget().deleteLater()
        layout.addRow(LABELS.get(name,name),widget);widget.show();model.field_layouts[name]=layout

    def configure_flame(self,laminar,pages):
        w=self.w;m=w.fgm_model
        # Keep the numerical timeout in the config but never expose it in this GUI.
        item=m.field_layouts['flame_timeout'].takeRow(m.form.controls['flame_timeout'])
        if item.labelItem and item.labelItem.widget():
            item.labelItem.widget().hide();item.labelItem.widget().deleteLater()
        m.form.controls['flame_timeout'].setParent(m.form);m.form.controls['flame_timeout'].hide()
        model=QWidget();v=QVBoxLayout(model);v.addWidget(heading('Alev tanımı'));f=QFormLayout();v.addLayout(f)
        for key in ('flame_type','pressure'):self.move_field(key,f)
        v.addStretch()
        control=m.forms['control'];control.insertWidget(0,heading('Hesaplama kaynakları'))
        panel=QWidget();pv=QVBoxLayout(panel);pv.setContentsMargins(0,8,0,8)
        line=QHBoxLayout();line.addWidget(heading('Counterflow K'));line.addStretch();self.edit_k=QCheckBox('Değiştir');line.addWidget(self.edit_k);pv.addLayout(line)
        kform=QFormLayout();pv.addLayout(kform);self.move_field('counterflow_k',kform)
        note=QLabel('Varsayılan: 500 s⁻¹. Düzenlemek için Değiştir’i seçin.');note.setWordWrap(True);pv.addWidget(note)
        control.insertWidget(2,panel);self.k_panel=panel
        self.edit_k.toggled.connect(self.toggle_k)
        m.form.controls['flame_type'].currentTextChanged.connect(self.flame_type_changed)
        # Output actions stay on the grid page and retain their original callbacks.
        while laminar.count():laminar.removeTab(0)
        laminar.addTab(scroll(model),'Alev modeli');laminar.addTab(pages[2],'Sayısal kontroller')
        # One production footer is reachable from both settings tabs.
        container=QWidget();stack=QVBoxLayout(container);stack.setContentsMargins(0,0,0,0)
        index=w.tabs.indexOf(laminar);w.tabs.removeWidget(laminar);stack.addWidget(laminar,1)
        source=m.forms['flamelet']
        for i in range(source.count()):
            layout=source.itemAt(i).layout()
            if isinstance(layout,QFormLayout) and layout.indexOf(m.manifold)>=0:
                source.removeItem(layout);stack.addLayout(layout);break
        source.removeWidget(m.overwrite);stack.addWidget(m.overwrite)
        actions=QHBoxLayout();actions.addStretch()
        actions.addWidget(button('Kontrol et',lambda:w.guard(self.validate)))
        for b in pages[3].findChildren(QPushButton):
            if b.text()=='Flamelet göster…':
                source.removeWidget(b);b.hide();b.deleteLater()
            elif b.text()=='Flamelet hesapla':
                source.removeWidget(b);actions.addWidget(b)
        for b in pages[4].findChildren(QPushButton):
            if b.text()=='PDF tablo göster…':
                m.forms['table'].removeWidget(b);b.hide();b.deleteLater()
        grid=pages[3].takeWidget();v.insertWidget(v.count()-1,grid);grid.show()
        pages[3].setParent(w.backend);pages[3].hide()
        stack.addLayout(actions);w.tabs.insertWidget(index,container);laminar.show()
        self.laminar=laminar;self.restore_k(False);self.flame_type_changed()

    def validate(self):
        self.w.fgm_model.config_values();self.w.fgm_model.validate_pdf()
        self.w.notice.setText('Mekanizma, bileşim, alev ve PDF ayarları doğrulandı.')

    def toggle_k(self,checked):
        field=self.w.fgm_model.form.controls['counterflow_k'];field.setEnabled(checked)
        if not checked:field.setText('500.0')
        else:field.setFocus()

    def restore_k(self,enabled):
        self.edit_k.blockSignals(True);self.edit_k.setChecked(enabled);self.edit_k.blockSignals(False)
        self.toggle_k(enabled)

    def flame_type_changed(self):
        counter=self.w.fgm_model.form.controls['flame_type'].currentText() in ('counterflow-premixed','strained-premixed')
        self.k_panel.setVisible(counter)

    def refresh(self):
        w=self.w;index=max(0,w.steps.currentRow());names=['Proje','Mekanizma','Akımlar ve C','Laminar manifold','PDF tablosu','OpenFOAM dosyaları','Tablo grafikleri']
        self.crumb.setText(f'Tablo üretimi   /   {names[index]}');w.title.setText(names[index]+'.')
        self.rail_project.setText(w.project_name or 'Yeni çalışma alanı')
        self.rail_status.setText('Proje hazır' if w.project_path else 'Proje oluşturun veya açın')

    def job_changed(self,busy):
        self.cancel.setEnabled(busy)

    def start_progress(self,title):
        self.progress_buffer='';self.progress_title=title
        self.log_toggle.setChecked(False)
        self.progress_panel.show();self.progress.setRange(0,0)
        self.progress_label.setText(title+' hazırlanıyor…')

    def update_progress(self,text):
        if not hasattr(self,'progress_title'):return
        self.progress_buffer+=text
        lines=self.progress_buffer.split('\n');self.progress_buffer=lines.pop()
        for line in lines:
            match=re.search(r'Finished attempt (\d+)/(\d+)',line)
            pdf=re.search(r'PDF Zmean=.*\((\d+)/(\d+)\)',line)
            if match or pdf:
                done,total=map(int,(match or pdf).groups())
                self.progress.setRange(0,total);self.progress.setValue(done)
                self.progress.setFormat('%v / %m')
                self.progress_label.setText('Alev çözüm denemeleri' if match else 'PDF hesaplaması')
                if done==total:
                    self.progress.setRange(0,0);self.progress_label.setText('Hesaplamalar tamamlanıyor ve dosyalar hazırlanıyor…')
            elif line.startswith('Retry Z='):
                self.progress.setRange(0,0);self.progress_label.setText('Yakın alev çözümünden yeniden deneniyor…')

    def finish_progress(self,ok):
        cancelled=self.w.queue.cancelled
        self.progress.setRange(0,100);self.progress.setValue(100 if ok else 0)
        self.progress.setFormat('Tamamlandı' if ok else ('İptal edildi' if cancelled else 'Tamamlanamadı'))
        self.progress_label.setText(self.progress_title+' — '+self.progress.format())
        self.cancel.setEnabled(False)

def install_atelier(w,old,top,main,body,logs,footer,laminar,pages):
    a=Atelier(w);w.atelier=a;w.setStyleSheet(STYLE)
    a.header_layout=top
    a.configure_flame(laminar,pages)
    # Transfer existing widgets rather than duplicating their state or callbacks.
    old.layout().removeItem(top);old.layout().removeWidget(w.project_label);old.layout().removeWidget(w.split)
    main.layout().removeWidget(w.steps)
    root=QWidget();root.setObjectName('atelierRoot');shell=QHBoxLayout(root);shell.setContentsMargins(8,8,8,8);shell.setSpacing(0)
    rail=QWidget();rail.setObjectName('atelierRail');rail.setFixedWidth(222);rv=QVBoxLayout(rail);rv.setContentsMargins(14,12,14,18)
    brand=QLabel('FGM');brand.setObjectName('atelierBrand');rv.addWidget(brand)
    caption=QLabel('PDF GENERATOR');caption.setObjectName('railCaption');rv.addWidget(caption)
    a.rail_project=QLabel();a.rail_project.setObjectName('railProject');a.rail_project.setWordWrap(True);rv.addWidget(a.rail_project)
    caption=QLabel('TABLO ÜRETİM AKIŞI');caption.setObjectName('railCaption');rv.addWidget(caption)
    w.steps.setFixedWidth(194);rv.addWidget(w.steps,1);a.rail_status=QLabel();a.rail_status.setWordWrap(True);rv.addWidget(a.rail_status)
    for i,text in enumerate(['01  Proje','02  Mekanizma','03  Akımlar ve C','04  Manifold','05  PDF tablosu','06  OpenFOAM','07  Grafikler']):w.steps.item(i).setText(text)
    w.steps.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    shell.addWidget(rail);right=QWidget();layout=QVBoxLayout(right);layout.setContentsMargins(24,8,16,8);shell.addWidget(right,1)
    old_brand=top.takeAt(0).widget();old_brand.hide();old_brand.deleteLater()
    a.crumb=QLabel();a.crumb.setObjectName('atelierCrumb');top.insertWidget(0,a.crumb,1);layout.addLayout(top)
    w.project_label.setStyleSheet('font-size:12px;color:#435a5c;padding:4px 0;');layout.addWidget(w.project_label)
    layout.addWidget(w.split,1);w.title.setStyleSheet('');w.title.setObjectName('atelierTitle');w.notice.setObjectName('atelierNotice')
    # Collapsible, durable production log. Cancellation still uses the owned job tree.
    a.log_toggle=QCheckBox('Üretim günlüğünü göster');a.log_toggle.setChecked(False);layout.addWidget(a.log_toggle);logs.hide()
    a.log_toggle.toggled.connect(logs.setVisible)
    a.cancel=next(b for b in logs.findChildren(QPushButton) if b.text()=='İşi iptal et');a.cancel.setText('Durdur');a.cancel.setEnabled(False)
    a.progress_panel=QWidget();pv=QVBoxLayout(a.progress_panel);pv.setContentsMargins(0,4,0,4)
    a.progress_label=QLabel();pv.addWidget(a.progress_label);pr=QHBoxLayout();pv.addLayout(pr)
    a.progress=QProgressBar();pr.addWidget(a.progress,1);pr.addWidget(a.cancel)
    layout.insertWidget(layout.indexOf(a.log_toggle),a.progress_panel);a.progress_panel.hide()
    for b in root.findChildren(QPushButton):
        if b.text() in ('Flamelet hesapla','PDF tablo hesapla','OpenFOAM dosyalarını yaz'):b.setProperty('primary',True)
        if b.text()=='Flamelet hesapla':b.setText('Manifold üret')
        elif b.text()=='Flamelet göster…':b.setText('Manifoldu görüntüle…')
        elif b.text()=='PDF tablo hesapla':b.setText('PDF tablosu üret')
    for form in root.findChildren(QFormLayout):
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        for row in range(form.rowCount()):
            item=form.itemAt(row,QFormLayout.LabelRole)
            if item and isinstance(item.widget(),QLabel):item.widget().setWordWrap(True)
    w.takeCentralWidget();w.setCentralWidget(root);old.hide();old.deleteLater()
    for page in pages:
        # Source property page is now unused; moved controls belong to the new model page.
        if page.parent() is None:page.setParent(w.backend);page.hide()
    w.setStyleSheet(STYLE);w.split.setSizes([680,125]);a.refresh()
