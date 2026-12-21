"""Sprey enjeksiyonu: sabit debi (massTotal = debi x süre) ve her zaman adımında verilen sayıda parcel."""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from core_support import prj  # noqa: E402,F401
from test_engines_common import ROOT, settings  # noqa: E402


def _copies():
    from workbench.engines.oscar_common import load_foamstudio
    return [load_foamstudio(SimpleNamespace()),
            load_foamstudio(settings(solver_dir=str(ROOT / "bilesenler" / "mihad_corrected")))]


def _injection(fs, **kw):
    j = fs.model.Injection("injection-0", mass_flow=0.001, start_time=0.0, duration=1.0, parcels=100)
    for k, v in kw.items():
        setattr(j, k, v)
    return j


@pytest.mark.parametrize("idx", [0, 1], ids=["oscar", "mihad_corrected"])
def test_parcels_every_time_step_with_constant_flow(tmp_path, idx):
    fs = _copies()[idx]
    model = fs.model.CaseModel()
    model.models.dpm.particle_time_step = 1e-5
    w = fs.casewriter.CaseWriter(model, tmp_path)
    d = w.injection_dict(_injection(fs, parcels_mode="per_step"), transient=True)
    assert d["parcelsPerInjector"] == 100 * 100000          # 1 s / 1e-5 s adım x 100
    assert float(d["massTotal"]) == pytest.approx(0.001)   # 0.001 kg/s x 1 s
    # süre 0.5 s olsa da debi aynı: massTotal/duration = 0.001 kg/s
    d = w.injection_dict(_injection(fs, parcels_mode="per_step", duration=0.5), transient=True)
    assert float(d["massTotal"]) / float(d["duration"]) == pytest.approx(0.001)
    assert d["parcelsPerInjector"] == 100 * 50000


@pytest.mark.parametrize("idx", [0, 1], ids=["oscar", "mihad_corrected"])
def test_total_parcels_mode_unchanged(tmp_path, idx):
    fs = _copies()[idx]
    w = fs.casewriter.CaseWriter(fs.model.CaseModel(), tmp_path)
    d = w.injection_dict(_injection(fs), transient=True)
    assert d["parcelsPerInjector"] == 100 and float(d["massTotal"]) == pytest.approx(0.001)
    assert fs.model.Injection("x").parcels_mode == "total"


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_dialog_parcel_mode_roundtrip(comp, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from workbench.app import create_app
    create_app([])
    monkeypatch.syspath_prepend(str(ROOT / "bilesenler" / comp / "GUI"))
    for name in [m for m in sys.modules if m == "foamstudio" or m.startswith("foamstudio.")]:
        monkeypatch.delitem(sys.modules, name)
    from foamstudio.core.model import Injection
    from foamstudio.ui.dialogs.fgm_dialogs import InjectionDialog
    dlg = InjectionDialog(Injection("injection-0", material="C12H26"), ["C12H26"])
    assert dlg.np_label.text() == "Number of Parcels (whole injection)"     # eski vaka: toplam
    dlg.np_mode.setCurrentIndex(dlg.np_mode.findData("per_step"))
    assert dlg.np_label.text() == "Parcels per Time Step"
    dlg.np.setValue(20)
    j = dlg.result()
    assert j.parcels == 20
    j.parcels = 100
    assert j.parcels_mode == "per_step" and j.parcels == 100
    dlg.close()


@pytest.mark.parametrize("idx", [0, 1], ids=["oscar", "mihad_corrected"])
def test_new_cases_write_binary(tmp_path, idx):
    fs = _copies()[idx]
    model = fs.model.CaseModel()
    assert model.run.write_format == "binary"
    assert fs.casewriter.CaseWriter(model, tmp_path).control_dict()["writeFormat"] == "binary"
