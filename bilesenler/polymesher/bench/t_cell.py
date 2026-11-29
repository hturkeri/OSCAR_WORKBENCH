import os,sys,shutil,time
sys.path.insert(0,'/home/claude/pm/agentS1')
from PyQt5 import QtWidgets
import polymesher_gui as g
app=QtWidgets.QApplication([])
w=g.MainWindow(); w.errs=[]; w._error=lambda m,*a,**k: w.errs.append(m); w.backend='/home/claude/pm/agentS1/polyMesher'
def wait(t=300):
    t0=time.time()
    for k in range(3):
        while (w.proc is not None) and time.time()-t0<t: app.processEvents(); time.sleep(0.02)
        for _ in range(20): app.processEvents(); time.sleep(0.01)
wd='/tmp/s1_e2e/wdc'; shutil.rmtree(wd,ignore_errors=True)
w.ed_geom.setText('/home/claude/pm/agentS1/run/kutu_silindir.step'); w.ed_workdir.setText(wd); w.import_geometry(); wait()
print('default', w.state['volume'].get('maxCellSize'), 'maxCellSize' in open(wd+'/surface.cfg').read() if os.path.exists(wd+'/surface.cfg') else None)
w.sp_cell_max.setValue(1.5); w.generate_surface(); wait(); w.generate_volume(); wait()
c=open(wd+'/mesh.cfg').read(); print([l for l in c.split('\n') if 'maxCell' in l], [l for l in open(wd+'/surface.cfg').read().split('\n') if 'maxCell' in l], 'mesh', w.mesh is not None, w.errs)
w._save_project() if False else None
st=g.default_state(); print('old project default', st['volume']['maxCellSize'])
