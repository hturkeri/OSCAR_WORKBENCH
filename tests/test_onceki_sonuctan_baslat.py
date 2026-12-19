"""Çözüm hücresi: başlangıç alanını önceki sonuçtan aktarma (init_source, onceki_sonuc, alan_aktarim.aktar).

Aktarım modülü (`workbench.engines.alan_aktarim`) burada sahte bir modülle değiştirilir; motor onu geç içe aktarır.
"""
import json
import os
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, SOLVER, make_cell, make_ctx, stub_fgmengine  # noqa: E402
from test_engines_oscar import fcalls, run_setup, run_solution, solver_dir, tset  # noqa: E402,F401

from workbench.engines import solution_oscar as so  # noqa: E402
from workbench.engines.solution_oscar import (INVALID_MARK, OscarSolutionEngine, init_source_of,  # noqa: E402
                                              preserve_previous_result, previous_result)

needs_ref = pytest.mark.skipif(not (SOLVER / "GUI" / "foamstudio" / "core" / "model.py").is_file(),
                                reason="solver başvuru kopyası yok")
stub_fgmengine()


class SahteHata(Exception):
    pass


@pytest.fixture
def aktarim(monkeypatch):
    """Sahte alan_aktarim modülü: çağrıları kaydeder; `hata` kuruluysa AktarimHatasi fırlatır."""
    calls = []
    mod = types.ModuleType("workbench.engines.alan_aktarim")
    mod.AktarimHatasi = SahteHata
    mod.hata = None
    mod.calls = calls

    def aktar(src_case, src_time, dst_case, *, dst_time="0", log=None, cancel=None, k=8, geometri_takip="auto"):
        src_case, dst_case = Path(src_case), Path(dst_case)
        calls.append({"src_case": str(src_case), "src_time": str(src_time), "dst_case": str(dst_case),
                      "dst_time": dst_time, "cancel": cancel, "geometri_takip": geometri_takip,
                      "src_ok": (src_case / "constant" / "polyMesh").is_dir() and (src_case / str(src_time) / "U").is_file(),
                      "dst_ok": (dst_case / "constant" / "polyMesh").is_dir() and (dst_case / "0" / "U").is_file(),
                      "decomposed": any(dst_case.glob("processor*"))})
        if mod.hata:
            (dst_case / "0" / "U").write_text("yarim")          # yarıda kalmış yazma
            raise mod.hata
        (dst_case / "0" / "U").write_text("aktarildi")
        rep = {"n_hucre_eski": 500, "n_hucre_yeni": 500, "n_kopya": 480, "n_enterpolasyon": 19, "n_disarida": 1,
               "eslesme": "kismi", "alanlar": [{"ad": "U"}, {"ad": "p"}], "atlanan": [{"ad": "nut", "neden": "yok"}],
               "sure_s": 0.25}
        (dst_case / "alan_aktarim.json").write_text(json.dumps(rep))
        return rep

    mod.aktar = aktar
    monkeypatch.setitem(sys.modules, "workbench.engines.alan_aktarim", mod)
    # bu dosyadaki motor testleri aktarım yolunu sınar: init_source verilmemiş hücre "auto" sayılır (Yerel Güncelleme
    # açık). Gerçek varsayılan "none"dır (olağan davranış; test_init_source_of, tests/test_yerel_guncelleme.py).
    import workbench.engines.solution_oscar as so
    monkeypatch.setattr(so, "INIT_SOURCE_DEFAULT", "auto")
    return mod


def _mode(solver_dir, text):
    (solver_dir / "openfoam" / "bin" / "mode.txt").write_text(text)


def test_init_geometry_follow_of():
    from workbench.engines.solution_oscar import init_geometry_follow_of
    assert init_geometry_follow_of(None) == "auto" and init_geometry_follow_of({}) == "auto"
    assert init_geometry_follow_of({"init_geometry_follow": " OFF"}) == "off"
    assert init_geometry_follow_of({"init_geometry_follow": False}) == "off"
    assert init_geometry_follow_of({"init_geometry_follow": "bozuk"}) == "auto"


