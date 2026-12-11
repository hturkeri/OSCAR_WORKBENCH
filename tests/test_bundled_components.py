"""Gömülü bileşenler (bilesenler/{persistcad,polymesher,oscar}) ve projeye ait Geometri belgesi akışı.

* yol çözümü + eski varsayılanlardan göç, persistCAD exe arama sırası, msys uyarısı
* şablon .pcad'in geçerliliği (persistCAD Document yükleyicisinin zorunlu alanları)
* Geometri çift tık -> hücre dizininde geometri.pcad + persistCAD başlatma komutu
* kaydetme algılama -> otomatik geometri güncellemesi; kaydetmeden kapatma -> değişiklik yok
* Geometri İçe Aktar kopyalar; proje-göreli saklama ve .wbpz
* polyMesher / FoamStudio Python seçimi
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from test_engines_common import CellType, make_cell, make_ctx, settings, write_exe  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.core import settings as wset  # noqa: E402
from workbench.core.settings import WorkbenchSettings  # noqa: E402
from workbench.engines import base, default_registry  # noqa: E402
from workbench.engines import geometry_persistcad as gp  # noqa: E402
from workbench.engines import mesh_polymesher as mp  # noqa: E402
from workbench.engines import oscar_common as oc  # noqa: E402

PCFULL = Path("/home/claude/ref/pcfull")

MKAPP = '''
import json, sys
a = sys.argv[1:]
doc = json.load(open(a[0]))
json.dump({"schema": "persistcad-app/1", "appName": "geometry", "document": doc}, open(a[2] + ".pcapp", "w"))
'''
RUNNER = '''
import json, sys
a = sys.argv[1:]
if "--validate-only" in a:
    print(json.dumps({"volumeMm3": 10.0, "bbox": {}, "bodies": [{"name": "G", "volumeMm3": 10.0, "massG": 1.0}]}))
    sys.exit(0)
step = a[a.index("--export-step") + 1]
open(step, "w").write("ISO-10303-21;\\nEND-ISO-10303-21;\\n")
print(json.dumps({"ok": True, "selections": [{"name": "inlet", "status": "Ok", "faces": ["E1.end"]}]}))
'''


# --------------------------------------------------------------------------------------------- yol çözümü
@pytest.fixture
def approot(tmp_path, monkeypatch):
    root = tmp_path / "wb"
    for sub in ("persistcad", "polymesher", "oscar"):
        (root / "bilesenler" / sub).mkdir(parents=True)
    monkeypatch.setenv("MTAGWB_APP_ROOT", str(root))
    return root


def test_app_root_is_run_workbench_folder(monkeypatch):
    monkeypatch.delenv("MTAGWB_APP_ROOT", raising=False)
    assert (wset.app_root() / "run_workbench.py").is_file()


def test_defaults_are_bundled(approot):
    s = WorkbenchSettings()
    assert s.persistcad_dir == str(approot / "bilesenler" / "persistcad")
    assert s.mesher_dir == str(approot / "bilesenler" / "polymesher")
    assert s.solver_dir == str(approot / "bilesenler" / "oscar")
    assert s.mesher_python == ""


def test_migrate_legacy_and_empty_paths(approot, tmp_path):
    custom = str(tmp_path / "benim_mesher")
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({
        "persistcad_dir": r"C:\Users\ayse\Downloads\designLoop\components\persistcad",
        "mesher_dir": custom,                                       # bilerek seçilmiş: dokunulmaz
        "solver_dir": "",
        "mesher_python": r"C:\Users\hasret\Downloads\Claude_Mesher_BL\.venv\Scripts\python.exe",
        "nprocs": 4}), encoding="utf-8")
    s = WorkbenchSettings.load(f)
    assert s.persistcad_dir == str(approot / "bilesenler" / "persistcad")
    assert s.solver_dir == str(approot / "bilesenler" / "oscar")
    assert s.mesher_dir == custom
    assert s.mesher_python == "" and s.nprocs == 4


def test_migrate_legacy_mesher_and_moved_bundle(approot):
    s = WorkbenchSettings.from_dict({"mesher_dir": "c:/users/hasret/downloads/Claude_Mesher_BL/",
                                     "persistcad_dir": r"D:\eski_yer\MTAG\bilesenler\persistcad"})   # taşınmış kopya
    assert s.mesher_dir == str(approot / "bilesenler" / "polymesher")
    assert s.persistcad_dir == str(approot / "bilesenler" / "persistcad")


def test_no_bundle_keeps_legacy(tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_APP_ROOT", str(tmp_path / "bos"))
    s = WorkbenchSettings()
    assert s.persistcad_dir.endswith(r"designLoop\components\persistcad")
    assert WorkbenchSettings.from_dict({"mesher_dir": ""}).mesher_dir.endswith("Claude_Mesher_BL")


def test_tool_setting_resolves_bundled(approot):
    assert base.tool_setting({}, "mesher_dir") == str(approot / "bilesenler" / "polymesher")
    legacy = {"solver_dir": r"C:\Users\hasret\Downloads\designLoop\components\solver"}
    assert base.tool_setting(legacy, "solver_dir") == str(approot / "bilesenler" / "oscar")
    assert base.tool_setting({"solver_dir": "/baska/yer"}, "solver_dir") == "/baska/yer"


def test_persistcad_exe_search_prefers_bin(tmp_path):
    root = tmp_path / "pc"
    write_exe(root / "build-clang64" / "bin" / "persistcad", "")
    ctx = make_ctx(make_cell(), tmp_path / "w", tool_settings=settings(persistcad_dir=str(root)))
    e = gp.PersistCadEngine()
    assert e.tool(ctx, "persistcad") == str(root / "build-clang64" / "bin" / "persistcad")   # eski düzen
    write_exe(root / "bin" / "persistcad", "")
    assert e.tool(ctx, "persistcad") == str(root / "bin" / "persistcad")                      # gömülü önce
    assert e.tool(ctx, "persistcad_runner").startswith(str(root / "bin"))                     # beklenen yer


def test_persistcad_missing_msys_clear_error(tmp_path, monkeypatch):
    root = tmp_path / "pc"
    write_exe(root / "bin" / "persistcad", "")
    monkeypatch.setattr(base, "IS_WINDOWS", True)
    st = settings(persistcad_dir=str(root), msys_dir=str(tmp_path / "msys_yok"))
    ctx = make_ctx(make_cell(), tmp_path / "w", tool_settings=st)
    with pytest.raises(base.EngineError, match="MSYS2 CLANG64"):
        gp.PersistCadEngine()._env(ctx)
    (tmp_path / "msys_yok" / "clang64" / "bin").mkdir(parents=True)                # msys kurulu: PATH'e eklenir
    env = gp.PersistCadEngine()._env(ctx)
    assert str(tmp_path / "msys_yok" / "clang64" / "bin") in env["PATH"].split(os.pathsep)


# --------------------------------------------------------------------------------------------- şablon
def _load_like_persistcad(doc: dict) -> None:
    """persistCAD core/Document.cpp::documentFromJson'un zorunlu alan / tip kuralları (j.at() ve fromString)."""
    assert isinstance(doc, dict)
    assert str(doc.get("schema", "persistcad/1")).startswith("persistcad/")
    assert isinstance(doc.get("name", "Part1"), str)
    names = set()
    for p in doc.get("parameters", []):
        assert isinstance(p["name"], str) and p["name"] not in names
        names.add(p["name"])
        assert isinstance(p["expr"], (str, int, float))
    for f in doc.get("features", []):
        assert isinstance(f["id"], str) and isinstance(f["type"], str)
    if "namedSelections" in doc:
        assert isinstance(doc["namedSelections"], list)
        for n in doc["namedSelections"]:
            assert isinstance(n["name"], str)
            for m in n.get("members", []):
                assert isinstance(m["ref"], str)


