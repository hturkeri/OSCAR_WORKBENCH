"""Tasarım Araçları ▸ Swirler Designer entegrasyonu (docs/SWIRLER_ENTEGRASYON.md §1, §5).

Sahte motorla (default_registry(fake=True)) şablon/araç kutusu, bağlantı kuralları, tam zincir, parametre yayını, DP,
kaydet/aç, journal, düzenleme damgası; sahte köprü betiğiyle (tests/fake_wb_bridge.py) gerçek SwirlerDesignEngine'in
alt süreç yolu; OCP ve bilesenler/swirler/tools/wb_bridge.py varsa gerçek köprüyle uçtan uca (STEP → isimli yüzler →
OCP üçgenlemesiyle step_faces geometrik eşleşmesi).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import textwrap
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from workbench.core.project import Project  # noqa: E402
from workbench.core.registry import (CELL_INFO, CONNECTION_RULES, TEMPLATES, TOOLBOX, CellType,  # noqa: E402
                                     GROUP_TOOLS)
from workbench.core.settings import WorkbenchSettings  # noqa: E402
from workbench.core.states import CellState as S  # noqa: E402
from workbench.core.update import Updater  # noqa: E402
from workbench.engines import EngineRegistry, default_registry  # noqa: E402
from workbench.engines import swirler_design as sd  # noqa: E402

REAL_BRIDGE = ROOT / "bilesenler" / "swirler" / "tools" / "wb_bridge.py"


def _has_ocp() -> bool:
    try:
        import OCP  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------------------------- yardımcılar
@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)
    sd._SPEC_CACHE.clear()


def make(tmp_path, reg=None, settings=None):
    reg = reg or default_registry(fake=True)
    p = Project()
    p.engines = reg
    p.settings = settings or WorkbenchSettings()
    p.save(tmp_path / "proje" / "swr.wbpj")
    logs = []
    u = Updater(p, reg, log=lambda lv, t: logs.append((lv, t)), settings=p.settings)
    u.logs = logs
    return p, u


def chain(p):
    """Swirler Designer + 'Yeni Sisteme Veri Aktar ▸ Akış Analizi' zinciri: A1 Swirler, B1..B5 akış."""
    sw = p.add_system("swirler_designer", (40, 40))
    ff = p.transfer_to_new(sw.cells[0], "fluid_flow")
    return sw.cells[0], ff


def pid(p, key):
    return next(x.id for x in p.parameters.values() if x.key == key)


# --------------------------------------------------------------------------------------------- kayıt defteri
def test_template_toolbox_and_rules():
    t = TEMPLATES["swirler_designer"]
    assert t.group == GROUP_TOOLS == "Tasarım Araçları" and t.cells == [CellType.SWIRLER_DESIGN]
    assert t.engine_ids[CellType.SWIRLER_DESIGN] == "swirler_design" and t.feeds_on_drop and not t.is_dx
    assert (GROUP_TOOLS, ["requirements", "swirler_designer"]) in TOOLBOX
    assert CONNECTION_RULES[CellType.SWIRLER_DESIGN] == {CellType.GEOMETRY}
    # yalnız İsterler ona akar (ister akışı, docs/ISTERLER.md); veri girdisi yok
    assert [k for k, v in CONNECTION_RULES.items() if CellType.SWIRLER_DESIGN in v] == [CellType.REQUIREMENTS]
    assert CELL_INFO[CellType.SWIRLER_DESIGN].self_contained


def test_connection_rules(tmp_path):
    p, _u = make(tmp_path)
    a = p.add_system("fluid_flow", (300, 40))
    m = p.add_system("mesh", (300, 300))
    d = p.valid_drop_targets("swirler_designer")
    assert d["share"] == [] and d["transfer"] == []
    assert set(d["feed"]) == {a.cells[0], m.cells[0]}            # yalnız Geometri hücreleri
    assert "feed" not in p.valid_drop_targets("fluid_flow")      # diğer şablonların bırakma davranışı aynı
    sw = p.add_system("swirler_designer", (40, 600))
    s1 = sw.cells[0]
    assert p.cells[s1].state == S.UPDATE_REQUIRED                # üst kaynak/ayar olmadan karşılanmış
    for uid in a.cells[1:] + m.cells[1:]:
        assert not p.can_connect(s1, uid)[0], uid                 # Geometri olmayan hücrelere bağlanmaz
    assert p.can_connect(s1, a.cells[0])[0]
    assert not p.can_connect(a.cells[0], s1)[0]                  # Geometri → Swirler yok
    sw2 = p.add_system("swirler_designer", (40, 800))
    assert not p.can_connect(s1, sw2.cells[0], "share")[0]
    assert "fluid_flow_corrected" in p.transfer_to_new_templates(s1) and "mesh" in p.transfer_to_new_templates(s1)
    assert "swirler_designer" in p.transfer_from_new_templates(a.cells[0])
    # bırakma = transfer_from_new: Geometri hücresine bağlanır
    s3 = p.transfer_from_new(m.cells[0], "swirler_designer")
    assert any(l.kind == "transfer" and l.src == s3.cells[0] and l.dst == m.cells[0] for l in p.links.values())
    assert m.cells[0] not in p.valid_drop_targets("swirler_designer")["feed"]   # tek kaynaklı: artık dolu


def test_new_system_publishes_parameters(tmp_path):
    p, _u = make(tmp_path)
    sw = p.add_system("swirler_designer", (40, 40))
    c = p.cells[sw.cells[0]]
    doc = p.cell_dir(c.cid) / "swirler.json"
    assert doc.is_file() and json.loads(doc.read_text(encoding="utf-8"))["format"] == "radial-radial-swirler/1"
    assert c.settings["preset"] == 0 and c.settings["design"]["D_throat"] == 20.0
    pars = {x.key: x for x in p.parameters.values() if x.owner == c.uid}
    spec = sd.SwirlerDesignEngine.param_records(None, __import__("workbench.engines.fake", fromlist=["x"])
                                                .fake_swirler_spec(), {})
    want_in = {r["key"] for r in spec if r["publish"]}
    assert {k for k, x in pars.items() if x.direction == "input"} == want_in
    assert pars["D_throat"].name == "Venturi boğaz çapı" and pars["D_throat"].unit == "mm"
    assert pars["req_max_od"].name.startswith("İster: ") and "İster" in pars["req_max_od"].description
    assert not pars["D_throat"].name.startswith("İster")
    assert pars["od_actual"].direction == "output" and pars["od_actual"].value is None
    assert "pri_n" not in pars                                    # publish:false yayınlanmaz
    assert any(l.kind == "param" and l.src == c.uid for l in p.links.values())


def test_full_chain_update(tmp_path):
    p, u = make(tmp_path)
    s1, ff = chain(p)
    geo, mesh, setup, sol, res = ff.cells
    assert [p.cells[x].type for x in ff.cells] == [CellType.GEOMETRY, CellType.MESH, CellType.SETUP,
                                                   CellType.SOLUTION, CellType.RESULTS]
    assert p.cells[geo].state != S.UNFULFILLED                    # .pcad yok ama Swirler besliyor
    assert u.update_project(), u.logs
    for uid in [s1, *ff.cells]:
        assert p.cells[uid].state == S.UP_TO_DATE, (uid, p.cells[uid].message)
    so, go = p.cells[s1].outputs, p.cells[geo].outputs
    assert Path(so["cfd_step"]).is_file() and Path(so["results"]).is_file()
    assert Path(so["cfd_step"]).parent == p.cell_dir(s1) / "build"
    assert Path(go["step"]).read_text() == Path(so["cfd_step"]).read_text() and go["pcad"] == ""
    assert [n["name"] for n in go["named_selections"]] == ["inlet", "wall_chamber", "outlet"]
    assert go["source"] == "swirler" and go["metrics"]["volume_mm3"] > 0
    assert p.cells[mesh].outputs["metrics"]["volume_mm3"] == go["metrics"]["volume_mm3"]
    assert go["default_patch"] == ""                               # sahte STEP'te wall_swirler yok
    assert "isterin tümü sağlandı" in p.cells[s1].message
    od = p.parameters[pid(p, "od_actual")]
    assert od.value == pytest.approx(63.0)                      # D_out + 2 wall_t
    summ = so["summary"]
    assert summ["ok"] and summ["requirements"]["req_max_od"]["ok"]


def test_requirement_violation_is_warning_and_design_error_fails(tmp_path):
    p, u = make(tmp_path)
    s1, ff = chain(p)
    p.set_parameter(pid(p, "req_max_od"), 50.0)
    assert u.update_cell(s1)
    c = p.cells[s1]
    assert c.state == S.UP_TO_DATE and "ister sağlanmadı" in c.message
    assert c.last_out_params["req_max_od_ok"] == 0.0 and c.last_out_params["req_max_od_margin"] < 0
    assert any(lv == "info" and "UYARI: ister sağlanmadı" in t for lv, t in u.logs)
    p.set_parameter(pid(p, "D_throat"), 80.0)                   # boğaz gövdeden büyük: geometrik hata
    assert not u.update_cell(ff.cells[0])
    assert c.state == S.FAILED and c.message.startswith("Geometrik tasarım hatası")
    assert p.cells[ff.cells[0]].state != S.UP_TO_DATE


def test_parameter_change_propagates_and_design_points(tmp_path):
    p, u = make(tmp_path)
    s1, ff = chain(p)
    assert u.update_project()
    p.set_parameter(pid(p, "sec_angle"), 50.0)
    assert p.cells[s1].state == S.UPDATE_REQUIRED
    assert p.cells[ff.cells[0]].state == S.REFRESH_REQUIRED
    assert u.update_project()
    sn0 = p.parameters[pid(p, "swirl_number")].value
    p.add_design_point({pid(p, "sec_angle"): 65.0})
    p.add_design_point({pid(p, "D_throat"): 16.0, pid(p, "req_max_od"): 55.0})
    res = u.update_design_points()
    assert res == {"DP0": True, "DP1": True, "DP2": True}, u.logs
    dp1, dp2 = p.design_points[1], p.design_points[2]
    assert dp1.values[pid(p, "swirl_number")] > sn0
    assert dp2.values[pid(p, "req_max_od_margin")] < 0              # isterin payı DP'ye özgü
    for dp in ("dp1", "dp2"):
        d = p.dir / dp / "SWRL" / "swirler_design" / "build"
        assert (d / "results.json").is_file() and (d / "swirler_cfd.step").is_file(), dp
        assert (p.dir / dp / "FFF" / "geometry" / "geometry.step").is_file()
    built = json.loads((p.dir / "dp1" / "SWRL" / "swirler_design" / "build" / "params.json").read_text())
    assert built["params"]["sec_angle"] == 65.0
    assert p.parameters[pid(p, "swirl_number")].value == sn0       # DP0 geri yüklendi


def test_delete_link_restores_geometry_behaviour(tmp_path):
    p, u = make(tmp_path)
    s1, ff = chain(p)
    geo = ff.cells[0]
    assert u.update_project()
    lk = next(l for l in p.links.values() if l.kind == "transfer" and l.src == s1)
    p.delete_link(lk.id)
    assert p.cells[geo].state == S.UNFULFILLED                     # .pcad yok: eski davranış (?)
    p.set_cell_settings(geo, {"pcad": "boru.pcad"})
    assert u.update_project()
    go = p.cells[geo].outputs
    assert go["metrics"]["D"] == 50.0 and [n["name"] for n in go["named_selections"]] == ["Inlet", "Outlet", "Wall"]
    assert "source" not in go


def test_geometry_without_swirler_is_unchanged(tmp_path):
    p, u = make(tmp_path)
    a = p.add_system("fluid_flow", (40, 40))
    p.set_cell_settings(a.cells[0], {"pcad": "x.pcad"})
    assert u.update_cell(a.cells[0])
    o = p.cells[a.cells[0]].outputs
    assert set(o) == {"step", "pcad", "named_selections", "bodies", "metrics"}
    assert p.valid_drop_targets("fluid_flow").keys() == {"share", "transfer"}
    eng = p.engines.get("persistcad")
    keys = {x["key"] for x in eng.available_parameters(u.make_context(p.cells[a.cells[0]]))}
    assert {"D", "L", "T"} <= keys


def test_save_load_archive_and_restore(tmp_path):
    p, u = make(tmp_path)
    s1, ff = chain(p)
    assert u.update_project()
    p.set_parameter(pid(p, "D_throat"), 18.0)
    p.save()
    data = json.loads(p.path.read_text(encoding="utf-8"))
    cd = next(x for x in data["cells"] if x["type"] == "swirler_design")
    assert cd["outputs"]["cfd_step"].startswith("@files/") and cd["settings"]["params_file"] == "swirler.json"
    q = Project.load(p.path)
    q.engines = p.engines
    c = q.cells[s1]
    assert c.type == CellType.SWIRLER_DESIGN and Path(c.outputs["cfd_step"]).is_file()
    assert {x.key for x in q.parameters.values() if x.owner == s1} == {x.key for x in p.parameters.values()
                                                                        if x.owner == s1}
    zp = q.archive(tmp_path / "arsiv.wbpz")
    with zipfile.ZipFile(zp) as zf:
        assert any(n.endswith("SWRL/swirler_design/swirler.json") for n in zf.namelist())
    r = Project.restore(zp, tmp_path / "acilan")
    r.engines = p.engines
    r.settings = p.settings
    u2 = Updater(r, p.engines, log=lambda *a: None, settings=p.settings)
    r.set_parameter(pid(r, "sec_angle"), 58.0)
    assert u2.update_project()
    assert json.loads(Path(r.cells[s1].outputs["params"]).read_text())["params"]["D_throat"] == 18.0


def test_duplicate_system_keeps_design(tmp_path):
    p, u = make(tmp_path)
    sw = p.add_system("swirler_designer", (40, 40))
    p.set_cell_settings(sw.cells[0], {"design": {**p.cells[sw.cells[0]].settings["design"], "D_out": 70.0}})
    dup = p.duplicate_system(sw.id)
    assert u.update_cell(dup.cells[0])
    built = json.loads(Path(p.cells[dup.cells[0]].outputs["params"]).read_text())["params"]
    assert built["D_out"] == 70.0                                   # belge ayardaki tasarımdan yeniden yazıldı


def test_journal_replay_and_batch(tmp_path):
    from workbench.core.journal import run_batch
    p, u = make(tmp_path)
    s1, ff = chain(p)
    p.set_parameter(pid(p, "sec_angle"), 55.0)
    u.update_project()
    text = "\n".join(p.journal.lines)
    assert "add_system('swirler_designer'" in text and "set_parameter(" in text and "update_project()" in text
    script = tmp_path / "betik.py"
    script.write_text(text + f"\nsave({str(tmp_path / 'tekrar' / 'r.wbpj')!r})\n", encoding="utf-8")
    out = []
    rc = run_batch(script, fake=True, out=NS(write=out.append, flush=lambda: None))
    assert rc == 0, "".join(out)
    r = Project.load(tmp_path / "tekrar" / "r.wbpj")
    assert all(c.state == S.UP_TO_DATE for c in r.cells.values()), r.summary()
    assert r.parameters[pid(p, "sec_angle")].value == 55.0 and r.parameters[pid(p, "sec_angle")].key == "sec_angle"


def test_edit_stamp_flow_core(tmp_path):
    p, u = make(tmp_path)
    s1, ff = chain(p)
    eng = p.engines.get("swirler_design")
    ctx = u.make_context(p.cells[s1])
    pf = eng.params_path(ctx)
    from workbench.engines.base import write_json_atomic
    write_json_atomic(pf.with_name(sd.EDIT_STAMP), eng.stamp_record(ctx))
    assert eng.collect_edit(ctx) is None and not eng.edit_changed(ctx)
    d = sd.read_design(pf)
    d["sec_angle"] = 52.0
    sd.write_design(pf, d)
    write_json_atomic(pf.with_name(sd.WB_STAMP), {"saved_at": "2026-11-29T10:00:00", "sha": "x"})
    assert eng.edit_changed(ctx)
    new = eng.collect_edit(ctx)
    assert new["design"]["sec_angle"] == 52.0 and new["param_values"]["sec_angle"] == 52.0
    assert new["saved_at"] == "2026-11-29T10:00:00"
    assert not eng.edit_changed(ctx) and eng.collect_edit(ctx) is None   # damga yenilendi
    eng.end_edit(ctx)
    assert not pf.with_name(sd.EDIT_STAMP).exists()


# --------------------------------------------------------------------------------------------- gerçek motor + sahte köprü
@pytest.fixture
def fake_swirler_dir(tmp_path, monkeypatch):
    d = tmp_path / "bilesenler" / "swirler"
    (d / "tools").mkdir(parents=True)
    (d / "swirler").mkdir()
    (d / "swirler" / "params.py").write_text("# sahte\n")
    shutil.copyfile(ROOT / "tests" / "fake_wb_bridge.py", d / "tools" / "wb_bridge.py")
    (d / "app.py").write_text("import sys\n")
    monkeypatch.setenv("MTAGWB_ROOT", str(ROOT))
    monkeypatch.setenv("FAKE_BRIDGE_LOG", str(tmp_path / "bridge.log"))
    return d


def real_reg(settings):
    reg = default_registry(fake=True)
    reg.register(sd.SwirlerDesignEngine(settings), "swirler", "swirler_designer")
    return reg


def bridge_calls(tmp_path):
    f = tmp_path / "bridge.log"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.is_file() else []


def test_real_engine_subprocess_with_fake_bridge(tmp_path, fake_swirler_dir):
    st = WorkbenchSettings(swirler_dir=str(fake_swirler_dir), swirler_python=sys.executable)
    p, u = make(tmp_path, real_reg(st), st)
    s1, ff = chain(p)
    calls = bridge_calls(tmp_path)
    assert [c["cmd"] for c in calls] == ["init", "describe"]
    assert len([x for x in p.parameters.values() if x.owner == s1]) == 16
    p.set_parameter(pid(p, "D_throat"), 22.0)
    assert u.update_project(), u.logs
    b = [c for c in bridge_calls(tmp_path) if c["cmd"] == "build"][-1]["argv"]
    assert "--out-dir" in b and "D_throat=22" in b and b[b.index("--params") + 1].endswith("swirler.json")
    assert p.cells[ff.cells[0]].outputs["named_selections"][0]["name"] == "inlet"
    assert (p.cell_dir(s1) / "build" / "wb_bridge.log").is_file()
    eng = p.engines.get("swirler_design")
    eng.spec(st)
    assert [c["cmd"] for c in bridge_calls(tmp_path)].count("describe") == 1     # describe önbellekte
    # DP: her DP kendi dizininde build
    p.add_design_point({pid(p, "sec_angle"): 66.0})
    assert u.update_design_points(["DP1"]) == {"DP1": True}
    dpb = [c for c in bridge_calls(tmp_path) if c["cmd"] == "build"][-1]["argv"]
    assert "sec_angle=66" in dpb and os.sep + "dp1" + os.sep in dpb[dpb.index("--out-dir") + 1]


def test_real_engine_bridge_failures(tmp_path, fake_swirler_dir, monkeypatch):
    st = WorkbenchSettings(swirler_dir=str(fake_swirler_dir), swirler_python=sys.executable)
    p, u = make(tmp_path, real_reg(st), st)
    monkeypatch.setenv("FAKE_BRIDGE_FAIL", "build")
    s1, _ff = chain(p)
    assert not u.update_cell(s1)
    assert p.cells[s1].state == S.FAILED and "Swirler köprüsü başarısız (kod 1)" in p.cells[s1].message


def test_missing_component_is_reported(tmp_path):
    st = WorkbenchSettings(swirler_dir=str(tmp_path / "yok"))
    p, u = make(tmp_path, real_reg(st), st)
    msgs = []
    p.listeners.append(lambda ev, d: ev == "message" and msgs.append(d["text"]))
    sw = p.add_system("swirler_designer", (40, 40))
    assert any("hücre hazırlanamadı" in m and "install_windows.bat" in m for m in msgs)
    assert not u.update_cell(sw.cells[0])
    c = p.cells[sw.cells[0]]
    assert c.state == S.ATTENTION and "bileşeni bulunamadı" in c.message
    b = p.add_system("fluid_flow", (300, 40))                       # Workbench'in geri kalanı etkilenmez
    p.set_cell_settings(b.cells[0], {"pcad": "x.pcad"})
    assert u.update_cell(b.cells[0])


def test_python_resolution(tmp_path, monkeypatch):
    eng = sd.SwirlerDesignEngine()
    st = WorkbenchSettings(swirler_dir=str(tmp_path), swirler_python="/opt/py/bin/python3")
    assert eng.python(st) == "/opt/py/bin/python3"
    st.swirler_python = ""
    monkeypatch.setattr(sd, "has_ocp", lambda: False)
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("")
    assert eng.python(st) == str(venv / "python")
    monkeypatch.setattr(sd, "has_ocp", lambda: True)
    assert eng.python(st) == sys.executable


def test_settings_bundled_swirler_dir(tmp_path, monkeypatch):
    from workbench.core import settings as S_
    root = tmp_path / "wb"
    (root / "bilesenler" / "swirler").mkdir(parents=True)
    monkeypatch.setenv("MTAGWB_APP_ROOT", str(root))
    assert WorkbenchSettings().swirler_dir == str(root / "bilesenler" / "swirler")
    s = WorkbenchSettings.from_dict({"swirler_dir": r"C:\Users\ali\Downloads\designLoop\components\cad"})
    assert s.swirler_dir == str(root / "bilesenler" / "swirler")
    assert "swirler_dir" in S_.BUNDLED


def test_components_sync_mirrors_swirler(tmp_path, monkeypatch):
    from workbench.core import components_sync as cs
    root = tmp_path / "wb"
    dst = root / "bilesenler" / "swirler"
    dst.mkdir(parents=True)
    monkeypatch.setenv("MTAGWB_APP_ROOT", str(root))
    src = tmp_path / "designLoop" / "components" / "cad"

    def w(base, rel, text):
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_text(text)
    for rel in ("app.py", "swirler/params.py", "swirler/geometry.py", "README.md"):
        w(src, rel, "orijinal " + rel)
        w(dst, rel, "orijinal " + rel)
    w(dst, "swirler/params.py", "Workbench: isterler eklendi")          # paketteki Workbench uyarlaması
    w(dst, "tools/wb_bridge.py", "köprü")                              # yalnız pakette
    w(src, ".venv/lib/x.py", "x")
    w(src, "swirler/__pycache__/a.pyc", "x")
    cs.build_manifest(src, dst)                                         # paketleme anı
    s = NS(extra={"persistcad_dev_dir": str(tmp_path / "a"), "mesher_dev_dir": str(tmp_path / "b"),
                  "solver_dev_dir": str(tmp_path / "c"), "swirler_dev_dir": str(src)})
    logs = []
    rep = cs.sync_components(s, lambda lv, t: logs.append((lv, t)))
    assert rep.ok and rep.copied["swirler"] == 0 and not rep.warnings     # kaynak değişmedi: hiçbir şey ezilmez
    assert (dst / "swirler" / "params.py").read_text() == "Workbench: isterler eklendi"
    # kaynakta yeni sürüm: değişmemiş paket dosyası güncellenir, uyarlanmış dosya EZİLMEZ (uyarı)
    w(src, "swirler/geometry.py", "yeni geometri")
    w(src, "swirler/params.py", "kaynakta yeni params")
    w(src, "swirler/drawing.py", "yeni dosya")
    rep = cs.sync_components(s, lambda lv, t: logs.append((lv, t)))
    assert rep.copied["swirler"] == 2 and rep.ok
    assert (dst / "swirler" / "geometry.py").read_text() == "yeni geometri"
    assert (dst / "swirler" / "drawing.py").read_text() == "yeni dosya"
    assert (dst / "swirler" / "params.py").read_text() == "Workbench: isterler eklendi"
    assert len(rep.warnings) == 1 and "params.py" in rep.warnings[0]
    assert any(lv == "warning" and "params.py" in t for lv, t in logs)
    assert not (dst / ".venv").exists() and not (dst / "swirler" / "__pycache__").exists()
    assert (dst / "tools" / "wb_bridge.py").read_text() == "köprü"
    rep = cs.sync_components(s, lambda lv, t: None)                     # aynı çakışma ikinci kez uyarılmaz
    assert rep.copied["swirler"] == 0 and not rep.warnings
    # kayıt yokken farklı dosya: kopyalanmaz
    w(dst, "README.md", "paket notu")
    (dst / cs.MANIFEST).write_text('{"files": {}}')
    w(src, "README.md", "kaynak notu")
    rep = cs.sync_components(s, lambda lv, t: None)
    assert (dst / "README.md").read_text() == "paket notu" and any("README.md" in x for x in rep.warnings)
    assert cs.dev_dirs(NS(extra={}))["swirler"] is None                 # depo tek kaynak: dış eşitleme kapalı
    assert cs.dev_dirs(NS(extra={"sync_external": True}))["swirler"].parts[-3:] == ("designLoop", "components", "cad")


def test_install_script_installs_swirler_requirements():
    bat = (ROOT / "install_windows.bat").read_text(encoding="utf-8")
    assert "requirements-swirler.txt" in bat
    req = (ROOT / "requirements-swirler.txt").read_text(encoding="utf-8")
    for pkg in ("cadquery-ocp", "matplotlib", "PyQt5", "vtk", "numpy"):
        assert pkg in req


def test_viewer_pcad_and_passthrough(tmp_path):
    from workbench.engines import fake as F
    from workbench.engines import step_passthrough
    step = tmp_path / "a.step"
    step.write_text(F.fake_cylinder_step(5.0, 10.0))
    pc = sd.viewer_pcad(step, tmp_path / "v")
    doc = json.loads(pc.read_text(encoding="utf-8"))
    f = doc["features"][0]
    assert doc["schema"] == "persistcad/1" and f["type"] == "External"
    gen = json.loads(f["props"]["generator"])
    assert gen[1:3] == ["-m", "workbench.engines.step_passthrough"] and gen[3] == str(step.resolve())
    out = tmp_path / "c" / "k.step"
    out.parent.mkdir()
    assert step_passthrough.main([str(step), "--in", "x.json", "--out", str(out)]) == 0
    assert out.read_text() == step.read_text() and json.loads(out.with_suffix(".json").read_text())["ok"] is True


# --------------------------------------------------------------------------------------------- arayüz
@pytest.fixture(scope="module")
def app():
    from workbench.app import create_app
    return create_app([])


class FakeProc:
    def __init__(self):
        self.rc = None

    def poll(self):
        return self.rc


@pytest.fixture
def win(app, tmp_path, monkeypatch, fake_swirler_dir):
    from PySide6.QtWidgets import QApplication
    from workbench.ui.mainwindow import MainWindow
    st = WorkbenchSettings(swirler_dir=str(fake_swirler_dir), swirler_python=sys.executable)   # başlatma sahte; OCP aranmaz
    w = MainWindow(engines=default_registry(fake=True), settings=st)
    w.confirm = False
    launched = []

    def fake_launch(cmd, env=None, cwd=None, **kw):
        proc = FakeProc()
        launched.append(NS(cmd=[str(c) for c in cmd], env=env, cwd=cwd, proc=proc))
        return proc
    monkeypatch.setattr(sd, "launch_gui", fake_launch)
    w.launched = launched
    w.show()
    QApplication.processEvents()
    yield w
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def flush():
    from PySide6.QtWidgets import QApplication
    for _ in range(3):
        QApplication.processEvents()


def _drop(win, tid, scene_pos):
    from PySide6.QtCore import QMimeData, QPointF, Qt
    from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
    from PySide6.QtWidgets import QApplication
    from workbench.ui.schematic import MIME_TEMPLATE
    md = QMimeData()
    md.setData(MIME_TEMPLATE, tid.encode())
    vp = win.view.viewport()
    pt = win.view.mapFromScene(scene_pos)
    for ev in (QDragEnterEvent(pt, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier),
               QDragMoveEvent(pt, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)):
        QApplication.sendEvent(vp, ev)
    tip = win.view.sc._drop_tip.text if win.view.sc._drop_tip is not None else ""
    QApplication.sendEvent(vp, QDropEvent(QPointF(pt), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier))
    flush()
    return tip


def _action(menu, name):
    for a in menu.actions():
        if a.objectName() == name:
            return a
        if a.menu() is not None:
            try:
                return _action(a.menu(), name)
            except LookupError:
                pass
    raise LookupError(name)


def test_toolbox_section(win):
    tree = win.toolbox.tree
    groups = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
    assert "Tasarım Araçları" in groups
    g = tree.topLevelItem(groups.index("Tasarım Araçları"))
    assert g.childCount() == 2 and [g.child(i).text(0) for i in range(2)] == ["İsterler", "Swirler Designer"]
    assert "Geometri hücresinin üzerine" in g.child(1).toolTip(0)
    assert not g.child(1).icon(0).isNull()
    # boş alana çift tık/bırakma: bağımsız sistem, Workbench'in geri kalanı etkilenmez
    tree.itemDoubleClicked.emit(g.child(1), 0)
    flush()
    p = win.controller.project
    assert [s.template_id for s in p.systems.values()] == ["swirler_designer"]
    assert not any(l.kind == "transfer" for l in p.links.values())


def test_drop_on_geometry_cell_connects(win):
    c = win.controller
    s = c.add_system("fluid_flow", (400, 60))
    flush()
    win.scene.rebuild()
    flush()
    win.scene.show_drop_targets("swirler_designer")
    zones = [(d.kind, d.uid) for d in win.scene.drop_items]
    target = next(d for d in win.scene.drop_items if d.uid == s.cells[0])
    center = target.sceneBoundingRect().center()
    win.scene.clear_drop_targets()
    assert zones == [("feed", s.cells[0])]
    tip = _drop(win, "swirler_designer", center)
    assert "geometri ve parametreler buradan gelir" in tip
    p = c.project
    sw = next(x for x in p.systems.values() if x.template_id == "swirler_designer")
    assert any(l.kind == "transfer" and l.src == sw.cells[0] and l.dst == s.cells[0] for l in p.links.values())
    assert sw.pos[0] < s.pos[0]                                    # üst sistem solda
    assert any(x.owner == sw.cells[0] for x in p.parameters.values())
    # tam güncelleme arayüzden
    win.act_update.trigger()
    assert c.wait(60000)
    flush()
    assert all(x.state == S.UP_TO_DATE for x in p.cells.values()), p.summary()


def test_context_menu_chain_and_geometry_menu(win):
    c = win.controller
    s = c.add_system("swirler_designer", (40, 60))
    flush()
    win.scene.rebuild()
    menu = win.scene.cell_menu(s.cells[0])
    assert _action(menu, "act_edit").text() == "Düzenle (Swirler Designer)…"
    assert _action(menu, "act_swirler_publish") and _action(menu, "act_swirler_preset_1")
    _action(menu, "act_to_new_fluid_flow_corrected").trigger()
    flush()
    p = c.project
    ff = next(x for x in p.systems.values() if x.template_id == "fluid_flow_corrected")
    assert p.cells[ff.cells[0]].engine_id == "mitcad"            # yeni akış sistemlerinde CAD MitCad
    assert p.inputs(ff.cells[0])[0].uid == s.cells[0]
    geo_menu = win.scene.cell_menu(ff.cells[0])
    assert "Swirler Designer" in _action(geo_menu, "act_edit").text()
    assert _action(geo_menu, "act_view_persistcad").text() == f"{c.geometry_tool_title(ff.cells[0])}'de Görüntüle"
    with pytest.raises(LookupError):
        _action(geo_menu, "act_import_geometry")
    # bağlantı silinince eski menü
    lk = next(l for l in p.links.values() if l.kind == "transfer")
    c.delete_link(lk.id)
    flush()
    assert _action(win.scene.cell_menu(ff.cells[0]), "act_import_geometry")


def test_preset_and_publish_actions(win):
    c = win.controller
    s = c.add_system("swirler_designer", (40, 60))
    p = c.project
    uid = s.cells[0]
    par = pid(p, "D_throat")
    c.unexpose_parameter(pid(p, "sec_angle"))
    c.swirler_apply_preset(uid, 2)
    assert p.cells[uid].settings["preset"] == 2 and p.parameters[par].value == 14.0
    assert sd.read_design(p.cell_dir(uid) / "swirler.json")["D_out"] == 44.0
    c.swirler_publish_defaults(uid)
    assert any(x.key == "sec_angle" for x in p.parameters.values())
    # Parametreleri Yönet: yayınlanmamış parametreler de listelenir
    keys = {x["key"]: x for x in c.available_parameters(uid)}
    assert "pri_n" in keys and keys["req_max_od"]["name"].startswith("İster: ")


def test_double_click_edit_stamp_flow(win):
    c = win.controller
    p = c.project
    s = c.add_system("swirler_designer", (40, 60))
    uid = s.cells[0]
    ff = c.transfer_to_new(uid, "fluid_flow")
    geo = ff.cells[0]
    assert c.update_project() and c.wait(60000)
    flush()
    c.set_parameter(pid(p, "D_throat"), 21.0)
    win.activate_cell(uid)                                          # Swirler Tasarımı'na çift tık → Swirler Designer
    flush()
    assert len(win.launched) == 1
    L = win.launched[0]
    doc = p.cell_dir(uid) / "swirler.json"
    assert L.cmd[1].endswith("app.py") and L.cmd[2:6] == ["--params", str(doc), "--wb-save", str(doc)]
    assert L.cmd[6] == "--wb-cell" and L.cmd[7].startswith(uid)
    assert L.env["SWIRLER_WB_SAVE"] == str(doc)
    assert sd.read_design(doc)["D_throat"] == 21.0                  # DP0 değeri belgeye işlendi
    assert uid in c._edits and geo not in c._edits
    c._poll_edits()                                                 # kayıt yok: değişiklik yok
    assert p.cells[uid].state == S.UPDATE_REQUIRED                  # (D_throat değişti)
    assert c.update_project() and c.wait(60000)
    flush()
    # Swirler Designer'da "Workbench'e Kaydet" (pencere açık)
    d = sd.read_design(doc)
    d["sec_angle"] = 48.0
    d["pri_n"] = 12
    sd.write_design(doc, d)
    (doc.parent / sd.WB_STAMP).write_text(json.dumps({"saved_at": "2026-11-29T12:00:00", "sha": "abc"}))
    finished = []
    c.editFinished.connect(finished.append)
    c._poll_edits()
    cell = p.cells[uid]
    assert cell.settings["design"]["sec_angle"] == 48.0 and cell.settings["design"]["pri_n"] == 12
    assert "param_values" not in cell.settings and cell.settings["saved_at"] == "2026-11-29T12:00:00"
    assert p.parameters[pid(p, "sec_angle")].value == 48.0 and p.dp0().values[pid(p, "sec_angle")] == 48.0
    assert cell.state == S.UPDATE_REQUIRED and p.cells[geo].state == S.REFRESH_REQUIRED
    assert finished == [] and uid in c._edits                       # pencere hâlâ açık
    win.launched[0].proc.rc = 0
    c._poll_edits()
    assert finished == [uid] and not (doc.parent / sd.EDIT_STAMP).exists()
    assert c.update_project() and c.wait(60000)
    built = json.loads(Path(p.cells[uid].outputs["params"]).read_text())["params"]
    assert built["sec_angle"] == 48.0 and built["pri_n"] == 12


def test_properties_panel_shows_swirler_summary(win):
    c = win.controller
    s = c.add_system("swirler_designer", (40, 60))
    uid = s.cells[0]
    ff = c.transfer_to_new(uid, "fluid_flow")
    c.set_parameter(pid(c.project, "req_max_od"), 50.0)
    assert c.update_project() and c.wait(60000)
    flush()
    win.props.show_item("cell", uid)
    tree = win.props.tree
    tops = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
    assert "Swirler Designer" in tops and "Son build özeti" in tops
    assert any(t.startswith("Yayınlanan parametreler (16)") for t in tops)
    summ = tree.topLevelItem(tops.index("Son build özeti"))
    texts = [summ.child(i).text(0) for i in range(summ.childCount())]
    assert any(t.startswith("İsterler (") and "sağlandı" in t for t in texts)
    # uzun yayın listesi daraltılır (build özeti/isterler görünür kalsın); ister satırında yinelenen ✓/✗ metni yok
    pub = tree.topLevelItem(next(i for i, t in enumerate(tops) if t.startswith("Yayınlanan parametreler")))
    assert not pub.isExpanded()
    rs = summ.child(next(i for i, t in enumerate(texts) if t.startswith("İsterler (")))
    assert rs.childCount() and not any(("✓" in rs.child(i).text(1) or "✗" in rs.child(i).text(1))
                                       for i in range(rs.childCount()))
    win.props.show_item("cell", ff.cells[0])
    tops = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
    assert "Geometri kaynağı" in tops


# --------------------------------------------------------------------------------------------- gerçek köprü (OCP)
def _tessellate(step: Path):
    """OCP ile STEP'i üçgenle: (pts, tris, face) — polyMesher --tessellate'in cad.vtk'si yerine."""
    import numpy as np
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    rd = STEPControl_Reader()
    assert rd.ReadFile(str(step)) == IFSelect_RetDone
    rd.TransferRoots()
    shape = rd.OneShape()
    BRepMesh_IncrementalMesh(shape, 0.05, False, 0.3, True)
    pts, tris, face = [], [], []
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    fid = 0
    while ex.More():
        f = (getattr(TopoDS, "Face_s", None) or TopoDS.Face)(ex.Current())
        loc = TopLoc_Location()
        tri = (getattr(BRep_Tool, "Triangulation_s", None) or BRep_Tool.Triangulation)(f, loc)
        fid += 1
        if tri is not None:
            base = len(pts)
            tr = loc.Transformation()
            for i in range(1, tri.NbNodes() + 1):
                q = tri.Node(i).Transformed(tr)
                pts.append((q.X(), q.Y(), q.Z()))
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                tris.append((base + a - 1, base + b - 1, base + c - 1))
                face.append(fid)
        ex.Next()
    return np.array(pts, float), np.array(tris, int), np.array(face, int)


