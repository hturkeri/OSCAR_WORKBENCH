import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'GUI'))
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QSettings
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from foamstudio.config import Settings
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.ui.mainwindow import MainWindow
from foamstudio.ui.theme import QSS

out = root/'output'/('periodic-gui-'+uuid4().hex[:8])
out.mkdir()
app = QApplication([])
for font in ('segoeui.ttf', 'consola.ttf', 'arial.ttf'):
    QFontDatabase.addApplicationFont(str(Path('C:/Windows/Fonts')/font))
app.setStyle('Fusion')
app.setStyleSheet(QSS)
settings = Settings()
settings.q = QSettings(str(out/'settings.ini'), QSettings.IniFormat)
inst = FoamInstallation.detect(root/'openfoam')
assert inst is not None
w = MainWindow(settings, inst)
w.show()
messages = []
def message(*args, **kwargs):
    messages.append(str(args[2] if len(args)>2 else args))
    return QMessageBox.Ok
if len(sys.argv) > 1:
    source = Path(sys.argv[1]).resolve()
else:
    sys.path.insert(0, str(root/'GUI/tests'))
    from test_periodic import periodic_fixture as fixture
    source = out/'synthetic.msh.h5'
    fixture(source)
with patch.object(QMessageBox, 'warning', message), patch.object(QMessageBox, 'critical', message), \
     patch.object(QMessageBox, 'information', message), \
     patch.object(QFileDialog, 'getOpenFileName', return_value=(str(source), '')):
    w.new_case(str(out/'case'))
    action = next(a for a in w.mesh_import_menu.actions() if a.text().startswith('Read Fluent .msh.h5'))
    action.trigger()
    limit = time.monotonic()+120
    while time.monotonic()<limit:
        app.processEvents()
        thread = getattr(w.graphics, '_thread', None)
        if not w.runner.busy and not (thread and thread.isRunning()):
            break
        time.sleep(.02)
    assert not w.runner.busy, 'GUI import timed out'
    for _ in range(30):
        app.processEvents()
        time.sleep(.02)
    assert w.mesh_info is not None, messages
    converted = json.loads((w.case_dir/'constant/polyMesh/conversion.json').read_text())
    assert w.mesh_info.n_cells == converted['cells']
    assert w.mesh_info.n_faces == converted['faces']
    types = {b.name:b.zone_type for b in w.model.boundaries}
    from foamstudio.ui.fluent_h5_import import BOUNDARY_TYPES
    assert types == {p['name']:BOUNDARY_TYPES[p['zoneType']] for p in converted['patches']}, types
    assert not messages, messages
    (out/'console.txt').write_text(w.console.text.toPlainText(), encoding='utf-8')
    assert w.graphics.data is not None, w.console.text.toPlainText()
    w.grab().save(str(out/'imported-mesh.png'))
    menu = w.mesh_import_menu
    menu.setActiveAction(action)
    menu.popup(w.mapToGlobal(w.rect().center()))
    app.processEvents()
    menu.grab().save(str(out/'import-menu.png'))
    menu.hide()
    report = dict(case=str(w.case_dir), cells=w.mesh_info.n_cells, faces=w.mesh_info.n_faces,
                  boundary_types=types, menu=action.text(), messages=messages)
    (out/'verification.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)
# Exercise the real cyclic edit action, createPatch, checkMesh and field reset.
from foamstudio.ui.dialogs.cyclic_dialog import CyclicDialog
from foamstudio.core import polymesh
pair=next(b.name for b in w.model.boundaries if b.mesh_type=='cyclic')
dlg=CyclicDialog(polymesh.read_boundary(w.case_dir),pair,w)
dlg.show();app.processEvents();dlg.grab().save(str(out/'cyclic-dialog.png'));dlg.close()
completed=[]
original=w.after_mesh_read
def after(*a,**kw):
    original(*a,**kw);completed.append(True)
w.after_mesh_read=after
with patch.object(CyclicDialog,'exec',return_value=1), patch.object(QMessageBox,'question',return_value=QMessageBox.Yes), patch.object(QMessageBox,'warning',message), patch.object(QMessageBox,'critical',message), patch.object(QMessageBox,'information',message):
    w.edit_boundary(pair)
    limit=time.monotonic()+90
    while time.monotonic()<limit and not completed and not messages:
        app.processEvents();time.sleep(.02)
    assert completed, (messages,w.console.text.toPlainText())
    assert not messages,messages
    assert 'Mesh OK.' in (w.case_dir/'log.checkCyclicMesh').read_text()
    from foamstudio.core.dictio import read_foam_dict
    for f in (w.case_dir/'0').iterdir():
        if f.is_file():
            fields=read_foam_dict(f)
            assert fields['boundaryField'][pair]['type']=='cyclic',f
(out/'cyclic-console.txt').write_text(w.console.text.toPlainText(),encoding='utf-8')
print('Cyclic GUI edit, native matching, checkMesh and initial fields passed',flush=True)
w.graphics.wait()
w.dirty = False
w.close()
app.processEvents()