def test_template_is_valid_minimal_document():
    raw = gp.TEMPLATE.read_bytes()
    doc = json.loads(raw.decode("utf-8"))          # BOM'suz UTF-8 JSON (nlohmann::json::parse)
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert doc["schema"] == "persistcad/1"
    assert doc["parameters"] == [] and doc["features"] == []
    _load_like_persistcad(doc)
    assert gp.read_pcad_parameters(gp.TEMPLATE) == []


@pytest.mark.skipif(not (PCFULL / "samples").is_dir(), reason="persistCAD tam kaynak kopyası yok")
def test_template_matches_persistcad_loader_rules():
    """Doğrulayıcının kendisi gerçek örneklerle sınanır; şablonun anahtarları toJson'un yazdığı anahtarların alt kümesi."""
    for f in sorted((PCFULL / "samples").glob("*.pcad")):
        _load_like_persistcad(json.loads(f.read_text(encoding="utf-8")))
    src = (PCFULL / "src" / "core" / "Document.cpp").read_text(encoding="utf-8")
    assert 'j.value("schema", "persistcad/1")' in src and 'j.value("parameters", json::array())' in src
    assert 'j.value("features", json::array())' in src and 'if (j.contains("mfg"))' in src
    assert set(json.loads(gp.TEMPLATE.read_text()).keys()) <= {"schema", "name", "parameters", "features", "mfg"}


