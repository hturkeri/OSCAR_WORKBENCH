"""Project creation and validated CHEMKIN to Cantera YAML conversion."""
from pathlib import Path
from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QHBoxLayout,QLineEdit,
    QPushButton,QFileDialog,QDialogButtonBox,QLabel,QMessageBox,QCheckBox)

if __package__:
    from .chemkin_yaml import convert_yaml, safe_name
else:
    from chemkin_yaml import convert_yaml, safe_name

class NewProjectDialog(QDialog):
    def __init__(self,parent,folder):
        super().__init__(parent);self.setWindowTitle('Proje oluştur');self.resize(560,180)
        layout=QVBoxLayout(self);form=QFormLayout();layout.addLayout(form)
        self.name=QLineEdit();self.folder=QLineEdit(str(folder));form.addRow('Proje adı',self.name)
        row=QHBoxLayout();row.addWidget(self.folder);b=QPushButton('Klasör seç…');row.addWidget(b)
        b.clicked.connect(self.browse);form.addRow('Üst klasör',row)
        layout.addWidget(QLabel('Seçilen klasörün içinde proje adıyla yeni bir klasör oluşturulur.'))
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('Proje oluştur')
        buttons.accepted.connect(self.validate);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
    def browse(self):
        path=QFileDialog.getExistingDirectory(self,'Projenin üst klasörü',self.folder.text())
        if path:self.folder.setText(path)
    def validate(self):
        try:
            safe_name(self.name.text())
            if not Path(self.folder.text()).is_dir():raise ValueError('Var olan bir üst klasör seçin.')
            self.accept()
        except Exception as exc:QMessageBox.warning(self,'Proje oluştur',str(exc))

class ConversionThread(QThread):
    converted=Signal(dict)
    failed=Signal(str)
    def __init__(self,args,parent):super().__init__(parent);self.args=args
    def run(self):
        try:self.converted.emit(convert_yaml(**self.args))
        except Exception as exc:self.failed.emit(str(exc))

class YamlDialog(QDialog):
    def __init__(self,parent,project_dir,state,callback):
        super().__init__(parent);self.setWindowTitle('YAML oluştur');self.resize(720,360)
        self.project_dir=Path(project_dir);self.state=state;self.callback=callback;self.worker=None
        self.last_dir=state.get('last_dir',str(project_dir));self.inputs={}
        layout=QVBoxLayout(self);form=QFormLayout();layout.addLayout(form)
        note=QLabel('CHEMKIN mekanizmasını Cantera YAML biçimine dönüştürür.\nThermo ve transport mekanizma içinde varsa ayrı dosya seçimi isteğe bağlıdır.')
        note.setWordWrap(True);layout.insertWidget(0,note)
        for key,label in [('chemistry','Kimyasal mekanizma'),('thermo','Thermo'),('transport','Transport')]:
            edit=QLineEdit(state.get(key,''));self.inputs[key]=edit;row=QHBoxLayout();row.addWidget(edit)
            b=QPushButton('Seç…');row.addWidget(b);b.clicked.connect(lambda checked=False,k=key:self.browse(k))
            edit.editingFinished.connect(lambda k=key:self.remember(k));form.addRow(label,row)
        self.thermo_embedded=QCheckBox('Thermo verileri mekanizma dosyasının içinde')
        self.transport_import=QCheckBox('Transport verilerini içe aktar')
        self.transport_embedded=QCheckBox('Transport verileri mekanizma dosyasının içinde')
        for key in ('thermo_embedded','transport_import','transport_embedded'):
            control=getattr(self,key);control.setChecked(state.get(key,key=='transport_import'));form.addRow(control);control.toggled.connect(self.update_sources)
        self.update_sources()
        self.name=QLineEdit(state.get('name','mechanism.yaml'));form.addRow('YAML dosya adı',self.name)
        destination=QLabel(str(project_dir));destination.setWordWrap(True);form.addRow('Kayıt klasörü',destination)
        self.overwrite=QCheckBox('Mevcut YAML dosyasının üzerine yaz');layout.addWidget(self.overwrite)
        self.status=QLabel('');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.create=QPushButton('YAML dosyası oluştur');self.create.clicked.connect(self.start);layout.addWidget(self.create)
    def remember(self,key):
        path=Path(self.inputs[key].text())
        if path.is_file():self.last_dir=str(path.resolve().parent)
        self.save_state()
    def save_state(self):
        self.state.update({k:w.text().strip() for k,w in self.inputs.items()})
        self.state.update(last_dir=self.last_dir,name=self.name.text().strip())
        for key in ('thermo_embedded','transport_import','transport_embedded'):self.state[key]=getattr(self,key).isChecked()
    def update_sources(self):
        self.inputs['thermo'].setEnabled(not self.thermo_embedded.isChecked())
        self.transport_embedded.setEnabled(self.transport_import.isChecked())
        self.inputs['transport'].setEnabled(self.transport_import.isChecked() and not self.transport_embedded.isChecked())
    def browse(self,key):
        path=QFileDialog.getOpenFileName(self,'Dosya seç',self.last_dir,'Mekanizma verileri (*.inp *.dat *.txt *.ck *.chem *.therm *.tran);;Tüm dosyalar (*)')[0]
        if path:self.inputs[key].setText(path);self.remember(key)
    def start(self):
        self.save_state();self.create.setEnabled(False);self.status.setText('Dönüştürülüyor ve Cantera ile doğrulanıyor…')
        args=dict(project_dir=self.project_dir,name=self.name.text(),overwrite=self.overwrite.isChecked(),**{k:w.text().strip() for k,w in self.inputs.items()})
        if self.thermo_embedded.isChecked():args['thermo']=''
        if not self.transport_import.isChecked() or self.transport_embedded.isChecked():args['transport']=''
        self.worker=ConversionThread(args,self);self.worker.converted.connect(self.done)
        self.worker.failed.connect(self.failure);self.worker.finished.connect(lambda:self.create.setEnabled(True));self.worker.start()
    def done(self,result):
        self.status.setText(f"Oluşturuldu: {result['path']}\n{result['species']} tür, {result['reactions']} reaksiyon.")
        if result.get('normalizations'):
            self.status.setText(self.status.text()+'\nGeçici kopyada biçim uyarlaması: '+'; '.join(result['normalizations']))
        try:self.callback(result['path'])
        except Exception as exc:self.status.setText('YAML oluşturuldu; proje kaydedilemedi: '+str(exc))
    def failure(self,message):self.status.setText('Oluşturulamadı: '+message)
    def reject(self):
        if self.worker and self.worker.isRunning():return
        self.save_state();super().reject()
    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():event.ignore()
        else:self.save_state();event.accept()
