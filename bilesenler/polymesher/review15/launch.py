"""Start one local UI, or verify the same interpreter and dependencies without opening a window."""
import sys,os,ctypes,runpy
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
if sys.version_info[:2]==(3,11):sys.path.append(str(D.parents[2]/'.venv/Lib/site-packages'))
import pm_gate
mode=sys.argv.pop(1)
assert mode in ('mesh','wb')
os.environ['MTAGWB_APP_ROOT']=str(D.parents[2])
os.environ['POLYMESHER']=str(pm_gate.BACKEND)
if pm_gate.BACKEND!=pm_gate.NATIVE:
    for dll in ['convex','patch','junction','trace']:
        ctypes.CDLL(str(D/(dll+'.dll')))
if not (pm_gate.FOAM/'bin/checkMesh.exe').is_file():raise FileNotFoundError('checkMesh.exe')
if sys.argv[1:]==['--self-test']:
    if mode=='mesh':
        import polymesher_gui as g
        assert g.pm_gate.ROOT==D
    else:
        import workbench.ui.mainwindow
        from workbench.core.celljobs import worker_cmd
        from workbench.engines.mesh_polymesher import PolyMesherEngine
        assert str(D/'run_workbench.py') in worker_cmd()
        assert Path(PolyMesherEngine().gui_script(None)).parent==D
    print('review15',mode,pm_gate.BACKEND,sys.executable)
else:
    sys.argv[0]=str(D/('polymesher_gui.py' if mode=='mesh' else 'run_workbench.py'))
    runpy.run_path(sys.argv[0],run_name='__main__')