def test_init_source_of():
    assert init_source_of(None) == "none" and init_source_of({}) == "none"    # olağan: önceki sonuç kullanılmaz
    assert init_source_of({"init_from_previous": False}) == "none"          # eski projeler
    assert init_source_of({"init_from_previous": True}) == "auto"
    assert init_source_of({"init_source": "SELF "}) == "self"
    assert init_source_of({"init_source": "bozuk"}) == "none"
    assert init_source_of({"init_source": "self", "init_from_previous": False}) == "self"   # açık ayar önceliklidir
    assert init_source_of({"init_source": "none"}) == "none"


@needs_ref
def test_reupdate_moves_previous_result_and_maps(tmp_path, solver_dir, aktarim):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    cell, ctx, r1 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    assert r1.ok, r1.message
    assert aktarim.calls == [] and r1.outputs["init_source_used"] == "none" and r1.outputs["init_report"] == ""
    assert r1.out_params["init_mapped"] == 0.0 and r1.outputs["metrics"]["init_mapped"] == 0.0
    work, case = tmp_path / "A5", tmp_path / "A5" / "case"
    assert not (work / "onceki_sonuc").exists()
    (case / "4" / "U").write_text("eski-sonuc")
    # aynı hücre yeniden güncellenir: eski sonuç taşınır, aktar doğru kaynak / hedefle çağrılır
    cell2 = make_cell("A5", CellType.SOLUTION, outputs=r1.outputs)
    ctx2 = make_ctx(cell2, work, inputs=[setup], params={"iterations": 6}, tool_settings=tset(solver_dir))
    seen = {}
    orig = aktarim.aktar

    def spy(src_case, src_time, dst_case, **kw):
        prev = Path(src_case)
        seen["u"] = (prev / "4" / "U").read_text()
        seen["bilgi"] = json.loads((prev / "bilgi.json").read_text())
        seen["case_times"] = sorted(p.name for p in Path(dst_case).iterdir() if p.name.isdigit())
        return orig(src_case, src_time, dst_case, **kw)
    aktarim.aktar = spy
    r2 = OscarSolutionEngine().update(ctx2)
    assert r2.ok, r2.message
    assert len(aktarim.calls) == 1
    c = aktarim.calls[0]
    assert c["src_case"] == str(work / "onceki_sonuc") and c["src_time"] == "4" and c["dst_case"] == str(case)
    assert c["dst_time"] == "0" and c["src_ok"] and c["dst_ok"] and c["cancel"] is ctx2.cancel
    assert c["geometri_takip"] == "auto"                       # init_geometry_follow varsayılanı
    assert seen["u"] == "eski-sonuc" and seen["case_times"] == ["0"]            # taşındı (kopya değil), vaka taze
    assert seen["bilgi"]["time"] == "4" and seen["bilgi"]["nCells"] == 500 and seen["bilgi"]["solver"] == "simpleFoam"
    assert seen["bilgi"]["timestamp"]
    o = r2.outputs
    assert o["init_source_used"] == "self" and o["init_report"] == str(case / "alan_aktarim.json")
    assert os.path.isfile(o["init_report"]) and r2.out_params["init_mapped"] == 1.0 and o["latest_time"] == "6"
    assert any("önceki sonucundan aktarıldı" in l and "kopya 480" in l and "enterpolasyon 19" in l
               and "dışarıda 1" in l and "2 alan" in l for l in ctx2.lines)
    assert any("aktarılmayan alanlar" in l and "nut (yok)" in l for l in ctx2.lines)
    # koşu başarılı: saklanan önceki sonuç gereksiz, silinir
    assert not (work / "onceki_sonuc").exists() and not (case / INVALID_MARK).exists()
    cell2.outputs = o
    assert {p["key"]: p for p in OscarSolutionEngine().available_parameters(ctx2)}["init_mapped"]["value"] == 1.0


