"""Cyclic pair editor and validated asynchronous mesh update."""
from pathlib import Path
import tempfile
from PySide6.QtWidgets import QLabel, QFormLayout, QMessageBox
from PySide6.QtCore import QTimer
from ..widgets import FluentDialog, VecEdit, NumEdit, combo
from ...core import polymesh, cyclic
from ...core.runner import FoamJob
from ...core.foamenv import to_native_path

class CyclicDialog(FluentDialog):
    def __init__(self, patches, name, parent=None):
        super().__init__('Periodic / Cyclic Boundary',parent)
        self.setMinimumWidth(840)
        self.name=name;self.patches=patches
        patch=next(p for p in patches if p.name==name);e=patch.entries
        self.body.addWidget(QLabel(f'Boundary: {name} ({patch.n_faces} faces)'))
        form=QFormLayout();self.body.addLayout(form)
        candidates=[p for p in patches if p.name!=name and p.n_faces==patch.n_faces and
            (not p.is_constraint or p.type in ('symmetry','symmetryPlane') or
             (p.type=='cyclic' and p.entries.get('neighbourPatch')==name))]
        self.neighbour=combo([(p.name,p.name) for p in candidates],str(e.get('neighbourPatch','')))
        if patch.type=='cyclic':self.neighbour.setEnabled(False)
        form.addRow('Neighbour patch',self.neighbour)
        self.transform=combo([('unknown','Automatic from matching geometry'),('translational','Translational'),('rotational','Rotational')],str(e.get('transform','unknown')))
        form.addRow('Transform',self.transform)
        def vec(key,default):
            try:return cyclic.vector(e.get(key,default))
            except (ValueError,TypeError):return default
        self.separation=VecEdit(vec('separationVector',[0,0,0]));form.addRow('Translation to neighbour [m]',self.separation)
        self.axis=VecEdit(vec('rotationAxis',[0,0,1]));form.addRow('Rotation axis',self.axis)
        self.centre=VecEdit(vec('rotationCentre',[0,0,0]));form.addRow('Rotation centre [m]',self.centre)
        for vector_edit in (self.separation,self.axis,self.centre):
            for edit in vector_edit.edits:
                edit.setMinimumWidth(150)
                edit.setMaximumWidth(190)
                edit.setCursorPosition(0)
                edit.setToolTip(edit.text())
        self.tolerance=NumEdit(float(e.get('matchTolerance',1e-6)),width=130);form.addRow('Match tolerance',self.tolerance)
        note=QLabel('Both patches and all solution fields use cyclic coupling.\n'
                    'Face ordering and geometry are checked before applying.\n'
                    'Rotation angle is determined from the paired geometry.');note.setWordWrap(True);self.body.addWidget(note)
        self.transform.currentIndexChanged.connect(self._enable);self._enable()
        self.btns['OK'].setEnabled(bool(candidates))
        if not candidates:self.body.addWidget(QLabel('No compatible neighbour with the same face count is available.'))
    def _enable(self):
        typ=self.transform.currentData();self.separation.setEnabled(typ=='translational')
        self.axis.setEnabled(typ=='rotational');self.centre.setEnabled(typ=='rotational')
    def values(self):
        # Reject incomplete/non-numeric input instead of NumEdit's zero fallback.
        active=[self.tolerance]
        if self.transform.currentData()=='translational':active+=self.separation.edits
        if self.transform.currentData()=='rotational':active+=self.axis.edits+self.centre.edits
        for e in active:float(e.text().strip().replace(',','.'))
        return self.neighbour.currentData(),cyclic.settings(self.transform.currentData(),self.separation.value(),self.axis.value(),self.centre.value(),self.tolerance.value())
    def accept(self):
        try:self.values()
        except (ValueError,TypeError) as exc:
            QMessageBox.warning(self,'Cyclic Boundary',str(exc));return
        super().accept()

def edit_cyclic(window,name):
    if window.case_dir is None or window.runner.busy or not window.require_foam():return
    if not all(window.inst.has_app(x) for x in ('createPatch','checkMesh')):
        QMessageBox.warning(window,'Cyclic Boundary','OpenFOAM createPatch and checkMesh are required.');return
    case=Path(window.case_dir).resolve()
    try:
        dlg=CyclicDialog(polymesh.read_boundary(case),name,window)
        if not dlg.exec():return
        other,attrs=dlg.values()
        temporary=tempfile.TemporaryDirectory(prefix='.cyclic-',dir=case)
        stage=Path(temporary.name)
        try:cyclic.prepare_case(case,stage,name,other,attrs)
        except Exception:temporary.cleanup();raise
    except (OSError,ValueError,KeyError) as exc:
        QMessageBox.warning(window,'Cyclic Boundary',str(exc));return
    window.console.write(f'Checking cyclic pair: {name} <-> {other}')
    def fail(message):
        temporary.cleanup();window.console.error(message)
        QMessageBox.warning(window,'Cyclic Boundary',message)
    def finish(code):
        # The runner finishes its queue before the replacement/reset dialog opens.
        def apply():
            try:
                log=(case/'log.checkCyclicMesh').read_text(encoding='utf-8',errors='replace')
                if code or 'Mesh OK.' not in log:
                    fail('Cyclic mesh validation failed. See log.checkCyclicMesh.');return
                cyclic.check_result(stage,name,other)
                if window.case_dir is None or Path(window.case_dir).resolve()!=case:
                    temporary.cleanup();return
                if not window._confirm_replace_mesh(staged=True):temporary.cleanup();return
                def initialize():
                    return window.after_mesh_read({name:'cyclic',other:'cyclic'},display=True,announce=True,new_mesh=True)
                cyclic.publish_case(stage,case,reset_results=True,after_install=initialize)
                window.pages['boundaries'].select(name)
                window.console.write('Cyclic coupling applied to both patches and solution fields.')
                temporary.cleanup()
            except (OSError,ValueError,KeyError) as exc:fail(str(exc))
        QTimer.singleShot(0,apply)
    def created(code):
        if code:fail('Could not match cyclic faces. See log.createCyclicPatch.');return
        QTimer.singleShot(0,lambda: window.runner.submit(FoamJob('checkMesh',
            ['-case',to_native_path(stage)],add_case_arg=False,
            log_name='log.checkCyclicMesh',on_done=finish)))
    window.runner.submit(FoamJob('createPatch',['-overwrite','-case',to_native_path(stage)],
        add_case_arg=False,log_name='log.createCyclicPatch',on_done=created))
