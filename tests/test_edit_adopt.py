"""Bileşen arayüzünde kaydedilen sonucun benimsenmesi (ANSYS Workbench davranışı).

polyMesher: GUI'de üretilip kaydedilen geçerli ağ hücre çıktısı olur, hücre GÜNCEL, polyMesher yeniden çalışmaz;
geçersiz ağ / ağdan sonra değişen ayar / GUI açıkken değişen geometri -> 'güncelleme gerekiyor', otomatik üretim yok.
persistCAD: içerik değiştiyse kaydetmede otomatik üretim -> GÜNCEL; içerik aynıysa hiçbir şey yeniden üretilmez.

Gerçek ProjectController + gerçek QThread güncelleme yolu (offscreen); bileşen exe'leri / arayüzleri sahte betiklerdir.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import write_exe  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.core.settings import WorkbenchSettings  # noqa: E402
from workbench.engines import ALIASES, default_registry  # noqa: E402
from workbench.engines import mesh_polymesher as mp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PMGUI = ROOT / "bilesenler" / "polymesher" / "pmgui"
FT = repr(str(ROOT / "workbench" / "engines" / "foamtools.py"))

POLY = '''
import json, sys, pathlib, importlib.util, re
here = pathlib.Path(__file__).resolve().parent
a = sys.argv[1:]
(here / "calls.jsonl").open("a").write(json.dumps({"argv": a}) + "\\n")
spec = importlib.util.spec_from_file_location("ft", FT)
ft = importlib.util.module_from_spec(spec); spec.loader.exec_module(ft)
if a and a[0] in ("--list", "--tessellate"):
    print("BBOX 0 0 0 50 50 100\\nVOLUME 1 196350.0\\nFACE 1 plane 1963 0 0 0 Inlet\\nFACE 2 plane 1963 0 0 100 Outlet"
          "\\nFACE 3 cylinder 15700 0 0 50 Wall")
    sys.exit(0)
cfg = pathlib.Path(a[0]).read_text()
out = re.search(r"^output openfoam (\\S+)", cfg, re.M).group(1)
ft.write_minimal_polymesh(pathlib.Path(out), [("Inlet", "patch", 3), ("walls", "wall", 5)], 6200)
print("points 5000 faces 20000 (internal 18000) cells 6200"); print("RESULT: mesh valid, all quality limits met")
'''.replace("FT", FT)

# polymesher_gui.py yerine: senaryoya göre ağ üretir (GUI'nin _volume_done / _results_meta / _save_project'i gibi
# workflow kaydı yazar) ve proje dosyasını kaydeder.
GUI = '''
import json, os, sys, time, shutil, hashlib, pathlib, importlib.util
here = pathlib.Path(__file__).resolve().parent
sc = json.loads((here / "scenario.json").read_text())
(here / "gui_calls.jsonl").open("a").write(json.dumps({"argv": sys.argv[1:], "save_to": os.environ.get("DESIGNLOOP_SAVE_TO")}) + "\\n")
spec = importlib.util.spec_from_file_location("ft", FT)
ft = importlib.util.module_from_spec(spec); spec.loader.exec_module(ft)
def wait_for(name):
    t0 = time.time()
    while not (here / name).exists() and time.time() - t0 < 60:
        time.sleep(0.05)
def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()
def fingerprint(s):   # polymesher_gui.MainWindow._fingerprint("volume")
    keys = ["geometry", "unit", "zones", "periodics", "local", "sizing", "layers", "volume"]
    sub = {k: s[k] for k in keys}
    sub["volume"] = {k: v for k, v in s["volume"].items() if k not in ("threads", "tetThreads")}
    return json.dumps(sub, sort_keys=True)
proj = pathlib.Path(sys.argv[1])
st = json.loads(proj.read_text())
for k, d in (("periodics", []), ("local", []), ("zones", []), ("unit", "mm"), ("layers", {}), ("sizing", {}), ("volume", {})):
    st.setdefault(k, d)
st["volume"].setdefault("foamCase", "foamCase"); st["volume"].setdefault("fluentFile", "fluent.msh")
mode = sc["mode"]
if sc.get("wait_go"):
    wait_for("go")
if mode == "close":
    sys.exit(0)
wd = pathlib.Path(st["workdir"]); wd.mkdir(parents=True, exist_ok=True)
geo = wd / "geometry.step"
shutil.copyfile(st["geometry"], geo)
wf = st.pop("workflow", None) or {"status": ["todo"] * 7, "results": {}, "version": 1}
if sc.get("max_size"):
    st["sizing"]["maxSize"] = sc["max_size"]
foam = wd / st["volume"]["foamCase"]
if mode in ("valid", "stale", "fp_mismatch"):
    ft.write_minimal_polymesh(foam, [("Inlet", "patch", 3), ("walls", "wall", 9)], 4321)
    (foam / "polyMesher_kayit.json").write_text(json.dumps({"sema": "polyMesher.kayit/1", "girdi": {
        "geometri": "geometry.step", "sha256": sha(geo)}, "cfg": {"sha256": "abc"}, "sonuc": "tamam"}))
    f = foam / "constant" / "polyMesh" / "faces"
    s = os.stat(f)
    wf["results"]["volume"] = {"fingerprint": fingerprint(st), "size": s.st_size, "mtime": s.st_mtime}
    wf["status"] = ["done"] * 7
    wf["quality"] = "points 5000 faces 20000 (internal 18000) cells 4321\\nnon-orthogonality max 41.5 avg 9.0\\nskewness max 1.2"
    if mode == "stale":
        st["sizing"]["maxSize"] = float(st["sizing"].get("maxSize", 1)) + 1.0
        wf["status"][6] = "stale"
    elif mode == "fp_mismatch":
        st["sizing"]["maxSize"] = float(st["sizing"].get("maxSize", 1)) + 1.0
elif mode == "invalid":
    inv = wd / (st["volume"]["foamCase"] + "_invalid")
    ft.write_minimal_polymesh(inv, [("walls", "wall", 9)], 10)
    (inv / "polyMesher_kayit.json").write_text(json.dumps({"sonuc": "basarisiz:CHECK"}))
    wf["status"] = ["done"] * 6 + ["failed"]
data = dict(st)
data["workflow"] = wf
proj.write_text(json.dumps(data, indent=2))
if sc.get("remesh_after_save"):   # kaydettikten sonra yeniden ağ üretildi, Kaydet'e basılmadı
    time.sleep(1.5)
    ft.write_minimal_polymesh(foam, [("Inlet", "patch", 3), ("walls", "wall", 9)], 5555)
if sc.get("wait_close"):
    wait_for("close")
'''.replace("FT", FT)


@pytest.fixture(scope="module")
def app():
    return create_app([])


@pytest.fixture
def mesher(tmp_path):
    d = tmp_path / "polymesher"
    d.mkdir()
    os.symlink(PMGUI, d / "pmgui")
    write_exe(d / "polyMesher", POLY)
    (d / "polymesher_gui.py").write_text(GUI)
    return d


def mesh_runs(d: Path) -> int:
    p = d / "calls.jsonl"
    if not p.exists():
        return 0
    return sum(1 for l in p.read_text().splitlines() if json.loads(l)["argv"][0].endswith("mesh.cfg"))


def make_ctrl(tmp_path, monkeypatch, **engines):
    from workbench.ui.controller import ProjectController
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    reg = default_registry(fake=True)
    for eid, eng in engines.items():
        reg.register(eng, *ALIASES.get(eid, ()))
    st = WorkbenchSettings(mesher_dir=str(tmp_path / "polymesher"), mesher_python=sys.executable,
                           persistcad_dir=str(tmp_path / "persistCAD"))
    c = ProjectController(engines=reg, settings=st)
    logs: list[tuple[str, str]] = []
    c.logMessage.connect(lambda lvl, txt: logs.append((lvl, txt)))
    c.logs = logs
    return c


def pump(cond, timeout=30.0):
    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < timeout:
        QApplication.processEvents()
        time.sleep(0.02)
    for _ in range(3):
        QApplication.processEvents()
    return cond()


def edit_and_wait(c, uid, timeout=30.0):
    done = []
    c.editFinished.connect(lambda u: done.append(u))
    assert c.edit_cell(uid)
    assert pump(lambda: uid in done and not c.busy, timeout), c.logs[-10:]


def states(c):
    return {u: str(getattr(x.state, "value", x.state)) for u, x in c.project.cells.items()}


def fluid(c):
    s = c.add_system("fluid_flow", (40, 40))
    c.set_cell_settings(s.cells[0], {"pcad": "boru.pcad"})
    assert c.update_project()
    assert c.wait(60000)
    assert set(states(c).values()) == {"uptodate"}, states(c)
    return s


def scenario(mesher, **kw):
    (mesher / "scenario.json").write_text(json.dumps(kw))


def text(c):
    return "\n".join(t for _l, t in c.logs)


# ----------------------------------------------------------------------------------------------- polyMesher
@pytest.fixture
def pm_ctrl(app, tmp_path, monkeypatch, mesher):
    calls = []
    real = mp.run_process

    def counting(cmd, *a, **kw):
        calls.append([str(x) for x in cmd])
        return real(cmd, *a, **kw)
    monkeypatch.setattr(mp, "run_process", counting)
    c = make_ctrl(tmp_path, monkeypatch, polymesher=mp.PolyMesherEngine())
    c.run_calls = calls
    yield c
    c.stop()
    c.wait(10000)


def test_valid_gui_mesh_is_adopted(pm_ctrl, mesher):
    c = pm_ctrl
    fluid(c)
    p = c.project
    par = p.expose_parameter("A2", "maxSize", "maxSize", 3.0)
    dp1 = p.add_design_point(name="DP1")
    assert c.update_project() and c.wait(60000)
    runs0, rp0 = mesh_runs(mesher), len(c.run_calls)
    scenario(mesher, mode="valid", max_size=2.5)
    edit_and_wait(c, "A2")
    st = states(c)
    assert st["A2"] == "uptodate", text(c)
    assert st["A1"] == "uptodate" and st["A3"] in ("refresh", "update") and st["A4"] in ("refresh", "update")
    assert mesh_runs(mesher) == runs0                      # polyMesher yeniden çalıştırılmadı
    assert not any(cmd[-1].endswith("mesh.cfg") for cmd in c.run_calls[rp0:])
    o = p.cells["A2"].outputs
    assert o["source"] == "polymesher_gui" and o["cells"] == 4321 and o["edit_result_key"]
    assert o["foam_case"].endswith(os.path.join("gui", "foamCase"))
    assert o["metrics"]["non_orthogonality_max"] == 41.5
    assert "maxSize 2.5" in p.cells["A2"].settings["cfg_text"]
    assert p.parameters[par.id].value == 2.5               # GUI'de değişen değer parametreye yansıdı
    assert dp1.state == "update" and p.dp0().state == "update"
    msg = [t for _l, t in c.logs if "benimsendi" in t]
    assert msg and "4321 hücre, geçerli" in msg[0] and "A2 güncel" in msg[0] and "alt hücreler güncelleme bekliyor" in msg[0]
    assert not c.busy                                      # otomatik güncelleme başlatılmadı
    # Güncelle: A2 güncel olduğundan ağ yeniden üretilmez, alt hücreler çalışır
    assert c.update_project() and c.wait(60000)
    assert set(states(c).values()) == {"uptodate"} and mesh_runs(mesher) == runs0
    # aynı sonuç ikinci kez açılıp aynen kaydedilince hiçbir şey değişmez
    scenario(mesher, mode="save_same")
    edit_and_wait(c, "A2")
    assert set(states(c).values()) == {"uptodate"} and mesh_runs(mesher) == runs0, text(c)[-1500:]
    assert "zaten benimsenmiş" in text(c) or "değişiklik yok" in text(c)


def test_invalid_gui_mesh_marks_update_without_running(pm_ctrl, mesher):
    c = pm_ctrl
    fluid(c)
    runs0 = mesh_runs(mesher)
    scenario(mesher, mode="invalid", max_size=2.0)
    edit_and_wait(c, "A2")
    st = states(c)
    assert st["A2"] == "update" and st["A3"] == "refresh" and st["A1"] == "uptodate"
    assert not c.busy and mesh_runs(mesher) == runs0
    assert "GEÇERSİZ" in text(c) and "otomatik" in text(c)
    assert "gui" not in c.project.cells["A2"].outputs.get("foam_case", "")


@pytest.mark.parametrize("mode", ["stale", "fp_mismatch"])
def test_settings_changed_after_mesh(pm_ctrl, mesher, mode):
    c = pm_ctrl
    fluid(c)
    runs0 = mesh_runs(mesher)
    scenario(mesher, mode=mode, max_size=2.0)
    edit_and_wait(c, "A2")
    st = states(c)
    assert st["A2"] == "update" and st["A3"] == "refresh"
    assert not c.busy and mesh_runs(mesher) == runs0
    assert "ağ benimsenmedi" in text(c)
    assert "maxSize 3" in c.project.cells["A2"].settings["cfg_text"]       # kaydedilen ayarlar alındı


def test_no_change_keeps_states(pm_ctrl, mesher):
    c = pm_ctrl
    fluid(c)
    before = states(c)
    runs0 = mesh_runs(mesher)
    settings0 = json.dumps(c.project.cells["A2"].settings, sort_keys=True)
    scenario(mesher, mode="close")                          # açıldı, kaydedilmeden kapatıldı
    edit_and_wait(c, "A2")
    assert states(c) == before
    scenario(mesher, mode="save_same")                      # kaydedildi ama hiçbir şey değişmedi
    edit_and_wait(c, "A2")
    assert states(c) == before and mesh_runs(mesher) == runs0 and not c.busy
    assert json.dumps(c.project.cells["A2"].settings, sort_keys=True) == settings0
    assert "değişiklik yok" in text(c)


def test_input_changed_while_gui_open_is_rejected(pm_ctrl, mesher):
    c = pm_ctrl
    fluid(c)
    runs0 = mesh_runs(mesher)
    scenario(mesher, mode="valid", wait_go=True)
    done = []
    c.editFinished.connect(lambda u: done.append(u))
    assert c.edit_cell("A2")
    # GUI açıkken geometri değişir ve güncellenir
    c.set_cell_settings("A1", {"params": {"D": 33.0}})
    assert c.update_cell("A1") and c.wait(60000)
    assert states(c)["A2"] == "refresh"
    (mesher / "go").write_text("1")
    assert pump(lambda: "A2" in done and not c.busy)
    st = states(c)
    assert st["A2"] == "update" and st["A1"] == "uptodate"
    assert "geometri" in text(c) and "benimsenmedi" in text(c)
    assert "gui" not in c.project.cells["A2"].outputs.get("foam_case", "")
    assert mesh_runs(mesher) == runs0 and not c.busy


def test_live_save_adopted_once_while_gui_open(pm_ctrl, mesher):
    c = pm_ctrl
    fluid(c)
    runs0 = mesh_runs(mesher)
    scenario(mesher, mode="valid", wait_close=True)
    done = []
    c.editFinished.connect(lambda u: done.append(u))
    assert c.edit_cell("A2")
    assert pump(lambda: states(c)["A2"] == "uptodate" and c.project.cells["A2"].outputs.get("source") ==
                "polymesher_gui")
    assert "A2" not in done                                 # GUI hâlâ açık: canlı alındı
    (mesher / "close").write_text("1")
    assert pump(lambda: "A2" in done)
    assert sum("benimsendi" in t for _l, t in c.logs) == 1   # damga iki kez işlenmedi
    assert "son kayıt zaten alınmıştı" in text(c)
    assert states(c)["A2"] == "uptodate" and mesh_runs(mesher) == runs0


def test_save_during_update_is_reported_then_adopted(pm_ctrl, mesher):
    """Workbench güncellemesi sürerken GUI'de Kaydet: hemen bildirilir; güncelleme bitince ağ benimsenir."""
    import threading
    c = pm_ctrl
    fluid(c)
    runs0 = mesh_runs(mesher)
    scenario(mesher, mode="valid", wait_go=True, wait_close=True)
    assert c.edit_cell("A2")
    ev = threading.Event()
    assert c._run("Uzun iş", lambda cancel: ev.wait(60) or True)
    (mesher / "go").write_text("1")
    assert pump(lambda: "güncelleme bitince işlenecek" in text(c)), text(c)[-800:]
    assert c.project.cells["A2"].outputs.get("source") != "polymesher_gui"   # güncelleme sürerken dokunulmadı
    for _ in range(10):                                                      # bildirim bir kez
        pump(lambda: False, 0.05)
    assert sum("güncelleme bitince işlenecek" in t for _l, t in c.logs) == 1
    ev.set()
    assert pump(lambda: not c.busy and states(c)["A2"] == "uptodate"
                and c.project.cells["A2"].outputs.get("source") == "polymesher_gui"), text(c)[-800:]
    assert sum("benimsendi" in t for _l, t in c.logs) == 1 and mesh_runs(mesher) == runs0
    (mesher / "close").write_text("1")


