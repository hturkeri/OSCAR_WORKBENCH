"""Canlı görünümde sprey damlacıkları: vtkCloud dosyası -> konturların üzerinde noktalar."""
import os
import sys

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))
from test_live_all_fields import _Settings, _fs, _frame, app  # noqa: E402,F401


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_live_view_draws_newest_droplet_file(app, comp, monkeypatch, tmp_path):
    import pyvista as pv
    lf, _ = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    for n in ("warning", "information", "critical"):
        monkeypatch.setattr(mw.QMessageBox, n, staticmethod(lambda *a, **k: mw.QMessageBox.Ok))
    monkeypatch.setattr(mw.QMessageBox, "question", staticmethod(lambda *a, **k: mw.QMessageBox.No))
    case = tmp_path / "case"
    (case / "0").mkdir(parents=True)
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()
    monkeypatch.setattr(w, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(w, "_save_session", lambda *a, **kw: None)
    w.open_case(case)
    d = case / "postProcessing" / "liveDroplets"
    d.mkdir(parents=True)
    for i in range(5):
        pts = pv.PolyData(np.array([[0.1 * i, 0.05, 0.0], [0.2, 0.02, 0.0]]))
        pts.point_data["d"] = np.array([1e-5, 2e-5])
        pts.save(str(d / f"sprayCloud_{i:08d}.vtp"))
        os.utime(d / f"sprayCloud_{i:08d}.vtp", (1000 + i, 1000 + i))
    w.dialog_state["live"] = {"key": "*", "picked": False}
    w._livefield_arm = True
    w._livefield_frame(_frame(lf))
    g = w.graphics
    assert g.live_active and g._live_droplets.shape == (2, 3) and g._live_droplets[0, 0] == pytest.approx(0.4)
    assert g._live_drop_actors == len(g._live_offsets) >= 2           # her alan karosunda damlacıklar
    assert sorted(f.name for f in d.glob("*.vtp")) == [f"sprayCloud_{i:08d}.vtp" for i in (2, 3, 4)]
    w._livefield_frame(_frame(lf, t=2))                                 # güncelleme: aktörler yerinde kalır
    assert g._live_drop_actors >= 2
    w.model.live.droplets = False
    w._livefield_apply({"enabled": True, "interval": 100, "fields": list(w.model.live.fields),
                        "surfaces": list(w.model.live.surfaces), "show": True, "droplets": False,
                        "draw": {"key": "*"}})
    assert g._live_droplets is None and g._live_drop_actors == 0
    w._clear_run_state()
    assert not list(d.glob("*"))
    w.dirty = False


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_spray_case_writes_vtkcloud_live_object(comp, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from test_engines_common import ROOT, settings  # noqa: F401
    from workbench.engines.oscar_common import load_foamstudio
    fs = load_foamstudio(SimpleNamespace()) if comp == "oscar" else \
        load_foamstudio(settings(solver_dir=str(ROOT / "bilesenler" / "mihad_corrected")))
    cls = fs.casewriter.CaseWriter
    m = fs.model.CaseModel()
    m.live.surfaces = [{"name": "kesit", "type": "plane", "point": [0, 0, 0], "normal": [0, 0, 1]}]
    w = cls(m, tmp_path)
    w.live_lib = True
    monkeypatch.setattr(cls, "spray", property(lambda s: True))
    fo = w.live_function_object()
    assert fo["liveDroplets"]["type"] == "vtkCloud" and "oscarLive" in fo
    m.live.droplets = False
    assert "liveDroplets" not in w.live_function_object()