@pytest.mark.real_swirler
@pytest.mark.skipif(not (REAL_BRIDGE.is_file() and _has_ocp()), reason="gerçek swirler köprüsü / OCP yok")
def test_real_bridge_end_to_end(tmp_path):
    st = WorkbenchSettings(swirler_dir=str(REAL_BRIDGE.parents[1]), swirler_python=sys.executable)
    p, u = make(tmp_path, real_reg(st), st)
    s1, ff = chain(p)
    geo = ff.cells[0]
    ins = [x for x in p.parameters.values() if x.owner == s1 and x.direction == "input"]
    assert any(x.name.startswith("İster: ") for x in ins) and any(not x.name.startswith("İster") for x in ins)
    assert u.update_cell(geo), u.logs
    so, go = p.cells[s1].outputs, p.cells[geo].outputs
    assert p.cells[s1].state == S.UP_TO_DATE, p.cells[s1].message
    names = [n["name"] for n in go["named_selections"]]
    assert {"inlet", "outlet"} <= set(names) and any(n.startswith("wall_") for n in names), names
    assert Path(so["hardware_step"]).is_file() and so["metrics"]["volume_mm3"] > 0
    assert so["summary"]["requirements"], "isterler raporlanmalı"
    for x in p.parameters.values():
        if x.owner == s1 and x.direction == "output":
            assert x.value is not None, (x.key, x.name)
    # polyMesher yüz eşleştirmesi: STEP adlı yüzleri üçgenlenmiş yüzlerde bulunmalı (cad.vtk yerine OCP)
    from workbench.engines.step_faces import match_named_faces
    pts, tris, face = _tessellate(Path(go["step"]))
    got, _warns = match_named_faces(Path(go["step"]).read_text(errors="replace"), pts, tris, face)
    assert {"inlet", "outlet"} <= set(got), got
    assert any(k.startswith("wall_") for k in got)
    n_faces = len(set(face.tolist()))
    assert sum(len(v) for v in got.values()) >= n_faces - 5        # kalan analitik olmayanlar: default_patch
    assert go["default_patch"] == "wall_swirler"
    # DP: kendi dizininde build, ister payı değişir
    k = pid(p, "req_max_od")
    p.add_design_point({k: 30.0})
    assert u.update_design_points(["DP1"]) == {"DP1": True}
    dp1 = p.design_points[1]
    assert dp1.values[pid(p, "req_max_od_margin")] < 0
    assert (p.dir / "dp1" / "SWRL" / "swirler_design" / "build" / "swirler_cfd.step").is_file()