def test_new_mesh_after_unadopted_save_hints_to_save(pm_ctrl, mesher):
    """Ayar değiştirilip önce kaydedildi (ağ eski: benimsenmedi), sonra GUI'de yeni ağ üretildi: Workbench
    'Kaydet'e basın' der (bir kez); hücre kendiliğinden güncel sayılmaz."""
    c = pm_ctrl
    fluid(c)
    scenario(mesher, mode="stale", max_size=2.0, remesh_after_save=True, wait_close=True)
    done = []
    c.editFinished.connect(lambda u: done.append(u))
    assert c.edit_cell("A2")
    assert pump(lambda: "henüz kaydedilmedi" in text(c)), text(c)[-800:]
    assert "ağ benimsenmedi" in text(c) and states(c)["A2"] == "update"
    for _ in range(10):
        pump(lambda: False, 0.05)
    assert sum("henüz kaydedilmedi" in t for _l, t in c.logs) == 1
    (mesher / "close").write_text("1")
    assert pump(lambda: "A2" in done)


def test_project_move_keeps_adopted_mesh(pm_ctrl, mesher, tmp_path):
    """Farklı Kaydet (hücre dizini taşındı) sonrası GUI açılıp aynen kaydedilince ağ hâlâ geçerli, durum değişmez."""
    c = pm_ctrl
    fluid(c)
    scenario(mesher, mode="valid", max_size=2.5)
    edit_and_wait(c, "A2")
    assert c.update_project() and c.wait(60000)
    assert set(states(c).values()) == {"uptodate"}
    key = c.project.cells["A2"].outputs["edit_result_key"]
    c.project.save(tmp_path / "tasindi" / "proje.wbpj")
    assert str(tmp_path / "tasindi") in c.project.cells["A2"].outputs["foam_case"]
    runs0 = mesh_runs(mesher)
    scenario(mesher, mode="save_same")
    edit_and_wait(c, "A2")
    assert set(states(c).values()) == {"uptodate"}, text(c)[-800:]
    assert c.project.cells["A2"].outputs["edit_result_key"] == key and mesh_runs(mesher) == runs0


