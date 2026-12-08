"""Project-aware mechanism selection and automatic species loading."""
from pathlib import Path
import cantera as ct
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
    QRadioButton,QGroupBox,QFileDialog)
from gui_forms import button
from fgm_workflow import mole_string


class MechanismPage(QWidget):
    def __init__(self,w):
        super().__init__();self.w=w;self.selected=False;self.signature=None;self.last_dir=''
        v=QVBoxLayout(self);self.intro=QLabel('Başlamak için bir mekanizma kaynağı seçin.');v.addWidget(self.intro)
        self.current=QGroupBox('Bu projenin mekanizması');c=QVBoxLayout(self.current)
        self.name=QLabel();self.name.setStyleSheet('font-size:22px;font-weight:500;');c.addWidget(self.name)
        self.path_label=QLabel();self.path_label.setWordWrap(True);c.addWidget(self.path_label)
        self.info=QLabel();self.info.setWordWrap(True);c.addWidget(self.info)
        self.change=button('Mekanizmayı değiştir…',self.begin_change);c.addWidget(self.change,0,Qt.AlignLeft);v.addWidget(self.current)
        self.choice=QGroupBox('Mekanizma kaynağı — alternatif yollardan birini seçin');cv=QVBoxLayout(self.choice)
        radios=QHBoxLayout();self.yaml=QRadioButton('Hazır YAML kullan');self.chemkin=QRadioButton('CHEMKIN’den oluştur');self.yaml.setChecked(True)
        radios.addWidget(self.yaml);radios.addWidget(self.chemkin);cv.addLayout(radios)
        self.pick=button('Cantera YAML dosyası seç…',lambda:w.guard(self.choose_yaml));cv.addWidget(self.pick)
        self.example=button('Örnek SK54 mekanizmasını kullan',lambda:w.guard(self.choose_example));cv.addWidget(self.example)
        self.convert=button('CHEMKIN dosyalarından YAML oluştur…',lambda:w.guard(w.open_yaml));cv.addWidget(self.convert)
        self.choice_note=QLabel('YAML seçimi veya dönüşüm tamamlandığında mekanizma projeye bağlanır.');self.choice_note.setWordWrap(True);cv.addWidget(self.choice_note)
        self.cancel=button('Vazgeç',self.cancel_change);cv.addWidget(self.cancel);v.addWidget(self.choice)
        self.yaml.toggled.connect(self.source_changed);self.source_changed()
        self.message=QLabel();self.message.setWordWrap(True);v.addWidget(self.message)
        v.addStretch();row=QHBoxLayout();row.addStretch();self.next=button('Sınır şartlarına devam et →',lambda:w.steps.setCurrentRow(2));self.next.setProperty('primary',True);row.addWidget(self.next);v.addLayout(row)
        v.addWidget(QLabel('Tür listesi otomatik hazırlanır; ayrı bir yükleme işlemi gerekmez.'))
        self.reset(False)

    @property
    def model(self):return self.w.fgm_model

    def source_changed(self):
        self.pick.setVisible(self.yaml.isChecked());self.convert.setVisible(not self.yaml.isChecked())

    def reset(self,selected):
        self.selected=selected;self.signature=None;self.last_dir=str(self.w.project_path.parent) if self.w.project_path else ''
        self.current.setVisible(selected);self.choice.setVisible(bool(self.w.project_path) and not selected);self.cancel.setVisible(selected)
        self.next.setEnabled(selected);self.message.clear()
        self.intro.setText('Projenize bağlı mekanizmayla devam edin.' if selected else 'Başlamak için bir mekanizma kaynağı seçin.')
        if selected:self.ensure()

    def begin_change(self):
        self.current.hide();self.choice.show();self.cancel.setVisible(self.selected)

    def cancel_change(self):
        self.choice.setVisible(not self.selected);self.current.setVisible(self.selected)

    def resolve(self,path):
        p=Path(path)
        if not p.is_absolute() and self.w.project_path and (self.w.project_path.parent/p).is_file():
            return str((self.w.project_path.parent/p).resolve())
        return path

    def fingerprint(self,path):
        candidates=[Path(path)]
        if not Path(path).is_absolute():candidates += [Path(d)/path for d in ct.get_data_directories()]
        for p in candidates:
            if p.is_file():
                stat=p.stat();return (str(p.resolve()),stat.st_mtime_ns,stat.st_size)
        return (path,None,None)

    def warnings(self,gas):
        problems=[]
        for key,title in [('fuel','Yakıt'),('oxidizer','Oksitleyici')]:
            try:gas.X=self.model.form.controls[key].text()
            except ct.CanteraError:problems.append(title+' bileşimi bu mekanizmayla uyumsuz.')
        try:
            names=[item.rsplit(':',1)[0].strip() for item in self.model.form.controls['progress'].text().split(',') if item.strip()]
            missing=[name for name in names if name not in gas.species_names]
            if missing:problems.append('C tanımında bulunamayan türler: '+', '.join(missing))
        except ValueError:problems.append('C tanımı kontrol edilmeli.')
        return problems

    def ensure(self):
        m=self.model
        if not self.selected and m.gas is None:
            self.message.setText('Önce hazır YAML seçin veya CHEMKIN’den YAML oluşturun.');return False
        raw=m.form.controls['mechanism'].text().strip();path=self.resolve(raw)
        self.name.setText(Path(path).name);self.path_label.setText(path)
        try:
            if not path:raise ValueError('Mekanizma dosyası seçilmedi.')
            sig=self.fingerprint(path)
            if m.gas is None or m.loaded_mechanism!=path or self.signature!=sig:
                # Retain valid table edits if an external file changed since loading.
                self.capture_stream_edits()
                m.form.controls['mechanism'].setText(path);m.load_species();self.signature=sig
            problems=self.warnings(m.gas)
            self.selected=True;self.next.setEnabled(True);self.current.show();self.choice.hide()
            self.intro.setText('Projenize bağlı mekanizmayla devam edin.')
            self.info.setText(f'Hazır · {m.gas.n_species} tür · {m.gas.n_reactions} reaksiyon · Cantera YAML')
            self.message.setText('\n'.join(problems) if problems else 'Mekanizma ve türler hazır. Akım bileşimleri ve C tanımı korundu.')
            self.change.setText('Mekanizmayı değiştir…')
            self.w.refresh_steps()
            return True
        except Exception as exc:
            m.gas=None;m.loaded_mechanism=None;m.species.setRowCount(0);self.signature=None
            self.info.setText('Mekanizma yüklenemedi');self.message.setText('Kayıtlı bileşimler korunuyor. Dosyanın yerini gösterin veya geçerli bir mekanizma seçin. Ayrıntılar üretim günlüğünde.')
            self.w.append_log('\nMEKANİZMA YÜKLENEMEDİ: '+str(exc)+'\n')
            self.change.setText('Dosyanın yerini göster…');self.next.setEnabled(False);self.current.show();self.choice.hide()
            self.w.refresh_steps()
            return False

    def capture_stream_edits(self):
        m=self.model
        if m.gas is None:return
        for key,column in [('fuel',1),('oxidizer',2)]:
            try:text=mole_string(m.gas,m.values(column),m.basis_name)
            except (ValueError,ct.CanteraError):continue
            m.form.controls[key].setText(text)

    def choose_yaml(self):
        self.w.require_project()
        path=QFileDialog.getOpenFileName(self,'Cantera YAML dosyası seç',self.last_dir,'Cantera YAML (*.yaml *.yml)')[0]
        if path:self.accept_path(path)

    def choose_example(self):
        import shutil
        self.w.require_project();self.w.idle()
        source=Path(__file__).resolve().parent/'examples/SK54'
        target=self.w.project_path.parent/'mechanisms/SK54'
        target.mkdir(parents=True,exist_ok=True)
        # Keep user-edited examples intact when selected again.
        for item in source.iterdir():
            if item.is_file() and not (target/item.name).exists():shutil.copy2(item,target/item.name)
        self.accept_path(target/'SK54.yaml')

    def accept_path(self,path):
        self.w.require_project();self.w.idle();path=self.resolve(str(path))
        ct.Solution(path)  # Validate first: failed selection leaves the current model intact.
        self.capture_stream_edits();self.model.form.controls['mechanism'].setText(path)
        self.selected=True;self.signature=None
        if not self.ensure():return False
        self.last_dir=str(Path(path).parent)
        for key in ('mechanism','fuel','oxidizer','progress'):
            self.w.flame_form.controls[key].setText(self.model.form.controls[key].text())
        self.w.case_form.controls['mechanism'].setText(path)
        self.w.save_project_to(self.w.project_path);return True


def install_mechanism(w):
    old=w.tabs.widget(1);w.tabs.removeWidget(old);old.setParent(w.backend);old.hide()
    page=MechanismPage(w);w.mechanism_page=page;w.tabs.insertWidget(1,page)
