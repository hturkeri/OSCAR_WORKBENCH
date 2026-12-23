"""Run with the GUI Python runtime. No project, user settings or build files are modified."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / "review15"
EXE = ROOT / "polyMesher.exe"
CASES = {"box": ("gmsh", False), "mimesh": ("mimesh", False), "pipe": ("gmsh", True)}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exercise(g, app, folder, kernel, pipe):
    window = g.MainWindow()
    errors = []
    window._error = errors.append  # keep modal error messages in the test output
    assert Path(window.backend).samefile(EXE)
    assert g.pm_gate.validator(window.backend, True) is g.pm_gate.check

    def run(task, start):
        print("Task", g.TASKS[task], flush=True)
        deadline = time.monotonic() + 150
        start()
        while window.proc is not None and time.monotonic() < deadline:
            app.processEvents()
            g.QtCore.QThread.msleep(15)
        assert window.proc is None, f"Timeout in {start.__name__}"
        assert not errors, errors
        assert window.status[task] == "done", (window.status, window._fail_info)

    step = "boru.step" if pipe else "kutu.step"
    print(kernel, step, flush=True)
    window.state.update(geometry=str(GUI / "run" / step), workdir=str(folder))
    window.state["volume"].update(mesher=kernel, threads=2, tetThreads=1)
    window.state["sizing"].update(minSize=0.3 if pipe else 0.5, maxSize=1.2 if pipe else 2)
    window.state["layers"].update(enabled=pipe, mode="firstHeight", n=3, firstHeight=0.1,
                                  growth=1.2, constant=False)
    if pipe:
        window.state["zones"] = [
            dict(name="inlet", type="inlet", faces=[3]),
            dict(name="outlet", type="outlet", faces=[2]),
            dict(name="boru_duvar", type="wall", faces=[1]),
        ]
        window.state["layers"]["zones"] = ["boru_duvar"]
    window._refresh_all()
    run(g.T_IMPORT, lambda: window.import_geometry(keep_setup=True))
    assert Path(window.workdir()).resolve() == folder.resolve()
    assert window.faces
    run(g.T_SURFACE, window.generate_surface)
    assert len(window.surf[1]) > 0
    run(g.T_VOLUME, window.generate_volume)
    assert window.state["volume"]["mesher"] == kernel
    case = folder / window.state["volume"]["foamCase"]
    record = json.loads((case / "polyMesher_kayit.json").read_text(encoding="utf-8-sig"))
    assert "qualityCore" in record and "qualityFinish" in record, record.keys()
    assert record["qualityFinish"]["status"] in ("accepted", "clean"), record["qualityFinish"]
    report = window.mesh.gate_report
    assert not window.mesh_invalid and report["status"] == "PASS", report
    assert all(report["checks"][k]["status"] == "PASS" for k in ("basic", "full"))
    assert report["sha256"] == g.pm_gate.digest(case / "constant/polyMesh")
    assert window.mesh.n_cells > 0 and "original" not in report
    if pipe:
        assert record["qualityFinish"]["columns"] > 0
    # Replay the GUI's exported config in a separate, empty job directory.
    # No cached surface is available there, so the CLI regenerates it from STEP.
    cli = folder / "cli"
    cli.mkdir()
    for item in ("geometry.step", "mesh.cfg"):
        shutil.copyfile(folder / item, cli / item)
    result = subprocess.run([str(EXE), "mesh.cfg"], cwd=cli, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=150)
    assert result.returncode == 0 and b"RESULT: mesh valid" in result.stdout, result.stdout[-1200:]
    cli_hash = g.pm_gate.digest(cli / case.name / "constant/polyMesh")
    assert cli_hash == report["sha256"], (cli_hash, report["sha256"])
    print(json.dumps(dict(kernel=kernel, geometry=step, cells=window.mesh.n_cells,
                          native=record["qualityFinish"], metrics=report["metrics"],
                          checks=report["checks"], gui_cli_sha256=cli_hash)), flush=True)
    window.deleteLater()
    app.sendPostedEvents(None, g.QtCore.QEvent.DeferredDelete)


def main():
    if not __debug__:
        raise RuntimeError("Run without -O to enable all checks")
    if set(sys.argv[1:]).difference(CASES):
        raise SystemExit("Usage: test_gui.py [box] [mimesh] [pipe]")
    binary = sha(EXE)
    print("Installed", binary, flush=True)
    build = ROOT / "quality/build/polyMesher.exe"
    if build.exists():
        assert sha(build) == binary, "Build differs from installed engine"
    with tempfile.TemporaryDirectory(prefix="pm_gui_") as tmp:
        os.environ.update(POLYMESHER_SETTINGS_DIR=tmp, MTAGWB_NO_SYNC="1",
                          QT_QPA_PLATFORM="offscreen", POLYMESHER_NO_MCP="1",
                          MTAGWB_MCP_BRIDGE="0", MIHAD_NO_MCP="1", MIHAD_GUI_CANLI="0",
                          MTAGWB_APP_ROOT=str(ROOT.parents[1]), OMP_NUM_THREADS="2")
        for key in ("POLYMESHER", "DETJOB_WATCH"):
            os.environ.pop(key, None)
        sys.path.insert(0, str(GUI))
        if sys.version_info[:2] == (3, 11):
            sys.path.append(str(ROOT.parents[1] / ".venv/Lib/site-packages"))
        import polymesher_gui as g
        # Match review20/src/test_host.py. Only the OpenGL display is replaced.
        class HeadlessWidget(g.QtWidgets.QWidget):
            def __init__(self, viewer, parent):
                super().__init__(parent)
                self.window = g.vtk.vtkGenericOpenGLRenderWindow()
                self.window.SetReadyForRendering(False)
                self.interactor = g.vtk.vtkGenericRenderWindowInteractor()
                self.interactor.EnableRenderOff()
                self.interactor.Initialize = lambda: None
                self.interactor.SetRenderWindow(self.window)
                self.window.Render = lambda: None

            def GetRenderWindow(self):
                return self.window

        g._VTKWidget = HeadlessWidget
        app = g.QtWidgets.QApplication([sys.argv[0]])
        g.ensure_theme(app)
        for name in dict.fromkeys(sys.argv[1:] or CASES):
            exercise(g, app, Path(tmp) / name, *CASES[name])
        assert sha(EXE) == binary, "Engine changed during test"


if __name__ == "__main__":
    main()
