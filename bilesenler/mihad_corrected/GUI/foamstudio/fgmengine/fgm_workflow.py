"""Task-oriented FGM authoring UI. Values are committed only on Apply."""
import math
from pathlib import Path
import cantera as ct
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,
    QGroupBox,QLabel,QTabWidget,QTableWidget,QTableWidgetItem,QComboBox,QLineEdit,
    QPushButton,QDialogButtonBox,QHeaderView,QCheckBox,QFileDialog,QMessageBox)
from gui_forms import DataForm,button,scroll,LABELS
from fgm import Config

def composition(gas,text,basis):
    if basis=='Kütle kesri':gas.Y=text
    else:gas.X=text
    return gas.Y.copy() if basis=='Kütle kesri' else gas.X.copy()

def mole_string(gas,values,basis):
    if any(not math.isfinite(v) or v<0 for v in values) or sum(values)<=0:
        raise ValueError('Kesirler sonlu ve negatif olmayan değerler olmalı; toplam sıfır olamaz.')
    if abs(sum(values)-1)>1e-5:raise ValueError('Her akımın kesir toplamı 1 olmalı. Önce Normalize et düğmesini kullanın.')
    if basis=='Kütle kesri':gas.Y=values
    else:gas.X=values
    return ','.join(f'{name}:{v:.16g}' for name,v in zip(gas.species_names,gas.X) if v>0)

