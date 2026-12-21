"""Sprey koşusu bir autosave adımında biter: bulut enjeksiyon geçmişini yalnız orada yazar; aradaki bir
son zamandan devam edilemez ve sonraki Calculate eski kayda döner (her koşu aynı iterasyonları yineler)."""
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


def _writer(fs, tmp_path, monkeypatch, iterations, autosave):
    cls = fs.casewriter.CaseWriter
    monkeypatch.setattr(cls, "spray", property(lambda s: True))
    monkeypatch.setattr(cls, "unsteady_particles", property(lambda s: True))
    monkeypatch.setattr(cls, "steady", property(lambda s: True))
    model = fs.model.CaseModel()
    model.models.dpm.particle_time_step = 1e-5
    model.run.iterations, model.run.autosave_every = iterations, autosave
    t = tmp_path / "processor0" / "0.003" / "uniform"
    t.mkdir(parents=True)
    (t / "time").write_text("value 0.003;\nindex           300;\ndeltaT 1e-05;\n")
    w = cls(model, tmp_path)
    w.restart_time = "0.003"
    return w


@pytest.mark.parametrize("idx", [0, 1], ids=["oscar", "mihad_corrected"])
@pytest.mark.parametrize("iterations,autosave,write_interval,switch,end", [
    (50, 100, 350, None, 0.0035),     # 300 -> 350: istenen 50 iterasyon; son adım planlı yazım (350 % 350)
    (50, 50, 50, None, 0.0035),       # 350 zaten autosave adımı: değişiklik yok
    (100, 100, 100, None, 0.004),
    (250, 100, 100, 400, 0.0055),     # 400 ve 500 autosave; 400 geçilince writeInterval 550 olur (500 atlanır)
    (130, 100, 430, None, 0.0043),    # tek autosave (400) atlanır, son adım 430 yazılır
])
def test_spray_run_keeps_iterations_and_writes_last_step(tmp_path, monkeypatch, idx, iterations, autosave,
                                                         write_interval, switch, end):
    fs = _copies()[idx]
    w = _writer(fs, tmp_path, monkeypatch, iterations, autosave)
    body = w.control_dict()
    assert float(body["endTime"]) == pytest.approx(end)          # iterasyon sayısı değişmez
    assert int(float(body["writeInterval"])) == write_interval
    plan = w.spray_write_plan()
    assert (plan or {}).get("switch_after") == switch
    if plan:
        assert plan["final"] % plan["final"] == 0 and round(end / 1e-5) == plan["final"]


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_write_interval_switch_rewrites_controldict(comp, monkeypatch, tmp_path):
    from test_live_all_fields import _Settings, _fs
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from workbench.app import create_app
    create_app([])
    _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()
    (tmp_path / "system").mkdir()
    cd = tmp_path / "system" / "controlDict"
    cd.write_text("endTime         0.0055;\nwriteControl    timeStep;\nwriteInterval   100;\npurgeWrite 0;\n")
    w.case_dir = tmp_path
    w._set_write_interval(550)
    text = cd.read_text()
    assert "writeInterval   550;" in text and "endTime         0.0055;" in text and "purgeWrite 0;" in text
    w.deleteLater()
