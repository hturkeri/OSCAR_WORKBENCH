"""Patch: adlı bölgeler (Create Region), her alan için hatırlanan yama değeri (yeşil), halka (innerRadius)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import ROOT  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _fs(monkeypatch, comp):
    monkeypatch.syspath_prepend(str(ROOT / "bilesenler" / comp / "GUI"))
    for name in [m for m in sys.modules if m == "foamstudio" or m.startswith("foamstudio.")]:
        monkeypatch.delitem(sys.modules, name)
    from PySide6.QtWidgets import QApplication, QMessageBox
    QApplication.instance() or QApplication([])
    for n in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.No))
    from foamstudio.core import model, casewriter
    from foamstudio.ui.dialogs import patch_dialogs
    return model, casewriter, patch_dialogs


FIELDS = [("C", "Progress Variable"), ("Zmean", "Mixture Fraction"), ("U", "Velocity")]


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_values_are_remembered_per_field_and_green(monkeypatch, comp):
    model, _, pd = _fs(monkeypatch, comp)
    dlg = pd.PatchDialog(FIELDS, [model.PatchRegion("tube", shape="cylinder")])
    dlg.var.setCurrentRow(0)
    dlg.val.setText("1"); dlg.val.textEdited.emit("1")
    dlg.var.setCurrentRow(1)
    assert dlg.val.text() == ""                                   # Zmean'in henüz değeri yok
    dlg.val.setText("0.25"); dlg.val.textEdited.emit("0.25")
    dlg.var.setCurrentRow(0)
    assert float(dlg.val.text()) == 1.0                           # C'ye dönünce 1 görünür
    dlg.var.setCurrentRow(1)
    assert float(dlg.val.text()) == 0.25
    assert dlg.values == {"C": 1.0, "Zmean": 0.25}
    green = pd.GREEN.name()
    assert dlg.var.item(0).foreground().color().name() == green and dlg.var.item(0).font().bold()
    assert dlg.var.item(1).foreground().color().name() == green
    assert dlg.var.item(2).foreground().color().name() != green  # değer girilmeyen alan
    assert dlg.var.item(0).text().endswith("=  1") and dlg.var.item(1).text().endswith("=  0.25")
    dlg.var.setCurrentRow(1); dlg._clear_value()
    assert dlg.values == {"C": 1.0} and dlg.var.item(1).foreground().color().name() != green
    sent = []
    dlg.patch.connect(sent.append)
    dlg._patch()
    assert sent == []                                             # bölge seçilmeden yama yok
    dlg.reg.item(0).setSelected(True)
    dlg._patch()
    assert sent[0]["values"] == {"C": 1.0} and [r.name for r in sent[0]["regions"]] == ["tube"]


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_region_dialog_create_modify_delete(monkeypatch, comp):
    model, _, pd = _fs(monkeypatch, comp)
    dlg = pd.RegionDialog([], (0, 0.11, -0.07, 0.07, -0.03, 0.03))
    dlg.name.setText("flame-tube")
    pd.set_combo(dlg.shape, "cylinder")
    assert dlg.c_axis.currentData() == "x" and not dlg.p1.isVisibleTo(dlg)        # sade: eksen + aralık
    dlg.c_from.setValue(0.005); dlg.c_to.setValue(0.05)
    dlg.c_rad.setValue(0.066); dlg.c_inner.setValue(0.0295)
    dlg._create()
    dlg.name.setText("flame-tube"); dlg._create()                 # aynı ad ikinci kez eklenmez
    assert [r.name for r in dlg.regions] == ["flame-tube"]
    r = dlg.regions[0]
    assert r.shape == "cylinder" and r.radius == 0.066 and r.inner_radius == 0.0295 and r.p2 == [0.05, 0, 0]
    dlg.list.setCurrentRow(0)
    dlg.c_inner.setValue(0.07); dlg._modify()                     # iç yarıçap > dış: reddedilir
    assert dlg.regions[0].inner_radius == 0.0295
    dlg.name.setText("core"); pd.set_combo(dlg.shape, "sphere"); dlg._modify()
    assert dlg.regions[0].name == "core" and dlg.regions[0].shape == "sphere"
    dlg._delete()
    assert dlg.regions == []


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_regions_saved_in_case_model(monkeypatch, comp):
    model, _, _ = _fs(monkeypatch, comp)
    m = model.CaseModel()
    m.regions = [model.PatchRegion("tube", shape="cylinder", radius=0.066, inner_radius=0.029)]
    d = model.CaseModel.from_dict(model.CaseModel.to_dict(m) if hasattr(model.CaseModel, "to_dict")
                                  else __import__("dataclasses").asdict(m))
    assert d.regions[0].name == "tube" and d.regions[0].inner_radius == 0.029
    assert model.CaseModel.from_dict({}).regions == []


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_set_fields_dict_annulus_and_several_values(monkeypatch, comp, tmp_path):
    model, cw, _ = _fs(monkeypatch, comp)
    (tmp_path / "system").mkdir()
    w = cw.CaseWriter(model.CaseModel(), tmp_path)
    r = model.PatchRegion("flame-tube", shape="cylinder", p1=[0.005, 0, 0], p2=[0.11, 0, 0],
                          radius=0.066, inner_radius=0.029)
    import dataclasses
    path = w.write_set_fields_dict([dict(dataclasses.asdict(r), values={"T": 2000.0, "U": [1, 0, 0]})])
    s = path.read_text()
    assert "// region flame-tube" in s and "cylinderToCell" in s
    assert "p1 (0.005 0 0);" in s and "p2 (0.11 0 0);" in s       # v2106 anahtarları (point1 değil)
    assert "innerRadius 0.029;" in s and "radius 0.066;" in s
    assert "volScalarFieldValue T 2000" in s and "volVectorFieldValue U (1 0 0)" in s
    box = w.write_set_fields_dict([{"field": "T", "value": 400, "shape": "box",
                                    "min": [0, 0, 0], "max": [1, 1, 1]}]).read_text()   # eski biçim
    assert "boxToCell" in box and "innerRadius" not in box


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_window_patch_remembers_values_and_saves_regions(monkeypatch, comp, tmp_path):
    from test_live_all_fields import _Settings
    model, _, pd = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    case = tmp_path / "case"
    (case / "0").mkdir(parents=True)
    (case / "0" / "U").write_text("u0")
    (case / "0" / "Zmean").write_bytes(_scalar_field(3))
    win = mw.MainWindow(_Settings(), None)
    win._session_timer.stop()
    monkeypatch.setattr(win, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(win, "_save_session", lambda *a, **kw: None)
    win.open_case(case)
    monkeypatch.setattr(win, "require_mesh", lambda *a: True)
    monkeypatch.setattr(win, "require_foam", lambda *a: True)
    jobs = []
    monkeypatch.setattr(win.runner, "submit", lambda job: jobs.append(job))
    seen = []

    def first(dlg):
        reg = pd.RegionDialog(dlg.regions, None, dlg)
        reg.name.setText("flame-tube"); pd.set_combo(reg.shape, "cylinder")
        reg.c_from.setValue(0.005); reg.c_to.setValue(0.11)
        reg.c_rad.setValue(0.066); reg.c_inner.setValue(0.0295)
        reg._create()
        monkeypatch.setattr(pd.RegionDialog, "exec", lambda self: (setattr(self, "regions", reg.regions), 1)[1])
        dlg._edit_regions()
        dlg.var.setCurrentRow(1); dlg.val.setText("0.25"); dlg.val.textEdited.emit("0.25")
        dlg._patch()
        return 0

    def second(dlg):
        seen.append((dict(dlg.values), [r.name for r in dlg.selected_regions()]))
        return 0

    calls = iter([first, second])
    monkeypatch.setattr(pd.PatchDialog, "exec", lambda self: next(calls)(self))
    monkeypatch.setattr(type(win.model.models), "fgm_on", property(lambda s: True))
    from foamstudio.core import casewriter as cw
    monkeypatch.setattr(cw.CaseWriter, "require_table", lambda s: _grid_table())
    win.dlg_patch()
    assert [r.name for r in win.model.regions] == ["flame-tube"] and win.dirty
    assert len(jobs) == 1 and "setFields" in str(getattr(jobs[0], "app", jobs[0].__dict__))
    s = (case / "system" / "setFieldsDict.patchZone").read_text()          # hücreler işaretlenir
    assert "innerRadius 0.0295;" in s and "patchZoneMarker -12345" in s
    _mark(case / "0" / "patchZoneMarker", [1])
    msgs = []
    monkeypatch.setattr(win.console, "error", lambda m, *a: msgs.append(m))
    jobs[0].on_done(0)
    assert msgs == []
    import numpy as np
    from foamstudio.core import patchzone as pz
    assert np.allclose(pz.read_internal(case / "0" / "Zmean"), [0, 0.25, 0])  # büyük değer kazanır
    assert not (case / "0" / "patchZoneMarker").exists()
    win.dlg_patch()                                               # yeniden açınca değer ve seçim duruyor
    assert seen == [({"Zmean": 0.25}, ["flame-tube"])]
    win.dirty = False


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_cylinder_axis_choice_and_reload(monkeypatch, comp):
    model, _, pd = _fs(monkeypatch, comp)
    dlg = pd.RegionDialog([], (0, 1, 0, 1, 0, 1))
    dlg.name.setText("z-tube"); pd.set_combo(dlg.shape, "cylinder")
    dlg.c_axis.setCurrentIndex(dlg.c_axis.findData("z"))          # kullanıcı seçimi gibi (sinyal)
    assert dlg.c_range_lab.text().startswith("From Z")
    dlg.c_from.setValue(0.1); dlg.c_to.setValue(0.4); dlg.c_centre.setValue((0.2, 0.3)); dlg.c_rad.setValue(0.05)
    dlg._create()
    r = dlg.regions[0]
    assert r.p1 == [0.2, 0.3, 0.1] and r.p2 == [0.2, 0.3, 0.4]
    tilted = model.PatchRegion("tilted", shape="cylinder", p1=[0, 0, 0], p2=[1, 1, 0], radius=0.1)
    dlg2 = pd.RegionDialog([r, tilted], None)
    dlg2.list.setCurrentRow(0)
    assert dlg2.c_axis.currentData() == "z" and dlg2.c_centre.value() == [0.2, 0.3]
    dlg2.list.setCurrentRow(1)
    assert dlg2.c_axis.currentData() == "custom" and dlg2.p2.value() == [1, 1, 0]


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_decomposed_case_patches_processor_folders(monkeypatch, comp, tmp_path):
    """Koşmuş paralel vakada sonraki Calculate processor klasörlerinden devam eder: yama oraya gitmeli."""
    from pathlib import Path
    from types import SimpleNamespace
    from test_live_all_fields import _Settings
    model, _, pd = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    case = tmp_path / "case"
    (case / "0").mkdir(parents=True)
    (case / "0" / "U").write_text("u0")
    for i in range(4):
        (case / f"processor{i}" / "0.004").mkdir(parents=True)
        (case / f"processor{i}" / "0.004" / "Zvar").write_bytes(_scalar_field(3))
        (case / f"processor{i}" / "constant").mkdir()
    win = mw.MainWindow(_Settings(), None)
    win._session_timer.stop()
    monkeypatch.setattr(win, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(win, "_save_session", lambda *a, **kw: None)
    win.open_case(case)
    (case / "system").mkdir(exist_ok=True)
    (case / "system" / "controlDict").write_text("startFrom       startTime;\nstartTime       0.004;\n")
    monkeypatch.setattr(win, "require_mesh", lambda *a: True)
    monkeypatch.setattr(win, "require_foam", lambda *a: True)
    inst = SimpleNamespace(exe=lambda a: Path("C:/of/bin") / f"{a}.exe", mpi_bin=Path("C:/of/mpi/bin"),
                           environment=lambda: {}, version="v2106", windows_binaries=True,
                           has_lib=lambda n: False, has_app=lambda n: True, wm_options="x")
    monkeypatch.setattr(win, "inst", inst)
    jobs = []
    monkeypatch.setattr(win.runner, "submit", lambda job: jobs.append(job))
    win.model.regions = [model.PatchRegion("tube", shape="cylinder", p2=[0.1, 0, 0], radius=0.05)]

    def go(dlg):
        dlg.reg.item(0).setSelected(True)
        dlg.var.setCurrentRow(0); dlg.val.setText("0"); dlg.val.textEdited.emit("0")
        dlg._patch()
        return 0

    monkeypatch.setattr(pd.PatchDialog, "exec", go)
    win.dlg_patch()
    job = jobs[0]
    assert job.program.endswith("mpiexec.exe") and "-parallel" in job.args and job.args[:2] == ["-n", "4"]
    assert job.args[job.args.index("-dict") + 1].endswith("setFieldsDict.patchZone")   # mutlak yol
    cd = case / "system" / "controlDict"
    assert "startFrom       startTime;\nstartTime       0.004;" in cd.read_text()   # sonraki Calculate'in zamanı
    job.on_done(0)
    assert "startFrom       startTime;" in cd.read_text()          # sonra geri alınır
    win.dirty = False


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_decomposed_patch_uses_restart_checkpoint_not_newest(monkeypatch, comp, tmp_path):
    """Sprey: enjeksiyon geçmişi olmayan son zamandan Calculate devam etmez; yama devam edilen zamana gider."""
    from test_live_all_fields import _Settings
    model, cw, pd = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    case = tmp_path / "case"
    (case / "0").mkdir(parents=True)
    (case / "0" / "U").write_text("u0")
    for i in range(2):
        for t in ("0.02", "0.02715"):
            (case / f"processor{i}" / t).mkdir(parents=True)
    win = mw.MainWindow(_Settings(), None)
    win._session_timer.stop()
    monkeypatch.setattr(win, "_save_session", lambda *a, **kw: None)
    win.open_case(case)
    monkeypatch.setattr(cw.CaseWriter, "parallel_restart_time", lambda s, cores: "0.02")
    dirs, latest = win._patch_time_dirs()
    assert latest == "0.02" and [d.name for d in dirs] == ["0.02", "0.02"]
    monkeypatch.setattr(cw.CaseWriter, "parallel_restart_time",
                        lambda s, cores: (_ for _ in ()).throw(ValueError("no checkpoint")))
    assert win._patch_time_dirs()[1] == "0.02715"                  # denetim yapılamazsa en yeni zaman
    win.dirty = False


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_patch_while_paused_stops_solver_patches_and_resumes_rest(monkeypatch, comp, tmp_path):
    """Duraklatılmış koşu: Patch çözücüye kontrol noktası yazdırıp kapatır, yamayı uygular; Resume kalan
    iterasyonları yamalı alandan koşar (önceden "A job is running" uyarısı veriyordu)."""
    from test_live_all_fields import _Settings
    model, cw, pd = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    case = tmp_path / "case"
    (case / "0").mkdir(parents=True)
    (case / "0" / "U").write_text("u0")
    win = mw.MainWindow(_Settings(), None)
    win._session_timer.stop()
    monkeypatch.setattr(win, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(win, "_save_session", lambda *a, **kw: None)
    win.open_case(case)
    (case / "system").mkdir(exist_ok=True)
    (case / "system" / "controlDict").write_text(
        "startFrom       latestTime;\nstartTime       0;\nendTime         0.05;\ndeltaT          1e-05;\n")
    monkeypatch.setattr(win, "require_mesh", lambda *a: True)
    monkeypatch.setattr(win, "require_foam", lambda *a: True)
    monkeypatch.setattr(cw.CaseWriter, "steady", property(lambda s: True))
    busy = {"v": True}
    monkeypatch.setattr(type(win.runner), "busy", property(lambda s: busy["v"]))
    jobs = []
    monkeypatch.setattr(win.runner, "submit", lambda job: jobs.append(job))
    win.model.regions = [model.PatchRegion("tube", shape="cylinder", p2=[0.1, 0, 0], radius=0.05)]
    win.solver_running = True
    win._labels, win._rows, win._pending_rec = [], 0, None        # _start_solver'ın koşu durumu
    win._pause_file = case / "oscar-pause-abc"
    win._pause_file.touch()
    win._pause_state = "requested"
    win._on_runner_line("OSCAR_PAUSED oscar-pause-abc 0.02715")    # dosya ile duraklatma işareti
    win._pause_state = "paused"
    assert win._paused_time == "0.02715"

    def go(dlg):
        dlg.reg.item(0).setSelected(True)
        dlg.var.setCurrentRow(0); dlg.val.setText("101325"); dlg.val.textEdited.emit("101325")
        dlg._patch()
        return 0

    monkeypatch.setattr(pd.PatchDialog, "exec", go)
    win.dlg_patch()
    assert jobs == [] and (case / "oscar-pause-abc-stop").exists()  # önce çözücü yazıp çıkar
    assert win._pause_state == "patching" and win._patch_resume == {"end": 0.05, "dt": 1e-05}
    # çözücü kontrol noktasını yazdı ve çıktı
    (case / "0.02715").mkdir()
    (case / "0.02715" / "U").write_text("u")
    (case / "0.02715" / "p").write_bytes(_scalar_field(3))
    busy["v"] = False
    win._solver_done(0, "simpleSprayFGMFOAM")
    assert not (case / "oscar-pause-abc-stop").exists()
    win._run_after_solver_exit()
    assert len(jobs) == 1 and jobs[0].app == "setFields"
    assert "cylinderToCell" in (case / "system" / "setFieldsDict.patchZone").read_text()
    jobs[0].on_done(0)
    win._busy_changed(False)
    assert win.rb_calc.text() == "Resume"
    seen = []
    monkeypatch.setattr(win, "calculate", lambda: seen.append(win.model.run.iterations))
    old = win.model.run.iterations
    win._resume_after_patch()
    assert seen == [2285]                                         # (0.05 - 0.02715) / 1e-5 kalan iterasyon
    assert win.model.run.iterations == old and win._patch_resume is None
    win._busy_changed(False)
    assert win.rb_calc.text() == "Calculate"
    win.dirty = False


# ---------------------------------------------------------------- otomatik yama (fgmIgnition, cellZone)
def _scalar_field(n, binary=False):
    head = ("FoamFile\n{\n    version 2.0;\n    format " + ("binary" if binary else "ascii") +
            ";\n    class volScalarField;\n    object Zvar;\n}\n\ndimensions [0 0 0 0 0 0 0];\n\n")
    if binary:
        import numpy as np
        return (head + f"internalField nonuniform List<scalar> {n}(").encode() + \
            np.zeros(n).astype("<f8").tobytes() + b")\n;\nboundaryField\n{\n}\n"
    return (head + f"internalField nonuniform List<scalar> \n{n}\n(\n" + "0\n" * n +
            ")\n;\n\nboundaryField\n{\n}\n").encode()


def _mark(path, cells, binary=False):
    import numpy as np
    from foamstudio.core import patchzone as pz
    data = path.read_bytes()
    n = len(pz.read_internal(path))
    v = np.zeros(n); v[list(cells)] = pz.MARK
    if binary:
        i = data.index(b"(") + 1
        path.write_bytes(data[:i] + v.astype("<f8").tobytes() + data[i + 8 * n:])
    else:
        head, rest = data.split(b"(\n", 1)
        path.write_bytes(head + b"(\n" + b"".join(f"{x:g}\n".encode() for x in v) + rest[rest.index(b")"):])


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
@pytest.mark.parametrize("binary", [False, True])
def test_patchzone_marker_and_zone_files(monkeypatch, comp, tmp_path, binary):
    _fs(monkeypatch, comp)
    from foamstudio.core import patchzone as pz
    t = tmp_path / "0.004"; t.mkdir()
    (t / "Zvar").write_bytes(_scalar_field(6, binary))
    m = pz.make_marker(t)
    assert b"object patchZoneMarker;" in m.read_bytes()[:400]
    _mark(m, [1, 4], binary)
    assert list(pz.marked_cells(t)) == [1, 4]
    pm = tmp_path / "constant" / "polyMesh"; pm.mkdir(parents=True)
    pz.write_cell_zone(pm, "other", [0])
    pz.write_cell_zone(pm, "patch_ignition", [1, 4])
    pz.write_cell_zone(pm, "patch_ignition", [2])                  # yeniden: değiştirilir, diğer bölge kalır
    txt = (pm / "cellZones").read_text()
    assert txt.count("type cellZone;") == 2 and "\n2\n(" in txt and "List<label> 1\n(\n2\n)" in txt
    (pm / "cellProcAddressing").write_text("FoamFile\n{\n    format ascii;\n}\n\n3\n(\n10\n11\n12\n)\n")
    assert list(pz.proc_addressing(pm)) == [10, 11, 12]


def _grid_table():
    """Gerçek FGMTable (vektörel arama için): C_u = 0; C_b = 0 (Z <= 0.02), 0.2 (Z >= 0.021);
    T = 300 + 2000 c, h = -1e5 c (eta = 0)."""
    import numpy as np
    from foamstudio.core.fgmtable import FGMTable
    t = FGMTable.__new__(FGMTable)
    t.axes = [np.array([0.0, 0.02, 0.021, 1.0]), np.array([0.0]), np.array([0.0, 1.0]), np.array([0.0])]
    t.names = ["C_u", "C_b", "T_K", "h_J_kg"]
    t._idx = {n: i for i, n in enumerate(t.names)}
    t.meta = {}
    v = np.zeros((4, 1, 2, 1, 4))
    for i, z in enumerate(t.axes[0]):
        for k, c in enumerate(t.axes[2]):
            v[i, 0, k, 0] = [0.0, 0.2 if z > 0.02 else 0.0, 300 + 2000 * c, -1e5 * c]
    t.values = v
    return t


class _Table:
    """FGM tablosu yerine: C_u = 0, C_b = 0.2, T = 300 + 2000 c, h = -1e5 c."""
    def segregation(self, z, zv):
        return 0.0

    def progress_bounds(self, z, zv=0.0):
        return (0.0, 0.2) if z > 0.02 else (0.0, 0.0)

    def physical_progress(self, z, zv, c):
        return 0.2 * c

    def col(self, n):
        return {"T_K": 0, "h_J_kg": 1}[n]

    def at(self, z, g, c, eta):
        return [300 + 2000 * c, -1e5 * c]


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_patch_updates_temperature_and_ignition_zone_dict(monkeypatch, comp, tmp_path):
    model, cw, _ = _fs(monkeypatch, comp)
    (tmp_path / "system").mkdir()
    monkeypatch.setattr(cw.CaseWriter, "fgm", property(lambda s: True))
    monkeypatch.setattr(cw.CaseWriter, "require_table", lambda s: _Table())
    w = cw.CaseWriter(model.CaseModel(), tmp_path)
    s = w.write_set_fields_dict([{"shape": "sphere", "centre": [0, 0, 0], "radius": 1,
                                  "values": {"C": 1.0, "Zmean": 0.06}}]).read_text()
    assert "volScalarFieldValue C 0.2" in s and "volScalarFieldValue T 2300" in s and "ha -100000" in s
    m = w.m.models.ignition
    m.enabled, m.shape, m.zone = True, "cellZone", "patch_ignition"
    assert w.ignition_properties()["region"] == {"type": "cellZone", "name": "patch_ignition"}


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_window_apply_automatically_builds_zone_and_ignition(monkeypatch, comp, tmp_path):
    from pathlib import Path
    from types import SimpleNamespace
    from test_live_all_fields import _Settings
    model, cw, pd = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    case = tmp_path / "case"
    (case / "0").mkdir(parents=True)
    (case / "constant" / "polyMesh").mkdir(parents=True)
    for i in range(2):
        t = case / f"processor{i}" / "0.004"; t.mkdir(parents=True)
        (t / "Zvar").write_bytes(_scalar_field(3))
        pm = case / f"processor{i}" / "constant" / "polyMesh"; pm.mkdir(parents=True)
        (pm / "cellProcAddressing").write_text("FoamFile\n{\n}\n3\n(\n" + "".join(f"{3 * i + k}\n" for k in range(3))
                                               + ")\n")
    win = mw.MainWindow(_Settings(), None)
    win._session_timer.stop()
    monkeypatch.setattr(win, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(win, "_save_session", lambda *a, **kw: None)
    win.open_case(case)
    (case / "system").mkdir(exist_ok=True)
    (case / "system" / "controlDict").write_text("startFrom       startTime;\nstartTime       0.004;\n")
    inst = SimpleNamespace(exe=lambda a: Path("C:/of/bin") / f"{a}.exe", mpi_bin=Path("C:/of/mpi/bin"),
                           environment=lambda: {}, version="v2106", windows_binaries=True,
                           has_lib=lambda n: False, has_app=lambda n: True, wm_options="x")
    monkeypatch.setattr(win, "inst", inst)
    monkeypatch.setattr(cw.CaseWriter, "solver", property(lambda s: "simpleSprayFGMFOAM"))
    monkeypatch.setattr(cw.CaseWriter, "fgm", property(lambda s: True))
    monkeypatch.setattr(cw.CaseWriter, "spray", property(lambda s: True))
    monkeypatch.setattr(cw.CaseWriter, "steady", property(lambda s: True))
    monkeypatch.setattr(cw.CaseWriter, "require_table", lambda s: _Table())
    win.model.models.dpm.particle_time_step = 1e-5
    jobs = []
    monkeypatch.setattr(win.runner, "submit", lambda job: jobs.append(job))
    regs = [model.PatchRegion("tube", shape="cylinder", p2=[0.1, 0, 0], radius=0.05, inner_radius=0.02)]
    win.model.regions = regs
    lean = {"values": {"C": 1.0, "Zmean": 0.01}, "regions": regs, "iterations": 50}
    win._start_auto_patch(lean)
    assert jobs == [] and not win.model.models.ignition.enabled           # yanmaz karışım: reddedilir
    win._start_auto_patch(dict(lean, values={"C": 1.0, "Zmean": 0.06}))
    job = jobs[0]
    assert "setFieldsDict.patchZone" in " ".join(job.args) and "-parallel" in job.args
    sf = (case / "system" / "setFieldsDict.patchZone").read_text()
    assert "patchZoneMarker -12345" in sf and "innerRadius 0.02;" in sf
    _mark(case / "processor0" / "0.004" / "patchZoneMarker", [2])
    _mark(case / "processor1" / "0.004" / "patchZoneMarker", [0, 1])
    job.on_done(0)
    assert not list(case.glob("processor*/0.004/patchZoneMarker"))       # işaret alanı silinir
    assert "List<label> 3\n(\n2\n3\n4\n)" in (case / "constant" / "polyMesh" / "cellZones").read_text()
    assert "List<label> 2\n(\n0\n1\n)" in (case / "processor1" / "constant" / "polyMesh" / "cellZones").read_text()
    ig = win.model.models.ignition
    assert ig.enabled and ig.shape == "cellZone" and ig.zone == "patch_ignition" and ig.regions == ["tube"]
    assert ig.start_time == 0.004 and ig.duration == pytest.approx(50 * 1e-5)
    assert ig.mixture_fraction == 0.06 and ig.progress == 1.0 and ig.energy_mode == "adiabatic"
    assert "startFrom       startTime;" in (case / "system" / "controlDict").read_text()
    assert "On: tube" in win._auto_patch_status()
    win._clear_run_state()                                                  # Initialize/Reset: kapanır
    assert not ig.enabled
    win.dirty = False


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_patch_checkbox_keeps_patching_and_ignition_not_a_field_change(monkeypatch, comp, tmp_path):
    model, cw, pd = _fs(monkeypatch, comp)
    dlg = pd.PatchDialog(FIELDS, [model.PatchRegion("tube", shape="cylinder")], values={"C": 1.0},
                         selected=["tube"], time_step=1e-5, iterations=500)
    sent = []
    dlg.patch.connect(sent.append)
    dlg.auto_chk.setChecked(True)
    dlg._patch()
    assert sent == []                                             # Zmean yok: sürekli yama için gerekli
    dlg.values["Zmean"] = 0.06
    dlg._patch()
    assert sent[0]["auto"] == 500 and dlg.auto_time.text() == "= 0.005 s"
    dlg.auto_chk.setChecked(False); dlg._patch()
    assert sent[1]["auto"] is None
    w = cw.CaseWriter(model.CaseModel(), tmp_path)
    before = w.restart_field_signature()
    w.m.models.ignition.enabled, w.m.models.ignition.shape = True, "cellZone"
    assert w.restart_field_signature() == before                  # Calculate "Reconstruct Case" istemez


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_reset_and_initialize_while_paused_stop_solver_and_discard(monkeypatch, comp, tmp_path):
    """Interrupt ile duraklatılmış koşuda Reset "A calculation is running" diyordu, Initialize sessizce hiçbir şey
    yapmıyordu. Şimdi tek onayla duraklatılmış çözücü kapatılır, sonuçlar silinir."""
    from PySide6.QtWidgets import QMessageBox
    from test_live_all_fields import _Settings
    model, cw, pd = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: (asked.append(a[1]), QMessageBox.Yes)[1]))
    case = tmp_path / "case"
    (case / "0").mkdir(parents=True)
    (case / "0" / "U").write_text("u0")
    win = mw.MainWindow(_Settings(), None)
    win._session_timer.stop()
    monkeypatch.setattr(win, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(win, "_save_session", lambda *a, **kw: None)
    win.open_case(case)
    busy = {"v": True}
    monkeypatch.setattr(type(win.runner), "busy", property(lambda s: busy["v"]))

    def pause():
        busy["v"] = True
        win.solver_running = True
        win._labels, win._rows, win._pending_rec = [], 0, None
        win._pause_file = case / "oscar-pause-abc"
        win._pause_file.touch()
        win._pause_state = "paused"
        win.model.iteration_count = 911
        (case / "0.09119").mkdir(exist_ok=True)
        (case / "0.09119" / "U").write_text("u")

    pause()
    win.pages["initialization"].reset()
    assert asked == ["Reset"] and (case / "oscar-pause-abc-stop").exists() and win._pause_state == "patching"
    assert (case / "0.09119").exists()                            # çözücü çıkmadan bir şey silinmez
    busy["v"] = False
    win._solver_done(1, "simpleSprayFGMFOAM")                     # kontrol noktası hatası: yine de sıfırlanır
    win._run_after_solver_exit()
    assert asked == ["Reset"]                                     # ikinci kez sorulmaz
    assert not (case / "0.09119").exists() and win.model.iteration_count == 0
    win._busy_changed(False)
    assert win.rb_calc.text() == "Calculate" and win._patch_resume is None

    pause()
    calls = []
    monkeypatch.setattr(win, "require_mesh", lambda *a: (calls.append("init"), False)[1])
    win.initialize()
    assert asked[-1] == "Initialize" and win._pause_state == "patching" and calls == []
    busy["v"] = False
    win._solver_done(0, "simpleSprayFGMFOAM")
    win._run_after_solver_exit()
    assert calls == ["init"]                                      # çözücü çıktıktan sonra Initialize sürer
    win.dirty = False


def _field(values, binary=False, name="C"):
    import numpy as np
    n = len(values)
    head = ("FoamFile\n{\n    version 2.0;\n    format " + ("binary" if binary else "ascii") +
            f";\n    class volScalarField;\n    object {name};\n}}\n\ndimensions [0 0 0 0 0 0 0];\n\n")
    tail = b"\n;\n\nboundaryField\n{\n    wall\n    {\n        type zeroGradient;\n    }\n}\n"
    if binary:
        return (head + f"internalField nonuniform List<scalar> {n}(").encode() + \
            np.asarray(values, "<f8").tobytes() + b")" + tail
    return (head + f"internalField nonuniform List<scalar> \n{n}\n(\n" +
            "".join(f"{v:g}\n" for v in values) + ")").encode() + tail


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
@pytest.mark.parametrize("binary", [False, True])
def test_patch_larger_value_wins_fgm_state(monkeypatch, comp, tmp_path, binary):
    """Altın kural: hücre değeri büyükse korunur, küçükse patch değeri atanır; C normalize ilerlemeyle
    karşılaştırılır; değişen hücrelerin ha ve T'si tablodan."""
    import numpy as np
    model, cw, _ = _fs(monkeypatch, comp)
    from foamstudio.core import patchzone as pz
    monkeypatch.setattr(cw.CaseWriter, "fgm", property(lambda s: True))
    monkeypatch.setattr(cw.CaseWriter, "require_table", lambda s: _grid_table())
    t = tmp_path / "0.01"
    t.mkdir()
    Z = [0.0, 0.05, 0.05, 0.3, 0.0]
    C = [0.0, 0.2, 0.02, 0.0, 0.0]
    for name, v in (("Zmean", Z), ("C", C), ("Zvar", [0.0] * 5), ("ha", [7.0] * 5), ("T", [300.0] * 5),
                    ("k", [1.0, 5.0, 0.1, 0.1, 0.1])):
        (t / name).write_bytes(_field(v, binary, name))
    (t / "p").write_bytes(b"FoamFile\n{\n    format ascii;\n}\ninternalField   uniform 0;\nboundaryField\n{\n}\n")
    w = cw.CaseWriter(model.CaseModel(), tmp_path)
    n = w.apply_patch_max(t, [0, 1, 2, 3], 5, {"C": 0.5, "Zmean": 0.06, "k": 2.0})
    r = lambda f: pz.read_field(t / f, 5)                                    # noqa: E731
    assert np.allclose(r("Zmean"), [0.06, 0.06, 0.06, 0.3, 0.0])
    assert np.allclose(r("C"), [0.1, 0.2, 0.1, 0.1, 0.0])             # hücre 1: c = 1 > 0.5, korunur
    assert np.allclose(r("T"), [1300, 2300, 1300, 1300, 300]) and np.allclose(r("ha")[[0, 2, 3, 4]], [-5e4, -5e4, -5e4, 7])
    assert np.allclose(r("k"), [2.0, 5.0, 2.0, 2.0, 0.1])             # k = 5 korunur
    assert n == 4
    assert b"zeroGradient" in (t / "C").read_bytes() and (b"format binary" in (t / "C").read_bytes()) == binary
    assert w.apply_patch_max(t, [0, 1, 2, 3], 5, {"C": 0.5, "Zmean": 0.06, "k": 2.0}) == 0   # ikinci kez: değişmez


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_table_at_matches_scalar_lookup(monkeypatch, comp):
    import numpy as np
    _fs(monkeypatch, comp)
    from foamstudio.core import patchzone as pz
    t = _grid_table()
    z = np.array([0.0, 0.01, 0.0205, 0.5, 2.0])
    c = np.array([0.0, 0.3, 0.7, 1.0, 0.5])
    got = pz.table_at(t, z, 0.0, c, 0.0, [0, 1, 2, 3])
    want = np.array([t.at(a, 0.0, b, 0.0) for a, b in zip(z, c)])
    assert np.allclose(got, want)


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_decomposed_patch_and_keep_patching_one_run_root_copy_kept(monkeypatch, comp, tmp_path):
    """Ekran görüntüsündeki durum: patch işlemci klasörlerine yazılıyor, Calculate ise kökten yeniden
    ayrıştırıyordu (patch kayboluyordu) ve otomatik patch işaret dosyası kilitlenince açılmıyordu."""
    import numpy as np
    from pathlib import Path
    from types import SimpleNamespace
    from test_live_all_fields import _Settings
    model, cw, pd = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    from foamstudio.core import patchzone as pz
    case = tmp_path / "case"
    (case / "constant" / "polyMesh").mkdir(parents=True)
    (case / "0").mkdir()
    root = case / "0.01"
    root.mkdir()
    for name in ("Zmean", "C", "Zvar", "T", "ha"):
        (root / name).write_bytes(_field([0.0] * 6, False, name))
    (root / "U").write_text("u")
    for i in range(2):
        d = case / f"processor{i}" / "0.01"; d.mkdir(parents=True)
        for name in ("Zmean", "C", "Zvar", "T", "ha"):
            (d / name).write_bytes(_field([0.0] * 3, True, name))
        pm = case / f"processor{i}" / "constant" / "polyMesh"; pm.mkdir(parents=True)
        (pm / "cellProcAddressing").write_text("FoamFile\n{\n}\n3\n(\n" + "".join(f"{3 * i + k}\n" for k in range(3))
                                               + ")\n")
    win = mw.MainWindow(_Settings(), None)
    win._session_timer.stop()
    monkeypatch.setattr(win, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(win, "_save_session", lambda *a, **kw: None)
    win.open_case(case)
    (case / "system").mkdir(exist_ok=True)
    (case / "system" / "controlDict").write_text("startFrom       latestTime;\nstartTime       0;\n")
    inst = SimpleNamespace(exe=lambda a: Path("C:/of/bin") / f"{a}.exe", mpi_bin=Path("C:/of/mpi/bin"),
                           environment=lambda: {}, version="v2106", windows_binaries=True,
                           has_lib=lambda n: False, has_app=lambda n: True, wm_options="x")
    monkeypatch.setattr(win, "inst", inst)
    monkeypatch.setattr(win, "require_mesh", lambda *a: True)
    monkeypatch.setattr(win, "require_foam", lambda *a: True)
    for prop, val in (("solver", "simpleSprayFGMFOAM"), ("fgm", True), ("spray", True), ("steady", True)):
        monkeypatch.setattr(cw.CaseWriter, prop, property(lambda s, v=val: v))
    monkeypatch.setattr(cw.CaseWriter, "require_table", lambda s: _grid_table())
    monkeypatch.setattr(cw.CaseWriter, "parallel_restart_time", lambda s, cores: "0.01")
    monkeypatch.setattr(type(win.model.models), "fgm_on", property(lambda s: True))
    win.model.models.dpm.particle_time_step = 1e-5
    jobs = []
    monkeypatch.setattr(win.runner, "submit", lambda job: jobs.append(job))
    win.model.regions = [model.PatchRegion("region-1", shape="cylinder", p2=[0.1, 0, 0], radius=0.05)]
    win.bc_changed_since_run = False

    def go(dlg):
        dlg.reg.item(0).setSelected(True)
        dlg.values.update({"C": 1.0, "Zmean": 0.06})
        dlg.auto_chk.setChecked(True); dlg.auto_n.setValue(100)
        dlg._patch()
        return 0

    monkeypatch.setattr(pd.PatchDialog, "exec", go)
    win.dlg_patch()
    assert len(jobs) == 1                                         # tek setFields: yama + bölge aynı hücreler
    _mark(case / "processor0" / "0.01" / "patchZoneMarker", [2], binary=True)
    _mark(case / "processor1" / "0.01" / "patchZoneMarker", [0, 1], binary=True)
    real_unlink = Path.unlink
    locked = {"n": 2}

    def flaky_unlink(self, *a, **k):                              # Windows: dosya bir an kilitli (WinError 32)
        if self.name == pz.MARKER and locked["n"]:
            locked["n"] -= 1
            raise PermissionError(32, "The process cannot access the file")
        return real_unlink(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", flaky_unlink)
    monkeypatch.setattr(pz, "retry_io", lambda fn, *a, tries=25, wait=0.0: _retry(fn, *a))
    jobs[0].on_done(0)
    assert not list(case.glob("processor*/0.01/patchZoneMarker"))
    assert np.allclose(pz.read_field(case / "processor1" / "0.01" / "C", 3), [0.2, 0.2, 0.0])
    assert np.allclose(pz.read_field(root / "C", 6), [0, 0, 0.2, 0.2, 0.2, 0])   # kök kopya da yamalı
    assert np.allclose(pz.read_field(root / "Zmean", 6), [0, 0, 0.06, 0.06, 0.06, 0])
    ig = win.model.models.ignition
    assert ig.enabled and ig.zone == "patch_ignition" and ig.start_time == 0.01
    assert ig.duration == pytest.approx(100 * 1e-5)
    assert "List<label> 3\n(\n2\n3\n4\n)" in (case / "constant" / "polyMesh" / "cellZones").read_text()
    assert not win.bc_changed_since_run                           # Calculate kökten yeniden ayrıştırmaz
    win.dirty = False


def _retry(fn, *args):
    for k in range(5):
        try:
            return fn(*args)
        except PermissionError:
            if k == 4:
                raise


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_signature_changes_names_the_setting(monkeypatch, comp):
    _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    a = {"boundaries": [{"name": "inlet", "velocity": 1.0}, {"name": "wall", "t": 300}],
         "models": {"fgm": {"table": "a"}, "energy": True}}
    b = {"boundaries": [{"name": "inlet", "velocity": 2.0}, {"name": "wall", "t": 300}],
         "models": {"fgm": {"table": "b"}, "energy": True}}
    assert mw._signature_changes(a, b) == ["boundaries.inlet.velocity", "models.fgm.table"]
    assert mw._signature_changes(a, a) == []


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_calculate_offers_reconstruct_then_continues(monkeypatch, comp, tmp_path):
    """Sınır/model ayarı değişmiş ayrıştırılmış vaka: uyarıp durmak yerine reconstructPar -time t, sonra Calculate."""
    from PySide6.QtWidgets import QMessageBox
    from types import SimpleNamespace
    from pathlib import Path
    from test_live_all_fields import _Settings
    model, cw, pd = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    case = tmp_path / "case"
    (case / "0").mkdir(parents=True)
    (case / "0" / "U").write_text("u0")
    win = mw.MainWindow(_Settings(), None)
    win._session_timer.stop()
    monkeypatch.setattr(win, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(win, "_save_session", lambda *a, **kw: None)
    win.open_case(case)
    inst = SimpleNamespace(exe=lambda a: Path("C:/of/bin") / f"{a}.exe", mpi_bin=Path("C:/of/mpi/bin"),
                           environment=lambda: {}, version="v2106", windows_binaries=True, parallel_available=True,
                           has_lib=lambda n: False, has_app=lambda n: True, wm_options="x")
    monkeypatch.setattr(win, "inst", inst)
    monkeypatch.setattr(win, "require_mesh", lambda *a: True)
    monkeypatch.setattr(win, "require_foam", lambda *a: True)
    monkeypatch.setattr(win, "fgm_prepare_then", lambda *a: False)
    monkeypatch.setattr(cw.CaseWriter, "check", lambda s: [])
    monkeypatch.setattr(cw.CaseWriter, "parallel_restart_time", lambda s, cores: "0.011")
    win.model.run.cores = 4
    win._restart_field_baseline = {"boundaries": [{"name": "inlet", "velocity": 1.0}]}
    monkeypatch.setattr(cw.CaseWriter, "restart_field_signature",
                        lambda s: {"boundaries": [{"name": "inlet", "velocity": 2.0}]})
    jobs = []
    monkeypatch.setattr(win.runner, "submit", lambda job: jobs.append(job))
    win.calculate()
    assert len(jobs) == 1 and jobs[0].app == "reconstructPar" and jobs[0].args == ["-time", "0.011"]
    again = []
    monkeypatch.setattr(mw.QTimer, "singleShot", staticmethod(lambda ms, fn: again.append(fn)))
    (case / "0.011").mkdir()
    (case / "0.011" / "U").write_text("u")
    jobs[0].on_done(0)
    assert again == [win.calculate]
    win.dirty = False