def test_mesh_default_patch_hint_from_swirler():
    """polyMesher: STEP adlarıyla eşleşmeyen yüzler (analitik olmayan venturi çan ağzı / kavisli kanat) geometrinin
    'default_patch' ipucundaki yamaya katılır; ipucu yoksa davranış aynı (varsayılan 'walls')."""
    from workbench.engines.mesh_polymesher import PolyMesherEngine
    eng = PolyMesherEngine()
    up = NS(type=CellType.GEOMETRY, outputs={"default_patch": "wall_swirler"}, uid="B1")
    ctx = NS(inputs=[up], log=lambda s: None)
    patches = [("inlet", "patch", [1]), ("wall_swirler", "wall", [3, 4])]
    out, un = eng._apply_default_patch(ctx, patches, [5, 7], {})
    assert un == [] and out == [("inlet", "patch", [1]), ("wall_swirler", "wall", [3, 4, 5, 7])]
    ctx2 = NS(inputs=[NS(type=CellType.GEOMETRY, outputs={}, uid="B1")], log=lambda s: None)
    assert eng._apply_default_patch(ctx2, patches, [5], {}) == (patches, [5])


# --------------------------------------------------------------------------------------------- optimizasyon (DX)
def test_optimization_drives_swirler_chain(tmp_path):
    """Swirler parametresi değişken, swirler/akış çıktısı amaç, ister payı kısıt: tam zincir DX."""
    from workbench.core import dx
    p, u = make(tmp_path)
    s1, ff = chain(p)
    assert u.update_project()
    o = p.add_system("direct_opt")
    var, obj, mar = pid(p, "sec_angle"), pid(p, "swirl_number"), pid(p, "req_max_od_margin")
    p.set_cell_settings(o.cells[0], {"objective": obj, "goal": "max", "variables": {var: [45, 70]},
                                     "constraints": [{"pid": mar, "op": ">=", "value": 0.0}],
                                     "method": "scan", "scan_levels": 4, "max_evals": 4})
    assert u.update_cell(o.cells[0]), u.logs
    out = p.cells[o.cells[0]].outputs
    hist = [r for r in out["history"] if r.get("ok")]
    assert len(hist) == 4
    xs = sorted(r[var] for r in hist)
    assert xs[0] == pytest.approx(45) and xs[-1] == pytest.approx(70)
    assert len({round(r[obj], 9) for r in hist}) > 1                      # amaç gerçekten değişiyor
    assert out["best"][var] == pytest.approx(70)                          # swirl açıyla artar
    bp = dx.best_paths(p, o.cells[0])
    assert bp and Path(bp["dir"]).is_dir()
    # her değerlendirme kendi swirler build'ini çalıştırdı
    assert any((p.dir / d / "SWRL" / "swirler_design" / "build" / "results.json").is_file()
               for d in [x.name for x in p.dir.iterdir() if x.name.startswith("dp_opt")]) or \
        (Path(bp["dir"]) / "SWRL").exists()


