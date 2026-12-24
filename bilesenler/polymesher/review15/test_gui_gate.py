"""Exercise the real Qt completion path with a headless widget and no OpenGL context."""
from pathlib import Path
import tempfile
import shutil
import polymesher_gui as g
from test_gate import cube
from unittest.mock import Mock

class Window(g.QtWidgets.QWidget):
    _stage=g.MainWindow._stage
    _clean_stage=g.MainWindow._clean_stage
    _commit_volume=g.MainWindow._commit_volume
    _commit_side_file=g.MainWindow._commit_side_file
    _present_volume=g.MainWindow._present_volume
    _volume_done=g.MainWindow._volume_done
    def __init__(self,wd):
        super().__init__()
        self.workdir=lambda:str(wd)
        self._stage_name="stage"
        self.state=g.default_state()
        self.state["volume"]["foamCase"]="foamCase"
        self.lbl_quality=g.QtWidgets.QLabel()
        self._last_job=None
        self._shown_rev={}
        self._rev=[0]*len(g.TASKS)
        self.status=["todo"]*len(g.TASKS)
        self._fail_info={}
        self.display_mode=Mock()
        self.log=print
        self._load_polymesh=lambda p:g.PolyMeshData(p,1.0)
        self._job_params_changed=lambda *a:False
        self._mark=lambda t,status:self.status.__setitem__(t,status)
        for name in ("_log_surface_reuse","_commit_saved_surface","_show_bl_result","_commit_records",
                     "_results_meta","_redraw","_error","error_summary"):
            setattr(self,name,Mock(return_value=""))
    def run(self,out):
        self._bl_log=None
        self._volume_done(True,out)

if __name__=="__main__":
    app=g.QtWidgets.QApplication([])
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        w=Window(wd)
        stage=Path(w._stage("foamCase"))
        cube(stage)
        w.run("wrote OpenFOAM mesh")
        assert w.status[g.T_VOLUME]=="done" and not w.mesh_invalid
        active=wd/"foamCase/constant/polyMesh"
        before=g.pm_gate.digest(active)
        shutil.copytree("test/kutu_bl_yokCase",stage)
        w.run(Path("test/pm.log").read_text(encoding="latin1"))
        assert w.status[g.T_VOLUME]=="done" and not w.mesh_invalid
        assert "original" in w.mesh.gate_report
        assert g.pm_gate.digest(active)==w.mesh.gate_report["sha256"]
        before=g.pm_gate.digest(active)
        from unittest.mock import patch
        shutil.copytree("test/kutu_bl_yokCase",stage)
        with patch("stage_repair.repair",return_value={"status":"FAIL","path":"simulated"}):
            w.run(Path("test/pm.log").read_text(encoding="latin1"))
        assert w.status[g.T_VOLUME]=="failed" and w.mesh_invalid
        assert g.pm_gate.digest(active)==before
        assert g.pm_gate.digest(wd/"foamCase_invalid/constant/polyMesh")==w.mesh.gate_report["sha256"]
        for item in w.mesh.gate_report["sets"].values():
            kind,ids=g.pm_gate.read_set(Path(w.mesh.gate_report["path"]).parent/item["file"])
            idx=g.gate_view.faces(w.mesh,kind,ids)
            data=g.gate_view.actor(w.mesh,idx).GetMapper().GetInput()
            assert data.GetNumberOfCells()==len(idx)>0
            print(kind,len(ids),"->",len(idx),"polygons")
        print("Qt completion, quarantine and VTK geometry passed")