def test_unsaved_gui_mesh_over_adopted_marks_update(pm_ctrl, mesher):
    c = pm_ctrl
    fluid(c)
    scenario(mesher, mode="valid", max_size=2.5)
    edit_and_wait(c, "A2")
    assert c.update_project() and c.wait(60000)
    # GUI'de yeniden ağ üretildi (benimsenmiş ağ dosyası değişti) ama kaydedilmedi
    foam = Path(c.project.cells["A2"].outputs["foam_case"])
    scenario(mesher, mode="close")
    done = []
    c.editFinished.connect(lambda u: done.append(u))
    assert c.edit_cell("A2")
    time.sleep(0.05)
    faces = foam / "constant" / "polyMesh" / "faces"
    faces.write_text(faces.read_text() + "// yeniden\n")
    assert pump(lambda: "A2" in done)
    st = states(c)
    assert st["A2"] == "update" and st["A3"] == "refresh" and not c.busy
    assert "kaydedilmedi" in text(c)


def _has_pmgui_deps() -> bool:
    import importlib.util
    try:
        return all(importlib.util.find_spec(m) is not None for m in ("PyQt5", "vtk", "numpy"))
    except (ImportError, ValueError):
        return False


@pytest.mark.skipif(not _has_pmgui_deps() or sys.platform == "win32", reason="PyQt5 + vtk yok")
@pytest.mark.parametrize("mode,first,reopen", [("valid", True, True), ("invalid", False, None), ("stale", False, None)])
def test_real_polymesher_gui_roundtrip(tmp_path, mode, first, reopen):
    """GERÇEK polymesher_gui (v32.1) kaydı: geçerli ağ benimsenir; Workbench'ten yeniden açınca GUI ağı 'güncel'
    gösterir ve aynen kaydedince aynı sonuç (değişiklik yok); geçersiz / sonradan değişen ayar benimsenmez."""
    import subprocess
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    r = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("pmgui_gercek_benimseme.py")),
                        str(tmp_path / "r"), mode], capture_output=True, text=True, timeout=180, env=env)
    assert r.returncode == 0, r.stderr[-2000:]
    res = json.loads(r.stdout.strip().splitlines()[-1])
    assert res["first"]["adopt"] is first, res
    if reopen:
        assert res["reopen"] == {"gui_volume_status": "done", "changed": False, "adopt": True, "same_key": True}


