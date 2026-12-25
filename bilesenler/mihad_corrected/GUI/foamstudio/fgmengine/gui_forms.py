"""Reusable forms without solver or VTK UI dependencies."""
import os
from dataclasses import asdict
from PySide6.QtWidgets import (QWidget,QFormLayout,QCheckBox,QComboBox,QSpinBox,QLineEdit,QHBoxLayout,QPushButton,QFileDialog,QScrollArea)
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

