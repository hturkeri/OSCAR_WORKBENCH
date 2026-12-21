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
@pytest.mark.parametrize("iterations,autosave,extra,end,missing", [
    (50, 100, 50, 0.004, False),     # 350 bir autosave adımı değil: 400'e uzar
    (50, 50, 0, 0.0035, False),      # 350 zaten autosave adımı
    (100, 100, 0, 0.004, False),
    (50, 1000, 0, 0.0035, True),     # koşudan uzun ekleme yapılmaz, uyarı verilir
])
def test_spray_run_ends_on_autosave(tmp_path, monkeypatch, idx, iterations, autosave, extra, end, missing):
    fs = _copies()[idx]
    w = _writer(fs, tmp_path, monkeypatch, iterations, autosave)
    assert w.spray_history_steps() == extra
    assert w.spray_history_missing() is missing
    assert float(w.control_dict()["endTime"]) == pytest.approx(end)