def test_engine_outcome_without_workflow_is_none(tmp_path, mesher):
    """Eski GUI (workflow kaydı yok): yalnız ayarlar alınır, benimseme yok."""
    from types import SimpleNamespace
    eng = mp.PolyMesherEngine()
    src = tmp_path / "p.json"
    src.write_text(json.dumps({"sizing": {}, "zones": [], "layers": {}, "volume": {}}))
    ctx = SimpleNamespace(workdir=tmp_path, inputs=[], cell=SimpleNamespace(settings={}, outputs={}))
    assert eng.edit_outcome(ctx, {"state_source": str(src)}) is None


# ----------------------------------------------------------------------------------------------- persistCAD
PCAD_GUI = '''
import json, sys, os, pathlib
here = pathlib.Path(__file__).resolve().parent
mode = json.loads((here / "scenario.json").read_text())["mode"]
(here / "calls.jsonl").open("a").write(json.dumps({"tool": "persistcad", "argv": sys.argv[1:]}) + "\\n")
a = sys.argv[1:]
doc = json.load(open(a[0]))
if mode == "none":
    sys.exit(0)
if mode == "change":
    doc["parameters"][0]["expr"] = str(float(doc["parameters"][0]["expr"]) + 5)
json.dump(doc, open(a[0], "w"), indent=4 if mode == "same" else None)     # "same": yalnız biçim/zaman değişir
json.dump({"schema": "designloop-oscarcad/1", "saved_at": "2026-12-01T10:00:00", "pcad": a[0], "parameters": [
    {"name": p["name"], "expr": p["expr"], "value": float(p["expr"]), "kind": "length"} for p in doc["parameters"]]},
    open(os.environ["DESIGNLOOP_SAVE_TO"], "w"))
'''


