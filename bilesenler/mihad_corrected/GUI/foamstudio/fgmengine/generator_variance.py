"""Generate a bounded normalized variance grid from a point count."""
from PySide6.QtWidgets import QFormLayout,QSpinBox

def variance_points(count):
    if isinstance(count,bool) or not isinstance(count,int) or not 2<=count<=1000:
        raise ValueError('Varyans düğüm sayısı 2–1000 arasında tam sayı olmalı.')
    # Quadratic spacing resolves the low-variance region; endpoints remain exact.
    return [(i/(count-1))**2 for i in range(count)]

def install_variance_count(w):
    m=w.fgm_model;edit=m.pdf_inputs['segs']
    form=next(f for f in w.tabs.widget(4).findChildren(QFormLayout) if f.indexOf(edit)>=0)
    row,_=form.getWidgetPosition(edit);taken=form.takeRow(row)
    taken.labelItem.widget().hide();taken.labelItem.widget().deleteLater()
    edit.setParent(w.backend);edit.hide()
    count=QSpinBox();count.setRange(2,1000);count.setValue(8)
    form.insertRow(row,'Varyans düğüm sayısı',count);m.variance_count=count
    syncing=False
    def update(*args):
        nonlocal syncing
        if syncing:return
        syncing=True
        try:
            values=variance_points(count.value());text=','.join(format(x,'.17g') for x in values)
            edit.setText(text);w.segs.setText(text)
            count.setToolTip('Normalize varyans g = Zvar / [Zmean(1−Zmean)].\n'
                '0 ve 1 dahil; düşük varyansta sıklaşan otomatik ağ.\n'
                +'Noktalar: '+', '.join(f'{x:.5g}' for x in values[:16])+(' …' if len(values)>16 else ''))
        finally:syncing=False
    def from_saved(text):
        if syncing:return
        tokens=[x for x in text.split(',') if x.strip()]
        count.blockSignals(True);count.setValue(max(2,min(1000,len(tokens))));count.blockSignals(False)
        update()
    count.valueChanged.connect(update);edit.textChanged.connect(from_saved)
    from_saved(edit.text())