def test_create_and_import_document(tmp_path):
    d = tmp_path / "hucre"
    p = gp.create_document(d)
    assert p == d / "geometri.pcad" and json.loads(p.read_text())["schema"] == "persistcad/1"
    p.write_text('{"schema": "persistcad/1", "parameters": [{"name": "W", "expr": "5"}], "features": []}')
    assert gp.create_document(d).read_text().count('"W"') == 1          # var olan belge ezilmez
    orig = tmp_path / "kullanici" / "parca.pcad"
    orig.parent.mkdir()
    orig.write_text('{"schema": "persistcad/1", "parameters": [], "features": []}')
    before = orig.stat().st_mtime_ns
    cp = gp.import_document(d, orig)
    assert cp == d / "parca.pcad" and cp.read_text() == orig.read_text()
    assert orig.stat().st_mtime_ns == before
    bad = tmp_path / "x.pcad"
    bad.write_text('{"schema": "baska/1"}')
    with pytest.raises(base.EngineError, match="persistCAD belgesi değil"):
        gp.import_document(d, bad)


# --------------------------------------------------------------------------------------------- arayüz akışı
@pytest.fixture(scope="module")
def app():
    return create_app([])


class FakeProc:
    def __init__(self):
        self.rc = None

    def poll(self):
        return self.rc


@pytest.fixture
def pcroot(tmp_path):
    root = tmp_path / "bilesenler" / "persistcad"
    write_exe(root / "bin" / "persistcad", "")
    write_exe(root / "bin" / "pc_mkapp", MKAPP)
    write_exe(root / "bin" / "persistcad_runner", RUNNER)
    return root


@pytest.fixture
def win(app, tmp_path, monkeypatch, pcroot):
    from workbench.ui.mainwindow import MainWindow
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("PC_MSYS", str(tmp_path / "msys64"))
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)     # başka test modülleri sahte motorları açabilir
    st = WorkbenchSettings(persistcad_dir=str(pcroot), mesher_dir=str(tmp_path / "pm"),
                           solver_dir=str(tmp_path / "oscar"))
    w = MainWindow(engines=default_registry(fake=False), settings=st)
    w.confirm = False
    launched = []

    def fake_launch(cmd, env=None, cwd=None):
        proc = FakeProc()
        launched.append(NS(cmd=[str(c) for c in cmd], env=env, cwd=cwd, proc=proc))
        return proc
    monkeypatch.setattr(gp, "launch_gui", fake_launch)
    w.launched = launched
    w.show()
    QApplication.processEvents()
    yield w
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def _geom_system(win):
    s = win.controller.add_system("fluid_flow", (40, 40))
    return s, s.cells[0], s.cells[1]


def test_double_click_creates_template_and_launches(win, pcroot):
    c = win.controller
    _s, geo, _mesh = _geom_system(win)
    win.choose_file = lambda *a, **k: pytest.fail("dosya seçtirme diyaloğu açılmamalı")
    win.activate_cell(geo)
    QApplication.processEvents()
    cell = c.project.cells[geo]
    pcad = Path(cell.settings["pcad"])
    assert pcad.name == "geometri.pcad" and pcad.parent == c.project.cell_dir(geo)
    assert cell.settings["pcad_owned"] is True
    assert json.loads(pcad.read_text()) == json.loads(gp.TEMPLATE.read_text())
    assert len(win.launched) == 1
    L = win.launched[0]
    assert L.cmd[0] == str(pcroot / "bin" / "persistcad") and L.cmd[1] == str(pcad) and len(L.cmd) == 2
    assert L.env["DESIGNLOOP_SAVE_TO"].endswith("edit_save.json")
    assert L.env["PATH"].split(os.pathsep)[0] == str(pcroot / "bin")
    # ikinci çift tık: zaten açık
    logs = []
    c.logMessage.connect(lambda lvl, t: logs.append(t))
    win.activate_cell(geo)
    assert len(win.launched) == 1 and any("zaten açık" in t for t in logs)


