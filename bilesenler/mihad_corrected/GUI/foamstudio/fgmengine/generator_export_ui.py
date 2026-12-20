"""Grouped export controls, retaining the original CaseOptions widgets."""
from PySide6.QtWidgets import QWidget,QTabWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QPushButton
from gui_forms import scroll


def install_export_tabs(w):
    page=w.tabs.widget(5);layout=page.layout()
    main=next(t for t in page.findChildren(QTabWidget) if t.indexOf(w.export_report)>=0)
    solid=main.widget(1);old=main.widget(0)
    while main.count():main.removeTab(0)
    old.setParent(w.backend);old.hide()
    groups=[('Çözücü',('solver','region','gravity')),
        ('Akışkan ve FGM',('mechanism','pressure','pressure_tolerance','enforce_pressure_tolerance','sct','variance_dissipation')),
        ('Türbülans ve radyasyon',('turbulence','radiation','absorption','emission')),
        ('Sprey',('liquid','cloud_active','liquid_temperature','mass_flow','duration','diameter','speed','position','direction','parcel_radiation','emissivity'))]
    extracted={}
    for key,row in sorted(w.case_form.rows.items(),key=lambda kv:kv[1],reverse=True):
        taken=w.case_form.form.takeRow(row)
        extracted[key]=(taken.labelItem.widget(),taken.fieldItem.widget())
    config=QWidget();cv=QVBoxLayout(config);cv.setContentsMargins(0,0,0,0)
    tabs=QTabWidget();cv.addWidget(tabs);w.export_field_rows={}
    for title,keys in groups:
        tab=QWidget();v=QVBoxLayout(tab);f=QFormLayout();f.setRowWrapPolicy(QFormLayout.WrapLongRows);v.addLayout(f)
        if title=='Çözücü':
            # Transfer platform out of the long shared header.
            for i in range(layout.count()):
                parent=layout.itemAt(i).layout()
                if isinstance(parent,QFormLayout) and parent.indexOf(w.platform)>=0:
                    taken=parent.takeRow(w.platform)
                    if taken.labelItem:taken.labelItem.widget().hide();taken.labelItem.widget().deleteLater()
                    break
            f.addRow('Hedef platform',w.platform);w.platform.show()
        if title=='Sprey':layout.removeWidget(w.auto_liquid);v.insertWidget(0,w.auto_liquid);w.auto_liquid.show()
        for key in keys:
            label,widget=extracted.pop(key);f.addRow(label,widget);label.show();widget.show();w.export_field_rows[key]=(f,widget)
        v.addStretch();tabs.addTab(scroll(tab),title)
    tabs.addTab(solid,'CHT katı bölgeleri');solid.show()
    main.addTab(config,'Yapılandırma');main.addTab(w.export_report,'Dosya planı / rapor');w.export_report.show()
    options=QHBoxLayout()
    for key in ('overwrite','backup'):
        label,widget=extracted.pop(key);widget.setText(label.text());label.hide();label.deleteLater();options.addWidget(widget);widget.show()
    if extracted:raise RuntimeError('Unassigned export fields: '+str(list(extracted)))
    layout.insertLayout(layout.count()-1,options)
    w.export_main_tabs=main;w.export_subtabs=tabs
    def dependencies():
        c=w.case_form.controls
        for key in ('absorption','emission'):c[key].setEnabled(c['radiation'].isChecked())
        allowed=c['cloud_active'].isChecked() and c['radiation'].isChecked() and tabs.isTabEnabled(3)
        c['parcel_radiation'].setEnabled(allowed)
        if not allowed:c['parcel_radiation'].setChecked(False)
        w.solids.setEnabled(tabs.isTabEnabled(4) and not w.keep_solids.isChecked())
        for b in solid.findChildren(QPushButton):b.setEnabled(w.solids.isEnabled())
    for key in ('radiation','cloud_active'):w.case_form.controls[key].toggled.connect(dependencies)
    w.keep_solids.toggled.connect(dependencies)
    w.case_form.controls['solver'].currentTextChanged.connect(dependencies)
    w.export_visibility();dependencies()
