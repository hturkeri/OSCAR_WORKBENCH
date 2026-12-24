"""Offscreen verification with throwaway project, synthetic table and small cold-flow case."""
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
os.environ.update(QT_QPA_PLATFORM="offscreen",MIHAD_CFD_CORES="1")
for var in ("DESIGNLOOP_SAVE_TO","DETJOB_WATCH","MIHAD_CFD_WB_KURULUM","MTAGWB_FAKE_ENGINES"):
    os.environ.pop(var,None)
from start import HOME, VAR, command
import json
import tempfile
import subprocess
from unittest.mock import patch
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import QSettings
from PySide6.QtGui import QFontDatabase,QFont
from PySide6.QtTest import QTest
import domain as d

evidence = HOME/"evidence"
evidence.mkdir(exist_ok=True)
checks = []


def passed(name):
    print("PASS",name,flush=True)
    checks.append(name)


def expect_error(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected error")


def fonts(app):
    for f in ("segoeui","segoeuib","seguisb","consola","arial"):
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/"+f+".ttf")
    app.setFont(QFont("Segoe UI",10))


def host_test(path):
    from workbench.app import create_app
    from workbench.core.project import Project
    from workbench.engines import setup_oscar,solution_oscar
    from host import StudioHost,KEY
    app = create_app(["Studio"])
    fonts(app)
    w = StudioHost()
    w.resize(1510,880)
    w.show()
    QTest.qWait(150)
    c = w.controller
    a = w.add_from_toolbox("studio_analysis")
    QTest.qWait(260)
    assert len(a.cells)==5 and a.id in w.scene.system_items
    assert w.studio_button.isVisible()
    assert w.grab().save(str(evidence/"workbench.png"))
    b = w.add_from_toolbox("studio_cfd")
    original = w.add_from_toolbox("fluid_flow_corrected")
    assert len(b.cells)==3 and original.sid not in c.project.options[KEY]
    passed("Workbench tools / 5 and 3 cells")
    data = c.project.to_dict()
    fp = path / "studio.wbpj"
    d.atomic_json(fp,data)
    restored = Project.load(fp)
    assert restored.options[KEY] == [a.sid,b.sid]
    assert restored.get_system(a.sid).template_id=="fluid_flow_corrected"
    passed("Workbench project roundtrip / stable template IDs")
    folder = path/"demo"
    folder.mkdir()
    ctx = c.make_context(a.cells[-1])
    ctx.cell.outputs["case_dir"] = str(folder)
    engine = c.engines.get(ctx.cell.engine_id)
    assert engine.viewer_command(ctx) == command(folder,"--no-launcher")
    old = c.make_context(original.cells[-1])
    old.cell.outputs["case_dir"] = str(folder)
    assert "--studio" not in engine.viewer_command(old)
    passed("Results / original and Studio isolated")
    ctx = c.make_context(a.cells[-2])
    ctx.cell.outputs["case_dir"] = str(folder)
    with patch.object(solution_oscar,"launch_gui") as gui:
        c.engines.get(ctx.cell.engine_id).edit(ctx)
        assert gui.call_args.args[0] == command(folder,"--no-launcher")
        c.engines.get(ctx.cell.engine_id).watch(ctx,SimpleNamespace(watch={"case_dir":str(folder)},job_dir=path))
        assert gui.call_args.kwargs["env"]["DETJOB_WATCH"]==str(path)
    passed("Solution and watcher launch contract")
    ctx = c.make_context(a.cells[-3])
    ctx.workdir = path
    result = dict(inst=None,case_dir=folder,model_path=folder/"foamstudio.json")
    eng = c.engines.get(ctx.cell.engine_id)
    with patch.object(eng,"reusable_case",return_value=result),patch.object(setup_oscar,"launch_gui") as gui:
        eng.edit(ctx)
        assert gui.call_args.args[0] == command(folder,"--no-launcher")
        env = gui.call_args.kwargs["env"]
        assert env["MIHAD_CFD_WB_KURULUM"]=="1" and env["DESIGNLOOP_SAVE_TO"]
    passed("Setup / command and save handshake")
    other = c.duplicate_system(b.id)
    assert other.sid in c.project.options[KEY]
    c.undo()
    assert other.sid not in c.project.options[KEY]
    c.redo()
    assert other.sid in c.project.options[KEY]
    passed("Duplicate and undo/redo preserve Studio identity")
    downstream = c.transfer_to_new(a.cells[1],"studio_cfd")
    assert downstream.sid in c.project.options[KEY] and downstream.template_id=="mihad_corrected"
    passed("Mesh transfer to new Studio CFD system")
    w.hide()


def unit_tests(path):
    import numpy as np
    import pyvista as pv
    from instruments import sample,Telemetry
    from foamstudio.core.model import CaseModel,BoundaryCondition
    assert d.quantity("1,2 bar","Pa")==120000 and d.quantity("2*15 g/s","kg/s")==.03
    assert d.quantity("25 °C","K")==298.15 and d.quantity("36 km/h","m/s")==10
    for bad in ("1/0","5 bar","-1 K","1e400","1**99","eval(2)","1e-99 - 2"):
        expect_error(lambda:d.quantity(bad,"K"))
    passed("SI conversions, arithmetic, rejection of invalid inputs")
    m = CaseModel()
    a,b = [BoundaryCondition(n,"velocity-inlet") for n in ("A","B")]
    m.boundaries = [a,b,BoundaryCondition("wall")]
    hist = d.Changes(m)
    expect_error(lambda:hist.apply(["A","wall"],"vel_mag","1 m/s"))
    assert hist.apply(["A","B"],"vel_mag","21 m/s")==2
    hist.step()
    assert a.vel_mag==b.vel_mag==1
    hist.step(True)
    b.vel_mag=9
    expect_error(hist.step)
    assert a.vel_mag==21 and b.vel_mag==9
    passed("Atomic BC selection, undo/redo, stale edits")
    m.models.species = "fgm"
    m.methods.p_v_coupling = "SIMPLEC"
    m.run.cores = 64
    m.models.radiation = "p1"
    errors = d.extra_checks(m,"simpleSprayFGMFOAM",8)
    assert {"methods","run-calculation","models"} <= {i.page for i in errors}
    passed("Solver and CPU safeguards")
    ds = pv.PolyData(np.array([[0.,0,0],[1,0,0],[0,1,0]]),[3,0,1,2])
    ds.point_data["T"] = [300.,400.,500.]
    assert abs(sample(ds,0,"T",(.1,.2,0.))-350.)<1e-8
    ds.cell_data["p"] = [1234.]
    assert sample(ds,0,"p",(.1,.2,0.))==1234
    passed("VTK barycentric point value and cell scalar")
    t = Telemetry()
    for line in ("Time = 3","smoothSolver: Solving for Ux, Initial residual = 0.07, Final residual = 0","bounding epsilon","FOAM FATAL ERROR"):
        t.feed(line)
    t.feed("trapFpe: Floating point exception trapping enabled (FOAM_SIGFPE).")
    assert t.time=="3" and t.last["Ux"]==.07 and len(t.alerts)==2
    passed("Live residual and fault parser")
    f = path/"table.npz"
    data = dict(Zmean=[0.,1.],Zseg=[0.,1.],c=[0.,1.],eta=[0.],columns=["T_K"],values=np.full((2,2,2,1,1),450.))
    np.savez(f,**data)
    d.atomic_json(path/"tableMetadata.json",{"source_metadata":{"config":{"mechanism":"sample.yaml","pressure":101325}}})
    assert len(d.audit_table(f,200000,"other.yaml")["warnings"])==2
    data["values"].flat[0]=np.nan
    np.savez(path/"bad.npz",**data)
    expect_error(lambda:d.audit_table(path/"bad.npz",101325,"sample.yaml"))
    passed("Synthetic 4D table, metadata mismatch and NaN rejection")
    d.atomic_json(path/"report.json",{"v":1})
    expect_error(lambda:d.atomic_json(path/"report.json",{"v":float("nan")}))
    assert json.loads((path/"report.json").read_text())=={"v":1}
    passed("Atomic report / preservation on error")


def studio_test(path):
    from studio import StudioWindow, StudioSettings, autodetect
    from foamstudio.ui.theme import QSS
    from foamstudio.core.model import BoundaryCondition
    app = QApplication(["Studio"])
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    fonts(app)
    settings = StudioSettings()
    settings.q = QSettings(str(path/"sample.ini"),QSettings.IniFormat)
    inst = autodetect(settings)
    w = StudioWindow(settings,inst)
    w.resize(1700,950)
    w.show()
    QTest.qWait(250)
    assert w.issues.count() and w.dock.isVisible()
    assert w.grab().save(str(evidence/"studio.png"))
    passed("Qt window and missing mesh check")
    w.model.boundaries = [BoundaryCondition(x,"mass-flow-inlet") for x in ("primary","secondary")]
    w.reveal(1)
    w.tree.selectAll()
    w.value.setText("2 * 15 g/s")
    assert w.commit.isEnabled()
    w.commit.click()
    assert all(b.mass_flow==.03 for b in w.model.boundaries)
    w.undo_btn.click()
    assert w.model.boundaries[1].mass_flow==1
    w.redo_btn.click()
    assert w.model.boundaries[1].mass_flow==.03
    w.name_filter.setText("primary")
    assert w.chosen()==["primary"]
    passed("Qt bulk editing, undo and filtering")
    w.model.models.species = "fgm"
    w.model.methods.p_v_coupling = "SIMPLEC"
    assert not w.allowed()
    w.model.models.species = "off"
    w.model.methods.p_v_coupling = "SIMPLE"
    w.start_audit(path/"table.npz")
    for _ in range(150):
        QTest.qWait(30)
        if not w.job:
            break
    assert w.audit and w.audit["temperature_K"]==[450.,450.]
    passed("Qt FGM gate and threaded audit")
    w.model.boundaries=[]
    w.model.models.viscous.model="laminar"
    w.model.run.iterations=3
    w.name_filter.clear()
    case = path/"duct"
    case.mkdir()
    w.case_dir = case
    w.runner.configure(inst,case)
    writer = w.writer()
    writer.write_minimal_controldict()
    writer.write_block_mesh((0,0,0),(.1,.02,.02),(10,4,4),{"xmin":("inlet","patch"),"xmax":("outlet","patch")})
    def execute(name):
        exe,args = inst.command(name,[])
        run = subprocess.run([exe,*args],env=inst.environment(),cwd=case,stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,timeout=40,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        lines = run.stdout.decode("utf8","replace")
        print(name,run.returncode,lines[-500:],flush=True)
        assert run.returncode==0
        return lines
    execute("blockMesh")
    w.after_mesh_read({"inlet":"velocity-inlet","outlet":"pressure-outlet"},display=False)
    assert len(w.model.boundaries)==6
    passed("Real OpenFOAM blockMesh / 160 cells")
    w.tick()
    assert not [i for i in w.check_case() if i.level=="error"]
    assert w.write_case(quiet=True)
    from workbench.engines import default_registry
    setup = default_registry().get("oscar_corrected_setup")
    context = SimpleNamespace(workdir=path)
    with patch.dict(os.environ,{"DESIGNLOOP_SAVE_TO":str(setup.save_path(context))}), patch.object(QMessageBox,"information"):
        w.save_for_designloop()
    saved = setup.collect_edit(context)
    assert saved["solver"]=="simpleFoam" and len(saved["model"]["boundaries"])==6
    passed("Studio save to Workbench setup / read-back")
    w.writer().write_system(end_time=3)
    log = execute("simpleFoam")
    from foamstudio.ui.mainwindow import SolverLogParser
    w.console.clear()
    w.parser = SolverLogParser(start_iteration=0,transient=False)
    w.solver_running=True
    w._run_target=3
    w._labels=[]
    w._rows=0
    w._t_last=w._t_avg=w._pending_rec=None
    w._prepare_report_plots(w.writer())
    for line in log.splitlines():
        w._on_runner_line(line)
    for event in w.parser.close():
        w._handle_event(event,False)
    w._flush_row(False)
    w.solver_running=False
    assert len(w.residual_history)==3
    w.gtabs.setCurrentWidget(w.residual_plot)
    QTest.qWait(240)
    assert not w.telemetry.alerts
    w.reveal(3)
    assert w.telemetry.last and "End" in log
    assert len([s for s in log.splitlines() if s.startswith("Time = ")])==3
    assert w.grab().save(str(evidence/"solution.png"))
    passed("Real single-process simpleFoam / 3 iterations / residuals")
    d.atomic_json(path/"check.json",d.report(w))
    assert json.loads((path/"check.json").read_text(encoding="utf8"))["solver"]=="simpleFoam"
    passed("JSON report with live case model")
    w.hide()


if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=VAR) as tmp:
        folder = Path(tmp)
        if "--host" in sys.argv:
            host_test(folder)
            group = "host"
        else:
            unit_tests(folder)
            studio_test(folder)
            group = "studio"
        d.atomic_json(evidence/(group+"-checks.json"),checks)