@pytest.mark.real_swirler
@pytest.mark.skipif(not _has_ocp(), reason="cadquery-ocp yok")
def test_optimization_with_real_bridge(tmp_path):
    """Gerçek wb_bridge: sekonder açı taranır, toplam debi (m_t) en büyüklenir, ister payı kısıt."""
    st = WorkbenchSettings(swirler_dir=str(ROOT / "bilesenler" / "swirler"), swirler_python=sys.executable)
    reg = default_registry(fake=True)
    reg.register(sd.SwirlerDesignEngine(st), "swirler", "swirler_designer")
    p, u = make(tmp_path, reg, st)
    s1, ff = chain(p)
    o = p.add_system("direct_opt")
    var, obj = pid(p, "sec_angle"), pid(p, "m_t")
    p.set_cell_settings(o.cells[0], {"objective": obj, "goal": "max", "variables": {var: [50, 65]},
                                     "method": "scan", "scan_levels": 3, "max_evals": 3})
    assert u.update_cell(o.cells[0]), u.logs
    hist = [r for r in p.cells[o.cells[0]].outputs["history"] if r.get("ok")]
    assert len(hist) == 3
    by = {round(r[var]): r[obj] for r in hist}
    assert by[50] > by[65]                                               # açı küçülünce debi artar