@needs_ref
@pytest.mark.parametrize("st", [{"init_source": "none"}, {"init_from_previous": False}, {"init_source": "linked"}])
def test_none_legacy_and_linked_do_not_touch_own_result(tmp_path, solver_dir, aktarim, st):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    cell, ctx, r1 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4}, settings_=st)
    assert r1.ok
    cell, ctx, r2 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 5}, settings_=st)
    assert r2.ok and aktarim.calls == []
    assert r2.outputs["init_source_used"] == "none" and r2.out_params["init_mapped"] == 0.0
    assert not (tmp_path / "A5" / "onceki_sonuc").exists()
    assert not any("Önceki sonuç saklandı" in l for l in ctx.lines)


@needs_ref
def test_auto_prefers_linked_and_self_setting_overrides(tmp_path, solver_dir, aktarim):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    first, _ctx, r1 = run_solution(tmp_path, solver_dir, setup, uid="A5", params={"iterations": 4})
    cell, ctx, r2 = run_solution(tmp_path, solver_dir, setup, uid="B5", extra_inputs=[first], params={"iterations": 3})
    assert r2.ok and r2.outputs["init_source_used"] == "linked"
    assert aktarim.calls[-1]["src_case"] == r1.outputs["case_dir"] and aktarim.calls[-1]["src_time"] == "4"
    # B5 yeniden: kendi sonucu var ama bağlı hücre öncelikli; kendi sonucu saklanmaz
    cell, ctx, r3 = run_solution(tmp_path, solver_dir, setup, uid="B5", extra_inputs=[first], params={"iterations": 3})
    assert r3.outputs["init_source_used"] == "linked" and aktarim.calls[-1]["src_case"] == r1.outputs["case_dir"]
    assert not (tmp_path / "B5" / "onceki_sonuc").exists()
    assert not [x for x in fcalls(solver_dir) if x["tool"] == "mapFields.exe"]
    # init_source = self: bağlı hücre olsa da kendi önceki sonucu
    cell, ctx, r4 = run_solution(tmp_path, solver_dir, setup, uid="B5", extra_inputs=[first], params={"iterations": 3},
                                 settings_={"init_source": "self", "init_geometry_follow": "off"})
    assert r4.outputs["init_source_used"] == "self"
    assert aktarim.calls[-1]["geometri_takip"] == "off" and aktarim.calls[-2]["geometri_takip"] == "auto"
    assert aktarim.calls[-1]["src_case"] == str(tmp_path / "B5" / "onceki_sonuc") and aktarim.calls[-1]["src_time"] == "3"
    # init_source = linked, bağlı hücre yok: varsayılan
    n = len(aktarim.calls)
    cell, ctx, r5 = run_solution(tmp_path, solver_dir, setup, uid="B5", params={"iterations": 3},
                                 settings_={"init_source": "linked"})
    assert r5.ok and r5.outputs["init_source_used"] == "none" and len(aktarim.calls) == n
    assert any("bağlı çözüm hücresi sonucu yok" in l for l in ctx.lines)
    # auto, bağlı hücrenin sonucu yok -> kendi önceki sonucu
    empty = make_cell("Z5", CellType.SOLUTION, outputs={"case_dir": str(tmp_path / "yok"), "latest_time": "9"})
    cell, ctx, r6 = run_solution(tmp_path, solver_dir, setup, uid="B5", extra_inputs=[empty], params={"iterations": 3})
    assert r6.outputs["init_source_used"] == "self"


