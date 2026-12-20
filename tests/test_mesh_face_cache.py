"""polyMesher yüz listesi önbelleği: aynı STEP için --list/--tessellate yeniden çalışmaz (çift tık hızlanır)."""
from pathlib import Path
from types import SimpleNamespace

from workbench.engines import mesh_polymesher as mp


def _ctx(tmp_path):
    return SimpleNamespace(log=lambda *a, **k: None, cancel=None, cell=SimpleNamespace(settings={}),
                           inputs={}, upstream={})


def test_face_list_cached_until_step_changes(tmp_path, monkeypatch):
    be = tmp_path / "polyMesher.exe"
    be.write_text("x")
    step = tmp_path / "geometry.step"
    step.write_text("ISO-10303-21; ADVANCED_FACE('',x) A")
    calls = []

    def fake_run(cmd, cwd=None, log=None, cancel=None, capture=None, **kw):
        calls.append(cmd[1])
        if capture is not None:
            capture += ["BBOX 0 0 0 1 1 1", "FACE 1 Plane 1.0 0 0 0 inlet", "FACE 2 Plane 1.0 1 0 0 outlet"]
        return 0
    monkeypatch.setattr(mp, "run_process", fake_run)
    monkeypatch.setattr(mp, "upstream_output", lambda ctx, key: (None, None))
    eng = mp.PolyMesherEngine() if hasattr(mp, "PolyMesherEngine") else next(
        v for v in vars(mp).values() if isinstance(v, type) and hasattr(v, "_list_faces_uncached"))()
    ctx = _ctx(tmp_path)
    a = eng._list_faces(ctx, str(be), step)
    n1 = len(calls)
    b = eng._list_faces(ctx, str(be), step)
    assert n1 >= 1 and len(calls) == n1          # ikinci çağrı önbellekten
    assert a["faces"].keys() == b["faces"].keys() and b["faces"][1]["label"] == "inlet"
    step.write_text("ISO-10303-21; ADVANCED_FACE('',y) B")   # geometri değişti
    eng._list_faces(ctx, str(be), step)
    assert len(calls) > n1


def test_edit_prepare_fills_cache_so_edit_does_not_tessellate(tmp_path, monkeypatch):
    """Düzenle: uzun üçgenleme edit_prepare'de (işçi iş parçacığı) yapılır; ardından gerek kalmaz."""
    src = tmp_path / "src"
    src.mkdir()
    step_src = src / "geometry.step"
    step_src.write_text("ISO-10303-21; ADVANCED_FACE('',x) A")
    be = tmp_path / "polyMesher.exe"
    be.write_text("x")
    wd = tmp_path / "cell"
    calls = []

    def fake_run(cmd, cwd=None, log=None, cancel=None, capture=None, **kw):
        calls.append(cmd[1])
        if capture is not None:
            capture += ["BBOX 0 0 0 1 1 1", "FACE 1 Plane 1.0 0 0 0 inlet", "FACE 2 Plane 1.0 1 0 0 outlet"]
        return 0
    monkeypatch.setattr(mp, "run_process", fake_run)
    monkeypatch.setattr(mp, "upstream_output",
                        lambda ctx, key: (None, str(step_src)) if key == "step" else (None, None))
    eng = mp.PolyMesherEngine() if hasattr(mp, "PolyMesherEngine") else next(
        v for v in vars(mp).values() if isinstance(v, type) and hasattr(v, "_list_faces_uncached"))()
    monkeypatch.setattr(eng, "backend", lambda ctx: str(be))
    monkeypatch.setattr(eng, "_edit_state", lambda ctx, step: {})
    ctx = SimpleNamespace(log=lambda *a, **k: None, cancel=None, cell=SimpleNamespace(settings={}),
                          inputs={}, upstream={}, workdir=wd, params={})
    assert eng.edit_prepare_needed(ctx) is True
    eng.edit_prepare(ctx)
    assert calls and (wd / "geometry.step").is_file()
    assert eng.edit_prepare_needed(ctx) is False      # önbellek dolu: edit() hemen açar