def test_save_triggers_auto_geometry_update(win):
    c = win.controller
    p = c.project
    _s, geo, mesh = _geom_system(win)
    win.activate_cell(geo)
    pcad = Path(p.cells[geo].settings["pcad"])
    # kullanıcı persistCAD'de modelleyip Ctrl+S yaptı (yalnız .pcad yazılır)
    doc = json.loads(pcad.read_text())
    doc["parameters"] = [{"name": "W", "expr": "42", "kind": "length", "exposed": True}]
    doc["features"] = [{"id": "Extrude1", "type": "extrude", "props": {}, "refs": []}]
    pcad.write_text(json.dumps(doc, indent=2))
    logs = []
    c.logMessage.connect(lambda lvl, t: logs.append(t))
    win.launched[-1].proc.rc = 0
    c._poll_edits()
    assert any("otomatik güncelleniyor" in t for t in logs)
    assert c.wait(30000)
    QApplication.processEvents()
    g = p.cells[geo]
    assert str(g.state).endswith("uptodate"), g.message
    assert Path(g.outputs["step"]).is_file() and g.outputs["pcad"] == str(pcad)
    assert [n["name"] for n in g.outputs["named_selections"]] == ["inlet"]
    assert g.settings["param_values"] == {"W": 42.0}
    assert {x["key"] for x in c.available_parameters(geo)} >= {"W", "volume_mm3"}
    assert not str(p.cells[mesh].state).endswith("uptodate")        # Ağ yeni geometriyi almak için güncelleme ister


def test_save_json_syncs_exposed_parameter(win, monkeypatch):
    c = win.controller
    p = c.project
    _s, geo, _mesh = _geom_system(win)
    c.create_geometry_document(geo)
    pcad = Path(p.cells[geo].settings["pcad"])
    pcad.write_text(json.dumps({"schema": "persistcad/1", "parameters": [{"name": "W", "expr": "10"}], "features": []}))
    par = c.expose_parameter(geo, "W", "W", 10.0, "mm")
    queued = []
    monkeypatch.setattr(c, "update_cell", lambda uid: queued.append(uid) or True)
    win.activate_cell(geo)
    L = win.launched[-1]
    # "designLoop için kaydet": belge + DESIGNLOOP_SAVE_TO json
    pcad.write_text(json.dumps({"schema": "persistcad/1", "parameters": [{"name": "W", "expr": "12.5"}],
                                "features": []}))
    Path(L.env["DESIGNLOOP_SAVE_TO"]).write_text(json.dumps({
        "schema": "designloop-oscarcad/1", "saved_at": "2026-11-28T10:00:00.000", "pcad": str(pcad),
        "parameters": [{"name": "W", "expr": "12.5", "value": 12.5, "kind": "length"}]}))
    L.proc.rc = 0
    c._poll_edits()
    assert queued == [geo]
    assert p.parameters[par.id].value == 12.5
    assert p.cells[geo].settings["saved_at"] == "2026-11-28T10:00:00.000"


def test_close_without_saving_changes_nothing(win, monkeypatch):
    c = win.controller
    p = c.project
    _s, geo, _mesh = _geom_system(win)
    win.activate_cell(geo)
    before = json.dumps(p.to_dict(), sort_keys=True, default=str)
    queued = []
    monkeypatch.setattr(c, "update_cell", lambda uid: queued.append(uid) or True)
    win.launched[-1].proc.rc = 0
    c._poll_edits()
    assert queued == []
    assert json.dumps(p.to_dict(), sort_keys=True, default=str) == before


def test_collect_waits_while_busy(win, monkeypatch):
    c = win.controller
    _s, geo, _mesh = _geom_system(win)
    win.activate_cell(geo)
    win.launched[-1].proc.rc = 0
    monkeypatch.setattr(type(c), "busy", property(lambda self: True))
    c._poll_edits()
    assert geo in c._edits                       # güncelleme bitince alınacak
    monkeypatch.setattr(type(c), "busy", property(lambda self: self._thread is not None))
    c._poll_edits()
    assert geo not in c._edits


