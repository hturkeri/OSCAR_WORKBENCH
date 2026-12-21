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
    win.dlg_patch()
    assert [r.name for r in win.model.regions] == ["flame-tube"] and win.dirty
    assert len(jobs) == 1 and "setFields" in str(getattr(jobs[0], "app", jobs[0].__dict__))
    s = (case / "system" / "setFieldsDict").read_text()
    assert "innerRadius 0.0295;" in s and "Zmean 0.25" in s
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