@needs_ref
def test_mapper_failure_warns_restores_zero_and_continues(tmp_path, solver_dir, aktarim):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    cell, ctx, r1 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    aktarim.hata = SahteHata("yama adları uyuşmuyor")
    cell, ctx, r2 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 5})
    assert r2.ok, r2.message
    assert any(l.startswith("UYARI: başlangıç alanı aktarılamadı") and "yama adları" in l for l in ctx.lines)
    assert r2.outputs["init_source_used"] == "none" and r2.outputs["init_report"] == ""
    assert r2.out_params["init_mapped"] == 0.0
    # yarıda kalan 0/ Kurulum vakasından geri yüklendi; kendi kaynağında mapFields denenmez
    assert (tmp_path / "A5" / "case" / "0" / "U").read_text() == (tmp_path / "A4" / "case" / "0" / "U").read_text()
    assert not [x for x in fcalls(solver_dir) if x["tool"] == "mapFields.exe"]
    # beklenmeyen istisna da koşuyu durdurmaz
    aktarim.hata = RuntimeError("beklenmeyen")
    cell, ctx, r3 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 5})
    assert r3.ok and any("RuntimeError" in l for l in ctx.lines)


@needs_ref
def test_missing_mapper_module_only_warns(tmp_path, solver_dir, monkeypatch):
    monkeypatch.setitem(sys.modules, "workbench.engines.alan_aktarim", None)      # import -> ImportError
    import workbench.engines.solution_oscar as so
    monkeypatch.setattr(so, "INIT_SOURCE_DEFAULT", "auto")                        # Yerel Güncelleme açık gibi
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    cell, ctx, r2 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 5})
    assert r2.ok and r2.outputs["init_source_used"] == "none"
    assert any("UYARI: başlangıç alanı aktarılamadı" in l for l in ctx.lines)


@needs_ref
def test_failed_runs_keep_previous_result(tmp_path, solver_dir, aktarim):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    work, case = tmp_path / "A5", tmp_path / "A5" / "case"
    cell, ctx, r1 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    (case / "4" / "U").write_text("iyi-sonuc")
    # 2. koşu ölümcül hatayla biter: eski sonuç onceki_sonuc'ta kalır
    _mode(solver_dir, "FATAL")
    cell, ctx, r2 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    assert not r2.ok and len(aktarim.calls) == 1
    assert previous_result(work) == (work / "onceki_sonuc", "4")
    assert (work / "onceki_sonuc" / "4" / "U").read_text() == "iyi-sonuc" and (case / INVALID_MARK).is_file()
    # hatalı koşu yarım bir zaman dizini bırakmış olsa bile iyi sonucun yerini almaz
    (case / "2").mkdir()
    (case / "2" / "U").write_text("iraksamis")
    cell, ctx, r3 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    assert not r3.ok and len(aktarim.calls) == 2 and aktarim.calls[-1]["src_time"] == "4"
    assert (work / "onceki_sonuc" / "4" / "U").read_text() == "iyi-sonuc"
    assert any("kullanılmayacak" in l and "korunuyor" in l for l in ctx.lines)
    # 3. deneme başarılı: yine iyi sonuçtan başlar, sonra onceki_sonuc silinir
    _mode(solver_dir, "")
    cell, ctx, r4 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    assert r4.ok and r4.outputs["init_source_used"] == "self" and len(aktarim.calls) == 3
    assert aktarim.calls[-1]["src_case"] == str(work / "onceki_sonuc")
    assert not (work / "onceki_sonuc").exists()


@needs_ref
def test_failed_mapping_then_cancelled_run_keeps_previous_result(tmp_path, solver_dir, aktarim, monkeypatch):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    work, case = tmp_path / "A5", tmp_path / "A5" / "case"
    run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    aktarim.hata = SahteHata("olmadı")
    cell = make_cell("A5", CellType.SOLUTION)
    ctx = make_ctx(cell, work, inputs=[setup], params={"iterations": 3}, tool_settings=tset(solver_dir))
    # aktarım başarısız + koşu iptal: varsayılan alandan başlamış yarım sonuç, iyi sonucun yerini almamalı
    orig = so.run_process

    def cancelling(cmd, **kw):
        rc = orig(cmd, **kw)
        ctx.cancel.set()
        return rc
    with monkeypatch.context() as mp:
        mp.setattr(so, "run_process", cancelling)
        r = OscarSolutionEngine().update(ctx)
    assert not r.ok and r.message == "İptal edildi"
    assert (case / "3").is_dir() and (case / INVALID_MARK).is_file()
    aktarim.hata = None
    cell, ctx, r2 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    assert r2.ok and aktarim.calls[-1]["src_time"] == "4" and r2.outputs["init_source_used"] == "self"


