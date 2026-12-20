"""MiHAD Corrected (bilesenler/mihad_corrected, OpenCFD v2106 DEV-021): canlı alan kanalı ve önceki sonuçtan başlatma.

MiHAD Corrected, MiHAD CFD ile aynı Workbench motorlarını (OscarSetupEngine / OscarSolutionEngine) kendi FoamStudio
kopyası ve OpenFOAM çalışma zamanıyla kullanır (`EngineContext.__post_init__` yolları bileşene çevirir). Bu dosya:

* şablon / motor kaydı (oscar_corrected_*),
* Yerel Güncelleme anahtarı ve Başlangıç Alanı menüsünün Corrected çözüm hücresinde de çalışması,
* Corrected FoamStudio kopyasında canlı alan modeli, controlDict fonksiyon objesi ve liboscarLive.dll,
* Corrected Çözüm hücresinin yeniden güncellemede önceki sonucu yeni vakaya aktarması (uçtan uca, sahte çözücüyle).
"""
import hashlib
import json
import os
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from core_support import prj  # noqa: E402,F401
from test_engines_common import CellType, ROOT, make_cell, make_ctx, settings, write_exe  # noqa: E402

CORR = ROOT / "bilesenler" / "mihad_corrected"
CORR_GUI = CORR / "GUI" / "foamstudio"


# ------------------------------------------------------------------------------------------------ yardımcılar
@pytest.fixture(autouse=True)
def _real_engines(monkeypatch):
    # başka bir test sahte motorları ortam değişkeniyle açık bırakmış olabilir
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)


@pytest.fixture
def corrected(tmp_path, monkeypatch):
    """Geçici uygulama kökünde bilesenler/mihad_corrected: depodaki GUI kopyası + sahte v2106 çalışma zamanı."""
    from test_engines_oscar import FOAM_APP, FOAM_GUI
    app = tmp_path / "app"
    d = app / "bilesenler" / "mihad_corrected"
    (d / "GUI").mkdir(parents=True)
    os.symlink(CORR_GUI, d / "GUI" / "foamstudio")
    (d / "GUI" / "run_foamstudio.py").write_text(FOAM_GUI)
    root = d / "openfoam"
    (root / "etc").mkdir(parents=True)
    (root / "etc" / "bashrc").write_text("export WM_PROJECT_VERSION=v2106\n")     # Corrected yalnız v2106 kabul eder
    (root / "bin").mkdir()
    for lib in ("libOpenFOAM.dll", "msmpi.dll", "liboscarLive.dll"):
        (root / "bin" / lib).write_text("")
    for exe in ("simpleFoam", "decomposePar", "reconstructPar", "mapFields", "renumberMesh", "reactingFGMFoam"):
        write_exe(root / "bin" / f"{exe}.exe", FOAM_APP)
    write_exe(root / "mpi" / "bin" / "mpiexec.exe", FOAM_APP)
    import workbench.core.settings as wset
    monkeypatch.setattr(wset, "bundled_dir", lambda name: app / "bilesenler" / wset.BUNDLED.get(name, name))
    return d


def _tset():
    # solver_dir bilerek MiHAD CFD'yi gösterir: Corrected hücresi bunu bileşen klasörüyle ezmeli
    return settings(solver_dir=str(ROOT / "bilesenler" / "oscar"), solver_python=sys.executable, mesher_dir="")


def _mesh(tmp_path, cells=500):
    from workbench.engines.foamtools import write_minimal_polymesh
    case = tmp_path / "mesh" / "foamCase"
    write_minimal_polymesh(case, [("inlet", "patch", 10), ("outlet", "patch", 10), ("walls", "wall", 40)], cells)
    return make_cell("A3", CellType.MESH, outputs={"foam_case": str(case), "patches": [
        {"name": "inlet", "type": "inlet"}, {"name": "outlet", "type": "outlet"}, {"name": "walls", "type": "wall"}]})


