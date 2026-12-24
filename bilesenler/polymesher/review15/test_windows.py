"""Instantiate both real application windows separately, without opening a user project."""
from pathlib import Path
import sys,os,tempfile
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
if sys.version_info[:2]==(3,11):sys.path.append(str(D.parents[2]/'.venv/Lib/site-packages'))
with tempfile.TemporaryDirectory() as wd:
    os.environ.update(QT_QPA_PLATFORM='windows',MTAGWB_NO_SYNC='1',MTAGWB_MCP_BRIDGE='0',MIHAD_NO_MCP='1',
                      MIHAD_GUI_CANLI='0',MTAGWB_APP_ROOT=str(D.parents[2]),MTAGWB_SETTINGS=str(Path(wd)/'settings.json'))
    import pm_gate
    if sys.argv[1]=='wb':
        from workbench.app import create_app
        from workbench.ui.mainwindow import MainWindow
        from workbench.engines.mesh_polymesher import PolyMesherEngine
        from workbench.core.celljobs import worker_cmd
        app=create_app([sys.argv[0]])
        win=MainWindow()
        engine=PolyMesherEngine()
        assert Path(engine.backend(None))==pm_gate.BACKEND
        assert Path(engine.gui_script(None))==D/'polymesher_gui.py'
        assert str(D/'run_workbench.py') in worker_cmd()
    else:
        import polymesher_gui as g
        app=g.QtWidgets.QApplication([sys.argv[0]])
        app.setApplicationName('PM15check');app.setOrganizationName('PM15check')
        g.ensure_theme(app)
        win=g.MainWindow()
        assert Path(win.backend)==pm_gate.BACKEND
    print('Qt MainWindow OK',win.windowTitle(),pm_gate.BACKEND,flush=True)
    win.deleteLater()
    app.processEvents()

