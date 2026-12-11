"""Patch editor for imported OpenFOAM boundaries; values persist with the project."""
import copy
from pathlib import Path
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QPushButton,
    QLabel,QLineEdit,QComboBox,QListWidget,QFileDialog,QCheckBox,QDoubleSpinBox,QGroupBox,QTabWidget,QLayout)
from case_boundary import import_boundary,state_defaults,TemperatureTable,validate_setup,SPECIAL

class BoundaryEditor(QWidget):
    def __init__(self,window):
        super().__init__();self.window=window;self.config=None;self.current=-1;self.loading=False
        layout=QVBoxLayout(self);layout.setSizeConstraint(QLayout.SetMinimumSize);self.enabled=QCheckBox('Case patchlerini ve sınır şartlarını kullan');layout.addWidget(self.enabled)
        bar=QHBoxLayout();read=QPushButton('Case oku…');self.read_button=read;bar.addWidget(read);self.path=QLabel('OpenFOAM case klasörünü seçin');self.path.setWordWrap(True);bar.addWidget(self.path,1);layout.addLayout(bar)
        self.panel=QWidget();row=QHBoxLayout(self.panel);row.setContentsMargins(0,0,0,0)
        self.list=QListWidget();self.list.setMinimumWidth(160);self.list.setMaximumWidth(260);row.addWidget(self.list)
        self.list.setObjectName('boundaryPatchList')
        self.list.setStyleSheet('QListWidget#boundaryPatchList {background:#f4f6f3;color:#17383d;border:1px solid #b7c9c8;border-radius:5px;} QListWidget#boundaryPatchList::item {color:#17383d;} QListWidget#boundaryPatchList::item:selected {background:#d2e7e0;color:#12454c;}')
        area=QWidget();v=QVBoxLayout(area);v.setSizeConstraint(QLayout.SetMinimumSize);row.addWidget(area,1);self.title=QLabel('Patch seçin');v.addWidget(self.title)
        form=QFormLayout();form.setRowWrapPolicy(QFormLayout.WrapLongRows);v.addLayout(form);self.controls={};self.form=form
        self.role=QComboBox();self.role.addItem('Rol seçin…','');self.role.addItem('Giriş','inlet');self.role.addItem('Çıkış','outlet');self.role.addItem('Duvar','wall');self.role.addItem('Özel mesh koşulu','special');form.addRow('Sınır rolü',self.role)
        self.thermal=QComboBox();self.thermal.addItem('Adyabatik','adiabatic');self.thermal.addItem('Sabit sıcaklık','fixed');self.thermal.addItem('CHT eşleşmesi','cht');form.addRow('Isıl koşul',self.thermal)
        labels={'T':'Sıcaklık / geri akış T [K]','U':'Hız U [m/s] · x y z','p':'Basınç [Pa]','Zmean':'Zmean','Zvar':'Z varyansı','C':'Fiziksel C','k':'k [m²/s²]','epsilon':'epsilon [m²/s³]','emissivity':'Duvar emissivitesi'}
        for key,label in labels.items():
            if key=='U':control=QLineEdit('0 0 0')
            else:
                control=QDoubleSpinBox();control.setDecimals(12);control.setRange(-1e12,1e12);control.setValue(float(state_defaults().get(key,.8)))
            self.controls[key]=control;form.addRow(label,control)
            (control.textChanged if key=='U' else control.valueChanged).connect(self.changed)
        self.ha=QLabel('PDF tablosundan otomatik');self.ha.setWordWrap(True);form.addRow('ha [J/kg]',self.ha)
        self.extra_group=QGroupBox('FGM bileşimi ve ısıl bilgiler');extra_form=QFormLayout(self.extra_group);extra_form.setRowWrapPolicy(QFormLayout.WrapLongRows);self.extra_form=extra_form
        for control in [self.controls[k] for k in ('Zmean','Zvar','C','emissivity')]+[self.ha]:
            taken=form.takeRow(control);extra_form.addRow(taken.labelItem.widget(),taken.fieldItem.widget())
        from generator_turbulence_ui import TurbulenceConditionEditor
        self.turbulence_tabs=QTabWidget();self.turbulence_controls={};self.field_controls={};self.value_forms={}
        for name in ('T','U','p','k','epsilon'):
            editor=TurbulenceConditionEditor(name);self.turbulence_controls[name]=editor
            self.field_controls[name]=editor
            taken=form.takeRow(self.controls[name]);value_form=QFormLayout();value_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
            value_form.addRow(taken.labelItem.widget(),taken.fieldItem.widget());editor.layout().insertLayout(2,value_form);self.value_forms[name]=value_form
            self.turbulence_tabs.addTab(editor,name+' sınır koşulu');editor.changed.connect(self.changed)
        self.turbulence_controls={k:self.field_controls[k] for k in ('k','epsilon')}
        self.turbulence_tabs.currentChanged.connect(self.visibility)
        v.addWidget(self.turbulence_tabs)
        extras=QPushButton('FGM bileşimi ve ısıl bilgiler ▸');extras.setCheckable(True);extras.toggled.connect(self.extra_group.setVisible);v.addWidget(extras);v.addWidget(self.extra_group);self.extra_group.hide()
        self.info=QLabel();self.info.setWordWrap(True);v.addWidget(self.info);v.addStretch();layout.addWidget(self.panel)
        initial=QGroupBox('Başlangıç alanı · internalField');f=QFormLayout(initial);f.setRowWrapPolicy(QFormLayout.WrapLongRows);self.initial={}
        for key in ('T','Zmean','Zvar','C','U','p','k','epsilon'):
            c=QLineEdit(str(state_defaults()[key]));self.initial[key]=c;f.addRow(labels[key],c);c.textChanged.connect(self.changed)
        expand=QPushButton('Başlangıç alanı · internalField ▸');expand.setCheckable(True)
        layout.addWidget(expand);layout.addWidget(initial);self.initial_group=initial;initial.hide()
        expand.toggled.connect(initial.setVisible)
        check=QPushButton('Sınır şartlarını ve ha değerlerini kontrol et');check.clicked.connect(lambda:window.guard(self.check));layout.addWidget(check)
        self.save_button=QPushButton('T, U, p, k, epsilon değişikliklerini case’e kaydet');self.save_button.clicked.connect(lambda:window.guard(self.save_case));layout.addWidget(self.save_button)
        self.status=QLabel('Case seçildiğinde patch listesi ve 0 klasöründeki mevcut alanlar okunur. Nonuniform profiller metin olarak korunur.');self.status.setWordWrap(True);layout.addWidget(self.status)
        read.clicked.connect(lambda:window.guard(self.choose));self.list.currentRowChanged.connect(self.select)
        self.role.currentIndexChanged.connect(self.changed);self.thermal.currentIndexChanged.connect(self.changed)
        self.enabled.toggled.connect(self.visibility);window.case_form.controls['solver'].currentTextChanged.connect(self.visibility)
        window.case_form.controls['turbulence'].currentTextChanged.connect(self.visibility);window.case_form.controls['radiation'].toggled.connect(self.visibility)
        self.visibility()

    def choose(self):
        start=self.config.get('case_root',str(Path(self.config['source']).parent)) if self.config else self.window.export_destination.text()
        path=QFileDialog.getExistingDirectory(self,'OpenFOAM case klasörünü seç',start)
        if path:self.load_case(path)

    def load_case(self,path):
        from case_import import import_case
        root=Path(path);region=''
        if not (root/'constant/polyMesh/boundary').is_file():region=self.window.case_form.values().get('region','')
        data=import_case(path,region)
        self.restore(dict(enabled=True,config=data))
        warnings=data.get('import_warnings',[])
        self.status.setText(f'{len(data["patches"])} patch ve {len(data["field_sources"])} alan okundu. Kaydetme öncesinde değerleri düzenleyebilirsiniz.'+ ('\n'+'\n'.join(warnings) if warnings else ''))

    def save_case(self):
        from case_import import save_case_fields
        self.commit()
        if not self.config or not self.config.get('case_root'):raise ValueError('Önce Case oku ile case klasörünü seçin.')
        backup=save_case_fields(self.config,self.window.case_form.values()['turbulence'])
        self.status.setText('T/U/p/k/epsilon alanları kaydedildi. Önceki dosyalar: '+str(backup)+'\nDiğer alanlar (ha dahil) korunur; FGM sıcaklık değişikliklerinde ha sınırını da kontrol edin.')

    def load_boundary(self,path):
        data=import_boundary(path)
        if self.config:
            self.commit();old={p['name']:p for p in self.config['patches']}
            data['initial']=dict(self.config['initial'])
            for p in data['patches']:
                previous=old.get(p['name'])
                if previous and previous['mesh_type']==p['mesh_type']:
                    for key in (*self.controls,'role','thermal'):p[key]=previous[key]
                    if 'turbulence_bc' in previous:p['turbulence_bc']=copy.deepcopy(previous['turbulence_bc'])
                    if 'field_bc' in previous:p['field_bc']=copy.deepcopy(previous['field_bc'])
        self.restore(dict(enabled=True,config=data))
        self.status.setText(f'{len(data["patches"])} patch okundu. Giriş/çıkış/duvar rollerini ve fiziksel değerleri kontrol edin. Mesh dosyaları kopyalanmaz.')

    def commit(self):
        if self.loading or not self.config:return
        if 0<=self.current<len(self.config['patches']):
            p=self.config['patches'][self.current];p['role']=self.role.currentData();p['thermal']=self.thermal.currentData()
            for key,c in self.controls.items():p[key]=c.text() if key=='U' else c.value()
            for key,editor in self.field_controls.items():editor.value=p[key]
            p['turbulence_bc']={key:editor.state() for key,editor in self.turbulence_controls.items()}
            p['field_bc']={key:self.field_controls[key].state() for key in ('T','U','p')}
        for key,c in self.initial.items():self.config['initial'][key]=c.text()

    def changed(self,*args):
        if self.loading:return
        self.commit();self.ha.setText('PDF tablosundan otomatik · kontrol bekliyor');self.visibility()

    def select(self,index):
        if self.loading:return
        self.commit();self.current=index;self.loading=True
        if self.config and index>=0:
            p=self.config['patches'][index];self.title.setText(f"{p['name']} · {p['mesh_type']} · {p['nFaces']} yüz")
            self.role.setCurrentIndex(max(0,self.role.findData(p['role'])));self.thermal.setCurrentIndex(max(0,self.thermal.findData(p['thermal'])))
            for key,c in self.controls.items():c.setText(str(p[key])) if key=='U' else c.setValue(float(p[key]))
            for key,editor in self.turbulence_controls.items():editor.load(p.get('turbulence_bc',{}).get(key,{}),float(p[key]))
            for key in ('T','U','p'):self.field_controls[key].load(p.get('field_bc',{}).get(key,{}),p[key])
        self.loading=False;self.ha.setText('PDF tablosundan otomatik');self.visibility()

    def visibility(self,*args):
        active=self.enabled.isChecked() and self.config is not None;self.panel.setEnabled(active);self.initial_group.setEnabled(active)
        self.save_button.setEnabled(active and bool(self.config.get('case_root')) if self.config else False)
        if self.current<0 or not self.config:return
        p=self.config['patches'][self.current];special=p['mesh_type'] in SPECIAL;wall=self.role.currentData()=='wall';out=self.role.currentData()=='outlet'
        self.role.setEnabled(not special);self.form.setRowVisible(self.thermal,wall and not special)
        cht=self.window.case_form.controls['solver'].currentText().startswith('cht')
        self.thermal.model().item(2).setEnabled(cht and p['mesh_type']=='mappedWall')
        for key,c in self.controls.items():
            visible=not special
            if key in self.field_controls:
                editor=self.field_controls[key];kind=editor.kind()
                visible=visible and kind not in ('zeroGradient','noSlip','slip') and not editor.expert.isChecked()
                if key in ('k','epsilon'):visible=visible and (self.window.case_form.controls['turbulence'].currentText()!='laminar' or key in self.config.get('field_sources',{}))
            elif key=='emissivity':visible=visible and wall and self.window.case_form.controls['radiation'].isChecked()
            elif wall or (key=='U' and out):visible=False
            self.value_forms.get(key,self.extra_form).setRowVisible(c,visible)
        self.extra_form.setRowVisible(self.ha,not special)
        self.turbulence_tabs.setVisible(not special)
        for i,key in enumerate(self.field_controls):self.turbulence_tabs.setTabVisible(i,key not in ('k','epsilon') or self.window.case_form.controls['turbulence'].currentText()!='laminar' or key in self.config.get('field_sources',{}))
        editor=self.turbulence_tabs.currentWidget()
        if editor:
            editor.layout().activate()
            self.turbulence_tabs.setMinimumHeight(max(editor.sizeHint().height(),editor.minimumSizeHint().height())+self.turbulence_tabs.tabBar().sizeHint().height()+12)
        if special:text='Mesh koşulu aynen korunur: '+p['mesh_type']
        elif wall and self.thermal.currentData()=='cht':text='Mesh eşleşmesi: '+p['attributes'].get('sampleRegion','eksik')+' / '+p['attributes'].get('samplePatch','eksik')+'. Hedefte katı boundary ve T dosyaları gerekli; eşleşme doğrulanır.'
        elif wall:text='Sabit T: yerel bileşime göre ha her thermo güncellemesinde yenilenir. Adyabatik: ha zeroGradient.'
        elif out:text='T, Zmean, Zvar ve C geri akış içindir. Dışarı akışta uygun çıkış koşulları kullanılır.'
        else:text='Sıcaklık ve fiziksel C/Z değerlerinden ha hesaplanır. Türbülans girdileri seçilen modele bağlıdır.'
        self.info.setText(text)

    def state(self):
        self.commit();return dict(enabled=self.enabled.isChecked(),config=copy.deepcopy(self.config))

    def restore(self,state):
        self.loading=True;self.config=copy.deepcopy(state.get('config'));self.current=-1;self.list.clear()
        self.enabled.setChecked(state.get('enabled',False))
        for key,c in self.initial.items():c.setText(str((self.config or {}).get('initial',state_defaults()).get(key,state_defaults()[key])))
        self.path.setText(self.config.get('case_root',self.config['source']) if self.config else 'OpenFOAM case klasörünü seçin')
        if self.config:
            for p in self.config['patches']:self.list.addItem(f"{p['name']}  ·  {p['mesh_type']}")
        self.loading=False
        if self.config:self.list.setCurrentRow(0)
        self.visibility()

    def request(self):
        if not self.enabled.isChecked():return None
        self.commit()
        if not self.config:raise ValueError('Case klasörünü seçin veya otomatik patch seçeneğini kapatın.')
        return copy.deepcopy(self.config)

    def check(self):
        from openfoam_case import CaseOptions
        config=self.request()
        if not config:raise ValueError('Önce otomatik patch seçeneğini etkinleştirin.')
        options=CaseOptions(**self.window.case_form.values());table=TemperatureTable(Path(self.window.export_source.text())/'table.npz')
        initial,patches=validate_setup(config,table,options,self.window.export_destination.text())
        current=patches[self.current] if self.current>=0 else {}
        self.ha.setText(f"{current['ha']:.9g} J/kg" if 'ha' in current else 'Yerel alan / seçilen sınır koşulundan')
        self.status.setText(f"{len(patches)} patch kontrol edildi. Başlangıç ha = {initial['ha']:.9g} J/kg. Dosya yazılmadı.")

def install_boundary_editor(w):
    w.boundary_editor=BoundaryEditor(w)
    from gui_forms import scroll
    w.export_subtabs.addTab(scroll(w.boundary_editor),'Mesh ve sınır şartları')