@needs_ref
def test_cancelled_run_result_becomes_next_source(tmp_path, solver_dir, aktarim, monkeypatch):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    work = tmp_path / "A5"
    run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    ctx = make_ctx(make_cell("A5", CellType.SOLUTION), work, inputs=[setup], params={"iterations": 3},
                   tool_settings=tset(solver_dir))
    orig = so.run_process

    def cancelling(cmd, **kw):
        rc = orig(cmd, **kw)
        ctx.cancel.set()
        return rc
    with monkeypatch.context() as mp:
        mp.setattr(so, "run_process", cancelling)
        r = OscarSolutionEngine().update(ctx)
    assert not r.ok and previous_result(work) == (work / "onceki_sonuc", "4")     # iptalde silinmez
    n_aktarim = len(aktarim.calls)
    cell, ctx, r2 = run_solution(tmp_path, solver_dir, setup, params={"iterations": 5})
    # Kurulum değişmedi: aktarılmış alandan süren yarım koşu yeniden aktarılmadan kaldığı yerden (t=3) sürer
    assert r2.ok and len(aktarim.calls) == n_aktarim and r2.outputs["init_source_used"] == "devam"
    assert not (work / "onceki_sonuc").exists()                  # yeni sonuç hazır: saklanan silindi


@needs_ref
def test_parallel_maps_before_decompose(tmp_path, solver_dir, aktarim):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4, "nprocs": 2})
    assert r.ok, r.message
    assert len(aktarim.calls) == 1 and aktarim.calls[0]["decomposed"] is False
    assert (tmp_path / "A5" / "case" / "processor1").is_dir()


def test_preserve_skips_unreconstructed_parallel(tmp_path):
    from workbench.engines.foamtools import write_minimal_polymesh
    work, case = tmp_path / "w", tmp_path / "w" / "case"
    write_minimal_polymesh(case, [("a", "patch", 3)], 10)
    (case / "0").mkdir()
    (case / "0" / "U").write_text("x")
    (case / "processor0" / "7").mkdir(parents=True)
    (case / "processor0" / "7" / "U").write_text("x")
    lines = []
    assert preserve_previous_result(work, case, lines.append) is False
    assert any(l.startswith("NOT:") and "birleştirilmemiş" in l for l in lines) and not (work / "onceki_sonuc").exists()
    # birleştirilmiş sonuç varsa taşınır; eski onceki_sonuc değiştirilir
    (work / "onceki_sonuc" / "eski").mkdir(parents=True)
    (case / "7").mkdir()
    (case / "7" / "p").write_text("yeni")
    assert preserve_previous_result(work, case, lines.append, solver="simpleFoam") is True
    assert previous_result(work) == (work / "onceki_sonuc", "7") and not (work / "onceki_sonuc" / "eski").exists()
    assert not (case / "7").exists() and not (case / "constant" / "polyMesh").exists()
    assert json.loads((work / "onceki_sonuc" / "bilgi.json").read_text())["nCells"] == 10
    # vakada geçerli sonuç yokken var olan onceki_sonuc korunur
    assert preserve_previous_result(work, case, lines.append) is False
    assert previous_result(work) == (work / "onceki_sonuc", "7")