def _engines():
    from workbench.engines import default_registry
    return default_registry()


def _corrected_fs():
    from workbench.engines.oscar_common import load_foamstudio
    return load_foamstudio(settings(solver_dir=str(CORR)))


# ------------------------------------------------------------------------------------------------ kayıt
def test_templates_and_engines_registered():
    from workbench.core.registry import TEMPLATES, TOOLBOX
    for tid in ("mihad_corrected", "fluid_flow_corrected"):
        t = TEMPLATES[tid]
        assert t.engine_ids[CellType.SOLUTION] == "oscar_corrected_solution"
        assert t.engine_ids[CellType.SETUP] == "oscar_corrected_setup"
    assert any("fluid_flow_corrected" in ids for _g, ids in TOOLBOX)
    reg = _engines()
    sol = reg.get("oscar_corrected_solution")
    assert sol is not reg.get("oscar_solution") and type(sol).__name__ == "OscarSolutionEngine"
    assert sol.title == "MiHAD Corrected Çözüm"
    assert reg.get("oscar_corrected_setup").title == "MiHAD Corrected Kurulum"


def test_context_redirects_to_corrected_component(tmp_path, corrected):
    cell = make_cell("A5", CellType.SOLUTION, engine_id="oscar_corrected_solution")
    ctx = make_ctx(cell, tmp_path / "A5", tool_settings=_tset())
    assert ctx.settings.solver_dir == str(corrected)
    assert ctx.settings.foam_root == str(corrected / "openfoam")
    # MiHAD CFD hücresi dokunulmaz
    other = make_ctx(make_cell("B5", CellType.SOLUTION, engine_id="oscar_solution"), tmp_path / "B5",
                     tool_settings=_tset())
    assert other.settings.solver_dir == str(ROOT / "bilesenler" / "oscar")


# ------------------------------------------------------------------------------------------------ Yerel Güncelleme
def test_local_update_switch_covers_corrected_solution(prj):
    from workbench.core import yerel_guncelleme as yg
    p = prj
    s = p.add_system("fluid_flow_corrected")
    cells = {c.type.value: c for c in p.cells.values() if c.system_sid == s.sid}
    sol, mesh = cells["solution"], cells["mesh"]
    assert sol.engine_id == "oscar_corrected_solution"
    assert yg.eligible(sol) and yg.is_solution(sol) and yg.cell_on(sol) is False
    changed = p.set_local_update(True)
    assert set(changed) >= {sol.uid, mesh.uid}
    assert sol.settings["init_source"] == "auto" and sol.settings["init_geometry_follow"] == "auto"
    assert p.local_update_state() == "on"
    p.set_local_update(False, [sol.uid])
    assert sol.settings["init_source"] == "none" and p.local_update_state() == "mixed"
    # proje kipi açıkken sonradan eklenen Corrected bileşeni de önceki sonuçtan başlar
    p.set_local_update(True)
    s2 = p.add_system("mihad_corrected")
    sol2 = next(c for c in p.cells.values() if c.system_sid == s2.sid and c.type.value == "solution")
    assert sol2.settings.get("init_source") == "auto"


