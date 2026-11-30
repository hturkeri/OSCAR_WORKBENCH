"""Guided scalar turbulence BC controls plus explicit expert dictionaries."""
import copy
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget,QVBoxLayout,QFormLayout,QComboBox,QLineEdit,QLabel,QPlainTextEdit,QCheckBox,QLayout
from turbulence_boundary import BLENDING
from field_boundary import choices,parameters,condition

class TurbulenceConditionEditor(QWidget):
    changed=Signal()
    def __init__(self,field):
        super().__init__();self.field=field;self.loading=False;self.value=.01;self.controls={}
        v=QVBoxLayout(self);v.setContentsMargins(0,0,0,0);v.setSizeConstraint(QLayout.SetMinimumSize)
        self.type=QComboBox();self.type.setEditable(True)
        for kind,schema in choices(field).items():self.type.addItem('Otomatik — solver/patch rolüne göre' if kind=='auto' else kind+('  [gelişmiş]' if schema is None else ''),kind)
        v.addWidget(QLabel(field+' sınır koşulu'));v.addWidget(self.type)
        self.info=QLabel();self.info.setWordWrap(True);v.addWidget(self.info)
        self.parameters_widget=QWidget();self.form=QFormLayout(self.parameters_widget);self.form.setSizeConstraint(QLayout.SetMinimumSize);self.form.setRowWrapPolicy(QFormLayout.WrapLongRows);v.addWidget(self.parameters_widget)
        self.expert=QCheckBox('Katsayıları OpenFOAM sözlüğü olarak düzenle');v.addWidget(self.expert)
        self.raw=QPlainTextEdit();self.raw.setPlaceholderText('type satırı olmadan katsayıları girin. Örnek:\nuniformValue table ((0 0.01) (1 0.02));\nvalue uniform 0.01;');self.raw.setMinimumHeight(130);v.addWidget(self.raw)
        self.type.currentTextChanged.connect(self.type_changed);self.expert.toggled.connect(self.mode_changed);self.raw.textChanged.connect(self.emit_change);self.type_changed()

    def kind(self):
        idx=self.type.currentIndex()
        if idx>=0 and self.type.currentText()==self.type.itemText(idx):return self.type.itemData(idx)
        return self.type.currentText().strip()

    def emit_change(self,*args):
        if not self.loading:self.changed.emit()

    def type_changed(self,*args):
        if self.loading:return
        self.loading=True;kind=self.kind();self.build(parameters(self.field,kind,self.value));self.raw.clear();self.expert.setChecked(choices(self.field).get(kind) is None);self.loading=False
        self.mode_changed();self.emit_change()

    def build(self,values):
        while self.form.rowCount():self.form.removeRow(0)
        self.controls={}
        labels={'intensity':'Şiddet I [0–1] · 0.05 = %5','mixingLength':'Karışım uzunluğu [m]','inletValue':'Geri giriş değeri','outletValue':'Ters yön değeri','valueFraction':'Sabit değer payı [0–1]','lowReCorrection':'Düşük Re düzeltmesi','blending':'Harmanlama','n':'Harmanlama üssü','flowRateMode':'Debi türü','flowRate':'Debi [m³/s veya kg/s]','rhoInlet':'Giriş yoğunluğu [kg/m³]','p0':'Toplam basınç [Pa]','inletDirection':'Giriş yönü · x y z','gradient':'Gradyan','refValue':'Referans değer','refGradient':'Referans gradyan','uniformValue':'Sabit değer','gamma':'Özgül ısı oranı'}
        for key,value in values.items():
            if key in ('blending','flowRateMode'):
                c=QComboBox();c.addItems(BLENDING if key=='blending' else ('volumetricFlowRate','massFlowRate'));c.setCurrentText(str(value));c.currentTextChanged.connect(self.parameter_visibility);c.currentTextChanged.connect(self.emit_change)
            elif isinstance(value,bool):c=QCheckBox();c.setChecked(value);c.toggled.connect(self.emit_change)
            else:c=QLineEdit(str(value));c.textChanged.connect(self.emit_change)
            self.controls[key]=c;self.form.addRow(labels.get(key,key),c)
        self.parameter_visibility()

    def parameter_visibility(self,*args):
        if 'flowRateMode' in self.controls:
            mass=self.controls['flowRateMode'].currentText()=='massFlowRate'
            for key in ('rho','rhoInlet'):self.form.setRowVisible(self.controls[key],mass)

    def mode_changed(self,*args):
        kind=self.kind();advanced=self.expert.isChecked() or choices(self.field).get(kind) is None
        self.raw.setVisible(advanced and kind!='auto');self.parameters_widget.setVisible(not advanced and kind!='auto');self.expert.setEnabled(kind!='auto')
        if kind=='auto':text='Mevcut case koşulu korunur; yeni case dışa aktarımında patch rolü kullanılır.'
        elif advanced:text='Gelişmiş tanım: zorunlu girdiler ve ek kütüphaneler kullanıcıya aittir. Burada yalnız sözlük yapısı kontrol edilir; kod çalıştırılmaz. type üstte ayrı seçilir. Özel tip adını da yazabilirsiniz.'
        elif kind=='turbulentIntensityKineticEnergyInlet':text='k = 1.5 (I |U|)². Ters akışta zeroGradient. I oran olarak girilir.'
        elif kind=='turbulentMixingLengthDissipationRateInlet':text='epsilon = Cmu^0.75 k^1.5 / L. Cmu türbülans modelinden alınır; L metre cinsindedir.'
        elif kind.endswith('WallFunction'):text='Yalnız wall/mappedWall mesh. nut ve türbülans modeliyle uyumlu seçin. EWT kendi duvar yaklaşımını kullanır.'
        else:text='Birim: '+dict(T='K',U='m/s · x y z',p='Pa',k='m²/s²',epsilon='m²/s³')[self.field]+'. value girdisi yukarıdaki alan değeridir.'
        if self.field=='T':text+=' FGM çözücülerinde T ile çözülen ha sınırı uyumlu olmalıdır.'
        self.info.setText(text);self.emit_change()

    def state(self):
        values={}
        for key,c in self.controls.items():
            values[key]=c.isChecked() if isinstance(c,QCheckBox) else c.currentText() if isinstance(c,QComboBox) else c.text()
        return dict(type=self.kind(),parameters=values,mode='dictionary' if self.expert.isChecked() else 'guided',dictionary=self.raw.toPlainText())

    def load(self,data,value):
        self.loading=True;self.value=value;kind=data.get('type','auto');idx=self.type.findData(kind)
        if idx>=0:self.type.setCurrentIndex(idx)
        else:self.type.setEditText(kind)
        pars=parameters(self.field,kind,value);pars.update(data.get('parameters',{}))
        if 'lowReCorrection' in pars:pars['lowReCorrection']=pars['lowReCorrection'] in (True,'true')
        self.build(pars);self.raw.setPlainText(data.get('dictionary',''));self.expert.setChecked(data.get('mode')=='dictionary' or choices(self.field).get(kind) is None)
        self.mode_changed();self.loading=False