def test_import_geometry_copies(win, tmp_path):
    c = win.controller
    p = c.project
    _s, geo, _mesh = _geom_system(win)
    orig = tmp_path / "Masaüstü" / "swirler.pcad"
    orig.parent.mkdir()
    orig.write_text(json.dumps({"schema": "persistcad/1", "parameters": [{"name": "D", "expr": "50"}],
                                "features": []}), encoding="utf-8")
    text = orig.read_text(encoding="utf-8")
    win.choose_file = lambda *a, **k: str(orig)
    menu = win.scene.cell_menu(geo)
    act = next(a for a in menu.actions() if a.objectName() == "act_import_geometry")
    assert next(a for a in menu.actions() if a.objectName() == "act_open_folder")
    act.trigger()
    QApplication.processEvents()
    st = p.cells[geo].settings
    cp = Path(st["pcad"])
    assert cp.parent == p.cell_dir(geo) and cp.name == "swirler.pcad" and st["pcad_owned"] is True
    assert cp.read_text(encoding="utf-8") == text
    win.activate_cell(geo)                        # persistCAD kopyayı açar, özgünü değil
    assert win.launched[-1].cmd[1] == str(cp)
    assert orig.read_text(encoding="utf-8") == text
    assert c.cell_folder(geo) == cp.parent


def test_document_is_project_relative_and_archived(win, tmp_path):
    c = win.controller
    _s, geo, _mesh = _geom_system(win)
    c.create_geometry_document(geo)
    c.save(tmp_path / "proje" / "boru.wbpj")
    data = json.loads((tmp_path / "proje" / "boru.wbpj").read_text(encoding="utf-8"))
    cd = next(x for x in data["cells"] if x["type"] == "geometry")
    assert cd["settings"]["pcad"].startswith("@files/") and cd["settings"]["pcad"].endswith("/geometri.pcad")
    new = Path(c.project.cells[geo].settings["pcad"])
    assert new.is_file() and (tmp_path / "proje" / "boru_files") in new.parents
    zp = c.project.archive(tmp_path / "arsiv.wbpz")
    with zipfile.ZipFile(zp) as zf:
        assert any(n.endswith("/geometri.pcad") for n in zf.namelist())


def test_external_data_geometry_still_opens_source(win, tmp_path, monkeypatch):
    c = win.controller
    ext = c.add_system("external_data", (40, 40))
    f = tmp_path / "parca.step"
    f.write_text("ISO-10303-21;\n")
    c.set_cell_settings(ext.cells[0], {"path": str(f)})
    g = c.add_system("geometry", (400, 40), transfer_from=ext.cells[0])
    seen = []
    monkeypatch.setattr(gp, "open_with_system", lambda pth: seen.append(str(pth)))
    win.activate_cell(g.cells[-1])
    QApplication.processEvents()
    assert seen == [str(f)] and not c.project.cells[g.cells[-1]].settings.get("pcad")


def test_options_dialog_shows_bundled_and_resets(app, approot):
    from PySide6.QtWidgets import QDialogButtonBox
    from workbench.ui.options_dialog import OptionsDialog
    s = WorkbenchSettings(persistcad_dir="/baska/persistcad")
    dlg = OptionsDialog(s)
    ed = dlg.editors["persistcad_dir"]
    assert ed.text() == "/baska/persistcad"
    btn = dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.RestoreDefaults)
    assert btn.text() == "Varsayılana dön"
    btn.click()
    assert ed.text() == str(approot / "bilesenler" / "persistcad")
    assert dlg.editors["mesher_dir"].text() == str(approot / "bilesenler" / "polymesher")
    dlg.deleteLater()


# --------------------------------------------------------------------------------------------- Python seçimi
def _mctx(tmp_path, **kw):
    return make_ctx(make_cell(type=CellType.MESH), tmp_path / "w", tool_settings=settings(**kw))


def test_mesher_python_prefers_workbench_env(tmp_path, monkeypatch):
    monkeypatch.setattr(mp, "has_gui_modules", lambda: True)
    (tmp_path / "pm" / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / "pm" / ".venv" / "bin" / "python").write_text("")
    assert mp.PolyMesherEngine().gui_python(_mctx(tmp_path, mesher_dir=str(tmp_path / "pm"))) == \
        base.gui_python_exe(sys.executable)