def test_init_source_menu_on_corrected_solution(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from test_ui_schematic import find_action, keep
    from workbench.app import create_app
    from workbench.engines import default_registry
    from workbench.ui.mainwindow import MainWindow
    create_app([])
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    p = w.controller.project
    s = p.add_system("fluid_flow_corrected")
    sol = next(c.uid for c in p.cells.values() if c.system_sid == s.sid and c.type.value == "solution")
    assert p.cells[sol].engine_id == "oscar_corrected_solution"
    m = keep(w.scene.cell_menu(sol))
    assert find_action(m, "act_init_source_none").isChecked()
    find_action(m, "act_init_source_auto").trigger()
    assert p.cells[sol].settings["init_source"] == "auto"
    lu = find_action(keep(w.scene.cell_menu(sol)), "act_local_update")
    assert lu.isChecked()
    w.props.show_item("cell", sol)
    rows = {}

    def walk(it):
        rows[it.text(0)] = it.text(1)
        for i in range(it.childCount()):
            walk(it.child(i))
    for i in range(w.props.tree.topLevelItemCount()):
        walk(w.props.tree.topLevelItem(i))
    assert rows["Başlangıç alanı"].startswith("Otomatik")


# ------------------------------------------------------------------------------------------------ canlı alan
def test_corrected_foamstudio_has_live_field_channel(tmp_path):
    fs = _corrected_fs()
    assert fs.model.__name__.startswith("_mihad_corrected_foamstudio.")      # ayrı kopya, MiHAD CFD'ninki değil
    model = fs.model.CaseModel()
    assert model.live.enabled and model.live.fields and model.live.token
    model.live.surfaces = [{"name": "kesit", "type": "plane", "point": [0, 0, 0.1], "normal": [0, 0, 1]}]
    w = fs.casewriter.CaseWriter(model, tmp_path)
    assert w.live_function_object() == {}                 # kurulumda kitaplık yoksa yazılmaz
    w.live_lib = True
    fo = w.live_function_object()["oscarLive"]
    assert fo["type"] == "oscarLiveFields" and fo["token"] == f'"{model.live.token}"' and "kesit" in fo["surfaces"]
    # model JSON'a yazılıp okunur (Workbench Kurulum hücresi foamstudio.json üzerinden taşır)
    back = fs.model.CaseModel.from_dict(json.loads(model.to_json()))
    assert back.live.enabled and back.live.surfaces == model.live.surfaces


def test_corrected_installation_reports_live_library(corrected):
    fs = _corrected_fs()
    from workbench.engines.oscar_common import find_installation
    inst = find_installation(settings(solver_dir=str(corrected), foam_root=str(corrected / "openfoam")), fs)
    assert inst is not None and inst.has_lib("oscarLive") and not inst.has_lib("yokBoyle")


def test_corrected_runtime_ships_live_library():
    dll = CORR / "openfoam" / "bin" / "liboscarLive.dll"
    ref = ROOT / "bilesenler" / "oscar" / "openfoam" / "bin" / "liboscarLive.dll"
    assert dll.read_bytes() == ref.read_bytes()          # aynı v2106 / MinGW çekirdek DLL'leri: aynı ikili
    man = json.loads((CORR / "openfoam" / "runtime-manifest.json").read_text())
    row = next(r for r in man["files"] if r["path"] == "bin/liboscarLive.dll")
    assert row["sha256"].lower() == hashlib.sha256(dll.read_bytes()).hexdigest() and row["bytes"] == dll.stat().st_size


def test_solution_cell_live_settings_with_corrected_model(tmp_path):
    fs = _corrected_fs()
    from workbench.engines.solution_oscar import OscarSolutionEngine
    model = fs.model.CaseModel()
    w = fs.casewriter.CaseWriter(model, tmp_path)
    logs = []
    ctx = SimpleNamespace(cell=SimpleNamespace(settings={"live_enabled": "true", "live_interval": 25,
                                                         "live_fields": "U p", "live_plane": "0 0 0 1 0 0"}),
                          log=logs.append)
    OscarSolutionEngine()._set_live(ctx, model, w, SimpleNamespace(has_lib=lambda n: n == "oscarLive"))
    assert w.live_lib and model.live.enabled and model.live.interval == 25 and model.live.fields == ["U", "p"]
    assert "Canlı alan kanalı açık" in logs[-1]


# ------------------------------------------------------------------------------------------------ önceki sonuçtan başlat
@pytest.fixture
def aktarim(monkeypatch):
    calls = []
    mod = types.ModuleType("workbench.engines.alan_aktarim")
    mod.AktarimHatasi = RuntimeError

    def aktar(src_case, src_time, dst_case, *, dst_time="0", log=None, cancel=None, k=8, geometri_takip="auto"):
        calls.append({"src_case": str(src_case), "src_time": str(src_time), "dst_case": str(dst_case),
                      "u": (Path(src_case) / str(src_time) / "U").read_text(), "geometri_takip": geometri_takip})
        (Path(dst_case) / "0" / "U").write_text("aktarildi")
        rep = {"n_hucre_eski": 500, "n_hucre_yeni": 500, "n_kopya": 500, "n_enterpolasyon": 0, "n_disarida": 0,
               "eslesme": "tam", "alanlar": [{"ad": "U"}], "atlanan": [], "sure_s": 0.1}
        (Path(dst_case) / "alan_aktarim.json").write_text(json.dumps(rep))
        return rep
    mod.aktar = aktar
    mod.calls = calls
    monkeypatch.setitem(sys.modules, "workbench.engines.alan_aktarim", mod)
    return mod


def test_corrected_solution_starts_from_previous_design_iteration(tmp_path, corrected, aktarim):
    reg = _engines()
    setup_eng, sol_eng = reg.get("oscar_corrected_setup"), reg.get("oscar_corrected_solution")
    setup = make_cell("A4", CellType.SETUP, engine_id="oscar_corrected_setup")
    sctx = make_ctx(setup, tmp_path / "A4", inputs=[_mesh(tmp_path)], tool_settings=_tset())
    r = setup_eng.update(sctx)
    assert r.ok, r.message
    setup.outputs = r.outputs
    model = json.loads(Path(r.outputs["model"]).read_text())
    assert "live" in model                                  # Corrected modeli canlı alan bölümünü taşır

    st = {"init_source": "auto", "init_geometry_follow": "auto"}
    cell = make_cell("A5", CellType.SOLUTION, engine_id="oscar_corrected_solution", settings=st)
    ctx = make_ctx(cell, tmp_path / "A5", inputs=[setup], params={"iterations": 4}, tool_settings=_tset())
    r1 = sol_eng.update(ctx)
    assert r1.ok, r1.message
    assert aktarim.calls == [] and r1.out_params["init_mapped"] == 0.0
    case = tmp_path / "A5" / "case"
    calls = [json.loads(x) for x in (corrected / "openfoam" / "bin" / "calls.jsonl").read_text().splitlines()]
    assert calls[-1]["tool"] == "simpleFoam.exe" and calls[-1]["wm"].endswith("openfoam")
    assert str(corrected) in calls[-1]["wm"]                # Corrected çalışma zamanı, MiHAD CFD'ninki değil
    (case / "4" / "U").write_text("onceki-tasarim")

    # tasarım yinelemesi: ağ değişti, Kurulum yeniden üretildi, Çözüm yeniden güncellenir
    r = setup_eng.update(make_ctx(setup, tmp_path / "A4", inputs=[_mesh(tmp_path, 520)], tool_settings=_tset()))
    assert r.ok, r.message
    setup.outputs = r.outputs
    cell2 = make_cell("A5", CellType.SOLUTION, engine_id="oscar_corrected_solution", settings=st, outputs=r1.outputs)
    ctx2 = make_ctx(cell2, tmp_path / "A5", inputs=[setup], params={"iterations": 6}, tool_settings=_tset())
    r2 = sol_eng.update(ctx2)
    assert r2.ok, r2.message
    assert len(aktarim.calls) == 1
    c = aktarim.calls[0]
    assert c["src_case"] == str(tmp_path / "A5" / "onceki_sonuc") and c["src_time"] == "4"
    assert c["u"] == "onceki-tasarim" and c["dst_case"] == str(case) and c["geometri_takip"] == "auto"
    assert r2.outputs["init_source_used"] == "self" and r2.out_params["init_mapped"] == 1.0
    assert any("önceki sonucundan aktarıldı" in l for l in ctx2.lines)