@needs_ref
def test_hpc_mode_maps_without_local_openfoam(tmp_path, solver_dir, aktarim, monkeypatch):
    """HPC kipi, yerel OpenFOAM yok (inst None): aktarım yine çalışır ve küme yüklemesinden önce biter."""
    from workbench.core import hpc
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    monkeypatch.setattr(so, "find_installation", lambda *a, **k: None)
    monkeypatch.setattr(hpc, "load_profile", lambda *_a, **_k: types.SimpleNamespace(foam_version="v2106"))
    monkeypatch.setattr(hpc, "describe", lambda *_a, **_k: "HPC (sahte)")
    seen = {}

    def fake_hpc(self, ctx, prof, w, solver, n, case, slog):
        seen["mapped"] = (case / "0" / "U").read_text()
        seen["upload"] = sorted(p.name for p in case.iterdir())
        (case / "4").mkdir()
        (case / "4" / "U").write_text("x")
        return 0
    monkeypatch.setattr(OscarSolutionEngine, "_run_hpc", fake_hpc)
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4},
                                settings_={"run_mode": "hpc", "nprocs": 4})
    assert r.ok, r.message
    assert seen["mapped"] == "aktarildi" and "alan_aktarim.json" in seen["upload"]
    assert r.outputs["init_source_used"] == "self" and not any("yerel OpenFOAM yok" in l for l in ctx.lines)


# ------------------------------------------------------------------------------------------ arayüz / MCP
def test_init_source_menu_properties_and_catalog(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from test_ui_schematic import find_action, fluid, keep
    from workbench.app import create_app
    from workbench.engines import default_registry
    from workbench.ui.icons import norm_type
    from workbench.ui.mainwindow import MainWindow
    create_app([])
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    fluid(w)
    p = w.controller.project
    sol = next(c.uid for c in p.cells.values() if norm_type(c.type) == "solution")
    mesh = next(c.uid for c in p.cells.values() if norm_type(c.type) == "mesh")
    m = keep(w.scene.cell_menu(sol))
    acts = {v: find_action(m, f"act_init_source_{v}") for v in ("auto", "self", "linked", "none")}
    assert acts["none"].isChecked() and not acts["auto"].isChecked()      # varsayılan: olağan davranış
    assert acts["auto"].text() == "Otomatik (önceki sonuç varsa ondan)"
    assert acts["none"].text() == "Varsayılan başlangıç değerleri"
    with pytest.raises(Exception):
        find_action(keep(w.scene.cell_menu(mesh)), "act_init_source_auto")
    acts["self"].trigger()
    assert p.cells[sol].settings["init_source"] == "self"
    assert find_action(keep(w.scene.cell_menu(sol)), "act_init_source_self").isChecked()
    # Özellikler paneli
    w.props.show_item("cell", sol)
    rows = {}

    def walk(it):
        rows[it.text(0)] = it.text(1)
        for i in range(it.childCount()):
            walk(it.child(i))
    for i in range(w.props.tree.topLevelItemCount()):
        walk(w.props.tree.topLevelItem(i))
    assert rows["Başlangıç alanı"].startswith("Bu hücrenin önceki sonucu") and rows["init_source"] == "self"
    # geometri takibi: varsayılan açık (auto); menüden kapatılır / açılır
    takip = find_action(keep(w.scene.cell_menu(sol)), "act_init_geometry_follow")
    assert takip.isCheckable() and takip.isChecked() and "init_geometry_follow" not in p.cells[sol].settings
    takip.trigger()
    assert p.cells[sol].settings["init_geometry_follow"] == "off"
    takip = find_action(keep(w.scene.cell_menu(sol)), "act_init_geometry_follow")
    assert not takip.isChecked()
    w.props.show_item("cell", sol)
    rows.clear()
    for i in range(w.props.tree.topLevelItemCount()):
        walk(w.props.tree.topLevelItem(i))
    assert rows["Geometri takibi"].startswith("Kapalı")
    takip.trigger()
    assert p.cells[sol].settings["init_geometry_follow"] == "auto"
    # eski ayar
    p.set_cell_settings(sol, {"init_from_previous": False}, replace=True)
    assert find_action(keep(w.scene.cell_menu(sol)), "act_init_source_none").isChecked()