def test_mesher_python_falls_back_to_venvs(tmp_path, monkeypatch):
    monkeypatch.setattr(mp, "has_gui_modules", lambda: False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    e = mp.PolyMesherEngine()
    ctx = _mctx(tmp_path, mesher_dir=str(tmp_path / "pm"),
                mesher_python=r"C:\Users\hasret\Downloads\Claude_Mesher_BL\.venv\Scripts\python.exe")
    with pytest.raises(base.EngineError, match="install_windows.bat"):
        e.gui_python(ctx)
    dl = tmp_path / "home" / "Downloads" / "Claude_Mesher_BL" / ".venv" / "bin" / "python"
    dl.parent.mkdir(parents=True)
    dl.write_text("")
    assert e.gui_python(ctx) == str(dl)
    own = tmp_path / "pm" / ".venv" / "bin" / "python"
    own.parent.mkdir(parents=True)
    own.write_text("")
    assert e.gui_python(ctx) == str(own)                     # <mesher_dir>/.venv Downloads kopyasından önce
    ctx2 = _mctx(tmp_path, mesher_dir=str(tmp_path / "pm"), mesher_python="/opt/py/bin/python")
    assert e.gui_python(ctx2) == "/opt/py/bin/python"        # açıkça verilen yol her şeyden önce


def test_mesher_edit_uses_bundled_gui(tmp_path, monkeypatch):
    pm = tmp_path / "bilesenler" / "polymesher"
    pm.mkdir(parents=True)
    write_exe(pm / "polyMesher", "import sys; sys.exit(1)")
    step = tmp_path / "g.step"
    step.write_text("ISO-10303-21;\n")
    up = make_cell(uid="A1", type=CellType.GEOMETRY, outputs={"step": str(step)})
    ctx = make_ctx(make_cell(uid="A2", type=CellType.MESH), tmp_path / "w", inputs=[up],
                   tool_settings=settings(mesher_dir=str(pm)))
    monkeypatch.setattr(mp, "has_gui_modules", lambda: True)
    e = mp.PolyMesherEngine()
    with pytest.raises(base.EngineError, match="MiHAD Mesher arayüzü bulunamadı"):
        e.edit(ctx)
    (pm / "polymesher_gui.py").write_text("")
    got = []
    monkeypatch.setattr(mp, "launch_gui", lambda cmd, env=None, cwd=None: got.append((cmd, env, cwd)) or FakeProc())
    e.edit(ctx)
    cmd, env, cwd = got[0]
    assert cmd[1] == str(pm / "polymesher_gui.py") and cmd[2].endswith("mesher_project.json")
    assert env["POLYMESHER"] == str(pm / "polyMesher") and env["PATH"].split(os.pathsep)[0] == str(pm)
    assert env["QT_API"] == "pyqt5" and str(cwd) == str(pm)
    state = json.loads(Path(cmd[2]).read_text(encoding="utf-8"))
    assert state["geometry"].endswith("geometry.step")


def test_foamstudio_workbench_env_before_external(tmp_path, monkeypatch):
    solver = tmp_path / "bilesenler" / "oscar"
    (solver / "GUI").mkdir(parents=True)
    (solver / "GUI" / "run_foamstudio.py").write_text("")
    ext = tmp_path / "home" / "Downloads" / "OSCAR_v2106" / "OSCARCFD" / ".venv" / "bin" / "python"
    ext.parent.mkdir(parents=True)
    ext.write_text("")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(oc, "workbench_env_has_foamstudio", lambda: True)
    st = {"solver_dir": str(solver), "solver_python": ""}
    cmd = oc.foamstudio_command(st, tmp_path / "case")
    assert cmd[0] == base.gui_python_exe(sys.executable) and cmd[1] == str(solver / "GUI" / "run_foamstudio.py")
    monkeypatch.setattr(oc, "workbench_env_has_foamstudio", lambda: False)
    assert oc.foamstudio_command(st, tmp_path / "case")[0] == str(ext)


def test_requirements_list_pyqt5_and_vtk():
    req = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8")
    assert "PyQt5>=5.15" in req and "vtk>=9.3" in req and "PySide6" in req