class ProgressDialog(QDialog):
    def __init__(self,parent,names,value):
        super().__init__(parent);self.setWindowTitle('İlerleme değişkeni tanımı');self.resize(470,410)
        self.names=names;layout=QVBoxLayout(self)
        layout.addWidget(QLabel('C = Σ (tür ağırlığı × türün kütle kesri)'))
        self.table=QTableWidget(0,2);self.table.setHorizontalHeaderLabels(['Tür','Ağırlık'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);layout.addWidget(self.table)
        for item in value.split(','):
            if item.strip():name,weight=item.rsplit(':',1);self.add(name.strip(),weight)
        row=QHBoxLayout();self.species=QComboBox();self.species.addItems(names);row.addWidget(self.species)
        row.addWidget(button('Ekle',lambda:self.add(self.species.currentText(),'1')))
        row.addWidget(button('Sil',lambda:self.table.removeRow(self.table.currentRow())));layout.addLayout(row)
        layout.addWidget(button('Varsayılan: CO + CO₂',self.defaults))
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.accepted.connect(self.validate);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
    def add(self,name,weight):
        if any(self.table.item(i,0).text()==name for i in range(self.table.rowCount())):return
        i=self.table.rowCount();self.table.insertRow(i);item=QTableWidgetItem(name);item.setFlags(item.flags()&~Qt.ItemIsEditable)
        self.table.setItem(i,0,item);self.table.setItem(i,1,QTableWidgetItem(weight))
    def defaults(self):
        self.table.setRowCount(0)
        for name in ('CO','CO2'):
            if name in self.names:self.add(name,'1')
    def value(self):
        pairs=[]
        for i in range(self.table.rowCount()):
            name=self.table.item(i,0).text();weight=float(self.table.item(i,1).text())
            if name not in self.names or not math.isfinite(weight) or weight<0:raise ValueError('Mekanizmada bulunan türleri ve sonlu, negatif olmayan ağırlıkları kullanın.')
            if weight:pairs.append(f'{name}:{weight:g}')
        if not pairs:raise ValueError('En az bir pozitif tür ağırlığı gerekli.')
        return ','.join(pairs)
    def validate(self):
        try:self.value();self.accept()
        except Exception as exc:QMessageBox.warning(self,'İlerleme değişkeni',str(exc))

class FGMWorkflow(QWidget):
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.gas=None;self.loaded_mechanism=None;self.basis_name='Mol kesri'
        layout=QVBoxLayout(self);heading=QLabel('FGM MODELİ  •  Kimyadan PDF tablosuna');heading.setStyleSheet('font-size:16px;font-weight:600;padding:8px');layout.addWidget(heading)
        body=QHBoxLayout();layout.addLayout(body,1)
        side=QGroupBox('Model');sv=QVBoxLayout(side)
        for text in ('Kısmi ön karışımlı yanma','Flamelet Generated Manifold','İlerleme değişkeni: C denklemi','Lewis sayısı: 1','Enerji: non-adiyabatik','η ∈ [−1, 1]','PDF: beta(Z) × delta(c) × delta(η)'):
            label=QLabel(text);label.setWordWrap(True);sv.addWidget(label)
        sv.addStretch();side.setMaximumWidth(215);body.addWidget(side)
        self.tabs=QTabWidget();body.addWidget(self.tabs,1)
        self.form=DataForm(Config());self.form.hide();self.form.setParent(self)
        self.forms={};self.field_layouts={}
        for key,title in [('chemistry','Kimya'),('boundary','Sınır koşulları'),('control','Kontrol'),('flamelet','Flamelet'),('table','PDF tablo'),('properties','Özellikler')]:
            page=QWidget();v=QVBoxLayout(page);self.forms[key]=v;self.tabs.addTab(scroll(page),title)
        def fields(key,names):
            f=QFormLayout();self.forms[key].addLayout(f)
            for name in names:
                widget=self.form.controls[name];widget.setParent(None);widget.show();f.addRow(LABELS.get(name,name),widget)
                self.field_layouts[name]=f
        fields('chemistry',['mechanism','pressure','flame_type'])
        self.forms['chemistry'].addWidget(button('YAML mekanizması seç…',self.choose_yaml))
        self.forms['chemistry'].addWidget(button('CHEMKIN mekanizması içe aktar / YAML oluştur…',lambda:self.guard(self.import_chemkin)))
        self.forms['chemistry'].addWidget(button('Mekanizmayı yükle ve türleri listele',lambda:self.guard(self.load_species)))
        self.forms['chemistry'].addWidget(button('Mevcut manifold içe aktar…',lambda:self.guard(self.import_manifold)))
        self.mechanism_info=QLabel('Mekanizma henüz yüklenmedi.');self.mechanism_info.setWordWrap(True);self.forms['chemistry'].addWidget(self.mechanism_info)
        self.forms['chemistry'].addWidget(QLabel('Serbest yayılan veya counterflow premixed alev çözümleri kullanılır.'))
        self.search=QLineEdit();self.search.setPlaceholderText('Tür adına göre filtrele…');self.search.textChanged.connect(self.filter_species)
        self.forms['boundary'].addWidget(self.search)
        self.species=QTableWidget(0,3);self.species.setHorizontalHeaderLabels(['Tür','Yakıt','Oksitleyici'])
        self.species.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.species.setMinimumHeight(200);self.forms['boundary'].addWidget(self.species,1)
        row=QHBoxLayout();self.basis=QComboBox();self.basis.addItems(['Mol kesri','Kütle kesri']);self.basis.currentTextChanged.connect(self.change_basis)
        row.addWidget(QLabel('Bileşim girişi'));row.addWidget(self.basis);row.addWidget(button('Normalize et',lambda:self.guard(self.normalize)));self.forms['boundary'].addLayout(row)
        fields('boundary',['fuel_temperature','oxidizer_temperature'])
        self.forms['boundary'].addWidget(button('İlerleme değişkenini tanımla…',lambda:self.guard(self.edit_progress)))
        self.progress_label=QLabel();self.forms['boundary'].addWidget(self.progress_label)
        fields('control',['max_cpu','flame_timeout','width','slope','curve','z_cluster_power'])
        self.forms['control'].addWidget(QLabel('Ağ inceltme kriterleri Cantera alev çözümünde kullanılır.'))
        fields('flamelet',['z_count','c_count','counterflow_k','diffusion_chi_min','heat_loss_source','defect_number','temperature_rise','minimum_temperature'])
        self.manual_min=QCheckBox('Minimum sıcaklığı elle belirle');self.forms['flamelet'].addWidget(self.manual_min)
        self.manual_min.toggled.connect(self.update_tmin)
        for key in ('fuel_temperature','oxidizer_temperature'):self.form.controls[key].textChanged.connect(self.update_tmin)
        self.manifold=QLineEdit();f=QFormLayout();f.addRow('Manifold çıktı klasörü',self.manifold);self.forms['flamelet'].addLayout(f)
        self.overwrite=QCheckBox('Mevcut manifold çıktısını değiştir');self.forms['flamelet'].addWidget(self.overwrite)
        self.forms['flamelet'].addWidget(button('Flamelet hesapla',lambda:self.guard(self.calculate_flame)))
        self.forms['flamelet'].addWidget(button('Flamelet göster…',lambda:self.guard(lambda:self.display_table(self.manifold.text(),'manifold.npz'))))
        self.pdf_inputs={};pf=QFormLayout();self.forms['table'].addLayout(pf)
        for key,title in [('source','Manifold klasörü'),('output','PDF çıktı klasörü'),('means','Ortalama Z düğüm sayısı'),('segs','Normalize varyans düğümleri'),('extras','Ek Zmean düğümleri'),('cpu','Kullanılacak CPU İşlemci Sayısı')]:
            edit=QLineEdit();self.pdf_inputs[key]=edit;pf.addRow(title,edit)
        self.pdf_grid_mode=QComboBox();self.pdf_grid_mode.addItem('Tam düğüm sayısı','exact');self.pdf_grid_mode.addItem('Temel sayı + alev/ek düğümler','augmented')
        pf.addRow('Zmean ağı',self.pdf_grid_mode)
        if not hasattr(self.studio,'pdf_grid_mode'):self.pdf_grid_mode.setCurrentIndex(1);self.pdf_grid_mode.setEnabled(False)
        note=QLabel('cMean ve ηMean düğümleri manifolddan devralınır (yeni proje: 101 ve 11). Tam sayı modunda ek Zmean düğümleri toplam sayıyı artırmaz.');note.setWordWrap(True);self.forms['table'].addWidget(note)
        self.pdf_overwrite=QCheckBox('Mevcut PDF çıktısını değiştir');self.forms['table'].addWidget(self.pdf_overwrite)
        self.forms['table'].addWidget(QLabel('Sabit kullanıcı eksenlerinde Favre beta–delta–delta integrasyonu.'))
        self.forms['table'].addWidget(button('PDF tablo hesapla',lambda:self.guard(self.calculate_pdf)))
        self.forms['table'].addWidget(button('PDF tablo göster…',lambda:self.guard(lambda:self.display_table(self.pdf_inputs['output'].text(),'table.npz'))))
        self.properties=QLabel('');self.properties.setWordWrap(True);self.forms['properties'].addWidget(self.properties)
        self.forms['properties'].addWidget(button('HP denge karşılaştırması',lambda:self.guard(self.show_equilibrium)))
        for key,v in self.forms.items():
            if key!='boundary':v.addStretch()
        self.status=QLabel('Ayarları düzenleyin, ardından Uygula veya hesaplama düğmesini kullanın.');self.status.setWordWrap(True);layout.addWidget(self.status)
        row=QHBoxLayout();row.addStretch();row.addWidget(button('Uygula',lambda:self.guard(self.apply)))
        row.addWidget(button('Kaydedilmiş ayarlara dön',self.reload));layout.addLayout(row);self.reload()
    def guard(self,fn):
        try:return fn()
        except Exception as exc:self.status.setText('İşlem tamamlanamadı: '+str(exc))
    def reload(self):
        w=self.studio;self.form.set_values(w.flame_form.values());self.manual_min.setChecked(w.manual_min.isChecked());self.update_tmin()
        self.manifold.setText(w.manifold.text());self.overwrite.setChecked(w.overwrite.isChecked())
        for key,value in dict(source=w.pdf_source.text(),output=w.pdf_output.text(),means=w.means.value(),segs=w.segs.text(),extras=w.extras.text(),cpu=w.pdf_cpu.value()).items():self.pdf_inputs[key].setText(str(value))
        self.pdf_overwrite.setChecked(w.pdf_overwrite.isChecked());self.gas=None;self.loaded_mechanism=None;self.species.setRowCount(0)
        self.pdf_grid_mode.setCurrentIndex(self.pdf_grid_mode.findData(w.pdf_grid_mode.currentData() if hasattr(w,'pdf_grid_mode') else 'augmented'))
        self.progress_label.setText('C ağırlıkları: '+self.form.controls['progress'].text())
        self.mechanism_info.setText('Tür listesini yüklemek için Mekanizmayı yükle düğmesini kullanın.')
        self.properties.setText('Taşınan alanlar: Zmean, Zvar, normalize edilmemiş C ve mutlak ha.\nTablo: T, ρ, Cp, μ, ısıl iletkenlik, kaynak terimleri ve türler.\nGiriş sıcaklığı yakıt/oksitleyici entalpilerinin karışımından hesaplanır.\nη = −1: Tmin; η = 0: giriş entalpisi; η = +1: kullanıcı sıcaklık artımı sınırı.\nPDF tablosu adaptif yeniden ağlandırma kullanmaz; kullanıcı düğümleriyle üretilir.')
    def update_tmin(self):
        if not hasattr(self,'manual_min'):return
        widget=self.form.controls['minimum_temperature'];widget.setEnabled(self.manual_min.isChecked())
        if not self.manual_min.isChecked():
            try:widget.setText(str(min(float(self.form.controls[k].text()) for k in ('fuel_temperature','oxidizer_temperature'))))
            except ValueError:pass
    def choose_yaml(self):
        path=QFileDialog.getOpenFileName(self,'Cantera mekanizması',str(self.studio.project_path.parent) if self.studio.project_path else '', 'YAML (*.yaml *.yml)')[0]
        if path:self.form.controls['mechanism'].setText(path);self.guard(self.load_species)
    def import_chemkin(self):
        self.studio.open_yaml();self.form.controls['mechanism'].setText(self.studio.flame_form.controls['mechanism'].text());self.load_species()
    def import_manifold(self):
        folder=QFileDialog.getExistingDirectory(self,'Mevcut manifold klasörü',self.manifold.text())
        if not folder:return
        if not (Path(folder)/'manifold.npz').is_file() or not (Path(folder)/'metadata.json').is_file():raise ValueError('manifold.npz ve metadata.json içeren bir klasör seçin.')
        self.manifold.setText(folder);self.pdf_inputs['source'].setText(folder);self.tabs.setCurrentIndex(4)
    def load_species(self):
        path=self.form.controls['mechanism'].text();gas=ct.Solution(path)
        streams=[];missing=[]
        for key in ('fuel','oxidizer'):
            try:
                gas.X=self.form.controls[key].text();streams.append(gas.X.copy() if self.basis.currentText()=='Mol kesri' else gas.Y.copy())
            except ct.CanteraError:
                streams.append(gas.X.copy()*0);missing.append('yakıt' if key=='fuel' else 'oksitleyici')
        self.gas=gas;self.loaded_mechanism=path;self.basis_name=self.basis.currentText();self.species.setRowCount(gas.n_species)
        for i,name in enumerate(gas.species_names):
            item=QTableWidgetItem(name);item.setFlags(item.flags()&~Qt.ItemIsEditable);self.species.setItem(i,0,item)
            for j,values in enumerate(streams,1):self.species.setItem(i,j,QTableWidgetItem(f'{values[i]:.16g}'))
        self.mechanism_info.setText(f'{gas.n_species} tür • {gas.n_reactions} reaksiyon • {path}');self.filter_species()
        if missing:self.status.setText('Önceki bileşim yeni mekanizmayla uyumsuz. Sınır koşullarında yeniden tanımlayın: '+', '.join(missing))
    def values(self,column):return [float(self.species.item(i,column).text()) for i in range(self.species.rowCount())]
    def filter_species(self):
        for i in range(self.species.rowCount()):self.species.setRowHidden(i,self.search.text().lower() not in self.species.item(i,0).text().lower())
    def normalize(self):
        columns=[self.values(j) for j in (1,2)]
        for values in columns:
            if any(not math.isfinite(x) or x<0 for x in values) or sum(values)<=0:raise ValueError('Her akımda en az bir pozitif ve yalnız sonlu, negatif olmayan kesir gerekli.')
        for j,values in enumerate(columns,1):
            total=sum(values)
            for i,value in enumerate(values):self.species.item(i,j).setText(f'{value/total:.16g}')
    def change_basis(self,new):
        if self.gas is None:self.basis_name=new;return
        try:
            converted=[]
            for j in (1,2):
                text=mole_string(self.gas,self.values(j),self.basis_name);self.gas.X=text
                converted.append(self.gas.X.copy() if new=='Mol kesri' else self.gas.Y.copy())
            for j,values in enumerate(converted,1):
                for i,value in enumerate(values):self.species.item(i,j).setText(f'{value:.16g}')
            self.basis_name=new
        except Exception as exc:
            self.basis.blockSignals(True);self.basis.setCurrentText(self.basis_name);self.basis.blockSignals(False);self.status.setText(str(exc))
    def edit_progress(self):
        if self.gas is None:self.load_species()
        dialog=ProgressDialog(self,self.gas.species_names,self.form.controls['progress'].text())
        if dialog.exec():self.form.controls['progress'].setText(dialog.value());self.progress_label.setText('C ağırlıkları: '+dialog.value())
    def config_values(self):
        values=self.form.values();gas=ct.Solution(values['mechanism'])
        if self.gas is not None:
            if self.loaded_mechanism!=values['mechanism']:raise ValueError('Mekanizma değişti. Önce yeni mekanizmanın türlerini yükleyin.')
            for key,column in [('fuel',1),('oxidizer',2)]:values[key]=mole_string(gas,self.values(column),self.basis_name)
        for key in ('fuel','oxidizer'):gas.X=values[key]
        weights=[]
        for item in values['progress'].split(','):
            name,weight=item.rsplit(':',1);weight=float(weight)
            if name.strip() not in gas.species_names or not math.isfinite(weight) or weight<0:raise ValueError('Geçersiz ilerleme değişkeni tanımı.')
            weights.append(weight)
        if not any(weights):raise ValueError('En az bir pozitif ilerleme değişkeni ağırlığı gerekli.')
        if not self.manual_min.isChecked():values['minimum_temperature']=0.
        Config(**values).validate();return values
    def apply(self):
        values=self.config_values();self.validate_pdf();w=self.studio
        w.flame_form.set_values(values);w.manual_min.setChecked(self.manual_min.isChecked());w.update_tmin()
        w.manifold.setText(self.manifold.text());w.overwrite.setChecked(self.overwrite.isChecked())
        self.apply_pdf()
        self.status.setText('Ayarlar uygulandı.');return values
    def validate_pdf(self):
        w=self.studio
        means=int(self.pdf_inputs['means'].text());cpu=int(self.pdf_inputs['cpu'].text())
        if not 3<=means<=w.means.maximum() or not 1<=cpu<=w.pdf_cpu.maximum():raise ValueError('PDF düğüm sayısı veya CPU sınırı geçersiz.')
        for key in ('segs','extras'):
            tokens=self.pdf_inputs[key].text().split(',')
            if key=='extras' and not self.pdf_inputs[key].text().strip():continue
            nums=[float(x) for x in tokens]
            if any(not math.isfinite(x) or not 0<=x<=1 for x in nums):raise ValueError('PDF eksen değerleri 0–1 aralığında olmalı.')
        return means,cpu
    def apply_pdf(self):
        means,cpu=self.validate_pdf();w=self.studio
        w.pdf_source.setText(self.pdf_inputs['source'].text());w.pdf_output.setText(self.pdf_inputs['output'].text());w.means.setValue(means);w.pdf_cpu.setValue(cpu)
        w.segs.setText(self.pdf_inputs['segs'].text());w.extras.setText(self.pdf_inputs['extras'].text());w.pdf_overwrite.setChecked(self.pdf_overwrite.isChecked())
        if hasattr(w,'pdf_grid_mode'):w.pdf_grid_mode.setCurrentIndex(w.pdf_grid_mode.findData(self.pdf_grid_mode.currentData()))
        if w.project_path:w.save_project_to(w.project_path)
    def calculate_flame(self):self.apply();self.studio.run_flame()
    def calculate_pdf(self):self.apply_pdf();self.studio.run_pdf()
    def display_table(self,folder,name):
        path=Path(folder)/name
        if not path.is_file():raise FileNotFoundError('Önce tabloyu hesaplayın veya mevcut tablo klasörünü seçin: '+str(path))
        if hasattr(self.studio,'graphics_page'):
            self.studio.graphics_page.show_table(path);self.studio.tabs.setCurrentWidget(self.studio.graphics_page);return
        self.studio.table_plot.load(path);self.studio.tabs.setCurrentWidget(self.studio.table_plot)
    def show_equilibrium(self):
        if hasattr(self.studio,'graphics_page'):
            self.studio.graphics_page.show_hp(Path(self.manifold.text())/'metadata.json');self.studio.tabs.setCurrentWidget(self.studio.graphics_page);return
        self.display_table(self.manifold.text(),'manifold.npz');self.studio.table_plot.equilibrium()