@pytest.fixture
def pc_ctrl(app, tmp_path, monkeypatch):
    from test_engines_persistcad import MKAPP, RUNNER
    from workbench.engines.geometry_persistcad import PersistCadEngine
    b = tmp_path / "persistCAD" / "bin"
    write_exe(b / "pc_mkapp", MKAPP)
    write_exe(b / "persistcad_runner", RUNNER)
    write_exe(b / "persistcad", PCAD_GUI)
    c = make_ctrl(tmp_path, monkeypatch, persistcad=PersistCadEngine())
    c.bin = b
    yield c
    c.stop()
    c.wait(10000)


def mkapp_runs(b: Path) -> int:
    p = b / "calls.jsonl"
    return sum(1 for l in p.read_text().splitlines() if json.loads(l)["tool"] == "pc_mkapp") if p.exists() else 0


def test_persistcad_save_regenerates_once_and_same_content_does_nothing(pc_ctrl, tmp_path):
    c = pc_ctrl
    pcad = tmp_path / "boru.pcad"
    pcad.write_text(json.dumps({"schema": "persistcad/1", "name": "Boru", "features": [], "parameters": [
        {"name": "W", "expr": "90", "kind": "length", "exposed": True}]}))
    s = c.add_system("fluid_flow", (40, 40))
    c.set_cell_settings(s.cells[0], {"pcad": str(pcad)})
    assert c.update_project() and c.wait(60000)
    assert set(states(c).values()) == {"uptodate"}, text(c)
    n0 = mkapp_runs(c.bin)
    # içerik değişti: kaydetmede otomatik üretim -> A1 güncel, alt hücreler yenileme bekler
    (c.bin / "scenario.json").write_text(json.dumps({"mode": "change"}))
    edit_and_wait(c, "A1")
    assert pump(lambda: not c.busy and states(c)["A1"] == "uptodate")
    st = states(c)
    # yeni geometri ağ hücresine aktarıldı (Yenile): A2 'güncelleme gerekiyor', alttakiler yenileme bekler
    assert st["A1"] == "uptodate" and st["A2"] == "update" and st["A3"] == "refresh", st
    assert "yeni geometri ağ hücresine aktarıldı (A2" in text(c)
    assert mkapp_runs(c.bin) == n0 + 1
    assert c.project.cells["A1"].settings["param_values"]["W"] == 95.0
    # aynı içerik (yalnız biçim / zaman damgası değişti): hiçbir şey yeniden üretilmez, durum değişmez
    before = states(c)
    (c.bin / "scenario.json").write_text(json.dumps({"mode": "same"}))
    edit_and_wait(c, "A1")
    assert pump(lambda: not c.busy)
    assert states(c) == before and mkapp_runs(c.bin) == n0 + 1
    # açıp kaydetmeden kapatma
    (c.bin / "scenario.json").write_text(json.dumps({"mode": "none"}))
    edit_and_wait(c, "A1")
    assert states(c) == before and mkapp_runs(c.bin) == n0 + 1


def test_save_with_auto_mesh_updates_mesh_cell(pc_ctrl, tmp_path):
    """auto_mesh_after_edit: kaydedince geometri güncellenir ve ağ da üretilir (Ağ hücresi güncel olur)."""
    c = pc_ctrl
    pcad = tmp_path / "boru.pcad"
    pcad.write_text(json.dumps({"schema": "persistcad/1", "name": "Boru", "features": [], "parameters": [
        {"name": "W", "expr": "90", "kind": "length", "exposed": True}]}))
    s = c.add_system("fluid_flow", (40, 40))
    c.set_cell_settings(s.cells[0], {"pcad": str(pcad), "auto_mesh_after_edit": True})
    assert c.update_project() and c.wait(60000)
    (c.bin / "scenario.json").write_text(json.dumps({"mode": "change"}))
    edit_and_wait(c, "A1")
    assert pump(lambda: not c.busy and states(c)["A2"] == "uptodate"), text(c)
    st = states(c)
    assert st["A1"] == "uptodate" and st["A2"] == "uptodate" and st["A3"] == "refresh", st
    assert "ağ (A2) arka planda otomatik üretiliyor" in text(c)
