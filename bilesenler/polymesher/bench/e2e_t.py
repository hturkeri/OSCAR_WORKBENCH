import os,sys,shutil,time
pass
sys.path.insert(0,'/home/claude/pm/agentS1')
from PyQt5 import QtWidgets
import polymesher_gui as g
app=QtWidgets.QApplication([])
def mk():
    w=g.MainWindow(); w.errs=[]; w._error=lambda m,*a,**k: w.errs.append(m); w.backend='/home/claude/pm/agentS1/polyMesher'; return w
def wait(w,t=400):
    t0=time.time()
    for k in range(3):
        while (w.proc is not None or w._boi_pending) and time.time()-t0<t: app.processEvents(); time.sleep(0.02)
        for _ in range(20): app.processEvents(); time.sleep(0.01)
R='/home/claude/pm/agentS1/run/'
# 1) two-solid kutu, body BOI
wd='/tmp/s1_e2e/wd1'; shutil.rmtree(wd,ignore_errors=True); w=mk()
w.ed_geom.setText(R+'kutu_two_solids.step'); w.ed_workdir.setText(wd); w.import_geometry(); wait(w)
print('volumes',w.volumes,'faces',len(w.faces),'facevol',len(w.facevol),'errs',w.errs)
w.cb_loc_kind.setCurrentIndex(2); w.cb_boi_src.setCurrentIndex(1)
i=[k for k in range(w.cb_loc_body.count()) if w.cb_loc_body.itemText(k).split()[0]=='2' or w.cb_loc_body.itemText(k)=='2']
print('body items',[w.cb_loc_body.itemText(k) for k in range(w.cb_loc_body.count())])
w.cb_loc_body.setCurrentIndex(i[0] if i else 1); w.sp_loc_size.setValue(0.3); w.add_local(); wait(w)
print('local',w.state['local'],'errs',w.errs,'unassigned',len(w.unassigned_faces()),'actors',len(w.viewer.boi_actors))
w.generate_surface(); wait(w); print('surf',w.surf is not None, w.errs)
w.generate_volume(); wait(w); print('mesh',w.mesh is not None, w.errs)
print(open(wd+'/mesh.cfg').read())
# 2) swirler + file BOI
wd='/tmp/s1_e2e/wd2'; shutil.rmtree(wd,ignore_errors=True); w=mk()
w.ed_geom.setText('/home/claude/pm/agentS1/run/swirler.scdoc'); w.ed_workdir.setText(wd); w.import_geometry(); wait(w)
print('swirler faces',len(w.faces),'zones',[z['name'] for z in w.state['zones']],'errs',w.errs, 'min/max',w.sp_min.value(),w.sp_max.value())
w.sp_min.setValue(0.559); w.sp_max.setValue(8.95)
w.cb_loc_kind.setCurrentIndex(2); w.cb_boi_src.setCurrentIndex(0); w.ed_boi_file.setText(R+'boi_cyl.step'); w.sp_loc_size.setValue(1.5); w.add_local(); wait(w)
print('local',w.state['local'],'errs',w.errs,'actors',len(w.viewer.boi_actors))
w.generate_surface(); wait(w); print('surf',w.surf is not None,w.errs)
w.apply_layers(); w.generate_volume(); wait(w); print('mesh',w.mesh is not None,w.errs)
print(open(wd+'/mesh.cfg').read()[:1200])