def test_python_falls_back_to_venv_with_ocp(tmp_path, monkeypatch):
    """Workbench ortamında OCP yoksa OCP kurulu bir .venv (ör. designLoop\\components\\cad\\.venv) seçilir."""
    swd = tmp_path / "bilesenler" / "swirler"
    v = tmp_path / "kaynak" / ".venv"
    (v / "bin").mkdir(parents=True)
    (v / "bin" / "python").write_text("")
    (v / "lib" / "python3.11" / "site-packages" / "OCP").mkdir(parents=True)
    monkeypatch.setattr(sd, "has_ocp", lambda: False)
    import workbench.core.settings as wset
    monkeypatch.setitem(wset._LEGACY_DEFAULT, "swirler_dir", str(tmp_path / "kaynak"))
    eng = sd.SwirlerDesignEngine()
    st = WorkbenchSettings(swirler_dir=str(swd), swirler_python="")
    assert eng.python(st) == str(v / "bin" / "python") and eng.python_ok(st)
    import shutil as _sh
    _sh.rmtree(v / "lib")
    assert not eng.python_ok(st)
    assert eng.python(st) != str(v / "bin" / "python")


def test_edit_reports_gui_crash(tmp_path, fake_swirler_dir, monkeypatch):
    st = WorkbenchSettings(swirler_dir=str(fake_swirler_dir), swirler_python=sys.executable)
    p, u = make(tmp_path, real_reg(st), st)
    s1, ff = chain(p)
    (fake_swirler_dir / "app.py").write_text("import sys\nprint('ModuleNotFoundError: No module named OCP')\nsys.exit(3)\n")
    eng = p.engines.get("swirler_design")
    ctx = u.make_context(p.cells[s1]) if hasattr(u, "make_context") else None
    if ctx is None:
        pytest.skip("make_context yok")
    with pytest.raises(sd.EngineError) as ei:
        eng.edit(ctx)
    assert "çıkış kodu 3" in str(ei.value) and "OCP" in str(ei.value)


def test_geometry_double_click_opens_flow_domain_in_persistcad(win, monkeypatch):
    """Swirler bağlıyken Geometri'ye çift tık: akış alanı (cfd_step) güncellenir ve persistCAD'de açılır;
    Swirler Designer açılmaz."""
    c = win.controller
    p = c.project
    s = c.add_system("swirler_designer", (40, 60))
    uid = s.cells[0]
    geo = c.transfer_to_new(uid, "fluid_flow").cells[0]
    viewed = []
    monkeypatch.setattr(c, "view_geometry_in_persistcad", lambda u: viewed.append(u) or True)
    win.activate_cell(geo)                       # güncel değil: önce güncellenir, sonra açılır
    assert c.wait(60000)
    flush()
    assert viewed == [geo] and win.launched == []
    assert p.cells[geo].state == S.UP_TO_DATE
    assert p.cells[geo].outputs["source"] == "swirler"
    assert Path(p.cells[geo].outputs["step"]).read_text() == Path(p.cells[uid].outputs["cfd_step"]).read_text()
    win.activate_cell(geo)                       # güncel: doğrudan açılır
    flush()
    assert viewed == [geo, geo] and win.launched == []
