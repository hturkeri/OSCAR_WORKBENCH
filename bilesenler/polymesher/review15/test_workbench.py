"""Use actual mesh generation and real checkMesh. Stub solver dependencies before launch."""
from types import SimpleNamespace as NS
from unittest.mock import patch
from pathlib import Path
import tempfile
import shutil
from workbench.engines import mesh_polymesher as mesh, solution_oscar as sol, solution_oscar_private as private
from workbench.engines import setup_oscar as setup, setup_oscar_private as ps
import pm_gate
from test_gate import cube
import threading

with tempfile.TemporaryDirectory() as td:
    wd=Path(td)
    cube(wd/"foamCase")
    before=pm_gate.digest(wd/"foamCase/constant/polyMesh")
    src=NS(type=mesh.CellType.GEOMETRY,outputs={"step":str(pm_gate.ROOT/"test/kutu.step")},settings={})
    ctx=NS(workdir=wd,inputs=[src],settings=NS(),params={},cell=NS(settings={"cfg_text":"scale 0.001\nminSize 0.5\nmaxSize 2","fluent":False}),log=print,cancel=threading.Event())
    engine=mesh.PolyMesherEngine()
    with patch.object(engine,"run_loc",return_value=("local",1)),patch.object(engine,"mesher_dir",return_value=pm_gate.ROOT.parent):
        result=engine.update(ctx)
        assert result.ok and result.outputs["metrics"]["non_orthogonality_max"]<50,result
        assert pm_gate.digest(wd/"foamCase/constant/polyMesh")!=before
    bad=wd/"invalid"
    shutil.copytree(pm_gate.ROOT/"test/kutu_bl_yokCase",bad)
    (bad/private.CASE_FILE).write_text("{}")
    src.outputs={"foam_case":str(bad),"case_dir":str(bad)}
    src.type=mesh.CellType.SETUP
    sentinel=wd/"case/keep"
    sentinel.parent.mkdir()
    sentinel.write_text("keep")
    for obj,module,func in [(setup.OscarSetupEngine(),setup,"load_foamstudio"),(ps.OscarPrivateSetupEngine(),ps,"load_private_foamstudio")]:
        with patch.object(module,func):
            try:obj.prepare_case(ctx)
            except mesh.EngineError as exc:assert "checkMesh FAIL" in str(exc)
            else:raise AssertionError("Invalid mesh imported")
    obj=sol.OscarSolutionEngine()
    with patch.object(sol,"load_foamstudio"),patch.object(sol,"require_installation"),patch.object(obj,"run_loc",return_value=("local",1)),patch.object(sol,"_copy_case") as cp:
        result=obj.update(ctx)
        assert not result.ok and "checkMesh FAIL" in result.message,result
        cp.assert_not_called()
    obj=private.OscarPrivateSolutionEngine()
    with patch.object(private,"solver_exe",return_value=str(pm_gate.BACKEND)),patch.object(obj,"_foreign_inputs",return_value=[]),patch.object(obj,"_prepare") as cp:
        result=obj.update(ctx)
        assert not result.ok and "checkMesh FAIL" in result.message,result
        cp.assert_not_called()
    assert sentinel.read_text()=="keep"
    print("Workbench mesh generation, setup and solution rejection passed")
